# P14-PERF — Font Awesome font subsets + project-search FTS reuse

Branch `p14-perf`, base `0f97c889`. Counts unchanged: 729 / 4 / 0.
Language held, flagged decisions untouched, no push, no schema or
route change (no Alembic revision). Machine shared with parallel
Phase 14 batches (load average 2.3–7.4 during the batch), so CPU
medians and byte counts are quoted, not wall times.

## Re-measurement on base HEAD (before)

| Surface | Measured | Prior claim |
|---|---|---|
| `import backend.main` CPU (3 runs) | 6.42 / 4.78 / 4.56 s (loaded machine) | ~4.3 s breadth-bound |
| Idle RSS after import | 145 MB, 1,260 modules | 145 MB |
| First-load text wire (gzip-9) | 447,656 B, budget <455,000 B | 447,656 B at Phase 13 close |
| BM25, 500 docs realistic vocab | 21.8 ms CPU median | 20.9 ms in P12 |
| fa-solid-900.woff2 (first paint) | 156,496 B, ~1,400 glyphs | largest first-paint asset |
| fa-brands-400.woff2 / fa-regular-400.woff2 | 117,372 B / 25,452 B | downloaded when a tab first uses them |

First-load top weights unchanged in shape: style.css 71,182 B gz,
chat.js 60,185 B, i18n_catalogue.js 33,970 B, markdown.js 31,510 B.
Import profile still breadth-bound: route-module self-times are
FastAPI/pydantic registration, `backend.models` the largest single
self-time; no pandas/numpy/chromadb/torch at import; no safe lazy
win measured. i18n catalogue split re-measured and still not
genuinely free: 33,970 B gz eager, `setLang()` remains a synchronous
contract (welcome render and picker read `t()` immediately), and
language work is held — the P12 per-language design stands.
Gateway latency not re-measured (no provider leg; path untouched).

The gap P12-PERF left: it subset the Font Awesome CSS sheet
(21,896 → 4,245 B gz) but the font files the sheet points at stayed
full. The UI names 182 icons / 180 codepoints; the solid font alone
carried ~1,400 glyphs and was the single largest asset a weak
laptop or phone downloads on first paint — larger than Inter
(48,256 B) and Sora (25,284 B) combined.

## Decisions (delegated, recorded before landing)

1. **Subset the three primary font files to the used icons**
   (fontTools, `scripts/subset_fontawesome.py` extended). Each
   family keeps every used codepoint present in its cmap (solid
   176, regular 47, brands 5), so any solid/regular/brands pairing
   the UI writes is covered. The generated subset faces point at
   `webfonts/fa-*-subset.woff2` and carry a `unicode-range` of
   exactly the kept codepoints. That range is the semantics pin: a
   codepoint outside the subset never matches a subset face, so
   when the full sheet lazy-loads (message HTML naming fa-*
   classes, as since P12; now also custom CSS naming Font Awesome,
   `appearance.js`) its full faces cover every other icon exactly
   as before. The Font Awesome 5 / FontAwesome alias faces keep
   pointing at the full fonts — they only download if those legacy
   families are actually used. Full fonts stay on disk as the
   regeneration source and for the lazy sheet. The dead `.ttf`
   fallback (files Sangam does not ship) is dropped from subset
   faces only. Name records are kept whole (`name_IDs=["*"]`,
   licence included; +72 B measured on solid).
2. **Manifest-pinned regeneration.** `subset-manifest.json` records
   used codepoints, per-family kept codepoints, and each subset
   font's bytes + sha256. The generator rebuilds fonts + manifest
   + sheet when fontTools is available; without it, it rebuilds the
   sheet from the committed manifest and fails loudly if the
   used-icon scan has drifted. Tests pin manifest, font files and
   sheet to the scan, so adding a UI icon without regenerating
   fails instead of rendering invisible. (woff2 bytes vary by a few
   dozen bytes between generator runs; the manifest sha256 pins
   the committed pair.)
3. **Project search reuses `chat_text_matches`, and the shared FTS
   clause changes shape.** Project search was the one chat-text
   search still scanning message bodies with a plain LIKE predicate.
   Profiling it at seeded scale (5,000 chats in one project, 60,000
   messages) exposed a bigger problem: the P13 clause as shipped —
   a correlated `EXISTS (... messages_fts MATCH ...)` — makes
   SQLite re-evaluate the FTS MATCH once per chat row. No-match
   search measured 204 ms CPU, *worse* than the LIKE EXISTS scan
   (189–208 ms) and 9x the plain messages LIKE scan (22 ms); the
   P13 2.2 ms figure was evidently not the shipped query shape.
   The clause now materialises candidates once as an IN subquery
   (`chats.id IN (SELECT msg.chat_id FROM messages_fts JOIN ...)`,
   same candidate filter + exact LIKE verification, identical
   semantics): no-match 2.3 ms, rare match 2.5 ms, project-scoped
   the same. Honest trade: a term matching nearly every chat pays
   candidate materialisation instead of LIMIT early-exit (~100 ms
   vs ~11 ms at that extreme scale; a hybrid EXISTS+rowid-IN shape
   measured 19 ms rare / 47 ms common and was rejected — specific
   terms are the common search case, and IN has the better rare
   case and a bounded worst case). The LIKE fallback (short terms,
   kill switch) keeps EXISTS: short terms match early and exit
   fast (0.24 ms common-term). All three callers (chat list,
   knowledge, project search) share the fixed clause.
4. **Files/email text-search FTS measured, NOT landed.** Seeded:
   3,000 files × ~15 KB extracted text and 20,000 emails × ~2 KB
   body (133 MB DB). LIKE no-match/rare: files 42.1 / 41.1 ms CPU,
   email 63.4 / 71.2 ms; trigram FTS + LIKE verification: ≤0.25 ms.
   But the two derived indexes cost +172 MB disk (DB 133 → 305 MB)
   and a 9.2 s CPU one-time build, plus trigger write amplification
   on every upload/mail sync. For weak-laptop users that always-on
   disk cost outweighs an occasional 40–70 ms search saving; the
   chat FTS already pays this trade where search is hottest. Next
   lever if the owner wants it: files-only FTS behind the same
   kill-switch pattern (`SANGAM_CHAT_FTS=0` precedent), accepting
   ~1.3× extracted-text disk.

## After

| Surface | Before | After |
|---|---|---|
| fa-solid-900 font (first paint) | 156,496 B | **16,456 B (−140,040 B, −89%)** |
| fa-brands-400 font | 117,372 B | **1,552 B (−99%)** |
| fa-regular-400 font | 25,452 B | **5,812 B (−77%)** |
| All three primary fonts | 299,320 B | **23,820 B (−92%)** |
| Subset sheet | 23,310 B raw / 4,245 B gz | 24,646 B raw / 4,760 B gz (unicode-range faces) |
| First-load text wire (gzip-9) | 447,656 B | 448,553 B (+897 B; budget <455,000 B holds) |
| Chat/project search no-match, 5,000 chats / 60k msgs | 204 ms CPU (correlated EXISTS FTS) / 208 ms (project LIKE) | **2.3 ms (IN-subquery FTS)** |
| Chat/project search rare match, same fixture | ~206–213 ms | **2.5 ms** |
| Chat search common term (matches ~every chat), same fixture | ~11 ms (LIMIT early-exit) | ~100 ms (candidate materialisation; accepted trade) |
| Import CPU / idle RSS / BM25 | as above | unchanged (no import-path change) |

Glyph equivalence verified at generation and re-checked after:
subset cmaps equal the manifest kept sets, and every kept glyph's
outline bounds and advance width are identical to the full font
(0 diffs across 228 glyphs). First paint now downloads ~140 KB
less; a tab that first uses brand/regular icons downloads ~136 KB
less. That is the weak-laptop/phone-on-LAN win; the +897 B gz text
wire is the honest cost of the range-scoped faces and fallback
wiring.

## Implementation

- `scripts/subset_fontawesome.py`: icon→codepoint map, used
  codepoints, manifest load/stale check, primary-face rewrite
  (subset src + unicode-range), font regeneration with cmap
  verification.
- `assets/fontawesome/webfonts/fa-{solid-900,regular-400,brands-400}-subset.woff2`
  + `subset-manifest.json`; `css-subset.min.css` regenerated.
- `shared/markdown.js`: `ensureFullFontAwesomeSheet()` split out of
  `ensureFullFontAwesome(html)` (same once-only lazy load).
- `features/settings/appearance.js`: custom CSS naming Font
  Awesome lazy-loads the full sheet (dynamic import; markdown is
  already in the eager graph).
- `api_routes/projects_routes.py`: project search chat leg uses
  `chat_text_matches(term)`; `api_routes/common.py`: FTS leg is an
  IN subquery instead of correlated EXISTS (measured above).
- `index.html`: subset comment updated. No shape change:
  routes/tables/Alembic unchanged, so ARCHITECTURE.md snapshot
  numbers stay for the coordinator's Phase 14 consolidation
  (first-load text wire is now 448,553 B gz).

## Tests

- New `tests/test_p14_perf.py` (6): manifest == used-icon scan,
  per-family kept ⊆ used, subset font bytes/sha256 == manifest,
  size thresholds, primary faces subset+range-exact with alias
  faces full, sheet == generator output, full-sheet fallback wiring
  (message HTML + custom CSS), first-load budget <455,000 B gz,
  project-search predicate identical to the old LIKE predicate over
  probe terms (title/body/other-project/project-less).
- Runs (isolated, `--cached-embeddings --scratch-dir
  /dev/shm/sangam-p14-perf`): p14+p12+p13 **17 passed**;
  p11+p9_ui_round2+performance_cluster **38 passed, 1 failed** —
  the failure is `test_ttft_and_stage_timings_on_real_stream_route`
  timing agreement (143 ms vs 100 ms tolerance) under parallel-batch
  load, unrelated to this change; re-run result below.
  `node --check` clean on both edited JS modules.
- Re-run after the clause-shape fix: p14+p13+p12 + TTFT +
  project-search endpoint tests **20 passed** (TTFT green on
  re-run, confirming load flake). Frontend modules 155/155 parse +
  link; ruff clean on the new test file, generator back to its
  base 2 pre-existing findings.

## Honest leftovers

- Cold start ~4.3–4.8 s CPU breadth-bound; next lever is lazy
  router registration (architecture change, not proven safe here).
- Files/email search stays a 40–70 ms LIKE scan at the seeded
  scale; FTS design + disk cost measured above, owner decision.
- i18n split design recorded, held with language work.
- A message/custom-CSS icon outside the subset now also downloads
  the full font for that family (previously only the full sheet):
  rare path, correctness identical, cost noted.
- Gateway/recall not re-measured (no provider leg; BM25 leg
  re-measured unchanged, recall pool bounded as before).
