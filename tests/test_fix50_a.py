"""FIX50-A chat/customization/premium UI fixes.

Measured before/after with tests/e2e/probe_fix50_a.py (1440x900,
1024x768, 768x1024, 390x844, 320x640; dark/oled, forced-colors,
keyboard tab walk, menus, long draft; real backend + Chromium);
see docs/planning/fix50/FIX50-A.md.

1. Phone More sub-popovers (Mode/Tools/Tune) expanded in flow in
   the 360px-capped panel: options cut mid-row (Mode bottom 939 in
   an 844 viewport), Tune select clipped by its nowrap label at
   320, orphan Tune/Activity rows at half width.
2. Coarse floors missed in menus: message More rows 38px, model
   provider filter chips 32px, Tune selects 36px / Auto 24px,
   search-depth radio labels 17px.
3. Task lists showed bullet and checkbox; wrapped lines fell back
   under the bullet.
4. Thinking was a purple-filled bordered box with a 17px uppercase
   summary inside the transparent reply.
5. Keyboard keys (kbd) had no border or fill: plain words.
6. A long code language name pushed Copy/Run/More to a second
   header row on phones (77px header).
7. Forced colors: Continue/Send lost their boundary (border 0).
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
BLOCK = CSS.split("/* FIX50-A:", 1)[1].split("/* P51B6-C", 1)[0]  # own section only (P51B90-C)


def test_phone_more_popover_panel_grows_and_tune_wraps():
    assert "@media (max-width:640px){" in BLOCK
    assert ".composer-more:has(.composer-popover:not(.hidden)){" in BLOCK
    assert "max-height:min(84dvh,640px);}" in BLOCK
    assert ".composer-more #tuneBtn,.composer-more #runsBtn{grid-column:1/-1;}" in BLOCK
    assert ".composer-more .tune-row{flex-wrap:wrap;" in BLOCK
    assert ".composer-more .tune-row label{white-space:normal;min-width:0;}" in BLOCK
    assert ".composer-more .tune-row select{max-width:100%;min-width:0;}" in BLOCK


def test_coarse_menu_target_floors():
    assert ".msg-more-menu .msg-action-btn{min-height:44px;}" in BLOCK
    assert ".model-provider-filters button{min-height:44px;}" in BLOCK
    assert ".composer-more .composer-popover select{min-height:44px;}" in BLOCK
    assert ".composer-more .tune-temp button{min-height:44px;min-width:44px;}" in BLOCK
    assert ".composer-more .tune-temp label{display:inline-flex;align-items:center;" in BLOCK
    assert ".composer-more [data-search-depth-fieldset] label{" in BLOCK
    assert "min-height:44px;padding-inline-end:var(--space-4);}" in BLOCK


def test_task_list_single_marker_hanging_indent():
    assert '.assistant-response li:has(>input[type="checkbox"]){' in BLOCK
    assert "list-style:none;position:relative;padding-inline-start:var(--space-13);}" in BLOCK  # --space-13 = calc(26px*var(--u))
    assert '.assistant-response li>input[type="checkbox"]{' in BLOCK
    assert "position:absolute;inset-inline-start:0;top:.32em;margin:0;" in BLOCK


def test_thinking_transparent_quiet_summary():
    assert ".msg-reasoning details{background:transparent;border:none;" in BLOCK
    assert ".msg-reasoning summary{min-height:32px;text-transform:none;" in BLOCK
    assert ".msg-reasoning-content{border-inline-start:2px solid var(--border);" in BLOCK
    assert "@media (pointer:coarse){.msg-reasoning summary{min-height:44px;}}" in BLOCK


def test_kbd_key_cap():
    assert ".assistant-response kbd,.msg-reasoning-content kbd{" in BLOCK
    assert "border:1px solid var(--border-strong);" in BLOCK
    assert "background:var(--bg-surface);color:var(--text-primary);" in BLOCK


def test_code_language_ellipsises_one_row_header():
    assert ".code-block-controls{flex-wrap:nowrap;}" in BLOCK
    assert ".code-lang{flex:1 1 auto;min-width:0;overflow:hidden;" in BLOCK
    assert "text-overflow:ellipsis;white-space:nowrap;}" in BLOCK


def test_forced_colors_button_boundary():
    assert "@media (forced-colors:active){" in BLOCK
    assert ".continue-reply-btn,.send-btn{border:1px solid ButtonText;}" in BLOCK


def test_transparent_output_and_resting_composer_untouched():
    # Owner orders held: assistant output transparent (probe-measured
    # rgba(0,0,0,0), overflow 0, resting composer 788x100 desktop /
    # 374x102 phone / 304x102 at 320 before and after); this batch
    # adds no resting composer sizing.
    assert ".msg.assistant,.msg.assistant .msg-body,.assistant-response{" in CSS
    assert "background:transparent;border:none;box-shadow:none;}" in CSS
    assert "#composer{" not in BLOCK
    assert ".composer-controls" not in BLOCK
