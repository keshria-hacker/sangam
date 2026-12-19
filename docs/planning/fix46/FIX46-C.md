# FIX46-C — screens/UI premium (FIX round 46, no push)

Probe: `tests/e2e/probe_fix46_screens.py` (real backend + Chromium).
New angles vs fix45: touch-target size, iOS-zoom input font,
multiple primaries, danger-next-to-primary, label case/jargon,
icon-text centering, clipped controls, descender clipping,
broken/distorted images, font families, button radii, placeholder
contrast, label-colon mix, tiny checks, active-nav clipping,
same-row height misalignment, panel edges, icon-only titles,
disabled-without-reason, summary height, word/ellipsis overflow,
disabled-looks-enabled, empty-state action, checkbox alignment.
Modes: 30 tools 1440/1024/768/390, Settings 12 categories,
interact 390, dark 390/1440, seeded long+unbroken names
(notebooks/prompts/agents landed; projects/workflows/automations
422 by design limits), welcome/login/forgot/palette/home,
focus-walk subset. Overflow 0 every mode. Chat/composer/
model-picker chrome is batch A's — noted only (36px pills,
32px provider filter chips at 390).

Reference toolkit (same priority, mechanism/design only, credit,
no branding, Python/JS stay, no React): @thebotfather.ai Design
Skills Part 08 — mapcn.dev, EvilCharts, Kibo UI, React Flow,
ReUI, Tremor, Motion Primitives, SmoothUI, Tailark, Origin UI.
Adapted small: Origin UI / Kibo UI form-state pattern behind
group 1 (one consistent disabled field state). The rest
(maps/charts/node-canvas/motion kits) do not genuinely improve
these screens without new features; full verification/record is
the parallel F worker's — not duplicated here.

## Fixed (3 groups)
1. Disabled form controls had no system look: only .btn classes
   dimmed, so disabled Search mail / Pages inputs and the Email
   unread-only checkbox (cursor:pointer via its label) looked
   fully usable at 1440/1024/768/390. One disabled field state
   in surfaces.css (opacity .75 like FIX37-C buttons,
   not-allowed, sunken ground; label row stops inviting a tap).
   After: disabledLooksEnabled 0 on Email/Calendar, both widths.
2. "Caps" jargon beside plain field labels: Night "Your caps" /
   "Save caps" / "Caps saved", Budgets "Daily soft/hard cap",
   "hard caps (JSON)", settings-search entries, Workflows
   "Submit to my server". Now plain limits ("Your limits",
   "Save limits", "Daily warning/stopping limit", "Send to my
   server"); ids/API unchanged, cap/hard kept as search keywords.
3. Phone action rows ragged: Voice transcript buttons 50px
   beside 44px siblings at 390. Button-only action rows stretch
   + centre + tighter inline padding at <=680px; Voice strip is
   a uniform 2-column grid (all 50px). Rows with labels/selects
   excluded after a measured 79px stretch beside a labelled
   select. Desktop unchanged (40px control system everywhere).

## Verified not defects
Multiple primaries are per-form/per-subhead; 390 clipped
controls are the scrollable subnav with active item visible;
clamped card text carries Show more; sg-dup-title is the
deliberate visually-hidden duplicate heading; panel 315 vs
card 334 edges is panel padding; TitleCase buttons are
proper-noun destinations; empty states name where the action
lives; checkbox/icon-text alignment, placeholder contrast
light+dark, iOS-zoom font, radii, font families, image
distortion, ellipsis-without-title, summary heights,
icon-only titles, disabled reasons — clean.

Tests: `tests/test_fix46_c_screens.py` (3). No push/ZIP.
