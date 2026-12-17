# P50-PERF — conditional chat-detail reload, exactly-once siblings (Phase 50)

Branch `p50-perf`, base `5949e1fd` (Phase 49 COMPLETE). Counts
unchanged: 729 / 4 / 0. No route, tool, table, setting or Alembic
change. First-load **452,642 → 452,999 B gz / 52 files** (+357 B:
chat detail cache + branch intent key in the eager graph; budget
455,000 not raised, 2,001 B headroom; the 453,000 tripwire passes
by 1 B — the coordinator seam should expect to re-base it).
Language held, flagged decisions untouched, no push/packaging.
Measured first on the shared throttled VM; byte counts exact,
wall figures labelled as noisy. Prior work audited, not repeated:
every always-on poll is already conditional/single-flight/
hidden-aware (P39–P49), the sidebar chat list revalidates (P49),
artwork is responsive + conditional (phone background variant
89,712 B at 768w vs 185,244 B at 1280w; picker thumbs 320w lazy;
welcome heart 480/768 srcset on phones), startup `init_db` is
11 statements (P49). Cold import `import backend.main` measured
6.05 / 6.27 / 6.94 s here — still diffuse, no single deferral
measured worthwhile (P49 leftover, unchanged).

## Profile (before)

Seeded probe (250 messages, ~2.3 KB each, 200-message page),
same fixture before and after:

- `GET /chats/{id}`: **468,036 B on every reopen, no ETag** — a
  conditional header was ignored (200, full body). This was the
  largest repeated body on the phone: reopening/switching chats
  re-shipped and re-parsed the whole page. Median ~81 ms before,
  ~54 ms after on this VM (noisy; the byte count is the claim —
  the 200 body is byte-identical in size, 468,036 B).
- Exactly-once audit: project (P46), chat + artifact create
  (P49) closed. The genuine remaining siblings were **artifact
  duplicate, artifact from-data, and chat branch** — keyed
  replays in the probe each minted a second row (the
  `idempotency_key` field was silently ignored): artifacts
  5 vs 3, chats 3 vs 2 after one keyed replay of each.
- `/ops/resources` (15 s Runs poll): 348 B, values change every
  tick — an ETag would never match; recorded, not changed.
  Approvals pending is live-event/manual refresh, not an
  interval poll; no change.

## 1. Mobile: chat-detail reload revalidates by ETag

`GET /chats/{id}` (both the latest page and `before=` older
pages) now answers through `conditional_body` — a strong ETag
over the exact serialised body (`conditional_json` refactored
onto the same helper; poll behaviour unchanged). The page is
bounded (≤200 messages, already loaded as rows), so the body is
materialised once instead of streamed in 64 KiB chunks; that is
the honest trade for the validator. `history_revision` alone
could not be the validator: it hashes message ids only and
misses in-place edits (feedback, labels, tool-call retry,
rename, artifact links) — the body hash sees all of them.
Freshness unchanged: any change is a different ETag and the
full body in the same response; `Cache-Control: private,
no-cache` (was `no-store`).

Frontend keeps the last 2 opened chats' detail + ETag,
account-scoped (settings account signal must match, so another
account never reuses a snapshot), array-sliced so live appends
never pollute the snapshot. Reopening an unchanged chat:
**304 / 0 B** instead of 468,036 B, snapshot re-rendered.
Server still serialises the page to hash it — only the wire
body and client parse are saved (same honest limit as P49's
chat list).

## 2. Exactly-once: duplicate / from-data / branch

All three ride the P40 `run_create_once` helper (scopes
`artifact-duplicate` / `artifact-from-data` / `chat-branch`).
Every refusal is pre-effect (duplicate 404/blank-title 422,
from-data chart validation, branch empty-content/bad-model/
missing-source/stale-message/role checks are read-only and run
before the claim), so fixing the cause and retrying with the
same key runs for real. Unkeyed callers keep legacy behaviour
exactly. Frontend sends a pending intent key per diagram copy
(cleared on success, scoped to the artifact id) and per branch
tap (scoped to source+message+content+model, cleared on
success), with the `globalThis.crypto?.randomUUID` LAN fallback.
From-data has no frontend caller today — backend keyed, noted.

## 3. Stress / boundary

New `tests/test_p50_perf_mobile.py` (**8 passed**): chat-detail
304/0 B on a >400 KB page, in-place feedback edit changes the
ETag and answers in full, older page conditional with a
different ETag; huge `limit=100000` clamps to the 200 page;
duplicate/from-data/branch replay + refusal-burns-no-intent +
unkeyed legacy; concurrency stress — 10 simultaneous same-key
duplicates mint exactly one copy, every answer naming that id
or an honest 409; huge inputs (branch content 100,001 chars,
duplicate title 201, from-data 21 rows) stay plain 422s with
nothing created; frontend cache/intent-key pins.

Neighbours **58 passed**: P49 perf + P43 first-load (tripwire
453,000 passes at 452,999) + stab5 chat pagination + P7-13
chat depth + phase-1 artifacts + chat export. All via
`run_isolated_tests.py --scratch-dir /dev/shm/p50p`. Ruff: new
test + conditional_json clean; touched backend files 146
findings at base → 145 (no new). `node --check` clean on both
touched JS files. No browser probe (subagent has no live
browser): detail-cache behaviour is pinned statically +
HTTP-level; real phone retest is the milestone's and
Abhishek's. Mobile latency is not claimed perfect from these
numbers.

## 4. For the coordinator (not edited here, per batch rule)

- This batch adds one top-level test file: measured shape moves
  **679 → 680 test files (673 → 674 top-level)** at Phase 50
  consolidation.
- First-load re-measured **452,999 B gz** wherever RESUME/
  CODEX/CHANGELOG/ARCHITECTURE/README/runbook cite 452,642;
  budget 455,000 unchanged. The 453,000 tripwire now passes by
  1 B — any other Phase 50 eager-graph growth will need the
  seam re-base (budget headroom is 2,001 B).

## 5. Honest leftovers

- Cold import (~6.1–6.9 s here) remains diffuse; i18n catalogue
  still ships all packs eagerly (language held by the owner).
- Chat-detail server cost still serialises ≤200 messages to
  compute the ETag; only wire + client parse are saved on 304.
  The detail cache holds 2 chats in memory; a third switch
  re-fetches in full.
- Still unkeyed create siblings: artifact import-external
  (fetch + file write; claim-before-fetch needs its own design),
  artifact regenerate (new version; `expected_version` already
  409-guards stale callers who send it), chat import, and
  save-generated-artifact/document/code-document from a reply
  (position-addressed; likely already revision-reusing —
  not verified here, not claimed).
- `/ops/resources` stays unconditional by design (348 B, values
  change every tick).
