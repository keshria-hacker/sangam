# P40-AUTO-AGENT — distribution/fit exactly-once leftovers + automation/workflow create, AI-assist budget, cancel/race conditionals (Phase 40)

Branch `p40-auto`, base `a3f86896` (Phase 39 COMPLETE + late fixes).
Counts unchanged: 729 / 4 / 0. Language held, flagged decisions
untouched, no push/packaging. Shape change for the coordinator:
**none** — no new table (reuses P32 `run_idempotency_claims` via
the P38 `backend/single_call_once.py` helper, extended with
`run_create_once`), no new routes/tools/step types/settings, **no
Alembic migration**; one new test file (611 test files). Email
still has NO agent send tool (pinned); AI drafts still never save
or auto-activate (pinned); publish still needs the owner's explicit
click. This closes the P39-AUTO-AGENT leftovers named
"distribution publish/republish/package import (duplicate-row
paths)" and "fit ollama copy/create + HF download", plus the
same-shape automation siblings found by audit. Gateway/chat-stream
(their own shapes, P37) and knowledge ingest (job-shaped, dedupe
exists) were verified, not repeated.

Failing-first: `tests/test_p40_auto_agent.py` (9 tests;
7 failed / 2 passed pre-fix — the embed-revoke 409 and email-guard
pins already held).

## Findings fixed

- **Workflow AI-assist spent with no key and no budget.**
  Describe-it draft/edit/explain/debug called the model per retry
  and bypassed the global budget entirely. It now reserves the
  worst case before claiming (`workflow-ai-assist-<mode>` scopes);
  invalid mode and no-model refuse **pre-claim** (422/409, intent
  not burned — pinned), a corrupt cap refuses 429 with no spend
  (pinned), and a 4-way concurrent draft spends once (pinned).
  Draft repair (P27/P28/P31 weaker-model shapes) is unchanged and
  pinned through the claimed path; the result is still
  `saved: false, activated: false` and secret-scrubbed (a labelled
  secret echoed into a draft/explanation no longer rides back or
  into the stored replay).
- **Duplicate enabled schedules.** Automation create and workflow
  create had no key: a double-click or lost response created a
  second enabled automation/workflow firing (and spending) on the
  same schedule. Both claim one intent (`automation-create`,
  `workflow-create`); template instantiate and bundle import —
  the same duplicate-row shape, still paused/manual — claim too.
  Validation refuses pre-claim (pinned). Shown-once webhook
  token/secret ride the new `run_create_once` `shown_once` channel:
  merged into the winner's answer only, **never stored**, so a
  replay returns the original row with plain deduplicated words
  and no secret (pinned).
- **Distribution duplicate rows (P39 leftover).** Publish minted a
  second live public link per retry; republish rotated again and
  killed the link the first answer had just shown; embed create,
  package import and dataset build duplicated widgets/rows/
  datasets. All claim one intent; page/embed tokens are shown once
  to the winner and never stored (pinned — replay keeps the live
  link working). Missing source, bad origins and bad package
  refuse pre-claim (pinned); a package with nothing importable is a
  pre-effect refusal, intent released. Imported names are
  secret-scrubbed in the answer and stored replay (pinned).
- **Fit copy/create + HF cancel (P39 leftover).** Ollama copy/create
  overwrote the destination model per retry; both claim one intent
  (4-way concurrent copy pinned: one engine call), same-name and
  bad-parameter refusals are pre-claim, unreachable/404 are
  pre-effect (intent not burned). Engine error text is
  secret-scrubbed (a create system prompt echoed by Ollama no
  longer rides back; recorded-failure replay stays clean, pinned).
  HF download already deduped the active job; cancelling a
  **finished** download claimed `cancel_requested: true` on a
  success record — now a truthful no-op, and worker terminal
  transitions are conditional (`_hf_terminal`: only a
  still-downloading record settles, detail scrubbed). Pull records
  likewise never overwrite a terminal state and scrub detail.
- **Cancel/race conditional transitions.** Automation and workflow
  PUT were read-check-write: a toggle/edit/delete landing between
  read and write was silently overwritten (two workflow saves both
  snapshot+bumped the same version). Both are now one conditional
  UPDATE on the exact row read; the loser answers plain 409 and
  the version snapshot rolls back with it (pinned by racing-writer
  simulation). Republish rotation is conditional on the token hash
  read (a concurrent republish/revoke loses 409 instead of killing
  the winner's link); page/embed revoke and embed update are
  conditional on the exact hash + not-revoked, so a stale save
  cannot re-enable a revoked widget (pinned).
- **Frontend intent keys.** Every caller rides its module's
  existing intent helper, scoped to the exact submitted content,
  kept only while the outcome is unknown, rotated after a
  definitive answer: workflow create (manual, chat button, open
  AI draft), bundle import, template instantiate, AI-assist
  (describe + canvas edit/explain/debug), automation create,
  distribution publish/republish/embed/import/dataset-build, fit
  copy/create. Deduplicated answers say plainly that it already
  ran and the shown-once link/snippet/token is not re-shown.

## Evidence

- New file: 9 passed. Pre-fix: 7 failed / 2 passed.
- Neighbours (isolated, `--scratch-dir /dev/shm/s40auto`):
  new + P9 builder + P7-14 distribution + batch7 fit **51 passed**;
  P38 + P39 auto-agent + P7-10 automations + phase3 workflows +
  P27 auto-agent **66 passed** — 117 passed / 0 failed total.
  Final new-file rerun after import-order edits: 9 passed.
- Ruff: new test + `single_call_once.py` clean; touched route
  files at or below base error counts (workflows 65 = base,
  distribution 63 < 64, fit 36 = base, automations 18 = base).
  All touched JS parses (`node --check`). Arch check exit 0
  (111 route modules, 184 tables, 1,329 endpoint rows,
  611 test files).

## Honest leftovers

- Usage is unreported on the AI-assist path, so its reservation
  settles at zero: the budget gate bounds starts, spend does not
  accumulate into the global ledger (compare/eval/learn/P38/P39
  precedent).
- A replayed create cannot re-show its shown-once secret (by
  design — it is never stored): the owner republishes / creates a
  new widget / rotates from the row. The deduplicated words say so.
- Remaining no-key siblings by audit (not re-opened here):
  gateway/chat-stream paths (their own shapes, recorded P37);
  knowledge ingest-url/reindex (job-shaped, dedupe exists; crawl
  resume claimed in P39-PERF); annotate already upserts one row
  per message (a concurrent double-annotate can still race the
  upsert check — no spend, same values); run-trigger/integration
  create in automations UI (duplicate-row, webhook token shown
  once — same shape, next sibling); crew `save_workers`
  last-writer-wins (P38, needs a merge-rule design call).
- A crash mid-run leaves the durable run row `running`; a same-key
  replay answers 409 (claim-holder-dies carried from P32+).
- Live legs unexercised (no keys/devices): a real provider
  AI-assist replay after a lost response, a real Ollama copy/create
  replay, Windows laptop behaviour, real-phone/laptop retest still
  Abhishek's.
- Carried: cross-proposal snapshot version numbering not
  serialised (P36); event-trigger/scheduler cap refusals retry
  next poll/tick (P28); mutation-lock table growth (P20); a
  timed-out sync handler's thread may still apply its effect
  (P22); tool-result filters guard user-role content only (P25);
  lease-takeover schedule/check-state races (P29); a resumed
  sub-workflow child does not resume its parent (P28); account
  budget estimate-then-record by recorded decision (P31); learn
  `_complete` user_id threading (P37).
