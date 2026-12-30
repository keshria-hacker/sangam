# PRE-OWNER-GATE R5 §8 suite shard T–Z — candidate `2302fc8a8`

Run 2026-12-25 10:25–11:21 IST, Linux VM, lane
`packet0/gate-r5-s8tz` in `~/workspace/sangam-suite-b`,
from the exact candidate `development-one@2302fc8a8`
(tree clean at start). Owner approval 2026-12-25 10:25 IST:
"Yes, go ahead with the Q–Z test run anyway" — local only,
no push, no ZIP, owner not asked to test. Checklist:
[PREOWNER_GATE.md](PREOWNER_GATE.md) §8 counting rules.

**Shard verdict: PASS (reconciled).** 286 collected /
285 passed / 0 failed / 1 skipped / 0 errored across the
21 `tests/test_[t-z]*.py` files. No `tests/test_x*.py`,
`tests/test_y*.py` or `tests/test_z*.py` files exist, so
T–Z is in fact T–W. This is one shard of §8 only: it is
**not** a single green full-suite run and does not pass
the gate. The static/frozen R5 lanes remain blocked
awaiting a separate owner yes and were not touched.

## How it was run

Every run used the isolated runner exactly as specified,
with the unique scratch `~/workspace/sangam-r5-scratch-tz`:

```bash
.venv-linux/bin/python scripts/run_isolated_tests.py \
  --cached-embeddings \
  --scratch-dir ~/workspace/sangam-r5-scratch-tz \
  -- <files> -ra -q
```

(`.venv-linux` was absent in this worktree; it was linked
to the shared `../sangam/.venv-linux`, as in the other R5
lanes, and removed again before committing. Nothing was
staged from it.)

The whole 21-file shard in one invocation hit the
runner's default 540 s limit (exit 124) after 105 passed
dots and no failures shown, while several other R5 lanes
ran in parallel on the same VM (load average ~5–6).
Per §8 rules 2–3 that overlapping partial run is **not**
counted. The shard was then run as the non-overlapping
groups below, each a separate isolated-runner invocation
on the same HEAD and scratch; the totals are the sum of
these groups only, labelled reconciled. The combined
group g8 (workflow + workspace files) also hit 540 s at
30 passed dots with no failures shown; it is likewise
not counted and was replaced by g8a–g8c, one file each.
Slow group times are contention-inflated, not a product
timing claim.

## Results (from runner output only)

| Group | Files | Collected | Passed | Failed | Skipped | Errored | Runner time |
|---|---|---|---|---|---|---|---|
| g1 | tabs_refine, teams, teams_streaming, theme_tokens_derivation, themes_pictures_2026_12_22, thinking_visibility | 34 | 34 | 0 | 0 | 0 | 62.72 s |
| g2 | tool_necessity_eval, tool_result_schemas, tool_result_validation, ui_polish2_cluster, ui_polish_cluster | 37 | 37 | 0 | 0 | 0 | 98.13 s |
| g3 | validation_compute_cluster | 20 | 20 | 0 | 0 | 0 | 383.03 s |
| g4 | vision | 28 | 28 | 0 | 0 | 0 | 316.08 s |
| g5 | voice, voice2 | 31 | 31 | 0 | 0 | 0 | 335.76 s |
| g6 | wb_code_whitebox, wb_startup | 27 | 27 | 0 | 0 | 0 | 86.42 s |
| g7 | websearch | 57 | 56 | 0 | 1 | 0 | 0.64 s |
| g8a | workflow_task_controls | 14 | 14 | 0 | 0 | 0 | 229.48 s |
| g8b | workspace_completeness_cluster | 12 | 12 | 0 | 0 | 0 | 174.14 s |
| g8c | workspace_features_cluster | 26 | 26 | 0 | 0 | 0 | 475.71 s |
| **Total (reconciled)** | **21 files** | **286** | **285** | **0** | **1** | **0** | — |

Group runs: g1–g7 2026-12-25 10:35–10:57 IST,
g8a–g8c 11:06–11:21 IST, all on HEAD `2302fc8a8`,
scratch `~/workspace/sangam-r5-scratch-tz`. Runner logs
(`test-results/isolated-pytest-20261225-*.log`, UTC
stamps 050503, 050621, 050806, 051434, 051954, 052536,
052708, 053618, 054012, 054309) hold the verbatim
summaries quoted above.

## Failures

None. No failure nodeids to reproduce or classify, and
no code or test changes were made in this lane.

## Skips (with reasons, §8 rule 6)

- `tests/test_websearch.py:73` — "Live-only test; set
  SANGAM_LIVE_NETWORK=1 to run it". This live-network leg
  is untested, not passed.

## Warnings noted (not failures)

- g1 and g3 each emitted one FastAPI `UserWarning`:
  duplicate Operation ID `health_check_health_get` for
  function `health_check` in `mainfiles/backend/main.py`.
  Recorded here for the ledger; no test failed because
  of it and it was not changed in this lane.

## Boundaries

- No push, no ZIP, no merge; one scoped local commit
  carrying this record only.
- Static/frozen R5 lanes: blocked awaiting a separate
  owner yes; not touched by this lane.
- Owner Windows proof (§11) not run and not asked for.
- Never claim this shard, or the reconciled §8 total it
  feeds, as a single green full-suite run.
