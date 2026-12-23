# Sangam — next agent handover (development-one)

Canonical freeze 2026-12-23: `development-one` at `c3ba7a53`
plus the freeze commit is the only base for new work. Local
`integration/full-program` at `a8b734eb6`, the archive branch
and `main` are historical records only — do not transplant
their trees or re-add deleted docs/probes. Start with
[CURRENT_STATE.md](CURRENT_STATE.md). Do not reinitialize Git,
push, or make a ZIP without a fresh explicit owner instruction;
2026-12-22 delivery/push orders have expired.

Owner order 2026-12-23 14:46 IST: test the report, do the
feasibility study and requirement collection perfectly, test
the requirements, then do everything. Perfect is the target —
never claim perfect before full testing plus owner Windows
and phone retest.

## Read in this order
1. `AGENTS.md` — working flow and standing rules (read first).
2. `docs/planning/CURRENT_STATE.md` — single source of truth.
3. `docs/planning/HANDOVER.md` — full handover, gates, defects.
   `docs/planning/STEP0_TK1_DEFINITIONS.md` — GOV-FREEZE,
   SAFE-0, PRE-OWNER-GATE, TRUST-KERNEL-1 definitions.
4. `README.md`, `ARCHITECTURE.md`, `DESIGN.md`, `docs/DESIGN.md`.
5. `docs/planning/requirements/` REQ-A to REQ-L + README.
6. `docs/planning/EPICS.md`, `FEATURE_TRACEABILITY.json`,
   `REQUIREMENT_REGISTRY.md` + `.json` (Packet0 registry, generated
   by `scripts/build_requirement_registry.py`; regenerate, never
   hand-edit or hand-count).
7. `docs/planning/ALL_GIVEN_LINKS.md` — all 122 numbered
   given entries (116 URL rows, 115 unique URLs, 6 name-only),
   numbered #1-#122, duplicates counted once,
   credits in `THIRD_PARTY_NOTICES.md` /
   `ADAPTED_CODE_REGISTER.md`. Never forget a given link: verify
   live first, adapt what genuinely improves Sangam, credit it,
   keep other projects' names/branding out of Sangam. New links
   from the owner append as the next number.

## State
729 Implemented / 4 Partially / 0 Not implemented of 733;
companion inventory 726 / 4 / 3 Not Verified. Same-rubric
recount of the 122 given entries landed 2026-12-23 at freeze
HEAD `84258f4a9` (`docs/planning/packet0/GIVEN_122_RECOUNT.md`;
independently verified by Lane K at `678308502`):
122 entries = have 15, partial 84, missing 5, flagged 7,
not-required 5, unverified 6; 117 unique projects; nested
#97/#98 separate. Earlier 93/18 figures stay retired; do not
quote them or a percent-complete. Feasibility matrix:
`docs/planning/packet0/FEASIBILITY.md` (30 clusters:
3 feasible-now, 20 with-work, 3 blocked-flagged,
4 not-feasible; counter `scripts/count_feasibility.py`).
Owner-confirmed:
desktop app + chat working 2026-12-20, browser via `start.bat`
runs perfectly 2026-12-21. Windows GUI/installer/Search/taskbar
proof is the owner's laptop only. Never claim perfect/zero
defects; owner retest is the real proof.

## Future work (in order)
0. Packet0 first-open verification is recorded in
   [packet0/FIRSTOPEN_VERIFICATION.md](packet0/FIRSTOPEN_VERIFICATION.md)
   (Lane L, 2026-12-23): FO-1/FO-2/FO-3 fixed; FO-4 (instant
   exchanges not persisted) fixed in SB-05 (below).
1. SAFE-0 Batch 1 remainder, then Batch 2 (registry rows
   PROG-SAFE0-B1-01…09, B2-01…05 in REQUIREMENT_REGISTRY.json;
   effect-based safety kill list in STEP0_TK1_DEFINITIONS.md),
   PRE-OWNER-GATE on the exact candidate, then owner Windows
   proof. SB-01 slice landed 2026-12-23 (merged from
   `step0/sb01-kernel`: effect kernel, never-Always floor,
   default-off, send-effect ack, restore quarantine, disabled
   run-trigger webhook, paired-device credential scope, scheduler
   truth, settings-PUT omission) — remaining Batch 1/2 items are
   listed in CURRENT_STATE.md; do not re-fix SB-01. SB-02 slice
   (branch `step0/sb02-workflow-exec`): persisted arming ack
   re-verified at execution time, disabled-means-disabled on
   owner/agent run paths, frontend enable-toggle ack UX — see
   CURRENT_STATE.md; do not re-fix SB-02 either. SB-04 slice
   (`step0/sb04-datahome-restore`): data-home reconcile, restore
   quarantine, same-chat turn claim. SB-05 slice
   (`step0/sb05-blind-approval`): markdown phishing/hidden-link
   surfaces, FO-4 persistence, doc pins. All three merged
   serially 2026-12-23 (merge lane 2). SB-03 slice
   (`step0/sb03-device-settings`, owner-approved): paired-device
   full scope reduction, settings-PUT stale-value CAS,
   dangerous-default audit with `mcp_write` approval default —
   merged 2026-12-23 (merge lane 6); Batch 1 complete; do not
   re-fix SB-03. SB-06 slice (`step0/sb06-memory-scope`, from
   `bd7a10ca5`): Batch 2 memory scope — recall as taint-labelled
   data (never system), review-by-default, imported system/
   project-instruction demotion, memory delete/edit undo with
   provenance, PAT bulk-export closed. SB-08 slice
   (`step0/sb08-egress-share`): egress inventory/truth + share
   widening. SB-09 slice (`step0/sb09-sandbox`): sandbox
   honesty, env scrub, group kill, git/LSP containment. All
   three merged serially 2026-12-23 (merge lane 3); see
   CURRENT_STATE.md for evidence and per-slice residuals.
   SB-07 slice (`step0/sb07-untrusted-defs`, owner-approved
   2026-12-23 20:38 IST): MCP/OpenAPI/skill untrusted
   definitions — per-agent MCP policy gate, consent-KV
   self-binding kill, MCP enable approval covering code/env/
   download pinning + subprocess env scrub, OpenAPI
   default-off/preview/effect-tier/chat gate/host
   confirmation, skill import/install session-only/signed
   preview/exact-set/id-dest/no-traversal — merged 2026-12-23
   (merge lane 6); SAFE-0 Batches 1+2 complete; do not re-fix
   SB-07.
   PRE-OWNER-GATE preparation is done and landed (Lane U,
   `packet0/preowner-prep`, merged 2026-12-23 in merge lane 4):
   checklist
   [packet0/PREOWNER_GATE.md](packet0/PREOWNER_GATE.md) +
   `scripts/preowner_gate_check.py` (numbers only, no verdict).
   SB-03/SB-07 yes + merges are done (merge lane 6). The gate
   ran on candidate `b9dbb7bba` and did **not** pass (record
   `aaf36972f` on `packet0/preowner-gate`: §2 secret fixtures,
   §8 full suite, §4 frozen/Windows owed). Lane W2 secret
   scrub (`packet0/secret-scrub2` `c95e1cc51` from
   `b9dbb7bba`, no push/ZIP) rebuilt all 52 fake literals in
   19 files dynamically (same shape/length, obvious
   repeated-character bodies) and is merged `--no-ff` into
   development-one (merge lane 7, merge commit `d6e940673`);
   post-merge rescan `scripts/preowner_gate_check.py` = 0
   matches in 2,860 scanned files. Do not re-scrub or re-merge.
   Lane Z (merge lane 8, below) and Lane Z2 (merge
   lane 9, below) are also merged. PRE-OWNER-GATE R2
   ran on the merge-lane-9 HEAD `8315e7d83` (record
   `51854b23f` on `packet0/preowner-gate2`) and did
   **not** pass: §8 full suite sections X/Y owed and
   §4 frozen proof owed at that time (§2 secret scan 0,
   5+2 known failures fixed+re-verified, 175 targeted
   tests passed; §11 owner Windows proof not run).
   The frozen-proof lane is merged (merge lane 10,
   below) and the frozen-exact lane is merged (merge
   lane 11, below), so the merge-lane-11 HEAD is the
   new candidate: restart the gate at §1 on that exact
   HEAD — §8 full suite owed, §4 frozen/Windows on the
   exact new candidate and owner proof still owed, no
   gate-pass claim yet. See CURRENT_STATE.md.
   Lane V honest-riders (`packet0/honest-riders` from
   `b9f070a2d`, merged 2026-12-23 in merge lane 5): council is one model, three lenses
   everywhere (dry-route distribution hypothetical preview
   only); all clipboard copy via the LAN-safe helper incl.
   shown-once PAT/TOTP/recovery; SW shell-version handshake +
   versioned cache + reload banner on mismatch; inline boot
   watchdog (plain error + Reload, never white hang). First
   load on the merge-lane-6 tree 454,969 B gz (31 B headroom).
   Do not re-fix; owner phone
   copy proof + real update-cycle handshake check remain.
   Lane Z (`packet0/known-failures` `fcf969c99` from
   `b9dbb7bba`, merged `--no-ff` into development-one at
   `085ad2cf5` in merge lane 8, merge commit `38d2582c8`;
   no push/ZIP): the 5 known pre-existing failures (batch4
   notebook context-mode, fix5 http-error redaction, p1
   no-email/payment marker, batch5 tool-budget, skills
   workflow-node message) are fixed truthfully — stale
   tests updated to the intentional plain-word/plain-
   message/defensive-marker behaviour, p1 strengthened
   with an AST integration gate; no production code
   changed. Do not re-fix or re-merge. Post-merge seam:
   5 fixed passed, doc pins 23 passed, secret rescan 0 in
   2,860 files.
   Lane Z2 (`packet0/known-failures2` `2f25fbddd` from
   `085ad2cf5`, merged `--no-ff` into development-one at
   `f13636ab7` in merge lane 9, merge commit `d34860363`;
   no push/ZIP): the 2 `test_p51b114_f` failures outside
   Lane Z's five (shared-link plain message, batch-113
   docs hash pin) are fixed truthfully — shared-link check
   pins the SB-08 fragment+POST contract, docs check pins
   seam history in HANDOVER + ALL_GIVEN_LINKS and front
   doors to current truth; no production code changed.
   Do not re-fix or re-merge. Post-merge seam:
   `test_p51b114_f` 3 passed, doc pins 23 passed, secret
   rescan 0 in 2,860 files, first load 454,969 B gz.
   Frozen-proof lane (`packet0/frozen-proof`
   `067daae93` from `b9dbb7bba`, merged `--no-ff` into
   development-one at `8315e7d83` in merge lane 10,
   merge commit `ae6d000a4`; no conflicts, no
   push/ZIP): frozen Linux first-open with no GTK/Qt
   reproduced — `webview.start` `WebViewException` was
   treated as a corrupt profile, permanently marking
   profile recovery and relaunching (second backend
   spawn); now a plain actionable message, rc=1, no
   recovery mark and no relaunch, verified in the
   rebuilt frozen artifact, with backend
   cold/warm/old-data and second-launch attach proved
   from the extracted archive. Do not re-fix or
   re-merge. That proof was built from the lane base,
   not the merged HEAD, so §4 on the exact candidate
   is still owed at re-gate. Post-merge seam: 77
   passed (frozen-proof 4, desktop shell/hang 50, doc
   pins 23), secret rescan 0 in 2,861 files, first
   load 454,969 B gz, 3,053 tracked / 1,624 test files.
   Gate R2 on `8315e7d83` did **not** pass (§8 full
   suite X/Y owed, §4 frozen proof owed then).
   Frozen-exact lane (`packet0/frozen-exact`
   `1c9d98683` from `d63fa024f`, merged `--no-ff` into
   development-one at `d63fa024f` in merge lane 11,
   merge commit `bf05c3b73`; no conflicts, no
   push/ZIP): exact candidate `d63fa024f` frozen Linux
   proof via the user route `desktop/build-desktop.sh`,
   extracted archive, clean env, source off path —
   backend cold/warm/old-data and second-launch attach
   proved, browser never invoked. Two packaging
   defects fixed: (1) `webview.start` printed two
   pywebview tracebacks before the plain no-GUI message
   and spawned the backend first — now a Linux no-GUI
   preflight says it plainly before log/lock/spawn;
   (2) a frozen backend re-invoke without shell env
   wrote its DB into the bundle (`_internal/history`) —
   now `run_backend_mode` applies the SangamData
   `backend_env` itself when frozen. Rebuilt artifact
   re-proved: plain single line, rc=1, no data touched;
   direct backend cold/warm DB in SangamData. Windows
   legs untested. Do not re-fix or re-merge.
   Post-merge seam: 80 passed (frozen-proof 7, desktop
   shell/hang 50, doc pins 23), before and after the
   docs edit; secret rescan 0 in 2,861 files, first
   load 454,969 B gz, 3,053 tracked / 1,624 test files.
   The merge-lane-11 HEAD is the new candidate: restart
   the PRE-OWNER-GATE at §1 on that exact HEAD — §8
   full suite owed; no gate-pass claim. See
   CURRENT_STATE.md.
2. TRUST-KERNEL-1, beginner joins / Hindi floor, full backup,
   automation trust. (Registry recount done 2026-12-23, see
   State; it blocked only number-quoting.) Requirements first, then reproduce,
   implement, unit + white-box + black-box + usability +
   cosmetic + end-to-end testing; frozen first-open before
   any ZIP claim.
3. Settings stay self-organized: one clear place per thing,
   no duplicates, perfect order (owner retest owed).
4. Chat premium like Claude/ChatGPT/Muse + Open WebUI ideas:
   Thinking shows every real step (local + online, never fake
   reasoning), transparent output (no white/black box), visible
   mic/Speak button, voice dictation to English text, draft
   never lost, snake/code complete, Continue works.
5. Desktop: own window, browser must not open, Chrome-style
   merged tab + minimize/maximize/close row, no written
   "Sangam" in top row, current logo enlarged/sharp in taskbar,
   Windows install so Search finds Sangam like Claude/Muse.
6. Polish existing customization controls within the current identity.
7. Close the 4 Partials honestly only with live proof:
   SG-0095 (by re-decision), SG-0184/SG-0189 (live providers),
   SG-0676 (live real-time voice). Wake word not shipped.
8. Future-only / owner-decision: live conference (skip for
   now), voice cloning, FaceSwap, own-app analytics, OS
   tweaking, all-Indian-languages expansion (held).
9. Jarvis vision: tell Sangam anything, it does it anywhere
   inside Sangam visibly with undo; Sangam also tells the user
   back (reports, reminders, warnings). Install only Sangam,
   use everything; single person alone; mobile by QR pairing.

## Standing rules
Plain simple English to the owner. Push only on his fresh
explicit word. No fake .exe. Email never auto-sends; AI
automations never auto-activate; delete/publish/spend/send need
approval (never-Always floor). API keys never in chat; owner pastes into Settings.
If a part is blocked needing his approval, tell him at once in
plain words and keep unblocked work running.
