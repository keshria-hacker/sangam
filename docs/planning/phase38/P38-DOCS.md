# P38-DOCS — docs accuracy vs Phase 37-close tree

Branch `p38-docs`, base `b960da7f` (Phase 37 COMPLETE). Docs-only
batch plus drift-pin roll in the existing
`tests/test_docs_routes_drift.py` (no new test file): no feature
code, routes, tables, settings or tools changed. Counts unchanged
729/4/0; 4 Partials stay Partial (SG-0095 by re-decision, SG-0184 +
SG-0189 live-provider runs, SG-0676 live real-time voice engine);
i18n held; flagged untouched; no push/packaging. Dated history
sections were not rewritten (RESUME phase history untouched; only
the RESUME head + superseded-pointer shape line corrected); only
claims presented as current were corrected. P37-DOCS read first,
not redone: Phase 37 consolidation updated RESUME/CODEX/CHANGELOG
but left current-state heads at Phase 36 close, and the RESUME
head still claimed Phase 32 as the latest push — this sweep moves
heads to Phase 37 close and the push state to Phase 36 pushed /
Phase 37 local.

## 1. Measured shape at base (tree, not memory)

Measured 2026-12-16 in this worktree:
`scripts/count_docs_numbers.py --check-arch` exit 0 (1,329
endpoint rows, 111 route modules, 184 tables, Alembic 68, 155
frontend JS 1+3+113+31+7, 590 test files, 29 feature tabs, IA
5 / Work 11 / Create 10 / Knowledge 12 / Library 5, settings
12×33); `find tests -name 'test_*.py'` 590 (584 top-level);
Alembic versions dir 68 (head `p32auto1a2b3` per RESUME);
`settings_schema.js` `{ key:` count 135; check_skill_index /
check_skills 46 exit 0; check_reference_inventory 95
(23 reviewed / 43 mentioned-only / 29 not-reviewed) exit 0;
audit_icons clean; `git rev-list --count HEAD` = 1,577;
RESUME 9,824 lines; OLED `--bg-base` still `style.css:5242`.
Shape as given/measured: 1,329 `/api` routes, 111 modules, 184
tables, Alembic 68, 155 JS, 590 test files (584 top-level), 29
tabs, 65 agent tools, 46 step types / 47 catalogue, 135
settings, 20 artwork / 68 variants, 179 icons, 46 skills, lazy
102 modules / 1,281 routes (37 eager shared, 0 eager public),
first-load 448,751 B gz (<455,000). Latest milestone (RESUME,
not re-run): Phase 37 close 8,202 passed-equivalent / 0 genuine
/ 112 skipped of 8,314 (raw 8,177/25/112, 25 known
virtual-adapter LAN environment failures, pairing not claimed);
tabs 406 + smoke 155; no single green full run claimed.

Push state (coordinator-given, docs were stale): Phase 36
pushed to `integration/full-program-2026-12-14` remote
`3f464983`; Phase 37 local only; owner's pull unconfirmed;
pairing not claimed. GitHub permission Ask/Deny only, no Allow
(README + runbook §10 already said so; kept).

## 2. Stale current-state claims fixed (8 groups)

1. **RESUME head** claimed "local only, no push (Phase 32
   pushed … `24a52903`; Phase 33+ local)" → Phase 36 pushed
   remote `3f464983`, pull unconfirmed, Phase 37 local only;
   superseded-pointer shape 584 (578) → 590 (584). Phase
   history sections untouched.
2. **README** had no Phase 37 clause → added (dotted/YEARFRAC/
   TEXTSPLIT/REGEX/RAND both engines, search/extraction,
   Learn/PBL exactly-once, UI round 30, 8 no-AI tools, lazy
   102/1,281, shape 590/584, milestone 8,202/8,314, Phase 36
   pushed `3f464983` / Phase 37 local); Windows updating note
   carries the same latest push state.
3. **ARCHITECTURE heads**: §15 heading/TOC Phase 36 → 37
   (anchor matched); §12.1 latest milestone Phase 36/8,112 →
   Phase 37/8,202, priors 36/35/34 superseded by 37, test
   tree 584 (578) → 590 (584); shape paragraph test files +
   first-load "at Phase 36 close" → 590 (584) / Phase 37
   close; Phase 37 close tail paragraph added.
4. **DESIGN.md round ranges** lagged UI round 30: 17–29/
   18–29/19–29 → 17–30/18–30/19–30 + UI30 clause
   (Documents/Motion/change-review honesty).
5. **docs/* heads** at Phase 36 close → Phase 37 close:
   TEST_EVIDENCE latest milestone 8,202/8,314 (raw
   8,177/25), ALL_IN_ONE_COVERAGE snapshot note + Phase 37
   clause + shape 590/584, OPERATOR_RUNBOOK counts 590/584,
   §10 commits 1,560 → 1,577 at Phase 37 close + push state,
   UI_SIMPLIFICATION Phase 37 refresh line, REPO_COVERAGE
   Phase 3–37, frozen AUDIT/STUDIO pointers.
6. **THIRD_PARTY_NOTICES**: intro through Phase 36 → 37,
   Phase 37 §5 row added in phase order (original work, no
   new row beyond A130), footer Phase 37 added no new row.
7. **Register/credits/design**: ADAPTED_CODE_REGISTER Phase
   18–36 → 18–37; THIRD_PARTY_CREDITS re-verified P38-DOCS
   (46/47/46); docs/DESIGN.md P38-DOCS re-read line (tokens
   exact, OLED still `style.css:5242`, rounds 17–30/18–30/
   19–30).
8. **AGENTS.md** RESUME size "~9,500 lines" → "~9,800"
   (measured 9,824).

Drift pin `test_current_shape_pointers_match_measured_tree`
rolled to Phase 37 values (590/584, 8,202/8,314, UI30 ranges,
§15 Phase 37 heading+anchor, supersedes-37, notices order
incl. Phase 37, P38 pointers, README Phase 37 clause, push
state `3f464983` in RESUME head/README/runbook, no
"Phase 33+ local" in RESUME head). Remaining "Phase 36 close
/ 8,112 / 584 (578)" mentions are dated history.

## 3. Reference honesty

Unchanged: inventory 95 clean, credits A1–A130, no other
project's name/branding inside Sangam. Phase 37 recorded as
original work; no new adaptation, no credit entry added.

## 4. Evidence and honest leftovers

Evidence (isolated, `--scratch-dir /dev/shm/p38docs`): drift +
neighbours (p11 palette, p16 artwork, extensibility settings,
skill provenance, coverage audit batch6, p26 perf) — **145
passed**. Check scripts all exit 0 (count --check-arch,
skills 46, reference 95, icons clean). Counts 729/4/0.

Leftovers unchanged: real Windows laptop + phone/firewall
retest pending, pairing not claimed, owner's Phase 36 pull
unconfirmed (pull, Ctrl+Shift+R once, start.bat, browser
opens by itself); Phase 37 local until a fresh push
instruction; live legs unexercised; coverage gate not raised
(86.39% Q3-measured, not re-measured); 4 Partials stay
Partial. No push/packaging; language held.
