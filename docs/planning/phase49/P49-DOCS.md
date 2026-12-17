# P49-DOCS-EXTRACT — docs accuracy + search/extraction depth (Phase 49)

Branch `p49-docs`, base `b56999b0` (Phase 48 COMPLETE). Counts
unchanged: **729 Implemented / 4 Partially / 0 Not implemented of
733**. The 4 Partials stay honestly Partial (SG-0095 by
re-decision, SG-0184/SG-0189 needing live-provider runs, SG-0676
needing a live real-time voice engine). No route, tool, step
type, table, setting, Alembic revision or frontend JS change.
Language held (search folding for already-stored text is not UI
i18n expansion), flagged decisions untouched, no push, no
packaging, main tree untouched. Owner retest pending; wake word
honestly not shipped; QR pairing works on his real phone, mobile
quality/latency retest still pending. Phase 49 is **not** claimed
complete by this batch.

## Measured Phase 48 shape (base, before this batch)

`scripts/count_docs_numbers.py --check-arch` exit 0: 111 route
modules, 1,351 endpoint rows, 188 tables, 71 Alembic revisions,
671 test files, 161 frontend JS (app.js 1, core 3, features 117,
shared 33, vendor 7), 29 feature tabs, 12 settings categories,
34 settings custom sections, 47 `SKILL.md` files. Direct counts:
665 top-level test files, 71 Alembic version files, 178 settings
(`{ key:` in `settings_schema.js`), 49 Theme Studio tokens, 68
welcome `.webp` variants, 86 tools (`TOOL_RESULT_SCHEMAS`), 477
spreadsheet functions (`KNOWN_FUNCTIONS`), 102 lazy modules,
46 indexed skills (`scripts/check_skills.py` OK), icons clean
(`scripts/audit_icons.py`). First-load 450,075 B gz is the Phase
48 close figure, carried, not re-measured by this batch.

This batch adds one top-level test file
(`tests/test_p49_docs_extract.py`), so the Phase 49 consolidation
shape moves **671 → 672 test files (665 → 666 top-level)**;
`count_docs_numbers.py --check-arch` after the batch reports 672
and exit 0. The Phase 48 close shape remains 671/665 in dated
docs; central current-shape docs are the coordinator's
consolidation, as in prior batches.

## Docs accuracy — stale groups fixed

Verified each by measuring the Phase 48 tree; dated per-phase
history elsewhere was kept, not rewritten.

1. **ARCHITECTURE Phase 47 paragraph over-rolled.** The Phase 48
   consolidation had rolled two numbers inside the dated Phase
   47 paragraph to Phase 48 values (178 settings / 161 JS) while
   the rest of the paragraph kept Phase 47 shape (663/657 test
   files, 448,426 B gz, lazy 102/1,291, 78 tools, 185 tables,
   Alembic 69). Corrected back to **177 settings / 160 frontend
   JS**. The Phase 48 paragraph above it correctly keeps 178/161.
2. **`docs/DESIGN.md` OLED body line stale.** Body said OLED
   `--bg-base` at `style.css:5384`; measured current CSS: light
   150, dark 220, `--surface-page` 130, OLED **5388**. Body
   corrected 5384 → 5388; 5384 survives only in the dated Phase
   47 Updated line.
3. **`docs/DESIGN.md` Updated lines out of order.** Phase 48
   close was listed before Phase 47 close; swapped to
   chronological order and a P49-DOCS-EXTRACT re-read line added
   after Phase 48 (OLED 5388, light/dark 150/220, surface-page
   130, 49 tokens, 178 settings, rounds 17–41 / 19–41, first-load
   carried from Phase 48 close).
4. **RESUME superseded pointer still named Phase 45 as current.**
   Line 9 pointed at "the Phase 45 COMPLETE section at the end"
   with Phase 45 shape (1,329 routes / 65 tools / 175 settings /
   179 icons / push till Phase 44 running). Corrected to the
   Phase 48 COMPLETE section with measured Phase 48 shape
   (1,351 / 111 / 188 / Alembic 71 / 161 JS / 671 (665) / 29
   tabs / 86 tools / 46 step types / 178 settings / 49 tokens /
   20 artwork / 68 variants / 178 icons / 46 skills / lazy
   102/1,303 / 450,075 B gz; Phase 44 pushed `805c5ee4` and
   pulled/retested, Phase 45–48 local, push offer pending, owner
   retest pending, wake word not shipped).
5. **Requirements index audit-date counts could be misread as
   current.** `docs/planning/requirements/README.md` build order
   was already refreshed in Phase 48 (surface/workflow/settings/
   model switching and voice = chat and telling landed Phase 47;
   undo journal/delegation, instant commands/egress table, night
   queue/morning report landed Phase 48; wake word not shipped;
   owner retest pending), so it was not redone. Added an
   audit-date note above the document table (REQ-A…REQ-L counts
   are Phase 45/46/47 audit-date facts; current landed status is
   the build order, Phase 48: 86 tools / 1,351 routes) and dated
   the REQ-C row (65 tools / 1,329 routes at Phase 45 audit;
   86 / 1,351 at Phase 48). The dated REQ audits themselves were
   not falsified.

Drift pin extended in `tests/test_docs_routes_drift.py` for all
five groups (including Phase 47 < Phase 48 < P49 order in
`docs/DESIGN.md`, the corrected OLED body line, and absence of
the Phase 45 current pointer); the old pin asserting the stale
OLED body form was moved to the dated Phase 47 line, not dropped.

Checked and not redone: Phase 48 consolidation of README /
ARCHITECTURE / CHANGELOG / DESIGN rounds 17–41 / secondary
pointers / requirements build order; `docs/ALL_IN_ONE_COVERAGE.md`
Phase 48 snapshot (Phase 12/13 addenda are dated history);
`docs/UI_SIMPLIFICATION.md` Phase 48 refresh (no Phase 45–47
refresh lines invented); frozen audits keep dated numbers.

## Search/extraction depth — what landed

Chosen over a requirements build-order refresh (already done in
Phase 48) because Phases 47–48 had no extract batch and P46 left
a clear continuation. Failing-first: new
`tests/test_p49_docs_extract.py` on base **9 failed / 2 passed**
(the 2 passes are the JavaScript-notice-stays-out and
empty-shell-refusal pins). Every pair below was probed unmatched
on base (variant term uncovered, single-term prefilter clause did
not spell the document form).

- **Renamed places continued (180 pairs)** in `_ALIAS_PAIRS`:
  European endonym/old names (Strassburg, Mayence, Louvain,
  Doornik, Luxemburg, Padova, Mantova, Siracusa, Ragusa, Zara,
  Fiume, Pola, Trst, Cilli, Kaschau, Debreczin, Kronstadt,
  Hermannstadt, Nagyvarad, Sofija, Rustchuk, Widdin, Monastir,
  Durazzo, Scutari, Kerkyra, Rodos, Kriti, Patra, Hania,
  Iraklio, Lefkosia), Adrianople/Erzerum/Antep, Halab/Dimashq,
  Basrah/Arbil/Kerbala, Esfahan/Tabreez/Meshed/Ghom/Ahwaz,
  Jellalabad/Peshawur/Karachee/Mooltan/Sealkote, Silhet/Pokhra,
  Moulmein/Bassein/Akyab, Ayuthaya, Tourane, Viangchan, Pinang,
  Melaka, Ujungpandang, old China/Taiwan/Korea spellings
  (Kharbin, Urumchi, Chengtu, Sian, Loyang, Tsinan, Hangchow,
  Soochow, Ningpo, Wenchow, Hofei, Chengchow, Taihoku, Takao,
  Taichu, Chonju), Central Asian/Caucasus renames (Ulanbator,
  Nursultan, Chimkent, Aktyubinsk, Zhambyl, Semipalatinsk,
  Guryev, Kustanay, Tashkend, Samarqand, Bokhara, Andizhan,
  Ferghana, Leninabad, Ashkhabad, Charjou, Baki, Gandzha,
  Sumgait, Batum, Leninakan, Kirovakan), Belarus/Ukraine/Russia
  old spellings (Homyel, Vitsyebsk, Hrodna, Mahilyow, Zaporozhye,
  Nikolayev, Chernigov, Cherkassy, Zhitomir, Rovno, Ternopol,
  Uzhgorod, Kirovograd, Khmelnitsky, Vinnitsa, Novonikolaevsk,
  Sverdlovsk, Kuibyshev, Molotov, Ustinov, Simbirsk, Petrovsk,
  Chkalov, Stalinsk, Vyatka, Kalinin, Archangel, Oryol,
  Ordzhonikidze, Groznyy), African old names (Assuan, Ismailiya,
  Mansura, Khartum, Hargeysa, Kismaayo, Maramba, Umtali, Gwelo,
  Quekwe, Tamatave, Majunga, Loanda, Windhuk, Coomassie,
  Tombouctou, Fortlamy, Alger, Wahran, Qacentina, Susa, Qayrawan,
  Bizerta, Tarabulus, Bengasi, Misurata, Tobruch, Marrakesh,
  Fez, Tanja, Meknas, Tetuan, Elaiun), Cuzco, Costermansville,
  Luluabourg, and old Indian spellings (Hrishikesh, Futtehpore,
  Mynpooree, Hatras, Gaziabad, Sooltanpore, Partabgarh,
  Raibareli, Bulrampore, Bustee, Deorea, Azimgarh, Gazeepore,
  Mirzapoor, Kosambi, Humeerpore, Mohoba). Rival readings
  (Salisbury, Gent, Peta, Bathurst, Tamale), alternate names/
  regions (Bharat, Hindustan, Kashi, Prayag, Rajputana),
  municipality/city distinctions (Tshwane/Pretoria) and
  multi-word historical names stay out, as in P41–P46.
- **Food transliterations (77 pairs)**: pesarattu/pesarat,
  chakkuli/chukkuli, masoor/masur, chawli/chowli, lobia/lobiya,
  val/vaal, harbhara/hurbhara, vatana/vutana, shrikhand/
  shreekhand, basundi/basundee, kulfi/kulfee, kalakand/kalakund,
  mathri/mathree, farsan/farsun, khaman/khumun, chikki/chikkee,
  revdi/revdee, patisha/patisa, karanji/karanjee, ragi/ragee,
  nachni/nuchnee, kangni/kungnee, rajgira/rajgeera, singhara/
  singhura, sabudana/saboodana, chura/choora, bhakri/bhakree,
  bhatura/bhatoora, dabeli/dabelee, yomari/yomaree, chatamari/
  chatamaree, kwati/kwatee, sukuti/sukutee, haleem/halim,
  kaleji/kalejee, boti/botee, kalmi/kulmee, tangdi/tungdee,
  reshmi/reshmee, hariyali/hariyalee, afghani/afghanee,
  kolambi/kolambee, machli/machlee, singhi/singhee, puti/putee,
  kachki/kachkee, akuri/akoori, malido/maleedo, sadya/sadhya,
  pachadi/pachchadi, kichadi/khichadi, pulissery/pulisseree,
  rasam/rasum, payasam/payusum, ghugni/ghugnee, makuni/makunee,
  farali/faralee, khichu/khichoo, modak/modaka, satori/satoree,
  khaproli/khaprolee, amboli/ambolee, obbattu/obattu,
  pootharekulu/putharekulu, ariselu/arisa, sunnundalu/sunnunda,
  bobbatlu/bobattu, bakshalu/baksham, seeyam/suyyam, pongal/
  pongala, sakkarai/sakkara, bajji/bajjee, omapodi/omapodee,
  toor/tur, paneer/panir, soanpapdi/sonpapdi, chakli/chuklee.
  Synonyms (chai/tea, roti/chapati, golgappa/pani puri) and
  invented-looking variants stay out.
- **Indian everyday acronyms (87 new entries)** in
  `_ACRONYM_EXPANSIONS`: CISCE, NATA, PFC, CPWD, NBCC, BEML,
  MOIL, AAI, SJVN, THDC, NEEPCO, IGCAR, RRCAT, VECC, HWB, AERB,
  SGPGI, NCDC, NIV, GIC, metro corporations (HMRL, MMRC, NMRC,
  UPMRC, JMRC, GMRC), transport bodies (BMTC, DTC, MSRTC, GSRTC,
  RSRTC, HRTC, UPSRTC, TNSTC, APSRTC, TSRTC, OSRTC, ASTC, PRTC,
  PMPML, AMTS), electricity bodies (BESCOM, MESCOM, HESCOM,
  GESCOM, CESCOM, TANGEDCO, MSEDCL, UPPCL, KSEB, APDCL, CESC,
  BSES), research institutes (NISER, IUCAA, HBCSE, NBRI, CIMAP,
  NEERI, NIO, IGIB, IMTECH, IHBT, IICB, IICT, IIP, IMMT, NML,
  CGCRI, CEERI, CSIO, CMERI, NCL, NAL) and defence research
  bodies (DLRL, DRDE, IRDE, NPOL, RCI, SSPL, VRDE, HEMRL, GTRE,
  DFRL, INMAS, PXE, TBRL), with official and/of/for/in/on forms,
  centre/center, organisation/organization, defence/defense,
  dropped PSU "Limited", and Bangalore/Bengaluru, Hubli/
  Hubballi, Gulbarga/Kalaburagi, Calcutta/Kolkata, Bombay/Mumbai
  spellings. Rival readings stay out (SAIL, BEST, DEAL, DARE,
  BRO, REC, NFC, RAC, CABS, ADA, NARI and the prior excluded
  list); the test pins sail/best/deal/dare/bro proving nothing
  about the institutions. The existing NIMHANS entry now also
  accepts the official one-word "Neurosciences" beside the
  spaced "Neuro Sciences" (a duplicate entry was caught by the
  coverage probe and removed; the `neuro|sciences` compound
  joins the spaced side).
- **Joined/spaced compounds (120 entries)** in
  `_SPACE_COMPOUNDS`: food (misal pav, medu vada, masala vada,
  dahi vada, sambar vada, aloo bonda, bread/paneer/chicken/fish/
  egg/onion/palak pakoda, gobi/paneer/chicken/veg manchurian,
  manchow/tomato/mushroom/chicken/mutton/sweetcorn soup,
  lemon/pepper/garlic/tomato/jeera/ginger rasam, sev/dahi puri,
  aloo tikki, samosa/papdi chaat, raj kachori, bedmi puri, chole
  kulche, besan/rava/paneer chilla, litti chokha, sattu paratha,
  aloo bhujia, coconut/rava laddu, sev khamani, usal pav,
  sabudana khichdi/vada, coconut/chocolate/pista barfi, kaju
  katli/roll, pista roll, besan burfi, god/naral/til poli, neer
  dosa, kori/akki rotti, ragi mudde, masala/set/rava/onion/paper
  dosa, thatte/button/mini/sambar idli, idli vada, mirchi/aloo/
  onion/bread/paneer/chicken/fish/egg/gobi/potato bajji) and
  home/everyday (water bottle, school/laptop/hand bag, key ring,
  door/pad lock, main gate, front/back door, living/dining/
  drawing room, bus stop, railway/police/fire station, post/
  head/branch/home office, tool/sewing/makeup/travel/emergency/
  cricket kit, skin/hair/nail/body/oral/eye/foot/hand/face care)
  plus `neuro|sciences`. `bhel|puri` was probed and deliberately
  left out: BHEL (Bharat Heavy Electricals) is a rival reading
  and its acronym expansion breaks the spaced adjacency, so
  claiming the compound would be dishonest.
- **Prefilter parity** is pinned stronger than shared context:
  for every place/food pair, acronym and compound, the variant
  term alone must spell the document form in
  `keyword_where_document`, so a one-word search still fetches
  it. BM25 > 0 and coverage 1.0 are asserted for every pair.
- **Extraction honesty** (`web_extract.py`, served HTML only —
  no JS rendering faked): a real `<noscript>` fallback beside
  article text was dropped whole; it is now stated labelled
  `**No-JavaScript fallback:**` (inline form labelled too), with
  JavaScript-enable notice sentences filtered out, and a
  notice-only noscript still stays out. A figure's table beside
  its image was dropped (only no-image figures kept content);
  non-image blocks are now stated beside the image without
  repeating an image line, caption kept. An open `<dialog>` in
  inline context read as plain sentence text; it now states as
  `Dialog (open)` like the block form, and a closed dialog stays
  out. An empty mount shell with only a JavaScript notice still
  refuses (pinned).
- **Chunk context** (`rag.py` `_split_reference_unit`): 139
  labelled-entry families continued (Initiative, Workstream,
  Portfolio, Backlog, Roadmap, Timeline, Calendar, Agenda,
  Minutes, Action, Decision, Risk, Dependency, Assumption,
  Constraint, Scope, Budget, Cost, Estimate, Forecast, Actual,
  Variance, Revenue, Expense, Profit, Loss, Margin, Growth,
  Retention, Churn, Conversion, Engagement, Traffic, Visitor,
  Client, Vendor, Supplier, Partner, Stakeholder, Sponsor,
  Owner, Manager, Leader, Member, Participant, Attendee,
  Speaker, Panelist, Moderator, Organizer, Volunteer, Guest,
  Host, Judge, Referee, Umpire, Coach, Player, Captain and the
  other people/role entries) and bank-statement date shapes
  `1/1/2026`, `Jan 1st 2026`, `January 1st, 2026`, `2026 Jan 01`,
  `Thu, 01 Jan 2026` keep their entry at chunk starts. Two-digit
  years still do not fold (century is a guess) and no day/month
  order is interpreted for the slash spelling.
- **Citation folding** for all new families in
  `_normalize_quote`: renamed places, food transliterations,
  acronyms (phrase side in modern place spelling — Bengaluru/
  Hubballi/Kalaburagi/Kolkata/Mumbai — so it meets the folded
  source) and compounds (veg → vegetarian form) fold as
  presentation, `match == "normalized"`, never exact. Negative
  pins: a different city, a Gujarat-board phrase for a
  Maharashtra-board quote, and a Mangalore electricity phrase
  for a Bangalore quote prove nothing.

## Evidence

- Failing-first on base: **9 failed / 2 passed**
  (`tests/test_p49_docs_extract.py`).
- After implementation: **11 passed** (new file alone).
- Neighbours (isolated runner, `--cached-embeddings`, scratch
  `/dev/shm/p49docs`): new file + docs drift + P24–P46
  extract-RAG + `test_rag.py` + `test_document.py` =
  **584 passed / 0 failed**. (First neighbour run was 583 passed
  / 1 failed on the old drift pin asserting the stale OLED body
  form; pin moved to the dated Phase 47 line, drift rerun 3
  passed, then the full neighbour set rerun clean at 584.)
- Real-Chroma check: ephemeral collection, 32 representative
  documents (places, food, acronyms incl. NIMHANS one-word
  spelling, compounds, neuro sciences), each query's
  `keyword_where_document` clause applied against real Chroma
  fetched its document and coverage was 1.0 — **32/32**.
- Ruff: new test file clean; changed code files show 25
  pre-existing findings in untouched areas, none in added lines;
  drift-test additions clean under the repo config.
- `scripts/count_docs_numbers.py --check-arch` exit 0 (672 test
  files after this batch's new test file; all other shape
  numbers unchanged).

## Honest leftovers

- `bhel puri` joined/spaced compound not claimed (BHEL rival
  reading, above). Salisbury/Gent/Peta/Bathurst/Tamale, SAIL/
  BEST/DEAL/DARE/BRO/REC/NFC and other rival readings stay out.
- Noscript fallback is stated as plain labelled text; a
  structured noscript list/table loses its structure in that
  statement (inner blocks are not re-rendered as a table).
- P46 leftovers `A1.` / `[1]` / `TODO:` / `#123` / `§` / `1.1`
  entry shapes and key-result/workstream-style variants beyond
  the labelled families above stay generic.
- Central current-shape docs still carry Phase 48 close numbers
  (671/665); Phase 49 consolidation moves them to 672/666 with
  this batch's test file. First-load not re-measured here.
- No live-provider, mailbox, voice-engine or owner-device leg
  was exercised; SG-0184/SG-0189/SG-0676 stay Partial. Chat and
  mobile are not claimed fixed for the owner until his
  laptop/phone retest. No push without a fresh explicit
  instruction; packaging gate stands; finished Sangam is a
  separate desktop app in its own window/environment, never
  browser-based.
