# P34-EXTRACT-RAG — spoken times, k/compound amounts, phone grouping, period phrases, Indian acronyms, mojibake, fragment dispatch, metadata honesty, caption chunks, citation dates (2026-12-16)

Branch `p34-extract`, base `552c7cc7` (Phase 33 complete).
Counts 729/4/0 unchanged; language held (search/extraction
correctness for text already stored, not UI i18n); flagged
untouched; local only, no push/packaging, coordinator merges.
No route/tool/step/table/Alembic shape change and no JS change,
so first-load is untouched. No JS rendering is faked: a short
structured shell reads the page's own published Q&A, stated in
a warning. SSRF/privacy boundaries preserved: fragment
sniffing only chooses an extractor for a body the pinned
fetcher already returned, and phone folding is search-side
presentation folding of numbers already stored — nothing is
fetched, sent or disclosed.

## Audit (probed in code before claiming a gap)

- **Search could not see**: spoken clock times (`quarter to
  four` scored BM25 0 against 3:45; `half past three` covered
  only 1/3 of 3:30, the hour word alone, so 3:45 scored the
  same as the right minute); k-amounts (`5k`/`1.5k` never met
  5000/1500 — an apparent earlier 10k pass was the word
  "rupees" scoring); compound digit/word Indian amounts
  (`1 lakh 50 thousand`, `2 crore 50 lakh` never met their
  digits, and a digit query did not prefetch the compound
  spelling; `100 crore` did not prefetch `1 billion`);
  grouped Indian mobile numbers (`+91 98765 43210`,
  `098765 43210`, `98765-43210` never met the bare ten
  digits); period phrases (`fortnight`/`14 days`/`two weeks`,
  `annual`/`yearly`, `daily`/`per day`, `quarterly`/`every
  three months`, `half-yearly`/`every six months`,
  `p.a.`/`per annum` scored 0); Indian acronyms (GST, EMI,
  UPI, NEFT, IFSC, PAN, OTP, KYC never met their expansions),
  `aadhar`/`Aadhaar`, `km/hr`, `m/s` vs metres per second,
  `wt`, `appt`, `litres` vs `5 L`, `etc`/`et cetera`, and the
  British forms no rule spells (`favourite`, `enrolment`,
  `fulfilment`, `whisky`); a double-encoded chunk (`cafÃ©`,
  `â€œsmart quotesâ€\x9d`) was unfindable by `café`.
- **Extraction dishonesty/drops**: an HTML fragment (no
  `<html>` shell) served as `text/plain` or octet-stream
  extracted as raw tags; `lang="xx-invalid-!!"` was handed
  out as the language and poisoned a valid `dc.language`
  fallback (`en_IN` stayed unnormalised); a modified date
  earlier than the published date was handed out without a
  word; adjacent video/audio glued into one markdown link
  run; a ragged CSV's warning claimed rows were "trimmed to
  the header width" when the grid actually widened, and
  duplicate/blank CSV headers passed silently; a setext
  markdown title was not a title (filename instead) and no
  setext heading was recorded; reference-style markdown
  links were not links; a short FAQ shell (published Q&A
  under the 8-word floor) was refused `js_only` — and even
  an 8–9-word structured fallback then hit the under-ten-
  words `js_only` gate.
- **Chunk context loss**: a table caption chunked alone,
  orphaned from the table it captions (the heading-alone
  defect P31 fixed, one shape over).
- **Citation refusal**: quotes differing only in date
  spelling (`16/12/2026` vs `16 Dec 2026` vs `December 16,
  2026` vs `2026-12-16`), fraction glyph (`½` vs `half` —
  NFKC turns ½ into `1⁄2`, matching neither) or k-amount
  (`5k` vs `5000`) were refused; a spoken time with a stated
  meridiem (`half past three pm` vs `15:30`) was refused.
- **Audited, no defect**: encodings (UTF-16 with/without BOM,
  windows-1252 lying as UTF-8 and the reverse, bogus charset,
  Shift_JIS/GB18030/ISO-8859-15 declared, UTF-16 CSV/JSON/
  markdown, BOM CSV), hidden/template/dialog-closed text
  staying out, noscript shell fallback, JSON-LD
  FAQ/Recipe/Event/Product shapes, feed shapes (Atom/RSS
  dc:date/JSON Feed/sitemap/OPML) and XXE/billion-laughs
  refusal, CSV delimiter sniffing (semicolon/pipe) and
  quoted newlines, blockquote attribution and footnote
  chunking, Indian date/dotted-time search folding
  (16/12/2026, 3.30 pm — earlier phases).

## What landed

- **Spoken-time canonicals**: `half/quarter/five/ten/twenty
  (-five) past/to <hour>` emits `timeHHMM` beside its terms;
  without a meridiem both half-days ride (genuinely
  ambiguous), with one (`pm`, `in the afternoon`) only the
  stated half-day. Coverage counts the phrase once; the
  prefilter spells spoken and dotted forms back. The right
  minute now outranks the wrong one.
- **Amount canonicals**: `5k`/`1.5k` are thousands (`5kg` is
  not — word boundary); compound groups with strictly
  descending scales sum (`1 lakh 50 thousand` = 150000,
  ascending scales emit nothing, never guessed); digit
  queries prefetch digit-scale (`1 billion`, `1.5 million`),
  k (`5k`, `1.5k`) and compound Indian (`1 lakh 50
  thousand`) spellings.
- **Phone canonicals**: `+91`/`0`-trunk and 5-5 grouping
  fold to the bare ten digits, both directions, prefilter
  spellings included; a different last digit scores 0.
- **Period canonicals**: daily/per day, weekly/per week,
  fortnight/14 days/two weeks, monthly/per month,
  quarterly/every three months, half-yearly/every six
  months, annual/yearly/per annum/p.a. are one piece of
  evidence each, with prefilter spellings.
- **Acronym/variant folding**: GST/EMI/UPI/NEFT/IFSC/OTP/KYC
  expansions ride beside the acronym (and the phrase
  prefetches the acronym); PAN expands only in upper case
  (a pan is a cooking word — `permanent account number`
  against "pan fry" scores 0, the prefilter spells `PAN`);
  aadhar/Aadhaar, km/hr, m/s, wt, appt, pic, litre/L,
  etc/et cetera, favourite/enrolment/fulfilment/whisky join
  the alias/prefilter families.
- **Mojibake repair (search-side)**: a token whose
  cp1252/latin-1 bytes decode as clean UTF-8 with no marker
  left is repaired in `_prepare` (`cafÃ©` findable by
  `café`); legitimate text (São, a lone Ã) does not decode
  that way and stays. Stored text is not rewritten.
- **Fragment dispatch**: a body opening with a block-level
  tag is an HTML fragment however labelled; plain text
  starting with a comparison (`< 5 percent…`) stays plain.
- **Metadata honesty**: language takes the first *valid*
  candidate (BCP-47 shape, `en_IN` → `en-IN`, plain names
  kept as stated), across html lang/meta/content-language/
  JSON-LD and markdown frontmatter; an ISO modified date
  earlier than the published date is dropped with a warning
  instead of handed out.
- **Extraction completeness**: adjacent media links are
  word-separated; CSV ragged warnings say what happened
  (padded/widened, never "trimmed") and duplicate/blank
  headers are stated (records already disambiguated them);
  setext headings/title and reference-style links are read;
  the structured-shell floor drops 8 → 4 words and fallback
  content is exempt from the under-ten-words `js_only` gate,
  so a short published FAQ extracts with its stated warning
  while name-only/chrome structured data stays refused.
- **Chunk context**: a table/figure caption accrues with
  the table or image it captions (and an image with the
  caption below it); the table splitter keeps the caption
  as the first piece's prefix.
- **Citation folding**: date spellings (slash dates read
  day-first, the Indian format, unless only month-first
  names a real date; month-name and ISO forms), fraction
  glyphs, k-amounts and meridiem-stated spoken times fold
  as presentation — still `match: "normalized"`, never
  claimed exact; a different date/amount still proves
  nothing, and a spoken time without a meridiem does not
  prove 15:30.

## Evidence

- Failing-first: `tests/test_p34_extract_rag.py` (18 tests)
  — **18 failed** on base `552c7cc7`; after the batch
  **18 passed**. (One test arithmetic slip of mine —
  1 crore 50 lakh 25 thousand is 15,025,000 — was corrected
  in the test, not the code.)
- Neighbours (isolated, `--cached-embeddings`, scratch
  `/dev/shm/p34ext`): P17–P34 extract-RAG **301 passed**;
  rag + OPT-4 + legacy RAG + deep-knowledge + document +
  review-tools + deep-extraction + structured-extract +
  multimodal + explicit-selection + phase2 hybrid +
  knowledge-export + legacy URL-ingest ownership
  **335 passed**.
- Real-Chroma probe (ephemeral collection): `quarter to
  four train`, `5k salary`, `150000 budget`,
  `+91 98765 43210`, `14 days leave` and `GST prices`
  queries each fetched and scored the 3:45 / 5000 /
  1-lakh-50-thousand / bare-number / fortnight /
  goods-and-services-tax chunk; the unrelated chunk was
  never scored (superset fetches scored 0 or shared a
  genuine term, as a prefilter superset may).
- Ruff: changed backend files + new test file carry 25
  findings, the same count as the base (pre-existing
  PLW0602/03, PLC0415, TRY300, B905, PLR0912/13/17; the
  four new PLR0912/15s from longer fold functions carry
  the same justified noqa the neighbouring functions use).

## Leftovers (honest)

- Simplified/Traditional Chinese and Arabic definite-article
  stemming stay unfolded (P29–P33 record). Quantifier
  comparatives (more/most, less/least), ambiguous
  abbreviations (st/rd/no/sat/sun), spoken years
  (`twenty twenty-six` as a year) and unit conversions
  (100°C/212°F, 1000 m/1 km) do not fold — conversions are
  arithmetic, not spelling. Landline/STD phone shapes and
  non-Indian country codes do not fold.
- Form controls (select options, textarea/input values)
  stay out of extraction (P33 record); inline HTML inside a
  markdown document stays verbatim body; double-encoded
  page text is repaired for search only, not rewritten in
  extraction. Multi-paragraph section continuation chunks
  still rely on `section_title` metadata (P32 record).
- Extraction still has no JS rendering; live leg
  unexercised (no live fetch here).
