# P45-AUTO-AGENT — notebook-create exactly-once + default spend (Phase 45)

Branch `p45-auto`, base `3a724e71` (Phase 44 COMPLETE).
Counts unchanged: 729 / 4 / 0. Language held, flagged decisions
untouched, no push/packaging. Shape change for the coordinator:
**no new table/routes/tools/step types/settings, no Alembic
migration** (reuses P32 `run_idempotency_claims` via the P38
`backend/single_call_once.py` helper); one new test file
(643 test files); **OpenAPI hash moves** for the new
`idempotency_key` fields (notebook create, source add, saved
transform, note, from-chat, extract-section, plus optional
bodies on save-as-note and transform-library seed) —
paths/tables unchanged. Email still has NO agent send tool
(pinned); AI drafts still never auto-activate (pinned). This
closes the P44 leftover named "notebook create/source/note/
saved-transform/save-as-note creates and the best-effort
default-transform model spend inside source add".

Failing-first: `tests/test_p45_auto_agent.py` (4 tests;
3 failed / 1 passed pre-fix — the email/draft guard pin already
held; 4 concurrent same-intent notebook/source creates each
landed 4 rows).

## Findings fixed

- **Notebook-family creates exactly-once.** Notebook create,
  source add, saved-transform create, note create, from-chat,
  save-as-note, extract-section and transform-library seed each
  duplicated rows per retry (a duplicated `apply_default` saved
  transform would also spend twice on every later source add).
  All claim one intent (scopes carry the notebook/insight/note
  id where relevant; save-as-note and seed keep working with no
  body). State refusals (missing notebook/file/chat/note/
  insight, bad URL) are pre-effect, so a refusal burns no
  intent and the same key then runs for real (pinned). Exact
  name/title/content/prompt ride `shown_once`; stored replays
  are secret-scrubbed (pinned with a labelled secret).
- **Default-transform spend budget-reserved.** The best-effort
  `apply_default` transforms inside source add spent a model
  call per default with no budget gate — a hard-stopped or
  corrupt-cap account still spent on every add, keyed or not.
  The worst case for all defaults (prompt + 12k source chars,
  2,000 output tokens each) is now reserved before the first
  call; a refusal skips the transforms only, because the
  source row is a non-AI create and must still land (the
  no-model skip precedent) — spend fails closed, the notebook
  stays usable. A local/free model is never cap-refused, even
  under a corrupt/tiny cap (pinned both ways). With no model
  resolved there is no real spend to gate, so the
  `complete_text` seam still runs (its real path returns None).
- **Cross-intent notebook races.** URL-source dedupe and
  transform-library seed raced their check-then-insert across
  different intents (duplicate URL rows; every built-in seeded
  twice), and concurrent extract-section split the same
  section repeatedly — a successful extract leaves the header
  with a `[[NewTitle]]` stub, so the next extract happily
  split the stub. One mutation lock serialises these critical
  sections; produce rolls back and re-reads inside the lock
  (a stale pre-claim read transaction hid the winner's commit
  from `refresh()` — found by the new tests), and extract is
  now a conditional transition: an already-extracted stub
  refuses with a plain 422 and the loser's intent is released,
  not burned (pinned: 4-way URL add = one row, 4-way seed =
  10 built-ins once, 4-way extract = one split + three 422s).
  The header check deliberately runs inside produce, not
  before the claim, so the winning intent's replay answers
  from its stored result instead of 422-ing on the section it
  removed; preview writes nothing and burns no intent.
- **Note-index rebuild race.** Concurrent note creates
  interleaved whole-notebook delete+insert index rebuilds and
  could duplicate/lose link-index rows. Rebuilds now serialise
  on their own cross-loop lock (lock order mutation -> index,
  never reverse), which also covers the transform/rewrite
  callers.
- **Frontend intent keys.** Notebook create, source add, note
  add, from-chat and seed ride scoped intent keys, kept only
  while the outcome is unknown, rotated after a definitive
  answer (the shared draft-save helper now clears the key on
  success even if the panel closed); deduplicated answers say
  plainly it was already saved / already exists / already
  seeded. Touched JS parses (`node --check`).

## Evidence

- New file: 4 passed (isolated, `--scratch-dir /dev/shm/p45auto`).
  Pre-fix: 3 failed / 1 passed.
- Neighbours (isolated, same scratch): new + P44 + P41
  auto-agent + P3-28 notebook transforms **30 passed**; deep
  knowledge + batch4 memory + P3-18 structural notes
  **46 passed**; final re-run new + deep merge (extract/
  backlinks/rename) **11 passed**.
- Ruff: new test clean; `notebooks_routes.py` at base error
  count (46 = 46 — the two F841s my first cut introduced and
  a wrong-handler rename were caught and reverted before
  commit). `git diff --check` clean. `node --check` on
  notebooks.js.

## Honest leftovers

- The mutation/index locks are in-process only
  (single-process desktop shape); a second process on the
  same DB could still race URL dedupe/seed/extract/index rows
  (the durable claim remains the cross-process guard for
  same-intent twins).
- Source adds serialise on the mutation lock, including URL
  ingest fetch and default-transform spend, so a slow fetch/
  model delays other source adds/seeds/extracts in-process —
  correctness over parallelism on a low-volume path.
- Note update/rename, notebook update and source context-mode
  remain last-writer-wins field writes (no version/CAS);
  rename propagation racing a concurrent note create can
  still interleave outside the index lock.
- Next duplicate-row/spend siblings by audit (not claimed
  here): project create/import/task/member, artifact
  create/duplicate/from-data/regenerate/import, chat
  create/import/branch, diagram creates — all still plain
  POST creates with no idempotency key.
- A crash mid-run leaves the durable run row `running`; a
  same-key replay answers 409 (claim-holder-dies carried from
  P32+). A replay whose parent row was deleted after the
  original run answers 404 from the pre-claim ownership read,
  not the stored replay.
- Live legs unexercised (no keys/devices): a real provider
  default-transform run after a lost response, real-phone/
  laptop retest still Abhishek's.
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
  (P44).
