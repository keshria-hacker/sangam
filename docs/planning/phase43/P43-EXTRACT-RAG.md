# P43-EXTRACT-RAG — renamed places continued (MP/Gujarat/Rajasthan/UP/Goa old names, Stalingrad/Batavia/Kampuchea/Byzantium/Edo/Canton), food transliterations, Indian everyday acronyms, joined/spaced compounds; scholarly/DC metadata identity (arXiv/patent/report/dissertation/coverage/relation/source/author institution), image-map area links in markdown, `<menu>` list structure, checkbox/radio value + unlabelled state, structured course/product/restaurant fields; labelled-entry/bank-statement chunk context (2026-12-17)

Branch `p43-extract`, base `155e4657` (Phase 42 complete).
Counts 729/4/0 unchanged (verified from
FEATURE_TRACEABILITY.json: 729 Implemented / 4 Partially /
0 not, of 733); language held (search/extraction
correctness for text already stored, not UI i18n); flagged
untouched; local only, no push/packaging, coordinator
merges and consolidates main docs.
No route/tool/step/table/Alembic shape change and no JS
change, so first-load is untouched. No JS rendering is
faked: metadata, map areas, menu items, form state and
structured fields read what the page/document published;
an empty mount shell and a private Order shell still
refuse (pinned). SSRF/privacy boundaries preserved:
nothing new is fetched (map areas state as links, never
followed; a `javascript:` area stays out), and hidden/
password/file values and button chrome still never
surface.

## Audit (probed in code before claiming a gap)

- **Renamed places, continued**: saugor/sagar,
  hoshangabad/narmadapuram, bhilsa/vidisha, amdavad/
  ahmedabad, bhaunagar/bhavnagar, junagarh/junagadh,
  kotah/kota, ulwar/alwar, bhurtpore/bharatpur,
  lakhnao/lucknow, akbarabad/agra, bareli/bareilly,
  muttra/mathura, dharmshala/dharamshala, aijal/aizawl,
  pataliputra/patna, tatanagar/jamshedpur, kataka/
  cuttack, bhuvaneswar/bhubaneswar, orugallu/warangal,
  indur/nizamabad, tirupathi/tirupati,
  rajamahendravaram/rajahmundry, madhurai/madurai,
  davanagere/davangere, udipi/udupi, dharwar/dharwad,
  bagalkote/bagalkot, panjim/panaji, madgaon/margao,
  mapuca/mapusa, karikal/karaikal, stalingrad/volgograd,
  batavia/jakarta, kampuchea/cambodia, byzantium/
  istanbul, edo/tokyo, canton/guangzhou, katmandu/
  kathmandu and thimpu/thimphu scored with the place
  term unmatched (coverage 0.67; the P38–P42 lists
  stopped earlier). Karnavati (proposed, not official),
  Marwar/Mewar (regions), Hampi/Vijayanagara (site vs
  empire) and saigon/ceylon/persia/holland stay out
  (P41 record).
- **Food transliterations**: chhole/chole, daal/dal,
  gobhi/gobi, mooli/muli, pao/pav, missal/misal,
  pohe/poha, uppuma/upma, kheema/keema, kabab/kebab,
  pakoda/pakora, bhajia/bhajiya, rabdi/rabri, faluda/
  falooda, chhas/chaas and sharbat/sherbet were
  unmatched. Chai/tea, rajma-chawal/rice and other
  general synonyms stay out (P42 record).
- **Indian everyday acronyms**: hsrp/rac/gnwl/uan/esic/
  esi/cghs/bpl/apl/ews/obc/gstin/llpin/noc/ckyc/npa/
  kcc/mgnrega/nrega/pds/anm/phc/chc/ipd/nicu/picu/hdu/
  eeg/usg/cbc/lft/kft/rft/tsh/pmjay scored incompletely
  against their expansions (high security registration
  plate, reservation against cancellation, below poverty
  line, no objection certificate…). A second defect hid
  inside GSTIN: the GST phrase inside the GSTIN phrase
  appended "gst" mid-phrase and broke the longer match,
  so a GSTIN document never stated `gstin` (coverage
  0.875). `sc`/`st`/`tan`/`din`/`fps`/`asha` stay out —
  rival readings (saint/street, a colour, a noise,
  frames per second, a name).
- **Compounds**: handwash/facewash/bodywash/dishwash/
  headphone/dustbin/dumbbell/shuttlecock/suitcase/
  bandaid/saucepan/buttermilk/jaljeera/sugarcane/
  watermelon/muskmelon/pineapple/beetroot/wheatgrass/
  xray did not meet their spaced spellings.
- **Extraction dishonesty/drops (P42 leftovers closed)**:
  image-map area links stated in the links list only,
  never in markdown; a `<menu>` lost its list structure
  and stated as loose paragraphs; a checkbox/radio's
  published value vanished ("Berth: checked" did not say
  Lower or Upper) and an unlabelled checked control
  vanished whole. Citation arXiv/patent/technical-report
  numbers, dissertation name/institution, author
  institution (repeated per author, first-wins dropped
  co-authors') and DC coverage/relation/source were
  dropped from metadata (citation volume/issue/pages/
  ISSN/ISBN/publisher/section already kept — audited,
  not repeated). `<noscript>` fallback stays unstated
  (P34 record: it duplicates served content or is a JS
  notice; the shell fallback path already reads genuine
  no-JS content).
- **Structured drops**: a Course dropped its credential
  awarded and time required (and `P6W` stated raw — the
  duration reader had no weeks); a Product dropped
  pattern/country of origin/release/production dates/
  accessory-for; a Restaurant's `acceptsReservations:
  "Yes"` (the schema.org text spelling) read as no
  reservations, and its published email/geo dropped.
  Recipe/JobPosting/HowTo fields already state honestly
  — audited, no defect.
- **Chunk context loss**: an exam (Q1./Question N:), a
  syllabus (Unit N:), a book (Chapter/Page N:), an
  invoice (Item N:), a marksheet (Subject N:), a workout
  (Set N:), a changelog (Version N.0:), fees (Class N:),
  a timetable (Period N:), lectures/episodes/slides,
  rules/articles/sections/clauses/paras, a Week/Month
  plan and a bank statement (DD/MM/YYYY lines) split
  mid-entry, orphaning the continuation. Verse/shloka,
  passenger, medication, dialogue, step, round/level,
  footnote and numbered lists already split at entry
  boundaries — audited, no defect.
- **Citation refusal**: quotes differing only in the new
  place/food/acronym/compound spellings were refused.

## What landed

- **Renamed places**: the forty place pairs above join
  the alias families (prefilter spells both sides
  through the variant terms, verified in the pairs test).
  One neighbour pin rolled: `tokenize("İstanbul")` now
  carries its byzantium alias beside constantinople
  (P26 test, intent preserved, compared sorted because
  alias order is set order).
- **Food transliterations/compounds**: the sixteen
  spelling families above join the aliases; hand|wash,
  face|wash, body|wash, dish|wash, head|phone, dust|bin,
  dumb|bell, shuttle|cock, suit|case, band|aid,
  sauce|pan, butter|milk, jal|jeera, sugar|cane,
  water|melon, musk|melon, pine|apple, beet|root,
  wheat|grass and x|ray join the space compounds,
  prefilter-spelled for both spellings.
- **Acronyms**: HSRP/RAC/GNWL/UAN/ESIC/ESI/CGHS/BPL/
  APL/EWS/OBC/GSTIN/LLPIN/NOC/CKYC/NPA/KCC/MGNREGA/
  NREGA/PDS/ANM/PHC/CHC/IPD/NICU/PICU/HDU/EEG/USG/CBC/
  LFT/KFT/RFT/TSH/PMJAY join the acronym expansions,
  official "and" forms and centre/center spellings
  included. Acronym phrases now match longest-first, so
  a shorter phrase inside a longer one (GST inside
  GSTIN, ESI inside ESIC, NREGA inside MGNREGA) cannot
  break the longer match.
- **Metadata**: `arxiv_id`, `patent_number`,
  `technical_report_number`, `dissertation`,
  `dissertation_institution`, `author_institution`
  (all authors', comma-joined), `coverage`, `relation`
  and `source` join the metadata shape (empty when the
  page publishes none), beside the existing doi/journal/
  volume/issue/pages/issn/isbn/publisher/section.
- **Map/menu/form honesty**: image-map areas state as
  labelled links in markdown beside the map image (a
  non-http area stays out); a `<menu>` renders and
  collects as the list it is, nested menus included; a
  checkbox/radio states its published value with its
  state ("Berth: Lower (checked)"), the HTML-default
  `on` value states as state alone, and an unlabelled
  control states its value/state with no label invented.
- **Structured honesty**: course credential and time
  required (ISO-8601 weeks read as plain words, `P6W` →
  "6 weeks"), product pattern/country of origin/
  release/production dates/accessory-for, and restaurant
  reservations (Yes/No text spellings stated both ways),
  email and geo are stated facts, as published.
- **Chunk context**: a labelled numbered entry list
  (Question/Unit/Chapter/Item/Subject/Set/Class/Period/
  Lecture/Episode/Page/Slide/Rule/Article/Section/
  Clause/Para/Week/Month N:), a QN. exam list, a
  Version N.N changelog and a DD/MM/YYYY bank statement
  split by entry repeating its heading (no
  questionless/unitless/dateless continuations); a clean
  entry list only, like the P40–P42 families.
- **Citation folding**: the new place/food/acronym/
  compound families fold as presentation — still
  `match: "normalized"`, never claimed exact; a
  different city proves nothing.

## Evidence

- Failing-first: `tests/test_p43_extract_rag.py` (10
  tests) — **9 failed / 1 passed** on base `155e4657`
  (the shell-refusal pin already held); after the batch
  **10 passed**.
- Neighbours (isolated, `--cached-embeddings`, scratch
  `/dev/shm/p43ext`): P17–P43 extract-RAG **416 passed**
  (P42's 406 + 10 new; first run 415 passed / 1 failed —
  the P26 İstanbul tokenize pin, rolled above and
  re-verified in the 416); rag + OPT-4 + legacy RAG +
  deep-knowledge + document + review-tools +
  deep-extraction + structured-extract + multimodal +
  explicit-selection + phase2 hybrid + knowledge-export +
  legacy URL-ingest ownership + P43 **344 passed / 1
  error** (the error was `database or disk is full` from
  parallel batches filling the 800 MB `/dev/shm`; the
  affected deep-extraction file re-run alone: **19
  passed**, so 345 distinct tests green).
- Real-Chroma probe (ephemeral collection, 16 documents):
  `saugor town`, `hoshangabad river`, `jamshedpur steel`,
  `byzantium walls`, `chhole bhature`, `dal makhani`,
  `hsrp plate`, `rac ticket`, `bpl card`, `noc bank`,
  `phc village`, `cbc report`, `handwash bottle`,
  `buttermilk glass` and `xray report` queries each
  fetched (prefilter clause against real Chroma) and
  scored the sagar / narmadapuram / tatanagar / istanbul /
  chole / daal / high-security-registration /
  reservation-against-cancellation / below-poverty-line /
  no-objection / primary-health-centre /
  complete-blood-count / hand-wash / butter-milk / x-ray
  chunk at coverage 1.0 (15/15).
- Ruff: changed backend files carry 25 findings, the
  same count P42 recorded for the base backend files
  (pre-existing); new/rolled test files clean.

## Leftovers (honest)

- Simplified/Traditional Chinese and Arabic definite-
  article stemming stay unfolded (P29–P42 record).
  Ambiguous abbreviations (st/rd/no/sat/sun, apt, pc,
  `in`/`mi` units, `mum`/`mom`, `bday`, `nr`/`ph` alone,
  `pg`, `bed`, fd/rd/ca, `w/o` wife-of, `ac`, `col`,
  `eng`, `bio`, `ml`, `ai`, `ev`, `sim`, `png`, `ram`,
  `rom`, `wifi`, `led`, `wan`, `sc`, `tan`, `din`,
  `fps`, `asha`, `wl`), decade/century, biweekly,
  tonne/ton and unit conversions do not fold. Two-digit
  years (`16/12/26`) do not fold — the century is a
  guess. Multi-word/historical place names (saigon/ho
  chi minh, ceylon/sri lanka, persia/iran, holland/
  netherlands, port blair/sri vijaya puram, leningrad/
  saint petersburg) and general synonyms (cab/taxi,
  lift/elevator, chemist/pharmacy, chai/tea, roti/
  chapati, salary slip/pay slip, cibil/credit score)
  stay unfolded: spelling and stated-name folding, not
  a thesaurus.
- A form control with no label/name/placeholder still
  renders its value/options without a stated label (now
  including checkbox/radio value/state); button text
  stays chrome. `<noscript>` fallback is not stated in
  article markdown (P34 record / duplicate-or-notice).
  Markdown entities and backslash escapes stay as
  written in extraction. Multi-paragraph section
  continuation chunks still rely on `section_title`
  metadata (P32 record). A transcript/agenda/diary entry
  wrapped onto an unindented non-entry line still splits
  generically (clean entry lists only, like reference
  lists). A metadata track and theme-color/manifest/
  icon/generator meta stay unstated (machine/chrome
  data, not reader content). OpenGraph product/book/
  music/video sub-fields (`product:price:amount` etc.)
  stay unstated — no consumer reads them yet.
- Extraction still has no JS rendering; live leg
  unexercised (no live fetch here).
