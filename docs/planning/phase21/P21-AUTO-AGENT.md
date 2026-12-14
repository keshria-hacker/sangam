# P21-AUTO-AGENT — automation + agent reliability hunt (Phase 21)

Branch `phase21/auto`, base `fd52bdd6`. Counts unchanged: 729 / 4 / 0
(verified from FEATURE_TRACEABILITY.json). Language held, flagged
decisions untouched, no push/packaging/white-box/black-box. No new
routes/tools/tables. Email still has NO agent send tool (pinned in
the new suite); AI-drafted automations still never auto-activate;
delete / publish / spend still wait for approval; no-AI hand-building
(automations UI, run-now) unchanged except the honest
already-running refusal below. P20/P19 records were read first;
nothing below repeats their fixes.

Failing-first: `tests/test_p21_auto_agent.py` (9 tests; 8 failed
pre-fix, the email guard passed).

## Findings fixed

- **Planned dependent ran after its dependency failed.** A call
  declaring `reads=[a]` executed even when `a` errored — a mutation
  ran blind on a result that never arrived. Dependents of a failed
  call (transitively) now report an honest not-run error naming the
  failed dependency; independent siblings still execute, and a
  dependent of a succeeded call still runs.
- **`independent_calls` let unsatisfiable dependencies proceed.**
  Unknown ids, self-reads and dependency cycles were treated as
  independent while a risky call waited for approval. They are now
  blocked (cycle members found by satisfiability pruning), matching
  the planner's refusal of the same shapes.
- **Provider loop lost a duplicate-id result.** The executor already
  executes a weaker model's reused call id correctly by position
  (P19), but the chat provider loop reassembled results keyed by id,
  returning the second result twice and losing the first. Results
  (approved and denied) now reassemble by position.
- **Approval-tray preview leaked secret spellings.** P20 redacted
  `api_key`-style keys; `x-api-key`, `auth`, `cookie`, `session_id`,
  nested `X-Api-Key`, and secrets inside command/URL strings
  (`--token=…`, `--password …`, `?api_key=…`, URL userinfo) rode in
  plain text to the tray/paired device. Key matching is now
  segment/joined-form aware (`author` stays readable), string values
  are scrubbed, and preview traversal is depth/size bounded. A
  non-text decision reason crashed AFTER the decision was applied;
  it is now refused before any mutation and the call stays pending.
- **Durable approval rows could be re-transitioned.** Any later
  transition overwrote the first: the waking run erased the decide
  endpoint's approved-with-edit record, and concurrent decisions (or
  a decision racing the timeout) flipped each other. Transitions are
  now atomic and exactly-once (only a pending row transitions; a
  repeat returns False and preserves the first record). The decide
  and ambient always/answer endpoints claim the row before waking
  the live run, so a lost race is an honest 409. The live gate also
  approved on a truthy `"false"`; it now requires a real boolean,
  like the deferred tray (P20).
- **Same automation could execute twice at once.** Run-now racing
  the scheduler or a trigger duplicated the side effect (two chats,
  two model spends) and raced check state/run counters. A
  single-process in-flight guard refuses the second concurrent run
  honestly (`status: already_running`, no history row — the
  in-flight run records its own); trigger fires surface the refusal
  as a fire failure, not "done". Sequential runs are unaffected.
- **Repair invented non-finite numbers; undo offered nonsense
  paths.** `"nan"`/`"inf"`/`"1e999"` coerced to NaN/infinity floats
  in argument repair — now left as text for validation to reject
  (same rule as workflow `_coerce_scalar`, P20). An undo descriptor
  built a delete path from a dict/list/bool result id; only a real
  text/integer id offers Undo now, otherwise the honest `none`.

## Evidence

- New file: 9 passed. Pre-fix: 8 failed / 1 passed (email guard).
- Isolated (`run_isolated_tests.py --cached-embeddings
  --scratch-dir /dev/shm/p21auto`): new + P17–P20 auto/agent +
  deep-agent-core + batch10 skills **112 passed**; agent/code
  behaviour clusters + P3-3 guardrails + P3-11 run board + P3-72
  ambient + P7-10 programmable automations + P3-29 automation
  integrations + P18 plan **229 passed**.
- Ruff: new test file and approval module clean; touched backend
  files carry the pre-existing backlog only (the one new
  branch-count in `independent_calls` was extracted to a helper).
- Note: a service restart mid-batch wiped the `/tmp` worktree; the
  branch was recreated from `fd52bdd6` and every edit reapplied and
  re-verified (failing-first evidence was captured before the
  restart: 8 failed / 1 passed).

## Honest leftovers

- The automation overlap guard is single-process (Sangam's
  single-person local shape); two Sangam processes sharing one
  database could still overlap — not claimed otherwise.
- Approval timeout racing a decision: exactly one record now wins,
  but if the timeout record wins after the live gate was resolved,
  the run may still execute on the live decision while the row says
  timeout (pre-existing race, narrowed by claim-first endpoints).
- Live legs unexercised (no keys/devices): real provider duplicate-id
  streams, paired-device tray, real concurrent HTTP clients.
- Carried: mutation-lock table growth (P20), sync-handler timeout
  thread may still apply its effect (P19).
