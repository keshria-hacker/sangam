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
_SCRIPTS = {".js": "text/javascript", ".mjs": "text/javascript"}
_FONTS = {".woff": "font/woff", ".woff2": "font/woff2", ".ttf": "font/ttf"}
# Round S-B: a design's own video/audio, poster, srcset pictures,
# icon and preloaded font stayed as relative links in the inline
# preview and in the one-file download, so they broke the moment
# the file left Sangam. They pack like every other local asset,
# under the same byte/reference caps.
_MEDIA_TYPES = {
    ".mp4": "video/mp4", ".webm": "video/webm", ".mov": "video/quicktime",
    ".mp3": "audio/mpeg", ".wav": "audio/wav", ".ogg": "audio/ogg",
    ".m4a": "audio/mp4",
}
_CSS_ASSET_TYPES = {**_IMAGE_TYPES, **_FONTS}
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

    def _srcset_url(self, value: str, types: dict[str, str]) -> str | None:
        """A srcset with each local candidate packed, or None.

        The data URL's own comma is percent-encoded, which is
        how a data URL survives srcset candidate splitting."""
        if "data:" in value:
            return None
        changed = False
        candidates = []
        for candidate in value.split(","):
            candidate = candidate.strip()
            if not candidate:
                continue
            url, _, descriptor = candidate.partition(" ")
            data_url = self._asset_url(url, types, self.entry.parent)
            if data_url is None:
                candidates.append(candidate)
                continue
            changed = True
            packed = data_url.replace(",", "%2C", 1)
            candidates.append(
                packed + (f" {descriptor.strip()}" if descriptor.strip()
                          else ""))
        return ", ".join(candidates) if changed else None

    def _rewrite(self, tag, attrs, ending):
        if tag == "base":
            self.base_declared = True
        if self.base_declared or self.references >= _MAX_ASSET_REFERENCES or self.remaining <= 0:
            return
        if tag not in {"img", "link", "script", "source", "video",
                       "audio"}:
            return
        if any(not _ATTR_NAME.fullmatch(name) for name, _ in attrs):
            return
        values = dict(attrs)
        # (attribute, allowed types, is_srcset) to pack, and
        # whether this tag may become an inline <style>/<script>.
        jobs: list[tuple[str, dict[str, str], bool]] = []
        inline_possible = False
        if tag == "link":
            rel = (values.get("rel") or "").lower().split()
            if "stylesheet" in rel:
                jobs = [("href", _STYLES, False)]
                inline_possible = True
            elif {"icon", "apple-touch-icon", "mask-icon"} & set(rel):
                jobs = [("href", _IMAGE_TYPES, False)]
            elif "modulepreload" in rel:
                jobs = [("href", _SCRIPTS, False)]
            elif "preload" in rel:
                as_kind = (values.get("as") or "").strip().lower()
                types = {"style": _STYLES, "script": _SCRIPTS,
                         "font": _FONTS, "image": _IMAGE_TYPES,
                         "video": _MEDIA_TYPES,
                         "audio": _MEDIA_TYPES}.get(as_kind)
                if types:
                    jobs = [("href", types, False)]
        elif tag == "script":
            script_type = (values.get("type") or "").strip().lower()
            if script_type in ("", "text/javascript",
                               "application/javascript"):
                jobs = [("src", _SCRIPTS, False)]
                inline_possible = True
            elif script_type == "module" and self.inline:
                # A module kept relative resolves through the
                # design route in the served preview, imports and
                # all; only the packed one-file form (inline
                # preview / download) needs it as a data URL.
                jobs = [("src", _SCRIPTS, False)]
        elif tag == "img":
            jobs = [("src", _IMAGE_TYPES, False),
                    ("srcset", _IMAGE_TYPES, True)]
        elif tag == "source":
            jobs = [("src", {**_IMAGE_TYPES, **_MEDIA_TYPES}, False),
                    ("srcset", _IMAGE_TYPES, True)]
        elif tag == "video":
            jobs = [("src", _MEDIA_TYPES, False),
                    ("poster", _IMAGE_TYPES, False)]
        elif tag == "audio":
            jobs = [("src", _MEDIA_TYPES, False)]
        changed: dict[str, str] = {}
        for key, types, is_srcset in jobs:
            if not values.get(key) \
                    or sum(name == key for name, _ in attrs) != 1:
                continue
            packed = self._srcset_url(values[key], types) if is_srcset \
                else self._asset_url(values[key], types,
                                     self.entry.parent)
            if packed is not None:
                changed[key] = packed
        if not changed:
            return
        replacement = None
        if self.inline and inline_possible and len(changed) == 1 \
                and (tag == "link" or ending == ">"):
            key = next(iter(changed))
            replacement = self._inline_tag(tag, values, changed[key])
        if replacement is None:
            encoded_attrs = []
            for name, value in attrs:
                if name in changed:
                    value = changed[name]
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

        # Round S-B: @import "theme.css" (the string form) stayed
        # a relative link; only @import url(…) packed. The byte
        # budget shrinks on every embed, so an import cycle ends.
        def rewrite_import(match: re.Match) -> str:
            embedded = self._asset_url(match.group(2), _STYLES,
                                       directory)
            if not embedded:
                return match.group(0)
            media = match.group(3).strip()
            return f'@import url("{embedded}")' \
                + (f" {media};" if media else ";")

        source = re.sub(
            r"""(?m)^[ \t]*@import[ \t]+(["'])([^"'\r\n]+)\1([^;\r\n]*);""",
            rewrite_import, source)
        return _CSS_TOKENS.sub(rewrite, source).encode("utf-8")


# Round V-C: a broken design preview used to fail silently — an
# empty file, a script that throws, a missing picture or a page
# that never finishes all left a blank frame that read as success.
# The preview document now carries a tiny reporter (the same words
# the frontend inlines for the cross-host srcdoc preview): it tells
# the parent frame, in kinds only — never page content — that it
# loaded, whether anything is visible, and whether its script, its
# files or a safety block failed. The sandbox is unchanged
# (allow-scripts, opaque origin); the parent only trusts messages
# from this frame's own window.
PREVIEW_REPORTER = (
    "<script>(function(){"
    "function post(kind,extra){try{var m={__sangam_design_preview:kind};"
    "if(extra)for(var k in extra)m[k]=extra[k];parent.postMessage(m,'*')}catch(e){}}"
    "function hasContent(){try{var b=document.body;if(!b)return false;"
    "if((b.innerText||'').trim())return true;"
    "var els=b.querySelectorAll('*');"
    "for(var i=0;i<els.length;i++){var t=els[i].tagName;"
    "if(t!=='SCRIPT'&&t!=='STYLE'&&t!=='LINK'&&t!=='META'&&t!=='TITLE')return true}"
    "return false}catch(e){return false}}"
    "window.addEventListener('error',function(e){var t=e.target;"
    "if(t&&t!==window&&t.tagName&&/^(IMG|SCRIPT|LINK|SOURCE|VIDEO|AUDIO)$/.test(t.tagName))"
    "post('resource');else post('script')},true);"
    "window.addEventListener('unhandledrejection',function(){post('script')});"
    "document.addEventListener('securitypolicyviolation',function(){post('blocked')});"
    "function ready(){post('ready',{content:hasContent()});"
    "if(!hasContent()){var n=0;var iv=setInterval(function(){n++;"
    "if(hasContent()){clearInterval(iv);post('content')}"
    "else if(n>=10)clearInterval(iv)},500)}}"
    "if(document.readyState==='loading')"
    "document.addEventListener('DOMContentLoaded',ready);else ready();"
    "})();</script>"
)
_DOCTYPE = re.compile(r"\A\s*<!doctype[^>]*>", re.IGNORECASE)


def inject_preview_reporter(source: str) -> str:
    """Reporter right after the doctype (before it would force
    quirks mode), so early design script errors are still heard."""
    match = _DOCTYPE.match(source)
    if match:
        return source[:match.end()] + PREVIEW_REPORTER + source[match.end():]
    return PREVIEW_REPORTER + source


def preview_error_document(reason: str) -> str:
    """Plain-words document for an empty/unreadable design file.

    Shown inside the preview frame itself (never a blank frame)
    and reported to the parent as 'invalid' so the status line
    can name the recovery. The original file is untouched and
    still downloadable."""
    if reason == "empty":
        words = ("This design file is empty, so there is nothing to preview. "
                 "Generate the design again, or refine it, and the preview "
                 "will appear here.")
    else:
        words = ("This design file is not a readable web page, so Sangam "
                 "cannot preview it. Generate the design again, or refine "
                 "it, and the preview will appear here. You can still "
                 "download the original file.")
    return (
        "<!doctype html><title>Design preview</title>"
        "<style>body{font-family:system-ui,sans-serif;margin:2rem;"
        "line-height:1.5;color:#333}</style>"
        f"<p>{words}</p>"
        "<script>try{parent.postMessage("
        "{__sangam_design_preview:'invalid',reason:"
        f"{json.dumps(reason)}}},'*')}}catch(e){{}}</script>"
    )


def classify_preview_entry(entry: Path) -> str:
    """'ok', 'empty' or 'invalid' from a bounded head read.

    Empty means no bytes or whitespace only. Invalid means binary
    content (NUL bytes) where a web page should be — the browser
    would render that as blank or garbage with no explanation.
    A page in a legacy text encoding has no NULs and stays 'ok'."""
    try:
        with entry.open("rb") as handle:
            head = handle.read(65536)
            more = handle.read(1)
    except OSError:
        return "invalid"
    if not head.strip() and not more:
        return "empty"
    if b"\x00" in head:
        return "invalid"
    return "ok"


_DOCTYPE_BYTES = re.compile(rb"\A\s*<!doctype[^>]*>", re.IGNORECASE)


def stream_preview_with_reporter(entry: Path):
    """Yield the design file unchanged except the reporter script
    after its doctype — streamed, so a large design previews
    exactly as before instead of being refused for its size."""
    reporter = PREVIEW_REPORTER.encode("utf-8")
    with entry.open("rb") as handle:
        first = handle.read(65536)
        match = _DOCTYPE_BYTES.match(first)
        if match:
            yield first[:match.end()] + reporter + first[match.end():]
        else:
            yield reporter + first
        while True:
            chunk = handle.read(65536)
            if not chunk:
                break
            yield chunk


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
