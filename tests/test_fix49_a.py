"""FIX49-A chat/output/composer/customization premium fixes.

Measured before/after with tests/e2e/probe_fix49_a.py (1440x900,
844x390 landscape, 390x844, 320x640, 1024x600; real backend +
Chromium, coarse touch where phone-like); see
docs/planning/fix49/FIX49-A.md.

1. Design your Sangam at intermediate widths (1024/844): the FIX48
   label+name lanes left ~60-200px for the segmented control, so
   Mode stacked one option per row in a tall oval (1024 group
   382x231, segments all at x=871). Lanes stack instead.
2. Short-height landscape welcome (844x390): subtitle cut by the
   composer and all four starters hidden behind it. Compact mark/
   title/sub, key hints step aside, starters one row of four.
3. Phone attachment chips: three files stacked full-width made the
   composer 347px tall (390 and 320). Two per row where they fit,
   chip lane capped/scrolls at 320; coarse preview target 44px
   also on tablets (was 32px at 844 coarse).
4. Phone follow-up chips: a long chip was 332px (85%+) with no
   peek of the next chip, and row-mates floated at mixed heights
   (44 beside 52). Capped with a peek; one stretched row height.
5. Preset gallery: only the current card carries the Current
   badge, so rows were 237/183px (desktop) with ragged bottoms.
   Description lane reserved, badge pinned to the card foot, and
   non-current cards reserve the badge lane.
6. Accent/tab-bar choices wrapped ragged on phones (4+2 swatches,
   3+1 tab-bar buttons with Reset orphaned). Equal grids.
"""
from pathlib import Path

from tests.ui_styles import SURFACES

ROOT = Path(__file__).resolve().parent.parent
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
BLOCK = CSS.split("/* FIX49-A:", 1)[1].split("/* FIX50-A:", 1)[0]  # own section only (P51B90-C)


def test_design_lanes_stack_at_intermediate_widths():
    assert "@media (min-width:641px) and (max-width:1200px)" in SURFACES
    assert ".design-group{grid-template-columns:minmax(0,1fr);}" in SURFACES
    assert ".design-control{grid-column:1;width:100%;" in SURFACES
    assert "grid-template-columns:9em minmax(0,1fr) auto;" in SURFACES
    assert ".design-control .studio-range{width:100%;}" in SURFACES


def test_short_height_welcome_fits_above_composer():
    assert "@media (max-height:560px)" in BLOCK
    assert ".welcome-mark{display:none;}" in BLOCK
    assert ".welcome-screen h1{font-size:var(--text-display);" in BLOCK  # --text-display = calc(24px*var(--u))
    assert ".welcome-keyhints{display:none;}" in BLOCK
    assert "@media (min-width:641px) and (max-height:560px)" in BLOCK
    assert ".suggestion-grid{grid-template-columns:repeat(4,1fr);}" in BLOCK


def test_phone_attachment_chips_two_per_row_and_capped():
    assert ".file-chips{max-height:168px;overflow-y:auto;}" in BLOCK
    assert "@media (min-width:381px) and (max-width:640px)" in BLOCK
    assert ".file-chips:has(>.file-chip:nth-child(2)) .file-chip{" in BLOCK
    assert "max-width:calc(50% - var(--space-2));" in BLOCK
    # Coarse preview floor also wins on tablets, not only phones.
    assert "@media (pointer:coarse){.file-chip-preview{min-height:44px;}}" in BLOCK


def test_phone_followup_chips_peek_and_share_row_height():
    assert ".chat-followups{align-items:stretch;}" in BLOCK
    assert ".chat-followups-label{align-self:center;}" in BLOCK
    assert ".chat-followups .chat-followup-chip{max-width:min(272px,78vw);}" in BLOCK


def test_preset_cards_reserve_description_and_badge_lanes():
    assert ".sg-preset-desc{min-height:2.9em;}" in BLOCK
    assert ".sg-preset-desc{min-height:4.35em;}" in BLOCK
    assert ".sg-preset-card .kn-chip{margin-top:auto;}" in BLOCK
    assert '.sg-preset-card:not(:has(.kn-chip))::after{content:"";height:27px;}' in BLOCK


def test_accent_and_tabbar_choices_equal_grids_on_phones():
    assert ".studio-accent-swatches{display:grid;width:100%;" in SURFACES
    assert "grid-template-columns:repeat(3,1fr);" in SURFACES
    assert '.studio-tabbar .studio-row[role="group"]{display:grid;' in SURFACES
    assert "grid-template-columns:1fr 1fr;" in SURFACES


def test_transparent_output_and_resting_composer_untouched():
    # Owner orders held: assistant output transparent (probe-measured
    # overflow 0, resting composer 788x100 desktop / 374x102 phone
    # before and after); this batch adds no resting composer sizing.
    assert ".msg.assistant,.msg.assistant .msg-body,.assistant-response{" in CSS
    assert "background:transparent;border:none;box-shadow:none;}" in CSS
    assert "#composer{" not in BLOCK
    assert ".composer-controls" not in BLOCK
