# P25-EXTRACT-RAG — spaceless-script search, word count, structured shells (2026-12-15)

Branch `phase25/extract`, base `728c9ff1` (Phase 24 complete).
Counts 729/4/0 unchanged; language held (search/extraction
correctness for text already stored, not UI i18n); flagged
untouched; local only, no push/packaging/white-box, coordinator
merges. No route/tool/step/table/Alembic shape change; JS-shell
honesty kept (still no JS rendering claimed or faked). No external
code adapted (dictionary-free cluster n-grams, the standard
approach, extending the P24 CJK mechanism).

## Audit (probed in code before claiming a gap)

- **Thai keyword search did not exist** (the recorded P24
  leftover): a Thai sentence tokenised as one long run, so BM25
  scored it **0.0** for the word ปัญญาประดิษฐ์ inside it and
  query-term coverage was 0.0. Lao/Khmer/Myanmar were worse in a
  quieter way: their vowel/tone/subscript marks were not token
  continuations, so words fragmented and the marks were dropped
  entirely (Khmer សួស្តី → fragments with the subscript consonant
  gone) — distinct words collided, and the accidental fragment
  matches (Lao coverage 0.67) were luck, not search.
- **Memory FTS/keyword ladder was ASCII-only**: `_fts_query_terms`
  kept only `[a-z0-9]` runs, so Thai/CJK/accented/Devanagari
  queries served `([], "none")` from both rungs; and the FTS index
  held raw text, where unicode61 keeps one giant Thai token no
  word query can prefix-match.
- **A full Thai/CJK article was refused as "empty"**: extraction
  word count was `len(text.split())`, so a two-paragraph Thai
  article counted ~2 words and hit the empty/js_only refusal;
  the paywall and shell-warning thresholds misfired the same way.
- **Query rewrite made n-gram soup**: the corrective-retry rewrite
  joined expanded tokens, so a CJK (and now Thai) retry query was
  overlapping fragments whose embedding is worse than the phrase.
  Notebook structural seeding would likewise have seeded on a lone
  unigram syllable present in nearly every note.
- **Product/Event/JobPosting shells refused** (P24 leftover)
  despite publishing name/description/price/dates as JSON-LD.
- Chat/file/email search needed nothing: it is substring LIKE
  (trigram-narrowed for ASCII), already spaceless-safe — verified
  by reading, left untouched.

## What landed

- **Cluster n-gram tokenisation** (`hybrid_retrieval.tokenize`):
  Thai/Lao/Khmer/Myanmar/Yi runs emit grapheme-cluster trigrams,
  bigrams, then unigrams (most distinctive first for the
  `$contains` prefilter budget; every n-gram is a true substring
  of the run). Clusters pull in combining marks, preposed vowels,
  and Khmer coeng / Myanmar virama subscripts. Lao/Khmer/Myanmar/
  Tibetan marks join the token-continuation ranges so no sign is
  dropped. No dictionary segmenter is bundled or faked. Measured
  on a Thai fixture: phrase query ปัญญาประดิษฐ์ scored the exact
  document 14.38 vs 0.48 unrelated (was 0.0/0.0), coverage
  0.0 → 1.0; Lao/Khmer/Myanmar word queries likewise 0-or-luck →
  top-ranked with coverage 1.0. Trigrams were chosen over the CJK
  bigram shape by measurement: exact-phrase vs same-words-scattered
  discrimination 1.23× vs 1.09×, and unigrams keep one-syllable
  queries (น้ำ) findable. Spaced scripts, CJK bigrams, accent/ø
  folding and Devanagari are pinned unchanged by tests.
- **Memory ladder speaks the shared tokenizer**
  (`memory/fts_index`): query terms and indexed content are the
  hybrid tokenizer's output (accent-folded, spaceless n-grams as
  individual FTS tokens in the throwaway index only; stored text
  untouched). Thai query now serves `(['1'], 'fts')` where it
  served none; "soren cafe" finds "Søren café"; substring coverage
  counts folded-token or raw-substring hits, so "cafe" covers
  "café" and the token-boundary case ("ello-orld") still works.
  FTS injection safety kept (tokenizer output has no operator
  characters; quotes escaped again in the expression).
- **`count_words`** (hybrid_retrieval): spaced tokens count 1
  exactly as `len(split())` did; spaceless/CJK runs count ~1 word
  per 2 clusters/characters, Tibetan its tsheg syllables — an
  estimate, stated as such. Wired into every extraction threshold
  and word-count/reading-time output in `web_extract`. The Thai
  and CJK fixture articles now extract with sensible counts; a
  one-word Thai shell is still refused honestly.
- **`content_terms`** for query rewrite (knowledge route + RAG
  corrective retry): unexpanded folded terms, so the retry keeps
  the user's phrase; spaced-script rewrites byte-identical.
  Notebook structural seeds use maximal terms only.
- **Structured-data-first** adds Product (brand, price + currency
  and availability exactly as published), Event (start/end,
  location) and JobPosting (organisation, location incl. nested
  postal address, type, posted/apply-by); `@type` lists handled.
  Name alone still does not count as content.

## Evidence

- Failing-first: `tests/test_p25_extract_rag.py` (16 tests) —
  collection error on base (`count_words` missing) with every
  behaviour first demonstrated by direct probes (Thai BM25 0.0,
  Khmer subscript dropped, memory ladder `([], "none")`, Thai/CJK
  articles refused empty); after the batch 16 passed.
- Neighbours (isolated, `--cached-embeddings`, scratch
  `/dev/shm/p25-extract`): P17/P18/P20/P21/P22/P23/P24 extract-RAG
  + phase2 hybrid + rag + OPT-4 + P3-76 + SG-0651 + P3-67 +
  deep-knowledge + P25 (15 files): **315 passed**, 1 setup error
  (`database or disk is full` — /dev/shm was filled by other
  batches' scratch); that test rerun standalone with notebook +
  memory suites: **25 passed**, exit 0
  (`test-results/isolated-pytest-20261215-072719.log`).
- Tokenisation cost: 150,000 Thai chars → 306k tokens in 0.73 s.
- Ruff on touched core files: 3 pre-existing B905 findings only.

## Leftovers (honest)

- Still no dictionary segmenter: n-gram search can score a
  document that merely shares syllables (measured: scattered-words
  document scores > 0 but ranks below the exact phrase). Real
  segmentation needs a dictionary dependency — not taken.
- Spaceless runs inflate BM25 document lengths ~3× (CJK ~2× since
  P24): consistent within a call, scores not comparable to
  pre-P25 numbers; a mixed Thai+English chunk's English terms are
  somewhat length-diluted against a pure-English chunk.
- Tibetan searches by tsheg syllable tokens (no n-gram expansion);
  Javanese/Balinese and other historically spaceless scripts are
  not in the expansion set. `count_words` is an estimate, not
  segmentation.
- Structured-first still keeps visible text when a shell shows
  ≥50 words of teaser; Product aggregate offers render the low
  price only. Live leg unexercised (no live fetch in this batch).
