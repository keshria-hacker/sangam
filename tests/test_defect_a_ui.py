"""Defect lane A (UI chrome) pins.

Owner screenshots: native welcome language dropdown, missing required
asterisks, dead toast line, model-picker chips overlapped by the group
header, broken More/Tools checkbox, stray focus brackets on message
click, one-sided scroll fade, wide/tall tab bar with visible scrollbar
and a shifting + button, messy expanded composer.

Geometry proven in Chromium against the real backend (1280x800):
language listbox 412x280 inside the viewport, keyboard pick Hindi ->
select value hi -> back to en; asterisks on username/password/confirm
only; toast bar 3px/0.85 shrinking; chips row pinned (elementFromPoint
= filters) with the AUTO group label sticky at the list top; checkbox
18x18 custom in More and Tools; tab strip 37px, + at the same x before
and after opening tabs, list scrollbar none; message click outline
none; format bar inset inside the composer.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"
CSS = (FE / "css" / "style.css").read_text(encoding="utf-8")
WELCOME = (FE / "js/features/auth/welcome.js").read_text(encoding="utf-8")
TOAST = (FE / "js/shared/toast.js").read_text(encoding="utf-8")
UTILS = (FE / "js/shared/utils.js").read_text(encoding="utf-8")
TITLEBAR = (ROOT / "desktop" / "titlebar.py").read_text(encoding="utf-8")


def test_welcome_language_is_custom_listbox():
    assert "auth-lang-picker" in WELCOME
    assert "aria-haspopup', 'listbox'" in WELCOME
    assert "opens-up" in WELCOME  # opens inside the viewport
    assert ".auth-lang-list{position:absolute" in CSS
    assert "max-height:min(280px,42dvh)" in CSS
    # Native select kept only as the hidden form value.
    assert ".auth-lang-native{position:absolute;width:1px" in CSS
    assert "langSelect.dispatchEvent(new Event('change'" in WELCOME


def test_required_asterisk_css_only():
    assert '.auth-field:has(>input[required])>label::after{content:" *"' in CSS


def test_toast_entrance_bar_and_reduced_motion():
    assert "animation:toastIn 240ms" in CSS
    assert ".toast-bar{position:absolute; bottom:0; left:0; height:3px" in CSS
    assert "opacity:.85" in CSS
    assert "@media (prefers-reduced-motion:reduce){.toast{animation:none}" in CSS
    # Resume unpauses the line instead of leaving it frozen.
    assert "bar.style.animationPlayState = 'running'" in TOAST


def test_model_picker_chips_pinned_group_label_sticky():
    # Refine C: chips wrap in their pinned lane instead of hiding sideways.
    assert ".model-provider-filters{display:flex;flex:none;flex-wrap:wrap;position:relative;z-index:2" in CSS
    assert ".model-group-label{position:sticky" in CSS
    assert ".model-list{flex:1 1 auto;min-height:0" in CSS


def test_checkbox_custom_everywhere():
    assert '.query-mode-toggle input,.popover-check input[type="checkbox"]{' in CSS
    assert "width:18px; height:18px" in CSS
    assert ".query-mode-toggle:has(input:checked){border-color:transparent" in CSS


def test_message_click_no_outline_keyboard_ring_kept():
    assert ".chat-scroll:focus:not(:focus-visible)" in CSS
    assert ".chat-scroll:focus-visible" in CSS  # keyboard ring remains


def test_scroll_fade_both_edges():
    assert "export function syncScrollFade" in UTILS
    assert "menu-more-above" in UTILS and "menu-more-below" in UTILS
    assert ".menu-more-above.menu-more-below{mask-image" in CSS
    # Unconditional palette fade removed (clean cut, scrollbar speaks).
    assert ".palette-list{max-height:320px; overflow-y:auto; padding:var(--space-3); scrollbar-width:thin;\n}" in CSS
    assert ".code-block pre{margin:0; overflow:auto; scrollbar-gutter:stable;}" in CSS


def test_tab_bar_slim_stable_plus_hidden_scrollbar():
    assert "overflow:hidden; position:relative;" in CSS  # strip never scrolls
    assert ".tab-list{display:flex; align-items:flex-end; gap:var(--space-2); flex:1 1 auto" in CSS
    assert "scrollbar-width:none" in CSS
    assert "max-width:168px; min-height:32px" in CSS
    assert "--sangam-titlebar-h:36px" in TITLEBAR
    # Drag spacer sits before +, so + stays pinned as tabs open.
    assert "tabStrip.insertBefore(spacer, tabStrip.querySelector('.tab-add'))" in TITLEBAR


def test_composer_polish_no_send_tooltip():
    assert ".format-bar{display:flex;flex-wrap:wrap;align-items:center" in CSS
    html = (FE / "index.html").read_text(encoding="utf-8")
    assert 'id="sendBtn" aria-label="Send message"' in html
    chat = (FE / "js/features/chat/chat.js").read_text(encoding="utf-8")
    assert "btn.removeAttribute('title')" in chat
