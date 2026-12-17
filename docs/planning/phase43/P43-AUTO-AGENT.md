# P43-AUTO-AGENT — spec-workflow exactly-once siblings (Phase 43)

Branch `p43-auto`, base `155e4657` (Phase 42 COMPLETE).
Counts unchanged: 729 / 4 / 0. Language held, flagged decisions
untouched, no push/packaging. Shape change for the coordinator:
**no new table/routes/tools/step types/settings, no Alembic
migration** (reuses P32 `run_idempotency_claims` via the P38
`backend/single_call_once.py` helper); one new test file
(631 test files); **OpenAPI hash moves** for the new
`idempotency_key` fields (project spec create, chain converge
optional body, bug create/fix/verify, idea create/advance) —
paths/tables unchanged. Email still has NO agent send tool
(pinned); AI drafts still never auto-activate (draft repair
below returns `saved: false, activated: false`, pinned). This
closes the P42-AUTO-AGENT leftover named "Spec-workflow
siblings not claimed here: project spec create, chain converge
(re-executes test commands), bug create/fix/verify and idea
create/advance still duplicate rows per retry".

Failing-first: `tests/test_p43_auto_agent.py` (8 tests;
7 failed / 1 passed pre-fix — the email guard pin already held).

## Findings fixed

- **Spec workflow exactly-once.** Project spec create duplicated
  the pipeline + four published artifacts per retry; chain
  converge re-executed every recorded test command per retry;
  bug/idea create duplicated rows; bug fix re-ran the test
  command and minted a duplicate fix round per retry; verify and
  idea advance appended duplicate event rows. All claim one
  intent (scopes carry project/pipeline/bug/idea); state refusals
  (unknown bug/idea, verified bug, fix cap, out-of-order idea
  stage, decide shape, converge without spec/tasks) are
  pre-effect inside produce, so a refusal burns no intent and a
  replay answers after state moves (pinned: out-of-order advance
  then same-key correct advance runs). No model spend on these
  paths, so no budget reservation (nothing to gate; a no-model
  path is never cap-refused). Exact spec title rides
  `shown_once`; stored replay secret-scrubbed.
- **Chain race across intents.** Two different intents could race
  the same chain (duplicate fix rounds/cap bypass, chain-row
  position collisions, duplicate artifact versions). One chain
  mutation per pipeline at a time, now shared between the
  engineering and spec-workflow routes via
  `spec_chain.CHAIN_BUSY` (engineering `_CHAIN_BUSY` is the same
  set), refused pre-effect with plain 409 words (pinned:
  different-key concurrent bug fix = one run, one 409, one
  round). Same-intent twins are claimed durably before produce
  (pinned 4-way concurrent on spec/bug/idea create, bug fix and
  converge: one winner, twins replay or answer still-running,
  sequential replay deduplicated, test commands run once).
- **Claim deadlock trap.** Spec create held the project write
  lock (an UPDATE) across the claim, whose insert runs on
  another connection — SQLite waited forever (found by the new
  concurrent test hanging; thread dump showed the spec POST).
  Ownership is now a read before the claim and the write lock is
  taken inside produce (a vanished project is a pre-effect 404).
- **Verified bug could be flipped.** Verify on a verified
  (closed) bug appended a new verdict row, so a later "failed"
  silently reopened it. Verified is terminal: the same verdict
  answers the existing record (no new row or artifact version),
  a different verdict is a plain 409 (pinned).
- **Test-command output secret leak.** Bug-fix output and note
  rode back and into the stored chain row unscrubbed; converge
  and chain-run ledger rows stored raw output. `run_tests` now
  scrubs output at the source (every caller stores or returns
  it), and the bug-fix route scrubs output/note/evidence before
  storage (pinned: labelled secret absent from winner, replay
  and stored rows).
- **Windows path trap in test commands.** POSIX `shlex.split`
  eats backslashes, so `python C:\Users\me\test_x.py` became
  `C:Usersmetest_x.py` and recorded checks could never run on a
  Windows laptop. New `split_test_command`: Windows splitting
  keeps backslashes and strips only surrounding quotes; a
  drive-letter path counts as Windows on any host; POSIX quoting
  unchanged (pinned, incl. quoted `C:\Program Files\...`).
- **Approval integrity race.** The deferred-approval tray
  decided check-then-set with no lock; sync handlers run in a
  threadpool, so two opposite decisions could both read
  "pending" and both apply on a delete/publish/spend gate.
  Defer/evict and decide now hold one lock (pinned with a
  deterministic barrier fake: exactly one decision applies).
- **Draft repair.** Weaker-model automation drafts with numeric
  node ids/edge endpoints (steps numbered 1, 2, 3),
  cased/hyphenated step types ("Trigger", "http-fetch") or a
  config nested as a JSON string were refused. Unambiguous
  forms normalise (a type only when the normalised name is a
  real step type, a config only when it parses to an object),
  then the same full validation decides; repair never invents a
  step and the draft is still never saved or activated (pinned).
- **Frontend intent keys.** Engineering spec forms (converge,
  spec create, bug create/fix/verify, idea create/advance) ride
  scoped intent keys, kept only while the outcome is unknown,
  rotated after a definitive answer; a deduplicated spec create
  says plainly it already exists. Touched JS parses
  (`node --check`).

## Evidence

- New file: 8 passed (isolated, `--scratch-dir /dev/shm/p43auto`).
  Pre-fix: 7 failed / 1 passed.
- Neighbours (isolated, same scratch): P3-12 + P3-51 spec
  workflow + P42 auto-agent + deep pipeline **42 passed**;
  P27 + P28 + P31 auto-agent (draft repair) + P20 auto-agent +
  batch10 agent skills (approval tray) **93 passed**.
- Ruff: new test clean; touched files at or below base error
  counts (spec routes 3=3, pipeline_agents 5=5 after fixing the
  one new lint, approval clean of new errors, workflows 132=132,
  spec_chain 4=4, engineering 27=27 — existing style).
  `git diff --check` clean. `node --check` on engineering.js.

## Honest leftovers

- Annotate concurrent double-annotate upsert race and crew
  `save_workers` last-writer-wins remain (P40/P38 leftovers,
  need unique-index/merge-rule design calls).
- A crash mid-run leaves the durable run row `running`; a
  same-key replay answers 409 (claim-holder-dies carried from
  P32+). A replay whose parent row was deleted after the
  original run answers 404 from the pre-claim ownership read,
  not the stored replay.
- The chain busy guard is in-process only (single-process
  desktop shape); a second process on the same DB could still
  race chain rows (claim remains durable).
- Live legs unexercised (no keys/devices): a real Windows
  laptop test-command run, real-phone/laptop retest still
  Abhishek's.
- Carried: gateway/chat-stream paths (their own shapes, P37);
  knowledge ingest (job-shaped, dedupe exists); cross-proposal
  snapshot version numbering not serialised (P36);
  event-trigger/scheduler cap refusals retry next poll/tick
  (P28); mutation-lock table growth (P20); a timed-out sync
  handler's thread may still apply its effect (P22);
  tool-result filters guard user-role content only (P25);
  lease-takeover schedule/check-state races (P29); a resumed
  sub-workflow child does not resume its parent (P28); account
  budget estimate-then-record by recorded decision (P31); learn
  `_complete` user_id threading (P37).
