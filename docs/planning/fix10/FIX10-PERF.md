# FIX10 hunt — SPEED + RELIABILITY + DATA (worker C)

Branch `fix10-perf`, base `c4c26455` (FIX9 final), worktree
`~/workspace/sangam-fix10-perf`. Phases stopped, no new
features/tools/settings/routes/tables, counts unchanged 729/4/0,
no budget raised, no push, `.venv-linux` never staged. Parallel
fix10 hunts contended the shared VM, so SQL counts, byte counts
and race outcomes are the evidence; wall figures are not claimed.
Owner laptop/phone numbers are not claimed.

## Budget table (before → after)

| Measure | Before | After | Notes |
| --- | --- | --- | --- |
| First load | 453,363 B gz source (budget 455,000; 1,637 B headroom), 50 files | **446,037 B gz source (8,963 B headroom), 49 files** | `shared/surface.js` lazy: only needed when a non-chat tab mounts; dynamic import starts in parallel with the tab renderer and is awaited before render, so composition still precedes paint; load failure degrades to uncomposed surface |
| Dataset build (30 feedback + 30 workbench + foreign/empty cases) | ~3-4 SQL per rated reply/annotation (prompt query each, 2-3 ownership queries, run `db.get` each) | **≤20 SQL total** for the whole request in the regression test | window-function prompt batch (5-row window rule preserved), batched ownership (≤2 SQL), batched runs; case order/dedupe/correction rules unchanged |
| Chat fork tree (30-deep chain + branch) | one query per ancestor (29) + one per depth (~30), full `Chat` rows incl. summary/instructions | **2 recursive CTEs**, 7 node columns (+ auth/visible-chat) | visibility ends ancestor walk, path-guard cycles, 50/50 caps, level-by-level 500-node cap replicated exactly; corrupt timestamps parse tolerantly |
| Media sidecar claim race | two concurrent claims both succeeded, both audited, last writer owned | exactly one winner, one audit row, loser gets `None` | per-media `CrossLoopLock`, record re-read inside the lock; locks only created for existing sidecars |
| `.gitattributes` | `.webp`/`.ttf` (95 tracked files) left to binary sniffing, `.sh` unpinned, `.ps1` unpinned | webp/ttf/otf/pdf/zip/gz/mp3/wav/mp4/mov `binary`, `*.sh eol=lf`, `*.ps1 eol=crlf`, `*.svg eol=lf` | the CRLF phantom class that blocked the owner's Windows pull; `git check-attr` pinned in tests |
| json_store cross-process lock | `fcntl` only — silently absent on Windows (owner's laptop), CLI-vs-server lost-update race back | `msvcrt.locking` on Windows, `fcntl.flock` on Unix | fake-msvcrt regression test pins LK_LOCK/LK_UNLCK pairing |
| start.py `.env` handling | plain `write_text` truncated `.env` (MASTER_KEY + provider keys) before rewriting; cp1252 "ANSI" `.env` crashed launcher; torn requirements marker crashed launcher; shadowed empty `MASTER_KEY=` read as "key present" while dotenv reads empty | atomic tmp+fsync+replace preserving mode; cp1252 rescue transcoded to UTF-8 with values unchanged; torn marker = reinstall; last-assignment semantics (drop shadowing empties, keep real key; `export`/spaced shapes recognised) | failed atomic write leaves original + no tmp litter, pinned |
| Sidecar read | whole file however large; deeply-nested JSON raised `RecursionError` → 500 | 1 MiB cap, `RecursionError` reads as malformed | claim rollback read capped too |
| Event-loop file IO | automation file check read+decode ≤2 MB on loop per poll (stat-then-read TOCTOU unbounded); avatar `read_bytes` ≤2 MB per profile render + fsync write on loop; About read+parsed ~700 KB changelog and read doc files whole per request; `edit_file` read target whole unbounded on loop; `write_file` read+fsync on loop; workflow file_read/file_write (dedupe compare reads existing file whole) on loop | all off-loop (`asyncio.to_thread` / `FileResponse` streaming); automation read capped at limit+1; `edit_file` capped at 16 MiB with plain refusal; changelog parsed entries cached by (mtime_ns, size) | semantics unchanged except the edit cap refusal |

## Defects fixed (11 groups)

1. **First-load eager surface layer** (`tabs.js`): see budget table.
2. **`.gitattributes` gaps**: see budget table.
3. **json_store Windows lock** (`json_store.py`): `msvcrt` branch.
4. **start.py `.env` atomicity/encoding/shadowing** (`start.py`).
5. **start.py torn marker / missing requirements** (`start.py`):
   plain reinstall / plain error instead of tracebacks.
6. **Media claim race + unbounded sidecar** (`media_ownership.py`).
7. **Dataset-build N+1** (`distribution_routes.py`).
8. **Chat-tree N+1 + over-fetch** (`chat_depth_routes.py`).
9. **Automation file check on loop + TOCTOU** (`automations.py`).
10. **Avatar/About on loop** (`chat_perfection_routes.py`,
    `providers_routes.py`): `FileResponse`, changelog cache.
11. **Tool/workflow file IO on loop, edit unbounded**
    (`tools/builtin.py`, `workflows.py`).

## Audited, unchanged

- Startup import (`import backend.main` ~6.7 s cumulative under
  parallel-hunt contention): diffuse eager remainder as recorded
  in FIX7–FIX9; no safe single cut found, none claimed.
- `init_db` corrupt/disk-full/read-only/locked startup wording,
  `plain_db_error` storage classes, WAL + busy-timeout, upgrade
  column backfill: already handled in FIX3–FIX6, re-read and left.
- Polls/conditional-304: audited in FIX9, no duplicate found then;
  nothing new spotted in this hunt's scope.

## Tests

`tests/test_fix10_perf.py` — 16 tests, all passing isolated
(`/dev/shm/sangam-fix10c`): gitattributes attrs, first-load
exclusion + byte pin + await-before-render order, msvcrt lock
path, start.py cp1252/shadowed/export/generated key, atomic
write failure, torn marker, claim race single-winner, sidecar
bounds, automation file check, edit cap + roundtrips, workflow
file nodes, changelog cache, avatar roundtrip, dataset batching
(SQL count + foreign/empty-window exclusion), chat-tree CTE
(SQL count, ancestors/depths, invisible parent, cycle).
