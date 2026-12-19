# FIX46-D — speed/performance/memory + first-load trim (worker D)

Phases stopped, no new features, no push/ZIP. Base `dd421af6`.
Branch `fix46-d`, worktree `~/workspace/sangam-fix46-d`.

Hunt: N+1 (await-in-loop AST audit — remaining loops are
chunked batches, retries, fixed tuples, or already cached),
light lists, poll 304s (approvals strip/inbox were conditional
but built the whole payload to earn the 304; settings/telling/
team/runs/background-turns/plan-pill already fingerprint or
hidden-tab gated), bounded registries, event-loop blocks,
first-load budget.

## Defects fixed (5 groups)

1. **First load 454,874 B gz vs the 455,000 budget** (126 B
   headroom), now **452,379 B gz** (2,621 B headroom — seam
   must re-measure after merging parallel workers). Dead code
   only, budget unchanged:
   - 145 CSS rules + 6 pruned selectors removed: legacy
     modal/layout classes (skills/settings/temp/select/
     composer-select/conn-pulse/provider-status-list family)
     with zero references in JS/HTML/Python/tests and no
     dynamic construction. A selector containing a dead class
     can never match, so descendant rules went too. Dynamic
     families kept deliberately (hljs-/wf-node-/doc-/rl-/
     agent-/ca-/cat-/inv- and test-pinned .tool-nav-item).
   - Dead eager JS exports `getModelCatalogState` and
     `SUPPORTED_FILE_EXTENSIONS` (zero references anywhere).
   - First-load pins updated (test_fix21_speed,
     test_fix45_d_speed) to the measured 452,379.
2. **Approval polls built the whole payload to earn their
   304.** The strip (15 s fallback + live-event refresh) ran
   SQL json_extract over every pending row's args_json and
   the Runs inbox hauled every args summary, then both
   serialised + hashed the body (200 pending x 50 KB args in
   the bench: strip ~44-76 ms / ~0.4 MB peak, inbox ~23-50 ms
   per unchanged tick). Light-column fingerprint first
   (`agent_approval_models.pending_approvals_etag`: id/run/
   tool/created_at/run title, never args_json; the strip
   adds the in-memory tray). Unchanged answers 304/0 B
   (~114 KB peak); a new approval or a decision answers the
   full body byte-identical in the same response; plain
   (non-HTTP) callers keep the plain dict. args_json is
   written once at creation and no writer edits it in place
   (transitions touch status/reason/decided_at, none shown
   for a pending row), so the fingerprint cannot go stale
   on a shown field. Validator values changed (clients hold
   them opaquely; one full body after upgrade).
3. **Distribution pages list held every direction sample at
   once.** 200 pages x substr(content, 1, 20,000) hauled and
   held while text_direction counted row after row on the
   event loop (~4.1 MB peak in the bench). Streamed in
   batches of 20 (yield_per): each sample is counted and
   dropped before the next batch, peak ~1.0 MB, loop breathes
   between batches. Payload and dir answers identical
   (ltr/rtl/mixed/short/empty pinned).
4. **Notebook context hauled every source entity whole.**
   summary_text + ingest_error for all sources, including
   excluded and unwanted rows the loop then skipped (200
   sources x 20 KB summaries: ~5.3 MB peak). Light columns,
   excluded/wanted filtering in SQL, summary length only in
   the list query and the summary head fetched on demand
   only while budget remains to keep any of it (the notes
   precedent in the same function); ingest_error rides only
   for a failed ingest, the one branch that shows it.
   Entries identical (truncated summary, failed-url note,
   wanted filter, zero budget pinned), peak ~145 KB.
5. **Frontend registries bounded**: telling spoken ids kept
   one entry per telling spoken for the page life — cap 512
   (the server spoken mark is the backstop; only recent ids
   can be re-offered); image vary drafts kept up to 2,000
   chars per image ever edited — cap 64 LRU (an evicted
   image reopens with its recipe prompt). Both modules are
   lazy, so no first-load cost.

## Tests

- New `tests/test_fix46_d_speed.py` (4 tests): first-load
  budget + strictly below round start + dead CSS/JS gone +
  dynamic families kept + registry bounds present, seeded
  approval strip/inbox (whole first body, 304 unchanged,
  plain dict whole, decision answers full body, foreign
  excluded), distribution pages directions identical,
  notebook context entries identical.
- Updated pins: test_fix21_speed + test_fix45_d_speed
  first-load exact size (452,379).
- Adjacent sets: fix46+fix45+fix21 first-load 8 passed;
  fix43/44/31/32 speed + fix18 speed 25 passed with 3
  pre-existing failures at base (fix18/fix31 stale first-load
  pins 452,834/442,939 vs base 454,874; fix18 approval
  summary expectation predates the FIX31 reason/stage-only
  summary); distribution/notebook/telling/design/p12 38
  passed with 3 pre-existing design-token failures on lines
  this worker did not touch.
- Edited JS modules node --check green; CSS braces balanced
  (3,704/3,704).

## Honest remaining

- First-load headroom is 2,621 B; parallel workers' eager
  additions can still re-break the budget — seam must
  re-measure and trim/lazy, never raise. Remaining dead-name
  CSS classes are dynamic families or test-pinned and were
  kept on purpose.
- The approval fingerprint trusts args_json immutability
  (audited: creation-only writes); an in-place args edit by
  a future writer would answer one stale 304 and self-heal
  on the next pending-set change.
- Bench times on this throttled VM vary widely run to run;
  payload/peak numbers are the stable evidence.
- Owner laptop/phone retest is the real proof; nothing here
  is claimed perfect or zero-defect.
