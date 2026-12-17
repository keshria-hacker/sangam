# REPO_COVERAGE.md — pointer to the verified capability map

**Status (2026-12-07, stabilisation batch 13):** this file used to be the dated
verification snapshot for the branch (Oct-26: "66 modules parse + link",
"README (v1.2)", pytest 1165/1148 — all superseded). It duplicated
[`ALL_IN_ONE_COVERAGE.md`](ALL_IN_ONE_COVERAGE.md), and the two copies had
drifted apart, so this file is reduced to a pointer: the capability map is
the single current record.

- **Current capability map:** [`ALL_IN_ONE_COVERAGE.md`](ALL_IN_ONE_COVERAGE.md) — 85 rows, re-verified row-by-row 2026-12-07 (shipped 60 · native-equivalent 22 · excluded 3 after the P10-DOCS row-84 reclassification), enforced by `tests/test_coverage_audit_batch6.py`. It is a Dec-7 snapshot with corrections + dated addenda: Phase 3–45 + verification capabilities are mostly not rows there (snapshot note refreshed 2026-12-17, Phase 45 complete; Phase 38 pushed remote `5152b7be` and pulled by the owner, Phase 39–45 local in this tree; push till Phase 44 instructed 2026-12-17 and running separately, its result not claimed here).
- **Current state:** `docs/planning/RESUME.md` (continuation handoff) and `docs/planning/FINAL_IMPLEMENTATION_REPORT.md` (programme close-out, 729 Implemented / 4 Partially / 0 Not implemented of 733).
- **Test evidence:** [`TEST_EVIDENCE.md`](TEST_EVIDENCE.md) — `test-results/` layout and the reconciled-runs method.

## Historical dated evidence (kept for context only)

- 2026-10-26 snapshot (superseded): frontend `node --experimental-vm-modules scripts/check_frontend_modules.mjs` — 66 modules parse + link; independent feature tabs; origin-name scrub; docs rewritten (README v1.2 — the badge was wrong, fixed 2026-12-07 to v1.0.0).
- 2026-10-14: pytest 1165 passed / 100 skipped / 0 failed (targeted re-run).
- 2026-10-09: pytest 1148 passed / 100 skipped; Playwright golden-1..6 headings passed.
- These are dated facts about past runs; always re-run locally for current status.

## Standing honest limits (unchanged, not claimed otherwise)

- QR pairing works on the owner's real phone (first success 2026-12-16;
  mobile-quality/latency and laptop chat retests still pending) and a very
  mini local model was live-tested (Phase 40). Live online providers, live
  OCR/voice engines and Docker isolation remain unexercised here.
- Broad Ruff/MyPy/Bandit findings remain; targeted checks pass.
- Playwright e2e requires a running backend test-mode server + browser.
