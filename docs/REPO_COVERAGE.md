# REPO_COVERAGE.md — Internal verification summary

**Note:** earlier versions of this file mapped external reference projects to
Sangam features. That mapping was removed on purpose; the capability map lives in
[`ALL_IN_ONE_COVERAGE.md`](ALL_IN_ONE_COVERAGE.md) and never names externals.

This file is now the dated verification snapshot for the current branch.

---

## Snapshot — 2026-10-26 · branch `integration/full-program`

### Verification actually run this session (not historical claims)

- Backend: every `.py` in `mainfiles/backend` and `tests` byte-compiles (2 passes).
- Frontend: `node --experimental-vm-modules scripts/check_frontend_modules.mjs` —
  **66 modules parse + link** (includes the new `features/tabs/features.js` registry).
- Renamed identifiers verified end-to-end: the local-diffusion image engine
  (`DIFFUSION_URL` env with legacy alias, `LocalDiffusionEngine`, `PromptControls`,
  `local-diffusion` engine name) across engines/service/routes/tests.
- A headless pytest run of the full suite was started; its dated result is recorded
  in the git commit message when it completes. Historical counts below are dated
  evidence only, not current guarantees.

### New this session

- **Independent feature tabs** (`frontend/js/features/tabs/features.js` + rebuilt
  `tabs.js`): every Work/Create/Library section opens as its own closable tab with
  mount-once state; grouped "+" picker; middle-click close; legacy ids still resolve.
- **Origin-name scrub** across backend comments, frontend, tests, docs and skill-pack
  metadata; functional identifiers renamed with compat (`DIFFUSION_URL`).
- Docs rewritten: README (v1.2), NOTICE, this file, ALL_IN_ONE_COVERAGE.

### Standing honest limits (unchanged, not claimed otherwise)

- Live-model runs, live OCR/voice engines, real phone QR scans, real-LAN pairing,
  Docker isolation and real-driver browser runs were never verified on this machine.
- Broad Ruff/MyPy/Bandit findings remain; targeted checks pass.
- Playwright e2e requires a running backend test-mode server + browser.

---

## Historical dated evidence (kept for context only)

- 2026-10-14: pytest 1165 passed / 100 skipped / 0 failed (targeted re-run).
- 2026-10-09: pytest 1148 passed / 100 skipped; Playwright golden-1..6 headings passed.
- These are dated facts about past runs; always re-run locally for current status.
