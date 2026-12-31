# Sangam — next agent handover

Test the desktop edge panels in both directions with hover and Button only.
Check the sidebar settings schema and its generated core together. Keep
sandboxed previews separate from the editable document. Use the desktop
sidebar tests for the chat-to-HTML save, draft preview and keyboard paths.

Follow scripts/frontend/README.md to build the typed search and guide
modules. Prioritize the desktop web workflow. Test guide saves with a lost
response, a change of guide and an existing Tasks tab. Keep unsaved checks
local. Test goal follow-ups with no project, and tool links with an open draft.

Check Models with verify_model_catalog_fit, verify_model_fit_recovery and
verify_model_picker_recovery. Test a delayed estimate, a failed refresh and
an older response arriving last. Keep the original 125 reference entries
and the three additional sources together in ALL_GIVEN_LINKS.md.

The hosted media smoke test opens a notification before closing the
inspector with the pointer. Keep both close buttons usable independently.
Run tests/e2e/verify_app_smoke.py --hosted-media-only to check this.

The two-factor login fixture returns the enrollment response, verification
response and code it submitted. Use that code for the replay assertion.

When testing Agents, delay the initial list, create an agent and check
both the list and delegation menu before and after the old read returns.
The regression test deliberately simulates a late reply after cancellation.

After changing Chat streaming, run verify_stream_frame_measurements and
the interrupted reply in verify_app_smoke.py. A fast response can finish
before an import inside the send handler resolves.

For the boot size check, run tests/test_ras_f.py, tests/test_rat_f.py
and tests/test_rat_judge.py alongside the exact measurements.
The Teams loader and Prompt studio label live in tabs/features.js.

In verify_browser_restart, keep the blank Documents tab, saved editor
and duplicate distinct. The dedicated --zoom-only run seeds a saved file.
Check both panes after restart before testing the zoom extension.

For a quick phone check, open Create, type an Image prompt, then search
Create for Design and enter a brief. Switch between tabs and check both
drafts. Search for Data and Video to check the first keyboard result.
Run tests/test_independent_tool_tabs.py and tests/test_mono_theme.py.
The full memory tests need the cached MiniLM archive.

For the web interface, start with [the refinement prompt](../SANGAM_UI_BRIEF.md).
Run verify_centered_chat, verify_web_search_palette and
verify_composer_menu_ownership after changing tool navigation. Wait for
the destination tab to become active before checking its selected section.
Hidden tabs retain their selections.

Hosted checks passed for 05f744419. The local network cannot download the Chroma archive.

The graph keyboard fixture now resolves node metadata after opening a
connection. Preserve this order to catch stale responses.

The managed local Chromium blocks unpacked extensions. Check hosted zoom results.
The Python jobs annotate failed test names in batches. Browser failures
include the last matching verifier frame. Check both on the latest run.

For the history and resize
tests use a 1440px desktop. Below 1380px open the sidebar first.
Keep the combined Python coverage gate at 66%.

For button changes, run verify_centered_chat with mouse and touch.
It checks Prompts paint and geometry on mouse press. Check native touch
feedback and high contrast on real devices when available.

Web chat follow-up. Run the centered chat, sidebar layout and web search
checks in tests/e2e/verify_workspace_tabs.py. Check long translated labels
and real model names in an authenticated session, especially at 320px.

Web search follow-up. Run verify_web_search_palette alongside the
existing search ownership, retry and ranking fixtures. Test with a
signed-in account and real search data before release. The search
button is installed by initPalette beside the new-tab button.

Centered chat follow-up. Run verify_centered_chat and verify_sidebar_layout
in tests/e2e/verify_workspace_tabs.py for drawer focus, centered geometry
and draft preservation. Check authenticated tool rendering, translated
launcher labels and packaged desktop separately. The earlier onboarding
services used historical code and should not be used as evidence here.

You are continuing Sangam, a local-first, single-person,
all-in-one AI workspace (chat, agents, code, research,
documents, design, voice, images, automations). Goal: install
only Sangam, use everything; a no-money user runs a local
model, and non-AI features stay useful with no model at all.
Vision: like Jarvis — tell Sangam anything and it does it
anywhere inside Sangam, visibly, with undo; Sangam also tells
the user back (reports, reminders, warnings).

Owner order 2026-12-24 00:35 IST: maintain every document
perfectly so another model can understand and continue; no
unnecessary things. Keep these handover docs short and true.

Standing mode (owner order 2026-12-24 14:22 IST): Abhishek is
the customer; we are the entire software company. He gives
the requirement; we decide the engineering ourselves and
build and test everything to customer quality. Report in
simple plain words; ask him only true customer
decisions/approvals (plain, one-tap), never technical choices.

## Read in this order

1. `AGENTS.md` — flow, rules, gates (read first).
2. [CURRENT_STATE.md](CURRENT_STATE.md) — single source of
   truth: branches, programme state, exact next step, counts,
   gates, residuals. If anything disagrees, it wins.
3. [STEP0_TK1_DEFINITIONS.md](STEP0_TK1_DEFINITIONS.md) —
   GOV-FREEZE, SAFE-0, PRE-OWNER-GATE, TRUST-KERNEL-1.
4. [packet0/PREOWNER_GATE.md](packet0/PREOWNER_GATE.md) — the
   gate checklist (§1 stamp … §11 owner Windows proof).
5. `README.md`, `ARCHITECTURE.md`, `DESIGN.md`.
6. `docs/planning/requirements/` (REQ-A…REQ-L),
   [EPICS.md](EPICS.md),
   [FEATURE_TRACEABILITY.json](FEATURE_TRACEABILITY.json)
   (733-row truth), `REQUIREMENT_REGISTRY.md` (generated by
   `scripts/build_requirement_registry.py`; regenerate, never
   hand-edit).
7. [ALL_GIVEN_LINKS.md](ALL_GIVEN_LINKS.md) — all 125 numbered
   given entries (117 URL rows, 116 unique URLs, 6 name-only;
   #123 post-recount).
   Never forget a given link: verify live first, adapt what
   genuinely improves Sangam, credit it, keep other projects'
   names/branding out. New owner links append as next number.
8. [HANDOVER.md](HANDOVER.md) and `CHANGELOG.md` — dated
   history only; do not treat old numbers there as current.

## Branches

- `development` — **owner-facing branch** (only name in
  owner docs). Owner pushed it himself 2026-12-26
  (`769446cbb`, 4,277 commits); Copilot `1c8d91587` (PR #25)
  reconciled locally; local `development` synced tree-equal to the
  Round Z merge seam (previous tip `ce12a81d0`). He is not merging PR #25.
  Owner order 2026-12-26 night: no file, no push, no
  merge — just fix everything, until he changes it.
- `development-one` — **internal working branch**; all new
  work starts and lands here. 4,589 commits at the
  Round Z merge seam, incl. Round Z lanes A-G (chosen-folder grants + judge fixes), Round Y lanes A-E, Round X lanes A-E, Round W lanes A-E, Round V lanes A-E, Round U lanes A-E, Round T lanes A-E, Round S lanes A-E, Round R lanes A-E, Round Q lanes A-E, Round P lanes A-E, Round O lanes A-E, Round N lanes A-E and 2026-12-26 defect
  lanes A/B/C, refine lanes A–H, splash startup, PPT
  lanes A/B/C, fix-everything lanes A–F and G lanes
  G1–G6 (chat/voice, search/library, life/email,
  auto/create, settings/phone, speed/splash; detail in
  CURRENT_STATE Branches). After
  every `development-one` merge, append one commit via
  `git commit-tree <new development-one tree> -p <previous development> -p <new development-one>`,
  verify tree equality, fast-forward the ref. Never rewrite,
  delete, or push it.
- `integration/full-program` — history parent only.
  `main` / archive branch — historical only.

No push and no ZIP without a fresh explicit owner instruction.

- Owner approved a fresh full-history ZIP 2026-12-26;
  rebuilt from `development` including `.git` (4,324
  commits), fresh-unzip verified, sent by link for him to
  push himself. No further ZIP/push without his fresh word.

## State in one paragraph

729 Implemented / 4 Partially / 0 Not implemented of 733
(Partials: SG-0095 by re-decision, SG-0184/SG-0189 live
providers owed, SG-0676 live voice owed; wake word not
shipped). SAFE-0 Batches 1+2 are merged (effect-based safety,
never-Always approval floor, no auto-send/auto-activate on
any path). The `honest-riders` lane is merged: council is one model,
three lenses, labelled so; LAN-safe clipboard;
service-worker handshake; boot watchdog. Secret scrub rescan
= 0. The 5+2 known failures are fixed and re-verified. Frozen
Linux proof on exact candidate `d63fa024f` is done (Windows
legs untested). PRE-OWNER-GATE R2/R3/R4 did not pass, and R5 on
`2302fc8a8` did **not** pass as a full gate either (§3
partial, §7 PowerShell execution owed,
usability/cosmetic/e2e gaps open, §11 not run; §4–§6/§10
PASS on Linux, §8 reconciled 14,383/14,269/1 named TTFT
flake/113, never a single green run). R6 then closed NOT
PASSED (local pass, Windows owed; Exact next step 1).
Never claim
perfect/zero defects; the owner's Windows and phone
retest is the real proof.

## Exact next step

- Round AA lane F `raa/f-computer-control` (2026-12-27,
  unmerged): safe computer controller as in CURRENT_STATE /
  CHANGELOG top entry. Next proof is the owner's Windows
  laptop (harmless window first, hand near mouse); do not
  claim Windows control works before that. Merge only on the
  owner's word, like every lane.

0a. Fix-everything lanes A–F merged 2026-12-26 (local only,
   from `development` `6e058b833`); lane E
   `lane/desktop-splash`: second click
   focuses a running Sangam before any second splash, focus ack
   only on proven foreground, watchdog judges Try again,
   bootstrap exceptions and show failures stay on the splash
   with Try again/Close, honest page-ack words. Detail in
   CURRENT_STATE Exact next step 0a. Windows GUI/foreground
   still owner-laptop proof only.
0. Desktop splash startup lane `splash-startup` (2026-12-26,
   local only): small splash first, main window hidden until
   backend + frontend + page ack prove ready, Try again/Close on
   failure/timeout, second click focuses the existing window.
   Detail in CURRENT_STATE Exact next step 0. Windows splash
   paint still owner-laptop proof only.
1. Defect/refine/splash/PPT/fix-everything A–F/G/H lanes
   merged 2026-12-26/27 (4,361 working-branch commits;
   detail in CURRENT_STATE Branches). Local only, not
   pushed; `development` synced tree-equal (4,364 at the seam).
   Owner order stands: no file/push/merge, just fix.
   H proof: lane tests isolated 47 passed, browser
   release EXIT 0, 561 PASS, PoC whole-tree PASS 2,668
   files no new HIGH (224 known baseline), secret grep
   0 outside tests/docs, first-load 453,357/455,000
   (1,643 B headroom, budget unchanged).
   Windows + owner retest still owed.
2. Gate R6 on `d25def2c1` closed **NOT PASSED**
   (2026-12-25, `packet0/PREOWNER_GATE_R6_CLOSEOUT.md`):
   LOCAL PASS §1/§2 (secret 0/2,877), §4–§6 frozen PASS
   Linux, §7 static, §8 reconciled 14,383/14,270/0/113,
   §10 sets 20+14; WINDOWS-OWED §3 archive, §7 execution,
   §11 owner proof, real provider/model/phone. Merge
   lanes 39–46 landed records, `development` tree-equal.
3. **Exact next step: no identical local gate loop.**
   Windows-proof leg when owner/main chat says proceed;
   ready sequence `packet0/OWNER_WINDOWS_PROOF_READY.md`
   (do not send yet). Code fix = new candidate, local
   evidence restarts for touched sections.
4. Owner not testing yet. Local commits only, no push/ZIP.

Then: TRUST-KERNEL-1 → beginner joins / Hindi floor → full
backup → automation trust. After that, polish in this spirit:
Settings one clear place per thing, no duplicates; chat
premium like Claude/ChatGPT/Muse (Thinking shows real steps
only, transparent output, visible mic, dictation to English,
draft never lost); desktop in its own window (browser must
not open), Chrome-style merged tab row, current logo, Windows
install findable in Search; customization within the current
identity, no redesign, no AI slop.

## How to work

- Requirement first, reproduce before fixing, scoped commits
  after verification. Update CURRENT_STATE / NEXT_AGENT /
  AGENTS / CHANGELOG in the same commit as any state change.
- Tests: unit alongside the program + white-box, black-box,
  usability, cosmetic, end-to-end. Backend via the isolated
  runner with a unique workspace scratch per run; **stage new
  files first** (the runner copies tracked files only):

  ```bash
  .venv-linux/bin/python scripts/run_isolated_tests.py \
    --cached-embeddings --scratch-dir <unique-workspace-scratch> \
    -- <pytest args>
  ```

- Frozen first-open + main journeys before any ZIP/ready
  claim. First-load budget 455,000 B gz (453,357 after
  the H-lane seam, 1,643 B headroom).
- Preserve existing work: no destructive resets, force
  pushes, or rebases. Never stage `.venv-linux/`, `.env`,
  databases, or `SangamData/`.

## Standing rules

Plain simple English to the owner; honest numbers first.
Email never auto-sends; AI automations never auto-activate;
delete/publish/spend/send need approval (never-Always floor);
typed prompt never lost. Flagged items stay parked (voice
cloning, FaceSwap, analytics, OS tweaking); live conference
future-only; all-Indian-languages expansion held, Hindi floor
still built. Adapt reference projects with credit, no foreign
branding, respect licences. API keys never in chat — owner
pastes into Settings. If a part is blocked needing his
approval, tell him at once in plain words (what, why, what
happens) and keep unblocked work running.
