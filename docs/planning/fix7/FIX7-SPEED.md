# FIX7-SPEED — N+1 lists, single-read note search, tab prefetch

Branch `fix7-speed`, base `430d5649` (FIX6 seam). Phases stopped,
no new features/tools/settings/routes/tables, counts unchanged
729/4/0, no budget raised, no push. Parallel fix7 batches
contended the shared VM heavily (load 5–12.6 during this batch,
one VM restart mid-run), so wall figures are labelled noisy;
SQL statement counts, CPU time (process_time) and byte counts
are the evidence. Owner-laptop numbers are not claimed.
Local model: own Ollama on :11439, `qwen2.5:0.5b`.

## Budget table (before → after)

| Measure | Before | After | Notes |
| --- | --- | --- | --- |
| Watched-folders list, 20 folders × 5 files | **22 SQL** (list + COUNT per folder + auth), median 89 ms wall contended | **3 SQL** (auth + list + one GROUP BY), median 70 ms wall contended | counts/order/fields identical, 0-file folder counts 0 |
| Life notify-due, 100 due, repeat call | **102 SQL** (dedup SELECT per reminder), median 218 ms wall contended | **3 SQL** (auth + due list + one IN lookup), median 83 ms wall contended | dedup scope unchanged (global dedup_key); first call 4 SQL incl. insert |
| Knowledge search note lane, 200 notes ~5 KB each | each note read **3×** synchronously on the event loop; CPU median **24.3 ms** miss / 10.3 ms hit-20 | **1 read** per note, match checked before frontmatter parse, run via `asyncio.to_thread`; CPU median **8.3 ms** miss (**−66%**) / **3.2 ms** hit (**−69%**) | old vs new results byte-equal on the seeded corpus (miss and hit); undecodable note now degrades to replacement chars instead of raising from the strict full read |
| Notification reconcile (manual button, whole history) | full `WorkflowRun` rows (node_results_json included) + 2 queries per run, 2 per automation | narrow columns (id/workflow/user/status/error) + batched chunked IN lookups (existing keys, workflow names, noted/run automation ids distinct) | backfilled/skipped counts and re-run no-op pinned by test |
| Tab open (picker → feature) | module fetch+parse after click (workflows hub 119,356 B raw, agents hub 125,532 B raw) | hover/focus dwell in the picker prefetches the lazy module (`prefetchFeature`, deduped by renderer cache, `saveData`-guarded, failure leaves cache clean for click retry); renderer not called early | first-load cost +465 B gz source (below) |
| First load | 449,413 B gz source by this batch's walk (recorded milestone 449,361; 52 B method delta), budget 455,000 | **449,878 B gz source** (+465 prefetch), headroom 5,122; FIX5 wire test green (≤319,500) | no budget raised |
| Cold start `import backend.main` | cumulative 3.089 s importtime, wall 10–16 s at load 9–12 | unchanged this round | 102/111 route modules already lazy; eager remainder (chat_stream/chats/settings/notifications/features + 188-table mapping + FastAPI/pydantic) is diffuse — no safe cut found that does not move cost onto first chat or fight parallel batches |
| Chat TTFT, mock provider | warm first byte 21–65 ms, total ~100 ms (load ~5) | no change claimed (after-probe 26–158 ms at load 12.6) | first-ever chat in-process still pays lazy imports (~3.9 s here contended; background warm covers the real app) |
| Chat TTFT, local qwen2.5:0.5b "hi" ctx4096 raw Ollama | cold **21.57 s** (load 17.61 s + prompt eval 3.59 s), warm **1.42–1.60 s** (prompt eval ~1.3 s) at load 7.6 | unchanged; mitigations already shipped (startup preload, keep-alive 30 m, re-warm, plain progress) | quiet record stands (P51 warm 0.09 s raw / Sangam 0.11–0.48 s); absolute numbers here are contention-inflated, not owner-laptop claims |
| Polling bytes | telling/approvals/settings/runs/teams/data/motion polls already conditional-304 + hidden-gated + single-flight where hot | audited, no change | ops strip (15 s) values change every poll (CPU%), ETag would never hit — left alone honestly |
| Mobile/boot requests | settings conditional, models+chat-list parallel `Promise.all`, catalogue cached (FIX6) | audited, no duplicate found; prefetch skips data-saver | — |

## Fixes

1. **Watched-folders GROUP BY** (`knowledge_routes.py`): one
   grouped count for all sources.
2. **Life notify-due IN lookup** (`life_routes.py`): one dedup
   query for up to 100 due reminders.
3. **Note search single-read** (`memory/markdown_notes.py`
   `search_memory_notes` + route `asyncio.to_thread`): order,
   title fallback, field merging, tag/type filter and limit
   semantics preserved; event loop no longer blocks on note IO.
4. **Reconcile batching** (`notifications.py`): narrow columns,
   chunked (500) IN lookups under SQLite's variable limit.
5. **Tab picker prefetch** (`features.js`/`tabs.js`):
   pointerover/focusin delegation warms the feature module.
6. **Stale FIX5 pin**: `loadProvidersAndModels(force = false)`
   signature — pin updated, behaviour was intact.

## Tests

New `tests/test_fix7_speed.py` (**6 tests**): watched list counts
+ statement bound; notify-due dedup + statement bound + repeat
no-op; note search semantics (order/tags/filter/limit/undecodable);
threadpool pin; reconcile counts + no-op rerun + statement bound;
prefetch pins. Isolated (`run_isolated_tests.py`, scratch
`/dev/shm/f7p`): fix7 **6 passed**; neighbours fix5+fix6+
scheduled-notifications+fix7 **27 passed / 1 stale-pin failure**
(pin then fixed and re-proven with life+misc neighbours,
27 passed); kb-sync **14 passed** with `--cached-embeddings`
(without it, 7 embedding-download environment failures, not
code). `node --check` clean on
both touched JS files; ruff clean on the new test file (touched
legacy files at pre-existing counts).

## For the coordinator (not edited here, per batch rule)

- Shape: **+1 test file** (717 → 718 top-level), +1 doc. No
  route/table/Alembic/tool/setting change. First-load source
  449,878 B gz by this walk (+465); wire needs milestone
  re-measure.
- The FIX5 stale pin is fixed in this branch; if another batch
  fixed it too, either copy wins.
- Note search: an undecodable note previously raised (500 on
  `types=note` search); now it degrades like the listing always
  did. A note deleted mid-scan is skipped instead of matching
  on its listed title.

## Honest remaining slow spots

- **Startup import ~3.1 s cumulative here** (contended): diffuse
  remainder as tabled. Deferring chat_stream's rag/response-
  intelligence imports would move ~250 ms onto first chat and
  fight the parallel chat batch — not done.
- **First-load floor**: style.css 90,113 B gz + chat.js 74,016 +
  message_view 33,844 + markdown 32,143 dominate; splitting them
  is screens/chat-batch territory with CLS/behaviour risk.
  HTML indentation strip measured only ~651 B gz served saving
  with inline-whitespace/CLS risk — skipped.
- **Cold local-model first reply is seconds-scale** physics when
  no warm trigger preceded it; owner retest is the proof.
- **Telling stale-source resolution** still does a `db.get` per
  pending reminder/calendar telling on the collect path
  (`telling.py`); pending rows are usually few and that file is
  the Jarvis batch's area — candidate for a later round.
- **Chat detail/list 304s still serialise server-side to hash**
  (FIX4 record stands).
