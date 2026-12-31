# Sangam — agent entry point (read this first)

Check desktop chat and artifact panels with tests/test_desktop_sidebar.py.
Keep hover transient and the tab strip stationary. Regenerate settings_core.js
with node scripts/generate_settings_core.mjs after changing settings_schema.js.

Prioritize the PC web app. For guide saves run tests/test_guide_goals.py
and tests/test_task_guides.py. Keep tool links restricted to registered IDs.
Use the existing goal and task APIs and preserve retry keys on connection loss.

Edit the two typed browser modules under scripts/frontend and commit the
generated JS with them. Run tests/test_task_guides.py and the independent
tool tab tests when editing directory navigation or model search.

For Models, run verify_model_catalog_fit in tests/e2e/verify_workspace_tabs.py.
Keep the open row and keyboard focus when the advisor responds. The 125 numbered
given entries have three additional references in ALL_GIVEN_LINKS.md.

Keep desktop notifications clear of the docked inspector. Run
verify_app_smoke.py --hosted-media-only with the notification still
visible when clicking Close inspector.

For replay tests, retain the exact code used at enrollment. A fresh
clock read can fall into a different 30-second interval.

Keep the agent list and delegation menu on one response. Check a save
during the initial load with tests/test_independent_tool_tabs.py.

Keep chat stream measurement opt-in. The lazy analytics module registers
a factory in core/state.js. Start a sample synchronously on send and
verify both immediate replies and withdrawn consent.

Mono is the default web theme. Keep the first paint in index.html,
the manifest and appearance.js in sync. Run tests/test_mono_theme.py
for fresh and cached colours, preset switching and contrast.

Model advisor API tests should supply a known GPU inventory. Hosted
runners may list a display adapter without reporting any video memory.

Work and Create are search directories. Register each tool in
tabs/features.js and list it in tabs/directory.js. Use its feature ID
for shortcuts, saved tabs and tests. Check deferred loading, switching,
independent drafts and close confirmation in verify_workspace_tabs.py
and tests/test_independent_tool_tabs.py. In restart tests, target the
saved document by its tab ID. Opening a saved output leaves the initial
blank Documents tab in place.

When testing rejection of changed input, assert the fixture really changed.
A constant replacement can match the original.

For delivery assertions, configure quiet hours on the test account. SQLite fixtures
that span independent asyncio loops can use SANGAM_DB_POOL=0 to avoid sharing
connections across loops.

For web interface work see [the refinement prompt](docs/SANGAM_UI_BRIEF.md).
Check tool ranking and focus with verify_centered_chat. Use a short scratch
path for Linux browser tests so Chromium can create its profile socket.

Synchronize pause and cancel tests with the workflow node's get_capped call.
A global HTTP client mock also intercepts unrelated background work.
Check lexical and embedding ranking together when changing tool selection.

Confirm discarding unsaved route edits before activating the next control.
The native dialog close event is queued. Preserve a newer keyboard focus
target in the sidebar. See verify_sidebar_archive_menu.

Browser CI runs Python 3.11. Compile the backend with that interpreter
when editing modules used by lazy routes. The Python test jobs use 3.13.

Graph nodes and connections share the detail panel. Check delayed responses
with verify_knowledge_graph_keyboard when editing that panel.

Pushes to development run both CI and the security gate even without an open PR.

Use the HTTP request fixture in tests/route_request.py for direct calls to
routes that validate query parameters or JSON bodies.

Workspace tab mounts are asynchronous. Wait for the renderer before checking its calls.
Use tests.ui_styles for deferred CSS checks and tests.route_request
for direct route tests that need an empty HTTP body.

CI runs the tests directory in eight file-based slices via scripts/ci_pytest.py.
The verify job combines all eight coverage files before applying the 66% gate.

Workspace search loads after sign-in. Keep keyboard selection independent
of list rendering. Verify with verify_web_search_palette in
tests/e2e/verify_workspace_tabs.py.

For standalone chat, keep the composer and conversation centered when
toggling the sidebar. Below 1380px use a temporary drawer. The browser
regression check is verify_centered_chat in tests/e2e/verify_workspace_tabs.py.

Sangam is a local-first, single-person, all-in-one AI
workspace: chat, agents, code, research, documents, design,
voice, images, diagrams and automations in one calm
interface. Python/FastAPI backend + vanilla HTML/CSS/JS
frontend + pywebview desktop shell. Goal: install only
Sangam, use everything; a no-money user runs a local model,
and non-AI features stay useful with no model at all.

Owner order 2026-12-24 00:35 IST: maintain every document
perfectly so another model can understand and continue; no
unnecessary things. Update the handover docs in the same
commit as any state change, and keep them short and true.

Standing mode (owner order 2026-12-24 14:22 IST): Abhishek is
the customer; we are the entire software company. He gives
the requirement; we decide the engineering ourselves and
build and test everything to customer quality. Report in
simple plain words; ask him only true customer
decisions/approvals (plain, one-tap), never technical choices.

## Branches

- **`development` — the owner-facing branch** (only branch
  name in owner docs). Owner pushed it himself 2026-12-26
  (`769446cbb`, 4,277 commits); Copilot `1c8d91587` (PR #25)
  reconciled locally best-of-both; local `development`
  synced tree-equal to the Round Y merge seam
  (previous tip `0edf34458`). Owner order
  2026-12-26 night: no file/push/merge, just fix. He is not
  merging PR #25; no push/merge without his fresh word.
- **`development-one` — the internal working branch.** All
  new work starts and lands here (lane branches merged
  `--no-ff`); 4,572 commits at the Round Y merge seam,
  incl. 2026-12-26 defect lanes A/B/C (14
  owner defects), refine lanes A–H, splash startup, PPT
  re-verification A/B/C, fix-everything lanes A–F,
  G/H/I/J rounds and Round K lanes A–E (residuals,
  beginner/provider, voice/research/documents,
  design/automation/notifications, phone/a11y/speed). Gate R6
  closed NOT PASSED — local sections pass, Windows legs
  owed (`docs/planning/packet0/PREOWNER_GATE_R6_CLOSEOUT.md`).
  No identical local gate loop; next gate movement is
  Windows proof when the owner says proceed.
- **`development` sync:** after every `development-one` merge,
  append one commit:
  `git commit-tree <new development-one tree> -p <previous development> -p <new development-one>`,
  verify the tree equals the new `development-one` tree,
  fast-forward the ref. Never rewrite, delete, or push it.
- **`integration/full-program`** — history parent only.
  **`main` and the archive branch** — historical only; never
  transplant their trees or re-add deleted docs/probes.

No push and no ZIP without a fresh explicit owner
instruction; earlier push/delivery orders have expired.

## Read in this order

1. This file — flow, rules, gates.
2. [docs/planning/CURRENT_STATE.md](docs/planning/CURRENT_STATE.md)
   — single source of truth (branches, state, exact next
   step, counts, gates, residuals). If anything disagrees,
   it wins.
3. [docs/planning/NEXT_AGENT.md](docs/planning/NEXT_AGENT.md)
   — handover for the next model.
4. [README.md](README.md) — what Sangam is, how to run it.
5. [ARCHITECTURE.md](ARCHITECTURE.md), [DESIGN.md](DESIGN.md)
   (read before any UI change; `docs/DESIGN.md` is an older
   token record).
6. Definitions and gate:
   [STEP0_TK1_DEFINITIONS.md](docs/planning/STEP0_TK1_DEFINITIONS.md),
   [packet0/PREOWNER_GATE.md](docs/planning/packet0/PREOWNER_GATE.md).
7. Requirements: [docs/planning/requirements/](docs/planning/requirements/README.md)
   (REQ-A…REQ-L), [EPICS.md](docs/planning/EPICS.md),
   [ALL_GIVEN_LINKS.md](docs/planning/ALL_GIVEN_LINKS.md)
   (125 numbered given entries), 733-row truth in
   [FEATURE_TRACEABILITY.json](docs/planning/FEATURE_TRACEABILITY.json).
8. [docs/README.md](docs/README.md) — map of every document.
   `HANDOVER.md` / `CHANGELOG.md` are dated history.

## Current state (verify, do not trust blindly)

- Version 1.0.0; **729 Implemented / 4 Partially / 0 Not
  implemented of 733**. Partials stay Partial honestly:
  SG-0095 (by re-decision), SG-0184 + SG-0189 (live-provider
  runs owed), SG-0676 (live real-time voice owed). Wake word
  not shipped. Never claim perfect or zero defects.
- SAFE-0 Batches 1+2 merged; honest riders merged (council =
  one model, three lenses); secret scrub rescan 0; 5+2 known
  failures fixed; frozen Linux proof on `d63fa024f` done,
  Windows legs untested.
- PRE-OWNER-GATE R6 (`d25def2c1`, 2026-12-25) closed
  **NOT PASSED** as a full gate: local sections pass
  (§8 reconciled shards 14,383/14,270/0/113, never one
  green run; §4–§6 frozen + §10 PASS on Linux), Windows
  proof / real provider/model/phone owed. No identical
  local gate loop; defect + refine merges since restart
  local evidence for touched sections. See CURRENT_STATE
  Exact next step.
- Programme order: GOV-FREEZE → SAFE-0 → PRE-OWNER-GATE →
  owner Windows proof → TRUST-KERNEL-1 → beginner joins /
  Hindi floor → full backup → automation trust.
- Owner-confirmed: desktop app + chat working 2026-12-20;
  browser via `start.bat` runs perfectly 2026-12-21. Windows
  GUI/installer/taskbar and live mic/provider proof is the
  owner's laptop/phone only.

## Layout

- `mainfiles/backend/` — FastAPI app (`backend.*` imports);
  `mainfiles/frontend/` — HTML/CSS/JS, assets, service worker.
- `desktop/` — PyInstaller + pywebview shell, Windows
  build/install scripts. The browser must not open for the
  desktop app.
- `tests/` — unit/integration/E2E; `scripts/` — test runner
  and verification tools; `start.bat` / `start.sh` /
  `start.py` — run from source. User data in `SangamData/`
  (never commit).

## Working flow

1. Confirm the requirement first (REQ docs + traceability).
2. Reproduce the defect before fixing; never fix on assumption.
3. Follow the programme order. Preserve Sangam's identity;
   measure performance before and after optimizations.
4. Test: unit tests alongside the program, plus white-box,
   black-box, usability, cosmetic and customer end-to-end
   journeys. Backend tests via the isolated runner with a
   **unique workspace scratch** per run, and **stage new
   files first** (the runner copies tracked files only):

   ```bash
   .venv-linux/bin/python scripts/run_isolated_tests.py \
     --cached-embeddings --scratch-dir <unique-workspace-scratch> \
     -- <pytest args>
   ```

   Test the built/frozen app first-open and main journeys
   before any ZIP or ready claim. First-load budget
   455,000 B gz (420,938 B gz with Mono,
   34,062 B headroom). Tests also enforce a tighter 421,262 B
   regression ceiling. Run test_ras_f.py, test_rat_f.py and
   test_rat_judge.py before changing boot assets. Keep both limits.
5. Update CURRENT_STATE / NEXT_AGENT / this file / CHANGELOG
   when behaviour or evidence changes; scoped commit after
   verification.
6. Report honest numbers first, in simple plain English.

## Standing rules

- Preserve existing work: no destructive resets, force
  pushes, rebases, or overwriting unrelated changes. Never
  stage `.venv-linux/`, `.env`, databases or `SangamData/`.
  API keys never in chat or files; the owner pastes them into
  Sangam Settings himself.
- Push only on the owner's fresh explicit instruction each
  time. ZIP only after proper end-to-end testing. Never fake
  a ready Windows `.exe`.
- Design: minimal, clean, premium, no AI slop; plain
  language first, developer depth one click deeper;
  transparent assistant output (no white/black box); minimal
  sidebar (New chat + Search + profile); Thinking shows real
  steps only, never fake reasoning; mic/Speak visible beside
  Send.
- Safety: typed prompt never lost; email never auto-sends;
  AI-drafted automations never auto-activate;
  delete/publish/spend/send need approval (never-Always
  floor); visible activity with undo.
- Reference projects are a builder toolkit: verify first,
  adapt what genuinely improves Sangam, credit in
  `THIRD_PARTY_NOTICES.md`, respect licences, keep other
  names/branding out of the UI. Compare same-feature
  variants and pick/combine the best.
- Flagged decisions stay the owner's: voice cloning,
  FaceSwap, own-app analytics, OS tweaking. Live conference
  future-only. All-Indian-languages expansion held; Hindi
  floor still built.
- If a part is blocked needing the owner's approval, tell
  him immediately in plain words (what is blocked, why his
  yes is needed, what will happen) and keep unblocked work
  running.
