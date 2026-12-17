# P51-EXTRACT-RAG — search folding, extraction honesty, RAG chunk/citation depth (Phase 51)

Branch `p51-extract`, base `9e82c9ae` (Phase 50 consolidation).
Counts unchanged: **729 Implemented / 4 Partially / 0 Not
implemented of 733**. The 4 Partials stay honestly Partial
(SG-0095 by re-decision, SG-0184/SG-0189 needing live-provider
runs, SG-0676 needing a live real-time voice engine). No route,
tool, step type, table, setting, Alembic revision or frontend
JS change. Language held (search folding for already-stored
text is not UI i18n expansion), flagged decisions untouched,
no push, no packaging, main tree untouched, RESUME/CODEX heads
not edited. Owner laptop/phone retest pending; chat/mobile are
not claimed fixed for him from local numbers. Phase 51 is
**not** claimed complete by this batch.

This batch adds one top-level test file
(`tests/test_p51_extract.py`), so the measured shape moves
**686 → 687 test files (680 → 681 top-level)**;
`scripts/count_docs_numbers.py --check-arch` after the batch
reports 687 test files / 111 route modules / 1,352 endpoint
rows / 188 tables / 71 Alembic revisions / 162 frontend JS /
30 feature tabs and exit 0. Central current-shape docs are the
coordinator's consolidation, as in prior batches.

## Search folding depth — what landed

Failing-first: new `tests/test_p51_extract.py` on base
**12 failed / 2 passed** (the 2 passes are the
name-only/private/chrome structured-shell and empty-shell
refusal pins; two rival-reading place pairs were swapped for
Sanchi/Orchha after that run, before implementation, with the
same failure families). Every pair below was probed unmatched
on base (BM25/coverage/single-term prefilter did not already
satisfy it), except the dropped-"Limited" acronym edits.

- **Renamed places continued (116 pairs)** in `_ALIAS_PAIRS`,
  including Sanchi/Sanchee, Orchha/Oorchha, Ujjain/Oojein,
  Raipur/Rypoor, Thane/Tanna, Vijayawada/Bezawada,
  Ahmedabad/Ahmadabad, Karachi/Kurrachee,
  Faisalabad/Lyallpur, Ho Chi Minh/Saigon and the further old
  spellings in the test list. Rival readings stay out:
  Indur already folds to Nizamabad (not Indore), beer is a
  drink (not Beed), and the earlier sail/bel/gail/cwc/dst
  exclusions stand, pinned.
- **Food/ingredient transliterations (62 pairs)**, including
  khichuri/khichudi, chapati/chapathi, laddu/ladoo, ghee/ghi,
  nimbu/neembu, roti/rotti, samosa/samosaa and the further
  spellings in the test list. Synonyms stay out; this is
  spelling folding, not a thesaurus.
- **Indian acronyms (51 new)** in `_ACRONYM_EXPANSIONS`
  (DICGC, ECGC, PGCIL, APTEL, CEA, MNRE, SECI, EIL, IGL, MGL,
  PPAC, DGH, CIL, SCCL, RINL, HZL, KIOCL, MECL, NWDA, MRVC,
  CSL, NIACL, OICL, UIIC, NFRA, ICMAI, CIFE, CTCRI, IIHR,
  IISR, IIPR, IIMR, IGFRI, CAZRI, NBPGR, NBAIR, NACO, IDSP,
  CDSCO, NIPER, CCRH, CCRUM, CCRS, CCRYN, DBT, DSIR, NCPOR,
  NCMRWF, HSFC, ISTRAC, KGMU), centre/center and
  organisation/organization folded, plus **6 dropped-PSU-
  "Limited" edits** (NPCIL, KRCL, MOIL, NALCO, NSDL, CDSL).
  DBT is direct benefit transfer only; a biotechnology phrase
  does not prove a DBT quote (pinned).
- **Joined/spaced compounds (124)** in `_SPACE_COMPOUNDS`,
  both directions, including schoolshoes, hotwater,
  chickenbiryani, masalachai, wheatflour, uraddal and
  fruitsalad.
- **Prefilter parity**: a variant term alone spells the
  document form in `keyword_where_document`; BM25 > 0 and
  coverage 1.0. Real-Chroma check below.

## Extraction honesty — what landed

Links are stated labelled and never fetched; no JS rendering
is faked; nothing is loaded or submitted.

- **Metadata link destinations**: `rel=icon`,
  `apple-touch-icon`, `pingback`, `webmention`, `me`,
  `privacy-policy` and `terms-of-service` now state as
  `icon_url`, `apple_touch_icon_url`, `pingback_url`,
  `webmention_url`, `me_url`, `privacy_policy_url` and
  `terms_of_service_url`, resolved like canonical/license.
  Stylesheet/preload/preconnect stay out as rendering/
  connection hints, not published destinations (pinned).
- **Srcset variants (the P50 leftover)**: every published
  candidate states beside the chosen image in an
  "Image sizes:" list with its descriptor (chosen marked)
  and its media/type/sizes condition, for `<picture>`
  sources and plain `<img>` alike; capped at 10 shown with
  the true remainder stated; `data:`/non-http(s) variants
  skipped; the images list still carries only the chosen
  variant. Image width/height now also state in markdown.
- **Structured shells/fields**: `Legislation` is a known kind
  (identifier/date/jurisdiction/type/legal force as a word,
  never a schema.org address); AnatomicalStructure
  (body location, sub-structure) and SpecialAnnouncement
  (posted/expires/area) no longer refuse for lacking those
  facts. A generic extra-facts sweep states published fields
  that dropped whole: course syllabus/financial aid;
  business/organisation/place employees, slogan, tax/VAT ID,
  branch, students, principal, medical specialty, available
  service, accepting patients, IATA/ICAO, length, founder,
  free/public access, hours; media embed/creator/caption/
  licence/credit/copyright/feed; service category/audience/
  terms/output; medical alternate name/anatomy/code with
  coding system; game audience; vehicle VIN/engine power/
  fuel consumption; track ISRC and episode number/date.
  Quantitative/medical-code dicts render value + unit/system;
  script addresses are never handed out; a fact already
  stated is never repeated. The reservation/order/invoice/
  ticket/permit family is excluded from the sweep, so a
  private id+status shell stays refused; name-only shells
  and BreadcrumbList chrome stay refused (pinned). A
  plain-string `amenityFeature` ("Lift, Parking") no longer
  iterates as single letters, and `petsAllowed` yes/no states
  beside true/false, in both branches.
- **HTML element drops**: an audio `<track
  kind="transcript">` states labelled in markdown and the
  links list (metadata tracks stay out); form `<progress>`
  and `<meter>` state their published values; object
  `<param>` values and iframe sandbox/allow/loading state
  beside the embed, never loaded. A `<template>` stays out
  whole: it is an inert blueprint, not published page text
  (the P20 ghost pin, re-checked here — stating it labelled
  was tried and reverted against that pin), and a
  template-only shell still refuses.

## RAG chunking/citation — what landed

- **Labelled entries**: 91 further labels (Outcome, Theme,
  Pillar, Focus, Area, Domain, Stream, Pod, Tribe, Guild,
  Circle, Forum, Panel, Review, Audit, Inspection, Survey,
  Study, Trial, Experiment, Prototype, Demo, Workshop,
  Seminar, Webinar, Conference, Summit, Expo, Fair, Show,
  Concert, Play, Opera, Ballet, Tournament, League, Cup,
  Marathon, Triathlon, Course, Curriculum, Syllabus, Lab,
  Studio, Clinic, Camp, Retreat, Expedition, Voyage, Ferry,
  Cruise, Drive, Ride, Walk, Hike, Trek, Climb, Swim, Dive,
  Ski, Surf, Venue, Hall, Arena, Stadium, Theatre, Cinema,
  Gallery, Library, Museum, School, College, Hospital,
  Pharmacy, Market, Mall, Shop, Store, Hotel, Resort,
  Hostel, Lodge, Cottage, Villa, Apartment, House, Flat,
  Room, Suite, Cabin, Tent and related entries in the test
  list), and labelled numbers now also read roman numerals
  and single capital letters (`Section I`, `Chapter IV`,
  `Appendix A`, `Grade A`).
- **Entry shapes (the P50 letter/roman leftover)**: `a.`,
  `a)`, `i.`, `ii.`, `A.`, `II.`, bracketed/paren letter and
  roman (`[a]`, `(a)`, `(ii)`), number colon/dash
  (`1: item`, `1 - item`), abbreviated entries (`Fig. 1`,
  `Eq. 1`, `No. 1`, `Ref. 1`, `Sec. 1`, Art/Para/Vol/Ch/Pt)
  and time-range sessions (`9:00-10:00 session`). The
  clean-list rule stands: every line must carry the same
  shape, so prose mentioning a figure or time range in
  passing does not split by it.
- **Citation normalization**: the new place/food/acronym/
  compound families fold in `_normalize_quote`, always
  `normalized`, never exact, with negative pins (DBT/
  biotechnology, DST/clock). The spaced/canonical form uses
  the already-folded word where one exists (khichdi, kochi,
  biriyani, daal, vegetarian, pine apple, sugar cane,
  Indian Space Research Organisation) so it meets the folded
  source; NPCIL's citation expansion drops "Limited".

## Evidence

- Failing-first on base: **12 failed / 2 passed** (above).
- New file alone: **14 passed**.
- Neighbours (P51 + P50 extract + P49 docs-extract +
  P17–P46 extract-RAG + deep extraction + `test_rag.py` +
  `test_document.py`, `--cached-embeddings`, scratch
  `/dev/shm/p51e`): **710 passed**. One neighbour failure on
  the first run was the P20 template-ghost pin; the template
  stating was reverted (above) and the suite re-ran clean.
- Real-Chroma check: ephemeral collection, 80 representative
  documents (places, food, acronyms, compounds, dropped-
  Limited), each query's `keyword_where_document` clause
  applied against real Chroma fetched its document and
  coverage was 1.0 — **80/80**.
- Ruff: new test file clean; changed code files show the
  same 25 pre-existing findings as the base files, none
  added (one added UP034 was found and fixed).
- `scripts/count_docs_numbers.py --check-arch` exit 0 (687
  test files after this batch's new test file; all other
  shape numbers unchanged).

## Honest leftovers

- Synonyms stay out; spelling folding is not a thesaurus.
  Rival readings stay out (Indur/Nizamabad, beer,
  sail/bel/gail/cwc/dst and similar ambiguous short forms).
- BreadcrumbList remains site chrome; name-only structured
  shells and private id+status shells stay refused.
- Stylesheet/preload/preconnect/dns-prefetch hints are not
  stated as destinations. Template content stays out whole.
- Two-digit-year statement lines still do not fold; the
  century is a guess.
- No live-provider, mailbox, voice-engine or owner-device
  leg exercised; SG-0184/SG-0189/SG-0676 remain Partial and
  SG-0095 remains Partial by re-decision.
- Chat/mobile not claimed fixed for Abhishek until his
  laptop/phone retest. No push without a fresh explicit
  instruction; packaging gate stands (finished Sangam is a
  separate desktop app in its own window/environment, never
  browser-based).
