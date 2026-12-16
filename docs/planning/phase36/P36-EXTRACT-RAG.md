# P36-EXTRACT-RAG — glued units, duration fractions, form abbreviations, trunk-0 mobiles, military times, HTML tables in markdown, meter/media labels, nested-heading chunk context (2026-12-16)

Branch `p36-extract`, base `684d0db5` (Phase 35 complete).
Counts 729/4/0 unchanged; language held (search/extraction
correctness for text already stored, not UI i18n); flagged
untouched; local only, no push/packaging, coordinator merges.
No route/tool/step/table/Alembic shape change and no JS change,
so first-load is untouched. No JS rendering is faked: tables,
meter values, media labels and structured facts read what the
page published, stated as lines/facts. SSRF/privacy boundaries
preserved: nothing new is fetched; structured contact facts are
only what the page itself publishes in its structured data.

## Audit (probed in code before claiming a gap)

- **Search could not see**: glued units (`500ml` scored BM25 0
  against `500 millilitres`, `50kgs` against kilograms, `2kg`,
  `10km`, `30mins`, `60mph` vs miles per hour likewise);
  duration fractions (`half an hour`/`30 minutes`, `quarter of
  an hour`, `three quarters of an hour`, `one and a half
  hours`/`90 minutes`, `2 hours`/`120 minutes` scored 0);
  Indian form/company abbreviations (`pvt`, `dist`, `asst`,
  `txn`, `mob`, `tel`, `addr`, `misc`, `kilo`, `xmas`,
  `focussed`, `yd`, `lbs`, `dob` vs date of birth, `c/o`,
  `s/o`, `d/o`, a bare `a.m.`/`p.m.` scored 0); space
  compounds (`grandmother`/`grand mother`, `schoolbag`,
  `waterbottle`, `airconditioner`, `setup`/`set up`, `login`,
  `signup`, `checkin`, `wifi`/`wi fi` scored 0); glued
  trunk/country-code mobiles (`09876543210`, `+919876543210`
  never met the bare number); military clock times (`0930
  hrs` never met 9:30 am — and read as a 930-hour duration);
  spoken half-amounts (`one and a half lakh` never met
  150000, though `1.5 lakh` already did).
- **Extraction drops/dishonesty**: a full HTML table inside a
  markdown document glued its cells (`MonthRain`, `June120`)
  and was not recorded as a table (the P35 leftover); a native
  pipe table in markdown was likewise never in `tables`; a
  meter/progress with no fallback text vanished with its
  value, and a `<data value>` machine value beside its label
  was dropped; a video/audio `aria-label`/`title` was dropped
  (every clip read as bare "Video"/"Audio", in markdown and
  in links); an svg `<title>` beside its `<desc>` was dropped;
  a fieldset `<legend>` (the group's name) was dropped from
  form lines; a heading permalink glyph stayed in the heading
  (`Rainfall #`); a structured Apartment floor size stated a
  bare `1200` with `unitCode: FTK` dropped; an Event place
  whose address is a plain string lost the address; Person
  email/phone/address and Organization `contactPoint` facts
  the page publishes were dropped.
- **Chunk context loss**: a long subsection's continuation
  chunks repeated only their own heading (`### Windows`),
  never the parents (`# Guide`, `## Install`) that state
  where the text sits (the P35 nested-heading leftover).
- **Citation refusal**: quotes differing only in duration
  fraction, glued unit, trunk-0 mobile, military time,
  spoken half-amount or `c/o` were refused.
- **Audited, no defect**: cap warnings with true totals;
  structured shells for FAQ/Product/Recipe/Job/Course/Book/
  LocalBusiness/Video/Dataset/Software/QA/HowTo/ItemList/
  Review/Movie; definition lists, figure captions, time/abbr
  expansions, table captions, blockquote cites, details,
  nested lists; British/American spellings, lakh/crore
  amounts, ordinals, fractions, currency and date spellings.

## What landed

- **Glued units**: a number glued to a known unit suffix
  (`500ml`, `50kgs`, `1.5kg`, `10km`, `30mins`, `60mph`)
  splits to the spaced spelling in `_prepare`; model numbers
  (`iphone15`) and single-letter suffixes (`5g` the network,
  not 5 grams) never split. `mph` spells out to miles per
  hour both ways. Prefilter parity holds via the unit alias
  substrings (`ml` in `500ml`, `millilitre` in the spelled
  form).
- **Duration canonicals**: `half/quarter/three quarters of
  an hour`, `half-hour`, `one and a half hours`, `an hour`
  and plain hour/minute durations emit `dur<minutes>m`
  beside their terms (`2 hours` meets `120 minutes`; a
  different duration scores 0). Prefilter spells the phrase
  forms back. This is the fortnight/14-days precedent: one
  stated duration, two spellings — not a unit conversion.
- **Abbreviation/compound folding**: pvt/dist/asst/txn/mob/
  tel/addr/misc/kilo/xmas/focussed/yd/lbs/kgs join the alias
  families; `dob` joins the acronym expansions (date of
  birth); `c/o`/`s/o`/`d/o` read as care/son/daughter of
  (`w/o` stays "without" — the wife-of reading is not
  guessed); a bare `a.m.`/`p.m.` is am/pm; grandmother/
  grandfather/schoolbag/waterbottle/airconditioner/setup/
  login/signup/checkin/followup/wifi join the space
  compounds. Prefilter forms spell `c/o`, `s/o`, `d/o`,
  `a.m.` back.
- **Phone/time/amount canonicals**: glued trunk/country
  code (`09876543210`, `+919876543210`) emits the bare
  mobile, and digit queries prefetch the glued spellings;
  military clock (`0930 hrs`, `2130 hours`) emits the
  `timeHHMM` canonical (a bare `0930` stays an amount, and
  `0930 hrs` is never a 930-hour duration); spoken
  half-amounts (`one and a half lakh`, `two and a half
  crore`) emit the digit amount, and digit queries prefetch
  the spoken spelling.
- **Markdown tables**: an HTML table in a markdown document
  renders as a markdown table (caption stated, header row,
  pipe-escaped cells, ragged rows padded) outside code
  fences; pipe tables — native or converted — are recorded
  in `tables` with `_make_table` records/CSV and cap
  warnings stating true totals; fenced code that looks like
  a table is not a table.
- **Published values/labels**: meter/progress state their
  value when no fallback text is published (percent only
  when the range really is 0–100/0–1, else "3 of 5"; an
  indeterminate progress states nothing; published text
  stays); `<data value>` states the machine value beside a
  differing label; video/audio carry their published
  `aria-label`/`title` in markdown and links; an svg keeps
  title and desc together (a one-word icon title stays
  chrome); a fieldset legend heads its form lines; a
  heading permalink glyph (`#`/`¶`/`§`) is chrome, not
  heading text (footnote markers stay).
- **Structured honesty**: Apartment `floorSize` `unitCode`
  states its unit (FTK = sq ft, MTK = sq m, CMK/INK/YDK);
  a Place with a plain-string address keeps it; Person
  email/phone/address and Organization `contactPoint`
  phone/email/type are stated facts, as published.
- **Chunk context**: the heading stack is tracked across
  units; an oversized headed unit's pieces carry their
  parent headings above their own (`# Guide` / `## Install`
  / `### Windows` on every Windows piece), with no duplicate
  when the tiny intro unit already states a parent, and a
  sibling section never inherits the previous subsection.
- **Citation folding**: duration fractions, military times,
  spoken half-amounts, glued trunk-0 mobiles, glued units
  (with unit abbreviations), `c/o`-family and dotted
  meridiems fold as presentation — still
  `match: "normalized"`, never claimed exact; a different
  duration/number still proves nothing.

## Evidence

- Failing-first: `tests/test_p36_extract_rag.py` (14 tests)
  — **14 failed** on base `684d0db5`; after the batch
  **14 passed**.
- Neighbours (isolated, `--cached-embeddings`, scratch
  `/dev/shm/p36ext`): P17–P36 extract-RAG **333 passed**;
  rag + OPT-4 + legacy RAG + deep-knowledge + document +
  review-tools + deep-extraction + structured-extract +
  multimodal + explicit-selection + phase2 hybrid +
  knowledge-export + legacy URL-ingest ownership
  **349 passed** (incl. P36).
- Real-Chroma probe (ephemeral collection): `500
  millilitres bottle`, `30 minutes wait`, `9876543210 call`,
  `9:30 am train` and `150000 rupees fee` queries each
  fetched and scored the `500ml` / half-an-hour /
  trunk-0-mobile / `0930 hrs` / one-and-a-half-lakh chunk;
  superset fetches scored 0, as a prefilter superset may.
- Ruff: changed backend files + new test file carry 25
  findings, the same count as the base (pre-existing
  PLW0602/03, PLC0415, TRY300, B905, PLR0912/13/17; new
  PLR0915s from longer fold/accrue functions carry the same
  justified noqa the neighbouring functions use).

## Leftovers (honest)

- Simplified/Traditional Chinese and Arabic definite-article
  stemming stay unfolded (P29–P35 record). Quantifier
  comparatives (more/most, less/least), ambiguous
  abbreviations (st/rd/no/sat/sun, apt, pc, `in`/`mi` as
  units, `mum`/`mom`, `bday`), decade/century (10/100 years),
  biweekly and unit conversions (100°C/212°F, 1000 m/1 km,
  2 litres/2000 ml) do not fold — conversions are
  arithmetic, not spelling. Non-Indian country-code
  landlines do not fold. `w/o` as wife-of is not guessed.
- A form control with no label/name/placeholder renders its
  value/options without a stated label. An HTML table with
  nested tables inside markdown keeps cell text, not nested
  structure. Double-encoded page text is stated and
  search-repaired, not rewritten in extraction.
  Multi-paragraph section continuation chunks still rely on
  `section_title` metadata (P32 record); a non-oversized
  subsection chunk that starts a fresh chunk after a flush
  does not repeat parent headings in its text.
- Extraction still has no JS rendering; live leg
  unexercised (no live fetch here).
