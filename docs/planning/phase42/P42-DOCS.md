# P42-DOCS — docs accuracy vs Phase 41-close tree

Branch `p42-docs`, base `c7f72b8b` (Phase 41 COMPLETE
consolidation, 1,672 commits). Docs-only plus drift-pin roll in
`tests/test_docs_routes_drift.py`: no feature code changed.
RESUME head untouched (coordinator's); no Phase 42 completion
claim written here. Counts unchanged 729/4/0; 4 Partials stay
Partial; i18n held; flagged untouched; no push/packaging.
Dated per-phase clauses kept their own numbers; only claims
presented as current were corrected. The Phase 41 consolidation
had already refreshed README, ARCHITECTURE §15/§12.1 headline,
CHANGELOG Phase 41 entry, coverage/evidence/runbook/frozen-audit
pointers, notices/register/credits and the CODEX head — verified
current, not redone.

## Measured shape at base

`count_docs_numbers.py --check-arch` exit 0: 1,329 endpoint
rows, 111 route modules, 184 tables, Alembic 68, 29 feature
tabs, settings 12 categories × 33 custom sections. Direct
counts: 624 test files (618 top-level, `find`/`ls`);
`settings_schema.js` `{ key:` = 171; Theme Studio tokens 49
(`{ name: '--` in `shared/theme_tokens.js`); artwork 20 unique
stems / 68 `.webp` variants; icons 179 used codepoints
(`subset-manifest.json`, `audit_icons.py` clean); skills 46
(`check_skills.py` OK, 47 `SKILL.md`); frontend JS 156 in
`js/` (157 incl. `sw.js` outside it; shared/ = 32,
features/ = 113 files in 37 areas); KNOWN_FUNCTIONS 371 (AST
count in `spreadsheet.py`); traceability JSON 729 Implemented /
4 Partially implemented / 0 Not implemented of 733 (Partials
SG-0095, SG-0184, SG-0189, SG-0676); reference inventory valid
95 (credits A1–A130); commits 1,672 at base; OLED `--bg-base`
`style.css:5339`, light/dark 150/220, `--surface-page` 130 —
all re-measured. i18n claim re-verified against `i18n.js`:
22 scheduled languages, 12 + English full core catalogue,
10 core packs, further work held. Given/RESUME: 65 agent
tools, 46 step types / 47-entry catalogue, lazy 102 modules /
1,281 routes (37 eager shared, 0 eager public), first-load
452,594 B gz, milestone 8,501 passed-equivalent / 0 genuine /
112 skipped of 8,640, tabs 406 + smoke 155, no single green
full run claimed. Push state verified in README/runbook:
Phase 38 pushed 2026-12-16 remote `5152b7be` and pulled,
Phase 39–41 local only; snapshot-push compression and
Ask/Deny-only (no Allow setting) explanation present in both.
QR pairing works on a real phone (2026-12-16); laptop chat +
mobile-quality/latency retests pending, neither claimed
fixed/perfect. Desktop-app end-stage requirement recorded
only (`docs/planning/DESKTOP_APP_REQUIREMENT.md`), packaging
gate stands.

## Stale groups fixed (5)

1. ARCHITECTURE tree diagram presented as current sat at
   verification close: shared/ "31 modules" → 32 (measured),
   tests/ "548 `test_*.py` files: 542 top-level" → 624
   (618 top-level).
2. ARCHITECTURE §12.1 prior-records sentence still read "the
   Phase 40 total above supersedes them" under the Phase 41
   latest-milestone headline → Phase 41; drift pin rolled
   with it.
3. Root `DESIGN.md` round ranges named UI34 (17–34 / 18–34 /
   19–34) but the specific-round clauses stopped at UI33 and
   `messageSpacing` was unrecorded → UI34 Studio/Polish/
   Notifications clause added (failed refresh keeps + labels
   shown work, never fake-empty; stale outputs labelled,
   downloads held; typed words kept/named unsaved;
   created-but-refresh-failed says created; cancelled jobs
   stop polling — per `phase41/P41-UI34.md`) and message
   spacing named with the other plain Appearance/Chat
   settings.
4. `docs/DESIGN.md` gains the P42-DOCS re-read line against
   the Phase 41-close tree (OLED line refs re-measured exact,
   49 tokens, 171 settings, first-load 452,594 B gz).
5. `docs/ALL_IN_ONE_COVERAGE.md` snapshot note carried the
   "Phase 38 pushed … and pulled by the owner" clause twice
   (coordinator append seam) → once, at the end with
   Phase 39–41 local only.

Drift pin extended: ARCH tree 32 shared modules + 624/(618)
test files (548 gone), root DESIGN UI34 clause +
`messageSpacing`, docs/DESIGN P42-DOCS line, coverage push
clause exactly once, §12.1 Phase 41 supersedes (Phase 40
wording gone).

## Evidence / leftovers

Isolated: tests/test_docs_routes_drift.py 3 passed
(`--cached-embeddings --scratch-dir /dev/shm/s42docs`,
exit 0); count_docs_numbers --check-arch exit 0;
audit_icons clean; check_skills OK (46); reference inventory
valid (95). Leftovers unchanged: his laptop chat retest and
phone mobile-quality/latency retest pending the next
push/pull (QR pairing itself works on the real phone; chat
not claimed fixed for him, mobile not claimed perfect);
Phase 39–41 local until a fresh explicit push instruction;
live legs unexercised (online providers, real mailbox,
engines, OAuth, physical screen reader); coverage 86.39%
last measured (Q3, not re-measured); literal 100%
customizable not claimed; desktop-app requirement recorded
only, packaging gate stands.
