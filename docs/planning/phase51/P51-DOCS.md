# P51-DOCS — docs accuracy vs measured Phase 50 tree (Phase 51)

Branch `p51-docs`, base `9e82c9ae` (Phase 50 COMPLETE). Counts
unchanged: **729 Implemented / 4 Partially / 0 Not implemented of
733** (SG-0095 by re-decision, SG-0184/SG-0189 live-provider,
SG-0676 live real-time voice engine — all stay honestly Partial).
No route, tool, step type, table, setting, Alembic revision or
frontend JS change; no new test file (drift pin extended in the
existing file). Language held, flagged decisions untouched, no
push, no packaging, no keys. Owner retest pending; product wake
word honestly not shipped; QR pairing works on his real phone,
mobile-quality/laptop-chat retests pending. Phase 51 is **not**
claimed complete by this batch. RESUME/CODEX heads untouched
(coordinator consolidates); only the RESUME superseded pointer
below the head was corrected.

## Measured Phase 50 shape (this tree, measured not copied)

- `scripts/count_docs_numbers.py --check-arch` exit 0: 111 route
  modules, 1,352 endpoint rows, 188 tables, 71 Alembic revisions,
  686 test files, 162 frontend JS (app.js 1, core 3, features 118,
  shared 33, vendor 7), 30 feature tabs, 5 top-level destinations,
  Work 12 sections, Create 10, Knowledge 12, Library 5, Settings
  12 categories × 34 custom sections, 47 `SKILL.md` files.
- Direct counts: 680 top-level test files; 8,789 `def test_`
  occurrences under `tests/` (definitions, not collected cases —
  the Phase 50 milestone collected 9,287 with parametrization);
  180 settings (`{ key:` in `settings_schema.js`); 90 tools
  (`TOOL_RESULT_SCHEMAS` keys, AST-counted; `TOOL_SURFACE` also 90);
  492 spreadsheet functions (`KNOWN_FUNCTIONS`); 46 workflow step
  types (`NODE_TYPES`); 37 surfaces (`SURFACES` in
  `capability_manifest.py`); 102 lazy route modules
  (`LAZY_ROUTE_MODULES`); 49 Theme Studio tokens (`THEME_TOKENS`);
  68 `.webp` welcome variants; 178 icon codepoints (subset
  manifest `used_codepoints`); 46 indexed skills
  (`scripts/check_skills.py` OK); icons clean
  (`scripts/audit_icons.py`); OLED `--bg-base` still at
  `style.css:5392` (light 150, dark 220, `--surface-page` 130).
- First-load 454,510 B gz is the Phase 50 close figure, carried,
  not re-measured by this batch. Phase 50 milestone as recorded
  at close: 9,150 passed-equivalent / 0 genuine / 112 skipped of
  9,287 (raw 9,135/40/112, 25 known LAN, 15 seam fixed
  delta-verified), tabs 406 PASS + smoke 155 PASS.

## Stale groups fixed

Dated per-phase history was kept, not rewritten; only pointers a
reader takes as current were corrected, each verified against
the measured tree above. The Phase 50 consolidation had rolled
the main heads but left/mislabelled the groups below.

1. **Milestone numbers mislabelled Phase 50.**
   `docs/TEST_EVIDENCE.md` head said Phase 50 close but carried
   Phase 49 collected/raw (9,215; raw 9,016/87/112 over 673
   top-level) → **9,287 collected, raw 9,135/40/112 over 680
   top-level, 15 seam fixed**, with the Phase 49 claim restored
   to the chain (9,078 of 9,215). `docs/UI_SIMPLIFICATION.md`
   Phase 50 refresh carried Phase 49 first-load/test files
   (452,642 B gz; 679/673) → **454,510 B gz; 686/680; 9,150 of
   9,287**.
2. **Push-state ranges sat at Phase 45–49.** README updating
   guidance, `docs/OPERATOR_RUNBOOK.md` head and
   `docs/REPO_COVERAGE.md` → **Phase 45–50 local only** (Phase 44
   pushed `805c5ee4`, pulled/retested — unchanged). Runbook head
   also rolled Phase 49 → **Phase 50 complete, 180 settings,
   90 tools, first-load 454,510 B gz**.
3. **ARCHITECTURE §15 lagged.** TOC + heading named Phase 49 →
   **Phase 50** (anchor updated), and the §15 close-paragraph
   chain ended at Phase 49 → **Phase 50 close paragraph added**
   (Jarvis 86→90/UI43/492 functions, milestone and shape as
   measured above).
4. **Secondary pointers.** `docs/DESIGN.md` had no Phase 50
   Updated line → added (UI43, `messageActionLabels` 180,
   rounds 17–43 / 19–43, OLED still `style.css:5392`,
   first-load 454,510 B gz). DESKTOP_APP_REQUIREMENT sizing
   labels Phase 49 close → **Phase 50 close** (162 JS / 1,352
   routes re-measured unchanged; requirement and packaging gate
   unchanged). RESUME superseded pointer named Phase 49 shape →
   **Phase 50 COMPLETE shape** (686/680, 90 tools, 180 settings,
   454,510 B gz, Phase 45–50 local). ALL_IN_ONE_COVERAGE
   snapshot jumped Phase 46 → 49 → **Phase 47/48/50 clauses
   added** (Jarvis core, undo/delegation/night, night/telling
   tools + UI43 + 492 functions).
5. **Requirements statuses (REQ-A…REQ-L).** Index current
   pointer Phase 49/86 tools → **Phase 50: 90 tools / 1,352
   routes / 37 surfaces / 180 settings, Phase 44 pushed
   `805c5ee4`, Phase 45–50 local**; REQ-C row dated likewise;
   build order items 2 and 4 gained their Phase 50 landed-in-code
   clauses (night-queue/telling-preferences tools, telling
   preferences by prompt) with media/research/browser/skills
   operate-tools, continuity and a real owner overnight run
   still open. Each audit kept its dated body and Phase 49
   addendum; a **Phase 50 status addendum** now sits above it in
   all twelve docs stating what landed in Phase 50 where
   relevant (REQ-A/B/C/F/I/L), what did not land or stays gated
   (REQ-D desktop computer-use, REQ-E precise-edit model path,
   REQ-G toolkit-only, REQ-H motion loop, REQ-J teaching
   studio, REQ-K slop catalogue import), the measured Phase 50
   shape, and that current landed status is the build order in
   `docs/planning/requirements/README.md`. Wake word: detector
   lab-proven, product honestly not shipped (REQ-L).

Drift pin extended in `tests/test_docs_routes_drift.py` for all
five groups (evidence/UI milestone numbers, push ranges,
runbook head, docs/DESIGN Phase 50 line + order, ARCH §15
heading/close paragraph, RESUME pointer, coverage clauses,
requirements index/build order, and a Phase 50 addendum with
measured shape above the Phase 49 addendum in every REQ doc);
the two pins that named the old Phase 49 heading/desktop label
were rolled with the docs.

Checked and not redone: README version-story Phase 50 clause,
ARCH §12.1 Phase 50 paragraph, coverage/evidence/audit/studio/
credits/notices/register Phase 50 heads; dated Phase 49-and-
earlier paragraphs and frozen audits keep their dated numbers.

## Evidence

- `scripts/count_docs_numbers.py --check-arch` exit 0 (shape
  above, before and after — docs-only batch).
- `tests/test_docs_routes_drift.py` via
  `scripts/run_isolated_tests.py`: **3 passed** (extended pin;
  first run caught the two old Phase 49 pins, rolled above).
- `scripts/check_skills.py` OK (46 skills);
  `scripts/audit_icons.py` clean.

## Honest leftovers

- First-load not re-measured here (454,510 B gz carried from
  Phase 50 close); coverage 86.39% likewise last-measured.
- REQ-A partial/missing rows are not re-audited row by row; the
  addendum says so instead of claiming closure. UNVERIFIED
  upstream extractions still owed as recorded there.
- No live-provider, mailbox, voice-engine or owner-device leg
  exercised; SG-0184/SG-0189/SG-0676 stay Partial. Chat/mobile
  not claimed fixed for the owner until his laptop/phone retest.
  No push without a fresh explicit instruction; packaging gate
  stands; finished Sangam is a separate desktop app in its own
  window/environment, never browser-based.
