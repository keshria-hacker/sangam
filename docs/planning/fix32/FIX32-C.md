# FIX32-C — speed/performance/memory (worker C)

Base `5058bc63`, branch `fix32-c`, worktree `sangam-fix32-c`.
Phases stopped, no new features, no push/ZIP. First-load budget
unchanged (442,939/455,000 B gz; no frontend files touched).
7 defect groups, regression tests in `tests/test_fix32_speed.py`
(7 tests). Bench: seeded heavy rows (50 KB blobs), same data
before/after, median/min ms on the throttled VM under parallel
round-32 workers (medians contended — mins are the cleaner
comparison; payload bytes exact).

## Groups

1. **Count-from-subquery totals** (`deferred_routes.py`,
   `email_routes.py` x2, `goals_routes.py` x3, `life_routes.py`,
   `projects_routes.py`, `runs_routes.py`; research/notes counts
   in groups 2–3): every paged list counted via
   `count(*) FROM (SELECT <every column> ...)` — email counts
   selected `body_text` + `headers_json` for every matching row
   just to count them. `with_only_columns(func.count())` keeps
   the same FROM/joins/WHERE (join duplicates still count) and
   selects only `count(*)`. Totals identical.
   Bench 100 emails x 50 KB bodies+headers: **9.2/3.9 ->
   3.7/3.3 ms**, payload unchanged 17,504 B.
2. **Research job list** (`memory_research_routes.py`): full
   entity hauled `report_md` + plan/queries/sources/learnings/
   citations/evidence JSON per job for id/question/status, and
   the count subquery selected them again. Light columns +
   count-only; `q` still matches report/learnings/sources
   inside SQLite.
   Bench 100 jobs x 7 x 50 KB: **118.9/114.6 -> 10.2/4.7 ms**,
   payload unchanged 2,692 B.
3. **All-notes list** (`notebooks_routes.py`): full note content
   hauled to slice a 240-char preview in Python; count selected
   it again. `substr(content, 1, 240)` in SQL (character count,
   identical slice) + count-only. Search still matches content.
   Bench 100 notes x 50 KB: **22.2/16.6 -> 3.5/3.0 ms**,
   payload unchanged 36,924 B.
4. **Media history** (`conn2_routes.py`): both paths hauled and
   parsed `input_json` + `result_json` whole and shipped the
   result; the screen reads kind/status/title only. Title
   fields (`prompt`/`text`, capped at the 160 chars the title
   keeps) extracted in SQL — corrupt/non-object input degrades
   to the kind exactly as `loads_or` did, non-scalar prompt/text
   still renders through `str()`; `result` is now `{}` (the
   owned-media precedent), whole record on `GET /media-jobs/{id}`.
   Bench 100 jobs: search **63.5/24.4 -> 8.5/6.8 ms**, plain
   **24.9/23.1 -> 28.0/8.1 ms** (median contended), payload
   **5,032,215 -> 31,215 B**.
5. **Pending-approvals inbox** (`run_guardrails_routes.py`):
   whole tool `args_json` shipped as `args_summary`; the inbox
   renders `slice(0, 300)` + ellipsis when longer (runs.js
   `cutArgs`). `substr(args_json, 1, 301)` renders
   byte-identically.
   Bench 50 pending x 50 KB args: **5.3/5.0 -> 2.3/1.7 ms**,
   payload **2,508,285 -> 22,735 B**.
6. **Podcast list** (`polish_routes.py`): every listed episode
   hauled/parsed/shipped `source_text` + profile/speakers/
   script JSON for a picker that reads id/title and loads the
   chosen episode whole from the detail route. Light list
   (id/title/topic/script_source/status/timestamps);
   `source_text`/`profile`/`speakers`/`script` omitted,
   detail route unchanged.
   Bench 50 episodes: **55.9/53.8 -> 2.0/1.6 ms**, payload
   **10,012,664 -> 8,064 B**.
7. **Suggestions** (`suggestions.py`): whole WorkflowRun /
   EvalTask / Task entities hydrated (input/output/node-results
   JSON, eval prompts, task descriptions) for a handful of
   fields. Light columns, output identical.
   Bench 50 of each: **8.7/6.5 -> 3.1/2.7 ms**, payload
   unchanged 3,060 B.

## Verification

Isolated (`run_isolated_tests.py --cached-embeddings
--scratch-dir /dev/shm/sangam-fix32c`):

- `test_fix32_speed.py`: **7 passed**.
- Neighbours: fix32 + fix31 + conn2 + run-guardrails +
  polish-cluster + email **136 passed, 1 failed** —
  `test_p7_17_polish_cluster.py::test_pure_helpers`
  (`pat_allows(['notify'], 'GET', '/api/notify')`) is a
  pre-existing failure at base `5058bc63`, verified by running
  it alone on the untouched base tree (same failure);
  `account_security.py` is not touched by this round.
- Life + memory-research + notebook-picker neighbours: 31
  passed.
- Ruff clean on the new test file; touched modules carry
  pre-existing findings (suggestions+conn2: 25 at base -> 24).

## Honest remaining

- List-shape changes are deliberate and documented per group
  (media-history `result` now `{}`, podcast list omits
  source/profile/speakers/script): the shipped UI reads exactly
  what remains, and every detail route still returns the whole
  record. Any external API consumer of the dropped list fields
  would need the detail route.
- Approvals `args_summary` is capped at 301 chars; a consumer
  needing whole args must use the approval detail/decide path.
- First load untouched this round (442,939/455,000 B gz);
  eager chat.js/message_view.js remain the big files and were
  not split — draft recovery is never-lose-prompt critical.
- Registries/caches audited (gzip, pool, detect, steering,
  blind/debate/lesson, pulls, pending skill/bootstrap, grill/
  diagnose sessions, code-graph, font, affinity, combo state,
  session pins/leases, state nonces): all already bounded.
- Owner laptop/phone retest pending after a push he instructs;
  rounds 9–32 local only. Cold local first reply still
  seconds-scale. 4 Partials stay Partial; wake word not
  shipped. No zero-defect claim.
