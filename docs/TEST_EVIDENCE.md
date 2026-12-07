# Test evidence — how to verify the suite claim

**Written:** 2026-12-07 (stabilisation batch 13, D-STAB13-11). This doc explains
the layout of `test-results/`, the reconciled-runs method, and where the current
evidence lives — so a new contributor can verify the suite claim from docs
alone instead of trusting a number in `RESUME.md`.

## 1. The claim, and what backs it

The current claim (after each stabilisation batch, in `docs/planning/RESUME.md`)
is a reconciled full-suite count: passed / skipped / failed, with every failure
either fixed in-batch or re-proven standalone as a known split-run artifact.
**No single green full run is claimed** — the full suite is run in splits (see
§3), and the splits are reconciled arithmetically against the previous batch's
baseline plus the new tests.

At the programme close-out the verified suite was **3,280 passed / 108 skipped /
0 failed**; at stabilisation batch 12 it was **3,452 passed / 108 skipped /
3 failed**, the 3 being known split-run artifacts re-proven standalone
(`test_api.py` + `test_skill_discovery.py`, 65/65). The batch-13 numbers are in
`RESUME.md` / `CHANGELOG.md` (this batch's verification section).

## 2. Layout of `test-results/`

`test-results/` holds 2,000+ files (logs, JSONs, bench scripts, fixtures). The
naming is the index:

| Pattern | What it is |
| --- | --- |
| `isolated-pytest-YYYYMMDD-HHMMSS.log` | One isolated-runner invocation (see §3). The filename timestamp is the evidence key cited in `RESUME.md` / `CODEX_PROGRESS.md`. |
| `isolated-pytest-stab<N>-s<k>.log` / `…-int.log` | The per-split logs of a stabilisation batch's reconciled run (sixths `s1`–`s6` + integration `int`). |
| `isolated-pytest-stab<N>-artifact.log` | Standalone re-proof of that batch's split-run artifacts. |
| `stab<N>-*.log` / `stab<N>-bench.py` | Focused / neighbour runs and the benchmark scripts for a batch (e.g. `stab5-bench.py`, `stab4-bench.py`). |
| `close-*.log` / `close-*.json` / `close-q*.txt` | Programme close-out evidence (quarter logs `close-q0.txt`…, `close-git-series.json`, `isolated-pytest-20261206-111303.log`). |
| `live-provider-acceptance-<YYYY-MM-DD>.jsonl` | Live-provider acceptance outcomes, when a live run exists (BLOCKED otherwise — no live provider account exists here). |
| `a11y-*.log`, `ws2-*.log` | Accessibility probes and workspace-sweep runs. |
| `*.py` (e.g. `stab4-bench.py`, `a11y-audit-probe.py`) | The probe/bench scripts themselves, kept next to their logs. |

To find a batch's evidence: search `RESUME.md` for the batch, copy the log
filenames it cites, and read those files in `test-results/`. Every batch entry
cites its logs by name; a claim without a cited log is not evidence.

## 3. How the suite is run (the isolated runner)

Plain `pytest tests` **fails at collection in this shell** — use the isolated
runner:

```bash
.venv-linux/bin/python scripts/run_isolated_tests.py --cached-embeddings --scratch-dir /dev/shm/sangam-suite [pytest args / test paths]
```

What it does: copies the working tree into a scratch snapshot, runs pytest there
with isolated configuration and data (`--cached-embeddings` reuses the local
MiniLM archive instead of downloading it; `--timeout` caps a run). Never stage
or commit the scratch snapshot; never run the suite against the live database.

**Splits (reconciled runs).** The full suite does not fit one `/dev/shm` run
(the tmpfs fills — the voice tests fail with `database or disk is full` when it
does), so batches run it in splits — quarters at close-out, sixths since batch
6 — round-robin by file order, plus a separate integration run (42 tests).
Reconciliation is arithmetic and is written out in the batch entry: the splits'
passed counts plus the standalone-proven artifacts must equal the previous
batch's standalone-pass total plus the new tests, with skipped identical.
A split that fails for an unknown reason is re-run, not waved through.

## 4. Known split-run artifacts (re-proven standalone every batch)

These fail only when files run in a particular split order, and pass standalone;
each batch re-proves them before calling them artifacts:

- `test_api.py` provider-key deletions — `EncryptionError: MASTER_KEY not set`
  (key setup comes from another file's import order in the split).
- `test_skill_discovery.py` — same file-ordering family (proven with
  `test_api.py`, 65/65 in batch 12).
- `test_provider_keys_scoping.py` — 15/15 standalone.
- `test_sg0654_browser_progress` — timing flake (7/7 standalone in batch 11).
- TTFT timing flake (`test_ttft_and_stage_timings_on_real_stream_route`) and
  `test_db_hot_paths_query_profile` wall-clock sensitivity.
- `test_voice.py` disk-full failures when `/dev/shm` fills (9/9 standalone).

A failure that is NOT on this list, or that fails standalone too, is a real
regression until proven otherwise.

## 5. Browser (e2e) evidence

- `tests/e2e/verify_workspace_tabs.py` — the full workspace-tabs suite (377 PASS
  at batch 10, zero uncaught browser errors); run it the same way, in full, not
  `--only` a subset, when a batch touches the frontend.
- `tests/e2e/verify_app_smoke.py` + `tests/e2e/visual-baselines/README.md` —
  smoke + visual baselines (desktop/tablet/mobile × light/dark/high-contrast,
  0.4% threshold, `--update-visual-baselines`).
- `tests/e2e/verify_responsive.py` — 29 surfaces + project-delete dialog at
  1280/768/390 (batch 10 gate).
- The **Browser release checks** CI job (`.github/workflows/ci.yml`,
  `browser-release`) runs two isolated Chromium suites; the gate fails if either
  suite fails or skips a check.
- `scripts/verify_browser_release.py --download-fixtures` is the release check;
  its hash fixtures live in `test-results/`.

## 6. What is NOT evidence

- A single green focused run (it proves the changed code, not the suite).
- A green count quoted without its log filenames.
- Fixture-only results claimed as live-provider, screen-reader, or live-voice
  acceptance — those stay BLOCKED and are recorded as such, never claimed from
  fixtures.
