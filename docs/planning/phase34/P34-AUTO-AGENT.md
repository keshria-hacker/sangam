# P34-AUTO-AGENT — debate + council idempotency and budget gate (Phase 34)

Branch `p34-auto`, base `552c7cc7` (Phase 33 COMPLETE).
Counts unchanged: 729 / 4 / 0. Language held, flagged decisions
untouched, no push/packaging. Shape change for the coordinator:
**none** — no new table (reuses P32 `run_idempotency_claims`),
no new routes/tools/step types/settings, **no Alembic
migration**. 2 frontend files touched, modules 155/155 parse +
link, slop 0 FAIL / 1 deliberate WARN. Email still has NO agent
send tool (pinned in the new suite); AI-drafted automations
still never auto-activate (nothing here activates anything);
delete / publish / spend approval untouched. This closes the
P33 leftover: debate runs (`/teams/debate/run`) took no client
idempotency key and no budget reservation.

Failing-first: `tests/test_p34_auto_agent.py` (13 tests;
11 failed / 1 passed pre-fix — the email-guard pin already held;
one stored-after-eviction test added during the fix).

## Findings fixed

- **Debate exactly once + budget gate.** Debate spent up to 49
  model calls (8 personas × 6 rounds + synthesis) with no key
  and no budget gate — a double-click or lost 202 response ran
  and spent twice, and a hard-stopped account could still spend
  via a debate. It now reserves the worst case
  (personas × rounds + 1) against the global budget **before**
  claiming the intent (`team-debate`, naming the minted job id):
  reserving first means a budget refusal (429, pinned, incl. a
  hand-edited corrupt cap row) burns no intent and a concurrent
  same-key twin is never told a run started that then refuses;
  the twin that loses the claim settles its own reservation at
  zero and replays the winner (4-way concurrent pinned: one
  execution, one job id, three deduplicated). The run is
  recorded durably (`kind="team"`, run id = job id, result
  chunked into stored steps, scrubbed **before** chunking so a
  labelled secret split across a chunk boundary cannot
  reassemble on replay), so a replay returns the original job
  and stored result with `deduplicated: true` — and the poll /
  report endpoints answer from the durable record after the
  in-memory job is evicted or the process restarts (pinned),
  owner-scoped, `deb-` ids only. Reserved internal key prefixes
  are refused (422); an undecidable claim fails closed (503,
  nothing starts, pinned); a recorded failure replays as that
  failure instead of executing again, with the job error
  secret-scrubbed at record time (it was served raw on poll).
  Usage is not reported by the completer, so the reservation
  settles at zero (team precedent) — the gate bounds the start;
  no spend numbers are invented.
- **Council deliberation: the sibling in the same module.**
  `/teams/council/deliberate` spent up to 3× panel + 3 calls
  with no key and no budget gate, and appended an
  outcome-ledger entry per execution — a lost response or the
  chat's restored-draft resend deliberated, spent and
  ledger-appended again. It now validates pre-effect (empty
  question, repeated members — a repeated lens would vote and
  spend twice — unknown mode/panel, explicit `domain_seat` not
  on the panel, which previously weighted nobody silently),
  reserves the worst case, claims (`team-council`), records the
  deliberation durably, and appends the ledger entry exactly
  once under the claim (4-way concurrent pinned: one
  deliberation, one ledger entry; the other three get a plain
  409 deduplicated-running answer, never a fake empty verdict
  the chat would persist — the draft is restored and the same
  intent key replays the stored verdict once it lands). A
  completed replay returns the stored verdict/tally/ledger id,
  secret-scrubbed, with `deduplicated: true`; a recorded
  failure replays as a scrubbed 502 deduplicated answer. A
  budget refusal (429 pinned) burns no intent; fixing the
  budget and retrying the same key deliberates for real.
- **Corrupt caps fail closed.** `estimate_debate_cost` accepted
  bool/float/text counts and NaN/infinite/negative per-call
  costs — NaN compared false against every cap and priced the
  debate at NaN. It now refuses plainly (pinned directly and
  through the estimate/run routes, `allow_inf_nan=False` at the
  door). The corrupt stored budget cap case is pinned on the
  debate path (reserve inherits the P29 fail-closed rule).
- **Flood bounds at the door.** Debate topic (8,000), persona
  ids (≤8, each ≤100, no repeats), rounds (1–6), model (≤200);
  council question (20,000, re-sent to every lens every round),
  members (≤16, each ≤100, no repeats), profile/mode/seat
  lengths; dry-route and debate-scenario inputs bounded the
  same way (422 pinned).
- **Frontend intent keys + draft repair.** Teams debate form
  and chat council mode now send one key per user intent scoped
  to the exact form content (topic+personas+rounds /
  question+model), kept only while the outcome is unknown
  (network failure status 0; council also abort and the 409
  still-running answer) and rotated after a definitive answer —
  a deliberate re-run still runs, a lost response retried by
  hand re-shows the original, and the status line/toast says
  plainly it was not run twice. The debate topic draft is
  still cleared only on success; the council draft restore is
  unchanged and now replays instead of re-spending.

## Evidence

- New file: 13 passed. Pre-fix: 11 failed / 1 passed.
- Neighbours (isolated, `--scratch-dir /dev/shm/p34auto`):
  deep teams + SG-0139 recipients + STAB12 council modes +
  SG-0009/0010 + Batch-13 council graph 76 passed; P33 auto +
  teams + teams streaming + UI polish-2 33 passed / 1 failed
  (that test monkeypatches `_run_debate_job`'s signature — the
  claim/reservation now ride on the job dict so the runner
  signature is unchanged), then p34 + polish-2 17 passed;
  final p34 + STAB12 + SG-0139 39 passed.
- Ruff: no new error categories on touched backend files
  (import-sort fixed, validation extracted so TRY301/PLR0915
  clear; remaining delta vs base is +14 TID252 relative imports
  and +1 PLC0415 lazy import, both the file's existing style);
  frontend modules 155/155 parse + link; slop 0 FAIL / 1 WARN.

## Honest leftovers

- Stored results are chunked into the run record's step caps
  (2,000 chars/step, 50,000 chars/run): a very long debate or
  deliberation replays as the plain deduplicated marker with
  its status instead of a partial dict (team-run truncation
  precedent). The in-memory debate job still serves the full
  result while it lives; only the post-eviction/restart replay
  is bounded by the record.
- Debate/council usage is unreported, so reservations settle at
  zero: the budget gate bounds starts, but this spend does not
  accumulate into the ledger (same as team, P33).
- A claim whose holder dies after naming its resource stays
  "running" with that resource (P32 leftover): a council replay
  then answers 409 and a debate replay names the job; the
  durable run row is reconciled to `interrupted` on restart,
  so the debate poll answers failed, but the claim itself is
  not taken over.
- Sibling hunt scope: the other run-start families already
  carry keys/gates (agent/code-agent/team/crew/automation/
  workflow/compare-vote/gateway, P19–P33); compare/eval/learn
  single-call surfaces were not re-opened in this batch.
- A second tab deliberately starting the same debate/council
  is a new intent with its own key (P32 leftover stands);
  caps/budgets still bound those runs.
- Live legs unexercised (no keys/devices): a real provider
  debate/council replayed after a lost response, Windows
  laptop behaviour, real-phone/laptop retest still Abhishek's.
- Carried: event-trigger/scheduler cap refusals retry next
  poll/tick (P28); mutation-lock table growth (P20); a
  timed-out sync handler's thread may still apply its effect
  (P22); tool-result filters guard user-role content only
  (P25); lease-takeover schedule/check-state races (P29); a
  resumed sub-workflow child does not resume its parent
  (P28); account budget estimate-then-record by recorded
  decision (P31).
