# P50-DOCS — docs accuracy vs measured Phase 49 tree (Phase 50)

Branch `p50-docs`, base `5949e1fd` (Phase 49 COMPLETE). Counts
unchanged: **729 Implemented / 4 Partially / 0 Not implemented of
733** (SG-0095 by re-decision, SG-0184/SG-0189 live-provider,
SG-0676 live real-time voice engine — all stay honestly Partial).
No route, tool, step type, table, setting, Alembic revision or
frontend JS change; no new test file (drift pin extended in the
existing file). Language held, flagged decisions untouched, no
push, no packaging, no keys. Owner retest pending; product wake
word honestly not shipped; QR pairing works on his real phone,
mobile-quality/laptop-chat retests pending. Phase 50 is **not**
claimed complete by this batch. RESUME/CODEX heads untouched
(coordinator consolidates).

## Measured Phase 49 shape (this tree, measured not copied)

- `scripts/count_docs_numbers.py --check-arch` exit 0: 111 route
  modules, 1,352 endpoint rows, 188 tables, 71 Alembic revisions,
  679 test files, 162 frontend JS (app.js 1, core 3, features 118,
  shared 33, vendor 7), 30 feature tabs, 5 top-level destinations,
  Work 12 sections, Create 10, Knowledge 12, Library 5, Settings
  12 categories × 34 custom sections, 47 `SKILL.md` files.
- Direct counts: 673 top-level test files; 8,702 `def test_`
  definitions under `tests/` (definitions, not collected cases —
  the Phase 49 milestone collected 9,215 with parametrization);
  179 settings (`{ key:` in `settings_schema.js`); 86 tools
  (`TOOL_RESULT_SCHEMAS` keys); 488 spreadsheet functions
  (`KNOWN_FUNCTIONS`); 46 workflow step types (`NODE_TYPES`);
  37 surfaces (`SURFACES` in `capability_manifest.py`); 102 lazy
  route modules (`LAZY_ROUTE_MODULES`); 49 Theme Studio tokens
  (`THEME_TOKENS`); 20 artwork bases / 68 `.webp` variants;
  178 icon codepoints (subset manifest `used_codepoints`);
  46 indexed skills (`scripts/check_skills.py` OK); icons clean
  (`scripts/audit_icons.py`); OLED `--bg-base` at `style.css:5392`
  (light 150, dark 220, `--surface-page` 130).
- First-load 452,642 B gz is the Phase 49 close figure, carried,
  not re-measured by this batch.

## Stale groups fixed

Dated per-phase history was kept, not rewritten; only pointers a
reader takes as current were corrected, each verified against
the measured tree above.

1. **README current pointers lagged Phase 49.** Feature-tab list
   named 29 tabs and omitted Night work → **30, Night work added**;
   Agents highlight said 65 tools → **86**; endpoint pointer said
   1,351 routes → **1,352**; Windows-laptop push state said
   Phase 45–46 local only → **Phase 45–49 local only** (Phase 44
   pushed `805c5ee4`, pulled/retested — unchanged).
2. **ARCHITECTURE tool-schema coverage + §12.1 order.** §1 said
   result schemas cover "all 65" tools → **all 86**
   (`TOOL_RESULT_SCHEMAS` measured). The §12.1 shape chronology
   listed Phase 49, then 48, then 47 after Phase 46; reordered
   to **47 → 48 → 49** with each paragraph's own dated numbers
   untouched.
3. **Root DESIGN icon count.** "179 named icons on first load" →
   **178** (subset manifest measured; 179 survives only in dated
   Phase 44-and-earlier clauses elsewhere). UI rounds 17–42 /
   19–42 pointers were already current and not redone.
4. **Secondary pointers.** `docs/OPERATOR_RUNBOOK.md` body still
   pointed at "the 29 feature tabs" (its head already said 30) →
   **30**. `docs/planning/DESKTOP_APP_REQUIREMENT.md` current-state
   sizing said ~156 JS files / 1,329 routes / 29 feature tabs →
   **162 JS / 1,352 routes at Phase 49 close / 30 tabs**; the
   requirement, options and packaging gate are unchanged.
5. **Requirements statuses (REQ-A…REQ-L).** Each audit kept its
   dated body; a **Phase 49 status addendum** now sits at the top
   of all twelve docs stating what landed in code since the audit
   (surface/workflow/telling/voice Phase 47, undo/delegation/
   night queue Phase 48, undo coverage/night mining+Night work
   Phase 49 where relevant — REQ-A/B/C/F/I/L), what did not land
   or stays gated (REQ-D desktop computer-use, REQ-E precise-edit
   model path, REQ-G toolkit-only, REQ-H motion loop, REQ-J
   teaching studio, REQ-K slop catalogue import), the measured
   Phase 49 shape, and that current landed status is the build
   order in `docs/planning/requirements/README.md`. Wake word:
   detector lab-proven, product honestly not shipped (REQ-L).

Drift pin extended in `tests/test_docs_routes_drift.py` for all
five groups (README needles + absence of the 45–46 local claim,
ARCH 86 + 47<48<49 order, DESIGN 178, runbook/desktop 30, and a
Phase 49 addendum with measured shape in every REQ doc).

Checked and not redone: Phase 49 consolidation of README version
story / ARCH §4.2 IA map (30 tabs, Work 12, Night work) /
`docs/DESIGN.md` Updated lines + OLED 5392 / coverage, evidence,
UI-simplification, runbook heads / requirements build order;
dated addenda in `docs/ALL_IN_ONE_COVERAGE.md` (Phase 10/12/13)
and frozen planning audits keep their dated numbers; the
182-tables comments in `backend/api.py` / `lazy_routes.py` are
dated P27-PERF batch comments, left as history.

## Evidence

- `scripts/count_docs_numbers.py --check-arch` exit 0 (shape
  above, before and after — docs-only batch).
- `tests/test_docs_routes_drift.py`: **3 passed** (extended pin).
- `scripts/check_skills.py` OK (46 skills);
  `scripts/audit_icons.py` clean.

## Honest leftovers

- First-load not re-measured here (452,642 B gz carried from
  Phase 49 close); coverage 86.39% likewise last-measured.
- REQ-A partial/missing rows are not re-audited row by row; the
  addendum says so instead of claiming closure. UNVERIFIED
  upstream extractions still owed as recorded there.
- No live-provider, mailbox, voice-engine or owner-device leg
  exercised; SG-0184/SG-0189/SG-0676 stay Partial. Chat/mobile
  not claimed fixed for the owner until his laptop/phone retest.
  No push without a fresh explicit instruction; packaging gate
  stands; finished Sangam is a separate desktop app in its own
  window/environment, never browser-based.
