# P50-EXTRACT — search folding, extraction honesty, RAG chunk/citation depth (Phase 50)

Branch `p50-extract`, base `5949e1fd` (Phase 49 COMPLETE).
Counts unchanged: **729 Implemented / 4 Partially / 0 Not
implemented of 733**. The 4 Partials stay honestly Partial
(SG-0095 by re-decision, SG-0184/SG-0189 needing live-provider
runs, SG-0676 needing a live real-time voice engine). No route,
tool, step type, table, setting, Alembic revision or frontend
JS change. Language held (search folding for already-stored
text is not UI i18n expansion), flagged decisions untouched,
no push, no packaging, main tree untouched, RESUME/CODEX heads
not edited. Owner retest pending; wake word honestly not
shipped; QR pairing works on his real phone, mobile
quality/latency retest still pending. Phase 50 is **not**
claimed complete by this batch.

This batch adds one top-level test file
(`tests/test_p50_extract.py`), so the Phase 50 consolidation
shape moves **679 → 680 test files (673 → 674 top-level)**;
`scripts/count_docs_numbers.py --check-arch` after the batch
reports 680 test files / 111 route modules / 1,352 endpoint
rows / 188 tables / 71 Alembic revisions / 162 frontend JS /
30 feature tabs and exit 0. The Phase 49 close shape remains
679/673 in dated docs; central current-shape docs are the
coordinator's consolidation, as in prior batches.

## Search folding depth — what landed

Failing-first: new `tests/test_p50_extract.py` on base
**15 failed / 2 passed** (the 2 passes are the name-only
structured-shell and empty-shell refusal pins). Every pair
below was probed unmatched on base (variant term uncovered,
single-term prefilter clause did not spell the document form).

- **Renamed places continued (220 pairs)** in `_ALIAS_PAIRS`:
  Kaunas/Kowno, Tartu/Dorpat, Turku/Abo, Thessaloniki/Salonica,
  Bursa/Brusa, Beirut/Beyrouth, Alexandria/Iskandariya,
  Seoul/Keijo, Pyongyang/Heijo, Incheon/Chemulpo,
  Lanzhou/Lanchow, Kunming/Yunnanfu,
  Visakhapatnam/Vizagapatam, Machilipatnam/Masulipatam,
  Ouagadougou/Wagadugu, Lviv/Lemberg, Chernivtsi/Czernowitz,
  Uzhhorod/Ungvar, Mukachevo/Munkacs, Mykolaiv/Nikolaev,
  Ashgabat/Ashkhabad, Almaty/Almaata, Nuh/Mewat,
  Chikkamagaluru/Chikmagalur, Vadakara/Badagara,
  Kanchipuram/Conjeeveram, Mamallapuram/Mahabalipuram,
  Rameshwaram/Rameswaram, Mahabubnagar/Mahbubnagar,
  Amravati/Amraoti, Chandrapur/Chanda, Aligarh/Koil,
  Vrindavan/Brindaban, the old UP/Bihar/Jharkhand/Odisha/Assam
  spellings (Etwah/Itwa through Lunglei/Lungleh in the test
  list), the old Rajasthan/Gujarat/Haryana/Punjab/Himachal/
  Uttarakhand/Jammu/Kashmir/Sikkim/Tripura spellings
  (Udaipur/Oodeypore through Kailashahar/Kailasahar), and
  Kyoto/Kioto, Osaka/Oosaka, Kobe/Koobe, Fukuoka/Hukuoka,
  Hiroshima/Hirosima, Manila/Maynila, Cebu/Sebu, Davao/Dabaw,
  Bacolod/Bakolod, Cagayan/Kagayan, Zamboanga/Samboanga,
  Baguio/Bagyo, Vigan/Bigan, Laoag/Lawag, Tuguegarao/Tugegarao,
  Legazpi/Legaspi, Tacloban/Takloban, Cotabato/Kutabato,
  Bangkok/Krungthep, Kotakinabalu/Jesselton,
  Jayapura/Hollandia, Ambon/Amboina, Cirebon/Cheribon,
  Sukabumi/Soekaboemi, Bogor/Buitenzorg, Surakarta/Solo,
  Madiun/Madioen, Mojokerto/Modjokerto, Pasuruan/Pasoeroean,
  Banyuwangi/Banjoewangi, Jember/Djember,
  Purwokerto/Poerwokerto, Cilacap/Tjilatjap, Kudus/Koedoes,
  Jepara/Djapara, Bojonegoro/Bodjonegoro, Gresik/Grissee,
  Sidoarjo/Sidoardjo, Sumenep/Soemenep. Rival readings and
  region/state names (Salvador/Bahia, Recife/Pernambuco, Pali
  the language, Mandi the market) stay out, as in P41–P49.
- **Food/ingredient transliterations (94 pairs)**:
  uttapam/uthappam, kozhukattai/kolukattai, sundal/soondal,
  jalebi/jalebee, chamcham/chumchum, pantua/pantuya,
  langcha/lyangcha, khaja/khajja, anarsa/anarasa,
  shankarapali/shankarpali, thepla/thepala, dhokla/dhokala,
  handvo/handwa, patra/pathra, chole/chhola,
  erissery/erisery, poriyal/porial, lassi/lasi, kokum/kokam,
  aamras/amras, balushahi/badusha, ghewar/ghevar, pheni/feeni,
  bisibelebath/bisibelabath, puliyogare/puliyodharai,
  sevai/sevvai, venpongal/venpongala, kesari/kesaree,
  kuska/kushka, chettinad/chettinadu, malpua/malpoa,
  thekua/thekwa, litti/littee, and the ingredient spellings
  kaju/kaaju through rasmalai/rasmalaee in the test list
  (badam, pista, akhrot, kishmish, khajoor, anjeer, nariyal,
  imli, hing, haldi, mirchi, adrak, lehsun, tamatar, aloo,
  bhindi, baingan, karela, lauki, tori, parwal, kaddu, matar,
  palak, methi, bathua, chaulai, kulfa, arbi, jimikand, suran,
  shakarkand, magaz, alsi, ajwain, saunf, elaichi, laung,
  dalchini, tejpatta, jaiphal, javitri, kesar, gulab, kewra,
  mishri, bura, gur/gud, khandsari, batasha, revdi/rewri,
  gajak, tilkut, imarti, rabri/rabdee, malai/malaee,
  chenna/chhana, gulabjamun/gulabjaman, kalajamun/kalajaman).
  Synonyms (khoya/mawa, curd/dahi, pickle/achaar, jaggery/gur,
  chironji/charoli) stay out — spelling folding, not a
  thesaurus.
- **Indian everyday acronyms (58 new entries)** in
  `_ACRONYM_EXPANSIONS`: education (NID, SRFTI, IIMC, BHU, AMU,
  JNU, EMRS, SCERT), oil/fertiliser/cooperative bodies (CPCL,
  NRL, BCPL, HOCL, RCF, MFL, KRIBHCO, IFFCO, NAFED, TRIFED,
  KVIC, NSIC), regulators (IFSCA, TDSAT, CERC, PNGRB),
  defence/rail/security bodies (BDL, MDL, GSL, HSL, MIDHANI,
  TCIL, RailTel, CONCOR, NHSRCL, NHIDCL, BCAS, SSB, SPG, NTRO,
  NATGRID, CERT-In as `certin`), medical institutes (SCTIMST,
  ILBS, LHMC, MAMC, UCMS, VMMC), space bodies (SDSC, URSC,
  IIRS, NARL, IIST, NSIL) and research bodies (CSSRI, CRIDA,
  ICRISAT, CIMMYT, IRRI, CGIAR), with official and/of/for
  forms, centre/center, organisation/organization and
  fertiliser/fertilizer spellings. Six acronyms that already
  existed with "Limited" required in the phrase (IOCL, BPCL,
  HPCL, BSNL, MTNL, RVNL) and HAL/MRPL now also match with a
  dropped PSU "Limited" — 8 dropped-Limited edits, no
  duplicate entries (duplicate check clean). Rival readings
  stay out (NIC, SAC, RITES beside the P46/P49 excluded list);
  the test pins nic/sac/rites proving nothing about the
  institutions.
- **Joined/spaced compounds (153 entries)** in
  `_SPACE_COMPOUNDS`: home/everyday (washing powder, dish soap,
  floor/toilet cleaner, room freshener, mosquito coil/
  repellent/net, incense stick, cotton bud, hair clip/band/
  straightener, nail file, kitchen towel, dust cloth/pan,
  mop stick, garbage/waste bin, water jug/glass, steel
  bottle/plate, lunch bag, school uniform, sports/running
  shoes, formal/cotton shirt, silk saree, wedding card,
  birthday/chocolate/fruit cake, tea cup/spoon/table/powder,
  coffee mug/table/powder, dinner plate, serving/table/soup
  spoon, idli maker, dosa tawa, iron box, steam iron,
  electric shaver, mobile/laptop stand, keyboard cover,
  earphone case, charging point, power socket, extension
  cord, inverter battery, solar/ceiling light, wall/alarm
  clock, fitness band, sugar/pregnancy test, exam hall,
  answer/rough book, drawing/chart/graph/brown/carbon/tissue/
  toilet paper, magazine rack, study/computer/dining/side/
  dressing table, office/plastic/wooden chair, sofa set,
  blanket cover, curtain rod, door/window curtain, bus
  stand/depot, auto/taxi stand, metro station, airport
  terminal, boarding gate, luggage/trolley/duffel/waist bag,
  money/coin purse, card/key/mobile/bottle holder, pen stand,
  soap dish, towel rod/ring) and food (tomato/chilli/soya
  sauce, cooking/sunflower/groundnut/sesame/olive/castor/
  almond oil, milk/protein/turmeric/chilli/coriander/cumin
  powder, black/white pepper, bay/curry/mint/coriander/banana
  leaf, mango/orange/apple/grape/lemon juice, coconut/almond/
  soya/oat milk, tamarind/vegetable/egg/chicken rice, prawn
  fry, crab curry, egg/chicken/mutton roast, fish molee).
- **Prefilter parity** is pinned stronger than shared context:
  for every place/food pair, acronym and compound, the variant
  term alone must spell the document form in
  `keyword_where_document`, so a one-word search still fetches
  it. BM25 > 0 and coverage 1.0 are asserted for every pair
  (220 places + 94 food + 64 acronym test pairs + 153
  compounds in both directions).

## Extraction honesty depth — what landed

Served HTML only — no JS rendering faked, nothing fetched or
submitted silently; structured fields/metadata are labelled as
published.

- **Structured reservation/order/invoice/ticket/permit
  shells** (`web_extract.py`) were refused whole as
  non-content. A Flight/Lodging/Food/Event/Taxi (and
  Bus/Train/Hotel/generic) Reservation, Order, Invoice, Ticket
  or Permit shell with substantive published facts now states
  them labelled: reservation/order/account/ticket id, status
  as a word (never a schema.org address), who it is for,
  merchant/provider/issued-by, reserved thing with flight/
  train/bus number, from/to, departs/arrives/starts,
  check-in/out, party size, adults/children, pickup/drop-off
  and time, ordered item, seat, billing period, ordered/due
  dates, valid from/until, and price/total due with currency
  exactly as published. A private shell carrying only an id
  and a status still refuses (the P41–P46 pin, kept and
  extended to a bare flight reservation in the new test), and
  a name-only shell still refuses.
- **Structured field drops**: a Grant amount beside its funder;
  a Thesis degree (`inSupportOf`); a Painting/Photograph
  medium, width, height, created date and content location; a
  FinancialProduct/LoanOrCredit interest rate, fees, amount
  and term beside provider; a GovernmentService plain-words
  hours string beside the OpeningHoursSpecification shape; an
  ExercisePlan type/duration/repetitions and a Diet
  features/endorser (both shells were refused whole); a
  MedicalTest purpose and normal range (the shell was refused
  as name-only); a Drug strength beside ingredient/form/
  warning.
- **Metadata link destinations**: `rel=author`, `rel=help`,
  `rel=search` (with its title) and `rel=manifest` links were
  dropped whole; they now state in result metadata as
  `author_url`, `help_url`, `search_url`, `search_title` and
  `manifest_url`, resolved like canonical/license and never
  fetched. Preconnect/dns-prefetch hints still stay out (they
  are connection hints, not published destinations, and Sangam
  does not fetch them).
- **Address**: a block `<address>` read as plain page text and
  an inline one broke its sentence into loose lines; both now
  state labelled (`**Address:**` block, `(Address: …)` inline),
  like the P46/P49 dialog forms.
- **Embeds**: an iframe/object/embed read as a plain link, so a
  framed page/document was indistinguishable from a text link
  and its published type dropped. It now states labelled
  `Embedded frame/object/content (not loaded): [label](url)`
  with `(type: …)` when published — surfaced, never loaded.
- **Forms**: a button whose `formaction` submits somewhere
  other than the form's own action vanished whole (a Delete
  button beside a Save form); it and a formaction submit input
  now state labelled with their destination and method, never
  submitted, and a script/data formaction stays out. A plain
  submit button is still chrome and stays out (P35 pin). A
  form's upload encoding and new-window target, and a
  control's published `title` format help beside
  pattern/placeholder, were dropped and now state.
- **Menu commands**: a `<menu>`/list item whose only content
  is a command button vanished whole (buttons are drop-always
  chrome elsewhere); in a list the command is the item and now
  states as the list item.
- An empty mount shell with only a JavaScript notice still
  refuses (pinned).

## RAG chunking/citation quality — what landed

- **Chunk context** (`rag.py` `_split_reference_unit`): 110
  labelled-entry families continued (Definition, Activity,
  Category, Department, Introduction, Conclusion, Summary,
  Overview, Background, Method, Result, Discussion, Reference,
  Bibliography, Glossary, Index, Preface, Foreword, Afterword,
  Epilogue, Prologue, Interlude, Finale, Opening, Closing,
  Arrival, Departure, Journey, Trip, Tour, Stay, Night,
  Morning, Evening, Afternoon, Weekend, Holiday, Vacation,
  Festival, Ceremony, Ritual, Prayer, Hymn, Psalm, Mantra,
  Shloka, Chorus, Refrain, Intro, Outro, Solo, Duet, Trio,
  Quartet, Orchestra, Band, Choir, Ensemble, Cast, Crew,
  Staff, Faculty, Management, Leadership, Committee, Board,
  Council, Assembly, Senate, Parliament, Court, Tribunal,
  Commission, Authority, Agency, Bureau, Office, Wing, Squad,
  Platoon, Company, Battalion, Regiment, Brigade, Corps, Army,
  Navy, Police, Force, Patrol, Watch, Shift, Duty, Roster,
  Timetable, Itinerary, Route, Vehicle, Train, Bus, Flight,
  Ship, Boat, Bicycle, Motorcycle, Scooter, Truck, Tractor,
  Ambulance, Firetruck) and the P49 leftover entry shapes:
  `TODO:`/`FIXME:`/`XXX:`/`HACK:`/`NOTE:` marker lines (a
  marker line is a task entry, not a transcript speaker — the
  speaker family no longer claims it), `#123` issue lines,
  `[1]` reference lines, `§ 5` section lines, `1.1` decimal-
  section lines, `A1.` appendix lines and `(1)` item lines
  keep their entry at chunk starts. A clean list only, like
  the families above — every line must carry the same entry
  shape, so prose mentioning a TODO or a #123 in passing never
  splits by it. Two-digit years still do not fold (century is
  a guess).
- **Citation folding** for all new families in
  `_normalize_quote`: renamed places, food/ingredient
  transliterations, acronyms (phrase side in modern place
  spelling — Varanasi/Chennai — so it meets the folded source;
  a dropped PSU "Limited" after an organisation word is
  presentation, while a bare "limited edition" still differs)
  and compounds fold as presentation, `match == "normalized"`,
  never exact. Centre/center, organisation/organization and
  fertiliser/fertilizer spellings fold likewise. Negative
  pins: a different city, a fashion-institute phrase for a
  design-institute quote, and a Hindustan Petroleum phrase for
  an Indian Oil quote prove nothing.

## Evidence

- Failing-first on base: **15 failed / 2 passed**
  (`tests/test_p50_extract.py`).
- After implementation: **17 passed** (new file alone).
- Neighbours (isolated runner, `--cached-embeddings`, scratch
  `/dev/shm/p50e`): new file + P49 docs-extract + P24–P46
  extract-RAG + `test_rag.py` + `test_document.py` =
  **598 passed / 0 failed**. (First neighbour run was
  591 passed / 7 failed: a plain form button surfacing broke
  the P35 button-chrome pin, and an id+status-only Order shell
  stating broke the P41–P46 private-shell pin. Both were
  narrowed — only a divergent formaction states, and a
  private shell needs substantive facts — then the full
  neighbour set rerun clean at 598.)
- Real-Chroma check: ephemeral collection, 77 representative
  documents (places, food, acronyms, compounds), each query's
  `keyword_where_document` clause applied against real Chroma
  fetched its document and coverage was 1.0 — **77/77**.
- Ruff: new test file clean; changed code files show the same
  25 pre-existing findings as the base files, none added.
- `scripts/count_docs_numbers.py --check-arch` exit 0 (680
  test files after this batch's new test file; all other shape
  numbers unchanged).

## Honest leftovers

- Synonyms (khoya/mawa, curd/dahi, pickle/achaar) and rival
  readings (NIC/SAC/RITES, Pali, Mandi, Salvador/Bahia) stay
  out; a reservation/order shell with only an id and a status
  stays refused by design, and preconnect/dns-prefetch hints
  are not stated.
- A picture/img `srcset` still states only the chosen variant;
  the other published variants and their media/type conditions
  are not stated beside it.
- Letter (`a.`) and roman (`i.`) entry shapes and key-result/
  workstream-style variants beyond the labelled families above
  stay generic; two-digit-year statement lines still do not
  fold.
- Central current-shape docs still carry Phase 49 close numbers
  (679/673); Phase 50 consolidation moves them to 680/674 with
  this batch's test file. First-load not re-measured here.
- No live-provider, mailbox, voice-engine or owner-device leg
  was exercised; SG-0184/SG-0189/SG-0676 stay Partial. Chat and
  mobile are not claimed fixed for the owner until his
  laptop/phone retest. No push without a fresh explicit
  instruction; packaging gate stands; finished Sangam is a
  separate desktop app in its own window/environment, never
  browser-based.
