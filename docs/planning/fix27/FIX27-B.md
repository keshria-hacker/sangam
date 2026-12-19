# FIX27-B — backend speed/performance/memory (worker B)

Base `e18e511b` (fix26 seam), branch `fix27-b`, worktree
`sangam-fix27-b`. Phases stopped, no new features, no push/ZIP.
6 defect groups fixed, regression tests in
`tests/test_fix27_backend.py` (11 tests). Query counts exact;
timings on the throttled VM under parallel workers — relative
only.

## Groups

1. **Track-changes review was super-quadratic difflib on the
   event loop** (`track_changes.py`, `line_diff.py`,
   `artifacts_routes.py`): raw `SequenceMatcher(autojunk=False)`
   inside its own 1,500-line/128k-char caps measured 200
   all-changed lines 0.5 s, 400 lines 4.9 s, 1,500 lines
   minutes-scale (killed at 55 s), freezing every chat; word
   segments had the same shape at 4,000 tokens. Now
   `line_diff.line_opcodes` (exact difflib for ordinary
   documents, patience-bounded beyond a 250k product budget via
   a new opt-in `exact_product` parameter; default unchanged
   for existing callers) — 1,500 all-changed lines 2.5 ms,
   counts identical (1 changed block), keep-all/undo-all still
   byte-exact, review/apply recompute the same change ids.
   Artifact diff/review/apply compute also moved to the
   threadpool.
2. **Hunk review blocked the loop + over-materialised**
   (`hunk_review.py`): every run-detail load read each current
   file (up to 8 MiB) and diffed on the event loop; a huge hunk
   built a dict per line before slicing to the 200 shown
   (60k-line hunk = 120k dicts), all hunks were built before
   slicing to the 50 shown (4,000-hunk file), reject built
   every hunk to find one, and each hunk id was hashed twice.
   Now list/reject run in a worker thread (plain snapshot
   tuples cross threads, no ORM state), display lines are
   counted-not-materialised past the cap, list asks for 51
   hunks to learn truncation, reject stops at the match, id
   hashed once. Output identical (exact-lines regression
   pinned; an initial span-slice overrun was caught by the
   p3-69 neighbour and fixed).
3. **Undo chat restore was N+1 + per-row insert**
   (`undo_journal.py`): `db.get` per message plus ORM insert
   per message — restoring 2,000 messages cost **3,992
   queries / ~6.5 s** here. Now one id-only IN lookup per 500
   and a bulk insert per 500 (chat-import precedent):
   **10 queries / ~42 ms**. Existing and duplicate ids still
   skipped; missing timestamps keep snapshot order
   (microsecond offsets from one base instant).
4. **Telling ack-all/escalate double-wrote every row**
   (`telling.py`): one conditional UPDATE per row, then plain
   attribute assignment marked each ORM row dirty so the flush
   re-UPDATEd every row — 500 tellings cost **1,001 queries**
   each path. Now one conditional UPDATE per (importance,
   200 ids) with `RETURNING id` naming the winners, and
   committed-value sync so the flush writes nothing:
   **4 queries** each. FIX26 guards preserved verbatim in the
   WHERE (importance-as-read for ack, escalated_at IS NULL +
   importance for escalate); only winners are returned/counted.
5. **Background-turn reconcile updated per stale turn**
   (`chat_depth.py`): this rides the 3 s poll; 500 stale
   running turns cost **501 queries**. Now one conditional
   UPDATE per 200 ids (`status="running"` guard and rowcount
   counting preserved): **4 queries**.
6. **Code-graph explain/resolve double scans + loop CPU**
   (`code_graph.py`, `tools/builtin.py`): `resolve_symbol`
   scanned the symbol table twice, `explain` scanned the edge
   list twice (20k symbols/200k edges: explain ~100 ms,
   find_path ~124–197 ms here, on the loop via the code_map
   tool). One-pass scans (explain ~18 ms in the after run;
   throttle variance applies) and explain/find_path +
   `read_file` (resolve/stat/read, the last file tool still
   on-loop) now run in a worker thread.

Also repaired `test_fix13_chat.py::test_telling_ack_all_never_acks_unseen`:
its fake predated the FIX26 conditional update (no `id`, no
rowcount) and had been failing since; ids + RETURNING-shaped
fake restore the pin. Behaviour asserted unchanged.

## Verification

- `tests/test_fix27_backend.py`: **11 passed** (isolated,
  `--cached-embeddings --scratch-dir /dev/shm/sangam-fix27b`).
- Neighbours isolated: fix27 + p3-69 hunk + fix26 backend +
  p48/p49 undo + fix4 jarvis + p47 telling **71 passed**;
  fix26 security + fix14 speed + deep codegraph + opt1
  code-graph **63 passed**; fix27 + p15 office (minus the
  pre-existing stale CSS pin below) **19 passed**.
- Pre-existing failure, not ours, left for seam/UI worker:
  `test_p15_office.py::test_frontend_review_surface_and_word_count`
  asserts `.change-review` in `style.css`; at base `e18e511b`
  that CSS already lives in `surfaces.css` (0 matches in
  style.css at HEAD).
- Ruff clean on new test file, `track_changes.py`,
  `hunk_review.py` (other touched files carry pre-existing
  findings, unchanged in kind).

## Honest remaining

- Owner laptop/phone retest pending after a push he instructs;
  rounds 9–27 local only. No zero-defect claim.
- Cold local-model first reply still seconds-scale; composer
  breadth unchanged (UI workers).
- `find_path` still builds full call adjacency per call
  (off-loop now); a cached index was not landed because graph
  dicts are mutated/serialised by other consumers.
- 4 Partials stay Partial; wake word not shipped.
