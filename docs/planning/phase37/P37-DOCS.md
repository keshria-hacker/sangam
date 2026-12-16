# P37-DOCS — docs accuracy audit vs Phase 36-close tree

Branch `p37-docs`, base `4ca884ad` (Phase 36 COMPLETE). Docs-only
batch plus drift-pin extension in the existing
`tests/test_docs_routes_drift.py` (no new test file): no feature
code, routes, tables, settings or tools changed. Counts unchanged
729/4/0; 4 Partials stay Partial (SG-0095 by re-decision, SG-0184 +
SG-0189 live-provider runs, SG-0676 live real-time voice engine);
i18n held; flagged untouched; no push/packaging. Dated history
sections were not rewritten; only claims presented as current were
corrected. P36-DOCS fixes were not redone (read first): the Phase 36
milestone consolidation updated RESUME/CODEX/CHANGELOG and an
ARCHITECTURE tail paragraph, but left the current-state heads at
Phase 35 close — this sweep moves those heads to Phase 36 close.

## 1. Measured shape at base (tree, not memory)

Measured 2026-12-16 in this worktree:
`scripts/count_docs_numbers.py` (+ `--check-arch`, exit 0);
`find tests -name 'test_*.py'` (584; 578 top-level); Alembic
`mainfiles/backend/migrations/versions/` (68, head `p32auto1a2b3`);
`settings_schema.js` `{ key:` count 135; FEATURE_TRACEABILITY.json
observed_status 729/4/0 of 733; subset-manifest used_codepoints
179; welcome assets 68 files (20 images); check_skill_index /
check_skills (46), check_reference_inventory (95: 23 reviewed /
43 mentioned-only / 29 not-reviewed), audit_icons, design-slop
(0 FAIL / 1 deliberate WARN) — all exit 0; SBOM 30 direct / 148
installed; `git rev-list --count HEAD` = 1,560; first-load by the
repo static-graph gzip-9 method (46 graph modules + 8 fixed assets
= 54 files) re-measured **448,751 B gz unchanged** (budget
<455,000, headroom 6,249; 249 B to the <449,000 bound).

Shape: 1,329 `/api` routes, 111 route modules, 184 tables, Alembic
68, 155 frontend JS (1+3+113+31+7), 584 test files (578 top-level),
29 tabs, IA 5 / Work 11 / Create 10 / Knowledge 12 / Library 5,
12×33 settings sections / 135 schema settings, 65 agent tools,
46 step types / 47 catalogue, 20 artwork / 68 variants, 179 icons,
46 indexed skills (47 `SKILL.md`), lazy 102 modules / 1,281 routes
(37 eager shared, 0 eager public), first-load 448,751 B gz,
reference 95, credits A1–A130 (no new row), coverage 86.39% union
(Q3-measured, not re-measured), version 1.0.0, 1,560 commits.
Latest milestone (RESUME, not re-run): Phase 36 close 8,112
passed-equivalent / 0 genuine / 112 skipped of 8,249 (raw
8,110/27/112: 2 genuine seams fixed + delta-verified, 25 known
virtual-adapter LAN environment failures, pairing not claimed);
tabs 406 + smoke 155; no single green full run claimed.

Windows cold-open + link-phone text re-read vs code (`start.py`:
180 s `READY_TIMEOUT_SECONDS`, browser auto-open, foreign port
holder reported never killed, ports 5500/8001; `devices.js` states
off / loopback_only / no_lan_address / virtual_only /
tls_required_not_serving / reachable / unknown, Turn on phone
linking, Check again, QR + exact address, "Phone page not
opening?" checklist) — README steps and runbook §9 already current,
no change. Pairing NOT claimed; owner's Phase 32 pull unconfirmed;
Phase 33+ local. In-app JS grepped for stale numeric claims — no
hits.

## 2. Stale current-state claims fixed (8 groups)

1. **README** had no Phase 36 clause → added (70 everyday
   functions both engines, search/extraction, eval exactly-once,
   UI round 29, 8 no-AI tools, lazy 102/1,281, shape 584/578,
   milestone 8,112/8,249).
2. **ARCHITECTURE heads**: §15 heading/TOC Phase 35 → 36 (anchor
   matched); §12.1 latest milestone Phase 35/8,041 → Phase
   36/8,112 with prior records 35/34/33 superseded by 36, and the
   test-tree count 579 (P36 worktree) → 584 (578 top-level); shape
   paragraph 578 test files / lazy 100/1,267 (51 eager) / first-load
   "at Phase 35 close" → 584 / 102/1,281 (37 eager) / Phase 36
   close; P36-UI29 tail seam (448,422) now reads reconciled
   (omitted manifest.json 329 B, 448,751 stands).
3. **DESIGN.md round ranges** lagged UI round 29: 17–28/18–28/
   19–28 → 17–29/18–29/19–29 + Create-tools UI29 clause (typed
   words never silently overwritten, stale labelled, Run blocks
   on edited dataset).
4. **docs/* heads** at Phase 35 close → Phase 36 close:
   TEST_EVIDENCE latest milestone 8,112/8,249 (raw 8,110/27),
   ALL_IN_ONE_COVERAGE snapshot note + Phase 36 clause + shape
   584/578 + lazy 102/1,281, OPERATOR_RUNBOOK counts 584/578 and
   §10 commits 1,544 → 1,560, UI_SIMPLIFICATION Phase 36 refresh
   line, REPO_COVERAGE Phase 3–36, frozen AUDIT/STUDIO pointers.
5. **THIRD_PARTY_NOTICES**: intro through Phase 35 → 36, Phase 36
   §5 row added in phase order (original work, no new row beyond
   A130), footer Phase 36 added no new row.
6. **Register/credits**: ADAPTED_CODE_REGISTER Phase 18–35 →
   18–36; THIRD_PARTY_CREDITS re-verified P37-DOCS (46/47/46).
7. **docs/DESIGN.md** P37-DOCS re-read line (tokens exact, OLED
   still `style.css:5242`, UI29 touched no CSS, first-load
   unchanged, rounds 17–29/18–29/19–29).
8. **AGENTS.md** RESUME size "~9,300 lines" → "~9,500" (measured
   9,541).

Drift pin `test_current_shape_pointers_match_measured_tree`
extended/rolled to Phase 36 values (584/578, 102/1,281, 8,112,
UI29 ranges, §15 Phase 36 heading+anchor, supersedes-36, seam
reconciled, notices order incl. Phase 36, P37 pointers, README
Phase 36 clause); superseded P36 needles removed. Remaining
"Phase 35 close / 8,041 / 578" mentions are dated history.

## 3. Reference honesty

Unchanged: Instagram remaining teams UNVERIFIED, no names/stars/
licences recorded, no credit entry added. Inventory 95 clean,
credits A1–A130, no other project's name/branding inside Sangam.
Phase 36 recorded as original work; no new adaptation.

## 4. Evidence and honest leftovers

Evidence (isolated, `--scratch-dir /dev/shm/p37docs`): drift +
neighbours (p11 palette, p16 artwork, extensibility settings,
skill provenance, coverage audit batch6, p26 perf) — **145
passed** (first run 1 failed/144: superseded P36 range needles;
removed, clean re-run). Check scripts all exit 0 (count
--check-arch, skills 46, reference 95, icons clean, slop 0 FAIL /
1 WARN); first-load gzip walk 448,751 B.

Leftovers unchanged: real Windows laptop + phone/firewall retest
pending, pairing not claimed, Phase 32 pull unconfirmed (owner:
pull, Ctrl+Shift+R once, start.bat, browser opens by itself);
live legs unexercised; dotted formula spellings/YEARFRAC/
TEXTSPLIT/REGEX*/RAND deferred; `_xlfn.` not verified vs real
Excel; extraction no JS rendering; cold start breadth-bound on 37
eager; first-load bound <449,000 has 249 B left; coverage gate
not raised; Instagram teams UNVERIFIED; 4 Partials stay Partial.
Counts 729/4/0, local only.
