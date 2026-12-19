# FIX21-SPEED — speed / performance / memory (worker)

Base `5efb76b0` (fix20 seam), branch `fix21-speed`, worktree
`sangam-fix21-speed`. Phases stopped, no new features, no push/ZIP.
Owner-confirmed speed + mobile protected: no composer/chat-path
change, no CSS/JS change. First-load pin unchanged 448,434 B gz,
budget 455,000 unchanged.

## Defect groups (6)

Seeded probes on the throttled VM (parallel workers, so timings
are relative; query counts and bytes hauled are exact), median
of 7; payloads pinned identical by `tests/test_fix21_speed.py`.

1. **Usage analytics hydrated the whole ledger.** Unbounded
   (365 days) full `UsageLedgerEntry` rows folded in Python:
   20,000 seeded **~2,084 → ~126 ms** with one SQL aggregate
   grouped by modality/provider/model/status/day (first-seen
   order preserved for by-* tie order) plus one window-function
   latency-percentile pass (p50/p95/p99 ranks, no latency haul).
   2 queries total. Usage CSV export now selects only the
   exported columns (10,000-row cap unchanged).
2. **Agent stats parsed every steps_json.** Latest 500 runs'
   steps hauled + JSON-parsed to count three step kinds, and
   the full agent row (system prompt) loaded for an existence
   check: **~241 → ~88 ms** with SQL aggregates + one
   `json_each` kind count. Corrupt/non-list steps count zero
   exactly as `run_stats` did; non-object steps count nowhere
   (`step.type` guard — `json_extract` on a scalar step value
   is a malformed-JSON error in SQLite). Payload identical to
   `run_stats(latest 500)`, corrupt variants pinned.
3. **Chat overview hydrated every message whole.** Content,
   generation versions (full old replies), citations/tool/
   artifacts blobs per card, each JSON-parsed in Python for a
   count and two flags: 500 x 50 KB **~4,915 → ~195 ms** with
   light columns, SQL JSON counts (nested-CASE `json_valid`
   guards; `json_valid(NULL)` is NULL, coalesced), a
   4,000-char substr excerpt prefix, and an exact full-fetch
   fallback for almost-all-whitespace messages. Cards
   byte-identical to `overview_card` over corrupt generation/
   favourite/versions variants. Children/parent light columns.
4. **Excerpt + repeated-task mining collapsed whole texts.**
   `excerpt()` regex-collapsed a full 50 KB message for 160
   chars (~4,071 ms per 500) and `mine_repeated_tasks` split
   each whole ask for 200 chars (~605 ms per 500): both now
   walk `\S+` words lazily and stop at the cap (**~6 / ~13 ms**),
   byte-identical (whitespace classes verified equal over all
   codepoints; 300 randomised + torture cases pinned). The
   repeated-tasks route also hauls only a 4,000-char prefix per
   ask with the same exact fallback: **~492 → ~51 ms**.
5. **Background-turn poll built the body to earn its 304.**
   Every 3 s the full payload (50 turns x up to 100k content,
   2.5 MB seeded) was loaded, serialised, and hashed before
   answering 304: **~121 → ~9 ms** with a light-column
   fingerprint validator (turn content is immutable after
   create, so id + mutable fields + content length decides the
   payload; changed polls load full rows under the fingerprint
   ETag). `conditional_json`/`conditional_body` gained an
   optional caller-supplied ETag; default strong body hash
   unchanged everywhere else. Chat existence is a light id
   check. 304 path pinned to never select the content column.
6. **First-load / polling / registries re-audited, sound.**
   Eager graph 39 JS files, pin unchanged; remaining lazy
   candidates are composer/chat-surface modules needed at
   first paint. Polls (background 3 s now fingerprint-304,
   approvals 60 s, telling, runs/teams 5 s, data-analysis 1 s,
   motion 2 s) ETag/304 + hidden-tab skip + in-flight guards.
   Module-level registries/caches spot-checked again:
   count/byte/LRU-bounded or refcount-cleaned locks.

Deliberately not done: analytics `get_chat_usage` SQL
aggregation (corrupt-row semantics, P17 note stands);
memory rooms/drawer `list_memories(limit=200)` content haul
(vector-store record shape, needs its own probe); notebook
notes list returns note content (the payload is the feature).

## Tests

- `tests/test_fix21_speed.py` 7 passed — isolated
  `--cached-embeddings --scratch-dir /dev/shm/sangam-fix21-speed`
  (three clean runs; /dev/shm disk-full flakes from parallel
  workers in between, not code).
- Neighbours isolated: fix21 + fix20-speed + budgets-usage +
  agent-depth + ambient 44 passed (chat-depth file in that run
  failed only on /dev/shm disk-full); chat-depth + p40/p44
  perf 24 passed, 1 failure = pre-existing stale OpenAPI hash
  pin in `test_p40_perf_stress` (spec verified byte-identical
  to base `5efb76b0`, paths 2,374 — seam re-bases the pin).
- Ruff: touched files 216 vs 217 at base, test file clean.

## Honest remaining

- Owner laptop/phone retest pending after a push he instructs;
  rounds 9-21 local only. No zero-defect claim.
- Cold local-model first reply still seconds-scale; composer
  two-row breadth unchanged (UI workers).
- Overview still SQL-parses generation_json per message
  (C-speed, ~195 ms at 500 x 150 KB generations seeded);
  usage analytics still scans the window in SQL (exact
  aggregates contract).
- 4 Partials stay Partial; wake word not shipped.
