# FIX50-D — speed/memory/first-load (worker D)

Phases stopped, no new features, no push/ZIP. Base `03470c59`.
Branch `fix50-d`, worktree `~/workspace/sangam-fix50-d`.
Chat streaming/speed/mobile protected: no composer/chat-path
change; the only chat-adjacent JS is the background-command
status poll in the lazy panel becoming conditional.

Hunt: heavy list/detail payloads (whole-entity selects and
embedded lists), unbounded registries/caches (backend module
dicts/sets and frontend Maps/Sets audited — already
bounded/TTL'd or settle-deleted; intent-key maps deliberately
kept for idempotent retry), pollers without validators (every
setInterval/setTimeout poller), event-loop blocking (async
routes with sync IO/CPU), first-load dead code (eager export
usage scan — remaining dead-name exports are used internally
or pinned; only two wholly uncalled functions removed).

## Defects fixed (7 groups)

Bench: seeded rows on the throttled VM — payload bytes and
tracemalloc peak are the stable evidence, ms relative.

1. **Notebook graph haul (expand + structural).** Both loaded
   every note whole (200 x 20 KB: ~4.5/4.4 MB peak) although
   graph order and token trimming need only content lengths,
   and structural seed-finding lower-cased every body on the
   loop. Light columns (`content_len` from SQL `length()`,
   token count identical in `note_graph`), a streamed seed
   scan in batches of five (exact Python `lower()` semantics,
   each batch dropped), link-index light columns, and content
   fetched only for surviving documents (structural heads
   capped at 8,004 chars, what the 2,000-token fitting can
   ship). After: ~318/333 KB peak, payloads byte-identical,
   including periphery trimming and uppercase seed matching.
2. **Eval-suite detail embedded-list haul.** Runs hauled
   `system_override` and proposals hauled `prior_text` whole
   (50+50 x 20 KB: ~2.5 MB peak for a 26 KB payload); neither
   `*_out` reads them. Light columns; after ~483 KB peak,
   payload identical. Run/proposal actions still load their
   row whole.
3. **Hunt-campaign list shipped scope whole.** No screen reads
   the list (the panel loads the chosen campaign from detail),
   but every row hauled, parsed and shipped `scope_json`
   (100 campaigns: 2,051,205 B payload, ~4.7 MB peak).
   `scope` omitted, not emptied; detail still returns it
   whole. After: 8,605 B, ~111 KB peak. FIX28 pin updated.
4. **Unconditional pollers.** Devices pairing/device lists
   (3–15 s), Ollama pull status (3 s) and background-command
   status (1.5 s) re-downloaded identical answers. ETag/304
   now (conditional_json precedent): unchanged tick is 0 B,
   cadence unchanged, any change ships whole in the same
   response; the pairing sweep still runs each tick so an
   expiry flips the ETag at once. The device list also stops
   hauling token hashes (light columns). Direct callers still
   get plain dicts.
5. **Hash haul in lists.** Embed widgets (`key_hash`) and
   personal API tokens (`token_hash`) loaded the full entity
   for rows whose `*_out` never reads the hash. Light columns
   (usage rows too), payloads identical. 100 rows:
   ~412→320 KB and ~302→189 KB peak.
6. **Notebook summary-head N+1.** FIX46's on-demand summary
   head fetch was one query per source (22 queries for 20
   summaries; the FIX28 query-count pin had been failing at
   base). Consecutive summary runs now batch into one
   CASE-capped query with exact per-source caps simulated
   from `_fit_known`; peak stays budget-bounded. 3 queries
   total, entries identical at every budget (pin 2→3).
7. **First load 454,056 → 453,858 B gz** (budget 455,000
   unchanged, 1,142 B headroom; seam must re-measure after
   merging parallel workers). Dead eager code only:
   `formatDate` and `effectiveReplyLanguage` in i18n.js (no
   caller anywhere in frontend or tests). Pins updated
   (fix21/45/46/46f/46g/46h/46k/47/48/49 exact size).

## Tests

- New `tests/test_fix50_d.py` (4 tests): first-load budget +
  strictly below round start + dead code gone + live kept;
  notebook expand/structural identical (surviving content
  whole, periphery trimmed, uppercase seed, filler notes
  never shipped); eval detail + hunt list/detail + token/
  embed lists light and identical (foreign campaign hidden);
  pollers first/304/changed/direct-dict + frontend
  conditional wiring.
- Isolated (`/dev/shm/s50d` scratch, main venv python):
  fix50_d + fix49_d + fix28 + p3_18 structural 32 passed;
  first-load pins (fix21/45/46/47/48) + hunt + eval-suites +
  distribution + account-security 111 passed, 1 failed
  (fix46 dead-code pin for `getModelCatalogState`, stale and
  failing at base — the function is live in chat.js; pin
  corrected to assert it stays); fix50_d + fix46 + fix46f/g/h/k
  pins + p29 devices + batch7 fit + notebook transforms
  85 passed, 2 failed (`test_p23_link_device` QR/TLS pairing
  start — this VM has only virtual network adapters, so the
  LAN gate refuses before the asserted path; untouched by
  this branch, environment-dependent).
- Edited JS `node --check` green (devices, fit, chat_panels,
  i18n).

## Honest remaining

- First-load headroom is 1,142 B; parallel workers' eager
  additions can re-break the budget — seam must re-measure
  and trim/lazy, never raise.
- Hunt list `scope` is omitted; any other consumer reading
  scope from the list must use the detail route.
- Structural seed scan still streams every note body from
  SQLite (peak bounded, bytes scanned unchanged) to keep
  exact Unicode `lower()` semantics; an SQL prefilter would
  change seed answers for non-ASCII case folds.
- Masked-secret lists (notify channels, Gotify, provider
  keys, MCP env keys) still decrypt to show the masked
  fragment / key names — identical answers need it; only a
  stored masked fragment would remove that haul.
- Ops-resources strip stays unconditional: CPU/memory values
  change nearly every tick, so a validator would rarely hit.
- Bench times on this throttled VM vary widely; payload and
  peak bytes are the stable evidence.
- Owner laptop/phone retest is the real proof; nothing here
  is claimed perfect or zero-defect.
