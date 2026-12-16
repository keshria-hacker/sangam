# P39-EXTRACT-RAG — renamed places continued, everyday acronyms/shortenings, logout/rakhi/non-veg; file-upload fields, download/hreflang metadata, track captions in markdown, frontmatter draft/categories, structured condition/warranty/previous-date/format/course/business/apartment/software fields; headed math, definition-list and admonition chunks (2026-12-16)

Branch `p39-extract`, base `19decf52` (Phase 38 complete).
Counts 729/4/0 unchanged; language held (search/extraction
correctness for text already stored, not UI i18n); flagged
untouched; local only, no push/packaging, coordinator merges.
No route/tool/step/table/Alembic shape change and no JS change,
so first-load is untouched. No JS rendering is faked:
file-upload fields, link metadata, caption tracks, frontmatter
and structured fields read what the page/document published.
SSRF/privacy boundaries preserved: nothing new is fetched,
hidden/password form values and button chrome still never
surface, and a file input's value never surfaces.

## Audit (probed in code before claiming a gap)

- **Renamed places, continued**: gurgaon/gurugram, baroda/
  vadodara, cochin/kochi, trivandrum/thiruvananthapuram,
  mysore/mysuru, orissa/odisha, pondicherry/puducherry,
  vizag/visakhapatnam, gauhati/guwahati, hubli/hubballi,
  belgaum/belagavi, gulbarga/kalaburagi and uttaranchal/
  uttarakhand scored with the place term unmatched (the
  P38 renamed-city list stopped at the first nine).
- **Everyday acronyms**: mrp/cod/bp/opd/icu/bmi/pnr/phd/
  rbi/isro scored incompletely against their expansions
  (maximum retail price, cash on delivery, blood pressure,
  outpatient department, intensive care unit, body mass
  index, passenger name record, doctor of philosophy,
  reserve bank of india, indian space research
  organisation). `ac` stays out — air conditioning /
  alternating current / account are rival readings.
- **Shortenings/spellings**: hosp/acct/capt, centigrade/
  celsius, inr/rupees, lac/lakh, logout/log out (log in
  folded since P36, log out did not), rakhi/raksha bandhan
  and non veg/non-veg/non vegetarian/nonvegetarian were
  unmatched or half-covered. `col` stays out —
  colonel/column/colony rival readings.
- **Extraction drops/dishonesty**: a required file-upload
  field vanished whole (label, accept types and required
  state lost, so a form read as having no upload at all);
  a link's download filename and hreflang language were
  dropped from the link record; caption/subtitle tracks
  stated in the links list, not the markdown (the P37
  leftover), so a text reader never learned captions
  exist; markdown frontmatter `draft: true` /
  `published: false` read as published and `categories`
  were dropped beside tags. Structured: a used item read
  as new (`itemCondition` dropped) and its warranty
  promise vanished; a postponed event's `previousStartDate`
  was dropped; book format (hardcover/paperback), course
  code/credits, business payment/currencies/map/founding
  date, apartment floor level/year built and software
  release notes/release date were dropped.
- **Chunk context loss**: a headed `$$` math block's
  continuation chunk opened mid-expression (`+ hills_53`)
  with no heading context kept by the fence and no `$$`
  stating it is math; a definition list split between term
  and definition (continuation opened mid-definition, term
  lost); an admonition's continuation lost its `[!NOTE]`
  kind, so a warning read as a plain quote.
- **Citation refusal**: quotes differing only in renamed
  place (continued list), everyday acronym, inr/lac,
  logout, rakhi or non-veg spelling were refused, and a
  quote carrying a citation/footnote marker (`[1]`, `[^1]`)
  was refused against the same words without it.
- **Audited, no defect**: optgroup/output/del-ins (P38),
  datalist/constraints (P37), microdata shell rendering,
  og:image:alt/article:tag metadata, hgroup/search/address,
  colour/date/time/range inputs, definition lists in HTML,
  table footer/caption, audio/video links, frontmatter
  title/author/date/tags; headed list/nested-list/plain-
  fence chunk splitters.

## What landed

- **Renamed places**: the thirteen place pairs above join
  the alias families (prefilter spells both sides through
  the variant terms, verified in the pairs test).
- **Everyday acronyms**: MRP/COD/BP/OPD/ICU/BMI/PNR/PhD/
  RBI/ISRO join the acronym expansions (outpatient also
  reads "out patient"; ISRO reads organisation/
  organization both ways).
- **Shortenings/spellings**: hosp/acct/capt, centigrade,
  inr beside rupee and lac beside lakh join the aliases;
  `log|out` joins the space compounds beside `log|in`;
  rakhi and raksha bandhan state each other; non-veg /
  non veg / non vegetarian / nonvegetarian fold to one
  term, prefilter-spelled for every spelling.
- **Form honesty**: a file-upload field states its label,
  accepted types, multiple-files and constraints
  (`- Photo upload: file upload (accepts: image/*)
  (required)`); its value never surfaces.
- **Link metadata**: `download` filename and `hreflang`
  language ride on the link record, stated only when the
  page publishes them (plain links keep their exact shape).
- **Track captions**: caption/subtitle tracks render as
  labelled links beside the media in markdown
  (`[Hindi subtitles](…/subs.vtt)`), still never fetched.
- **Frontmatter honesty**: `draft: true` / `published:
  false` state a draft warning (a published document
  states none); `categories` merge into keywords beside
  tags/keywords, deduplicated.
- **Structured honesty**: offer condition (Used/New/
  Refurbished) and warranty duration, event previous
  start date, book format, course code/credits, business
  payment/currencies/map/founding date, apartment floor
  level/year built and software release notes/release
  date are stated facts, as published.
- **Chunk context**: a headed `$$`/`\[` math block splits
  by lines repeating heading and fences (no mid-expression
  opens); a definition list splits by term repeating its
  heading (no orphaned definitions); an admonition kind
  line (`> [!NOTE]`/`[!WARNING]`/…) rides on every piece.
- **Citation folding**: renamed places (continued),
  everyday acronyms/shortenings, inr/lac, logout, rakhi,
  non-veg and citation/footnote markers fold as
  presentation — still `match: "normalized"`, never
  claimed exact; a different city/amount proves nothing.
  "mrp 500 rupees" lands on the same order as "maximum
  retail price 500".

## Evidence

- Failing-first: `tests/test_p39_extract_rag.py` (13 tests)
  — **13 failed** on base `19decf52`; after the batch
  **13 passed**.
- Neighbours (isolated, `--cached-embeddings`, scratch
  `/dev/shm/s39ext`): P17–P39 extract-RAG **375 passed**
  (P38's 362 + 13 new); rag + OPT-4 + legacy RAG +
  deep-knowledge + document + review-tools +
  deep-extraction + structured-extract + multimodal +
  explicit-selection + phase2 hybrid + knowledge-export +
  legacy URL-ingest ownership + P39 **348 passed**.
- Real-Chroma probe (ephemeral collection): `gurgaon
  office`, `maximum retail price 500`, `cash on delivery
  available`, `blood pressure checkup`, `500 rupees price`,
  `lakh rupees prize`, `logout button`, `rakhi festival`
  and `nonvegetarian food` queries each fetched and scored
  the gurugram / mrp / cod / bp / inr / lac / log-out /
  raksha-bandhan / non-veg chunk; superset fetches shared
  a word, as a prefilter superset may.
- Ruff: changed backend files + new test file carry 25
  findings, the same count P38 recorded for the base
  backend files (pre-existing PLW0602/03, PLC0415, TRY300,
  B905, PLR0912/13/17; `_offer_facts` gained the PLR0915
  noqa its sibling splitters carry).

## Leftovers (honest)

- Simplified/Traditional Chinese and Arabic definite-article
  stemming stay unfolded (P29–P38 record). Quantifier
  comparatives, ambiguous abbreviations (st/rd/no/sat/sun,
  apt, pc, `in`/`mi` units, `mum`/`mom`, `bday`, `nr`/
  `sec`/`ph` alone, `pg`, `bed`, fd/rd/ca, `w/o` wife-of,
  `ac`, `col`), decade/century, biweekly, tonne/ton and
  unit conversions do not fold. Two-digit years
  (`16/12/26`) do not fold — the century is a guess.
  General synonyms (cab/taxi, lift/elevator, chemist/
  pharmacy) stay unfolded: spelling and stated-name
  folding, not a thesaurus.
- A form control with no label/name/placeholder renders its
  value/options without a stated label; button text stays
  chrome. `<noscript>` fallback and `<menu>` list structure
  are not stated (P34 record / chrome). Image-map area
  links state in links, not markdown. Markdown entities
  and backslash escapes stay as written in extraction.
  Multi-paragraph section continuation chunks still rely on
  `section_title` metadata (P32 record).
- Extraction still has no JS rendering; live leg
  unexercised (no live fetch here).
