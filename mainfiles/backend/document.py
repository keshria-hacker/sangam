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


def _zip_guard(path: Path, extension: str) -> str | None:
    """Refusal message when a zip-based Office file declares more
    uncompressed data than the budget, checked from the central
    directory before any member is inflated."""
    try:
        with zipfile.ZipFile(path) as archive:
            infos = archive.infolist()
    except (OSError, zipfile.BadZipFile):
        return None  # the format parser reports the corruption itself
    total = sum(info.file_size for info in infos)
    if len(infos) > MAX_ZIP_MEMBERS or total > MAX_ZIP_UNCOMPRESSED_BYTES:
        return (f"[This {extension} file is too large to extract safely: "
                f"it expands to {total / (1024 * 1024):.0f} MB across "
                f"{len(infos):,} parts (limit "
                f"{MAX_ZIP_UNCOMPRESSED_BYTES // (1024 * 1024)} MB / "
                f"{MAX_ZIP_MEMBERS:,} parts). Split it and try again.]")
    return None


def extract_text(path: Path, extension: str) -> str:
    """Dispatches to the right extractor for `extension`.
    Returns an empty string (rather than raising) for anything unexpected,
    so a bad file never takes down a chat request — the caller can decide
    how to warn the user."""
    extension = extension.lower().lstrip(".")

    try:
        if extension in ("docx", "pptx", "xlsx"):
            refusal = _zip_guard(path, extension)
            if refusal:
                return refusal
        if extension in PLAIN_TEXT_EXTENSIONS:
            return _extract_plain_text(path)
        if extension == "pdf":
            return _cap_text(_extract_pdf(path))
        if extension == "docx":
            return _cap_text(_extract_docx(path))
        if extension == "csv":
            return _cap_text(_extract_csv(path))
        if extension == "xlsx":
            return _cap_text(_extract_xlsx(path))
        if extension == "pptx":
            return _cap_text(_extract_pptx(path))
        if extension in IMAGE_EXTENSIONS:
            return _extract_image_ocr(path)
    except Exception as exc:  # noqa: BLE001 — surfaced to the caller as empty text + logged
        return f"[Could not extract text from this {extension} file: {exc}]"

    return ""


def _extract_plain_text(path: Path) -> str:
    # Bounded read: a multi-GB text file on disk (kb_sync) must not be
    # loaded whole just to keep the first MAX_EXTRACTED_CHARS.
    with path.open(encoding="utf-8", errors="ignore") as fh:
        return _cap_text(fh.read(MAX_EXTRACTED_CHARS + 1))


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
            text = page.extract_text() or ""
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
        return "[PDF OCR requires pdf2image — install with 'pip install pdf2image']"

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


def _extract_docx(path: Path) -> str:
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
        for paragraph in doc.paragraphs:
            if paragraph.text:
                texts.append(paragraph.text)
                total += len(paragraph.text)
                if total > MAX_EXTRACTED_CHARS:
                    return "\n".join(texts)
        # Also extract text from tables
        for table in doc.tables:
            for row in table.rows:
                for cell in row.cells:
                    if cell.text:
                        texts.append(cell.text)
                        total += len(cell.text)
                        if total > MAX_EXTRACTED_CHARS:
                            return "\n".join(texts)
        return "\n".join(texts)
    except Exception as exc:  # noqa: BLE001
        # surfaced to caller
        return f"[Could not extract text from this DOCX file: {exc}]"


def _extract_csv(path: Path) -> str:
    # OPT-3: pandas is resolved lazily via _lazy (the tests patch
    # backend.document.pd.read_csv); resolved in its own try so a
    # failed import degrades gracefully instead of raising NameError
    # from the except clauses below.
    try:
        pd = _lazy("pd")
    except ImportError as exc:
        return f"[Could not extract text from this CSV file: {exc}]"
    try:
        df = pd.read_csv(path, nrows=200)
        return df.to_string(index=False, max_rows=200)
    except pd.errors.EmptyDataError:
        return "[CSV file is empty]"
    except pd.errors.ParserError as exc:
        return f"[Could not parse CSV: {exc}]"
    except Exception as exc:  # noqa: BLE001
        return f"[Could not extract text from this CSV file: {exc}]"


def _extract_xlsx(path: Path) -> str:
    # OPT-3: openpyxl is resolved lazily via _lazy (the tests patch
    # backend.document.openpyxl.load_workbook).
    try:
        openpyxl = _lazy("openpyxl")
    except ImportError as exc:
        return f"[Could not extract text from this XLSX file: {exc}]"
    try:
        wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
        chunks = []
        sheets = wb.worksheets
        for sheet in sheets[:MAX_XLSX_SHEETS]:
            chunks.append(f"# Sheet: {sheet.title}")
            for row in sheet.iter_rows(values_only=True, max_row=200,
                                       max_col=MAX_XLSX_COLS):
                chunks.append(", ".join("" if v is None else str(v) for v in row))
            if (sheet.max_column or 0) > MAX_XLSX_COLS:
                chunks.append(f"[Sheet has {sheet.max_column:,} columns; "
                              f"only the first {MAX_XLSX_COLS} were extracted.]")
        if len(sheets) > MAX_XLSX_SHEETS:
            chunks.append(f"[Workbook has {len(sheets):,} sheets; only "
                          f"the first {MAX_XLSX_SHEETS} were extracted.]")
        return "\n".join(chunks)
    except Exception as exc:  # noqa: BLE001
        return f"[Could not extract text from this XLSX file: {exc}]"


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
            for shape in slide.shapes:
                if shape.has_text_frame:
                    chunks.append(shape.text_frame.text)
                    total += len(shape.text_frame.text)
                    if total > MAX_EXTRACTED_CHARS:
                        return "\n".join(chunks)
        return "\n".join(chunks)
    except Exception as exc:  # noqa: BLE001
        return f"[Could not extract text from this PPTX file: {exc}]"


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


def truncate_preview(text: str, length: int = 300) -> str:
    text = text.strip()
    return text if len(text) <= length else text[:length].rstrip() + "…"