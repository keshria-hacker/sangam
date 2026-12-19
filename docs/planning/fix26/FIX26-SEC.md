# FIX26-SEC — fix-and-perfect round 26, worker D (security / Jarvis)

Base `de57532c`, branch `fix26-d`, worktree
`~/workspace/sangam-fix26-d`. Phases stopped, no new features, no
push/ZIP, flagged decisions untouched. Synthetic secrets only.

## Method

- PAT door audit: eager registration (`SANGAM_LAZY_ROUTES=0`),
  live route table walked (2,734 route-methods, 1,233 admin-lite
  mutations), allowed mutations traced for
  execution/send/publish/credential/confirm/verdict/sync shapes.
- Read-through: chat approval wait vs the code-agent gate,
  hook-queue + phone-token stores, durable-task claim lifecycle,
  telling ack/escalate, both secret-scrub lists plus the PII list
  against synthetic shapes, undo/night claim paths.

## Defect groups fixed (7)

1. **Chat approval timeout/cancel race.** An Allow landing after
   the last poll but before the timeout claim was reported as a
   denial (the code-agent gate learned this in P22; the chat tray
   had not). A cancelled turn left its approval pending in the
   tray/telling, decidable later for work nobody waited for.
   Timeout now honours the recorded decision; cancel closes the
   item as denied and propagates.
2. **Hook approval queue never expired.** Pending requests older
   than the 110 s decision budget stayed decidable forever (the
   agent had already fallen back to its terminal) and five stale
   heads blocked every new request into fallback. Stale pending
   rows expire on read and on mutation (persisted).
3. **Phone-approval store corrupt rows.** `expires_at: "soon"`
   crashed every issue/consume (ValueError past the guards);
   NaN/inf expiry never expired; a missing expiry was re-minted
   as now+TTL on every load; one bad row emptied the store; spent
   tokens appended forever. Entries must match the shape `issue`
   wrote or drop alone (fail closed), and issue prunes
   expired/history past 1,000.
4. **Durable-task claim ownership.** `complete_task`/`fail_task`
   were conditional on status only — a stale worker whose claim
   was reconciled and re-claimed could complete/fail the new
   worker's run. Both accept `worker_id` (the worker passes it)
   and require the claim to still be that worker's. A claimed row
   with NULL `claimed_at` was never reconciled; it now re-queues
   (night/undo NULL-stamp precedent).
5. **Telling ack/escalate races.** Ack/ack-all were
   check-then-write: a telling upgraded to urgent since the read
   was acknowledged unseen at its new level. Both are conditional
   on the importance read. Escalation was check-then-write: two
   racing polls both re-told, breaking re-told-once. Each
   escalation is now claimed conditionally; only the winner
   returns it.
6. **PAT doors.** An admin-lite PAT could rewrite telling
   settings (silence Jarvis — the night-settings precedent),
   acknowledge tellings unseen (single/bulk/mark-spoken),
   approve a quarantined memory into recall, reject/roll back a
   proposal the owner approved, trigger calendar/watched-folder
   sync (server fetch / local ingest + stale-mirror deletion),
   and mint the browser form-review id a consequential submit
   needs. All session-only now; reads, telling collect, and
   ordinary admin-lite writes unchanged.
7. **Secret-scrub + PII shapes.** Reversed OTP forms
   ("483920 is your OTP"), "your code is N", "use code N to sign
   in", confirmation-code and otp-for-login forms, seed/recovery
   words phrases, and device PIN labels (mpin, screen-lock /
   unlock / Windows Hello pin) rode through both scrub lists;
   GSTIN rode through the PII list (the PAN pattern needs a word
   boundary GSTIN denies it). Ordinary sentences survive.

## Verified clean (no change)

- Undo journal: exactly-once claim, owner scope on restorers,
  recreated workflow/automation/agent come back off/private/
  MCP-off, secret-bearing snapshots refused or merged.
- Night: claim token, cap lock + write reserve, stale recovery
  excludes active runs, terminal write claim-scoped.
- Research plan decide, approval decide/always/answer, voice
  approval decision: already PAT-blocked by the generic
  approve/decide pattern and explicit patterns.
- Agent/workflow version restore: route-level PAT guards already
  refuse dangerous shapes.

## Tests

- New `tests/test_fix26_security.py`: 9 tests.
- Isolated (scratch `/dev/shm/s26d`, main `.venv-linux`):
  new suite 9 passed; neighbours (fix25/fix24/fix23 security,
  stab14 phone roundtrip, opt5, opt9 race, p3-59 durable,
  p9 agent-live, fix4 telling subset) 93 passed, 0 failed.
- No frontend change, so first-load is unchanged.

## Honest remaining

- A PAT with chat/admin-lite scope can still use tools inside a
  foreground chat turn (approval-gated for sensitive tools) and
  run ordinary model-spend surfaces within budget caps — the
  scope's documented shape, unchanged.
- Owner laptop/phone retest pending a push he instructs;
  rounds 9+ local only. No zero-defect claim.
