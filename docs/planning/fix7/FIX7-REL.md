# FIX7-REL — fix-and-perfect round 7, reliability hunt (2026-12-18)

Phases STOPPED. No new features/tools/functions/settings/routes,
counts 729/4/0, no push, no packaging, flagged items untouched,
language expansion held, no API keys. Branch `fix7-rel` from
`430d5649`, worktree `~/workspace/sangam-fix7-rel`. Every defect
reproduced failing-first in `tests/test_fix7_reliability.py`
(all 5 tests failed before the fixes). Focus: background jobs
stuck after a crash, startup failure modes, idempotency claims
that never expire, data-loss/orphan paths on failed writes.

## Defects fixed

1. **Media/crawl/automation rows stuck `running` forever after a
   crash.** Workflow/agent/crew/durable-task/backup runs already
   reconciled on startup (backup in FIX6); media jobs, crawl jobs
   and automation runs did not. A crash or closing Sangam mid-job
   left them `pending`/`running` permanently: media and crawl
   cancel only set an in-process flag a dead worker never
   consumes, media retry refuses a `running` job (409), and
   automation history kept claiming a run was still going — the
   user had no way to clear any of them. New
   `backend/job_recovery.reconcile_stale_jobs` runs in deferred
   startup beside the other crash reconciles and settles, by
   conditional update with plain words ("interrupted… Use Retry
   to run it again" / "pages already saved are kept" /
   automation `interrupted`): media `pending`/`running`, crawl
   `running`, automation-run `running` rows untouched for over
   6 h (the FIX6 backup window — a second Sangam process sharing
   the database must not falsely fail the first process's live
   job), or stamped implausibly far in the future / with a
   corrupt-missing stamp (never ages otherwise, the FIX6 lease
   lesson). Fresh rows, checkpoint-paused media jobs
   (`awaiting_approval` — waiting on the user, not a worker) and
   terminal rows are never touched; a job that finished meanwhile
   wins. A reconciled media job is retryable again.
2. **One unguarded deferred-startup step could kill all the
   rest.** Every deferred-startup step (MCP, run-trigger
   scheduler, each crash reconcile, calendar/watched-folder
   loops) was individually guarded best-effort — except the
   workflow-scheduler import/create. Its failure would have
   ended the whole background task, so no reconciles and no
   loops after it would ever run, silently. It is now guarded
   with the same named startup warning as its siblings.
3. **Idempotency claims that never expire.** Two shapes burned a
   client intent forever: (a) a `running` claim with no resource
   whose `created_at` was in the future (clock skew) or corrupt
   (unparseable stamp reads back as none) was never older than
   the 30 min stale window, so every same-key retry refused as
   "already started" forever — it now takes over like an aged
   claim, while a stamp minutes ahead still holds; (b) a
   `running` claim WITH a resource (crash during produce) was
   never pruned, unlike `done`/`failed` claims (7-day
   retention), and never taken over by design — so the intent
   stayed burned forever. Claims past the retention window now
   prune whatever their status (no run legitimately runs a
   week; the exactly-once window already ends at retention for
   completed claims). Inside retention, exactly-once is
   unchanged: a fresh running claim still refuses its twin.
4. **External artifact import orphaned its file on failure.**
   `POST /artifacts/import-external` wrote the stored file with
   plain `write_bytes` (tearable on disk-full) and, if extract /
   index / commit then failed, left the stored file — and any
   indexed chunks — behind with no row pointing at them: disk
   grew on every failed import and search could surface a file
   that does not exist. It now writes atomically
   (`atomic_write_bytes`) and cleans up the uncommitted file and
   chunks on any failure, the upload path's existing precedent.
   No row, no file, no chunks after a failed import.

## Verified already correct (deeper hunt, no change)

- Eval-suite and team-pipeline run rows are only written at
  completion / inside the producing transaction, so a crash
  cannot strand them in `running` — no reconcile needed there.
- Calendar-reminder and watched-folder loops catch per-tick
  failures and keep looping; workflow/run-trigger schedulers
  likewise (sleep-first, opt-in).
- File upload already cleans up its uncommitted file + chunks
  and answers disk-full plainly (507); exactly-once claim
  read-back, budget reservations and stale takeover for aged
  no-resource claims already held (P32 pins re-run green).
- Locked/busy writes, backup crash leftovers, automation lease
  future-heartbeat, import chunking (FIX5/FIX6) not re-touched.

## Tests

- `tests/test_fix7_reliability.py`: 5 tests, all failing before,
  passing after (stale/future media+crawl+automation rows
  reconciled with plain words, fresh/paused/terminal untouched,
  second pass settles 0, reconciled media job retryable 202;
  deferred startup wires job recovery + guards the workflow
  scheduler; future/corrupt-stamp claims take over, fresh claim
  still refuses; running-with-resource claim replays inside
  retention and prunes past it; failed external import leaves
  no file, no row, chunks deleted).
- Neighbours green: FIX5+FIX6+FIX7 reliability (28 passed),
  media jobs + programmable automations (15 passed), P32 claim
  store + P50 artifact/external subset (3 passed), deferred-
  startup production-order pin (1 passed). Isolated runner,
  scratch `/dev/shm/f7r`, `pytest` after `--`.

## Honest remaining

- The 6 h stale window is a judgement call (FIX6 backup
  precedent): a job orphaned by a crash an hour ago still shows
  `running` until the window passes and Sangam restarts (or a
  later startup reconciles it). Shortening it risks falsely
  failing a live job in a second process sharing the database.
- A running idempotency claim with a resource still refuses its
  twin until the 7-day retention prune — deliberate: the run it
  names may have spent, and exactly-once inside the window is
  the safer failure. The user can always start a fresh intent.
- Crawl resume still needs a saved frontier; a reconciled crawl
  with no frontier restarts from the seed (pages already saved
  are kept and recognised), it does not resume mid-frontier.
- Owner laptop/phone retest pending; no zero-defect claim.
