# P12-AUTO-AGENT — prompt pause/cancel + automation/agent reliability

Branch `p12/auto-agent`, base `92bd8167` (Phase 11 COMPLETE). Counts
stay 729 / 4 / 0 — reliability batch, no requirement rows change.
Email still has NO send tool; language held; flagged items untouched;
nothing pushed. RESUME/CODEX/CHANGELOG/ARCHITECTURE not edited
(coordinator merges).

Failing-first: `tests/test_p12_auto_agent.py` (11 tests) written
against the base first (headline failure: no mid-step stop at all).
After the fixes: 11/11 passed.

## Headline: pause/cancel interrupt long steps promptly

Named Phase 11 leftover closed: cancel/pause took effect only at
node boundaries, so a 60s Wait, slow HTTP/agent step, long loop,
subgraph inner step, or retry backoff ran to completion after the
user pressed Pause/Cancel.

- Engine (`workflows.py`): `execute_definition` gains a
  non-consuming `stop_probe`, polled every 50 ms while a step runs
  and during its retry backoff (`_await_or_stop`, replacing
  `asyncio.wait_for` with the same timeout contract). A stop cancels
  the step task and waits for it to settle — no orphan side effects
  running on behind the checkpoint. If the step completed cleanly in
  the same instant, its real result wins and the stop lands at the
  next boundary (discarding it would re-run it on resume for
  nothing). Boundary `should_stop` is never polled, so counting
  callers (playground stepping) keep exact semantics. Subgraphs
  flatten into the same engine, so inner steps interrupt too; the
  loop step yields periodically, so its cancellation lands.
- Honest state: the interrupted step stays `pending` (never a
  phantom success), marked `interrupted` with attempt count, timing,
  input snapshot and prior attempt errors; downstream stays
  `pending`. Steps that may already have applied a side effect
  (`MAY_HAVE_APPLIED_NODE_TYPES`: agent/llm/skill, notify,
  http_request, creates, file writes, email draft, image/voice,
  memory save) carry `may_have_applied` plus a plain note ("Paused
  while this step was running. It will run again when you resume. It
  may already have done something (like saving or sending), so that
  may happen twice."). Resume re-runs the interrupted step and reuses
  succeeded checkpoints as before. The note shows in run history;
  route/audit wording no longer says "next node boundary".
- Checkpoint durability: background `_persist` now rolls back and
  re-persists if a step interrupted mid-write left the session
  unusable; the executor never overwrites a run that was cancelled
  while it was settling into paused/awaiting; control flags are
  cleared when a run settles (probe is non-consuming, cancel wins
  over pause).

## Genuine gaps found and fixed

- **Cancelling a paused run did nothing; awaiting-input runs could
  not be cancelled.** The route set a flag no executor would ever
  read and returned 202. Paused/awaiting runs now finalize as
  `cancelled` in the route (completed outputs kept, awaiting step
  becomes pending with reason, audit events + notification recorded,
  resume refused). Frontend shows Cancel for paused/waiting runs.
- **Synchronous-path runs ignored pause/cancel entirely**
  (scheduler/webhook/event trigger via `run_workflow_row`): the flags
  were only wired in the background executor, and the run row was not
  even committed until it finished, so the run was invisible and
  uncancellable. The row now commits before execution, checkpoints
  persist per node (live status, same as background), and the
  probe/boundary checks honour its own run id.
- **Email/chat event triggers missed new events and fired on
  deletes.** Fingerprints used `max(id)` over random hex ids: a new
  message almost never moved it, deleting the lexicographic-max row
  did. Fingerprints now key on the newest row's creation stamp +
  total count (same-instant tiebreak; reading mail changes neither),
  and the poller fires only when the stamp advances — deletions and
  pre-P12 stored fingerprints re-baseline silently. The file trigger
  no longer fires when the watched file is deleted (appearance and
  change still fire). Calendar keeps change semantics.
- **Weaker-model argument repair**: hyphen/space/camelCase argument
  names (`max-results`, `maxResults`, `MAX_RESULTS`) were dropped as
  unknown instead of renamed; they now rename when exactly one
  property normalises that way (ambiguous spellings are never
  guessed). Two spellings of one argument (`Title` + `TITLE`) no
  longer silently overwrite — first wins, second is reported dropped.

Neighbour pins updated honestly for the new semantics (pause
interrupts the slow fetch: pending count, interrupted flag, resume
re-runs it once; fingerprint format; opt6 double-pause pending).

## Evidence

All via `scripts/run_isolated_tests.py --cached-embeddings
--scratch-dir /dev/shm/sangam-p12-auto`:

- New `tests/test_p12_auto_agent.py` — **11 passed** (wait pause +
  resume, agent cancel + may-have-applied note, loop + subgraph
  inner wait, retry-backoff cancel with no further attempt,
  playground/boundary compatibility, cancel awaiting + paused via
  API, sync-path cancel, email/chat trigger fire-on-new/not-delete,
  file trigger, repair spellings/duplicates, no email-send tool).
  Promptness asserted with elapsed bounds (20s steps stop in <5s).
- `test_p11_auto_agent + test_workflow_task_controls` — **27 passed**.
- `test_p9_auto_builder + test_p10_auto + test_phase3_workflows +
  test_p7_15_graph_canvas` (+p12 in that run) — **60 passed**, the 1
  failure being a test-fixture FK ordering bug in the new file,
  fixed and re-proven by the clean 11-pass run.
- `test_p10_agent_live + test_p9_agent_live + test_permission_matrix
  + test_p7_10_programmable_automations + test_p11_palette` —
  **48 passed**.
- `test_scheduled_notifications + test_agent_behaviour_cluster`
  (with opt6) — 56 passed + 1 opt6 pin updated for interrupted-step
  pending semantics, then `test_opt6_research_workflows` — **27
  passed**. One earlier combined run was invalidated by /dev/shm
  filling from parallel batches (`database or disk is full`) and
  re-run clean.
- `node --check workflows.js` OK; ruff clean on the new test file,
  no new findings in touched Python (counts vs base unchanged);
  `git diff --check` clean.

## Honest leftovers

- Cancellation is cooperative: a step that never yields to the event
  loop (pure-CPU transform over a huge list) or shields itself from
  cancellation finishes its current await before the stop lands.
  The engine waits for the cancelled step to settle rather than
  abandoning it, so such a step delays the pause instead of leaving
  orphan side effects.
- An interrupted side-effecting step may apply its effect twice
  across pause+resume (inherent; now recorded plainly in history
  instead of silent). Same class as the recorded retry caveat.
- Email/chat triggers key on creation stamp + total: a message
  backfilled with an old creation time and a simultaneous deletion
  could net out and not fire. Calendar deletion still fires (change
  semantics, deliberate).
- No live-provider/device legs exercised (mock/fixture evidence
  only, as before). Full suite not run — targeted only, per batch
  rules.
