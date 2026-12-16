# P41-DOCS — docs accuracy vs Phase 40-close tree

Branch `p41-docs`, base `7c43bccf` (Phase 40 COMPLETE
consolidation). Docs-only plus drift-pin roll in
`tests/test_docs_routes_drift.py`: no feature code changed.
Coordinator adds Phase 41 sections to RESUME/CODEX/CHANGELOG
later — no Phase 41 completion claim written here; RESUME and
CHANGELOG untouched (already current at Phase 40 close),
CODEX head pointer corrected only. Counts unchanged 729/4/0;
4 Partials stay Partial; i18n held; flagged untouched; no
push/packaging. Dated per-phase clauses kept their own
numbers; only claims presented as current were corrected.

## Measured shape at base

`count_docs_numbers.py --check-arch` exit 0: 1,329 endpoint
rows, 111 route modules, 184 tables, Alembic 68, 156 frontend
JS (1+3+113+32+7; `sw.js` sits outside `js/`), 618 test files,
29 feature tabs, settings 12 categories × 33 custom sections.
Direct counts: 612 top-level test files; `settings_schema.js`
`{ key:` = 170; `SETTINGS_TABLE` mirror = 170 entries
(imported and counted); Theme Studio tokens 49
(`{ name: '--` in `shared/theme_tokens.js`); artwork 20 ids /
68 `.webp` variants; icons 179 used codepoints
(`subset-manifest.json`, audit clean); skills 46 indexed /
47 `SKILL.md` (check_skills OK); lazy route modules 102
(`LAZY_ROUTE_MODULES` AST count); traceability JSON
729 Implemented / 4 Partially / 0 Not implemented of 733
(Partials SG-0095, SG-0184, SG-0189, SG-0676); reference
inventory valid 95 (credits A1–A130); commits 1,651 at base;
RESUME 10,253 lines (AGENTS "~10,000" still true); OLED
`--bg-base` `style.css:5339`, light/dark 150/220,
`--surface-page` 130 — all re-measured. First-load: pinned
canonical 452,364 B gz kept everywhere; static-graph gzip-9
replication (44 graph modules + index/style/fonts/FA-subset/
marked/purify/highlight/manifest, the `test_p26_perf_stress`
method) measured 452,365 B — a 1 B variance against the
pinned figure, recorded here and in docs/DESIGN for the
coordinator to re-measure at Phase 41 close rather than
churning every pointer for 1 B mid-phase. Given/RESUME:
65 agent tools, 46 step types / 47-entry catalogue, lazy
102 modules / 1,281 routes (37 eager shared, 0 eager
public), milestone 8,429 passed-equivalent / 0 genuine /
112 skipped of 8,568, tabs 406 + smoke 155, no single green
full run claimed.

## Stale groups fixed (8)

1. CODEX_PROGRESS head pointer sat at Phase 29 complete
   (2026-12-15, 534 test files, 135 settings, "local only,
   no push", latest = Phase 29 section) → Phase 40 COMPLETE
   head with measured shape, night + tiny-local-model merges,
   delta 100, push state, QR/desktop truth.
2. Push state "Phase 39+ local" presented as current →
   Phase 39–40 local (Phase 38 pushed 2026-12-16 remote
   `5152b7be`, pulled): README updating steps, ALL_IN_ONE
   snapshot, OPERATOR_RUNBOOK head + §10, TEST_EVIDENCE head,
   frozen-audit/repo-coverage pointers. ARCH §15 Phase 39
   late-fix paragraph keeps its dated "Phase 39+ local"
   (superseded by the Phase 40 paragraph below it).
3. Seam shape presented as current (616 test files
   (610 top-level), "phase in progress") → Phase 40 complete
   shape (618 (612), 170 settings, 452,364 B gz): ALL_IN_ONE
   snapshot + Phase 40/night/tiny-model clause added,
   OPERATOR_RUNBOOK head, UI_SIMPLIFICATION refresh
   (milestone 8,429, delta 100).
4. TEST_EVIDENCE latest milestone sat at Phase 39 close
   (8,344/8,481) → Phase 40 close 8,429/8,568 with raw
   8,418/38/112 split, night + tiny-model + delta 100;
   Phase 39 record retained as prior.
5. Frozen/pointer docs at "Phase 39 close + late defect
   fixes" → "Phase 40 complete" refreshed 2026-12-17:
   AUDIT_2026-10-26, STUDIO_AUDIT, REPO_COVERAGE (Phase
   3–40), ALL_IN_ONE snapshot header (Phases 3–40).
6. ARCH §15 heading + TOC still named Phase 39 → Phase 40
   with matching anchor. Root DESIGN UI-round ranges
   17–32/18–32/19–32 → 17–33/18–33/19–33 (UI33 content was
   already recorded; only the ranges lagged).
7. Runbook §10 commit count 1,628 at Phase 39 late-fix
   close → 1,651 at Phase 40 close.
8. Credits/notices/register at Phase 39: THIRD_PARTY_NOTICES
   "through Phase 39" → Phase 40, Phase 40 batches row
   added (original work, Ollama/qwen2.5:0.5b external only,
   no new row beyond A130), per-path map tail extended;
   THIRD_PARTY_CREDITS re-verified P41-DOCS (46/47/46);
   ADAPTED_CODE_REGISTER "Phase 18–39 batches" → 18–40.
   docs/DESIGN gains the P41-DOCS re-read line (line refs
   re-measured exact, 1 B first-load variance noted).
   Verified already current, not redone: README/ARCH/
   CHANGELOG/RESUME Phase 40 clauses, extensions CONTRACT
   (49 tokens), connectors guide (no stale counts),
   DESKTOP_APP_REQUIREMENT (recorded, gate stands).

Drift pin rolled: 618/(612) in coverage/runbook (616 gone,
no "phase in progress"), Phase 40 milestone in evidence/UI,
Phase 40 complete pointers in coverage/frozen/repo docs,
DESIGN ranges to 33, ARCH §15 Phase 40 heading/anchor,
notices through Phase 40 + row order incl. Phase 40,
register 18–40, credits P41-DOCS, runbook 1,651, CODEX head
2026-12-17/Phase 40 COMPLETE, push state Phase 39–40 local
in README/coverage/runbook, P41-DOCS DESIGN line.

## Evidence / leftovers

Isolated: tests/test_docs_routes_drift.py 3 passed
(--scratch-dir /dev/shm/s41docs); count_docs_numbers
--check-arch exit 0; audit_icons clean; check_skills OK
(46); reference inventory valid (95). Leftovers unchanged: his laptop chat retest
and phone mobile-quality/latency retest pending the next
push/pull (QR pairing itself works on the real phone; chat
not claimed fixed for him, mobile not claimed perfect);
Phase 39–40 local until a fresh explicit push instruction;
live legs unexercised (online providers, real mailbox,
engines, OAuth, physical screen reader); coverage 86.39%
last measured (Q3, not re-measured); literal 100%
customizable not claimed; desktop-app requirement recorded
only, packaging gate stands; first-load 1 B replication
variance (452,365 measured vs 452,364 pinned) for the
coordinator's Phase 41-close re-measure.
