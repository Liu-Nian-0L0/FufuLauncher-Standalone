"""Minimal, dependency-free HTTP server for FufuLauncher standalone.

Public routes are an explicit allow-list. The server never derives a file path
from an arbitrary URL: most routes map to fixed files beneath the operator's
public data directory (or bundled seed assets); only ``/backgrounds/*`` accepts
a constrained, validated relative image path. There is no admin API and no
write path in this build.
"""

from __future__ import annotations

import json
import logging
import os
import re
import secrets
import signal
import sys
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

from .config import (
    SERVICE_NAME,
    SERVER_VERSION,
    Settings,
    load_settings,
)
from .renderer import (
    docs_config,
    render_announcement_html,
    render_status_html,
    render_support_html,
    render_update_html,
)

LOGGER = logging.getLogger("fufu_server")
ACCESS_LOGGER = logging.getLogger("fufu_server.access")

HTML_CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; "
    "form-action 'none'; frame-ancestors 'none'"
)

JSON_CONTENT_TYPE = "application/json; charset=utf-8"
TEXT_CONTENT_TYPE = "text/plain; charset=utf-8"
HTML_CONTENT_TYPE = "text/html; charset=utf-8"
MARKDOWN_CONTENT_TYPE = "text/markdown; charset=utf-8"

# Fixed public routes -> (path relative to public/, Content-Type).
FIXED_PUBLIC_FILES: dict[str, tuple[str, str]] = {
    "/media/BgVideo.mp4": ("media/BgVideo.mp4", "video/mp4"),
    "/media/BgMusic.wav": ("media/BgMusic.wav", "audio/wav"),
    "/assets/icon.png": ("assets/icon.png", "image/png"),
    "/agreement/readme.txt": ("agreement/readme.txt", TEXT_CONTENT_TYPE),
    "/agreement/zh-CN.txt": ("agreement/zh-CN.txt", TEXT_CONTENT_TYPE),
    "/agreement/en-US.txt": ("agreement/en-US.txt", TEXT_CONTENT_TYPE),
}


BACKGROUNDS_PREFIX = "/backgrounds/"
_BACKGROUND_SEGMENT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_BACKGROUND_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif"}
_BACKGROUND_MIME = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".avif": "image/avif",
}
MAX_BACKGROUND_SEGMENTS = 4
MAX_BACKGROUND_REL_LENGTH = 240
MAX_RANDOM_BACKGROUND_BYTES = 20 * 1024 * 1024
STREAM_CHUNK_SIZE = 64 * 1024


def utc_now_iso() -> str:
    """Current UTC time as ISO 8601 with a trailing Z."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _resolve_effective_file(settings: Settings, relative: str) -> Path | None:
    """Resolve a server-chosen relative path in public/ first, then seed/.

    The returned path must resolve inside its own base directory. ``relative``
    must never originate directly from untrusted URL input.
    """
    for base in (settings.public_dir, settings.seed_public_dir):
        try:
            base_resolved = Path(base).resolve()
            candidate = (base_resolved / relative).resolve()
            candidate.relative_to(base_resolved)
        except (OSError, ValueError):
            continue
        if candidate.is_file():
            return candidate
    return None


def _resolve_background(settings: Settings, relative: str) -> tuple[Path, str] | None:
    """Validate and resolve a background image relative path, or return None."""
    if not relative or len(relative) > MAX_BACKGROUND_REL_LENGTH or "\\" in relative or "\x00" in relative:
        return None
    segments = relative.split("/")
    if not 1 <= len(segments) <= MAX_BACKGROUND_SEGMENTS:
        return None
    if any(not _BACKGROUND_SEGMENT_RE.fullmatch(segment) for segment in segments):
        return None
    suffix = Path(segments[-1]).suffix.lower()
    if suffix not in _BACKGROUND_EXTENSIONS:
        return None

    for root in (settings.public_dir, settings.seed_public_dir):
        try:
            base = (Path(root) / "backgrounds").resolve()
            candidate = base.joinpath(*segments).resolve()
            candidate.relative_to(base)
        except (OSError, ValueError):
            continue
        if candidate.is_file() and candidate.suffix.lower() in _BACKGROUND_EXTENSIONS:
            return candidate, _BACKGROUND_MIME[candidate.suffix.lower()]
    return None


def _select_random_background(settings: Settings, requested_type: str) -> tuple[Path, str] | None:
    """Pick one operator-uploaded background image for ``/backgrounds/?type=``.

    The real client requests the directory URL (not a listing): ``?type=home``,
    ``?type=cg`` or no query for all backgrounds. ``home/`` and ``cg/``
    subfolders are preferred for the typed variants; if that subfolder has no
    image yet, any uploaded background is returned rather than failing the UI.
    """
    candidates: dict[str, Path] = {}
    for root in (settings.public_dir, settings.seed_public_dir):
        try:
            base = (Path(root) / "backgrounds").resolve()
            if not base.is_dir():
                continue
            entries = list(base.rglob("*"))
        except OSError:
            continue
        for entry in entries:
            try:
                resolved = entry.resolve()
                resolved.relative_to(base)
                if not resolved.is_file():
                    continue
                suffix = resolved.suffix.lower()
                if suffix not in _BACKGROUND_MIME:
                    continue
                size = resolved.stat().st_size
                if size <= 0 or size > MAX_RANDOM_BACKGROUND_BYTES:
                    continue
                relative = resolved.relative_to(base).as_posix()
            except (OSError, ValueError):
                continue
            candidates.setdefault(relative, resolved)
    if not candidates:
        return None
    items = sorted(candidates.items(), key=lambda item: item[0])
    wanted = (requested_type or "").strip().lower()
    if wanted in ("home", "cg"):
        preferred = [
            item
            for item in items
            if any(part.lower() == wanted for part in item[0].split("/")[:-1])
        ]
        if preferred:
            items = preferred
    chosen = secrets.choice(items)[1]
    return chosen, _BACKGROUND_MIME[chosen.suffix.lower()]


class FufuHTTPServer(ThreadingHTTPServer):
    """Threading server with daemon request threads and explicit reuse."""

    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 128

    def __init__(self, settings: Settings, server_address: tuple[str, int]):
        self.settings = settings
        self.timeout = 0.25
        super().__init__(server_address, FufuRequestHandler)


class FufuRequestHandler(BaseHTTPRequestHandler):
    """HTTP/1.1 handler with an explicit route table and safe error replies."""

    server_version = "fufu-standalone"
    sys_version = ""
    protocol_version = "HTTP/1.1"

    # -- plumbing ---------------------------------------------------------

    @property
    def settings(self) -> Settings:
        return self.server.settings  # type: ignore[attr-defined]

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        # Never use the default stderr logger; it may include untrusted text.
        LOGGER.debug("http message: %s", format.replace("%", "%%"))

    def log_request(self, code: Any = "-", size: Any = "-") -> None:
        # Access logging is emitted once per request in _dispatch().
        return

    def log_error(self, format: str, *args: Any) -> None:  # noqa: A002
        LOGGER.warning("http error: %s", format.replace("%", "%%"))

    def version_string(self) -> str:
        return self.server_version

    def _is_head(self) -> bool:
        return getattr(self, "command", "") == "HEAD"

    def _write(self, data: bytes) -> None:
        if self._is_head():
            return
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True

    def _start_response(
        self,
        status: int,
        content_type: str,
        content_length: int,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        if content_length >= 0:
            self.send_header("Content-Length", str(content_length))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        if content_type.lower().startswith("text/html"):
            self.send_header("Content-Security-Policy", HTML_CSP)
        for name, value in (extra_headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self._status_sent = int(status)

    def _send_bytes(
        self,
        status: int,
        body: bytes,
        content_type: str,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self._start_response(status, content_type, len(body), extra_headers)
        self._write(body)

    def _send_json(
        self,
        status: int,
        payload: Any,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8") + b"\n"
        self._send_bytes(status, body, JSON_CONTENT_TYPE, extra_headers)

    def _send_error_json(
        self,
        status: int,
        code: str,
        message: str,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self._send_json(status, {"error": {"code": code, "message": message}}, extra_headers)

    def _send_html(self, status: int, document: str) -> None:
        self._send_bytes(status, document.encode("utf-8"), HTML_CONTENT_TYPE)

    def _send_file(self, path: Path, content_type: str) -> bool:
        """Stream a file. Returns False if it can no longer be opened."""
        try:
            file_obj = path.open("rb")
        except OSError:
            return False
        with file_obj:
            try:
                size = os.fstat(file_obj.fileno()).st_size
            except OSError:
                return False
            self._start_response(200, content_type, size)
            if self._is_head():
                return True
            while True:
                try:
                    chunk = file_obj.read(STREAM_CHUNK_SIZE)
                except OSError:
                    LOGGER.warning("failed while reading public file")
                    self.close_connection = True
                    break
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    self.close_connection = True
                    break
        return True

    def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
        """Replace the stdlib HTML error page with a header-complete JSON reply."""
        del explain
        # If a response has already begun, the only safe option is to stop.
        if getattr(self, "_status_sent", None) is not None or getattr(self, "_headers_buffer", None):
            self.close_connection = True
            return
        self.close_connection = True
        if not 400 <= int(code) <= 599:
            code = 500
        try:
            self._send_json(
                int(code),
                {"error": {"code": "http_error", "message": "请求格式无效。"}},
            )
        except OSError:
            pass

    # -- routing ----------------------------------------------------------

    def do_GET(self) -> None:  # noqa: N802
        self._dispatch("GET")

    def do_HEAD(self) -> None:  # noqa: N802
        self._dispatch("HEAD")

    def do_POST(self) -> None:  # noqa: N802
        self._dispatch("POST")

    def do_PUT(self) -> None:  # noqa: N802
        self._dispatch("PUT")

    def do_DELETE(self) -> None:  # noqa: N802
        self._dispatch("DELETE")

    def do_PATCH(self) -> None:  # noqa: N802
        self._dispatch("PATCH")

    def do_OPTIONS(self) -> None:  # noqa: N802
        self._dispatch("OPTIONS")

    def _safe_log_path(self) -> str:
        raw = getattr(self, "path", "") or ""
        raw = raw.split("?", 1)[0].split("#", 1)[0]
        cleaned = "".join(ch if 32 <= ord(ch) < 127 else "?" for ch in raw)[:200]
        return cleaned or "/"

    def _dispatch(self, method: str) -> None:
        self._status_sent: int | None = None
        log_path = self._safe_log_path()
        try:
            if method not in ("GET", "HEAD"):
                self._send_error_json(
                    405,
                    "method_not_allowed",
                    "仅支持 GET 与 HEAD 请求。",
                    {"Allow": "GET, HEAD"},
                )
                return
            self._route(method)
        except Exception:
            LOGGER.exception("unhandled error while handling %s %s", method, log_path)
            if getattr(self, "_status_sent", None) is None:
                try:
                    self._send_error_json(500, "internal_error", "服务器内部错误。")
                except OSError:
                    self.close_connection = True
            else:
                self.close_connection = True
        finally:
            status = getattr(self, "_status_sent", None) or 500
            ACCESS_LOGGER.info("access method=%s path=%s status=%s", method, log_path, status)

    def _route(self, method: str) -> None:
        del method
        settings = self.settings
        site = settings.site

        raw_target = self.path if isinstance(self.path, str) else ""
        raw_path = urlsplit(raw_target).path or "/"
        try:
            path = unquote(raw_path, errors="strict")
        except (UnicodeDecodeError, ValueError):
            self._send_error_json(404, "not_found", "资源不存在。")
            return
        if not path.startswith("/") or "\x00" in path or "\\" in path:
            self._send_error_json(404, "not_found", "资源不存在。")
            return

        # --- health and compatibility metadata --------------------------
        if path in ("/health", "/healthz"):
            self._send_json(
                200,
                {
                    "status": "ok",
                    "service": SERVICE_NAME,
                    "version": SERVER_VERSION,
                    "time": utc_now_iso(),
                },
            )
            return

        if path == "/Update.json":
            self._send_json(
                200,
                {
                    "Version": site["version"],
                    "updateInfoUrl": settings.public_url("Update.html"),
                    "PreReleaseVersion": site["preview_version"],
                    "PreReleaseUpdateInfoUrl": settings.public_url("UpdatePre.html"),
                },
            )
            return

        if path == "/announcement.json":
            self._send_json(200, {"Info": settings.public_url("notices/current.html")})
            return

        # --- rendered pages ---------------------------------------------
        if path == "/Update.html":
            self._send_html(200, render_update_html(settings, preview=False))
            return

        if path == "/UpdatePre.html":
            self._send_html(200, render_update_html(settings, preview=True))
            return

        if path == "/notices/current.html":
            self._send_html(200, render_announcement_html(settings))
            return

        if path == "/support.html":
            self._send_html(200, render_support_html(settings))
            return

        if path == "/status.html":
            self._send_html(200, render_status_html(settings, utc_now_iso()))
            return

        # --- optional help docs -----------------------------------------
        docs_zh = str((site.get("docs") or {}).get("zh-CN", "") or "").strip()

        if path == "/api/docs-config":
            self._send_json(200, docs_config(docs_zh))
            return

        if path in ("/api/docs/zh-CN", "/api/docs/zh-CN/", "/api/docs/zh-CN/index.md"):
            if not docs_zh:
                self._send_error_json(404, "docs_not_configured", "当前未配置帮助文档。")
                return
            self._send_bytes(200, (docs_zh + "\n").encode("utf-8"), MARKDOWN_CONTENT_TYPE)
            return

        if path == "/api/standalone/capabilities":
            self._send_json(
                200,
                {
                    "schema": 1,
                    "server": SERVICE_NAME,
                    "update_feed": True,
                    "announcements": True,
                    "plugin_store": False,
                    "cloud_sync": False,
                    "telemetry": False,
                    "auth": False,
                    "developer_portal": False,
                    "features": {
                        "update_download": True,
                        "update_html": True,
                        "announcement_html": True,
                        "plugin_download": False,
                        "plugin_config": False,
                        "legacy_assets": True,
                        "background_assets": True,
                        "support_page": True,
                        "status_page": True,
                        "help_docs": bool(docs_zh),
                        "admin_api": False,
                        "file_upload": False,
                    },
                },
            )
            return

        # --- static compatibility files ---------------------------------
        if path in FIXED_PUBLIC_FILES:
            relative, content_type = FIXED_PUBLIC_FILES[path]
            resolved = _resolve_effective_file(settings, relative)
            if resolved is None:
                self._send_error_json(404, "not_found", "资源不存在。")
                return
            if not self._send_file(resolved, content_type):
                self._send_error_json(404, "not_found", "资源不存在。")
            return

        if path in ("/backgrounds", "/backgrounds/"):
            query = parse_qs(urlsplit(raw_target).query, keep_blank_values=True)
            requested_type = (query.get("type") or [""])[0]
            selected = _select_random_background(settings, requested_type)
            if selected is None:
                self._send_error_json(404, "not_found", "资源不存在。")
                return
            selected_path, selected_type = selected
            if not self._send_file(selected_path, selected_type):
                self._send_error_json(404, "not_found", "资源不存在。")
            return

        if path.startswith(BACKGROUNDS_PREFIX):
            relative = path[len(BACKGROUNDS_PREFIX) :]
            found = _resolve_background(settings, relative)
            if found is None:
                self._send_error_json(404, "not_found", "资源不存在。")
                return
            background_path, content_type = found
            if not self._send_file(background_path, content_type):
                self._send_error_json(404, "not_found", "资源不存在。")
            return

        self._send_error_json(404, "not_found", "资源不存在。")


def create_server(
    settings: Settings,
    *,
    host: str | None = None,
    port: int | None = None,
) -> FufuHTTPServer:
    """Create (but do not start) a configured ThreadingHTTPServer."""
    bind_host = settings.bind_host if host is None else host
    bind_port = settings.bind_port if port is None else port
    return FufuHTTPServer(settings, (bind_host, int(bind_port)))


def serve_loop(server: FufuHTTPServer, stop_event: threading.Event) -> None:
    """Handle requests until stop_event is set (signal-friendly on all OSes)."""
    while not stop_event.is_set():
        try:
            server.handle_request()
        except OSError:
            if stop_event.is_set():
                break
            LOGGER.exception("accept loop error")
            # Avoid a tight spin if the listening socket is persistently broken.
            if hasattr(server, "socket") and server.socket is None:
                break


def main() -> int:
    """Console entry point."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        stream=sys.stdout,
    )
    try:
        settings = load_settings()
    except ValueError as exc:
        LOGGER.error("invalid configuration: %s", exc)
        return 2
    try:
        server = create_server(settings)
    except OSError as exc:
        LOGGER.error("cannot bind %s:%s: %s", settings.bind_host, settings.bind_port, exc)
        return 1

    stop_event = threading.Event()

    def _request_stop(signum: int, _frame: Any) -> None:
        LOGGER.info("received signal %s; shutting down", signum)
        stop_event.set()

    for sig_name in ("SIGTERM", "SIGINT"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            try:
                signal.signal(sig, _request_stop)
            except (ValueError, OSError):
                pass

    LOGGER.info(
        "listening on %s:%s public_base=%s data_dir=%s version=%s",
        server.server_address[0],
        server.server_address[1],
        settings.public_base_url,
        settings.data_dir,
        settings.site.get("version"),
    )
    try:
        serve_loop(server, stop_event)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        LOGGER.info("server stopped")
    return 0
