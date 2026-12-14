# P23-RAG-EXTRACT — multi-accent search, persisted resume, JS-shell honesty (2026-12-14)

Branch `phase23/rag`, base `cfbe1150`. Counts 729/4/0 verified from
FEATURE_TRACEABILITY.json, unchanged; language held (search
correctness for text already in the knowledge base, not UI i18n);
flagged untouched; local only, no push/packaging/white-box,
coordinator merges. Closes both P22-RAG-EXTRACT leftovers that can
be closed without JS rendering (two-accent keyword misses,
panel-local resume cursor) plus two gaps probing showed next to
them. SSRF/robots/entity refusal untouched; no route/tool/step/
table/Alembic shape change.

## Audit (probed in code before claiming a gap)

- **Two-accent prefilter miss (P22 leftover)**: the keyword
  `$contains` prefilter enumerated one-accent variants, so
  "resume" never prefetched a chunk whose only occurrence is
  "résumé" when another chunk matched literally. Mixed-case words
  had the same hole twice over: "github" never prefetched
  "GitHub", and even typing "GitHub" exactly missed, because raw
  query tokens were case-folded before their variants were built.
  Decomposed accents (e + combining acute) also failed the fold's
  Latin range check, so BM25 tokenised them unfolded.
- **Citation quote could cut its own evidence**: `best_quote`
  windowed a long sentence by searching the folded query term in
  merely lowercased text; "resume" was not found inside "résumé",
  so the quote truncated to the first 500 chars.
- **Resume cursor panel-local (P22 leftover)**: stopping a
  search-index refresh kept the cursor only in the open Files
  panel; closing the tab (or the browser) mid-refresh lost it,
  and the failed-files list with it.
- **JS shell presented as the whole page**: extraction refused a
  JavaScript-only page only below 10 readable words. A shell with
  10–149 words of teaser/chrome text and an empty app mount
  container extracted "successfully" with no warning that the
  main content was never in the served page; a shell with fewer
  than three scripts was reported as merely "empty".

## What landed

- **Fragment prefilter clauses** (`hybrid_retrieval`): for a Latin
  term with at least two accentable letters, a window of the term
  holding at most one accentable letter is added as `$contains`
  clauses — plain, that letter's accented forms, lower/UPPER
  (Capitalised when the window starts the term), and one interior
  capital of the plain window. However many accents the document
  form carries outside the window (résumé, RÉSUMÉ), and with a
  camelCase interior capital (GitHub contains "tHub", iPhone
  contains "Pho"), one clause is a substring of it. Fragments are
  added before the one-accent enumeration so the 320-clause cap
  cannot starve a later term's cover; a term with no fragment
  window (naive) keeps the P22 one-accent cover (naïve). Raw query
  tokens now ride along as typed, casing included. `_fold_token`
  NFC-normalises first, so decomposed accents fold like composed
  ones. The same clause builder serves RAG and memory recall.
- **Folded quote window**: `best_quote` searches the
  accent-folded sentence with an origin map, so the verbatim
  quote windows around "résumé" for query "resume" (composed or
  decomposed) instead of truncating the evidence away.
- **Persisted reindex resume** (Files "Search index" panel): the
  cursor and failed list are checkpointed to browser storage
  after every batch (and per file during Retry failed), keyed by
  the settings cache key so the state is scoped to this server +
  account — another account on the same browser never inherits a
  cursor that would silently skip their earlier files. On the
  next visit the panel restores it (field-by-field validation,
  capped lists), says "A refresh was paused after N files", and
  offers Resume / Retry failed. Finishing clears the saved
  state; starting a fresh refresh replaces it. A retry that
  fails mid-list now keeps the current file in the list (it
  previously sliced by failure count, which could drop it).
- **JS-shell honesty** (`web_extract`): strong shell signals only
  — an empty mount container (`root`/`app`/`__next`/`__nuxt` id
  or `data-reactroot`, still empty in the served HTML) or a
  `<noscript>` JavaScript notice, with at least one script. Below
  10 words that is now `js_only` even with a single script;
  at 10–149 words extraction succeeds but warns the page appears
  to load its main content with JavaScript, which Sangam does
  not run, so the text may be incomplete. A short real page with
  an analytics script, and a server-rendered page whose mount
  container is filled, are not warned about. No JS rendering is
  claimed or faked.

Neighbour pin updated where the contract deliberately changed:
`test_stab4` zero-match fallback fixture now uses a casing the
prefilter still does not cover (`gItHuB`), since GitHub-style
single interior capitals are prefetched directly.

## Evidence

- Failing-first: `tests/test_p23_rag_extract.py` 7 tests, 6
  failed + 1 guard passed on base; after the batch 7 passed.
- Neighbours (isolated, `--cached-embeddings`): P22+P23+STAB-4 =
  27 passed; P21+P20+P17+P18 extract = 66 passed; rag + phase2
  hybrid + OPT-4 + P8-MEM-1 + legacy RAG = 110 passed; SG-0651 +
  P3-76 deep extraction + first-load budget = 26 passed;
  P23+STAB-4+P21 rerun after the ruff refactor = 39 passed.
  (Without `--cached-embeddings` the P22 API test fails in the
  isolated scratch because the embedding model cannot download —
  environment artifact, green with the cached archive.)
- Frontend modules 155/155 parse+link, slop 0 FAIL/1 WARN,
  `node --check` clean; ruff on touched backend+tests = 3
  pre-existing B905, same as base. First-load 454,972 B gz
  (<455,000; files.js is lazy-loaded). No browser probe in this
  batch (coordinator's release pass covers it); no live network.

## Leftovers (honest)

- A term with no fragment window whose document form carries two
  accents (náïvé for "naive"), or several interior capitals
  (gItHuB), still relies on the vector side / empty-pool
  fallback. Fragment clauses widen the keyword pool slightly
  (≥3-char substrings); the 500 pool cap and BM25 filtering bound
  the cost, but a fragment matching very many chunks in a huge
  index could crowd the pool — same class as a common term today.
- A JS shell with ≥150 words of server-rendered teaser text gets
  no incompleteness warning (threshold chosen to avoid warning
  on real articles); extraction still has no JS rendering.
- Resume state is per browser (localStorage), not per device: a
  refresh paused on one machine does not offer Resume on
  another, though "Refresh files that need it" still picks up
  the remainder there.
- Live leg unexercised (no live fetch, no real-browser panel
  probe in this batch).
