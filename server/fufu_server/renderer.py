"""HTML rendering for public pages. All configured text is escaped."""

from __future__ import annotations

import html
import re
from typing import Any

from .config import Settings

_HEADING_RE = re.compile(r"^(#{1,4})\s+(.+)$")
_BULLET_RE = re.compile(r"^[-*]\s+(.+)$")
_BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
_CODE_SPAN_RE = re.compile(r"`([^`]+)`")

_PAGE_STYLE = """
body { margin: 0; font-family: "Segoe UI", "Microsoft YaHei", "PingFang SC", sans-serif; color: #1f2430; background: #f6f7fb; line-height: 1.7; }
main { max-width: 760px; margin: 0 auto; padding: 40px 24px; }
article { background: #ffffff; border: 1px solid #e3e6ef; border-radius: 14px; padding: 28px 32px; }
h1 { font-size: 1.7rem; margin-top: 0; }
h2 { font-size: 1.25rem; }
code { background: #f0f2f8; border-radius: 4px; padding: 1px 5px; font-family: Consolas, monospace; }
ul { padding-left: 1.4em; }
.muted { color: #5b6476; font-size: 0.92rem; }
""".strip()


def escape_text(value: Any) -> str:
    """Escape a value for use in HTML text or a quoted attribute."""
    return html.escape(str(value), quote=True)


def _inline_markdown(text: str) -> str:
    """Escape first, then add only strong/code inline markup."""
    escaped = html.escape(text, quote=True)
    escaped = _BOLD_RE.sub(r"<strong>\1</strong>", escaped)
    escaped = _CODE_SPAN_RE.sub(r"<code>\1</code>", escaped)
    return escaped


def markdown_to_html(source: str) -> str:
    """Render a small, safe Markdown subset to HTML.

    Supported: paragraphs (one line break per line), bullets, ATX headings
    levels 1-4 (rendered as h2-h5 under the page title), fenced code blocks, and
    inline **strong** / `code`. Raw HTML is always escaped.
    """
    lines = str(source or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    output: list[str] = []
    paragraph: list[str] = []
    bullets: list[str] = []
    code_lines: list[str] = []
    in_code = False

    def flush_paragraph() -> None:
        if paragraph:
            output.append("<p>" + "<br>".join(_inline_markdown(line) for line in paragraph) + "</p>")
            paragraph.clear()

    def flush_bullets() -> None:
        if bullets:
            output.append("<ul>" + "".join(f"<li>{_inline_markdown(item)}</li>" for item in bullets) + "</ul>")
            bullets.clear()

    for line in lines:
        stripped = line.strip()
        if in_code:
            if stripped.startswith("```"):
                output.append("<pre><code>" + html.escape("\n".join(code_lines), quote=False) + "</code></pre>")
                code_lines.clear()
                in_code = False
            else:
                code_lines.append(line)
            continue
        if stripped.startswith("```"):
            flush_paragraph()
            flush_bullets()
            in_code = True
            continue
        if not stripped:
            flush_paragraph()
            flush_bullets()
            continue
        heading = _HEADING_RE.match(stripped)
        if heading:
            flush_paragraph()
            flush_bullets()
            level = min(6, len(heading.group(1)) + 1)
            output.append(f"<h{level}>{_inline_markdown(heading.group(2).strip())}</h{level}>")
            continue
        bullet = _BULLET_RE.match(stripped)
        if bullet:
            flush_paragraph()
            bullets.append(bullet.group(1))
            continue
        if bullets:
            flush_bullets()
        paragraph.append(stripped)

    if in_code:
        output.append("<pre><code>" + html.escape("\n".join(code_lines), quote=False) + "</code></pre>")
    flush_paragraph()
    flush_bullets()
    return "\n".join(output)


def _document(title: str, body: str, *, styled: bool = False) -> str:
    style = f"<style>\n{_PAGE_STYLE}\n</style>\n" if styled else ""
    return (
        "<!DOCTYPE html>\n"
        '<html lang="zh-CN">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{escape_text(title)}</title>\n"
        f"{style}"
        "</head>\n"
        "<body>\n"
        f"{body}\n"
        "</body>\n"
        "</html>\n"
    )


def _resolved_download_href(settings: Settings, download_url: str) -> str:
    if download_url.startswith("/"):
        return settings.public_url(download_url.lstrip("/"))
    return download_url


def _download_block(settings: Settings, download_url: str, sha256: str) -> str:
    if not download_url:
        return "<p>更新包尚未上传，暂不提供下载地址与 SHA-256。</p>"
    href = _resolved_download_href(settings, download_url)
    safe_href = escape_text(href)
    parts = [
        f'<p>下载地址：<a href="{safe_href}" rel="noopener noreferrer">{safe_href}</a></p>'
    ]
    if sha256:
        parts.append(f"<p>SHA-256：<code>{escape_text(sha256)}</code></p>")
    else:
        parts.append("<p>SHA-256：尚未提供。</p>")
    return "\n".join(parts)


def _render_update_page(
    settings: Settings,
    *,
    version: str,
    notes_markdown: str,
    download_url: str,
    download_sha256: str,
    published_at: str,
    prerelease: bool,
) -> str:
    site_title = settings.site["site_title"]
    if prerelease:
        title = f"{site_title} · 预发布版本 {version}"
        heading = f"{site_title} · 预发布版本 {version}"
    else:
        title = f"{site_title} · {version}"
        heading = f"{site_title} · {version}"

    chunks = ["<article>", f"<h1>{escape_text(heading)}</h1>"]
    if not prerelease:
        chunks.append(f"<p>当前版本：{escape_text(version)}</p>")
        if published_at:
            chunks.append(f"<p>发布时间（UTC）：{escape_text(published_at)}</p>")
    else:
        chunks.append(f"<p>预发布版本：{escape_text(version)}</p>")

    notes_html = markdown_to_html(notes_markdown)
    if notes_html:
        chunks.append('<section class="release-notes">')
        chunks.append(notes_html)
        chunks.append("</section>")
    else:
        chunks.append("<p>暂无更新说明。</p>")

    chunks.append(_download_block(settings, download_url, download_sha256))
    chunks.append("<p>由自有服务器提供。</p>")
    chunks.append("</article>")
    return _document(title, "\n".join(chunks))


def render_update_html(settings: Settings, *, preview: bool = False) -> str:
    """Render Update.html (preview=False) or UpdatePre.html (preview=True)."""
    site = settings.site
    if preview:
        preview_version = site["preview_version"]
        if not preview_version:
            title = f"{site['site_title']} · 预发布版本"
            body = (
                "<article>\n"
                f"<h1>{escape_text(title)}</h1>\n"
                "<p>当前没有可用的预发布版本。</p>\n"
                "<p>由自有服务器提供。</p>\n"
                "</article>"
            )
            return _document(title, body)
        return _render_update_page(
            settings,
            version=preview_version,
            notes_markdown=site["preview_notes_markdown"],
            download_url=site["download_url"],
            download_sha256=site["download_sha256"],
            published_at=site["published_at"],
            prerelease=True,
        )
    return _render_update_page(
        settings,
        version=site["version"],
        notes_markdown=site["release_notes_markdown"],
        download_url=site["download_url"],
        download_sha256=site["download_sha256"],
        published_at=site["published_at"],
        prerelease=False,
    )


def render_announcement_html(settings: Settings) -> str:
    """Render the administrator-configured notice as a stable article page."""
    site = settings.site
    title = str(site["announcement_title"])
    notes_html = markdown_to_html(site["announcement_markdown"])
    chunks = [
        "<article>",
        f"<h1>{escape_text(title)}</h1>",
    ]
    if notes_html:
        chunks.append('<section class="announcement-body">')
        chunks.append(notes_html)
        chunks.append("</section>")
    else:
        chunks.append("<p>暂无公告内容。</p>")
    chunks.append("<p>由自有服务器提供。</p>")
    chunks.append("</article>")
    return _document(title, "\n".join(chunks))


def render_support_html(settings: Settings) -> str:
    """Static, script-free support page; no dead legacy community links."""
    site_title = settings.site["site_title"]
    body = (
        "<main>\n<article>\n"
        "<h1>支持与反馈</h1>\n"
        f"<p>这是 <strong>{escape_text(site_title)}</strong> 的独立版本。更新、公告与插件文件均由当前服务器提供。</p>\n"
        "<h2>仍然可用的功能</h2>\n"
        "<ul>\n"
        "<li>启动器更新源与更新说明</li>\n"
        "<li>服务器公告</li>\n"
        "<li>插件配置基线与离线插件包下载（以实际已上传的文件为准）</li>\n"
        "</ul>\n"
        "<h2>已停用的旧服务</h2>\n"
        "<p>旧版社区、插件商店、云同步、账号系统、遥测与开发者门户均已停用。本版本不提供在线账号或云端数据服务。</p>\n"
        "<h2>如何获取帮助</h2>\n"
        "<p>请通过部署此服务器的维护者提供的渠道反馈问题，并在反馈中附上启动器版本、问题现象与发生时间。不要发送账号密码或其他敏感信息。</p>\n"
        '<p class="muted">由自有服务器提供。</p>\n'
        "</article>\n</main>"
    )
    return _document("支持与反馈 · " + site_title, body, styled=True)


def render_status_html(settings: Settings, checked_at: str) -> str:
    """Render a truthful, point-in-time status page without scripts."""
    site_title = settings.site["site_title"]
    docs_zh = str(settings.site.get("docs", {}).get("zh-CN", "") or "").strip()
    docs_label = "已配置" if docs_zh else "未配置（已停用）"
    body = (
        "<main>\n<article>\n"
        "<h1>服务状态</h1>\n"
        f"<p>站点：{escape_text(site_title)}</p>\n"
        "<p>后端进程：运行中（此页面由后端实时生成）</p>\n"
        "<p>当前版本：" + escape_text(settings.site["version"]) + "</p>\n"
        f'<p class="muted">检查时间（UTC）：{escape_text(checked_at)}</p>\n'
        "<h2>功能状态</h2>\n"
        "<ul>\n"
        "<li>更新源（Update.json / Update.html）：已启用</li>\n"
        "<li>公告：已启用</li>\n"
        "<li>插件与静态资产下载：按服务器公开数据目录中实际存在的文件提供</li>\n"
        f"<li>帮助文档：{docs_label}</li>\n"
        "<li>账号、云同步、遥测、插件商店、开发者门户：已停用</li>\n"
        "</ul>\n"
        '<p class="muted">本页面仅反映后端进程在生成页面时的状态，不代表任何外部服务的可用性。</p>\n'
        '<p class="muted">由自有服务器提供。</p>\n'
        "</article>\n</main>"
    )
    return _document("服务状态 · " + site_title, body, styled=True)


def docs_config(docs_markdown: str) -> list[dict]:
    """Return the legacy docs-config shape for the optional zh-CN help."""
    if not str(docs_markdown or "").strip():
        return []
    return [
        {
            "category": "帮助文档",
            "items": [
                {
                    "title": "芙芙启动器独立版帮助",
                    "file": "index.md",
                    "author": "芙芙启动器",
                }
            ],
        }
    ]
