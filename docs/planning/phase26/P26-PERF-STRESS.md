# P26-PERF-STRESS — first-load headroom, image bombs, corrupt store (Phase 26)

Branch `phase26/perf`, base `7a962790` (Phase 25 complete).
Counts unchanged: 729 / 4 / 0. Language held, flagged decisions
untouched, no push/packaging/merge. No route/tool/table/Alembic
change; OpenAPI 2,330 paths (sha256 prefix `33980a8f467c` after
this batch; no route surface touched). Shared machine with other
Phase 26 batches running, so CPU figures are contended and quoted
as such; byte counts are exact.

## 1. First-load headroom: 49 B → 10,410 B

Repo's own method (static import graph from `js/app.js` + the
eight listed assets, gzip-9 each, as in `test_p14_perf.py`):

- Before: **454,951 B gz** of the 455,000 B budget (56 files).
- After: **444,590 B gz** (54 files) — **−10,361 B**, headroom
  **10,410 B**.

The reclaim is lazy-loading, not trimming: two interaction-only
modules were statically imported although nothing at first paint
needs them.

- **Inspector panel** (`inspector.js`, 7,340 B gz): the only static
  importer was `app.js` calling `initInspector()`; chat, message
  view and the palette already dynamic-imported it. `app.js` now
  calls `showGlobalHttpBanner()` itself (the banner stays eager and
  global, exactly as before — the module comment already said the
  move was safe) and owns a tiny Ctrl+Shift+I handler that
  lazy-loads and toggles. Panel DOM/listeners moved to an
  idempotent `ensurePanel()` called by `toggleInspector`,
  `inspectMessage`, `inspectFailedTurn` and the kept
  `initInspector` export, so a first inspect/toggle builds the
  panel instead of silently no-oping on a missing element (the old
  guards required the panel to pre-exist). The shortcut handler
  lives only in `app.js`, so it can never double-toggle once the
  module has loaded.
- **Share dialog** (`chat_sharing.js`, 3,359 B gz): statically
  imported by sidebar and message view for a click-only dialog;
  both call sites now dynamic-import on first Share click, with
  the established "Some parts of Sangam could not load" toast on
  failure in the sidebar path.

Behaviour preserved: same panel, same shortcut, same banner,
same dialog; only the fetch timing moves to first use, following
the voice/image/palette lazy pattern already in `app.js`. No
comment/whitespace stripping was used. CSS was checked for exact
duplicate rules first: only 4 extra copies (~110 B raw) — not
worth touching.

## 2. Cold start: profiled, no safe lever found

`import backend.main` on this contended VM: ~5.5–5.7 s CPU per run
(wall 14–18 s under parallel Phase 26 batches; not comparable to
the ~3.9 s CPU quoted on a quieter machine in Phases 21–25, and
no improvement is claimed). cProfile + `-X importtime` agree with
prior phases: breadth, not a hotspot — 1,346 FastAPI route
registrations (dependant/param analysis, already cached by
`field_adapter_cache`: 3,016 param / 424 dependant / 1,813 adapter
entries at full import incl. OpenAPI), 582 pydantic models with no
shared base class (so `defer_build` would mean mass edits and
first-request error timing — rejected), 182 SQLAlchemy tables,
442 backend modules. Heavy third-party imports (Pillow, pandas,
openpyxl…) are already lazy. The only real step remains
lazy-route architecture, not attempted (destabilising risk, per
batch rules). No cold-start code change this batch.

## 3. Stress: image pixel bombs + corrupt store

- **Grid overlay** (`image_overlays.render_grid_png`) and **pixel
  slicing** (`pixel_rag.slice_tiles`) had no declared-pixel cap,
  unlike `image_ops`/`everyday` (40 MP). Measured before: a
  258,220 B solid PNG declaring 9000×9000 (81 MP — under Pillow's
  own bomb warning, so nothing refused it) rendered the grid in
  **12.21 s at 677 MB peak RSS** and sliced in **9.49 s / 707 MB**.
  Both are reachable with stored media (grid.png route; the
  "where is…" chat grid copy; screenshot slicing). After: the
  header size is judged against the same 40 MP budget before any
  decode — refusal in **0.01 s**, plain message naming the size
  and limit; the chat path falls back to the original image as it
  already did on any grid failure, and the route returns 422.
- **Corrupt design-system store**: `_load_design_system` raised an
  unhandled `ValueError` (500) on a damaged stored contract, and
  a valid-JSON wrong-shape file crashed critique on
  `contract["name"]`, while the list endpoint already skipped
  corrupt files. Now both degrade to a plain 422 ("unreadable…
  Create it again"); healthy and missing (404) behaviour
  unchanged.

Checked and already covered (not repeated): zip expansion guards
(document extraction, docgen edit, package install), user-regex
bounds, sheet-rule/scrub quadratics, BM25 query-term counting,
spaceless token expansion (linear, ~3× n-grams), graded
conditional-formatting styles (linear per rule).

## Evidence

- New `tests/test_p26_perf_stress.py` 5 tests: first-load graph
  excludes both lazy modules, banner stays eager, total
  < 446,000 B gz; lazy entry points wired; header-only 81 MP PNG
  refused by both image paths while ordinary images still
  render/slice; corrupt/wrong-shape design-system files → 422,
  healthy loads, missing stays 404.
- Neighbours isolated (`--scratch-dir /dev/shm/p26perf`): new +
  P25/P14/P11 perf + opt8 frontend perf + P3-24 overlays +
  P3-27 pixel RAG + batch11 media/design: **113 passed**.
- Frontend modules: `node --experimental-vm-modules
  scripts/check_frontend_modules.mjs` — **all 155 parse + link**.
  Touched JS also `node --check` clean.
- Ruff: new test file and both touched backend image files clean
  (base-clean, kept clean); `media_pipeline_routes.py` at its base
  count.

## Honest leftovers

- No browser probe (subagent has no live browser): the lazy
  Inspector/share paths are pinned statically and by module
  linking, but first-click behaviour in a real browser is for the
  milestone tabs/smoke run (smoke already clicks Inspect and
  expects `#inspectorPanel` visible — `ensurePanel` preserves
  that; share dialog likewise click-driven).
- Cold start remains breadth-bound; lazy-route architecture is
  still the only real lever and still not attempted.
- First-load headroom is now ~10.4 KB gz — real, but one large
  feature module statically imported would spend it; the new
  test bound (< 446,000 B) trips before the budget does.
- Images between 40 MP and Pillow's warning threshold that a user
  legitimately stored now get a plain refusal on grid/slice
  instead of a slow success — the same trade `image_ops` already
  made; originals are untouched and still viewable.
