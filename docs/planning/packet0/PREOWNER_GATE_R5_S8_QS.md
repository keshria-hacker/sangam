# PRE-OWNER-GATE R5 — §8 suite shard Q–S

Date: 2026-12-25 (IST). Lane: `packet0/gate-r5-s8qs` in
`~/workspace/sangam-suite-a2`. Local only: no push, no ZIP, no merge,
owner not asked to test.

Owner approval: 2026-12-25 10:25 IST, “Yes, go ahead with the Q–Z
test run anyway” — explicit go-ahead for this shard.

Candidate (exact, clean at start):
`development-one@2302fc8a894d4bbf84cff76d8d8771e7bcba3b34`,
tree `acce7dfb7bd5407cb0fea63128917ef15a623fd4`.
Scope: `tests/test_[q-s]*.py` — 96 files.

This is a **reconciled shard** (eight sequential 12-file chunks on the
same HEAD), not a single green full-suite run, and not a gate verdict.
Static/frozen R5 lanes remain blocked awaiting a separate owner yes;
they were not touched.

## Result (runner output only)

Collected **1,098** / passed **1,098** / failed **0** / skipped **0** /
errored **0**. (Plus 14 subtests passed, reported by pytest separately
and not added to the collected count.) No skips, so no skip reasons.
No failures to reproduce or fix; no code or test changes in this lane.

Runner per chunk:

```bash
.venv-linux/bin/python scripts/run_isolated_tests.py \
  --cached-embeddings --timeout 1800 --scratch-dir ~/workspace/qs5 \
  -- -q -rs --tb=short <12 files>
```

| Chunk | Files (first .. last) | IST | Result | Log (`test-results/`) |
|---|---|---|---|---|
| 1 | test_q1_calm.py .. test_req_laws_agent_approval.py | 10:47–10:59 | 154 passed | isolated-pytest-20261225-051700-ade85c866158.log |
| 2 | test_requirement_registry.py .. test_route_hints.py | 10:59–11:04 | 316 passed, 8 subtests | isolated-pytest-20261225-052933-12b4586b3ac8.log |
| 3 | test_saved_themes.py .. test_schemas.py | 11:04–11:16 | 155 passed | isolated-pytest-20261225-053449-e953eeb2aadd.log |
| 4 | test_security_deployment.py .. test_sg0652_browser_downloads.py | 11:16–11:30 | 93 passed, 6 subtests | isolated-pytest-20261225-054648-4306ea6c3c19.log |
| 5 | test_sg0652_browser_port_scope.py .. test_skill_discovery.py | 11:34–11:49 | 102 passed | isolated-pytest-20261225-060425-71b263b262d2.log |
| 6 | test_skill_packs.py .. test_stab11_science_gaps.py | 11:49–11:52 | 81 passed | isolated-pytest-20261225-061901-37652b73dbb2.log |
| 7 | test_stab11_skill_spec.py .. test_stab6_robustness.py | 11:52–12:04 | 104 passed | isolated-pytest-20261225-062246-72cbe5d3c0ab.log |
| 8 | test_stab7_error_shape.py .. test_swarm_h_docs.py | 12:04–12:12 | 93 passed | isolated-pytest-20261225-063424-da689ee296b7.log |

Chunks are disjoint and together cover all 96 files exactly once;
counts above are summed only across these disjoint parts (§8 rule 3).

## Attempts that did not count (named, not hidden)

1. Whole shard in one run with the originally assigned scratch
   `~/workspace/sangam-r5-scratch-qs`: hit the runner's default
   540 s cap at ~6% under parallel-lane load, exit 124, no verdict
   (`isolated-pytest-20261225-045545-473331230a3d.log`).
2. Chunk 1 with that same scratch: 147 passed, **7 errors at setup**
   in `tests/test_ref4_controls.py` (theme-toggle / thinking-store /
   library-rows / friendly-editor / tune-divergence / workspace-memory
   page tests). Plain cause: Playwright Chromium died with
   “Socket path too long” — the assigned scratch path makes the
   Chromium singleton socket path exceed the OS limit. Harness path
   artifact, not a product assertion
   (`isolated-pytest-20261225-050459-02c2dac4a5c5.log`).
   Deviation, recorded: the counted run used the short unique scratch
   `~/workspace/qs5`; the same chunk then passed 154/154 including
   those 7 tests, confirming the cause.
3. A runtime restart killed the first chunk-5 attempt after 21 tests
   (no verdict); chunks 5–8 were resumed from the verified chunk 1–4
   checkpoint on the same HEAD. The interrupted attempt is not counted.

## Notes

- `.venv-linux` was missing in this worktree; a symlink to
  `../sangam/.venv-linux` (as in sibling R5 lanes) was created locally
  and is not committed.
- Warnings in runner output: duplicate FastAPI operation ID
  `health_check_health_get` (chunks 1, 2, 4, 7). Pre-existing warning,
  no test failed on it; recorded, not fixed in this lane.
- This shard says nothing about the rest of §8, other shards, or the
  gate as a whole. Never quote it as a single green full-suite run.
