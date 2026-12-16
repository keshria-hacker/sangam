# P37-EXTRACT-RAG — period adverbs, glued rs/litre, degree/country acronyms, markdown autolinks, lettered lists, datalist/constraints, rating scale, headed fence chunks, charset labels (2026-12-16)

Branch `p37-extract`, base `4ca884ad` (Phase 36 complete).
Counts 729/4/0 unchanged; language held (search/extraction
correctness for text already stored, not UI i18n); flagged
untouched; local only, no push/packaging, coordinator merges.
No route/tool/step/table/Alembic shape change and no JS change,
so first-load is untouched. No JS rendering is faked:
autolinks, list labels, datalist options, constraints and
structured fields read what the page published. SSRF/privacy
boundaries preserved: nothing new is fetched, hidden/password
form values and button chrome still never surface.

## Audit (probed in code before claiming a gap)

- **Search could not see**: period adverbs spelled out
  (`every day` scored BM25 0 against `daily`, likewise every
  week/month/year/quarter and `hourly`/`per hour`; `per
  day/week/month` already met the adverbs); glued currency/
  litre (`500rs`, `rs500`, `2l` never met rupees/litres);
  degree/country acronyms (`B.Tech`, `MBA`, `MBBS`, `USA`,
  `UK`, `UAE` scored 0 against their expansions); address/
  institution shortenings (`inst`, `assoc`, `extn`, `blk`,
  `flr`, `etc`/`etcetera`, `paisa`/`paise`, `kWh`/
  kilowatt hour, `cu m`/`cu ft`, `sl no`/`ref no`); space
  compounds (`southwest`, `pincode`, `cannot` never met the
  spaced forms); decimal durations prefetched nothing
  (`1.5 hours` tokenises to 1/one/5/five variants that pushed
  the `dur90m` canonical past the prefilter accent cap, so a
  `90 minutes` document was never fetched).
- **Extraction drops/dishonesty**: a markdown autolink
  (`<https://...>`, `<help@example.com>`) vanished entirely —
  stripped as an unknown tag; a reference image lost its alt
  text, was recorded as a link named by its reference label,
  and never as an image; inline and reference link titles
  were dropped; an `<ol type="A">` rendered `1.` `2.` — a
  different label than published, so "option B" in the text
  pointed at nothing (roman `i`/`I` likewise); datalist
  options and input required/min/max/placeholder/
  aria-describedby help were dropped, so an empty required
  field read as an optional blank; a ClaimReview stated
  `Rating: 2` with the `/5` scale and the claim source/date
  dropped; NewsArticle modified/keywords/dateline, Recipe
  protein/category/cuisine/diet, Book edition/language,
  Course instructor, Person alumni/knows-about, Organization
  employees/slogan, Movie genre and HowTo estimated cost
  were dropped from structured shells.
- **Chunk context loss**: a headed code fence (`# Code` over
  a fenced block, the heading merge's own shape) defeated the
  fence splitter, so continuation chunks were bare code with
  no fence and no stated language.
- **Charset labels**: `gb-18030` decoded as Arabic soup
  through the recovery scorer, `windows-932`/`x-mac-roman`
  fell back, and `iso-ir-100` (a windows-1252 label in
  browsers) turned smart quotes into control characters.
- **Citation refusal**: quotes differing only in period
  adverb, glued rs/litre, degree/country acronym, address
  shortening, compass/pincode/cannot compound, kWh, serial
  number phrase or etc/etcetera were refused.
- **Audited, no defect**: cap warnings with true totals;
  table header/rowspan/footer handling, meter/progress/data,
  track captions in links, picture/srcset, tel/mailto kinds,
  area-map links, ruby/math/canvas/iframe/embed fallback
  text; structured shells for Product/Event/Job/Dataset/
  Video/FAQ/Software/Apartment/LocalBusiness; http-equiv and
  meta charset sniffing, BOM-less wide text, legacy recovery.

## What landed

- **Period canonicals**: `every/each day|week|month|quarter|
  year|hour` and `hourly`/`per hour` emit the period
  canonical beside daily/weekly/monthly/quarterly/annual
  (a different period scores 0). Prefilter spells the
  every/each forms back.
- **Glued rs/litre**: `500rs` splits and `rs500`/`Rs.500`
  read as rupees; `2l`/`5L` split to litres (digit-glued
  `rs`/`l` have no rival reading; `5g` the network stays).
- **Acronym expansions**: B.Tech/M.Tech/B.Sc/M.Sc/B.Com/
  M.Com/MBA/MBBS and USA/UK/UAE join the acronym families
  (dotted degrees join before expansion reads them; `bed`
  stays out — a furniture word). Prefilter spells the dotted
  degree forms back.
- **Shortenings/compounds**: inst/assoc/extn/blk/flr join
  the alias families, paisa/paise is the irregular plural,
  etc/etcetera meet, `kWh` is kilowatt hour both ways,
  `cu m`/`cu ft` are cubic units, `sl no`/`ref no` are the
  serial/reference number phrases (prefilter-spelled);
  southwest/northeast/southeast/northwest, pincode and
  cannot join the space compounds.
- **Canonical prefilter parity**: canonical spellings
  (period/freq/dur/time) are added for every canonical term,
  not only the first few — variant terms can no longer starve
  them past the accent cap; decimal-hour durations spell
  back (`90 minutes` prefetches `1.5 hours`).
- **Markdown honesty**: autolinks convert to links (fenced
  code stays verbatim); reference images are images with
  their alt text; inline and reference link titles are kept;
  a reference label is no longer also counted as a shortcut
  link.
- **List labels**: `<ol type="A|a|I|i">` renders its
  published labels (`A.`, `iii.`, `II.`, honouring start/
  reversed/value) and records the marker beside the number.
- **Form constraints**: datalist options state on their
  input's line with the cap's true total (`and 10 more
  options` of 60); required/min/max/placeholder/disabled/
  read-only and aria-describedby help state in the line.
  Hidden/password/file values and button chrome still never
  surface.
- **Structured honesty**: ClaimReview rating states its
  scale and the claim source/date; article modified/
  keywords/dateline, recipe protein/category/cuisine/diet,
  book edition/language, course instructor, person alumni/
  knows-about, organisation employees/slogan, movie genre
  and HowTo estimated cost are stated facts, as published.
- **Chunk context**: a heading/intro prefix above a fenced
  block rides on every piece with the opening fence and its
  language, each piece closed.
- **Charset labels**: `gb-18030`, `windows-932`,
  `windows-874`, `x-mac-roman`, `x-euc-jp`,
  `unicode-1-1-utf-8`, `csunicode`/`unicode` and the
  remaining WHATWG latin-1 labels decode as browsers decode
  them.
- **Citation folding**: period phrases, glued rs/litre,
  degree/country acronyms, address shortenings, compass/
  pincode/cannot compounds, kWh, cubic units, serial/
  reference phrases and etc/etcetera fold as presentation —
  still `match: "normalized"`, never claimed exact; a
  different period still proves nothing.

## Evidence

- Failing-first: `tests/test_p37_extract_rag.py` (15 tests)
  — **11 failed, 4 passed** on base `4ca884ad` (the 4 passes
  were shared-word masking, then strengthened with full
  query-term coverage); after the batch **15 passed**.
- Neighbours (isolated, `--cached-embeddings`, scratch
  `/dev/shm/p37ext`): P17–P37 extract-RAG **348 passed**;
  rag + OPT-4 + legacy RAG + deep-knowledge + document +
  review-tools + deep-extraction + structured-extract +
  multimodal + explicit-selection + phase2 hybrid +
  knowledge-export + legacy URL-ingest ownership
  **350 passed** (incl. P37).
- Real-Chroma probe (ephemeral collection): `every day
  dose`, `500 rupees fee`, `bachelor of technology degree`,
  `southwest region`, `1.5 hours journey` and `kilowatt
  hour bill` queries each fetched and scored the daily /
  500rs / B.Tech / south-west / 90-minutes / kWh chunk;
  superset fetches scored 0, as a prefilter superset may.
- Ruff: changed backend files + new test file carry 26
  findings, the same count as the base files (pre-existing
  PLW0602/03, PLC0415, TRY300, B905, PLR0912/13/17).

## Leftovers (honest)

- Simplified/Traditional Chinese and Arabic definite-article
  stemming stay unfolded (P29–P36 record). Quantifier
  comparatives (more/most, less/least), ambiguous
  abbreviations (st/rd/no/sat/sun, apt, pc, `in`/`mi` as
  units, `mum`/`mom`, `bday`, `nr`/`sec`/`ph`, `pg` page/
  paying-guest, `bed` degree/furniture), decade/century,
  biweekly, tonne/ton (different masses) and unit
  conversions (100°C/212°F, 1000 m/1 km, half litre/500 ml)
  do not fold — conversions are arithmetic, not spelling.
  `9h30` (clock or duration) and non-Indian country-code
  landlines do not fold. `w/o` as wife-of is not guessed.
- A form control with no label/name/placeholder renders its
  value/options without a stated label; button text stays
  chrome. An HTML table with nested tables inside markdown
  keeps cell text, not nested structure. Double-encoded
  page text is stated and search-repaired, not rewritten in
  extraction. Multi-paragraph section continuation chunks
  still rely on `section_title` metadata (P32 record); a
  non-oversized subsection chunk that starts a fresh chunk
  after a flush does not repeat parent headings in its text.
  Track captions state in links, not markdown; image-map
  area links state in links, not markdown.
- Extraction still has no JS rendering; live leg
  unexercised (no live fetch here).
