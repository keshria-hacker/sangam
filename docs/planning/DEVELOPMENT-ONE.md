# development-one — canonical freeze (2026-12-23)

`development-one` at `c3ba7a53dcde631aac453247e83347a53b2d221f`
(tree `212e5332e04e64a9ffc347275f37e0109163233f`, 3,016 files,
11 commits) plus the freeze commit is the canonical base for
all new work. Local `integration/full-program` at `a8b734eb6`,
the archive branch and `main` are historical only: do not
transplant their trees, re-add the 1,417 deleted docs/probes,
or revert the 364 post-clean paths.

Owner order 2026-12-23 14:46 IST: test the report, feasibility
study and requirement collection perfectly, test the
requirements, then do everything — perfect target, never
claimed before full testing plus owner Windows/phone retest.
Programme order and definitions:
[STEP0_TK1_DEFINITIONS.md](STEP0_TK1_DEFINITIONS.md).
No push and no ZIP without a fresh explicit owner instruction.

The 2026-12-22 clean-branch plan below is kept as history; its
sequence and push-route decision have expired.

---

## Historical clean-branch plan (2026-12-22)

Owner order: new main development branch `development-one`, clean,
no unnecessary things — only what is required to develop the
software plus the requirements another AI agent (Codex) needs to
understand the flow. Neat, clean, updated documents (README,
architecture, design, everything), don't miss anything. Sequence:
clean branch docs → push `development-one` → end-to-end test.

## Entry point for the next agent

`AGENTS.md` (rewritten 2026-12-22) is the single entry point:
read order, current state, layout, working flow, standing rules.
`CURRENT_STATE.md` is the single source of truth for HEAD/counts/
owner order; other docs link there instead of copying batch chains.

## Clean-tree classification (historical, pre-clean tree)

Keep (develop / run / test / requirements):
- All root files (27), `mainfiles/` (1,180), `desktop/` + `.github/`
  (20), `scripts/` (41).
- Core docs: README, ARCHITECTURE, DESIGN, docs/README,
  HANDOVER, CURRENT_STATE, ALL_GIVEN_LINKS, EPICS,
  FEATURE_TRACEABILITY.json, requirements/ REQ-A…REQ-L (13),
  adapted-code register, desktop requirement, security/UI gates.
- Tests: 1,671 pytest-collected + fixtures + e2e specs/baselines.

Historical / unnecessary on a clean branch (archive preserves all):
- `docs/planning/{phaseNN,fixNN,phase51}/` batch records: 984 files.
- `tests/e2e/probe_*.py` manual batch probes: 406 files.
- `integration-program/` analysed-project notes: 18 files
  (master prompt extracted into HANDOVER/AGENTS first).
- Stale generated inventories/audits: ~21 files.
- `RESUME.md` / `CODEX_PROGRESS.md`: extract current state into
  CURRENT_STATE/HANDOVER, then archive the append-only logs.

Net clean tree: ~2,976 files, docs 1,044 → ~37. Nothing is lost:
`integration/full-program` remains the permanent historical record.
Removal is not a plain delete: 258 test files reference planning
docs (HANDOVER/ALL_GIVEN_LINKS/traceability must stay), 146 mention
batch dirs — doc-assertions must be stripped in the same change.

## Push route (expired)

The 2026-12-22 push-route analysis and decision request are
superseded by the freeze above. Standing rule only: no push
without a fresh explicit owner instruction each time.
