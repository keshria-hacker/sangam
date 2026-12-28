"""Round AM lane D: create journeys — downloads whole + honest,
double-click guards, plain errors.

Defects reproduced before fixing:
- Poster download snapshots the page, but edits made while it
  renders were silently not in the file: the success toast only
  said "Downloaded <name>" (diagram/hub exports name the earlier
  version; poster editing is not blocked while downloading).
- Research double-check verdicts shown on the page were missing
  from every download (Markdown/Word/PDF built from the job
  alone), so the file silently dropped what the page showed.
- Diagram Apply brand sat in the one-operation-at-a-time button
  list but never took that guard, so a double-click (or Save/Open
  beside it) raced it; and typing while it applied silently
  dropped the brand with no word said.
- Design-studio Download HTML stayed live while a generate/refine
  run was rewriting the design, so it could save a half-written
  or earlier design with a plain "HTML downloaded."
- Gallery image download succeeded in silence, unlike the
  attach beside it and every neighbouring download.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_poster_download_names_edits_made_while_rendering():
    poster = _read("js/features/design/poster-canvas.js")
    download = poster.split("async function download(kind)")[1].split(
        "$('[data-poster-png]')")[0]
    # The snapshot is compared with the page as it stands when
    # the file lands, and newer changes are named, not hidden.
    assert "designJson()" in download.split("downloadBlob")[1]
    assert "earlier poster" in download
    assert "snapshotTitle" in download.split("downloadBlob")[1]


def test_research_download_carries_double_check_verdicts():
    research = _read("js/features/knowledge/research.js")
    display = research.split("function display(job)")[1]
    # Verdicts are remembered for this report...
    assert "doubleCheckLines" in display
    check = display.split("Double-check report claims")[1].split(
        "if (job.report) {")[0]
    assert "doubleCheckLines =" in check
    # ...and joined into the markdown every format downloads,
    # before any format branch uses it.
    row = display.split("const row = document.createElement('div');")[1]
    assert "doubleCheckLines" in row
    assert row.index("doubleCheckLines") < row.index("format === 'md'")
    assert "## Double-check" in row


def test_diagram_apply_brand_takes_the_operation_guard():
    diag = _read("js/features/create/diagrams.js")
    apply_brand = diag.split(
        "querySelector('[data-diag-apply-brand]')")[1].split(
        "[data-diag-lint]")[0]
    # One operation at a time, like Save/Open/import beside it:
    # the guard is taken before the request and released after.
    assert "setOpBusy(true)" in apply_brand
    assert apply_brand.index("setOpBusy(true)") < apply_brand.index(
        "post('/diagrams/brands/apply'")
    assert "finally" in apply_brand
    assert "setOpBusy(false)" in apply_brand
    # Typing while it applies keeps the newer words and says
    # the brand was not applied, instead of silence.
    assert "Brand not applied" in apply_brand


def test_design_download_refused_while_run_rewrites_it():
    design = _read("js/features/design/design-studio.js")
    download = design.split("downloadBtn.addEventListener('click'")[1]
    # A generate/refine run (abort set) blocks the download with
    # plain words before any fetch, so no half-written or
    # earlier design is saved as if it were the finished one.
    assert "abort" in download.split("apiFetch")[0]
    assert "still being made" in download.split("apiFetch")[0]
    assert "Nothing was downloaded" in download.split("apiFetch")[0]


def test_gallery_download_says_it_downloaded():
    image = _read("js/features/image/image.js")
    download = image.split('[data-act="download"]')[1].split(
        "function recipeRows")[0]
    assert "Downloaded" in download
    # The name that landed is the name said.
    assert "a.download" in download.split("Downloaded")[0] or \
        "${" in download.split("Downloaded")[1][:80]
