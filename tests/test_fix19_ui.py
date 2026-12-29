"""FIX19-UI pins: premium placement, nothing random.

Geometry proven by tests/e2e/probe_fix19_ui.py (real backend +
Chromium, 1440/390, internal shots only). Measured before at
1440px: tab picker x89 (over the sidebar) vs its "+" trigger x373;
model-menu search square-cornered (radius 0, full-bleed 378x46)
over the menu's 14px radius, plus a 6px status dot at each row's
right edge repeating the group header's status; slash-menu right
labels (up to 185px) squeezed descriptions into 64px rows beside
48px rows; sources panel select/search/buttons 12px, search 29px
beside 36px controls, Clear/Done equal weight; chat-tools row
floating right with no header edge; tab-close glyph 11px in its
28px target; sidebar chat rows 52px for one line of title;
follow-up chips inside the composer grew it 100px -> 142px.
Phone composer 374x134 unchanged (all rules >=641px).
"""
import gzip
import re
from pathlib import Path

from tests.ui_styles import SURFACES

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"
CSS = (FE / "css" / "style.css").read_text(encoding="utf-8")
BLOCK = CSS[CSS.index("FIX19-UI: premium placement"):
            CSS.index("FIX44-A:")]  # P51B86-G: FIX20 marker stripped; FIX44-A now follows this block
TABS = (FE / "js/features/tabs/tabs.js").read_text(encoding="utf-8")


def test_block_desktop_only_and_brace_balanced():
    clean = re.sub(r"/\*.*?\*/", "", CSS, flags=re.S)
    assert clean.count("{") == clean.count("}")
    head = re.sub(r"/\*.*?\*/", "",
                  CSS[:CSS.index("FIX19-UI: premium placement")],
                  flags=re.S)
    assert head.count("{") - head.count("}") == 0
    assert "@media (min-width:641px){" in BLOCK
    assert "max-width" not in BLOCK.split("*/", 1)[1]


def test_tab_picker_anchors_to_trigger_left_edge():
    assert "Math.min(buttonRect.left," in TABS
    assert "buttonRect.right - picker.offsetWidth" not in TABS


def test_model_menu_corners_clipped_and_one_dot():
    assert ".model-dropdown{overflow:hidden;}" in BLOCK
    assert ".model-dropdown-search{border-radius:var(--radius-md)" \
        " var(--radius-md) 0 0;}" in BLOCK
    assert ".tab-picker-search{border-radius:var(--radius-sm);}" in BLOCK
    # Seam: status dot kept — Key linked/local/not-linked is
    # per-row meaning, not decoration.
    assert ".model-option .status-dot{display:none;}" not in BLOCK


def test_slash_rows_one_height():
    # The right label repeats the /command's mode; hiding it on
    # desktop lets every description sit on one line. Trigger menus
    # keep their kind label (not scoped here).
    assert ".slash-menu .slash-item-label{display:none;}" in SURFACES
    assert ".trigger-menu .slash-item-label" not in BLOCK


def test_sources_panel_control_rhythm_and_one_primary():
    assert ".nb-source-picker [data-note-picker-search]" \
        "{min-height:36px;}" in SURFACES
    assert ".nb-source-picker [data-note-picker-search]{font-size:var(--text-sm);}" in SURFACES
    assert "#nbPickerDone{background:var(--accent);" in BLOCK
    assert "color:var(--on-accent);" in BLOCK


def test_chat_tools_header_edge_and_tab_close_glyph():
    assert ".chat-compare-bar{border-bottom:1px solid" \
        " var(--border-soft);" in BLOCK
    assert ".tab .tab-close{font-size:var(--text-meta);}" in BLOCK


def test_sidebar_chat_rows_and_followups_above_composer():
    assert ".chat-item{padding-block:var(--space-2);}" in BLOCK
    # Seam: chips in flow, never an absolute overlay intercepting
    # the last reply's message actions.
    assert ".chat-followups{position:absolute" not in BLOCK
    # Hidden still means gone (earlier rule, higher specificity).
    assert ".chat-followups[hidden]{display:none;}" in CSS


def test_first_load_stays_under_target():
    # Budget 455,000 unchanged; measured 453,623 merged FIX26 seam
    # (450,000 was a stretch target rounds 24-25 growth passed).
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
    assert source_gz < 455_000, source_gz
