# P40-EXTRACT-RAG — renamed places continued again, institution/everyday acronyms, subject shortenings/transliterations/compounds; form type/constraint honesty, structured travel/hotel/movie/music/podcast/article/job/person/org/event/review/government/medical fields, product size/returns; footnote/reference chunk context (2026-12-17)

Branch `p40-extract`, base `a3f86896` (Phase 39 complete +
late defect fixes).
Counts 729/4/0 unchanged; language held (search/extraction
correctness for text already stored, not UI i18n); flagged
untouched; local only, no push/packaging, coordinator merges.
No route/tool/step/table/Alembic shape change and no JS change,
so first-load is untouched. No JS rendering is faked: form
types, structured fields and travel shells read what the
page/document published. SSRF/privacy boundaries preserved:
nothing new is fetched, hidden/password form values and button
chrome still never surface, and a file input's value still
never surfaces.

## Audit (probed in code before claiming a gap)

- **Renamed places, continued again**: aurangabad/
  sambhajinagar, osmanabad/dharashiv, faizabad/ayodhya,
  simla/shimla, ooty/udhagamandalam, tanjore/thanjavur,
  tinnevelly/tirunelveli, cawnpore/kanpur, dacca/dhaka,
  rangoon/yangon and peking/beijing scored with the place
  term unmatched (the P38/P39 lists stopped earlier).
- **Institution/everyday acronyms**: atm/gps/usb/pdf/html/
  cng/lpg/dth/ott/nri/huf/msme/fssai/irctc/uidai/sebi/nse/
  bse/iit/iim/aiims/neet/jee/upsc/ssc/cbse/icse/lic/sbi
  scored incompletely against their expansions (automated
  teller machine, global positioning system, portable
  document format, liquefied petroleum gas, indian railway
  catering and tourism corporation, national eligibility
  entrance test, state bank of india…). `ml`/`ai`/`ev`/
  `sim`/`png` stay out — millilitre, a name and a file
  format are rival readings.
- **Shortenings/transliterations/compounds**: sci/chem/phy/
  hist/geo/resv/regn, navratri/navaratri, muharram/moharam,
  biryani/biriyani, idli/idly, sabzi/sabji were unmatched;
  signin/backup/offline/cellphone/smartwatch/handbag/
  sunglasses/toothbrush/goodnight/goodmorning/thankyou/
  newyear did not meet their spaced spellings (sign up and
  on line folded since P36/P38; sign in and off line did
  not). `eng`/`bio` stay out — English/biography rival.
- **Form dishonesty**: a tel/url/time/month field stated no
  type, so an empty field read as free text and the format
  asked for was lost; pattern, step and minlength/maxlength
  constraints vanished beside min/max.
- **Structured drops**: a Flight shell was refused `js_only`
  (its flight number is its name) and TrainTrip/BusTrip
  stated only their provider — route and times lost. Hotel
  stars/check-in/check-out/pets/amenities and structured
  opening hours, movie certificate/language/country/
  production, music genre/track count/track duration,
  podcast episode/season/listen URL, article word count/
  language/ISSN and its paywall (`isAccessibleForFree:
  false` read as free), job work hours/industry, person
  nationality/profile, organisation founder/profile, event
  door time/capacity/places-left/free/language, review
  date/pros/cons, government-service apply channel/audience,
  medical risk factor, drug form/route/warning/maker and
  product size/return window were all dropped.
- **Chunk context loss**: a footnote/reference/abbreviation
  list split mid-entry; the continuation opened with
  "about monsoon rainfall" and the `[^n]:`/`[ref]:`/`*[TERM]:`
  marker naming the entry was lost.
- **Citation refusal**: quotes differing only in the new
  place/acronym/shortening/compound spellings were refused.
- **Audited, no defect**: table caption/footer/records,
  datalist/optgroup/output, figure/figcaption, blockquote
  cite, details/dialog, progress/meter, abbr/time/data
  inline honesty, recipe/FAQ/HowTo/dataset/restaurant
  shells, headed table/fence/list/quote/task-list/math
  chunk splitters, frontmatter title/author/date/lang/
  description (P39 draft/categories stand).

## What landed

- **Renamed places**: the eleven place pairs above join the
  alias families (prefilter spells both sides through the
  variant terms, verified in the pairs test).
- **Acronyms**: ATM/GPS/USB/PDF/HTML/CNG/LPG/DTH/OTT/NRI/
  HUF/MSME/FSSAI/IRCTC/UIDAI/SEBI/NSE/BSE/IIT/IIM/AIIMS/
  NEET/JEE/UPSC/SSC/CBSE/ICSE/LIC/SBI join the acronym
  expansions, official "and/of" forms included.
- **Shortenings/spellings/compounds**: sci/chem/phy/hist/
  geo/resv/regn, navratri, muharram, biryani, idli and
  sabzi transliterations join the aliases; sign|in,
  back|up, off|line, cell|phone, smart|watch, hand|bag,
  sun|glasses, tooth|brush, good|night, good|morning,
  thank|you and new|year join the space compounds,
  prefilter-spelled for both spellings.
- **Form honesty**: a format-bearing field states its type
  in plain words (`type: phone number`, `type: web address
  (url)`, `type: date and time`); pattern, step, minlength
  and maxlength ride in the field's notes beside min/max.
- **Structured honesty**: Flight/TrainTrip/BusTrip shells
  state number, airline/provider, from/to places with IATA
  codes and departure/arrival times as published; hotel
  stars/check-in/out/pets/amenities/structured hours, movie
  certificate/language/country/production/seasons/episodes,
  music genre/tracks/track durations, podcast episode/
  season/author/listen URL, article words/language/ISSN/
  paywall-or-free access, job hours/industry/occupation,
  person nationality/profile, organisation founder/profile,
  event doors/capacity/places-left/free/language, review
  date/pros/cons, government-service apply/phone/audience,
  medical risk factor/cause, drug form/route/warning/maker
  and product size/return window are stated facts.
- **Chunk context**: a footnote/reference/abbreviation list
  splits by entry repeating its heading (no markerless
  continuations).
- **Citation folding**: the new place/acronym/shortening/
  transliteration/compound families fold as presentation —
  still `match: "normalized"`, never claimed exact; a
  different city/institution proves nothing.

## Evidence

- Failing-first: `tests/test_p40_extract_rag.py` (10 tests)
  — **10 failed** on base `a3f86896`; after the batch
  **10 passed**.
- Neighbours (isolated, `--cached-embeddings`, scratch
  `/dev/shm/s40ext`): P17–P40 extract-RAG **385 passed**
  (P39's 375 + 10 new); rag + OPT-4 + legacy RAG +
  deep-knowledge + document + review-tools +
  deep-extraction + structured-extract + multimodal +
  explicit-selection + phase2 hybrid + knowledge-export +
  legacy URL-ingest ownership + P40 **345 passed**.
- Real-Chroma probe (ephemeral collection, 12 documents):
  `aurangabad fort`, `atm nearby`, `pdf file`,
  `lpg cylinder`, `nri account`, `irctc ticket`,
  `sbi account`, `signin page`, `offline mode`,
  `goodnight message`, `faizabad station` and `chem lab`
  queries each fetched (prefilter clause against real
  Chroma) and scored the sambhajinagar / automated-teller /
  portable-document / liquefied-petroleum / non-resident /
  IRCTC-expansion / state-bank / sign-in / off-line /
  good-night / ayodhya / chemistry-laboratory chunk.
- Ruff: changed backend files + new test file carry 25
  findings, the same count as the base backend files
  (pre-existing PLW0602/03, PLC0415, TRY300, B905,
  PLR0912/13/17; `_normalize_quote` gained the PLR0912
  noqa its sibling folders carry).

## Leftovers (honest)

- Simplified/Traditional Chinese and Arabic definite-article
  stemming stay unfolded (P29–P39 record). Ambiguous
  abbreviations (st/rd/no/sat/sun, apt, pc, `in`/`mi` units,
  `mum`/`mom`, `bday`, `nr`/`sec`/`ph` alone, `pg`, `bed`,
  fd/rd/ca, `w/o` wife-of, `ac`, `col`, `eng`, `bio`,
  `ml`, `ai`, `ev`, `sim`, `png`), decade/century, biweekly,
  tonne/ton and unit conversions do not fold. Two-digit
  years (`16/12/26`) do not fold — the century is a guess.
  General synonyms (cab/taxi, lift/elevator, chemist/
  pharmacy, chai/tea, roti/chapati) stay unfolded: spelling
  and stated-name folding, not a thesaurus.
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
