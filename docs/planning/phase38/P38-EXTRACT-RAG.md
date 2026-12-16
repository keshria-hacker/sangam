# P38-EXTRACT-RAG — date canonicals in search, renamed cities/festivals, unit-plural + glued watt/volt, finance acronyms, form phrases; optgroup/output/del-ins dates, image titles, cancelled-event + structured fields; headed quote/table + setext chunks (2026-12-16)

Branch `p38-extract`, base `b960da7f` (Phase 37 complete).
Counts 729/4/0 unchanged; language held (search/extraction
correctness for text already stored, not UI i18n); flagged
untouched; local only, no push/packaging, coordinator merges.
No route/tool/step/table/Alembic shape change and no JS change,
so first-load is untouched. No JS rendering is faked:
optgroup labels, output totals, edit dates and structured
fields read what the page published. SSRF/privacy boundaries
preserved: nothing new is fetched, hidden/password form
values and button chrome still never surface.

## Audit (probed in code before claiming a gap)

- **Search could not see dates**: citation folding knew
  `16/12/2026` = `16 December 2026` since P34, but BM25 did
  not — the written query covered only 0.75 against the
  numeric document (the date itself unmatched), likewise
  `16-12-2026`, `2026-12-16`, `16.12.2026`, `16-Dec-2026`
  and year-less `16/12` vs `16 December`.
- **Renamed cities / festivals / titles**: bangalore/
  bengaluru, bombay/mumbai, madras/chennai, calcutta/
  kolkata, banaras/varanasi, allahabad/prayagraj, poona/
  pune, deepavali/diwali, dussehra/dasara, shri/sri, smt/
  shrimati, adv/advocate, engr/engineer, veg/vegetarian,
  agri/agriculture, cert/certificate scored with the place/
  day term unmatched.
- **Unit plurals + electric**: `gms/cms/mtrs/mths/kms/mls/
  ltrs` covered 0.67 against their spellings; `60w`/`220v`
  never met watt/volt and `220v` prefetched nothing;
  `kmph`/`km/h` and `mbps` never met kilometres-per-hour /
  megabits-per-second spelled out.
- **Finance/form phrases**: itr/tds/pf/epf/nps/sip/bhk,
  `pan card` (lowercase), `ph/mob/tel no`, `email id`,
  `pin 411001`, `std 10`, hall ticket/admit card, and the
  compounds online/on line, takeaway, antivirus,
  microfinance, upto, payslip, marksheet, autorickshaw
  were unmatched or half-covered.
- **Extraction drops/dishonesty**: an optgroup's state
  labels flattened away (which city belongs to which state
  lost); an `<output>` total vanished whole; del/ins edit
  dates dropped (two prices, no stated order); a markdown
  image title (inline and reference) matched and thrown
  away. Structured: a cancelled event read as happening
  (`eventStatus` dropped, attendance mode too), offer
  validity window and shipping rate dropped (price read
  unconditional/free-delivered), product colour/material/
  weight and review rating, job experience/education/
  skills, recipe fat/carbs/fiber/sugar/sodium + author/
  date/rating/keywords, course workload/level/language/
  teaches, apartment bedrooms (the headline count)/
  amenities/pets, video author/views, software download/
  file size, restaurant menu/reservations were dropped.
- **Chunk context loss**: a headed blockquote's
  continuation chunk opened mid-line (`30 over the hills`)
  with no heading and no `>` marker; a headed table's
  continuation kept columns but lost its heading; an
  oversized setext-headed unit lost its heading.
- **Citation refusal**: quotes differing only in dash/
  hyphen date spelling, renamed city, festival spelling,
  unit plural, glued watt, finance acronym, form phrase,
  online compound, hall-ticket name or veg were refused.
- **Audited, no defect**: abbr/dfn expansion, details/
  summary, time/datetime, blockquote/q cite, sup/sub,
  fieldset legend, svg title/desc, math alttext, iframe
  title, video poster/track links, table caption, data/
  meter/progress values, hidden/template exclusion;
  markdown footnote/task-list/strikethrough/highlight/
  table/frontmatter shapes; table/list chunk splitters.

## What landed

- **Date canonicals**: numeric (slash/dash/dot, day-first
  Indian reading unless only month-first is a real date),
  ISO and written (both orders, ordinal, hyphenated)
  dates emit `dateYYYYMMDD` + `datemdMMDD` beside their
  terms; year-less spellings emit the month-day canonical.
  An impossible date (31 February) emits nothing. Prefilter
  spells every date form back, for every canonical term.
- **Aliases**: renamed cities, deepavali/diwali,
  dussehra/dasara, shri/sri, smt/shrimati, adv, engr, veg,
  agri, cert, deduction/deducted, voltage/volt and the
  unit-plural shortenings join the alias families.
- **Glued watt/volt + speed phrases**: `60w`/`220v` split
  like `500rs` (prefilter regex-spelled); kmph/km/h and
  mbps meet their spelled-out forms both ways.
- **Finance acronyms**: ITR/TDS/PF/EPF/NPS/SIP/BHK/MBPS
  join the acronym expansions (fd/rd/ca stay out — rival
  readings); `pan card`, `ph/mob/tel no`, `email id`/
  address, `pin` + 6-digit code, `std` + class number and
  hall ticket/admit card fold as phrases, prefilter-spelled.
- **Space compounds**: on line, take away, anti virus,
  micro finance, up to, pay slip, mark sheet and auto
  rickshaw join the compound families.
- **Form honesty**: optgroup labels state their grouping
  (`Maharashtra: Pune, Mumbai; Karnataka: Bengaluru`, cap
  totals unchanged); `<output>` totals are stated lines;
  del/ins state their published edit dates (garbage
  datetimes state nothing).
- **Markdown image titles**: inline and reference image
  titles are the image caption, like link titles (P37).
- **Structured honesty**: event status/attendance mode,
  offer validity + shipping rate, product colour/material/
  weight + review rating scale, job experience/education/
  skills, recipe full nutrition panel + author/date/
  rating/keywords, course workload/level/language/teaches,
  apartment bedrooms/amenities/pets, video author/views,
  software download/file size and restaurant menu/
  reservations are stated facts, as published.
- **Chunk context**: a heading above a blockquote rides on
  every piece with the `>` markers kept (no mid-line
  opens); a table heading rides on every piece above the
  repeated header; a setext heading repeats like ATX.
  Two superseded pins updated (P29 date tokens, P31 table
  heading) with the new behaviour stated in the test.
- **Citation folding**: dash/hyphen dates, renamed cities,
  festival/title spellings, unit plurals, glued watt/volt,
  finance acronyms, form phrases and the new compounds
  fold as presentation — still `match: "normalized"`,
  never claimed exact; a different date/city proves
  nothing.

## Evidence

- Failing-first: `tests/test_p38_extract_rag.py` (14 tests)
  — **14 failed** on base `b960da7f`; after the batch
  **14 passed**.
- Neighbours (isolated, `--cached-embeddings`, scratch
  `/dev/shm/s38ext`): P17–P38 extract-RAG **362 passed**;
  rag + OPT-4 + legacy RAG + deep-knowledge + document +
  review-tools + deep-extraction + structured-extract +
  multimodal + explicit-selection + phase2 hybrid +
  knowledge-export + legacy URL-ingest ownership + P38:
  first run **337 passed, 9 failed, 3 errors** — every
  failure was `ENOSPC` on `/dev/shm` (sibling-batch scratch
  filled it mid-run, since freed); rerun of the two
  affected files **134 passed**, so the neighbour set is
  349/349 with no genuine failure.
- Real-Chroma probe (ephemeral collection): `16 December
  2026 meeting`, `bangalore office`, `500 grams sugar`,
  `60 watt bulb`, `income tax return filing`, `admit card
  download`, `online payment` and `diwali festival`
  queries each fetched and scored the 16/12/2026 /
  bengaluru / 500 gms / 60w / itr / hall-ticket / on-line /
  deepavali chunk; superset fetches scored 0 or shared a
  word, as a prefilter superset may.
- Ruff: changed backend files + new test file carry 25
  findings, the same count as the base backend files
  (pre-existing PLW0602/03, PLC0415, TRY300, B905,
  PLR0912/13/17).

## Leftovers (honest)

- Simplified/Traditional Chinese and Arabic definite-article
  stemming stay unfolded (P29–P37 record). Quantifier
  comparatives, ambiguous abbreviations (st/rd/no/sat/sun,
  apt, pc, `in`/`mi` units, `mum`/`mom`, `bday`, `nr`/
  `sec`/`ph` alone, `pg`, `bed`, fd/rd/ca, `w/o` wife-of),
  decade/century, biweekly, tonne/ton and unit conversions
  do not fold. Two-digit years (`16/12/26`) do not fold —
  the century is a guess. General synonyms (cab/taxi,
  lift/elevator, chemist/pharmacy) stay unfolded: spelling
  and stated-name folding, not a thesaurus.
- A form control with no label/name/placeholder renders its
  value/options without a stated label; button text stays
  chrome. `<noscript>` fallback and `<menu>` list structure
  are not stated (P34 record / chrome). Markdown entities
  and backslash escapes stay as written in extraction.
  Multi-paragraph section continuation chunks still rely on
  `section_title` metadata (P32 record).
- Extraction still has no JS rendering; live leg
  unexercised (no live fetch here).
