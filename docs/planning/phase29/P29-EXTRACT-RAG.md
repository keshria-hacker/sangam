# P29-EXTRACT-RAG — compound/kana search, lying charsets both ways, nested shells, embedded state (2026-12-15)

Branch `p29-extract`, base `c4fb1830` (Phase 28 complete).
Counts 729/4/0 unchanged; language held (search/extraction
correctness for text already stored, not UI i18n); flagged
untouched; local only, no push/packaging/white-box, coordinator
merges. No route/tool/step/table/Alembic shape change and no JS
change, so first-load is untouched. SSRF/robots paths untouched;
JS-shell honesty kept (embedded payloads are read as published
and stated — no JS rendering claimed or faked). No external
code adapted.

## Audit (probed in code before claiming a gap)

- **The Phase 28 leftover, confirmed**: hyphenated/compound
  spellings (`well-known` vs `wellknown`, `Node.js` vs
  `nodejs`, `e-mail` vs `email`, `mother-in-law`,
  `snake_case`, `TCP/IP`, `o'clock`) scored BM25 0 in both
  directions and were never prefetched. Sibling: hiragana/
  katakana spellings of one word (とうきょう vs トウキョウ,
  かたかな vs カタカナ/ｶﾀｶﾅ) never met.
- **Decoding dishonesty, both directions**: a UTF-8 body under
  a Shift_JIS/GBK/EUC-KR/Big5 declaration, Hindi UTF-8 under
  iso-8859-1, and Russian UTF-8 under cp1251 all came in as
  mojibake soup (the P28 single-byte rule only knew Ã/Â
  markers). Legacy bytes (Shift_JIS, EUC-JP, GBK, Big5,
  EUC-KR, cp1251, cp1256, cp1253, cp1255, cp874) under a
  utf-8 or missing declaration always fell back to
  windows-1252 soup.
- **Nested structured shells refused/dropped**: an Article as
  a WebPage's `mainEntity` inside `@graph`; Book chapters in
  `hasPart`; ClaimReview (claim in `claimReviewed`, verdict in
  `reviewRating`); Dataset distributions/variables;
  DiscussionForumPosting `text` and comments; QAPage
  suggested answers beside the accepted one; NewsArticle
  abstract beside the body.
- **Embedded app state refused**: a Next.js shell publishing
  its article in `__NEXT_DATA__` (or `window.__INITIAL_STATE__`
  / Apollo state) raised `js_only` even though the content is
  in the served HTML.
- **Citation offsets**: a bool span (`True` is an `int`) and a
  span far longer than the chunk text claimed provenance at a
  position that cannot exist.

## What landed

- **Compound spellings fold** (`hybrid_retrieval._compounds`):
  `tokenize` keeps the parts and also emits the joined
  compound for separator-joined words (`-._/'’` and kin,
  stopword parts included in the join: mother-in-law,
  state-of-the-art), mirroring camelCase whole+parts.
  Pure-number joins (2026-12-15, 3.14) are not compounds and
  a space never joins. The spelling-regex prefilter allows a
  compound separator between letters, so `wellknown`
  prefetches `well-known`/`Node.js`/`e-mail` chunks; coverage
  counts a compound and its parts as one piece of evidence.
  Two `snake_case` tokenize pins updated (parts kept, joined
  form added).
- **Kana folds**: katakana (and halfwidth katakana) fold to
  hiragana in `_fold_token`; the prefilter adds katakana and
  halfwidth substring clauses for kana terms. Verified
  against a real Chroma collection together with the compound
  clauses: well-known/Node.js/e-mail/mother-in-law/
  トウキョウ/かたかな chunks fetched for joined/hiragana/
  katakana queries, an unrelated chunk not fetched.
- **UTF-8 wins over a lying legacy declaration**: a body that
  is valid UTF-8 with ≥6 non-ASCII characters is UTF-8
  whatever legacy charset it declares (genuine legacy bytes
  do not form valid UTF-8 throughout); the P28 mojibake-marker
  rule for shorter bodies is generalised to any
  lead+continuation pair seen through a single-byte lens
  (cafÃ©, à¤¹, Ð°). ISO-2022 declarations are exempt.
- **Legacy recovery under utf-8/no declaration**: candidate
  readings (cp932, gb18030, big5, euc_kr, euc_jp, cp1251,
  cp1256, cp1255, cp1253, cp874) are scored by common-letter
  content of one script (private-use/halfwidth/capital-inside-
  word/script-mix penalties; Han+kana allowed as Japanese).
  Only a clear winner over the cp1252 reading counts, and a
  reading whose accented letters are a minority — genuine
  French/German/Spanish cp1252 — is never second-guessed.
  Binary-ish bodies keep replacement behaviour.
- **Nested shells**: `mainEntity` entities flatten into the
  structured items (bounded depth, breadth-first, non-content
  types excluded); `hasPart`/`episode`/`track` parts render
  with a stated 20-part cap; ClaimReview verdict, Dataset
  variables/downloads, discussion text + comments (20 shown,
  true total stated), QAPage accepted+suggested answers, and
  abstract+body all extract as published.
- **Embedded state**: `__NEXT_DATA__` and
  `__INITIAL_STATE__`/`__PRELOADED_STATE__`/`__APOLLO_STATE__`
  JSON payloads are walked (bounded nodes/depth/list size,
  user/session/auth/menu/config subtrees skipped) for
  title+body objects with a real body (≥15 words); the three
  longest render with a stated cap, HTML in bodies stripped,
  and the warning says the text came from data embedded in
  the page, not from running JavaScript. Nav-only payloads
  stay refused; a visible article is never replaced.
- **Citation spans** are claimed only for real integer spans
  no longer than the chunk text (bool rejected); a bool or
  negative `chunk_index` becomes `None`.

## Evidence

- Failing-first: `tests/test_p29_extract_rag.py` (19 tests) —
  15 failed / 4 passed on base `c4fb1830`; after the batch
  **19 passed**.
- Neighbours (isolated, `--cached-embeddings`): 20 files
  (P17/P18/P20/P21/P22/P23/P24/P25/P26/P27/P28/P29 extract-RAG
  + phase2 hybrid + rag + OPT-4 + legacy RAG + stab4 + websearch
  + memory + stab12 fusion) **400 passed, 1 skipped**.
- Delta re-run after final edits (P29 + P28 + document):
  **168 passed**. (An earlier delta attempt showed 24
  failures, all `ENOSPC` on the shared `/dev/shm` scratch from
  parallel workers; re-run clean, not a code seam.)
- Real-Chroma probe: compound and kana clauses fetched the
  well-known, Node.js, e-mail, mother-in-law, トウキョウ and
  かたかな chunks for joined/plain queries; an unrelated
  chunk was not fetched.
- Ruff: `tests/test_p29_extract_rag.py` clean; changed backend
  files carry only the pre-existing B905/TRY300 findings
  present on the base.

## Leftovers (honest)

- A space-spelled compound (`well known`, `node js`) still
  does not fold into the joined form (`wellknown`, `nodejs`)
  in BM25 — adjacent-word joining would mint a compound for
  every word pair. Parts still match part queries.
- Prefilter spelling clauses still cover the first 8 terms;
  Arabic definite-article stemming and other morphology stay
  unfolded. www vs bare host and /index.html vs / stay
  undeduped (they can be different pages).
- Legacy recovery needs ≥10 non-ASCII characters and a clear
  score margin: short legacy snippets, a legacy declaration
  over different legacy bytes (Shift_JIS declared EUC-JP),
  and declared-single-byte over multibyte bytes still decode
  as declared. GB18030-only characters under a gbk
  declaration still replace.
- Embedded-state reading covers plain-JSON payloads only:
  Nuxt devalue (`__NUXT_DATA__`), Next flight/RSC data and
  Gatsby page-data stay refused rather than guessed at.
  Structured-first still keeps visible text when a shell
  shows ≥50 words of teaser. Live leg unexercised (no live
  fetch in this batch).
