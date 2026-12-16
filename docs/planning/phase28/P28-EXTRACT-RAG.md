# P28-EXTRACT-RAG — ligature/soft-hyphen prefilter closed, sibling folds, shells, true-total caps (2026-12-15)

Branch `p28-extract`, base `0243ff00` (Phase 27 complete).
Counts 729/4/0 unchanged; language held (search/extraction
correctness for text already stored, not UI i18n); flagged
untouched; local only, no push/packaging/white-box, coordinator
merges. No route/tool/step/table/Alembic shape change and no JS
change, so first-load is untouched. SSRF/robots paths untouched
(dedupe canonicalisation never feeds the fetcher); JS-shell
honesty kept (still no JS rendering claimed or faked). No
external code adapted.

## Audit (probed in code before claiming a gap)

- **The Phase 27 leftovers, confirmed**: a ligature-only spelling
  (`ﷲ` for "الله", `oﬃce` for "office") and a soft-hyphen
  inserted Latin word (`hel­lo` for "hello") scored BM25 > 0 but
  were never prefetched when any other chunk matched literally.
- **Sibling folds that did not exist**: mathematical alphanumeric
  letters (𝐡𝐞𝐥𝐥𝐨) stayed unfolded and circled letters
  (Ⓗⓔⓛⓛⓞ) tokenised to nothing (BM25 0 both); circled digits
  past ⓪ (⓺, no decomposition — numeric value only) and
  parenthesised digits (⑴) did not fold. Multi-letter folds
  (straße for "strasse", æon for "aeon") and two-accent words
  whose fragment window misses (dvořák, łódź — ř/ł were not in
  any variant table) were not prefetched.
- **More structured shells refused** despite publishing content:
  AudioObject, ImageObject, Place/TouristAttraction, SportsEvent
  and other Event subtypes, GovernmentOrganization, SportsTeam,
  MedicalCondition, Drug, FinancialProduct,
  EducationalOccupationalProgram, Grant and any other named type
  with a published description all raised `js_only`. An Event
  with a list of locations dropped every location after the
  first name (the virtual one), and a named place with an
  address lost its name. A `@type` list was read first-entry
  only, so `["Thing", "Product"]` was not a product.
- **Decoding dishonesty**: BOM-less UTF-16 in a non-Latin script
  (Hindi high bytes are 0x09, not NUL, so the P27 NUL pattern
  never fired) and BOM-less UTF-32 came in as soup; a lying
  utf-8 declaration over UTF-16 bytes did the same; a
  windows-1252 declaration over a UTF-8 body produced mojibake
  (cafÃ©) that was then indexed as written.
- **Dedupe collision**: duplicate query parameters were sorted
  as pairs, so `?a=1&a=2` and `?a=2&a=1` — different pages where
  the first value wins — shared one dedupe key.
- **Caps without true totals, or silent**: lists (50) and list
  items (200), table columns (50, with `column_count` reporting
  the capped width as if it were the table's), table cell text
  (2,000), footer rows (10), code blocks (cap stated, true
  length not), Markdown-document links/images (headings
  uncapped), feed entry summaries/contents (2,000/20,000), JSON
  sanitising (strings/lists/dicts/depth), ItemList items past
  50, and the 100,000-character text cap (full length unstated).
- **Citation offsets** passed through unvalidated: a `None` or
  reversed span from stale metadata claimed provenance at a
  position that does not exist.

## What landed

- **Spelling `$regex` prefilter clauses for the first few terms
  of every spaced script** (`hybrid_retrieval._spelling_regex`,
  generalising P27's marked-form clause): each letter as its
  fold-equivalence class (accented forms generated from Unicode
  decomposition, so ř/š/ğ spell themselves; compatibility
  letters 𝐡/Ⓗ/ℎ/ʰ/ｈ; Arabic/Hebrew/Persian/presentation
  forms), dropped marks and invisibles (soft hyphen, ZWSP, word
  joiner) allowed optionally between letters, and ligature /
  multi-letter-fold characters (ﬃ, ﬁ, ﬅ, ﷲ, ﻻ, ß, æ, œ, þ) as
  alternatives for the letter run they fold from. Bounded to
  the same first 8 terms as accent enumeration (a regex clause
  scans; clause cap 320 unchanged); one-character terms get
  compatibility substring clauses instead (⓺ for "6"). Verified
  against a real Chroma collection, not only locally: ligature,
  soft-hyphen, math-letter, dvořák, straße and vocalised Arabic
  chunks fetched for plain queries, unrelated chunk not fetched.
- **Wider `_fold_token`/tokenizer**: mathematical alphanumerics,
  circled/parenthesised letters and digits (incl. numeric-value
  -only ⓵–⓾), letterlike forms, modifier letters, square units
  and Latin/Hebrew ligatures fold to the base letters; enclosed
  characters join the token regex (they are category So and
  tokenised to nothing). Only decompositions that are
  letters/digits fold — ℃/½ stay as they are.
- **Structured-data-first** gains subtype families (Event,
  Organization, Place, CreativeWork, Product, Medical kinds)
  with family facts (event organiser/performer and every
  location in a list, place address/phone/hours, creative
  author/duration/media URL, product provider/category/active
  ingredient, medical symptoms/treatment, organisation sport)
  plus a generic fallback: any other named type with a
  published description or facts extracts exactly as published,
  while site-chrome/value-object types (WebSite, BreadcrumbList,
  Offer, PostalAddress, Order…) and name-only data stay refused
  (pinned by test). `@type` lists resolve to the first known
  type. HowToSection steps extract. ItemList past 50 items
  states "Showing 50 of N items" with the published total.
- **Decoding**: BOM-less UTF-16/32 recognised by weighted
  decode scoring when NULs are present (wrong-endian readings
  decode to symbols/exotic spaces and score low; only a clear
  winner counts, so binary bodies are untouched), a wide body
  wins over a lying utf-8/single-byte declaration, and a
  single-byte declaration over a valid-UTF-8 body whose declared
  reading shows mojibake markers is lying — UTF-8 wins. Genuine
  single-byte bytes are not valid UTF-8 and are untouched.
- **Dedupe**: query parameters sort by key only (stable), so
  duplicate-parameter order is preserved and `?a=1&a=2` ≠
  `?a=2&a=1`, while reordered distinct keys still dedupe.
- **Caps stated with true totals**: text truncation (full
  character count), code blocks (longest true length), lists
  and list items, table rows/columns/cells/footer rows (table
  dict gains `total_columns`, `longest_cell_chars`,
  `footer_row_count`; `column_count` stays the shown grid
  width), Markdown-document headings (now capped at 200 like
  HTML) / links / images, feed entry summary/content truncation
  counts (Atom/RSS/JSON Feed), JSON sanitising caps (longest
  string, largest list/object, depth — for JSON documents and
  structured data, articleBody excluded as it is read in full),
  and ItemList totals above.
- **Citation offsets** are claimed only for a real integer span
  (`0 <= start <= end`); anything else is -1/-1, honest.

## Evidence

- Failing-first: `tests/test_p28_extract_rag.py` (20 tests) —
  18 failed / 2 passed on base `0243ff00`; after the batch
  **20 passed**.
- Neighbours (isolated, `--cached-embeddings`): 20 files
  (P17/P18/P20/P21/P22/P23/P24/P25/P26/P27/P28 extract-RAG +
  phase2 hybrid + rag + OPT-4 + legacy RAG + P3-76 + SG-0651 +
  websearch + memory + stab12 fusion) **391 passed, 1 skipped,
  1 failed** — the failure a genuine seam of this batch: the
  P24 prefilter helper assumed every clause is `$contains`
  (now filters, assertions unchanged; the same fix in
  stab4 recall-perf helpers). Delta re-run of P24 + stab4 +
  P28: **61 passed**.
- Real-Chroma probe: spelling clauses fetched the ligature-only
  ﷲ, soft-hyphen hel­lo, oﬃce, math-letter 𝐡𝐞𝐥𝐥𝐨, dvořák,
  straße and vocalised كِتَابٌ chunks for plain queries; an
  unrelated chunk was not fetched.
- Ruff: `tests/test_p28_extract_rag.py` clean; changed backend
  files carry only pre-existing B905/TRY300 findings on
  untouched lines.

## Leftovers (honest)

- Prefilter spelling clauses cover the first 8 terms; an exotic
  spelling (ligature/soft-hyphen/compatibility) of a later term,
  a one-character term beyond its compatibility substrings, or a
  spaceless-script n-gram can still be missed by the keyword
  side (empty-pool fallback and the vector side cover it).
- Arabic definite-article stemming (المدرسة vs مدرسة) is still
  not folded — morphology, not spelling. Hyphenated/compound
  spellings (well-known vs wellknown, node.js vs nodejs) do not
  fold into each other.
- BOM-less UTF-16 with no NULs at all (spaceless CJK text) is
  not recognised — it is indistinguishable from legacy CJK
  encodings without guessing. A declared legacy encoding over a
  UTF-8 body is only overridden for single-byte declarations
  with mojibake markers; declared Shift_JIS/GBK over UTF-8 (and
  declared UTF-8 over Shift_JIS) still decode as declared/
  windows-1252 respectively.
- www vs bare host, /index.html vs /, and scheme are still not
  deduped in `normalize_url` (they can be different pages; slug
  dedupe already ignores scheme). Structured-first still keeps
  visible text when a shell shows ≥50 words of teaser. Live leg
  unexercised (no live fetch in this batch). CJK chunk sizing
  still uses the 4-chars-per-token estimate.
