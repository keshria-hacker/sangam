# PRE-OWNER-GATE R6 §8 shard A–G record — candidate `d25def2c1`

Run 2026-12-25 (UTC times below), Linux VM, lane
`packet0/gate-r6-s8ag2` in `~/workspace/sangam-r5-s8ag`,
created from the exact candidate `development-one@d25def2c1`
(`d25def2c18a65d5779d41a0328980efc90855b0d`). Checklist:
[PREOWNER_GATE.md](PREOWNER_GATE.md) §8 counting rules.
Scope: `tests/test_[a-g]*.py` only (352 files), the same
11-part partition as the R5 A–G record
([PREOWNER_GATE_R5_S8_AG.md](PREOWNER_GATE_R5_S8_AG.md)).
No other shard was run in this lane. No push, no ZIP,
no merge.

**Result (reconciled shard, not a single run): 3,919
collected / 3,918 passed / 0 failed / 1 skipped / 0
errored.** This is one reconciled §8 shard of the gate; it
is not a single green full-suite run and does not pass the
gate by itself.

## How it was run

Every part ran through the isolated runner with cached
embeddings and the lane scratch `/dev/shm/r6ag2`:

```bash
.venv-linux/bin/python scripts/run_isolated_tests.py \
  --cached-embeddings --scratch-dir /dev/shm/r6ag2 \
  --tag r6-s8-ag-<part> --timeout 7200 -- \
  -q -rs --tb=short <part files>
```

(The worktree had no `.venv-linux`; a symlink to the shared
`~/workspace/sangam/.venv-linux` was used for the runs and
removed before committing. It was never staged.)

The shard was split into the same 11 non-overlapping parts
as R5 (a, b, c, d, e+g, and f split into six contiguous
groups with the same file boundaries), run serially in
this lane, each with log
`test-results/isolated-pytest-r6-s8-ag-<part>.log`. The
parts partition the 352 A–G files exactly once (verified:
352 files, 352 unique, equal to `tests/test_[a-g]*.py`).
Other gate shards ran in parallel on the same machine and
shared the 800 MB `/dev/shm`, so the first attempts at
three parts were spoiled by shared-resource contention
(§8 rule 5) and contribute **no counts**:

1. Part a, 13:22–13:29 UTC — 10 failed / 212 passed, all
   10 failures `sqlite3.OperationalError: database or disk
   is full` (the `/dev/shm` snapshot filled while parallel
   lanes held their own snapshots there).
2. Part c, 13:34–13:40 UTC — 16 failed / 261 passed /
   1 skipped / 82 errors, with `[Errno 28] No space left
   on device` throughout the log, same cause.
3. Part f4, 13:56–13:59 UTC — 1 failed / 471 passed:
   `tests/test_fix38_backend.py::test_fix38_plain_scrub_fast_path`
   timing assertion, 12.87 s against its <10 s bound under
   parallel-lane contention.

Each spoiled part was rerun whole from the start after
the parallel lanes finished and `/dev/shm` was empty
(a 14:08–14:11, c 14:11–14:14, f4 14:14–14:16 UTC);
only the completed reruns count below. No part was
counted twice and no overlapping counts were added. No
test was weakened and no tolerance was changed; the f4
timing bound stands as written and passed on the quiet
rerun, so the first-attempt failure is recorded here as
a named contention flake, not deleted.

## Part results (from runner output only)

| Part | Files | Collected | Passed | Failed | Skipped | Errored | Pytest time |
|---|---|---|---|---|---|---|---|
| a (`test_a*`, rerun) | 9 | 222 | 222 | 0 | 0 | 0 | 3:15 |
| b (`test_b*`) | 17 | 230 | 230 | 0 | 0 | 0 | 4:16 |
| c (`test_c*`, rerun) | 20 | 360 | 359 | 0 | 1 | 0 | 2:29 |
| d (`test_d*`) | 20 | 436 | 436 | 0 | 0 | 0 | 2:29 |
| eg (`test_e*` + `test_g*`) | 10 | 244 | 244 | 0 | 0 | 0 | 2:14 |
| f1 (`test_fallback_chain` … `test_fix17_e2e`) | 48 | 367 | 367 | 0 | 0 | 0 | 3:31 |
| f2 (`test_fix17_speed` … `test_fix27_chat`) | 50 | 371 | 371 | 0 | 0 | 0 | 2:46 |
| f3 (`test_fix27_e2e` … `test_fix36_chatui`) | 49 | 494 | 494 | 0 | 0 | 0 | 3:18 |
| f4 (`test_fix36_e2e` … `test_fix46_backend`, rerun) | 56 | 472 | 472 | 0 | 0 | 0 | 1:59 |
| f5 (`test_fix46_c_screens` … `test_fix5_security`) | 43 | 380 | 380 | 0 | 0 | 0 | 3:10 |
| f6 (`test_fix5_speed` … `test_frontend_response_controller`) | 30 | 343 | 343 | 0 | 0 | 0 | 1:56 |
| **Total A–G** | **352** | **3,919** | **3,918** | **0** | **1** | **0** | — |

Part wall-clock (UTC, counted runs): b 13:29–13:34,
d 13:40–13:43, eg 13:43–13:45, f1 13:45–13:49,
f2 13:49–13:52, f3 13:52–13:56, f5 13:59–14:03,
f6 14:03–14:05, a rerun 14:08–14:11, c rerun
14:11–14:14, f4 rerun 14:14–14:16. Timings before
~14:05 are contention-loaded by parallel gate shards,
not quiet-machine numbers.

## Failures and skips

- **Failures in the counted runs: none.** No code or
  test change was made in this lane. The three spoiled
  first attempts above (ENOSPC in a and c, the named
  f4 timing flake) are the only failures seen, and each
  part passed whole on its quiet rerun.
- **Skipped: 1** — `tests/test_cluster_d_records.py:143:
  not a git checkout`. The isolated runner copies tracked
  files into a scratch snapshot without `.git`, so this
  records check cannot run there. It is untested in this
  shard, not passed (§8 rule 6).

## Ledger delta vs R5 A–G

R5 A–G on candidate `2302fc8a8` was 3,919 collected /
3,918 passed / 0 failed / 1 skipped. R6 A–G on
`d25def2c1` is **3,919 / 3,918 / 0 / 1**: identical,
delta zero in every column, part by part as well as in
total. That is expected: the diff from `2302fc8a8` to
`d25def2c1` is documentation/records only (12 files,
the R5 gate records and close-out), with no code or
test change. This shard adds no ledger entry and closes
none; the 1 skip is the same not-a-git-checkout skip
as R5.

## Honest limits

- Reconciled shard evidence only (§8 rule 2): 11 part
  runs on the same candidate HEAD, stitched. Never quote
  it as a single green full-suite run.
- The three spoiled first attempts (a, c, f4) contribute
  no counts; they are named above with causes.
- The other R6 shards/sections and owner Windows proof
  are outside this lane; the gate verdict belongs to the
  full R6 record, not this shard.
