# P35-AUTO-AGENT — compare exactly-once + budget gate, approval exactly-once (Phase 35)

Branch `p35-auto`, base `9b7756df` (Phase 34 COMPLETE).
Counts unchanged: 729 / 4 / 0. Language held, flagged decisions
untouched, no push/packaging. Shape change for the coordinator:
**none** — no new table (reuses P32 `run_idempotency_claims`),
no new routes/tools/step types/settings, **no Alembic
migration**. 1 frontend file touched, modules 155/155 parse +
link, slop 0 FAIL / 1 deliberate WARN. Email still has NO agent
send tool (pinned in the new suite); AI-drafted automations
still never auto-activate (nothing here activates anything);
delete / publish / spend approval untouched — the approval
fixes make an existing human decision apply exactly once.
This closes the P34 leftover compare surface (compare/eval/
learn were not re-opened; compare is the multi-call one) and
the approval check-then-act siblings found beside it.
Foreground streaming / crew rerun were already closed in P33
and debate/council in P34 — verified, not repeated.

Failing-first: `tests/test_p35_auto_agent.py` (13 tests;
12 failed / 1 passed pre-fix — the email-guard pin already held).

## Findings fixed

- **Compare family exactly once + budget gate.** `/compare`,
  `/compare/stream`, `/compare/synthesize` and
  `/compare/review` spent up to 4 legs + synthesis + review
  with no client idempotency key and no global budget
  reservation — a double-click, a lost response, or a restored
  draft spent every leg again, and a hard-stopped account
  could still spend via compare. All four now reserve the
  worst case per leg (prompt + `max_tokens` output, priced per
  model) against the global budget **before** claiming the
  intent (`compare` / `compare-stream` /
  `compare-synthesize` / `compare-review`): reserving first
  means a budget refusal (429, pinned, incl. a hand-edited
  corrupt cap row) burns no intent and a concurrent same-key
  twin is never told a run started that then refuses; the twin
  that loses the claim settles its own reservation at zero and
  replays the winner (4-way concurrent pinned on `/compare`:
  one execution, one run id). Results are recorded durably
  (`kind="compare"`, chunked into stored steps, scrubbed
  **before** chunking so a labelled secret split across a
  chunk boundary cannot reassemble on replay), so a replay
  returns the original result with `deduplicated: true` and
  plain words; a still-running twin answers 409 (JSON) / a
  deduplicated stream marker, never a fake empty result; a
  recorded synthesis/review failure replays as that scrubbed
  502 instead of executing again. Reserved internal key
  prefixes are refused (422); an undecidable claim fails
  closed (503, nothing starts, pinned). Usage is not reported
  by the completer, so reservations settle at zero (team/
  debate precedent) — the gate bounds the start; no spend
  numbers are invented. A compare stream that is never
  iterated settles the hold and releases the still-running
  claim in the response background (P33 pattern); a cancelled
  stream records the cancellation and stores no partial as
  the original.
- **Blind compare replay never re-rolls or un-blinds.** The
  blind run is registered only for the claim winner; a replay
  returns the same blind run id and letters (pinned: no model
  identity anywhere, vote still works with the replayed id).
  The mapping itself is never stored — the durable record
  carries letters + blind run id only, so Runs cannot
  un-blind a comparison. Blind synthesis after the in-memory
  blind run expired still answers a replay from the stored
  record instead of a bare 404 (a fresh intent releases its
  claim and 404s plainly, burning nothing).
- **Approval exactly once: security run.** Approve was
  check-then-act (read `pending`, execute, write `executed`):
  two concurrent approvals both executed the tool and
  duplicated findings/audit. Pre-effect refusals (scope,
  unknown/disabled tool) still leave the run pending and
  retryable; then a conditional `pending -> executing`
  update claims the decision atomically and commits **before**
  any execution — losers get a plain 409 and execute nothing
  (4-way concurrent pinned: one execution). Scope is
  re-checked after the claim (a refusal reverts to pending);
  an execution failure reverts `executing -> pending` so the
  human can decide again instead of the run stranding; the
  final `executing -> executed` transition is conditional in
  the same commit as findings + audit.
- **Approval exactly once: media job.** Approve was
  check-then-act (read `awaiting_approval`, write `running`,
  queue the executor): concurrent approvals could both resume
  the job (duplicate work/spend). The transition is now a
  conditional update carrying the new revision count — only
  the winner queues the executor, losers get a plain 409
  (4-way concurrent pinned: one resume, revision count 1;
  wrong-status is now 409, corrupt stored state stays 422).
  A corrupt revision count / `max_revisions` (hand-edited
  row) fails closed with a named 422 instead of crashing
  (500) or resuming unbounded; the max-revisions failure
  transition is conditional too.
- **Flood bounds at the door.** Compare/synthesis/review
  model ids (≤200), blind run ids (≤64), arena vote prompt
  (≤8,000), winner/loser ids (≤200) and models-compared
  (≤4 × ≤200) were unbounded (422 pinned).
- **Frontend intent keys + draft repair.** Compare main run,
  per-model retry, blind run, synthesis and per-model review
  now send one key per user intent scoped to the exact form
  content, kept only while the outcome is unknown (network
  failure status 0, dropped stream, 409 still-running) and
  rotated after a definitive answer or a deliberate stop — a
  deliberate re-run still runs, a lost response retried by
  hand re-shows the original, and the status line says
  plainly it was not run again. The prompt draft is never
  cleared by a run, so the retry stays one click away.

## Evidence

- New file: 13 passed. Pre-fix: 12 failed / 1 passed.
- Neighbours (isolated, `--scratch-dir /dev/shm/p35auto`):
  compare arena + analysis + blind cookbook + batch2
  security + phase4 media jobs + P34 auto 48 passed;
  stab6 robustness + batch11 media/design + SG-0009/0010
  41 passed / 1 failed (Alembic test, `database or disk is
  full` — shared `/dev/shm` pressure from parallel batches;
  clean on single re-run, not a code failure).
- Ruff: tests file clean; touched backend delta vs base is
  only the files' existing style (+15 TID252 relative imports
  and +1 PLC0415 in compare_routes; security/media category
  counts unchanged — new complexity carries targeted noqa
  like the P33 stream routes); frontend modules 155/155
  parse + link; slop 0 FAIL / 1 WARN.

## Honest leftovers

- Stored results are chunked into the run record's step caps
  (2,000 chars/step, 50,000 chars/run): a very long
  comparison/synthesis replays as the plain deduplicated
  marker with its status instead of a partial dict
  (team/debate precedent).
- Compare usage is unreported, so reservations settle at
  zero: the budget gate bounds starts, but this spend does
  not accumulate into the global ledger (same as team/
  debate/council). The account budget inside
  `stream_completion` still records actuals per leg.
- A blind replay after restart/eviction returns the stored
  letters, but the in-memory mapping is gone, so voting /
  blind synthesis on that run id answers the plain unknown-
  blind-run refusal — the mapping is deliberately never
  stored, so this cannot be made durable without weakening
  blindness.
- A claim whose holder dies after naming its resource stays
  "running" with that resource (P32 leftover): a compare
  replay then answers 409 / a running marker; the durable
  run row is reconciled to `interrupted` on restart, so a
  later replay answers the recorded failure, but the claim
  itself is not taken over.
- Sibling hunt scope: eval/learn single-call surfaces were
  not re-opened in this batch (eval-suite run is the largest
  remaining multi-call sibling: cases × models + judge, no
  key and no global reservation — recorded for its own
  batch); the other run-start families already carry
  keys/gates (agent/code-agent/team/crew/automation/
  workflow/compare-vote/gateway/debate/council, P19–P35).
- A second tab deliberately starting the same comparison is
  a new intent with its own key (P32 leftover stands);
  caps/budgets still bound those runs.
- Live legs unexercised (no keys/devices): a real provider
  comparison replayed after a lost response, Windows laptop
  behaviour, real-phone/laptop retest still Abhishek's.
- Carried: event-trigger/scheduler cap refusals retry next
  poll/tick (P28); mutation-lock table growth (P20); a
  timed-out sync handler's thread may still apply its effect
  (P22); tool-result filters guard user-role content only
  (P25); lease-takeover schedule/check-state races (P29); a
  resumed sub-workflow child does not resume its parent
  (P28); account budget estimate-then-record by recorded
  decision (P31).
