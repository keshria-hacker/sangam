# FIX16-SPEED — speed / performance / memory (fix round 16)

Base `3f3d8060` (729/4/0), branch `fix16-speed`, worktree
`~/workspace/sangam-fix16-speed`. No new features, no push/ZIP,
phases stopped. Owner speed is fast and mobile is okay — both
protected: no frontend change this round, first load unchanged at
**452,471 B gz** (budget 455,000; 47 files, pinned in tests).

Measurements are SQL-counter / timing / seeded-DB probes on the
throttled VM (scratch `/dev/shm/sangam-fix16-speed`), relative —
not laptop claims. Cold local-model first reply stays
seconds-scale, honestly unchanged (see Remaining).

## Groups fixed (9 tests in `tests/test_fix16_speed.py`)

1. **Startup light table modules** (`agent_approval_models.py`,
   `security_models.py` new; `hooks.py`, `security_guardrails.py`,
   `api.py`, `database.py`, `main.py`, `migrations/env.py`)
   - `backend.hooks` + `backend.security_guardrails` were compiled
     at every startup only to register 6 tables
     (`security_guardrails` ~35–62 ms self time in importtime;
     full `backend.main` import ~3.17 s cumulative here).
   - The 6 table classes moved verbatim to light modules; heavy
     modules re-export the identical classes (identity pinned).
     Registration lists point at the light modules.
   - After: fresh `import backend.main` has neither heavy module
     in `sys.modules`, still 188 tables incl. `agent_approvals`
     and all `security_*`. Full-import wall time here is too noisy
     to claim a precise saving; module-absence is the pin.

2. **Agent name allocation N+1 + infinite loop**
   (`agents_routes.py`)
   - Import/duplicate allocation queried one FULL `CustomAgent`
     row (system_prompt included) per suffix tried: 51 queries at
     50 copies. A 100-char base truncated the suffix away, so the
     candidate equalled the taken base and the loop never ended.
   - One name-only LIKE-prefix query (escaped), suffix preserved
     by truncating the base to fit. Historical names byte-identical
     below the cap (`Name (2)`, `Bot copy 3`); other accounts'
     names never block. Pinned: exactly 1 SQL, no `system_prompt`.

3. **Knowledge graph light columns + structure off loop**
   (`knowledge_routes.py`)
   - Graph loaded full `UserFile` rows (100 × `extracted_text`)
     and full `Chat` rows (50 × summary/memory columns) for
     display fields; `structure_out` ran on the loop per file
     (~24 ms per 10 × ~547 KB files here, route allows 100).
   - Display columns only; `extracted_text` selected only when
     `include_structure=True`; structure extraction threadpooled.
     Pinned via SQL capture.

4. **Artifact validation off loop + duplicate type query**
   (`artifacts_routes.py`)
   - Sheet/deck/poster/figure/react validation ran on the loop;
     content rides the 40 MiB large tier. 15,000-cell workbook
     parse measured ~38 ms CPU. Update queried `Artifact.type`
     twice (sheet check, then poster/slides + 404).
   - One `_validate_artifact_content` helper; content >64 KiB
     validates in threadpool, small stays inline. Update reads
     type once. Same 422 details, poster canonicalisation, 404
     shape preserved (validation set per create/update unchanged).

5. **Base64 decode off loop** (`skills_v2_routes.py`,
   `chat_media.py`, `chat_stream_routes.py`)
   - Document-edit decoded on the loop (~6 MiB document at the
     8 MiB body tier, ~16 ms) while the edit already threaded:
     decode + edit now one thread hop, same 422/400 mapping.
   - Generated media decoded up to 8 MiB on the loop at
     MEDIA_END (~34 ms): new `observe_async` threadpools large
     payloads (>256 KiB encoded), small stay inline; budget /
     count / ordering semantics identical, sync `observe` kept.

6. **Indexes + Alembic mirror** (`models.py`,
   `agent_approval_models.py`,
   `migrations/versions/f16spd1a2b3c4_speed_indexes.py`,
   revises `f7sec1a2b3c4`)
   - Seeded 20,000-row probes: approvals pending
     `SCAN ~1.18 ms/query → SEARCH ~0.02`
     (`ix_agent_approvals_status_run (status, run_id)`);
     project_files by file `SCAN ~0.99 → SEARCH ~0.01`
     (`ix_project_files_file_id`); uploaded_files owner list
     `SCAN ~64 → multi-index OR ~24`
     (`ix_uploaded_files_owner_created (owner_id, created_at, id)`
     — the table had no index at all). Reverse
     `ix_project_documents_artifact_id` added on the same
     PK-is-project-first reasoning.
   - Existing DBs pick the indexes up via the create_all
     missing-index check; Alembic revision mirrors metadata
     exactly (chain test green).

7. **Bounded registries** (`session_affinity.py`,
   `browser_agent.py`, `motion_explainer.py`, `auto_routing.py`)
   - Session leases uncapped and `_prune` full-scanned on every
     get/set/acquire: 5,000 leases → `get_pin` ~0.5 ms/call of
     scanning. Prune is now prefix-only (uniform TTL, insertion
     order = expiry order; pin refresh re-inserts at the tail);
     leases cap 1,024 and refuse rather than evict a live lease
     (exclusivity preserved).
   - Browser registries (live/cancel/pause/paused/secrets/
     reviews) were unbounded by run id; an abandoned paused
     session kept its secret vault entry for the process life.
     All cap 512, oldest evicted; paused/secrets evict as a pair
     (no secret without its session); expired reviews also prune
     on store.
   - Motion detect cache cap 32 by interpreter path (expired
     pruned on insert); combo state cap 256 and per-combo usage
     map cap 256 (combo names are user-supplied).

## Verified, no change (hunt results)

- Polls: background turns 3 s / telling 60 s / settings sync 30 s
  / approvals 60 s all have hidden-tab + in-flight guards and
  ETag/304; conditional JSON serializes once. No poll waste found
  worth a behaviour risk.
- Cold local model: keep-alive 30 m, preload single-flight with
  cooldown, `/api/show` cached/bounded, tiny-model plain-chat
  shortcut already present. A preload-context-tier mismatch
  (preload 4096 vs first real chat possibly needing more) is a
  hypothesis only — prompt size not conclusively measured and
  raising the tier costs KV memory on a weak laptop. Not changed;
  cold first reply remains seconds-scale.
- First load: CSS + chat JS dominate (95,450 + 76,396 B gz of
  452,471); no safe lazy cut without UI behaviour risk in a
  parallel-UI round. Pin protected instead.

## Tests

Isolated runner (`--cached-embeddings`, scratch
`/dev/shm/sangam-fix16-speed`):

- `test_fix16_speed.py` (9) + `test_fix15_speed.py` +
  `test_fix6_speed.py` + `test_alembic_chain.py` +
  `test_foundation_media.py`: **44 passed**.
- Neighbours `test_agents`, `test_deep_knowledge`,
  `test_document_artifact_capability`, `test_p3_52_agent_skills`,
  `test_p10_sheet`, `test_p10_poster_design`, `test_p10_slides`,
  `test_req_laws_agent_approval`,
  `test_sg0650_sg0657_browser_review_confirm`,
  `test_sg0655_browser_pause`, `test_sg0655_browser_cancel`:
  **158 passed, 1 failed** —
  `test_p10_slides::test_pptx_export_is_positioned_with_notes_and_image`
  (PPTX picture shape missing; `document_export` untouched by
  this batch, recorded honestly, not claimed pre-existing
  without a base rerun).
- Full suite not run; seam/coordinator owns reconciliation.

## Honest remaining

- Cold local-model first reply still seconds-scale; preload tier
  hypothesis unproven (above).
- Files-list sort still uses a temp B-tree (normalized
  `sort_stamp` expression + OR visible scope); owner index helps
  owner-scoped reads, does not fully solve list ordering.
- Startup saving is module-absence/self-cost based; no precise
  wall-clock claim on this VM, and none for the owner's laptop.
- Browser registry eviction at 512 is a bounded-memory tradeoff
  for abandoned runs, far above single-user concurrency.
- Owner laptop/phone retest is the real proof; nothing here is
  claimed fixed/perfect for him. No merge, no push.
