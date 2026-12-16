# P33-AUTO-AGENT — idempotency keys on streaming runs, team runs, crew review rerun (Phase 33)

Branch `p33-auto`, base `97e3c65b` (Phase 32 COMPLETE).
Counts unchanged: 729 / 4 / 0. Language held, flagged decisions
untouched, no push/packaging. Shape change for the coordinator:
**none** — no new table (reuses P32 `run_idempotency_claims`),
no new routes/tools/step types/settings, **no Alembic
migration**. 7 frontend files touched, modules 155/155 parse +
link, slop 0 FAIL / 1 deliberate WARN. Email still has NO agent
send tool (pinned in the new suite); AI-drafted automations
still never auto-activate (nothing here activates anything);
delete / publish / spend approval untouched. This closes the
P32 leftover: foreground agent/code-agent/team streaming and
crew review-notes rerun took no client idempotency key.

Failing-first: `tests/test_p33_auto_agent.py` (17 tests;
16 failed / 1 passed pre-fix — the email-guard pin already held).

## Findings fixed

- **Stored-result replay for streams.** `POST /agents/{id}/run`,
  `POST /agent/run` and `POST /code-agent/run` now claim the
  intent first (scope `agent-run:{id}` / `chat-agent-run` /
  `code-agent-run`, naming the run id minted by the route —
  `begin_run` accepts it), before any budget reservation.
  Exactly one execution wins a double-click, a lost-response
  retry, or a concurrent replay (4-way concurrent same-key
  attempts pinned on agent + code-agent: one execution, one run
  row, the rest deduplicated). A replay re-streams the original
  run's recorded steps (`run_history.replay_stream_events`):
  a plain `deduplicated` marker naming the run and its status
  ("already ran — not run again" / "still running — follow it
  in Runs"), the stored steps **secret-scrubbed** (labelled
  values and secret-named tool-arg keys never ride back out),
  usage, end. Reserved internal prefixes are refused (422) on
  every path; an undecidable claim fails closed (503, nothing
  starts, pinned). Pre-effect refusals (budget 429, setup
  failure) release the claim; failures after the run started
  complete it with the real outcome, so a failure replay returns
  the recorded failure instead of executing again. A stream
  that is never iterated settles the hold and releases the
  still-running claim in the response background
  (`settle_and_release_claim`), so the intent can retry for
  real; after a normal/cancelled stream the claim is already
  completed and the release is a no-op.
- **Team run/stream/retry: claim + the missing budget gate.**
  All three spent the model with **no budget gate at all** — a
  hard-stopped account could still spend via a team. They now
  claim (`team-run:{team}` / `team-stream:{team}` /
  `team-retry:{team}:{agent}`), reserve the worst case
  (specialists + synthesis) against the global budget before
  any model call (429 pinned on all three), and record a
  `kind="team"` run row (specialist outputs + synthesis as
  steps), so replays return the original result — JSON shape
  for `/teams/run`, specialist/synthesis events for the stream,
  the specialist output for retry — with `deduplicated: true`.
  Unknown team is now a plain 404 before any claim/spend
  (stream previously yielded an SSE error after starting).
  Team usage is not reported by the engine, so the reservation
  settles at zero (release, crew-decomposition precedent) —
  the gate bounds the start; no spend numbers are invented.
- **Crew review-notes exactly once.** The intent is claimed
  (`crew-review:{crew}:{worker}`) **before** the notes are
  appended, and the outcome (kept/rejected/reran/tokens/cost)
  is recorded on the worker (`review_reruns` marker) before
  the rerun starts, so even a replay mid-rerun answers
  truthfully (4-way concurrent pinned: one rerun, notes
  appended once). A budget refusal previously left the notes
  already appended, so the retry appended them again — the
  reservation now happens before anything is saved, a refusal
  saves nothing and releases the claim (pinned), and fixing
  the budget and retrying the same key runs for real. A rerun
  refusal (worktree gone) completes the claim failed with the
  marker detail, so a replay returns that outcome instead of
  re-appending.
- **Foreground corrupt-cap sibling.** P32 fixed delegate; the
  foreground agent run still did `int(agent.max_steps)` /
  `float(agent.cost_budget)`, so a hand-edited row crashed
  (500) or spent with a NaN cost cap that compared false
  against every spend. It now uses `_agent_run_shape` and
  refuses plainly (422, nothing starts, same key retries after
  the agent is fixed — pinned).
- **Flood bounds at the door.** Agent-run task, chat-agent
  message and code-agent task were unbounded (delegate already
  capped at 20,000); the code-agent review diff and the
  chat-agent tool list were unbounded too. Now 20,000 /
  20,000 / 20,000 / 200,000 / 64 (422 pinned).
- **Canonical labelled-secret siblings.** The workflow
  scrubber knew `access_key=` / `passcode=` /
  `verification_code=` etc. (P27–P32), but the canonical
  redactors (`response_events.redact_secrets`,
  `contracts.redact_error_message`) did not, so those labels
  rode through error messages, logs and claim details. Both
  generic-assignment patterns now carry the sibling labels
  (parity suite green); replay scrubbing additionally covers
  short labelled values.
- **Frontend intent keys.** Hub run panel (agent + built-in),
  code-agent tab, chat agent mode, design studio, teams
  (run + per-specialist retry), runs resume and crew review
  form now send one key per user intent scoped to the exact
  form content, kept only while the outcome is unknown
  (network failure status 0, dropped stream) and rotated after
  a definitive answer or a deliberate stop — a deliberate
  re-run still runs, a lost stream retried by hand re-shows
  the original run, and the run log says plainly it was not
  run twice (`deduplicated` step rendering in runlog.js).

## Evidence

- New file: 17 passed. Pre-fix: 16 failed / 1 passed.
- Neighbours (isolated, `--scratch-dir /dev/shm/p33auto`):
  P32+P31+P30 auto/agent + teams + teams streaming + security
  redaction 66 passed; crew mode (P3-16) + agents + agent
  usage SSE + deep teams 54 passed.
- Ruff: no new errors on touched backend files (import-sort
  fixes applied; branch/statement caps on the three stream
  routes carry the existing noqa style); frontend modules
  155/155 parse + link; slop 0 FAIL / 1 WARN.

## Honest leftovers

- Replay shows the recorded steps, which are capped at record
  time (2,000 chars/step, 50,000 chars/run; team synthesis
  likewise) — a replay of a very long run is the stored
  record, not a byte-identical re-stream. While the original
  is still running, replay shows checkpointed steps so far;
  it does not live-attach to the running stream.
- Stored steps themselves are not scrubbed at record time
  (the user's own run record, readable in Runs); only replay
  emission and claim details are scrubbed.
- Team/debate usage is unreported, so team reservations settle
  at zero: the budget gate bounds team starts, but team spend
  does not accumulate into the ledger. Debate runs
  (`/teams/debate/run`) still take no key and no budget
  reservation — a sibling for its own batch.
- A second tab deliberately starting the same task is a new
  intent with its own key (P32 leftover stands); caps/budgets
  still bound those runs.
- Live legs unexercised (no keys/devices): a real provider
  stream replayed after a lost response, Windows laptop
  behaviour, real-phone/laptop retest still Abhishek's.
- Carried: event-trigger/scheduler cap refusals retry next
  poll/tick (P28); mutation-lock table growth (P20); a
  timed-out sync handler's thread may still apply its effect
  (P22); tool-result filters guard user-role content only
  (P25); lease-takeover schedule/check-state races (P29); a
  resumed sub-workflow child does not resume its parent
  (P28); account budget estimate-then-record by recorded
  decision (P31); a claim whose holder dies after naming its
  resource stays "running" with that resource (P32).
