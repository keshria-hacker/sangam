# FIX9 hunt — SPEED + RELIABILITY

Branch `fix9-speed`, base `8f867a1d` (FIX8 final), worktree
`~/workspace/sangam-fix9-speed`. Phases stopped, no new
features/tools/settings/routes/tables, counts unchanged 729/4/0,
no budget raised, no push, `.venv-linux` never staged. Parallel
fix9 hunts contended the shared VM (including transient
`/dev/shm` ENOSPC during isolated runs), so SQL counts, byte
counts and loop-starvation ticks are the evidence; wall figures
are not claimed. Owner laptop/phone numbers are not claimed.
No local Ollama in this VM, so no local-model TTFT is claimed.

## Budget table (before → after)

| Measure | Before | After | Notes |
| --- | --- | --- | --- |
| First load | 454,882 B gz source (budget 455,000; ~118 B headroom), 321,084 B gz wire, 52 files | **452,214 B gz source (2,786 B headroom), 319,206 B gz wire, 50 files** | opt-in stream-metrics lazy + dead tabs re-export removed; budget unchanged, pins not re-based (seam may) |
| Distribution package export (20+20+20+20 items) | **121 SQL** (db.get per id + 2 queries/notebook) | **7 SQL** | order, duplicates, per-notebook 200 cap, uniform 404 pinned |
| Agent knowledge context (25 sources) | ~47 SQL, full extracted text per file for a 2,000-char cap | **9 SQL**, substr-capped text in SQL | whitespace-heavy fallback keeps excerpts byte-identical |
| Poster file-layer resolution (40 layers) | **40 SQL**, sequential stat+read per layer | **1 SQL**, one threadpool read pass | first-bad-layer error order kept; read capped at 20 MB |
| Memory import project ownership (60 rows) | **61 SQL** | **2 SQL** | foreign project still lands personal |
| Undo retention prune (521 entries) | **47 SQL** (db.get full payload + delete per stale row) | **4 SQL** (one bulk DELETE) | just-added and in-flight `undoing` entries still survive |
| Gotify/notify retention | stale-id list unbounded in `IN (...)` (SQLite variable limit) | bulk DELETE over subquery | same retention semantics |
| Folder export zip (30 chats) | render+deflate on event loop, ticker 3 ticks | threadpool, ticker **34 ticks** | narrow columns; role filter in SQL |
| Skill bootstrap | subprocess (30 s timeout) on event loop, ticker **0** | threadpool, ticker ≥10 | script hash + temp cleanup also off-loop |
| Abandoned skill/bootstrap approvals | unbounded, never expire (300 created = 300 held, plus live gates) | cap **256** + 30 min TTL, eviction resolves gate denied | FIX8-recorded remainder; resumed expired = plain 404 |
| Design-system list | glob+read+parse every file on loop, no size bound (20 MB planted file loaded + returned) | threadpool, 16 MiB/file bound, oversize skipped as damaged | create/import/export/critique/transform also off-loop |
| Code-graph domains/export/orphans/diagnosis | recompute + re-serialise every request; FIX8 304 still paid ~200–380 ms compute; knowledge.js never sent ETag (domains ~7 MB re-shipped per open) | fingerprint-keyed canonical-byte cache (8 entries/32 MiB, single-flight); repeat = cache hit, 304 = 0 B; knowledge.js sends `X-Sangam-If-None-Match` and reuses parsed data on 304 | review NOT cached (live drift); changed fingerprint recomputes |
| json_store read | store file read whole however large | 32 MiB bound, oversize reads as corrupt (documented empty-store behaviour) | stores are small by design |
| Cold startup / import | `import backend.main` ~7.8 s wall under parallel-hunt contention (user 3.2 s) | not claimed | diffuse eager remainder as recorded in FIX7/FIX8; no startup change made |
| Polls | audited: telling/notifications/settings/models/chats/approvals/data-analysis/motion already conditional-304 + hidden-gated + in-flight-guarded | unchanged | no duplicate poll found |

## Defects fixed (12 groups)

### Speed
1. **First-load eager analytics** (`chat.js`, `tabs.js`):
   opt-in stream metrics (off by default) was statically
   imported by chat, and tabs re-exported `getFeatures` with
   no importers, dragging `shared/features.js` eager too —
   while app.js already lazy-loads analytics after start.
   Metrics now dynamic-import on first generation
   (best-effort, generation never waits); re-export removed.
   −2,668 B gz source, −1,878 B gz wire.
2. **Code-graph payload cache + frontend ETag**
   (`code_graph_routes.py`, `knowledge.js`): deterministic
   payloads cached as canonical bytes keyed by graph
   fingerprint (content hash per file) + params + warning;
   single-flight per key; bounded LRU. Knowledge view sends
   the ETag and reuses parsed data on 304 (account-scoped).
3. **Distribution export N+1** (`distribution_routes.py`):
   batched owner-scoped id lookups preserving order and
   duplicates; notebook notes/sources in one window-function
   query each, capped 200 per notebook in rowid (old scan)
   order.
4. **Agent knowledge N+1 + over-fetch**
   (`agents_routes.py`): batched by kind (≤9 SQL for 25
   sources), text substr-capped at 8,192 chars in SQL, exact
   full-read fallback only when whitespace could push the
   excerpt past the cap.
5. **Poster resolver N+1** (`posters_routes.py`): one lookup
   for all distinct file layers, one threadpool read pass,
   20 MB read cap (not just stat).
6. **Memory import ownership N+1** (`memory_routes.py`): one
   batched owned-projects query per import.
7. **Retention prunes** (`undo_journal.py`, `gotify.py`,
   `notify_channels.py`): bulk DELETE over subquery instead
   of per-row get/delete or unbounded IN lists.
8. **Folder export on the loop** (`chat_perfection_routes.py`):
   narrow columns, role filter in SQL, render+deflate in a
   threadpool.

### Reliability
9. **Skill bootstrap on the loop + abandoned approvals**
   (`skills_v2_routes.py`): bootstrap subprocess, script
   hash and temp-dir cleanup off-loop; pending skill-run and
   bootstrap approvals expire (30 min) and cap at 256,
   evicting oldest with the gate resolved denied so the
   live-gate registry cannot leak either.
10. **Design-system store** (`media_pipeline_routes.py`):
    list/create/import/export/critique/transform off-loop;
    stored files bounded at 16 MiB on read (create body tier
    is 8 MiB), oversize treated as damaged like corrupt JSON.
11. **json_store unbounded read** (`json_store.py`): 32 MiB
    bound; oversize reads as corrupt.
12. **Poster read race**: size was stat-checked then read
    whole; the read itself is now capped, and a file that
    vanishes mid-read is the plain layer 404, not a 500.

## Tests

New `tests/test_fix9_speed.py` (**13 tests**, 12 failed on
baseline as first written — the json_store test initially
passed on a sparse file and was strengthened to a valid
40 MB JSON, which failed — **13/13 pass after**; isolated
runner, scratch `/dev/shm/sangam-fix9speed`,
`--cached-embeddings`). Baseline SQL/ticker evidence:
distribution 121 SQL, poster 40, memory import 61, undo 47,
bootstrap ticker 0, pending approvals 300 held, design list
returned the 20 MB planted file, first-load included
stream_metrics. After: 7 / 1 / 2 / 4 SQL, folder ticker 34,
pending capped at 256, first-load 452,214 B gz.

Neighbours (same runner): fix9 + fix8-perf + opt8 + opt9 +
opt1-code-graph + deep-codegraph 95 passed / 1 ticker flake
under contention (design-list ticker, since strengthened and
green in the final run); distribution + p8-ext1 + poster
p10/p11/p12 + undo p48/p49 + gotify 86 passed; skills
batch5/deep + media-design batch11 + p26/p27 perf + memory +
agents 97 passed; fix9 + fix5/fix7 speed + p40/p43/p51 perf
pins 48 passed.
One existing pin updated in place preserving intent
(`test_opt8_frontend_perf.py`: tabs.js dropped from the
shared-getter caller list — its re-export had no importers).
JS `node --check` clean on touched frontend files; ruff
clean on the new test file (touched legacy files at
pre-existing counts). Full suite not run in this branch;
the seam run owns that number.

## For the coordinator (not edited here, per batch rule)

- Shape: **+1 test file**, +1 doc, 1 pin updated in place.
  No route/table/Alembic/tool/setting change. First-load
  452,214 B gz source / 319,206 B gz wire (budget 455,000
  unchanged) — pins at 454,950 / 321,250 still pass with
  more headroom; re-base at seam if desired.
- `_payload_cache` in `code_graph_routes.py` is keyed by
  graph fingerprint; a graph rebuilt with identical content
  but new mtimes misses once (fingerprint carries mtime).
- Pending-approval TTL/cap constants live in
  `skills_v2_routes.py` (`_PENDING_MAX`, `_PENDING_TTL_S`).

## Honest remaining

- **Cold startup** and first-chat lazy imports remain as
  recorded in FIX7/FIX8; no startup change claimed here.
  Cold local-model first reply is seconds-scale physics; no
  Ollama in this VM, owner retest is the proof.
- Code-graph **review** still recomputes per request (it
  reports live drift, so caching would hide changes); its
  304 now actually happens from the knowledge view.
  Export-from-knowledge still ships the full body (export
  wants the file; backend cache makes it cheap to produce).
- Poster export can still hold up to 100 layers × 20 MB in
  memory in the worst case (pre-existing per-layer cap; no
  total cap added — that would change legitimate exports).
- Agent knowledge batching fetches all attached sources
  (substr-bounded) even when the total budget fills early;
  bounded queries/bytes, not zero waste.
- Nothing here is claimed fixed on Abhishek's laptop/phone
  until a push he instructs and his retest. No zero-defect
  claim. The 4 Partials stay Partial: SG-0095, SG-0184,
  SG-0189, SG-0676.
