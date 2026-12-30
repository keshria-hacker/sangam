"""FIX3-SCREENS-SMOOTH: screen smoothness defect hunt (fix-and-perfect
round 3; phases stopped, no new features).

Sweep evidence (fresh + filled + simulated-500 + slow, desktop 1280 +
mobile 390, every destination and all 30 feature sections, Chromium):
first-open CLS reached 0.53 (Library), 0.65 (Tool servers mobile),
0.39 (Workflows mobile); Library tab switches cost 360-499ms with
469ms long tasks (card walls laid out in full); scroll position
leaked between tabs through the shared scroller and a section change
landed mid-page; the browser title stayed stale on tool tabs;
showTool stole focus from a half-typed composer draft; re-opening
Settings > Models wiped a typed settings search; 500 response detail
reached the screen verbatim on Work screens; phone chrome targets
outside the tool body sat under 44px (tab close 40, Format pill 14px
wide, token counter 24, composer textarea 32). Static pins here;
behaviour in tests/e2e/probe_fix3_screens.py.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


CSS = _read("css/style.css")
TABS = _read("js/features/tabs/tabs.js")
SETTINGS = _read("js/features/settings/settings_page.js")
HTTP = _read("js/shared/http.js")
HOME = _read("js/features/home/home.js")
TOAST = _read("js/shared/toast.js")


def test_scrollers_reserve_scrollbar_gutter():
    # RAY judge: .settings-body is dead (no live markup);
    # reclaimed from the eager sheet, scrollers keep gutter.
    assert ".tool-view-body,.chat-scroll,.chat-history{scrollbar-gutter:stable;}" in CSS


def test_card_walls_skip_offscreen_layout():
    # FIX29-C: intrinsic estimate 11rem -> 15rem (measured card
    # medians 179-478px across widths; 176px under-reserved and
    # jumped on scroll).
    # RAY judge: lib-card rule lives in lazy surfaces.css,
    # sg-card in eager style.css (combined pin was stale).
    assert ".sg-card{content-visibility:auto;contain-intrinsic-size:auto 15rem;}" in CSS
    assert ".lib-card{content-visibility:auto;contain-intrinsic-size:auto 15rem;}" in _read("css/surfaces.css")


def test_cls_reserves_are_loading_state_only():
    for reserve in ("#libSkillList:has(>p:only-child){min-height:min(78rem,115dvh);}",
                    "[data-ref-list]:has(>p:only-child){min-height:115dvh;}",
                    "[data-mcp-catalogue]:has(>p:only-child){min-height:min(40rem,110dvh);}",
                    "#wfTemplates:has(>p:only-child){min-height:min(52rem,115dvh);}",
                    "#dqTemplates{min-height:min(28rem,110dvh);}",
                    "#needsYou{min-height:3.5rem;}",
                    "[data-kn-mount]:has(>p:only-child){min-height:min(42rem,110dvh);}"):
        assert reserve in CSS, reserve


def test_home_setup_banner_does_not_insert_above_settled_content():
    assert '#homeSetup:not([data-setup-settled]):not([data-setup-known="linked"]){min-height:8.5rem;}' in CSS
    assert "sangam-home-setup-known" in HOME
    assert "setupEl.dataset.setupSettled = 'true';" in HOME


def test_coarse_chrome_targets_reach_44px():
    assert ".tab .tab-close{width:44px;height:44px;min-width:44px;min-height:44px;}" in CSS
    assert ".composer-controls .pill-control{min-width:44px;flex:none;}" in CSS
    assert ".composer-meta .token-counter{min-height:44px;margin-top:calc(var(--space-5) * -1);margin-bottom:calc(var(--space-5) * -1);}" in CSS
    assert ".composer-textarea{min-height:44px;}" in CSS


def test_send_button_focus_is_visible():
    assert ".send-btn:focus-visible{outline:3px solid var(--focus-ring);outline-offset:2px;}" in CSS


def test_show_tool_never_steals_typing_focus():
    body = TABS.split("export function showTool(requested)")[1][:1200]
    assert "const typing = active && (active.isContentEditable" in body
    assert "savedTypingFocus = {" in body


def test_per_tab_scroll_save_restore_and_section_top():
    assert "outgoing.scrollTop = body.scrollTop;" in TABS
    assert "body.scrollTop = incoming.scrollTop || 0;" in TABS
    # FIX5-SCREENS superseded the sectionChanged reset: per-section
    # scroll is saved/restored in wireSectionTabs select() instead.
    assert "scrollBySection" in (ROOT / "mainfiles/frontend/js/shared/section_tabs.js").read_text(encoding="utf-8")


def test_document_title_names_the_open_tab():
    # FIX5-SCREENS: section title wins over destination title.
    assert "document.title = `${tab.sectionTitle || tab.title} — Sangam`;" in TABS
    assert "savedChatTitle" in TABS


def test_settings_reopen_keeps_typed_search():
    body = SETTINGS.split("registerSectionActivator('settings'")[1][:900]
    assert "activeSection !== 'model-catalog'" in body
    assert "activeSection !== target.id" in body


def test_server_error_detail_never_reaches_the_screen():
    assert "const generic = status >= 500" in HTTP


def test_focused_toast_dismissal_returns_focus():
    assert "const returnFocus = document.activeElement;" in TOAST
    assert "returnFocus.focus({ preventScroll: true });" in TOAST


def test_section_activation_polls_per_frame_not_120ms():
    assert "tab.sectionTimer = requestAnimationFrame(attempt);" in TABS
