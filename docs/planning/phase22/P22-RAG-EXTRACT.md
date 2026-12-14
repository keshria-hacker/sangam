# P22-RAG-EXTRACT — safe, honest, resumable RAG reindex (2026-12-14)

Branch `phase22/rag`, base `807fb3b5`. Counts 729/4/0 verified from
FEATURE_TRACEABILITY.json, unchanged; language held (search
correctness for text already in the knowledge base, not UI i18n);
flagged untouched; local only, no push/packaging/white-box,
coordinator merges. Closes the P21-EXTRACT leftover "existing index
keeps old chunks until reindex" plus its folded-prefilter and
ASCII-SQL-`lower()` leftovers. No new route/tool/step/table/Alembic
shape (same two routes, wider parameters/response).

## Audit (probed in code before claiming a gap)

- **Reindex could delete search data**: `index_document` deleted a
  file's old chunks *before* adding the new ones, so any
  embedding/store failure mid-reindex left the file with no chunks
  at all — search silently lost the document. Proven failing-first
  with a fake collection.
- **No staleness signal, no UI**: nothing stamped which chunker
  produced a chunk, `kb-status` could not say which files still
  carried pre-P21 chunks, and no frontend surface called either
  endpoint — the refresh path was invisible to the user.
- **Silent cap, wrong settings**: `POST /knowledge/reindex`
  processed at most 200 files in unspecified database order (the
  rest unreachable, no progress/cancel/resume), hardcoded
  500/100 paragraph chunking instead of the user's own chunk
  size/overlap/mode/separator settings (ingest uses 300/50 by
  default), and left stale chunks searchable for files whose
  extracted text is now empty.
- **Accent gaps (P21 leftovers)**: the keyword `$contains`
  prefilter used folded terms, so a chunk whose only occurrence
  is "café" was never prefetched for "cafe" when another chunk
  matched literally; knowledge/file/chat/email search predicates
  relied on SQLite LIKE, which folds ASCII case only, so "CAFÉ"
  could not find "café.txt".

## What landed

- **Safe swap** (`rag.index_document` + `embeddings.upsert_embedded`):
  read existing chunk ids first (failure aborts before mutating),
  upsert new chunks over the same ids, then delete only ids the
  new chunking no longer produces. Failed upsert keeps old chunks;
  failed stale-cleanup returns -1 with new chunks in place and is
  idempotently retryable. Every chunk (text + element) is stamped
  `chunker_version` (`CHUNKER_VERSION = 2`; unstamped = pre-fix).
- **Staleness visibility**: `rag.chunk_index_summary()` (same
  generation+count-guarded cache; `list_chunk_file_ids` wraps it)
  reports per-file counts plus the outdated set. `kb-status` adds
  `outdated_files`/`outdated`/`unindexed_count`/`chunker_version`,
  and no longer calls a text-less file "unindexed".
- **Resumable reindex**: stable id order, `limit`/`after` cursor
  batches with `total`/`remaining`/`next_after`/`done`,
  `only_outdated` (outdated or text-but-no-chunks), chunk
  parameters from the user's own settings via
  `_ingest_chunk_params` unless `mode`/`separator` override, and
  no-text files have stale chunks cleared with `cleared` stated.
  Default call shape stays compatible (one call, up to 200).
- **Files UI**: a "Search index" panel in the Files workspace —
  plain-language status (files / searchable / entries / older
  split / not searchable yet), "Refresh files that need it (N)",
  "Refresh all files", progress bar, Stop between batches,
  Resume from the kept cursor after stop or a failed request,
  Retry failed files; failures state that old entries are kept.
- **Accent depth**: prefilter clause adds raw query tokens and
  one-accent variants of the first 8 terms (clause capped at
  320); search predicates OR common case forms for non-ASCII
  terms and skip FTS narrowing there; knowledge search widens
  its candidate pool for non-ASCII queries and caps after the
  exact Python score.

Neighbour pins updated where the contract deliberately changed:
`test_rag.py` add→upsert mechanism, `test_stab4` clause-size cap,
`test_p13/p14/p15` LIKE oracles (variant union), `test_p16`
kb-status seam (`chunk_index_summary`).

## Evidence

- Failing-first: `tests/test_p22_rag_extract.py` 6 tests, all 6
  failed on base; after the batch 6 passed.
- Neighbours (isolated, sections): P21+P20 extract + hybrid +
  OPT-4 + STAB-4 = 73 passed / 2 clause-pin failures (pins
  updated, rerun green); STAB-4 + rag + P17 + P3-25 = 115 passed;
  P8-MEM-1 + legacy orphan/RAG + P3-38 + P4-G5 = 50 passed;
  P13+P14+P15 perf = 17 passed; P16 kb-status test passed.
- Frontend modules 155/155 parse+link, slop 0 FAIL/1 WARN,
  `node --check` clean; ruff on touched backend+new test 156 vs
  160 on base (no new findings). No browser probe in this batch
  (coordinator's release pass covers it); no live network.

## Leftovers (honest)

- Two-accent words (résumé) still miss the keyword prefilter for
  an unaccented query unless the query itself is accented; the
  vector side and empty-pool fallback still cover many cases.
- Mixed-case occurrences beyond common case forms (cAfÉ) remain
  the documented residual for LIKE search, same class as before.
- Resume state lives in the open Files panel; closing the tab
  mid-refresh loses the cursor (files already refreshed stay
  refreshed, and "files that need it" picks up the remainder).
- `index_document` with empty text still returns 0 without
  clearing (unchanged caller contract); the reindex route is the
  path that clears stale chunks for emptied files.
- No JS rendering for extraction (unchanged); live leg
  unexercised.
