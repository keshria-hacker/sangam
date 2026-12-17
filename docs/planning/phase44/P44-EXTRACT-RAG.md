# P44-EXTRACT-RAG — renamed places continued (Maharashtra/Gujarat/Rajasthan/Punjab/Haryana/Uttarakhand/Bihar/Bengal/Assam/Kerala/Tamil old names, Bangladesh renames, Tiflis/Erivan/Frunze/Stalinabad/Tsaritsyn, Kyiv/Kharkiv/Odesa/Lviv, old China spellings, Danzig/Breslau/Konigsberg/Reval/Wilno/Cracow/Praha/Warszawa), food transliterations, Indian everyday acronyms, joined/spaced compounds; DC/scholarly metadata identity (contributor/format/identifier/type, book/series/edition, abstract/fulltext links, report institution/patent country), multi-image figures, dl>div definition structure, disabled fieldset/option/optgroup + option value/label honesty, structured job/course/book/dataset/person/organisation fields; labelled-entry/bank-statement chunk context (2026-12-17)

Branch `p44-extract`, base `55209769` (Phase 43 complete).
Counts 729/4/0 unchanged (verified from
FEATURE_TRACEABILITY.json: 729 Implemented / 4 Partially /
0 not, of 733); language held (search/extraction
correctness for text already stored, not UI i18n); flagged
untouched; local only, no push/packaging, coordinator
merges and consolidates main docs.
No route/tool/step/table/Alembic shape change and no JS
change, so first-load is untouched. No JS rendering is
faked: metadata, figure images, definition groups, form
state and structured fields read what the page/document
published; an empty mount shell and a private Order shell
still refuse (pinned). SSRF/privacy boundaries preserved:
nothing new is fetched (abstract/fulltext addresses state
as resolved links like pdf_url, never followed; a
`javascript:` fulltext address stays out), no form is
submitted, and hidden/password/file values and button
chrome still never surface.

## Audit (probed in code before claiming a gap)

- **Renamed places, continued**: sholapur/solapur,
  nasik/nashik, ahmednagar/ahilyanagar, broach/bharuch,
  cambay/khambhat, ajmere/ajmer, jeypore/jaipur,
  ferozepore/ferozepur, jullundur/jalandhar, hissar/hisar,
  sonepat/sonipat, hardwar/haridwar, mussorie/mussoorie,
  chapra/chhapra, maldah/malda, srirampur/serampore,
  sibsagar/sivasagar, coorg/kodagu, kovai/coimbatore,
  kadalur/cuddalore, ujjayini/ujjain, gwaliyar/gwalior,
  nimach/neemuch, chittagong/chattogram, comilla/cumilla,
  barisal/barishal, jessore/jashore, tiflis/tbilisi,
  erivan/yerevan, frunze/bishkek, stalinabad/dushanbe,
  tsaritsyn/volgograd, kiev/kyiv, kharkov/kharkiv,
  odessa/odesa, lvov/lviv, nanking/nanjing,
  chungking/chongqing, amoy/xiamen, foochow/fuzhou,
  tientsin/tianjin, mukden/shenyang, danzig/gdansk,
  breslau/wroclaw, konigsberg/kaliningrad, reval/tallinn,
  wilno/vilnius, cracow/krakow, praha/prague and
  warszawa/warsaw scored with the place term unmatched
  (coverage 0.5; the P38–P43 lists stopped earlier).
  Islamabad/Anantnag stays out — a rival capital the
  short form cannot settle.
- **Food transliterations**: khichri/khichdi, alu/aloo,
  pyaz/pyaaz, dhania/dhaniya, amchoor/amchur,
  shira/sheera, khir/kheer, sondesh/sandesh, loochi/luchi,
  aviyal/avial, aappam/appam, pittu/puttu, ilish/hilsa,
  pulav/pulao, kachauri/kachori, gujia/gujiya and
  tahri/tehri were unmatched. Regional synonyms
  (golgappa/pani puri, chakli/murukku) stay out — spelling
  folding, not a thesaurus (P42/P43 record).
- **Indian everyday acronyms**: imps/rtgs/micr/tcs/hsn/
  cin/roc/mca/ugc/aicte/naac/nta/cuet/clat/icds/nhm/nhai/
  fci/nabard/sidbi/drdo/ongc/bhel/epfo/pmay/apy/idv/ncb/
  rrb/ibps/vpa/nach/ecs scored incompletely against their
  expansions (immediate payment service, registrar of
  companies, university grants commission, food
  corporation of india…). EPFO contains the EPF phrase;
  the P43 longest-phrase-first match keeps it whole.
  `gate`/`cat`/`mat` stay out — rival readings (a gate,
  an animal, a mat).
- **Compounds**: earphone/earbud/powerbank/mousepad/
  webcam/pendrive/memorycard/simcard/debitcard/
  creditcard/giftcard/boardingpass/idcard/rationcard/
  pressurecooker/washingmachine/ceilingfan/tablefan/
  exhaustfan/waterpurifier/icecream/coldcoffee/
  peanutbutter/coconutwater/lunchbox/tiffinbox/storybook/
  comicbook/hairfall/weightloss/bloodtest/bloodsugar/
  heartrate did not meet their spaced spellings.
- **Extraction dishonesty/drops**: DC contributor (repeated
  per contributor, first-wins would drop co-contributors),
  format, identifier and type, citation book/series title,
  edition, abstract/fulltext addresses, technical-report
  institution and patent country were dropped from
  metadata (doi/journal/volume/issue/pages/ISSN/ISBN/
  publisher/section/arXiv/patent/report/dissertation/
  coverage/relation/source already kept — audited, not
  repeated). A figure's second image stated in the images
  list only, never in markdown; a `<dl><div><dt>…` group
  (valid HTML) vanished whole from markdown and lists; a
  disabled fieldset's controls read as enabled choices, a
  checkbox/radio's required/disabled/help state vanished
  beside its P43 value/state, and a select's disabled
  option/optgroup and published option values read as
  plain available choices — with loose options stated
  after a later optgroup, out of published order, and a
  label-only option dropped whole.
- **Structured drops**: a JobPosting dropped direct-apply,
  start date, incentive and clearance/physical/sensory/
  commitment requirements; a Course its prerequisites,
  financial-aid eligibility and instance location; a Book
  its editor/genre/abridged/series (an abridged edition
  read as the full text); a Dataset its version/
  identifier/keywords/size/technique/funder/catalog and
  access (a closed dataset read as open); a Person birth/
  death place and date, membership and occupation; an
  Organisation legal name/parent/founding place/
  dissolution/area served/award/knowledge — a shell
  stating only those was refused whole. A named place with
  an address stated only its name in these fields, unlike
  an Event location. Recipe/HowTo/Event/Product fields
  already state honestly — audited, no defect.
- **Chunk context loss**: a play (Act/Scene N:), a book
  (Part/Volume/Book N:), a course (Module/Lesson/Topic/
  Exercise/Example N:), a paper (Figure/Table/Equation/
  Theorem N:), a report (Appendix/Annexure N:), a case
  (Exhibit/Schedule/Case N:), a judgment (Paragraph N:),
  a song (Verse N:), an exam (Answer/Solution N:), orders/
  support/bugs/work (Order/Ticket/Issue/Task N:), results
  (Quarter/Year N:), a route/clinic/changelog (Stop/
  Visit/Release N:) and a bank statement (01-Jan-2026 /
  01 Jan 2026 lines) split mid-entry, orphaning the
  continuation. The P40–P43 entry families already split
  at entry boundaries — audited, no defect.
- **Citation refusal**: quotes differing only in the new
  place/food/acronym/compound spellings were refused.

## What landed

- **Renamed places**: the fifty place pairs above join
  the alias families (prefilter spells both sides through
  the variant terms, verified in the pairs test and the
  real-Chroma probe).
- **Food transliterations/compounds**: the seventeen
  spelling families above join the aliases; ear|phone,
  ear|bud, power|bank, mouse|pad, web|cam, pen|drive,
  memory|card, sim|card, debit|card, credit|card,
  gift|card, boarding|pass, id|card, ration|card,
  pressure|cooker, washing|machine, ceiling|fan,
  table|fan, exhaust|fan, water|purifier, ice|cream,
  cold|coffee, peanut|butter, coconut|water, lunch|box,
  tiffin|box, story|book, comic|book, hair|fall,
  weight|loss, blood|test, blood|sugar and heart|rate
  join the space compounds, prefilter-spelled for both
  spellings.
- **Acronyms**: IMPS/RTGS/MICR/TCS/HSN/CIN/ROC/MCA/UGC/
  AICTE/NAAC/NTA/CUET/CLAT/ICDS/NHM/NHAI/FCI/NABARD/
  SIDBI/DRDO/ONGC/BHEL/EPFO/PMAY/APY/IDV/NCB/RRB/IBPS/
  VPA/NACH/ECS join the acronym expansions, official
  "and"/"of" forms and centre/center, defence/defense
  spellings included; longest-phrase-first (P43) keeps
  EPFO whole against EPF.
- **Metadata**: `contributor` (all contributors',
  comma-joined), `format`, `identifier`, `book_title`
  (book or inbook title), `series_title`, `edition`,
  `abstract_url`, `fulltext_url` (resolved http links,
  stated never fetched; a script address stays out),
  `technical_report_institution` and `patent_country`
  join the metadata shape (empty when the page publishes
  none), beside the existing scholarly/DC identity;
  `dc.type` fills `type` when og:type is absent.
- **Figure/definition/form honesty**: every figure image
  states in markdown beside its caption (a picture's
  fallback img is not a second image); a dl>div group
  renders and collects as the definition list it is; a
  disabled fieldset states its legend as disabled and its
  controls carry the disabled note; a checkbox/radio
  states required/disabled/help beside its value/state; a
  select states published option values beside their text
  ("Pune (PNQ)"), disabled options/groups as disabled,
  label-only options by their label, all in published
  order with the cap's true total.
- **Structured honesty**: job direct-apply (yes/no),
  start, incentive, clearance/physical/sensory/commitment
  requirements; course prerequisites, financial-aid
  eligibility and instance location; book editor/genre/
  series and abridged (yes/no); dataset version/
  identifier/keywords/size/technique/funder/catalog and
  access (free/not free); person birth/death place and
  date, membership, occupation; organisation legal name/
  parent/founding place/dissolution/area served/award/
  knowledge are stated facts, as published. A named place
  with an address states both in these fields.
- **Chunk context**: a labelled numbered entry list
  (Act/Scene/Part/Module/Lesson/Topic/Exercise/Example/
  Figure/Table/Equation/Theorem/Appendix/Annexure/
  Exhibit/Schedule/Paragraph/Verse/Answer/Solution/Order/
  Ticket/Case/Issue/Task/Quarter/Year/Stop/Visit/Release/
  Volume/Book N:) and a DD-Mon-YYYY / DD Mon YYYY bank
  statement split by entry repeating its heading (no
  actless/moduleless/dateless continuations); a clean
  entry list only, like the P40–P43 families. A two-digit
  year still does not fold — the century is a guess.
- **Citation folding**: the new place/food/acronym/
  compound families fold as presentation — still
  `match: "normalized"`, never claimed exact; a different
  city proves nothing.

## Evidence

- Failing-first: `tests/test_p44_extract_rag.py` (11
  tests) — **10 failed / 1 passed** on base `55209769`
  (the shell-refusal pin already held); after the batch
  **11 passed**.
- Neighbours (isolated, `--cached-embeddings`, scratch
  `/dev/shm/p44ext`): P17–P44 extract-RAG **427 passed**
  (P43's 416 + 11 new); rag + OPT-4 + legacy RAG +
  deep-knowledge + document + review-tools +
  deep-extraction + structured-extract + multimodal +
  explicit-selection + phase2 hybrid + knowledge-export +
  legacy URL-ingest ownership + P44 **346 passed**.
- Real-Chroma probe (ephemeral collection, 20 documents):
  `solapur textile`, `ahilyanagar fort`, `jaipur pink`,
  `kodagu coffee`, `chattogram port`, `tbilisi old`,
  `kyiv river`, `nanjing river`, `gdansk port`,
  `khichdi ghee`, `hilsa curry`, `imps transfer`,
  `roc filing`, `ugc grant`, `fci godown`, `epfo office`,
  `pmay house`, `earphone case`, `powerbank cable` and
  `icecream mango` queries each fetched (prefilter clause
  against real Chroma) and scored the sholapur /
  ahmednagar / jeypore / coorg / chittagong / tiflis /
  kiev / nanking / danzig / khichri / ilish /
  immediate-payment-service / registrar-of-companies /
  university-grants-commission / food-corporation-of-india /
  employees-provident-fund-organisation /
  pradhan-mantri-awas-yojana / ear-phone / power-bank /
  ice-cream chunk at coverage 1.0 (20/20).
- Ruff: changed backend files carry 25 findings, the
  same count P43 recorded for the base backend files
  (pre-existing); new test file clean.

## Leftovers (honest)

- Simplified/Traditional Chinese and Arabic definite-
  article stemming stay unfolded (P29–P43 record).
  Ambiguous abbreviations (st/rd/no/sat/sun, apt, pc,
  `in`/`mi` units, `mum`/`mom`, `bday`, `nr`/`ph` alone,
  `pg`, `bed`, fd/rd/ca, `w/o` wife-of, `ac`, `col`,
  `eng`, `bio`, `ml`, `ai`, `ev`, `sim`, `png`, `ram`,
  `rom`, `wifi`, `led`, `wan`, `sc`, `tan`, `din`,
  `fps`, `asha`, `wl`, `gate`, `cat`, `mat`), decade/
  century, biweekly, tonne/ton and unit conversions do
  not fold. Two-digit years (`16/12/26`, `01-Jan-26`) do
  not fold — the century is a guess. Multi-word/
  historical place names (saigon/ho chi minh, ceylon/sri
  lanka, persia/iran, holland/netherlands, port blair/sri
  vijaya puram, leningrad/saint petersburg, islamabad/
  anantnag) and general synonyms (cab/taxi, lift/
  elevator, chemist/pharmacy, chai/tea, roti/chapati,
  salary slip/pay slip, cibil/credit score, golgappa/pani
  puri) stay unfolded: spelling and stated-name folding,
  not a thesaurus.
- A form control with no label/name/placeholder still
  renders its value/options without a stated label;
  button text stays chrome. A control inside a disabled
  fieldset's first legend states as disabled though HTML
  exempts it. A figure's non-image content beside an
  image (a table under a chart image) still states only
  through the no-image path. `<noscript>` fallback is not
  stated in article markdown (P34 record / duplicate-or-
  notice). Markdown entities and backslash escapes stay as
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
