# P20-EXTRACT — structured extraction depth beyond P17/P18 (2026-12-14)

Branch `phase20/extract`, base `2acee703`. Counts 729/4/0 verified
from FEATURE_TRACEABILITY.json, unchanged; language held; flagged
(voice cloning/FaceSwap/analytics/OS tweaking) untouched; local
only, no push/packaging/white-box, coordinator merges. Extends the
P17/P18 extractor (credit A129 extended; mechanism only, no new
reference names, no branding). SSRF pinning, robots policy, redirect
re-validation, 2 MB body cap and XML-entity refusal untouched.

## Audit (probed in code before claiming a gap)

P17/P18 already covered main-content Markdown, tables with spans,
JSON-LD/OpenGraph, feeds/PDF/CSV/JSON documents. Probing unseen
real-world shapes found, and this batch fixed:

- **Listing pages**: several comparable `<article>`s kept only the
  biggest — the rest silently dropped. Now a dominant article
  (>=60% of candidate text) still wins alone; comparable articles
  fall back to the body root so every post survives.
- **Boilerplate false positives**: substring matching dropped
  `article-header` (the story's own title/byline) and `commentary`.
  Matching is now whole class/id tokens, with article/post/entry/
  story/page/content/main + header/footer kept; `share-buttons`
  etc. still dropped. `<template>`/`<dialog>` content and
  sr-only/visually-hidden text no longer leak as ghosts.
- **srcset commas**: CDN URLs like `w_400,h_300/a.jpg` were split
  on commas and produced garbage (`h_900/a.jpg`). Tokenised as
  browsers do (URL to whitespace, descriptor after).
- **Lists**: `ol start=/value=/reversed` renumbered from 1;
  a second `<dd>` lost its term. Both honoured in Markdown and
  structured lists (ordered items carry `number`).
- **Tables**: multi-row `<thead>` group headers became a bogus
  data row and `<tfoot>` totals polluted records/CSV. Headers are
  now qualified (`Prices: Item`); footer rows ride in
  `footer_rows` and the Markdown, out of records/CSV.
- **Inline/media**: sub/sup/del/mark/q/kbd, MathML TeX annotation
  (`$E=mc^2$`), and video/audio (Markdown link, `kind` video/audio
  in links, poster in images) were flattened or dropped silently.
- **Metadata**: microdata (itemscope/itemprop) ignored; scholarly
  `citation_author` (repeated per author) / `citation_pdf_url` /
  publication date ignored; hreflang alternates and `rel=license`
  ignored; `application/ld+json; charset=utf-8` not parsed. All
  read now (`pdf_url`, `license_url`, `alternates` metadata keys).
- **Preview pages**: visible text a paywall preview but the page
  itself publishes the full JSON-LD `articleBody` — was a paywall
  refusal. The full text is used, with the source stated in
  `warnings`; a genuinely preview-only page still refuses.
- **Silent caps**: links/images/tables/code blocks/headings/
  structured items truncated with no word. Every cap now states
  the true total in `warnings`; headings capped at 200.
- **Charset**: a windows-1252 page whose charset lived only in
  `<meta charset>` (or a feed's XML declaration) decoded as UTF-8
  replacement soup / double-decoded mojibake. BOM, header, then
  meta/XML-declaration sniffing; declaration neutralised after
  decoding so the XML parser does not decode twice.
- **Feeds**: field choice was document order, so `<updated>`
  beat `<published>` and a teaser beat full `content:encoded`.
  Name priority now; entries carry `content` (full text),
  `updated`, `categories`, `attachments` (enclosures/media) for
  RSS, Atom and JSON Feed alike.
- **New document shapes**: sitemap (`urlset`/`sitemapindex`) and
  OPML feed lists return structured entries instead of
  unsupported-type; Markdown document URLs (`text/markdown`,
  `.md`) return title/headings/links/images with the body verbatim.
- **CSV**: BOM poisoned the first header; leading `#` comment
  lines became a data row. Both handled, comments stated.
- **PDF**: blank/scanned pages among text pages were silent;
  outline, `/Keywords` and `/Subject` ignored. Warning states
  "N of M pages had no readable text"; outline joins headings;
  keywords/description populated.

## Evidence

- Failing-first: `tests/test_p20_extract.py` 18 tests, 17 failed +
  1 guard passed on base; after the batch P20+P17+P18 = **48
  passed** (isolated runner, scratch `/dev/shm/s20ext`).
- Neighbours: tool result schemas + browser structured extract +
  URL-ingest ownership = **18 passed**.
- Ruff clean on `web_extract.py` + new tests (complexity noqa in
  house style). No route/tool/step shape change; agent-tool
  description updated. Counts 729/4/0; no live network used.

## Leftovers (honest)

- No JS rendering (unchanged honest error); embedded app-state
  JSON (`__NEXT_DATA__`-style) not mined — too site-specific to
  do honestly without a real fixture set.
- Iframe embeds still dropped (ads/tracking indistinguishable
  from video embeds without a vendor list; no invented names).
- Knowledge preview UI does not yet surface the new entry
  `content`/`categories`/`attachments` or metadata alternates;
  data flows through route/tool/automation unchanged.
- Live leg unexercised (no live fetch in this batch).
