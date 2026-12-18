# FIX6-REL — fix-and-perfect round 6, reliability hunt (2026-12-18)

Phases STOPPED. No new features/tools/functions/settings, counts
729/4/0, no push, no packaging, flagged items untouched, language
expansion held, no API keys. Branch `fix6-rel` from `1b8391d9`,
worktree `~/workspace/sangam-fix6-rel`. Every defect reproduced
failing-first in `tests/test_fix6_reliability.py` (all 8 tests
failed before the fixes). Focus: DB/concurrency, locked writes,
upgraded-DB, backup/restore, import/export, automation leases,
crash recovery, data-loss paths. Telling retention was fixed in
FIX5-REL and is not re-touched here (Jarvis-batch overlap avoided).

## Defects fixed

1. **ToolPermission had no DB unique constraint (FIX5 leftover).**
   Duplicate (user, tool) rows were only made harmless in code
   (reserve + collapse + safest-first resolution); the database
   itself still allowed them. Now `ix_tool_permissions_user_tool_unique`
   on (user_id, tool) in the model, with safest-first dedupe on
   BOTH upgrade paths before the index is built:
   - live startup: `database._dedupe_tool_permissions` runs in
     `init_db` before `create_all` (building the index over
     duplicates would otherwise fail startup), and again inside
     `ensure_perf_indexes` for partial/skipped-create_all DBs;
   - Alembic revision `f6rel1a2b3c4` (74 revisions, single head;
     ARCHITECTURE/runbook/drift pins updated) carries the same
     dedupe SQL for Alembic-managed databases.
   Dedupe keeps, per (user, tool): safest choice
   (deny > ask > allow > junk), then newest `updated_at` (NULL
   stamp loses), then largest id. An upgrade can never keep an
   allow over a deny and never dies on history it must rewrite.
   Writers keep the FIX5 reserve+collapse; safest-first read
   resolution stays as the guard for a pre-upgrade/partial DB
   (the FIX5 duplicate test now seeds the legacy shape explicitly).
2. **Very large foreign chat import held one write transaction.**
   The whole file (up to 32 MiB, thousands of conversations)
   flushed into a single transaction: every other writer hit the
   8 s busy timeout and plain-503'd for the import's duration, and
   a locked/disk failure near the end lost everything AND burned
   the idempotency intent, so a same-key retry replayed the
   recorded failure instead of resuming. Import now commits per
   conversation (chat + messages + audit atomic per chunk, lock
   released between chunks). A storage failure answers plain
   progress — "N of M conversations from this file are saved; …
   import the same file again — conversations already saved are
   recognised and skipped" — as a `PreEffectRefusal`, releasing
   the intent; fingerprint dedupe makes the retry resume, never
   duplicate. The atomic paths get the same plain treatment:
   single Sangam transcript and project snapshot import convert a
   storage failure to "nothing was saved, import the same file
   again" with the intent released (project message insert also
   chunked to 500-row statements inside its one transaction).
3. **Backup crash leftovers accumulated forever.** A half-written
   backup folder had no manifest, so retention pruning ignored it
   forever (disk grew); the manifest write itself could tear; one
   un-deletable stale folder (locked file, vanished mid-scan) sank
   the whole prune and reported the successful new backup as
   failed; and a `BackupRun` left `running` by a crash lied
   forever (workflow/agent/crew runs already reconciled, backups
   did not). Backups now build in a `.partial` folder, write the
   manifest atomically (tmp + replace), and rename to the final
   name only when complete. Pruning reclaims `.partial` folders
   stale over 24 h (younger ones may be a live backup in another
   process), and per-folder prune failures are skipped for the
   next prune, never sinking the backup. `reconcile_stale_backup_runs`
   (6 h stale window, conditional per-row update, plain words)
   runs in deferred startup beside the other crash reconciles.
4. **Automation lease with a future heartbeat blocked forever.**
   A corrupt/clock-skewed `running_since` far in the future was
   never older than the 180 s TTL, so every run was refused as
   "already running" permanently. A heartbeat more than one TTL
   in the future is now claimable; a holder minutes ahead still
   holds (its renewals land inside the window), and a fresh lease
   still refuses a second holder.

## Verified already correct (deeper hunt, no change)

- Locked/busy writes: 8 s bounded wait + plain 503 + `Retry-After`
  (FIX5), whole-transaction rollback, nothing half-saved; startup
  storage failures get plain named recovery and never move data.
- Calendar import (5 MB cap, UID dedupe update-in-place), life
  import (5,000 cap, content dedupe, writes flush only at commit),
  memory import (1,000 cap, per-row store writes): retry-safe and
  lock-hold bounded; no chunking needed.
- Chat export streams with `yield_per` under WAL; backup snapshot
  uses the SQLite online-backup API read-only and restore
  verification hash/integrity/row-count checks the folder.
- Telling retention/dedupe (FIX5), night cap reserve (FIX5),
  workflow/agent/crew/durable-task crash reconciles.

## Tests

- `tests/test_fix6_reliability.py`: 8 tests, all failing before,
  passing after (fresh-DB unique index; upgraded old-shape DB
  dedupes safest-first + gains index + idempotent second startup;
  Alembic upgrade from previous head with duplicates; foreign
  import locked after first chunk — plain 1-of-2 progress, saved
  conversation survives, same-file retry resumes without
  duplicating; backup leaves no partial, stale partial pruned,
  fresh partial kept; prune failure does not sink a verified
  backup; stale running BackupRun reconciled, fresh/done
  untouched; future-heartbeat lease claimable, fresh lease still
  refuses).
- Neighbours green: Alembic chain + FIX5 reliability (one FIX5
  test updated to seed the legacy duplicate shape), backup ops +
  foreign import + FIX5 duplicate pin (21 passed), permission
  matrix + export/import cluster (29 passed). Isolated runner,
  scratch `/dev/shm/f6rel`.

## Honest remaining

- A single huge conversation (one transcript, or one foreign
  conversation with very many messages) is still one atomic
  chunk: its lock hold is bounded by insert speed, not split —
  splitting it would leave a partial chat visible, which is worse.
  Project snapshot import likewise stays atomic by design.
- Import progress refusals carry no `Retry-After` header (the
  exactly-once helper has no per-refusal header channel); the
  plain words say to wait a few seconds.
- Backup stale windows are judgement calls: a `.partial` younger
  than 24 h and a `running` row younger than 6 h are left alone,
  so crash leftovers can linger that long before reclaim/reconcile.
- A lease holder whose heartbeat stops renewing (locked DB) can
  still be taken over after the TTL while it runs; the heartbeat
  loss is logged, execution is not cancelled mid-side-effect.
- Owner laptop/phone retest pending; no zero-defect claim.
