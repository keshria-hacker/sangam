# P24-EXTRACT-RAG — inline runs, cp1252 everywhere, structured-first, CJK search (2026-12-15)

Branch `phase24/extract`, base `362c93cc` (Phase 23 complete).
Counts 729/4/0 unchanged; language held (search/extraction
correctness for text already in the knowledge base, not UI i18n);
flagged untouched; local only, no push/packaging/white-box,
coordinator merges. SSRF/robots/entity refusal untouched; no
route/tool/step/table/Alembic shape change. No external code
adapted (mechanisms are standard: WHATWG charset labels,
dictionary-free CJK bigrams).

## Audit (probed in code before claiming a gap)

- **Bare inline runs dropped**: the block walk recursed into
  `<span>`/`<strong>`/`<a>` as containers, then dropped their text
  because the parent tag was not on a bare-text allowlist. A
  span-only article extracted as "empty"; "lead **bold** trailing"
  lost the bold words and fragmented. `<address>`, custom
  elements, and figures wrapping a table/code block lost their
  content the same way. `class="hidden"` / `opacity:0` text was
  extracted as if visible.
- **Deeply nested pages refused whole**: 3,000 nested divs (Word /
  email HTML shape) hit RecursionError and the page was refused,
  text and all.
- **cp1252 soup on most ingest paths**: only web extraction used
  the declared charset. Knowledge URL ingest, `fetch_page_text`,
  the crawler, workflow `http_fetch`, kb_sync file contents and
  uploaded plain-text files forced UTF-8 (uploads with
  `errors="ignore"` — "café" indexed as "caf", UTF-16 files as NUL
  soup). Even web extraction decoded an `iso-8859-1` label
  strictly, turning smart quotes into control characters, missed
  a `<meta charset>` past 4 KB, and missed a quoted
  `charset="windows-1252"`.
- **Structured-data-only pages refused**: a FAQ/Recipe page whose
  visible body is a JS shell was refused (`js_only`/`empty`)
  despite publishing its full content as JSON-LD; only
  `articleBody` (≥150 words) was used. A genuine `<noscript>`
  fallback was ignored the same way. Shell detection missed
  `app-root`/`___gatsby`/`q-app` mounts and loading-only mounts.
- **CJK keyword search did not exist**: spaceless scripts
  tokenised as one giant token, so BM25 scored every CJK document
  0 for any phrase query. Latin letters NFKD does not decompose
  (ø/æ/œ/ł/đ/ð/þ/ħ/ŋ/ı/ŧ) never folded: "soren" ≠ "Søren".
- **Two hang classes**: `split_sentences` was quadratic on
  abbreviation-dense text ("Dr. " ×20,000 ≈ 16 s — chunking and
  citation quotes both call it), and a user separator regex with
  nested quantifiers (`(a+)+$`) hung chunking effectively
  forever. CR-only files chunked as one blob with `\r` glued in;
  NBSP-joined text hard-cut mid-word.

## What landed

- **Inline-run block walk** (`web_extract._blocks`): consecutive
  text/inline children of a container render as one Markdown
  paragraph (links/emphasis kept, `<br>` lines kept); figures
  without an image keep their table/code/quote content plus
  caption; giant card-link labels (>200 chars) render as text,
  not a page-sized link. Hidden detection adds
  `class="hidden"/"invisible"` and `opacity:0`.
- **Depth-flattening parser**: past 200 open elements the tree
  flattens (children attach to the current open element, end
  tags consumed by count) with a stated warning, instead of
  refusing the page. RecursionError refusal remains as backstop.
  The P18 pin asserting refusal is updated to the new contract.
- **One shared decoder** (`ingest_url.decode_body` +
  `charset_from_content_type`): BOM (UTF-8/16/32), declared
  charset, meta/XML sniff over 64 KB, WHATWG label rules
  (iso-8859-1/latin1/us-ascii/x-user-defined → windows-1252),
  declared-UTF-8-but-cp1252 recovery; other charsets keep their
  own replacement behaviour. Wired into web extraction, knowledge
  URL ingest, `fetch_page_text`, crawler, workflow `http_fetch`,
  kb_sync contents, and uploaded plain-text files (bounded read
  at 2× the char cap so UTF-16 still yields a full cap).
- **Structured-data-first**: FAQ/QAPage Q&A, Recipe/HowTo
  ingredients + instructions render to Markdown when the visible
  page is thin (<50 words) and the structured text is longer —
  stated in warnings, only fields actually present.
  `articleBody` floor lowered 150 → 30 words. `<noscript>`
  fallback text (JS notices stripped) is used when the shell is
  otherwise empty, with the incompleteness stated. Shell mounts
  add `app-root`/`___gatsby`/`__gatsby`/`q-app`/`svelte`, and a
  loading-only mount counts as empty. Still no JS rendering
  claimed or faked.
- **Search**: CJK runs emit character bigrams + unigrams
  (bigrams first for the `$contains` clause budget); fold map for
  the non-decomposing Latin letters, with matching prefilter
  variants ("soren" prefetches "Søren") — fragment windows still
  count only classic accentable letters so the P23 camelCase
  cover ("github" → "tHub") is not lost.
- **Chunking**: `split_sentences` consults a bounded 64-char
  window for the last word (linear); separator patterns with
  quantified risky groups or backreferences fall back to
  paragraph chunking (same honest fallback as an invalid
  pattern); CR / U+2028 / U+2029 are line breaks; word-boundary
  cuts accept any whitespace (NBSP included) and never separate
  a base letter from its combining marks.

## Evidence

- Failing-first: `tests/test_p24_extract_rag.py` (27 tests) —
  collection error on base (`decode_body` missing) with every
  behaviour first demonstrated by direct probes (span-only
  article "empty", latin1 control chars, FAQ shell `js_only`,
  CJK BM25 0.0, abbreviation split 16.2 s, separator hang
  >40 s); after the batch 27 passed.
- Neighbours (isolated, `--cached-embeddings`): extract/RAG set
  (P17/P18/P20/P21/P22/P23 + phase2 hybrid + rag + OPT-4 +
  P3-76 + SG-0651 + P24) 222 passed / 2 failed — both genuine
  seams, fixed: P23 camelCase fragment cover (above) and the
  P18 deep-nesting pin updated to the flattened contract.
  Document/knowledge/kb-sync/legacy-ingest/STAB-4/memory/
  workflows set: 246 passed. Final combined rerun of the
  extract/RAG + document/knowledge/kb-sync/legacy-ingest/STAB-4
  sets (17 files): **402 passed**, exit 0
  (`test-results/isolated-pytest-20261215-060219.log`).
- Ruff on the four core touched files: 24 findings, all
  pre-existing classes (B905 etc.); new test file clean.

## Leftovers (honest)

- Thai/Lao spaceless text still tokenises as long runs (no
  dictionary segmenter); CJK bigrams widen BM25 document lengths
  (~2×) — consistent within a call, but scores are not comparable
  to pre-P24 numbers.
- A quantified-group separator that is actually safe
  (`(?:\n\s*){2,}`) now falls back to paragraph chunking —
  deliberate: distinguishing safe from exponential shapes
  reliably needs a timeout-capable regex engine, which is not a
  declared dependency.
- Structured-first covers FAQ/QA/Recipe/HowTo; Product/Event/
  JobPosting JSON-LD still only surfaces via `structured_data`,
  and a shell with ≥50 words of teaser plus structured content
  keeps the visible text.
- Declared-cp1252-but-actually-UTF-8 (double-encoded mojibake)
  is not repaired — detection there is guesswork.
- Live leg unexercised (no live fetch in this batch).
