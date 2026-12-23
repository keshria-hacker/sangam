# Sangam — current state (single source of truth)

Updated 2026-12-23 (canonical freeze). Update this file in the
same commit as any state change; every other document links here
instead of copying batch history.

## Canonical freeze

- **Canonical tree:** `development-one` at
  `c3ba7a53dcde631aac453247e83347a53b2d221f` (tree
  `212e5332e04e64a9ffc347275f37e0109163233f`, 3,016 files,
  11 commits: owner clean `f824e76c`, cleaning `858e0157`, then
  9 refinement commits), plus this freeze commit on top. All new
  work starts from `development-one` at/after the freeze commit.
- **Historical only:** local `integration/full-program` at
  `a8b734eb6` is the historical record — do not transplant its
  tree, do not re-add the 1,417 deleted docs/probes, and do not
  revert the 364 post-clean paths. The archive branch and `main`
  are likewise historical, not bases for new work.
- **No push and no ZIP** without a fresh explicit owner
  instruction. Earlier delivery/push orders dated 2026-12-22
  have expired and no longer apply.

## Owner order and programme order

Owner order 2026-12-23 14:46 IST: test the report, do the
feasibility study and requirement collection perfectly, test
the requirements, then do everything. Perfect is the target —
never claim perfect before full testing plus the owner's
Windows and phone retest.

Programme order (definitions in
[STEP0_TK1_DEFINITIONS.md](STEP0_TK1_DEFINITIONS.md)):
GOV-FREEZE → SAFE-0 (Step 0 safety, Batches 1+2) →
PRE-OWNER-GATE on the exact candidate → owner Windows proof →
TRUST-KERNEL-1 → beginner joins / Hindi floor → full backup →
automation trust. The registry recount runs in parallel and
blocks only number-quoting.

## Counts and measured values

- **Registry:** 729 Implemented / 4 Partially / 0 Not
  implemented of 733 (`FEATURE_TRACEABILITY.json`). Partials:
  SG-0095 (by re-decision), SG-0184 + SG-0189 (live-provider
  runs owed), SG-0676 (live real-time voice engine owed).
  Wake word not shipped.
- **Companion inventory:** 726 / 4 / 3 Not Verified
  (SG-0120, SG-0121, SG-0138). Both counts carry caveats and a
  same-rubric recount is pending — do not quote a
  percent-complete until it lands.
- **Given entries:** 122 numbered entries in
  `ALL_GIVEN_LINKS.md` — 116 URL rows, 115 unique URLs,
  6 name-only. Earlier coverage figures for these entries are
  retired until the recount; do not quote them.
- **Version:** 1.0.0.
- **First load (measured 2026-12-23 on this tree):**
  453,013 B gz against the 455,000 B gz budget, by the repo
  gzip-walk method (`_first_load()` in
  `tests/test_fix43_speed.py`: eager import graph from
  `js/app.js` plus index/CSS/font/vendor/manifest, each file
  gzip-9, mtime 0; 43 files).
- **Test files (measured 2026-12-23):** 1,608 tracked
  `tests/test_*.py` files (`git ls-files 'tests/test_*.py'`).

- **Owner-confirmed:** desktop app + chat working 2026-12-20;
  browser via `start.bat` runs perfectly 2026-12-21; Settings
  duplicates removed / self-organized (batch 84 onward, retest
  owed). Windows GUI/installer/Search/taskbar proof is the
  owner's laptop only — never claimed from Linux.
- **Cloud verification on development-one (history)** (base `858e015`). 14,247 tests collected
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
- **SB-01 slice landed (2026-12-23, local commit on
  `step0/sb01-kernel`, no push/ZIP).** Effect/approval kernel
  (`mainfiles/backend/effect_kernel.py`): never-Always floor for
  delete/publish/spend/send in `RiskPolicy.evaluate` and the chat
  gate (blanket `allow_always`/`automatic`/narrowed
  `require_approval` cannot cover them; floor tools cannot be
  stored `allow_always` via permissions PUT or approvals/always);
  server-computed redacted effect summary + binding hash, fail
  closed; claim-before-effect store. Anchors verified in this
  tree and fixed: workflow/automation create defaulted enabled
  (now born off); arming a workflow with send steps (email-send,
  external notify, mutating/secret HTTP, sub-workflow) needs
  `effect_ack_hash` bound to the exact effects, including
  definition edits while armed; version restore quarantines
  (enabled=False); disabled run-trigger public webhook fired
  (workflow webhook already refused — now both refuse; owner-
  authenticated fire stays an explicit owner action) with
  Idempotency-Key claim-before-effect; paired-device token held
  full-account scope and could mint a non-expiring PAT (now
  refused credential/security/device-admin/blanket-approval
  mutations, `request.state.auth_kind` recorded); scheduler-off
  shown as enabled (workflow/automation payloads now carry
  `scheduler_enabled` + `effectively_enabled`); settings PUT
  omission silently reset safety keys (now carried for every
  caller). Tests: `tests/test_sb01_effect_kernel.py` 13 passed;
  relevant suites 111 + 51 + 54 passed (permission matrix, agent
  approval laws, run guardrails, phase-3 workflows, programmable
  automations, account security, workflow agent, link device,
  ambient, settings API, crew). Two existing tests updated where
  they encoded the old bypass/default-on.
- **SAFE-0 remaining (not in SB-01 slice).** Batch 1: workflow
  send execution-time approval for already-armed workflows and
  frontend ack UX for the enable toggle; disabled-means-disabled
  for owner-authenticated run/test/playground/replay/bulk/run-now
  paths (currently owner action = approval, public paths refuse);
  paired-device full scope reduction beyond credential/security
  mutations; settings PUT explicit stale-value CAS (omission is
  fixed, explicit stale revert is not); dangerous-capability
  default audit across the settings schema; data-home split-brain
  and full restore quarantine (workflow version restore done;
  backup/token/approval restore not); concurrent same-chat
  double-spend; blind-approval surfaces (markdown phishing forms,
  hidden link destinations). Batch 2 untouched: memory scope,
  MCP/OpenAPI/skill untrusted definitions, egress inventory,
  share widening, sandbox honesty.
- **Next step.** SAFE-0 Batch 1 remainder (above), then Batch 2,
  PRE-OWNER-GATE, and owner Windows proof. No delivery or
  perfect claim before full testing plus owner Windows/phone
  retest.
- **Read next:** `AGENTS.md` (flow/rules), `HANDOVER.md`,
  `NEXT_AGENT.md`, `STEP0_TK1_DEFINITIONS.md`,
  `ARCHITECTURE.md`, `DESIGN.md`, `requirements/README.md`,
  `EPICS.md`.
