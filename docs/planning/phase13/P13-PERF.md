# P13-PERF — History indexes + chat-search FTS (measured only)

Branch `p13-perf`, base `0e00e50c`. Counts unchanged: 729 / 4 / 0.
Language held, flagged decisions untouched, no push. Coordinator
consolidates RESUME. Machine shared with parallel batches, so CPU
medians are quoted, not wall times.

## Re-measurement on base HEAD (before)

Seeded SQLite: 5,000 chats, 60,000 messages (one 10,000-message
chat), ~60-word messages, 39 MB database.

| Surface | Measured | Prior claim |
|---|---|---|
| `import backend.main` CPU (3 runs) | 6.85 / 4.31 / 4.68 s (first run cold cache + parallel load) | ~4.3 s breadth-bound |
| Idle RSS after import | 145 MB, 1,260 modules | 145 MB |
| First-load text wire (gzip-9) | 447,330 B, budget <455,000 B | 447,330 B at Phase 12 close |
| Chat list SQL, 5,000 chats | 1.01 ms (SCAN + temp B-tree sort) | 1.98 ms in P12 |
| Chat search SQL, 60k msgs, no match / rare match | 53.7 / 90.7 ms (content LIKE scan) | 44.6 ms no-match in P12 |
| Long-history detail page, 10k-msg chat | 0.30 ms | 0.61–0.70 ms in P12 |
| History summary (count+group_concat), 10k msgs | 9.58 ms | 11.8–12.3 ms in P12 |

First-load top weights unchanged in shape: style.css 71,088 B gz,
chat.js 60,185 B, i18n_catalogue.js 33,970 B, markdown.js 31,510 B.
Cold start stays breadth-bound (importtime cumulative is dominated by
backend.api / FastAPI routing registration; no single lazy-import win
measured safe). Gateway latency not re-measured (no provider leg;
path untouched). BM25/recall unchanged since P12's ~1.9x.

## Decisions (delegated, recorded before landing)

1. **Land the two P12 measured-not-landed indexes.** P12 deferred
   them for migration cost (init_db upgrade path + Alembic revision +
   count pins). This batch pays that cost once, together with FTS:
   `ix_messages_chat_history` (chat_id, created_at) →
   (chat_id, created_at, id), and new `ix_chats_updated_id`
   (updated_at DESC, id). Existing databases upgrade in place at
   startup (`database.ensure_perf_indexes` inspects the old index
   shape and rebuilds it); Alembic revision `p13perf1a2b3` (62nd,
   head) mirrors it.
2. **Chat search FTS as trigram candidate filter + exact LIKE
   verification**, not the unicode61 token index P12 rejected for
   changing semantics. Trigram indexes every 3-character sequence, so
   a quoted-phrase MATCH is a substring candidate set; the clause
   then verifies candidates with the identical LIKE predicate, so
   results are byte-identical to the old icontains scan — including
   SQLite LIKE's ASCII-only case folding (FTS alone would also match
   `CAFÉ`→`café`; the LIKE check removes that difference). Terms
   under 3 characters, a missing index, or the kill switch keep the
   plain scan. This answers P12's "FTS changes semantics" objection
   by construction, pinned by an equivalence test over probe terms
   (wildcards, quotes, Hindi, accents, punctuation, short terms).
3. **Kill switch `SANGAM_CHAT_FTS=0`** (off/null/false/no): startup
   drops the derived FTS table + sync triggers and search uses LIKE;
   re-enabling rebuilds from `messages`. The index is derived data
   only. Honest cost, measured: seeded DB 39 MB → 107 MB and a
   one-time 3.9 s CPU backfill at 60k messages; per-message write
   amplification via triggers thereafter. That disk cost is why the
   switch exists and is documented, not hidden.
4. **i18n catalogue split: not landed, design stands.** It is not
   genuinely free (33,970 B gz eager; `setLang()` is a synchronous
   contract — welcome render and picker read `t()` immediately), and
   language work is held. The P12 design (per-language generated
   modules, stored/browser-language modulepreload, precomputed
   picker data, async apply on change) remains the plan when unheld.
   First load stays inside the <455,000 B budget without it.

## After (same seeded fixture)

| Surface | Before | After |
|---|---|---|
| Chat list, 5,000 chats | 1.01 ms | **0.14 ms** (index scan, no sort) |
| Detail page, 10k-msg chat | 0.30 ms | **0.11 ms** (covering index) |
| History summary, 10k msgs | 9.58 ms | **1.40 ms** (covering index) |
| Chat search no-match, 60k msgs | 53.7 ms | **2.19 ms** |
| Chat search rare match, 60k msgs | 90.7 ms | **2.60 ms** |
| Import CPU / idle RSS / first load | 4.31–4.68 s / 145 MB / 447,330 B | unchanged (no import or frontend change) |

## Implementation

- `models.py`: index definitions (history covering, chat-list).
- `database.py`: `ensure_perf_indexes(conn)` — old-index upgrade,
  chat-list index, FTS create/backfill/trigger sync, kill-switch
  drop, best-effort (FTS failure leaves LIKE search, never breaks
  startup; savepoint-isolated). Called from `init_db` and
  `reset_db` (drop_all removes triggers but not the derived table;
  ensure rebuilds it against the fresh messages table).
  `chat_fts_ready()` is true only after startup verified the table
  in this process, so the search clause never references a table
  whose existence was not confirmed.
- `api_routes/common.py`: `chat_text_matches` FTS leg (both callers —
  chat list search and knowledge search — share it).
- Alembic `p13perf1a2b3`; `tests/test_alembic_chain.py` fresh-DB
  builder now runs `ensure_perf_indexes`, so the equivalence test
  covers the FTS table/triggers/indexes genuinely. `migrations/
  env.py` excludes `messages_fts*` from autogenerate (derived index,
  not an ORM model — otherwise autogenerate would propose dropping
  it).
- ARCHITECTURE.md Alembic count/head updated (61 → 62).

## Tests

- New `tests/test_p13_perf.py` (6, failing-first on base): index
  shapes incl. DESC direction, old-index in-place upgrade +
  idempotence, FTS/LIKE equivalence over 14 probe terms, trigger
  insert/update/delete sync, kill-switch drop + fallback + rebuild,
  no-FTS-table LIKE fallback.
- Runs (isolated, `--cached-embeddings --scratch-dir
  /dev/shm/sangam-p13-perf`): p13+p12+alembic_chain **14 passed**;
  performance_cluster+p11_perf **34 passed**;
  p8_chat1+fin5_search+chat_behaviour **40 passed**; final
  p13+alembic_chain+fin5 re-run after the env.py/import tidy
  **12 passed**. One combined related run hit /dev/shm disk-full
  under parallel batches (22 "disk is full" errors); the split
  re-runs above supersede it, all green.

## Honest leftovers

- Cold start ~4.3 s CPU breadth-bound; next lever is lazy router
  registration (architecture change, not proven safe here).
- Trigram index disk cost (~1.7x message-content size) is real for
  weak laptops; kill switch documented. A smaller index would need
  the semantics change P12 rejected.
- i18n split design recorded, held with language work.
- Gateway/recall not re-measured (no provider leg; paths untouched
  since P12 measurements).
