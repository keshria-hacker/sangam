# P45-DOCS — docs accuracy vs Phase 44-close tree

Branch `p45-docs`, base `3a724e71` (Phase 44 COMPLETE
consolidation, 1,721 commits). Docs + drift-pin roll; no
product code changes. RESUME / CODEX_PROGRESS / CHANGELOG
untouched (coordinator's; heads verified current at Phase
44, no stale Phase-43-current claim found there — they need
only the Phase 45 roll at merge). Counts unchanged 729/4/0;
4 Partials stay Partial (SG-0095, SG-0184, SG-0189,
SG-0676); i18n held; flagged untouched; no push/packaging;
literal 100% customizable not claimed; chat/mobile not
claimed fixed/perfect for the owner (retests pending);
desktop app recorded end-stage only. Dated per-phase clauses
kept their own numbers; only claims presented as current
were corrected. The Phase 44 consolidation had already
refreshed README, ARCHITECTURE §2/§4.3 counts + §15 tail
Phase 44 entry, CHANGELOG Phase 44 entry, CODEX head and
RESUME head/section — verified current, not redone.

## Measured shape at base (all re-measured here)

`count_docs_numbers.py --check-arch` exit 0: 1,329 endpoint
rows, 111 route modules, 184 tables, Alembic 68 revisions
single head `p32auto1a2b3` (chain walk), 29 feature tabs,
642 test files, 157 frontend JS (app 1, core 3, features
113, shared 33, vendor 7), settings 12 categories × 33
custom sections. Direct counts: 642 test files (636
top-level, 4 integration, 1 manual, 1 fixture; `find`/`ls`);
`settings_schema.js` `{ key:` = 174 and Python
`SETTINGS_TABLE` = 174 (AST); Theme Studio tokens 49
(`{ name: '--` in `shared/theme_tokens.js`; groups semantic
12 / surfaces 11 / radius 9 / borders 5 / code 5 / text 4 /
accent 3); artwork 20 images / 68 `.webp` variants
(`assets/welcome/`); icons 179 used codepoints
(`subset-manifest.json`, `audit_icons.py` clean); skills 46
(`check_skills.py` OK, 47 `SKILL.md`); KNOWN_FUNCTIONS 413
(AST set count in `spreadsheet.py`); traceability JSON
`observed_status` 729 Implemented / 4 Partially implemented
/ 0 Not implemented of 733; reference inventory valid 95;
commits 1,721 at base; OLED `--bg-base` `style.css:5339`,
light/dark 150/220, `--surface-page` 130 — all re-measured
by grep. First-load re-measured 441,144 B gz exact by the
repo's static-graph gzip-9 method (44-module graph from
`js/app.js` + index/CSS/fonts/vendor/manifest, as in
`tests/test_p11_perf.py`; 13,856 B headroom under 455,000).
Agent tools 65 (AST `TOOL_RESULT_SCHEMAS` keys), automation
catalogue 47 entries incl. subgraph (46 engine step types,
`NODE_CATALOG`/`NODE_KEYWORDS` in `graph_canvas.py`), lazy
tuple 102 modules (`LAZY_ROUTE_MODULES` in `lazy_routes.py`;
1,281 routes per RESUME), OpenAPI paths 2,334 (test-pinned).
Given/RESUME: milestone 8,634 passed-equivalent / 0 genuine
/ 112 skipped of 8,771, tabs 406 + smoke 155, no single
green full run claimed. Push state: Phase 38 pushed
2026-12-16 remote `5152b7be` and pulled, Phase 39–44 local
only; snapshot-push compression and Ask/Deny-only (no Allow
setting) explanation present in README + runbook §10. QR
pairing works on a real phone (2026-12-16); laptop chat +
mobile-quality/latency retests pending, neither claimed
fixed/perfect. Desktop-app end-stage requirement recorded
only (`docs/planning/DESKTOP_APP_REQUIREMENT.md`), packaging
gate stands.

## Stale groups fixed (8)

1. `ARCHITECTURE.md` §12.1 still presented Phase 43 as the
   latest milestone (636 files, 8,576 of 8,713, "Phase 43
   total supersedes") → Phase 44 latest (642 files (636
   top-level), 8,634 of 8,771, raw 8,619/36/4/112, Phase 43
   milestone kept in sequence, supersedes pointer Phase
   44); §15 heading + TOC still "Phase 43 to Phase 6" →
   Phase 44 with matching anchor; §15 summary list ended at
   Phase 43 → Phase 44 complete entry added (642/636, 174
   settings `calendarDefaultView`, 441,144 B gz, seam
   `ec7db2e9`); §13.2 `/api/workflows/catalog` row said 46
   entries (45 builder steps + Subgraph) → 47 (46 +
   Subgraph, measured `NODE_CATALOG`).
2. `docs/ALL_IN_ONE_COVERAGE.md` snapshot note still Phase
   43 complete (Phases 3–43, 636/630, 173 settings, 440,908
   B gz, Phase 39–43 local) → Phase 44 complete with Phase
   44 clause (413 functions, UI37, everyday tools), shape
   642/636, 174 settings, 441,144 B gz, Phase 39–44 local;
   push clause still exactly once.
3. `docs/TEST_EVIDENCE.md` head still Phase 43 latest
   milestone → Phase 44 close 8,634 of 8,771 (raw
   8,619/36/4/112), Phase 43/42 claims kept in sequence,
   Phase 39 close record label kept.
4. `docs/UI_SIMPLIFICATION.md` latest refresh was Phase 43
   → Phase 44 refresh line added (174 settings
   `calendarDefaultView`, UI37, 441,144 B gz, 642/636,
   8,634, QR/retest/literal-100% honesty kept).
5. `docs/OPERATOR_RUNBOOK.md` head counts + §10 still Phase
   43 (636/630, 173 settings, 440,908 B gz, 1,706 commits,
   Phase 39–43 local) → Phase 44 (642/636, 174, 441,144 B
   gz, 1,721 commits, Phase 39–44 local).
6. Secondary pointers still Phase 43: `docs/REPO_COVERAGE.md`
   (Phase 3–43), frozen-audit banners `docs/AUDIT_2026-10-26.md`
   + `docs/STUDIO_AUDIT.md`, `THIRD_PARTY_CREDITS.md`
   re-verified line → all Phase 44 complete, Phase 39–44
   local where stated.
7. `THIRD_PARTY_NOTICES.md` "through Phase 43" + §5 rows
   ended at Phase 43 → through Phase 44, Phase 44 batches
   row added in order, no-new-row list extended to Phase
   44; `docs/planning/ADAPTED_CODE_REGISTER.md` "Phase
   18–43 batches" → Phase 18–44.
8. Root `DESIGN.md` rounds still 17–36/18–36/19–36 with no
   UI37 clause → 17–37/18–37/19–37, UI37
   Calendar/Email/Automations clause + `calendarDefaultView`
   setting named; `docs/DESIGN.md` P45-DOCS re-read line
   added against the Phase 44-close tree (OLED 5339,
   light/dark 150/220, `--surface-page` 130, 49 tokens, 174
   settings, UI37 in root `DESIGN.md` rounds 17–37,
   first-load 441,144 B gz).

Drift pin rolled with the docs (`tests/test_docs_routes_drift.py`):
current-shape needles 636/(630)/440,908 → 642/(636)/441,144,
latest-milestone/evidence/UI/runbook/coverage/audit/notice/
credit/register/design pointers Phase 43 → Phase 44, plus
P45 assertions pinning groups 1–8 so they cannot rot
silently. Dated-history needles (Phase 43 clauses in
README/ARCHITECTURE, P44 assertions) kept.

## Evidence / leftovers

Isolated (`--cached-embeddings --scratch-dir
/dev/shm/p45docs`): tests/test_docs_routes_drift.py 3
passed, exit 0 (first run 1 failed on a line-wrapped DESIGN
needle in the new pin, fixed); test_coverage_audit_batch6 +
test_skill_provenance + test_cluster_d_records 23 passed /
1 skipped, exit 0; count_docs_numbers --check-arch exit 0;
audit_icons clean; check_skills OK (46); reference
inventory valid (95); first-load gzip walk 441,144 B exact.
Grep proof after fixes: remaining "Phase 43 complete/close"
hits in README/ARCHITECTURE/DESIGN/docs are dated history
only (§12.1 sequence, §15 Phase 43 entries, docs/DESIGN
dated re-reads, UI_SIMPLIFICATION Phase 43 refresh above
the Phase 44 one); no "chat fixed"/"mobile perfect" claim;
100% customizable appears only as "not claimed".
Leftovers unchanged: his laptop chat retest and phone
mobile-quality/latency retest pending the next push/pull
(QR pairing itself works on the real phone; chat not
claimed fixed for him, mobile not claimed perfect); Phase
39–44 local until a fresh explicit push instruction; live
legs unexercised (online providers, real mailbox, engines,
OAuth, physical screen reader); coverage 86.39% last
measured (Q3, not re-measured); literal 100% customizable
not claimed; desktop-app requirement recorded only,
packaging gate stands; RESUME/CODEX/CHANGELOG Phase 45 roll
is the coordinator's at merge.
