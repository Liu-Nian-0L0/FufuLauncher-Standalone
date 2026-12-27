"""Runtime configuration for the FufuLauncher standalone backend.

Everything in this module is standard-library only. Configuration comes from
environment variables plus an optional, read-only ``site.json`` in the data
directory. There is no admin API, no database, and no network access here.
"""

from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping
from urllib.parse import urlsplit

SERVICE_NAME = "fufu-standalone"
SERVER_VERSION = "1.0.0"
DEFAULT_PUBLIC_BASE_URL = "http://127.0.0.1:8765"
DEFAULT_VERSION = "1.7.3.1-standalone.1"

PACKAGE_DIR = Path(__file__).resolve().parent
SERVER_DIR = PACKAGE_DIR.parent
PROJECT_ROOT = SERVER_DIR.parent
DEFAULT_DATA_DIR = PROJECT_ROOT / "deploy" / "data"
SEED_PUBLIC_DIR = SERVER_DIR / "seed_public"

LOGGER = logging.getLogger("fufu_server.config")

MAX_VERSION_LENGTH = 64
MAX_TEXT_LENGTH = 20_000
MAX_DOCS_LENGTH = 60_000
MAX_URL_LENGTH = 2_048

DEFAULT_DOCS_ZH = """# 芙芙启动器独立版帮助

欢迎使用芙芙启动器独立版。本版本由自有服务器提供公共公告、协议文本与公开背景资源，与上游开发者运营的在线服务无关。

## 公告与公开资源

- 启动器从自建服务器读取公告，并在应用内显示。
- 用户协议文本和背景图片来自同一服务器的公开静态目录；这些资源不包含可执行脚本。

## 当前停用或暂未迁移的功能

- 在线更新、插件商店、云同步、遥测与开发者门户在本独立版中默认停用。
- 不提供在线安装包下载，也不使用原开发者的代码签名信任服务。
- 游戏账号登录、游戏公告、游戏下载与启动服务仍由游戏官方服务器提供，适用其自身的条款。

## 本地数据

启动器设置与缓存保存在你自己的设备上。更多说明由项目维护者随源码提供。
"""

DEFAULT_RELEASE_NOTES = """### 独立版构建说明

- 公共公告、协议文本与背景资源由本项目自己的服务器提供。
- 在线更新、插件商店、云同步、遥测与开发者门户已停用或暂未迁移。
- 本页面仅展示构建说明，不提供可下载的在线更新包。

### 说明

当前版本信息以本机发布文件与项目文档为准。
"""

DEFAULT_ANNOUNCEMENT = """欢迎使用芙芙启动器独立版。

- 公共公告、协议文本与背景图片由本项目自己的服务器提供。
- 在线更新、插件商店、云同步、遥测与开发者门户当前默认停用。
- 游戏官方账号、游戏公告、游戏下载与启动仍连接游戏公司自己的服务。
- 启动器的本地设置与缓存保存在你自己的电脑上。

原开发者运营的社区与在线服务已不可用，其可用性不在本软件承诺范围内。请支持你所在地的官方正版游戏。
"""

_VERSION_RE = re.compile(r"^[0-9A-Za-z][0-9A-Za-z._+-]{0,63}$")
_ANNOUNCEMENT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


def default_site() -> dict:
    """Return a fresh copy of the built-in site configuration."""
    return {
        "site_title": "芙芙启动器 · 独立版",
        "version": DEFAULT_VERSION,
        "preview_version": "",
        "release_notes_markdown": DEFAULT_RELEASE_NOTES,
        "preview_notes_markdown": "",
        "download_url": "",
        "download_sha256": "",
        "published_at": "2026-12-24T00:00:00Z",
        "announcement_title": "欢迎使用芙芙启动器独立版",
        "announcement_markdown": DEFAULT_ANNOUNCEMENT,
        "announcement_id": "2026-12-24-standalone-welcome",
        "docs": {"zh-CN": DEFAULT_DOCS_ZH},
    }


def normalize_public_base_url(value: str) -> str:
    """Validate the configured public base URL and strip trailing slashes."""
    if not isinstance(value, str):
        raise ValueError("public base URL must be a string")
    candidate = value.strip()
    if not candidate or len(candidate) > MAX_URL_LENGTH:
        raise ValueError("public base URL is empty or too long")
    if _CONTROL_RE.search(candidate) or any(ch.isspace() for ch in candidate):
        raise ValueError("public base URL contains whitespace or control characters")
    parsed = urlsplit(candidate)
    if parsed.scheme.lower() not in ("http", "https"):
        raise ValueError("public base URL must use http or https")
    if not parsed.hostname or parsed.username is not None or parsed.password is not None:
        raise ValueError("public base URL must contain a host and no credentials")
    if parsed.query or parsed.fragment:
        raise ValueError("public base URL must not contain a query or fragment")
    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError("public base URL has an invalid port") from exc
    if port is not None and not 1 <= port <= 65535:
        raise ValueError("public base URL has an invalid port")
    return candidate.rstrip("/")


def validate_download_url(value: str) -> str:
    """Allow an empty value, an https URL, or a same-origin absolute path."""
    if not isinstance(value, str):
        raise ValueError("download_url must be a string")
    candidate = value.strip()
    if not candidate:
        return ""
    if len(candidate) > MAX_URL_LENGTH:
        raise ValueError("download_url is too long")
    if _CONTROL_RE.search(candidate) or any(ch.isspace() for ch in candidate):
        raise ValueError("download_url contains whitespace or control characters")
    if "\\" in candidate:
        raise ValueError("download_url must not contain backslashes")
    if candidate.startswith("/"):
        if candidate.startswith("//") or "?" in candidate or "#" in candidate:
            raise ValueError("relative download_url must be a plain same-origin path")
        segments = candidate.split("/")[1:]
        if any(segment in ("", ".", "..") for segment in segments):
            raise ValueError("relative download_url contains an empty or dot segment")
        return candidate
    parsed = urlsplit(candidate)
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        raise ValueError("download_url must be empty, https, or a same-origin path")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("download_url must not contain credentials")
    try:
        _ = parsed.port
    except ValueError as exc:
        raise ValueError("download_url has an invalid port") from exc
    return candidate


def _validated_string(
    key: str,
    value: object,
    current: str,
    *,
    max_length: int,
    allow_empty: bool,
) -> str:
    if not isinstance(value, str):
        LOGGER.warning("site.json: %s has the wrong type; keeping default", key)
        return current
    text = value.strip() if key in ("version", "preview_version", "published_at") else value
    if (not allow_empty and not text.strip()) or len(text) > max_length:
        LOGGER.warning("site.json: %s is empty or too long; keeping default", key)
        return current
    return text


def _merge_site_config(raw: object, base: dict) -> dict:
    if not isinstance(raw, dict):
        LOGGER.warning("site.json: top-level value must be an object; using defaults")
        return base

    merged = {key: (dict(value) if isinstance(value, dict) else value) for key, value in base.items()}
    unknown = sorted(set(raw) - set(base))
    if unknown:
        LOGGER.warning("site.json: ignoring unknown fields: %s", ", ".join(unknown))

    for key in ("site_title", "announcement_title"):
        if key in raw:
            merged[key] = _validated_string(
                key, raw[key], merged[key], max_length=160, allow_empty=False
            )
    for key in ("release_notes_markdown", "preview_notes_markdown", "announcement_markdown"):
        if key in raw:
            merged[key] = _validated_string(
                key, raw[key], merged[key], max_length=MAX_TEXT_LENGTH, allow_empty=True
            )
    if "published_at" in raw:
        merged["published_at"] = _validated_string(
            "published_at", raw["published_at"], merged["published_at"], max_length=40, allow_empty=True
        )

    for key, allow_empty in (("version", False), ("preview_version", True)):
        if key in raw:
            value = raw[key]
            candidate = value.strip() if isinstance(value, str) else None
            if candidate is None or (candidate == "" and not allow_empty) or not _VERSION_RE.fullmatch(candidate):
                LOGGER.warning("site.json: invalid %s; keeping default", key)
            else:
                merged[key] = candidate

    if "download_url" in raw:
        try:
            merged["download_url"] = validate_download_url(raw["download_url"])
        except ValueError as exc:
            LOGGER.warning("site.json: invalid download_url (%s); keeping default", exc)

    if "download_sha256" in raw:
        value = raw["download_sha256"]
        candidate = value.strip() if isinstance(value, str) else None
        if candidate == "":
            merged["download_sha256"] = ""
        elif candidate is not None and _SHA256_RE.fullmatch(candidate):
            merged["download_sha256"] = candidate.lower()
        else:
            LOGGER.warning("site.json: invalid download_sha256; keeping default")

    if "announcement_id" in raw:
        value = raw["announcement_id"]
        candidate = value.strip() if isinstance(value, str) else None
        if candidate is not None and _ANNOUNCEMENT_ID_RE.fullmatch(candidate):
            merged["announcement_id"] = candidate
        else:
            LOGGER.warning("site.json: invalid announcement_id; keeping default")

    if "docs" in raw:
        docs = raw["docs"]
        if not isinstance(docs, dict):
            LOGGER.warning("site.json: docs must be an object; keeping default docs")
        else:
            extra_keys = sorted(set(docs) - {"zh-CN"})
            if extra_keys:
                LOGGER.warning("site.json: ignoring unsupported docs languages: %s", ", ".join(extra_keys))
            zh = docs.get("zh-CN", "")
            if isinstance(zh, str) and len(zh) <= MAX_DOCS_LENGTH:
                merged["docs"] = {"zh-CN": zh}
            else:
                LOGGER.warning("site.json: docs.zh-CN must be a bounded string; keeping default docs")

    return merged


def load_site(data_dir: Path, logger: logging.Logger | None = None) -> dict:
    """Load the optional ``site.json``; fall back to safe defaults on error."""
    del logger  # Kept in the signature for callers that pass a custom logger.
    base = default_site()
    path = Path(data_dir) / "site.json"
    try:
        if not path.is_file():
            return base
        if path.stat().st_size > 256 * 1024:
            LOGGER.warning("site.json is larger than 256 KiB; using defaults")
            return base
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        LOGGER.warning("could not read site.json (%s); using defaults", type(exc).__name__)
        return base
    return _merge_site_config(raw, base)


@dataclass(frozen=True)
class Settings:
    """Immutable runtime settings. Tests may construct this directly."""

    bind_host: str = "0.0.0.0"
    bind_port: int = 8080
    public_base_url: str = DEFAULT_PUBLIC_BASE_URL
    data_dir: Path = field(default_factory=lambda: DEFAULT_DATA_DIR)
    seed_public_dir: Path = field(default_factory=lambda: SEED_PUBLIC_DIR)
    site: dict = field(default_factory=default_site)

    @property
    def public_dir(self) -> Path:
        return Path(self.data_dir) / "public"

    def public_url(self, path: str) -> str:
        return f"{self.public_base_url.rstrip('/')}/{path.lstrip('/')}"


def load_settings(environ: Mapping[str, str] | None = None) -> Settings:
    """Build Settings from environment variables; raises ValueError if invalid."""
    env = os.environ if environ is None else environ

    host = (env.get("FUFU_BIND_HOST") or "0.0.0.0").strip() or "0.0.0.0"
    port_text = (env.get("FUFU_BIND_PORT") or "8080").strip()
    try:
        port = int(port_text, 10)
    except ValueError as exc:
        raise ValueError("FUFU_BIND_PORT must be an integer") from exc
    if not 0 <= port <= 65535:
        raise ValueError("FUFU_BIND_PORT must be between 0 and 65535")

    base = normalize_public_base_url(env.get("FUFU_PUBLIC_BASE_URL") or DEFAULT_PUBLIC_BASE_URL)

    data_text = (env.get("FUFU_DATA_DIR") or "").strip()
    if data_text:
        data_dir = Path(data_text).expanduser()
        if not data_dir.is_absolute():
            data_dir = Path.cwd() / data_dir
        data_dir = data_dir.resolve()
    else:
        data_dir = DEFAULT_DATA_DIR

    site = load_site(data_dir)
    return Settings(
        bind_host=host,
        bind_port=port,
        public_base_url=base,
        data_dir=data_dir,
        seed_public_dir=SEED_PUBLIC_DIR,
        site=site,
    )
