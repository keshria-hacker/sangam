# P42-AUTO-AGENT — remaining spend/start siblings (Phase 42)

Branch `p42-auto`, base `c7f72b8b` (Phase 41 COMPLETE).
Counts unchanged: 729 / 4 / 0. Language held, flagged decisions
untouched, no push/packaging. Shape change for the coordinator:
**no new table/routes/tools/step types/settings, no Alembic
migration** (reuses P32 `run_idempotency_claims` via the P38
`backend/single_call_once.py` helper); one new test file
(625 test files); **OpenAPI hash moves** for the new
`idempotency_key` fields (group/podcast create+turn+redo+
script, typed-decision ask/photo, two-axis, media-graph run,
engineering create/advance/chain advance/run/review-package
(optional body)/review/fix/finish) — paths/tables unchanged.
Email still has NO agent send tool (pinned); AI drafts still
never auto-activate (template instantiate `enabled: false`
pinned). This closes the P41-AUTO-AGENT leftover named
"podcast script/render, media-graph image run, engineering
chain run/review/fix, typed-decisions ask, group-chat
turn/redo and agents code-review two-axis are the next
spend-shaped siblings" (render: see leftovers).

Failing-first: `tests/test_p42_auto_agent.py` (7 tests;
6 failed / 1 passed pre-fix — the email/draft guard pin
already held).

## Findings fixed

- **Local/free models were cap-refusable through the helper.**
  `run_single_call_once`/`run_create_once` reserved the token
  axis for every resolved model, so a local model (unknown
  LiteLLM price, positive token estimate) was refused by a
  crossed/corrupt run-budget cap — against the standing
  "known-free local is never refused" rule (budgets P38/P40).
  New `model_is_local_or_free` (local provider prefix
  `ollama`/`mock`/`gateway`/`lmstudio`/`llamacpp`/`local`, or
  known-zero bundled price) skips the reservation in both
  helper paths; the claim still applies. Unknown price is
  NOT free and still reserves. Pinned via group turn, podcast
  script, two-axis and engineering run under a corrupt cap.
- **Group chat.** Create duplicated rows; a turn spent once
  per speaker per retry and duplicated the round; redo spent
  per retry and two redos raced the version splice. All claim
  one intent (turn reserves calls = speakers against a paid
  speaker when present, all-local rounds exempt; corrupt cap
  429 keyed AND unkeyed, intent unburned, pinned 4-way
  concurrent = one spend per speaker). One turn per group at
  a time across intents (in-process guard, pre-effect 409).
  Redo settle is conditional on the exact content/versions
  read (racing redo = plain 409, no lost version). Speaker
  failure error text is secret-scrubbed (was raw). Exact
  winner text rides `shown_once`; replay scrubbed (pinned).
- **Podcast.** Create duplicated episodes; script generation
  spent per retry and overwrote a racing edit. Both claim one
  intent (no-model extractive lane claims with no reservation
  and is never cap-refused; paid model corrupt-cap 429
  keyed+unkeyed, pinned). Generation settle is conditional
  on the exact episode read; one generation per episode at a
  time across intents. `model_error` scrubbed. Episode PATCH
  and group PATCH are conditional transitions on the exact
  row read (racing edit = 409, pinned by racing-writer
  simulation). Per-line render gained the whole-render
  in-process guard; voice errors scrubbed.
- **Typed decisions.** Ask and photo-vs-record spent and
  recorded a duplicate decision (plus a duplicate routed
  notification) per retry, with no budget gate; static shape
  was only validated after the engine answered. Both claim
  one intent, budget-reserved before the claim (local engine
  = local/free, never cap-refused; no-model/local-refusal is
  pre-effect inside produce, intent unburned); question shape
  pre-validates pre-claim (pinned: no spend on invalid).
  Engine-note error text is scrubbed before storage/return.
  Confirm applies exactly once: same-verdict retry answers
  the record, a different verdict is a plain 409 and cannot
  flip calibration history (conditional UPDATE on
  `user_verdict IS NULL`, pinned).
- **Two-axis code review.** Two model calls per retry, no
  gate. Claims one intent, reserves calls=2 before the claim
  (corrupt cap 429 keyed+unkeyed; local model exempt;
  no-model pre-effect 422, pinned 4-way concurrent = 2 calls).
  Exact findings ride `shown_once`; replay scrubbed.
- **Media-graph run.** `image_generate`/`tts` nodes spent per
  retry. Claims one intent; spend nodes reserve the worst
  case before the claim (image-route precedent: token axis,
  `image-engine`, calls = spend nodes); a pure graph spends
  nothing and is never cap-refused (pinned under corrupt
  cap). Static graph validation refuses pre-claim; engine
  error text scrubbed.
- **Engineering.** Pipeline create and chain
  advance/review-package/review/finish duplicated rows per
  retry; chain task run and review fix spent an agent run
  (12 iterations) plus a test-command execution per retry
  with no gate; fix rounds were read-check-write (two fixes
  could take the same round / pass the 5-round cap together);
  the subagent advance spent before ordering was validated.
  All claim one intent (scopes carry pipeline/task/axis);
  run/fix reserve calls=12 and subagent advance
  calls=tasks×12 before the claim (corrupt cap 429
  keyed+unkeyed, local model exempt, pinned 4-way concurrent
  = one agent run). State checks (halt, latest verdict, cap,
  ordering) run inside produce as pre-effect refusals, so a
  replay answers after state moves and a refusal burns no
  intent. Fix round is consumed by one conditional UPDATE
  before any spend. Pipeline advance is a conditional
  transition on the exact current stage. One chain mutation
  per pipeline at a time across intents (in-process guard).
  Agent error text scrubbed in answers, stored rows and the
  subagent diff ledger; exact diff rides `shown_once`.
- **Frontend intent keys.** Polish (group create/turn/redo,
  podcast create/generate), agents hub two-axis and
  engineering create/advance ride scoped intent keys, kept
  only while the outcome is unknown, rotated after a
  definitive answer; deduplicated answers say plainly it
  already ran. All touched JS parses (`node --check`).

## Evidence

- New file: 7 passed. Pre-fix: 6 failed / 1 passed.
- Neighbours (isolated, `--scratch-dir /dev/shm/s42auto`):
  new + P41 auto-agent + P7-17 polish + P3-68 typed
  **59 passed / 3 failed** — 1 genuine (redo response
  versions stale after CAS commit; fixed with refresh and
  re-proven with the group test), 2 Ollama-environment
  (a local Ollama answers on 127.0.0.1:11434 on this VM, so
  the local-engine reason differs; the known P41 milestone
  artifact, not this batch). P3-12 spec workflow + batch11
  media/design + P8 agent depth + deep pipeline + P40
  auto-agent **63 passed**. Final new-file rerun is in the
  commit evidence below.
- Ruff: new test + `single_call_once.py` +
  `typed_decisions_routes.py` clean; touched route/core
  files at or below base error counts (engineering 27<29,
  polish 3<4, media-pipeline 43=43, agents 93<94,
  polish_cluster 4=4, typed_decisions 1=1,
  engineering_pipeline 5=5 — existing TID252 style).
  `git diff --check` clean.

## Honest leftovers

- Usage is unreported on these paths, so reservations settle
  at zero: the budget gate bounds starts, spend does not
  accumulate into the global ledger (P38–P41 precedent).
- Podcast render/line audio returns binary that is not
  stored, so a lost response re-synthesises on retry;
  concurrent renders are refused (whole + per-line guards),
  but there is no durable replay for audio. Same for a
  media-graph TTS node result (bytes are not returned, only
  counted, so its replay is exact).
- Spec-workflow siblings not claimed here: project spec
  create, chain converge (re-executes test commands), bug
  create/fix/verify and idea create/advance still duplicate
  rows per retry (no model spend; bug fix/converge execute
  commands). Next duplicate-row sibling.
- Annotate concurrent double-annotate upsert race and crew
  `save_workers` last-writer-wins remain (P40/P38 leftovers,
  need unique-index/merge-rule design calls).
- A crash mid-run leaves the durable run row `running`; a
  same-key replay answers 409 (claim-holder-dies carried
  from P32+). A replay whose parent row was deleted after
  the original run answers 404 from the pre-claim ownership
  read, not the stored replay.
- Live legs unexercised (no keys/devices): a real provider
  group turn/podcast script/typed decision/two-axis replay
  after a lost response, a real image-engine graph run,
  Windows laptop behaviour, real-phone/laptop retest still
  Abhishek's.
- Carried: gateway/chat-stream paths (their own shapes,
  P37); knowledge ingest (job-shaped, dedupe exists);
  cross-proposal snapshot version numbering not serialised
  (P36); event-trigger/scheduler cap refusals retry next
  poll/tick (P28); mutation-lock table growth (P20); a
  timed-out sync handler's thread may still apply its
  effect (P22); tool-result filters guard user-role content
  only (P25); lease-takeover schedule/check-state races
  (P29); a resumed sub-workflow child does not resume its
  parent (P28); account budget estimate-then-record by
  recorded decision (P31); learn `_complete` user_id
  threading (P37).
