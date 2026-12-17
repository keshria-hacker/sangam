# P45-EXTRACT-RAG — renamed places continued (old Indian spellings, Cabool/Candahar, European endonym/old names, Leopoldville/Tananarive/Habana/Chuquisaca), food transliterations, Indian everyday acronyms, joined/spaced compounds; details collapsed/expanded honesty, table summary, image longdesc stated as a link, FAQ suggested answers labelled, structured recipe/how-to/movie/product/review fields; labelled-entry/bank-statement chunk context (2026-12-17)

Branch `p45-extract`, base `3a724e71` (Phase 44 complete).
Counts 729/4/0 unchanged; language held (search/extraction
correctness for text already stored, not UI i18n); flagged
untouched; local only, no push/packaging, coordinator
merges and consolidates main docs.
No route/tool/step/table/Alembic shape change and no JS
change, so first-load is untouched. No JS rendering is
faked: details state, table summary, longdesc and
structured fields read what the page/document published;
an empty mount shell and a private Order shell still
refuse (pinned). SSRF/privacy boundaries preserved:
nothing new is fetched (a longdesc and a trailer address
state as links, never followed; a `javascript:` longdesc
stays out), no form is submitted, and a Person's gender
and an Organisation's tax/VAT identifiers stay unstated
(published or not, they are not reader content this
slice needs).

## Audit (probed in code before claiming a gap)

- **Renamed places, continued**: surrat/surat,
  dvaraka/dwarka, beekaneer/bikaner, oodypore/udaipur,
  jessulmer/jaisalmer, umritsar/amritsar,
  loodianah/ludhiana, umballa/ambala, paniput/panipat,
  mirut/meerut, allygurh/aligarh, goruckpore/gorakhpur,
  jhansee/jhansi, indoore/indore, bhopaul/bhopal,
  rutlam/ratlam, boorhanpoor/burhanpur, reewah/rewa,
  gya/gaya, bhaugulpore/bhagalpur, durbhunga/darbhanga,
  pooree/puri, sumbulpore/sambalpur,
  dibrooghur/dibrugarh, madura/madurai, velore/vellore,
  sikandarabad/secunderabad, nelloor/nellore,
  goontoor/guntur, kurnul/kurnool, cottayam/kottayam,
  dhulia/dhule, bhir/beed, cabool/kabul,
  candahar/kandahar, athina/athens, milano/milan,
  napoli/naples, venezia/venice, firenze/florence,
  torino/turin, genova/genoa, lisboa/lisbon,
  sevilla/seville, cordova/cordoba, wien/vienna,
  geneve/geneva, bruxelles/brussels,
  antwerpen/antwerp, brugge/bruges,
  helsingfors/helsinki, christiania/oslo, moskva/moscow,
  pressburg/bratislava, bucuresti/bucharest,
  beograd/belgrade, agram/zagreb, laibach/ljubljana,
  titograd/podgorica, leopoldville/kinshasa,
  tananarive/antananarivo, habana/havana and
  chuquisaca/sucre scored with the place term unmatched
  (coverage 0.67; the P38–P44 lists stopped earlier).
  Salisbury (a rival English city), gent (a gentleman)
  and peta (the organisation) stay out — rival readings
  the short form cannot settle.
- **Food transliterations**: biriani/biryani, qorma/korma,
  nehari/nihari, shaami/shami, galawati/galouti,
  qeema/keema, murg/murgh, karahi/kadai, bhoona/bhuna,
  tarka/tadka, zeera/jeera, ajowan/ajwain,
  kalaunji/kalonji, thoren/thoran, erisheri/erissery,
  koottu/kootu, idiappam/idiyappam, punukulu/punugulu,
  shondesh/sandesh, misti/mishti, pedha/peda,
  motichur/motichoor, gajjak/gajak, fulka/phulka,
  samoosa/samosa, vadai/vada, imarati/imarti,
  chatni/chutney, rayta/raita, papadum/papad,
  pappadam/papad, achaar/achar and murraba/murabba were
  unmatched. Regional synonyms (payesh/payasam,
  uppittu/upma) stay out — spelling folding, not a
  thesaurus (P42–P44 record).
- **Indian everyday acronyms**: irdai/trai/npci/gstn/
  cbdt/cbic/cag/niti/barc/ctet/kvs/nvs/nios/ignou/nsdl/
  cdsl/hudco/irfc/ntpc/iocl/hpcl/bpcl/nalco/mtnl/bsnl/
  pgimer/nimhans/icmr/iiser/iisc/cibil/pmkisan/pmjjby/
  pmsby/pmuy/pmfby/nrlm/jjm/dmrc/mmrda/cidco/mhada/dda/
  rera/pfrda/ibbi/nclt/nhb/rvnl scored incompletely
  against their expansions (insurance regulatory and
  development authority of india, goods and services tax
  network, central board of direct taxes…). GSTN
  contains the GST phrase and IISER's phrase contains
  IISC's as a prefix; the P43 longest-phrase-first match
  keeps both whole (the GSTIN lesson). `pan`/`tan`/`din`/
  `sail`/`nit` stay out — rival readings (a pan, a
  colour, a noise, a sail, a nit).
- **Compounds**: hairdryer/handsanitizer/facemask/
  safetypin/hairpin/nailcutter/nailpolish/lipbalm/
  facecream/bodylotion/hairoil/coconutoil/mustardoil/
  babypowder/bakingpowder/bakingsoda/rocksalt/
  brownsugar/gasstove/gascylinder/mixergrinder/
  airfryer/ricecooker/waterheater/aircooler/workbook/
  handbook/guidebook/cookbook/passbook/chequebook/
  logbook/yearbook/scrapbook/photoalbum/trainticket/
  busticket/buspass/gatepass/metrocard/smartcard/
  pancard/aadhaarcard/birthcertificate/masaladosa/
  butterchicken/chickencurry/fishcurry/dalfry/
  palakpaneer did not meet their spaced spellings.
  Pancard also collided with the P38 pan-card phrase
  expansion (the spaced side read as permanent account
  number card, the joined side as nothing) — the joined
  spelling now folds the same way in search and
  citations.
- **Extraction dishonesty/drops**: a closed `<details>`
  read as plain visible text and an open one was
  indistinguishable (a summaryless one had no heading at
  all); a table's `summary` attribute (its published
  description) was dropped from the table shape and
  markdown; an image's `longdesc` was dropped whole; a
  FAQ suggested answer beside an accepted one read as
  equally accepted. Table caption/footer, details/summary
  content, time/del/ins dates, address, meter/progress
  values, footnote markers and download/hreflang link
  facts already state honestly — audited, not repeated.
- **Structured drops**: a Recipe dropped cookingMethod
  and nutrition servingSize (the panel read as per whole
  dish); a HowTo its plain yield and performTime; a
  Movie its trailer; a Product a plain-string weight
  ("500 g", beside the QuantitativeValue shape), its
  seller and an AggregateOffer's offerCount (a five-
  seller range read as one seller's price); a Review
  its itemReviewed beside its own name and plain-string
  positive/negative notes (beside the ItemList shape).
  Recipe/HowTo/Event/Product/FAQ core fields already
  state honestly — audited, no defect.
- **Chunk context loss**: a course/work/sport/venue/
  medical/recipe/support/plan/school list (Level/Round/
  Stage/Phase/Sprint/Milestone/Requirement/Feature/
  Entry/Record/Session/Semester/Term/Match/Inning/Over/
  Lap/Floor/Room/Platform/Track/Lane/Dose/Ingredient/
  Instruction/Note/Warning/Comment/Post/Message/Goal/
  Priority/Group/Team/Grade/Division N:) and a bank
  statement (01.01.2026 / 2026/01/01 / Jan 01 2026
  lines) split mid-entry, orphaning the continuation.
  The P40–P44 entry families already split at entry
  boundaries — audited, no defect.
- **Citation refusal**: quotes differing only in the new
  place/food/acronym/compound spellings were refused.

## What landed

- **Renamed places**: the sixty-three place pairs above
  join the alias families (prefilter spells both sides
  through the variant terms, verified in the pairs test
  and the real-Chroma probe).
- **Food transliterations/compounds**: the thirty-three
  spelling families above join the aliases; hair|dryer,
  hand|sanitizer, face|mask, safety|pin, hair|pin,
  nail|cutter, nail|polish, lip|balm, face|cream,
  body|lotion, hair|oil, coconut|oil, mustard|oil,
  baby|powder, baking|powder, baking|soda, rock|salt,
  brown|sugar, gas|stove, gas|cylinder, mixer|grinder,
  air|fryer, rice|cooker, water|heater, air|cooler,
  work|book, hand|book, guide|book, cook|book,
  pass|book, cheque|book, log|book, year|book,
  scrap|book, photo|album, train|ticket, bus|ticket,
  bus|pass, gate|pass, metro|card, smart|card, pan|card,
  aadhaar|card, birth|certificate, masala|dosa,
  butter|chicken, chicken|curry, fish|curry, dal|fry
  and palak|paneer join the space compounds,
  prefilter-spelled for both spellings. The joined
  pancard folds to the permanent-account-number card
  phrase like the spaced spelling (P38).
- **Acronyms**: IRDAI/TRAI/NPCI/GSTN/CBDT/CBIC/CAG/
  NITI/BARC/CTET/KVS/NVS/NIOS/IGNOU/NSDL/CDSL/HUDCO/
  IRFC/NTPC/IOCL/HPCL/BPCL/NALCO/MTNL/BSNL/PGIMER/
  NIMHANS/ICMR/IISER/IISC/CIBIL/PMKISAN/PMJJBY/PMSBY/
  PMUY/PMFBY/NRLM/JJM/DMRC/MMRDA/CIDCO/MHADA/DDA/RERA/
  PFRDA/IBBI/NCLT/NHB/RVNL join the acronym expansions,
  official "and"/"of"/"for" forms and centre/center,
  aluminium/aluminum spellings included;
  longest-phrase-first (P43) keeps GSTN whole against
  GST and IISER whole against IISC.
- **Details/table/image honesty**: a details summary
  states "(collapsed)" or "(expanded)" as published (a
  summaryless details gets a "Details (collapsed/
  expanded)" heading), content still extracted; a
  table's summary joins the table shape (empty when the
  page publishes none) and states in markdown beside
  its caption; an image longdesc states in markdown as
  a "Long description" link and as `longdesc_url` in
  the images list (empty when unpublished or a script
  address), stated never fetched; a FAQ suggested
  answer states as "Suggested answer: …", never as the
  accepted one.
- **Structured honesty**: recipe cooking method and
  nutrition serving size; how-to yield and perform
  time; movie trailer (stated as a link, never
  fetched); product plain-string weight, seller and
  aggregate offer count; review item reviewed and
  plain-string good/bad notes are stated facts, as
  published.
- **Chunk context**: a labelled numbered entry list
  (Level/Round/Stage/Phase/Sprint/Milestone/
  Requirement/Feature/Entry/Record/Session/Semester/
  Term/Match/Inning/Over/Lap/Floor/Room/Platform/Track/
  Lane/Dose/Ingredient/Instruction/Note/Warning/
  Comment/Post/Message/Goal/Priority/Group/Team/Grade/
  Division N:) and a DD.MM.YYYY / YYYY/MM/DD /
  Mon DD YYYY bank statement split by entry repeating
  its heading (no levelless/matchless/dateless
  continuations); a clean entry list only, like the
  P40–P44 families. A two-digit year still does not
  fold — the century is a guess.
- **Citation folding**: the new place/food/acronym/
  compound families fold as presentation — still
  `match: "normalized"`, never claimed exact; a
  different city proves nothing, and a GST phrase
  without the network does not prove a GSTN quote
  (biriani folds to the P40 canonical biriyani, not
  biryani, so both spellings land together).

## Evidence

- Failing-first: `tests/test_p45_extract_rag.py` (11
  tests) — **10 failed / 1 passed** on base `3a724e71`
  (the shell-refusal pin already held); after the batch
  **11 passed**.
- Neighbours (isolated, `--cached-embeddings`, scratch
  `/dev/shm/p45ext`): P17–P45 extract-RAG **438 passed**
  (P44's 427 + 11 new); rag + OPT-4 + legacy RAG +
  deep-knowledge + document + review-tools +
  deep-extraction + structured-extract + multimodal +
  explicit-selection + phase2 hybrid + knowledge-export +
  legacy URL-ingest ownership + P45 **346 passed**.
- Real-Chroma probe (ephemeral collection, 20 documents):
  `surat textile`, `udaipur lake`, `amritsar temple`,
  `madurai temple`, `kabul river`, `venice canal`,
  `vienna river`, `oslo fjord`, `moscow river`,
  `kinshasa river`, `biryani raita`, `samosa chutney`,
  `irdai insurance`, `gstn portal`, `cbdt tax`,
  `ignou admission`, `ntpc power`, `iiser campus`,
  `hairdryer salon` and `masaladosa chutney` queries
  each fetched (prefilter clause against real Chroma)
  and scored the surrat / oodypore / umritsar / madura /
  cabool / venezia / wien / christiania / moskva /
  leopoldville / biriani / samoosa /
  insurance-regulatory-and-development-authority-of-
  india / goods-and-services-tax-network /
  central-board-of-direct-taxes /
  indira-gandhi-national-open-university /
  national-thermal-power-corporation /
  indian-institute-of-science-education-and-research /
  hair-dryer / masala-dosa chunk at coverage 1.0
  (20/20).
- Ruff: changed backend files carry 25 findings, the
  same count P44 recorded for the base backend files
  (pre-existing); new test file clean.

## Leftovers (honest)

- Simplified/Traditional Chinese and Arabic definite-
  article stemming stay unfolded (P29–P44 record).
  Ambiguous abbreviations (st/rd/no/sat/sun, apt, pc,
  `in`/`mi` units, `mum`/`mom`, `bday`, `nr`/`ph` alone,
  `pg`, `bed`, fd/rd/ca, `w/o` wife-of, `ac`, `col`,
  `eng`, `bio`, `ml`, `ai`, `ev`, `sim`, `png`, `ram`,
  `rom`, `wifi`, `led`, `wan`, `sc`, `tan`, `din`,
  `fps`, `asha`, `wl`, `gate`, `cat`, `mat`, `pan`,
  `sail`, `nit`), decade/century, biweekly, tonne/ton
  and unit conversions do not fold. Two-digit years
  (`16/12/26`, `01-Jan-26`) do not fold — the century
  is a guess. Multi-word/historical place names (saigon/
  ho chi minh, ceylon/sri lanka, persia/iran, holland/
  netherlands, port blair/sri vijaya puram, leningrad/
  saint petersburg, islamabad/anantnag) and general
  synonyms (cab/taxi, lift/elevator, chemist/pharmacy,
  chai/tea, roti/chapati, salary slip/pay slip, cibil/
  credit score, golgappa/pani puri) stay unfolded:
  spelling and stated-name folding, not a thesaurus.
  Salisbury/gent/peta stay out — rival readings.
- A details element inside an inline context still
  renders its summary/content without the collapsed/
  expanded state (block context only). A form control
  with no label/name/placeholder still renders its
  value/options without a stated label; button text
  stays chrome. A figure's non-image content beside an
  image still states only through the no-image path.
  `<noscript>` fallback is not stated in article
  markdown (P34 record / duplicate-or-notice). Markdown
  entities and backslash escapes stay as written in
  extraction. Multi-paragraph section continuation
  chunks still rely on `section_title` metadata (P32
  record). A transcript/agenda/diary entry wrapped onto
  an unindented non-entry line still splits generically
  (clean entry lists only, like reference lists). A
  metadata track and theme-color/manifest/icon/
  generator meta stay unstated (machine/chrome data,
  not reader content). OpenGraph product/book/music/
  video sub-fields stay unstated — no consumer reads
  them yet. A Person's gender and an Organisation's
  tax/VAT/DUNS/LEI identifiers stay unstated.
- Extraction still has no JS rendering; live leg
  unexercised (no live fetch here).
