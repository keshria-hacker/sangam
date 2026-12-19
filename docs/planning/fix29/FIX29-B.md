# FIX29-B — backend speed/performance/memory (worker B)

Base `9b8b5629` (fix28 seam), branch `fix29-b`, worktree
`sangam-fix29-b`. Phases stopped, no new features, no push/ZIP.
8 defect groups fixed, regression tests in
`tests/test_fix29_backend.py` (8 tests). Timings on the throttled
VM under parallel workers — relative only; seeded bench, same
data before/after.

## Groups

1. **Notification reconcile hauled whole history to find the
   missing few** (`notifications.py`): every terminal workflow
   run (error text included) + every dedup key, and every
   automation + two distinct-id scans, came into Python.
   Bench (3,000 runs, no-op): **108.7 ms / 8 queries → 9.9 ms /
   4 queries**. Anti-joins in SQL (`NOT EXISTS` on the unique
   dedup_key; automation notification/run existence), only
   missing rows return, error `substr`-capped at the 500 chars
   the body uses, count queries keep `skipped` exact. Backfill
   bodies/counts identical, second run a no-op (tested).
2. **Ledger mining parsed every detail_json** (`ledger_routes.py`):
   `decision_out` over full entities to read
   gate/confidence/acted/outcome (calibration already light).
   Bench (3,000 decisions × 2 KB detail): **276.7 ms → 14.0 ms**.
   Light columns; proposals identical.
3. **Undo list hauled payload snapshots** (`undo_journal.py`):
   full entities for a list whose shape excludes payloads
   (deleted-chat messages ride in `payload_json`). Bench
   (200 × 50 KB payloads, limit 50): **12.7 ms → 7.7 ms**.
   Light columns, output identical, statement-capture pinned.
4. **Team roster export hauled system_prompts**
   (`agent_templates_routes.py`): full agents to carry id+name.
   Bench (200 agents × 50 KB prompt): **32.6 ms → 2.8 ms**.
5. **Poster resolver hauled extracted_text + loop stats**
   (`posters_routes.py`): full `UploadedFile` rows for
   id/filename/stored_path/extension; `_original_path`
   resolve/stat per layer on the event loop. Light columns;
   path checks join the threadpool read pass. Errors/order
   unchanged.
6. **Learnings file IO on the event loop** (`learnings_routes.py`,
   `chat_stream_routes.py`, `code_agent.py`, `enforced_loop.py`,
   `learnings.py`): every route read/parsed all learning files
   synchronously; the concise-style chat strip did it twice per
   turn (~22 ms for 300 files); `list_overrides` re-read every
   override file a second time. All lib calls hop threads, chat
   does one scan filtered project-first/personal-fallback
   (order preserved), override fields carried from the first
   read. Also removed a local `import asyncio` in `run_agent`
   that shadowed the module import scope-wide (the thread hops
   exposed it as swallowed "injection failed" warnings; the
   learnings neighbour caught it).
7. **Large base64 encodes on the loop**
   (`typed_decisions_routes.py`, `voice_routes.py`):
   photo-vs-record decoded in threads but re-encoded 2 × 10 MB
   inline (**~83 ms** measured); voice-ask audio encode inline.
   Large encodes hop threads (the /image/describe FIX17 shape).
8. **Auth hydrated the session entity per request** (`auth.py`):
   `select(AuthSession, User)` discarded the session every time.
   User-only select; PAT/device branches unchanged. Two
   `test_auth.py` fakes updated to the scalar shape (assertions
   unchanged).

Also repaired `test_scheduled_notifications.py`
backfill test: it created a chat automation with no message,
which current validation refuses — it never reached reconcile.
It now passes a message and exercises the backfill.

## Verification

- `tests/test_fix29_backend.py`: **8 passed** (isolated,
  `--cached-embeddings --scratch-dir /dev/shm/s29b`).
- Neighbours isolated, in batches (parallel workers filled
  `/dev/shm` repeatedly — `database or disk is full` in fixture
  setup, not in touched code): learnings + agent-templates
  **32 passed**; scheduled-notifications **7 passed**;
  undo + ledgers **14 passed**; poster + concise **40 passed**;
  voice + fix29 **41 passed**; typed-decisions + auth +
  enforced-loop **150 passed / 4 failed** in one contended run
  (2 auth fakes since repaired and re-verified in the
  GetCurrentUser class run, 2 enforced-loop disk-full).
  `test_p3_37_ecc_enforced_loop.py` remember tests still could
  not complete cleanly: every failure was `Errno 28` writing
  learnings/DB on `/dev/shm` under parallel round-29 workers —
  seam should re-run that file when `/dev/shm` is quiet.
- Ruff clean on the new test file; touched modules carry
  pre-existing findings, unchanged in kind.

## Honest remaining

- Owner laptop/phone retest pending after a push he instructs;
  rounds 9–29 local only. No zero-defect claim.
- Cold local-model first reply still seconds-scale; composer
  breadth unchanged (UI workers).
- Crew run list still returns full `to_dict` (workers/diffs) —
  that is its shown contract, not dropped without a UI change.
- Config-object lists (projects, agents, workflows, automations)
  stay unbounded by design; per-row payloads are shown fields.
- 4 Partials stay Partial; wake word not shipped.
