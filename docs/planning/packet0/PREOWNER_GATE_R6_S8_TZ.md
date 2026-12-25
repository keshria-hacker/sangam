# PRE-OWNER-GATE R6 §8 suite shard T–Z — candidate `d25def2c1`

Run 2026-12-25, Linux VM, lane `packet0/gate-r6-s8tz` in
`~/workspace/sangam-r6-tz`, from exact candidate
`development-one@d25def2c1` (tree clean at start). Local
only, no push, no ZIP, owner not asked to test. Checklist
[PREOWNER_GATE.md](PREOWNER_GATE.md) §8 counting rules.
This record is **not merged** — merging restarts the gate.

**Shard verdict: PASS.** 286 collected / 285 passed /
0 failed / 1 skipped / 0 errored, one isolated-runner
invocation (21 `tests/test_[t-z]*.py` files, scratch
`~/workspace/r6tz2`, `--timeout 1800`): runner exit 0,
`285 passed, 1 skipped, 3 warnings in 1555.55s`. Skip:
`tests/test_websearch.py:73` live-only
(`SANGAM_LIVE_NETWORK=1`). Delta vs R5 T–Z: identical
286/285/0/1. This is one shard only — not a single green
full-suite run and does not pass the gate. An earlier
parallel attempt on this shard was terminated (SIGTERM)
part-way with no failures shown; that partial run is not
counted, per §8 rules.
