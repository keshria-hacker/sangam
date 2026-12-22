"""Prepare directly linked project assets for an isolated Design preview."""
import json
import re
from base64 import b64decode, b64encode
from html import escape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit


_MAX_HTML_BYTES = 1024 * 1024
_MAX_ASSET_BYTES = 4 * 1024 * 1024
_MAX_ASSET_REFERENCES = 64
_ATTR_NAME = re.compile(r"[a-zA-Z_:][a-zA-Z0-9_.:-]*\Z")
_IMAGE_TYPES = {
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
    ".webp": "image/webp", ".avif": "image/avif", ".ico": "image/x-icon", ".svg": "image/svg+xml",
}
_STYLES = {".css": "text/css"}
_SCRIPTS = {".js": "text/javascript"}
_CSS_ASSET_TYPES = {**_IMAGE_TYPES, ".woff": "font/woff", ".woff2": "font/woff2", ".ttf": "font/ttf"}
_CSS_TOKENS = re.compile(
    r"""/\*.*?(?:\*/|\Z)|"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|"""
    r"""(?<![\w-])url\(\s*(?:"(?P<double>[^"\\\r\n]+)"|'(?P<single>[^'\\\r\n]+)'|"""
    r"""(?P<bare>[^'"()\\\s]+))\s*\)""",
    re.IGNORECASE | re.DOTALL,
)


class _AssetRewriter(HTMLParser):
    def __init__(self, source: str, entry: Path, project: Path, inline: bool):
        super().__init__(convert_charrefs=False)
        self.source = source
        self.entry = entry
        self.project = project
        self.inline = inline
        self.replacements: list[tuple[int, int, str]] = []
        self.references = 0
        self.remaining = _MAX_ASSET_BYTES
        self.base_declared = False
        self.source_line = 1
        self.source_line_start = 0

    def handle_starttag(self, tag, attrs):
        self._rewrite(tag, attrs, ending=">")

    def handle_startendtag(self, tag, attrs):
        self._rewrite(tag, attrs, ending=" />")

    def _rewrite(self, tag, attrs, ending):
        if tag == "base":
            self.base_declared = True
        if self.base_declared or self.references >= _MAX_ASSET_REFERENCES or self.remaining <= 0:
            return
        if tag not in {"img", "link", "script"}:
            return
        values = dict(attrs)
        script_type = (values.get("type") or "").strip().lower()
        if tag == "link" and "stylesheet" in (values.get("rel") or "").lower().split():
            key, types = "href", _STYLES
        elif tag == "script" and script_type in ("", "text/javascript", "application/javascript"):
            key, types = "src", _SCRIPTS
        elif tag == "img" and not values.get("srcset"):
            key, types = "src", _IMAGE_TYPES
        else:
            return
        if not values.get(key) or sum(name == key for name, _ in attrs) != 1:
            return
        if any(not _ATTR_NAME.fullmatch(name) for name, _ in attrs):
            return
        data_url = self._asset_url(values[key], types, self.entry.parent)
        if data_url is None:
            return
        inline_tag = self.inline and (tag == "link" or ending == ">")
        replacement = self._inline_tag(tag, values, data_url) if inline_tag else None
        if replacement is None:
            encoded_attrs = []
            for name, value in attrs:
                if name == key:
                    value = data_url
                encoded_attrs.append(f' {name}' if value is None else f' {name}="{escape(value, quote=True)}"')
            replacement = f"<{tag}{''.join(encoded_attrs)}{ending}"
        line, column = self.getpos()
        while self.source_line < line:
            self.source_line_start = self.source.index("\n", self.source_line_start) + 1
            self.source_line += 1
        start = self.source_line_start + column
        end = start + len(self.get_starttag_text())
        self.replacements.append((start, end, replacement))

    @staticmethod
    def _inline_tag(tag: str, attrs: dict[str, str | None], data_url: str) -> str | None:
        if tag not in ("link", "script") or "integrity" in attrs or "nomodule" in attrs:
            return None
        try:
            source = b64decode(data_url.split(",", 1)[1]).decode("utf-8-sig")
        except UnicodeError:
            return None
        if tag == "link":
            if "disabled" in attrs or "alternate" in (attrs.get("rel") or "").lower().split():
                return None
            media = escape(attrs.get("media") or "all", quote=True)
            safe_css = re.sub(r"</style", lambda match: "<\\/" + match[0][2:], source, flags=re.IGNORECASE)
            return f'<style media="{media}">{safe_css}</style>'
        if "defer" in attrs or "async" in attrs:
            # Creating a script after parsing preserves classic script globals and load order.
            encoded = json.dumps(source).replace("<", "\\u003c")
            return ("<script>document.addEventListener('DOMContentLoaded', () => {"
                    "const element = document.createElement('script');"
                    f"element.textContent = {encoded}; document.head.append(element);"
                    "}, {once: true});")
        safe_js = re.sub(r"</script", lambda match: "<\\/" + match[0][2:], source, flags=re.IGNORECASE)
        return f"<script>{safe_js}"

    def _asset_url(self, value: str, types: dict[str, str], directory: Path) -> str | None:
        if self.references >= _MAX_ASSET_REFERENCES or self.remaining <= 0:
            return None
        self.references += 1
        try:
            url = urlsplit(value.strip())
            path = unquote(url.path)
            if url.scheme or url.netloc or url.fragment or not path or path.startswith("/") or "\\" in path:
                return None
            candidate = (directory / path).resolve()
            media_type = types.get(candidate.suffix.lower())
            if media_type is None or self.project not in candidate.parents or not candidate.is_file():
                return None
            with candidate.open("rb") as asset:
                content = asset.read(self.remaining + 1)
        except (OSError, RuntimeError, ValueError):
            return None
        if len(content) > self.remaining:
            return None
        self.remaining -= len(content)
        if media_type == "text/css":
            content = self._embed_css_assets(content, candidate.parent)
        return f"data:{media_type};base64,{b64encode(content).decode('ascii')}"

    def _embed_css_assets(self, content: bytes, directory: Path) -> bytes:
        try:
            source = content.decode("utf-8-sig")
        except UnicodeError:
            return content

        def rewrite(match: re.Match) -> str:
            value = match["double"] or match["single"] or match["bare"]
            embedded = self._asset_url(value, _CSS_ASSET_TYPES, directory) if value else None
            return f'url("{embedded}")' if embedded else match[0]

        return _CSS_TOKENS.sub(rewrite, source).encode("utf-8")


def prepare_design_preview(entry: Path, project: Path, inline: bool = False) -> str | None:
    """Embed supported local assets, or let the route serve the unchanged page."""
    try:
        with entry.open("rb") as html:
            content = html.read(_MAX_HTML_BYTES + 1)
        if len(content) > _MAX_HTML_BYTES:
            return None
        source = content.decode("utf-8-sig")
    except (OSError, UnicodeError):
        return None
    parser = _AssetRewriter(source, entry, project, inline)
    try:
        parser.feed(source)
        parser.close()
    except (AssertionError, ValueError):
        return None
    if parser.base_declared or not parser.replacements:
        return None
    output = []
    offset = 0
    for start, end, replacement in parser.replacements:
        output.extend((source[offset:start], replacement))
        offset = end
    output.append(source[offset:])
    return "".join(output)
