# Phase 26 P26-HARNESS (2026-12-15)

Branch `phase26/harness`, base `7a962790` (Phase 25 complete).
Counts unchanged 729/4/0; no push, no packaging, no white-box,
flagged untouched, language held. RESUME/CODEX/ARCHITECTURE/
CHANGELOG not edited (coordinator consolidates).

Mission: kill the three harness fragilities recorded at the
Phase 25 close. All three root-caused; two fixed outright, the
hang bounded honestly (not reproduced).

## 1. auth/api table-init order-dependence (30 tests) — FIXED

Reproduced exactly at base, isolated runner, standalone:
`tests/test_auth.py` 27 failed / 61 passed
(`no such table: users`), `tests/test_api.py` 3 failed / 53 passed
(`no such table: provider_keys`) — the recorded 30. In the
24-section round-robin each file is first in its section
(test_api index 7 → s08, test_auth index 8 → s09), so no
predecessor had run; in alphabetical/full order a predecessor
helper that assigns `settings.DATABASE_URL` to a tmp file (direct
assignment, not monkeypatch — it leaks) left a file-backed engine
behind and both files passed on it.

Root cause is production code, not just tests: the conftest
in-memory `DATABASE_URL` (`sqlite+aiosqlite://`, the documented
in-memory mode) got **NullPool** in
`backend/database.py:_sqlite_pool_kwargs`, so every connection
checkout was a different empty database and `create_all` landed on
a throwaway connection. In-memory mode could not work at all.

Fixes:
- `mainfiles/backend/database.py`: in-memory SQLite gets
  **StaticPool** (one shared connection — the only coherent
  in-memory pool), including under the `SANGAM_DB_POOL=0` kill
  switch (which still restores NullPool for file DBs).
  `tests/test_p11_perf.py` pin updated with reasoning, plus a
  kill-switch coherence assertion.
- `tests/test_auth.py` / `tests/test_api.py`: run-time
  self-binding (once, in their central table helpers — not
  import-time, which would hijack a whole collected section) to
  their own in-memory DB, so neither file depends on whatever a
  predecessor leaked, including a tmp file whose directory is
  already gone. No assertion changed; the two api tests that
  imported `reset_db` directly now use the file's wrapper.

## 2. s15 section-order hang — NOT REPRODUCED, BOUNDED

Original Phase 25 s15 file list (21 files, offset 14 of 500
top-level, round-robin 24) run isolated with
`--cached-embeddings`: **307 passed in 82.47s**, slowest single
test 6.31s (`test_p6_d_perf_margins` subprocess import probe),
then `test_opt3_startup_hot_paths` 4.97s. No file hangs; every
candidate wait in the section is already bounded (subprocess
timeouts 30–120s, thread joins 10s, live-polls 6s). The recorded
hang is consistent with parallel-section CPU contention pushing a
section past the runner timeout (Phase 23 s15 took 1,368s vs
~120s at Phase 24), which died as a truncated dot log naming no
test.

Bound: per-test timeout in `tests/conftest.py` — default 300s,
`SANGAM_TEST_TIMEOUT_SECONDS` overrides (0 disables; the isolated
runner now passes the var through), SIGALRM + faulthandler dump of
every thread's stack, failing the one hung test **by name**.
Unix/main-thread only; Windows direct runs are a no-op and keep
the runner timeout. Proven with a temporary 30s-sleep probe at a
2s bound: failed in 2.16s, named, stack dumped (probe deleted).

## 3. Mock-provider registry leak — FIXED (isolation)

22 test files set `SANGAM_MOCK_PROVIDER=1` at module level;
collection imports every file in a section before any test runs,
so the var leaked process-wide (registry already reconciled live
via `providers._reconcile_mock`; the env stayed set).
`tests/conftest.py` now: captures the pre-collection baseline,
resets to it at collection finish, and re-applies `=1` only for
tests whose module declares it at module level (cached source
scan — env-diff attribution at `pytest_pycollect_makemodule` does
not work, pytest imports inside `Module.collect`; that first
attempt broke the crew mock tests and was replaced). Setup hook
is authoritative per test, so a monkeypatch restore cannot
re-leak. Operator-supplied baseline `=1` is honoured (no
isolation). Declaring files keep the mock for their own tests —
proven by `test_p3_16_crew_mode` in the neighbours run.

Same leak class found while verifying s15 (new composition after
adding `test_p26_harness.py` shifts round-robin): 
`test_executor_coverage.py` (8 classes) plus
`test_agent_behaviour_cluster.py` (2 tests) and
`test_security_redaction.py` (1 test) cleared the process-global
skills registry (`registry.skills = {}`) without restoring, so a
later file's `skill_context(["debugging"])` found nothing. All
now save/restore (`addCleanup` / monkeypatch, `_dependencies`
absence handled). No assertions changed anywhere in this batch.

## New tests

`tests/test_p26_harness.py` (3): in-memory DB survives across
sessions (the exact standalone-auth failure shape); mock env does
not leak into a non-declaring file; per-test timeout hook pin.

## Evidence (isolated runner, scratch `/dev/shm/p26harness`)

- Base standalone: auth 27F/61P, api 3F/53P (the 30).
- Final auth standalone: **88 passed** (64.27s).
- api+auth reversed + p11: **150 passed**; auth+api alphabetical:
  **144 passed**.
- Mock neighbours (p3_16 crew + p26 + providers + opt2 mock loop
  + p23 QA windows + extensions): **146 passed**, 50 subtests.
- Registry-leak order (executor + agent_behaviour +
  security_redaction, then p8_agent1_depth): **70 passed**.
- s15 new composition (501 top-level): **277 passed, 23 skipped**
  (102.10s). s15 original Phase 25 list with
  `--cached-embeddings`: **307 passed** (82.47s). Without the
  flag, `test_p3_2_memory_upgrade` fails 6 in-section *and*
  standalone isolated (embedding download blocked by the fixture
  audit hook) and passes 18/18 with the flag — environment, not
  order; recorded honestly, not fixed here.
- Timeout probe: 30s sleep failed named at 2.16s under a 2s bound.
- Ruff clean on every touched test file.

## Honest leftovers

- Hang itself not reproduced; if it recurs, the per-test bound
  names it instead of eating the section.
- Other predecessor-leak families surely remain (settings
  DATABASE_URL direct assignment is widespread); this batch fixed
  the recorded ones plus the skills-registry instance it exposed.
  The 300s bound is above every legitimate single test seen
  (slowest in s15: 6.31s); a milestone run under heavy parallel
  contention can raise it via the env var.
- StaticPool means one shared connection for in-memory mode:
  concurrent sessions serialise on it. Production default is
  file-backed (pooled, unchanged); in-memory is the documented
  test mode.
