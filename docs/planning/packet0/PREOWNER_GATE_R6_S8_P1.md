# PRE-OWNER-GATE R6 — §8 suite shard P, first half (P1)

Date: 2026-12-25 (IST). Lane: `packet0/gate-r6-s8p1` in
`~/workspace/sangam-r6-p1`. Candidate:
`development-one@d25def2c18a65d5779d41a0328980efc90855b0d`
(tree `e218b807ee95dda0746f0e386c0076bfbc69628f`), unchanged
throughout — no code changes were needed in this lane.
No push, no ZIP, no merge, owner not asked to test.

## Shard definition

Same split as R5 P1 (`PREOWNER_GATE_R5_S8_P1.md`): first 557
files of the sorted `tests/test_p*.py` list (1,113 such files
on the candidate): `ls tests/test_p*.py | head -557`, from
`tests/test_p10_agent_live.py` to `tests/test_p51b19_e.py`.
Same 22 sequential, non-overlapping chunks (1–4, 5a–10c) with
the same file boundaries as R5; boundary first/last files were
asserted against the R5 record before running. The explicit
file list was passed to the isolated runner:

```bash
.venv-linux/bin/python scripts/run_isolated_tests.py \
  --cached-embeddings --scratch-dir <scratch, see below> \
  --tag r6-s8-p1-c<chunk>[r] --timeout 3600 \
  -- -q --tb=short -ra <explicit chunk file list>
```

(`.venv-linux` was a symlink to the shared
`../sangam/.venv-linux`, as in sibling lanes; removed before
commit, never staged.)

## Result — reconciled, not a single run

This is a **reconciled** result (PREOWNER_GATE.md §8 rule 2):
22 sequential, non-overlapping chunks, all on the exact
candidate above, 2026-12-25. Every one of the 557 files is in
exactly one counted chunk. It is **not** a single green
full-suite run, and says nothing about the other §8 shards.

| Count | Value |
|---|---|
| Collected | 5,854 |
| Passed | 5,850 |
| Failed | 0 |
| Skipped | 4 |
| Errored | 0 |
| Warnings | 23 |

Counts are summed from the runner-output summary line of each
counted chunk below (collected = passed + failed + skipped +
errored; no xfail/xpass/deselected in any counted chunk
summary). Same collected/passed/skipped as R5 P1 on
`2302fc8a8`; warnings 23 vs 22 (chunk 5c: 2 vs 1).

## Chunks (runner output only)

Log per counted chunk:
`test-results/isolated-pytest-r6-s8-p1-c<chunk>[r].log`
(untracked runner output, not committed). Scratch: chunks
5a–10c counted runs used `/dev/shm/r6p1` as instructed;
chunks 1, 2, 3, 4, 6b, 6c, 8b, 8c counted runs (suffix `r`)
used `~/workspace/sangam-r6-scratch-p1` — see "Invalid
attempts" for why.

| Chunk | Files | First file | Last file | Runner summary |
|---|---|---|---|---|
| 1r | 55 | tests/test_p10_agent_live.py | tests/test_p17_extract.py | 558 passed, 1 warning in 1834.22s (0:30:34) |
| 2r | 57 | tests/test_p17_perf_stress.py | tests/test_p25_perf_stress.py | 574 passed, 3 warnings in 988.61s (0:16:28) |
| 3r | 49 | tests/test_p25_ui18.py | tests/test_p33_creative_everyday.py | 586 passed, 9 warnings in 1566.86s (0:26:06) |
| 4r | 52 | tests/test_p33_extract_rag.py | tests/test_p3_11_run_board.py | 583 passed, 1 warning in 1628.76s (0:27:08) |
| 5a | 10 | tests/test_p3_12_spec_workflow.py | tests/test_p3_21_pi_layering.py | 195 passed in 112.98s (0:01:52) |
| 5b | 11 | tests/test_p3_22_science_skill_pack.py | tests/test_p3_30_record_replay_noise.py | 220 passed, 1 warning in 99.84s (0:01:39) |
| 5c | 10 | tests/test_p3_31_team_mailbox_board.py | tests/test_p3_3_run_guardrails.py | 243 passed, 2 warnings in 145.60s (0:02:25) |
| 6a | 8 | tests/test_p3_40_research_depth_widgets.py | tests/test_p3_48_scorers_reproduce.py | 224 passed, 4 skipped, 1 warning in 88.89s (0:01:28) |
| 6br | 11 | tests/test_p3_49_deep_research_pipeline.py | tests/test_p3_59_pi_layering_durable.py | 209 passed in 873.19s (0:14:33) |
| 6cr | 9 | tests/test_p3_5_redteam.py | tests/test_p3_65_team_pipeline.py | 162 passed in 706.88s (0:11:46) |
| 7a | 9 | tests/test_p3_66_gotify.py | tests/test_p3_73_evidence.py | 204 passed in 115.89s (0:01:55) |
| 7b | 14 | tests/test_p3_74_ops_channels_backups.py | tests/test_p40_perf_stress.py | 189 passed, 1 warning in 135.30s (0:02:15) |
| 7c | 17 | tests/test_p40_ui33_mobile.py | tests/test_p43_office.py | 179 passed, 2 warnings in 182.63s (0:03:02) |
| 8a | 21 | tests/test_p43_perf_mobile_stress.py | tests/test_p46_ui39_mobile.py | 192 passed in 134.37s (0:02:14) |
| 8br | 20 | tests/test_p47_creative_everyday.py | tests/test_p49_office.py | 244 passed in 884.65s (0:14:44) |
| 8cr | 19 | tests/test_p49_perf_mobile.py | tests/test_p50_jarvis.py | 175 passed in 810.39s (0:13:30) |
| 9a | 23 | tests/test_p50_office.py | tests/test_p51b102_a.py | 215 passed in 125.21s (0:02:05) |
| 9b | 34 | tests/test_p51b102_d_desktop.py | tests/test_p51b10_d_desktop.py | 214 passed in 342.44s (0:05:42) |
| 9c | 34 | tests/test_p51b10_e_backend_security.py | tests/test_p51b117_c_welcome.py | 183 passed in 444.14s (0:07:24) |
| 10a | 30 | tests/test_p51b117_d_desktop.py | tests/test_p51b122_a.py | 167 passed in 249.07s (0:04:09) |
| 10b | 33 | tests/test_p51b122_f.py | tests/test_p51b12_d_desktop.py | 173 passed, 2 warnings in 319.29s (0:05:19) |
| 10c | 31 | tests/test_p51b12_e_backend_security.py | tests/test_p51b19_e.py | 161 passed in 33.91s |

## Failures

None in the counted chunks. No FAILED or ERROR lines in any
counted chunk log, so there was nothing to reproduce in
isolation and no fix was made; nothing was weakened, no
waivers.

## Skips (4, with reasons — §8 rule 6)

All in chunk 6a, all the same reason — the real-render
motion engine is not installed in this environment, so these
legs are untested, not passed:

- `tests/test_p3_41_motion_explainer.py:204` — no
  SANGAM_MOTION_ENGINE_PYTHON with manim (real-render tests skip)
- `tests/test_p3_41_motion_explainer.py:226` — same reason
- `tests/test_p3_41_motion_explainer.py:242` — same reason
- `tests/test_p3_41_motion_explainer.py:362` — same reason

## Invalid attempts (not counted, named for honesty)

- First pass, all 22 chunks on the instructed scratch
  `/dev/shm/r6p1`: 14 chunks completed clean (the counted
  5a–10c above, zero ENOSPC in their logs). Chunks 1, 2, 3,
  4, 6b, 6c, 8b, 8c failed with `database or disk is full` /
  `OSError: [Errno 28] No space left on device` throughout
  (150 failed / 17 errors across those 8 logs, every one
  ENOSPC-tainted). Root cause: `/dev/shm` is an 800 MB tmpfs
  shared by all parallel R6 lanes; one lane's snapshot plus
  test data alone reached ~414 MB, so concurrent lanes filled
  it. That is an environment failure, not a product failure —
  the same 8 chunks rerun complete and clean (suffix `r`)
  on a unique workspace scratch
  (`~/workspace/sangam-r6-scratch-p1`, the AGENTS.md method),
  which is the one deviation from the instructed scratch,
  made only because the instructed scratch could not produce
  a valid result. The ENOSPC logs
  (`isolated-pytest-r6-s8-p1-c{1,2,3,4,6b,6c,8b,8c}.log`)
  contribute nothing to the counts above.
- Two rerun attempts were killed by VM restarts with no
  summary line (chunk 1r at ~70% shown, no failures; chunk
  6br at ~80% shown, no failures); both were rerun to
  completion as the counted chunks above.

## Scope notes

- Other §8 shards were not touched; no push, no ZIP, no merge.
- This shard result alone does not pass the gate; the gate
  verdict belongs to the full R6 record on the exact
  candidate.
