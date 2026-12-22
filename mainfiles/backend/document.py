"""
document.py — extracts plain text from every file type the frontend
accepts, so extracted content can be prepended to a chat request.
Nothing here calls an LLM; it only turns files into text.
"""
# OPT-3 (D-OPT3-1): the per-format libraries below (pandas, openpyxl,
# python-docx, python-pptx, pypdf, pytesseract/Pillow) are imported
# lazily, NOT at module top level — together they cost ~1.5–2 s of
# startup (pandas 0.75 s, openpyxl 0.41 s, pytesseract 0.54 s
# standalone) and are only needed when a file of that type is actually
# extracted. The names the tests (and only the tests) patch at module
# level — PdfReader, PdfReadError, DocxDocument, Presentation, Image,
# pytesseract, OCR_AVAILABLE — are resolved on first access through
# the module __getattr__ below, so `patch("backend.document.PdfReader")`
# keeps working exactly as it did when the imports were eager, and
# `import backend.document` still never imports the heavy libs. The
# extractors reference those module globals (never a function-local
# import of a patchable name), and resolve them in their own
# try/except ImportError so a failed lazy import still degrades to
# "[Could not extract...]" instead of surfacing a NameError from an
# except clause. pandas/openpyxl are not patched anywhere, so they
# stay plain function-local imports. Precedent:
# document_capability.py:140 already imports docx function-level.
import importlib
import re
import zipfile
from pathlib import Path

# name -> (module, attribute); attribute None means the module itself.
_LAZY_NAMES = {
    "PdfReader": ("pypdf", "PdfReader"),
    "PdfReadError": ("pypdf.errors", "PdfReadError"),
    "DocxDocument": ("docx", "Document"),
    "Presentation": ("pptx", "Presentation"),
    "Image": ("PIL.Image", None),  # the module itself, NOT PIL.Image.Image: pre-OPT-3 `from PIL import Image` bound the module, and the tests call Image.open(...)
    "pytesseract": ("pytesseract", None),
    "pd": ("pandas", None),
    "openpyxl": ("openpyxl", None),
}


def __getattr__(name: str):
    """Lazily resolve the per-format library names (PEP 562).

    Keeps `import backend.document` cheap while preserving the
    module's pre-OPT-3 patchable surface for the tests.
    """
    if name == "OCR_AVAILABLE":
        return _ocr_available()
    target = _LAZY_NAMES.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attr = target
    module = importlib.import_module(module_name)
    return getattr(module, attr) if attr is not None else module


def _lazy(name: str):
    """Return a lazily-imported module global, honouring a patched value.

    Bare global lookups inside functions do NOT consult module
    __getattr__ (they raise NameError), so the extractors resolve
    patchable names through this helper instead of naming them
    directly: a value patched in as ``backend.document.<name>`` lands
    in the module __dict__ and wins; otherwise __getattr__ imports
    the real object on first use and it is cached in __dict__.
    """
    if name in globals():
        return globals()[name]
    value = __getattr__(name)
    globals()[name] = value
    return value


# OPT-3 (D-OPT3-1): OCR availability is resolved lazily (see
# _ocr_available) so importing this module never imports pytesseract.
# Mutable cell (not a `global` write) holding the cached detection.
_OCR_STATE: dict[str, bool | None] = {"available": None}


def _ocr_available() -> bool:
    """Whether the optional OCR libs (pytesseract + Pillow) import.

    A value patched in as ``backend.document.OCR_AVAILABLE`` (the
    tests do this) lands in the module __dict__ and wins over
    re-detection; otherwise the result is detected once and cached.
    """
    if "OCR_AVAILABLE" in globals():
        return bool(globals()["OCR_AVAILABLE"])
    if _OCR_STATE["available"] is None:
        try:
            import pytesseract  # noqa: F401
            from PIL import Image  # noqa: F401
            _OCR_STATE["available"] = True
        except ImportError:  # noqa: BLE001 — graceful degradation
            _OCR_STATE["available"] = False
    return _OCR_STATE["available"]

# Plain-text / source-code formats: read as-is, no library needed.
PLAIN_TEXT_EXTENSIONS = {
    "txt", "json", "html", "xml", "py", "java", "js", "c", "cpp",
    "cs", "go", "rs", "php", "sql", "r", "md",
}

# Image formats supported by Pillow + tesseract
IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "tiff", "tif", "bmp", "webp", "gif"}

# Maximum number of pages to OCR in a scanned PDF (safety limit)
MAX_OCR_PAGES = 10

# Maximum file size to attempt OCR on (MB) — prevents OOM on huge scans
MAX_OCR_FILE_SIZE_MB = 50

# P12-STRESS: extraction bounds. Uploads cap at 25 MB on the wire, but
# Office files are zip archives — a 1 MB .docx can declare gigabytes of
# XML — and extracted text is stored in the DB and chunked/embedded for
# RAG, so unbounded extraction is a weak-laptop hang/OOM and a huge DB
# row. Past these bounds extraction refuses (zip bombs) or truncates
# with an honest note in the text itself, never silently.
MAX_EXTRACTED_CHARS = 2_000_000
MAX_ZIP_UNCOMPRESSED_BYTES = 64 * 1024 * 1024
MAX_ZIP_MEMBERS = 2000
MAX_PDF_PAGES = 1000
MAX_XLSX_SHEETS = 50
MAX_XLSX_COLS = 256
MAX_OCR_PIXELS = 64_000_000
_TRUNCATED_NOTE = ("\n\n[Extracted text truncated at "
                   f"{MAX_EXTRACTED_CHARS:,} characters — the rest of the "
                   "file was not indexed. Split the file to index it all.]")


def _cap_text(text: str) -> str:
    if len(text) <= MAX_EXTRACTED_CHARS:
        return text
    return text[:MAX_EXTRACTED_CHARS] + _TRUNCATED_NOTE


# P19-OFFICE: tables keep their row structure as Markdown wherever the
# source has rows (Word/PowerPoint tables, aligned PDF columns), so a
# reader — person or model — can tell which value belongs to which
# heading instead of getting one cell per line in file order.
def _md_table(rows: list[list[str]]) -> str:
    cleaned = [[str(cell).replace("|", "\\|").replace("\n", " ").strip()
                for cell in row] for row in rows if row]
    if not cleaned:
        return ""
    width = max(len(row) for row in cleaned)
    cleaned = [row + [""] * (width - len(row)) for row in cleaned]
    if len(cleaned) == 1:
        return " | ".join(cleaned[0])
    lines = ["| " + " | ".join(cleaned[0]) + " |",
             "| " + " | ".join("---" for _ in range(width)) + " |"]
    lines += ["| " + " | ".join(row) + " |" for row in cleaned[1:]]
    return "\n".join(lines)


_PDF_CELL_SPLIT = re.compile(r"\t| {2,}")


def _pdf_table_candidate(line: str):
    """(cells, column starts) when a PDF text line looks like a table
    row: 2-12 short cells separated by tabs / runs of spaces."""
    if len(line) > 200 or not line.strip():
        return None
    cells, starts, pos = [], [], 0
    for part in _PDF_CELL_SPLIT.split(line.strip()):
        cell = part.strip()
        if not cell or len(cell) > 60:
            return None
        starts.append(line.find(cell, pos))
        pos = starts[-1] + len(cell)
        cells.append(cell)
    if not 2 <= len(cells) <= 12:
        return None
    return cells, starts


def _reconstruct_pdf_tables(text: str) -> str:
    """P19-OFFICE: rebuild aligned PDF table rows as a Markdown table.

    Only on strong evidence — at least three consecutive lines with the
    same number of short cells whose columns start at (nearly) the same
    offsets — so ordinary prose, which wraps at single spaces, is never
    turned into a table. Anything weaker stays exactly as extracted.
    """
    lines = text.split("\n")
    out: list[str] = []
    i = 0
    while i < len(lines):
        first = _pdf_table_candidate(lines[i])
        if first is None:
            out.append(lines[i])
            i += 1
            continue
        rows, j = [first], i + 1
        while j < len(lines):
            cand = _pdf_table_candidate(lines[j])
            if (cand is None or len(cand[0]) != len(first[0])
                    or any(abs(a - b) > 6
                           for a, b in zip(cand[1][1:], first[1][1:],
                                           strict=True))):
                break
            rows.append(cand)
            j += 1
        if len(rows) >= 3:
            out.append(_md_table([cells for cells, _ in rows]))
            i = j
        else:
            out.append(lines[i])
            i += 1
    return "\n".join(out)


def _zip_guard(path: Path, extension: str) -> str | None:
    """Refusal message when a zip-based Office file expands past
    the budget. The central directory is checked first (cheap),
    then actual inflation is stream-validated (FIX13-SEC: the
    declared sizes are attacker-controlled — a lying header
    inflated 200 MB inside the parser before its CRC check)."""
    try:
        with zipfile.ZipFile(path) as archive:
            infos = archive.infolist()
            total = sum(info.file_size for info in infos)
            if len(infos) <= MAX_ZIP_MEMBERS \
                    and total <= MAX_ZIP_UNCOMPRESSED_BYTES:
                from .zip_safety import (
                    ZipSafetyError,
                    validate_actual_uncompressed,
                )

                try:
                    validate_actual_uncompressed(
                        archive, MAX_ZIP_UNCOMPRESSED_BYTES,
                        MAX_ZIP_MEMBERS)
                    return None
                except ZipSafetyError:
                    total = MAX_ZIP_UNCOMPRESSED_BYTES + 1
    except (OSError, zipfile.BadZipFile):
        return None  # the format parser reports the corruption itself
    return (f"[This {extension} file is too large to extract safely: "
            f"it expands to {total / (1024 * 1024):.0f} MB across "
            f"{len(infos):,} parts (limit "
            f"{MAX_ZIP_UNCOMPRESSED_BYTES // (1024 * 1024)} MB / "
            f"{MAX_ZIP_MEMBERS:,} parts). Split it and try again.]")


def extract_text(path: Path, extension: str) -> str:
    """Dispatches to the right extractor for `extension`.
    Returns an empty string (rather than raising) for anything unexpected,
    so a bad file never takes down a chat request — the caller can decide
    how to warn the user."""
    extension = extension.lower().lstrip(".")

    try:
        if extension in ("docx", "pptx", "xlsx", "odt", "ods", "odp"):
            refusal = _zip_guard(path, extension)
            if refusal:
                return refusal
        if extension in ("html", "htm"):
            return _cap_text(_extract_html(path))
        if extension in PLAIN_TEXT_EXTENSIONS:
            return _extract_plain_text(path)
        if extension == "pdf":
            return _cap_text(_extract_pdf(path))
        if extension == "docx":
            return _cap_text(_extract_docx(path))
        if extension in ("csv", "tsv"):
            return _cap_text(_extract_csv(path, extension))
        if extension == "xlsx":
            return _cap_text(_extract_xlsx(path))
        if extension == "pptx":
            return _cap_text(_extract_pptx(path))
        if extension in ("odt", "ods", "odp"):
            return _cap_text(_extract_odf(path, extension))
        if extension in IMAGE_EXTENSIONS:
            return _extract_image_ocr(path)
    except Exception as exc:  # noqa: BLE001 — surfaced to the caller as empty text + logged
        return f"[Could not extract text from this {extension} file: {exc}]"

    return ""


def _extract_plain_text(path: Path) -> str:
    # Bounded read: a multi-GB text file on disk (kb_sync) must not be
    # loaded whole just to keep the first MAX_EXTRACTED_CHARS. The
    # byte bound is 2x the char cap so a UTF-16 file (Windows
    # Notepad's "Unicode" save) still yields a full cap of text.
    # P24-EXTRACT-RAG: decode with the shared decoder instead of
    # utf-8/errors="ignore", which silently deleted every cp1252
    # smart quote and accented letter from an older Windows file
    # ("café" indexed as "caf") and turned UTF-16 into NUL soup.
    from .ingest_url import decode_body  # noqa: PLC0415 — avoid cycle

    with path.open("rb") as fh:
        body = fh.read(2 * (MAX_EXTRACTED_CHARS + 1) + 4)
    return _cap_text(decode_body(body))


# SWARM-E: an uploaded .html page (a saved web page, an exported
# report) reached the chat as raw markup — tags, CSS and script
# text included — while every other document type arrived as
# readable text. Read it as the page reads: headings, paragraphs,
# list items and table rows on their own lines, script/style/
# head dropped, entities unescaped. XML stays raw (it is data).
_HTML_SKIP_TAGS = {"script", "style", "head", "noscript",
                   "svg", "iframe", "object", "embed"}
_HTML_BLOCK_TAGS = {"p", "div", "section", "article", "header",
                    "footer", "main", "nav", "aside", "figure",
                    "figcaption", "blockquote", "pre", "table",
                    "ul", "ol", "dl", "form", "fieldset",
                    "h1", "h2", "h3", "h4", "h5", "h6"}


def _extract_html(path: Path) -> str:
    from html.parser import HTMLParser  # noqa: PLC0415

    from .ingest_url import decode_body  # noqa: PLC0415 — avoid cycle

    with path.open("rb") as fh:
        body = fh.read(2 * (MAX_EXTRACTED_CHARS + 1) + 4)
    markup = decode_body(body)

    class _Reader(HTMLParser):
        def __init__(self) -> None:
            super().__init__(convert_charrefs=True)
            self.parts: list[str] = []
            self.skip_depth = 0
            self.in_title = False

        def handle_starttag(self, tag, _attrs):
            if tag == "title":
                # The page title is the document's name; keep it
                # even though the rest of <head> is dropped.
                self.in_title = True
                self.parts.append("\n")
            elif tag in _HTML_SKIP_TAGS:
                self.skip_depth += 1
            elif not self.skip_depth and (
                    tag in _HTML_BLOCK_TAGS
                    or tag in ("br", "li", "tr")):
                self.parts.append("\n")
            elif not self.skip_depth and tag in ("td", "th"):
                self.parts.append("  ")

        def handle_endtag(self, tag):
            if tag == "title":
                self.in_title = False
                self.parts.append("\n")
            elif tag in _HTML_SKIP_TAGS and self.skip_depth:
                self.skip_depth -= 1
            elif not self.skip_depth and tag in _HTML_BLOCK_TAGS:
                self.parts.append("\n")

        def handle_data(self, data):
            if (self.in_title or not self.skip_depth) \
                    and data.strip():
                self.parts.append(data.strip() + " ")

    reader = _Reader()
    reader.feed(markup)
    lines = [" ".join(line.split())
             for line in "".join(reader.parts).splitlines()]
    return "\n".join(line for line in lines if line)


def _extract_pdf(path: Path) -> str:
    """Extract text from PDF. Falls back to OCR for scanned/image-only PDFs."""
    # OPT-3: PdfReader/PdfReadError are module globals resolved lazily
    # via __getattr__ (patchable by the tests); resolve them up front so
    # a failed import degrades gracefully instead of raising NameError
    # from the except clause below.
    try:
        reader_cls, pdf_err = _lazy("PdfReader"), _lazy("PdfReadError")
    except ImportError as exc:
        return f"[Could not extract text from this PDF file: {exc}]"

    try:
        reader = reader_cls(str(path))
        pages = reader.pages
        text_pages = []
        total = 0
        for page in pages[:MAX_PDF_PAGES]:
            text = _reconstruct_pdf_tables(page.extract_text() or "")
            text_pages.append(text)
            total += len(text)
            if total > MAX_EXTRACTED_CHARS:
                break
        extracted = "\n\n".join(text_pages)
        if len(pages) > MAX_PDF_PAGES:
            extracted += (f"\n\n[PDF has {len(pages):,} pages; only the "
                          f"first {MAX_PDF_PAGES:,} were extracted.]")

        # If the extracted text is nearly empty, the PDF is likely scanned — try OCR
        if len(extracted.strip()) < 100 and _ocr_available():
            ocr_text = _extract_pdf_ocr(path)
            if ocr_text and len(ocr_text.strip()) > len(extracted.strip()):
                return f"[OCR extracted from scanned PDF]\n\n{ocr_text}"

        return extracted
    except pdf_err as exc:
        # Password-protected or corrupt PDF
        if "password" in str(exc).lower():
            return "[Password-protected PDF — please provide an unprotected copy]"
        # Try OCR as last resort for corrupt PDFs that might be scanned images
        if _ocr_available():
            try:
                ocr_text = _extract_pdf_ocr(path)
                if ocr_text:
                    return f"[OCR extracted from PDF (could not parse normally): {exc}]\n\n{ocr_text}"
            except Exception:  # noqa: BLE001
                pass
        return f"[Could not read PDF: {exc}]"
    except Exception as exc:  # noqa: BLE001
        return f"[Could not extract text from this PDF file: {exc}]"


def _extract_pdf_ocr(path: Path) -> str:
    """Extract text from PDF using OCR (for scanned documents).
    Requires system tesseract binary and pytesseract + Pillow."""
    if not _ocr_available():
        return ""

    # OPT-3: module globals resolved lazily via __getattr__ (patchable);
    # resolve up front so a failed import degrades gracefully.
    try:
        reader_cls, tesseract = _lazy("PdfReader"), _lazy("pytesseract")
    except ImportError as exc:
        return f"[Could not extract text from this PDF file: {exc}]"

    # Safety check on file size
    size_mb = path.stat().st_size / (1024 * 1024)
    if size_mb > MAX_OCR_FILE_SIZE_MB:
        return f"[PDF too large for OCR ({size_mb:.1f} MB > {MAX_OCR_FILE_SIZE_MB} MB limit)]"

    # Try importing pdf2image (optional)
    try:
        from pdf2image import convert_from_path
    except ImportError:
        return ("[This scanned PDF could not be read: reading "
                "scanned pages is not set up on this Sangam "
                "yet. Try a PDF with selectable text, or "
                "finish the scanned-page setup, then try "
                "again.]")

    # Convert limited number of pages to images for OCR
    images = convert_from_path(
        str(path),
        first_page=1,
        last_page=min(len(reader_cls(str(path)).pages), MAX_OCR_PAGES),
        dpi=200,
    )

    texts = []
    for i, image in enumerate(images, start=1):
        try:
            text = tesseract.image_to_string(image)
            if text.strip():
                texts.append(f"--- Page {i} (OCR) ---\n{text}")
        except Exception:  # noqa: BLE001
            continue

    return "\n\n".join(texts)


def _docx_table_rows(table) -> list[list[str]]:
    rows = []
    for row in table.rows:
        cells, seen = [], set()
        for cell in row.cells:
            # A merged cell is repeated by python-docx for every grid
            # position it spans; the shared _tc identifies the repeat.
            marker = id(getattr(cell, "_tc", cell))
            if marker in seen:
                continue
            seen.add(marker)
            text = cell.text if isinstance(cell.text, str) else ""
            # P20-OFFICE: a text box anchored in a cell is cell content.
            for box in _docx_textboxes(getattr(cell, "_tc", None)):
                text = f"{text} {box}".strip()
            nested = getattr(cell, "tables", None)
            if isinstance(nested, list):
                for sub in nested:
                    for sub_row in _docx_table_rows(sub):
                        text += " / " + " | ".join(sub_row)
            cells.append(text.strip())
        if any(cells):
            rows.append(cells)
    return rows


def _docx_part_text(part) -> list[str]:
    """Paragraph + table text of a header/footer part, in order."""
    texts = []
    paragraphs = getattr(part, "paragraphs", None)
    if isinstance(paragraphs, list):
        texts += [p.text.strip() for p in paragraphs
                  if isinstance(getattr(p, "text", None), str)
                  and p.text.strip()]
    tables = getattr(part, "tables", None)
    if isinstance(tables, list):
        for table in tables:
            rendered = _md_table(_docx_table_rows(table))
            if rendered:
                texts.append(rendered)
    # P20-OFFICE: text boxes in a header/footer are header/footer text.
    for box in _docx_textboxes(getattr(part, "_element", None)):
        if box not in texts:
            texts.append(box)
    return texts


def _docx_textboxes(element) -> list[str]:
    """Text-box text under an XML element (P20-OFFICE).

    Word writes each text box twice — the DrawingML original inside
    ``mc:Choice`` and a VML twin inside ``mc:Fallback`` — so the
    fallback subtree is skipped or every callout would read twice.
    Guarded by tag type so mocked documents stay on their old paths.
    """
    boxes: list[str] = []

    def walk(node, depth: int = 0) -> None:
        if depth > 40 or not isinstance(getattr(node, "tag", None), str):
            return
        local = node.tag.rsplit("}", 1)[-1]
        if local == "Fallback":
            return
        if local == "txbxContent":
            paras = []
            for para in node.iter():
                if not isinstance(getattr(para, "tag", None), str) \
                        or para.tag.rsplit("}", 1)[-1] != "p":
                    continue
                text = "".join(
                    child.text or "" for child in para.iter()
                    if isinstance(getattr(child, "tag", None), str)
                    and child.tag.rsplit("}", 1)[-1] == "t").strip()
                if text:
                    paras.append(text)
            if paras:
                boxes.append("\n".join(paras))
            return  # a nested box inside this one is already included
        for child in node:
            walk(child, depth + 1)

    walk(element)
    return boxes


def _docx_zip_notes(path: Path, member: str, item: str) -> list[dict]:
    """Entries of word/footnotes.xml / endnotes.xml / comments.xml.

    Read from the zip directly (bounded by the caller's zip guard):
    a part the package relationships forgot is still the person's
    notes, and this needs no new dependency. Separator pseudo-notes
    are skipped; comments keep their author and date.
    """
    try:

        with zipfile.ZipFile(path) as archive:
            if member not in archive.namelist():
                return []
            from .zip_safety import read_member_capped

            blob = read_member_capped(
                archive, member, MAX_ZIP_UNCOMPRESSED_BYTES)
        from .xml_safety import parse_xml_no_entities  # noqa: PLC0415

        root = parse_xml_no_entities(blob)
        entries = []
        for node in root:
            if node.tag.rsplit("}", 1)[-1] != item:
                continue
            attrs = {key.rsplit("}", 1)[-1]: value
                     for key, value in node.attrib.items()}
            if attrs.get("type") in ("separator", "continuationSeparator",
                                     "continuationNotice"):
                continue
            paras = []
            for para in node.iter():
                if para.tag.rsplit("}", 1)[-1] != "p":
                    continue
                text = "".join(
                    child.text or "" for child in para.iter()
                    if child.tag.rsplit("}", 1)[-1] == "t").strip()
                if text:
                    paras.append(text)
            if paras:
                entries.append({"text": "\n".join(paras),
                                "author": attrs.get("author", ""),
                                "date": attrs.get("date", "")})
        return entries
    except Exception:  # noqa: BLE001 — notes are best-effort, body is not
        return []


def _docx_footnotes(doc) -> list[str]:
    """Real Word footnotes (word/footnotes.xml) — Sangam's own DOCX
    export writes them, so bringing the file back must keep them."""
    try:

        notes = []
        for part in doc.part.package.iter_parts():
            if str(getattr(part, "partname", "")) != "/word/footnotes.xml":
                continue
            from .xml_safety import parse_xml_no_entities  # noqa: PLC0415

            root = parse_xml_no_entities(part.blob)
            for note in root:
                kind = note.get(
                    "{http://schemas.openxmlformats.org/wordprocessingml"
                    "/2006/main}type")
                if kind in ("separator", "continuationSeparator",
                            "continuationNotice"):
                    continue
                text = "".join(
                    node.text or "" for node in note.iter()
                    if node.tag.endswith("}t")).strip()
                if text:
                    notes.append(text)
        return notes
    except Exception:  # noqa: BLE001 — footnotes are best-effort, body is not
        return []


def _docx_headers_footers(doc) -> tuple[list[str], list[str]]:
    headers: list[str] = []
    footers: list[str] = []
    try:
        sections = list(getattr(doc, "sections", None) or [])
    except TypeError:
        sections = []
    for section in sections:
        for part, bucket in ((getattr(section, "header", None), headers),
                             (getattr(section, "footer", None), footers)):
            if part is None or getattr(
                    part, "is_linked_to_previous", False) is True:
                continue
            for text in _docx_part_text(part):
                if text not in bucket:
                    bucket.append(text)
    return headers, footers


def _extract_docx(path: Path) -> str:  # noqa: PLR0912 — header/body/footer/notes in reading order
    # OPT-3: DocxDocument is a module global resolved lazily via
    # __getattr__ (patchable); resolve it up front so a failed import
    # degrades gracefully.
    try:
        doc_cls = _lazy("DocxDocument")
    except ImportError as exc:
        return f"[Could not extract text from this DOCX file: {exc}]"
    try:
        doc = doc_cls(str(path))
        texts: list[str] = []
        total = 0

        def add(text: str) -> bool:
            nonlocal total
            if text and text.strip():
                texts.append(text.strip())
                total += len(text)
            return total <= MAX_EXTRACTED_CHARS

        # P19-OFFICE: headers/footers carry the title/date/page note a
        # reader expects; linked sections repeat the previous one, and
        # identical repeats across sections are kept once.
        headers, footers = _docx_headers_footers(doc)
        for text in headers:
            add(text)

        # Body in document order: a table stays between the paragraphs
        # around it (previously every table was moved to the end and
        # flattened one cell per line).
        body = getattr(getattr(doc, "element", None), "body", None)
        children = list(body) if body is not None else []
        ordered = [c for c in children
                   if isinstance(getattr(c, "tag", None), str)
                   and c.tag.rsplit("}", 1)[-1] in ("p", "tbl")]
        if ordered:
            from docx.table import Table  # noqa: PLC0415 — lazy per OPT-3
            from docx.text.paragraph import Paragraph  # noqa: PLC0415

            for child in ordered:
                if child.tag.endswith("}p"):
                    keep = add(Paragraph(child, doc).text)
                    # P20-OFFICE: a text box anchored at this paragraph
                    # follows it, once (fallback twin skipped).
                    for box in _docx_textboxes(child):
                        keep = add(box) and keep
                else:
                    keep = add(_md_table(
                        _docx_table_rows(Table(child, doc))))
                if not keep:
                    return "\n".join(texts)
        else:  # unusual/mocked document shape: paragraphs, then tables
            for paragraph in doc.paragraphs:
                if isinstance(getattr(paragraph, "text", None), str) \
                        and not add(paragraph.text):
                    return "\n".join(texts)
                for box in _docx_textboxes(getattr(paragraph, "_p", None)):
                    if not add(box):
                        return "\n".join(texts)
            for table in doc.tables:
                if not add(_md_table(_docx_table_rows(table))):
                    return "\n".join(texts)

        for text in footers:
            add(text)
        notes = _docx_footnotes(doc) or [
            entry["text"] for entry in _docx_zip_notes(
                path, "word/footnotes.xml", "footnote")]
        if notes:
            add("Notes\n" + "\n".join(
                f"{i}. {note}" for i, note in enumerate(notes, 1)))
        # P20-OFFICE: endnotes and comments are part of the document a
        # reviewer wrote — labelled, so they are never mistaken for
        # body text, and never silently dropped.
        endnotes = _docx_zip_notes(path, "word/endnotes.xml", "endnote")
        if endnotes:
            add("Endnotes\n" + "\n".join(
                f"{i}. {entry['text']}"
                for i, entry in enumerate(endnotes, 1)))
        comments = _docx_zip_notes(path, "word/comments.xml", "comment")
        if comments:
            lines = []
            for entry in comments:
                who = entry["author"] or "Unknown"
                when = f" ({entry['date'][:10]})" if entry["date"] else ""
                lines.append(f"- {who}{when}: {entry['text']}")
            add("Comments\n" + "\n".join(lines))
        return "\n".join(texts)
    except Exception as exc:  # noqa: BLE001
        # surfaced to caller
        return f"[Could not extract text from this DOCX file: {exc}]"


def _csv_shape(path: Path, extension: str) -> tuple[str, str]:
    """(delimiter, encoding) sniffed from a bounded head of the file.

    Excel in many locales writes semicolon CSV, exports write TSV/pipe,
    and older Windows files are cp1252 — all three used to come in as
    one mangled column or a decode error (P19-OFFICE).
    """
    with path.open("rb") as fh:
        sample = fh.read(65_536)
    if sample.startswith((b"\xff\xfe", b"\xfe\xff")):
        # Excel's "Unicode text" save (P23-OFFICE).
        text = sample.decode("utf-16", errors="replace")
        lines = [line for line in text.splitlines() if line.strip()][:5]
        best, best_score = ",", (0, 0)
        for delimiter in (",", ";", "\t", "|"):
            counts = [line.count(delimiter) for line in lines]
            if counts and min(counts) > 0:
                score = (min(counts), -(max(counts) - min(counts)))
                if score > best_score:
                    best, best_score = delimiter, score
        return ("\t" if extension == "tsv" else best), "utf-16"
    encoding = "utf-8-sig"
    try:
        # Trim a possibly split multi-byte character at the cut.
        sample[:len(sample) - 4 if len(sample) == 65_536 else len(sample)] \
            .decode("utf-8-sig")
    except UnicodeDecodeError:
        encoding = "cp1252"
    if extension == "tsv":
        return "\t", encoding
    text = sample.decode(encoding, errors="replace")
    lines = [line for line in text.splitlines() if line.strip()][:5]
    best, best_score = ",", (0, 0)
    for delimiter in (",", ";", "\t", "|"):
        counts = [line.count(delimiter) for line in lines]
        if counts and min(counts) > 0:
            score = (min(counts), -(max(counts) - min(counts)))
            if score > best_score:
                best, best_score = delimiter, score
    return best, encoding


def _extract_csv(path: Path, extension: str = "csv") -> str:
    # OPT-3: pandas is resolved lazily via _lazy (the tests patch
    # backend.document.pd.read_csv); resolved in its own try so a
    # failed import degrades gracefully instead of raising NameError
    # from the except clauses below.
    try:
        pd = _lazy("pd")
    except ImportError as exc:
        return f"[Could not extract text from this CSV file: {exc}]"
    try:
        delimiter, encoding = _csv_shape(path, extension)
        # dtype=str + keep_default_na=False: values stay as written —
        # a code "00123" is not 123 and a name "NA" is not missing.
        # One row past the window tells us honestly that there is more.
        try:
            df = pd.read_csv(path, sep=delimiter, engine="python",
                             dtype=str, keep_default_na=False, nrows=201,
                             encoding=encoding)
        except UnicodeDecodeError:
            df = pd.read_csv(path, sep=delimiter, engine="python",
                             dtype=str, keep_default_na=False, nrows=201,
                             encoding="cp1252")
        notes = []
        if len(df) > 200:
            notes.append("[CSV has more rows; only the first 200 "
                         "were extracted.]")
            df = df.head(200)
        if len(df.columns) > MAX_XLSX_COLS:
            notes.append(f"[CSV has {len(df.columns):,} columns; only "
                         f"the first {MAX_XLSX_COLS} were extracted.]")
            df = df.iloc[:, :MAX_XLSX_COLS]
        body = df.fillna("").to_string(index=False, max_rows=200)
        return "\n".join([body, *notes]) if notes else body
    except pd.errors.EmptyDataError:
        return "[CSV file is empty]"
    except pd.errors.ParserError as exc:
        return f"[Could not parse CSV: {exc}]"
    except Exception as exc:  # noqa: BLE001
        return f"[Could not extract text from this CSV file: {exc}]"


def _xlsx_has_formulas(path: Path) -> bool:
    """Whether any sheet XML carries a formula (cheap zip scan, so the
    second workbook load below only happens for files that need it)."""
    try:
        with zipfile.ZipFile(path) as archive:
            for name in archive.namelist():
                if not (name.startswith("xl/worksheets/")
                        and name.endswith(".xml")):
                    continue
                with archive.open(name) as fh:
                    while chunk := fh.read(262_144):
                        if b"<f>" in chunk or b"<f " in chunk:
                            return True
    except Exception:  # noqa: BLE001 — mocked/corrupt: parser reports it
        return False
    return False


def _extract_xlsx(path: Path) -> str:  # noqa: PLR0912 — cached + formula passes
    # OPT-3: openpyxl is resolved lazily via _lazy (the tests patch
    # backend.document.openpyxl.load_workbook).
    try:
        openpyxl = _lazy("openpyxl")
    except ImportError as exc:
        return f"[Could not extract text from this XLSX file: {exc}]"
    try:
        wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
        sheets = wb.worksheets
        # (title, rows, max_row, max_col) per sheet, kept so uncached
        # formula cells can be filled in below before rendering.
        collected = []
        for sheet in sheets[:MAX_XLSX_SHEETS]:
            max_col = sheet.max_column if isinstance(
                sheet.max_column, int) else 1
            max_row = sheet.max_row if isinstance(sheet.max_row, int) else 0
            # P19-OFFICE: read only the sheet's real width — forcing
            # 256 columns padded every row with ~250 empty fields.
            rows = [["" if v is None else str(v) for v in row]
                    for row in sheet.iter_rows(
                        values_only=True, max_row=200,
                        max_col=max(1, min(max_col, MAX_XLSX_COLS)))]
            collected.append((sheet.title, rows, max_row, max_col))
        # P20-OFFICE: a formula cell whose file carries no cached
        # value (written by a generator, never opened in Excel) read
        # as empty. Show the formula instead — the cell's real
        # content — via one extra load, only when formulas exist.
        if _xlsx_has_formulas(path):
            try:
                formula_wb = openpyxl.load_workbook(
                    path, data_only=False, read_only=True)
                for (_title, rows, _mr, max_col), sheet in zip(
                        collected, formula_wb.worksheets, strict=False):
                    for r, row in enumerate(sheet.iter_rows(
                            values_only=True, max_row=200,
                            max_col=max(1, min(max_col, MAX_XLSX_COLS)))):
                        if r >= len(rows):
                            break
                        for c, value in enumerate(row):
                            if c < len(rows[r]) and not rows[r][c] \
                                    and isinstance(value, str) \
                                    and value.startswith("="):
                                rows[r][c] = value
            except Exception:  # noqa: BLE001 — cached values already read
                pass
        chunks = []
        for title, rows, max_row, max_col in collected:
            chunks.append(f"# Sheet: {title}")
            for values in rows:
                trimmed = list(values)
                while trimmed and not trimmed[-1]:
                    trimmed.pop()
                if any(trimmed):
                    chunks.append(", ".join(trimmed))
            if max_row > 200:
                chunks.append(f"[Sheet has {max_row:,} rows; only the "
                              "first 200 were extracted.]")
            if max_col > MAX_XLSX_COLS:
                chunks.append(f"[Sheet has {max_col:,} columns; "
                              f"only the first {MAX_XLSX_COLS} were extracted.]")
        if len(sheets) > MAX_XLSX_SHEETS:
            chunks.append(f"[Workbook has {len(sheets):,} sheets; only "
                          f"the first {MAX_XLSX_SHEETS} were extracted.]")
        return "\n".join(chunks)
    except Exception as exc:  # noqa: BLE001
        return f"[Could not extract text from this XLSX file: {exc}]"


def _pptx_shape_texts(shapes, depth: int = 0) -> list[str]:
    """Text of every shape, recursing into groups; tables keep rows.

    P19-OFFICE: table, grouped and chart shapes used to be skipped
    entirely — a prices slide came in with only its title.
    """
    texts: list[str] = []
    if depth > 8:
        return texts
    for shape in shapes:
        shape_type = getattr(shape, "shape_type", None)
        # MSO_SHAPE_TYPE.GROUP == 6; identity/bool guards keep mocked
        # shapes (MagicMock attributes) on the old text-only path.
        if getattr(shape_type, "value", shape_type) == 6 \
                and hasattr(shape, "shapes"):
            texts += _pptx_shape_texts(shape.shapes, depth + 1)
        elif getattr(shape, "has_table", None) is True:
            rows = [[cell.text if isinstance(cell.text, str) else ""
                     for cell in row.cells]
                    for row in shape.table.rows]
            rendered = _md_table([r for r in rows if any(r)])
            if rendered:
                texts.append(rendered)
        elif getattr(shape, "has_chart", None) is True:
            try:
                chart = shape.chart
                categories = [str(c) for c in chart.plots[0].categories]
                rows = [["", *categories]]
                for series in chart.series:
                    rows.append([str(series.name or ""),
                                 *["" if v is None else str(v)
                                   for v in series.values]])
                rendered = _md_table(rows)
                if rendered:
                    texts.append(rendered)
            except Exception:  # noqa: BLE001 — chart data is best-effort
                pass
        elif getattr(shape, "has_text_frame", None) is True:
            text = shape.text_frame.text
            if isinstance(text, str) and text.strip():
                texts.append(text.strip())
    return texts


def _extract_pptx(path: Path) -> str:
    # OPT-3: Presentation is a module global resolved lazily via
    # __getattr__ (patchable); resolve it up front so a failed import
    # degrades gracefully.
    try:
        prs_cls = _lazy("Presentation")
    except ImportError as exc:
        return f"[Could not extract text from this PPTX file: {exc}]"
    try:
        prs = prs_cls(str(path))
        chunks = []
        total = 0
        for i, slide in enumerate(prs.slides, start=1):
            chunks.append(f"# Slide {i}")
            for text in _pptx_shape_texts(slide.shapes):
                chunks.append(text)
                total += len(text)
                if total > MAX_EXTRACTED_CHARS:
                    return "\n".join(chunks)
            # Speaker notes are part of the deck (Sangam's own PPTX
            # export writes them); label them so they are not mistaken
            # for slide text.
            if getattr(slide, "has_notes_slide", None) is True:
                notes = slide.notes_slide.notes_text_frame.text
                if isinstance(notes, str) and notes.strip():
                    chunks.append(f"Speaker notes: {notes.strip()}")
                    total += len(notes)
                    if total > MAX_EXTRACTED_CHARS:
                        return "\n".join(chunks)
        return "\n".join(chunks)
    except Exception as exc:  # noqa: BLE001
        return f"[Could not extract text from this PPTX file: {exc}]"


# P20-OFFICE: OpenDocument (ODT/ODS/ODP) — the files LibreOffice and
# many school/office setups actually save. An ODF file is a zip with
# content.xml, so the stdlib reads it: no new dependency, nothing
# leaves the machine, and the same zip/text caps as the other Office
# formats apply. Structure follows the P19 rules: tables keep rows,
# notes/comments are labelled, truncation is honest, and the repeated
# empty rows/columns every ODS carries as padding never become text.
def _odf_local(tag: object) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _odf_attr(element, name: str) -> str:
    for key, value in element.attrib.items():
        if _odf_local(key) == name:
            return value
    return ""


def _odf_repeat(element, name: str) -> int:
    try:
        return max(1, min(int(_odf_attr(element, name) or 1), 10_000_000))
    except ValueError:
        return 1


def _odf_number(raw: str) -> str:
    try:
        value = float(raw)
    except ValueError:
        return raw
    return str(int(value)) if value.is_integer() \
        and abs(value) < 1e15 else repr(value)


_UNION_TOKEN_RE = re.compile(
    r'"(?:[^"]|"")*"'                      # string literal
    r"|'(?:[^']|'')+'!?"                   # quoted sheet/name
    r"|\[[^\]]*\]"                         # external book [1]
    r"|\s+"                                # space (intersection)
    r"|\$?[A-Za-z_\\][A-Za-z0-9_.]*\$?\d*"  # ref / name / call
    r"|\$?\d+(?:\.\d+)?"                   # number / row ref
    r"|<=|>=|<>"                           # comparisons
    r"|.", re.DOTALL)


def wrap_bare_union(text: str) -> str:  # noqa: PLR0915 — one branch per operand shape
    """LibreOffice union spelling -> Excel union spelling.

    P51B100-F: LibreOffice writes a union with ``~`` and no
    parentheses inside a call — ODS ``SUM([.A1]~[.B2])`` and,
    in the XLSX it writes, ``=SUM(A1~B2)`` (verified by
    recalculation: SUM 5, INDEX(A1~B2,1,1,2) 4,
    LARGE(A1~B2,1) 4, AREAS 2, ISREF TRUE, ROWS Err:504).
    Excel spells a union with a comma inside parentheses,
    ``SUM((A1,B2))``; a bare ``~`` -> ``,`` rewrite turned
    the union into extra arguments (INDEX/LARGE/AREAS/
    ROWS/ISREF all read wrong) and a top-level
    ``=[.A1]~[.B2]`` into ``=A1,B2`` (#VALUE!). Wrap each
    ``~`` chain's reference operands in parentheses unless
    a grouping pair already holds exactly that chain, so
    the spelling every exporter writes is unchanged.
    String literals and quoted sheet names are untouched.
    """
    if "~" not in text:
        return text
    tokens = [(m.group(0), m.start(), m.end())
              for m in _UNION_TOKEN_RE.finditer(text)]
    if "".join(t[0] for t in tokens) != text:
        return text.replace("~", ",")

    def word(i):
        return tokens[i][0] if 0 <= i < len(tokens) else ""

    def skip(i, step):
        while 0 <= i < len(tokens) and word(i).isspace():
            i += step
        return i

    def match_paren(i, step):
        depth = 0
        while 0 <= i < len(tokens):
            if word(i) == "(":
                depth += step
            elif word(i) == ")":
                depth -= step
            if depth == 0:
                return i
            i += step
        return None

    def primary_fwd(i):
        """Token index past one reference primary, or None."""
        i = skip(i, 1)
        tok = word(i)
        if tok == "(":
            close = match_paren(i, 1)
            return None if close is None else close + 1
        if tok.startswith('"') or tok.upper() in (
                "TRUE", "FALSE"):
            return None
        if tok.startswith("["):  # [1]Sheet!A1
            nxt = skip(i + 1, 1)
            return primary_fwd(nxt) if word(nxt) else None
        if not re.fullmatch(
                r"'(?:[^']|'')+'!?|\$?[A-Za-z_\\]"
                r"[A-Za-z0-9_.]*\$?\d*|\$?\d+(?:\.\d+)?",
                tok):
            return None
        if tok[0].isdigit() or tok.startswith("$") \
                and tok[1:2].isdigit():
            # A number is a union operand only as a row
            # reference (1:1); a scalar keeps the old
            # bare-comma reading rather than a new union.
            return i + 1 if ":" in (
                word(skip(i + 1, 1)),
                word(skip(i - 1, -1))) else None
        nxt = skip(i + 1, 1)
        if word(nxt) == "(":  # function call returning a ref
            close = match_paren(nxt, 1)
            return None if close is None else close + 1
        if word(nxt) == "!" or tok.endswith("!"):
            after = skip(nxt + 1, 1) if word(nxt) == "!" \
                else nxt
            if not re.fullmatch(
                    r"\$?[A-Za-z_\\][A-Za-z0-9_.]*\$?\d*"
                    r"|\$?\d+(?:\.\d+)?", word(after)):
                return None
            return after + 1
        return i + 1

    def operand_fwd(i):
        """Past a range/intersection operand, or None."""
        end = primary_fwd(i)
        if end is None:
            return None
        while True:
            nxt = skip(end, 1)
            if word(nxt) == ":":  # A1:B2, Jan:Mar!A1
                end2 = primary_fwd(nxt + 1)
                if end2 is None:
                    return end
                end = end2
                continue
            # Intersection: a space between two references
            # binds tighter than union (A1:B2 B1:B2~D1).
            if end < len(tokens) and word(end).isspace():
                end2 = primary_fwd(end)
                if end2 is not None:
                    end = end2
                    continue
            return end

    def primary_bwd(i):
        """Token index starting one reference primary."""
        i = skip(i, -1)
        tok = word(i)
        if tok == ")":
            open_i = match_paren(i, -1)
            if open_i is None:
                return None
            before = skip(open_i - 1, -1)
            if re.fullmatch(
                    r"\$?[A-Za-z_\\][A-Za-z0-9_.]*",
                    word(before)):
                return before  # function call
            return open_i
        if tok.startswith('"') or tok.upper() in (
                "TRUE", "FALSE"):
            return None
        if not re.fullmatch(
                r"'(?:[^']|'')+'!?|\$?[A-Za-z_\\]"
                r"[A-Za-z0-9_.]*\$?\d*|\$?\d+(?:\.\d+)?",
                tok):
            return None
        if (tok[0].isdigit() or tok.startswith("$")
                and tok[1:2].isdigit()) and ":" not in (
                word(skip(i - 1, -1)),
                word(skip(i + 1, 1))):
            return None  # scalar, not a row reference
        before = skip(i - 1, -1)
        if word(before) == "!" or word(before).endswith("!") \
                and word(before).startswith("'"):
            sheet = before if word(before).endswith("!") \
                and word(before) != "!" \
                else skip(before - 1, -1)
            if word(sheet).startswith("["):
                return sheet
            book = skip(sheet - 1, -1)
            return book if word(book).startswith("[") \
                else sheet
        return i

    def operand_bwd(i):
        start = primary_bwd(i)
        if start is None:
            return None
        while True:
            before = skip(start - 1, -1)
            if word(before) == ":":  # range start
                start2 = primary_bwd(before - 1)
                if start2 is None:
                    return start
                start = start2
                continue
            # Intersection partner before a space, when
            # what precedes it can end a reference (not an
            # operator, comma or opening paren).
            if start > 0 and word(start - 1).isspace():
                partner = primary_bwd(start - 2)
                if partner is not None:
                    # The partner must itself be a whole
                    # operand: walk its range/intersection.
                    start = partner
                    while word(skip(start - 1, -1)) == ":":
                        start2 = primary_bwd(
                            skip(start - 1, -1) - 1)
                        if start2 is None:
                            break
                        start = start2
                    continue
            return start

    inserts = {}  # char offset -> text to insert before it
    replaced = set()  # token indexes: ~ -> ,
    i = 0
    while i < len(tokens):
        if word(i) != "~":
            i += 1
            continue
        start = operand_bwd(i - 1)
        end = operand_fwd(i + 1)
        if start is None or end is None:
            replaced.add(i)
            i += 1
            continue
        chain = [i]
        while word(skip(end, 1)) == "~":
            tilde = skip(end, 1)
            end2 = operand_fwd(tilde + 1)
            if end2 is None:
                break
            chain.append(tilde)
            end = end2
        replaced.update(chain)
        prev = skip(start - 1, -1)
        nxt = skip(end, 1)
        grouped = word(prev) == "(" and word(nxt) == ")" \
            and not re.fullmatch(
                r"\$?[A-Za-z_\\][A-Za-z0-9_.]*\$?\d*"
                r"|\$?\d+(?:\.\d+)?|\)",
                word(skip(prev - 1, -1)))
        if not grouped:
            inserts.setdefault(tokens[start][1], "(")
            inserts.setdefault(tokens[end - 1][2], ")")
        i = end
    # Every ~ outside a string/quoted name is now a union
    # comma; the ones inside literals were never tokens
    # of their own, so rebuild from tokens to be exact.
    pieces, last, applied = [], 0, set()
    for idx, (tok, begin, finish) in enumerate(tokens):
        pieces.append(text[last:begin])
        if begin in inserts and begin not in applied:
            pieces.append(inserts[begin])
            applied.add(begin)
        pieces.append("," if idx in replaced else tok)
        if finish in inserts and finish not in applied:
            pieces.append(inserts[finish])
            applied.add(finish)
        last = finish
    pieces.append(text[last:])
    return "".join(pieces)



def odf_formula_to_excel(formula: str) -> str:
    """``of:=SUM([.B2:.B2])*2`` -> ``=SUM(B2:B2)*2``.

    The reference syntax is the only structural difference for common
    formulas; function names are shared. Shared with the spreadsheet
    importer so an ODS formula means the same in both places.
    """
    text = formula.strip()
    if ":=" in text:
        text = text.split(":=", 1)[1]
    elif text.startswith("="):
        text = text[1:]
    elif ":" in text:
        text = text.split(":", 1)[1]

    def ref(match: re.Match) -> str:
        parts = []
        for raw_part in match.group(1).split(":"):
            part = raw_part.strip().lstrip(".")
            if "." in part:
                sheet, cell = part.rsplit(".", 1)
                # P51B95-F: LibreOffice quotes sheet names that
                # need it ([$'My Sheet'.A1], [$'O''Brien'.A1],
                # [$'2024'.A1]); stripping the quotes left
                # =My Sheet!A1, which reads #NAME?. Unescape
                # the ODF name ('' doubling; \' was Sangam's
                # own older export spelling), then spell it
                # the Excel way, quoted only when it needs it.
                sheet = sheet.strip().lstrip("$")
                if len(sheet) >= 2 and sheet[0] == sheet[-1] \
                        and sheet[0] in "'\"":
                    sheet = sheet[1:-1].replace(
                        "''", "'").replace("\\'", "'")
                if sheet and not (
                        re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*",
                                     sheet)
                        and not re.fullmatch(
                            r"[A-Za-z]{1,3}\d{1,7}", sheet)):
                    sheet = "'" + sheet.replace("'", "''") + "'"
                parts.append(f"{sheet}!{cell}" if sheet else cell)
            else:
                parts.append(part)
        return ":".join(parts)

    # Reference brackets and namespaces convert only outside
    # string literals (P31-OFFICE): INDIRECT("[Book]Sheet!A1")
    # and TEXT formats like "[Red]0" are text, not references.
    parts = re.split(r'("(?:[^"]|"")*")', text)
    for i, part in enumerate(parts):
        if i % 2:
            continue
        # P51B94-F: ODS intersection ! between bracketed
        # refs is Excel's space (SUM(A1:B2 B1:B2)); a sheet
        # separator Sheet!A1 is untouched (no brackets).
        # P51B103-F: a spill intersection spells
        # [.A1]#![.A2:.A3] in ODS; the # ends the first
        # reference, so the ! is still intersection.
        part = part.replace("]![", "] [").replace(
            "#![", "# [")
        converted = re.sub(r"\[([^\]]+)\]", ref, part)
        # P30-OFFICE: newer functions ride namespaces in ODS
        # (COM.MICROSOFT.TEXTJOIN, _xlfn.xlookup as LibreOffice
        # preserves them); the bare name is the same function.
        converted = re.sub(
            r"(?i)\b(?:com\.microsoft|_xlfn(?:\._xlws)?)\.",
            "", converted)
        # P39-OFFICE: LibreOffice writes SKEW.P in ODS
        # under its native SKEWP spelling (verified).
        converted = re.sub(r"(?i)\bSKEWP\s*\(", "SKEW.P(",
                           converted)
        # P48-OFFICE: LibreOffice writes FORMULATEXT in
        # ODS under its native FORMULA spelling
        # (verified by conversion both ways).
        converted = re.sub(r"(?i)\bFORMULA\s*\(",
                           "FORMULATEXT(", converted)
        # P41-OFFICE: LibreOffice writes the legacy
        # distribution spellings under LEGACY.* in ODS,
        # and its native FDIST/FINV there are the modern
        # F.DIST/F.INV (left tail), not the legacy
        # right-tail pair (verified by conversion).
        converted = re.sub(
            r"(?i)(?<!legacy\.)\bFDIST\s*\(", "F.DIST(",
            converted)
        converted = re.sub(
            r"(?i)(?<!legacy\.)\bFINV\s*\(", "F.INV(",
            converted)
        parts[i] = re.sub(r"(?i)\bLEGACY\.", "",
                          converted)
    text = wrap_bare_union("".join(parts))
    # Argument separator ';' -> ',', outside string literals.
    # P51B92-F: inside an array constant {…} ODF spells
    # columns ';' and rows '|' where Excel spells ',' and
    # ';' (LibreOffice-verified both ways).
    out, in_string, array_depth = [], False, 0
    for char in text:
        if char == '"':
            in_string = not in_string
        if not in_string and char == "{":
            array_depth += 1
        elif not in_string and char == "}":
            array_depth = max(0, array_depth - 1)
        if char == "~" and not in_string:
            out.append(",")  # fallback; wrap_bare_union ran first
        elif char == ";" and not in_string:
            out.append(",")
        elif char == "|" and array_depth and not in_string:
            out.append(";")
        else:
            out.append(char)
    return "=" + "".join(out)


def _odf_collect_note(element, ctx: dict) -> None:
    kind = _odf_attr(element, "note-class") or "footnote"
    for child in element:
        if _odf_local(child.tag) == "note-body":
            text = " ".join(_odf_para_texts(child, ctx)).strip()
            if text:
                ctx["notes"].append((kind, text))


def _odf_collect_comment(element, ctx: dict) -> None:
    author = date = ""
    for child in element:
        if _odf_local(child.tag) == "creator":
            author = "".join(child.itertext()).strip()
        elif _odf_local(child.tag) == "date":
            date = "".join(child.itertext()).strip()
    text = " ".join(_odf_para_texts(element, ctx)).strip()
    if text:
        ctx["comments"].append((author, date, text))


def _odf_inline(element, ctx: dict, depth: int = 0) -> str:
    """Paragraph text: spans/links flattened, notes and comments
    collected into ctx instead of spliced into the sentence."""
    if depth > 40:
        return ""
    parts = [element.text or ""]
    for child in element:
        local = _odf_local(child.tag)
        if local == "note":
            _odf_collect_note(child, ctx)
        elif local == "annotation":
            _odf_collect_comment(child, ctx)
        elif local == "s":
            parts.append(" " * min(_odf_repeat(child, "c"), 100))
        elif local == "tab":
            parts.append("\t")
        elif local == "line-break":
            parts.append("\n")
        elif local in ("tracked-changes", "soft-page-break",
                       "bookmark", "bookmark-start", "bookmark-end"):
            pass
        else:
            parts.append(_odf_inline(child, ctx, depth + 1))
        parts.append(child.tail or "")
    return "".join(parts)


def _odf_para_texts(element, ctx: dict) -> list[str]:
    texts = []
    for node in element.iter():
        if _odf_local(node.tag) in ("p", "h"):
            text = _odf_inline(node, ctx).strip()
            if text:
                texts.append(text)
    return texts


def _odf_cell_text(cell, ctx: dict) -> str:
    if _odf_local(cell.tag) == "covered-table-cell":
        return ""  # merged-cell continuation; text lives in the origin
    value_type = _odf_attr(cell, "value-type")
    value = _odf_attr(cell, "value")
    if value_type in ("float", "currency") and value:
        text = _odf_number(value)
        currency = _odf_attr(cell, "currency")
        return f"{text} {currency}" if currency else text
    if value_type == "percentage" and value:
        try:
            return f"{float(value) * 100:g}%"
        except ValueError:
            return value
    if value_type == "date" and _odf_attr(cell, "date-value"):
        raw = _odf_attr(cell, "date-value")
        return raw[:10] if raw.endswith("T00:00:00") else raw.replace("T", " ")
    if value_type == "boolean":
        return "TRUE" if _odf_attr(cell, "boolean-value") == "true" \
            else "FALSE"
    if value_type == "time" and _odf_attr(cell, "time-value"):
        match = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:([\d.]+)S)?",
                         _odf_attr(cell, "time-value"))
        if match:
            hours, minutes, seconds = (int(float(g or 0))
                                       for g in match.groups())
            return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
    text = " ".join(_odf_para_texts(cell, ctx)).strip()
    if not text and _odf_attr(cell, "formula"):
        # No cached value: show the formula, not a silently empty cell.
        return odf_formula_to_excel(_odf_attr(cell, "formula"))
    return text


def _odf_table_rows(table, ctx: dict, row_limit: int):
    """(rows, total data rows, widest data column) for an ODF table.

    Repeated empty rows/columns are ODS padding (a sheet declares a
    million of them) and never expand; repeated filled rows/columns
    are real data and expand up to the caps.
    """
    rows: list[list[str]] = []
    total = 0
    widest = 0

    def add_row(row_el) -> None:
        nonlocal total, widest
        cells: list[str] = []
        column = 0
        last_filled = 0
        for cell in row_el:
            if _odf_local(cell.tag) not in ("table-cell",
                                            "covered-table-cell"):
                continue
            repeat = _odf_repeat(cell, "number-columns-repeated")
            text = _odf_cell_text(cell, ctx)
            column += repeat
            if text:
                last_filled = column
                room = MAX_XLSX_COLS - len(cells)
                if room > 0:
                    cells.extend([text] * min(repeat, room))
            elif len(cells) < MAX_XLSX_COLS:
                cells.extend([""] * min(repeat,
                                        MAX_XLSX_COLS - len(cells)))
        while cells and not cells[-1]:
            cells.pop()
        if not any(cells):
            return
        widest = max(widest, last_filled)
        repeat = _odf_repeat(row_el, "number-rows-repeated")
        total += repeat
        for _ in range(min(repeat, max(0, row_limit - len(rows)))):
            rows.append(list(cells))

    def walk(element, depth: int = 0) -> None:
        if depth > 20:
            return
        for child in element:
            local = _odf_local(child.tag)
            if local == "table-row":
                add_row(child)
            elif local in ("table-header-rows", "table-rows",
                           "table-row-group"):
                walk(child, depth + 1)
            # Nested tables live inside cells; their text is already
            # in the cell paragraphs.

    walk(table)
    return rows, total, widest


def _odf_list_lines(element, ctx: dict, depth: int = 0) -> list[str]:
    lines = []
    for item in element:
        if _odf_local(item.tag) != "list-item":
            continue
        for child in item:
            local = _odf_local(child.tag)
            if local in ("p", "h"):
                text = _odf_inline(child, ctx).strip()
                if text:
                    lines.append(f"{'  ' * depth}- {text}")
            elif local == "list":
                lines += _odf_list_lines(child, ctx, depth + 1)
            else:
                lines += _odf_blocks(child, ctx, depth + 1)
    return lines


def _odf_blocks(element, ctx: dict, depth: int = 0) -> list[str]:  # noqa: PLR0912 — one branch per block kind
    """Block text in document order: paragraphs, headings, lists,
    tables as Markdown, text boxes/frames/sections recursed."""
    if depth > 30 or ctx["total"] > MAX_EXTRACTED_CHARS:
        return []
    blocks: list[str] = []

    def add(text: str) -> None:
        if text and text.strip():
            blocks.append(text.strip())
            ctx["total"] += len(text)

    for child in element:
        local = _odf_local(child.tag)
        if local in ("p", "h"):
            text = _odf_inline(child, ctx).strip()
            if local == "h" and text:
                try:
                    level = int(_odf_attr(child, "outline-level") or 1)
                except ValueError:
                    level = 1
                text = f"{'#' * max(1, min(level, 6))} {text}"
            add(text)
        elif local == "list":
            for line in _odf_list_lines(child, ctx):
                add(line)
        elif local == "table":
            rows, total, _widest = _odf_table_rows(child, ctx, 1000)
            add(_md_table(rows))
            if total > 1000:
                add(f"[Table has {total:,} rows; only the first 1,000 "
                    "were extracted.]")
        elif local == "note":
            _odf_collect_note(child, ctx)
        elif local == "annotation":
            _odf_collect_comment(child, ctx)
        elif local in ("tracked-changes", "table-of-content",
                       "alphabetical-index", "notes", "forms",
                       "font-face-decls", "automatic-styles"):
            pass  # deleted text / generated indexes are not content
        else:  # frame, text-box, section, g, custom-shape, ...
            for block in _odf_blocks(child, ctx, depth + 1):
                add(block)
    return blocks


def _odf_header_footer(archive, ctx: dict) -> tuple[list[str], list[str]]:
    """ODT page header/footer text lives in styles.xml master pages."""
    headers: list[str] = []
    footers: list[str] = []
    try:

        if "styles.xml" not in archive.namelist():
            return headers, footers
        from .xml_safety import parse_xml_no_entities  # noqa: PLC0415

        from .zip_safety import read_member_capped

        root = parse_xml_no_entities(read_member_capped(
            archive, "styles.xml", MAX_ZIP_UNCOMPRESSED_BYTES))
        for node in root.iter():
            local = _odf_local(node.tag)
            if local in ("header", "header-left", "footer", "footer-left"):
                bucket = headers if local.startswith("header") else footers
                for text in _odf_para_texts(node, ctx):
                    if text not in bucket:
                        bucket.append(text)
    except Exception:  # noqa: BLE001 — header/footer are best-effort
        return [], []
    return headers, footers


def _extract_odf(path: Path, extension: str) -> str:  # noqa: PLR0912 — text/sheet/slides in one reader

    label = extension.upper()
    ctx: dict = {"notes": [], "comments": [], "total": 0}
    try:
        with zipfile.ZipFile(path) as archive:
            if "content.xml" not in archive.namelist():
                return (f"[Could not extract text from this {label} file: "
                        "it has no content.xml — the file may be corrupt "
                        "or not really an OpenDocument file.]")
            from .xml_safety import parse_xml_no_entities  # noqa: PLC0415

            from .zip_safety import read_member_capped

            root = parse_xml_no_entities(read_member_capped(
                archive, "content.xml", MAX_ZIP_UNCOMPRESSED_BYTES))
            headers, footers = _odf_header_footer(archive, ctx)
    except Exception as exc:  # noqa: BLE001 — surfaced, never empty
        return f"[Could not extract text from this {label} file: {exc}]"
    body = next((child for child in root
                 if _odf_local(child.tag) == "body"), root)
    container = next(iter(body), body)
    kind = _odf_local(container.tag)
    chunks: list[str] = []
    if extension == "ods" or kind == "spreadsheet":
        tables = [child for child in container
                  if _odf_local(child.tag) == "table"]
        for index, table in enumerate(tables[:MAX_XLSX_SHEETS], 1):
            name = _odf_attr(table, "name") or f"Sheet{index}"
            chunks.append(f"# Sheet: {name}")
            rows, total, widest = _odf_table_rows(table, ctx, 200)
            for row in rows:
                chunks.append(", ".join(row))
            if total > 200:
                chunks.append(f"[Sheet has {total:,} rows; only the "
                              "first 200 were extracted.]")
            if widest > MAX_XLSX_COLS:
                chunks.append(f"[Sheet has {widest:,} columns; only "
                              f"the first {MAX_XLSX_COLS} were extracted.]")
        if len(tables) > MAX_XLSX_SHEETS:
            chunks.append(f"[Workbook has {len(tables):,} sheets; only "
                          f"the first {MAX_XLSX_SHEETS} were extracted.]")
    elif extension == "odp" or kind == "presentation":
        pages = [child for child in container
                 if _odf_local(child.tag) == "page"]
        for index, page in enumerate(pages, 1):
            name = _odf_attr(page, "name")
            chunks.append(f"# Slide {index}" + (f": {name}" if name else ""))
            chunks += _odf_blocks(page, ctx)
            for node in page.iter():
                if _odf_local(node.tag) == "notes":
                    notes = " ".join(_odf_para_texts(node, ctx)).strip()
                    if notes:
                        chunks.append(f"Speaker notes: {notes}")
            if ctx["total"] > MAX_EXTRACTED_CHARS:
                break
    else:  # odt and any other text container
        chunks += headers
        chunks += _odf_blocks(container, ctx)
        chunks += [text for text in footers if text not in chunks]
    for note_kind, heading in (("footnote", "Notes"),
                               ("endnote", "Endnotes")):
        notes = [text for kind_name, text in ctx["notes"]
                 if kind_name == note_kind]
        if notes:
            chunks.append(heading + "\n" + "\n".join(
                f"{i}. {note}" for i, note in enumerate(notes, 1)))
    if ctx["comments"]:
        lines = []
        for author, date, text in ctx["comments"]:
            who = author or "Unknown"
            when = f" ({date[:10]})" if date else ""
            lines.append(f"- {who}{when}: {text}")
        chunks.append("Comments\n" + "\n".join(lines))
    return "\n".join(chunks)


def _extract_image_ocr(path: Path) -> str:
    """Extract text from an image file using OCR."""
    if not _ocr_available():
        return "[OCR not available: install pytesseract and system tesseract to extract text from images]"

    # OPT-3: pytesseract/Image are module globals resolved lazily via
    # __getattr__ (patchable); resolve them up front so a failed import
    # degrades gracefully.
    try:
        image_cls = _lazy("Image")
    except ImportError as exc:
        return f"[Could not extract text from this image: {exc}]"

    try:
        # Safety check on file size
        size_mb = path.stat().st_size / (1024 * 1024)
        if size_mb > MAX_OCR_FILE_SIZE_MB:
            return f"[Image too large for OCR ({size_mb:.1f} MB > {MAX_OCR_FILE_SIZE_MB} MB limit)]"

        image = image_cls.open(path)
        size = image.size
        pixels = (size[0] * size[1]
                  if isinstance(size, tuple) and len(size) == 2
                  and all(isinstance(v, int) for v in size) else 0)
        if pixels > MAX_OCR_PIXELS:
            return (f"[Image too large for OCR ({image.size[0]:,}x"
                    f"{image.size[1]:,} = {pixels / 1_000_000:.0f} MP > "
                    f"{MAX_OCR_PIXELS // 1_000_000} MP limit)]")
        try:
            tesseract = _lazy("pytesseract")
        except ImportError as exc:
            return f"[Could not extract text from this image: {exc}]"
        # Convert to RGB if needed (e.g., RGBA, P mode)
        if image.mode not in ("RGB", "L"):
            image = image.convert("RGB")

        text = tesseract.image_to_string(image)
        if not text.strip():
            return "[No text detected in image]"
        return f"[OCR extracted from image]\n\n{text}"
    except Exception as exc:  # noqa: BLE001
        if "decompression bomb" in str(exc).lower():
            return ("[Image too large for OCR (declared pixels exceed "
                    f"the {MAX_OCR_PIXELS // 1_000_000} MP limit)]")
        return f"[Could not extract text from this image: {exc}]"


# FIX17-SPEED: truncate_preview lives in the light
# backend.text_preview (the eager file_preview helper needs it at
# startup; this module is 58 KB of extractors). Re-exported here
# so existing importers keep the identical function.
from .text_preview import truncate_preview  # noqa: E402,F401
