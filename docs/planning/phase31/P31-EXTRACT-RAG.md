# P31-EXTRACT-RAG — hyphenation/inflection search, metadata honesty, RDFa/@id, chunk context, citation ranges (2026-12-16)

Branch `p31-extract`, base `eff22c31` (verification complete).
Counts 729/4/0 unchanged; language held (search/extraction
correctness for text already stored, not UI i18n); flagged
untouched; local only, no push/packaging, coordinator merges.
No route/tool/step/table/Alembic shape change and no JS change,
so first-load is untouched. JS-shell honesty kept: embedded
payloads are read as published and stated — no JS rendering
claimed or faked. SSRF boundaries preserved: a meta-refresh
target is stated, never followed by the extractor, and
non-http(s) canonical/redirect/image addresses are dropped
rather than handed to consumers as links.

## Audit (probed in code before claiming a gap)

- **Words search could not see**: PDF/print line-break
  hyphenation (`exam-\nple`) scored BM25 0 and was never
  prefetched; regular English inflection never met
  (`cats`/`cat`, `cities`/`city`, `running`/`run`,
  `John's`/`John`, `children`/`child`); ordinals and number
  words (`1st`/`first`) and unit/currency symbols (`50%`,
  `30°`, `Ω`, `Å`, `₹`) never met their spelled forms.
- **Metadata dishonesty/drops**: `rel` token lists
  (`rel="alternate canonical"`) were missed; a `javascript:`
  canonical and `data:` og:image were kept as provenance;
  conflicting canonicals silently took the last; a
  meta-refresh target was invisible (a refresh-only shell was
  refused as "empty" without naming where it points);
  repeated `author`/`article:tag` fields and Dublin
  Core/PRISM/eprints fields were dropped; an `og:image:alt`
  attached to the wrong image when images repeated.
- **Structured data**: JSON-LD `@id` references
  (`author: {"@id": "#author"}`) never resolved, a Person or
  WebPage name beat the Article headline for the title/type,
  and author lists truncated to the first name. RDFa
  (`typeof`/`property`) was dropped entirely.
- **Accessible text dropped**: block MathML `alttext`,
  meaningful SVG `<desc>`, an open `<dialog>`, ruby readings
  (glued `漢kan字ji`), and caption/subtitle tracks; a
  `<picture>` fallback was listed as a second image.
- **Chunk context loss**: a heading accreted as its own
  chunk, markdown tables split mid-row with no header in
  later chunks, fenced code split without its fence/language.
- **Citation refusal of true quotes**: quotes differing only
  in smart quotes, whitespace/NBSP, dash style, case or
  line-break hyphenation were refused; ellipsis quotes and
  quotes spanning a named chunk range had no way to validate.
- **Charset**: `x-user-defined` decoded as windows-1252,
  inventing smart quotes; the WHATWG encoding maps
  0x80–0x9F to U+F780–U+F79F.
- **Audited, no defect**: `<base href>` re-rooting, hidden/
  aria-hidden handling, srcset data-URI candidates, canonical
  cross-host (legitimate syndication, kept), icon SVG titles
  (chrome, still excluded), closed `<dialog>` (still hidden).

## What landed

- **Search forms**: line-break hyphenation emits the joined
  word beside its fragments (a capital continuation is a
  compound, not hyphenation) and the prefilter regex spells
  across `-\n`; regular inflection emits the base form beside
  the inflected one (plural/-ing/-ed/-ly rules with
  glass/news/bus/analysis guards and a small exception set,
  plus irregular children/feet/people), and the prefilter
  spells inflected document forms from a base query
  (city→cities, child→children, make→making); ordinals meet
  both ways (1st/first/1); unit/currency symbols fold to the
  spelled word in `_prepare` and spell back in the prefilter.
  Coverage counts a variant group as one piece of evidence —
  including fixing the fraction so a variant cannot inflate a
  half-covered query ("purple widgets" stays 0.5) past the
  strong-grade floor. One tokenize pin updated (foxes now also
  emits fox, mirroring the P30 Søren pin).
- **Metadata honesty**: `rel` parsed as a token list;
  canonical/license/alternate/feed/og/twitter/pdf addresses
  must resolve to http(s); first canonical wins and a
  conflict is a stated warning; meta-refresh surfaces as
  `metadata.redirect_url` plus a plain-language warning, and
  a refresh-only shell's refusal names the target; repeated
  authors and `article:tag` are kept, Dublin Core
  (`DC.creator`, `DC.date.issued`, `DC.subject`), PRISM and
  eprints fields read; `og:image` repeats keep each alt with
  its own image.
- **Structured data**: `@id` references resolve against the
  graph's identified entities (bounded, cycle-safe); metadata
  prefers the content entity over Person/WebPage neighbours
  and joins author lists; RDFa items parse like microdata
  (nested types, repeated properties, content/datetime
  values, href only for URL-shaped properties; an element
  carrying both microdata and RDFa is counted once).
- **Accessible text**: block MathML alttext, SVG desc (or a
  ≥3-word title; one-word icon titles stay out), canvas
  fallback text, open dialog content, ruby as `漢 (kan)`,
  caption/subtitle tracks as stated links (never fetched),
  and `<picture>` fallbacks no longer double-listed.
- **Chunk context**: a heading accrues with the paragraph it
  heads; oversized markdown tables split by rows repeating
  the header (heading kept on the first piece); oversized
  fenced code splits by lines repeating the opening fence
  with its language and closing each piece. Repeated-context
  chunks are not verbatim slices, so char offsets stay honest
  (-1) for them, as before.
- **Citation validation**: verbatim stays `exact`; presentation
  -only differences (smart quotes, whitespace, dashes, case,
  hyphenation) and ellipsis quotes whose sides appear in
  order validate as `match: "normalized"`, never claimed
  exact; `chunk_index_end` names a range the quote may span
  (reversed/non-integer ranges prove nothing); adjacent
  same-file chunks join in index order, different files never
  join. One-word quotes still prove nothing.
- **Charset**: `x-user-defined` decodes with the WHATWG PUA
  mapping.

## Evidence

- Failing-first: `tests/test_p31_extract_rag.py` (16 tests) —
  16 failed on base `eff22c31`; after the batch **16 passed**.
- Neighbours (isolated, `--cached-embeddings`): P17–P31
  extract-RAG + phase2 hybrid **260 passed**; rag + OPT-4 +
  legacy RAG + document + review-tools + deep-extraction +
  structured-extract + stab12 fusion **271 passed**. The OPT-4
  run first exposed the coverage-fraction inflation above
  (2 failures), fixed in the batch, then green.
- Real-Chroma probe (ephemeral collection): example/city/
  john/50-percent/1st queries fetched and scored exactly the
  hyphenated/cities/John's/50%/first chunks; an unrelated
  chunk was never fetched.
- Ruff: new test file clean; changed backend files carry 26
  findings, the same count as the base (pre-existing
  PLW0603/PLC0415/TRY300/B905/PLW0602/PLR0913/PLR0912/PLR0917).

## Leftovers (honest)

- Simplified/Traditional Chinese and variant kanji still do
  not fold (no conversion table bundled, none faked); Arabic
  definite-article stemming and space-spelled compounds
  (`well known` for `wellknown`) stay unfolded, as recorded
  in P29/P30. Irregular verbs (went/go, made/make) and
  comparative -er/-est do not stem — the regular rules only.
- A meta-refresh target is stated, not followed: following it
  belongs to the fetch layer's redirect handling if the
  coordinator wants it, through the same SSRF/robots checks.
- Extraction still has no JS rendering; live leg unexercised
  (no live fetch in this batch).
