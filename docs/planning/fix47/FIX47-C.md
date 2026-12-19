# FIX47-C — screens/buttons/content/a11y (FIX round 47, no push)

Probe: `tests/e2e/probe_fix47_screens.py` (real backend + Chromium,
lazy sections settled by scroll). Modes: 30 tools + home at
1440/768/390 light, dark, OLED, RTL (`dir=rtl`), forced-colors
emulation, WCAG 1.4.12 text-spacing injection, focus-restore
(trigger -> Enter -> Esc). Overflow 0 in every mode; tool targets
meet 40px desktop / 44px touch (768 included); contrast clean in
light/dark/OLED apart from the poster artifact below.

## Fixed (5 groups)
1. Seam-merge stray comment fragment in surfaces.css: duplicate
   credit text after the closing `*/` became selector text and
   invalidated the whole FIX46-C disabled-field rule. Measured
   Email disabled fields before: opacity .55 on normal input
   ground rgb(252,249,241); after: .75 on sunken
   rgb(233,223,203), not-allowed kept. A test now strips comments
   from both sheets and asserts no stray `*/` remains.
2. Forced colors: borderless primary/danger fills are stripped,
   leaving a white area with no boundary (measured bg
   rgb(255,255,255), border 0px, every tool). Added 1px
   ButtonText border inside the forced-colors block; verified
   bw=1px, normal themes unchanged (bw=0px).
3. RTL: `.poster-field` label and `.sidebar-empty-hint` used
   physical `text-align:left` -> `start` (identical in LTR;
   rtlAlignLeft 3 -> 0).
4. Settings personalization: vague "Add" -> "Add to Start here"
   with disabled reasons (10-at-most / all already added); voice
   test buttons disabled with no reason -> title says this
   browser does not offer reading aloud / voice typing.
5. Empty group/episode selects collapsed to a 42x44px sliver at
   768px with no cue (no options when none saved). Now an honest
   "No groups/episodes yet — create one above" option, disabled
   with title reason, loading option before first fetch; sliver
   gone at 768, disabled look .75/sunken.

## Verified not defects
Required cues present (label stars, placeholder/aria
"(required)"); toasts carry role=status/alert on each toast;
vague row verbs (Add/Enable/Disable) carry aria-labels naming
the object; Calendar primary 2.38:1 was a demoted secondary
measured mid background-transition (settled primaries are
on-accent on accent, 6.48:1); poster contrast flags are text
over sibling shape layers; transparent previews sit on
sunken/checker grounds; empty states name where the action
lives (mic in composer, Compose); focus restores to menu
triggers and stays on disclosures (label flips Show/Hide);
text-spacing clips nothing and overflow stays 0 (phone subnav
scrolls, active item visible); generated-password output field
is readonly-visible by design; chevron label-in-name is a
symbol, aria-label is the speakable name. Home/composer 36px
chrome targets are batch A's — noted only, not touched.

Tests: `tests/test_fix47_c.py` (5) + `tests/test_fix46_c_screens.py`
(3) pass in the isolated run (22 passed with two neighbouring
files; 2 failures in test_p8_pref1_personalization /
test_p7_17_polish_cluster reproduce identically on clean base
f9cb3a04 — pre-existing, unrelated areas: i18n catalogue shape,
PAT matrix). No push/ZIP. Owner retest remains the real proof;
no perfect/zero-defect claim.
