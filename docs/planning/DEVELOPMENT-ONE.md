# development-one — clean branch plan (2026-12-22)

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

## Clean-tree classification (HEAD `8ad1cb6d`, 4,408 files)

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

## Push route — honest constraint (recounted 2026-12-22)

Snapshot push cannot carry binaries or batch deletions (one
approval card per deleted file):
- From `integration/full-program-2026-12-14` base: complete assets,
  2,012 text files, 15 chunks, **16 cards** (33 with 17 deletions),
  7 binaries + 4 secret-shaped tests excluded — but branch keeps
  ~984 historical docs; truly cleaning it needs 501+ delete cards.
- From `main` base: clean in ~50–78 cards, but 157–176 binary
  assets (fonts, artwork, logo/icons) cannot travel.
- Owner-side normal git push of a locally cleaned commit: one push,
  carries binaries + deletions. Best route for a truly clean,
  working branch; needs the owner's PC/credentials.

Decision needed from owner before first write; announce exact card
count upfront, branch is mixed until verified, do not pull early.
After push: end-to-end test the app (owner sequence).
