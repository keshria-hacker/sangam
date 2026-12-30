"""Phase 6 P6-B accessibility pins.

Static pins for the CSS/HTML/JS contracts the real-Chromium probe
(tests/e2e/probe_p6_b_accessibility.py) verifies behaviourally:
focus-ring contrast, 24px hit areas (tab close, sidebar hint link,
graph nodes), 16px checkboxes, dimmed-text contrast (message time,
settings reset, disabled automation cards), named automation card
controls, auth error association, profile popup dialog semantics,
mode-popover arrow keys, specific loading/error live regions in the
Agents/Automations lists, high-contrast token completeness, and the
Theme Studio accent-as-text contrast pair.
"""
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8") + (ROOT / "mainfiles/frontend/css/surfaces.css").read_text(encoding="utf-8")  # fix20 seam: surface rules live in surfaces.css
INDEX = (ROOT / "mainfiles/frontend/index.html").read_text(encoding="utf-8")


def _js(rel):
    return (ROOT / "mainfiles/frontend/js" / rel).read_text(encoding="utf-8")


def _rule(selector):
    m = re.search(re.escape(selector) + r"\{([^}]*)\}", CSS)
    assert m, f"missing rule {selector}"
    return m.group(1)


def test_focus_ring_alpha_clears_non_text_contrast():
    # Light .45 alpha measured 1.95:1 on the page ground; dark .6 was
    # 3.39:1. Both themes now use an alpha whose blended ring clears
    # the 3:1 non-text minimum for every accent preset.
    alphas = re.findall(r"--focus-ring:rgba\(var\(--accent-rgb\),\.(\d+)\)", CSS)
    assert len(alphas) == 2
    assert all(float("0." + a) >= 0.75 for a in alphas), alphas


def test_tab_close_desktop_hit_area_24px():
    # H seam re-pin: close is absolutely placed in the tab now, and a
    # later rule grows it to 24px with a -6px hit halo (36px target).
    assert "position:absolute" in _rule(".tab .tab-close")
    assert "inset:-2px" in _rule(".tab .tab-close::after")
    assert ".tab .tab-close{width:24px; height:24px;}" in CSS
    assert ".tab .tab-close::after{inset:-6px;}" in CSS


def test_sidebar_hint_link_hit_height():
    rule = _rule(".sidebar-empty-hint-link")
    assert "padding:var(--space-3)" in rule
    assert "margin:calc(var(--space-3) * -1)" in rule


def test_checkbox_radio_16px_with_accent():
    rule = _rule('input[type="checkbox"],input[type="radio"]')
    assert "width:16px" in rule and "height:16px" in rule
    assert "accent-color:var(--accent)" in rule
    # The switch's hidden input keeps its 1px box (later, more specific).
    assert "width:1px" in _rule(".switch input")


def test_dimmed_text_not_below_contrast():
    assert "opacity:1" in _rule(".msg:hover .msg-time,.msg:focus-within .msg-time")
    reset = re.search(
        r"\.sp-setting-row:hover \.sp-reset-btn[^{]*\{([^}]*)\}", CSS)
    assert reset and "opacity:1" in reset.group(1)
    disabled = _rule(".automations .auto-disabled")
    assert "opacity" not in disabled
    assert "border-style:dashed" in disabled


def test_graph_node_hit_area_and_focus_stroke():
    js = _js("features/knowledge/knowledge.js")
    assert "kn-node-hit" in js
    assert "setAttribute('r', Math.min(34, 22 / scale))" in js  # RT-E: 44px phone touch target
    assert "var(--focus-ring)" in _rule(".kn-node:focus-visible")  # tokenised focus stroke (P51B87-G)


def test_automation_card_controls_named_with_item():
    js = _js("features/automations/ui.js")
    for label in ("Trigger ${escapeHtml(t.name)} on",
                  "Automation ${escapeHtml(a.name)} on",
                  "Connection ${escapeHtml(it.name)} on",
                  "Delete trigger ${escapeHtml(t.name)}",
                  "Delete automation ${escapeHtml(a.name)}",
                  "Delete connection ${escapeHtml(it.name)}"):
        assert label in js, label


def test_auth_errors_associated_and_focused():
    js = _js("features/auth/auth.js")
    assert "function showAuthError(" in js
    assert "aria-invalid" in js and "aria-describedby" in js
    # Every error site routes through the helper (no bare textContent
    # writes to the three error elements left).
    assert not re.search(r"auth(Forgot|Reset)?Error\.textContent =", js)
    assert 'id="authResetSuccess" role="status"' in INDEX


def test_profile_popup_is_labelled_dialog_with_arrows():
    assert 'id="profilePopup" role="dialog" aria-modal="true" aria-label="Account"' in INDEX
    js = _js("features/auth/auth.js")
    assert "ArrowDown" in js and "ArrowUp" in js


def test_mode_popover_arrow_keys():
    js = _js("features/composer/popovers.js")
    assert "ArrowDown" in js and "popover-option" in js


def test_primary_lists_loading_and_error_live_regions():
    hub = _js("features/agents/hub.js")
    # FIX6: agents loading is a skeleton label (helper renders it
    # in an sr-only role=status span); the rest stay literal.
    assert "'Loading agents…'" in hub
    for text in ("Loading templates…",
                 "Loading repository workers…", "Loading routines…"):
        assert f'role="status">{text}' in hub, text
    assert 'role="alert">Could not load agents:' in hub
    auto = _js("features/automations/ui.js")
    for text in ("Loading automations…", "Loading triggers…",
                 "Loading connections…"):
        assert f"'{text}'" in auto, text  # skeleton label, sr-only status
    # P38-UI31: one loadError helper renders the alert for every list.
    assert 'role="alert">Could not load ${what}:' in auto
    assert "loadError(wrap, 'automations'" in auto
    assert "loadError(wrap, 'triggers'" in auto


def test_high_contrast_tokens_complete():
    m = re.search(r":root\[data-high-contrast\]\{([^}]*)\}", CSS)
    assert m
    block = m.group(1)
    for token in ("--bg-base:", "--bg-hover:", "--bg-active:",
                  "--input-bg:", "--user-bubble:", "--on-accent:",
                  "--accent-soft:", "--text-disabled:", "--focus-ring:"):
        assert token in block, token


def test_accent_as_text_contrast_pair():
    module = (ROOT / "mainfiles/frontend/js/shared/saved_themes.js").as_uri()
    script = f"""
import {{ checkThemeContrastPairs }} from '{module}';
const yellow = checkThemeContrastPairs(
  {{accent: '#FFFF00', onAccent: '#000000', bgBase: '#F4F1EA'}});
const amber = checkThemeContrastPairs(
  {{accent: '#96501A', onAccent: '#FFF9F0', bgBase: '#F4F1EA'}});
console.log(JSON.stringify({{yellow, amber}}));
"""
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        capture_output=True, text=True, timeout=60, check=True)
    import json
    data = json.loads(out.stdout)
    yellow_text = [p for p in data["yellow"] if p["pair"] == "accent-text"]
    assert yellow_text and yellow_text[0]["passes"] is False
    assert yellow_text[0]["ratio"] < 1.2
    amber_text = [p for p in data["amber"] if p["pair"] == "accent-text"]
    assert amber_text and amber_text[0]["passes"] is True
    studio = _js("features/settings/theme_tokens.js")
    # H5: links use the ink-mixed --accent-text, not the raw accent;
    # the warning names links/selected words and accent marks.
    assert "links and selected words on the page background" in studio
    assert "accent marks (selected outlines and progress)" in studio
