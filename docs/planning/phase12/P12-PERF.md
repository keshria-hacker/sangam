# P12-PERF — Performance margins (measured only)

Branch `p12/perf`, base `92bd8167`. Counts unchanged: 729 / 4 / 0.
Flagged decisions untouched. No push. Coordinator consolidates
RESUME/CODEX/ARCHITECTURE/CHANGELOG. Machine was loaded by parallel
batches (load average ~7.6, /dev/shm filled once mid-run), so CPU
time and medians are quoted; wall times are not claimed.

## Re-measurement on base HEAD (before)

| Surface | Measured | Prior claim |
|---|---|---|
| `import backend.main` CPU (3 runs) | 4.22 / 4.00 / 4.19 s (median 4.19) | ~4 s breadth-bound |
| Idle RSS after import | 145 MB, 1,260 modules (435 backend) | 144 MB |
| First-load text wire (index+CSS+48-module JS graph+vendor, gzip-9) | 462,610 B gz / 1.78 MB raw | 462,045 B, budget <480,000 |
| BM25 scoring, realistic vocab (8k words, 120-token docs) | 500 docs 38.2 ms, 2,000 docs 162.7 ms CPU | pool bounded ≤500 in practice |
| Chat list SQL, seeded 5,000 chats | 1.98 ms (SCAN + sort, LIMIT 101) | paged at 100 |
| Chat search SQL, 60k messages, no match | 44.6 ms (content LIKE scan) | — |
| Long-history detail page, 10,000-message chat | 0.61–0.70 ms (history index) | paged at 200 |
| History summary (count+group_concat revision), 10k msgs | 11.8–12.3 ms | one aggregate query |

First-load top weights (gzip-9): style.css 70,265 B, chat.js 60,185 B,
i18n_catalogue.js 33,970 B, markdown.js 31,188 B, message_view.js
27,041 B, Font Awesome css-all 21,896 B. No pandas/numpy/chromadb/
torch/PIL/openpyxl at import; pygments arrives transitively (~80 ms
inflated importtime, not imported by backend code directly). Idle
polling is already visibility-guarded (approvals strip 5 s poll
returns early when `document.hidden`; settings sync 30 s likewise;
runs board likewise) — no idle win available there. Static serving
already gzips at level 9 with a 16 MB bounded cache, ETag/304, and
immutable versioned URLs.

## Wins landed

1. **Font Awesome subset on first load** (`scripts/subset_fontawesome.py`
   → `assets/fontawesome/css-subset.min.css`, index.html switched).
   css-all defined 2,465 icons; Sangam's UI names 183 fa-* tokens.
   Audit for dynamic construction: the only one is
   `fa-align-${align}` (poster canvas, left/center/right); all other
   dynamic icons come from `icon: 'fa-…'` literals in frontend JS,
   and the backend names no fa-* class at all. The generator keeps
   every non-icon rule verbatim (10 @font-face blocks, base classes,
   animation utilities, reduced-motion block) and only used
   `.fa-<icon>:before` rules, pruning unused alias selectors.
   Model/user raw HTML in a message may still use any fa-* class, so
   `ensureFullFontAwesome()` in `shared/markdown.js` lazy-loads the
   full sheet once when rendered message HTML names an fa-* class
   (both final and streaming render paths) — that surface renders
   exactly as before. The full sheet stays on disk as the
   regeneration source. A drift pin recomputes the subset from
   css-all + the used-icon scan and compares bytes, so adding a UI
   icon without regenerating fails tests instead of going invisible.
2. **BM25 query-term restriction** (`backend/hybrid_retrieval.py`):
   df/tf previously counted the full vocabulary of every document
   although only query terms are scored. Both now count query terms
   only (idf also hoisted out of the per-document loop). Scores are
   identical — pinned against a reference implementation of the old
   algorithm across seven corpora including empty/stopword/duplicate
   queries and the pre-tokenized path.

## After

| Surface | Before | After |
|---|---|---|
| FA sheet on first load | 102,559 B raw / 21,896 B gz | **23,276 B raw / 4,237 B gz (181 icons)** |
| First-load text wire (gzip-9) | 462,610 B | **445,358 B (−17,252 B, −3.7%)**; new budget pin <455,000 B |
| BM25, 500 / 2,000 docs | 38.2 / 162.7 ms CPU | **20.9 / 83.7 ms CPU (~1.9x), identical scores** |
| Import CPU / idle RSS | 4.19 s median / 145 MB | unchanged (no import-path change) |

The raw CSS reduction (79 KB less to parse on every first paint) is
the weak-laptop win; the gzip saving is the LAN/phone wire win.

## Measured, not done (honest leftovers)

- **i18n catalogue split** remains the biggest first-load candidate:
  149,538 B raw / 33,970 B gz eager; English pack alone is ~2.1 KB gz
  and each full pack ~2.8 KB gz, so per-language packs would save
  ~29 KB gz. Not landed: `setLang()` is a synchronous contract
  (welcome render, language-section toast/re-render, and the node
  runtime test all read `t()` immediately after `setLang()`), so a
  split changes API timing and risks an English flash on the welcome
  screen — not behaviour-identical, and language work is held. The
  safe design when unheld: per-language modules generated from the
  catalogue (source of truth kept), stored/browser-language
  `modulepreload` injected from index.html, precomputed coverage
  counts + greetings for the picker, async apply on picker change.
- **History index extension** `(chat_id, created_at)` →
  `(chat_id, created_at, id)`: seeded 10k-message chat, detail page
  0.70→0.41 ms, history summary 12.3→4.8 ms (covering index). Not
  landed: it needs an init_db upgrade path for existing indexes plus
  a new Alembic revision (61→62, many count pins) for single-digit
  ms on an extreme history. Revisit if a migration batch is open.
- **Chat list index** `(updated_at DESC, id)`: 2.06→0.25 ms at 5,000
  chats. Same migration cost; 2 ms is not a user-visible margin.
- **Chat search** is a 44.6 ms content scan at 60k messages with no
  match. FTS5 would fix it but changes search semantics (token
  matching vs substring) — a behaviour change, not perf.
- **Cold start** stays breadth-bound (~4.2 s CPU, 435 backend
  modules, FastAPI/pydantic registration). Next lever is lazy router
  registration, an architecture change — not proven safe here.
- Gateway latency not re-measured (no provider leg; path untouched).

## Tests

- New `tests/test_p12_perf.py` (5, failing-first: 4 failed on base,
  BM25 equality pin passed as the pre-change behaviour record):
  subset loaded by index, every used icon defined, no unused icons,
  base machinery intact, subset == generator output, full-sheet lazy
  fallback wired in both markdown paths, first-load budget
  <455,000 B gz, BM25 identical to reference algorithm.
- Updated pins: `test_p11_perf.py` first-load file list (subset sheet;
  its <480,000 B budget unchanged), `test_p9_ui_round2.py` icon
  existence now checked against the subset sheet the UI loads.
- Runs (isolated, `--cached-embeddings --scratch-dir
  /dev/shm/sangam-p12-perf`; note the runner copies tracked files, so
  new files were staged before the green runs; one run was invalidated
  by /dev/shm filling under parallel batches and re-run):
  p12+p11+p9_ui_round2+stab4+phase2_hybrid+opt4 **55 passed**;
  opt8+stab8+p9_perf+p9_i18n+p4_g3 **53 passed**.
  `node --check` clean on markdown.js.
