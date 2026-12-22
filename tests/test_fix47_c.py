"""FIX47-C screens/buttons/content/a11y (probe_fix47_screens.py).

Modes: 30 tools + home at 1440/768/390 light, dark, OLED, RTL
(dir=rtl), forced-colors emulation, WCAG 1.4.12 text-spacing
injection, focus-restore (menu/disclosure trigger -> Esc), all
with lazy sections settled by scroll. Overflow 0 in every mode;
tool targets meet 40px desktop / 44px touch; contrast clean in
light/dark/OLED apart from the poster sibling-shape artifact.

Fixed (5 groups, measured before -> after in Chromium):
1. Seam-merge stray comment fragment in surfaces.css invalidated
   the FIX46-C disabled-field rule (selector text after */).
   Email disabled fields: opacity .55 on normal input ground ->
   .75 on sunken ground rgb(233,223,203), not-allowed kept.
2. Forced colors: borderless primary/danger fills were stripped
   to white-on-Canvas with no boundary (bg rgb(255,255,255),
   border 0px in every tool) -> 1px ButtonText border.
3. RTL: .poster-field label and .sidebar-empty-hint used physical
   text-align:left -> start (identical in LTR; rtlAlignLeft 0).
4. Settings personalization: vague "Add" -> "Add to Start here"
   with disabled reasons; voice test buttons disabled without a
   reason -> title says the browser does not offer it.
5. Empty group/episode selects collapsed to a 42x44px sliver at
   768px with no cue -> honest "No groups/episodes yet — create
   one above" option, disabled with title reason; sliver gone.

Verified not defects: required cues (placeholder/aria "(required)"
+ label stars), toast live regions (role on each toast), vague
row verbs carry aria-labels naming the object (Add/Enable X),
Calendar primary 2.38:1 was a demoted secondary measured
mid background-transition, poster contrast is text over a
sibling shape layer, transparent previews sit on sunken/checker
grounds, empty states name where the action lives, focus
restores to menu triggers and stays on disclosures, text-spacing
clips nothing (overflow 0), chevron label-in-name is a symbol.
Home/composer 36px chrome targets are batch A's — noted only.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_no_stray_comment_fragment_kills_disabled_rule():
    for sheet in ("css/style.css", "css/surfaces.css"):
        css = _read(sheet)
        stripped = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
        assert "*/" not in stripped, sheet
        assert stripped.count("{") == stripped.count("}"), sheet
    css = _read("css/surfaces.css")
    assert ".tool-tab-body :is(input,select,textarea):disabled{" in css
    assert "opacity:.75;cursor:not-allowed;background:var(--surface-sunken);}" in css


def test_forced_colors_primary_danger_keep_boundary():
    css = _read("css/style.css")
    block = css.split("@media (forced-colors: active){", 1)[1]
    assert ".btn-primary,.btn-danger{border:1px solid ButtonText;}" in block


def test_rtl_logical_text_align():
    assert ".poster-top-actions .poster-field{text-align:start;}" in _read(
        "css/surfaces.css")
    assert ".sidebar-empty-hint{padding:0 var(--space-5); text-align:start;" in _read(
        "css/style.css")


def test_personalization_named_add_and_disabled_reasons():
    js = _read("js/features/settings/personalization_section.js")
    assert ">Add to Start here</button>" in js
    assert 'disabled title="Start here holds 10 at most' in js
    assert 'disabled title="Every feature is already in Start here"' in js
    # P51B90-C: voice test buttons moved to Settings > Voice
    # (P51B84 one-place dedup); not disabled, a click says why in
    # the aria-live output line instead.
    voice = _read("js/features/voice/voice.js")
    assert "data-voice-tts-test>Hear a test sentence</button>" in voice
    assert "data-voice-stt-test>Try voice typing</button>" in voice
    assert "data-voice-browser-out aria-live" in voice
    assert "'This browser does not offer reading aloud.'" in voice
    assert "'This browser does not offer voice typing.'" in voice


def test_empty_group_episode_selects_say_so():
    js = _read("js/features/polish/polish.js")
    assert "new Option('No groups yet — create one above', '')" in js
    assert "new Option('No episodes yet — create one above', '')" in js
    assert "list.disabled = !groups.length;" in js
    assert "list.disabled = !episodes.length;" in js
    assert "Loading your groups…" in js
    assert "Loading your episodes…" in js
