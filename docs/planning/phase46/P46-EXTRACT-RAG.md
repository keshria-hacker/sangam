# P46-EXTRACT-RAG — renamed places continued (European endonym/old names, Elisabethville/Stanleyville/Gaberones, Singapura/Soerabaja/Bandoeng/Djokjakarta, Hankow/Dairen/Tsingtao/Swatow/Chefoo, Hanseong/Pusan/Inchon/Taegu/Kwangju/Taejon, Mogadiscio, old Indian spellings), food transliterations, Indian everyday acronyms, joined/spaced compounds; structured recipe/movie/TV/book/course/event/product/software/dataset/video/audio/music/game/service/organisation/person/review/claim fields, FAQ/QA answer provenance, ItemList position/order honesty, HowTo section/tip/direction/supply-cost honesty, open-dialog and download-link honesty, DC/scholarly metadata identity; labelled-entry/bank-statement chunk context (2026-12-17)

Branch `p46-extract`, base `4d7f0444` (Phase 45 complete).
Counts 729/4/0 unchanged; language held (search/extraction
correctness for text already stored, not UI i18n); flagged
untouched; local only, no push/packaging, coordinator
merges and consolidates main docs.
No route/tool/step/table/Alembic shape change and no JS
change, so first-load is untouched. (Extraction result
metadata gains the P46 identity keys below, like the
P41–P44 scholarly keys and P45's table summary/image
longdesc shape additions.) No JS rendering is faked:
structured fields, dialog state, download facts and
metadata read what the page/document published; an empty
mount shell and a private Order shell still refuse
(pinned). SSRF/privacy boundaries preserved: nothing new
is fetched (a recipe video, caption/thumbnail, install/
screenshot, claim appearance, answer and official
addresses state as links, never followed), no form is
submitted, and a Person's gender, family and body facts
and an Organisation's tax/VAT identifiers stay unstated
(published or not, they are not reader content this
slice needs).

## Audit (probed in code before claiming a gap)

- **Renamed places, continued**: roma/rome, oporto/porto,
  saragossa/zaragoza, majorca/mallorca, minorca/menorca,
  eivissa/ibiza, nizza/nice, berne/bern, lucerne/luzern,
  munchen/munich, koln/cologne, nurnberg/nuremberg,
  hannover/hanover, braunschweig/brunswick,
  kobenhavn/copenhagen, goteborg/gothenburg,
  trondhjem/trondheim, tammerfors/tampere, kovno/kaunas,
  memel/klaipeda, posen/poznan, stettin/szczecin,
  brunn/brno, klausenburg/cluj, temesvar/timisoara,
  jassy/iasi, uskub/skopje, philippopolis/plovdiv,
  salonika/thessaloniki, trebizond/trabzon, adalia/antalya,
  brussa/bursa, iconium/konya, dnipropetrovsk/dnipro,
  elisabethville/lubumbashi, stanleyville/kisangani,
  gaberones/gaborone, singapura/singapore,
  soerabaja/surabaya, bandoeng/bandung, samarang/semarang,
  djokjakarta/yogyakarta, hankow/wuhan, dairen/dalian,
  tsingtao/qingdao, swatow/shantou, chefoo/yantai,
  hanseong/seoul, pusan/busan, inchon/incheon, taegu/daegu,
  kwangju/gwangju, taejon/daejeon, jodhpore/jodhpur,
  puttiala/patiala, bhatinda/bathinda,
  hushiarpur/hoshiarpur, rohtuck/rohtak, kurnal/karnal,
  mooradabad/moradabad, seharunpore/saharanpur,
  furruckabad/farrukhabad, seetapore/sitapur, oonao/unnao,
  joanpore/jaunpur, mozuffarpore/muzaffarpur, haora/howrah,
  moorshedabad/murshidabad, julpigoree/jalpaiguri,
  dorjiling/darjeeling, kurrugpore/kharagpur,
  brahmapur/berhampur, bolangir/balangir, jajapore/jajpur,
  nagpore/nagpur, umravati/amravati, kolhapore/kolhapur,
  sattara/satara, julgaon/jalgaon, rutnagherry/ratnagiri,
  chittledroog/chitradurga, raichore/raichur, carwar/karwar,
  anantapoor/anantapur, nawanagar/jamnagar and
  mogadiscio/mogadishu scored with the place term unmatched
  (coverage 0.67; the P38–P45 lists stopped earlier).
  Bathurst (a rival Australian city), Bharat/Hindustan/
  Kashi/Prayag/Rajputana (alternate names and a region,
  not spellings) and Tshwane/Pretoria (municipality/city)
  stay out — rival readings the short form cannot settle.
- **Food transliterations**: suji/sooji, mung/moong,
  channa/chana, rajmah/rajma, tanduri/tandoori,
  jhunka/zhunka, chenna/chhena, hummous/hummus,
  tahina/tahini, szechwan/schezwan, khakhra/khakra,
  muthiya/muthia, undhiyo/undhiyu, qahwa/kahwa,
  shirmal/sheermal, vindalu/vindaloo, shakuti/xacuti,
  bibik/bebinca, khichuri/khichdi, sheekh/seekh,
  shammi/shami, phirni/firni, bundi/boondi, chiwda/chivda,
  gathia/gathiya, bhujiya/bhujia, namkin/namkeen,
  thalipith/thalipeeth, sarso/sarson, bajri/bajra,
  jowari/jowar, satoo/sattu, makana/makhana, thekuwa/thekua
  and balushai/balushahi were unmatched. Regional synonyms
  (makki/makai, patarveliya/patra, payesh/payasam) stay
  out — spelling folding, not a thesaurus (P42–P45 record).
- **Indian everyday acronyms**: cpcb/ngt/imd/hal/npcil/csir/
  icar/iari/ndri/gsi/nrsc/vssc/jipmer/ccras/iiit/nift/exim/
  ireda/nhpc/dfccil/dgca/iwai/cdac/stpi/meity/apeda/mpeda/
  dgft/ficci/cii/nclat/sfio/icai/icsi/nhrc/ncw/cic/cvc/cbi/
  nia/nsg/crpf/bsf/cisf/itbp/ndrf/ndma/pmgsy/pmjdy/nptel/
  inflibnet/ippb/ircon/krcl/bmrc/cmrl/kmrl/mrpl/nmdc/itdc/
  cbfc/ftii/bcci/aiff/nalsa/icfre/dae/anrf/tifr/prl/cdri/
  cftri/ngri/niot/incois/spcb/cgwb/grse/irel/ucil/ecil/
  icssr/ivri/cmfri/lpsc/aiia scored incompletely against
  their expansions (central pollution control board,
  national green tribunal, india meteorological
  department…). CPCB/SPCB share a phrase tail, IIIT
  contains IIT's institution shape and NCLAT sits beside
  NCLT; the P43 longest-phrase-first match keeps each
  whole. A PSU "Limited" the document drops still matches
  (HAL/NPCIL/KRCL/CMRL/KMRL/MRPL/IREL/ECIL, NHPC/UCIL/
  GRSE, IRCON's "Company"). bel/nic/bis/sac/wii/gail/
  mudra/amrut/rites/nfl/fsi/cwc stay out — rival readings
  (a name, a bag, a console, a gesture, a rite, a league,
  a floor-space index).
- **Compounds**: schoolbus/pencilbox/geometrybox/sketchbook/
  drawingbook/questionpaper/answerkey/answersheet/
  reportcard/timetable/keychain/shoulderbag/slingbag/
  totebag/travelbag/shoppingbag/paperbag/plasticbag/
  storeroom/guestroom/studyroom/poojaroom/doorbell/doormat/
  pillowcover/cushioncover/tablecloth/handtowel/bathtowel/
  broomstick/garbagebag/laundrybag/sewingmachine/matchbox/
  matchstick/flashlight/nightlamp/tablelamp/tubelight/
  powercut/extensionboard/switchboard/chargingcable/
  phonecover/screenguard/temperedglass/mobilecharger/
  solarpanel/watertank/borewell/handpump/foodprocessor/
  coffeemaker/electrickettle/waterfilter/deepfreezer/
  sandwichmaker/rollingpin/choppingboard/spicebox/masalabox
  and the food compounds pavbhaji/vadapav/puranpoli/
  solkadhi/rasmalai/gulabjamun/kalajamun/besanladdu/
  milkcake/mysorepak/gajarhalwa/masalatea/greentea/blacktea/
  blackcoffee/filtercoffee/sweetlassi/mangolassi/
  alooparatha/paneerparatha/dalmakhani/daltadka/chanamasala/
  eggcurry/muttoncurry/prawncurry/chickenfry/fishfry/
  roganjosh/dumaloo/kadhaipaneer/matarpaneer/shahipaneer/
  paneertikka/paneerbhurji/aloogobi/bainganbharta/mixveg/
  mushroommasala/chowmein/springroll/friedrice/hakkanoodles/
  chillichicken/lemonrice/curdrice/coconutrice/tomatorice/
  jeerarice/coconutchutney/tomatochutney/mintchutney/
  peanutchutney/mangopickle/lemonpickle/mixedpickle/
  sambarpowder/rasampowder/garammasala/chaatmasala/
  bananachips/jackfruitchips did not meet their spaced
  spellings.
- **Structured drops**: a Recipe dropped cholesterol/
  saturated/trans/unsaturated fat and its video; a Movie
  music/producer/editor/cinematographer/screenwriter/
  subtitles/award/family-friendly, a TVSeries its start/end
  dates; a Book award/rating/price; a Course its
  educational credential (beside the occupational spelling)
  and rating; an Event duration/work performed/sub-event;
  a Product audience/consumable-for/energy-efficiency
  scale; software author/publisher/install/screenshot/
  processor/countries/language/free access; a Dataset its
  variable units (a bare "Rainfall" for mm of rain); a
  VideoObject language/publisher/director/actor/genre/
  certificate/expiry/regions/caption/thumbnail; audio
  format/language/upload, music album/language/ISRC/lyrics,
  a game OS/category/price (and its play mode stated as a
  schema.org address), a service's hours, an organisation's
  department/member/funder/sponsor/brand/alternate name, a
  person's alternate name/honorifics/home/work place, a
  review's publisher/language/rating floor, and a
  ClaimReview's claim appearance address. Recipe/HowTo/
  Event/Product/FAQ core fields already state honestly —
  audited, no defect.
- **Provenance/order dishonesty**: FAQ/QA answers stated no
  author/date/upvotes/address and the question no asker/
  date/answer count, so a suggested answer by anyone read
  like the accepted one; an ItemList renumbered published
  positions by document order (inverting a descending
  list) and dropped its order; a HowTo section name and a
  supply's estimated cost dropped, and a HowToTip/
  HowToDirection numbered as steps, inventing an order.
- **HTML/metadata drops**: an open `<dialog>` read as plain
  page text (a closed one already stayed out); a download
  link's filename/hreflang/type stated in the links list
  only, never in markdown; DC/scholarly metadata dropped
  PMID/PMCID/journal abbreviation, DC audience/provenance/
  spatial/temporal/bibliographic/alternative/abstract/
  is-part-of/description, PRISM eISSN/subtitle/issue name
  (and its ISBN/edition/page spellings), EPrints
  publication/volume/page-range/ISSN/ISBN/publisher/
  institution/thesis-type/official address/type, citation
  section and article expiration. Details/table/longdesc/
  FAQ-suggested honesty (P45) already states — audited,
  not repeated.
- **Chunk context loss**: a school/work/software/ops/plan/
  finance/asset/medical/sport list (Problem/Point/Test/Bug/
  Story/Epic/Tutorial/Assignment/Quiz/Exam/Paper/Annex/
  Form/Field/Column/Row/Cell/Sheet/Line/Stanza/Season/
  Disc/Edition/Revision/Build/Patch/Hotfix/Commit/Branch/
  Tag/Node/Server/Cluster/Shard/Replica/Worker/Job/Run/
  Pipeline/Gate/Check/Control/Policy/Standard/Criterion/
  Objective/Deliverable/Program/Project/Account/Customer/
  Invoice/Payment/Transaction/Receipt/Shipment/Delivery/
  Return/Refund/Claim/Premium/Loan/Deposit/Withdrawal/
  Transfer/Balance/Statement/Ledger/Voucher/Batch/Lot/
  Serial/Asset/Device/Sensor/Meter/Reading/Sample/
  Specimen/Patient/Appointment/Prescription/Diagnosis/
  Treatment/Procedure/Surgery/Therapy/Workout/Rep/
  Kilometre/Mile/Heat/Race/Game/Foul/Penalty/Corner/Throw/
  Serve/Rally N:) and a bank statement (2026.01.01 /
  01-01-2026 / Thu 01 Jan 2026 / 1st January 2026 lines)
  split mid-entry, orphaning the continuation. The P40–P45
  entry families already split at entry boundaries —
  audited, no defect.
- **Citation refusal**: quotes differing only in the new
  place/food/acronym/compound spellings were refused. (The
  P45 dalfry compound had the same dal→daal seam this
  batch's dalmakhani exposed; both now fold to the daal
  form the spaced side already took.)

## What landed

- **Renamed places**: the eighty-six place pairs above join
  the alias families (prefilter spells both sides through
  the variant terms, verified in the pairs test and the
  real-Chroma probe).
- **Food transliterations/compounds**: the thirty-five
  spelling families above join the aliases; the 123
  school/home/kitchen/food compounds above join the space
  compounds, prefilter-spelled for both spellings.
- **Acronyms**: CPCB/NGT/IMD/HAL/NPCIL/CSIR/ICAR/IARI/NDRI/
  GSI/NRSC/VSSC/JIPMER/CCRAS/IIIT/NIFT/EXIM/IREDA/NHPC/
  DFCCIL/DGCA/IWAI/CDAC/STPI/MEITY/APEDA/MPEDA/DGFT/FICCI/
  CII/NCLAT/SFIO/ICAI/ICSI/NHRC/NCW/CIC/CVC/CBI/NIA/NSG/
  CRPF/BSF/CISF/ITBP/NDRF/NDMA/PMGSY/PMJDY/NPTEL/INFLIBNET/
  IPPB/IRCON/KRCL/BMRC/CMRL/KMRL/MRPL/NMDC/ITDC/CBFC/FTII/
  BCCI/AIFF/NALSA/ICFRE/DAE/ANRF/TIFR/PRL/CDRI/CFTRI/NGRI/
  NIOT/INCOIS/SPCB/CGWB/GRSE/IREL/UCIL/ECIL/ICSSR/IVRI/
  CMFRI/LPSC/AIIA join the acronym expansions, official
  "and"/"of"/"for"/"on"/"in" forms and centre/center,
  programme/program, export-import, Indo-Tibetan and
  Bangalore/Bengaluru spellings included, a dropped PSU
  "Limited" tolerated; longest-phrase-first (P43) keeps
  CPCB/SPCB, IIIT/IIT and NCLAT/NCLT whole.
- **Structured honesty**: recipe cholesterol/fat kinds and
  video (stated as a link, never fetched); movie music/
  producer/editor/cinematographer/screenwriter/subtitles/
  award/family-friendly and TV start/end; book award/
  rating/price; course educational credential and rating;
  event duration/work performed/sub-event; product
  audience/consumable-for/energy-efficiency scale;
  software author/publisher/install/screenshot/processor/
  countries/language/free; dataset variable units; video
  language/publisher/director/actor/genre/certificate/
  expiry/regions/caption/thumbnail (links, never fetched);
  audio format/language/upload; music album/language/ISRC/
  lyrics; game OS/category/price and a plain-word play
  mode; service hours; organisation department/member/
  funder/sponsor/brand/alternate name; person alternate
  name/honorifics/home/work place (family/body/gender stay
  unstated); review publisher/language/rating floor;
  claim appearance address (link, never fetched) are
  stated facts, as published.
- **Provenance/order honesty**: a FAQ/QA question states
  its asker/date/answer count/upvotes and each answer its
  author/date/upvotes/address beside its text (a suggested
  answer still states as suggested, P45); an ItemList keeps
  published positions and states its order as a word; a
  HowTo section name heads its steps, a supply states its
  estimated cost, and a tip/direction states labelled,
  never numbered as a step.
- **Dialog/link/metadata honesty**: an open dialog states
  as "Dialog (open)" with its content (a closed dialog
  stays out); a download link states its filename/
  language/type in markdown beside the link; metadata
  gains pmid/pmcid/journal_abbreviation/audience/
  provenance/spatial_coverage/temporal_coverage/
  bibliographic_citation/alternative_title/abstract/
  is_part_of/eissn/subtitle/issue_name/thesis_type/
  official_url (resolved, never fetched)/expiration, and
  DC description, EPrints publication/volume/pages/ISSN/
  ISBN/publisher/institution/type, PRISM ISBN/edition/
  pages, and citation section join the existing identity
  fallbacks (empty when unpublished).
- **Chunk context**: a labelled numbered entry list (the
  100 labels above) and a YYYY.MM.DD / DD-MM-YYYY /
  weekday / ordinal bank statement split by entry
  repeating its heading (no problemless/quizless/dateless
  continuations); a clean entry list only, like the
  P40–P45 families. A two-digit year still does not fold
  — the century is a guess, and no day/month order is
  interpreted for the dash spelling.
- **Citation folding**: the new place/food/acronym/
  compound families fold as presentation — still
  `match: "normalized"`, never claimed exact; a different
  city proves nothing, and a state-board phrase does not
  prove a central-board quote (dal/veg compounds fold to
  the P43 daal/vegetarian forms).

## Evidence

- Failing-first: `tests/test_p46_extract_rag.py` (14
  tests) — **13 failed / 1 passed** on base `4d7f0444`
  (the shell-refusal pin already held); after the batch
  **14 passed**.
- Neighbours (isolated, `--cached-embeddings`, scratch
  `/dev/shm/p46e`): P17–P46 extract-RAG **452 passed**
  (P45's 438 + 14 new); rag + OPT-4 + legacy RAG +
  deep-knowledge + document + review-tools +
  deep-extraction + structured-extract + multimodal +
  explicit-selection + phase2 hybrid + knowledge-export +
  legacy URL-ingest ownership + P46 **349 passed**.
- Real-Chroma probe (ephemeral collection, 46 documents):
  `rome river`, `munich river`, `copenhagen harbour`,
  `poznan river`, `thessaloniki harbour`,
  `lubumbashi river`, `singapore harbour`, `wuhan river`,
  `qingdao coast`, `busan harbour`, `jodhpur fort`,
  `howrah station`, `darjeeling hills`, `nagpur market`,
  `sooji halwa`, `moong dal`, `tandoori chicken`,
  `khakra snack`, `cpcb circular`, `ngt order`,
  `csir laboratory`, `gsi map`, `iiit campus`,
  `dgca circular`, `nclat order`, `cbi report`,
  `pmgsy road`, `bcci match`, `schoolbus route`,
  `questionpaper exam`, `timetable class`,
  `storeroom shelf`, `doorbell gate`,
  `sewingmachine thread`, `flashlight torch`,
  `powercut evening`, `solarpanel roof`,
  `watertank terrace`, `pavbhaji plate`, `rasmalai bowl`,
  `masalatea cup`, `alooparatha plate`,
  `dalmakhani bowl`, `eggcurry bowl`, `chowmein plate`
  and `garammasala packet` queries each fetched
  (prefilter clause against real Chroma) and scored the
  roma / munchen / kobenhavn / posen / salonika /
  elisabethville / singapura / hankow / tsingtao / pusan /
  jodhpore / haora / dorjiling / nagpore / suji / mung /
  tanduri / khakhra / central-pollution-control-board /
  national-green-tribunal /
  council-of-scientific-and-industrial-research /
  geological-survey-of-india /
  indian-institute-of-information-technology /
  directorate-general-of-civil-aviation /
  national-company-law-appellate-tribunal /
  central-bureau-of-investigation /
  pradhan-mantri-gram-sadak-yojana /
  board-of-control-for-cricket-in-india / school-bus /
  question-paper / time-table / store-room / door-bell /
  sewing-machine / flash-light / power-cut / solar-panel /
  water-tank / pav-bhaji / ras-malai / masala-tea /
  aloo-paratha / dal-makhani / egg-curry / chow-mein /
  garam-masala chunk at coverage 1.0 (46/46).
- Ruff: changed backend files carry 25 findings, the
  same count P45 recorded for the base backend files
  (pre-existing); new test file clean.

## Leftovers (honest)

- Simplified/Traditional Chinese and Arabic definite-
  article stemming stay unfolded (P29–P45 record).
  Ambiguous abbreviations (st/rd/no/sat/sun, apt, pc,
  `in`/`mi` units, `mum`/`mom`, `bday`, `nr`/`ph` alone,
  `pg`, `bed`, fd/rd/ca, `w/o` wife-of, `ac`, `col`,
  `eng`, `bio`, `ml`, `ai`, `ev`, `sim`, `png`, `ram`,
  `rom`, `wifi`, `led`, `wan`, `sc`, `tan`, `din`,
  `fps`, `asha`, `wl`, `gate`, `cat`, `mat`, `pan`,
  `sail`, `nit`, `bel`, `nic`, `bis`, `sac`, `wii`,
  `gail`, `mudra`, `amrut`, `rites`, `nfl`, `fsi`,
  `cwc`), decade/century, biweekly, tonne/ton and unit
  conversions do not fold. Two-digit years (`16/12/26`,
  `01-Jan-26`) do not fold — the century is a guess.
  Multi-word/historical place names (saigon/ho chi minh,
  ceylon/sri lanka, persia/iran, holland/netherlands,
  port blair/sri vijaya puram, leningrad/saint
  petersburg, islamabad/anantnag, lourenco marques/
  maputo) and general synonyms (cab/taxi, lift/elevator,
  chemist/pharmacy, chai/tea, roti/chapati, salary slip/
  pay slip, cibil/credit score, golgappa/pani puri,
  bharat/hindustan/india, kashi/varanasi, makki/makai)
  stay unfolded: spelling and stated-name folding, not a
  thesaurus. Salisbury/gent/peta/bathurst stay out —
  rival readings.
- A details element inside an inline context still
  renders its summary/content without the collapsed/
  expanded state (block context only), and a dialog in an
  inline context likewise. A form control with no
  label/name/placeholder still renders its value/options
  without a stated label; button text stays chrome. A
  figure's non-image content beside an image still states
  only through the no-image path. `<noscript>` fallback
  is not stated in article markdown (P34 record /
  duplicate-or-notice). Markdown entities and backslash
  escapes stay as written in extraction. Multi-paragraph
  section continuation chunks still rely on
  `section_title` metadata (P32 record). A transcript/
  agenda/diary entry wrapped onto an unindented non-entry
  line still splits generically (clean entry lists only,
  like reference lists); key-result/workstream/initiative/
  portfolio, A1./[1]/TODO:/#123/§/1.1 entry shapes stay
  generic. A metadata track and theme-color/manifest/
  icon/generator meta stay unstated (machine/chrome data,
  not reader content). OpenGraph product/book/music/
  video sub-fields stay unstated — no consumer reads them
  yet. A Person's gender, family and body facts and an
  Organisation's tax/VAT/DUNS/LEI identifiers stay
  unstated.
- Extraction still has no JS rendering; live leg
  unexercised (no live fetch here).
