"""FIX5-SCREENS static pins: CLS, scroll/title/caret, plain states.

Behaviour is proven by tests/e2e/probe_fix5_screens.py (Chromium,
desktop + mobile, normal and slow-API). These pins keep the measured
mechanisms from silently regressing.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"
CSS = (FE / "css" / "style.css").read_text(encoding="utf-8")
SURFACE = (FE / "js" / "shared" / "surface.js").read_text(encoding="utf-8")
SECTION_TABS = (FE / "js" / "shared" / "section_tabs.js").read_text(encoding="utf-8")
TABS = (FE / "js" / "features" / "tabs" / "tabs.js").read_text(encoding="utf-8")
KN = (FE / "js" / "features" / "knowledge" / "knowledge.js").read_text(encoding="utf-8")


def test_surface_enhances_before_paint_not_after_60ms():
    # The 60 ms debounce painted the raw render (duplicate title,
    # uncollapsed prose, one-line Loading) then restructured it:
    # measured CLS Email 0.068 / Night 0.057 from that one pass.
    assert "setTimeout(run, 60)" not in SURFACE
    assert "const observer = new MutationObserver(run);" in SURFACE
    assert "observer.takeRecords();" in SURFACE


def test_dedicated_status_lines_keep_plain_words():
    # aria-live status lines settle empty; skeletonising them grew
    # 19px -> 62px then collapsed, bouncing the form below twice.
    assert "el.hasAttribute('aria-live')" in SURFACE
    assert "if (dedicated) continue;" in SURFACE


def test_inline_skeleton_two_lines():
    # 62px skeleton collapsing to a 19px empty state was a repeated
    # CLS source; two lines settle closer to the empty state.
    assert "repeat(2)" in SURFACE
    assert "repeat(3)" not in SURFACE


def test_knowledge_header_and_files_mount_reserves():
    assert "#knStats{flex:1 1 100%;}" in CSS
    assert "filesMount.setAttribute('data-kn-mount', 'files');" in KN
    assert '[data-kn-mount="files"]:has(>p:only-child){min-height:35.5rem;}' in CSS
    assert '[data-kn-mount="files"]:has(>p:only-child){min-height:21.5rem;}' in CSS
    assert "[data-project-status]{min-height:1.2em;}" in CSS


def test_image_availability_and_diagrams_picker_reserves():
    assert ".image-studio-form .image-avail-row{flex-wrap:nowrap;min-height:3.6rem;}" in CSS
    assert "[data-diag-picker]:has(>p:only-child){min-height:20.5rem;}" in CSS


def test_auth_loading_card_width_fixed():
    assert ".auth-loading{width:min(92vw,26rem);box-sizing:border-box;}" in CSS
    assert ".auth-loading-sub{min-height:2.8em;}" in CSS


def test_per_section_scroll_save_restore():
    assert "const scrollBySection = new Map();" in SECTION_TABS
    assert "scrollBySection.set(selected.dataset[key], scroller.scrollTop);" in SECTION_TABS
    assert "scroller.scrollTop = scrollBySection.get(id) || 0;" in SECTION_TABS


def test_section_title_names_screen():
    assert "destTab.sectionTitle = feat.title;" in TABS
    assert "document.title = `${tab.sectionTitle || tab.title} — Sangam`;" in TABS
    assert "sangam:section-selected" in SECTION_TABS
    assert "sangam:section-selected" in TABS
    # Nested strips must not rename the screen.
    assert "panelAncestor.classList.contains('tool-tab-body')" in SECTION_TABS


def test_caret_place_per_tab():
    assert "const savedFocusByTab = new Map();" in TABS
    assert "savedFocusByTab.set(activeTabId," in TABS
    assert "savedFocusByTab.get(tabId) || (isMain ? savedTypingFocus : null)" in TABS


def test_security_error_detail_never_reaches_screen():
    security = (FE / "js" / "features" / "security" / "security.js").read_text(encoding="utf-8")
    assert "return (err && err.message)" in security
    assert "err.detail || err.message" not in security


def test_diagrams_stage_stable_height():
    assert ".diag-stage .diagrams-preview{height:18rem;}" in CSS
    assert ".diag-stage [data-diag-tweaks]{min-height:3.9rem;}" in CSS
    assert "[data-diag-saved-status]{min-height:1.2em;}" in CSS
