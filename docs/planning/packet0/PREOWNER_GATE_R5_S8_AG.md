# PRE-OWNER-GATE R5 §8 shard A–G record — candidate `2302fc8a8`

Run 2026-12-25 (UTC times below), Linux VM, lane
`packet0/gate-r5-s8ag` in `~/workspace/sangam-r5-s8ag`,
created from the exact candidate `development-one@2302fc8a8`
(`2302fc8a894d4bbf84cff76d8d8771e7bcba3b34`). Checklist:
[PREOWNER_GATE.md](PREOWNER_GATE.md) §8 counting rules.
Scope: `tests/test_[a-g]*.py` only (352 files). §8 Q–Z was
not touched and no q–z file was run in this lane. No push,
no ZIP, no merge.

**Result (reconciled shard, not a single run): 3,919
collected / 3,918 passed / 0 failed / 1 skipped / 0
errored.** This is one reconciled §8 shard of the gate; it
is not a single green full-suite run and does not pass the
gate by itself.

## How it was run

Every part ran through the isolated runner with cached
embeddings and a unique workspace scratch per part:

```bash
.venv-linux/bin/python scripts/run_isolated_tests.py \
  --cached-embeddings --scratch-dir <unique-workspace-scratch> \
  --tag r5-s8-ag-<part> --timeout 7200 -- \
  -q -rs --tb=short <part files>
```

(The worktree had no `.venv-linux`; a symlink to the shared
`~/workspace/sangam/.venv-linux` was used for the runs and
removed before committing. It was never staged.)

Two whole-shard attempts came first and produced **no
counts** (nothing from them is included above):

1. `r5-s8-ag-main`, scratch `~/workspace/sangam-r5-scratch-ag`,
   started 03:42 UTC — killed by a runtime/VM restart at
   ~339 tests (~8%), no summary line.
2. `r5-s8-ag-main2`, scratch `~/workspace/sangam-r5-scratch-ag2`,
   started 04:12 UTC — OOM-killed (exit −9) at ~12% after
   51 min while several gate shards shared the machine.

The shard was then split into 11 non-overlapping parts
(a, b, c, d, e+g, and f split into six contiguous groups)
run serially, each with its own scratch
`~/workspace/sangam-r5-scratch-ag-<part>` and log
`test-results/isolated-pytest-r5-s8-ag-<part>.log`. The
parts partition the 352 A–G files exactly once (verified:
352 files, 352 unique, equal to `tests/test_[a-g]*.py`).
Two more runtime restarts interrupted part c (~26%) and
part f4 (~83%); each was rerun whole from the start, and
only the completed rerun counts. No part was counted
twice and no overlapping counts were added.

## Part results (from runner output only)

| Part | Files | Collected | Passed | Failed | Skipped | Errored | Pytest time |
|---|---|---|---|---|---|---|---|
| a (`test_a*`) | 9 | 222 | 222 | 0 | 0 | 0 | 16:17 |
| b (`test_b*`) | 17 | 230 | 230 | 0 | 0 | 0 | 33:00 |
| c (`test_c*`) | 20 | 360 | 359 | 0 | 1 | 0 | 49:48 |
| d (`test_d*`) | 20 | 436 | 436 | 0 | 0 | 0 | 13:39 |
| eg (`test_e*` + `test_g*`) | 10 | 244 | 244 | 0 | 0 | 0 | 13:52 |
| f1 (`test_fallback_chain` … `test_fix17_e2e`) | 48 | 367 | 367 | 0 | 0 | 0 | 16:45 |
| f2 (`test_fix17_speed` … `test_fix27_chat`) | 50 | 371 | 371 | 0 | 0 | 0 | 14:59 |
| f3 (`test_fix27_e2e` … `test_fix36_chatui`) | 49 | 494 | 494 | 0 | 0 | 0 | 7:18 |
| f4 (`test_fix36_e2e` … `test_fix46_backend`) | 56 | 472 | 472 | 0 | 0 | 0 | 6:13 |
| f5 (`test_fix46_c_screens` … `test_fix5_security`) | 43 | 380 | 380 | 0 | 0 | 0 | 18:57 |
| f6 (`test_fix5_speed` … `test_frontend_response_controller`) | 30 | 343 | 343 | 0 | 0 | 0 | 22:04 |
| **Total A–G** | **352** | **3,919** | **3,918** | **0** | **1** | **0** | — |

Part wall-clock (UTC): a 05:03–05:19, b 05:19–05:53,
c 06:04–06:54 (rerun), d 06:54–07:08, eg 07:08–07:22,
f1 07:22–07:39, f2 07:39–07:54, f3 07:54–08:02,
f4 08:08–08:14 (rerun), f5 08:14–08:33, f6 08:33–08:56.
Other gate shards ran in parallel on the same machine for
much of this time, so the timings are contention-loaded,
not quiet-machine numbers.

## Failures and skips

- **Failures: none.** No failure nodeids to reproduce or
  classify; no code or test change was made in this lane,
  and no test was weakened.
- **Skipped: 1** — `tests/test_cluster_d_records.py:143:
  not a git checkout`. The isolated runner copies tracked
  files into a scratch snapshot without `.git`, so this
  records check cannot run there. It is untested in this
  shard, not passed (§8 rule 6).

## Ledger delta vs R4 A–G

R4 A–G on candidate `67e793b7b` was 3,917 collected /
3,916 passed / 0 failed / 1 skipped. R5 A–G on
`2302fc8a8` is **3,919 / 3,918 / 0 / 1**: +2 collected,
+2 passed, failures unchanged at 0, skips unchanged at 1.

The +2 is fully explained: the only A–G test-file change
between `67e793b7b` and `2302fc8a8` is the added
`tests/test_gate_r4_s10_backup_restore.py` (merge lane 28),
which contains exactly 2 tests, both passing in part eg.
No A–G failure from R4 was open (R4 A–G had 0 failures),
and none appeared here, so this shard adds no ledger
entry and closes none. The 1 skip is the same
not-a-git-checkout skip as R4.

## Honest limits

- Reconciled shard evidence only (§8 rule 2): 11 part
  runs on the same candidate HEAD, stitched. Never quote
  it as a single green full-suite run.
- The two killed whole-shard attempts and the two
  interrupted part attempts contribute no counts.
- §8 Q–Z, the other R5 sections and §11 owner Windows
  proof are outside this lane; the gate verdict belongs
  to the full R5 record, not this shard.
