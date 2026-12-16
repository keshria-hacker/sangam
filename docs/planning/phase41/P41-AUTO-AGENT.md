# P41-AUTO-AGENT — trigger/integration duplicate-effect leftovers + complete_text spend family (Phase 41)

Branch `p41-auto`, base `7c43bccf` (Phase 40 COMPLETE).
Counts unchanged: 729 / 4 / 0. Language held, flagged decisions
untouched, no push/packaging. Shape change for the coordinator:
**none** — no new table (reuses P32 `run_idempotency_claims` via
the P38 `backend/single_call_once.py` helper, extended so
`run_create_once` can reserve budget), no new
routes/tools/step types/settings, **no Alembic migration**; one
new test file (619 test files; OpenAPI hash moves for the new
`idempotency_key` fields). Email still has NO agent send tool
(pinned); AI drafts still never save or auto-activate (nothing
here activates anything; a trigger/integration is enabled only
as the owner submitted it). This closes the P40-AUTO-AGENT
leftover named "run-trigger/integration create in automations UI
(duplicate-row, webhook token shown once — same shape, next
sibling)" plus the remaining single-call model-spend family that
still had no key and no global budget reservation: writing
rewrite/rewrite-comments, notebook transform/saved-transform/
note-rewrite, memory extract/entities-extract/reflect (the
`extract_llm.complete_text` seam). Gateway/chat-stream (their
own shapes, P37) and knowledge ingest (job-shaped, dedupe
exists) were verified, not repeated.

Failing-first: `tests/test_p41_auto_agent.py` (7 tests;
6 failed / 1 passed pre-fix — the email-guard pin already held).

## Findings fixed

- **Duplicate enabled triggers/integrations (P40 leftover).**
  Run-trigger create and automation-integration create had no
  key: a double-click or lost response created a second enabled
  trigger firing the same schedule / a second integration
  posting every run result twice, and the first webhook token
  was lost. Both claim one intent (`run-trigger-create`,
  `automation-integration-create`); the webhook token/url ride
  the `shown_once` channel — winner only, **never stored**, so a
  replay returns the original row with plain deduplicated words
  and no token (pinned, 4-way concurrent). Budget create claims
  too (scope-scoped; duplicate scope is a pre-effect 409 that
  releases the intent). Static validation refuses pre-claim;
  state-dependent checks (target automation / linked trigger
  still exists) run inside produce as pre-effect refusals, so a
  replay still answers after the target is deleted and a
  first-run refusal burns no intent (pinned). Reserved internal
  key prefixes refused at the door (pinned).
- **Integration test posted twice.** The Test button posts a real
  external event; a retry posted it again. It now claims one
  intent per integration (4-way concurrent pinned: one post);
  disabled refuses as a pre-effect 409 (intent released, pinned),
  and disabling after a post does not turn its replay into a
  409. Error text in the answer/replay is secret-scrubbed
  (pinned).
- **Conditional transitions.** Trigger PUT, integration PUT and
  budget PUT were read-check-write: a toggle/edit/delete (or a
  scheduler fire, or a secret rotation) landing between read and
  write was silently overwritten. All three are now one
  conditional UPDATE on the exact row read (integration snapshot
  includes the secret ciphertext); the loser answers plain 409
  (pinned by racing-writer simulation for trigger/integration).
  Budget reset is conditional on the exact spend read, so spend
  landing mid-reset is never wiped unseen (409; plain contract
  pinned). Notebook note-rewrite apply splices conditionally
  on the exact note content read — a racing edit answers 409
  instead of being overwritten.
- **Writing spend.** Rewrite and rewrite-comments called the
  model per retry and bypassed the global budget entirely. Both
  reserve the worst case before claiming (`writing-rewrite`,
  `writing-rewrite-comments`); a corrupt cap refuses 429 with
  no spend and no burned intent, **including for unkeyed
  callers** when a model is resolved (pinned) — omitting the key
  no longer bypasses a hard stop. Invalid tone/persona and
  empty text refuse pre-claim; no-model is a pre-effect 503
  (intent released, pinned). Exact rewritten text/code rides
  `shown_once` to the winner only, so the stored replay is
  secret-scrubbed without corrupting the winner's copy (pinned:
  winner exact, replay clean, 4-way concurrent = one spend).
  Comment-rewrite code-unchanged verification is unchanged and
  pinned through the claimed path.
- **Notebook spend + duplicate rows.** Transform and
  saved-transform run spent again and duplicated the
  transform/note/insight set per retry; note rewrite spent per
  retry and applying the previewed text could splice twice.
  All claim one intent (scopes carry notebook/transform/note
  ids), budget-reserved before the claim (corrupt cap 429, no
  burned intent, pinned); missing saved transform and bad style
  refuse pre-claim, selection-presence is a pre-effect check
  inside produce so an apply replay answers from the record
  instead of 422ing on the now-gone selection (pinned).
  No-model is pre-effect; provider error detail is
  secret-scrubbed (it previously rode back raw). Exact output
  rides `shown_once`; replay scrubbed (pinned).
- **Memory spend.** Extract saved a duplicate fact set per
  retry, entities-extract re-spent/re-upserted, reflect spent
  per retry — none budget-gated. All claim one intent,
  budget-reserved before the claim when a model is resolved
  (corrupt cap on reflect pinned 429, no burned intent);
  empty text refuses pre-claim, transcript resolution is
  pre-effect inside produce (replay survives transcript
  deletion). Extract with no model resolved spends/saves
  nothing, so its legacy empty answer runs unclaimed (linking a
  model and retrying the same intent then works); entities
  heuristic fallback claims (one upsert effect) with no
  reservation. Reflect stays read-only (`stored: false`
  pinned), no-model pre-effect 503, provider errors scrubbed.
- **Scrubber boolean fix.** `scrub_replay_value` redacted any
  key containing `secret`/`token`, turning boolean
  `secret_set`/`webhook_token_set` into `"***REDACTED***"` in
  winner/replay answers. Booleans carry no secret material and
  now pass through (pinned via integration/trigger answers).
- **Frontend intent keys.** Every caller rides its module's
  intent helper, scoped to the exact submitted content (the
  integration scope carries no secret value), kept only while
  the outcome is unknown, rotated after success: trigger
  create, integration create/test, writing rewrite/comments,
  notebook transform/saved-transform/note-rewrite preview+apply,
  memory extract/reflect. Deduplicated answers say plainly it
  already ran and the shown-once token is not re-shown.

## Evidence

- New file: 7 passed. Pre-fix: 6 failed / 1 passed.
- Neighbours (isolated, `--scratch-dir /dev/shm/p41auto`):
  new + P40 auto-agent + P3-3 guardrails + P3-29 integrations +
  P3-6 writing **158 passed**; P3-28 notebooks + batch4 memory
  + memory + P38 + P39 auto-agent 56 passed / 5 failed — all 5
  are the memory-store environment artifact (`save_memory
  failed: External connections are disabled in the test
  fixture`, Chroma/embeddings), proven identical on the
  unmodified base `7c43bccf` (same 3 sampled tests fail there);
  not this batch. Final new-file rerun after import-order
  edits: 7 passed.
- Ruff: new test + `single_call_once.py` + `run_history.py` +
  `writing_routes.py` clean; touched route files at base error
  counts (integrations 11, memory 32, notebooks 46,
  guardrails 21 — existing TID252/PLC0415 style). All touched
  JS parses (`node --check`). `git diff --check` clean.

## Honest leftovers

- Usage is unreported on these paths, so reservations settle at
  zero: the budget gate bounds starts, spend does not
  accumulate into the global ledger (compare/eval/learn/P38–P40
  precedent). The gate engages when a model is resolved; a
  no-model path spends nothing and is not gated.
- A replayed trigger create cannot re-show its webhook token
  (by design — never stored): the owner recreates/rotates from
  the row. The deduplicated words say so.
- Remaining no-key siblings by audit (not re-opened here):
  gateway/chat-stream paths (their own shapes, recorded P37);
  knowledge ingest-url/reindex (job-shaped, dedupe exists);
  annotate concurrent double-annotate can still race the
  upsert check (P40 leftover — needs a unique index + dedupe
  migration, no spend, same values); crew `save_workers`
  last-writer-wins (P38, needs a merge-rule design call);
  podcast script/render, media-graph image run, engineering
  chain run/review/fix, typed-decisions ask, group-chat
  turn/redo and agents code-review two-axis are the next
  spend-shaped siblings; notebook default transforms on source
  add are best-effort spend inside add-source (dedupe exists
  for the source row, transforms re-run on a genuinely new
  source only).
- A crash mid-run leaves the durable run row `running`; a
  same-key replay answers 409 (claim-holder-dies carried from
  P32+). A replay whose parent row (notebook/note/integration)
  was deleted after the original run answers 404 from the
  pre-claim ownership read, not the stored replay.
- Live legs unexercised (no keys/devices): a real provider
  rewrite/transform/reflect replay after a lost response, a
  real Slack/GitHub/webhook test post, Windows laptop
  behaviour, real-phone/laptop retest still Abhishek's.
- Carried: cross-proposal snapshot version numbering not
  serialised (P36); event-trigger/scheduler cap refusals retry
  next poll/tick (P28); mutation-lock table growth (P20); a
  timed-out sync handler's thread may still apply its effect
  (P22); tool-result filters guard user-role content only
  (P25); lease-takeover schedule/check-state races (P29); a
  resumed sub-workflow child does not resume its parent (P28);
  account budget estimate-then-record by recorded decision
  (P31); learn `_complete` user_id threading (P37).
