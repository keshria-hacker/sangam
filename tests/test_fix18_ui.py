"""FIX18-UI pins: one welcome edge, thinking chevron cascade,
search-row focus ring, menu scroll fades, selected palette mode,
sidebar empty/filter, format type, chat-tools text row, menu
exclusivity (tab-add click must reach profile outside-close).

Geometry proven by tests/e2e/probe_fix18_ui.py (real backend +
Chromium, 1440/1024/768/390, internal shots only): suggestion grid
620px + hints 723px vs composer 788px at 1440 (337/306/296 left
edges at 1024); chevron rgb(98,64,176) 12px; follow-up chip clipped
36px at the composer edge; model/slash/tab-picker rows sliced at
the menu bottom; palette modes both filled, selected only outlined;
profile menu stayed open under the tab picker. Phone composer
374x134 unchanged.
"""
import gzip
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"
CSS = (FE / "css" / "style.css").read_text(encoding="utf-8")
BLOCK = CSS[CSS.index("FIX18-UI: search-row focus"):]
SURFACES = (FE / "css" / "surfaces.css").read_text(encoding="utf-8")  # RBA-F


def test_block_brace_balanced_and_phone_safe():
    clean = re.sub(r"/\*.*?\*/", "", CSS, flags=re.S)
    assert clean.count("{") == clean.count("}")
    head = re.sub(r"/\*.*?\*/", "",
                  CSS[:CSS.index("FIX18-UI: search-row focus")],
                  flags=re.S)
    assert head.count("{") - head.count("}") == 0
    block = BLOCK.split("FIX19-UI", 1)[0]  # P51B89-C: BLOCK runs to EOF now
    assert "max-width:480px" not in block
    assert "max-width:640px" not in block


def test_thinking_chevron_not_reasoning_purple():
    # .msg-reasoning summary i (purple, 12px) beat .thinking-chevron
    # (tertiary, 9px) on specificity; the scoped selector wins.
    assert ".msg-thinking .thinking-chevron{" \
        "font-size:var(--text-micro);" in CSS
    assert "color:var(--text-tertiary);" in \
        CSS[CSS.index(".msg-thinking .thinking-chevron{"):][:160]


def test_welcome_group_one_edge():
    assert ".suggestion-grid{display:grid;" in CSS
    grid = CSS[CSS.index(".suggestion-grid{display:grid;"):][:200]
    assert "max-width:none" in grid
    assert ".onboarding-hint{width:100%; max-width:none;" in CSS
    assert "justify-content:space-between; width:100%;}" in CSS
    assert ".welcome-screen{padding-inline:0;}" in BLOCK


def test_followup_chip_fades_not_slices():
    assert "mask-image:linear-gradient(90deg,black " \
        "calc(100% - 56px),transparent);}" in CSS  # P51B89-C: #000 -> black


def test_search_row_owns_focus_ring():
    for sel in (".model-dropdown-search input:focus-visible",
                ".palette-input-wrap input:focus-visible",
                ".tab-picker-search input:focus-visible",
                ".sidebar-search input:focus-visible"):
        assert sel in BLOCK
    # RAX judge: skills search focus moved to the lazy
    # sheet with its base (skills cannot match first paint).
    surfaces = (FE / "css" / "surfaces.css").read_text(
        encoding="utf-8")
    assert ".skills-search-wrap input:focus-visible" in surfaces
    assert ".skills-search-wrap:focus-within" in surfaces
    assert "box-shadow:inset 0 0 0 2px var(--focus-ring);}" in BLOCK


def test_palette_selected_mode_is_filled():
    assert '.palette-modes button[aria-pressed="true"]' \
        "{background:var(--accent);" in SURFACES
    assert "color:var(--on-accent);}" in CSS


def test_sidebar_empty_left_and_filter_not_box_in_box():
    assert ".sidebar-empty-hint{padding:0 var(--space-5); " \
        "text-align:start;" in CSS  # P51B89-C: logical alignment (RTL)
    assert ".chat-history .no-results{text-align:left;" in BLOCK
    filt = CSS[CSS.index(".sidebar-search-filter{"):][:420]
    assert "border:1px solid transparent;" in filt


def test_format_bar_chosen_type_and_radius():
    assert ".format-bar-btn{display:inline-flex;align-items:center;justify-content:center;background:none;border:none;" in SURFACES
    btn = SURFACES[SURFACES.index(".format-bar-btn{display:inline-flex;"):][:340]
    assert "border-radius:var(--radius-sm);" in btn
    assert "font-size:var(--text-sm);" in btn


def test_menu_scroll_fades_and_tab_picker_radius():
    # One consolidated both-edge fade rule set (defect lane A).
    assert ".menu-more-above.menu-more-below{mask-image" in CSS
    assert ".tab-picker-menu{min-width:min(320px, " \
        "calc(100vw - 16px));\n  border-radius:var(--radius-md);}" in SURFACES


def test_chat_tools_one_text_row_and_toast_close():
    assert ".chat-compare-bar .chat-tool-btn i{display:none;}" in BLOCK
    close = CSS[CSS.index(".toast-close{\n"):][:320]
    assert "font-size:var(--text-meta);" in close


def test_tab_add_click_reaches_outside_close():
    tabs = (FE / "js/features/tabs/tabs.js").read_text(encoding="utf-8")
    handler = tabs[tabs.index("addButton?.addEventListener('click'"):][:420]
    assert "stopPropagation" not in handler.split("openTabPicker();")[0] \
        .replace("No stopPropagation", "")
    assert "openTabPicker();" in handler


def test_first_load_budget():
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
