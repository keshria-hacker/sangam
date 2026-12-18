# FIX18-SPEED — speed / performance / memory (worker C)

Base `8ba9f8bb` (fix17 seam), branch `fix18-speed`, worktree
`sangam-fix18-speed`. Phases stopped, no new features, no push/ZIP.
Owner-confirmed speed + mobile protected: no composer/chat-path
change, no CSS change.

## Priority: first-load headroom

First load (source gz, the `test_p12_perf.py` walk) was
**454,676 / 455,000 B — 324 B headroom**. Any parallel UI/content
addition would break the budget. Measured after this batch:
**446,409 B gz (−8,267), 8,591 B headroom**, under the 450k target.
Behaviour-identical trims only:

1. **Welcome panel lazy-load (−6,594 gz).** `welcome.js` (7,646 gz:
   artwork wiring, shlokas, 23-language table) was eager via
   `auth.js`. Now only the tiny `welcome_store.js` storage helpers
   (known-user mark, stored language + codes) are eager.
   First-run/signed-out visitors preload the panel in parallel with
   the `/auth/status` probe (first paint unchanged); a returning
   signed-in user never downloads/parses it; an expired-session
   returning user loads it on demand behind the existing loading
   state. If the panel files are unreachable, plain sign-in shows
   (previously a static-import failure broke the whole app load).
   Storage keys unchanged; store codes pinned equal to the panel
   language table by test.
2. **Theme-token catalogue split (−1,118 gz).** Labels/groups/
   descriptions are Settings-only presentation data →
   `theme_tokens_catalogue.js` (Settings-lazy). Eager
   `theme_tokens.js` keeps name+kind pairs (all boot validation/
   apply needs); pairs pinned equal by test; backend drift pin
   (`test_extensibility_settings.py`) unchanged and green.
3. **Shortcut text catalogue split (−555 gz).** Labels/descriptions
   → `shortcuts_catalogue.js`; eager `shortcuts.js` keeps
   id+defaultBinding for boot key matching; ids pinned equal.

Stale exact first-load pins in `test_fix15/16/17_speed.py`
(fix15/16 already failing on base) re-based to 446,409;
`frontend_js_files` pin 186 → 189 (+3 split modules; ARCHITECTURE
§4.2 consolidation is the seam's). Frontend modules 189 parse+link
(`check_frontend_modules.mjs`).

Deliberately not done: popovers UI split (initPopovers renders the
composer pills at boot — deferring risks pill flash/dead click on
the owner's hot spot for ~5k gz we no longer need); CSS moves to
surfaces.css (cascade risk, other workers in style.css); brotli
wire compression (no brotli dependency — would need an owner-side
install; gzip+comment-strip already served).

## Backend: light columns where Text was loaded for titles

The approvals strip poll, pending-approvals inbox, runs list and
weekly recap loaded full `AgentRun` entities — `steps_json` and
`error` Text included — to read titles / count steps.

- `GET /approvals/strip` + `GET /approvals/pending`: one
  light-column JOIN replaces entity load + second title query.
  Seeded probe (200 pending approvals, runs with 50 KB steps +
  50 KB error, throttled VM, median of 15): **~193 ms → ~2.2 ms**
  per poll. Payload byte-identical (owner/status/run-link
  filtering and ordering pinned by test).
- `GET /runs`: light columns; `steps_json` never returned by the
  list, no longer loaded. `error` still returned as before.
- `GET /insights/weekly-recap`: light columns; steps count in SQL
  (`json_valid`/`json_type` guard → corrupt/non-list counts 0,
  exactly the old `json.loads` isinstance semantics); approvals
  light (status + created_at).

## Hunted, already sound (no change)

Polls (telling/settings/plan/background-turns/approvals) all
ETag/304 + hidden-tab skip; chat list light+conditional+FTS search;
registries/caches bounded in fix14–17 (spot-checked quota,
affinity, combo state, panes, gzip cache 16 MB, pool cache);
startup heavy libs deferred (only cryptography+pygments eager,
~50 ms); streaming rAF-capped; history paged at 200.

## Tests

- `tests/test_fix18_speed.py` 5 passed (first-load pin/headroom/
  lazy-graph, welcome wiring + code mirror, catalogue mirrors,
  strip/inbox equivalence, runs/recap light columns + steps
  semantics) — isolated `--cached-embeddings /dev/shm/s18sp`.
- Neighbours: 213 passed + 1 pre-existing failure
  (`test_design_tokens.py` font-size literals in style.css —
  untouched by this batch, present on base; UI/seam territory);
  auth/runs/approval/fix14-e2e 114 passed. Ruff: no new errors.

## Honest remaining

- Owner laptop/phone retest pending after a push he instructs;
  welcome first paint for expired-session returning users waits one
  local module fetch behind the loading state (first-run preloads
  in parallel; signed-in never fetches).
- Cold local-model first reply still seconds-scale; composer
  two-row breadth unchanged (UI workers).
- Brotli would cut wire ~15% but needs a new dependency decision.
- 4 Partials stay Partial; wake word not shipped. No zero-defect
  claim.
