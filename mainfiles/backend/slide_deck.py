"""slide_deck.py — P10-SLIDES: the drag slide editor's deck model.

A deck lives as JSON in the existing owner-scoped ``slides`` artifact
(no new table, no AI needed)::

    {"sangam_slides": 1, "theme": "paper", "slides": [
        {"id", "layout", "notes", "blocks": [
            {"id", "kind": "text|image|shape|table",
             "x", "y", "w", "h",          # percent of the slide, 0-100
             "text", "size", "bold", "align", "color",
             "shape": "rect|ellipse|line", "fill",
             "src", "alt", "crop": {"l","t","r","b"},   # fractions cut off
             "rows": [[cell, ...], ...], "header": bool}]}]}

Old markdown decks (``# Title`` / ``- point`` / ``---``) still open:
``markdown_to_deck`` converts them, and ``deck_to_markdown`` converts
back for the plain-text export formats. Everything is validated and
clamped here so the editor, the exporters and the save path share one
honest shape. Picture blocks hold a data URI (uploaded in the browser,
resized there) or an http(s) link; exports embed data URIs only —
Sangam never fetches a remote picture to export it.
"""
from __future__ import annotations

import json
import math
import re

DECK_MARKER = "sangam_slides"
DECK_VERSION = 1
MAX_SLIDES = 200
MAX_BLOCKS = 100
MAX_TEXT = 4_000
MAX_NOTES = 8_000
MAX_IMAGE_CHARS = 2_500_000  # ~1.8 MB picture, resized in the browser
MAX_TOTAL_IMAGE_CHARS = 12_000_000  # whole deck, matches export cap
THEMES = ("paper", "chalk", "plain")
LAYOUTS = ("title", "title-points", "two-columns", "picture-right",
           "picture-left", "big-words", "section", "quote",
           "comparison", "blank")
_KINDS = ("text", "image", "shape", "table")
MAX_TABLE_ROWS = 12
MAX_TABLE_COLS = 8
MAX_CELL = 200
_SHAPES = ("rect", "ellipse", "line")
_ALIGNS = ("left", "center", "right")
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
_DATA_IMAGE = re.compile(
    r"^data:image/(png|jpeg|gif|webp);base64,[A-Za-z0-9+/=\s]+$")


class SlideDeckError(ValueError):
    """Caller-actionable deck failure (routes map to 422)."""


def is_deck_content(content: str) -> bool:
    """True when artifact content claims to be a deck (JSON + marker).

    P51B121-F: a damaged deck (marker present, JSON unreadable)
    still claims to be a deck, mirroring the sheet workbook check.
    Before, it fell back to markdown slides and exported the raw
    damaged JSON as slide words with success; now parse_deck
    refuses it plainly on save and on export.
    """
    text = (content or "").lstrip()
    return text.startswith("{") and f'"{DECK_MARKER}"' in text[:200]


def _num(value, lo, hi, default):
    if isinstance(value, bool):
        return default
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    if not math.isfinite(number):
        return default  # NaN/Infinity must never reach stored JSON
    return round(min(hi, max(lo, number)), 2)


def _colour(value, default=None):
    return value if isinstance(value, str) and _HEX.match(value) else default


def _unique_id(candidate: str, seen: set[str]) -> str:
    """First use keeps its id; repeats gain a bounded -2/-3 suffix."""
    base = candidate or "id"
    unique, suffix = base, 2
    while unique in seen:
        tail = f"-{suffix}"
        unique = f"{base[:40 - len(tail)]}{tail}"
        suffix += 1
    seen.add(unique)
    return unique


def _table_rows(rows) -> list[list[str]]:
    """Validated table cells, padded to one honest rectangle."""
    if not isinstance(rows, list) or not rows or len(rows) > MAX_TABLE_ROWS:
        raise SlideDeckError(f"A table holds 1 to {MAX_TABLE_ROWS} rows.")
    cleaned = []
    for row in rows:
        if not isinstance(row, list) or not row or len(row) > MAX_TABLE_COLS:
            raise SlideDeckError(
                f"A table row holds 1 to {MAX_TABLE_COLS} cells.")
        cells = []
        for value in row:
            if isinstance(value, bool) or value is None:
                text = ""
            elif isinstance(value, (int, float)):
                text = str(value)
            else:
                text = value
            if not isinstance(text, str) or len(text) > MAX_CELL:
                raise SlideDeckError("A table cell is too long.")
            cells.append(text)
        cleaned.append(cells)
    width = max(len(row) for row in cleaned)
    return [row + [""] * (width - len(row)) for row in cleaned]


def _block(raw, index: int) -> dict:  # noqa: PLR0912 — one branch per block kind
    if not isinstance(raw, dict):
        raise SlideDeckError(f"Block {index} on a slide is not an object.")
    kind = raw.get("kind")
    if kind not in _KINDS:
        raise SlideDeckError(
            "A slide block must be text, a picture, a shape or a table.")
    block = {
        "id": str(raw.get("id") or f"b{index}")[:40],
        "kind": kind,
        "x": _num(raw.get("x"), 0, 98, 6),
        "y": _num(raw.get("y"), 0, 96, 6),
        "w": _num(raw.get("w"), 2, 100, 40),
        "h": _num(raw.get("h"), 1, 100, 14),
    }
    block["w"] = min(block["w"], 100 - block["x"]) if block["x"] < 100 else 2
    block["h"] = min(block["h"], 100 - block["y"]) if block["y"] < 100 else 1
    if kind == "text":
        text = raw.get("text", "")
        if not isinstance(text, str) or len(text) > MAX_TEXT:
            raise SlideDeckError("A text block is too long.")
        if raw.get("color") is not None and not _colour(raw.get("color")):
            raise SlideDeckError("A text colour must look like #262019.")
        if raw.get("fill") is not None and not _colour(raw.get("fill")):
            raise SlideDeckError("A colour must look like #8A4B12.")
        block.update({
            "text": text,
            "size": _num(raw.get("size"), 10, 96, 20),
            "bold": bool(raw.get("bold")),
            "align": raw.get("align") if raw.get("align") in _ALIGNS else "left",
            "color": _colour(raw.get("color")),
        })
    elif kind == "shape":
        if raw.get("shape", "rect") not in _SHAPES:
            raise SlideDeckError("A shape must be a rectangle, ellipse or line.")
        fill = _colour(raw.get("fill"), "#8A4B12")
        if raw.get("fill") is not None and fill != raw.get("fill"):
            raise SlideDeckError("A shape colour must look like #8A4B12.")
        block.update({"shape": raw.get("shape", "rect"), "fill": fill})
    elif kind == "table":
        block.update({
            "rows": _table_rows(raw.get("rows")),
            "header": raw.get("header") is not False,
            "size": _num(raw.get("size"), 10, 48, 18),
        })
    else:  # image
        src = raw.get("src", "")
        if not isinstance(src, str) or len(src) > MAX_IMAGE_CHARS:
            raise SlideDeckError("That picture is too large for a slide.")
        if not (_DATA_IMAGE.match(src)
                or re.match(r"^https?://[^\s\"'<>]+$", src)):
            raise SlideDeckError(
                "A picture must be an uploaded image or an http(s) link.")
        block.update({"src": src, "alt": str(raw.get("alt") or "")[:200]})
        crop = raw.get("crop")
        if isinstance(crop, dict):
            # Fractions cut off each edge (P14-OFFICE). Clamped like
            # geometry, so a visible slice always remains; an all-zero
            # crop is omitted, keeping old decks' exact shape.
            left = _num(crop.get("l"), 0, 0.9, 0)
            top = _num(crop.get("t"), 0, 0.9, 0)
            right = _num(crop.get("r"), 0, 0.94 - left, 0)
            bottom = _num(crop.get("b"), 0, 0.94 - top, 0)
            if left or top or right or bottom:
                block["crop"] = {"l": left, "t": top,
                                 "r": right, "b": bottom}
    return block


def parse_deck(content: str) -> dict:
    """Validate + normalise deck JSON; raises SlideDeckError plainly."""
    try:
        data = json.loads(content or "")
    except (ValueError, RecursionError) as exc:
        raise SlideDeckError("These slides are not readable deck data.") from exc
    if not isinstance(data, dict) or data.get(DECK_MARKER) != DECK_VERSION:
        raise SlideDeckError("These slides are in a format Sangam cannot read.")
    slides = data.get("slides")
    if not isinstance(slides, list) or not slides:
        raise SlideDeckError("A presentation needs at least one slide.")
    if len(slides) > MAX_SLIDES:
        raise SlideDeckError(f"A presentation has at most {MAX_SLIDES} slides.")
    out = []
    seen_slide_ids: set[str] = set()
    for i, raw in enumerate(slides, start=1):
        if not isinstance(raw, dict):
            raise SlideDeckError(f"Slide {i} is not an object.")
        blocks = raw.get("blocks", [])
        if not isinstance(blocks, list) or len(blocks) > MAX_BLOCKS:
            raise SlideDeckError(
                f"Slide {i} has too many blocks (at most {MAX_BLOCKS}).")
        notes = raw.get("notes", "")
        if not isinstance(notes, str) or len(notes) > MAX_NOTES:
            raise SlideDeckError(f"The speaker notes on slide {i} are too long.")
        # P13-STRESS: duplicate slide/block ids (agent- or import-made
        # decks) made editor edits hit the wrong slide/block. Keep the
        # content, disambiguate ids deterministically — never refuse a
        # deck that previously opened.
        slide_id = _unique_id(str(raw.get("id") or f"s{i}")[:40],
                              seen_slide_ids)
        seen_block_ids: set[str] = set()
        parsed_blocks = []
        for j, raw_block in enumerate(blocks, start=1):
            block = _block(raw_block, j)
            block["id"] = _unique_id(block["id"], seen_block_ids)
            parsed_blocks.append(block)
        out.append({
            "id": slide_id,
            "layout": raw.get("layout") if raw.get("layout") in LAYOUTS else "blank",
            "notes": notes,
            "blocks": parsed_blocks,
        })
    total_image_chars = sum(
        len(block["src"]) for slide in out for block in slide["blocks"]
        if block["kind"] == "image")
    if total_image_chars > MAX_TOTAL_IMAGE_CHARS:
        raise SlideDeckError(
            "This presentation carries too much picture data; "
            "use smaller pictures.")
    theme = data.get("theme") if data.get("theme") in THEMES else "paper"
    return {DECK_MARKER: DECK_VERSION, "theme": theme, "slides": out}


def validate_deck_content(content: str) -> None:
    """Save-path guard: only deck-shaped content is checked, so old
    markdown decks keep saving exactly as before."""
    if is_deck_content(content):
        parse_deck(content)


def _text_block(bid, x, y, w, h, text, size, bold=False, align="left"):
    return {"id": bid, "kind": "text", "x": x, "y": y, "w": w, "h": h,
            "text": text, "size": size, "bold": bold, "align": align,
            "color": None}


def layout_blocks(layout: str, title: str = "", points: str = "") -> list[dict]:
    """Starter blocks for a layout — shared by conversion and templates."""
    if layout == "title":
        return [_text_block("b1", 8, 32, 84, 24, title or "Title", 44, True, "center"),
                {"id": "b2", "kind": "shape", "shape": "rect", "x": 44, "y": 60,
                 "w": 12, "h": 1.2, "fill": "#8A4B12"},
                _text_block("b3", 20, 66, 60, 12, points, 20, False, "center")]
    if layout == "two-columns":
        return [_text_block("b1", 6, 6, 88, 14, title or "Title", 32, True),
                _text_block("b2", 6, 26, 42, 64, points, 20),
                _text_block("b3", 52, 26, 42, 64, "", 20)]
    if layout == "picture-right":
        return [_text_block("b1", 6, 6, 88, 14, title or "Title", 32, True),
                _text_block("b2", 6, 26, 52, 64, points, 20)]
    if layout == "picture-left":
        return [_text_block("b1", 6, 6, 88, 14, title or "Title", 32, True),
                _text_block("b2", 42, 26, 52, 64, points, 20)]
    if layout == "section":
        return [{"id": "b1", "kind": "shape", "shape": "rect", "x": 0,
                 "y": 38, "w": 100, "h": 24, "fill": "#8A4B12"},
                {**_text_block("b2", 8, 43, 84, 16, title or "Next part",
                               40, True, "center"), "color": "#FFF7E8"}]
    if layout == "quote":
        return [_text_block("b1", 12, 26, 76, 36,
                            points or "“A line worth remembering.”",
                            32, False, "center"),
                _text_block("b2", 20, 66, 60, 10, title or "— Who said it",
                            18, False, "center")]
    if layout == "comparison":
        return [_text_block("b1", 6, 6, 88, 14, title or "Compare", 32, True),
                _text_block("b2", 6, 24, 42, 10, "This way", 22, True),
                _text_block("b3", 6, 36, 42, 54, points, 20),
                _text_block("b4", 52, 24, 42, 10, "That way", 22, True),
                _text_block("b5", 52, 36, 42, 54, "", 20)]
    if layout == "big-words":
        return [_text_block("b1", 10, 30, 80, 40, title or "One big idea",
                            54, True, "center")]
    if layout == "blank":
        return []
    return [_text_block("b1", 6, 6, 88, 14, title or "Title", 32, True),
            _text_block("b2", 6, 26, 88, 64, points, 20)]


def _md_row(line: str) -> list[str]:
    """One Markdown table row -> cells (\\| stays a literal pipe)."""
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


def markdown_to_deck(content: str) -> dict:  # noqa: PLR0912,PLR0915 — headings/points/tables/pictures in one pass
    """Convert an old markdown deck so it opens in the drag editor.

    Round S-B: a second heading kept its ``##`` hashes as a point,
    code fences became literal ``` points, quotes kept their
    ``>``, nested points flattened, a table without outer pipes
    was not a table, and an over-long table/notes were silently
    cut to fit. The words now arrive as themselves, and what
    cannot fit is a plain refusal naming the limit.

    Round V-A: a Markdown picture became a text point holding
    its raw ``![alt](data:...)`` syntax, so the handout printed
    base64 instead of the picture. Pictures now become real
    image blocks (code-fence syntax stays literal code; a
    picture in speaker notes is named in words there)."""
    picture_re = re.compile(
        r"!\[([^\]]{0,500})\]\(\s*"
        r"(data:image/(?:png|jpeg|gif|webp);base64,[A-Za-z0-9+/=]+"
        r"|https?://[^\s()]+)"
        r"(?:\s+(?:\"[^\"]*\"|'[^']*'))?\s*\)")
    parts = re.split(r"(?m)^\s*(?:---|\*\*\*)\s*$", content or "")
    slides = []
    for part in parts:
        head, points, tables, note_lines = "", [], [], []
        pictures: list[tuple[str, str]] = []

        def take_pictures(text: str,
                          pictures: list = pictures) -> str:
            def repl(match: re.Match) -> str:
                alt = re.sub(r"[\[\]()\r\n]+", " ",
                             match.group(1)).strip()
                pictures.append((alt or "Picture", match.group(2)))
                return ""
            cleaned = picture_re.sub(repl, text)
            cleaned = re.sub(r"[ \t]{2,}", " ", cleaned).strip()
            return re.sub(r" ([.,;:!?])", r"\1", cleaned)

        def name_pictures(text: str) -> str:
            return picture_re.sub(
                lambda m: f"{m.group(1).strip() or 'Picture'} "
                          "(picture)", text)
        in_notes = False
        fence: tuple[str, int] | None = None
        lines = part.splitlines()
        i = 0
        while i < len(lines):
            raw = lines[i]
            s = raw.strip()
            if fence is not None:
                if re.fullmatch(re.escape(fence[0])
                                + "{" + str(fence[1]) + r",}[ \t]*", s):
                    fence = None
                elif s:
                    points.append(raw.rstrip())
                i += 1
                continue
            opened = re.match(r"^(`{3,}|~{3,})(.*)$", s)
            if opened and not (opened.group(1).startswith("`")
                               and "`" in opened.group(2)):
                fence = (opened.group(1)[0], len(opened.group(1)))
                i += 1
                continue
            # Speaker notes are quoted lines deck_to_markdown wrote
            # (P21-OFFICE reads them back, so deck -> Markdown -> deck
            # keeps the presenter's words as notes, not a bullet).
            if s.startswith("> Speaker notes:"):
                in_notes = True
                note_lines.append(name_pictures(
                    s[len("> Speaker notes:"):].strip()))
                i += 1
                continue
            if in_notes and s.startswith(">"):
                note_lines.append(name_pictures(s[1:].strip()))
                i += 1
                continue
            in_notes = False
            # A Markdown table becomes a real table block (P14-OFFICE),
            # so deck -> Markdown -> deck keeps the table a table.
            if "|" in s and i + 1 < len(lines):
                header = _md_row(s)
                separator = _md_row(lines[i + 1].strip())
                if "|" in lines[i + 1] and len(separator) == len(header) \
                        and all(re.fullmatch(r":?-{1,}:?", cell)
                                for cell in separator):
                    rows = [header]
                    i += 2
                    while i < len(lines) and "|" in lines[i] \
                            and lines[i].strip():
                        rows.append(_md_row(lines[i].strip()))
                        i += 1
                    if len(rows) > MAX_TABLE_ROWS:
                        raise SlideDeckError(
                            f"A slide table holds at most "
                            f"{MAX_TABLE_ROWS} rows — split this "
                            "table across slides.")
                    tables.append([[take_pictures(cell)
                                    for cell in row] for row in rows])
                    continue
            heading = re.match(r"^#{1,6}[ \t]+(.+?)(?:[ \t]+#+)?[ \t]*$",
                               s)
            if heading:
                text = take_pictures(heading.group(1).strip())
                if not head:
                    head = text
                elif text:
                    points.append(text)
            elif s and i + 1 < len(lines) and re.fullmatch(
                    r"={3,}[ \t]*", lines[i + 1].strip()):
                text = take_pictures(s)
                if not head:
                    head = text
                elif text:
                    points.append(text)
                i += 1
            elif re.match(r"^([-*_])(\s*\1){2,}$", s):
                pass  # a rule inside a slide is spacing, not a point
            elif (bullet := re.match(r"^(\s*)[-*+]\s+(.*)$", raw)):
                # FIX24-BACKEND: keep the task state (see
                # document_export._bullet_text).
                _task = re.match(
                    r"^(?:\[([ xX])\]\s+)?(.*)$", bullet.group(2))
                _rest = take_pictures(
                    _task.group(2) if _task else bullet.group(2))
                if _task and _task.group(1) is not None:
                    _rest = (f"[{'x' if _task.group(1) in 'xX' else ' '}] "
                             + _rest).strip()
                if _rest:
                    level = min(len(bullet.group(1).expandtabs(4)) // 2, 2)
                    points.append("  " * level + "• " + _rest)
            elif (quote := re.match(r"^\s{0,3}>[ \t]?(.*)$", raw)):
                text = take_pictures(quote.group(1).strip())
                if text:
                    points.append(text)
            elif s:
                text = take_pictures(s)
                if text:
                    points.append(text)
            i += 1
        if head or points or tables or note_lines or pictures:
            layout = ("title" if not slides and not points
                      and not tables and not pictures
                      else "title-points")
            blocks = layout_blocks(layout, head, "\n".join(points))
            if pictures and points:
                # Points shrink so the picture band below them
                # does not overlap (tables shrink further below).
                for block in blocks:
                    if block["kind"] == "text" and block["y"] == 26:
                        block["h"] = 18 if tables else 32
            for rows in tables:
                width = max(len(r) for r in rows)
                if width > MAX_TABLE_COLS:
                    raise SlideDeckError(
                        f"A slide table holds at most "
                        f"{MAX_TABLE_COLS} columns — split this "
                        "table across slides.")
                if any(len(cell) > MAX_CELL
                       for row in rows for cell in row):
                    raise SlideDeckError(
                        "A cell in this slide table is too long — "
                        "shorten it or split the table.")
                blocks.append({
                    "id": f"b{len(blocks) + 1}", "kind": "table",
                    "x": 6, "y": 46 if points else 26, "w": 88,
                    "h": 28 if pictures else 44,
                    "rows": [(row + [""] * width)[:width]
                             for row in rows],
                    "header": True, "size": 18})
            if pictures:
                if tables:
                    band_y, band_h = 76, 18
                elif points:
                    band_y, band_h = 60, 34
                else:
                    band_y, band_h = 26, 64
                cols = min(len(pictures),
                           max(1, math.ceil(math.sqrt(len(pictures)))))
                rows = math.ceil(len(pictures) / cols)
                cell_w = (88 - 2 * (cols - 1)) / cols
                cell_h = (band_h - 2 * (rows - 1)) / rows
                for index, (alt, src) in enumerate(pictures):
                    col, row = index % cols, index // cols
                    x = 6 + col * (cell_w + 2)
                    y = band_y + row * (cell_h + 2)
                    w, h = cell_w, cell_h
                    # Keep the picture's own shape inside its
                    # cell (percent of a 13.333x7.5in slide).
                    try:
                        import base64 as _b64  # noqa: PLC0415
                        import io as _io  # noqa: PLC0415

                        from PIL import Image as _Image  # noqa: PLC0415
                        raw = _b64.b64decode(src.split(",", 1)[1])
                        with _Image.open(_io.BytesIO(raw)) as image:
                            nat_w, nat_h = (image.size[0] / 96,
                                            image.size[1] / 96)
                        scale = min(cell_w / 100 * 13.333 / nat_w,
                                    cell_h / 100 * 7.5 / nat_h, 2.5)
                        w = nat_w * scale / 13.333 * 100
                        h = nat_h * scale / 7.5 * 100
                        x += (cell_w - w) / 2
                        y += (cell_h - h) / 2
                    except Exception:  # noqa: BLE001 — web/damaged: cell
                        pass
                    blocks.append({
                        "id": f"b{len(blocks) + 1}", "kind": "image",
                        "x": round(x, 2), "y": round(y, 2),
                        "w": round(w, 2), "h": round(h, 2),
                        "src": src, "alt": alt})
            notes = "\n".join(n for n in note_lines if n)
            if len(notes) > MAX_NOTES:
                raise SlideDeckError(
                    "The speaker notes on a slide in this deck are "
                    "too long — shorten them or split the slide.")
            slides.append({"id": f"s{len(slides) + 1}", "layout": layout,
                           "notes": notes, "blocks": blocks})
    if len(slides) > MAX_SLIDES:
        raise SlideDeckError(
            f"A presentation has at most {MAX_SLIDES} slides — "
            "split this deck and import again.")
    for slide in slides:
        for block in slide["blocks"]:
            if block["kind"] == "text" and len(block["text"]) > MAX_TEXT:
                raise SlideDeckError(
                    "A slide in this deck holds too much text for "
                    "one block — split it across slides.")
    if not slides:
        slides = [{"id": "s1", "layout": "title", "notes": "",
                   "blocks": layout_blocks("title")}]
    return {DECK_MARKER: DECK_VERSION, "theme": "paper", "slides": slides}


def deck_to_markdown(deck: dict) -> str:
    """Plain-text form for Markdown/Word/HTML/text exports."""
    out = []
    for slide in deck["slides"]:
        lines, first = [], True
        for block in slide["blocks"]:
            if block["kind"] == "text" and block.get("text", "").strip():
                for raw_line in block["text"].splitlines():
                    line = raw_line.strip()
                    if not line:
                        continue
                    if first and block.get("bold"):
                        lines.append(f"# {line}")
                        first = False
                    elif line.startswith("• "):
                        # Keep the nesting the editor shows: a
                        # child point stays a child (Round S-B).
                        indent = raw_line[:len(raw_line)
                                          - len(raw_line.lstrip())]
                        level = min(len(indent.expandtabs(4)) // 2, 2)
                        lines.append("  " * level + f"- {line[2:]}")
                    else:
                        lines.append(line)
            elif block["kind"] == "table":
                def cell(text):
                    return (str(text).replace("\\", "\\\\")
                            .replace("|", "\\|")
                            .replace("\r", " ").replace("\n", " "))
                rows = block["rows"]
                lines.append("| " + " | ".join(cell(c) for c in rows[0]) + " |")
                lines.append("|" + " --- |" * len(rows[0]))
                for row in rows[1:]:
                    lines.append("| " + " | ".join(cell(c) for c in row) + " |")
            elif block["kind"] == "image":
                # Alt text is user words, not markdown: brackets or
                # newlines in it must not inject links/images into
                # the exported file (P11-STRESS).
                alt = re.sub(r"[\[\]()\r\n]+", " ",
                             str(block.get("alt") or "Picture")).strip()
                # Round U-B: keep the picture itself. Exporters
                # now embed an embedded picture (Word/ODT/HTML)
                # and name it honestly where they cannot show
                # it, instead of "[Picture: alt]" everywhere.
                lines.append(f"![{alt or 'Picture'}]({block['src']})")
        if slide.get("notes", "").strip():
            # Quote every notes line, so a notes line that looks like
            # a slide separator or heading stays notes (P11-STRESS).
            notes = slide["notes"].strip().splitlines()
            lines.append(f"> Speaker notes: {notes[0]}")
            lines.extend(f"> {line}" for line in notes[1:])
        out.append("\n".join(lines) or "# Slide")
    return "\n\n---\n\n".join(out) + "\n"
