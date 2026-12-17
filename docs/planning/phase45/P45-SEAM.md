# P45-SEAM — Phase 45 milestone seam fixes

Branch `p45-seam` from `ad127d8d` (all Phase 45 batches merged).
Counts unchanged **729/4/0**; no route/table/tool/setting change;
no push/packaging. Two seam jobs, both verified on a quiet
machine, sequentially.

## 1. OpenAPI pin re-base (genuine milestone seam)

Verified independently before touching any pin (probe importing
the app with test-state isolation, `ensure_all()`):

- HEAD canonical sha256
  `53b272ce412171bcfd3521236e7c503b9224bc9cec3bdca2e87957b4929807a3`,
  served length **2,339,281 B**, paths **2,334**, tables **184**.
- Phase 44-close (`3a724e71`) spec generated the same way:
  sha256 `d5c1c55f…c65e` (the old pin), served 2,333,721 B —
  so the old pin was exactly the Phase 44 spec and the whole
  delta is Phase 45.
- Structural diff Phase 44 → HEAD: path set identical; no
  schema added/removed; exactly six schemas changed
  (`NotebookIn`, `SourceIn`, `SavedTransformIn`, notebook
  `NoteIn`, `FromChatIn`, `ExtractSectionIn`), each gaining
  only an `idempotency_key` property (existing properties and
  other keys byte-same); two POSTs (`save-as-note`,
  `transform-library/seed`, plus `/api/v1` mirrors) gained an
  optional `KeyedIn` request body; endpoint descriptions
  updated. Nothing else moved — no route/table drift hides in
  the new hash. Served delta **+5,560 B**, all P45-AUTO-AGENT
  notebook idempotency schema.

Pins re-based with a Phase 45 history comment following the
P37–P42 pattern: `test_openapi_byte_identical_and_tables_unchanged`
in `tests/test_p37…p42_perf_stress.py` (6 files) and the served
length in p42 `test_openapi_served_cached_bytes_etag_gzip`
(2,333,721 → 2,339,281). Grep of the whole tree (excluding
`.venv-linux`/`.git`) finds no other file pinning the old hash
or length.

Evidence: isolated runner (`--scratch-dir /dev/shm/p45seam2`),
`-k openapi` across the six files: **8 passed**, 55 deselected.

## 2. Smoke Files-cluster failure — genuine race, fixed

Reproduced on the quiet machine before any fix (proxy vars
unset, `.venv-linux/bin/python -X utf8 -u
tests/e2e/verify_app_smoke.py`): died in the Files cluster at
`row.get_by_role('button', name='Remove from project').press`
after 30 s, 5 PASS before it, `/api/files` `ERR_ABORTED` in
the local-failures list — same signature as the contended
runs. So not a timing artifact. (The contended variant (a),
search stuck on "Loading files…", did not reproduce quiet:
the `not-present.txt` search passed in both quiet runs; the
initial-load abort is the normal superseded-load abort.)

Root cause: P45-UI38 made `browse()` keep the shown files
until the new view loads (failure keeps them labelled instead
of fake-empty), but the stale rows stayed fully interactive
and visually indistinguishable from the view just asked for.
Smoke sequence: file row expanded → scope select triggers
reload (scoped GET answered in ~11 ms) → summary press lands
on the stale expanded row and closes it → fresh collapsed row
swaps in → "Remove from project" sits inside a closed
`<details>`, never actionable. For a human the same race
discards expand/click/draft actions made on stale rows, or
acts on them under the new scope.

Fix (product, `knowledge/files.js` + `css/style.css`):

- The list is `inert` for exactly the in-flight load (set with
  `aria-busy`, released in the same `finally` that clears it,
  only for the current load), so no action lands on rows about
  to be swapped; a failed load leaves the labelled stale list
  usable again, preserving the UI38 honesty behaviour.
- Stale rows dim while loading
  (`.files-workspace ul[aria-busy="true"]{opacity:.55;}`), so
  the old view is never mistaken for the scope/search asked
  for.

Smoke expectation note (explicit, not silent): the smoke step
assumed the pre-UI38 cleared list — one summary press right
after `select_option` opening a fresh collapsed row. Under
stale-keep that press is racy by design (Playwright `press`
does not wait for `inert` removal; verified: product fix alone
still timed out identically). The step now waits for the
scoped reload it triggered (`[data-file-status]` =
`Page 1 · 1 file`, which also asserts the reload landed)
before pressing summary. No assertion was removed or weakened;
one was added.

Regression pin: `test_files_stale_rows_frozen_while_new_view_loads`
in `tests/test_p45_ui38_mobile.py` (inert set before the fetch,
released after `aria-busy` clears, dim rule present) —
**12 passed** isolated (same scratch).

Evidence: full smoke after the fix, quiet machine, exit 0,
**154 PASS** (Files project link/remove PASS included). The
brief expected 155; 154 is the executed count in the log
(170 PASS print sites, branch-dependent) — reported as-is.

## 3. Tabs perf — contention artifact, no change

`verify_workspace_tabs.py --only verify_perf_stream_render`
(pinned marked/purify fixtures copied from the main worktree's
ignored `test-results/`; first attempt without them SKIPped):
**PASS twice, per-flush render p95 10.3 ms both runs**
(16 ms budget), first paint 22.3/22.2 ms, 94,690 chars in
1,000 ms. The 32.8–55 ms contended failures do not reproduce
quiet; `markdown.js` untouched, budget and assertion unchanged.

## Honest leftovers

- Smoke count 154 vs the brief's 155 expectation is unexplained
  by this seam (no PASS line removed; the added wait adds an
  assertion, not a PASS print). Coordinator may know which
  conditional check differs.
- Variant (a) (search stuck "Loading files…" under contention)
  was not reproduced quiet and no code path was found that
  leaves status Loading after a completed current load; if it
  recurs under load it is a main-thread starvation symptom,
  not proven here either way.
- Real laptop/phone retest remains Abhishek's; mobile quality
  is not claimed perfect from these numbers.

## Addendum — P45-SEAM2: Files focus lost across the inert freeze

Branch `p45-seam2` from `d602a29f` (Phase 45 + seam merged).
Counts unchanged **729/4/0**; no push/packaging.

Full tabs on the merged HEAD died at `verify_files_recovery`
(`verify_workspace_tabs.py:2855`): after paging Next to the last
keyset page, `expect(...locator('summary')).to_be_focused()`
stayed inactive for 5 s, 85 PASS before the abort. Reproduced
standalone (`--only verify_files_recovery`, exit 1, same
signature) before any fix.

Root cause — genuine accessibility regression from §2, two
halves in `knowledge/files.js` `showFiles`:

- The pager hand-off already existed (Next disabled on the last
  page → focus first row summary), but it ran inside the `try`
  while the list was still `inert` (released only in the
  `finally`); `focus()` inside an inert subtree is a no-op, so
  focus fell to `<body>` when the browser finished disabling
  the focused Next button.
- Focus inside a row was dropped to `<body>` by `inert` itself
  (and the row replaced on success) with no restore on either
  the success or the labelled-stale failure path. The failure
  path also disabled the pager under the user's focus with no
  hand-off (pre-existing, same family).

Fix (product only; tabs assertion untouched; UI38 stale-keep
honesty and the §2 inert/dim behaviour unchanged):

- Rows carry `data-file-id` identity. Before the list goes
  inert, `showFiles` records stranded focus: the focused row's
  file id, or (in `browse()`, before disabling) that the pager
  held focus. The record survives a superseded load — focus is
  already on `<body>` then, so the newer load cannot re-capture
  it — and is cleared when focus is deliberately elsewhere.
- On settle the restore target is chosen from the settle-time
  active element (disabling a focused button does not move
  focus to `<body>` synchronously in Chromium — verified by
  probe; a `<body>`-only guard never fires): pager stranded →
  first summary/search input on success, Retry on failure; row
  stranded → the same file's summary in the fresh list (first
  summary/input if that file is gone), or the same labelled
  stale row on failure. If the user moved focus elsewhere
  during the load, nothing is stolen.
- The restore is applied in the `finally` after `list.inert =
  false`, only for the current load and only while focus sits
  on `<body>` or the just-disabled pager.

Probe-verified beyond the tabs sequence: row focus → reload
success returns to the same file's summary; row focus → 503
returns to the same stale row with the UI38 label intact; user
moves focus to the search input mid-load → focus stays there;
Next → 503 lands focus on Retry.

Regression pin: `test_files_load_restores_stranded_keyboard_focus`
in `tests/test_p45_ui38_mobile.py` (capture before inert,
restore after inert release, same-file identity, no-steal
guard) — **13 passed** isolated (`--scratch-dir
/dev/shm/p45seam3`).

Evidence (quiet machine, sequential, proxy vars unset):
`--only verify_files_recovery` PASS; full tabs **406 PASS,
0 SKIP, exit 0** (first full run 368 PASS + fixture SKIPs —
the pinned marked/purify/highlight/katex/mermaid files were
missing from this worktree's ignored `test-results/`; copied
from the main worktree as in §3, re-run 406/0); full smoke
**155 PASS, 0 SKIP, exit 0** (§2 recorded 154 on its run; the
executed count here is 155, reported as-is).
