# PRE-OWNER-GATE R5 §8 — suite shard P, second half

Run 2026-12-25 ~09:12–11:28 IST (03:42–05:58 UTC), Linux VM,
lane `packet0/gate-r5-s8p2` in `~/workspace/sangam-r5-s8p2`,
exact candidate `development-one@2302fc8a894d4bbf84cff76d8d8771e7bcba3b34`
(tree `acce7dfb7bd5407cb0fea63128917ef15a623fd4`). Checklist and
counting rules: [PREOWNER_GATE.md](PREOWNER_GATE.md) §8. No code
was changed in this lane; this file is the only commit content.
No push, no ZIP, no merge. §8 Q–Z was not touched (blocked
awaiting the owner's yes); no `test_q*`–`test_z*` file was run.

**Result (reconciled, not a single run): 2,633 collected /
2,531 passed / 1 failed / 101 skipped / 0 errored.** The one
failure is a named timing flake that passed on isolated quiet
rerun (below); it is not claimed fixed. This shard alone is not
a green full suite, and no single green full-suite run is claimed.

## Shard definition and method

- Shard = remaining files of sorted `tests/test_p*.py`:
  `ls tests/test_p*.py | tail -n +558` = **556 files**,
  `tests/test_p51b19_h.py` … `tests/test_providers.py`
  (of 1,113 `test_p*.py` files total). The counted chunk file
  lists concatenate to exactly that list (same order, md5 of the
  list `85be80cd85597676c02b9fc0e8646e9b` both ways): no gap,
  no overlap between counted chunks.
- Runner, explicit file list per chunk, unique scratch
  `~/workspace/sangam-r5-scratch-p2`:
  `.venv-linux/bin/python scripts/run_isolated_tests.py
  --cached-embeddings --scratch-dir ~/workspace/sangam-r5-scratch-p2
  -- -rs --tb=short <files>` (`.venv-linux` is a symlink to the
  shared `../sangam/.venv-linux`, as in sibling R5 lanes; untracked,
  not committed).
- Counts below are from the runner/pytest output of each chunk
  only. Chunks ran sequentially in this lane, but other R5 lanes
  ran in parallel on the same VM, so wall times are
  contention-inflated (e.g. chunk 03-02: 32m06s wall for 188
  tests). That contention is the context for the one failure.
- Runner default timeout (540 s) was exceeded twice and those
  attempts are **not counted**: whole chunk 03 (1,495 collected,
  exit 124 at ~23%) and chunk 03-01 at default timeout (exit
  124), plus one externally SIGTERM-killed loop attempt. Chunk 03
  was split into 8 sequential sub-chunks and rerun in full;
  sub-chunks 03-01…03-07 used `--timeout 1800`/`3600` (wall-limit
  only; test selection and assertions unchanged). The timed-out
  attempts' partial dots are evidence of slowness under
  contention, not results.

## Chunk results (reconciled)

| Chunk | Files | Range | Collected | Passed | Failed | Skipped | Errored | Pytest time |
|---|---:|---|---:|---:|---:|---:|---:|---:|
| 00 | 139 | `test_p51b19_h` … `test_p51b41_e` | 423 | 423 | 0 | 0 | 0 | 439.62s |
| 01 | 139 | `test_p51b41_f` … `test_p51b63_b` | 242 | 241 | 0 | 1 | 0 | 131.09s |
| 02 | 139 | `test_p51b63_c` … `test_p51b8_a_chat` | 473 | 473 | 0 | 0 | 0 | 231.41s |
| 03-00 | 34 | `test_p51b8_b_features` … `test_p51b98_d_desktop` | 195 | 195 | 0 | 0 | 0 | 68.86s |
| 03-01 | 26 | `test_p51b98_f` … `test_p7_15_graph_canvas` | 212 | 212 | 0 | 0 | 0 | 1016.76s |
| 03-02 | 20 | `test_p7_16_local_engines` … `test_p8_code2_depth` | 188 | 188 | 0 | 0 | 0 | 1926.00s |
| 03-03 | 20 | `test_p8_conn1` … `test_p9_flow` | 187 | 187 | 0 | 0 | 0 | 1255.53s |
| 03-04 | 19 | `test_p9_func_dead_controls` … `test_phase4` | 189 | 188 | 1 | 0 | 0 | 788.21s |
| 03-05 | 11 | `test_phase4_media_jobs` … `test_preowner_honest_riders` | 196 | 134 | 0 | 62 | 0 | 122.57s |
| 03-06 | 7 | `test_proficiency_eval` … `test_provider_mock_server_acceptance` | 215 | 177 | 0 | 38 | 0 | 422.19s |
| 03-07 | 2 | `test_provider_resilience_contracts` … `test_providers` | 113 | 113 | 0 | 0 | 0 | 51.61s |
| **Total** | **556** | | **2,633** | **2,531** | **1** | **101** | **0** | |

2,531 + 1 + 101 = 2,633. Runner logs (untracked, in this
worktree's `test-results/`): `isolated-pytest-20261225-034209-…`
through `…-055731-…`, one per counted chunk, plus the
not-counted timeout logs `…-035625-…` / `…-041215-…` and the
quiet-rerun log `…-055829-…`.

## The one failure — named timing flake, passed quiet, not fixed

- Nodeid: `tests/test_performance_cluster.py::test_ttft_and_stage_timings_on_real_stream_route`
  (chunk 03-04).
- Plain cause: the test asserts server-reported
  `first_text_ms` agrees with client-measured TTFT within
  100 ms. Under parallel-lane contention the client measured
  211.6 ms against the server's 97 ms — difference 114.6 ms,
  just over tolerance. The median (166.4 ms) and p95
  (419.2 ms) TTFT assertions in the same test passed; no
  functional assertion failed.
- Isolated quiet rerun of that single nodeid (`-q`, same
  runner/scratch, after the other lanes eased): **1 passed in
  27.65s** (log `isolated-pytest-20261225-055829-8b0ddc7488d5.log`).
  Per §8 counting rule 5 this stays a named flake: it passed
  quiet, but one green rerun does not prove it fixed, and no
  tolerance was weakened to make it pass. The reconciled shard
  count above keeps the original 1 failed; the quiet rerun is
  classification evidence only, not added to the totals.

## Skips — 101, with reasons (untested, not passed)

From `-rs` output, grouped by file and exact reason:

| Count | File | Reason |
|---:|---|---|
| 1 | `tests/test_p51b5_e_desktop.py` | structure audit needs the git tree (isolated copy has none) |
| 36 | `tests/test_policy_integration.py` | Not yet implemented |
| 2 | `tests/test_policy_integration.py` | LLMClient not yet implemented |
| 1 | `tests/test_policy_integration.py` | build_chat_request not yet implemented |
| 10 | `tests/test_policy_module.py` | Not yet implemented |
| 6 | `tests/test_policy_module.py` | PolicyAdapter not yet implemented |
| 4 | `tests/test_policy_module.py` | PolicySelector not yet implemented |
| 3 | `tests/test_policy_module.py` | build_chat_request not yet implemented |
| 25 | `tests/test_provider_adapters.py` | Not yet implemented |
| 7 | `tests/test_provider_adapters.py` | OpenAIProvider not yet implemented |
| 4 | `tests/test_provider_adapters.py` | AnthropicProvider not yet implemented |
| 1 | `tests/test_provider_adapters.py` | ProviderRegistry not yet implemented |
| 1 | `tests/test_provider_adapters.py` | ProviderFactory not yet implemented |

Honest note on the 100 "not yet implemented" skips: they are
unconditional `pytest.skip(...)` placeholder bodies. The named
classes do exist in the candidate (`PolicySelector` /
`PolicyAdapter` / `build_chat_request` in
`backend/response_policy.py`; `ProviderRegistry`,
`OpenAIProvider`, `AnthropicProvider` under
`backend/providers/`), so the reason wording is stale — but the
specific behaviours those placeholders name remain **untested**,
not passed. Writing those 100 tests is product work for a
separate lane, not a gate-shard fix; none was silently converted
or deleted here. The 1 git-tree skip is an isolated-copy limit:
that structure audit leg is untested by this shard.

## Warnings (4 chunk summaries)

- Duplicate OpenAPI operation ID `health_check_health_get`
  (FastAPI `UserWarning`) in chunks 03-04 (`test_phase3`) and
  03-05 (`test_phase5`).
- Pydantic V2 valid-config-keys `UserWarning` in chunks 03-06
  and 03-07. Neither warning failed a test; both are recorded
  as-is for the gate ledger, not fixed in this lane.

## What this does and does not prove

- Proves: on candidate `2302fc8a8`, the second half of shard P
  (556 files) reconciles to 2,633 / 2,531 / 1 / 101 / 0 as
  above, with the single failure classified as a
  contention timing flake that passed isolated quiet.
- Does not prove: a single green full-suite run (this is a
  reconciled shard), anything about §8 Q–Z (not run, awaiting
  owner yes), the 101 skipped legs, or Windows behaviour.
  Merging this evidence doc makes a new candidate and restarts
  the gate at §1 for the merged tree.
