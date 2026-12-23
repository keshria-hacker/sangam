# Programme definitions — GOV-FREEZE, SAFE-0, TRUST-KERNEL-1

Transcribed into the repo at the canonical freeze
(2026-12-23) so the converged programme no longer lives only
in research handoffs. These names are unambiguous; older
shorthand appears only in the glossary at the end.

Owner order 2026-12-23 14:46 IST: test the report, do the
feasibility study and requirement collection perfectly, test
the requirements, then do everything. Perfect is the target.
Never claim perfect before full testing plus the owner's
Windows and phone retest.

## Order

1. **GOV-FREEZE** (this commit)
2. **SAFE-0** — Step 0 safety, Batch 1 then Batch 2
3. **PRE-OWNER-GATE** on the exact candidate
4. **Owner Windows proof**
5. **TRUST-KERNEL-1**
6. **Beginner joins / Hindi floor**
7. **Full backup**
8. **Automation trust**

The registry recount runs in parallel throughout; it blocks
only number-quoting, never the safety work.

## GOV-FREEZE

- **0a — branch truth.** Canonical tree is `development-one`
  at `c3ba7a53dcde631aac453247e83347a53b2d221f` (tree
  `212e5332e04e64a9ffc347275f37e0109163233f`, 3,016 files,
  11 commits) plus the freeze commit. Local
  `integration/full-program` at `a8b734eb6`, the archive
  branch and `main` are historical records only. Do not
  transplant the local tree, re-add the 1,417 deleted
  docs/probes, or revert the 364 post-clean paths.
- **0b — definitions in the repo.** This file, plus corrected
  entry docs (CURRENT_STATE, NEXT_AGENT, AGENTS, HANDOVER
  header, ARCHITECTURE header, DEVELOPMENT-ONE), CI on
  `development-one`, and restored executable bits. No code
  changes in the freeze commit.
- No push and no ZIP without a fresh explicit owner
  instruction. Preserve existing work; scoped commits after
  verification.

## SAFE-0 (Step 0 safety)

Effect-based, on **every** path — including restore, undo,
resume, replay, version-restore, import and bulk actions.
A kill is done only when the effect cannot happen through
any path, not when one button is hidden.

### Batch 1

- **Workflow send kill.** No workflow/automation path may
  send email, notify, or make an outbound HTTP call without
  explicit approval — including AI-planted steps,
  enable-arming a workflow, and restoring an old version.
  Email never auto-sends; AI-drafted automations never
  auto-activate.
- **Never-Always floor.** Delete, publish, spend and send
  always need approval. Blanket `allow_always` / `automatic`
  policies must never cover them, on any surface.
- **Disabled means disabled.** A disabled workflow,
  automation or integration cannot run via run, test,
  playground, replay, bulk, run-now, or a public webhook
  trigger.
- **Paired-device / PAT scope.** A paired device must not
  hold full-account scope and must not mint credentials
  (a paired token minting a non-expiring PAT that survives
  revocation is a Batch 1 kill).
- **Default-off / PUT.** Dangerous capabilities default off,
  and a settings PUT (including from a stale window) must
  not silently reactivate them or revert safety settings.
- **Scheduler truth.** If the scheduler is off, the UI must
  not show automations as enabled; shown state = real state.
- **Data-home / restore quarantine.** One data home (no
  split-brain). Restore must not revive authority: restored
  workflows, tokens and approvals come back quarantined /
  disabled until re-approved.
- **Spend.** Concurrent same-chat sends must not double-spend
  or double-run tools; spend caps hold under concurrency.
- **Blind approval.** Approvals must show the real effect
  (recipient, destination, amount, diff) — no approving a
  label while the payload hides. Markdown phishing forms and
  hidden link destinations are in scope here.

### Batch 2

- **Memory.** Memory writes/reads respect owner scope;
  poisoned or imported memory cannot grant authority or
  silently steer actions.
- **MCP / OpenAPI / skill.** External tool definitions,
  imported skills and API descriptions are untrusted input:
  they cannot widen permissions, auto-activate, or smuggle
  sends/spend past the floor.
- **Egress.** Outbound network effects are inventoried and
  gated by the same approval floor; no silent exfiltration
  path via tools, previews or link unfurling.
- **Share.** Sharing/export cannot widen access beyond what
  the owner approved, and shared content cannot carry live
  authority (tokens, armed workflows) with it.
- **Sandbox honesty.** Anything labelled sandboxed/isolated
  must actually be; where isolation is partial, the UI and
  docs say so plainly instead of implying safety.

## PRE-OWNER-GATE

Before the owner is asked to test, the exact candidate build
passes, with evidence recorded:

- full unit + white-box + black-box + end-to-end testing
  (not targeted probes alone), frozen first-open and main
  journeys;
- honest labels: e.g. council is one model with three
  lenses unless real multi-model runs prove otherwise;
- shown-once secrets actually copyable on a paired phone
  (no raw-clipboard bypass);
- no stale service-worker old/new frontend mix, and a
  frontend boot watchdog so a hang is visible, not a white
  screen;
- first-load within budget, measured by the repo gzip-walk.

## Owner Windows proof

The owner's laptop/phone retest of the exact candidate:
desktop opens in its own window (no browser), install is
searchable like Claude/Muse (Start Menu / Desktop shortcut,
uninstall entry), Settings clear, chat/research/mic work.
This earns only a dated, build-specific claim — never
"perfect", "bug-free", or all-entries-inside.

## TRUST-KERNEL-1

The narrow trust core after SAFE-0: one approval/effect
kernel every consequential action passes through —
identity and scope (owner, paired device, PAT, agent),
the never-Always floor, audit of what was approved and what
ran, undo where the effect allows it, and revocation that
actually revokes (including anything minted under it).

## Beginner joins / Hindi floor

Beginner-first joins between features (plain language first,
developer depth one click deeper) and a Hindi/Hinglish floor
in the shell — floor only. All-Indian-languages expansion
stays held until the owner reopens it.

## Full backup

Backup **with** restore: complete, verifiable, restorable
onto a clean install, with authority quarantined on restore
(see SAFE-0). A backup that has never been restored is not
done.

## Automation trust

n8n-class automation the owner can trust: AI drafts never
auto-activate, every send/spend/delete step shows its real
effect before approval, disabled means disabled, scheduler
state is truthful, runs are auditable and undoable where
possible.

## Registry recount (parallel)

Same-rubric recount of the registry (currently quoted as
729 / 4 / 0 of 733) and companion inventory (726 / 4 / 3
Not Verified), and of given-entry coverage (122 numbered
entries: 116 URL rows, 115 unique URLs, 6 name-only).
Until it lands: no percent-complete, no retired coverage
figures, caveats stated with every count.

## Standing gates

- Email never auto-sends.
- AI-drafted automations never auto-activate.
- Delete / publish / spend / send always need approval
  (never-Always floor).
- The typed prompt is never lost (draft preserved on
  failure/reload, cleared on success).
- Flagged decisions stay parked until the owner decides:
  voice cloning, FaceSwap, own-app analytics, OS tweaking.
  Live conference is future-only.
- Licences: verify first, adapt what genuinely improves
  Sangam, credit in the register/notices, keep other
  projects' names/branding out of Sangam; understand code
  before copying any of it. Defensive security and
  red-teaming Sangam's own guardrails are in scope; tools
  for harming others are not.
- Hindi floor only (above); language expansion held.

## Glossary (aliases only)

- **Packet 0** = GOV-FREEZE.
- **Step 0** = SAFE-0.
- **TK-1** = TRUST-KERNEL-1.

Use the full names in commits, docs and reports; the aliases
exist only so older handoffs remain readable. (R0/R1 are not
used: they collide with existing meanings in this repo.)
