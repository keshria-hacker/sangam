# P51-AUTO-AGENT — versioned-save / session-transition / instant-create exactly-once + CAS (Phase 51)

Branch `p51-auto`, base `9e82c9ae` (Phase 50 COMPLETE).
Counts unchanged: 729 / 4 / 0. Language held, flagged decisions
untouched, no push/packaging. Shape change for the coordinator:
**no new table/routes/tools/step types/settings, no Alembic
migration** (reuses P32 `run_idempotency_claims` via the P38
`backend/single_call_once.py` helper); one new test file;
**OpenAPI hash moves** for the new `idempotency_key` fields
(artifact PUT save, grill start/answer, diagnose start/advance,
voice instant-command) and CAS fields (glossary
`expected_version`, grill `expected_rounds`, diagnose
`expected_phase`, project membership `expected_include`,
source-settings `expected_source_priority`/
`expected_source_trusted`) — paths/tables unchanged.
Email still has NO agent send tool (pinned); AI drafts still
never auto-activate (pinned); approval on delete/publish/spend
untouched. This closes the P50 named leftovers "artifact PUT
save expected_version without a conditional claim; glossary
save has no expected-version CAS; project source-settings/
membership PUTs remain last-writer-wins" and the P46 leftover
"grill/diagnose session transitions have no intent key or
round CAS".

Spend audit: this family spends on no model (deterministic
version appends, in-process sessions, no-model instant
commands), so no budget reservation is taken — worst-case
reserve / corrupt-cap fail-closed / local-free-never-refused
stay exactly as P50 left them on the spend paths. Document
capability routes and voice summarize/ask were re-audited:
deterministic/local-engine only, no paid spend to gate.

Failing-first: `tests/test_p51_auto_agent.py` (7 tests; first
run failed at the artifact PUT replay — a same-intent retry
409-ed on the version it itself created instead of replaying).

## Findings fixed

- **Artifact PUT save exactly-once + conditional CAS.** The
  save appended a new version per retry and checked
  `expected_version` without claiming the row read. It now
  claims one intent per save; when `expected_version` guards
  the save, produce conditionally updates the exact
  `updated_at` read pre-claim — concurrent same-expected saves
  land exactly one version, the rest plain 409s with intents
  released (pinned 4-way). The stale check lives inside
  produce so the winning intent replays stored instead of
  409-ing on its own version. Title rides `shown_once`;
  stored replays are secret-scrubbed (pinned). Unguarded
  legacy saves keep last-writer-wins under the write lock.
  Frontend hub/diagram/poster saves send one intent per save
  click, kept while the outcome is unknown.
- **Glossary expected-version CAS.** A stale editor silently
  overwrote the newer GLOSSARY.md. Optional `expected_version`
  is checked inside produce under the project lock (stale →
  plain 409, intent released, pinned 4-way same-expected);
  the winning intent replays stored. Frontend sends the
  version it loaded and tracks the saved version.
- **Project membership + source-settings CAS.** Membership
  PUTs (chats/webpages/notes/documents/files) accept optional
  `expected_include`, checked under the project lock — a stale
  toggle refuses plainly instead of reversing another change.
  Source-settings accepts `expected_source_priority`/
  `expected_source_trusted` as a conditional UPDATE (4-way
  same-expected lands exactly one, pinned); not-linked stays
  404, stale is 409. The expected fields live on a PUT-only
  subclass so snapshot portables keep their exact shape.
  Frontend sends Add=expects-absent / Remove=expects-present
  and the dialog's read values. Legacy unguarded PUTs
  unchanged (pinned).
- **Grill/diagnose transitions exactly-once + round/phase
  CAS.** Start minted an orphan session per retry; an answer
  retry answered the *next* question with the old answer; an
  advance retry 409-ed as out-of-order. Start/answer/advance
  now claim one intent each (topic/bug/answer/evidence ride
  `shown_once`, stored replays secret-scrubbed, pinned), and
  `expected_rounds`/`expected_phase` CAS under a cross-loop
  session lock lands exactly one of concurrent
  different-intent transitions (pinned). Refusals release the
  intent. Frontend engineering sends intents + expected
  round/phase.
- **Instant-command creates exactly-once (audit find).**
  `POST /voice/instant-command` note/reminder/timer duplicated
  rows per retry/double-send. Write commands with a key claim
  one intent (exact title/message `shown_once`, replay
  scrubbed, pinned 4-way + row count); declined and non-write
  commands keep the legacy shape and burn no intent (pinned).
  Frontend sends one intent per command text, kept while the
  outcome is unknown.

## Evidence

- New file: **7 passed** (isolated, `--scratch-dir
  /dev/shm/p51a`). Pre-fix: first test failed (replay 409).
- Neighbours (isolated, same scratch): P50 + P46 auto-agent,
  P48 wake, P3-54 failure modes, phase1 artifacts, project
  pack **128 passed**.
- Ruff: new test + failure-modes clean; artifacts 57=57,
  projects 43=43, voice 62→61 after the absolute-import fix
  (base counts measured on HEAD copies). `git diff --check`
  clean. `node --check` on all six touched JS files. No
  browser probe (subagent has no live browser): frontend
  intent keys pinned statically; laptop/phone retest is
  Abhishek's.

## Honest leftovers

- Unguarded artifact/glossary/membership/source-settings
  saves remain last-writer-wins by design (legacy shape);
  only callers that send the expected value get CAS. All
  first-party frontend callers now send it.
- Grill/diagnose sessions remain in-process (restart loses
  them, as before); the session lock is in-process too. A
  same-key replay after restart answers from the stored
  claim, but the live session is gone — finish/answer then
  404 plainly.
- Instant-command validation failures (e.g. an over-long
  note) inside produce store the handled refusal under the
  intent; fixing the text changes the command, so the
  frontend scope rotates with it.
- A crash mid-produce leaves the claim holder dead; a
  same-key replay answers 409 (claim-holder-dies carried
  from P32+).
- Live legs unexercised (no keys/devices): real-phone/laptop
  retest still Abhishek's.
- Carried: gateway/chat-stream paths (their own shapes, P37);
  knowledge ingest (job-shaped, dedupe exists); cross-proposal
  snapshot version numbering not serialised (P36);
  event-trigger/scheduler cap refusals retry next poll/tick
  (P28); mutation-lock table growth (P20); a timed-out sync
  handler's thread may still apply its effect (P22);
  tool-result filters guard user-role content only (P25);
  lease-takeover schedule/check-state races (P29); a resumed
  sub-workflow child does not resume its parent (P28); account
  budget estimate-then-record by recorded decision (P31);
  learn `_complete` user_id threading (P37); crew synthesis
  last-writer-wins per rerun (P43); pre-guard duplicate
  rows survived, not collapsed (P44); notebook mutation/index
  locks in-process only and source adds serialise including
  fetch/spend (P45); import-external/chat-import losing twins
  each pay fetch/parse (P50).
