# P33-PERF-STRESS — lazy slice 9, truncated-JSON blobs (Phase 33)

Branch `p33-perf`, base `97e3c65b` (Phase 32 COMPLETE). Counts
unchanged: 729 / 4 / 0. Language held, flagged decisions untouched,
no push/packaging/merge. No route/tool/table/Alembic/frontend change
(first-load untouched). Shared throttled VM; CPU figures are
interleaved A/B medians, byte and count figures exact.

## 1. Cold start: lazy registration extended to 94 modules

**4 more modules (37 routes: 23 shared + 14 protocol)** —
preferences (11), files (10), gateway_v1 (2 shared + 7 gateway +
3 Ollama + 2 Gemini), agent_mcp (2 MCP). Totals: **94 modules /
1,169 routes lazy, eager shared routes at import 170 → 147, eager
public 2 and skills router 18 unchanged.**

Their recorded eager reasons were re-checked rather than assumed:

- **preferences** was kept eager for "profile at startup". No
  startup caller fetches `GET /user/profile` — it is a settings
  section; the module's other routes (ghost completion, auto-title,
  retrieval tuning, personalization, data export/import) are all
  on-demand. Prefixes stay specific, with a new exact-only `$`
  prefix for `user/profile` so the avatar image
  (`/user/profile/avatar`, chat_perfection) and `/user/settings`
  never load it.
- **files**: eager chats imported `read_file_preview`. That helper
  and `_load_visible_upload` moved verbatim to the light
  `backend/file_preview.py` (Q3/P32 precedent); chats imports from
  there and `files_routes` re-exports both names (identity pinned).
  `upload_file` resolves through `backend.api.__getattr__`.
- **gateway_v1 + agent_mcp** were kept eager as "own routers in
  main". The router objects — and `GeminiError`, whose exception
  handler main registers at startup — now live in the light
  `backend/protocol_routers.py`; main mounts the empty routers at
  startup and handlers register on first protocol request (or
  background preload / OpenAPI). Prefixes are app-root-pinned
  (leading `/`): a bare `v1` prefix would match the `/api/v1/*`
  alias tail and load the gateway on ordinary versioned API
  traffic — caught by the first-hit test, pinned. Exact `$`
  prefixes keep `/api/chat/stream` (chat core) from loading the
  Ollama gateway. The budgets tables (`account_budgets`,
  `usage_ledger`), previously registered only via gateway_v1, are
  now eager-imported by `backend.api`: metadata holds **184
  tables at import**, pinned in a fresh subprocess, table set
  identical to base.

Kept eager, reasons re-verified: fit + run_memory (literals that
eager `/models/{provider}` / `/runs/{run_id}` would shadow;
moving the shadowers too still shadows when the bare collection
loads first), runs + media_jobs (live polling / eager helper
importer in `tools.builtin`), notifications (badge fetch on
load), providers/models/features/settings (startup fetches),
chats/projects/chat-stream/media (first-paint core or eager
helper importers).

- **Measured** (7 interleaved pairs, order alternated, import
  `backend.main` CPU; A = the four modules pre-imported before
  `backend.main`, B = lazy; same tree both ways): A 2.291/2.207/
  2.244/2.287/2.330/2.109/2.200 s vs B 2.159/2.248/2.215/2.227/
  2.215/2.316/2.125 s — **median 2.244 → 2.215 s (−0.029 s,
  −1.3%)**, B lower in 5 of 7 pairs; **peak RSS median
  114.4 → 112.9 MB (−1.5 MB)**, B lower in 7 of 7. Honestly
  small: these modules' domain dependencies are mostly eager
  already, so only route registration defers. The saving is
  startup-to-ready; total registration CPU moves to the
  background preload thread and is not claimed saved.
- **Identity**: OpenAPI canonical (sorted-key, compact) JSON is
  **byte-identical to base** (2,334 paths, 2,305,138 bytes,
  sha256 `f42c4c2245bbef0d98d6e3d0bd441f1e4b0aa696701ca278d531b42c93e00ce0`
  both ways). Route set identical (1,260 shared + 17 public +
  45 skills + 7 gateway + 3 Ollama + 2 Gemini + 2 MCP; eager kill
  switch verified in a fresh subprocess). No shadowing on any
  router in mount order, either lazy order (1,342 served routes).
  First-hit real requests in a fresh subprocess: core traffic
  loads none of the four; files/preferences/gateway/MCP first
  hits reach the real handlers (401s, gateway OpenAI-shape and
  Gemini-shape error bodies preserved).

## 2. Stress: persisted JSON sliced into invalid JSON

The settings-writer family (P32) is now fully locked — every
`settings_json` writer was re-audited. The sibling family found
instead: persisted `*_json` columns that capped size by slicing
the serialised string (`json.dumps(steps)[:50000]`). Past the cap
the stored value is invalid JSON; tolerant readers degrade to
`[]`/`{}`, so the whole record silently vanished on the next
read and append writers restarted from empty:

- **Run steps** (runs_routes ×5, run_history checkpoint/finish,
  crew, team_pipeline): a run past 50k of steps lost its entire
  step history on read.
- **Document checkpoint** (durable_tasks): 200 sections × 2,000
  chars always blew the 50k payload cap — progress loaded back
  as `{}` and the next save overwrote the original task payload.
- **Conversation checkpoint** (durable_conversations): past
  500k the checkpoint loaded as `[]` — resume lost the whole
  transcript, system prompt included.
- **Tool-call journal result** (run_guardrails): the 2,000-char
  preview was invalid JSON, so exactly-once replay fell through
  to "result unknown, refusing to re-execute".
- **Durable-task enqueue**: an oversized payload was sliced and
  the task silently ran with `{}` input.

Fix: `backend.jsonutil.dumps_bounded_list` /
`dumps_bounded_value` keep the same caps but always store valid
JSON — newest list items kept (first item pinnable for the
system prompt), long strings shortened before anything
structural is dropped. An oversized enqueue payload is refused
with an honest `ValueError` (route maps it to 422) instead of
queueing a task whose input is already lost. A text pin keeps
`json.dumps(...)[:cap]` assignments to these columns from
returning. Non-persisted slices (prompt previews, trace text)
were checked and left alone.

## Evidence

- New `tests/test_p33_perf_stress.py` 14 tests: lazy set 94 +
  prefix coverage on every mount, core-traffic exclusion
  (including `/api/v1/*` alias and `/api/chat/stream`), cross-
  router no-shadow in mount order list + reversed (1,342
  served), OpenAPI 2,334 paths + 184 tables, fresh-subprocess
  first-hit + light-module identity, lazy re-export, eager kill
  switch, concurrent first-hit exactly-once, bounded list/value
  units, document/conversation checkpoint round-trips past the
  caps, oversized-payload refusal, journal replay, slicing pin.
- P28–P32/Q3 pins updated with reasons: lazy totals 90 → 94
  modules, shared lazy routes 1,090 → 1,113, eager 169 → 146
  with methods (147 routes); gateway/info|aliases and
  retrieval-tuning left the core-traffic lists.
- Neighbours isolated (`--scratch-dir /dev/shm/p33perf`): new +
  P27–P32 perf + Q3 **94 passed, 2 failed** — both this batch's
  own pin updates (P27 prefix coverage needed the protocol-router
  shapes, P32 fresh-import eager count), fixed; then new + P27 +
  P32 + gateway/agent-MCP/preferences/files/durable/guardrails
  **203 passed**; docs-drift/route-hints/jsonutil/backend-quality/
  runs/run-board **55 passed, 1 failed** — the Phase-32-close
  shape pin, fixed by keeping the milestone shape pointers at
  Phase 32 close (dated P33 clause only in the perf paragraph);
  docs-drift re-run **3 passed**.
- Ruff: new files clean; touched backend set lazy_routes 0→0,
  api.py 15→13, main.py 8→8, files_routes 32→31,
  gateway_v1 8→8, agent_mcp 13→13, chats 84→84, runs 33→33,
  durable_tasks_routes 0→0, run_history 1→1, crew 0→0,
  team_pipeline 0→0, durable_tasks 0→0, durable_conversations
  0→0, run_guardrails 40→40 (concise finding counts, base via
  stdin-filename).
- Arch gate `count_docs_numbers.py --check-arch` exit 0
  (111 route modules, 184 tables, 1,329 endpoint rows).

## Honest leftovers

- No browser probe (subagent has no live browser): first-hit is
  pinned by fresh-subprocess TestClient requests; real-browser
  clicks into files/settings and external gateway/MCP clients
  are for the milestone tabs/smoke run.
- The CPU saving this slice is small (−1.3% median, 5/7 pairs);
  the remaining 147 eager shared routes are first-paint core or
  shadow/polling/helper-bound as recorded above. Total
  registration CPU is deferred to the background thread, not
  eliminated.
- Bounded dumps keep the newest steps: a very long run's oldest
  steps still age out of the 50k record (now validly, instead of
  the whole history vanishing). Raising the cap is a product
  call, not made here.
- Existing rows already holding sliced invalid JSON stay as they
  are; readers degrade as before and the next bounded write
  heals the row.
