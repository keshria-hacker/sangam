"""chat_perfection.py — Phase 8 P8-CHAT-1 pure helpers.

Version-preserving message edits/regenerations, plain-text + PDF chat
export rendering, avatar-photo validation, sampling-default resolution
and fenced-code-block replacement. Pure functions only (no DB, no I/O)
so every rule is unit-testable without the app.
"""
from __future__ import annotations

import json
import re
import textwrap
from datetime import UTC, datetime

MAX_VERSIONS = 10
MAX_VERSION_CHARS = 100_000
AVATAR_MAX_BYTES = 2 * 1024 * 1024
# Schema defaults (settings_schema.js / schema_migration.py). Values equal
# to these are NOT injected into a turn: the provider default stays
# untouched, so an untouched preference changes nothing on the wire.
SAMPLING_SCHEMA_DEFAULTS = {"defaultTopP": ("top_p", 1.0),
                            "defaultFrequencyPenalty": ("frequency_penalty", 0.0)}


# ------------------------------------------------------------- versions
def parse_generation(raw: str | None) -> dict:
    try:
        parsed = json.loads(raw or "{}")
    except (ValueError, TypeError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def message_versions(generation: dict) -> list[dict]:
    versions = generation.get("versions")
    if not isinstance(versions, list):
        return []
    return [v for v in versions
            if isinstance(v, dict) and isinstance(v.get("content"), str)]


def push_version(generation: dict, *, content: str, model: str | None,
                 reason: str) -> dict:
    """Return a copy of ``generation`` with the outgoing reply kept as a
    version (newest last, capped). Empty/duplicate content is not kept."""
    out = dict(generation)
    versions = message_versions(out)
    # P51B100-A: dedupe against the stored (truncated) form — a
    # >100k reply compared in full never matched its kept version,
    # so the same outgoing text was kept again and again.
    stored = content[:MAX_VERSION_CHARS] if content else ""
    if content and content.strip() and not (
            versions and versions[-1].get("content") == stored):
        versions.append({
            "content": stored,
            "model": model,
            "reason": reason,  # "regenerated" | "edited" | "restored"
            "at": datetime.now(UTC).isoformat(),
        })
    out["versions"] = versions[-MAX_VERSIONS:]
    return out


# ------------------------------------------------------- sampling defaults
def sampling_defaults(blob: dict | None) -> dict:
    """User sampling defaults to inject when a turn sets none.

    Only values the user actually moved away from the schema default are
    returned; invalid/out-of-range values are ignored, never clamped into
    a surprise."""
    if not isinstance(blob, dict):
        return {}
    out: dict[str, float] = {}
    for key, (field, schema_default) in SAMPLING_SCHEMA_DEFAULTS.items():
        value = blob.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        value = float(value)
        low, high = (0.0, 1.0) if field == "top_p" else (-2.0, 2.0)
        if not low <= value <= high or value == schema_default:
            continue
        out[field] = value
    return out


# ------------------------------------------------------------- code blocks
_FENCE_RE = re.compile(r"^(\s*)(`{3,}|~{3,})\s*([^\s`~]*)[^`~]*$")


def _fence_blocks(content: str) -> list[tuple[int, int, str]]:
    """(open_line, close_line, language) per fenced block.

    P51-B: the old scan toggled on any ``` line, so replacing the
    SECOND block treated the first block's closing fence as its
    opener and corrupted the reply, ~~~ blocks were invisible, and
    a ```` block containing ``` lines split into phantom blocks.
    A fence closes only on the same character, at least as long,
    with no language tag (CommonMark). Unclosed blocks are not
    complete blocks and are not returned.
    """
    blocks: list[tuple[int, int, str]] = []
    open_at: int | None = None
    open_fence = ""
    open_lang = ""
    for i, line in enumerate(content.split("\n")):
        match = _FENCE_RE.match(line)
        if not match:
            continue
        fence, lang = match.group(2), (match.group(3) or "").lower()
        if open_at is None:
            open_at, open_fence, open_lang = i, fence, lang
        elif fence[0] == open_fence[0] and len(fence) >= len(open_fence) \
                and not lang:
            blocks.append((open_at, i, open_lang))
            open_at, open_fence, open_lang = None, "", ""
    return blocks


def replace_code_block(content: str, index: int, new_code: str) -> str | None:
    """Replace the ``index``-th fenced code block's body, keeping its
    language. Returns None when there is no such block.

    P51B100-A: when the new body itself contains a fence line (a
    markdown example, say), keeping the old fence let that line
    close the block early — the rest escaped as prose, phantom
    blocks appeared, and the next edit hit the wrong block. The
    fence is lengthened past the longest same-character fence run
    in the body (CommonMark), so the body stays one block."""
    blocks = _fence_blocks(content)
    if index < 0 or index >= len(blocks):
        return None
    start, end, _lang = blocks[index]
    lines = content.split("\n")
    body = new_code.rstrip("\n").split("\n") if new_code.strip() else [""]
    opening = _FENCE_RE.match(lines[start])
    if opening is not None:
        fence = opening.group(2)
        longest = 0
        for line in body:
            run = re.match(rf"^\s{{0,3}}({re.escape(fence[0])}{{3,}})", line)
            if run:
                longest = max(longest, len(run.group(1)))
        if longest >= len(fence):
            longer = fence[0] * (longest + 1)
            indent = opening.group(1)
            suffix = lines[start][len(indent) + len(fence):]
            closing = _FENCE_RE.match(lines[end])
            close_indent = closing.group(1) if closing else ""
            lines = (lines[:start] + [indent + longer + suffix] + body
                     + [close_indent + longer] + lines[end + 1:])
            return "\n".join(lines)
    return "\n".join(lines[:start + 1] + body + lines[end:])


def code_block_languages(content: str) -> list[str]:
    return [lang for _s, _e, lang in _fence_blocks(content)]


# ------------------------------------------------------------------ export
def render_chat_text(title: str, model: str | None, created: str,
                     messages: list[tuple[str, str]]) -> str:
    lines = [title or "Chat", "=" * min(len(title or "Chat"), 72),
             f"Exported from Sangam · model: {model or '—'} · {created}", ""]
    for role, content in messages:
        lines.append("You:" if role == "user" else "Assistant:")
        lines.append(content or "")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _pdf_escape(text: str) -> str:
    # WinAnsiEncoding: keep Latin-1, replace the rest honestly with '?'
    # rather than emitting broken glyphs.
    safe = text.encode("latin-1", errors="replace").decode("latin-1")
    return safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def render_chat_pdf(title: str, model: str | None, created: str,
                    messages: list[tuple[str, str]]) -> bytes:
    """Dependency-free text PDF (Helvetica, A4-ish). Markdown is shown as
    plain text — this is a readable transcript, not a typeset document."""
    wrapped: list[tuple[int, str]] = []  # (font size, line)
    wrapped.append((16, title or "Chat"))
    wrapped.append((9, f"Exported from Sangam · model: {model or '-'} · {created}"))
    wrapped.append((11, ""))
    for role, content in messages:
        wrapped.append((11, "You:" if role == "user" else "Assistant:"))
        for paragraph in (content or "").split("\n"):
            for line in textwrap.wrap(paragraph, width=92) or [""]:
                wrapped.append((11, line))
        wrapped.append((11, ""))

    pages: list[list[tuple[int, str]]] = []
    page: list[tuple[int, str]] = []
    y = 800.0
    for size, line in wrapped:
        step = size * 1.45
        if y - step < 48:
            pages.append(page)
            page, y = [], 800.0
        page.append((size, line))
        y -= step
    pages.append(page)

    objects: list[bytes] = []

    def add(body: bytes) -> int:
        objects.append(body)
        return len(objects)  # 1-based object number

    font_id = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica "
                  b"/Encoding /WinAnsiEncoding >>")
    page_ids = []
    content_ids = []
    for lines in pages:
        stream = []
        y = 800.0
        for size, line in lines:
            y -= size * 1.45
            if line:
                stream.append(f"BT /F1 {size} Tf 48 {y:.1f} Td "
                              f"({_pdf_escape(line)}) Tj ET")
        data = "\n".join(stream).encode("latin-1", errors="replace")
        content_ids.append(add(b"<< /Length %d >>\nstream\n" % len(data)
                               + data + b"\nendstream"))
    pages_id_placeholder = len(objects) + len(pages) + 1
    for content_id in content_ids:
        page_ids.append(add(
            f"<< /Type /Page /Parent {pages_id_placeholder} 0 R "
            f"/MediaBox [0 0 595 842] /Contents {content_id} 0 R "
            f"/Resources << /Font << /F1 {font_id} 0 R >> >> >>".encode()))
    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    pages_id = add(f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode())
    assert pages_id == pages_id_placeholder
    catalog_id = add(f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode())

    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\n"
            f"startxref\n{xref}\n%%EOF\n").encode()
    return bytes(out)


# ------------------------------------------------------------------ avatar
_AVATAR_MAGIC = (
    (b"\x89PNG\r\n\x1a\n", "png", "image/png"),
    (b"\xff\xd8\xff", "jpg", "image/jpeg"),
    (b"GIF87a", "gif", "image/gif"),
    (b"GIF89a", "gif", "image/gif"),
)


def validate_avatar(data: bytes) -> tuple[str, str] | None:
    """(extension, media type) for a readable photo, or None.

    SVG is refused: it is markup, not a photo, and would need
    sanitising to serve. P51B124-F: magic bytes alone kept a
    PNG header plus garbage (and a 144-megapixel picture in a
    small file) as the profile photo with success, then it
    showed broken everywhere — the media import/upload defect
    (P51B108-F) on this door. The picture itself is opened and
    read, over 100 megapixels refused, before it is kept. No
    Pillow here: the magic-byte check stands, as on import.
    """
    if not data or len(data) > AVATAR_MAX_BYTES:
        return None
    found = None
    for magic, ext, media in _AVATAR_MAGIC:
        if data.startswith(magic):
            found = (ext, media)
            break
    if found is None and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        found = ("webp", "image/webp")
    if found is None:
        return None
    try:
        import io as _io  # noqa: PLC0415

        from PIL import Image as _Image  # noqa: PLC0415

        if hasattr(_Image, "open"):
            with _Image.open(_io.BytesIO(data)) as _im:
                if _im.width * _im.height > 100_000_000:
                    return None
                _im.load()
    except Exception:  # noqa: BLE001 — any decode failure is one verdict
        return None
    return found
