# FIX43-D — speed/performance/memory (worker D)

Phases stopped, no new features, no push/ZIP. Base `9b60a6e9`.
Branch `fix43-d`, worktree `~/workspace/sangam-fix43-d`.

Hunt: N+1 (await-in-loop audit — remaining loops are chunked
500-id batches, retries, or fixed tuples), light lists, poll
304s (approvals/telling/settings/team/data-analysis/motion/runs/
background-turns already conditional or hidden-tab gated),
bounded registries (most already LRU/TTL/capped), first-load
budget. Chat/streaming path untouched.

## Defects fixed (7 groups)

1. **First load was over budget at HEAD: 457,965 B gz vs the
   455,000 budget** (test_p12_perf failing). Lazy splits, budget
   unchanged, now **454,391 B gz** (609 B headroom — seam must
   re-measure after merging parallel workers):
   - Confirm dialog -> lazy `confirm_dialog.js`; eager shim keeps
     the FIX37-C last-focused capture, captures the opener
     synchronously, single-flight import, failed load resolves
     cancel so a destructive action never proceeds unconfirmed.
   - Artwork catalogue labels -> lazy `artwork.js`; compact
     `artwork_core.js` eager (id/group/focal/widths + URL/variant
     helpers, phone 768 cap + DPR-2 preserved).
     `scripts/prepare_artwork.py` now emits both files (its
     template was stale and would have regressed the phone cap).
   - i18n full registry (native/English names) -> lazy
     `i18n_languages.js`; eager compact script/dir/locale meta.
     Settings picker imports the lazy registry.
   - Feature desc/keywords -> lazy `features_catalogue.js`
     (picker/palette search only); picker warms it on hover/focus
     of "+", awaits before opening, double-open guarded; palette
     (already lazy) imports it directly.
   - Dead code removed: 11 unused `utils.js` helpers (incl. the
     weaker duplicate `trapFocus`; real one is `focus_trap.js`)
     and unused `showInfo`. Verified zero importers.
2. **Goal list shipped every description whole** (100 goals x
   10,000 chars: 1,021,751 -> 44,951 B). SQL 201-char preview +
   `description_truncated`, hub shows "…"; goal tree detail
   whole; search still matches the full description in SQL.
3. **Notifications bell hauled/built/hashed every body to earn
   its 304** (50 x 2,000 chars: 56 ms / 436 KB peak -> ~11 ms /
   55 KB peak). Fingerprint from light columns first
   (title/body immutable after recording, only `read` flips);
   changed-poll payload identical, dedup_key/user_id no longer
   selected.
4. **Workflow versions re-diffed 50 definitions wastefully**
   (897 -> ~60 ms bench, payload identical 11,467 B). One
   precomputed differ, diffs memoised by definition hash,
   identical-to-current diffs empty without parsing, light
   columns only (webhook token/secret no longer hauled).
   Remaining: distinct definitions still hauled/parsed because
   the API returns a diff for all 50; peak ~2.4 MB unchanged.
5. **`text_direction` scanned 20,000 chars twice per published
   page** (200-page list 631 -> ~323 ms, payload identical).
   Exact early exit once the alpha majority cannot flip; same
   `str.isalpha`/RTL semantics, same answer always. Remaining:
   the list still hauls `substr(content,1,20000)` x 200
   (~4.6 MB peak); exact SQL-side direction would need a schema
   column or different semantics.
6. **Frontend jobs registry never pruned** (the prune was a
   comment with no code; finished jobs + abort closures kept
   for the whole session, every emit re-sorted all). Newest 100
   finished kept, 24 h TTL, abort closure released on finish;
   running/needs-you/paused never pruned.
7. **Quick-notes hidden editor duplicated every note body in
   the DOM** (20,000-char cap). Editor markup now empty, filled
   from the note when editing starts; a restored draft already
   fills + shows it and its Edit button is hidden then, so typed
   words are never overwritten.

## Tests

- New `tests/test_fix43_speed.py` (4 tests): first-load budget +
  lazy exclusions + dead-code absence, split wiring + catalogue/
  registry id match + jobs bound + quick-notes editor, exact
  text_direction cases (incl. late majority flips), seeded
  goals/notifications/workflow-versions payload + 304 + diff pins.
- Updated pins for moved code: test_fix37_screens (confirm
  shim+dialog), test_p9_i18n (lazy registry), test_p39_mobile
  (artwork_core), test_p11/p16_artwork (DEFAULT_BACKGROUND in
  core), test_tabs_refine + test_p8_ui1_plain_shell (desc/keywords
  in catalogue).
- Adjacent sets green: fix42_speed, p9_i18n, p39_mobile,
  fix37_screens, scheduled_notifications, tabs_refine,
  p11_palette, p7_14_distribution, phase3_workflows,
  p8_ui1_plain_shell, fix36_perf, p19_everyday, p12_perf.
- Pre-existing failures at HEAD, not touched:
  test_p11_artwork + test_p16_artwork
  `test_lazy_alt_text_and_first_load_unchanged` assert poster alt
  uses `art.label`; shipped poster uses `artworkName(art)` at
  HEAD too.

## Honest remaining

- First-load headroom is only 609 B; parallel workers' eager
  additions can re-break the budget — seam must re-measure and
  trim/lazy, never raise.
- Workflow-version distinct definitions and distribution-page
  content samples still hauled (peaks above); payload contracts
  preserved deliberately.
- Life summary still summarises all entries in Python; SQL-ifying
  judged risky (rounding-per-add, finite checks, month/time
  semantics). Quick-notes/life list bodies ship whole because
  cards display them whole.
- Owner laptop/phone retest is the real proof; nothing here is
  claimed perfect or zero-defect.
