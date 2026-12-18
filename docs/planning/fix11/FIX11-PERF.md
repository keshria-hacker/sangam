# FIX11 hunt — SPEED + RELIABILITY (worker C)

Branch `fix11-perf`, base `a5f4c3d7` (FIX10 final), worktree
`~/workspace/sangam-fix11-perf`. Phases stopped, no new
features/tools/settings/routes/tables, counts unchanged 729/4/0,
no budget raised, no push, `.venv-linux` never staged. Parallel
fix11 hunts contended the shared VM and filled `/dev/shm` more
than once, so SQL counts, byte counts, thread identity and race
outcomes are the evidence; wall figures are not claimed. Owner
laptop/phone numbers are not claimed.

## Budget table (before → after)

| Measure | Before | After | Notes |
| --- | --- | --- | --- |
| First load | 447,214 B gz source (budget 455,000), 49 files | **446,033 B gz source (8,967 B headroom), 48 files** | `shared/downloads.js` lazy: only the Download code/CSV buttons use it; dynamic import on click |
| Team monitor poll (5 s) | per specialist: same 50-run scan (full rows incl. `steps_json`) + override `db.get` + full model-catalogue rebuild; coordinator +2 more | **one light-column 50-run scan + one override read + one catalogue build** (≤4 SQL in regression test) | latest-per-agent, override, default-model and coordinator-total semantics unchanged |
| Crew monitor (20 workers) | 20 catalogue rebuilds + `db.get` per worker, no conditional handling | **1 catalogue build, 1 batched run read, ETag/304** on re-poll | team-monitor conditional pattern; foreign run rows still filtered |
| Media-job execution | pipeline stages, TTS/audiobook spans, transcribe, image gen, ffmpeg frame inventory/summary, fetch/storyboard/local-edit, motion persist and reference-image read all synchronous **on the event loop** — chat/polls froze for the job's duration | all in worker threads (`asyncio.to_thread`); cancel checks between stages/spans and partial-result-on-failure preserved | thread-identity regression tests for pipeline/TTS/fetch; other branches same pattern |
| Media cancel race | flag added after executor settled lingered in `_CANCELLED_MEDIA_JOBS` forever, one leak per lost race | endpoint clears stale flags and re-reads after flagging; terminal answer is an honest 409 | |
| Data-analysis run | `parse_csv` + every `run_steps` compute step on the loop; crash left the run `running` forever (1 s poll never ends, no recovery) | parse off-loop; generator advanced one event per thread hop (stepwise persistence unchanged); stale `running` runs settle `failed` in `reconcile_stale_jobs` with plain rerun wording | same 6 h stale window + conditional settle as media/crawl/automation |
| Data-analysis lists | every dataset's full `csv_text` (≤1 MB each) and every run's `spec_json` loaded just to list | light-column selects; payload shape unchanged | SQL text pinned in tests |
| Memory entity linking (every append) | ALL entities loaded (full rows) for known names, then ~4 queries per extracted entity — **61 SQL for 10 names**; `entities_for_memory` one `db.get` per link | names-only known pool (same last-seen order), one exact/lower/alias resolution pass, one link read — **≤8 SQL**; read side 2 SQL | resolution order exact → case-insensitive → alias preserved |
| CalDAV sync (30 linked events) | `db.get` per link in pull, remote-delete and tombstone passes + O(events × links) push lookup | one chunked preload of linked events + dict lookups everywhere (≤8 SQL in regression test) | conflict/empty-REPORT/tombstone semantics unchanged |
| Watched-folder delete (30 files) | `db.get` (loading `extracted_text`) + 2 ORM deletes per file (~90 SQL) | id-only read + chunked bulk deletes (≤6 SQL, no `extracted_text`) | sync paths also preload records once (`_uploaded_records`) for changed/removed files |
| Media sidecar serve path | `load_media_attachment` read sidecars whole, unbounded (claim path was capped in FIX10, serve/chat was not); deeply-nested JSON could raise `RecursionError` | 1 MiB capped read, `RecursionError` reads as malformed | |
| Media save disk-full | data file written, then sidecar; a disk-full/read-only sidecar write orphaned the data file invisibly, one leak per failed save | orphan unlinked on sidecar failure, original error re-raised | |
| Claim-lock registry | one lock per media id ever claimed, kept forever | refcounted, forgotten when idle (race-safe across loops) | FIX10 single-winner claim semantics unchanged |
| Undo file restore | whole current file `read_text` + re-encode on the loop, however large it had grown | streaming newline-normalised hash in a worker thread; CRLF-converted files still match their journaled write; non-UTF-8 still refuses | |
| `list_files` tool | glob + per-entry stat on the loop (`**/*` froze chat for the walk) | sync body in a worker thread; caps/errors unchanged | |
| Code-graph registries | `_BUILD_STATE`/`_BUILD_THREADS`/`_ASYNC_BUILD_LOCKS` grew one entry per root ever queried, forever | build records pruned to 32 (oldest finished first, building never evicted); async locks forgotten when idle | evicted root reads idle/ready-from-cache as before |

## Defects fixed (13 groups)

1. **Team monitor N+1** (`team_mailbox.py`): batched scan/overrides/catalogue.
2. **Crew monitor N+1 + no 304** (`team_mailbox.py`, `team_mailbox_routes.py`).
3. **Media executor on the loop** (`media_jobs_routes.py`): all sync kinds off-loop.
4. **Media cancel-flag leak** (`media_jobs_routes.py`).
5. **Data-analysis on the loop + crash-stuck runs** (`data_analysis_routes.py`, `job_recovery.py`).
6. **Data-analysis list over-fetch** (`data_analysis_routes.py`).
7. **Entity linking/read N+1** (`memory/entities.py`).
8. **CalDAV per-link reads + quadratic push** (`caldav_sync.py`).
9. **Watched-folder per-file reads/deletes** (`kb_sync.py`).
10. **Sidecar unbounded read + disk-full orphan** (`media_store.py`).
11. **Claim-lock registry growth** (`media_ownership.py`).
12. **Undo restore unbounded read on loop; list_files on loop**
    (`undo_journal.py`, `tools/builtin.py`).
13. **Code-graph registry growth; first-load downloads**
    (`code_graph.py`, `frontend/js/shared/markdown.js`).

## Audited, unchanged

- Startup import / lifespan: deferred startup, background router
  warm and lazy-route preload already in place (FIX7–FIX10);
  no safe single cut found, none claimed.
- Polls/conditional-304: team/settings/notifications/runs/media/
  data-analysis already conditional; crew monitor was the gap.
- `init_db` corrupt/disk-full/read-only wording, `plain_db_error`
  storage classes, WAL + busy-timeout: already handled FIX3–FIX6.
- Other registries (blind runs, debate jobs, sessions, pulls,
  idempotency, browser, machines, payload locks): already capped
  or idle-forgotten; re-read and left.
- Crash-stuck rows: workflow/agent/crew/durable/backup/media/
  crawl/automation/night already reconciled; data-analysis was
  the gap. Team-pipeline rows are written only at finish (no
  stuck `running` row exists to settle).

## Tests

`tests/test_fix11_perf.py` — 15 tests: team/crew monitor batching
(SQL + catalogue-call counts, crew 304), media off-loop thread
identity + cancel-flag leak, data-analysis off-loop/stuck/list
columns, entity batching (61 → ≤8 SQL), CalDAV batching,
watched-folder bulk delete, sidecar cap + orphan cleanup,
claim-lock forget, undo streaming, list_files off-loop,
code-graph bounds, first-load exclusion + byte pin. All 15
failed on base `a5f4c3d7` (assertion failures; seed FK fixes
aside) and pass after. Related suites re-run isolated in three
chunks (parallel hunts repeatedly filled `/dev/shm`; the clean
runs are the evidence): fix11 + team mailbox + cancel endpoints
+ data analysis 52 passed; memory upgrade + kb sync + undo
journal 38 passed; code-graph off-loop + FIX10 perf + CalDAV
deferred + media jobs 34 passed — 124 passed, 0 failed.
