# FIX45-D — speed/performance/memory + first-load trim (worker D)

Phases stopped, no new features, no push/ZIP. Base `00b29692`.
Branch `fix45-d`, worktree `~/workspace/sangam-fix45-d`.

Hunt: N+1 (await-in-loop AST audit — remaining loops are
chunked batches, retries, fixed tuples, or already cached),
light lists, poll 304s (approvals/telling/settings/team/
runs/background-turns/plan-pill already conditional or
hidden-tab gated; the three detail polls below were
conditional but built the whole body to earn the 304),
bounded registries (backend + frontend audited, already
LRU/TTL/capped), event-loop blocks, first-load budget.

## Defects fixed (5 groups)

1. **First load 454,293 B gz vs the 455,000 budget** (707 B
   headroom), now **454,189 B gz** (811 B headroom — seam must
   re-measure after merging parallel workers). Dead code only,
   budget unchanged:
   - i18n `LANGUAGE_CODES` + `onLangChange`/listeners removed:
     zero importers anywhere; language change already
     broadcasts the `sangam:language-changed` DOM event.
   - 23 unused import names removed across eager modules
     (app/auth/chat/models/sidebar/tabs/toast/utils; verified
     no other reference, module link check green).
   - The shortcuts memo (group 5) spends part of it back.
   - `tests/test_fix21_speed.py` first-load pin updated to
     454,189.
2. **Detail polls built the whole body to earn their 304.**
   Media-job detail (2 s studio/motion watcher), data-analysis
   run (1 s workspace poll) and crew detail (5 s Runs poll)
   hauled the heavy JSON whole, parsed it, re-serialised and
   hashed on every unchanged tick (bench: media 2 MB result
   ~129 ms / 6.3 MB peak; data-analysis 1.2 MB ~41 ms /
   3.6 MB peak; crew 424 KB workers+diffs ~15 ms / 1.2 MB
   peak, per tick). Light-column fingerprint first
   (`conditional_json.light_fingerprint_etag` +
   `not_modified`): every mutable scalar, the `updated_at`
   every writer bumps, and length + head/tail of each heavy
   column. Unchanged answers 304/0 B without the heavy
   columns leaving SQLite; a changed poll serves the whole
   payload byte-identical; plain (non-HTTP) callers keep the
   plain dict; foreign/unknown ids keep the plain 404.
   Validator values changed (clients hold them opaquely; one
   full body after upgrade).
3. **GET /models re-serialised the whole catalogue per
   request.** Every boot/picker open deep-copied every
   ModelInfo, model_dumped each copy, canonicalised and
   hashed the list — and again to earn a 304 (400 models in
   the bench: ~48 ms copy+dump+hash for a 106 KB body,
   ~0.65 MB peak). The wire body is now serialised once per
   catalogue version, cached stamped by the entry's
   `fetched_at` (a refresh replaces it, so a stale body can
   never serve for a newer catalogue; bounded with the
   catalogue cache), and served via `conditional_body`.
   Bytes, ETag, stale/incomplete headers identical;
   `_cached_catalog` still returns mutable copies for direct
   callers (`_cached_catalog_entry` is the no-copy internal
   path; test_fix36's force-refresh fake updated to it).
4. **Skill-proposal lists shipped `pattern` + `skill_draft`
   whole per row** (50 proposals in the bench: 1,455,755 ->
   24,155 B) for a library screen showing name +
   scope[:200] + trigger[:200]. Light columns in SQL,
   201-char scope/trigger previews + truncated flags (the
   screen's 200-char slice renders identically),
   pattern/draft omitted not emptied; approve still returns
   the draft whole. Both list routes (all + per-run).
5. **Shortcut matching re-parsed everything on every
   keydown.** `matchShortcutEvent` (two shell listeners +
   palette) re-parsed the stored JSON, re-validated the map
   and re-parsed all 35 bindings per keystroke
   (~0.33 ms/keydown measured). Memoised on the stored
   string: one frozen effective map + parsed entries,
   ~0.016 ms/keydown; a rebind is a new stored string and
   recomputes exactly as before.

## Tests

- New `tests/test_fix45_d_speed.py` (3 tests): first-load
  budget + strictly below round start + dead i18n gone,
  seeded media/data-analysis/crew detail polls (whole first
  body, 304 unchanged, identical changed body, plain dict
  whole, foreign 404) + light skill-proposal lists, models
  wire-body cache (same body object, 304, mutable copies
  intact, refresh never serves old body).
- Updated pins: test_fix21_speed first-load exact size;
  test_fix36_perf force-refresh fake to the entry path.
- Frontend module parse+link check green (197 modules).
- Adjacent sets green: fix44/43/36 speed, p3_65 team
  pipeline, p9 i18n, fix21 speed; fix6/p41/p42/p44
  perf-stress 73 passed with 5 pre-existing failures at base
  (openapi path/byte pins, eager kill-switch count, warm
  rewarm window pin — none in files this worker touched
  beyond an import line), fix18 speed 2 pre-existing stale
  pins (first-load 452,834, approval summary).

## Honest remaining

- First-load headroom is 811 B; parallel workers' eager
  additions can re-break the budget — seam must re-measure
  and trim/lazy, never raise. The only remaining dead eager
  exports found (`formatDate`, `effectiveReplyLanguage`) are
  pinned by test_p9_i18n as module API and were kept.
- The detail-poll fingerprints trust `updated_at` + length +
  head/tail of each heavy column (every writer audited to
  bump `updated_at`); a same-length, same-head/tail edit
  inside one clock tick would answer one stale 304 and
  self-heal on the next write. The old body-hash validator
  had no such window but cost the full parse+serialise.
- Goal-artifact list still ships checkpoints/evidence whole
  (no screen consumer, but checkpoints are the API's point;
  detail/export unchanged). Diary/life/quick-note bodies
  ship whole because their cards display them whole.
- Bench times on this throttled VM vary widely run to run;
  payload/peak numbers are the stable evidence.
- Owner laptop/phone retest is the real proof; nothing here
  is claimed perfect or zero-defect.
