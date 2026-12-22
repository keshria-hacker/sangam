# Sangam — current state (single source of truth)

Updated 2026-12-22. Update this file in the same commit as any
state change; every other document links here instead of copying
batch history.

- **Branch flow:** `development-one` is the clean main development
  branch (owner order 2026-12-22): only what is needed to develop,
  run, test and understand Sangam, plus requirements for the next
  AI agent (owner switching to Codex). Sequence: clean branch docs
  → push `development-one` → end-to-end test the app.
- **Base state pushed from:** `integration/full-program` HEAD
  `8ad1cb6d`, 4,094 commits, Phase 51 batches 1–127 merged.
- **Counts:** 729 Implemented / 4 Partially / 0 Not implemented of
  733 (`FEATURE_TRACEABILITY.json`). Partials: SG-0095 (by
  re-decision), SG-0184 + SG-0189 (live-provider runs owed),
  SG-0676 (live real-time voice engine owed). Wake word not shipped.
- **Version:** 1.0.0. First-load pin 452,667 / 455,000 B gz.
- **Shape:** 1,354 `/api` routes, 111 route modules, 199 frontend
  JS, 1,609 `test_*.py` files, 122 given projects/links recorded
  in `ALL_GIVEN_LINKS.md` (93/122 partially or fully inside Sangam,
  18 fully have; heavy professional tools still separate).
- **Current owner order:** perfect existing Sangam, no hardcore
  new features; proper engineering (requirements first, fixing +
  research/ideas in parallel); usability + cosmetic testing
  included; delivery after 21:00 IST 2026-12-22, ZIP only after
  proper white-box/black-box/unit/end-to-end testing.
- **Owner-confirmed:** desktop app + chat working 2026-12-20;
  browser via `start.bat` runs perfectly 2026-12-21; Settings
  duplicates removed / self-organized (batch 84 onward, retest
  owed). Windows GUI/installer/Search/taskbar proof is the
  owner's laptop only — never claimed from Linux.
- **Next step:** owner initializes new git from clean ZIP, pushes `development-one`, then end-to-end test;
  owner retest decides what is fixed. Never claim perfect.
- **Read next:** `AGENTS.md` (flow/rules), `HANDOVER.md`,
  `NEXT_AGENT.md`, `ARCHITECTURE.md`, `DESIGN.md`,
  `requirements/README.md`, `EPICS.md`.
