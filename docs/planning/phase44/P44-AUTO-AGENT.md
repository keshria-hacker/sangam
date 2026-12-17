# P44-AUTO-AGENT — agent-create exactly-once + named races (Phase 44)

Branch `p44-auto`, base `55209769` (Phase 43 COMPLETE).
Counts unchanged: 729 / 4 / 0. Language held, flagged decisions
untouched, no push/packaging. Shape change for the coordinator:
**no new table/routes/tools/step types/settings, no Alembic
migration** (reuses P32 `run_idempotency_claims` via the P38
`backend/single_call_once.py` helper); one new test file
(637 test files); **OpenAPI hash moves** for the new
`idempotency_key` fields (agent create/update form, import,
duplicate optional body, diary, share) — paths/tables unchanged.
Email still has NO agent send tool (pinned); AI drafts still
never auto-activate (pinned). No model spend on these paths, so
no budget reservation (nothing to gate; a no-model path is never
cap-refused, and local/free models stay never cap-refused through
the helper). This closes the P40–P43 leftover named "Annotate
concurrent double-annotate upsert race and crew `save_workers`
last-writer-wins remain".

Failing-first: `tests/test_p44_auto_agent.py` (7 tests;
6 failed / 1 passed pre-fix — the email/draft guard pin already
held; the crew test reproduced the fallback clobbering a note
among 12 concurrent writers).

## Findings fixed

- **Agent create/import/duplicate/diary exactly-once.** Each
  duplicated rows (plus version snapshots / copied knowledge
  sources) per retry. All claim one intent (scopes carry the
  agent id where relevant; duplicate keeps working with no body).
  State refusals (bad approval policy, invalid bundle, bad diary
  kind, vanished agent) are pre-effect, so a refusal burns no
  intent and the same key then runs for real (pinned). Exact
  prompt/title/body ride `shown_once`; stored replays are
  secret-scrubbed (pinned with a labelled secret). Import still
  never enables MCP or sharing; a copy still never inherits
  either.
- **Share rotate exactly-once.** A rotate retry minted a fresh
  token, killing the link just shown. One claimed intent mints
  once; the share path rides `shown_once` (never stored, so a
  replay cannot re-show it and says it already ran) and the
  shown link stays live (pinned 4-way concurrent + replay).
- **Cross-intent agent races.** Knowledge-source attach raced
  its check-then-insert upsert into duplicate rows; import/
  duplicate name-suffix allocation could pick the same suffix;
  update/restore raced `config_version` onto the same version
  and lost snapshots; two share rotates could both show a link
  with only one live. One mutation lock serialises these
  critical sections with the read inside the lock (pinned:
  4-way attach = one row, 4 concurrent duplicates = 4 distinct
  names, 4 concurrent updates = versions 2,3,4,5 with 5
  snapshots). Attach also survives pre-guard duplicate rows
  (`first()`, not a crashing scalar).
- **Annotate race (named leftover).** Concurrent
  double-annotate both read "no row" and both inserted; the
  unique index then 500'd the loser and its rating was lost.
  The read-upsert-commit is one critical section (pinned 4-way
  concurrent = one row, all 201; re-annotate updates the same
  row). No unique-index migration needed — the index already
  existed; the lock stops writers reaching it.
- **Crew `save_workers` LWW (named leftover).** The P41 CAS
  merge still fell back to a plain write of a stale merge after
  its retries, clobbering writers who landed meanwhile
  (reproduced: 12 concurrent writers lost a review note).
  In-process writers now serialise per crew (refcounted lock
  table, so it cannot grow without bound), the CAS still guards
  a second process, and a merge that still keeps losing is
  dropped with a warning instead of overwriting newer state
  (pinned: all 12 notes + max tokens survive).
- **Cross-loop lock trap.** A plain `asyncio.Lock` deadlocked
  these paths under threaded test clients: a waiter parks on
  its own loop and the holder's release wakes a future on a
  loop that is not running it (found by the new concurrent
  tests hanging). New `CrossLoopLock` in `single_call_once.py`
  acquires a threading lock off-loop, parking only that thread;
  crew carries a local copy so it stays free of the
  FastAPI-importing helper.
- **Frontend intent keys.** Agent Hub create (form + 4-step
  builder), import, duplicate, diary and share ride scoped
  intent keys, kept only while the outcome is unknown, rotated
  after a definitive answer; deduplicated answers say plainly
  it already exists / the first link still works. Touched JS
  parses (`node --check`).

## Evidence

- New file: 7 passed (isolated, `--scratch-dir /dev/shm/p44auto`).
  Pre-fix: 6 failed / 1 passed.
- Neighbours (isolated, same scratch): new + P43 + P42
  auto-agent + agents **31 passed**; P8 agent depth 1+2 +
  P7-14 distribution **14 passed**; P41 crew-merge test + P41
  auto-agent + P3-16 crew mode **23 passed**.
- Ruff: new test + `single_call_once.py` clean; touched files
  at base error counts (agents 93=93, distribution 63=63 after
  moving the new import to the absolute-import line, crew 3=3 —
  existing style). `git diff --check` clean. `node --check` on
  hub.js.

## Honest leftovers

- The mutation/annotate/crew locks are in-process only
  (single-process desktop shape); a second process on the same
  DB could still race attach/version/share/annotate rows (the
  durable claim and the annotate unique index / crew CAS remain
  the cross-process guards; a cross-process annotate loser can
  still 500 on the index).
- Pre-guard duplicate knowledge-source/annotation rows are
  survived, not collapsed (dataset build dedupes annotations
  by message); no silent deletion of user rows.
- Crew synthesis is still last-writer-wins per rerun (P43
  recorded leftover); `_save_crew_fields` remains a plain
  field write for status-style fields.
- Next duplicate-row/spend siblings by audit (not claimed
  here): notebook create/source/note/saved-transform/
  save-as-note creates and the best-effort default-transform
  model spend inside source add (source-row dedupe exists for
  URLs only); other plain creates outside the agent surface.
- A crash mid-run leaves the durable run row `running`; a
  same-key replay answers 409 (claim-holder-dies carried from
  P32+). A replay whose parent row was deleted after the
  original run answers 404 from the pre-claim ownership read,
  not the stored replay.
- Live legs unexercised (no keys/devices): a real provider
  agent run after a lost response, real-phone/laptop retest
  still Abhishek's.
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
