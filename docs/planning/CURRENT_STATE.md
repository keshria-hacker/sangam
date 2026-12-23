# Sangam — current state (single source of truth)

Updated 2026-12-23. Update this file in the same commit as any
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
- **Version:** 1.0.0. First-load pin 453,013 / 455,000 B gz.
- **Shape:** 1,354 `/api` routes, 111 route modules, 199 frontend
  JS, 1,608 tracked `tests/test_*.py` files, 122 given projects/links recorded
  in `ALL_GIVEN_LINKS.md` (93/122 partially or fully inside Sangam,
  18 fully have; heavy professional tools still separate).
- **Current owner order:** refine existing Sangam only, no new features; proper engineering (requirements first, fixing +
  research/ideas in parallel); usability + cosmetic testing
  included; delivery after 21:00 IST 2026-12-22, ZIP only after
  proper white-box/black-box/unit/end-to-end testing.
- **Owner-confirmed:** desktop app + chat working 2026-12-20;
  browser via `start.bat` runs perfectly 2026-12-21; Settings
  duplicates removed / self-organized (batch 84 onward, retest
  owed). Windows GUI/installer/Search/taskbar proof is the
  owner's laptop only — never claimed from Linux.
- **Cloud verification on development-one** (base `858e015`). 14,247 tests collected
  after moving five historical probe reads to the tests that use them and
  replacing two missing probe checks with Chromium journeys. The five files
  are still absent and those checks remain unresolved. A section covering
  batches 120–127, desktop and selected chat checks had 755 passes, 13 failures
  (7 absent records or probes, 6 obsolete doc assertions), 1 skip before the
  final focus fix. The final focused run passed 69 checks including touch
  sizing, keyboard, draft recovery, Thinking and simulated microphone failure.
  Counts overlap. Full execution remains open.
- **Local chat proof.** Chromium signed in, reloaded a draft and showed a reply
  from SmolLM2-135M-Instruct via a temporary local Ollama-compatible adapter.
  The 64-token test truncated. At 192 tokens the 390 × 844 touch run finished
  with a scientifically inaccurate answer. The adapter used only the last
  message. No multi-turn, tool or stock Ollama proof. A separate mock chat
  API walkthrough passed 31 checks with isolated storage. Refresh returned
  HTTP 200 with success false, so live providers remain unverified.
- **Refinement pass.** Settings search compiled 4 patterns for “dark mode”
  instead of 893. The same 691 queries returned identical ordered keys.
  Median time for 420 schema searches fell from 112 to 41 ms in Node 24
  (seven measured rounds after warm-up, excluding rendering). The prior
  13 archive-based failures were replaced with current behavior and docs
  checks. Historical browser journeys remain outside those checks. A new
  isolated section passed 168 checks and exposed 3 Windows QA failures.
  Default test logs now have separate suffixes for parallel runs.
- **Compatibility retest.** Added explicit UTF-8 to 649 test operations,
  normalized relative path comparisons and supplied the missing lazy
  stylesheet in the CRLF fixture. The expanded Linux run passed 186 checks
  with four warnings. Nine additional path and backend checks passed.
  Fixed a Python escape warning without changing the embedded JS. A final
  subset passed 13 checks, overlapping the 186. Collection reached 14,267
  tests. Full execution and real Windows proof remain outstanding.
  Chromium measured 154.5 ms before and 48.9 ms after for the same
  420 schema searches, excluding page rendering.
- **Customer retest.** Chromium at 1366 × 860, real isolated backend,
  fresh account, no model and cached MiniLM. The combined journey passed
  welcome and password correction (E1/E2), instant calculation and Calendar
  (E6-S1), failed-send draft recovery and Settings search (SG-0035),
  document history, Word export and reopening (E8-S1), and the manual
  workflow template (E12-S1). Two steps completed. Save advanced the
  version immediately. A rejected cycle left version 2 intact. No page
  errors or horizontal overflow at the tested checkpoints. Cold startup
  included a MiniLM download and a template test timeout. The cached
  retest does not settle cold-start speed.
  Separately, at 390 × 844 with touch emulation, an instant sum credited
  Sangam while a real SmolLM2 reply showed model activity (same temporary
  adapter as above). 76 focused tests passed including MiniLM retrieval.
  These are selected criteria, not complete story or release sign-off.
- **Next step.** Reconcile archive-dependent tests against live behavior. Run
  remaining sections and verify the frozen Windows build, installer, real
  microphone and phone pairing on hardware before any delivery claim.
- **Read next:** `AGENTS.md` (flow/rules), `HANDOVER.md`,
  `NEXT_AGENT.md`, `ARCHITECTURE.md`, `DESIGN.md`,
  `requirements/README.md`, `EPICS.md`.
