# Sangam — agent entry point (read this first)

Sangam is a local-first, single-person, all-in-one AI workspace:
chat, agents, code, research, documents, design, voice, images,
diagrams and automations in one calm interface. Python/FastAPI
backend + vanilla HTML/CSS/JS frontend + pywebview desktop shell.
Goal: install only Sangam, use everything; a no-money user runs a
local model, and non-AI features stay useful with no model at all.

## Branch purpose

`development-one` is the canonical branch (freeze 2026-12-23:
base `c3ba7a53` plus the freeze commit). Only what is needed to
develop, run, test and understand Sangam, plus the requirements
another AI agent needs to continue the flow. Local
`integration/full-program` at `a8b734eb6`, the archive branch
and `main` are historical records only — never transplant
their trees or re-add deleted docs/probes. No push and no ZIP
without a fresh explicit owner instruction; 2026-12-22
delivery/push orders have expired.

## Read in this order

1. This file — flow, rules, gates.
2. [docs/planning/CURRENT_STATE.md](docs/planning/CURRENT_STATE.md)
   — single source of truth for HEAD, counts, current owner order.
3. [README.md](README.md) — what Sangam is and how to run it.
4. [docs/planning/HANDOVER.md](docs/planning/HANDOVER.md) — complete
   handover: vision, requirements, status, honest remaining.
5. [docs/planning/NEXT_AGENT.md](docs/planning/NEXT_AGENT.md) — links, future work, git flow
   only (latest verified state); the rest is dated history.
6. [ARCHITECTURE.md](ARCHITECTURE.md) — system design and layout.
7. [DESIGN.md](DESIGN.md) — visual language; read before any UI
   change. (`docs/DESIGN.md` is an older token record.)
8. Requirements: [docs/planning/requirements/](docs/planning/requirements/README.md)
   (REQ-A…REQ-L), [EPICS.md](docs/planning/EPICS.md),
   [ALL_GIVEN_LINKS.md](docs/planning/ALL_GIVEN_LINKS.md) (122
   numbered given entries: 116 URL rows, 115 unique URLs,
   6 name-only), definitions in
   [STEP0_TK1_DEFINITIONS.md](docs/planning/STEP0_TK1_DEFINITIONS.md),
   733-row truth in
   [FEATURE_TRACEABILITY.json](docs/planning/FEATURE_TRACEABILITY.json).
9. [docs/README.md](docs/README.md) — map of every document.

## Current state (verify, do not trust blindly)

- Version 1.0.0; **729 Implemented / 4 Partially / 0 Not implemented
  of 733**. The 4 Partials stay Partial honestly: SG-0095 (by
  re-decision), SG-0184 + SG-0189 (need live-provider runs),
  SG-0676 (needs a live real-time voice engine). Wake word is not
  shipped. Never claim perfect or zero defects.
- Companion inventory 726 / 4 / 3 Not Verified; same-rubric
  recount pending (earlier given-entry coverage figures are
  retired — do not quote them or a percent-complete).
- Owner order 2026-12-23 14:46 IST: test the report,
  feasibility study and requirement collection perfectly,
  test the requirements, then do everything. Order: GOV-FREEZE
  → SAFE-0 → PRE-OWNER-GATE → owner Windows proof →
  TRUST-KERNEL-1 → beginner/Hindi floor → full backup →
  automation trust; recount in parallel. Perfect is the
  target, never claimed before full testing + owner
  Windows/phone retest.
- Owner's laptop/phone retest is the real proof for Windows
  GUI/installer/taskbar and live mic/providers. Browser via
  `start.bat` confirmed working by the owner (2026-12-21).

## Layout

- `mainfiles/backend/` — FastAPI app (`backend.*` imports),
  `mainfiles/frontend/` — HTML/CSS/JS, assets, service worker.
- `desktop/` — PyInstaller + pywebview shell, Windows build/install
  scripts. Browser must not open for the desktop app.
- `tests/` — unit/integration/E2E probes; `scripts/` — test runner
  and verification tools; `start.bat` / `start.sh` / `start.py` —
  run from source. User data lives in `SangamData/` (never commit).
- `docs/` — documentation map in `docs/README.md`.

## Working flow

1. Extract/confirm the requirement first (REQ docs + traceability).
2. Reproduce the defect before fixing; never fix on assumption.
3. Follow the programme order above. Preserve Sangam's
   identity and measure performance before and after optimizations.
4. Test: unit tests written alongside the program, plus white-box,
   black-box, usability, cosmetic and customer end-to-end journeys.
   Backend tests via
   `.venv-linux/bin/python scripts/run_isolated_tests.py
   --cached-embeddings --scratch-dir /dev/shm/sangam-suite -- <pytest args>`.
   Test the built/frozen app first-open and main journeys before
   any ZIP or ready claim. First-load budget 455,000 B gz
   (measured 454,681 B gz on 2026-12-23 merged merge-lane-5
   tree, repo gzip-walk, 319 B headroom; 1,621 tracked
   `tests/test_*.py` files).
5. Update CURRENT_STATE / README / ARCHITECTURE / DESIGN /
   HANDOVER / CURRENT_STATE / CHANGELOG when behaviour or evidence
   changes; scoped commit after verification.
6. Report honest numbers first, in simple plain English.

## Standing rules

- Preserve existing work: no destructive resets, force pushes,
  rebases, or overwriting unrelated changes. Never stage
  `.venv-linux/`, `.env`, databases or `SangamData/`. API keys are
  never sent in chat or recorded; the owner pastes them into
  Sangam Settings himself.
- Push only on the owner's fresh explicit instruction each time.
  ZIP only after proper end-to-end testing, never just a build.
  Never fake a ready Windows `.exe` (it builds on his Windows).
- Design: minimalistic, clean, premium, user-friendly, no AI slop;
  plain language first, developer depth one click deeper;
  transparent assistant output (no white/black box); minimal
  sidebar (New chat + Search + profile); Thinking shows real steps
  only, never fake reasoning; mic/Speak button visible beside Send.
- Safety behaviour: typed prompt never lost; email never
  auto-sends; AI-drafted automations never auto-activate; agent
  delete/publish/spend/send actions need approval; visible
  activity with undo.
- Reference projects are a builder toolkit: verify first, adapt
  what genuinely improves Sangam, credit in
  `THIRD_PARTY_NOTICES.md`, keep other names/branding out of the UI.
  Same-feature variants: compare and pick/combine the best.
- Flagged decisions stay the owner's: voice cloning, FaceSwap,
  own-app analytics, OS tweaking. Live conference is future-only.
  All-Indian-languages expansion is held until reopened.
- If a part is blocked needing the owner's approval, tell him
  immediately in plain words (what is blocked, why his yes is
  needed, what will happen) and keep unblocked work running.
