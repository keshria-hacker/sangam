# P32-EXTRACT-RAG — spelling/number/abbreviation search, metadata URL honesty, embeds/frontmatter, list/heading chunks, citation folding, reindex-to-empty (2026-12-16)

Branch `p32-extract`, base `d7a7f4d4` (Phase 31 complete).
Counts 729/4/0 unchanged; language held (search/extraction
correctness for text already stored, not UI i18n); flagged
untouched; local only, no push/packaging, coordinator merges.
No route/tool/step/table/Alembic shape change and no JS change,
so first-load is untouched. JS-shell honesty kept: an embed is
surfaced as a stated link, never fetched or rendered. SSRF
boundaries preserved: every URL-bearing og:/twitter: field and
embed address must resolve to http(s), and a tab-obfuscated
`java\tscript:` href is read the way a browser reads it —
as `javascript:`, and dropped.

## Audit (probed in code before claiming a gap)

- **Words search could not see**: British/American spellings
  (`colour/color`, `centre/center`, `organise/organize`,
  `travelled/traveled`, `grey/gray`, `catalogue/catalog`,
  `anaemia/anemia`) scored BM25 0 both ways; cardinal number
  words never met digits (`two/2`, `twenty/20`,
  `twenty-one/21`, `half/1/2`, `per cent/%`); comparatives
  and irregular verbs/plurals (`bigger/big`, `better/good`,
  `went/go`, `made/make`, `lives/life`, `analyses/analysis`
  — the P31 leftover) never met; month/unit/title
  abbreviations (`Jan/January`, `km/kilometers`, `Dr/doctor`,
  `vs/versus`) and space compounds (`website/web site`,
  `wellknown/well known` — the other P31 leftover) never
  met; negated contractions (`don't/do not`, `can't/cannot`)
  never met.
- **Metadata dishonesty/drops**: a `javascript:` og:video and
  relative og:audio/twitter:player/twitter:image:src were
  handed out raw as provenance; `citation_title`/`DC.title`
  never became the title, `DC.language`/content-language/
  JSON-LD `inLanguage`/`keywords` were dropped, semicolon
  keywords stayed one string; a repeated `article:author`
  profile URL poisoned the names after it; any `<time>` (an
  event date) was claimed as the published date; a
  schema.org URL `@type` was handed out as the type and
  defeated the non-content ranking.
- **Embeds/inline sources dropped**: a titled iframe video
  embed and a PDF `<object>` were invisible (both in
  `_DROP_ALWAYS`); `<q cite>` and `<dfn title>` were dropped
  while blockquote cite/abbr were kept.
- **Markdown frontmatter**: title/author/date/tags were
  ignored for metadata and the frontmatter block itself was
  chunked/searchable as body text.
- **Chunk context loss**: oversized lists/blockquotes split
  mid-item, continuation chunks opening with an overlap
  fragment (`descriptive words here\n- Item 4`); a long
  headed section's continuation chunks lost the heading.
- **Citation refusal/crash**: quotes differing only in
  accents, punctuation, contraction expansion, hyphen-vs-
  space or %/percent were refused; a non-dict citation or
  chunk crashed the check with AttributeError.
- **Reindex/retrieval resilience**: reindexing a file whose
  text became empty returned 0 with its stale chunks still
  searchable; corrupt (None) chunk metadata crashed whole
  retrievals; a corrupt grade score (`"high"`, NaN) crashed
  or poisoned `grade_chunks`.
- **Audited, no defect**: longer Shift_JIS/GBK/EUC-KR/Big5
  bodies under a lying utf-8 declaration already recover
  (short bodies stay below the evidence threshold, by
  design); closed `<details>` content extraction, CSV
  ragged/semicolon/tab handling, feed relative links,
  oversized/deep-nesting caps all behaved honestly.

## What landed

- **Search forms** (all ride `_variant_group`, so coverage
  counts each group as one piece of evidence and the
  prefilter spells the variant terms): British/American
  rules (-our/-or, -re/-er, -ise/-ize, -yse/-yze,
  -ogue/-og, doubled-l stems) with collision guards
  (actor ↛ actour, mother ↛ moth) plus a pair map
  (grey/gray, cheque/check, licence/license, anaemia/
  anemia, …); cardinals zero–trillion ↔ digits, compound
  tens (twenty-one/21), half/quarter ↔ 1/2, 1/4, ½, ¼ and
  per cent ↔ percent (prefilter forms spell the document
  shapes no variant substring can); comparatives from a
  known-adjective list plus better/worse/farther/elder
  (a generic -er strip would turn dinner/butter into
  din/butt — guarded by test), irregular verbs
  (went/go, made/make, learnt/learn, …) and -f/learned
  plurals (lives/life with the live+s reading kept,
  analyses/analysis, criteria/criterion), with inflected
  document forms spelled in the prefilter (go → went);
  abbreviation pairs (months, km/cm/kg/sec/min/hr, Dr,
  vs, approx, dept, info, photo, …; ambiguous st/rd/no/
  sun/sat stay out); known space compounds emit the joined
  form beside the parts (a sentence boundary never joins);
  negated contractions emit `not` (can't also cannot) and
  the prefilter spells don't/can't/… for a `not` query.
  Three exact-tokenize pins updated for the new variant
  emission (⑴ → 1/one, date digits → cardinal words,
  sat → sit), mirroring the P31 pin update.
- **Metadata honesty**: every URL-bearing og:/twitter:
  field (video/audio/player/image:src/app:url/…:url/
  :secure_url) resolves to http(s) or drops; hrefs are
  cleaned as a browser reads them (tab/LF/CR removed, so
  `java\tscript:` drops; spaces percent-encoded);
  citation/DC/PRISM/eprints titles are title fallbacks;
  DC.language/citation_language/content-language/JSON-LD
  inLanguage state the language; keywords split on
  semicolons and read citation_keywords + JSON-LD
  keywords; repeated article:author names collect with
  profile URLs skipped; only a `datePublished`/
  `dateCreated`/`pubdate` `<time>` counts as published;
  schema.org URL/prefix `@type` normalizes to the type.
- **Embeds/inline**: iframe/object/embed left
  `_DROP_ALWAYS` — a titled iframe or typed object/embed
  surfaces as a stated `embed` link in markdown and links,
  never fetched; an untitled (ad-shaped) iframe stays out,
  a javascript: embed never appears, object fallback text
  is kept. `<q cite>` appends its source, `<dfn title>`
  expands like `<abbr>`, a relative blockquote cite
  resolves.
- **Frontmatter**: a closed simple-YAML frontmatter block
  fills title/author/published/description/language/
  keywords and leaves the body; an unclosed block stays
  verbatim body.
- **Chunk context**: oversized lists/blockquotes split by
  items/lines keeping their markers (no overlap fragment);
  a headed oversized unit repeats its heading on every
  piece, like the table header. Repeated-context chunks
  are not verbatim slices, so char offsets stay honest
  (-1) for them, as before.
- **Citation validation**: normalized folding now also
  covers accents (search's own per-script fold),
  punctuation (a decimal point stays: 3.14 ≠ 314),
  contraction expansion, hyphen-vs-space compounds and
  %/percent — still `match: "normalized"`, never claimed
  exact; ellipsis segments survive the punctuation fold.
  Non-dict citations/chunks and non-string chunk text
  prove nothing instead of crashing.
- **Reindex/retrieval**: `index_document` with empty (or
  non-string) text deletes the file's stale chunks and
  returns 0, reporting -1 if the cleanup fails (retry is
  idempotent); corrupt None metadata / non-string docs are
  skipped per-chunk instead of crashing the retrieval;
  `grade_chunks` treats a corrupt score as 0/weak.

## Evidence

- Failing-first: `tests/test_p32_extract_rag.py` (16 tests) —
  16 failed on base `d7a7f4d4`; after the batch **16 passed**.
- Neighbours (isolated, `--cached-embeddings`,
  scratch `/dev/shm/p32extract`): P17–P32 extract-RAG +
  phase2 hybrid **276 passed** (first run exposed the
  ellipsis-marker fold above and the three tokenize pins,
  fixed in the batch, then green); rag + OPT-4 + legacy
  RAG + document + review-tools + deep-extraction +
  structured-extract + stab12 fusion + multimodal +
  explicit-selection **304 passed**; final delta run
  (new + pins + P31) **81 passed**.
- Real-Chroma probe (ephemeral collection): color/two-cats/
  go-home/kilometers-road/website-rainfall/half-full
  queries fetched and scored exactly the colour/2-cats/
  went-home/5-km/web-site/1-2 chunks; an unrelated chunk
  was never fetched (two superset fetches — a 1/2 chunk for
  "two cats", a 5 chunk for "kilometers road" — scored 0,
  as a prefilter superset may).
- Ruff: new/changed test files clean; changed backend files
  carry 25 findings, the same count as the base
  (pre-existing PLW0603/PLC0415/TRY300/B905/PLR0912/13/17).

## Leftovers (honest)

- Simplified/Traditional Chinese, Arabic definite-article
  stemming stay unfolded (P29–P31 record). Compound
  cardinals past the tens (one hundred/100 as a phrase,
  twenty-first), quantifier comparatives (more/most,
  less/least) and ambiguous abbreviations (st/rd/no/
  sun/sat) do not fold.
- Multi-paragraph section continuation chunks still rely
  on `section_title` metadata for their topic; only a
  headed oversized unit repeats its heading in the text.
- Untitled iframes stay out of extraction (ad-shaped);
  a titled embed is a stated link only — its content is
  not fetched or rendered. Extraction still has no JS
  rendering; live leg unexercised (no live fetch here).
