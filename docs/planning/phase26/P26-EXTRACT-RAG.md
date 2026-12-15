# P26-EXTRACT-RAG — search folding depth, sentence terminators, more shells, dedupe (2026-12-15)

Branch `phase26/extract`, base `7a962790` (Phase 25 complete).
Counts 729/4/0 unchanged; language held (search/extraction
correctness for text already stored, not UI i18n); flagged
untouched; local only, no push/packaging/white-box, coordinator
merges. No route/tool/step/table/Alembic shape change and no JS
change, so first-load stays 454,951 B gz (<455,000, 49 B
headroom untouched). SSRF/robots paths untouched (dedupe
canonicalisation never feeds the fetcher); JS-shell honesty kept
(still no JS rendering claimed or faked). No external code
adapted.

## Audit (probed in code before claiming a gap)

- **Search folding stopped at Latin-1-ish letters.** `_fold_token`
  only stripped diacritics when every character was < U+0250, so
  the plain query a user types scored BM25 **0.0** against:
  Vietnamese Tiếng Việt ("tieng viet"), Greek Αθήνα ("αθηνα",
  final sigma too), Russian Ёлка ("елка"), Arabic كِتَابٌ /
  كتــاب / أحمد ("كتاب" / "احمد"), Hebrew שָׁלוֹם ("שלום"),
  fullwidth Ｈｅｌｌｏ ("hello"), Turkish İstanbul ("istanbul" —
  casefold's combining dot broke the range check), Indic digits
  २०२६ ("2026"), Devanagari क़ानून / क्‍षत्रिय ("कानून" /
  "क्षत्रिय"). Coverage was likewise 0.0, and citation quote
  windows could not find the evidence word.
- **Identifiers, grouped numbers, contractions invisible.**
  `getUserById` tokenised as one token, so "user id" scored 0;
  `1,00,000` (Indian grouping) fragmented to 1/00/000, so
  "100000" scored 0; "dont" never matched "don't".
- **Javanese/Balinese fragmented** (the recorded P25 leftover):
  vowel signs were not token continuations, so ꦱꦸꦒꦼꦁ broke into
  fragments with signs dropped, and a Javanese paragraph counted
  as ~1 word.
- **Sentence splitting knew only `[.!?]` + space.** CJK
  。！？ and Hindi danda ।/॥ text was one giant "sentence" for
  sentence-mode chunking and citation quotes (best_quote returned
  the whole passage instead of the evidence sentence).
- **More JSON-LD shells refused** despite publishing content:
  Course, Book, VideoObject, Review, LocalBusiness/Restaurant
  and SoftwareApplication all raised `js_only`. FAQ
  `suggestedAnswer` was ignored. An AggregateOffer rendered only
  its low price as "the" price (499–899 read as 499 — a citation
  honesty bug). Recipe prep/cook times and yield were dropped.
  MathML with only `alttext` kept just the first symbol ("E" for
  E = mc^2); an aria-label-only link lost label and href.
- **Import dedupe leaked duplicates and collided.** Tracking
  parameters (utm_*, fbclid, gclid…), query reordering, dot
  segments (`/a/../guide`), percent-encoded unreserved characters
  (`%67uide`), bare-host vs `/`, and IDN vs punycode spellings
  each made a "new" document. Worse, a non-Latin path slugged to
  the bare host: `example.com/हिंदी` and `example.com/मराठी`
  shared the dedupe key `example.com.txt`, so the second import
  silently returned the first page.

## What landed

- **Wider `_fold_token`** (`hybrid_retrieval`, memoised — pure
  function, bounded cache): Latin Extended Additional
  (Vietnamese stacked tones) and Greek tonos strip to the base
  letter; final sigma folds to σ; Cyrillic ё→е (й stays distinct
  from и — it is its own letter); Hebrew niqqud and Arabic
  harakat/tatweel drop, alef/ya/ta-marbuta spelling variants
  fold; fullwidth ASCII and halfwidth katakana normalise;
  Turkish İ folds; every Nd digit (Devanagari, Arabic-Indic, …)
  folds to ASCII; Indic nukta and joiner spellings fold while
  vowel signs (कि ≠ का) and Thai/Lao/Khmer/Myanmar marks stay.
  Every probed pair above now scores > 0 with coverage 1.0.
- **Prefilter can spell the new folds** (`keyword_where_document`):
  Vietnamese/Greek/ё/İ accent-variant enumeration, fullwidth
  forms, Devanagari/Arabic-Indic digit forms, western + Indian
  comma-grouped number forms, and contraction-apostrophe forms
  ("dont" prefetches "don't"). Clause cap (320) unchanged.
- **Tokenisation depth**: camelCase identifiers emit their parts
  with the whole token kept (`getUserById` → getuserbyid + get/
  user/id; `HTTPServer` → http/server; exact-compound and
  snake_case/HTTP2 shapes pinned unchanged); comma-grouped
  numbers fold to plain digits (a spaced list and a year pair
  are not grouped numbers); contraction apostrophes join while
  elision (`l'homme`) keeps its searchable part. Query rewrite
  (`content_terms`) keeps whole identifiers — no part soup.
- **Javanese/Balinese spaceless search**: script ranges join the
  cluster n-gram expansion (pangkon/adeg-adeg pull their
  subscript in, like Khmer coeng); word queries score and cover
  1.0; `count_words` no longer calls a paragraph one word.
- **Sentence terminators**: CJK 。！？ split without a following
  space; danda ।/॥, Armenian ։, Ethiopic ።, Myanmar ။ and
  Khmer ។ split in spaced text. Abbreviation behaviour pinned
  unchanged. Sentence-mode chunking and best_quote now work on
  Hindi/CJK passages.
- **Structured-data-first** adds Course (provider, mode, dates),
  Book (author, publisher, ISBN, pages), VideoObject (duration
  as plain words, upload date, watch URL), Review (reviewed
  item, rating as published, reviewer, body), LocalBusiness and
  common subtypes (address, phone, hours, price range, cuisine)
  and SoftwareApplication (category, OS, version, offers).
  FAQ/QAPage fall back to `suggestedAnswer`; AggregateOffer and
  multi-offer prices render as honest ranges; recipe
  prep/cook/total times, yield and calories are kept (ISO-8601
  durations rendered as plain words, unparseable ones as
  published). Name alone still does not count as content.
- **MathML `alttext`** is used when no TeX annotation exists;
  **aria-label-only links** keep their label and href in both
  the Markdown and the links list.
- **Dedupe canonicalisation** (`ingest_url.normalize_url` /
  `slug_from_url`, dedupe only — fetching uses the URL as given):
  tracking parameters stripped (utm_* and a curated click-id
  list; `ref`/`id`/`page` kept — they change content), remaining
  query sorted, dot segments removed, percent-encoding
  normalised (%2F stays encoded — it is data), IDN hosts in
  punycode, trailing host dot dropped, bare host == `/`.
  Slugs: a tracking-only query no longer hashes (newsletter
  share dedupes with the plain URL); a non-Latin or
  underscore/plus path gets the disambiguating hash instead of
  colliding on the bare host. Plain short URLs keep the
  historical slug byte-for-byte (pinned).

## Evidence

- Failing-first: `tests/test_p26_extract_rag.py` (24 tests) —
  23 failed / 1 passed on base `7a962790` (every behaviour first
  demonstrated by direct probes above); after the batch
  **24 passed**.
- Neighbours (isolated, `--cached-embeddings`, scratch
  `/dev/shm/p26extract`): P17/P18/P20/P21/P22/P23/P24/P25
  extract-RAG + phase2 hybrid + rag + OPT-4 + P3-76 + SG-0651 +
  legacy RAG + P4-E2/G5 + deep-knowledge + P26 (18 files):
  **310 passed** (`isolated-pytest-20261215-095032.log`).
  Final-code re-run with memory/notebook/websearch/ingest
  neighbours added (12 files): 273 passed, 1 skipped, 1 failed —
  `test_saved_transform_run_without_model_is_503`, the documented
  mock-provider-leak artifact class (a canned mock reply leaked
  from an earlier file); that file standalone: **12 passed**
  (`isolated-pytest-20261215-095651.log`), exit 0.
- Tokenisation cost: repeated-vocabulary English/Vietnamese mix
  is faster than base (fold memoisation); Javanese 180k chars →
  240k cluster n-gram tokens in ~2.2 s (same mechanism/cost
  class as Thai since P25; a 2,000-char chunk is ~25 ms).
- Ruff on touched files: only pre-existing findings (3× B905 in
  hybrid_retrieval, 1× TRY300 in ingest_url — both present on
  base, verified against HEAD copies).

## Leftovers (honest)

- Prefilter cannot spell document forms that insert marks
  between letters (Arabic harakat, Hebrew niqqud) or stack two
  folded letters in one short word (được for "duoc" scores in
  BM25 but is not prefetched when another chunk matches
  literally). The empty-pool fallback and the vector side still
  cover those; a 2-char fragment window was rejected — it would
  flood the 500-chunk keyword pool.
- Arabic definite-article and other stemming (المدرسة vs مدرسه)
  is not folded — that is morphology, not spelling.
- Undeclared legacy encodings (Shift_JIS/EUC-KR/cp1256 with no
  charset anywhere) still decode as windows-1252, per WHATWG
  sniffing; a heuristic detector was not taken (misfire risk on
  real cp1252 pages). Declared/meta charsets already work.
- Structured-first still keeps visible text when a shell shows
  ≥50 words of teaser. Live leg unexercised (no live fetch in
  this batch). Tibetan still searches by tsheg syllable.
