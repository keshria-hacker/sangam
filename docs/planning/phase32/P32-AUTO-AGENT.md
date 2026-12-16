# P32-AUTO-AGENT — idempotency keys on run-now / delegate / crew start (Phase 32)

Branch `p32-auto`, base `d7a7f4d4` (Phase 31 COMPLETE).
Counts unchanged: 729 / 4 / 0. Language held, flagged decisions
untouched, no push/packaging. Shape change for the coordinator:
**+1 table** (`run_idempotency_claims`, 183 → 184; perf shape
pins in `test_p27`–`test_p31_perf_stress.py` re-based) and
**Alembic 67 → 68** (`p32auto1a2b3`, revises `p30auto1a2b3`);
no new routes/tools/step types/settings; 3 frontend files
touched, modules 155/155 parse + link, slop 0 FAIL / 1
deliberate WARN. Email still has NO agent send tool (pinned in
the new suite); AI-drafted automations still never auto-activate
(nothing here activates anything); delete / publish / spend
approval untouched; the user's typed delegate task is still
cleared only on success. This closes the P31 leftover:
automation run-now, agent delegate and crew start took no
client idempotency key.

Failing-first: `tests/test_p32_auto_agent.py` (16 tests;
14 failed / 2 passed pre-fix — the crew-release shape and the
email-guard pin already held).

## Findings fixed

- **One durable claim per client intent.** Those three paths
  had no up-front run-row identity (automation history is
  written at finish, a crew row appears only after
  decomposition, a delegated run is background), so each now
  claims the intent first in `run_idempotency_claims`
  (`run_guardrails.RunIdempotencyClaim`): unique
  `(user_id, scope, key_hash)`, scope naming the operation and
  target (`automation-run:{id}`, `agent-delegate:{id}`,
  `crew-start`), only the SHA-256 hash of the client key
  stored — the key itself never lands in a table or log.
  Exactly one execution wins a double-click, a lost-response
  retry, or a concurrent replay (4-way concurrent same-key
  attempts pinned on all three paths: one execution, one run
  id, the rest `deduplicated: true`); a replay returns the
  original run/result reconstructed from its row (automation
  history, delegated `AgentRun`, crew record), or a plain
  "already started — not started again" while it is still
  running. Crew claims name the crew id minted by the route
  before decomposition spends anything (`run_crew` accepts
  it), so even a replay mid-decomposition names the crew.
  Reserved internal prefixes are refused on all three paths,
  like the workflow paths. A claim that cannot be decided
  fails closed (503, nothing starts) — starting an unclaimed
  duplicate is the bug being closed.
- **Refusals do not burn the intent.** Pre-effect refusals
  release the claim (automation not found / lease held by a
  scheduled run, delegate validation / corrupt agent settings
  / budget hard-stop / unrecordable run, crew bad repo / no
  model / budget refusal / too many decomposed sub-tasks), so
  fixing the cause and retrying with the same key runs for
  real. Failures after the run started complete the claim
  with the recorded outcome: an automation failure replay
  returns the recorded failure plainly instead of executing
  (and failing) a second time; a crew error replay returns
  the error crew; the delegated runner closes its claim with
  the run's real outcome. A running claim with no resource
  whose holder died is taken over after 30 minutes rather
  than stuck forever; a claim with a resource is never taken
  over. Completed claims prune after 7 days on the next
  claim, so the table cannot grow without bound. Claim
  detail is secret-scrubbed before storage.
- **Frontend intent keys.** Run-now, delegate and crew-start
  submits now send one key per user intent (delegate/crew
  scoped to the exact form content, so editing the task is a
  new intent), kept only while the outcome is unknown
  (network failure, status 0) and rotated after any
  definitive answer — a deliberate re-run still runs, a lost
  response retried by hand returns the original run, and the
  UI says plainly that it was not run twice.
- **Unseen failure states.** Delegate `begin_run` returning
  None started an untrackable background run and reported
  success with `run_id: null`; it now fails closed (503,
  nothing starts, reservation released, claim released for
  retry). A delegated run row whose runner could not start
  is closed as error instead of "running" forever.
- **Budget/cap fail-closed siblings.** A stored agent
  `cost_budget` that is not a valid amount (hand-edited text
  in the float column) or a non-numeric `max_steps` now
  refuses delegate plainly (422) instead of spending with a
  cap that compared false / crashing with a 500; the
  background runner re-checks at run time in case the agent
  was edited after delegating. NaN/infinity model prices
  read as honestly unknown instead of poisoning the
  worst-case estimate (NaN compared false against every cap
  and reserved as zero cost), and the estimate itself guards
  non-finite cost. Crew sub-task floods (5,000 entries, or
  one 20,000-char string) are refused at the door instead of
  being stripped/joined before the worker-count check.
- **Secret-scrub siblings.** `passcode`, `mfa_code` /
  `two_factor_code`, `pairing_code`, `access_code`,
  `recovery_phrase` / `backup_phrase` and bare `csrf`/`xsrf`
  values rode into shared bundles, run history and labelled
  text forms; `sort_key` and `status_code` stay readable.
  Automation run-history scrubbing used only the bare-shape
  redactor, so labelled values (`access_key=…`,
  `passcode=…`, `verification_code=…`) rode into stored
  excerpts/diffs/details verbatim — it now uses the full
  workflow labelled scrubber.

## Evidence

- New file: 16 passed. Pre-fix: 14 failed / 2 passed.
- Neighbours (isolated, `--scratch-dir /dev/shm/p32auto`):
  P31+P30+P29+P28 auto/agent 62 passed; crew mode (P3-16)
  15 passed; programmable automations + scheduled
  notifications 20 passed; agents + P27+P26 auto/agent
  57 passed; Alembic chain + security redaction 16 passed.
  (One combined crew+automations run hit "database or disk
  is full" from parallel batches filling `/dev/shm` — 7 crew
  failures, all that error; the same files pass standalone
  above.)
- Ruff: new test file, crew routes, crew, pricing and the
  migration clean; touched backend files at their
  pre-existing backlog counts (run_guardrails 40,
  automations_routes 18, agents_routes 95, database 17,
  automations 78, workflows 132 — each identical to base).
  Frontend modules 155/155 parse + link; slop 0 FAIL / 1 WARN.

## Honest leftovers

- A second tab (or a second device) deliberately starting the
  same task is a new intent with its own key — idempotency
  deduplicates one intent's retries, it cannot read minds;
  caps/budgets/leases still bound those runs, as before.
- Foreground agent run / code-agent / team run streaming
  paths still take no client key: they are synchronous
  streams the user watches, and a replay cannot re-attach to
  a finished stream's steps without a stored-result design —
  its own batch, not guessed here. Crew review-notes rerun
  likewise (it appends to an existing worker; a lost-response
  retry can rerun the worker once more, bounded by the
  budget reservation).
- A claim whose holder dies after naming its resource stays
  "running" with that resource (the run row is the truth;
  crew/delegate rows already had this shape on process
  death) and never prunes — bounded by crashes, visible in
  the table, never silent duplicate spend.
- Live legs unexercised (no keys/devices): a real provider
  delegate/crew run replayed after a lost response, Windows
  laptop behaviour, real-phone/laptop retest still
  Abhishek's.
- Carried: event-trigger/scheduler cap refusals retry next
  poll/tick (P28); mutation-lock table growth (P20); a
  timed-out sync handler's thread may still apply its effect
  (P22); tool-result filters guard user-role content only
  (P25); lease-takeover schedule/check-state races (P29); a
  resumed sub-workflow child does not resume its parent
  (P28); account budget estimate-then-record by recorded
  decision (P31).
