"""document_export.py — P9-EXIST: make real files from Sangam documents.

Provider-free, local only: a document / spreadsheet / slides artifact
becomes PDF, Word (.docx), Excel (.xlsx), PowerPoint (.pptx), HTML,
Markdown, text or CSV using libraries already in requirements
(python-docx, openpyxl, python-pptx) plus a small stdlib PDF writer.
Nothing is faked: unsupported formats and empty content are refused
with a plain message. PDF text uses a standard font, so characters
outside Latin-1 are replaced and that limit is stated in the result
note instead of silently mangling.
"""
from __future__ import annotations

import csv
import html as html_lib
import io
import re
from dataclasses import dataclass

FORMATS = ("pdf", "docx", "xlsx", "pptx", "html", "md", "txt", "csv")
_MEDIA = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "html": "text/html; charset=utf-8",
    "md": "text/markdown; charset=utf-8",
    "txt": "text/plain; charset=utf-8",
    "csv": "text/csv; charset=utf-8",
}
MAX_EXPORT_CHARS = 500_000


class DocumentExportError(ValueError):
    """Caller-actionable export failure (routes map to 422)."""


@dataclass
class ExportResult:
    data: bytes
    filename: str
    media_type: str
    note: str = ""


def _safe_name(title: str, ext: str) -> str:
    stem = "".join(c if (c.isascii() and c.isalnum()) or c in "-_" else "_"
                   for c in (title or "document").strip()[:80]).strip("_")
    return f"{stem or 'document'}.{ext}"


def _clean_inline(text: str) -> str:
    text = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"(\*\*|__)(.+?)\1", r"\2", text)
    text = re.sub(r"(\*|_)(.+?)\1", r"\2", text)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    return text.strip()


def _blocks(content: str) -> list[tuple[str, object]]:
    """Markdown-ish blocks: (heading|para|bullet|number|code|table|rule, payload)."""
    blocks: list[tuple[str, object]] = []
    lines = content.replace("\r\n", "\n").split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if stripped.startswith("```"):
            code = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code.append(lines[i]); i += 1
            i += 1
            blocks.append(("code", "\n".join(code)))
            continue
        if stripped.startswith("|") and i + 1 < len(lines) and re.match(r"^\|[\s:|-]+\|$", lines[i + 1].strip()):
            rows = [[_clean_inline(c) for c in stripped.strip("|").split("|")]]
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append([_clean_inline(c) for c in lines[i].strip().strip("|").split("|")])
                i += 1
            blocks.append(("table", rows))
            continue
        m = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if m:
            blocks.append((f"h{min(len(m.group(1)), 3)}", _clean_inline(m.group(2))))
        elif re.match(r"^([-*_])(\s*\1){2,}$", stripped):
            blocks.append(("rule", ""))
        elif re.match(r"^[-*+]\s+", stripped):
            blocks.append(("bullet", _clean_inline(re.sub(r"^[-*+]\s+(\[[ xX]\]\s+)?", "", stripped))))
        elif re.match(r"^\d+[.)]\s+", stripped):
            blocks.append(("number", _clean_inline(re.sub(r"^\d+[.)]\s+", "", stripped))))
        elif stripped:
            blocks.append(("para", _clean_inline(stripped.lstrip("> "))))
        i += 1
    return blocks


def _sheet_workbook(content: str, artifact_type: str):
    """P10-SHEET: parsed workbook when a sheet artifact holds one."""
    if artifact_type != "sheet":
        return None
    from .spreadsheet import is_workbook_content, parse_workbook
    return parse_workbook(content) if is_workbook_content(content) else None


def _rows(content: str, artifact_type: str) -> list[list[str]]:
    wb = _sheet_workbook(content, artifact_type)
    if wb is not None:
        # Computed, formatted values of the first sheet — never raw JSON.
        from .spreadsheet import evaluate_workbook, format_value, parse_ref
        sheet = wb["sheets"][0]
        if not sheet["cells"]:
            return [[""]]
        values = evaluate_workbook(wb)[0]
        max_row = max(parse_ref(r)[0] for r in sheet["cells"])
        max_col = max(parse_ref(r)[1] for r in sheet["cells"])
        from .spreadsheet import make_ref
        return [[format_value(values.get(make_ref(r, c)),
                               sheet["cells"].get(make_ref(r, c), {}).get("fmt", "general"))
                 for c in range(1, max_col + 1)] for r in range(1, max_row + 1)]
    if artifact_type == "sheet" or ("," in content and "|" not in content):
        try:
            rows = [r for r in csv.reader(io.StringIO(content)) if any(c.strip() for c in r)]
            if rows:
                return rows
        except csv.Error:
            pass
    for kind, payload in _blocks(content):
        if kind == "table":
            return payload  # type: ignore[return-value]
    return [[_clean_inline(l)] for l in content.splitlines() if l.strip()]


def _slides(content: str, title: str) -> list[tuple[str, list[str]]]:
    parts = re.split(r"(?m)^\s*(?:---|\*\*\*)\s*$", content)
    slides = []
    for part in parts:
        blocks = _blocks(part)
        head, bullets = "", []
        for kind, payload in blocks:
            if kind.startswith("h") and not head:
                head = str(payload)
            elif kind in ("bullet", "number", "para"):
                bullets.append(str(payload))
            elif kind == "table":
                bullets.extend(" · ".join(r) for r in payload)  # type: ignore[union-attr]
        if head or bullets:
            slides.append((head or title, bullets))
    return slides or [(title, [])]


def _to_pdf(title: str, content: str, artifact_type: str) -> tuple[bytes, str]:
    lines: list[tuple[int, str]] = []  # (font size, text)
    if artifact_type == "slides":
        for head, bullets in _slides(content, title):
            lines.append((20, head)); lines += [(12, f"• {b}") for b in bullets]; lines.append((12, ""))
    elif artifact_type == "sheet":
        lines.append((18, title))
        lines += [(11, "   ".join(r)) for r in _rows(content, artifact_type)]
    else:
        for kind, payload in _blocks(content):
            if kind == "table":
                lines += [(11, "   ".join(r)) for r in payload]  # type: ignore[union-attr]
            elif kind == "code":
                lines += [(10, l) for l in str(payload).splitlines()]
            elif kind == "bullet":
                lines.append((12, f"• {payload}"))
            elif kind == "number":
                lines.append((12, f"- {payload}"))
            elif kind == "rule":
                lines.append((12, ""))
            else:
                lines.append(({"h1": 20, "h2": 16, "h3": 14}.get(kind, 12), str(payload)))
    if not lines:
        lines = [(18, title)]
    replaced = 0
    pages: list[list[tuple[int, str]]] = [[]]
    y = 800
    for size, text in lines:
        for chunk in _wrap(text, max(20, int(95 * 12 / size))):
            if y < 60:
                pages.append([]); y = 800
            pages[-1].append((size, chunk, y)); y -= size + 6  # type: ignore[arg-type]
        y -= 4
    objects: list[bytes] = []
    def add(body: bytes) -> int:
        objects.append(body); return len(objects)
    font = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    page_ids = []
    for page in pages:
        stream = []
        for size, text, yy in page:  # type: ignore[misc]
            enc = text.encode("latin-1", "replace")
            replaced += enc.count(b"?") - text.count("?")
            esc = enc.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
            stream.append(b"BT /F1 %d Tf 48 %d Td (%s) Tj ET" % (size, yy, esc))
        data = b"\n".join(stream)
        content_id = add(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(data), data))
        page_ids.append(add(b"<< /Type /Page /Parent 0 0 R /MediaBox [0 0 595 842] "
                            b"/Contents %d 0 R /Resources << /Font << /F1 %d 0 R >> >> >>"
                            % (content_id, font)))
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
    note = ("Some characters are not in the PDF standard font and were replaced; "
            "export as Word or HTML to keep every script." if replaced > 0 else "")
    return bytes(out), note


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


def _to_docx(title: str, content: str, artifact_type: str) -> bytes:
    from docx import Document
    doc = Document()
    if artifact_type == "slides":
        for head, bullets in _slides(content, title):
            doc.add_heading(head, level=1)
            for b in bullets:
                doc.add_paragraph(b, style="List Bullet")
    elif artifact_type == "sheet":
        doc.add_heading(title, level=1)
        rows = _rows(content, artifact_type)
        table = doc.add_table(rows=0, cols=max(len(r) for r in rows))
        for r in rows:
            cells = table.add_row().cells
            for i, val in enumerate(r):
                cells[i].text = val
    else:
        for kind, payload in _blocks(content):
            if kind == "table":
                rows = payload  # type: ignore[assignment]
                table = doc.add_table(rows=0, cols=max(len(r) for r in rows))
                for r in rows:
                    cells = table.add_row().cells
                    for i, val in enumerate(r):
                        cells[i].text = val
            elif kind.startswith("h"):
                doc.add_heading(str(payload), level=int(kind[1]))
            elif kind == "bullet":
                doc.add_paragraph(str(payload), style="List Bullet")
            elif kind == "number":
                doc.add_paragraph(str(payload), style="List Number")
            elif kind == "code":
                doc.add_paragraph(str(payload), style="Intense Quote")
            elif kind == "para":
                doc.add_paragraph(str(payload))
    buf = io.BytesIO(); doc.save(buf); return buf.getvalue()


def _to_xlsx(title: str, content: str, artifact_type: str) -> bytes:
    wb = _sheet_workbook(content, artifact_type)
    if wb is not None:
        from .spreadsheet import export_xlsx
        return export_xlsx(wb)
    from openpyxl import Workbook
    wb = Workbook(); ws = wb.active; ws.title = (title or "Sheet")[:31] or "Sheet"
    for r in _rows(content, artifact_type):
        ws.append([_num(c) for c in r])
    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = min(
            48, max(10, max(len(str(c.value or "")) for c in col) + 2))
    buf = io.BytesIO(); wb.save(buf); return buf.getvalue()


def _num(value: str):
    try:
        return int(value)
    except ValueError:
        try:
            return float(value)
        except ValueError:
            return value


def _to_pptx(title: str, content: str, artifact_type: str) -> bytes:
    from pptx import Presentation
    prs = Presentation()
    layout = prs.slide_layouts[1]
    for head, bullets in _slides(content, title):
        slide = prs.slides.add_slide(layout)
        slide.shapes.title.text = head
        body = slide.placeholders[1].text_frame
        body.text = bullets[0] if bullets else ""
        for b in bullets[1:]:
            body.add_paragraph().text = b
    buf = io.BytesIO(); prs.save(buf); return buf.getvalue()


def _to_html(title: str, content: str, artifact_type: str) -> bytes:
    if artifact_type == "html":
        return content.encode()
    parts = []
    if artifact_type == "sheet":
        rows = _rows(content, artifact_type)
        parts.append("<table>" + "".join(
            "<tr>" + "".join(f"<td>{html_lib.escape(c)}</td>" for c in r) + "</tr>"
            for r in rows) + "</table>")
    elif artifact_type == "slides":
        for head, bullets in _slides(content, title):
            parts.append(f"<section><h2>{html_lib.escape(head)}</h2><ul>"
                         + "".join(f"<li>{html_lib.escape(b)}</li>" for b in bullets)
                         + "</ul></section>")
    else:
        for kind, payload in _blocks(content):
            if kind == "table":
                parts.append("<table>" + "".join(
                    "<tr>" + "".join(f"<td>{html_lib.escape(c)}</td>" for c in r) + "</tr>"
                    for r in payload) + "</table>")  # type: ignore[union-attr]
            elif kind.startswith("h"):
                parts.append(f"<{kind}>{html_lib.escape(str(payload))}</{kind}>")
            elif kind in ("bullet", "number"):
                parts.append(f"<li>{html_lib.escape(str(payload))}</li>")
            elif kind == "code":
                parts.append(f"<pre>{html_lib.escape(str(payload))}</pre>")
            elif kind == "para":
                parts.append(f"<p>{html_lib.escape(str(payload))}</p>")
    doc = ("<!DOCTYPE html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">"
           f"<title>{html_lib.escape(title)}</title>"
           "<style>body{font-family:system-ui,sans-serif;max-width:760px;margin:40px auto;"
           "padding:0 20px;line-height:1.6}table{border-collapse:collapse}"
           "td{border:1px solid #ccc;padding:6px 10px}</style></head><body>"
           + "\n".join(parts) + "</body></html>")
    return doc.encode()


def export_document(title: str, content: str, artifact_type: str,
                    fmt: str) -> ExportResult:
    fmt = (fmt or "").strip().lower().lstrip(".")
    if fmt not in FORMATS:
        raise DocumentExportError(
            f"Export format '{fmt}' is not supported. Choose one of: {', '.join(FORMATS)}.")
    if not (content or "").strip():
        raise DocumentExportError("There is nothing to export yet — write something first.")
    if len(content) > MAX_EXPORT_CHARS:
        raise DocumentExportError("This document is too large to export in one file.")
    title = (title or "Untitled").strip() or "Untitled"
    note = ""
    if fmt == "pdf":
        data, note = _to_pdf(title, content, artifact_type)
    elif fmt == "docx":
        data = _to_docx(title, content, artifact_type)
    elif fmt == "xlsx":
        data = _to_xlsx(title, content, artifact_type)
    elif fmt == "pptx":
        data = _to_pptx(title, content, artifact_type)
    elif fmt == "html":
        data = _to_html(title, content, artifact_type)
    elif fmt == "csv":
        wb = _sheet_workbook(content, artifact_type)
        if wb is not None:
            from .spreadsheet import export_csv
            data = export_csv(wb)
        else:
            buf = io.StringIO(); csv.writer(buf).writerows(_rows(content, artifact_type))
            data = buf.getvalue().encode()
    elif fmt == "txt":
        if artifact_type == "sheet":
            data = "\n".join("  ".join(r) for r in _rows(content, artifact_type)).encode()
        else:
            data = "\n".join(
                "  ".join(r) if k == "table" else str(p)
                for k, p in _blocks(content) for r in ([p] if k != "table" else p)  # type: ignore[union-attr]
            ).encode()
    else:  # md
        if _sheet_workbook(content, artifact_type) is not None:
            rows = _rows(content, artifact_type)
            head = "| " + " | ".join(rows[0]) + " |"
            sep = "|" + "---|" * len(rows[0])
            body = ["| " + " | ".join(r) + " |" for r in rows[1:]]
            data = ("\n".join([head, sep] + body) + "\n").encode()
        else:
            data = content.encode()
    return ExportResult(data=data, filename=_safe_name(title, fmt),
                        media_type=_MEDIA[fmt], note=note)
