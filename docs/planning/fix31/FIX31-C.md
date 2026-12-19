# FIX31-C — speed/performance/memory + first-load trim (worker C)

Base `0ed47c45`, branch `fix31-c`, worktree `sangam-fix31-c`.
Phases stopped, no new features, no push/ZIP. Budget 455,000 B gz
not raised. 8 defect groups, regression tests in
`tests/test_fix31_speed.py` (8 tests). Bench: seeded heavy rows,
same data before/after, median/min ms on the throttled VM under
parallel round-31 workers (medians contended — mins are the
cleaner comparison; payload bytes exact).

## Groups

1. **First load** (`markdown.js` -> new `shared/mermaid_text.js`):
   454,804/455,000 B gz (196 B headroom). The Mermaid text-view
   parsers for every diagram type (~44 KB raw) sat in eager
   markdown.js although they only run when a reply contains a
   diagram. Split to a lazy module loaded on first diagram (the
   enhanceFigures precedent); source disclosure + preview button
   still render synchronously, the text view lands in the same
   position a tick later, a failed load keeps the source
   disclosure. The lazy Diagrams screen imports the new module
   directly; the tabs probe import path updated.
   Measured: **454,804 -> 442,754 B gz** (12,050 saved, 12,246
   headroom, budget unchanged). All 193 JS modules parse + link.
2. **Crew run list** (`crew_routes.py`): hauled/parsed every
   worker's result + captured diff and the synthesis for
   done/total counts. Worker statuses extracted in SQL
   (non-object entries skipped, corrupt/non-array -> no workers,
   as `CrewRun.workers` did); `workers` carries only `status`,
   `synthesis` omitted not emptied; detail route still whole.
   Bench 50 crews x 10 workers: **43.4/41.1 -> 73.8/20.9 ms**
   (median contended; min halved), payload
   **11,055,551 -> 30,701 B**.
3. **Security run list** (`security_routes.py`): hauled/parsed
   every `result_json`; the screen never reads `result` (it loads
   findings/barrier/judge/audit per run). Light columns, `result`
   omitted; detail route still returns it.
   Bench 200 x 50 KB results: **37.1/33.8 -> 7.3/5.4 ms**,
   payload **10,077,700 -> 72,900 B**.
4. **Media job list** (`media_jobs_routes.py`): hauled/parsed
   `input_json` + `result_json` whole. SQL extracts only what the
   media/studio/motion lists show: `input.pipeline`, result
   text (301-char head; UI slices 300), url, mime_type,
   operation_label, note, `images[].url`, pipeline_state.
   Missing-vs-null preserved; corrupt/non-object -> `{}`.
   Bench 100 jobs: **57.4/24.8 -> 31.6/21.8 ms**, payload
   **15,229,800 -> 257,300 B**.
5. **Quality dataset list** (`quality_loop_routes.py`): all 200
   version rows hauled/parsed `entries_json` to count entries and
   shipped the latest entries. `entry_count` in SQL (array
   length; object key count / text length keep the old
   `len(loads_or(...))` semantics; corrupt -> 0), `entries`
   omitted; selection/order unchanged.
   Bench 200 versions: **39.2/31.5 -> 6.6/4.2 ms**, payload
   **1,022,004 -> 2,744 B**.
6. **Spec bug/idea lists N+1** (`spec_workflow.py`,
   `spec_workflow_routes.py`): each record resolved its artifact
   with its own query. One batched lookup per 500 titles; first
   artifact per title by (created_at, id) wins, as before.
   30 titles: **30 queries -> 1** (pinned).
7. **Eval counts** (`eval_routes.py`, `eval_suites_routes.py`):
   result/case GROUP BYs scanned every row the user ever recorded
   to count the listed page. Scoped to page ids; light columns.
   Bench 200 tasks + 20,000 results: **52.0/25.5 -> 14.8/13.1 ms**.
8. **Approval strip poll** (`ambient_routes.py`): every 15 s poll
   hauled/parsed/shipped whole tool `args_json`; the strip
   renders reason/stage/questions only. SQL extract; summary
   carries only those keys, missing stays missing, corrupt -> {}.
   Bench 200 x 50 KB args: **172.9/99.5 -> 69.3/32.9 ms**,
   payload **10,057,317 -> 54,917 B**.

Also: `tests/test_docs_routes_drift.py` frontend_js_files pin
189 -> 193 (tree measured 192 at base, +1 mermaid_text.js; seam
may re-pin after merges).

## Verification

Isolated (`run_isolated_tests.py --cached-embeddings
--scratch-dir /dev/shm/s31c`):

- `test_fix31_speed.py`: **8 passed**.
- Neighbours: fix31 + crew + quality-loop + ambient + eval-suites
  + media-jobs + opt8 **83 passed**; spec-workflow x2 +
  security-scan + fix30-speed **51 passed**, plus
  `test_docs_routes_drift.py` 2 passed / 1 failed —
  `test_current_shape_pointers_match_measured_tree` is a
  pre-existing stale pin at base (expects CODEX head "round 20",
  tree says round 29), not touched by this round.
- Ruff clean on the new test file; touched modules carry
  pre-existing findings, unchanged in kind.
- `node --experimental-vm-modules
  scripts/check_frontend_modules.mjs`: **ALL 193 MODULES
  PARSE + LINK**. Mermaid text output node-checked (flowchart,
  pie, info -> empty).

## Honest remaining

- List-shape changes are deliberate and documented per group
  (crew workers status-only + no synthesis, security no result,
  media shown-fields only, quality no entries, strip summary
  trimmed): the shipped UI reads exactly what remains, and every
  detail route still returns the whole record. Any external API
  consumer of the dropped list fields would need the detail route.
- Crew/media/approvals mins improved but SQLite still parses the
  heavy JSON columns in C to extract; payloads are the big win.
- Security run list and approval strip remain unbounded by
  design (config/pending lists); rows are now light.
- Owner laptop/phone retest pending after a push he instructs;
  rounds 9-31 local only. 4 Partials stay Partial; wake word not
  shipped. No zero-defect claim.
