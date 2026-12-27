"""document_export.py — P9-EXIST: make real files from Sangam documents.

Provider-free, local only: a document / spreadsheet / slides artifact
becomes PDF, Word (.docx), Excel (.xlsx), PowerPoint (.pptx),
OpenDocument text/sheet/slides (.odt/.ods/.odp, P21-OFFICE — the
open format LibreOffice saves, written with stdlib zip/XML in
backend.odf so Sangam files open anywhere), HTML, Markdown, text or
CSV using libraries already in requirements (python-docx, openpyxl,
python-pptx) plus a small stdlib PDF writer.
Nothing is faked: unsupported formats and empty content are refused
with a plain message. PDF text embeds Sangam's Latin/Devanagari
fonts (P51B3-B), so Hindi renders and extracts as itself; a
character those fonts lack is refused plainly, never mangled.
"""
from __future__ import annotations

import csv
import html as html_lib
import io
import json
import re
from dataclasses import dataclass

FORMATS = ("pdf", "docx", "xlsx", "pptx", "odt", "ods", "odp", "html",
           "md", "txt", "csv", "handout")
_MEDIA = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "odt": "application/vnd.oasis.opendocument.text",
    "ods": "application/vnd.oasis.opendocument.spreadsheet",
    "odp": "application/vnd.oasis.opendocument.presentation",
    "html": "text/html; charset=utf-8",
    "md": "text/markdown; charset=utf-8",
    "txt": "text/plain; charset=utf-8",
    "csv": "text/csv; charset=utf-8",
    "handout": "application/pdf",
}
MAX_EXPORT_CHARS = 500_000


class DocumentExportError(ValueError):
    """Caller-actionable export failure (routes map to 422)."""


_DAMAGED = ("This document could not be read for export. It holds "
            "damaged characters. Fix it in the document, then "
            "export again.")
_SURROGATE_RE = re.compile(r"[\ud800-\udfff]")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


def _check_text(value, what: str) -> str:
    """P51B121-F: wrong-type / damaged text refused plainly, no echo.

    The API already answers "Content must be text." for a wrong
    JSON type and refuses lone surrogates before storage, but the
    exporter itself crashed raw (AttributeError /
    UnicodeEncodeError) on both. A title is bounded like a stored
    artifact title (200) with control characters removed, so a
    huge inline title cannot bloat the exported file.
    """
    if value is None:
        return ""
    if not isinstance(value, str):
        raise DocumentExportError(f"{what} must be text.")
    if _SURROGATE_RE.search(value):
        raise DocumentExportError(_DAMAGED)
    return value


def _clean_title(title) -> str:
    cleaned = _CONTROL_RE.sub("", _check_text(title, "Title"))
    return cleaned.strip()[:200].strip() or "Untitled"


def _visible(text: str) -> bool:
    return bool(_CONTROL_RE.sub("", text or "").strip())


@dataclass
class ExportResult:
    data: bytes
    filename: str
    media_type: str
    note: str = ""


def _safe_name(title: str, ext: str) -> str:
    # Letters in any script survive (a Hindi title downloads with its
    # own name, P21-OFFICE); only path/header-breaking characters and
    # whitespace become underscores. The route sends an ASCII fallback
    # plus an RFC 5987 filename* for this name.
    import unicodedata  # noqa: PLC0415 — export-local

    stem = "".join(
        c if c.isalnum() or c in "-_\u200c\u200d"
        or unicodedata.category(c).startswith("M") else "_"
        for c in (title or "document").strip()[:80]).strip("_")
    return f"{stem or 'document'}.{ext}"


def _link_destination(raw: str) -> str:
    """The URL inside ``(url "title")`` / ``(<url> 'title')``.

    Round S-B: a link carrying a title (``[guide](url "Guide")``,
    the form reference-style exports and many editors write) was
    not recognised by the rich writers at all and leaked as raw
    Markdown into Word/HTML/OpenDocument; the plain writers kept
    the label and silently dropped where it pointed."""
    raw = raw.strip()
    if raw.startswith("<") and ">" in raw:
        return raw[1:raw.index(">")].strip()
    return raw.split()[0] if raw.split() else ""


def _safe_href(url: str) -> str | None:
    """A link target an exported file may carry, or None.

    http/https/mailto and plain relative paths (``docs/page.html``,
    ``#part-2``) are links; any other scheme (script, data, file)
    keeps only its label, so an exported file can never carry a
    script link. Round S-B: relative links used to lose their
    target in every rich format too."""
    if _SAFE_HREF.match(url):
        return url
    if url and not url.startswith("//") and "\\" not in url \
            and not re.search(r"[\s\"'<>]", url) \
            and not re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", url):
        return url
    return None


_DATA_IMAGE_RE = re.compile(
    r"^data:image/(?:png|jpeg|gif|webp);base64,[A-Za-z0-9+/=]+$")


def _safe_image_src(url: str) -> str | None:
    """A picture source an exported file may carry, or None.

    Round U-B: the preview shows ``![alt](src)`` as a picture, but
    every export turned it into a link to the picture (HTML/Word/
    OpenDocument) or, for an embedded ``data:`` picture, just its
    alt word with no note — the picture silently vanished. A web
    or relative address and an embedded raster picture (png/jpeg/
    gif/webp, never svg/script) are safe to carry; anything else
    keeps only its description.
    """
    if _DATA_IMAGE_RE.match(url):
        return url
    href = _safe_href(url)
    if href and not href.lower().startswith("mailto:"):
        return href
    return None


def _strip_links(text: str) -> str:
    """[label](url) / ![alt](url) -> label (url), in linear time.

    Round S-B: plain formats (text/PDF/CSV/sheets/slides) kept
    only the label, so a research report exported as text lost
    every source address with no note, and a picture with no alt
    text vanished entirely. The address now rides beside the
    label (once, when it is not already the label); an unsafe
    scheme still keeps only its label.

    The regex version backtracked quadratically on bracket-heavy
    text (100k '[' characters hung the export — P11-STRESS), so the
    closing-bracket positions are indexed once and bisected."""
    import bisect  # noqa: PLC0415 — export-local

    closes = [i for i, ch in enumerate(text) if ch == "]"]
    parens = [i for i, ch in enumerate(text) if ch == ")"]
    if not closes or not parens:
        return text
    out, i, n = [], 0, len(text)
    while i < n:
        start = i + 1 if text[i] == "!" and i + 1 < n \
            and text[i + 1] == "[" else i
        if text[start] == "[":
            ci = bisect.bisect_right(closes, start)
            if ci < len(closes):
                close = closes[ci]
                if close + 1 < n and text[close + 1] == "(":
                    pi = bisect.bisect_right(parens, close + 1)
                    if pi < len(parens):
                        end = parens[pi]
                        # FIX23-BACKEND: URLs with parentheses
                        # (Wikipedia-style .../a_(b)) ended at the
                        # first ")", leaking a stray ")" into the
                        # exported text. Balance parens, capped so
                        # bracket-heavy text stays near-linear.
                        depth, scan = 1, close + 2
                        # Round U-B: an embedded picture's base64
                        # runs far past the ordinary link cap and
                        # holds no parentheses, so its closing
                        # paren is the next one, however far.
                        limit = n if text[close + 2:close + 13] \
                            == "data:image/" else min(
                                n, close + 2 + 2048)
                        while scan < limit and depth:
                            if text[scan] == "(":
                                depth += 1
                            elif text[scan] == ")":
                                depth -= 1
                                if not depth:
                                    end = scan
                            scan += 1
                        label = text[start + 1:close]
                        url = _link_destination(text[close + 2:end])
                        href = _safe_href(url)
                        display = url[7:] if url.lower().startswith(
                            "mailto:") else url
                        if start != i:  # ![alt](url) — a picture
                            if url.startswith("data:image/") \
                                    and _safe_image_src(url):
                                out.append(
                                    f"{label} (embedded image)"
                                    if label.strip()
                                    else "(embedded image)")
                            elif href and label.strip():
                                out.append(f"{label} (image: {display})")
                            elif href:
                                out.append(f"(image: {display})")
                            else:
                                out.append(label or "(image)")
                        elif href and label.strip() not in (url, display):
                            out.append(f"{label} ({display})")
                        else:
                            out.append(label)
                        i = end + 1
                        continue
        out.append(text[i])
        i += 1
    return "".join(out)


_ESCAPE_RE = re.compile(r"\\([!\"#$%&'()*+,\-./:;<=>?@\[\\\]^_`{|}~])")


def _clean_inline(text: str) -> str:
    # Round S-B: an escaped marker (\*not italic\*) is literal
    # punctuation in the preview; exports kept the backslash in
    # plain formats and made it italic in rich ones. Park escaped
    # punctuation in private-use tokens until the markers are gone.
    text = _ESCAPE_RE.sub(
        lambda m: f"\ue100{ord(m.group(1))}\ue101", text)
    text = _strip_links(text)
    # Autolinks <https://…> / <name@example.com> are links in the
    # preview; exports kept the angle brackets as literal text.
    text = re.sub(r"<((?:https?://|mailto:)[^>\s]+)>",
                  lambda m: m.group(1).removeprefix("mailto:"), text)
    text = re.sub(r"<([\w.+-]+@[\w-]+(?:\.[\w-]+)+)>", r"\1", text)
    # The simple HTML emphasis tags the preview renders keep
    # their words in plain formats, not their angle brackets.
    text = re.sub(r"<br\s*/?>", " ", text)
    text = re.sub(r"</?(?:b|strong|i|em|code|del|s|strike|u|sub|sup)>",
                  "", text)
    # FIX24-BACKEND: intraword underscores are not emphasis —
    # "my_file_name" exported as "myfilename" and "2 * 3 * 4"
    # lost its multiplication signs. Underscore emphasis needs
    # word boundaries; asterisk emphasis cannot hug spaces.
    text = re.sub(r"\*\*(?=\S)(.{1,2000}?)(?<=\S)\*\*", r"\1", text)
    text = re.sub(r"(?<![\w])__(?=\S)(.{1,2000}?)(?<=\S)__(?![\w])",
                  r"\1", text)
    # Round S-B: ~~struck~~ is struck through in the preview and
    # leaked as literal tildes into every export format.
    text = re.sub(r"~~(?=\S)(.{1,2000}?)(?<=\S)~~", r"\1", text)
    text = re.sub(r"\*(?=\S)([^*\n]{1,2000}?)(?<=\S)\*", r"\1", text)
    text = re.sub(r"(?<![\w])_(?=\S)([^_\n]{1,2000}?)(?<=\S)_(?![\w])",
                  r"\1", text)
    text = re.sub(r"`([^`]{1,2000})`", r"\1", text)
    text = re.sub(r"\ue100(\d+)\ue101",
                  lambda m: chr(int(m.group(1))), text)
    return text.strip()


# ------------------------------------------------- P14-OFFICE footnotes
# The preview already renders Markdown footnotes ([^label] references,
# [^label]: definitions — shared/markdown.js parseWithFootnotes); the
# exporters used to leak the raw syntax. Mirroring the preview exactly:
# first definition wins, notes number by first reference, an undefined
# reference stays literal, an unreferenced definition is dropped, and
# code fences are never touched. References become a private-use
# token the
# per-format writers turn into a real Word footnote, a linked HTML
# superscript, or a plain [n]; Markdown export keeps the native syntax.
_FOOTNOTE_DEF = re.compile(
    r"^ {0,3}\[\^([\w-]+)\]:[ \t]*([^\n]*(?:\n(?: {4}|\t)[^\n]*)*)",
    re.MULTILINE)
_FOOTNOTE_REF = re.compile(r"\[\^([\w-]+)\]")
# FIX24-BACKEND: the token used to be literal bracketed
# text, so a document merely mentioning it exported with a
# phantom footnote superscript. Private-use markers cannot
# collide with typed content.
_FOOTNOTE_TOKEN = re.compile(r"\ue000FN(\d+)\ue001")


def _fence_open(stripped: str) -> tuple[str, int] | None:
    """(fence character, length) when a line opens a code fence.

    Round S-B: only ``` fences were recognised, so a ~~~ fence
    (which the preview renders as code, and other tools write)
    exported as literal tilde paragraphs with the code flattened
    into prose. A longer fence (````) holding ``` lines inside
    also closed early."""
    match = re.match(r"^(`{3,}|~{3,})(.*)$", stripped)
    if not match or (match.group(1).startswith("`")
                     and "`" in match.group(2)):
        return None
    return match.group(1)[0], len(match.group(1))


def _fence_close(stripped: str, fence: tuple[str, int]) -> bool:
    char, length = fence
    return bool(re.fullmatch(
        re.escape(char) + "{" + str(length) + r",}[ \t]*", stripped))


def _footnote_parts(content: str) -> list[tuple[bool, str]]:
    """(is_code_fence, text) segments, fences kept verbatim."""
    parts, buf = [], []
    fence: tuple[str, int] | None = None
    for line in content.replace("\r\n", "\n").split("\n"):
        stripped = line.strip()
        if fence is None and _fence_open(stripped):
            if buf:
                parts.append((False, "\n".join(buf)))
            buf, fence = [line], _fence_open(stripped)
            continue
        if fence is not None and _fence_close(stripped, fence):
            buf.append(line)
            parts.append((True, "\n".join(buf)))
            buf, fence = [], None
            continue
        buf.append(line)
    if buf:
        parts.append((fence is not None, "\n".join(buf)))
    return parts


def _extract_footnotes(content: str) -> tuple[str, list[str]]:
    """(content with footnote tokens, note texts in number order)."""
    if "[^" not in content:
        return content, []
    parts = _footnote_parts(content)
    definitions: dict[str, str] = {}
    for is_code, text in parts:
        if is_code:
            continue
        for label, body in _FOOTNOTE_DEF.findall(text):
            definitions.setdefault(
                label, " ".join(body.replace("\n    ", " ")
                                .replace("\n\t", " ").split()))
    if not definitions:
        return content, []
    numbers: dict[str, int] = {}

    def reference(match: re.Match) -> str:
        label = match.group(1)
        if label not in definitions:
            return match.group(0)
        if label not in numbers:
            numbers[label] = len(numbers) + 1
        return f"\ue000FN{numbers[label]}\ue001"

    out = []
    for is_code, segment in parts:
        if is_code:
            out.append(segment)
            continue
        body = _FOOTNOTE_DEF.sub("", segment)
        out.append(_FOOTNOTE_REF.sub(reference, body))
    notes = [""] * len(numbers)
    for label, number in numbers.items():
        notes[number - 1] = _clean_inline(definitions[label])
    return "\n".join(out), notes


def _footnote_brackets(text: str) -> str:
    return _FOOTNOTE_TOKEN.sub(r"[\1]", text)


# Round S-B: reference-style links — [the guide][g1] with a
# "[g1]: https://…" definition line — are links in the preview,
# but every export leaked both halves as literal bracket text,
# definition line included as a paragraph. Resolve them to the
# inline form the writers already handle, outside code fences
# and code spans; an undefined reference stays literal, exactly
# like an undefined footnote. Markdown export keeps the native
# syntax (it never reaches the block parser).
_REF_DEF = re.compile(
    r"^ {0,3}\[([^\]\n]{1,200})\]:[ \t]*"
    r"(<[^>\n]+>|\S+)"
    r"(?:[ \t]+(?:\"[^\"\n]*\"|'[^'\n]*'|\([^)\n]*\)))?[ \t]*$",
    re.MULTILINE)
_REF_FULL = re.compile(r"(!?)\[([^\]\n]{0,500})\]\[([^\]\n]{0,200})\]")
_REF_SHORT = re.compile(r"(?<![!\[\w])\[([^\]\n]{1,200})\](?![\[(=:])")


def _resolve_reference_links(content: str) -> str:
    if "]:" not in content:
        return content
    parts = _footnote_parts(content)
    definitions: dict[str, str] = {}
    for is_code, segment in parts:
        if is_code:
            continue
        for label, url in _REF_DEF.findall(segment):
            if label.startswith("^"):
                continue  # a footnote definition, not a link
            key = " ".join(label.split()).casefold()
            definitions.setdefault(key, _link_destination(url))
    if not definitions:
        return content

    def inline(bang: str, label: str, key: str, whole: str) -> str:
        url = definitions.get(" ".join(key.split()).casefold())
        if not url:
            return whole
        dest = f"<{url}>" if re.search(r"[\s()]", url) else url
        return f"{bang}[{label}]({dest})"

    def rewrite(segment: str) -> str:
        # Code spans keep their literal brackets.
        pieces = re.split(r"(`[^`\n]*`)", segment)
        for index, piece in enumerate(pieces):
            if index % 2:
                continue
            piece = _REF_FULL.sub(
                lambda m: inline(m.group(1), m.group(2),
                                 m.group(3) or m.group(2), m.group(0)),
                piece)
            piece = _REF_SHORT.sub(
                lambda m: inline("", m.group(1), m.group(1),
                                 m.group(0)), piece)
            pieces[index] = piece
        return "".join(pieces)

    out = []
    for is_code, segment in parts:
        if is_code:
            out.append(segment)
            continue
        body = _REF_DEF.sub(
            lambda m: m.group(0) if m.group(1).startswith("^") else "",
            segment)
        out.append(rewrite(body))
    return "\n".join(out)


def _split_table_row(line: str) -> list[str]:
    """Table row cells; \\| is a literal pipe inside a cell."""
    cells, cur, i = [], "", 0
    # FIX24-BACKEND: strip("|") ate empty first/last cells
    # ("| | b |" lost its first column, shifting the row).
    # Remove only the one outer pipe on each side.
    body = line.strip()
    if body.startswith("|"):
        body = body[1:]
    if body.endswith("|") and not body.endswith("\\|"):
        body = body[:-1]
    while i < len(body):
        if body[i] == "\\" and i + 1 < len(body) and body[i + 1] in "|\\":
            cur += body[i + 1]
            i += 2
        elif body[i] == "|":
            cells.append(cur.strip())
            cur = ""
            i += 1
        else:
            cur += body[i]
            i += 1
    cells.append(cur.strip())
    return cells


def _bullet_text(stripped: str) -> str:
    """Bullet payload keeping the task state.

    FIX24-BACKEND: "- [x] done" and "- [ ] open" both exported
    as plain bullets — done and open tasks were
    indistinguishable in every format but Markdown.
    """
    match = re.match(r"^[-*+]\s+(?:\[([ xX])\]\s+)?(.*)$", stripped)
    if not match:
        return stripped
    state, rest = match.group(1), match.group(2)
    if state is None:
        return rest
    return f"[{'x' if state in 'xX' else ' '}] {rest}"


def _bullet_parts(payload: object) -> tuple[int, str]:
    """(nesting level 0-2, text) for a bullet block. Round S-B:
    an indented child point exported at the same level as its
    parent in every format — the outline the writer typed was
    silently flattened."""
    if isinstance(payload, tuple) and len(payload) == 2:
        return int(payload[0]), str(payload[1])
    return 0, str(payload)


def _quote_parts(payload: object) -> tuple[int, str]:
    """(nesting level 0-2, text) for a quote block. Round T-B:
    ``> > inner`` exported with the second ``>`` as literal text
    in rich formats — the preview renders a quote inside a
    quote, the export leaked its marker and flattened it."""
    if isinstance(payload, tuple) and len(payload) == 2:
        return int(payload[0]), str(payload[1])
    return 0, str(payload)


def _number_parts(payload: object) -> tuple[int | None, str, int]:
    """(typed number, text, nesting level) for a number block.
    Round R-B: the number used to be stripped at parse time, so
    txt lost it and PDF showed a dash; it now rides in the
    payload, with the nesting level since Round S-B."""
    if isinstance(payload, tuple) and len(payload) == 3:
        return int(payload[0]), str(payload[1]), int(payload[2])
    if isinstance(payload, tuple) and len(payload) == 2:
        return int(payload[0]), str(payload[1]), 0
    return None, str(payload), 0


def _number_label(payload: object) -> str:
    number, text, level = _number_parts(payload)
    label = f"{number}. {text}" if number is not None else text
    return "  " * level + label


def _list_level(indent: str) -> int:
    return min(len(indent.expandtabs(4)) // 2, 2)


def _table_separator(line: str, columns: int) -> bool:
    """True when ``line`` is a table separator for ``columns`` cells.

    Round S-B: only the ``| a | b |`` form was a table; the same
    table written without outer pipes (``a | b`` over
    ``--- | ---``, which the preview renders as a table) exported
    as four literal pipe paragraphs in every format."""
    if "|" not in line:
        return False
    cells = _split_table_row(line)
    return len(cells) == columns and all(
        re.fullmatch(r":?-{1,}:?", cell) for cell in cells)


def _parse_blocks(content: str, rich: bool) -> list[tuple[str, object]]:
    """Markdown blocks shared by the plain and rich writers.

    Kinds: h1-h6, para, quote (level, text), bullet (level, text), number
    (typed number, text, level), code, table, rule. Rich
    payloads keep inline Markdown for _inline_runs; plain
    payloads are cleaned by _clean_inline. One parser for both
    (Round S-B): the two hand-kept copies had already drifted —
    the Word slides writer dropped what the other formats kept —
    and both missed setext headings (``Title`` over ``===``,
    exported as a literal ``===`` paragraph), ~~~ fences, tables
    without outer pipes, blockquotes (flattened to plain
    paragraphs), nested list levels and heading closing hashes
    (``## Title ##`` kept its hashes)."""
    content = _resolve_reference_links(content)
    blocks: list[tuple[str, object]] = []
    lines = content.replace("\r\n", "\n").split("\n")

    def payload(text: str) -> str:
        return text.strip() if rich else _clean_inline(text)

    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        fence = _fence_open(stripped)
        if fence:
            code = []
            i += 1
            while i < len(lines) and not _fence_close(
                    lines[i].strip(), fence):
                code.append(lines[i])
                i += 1
            i += 1  # the closing fence, or past the end
            blocks.append(("code", "\n".join(code)))
            continue
        if "|" in stripped and i + 1 < len(lines):
            header = _split_table_row(stripped)
            if _table_separator(lines[i + 1].strip(), len(header)):
                rows = [header]
                i += 2
                while i < len(lines) and "|" in lines[i] \
                        and lines[i].strip():
                    rows.append(_split_table_row(lines[i].strip()))
                    i += 1
                if not rich:
                    rows = [[_clean_inline(c) for c in row]
                            for row in rows]
                blocks.append(("table", rows))
                continue
        heading = re.match(
            r"^(#{1,6})[ \t]+(.+?)(?:[ \t]+#+)?[ \t]*$", stripped)
        if heading:
            blocks.append((f"h{len(heading.group(1))}",
                           payload(heading.group(2))))
            i += 1
            continue
        if re.match(r"^([-*_])(\s*\1){2,}$", stripped):
            blocks.append(("rule", ""))
            i += 1
            continue
        bullet = re.match(r"^(\s*)[-*+]\s+(.*)$", line)
        if bullet:
            blocks.append(("bullet", (
                _list_level(bullet.group(1)),
                payload(_bullet_text("- " + bullet.group(2))))))
            i += 1
            continue
        number = re.match(r"^(\s*)(\d{1,9})[.)]\s+(.*)$", line)
        if number:
            blocks.append(("number", (
                int(number.group(2)), payload(number.group(3)),
                _list_level(number.group(1)))))
            i += 1
            continue
        quote = re.match(r"^\s{0,3}>[ \t]?(.*)$", line)
        if quote:
            # Round T-B: count nested markers (``> >``, ``>>``)
            # as the quote level instead of leaking them as text.
            level, rest = 0, quote.group(1)
            while level < 2:
                nested = re.match(r"^\s{0,3}>[ \t]?(.*)$", rest)
                if not nested:
                    break
                level += 1
                rest = nested.group(1)
            if rest.strip():
                blocks.append(("quote", (level, payload(rest))))
            i += 1
            continue
        if stripped and i + 1 < len(lines):
            underline = re.fullmatch(r"(=+|-+)[ \t]*",
                                     lines[i + 1].strip())
            if underline:
                level = 1 if underline.group(1).startswith("=") else 2
                blocks.append((f"h{level}", payload(stripped)))
                i += 2
                continue
        if stripped:
            blocks.append(("para", payload(stripped)))
        i += 1
    return blocks


def _blocks(content: str) -> list[tuple[str, object]]:
    """Plain blocks: payloads cleaned for text/PDF/CSV/slides."""
    return _parse_blocks(content, rich=False)


# ------------------------------------------------- P21-OFFICE inline runs
# Bold, italic, code and links used to be stripped by _clean_inline in
# every export — a Word file lost the emphasis the writer typed. The
# rich path keeps inline Markdown in block payloads and parses it into
# runs the Word/HTML/OpenDocument writers render for real. Plain-text
# formats (PDF/txt/CSV) keep the cleaned _blocks path unchanged.
def _rich_blocks(content: str) -> list[tuple[str, object]]:
    """_blocks, but payloads keep inline Markdown for _inline_runs."""
    return _parse_blocks(content, rich=True)


_SAFE_HREF = re.compile(r"^(https?://|mailto:)[^\s\"<>]+$", re.IGNORECASE)


def _inline_runs(text: str, bold: bool = False, italic: bool = False,  # noqa: PLR0912,PLR0913 — one branch per inline kind
                 strike: bool = False, depth: int = 0) -> list[dict]:
    """Inline Markdown -> runs {text, bold, italic, strike, code,
    href, footnote}.

    Only safe links become links (see _safe_href); any other
    scheme keeps just its label, so an exported file can never
    carry a script link. Patterns are only compiled for markers
    actually present, keeping bracket-heavy text linear (the
    P11-STRESS lesson). Round S-B: strikethrough, autolinks,
    escaped punctuation, link titles, angle-bracket destinations
    and the simple HTML emphasis tags the preview renders all
    leaked or flattened in rich exports before.
    """
    plain = {"bold": bold, "italic": italic, "strike": strike,
             "code": False, "href": None, "footnote": None,
             "image": None}
    if depth > 4 or not any(mark in text for mark in
                            ("*", "_", "`", "](", "~", "<", "\\",
                             "\ue000FN")):
        return [{**plain, "text": text}] if text else []
    parts = []
    if "\\" in text:
        parts.append(
            r"\\(?P<esc>[!\"#$%&'()*+,\-./:;<=>?@\[\\\]^_`{|}~])")
    if "\ue000FN" in text:
        parts.append(r"\ue000FN(?P<fn>\d+)\ue001")
    if "](" in text:
        # FIX24-BACKEND: a parenthesised URL (Wikipedia-style
        # .../a_(b)) truncated the rich-path href at the first
        # ")" and leaked a stray ")" — the plain path was
        # fixed in FIX23, this one was not. One balanced level.
        # Round S-B: an optional "title" after the destination,
        # or an <angle> destination, stopped the match entirely
        # and the raw Markdown leaked into the exported file.
        url = r"(?:[^\s()]|\([^\s()]*\))"
        dest = (r"\(\s*(?:<(?P<{name}_angle>[^>\s]+)>"
                r"|(?P<{name}>" + url + r"{1,2000}))"
                r"(?:\s+(?:\"[^\"\n]*\"|'[^'\n]*'|\([^)\n]*\)))?"
                r"\s*\)")
        # Round U-B: an embedded picture's base64 destination is
        # far longer than the 2000-char link cap; without its own
        # pattern the raw Markdown (megabytes of base64) leaked
        # into HTML/Word exports as literal text.
        parts.append(
            r"!\[(?P<alt_data>[^\]]{0,500})\]\(\s*"
            r"(?P<img_data>data:image/(?:png|jpeg|gif|webp)"
            r";base64,[A-Za-z0-9+/=]+)\s*\)")
        parts.append(r"!\[(?P<alt>[^\]]{0,500})\]"
                     + dest.replace("{name}", "img_url"))
        parts.append(r"\[(?P<label>[^\]]{1,500})\]"
                     + dest.replace("{name}", "url"))
    if "<" in text:
        parts.append(
            r"<(?P<auto>(?:https?://|mailto:)[^>\s]+"
            r"|[\w.+-]+@[\w-]+(?:\.[\w-]+)+)>")
        parts.append(
            r"<(?P<tag>b|strong|i|em|code|del|s|strike|u|sub|sup)>"
            r"(?P<html>.{1,2000}?)</(?P=tag)>")
        parts.append(r"<br\s*/?>")
    if "**" in text or "__" in text:
        parts.append(r"\*\*(?=\S)(?P<bold>.{1,2000}?)(?<=\S)\*\*")
        parts.append(
            r"(?<![\w])__(?=\S)(?P<bold2>.{1,2000}?)(?<=\S)__(?![\w])")
    if "~~" in text:
        parts.append(r"~~(?=\S)(?P<strike>.{1,2000}?)(?<=\S)~~")
    if "*" in text:
        # FIX24-BACKEND: "2 * 3 * 4" is multiplication, not
        # emphasis hugging spaces.
        parts.append(
            r"(?<![\w*])\*(?=\S)(?P<ital>[^*\n]{1,2000}?)(?<=\S)\*(?![\w*])")
    if "_" in text:
        parts.append(
            r"(?<![\w_])_(?=\S)(?P<ital2>[^_\n]{1,2000}?)(?<=\S)_(?![\w_])")
    if "`" in text:
        parts.append(r"`(?P<code>[^`\n]{1,2000})`")
    pattern = re.compile("|".join(parts))
    runs: list[dict] = []
    pos = 0
    for match in pattern.finditer(text):
        if match.start() > pos:
            runs.append({**plain, "text": text[pos:match.start()]})
        groups = match.groupdict()
        if groups.get("esc"):
            runs.append({**plain, "text": groups["esc"]})
        elif groups.get("fn"):
            runs.append({**plain, "text": "",
                         "footnote": int(groups["fn"])})
        elif groups.get("alt") is not None or \
                groups.get("alt_data") is not None:
            # Round U-B: a picture is a picture, not a link to
            # itself. The run carries its source; each writer
            # shows it (HTML), embeds it (Word/OpenDocument for
            # an embedded picture), or links its description
            # when the picture lives elsewhere and is never
            # fetched. No alt text still names it (Round S-B).
            src = groups.get("img_data") or _safe_image_src(
                groups.get("img_url_angle")
                or groups.get("img_url") or "")
            alt = groups.get("alt_data")
            if alt is None:
                alt = groups["alt"]
            runs.append({**plain, "text": alt or "Image",
                         "image": src})
        elif groups.get("label") is not None:
            href = _safe_href(groups.get("url_angle")
                              or groups.get("url") or "")
            for run in _inline_runs(groups["label"], bold, italic,
                                    strike, depth + 1):
                runs.append({**run, "href": href})
        elif groups.get("auto"):
            auto = groups["auto"]
            href = auto if re.match(r"(?:https?://|mailto:)", auto,
                                    re.IGNORECASE) \
                else f"mailto:{auto}"
            runs.append({**plain,
                         "text": re.sub(r"^mailto:", "", auto,
                                        flags=re.IGNORECASE),
                         "href": href})
        elif groups.get("tag"):
            tag = groups["tag"]
            start = len(runs)
            runs += _inline_runs(
                groups["html"],
                bold or tag in ("b", "strong"),
                italic or tag in ("i", "em"),
                strike or tag in ("del", "s", "strike"),
                depth + 1)
            if tag == "code":
                for run in runs[start:]:
                    run["code"] = True
        elif match.group(0).startswith("<br"):
            runs.append({**plain, "text": "\n"})
        elif groups.get("bold") or groups.get("bold2"):
            runs += _inline_runs(groups.get("bold") or groups["bold2"],
                                 True, italic, strike, depth + 1)
        elif groups.get("strike"):
            runs += _inline_runs(groups["strike"], bold, italic,
                                 True, depth + 1)
        elif groups.get("ital") or groups.get("ital2"):
            runs += _inline_runs(groups.get("ital") or groups["ital2"],
                                 bold, True, strike, depth + 1)
        elif groups.get("code") is not None:
            runs.append({**plain, "text": groups["code"], "code": True})
        pos = match.end()
    if pos < len(text):
        runs.append({**plain, "text": text[pos:]})
    return [run for run in runs
            if run["text"] or run["footnote"] or run["image"]]


def _inline_html(text: str) -> str:
    """Inline Markdown -> escaped HTML (footnote tokens stay literal
    for the caller's superscript pass)."""
    out = []
    for run in _inline_runs(text):
        if run["footnote"]:
            out.append(f"\ue000FN{run['footnote']}\ue001")
            continue
        if run["image"]:
            out.append(
                f'<img src="{html_lib.escape(run["image"], quote=True)}"'
                f' alt="{html_lib.escape(run["text"], quote=True)}"'
                ' style="max-width:100%">')
            continue
        piece = html_lib.escape(run["text"])
        if run["code"]:
            piece = f"<code>{piece}</code>"
        if run["bold"]:
            piece = f"<strong>{piece}</strong>"
        if run["italic"]:
            piece = f"<em>{piece}</em>"
        if run["strike"]:
            piece = f"<del>{piece}</del>"
        if run["href"]:
            piece = (f'<a href="{html_lib.escape(run["href"], quote=True)}">'
                     f"{piece}</a>")
        out.append(piece)
    return "".join(out)


# ------------------------------------------------- Round V-A pictures
# Round U-B embedded pictures in Word/OpenDocument/HTML, but the
# PowerPoint/OpenDocument-slides/PDF writers still only named an
# embedded picture in words ("Pixel (embedded image)") even though
# every one of those formats can show it. The helpers below prepare
# a picture for one format (validating it really decodes, converting
# WebP to PNG where the format cannot carry WebP, decoding GIF/WebP
# for PDF) and rewrite rich text to plain words with the shown
# pictures lifted out. A web picture is never fetched: it stays
# named in words and counted, so the export note can say so plainly.
# A damaged embedded picture is likewise named, never embedded as
# garbage and never silently dropped.
_PICTURE_EXT = {"image/png": "png", "image/jpeg": "jpg",
                "image/gif": "gif", "image/webp": "webp"}
_MAX_PICTURE_PIXELS = 40_000_000


def _new_picture_sink() -> dict:
    return {"web": 0, "bad": 0, "animated_still": 0}


def _picture_note(sink: dict) -> str:
    """Plain words for every picture this file could not show."""
    notes = []
    if sink.get("web"):
        notes.append(
            f"{sink['web']} picture(s) that live on the web were "
            "not embedded — Sangam does not fetch web pictures, so "
            "they are named in words in this file. Upload the "
            "picture to show it, or export HTML to keep it in "
            "place.")
    if sink.get("bad"):
        notes.append(
            f"{sink['bad']} embedded picture(s) could not be "
            "shown in this format (the picture data could not be "
            "read), so they are named in words instead — export "
            "HTML to keep the original picture.")
    if sink.get("animated_still"):
        notes.append(
            f"{sink['animated_still']} animated picture(s) are "
            "shown as a still first frame in this file.")
    return " ".join(notes)


def _pil_picture(raw: bytes, convert_png: bool = False):
    """(bytes, (width, height), animated) via Pillow, or None.

    Pillow is a declared dependency (image handling); it is the
    honest check that embedded bytes really are the picture they
    claim to be before they are copied into another file, and the
    converter for formats that cannot carry WebP. A picture past
    the pixel cap is refused here and named in words by the
    caller, never decoded into gigabytes.
    """
    try:
        from PIL import Image  # noqa: PLC0415 — export-local
    except Exception:  # noqa: BLE001 — no Pillow: caller falls back
        return "unavailable"
    if not hasattr(Image, "open") or not hasattr(Image, "new"):
        return "unavailable"  # stub/broken Pillow, not a bad picture
    try:
        with Image.open(io.BytesIO(raw)) as image:
            width, height = image.size
            if not width or not height \
                    or width * height > _MAX_PICTURE_PIXELS:
                return None
            animated = getattr(image, "n_frames", 1) > 1
            image.seek(0)
            image.load()
            if not convert_png:
                return raw, (width, height), animated
            frame = image.convert("RGBA") \
                if image.mode in ("RGBA", "LA", "P") else \
                image.convert("RGB")
            if frame.mode == "RGBA":
                background = Image.new("RGB", frame.size,
                                       (255, 255, 255))
                background.paste(frame, mask=frame.split()[3])
                frame = background
            buf = io.BytesIO()
            frame.save(buf, format="PNG")
            return buf.getvalue(), (width, height), animated
    except Exception:  # noqa: BLE001 — damaged picture: named, not shown
        return None


def _prepare_picture(src: str, alt: str, fmt: str,  # noqa: PLR0911 — one return per refusal reason
                     sink: dict) -> dict | None:
    """One picture ready for ``fmt``, or None (counted in sink)."""
    if not src.startswith("data:image/"):
        sink["web"] += 1
        return None
    raw = _image_bytes(src)
    mime = src.split(";", 1)[0].removeprefix("data:")
    if not raw or mime not in _PICTURE_EXT:
        sink["bad"] += 1
        return None
    if fmt == "pdf":
        embedded = _pdf_image(src)
        if embedded is None:
            sink["bad"] += 1
            return None
        data, width, height, filt = embedded
        if mime == "image/gif":
            checked = _pil_picture(raw)
            if isinstance(checked, tuple) and checked[2]:
                sink["animated_still"] += 1
        return {"raw": raw, "mime": mime, "ext": _PICTURE_EXT[mime],
                "alt": alt, "pdf": (data, width, height, filt),
                "natural_cm": (width * 2.54 / 96, height * 2.54 / 96)}
    convert = fmt in ("pptx", "docx") and mime == "image/webp"
    checked = _pil_picture(raw, convert_png=convert)
    if checked is None:
        sink["bad"] += 1
        return None
    if checked == "unavailable":
        # Pillow missing entirely: a header-readable picture in a
        # format that carries it natively still embeds (the old
        # behaviour); anything needing conversion is named.
        natural = _image_natural_cm(raw)
        if convert or natural is None:
            sink["bad"] += 1
            return None
        return {"raw": raw, "mime": mime, "ext": _PICTURE_EXT[mime],
                "alt": alt, "pdf": None, "natural_cm": natural}
    data, (width, height), _animated = checked
    if convert:
        mime = "image/png"
    natural = _image_natural_cm(raw) \
        or (width * 2.54 / 96, height * 2.54 / 96)
    return {"raw": data, "mime": mime, "ext": _PICTURE_EXT[mime],
            "alt": alt, "pdf": None, "natural_cm": natural}


def _plain_with_pictures(text: str, fmt: str, sink: dict,
                         pictures: list) -> str:
    """Rich inline Markdown -> plain words, shown pictures lifted
    into ``pictures``; pictures that cannot show stay named."""
    out, removed = [], 0
    for run in _inline_runs(text):
        if run["image"]:
            prepared = _prepare_picture(run["image"], run["text"],
                                        fmt, sink)
            if prepared is not None:
                pictures.append(prepared)
                removed += 1
                continue
            if run["image"].startswith("data:image/"):
                out.append(f"{run['text']} (picture could not "
                           "be shown)")
            elif run["text"] != "Image":
                out.append(f"{run['text']} (image: {run['image']})")
            else:
                out.append(f"(image: {run['image']})")
            continue
        if run["footnote"]:
            out.append(f"\ue000FN{run['footnote']}\ue001")
            continue
        piece = run["text"].replace("\n", " ")
        href = run["href"]
        if href:
            display = href[7:] if href.lower().startswith(
                "mailto:") else href
            if piece.strip() not in (href, display):
                piece = f"{piece} ({display})"
        out.append(piece)
    plain = re.sub(r"[ \t]{2,}", " ", "".join(out)).strip()
    if removed:
        plain = re.sub(r" ([.,;:!?])", r"\1", plain)
    return plain


def _sheet_workbook(content: str, artifact_type: str):
    """P10-SHEET: parsed workbook when a sheet artifact holds one."""
    if artifact_type != "sheet":
        return None
    from .spreadsheet import (  # noqa: PLC0415 — lazy, same reason
        SpreadsheetError,
        is_workbook_content,
        parse_workbook,
    )
    if not is_workbook_content(content):
        return None
    try:
        return parse_workbook(content)
    except SpreadsheetError as exc:
        # P51B106-F: a sheet Sangam cannot read is a plain export
        # refusal (422), never a raw 500 the user cannot act on.
        raise DocumentExportError(
            f"This sheet could not be read for export. {exc} "
            "Fix it in the sheet, then export again.") from exc


def _sheet_has_content(wb: dict) -> bool:
    """True when a workbook holds anything a file could carry:
    a filled cell, a cell note/link, or a chart. Formatting alone
    on blank cells is not content (P51B106-F)."""
    for sheet in wb.get("sheets") or []:
        if sheet.get("charts"):
            return True
        for cell in (sheet.get("cells") or {}).values():
            if not isinstance(cell, dict):
                if str(cell).strip():
                    return True
                continue
            value = cell.get("v")
            if value is not None and _visible(str(value)):
                return True
            if _visible(str(cell.get("note") or "")) \
                    or _visible(str(cell.get("link") or "")):
                return True
    return False


def _deck_has_content(deck: dict) -> bool:
    """True when a deck holds words, a picture, a shape, a filled
    table or speaker notes on any slide (P51B106-F)."""
    for slide in deck.get("slides") or []:
        if _visible(str(slide.get("notes") or "")):
            return True
        for block in slide.get("blocks") or []:
            kind = block.get("kind")
            if kind == "text" and _visible(str(block.get("text") or "")):
                return True
            if kind == "image" and str(block.get("src") or "").strip():
                return True
            if kind == "shape":
                return True
            if kind == "table" and any(
                    str(cell).strip()
                    for row in block.get("rows") or [] for cell in row):
                return True
    return False


def _escape_cell(text: str) -> str:
    """A sheet cell as literal words inside inline Markdown.

    RAH-D: rich sheet exports (Word/OpenDocument/HTML/Markdown)
    now carry a cell's link as a real link; every other cell
    must stay literal, so Markdown-looking cell text
    (``**not bold**``) is escaped, never reinterpreted.
    """
    # A line break inside a table cell/heading would break the
    # Markdown row it rides in; it becomes a space.
    text = re.sub(r"\s*\r?\n\s*", " ", text)
    return re.sub(r"([\\`*_\[\]|~<])", r"\\\1", text)


def _rows(content: str, artifact_type: str,
          keep_links: bool = False) -> list[list[str]]:
    wb = _sheet_workbook(content, artifact_type)
    if wb is not None:
        # Computed, formatted values of the sheet the person was
        # viewing (the active sheet, as PDF/charts already used) —
        # never raw JSON, and never a different sheet than the one
        # on screen (Round W-C: CSV/text/Markdown/HTML/Word took
        # sheet 1 while PDF took the active sheet, so viewing
        # sheet 2 exported sheet 1 — a 0-byte file when sheet 1
        # was empty).
        from .spreadsheet import evaluate_workbook, format_value, parse_ref  # noqa: PLC0415 — lazy, same reason
        active = wb.get("active", 0)
        sheet = wb["sheets"][active]
        if not sheet["cells"]:
            return [[""]]
        values = evaluate_workbook(wb)[active]
        # Spilled values past the last filled cell are data
        # too (P32-OFFICE); the rectangle covers them.
        max_row = max(parse_ref(r)[0] for r in values)
        max_col = max(parse_ref(r)[1] for r in values)
        from .spreadsheet import MAX_EXPORT_GRID_CELLS  # noqa: PLC0415 — lazy, same reason
        if max_row * max_col > MAX_EXPORT_GRID_CELLS:
            raise DocumentExportError(
                "This sheet's filled cells span too wide an area to "
                "export in one file; export as Excel instead.")
        from .spreadsheet import make_ref  # noqa: PLC0415 — lazy, same reason

        def cell(r: int, c: int) -> str:
            ref = make_ref(r, c)
            stored = sheet["cells"].get(ref, {})
            text = format_value(values.get(ref),
                                stored.get("fmt", "general"))
            if not keep_links:
                return text
            # RAH-D: a cell link vanished silently in Word/
            # OpenDocument/PDF and was only named as lost in
            # HTML/Markdown, though all four can carry a real
            # link. Carry it as inline Markdown; plain cells
            # stay literal (escaped above).
            link = _safe_href(str(stored.get("link") or ""))
            if not link:
                return _escape_cell(text)
            label = text if text and len(text) <= 400 else link
            dest = f"<{link}>" if "(" in link or ")" in link else link
            return f"[{_escape_cell(label)}]({dest})"

        return [[cell(r, c) for c in range(1, max_col + 1)]
                for r in range(1, max_row + 1)]
    # RK-C: any comma anywhere used to make prose "CSV" — a
    # document headed "# Title" with one comma in a sentence
    # exported to Excel/CSV with the literal "# Title" and the
    # sentence split at its comma. Plain CSV text is every
    # non-empty line carrying a comma, at least two lines, and
    # no Markdown heading/bullet lines.
    _lines = [line.strip() for line in content.splitlines() if line.strip()]
    _csv_text = ("|" not in content and len(_lines) >= 2
                 and all("," in line for line in _lines)
                 and not any(line.startswith(("#", "- ", "* ", "> "))
                             for line in _lines))
    if artifact_type == "sheet" or _csv_text:
        try:
            rows = [r for r in csv.reader(io.StringIO(content)) if any(c.strip() for c in r)]
            if rows:
                return rows
        except csv.Error:
            pass
    # RK-C: a document exported to Excel/ODS/CSV kept only its
    # first table — the heading, prose, bullets and any later
    # table vanished with no note (measured in the browser: a
    # letter with a marks table exported as the table alone).
    # Keep every block in order: table rows stay multi-cell,
    # other blocks become one-cell rows with their Markdown
    # markers already cleaned by _blocks.
    rows: list[list[str]] = []
    for kind, payload in _blocks(content):
        if kind == "table":
            rows.extend(payload)  # type: ignore[arg-type]
        elif kind == "code":
            rows.extend([[line] for line in str(payload).splitlines()
                         if line.strip()])
        elif kind == "number":
            rows.append([_number_label(payload)])
        elif kind == "bullet":
            level, text = _bullet_parts(payload)
            rows.append(["  " * level + text])
        elif kind == "quote":
            level, text = _quote_parts(payload)
            rows.append(["  " * level + text])
        elif kind != "rule" and str(payload).strip():
            rows.append([str(payload)])
    return rows or [[""]]


def _split_speaker_notes(part: str) -> tuple[str, str]:
    """(slide markdown, speaker notes) for one markdown slide.

    Notes are written the way deck_to_markdown writes them (P21-OFFICE
    reads them back): a ``> Speaker notes:`` line plus any following
    quoted lines. They are the presenter's words, never a visible
    bullet on the slide. Round V-A: notes are cleaned to plain
    words here — a link or picture written in the notes leaked as
    raw Markdown (base64 and all) into PowerPoint/OpenDocument/
    Word notes before; now the words and addresses stay, the
    syntax does not.
    """
    kept, notes, in_notes = [], [], False
    for line in part.splitlines():
        stripped = line.strip()
        if stripped.startswith("> Speaker notes:"):
            in_notes = True
            notes.append(stripped[len("> Speaker notes:"):].strip())
        elif in_notes and stripped.startswith(">"):
            notes.append(stripped[1:].strip())
        else:
            in_notes = False
            kept.append(line)
    cleaned = [_clean_inline(note) for note in notes]
    return "\n".join(kept), "\n".join(n for n in cleaned if n)


def _slides(content: str, title: str, rich: bool = False,
            picture_fmt: str | None = None) -> list[tuple]:
    """(heading, [(level, point)], speaker notes, pictures, sink).

    Rich points keep inline Markdown (Round U-B: the HTML slide
    export escaped them plain, so a picture/link/emphasis on a
    slide showed as words there while Word showed it properly).
    With ``picture_fmt`` (Round V-A) points come back as plain
    words and every picture the format can show is lifted into
    the slide's picture list instead of being named in words;
    pictures it cannot show stay named and are counted in the
    sink for the export note. Code lines stay literal — picture
    syntax inside code is code, not a picture.
    """
    parts = re.split(r"(?m)^\s*(?:---|\*\*\*)\s*$", content)
    slides = []
    for raw_part in parts:
        part, notes = _split_speaker_notes(raw_part)
        blocks = _rich_blocks(part) if (rich or picture_fmt) \
            else _blocks(part)
        head, bullets = "", []
        pictures: list = []
        sink = _new_picture_sink()

        def plain(text: str, sink: dict = sink,
                  pictures: list = pictures) -> str:
            if picture_fmt:
                return _plain_with_pictures(text, picture_fmt,
                                            sink, pictures)
            return text

        for kind, payload in blocks:
            if kind.startswith("h") and not head:
                head = plain(str(payload))
            elif kind == "bullet":
                level, text = _bullet_parts(payload)
                bullets.append((level, plain(text)))
            elif kind == "number":
                num, text, level = _number_parts(payload)
                text = plain(text)
                bullets.append((level, f"{num}. {text}"
                                if num is not None else text))
            elif kind == "quote":
                level, text = _quote_parts(payload)
                bullets.append((level, plain(text)))
            elif kind == "para" or kind.startswith("h"):
                # RQ-D: a second heading on the slide was silently
                # dropped from PowerPoint/OpenDocument/handout.
                bullets.append((0, plain(str(payload))))
            elif kind == "code":
                # RQ-D: code blocks vanished from slide exports
                # with no note; keep every line as slide text.
                bullets.extend(
                    (0, line) for line in str(payload).splitlines()
                    if line.strip())
            elif kind == "table":
                bullets.extend(
                    (0, " · ".join(plain(cell) for cell in row))
                    for row in payload)  # type: ignore[union-attr]
        if picture_fmt:
            # A point that was only a shown picture is the picture
            # now, not an empty bullet beside it.
            bullets = [(level, text) for level, text in bullets
                       if text.strip()]
        if head or bullets or notes or pictures:
            slides.append((head or title, bullets, notes,
                           pictures, sink))
    return slides or [(title, [], "", [], _new_picture_sink())]


def _pdf_picture_lines(pictures: list) -> list:
    """Picture items for render_pdf_lines, each with its caption.

    The caption is the picture's description in words under it —
    this PDF writer has no alt-text structure, so the words the
    writer gave the picture stay readable (and extractable)
    instead of vanishing when the picture itself appears.
    """
    items = []
    for picture in pictures:
        items.append(("image", picture["pdf"]))
        if picture["alt"] and picture["alt"] != "Image":
            items.append((10, picture["alt"]))
    return items


def _to_pdf(title: str, content: str, artifact_type: str,  # noqa: PLR0912,PLR0915 — one branch per block kind
            notes: list[str] | None = None) -> tuple[bytes, str]:
    # (font size, text) lines, plus ("image", pdf-picture) items
    # (Round V-A: an embedded picture is shown, not just named).
    lines: list = []
    sink = _new_picture_sink()
    if artifact_type == "slides":
        for head, bullets, _notes, pictures, slide_sink in _slides(
                content, title, picture_fmt="pdf"):
            for key in sink:
                sink[key] += slide_sink[key]
            lines.append((20, head))
            lines += [(12, "  " * level + f"• {text}")
                      for level, text in bullets]
            lines += _pdf_picture_lines(pictures)
            lines.append((12, ""))
    elif artifact_type == "sheet":
        lines.append((18, title))
        lines += [(11, "   ".join(r)) for r in _rows(content, artifact_type)]
    else:
        for kind, payload in _rich_blocks(content):
            pictures: list = []

            def plain(text: str, pictures: list = pictures) -> str:
                return _plain_with_pictures(text, "pdf", sink,
                                            pictures)

            if kind == "table":
                lines += [(11, "   ".join(plain(c) for c in r))
                          for r in payload]  # type: ignore[union-attr]
            elif kind == "code":
                lines += [(10, l) for l in str(payload).splitlines()]
            elif kind == "bullet":
                level, text = _bullet_parts(payload)
                text = plain(text)
                if text:
                    lines.append((12, "  " * level + f"• {text}"))
            elif kind == "number":
                num, text, level = _number_parts(payload)
                text = plain(text)
                if text:
                    label = f"{num}. {text}" if num is not None else text
                    lines.append((12, "  " * level + label))
            elif kind == "quote":
                level, text = _quote_parts(payload)
                text = plain(text)
                if text:
                    lines.append((12, "    " + "  " * level + text))
            elif kind == "rule":
                lines.append((12, ""))
            else:
                text = plain(str(payload))
                if text:
                    lines.append(({"h1": 20, "h2": 16, "h3": 14,
                                   "h4": 13, "h5": 12, "h6": 12}.get(
                                       kind, 12), text))
            lines += _pdf_picture_lines(pictures)
    lines = [(size, _footnote_brackets(text))
             if isinstance(size, int) else (size, text)
             for size, text in lines]
    if notes:
        lines.append((14, "Notes"))
        lines += [(11, f"{i}. {note}") for i, note in enumerate(notes, 1)]
    if not lines:
        lines = [(18, title)]
    # P51B3-B: embedded Inter/Devanagari fonts (skills.docgen) —
    # Hindi and other non-Latin-1 text renders and extracts as
    # itself instead of "?" with an apology note. A character the
    # fonts lack is a plain refusal, never a mangled file.
    from .skills.docgen import render_pdf_lines  # noqa: PLC0415

    try:
        return render_pdf_lines(lines), _picture_note(sink)
    except ValueError as exc:
        raise DocumentExportError(str(exc)) from exc


def _wrap(text: str, width: int) -> list[str]:
    if len(text) <= width:
        return [text]
    out, cur = [], ""
    for word in text.split():
        if len(cur) + len(word) + 1 > width and cur:
            out.append(cur); cur = word
        else:
            cur = f"{cur} {word}".strip()
    if cur:
        out.append(cur)
    return out or [""]


def _docx_add_footnotes(doc, notes: list[str]) -> None:
    """Real Word footnotes part (P14-OFFICE): separator entries 0/1,
    then one footnote per note at id = number + 1."""
    from docx.opc.constants import CONTENT_TYPE as CT  # noqa: PLC0415
    from docx.opc.constants import RELATIONSHIP_TYPE as RT  # noqa: PLC0415
    from docx.opc.packuri import PackURI  # noqa: PLC0415
    from docx.opc.part import XmlPart  # noqa: PLC0415
    from docx.oxml import parse_xml  # noqa: PLC0415
    from docx.oxml.ns import nsdecls  # noqa: PLC0415

    from .spreadsheet import xml_safe  # noqa: PLC0415 — lazy, same reason
    entries = [
        '<w:footnote w:type="separator" w:id="0"><w:p><w:r>'
        "<w:separator/></w:r></w:p></w:footnote>",
        '<w:footnote w:type="continuationSeparator" w:id="1"><w:p><w:r>'
        "<w:continuationSeparator/></w:r></w:p></w:footnote>",
    ]
    for i, note in enumerate(notes, 1):
        text = html_lib.escape(xml_safe(note))
        entries.append(
            f'<w:footnote w:id="{i + 1}"><w:p><w:r><w:t xml:space="preserve">'
            f"{text}</w:t></w:r></w:p></w:footnote>")
    element = parse_xml(
        f'<w:footnotes {nsdecls("w")}>{"".join(entries)}</w:footnotes>')
    part = XmlPart(PackURI("/word/footnotes.xml"), CT.WML_FOOTNOTES,
                   element, doc.part.package)
    doc.part.relate_to(part, RT.FOOTNOTES)


def _docx_fill(paragraph, text: str, notes: list[str],
               sink: dict | None = None) -> None:
    """Paragraph text as real Word runs: bold/italic/code, hyperlinks,
    and footnote tokens as footnote references (P21-OFFICE)."""
    from docx.oxml import parse_xml  # noqa: PLC0415
    from docx.oxml.ns import nsdecls  # noqa: PLC0415

    for run_data in _inline_runs(text):
        if run_data["footnote"]:
            if not notes:
                paragraph.add_run(f"[{run_data['footnote']}]")
                continue
            run = paragraph.add_run()
            run._r.append(parse_xml(
                f'<w:rPr {nsdecls("w")}><w:vertAlign '
                'w:val="superscript"/></w:rPr>'))
            run._r.append(parse_xml(
                f'<w:footnoteReference {nsdecls("w")} '
                f'w:id="{run_data["footnote"] + 1}"/>'))
            continue
        if run_data["image"] and run_data["image"].startswith(
                "data:image/"):
            # Round U-B: embed the picture the preview shows.
            # Round V-A: WebP converts to PNG (Word cannot carry
            # WebP — it used to fall back to the alt word while
            # the note called it a web picture); a damaged
            # picture is named and counted, never embedded raw.
            # A web picture is never fetched (no SSRF surface);
            # it stays a linked description below.
            prepared = _prepare_picture(
                run_data["image"], run_data["text"], "docx",
                sink if sink is not None else _new_picture_sink())
            embedded = False
            if prepared is not None:
                try:
                    from docx.shared import Cm  # noqa: PLC0415
                    run = paragraph.add_run()
                    natural = prepared["natural_cm"]
                    width = Cm(min(natural[0], 15.0)) \
                        if natural else Cm(10.0)
                    shape = run.add_picture(
                        io.BytesIO(prepared["raw"]), width=width)
                    if run_data["text"]:
                        shape._inline.docPr.set(
                            "descr", run_data["text"])
                    embedded = True
                except Exception:  # noqa: BLE001 — fall back to words
                    embedded = False
                    if sink is not None:
                        sink["bad"] += 1
            if embedded:
                continue
            paragraph.add_run(run_data["text"])
            continue
        if run_data["image"]:
            if sink is not None:
                sink["web"] += 1
            run_data = {**run_data, "href": run_data["image"]}
        if run_data["href"]:
            rel_id = paragraph.part.relate_to(
                run_data["href"],
                "http://schemas.openxmlformats.org/officeDocument/2006/"
                "relationships/hyperlink", is_external=True)
            hyperlink = parse_xml(
                f'<w:hyperlink {nsdecls("w", "r")} r:id="{rel_id}"/>')
            paragraph._p.append(hyperlink)
            run_el = parse_xml(f'<w:r {nsdecls("w")}/>')
            hyperlink.append(run_el)
            from docx.text.run import Run  # noqa: PLC0415
            run = Run(run_el, paragraph)
            run.text = run_data["text"]
            run.font.underline = True
            run.font.color.rgb = None
            rpr = run._r.get_or_add_rPr()
            colour = parse_xml(
                f'<w:color {nsdecls("w")} w:val="8A4B12"/>')
            rpr.append(colour)
        else:
            run = paragraph.add_run(run_data["text"])
        run.bold = run_data["bold"] or None
        run.italic = run_data["italic"] or None
        run.font.strike = run_data["strike"] or None
        if run_data["code"]:
            run.font.name = "Consolas"


def _docx_quote(doc, payload: object, notes: list[str],
                sink: dict | None = None) -> None:
    """Quote paragraph; a nested quote indents further instead
    of leaking its ``>`` marker (Round T-B)."""
    level, text = _quote_parts(payload)
    paragraph = doc.add_paragraph(style="Quote")
    if level:
        # 360000 EMU = 1 cm per nesting level.
        paragraph.paragraph_format.left_indent = level * 360000
    _docx_fill(paragraph, text, notes, sink)


def _docx_list_style(kind: str, level: int) -> str:
    base = "List Bullet" if kind == "bullet" else "List Number"
    return base if level == 0 else f"{base} {level + 1}"


def _docx_rule(doc) -> None:
    """A horizontal rule as a bordered empty paragraph (Round
    S-B: Word and HTML exports silently dropped it)."""
    from docx.oxml import parse_xml  # noqa: PLC0415
    from docx.oxml.ns import nsdecls  # noqa: PLC0415

    paragraph = doc.add_paragraph()
    p_pr = paragraph._p.get_or_add_pPr()
    p_pr.append(parse_xml(
        f'<w:pBdr {nsdecls("w")}><w:bottom w:val="single" '
        'w:sz="6" w:space="1" w:color="C9B99B"/></w:pBdr>'))


def _tracked_line(line: str) -> tuple[str | None, str]:
    """(paragraph style, cleaned text) for one Markdown source line."""
    stripped = line.strip()
    m = re.match(r"^(#{1,6})[ \t]+(.+?)(?:[ \t]+#+)?[ \t]*$", stripped)
    if m:
        return f"Heading {len(m.group(1))}", _clean_inline(m.group(2))
    bullet = re.match(r"^(\s*)[-*+]\s+(.*)$", line)
    if bullet:
        return (_docx_list_style("bullet", _list_level(bullet.group(1))),
                _clean_inline(_bullet_text("- " + bullet.group(2))))
    number = re.match(r"^(\s*)\d+[.)]\s+(.*)$", line)
    if number:
        return (_docx_list_style("number", _list_level(number.group(1))),
                _clean_inline(number.group(2)))
    quote = re.match(r"^\s{0,3}>[ \t]?(.*)$", line)
    if quote:
        rest = quote.group(1)
        while True:  # nested markers are structure, not text
            nested = re.match(r"^\s{0,3}>[ \t]?(.*)$", rest)
            if not nested:
                break
            rest = nested.group(1)
        return "Quote", _clean_inline(rest)
    return None, _clean_inline(stripped)


def _export_tracked_docx(title: str, old: str, new: str) -> ExportResult:  # noqa: PLR0912,PLR0915 — one branch per change kind
    """Word file with real tracked changes (P15-OFFICE): added text in
    w:ins, removed text in w:del/w:delText, so Word's own Accept/Reject
    works on it. Line-based like the in-app review; tables and code are
    plain lines in this review copy, and footnote markers stay as
    written — both stated in the result note, never silent."""
    from datetime import UTC, datetime  # noqa: PLC0415

    from docx import Document  # noqa: PLC0415
    from docx.oxml import OxmlElement, parse_xml  # noqa: PLC0415
    from docx.oxml.ns import nsdecls, qn  # noqa: PLC0415

    from .spreadsheet import xml_safe  # noqa: PLC0415
    from .track_changes import (  # noqa: PLC0415
        TrackChangesError,
        change_opcodes,
        word_segments,
    )

    title = _clean_title(title)
    old = _check_text(old, "Content")
    new = _check_text(new, "Content")
    if not _visible(old) and not _visible(new):
        raise DocumentExportError(
            "There is nothing to export yet — write something first.")
    try:
        old_lines, new_lines, opcodes = change_opcodes(
            xml_safe(old or ""), xml_safe(new or ""))
    except TrackChangesError as exc:
        raise DocumentExportError(str(exc)) from exc
    # P51B106-F: identical versions exported claiming changes were
    # marked. Say plainly there are none; the file is a plain copy.
    no_changes = all(tag == "equal" for tag, *_ in opcodes)
    doc = Document()
    # Ask Word to show the markup (and keep tracking further edits).
    settings_el = doc.settings.element
    settings_el.insert(0, parse_xml(f'<w:trackRevisions {nsdecls("w")}/>'))
    stamp = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    counter = iter(range(1, 10 ** 9))

    def marked(paragraph, kind: str, text: str) -> None:
        if not text:
            return
        el = OxmlElement(f"w:{kind}")
        el.set(qn("w:id"), str(next(counter)))
        el.set(qn("w:author"), "Sangam")
        el.set(qn("w:date"), stamp)
        run = OxmlElement("w:r")
        node = OxmlElement("w:delText" if kind == "del" else "w:t")
        node.set(qn("xml:space"), "preserve")
        node.text = text
        run.append(node)
        el.append(run)
        paragraph._p.append(el)

    def paragraph_mark(paragraph, kind: str) -> None:
        # Whole-paragraph insertion/deletion, so Accept/Reject in Word
        # removes the paragraph itself, not just its words.
        p_pr = paragraph._p.get_or_add_pPr()
        r_pr = OxmlElement("w:rPr")
        el = OxmlElement(f"w:{kind}")
        el.set(qn("w:id"), str(next(counter)))
        el.set(qn("w:author"), "Sangam")
        el.set(qn("w:date"), stamp)
        r_pr.append(el)
        p_pr.append(r_pr)

    def emit(line: str, kind: str | None) -> None:
        style, text = _tracked_line(line)
        if not text:
            return
        paragraph = doc.add_paragraph(style=style)
        if kind is None:
            paragraph.add_run(text)
        else:
            paragraph_mark(paragraph, kind)
            marked(paragraph, kind, text)

    def emit_changed(old_line: str, new_line: str) -> None:
        style, old_text = _tracked_line(old_line)
        _style, new_text = _tracked_line(new_line)
        if not old_text and not new_text:
            return
        if not old_text:
            emit(new_line, "ins")
            return
        if not new_text:
            emit(old_line, "del")
            return
        paragraph = doc.add_paragraph(style=style)
        for segment in word_segments(old_text, new_text):
            if segment["kind"] == "equal":
                paragraph.add_run(segment["text"])
            elif segment["kind"] == "added":
                marked(paragraph, "ins", segment["text"])
            else:
                marked(paragraph, "del", segment["text"])

    for tag, i1, i2, j1, j2 in opcodes:
        if tag == "equal":
            for line in old_lines[i1:i2]:
                emit(line, None)
        elif tag == "insert":
            for line in new_lines[j1:j2]:
                emit(line, "ins")
        elif tag == "delete":
            for line in old_lines[i1:i2]:
                emit(line, "del")
        elif i2 - i1 == j2 - j1:
            for old_line, new_line in zip(old_lines[i1:i2],
                                          new_lines[j1:j2], strict=True):
                emit_changed(old_line, new_line)
        else:
            for line in old_lines[i1:i2]:
                emit(line, "del")
            for line in new_lines[j1:j2]:
                emit(line, "ins")
    if not doc.paragraphs:
        doc.add_paragraph()
    buf = io.BytesIO()
    doc.save(buf)
    note = (
        "No changes between these versions, so this Word file is a "
        "plain copy with nothing marked. Tables and code appear as "
        "plain lines in this review copy; footnote markers stay as "
        "written."
        if no_changes else
        "Word file with tracked changes marked - accept or reject "
        "them in Word. Tables and code appear as plain lines in "
        "this review copy; footnote markers stay as written.")
    return ExportResult(
        data=buf.getvalue(), filename=_safe_name(f"{title} tracked", "docx"),
        media_type=_MEDIA["docx"], note=note)


def _to_docx(title: str, content: str, artifact_type: str,  # noqa: PLR0912,PLR0915 — one branch per block kind/format
             notes: list[str] | None = None) -> tuple[bytes, str]:
    from docx import Document

    from .spreadsheet import xml_safe  # noqa: PLC0415 — lazy, same reason
    title, content = xml_safe(title), xml_safe(content)
    doc = Document()
    notes = notes or []
    sink = _new_picture_sink()
    if notes:
        _docx_add_footnotes(doc, notes)
    if artifact_type == "slides":
        # Per-slide blocks (not flattened bullets) so a table block
        # stays a real Word table (P14-OFFICE).
        for raw_part in re.split(r"(?m)^\s*(?:---|\*\*\*)\s*$", content):
            part, speaker_notes = _split_speaker_notes(raw_part)
            blocks = _rich_blocks(part)
            if not blocks and not speaker_notes:
                continue
            headed = False
            if not any(k.startswith("h") for k, _ in blocks):
                _docx_fill(doc.add_heading(level=1), title, notes, sink)
                headed = True
            for kind, payload in blocks:
                if kind.startswith("h") and not headed:
                    _docx_fill(doc.add_heading(level=1), str(payload), notes, sink)
                    headed = True
                elif kind.startswith("h"):
                    # Round S-B: RQ-D kept a slide's second heading
                    # in PowerPoint/OpenDocument/handout, but this
                    # Word path still dropped it — and code blocks
                    # and quotes below with it, all silently.
                    _docx_fill(doc.add_heading(level=2), str(payload),
                               notes)
                elif kind == "table":
                    rows = payload  # type: ignore[assignment]
                    table = doc.add_table(rows=0, cols=len(rows[0]))
                    for r in rows:
                        cells = table.add_row().cells
                        for i, val in enumerate(r):
                            _docx_fill(cells[i].paragraphs[0], val, notes, sink)
                elif kind == "bullet":
                    level, text = _bullet_parts(payload)
                    _docx_fill(doc.add_paragraph(
                        style=_docx_list_style("bullet", level)),
                        text, notes, sink)
                elif kind == "number":
                    num, text, level = _number_parts(payload)
                    _docx_fill(doc.add_paragraph(
                        style=_docx_list_style("bullet", level)),
                        f"{num}. {text}" if num is not None else text,
                        notes)
                elif kind == "code":
                    doc.add_paragraph(
                        _footnote_brackets(str(payload)),
                        style="Intense Quote")
                elif kind == "quote":
                    _docx_quote(doc, payload, notes, sink)
                elif kind == "rule":
                    _docx_rule(doc)
                elif kind == "para":
                    _docx_fill(doc.add_paragraph(style="List Bullet"),
                               str(payload), notes, sink)
            if speaker_notes:
                para = doc.add_paragraph()
                run = para.add_run(f"Speaker notes: {speaker_notes}")
                run.italic = True
    elif artifact_type == "sheet":
        doc.add_heading(title, level=1)
        rows = _rows(content, artifact_type, keep_links=True)
        table = doc.add_table(rows=0, cols=max(len(r) for r in rows))
        for row_idx, r in enumerate(rows):
            cells = table.add_row().cells
            for i, val in enumerate(r):
                # RAH-D: _docx_fill so a cell link is a real Word
                # hyperlink (plain cells arrive escaped, literal).
                _docx_fill(cells[i].paragraphs[0], val, notes, sink)
                if row_idx == 0:
                    for run in cells[i].paragraphs[0].runs:
                        run.bold = True
        if table.rows:  # heading row repeats on every printed page
            tr_pr = table.rows[0]._tr.get_or_add_trPr()
            from docx.oxml import OxmlElement
            tbl_header = OxmlElement("w:tblHeader")
            tbl_header.set(
                "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}val",
                "true")
            tr_pr.append(tbl_header)
    else:
        for kind, payload in _rich_blocks(content):
            if kind == "table":
                rows = payload  # type: ignore[assignment]
                table = doc.add_table(rows=0, cols=max(len(r) for r in rows))
                for r in rows:
                    cells = table.add_row().cells
                    for i, val in enumerate(r):
                        _docx_fill(cells[i].paragraphs[0], val, notes, sink)
            elif kind.startswith("h"):
                _docx_fill(doc.add_heading(level=int(kind[1])),
                           str(payload), notes, sink)
            elif kind == "bullet":
                level, text = _bullet_parts(payload)
                _docx_fill(doc.add_paragraph(
                    style=_docx_list_style("bullet", level)), text, notes, sink)
            elif kind == "number":
                _num, text, level = _number_parts(payload)
                _docx_fill(doc.add_paragraph(
                    style=_docx_list_style("number", level)), text, notes, sink)
            elif kind == "code":
                doc.add_paragraph(_footnote_brackets(str(payload)),
                                  style="Intense Quote")
            elif kind == "quote":
                _docx_quote(doc, payload, notes, sink)
            elif kind == "rule":
                _docx_rule(doc)
            elif kind == "para":
                _docx_fill(doc.add_paragraph(), str(payload), notes, sink)
    buf = io.BytesIO(); doc.save(buf)
    return buf.getvalue(), _picture_note(sink)


def _to_xlsx(title: str, content: str, artifact_type: str) -> bytes:
    wb = _sheet_workbook(content, artifact_type)
    if wb is not None:
        from .spreadsheet import export_xlsx  # noqa: PLC0415 — lazy, same reason
        return export_xlsx(wb)
    from openpyxl import Workbook

    from .spreadsheet import xml_safe  # noqa: PLC0415 — lazy, same reason
    wb = Workbook(); ws = wb.active
    # Excel sheet titles forbid []:*?/\ — a document title with one
    # must not crash the export (P11-STRESS).
    ws.title = re.sub(r"[\[\]:*?/\\]", " ",
                      xml_safe(title or "Sheet")).strip()[:31] or "Sheet"
    for r in _rows(content, artifact_type):
        ws.append([_num(xml_safe(c)) for c in r])
    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = min(
            48, max(10, max(len(str(c.value or "")) for c in col) + 2))
    buf = io.BytesIO(); wb.save(buf); return buf.getvalue()


def _num(value: str):
    # A text cell that looks like a formula must stay text in Excel
    # (formula injection — P11-STRESS), and non-finite numbers are
    # not valid cell values.
    # FIX23-BACKEND: the formula guard ran before the number check,
    # so every negative amount ("-500") exported as the text
    # "'-500" and Excel sums silently skipped it. A plain number
    # (sign included) is a number; only non-numeric formula shapes
    # ("-2+2", "=SUM(..)", "@SUM(..)") stay guarded text. Leading
    # zeros ("007", a PIN/ID) and integers past Excel's exact
    # 15-digit precision also stay text instead of losing digits.
    stripped = value.strip()
    digits = stripped.lstrip("+-")
    if digits.isdigit():
        if (len(digits) > 1 and digits.startswith("0")) \
                or len(digits) > 15:
            return value
        return int(stripped)
    try:
        number = float(stripped)
    except ValueError:
        number = None
    if number is not None:
        import math  # noqa: PLC0415 — export-local
        if math.isfinite(number) and not re.fullmatch(
                r"[+-]?0\d+(\.\d+)?", stripped):
            return number
        return value
    if value.lstrip(" \t\r\n")[:1] in ("=", "+", "-", "@"):
        return "'" + value
    return value


def _picture_grid(pictures: list, x: float, y: float,  # noqa: PLR0913,PLR0917 — one band's full identity
                  w: float, h: float, gap: float) -> list:
    """(picture, x, y, w, h) cells in a band, aspect kept.

    Markdown slides carry no picture position or size, so shown
    pictures share a band under the points in reading order,
    each at its natural size shrunk to its cell and never
    enlarged past 2.5x (a tiny icon stays an icon, a photo
    fills its cell). Units are the caller's (inches or cm);
    natural size is converted from cm by ``unit_cm``.
    """
    import math  # noqa: PLC0415 — export-local

    count = len(pictures)
    cols = min(count, max(1, math.ceil(math.sqrt(count))))
    rows = math.ceil(count / cols)
    cell_w = (w - gap * (cols - 1)) / cols
    cell_h = (h - gap * (rows - 1)) / rows
    cells = []
    for index, picture in enumerate(pictures):
        col, row = index % cols, index // cols
        nat_w, nat_h = picture["natural_cm"]
        cells.append((picture, x + col * (cell_w + gap),
                      y + row * (cell_h + gap), cell_w, cell_h,
                      nat_w, nat_h))
    return cells


def _fit_picture(nat_w: float, nat_h: float, cell_w: float,
                 cell_h: float, unit_cm: float):
    """(w, h) in caller units: natural, shrunk to fit, <=2.5x."""
    w, h = nat_w / unit_cm, nat_h / unit_cm
    if not w or not h:
        return cell_w, cell_h
    scale = min(cell_w / w, cell_h / h, 2.5)
    return w * scale, h * scale


def _to_pptx(title: str, content: str, artifact_type: str,
             notes: list[str] | None = None) -> tuple[bytes, str]:
    from .spreadsheet import xml_safe  # noqa: PLC0415 — lazy, same reason
    slides = _slides(xml_safe(content), xml_safe(title),
                     picture_fmt="pptx")
    if len(slides) > 200:
        # python-pptx slows superlinearly; a 5,000-slide markdown
        # deck must refuse honestly instead of hanging the export.
        raise DocumentExportError(
            "A presentation export holds at most 200 slides — "
            "split this deck and export again.")
    from pptx import Presentation
    from pptx.util import Inches

    prs = Presentation()
    layout = prs.slide_layouts[1]
    sink = _new_picture_sink()
    for head, bullets, speaker_notes, pictures, slide_sink in slides:
        for key in sink:
            sink[key] += slide_sink[key]
        slide = prs.slides.add_slide(layout)
        slide.shapes.title.text = _footnote_brackets(head)
        body_shape = slide.placeholders[1]
        body = body_shape.text_frame
        body.text = _footnote_brackets(bullets[0][1]) if bullets else ""
        if bullets:
            body.paragraphs[0].level = bullets[0][0]
        for level, text in bullets[1:]:
            para = body.add_paragraph()
            para.text = _footnote_brackets(text)
            para.level = level
        if pictures:
            # Round V-A: show the pictures in a band under the
            # points (the whole body area when there are none),
            # shrinking the points box so nothing overlaps.
            # Set the whole box: the placeholder's size is
            # inherited from the layout, and setting height alone
            # wrote a zero width (bullets vanished in LibreOffice).
            body_shape.left, body_shape.top = Inches(0.5), Inches(1.75)
            body_shape.width = Inches(9.0)
            if bullets:
                body_shape.height = Inches(2.55)
                band_y, band_h = 4.45, 2.55
            else:
                body_shape.height = Inches(0.1)
                band_y, band_h = 1.75, 5.25
            for picture, cx, cy, cw, ch, nat_w, nat_h in \
                    _picture_grid(pictures, 0.5, band_y, 9.0,
                                  band_h, 0.2):
                w, h = _fit_picture(nat_w, nat_h, cw, ch, 2.54)
                shape = slide.shapes.add_picture(
                    io.BytesIO(picture["raw"]),
                    Inches(cx + (cw - w) / 2),
                    Inches(cy + (ch - h) / 2),
                    Inches(w), Inches(h))
                if picture["alt"]:
                    shape._element.nvPicPr.cNvPr.set(
                        "descr", xml_safe(picture["alt"]))
        if speaker_notes:
            slide.notes_slide.notes_text_frame.text = speaker_notes
    if notes:
        slide = prs.slides.add_slide(layout)
        slide.shapes.title.text = "Notes"
        body = slide.placeholders[1].text_frame
        body.text = f"1. {notes[0]}"
        for i, note in enumerate(notes[1:], 2):
            body.add_paragraph().text = f"{i}. {note}"
    buf = io.BytesIO(); prs.save(buf)
    return buf.getvalue(), _picture_note(sink)


def _html_list(items: list[tuple[str, int, str, int | None]]) -> str:
    """Nested <ul>/<ol> for (kind, level, inner HTML, number) items.

    Round S-B: list items exported as bare <li> elements with no
    list around them (invalid HTML a screen reader cannot read
    as a list), and nesting was flattened away."""
    def render(pos: int, level: int) -> tuple[str, int]:
        kind = items[pos][0]
        tag = "ol" if kind == "number" else "ul"
        out = [f"<{tag}>"]
        while pos < len(items) and items[pos][1] == level \
                and items[pos][0] == kind:
            _kind, _level, inner, number = items[pos]
            value = f' value="{number}"' if number is not None else ""
            pos += 1
            nested = ""
            while pos < len(items) and items[pos][1] > level:
                piece, pos = render(pos, items[pos][1])
                nested += piece
            out.append(f"<li{value}>{inner}{nested}</li>")
        out.append(f"</{tag}>")
        return "".join(out), pos

    out, pos = [], 0
    while pos < len(items):
        piece, pos = render(pos, items[pos][1])
        out.append(piece)
    return "".join(out)


def _to_html(title: str, content: str, artifact_type: str,
             notes: list[str] | None = None) -> bytes:
    if artifact_type == "html":
        return content.encode()
    parts = []
    if artifact_type == "sheet":
        # RAH-D: keep cell links as real links; plain cells
        # arrive escaped so their words stay literal.
        rows = _rows(content, artifact_type, keep_links=True)
        head = ("<thead><tr>" + "".join(
            f"<th>{_inline_html(c)}</th>" for c in rows[0]) + "</tr></thead>")
        body = "<tbody>" + "".join(
            "<tr>" + "".join(f"<td>{_inline_html(c)}</td>" for c in r) + "</tr>"
            for r in rows[1:]) + "</tbody>"
        parts.append(f"<h1>{html_lib.escape(title)}</h1><table>{head}{body}</table>")
        wb = _sheet_workbook(content, artifact_type)
        if wb is not None:
            from .spreadsheet import chart_data  # noqa: PLC0415 — lazy, same reason
            active = wb.get("active", 0)
            for chart in wb["sheets"][active].get("charts", []):
                parts.append(_chart_svg(chart_data(wb, active, chart)))
    elif artifact_type == "slides":
        for head, bullets, _notes, _pics, _sink in _slides(
                content, title, rich=True):
            listing = _html_list([
                ("bullet", level, _inline_html(text), None)
                for level, text in bullets]) if bullets else ""
            parts.append(f"<section><h2>{_inline_html(head)}</h2>"
                         + listing + "</section>")
    else:
        blocks = _rich_blocks(content)
        headings = [_clean_inline(str(payload)) for kind, payload in blocks
                    if kind.startswith("h")]
        if len(headings) >= 2:
            # A plain Contents list with jump links (P12) — long
            # documents stay navigable in the exported page.
            items = "".join(
                f'<li><a href="#part-{i}">{html_lib.escape(h)}</a></li>'
                for i, h in enumerate(headings, 1))
            parts.append(f"<nav><h2>Contents</h2><ol>{items}</ol></nav>")
        heading_no = 0
        index = 0
        while index < len(blocks):
            kind, payload = blocks[index]
            if kind in ("bullet", "number"):
                items = []
                while index < len(blocks) \
                        and blocks[index][0] in ("bullet", "number"):
                    item_kind, item_payload = blocks[index]
                    if item_kind == "bullet":
                        level, text = _bullet_parts(item_payload)
                        items.append((item_kind, level,
                                      _inline_html(text), None))
                    else:
                        number, text, level = _number_parts(item_payload)
                        items.append((item_kind, level,
                                      _inline_html(text), number))
                    index += 1
                parts.append(_html_list(items))
                continue
            if kind == "table":
                parts.append("<table>" + "".join(
                    "<tr>" + "".join(f"<td>{_inline_html(c)}</td>" for c in r) + "</tr>"
                    for r in payload) + "</table>")  # type: ignore[union-attr]
            elif kind.startswith("h"):
                heading_no += 1
                parts.append(f'<{kind} id="part-{heading_no}">'
                             f"{_inline_html(str(payload))}</{kind}>")
            elif kind == "code":
                parts.append(f"<pre>{html_lib.escape(str(payload))}</pre>")
            elif kind == "quote":
                level, text = _quote_parts(payload)
                parts.append("<blockquote>" * (level + 1) + "<p>"
                             f"{_inline_html(text)}"
                             "</p>" + "</blockquote>" * (level + 1))
            elif kind == "rule":
                parts.append("<hr>")
            elif kind == "para":
                parts.append(f"<p>{_inline_html(str(payload))}</p>")
            index += 1
    if notes:
        items = "".join(
            f'<li id="fn-{i}">{html_lib.escape(note)} '
            f'<a href="#fnref-{i}" aria-label="Back to note {i} reference">\u21a9</a></li>'
            for i, note in enumerate(notes, 1))
        parts.append(f"<section><h2>Notes</h2><ol>{items}</ol></section>")
    seen_refs: dict[str, int] = {}

    def _ref_html(match: re.Match) -> str:
        number = match.group(1)
        seen_refs[number] = seen_refs.get(number, 0) + 1
        suffix = "" if seen_refs[number] == 1 else f"-{seen_refs[number]}"
        return (f'<sup><a href="#fn-{number}" id="fnref-{number}{suffix}" '
                f'aria-label="Footnote {number}">{number}</a></sup>')

    body_html = _FOOTNOTE_TOKEN.sub(_ref_html, "\n".join(parts))
    # P51B10-B: a Hindi document exported as lang="en", so a
    # screen reader read Devanagari with English rules. The
    # dominant script names the language; mixed/English stays
    # en (Hinglish is Latin script and reads as en).
    _devanagari = sum(1 for ch in content
                      if "\u0900" <= ch <= "\u097f")
    _latin = sum(1 for ch in content if ch.isascii() and ch.isalpha())
    _lang = "hi" if _devanagari > _latin else "en"
    doc = ("<!DOCTYPE html>\n<html lang=\"" + _lang
           + "\"><head><meta charset=\"utf-8\">"
           f"<title>{html_lib.escape(title)}</title>"
           "<style>body{font-family:system-ui,sans-serif;max-width:760px;margin:40px auto;"
           "padding:0 20px;line-height:1.6}table{border-collapse:collapse}"
           "td{border:1px solid #ccc;padding:6px 10px}</style></head><body>"
           + body_html + "</body></html>")
    return doc.encode()


# ------------------------------------------------- P10-SLIDES deck export
# A drag-editor deck (backend.slide_deck JSON) exports positioned:
# PowerPoint text boxes / shapes / pictures / speaker notes, and a
# landscape PDF page per slide. Other formats use the deck's markdown
# form. Remote pictures are never fetched (no SSRF surface); only
# uploaded data-URI pictures embed, and the note says so when one is
# skipped.
_DECK_THEMES = {  # theme -> (background, ink) matching the paper/chalk UI
    "paper": ("F3EDE0", "262019"),
    "chalk": ("1C1A17", "EFE7D8"),
    "plain": ("FFFFFF", "1A1A1A"),
}
MAX_DECK_EXPORT_CHARS = 12_000_000


def _deck_or_none(content: str, artifact_type: str):
    if artifact_type != "slides":
        return None
    from .slide_deck import SlideDeckError, is_deck_content, parse_deck
    if not is_deck_content(content):
        return None
    try:
        return parse_deck(content)
    except SlideDeckError as exc:
        raise DocumentExportError(str(exc)) from exc


def _image_bytes(src: str) -> bytes | None:
    import base64
    if not src.startswith("data:image/"):
        return None
    try:
        return base64.b64decode(src.split(",", 1)[1], validate=False)
    except (ValueError, IndexError):
        return None


def _image_natural_cm(raw: bytes) -> tuple[float, float] | None:  # noqa: PLR0911,PLR0912,PLR0915 — one branch per image format
    """A picture's natural size in cm (pixels at its own DPI, 96
    when the file carries none) — the coordinate space an
    OpenDocument fo:clip is measured in, proven against
    LibreOffice. None when the size cannot be read."""
    import struct

    def cm(px: int, dpi: float) -> float:
        return px / dpi * 2.54 if dpi > 0 else px / 96 * 2.54

    try:
        if raw[:8] == b"\x89PNG\r\n\x1a\n":
            width = height = None
            dpi_x = dpi_y = 96.0
            pos = 8
            while pos + 8 <= len(raw):
                length = struct.unpack(">I", raw[pos:pos + 4])[0]
                kind = raw[pos + 4:pos + 8]
                chunk = raw[pos + 8:pos + 8 + length]
                if kind == b"IHDR" and len(chunk) >= 8:
                    width, height = struct.unpack(">II", chunk[:8])
                elif kind == b"pHYs" and len(chunk) >= 9 \
                        and chunk[8] == 1:
                    ppu_x, ppu_y = struct.unpack(">II", chunk[:8])
                    if ppu_x and ppu_y:
                        dpi_x, dpi_y = ppu_x * 0.0254, ppu_y * 0.0254
                elif kind == b"IDAT":
                    break
                pos += 12 + length
            if width and height:
                return cm(width, dpi_x), cm(height, dpi_y)
        elif raw[:2] == b"\xff\xd8":  # JPEG
            dpi_x = dpi_y = 96.0
            i = 2
            while i + 9 < len(raw) and raw[i] == 0xFF:
                marker = raw[i + 1]
                length = int.from_bytes(raw[i + 2:i + 4], "big")
                seg = raw[i + 4:i + 2 + length]
                if marker == 0xE0 and seg[:5] == b"JFIF\x00" \
                        and len(seg) >= 12 and seg[7] in (1, 2):
                    dens_x = int.from_bytes(seg[8:10], "big")
                    dens_y = int.from_bytes(seg[10:12], "big")
                    factor = 1 if seg[7] == 1 else 2.54
                    if dens_x and dens_y:
                        dpi_x, dpi_y = dens_x * factor, dens_y * factor
                elif marker in (0xC0, 0xC1, 0xC2) and len(seg) >= 5:
                    height = int.from_bytes(seg[1:3], "big")
                    width = int.from_bytes(seg[3:5], "big")
                    if width and height:
                        return cm(width, dpi_x), cm(height, dpi_y)
                i += 2 + length
        elif raw[:6] in (b"GIF87a", b"GIF89a") and len(raw) >= 10:
            width, height = struct.unpack("<HH", raw[6:10])
            if width and height:
                return cm(width, 96), cm(height, 96)
        elif raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
            kind = raw[12:16]
            if kind == b"VP8X" and len(raw) >= 30:
                width = int.from_bytes(raw[24:27], "little") + 1
                height = int.from_bytes(raw[27:30], "little") + 1
                return cm(width, 96), cm(height, 96)
            if kind == b"VP8L" and len(raw) >= 25:
                bits = int.from_bytes(raw[21:25], "little")
                return (cm((bits & 0x3FFF) + 1, 96),
                        cm(((bits >> 14) & 0x3FFF) + 1, 96))
            if kind == b"VP8 " and len(raw) >= 30 \
                    and raw[23:26] == b"\x9d\x01\x2a":
                width = int.from_bytes(raw[26:28], "little") & 0x3FFF
                height = int.from_bytes(raw[28:30], "little") & 0x3FFF
                if width and height:
                    return cm(width, 96), cm(height, 96)
    except (struct.error, IndexError, OverflowError):
        return None
    return None


def _deck_to_pptx(title: str, deck: dict) -> tuple[bytes, str]:  # noqa: PLR0912,PLR0915 — one branch per block kind
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import PP_ALIGN
    from pptx.util import Inches, Pt

    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    blank = prs.slide_layouts[6]
    bg, ink = _DECK_THEMES.get(deck["theme"], _DECK_THEMES["paper"])
    sink = _new_picture_sink()
    for slide_data in deck["slides"]:
        slide = prs.slides.add_slide(blank)
        slide.background.fill.solid()
        slide.background.fill.fore_color.rgb = RGBColor.from_string(bg)
        for b in slide_data["blocks"]:
            x, y = Inches(13.333 * b["x"] / 100), Inches(7.5 * b["y"] / 100)
            w, h = Inches(13.333 * b["w"] / 100), Inches(7.5 * b["h"] / 100)
            if b["kind"] == "text":
                if not b["text"].strip():
                    continue
                frame = slide.shapes.add_textbox(x, y, w, h).text_frame
                frame.word_wrap = True
                from .spreadsheet import xml_safe  # noqa: PLC0415 — lazy, same reason
                for i, line in enumerate(b["text"].split("\n")):
                    para = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
                    para.text = xml_safe(line)
                    para.alignment = {"left": PP_ALIGN.LEFT, "center": PP_ALIGN.CENTER,
                                      "right": PP_ALIGN.RIGHT}[b["align"]]
                    for run in para.runs:
                        run.font.size = Pt(b["size"])
                        run.font.bold = b["bold"]
                        run.font.color.rgb = RGBColor.from_string(
                            (b["color"] or f"#{ink}").lstrip("#"))
            elif b["kind"] == "shape":
                kind = {"rect": MSO_SHAPE.RECTANGLE, "ellipse": MSO_SHAPE.OVAL,
                        "line": MSO_SHAPE.RECTANGLE}[b["shape"]]
                shape = slide.shapes.add_shape(kind, x, y, w, h)
                shape.fill.solid()
                shape.fill.fore_color.rgb = RGBColor.from_string(b["fill"].lstrip("#"))
                shape.line.fill.background()
                shape.shadow.inherit = False
            elif b["kind"] == "table":
                from .spreadsheet import xml_safe  # noqa: PLC0415
                rows = b["rows"]
                shape = slide.shapes.add_table(
                    len(rows), len(rows[0]), x, y, w, h)
                table = shape.table
                for r, row in enumerate(rows):
                    for c, value in enumerate(row):
                        cell = table.cell(r, c)
                        cell.text = xml_safe(value)
                        cell.fill.solid()
                        cell.fill.fore_color.rgb = RGBColor.from_string(
                            "E8DCC4" if r == 0 and b["header"] else bg)
                        for para in cell.text_frame.paragraphs:
                            for run in para.runs:
                                run.font.size = Pt(b["size"])
                                run.font.bold = bool(r == 0 and b["header"])
                                run.font.color.rgb = RGBColor.from_string(ink)
            else:  # image
                # Round V-A: WebP converts to PNG (PowerPoint
                # cannot carry WebP); a web or damaged picture is
                # named where it stood, not silently skipped
                # while the note called it "linked".
                prepared = _prepare_picture(
                    b["src"], b.get("alt") or "Picture", "pptx", sink)
                if prepared is None:
                    from .spreadsheet import xml_safe  # noqa: PLC0415
                    frame = slide.shapes.add_textbox(
                        x, y, w, h).text_frame
                    frame.word_wrap = True
                    frame.text = xml_safe(
                        f"[Picture: {b.get('alt') or 'Picture'} — "
                        "not shown in this file]")
                    continue
                try:
                    picture = slide.shapes.add_picture(
                        io.BytesIO(prepared["raw"]), x, y, w, h)
                    if b.get("alt"):
                        # Alt text for screen readers (P22-OFFICE).
                        from .spreadsheet import xml_safe  # noqa: PLC0415
                        picture._element.nvPicPr.cNvPr.set(
                            "descr", xml_safe(b["alt"]))
                    crop = b.get("crop")
                    if crop:  # native PowerPoint crop (P14-OFFICE)
                        picture.crop_left = crop["l"]
                        picture.crop_top = crop["t"]
                        picture.crop_right = crop["r"]
                        picture.crop_bottom = crop["b"]
                except Exception:
                    sink["bad"] += 1
        if slide_data["notes"].strip():
            from .spreadsheet import xml_safe  # noqa: PLC0415 — lazy, same reason
            slide.notes_slide.notes_text_frame.text = \
                xml_safe(slide_data["notes"])
    buf = io.BytesIO(); prs.save(buf)
    return buf.getvalue(), _picture_note(sink)


def _pdf_image_stdlib(src: str):
    """(data, width, height, filter) for a data-URI picture, or None.

    JPEG embeds as-is (DCTDecode); 8-bit PNG is unfiltered with zlib
    and re-encoded RGB (FlateDecode). No fetching. Anything else
    (GIF/WebP, interlaced or 16-bit PNG, grey/CMYK JPEG) returns
    None here and _pdf_image decodes it with Pillow instead —
    Round V-A: those pictures used to be skipped while the note
    falsely called them "linked".
    """
    raw = _image_bytes(src)
    if raw is None:
        return None
    if raw[:2] == b"\xff\xd8":  # JPEG: find a start-of-frame for size
        i = 2
        while i + 9 < len(raw):
            if raw[i] != 0xFF:
                return None
            marker, length = raw[i + 1], int.from_bytes(raw[i + 2:i + 4], "big")
            if marker in (0xC0, 0xC1, 0xC2):
                h = int.from_bytes(raw[i + 5:i + 7], "big")
                w = int.from_bytes(raw[i + 7:i + 9], "big")
                # Grey/CMYK JPEG under /DeviceRGB would show wrong
                # colours; Pillow converts those instead.
                if raw[i + 9] != 3 or not w or not h:
                    return None
                return raw, w, h, b"DCTDecode"
            i += 2 + length
        return None
    if raw[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    import struct
    import zlib
    pos, idat, palette, header = 8, b"", b"", None
    while pos + 8 <= len(raw):
        length = struct.unpack(">I", raw[pos:pos + 4])[0]
        kind, chunk = raw[pos + 4:pos + 8], raw[pos + 8:pos + 8 + length]
        if kind == b"IHDR":
            header = struct.unpack(">IIBBBBB", chunk[:13])
        elif kind == b"PLTE":
            palette = chunk
        elif kind == b"IDAT":
            idat += chunk
        pos += 12 + length
    if not header or not idat:
        return None
    width, height, depth, colour, _comp, _filt, interlace = header
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(colour)
    if depth != 8 or interlace or channels is None or width * height > 16_000_000:
        return None
    # Bounded decompression (P10-STRESS): the IDAT must expand to
    # exactly the scanlines the header declares, never gigabytes.
    expected = height * (width * channels + 1)
    try:
        inflater = zlib.decompressobj()
        scan = inflater.decompress(idat, expected + 1)
    except zlib.error:
        return None
    if len(scan) > expected or inflater.unconsumed_tail:
        return None
    stride = width * channels
    if len(scan) < height * (stride + 1):
        return None
    rows, prev = [], bytearray(stride)
    for y in range(height):
        line = bytearray(scan[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        filt = scan[y * (stride + 1)]
        for i in range(stride):
            left = line[i - channels] if i >= channels else 0
            up, up_left = prev[i], prev[i - channels] if i >= channels else 0
            if filt == 1:
                line[i] = (line[i] + left) & 0xFF
            elif filt == 2:
                line[i] = (line[i] + up) & 0xFF
            elif filt == 3:
                line[i] = (line[i] + (left + up) // 2) & 0xFF
            elif filt == 4:
                p = left + up - up_left
                pa, pb, pc = abs(p - left), abs(p - up), abs(p - up_left)
                line[i] = (line[i] + (left if pa <= pb and pa <= pc
                                      else up if pb <= pc else up_left)) & 0xFF
            elif filt != 0:
                return None
        rows.append(bytes(line)); prev = line
    rgb = bytearray()
    for line in rows:
        if colour == 2:
            rgb += line
        elif colour == 6:
            for i in range(0, len(line), 4):
                a = line[i + 3]
                rgb += bytes((c * a + 255 * (255 - a)) // 255
                             for c in line[i:i + 3])
        elif colour == 0:
            for v in line:
                rgb += bytes((v, v, v))
        elif colour == 4:
            for i in range(0, len(line), 2):
                a = line[i + 1]
                v = (line[i] * a + 255 * (255 - a)) // 255
                rgb += bytes((v,) * 3)
        else:  # palette
            for idx in line:
                rgb += palette[idx * 3:idx * 3 + 3] or b"\x00\x00\x00"
    return zlib.compress(bytes(rgb)), width, height, b"FlateDecode"


def _pdf_image(src: str):
    """_pdf_image_stdlib, with a Pillow decode for the rest.

    GIF/WebP (first frame), interlaced/16-bit PNG and grey/CMYK
    JPEG become plain RGB (FlateDecode), alpha on white, bounded
    by the same pixel cap as every other picture path.
    """
    embedded = _pdf_image_stdlib(src)
    if embedded is not None:
        return embedded
    raw = _image_bytes(src)
    if not raw:
        return None
    try:
        from PIL import Image  # noqa: PLC0415 — export-local
    except Exception:  # noqa: BLE001 — named in words by the caller
        return None
    if not hasattr(Image, "open") or not hasattr(Image, "new"):
        return None
    try:
        with Image.open(io.BytesIO(raw)) as image:
            width, height = image.size
            if not width or not height \
                    or width * height > _MAX_PICTURE_PIXELS:
                return None
            image.seek(0)
            image.load()
            frame = image.convert("RGBA") \
                if image.mode in ("RGBA", "LA", "P") else \
                image.convert("RGB")
            if frame.mode == "RGBA":
                background = Image.new("RGB", frame.size,
                                       (255, 255, 255))
                background.paste(frame, mask=frame.split()[3])
                frame = background
            import zlib  # noqa: PLC0415 — export-local
            return (zlib.compress(frame.tobytes()), width, height,
                    b"FlateDecode")
    except Exception:  # noqa: BLE001 — damaged picture: named, not shown
        return None


def _rgb(hex_colour: str) -> tuple[float, float, float]:
    h = hex_colour.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))  # type: ignore[return-value]


def _slide_draw(deck: dict, slide_data: dict, add, stats: dict,  # noqa: PLR0912,PLR0915 — one branch per block kind
                xobjects: list) -> list[bytes]:
    """PDF drawing commands for one slide in 960x540 space (shared by
    the slide PDF and the handout, which scales it onto A4)."""
    bg, ink = _DECK_THEMES.get(deck["theme"], _DECK_THEMES["paper"])
    stream: list[bytes] = []
    r, g, bl = _rgb(bg)
    stream.append(b"%.3f %.3f %.3f rg 0 0 960 540 re f" % (r, g, bl))
    # xobjects is the caller's list: image names registered here must
    # reach the page resources, or the PDF draws /ImN names that do
    # not exist (P11-STRESS — it used to shadow the list).
    for b in slide_data["blocks"]:
        x, w = 9.6 * b["x"], 9.6 * b["w"]
        top, h = 540 - 5.4 * b["y"], 5.4 * b["h"]
        if b["kind"] == "shape":
            r, g, bl = _rgb(b["fill"])
            if b["shape"] == "ellipse":
                cx, cy, rx, ry = x + w / 2, top - h / 2, w / 2, h / 2
                k = 0.5523
                stream.append(
                    b"%.3f %.3f %.3f rg %.1f %.1f m %.1f %.1f %.1f %.1f %.1f %.1f c "
                    b"%.1f %.1f %.1f %.1f %.1f %.1f c %.1f %.1f %.1f %.1f %.1f %.1f c "
                    b"%.1f %.1f %.1f %.1f %.1f %.1f c f" % (
                        r, g, bl, cx + rx, cy, cx + rx, cy + k * ry,
                        cx + k * rx, cy + ry, cx, cy + ry,
                        cx - k * rx, cy + ry, cx - rx, cy + k * ry, cx - rx, cy,
                        cx - rx, cy - k * ry, cx - k * rx, cy - ry, cx, cy - ry,
                        cx + k * rx, cy - ry, cx + rx, cy - k * ry, cx + rx, cy))
            else:
                stream.append(b"%.3f %.3f %.3f rg %.1f %.1f %.1f %.1f re f"
                              % (r, g, bl, x, top - h, w, h))
        elif b["kind"] == "text":
            r, g, bl = _rgb(b["color"] or f"#{ink}")
            size = b["size"] * 0.75  # editor px at 1280 wide -> points
            yy = top - size
            for line in b["text"].split("\n"):
                for chunk in _wrap(line, max(8, int(w / (size * 0.52)))):
                    enc = chunk.encode("cp1252", "replace")
                    stats["replaced"] += enc.count(b"?") - chunk.count("?")
                    esc = enc.replace(b"\\", b"\\\\").replace(
                        b"(", b"\\(").replace(b")", b"\\)")
                    tx = x
                    if b["align"] in ("center", "right"):
                        text_w = len(chunk) * size * 0.52
                        tx = x + max(0, (w - text_w) / (2 if b["align"] == "center" else 1))
                    stream.append(
                        b"BT /%s %.1f Tf %.3f %.3f %.3f rg %.1f %.1f Td (%s) Tj ET"
                        % (b"F2" if b["bold"] else b"F1", size, r, g, bl, tx, yy, esc))
                    yy -= size * 1.25
        elif b["kind"] == "table":
            rows = b["rows"]
            cols = len(rows[0])
            cell_w, cell_h = w / cols, h / len(rows)
            size = b["size"] * 0.75
            for r, row in enumerate(rows):
                row_top = top - r * cell_h
                if r == 0 and b["header"]:
                    stream.append(b"0.910 0.863 0.769 rg %.1f %.1f %.1f %.1f re f"
                                  % (x, row_top - cell_h, w, cell_h))
                for c, value in enumerate(row):
                    cx = x + c * cell_w
                    stream.append(
                        b"0.725 0.659 0.533 RG %.1f %.1f %.1f %.1f re S"
                        % (cx, row_top - cell_h, cell_w, cell_h))
                    text = str(value)
                    room = max(4, int((cell_w - 8) / (size * 0.52)))
                    if len(text) > room:
                        text = text[:max(1, room - 3)] + "..."
                    enc = text.encode("cp1252", "replace")
                    stats["replaced"] += enc.count(b"?") - text.count("?")
                    esc = enc.replace(b"\\", b"\\\\").replace(
                        b"(", b"\\(").replace(b")", b"\\)")
                    ir, ig, ib = _rgb(f"#{ink}")
                    stream.append(
                        b"BT /%s %.1f Tf %.3f %.3f %.3f rg %.1f %.1f Td (%s) Tj ET"
                        % (b"F2" if r == 0 and b["header"] else b"F1",
                           size, ir, ig, ib, cx + 4,
                           row_top - cell_h / 2 - size / 3, esc))
        else:  # image: JPEG/PNG direct, GIF/WebP decoded (V-A)
            embedded = _pdf_image(b["src"])
            if embedded is None:
                # Named where it stood; web and damaged counted
                # apart so the note never calls an embedded
                # picture "linked".
                if str(b["src"]).startswith("data:image/"):
                    stats["bad"] = stats.get("bad", 0) + 1
                else:
                    stats["skipped"] += 1
                label = f"[Picture: {b.get('alt') or 'Picture'}]"
                enc = label.encode("cp1252", "replace")
                stats["replaced"] += enc.count(b"?") - label.count("?")
                esc = enc.replace(b"\\", b"\\\\").replace(
                    b"(", b"\\(").replace(b")", b"\\)")
                ir, ig, ib = _rgb(f"#{ink}")
                stream.append(
                    b"BT /F1 14 Tf %.3f %.3f %.3f rg %.1f %.1f Td "
                    b"(%s) Tj ET" % (ir, ig, ib, x, top - 18, esc))
                continue
            data, iw, ih, filt = embedded
            if str(b["src"]).startswith("data:image/gif"):
                checked = _pil_picture(_image_bytes(b["src"]) or b"")
                if isinstance(checked, tuple) and checked[2]:
                    stats["animated_still"] = \
                        stats.get("animated_still", 0) + 1
            name = b"Im%d" % (len(xobjects) + 1)
            img_id = add(b"<< /Type /XObject /Subtype /Image /Width %d /Height %d "
                         b"/ColorSpace /DeviceRGB /BitsPerComponent 8 "
                         b"/Filter /%s /Length %d >>\nstream\n%s\nendstream"
                         % (iw, ih, filt, len(data), data))
            xobjects.append((name, img_id))
            crop = b.get("crop")
            if crop:
                # Clip to the block and scale the whole picture up so
                # only the uncropped slice shows (P14-OFFICE).
                full_w = w / (1 - crop["l"] - crop["r"])
                full_h = h / (1 - crop["t"] - crop["b"])
                stream.append(
                    b"q %.1f %.1f %.1f %.1f re W n "
                    b"%.1f 0 0 %.1f %.1f %.1f cm /%s Do Q"
                    % (x, top - h, w, h, full_w, full_h,
                       x - crop["l"] * full_w,
                       top - h - crop["b"] * full_h, name))
            else:
                stream.append(b"q %.1f 0 0 %.1f %.1f %.1f cm /%s Do Q"
                              % (w, h, x, top - h, name))
    return stream


def _deck_to_pdf(title: str, deck: dict) -> tuple[bytes, str]:
    """Landscape 960x540pt page per slide, blocks where they were put."""
    objects: list[bytes] = []

    def add(body: bytes) -> int:
        objects.append(body); return len(objects)

    font = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica "
            b"/Encoding /WinAnsiEncoding >>")
    bold_font = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold "
            b"/Encoding /WinAnsiEncoding >>")
    page_ids = []
    stats = {"replaced": 0, "skipped": 0}
    for slide_data in deck["slides"]:
        xobjects: list = []
        stream = _slide_draw(deck, slide_data, add, stats, xobjects)
        data = b"\n".join(stream)
        content_id = add(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(data), data))
        xo = b" ".join(b"/%s %d 0 R" % (n, i) for n, i in xobjects)
        page_ids.append(add(
            b"<< /Type /Page /Parent 0 0 R /MediaBox [0 0 960 540] "
            b"/Contents %d 0 R /Resources << /Font << /F1 %d 0 R /F2 %d 0 R >> "
            b"/XObject << %s >> >> >>" % (content_id, font, bold_font, xo)))
    kids = b" ".join(b"%d 0 R" % p for p in page_ids)
    pages_id = add(b"<< /Type /Pages /Kids [%s] /Count %d >>" % (kids, len(page_ids)))
    objects = [o.replace(b"/Parent 0 0 R", b"/Parent %d 0 R" % pages_id) for o in objects]
    catalog = add(b"<< /Type /Catalog /Pages %d 0 R >>" % pages_id)
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for idx, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (idx, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for off in offsets:
        out += b"%010d 00000 n \n" % off
    out += b"trailer\n<< /Size %d /Root %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1, catalog, xref)
    notes = []
    if stats["replaced"] > 0:
        notes.append("Some characters are not in the PDF standard font and were "
                     "replaced; export as PowerPoint to keep every script.")
    picture_note = _picture_note(
        {"web": stats["skipped"], "bad": stats.get("bad", 0),
         "animated_still": stats.get("animated_still", 0)})
    if picture_note:
        notes.append(picture_note)
    return bytes(out), " ".join(notes)


# ------------------------------------------------- P11-OFFICE exports
_CHART_COLOURS = ("#8A4B12", "#2E6B4F", "#33526B", "#9C3B2E", "#6B5B95",
                  "#B07D2B", "#3E7C7B", "#7A4A6B", "#556B2F", "#A0522D")


def _pdf_assemble(pages: list[tuple[tuple[int, int], bytes, list]]) -> bytes:
    """pages: [(mediabox (w,h), content stream, [(name, image body)])]."""
    objects: list[bytes] = []

    def add(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    font = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica "
            b"/Encoding /WinAnsiEncoding >>")
    bold = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold "
            b"/Encoding /WinAnsiEncoding >>")
    page_ids = []
    for (width, height), stream, images in pages:
        xobjects = []
        for name, body in images:
            xobjects.append((name, add(body)))
        content_id = add(b"<< /Length %d >>\nstream\n%s\nendstream"
                         % (len(stream), stream))
        xo = b" ".join(b"/%s %d 0 R" % (n, i) for n, i in xobjects)
        page_ids.append(add(
            b"<< /Type /Page /Parent 0 0 R /MediaBox [0 0 %d %d] "
            b"/Contents %d 0 R /Resources << /Font << /F1 %d 0 R /F2 %d 0 R >> "
            b"/XObject << %s >> >> >>"
            % (width, height, content_id, font, bold, xo)))
    kids = b" ".join(b"%d 0 R" % p for p in page_ids)
    pages_id = add(b"<< /Type /Pages /Kids [%s] /Count %d >>"
                   % (kids, len(page_ids)))
    objects = [o.replace(b"/Parent 0 0 R", b"/Parent %d 0 R" % pages_id)
               for o in objects]
    catalog = add(b"<< /Type /Catalog /Pages %d 0 R >>" % pages_id)
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for idx, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (idx, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for off in offsets:
        out += b"%010d 00000 n \n" % off
    out += (b"trailer\n<< /Size %d /Root %d 0 R >>\nstartxref\n%d\n"
            b"%%%%EOF\n" % (len(objects) + 1, catalog, xref))
    return bytes(out)


def _pdf_text(x, y, size, text, bold=False, colour="262019"):  # noqa: PLR0913 — one text run's full identity
    r, g, bl = _rgb(colour)
    enc = str(text).encode("cp1252", "replace")
    esc = enc.replace(b"\\", b"\\\\").replace(
        b"(", b"\\(").replace(b")", b"\\)")
    return (b"BT /%s %.1f Tf %.3f %.3f %.3f rg %.1f %.1f Td (%s) Tj ET"
            % (b"F2" if bold else b"F1", size, r, g, bl, x, y, esc))


def _deck_handout_pdf(title: str, deck: dict) -> tuple[bytes, str]:
    """Print handout: two slides per A4 page, notes + ruled lines."""
    stats = {"replaced": 0, "skipped": 0}
    pages = []
    # Image bodies are collected per page through a fake add().
    for start in range(0, len(deck["slides"]), 2):
        stream: list[bytes] = [b"0.973 0.953 0.910 rg 0 0 595 842 re f"]
        images: list = []
        counter = [0]

        def add(body, _images=images, _counter=counter):
            _counter[0] += 1
            _images.append((b"Im%d" % _counter[0], body))
            return _counter[0]

        for slot, slide_data in enumerate(deck["slides"][start:start + 2]):
            top = 800 - slot * 392
            scale = 511 / 960
            xobjects: list = []
            slide_stream = _slide_draw(deck, slide_data, add, stats, xobjects)
            # _slide_draw names images Im1.. per slide; rename to the
            # page-unique names add() registered, in order.
            renamed = []
            page_images = images[-(len(xobjects)):] if xobjects else []
            for raw_line in slide_stream:
                line = raw_line
                for (old_name, _), (new_name, _) in zip(xobjects, page_images, strict=False):
                    line = line.replace(b"/" + old_name + b" Do",
                                        b"/" + new_name + b" Do")
                renamed.append(line)
            stream.append(b"q %.4f 0 0 %.4f 42 %.1f cm" % (scale, scale, top - 540 * scale))
            stream.extend(renamed)
            stream.append(b"Q")
            stream.append(b"0.725 0.659 0.533 RG 42 %.1f 511 %.1f re S"
                          % (top - 540 * scale, 540 * scale))
            note_y = top - 540 * scale - 18
            stream.append(_pdf_text(42, note_y, 9,
                                    f"Slide {start + slot + 1} notes",
                                    bold=True, colour="6B5D4F"))
            notes = slide_data.get("notes", "").strip()
            lines = []
            for raw in notes.splitlines():
                lines.extend(_wrap(raw, 95))
            if len(lines) > 3:
                stats["notes_cut"] = stats.get("notes_cut", 0) + 1
                lines = lines[:3]
                lines[2] = lines[2][:92] + " ..."
            for i in range(3):
                ly = note_y - 16 - i * 16
                if i < len(lines):
                    stream.append(_pdf_text(42, ly, 10, lines[i]))
                stream.append(b"0.827 0.776 0.671 RG 42 %.1f m 553 %.1f l S"
                              % (ly - 4, ly - 4))
        stream.append(_pdf_text(42, 28, 9, title, colour="6B5D4F"))
        stream.append(_pdf_text(500, 28, 9,
                                f"Page {len(pages) + 1}", colour="6B5D4F"))
        pages.append(((595, 842), b"\n".join(stream), images))
    notes = []
    if stats["replaced"]:
        notes.append("Some characters are not in the PDF standard font and "
                     "were replaced; export as PowerPoint to keep every script.")
    picture_note = _picture_note(
        {"web": stats["skipped"], "bad": stats.get("bad", 0),
         "animated_still": stats.get("animated_still", 0)})
    if picture_note:
        notes.append(picture_note)
    if stats.get("notes_cut"):
        notes.append("Long speaker notes are shortened to three lines "
                     "in the handout; export as PowerPoint for the "
                     "full notes.")
    return _pdf_assemble(pages), " ".join(notes)


def _chart_svg(data: dict, width: int = 560, height: int = 300) -> str:  # noqa: PLR0912,PLR0915 — one branch per chart kind
    """Paper-toned SVG chart for the HTML export (mirrors the grid)."""
    import math as _math  # noqa: PLC0415 — keep export imports lazy

    from .spreadsheet import format_value  # noqa: PLC0415
    kind, title = data["kind"], data["title"]
    labels, values = list(data["labels"]), list(data["values"])
    if kind == "pie":
        kept = [(v, lab) for v, lab in zip(values, labels, strict=False) if v > 0]
        values = [v for v, _ in kept]
        labels = [lab for _, lab in kept]
    from .spreadsheet import xml_safe  # noqa: PLC0415 — lazy, same reason
    esc = lambda t: html_lib.escape(xml_safe(t))  # noqa: E731
    head = (f'<svg viewBox="0 0 {width} {height}" role="img" '
            f'aria-label="{esc(title)} chart" '
            'xmlns="http://www.w3.org/2000/svg" style="max-width:100%;'
            'height:auto;background:#FBF7EE;border:1px solid #E3D9C6;'
            'border-radius:10px">')
    title_svg = (f'<text x="{width / 2}" y="24" text-anchor="middle" '
                 f'font-size="15" font-weight="600" fill="#262019">'
                 f'{esc(title)}</text>')
    if not values:
        return (head + title_svg + f'<text x="{width / 2}" y="{height / 2}" '
                'text-anchor="middle" font-size="13" fill="#6B5D4F">'
                'Add numbers in the chart range and it will draw itself.'
                '</text></svg>')
    if kind == "pie":
        total = sum(values)
        cx, cy, r = width * 0.36, height / 2 + 12, min(width, height) * 0.34
        angle, slices, legend = -_math.pi / 2, "", ""
        for i, v in enumerate(values):
            sweep = v / total * _math.pi * 2
            x1, y1 = cx + r * _math.cos(angle), cy + r * _math.sin(angle)
            angle += sweep
            x2, y2 = cx + r * _math.cos(angle), cy + r * _math.sin(angle)
            colour = _CHART_COLOURS[i % len(_CHART_COLOURS)]
            slices += (f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{colour}"/>'
                       if len(values) == 1 else
                       f'<path d="M{cx},{cy} L{x1:.1f},{y1:.1f} A{r},{r} 0 '
                       f'{1 if sweep > _math.pi else 0} 1 {x2:.1f},{y2:.1f} Z" '
                       f'fill="{colour}" stroke="#FBF7EE" stroke-width="2"/>')
            ly = 52 + i * 20
            if ly < height - 8:
                legend += (f'<rect x="{width * 0.66}" y="{ly - 10}" width="11" '
                           f'height="11" fill="{colour}"/><text '
                           f'x="{width * 0.66 + 17}" y="{ly}" font-size="12" '
                           f'fill="#262019">{esc(str(labels[i])[:14])} — '
                           f'{esc(format_value(v, "number"))} '
                           f'({v / total * 100:.1f}%)</text>')
        return head + title_svg + slices + legend + "</svg>"
    # Bar/line, one or more series (P12): grouped bars / one line per
    # series, colour per series, legend when there is more than one.
    # Gaps (None) draw nothing — never a fake zero.
    series = data.get("series") or [{"name": title, "values": values}]
    flat = [v for item in series for v in item["values"] if v is not None]
    if not flat:
        return (head + title_svg + f'<text x="{width / 2}" y="{height / 2}" '
                'text-anchor="middle" font-size="13" fill="#6B5D4F">'
                'Add numbers in the chart range and it will draw itself.'
                '</text></svg>')
    multi = len(series) > 1
    left, right = 56, width - 16
    top = 66 if multi else 42
    bottom = height - 42
    hi, lo = max(*flat, 0), min(*flat, 0)
    span = (hi - lo) or 1
    y = lambda v: bottom - (v - lo) / span * (bottom - top)  # noqa: E731
    body = (f'<line x1="{left}" y1="{y(0)}" x2="{right}" y2="{y(0)}" '
            f'stroke="#B9A888"/><text x="{left - 6}" y="{y(hi) + 4}" '
            f'text-anchor="end" font-size="11" fill="#6B5D4F">'
            f'{esc(format_value(hi, "number"))}</text>')
    if multi:
        lx = left
        for si, item in enumerate(series):
            colour = _CHART_COLOURS[si % len(_CHART_COLOURS)]
            name = str(item["name"])[:18]
            body += (f'<rect x="{lx}" y="38" width="11" height="11" '
                     f'fill="{colour}"/><text x="{lx + 15}" y="48" '
                     f'font-size="12" fill="#262019">{esc(name)}</text>')
            lx += 24 + len(name) * 7
            if lx > width - 90:
                break
    step = (right - left) / max(1, len(labels))
    if kind == "bar":
        group = step * 0.72
        bw = min(56, group / len(series))
        for si, item in enumerate(series):
            colour = _CHART_COLOURS[si % len(_CHART_COLOURS)]
            for i, v in enumerate(item["values"]):
                if v is None:
                    continue
                x = left + step * i + (step - group) / 2 + si * bw
                fill = colour if multi else _CHART_COLOURS[i % len(_CHART_COLOURS)]
                body += (f'<rect x="{x:.1f}" y="{min(y(v), y(0)):.1f}" '
                         f'width="{max(1.0, bw - 1):.1f}" '
                         f'height="{abs(y(0) - y(v)):.1f}" '
                         f'fill="{fill}" rx="3"/>')
    else:
        for si, item in enumerate(series):
            colour = _CHART_COLOURS[si % len(_CHART_COLOURS)]
            segment: list[str] = []
            segments = []
            for i, v in enumerate(item["values"]):
                if v is None:
                    if segment:
                        segments.append(segment)
                        segment = []
                    continue
                segment.append(f"{left + step * (i + 0.5):.1f},{y(v):.1f}")
            if segment:
                segments.append(segment)
            for points in segments:
                body += (f'<polyline points="{" ".join(points)}" fill="none" '
                         f'stroke="{colour}" stroke-width="2.5"/>')
    every = max(1, -(-len(labels) // 12))
    for i, label in enumerate(labels):
        if i % every == 0:
            body += (f'<text x="{left + step * (i + 0.5):.1f}" y="{bottom + 18}" '
                     f'text-anchor="middle" font-size="11" fill="#6B5D4F">'
                     f'{esc(str(label)[:14])}</text>')
    return head + title_svg + body + "</svg>"


def _sheet_chart_pdf_lines(data: dict, x0: float, top: float,  # noqa: PLR0913,PLR0912,PLR0915 — chart box geometry, one branch per kind
                           width: float, height: float) -> list[bytes]:
    """Vector bar/line/pie chart for the sheet PDF."""
    import math as _math  # noqa: PLC0415 — keep export imports lazy

    from .spreadsheet import format_value  # noqa: PLC0415
    kind = data["kind"]
    labels, values = list(data["labels"]), list(data["values"])
    if kind == "pie":
        kept = [(v, lab) for v, lab in zip(values, labels, strict=False) if v > 0]
        values = [v for v, _ in kept]
        labels = [lab for _, lab in kept]
    lines = [_pdf_text(x0 + width / 2 - len(data["title"]) * 4, top, 13,
                       data["title"], bold=True)]
    if not values:
        lines.append(_pdf_text(x0, top - 30, 10,
                               "Add numbers in the chart range and it "
                               "will draw itself.", colour="6B5D4F"))
        return lines
    if kind == "pie":
        total = sum(values)
        cx, cy, r = x0 + width * 0.32, top - height / 2 - 10, height * 0.38
        angle = _math.pi / 2
        for i, v in enumerate(values):
            sweep = v / total * _math.pi * 2
            colour = _CHART_COLOURS[i % len(_CHART_COLOURS)]
            cr, cg, cb = _rgb(colour)
            if len(values) == 1:
                k = 0.5523
                lines.append(
                    b"%.3f %.3f %.3f rg %.1f %.1f m %.1f %.1f %.1f %.1f %.1f %.1f c "
                    b"%.1f %.1f %.1f %.1f %.1f %.1f c %.1f %.1f %.1f %.1f %.1f %.1f c "
                    b"%.1f %.1f %.1f %.1f %.1f %.1f c f" % (
                        cr, cg, cb, cx + r, cy, cx + r, cy + k * r,
                        cx + k * r, cy + r, cx, cy + r,
                        cx - k * r, cy + r, cx - r, cy + k * r, cx - r, cy,
                        cx - r, cy - k * r, cx - k * r, cy - r, cx, cy - r,
                        cx + k * r, cy - r, cx + r, cy - k * r, cx + r, cy))
            else:
                # Approximate the arc with small straight segments.
                steps = max(2, int(sweep / 0.2))
                path = [b"%.3f %.3f %.3f rg %.1f %.1f m" % (cr, cg, cb, cx, cy)]
                for j in range(steps + 1):
                    a = angle - sweep * j / steps
                    path.append(b"%.1f %.1f l" % (cx + r * _math.cos(a),
                                                  cy + r * _math.sin(a)))
                path.append(b"h f")
                lines.append(b" ".join(path))
            angle -= sweep
            ly = top - 36 - i * 16
            if ly > top - height:
                lines.append(b"%.3f %.3f %.3f rg %.1f %.1f 9 9 re f"
                             % (cr, cg, cb, x0 + width * 0.6, ly - 2))
                lines.append(_pdf_text(
                    x0 + width * 0.6 + 14, ly, 10,
                    f"{str(labels[i])[:24]} - {format_value(v, 'number')} "
                    f"({v / total * 100:.1f}%)"))
        return lines
    # Bar/line, one or more series (P12) — mirrors _chart_svg.
    series = data.get("series") or [{"name": data["title"],
                                     "values": values}]
    flat = [v for item in series for v in item["values"] if v is not None]
    if not flat:
        lines.append(_pdf_text(x0, top - 30, 10,
                               "Add numbers in the chart range and it "
                               "will draw itself.", colour="6B5D4F"))
        return lines
    multi = len(series) > 1
    left, right = x0 + 52, x0 + width - 8
    plot_top = top - (44 if multi else 26)
    bottom = top - height + 26
    hi, lo = max(*flat, 0), min(*flat, 0)
    span = (hi - lo) or 1
    y = lambda v: bottom + (v - lo) / span * (plot_top - bottom)  # noqa: E731
    if multi:
        lx = left
        for si, item in enumerate(series):
            cr, cg, cb = _rgb(_CHART_COLOURS[si % len(_CHART_COLOURS)])
            name = str(item["name"])[:18]
            lines.append(b"%.3f %.3f %.3f rg %.1f %.1f 9 9 re f"
                         % (cr, cg, cb, lx, top - 32))
            lines.append(_pdf_text(lx + 13, top - 30, 10, name))
            lx += 22 + len(name) * 6
            if lx > x0 + width - 90:
                break
    lines.append(b"0.725 0.659 0.533 RG %.1f %.1f m %.1f %.1f l S"
                 % (left, y(0), right, y(0)))
    lines.append(_pdf_text(x0, y(hi) - 3, 9, format_value(hi, "number"),
                           colour="6B5D4F"))
    step = (right - left) / max(1, len(labels))
    if kind == "bar":
        group = step * 0.72
        bw = min(48, group / len(series))
        for si, item in enumerate(series):
            for i, v in enumerate(item["values"]):
                if v is None:
                    continue
                colour = (_CHART_COLOURS[si % len(_CHART_COLOURS)] if multi
                          else _CHART_COLOURS[i % len(_CHART_COLOURS)])
                cr, cg, cb = _rgb(colour)
                x = left + step * i + (step - group) / 2 + si * bw
                lines.append(b"%.3f %.3f %.3f rg %.1f %.1f %.1f %.1f re f"
                             % (cr, cg, cb, x, min(y(v), y(0)),
                                max(1.0, bw - 1), abs(y(0) - y(v))))
    else:
        for si, item in enumerate(series):
            cr, cg, cb = _rgb(_CHART_COLOURS[si % len(_CHART_COLOURS)])
            segment: list[tuple[float, float]] = []
            segments = []
            for i, v in enumerate(item["values"]):
                if v is None:
                    if segment:
                        segments.append(segment)
                        segment = []
                    continue
                segment.append((left + step * (i + 0.5), y(v)))
            if segment:
                segments.append(segment)
            for points in segments:
                path = [b"%.3f %.3f %.3f RG 2 w %.1f %.1f m"
                        % (cr, cg, cb, points[0][0], points[0][1])]
                path += [b"%.1f %.1f l" % point for point in points[1:]]
                path.append(b"S")
                lines.append(b" ".join(path))
    every = max(1, -(-len(labels) // 12))
    for i, label in enumerate(labels):
        if i % every == 0:
            lines.append(_pdf_text(left + step * (i + 0.5) - 14,
                                   bottom - 14, 8, str(label)[:14],
                                   colour="6B5D4F"))
    return lines


def _sheet_pdf(title: str, wb: dict) -> tuple[bytes, str]:  # noqa: PLR0915,PLR0912 — table, charts, print areas/filter and footers in one pass
    """Print-ready sheet PDF: title, repeating heading row, page
    numbers, charts drawn after the table. Landscape when wide.
    Saved print areas limit the table — each area is its own table
    starting on a fresh page (P13) — and a saved filter hides its
    rows (P12, like Excel print); both are stated in the note and
    neither touches the data in the sheet."""
    from .spreadsheet import (  # noqa: PLC0415 — lazy, same reason
        MAX_EXPORT_GRID_CELLS,
        _range_bounds,
        chart_data,
        col_to_letters,
        conditional_styles,
        evaluate_workbook,
        format_value,
        make_ref,
        merge_map,
        parse_ref,
        row_hidden_by_filter,
    )
    sheet = wb["sheets"][wb.get("active", 0)]
    values = evaluate_workbook(wb)[wb.get("active", 0)]
    # Spilled values past the last filled cell print too
    # (P32-OFFICE).
    refs = list(values)
    max_row = max((parse_ref(r)[0] for r in refs), default=1)
    max_col = max((parse_ref(r)[1] for r in refs), default=1)
    areas = []
    for area in sheet.get("print_areas") or []:
        a, _, b = area.partition(":")
        areas.append((*parse_ref(a), *parse_ref(b or a)))
    if not areas:
        areas = [(1, 1, max_row, max_col)]
    if sum((r2 - r1 + 1) * (c2 - c1 + 1)
           for r1, c1, r2, c2 in areas) > MAX_EXPORT_GRID_CELLS:
        raise DocumentExportError(
            "This sheet's filled cells span too wide an area to "
            "export as PDF in one file; export as Excel instead.")
    landscape = max(c2 - c1 + 1 for _r1, c1, _r2, c2 in areas) > 6
    page_w, page_h = (842, 595) if landscape else (595, 842)
    margin = 42
    usable = page_w - 2 * margin

    def cell_text(row, col):
        ref = make_ref(row, col)
        stored = sheet["cells"].get(ref, {})
        text = format_value(values.get(ref),
                            stored.get("fmt", "general"))
        # RAH-D: this PDF writer has no link annotations, so a
        # cell link prints beside its label instead of vanishing
        # silently (the plain-format rule everywhere else).
        link = _safe_href(str(stored.get("link") or ""))
        if link and link != text:
            return f"{text} ({link})" if text else link
        return text

    def fit(text, width):
        chars = max(3, int((width - 8) / 5.2))
        return text if len(text) <= chars else text[:chars - 1] + "..."

    pages_streams: list[list[bytes]] = []
    stream: list[bytes] = []
    y = page_h - margin
    replaced = 0
    hidden = 0

    cond_styles = conditional_styles(sheet, values, wb)
    hidden_rows = set(sheet.get("hidden_rows") or [])
    hidden_cols = set(sheet.get("hidden_cols") or [])
    for area_idx, (r_start, c_start, r_end, c_end) in enumerate(areas):
        # Print follows the grid (P24-OFFICE): hidden rows/columns
        # stay out, merged cells span their visible width, and
        # highlight rules colour their cells.
        cols = [c for c in range(c_start, c_end + 1)
                if c not in hidden_cols] or [c_start]
        weights = []
        for col in cols:
            px = sheet["col_widths"].get(col_to_letters(col), 120)
            weights.append(max(60, min(300, px)))
        widths = [usable * w / sum(weights) for w in weights]
        width_of = dict(zip(cols, widths, strict=True))
        rows = [r for r in range(r_start, r_end + 1)
                if r not in hidden_rows]
        heading_row = rows[0] if rows else r_start
        # P25-PERF: merge lookup + span geometry once per print area,
        # not a 200-merge scan (plus row/column scans) per drawn cell.
        merges = merge_map(sheet, r_start, c_start, r_end, c_end)
        merge_span: dict[str, tuple[int, int, float]] = {}
        for area in set(merges.values()):
            mr1, mc1, mr2, mc2 = _range_bounds(area)
            span_cols = [c for c in cols if mc1 <= c <= mc2]
            span_rows = [r for r in rows if mr1 <= r <= mr2]
            merge_span[area] = (
                span_rows[0] if span_rows else mr1,
                span_cols[0] if span_cols else mc1,
                sum(width_of[c] for c in span_cols))

        def draw_row(row, baseline, bold=False, cols=cols,  # noqa: PLR0913,PLR0915,PLR0917 — bound loop state, called in one place
                     width_of=width_of, rows=rows, merges=merges,
                     merge_span=merge_span):
            nonlocal replaced
            x = margin
            for col in cols:
                area = merges.get((row, col))
                cell_row, cell_col = row, col
                span_width = width_of[col]
                if area:
                    first_row, first_col, span_width = merge_span[area]
                    if row != first_row or col != first_col:
                        x += width_of[col]
                        continue
                    cell_row, cell_col = _range_bounds(area)[:2]
                ref = make_ref(cell_row, cell_col)
                cond = cond_styles.get(ref, {})
                if cond.get("fill"):
                    r, g, bl = _rgb(cond["fill"][1:])
                    stream.append(
                        b"%.3f %.3f %.3f rg %.1f %.1f %.1f 18 re f"
                        % (r, g, bl, x, baseline - 5, span_width))
                # P25-OFFICE: data bars and icons print too, and a
                # rule that hides its values hides them here.
                hide_value = False
                bar = cond.get("bar")
                if bar:
                    r, g, bl = _rgb(bar["colour"][1:])
                    fraction = bar["fraction"]
                    # Lengths are percent of the cell; a middle
                    # axis gives each side half (P29-OFFICE).
                    min_len = bar.get("min_length", 0) / 100
                    max_len = bar.get("max_length", 92) / 100
                    width = min_len + abs(fraction) * (
                        max_len - min_len)
                    if bar.get("axis") == "middle":
                        bar_w = span_width * width / 2
                        bar_x = x + span_width / 2 if \
                            fraction >= 0 else \
                            x + span_width / 2 - bar_w
                    else:
                        bar_w = span_width * width
                        bar_x = x + 2
                    if bar.get("gradient") and bar_w > 0:
                        # A fading bar prints as strips lightening
                        # towards its end.
                        strips = 8
                        for strip in range(strips):
                            at = strip / strips
                            fade = at if fraction >= 0 else 1 - at
                            mix = 0.6 * fade
                            stream.append(
                                b"%.3f %.3f %.3f rg %.1f %.1f "
                                b"%.1f 11 re f"
                                % (r + (1 - r) * mix,
                                   g + (1 - g) * mix,
                                   bl + (1 - bl) * mix,
                                   bar_x + bar_w * at,
                                   baseline - 3,
                                   bar_w / strips + 0.5))
                    else:
                        stream.append(
                            b"%.3f %.3f %.3f rg %.1f %.1f %.1f "
                            b"11 re f"
                            % (r, g, bl, bar_x, baseline - 3,
                               max(0.0, bar_w)))
                    if bar.get("axis") == "middle":
                        ar, ag, ab = _rgb(
                            (bar.get("axis_colour")
                             or "#000000")[1:])
                        stream.append(
                            b"%.3f %.3f %.3f rg %.1f %.1f 1 11 "
                            b"re f"
                            % (ar, ag, ab,
                               x + span_width / 2 - 0.5,
                               baseline - 3))
                    hide_value = bar.get("show_value") is False
                icon = cond.get("icon")
                icon_w = 0
                if icon:
                    # A calm dot, red through amber to green by
                    # position in the set (the grid draws shapes).
                    stops = [(0.85, 0.25, 0.20), (0.93, 0.65, 0.15),
                             (0.25, 0.62, 0.30)]
                    at = icon["index"] / max(1, icon["count"] - 1)
                    seg = min(1, int(at * 2))
                    mix = at * 2 - seg
                    r, g, bl = tuple(
                        stops[seg][i] + (stops[seg + 1][i]
                                         - stops[seg][i]) * mix
                        for i in range(3))
                    cx, cy, rad = x + 9, baseline + 3, 5
                    stream.append(
                        b"%.3f %.3f %.3f rg %.1f %.1f m "
                        b"%.1f %.1f %.1f %.1f %.1f %.1f c "
                        b"%.1f %.1f %.1f %.1f %.1f %.1f c "
                        b"%.1f %.1f %.1f %.1f %.1f %.1f c "
                        b"%.1f %.1f %.1f %.1f %.1f %.1f c f"
                        % (r, g, bl,
                           cx + rad, cy, cx + rad, cy + rad * 0.55,
                           cx + rad * 0.55, cy + rad, cx, cy + rad,
                           cx - rad * 0.55, cy + rad, cx - rad,
                           cy + rad * 0.55, cx - rad, cy,
                           cx - rad, cy - rad * 0.55,
                           cx - rad * 0.55, cy - rad, cx, cy - rad,
                           cx + rad * 0.55, cy - rad, cx + rad,
                           cy - rad * 0.55, cx + rad, cy))
                    icon_w = 14
                    hide_value = icon.get("show_value") is False
                text = "" if hide_value else fit(
                    cell_text(cell_row, cell_col),
                    span_width - icon_w)
                replaced += len(text.encode("cp1252", "replace")) \
                    - len(text.encode("cp1252", "ignore"))
                stream.append(_pdf_text(
                    x + 4 + icon_w, baseline, 10, text,
                    bold=bold or bool(cond.get("bold")),
                    colour=cond["font"][1:] if cond.get("font")
                    else "262019"))
                x += width_of[col]

        def new_page(first=False, heading_row=heading_row):
            nonlocal stream, y
            if stream:
                pages_streams.append(stream)
            stream = [b"0.973 0.953 0.910 rg 0 0 %d %d re f"
                      % (page_w, page_h)]
            y = page_h - margin
            if first:
                stream.append(_pdf_text(margin, y, 16, title, bold=True))
                y -= 26
            # Heading row repeats on every page of this area.
            stream.append(b"0.918 0.878 0.800 rg %d %.1f %.1f 20 re f"
                          % (margin, y - 15, usable))
            draw_row(heading_row, y - 10, bold=True)
            y -= 20

        new_page(first=area_idx == 0)
        for row in rows:
            if row == heading_row:
                continue
            if row_hidden_by_filter(sheet, values, row):
                hidden += 1
                continue
            if y < margin + 24:
                new_page()
            draw_row(row, y - 12)
            stream.append(b"0.890 0.847 0.753 RG %d %.1f m %d %.1f l S"
                          % (margin, y - 17, page_w - margin, y - 17))
            y -= 18
    for chart in sheet.get("charts", []):
        if y < margin + 300:
            # A chart page carries no table heading.
            if stream:
                pages_streams.append(stream)
            stream = [b"0.973 0.953 0.910 rg 0 0 %d %d re f"
                      % (page_w, page_h)]
            y = page_h - margin
        stream.extend(_sheet_chart_pdf_lines(
            chart_data(wb, wb.get("active", 0), chart),
            margin, y - 10, usable, 260))
        y -= 290
    pages_streams.append(stream)
    total = len(pages_streams)
    pages = []
    for i, page_lines in enumerate(pages_streams, 1):
        page_lines.append(_pdf_text(margin, 26, 9, title,
                                    colour="6B5D4F"))
        page_lines.append(_pdf_text(page_w - margin - 70, 26, 9,
                                    f"Page {i} of {total}",
                                    colour="6B5D4F"))
        pages.append(((page_w, page_h), b"\n".join(page_lines), []))
    notes = []
    if sheet.get("print_areas"):
        notes.append("Printed only the print area(s) "
                     + ", ".join(sheet["print_areas"])
                     + "; clear them in the sheet to print everything.")
    if sheet.get("filter"):
        notes.append(f"The saved filter hid {hidden} row(s) in this "
                     "print; the data stays in the sheet — Show all "
                     "rows clears the filter.")
    if sheet.get("hidden_rows") or sheet.get("hidden_cols"):
        notes.append(
            f"{len(sheet.get('hidden_rows') or [])} hidden row(s) "
            f"and {len(sheet.get('hidden_cols') or [])} hidden "
            "column(s) are not in this print; the data stays in "
            "the sheet — Show hidden rows/columns brings them "
            "back.")
    if replaced:
        notes.append("Some characters are not in the PDF standard font "
                     "and were replaced; export as Excel or HTML to "
                     "keep every script.")
    return _pdf_assemble(pages), " ".join(notes)



# ------------------------------------------------- P21-OFFICE ODF export
# OpenDocument text (.odt) and presentation (.odp) writers, stdlib
# zip/XML via backend.odf; sheets go through spreadsheet.export_ods.
# Decision (recorded in docs/planning/phase21/P21-OFFICE.md): export
# all three, mirroring what Word/Excel/PowerPoint export already
# carries — headings, lists, tables, footnotes, inline formatting and
# links in ODT; positioned blocks, pictures and speaker notes in ODP.
# Anything not carried is named in the export note, never dropped
# silently.
_ODT_STYLES = """<?xml version="1.0" encoding="UTF-8"?>
<office:document-styles {ns} office:version="1.2">
<office:styles>
<style:default-style style:family="paragraph">
<style:paragraph-properties fo:margin-bottom="0.25cm" fo:line-height="140%"/>
<style:text-properties style:font-name="Liberation Serif" fo:font-size="12pt" fo:color="#262019"/>
</style:default-style>
<style:style style:name="Heading" style:family="paragraph" style:class="text">
<style:paragraph-properties fo:keep-with-next="always" fo:margin-top="0.6cm" fo:margin-bottom="0.25cm"/>
<style:text-properties style:font-name="Liberation Serif" fo:font-weight="bold" fo:color="#262019"/>
</style:style>
<style:style style:name="Heading_20_1" style:display-name="Heading 1" style:family="paragraph" style:parent-style-name="Heading" style:class="text" style:default-outline-level="1">
<style:text-properties fo:font-size="20pt"/>
</style:style>
<style:style style:name="Heading_20_2" style:display-name="Heading 2" style:family="paragraph" style:parent-style-name="Heading" style:class="text" style:default-outline-level="2">
<style:text-properties fo:font-size="16pt"/>
</style:style>
<style:style style:name="Heading_20_3" style:display-name="Heading 3" style:family="paragraph" style:parent-style-name="Heading" style:class="text" style:default-outline-level="3">
<style:text-properties fo:font-size="13pt"/>
</style:style>
<style:style style:name="Heading_20_4" style:display-name="Heading 4" style:family="paragraph" style:parent-style-name="Heading" style:class="text" style:default-outline-level="4">
<style:text-properties fo:font-size="12pt"/>
</style:style>
<style:style style:name="Heading_20_5" style:display-name="Heading 5" style:family="paragraph" style:parent-style-name="Heading" style:class="text" style:default-outline-level="5">
<style:text-properties fo:font-size="11pt"/>
</style:style>
<style:style style:name="Heading_20_6" style:display-name="Heading 6" style:family="paragraph" style:parent-style-name="Heading" style:class="text" style:default-outline-level="6">
<style:text-properties fo:font-size="11pt" fo:font-style="italic"/>
</style:style>
<style:style style:name="Text_20_Body" style:display-name="Text Body" style:family="paragraph" style:class="text">
<style:paragraph-properties fo:margin-bottom="0.25cm"/>
</style:style>
<style:style style:name="Quotations" style:family="paragraph" style:class="text">
<style:paragraph-properties fo:margin-left="0.6cm" fo:margin-bottom="0.1cm"/>
<style:text-properties style:font-name="Liberation Mono" fo:font-size="10.5pt"/>
</style:style>
<style:style style:name="Internet_20_Link" style:display-name="Internet Link" style:family="text">
<style:text-properties fo:color="#8A4B12" style:text-underline-style="solid" style:text-underline-width="auto" style:text-underline-color="font-color"/>
</style:style>
<text:list-style style:name="List_20_Bullet">
<text:list-level-style-bullet text:level="1" text:bullet-char="•">
<style:list-level-properties text:min-label-width="0.6cm"/>
</text:list-level-style-bullet>
<text:list-level-style-bullet text:level="2" text:bullet-char="◦">
<style:list-level-properties text:min-label-width="0.6cm" fo:margin-left="0.6cm"/>
</text:list-level-style-bullet>
<text:list-level-style-bullet text:level="3" text:bullet-char="▪">
<style:list-level-properties text:min-label-width="0.6cm" fo:margin-left="1.2cm"/>
</text:list-level-style-bullet>
</text:list-style>
<text:list-style style:name="List_20_Number">
<text:list-level-style-number text:level="1" style:num-format="1" style:num-suffix=".">
<style:list-level-properties text:min-label-width="0.6cm"/>
</text:list-level-style-number>
<text:list-level-style-number text:level="2" style:num-format="1" style:num-suffix=".">
<style:list-level-properties text:min-label-width="0.6cm" fo:margin-left="0.6cm"/>
</text:list-level-style-number>
<text:list-level-style-number text:level="3" style:num-format="1" style:num-suffix=".">
<style:list-level-properties text:min-label-width="0.6cm" fo:margin-left="1.2cm"/>
</text:list-level-style-number>
</text:list-style>
</office:styles>
<office:automatic-styles>
<style:page-layout style:name="PM1">
<style:page-layout-properties fo:page-width="21cm" fo:page-height="29.7cm" fo:margin="2cm"/>
</style:page-layout>
</office:automatic-styles>
<office:master-styles>
<style:master-page style:name="Default" style:page-layout-name="PM1"/>
</office:master-styles>
</office:document-styles>"""


def _odf_inline(text: str, notes: list[str],
                pictures: dict | None = None,
                sink: dict | None = None) -> str:
    """Inline Markdown -> ODF runs (spans, links, footnote notes)."""
    from .odf import esc, esc_attr  # noqa: PLC0415 — lazy, same reason

    out = []
    for run in _inline_runs(text):
        if run["image"] and run["image"].startswith("data:image/") \
                and pictures is not None:
            # Round U-B: embed the picture, like the deck ODP
            # writer; a web picture below stays a linked
            # description and is never fetched. Round V-A: the
            # picture is validated first — damaged bytes are
            # named and counted, not embedded as garbage.
            prepared = _prepare_picture(
                run["image"], run["text"], "odt",
                sink if sink is not None else _new_picture_sink())
            if prepared is not None:
                name = (f"Pictures/pic{len(pictures) + 1}."
                        f"{prepared['ext']}")
                pictures[name] = (prepared["raw"], prepared["mime"])
                natural = prepared["natural_cm"] or (10.0, 7.5)
                width = min(natural[0], 15.0)
                height = natural[1] * width / natural[0] \
                    if natural[0] else natural[1]
                alt = esc_attr(run["text"])
                out.append(
                    '<draw:frame draw:style-name="fr1" '
                    'text:anchor-type="as-char" '
                    f'svg:width="{width:.2f}cm" '
                    f'svg:height="{height:.2f}cm">'
                    f'<draw:image xlink:href="{esc_attr(name)}" '
                    'xlink:type="simple" xlink:show="embed" '
                    'xlink:actuate="onLoad">'
                    f'<svg:title>{alt}</svg:title>'
                    f'<svg:desc>{alt}</svg:desc>'
                    '</draw:image></draw:frame>')
                continue
        if run["image"]:
            if sink is not None and not run["image"].startswith(
                    "data:image/"):
                sink["web"] += 1
            run = {**run, "href": run["image"]}
        if run["footnote"]:
            number = run["footnote"]
            if notes and 1 <= number <= len(notes):
                out.append(
                    f'<text:note text:id="ft{number}" '
                    'text:note-class="footnote">'
                    f"<text:note-citation>{number}</text:note-citation>"
                    "<text:note-body><text:p>"
                    f"{esc(notes[number - 1])}"
                    "</text:p></text:note-body></text:note>")
            else:
                out.append(f"[{number}]")
            continue
        piece = esc(run["text"])
        # ODF collapses runs of spaces; text:s keeps them honest.
        piece = re.sub(r" {2,}",
                       lambda m: f'<text:s text:c="{len(m.group(0))}"/>',
                       piece)
        style = ("T-codestrike" if run["code"] and run["strike"] else
                 "T-code" if run["code"] else
                 "T-bolditalicstrike" if run["bold"] and run["italic"]
                 and run["strike"] else
                 "T-boldstrike" if run["bold"] and run["strike"] else
                 "T-italicstrike" if run["italic"] and run["strike"] else
                 "T-strike" if run["strike"] else
                 "T-bolditalic" if run["bold"] and run["italic"] else
                 "T-bold" if run["bold"] else
                 "T-italic" if run["italic"] else None)
        if style:
            piece = f'<text:span text:style-name="{style}">{piece}</text:span>'
        if run["href"]:
            piece = (f'<text:a xlink:type="simple" '
                     f'xlink:href="{esc_attr(run["href"])}" '
                     f'text:style-name="Internet_20_Link">{piece}</text:a>')
        out.append(piece)
    return "".join(out)


def _odt_table_xml(rows: list, notes: list[str], index: int,
                   pictures: dict | None = None,
                  sink: dict | None = None) -> str:
    cols = max(len(r) for r in rows)
    columns = (f'<table:table-column '
               f'table:number-columns-repeated="{cols}"/>')
    body = []
    for row_idx, row in enumerate(rows):
        cells = []
        for value in row:
            cell_style = "TC-head" if row_idx == 0 else "TC"
            cells.append(
                f'<table:table-cell table:style-name="{cell_style}">'
                f"<text:p>{_odf_inline(str(value), notes, pictures, sink)}</text:p>"
                "</table:table-cell>")
        cells += ['<table:table-cell table:style-name="TC"><text:p/>'
                  "</table:table-cell>"] * (cols - len(row))
        body.append("<table:table-row>" + "".join(cells)
                    + "</table:table-row>")
    return (f'<table:table table:name="Table{index}" '
            'table:style-name="T-table">'
            + columns + "".join(body) + "</table:table>")


def _odt_list_xml(items: list, notes: list[str],
                  pictures: dict | None = None,
                  sink: dict | None = None) -> str:
    """Nested text:list for (kind, level, text, number) items —
    a child point stays a child in LibreOffice (Round S-B)."""
    def render(pos: int, level: int) -> tuple[str, int]:
        kind = items[pos][0]
        style = "List_20_Bullet" if kind == "bullet" \
            else "List_20_Number"
        out = [f'<text:list text:style-name="{style}">']
        while pos < len(items) and items[pos][1] == level \
                and items[pos][0] == kind:
            _kind, _level, text, number = items[pos]
            start = (f' text:start-value="{number}"'
                     if number is not None else "")
            pos += 1
            nested = ""
            while pos < len(items) and items[pos][1] > level:
                piece, pos = render(pos, items[pos][1])
                nested += piece
            out.append(f"<text:list-item{start}><text:p>"
                       + _odf_inline(text, notes, pictures, sink)
                       + "</text:p>" + nested + "</text:list-item>")
        out.append("</text:list>")
        return "".join(out), pos

    out, pos = [], 0
    while pos < len(items):
        piece, pos = render(pos, items[pos][1])
        out.append(piece)
    return "".join(out)


def _odt_blocks_xml(blocks: list, notes: list[str],
                    pictures: dict | None = None,
                  sink: dict | None = None) -> str:
    from .odf import esc  # noqa: PLC0415 — lazy, same reason

    out: list[str] = []
    table_index = 0
    i = 0
    while i < len(blocks):
        kind, payload = blocks[i]
        if kind in ("bullet", "number"):
            items = []
            while i < len(blocks) and blocks[i][0] in ("bullet",
                                                       "number"):
                item_kind, item_payload = blocks[i]
                if item_kind == "number":
                    number, text, level = _number_parts(item_payload)
                else:
                    level, text = _bullet_parts(item_payload)
                    number = None
                items.append((item_kind, level, text, number))
                i += 1
            out.append(_odt_list_xml(items, notes, pictures, sink))
            continue
        if kind == "table":
            table_index += 1
            out.append(_odt_table_xml(payload, notes, table_index,
                               pictures, sink))
        elif kind.startswith("h"):
            level = int(kind[1])
            out.append(
                f'<text:h text:style-name="Heading_20_{level}" '
                f'text:outline-level="{level}">'
                + _odf_inline(str(payload), notes, pictures, sink) + "</text:h>")
        elif kind == "code":
            for line in str(payload).split("\n"):
                leading = len(line) - len(line.lstrip(" "))
                spaces = (f'<text:s text:c="{leading}"/>'
                          if leading else "")
                out.append('<text:p text:style-name="Quotations">'
                           + spaces + esc(line.strip()) + "</text:p>")
        elif kind == "rule":
            out.append('<text:p text:style-name="P-rule"/>')
        elif kind == "quote":
            level, text = _quote_parts(payload)
            style = "P-quote" if level == 0 else f"P-quote{level + 1}"
            out.append(f'<text:p text:style-name="{style}">'
                       + _odf_inline(text, notes, pictures, sink)
                       + "</text:p>")
        elif kind == "para":
            out.append('<text:p text:style-name="Text_20_Body">'
                       + _odf_inline(str(payload), notes, pictures, sink) + "</text:p>")
        i += 1
    return "".join(out)


_ODT_AUTOMATIC_STYLES = """
<style:style style:name="fr1" style:family="graphic" style:parent-style-name="Graphics">
<style:graphic-properties style:vertical-pos="middle" style:vertical-rel="text" style:horizontal-pos="center" style:horizontal-rel="paragraph"/>
</style:style>
<style:style style:name="T-bold" style:family="text">
<style:text-properties fo:font-weight="bold"/></style:style>
<style:style style:name="T-italic" style:family="text">
<style:text-properties fo:font-style="italic"/></style:style>
<style:style style:name="T-bolditalic" style:family="text">
<style:text-properties fo:font-weight="bold" fo:font-style="italic"/></style:style>
<style:style style:name="T-code" style:family="text">
<style:text-properties style:font-name="Liberation Mono" fo:font-size="10.5pt"/></style:style>
<style:style style:name="T-strike" style:family="text">
<style:text-properties style:text-line-through-style="solid" style:text-line-through-type="single"/></style:style>
<style:style style:name="T-boldstrike" style:family="text">
<style:text-properties fo:font-weight="bold" style:text-line-through-style="solid" style:text-line-through-type="single"/></style:style>
<style:style style:name="T-italicstrike" style:family="text">
<style:text-properties fo:font-style="italic" style:text-line-through-style="solid" style:text-line-through-type="single"/></style:style>
<style:style style:name="T-bolditalicstrike" style:family="text">
<style:text-properties fo:font-weight="bold" fo:font-style="italic" style:text-line-through-style="solid" style:text-line-through-type="single"/></style:style>
<style:style style:name="T-codestrike" style:family="text">
<style:text-properties style:font-name="Liberation Mono" fo:font-size="10.5pt" style:text-line-through-style="solid" style:text-line-through-type="single"/></style:style>
<style:style style:name="P-quote" style:family="paragraph">
<style:paragraph-properties fo:margin-left="0.8cm" fo:margin-bottom="0.2cm" fo:border-left="0.05cm solid #C9B99B" fo:padding-left="0.3cm"/>
<style:text-properties fo:font-style="italic"/></style:style>
<style:style style:name="P-quote2" style:family="paragraph">
<style:paragraph-properties fo:margin-left="1.6cm" fo:margin-bottom="0.2cm" fo:border-left="0.05cm solid #C9B99B" fo:padding-left="0.3cm"/>
<style:text-properties fo:font-style="italic"/></style:style>
<style:style style:name="P-quote3" style:family="paragraph">
<style:paragraph-properties fo:margin-left="2.4cm" fo:margin-bottom="0.2cm" fo:border-left="0.05cm solid #C9B99B" fo:padding-left="0.3cm"/>
<style:text-properties fo:font-style="italic"/></style:style>
<style:style style:name="P-rule" style:family="paragraph">
<style:paragraph-properties fo:border-bottom="0.5pt solid #C9B99B" fo:margin-top="0.3cm" fo:margin-bottom="0.3cm"/></style:style>
<style:style style:name="P-notes" style:family="paragraph">
<style:text-properties fo:font-style="italic"/></style:style>
<style:style style:name="T-table" style:family="table">
<style:table-properties style:width="17cm" table:align="margins"/></style:style>
<style:style style:name="TC" style:family="table-cell">
<style:table-cell-properties fo:border="0.5pt solid #C9B99B" fo:padding="0.15cm"/></style:style>
<style:style style:name="TC-head" style:family="table-cell">
<style:table-cell-properties fo:border="0.5pt solid #C9B99B" fo:padding="0.15cm" fo:background-color="#F3EDE0"/>
<style:text-properties fo:font-weight="bold"/></style:style>
"""


def _to_odt(title: str, content: str, artifact_type: str,
            notes: list[str] | None = None) -> tuple[bytes, str]:
    from .odf import NS, esc, package  # noqa: PLC0415 — lazy
    from .spreadsheet import xml_safe  # noqa: PLC0415 — lazy, same reason

    title, content = xml_safe(title), xml_safe(content)
    notes = [xml_safe(n) for n in (notes or [])]
    pictures: dict = {}
    sink = _new_picture_sink()
    if artifact_type == "sheet":
        body = (f'<text:h text:style-name="Heading_20_1" '
                f'text:outline-level="1">{esc(title)}</text:h>'
                + _odt_table_xml(
                    _rows(content, artifact_type, keep_links=True),
                    notes, 1, pictures, sink))
    elif artifact_type == "slides":
        parts = []
        for raw_part in re.split(r"(?m)^\s*(?:---|\*\*\*)\s*$", content):
            part, speaker_notes = _split_speaker_notes(raw_part)
            blocks = _rich_blocks(part)
            if not blocks and not speaker_notes:
                continue
            if not any(k.startswith("h") for k, _ in blocks):
                blocks = [("h1", title)] + blocks
            parts.append(_odt_blocks_xml(blocks, notes, pictures, sink))
            if speaker_notes:
                parts.append(
                    '<text:p text:style-name="P-notes">Speaker notes: '
                    + esc(speaker_notes) + "</text:p>")
        body = "".join(parts)
    else:
        body = _odt_blocks_xml(_rich_blocks(content), notes,
                                pictures, sink)
    content_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<office:document-content {NS} office:version="1.2">'
        "<office:automatic-styles>" + _ODT_AUTOMATIC_STYLES
        + "</office:automatic-styles>"
        "<office:body><office:text>" + body
        + "</office:text></office:body></office:document-content>")
    return (package("odt", content_xml, _ODT_STYLES.format(ns=NS),
                    title, pictures=pictures or None),
            _picture_note(sink))


# --- ODP: 13.333x7.5in slides, positioned like the PowerPoint export.
_ODP_W_CM, _ODP_H_CM = 33.87, 19.05


def _odp_styles(bg: str) -> str:
    from .odf import NS  # noqa: PLC0415 — lazy, same reason

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<office:document-styles {NS} office:version="1.2">
<office:styles>
<style:default-style style:family="paragraph">
<style:text-properties style:font-name="Liberation Sans" fo:font-size="18pt"/>
</style:default-style>
</office:styles>
<office:automatic-styles>
<style:page-layout style:name="PM1">
<style:page-layout-properties fo:page-width="{_ODP_W_CM}cm" fo:page-height="{_ODP_H_CM}cm" fo:margin="0cm" style:print-orientation="landscape"/>
</style:page-layout>
<style:style style:name="DP1" style:family="drawing-page">
<style:drawing-page-properties draw:fill="solid" draw:fill-color="#{bg}"/>
</style:style>
</office:automatic-styles>
<office:master-styles>
<style:master-page style:name="Default" style:page-layout-name="PM1" draw:style-name="DP1"/>
</office:master-styles>
</office:document-styles>"""


class _OdpBuilder:
    """Collects automatic styles while pages are built, so every
    frame/paragraph style referenced is defined exactly once."""

    def __init__(self, ink: str):
        self.ink = ink
        self.styles: dict[str, str] = {}
        self.pictures: dict[str, tuple[bytes, str]] = {}
        self.skipped_pictures = 0  # web pictures, never fetched
        self.bad_pictures = 0  # embedded but unreadable
        self.uncropped = 0

    def _style(self, key: str, xml: str) -> str:
        if key not in self.styles:
            name = f"S{len(self.styles) + 1}"
            self.styles[key] = name
            self._pending = getattr(self, "_pending", [])
            self._pending.append(xml.format(name=name))
        return self.styles[key]

    def frame_style(self) -> str:
        return self._style(
            "frame",
            '<style:style style:name="{name}" style:family="graphic">'
            '<style:graphic-properties draw:fill="none" '
            'draw:stroke="none"/></style:style>')

    def picture_style(self, crop: dict | None, raw: bytes) -> str:
        """Graphic style for a picture frame; a crop becomes the
        native OpenDocument fo:clip (P22-OFFICE), measured in the
        picture's natural size — the space LibreOffice reads it
        in, proven by rendering a cropped quadrant picture. The
        original pixels stay in the file, exactly like
        PowerPoint's crop. A picture whose size cannot be read
        keeps no clip and is counted for the export note."""
        if not crop:
            return self.frame_style()
        natural = _image_natural_cm(raw)
        if natural is None:
            self.uncropped += 1
            return self.frame_style()
        nat_w, nat_h = natural
        clip = (f"rect({crop['t'] * nat_h:.3f}cm, "
                f"{crop['r'] * nat_w:.3f}cm, "
                f"{crop['b'] * nat_h:.3f}cm, "
                f"{crop['l'] * nat_w:.3f}cm)")
        return self._style(
            f"picture-{clip}",
            '<style:style style:name="{name}" style:family="graphic">'
            '<style:graphic-properties draw:fill="none" '
            f'draw:stroke="none" fo:clip="{clip}"/></style:style>')

    def shape_style(self, fill: str) -> str:
        return self._style(
            f"shape-{fill}",
            '<style:style style:name="{name}" style:family="graphic">'
            '<style:graphic-properties draw:fill="solid" '
            f'draw:fill-color="{fill}" draw:stroke="none"/></style:style>')

    def para_style(self, size: float, bold: bool, align: str,
                   colour: str) -> str:
        align = {"left": "start", "center": "center",
                 "right": "end"}.get(align, "start")
        return self._style(
            f"para-{size}-{bold}-{align}-{colour}",
            '<style:style style:name="{name}" style:family="paragraph">'
            f'<style:paragraph-properties fo:text-align="{align}"/>'
            f'<style:text-properties fo:font-size="{size:g}pt" '
            + ('fo:font-weight="bold" ' if bold else "")
            + f'fo:color="{colour}"/></style:style>')

    def text_frame(self, x, y, w, h, lines, size=20, bold=False,  # noqa: PLR0913,PLR0917 — one frame's full identity
                   align="left", colour=None) -> str:
        from .odf import esc  # noqa: PLC0415 — lazy, same reason

        style = self.para_style(size, bold, align, colour or f"#{self.ink}")
        paras = "".join(
            f'<text:p text:style-name="{style}">{esc(line)}</text:p>'
            for line in lines)
        return (f'<draw:frame draw:style-name="{self.frame_style()}" '
                f'svg:x="{x:.2f}cm" svg:y="{y:.2f}cm" '
                f'svg:width="{w:.2f}cm" svg:height="{h:.2f}cm">'
                f"<draw:text-box>{paras}</draw:text-box></draw:frame>")

    def notes_xml(self, notes: str) -> str:
        if not notes.strip():
            return ""
        frame = self.text_frame(1.5, 1.5, _ODP_W_CM - 3, 6,
                                notes.split("\n"), size=14)
        return f"<presentation:notes>{frame}</presentation:notes>"

    def page(self, name: str, frames: list[str], notes: str = "") -> str:
        from .odf import esc_attr  # noqa: PLC0415 — lazy, same reason

        return (f'<draw:page draw:name="{esc_attr(name)}" '
                'draw:master-page-name="Default">'
                + "".join(frames) + self.notes_xml(notes) + "</draw:page>")

    def finish(self, title: str, pages: list[str], bg: str) -> bytes:
        from .odf import NS, package  # noqa: PLC0415 — lazy

        content_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<office:document-content {NS} office:version="1.2">'
            "<office:automatic-styles>"
            + "".join(getattr(self, "_pending", []))
            + "</office:automatic-styles>"
            "<office:body><office:presentation>"
            + "".join(pages)
            + "</office:presentation></office:body>"
            "</office:document-content>")
        return package("odp", content_xml, _odp_styles(bg), title,
                       pictures=self.pictures)


def _odp_note(builder: _OdpBuilder) -> str:
    sink = {"web": builder.skipped_pictures,
            "bad": builder.bad_pictures, "animated_still": 0}
    notes = [_picture_note(sink)] if any(sink.values()) else []
    if builder.uncropped:
        notes.append(
            f"Picture cropping could not be carried for "
            f"{builder.uncropped} picture(s) whose size could not "
            "be read — PowerPoint (.pptx) keeps it.")
    return " ".join(notes)


def _odp_picture_frame(builder: _OdpBuilder, picture: dict,  # noqa: PLR0913,PLR0917 — one frame's full identity
                       x: float, y: float, w: float, h: float,
                       crop: dict | None = None) -> str:
    """One embedded picture frame; alt rides as title/desc."""
    from .odf import esc, esc_attr  # noqa: PLC0415 — lazy
    from .spreadsheet import xml_safe  # noqa: PLC0415 — lazy

    name = f"Pictures/pic{len(builder.pictures) + 1}.{picture['ext']}"
    builder.pictures[name] = (picture["raw"], picture["mime"])
    alt_xml = ""
    if picture["alt"]:
        alt = esc(xml_safe(picture["alt"]))
        alt_xml = (f"<svg:title>{alt}</svg:title>"
                   f"<svg:desc>{alt}</svg:desc>")
    return ('<draw:frame draw:style-name="'
            f'{builder.picture_style(crop, picture["raw"])}" '
            f'svg:x="{x:.2f}cm" svg:y="{y:.2f}cm" '
            f'svg:width="{w:.2f}cm" svg:height="{h:.2f}cm">'
            f'<draw:image xlink:href="{esc_attr(name)}" '
            'xlink:type="simple" xlink:show="embed" '
            f'xlink:actuate="onLoad"/>{alt_xml}</draw:frame>')


def _to_odp(title: str, content: str, artifact_type: str,
            notes: list[str] | None = None) -> tuple[bytes, str]:
    """Markdown slides (or any document) -> ODP, title + points.

    Round V-A: embedded pictures are shown in a band under the
    points (the whole body area when there are none), like the
    PowerPoint writer; web/damaged pictures stay named in words
    and are counted for the note.
    """
    from .spreadsheet import xml_safe  # noqa: PLC0415 — lazy, same reason

    slides = _slides(xml_safe(content), xml_safe(title),
                     picture_fmt="odp")
    if len(slides) > 200:
        raise DocumentExportError(
            "A presentation export holds at most 200 slides — "
            "split this deck and export again.")
    bg, ink = _DECK_THEMES["paper"]
    builder = _OdpBuilder(ink)
    pages = []
    for index, (head, bullets, speaker_notes, pictures,
                slide_sink) in enumerate(slides, 1):
        builder.skipped_pictures += slide_sink["web"]
        builder.bad_pictures += slide_sink["bad"]
        frames = [builder.text_frame(
            1.5, 1.0, _ODP_W_CM - 3, 2.2,
            [_footnote_brackets(head)], size=32, bold=True)]
        if bullets:
            bullet_h = 8.2 if pictures else _ODP_H_CM - 4.6
            frames.append(builder.text_frame(
                1.5, 3.6, _ODP_W_CM - 3, bullet_h,
                ["\u00a0\u00a0" * level
                 + f"• {_footnote_brackets(text)}"
                 for level, text in bullets], size=20))
        if pictures:
            band_y, band_h = (12.1, 6.2) if bullets else (3.6, 14.8)
            for picture, cx, cy, cw, ch, nat_w, nat_h in \
                    _picture_grid(pictures, 1.5, band_y,
                                  _ODP_W_CM - 3, band_h, 0.5):
                w, h = _fit_picture(nat_w, nat_h, cw, ch, 1.0)
                frames.append(_odp_picture_frame(
                    builder, picture, cx + (cw - w) / 2,
                    cy + (ch - h) / 2, w, h))
        pages.append(builder.page(f"Slide {index}", frames, speaker_notes))
    if notes:
        frames = [builder.text_frame(1.5, 1.0, _ODP_W_CM - 3, 2.2,
                                     ["Notes"], size=32, bold=True),
                  builder.text_frame(
                      1.5, 3.6, _ODP_W_CM - 3, _ODP_H_CM - 4.6,
                      [f"{i}. {note}" for i, note in enumerate(notes, 1)],
                      size=20)]
        pages.append(builder.page(f"Slide {len(pages) + 1}", frames))
    return builder.finish(xml_safe(title), pages, bg), _odp_note(builder)


def _deck_to_odp(title: str, deck: dict) -> tuple[bytes, str]:
    """Drag-editor deck -> ODP with blocks where the user put them,
    uploaded pictures embedded, speaker notes as presentation notes."""
    from .odf import esc  # noqa: PLC0415 — lazy, same reason
    from .spreadsheet import xml_safe  # noqa: PLC0415 — lazy, same reason

    bg, ink = _DECK_THEMES.get(deck["theme"], _DECK_THEMES["paper"])
    builder = _OdpBuilder(ink)
    pages = []
    for index, slide_data in enumerate(deck["slides"], 1):
        frames = []
        for block in slide_data["blocks"]:
            x = _ODP_W_CM * block["x"] / 100
            y = _ODP_H_CM * block["y"] / 100
            w = _ODP_W_CM * block["w"] / 100
            h = _ODP_H_CM * block["h"] / 100
            if block["kind"] == "text":
                if not block["text"].strip():
                    continue
                frames.append(builder.text_frame(
                    x, y, w, h,
                    [xml_safe(line) for line in block["text"].split("\n")],
                    size=block["size"], bold=block["bold"],
                    align=block["align"],
                    colour=block["color"] or f"#{ink}"))
            elif block["kind"] == "shape":
                tag = {"rect": "draw:rect", "ellipse": "draw:ellipse",
                       "line": "draw:rect"}[block["shape"]]
                frames.append(
                    f'<{tag} draw:style-name="'
                    f'{builder.shape_style(block["fill"])}" '
                    f'svg:x="{x:.2f}cm" svg:y="{y:.2f}cm" '
                    f'svg:width="{w:.2f}cm" svg:height="{h:.2f}cm"/>')
            elif block["kind"] == "table":
                rows = block["rows"]
                cells = []
                for r, row in enumerate(rows):
                    style = builder.para_style(
                        block["size"], bool(r == 0 and block["header"]),
                        "left", f"#{ink}")
                    cells.append("<table:table-row>" + "".join(
                        '<table:table-cell><text:p '
                        f'text:style-name="{style}">'
                        f"{esc(xml_safe(value))}</text:p>"
                        "</table:table-cell>" for value in row)
                        + "</table:table-row>")
                columns = (f'<table:table-column '
                           f'table:number-columns-repeated="{len(rows[0])}"/>')
                frames.append(
                    f'<draw:frame draw:style-name="{builder.frame_style()}" '
                    f'svg:x="{x:.2f}cm" svg:y="{y:.2f}cm" '
                    f'svg:width="{w:.2f}cm" svg:height="{h:.2f}cm">'
                    f"<table:table>{columns}{''.join(cells)}</table:table>"
                    "</draw:frame>")
            else:  # image
                # Round V-A: validated before embedding; a web or
                # damaged picture is named where it stood and
                # counted apart, never silently skipped.
                sink = {"web": 0, "bad": 0, "animated_still": 0}
                prepared = _prepare_picture(
                    block["src"], block.get("alt") or "Picture",
                    "odp", sink)
                builder.skipped_pictures += sink["web"]
                builder.bad_pictures += sink["bad"]
                if prepared is None:
                    frames.append(builder.text_frame(
                        x, y, w, h,
                        [xml_safe(
                            f"[Picture: {block.get('alt') or 'Picture'}"
                            " — not shown in this file]")], size=18))
                    continue
                frames.append(_odp_picture_frame(
                    builder, prepared, x, y, w, h,
                    crop=block.get("crop")))
        pages.append(builder.page(f"Slide {index}", frames,
                                  slide_data["notes"]))
    return builder.finish(xml_safe(title), pages, bg), _odp_note(builder)


def _image_export_note(content: str, artifact_type: str,
                       fmt: str) -> str:
    """Plain words when this format cannot show a picture.

    Round U-B: a picture the preview shows must never vanish
    silently. HTML shows it and Markdown keeps its syntax.
    Round V-A: Word, OpenDocument, PowerPoint, ODP and PDF now
    show an embedded picture themselves and return their own
    note for the pictures they could not show, so only the
    word-only formats (text/CSV/Excel/ODS) are named here.
    """
    if fmt not in ("txt", "csv", "xlsx", "ods") \
            or artifact_type in ("sheet", "html"):
        return ""
    sources = []
    for kind, payload in _rich_blocks(content):
        texts = []
        if kind == "table":
            texts = [str(cell) for row in payload for cell in row]  # type: ignore[union-attr]
        elif kind in ("bullet", "number", "quote"):
            texts = [str(payload[-2] if kind == "number"
                         else payload[1])]  # type: ignore[index]
        elif kind != "code":
            texts = [str(payload)]
        for text in texts:
            sources.extend(run["image"] for run in _inline_runs(text)
                           if run["image"])
    if not sources:
        return ""
    return ("Pictures are named in words in this format, not shown "
            "— export HTML, Word or PDF to keep them.")


def _export_document(title: str, content: str, artifact_type: str,  # noqa: PLR0912,PLR0915 — one branch per format
                    fmt: str) -> ExportResult:
    fmt = _check_text(fmt, "Format").strip().lower().lstrip(".")
    content = _check_text(content, "Content")
    if fmt not in FORMATS:
        # P51B106-F: plain words, and never echo the asked-for
        # format back unbounded into the user's toast.
        raise DocumentExportError(
            "That export format is not available. Choose PDF, Word, "
            "Excel, PowerPoint, OpenDocument, HTML, Markdown, text "
            "or CSV.")
    if artifact_type == "poster":
        raise DocumentExportError(
            "Posters export as PNG or SVG — open it in Create > Poster "
            "and use Download PNG / Download SVG.")
    if not (content or "").strip():
        raise DocumentExportError("There is nothing to export yet — write something first.")
    deck = _deck_or_none(content, artifact_type)
    # RAE-I: slides PDF/HTML are the audience copy — speaker
    # notes dropped with no word, while PowerPoint, the handout,
    # Word, text and Markdown all carry them. Name it.
    speaker_note = ""
    if artifact_type == "slides" and fmt in ("pdf", "html"):
        has_notes = (
            any(str(slide.get("notes") or "").strip()
                for slide in deck.get("slides") or [])
            if deck is not None else "> Speaker notes:" in content)
        if has_notes:
            kind = "PDF" if fmt == "pdf" else "web page"
            speaker_note = (
                f"Speaker notes are not in this {kind} — export "
                "PowerPoint or the handout to keep them.")
    # P51B106-F: structured content is non-empty JSON even when the
    # sheet/deck itself is blank, so it used to export a blank file
    # (a 0-byte CSV) with a success message. Same plain refusal an
    # empty document already gets, in the surface's own words.
    if deck is not None and not _deck_has_content(deck):
        raise DocumentExportError(
            "There is nothing to export yet — add words or a picture "
            "to a slide first.")
    if artifact_type == "sheet":
        wb = _sheet_workbook(content, artifact_type)
        if wb is not None and not _sheet_has_content(wb):
            raise DocumentExportError(
                "There is nothing to export yet — type something in "
                "a cell first.")
        if wb is None and not re.sub(r"[\s,;|]+", "", content):
            raise DocumentExportError(
                "There is nothing to export yet — type something in "
                "a cell first.")
        if wb is not None and fmt not in ("xlsx", "ods"):
            # Round W-C: viewing an empty sheet while another sheet
            # holds the data exported a blank/0-byte file with a
            # success message. Refuse plainly and name the way out.
            active = wb.get("active", 0)
            sheets = wb.get("sheets") or []
            if len(sheets) > 1 and not _sheet_has_content(
                    {"sheets": [sheets[active]]}):
                kept = sheets[active].get("name") or "Sheet1"
                raise DocumentExportError(
                    f"The sheet you are viewing ('{kept}') is empty, "
                    "so this file would be blank. Switch to the "
                    "sheet with your data and export again, or "
                    "export as Excel or ODS to keep every sheet.")
    if deck is None and artifact_type != "sheet" \
            and not re.sub(r"[\s#>*\-_|`~=+\x00-\x1f\x7f]+", "", content):
        # Separators/headings alone ("---", "# ") exported a blank
        # page, or slides inventing a placeholder "Title".
        # P51B121-F: the same blank success held for code/html/
        # diagram/chart/design/react/figure (0-byte text file) and
        # for control-character-only content; a sheet cell holding
        # "---" is a real cell value and still exports.
        raise DocumentExportError(
            "There is nothing to export yet — add words or a picture "
            "to a slide first."
            if artifact_type == "slides" else
            "There is nothing to export yet — write something first.")
    cap = MAX_DECK_EXPORT_CHARS if deck else MAX_EXPORT_CHARS
    if len(content) > cap:
        raise DocumentExportError("This document is too large to export in one file.")
    title = _clean_title(title)
    note = ""
    if fmt == "handout":
        if artifact_type != "slides":
            raise DocumentExportError(
                "A handout is for slides — open a presentation and "
                "export the handout from there.")
        if deck is None:
            from .slide_deck import SlideDeckError, markdown_to_deck
            try:
                deck = markdown_to_deck(content)
            except SlideDeckError as exc:
                # Round S-B: an over-long markdown deck crashed the
                # handout export raw instead of the plain refusal
                # every other format gives.
                raise DocumentExportError(str(exc)) from exc
            if not _deck_has_content(deck):
                raise DocumentExportError(
                    "There is nothing to export yet — add words or a "
                    "picture to a slide first.")
        data, note = _deck_handout_pdf(title, deck)
        return ExportResult(data=data,
                            filename=_safe_name(f"{title} handout", "pdf"),
                            media_type=_MEDIA[fmt], note=note)
    if deck is not None and fmt in ("pptx", "pdf", "odp"):
        data, note = (_deck_to_pptx(title, deck) if fmt == "pptx"
                      else _deck_to_odp(title, deck) if fmt == "odp"
                      else _deck_to_pdf(title, deck))
        note = f"{note} {speaker_note}".strip()
        return ExportResult(data=data, filename=_safe_name(title, fmt),
                            media_type=_MEDIA[fmt], note=note)
    if deck is not None:
        from .slide_deck import deck_to_markdown
        content = deck_to_markdown(deck)
        # Round S-B: shapes vanished with no word when a deck was
        # exported as Word/text/HTML/Markdown/CSV/Excel — the
        # words stayed, the drawing silently did not. Name it.
        if any(block.get("kind") == "shape"
               for slide in deck.get("slides") or []
               for block in slide.get("blocks") or []):
            note = ("This format keeps the words and tables; the "
                    "shapes on the slides are not in it — export "
                    "PowerPoint, PDF or OpenDocument to keep them.")
    # RAH-D: a chart artifact is JSON, and every format exported
    # that raw JSON as the document words (the export menu offers
    # every format for every artifact). Convert it to its title
    # and numbers as a table first; HTML also draws the chart.
    chart = None
    if artifact_type == "chart":
        from .artifact_capability import validate_chart_content  # noqa: PLC0415
        from .document_capability import DocumentCapabilityError  # noqa: PLC0415
        from .spreadsheet import format_value  # noqa: PLC0415
        try:
            chart = validate_chart_content(content)
        except DocumentCapabilityError as exc:
            raise DocumentExportError(
                "This chart could not be read for export. "
                "Fix it in the chart, then export again.") from exc
        lines = [f"# {_escape_cell(chart['title'])}", "",
                 "| Label | Value |", "|---|---|"]
        lines += [
            f"| {_escape_cell(row['label'])} | "
            f"{format_value(row['value'], 'general')} |"
            for row in chart["rows"]]
        content = "\n".join(lines)
        if fmt != "html":
            note = (f"{note} This file holds the chart's numbers "
                    "as a table, not the drawn chart.").strip()
    # RAH-D: a sheet exported as PowerPoint/OpenDocument slides
    # held the raw workbook JSON as slide words. Convert the
    # viewed sheet to a Markdown table (links kept as words by
    # the slide writers' plain pass) before those writers run.
    sheet_wb = _sheet_workbook(content, artifact_type) \
        if artifact_type == "sheet" else None
    if artifact_type == "sheet" and fmt in ("pptx", "odp") \
            and sheet_wb is not None:
        rows = _rows(content, artifact_type, keep_links=True)
        head = "| " + " | ".join(rows[0]) + " |"
        sep = "|" + "---|" * len(rows[0])
        body = ["| " + " | ".join(r) + " |" for r in rows[1:]]
        parts = [f"# {_escape_cell(title)}", "", head, sep, *body]
        # The sheet's charts ride too, as title + numbers (the
        # raw JSON used to leak the title by accident).
        from .spreadsheet import (  # noqa: PLC0415
            SpreadsheetError,
            chart_data,
            format_value,
        )
        active = sheet_wb.get("active", 0)
        for chart_item in sheet_wb["sheets"][active].get(
                "charts") or []:
            try:
                data = chart_data(sheet_wb, active, chart_item)
            except SpreadsheetError:
                continue
            series = data.get("series") or [
                {"name": data["title"], "values": data["values"]}]
            parts += ["", f"## {_escape_cell(str(data['title']))}",
                      "", "| Label | " + " | ".join(
                          _escape_cell(str(s["name"]))
                          for s in series) + " |",
                      "|" + "---|" * (len(series) + 1)]
            for i, label in enumerate(data["labels"]):
                cells = [_escape_cell(str(label))]
                for s in series:
                    value = s["values"][i] \
                        if i < len(s["values"]) else None
                    cells.append("" if value is None else
                                 format_value(value, "general"))
                parts.append("| " + " | ".join(cells) + " |")
        content = "\n".join(parts)
    # Footnotes (P14-OFFICE): every format but Markdown (native syntax)
    # and the sheet formats turns [^label] into numbered notes.
    notes: list[str] = []
    if fmt in ("pdf", "docx", "pptx", "odt", "odp", "html", "txt") \
            and artifact_type not in ("sheet", "html"):
        content, notes = _extract_footnotes(content)
    if fmt == "pdf":
        wb = _sheet_workbook(content, artifact_type)
        if wb is not None:
            data, pdf_note = _sheet_pdf(title, wb)
            note = f"{note} {pdf_note}".strip()
        else:
            data, pdf_note = _to_pdf(title, content,
                                     artifact_type, notes)
            note = f"{note} {pdf_note}".strip()
    elif fmt == "docx":
        data, docx_note = _to_docx(title, content, artifact_type,
                                   notes)
        note = f"{note} {docx_note}".strip()
    elif fmt == "xlsx":
        data = _to_xlsx(title, content, artifact_type)
        wb = _sheet_workbook(content, artifact_type)
        if wb is not None:
            from .spreadsheet import export_notes  # noqa: PLC0415
            left = export_notes(wb, "xlsx")
            if left:
                note = f"{note} {'; '.join(left)}.".strip()
    elif fmt == "pptx":
        data, pptx_note = _to_pptx(title, content, artifact_type,
                                   notes)
        note = f"{note} {pptx_note}".strip()
    elif fmt == "odt":
        data, odt_note = _to_odt(title, content, artifact_type,
                                 notes)
        note = f"{note} {odt_note}".strip()
    elif fmt == "odp":
        data, odp_note = _to_odp(title, content, artifact_type,
                                 notes)
        note = f"{note} {odp_note}".strip()
    elif fmt == "ods":
        wb = _sheet_workbook(content, artifact_type)
        if wb is None:
            # Any document/table becomes a one-sheet workbook, the
            # same rows Excel export would write.
            from .spreadsheet import make_ref  # noqa: PLC0415 — lazy
            cells = {make_ref(r, c): {"v": value}
                     for r, row in enumerate(
                         _rows(content, artifact_type), 1)
                     for c, value in enumerate(row, 1) if value != ""}
            wb = {"sangam_sheet": 1, "active": 0, "sheets": [
                {"name": "Sheet1", "cells": cells}]}
        from .spreadsheet import export_ods  # noqa: PLC0415 — lazy
        data, ods_note = export_ods(wb, title)
        note = f"{note} {ods_note}".strip()
    elif fmt == "html":
        data = _to_html(title, content, artifact_type, notes)
        if chart is not None:
            # RAH-D: the web page draws the chart itself, with
            # the numbers table under it.
            svg = _chart_svg({
                "kind": chart["kind"], "title": chart["title"],
                "labels": [row["label"] for row in chart["rows"]],
                "values": [row["value"] for row in chart["rows"]]})
            data = data.replace(
                b"</body>", f"{svg}</body>".encode(), 1)
    elif fmt == "csv":
        wb = _sheet_workbook(content, artifact_type)
        if wb is not None:
            from .spreadsheet import SpreadsheetError, export_csv  # noqa: PLC0415 — lazy, same reason
            try:
                data = export_csv(wb, wb.get("active", 0))
            except SpreadsheetError as exc:
                raise DocumentExportError(str(exc)) from exc
            # CSV is one plain grid: say what it cannot carry
            # instead of dropping it silently (P23/P24-OFFICE).
            from .spreadsheet import export_notes  # noqa: PLC0415
            left = export_notes(wb, "csv")
            if left:
                note = f"{note} {'; '.join(left)}".strip() + (
                    " — export as Excel or ODS to keep everything.")
        else:
            from .spreadsheet import _csv_safe  # noqa: PLC0415 — lazy, same reason
            buf = io.StringIO()
            csv.writer(buf).writerows(
                [[_csv_safe(c) for c in row]
                 for row in _rows(content, artifact_type)])
            data = buf.getvalue().encode()
    elif fmt == "txt":
        if artifact_type == "sheet":
            data = "\n".join("  ".join(r) for r in _rows(content, artifact_type)).encode()
        else:
            def _txt_line(kind: str, payload: object) -> str:
                if kind == "bullet":
                    level, text = _bullet_parts(payload)
                    return "  " * level + f"- {text}"
                if kind == "number":
                    return _number_label(payload)
                if kind == "quote":
                    level, text = _quote_parts(payload)
                    return "> " * (level + 1) + text
                return str(payload)

            text = "\n".join(
                "  ".join(r) if k == "table" else _txt_line(k, p)
                for k, p in _blocks(content) for r in ([p] if k != "table" else p)  # type: ignore[union-attr]
            )
            text = _footnote_brackets(text)
            if notes:
                text += "\n\nNotes\n" + "\n".join(
                    f"{i}. {note}" for i, note in enumerate(notes, 1))
            data = text.encode()
    else:  # md
        if _sheet_workbook(content, artifact_type) is not None:
            rows = _rows(content, artifact_type, keep_links=True)
            head = "| " + " | ".join(rows[0]) + " |"
            sep = "|" + "---|" * len(rows[0])
            body = ["| " + " | ".join(r) + " |" for r in rows[1:]]
            data = ("\n".join([head, sep] + body) + "\n").encode()
        else:
            data = content.encode()
    if fmt in ("html", "txt", "md"):
        wb = _sheet_workbook(content, artifact_type)
        if wb is not None:
            from .spreadsheet import export_notes  # noqa: PLC0415
            left = export_notes(wb, fmt)
            if left:
                note = f"{note} {'; '.join(left)}".strip() + (
                    " — export as Excel or ODS to keep everything.")
    # Round W-C: Word/PowerPoint/OpenDocument/PDF carry one sheet
    # too, but said nothing — the other sheets vanished silently
    # (only CSV/HTML/text/Markdown named it). Name the sheet kept.
    if artifact_type == "sheet" and fmt in (
            "pdf", "docx", "pptx", "odt", "odp"):
        # RAH-D: sheet_wb, not content — pptx/odp content is
        # already the converted Markdown table by here.
        wb = sheet_wb
        if wb is not None and len(wb.get("sheets") or []) > 1:
            active = wb.get("active", 0)
            kept = wb["sheets"][active].get("name") or "Sheet1"
            which = ("only the first sheet" if active == 0 else
                     "only the sheet you were viewing")
            note = (f"{note} {which} ('{kept}') is in this file "
                    "— export as Excel or ODS to keep every "
                    "sheet.").strip()
    # RAH-D: cell notes vanished silently in the rich formats
    # (only CSV/HTML/text/Markdown named them). Name the loss;
    # links are kept in these formats now, so they are not named.
    if artifact_type == "sheet" and fmt in (
            "pdf", "docx", "pptx", "odt", "odp"):
        wb = sheet_wb
        if wb is not None:
            active = wb.get("active", 0)
            cells = (wb["sheets"][active].get("cells") or {}).values()
            if any(isinstance(c, dict) and c.get("note")
                   for c in cells):
                note = (f"{note} cell notes are not in this file "
                        "— export as Excel or ODS to keep "
                        "everything.").strip()
    # RAE-I: Word/OpenDocument-text carry the grid, not the
    # sheet's chart (PowerPoint/ODP/HTML/Excel/ODS draw it).
    if artifact_type == "sheet" and fmt in ("docx", "odt"):
        wb = _sheet_workbook(content, artifact_type)
        if wb is not None and any(sheet.get("charts")
                                  for sheet in wb.get("sheets") or []):
            note = (f"{note} The chart is not in this file "
                    "(the numbers behind it are) — export Excel "
                    "or PowerPoint to keep it.").strip()
    # RAH judge: unsafe cell links dropped silently in rich
    # formats too — name the loss.
    if artifact_type == "sheet" and fmt not in ("csv", "txt") \
            and "not included" not in note:
        # Judge the raw stored cells: parsing already dropped
        # the unsafe link, so the parsed workbook cannot see it.
        try:
            raw_wb = json.loads(content)
        except (ValueError, TypeError):
            raw_wb = None
        if isinstance(raw_wb, dict) and any(
                isinstance(c, dict) and c.get("link")
                and _safe_href(str(c["link"])) is None
                for sheet in raw_wb.get("sheets") or []
                if isinstance(sheet, dict)
                for c in (sheet.get("cells") or {}).values()):
            note = (f"{note} cell links that are not web or "
                    "mail links are not included in this "
                    "file.").strip()
    if speaker_note:
        note = f"{note} {speaker_note}".strip()
    image_note = _image_export_note(content, artifact_type, fmt)
    if image_note:
        note = f"{note} {image_note}".strip()
    return ExportResult(data=data, filename=_safe_name(title, fmt),
                        media_type=_MEDIA[fmt], note=note)


def export_document(title: str, content: str, artifact_type: str,
                    fmt: str) -> ExportResult:
    """Export, with damaged structured text refused plainly.

    P51B121-F: a lone surrogate hiding inside sheet/deck JSON
    (escaped in the stored text, real after parsing) crashed the
    text/CSV/HTML/Word writers raw; it is the same plain damaged
    refusal as a surrogate in plain content, never an echo.
    """
    try:
        return _export_document(title, content, artifact_type, fmt)
    except UnicodeEncodeError as exc:
        raise DocumentExportError(_DAMAGED) from exc


def export_tracked_docx(title: str, old: str, new: str) -> ExportResult:
    try:
        return _export_tracked_docx(title, old, new)
    except UnicodeEncodeError as exc:
        raise DocumentExportError(_DAMAGED) from exc
