# FIX28-C — screens/content/buttons/a11y measured fixes

Base `cae3ac40`, branch `fix28-c`. Phases stopped, no new
features, no push/ZIP, mobile protected. Scope: all screens,
premium nothing-random.

Probes (real backend + Chromium, internal only):
`tests/e2e/probe_fix28_screens.py` — all 30 tab tools at
1440x900 (CLS delta, same-row height mismatch, tight target
gaps, checkbox/radio label heights, pointer-cursor
non-interactive, disabled-without-reason, ALL-CAPS/click-word/
long buttons, live regions, dialogs, image distortion,
title-only names, summary targets, headings/geometry),
welcome + login + failed login, picker/profile keyboard and
focus walk, phone 390 subset, reduced-motion, and WCAG 1.4.12
text spacing (line-height 1.5, letter .12em, word .16em).
After-probe verified every fix below in the live app.
Note: `/dev/shm` was full from parallel workers, so probe
logs/scratch ran under `/tmp/fix28c`; app behaviour identical.

## Defect groups fixed (8)

1. **Disclosure summaries were the last sub-40 desktop
   targets.** Tool-body summaries 36px (Diagrams Import/Brand/
   Tweaks/More export, Settings model rows, Agents, Quality
   starters), `.sg-disclosure` 32, sheet-more 36 — beside 40px
   buttons. Toast close 32 desktop (outside the tool body, so
   tool floors missed it; coarse already 44). All 40 now,
   glyph unchanged; measured toast dismiss 40x40, no
   sub-40 summary on the re-probed screens.
2. **Card text clipped.** Descriptions were line-clamped to
   3 lines: under text spacing Reference/Agents cards clipped
   (scrollHeight 176–215 vs clientHeight 59, overflow 0) and
   at rest text was silently cut, recoverable only by hover
   title. Cards now show full text; grid rows grow. Spacing
   re-probe: clip [] on Reference and Agents.
3. **Reference segments disagreed with their chips.** Chips
   said Tool server / AI pattern (fix27) while the filter
   segments still read "MCP servers" / "Patterns". Segments
   now Tool servers / AI patterns; picker description plain
   the same way.
4. **Extension names kept registry prefixes.** "Skill
   pack:agent loop" — the hyphenated `skill-pack:` prefix
   survived `plainExtensionName`. Now "Agent loop" etc.,
   measured in View-in-Skills names.
5. **"Add routine (disabled)" read as a disabled button.**
   It means the routine starts switched off. Button now
   "Add routine" with a "Starts switched off — you turn it
   on" hint; aria-label restored to the form
   `test_p15_ui_round8` pins (it was failing on base).
6. **Missing headings.** Saved outputs had no heading at all
   (first was the h4 tidy-up group); Skills' first heading
   sat ~1,376px down. Each gets an sr-only h3 like
   Projects/Research. Skills "click Install" → "choose".
7. **Multi-step media title raced.** Opening it read "Media"
   on desktop and "Multi-step media" on phone depending on
   poll timing. The mode now names the screen on switch and
   when returning to Media with Multi-step still showing;
   measured title "Multi-step media — Sangam" on desktop.
8. **Quality & checks plain words + disabled reasons.**
   PoC/CVSS/OWASP/brain-init/dupcheck/scope-gated wording in
   hints, button and status lines is plain now ("Run
   proof-checked review", severity score, plain stage labels
   in the campaign status; backend stage ids unchanged).
   Eight greyed buttons (scan, proof review, campaign
   start/advance/sort/report, writing check, register) plus
   catalogue Refresh had no reason; each titles why while
   disabled and clears it when it works. Re-probe:
   disabledNoWhy empty on Quality & checks.

## Clean as measured (no change)

Welcome/login: shell inert behind the modal, focus cycles
language/Begin, failed login sets aria-invalid +
aria-describedby to the alert and focuses the password,
autocomplete correct. Picker: arrows move, Escape returns
focus to the tab-add button. Profile: focus trap, Escape
returns, Sign out deliberately separated. Reduced motion:
0 running animations on welcome + 8 tools. Phone 390 subset:
overflow 0. Segmented 2px and subnav 4px gaps are the
deliberate systems; Knowledge search/export header above its
tabs and panel-vs-plain left edges (334 vs 315) are
deliberate placement, not random. No pointer-only controls,
no ALL-CAPS buttons, no image distortion, no title-only
names beyond disabled reasons. Activity CLS delta measured
0.05–0.058 and Documents 0.03 on open (async panels); no
reserve guessed without a shift source — recorded below.

## Tests

`tests/test_fix28_screens.py` (8 pins) + neighbours,
TMPDIR-isolated: fix28 + fix27 + fix26 screens 26 passed;
fix28 + fix27 + p15 routine pin + extensions 45 passed.
Two other `test_p15_ui_round8` pins fail identically on
clean base `cae3ac40` (template/pack aria-label strings
changed by later rounds; verified absent in base) —
pre-existing, untouched here. First-load grows by the
CSS/JS above; seam re-pins the exact gz figure.

## Honest remaining

Activity/Documents open CLS (0.03–0.058) needs shift-source
attribution before a reserve is honest. Calendar's everyday
tools under the calendar (92 Tab stops, fix27) and the
h3-first heading system remain seam/IA calls. Seeded long
lists remain lightly exercised. The 4 Partials stay Partial;
wake word not shipped. Owner's laptop retest after a push
he instructs is the real proof; nothing claimed perfect.
