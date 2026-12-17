# P41-EXTRACT-RAG — renamed places continued (Kerala/Tamil old names, Benares, Burma/Siam/Formosa/Swaziland), tech/everyday acronyms, transliterations/compounds; form submit/multiple honesty, canvas label, video poster, citation/DC/prev-next metadata, structured game/trip/place/sports/menu/term/video fields; transcript/step/log chunk context (2026-12-17)

Branch `p41-extract`, base `7c43bccf` (Phase 40 complete).
Counts 729/4/0 unchanged (verified from
FEATURE_TRACEABILITY.json: 729 Implemented / 4 Partially /
0 not, of 733); language held (search/extraction
correctness for text already stored, not UI i18n); flagged
untouched; local only, no push/packaging, coordinator
merges and consolidates main docs.
No route/tool/step/table/Alembic shape change and no JS
change, so first-load is untouched. No JS rendering is
faked: form destination, canvas label, poster, metadata
and structured fields read what the page/document
published; an empty mount shell and a private Order shell
still refuse (pinned). SSRF/privacy boundaries preserved:
nothing new is fetched (form action, poster and prev/next
are stated, never followed), hidden/password/file values
and button chrome still never surface, and script/data
form actions are not stated as addresses.

## Audit (probed in code before claiming a gap)

- **Renamed places, continued**: jubbulpore/jabalpur,
  quilon/kollam, alleppey/alappuzha, calicut/kozhikode,
  trichur/thrissur, palghat/palakkad, cannanore/kannur,
  tuticorin/thoothukudi, conjeevaram/kanchipuram,
  trichinopoly/tiruchirappalli, benares/varanasi,
  burma/myanmar, siam/thailand, formosa/taiwan and
  swaziland/eswatini scored with the place term unmatched
  (the P38–P40 lists stopped earlier). Holland stays out —
  a region, not the country's other name; saigon/ho chi
  minh, ceylon/sri lanka and persia/iran stay out (multi-
  word/historical readings the alias pair cannot settle).
- **Tech/everyday acronyms**: cpu/gpu/ssd/hdd/api/sdk/url/
  faq/wfh/ceo/cfo/cto/ias/ips/ncert/hra/ctc/lpa/hdmi/diy/
  asap scored incompletely against their expansions
  (central processing unit, frequently asked questions,
  work from home, house rent allowance, cost to company…).
  `ram`/`rom`/`wifi` stay out — a name, a rival reading
  and a coined brand word.
- **Transliterations/compounds**: koran/quran,
  mohammed/mohammad/muhammad, mecca/makkah,
  medina/madinah, ramzan/ramadan, hajj/haj, laxmi/lakshmi,
  ganpati/ganesh, cauvery/kaveri, dosai/dosa,
  sambhar/sambar, poori/puri and parantha/paratha were
  unmatched; backpack/download/chatbot/checkout/feedback/
  supermarket/earthquake/playground/workplace/marketplace
  did not meet their spaced spellings.
- **Extraction dishonesty/drops**: a form stated neither
  where it submits nor by which method, and a multiple
  select read as a single choice; a canvas aria-label
  vanished (only ≥3-word fallback text was kept, so a
  labelled chart with short fallback disappeared whole);
  a video poster stated only in the images list with empty
  alt, never in the markdown; citation DOI/journal, DC
  rights and prev/next series links were dropped from
  metadata (citation author/date/pdf and license already
  kept — audited, not repeated).
- **Structured drops**: VideoGame platform/players/play
  mode, TouristTrip itinerary/audience, place coordinates/
  tourist type/free-entry, SportsEvent home/away teams,
  MenuItem calories/diet, DefinedTerm code/glossary and
  VideoObject plain `interactionCount` were all dropped.
  Order/Invoice/Reservation/Question shells stay refused
  by the P28 non-content record (private/value objects,
  not page content) — audited, not overturned.
- **Chunk context loss**: a transcript split mid-turn
  (continuation opened "river." with the speaker lost), a
  Step N: list split mid-step ("soup gently…"), and a
  timestamped log split mid-line (tail orphaned from its
  timestamp). Q&A/clause/changelog/diff/quote/verse lists
  already split at entry boundaries — audited, no defect.
- **Citation refusal**: quotes differing only in the new
  place/acronym/transliteration/compound spellings were
  refused.

## What landed

- **Renamed places**: the fifteen place pairs above join
  the alias families (prefilter spells both sides through
  the variant terms, verified in the pairs test).
- **Acronyms**: CPU/GPU/SSD/HDD/API/SDK/URL/FAQ/WFH/CEO/
  CFO/CTO/IAS/IPS/NCERT/HRA/CTC/LPA/HDMI/DIY/ASAP join the
  acronym expansions, official "of/and/it" forms included.
- **Transliterations/compounds**: the thirteen spelling
  families above join the aliases; back|pack, down|load,
  chat|bot, check|out, feed|back, super|market,
  earth|quake, play|ground, work|place and market|place
  join the space compounds, prefilter-spelled for both
  spellings.
- **Form/media honesty**: a form states its published
  destination and explicit method (`Form submits to
  /subscribe (post)`; script/data actions never stated);
  a multiple select states `choose multiple`; a canvas
  states its aria-label/title beside any fallback text; a
  video poster renders as a labelled link beside the
  media in markdown, still never fetched.
- **Metadata**: `doi`, `journal`, `rights`, `prev_url`
  and `next_url` join the metadata shape (empty when the
  page publishes none), beside the existing author/
  published/pdf_url/license_url.
- **Structured honesty**: game platform/players/play mode,
  trip itinerary/audience, place coordinates/audience/
  free-or-not, sports home/away/competitors, menu
  calories/diet, term code/glossary and video view count
  (both spellings) are stated facts, as published.
- **Chunk context**: a transcript (≥2 speakers), Step N:
  list or timestamped log splits by entry repeating its
  heading (no speakerless/stepless/timestampless
  continuations); one repeated label stays prose.
- **Citation folding**: the new place/acronym/
  transliteration/compound families fold as presentation —
  still `match: "normalized"`, never claimed exact; a
  different city/institution proves nothing.

## Evidence

- Failing-first: `tests/test_p41_extract_rag.py` (11
  tests) — **10 failed / 1 passed** on base `7c43bccf`
  (the shell-refusal pin already held); after the batch
  **11 passed**.
- Neighbours (isolated, `--cached-embeddings`, scratch
  `/dev/shm/p41ext`): P17–P41 extract-RAG **396 passed**
  (P40's 385 + 11 new); rag + OPT-4 + legacy RAG +
  deep-knowledge + document + review-tools +
  deep-extraction + structured-extract + multimodal +
  explicit-selection + phase2 hybrid + knowledge-export +
  legacy URL-ingest ownership + P41 **346 passed**.
- Real-Chroma probe (ephemeral collection, 14 documents):
  `calicut beach`, `benares ghat`, `burma teak`,
  `cpu cooler`, `faq page`, `wfh policy`, `hra claim`,
  `koran verses`, `ramzan fasting`, `cauvery water`,
  `backpack straps`, `download speed` and
  `checkout counter` queries each fetched (prefilter
  clause against real Chroma) and scored the kozhikode /
  varanasi / myanmar / central-processing / frequently-
  asked / work-from-home / house-rent / quran / ramadan /
  kaveri / back-pack / down-load / check-out chunk
  (13/13).
- Ruff: changed backend files + new test file carry 25
  findings, the same count P40 recorded for the base
  backend files (pre-existing PLW0602/03, PLC0415, TRY300,
  B905, PLR0912/13/17; `_split_reference_unit` and
  `notes_for` gained the noqa their sibling splitters
  carry).

## Leftovers (honest)

- Simplified/Traditional Chinese and Arabic definite-
  article stemming stay unfolded (P29–P40 record).
  Ambiguous abbreviations (st/rd/no/sat/sun, apt, pc,
  `in`/`mi` units, `mum`/`mom`, `bday`, `nr`/`sec`/`ph`
  alone, `pg`, `bed`, fd/rd/ca, `w/o` wife-of, `ac`,
  `col`, `eng`, `bio`, `ml`, `ai`, `ev`, `sim`, `png`,
  `ram`, `rom`, `wifi`), decade/century, biweekly,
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
  record). A transcript turn wrapped onto an unindented
  non-speaker line still splits generically (clean entry
  lists only, like reference lists).
- Extraction still has no JS rendering; live leg
  unexercised (no live fetch here).
