# P51-PERF-MOBILE — i18n lazy packs rescue first-load, last unconditional polls (Phase 51)

Branch `p51-perf`, base `9e82c9ae` (Phase 50 COMPLETE). Counts
unchanged: 729 / 4 / 0. No route, tool, table, setting or Alembic
change. Language expansion still held (no new strings — every
existing string byte-identical), flagged decisions untouched, no
push/packaging. Measured on the shared throttled VM; byte counts
exact, wall figures labelled noisy.

## Profile (before)

- **First-load 454,510 B gz / 52 files — 490 B headroom** under
  the 455,000 budget. Per-file gzip walk: style.css 82,231,
  chat.js 68,205, **i18n_catalogue.js 34,032**, message_view
  32,589, markdown 31,681. The catalogue shipped all 25 language
  packs (149,647 B raw) to every phone for the one language
  picked; English alone is ~2.1 KB gz of it. This was the
  long-recorded biggest split candidate (P12/P50 leftovers).
- Poll audit (every setInterval + recursive setTimeout): all
  always-on polls were already conditional/single-flight/
  hidden-aware (P39–P50) except three: Runs "Needs you" inbox
  (`GET /approvals/pending`, live-event refresh, args summaries
  unbounded, no ETag, overlapping fetches), Agents delegated
  runs (`GET /delegated-runs`, 5 s while running, no ETag, no
  hidden check), and the media job watcher (`GET /media-jobs/{id}`
  every 2 s — backend already conditional since P41, this client
  never sent the ETag; the studio watcher did).

## 1. First-load: language packs load on demand

English (source + universal fallback) stays eager in
`i18n_catalogue.js` with `CATALOGUE_KEYS` and `PACK_META`
(translated-key count + greeting per pack, so coverage and the
picker stay honest without fetching packs). The other 24 packs
are one lazy module each in `js/shared/i18n_packs/<code>.js`
(full pack 2.6–3.0 KB gz, core pack ~0.85 KB gz), loaded by
`ensureLang()` — single-flight per code, failure resolves false
and English fallback stays (a later `setLang` retries).
`setLang` keeps its synchronous contract (attrs, persistence,
apply, listeners, event); when the pack arrives it re-applies
only if that language is still chosen — a stale arrival fills
the cache and never repaints over a newer pick. Boot awaits the
chosen pack with a 1.5 s bound so non-English labels do not
flash English, without hanging startup on a flaky link; the
service worker runtime-caches `/js/` conditionally, so a chosen
pack revalidates 304 on later loads. `scripts/
generate_i18n_meta.mjs` regenerates the derived catalogue parts
from EN + packs; `--check` is pinned in tests (settings-core
precedent). All 25 packs verified deep-equal to the pre-split
catalogue (node assert, every key/value).

**First-load 454,510 → 424,878 B gz (−29,632 B, −6.5%), same 52
files/requests, headroom 490 → 30,122 B, budget 455,000 not
raised.** Catalogue file alone 34,319 → 3,570 B gz
(149,647 → 10,260 B raw). Interleaved A/B import (15 rounds,
alternating order, fresh module each): median 1.44 ms → 0.14 ms
for the catalogue module on this VM (noisy, direction only).
A Hindi phone now fetches one 2,971 B gz pack instead of
shipping all 24; an English phone fetches none.

## 2. Mobile: last unconditional polls revalidate

- `GET /approvals/pending` and `GET /delegated-runs` answer
  through `conditional_json` (strong ETag over the exact body;
  payload shape unchanged). Seeded probe (12 pending approvals,
  ~900-char args): **13,135 B → 304/0 B** unchanged; any change
  is a different ETag + full body in the same response.
- Runs inbox client: per-view ETag + single-flight with
  exactly-once replay (a decide's refresh mid-flight is never
  dropped; 304 leaves render, focus and button state untouched;
  an error render clears the ETag so retry fetches in full).
- Agents delegated-runs client: ETag + single-flight +
  hidden-aware (locked phone stops re-downloading run rows;
  timer-only while hidden, catches up when visible).
- Media watcher client sends the ETag the backend already
  offered; 304 keeps the 2 s cadence, nothing re-renders.

## 3. Stress / race / boundary

New `tests/test_p51_perf_mobile.py` (**6 passed**): first-load
tripwire ≤430,000 locks the rescue in (budget still 455,000),
no pack in the eager graph, every pack <4 KB gz; generator
`--check`; node runtime races — only English eager, coverage
honest pre-load, single-flight promise identity, Hindi→Tamil
stale-arrival never repaints (event sequence pinned), unknown
language fails soft, 30-flip switching stress settles on the
last choice; approvals/delegated conditional 304/0 B + change
answers full with new ETag; **20 concurrent conditional inbox
polls all 304/0 B** with one unconditional still full; frontend
poll pins. Existing catalogue tests re-pointed at the split
layout with the same assertions (p9-i18n parser reads EN + pack
files, runtime awaits packs; p8-pref1, p9-flow, p9-welcome).

Neighbours: p51 + p9-i18n/flow/welcome + p8-pref1 + p50-perf +
p43-perf **50 passed**; guardrails + delegate + media-jobs +
p12/p14/p26/p40 perf **145 passed, 1 failed** —
`test_delegate_returns_result_and_tells` (notification timing
under load; passes standalone, 1 passed; unrelated to this
batch's delegated-runs GET). All via `run_isolated_tests.py`.
Ruff: touched backend + new test 121 findings = 121 at base
(none new, new test clean). `node --check` clean on all touched
JS + 24 packs + generator. No browser probe (subagent has no
live browser): pack loading is pinned at node + HTTP level;
real phone retest is the milestone's and Abhishek's. Mobile
latency is not claimed perfect from these numbers.

## 4. For the coordinator (not edited here, per batch rule)

- Shape: **+24 JS files** (162 → 186, the lazy packs) and
  **+1 test file** (686 → 687). `test_docs_routes_drift.py::
  test_ia_counts_match_architecture` fails on exactly this
  (186 vs 162) until the seam re-bases ARCHITECTURE §4.2 + pin;
  the other 6 drift/closeout tests pass.
- First-load re-measured **424,878 B gz** wherever RESUME/
  CODEX/CHANGELOG/ARCHITECTURE/README cite 454,510; budget
  455,000 unchanged, headroom 30,122 B. Tripwires in
  p26/p40/p43 perf tests (≤454,800) still pass untouched.

## 5. Honest leftovers

- Cold backend import remains diffuse (~6 s class here, P49/P50
  leftover, unchanged; this batch's backend diff is two
  conditional wrappers).
- Background-command status poll (1.5 s, ≤40 polls, small
  payload, self-scheduling) stays unconditional by size;
  `/ops/resources` stays unconditional by design (P50 record).
- A non-English first visit fetches its pack after boot starts
  (bounded 1.5 s wait, then English labels until arrival on a
  very slow link); welcome-screen language picks flip labels
  when the pack lands (~one small LAN fetch).
- Chat-detail/chat-list ETags still serialise server-side to
  hash (P49/P50 honest limit, unchanged).
