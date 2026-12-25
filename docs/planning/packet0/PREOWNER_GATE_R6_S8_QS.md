# PRE-OWNER-GATE R6 — §8 suite shard Q–S

Date: 2026-12-25 (IST). Lane: `packet0/gate-r6-s8qs2` in
`~/workspace/sangam-suite-a2`. Local only: no push, no ZIP, no merge,
owner not asked to test, no check cut.

Owner approval: 2026-12-25 10:25 IST, Q–Z test runs approved.

Candidate (exact, clean at start apart from untracked `.venv-linux`
symlink): `development-one@d25def2c18a65d5779d41a0328980efc90855b0d`,
tree `e218b807ee95dda0746f0e386c0076bfbc69628f`.
Scope: `tests/test_[q-s]*.py` — 96 files.

This is a **reconciled shard** (eight sequential 12-file chunks on the
same HEAD, R5 Q–S method replicated), not a single green full-suite
run, and not a gate verdict.

## Result (runner output only)

Collected **1,098** / passed **1,098** / failed **0** / skipped **0** /
errored **0**. (Plus 14 subtests passed, reported by pytest separately
and not added to the collected count.) No skips, so no skip reasons.
No failures to reproduce or fix; no code or test changes in this lane.

Runner per chunk:

```bash
.venv-linux/bin/python scripts/run_isolated_tests.py \
  --cached-embeddings --timeout 1800 --scratch-dir ~/workspace/qs6 \
  -- -q -rs --tb=short <12 files>
```

| Chunk | Files (first .. last) | IST | Result | Log (`test-results/`) |
|---|---|---|---|---|
| 1 | test_q1_calm.py .. test_req_laws_agent_approval.py | 18:51–19:08 | 154 passed | isolated-pytest-20261225-132146-833343702688.log |
| 2 | test_requirement_registry.py .. test_route_hints.py | 19:09–19:16 | 316 passed, 8 subtests | isolated-pytest-20261225-133921-863525d8a57d.log |
| 3 | test_saved_themes.py .. test_schemas.py | 19:16–19:30 | 155 passed | isolated-pytest-20261225-134617-1232ee95da55.log |
| 4 | test_security_deployment.py .. test_sg0652_browser_downloads.py | 19:30–19:45 | 93 passed, 6 subtests | isolated-pytest-20261225-140045-073e2e38f98e.log |
| 5 | test_sg0652_browser_port_scope.py .. test_skill_discovery.py | 19:57–20:11 | 102 passed | isolated-pytest-20261225-142702-b14a3d897ea0.log |
| 6 | test_skill_packs.py .. test_stab11_science_gaps.py | 20:11–20:15 | 81 passed | isolated-pytest-20261225-144116-1261f2a91b33.log |
| 7 | test_stab11_skill_spec.py .. test_stab6_robustness.py | 20:15–20:26 | 104 passed | isolated-pytest-20261225-144511-75a9b7a1b560.log |
| 8 | test_stab7_error_shape.py .. test_swarm_h_docs.py | 20:26–20:34 | 93 passed | isolated-pytest-20261225-145630-46151d49e5b0.log |

Chunks are disjoint and together cover all 96 files exactly once;
counts above are summed only across these disjoint parts (§8 rule 3).

## Attempts that did not count (named, not hidden)

1. Assigned scratch `/dev/shm/r6qs2`: `/dev/shm` was 93–99% full
   (64 MB, then 14 MB free, other lanes), so all 8 chunks failed in
   `copy_sources` with `OSError: [Errno 28] No space left on device`
   before any test ran (18:51 IST). Deviation, recorded: the counted
   run used the short unique scratch `~/workspace/qs6`, as in R5.
   Partial `/dev/shm/r6qs2` copies were removed; no other lane's
   scratch was touched.
2. A runtime restart / SIGTERM killed the first chunk-5 attempt
   after 54 tests (`isolated-pytest-20261225-141517-a38213c66331.log`,
   no verdict); chunks 5–8 were resumed from the verified chunk 1–4
   checkpoint on the same HEAD. The interrupted attempt is not counted.

## Notes

- `.venv-linux` is an untracked symlink to `../sangam/.venv-linux`,
  as in R5; not committed.
- Warnings in runner output, pre-existing, no test failed on them,
  recorded not fixed in this lane: duplicate FastAPI operation ID
  `health_check_health_get` (chunks 1, 4); pydantic V2 `fields`
  config-key warning (chunk 4); `PytestUnhandledThreadExceptionWarning`
  in aiosqlite `_connection_worker_thread` during
  `test_stab6_robustness.py::test_media_job_approve_422s_on_corrupt_result`
  (chunk 7).
- This shard says nothing about the rest of §8, other shards, or the
  gate as a whole. Never quote it as a single green full-suite run.
