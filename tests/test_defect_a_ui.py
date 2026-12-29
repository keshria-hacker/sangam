"""Defect lane A (UI chrome) pins.

Owner screenshots: native welcome language dropdown, missing required
asterisks, dead toast line, model-picker chips overlapped by the group
header, broken More/Tools checkbox, stray focus brackets on message
click, one-sided scroll fade, wide/tall tab bar with visible scrollbar
and a shifting + button, messy expanded composer.

Geometry proven in Chromium against the real backend (1280x800):
language listbox 412x280 inside the viewport, keyboard pick Hindi ->
select value hi -> back to en; asterisks on username/password/confirm
only; toast countdown line shrinking (restored PPT-A3); chips row pinned (elementFromPoint
= filters) with the AUTO group label sticky at the list top; checkbox
18x18 custom in More and Tools; tab strip 37px, + at the same x before
and after opening tabs, list scrollbar none; message click outline
none; format bar inset inside the composer.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"
CSS = (FE / "css" / "style.css").read_text(encoding="utf-8")
SURFACES = (FE / "css" / "surfaces.css").read_text(encoding="utf-8")  # RBA-F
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
    assert '.auth-field:has(input[required])>label::after{content:" *"' in CSS


def test_toast_entrance_bar_and_reduced_motion():
    # PPT re-verify A3: owner said the green line was not working
    # and the popup felt dead — the countdown line is back, synced
    # to the dismiss duration, pausing on hover/focus like the timer.
    assert "animation:toastIn 260ms" in CSS
    assert ".toast-progress{" in CSS
    assert "animation:toastBar var(--toast-ms,4200ms) linear forwards" in CSS
    assert ".toast:hover .toast-progress" in CSS
    assert "animation-play-state:paused" in CSS
    assert "@media (prefers-reduced-motion:reduce){.toast-progress{display:none}}" in CSS
    assert 'class="toast-progress"' in TOAST
    assert "--toast-ms:${duration}ms" in TOAST
    assert "_remaining" in TOAST


def test_model_picker_chips_pinned_group_label_sticky():
    # Refine C: chips wrap in their pinned lane instead of hiding sideways.
    assert ".model-provider-filters{display:flex;flex:none;flex-wrap:wrap;position:relative;z-index:var(--z-raised-2)" in SURFACES
    assert ".model-group-label{position:sticky" in SURFACES
    assert ".model-list{flex:1 1 auto;min-height:0" in SURFACES
    # PPT re-verify A4: open-scroll snaps so the sticky heading
    # never covers a half-cut row, and no top fade washes it out.
    models = (FE / "js/features/models/models.js").read_text(encoding="utf-8")
    assert "list.scrollTop -= headBottom - r.top;" in models
    assert "Math.min(580," in models
    assert ".model-list,.composer-more" not in CSS.split(".menu-more-above{")[0].rsplit(":is(", 1)[-1]


def test_checkbox_custom_everywhere():
    assert '.query-mode-toggle input,.popover-check input[type="checkbox"]{' in CSS
    assert "width:18px; height:18px" in CSS
    assert ".query-mode-toggle:has(input:checked){border-color:transparent" in CSS
    # PPT re-verify A5: workspace-tab More rows designed like main.
    assert '.composer-more .settings-hint:has(>input[type="checkbox"])' in CSS
    assert '.composer-more input[type="checkbox"],.query-mode-toggle input' in CSS


def test_message_click_no_outline_keyboard_ring_kept():
    assert ".chat-scroll:focus:not(:focus-visible)" in CSS
    assert ".chat-scroll:focus-visible" in CSS  # keyboard ring remains


def test_scroll_fade_both_edges():
    assert "export function syncScrollFade" in UTILS
    assert "menu-more-above" in UTILS and "menu-more-below" in UTILS
    assert ".menu-more-above.menu-more-below{mask-image" in CSS
    # Unconditional palette fade removed (clean cut, scrollbar speaks).
    assert ".palette-list{max-height:320px; overflow-y:auto; padding:var(--space-3); scrollbar-width:thin;\n}" in SURFACES
    assert ".code-block pre{margin:0; overflow:auto; scrollbar-gutter:stable;}" in CSS


def test_tab_bar_slim_stable_plus_hidden_scrollbar():
    assert "overflow:hidden; overflow:clip; position:relative;" in CSS  # strip never scrolls
    # Refine B (owner 2026-12-26): Chrome order — list shrink-wraps,
    # + follows the last tab, drag spacer fills after it.
    assert ".tab-list{display:flex; align-items:flex-end; gap:var(--space-2); flex:0 1 auto" in CSS
    assert "scrollbar-width:none" in CSS
    assert "max-width:200px; min-height:32px" in CSS
    assert "--sangam-titlebar-h:36px" in TITLEBAR
    assert "tabStrip.appendChild(spacer)" in TITLEBAR


def test_composer_polish_no_send_tooltip():
    assert ".format-bar{display:flex;flex-wrap:wrap;align-items:center" in SURFACES
    html = (FE / "index.html").read_text(encoding="utf-8")
    assert 'id="sendBtn" aria-label="Send message"' in html
    chat = (FE / "js/features/chat/chat.js").read_text(encoding="utf-8")
    assert "btn.removeAttribute('title')" in chat
