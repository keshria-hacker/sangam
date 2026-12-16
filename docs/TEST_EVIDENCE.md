# Test evidence — how to verify the suite claim

**Written:** 2026-12-07 (stabilisation batch 13, D-STAB13-11). **Updated:** 2026-12-17 (Phase 41 complete) — latest milestone claim: Phase 41 close 8,501 passed-equivalent / 0 genuine / 112 skipped of 8,640 collected (reconciled in 24 sections + integration, raw 8,490 passed / 38 failed / 112 skipped: 25 known virtual-adapter LAN environment failures + 2 Ollama-environment + 11 seam failures fixed and delta-verified, no single green full run claimed; smoke 155 PASS, tabs 406 PASS — see RESUME Phase 41 COMPLETE section). Phase 40 close was 8,429 passed-equivalent of 8,568 collected (raw 8,418 passed / 38 failed / 112 skipped). Whole-night A-to-Z testing (white box 1,329 operations 0 server errors, black box 15 destinations 0 page errors; 3 defects fixed) and live tiny-local-model testing (Ollama + qwen2.5:0.5b, 54 checks 49 pass; 2 live defects fixed) followed the milestone; consolidation delta new + neighbours 100 passed, not a new milestone. Shape 624 test files (618 top-level), 171 settings, first-load 452,594 B gz. QR pairing works on a real phone (2026-12-16); mobile-quality and laptop chat retests pending, chat not claimed fixed for the owner. Phase 38 pushed 2026-12-16 remote `5152b7be` and pulled by the owner; Phase 39–41 local only. Phase 39 close was 8,344 passed-equivalent of 8,481 collected (raw 8,339 passed / 30 failed / 112 skipped; late defect fixes after it: delta new 20 + neighbours 356 passed, 610 test files (604 top-level), 169 settings, first-load 453,796 B gz). Phase 38 close was 8,267 passed-equivalent of 8,404; Phase 37 close was 8,202 passed-equivalent of 8,314; Phase 36 close was 8,112 passed-equivalent of 8,249; Phase 35 close was 8,041 passed-equivalent of 8,178; Phase 34 close was 7,975 passed-equivalent of 8,112; Phase 33 close was 7,907 passed-equivalent of 8,044. The verification + Q1–Q3 refinement after Phase 30 (2026-12-16) added no new full-suite milestone claim at the time: final regression tabs 406 PASS + smoke 155 PASS, delta 58 + neighbours 23 passed, Q3 coverage union 86.39% (100,319/116,118; report `docs/planning/WHITE_BLACK_BOX_VERIFICATION_2026-12-16.md`). Phase 30 close (7,654 passed-equivalent of 7,766), Phase 29 close (7,582 passed-equivalent of 7,694), Phase 28 close (7,481 passed of 7,593), Phase 27 close (7,409 passed-equivalent of 7,521), Phase 26 close (7,326 of 7,438), Phase 25 close (7,202 of 7,314) and Phase 24 close (7,182 of 7,294) are the prior records. Earlier milestone totals below are the dated record. This doc explains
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

At Phase 2B batch OPT-10 (final deep verification, 2026-12-08) the reconciled
suite is **3,595 passed / 108 skipped / 0 unreconciled failures (3,703
collected)** — sixths + integration, logs
`test-results/isolated-pytest-opt10-{collect,p1,p2,p3,p4,p5,p6,p6r,int}.log`.
The 5 in-split failures were genuine OPT-7/OPT-8 regressions fixed in-batch
(design-slop gate, duplication audit, loop-yield calibration, Alembic
`fileConfig` logger-disable, stale e2e locators + notifications `role`); see
`docs/planning/RESUME.md` (OPT-10 section) for the reconciliation arithmetic
and the per-fix evidence. End-to-end in the same batch: app smoke 155 PASS
(`test-results/opt10-app-smoke7.log`), workspace tabs 169/169 functions via
the fault-tolerant driver (`test-results/opt10-workspace-tabs2.log`), fresh-DB
walkthrough 30/30 (`test-results/opt10-walkthrough.log`), adversarial probe
41/41 (`test-results/opt10-adversarial-probe.log`).

At Phase 2C batch REF-15 (final deep verification, 2026-12-08) the reconciled
suite is **3,631 passed / 108 skipped / 0 unreconciled failures (3,739
collected)** — sixths + integration, logs
`test-results/isolated-pytest-ref15-{s1,s2,s3,s4,s5,s6,s1r,s6r}.log`. The single
in-split failure was the known OPT-3 timing artifact, re-proven 3/3 standalone.
Caveat (recorded in `docs/planning/RESUME.md`, REF-15 section): splits S2–S5
ran on intermediate snapshots predating the last e2e-only fixes; no single
green run is claimed. End-to-end in the same batch: workspace-tabs `main()`
349 PASS, app smoke 103 PASS then the known pre-existing Tune failure,
fresh-DB walkthrough 30/30, adversarial probe 41/41, offline CDN probe 11/11,
new-user walkthrough 15/15, no-provider first-run 9/9.

Phase 2D batches FIN-1 and FIN-8 ran affected + neighbour tests only (no full
suite — that is FIN-10's job): FIN-1 **155 passed** (new derivation/drift
tests + extensibility + design tokens + export/import; log
`test-results/isolated-pytest-20261208-150344.log`, copy in
`~/workspace/sangam-final/logs/fin1/isolated-fin1-tests.log`), gate tests 19
passed, `verify_theme_tokens` browser check 5 PASS; FIN-8 **46 passed**
(feature flags, JSON-store race, phone round-trip, frontend perf, extension
contract; log `test-results/isolated-pytest-20261208-150440.log`, copy in
`~/workspace/sangam-final/logs/fin8/isolated-fin8-final.log`). FIN-2 **214 passed**
(new `test_saved_themes.py` + drift + validator + gate + slop + docs + API;
gate tests 21 passed, 8 items; browser check `verify_theme_tokens` 14 PASS;
before/after probe 18 rows + 54 screenshots, 0 page errors; log
`test-results/isolated-pytest-20261208-154210.log`, copies in
`~/workspace/sangam-final/logs/fin2/`); FIN-3 **219 passed** (gate tests 7
passed, 8 items; browser check 20 PASS; before/after probe 20 rows + 56
screenshots, 0 page errors, 10-colour sweep worst derived pair 5.19:1; log
`test-results/isolated-pytest-20261208-162309.log`, copies in
`~/workspace/sangam-final/logs/fin3/`); FIN-4 **35 passed** (new
`test_fin4_hardcoded_values.py`, 9 tests; design-slop 0 FAIL / 1 WARN;
computed-style probes 24/27 identical dark/light, 27/27 contrast; 26
screenshots, 0 page errors; log `test-results/isolated-pytest-20261208-151904.log`,
copies in `~/workspace/sangam-final/logs/fin4/`); FIN-5 **95 passed / 1 skipped**
(12 affected files; 5 new browser checks + 8 neighbour checks PASS; before/after
screenshots 60 after / 54 + 6 skipped before, 0 page errors; log
`test-results/isolated-pytest-20261208-152912.log`, copies in
`~/workspace/sangam-final/logs/fin5/`); FIN-6 full app smoke **154 PASS, exit 0,
twice in a row** (runs 8 and 9b; workspace-tabs `main()` 349 PASS; gate tests 27
passed / 1 skipped; logs `~/workspace/sangam-final/logs/fin6/`); FIN-7
`ruff check tests/` **498 → 0** (backend stays 2,894 → 2,894, scoped follow-up;
isolated-runner chunks 185 passed / 106 skipped + 46 + 88 + 282 + 91 passed /
0 failed; logs in `~/workspace/sangam-final/logs/fin7/`). FIN-9's final pass
re-ran the docs-affected set (see `docs/planning/RESUME.md`, FIN-9 final-pass
entry). FIN-10 (final deep verification, this batch, branch
`fin-10-final-verification`, base `007309f5`): full suite reconciled in sixths
+ integration, `--cached-embeddings`, runner `scripts/run_isolated_tests.py`
— S1 780 passed / 1 skipped / 2 failed, S2 744 passed, S3 537 passed / 6
skipped / 7 subtests, S4 682 passed / 100 skipped / 50 subtests / 1 failed,
S5 535 passed / 14 subtests / 1 failed, S6 415 passed / 1 skipped / 1 failed,
INT 42 passed / 4 subtests — **reconciled 3,735 passed / 108 skipped / 75
subtests passed / 3,848 collected, 0 unreconciled**; the 5 in-split failures
were all re-proven standalone 3/3 (2× `test_api.py` provider-key deletions,
`test_provider_resilience_contracts` catalog retry count,
`test_skill_discovery` tree inventory, `test_workflow_task_controls`
pause/resume checkpoint — all known split-ordering/timing families, none a
regression). No single green full run is claimed (reconciled sixths +
integration, per plan §6.2). Real-Chromium evidence on the final tree, mock
provider, fresh DB: app smoke **154 PASS, 0 FAIL** (incl. Tune checks and the
model-tool-switch check — the line-3827 intermittent did not recur);
workspace-tabs `main()` **366 PASS, 0 FAIL** ("zero uncaught browser errors";
above the FIN-6 baseline of 349 — the count grew with FIN-2/FIN-3/FIN-5
checks added to the file); fresh-DB walkthrough 30/30; adversarial probe
41/41; offline CDN 11/11; new-user walkthrough 15/15; no-provider first-run
23/23 (the task's "9/9" shorthand covers its first 9 core honesty checks);
theme re-proof 8/8 (free accent `#7C3AED`, on-accent contrast 5.7:1). Gates:
design-slop 0 FAIL / 1 WARN (SLOP-07 pre-existing), gate-test set 28 passed /
1 skipped (incl. item-8 theme-contrast check), responsive checker "OK: 31
surface checks passed, 0 failures", `count_docs_numbers.py --check-arch`
exit 0, frontend modules ALL 112 PARSE + LINK, vendor 71 files match. One
genuine regression found + fixed in-batch (D-FIN10-1): FIN-7's ruff PLW0108
unsafe auto-fix inlined 25 recording lambdas in `verify_app_smoke.py` (19)
and `verify_workspace_tabs.py` (6) to bare `list.append`; Playwright 1.64's
`wrap_handler` raises `AttributeError` on builtin bound methods, so the
smoke run died at startup before any PASS — fixed with a plain-function
`_route_collector` helper at all 25 sites, plus catching test
`tests/test_smoke_route_handlers.py` (fails on the pre-fix tree, passes
after). `ruff check tests/` 0; backend ruff re-measured 2,890 (was 2,894 at
plan time, carried). Backend coverage re-measured on the final tree:
**79.46%** (35,626 / 44,837 statements over 314 files, `mainfiles/backend`)
— union of executed lines across sixths + integration JSON reports
(`cov-s{1..6,int}.json`, combine script `combine_cov.py`, combined
`cov-combined.json`; independently verified by the never-executed
intersection: 9,211 lines never executed), up from the Oct-7 66.27% dated
figure and above the pyproject `fail_under=66`; per-sixth S1 51.78%, S2
46.66%, S3 39.32%, S4 38.65%, S5 34.64%, S6 38.09%, INT 25.33%; the cov runs
re-prove the suite (pass/fail counts identical to the plain run per sixth).
All FIN-10 logs in `~/workspace/sangam-final/logs/fin10/`
(suite `isolated-pytest-fin10-{s1..s6,int}.log`, reproofs
`isolated-pytest-fin10-reproof{1,2,3}.log`, `smoke-full.log`,
`workspace-tabs-main.log`, `walk8001.log`, `cdn.log`, `newuser.log`,
`noprovider.log`, `theme-reproof.log`, `startup-migrations.log`,
`isolated-pytest-fin10-gates.log`, `responsive.log`,
`check-frontend-modules.log`, `vendor-check.log`,
`count-docs-numbers.log`, `ruff-tests-final.log`,
`isolated-pytest-fin10-catchtest-final.log`).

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

Plain `pytest tests` **fails at collection in this (Linux build) shell** — use
the isolated runner here. On a Windows laptop direct pytest
(`venv\Scripts\python.exe -m pytest tests -v`) is the documented route and,
since P23-QA-WINDOWS, is safe on a real install: conftest forces an
in-memory database + temporary state before any app code loads and the
session guard refuses to start if anything still points at live data.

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
- Alembic `env.py` `fileConfig` logger-disable (found by OPT-10, fixed
  in-batch): `fileConfig(...)` with the default
  `disable_existing_loggers=True` sets `disabled=True` on every
  already-created logger, so a test asserting a WARNING log from
  `backend.skills.executor` saw nothing when `test_alembic_chain.py` ran
  first in the split — it passes standalone. Fixed with
  `disable_existing_loggers=False`; the sixth-6 re-run is clean. Any
  logger-silence failure that appears only after an alembic import in the
  same split belongs here, not in the test.
- Loop-yield test calibration (OPT-10, test-only, not an artifact): the
  OPT-6 loop-yield test's 400k-item fixture now renders in ~0.9 s, below
  the test's 1.0 s discrimination floor — the yield mechanism itself works
  (probe delay 0.032 s). Fixture recalibrated to 1M items (2.2 s); a
  timing-floor failure on this test is a calibration issue, not a product
  regression, until the probe delay is checked.

A failure that is NOT on this list, or that fails standalone too, is a real
regression until proven otherwise.

## 5. Browser (e2e) evidence

- `tests/e2e/verify_workspace_tabs.py` — the full workspace-tabs suite (377 PASS
  at batch 10, zero uncaught browser errors); run it the same way, in full, not
  `--only` a subset, when a batch touches the frontend. `main()` stalls in its
  inline Library/documents section (pre-existing, proven on a pristine
  baseline), so since the accessibility batch the full run goes through the
  fault-tolerant driver `test-results/a11y-run-all.py`, which runs all 169
  `verify_*` functions in `main()` order and records PASS/FAIL per check —
  169/169 at OPT-10 (`test-results/opt10-workspace-tabs2.log`). The 377 figure
  counts PASS lines (each check prints several); the 169 figure counts
  functions — they are different units, not a regression.
- `tests/e2e/verify_app_smoke.py` + `tests/e2e/visual-baselines/README.md` —
  smoke + visual baselines (desktop/tablet/mobile × light/dark/high-contrast,
  0.4% threshold, `--update-visual-baselines`).
- `tests/e2e/verify_responsive.py` — 30 surfaces + project-delete dialog at
  1280/768/390 (REF-10 added `create.data`; was 29 — corrected 2026-12-08, FIN-9).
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
