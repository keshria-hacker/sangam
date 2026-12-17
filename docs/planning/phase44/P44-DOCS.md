# P44-DOCS — docs accuracy vs Phase 43-close tree

Branch `p44-docs`, base `55209769` (Phase 43 COMPLETE
consolidation, 1,706 commits). Docs + one drift-pin update;
no product code changes. RESUME head / CODEX tail untouched
(coordinator's); no Phase 44 completion claim written here.
Counts unchanged 729/4/0; 4 Partials stay Partial; i18n
held; flagged untouched; no push/packaging. Dated per-phase
clauses kept their own numbers; only claims presented as
current were corrected. The Phase 43 consolidation had
already refreshed README, ARCHITECTURE §15/§12.1 headline,
CHANGELOG Phase 43 entry, coverage/evidence/runbook §10/
frozen-audit pointers, notices/register/credits, CODEX head
and RESUME head — verified current, not redone.

## Measured shape at base

`count_docs_numbers.py --check-arch` exit 0: 1,329 endpoint
rows, 111 route modules, 184 tables, Alembic 68, 29 feature
tabs, 636 test files, 157 frontend JS (app 1, core 3,
features 113, shared 33, vendor 7), settings 12 categories
× 33 custom sections. Direct counts: 636 test files (630
top-level, 4 integration, 1 manual, 1 fixture; `find`/`ls`);
`settings_schema.js` `{ key:` = 173; Theme Studio tokens 49
(`{ name: '--` in `shared/theme_tokens.js`); artwork 20
images / 68 `.webp` variants (`assets/welcome/`); icons 179
used codepoints (`subset-manifest.json`, `audit_icons.py`
clean); skills 46 (`check_skills.py` OK, 47 `SKILL.md`);
KNOWN_FUNCTIONS 397 (AST count in `spreadsheet.py`);
traceability JSON `observed_status` 729 Implemented / 4
Partially implemented / 0 Not implemented of 733; reference
inventory valid 95; commits 1,706 at base; OLED `--bg-base`
`style.css:5339`, light/dark 150/220, `--surface-page` 130
— all re-measured by grep. First-load re-measured 440,908 B
gz by the repo's static-graph gzip-9 method (44-module
graph from `js/app.js` + index/CSS/fonts/vendor/manifest,
as in `tests/test_p11_perf.py`). Agent tools 65 (pinned
`TOOL_RESULT_SCHEMAS` count), catalogue 47 entries incl.
subgraph (46 engine step types, `graph_canvas.py`), lazy
tuple 102 modules (`lazy_routes.py`; 1,281 routes per
RESUME). Given/RESUME: milestone 8,576 passed-equivalent /
0 genuine / 112 skipped of 8,713, tabs 406 + smoke 155, no
single green full run claimed. Push state verified: Phase
38 pushed 2026-12-16 remote `5152b7be` and pulled, Phase
39–43 local only; snapshot-push compression and
Ask/Deny-only (no Allow setting) explanation present in
README + runbook §10. QR pairing works on a real phone
(2026-12-16); laptop chat + mobile-quality/latency retests
pending, neither claimed fixed/perfect. Desktop-app
end-stage requirement recorded only
(`docs/planning/DESKTOP_APP_REQUIREMENT.md`), packaging
gate stands.

## Stale groups fixed (7)

1. `ARCHITECTURE.md` §2 tree said `shared/` 32 modules —
   stale since P43-PERF added `settings_core.js` (shared is
   33) → 33; §4.3 Shared table gained the `settings_core.js`
   row and the schema row now says the full schema loads
   lazily with the Settings page; the §4.3 extension
   paragraph still said 41 overridable theme tokens with
   the pre-Phase-38 group counts (Surfaces 7 / Borders 3 /
   Semantic 10) → 49 (11/5/12, FIN-1 set of 41 expanded in
   P38-CUSTOMIZE).
2. `ARCHITECTURE.md` §12.1 milestone sequence jumped from
   Phase 43 to Phase 41 → Phase 42 milestone (8,563
   passed-equivalent of 8,700) restored in sequence.
3. `docs/TEST_EVIDENCE.md` head called the 8,481-collected
   record (raw 8,339/30) the "Phase 34 close record below"
   — those are the Phase 39 numbers, and no such record
   sits below → Phase 39 close record, dated history.
4. `docs/REPO_COVERAGE.md` standing limits still said live
   runs / real phone QR scans / real-LAN pairing were never
   verified → QR pairing works on the owner's real phone
   (2026-12-16, mobile-quality/laptop chat retests
   pending), very mini local model live-tested (Phase 40);
   live online providers, OCR/voice engines and Docker
   isolation remain unexercised.
5. `docs/ALL_IN_ONE_COVERAGE.md` snapshot note carried the
   Phase 38 push clause twice around the Phase 43 clause
   (seam duplicate) → once, in the pinned wording; its
   link-device clause still said "real-phone retest
   pending" → QR pairing later verified 2026-12-16,
   mobile-quality retest pending.
6. `docs/extensions/CONTRACT.md` settings pipeline omitted
   the Phase 43 generated eager slice → adding a setting
   now names `node scripts/generate_settings_core.mjs`
   (never hand-edit `settings_core.js`; a test pins the
   two identical).
7. `docs/DESIGN.md` P44-DOCS re-read line added against
   the Phase 43-close tree (OLED 5339, light/dark 150/220,
   `--surface-page` 130, 49 tokens, 173 settings, UI36 in
   root `DESIGN.md` rounds 17–36, first-load 440,908 B gz).

Drift pin updated with the docs (the pin itself was the
stale 32-shared claim): `tests/test_docs_routes_drift.py`
32 → 33 shared modules, plus P44 assertions pinning groups
1–7 so they cannot rot silently.

## Evidence / leftovers

Isolated (`--cached-embeddings --scratch-dir
/dev/shm/p44docs`): tests/test_docs_routes_drift.py 3
passed, exit 0; count_docs_numbers --check-arch exit 0;
audit_icons clean; check_skills OK (46); reference
inventory valid (95); first-load gzip walk 440,908 B
exact. Leftovers unchanged: his laptop chat retest and
phone mobile-quality/latency retest pending the next
push/pull (QR pairing itself works on the real phone; chat
not claimed fixed for him, mobile not claimed perfect);
Phase 39–43 local until a fresh explicit push instruction;
live legs unexercised (online providers, real mailbox,
engines, OAuth, physical screen reader); coverage 86.39%
last measured (Q3, not re-measured); literal 100%
customizable not claimed; desktop-app requirement recorded
only, packaging gate stands.
