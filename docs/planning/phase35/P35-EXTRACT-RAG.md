# P35-EXTRACT-RAG — spoken years, STD landlines, frequency phrases, night/noon times, form controls, metadata plain-text honesty, cap coexistence, chunk context, inline HTML (2026-12-16)

Branch `p35-extract`, base `9b7756df` (Phase 34 complete).
Counts 729/4/0 unchanged; language held (search/extraction
correctness for text already stored, not UI i18n); flagged
untouched; local only, no push/packaging, coordinator merges.
No route/tool/step/table/Alembic shape change and no JS change,
so first-load is untouched. No JS rendering is faked: form
controls and structured shells read what the page published,
stated as lines/facts. SSRF/privacy boundaries preserved:
nothing new is fetched, hidden/password form values never
surface, and phone/year folding is search-side presentation
folding of numbers already stored.

## Audit (probed in code before claiming a gap)

- **Search could not see** (P34 leftovers that are
  presentation, not arithmetic): spoken years
  (`twenty twenty-six` scored BM25 0 against 2026, and a
  digit query never prefetched the spoken form; `nineteen
  ninety-nine`, `twenty oh five`, `twenty ten`, `nineteen
  hundred` likewise); STD landlines (`011-4155 1234`,
  `+91 11 4155 1234`, `022 4890 1234`, `080-4719-1234` never
  met the bare subscriber number); frequency phrases
  (`twice a day`/`two times daily`, `thrice`, `once a day`
  vs `daily`, `every other day`/`alternate days` scored 0);
  night/noon spoken times (`9 at night`, `9 in the evening`,
  `quarter past noon`, `half past midnight`, `quarter to
  midnight` scored 0); abbreviations/units (`bldg`, `hwy`,
  `ok`/`okay`, `hrs`/`yrs`/`mos`/`mins`, `sq m`/`sq km`
  vs square metres/kilometres, `i.e.` vs that is, `viz`,
  `a/c number` vs account, `w/o` vs without, a bare headline
  `% increase` vs percent).
- **Extraction drops/dishonesty**: a form inside an article
  extracted nothing at all — label, select options, textarea
  default and visible input value are published content
  (the P33/P34 form-controls leftover); a JSON-LD/meta
  description was handed out with raw HTML in metadata while
  the markdown stripped it; a two-author structured line
  glued the names (`Asha Rao Bala Rao`); microdata author +
  date glued (`Asha Rao16 Dec`); Person `worksFor`,
  Organization `url`, JobPosting
  `applicantLocationRequirements` and HowTo step names were
  dropped from structured shells; the markdown truncation
  warning with its true total was suppressed whenever
  another cap warning contained the word "truncated" (code
  blocks); double-encoded page text was repaired for search
  but never stated in extraction; inline HTML inside a
  markdown document stayed verbatim and its links were not
  links (the P34 leftover).
- **Chunk context loss**: a list intro (`Shopping list:`)
  chunked alone, orphaned from its list; a long blockquote's
  continuation chunks lost the `>` marker; a tiny claim
  paragraph chunked alone before an oversized paragraph.
- **Citation refusal**: quotes differing only in spoken
  year, STD landline, frequency phrase, night time, ok/okay
  or sq m/square metres were refused.
- **Audited, no defect**: cap warnings with true totals for
  links/images/headings/tables/lists/code/structured items
  (the coexistence suppression above was the one hole);
  structured shells for Course/Book/Movie/LocalBusiness/
  Video/Dataset/Software/Event/Recipe/QA/Discussion/
  Apartment; breadcrumb-only shells stay refused; closed
  details content is published and kept.

## What landed

- **Spoken-year canonicals**: century + remainder shapes
  emit the digit year beside their terms (`twenty
  twenty-six`/`twenty twenty` = 2026/2020, `twenty oh five`,
  `nineteen hundred`); a plain amount (`twenty five`) is
  not a year. Digit queries prefetch the spoken spellings.
- **STD landline canonicals**: `0`/`+91` + STD code +
  separator + subscriber emits the subscriber and national
  digits (total must be 10 national digits, so a grouped
  mobile cannot enter the shape); subscriber queries
  prefetch grouped spellings, national queries prefetch
  STD spellings. A different last digit scores 0.
- **Frequency canonicals**: once/twice/thrice/N-times with
  a/per/every day/week/month/year or daily/weekly/monthly/
  yearly emit unit + bare-count canonicals (`thrice` meets
  `three times daily`; twice-a-day never meets
  three-times-daily); once-a-day also emits the daily
  period canonical. `every other day`/`alternate days` is
  period2d, `every other week` joins period14d. Prefilter
  spells the phrase forms back.
- **Night/noon times**: `9 at night`/`in the evening`/
  `in the afternoon`/`in the morning` (digit or word hour)
  and `quarter/half past|to noon|midnight` emit the stated
  half-day canonical; the prefilter spells them back.
- **Abbreviation/unit folding**: bldg, hwy, ok/okay, viz,
  hrs/yrs/mos/mins/secs, g/gram join the alias families;
  sq m/sq km/sq cm join sq ft; i.e. = that is, a/c before
  number/details = account (a/c alone stays air
  conditioning), w/o = without, a bare `%` headline is
  percent. Prefilter forms spell the short forms back.
- **Published form controls**: a content form renders
  labelled lines — select options (selected stated, option
  cap states its true total), textarea default (2,000-char
  cap stated with the true total), visible input value,
  checkbox/radio state. Hidden/password/file/button values
  never surface; nav/aside and search/login/newsletter
  chrome forms stay boilerplate.
- **Metadata/structured honesty**: description (and og/
  twitter title/description) is plain text, never raw HTML;
  structured name lists comma-join; microdata field
  boundaries separate; Person worksFor, Organization
  website, JobPosting applicants-from and HowTo step
  name+text are stated facts.
- **Cap coexistence + mojibake stated**: the markdown
  truncation warning with its true total is no longer
  suppressed by another cap's warning; double-encoded text
  is stated in warnings and shown as published (search
  still repairs it, P34).
- **Chunk context**: a colon list intro accrues with its
  list and repeats on split pieces like a heading; a long
  blockquote's pieces keep the `>` marker; a tiny unit
  before an oversized unit rides on its first piece instead
  of chunking alone.
- **Markdown inline HTML**: strong/em/code/del, links and
  images convert to markdown (and count as links/images),
  unknown tags keep their text, block tags break lines;
  fenced and inline code stay verbatim.
- **Citation folding**: spoken years, STD landlines,
  frequency phrases (unit must agree when stated), night
  times, noon/midnight spoken times, ok/okay, sq m and
  bldg/hwy fold as presentation — still
  `match: "normalized"`, never claimed exact; a different
  year/number/count still proves nothing.

## Evidence

- Failing-first: `tests/test_p35_extract_rag.py` (18 tests)
  — **17 failed, 1 passed** on base `9b7756df` (the chrome
  form pin already held); after the batch **18 passed**.
  (Two test slips of mine were corrected in the test, not
  the code: `twenty twenty` is the spoken 2020, and a
  shared word `people` scored in the amount guard.)
- Neighbours (isolated, `--cached-embeddings`, scratch
  `/dev/shm/p35ext`): P17–P35 extract-RAG **319 passed**;
  rag + OPT-4 + legacy RAG + deep-knowledge + document +
  review-tools + deep-extraction + structured-extract +
  multimodal + explicit-selection + phase2 hybrid +
  knowledge-export + legacy URL-ingest ownership
  **353 passed** (incl. P35).
- Real-Chroma probe (ephemeral collection): `2026 report`,
  `41551234 fees`, `twice a day dose`, `21:00 train` and
  `square metres flat` queries each fetched and scored the
  twenty-twenty-six / 011-landline / two-times-daily /
  9-at-night / sq-m chunk; superset fetches scored 0, as a
  prefilter superset may.
- Ruff: changed backend files + new test file carry 25
  findings, the same count as the base (pre-existing
  PLW0602/03, PLC0415, TRY300, B905, PLR0912/13/17; new
  PLR0911/12/15s from longer fold/form functions carry the
  same justified noqa the neighbouring functions use).

## Leftovers (honest)

- Simplified/Traditional Chinese and Arabic definite-article
  stemming stay unfolded (P29–P34 record). Quantifier
  comparatives (more/most, less/least), ambiguous
  abbreviations (st/rd/no/sat/sun, apt, pc), biweekly
  (twice a week or every two weeks — genuinely ambiguous)
  and unit conversions (100°C/212°F, 1000 m/1 km, 2 litres/
  2000 ml) do not fold — conversions are arithmetic, not
  spelling. Non-Indian country-code landlines do not fold.
- A form control with no label/name/placeholder renders its
  value/options without a stated label; an empty unlabelled
  control renders nothing. Inline HTML conversion covers
  inline shapes; a full HTML table inside markdown keeps
  its text but not table structure. Double-encoded page
  text is stated and search-repaired, not rewritten in
  extraction. Multi-paragraph section continuation chunks
  still rely on `section_title` metadata (P32 record);
  nested-heading parent context is not repeated in chunk
  text.
- Extraction still has no JS rendering; live leg
  unexercised (no live fetch here).
