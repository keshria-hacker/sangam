# P27-EXTRACT-RAG — marked-script prefilter closed, more shells, decoding/dedupe honesty (2026-12-15)

Branch `p27-extract`, base `3f3b5b2d` (Phase 26 complete).
Counts 729/4/0 unchanged; language held (search/extraction
correctness for text already stored, not UI i18n); flagged
untouched; local only, no push/packaging/white-box, coordinator
merges. No route/tool/step/table/Alembic shape change and no JS
change, so first-load is untouched. SSRF/robots paths untouched
(dedupe canonicalisation never feeds the fetcher); JS-shell
honesty kept (still no JS rendering claimed or faked). No
external code adapted.

## Audit (probed in code before claiming a gap)

- **The Phase 26 leftover, confirmed**: the `$contains` prefilter
  cannot spell document forms that insert marks between letters.
  Unmarked query كتاب / שלום / कानून scored BM25 > 0 against
  كِتَابٌ / שָׁלוֹם / क़ानून but the chunk was never prefetched
  when any other chunk matched literally (the empty-pool
  fallback only rescues the all-marked case). Same for tatweel
  كتــاب, alef/ta-marbuta spellings أحمد/المدرسة, Indic ZWJ
  क्‍षत्रिय, and the other P26 leftover, two-folded-letter words
  with no fragment window (được for "duoc", náïvé for "naive").
- **Folds that did not exist at all** (BM25 0 both ways): Hebrew
  final forms שלום/שלומ; Persian/Arabic codepoint variants
  کتاب/كتاب (ک/ی vs ك/ي); Arabic presentation forms ﻛﺘﺎﺏ/ﷲ
  from old PDFs; Persian ZWNJ spellings می‌خواهم/میخواهم; a soft
  hyphen / zero-width space / word joiner inside a Latin word
  (hel­lo, PDF extraction) split it in two; circled and
  subscript digits ①/CO₂ never folded. Plain Vietnamese horn
  letters ơ/ư were missing from the prefilter variant table.
- **More JSON-LD shells refused** despite publishing content:
  NewsArticle, Person, Organization, Movie, MusicAlbum,
  PodcastEpisode, ItemList, Service, Dataset,
  RealEstateListing and DiscussionForumPosting all raised
  `js_only`. JobPosting salary, Product aggregate rating and
  Event offers/virtual location were dropped from shells that
  did extract. A three-item ranked list also fell under the
  15-word structured floor and was refused.
- **Decoding dishonesty**: spaces around `charset=` defeated
  meta/XML sniffing and the Content-Type parser; WHATWG labels
  `windows-31j`, `gb2312` (really GBK bytes) and
  `x-mac-cyrillic` decoded as cp1252 soup; a BOM-less UTF-16
  body came in as NUL soup and a `utf-16`/`utf-32` declaration
  over a UTF-8 body as CJK soup; a declared `utf-7` was honoured
  (browsers treat it as a replacement encoding).
- **Dedupe collisions**: a percent-encoded UTF-8 path and the
  same path raw did not dedupe; worse, `/a/b` and `/a-b` shared
  one slug, as did `/guide.html` and `/guide-html` — the second
  import silently returned the first page (the P26 non-Latin
  collision class, one separator further).
- **Citation offsets overclaimed**: `index_document` claimed
  char offsets from a 120-char prefix match even when the chunk
  did not appear verbatim there (an accrual joining paragraphs
  with `\n\n` where the source had `\n\n\n\n` claimed a span
  ending before the chunk's real tail).

## What landed

- **Marked-form `$regex` prefilter clauses**
  (`hybrid_retrieval._marked_regex`): terms whose document form
  inserts marks (Arabic/Hebrew/Indic scripts) or substitutes
  two folded letters with no fragment window get one regex
  clause — each letter as its fold-equivalence class (alef/
  ta-marbuta/Persian/presentation forms, Hebrew final forms,
  accented Latin incl. horn letters, case variants), dropped
  marks allowed optionally between letters. Vocalised and
  unmarked forms both match, so unmarked query → marked
  document and marked query → unmarked document both prefetch.
  Verified against a real Chroma 1.5.9 collection (mixed
  `$contains`/`$regex` under `$or`), not only locally. Ordinary
  Latin terms keep the cheaper substring clauses (a regex
  clause scans); clause cap 320 unchanged; every caller already
  falls back to the unfiltered pool if a clause fails, so a
  store without `$regex` degrades to Phase 26 behaviour.
- **Wider `_fold_token`**: Hebrew final forms fold to regular
  (like final sigma); Persian ک/ی/ہ fold to Arabic ك/ي/ه;
  Arabic presentation forms fold to base letters; Arabic-script
  joiner spellings fold; soft hyphen/ZWSP/word-joiner inside a
  spaced-script word join it (Thai ZWSP stays a separator);
  circled/subscript/superscript digits and Roman numerals fold;
  subscript/superscript/circled digit spellings are prefetched
  (`CO₂` for "co2").
- **Structured-data-first** adds Article kin (headline, author,
  date, publisher, section, short published body), Person,
  Organization, Movie/TVSeries, MusicAlbum/Recording/Group,
  PodcastEpisode/Series, ItemList (ranked items, ≥2),
  Service, Dataset, RealEstateListing/Apartment/Vehicle and
  Discussion/Social/LiveBlog postings. JobPosting salary range
  and remote flag, aggregate ratings (Product/Event kin/
  LocalBusiness/app), Event offers and virtual-location URL are
  kept, exactly as published. Structured floor 15 → 8 words (a
  three-item list is content; name-only structured data still
  produces nothing and stays refused, pinned by test).
- **Decoding**: spaces around `charset=` sniff; WHATWG label
  aliases (windows-31j→cp932, gb2312→GBK, x-mac-cyrillic,
  ks_c_5601/windows-949, iso-8859-8-i); `utf-7` treated as no
  declaration; BOM-less UTF-16 recognised by its NUL pattern
  (strong pattern only — ordinary text/binary untouched); a
  utf-16/32 declaration over a NUL-free valid-UTF-8 body is a
  lying declaration and the UTF-8 reading wins.
- **Dedupe**: percent-encoded UTF-8 path runs canonicalise to
  the raw characters (%2F stays encoded — it is data; invalid
  byte runs stay encoded and distinct); the slug's readable
  part comes from the canonical path, and a path segment
  containing `-`/`.`/`~`/any non-alphanumeric gets the
  disambiguating hash, so /a-b ≠ /a/b and /guide.html ≠
  /guide-html. Plain alphanumeric-segment slugs keep the
  historical form byte-for-byte (pinned). Note: hyphenated
  paths already imported under the old slug will re-import once
  as a second copy instead of silently returning a possibly
  different page — correctness over slug stability, as in P26.
- **Citation offsets** are claimed only when the whole chunk is
  verbatim at the offset; otherwise -1/-1, honest.

## Evidence

- Failing-first: `tests/test_p27_extract_rag.py` (23 tests) —
  20 failed / 3 passed on base `3f3b5b2d`; after the batch
  **23 passed**.
- Neighbours (isolated, `--cached-embeddings`): 20 files
  (P17/P18/P20/P21/P22/P23/P24/P25/P26/P27 extract-RAG + phase2
  hybrid/remainder + rag + OPT-4 + stab4 + legacy RAG + P3-76 +
  SG-0651 + deep-knowledge + websearch) **390 passed, 1 skipped,
  3 failed** — all 3 genuine seams of this batch, fixed:
  P22/P23 prefilter helpers assumed every clause is `$contains`
  (now filter, assertions unchanged) and the phase2 slug
  expectation pinned the colliding hyphenated slug. Delta
  re-run of those files + P27: **46 passed**. Memory neighbours
  (memory + stab12 fusion + P8-MEM-1 + legacy URL-ingest
  ownership): **31 passed**. (Two intermediate runs were
  contaminated by shared `/dev/shm` filling from parallel
  batches — `database or disk is full` at fixture setup;
  re-run on disk scratch, clean. Not counted as evidence.)
- Real-Chroma probe: mixed `$contains`/`$regex` clause fetched
  the vocalised Arabic, niqqud Hebrew, được, क़ानून and
  presentation-form chunks for unmarked queries; a different
  word was not fetched.

## Leftovers (honest)

- Prefilter still cannot spell a ligature-only spelling
  (`ﷲ` for "الله" scores in BM25, is not prefetched when
  another chunk matches literally) or a soft-hyphen-inserted
  Latin word whose term has a fragment window (`hel­lo` for
  "hello" — BM25 now scores it; empty-pool fallback and the
  vector side cover it). Widening regex clauses to every Latin
  term was rejected: a regex clause scans, and substring
  clauses already spell those document forms.
- Arabic definite-article stemming (المدرسة vs مدرسة) is still
  not folded — morphology, not spelling.
- www vs bare host, /index.html vs /, and scheme are not
  deduped in `normalize_url` (they can be different pages;
  slug dedupe already ignores scheme). Undeclared legacy
  encodings without a NUL pattern still decode as windows-1252
  per WHATWG sniffing. Structured-first still keeps visible
  text when a shell shows ≥50 words of teaser. Live leg
  unexercised (no live fetch in this batch). CJK chunk sizing
  still uses the 4-chars-per-token estimate (a 2,000-char CJK
  chunk); the embedder truncates English chunks too, so this
  was not changed piecemeal.
