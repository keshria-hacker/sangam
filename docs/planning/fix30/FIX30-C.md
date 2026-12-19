# FIX30-C — speed/performance/memory (worker C)

Base `cdb3ad0f`, branch `fix30-c`, worktree `sangam-fix30-c`.
Phases stopped, no new features, no push/ZIP, no frontend change
(first-load pin untouched, budget 455,000 gz not raised).
8 defect groups, regression tests in
`tests/test_fix30_backend.py` (8 tests). Bench: seeded heavy rows,
same data before (stash) / after, median/min ms on the throttled
VM under parallel round-30 workers — relative only.

## Groups

1. **Event-trigger poll** (`workflows.py`): every 30 s tick hauled
   + JSON-parsed every event workflow's whole definition, and
   re-ran identical mailbox fingerprint queries per flow. SQL
   extracts trigger config + stored fingerprint (corrupt /
   non-object / nodes-not-a-list rows skipped untouched); full
   row fetched only when the fingerprint moved; fingerprint once
   per (kind, owner, file path) per tick.
   Bench 100 email flows x 60 KB definitions, unchanged:
   **319.1/280.2 ms -> 10.7/9.3 ms**.
2. **Recent workflow runs** (`workflows_routes.py`): Activity
   summaries hauled every run's `node_results_json` (outputs) plus
   its workflow's whole definition, duplicated per run, and
   parsed both. SQL extracts node ids (once per workflow) +
   per-node status/prompt; subgraph definitions fall back to full
   fetch + expansion; corrupt shapes degrade to an empty summary
   instead of crashing the feed. Summaries identical (duplicate
   node ids, blocked prompt pinned).
   Bench 50 runs x 300 KB definition + 200 KB results:
   **128.5/91.9 -> 11.5/11.0 ms**.
3. **Telling scans** (`telling.py`): ack-all, escalate scan and
   mark-spoken hydrated every pending telling whole (body
   included). Light columns; mark-spoken is one conditional
   UPDATE per chunk with RETURNING count; escalation fetches full
   rows for winners only (populate_existing past the claim).
   Bench 2,000 x 5 KB bodies: escalate not-due
   **140.3/105.8 -> 16.6/16.2 ms**; mark-spoken 500
   **82.8/31.5 -> 10.1/9.4 ms**; ack-all
   **236.0/127.6 -> 49.8/46.6 ms**.
4. **Calendar reminder tick** (`calendar_events.py`): hauled
   every candidate's description each minute. Light columns
   (occurrence dicts are internal to the tick).
   Bench 1,000 x 20 KB descriptions: **70.6/44.2 -> 64.4/21.3 ms**
   (median contended; min halved).
5. **Pixel tiles** (`pixel_rag.py`): vision message + response
   each base64-encoded every tile on the event loop. Encoded
   once, off-loop above 256 KB, reused for both; caption encode
   likewise. Isolated 8 x 1 MB tiles: **47.0/45.5 -> 29.5/28.4 ms**
   of encode work, and none of it on the loop in the real path.
6. **Agent version list** (`agents_routes.py`): hauled + parsed
   every snapshot (system prompt) for name/policy/skills, and the
   agent row whole for `config_version`. SQL multi-path extract
   (missing-vs-null `skill_names` preserved) + config_version
   only. Bench 200 x 60 KB snapshots: **70.1/29.2 -> 8.1/7.9 ms**.
7. **Workbench history list** (`prompt_ide_routes.py`): hauled +
   parsed every run's full results for an 80-char prompt head —
   a 5.04 MB payload. Light list (81-char head keeps the ellipsis
   decision exact, `results` omitted not emptied); detail route
   still returns the whole record.
   Bench 50 x 100 KB results: **95.6/33.6 -> 1.6/1.5 ms**,
   payload **5,040,010 -> 15,310 B**.
8. **Workflow version prune** (`workflows_routes.py`): every save
   hauled all 50 stored definitions to delete the tail one by
   one. Ids-only offset select + bulk delete, same cap semantics.
   Bench 50 x 60 KB: **10.4/9.0 -> 3.7/3.4 ms**.

## Verification

Isolated (`run_isolated_tests.py --cached-embeddings
--scratch-dir /dev/shm/s30c`):

- `test_fix30_backend.py`: **8 passed**.
- Neighbours: fix30 + fix29 backend + telling + pixel
  **56 passed**; calendar + prompt-ide + p12/p16/p27 auto-agent
  **58 passed**; phase3 workflows + agent depth + fix28 + fix27
  backend **28 passed**.
- Ruff clean on the new test file; touched modules carry
  pre-existing findings, unchanged in kind.
- No frontend change: first-load pin/budget untouched for seam.

## Honest remaining

- Crew run list still returns full `to_dict` (workers/diffs) and
  security/media job lists still carry their result payloads —
  shown contracts, not dropped without a UI decision (fix29 note
  stands).
- Calendar tick median is contention-bound here; the description
  haul is gone either way.
- Owner laptop/phone retest pending after a push he instructs;
  rounds 9-30 local only. 4 Partials stay Partial; wake word not
  shipped. No zero-defect claim.
