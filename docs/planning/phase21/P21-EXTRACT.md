# P21-EXTRACT — extraction / knowledge / search depth (2026-12-14)

Branch `phase21/extract`, base `fd52bdd6`. Counts 729/4/0 verified
from FEATURE_TRACEABILITY.json, unchanged; language held (this is
search correctness for text already in the knowledge base, not UI
i18n); flagged untouched; local only, no push/packaging/white-box,
coordinator merges. Extends P17/P18/P20-EXTRACT (credit A129
extended; no new reference names). SSRF/robots/entity refusal
untouched; no route/tool/step shape change.

## Audit (probed in code before claiming a gap)

- **Chunking data loss (the big one)**: the default paragraph
  chunker kept only the first ~2,000 chars of any oversized
  paragraph plus an overlap slice — the rest never reached the
  index, so search/RAG could not find it. An oversized paragraph
  after a small one was stuffed whole into one giant chunk.
  Separator mode silently dropped units past 5,000. Sentence mode
  split on "Dr."/"Prof."; heading mode split on `#` comments
  inside code fences. All fixed: boundary-aware oversized splits
  (sentence/word cuts, word-snapped overlap, abbreviation-safe),
  tail-carry overlap when no whole paragraph fits, no silent cap.
- **ASCII-only BM25**: tokenisation was `[a-z0-9]+`, so "café"
  became "caf" and Devanagari/CJK text tokenised to nothing —
  keyword search and the coverage grade were blind to it. Now
  Unicode tokens with combining marks kept inside the word,
  Latin diacritics folded ("cafe" finds "café"), non-Latin
  scripts untouched. Duplicate candidates in one RRF ranking no
  longer earn fusion score twice; citation quotes longer than
  the cap window around the evidence term instead of truncating
  it away (still verbatim substrings).
- **HTML5 omitted end tags**: `<p>one<p>two`, `<li>a<li>b`,
  `<tr><td>a<td>b`, `<dt>/<dd>` collapsed (glued paragraphs,
  one-item lists, one-cell tables). The DOM parser now implies
  end tags with scope barriers. `<details>` summaries,
  `<abbr title>` expansions, `<time datetime>` and blockquote
  `cite` attribution survive; a cell holding only a nested table
  carries its text instead of reading empty.
- **Import honesty**: URL slugs ignored the query string and
  truncated long paths, so `?id=1` and `?id=2` deduped into
  whichever page was saved first — those now carry a short hash
  of the normalised URL (plain URLs keep the historical slug).
  `index_document` failure (-1) was reported as `chunks_indexed`
  with a success note on both ingest-url and extract-save; both
  now report `indexed: false`, count 0, and a plain note, and a
  truncated extraction says so in the save note.
- **Search at scale**: `/knowledge/search` limited before
  ranking/filtering — an exact filename match alphabetically
  past the first page never appeared, and tag/type/linked
  filters applied after the limit could return nothing while
  matches existed. Documents/chats now rank by label score in
  SQL before limiting; filtered searches scan a 500-candidate
  pool and cap after filtering. Fuzzy matches merge in when
  exact results underfill the limit instead of only when there
  are none.

## Evidence

- Failing-first: `tests/test_p21_extract.py` 18 tests, all 18
  failed on base; after the batch 18 passed.
- Neighbours: P17+P18+P20 extract + FIN-5 + P8-MEM-1 = 76 passed
  (with the new file); rag + document + phase2-remainder = 207
  passed; memory + P15-PERF + OPT-4 + P12-PERF = 37 passed.
  (One combined run hit /dev/shm disk-full artifacts — 45
  failures all Errno 28 / chroma bindings — rerun in sections
  green; no single combined claim.)
- Ruff on touched files: 141 findings vs 144 on base (all
  pre-existing classes; new complexity noqa in house style).
- No live network; local fixtures only.

## Leftovers (honest)

- No JS rendering (unchanged honest error); iframe embeds still
  dropped; embedded app-state JSON still not mined.
- Keyword prefilter `$contains` uses folded terms, so a document
  whose only occurrence is accented ("café" for query "cafe")
  relies on the existing empty-pool fallback or the vector side.
- SQL label ranking uses SQLite ASCII `lower()`; the final
  Python sort is exact, so ordering within the fetched pool is
  right, but a non-ASCII exact match could still sit beyond a
  small limit in a huge library.
- Already-indexed documents keep their old chunks until
  reindexed — the chunking fix applies on next index/reindex,
  it does not silently rewrite the existing index.
- Live leg unexercised (no live fetch in this batch).
