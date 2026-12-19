# FIX49-D — speed/memory/first-load (worker D)

Phases stopped, no new features, no push/ZIP. Base `93a89fbb`.
Branch `fix49-d`, worktree `~/workspace/sangam-fix49-d`.
Chat streaming/speed/mobile protected: no composer/chat-path
change; the only JS changes are dead eager code removal and a
conditional header in the lazy Teams debate poll.

Hunt: heavy list/poll payloads (AST scan of `list_*` routes +
whole-entity selects), unbounded registries (backend module
dicts/sets and frontend Maps/Sets audited — already
bounded/TTL'd or settle-deleted; intent-key maps deliberately
kept for idempotent retry), pollers without validators
(every setInterval/setTimeout poller), first-load dead code
(eager export usage scan + dead CSS class/property scan —
remaining dead-name classes are dynamic families/vendor DOM,
kept deliberately).

## Defects fixed (6 groups)

Bench: seeded rows on the throttled VM — payload bytes and
tracemalloc peak are the stable evidence, ms relative.

1. **Secret-ciphertext list haul (4 lists).** Email accounts,
   calendar subscriptions, CalDAV accounts and watched
   folders loaded every row's ciphertext whole to answer a
   boolean (or, for subscriptions, nothing). 100 rows x 20 KB
   each: ~2.5/2.3/2.2/2.4 MB peak for 35/15/16/46 KB
   payloads. Light columns + boolean computed in SQL;
   ciphertext never leaves SQLite on a list load. After:
   ~467/141/148/358 KB peak, payloads byte-identical.
   Create/detail/sync unchanged (the `*_out` helpers fall
   back to the entity field).
2. **Eval-dataset list shipped source_json whole.** 100
   legacy datasets x 20 KB source: 2,015,804 B payload,
   ~4.3 MB peak, for a screen reading only `source.up/down`.
   Those two are extracted in SQL (types preserved via the
   json_type companion; corrupt/non-object degrades to {},
   missing keys stay missing); other source keys are
   omitted, not emptied. After: 14,604 B, ~235 KB peak.
   Detail/approve/create still return the whole source.
3. **Habit list hauled every check-in day ever.** 20 habits
   x 3,650 days: 73,000 rows, ~23 MB peak, 8.6 s, to compute
   total/last7/streak. One GROUP BY aggregate + a
   gaps-and-islands streak window anchored at today (or
   yesterday when today is pending): one row per habit
   leaves SQLite, ~277 KB peak, 0.7 s. Answers identical,
   including future-dated legacy rows counting in the total
   only and an 800-day streak.
4. **Memory-note list read 262,144 chars per note** for a
   300-char preview (100 x 200 KB: 20 MB read, ~104 ms, on
   the event loop). Chunked head read stops once frontmatter
   + preview are determined — first 8 KB chunk for an
   ordinary note; unclosed-frontmatter and whitespace-body
   notes still read to the same cap with the same result.
   Route runs in the threadpool (learnings precedent).
   After: ~18 ms, payload identical, foreign notes still
   hidden.
5. **Debate poll was unconditional.** Every 2 s tick
   re-downloaded the identical answer (90 B running, the
   whole transcript on a repeat done poll). ETag/304 now:
   unchanged tick is 0 B and the screen keeps polling; any
   status/result change ships whole in the same response.
   Direct callers still get the plain dict.
6. **First load 454,449 -> 454,398 B gz** (budget 455,000
   unchanged, 602 B headroom; seam must re-measure after
   merging parallel workers). Dead eager code only:
   `NON_CHAT_MARKERS` (no importer), the backend-reachable
   signal (no reader/writer), and the provider-meta signal
   (setter never called, so `getProviderInfo` always fell
   through to the built-in label/state it still returns
   byte-identically). Pins updated (fix21/45/46/46f/46g/
   46h/46k/47/48 exact size).

## Tests

- New `tests/test_fix49_d.py` (4 tests): first-load budget +
  strictly below round start + dead code gone + live kept;
  seeded ciphertext lists light (set/empty/foreign, payload
  fields, detail whole) + eval source extraction
  (big/corrupt/typed/foreign, case count, detail whole);
  habit summaries equal to the old set logic across
  today/pending/cold/empty/800-day/future cases; memory-note
  head read (8 KB stop, foreign hidden, unclosed/plain
  previews) + off-loop wiring + debate first/304/changed/
  direct-dict + frontend conditional wiring.
- Isolated (`/dev/shm/s49d` scratch, main venv python):
  fix49_d 4 passed; fix48_d + fix47_d + fix45_d + fix46_d
  15 passed; first-load pins in fix21/46f/46g/46h/46k
  5 passed; email + calendar + distribution 17 passed,
  1 failed (`test_subscription_sync_ssrf_and_secret_url` —
  pre-existing at base `93a89fbb`, verified by running it
  there: the SSRF guard refuses the stubbed example.com in
  this DNS environment; untouched by this branch);
  kb_sync + deep_teams 40 passed; p17 capability + batch9
  memory-research 24 passed.
- Edited JS `node --check` green (teams, state, constants).

## Honest remaining

- First-load headroom is 602 B; parallel workers' eager
  additions can re-break the budget — seam must re-measure
  and trim/lazy, never raise.
- Eval-dataset list `source` now carries only `up`/`down`;
  detail/approve/create still whole. Any other consumer
  reading other source keys from the list must use detail.
- Habit streak window still scans the habit's check-in rows
  inside SQLite (0.7 s at 73,000 seeded rows on this VM);
  only the haul/peak is gone. A covering index or a stored
  streak would be the next step if real histories grow.
- Bench times on this throttled VM vary widely; payload and
  peak bytes are the stable evidence.
- Owner laptop/phone retest is the real proof; nothing here
  is claimed perfect or zero-defect.
