# P50-AUTO — remaining spend/create siblings exactly-once + CAS (Phase 50)

Branch `p50-auto`, base `5949e1fd` (Phase 49 COMPLETE).
Counts unchanged: 729 / 4 / 0. Language held, flagged decisions
untouched, no push/packaging. Shape change for the coordinator:
**no new table/routes/tools/step types/settings, no Alembic
migration** (reuses P32 `run_idempotency_claims` via the P38
`backend/single_call_once.py` helper); one new test file
(680 test files); **OpenAPI hash moves** for the new
`idempotency_key` fields (workflow playground/test-node,
artifact duplicate/from-data/regenerate/import-external, chat
branch, diagram brand; artifact import-sheet and chat import
take the key as an `X-Idempotency-Key` header because their
bodies are the file itself) and the notebook CAS fields
(`expected_updated_at`, `expected_context_mode`,
`expected_title`/`expected_content`) — paths/tables unchanged.
Email still has NO agent send tool (pinned); AI drafts still
never auto-activate (pinned); approval on delete/publish/spend
untouched. This closes the P46/P49 named leftovers "artifact
duplicate/from-data/regenerate/import-external/import-sheet,
chat import/branch, diagram brand create" and the P45 leftover
"note update/rename, notebook update and source context-mode
remain last-writer-wins".

Failing-first: `tests/test_p50_auto_agent.py` (7 tests; first
run failed at the playground 4-way — all four concurrent
same-intent spends executed and returned the labelled secret
raw).

## Findings fixed

- **Workflow canvas spend routes gated (the genuine spend
  sibling).** `POST /workflows/playground/step` and
  `POST /workflows/test-node` executed llm/agent/skill/
  image_generate/voice_speak/sub-workflow steps for real with
  no idempotency key and no budget reserve — the P47 agent
  tool was gated, these HTTP siblings were not, so a
  double-click or lost response spent again and a
  hard-stopped/corrupt-cap account could spend through them.
  Validation refuses pre-claim (intent not burned); spend
  steps (subgraph instances expanded before detection, pinned
  steps exempt, already-succeeded checkpoint nodes exempt)
  reserve the worst case before the claim — calls bounded by
  the step budget, a paid model anywhere in the set is what
  reserves, an all-local/free set is never cap-refused, no
  model resolvable means no real spend to gate. Corrupt caps
  fail closed keyed AND unkeyed (429, nothing executes, key
  not burned; pinned both ways + local exemption). Keyed
  retries replay the stored checkpoint/result secret-scrubbed;
  pure non-spend steps keep the legacy shape and no budget
  gate. Frontend canvas sends one intent per test click /
  checkpoint step, kept while the outcome is unknown.
- **Artifact/chat/diagram creates exactly-once.** Artifact
  duplicate, from-data, regenerate, import-external,
  import-sheet (header key), chat branch, chat import
  (header key; Sangam transcript and foreign export — foreign
  fingerprint dedupe stays inside produce) and diagram brand
  create each duplicated rows per retry. All claim one intent
  (scopes carry the artifact/chat id where relevant). State
  refusals (blank copy name, bad chart rows, stale
  expected_version, fetch failure, empty/bad sheet, bad
  transcript/chronology, unknown branch model/message) are
  pre-effect, so a refusal burns no intent and the same key
  then runs for real (pinned). Exact title/name/filename/
  preview ride `shown_once`; stored replays are
  secret-scrubbed (pinned with a labelled secret). Unkeyed
  callers keep legacy behaviour (brand keeps its legacy 200).
  Diagram import/import-ir/lint/apply/export/story are pure
  transforms with no row and no spend — audited, no key
  invented. None of this family spends on a model (branch/
  import create rows only; the spend is the later, already
  gated chat turn), so no budget reservation is taken.
  Frontend intent keys: diagram copy/brand, sheet import,
  chat branch, chat import. From-data/regenerate/
  import-external have no frontend caller — API key only.
- **Regenerate CAS.** Concurrent different-intent regenerates
  could mint duplicate version numbers. Produce now claims
  the exact artifact row read (conditional `updated_at`
  update); the loser answers a plain 409 with its intent
  released. The stale-`expected_version` check moved inside
  produce so the winning intent's replay answers from its
  stored result instead of 409-ing on the version it created
  (P45 extract precedent).
- **Notebook LWW closed (CAS).** Note update/rename now
  serialises under the P45 mutation lock with a fresh
  snapshot and honours optional `expected_title`/
  `expected_content` — 4 concurrent same-expected saves land
  exactly one, three plain 409s (pinned). Notebook update
  honours `expected_updated_at` and source context-mode
  honours `expected_context_mode`, both as conditional
  UPDATEs (stale → plain 409, pinned). Unguarded legacy saves
  are unchanged. No schema change (notes/sources have no
  revision column; expected-value CAS needs none).
- **Automation run-now secret-scrub sibling.** A provider
  failure echoing a labelled secret rode back raw in
  `detail`/`error`, was stored in the claim, and replayed
  raw. Failure, success detail/diff/error and the
  deduplicated replay are now secret-scrubbed (pinned).

## Evidence

- New file: **7 passed** (isolated, `--scratch-dir
  /dev/shm/p50a`). Pre-fix: first test failed (4 executions).
- Neighbours (isolated, same scratch): P49 perf + P46 + P45 +
  P47 workflow-agent + P9 auto-builder + P7-15 canvas **63
  passed**; phase1 artifacts + document-artifact capability +
  batch7 diagrams + P3-10 diagram import/export + P7-10
  automations + P3-28 notebook picker **107 passed**.
- Ruff: new test clean; touched route files at/near base
  counts (notebooks 46=46, artifacts 56→57 import-sort;
  chats/workflows/diagrams/automations +3–10, all the house
  deferred-import categories every sibling handler carries).
  `git diff --check` clean. `node --check` on all five
  touched JS files. No browser probe (subagent has no live
  browser): frontend intent keys pinned statically;
  laptop/phone retest is Abhishek's.

## Honest leftovers

- Artifact PUT save still checks `expected_version` without a
  conditional claim on the row (same duplicate-version race
  class as regenerate, not in this batch's named set);
  glossary save still has no expected-version CAS (P46);
  project source-settings/membership PUTs remain
  last-writer-wins under the lock (P46).
- Import-external fetch and chat-import parse run pre-claim
  (refusals burn no intent); losing twins each pay the
  fetch/parse — the pack-to-chat precedent.
- Notebook note CAS is lock-serialised in-process
  (single-process desktop shape); a second process on the
  same DB could still interleave check and write. The
  notebook/source conditional UPDATEs are cross-process.
- A crash mid-run leaves the durable run row `running`; a
  same-key replay answers 409 (claim-holder-dies carried from
  P32+).
- Live legs unexercised (no keys/devices): a real provider
  playground/test-node spend after a lost response,
  real-phone/laptop retest still Abhishek's.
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
  fetch/spend (P45); grill/diagnose session transitions have
  no intent key or round CAS (P46).
