# FIX39-D — speed/performance/memory/security (worker D)

Base `d07d94d6`, branch `fix39-d`, worktree `sangam-fix39-d`.
Phases stopped, no new features, no push/ZIP, not merged.
Backend-only round: no frontend files touched, first-load
unchanged at **449,966/455,000 B gz** (budget unchanged).
6 defect groups, regression tests in `tests/test_fix39_speed.py`
(4 tests). Bench: `/dev/shm/fix39d/bench.py`, same seeded shapes
before/after, calling the real list/persist functions.

## Groups

1. **PAT multi-model spend doors** (`account_security.py`): an
   admin-lite PAT could run a council deliberation
   (`POST /teams/council/deliberate` — 3 calls per lens +
   chairman, the debate precedent under another name), compare
   2–4 models at up to 128k output tokens each
   (`POST /compare`, `/compare/stream` — the batch-inference
   precedent), run a learn roundtable
   (`POST /learn/roundtable` — 3 classmates × rounds + teacher
   summary), and fire a group-chat turn
   (`POST /group-chats/{id}/turn` — up to 6 speakers × 4096
   tokens). Now session-only. Council dry-route/lenses,
   compare analyze (no model call), synthesize/review and
   group redo (single call), arena vote, reads and ordinary
   admin-lite writes unchanged.
2. **Task light lists** (`goal_models.py`, `goals_routes.py`,
   `projects_routes.py`): the hub, goal and project task
   screens show title/status/priority (+ goal link) and never
   the description, but all three lists hauled and shipped it
   whole (write-capped at 10,000 chars). Light columns,
   `description` omitted not emptied; search still matches it
   in SQL, detail (`GET /tasks/{id}`) whole. Bench 200 tasks:
   **2,065,251 -> 61,451 B**.
3. **Notebook description bound + light list**
   (`notebooks_routes.py`): description was unbounded on
   write and rode every list row whole for a name + hint-line
   list. Capped at 2,000 on create/update (the project
   instructions/memory bound), substr-capped in SQL on the
   list for legacy rows; detail whole. Bench 100 notebooks ×
   20 KB descriptions: **2,013,795 -> 213,795 B**.
4. **Project light list** (`projects_routes.py`): every list
   consumer reads id/name; the projects screen also shows the
   first line of instructions trimmed to 120 chars. But each
   row shipped instructions + memory whole (2,000 chars each
   on write, unbounded count) plus a `settings_revision`
   hashed over them. Memory and `settings_revision` omitted,
   not emptied (detail returns both whole — that is where the
   editor reads its revision; shared-project rows also stop
   carrying the owner's memory), instructions is the exact
   first line the screen derives, cut in SQL
   (`substr`/`instr`), trimmed/sliced in Python; search still
   matches full instructions in SQL. Bench 100 projects:
   **428,104 -> 19,004 B**.
5. **Secret-scrub gaps** (`response_events.py`, `contracts.py`,
   mirrored exactly): search/vector/image provider `*_key`
   prefixes the lists did not name (`stability_key=`,
   `heygen_key=`, `tavily_key=`, `exa_key=`, `serper_key=`,
   `brave_key=`, `jina_key=`, `voyage_key=`, `pinecone_key=`,
   `weaviate_key=`, `qdrant_key=`, `aws_key=`) and
   `scratch_codes=` (the backup/recovery-codes twin).
   Ordinary bookkeeping (`sort_key`/`cache_key`/`primary_key`/
   `public_key`/`status_code`/`token_count`/`promo_code`/
   `client_id`) survives.
6. **Motion persist streamed copy** (`media_store.py`,
   `motion_explainer.py`): `persist_motion_result` read the
   whole rendered video plus each storyboard frame into RAM
   beside the stored copy. New `save_media_file_from_path`
   copies in 64 KB chunks to a tmp file in the media dir,
   fsyncs and replaces — same attachment/sidecar/
   empty-refusal answers, no orphan on a failed copy.
   Bench 32 MB video: peak **33,563,416 -> 141,910 B** traced.

## Tests

- `tests/test_fix39_speed.py`: **4 passed** isolated
  (`run_isolated_tests.py --cached-embeddings --scratch-dir
  /dev/shm/fix39d`).
- Adjacent isolated: fix39 + fix38/fix37/fix36 perf, compare
  analysis/arena, motion explainer: **132 passed, 4 skipped**.
- Adjacent isolated: P15 capability (project/goal/task
  search), notebook picker/transforms, learn, council graph:
  **47 passed**.
