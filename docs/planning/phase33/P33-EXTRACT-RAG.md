# P33-EXTRACT-RAG — lakh/crore amounts, compound ordinals, clock times, mislabelled-type dispatch, date honesty, nested-table/SVG/area extraction, nested-list chunks, citation currency folding (2026-12-16)

Branch `p33-extract`, base `97e3c65b` (Phase 32 complete).
Counts 729/4/0 unchanged; language held (search/extraction
correctness for text already stored, not UI i18n); flagged
untouched; local only, no push/packaging, coordinator merges.
No route/tool/step/table/Alembic shape change and no JS change,
so first-load is untouched. No JS rendering is faked: an SVG
document's stated title/description/labels are read as
published text, shapes are never rendered or guessed. SSRF
boundaries preserved: dispatch sniffing only chooses an
extractor for a body the pinned fetcher already returned, and
image-map area hrefs pass the same scheme cleaning as links.

## Audit (probed in code before claiming a gap)

- **Amounts/times search could not see**: Indian amount
  phrases (`one lakh`, `2.5 crore`, `five lakh`, `half lakh`)
  scored BM25 0 against their digit forms and back — the
  user's own way of writing amounts; compound cardinals past
  the tens (`one hundred five/105`, `two thousand twenty
  six/2026` — a P32 leftover) and compound ordinals
  (`twenty-first/21st`, `thirtieth/30th`, `hundredth/100th`
  — the other P32 leftover) never met; clock times (`3 pm/
  15:00`, `9 am/09:00`, `noon/12:00`, `midnight/00:00`)
  never met; weekday shortenings (`Mon/Monday` — months
  already folded), `kmph/km/h`, `m²/square metres`,
  `m³/cubic metre`, `e.g./for example`, `v2/version 2`,
  `0.5/half`, `0.25/quarter`, `Rs/rupees`, `qty/quantity`,
  `sceptical/skeptical`, `3x4/3×4` and a bare `dozen/12`
  scored 0 against their other spellings.
- **Mislabelled content types**: an HTML page served as
  `text/plain` extracted as raw tags (title = the markup);
  served as `application/octet-stream` it was refused as
  unsupported. CSV/JSON under `text/plain` stayed raw text.
  An SVG document (`image/svg+xml`) was refused as a
  non-feed XML.
- **Date dishonesty**: `article:published_time` of
  `2026-13-45`/`not-a-date` was handed out as the published
  date, and an invalid first candidate poisoned a valid
  JSON-LD fallback; modified/feed/frontmatter dates were
  equally unvalidated; an epoch was handed out raw; a
  garbage `<time datetime>` rendered `16 Dec (garbage)` in
  the extracted text.
- **Extraction drops/glue**: a nested table inside a
  mixed-content cell vanished from the markdown (the text
  RAG chunks; it survived only in the tables list); a table
  inside a list item glued onto the item (`First itemcell
  one`); SVG `<text>` chart labels were dropped; image-map
  `<area>` links were dropped with the `<map>`; an img
  `title` was lost when `alt` was empty, and an image-only
  link's text was empty; keywords repeated case-variants
  (`rain, Rain, rain` = three keywords).
- **Chunk context loss**: an oversized nested list split
  between parent and sub-items, continuation chunks opening
  with an orphaned sub-item.
- **Citation refusal**: quotes differing only in currency
  spelling (`₹500/Rs 500/500 rupees`), digit grouping
  (`1,00,000/100000`), month abbreviation (`Dec/December`)
  or number words (`fifty percent/50%`) were refused.
- **Audited, no defect**: reindex shrink/empty (P22/P32 safe
  swap), table colspan/rowspan, figure/details/ruby/abbr,
  base href, canonical/refresh/hreflang, JSON-LD graph/array
  authors, fence/table/headed chunk splits, CSV quoting/BOM
  all behaved honestly.

## What landed

- **Amount/time canonicals**: tokenize emits a canonical
  token beside an amount phrase's own terms (digits for
  `five lakh`/`2.5 crore`/`one hundred five`/`a dozen`,
  `timeHHMM` for `3 pm`/`15:00`/`noon`), so either spelling
  scores against either document spelling; coverage counts
  the phrase as one piece of evidence (a canonical in the
  text covers the phrase terms), and the prefilter spells
  the phrase back for a digit/canonical query (`500000` →
  `five lakh`/`5 lakh`/`five hundred thousand`, `105` →
  `one hundred five`, `time1500` → `3 pm`/`15:00`). A
  malformed phrase (`twenty twenty`, `five lakh crore`)
  emits nothing — never a guessed value; a different amount
  or hour still scores 0.
- **Ordinal/alias spellings**: compound ordinals
  (twenty-first..ninety-ninth, correct st/nd/rd/th) and
  thirtieth..thousandth ride `_variant_group` with prefilter
  spellings; weekday shortenings (sat/sun stay out —
  ambiguous), qty/amt, Rs→rupee, kmph↔kmh (prefilter spells
  `km/h`), sceptical/skepticism join the alias pairs;
  e.g.→eg+example, m²/m³/ft² and sq ft carry their spelled
  form, v2 carries `version 2`, 0.5/0.25/0.75 carry
  half/quarter, 3x4/3×4 split to their dimensions (0x10
  hex untouched), dozen↔12.
- **Dispatch sniffing**: a `text/plain` or generic body
  whose shape is HTML, SVG, JSON (really parsing — a plain
  document starting with `[` stays plain) or whose
  extension is CSV/TSV/JSON/Markdown/HTML/SVG routes to
  that extractor; the lying label no longer wins. SVG
  documents read title/description/`<text>` labels as
  published text (kind `svg`), never rendered.
- **Date honesty**: published/modified take the first
  *valid* candidate; ISO/RFC-822/human/year shapes are kept
  exactly as published when they name a real date, an epoch
  converts to a readable UTC date, garbage is dropped —
  across meta/JSON-LD/`<time>`, feed entries, frontmatter
  and PDF creation dates. A garbage `<time datetime>` is
  no longer stated beside its label.
- **Extraction completeness**: a mixed cell keeps its
  nested table's text after its own words; a block inside
  an inline context is word-separated, never glued; SVG
  chart labels join the chart's heading; `<area>` links
  surface with their alt names (same scheme cleaning as
  links); img `title` is the alt fallback and an image-only
  link takes its image's name; keywords dedupe
  case-insensitively.
- **Chunk context**: only a marker at the list's own indent
  starts an item, so sub-items stay with their parent; a
  parent with many sub-items splits by sub-lines repeating
  the parent line, like a table header.
- **Citation folding**: currency symbols/abbreviations and
  word order (`₹500`/`Rs 500`/`500 rupees`), grouped digits,
  month names, number/ordinal words, amount phrases and
  clock times fold as presentation — still
  `match: "normalized"`, never claimed exact; a different
  currency (`$500`) or amount (`₹600`) still proves nothing.

## Evidence

- Failing-first: `tests/test_p33_extract_rag.py` (17 tests) —
  16 failed + 1 passed on base `97e3c65b` (the nested-list
  test was then re-shaped to the orphaning probe); after
  the batch **17 passed**. One exact-tokenize pin updated
  for the dozen variant (P29, sorted compare — variant
  order is set order), mirroring the P31/P32 pin updates.
- Neighbours (isolated, `--cached-embeddings`, scratch
  `/dev/shm/p33ext`): P17–P33 extract-RAG **283 passed**;
  rag + OPT-4 + legacy RAG + document + review-tools +
  deep-extraction + structured-extract + stab12 fusion +
  multimodal + explicit-selection + phase2 hybrid + P29/P33
  **349 passed + the P29 pin**, pin fixed and delta-verified
  (P29+P33 **36 passed**).
- Real-Chroma probe (ephemeral collection): `500000 rupees`,
  `3 pm train`, `21st birthday`, `square metres flat` and
  `Mon meeting` queries each fetched and scored exactly the
  five-lakh / 15:00 / twenty-first / m² / Monday chunk; the
  unrelated chunk was never scored (one superset fetch for
  the amount query scored 0, as a prefilter superset may).
- Ruff: new/changed test files clean; changed backend files
  carry 25 findings, the same count as the base
  (pre-existing PLW0603/PLC0415/TRY300/B905/PLR0912/13/17).

## Leftovers (honest)

- Simplified/Traditional Chinese and Arabic definite-article
  stemming stay unfolded (P29–P32 record). Quantifier
  comparatives (more/most, less/least), ambiguous
  abbreviations (st/rd/no/sat/sun), spoken years
  (`twenty twenty-six` as a year), `half past three`-style
  times and ranges (`10 to 20`/`10-20`) do not fold.
- Form controls (select options, textarea/input values)
  stay out of extraction — form chrome vs published content
  is not yet distinguishable honestly; a titled iframe
  `srcdoc` is read only as a shell fallback (P30), not
  inline. Multi-paragraph section continuation chunks still
  rely on `section_title` metadata (P32 record).
- Extraction still has no JS rendering; live leg
  unexercised (no live fetch here).
