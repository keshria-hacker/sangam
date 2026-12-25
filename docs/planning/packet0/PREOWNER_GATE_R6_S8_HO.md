# PRE-OWNER-GATE R6 — §8 suite shard H–O

Candidate: `development-one@d25def2c1`, lane branch
`packet0/gate-r6-s8ho`, run 2026-12-25 (IST). Counting per
[PREOWNER_GATE.md](PREOWNER_GATE.md) §8: numbers below are from
the isolated-runner output only. This shard is a **reconciled**
set of partial runs (parts named below), not a single green
full-suite run, and no such claim is made. Shard definition and
method replicate the R5 H–O record
([PREOWNER_GATE_R5_S8_HO.md](PREOWNER_GATE_R5_S8_HO.md)).
The first R6 attempt at this shard was SIGTERM-killed and is
not counted.

## Result

44 files match `tests/test_[h-o]*.py` (no `test_h*` or
`test_n*` files exist; the O part is `test_opt*` +
`test_output_validation.py`).

**Collected 593 / passed 587 / failed 0 / skipped 6 /
errored 0.**

No counted failures, so no fixes were needed in this lane; no
test was weakened, no code changed, no waivers. One named
flake and several discarded contention-spoiled attempts are
disclosed below — neither is hidden in the counts.

## Parts (reconciled, non-overlapping, cover all 44 files)

Runner for every counted part:
`.venv-linux/bin/python scripts/run_isolated_tests.py
--cached-embeddings --timeout 1800 --scratch-dir /dev/shm/r6ho
-- <files> -q -rs`
(`.venv-linux` in this worktree is a symlink to the main
clone's venv, removed after the run, not committed. Every
counted part exited 0.)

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

The l2b, o1 and o2 parts were counted as per-file sub-runs
(same files, non-overlapping, same runner form) because
whole-part attempts were spoiled by shared-resource
contention (below): l2b = 49+8+10+3+7, o1 = 10+18+5+16+18,
o2 = 27+8+16+8+2+15.

## Discarded attempts (not counted) and named flake

Concurrent R6 lanes shared the 800 MB `/dev/shm` tmpfs;
several whole-part attempts (l1b twice, l2b twice, o1 twice,
o2 twice) failed with `ENOSPC` / "database or disk is full"
errors only. Per §8 rule 5 those attempts were discarded,
not counted, and rerun when space was available (per-file
for l2b/o1/o2, each started only with >450 MB free). One
l2b attempt was stopped by the lane itself once the ENOSPC
spoilage was seen. No ENOSPC failure is counted as a product
failure, and no product failure is explained away as ENOSPC:
every discarded log's failures/errors carry the disk-full
signature.

Named flake (§8 rule 5, not claimed fixed):
`test_opt9_startup_extension_visibility.py::
test_failed_extension_registration_surfaces_in_health` failed
once under contention — the startup warning named the broken
`voice` extension, yet `/health` returned
`extensions.skipped == []`. Rerun in isolation on a quieter
machine it passed (file 2/2); that rerun is the counted o2
sub-run. The intermittent health-visibility race stays named
here for the gate ledger; one green rerun does not prove it
fixed.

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

## Ledger delta vs R5

R5 H–O was 593 collected / 587 passed / 0 failed / 6 skipped
/ 0 errored. This run is **593 / 587 / 0 / 6 / 0 — identical,
delta zero**: same collected count in every part, same 6
live-provider skips, no new counted failures, none fixed
(none were open in this shard). The one new observation is
the named opt9 health-visibility flake above.

No ledger items opened or closed by this shard beyond naming
that flake. This is shard evidence for the R6 gate only; the
gate as a whole is not passed by this document, and the
other §8 shards plus §11 owner Windows proof remain
outstanding. Local only: no push, no ZIP, owner not asked to
test.
