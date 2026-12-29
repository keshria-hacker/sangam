"""FIX46-H pins: open-source design-apps reference toolkit.

Mechanism-only adaptations in lazy per-tab JS + lazy surfaces.css
(first-load 453,226 B gz at base, unchanged by this round); verification in
docs/planning/fix46/REFERENCES-DESIGN-APPS.md. No upstream code,
names or branding inside Sangam UI. Copyleft references
(MPL/GPL/AGPL) contributed mechanisms only; MeltKit verified paid
proprietary and record-only.
"""
import gzip
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
POSTER = (FE / "js/features/design/poster-canvas.js").read_text(
    encoding="utf-8")
IMAGE = (FE / "js/features/image/image.js").read_text(encoding="utf-8")
DESIGN = (FE / "js/features/design/design-studio.js").read_text(
    encoding="utf-8")
SURF = (FE / "css/surfaces.css").read_text(encoding="utf-8")
SECTION = SURF[SURF.index("/* FIX46-H design-apps"):]


def test_poster_word_readability_verdict():
    # Plain verdict where the colour is chosen, WCAG thresholds.
    assert "posterTextReadability(layer.color, design.background)" \
        in POSTER
    assert "ratio >= 4.5" in POSTER and "ratio >= 3" in POSTER
    assert "Readable on the page colour" in POSTER
    assert "Only readable as large words" in POSTER
    assert "Too faint on the page colour" in POSTER
    # Transparent page: honest, not a fake ratio.
    assert "depends on where you place the poster" in POSTER
    assert 'data-poster-readability role="status"' in POSTER
    # Reuses the shared WCAG helper, no second formula.
    assert "contrastRatio, parseColorToRgb" in POSTER


def test_poster_guide_grid_view_only():
    assert 'data-poster-grid aria-pressed="false"' in POSTER
    assert "it never downloads" in POSTER
    assert "poster-grid-overlay" in POSTER
    assert "showGrid = false; // view-only" in POSTER
    # Grid state is not part of the saved design JSON.
    assert "showGrid" not in POSTER.split("function blankDesign")[1] \
        .split("function starterDesign")[0]
    assert ".poster-grid-overlay{position:absolute;inset:0;" \
        "pointer-events:none;" in SECTION


def test_gallery_transparency_checkerboard():
    assert ".gallery-item img{background:repeating-conic-gradient(" \
        in SECTION


def test_make_bigger_plain_and_honest():
    assert "Make bigger 1.5×" in IMAGE and "Make bigger 2×" in IMAGE
    assert ">Upscale</button>" not in IMAGE
    assert "otherwise a plain resize on this device" in IMAGE


def test_design_export_honesty():
    assert "Download gives one HTML file you own" in DESIGN
    assert "stay as links in that file" in DESIGN


def test_no_reference_branding_in_frontend():
    names = ("openpencil", "penpot", "open design", "graphite",
             "krita", "excalidraw", "pixelorama", "upscayl",
             "meltkit")
    for path in FE.rglob("*"):
        if path.suffix in (".css", ".js", ".html") and \
                "vendor" not in path.parts:
            text = path.read_text(errors="ignore",
                                  encoding="utf-8").lower()
            # A supported file extension is not UI branding.
            if path == FE / "js/shared/downloads.js":
                text = text.replace("'excalidraw', 'drawio'", "")
            for name in names:
                # Pre-existing file-format interoperability label in
                # diagrams.js (.excalidraw import/export) is a format
                # name, not branding added by this round.
                if name == "excalidraw" and path.name == "diagrams.js":
                    continue
                assert name not in text, (name, path)


def test_first_load_budget_unchanged():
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
    assert source_gz <= 455_000, source_gz  # P51B89-A budget invariant
