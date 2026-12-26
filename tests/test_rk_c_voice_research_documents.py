"""Round K lane C: voice dictation, research citations, documents.

Reproduced in real Chromium (desktop 1280 + phone 390, isolated
data, fake SpeechRecognition, seeded research job) at b7da9b426:

- Voice: an early mic tap, before initVoice learned whether a
  local speech engine exists, fell into the recording lane and
  failed ("No microphone was found") although browser voice
  typing was ready. Browser-lane Hinglish also landed as heard
  ("Mujhe kal subah 9:00 baje meeting hai") while the mic title
  promised a clean English prompt, with nothing said.
- Research: the source list showed titles with no [S#] label, so
  a report's [S4] could not be matched to its source, citation
  markers were plain text, and a failed run (search blocked by a
  human check) still said "Evidence is still thin — a deeper run
  may help". Bad source URLs (javascript:, credential-bearing,
  relative) already rendered as plain text, never links.
- Documents: all 11 export formats downloaded and opened at both
  widths, but a document exported to Excel/ODS/CSV kept only its
  first table (heading, prose, bullets, later tables vanished,
  no note), and prose containing one comma was parsed as CSV
  (literal "# Title", sentence split at its comma).

First-load: 454,944 -> 454,910 B gz (headroom 56 -> 90 B,
budget 455,000 unchanged; the mic title/comment trim is the
only eager change, no feature removed).
"""
from __future__ import annotations

import gzip
import io
import os
import re
import sys
import zipfile
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles/frontend"
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

_DOC = ("# Café — रिपोर्ट\n\nHello **world**, naïve façade. ₹500.\n\n"
        "| Name | Marks |\n|---|---|\n| Asha | 91 |\n| Ravi | 87 |\n\n"
        "- one\n- two\n\n"
        "| City | Rain |\n|---|---|\n| Durgapur | 12 |\n")


def _zip_text(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        assert zf.testzip() is None
        return " ".join(
            zf.read(name).decode("utf-8", "ignore")
            for name in zf.namelist() if name.endswith(".xml"))


# --- documents export -------------------------------------------------

def test_document_sheet_exports_keep_every_word():
    from backend.document_export import export_document

    csv_text = export_document("Letter", _DOC, "doc", "csv").data.decode()
    # Heading, prose (comma intact, quoted), both tables, bullets.
    assert csv_text.splitlines()[0] == "Café — रिपोर्ट"
    assert '"Hello world, naïve façade. ₹500."' in csv_text
    assert "Name,Marks" in csv_text and "Asha,91" in csv_text
    assert "City,Rain" in csv_text and "Durgapur,12" in csv_text
    lines = csv_text.splitlines()
    assert "one" in lines and "two" in lines
    assert lines.index("one") < lines.index("City,Rain")

    for fmt in ("xlsx", "ods"):
        text = _zip_text(export_document("Letter", _DOC, "doc", fmt).data)
        for word in ("Hello", "Asha", "Durgapur", "one", "two"):
            assert word in text, (fmt, word)


def test_prose_with_a_comma_is_not_parsed_as_csv():
    from backend.document_export import export_document

    content = "# Title\n\nBody text only, no table."
    csv_text = export_document("T", content, "doc", "csv").data.decode()
    assert csv_text.splitlines() == ["Title", '"Body text only, no table."']
    xlsx_text = _zip_text(export_document("T", content, "doc", "xlsx").data)
    assert "# Title" not in xlsx_text and "Title" in xlsx_text


def test_plain_csv_text_and_table_only_still_export_as_grid():
    from backend.document_export import export_document

    csv_text = export_document(
        "T", "Name,Marks\nAsha,91\nRavi,87", "doc", "csv").data.decode()
    assert csv_text.splitlines() == ["Name,Marks", "Asha,91", "Ravi,87"]
    table = "| A | B |\n|---|---|\n| 1 | 2 |"
    assert export_document("T", table, "doc", "csv").data.decode(
        ).splitlines() == ["A,B", "1,2"]


def test_every_document_format_downloads_with_content():
    from backend.document_export import export_document

    for fmt in ("pdf", "docx", "xlsx", "pptx", "odt", "ods", "odp",
                "html", "md", "txt", "csv"):
        result = export_document("Letter", _DOC, "doc", fmt)
        assert result.filename == f"Letter.{fmt}", fmt
        assert len(result.data) > 50, fmt
        if fmt == "pdf":
            assert result.data.startswith(b"%PDF-")
        elif fmt in ("docx", "xlsx", "pptx", "odt", "ods", "odp"):
            assert "Asha" in _zip_text(result.data), fmt
        else:
            assert "Asha" in result.data.decode(), fmt


# --- voice + research frontend contracts ------------------------------

def _read(rel: str) -> str:
    return (_FE / rel).read_text(encoding="utf-8")


def test_voice_early_tap_waits_and_browser_lane_is_honest():
    controller = _read("js/features/voice/controller.js")
    # Early tap waits for the engine answer instead of recording
    # into a lane that may not exist; unknown falls back to
    # browser voice typing, never a dead upload.
    assert "Checking voice setup…" in controller
    assert "window.__sangamServerStt === undefined" in controller
    assert "window.__sangamServerStt !== true && startBrowserDictation()" \
        in controller
    # Hinglish landing as heard is named plainly, with the lane
    # that does translate pointed at.
    assert "noteBrowserWordsAsHeard" in controller
    assert "Browser voice typing cannot translate Hindi/Hinglish" \
        in controller
    assert controller.count("noteBrowserWordsAsHeard(heard)") == 2
    # The mic no longer promises English on every lane.
    assert "writes a clean English prompt" not in controller
    index = _read("index.html")
    assert "clean English prompt" not in index
    assert "words land editable, never auto-sent" in index


def test_research_citations_labelled_and_only_real_sources_link():
    research = _read("js/features/knowledge/research.js")
    # Source list carries the [S#] label the report cites.
    assert "`[${source.source_id}] ${source.title}`" in research
    # Citation markers link only when the source exists and its
    # URL is a safe web link; invented markers stay plain text.
    assert "const citationNode = (id) => {" in research
    assert "const url = source ? webLink(source.url) : '';" in research
    assert "if (!url) return document.createTextNode(`[${id}]`);" in research
    assert "report.append(citedText(job.report));" in research
    # A failed run must not blame depth for blocked search.
    assert "job.adaptive_stop && job.status === 'done'" in research


def test_first_load_budget_unchanged():
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [(_FE / "js/app.js").resolve()]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    files = list(seen) + [(_FE / rel).resolve() for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    source_gz = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                    for p in files)
    assert source_gz <= 455_000, source_gz  # budget unchanged
