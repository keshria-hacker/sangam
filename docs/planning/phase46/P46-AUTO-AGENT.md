# P46-AUTO-AGENT — project-family creates exactly-once (Phase 46)

Branch `p46-auto`, base `4d7f0444` (Phase 45 COMPLETE).
Counts unchanged: 729 / 4 / 0. Language held, flagged decisions
untouched, no push/packaging. Shape change for the coordinator:
**no new table/routes/tools/step types/settings, no Alembic
migration** (reuses P32 `run_idempotency_claims` via the P38
`backend/single_call_once.py` helper, extended with
`rollback_on_error`); one new test file (649 test files);
**OpenAPI hash moves** for the new `idempotency_key` fields
(project create, task, member, plan item, pack-to-chat,
glossary save, handoff, plus an optional body on grill finish;
project import takes the key as an `X-Idempotency-Key` header
because its body is the snapshot file itself) — paths/tables
unchanged. Email still has NO agent send tool (pinned); AI
drafts still never auto-activate (pinned); approval on
delete/publish/spend untouched. This closes the first family
of the P45 leftover named "project create/import/task/member,
artifact create/duplicate/from-data/regenerate/import, chat
create/import/branch, diagram creates".

Audit note (budget reserve): no model spend lives in the
project family — pack-to-chat only creates the chat and its
pack messages; the spend is the later chat turn, already
budget-gated. Artifact regenerate/from-data and diagram story
are deterministic, chat create spends nothing. So this batch
takes no budget reservation and invents none.

Failing-first: `tests/test_p46_auto_agent.py` (5 tests;
4 failed / 1 passed pre-fix — the email/draft guard pin already
held; 4 concurrent same-intent project/pack creates each landed
4 rows).

## Findings fixed

- **Project-family creates exactly-once.** Project create,
  snapshot import, task create, member grant, plan-item
  create and pack-to-chat each duplicated rows per retry
  (import restored the whole project — chats, sources, plan —
  again; a member retry answered the duplicate-grant 409 for a
  grant that had landed). All claim one intent (scopes carry
  the project/session id where relevant). State refusals
  (blank name/title, bad task status, unknown/owner/duplicate
  member, plan cap/bad milestone, archived project, missing/
  unknown model, invalid/oversized snapshot) are pre-effect,
  so a refusal burns no intent and the same key then runs for
  real (pinned). Exact name/memory/title/username/markdown
  ride `shown_once`; stored replays are secret-scrubbed
  (pinned with a labelled secret). Unkeyed callers keep legacy
  behaviour exactly (pinned for import and grill finish).
- **Versioned-artifact siblings exactly-once + serialised.**
  Glossary save, handoff write and grill finish appended a
  duplicate version (grill: a glossary+ADR pair) per retry,
  and concurrent first writes raced `store_project_artifact`'s
  check-then-insert / version counter — two artifacts with
  the same title, or two versions numbered the same. All
  three claim one intent and take the project row lock, so
  cross-intent saves land as unique sequential versions on
  one artifact (pinned: 4-way different-intent glossary saves
  = versions 2,3,4,5 on one artifact).
- **Claim-release deadlock (found by the new tests).** A
  produce that took the project write lock and then refused
  left the request transaction holding SQLite's write lock
  while the helper recorded the refusal / released the claim
  on another session: that write blocked for the 60 s busy
  timeout, the release failed, and the claim stayed `running`
  — every same-key retry then answered 409 forever. New
  `rollback_on_error(db, produce)` wrapper in
  `single_call_once.py` rolls the request session back on any
  produce error; all nine P46 produces use it. (P43 spec
  create commits immediately after its lock with no refusal
  in between, so it does not hit this; the wrapper is there
  for the next lock-holding produce.)
- **Membership/task delete races (CAS siblings).** The
  webpage/note/document/file membership PUTs and task create
  checked ownership without the project row lock the
  chat/source-settings paths already take, so a link/task
  insert could race project deletion into an FK 500 or a
  dangling `project_id`. All now lock the project row first
  (same 404 shape). Project update and plan edit/delete
  already had revision CAS + lock and are unchanged.
- **Frontend intent keys.** Project create, import (header),
  member add, task add, glossary save, pack-to-chat, plan-item
  create, grill finish and handoff ride scoped intent keys,
  kept only while the outcome is unknown, rotated after a
  definitive answer; deduplicated answers say plainly it was
  already created/added/saved/imported. Touched JS parses
  (`node --check`).

## Evidence

- New file: 5 passed (isolated, `--scratch-dir /dev/shm/p46a`).
  Pre-fix: 4 failed / 1 passed.
- Neighbours (isolated, same scratch): new + P45 + P43
  auto-agent + P3-54 failure modes **43 passed**; project
  pack + workspace features + workspace completeness
  **73 passed**.
- Ruff: new test + `single_call_once.py` clean; the three
  route files 46 errors vs 47 at base (the failure-modes
  import block is now sorted). `git diff --check` clean.
  `node --check` on projects.js, project_plan.js,
  engineering.js.

## Honest leftovers

- Next duplicate-row siblings by audit (not claimed here):
  artifact create/duplicate/from-data/regenerate/import-
  external/import-sheet, chat create/import/branch, diagram
  brand/import creates — still plain POST creates with no
  idempotency key. None spends on a model (regenerate/
  from-data/story are deterministic), so the next slice is
  again exactly-once only unless a spend path is found.
- Grill/diagnose start and answer/advance are in-process
  session transitions with no intent key or round CAS: a
  retried answer can advance a second round. Their durable
  outputs (finish/handoff) are now exactly-once.
- Glossary save has no expected-version CAS: concurrent
  different-intent saves serialise and both land (last
  version wins as current), rather than the loser being
  told to reload. Same for project field writes without a
  revision (archive toggle is atomic; source-settings and
  membership PUTs are last-writer-wins under the lock).
- Pack-to-chat reads the pack bundle before the claim (to
  preserve the strict-secret 422 shape and burn no intent);
  a source changed between bundle and create is not in the
  pack, and losing twins each pay the pack read.
- The project row lock is SQLite's write lock (single-
  process desktop shape); a second process on the same DB
  serialises on it too, but the durable claim remains the
  same-intent guard.
- A crash mid-run leaves the durable run row `running`; a
  same-key replay answers 409 (claim-holder-dies carried from
  P32+). A replay whose parent row was deleted after the
  original run answers 404 from the pre-claim ownership read
  on pack-to-chat/glossary, not the stored replay.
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
  budget estimate-then-record by recorded decision (P31); learn
  `_complete` user_id threading (P37); crew synthesis
  last-writer-wins per rerun (P43); pre-guard duplicate
  knowledge-source/annotation rows survived, not collapsed
  (P44); notebook mutation/index locks in-process only and
  source adds serialise including fetch/spend (P45).
