# FIX48-C — screens/UI/a11y (FIX round 48, no push)

Probe: `tests/e2e/probe_fix48_screens.py` (real backend + Chromium,
lazy sections settled by scroll). Fresh angles: 320px width, every
sub-tab of every tool (926 rows at 390), every Settings category at
320 (light/OLED/RTL/forced-colors), checkbox/radio/switch/link/
range/color/file targets, placeholder + input-border contrast,
tablist/table/img/svg semantics, real-Tab focus indicator,
reduced-motion, welcome/login + wrong password, palette/shortcuts
traps, landscape 844x390, seeded long prompt cards, confirm
dialog, empty submits, squeezed text-field widths. Overflow 0 in
every mode; only clipped controls are the scrolling section strips
and the off-canvas sidebar.

## Fixed (2 groups)
1. Squeezed text fields (flex:1/min-width:0 shrinks instead of
   wrapping): provider API-key fields 38-70px at 320/390 (all 9
   providers) -> 242px at 320, 246px at 390, desktop 304 -> 389;
   theme-name field 93px at 320 (min-width:12em lost to the later
   equal-specificity .provider-key-input{min-width:0}) -> minimum
   holds; Extensions search 51px at 320 -> 240px (310 at 390);
   Image selects 97px at 320, "Sangam's image maker" truncated ->
   auto-fit columns, none under 130px; DevQA approach textarea
   109px (wrapping label is the flex item) -> wraps usable.
2. Lost focus on form open: New agent and Compose/Connect scrolled
   the form into view but left focus on the trigger off-screen
   (focusY -191 / -843 at 320), unlike every other create form.
   Focus now lands on Name / first field needing words / Email
   address, in viewport at 320/390/1440.

## Verified not defects
Short-value selects 79-89px (720p, 1x, done) show their whole
value; two selected tabs = two tablists; "More sections"
aria-controls id list resolves; programmatic focus shows no
outline but real Tab stops all show the 3px ring; auth/palette/
shortcuts trap Tab, Esc restores; wrong password: role=alert +
aria-invalid + describedby, typed password kept; confirm dialog
role=alertdialog aria-modal labelledby/describedby, Cancel
focused, Esc restores opener; long unbreakable titles wrap,
overflow 0; reduced motion stops infinite animations; placeholder/
border contrast and checkbox/radio/link targets clean. Home/
composer 36px chrome is batch A's — noted only.

Tests: `tests/test_fix48_c_screens.py` (5) + fix47/fix46 screens
(13 passed) + neighbouring fix13/fix33/p30 (20 passed), isolated
TMPDIR=/dev/shm/s48c. No push/ZIP. Owner retest remains the real
proof; no perfect/zero-defect claim. Honest remaining: seeded
coverage was prompts only (automation/project/calendar seed
payloads 422'd, so long-name cards there are unproven); settings
custom sections below the category fold were audited via category
click + settle scroll, not every lazy sub-panel; home/composer
36px targets untouched (batch A).
