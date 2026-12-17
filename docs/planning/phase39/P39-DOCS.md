# P39-DOCS — docs accuracy vs Phase 38-close tree

Branch `p39-docs`, base `19decf52` (Phase 38 COMPLETE incl.
post-milestone P38-LOCAL-MODEL). Docs-only plus drift-pin roll in
`tests/test_docs_routes_drift.py`: no feature code changed.
RESUME/CODEX_PROGRESS/CHANGELOG heads untouched (coordinator
consolidates Phase 39). Counts unchanged 729/4/0; 4 Partials stay
Partial; i18n held; flagged untouched; no push/packaging. Dated
per-phase clauses kept their own numbers; only claims presented
as current were corrected. Phase 38 consolidation had already
moved heads to Phase 38 close (transparent tab bar, customization
164 settings/49 tokens, UI31, 448,665 B) — verified present, not
redone; the lag was the post-milestone local-model merge.

## Measured shape at base

`count_docs_numbers.py --check-arch` exit 0: 1,329 endpoint rows,
111 route modules, 184 tables, Alembic 68, 156 frontend JS
(1+3+113+32+7), 602 test files (596 top-level), 29 tabs,
settings 12x33; `settings_schema.js` `{ key:` = 164; commits
1,605; RESUME 9,976 lines (AGENTS "~10,000" still true); OLED
`--bg-base` `style.css:5340`. Given/RESUME: 65 tools, 46 step
types/47 catalogue, 49 tokens, lazy 102/1,281 (37 eager shared,
0 eager public), first-load 448,665 B gz (<455,000), milestone
8,267 passed-equivalent/0 genuine/112 skipped of 8,404, tabs
406 + smoke 155, no single green full run claimed. Phase 36
pushed remote `3f464983`, pull unconfirmed; Phase 37-38 local.

## Stale groups fixed (6)

1. Current test-file pointers 601 (595) -> 602 (596): ARCH
   shape paragraph + section 12.1 tree + section 15 tail,
   ALL_IN_ONE snapshot, OPERATOR_RUNBOOK head; milestone
   601/595 kept where labelled "at milestone".
2. Local-model fix unreflected outside RESUME: README clause,
   ARCH section 15 tail, ALL_IN_ONE snapshot, TEST_EVIDENCE
   delta note (9 tests, not a new milestone), runbook head —
   proxy loopback bypass, plain engine/model errors, Windows
   Ollama auto-start dirs, free local never budget-cap-refused;
   real Windows + Ollama retest pending, not claimed working.
3. ARCH module table: settings_schema 135 -> 164 settings.
4. ARCH frontend validation: 155 JS (31 shared) -> 156 (32).
5. Runbook commit count 1,602 -> 1,605 at Phase 38 close.
6. docs/DESIGN P39-DOCS re-read line (OLED 5340, 49 tokens,
   164 settings, tab-bar/customize set, first-load unchanged);
   THIRD_PARTY_CREDITS re-verified P39-DOCS (46/47/46).
   Notices/register already through Phase 38, no new row
   (local-model fix is original work, credits stay A1-A130).

Drift pin rolled: 602/(596) in README/ARCH/coverage/runbook,
1,605 runbook, local-model needles, ARCH 164/156, no
"135 settings" in ARCH, P39 pointers.

## Evidence / leftovers

Isolated: tests/test_docs_routes_drift.py 3 passed (--scratch-dir /dev/shm/s39docs); count_docs_numbers --check-arch exit 0.
Leftovers unchanged: real Windows laptop + phone/firewall
retest pending (pairing not claimed), Phase 36 pull
unconfirmed, Phase 37-38 local until fresh push instruction,
live legs unexercised, coverage 86.39% last measured (Q3, not
re-measured), literal 100% customizable not claimed.
