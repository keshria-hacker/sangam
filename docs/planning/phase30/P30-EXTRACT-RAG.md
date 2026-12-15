# P30-EXTRACT-RAG — format controls, chillu/anusvara/kana folds, digraph spellings, wrong-legacy charsets, devalue shells, chunk grapheme safety (2026-12-15)

Branch `p30-extract`, base `7ae922bd` (Phase 29 complete).
Counts 729/4/0 unchanged; language held (search/extraction
correctness for text already stored, not UI i18n); flagged
untouched; local only, no push/packaging/white-box, coordinator
merges. No route/tool/step/table/Alembic shape change and no JS
change, so first-load is untouched. JS-shell honesty kept:
embedded payloads (including Nuxt devalue) are read as
published and stated — no JS rendering claimed or faked. No
external code adapted; the devalue format is decoded from its
published shape, bounded and cycle-safe.

## Audit (probed in code before claiming a gap)

- **Words split by decoration**: bidi/format controls and
  variation selectors inside a word (`hel<LRM>lo`, from RTL
  extraction) tokenised as two fragments; BM25 0, never
  prefetched. Sinhala words fragmented at every vowel sign
  (the marks were outside the token continuation ranges and
  were dropped), as did Syriac/Thaana/NKo/Samaritan/Mandaic/
  Philippine/Mongolian/Limbu/Buginese/Tai Tham/Sundanese/
  Batak/Lepcha/Syloti/Saurashtra/Kayah/Rejang/Cham/Tai Viet/
  Meetei marks. Kangxi radicals (⼀) and squared Latin (🄱)
  tokenised to nothing.
- **Spellings that never met**: Malayalam chillu vs
  consonant+virama (അവൻ/അവന്), Indic anusvara vs nasal
  conjunct (हिंदी/हिन्दी, संगम/सङ्गम) and candrabindu
  (हँसी/हंसी), Japanese homophone/small/iteration kana
  (づ/ず, ぢ/じ, きゃ/きや, 人々/人人), Ethiopic homophone
  series (ሠላም/ሰላም), the three Georgian scripts
  (ႠႡ/აბ), Urdu ھ/ہ and ے/ی, Germanic digraphs
  (Mueller/Müller, Soeren/Søren) in both directions, tech
  names (cpp/C++, csharp/C#, dotnet/.NET), NBSP-grouped
  numbers (1 000), fractions (½ vs 1/2), degree units
  (30℃ vs 30c), micro units (µg vs ug), and compound
  separators minus/figure-dash/horizontal-bar/fullwidth
  slash/one-dot-leader/fullwidth underscore. Modifier-
  apostrophe contractions (donʼt) never joined.
- **Citation/rerank honesty**: a vector distance of -1 crashed
  the rerank (division by zero), NaN poisoned scores, bool
  counted as distance 1; citations claimed float chunk
  indexes and non-string titles; `validate_citations`
  ignored a named `chunk_index` (a quote in another chunk of
  the same file "proved" the cited position) and accepted
  one-word quotes as proof.
- **Charsets**: ISO-2022-JP/KR bodies without a declaration
  stayed escape soup; gbk/euc-kr/big5 labels decoded with the
  strict codec instead of the browser superset (GB18030/
  windows-949/Big5-HKSCS), so superset-only characters were
  replacement soup; legacy bytes under a *different* legacy
  declaration (EUC-JP declared Shift_JIS and reverse, Big5
  declared GBK, cp1251 declared windows-1252 — the P29
  leftover) stayed soup; KOI8-R and Czech cp1250 undeclared
  were "recovered" into the wrong script; short UTF-8 under
  a cp1251 declaration missed the mojibake marker (the pair
  reads Г© through that lens, not Ã©).
- **Shells refused/dropped**: Nuxt `__NUXT_DATA__` (devalue),
  Remix `__remixContext`, Nuxt 2 `__NUXT__`, SvelteKit
  fetched-data scripts, generic `application/json` payloads
  and WordPress `{rendered}` title/content were refused
  `js_only`; an iframe `srcdoc` document was refused empty.
  Structured shells dropped published transcripts
  (VideoObject/Podcast), Quotation text (refused outright),
  HowTo supplies/tools, JobPosting benefits/qualifications,
  Product GTIN/SKU/MPN and reviews, Movie actors, Apartment
  floor size/bathrooms.
- **Chunking data loss**: separator capture groups (`(---)`)
  landed in the index as their own chunks; an empty-matching
  separator (`x*`) shredded text into single characters;
  setext headings never started a unit; a ```` ```` ```` fence
  was "closed" by a ``` inside it, splitting code at a
  comment; form-feed page breaks glued inside chunks; hard
  cuts could start a chunk on a bare Mc vowel sign
  (combining class 0), split a ZWJ emoji, a skin-tone
  modifier, or a flag's regional-indicator pair.
- **Audited, no defect**: SSRF numeric host forms
  (0x7f.0.0.1, 2130706433, 0177.0.0.1, 127.1, IPv4-mapped
  IPv6, localhost., *.localhost) all resolve-and-reject via
  the pinned fetcher; extraction caps already state true
  totals (links/images/headings/tables/code/feed/CSV
  probed). MCP HTTP servers are user-configured and
  approval-bound; pinning them would break intentional LAN
  servers, so that sibling is left as designed.

## What landed

- **Token marks + decoration joins**: continuation ranges for
  the fragmented scripts above; Kangxi/radical/squared
  letters tokenise and fold; bidi/format controls and
  variation selectors join words in tokenize and are spelled
  across in the prefilter regex.
- **Fold families with prefilter parity**: chillu and
  anusvara/candrabindu canonicalise in the fold, and the
  spelling regex gains multi-character alternatives so the
  conjunct/chillu document forms are fetched; kana
  homophone/small/iteration folds with kana-variant clauses;
  Ethiopic/Georgian/Urdu variant letters fold with
  equivalence classes and wider spelling-regex ranges;
  compound separators and modifier apostrophe join;
  NBSP-grouped numbers, fractions, degree/micro units meet.
- **Digraph + tech spellings**: tokenize emits the digraph
  variant beside the fold (Mueller beside muller) and the
  collapsed form for consonant-ue-consonant, coverage counts
  a variant group as one piece of evidence, and the
  prefilter spells umlaut forms via ligature alternatives.
  C++/C#/.NET fold to cpp/csharp/dotnet with document-form
  clauses. One tokenize pin updated (Søren now also emits
  soeren, mirroring the P29 snake_case pin updates).
- **Honesty guards**: rerank accepts only finite
  non-negative distances; citations claim only real integer
  chunk indexes and string fields; citation validation
  honours a named chunk and refuses one-word quotes.
- **Charsets**: ISO-2022 signature decoding when undeclared;
  superset codecs for gbk/euc-kr/big5 labels; declared-
  legacy mismatch recovery (scored candidates, wider margin,
  minority-accent guard and broken-baseline bypass, genuine
  declared readings untouched); KOI8-R/cp1250/cp1254/cp1257/
  mac_roman candidates with central-European common letters;
  cp1251-lens mojibake marker.
- **Embedded shells**: devalue unflattening for
  `__NUXT_DATA__` (bounded, cycle-safe, tagged types degrade
  to data), Remix/Nuxt2 assignments, SvelteKit fetched-data
  (inner JSON body), generic `application/json` payloads
  (JSON-LD excluded), WordPress rendered shapes, and iframe
  `srcdoc` as a stated fallback. Nav/user/config subtrees
  still skipped; a visible article is never replaced.
- **Structured facts**: transcripts render as a stated
  section, Quotation text/speaker extract, HowTo
  supplies/tools, JobPosting benefits/qualifications/
  responsibilities, Product identifiers and capped reviews
  with true totals, Movie actors, Apartment floor
  size/bathrooms — all exactly as published.
- **Chunking**: separator captures become non-capturing and
  empty-matching separators fall back to paragraphs
  (lookahead separators still work); setext headings and
  fence-length tracking; form-feed/VT/NEL breaks;
  grapheme-safe hard cuts (Mc marks, virama/ZWJ clusters,
  skin tone, variation selectors, flag pairs).

## Evidence

- Failing-first: `tests/test_p30_extract_rag.py` (26 tests) —
  25 failed / 1 passed on base `7ae922bd`; after the batch
  **26 passed**.
- Neighbours (isolated, `--cached-embeddings`, two halves
  after shared `/dev/shm` ENOSPC artifacts): P17–P30
  extract-RAG + phase2 hybrid + rag + OPT-4 + legacy RAG +
  document **466 passed** (178 + 288, including the updated
  Søren pin); review-tools + websearch + stab12 fusion
  **80 passed, 1 skipped**. One earlier combined run showed
  only ENOSPC collection errors from parallel workers;
  re-run clean in halves, not a code seam.
- Real-Chroma probe: mueller/हिंदी/അവന്/wellknown/ሠላም/
  აბგ/ず/hello/cpp/1000 queries fetched exactly the
  Müller/हिन्दी/chillu/minus-compound/Ethiopic/Georgian/
  づ/bidi-split/C++/NBSP-grouped chunks; an unrelated chunk
  was never fetched.
- Ruff: new test file clean; changed backend files carry
  24 findings, the same count as the base (pre-existing
  B905/TRY300/PLW0603/PLC0415).

## Leftovers (honest)

- Simplified/Traditional Chinese and variant kanji
  (学习/學習, 国/國) still do not fold — no conversion table
  is bundled and none is faked. Arabic definite-article
  stemming stays unfolded (P29 decision). Space-spelled
  compounds (`well known`) still do not join (P29 leftover).
  "oe"/"ae" digraphs do not collapse (poet/Michael), so a
  plain-ASCII query (soren) does not meet a digraph-spelled
  document (Soeren) — the umlaut and digraph queries do.
- Short legacy snippets (<10 non-ASCII), a mostly-ASCII
  Turkish cp1254 body (minority-accent guard), and very
  short UTF-8 under a multibyte declaration still decode as
  declared. Astro island props and Next flight/RSC payloads
  stay refused rather than guessed at; OpenGraph-only
  shells stay refused (a preview is not the article).
- Extraction still has no JS rendering; live leg
  unexercised (no live fetch in this batch).
