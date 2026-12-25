# PRE-OWNER-GATE R5 — §8 suite shard P, first half (P1)

Date: 2026-12-25 (IST). Lane: `packet0/gate-r5-s8np` in
`~/workspace/sangam-r5-s8np`. Candidate:
`development-one@2302fc8a894d4bbf84cff76d8d8771e7bcba3b34`
(tree `acce7dfb7bd5407cb0fea63128917ef15a623fd4`), unchanged
throughout — no code changes were needed in this lane.

## Shard definition

First 557 files of the sorted `tests/test_p*.py` list
(1,113 such files on the candidate):
`ls tests/test_p*.py | head -557`, from
`tests/test_p10_agent_live.py` to `tests/test_p51b19_e.py`.
The explicit file list was passed to the isolated runner:

```bash
.venv-linux/bin/python scripts/run_isolated_tests.py \
  --cached-embeddings --scratch-dir <unique scratch per chunk> \
  --tag r5-s8-p1-c<chunk> --timeout <2400|3600> \
  -- -q --tb=short -ra <explicit chunk file list>
```

(`.venv-linux` was a symlink to the shared
`../sangam/.venv-linux`, as in sibling lanes; removed before
commit, never staged.)

## Result — reconciled, not a single run

This is a **reconciled** result (PREOWNER_GATE.md §8 rule 2):
22 sequential, non-overlapping chunks (1–4, then 5a–10c),
all on the exact candidate above, 2026-12-25. The chunk file
lists were diffed against `ls tests/test_p*.py | head -557`:
exact match, 557 files, each file in exactly one counted
chunk. It is **not** a single green full-suite run, and says
nothing about the other §8 shards.

| Count | Value |
|---|---|
| Collected | 5,854 |
| Passed | 5,850 |
| Failed | 0 |
| Skipped | 4 |
| Errored | 0 |
| Warnings | 22 |

Counts are summed from the runner-output summary line of each
counted chunk below (collected = passed + failed + skipped +
errored; no xfail/xpass/deselected in any chunk summary).

## Chunks (runner output only)

Scratch per chunk: `~/workspace/sangam-r5-scratch-p1-c<chunk>`;
log per chunk: `test-results/isolated-pytest-r5-s8-p1-c<chunk>.log`
(untracked runner output, not committed).

| Chunk | Files | First file | Last file | Runner summary |
|---|---|---|---|---|
| 1 | 55 | tests/test_p10_agent_live.py | tests/test_p17_extract.py | 558 passed, 1 warning in 1917.66s (0:31:57) |
| 2 | 57 | tests/test_p17_perf_stress.py | tests/test_p25_perf_stress.py | 574 passed, 3 warnings in 1184.52s (0:19:44) |
| 3 | 49 | tests/test_p25_ui18.py | tests/test_p33_creative_everyday.py | 586 passed, 9 warnings in 2153.01s (0:35:53) |
| 4 | 52 | tests/test_p33_extract_rag.py | tests/test_p3_11_run_board.py | 583 passed, 1 warning in 2111.76s (0:35:11) |
| 5a | 10 | tests/test_p3_12_spec_workflow.py | tests/test_p3_21_pi_layering.py | 195 passed in 1423.02s (0:23:43) |
| 5b | 11 | tests/test_p3_22_science_skill_pack.py | tests/test_p3_30_record_replay_noise.py | 220 passed in 1371.43s (0:22:51) |
| 5c | 10 | tests/test_p3_31_team_mailbox_board.py | tests/test_p3_3_run_guardrails.py | 243 passed, 1 warning in 1416.23s (0:23:36) |
| 6a | 8 | tests/test_p3_40_research_depth_widgets.py | tests/test_p3_48_scorers_reproduce.py | 224 passed, 4 skipped, 1 warning in 669.70s (0:11:09) |
| 6b | 11 | tests/test_p3_49_deep_research_pipeline.py | tests/test_p3_59_pi_layering_durable.py | 209 passed in 821.71s (0:13:41) |
| 6c | 9 | tests/test_p3_5_redteam.py | tests/test_p3_65_team_pipeline.py | 162 passed in 708.76s (0:11:48) |
| 7a | 9 | tests/test_p3_66_gotify.py | tests/test_p3_73_evidence.py | 204 passed in 743.96s (0:12:23) |
| 7b | 14 | tests/test_p3_74_ops_channels_backups.py | tests/test_p40_perf_stress.py | 189 passed, 1 warning in 746.42s (0:12:26) |
| 7c | 17 | tests/test_p40_ui33_mobile.py | tests/test_p43_office.py | 179 passed, 2 warnings in 435.96s (0:07:15) |
| 8a | 21 | tests/test_p43_perf_mobile_stress.py | tests/test_p46_ui39_mobile.py | 192 passed in 548.94s (0:09:08) |
| 8b | 20 | tests/test_p47_creative_everyday.py | tests/test_p49_office.py | 244 passed in 901.54s (0:15:01) |
| 8c | 19 | tests/test_p49_perf_mobile.py | tests/test_p50_jarvis.py | 175 passed, 1 warning in 745.59s (0:12:25) |
| 9a | 23 | tests/test_p50_office.py | tests/test_p51b102_a.py | 215 passed in 293.61s (0:04:53) |
| 9b | 34 | tests/test_p51b102_d_desktop.py | tests/test_p51b10_d_desktop.py | 214 passed in 329.31s (0:05:29) |
| 9c | 34 | tests/test_p51b10_e_backend_security.py | tests/test_p51b117_c_welcome.py | 183 passed in 376.62s (0:06:16) |
| 10a | 30 | tests/test_p51b117_d_desktop.py | tests/test_p51b122_a.py | 167 passed in 321.88s (0:05:21) |
| 10b | 33 | tests/test_p51b122_f.py | tests/test_p51b12_d_desktop.py | 173 passed, 2 warnings in 446.43s (0:07:26) |
| 10c | 31 | tests/test_p51b12_e_backend_security.py | tests/test_p51b19_e.py | 161 passed in 51.76s |

## Failures

None. No FAILED or ERROR lines in any counted chunk log, so
there was nothing to reproduce in isolation and no fix was
made. (The R4 TTFT timing flake and catalog-retry contention
did not recur in the counted chunks; nothing was weakened.)

## Skips (4, with reasons — §8 rule 6)

All in chunk 6a, all the same reason — the real-render
motion engine is not installed in this environment, so these
legs are untested, not passed:

- `tests/test_p3_41_motion_explainer.py:204` — no
  SANGAM_MOTION_ENGINE_PYTHON with manim (real-render tests skip)
- `tests/test_p3_41_motion_explainer.py:226` — same reason
- `tests/test_p3_41_motion_explainer.py:242` — same reason
- `tests/test_p3_41_motion_explainer.py:362` — same reason

## Incomplete attempts (not counted, named for honesty)

Parallel §8 shards contended for 1.5 CPU and the VM restarted
three times during this lane. These attempts produced no
summary line and contribute nothing to the counts above;
every file they touched was re-run to completion in exactly
one counted chunk:

- One whole-shard run: killed by VM restart at ~7%
  (466 tests shown, no failures) after ~30 min.
- Chunk 4 first attempt: killed by VM restart at ~61%;
  re-run complete as chunk 4.
- Whole chunks 5 and 6 (31 and 28 files): exceeded the
  2,400 s runner timeout under contention (chunk 5 ~54%,
  chunk 6 ~92% shown, no failures); split into 5a–5c and
  6a–6c and re-run complete.
- Chunk 7 first attempt and subchunk 7b first attempt:
  killed by VM restarts; re-run complete as 7a–7c / 7b.

## Scope notes

- §8 Q–Z shards were not touched (`sangam-suite-a2` /
  `sangam-suite-b` untouched); no push, no ZIP, no merge.
- This shard result alone does not pass the gate; the gate
  verdict belongs to the full R5 record on the exact
  candidate.
