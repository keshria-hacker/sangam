"""Lane D: documents/code/design/media basics journeys.

Reproduced in real Chromium (real backend, mock model, desktop
1440x900 + 390x844) before fixing:
- New blank -> Bar chart opened with no hint and no placeholder;
  the preview only said "Chart data is unavailable." The chart
  source is JSON ({title, rows:[{label, value}]}), which a
  beginner cannot guess; pasting CSV rows hit the same dead end.
- A code file's Export menu offered only office formats and
  Text (.txt) — no way to download hello.py as hello.py.
- Diagram lines the parser does not understand (a dangling
  "A -->", "@@@ nonsense") vanished silently; the preview looked
  complete while part of the source was dropped.
- Data analysis "Normalise numbers" label claimed $1,000 becomes
  1200 (it becomes 1000) — a wrong number in the analyze UI.
- Editor hints said "The preview on the right" even at 390px,
  where the preview stacks below the editor.
- Image "Generate image" sat disabled with no title saying why
  (the note below explained, the button itself did not).
- Slides Present counter ("Slide 1 of 2") rendered dark text on
  the near-black presenting backdrop — barely readable.
- Design preview download note touched the card edge (no padding).

Journeys verified clean and left alone: document create/edit/
save/export (md/txt/pdf/docx, unsaved guard), spreadsheet
formulas and error values, slides add/save/pptx/present,
poster add-text/save/PNG, media empty-job validation and honest
no-TTS failure, data load/statistics/chart, code-block Copy
exact + More menu, saved-outputs preview, mobile create/doc/
export with no horizontal overflow.
"""
import gzip
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
HUB = (FE / "js/features/create/hub.js").read_text(encoding="utf-8")
DATA = (FE / "js/features/create/data_analysis.js").read_text(
    encoding="utf-8")
DESIGN = (FE / "js/features/design/design-studio.js").read_text(
    encoding="utf-8")
IMAGE = (FE / "js/features/image/image.js").read_text(encoding="utf-8")
PREVIEW = (FE / "js/shared/artifact_preview.js").read_text(
    encoding="utf-8")
STYLE = (FE / "css/style.css").read_text(encoding="utf-8")
SURFACES = (FE / "css/surfaces.css").read_text(encoding="utf-8")


def test_chart_editor_explains_its_format():
    # Hint + placeholder name the JSON shape with a copyable example.
    assert "chart:" in HUB
    hint = HUB[HUB.index("EDITOR_HINTS"):]
    assert '"rows"' in hint[:hint.index("EDITOR_PLACEHOLDERS")]
    placeholders = HUB[HUB.index("EDITOR_PLACEHOLDERS"):]
    assert "chart:" in placeholders[:placeholders.index("const TEMPLATES")]


def test_chart_preview_guides_instead_of_unavailable():
    block = HUB[HUB.index("else if (type === 'chart')"):]
    block = block[:block.index("type === 'code'")]
    # Empty and invalid chart source get plain guidance in the
    # editor preview, not the chat surface's "unavailable" line.
    assert "Nothing to preview yet" in block
    assert "could not be read as chart data" in block


def test_code_file_export_offers_source_with_language_extension():
    assert "data-export-source" in HUB
    assert "Source file" in HUB
    # Extension comes from the chosen language (python -> .py).
    assert "python: 'py'" in HUB
    assert "downloadText" in HUB


def test_diagram_preview_names_ignored_lines():
    assert "ignored" in PREVIEW
    assert "not drawn" in PREVIEW


def test_data_normalise_label_number_is_true():
    assert "$1,000 / 12% → 1000 / 0.12" in DATA
    assert "1200 / 0.12" not in DATA


def test_preview_hints_do_not_claim_right_on_mobile():
    assert "preview on the right" not in HUB
    assert "appears on the right" not in DESIGN


def test_image_generate_disabled_says_why():
    block = IMAGE[IMAGE.index("function updateGenerationControls()"):]
    block = block[:block.index("function clearCatalog()")]
    assert "goBtn.title" in block
    assert "No image engine connected" in block


def test_present_counter_readable_on_dark_backdrop():
    assert ".slide-present-bar{color:#f5efe4" in SURFACES.replace(" ", "") \
        or "color:#f5efe4" in SURFACES[
            SURFACES.index(".slide-present-bar"):][:200]


def test_design_preview_note_has_padding():
    # RAN judge: the rule lives in surfaces.css (lazy sheet),
    # not eager style.css — pin where it actually is.
    assert ".ds-preview > .settings-hint" in SURFACES


def test_first_load_within_budget():
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [FE / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    files = list(seen) + [FE / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    source_gz = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                    for p in files)
    assert source_gz <= 455_000, source_gz
