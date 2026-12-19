# FIX44-D — speed/performance/memory + first-load trim (worker D)

Phases stopped, no new features, no push/ZIP. Base `a40aee6c`.
Branch `fix44-d`, worktree `~/workspace/sangam-fix44-d`.

Hunt: N+1 (await-in-loop audit — remaining loops are chunked
batches, retries, or fixed tuples), light lists, poll 304s
(approvals/telling/settings/team/data-analysis/motion/runs/
background-turns/plan-pill already conditional or hidden-tab
gated; ops-resources values change every tick so a 304 cannot
help), bounded registries (most already LRU/TTL/capped),
event-loop blocks, first-load budget.

## Defects fixed (6 groups)

1. **First load 454,606 B gz vs the 455,000 budget** (394 B
   headroom). Dead code only, budget unchanged, now
   **453,525 B gz** (1,475 B headroom — seam must re-measure
   after merging parallel workers):
   - `renderProviderStatusList` removed: its
     `#providerStatusList` element exists nowhere in the shell
     or any template, so every call no-oped; the conn pulse
     already carries provider state. Namespace entry and the
     three call sites went with it.
   - ~60 unread `app.js` element lookups removed (each module
     inits its own refs; app.js reads 8 of them), including
     refs to elements that no longer exist
     (`#fontSizeSegmented`, `#backendUrlInput`, …).
   - Dead `formatRelative` removed (zero importers).
   - `tests/test_fix21_speed.py` first-load pin was stale at
     HEAD (452,834 vs measured 454,606); updated to 453,525.
2. **Background-turns changed poll shipped every turn's content
   whole** (50 x 20k: 1,013,261 -> 24,661 B, peak 2,122 ->
   ~140 KB) for a bar label + finish toast. 201-char preview +
   `content_truncated`, bar adds the ellipsis; detail/create/
   steer/cancel return the turn whole; the 304 fingerprint is
   unchanged, so an unchanged poll still answers 304/0 B.
3. **Data-analysis run list hauled + parsed `steps_json` whole
   per run** to read one status word per step (200 runs x 6
   steps x 20 KB result: peak 24,721 -> 1,190 KB, payload
   identical 67,810 B). Statuses extracted in SQL
   (`json_each` over the object, `json_type` companion so any
   JSON status type round-trips); corrupt/non-object steps
   degrade to `{}` and non-object step entries are skipped,
   exactly as the parse did.
4. **Workflow run history froze the event loop** building every
   listed run's step previews (~1.4 s for 100 runs x 200 KB
   node results in the bench) and serialised whole node
   inputs/outputs to keep 401 chars. Building now runs in a
   worker thread; previews stream via new
   `jsonutil.dumps_prefix` (exact `dumps(...)[:cap]` prefix,
   ~10x on list-shaped values). Payload identical.
5. **Agent diary + knowledge-source lists loaded the whole
   agent** (system prompt included) to prove ownership; diary
   rows hauled `user_id` and uncapped legacy bodies. Id-only
   ownership check (same plain 404) + light columns, body
   substr-capped at the 4,000 write bound in SQL. Payload
   identical for ordinary rows; bench peak 629 -> 460 KB.
6. **Frontend registries bounded**: approved markdown image
   srcs kept every full src string for the session (a gated
   `data:` image is >2 MB of text) — cap 128, oldest simply
   gates again; `backgroundKnownStatus` kept one entry per
   background turn ever — pruned to the current 50-turn page
   (current turns keep theirs, so finish toasts/bar unchanged).

## Tests

- New `tests/test_fix44_speed.py` (4 tests): first-load budget
  + dead-code absence + registry bounds, `dumps_prefix`
  exactness (unicode/nested/list/scalars x caps), seeded
  background-turns preview + 304 + detail-whole,
  data-analysis statuses incl. corrupt/odd-typed, diary +
  knowledge sources + foreign-agent 404, workflow history
  payload/previews unchanged.
- Updated pin: test_fix21_speed first-load exact size.
- Adjacent sets green: fix43_speed, fix42_speed, fix36_perf,
  fix21_speed, p12_perf, p7_13_chat_depth, data_analysis,
  phase3_workflows, agents, p9_i18n.
- Pre-existing failures at HEAD `a40aee6c`, verified identical
  there and not touched: test_models
  `test_models_prefers_live_fetch_over_currated_fallback`,
  test_p40_perf_stress openapi-byte-identical,
  eager-kill-switch, trained-model-single-active.

## Honest remaining

- First-load headroom is 1,475 B; parallel workers' eager
  additions can re-break the budget — seam must re-measure and
  trim/lazy, never raise. The workspace tune/model-picker
  wiring is eager but only mounts in chat tabs; splitting it
  lazy needs an async mount path and was judged too risky for
  this round.
- Workflow run history still hauls + parses `node_results_json`
  per listed run (now off the event loop); SQL extraction was
  rejected because the 401-char previews would no longer be
  byte-identical JSON formatting. Diary/life/quick-note bodies
  ship whole because their cards display them whole.
- Bench times on this throttled VM vary widely run to run;
  payload/peak numbers are the stable evidence.
- Owner laptop/phone retest is the real proof; nothing here is
  claimed perfect or zero-defect.
