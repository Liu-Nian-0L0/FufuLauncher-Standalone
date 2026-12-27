"""Repository-level checks for deployment files and retired host names."""

from __future__ import annotations

import os
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SERVER_DIR = PROJECT_ROOT / "server"
DEPLOY_DIR = PROJECT_ROOT / "deploy"


def retired_host_fragments() -> list[bytes]:
    # Built at runtime so this test file itself never contains the literals.
    return [
        ("fufu" + ".skin").encode("ascii"),
        ("fu1" + ".fun").encode("ascii"),
        ("fufu" + ".fun").encode("ascii"),
        ("data." + "fufu" + ".skin").encode("ascii"),
    ]


class RepositoryContractTests(unittest.TestCase):
    def test_no_old_first_party_hosts_under_server_or_deploy(self) -> None:
        fragments = retired_host_fragments()
        files = [
            path
            for base in (SERVER_DIR, DEPLOY_DIR)
            for path in base.rglob("*")
            if path.is_file() and "__pycache__" not in path.parts
        ]
        self.assertTrue(files)
        offenders: list[str] = []
        for path in files:
            data = path.read_bytes().lower()
            for fragment in fragments:
                if fragment in data:
                    offenders.append(f"{path.relative_to(PROJECT_ROOT)} contains a retired host")
        self.assertEqual(offenders, [], "\n".join(offenders))

    def test_required_deploy_files_exist(self) -> None:
        for relative in (
            "deploy/Dockerfile",
            "deploy/docker-compose.yml",
            "deploy/Caddyfile",
            "deploy/.env.example",
            "deploy/.gitignore",
            "deploy/README.md",
            ".dockerignore",
        ):
            with self.subTest(relative=relative):
                self.assertTrue((PROJECT_ROOT / relative).is_file(), relative)

    def test_dockerfile_hardening_and_zero_dependencies(self) -> None:
        text = (DEPLOY_DIR / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("FROM python:3.12-slim", text)
        self.assertIn("COPY server/ /app/", text)
        self.assertIn("USER 10001:10001", text)
        self.assertIn("HEALTHCHECK", text)
        self.assertIn("/healthz", text)
        self.assertIn("EXPOSE 8080", text)
        self.assertIn("FUFU_DATA_DIR=/app/data", text)
        self.assertIn("FUFU_PUBLIC_BASE_URL", text)
        lower = text.lower()
        self.assertNotIn("pip install", lower)
        self.assertNotIn("flask", lower)
        self.assertNotIn("fastapi", lower)
        self.assertNotIn("curl ", lower)
        self.assertNotIn("apt-get", lower)

    def test_dockerignore_is_minimal(self) -> None:
        text = (PROJECT_ROOT / ".dockerignore").read_text(encoding="utf-8")
        for expected in ("client/", "_extract/", "docs/", ".git", "artifacts/", "upstream-snapshot.zip"):
            with self.subTest(expected=expected):
                self.assertIn(expected, text)
        rules = [line.strip() for line in text.splitlines() if line.strip() and not line.strip().startswith("#")]
        self.assertNotIn("server/", rules)
        self.assertNotIn("server", rules)
        self.assertNotIn("deploy/", rules)
        self.assertNotIn("deploy/Dockerfile", text)

    def test_compose_shape_and_exposure(self) -> None:
        text = (DEPLOY_DIR / "docker-compose.yml").read_text(encoding="utf-8")
        self.assertNotIn("\nversion:", text)
        for expected in (
            "  api:",
            "  caddy:",
            "context: ..",
            "dockerfile: deploy/Dockerfile",
            "image: caddy:2.8-alpine",
            "expose:",
            '- "8080"',
            "restart: unless-stopped",
            "condition: service_healthy",
            "FUFU_PUBLIC_BASE_URL",
            "FUFU_DATA_DIR: /app/data",
            "mem_limit: 128m",
            "mem_limit: 256m",
            "caddy_data:",
            "caddy_config:",
            '- "443:443"',
            '- "443:443/udp"',
            "read_only: true",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, text)
        self.assertNotIn("80:80", text)
        self.assertNotIn('":80"', text)
        self.assertNotIn("FUFU_ADMIN_TOKEN", text)
        # API must not publish host ports: only the caddy service has ports:.
        self.assertEqual(text.count("    ports:"), 1)
        caddy_part = text.split("  caddy:", 1)[1]
        self.assertIn("    ports:", caddy_part)
        api_part = text.split("  api:", 1)[1].split("  caddy:", 1)[0]
        self.assertNotIn("    ports:", api_part)
        self.assertIn("    expose:", api_part)

    def test_caddyfile_uses_tls_alpn_and_hardening(self) -> None:
        text = (DEPLOY_DIR / "Caddyfile").read_text(encoding="utf-8")
        for expected in (
            "admin off",
            "https://{$FUFU_DOMAIN}",
            "issuer acme",
            "disable_http_challenge",
            "reverse_proxy api:8080",
            "handle_path /downloads/*",
            "file_server",
            'X-Content-Type-Options "nosniff"',
            'Referrer-Policy "no-referrer"',
            "Content-Security-Policy",
            "frame-ancestors 'none'",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, text)
        self.assertNotIn("auto_https off", text)
        self.assertNotIn("http://", text)
        # Cheap structural sanity check for balanced directive blocks.
        self.assertEqual(text.count("{"), text.count("}"), "unbalanced braces in Caddyfile")

    def test_env_example_and_gitignore_placeholders(self) -> None:
        env_example = (DEPLOY_DIR / ".env.example").read_text(encoding="utf-8")
        self.assertIn("FUFU_DOMAIN=launcher.example.org", env_example)
        self.assertNotIn("FUFU_ADMIN_TOKEN", env_example)
        self.assertNotIn("sk-", env_example)
        gitignore = (DEPLOY_DIR / ".gitignore").read_text(encoding="utf-8").splitlines()
        self.assertIn(".env", gitignore)
        self.assertIn("data/", gitignore)
        # Never ship a real deploy/.env file in the source tree. A running
        # deployment intentionally keeps its owner-only env file next to the
        # Compose project, so the operator sets this flag only on that host.
        if os.environ.get("FUFU_TEST_DEPLOYED") == "1":
            self.assertTrue((DEPLOY_DIR / ".env").is_file())
        else:
            self.assertFalse((DEPLOY_DIR / ".env").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
