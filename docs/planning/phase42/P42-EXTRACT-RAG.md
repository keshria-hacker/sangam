# P42-EXTRACT-RAG — renamed places continued (Karnataka/Andhra/Kerala/Tamil/Bengal/Odisha/Assam/Bihar old names, Rhodesia/Abyssinia/Dahomey/Basutoland/Bechuanaland/Nyasaland, Constantinople/Smyrna/Angora), river/food/festival transliterations, network/app/medical acronyms, joined/spaced compounds; citation volume/issue/pages/ISSN/ISBN/publisher + section metadata, video chapter/description/default tracks, structured vehicle/book/person/event/software/medical/place fields; agenda/day/diary/chat/timeline chunk context (2026-12-17)

Branch `p42-extract`, base `c7f72b8b` (Phase 41 complete).
Counts 729/4/0 unchanged (verified from
FEATURE_TRACEABILITY.json: 729 Implemented / 4 Partially /
0 not, of 733); language held (search/extraction
correctness for text already stored, not UI i18n); flagged
untouched; local only, no push/packaging, coordinator
merges and consolidates main docs.
No route/tool/step/table/Alembic shape change and no JS
change, so first-load is untouched. No JS rendering is
faked: metadata, tracks and structured fields read what
the page/document published; an empty mount shell and a
private Order shell still refuse (pinned). SSRF/privacy
boundaries preserved: nothing new is fetched (chapter/
description tracks are stated as links beside the media,
never followed), a metadata track stays out, and hidden/
password/file values and button chrome still never
surface.

## Audit (probed in code before claiming a gap)

- **Renamed places, continued**: mangalore/mangaluru,
  shimoga/shivamogga, tumkur/tumakuru, bellary/ballari,
  bijapur/vijayapura, cuddapah/kadapa, bezwada/
  vijayawada, cocanada/kakinada, masulipatnam/
  machilipatnam, tellicherry/thalassery, kasargod/
  kasaragod, wynad/wayanad, chingleput/chengalpattu,
  negapatam/nagapattinam, ramnad/ramanathapuram,
  burdwan/bardhaman, midnapore/medinipur, berhampore/
  baharampur, balasore/baleshwar, keonjhar/kendujhar,
  nowgong/nagaon, monghyr/munger, purnea/purnia,
  brindavan/vrindavan, rhodesia/zimbabwe, abyssinia/
  ethiopia, dahomey/benin, basutoland/lesotho,
  bechuanaland/botswana, nyasaland/malawi,
  constantinople/istanbul, smyrna/izmir and angora/
  ankara scored with the place term unmatched (coverage
  0.5; the P38–P41 lists stopped earlier). arrah/ara
  stays out — `ara` is a name itself; saigon/ho chi minh,
  ceylon/sri lanka, persia/iran and holland/netherlands
  stay out (P41 record).
- **Rivers/transliterations**: ganga/ganges, jumna/
  yamuna, kistna/krishna, nerbudda/narmada, satluj/
  sutlej, hugli/hooghly, bagdad/baghdad, teheran/tehran,
  baisakhi/vaisakhi, rasogolla/rasgulla, burfi/barfi,
  laddoo/laddu, jilapi/jalebi, halva/halwa, chapatti/
  chapati, wada/vada and oothappam/uttapam were
  unmatched.
- **Acronyms**: sms/vpn/lan/dns/seo/crm/erp/iot/nfc/lcd/
  dna/hiv/ecg/mri/vip/rto/puc/aka/fyi/ui/ux scored
  incompletely against their expansions (short message
  service, virtual private network, internet of things,
  pollution under control…). `led`/`wan` stay out — a
  common verb and a rival reading.
- **Compounds**: upload/haircut/toothpaste/sunscreen/
  lipstick/makeup/handshake/eyebrow/forehead/dishwasher/
  microwave/bookshelf/bedsheet/raincoat/volleyball/
  chessboard/wallpaper/wristwatch did not meet their
  spaced spellings.
- **Extraction dishonesty/drops**: citation volume/issue/
  first+last page/ISSN/ISBN/publisher and the article
  section were dropped from metadata (citation author/
  date/pdf/DOI/journal and DC rights already kept —
  audited, not repeated); a video's chapter and
  description tracks vanished whole, and a track with no
  `kind` (subtitles by the HTML default) was dropped
  like a metadata track. Figure/table captions, details/
  summary, blockquote cite, abbr/dfn title, time datetime,
  progress/meter, fieldset legend and form input types
  already state honestly — audited, no defect.
- **Structured drops**: a Car stated only its brand
  (fuel/transmission/mileage/engine/doors/seats/model
  year/body/drive dropped); Book illustrator/translator,
  Person award/languages, Event sponsor/funder/age range,
  SoftwareApplication permissions/storage/memory,
  MedicalCondition typical test and Place currencies/
  payment/public-access/smoking were all dropped.
  Order/Invoice/Reservation/Question shells stay refused
  by the P28 non-content record — audited, not overturned.
- **Chunk context loss**: an agenda split mid-session
  (continuation opened "monsoon rainfall…"), a Day N:
  itinerary split mid-day ("today"), a diary split
  mid-entry ("entry 23 today"), a [time] chat export
  split mid-message and a year timeline split mid-event.
  Checklist, Q&A, transcript/step/log and the P32–P41
  families already split at entry boundaries — audited,
  no defect.
- **Citation refusal**: quotes differing only in the new
  place/river/food/acronym/compound spellings were
  refused.

## What landed

- **Renamed places**: the thirty-four place pairs above
  join the alias families (prefilter spells both sides
  through the variant terms, verified in the pairs test).
  One neighbour pin rolled: `tokenize("İstanbul")` now
  carries its constantinople alias beside the folded
  istanbul (P26 test, intent preserved).
- **Rivers/transliterations/compounds**: the seventeen
  spelling families above join the aliases; up|load,
  hair|cut, tooth|paste, sun|screen, lip|stick, make|up,
  hand|shake, eye|brow, fore|head, dish|washer,
  micro|wave, book|shelf, bed|sheet, rain|coat,
  volley|ball, chess|board, wall|paper and wrist|watch
  join the space compounds, prefilter-spelled for both
  spellings.
- **Acronyms**: SMS/VPN/LAN/DNS/SEO/CRM/ERP/IOT/NFC/LCD/
  DNA/HIV/ECG/MRI/VIP/RTO/PUC/AKA/FYI/UI/UX join the
  acronym expansions, official "of/under/as" forms and
  the optimisation spelling included.
- **Metadata**: `volume`, `issue`, `pages` (first-last as
  published), `issn`, `isbn`, `publisher` and `section`
  join the metadata shape (empty when the page publishes
  none), beside the existing doi/journal/rights/prev/next.
- **Track honesty**: chapter and description tracks state
  as labelled links beside the media in markdown and in
  the links list, still never fetched; a track with no
  kind reads as subtitles (the HTML default); a metadata
  track stays out.
- **Structured honesty**: vehicle fuel/transmission/
  mileage/engine/doors/seats/model year/body/drive, book
  illustrator/translator, person award/languages, event
  sponsor/funder/ages, software permissions/storage/
  memory, medical test and place currencies/payment/
  public-access/smoking are stated facts, as published.
- **Chunk context**: an agenda (time entries), Day N:
  itinerary, diary (date entries), [time] chat export or
  year timeline splits by entry repeating its heading
  (no timeless/dayless/dateless continuations); a clean
  entry list only, like the P40–P41 families.
- **Citation folding**: the new place/river/food/acronym/
  compound families fold as presentation — still
  `match: "normalized"`, never claimed exact; a
  different city proves nothing.

## Evidence

- Failing-first: `tests/test_p42_extract_rag.py` (10
  tests) — **9 failed / 1 passed** on base `c7f72b8b`
  (the shell-refusal pin already held); after the batch
  **10 passed**.
- Neighbours (isolated, `--cached-embeddings`, scratch
  `/dev/shm/s42ext`): P17–P42 extract-RAG **406 passed**
  (P41's 396 + 10 new; first run 405 passed / 1 failed —
  the P26 İstanbul tokenize pin, rolled above and
  re-verified in the 406); rag + OPT-4 + legacy RAG +
  deep-knowledge + document + review-tools +
  deep-extraction + structured-extract + multimodal +
  explicit-selection + phase2 hybrid + knowledge-export +
  legacy URL-ingest ownership + P42 **347 passed**
  (first run 335 passed / 5 failed / 5 errors, all
  `database or disk is full` from parallel batches
  filling the 800 MB `/dev/shm`; the two affected files
  re-run alone: 12 passed).
- Real-Chroma probe (ephemeral collection, 14 documents):
  `mangalore port`, `rhodesia copper`,
  `constantinople walls`, `ganga river`,
  `rasogolla sweet`, `sms alert`, `vpn tunnel`,
  `iot devices`, `upload speed`, `toothpaste tube`,
  `microwave oven` and `shimoga rain` queries each
  fetched (prefilter clause against real Chroma) and
  scored the mangaluru / zimbabwe / istanbul / ganges /
  rasgulla / short-message / virtual-private /
  internet-of-things / up-load / tooth-paste /
  micro-wave / shivamogga chunk (12/12).
- Ruff: changed backend files carry 25 findings, the
  same count P41 recorded for the base backend files
  (pre-existing PLW0602/03, PLC0415, TRY300, B905,
  PLR0912/13/17); new/rolled test files clean.

## Leftovers (honest)

- Simplified/Traditional Chinese and Arabic definite-
  article stemming stay unfolded (P29–P41 record).
  Ambiguous abbreviations (st/rd/no/sat/sun, apt, pc,
  `in`/`mi` units, `mum`/`mom`, `bday`, `nr`/`ph` alone,
  `pg`, `bed`, fd/rd/ca, `w/o` wife-of, `ac`, `col`,
  `eng`, `bio`, `ml`, `ai`, `ev`, `sim`, `png`, `ram`,
  `rom`, `wifi`, `led`, `wan`), decade/century, biweekly,
  tonne/ton and unit conversions do not fold. Two-digit
  years (`16/12/26`) do not fold — the century is a
  guess. Multi-word/historical place names (saigon/ho chi
  minh, ceylon/sri lanka, persia/iran, holland/
  netherlands) and general synonyms (cab/taxi,
  lift/elevator, chemist/pharmacy, chai/tea, roti/
  chapati) stay unfolded: spelling and stated-name
  folding, not a thesaurus.
- A form control with no label/name/placeholder renders
  its value/options without a stated label; button text
  stays chrome. `<noscript>` fallback and `<menu>` list
  structure are not stated (P34 record / chrome).
  Image-map area links state in links, not markdown.
  Markdown entities and backslash escapes stay as written
  in extraction. Multi-paragraph section continuation
  chunks still rely on `section_title` metadata (P32
  record). A transcript/agenda/diary entry wrapped onto
  an unindented non-entry line still splits generically
  (clean entry lists only, like reference lists). A
  metadata track and theme-color/manifest/icon/generator
  meta stay unstated (machine/chrome data, not reader
  content).
- Extraction still has no JS rendering; live leg
  unexercised (no live fetch here).
