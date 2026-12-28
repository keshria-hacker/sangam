"""Round AL lane D: create journeys — downloads whole + honest,
double-click guards, plain errors.

Defects reproduced before fixing:
- Diagram exports always downloaded as diagram.png/.svg/.mmd
  even when the diagram had a name beside the buttons (motion,
  poster and research downloads already carry the title), the
  client PNG export had no in-flight guard so a double-click
  downloaded twice, edits made while the PNG rendered were
  silently not in the file, and client SVG/PNG said nothing on
  success unlike every neighbouring download.
- Research Word/PDF export created a brand-new saved document
  on every click — exporting Word then PDF, or retrying after a
  failed export, left duplicate copies of the same report in
  Create -> Documents with no word said.
- The document source-file export bypassed the one-export-at-a
  -time guard the format exports beside it share, so it could
  run twice / alongside a format export, and typing while it
  ran was never named (format exports name the stale words).
- The writing reader-pass report had no Copy, unlike the
  rewrite/citation/comments/cleaned results beside it, so the
  whole report had to be selected by hand.
- Attaching a gallery image to Chat had no in-flight guard, so
  a double-click attached the same image twice.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_diagram_exports_carry_the_diagram_name():
    diag = _read("js/features/create/diagrams.js")
    # One slug from the name field (own letters kept, like the
    # poster download), falling back to plain "diagram".
    assert "diagramFileBase" in diag
    assert "data-diag-name" in diag.split("diagramFileBase")[1][:600]
    for ext in ("mmd", "svg", "png"):
        # RAO-D: the async PNG snapshots the base first so a
        # rename while exporting can be named; same slug.
        assert f"diagramFileBase()}}.{ext}" in diag or \
            f"diagramFileBase() + '.{ext}'" in diag or \
            f"${{diagramFileBase()}}.{ext}" in diag or \
            f"${{exportedBase}}.{ext}" in diag
    # No export still hard-codes the generic name.
    assert "download('diagram." not in diag
    assert "'diagram.png' : 'diagram.svg'" not in diag


def test_diagram_png_export_guarded_and_honest():
    diag = _read("js/features/create/diagrams.js")
    png = diag.split("[data-diag-export-png]")[1].split(
        "mountTweaksPanel")[0]
    # Second click while rendering is refused; the button is
    # restored on every exit path.
    assert "pngExporting" in png
    assert png.index("pngExporting") < png.index("new Image()")
    # Words typed while it renders are named, not silently
    # missing from the file; success is said in plain words.
    assert "earlier diagram" in png
    assert "downloaded" in png
    svg = diag.split("[data-diag-export-svg]")[1].split(
        "[data-diag-export-svg2]")[0]
    assert "downloaded" in svg


def test_research_export_reuses_one_saved_document():
    research = _read("js/features/knowledge/research.js")
    row = research.split("const row = document.createElement('div');")[1] \
        .split("if (job.sections?.length)")[0]
    # The saved copy is remembered for this report and reused
    # for the next format / retry instead of duplicated.
    assert "savedArtifactId" in row
    assert row.index("savedArtifactId") < row.index("apiPost('/artifacts'")
    assert "savedArtifactId = artifact.id" in row
    # A saved copy that is gone is recreated once, plainly
    # still one document, not a silent duplicate pile.
    assert "savedArtifactId = ''" in row


def test_source_export_shares_the_export_guard():
    hub = _read("js/features/create/hub.js")
    src = hub.split("[data-export-source]')?.addEventListener")[1] \
        .split("exportMenu?.querySelectorAll('[data-export]')")[0]
    assert "exportingArtifact" in src
    assert src.index("exportingArtifact") < src.index("downloadText")
    # Words typed while it ran are named like format exports.
    assert "earlier words" in src
    # The guard is released even when the download fails.
    assert "finally" in src
    assert "exportingArtifact = false" in src


def test_reader_pass_report_can_be_copied_whole():
    writing = _read("js/features/create/writing_studio.js")
    reader = writing.split("[data-ws-reader-run]")[1].split(
        "// ---- 1. Clean pasted text")[0]
    assert "data-ws-reader-copy" in reader
    assert "Copy reader report" in reader
    # Copy carries the whole shown report: skim, every passage,
    # quit-risk and the honest note — not just the headline.
    for part in ("skim", "attention", "quit", "note"):
        assert part in reader.split("data-ws-reader-copy")[-1]


def test_gallery_attach_refuses_second_click():
    image = _read("js/features/image/image.js")
    attach = image.split('[data-act="attach"]')[1].split(
        '[data-act="remove"]')[0]
    assert "disabled" in attach
    assert attach.index("disabled") < attach.index("switchTab")
