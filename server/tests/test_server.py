"""Zero-dependency contract tests for the FufuLauncher standalone backend."""

from __future__ import annotations

import http.client
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parents[1]
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from fufu_server.app import (  # noqa: E402
    HTML_CSP,
    create_server,
    serve_loop,
)
from fufu_server.config import (  # noqa: E402
    DEFAULT_PUBLIC_BASE_URL,
    DEFAULT_VERSION,
    SEED_PUBLIC_DIR,
    Settings,
    default_site,
    load_settings,
    load_site,
    normalize_public_base_url,
    validate_download_url,
)
from fufu_server.renderer import markdown_to_html  # noqa: E402

BASE = "https://launcher.example.test"
TEMP_ROOT = Path(tempfile.gettempdir()) / "fufu-server-tests"
TEMP_ROOT.mkdir(parents=True, exist_ok=True)


class Harness:
    """Run a real HTTP server on an ephemeral loopback port."""

    def __init__(self, data_dir: Path, *, site: dict | None = None, base: str = BASE):
        self.settings = Settings(
            bind_host="127.0.0.1",
            bind_port=0,
            public_base_url=base,
            data_dir=data_dir,
            seed_public_dir=SEED_PUBLIC_DIR,
            site=site if site is not None else default_site(),
        )
        self.server = create_server(self.settings)
        self.port = self.server.server_address[1]
        self.stop_event = threading.Event()
        self.thread = threading.Thread(
            target=serve_loop, args=(self.server, self.stop_event), daemon=True
        )
        self.thread.start()

    def close(self) -> None:
        self.stop_event.set()
        self.thread.join(timeout=3)
        self.server.server_close()

    def request(
        self,
        target: str,
        method: str = "GET",
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.request(method, target, headers=headers or {})
            response = conn.getresponse()
            body = response.read()
            response_headers = {key.lower(): value for key, value in response.getheaders()}
            return response.status, response_headers, body
        finally:
            conn.close()

    def json(self, target: str, **kwargs) -> tuple[int, dict[str, str], object]:
        status, headers, body = self.request(target, **kwargs)
        return status, headers, json.loads(body.decode("utf-8"))


class ServerTestCase(unittest.TestCase):
    site: dict | None = None

    def setUp(self) -> None:
        self._tempdir = tempfile.TemporaryDirectory(prefix="fufu-test-", dir=TEMP_ROOT)
        self.data_dir = Path(self._tempdir.name)
        self.public_dir = self.data_dir / "public"
        self.public_dir.mkdir(parents=True, exist_ok=True)
        self.site = default_site() if type(self).site is None else json.loads(json.dumps(type(self).site))
        self.harness = Harness(self.data_dir, site=self.site)

    def tearDown(self) -> None:
        self.harness.close()
        self._tempdir.cleanup()

    def write_public(self, relative: str, content: bytes | str) -> Path:
        target = self.public_dir / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, str):
            target.write_text(content, encoding="utf-8", newline="\n")
        else:
            target.write_bytes(content)
        return target

    def assert_security_headers(self, headers: dict[str, str]) -> None:
        self.assertEqual(headers.get("x-content-type-options"), "nosniff")
        self.assertEqual(headers.get("referrer-policy"), "no-referrer")
        self.assertEqual(headers.get("cache-control"), "no-store")

    def assert_html_security(self, headers: dict[str, str]) -> None:
        self.assert_security_headers(headers)
        self.assertEqual(headers.get("content-security-policy"), HTML_CSP)


class PublicContractTests(ServerTestCase):
    def test_health_and_healthz(self) -> None:
        for path in ("/health", "/healthz"):
            with self.subTest(path=path):
                status, headers, payload = self.harness.json(path)
                self.assertEqual(status, 200)
                self.assertEqual(headers["content-type"], "application/json; charset=utf-8")
                self.assert_security_headers(headers)
                self.assertEqual(payload["status"], "ok")
                self.assertEqual(payload["service"], "fufu-standalone")
                self.assertIsInstance(payload["version"], str)
                self.assertTrue(payload["version"])
                time_text = payload["time"]
                self.assertTrue(time_text.endswith("Z"), time_text)
                parsed = datetime.fromisoformat(time_text.replace("Z", "+00:00"))
                self.assertIsNotNone(parsed.tzinfo)

    def test_update_json_fields_and_configured_public_base(self) -> None:
        status, headers, body = self.harness.request(
            "/Update.json",
            headers={"Host": "attacker.invalid", "X-Forwarded-Host": "evil.invalid"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(headers["content-type"], "application/json; charset=utf-8")
        self.assert_security_headers(headers)
        payload = json.loads(body.decode("utf-8"))
        self.assertEqual(payload["Version"], DEFAULT_VERSION)
        self.assertEqual(payload["updateInfoUrl"], f"{BASE}/Update.html")
        self.assertEqual(payload["PreReleaseVersion"], "")
        self.assertEqual(payload["PreReleaseUpdateInfoUrl"], f"{BASE}/UpdatePre.html")
        self.assertEqual(set(payload), {"Version", "updateInfoUrl", "PreReleaseVersion", "PreReleaseUpdateInfoUrl"})
        self.assertNotIn(b"attacker.invalid", body)
        self.assertNotIn(b"evil.invalid", body)

    def test_update_json_uses_custom_site_values(self) -> None:
        site = default_site()
        site["version"] = "1.7.3.1-standalone.7"
        site["preview_version"] = "1.8.0-standalone.1-beta.1"
        harness = Harness(self.data_dir, site=site, base="https://mirror.example.test/prefix/")
        try:
            status, _, payload = harness.json("/Update.json")
        finally:
            harness.close()
        self.assertEqual(status, 200)
        self.assertEqual(payload["Version"], "1.7.3.1-standalone.7")
        self.assertEqual(payload["PreReleaseVersion"], "1.8.0-standalone.1-beta.1")
        self.assertEqual(payload["updateInfoUrl"], "https://mirror.example.test/prefix/Update.html")
        self.assertEqual(payload["PreReleaseUpdateInfoUrl"], "https://mirror.example.test/prefix/UpdatePre.html")

    def test_announcement_json_points_to_own_server(self) -> None:
        status, headers, body = self.harness.request(
            "/announcement.json", headers={"Host": "attacker.invalid"}
        )
        self.assertEqual(status, 200)
        self.assertEqual(headers["content-type"], "application/json; charset=utf-8")
        self.assert_security_headers(headers)
        self.assertEqual(json.loads(body.decode("utf-8")), {"Info": f"{BASE}/notices/current.html"})

    def test_announcement_html_structure_and_escaping(self) -> None:
        site = default_site()
        site["announcement_title"] = '公告 <script>alert("t")</script> & "标题"'
        site["announcement_markdown"] = (
            '第一段 <img src=x onerror=alert(1)> & <script>bad()</script>\n\n'
            "- 条目 <b>x</b>\n"
            "- 第二项 **粗体** 与 `代码`\n\n"
            "结尾 </section></article>"
        )
        harness = Harness(self.data_dir, site=site)
        try:
            status, headers, body = harness.request("/notices/current.html")
        finally:
            harness.close()
        self.assertEqual(status, 200)
        self.assertEqual(headers["content-type"], "text/html; charset=utf-8")
        self.assert_html_security(headers)
        text = body.decode("utf-8")
        self.assertIn("<article>", text)
        self.assertIn("<h1>公告 &lt;script&gt;alert(&quot;t&quot;)&lt;/script&gt; &amp; &quot;标题&quot;</h1>", text)
        self.assertIn("<p>第一段 &lt;img src=x onerror=alert(1)&gt; &amp; &lt;script&gt;bad()&lt;/script&gt;</p>", text)
        self.assertIn("<li>条目 &lt;b&gt;x&lt;/b&gt;</li>", text)
        self.assertIn("<strong>粗体</strong>", text)
        self.assertIn("<code>代码</code>", text)
        self.assertNotIn("<script>", text)
        self.assertNotIn("<img", text)
        self.assertNotIn("<b>", text)
        self.assertIn("由自有服务器提供", text)

    def test_update_html_no_download(self) -> None:
        status, headers, body = self.harness.request("/Update.html")
        self.assertEqual(status, 200)
        self.assertEqual(headers["content-type"], "text/html; charset=utf-8")
        self.assert_html_security(headers)
        text = body.decode("utf-8")
        self.assertIn("<article>", text)
        self.assertIn(f"<h1>芙芙启动器 · 独立版 · {DEFAULT_VERSION}</h1>", text)
        self.assertIn(f"当前版本：{DEFAULT_VERSION}", text)
        self.assertIn("发布时间（UTC）：2026-12-24T00:00:00Z", text)
        self.assertIn("独立版构建说明", text)
        self.assertIn("更新包尚未上传", text)
        self.assertNotIn("下载地址：<a", text)
        self.assertNotIn("SHA-256：<code>", text)
        self.assertIn("由自有服务器提供", text)
        self.assertNotIn("<script", text)
        self.assertNotIn("http://", text)

    def test_update_html_escapes_content_and_shows_download_and_sha(self) -> None:
        site = default_site()
        site["release_notes_markdown"] = (
            '### 修复 <script>alert("x")</script> & "引号"\n\n'
            "- 第一项 <b>bold</b>\n\n"
            "说明：<img src=x onerror=alert(1)> 与 **重点**。"
        )
        site["download_url"] = "https://cdn.example.test/FufuLauncher.zip?x=1&y=2"
        site["download_sha256"] = "a" * 64
        harness = Harness(self.data_dir, site=site)
        try:
            status, headers, body = harness.request("/Update.html")
        finally:
            harness.close()
        self.assertEqual(status, 200)
        self.assert_html_security(headers)
        text = body.decode("utf-8")
        self.assertIn(f"<h1>芙芙启动器 · 独立版 · {DEFAULT_VERSION}</h1>", text)
        self.assertIn("&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt; &amp; &quot;引号&quot;", text)
        self.assertIn("&lt;b&gt;bold&lt;/b&gt;", text)
        self.assertIn("&lt;img src=x onerror=alert(1)&gt;", text)
        self.assertIn("<strong>重点</strong>", text)
        self.assertIn('href="https://cdn.example.test/FufuLauncher.zip?x=1&amp;y=2"', text)
        self.assertIn("FufuLauncher.zip?x=1&amp;y=2</a>", text)
        self.assertIn(f"SHA-256：<code>{'a' * 64}</code>", text)
        self.assertIn("由自有服务器提供", text)
        self.assertNotIn("<script>", text)
        self.assertNotIn("<img", text)
        self.assertNotIn("<b>", text)
        self.assertNotIn("尚未上传", text)

    def test_update_html_relative_download_url_is_resolved_against_public_base(self) -> None:
        site = default_site()
        site["download_url"] = "/downloads/FufuLauncher.zip"
        site["download_sha256"] = ""
        harness = Harness(self.data_dir, site=site)
        try:
            status, _, body = harness.request("/Update.html")
        finally:
            harness.close()
        text = body.decode("utf-8")
        self.assertEqual(status, 200)
        self.assertIn(f'href="{BASE}/downloads/FufuLauncher.zip"', text)
        self.assertIn("SHA-256：尚未提供", text)
        self.assertNotIn("尚未上传", text)

    def test_updatepre_html_empty_and_configured_preview(self) -> None:
        status, headers, body = self.harness.request("/UpdatePre.html")
        self.assertEqual(status, 200)
        self.assertEqual(headers["content-type"], "text/html; charset=utf-8")
        self.assert_html_security(headers)
        text = body.decode("utf-8")
        self.assertIn("当前没有可用的预发布版本", text)
        self.assertIn("由自有服务器提供", text)
        self.assertNotIn("<script", text)

        site = default_site()
        site["preview_version"] = "1.8.0-standalone.1-beta.1"
        site["preview_notes_markdown"] = "预览说明 <b>未转义?</b> & <script>x</script>"
        harness = Harness(self.data_dir, site=site)
        try:
            status, headers, body = harness.request("/UpdatePre.html")
        finally:
            harness.close()
        text = body.decode("utf-8")
        self.assertEqual(status, 200)
        self.assert_html_security(headers)
        self.assertIn("1.8.0-standalone.1-beta.1", text)
        self.assertIn("预发布版本：1.8.0-standalone.1-beta.1", text)
        self.assertIn("预览说明 &lt;b&gt;未转义?&lt;/b&gt; &amp; &lt;script&gt;x&lt;/script&gt;", text)
        self.assertNotIn("<script>", text)
        self.assertNotIn("<b>", text)
        self.assertIn("由自有服务器提供", text)

    def test_docs_config_and_markdown(self) -> None:
        status, headers, payload = self.harness.json("/api/docs-config")
        self.assertEqual(status, 200)
        self.assertEqual(headers["content-type"], "application/json; charset=utf-8")
        self.assert_security_headers(headers)
        self.assertEqual(len(payload), 1)
        category = payload[0]
        self.assertEqual(category["category"], "帮助文档")
        self.assertEqual(len(category["items"]), 1)
        item = category["items"][0]
        self.assertEqual(item["file"], "index.md")
        self.assertTrue(item["title"])
        self.assertTrue(item["author"])

        for path in ("/api/docs/zh-CN", "/api/docs/zh-CN/", "/api/docs/zh-CN/index.md"):
            with self.subTest(path=path):
                status, headers, body = self.harness.request(path)
                self.assertEqual(status, 200)
                self.assertEqual(headers["content-type"], "text/markdown; charset=utf-8")
                self.assert_security_headers(headers)
                markdown_text = body.decode("utf-8")
                self.assertIn("芙芙启动器独立版帮助", markdown_text)
                self.assertIn("公共公告", markdown_text)
                self.assertIn("默认停用", markdown_text)
                self.assertNotIn("旧版开发者托管服务已停用", markdown_text)

    def test_docs_can_be_disabled_without_fake_200(self) -> None:
        site = default_site()
        site["docs"] = {"zh-CN": ""}
        harness = Harness(self.data_dir, site=site)
        try:
            status, headers, payload = harness.json("/api/docs-config")
            self.assertEqual(status, 200)
            self.assertEqual(payload, [])
            for path in ("/api/docs/zh-CN", "/api/docs/zh-CN/index.md"):
                status, headers, body = harness.request(path)
                self.assertEqual(status, 404)
                self.assertEqual(headers["content-type"], "application/json; charset=utf-8")
                self.assertEqual(json.loads(body)["error"]["code"], "docs_not_configured")
                self.assert_security_headers(headers)
            status, _, capabilities = harness.json("/api/standalone/capabilities")
            self.assertFalse(capabilities["features"]["help_docs"])
        finally:
            harness.close()

    def test_capabilities_are_honest_and_snake_case(self) -> None:
        status, headers, payload = self.harness.json("/api/standalone/capabilities")
        self.assertEqual(status, 200)
        self.assertEqual(headers["content-type"], "application/json; charset=utf-8")
        self.assert_security_headers(headers)
        expected = {
            "schema": 1,
            "server": "fufu-standalone",
            "update_feed": True,
            "announcements": True,
            "plugin_store": False,
            "cloud_sync": False,
            "telemetry": False,
            "auth": False,
            "developer_portal": False,
        }
        for key, value in expected.items():
            self.assertEqual(payload[key], value, key)
        self.assertIsInstance(payload["features"], dict)
        self.assertIs(payload["features"]["update_download"], True)
        self.assertIs(payload["features"]["admin_api"], False)
        self.assertIs(payload["features"]["file_upload"], False)
        self.assertIs(payload["features"]["help_docs"], True)
        for key in payload:
            self.assertEqual(key, key.lower())
            self.assertNotIn("-", key)
        for key in payload["features"]:
            self.assertEqual(key, key.lower())
            self.assertNotIn("-", key)

    def test_support_and_status_pages_are_script_free(self) -> None:
        for path, needle in (
            ("/support.html", "支持与反馈"),
            ("/status.html", "服务状态"),
            ("/status.html", "后端进程：运行中"),
        ):
            with self.subTest(path=path, needle=needle):
                status, headers, body = self.harness.request(path)
                self.assertEqual(status, 200)
                self.assertEqual(headers["content-type"], "text/html; charset=utf-8")
                self.assert_html_security(headers)
                text = body.decode("utf-8")
                self.assertIn(needle, text)
                self.assertNotIn("<script", text.lower())
                self.assertIn("已停用", text)
                self.assertIn("由自有服务器提供", text)


class StaticAssetTests(ServerTestCase):
    def test_seed_icon_and_agreements(self) -> None:
        status, headers, body = self.harness.request("/assets/icon.png")
        self.assertEqual(status, 200)
        self.assertEqual(headers["content-type"], "image/png")
        self.assertTrue(body.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertGreater(len(body), 1000)
        self.assert_security_headers(headers)

        for name, marker in (
            ("readme.txt", "协议说明"),
            ("zh-CN.txt", "用户协议"),
            ("en-US.txt", "User Agreement"),
        ):
            with self.subTest(name=name):
                status, headers, body = self.harness.request(f"/agreement/{name}")
                self.assertEqual(status, 200)
                self.assertEqual(headers["content-type"], "text/plain; charset=utf-8")
                self.assert_security_headers(headers)
                text = body.decode("utf-8")
                self.assertGreater(len(text), 80)
                self.assertIn(marker, text)

    def test_missing_optional_media(self) -> None:
        # Missing files in a clean data dir: only the seed files above exist.
        missing = (
            "/media/BgVideo.mp4",
            "/media/BgMusic.wav",
            "/backgrounds/home.png",
        )
        for path in missing:
            with self.subTest(path=path):
                status, headers, body = self.harness.request(path)
                self.assertEqual(status, 404)
                self.assertEqual(headers["content-type"], "application/json; charset=utf-8")
                self.assert_security_headers(headers)
                self.assertNotIn("location", headers)
                payload = json.loads(body)
                self.assertEqual(payload["error"]["code"], "not_found")
                self.assertNotIn("Traceback", body.decode("utf-8"))

    def test_media_and_icon_get_and_head(self) -> None:
        self.write_public("media/BgVideo.mp4", b"\x00\x00\x00\x18ftypmp42fake")
        self.write_public("media/BgMusic.wav", b"RIFFfakeWAVE")
        self.write_public("assets/icon.png", b"\x89PNG\r\n\x1a\noperator-icon")

        cases = (
            ("/media/BgVideo.mp4", "video/mp4", b"\x00\x00\x00\x18ftypmp42fake"),
            ("/media/BgMusic.wav", "audio/wav", b"RIFFfakeWAVE"),
            ("/assets/icon.png", "image/png", b"\x89PNG\r\n\x1a\noperator-icon"),
        )
        for path, content_type, expected in cases:
            with self.subTest(path=path):
                status, headers, body = self.harness.request(path)
                self.assertEqual(status, 200)
                self.assertEqual(headers["content-type"], content_type)
                self.assertEqual(int(headers["content-length"]), len(expected))
                self.assertEqual(body, expected)
                self.assert_security_headers(headers)
                self.assertNotIn("location", headers)

                status, head_headers, head_body = self.harness.request(path, method="HEAD")
                self.assertEqual(status, 200)
                self.assertEqual(head_body, b"")
                self.assertEqual(head_headers["content-type"], content_type)
                self.assertEqual(head_headers["content-length"], str(len(expected)))
                self.assert_security_headers(head_headers)

    def test_excluded_components_remain_unavailable_even_if_files_exist(self) -> None:
        for name in ["config.ini", "dll/FuFuPlugin.zip", "dll/YuanShen-UnlockerLite.zip",
                     "dll/YuanShen-UnlockerLite.release.json"]:
            self.write_public(name, b"never served")
            for method in ("GET", "HEAD"):
                status, headers, _ = self.harness.request("/" + name, method=method)
                self.assertEqual(404, status)
                self.assertNotIn("location", headers)
        _, _, caps = self.harness.json("/api/standalone/capabilities")
        self.assertIs(caps["features"]["plugin_download"], False)
        self.assertIs(caps["features"]["plugin_config"], False)

    def test_head_requests_and_errors(self) -> None:
        self.write_public("backgrounds/home/bg1.png", b"\x89PNG\r\n\x1a\nbg")
        for path in (
            "/healthz",
            "/Update.json",
            "/announcement.json",
            "/Update.html",
            "/UpdatePre.html",
            "/notices/current.html",
            "/api/docs-config",
            "/api/docs/zh-CN",
            "/api/standalone/capabilities",
            "/support.html",
            "/status.html",
            "/backgrounds/home/bg1.png",
        ):
            with self.subTest(path=path):
                get_status, get_headers, get_body = self.harness.request(path)
                head_status, head_headers, head_body = self.harness.request(path, method="HEAD")
                self.assertEqual(head_status, get_status)
                self.assertEqual(head_body, b"")
                self.assertEqual(head_headers["content-type"], get_headers["content-type"])
                self.assertEqual(head_headers["content-length"], str(len(get_body)))
                self.assert_security_headers(head_headers)
                if get_headers["content-type"].startswith("text/html"):
                    self.assertEqual(head_headers.get("content-security-policy"), HTML_CSP)

        status, headers, body = self.harness.request("/dll/Missing.zip", method="HEAD")
        self.assertEqual(status, 404)
        self.assertEqual(body, b"")
        self.assertGreater(int(headers["content-length"]), 0)
        self.assertEqual(headers["content-type"], "application/json; charset=utf-8")
        self.assert_security_headers(headers)

        status, headers, body = self.harness.request("/dll/FuFuPlugin.zip", method="HEAD")
        self.assertEqual(status, 404)
        self.assertEqual(body, b"")
        self.assertNotIn("location", headers)
        self.assertEqual(404, self.harness.request("/dll/FuFuPlugin.zip")[0])

    def test_backgrounds_are_served_without_listing_or_traversal(self) -> None:
        self.write_public("backgrounds/home/bg1.png", b"\x89PNG\r\n\x1a\nhome")
        self.write_public("backgrounds/cg/2026/a.webp", b"RIFFwebp")
        (self.public_dir / "backgrounds" / ".hidden.png").write_bytes(b"hidden")
        (self.public_dir / "backgrounds" / "note.svg").write_text("<svg/>", encoding="utf-8")
        (self.data_dir / "secret.txt").write_text("TOP-SECRET-OUTSIDE", encoding="utf-8")
        (self.public_dir / "secret.txt").write_text("TOP-SECRET-PUBLIC-ROOT", encoding="utf-8")

        for path, content_type, body in (
            ("/backgrounds/home/bg1.png", "image/png", b"\x89PNG\r\n\x1a\nhome"),
            ("/backgrounds/cg/2026/a.webp", "image/webp", b"RIFFwebp"),
        ):
            status, headers, actual = self.harness.request(path)
            self.assertEqual(status, 200)
            self.assertEqual(headers["content-type"], content_type)
            self.assertEqual(actual, body)
            self.assert_security_headers(headers)

        # Query strings are ignored for files, but never used as directory indexes.
        status, _, actual = self.harness.request("/backgrounds/home/bg1.png?v=2")
        self.assertEqual(status, 200)
        self.assertEqual(actual, b"\x89PNG\r\n\x1a\nhome")

        traversal = (
            "/backgrounds/.",
            "/backgrounds/..",
            "/backgrounds/../secret.txt",
            "/backgrounds/%2e%2e/secret.txt",
            "/backgrounds/%2e%2e%2fsecret.txt",
            "/backgrounds/%2e%2e%2f%2e%2e%2fsecret.txt",
            "/backgrounds/home/../../secret.txt",
            "/backgrounds/home/%2e%2e/%2e%2e/secret.txt",
            "/backgrounds/..%5csecret.txt",
            "/backgrounds/home%5cbg1.png",
            "/backgrounds/.hidden.png",
            "/backgrounds/note.svg",
            "/backgrounds/home/bg1.png%00.txt",
            "/backgrounds//home/bg1.png",
            "/backgrounds/%252e%252e/secret.txt",
            "/backgrounds/home/..",
            "/config.ini/../secret.txt",
            "/../secret.txt",
            "/dll/../config.ini",
            "/%2e%2e/secret.txt",
        )
        for path in traversal:
            with self.subTest(path=path):
                status, headers, body = self.harness.request(path)
                self.assertEqual(status, 404, path)
                self.assertEqual(headers["content-type"], "application/json; charset=utf-8")
                self.assert_security_headers(headers)
                self.assertNotIn(b"TOP-SECRET", body)
                self.assertNotIn(b"[General]", body)
                self.assertNotIn(b"root:", body.lower())

        # Symlink escape (skipped automatically on hosts without symlink rights).
        outside = self.data_dir / "outside-image.png"
        outside.write_bytes(b"\x89PNG\r\n\x1a\nOUTSIDE")
        link = self.public_dir / "backgrounds" / "link.png"
        try:
            os.symlink(outside, link)
        except (OSError, NotImplementedError):
            pass
        else:
            status, _, body = self.harness.request("/backgrounds/link.png")
            self.assertEqual(status, 404)
            self.assertNotIn(b"OUTSIDE", body)

    def test_backgrounds_random_image_endpoint(self) -> None:
        # No uploaded images yet: honest JSON 404, never a directory listing.
        for target in (
            "/backgrounds",
            "/backgrounds/",
            "/backgrounds/?type=home",
            "/backgrounds/?type=cg",
        ):
            with self.subTest(empty=target):
                status, headers, payload = self.harness.json(target)
                self.assertEqual(status, 404)
                self.assertEqual(headers["content-type"], "application/json; charset=utf-8")
                self.assertEqual(payload["error"]["code"], "not_found")
                self.assertNotIn("bg1.png", json.dumps(payload))
                self.assert_security_headers(headers)

        self.write_public("backgrounds/home/bg1.png", b"\x89PNG\r\n\x1a\nHOME")
        self.write_public("backgrounds/cg/cg1.webp", b"RIFFWEBP-CG1")
        self.write_public("backgrounds/cg/sub/cg2.gif", b"GIF89a-CG2")
        self.write_public("backgrounds/flat.jpg", b"\xff\xd8\xffFLAT")
        self.write_public("backgrounds/notes.txt", b"NOT-AN-IMAGE-SECRET")
        cg_bodies = {b"RIFFWEBP-CG1", b"GIF89a-CG2"}

        for target in (
            "/backgrounds/?type=home",
            "/backgrounds?type=home",
            "/backgrounds/?type=HOME",
        ):
            with self.subTest(home=target):
                status, headers, body = self.harness.request(target)
                self.assertEqual(status, 200)
                self.assertEqual(headers["content-type"], "image/png")
                self.assertEqual(body, b"\x89PNG\r\n\x1a\nHOME")
                self.assert_security_headers(headers)

        for target in ("/backgrounds/?type=cg", "/backgrounds/?type=cg", "/backgrounds/?type=cg"):
            with self.subTest(cg=target):
                status, headers, body = self.harness.request(target)
                self.assertEqual(status, 200)
                self.assertTrue(headers["content-type"].startswith("image/"))
                self.assertIn(body, cg_bodies)
                self.assertNotIn(b"NOT-AN-IMAGE", body)

        status, headers, body = self.harness.request("/backgrounds/?type=home", method="HEAD")
        self.assertEqual(status, 200)
        self.assertEqual(headers["content-type"], "image/png")
        self.assertEqual(headers["content-length"], str(len(b"\x89PNG\r\n\x1a\nHOME")))
        self.assertEqual(body, b"")

    def test_unknown_routes_methods_and_no_admin_api(self) -> None:
        for path in (
            "/",
            "/notices",
            "/notices/",
            "/notices/other.html",
            "/Update.json.bak",
            "/api/v1/admin/config",
            "/api/docs/en-US",
            "/dll/",
            "/assets/../config.ini",
        ):
            with self.subTest(path=path):
                status, headers, body = self.harness.request(path)
                self.assertEqual(status, 404)
                self.assertEqual(headers["content-type"], "application/json; charset=utf-8")
                self.assert_security_headers(headers)
                self.assertEqual(json.loads(body)["error"]["code"], "not_found")
                self.assertNotIn("Traceback", body.decode("utf-8"))

        for method in ("POST", "PUT", "DELETE", "PATCH", "OPTIONS"):
            with self.subTest(method=method):
                status, headers, body = self.harness.request("/Update.json", method=method)
                self.assertEqual(status, 405)
                self.assertEqual(headers["allow"], "GET, HEAD")
                self.assertEqual(headers["content-type"], "application/json; charset=utf-8")
                self.assert_security_headers(headers)
                self.assertEqual(json.loads(body)["error"]["code"], "method_not_allowed")

    def test_access_log_contains_method_path_status_but_never_authorization(self) -> None:
        secret = "Bearer super-secret-token-must-not-be-logged"
        with self.assertLogs("fufu_server.access", level="INFO") as captured:
            status, _, _ = self.harness.request(
                "/Update.json",
                headers={"Authorization": secret, "X-Forwarded-For": "203.0.113.9"},
            )
            # The response bytes can reach the client just before the server
            # thread runs the logging call in its `finally` block.
            for _ in range(100):
                if captured.records:
                    break
                time.sleep(0.01)
        self.assertEqual(status, 200)
        joined = "\n".join(captured.output)
        self.assertIn("method=GET", joined)
        self.assertIn("path=/Update.json", joined)
        self.assertIn("status=200", joined)
        self.assertNotIn("super-secret-token", joined)
        self.assertNotIn("Authorization", joined)
        self.assertNotIn("203.0.113.9", joined)


class RendererConfigTests(unittest.TestCase):
    def test_markdown_renderer_escapes_and_supports_small_subset(self) -> None:
        html_text = markdown_to_html(
            '# 标题 <x>\n\n正文 <script>alert("x")</script> **粗体** `a<b`\n第二行 & 结束\n\n- 项 <i>1</i>\n- 项 2\n\n```\n<tag>&\n```'
        )
        self.assertIn("<h2>标题 &lt;x&gt;</h2>", html_text)
        self.assertIn("&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;", html_text)
        self.assertIn("<strong>粗体</strong>", html_text)
        self.assertIn("<code>a&lt;b</code>", html_text)
        self.assertIn("<br>第二行 &amp; 结束</p>", html_text)
        self.assertIn("<li>项 &lt;i&gt;1&lt;/i&gt;</li>", html_text)
        self.assertIn("<pre><code>&lt;tag&gt;&amp;</code></pre>", html_text)
        self.assertNotIn("<script>", html_text)
        self.assertNotIn("<i>", html_text)
        self.assertNotIn("<tag>", html_text)
        self.assertEqual(markdown_to_html(""), "")

    def test_download_url_validation(self) -> None:
        self.assertEqual(validate_download_url(""), "")
        self.assertEqual(validate_download_url("  https://cdn.example.test/a.zip?x=1  "), "https://cdn.example.test/a.zip?x=1")
        self.assertEqual(validate_download_url("/downloads/a.zip"), "/downloads/a.zip")
        for bad in (
            "http://cdn.example.test/a.zip",
            "javascript:alert(1)",
            "//evil.example/a.zip",
            "/downloads/../secret.zip",
            "/downloads//a.zip",
            "https://user:pass@example.test/a.zip",
            "https://example.test/a.zip\nX: y",
            "https://example.test/a b.zip",
            "relative/path.zip",
            "file:///etc/passwd",
            123,
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    validate_download_url(bad)  # type: ignore[arg-type]

    def test_public_base_url_validation(self) -> None:
        self.assertEqual(normalize_public_base_url("https://Example.test/base///"), "https://Example.test/base")
        self.assertEqual(normalize_public_base_url("http://127.0.0.1:8080"), "http://127.0.0.1:8080")
        for bad in ("", "ftp://example.test", "https://", "https://example.test/?x=1", "https://example.test/#x", "https://u:p@example.test", "not a url"):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    normalize_public_base_url(bad)

    def test_load_site_merges_known_fields_and_rejects_bad_values(self) -> None:
        with tempfile.TemporaryDirectory(prefix="fufu-site-", dir=TEMP_ROOT) as temp:
            data_dir = Path(temp)
            (data_dir / "site.json").write_text(
                json.dumps(
                    {
                        "site_title": "自定义站点",
                        "version": "1.7.4-standalone.2",
                        "preview_version": "1.8.0-beta.1",
                        "release_notes_markdown": "新说明",
                        "download_url": "/downloads/launcher.zip",
                        "download_sha256": "A" * 64,
                        "docs": {"zh-CN": "# 文档\n\n内容", "en-US": "ignored"},
                        "unknown_field": "ignored",
                    }
                ),
                encoding="utf-8",
            )
            site = load_site(data_dir)
            self.assertEqual(site["site_title"], "自定义站点")
            self.assertEqual(site["version"], "1.7.4-standalone.2")
            self.assertEqual(site["preview_version"], "1.8.0-beta.1")
            self.assertEqual(site["release_notes_markdown"], "新说明")
            self.assertEqual(site["download_url"], "/downloads/launcher.zip")
            self.assertEqual(site["download_sha256"], "a" * 64)
            self.assertEqual(site["docs"], {"zh-CN": "# 文档\n\n内容"})
            self.assertEqual(site["announcement_title"], default_site()["announcement_title"])

            (data_dir / "site.json").write_text(
                json.dumps(
                    {
                        "version": "bad version!",
                        "download_url": "http://insecure.example.test/a.zip",
                        "download_sha256": "1234",
                        "preview_version": None,
                        "docs": {},
                    }
                ),
                encoding="utf-8",
            )
            site = load_site(data_dir)
            defaults = default_site()
            self.assertEqual(site["version"], defaults["version"])
            self.assertEqual(site["preview_version"], "")
            self.assertEqual(site["download_url"], "")
            self.assertEqual(site["download_sha256"], "")
            self.assertEqual(site["docs"], {"zh-CN": ""})

            (data_dir / "site.json").write_text("{not-json", encoding="utf-8")
            self.assertEqual(load_site(data_dir), default_site())

            (data_dir / "site.json").write_text("[]", encoding="utf-8")
            self.assertEqual(load_site(data_dir), default_site())

    def test_load_settings_from_environment(self) -> None:
        with tempfile.TemporaryDirectory(prefix="fufu-env-", dir=TEMP_ROOT) as temp:
            data_dir = Path(temp)
            (data_dir / "site.json").write_text(json.dumps({"version": "1.7.5-standalone.1"}), encoding="utf-8")
            settings = load_settings(
                {
                    "FUFU_BIND_HOST": "127.0.0.1",
                    "FUFU_BIND_PORT": "9090",
                    "FUFU_PUBLIC_BASE_URL": "https://fufu.example.test/",
                    "FUFU_DATA_DIR": str(data_dir),
                }
            )
            self.assertEqual(settings.bind_host, "127.0.0.1")
            self.assertEqual(settings.bind_port, 9090)
            self.assertEqual(settings.public_base_url, "https://fufu.example.test")
            self.assertEqual(settings.data_dir, data_dir.resolve())
            self.assertEqual(settings.site["version"], "1.7.5-standalone.1")
            self.assertEqual(settings.public_url("Update.html"), "https://fufu.example.test/Update.html")

        defaults = load_settings({})
        self.assertEqual(defaults.bind_host, "0.0.0.0")
        self.assertEqual(defaults.bind_port, 8080)
        self.assertEqual(defaults.public_base_url, DEFAULT_PUBLIC_BASE_URL)

        for bad_env in (
            {"FUFU_BIND_PORT": "not-a-port"},
            {"FUFU_BIND_PORT": "70000"},
            {"FUFU_PUBLIC_BASE_URL": "ftp://bad.example"},
        ):
            with self.subTest(bad_env=bad_env):
                with self.assertRaises(ValueError):
                    load_settings(bad_env)


if __name__ == "__main__":
    unittest.main(verbosity=2)
