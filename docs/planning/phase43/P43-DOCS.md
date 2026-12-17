# P43-DOCS — docs accuracy vs Phase 42-close tree

Branch `p43-docs`, base `155e4657` (Phase 42 COMPLETE
consolidation, 1,689 commits). Docs only — no code or test
changes. RESUME head untouched (coordinator's); no Phase 43
completion claim written here. Counts unchanged 729/4/0; 4
Partials stay Partial; i18n held; flagged untouched; no
push/packaging. Dated per-phase clauses kept their own
numbers; only claims presented as current were corrected.
The Phase 42 consolidation had already refreshed README,
ARCHITECTURE §15/§12.1 headline/tree, CHANGELOG Phase 42
entry, coverage/evidence/runbook §10/frozen-audit pointers,
notices/register/credits, CODEX head and RESUME head —
verified current, not redone.

## Measured shape at base

`count_docs_numbers.py --check-arch` exit 0: 1,329 endpoint
rows, 111 route modules, 184 tables, Alembic 68, 29 feature
tabs, 630 test files, 156 frontend JS (shared/ 32,
features/ 113), settings 12 categories × 33 custom sections.
Direct counts: 630 test files (624 top-level, `find`/`ls`);
`settings_schema.js` `{ key:` = 172; Theme Studio tokens 49
(`{ name: '--` in `shared/theme_tokens.js`); artwork 68
`.webp` variants (20 images per RESUME); icons 179 used
codepoints (`subset-manifest.json`, `audit_icons.py`
clean); skills 46 (`check_skills.py` OK, 47 `SKILL.md`);
KNOWN_FUNCTIONS 391 (AST count in `spreadsheet.py`);
traceability JSON `observed_status` 729 Implemented / 4
Partially implemented / 0 Not implemented of 733 (Partials
SG-0095, SG-0184, SG-0189, SG-0676); reference inventory
valid 95 (credits A1–A130); commits 1,689 at base; OLED
`--bg-base` `style.css:5339`, light/dark 150/220,
`--surface-page` 130 — all re-measured by grep. First-load
re-measured 452,886 B gz by the repo's static-graph gzip-9
method (44-module graph from `js/app.js` + index/CSS/fonts/
vendor/manifest, as in `tests/test_p26_perf_stress.py`).
Given/RESUME: 65 agent tools, 46 step types / 47-entry
catalogue, lazy 102 modules / 1,281 routes (37 eager
shared, 0 eager public), milestone 8,563
passed-equivalent / 0 genuine / 112 skipped of 8,700,
tabs 406 + smoke 155, no single green full run claimed.
Push state verified: Phase 38 pushed 2026-12-16 remote
`5152b7be` and pulled, Phase 39–42 local only;
snapshot-push compression and Ask/Deny-only (no Allow
setting) explanation present in README + runbook §10. QR
pairing works on a real phone (2026-12-16); laptop chat +
mobile-quality/latency retests pending, neither claimed
fixed/perfect. Desktop-app end-stage requirement recorded
only (`docs/planning/DESKTOP_APP_REQUIREMENT.md`),
packaging gate stands.

## Stale groups fixed (6)

1. `docs/OPERATOR_RUNBOOK.md` head said Phase 39–41 local
   only under a Phase 42-complete refresh → 39–42; its
   link-device honest status still said the real-phone
   retest was pending → QR pairing works on the real phone
   (2026-12-16), mobile-quality + laptop chat retests
   pending.
2. `docs/REPO_COVERAGE.md` current pointer said Phase
   39–41 local → 39–42.
3. README Appearance said "there is no line-height choice
   yet" — stale since P38-CUSTOMIZE (`lineHeight` in
   `settings_schema.js`, Compact–Extra roomy) → line
   spacing named with letter spacing / exact chat width /
   message spacing / code-lines-wrap as plain settings.
4. `docs/DESIGN.md` Typography carried the same stale
   no-line-height claim (carried D-FIN-2-7) → superseded
   by the shipped `lineHeight` setting; P43-DOCS re-read
   line added (OLED 5339, 49 tokens, 172 settings,
   first-load 452,886 B gz).
5. Root `DESIGN.md` UI-round seam: UI35 clause sat before
   UI34 with a duplicated "one calm job per submit, hidden
   tabs do not poll" fragment and a stray parenthesis →
   UI34 before UI35, duplicate removed, parenthesis
   closes after UI35.
6. `docs/ALL_IN_ONE_COVERAGE.md` snapshot note listed
   capabilities through Phase 41 then jumped to the push
   clause → Phase 42 clause added (bond-coupon parity,
   ODDF* LibreOffice-unverified, exactly-once set, UI35/
   code-lines-wrap 172 settings, bounded search/cached
   OpenAPI/conditional polls).

No drift-pin test edited (docs-only instruction); the
existing pin already covers the Phase 42 shape pointers.

## Evidence / leftovers

Isolated: tests/test_docs_routes_drift.py 3 passed
(`--cached-embeddings --scratch-dir /dev/shm/p43docs`,
exit 0); count_docs_numbers
--check-arch exit 0; audit_icons clean; check_skills OK
(46); reference inventory valid (95); first-load gzip
walk 452,886 B exact. Leftovers unchanged: his laptop
chat retest and phone mobile-quality/latency retest
pending the next push/pull (QR pairing itself works on
the real phone; chat not claimed fixed for him, mobile
not claimed perfect); Phase 39–42 local until a fresh
explicit push instruction; live legs unexercised (online
providers, real mailbox, engines, OAuth, physical screen
reader); coverage 86.39% last measured (Q3, not
re-measured); literal 100% customizable not claimed;
desktop-app requirement recorded only, packaging gate
stands.
