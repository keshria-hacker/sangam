# P40-DOCS — docs accuracy vs Phase 39 late-fix tree

Branch `p40-docs`, base `a3f86896` (Phase 39 COMPLETE + late
defect fixes). Docs-only plus drift-pin roll in
`tests/test_docs_routes_drift.py`: no feature code changed.
RESUME head + late-addendum push state corrected in place
(coordinator consolidates Phase 40); CODEX_PROGRESS untouched.
Counts unchanged 729/4/0; 4 Partials stay Partial; i18n held;
flagged untouched; no push/packaging. Dated per-phase clauses
kept their own numbers; only claims presented as current were
corrected. ARCHITECTURE shape paragraph + §15 tail and the
CHANGELOG late bullet already carried the late-fix shape —
verified present, not redone; the lag was push state, the
current-shape pointers outside ARCH, and the stale 41-token set.

## Measured shape at base

`count_docs_numbers.py --check-arch` exit 0: 1,329 endpoint
rows, 111 route modules, 184 tables, Alembic 68
(`p32auto1a2b3`), 156 frontend JS (1+3+113+32+7), 610 test
files (604 top-level; 4 integration + 1 manual + 1 fixture),
29 feature tabs, settings 12 categories × 33 custom sections;
`settings_schema.js` `{ key:` = 169; `SETTINGS_TABLE` mirror =
169 entries; Theme Studio tokens 49 (`{ name: '--` in
`shared/theme_tokens.js`: accent 3 / surfaces 11 / text 4 /
borders 5 / semantic 12 / code 5 / radius 9); artwork 20
images / 68 variants (`shared/artwork.js` ids + welcome
`.webp` files); icons 179 used codepoints
(`subset-manifest.json`, audit clean); skills 46 indexed /
47 `SKILL.md` (check_skills + index OK); lazy route modules
102 (`LAZY_ROUTE_MODULES`); first-load gzip walk (app.js
import graph + index/style/fonts/FA-subset/marked/purify/
highlight/manifest, gzip -9) = 453,796 B gz (<455,000),
style.css 78,594 B gz; commits 1,628; RESUME 10,164 lines
(AGENTS "~10,000" still true); OLED `--bg-base`
`style.css:5339`. Given/RESUME: 65 agent tools, 46 step types
/ 47-entry catalogue, lazy 102 modules / 1,281 routes (37
eager shared, 0 eager public), milestone 8,344
passed-equivalent / 0 genuine / 112 skipped of 8,481, tabs
406 + smoke 155, no single green full run claimed, reference
inventory 95 (credits A1–A130).

## Stale groups fixed (7)

1. Push state presented Phase 36 (`3f464983`) as latest push
   with Phase 37–39 local and pull unconfirmed → Phase 38
   pushed 2026-12-16 remote `5152b7be` and he pulled it;
   Phase 39+ local: RESUME head + late-addendum leftovers,
   README updating steps + Phase 39 clause tail, ARCH §15
   late paragraph, CHANGELOG Phase 39 milestone bullet,
   runbook head + §10, TEST_EVIDENCE head, ALL_IN_ONE
   snapshot, frozen-audit/repo-coverage pointers.
2. Current-shape pointers at Phase 39 milestone (608 test
   files (602 top-level), 168 settings, first-load 449,895 B)
   → late-fix shape (610 (604), 169 settings incl.
   `backgroundScope`, 453,796 B gz): README late-fix
   sentence, ARCH §12.1 tree, ALL_IN_ONE snapshot,
   OPERATOR_RUNBOOK head, UI_SIMPLIFICATION refresh,
   TEST_EVIDENCE late-delta note (20 + 356, not a new
   milestone), docs/DESIGN P40-DOCS re-read line. Milestone
   numbers kept where labelled "at Phase 39 close/milestone".
3. Late-fix behaviour unreflected outside RESUME/ARCH/
   CHANGELOG: Auto chat fallback to working/local model,
   plain model box, calm composer behind More, history
   survives upgraded database, background artwork
   everywhere, phone 44px/16px/layout/artwork −54%/
   revalidation — added to README, ALL_IN_ONE,
   UI_SIMPLIFICATION, TEST_EVIDENCE. QR pairing works on
   his real phone (2026-12-16) replaces README "still
   awaits its real-phone retest"; mobile-quality and laptop
   chat retests pending, chat not claimed fixed for him.
   Desktop-app end-stage requirement recorded only,
   packaging gate stands (README, ALL_IN_ONE).
4. Theme token set stale at 41 → 49 with the 8 Phase 38
   tokens (`--input-bg/user-bubble/composer-bg/glass-bg`,
   `--focus-ring/scrollbar`, `--danger-strong/on-danger`):
   README appearance, ARCH overridable-tokens paragraph,
   docs/DESIGN heading + group table + accent paragraph,
   docs/extensions/CONTRACT heading + table; the
   "--danger-strong/--on-danger are internal derived" notes
   corrected in DESIGN + CONTRACT.
5. ARCH misc counts: frontend "155 modules total" → 156
   (§4.3); `SETTINGS_TABLE` "34-entry" → 169-entry.
6. Runbook commit count 1,621 at Phase 39 close → 1,628 at
   Phase 39 late-fix close (§10).
7. docs/DESIGN line refs: OLED `--bg-base` 5242 → 5339 in
   Colours (head notes said 5340, off by one), light/dark
   `--bg-base` 149/219 → 150/220, `--surface-page` 129 →
   130. THIRD_PARTY_NOTICES Phase 39 row now names the late
   chatfix/mobile/desktop-record fixes; THIRD_PARTY_CREDITS
   re-verified P40-DOCS (46/47/46). No new credit row
   (late fixes are original work, credits stay A1–A130).

Drift pin rolled: 610/(604)/453,796 B in README/ARCH/
coverage/runbook, 1,628 runbook, push state `5152b7be` +
Phase 39+ local in RESUME/README/runbook, QR-works +
mobile-quality-pending needles, 49 tokens (no stale 41) in
README/ARCH/CONTRACT, `--glass-bg` in CONTRACT + DESIGN,
P40-DOCS DESIGN line + `style.css:5339`, 169 settings in
ARCH/UI, 169-entry SETTINGS_TABLE, 156 modules total.

## Evidence / leftovers

Isolated: tests/test_docs_routes_drift.py 3 passed
(--scratch-dir /dev/shm/s40docs); count_docs_numbers
--check-arch exit 0; audit_icons clean; check_skills OK
(46); reference inventory valid (95).
Leftovers unchanged: his laptop retest of chatfix and phone
retest of mobile quality/latency pending (pairing itself
works on the real phone; chat not claimed fixed for him,
mobile not claimed perfect); Phase 39+ local until fresh
push instruction; live legs unexercised; coverage 86.39%
last measured (Q3, not re-measured); literal 100%
customizable not claimed; desktop-app requirement recorded
only, packaging gate stands.
