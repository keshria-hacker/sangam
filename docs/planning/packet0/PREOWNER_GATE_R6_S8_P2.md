# PRE-OWNER-GATE R6 §8 — suite shard P, second half

Run 2026-12-25 ~18:19–19:38 IST (12:49–14:08 UTC), Linux VM,
lane `packet0/gate-r6-s8p2` in `~/workspace/sangam-r6-p2`,
exact candidate `development-one@d25def2c18a65d5779d41a0328980efc90855b0d`
(tree `e218b807ee95dda0746f0e386c0076bfbc69628f`). Checklist and
counting rules: [PREOWNER_GATE.md](PREOWNER_GATE.md) §8; split and
method follow the R5 record
[PREOWNER_GATE_R5_S8_P2.md](PREOWNER_GATE_R5_S8_P2.md). No code
was changed in this lane; this file is the only commit content.
No push, no ZIP, no merge, owner not asked to test.

**Result (reconciled, not a single run): 2,633 collected /
2,532 passed / 0 failed / 101 skipped / 0 errored.** The R5 sole
failure, the named TTFT timing flake
`tests/test_performance_cluster.py::test_ttft_and_stage_timings_on_real_stream_route`,
passed inside chunk 03-04 this run; its tolerance was not
weakened, and one green chunk does not prove the flake fixed.
This shard alone is not a green full suite, and no single green
full-suite run is claimed.

## Shard definition and method

- Shard = remaining files of sorted `tests/test_p*.py`:
  `ls tests/test_p*.py | tail -n +558` = **556 files**,
  `tests/test_p51b19_h.py` … `tests/test_providers.py`
  (of 1,113 `test_p*.py` files total; list md5
  `85be80cd85597676c02b9fc0e8646e9b`, identical to R5). Counted
  chunk file lists concatenate to exactly that list: no gap,
  no overlap between counted chunks.
- Runner, explicit file list per chunk, scratch `/dev/shm/r6p2`:
  `.venv-linux/bin/python scripts/run_isolated_tests.py
  --cached-embeddings --scratch-dir /dev/shm/r6p2 --timeout 3600
  -- -rs --tb=short <files>` (`.venv-linux` is a symlink to the
  shared `../sangam/.venv-linux`, as in sibling lanes; untracked,
  not committed). `--timeout 3600` is a wall limit only; test
  selection and assertions unchanged.
- **Contaminated attempts, not counted:** `/dev/shm` is an 800 MB
  tmpfs shared with parallel R6 lanes (`r6p1`, `r6ho`, `r6ag2`).
  The first pass filled it: 8 of 11 chunks failed with
  `OSError: [Errno 28] No space left on device` /
  `sqlite3.OperationalError: database or disk is full`
  (chunks 00: 14 failed, 01: 11 failed/1 skipped, 03-00: 17
  failed, 03-01: 5 failed/3 errors, 03-02: 26 failed/9 errors,
  03-04: 26 failed, 03-05: 4 failed/62 skipped, 03-06: 2
  failed/38 skipped/8 errors; collected counts still matched
  the table below). Those are environment failures, not
  candidate results, and are excluded. Each affected chunk was
  rerun in full, gated on ≥350–631 MB free on `/dev/shm`;
  chunk 03-02 filled the tmpfs again twice (26 failed/9 errors,
  then 66 failed/26 errors, both disk-full) and one chunk-00
  attempt died during snapshot copy (exit 120, no pytest log),
  so 03-02 was finally run as four 5-file sub-chunks. Only the
  clean runs in the table are counted; no counted log contains
  a disk-full error.

## Chunk results (reconciled, counted runs only)

| Chunk | Files | Range | Collected | Passed | Failed | Skipped | Errored | Pytest time |
|---|---:|---|---:|---:|---:|---:|---:|---:|
| 00 | 139 | `test_p51b19_h` … `test_p51b41_e` | 423 | 423 | 0 | 0 | 0 | 176.37s |
| 01 | 139 | `test_p51b41_f` … `test_p51b63_b` | 242 | 241 | 0 | 1 | 0 | 186.33s |
| 02 | 139 | `test_p51b63_c` … `test_p51b8_a_chat` | 473 | 473 | 0 | 0 | 0 | 175.14s |
| 03-00 | 34 | `test_p51b8_b_features` … `test_p51b98_d_desktop` | 195 | 195 | 0 | 0 | 0 | 73.10s |
| 03-01 | 26 | `test_p51b98_f` … `test_p7_15_graph_canvas` | 212 | 212 | 0 | 0 | 0 | 111.83s |
| 03-02a | 5 | `test_p7_16_local_engines` … `test_p7_2_account_security` | 42 | 42 | 0 | 0 | 0 | 78.32s |
| 03-02b | 5 | `test_p7_2b_mobile_qr` … `test_p7_6_auto_routing` | 62 | 62 | 0 | 0 | 0 | 71.81s |
| 03-02c | 5 | `test_p7_7_context_efficiency` … `test_p8_agent2_depth` | 33 | 33 | 0 | 0 | 0 | 16.74s |
| 03-02d | 5 | `test_p8_big1` … `test_p8_code2_depth` | 51 | 51 | 0 | 0 | 0 | 38.68s |
| 03-03 | 20 | `test_p8_conn1` … `test_p9_flow` | 187 | 187 | 0 | 0 | 0 | 84.55s |
| 03-04 | 19 | `test_p9_func_dead_controls` … `test_phase4` | 189 | 189 | 0 | 0 | 0 | 89.38s |
| 03-05 | 11 | `test_phase4_media_jobs` … `test_preowner_honest_riders` | 196 | 134 | 0 | 62 | 0 | 40.22s |
| 03-06 | 7 | `test_proficiency_eval` … `test_provider_mock_server_acceptance` | 215 | 177 | 0 | 38 | 0 | 57.12s |
| 03-07 | 2 | `test_provider_resilience_contracts` … `test_providers` | 113 | 113 | 0 | 0 | 0 | 64.12s |
| **Total** | **556** | | **2,633** | **2,532** | **0** | **101** | **0** | |

2,532 + 0 + 101 = 2,633. Counted runner logs (untracked, in
this worktree's `test-results/`):
`isolated-pytest-20261225-135639-d8c4166de0ee.log` (00),
`…-132154-f4ed34a22621.log` (01), `…-125436-db0c86e0b79d.log`
(02), `…-131401-f4d2faeec418.log` (03-00),
`…-131530-cf2ce115a953.log` (03-01),
`…-140101-62c087d979d7.log` / `…-140538-55dcde27042d.log` /
`…-140656-db485eb49137.log` / `…-140716-7b26f6890030.log`
(03-02a–d), `…-130438-e1f8da769eae.log` (03-03),
`…-132003-b9b96d000503.log` (03-04),
`…-131308-f5a2f14c12c3.log` (03-05),
`…-131159-ab3e550520a6.log` (03-06),
`…-131031-7b5b1f2e1304.log` (03-07). The not-counted
disk-full logs from 12:49–13:38 UTC sit alongside them.

## TTFT timing flake — passed in-chunk, tolerance untouched

`test_ttft_and_stage_timings_on_real_stream_route` (chunk
03-04, 189/189 passed) is the test that failed R5 under
contention (client 211.6 ms vs server 97 ms, 114.6 ms against
the 100 ms tolerance) and passed isolated quiet there. This
run it passed inside its chunk under parallel-lane load, with
no tolerance change and no code change. Per §8 counting rule 5
it stays a named flake: green here, not proven fixed.

## Skips — 101, with reasons (untested, not passed)

From `-rs` output of the counted runs, grouped by file and
exact reason (identical grouping to R5):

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

As recorded in R5, the 100 "not yet implemented" skips are
unconditional `pytest.skip(...)` placeholder bodies whose
reason wording is stale (the named classes exist), but the
behaviours they name remain **untested**, not passed. The 1
git-tree skip is an isolated-copy limit: that structure audit
leg is untested by this shard.

## Warnings (5 counted chunk summaries)

- Duplicate OpenAPI operation ID `health_check_health_get`
  (FastAPI `UserWarning`) in chunks 03-04 and 03-05.
- Pydantic V2 valid-config-keys `UserWarning` in chunks 03-06
  and 03-07.
- `PytestUnhandledThreadExceptionWarning` in chunk 03-01
  (`test_p7_11b_preferences.py::test_auto_title_tags_and_ghost_and_profile`):
  aiosqlite connection worker thread hit
  `RuntimeError: Event loop is closed` at teardown. The test
  itself passed; recorded as-is, not fixed in this lane.

## What this does and does not prove

- Proves: on candidate `d25def2c1`, the second half of shard P
  (556 files) reconciles to 2,633 / 2,532 / 0 / 101 / 0 as
  above, with the R5 TTFT flake passing in-chunk and its
  tolerance untouched. The disk-full attempts prove only that
  an 800 MB shared `/dev/shm` cannot hold several parallel
  lanes' snapshots; they are not candidate evidence either way.
- Does not prove: a single green full-suite run (this is a
  reconciled shard), anything about other §8 shards, the 101
  skipped legs, or Windows behaviour. Merging this evidence
  doc makes a new candidate and restarts the gate at §1 for
  the merged tree.
