# FIX30-B — backend reliability/security (worker B)

Base `cdb3ad0f` (fix29 seam), branch `fix30-b`, worktree
`sangam-fix30-b`. Phases stopped, no new features, no push/ZIP.
7 defect groups fixed, regression tests in
`tests/test_fix30_backend.py` (11 tests; 9 failed pre-fix, the
cache-race and overlap-semantics pins were then made
deterministic/kept as guards).

## Groups

1. **Orphan approval decidable by any account**
   (`run_guardrails_routes.py`, `code_agent.py`): a durable
   `AgentApproval` with no `run_id` is unattributable — the
   pending list never shows it and always/answer 404 it — but
   `/approvals/{id}/decide` let any signed-in account transition
   it, even while the live gate belonged to another account.
   Now decidable only while its live gate is owned by the
   caller (`approval_gate_owner` peek). `DecideIn`
   reason/edited_instruction bounded (stored verbatim / rides
   as stage direction; both were body-cap sized).
2. **Code-graph payload cache lock eviction race**
   (`code_graph_routes.py`): eviction deleted single-flight
   locks with queued waiters (the artifact-kv/settings copies
   check `_waiters`; this one did not) — a holder releasing
   wakes the waiter while `locked()` reads False, so a second
   lock for the same key could compute concurrently. Cache
   byte accounting also double-counted an overwritten entry.
3. **Agent-runtime in-memory bounds** (`agent_runtime/loop.py`,
   `agent_runtime_routes.py`): SteeringQueue capped count
   (100) not size (100 × 8 MiB per queue); abort reason
   unbounded; `BranchStore.resume` prepended the whole parent
   summary each resume (grew ~2k/resume unbounded);
   `compact()` retained 200 file names of unbounded length
   × 256 branches. Caps: steer 8000, abort reason 500, parent
   excerpt 1500 / summary 4000, names 512. BranchStore gained
   a lock (save/resume/list across threads). Route payload
   fields bounded to match.
4. **Email sync/search limit 500s** (`email_routes.py`):
   raw-dict `int()` caught only ValueError — list/dict limit
   (TypeError) or `1e999` (OverflowError) 500'd. One
   `_limit_or_422` helper; bool refused; range clamp unchanged.
5. **Media pipeline validation** (`media_pipeline/stages.py`):
   nested `budget_cap_usd` accepted inf/nan/bool (top-level is
   finite-checked; nested was not — inf cap never fires and
   persists as invalid JSON), `max_revisions` accepted bool,
   stage `input` non-dict / `n` / `seed` bad shapes crashed
   the worker job instead of a create-time 422. `CostRecord`
   ignores non-finite engine-reported costs (unknown stays
   unknown).
6. **Huge list offsets 500'd** (11 route files): `offset=10**23`
   overflowed SQLite INTEGER binding on every list route not
   going through `PaginationParams` (clamps 100M since FIX3) —
   quick-notes, email messages/drafts, crew runs, goals/tasks
   (`_page` now returns the clamped offset), life, research
   jobs, notes, project tasks, files, memory (also fed recall
   `top_k`), calendar search. Clamped the same way; negative
   still 422 where it was.
7. **Polish apply quadratic + corruption** (`writing_polish.py`,
   `writing_routes.py`): O(n²) overlap scan + O(n × text)
   rebuild on an unbounded accepted list; a zero-length
   insertion sharing a replacement's offset corrupted text
   order-dependently (insertion eaten, span tail left).
   Selection is now O(n log n) with identical greedy semantics
   (later offset wins; insertion strictly inside a span blocks
   it; insertions never blocked), one forward build, insertion
   lands before the replacement either order. Decision fields
   bounded in the schema.

## Verification (isolated runner, `--cached-embeddings`,
scratch `/dev/shm/s30b`)

- `tests/test_fix30_backend.py`: 11 passed.
- Related: fix30 + run-guardrails + approval laws + batch10 +
  batch11 + writing-polish + email + code-graph off-loop:
  195 passed.
- Related: p19 everyday + life + calendar + crew + files
  surfaces + notes + memory research + media jobs: 63 passed.

## Honest remaining

- No-run approval rows whose live gate is gone (restart) are
  now undecidable by design (unattributable, same as the
  pending list); they expire with the existing timeout path,
  not via decide.
- Steering cap 8000 may refuse a legitimately longer steer;
  it answers a plain 422 naming the cap.
- Full suite / smoke not run by this worker (seam's job);
  targeted related suites only, listed above.
