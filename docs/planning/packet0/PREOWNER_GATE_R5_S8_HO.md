# PRE-OWNER-GATE R5 — §8 suite shard H–O

Candidate: `development-one@2302fc8a8`, lane branch
`packet0/gate-r5-s8hm`, run 2026-12-25 (IST). Counting per
[PREOWNER_GATE.md](PREOWNER_GATE.md) §8: numbers below are from
the isolated-runner output only. This shard is a **reconciled**
set of partial runs (parts named below), not a single green
full-suite run, and no such claim is made. §8 Q–Z was not run
(blocked); `sangam-suite-a2`/`sangam-suite-b` were not touched.

## Result

44 files match `tests/test_[h-o]*.py` (no `test_h*` or
`test_n*` files exist; the O part is `test_opt*` +
`test_output_validation.py`).

**Collected 593 / passed 587 / failed 0 / skipped 6 /
errored 0.**

No failures, so no isolation reproductions or fixes were
needed in this lane; no test was weakened and no code changed.

## Parts (reconciled, non-overlapping, cover all 44 files)

Runner for every part:
`.venv-linux/bin/python scripts/run_isolated_tests.py
--cached-embeddings --timeout 1800 --scratch-dir
~/workspace/sangam-r5-scratch-hm-<part> -- <files> -q -rs`
(the i–k part used the same form; an earlier whole-shard
attempt hit the runner's default 540 s cap under machine
contention and a later l-part was killed by a VM restart —
both were discarded, not counted, and rerun as the parts
below; every counted part exited 0).

| Part | Files | Collected | Passed | Failed | Skipped | Errored |
|---|---|---|---|---|---|---|
| i–k (`test_[i-k]*`) | 3 | 34 | 34 | 0 | 0 | 0 |
| l1a (language/learn/legacy_chat_delete*) | 4 | 30 | 30 | 0 | 0 | 0 |
| l1b (legacy chroma/exports/file/ownership/phase1) | 6 | 40 | 40 | 0 | 0 | 0 |
| l2a (legacy phase2–3) | 5 | 39 | 39 | 0 | 0 | 0 |
| l2b (legacy phase4–5/rag/single-owner/stale) | 5 | 77 | 77 | 0 | 0 | 0 |
| l3 (lesson/lint/live-provider/llm) | 4 | 104 | 98 | 0 | 6 | 0 |
| m (`test_m*`) | 6 | 126 | 126 | 0 | 0 | 0 |
| o1 (`test_opt[1-5]*`) | 5 | 67 | 67 | 0 | 0 | 0 |
| o2 (`test_opt[6-9]*`, output_validation) | 6 | 76 | 76 | 0 | 0 | 0 |
| **Total H–O** | **44** | **593** | **587** | **0** | **6** | **0** |

(The m part also reported 7 subtests passed; subtests are not
added to the collected/passed counts.)

## Skips (all 6, with reasons)

All in `tests/test_live_provider_acceptance.py` — live legs,
untested, not passed (§8 rule 6):

- Lines 558, 590, 616, 650, 665 (5 tests): "live provider
  checks disabled: set SANGAM_LIVE_PROVIDERS to a
  comma-separated provider list and provide each provider's
  API key".
- Line 744 (1 test): "local server checks disabled: set
  SANGAM_LIVE_PROVIDERS to lmstudio and/or vllm".

These are the standing live-provider legs (SG-0184/SG-0189
remain Partial); no keys were used or requested.

## Ledger delta vs R4

R4 H–M was 450 collected / 444 passed / 0 failed / 6 skipped.
This run's H–M subset (i–k + l1a + l1b + l2a + l2b + l3 + m)
is **450 / 444 / 0 / 6 — identical, delta zero**: same
collected count, same 6 live-provider skips, no new failures,
none fixed (none were open in this shard). The shard extension
to N–O adds the O part only (no `test_n*` files): **+143
collected / +143 passed / 0 failed / 0 skipped**, giving the
H–O total 593 / 587 / 0 / 6 above.

No ledger items opened or closed by this shard. This is shard
evidence for the R5 gate only; the gate as a whole is not
passed by this document, and §8 Q–Z plus §11 owner Windows
proof remain outstanding.
