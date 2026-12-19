# FIX24-SPEED — speed / performance / memory (worker)

Base `68d456d0` (fix23 seam), branch `fix24-speed`, worktree
`sangam-fix24-speed`. Phases stopped, no new features, no push/ZIP.
Owner-confirmed speed + mobile protected: no composer/chat-path
change, no CSS/JS change. First-load pin unchanged 451,573 B gz,
budget 455,000 B gz.

## Defect groups (6)

Seeded probes on the throttled VM (parallel workers, so timings are
relative; counts exact), semantics pinned by
`tests/test_fix24_speed.py` plus equivalence fuzzing against the
base implementation (tokenize/coverage/best_quote over 156+
query/text pairs, rerank/hybrid_rank row-for-row, graph rewrite
5,000 random strings vs the old regex).

1. **`_prepare` re-sorted 507 acronym expansions per tokenize.**
   Every `tokenize` ran `_prepare` three times (raw terms,
   compounds, space compounds), each re-sorting the 507-entry
   acronym table and re-splitting every expansion's first word.
   The table is now sorted once at import (same stable
   longest-phrase-first order, first word precomputed), the three
   passes share one preparation (gates still read the original
   text), and `_variant_group` — pure in (raw, term), called per
   token occurrence across a whole retrieval pool — is a bounded
   8,192-entry LRU returning frozenset (the `_fold_token`
   precedent). Tokenize query **0.61 → 0.11 ms**, sentence
   **2.38 → 0.49 ms** median.
2. **`best_quote` rebuilt the query side of coverage per
   sentence.** Each sentence re-tokenized the query and rebuilt
   its compounds/variant groups/phrase canonicals (seven
   `_prepare` passes per sentence): 50 sentences **~226 ms**.
   Coverage is split into `_coverage_query` (once) +
   `_coverage_of` (per text), `best_quote` prepares once and stops
   at full coverage (ties keep the first sentence, so the winner
   is final). After: 50 sentences **~9.3 ms**. Empty-query and
   stopwords-only behaviour pinned identical.
3. **`hybrid_rank` tokenized the pool twice and cited every
   candidate.** BM25 tokenized every keyword chunk, rerank
   tokenized the fused chunks (same texts) again, and
   `make_citation`/`best_quote` ran for every fused candidate
   before the caller sliced top_k. When the caller supplies no
   tokenizations, the keyword pool is tokenized once and shared
   (reuse verified against the fused row's exact text, so a
   duplicate key with different text never borrows tokens;
   vector-only rows tokenize in rerank as before; a
   stopwords-only query still tokenizes nothing). Citations are
   built after the sort, only for the first `top_k` rows via
   `rerank(citation_limit=…)`; direct rerank callers still get
   citations on every row. 100 candidates top-5
   **~9.79 → ~4.02 s** under parallel load. Honest limit: tokenize
   itself remains the dominant RAG cost on large pools (the
   acronym substring gates alone are 1,014 scans per `_prepare`);
   a token-set gate was prototyped and rejected because it
   changes behaviour in contrived substring cases.
4. **Graph-canvas subgraph rewrite was quadratic on unclosed
   placeholders.** `re.sub(r"\{\{[^}]*\}\}", …)` backtracked over
   user-pasted workflow definitions: `"{{" × 8,000` (16 KB)
   **~389 ms**, ×16,000 ~1.4 s. A linear scanner matches the same
   tokens (first `}` after `{{` must be doubled; a single `}`
   means no token starting at or before it can close, so scanning
   resumes after it). After: 16 KB **~0.05 ms**, fuzz-identical
   spans/output.
5. **`json_store` lock registry grew for the process life.** One
   RLock + resolved-path string per distinct store path ever
   touched (20,000 seeded paths retained 20,000 locks). The
   registry is now a `WeakValueDictionary`: callers hold the lock
   for the whole critical section, so concurrent writers for one
   path still share one object (registry lock still serialises
   get-or-create); once the last holder drops it the entry
   evaporates. After seeding 20,000: **0 retained**.
6. **Static serving resolved + stat'ed repeatedly per asset.**
   `static_file_response` resolved the frontend root on every
   request and paid `is_file()` + `stat()` (+ a second `stat()`
   on the binary path), and rebuilt the If-None-Match set twice.
   The resolved root is cached keyed by the configured path
   (repointing `FRONTEND_DIR` is picked up; candidate resolution
   and traversal checks unchanged — a symlink retarget of the
   same path mid-process is the one case seen later than before),
   one `stat` answers existence/regular-file/ETag/gzip fields,
   and the ETag set is parsed once. `js/app.js` gzip response
   **0.168 → 0.136 ms** median.

Profiled and left alone, honestly: most other caches/registries
were already bounded in earlier rounds (steering, blind runs,
debate jobs, panes/machines, payload locks, session affinity,
quota telemetry, font/engine caches — verified in code).
Full-payload list endpoints and analytics folds remain as recorded
in fix22/fix23 (payload-contract / measured-slower-SQL reasons).
First-load eager JS graph untouched (UI workers' territory, pin
protected).

## Tests

- `tests/test_fix24_speed.py` 6 passed — isolated
  `--cached-embeddings --scratch-dir /dev/shm/s24sp`. Covers the
  first-load pin (451,573 ≤ 455,000), tokenize/coverage/best_quote
  semantics, hybrid citations-only-for-returned-rows + direct
  rerank unchanged + stopwords-only query, graph rewrite fuzz vs
  old regex + linearity, json_store lock sharing/retention/
  exclusion, static 200/304/weak-ETag/404/traversal/SPA/NUL.
- Neighbours isolated: fix24 + fix23-speed + p7-15 graph canvas +
  opt9 json-store race + p9 perf + p43 extract-rag **56 passed**
  (`--scratch-dir /dev/shm/s24sp2`).
- Ruff: touched files 6 = below base 7; test file clean.

## Honest remaining

- Owner laptop/phone retest pending after a push he instructs;
  rounds 9–24 local only. No zero-defect claim.
- Cold local-model first reply still seconds-scale; composer
  two-row breadth unchanged (UI workers).
- Tokenize remains heavy on large RAG pools (group 3 limit);
  artifact content search still scans current-version text
  (fix23 note stands).
- 4 Partials stay Partial; wake word not shipped.
