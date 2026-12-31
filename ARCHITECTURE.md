# Sangam — Architecture

**Updated 2026-12-26** (counts re-measured). This is a
current-state document, not a history, for `development`.
Programme state: [CURRENT_STATE.md](docs/planning/CURRENT_STATE.md),
[CHANGELOG.md](CHANGELOG.md) and
[docs/planning/HANDOVER.md](docs/planning/HANDOVER.md). If this
document and CURRENT_STATE.md disagree about programme state,
CURRENT_STATE.md wins.

Sangam is **not claimed perfect**. The owner's Windows laptop and
phone retest is the real proof, and several live legs (real Windows
GUI, real providers, real mailbox) remain unproven — see §10 and
[SECURITY.md](SECURITY.md). Every count below is dated 2026-12-26 unless it says otherwise,
and states what was counted, so it can be re-measured with
`python scripts/count_docs_numbers.py`.

## Contents

1. [What Sangam is](#1-what-sangam-is)
2. [The three run modes](#2-the-three-run-modes)
3. [Backend](#3-backend)
4. [Frontend](#4-frontend-architecture)
5. [Data](#5-data)
6. [Chat and provider flow](#6-chat-and-provider-flow)
7. [Agent and tool flow](#7-agent-and-tool-flow)
8. [Desktop app](#8-desktop-app)
9. [Configuration, environment and ports](#9-configuration-environment-and-ports)
10. [Testing and gates](#10-testing-and-gates)
11. [Feature architecture map](#11-feature-architecture-map)
12. [Known limits](#12-known-limits)
13. [Reference appendix](#13-reference-appendix)

---

## Data Flow Diagram

```text
┌─────────────────────────────────────────────────────────┐
│ FRONTEND   Browser workspace, chat and tools             │
└──────────────────────────┬──────────────────────────────┘
                 HTTP requests and streamed replies
┌──────────────────────────┴──────────────────────────────┐
│ BACKEND    FastAPI authentication and owner checks      │
│            Chat, retrieval and tool execution            │
└──────────────┬───────────────────────────────┬──────────┘
        Local data and files          Selected model provider
```

## 1. What Sangam is

Sangam is a local-first, all-in-one AI workspace for **one person**.
Chat, agents, code, research, documents, design, voice, images,
calendar, email drafts and automations live in one interface, on
the owner's own computer. It works with a local model, with the
owner's own provider keys, or with no model at all — the non-AI
tools stay fully useful without one.

Design commitments that shape the architecture:

- **Install only Sangam, use everything.** One program, one data
  folder, no required external services. Optional integrations
  (provider APIs, a mailbox, a phone) are owner-configured.
- **Single owner.** Accounts are local and owner-scoped. There is
  no multi-tenant role system, no admin role, no team model as a
  target. A paired phone is a scoped device, not a second owner
  (see [SECURITY.md](SECURITY.md)).
- **Visible work.** Chat shows real activity steps while a reply
  streams; agent actions happen visibly inside Sangam, with undo
  where the action supports it. No fake reasoning is presented.
- **Safety by effect.** What an action *does* — delete, publish,
  spend, send — decides whether approval is required, on every
  path including restore, undo, resume and replay (§7).
- **Never lose the prompt.** A failed send keeps the typed draft;
  it is cleared only on success.

### 1.1 Stack

| Layer | Technology | Notes |
|---|---|---|
| Language | Python `>=3.11,<3.15` | Pinned in `pyproject.toml` |
| Backend | FastAPI + Uvicorn | Async ASGI app built by `backend.main.create_app()` |
| Validation / settings | Pydantic 2, pydantic-settings | Typed request models; settings from `.env` |
| Database | SQLAlchemy 2 (async) + aiosqlite, SQLite | One local database file; see §5 |
| Migrations | Alembic | 79 revisions, single head `d81c96bfd281` (2026-12-29) |
| Model access | LiteLLM + httpx | One routing layer over cloud providers and local runtimes (§6) |
| Knowledge search | Chroma (embedded) | Local vector store; no external service |
| Document stack | pypdf, python-docx, openpyxl, pandas, python-pptx, Pillow, OCR helpers | Read/write office formats, PDF text, images |
| Browser automation | Playwright (headless Chromium) | Server-side render checks and browser tasks; needs its Chromium binary |
| Frontend | JavaScript with selected TypeScript modules | Committed ES modules served as-is, §4 |
| Vendored libraries | Pinned copies under `frontend/js/vendor/` | Markdown, highlighting, maths, diagrams, sanitising, QR — no CDN at runtime |
| Offline shell | PWA manifest + service worker | `frontend/manifest.json`, `frontend/sw.js` |
| Desktop shell | pywebview (`desktop/shell.py`) + PyInstaller | Native window; WebView2 on Windows; §8 |
| Secrets at rest | Fernet (`cryptography`) | Provider keys encrypted with `MASTER_KEY`; see SECURITY.md |

Exact dependency pins live in `requirements.txt` (backend) and
`desktop/requirements-desktop.txt` (desktop shell). They are the
source of truth; this table names the shape, not the versions.

### 1.2 Directory map

```text
start.py                  source launcher (browser mode, §2.1)
start.bat / start.sh      Windows / POSIX launch wrappers
desktop/                  desktop shell, build + install scripts (§8)
mainfiles/
  backend/                FastAPI backend (package: backend)
    api.py                facade re-exporting route handlers (§3.2)
    api_routes/           111 route modules (§3.4)
    main.py               app factory, middleware, startup workers
    migrations/           Alembic environment + 79 revisions
    providers/            model provider layer (§6)
    agent_runtime/        agent loop and tool execution (§7)
    tools/                built-in agent tools
    middleware/           body limit, gzip, request id
  frontend/               vanilla-JS app (§4)
    index.html            single page shell
    js/                   208 JS files (2026-12-30, see §4.1)
    css/  assets/         styles, fonts, artwork
    sw.js  manifest.json  service worker + PWA manifest
  cli.py                  command-line client
  acp_server.py           agent-client-protocol server entry
  lsp_server.py           language-server entry for the code tools
tests/                    1,642 test files (count_docs_numbers, 2026-12-26)
scripts/                  verification and counting scripts (§10)
docs/                     guides and maps; docs/planning/ is state
```

---

## 2. The three run modes

The same backend and frontend serve all three modes. What changes
is who starts the backend, which address it binds, and where the
data home is (§5.3).

### 2.1 Browser mode (source)

```bash
python start.py        # Windows: double-click start.bat
```

`start.py` prepares the environment, starts the backend, serves
the frontend, and opens the browser when Sangam is ready.

| Service | Address |
|---|---|
| App (frontend) | `http://127.0.0.1:5500` |
| Backend API | `http://127.0.0.1:8001` |
| API docs | `http://127.0.0.1:8001/docs` (loopback only) |

The frontend on 5500 calls the API on 8001 cross-origin (CORS is
configured for exactly these loopback origins by default). The
backend can also serve the frontend itself same-origin on 8001 —
that dual serving is what the desktop and phone modes use (§4.4).

If Sangam is already running, launching again does not restart it
or end a chat. If a *foreign* program holds a port, Sangam says so
plainly instead of killing it.

Data home in this mode: `mainfiles/history/sangam.db` plus the
sibling stores under `mainfiles/`.

### 2.2 Desktop mode (Windows app)

`desktop\build-desktop.bat` builds `dist\Sangam\Sangam.exe` with
PyInstaller. Double-clicking it opens Sangam in its own native
window (pywebview; WebView2 on Windows). **The browser does not
open, and there is no browser fallback** — if the native webview
is unavailable, Sangam shows a plain error instead of silently
opening a browser tab.

The shell starts the same backend on port 8001 (preferred, for
phone-QR parity) and points every user store at a `SangamData`
folder next to the executable, so data survives replacing the
program folder. Keep `SangamData` and `.env` when updating.

`desktop\install\install-sangam.bat` installs it like other apps:
Start-menu entry, desktop shortcut, uninstall entry, and Windows
Search finds "Sangam". Full detail: [desktop/README.md](desktop/README.md)
and §8 below.

Honest limit: PyInstaller does not cross-compile, so the `.exe`
is built on Windows. The frozen bundle logic is proved on Linux;
the Windows GUI itself is owner-retest territory (§10, §12).

### 2.3 LAN / phone mode

With phone linking turned on in **Settings → Devices**, the owner
scans a QR code with a phone on the same Wi-Fi and approves the
device. The backend then also answers on the LAN address, and the
phone gets the same frontend same-origin from port 8001.

LAN access is **off by default and fail-closed**: non-loopback
requests are refused until the owner enables it, and the paired
phone receives a scoped device session — it is not the owner
session and cannot mint credentials or widen its own scope
(SECURITY.md). Turning phone linking on the first time needs one
restart. QR pairing itself works on a real phone (first success
2026-12-16); mobile quality is still being perfected, not claimed
finished.

LAN mode changes only the bind address. The data home is the same
as whichever mode started the backend (§5.3 reconciles the two
known layouts so switching modes never shows a silent empty
Sangam).

---

## 3. Backend

### 3.1 Shape

The backend is one FastAPI application
(`mainfiles/backend/main.py`, `create_app()`), organised as:

- **Route modules** — HTTP surface, split by resource (§3.4).
- **Domain modules** — the logic behind the routes (chat,
  automations, knowledge, media, security, …), importable without
  the web layer.
- **Models** — SQLAlchemy tables, defined across `models.py` and
  per-domain `*_models.py` modules (§5.1).
- **Cross-cutting kernels** — the effect/approval kernel
  (`effect_kernel.py`), permission policy
  (`permission_policy.py`), data-home resolver (`data_home.py`),
  restore quarantine (`restore_quarantine.py`). These are small,
  dependency-light modules every surface can consult without
  import cycles (§7).

### 3.2 The `api.py` facade and lazy routes

Route handlers live in `mainfiles/backend/api_routes/` —
**111 modules** on 2026-12-25 (every `*.py` in that folder except
`__init__.py`; four are helpers with no routes of their own).
`backend/api.py` is a facade: it imports the route modules and
re-exports every handler, so `backend.main` mounts routers from
one stable import surface and tests can patch `backend.api.*`.
Where handler names collide across modules, the historical
unqualified binding is preserved and shadowed handlers are also
exposed under qualified aliases. Route registration itself is by
decorator side effect and is unaffected by the aliasing.

Most route modules are **lazy**: they are not imported at startup.
A lazy-route middleware loads a module on the first request to its
prefix, which keeps cold start fast on a weak laptop. Two rules
keep this safe:

- The lazy loader sits **innermost** in the middleware stack, so
  host validation, the LAN gate, rate limiting and CSRF all run
  before an unauthenticated request can trigger a module import.
- Domain modules that define tables are imported eagerly even when
  their routes are lazy, so table creation and migrations always
  see the full 192-table metadata (§5.1).

`SANGAM_LAZY_ROUTES=0` forces eager loading (used by route audits
and some tests).

### 3.3 Middleware order

Middleware is pure ASGI (no `BaseHTTPMiddleware`). In request
order, outermost first:

| # | Middleware | Job |
|---|---|---|
| 1 | Host validation | Refuses DNS-rebinding / unknown public hostnames before anything else; loopback, LAN and private-network shapes pass, custom public hostnames only when the operator named them |
| 2 | CSRF | Double-submit cookie check on state-changing cookie-authenticated requests (SECURITY.md) |
| 3 | LAN gate | Fail-closed: non-loopback requests refused unless LAN/phone access is on (and TLS when required) |
| 4 | JSON gzip | Compresses JSON responses; server-sent events pass through byte-for-byte |
| 5 | CORS | The configured origins only (the 5500 frontend by default) |
| 6 | Rate limit | Per-client limits; in-memory by default, Redis-backed when configured |
| 7 | Security headers | CSP and companion headers on every response (SECURITY.md) |
| 8 | Request ID | Correlation id for logs and the error envelope |
| 9 | Request logging | Structured log line; the generic 500 envelope |
| 10 | Body limit | Request-body caps: ordinary routes, a recorded large tier (imports/chat/gateway/office), multipart uploads |
| 11 | Lazy routes | Loads the route module for this prefix, innermost (§3.2) |

Every HTTP error carries one pinned envelope (`detail` plus
`error.code` and a correlation id). Validation errors report only
location/type/message — never the submitted value. Storage
failures (disk full, read-only, locked database) get plain
recovery wording instead of a raw 500.

### 3.4 Router Mounting


```python
app.include_router(public_router, prefix=settings.API_PREFIX)                # /api/health
app.include_router(auth_router, prefix=settings.API_PREFIX)                  # /api/auth/*
app.include_router(api_router, prefix=settings.API_PREFIX, dependencies=[Depends(get_current_user)])  # /api/*
app.include_router(skills_router, prefix=settings.API_PREFIX, dependencies=[Depends(get_current_user)])  # /api/skills/*
```

- **Health** is public (`/api/health`)
- **Auth routes** are unprotected (registration/login/forgot-password)
- **API routes** require a valid bearer token via `get_current_user` dependency
- **Skills routes** also require authentication

**Route handlers** live in `api_routes/`, split by resource (mounted through the `api.py` facade):

**Completeness:** this table lists all 111 modules in `mainfiles/backend/api_routes/` — enforced by `scripts/count_docs_numbers.py --check-arch` (every module listed, every listed module exists). Four modules are helpers with no routes of their own (`chat_audio.py`, `chat_media.py`, `common.py`, `memory_access.py`). The skills routes live on the shared skills router (`mainfiles/backend/skills/api_skills.py`, mounted at `/api/skills` — list, categories, execute, chain, packs, checks, lock, config-audit, discover, provenance); `skills_v2_routes.py` registers its endpoints onto that same router.

| Module | Endpoints |
|--------|-----------|
| `agent_mcp_routes.py` | Per-agent MCP server (`POST /mcp/agents/{agent_id}` — outside `/api` by design, so no §13.2 row): MCP initialize + `tools/list` + `tools/call` over Streamable HTTP, tools gated by the agent's P3-21 TurnContract, calls journaled as `agent-mcp` runs (Phase 3 P3-33) |
| `agent_runtime_routes.py` | Agent runtime plans, contracts, compaction, branches (`/agent/runtime/*`) |
| `agent_templates_routes.py` | Agent persona templates + team templates + roster export/import (Phase 3 P3-13): curated template catalogue (`/agent-templates`, `/agent-templates/{slug}`, instantiate), ready-made team templates (`/team-templates`), portable JSON rosters (`/teams/export`, `/teams/import/dry-run`, `/teams/import` — import requires the dry-run preview token) |
| `agents_routes.py` | Custom agents CRUD (`/agents`) + run (`/agents/{id}/run` SSE) + per-assistant knowledge sources (`/agents/{id}/knowledge-sources`, SG-0720: caller-owned files/projects/notebooks only, excerpts prepended to the run's system prompt) |
| `analytics_routes.py` | Opt-in analytics (`/analytics/stats`, `/analytics/summary`, `/analytics/my-events`, `/analytics/chat-stream`) |
| `artifacts_routes.py` | Typed artifacts CRUD (`/artifacts`) + versions |
| `automations_routes.py` | Scheduled tasks (`/automations`) + scheduled briefings (SG-0724); Phase 7 P7-10 programmable automations: check-first (model only on change), expiry, weekday/weekend schedules, run history (`/automations/{id}/runs`) |
| `automation_integrations_routes.py` | Result-posting integrations (`/api/automation-integrations`): Slack / GitHub / webhook-out result posts for triggered runs, one attempt row per (integration, run), bounded retries (Phase 3 P3-29) |
| `chat_audio.py` | Helpers for the chat-stream audio route (WAV validation, custom APIRoute) — no routes of its own |
| `chat_media.py` | Helpers for generated tool images in chat (`generated_tool_image`, prune) — no routes of its own |
| `chat_share_routes.py` | Chat sharing (`/chats/{chat_id}/share`, `/privacy/chat-shares`) |
| `chat_stream_routes.py` | The streaming pipeline (`/chat/stream`) |
| `chats_routes.py` | Chat CRUD, user preferences, rolling summary, message feedback |
| `code_agent_routes.py` | Agent execution (`/agent/run` SSE, `/agent/approve`) + code agent (`/code-agent/*`) |
| `code_graph_routes.py` | Code-graph queries (`/code-graph/*`, `/knowledge/graph/check`) |
| `common.py` | SSE framing helpers, upload MIME validation, shared routers |
| `compare_routes.py` | Model compare (`/compare`, `/compare/stream`, `/compare/synthesize`, `/compare/review` — P35 exactly-once intent claim + global budget reservation, stored-result replay, blind mapping never stored) + Arena (`/arena/vote`, `/arena/leaderboard`) + analysis (`/compare/analyze`) |
| `prompt_ide_routes.py` | Prompt IDE workbench + LLMOps annotations (`/api/prompt-ide/runs`, `/api/prompt-ide/annotations`, `/api/prompt-ide/dataset`, `/api/prompts/{prompt_id}/versions` — Phase 3 P3-32) |
| `crew_routes.py` | Crew mode (Phase 3 P3-16): coordinator + workers in isolated git worktrees (`/crew/decompose`, `/crew/runs`, per-worker diff, review-notes, cancel) |
| `connectors_routes.py` | Connector platform (`/connectors`, search/items/actions/permissions/health/audit) |
| `data_analysis_routes.py` | Datasets + runs (`/data-analysis/*`) |
| `deep_routes.py` | Council/debate/hive/hooks/worktrees/personas/lessons (`/teams/council/*`, `/teams/debate/*`) |
| `durable_tasks_routes.py` | Durable task queue (`/durable-tasks/*`) — enqueue/claim/complete/fail/cancel/retry + document-progress checkpoints (Phase 3 P3-21) |
| `devices_routes.py` | LAN pairing + devices (`/devices/*`); Phase 7 P7-2b adds request-bound QR pairing (`POST /devices/pairing/request`, public, secret/code + host approval) and same-origin frontend serving via LanGate |
| `devqa_routes.py` | Dev & QA helpers (`/devqa/*`: node catalogue, workflow templates, spec checks, cassette replay) |
| `diagrams_routes.py` | Diagram catalogue/brands/import/lint (`/diagrams/*`) + IR import/export + type catalogue (`/diagrams/types`, `/diagrams/import-ir`, `/diagrams/export-svg`, `/diagrams/export-png`) (Phase 3 P3-10) |
| `posters_routes.py` | Design-by-hand poster export (`/posters/export-svg`, `/posters/export-png` — PNG/JPG at 1x/2x/3x); posters save/load as `poster` artifacts (Phase 10 P10-DESIGN, Phase 11 P11-DESIGN) |
| `document_capability_routes.py` | Document capabilities (`/documents/summarize`, extract-structured, compare, report, synthesize, segments) |
| `engineering_routes.py` | Engineering pipelines (`/engineering/*`) |
| `eval_routes.py` | Eval tasks + results (`/evals/*`; P36 run exactly-once intent claim + global budget reservation, stored-result replay scrubbed) |
| `extensions_routes.py` | Extensions (`/extensions`, enable/disable) |
| `failure_modes_routes.py` | Failure-mode skills (`/projects/{project_id}/grill|glossary|diagnose|handoff`) — grill interview, per-project glossary, diagnosing-bugs run mode, handoff doc (Phase 3 P3-54) |
| `features_routes.py` | Feature flags (`/features`, toggles) |
| `files_routes.py` | Document upload (validation → storage → extraction → RAG index) |
| `fit_routes.py` | Model Fit advisor (`/models/hardware`, catalogue, recommend, route, benchmark) + provider-model scoring (Phase 3 P3-19); Phase 7 P7-16 adds 10-engine local detection/linking, fit marks, HF quant inspect/download, llama.cpp lifecycle + local-files (`/models/hf/*`, `/models/llama-cpp/*`, `/models/local-files`) |
| `figures_routes.py` | Isometric explainer figures (`/figures/*`) — built-in examples + figure-model validation/audit (Phase 3 P3-23) |
| `gateway_routes.py` | Smart gateway (`/gateway/status`, config, sync) |
| `goals_routes.py` | Goals + tasks (`/goals`, `/tasks`) |
| `image_routes.py` | Image generation + analysis/edit (`/image/*`, incl. `/image/analyze`, `/image/edit`) + vision caption (`POST /image/caption`, Phase 3 P3-27) |
| `image_overlays_routes.py` | Annotated SVG overlays on images (`/images/{id}/grid`, `/images/{id}/overlays/*`) — grid-grounded strokes, stepwise sessions, re-render (Phase 3 P3-24) |
| `knowledge_routes.py` | Knowledge graph (`/knowledge/graph`, `/knowledge/search`, `/knowledge/retrieve`, `/knowledge/ingest-url`, crawl) |
| `learnings_routes.py` | Learnings library (Phase 3 P3-15): file-backed recorded decisions (`/learnings`, context, decision check, overrides) + code-graph blast radius (`/code-graph/blast-radius`) |
| `learn_routes.py` | Learning mode (`/learn/*`) |
| `media_jobs_routes.py` | Media jobs (`/media-jobs`, approve/cancel/retry) |
| `media_pipeline_routes.py` | Media pipeline: voice dub/chunked TTS/audiobook + diagram validate/verify/export (`/voice/dub`, `/voice/tts/chunked`, `/diagrams/*`) |
| `media_routes.py` | Media upload/serve/claim (`/media/*`) |
| `motion_routes.py` | Motion explainer studio (`/motion/engines`, `/motion/templates`) — engine status + scene templates (Phase 3 P3-41) |
| `memory_access.py` | Memory visibility helpers (`visible_memory_filters`, `require_visible_memory`) — no routes of its own |
| `memory_research_routes.py` | Memory observations (`/memory/observations*`) |
| `memory_routes.py` | Typed memory CRUD + export/import/claim/forget (`/memory`) |
| `memory_v2_routes.py` | Memory entities + transcripts (`/memory/entities*`, `/memory/transcripts`) |
| `models_routes.py` | Model catalogue (`/models`, `/models/{provider}`) |
| `notebooks_routes.py` | Notebooks + sources + timeline (`/notebooks/*`) + transform library (`/transform-library`, `/saved-transforms/{id}/run`, Phase 3 P3-28) |
| `notifications_routes.py` | Notifications inbox (`/notifications`, read/reconcile) |
| `output_validation_routes.py` | Output validation (`POST /output/validate`) |
| `permissions_routes.py` | Tool permissions (`/permissions/tools`) |
| `project_plan_routes.py` | Project plans (`/projects/{id}/plan`) |
| `projects_routes.py` | Projects (`/projects`) + live membership (`/projects/{id}/members`, SG-0732: viewer/editor roles, owner stays the single owner) + project tasks (`/projects/{id}/tasks`, SG-0093: owner-only create, members read; delete detaches tasks) |
| `prompts_routes.py` | Personal prompt library (`/prompts`, SG-0722: save/categorise/search/reuse, use_count) |
| `providers_routes.py` | Provider key CRUD, live model refresh, websearch, `/health`, provider status + auto-assign role defaults (`POST /settings/providers/{id}/auto-assign`, Phase 3 P3-28) |
| `quality_routes.py` | Quality checks (`/quality/preview`, check, humanize, report, lint, adhd-style) |
| `quality_loop_routes.py` | Agent quality loop (Phase 3 P3-63): capability graph, per-capability criteria, trace scoring, versioned eval datasets, compare-models, before/after measurements (`/quality-loop/*`) |
| `routing_routes.py` | Model routing (`/routing/evaluate`, presets, performance, select, multimodal) + quota-aware health + fallback-chain preview (`GET /routing/health`, `POST /routing/fallback-chain`, Phase 3 P3-26) |
| `run_guardrails_routes.py` | Run guardrails (Phase 3 P3-3): run budgets (`/run-budgets`), run triggers (`/run-triggers`), permission inbox (`/approvals/pending`, `/approvals/{id}/decide`), tool-call journal (`/runs/{run_id}/tool-journal`) |
| `run_memory_routes.py` | Run-memory (Phase 3 P3-64): run summaries (`/runs/{run_id}/summary`), successful approaches (`/runs/approaches`, `/runs/{run_id}/reuse-approach`), embedding-consistency guard (`/memory/embedding-consistency`, `/memory/embedding-reembed`) |
| `team_pipeline_routes.py` | Teams-first orchestration (Phase 3 P3-65): staged team pipeline (`/teams/pipeline`, `/teams/pipeline/{run_id}/verdicts`, `/teams/pipeline/{run_id}/goal`), goal artifacts (`/teams/pipeline/goals/*`), pre-flight danger scan (`/teams/pipeline/lookout`), skill-extraction proposals (`/teams/pipeline/skill-proposals/*`) |
| `gotify_routes.py` | Gotify push notifications (Phase 3 P3-66): opt-in channel config (`/notifications/gotify`), test action (`/notifications/gotify/test`), delivery log (`/notifications/gotify/deliveries`) |
| `hunt_campaign_routes.py` | Multi-agent pentest orchestration (Phase 3 P3-67): durable hunt campaigns (`/hunt-campaigns`, `/hunt-campaigns/{id}/advance`), persistent endpoint brain (`…/brain`), findings + batch triage (`…/findings`, `…/triage`), analytic chains (`…/chains`), dupcheck (`…/dupcheck`), learn (`…/learn`), report + render-check (`…/report`, `…/render-check`), binding dry-run plans (`…/dry-run-plans`, `…/dry-run-plans/{plan_id}/execute`), three-mode recall (`/memory/recall-with-mode`) |
| `typed_decisions_routes.py` | Typed decisions with calibrated abstention (Phase 3 P3-68): engines (`/decisions/engines`), decision list/ask (`/decisions`, `/decisions/ask`), photo-vs-record (`/decisions/photo-vs-record`), user verdict (`/decisions/{id}/confirm`), calibration report (`/decisions/calibration`) |
| `redteam_routes.py` | Red-team guardrail probing (Phase 3 P3-5): probe list (`/redteam/probes`), run corpus (`/redteam/run`) |
| `runs_routes.py` | Runs (`/runs`, `/runs/live`, live run board `GET …/runs/{run_id}/board`, pre-run estimate `POST /runs/estimate`) (Phase 3 P3-11) |
| `security_review_routes.py` | Defensive security review (Phase 3 P3-7): code scan (`/security-review/scan`), skill-router benchmark (`/security-review/routing-benchmark`); PoC-validated review (`/security-review/poc-run`, `/security-review/taxonomy`) (Phase 3 P3-14) |
| `writing_routes.py` | Writing Studio (Phase 3 P3-6): invisible-char purge, BibTeX citations, tone rewrite, comment-only rewrite (`/writing/*`) + writing polish check/apply (Phase 3 P3-20) |
| `security_routes.py` | Security runs/catalog/allowlist (`/security/*`) + browser judge, secret redaction and ultrafast mode (Phase 3 P3-17) |
| `selfbuild_routes.py` | Self-build rule (`/selfbuild/*`) — record corrections, list trial helpers, apply/undo (Phase 3 P3-43) |
| `settings_routes.py` | User settings (`GET/PUT /user/settings`) |
| `setup_presets_routes.py` | Declarative setup presets (`/presets/*`) — list, preview (real diff), apply (prior-value snapshot), undo (exact restore) (Phase 3 P3-45) |
| `skills_v2_routes.py` | Skill install/update/verify/scan/run on the shared `/skills` router (`/install`, `/install/dry-run`, `/verify`, `/{name}/scan`, `/{name}/run`, packs) + validation-checklist validate (`POST /{name}/checklist/validate`, Phase 3 P3-22) |
| `spec_routes.py` | Spec builder (`/spec/build`, `/spec/to-task`) |
| `spec_workflow_routes.py` | Per-project spec workflow (Phase 3 P3-12): project specs (`/projects/{id}/specs`), convergence loop, bug-fix flow and idea assessment on the engineering chain (`/engineering/{id}/chain/converge`, `/chain/bugs`, `/chain/ideas`) |
| `suggestions_routes.py` | Proactive suggestions (`/suggestions`, SG-0733: read-only computed view — workflow runs needing attention, unapproved eval tasks, open tasks) |
| `teams_routes.py` | Multi-agent teams (`/teams`, `/teams/run`, `/teams/run/stream` SSE, `/teams/retry-agent`) |
| `team_mailbox_routes.py` | Team mailbox + kanban board + live per-agent monitor (`/api/teams/{team_id}/mailbox`, `/api/teams/{team_id}/board`, `/api/teams/{team_id}/monitor`, `/api/crew/runs/{crew_id}/monitor` — Phase 3 P3-31) |
| `voice_routes.py` | Voice TTS/STT/VAD/ask (`/voice/*`, incl. `/voice/vad`, `/voice/summarize`, `/voice/detect-language`, `/voice/ask`) |
| `workflows_routes.py` | Workflows (`/workflows/*`: preview, CRUD, runs, pause/resume, run export `GET …/runs/{run_id}/export` as `sangam-workflow-run/1` JSON attachment). Phase 7 P7-15 graph canvas adds typed node catalogue, templates, playground step, rerun-plan and user-run graph-server lane (`/workflows/catalog|templates|playground/step|external/*`, `/workflows/{id}/runs/{run_id}/rerun-plan`). Pause/cancel re-read the run after recording the flag: a run that finished in the meantime returns 409 `run already finished (<status>)` instead of a 202 that looks like success (OPT-6, 2026-12-08). The `loop` node yields to the event loop every 1000 items so a long loop cannot starve control endpoints (OPT-6). |

| `ambient_routes.py` | Ambient approval strip + templates (Phase F P3-72): approval feed/Always/inline answers (`/approvals/strip`, `/approvals/{id}/always`, `/approvals/questions`, `/approvals/{id}/answer`), repo-agent + routine templates (`/repo-agent-templates`, `/routine-templates`) |
| `evidence_routes.py` | Evidence gates (Phase F P3-73): typed evidence validation (`/evidence/validate`, `/evidence/verification-template`), library tool catalog + practice fixtures (`/library/tool-catalog`, `/library/practice-fixtures`) |
| `ops_routes.py` | Notification channels, backups, host resources (Phase F P3-74): multi-channel notifications (`/notifications/channels[/{channel}[/test|/deliveries]]`, secrets encrypted, masked only), backups (`/backups/run`, `/backups`) |
| `review_routes.py` | Review mechanisms (Phase F P3-75): RAG diagnosis, citation validation, panel regroup, release brief, audit chain, skill proposals (proposal-only apply), scope-creep (`/review/*`) |
| `account_security_routes.py` | Personal API tokens + TOTP 2FA (Phase 7 P7-2): scoped hashed revocable tokens (`/security/api-tokens`), TOTP enrol/verify/disable (`/security/totp/*`) |
| `artifact_kv_routes.py` | Artifact KV storage (Phase 7 P7-11): owner-scoped key-value per artifact + atomic batch (`/artifacts/{id}/kv`, `/kv/entry`, `/kv/batch`) |
| `budget_routes.py` | Budgets + usage ledger (Phase 7 P7-3): policy, preflight, all-modality analytics + CSV (`/budgets`, `/budgets/preflight`, `/budgets/usage[.csv]`) |
| `calendar_routes.py` | Calendar core (Phase 7 P7-8): events/recurrence/exceptions, subscriptions, iCal import/export, reminders (`/calendar/*`) |
| `chat_depth_routes.py` | Chat depth (Phase 7 P7-13): background turns + steer/cancel, fork tree, context meter, manual compaction, follow-up suggestions, deferred tool search (`/background-turns/*`, `/chats/{id}/tree|context|compact`, `/tools/search`) |
| `context_efficiency_routes.py` | Context efficiency (Phase 7 P7-7): lossless-compression preview/stats, raw retrieve, exact-cache invalidate (`/context-efficiency/*`) |
| `distribution_routes.py` | Personal distribution (Phase 7 P7-14): published pages, embed widgets, packages, annotation→eval loop (`/distribution/*`) + public token-gated page/embed (`/public/*`, public router) |
| `email_routes.py` | Email (Phase 7 P7-9): IMAP accounts/sync, folders/messages/attachments, triage, reply drafts, explicit confirmed send (`/email/*`) |
| `gateway_v1_routes.py` | ONE SANGAM KEY gateway (Phase 7 P7-4): OpenAI-compatible `/v1/models`, `/v1/models/{id}`, `/v1/chat/completions`, `/v1/embeddings` at app root (outside `/api`, so no §13.2 rows for `/v1/*`), PAT-auth + budget-checked; `/gateway/info` + `PUT /gateway/aliases` are the §13.2 rows |
| `polish_routes.py` | Polish cluster (Phase 7 P7-17): notify ingress (`/notify`), public OpenSearch description (`/opensearch.xml`), focus search (`/search`, `/search/focus-presets`), group chats (`/group-chats/*`), podcast studio (`/podcasts/*`) |
| `mcp_catalogue_routes.py` | Tool-server catalogue (Phase 8 P8-BIG-1): local curated catalogue, disabled-by-default adds, hash-pinned exact command/URL approval, launcher allowlist, encrypted env secrets never returned |
| `chat_perfection_routes.py` | Chat perfection (Phase 8 P8-CHAT-1): version-preserving edit/restore, side/multi ask, append exchange, sandboxed code-run, folder export, avatar photo |
| `tools_routes.py` | Programmatic + OpenAPI tools (Phase 7 P7-12): sandboxed programmatic tool calling (`/tools/programmatic/*`), OpenAPI tool-server import/test/call (`/tools/openapi/servers/*`) |
| `preferences_routes.py` | Settings/theme/chat perfection (Phase 7 P7-11b): auto title/tags, ghost completion, profile, retrieval tuning/preview (`/chats/{id}/auto-title-tags`, `/composer/complete`, `/user/profile`, `/knowledge/retrieval-*`) |
| `ledger_routes.py` | New-idea ledgers (Phase 7 P7-18): proof ledger + audit export, egress catalogue/events/preflight, calibrated abstention, self-improvement proposals (`/ledgers/*`) |
| `conn2_routes.py` | Connector remainder (Phase 8 P8-CONN-2): local dictionary/thesaurus/tag/entity (`/writing/dictionary`, `/writing/wordlist`, `/writing/tag`, `/knowledge/entities/classify`), prediction-report scaffold (`/research/prediction-report`), URL seeder (`/knowledge/seed`), unified media history (`/media-history`), artifact → MCP live-data bindings (`/artifacts/{id}/mcp*`, owner-bound tools only) |
| `declarative_ext_routes.py` | Declarative actions & filters (Phase 8 P8-EXT-1): owner message actions + inlet redact filters + valves (`GET/PUT /ext/actions-filters`, session-only writes), filter preview (`POST /ext/filters/preview`) |
| `deferred_routes.py` | Deferred gaps (Phase 8 P8-GAP-2): quick notes + share-note + activity feed (`/quick-notes*`, `/activity`, public `/notes/shared` fragment+POST (SB-08)), CalDAV accounts/sync (`/caldav/accounts*`), opt-in telemetry export (`/telemetry/*`); external sends recorded in the egress ledger, secrets write-only |
| `eval_depth_routes.py` | Eval/model depth (Phase 8 P8-EVAL-2): temperature fitting (`/eval-suites/{id}/temperature-fit`), per-skill CI gate, corpus import, visual-vs-text fixture benchmark, preview-template gallery, trained-model/LoRA registry (`/eval-depth/*`); no training or live benchmark claims |
| `eval_suites_routes.py` | Eval suites (Phase 8 P8-EVAL-1): suites/cases/runs/judges/gates/calibration/proposals (`/eval-suites/*`), owner-scoped; model calls only on an approved suite with an explicit run request; P36 run/evaluate/draft exactly-once intent claim + global budget reservation (judge calls count toward the run cap), per-proposal evaluate mutex, conditional proposal transitions, stored replies secret-scrubbed |
| `life_routes.py` | Private life data (Phase 8 P8-LIFE-1): owner-scoped manual records — reminders/money/shopping/places/health (`/life/entries*`), deterministic summary + JSON export (`/life/summary`, `/life/export`), due-reminder notifications, safe calculator + unit converter (`/life/calculate`, `/life/convert`); no connected accounts or purchases |
| `everyday_routes.py` | Everyday tools (Phase 17 P17-CAPABILITY): PDF merge/split/rotate/shrink, JSON/CSV/XML tidy+check, password maker, bill splitter — stateless, nothing stored — plus owner-scoped habits (`/everyday/*`); P18-EVERYDAY adds loan/GST/discount/currency-at-user-rate, dates/age, text tools, colour contrast, photo shrink-to-KB (metadata stripped); focus timer + QR client-side; no AI, no network |

`api.py` re-exports every handler so `backend.main` mounts `router`/`public_router` from one stable import surface, and tests can patch `backend.api.*` as before. Where handler names collide across route modules (`get_run`/`list_runs`/`create_run`), the historically surviving unqualified binding is preserved and every shadowed handler is also exposed under a qualified alias (`runs_get_run`, `security_list_runs`, `data_analysis_create_run`, …) — Phase 6 P6-A; route registration is by decorator side effect and unaffected.

---


### 3.5 Background workers

Long-running work runs as asyncio tasks owned by the app lifespan,
started after the readiness probe can answer, and stopped with
the app:

- **Workflow / automation scheduler** — fires due automations and
  workflows. Disabled means disabled: a switched-off automation
  never fires, including via its public webhook, and the
  scheduler's real state is what the UI shows.
- **Run-trigger scheduler** — budget and trigger guardrails for
  agent runs.
- **Calendar reminder loop** and **watched-folder poller** —
  reminders and knowledge-folder sync.
- **Router warm-up** — materialises lazy routers in the
  background so first real requests stay fast.
- **Local-model refresher / first-chat warm-up** — keeps the
  local model list and first reply from paying cold-start cost.
- **Extension registration** — loads owner-installed extensions
  off the startup path.

Workers are opt-in by environment where they could surprise
(schedulers are off in tests), and a worker failure is recorded
as a startup warning in plain words rather than crashing the app
or failing silently.

---

## 4. Frontend Architecture

### 4.1 Shape

The browser runs the ES modules committed to this repository. No build step
is needed to start Sangam. Developers edit the catalogue index and task
guide renderer in [scripts/frontend](scripts/frontend/README.md). The existing
CI verification job builds those two modules with TypeScript 5.9.3 and checks
the output against the committed JavaScript. Guide steps load on first use.
Checks live in memory until the user saves a copy. POST /api/goals
accepts an optional checklist with a retry key and up to three steps.
Goal and task rows commit together. The task list resolves tool references
against the feature registry on display. A selected goal targets new tasks
at POST /api/goals/{id}/tasks, which also accepts a retry key. Both routes
store only the new ID for replay. The original guide never syncs edits.

The migration keeps Python and FastAPI for provider adapters, persistence
and routes. Catalogue filtering benefits from indexing once per refresh,
without a native process. Consider Rust for a measured CPU bottleneck only
after comparing equivalent work including data transfer. Blood 0.0.28 is
pre-alpha and needs Clang for native builds. It remains an isolated
experiment outside the runtime and release toolchain.

The desktop shell reserves both edge buttons in the tab strip.
`sidebar/desktop_panels.js` measures the strip and places both panels
over the workspace below it. Buttons work independently of
the saved preference for edge activation. Hover does not
write the startup preference. The output drawer loads on demand, fetches
recent metadata and requests content only on selection. HTML previews
reuse the guarded sandbox without the storage bridge. Explicit saves
use the keyed artifact endpoint and open the returned ID in Documents.

There are **210 JS files under
`mainfiles/frontend/js/`** — 1 entry (`app.js`), 3 core, 127
feature, 72 shared, 7 vendored — plus `sw.js` at the frontend
root. Third-party libraries are pinned, vendored copies under
`js/vendor/`; the app loads nothing from a CDN at runtime.

```text
js/app.js          entry point, boot watchdog
js/core/           navigation registry, shared state, jobs
js/features/       one folder per feature area (chat, create, …)
js/shared/         http/SSE client, markdown, settings, i18n, theme
js/vendor/         pinned third-party libraries
css/               design-token driven styles
assets/            fonts, icons, welcome artwork
```

A boot watchdog guarantees first open never hangs on a white
screen: if boot fails, the user gets a plain error and a Reload
button. The service worker uses a version handshake — when the
backend serves a newer frontend than the cached one, the user is
shown a reload banner instead of a silent old/new mix.

### 4.2 Destinations

The sidebar stays minimal — **New chat, Search, and the profile**.
Everything else opens as tabs. The top-level destinations,
registered in `js/core/nav.js`, are:

| Destination | What it holds |
|---|---|
| **Chat** | The pinned conversation tab; always available |
| **Overview** | The front door: today at a glance, entry points |
| **Work** | Calendar, email, automations, agents, runs and other work tools |
| **Create** | Documents, sheets, slides, posters, diagrams, images, voice, design |
| **Knowledge** | Notes, memory, files and retrieval over the owner's material |
| **Library** | Saved work: artifacts, media, history |
| **Settings** | Models and keys, devices, appearance ("Design your Sangam"), security, data |

Open a tool from the tab picker, a directory, or the command palette
(Ctrl+P). The registry has 39 entries. Each of the 19 Work tools and
11 Create tools owns a tab keyed by feature ID. The directory loads
descriptions on demand. Tool modules load when opened. Switching back
reuses the editor, its draft and the tab controls. Documents also
supports multiple copies and read-only revisions. Knowledge and Library
continue to group their sections within their respective tabs.

### 4.3 Streaming and the HTTP client

`js/shared/http.js` is the one client every feature uses. Chat
replies stream as **server-sent events**: the client reads the
response body as a `ReadableStream` and parses SSE frames itself
(so it can send headers and handle errors that `EventSource`
cannot). Events drive the visible activity steps and the reply
text as they arrive; the reply renders directly on the page
background, with expandable Thinking showing the real steps.

The client also owns: CSRF header attachment, the error envelope
(plain message first, code/correlation id for support), draft
preservation on failed sends, and the LAN-safe clipboard helper
used for shown-once secrets.

### 4.4 Dual serving

The same frontend files are served two ways:

- **Split-origin (browser mode):** a static server on 5500, API
  on 8001, CORS between them.
- **Same-origin (desktop, phone, TLS):** the backend serves the
  frontend itself on 8001, so the native window and the phone
  need one origin and no CORS.

Both paths serve identical files with the same security headers;
the frontend detects its API base from how it was served. After
updating Sangam in browser mode, one hard refresh
(Ctrl+Shift+R) picks up the new frontend; the service-worker
handshake covers the same-origin modes.

---

## 5. Data

### 5.1 Database shape

One SQLite database holds the owner's Sangam: accounts, chats,
notes, artifacts, automations, settings, approvals, audit and
the rest. On 2026-12-29 the schema is **192 tables** (the full
192-table metadata is what migrations and table creation see,
including tables whose routes load lazily) with **79 Alembic
revisions, single head `d81c96bfd281`**. The table inventory is
in §13.3, regenerated by
`python scripts/count_docs_numbers.py --arch-13-3`.

SQLite is a deliberate choice for a single-owner local app: one
file to back up, no database server to install, and the async
driver keeps the event loop free. Writes are serialised by
SQLite itself; a locked/busy database answers with a plain,
retryable message instead of hanging.

Alongside the database sit file stores: uploads, generated media,
the Chroma vector index for knowledge search, logs, and backups.
All of them live under the data home (§5.3).

### 5.2 Ownership and legacy rows

Rows that belong to a person carry an owner. Reads and writes are
owner-scoped: one account cannot see or change another account's
chats, files, media or settings, and owner checks are part of
the query, not an afterthought filter.

Data created before owner scoping exists as **legacy rows** —
unclaimed but claimable. The standing decision (by delegation,
recorded in CURRENT_STATE.md) is:

- Single-owner is the target direction, not a deadline.
- Legacy rows stay legacy-readable indefinitely; **reads never
  claim** a row for the reader.
- Retrieval (RAG) keeps owner-or-linked scoping.
- Legacy artifact/notebook sources that cannot be attributed are
  dropped honestly on import, never silently assigned.

### 5.3 Data home: one home, no split-brain

The two known install layouts put the database in different
places:

- Source / LAN: `<install>/mainfiles/history/sangam.db`
- Frozen desktop: `<install>/SangamData/history/sangam.db`

Running the same install first one way, then the other, used to
open a silent empty Sangam while the real data sat in the
sibling folder. `backend/data_home.py` is the single resolver
both modes share (launchers only name the home via
`SANGAM_DATA_HOME`):

1. **Chosen home empty, sibling populated** — the sibling
   database is copied in with the SQLite backup API (original
   untouched), authority in the copy is quarantined (§5.4), and
   a plain notice is written next to the database and surfaced
   in the app. No silent empty Sangam.
2. **Both homes populated** — split-brain. Nothing is merged or
   moved (merging two live histories is an owner decision); the
   chosen home opens and a plain warning names both folders.
3. **Database swapped or restored under a known home** — the
   identity marker beside the database no longer matches: a
   pre-quarantine snapshot is taken, authority is quarantined,
   and a plain record is written. A genuine first run records
   identity without quarantining the owner's existing data.

A custom `DATABASE_URL` elsewhere is the operator's explicit
choice and is left alone. `SANGAM_DATA_HOME_RECONCILE=0` disables
adoption/quarantine (status is still reported).

### 5.4 Backup and restore format

A backup is a **folder**, not a single opaque file: the database
copy, the file stores that belong with it, and a `manifest.json`
carrying a Sangam marker, per-file hashes, and table row counts.
Backups are written to a work folder and renamed to their final
name only once the manifest is complete, so a crash mid-backup
never leaves a finished-looking folder. Verification re-opens
the database copy, compares row counts to the manifest, and
hash-verifies every manifest file; a hand-edited manifest cannot
point verification outside the backup folder.

Restore keeps **content** — chats, notes, files, the workflows
themselves — and quarantines **authority** before the backend
serves anything (full list in SECURITY.md): armed
workflows/automations are switched off, tokens and paired
devices revoked, sessions and pending approvals cleared,
blanket approvals reset to "ask". A copied file must never
revive live authority by itself.

---

## 6. Chat and provider flow

```text
composer → POST /api/... (SSE) → chat route
        → context assembly (history, memory, knowledge, tools)
        → provider layer (LiteLLM / httpx) → model
        → streamed events back → visible steps + reply → saved
```

- **Provider layer** (`backend/providers/`): one registry over
  cloud providers and local runtimes. LiteLLM is the unified
  client; httpx carries direct calls where a provider needs
  them. Model discovery, key resolution, fallback chains,
  pricing/budget telemetry and resilience (retry/backoff,
  cooldowns) live here, so routes never talk to a provider SDK
  directly.
- **Keys** come from Settings → Provider API Keys (encrypted at
  rest, SECURITY.md) or the environment. The owner pastes keys
  into Sangam themselves; no key is needed to open Sangam or use
  the no-AI tools, and a local model needs no key at all.
- **Built-in commands first.** Plain commands Sangam can do
  itself ("open calendar", arithmetic) are handled locally even
  when a model is selected — fast, free, and honest about not
  using the model.
- **Context assembly** adds conversation history (with rolling
  summaries for long chats), memory, knowledge retrieval and
  tool definitions, within the selected model's budget. What
  was included is inspectable; research answers must cite
  sources or say they cannot.
- **Streaming** returns canonical response events over SSE
  (§4.3): activity steps, tool calls and results, then reply
  text. A stream that yields no visible reply is classified and
  explained, never saved as a blank answer. A reply cut at a
  length limit says so and can be continued.
- **One Sangam key for other tools:** the gateway exposes an
  OpenAI-compatible surface (`/v1/models`,
  `/v1/chat/completions`, `/v1/embeddings`) authenticated by a
  personal API token and checked against the owner's budget, so
  the owner's other tools can use Sangam's configured models.

Provider behaviour is only as proven as its last live run: legs
that need real keys or a real local model are marked unproven
until exercised (§12), never claimed from fixtures.

---

## 7. Agent and tool flow

"Tell Sangam anything and it does it inside Sangam — visibly,
with undo." The agent loop (`backend/agent_runtime/`) plans,
calls tools (`backend/tools/` plus owner-approved external tool
servers), shows each step, and records what it did so actions
can be undone where the tool supports it.

Every tool call passes the same gate, in this order:

1. **Blacklist** (`permission_policy.py`) — destructive targets
   (filesystem roots, home directory, credential files, …) are
   **denied outright**, with the rule that fired and a recovery
   hint. A denial beats every approval policy, including
   `automatic`: automatic may skip *asking*, never a *denial*.
2. **Effect classification** (`effect_kernel.py`) — the call is
   classified by what it does. **Delete, publish, spend and
   send are the never-Always floor**: blanket `allow_always` /
   `automatic` policies can never cover them, on any surface —
   agent loop, chat, workflows, automations, restore, undo,
   resume or replay. Unknown or unreadable effects fail closed
   (ask). Dynamic tools (external tool servers, connectors) are
   judged by the effect their name and arguments declare.
3. **Approval** — a floor action needs the owner's explicit
   approval for *that exact effect*: the approval carries a
   server-computed, redacted summary and a hash binding it to
   the recipient/amount/destination shown. An approval presented
   for a different effect does not verify.
4. **Exactly-once claim** — the intent is claimed before the
   effect runs, so a retry or replay of the same intent cannot
   apply it twice; the same key with a different effect is a
   conflict, never a pass.
5. **Execution + audit** — the tool runs, the result is
   validated against its declared shape, and the call is
   recorded in the tool journal / audit trail.

Standing rules that follow from the kernel:

- **Email never auto-sends.** Agents create drafts; sending is
  the owner's explicit, confirmed action (reconciled with
  owner-configured notification channels in SECURITY.md).
- **AI-drafted automations are never auto-activated.** Creating
  or editing an automation/workflow is itself a floor action
  (it can plant send/spend steps); arming one is another.
- **Web egress is confirmed.** A model-chosen search query or
  page URL leaves the machine and can carry private text, so
  agent web tools show the exact query/URL for approval. The
  owner's own manual search toggle is separate consent.
- **A paired phone is not the owner session** (§2.3): it cannot
  mint credentials or widen its own scope, whatever a tool asks.

External tool definitions (tool servers, connector/OpenAPI
definitions, skills) are untrusted input: they are disabled by
default, hash-pinned to the exact command/URL the owner
approved, and their secrets are encrypted and never returned.

---

## 8. Desktop app

`desktop/shell.py` is the whole shell; `desktop/sangam_desktop.py`
is the frozen entry point. The shell:

- creates the `SangamData` layout next to the executable
  (database under `SangamData/history/`, logs under
  `SangamData/logs/`, the LAN marker under `SangamData/config/`)
  and points every env-overridable store at it, anchoring
  relative overrides inside `SangamData` instead of the program
  folder;
- starts the backend on the preferred port 8001 — and refuses
  plainly if a foreign app holds it, rather than killing it or
  silently picking a port the phone QR would not match;
- waits for backend readiness, then opens the frameless native
  window (pywebview; WebView2 on Windows) on the same-origin
  frontend, with the current Sangam logo as the taskbar/window
  icon and window controls merged into the tab row;
- on second launch, attaches to the already-running Sangam
  instead of starting a second backend;
- **never falls back to a browser.** Missing pywebview, a
  missing GUI backend, or a busy port each produce a plain,
  honest message naming the log file to look at.

The backend inside the frozen build is the same code as source
mode; only the data home and the window differ, and §5.3
reconciles the two homes if the owner switches modes. The
installer (`desktop/install/`) adds the Start-menu entry,
desktop shortcut and uninstall entry; updating means replacing
the program folder and keeping `SangamData` + `.env`.

Build and install steps: [desktop/README.md](desktop/README.md).

---

## 9. Configuration, environment and ports

Configuration is environment-first: a `.env` file beside the
install (template: [`.env.example`](.env.example)), typed and
validated by pydantic-settings (`backend/config.py`). The
settings that matter most:

| Setting | Meaning |
|---|---|
| `MASTER_KEY` | Fernet key encrypting stored provider keys. Required for key storage; a bad/missing key is a named 503, never a silent failure. Keep it with the data it protects |
| `ENV` | `development` locally; `production` for any exposed deployment (enables HSTS, stricter defaults) |
| `ALLOWED_ORIGINS` | CORS origins; the loopback 5500 pair by default, no `null` origin |
| `SANGAM_ALLOWED_HOSTS` / `SANGAM_EXTRA_ORIGINS` | Public hostnames/origins the operator explicitly allows (host validation refuses others) |
| `DATABASE_URL` | Custom database location; default is the data-home layout (§5.3) |
| `SANGAM_DATA_HOME` | Names the data home for a launcher (§5.3) |
| `MAX_UPLOAD_SIZE_MB` | Upload cap (25 by default) |
| Provider keys / base URLs | Optional; keys are normally pasted in Settings instead. Local runtimes default to their loopback endpoints |
| `REDIS_URL` | Optional Redis-backed rate limiting; in-memory when unset |
| `SANGAM_LAZY_ROUTES=0` | Force eager route loading (§3.2) |

Ports: **5500** frontend (browser mode), **8001** backend API
(all modes; also serves the frontend same-origin), plus whatever
the owner's local model runtime uses. Nothing else needs to be
open. LAN/phone mode additionally binds 8001 on the LAN address,
only while the owner has it enabled.

---

## 10. Testing and gates

Testing is layered, and the layers are not interchangeable:

- **Unit + integration suite** — 1,642 test files on 2026-12-26
  (`scripts/count_docs_numbers.py`; 1,634 tracked
  `tests/test_*.py`), run with pytest. Unit tests are written
  alongside the program; the suite covers routes, kernels,
  ownership, migrations, frontend contracts and doc pins
  (including this document's §3.4/§13.2 tables, which are
  diffed against the live routes and modules).
- **White-box and black-box end-to-end** — customer journeys
  through the real app: first open, welcome → login, chat,
  settings, phone pairing, backup/restore. A release claim needs
  the built/frozen app's first open and main journeys tested,
  not only the source tree — passing tests have hidden a broken
  first experience before, and that lesson is standing policy.
- **Frozen proof** — the PyInstaller bundle is built, extracted,
  and run with a clean environment and the source off the path:
  cold/warm start, old data preserved, second-launch attach,
  browser never invoked. Proved on Linux; the Windows GUI,
  WebView2, installer, Search/taskbar and microphone legs are
  **not** proved by it.
- **Pre-owner gate** — the full checklist (secret scan, static
  checks, frozen proof, full suite, backup/restore, usability)
  run on one exact candidate. Any merge restarts the gate.
  Gate history and the current position live in
  [docs/planning/CURRENT_STATE.md](docs/planning/CURRENT_STATE.md);
  no gate pass is claimed here.
- **Owner proof** — the owner's Windows laptop and phone retest.
  Only that earns a dated, build-specific "works" claim. It
  never earns "perfect" or "bug-free".

Useful commands:

```bash
python -m pytest tests/ -q                 # full suite (long)
python scripts/count_docs_numbers.py       # re-measure doc counts
python scripts/count_docs_numbers.py --check-arch
python scripts/preowner_gate_check.py      # secret-shaped scan etc.
```

Test evidence, honestly kept:
[docs/TEST_EVIDENCE.md](docs/TEST_EVIDENCE.md).

---

## 11. Feature architecture map

Where each capability lives. Depth behind links:
[docs/ALL_IN_ONE_COVERAGE.md](docs/ALL_IN_ONE_COVERAGE.md) is the
full capability map; §13.2 is the endpoint reference.

| Area | Frontend | Backend |
|---|---|---|
| Chat + streaming | `js/features/chat/`, `composer/` | chat routes, `providers/`, context assembly (§6) |
| Agents + tools | `js/features/agents/`, `approvals/` | `agent_runtime/`, `tools/`, effect kernel (§7) |
| Code | `js/features/code-agent/` | code workspace/agent routes, `lsp_server.py` |
| Research | chat + `js/features/knowledge/` | research pipeline, cited reports, web search |
| Create (docs/sheets/slides/design/media) | `js/features/create/`, `design/`, `image/`, `media/` | document stack, artifact routes, media generation |
| Knowledge + memory | `js/features/knowledge/` | Chroma retrieval, memory, watched folders |
| Work (calendar/email/automations) | `js/features/calendar/`, `email/`, `automations/`, `workflows/` | calendar/email/automation domains, schedulers (§3.5) |
| Library | `js/features/library/` | artifacts, media history, exports |
| Models + gateway | `js/features/models/`, `routing/` | `providers/`, gateway `/v1` surface (§6) |
| Voice | `js/features/voice/` | speech routes; dictation to text, visible mic |
| Phone / devices | Settings → Devices | `lan_pairing.py`, devices routes (§2.3) |
| Security centre | `js/features/security/` | `security*.py`, permission policy, audit |
| Settings + appearance | `js/features/settings/`, `design/` | settings routes, theme tokens |
| Extensions / connectors | Settings sections | extension registry, connector service, tool servers (§7) |

Two architecture rules hold across the map: a feature's routes
are thin (domain logic lives in importable modules), and any
feature that can delete, publish, spend or send goes through
the §7 kernel — there is no side door per feature.

---

## 12. Known limits

Stated plainly, as of 2026-12-26:

- **Not perfect, not gate-passed.** Gate R6 (2026-12-25)
  passed its local sections and closed NOT PASSED with the
  Windows proof owed; defect/refine merges since restart
  local evidence for touched sections. Position:
  CURRENT_STATE.md; the owner's Windows/phone retest has
  the final word.
- **Windows legs unproven here:** native GUI/WebView2 behaviour,
  installer, Search/taskbar integration and microphone capture
  need the owner's machine. Linux frozen proof does not cover
  them.
- **Live legs unproven without keys/devices:** real provider
  runs, a real mailbox, real-time voice. Four requirements stay
  honestly Partial for exactly these reasons (CURRENT_STATE.md).
- **Wake word is not shipped** and is not faked; voice is
  dictation-to-text with a visible mic.
- **Small local models are small.** A 1B-class local model's
  answer and code quality is 1B-class, and a cold first reply
  takes seconds. Sangam says so rather than dressing it up.
- **Parked by owner decision:** voice cloning, face-swap,
  analytics, OS tweaking and computer control stay flagged and
  unbuilt until the owner decides (SECURITY.md).
- **Single-owner by design.** No multi-tenant RBAC, OAuth/SCIM
  or admin role; exposing Sangam to the public internet needs
  the deployment checklist in SECURITY.md, and even then it
  remains one person's workspace.

---

## 13. Reference appendix

Machine-checked reference tables. §13.2 is diffed against the
live FastAPI routes by `tests/test_docs_routes_drift.py`; §13.3
is regenerated by `scripts/count_docs_numbers.py --arch-13-3`.
Update the table and the test pin together when routes change.

### 13.1 Environment variables

See §9 and [`.env.example`](.env.example) — the template is the
reference, so it cannot drift from this document.

### 13.2 API Endpoints Summary

| Method | Endpoint | Auth | Purpose |
|--------|----------|------|---------|
| GET | `/api/health` | **No** | Health check (public) |
| GET | `/api/version` | Yes | Report running and deployment-configured release versions |
| GET | `/api/about` | Yes | About Sangam: version, changelog (parsed from repo-root CHANGELOG.md), allowlisted in-repo documents, support note (SG-0173) |
| GET | `/api/about/doc/{name}` | Yes | Serve one allowlisted About document as plain text; 404 for any other name (SG-0173) |
| GET | `/api/websearch?q=...` | Yes | Direct web search with an optional expected search provider |
| GET | `/api/websearch/providers` | Yes | Web-search provider choices and key-presence status (booleans only) (Phase 8 P8-PREF-1) |
| GET | `/api/models` | Yes | Selectable models with an optional `X-Sangam-Incomplete-Providers` header for interrupted catalog refreshes |
| GET | `/api/models/{provider}` | Yes | Per-provider model listing |
| POST | `/api/models/inaccessible/clear` | Yes | Reset inaccessible-model markers |
| GET | `/api/models/local-engines` | Yes | Local engine status for the Cookbook (LM Studio / vLLM) — honest unavailable when no server answers (Phase F P3-76) |
| POST | `/api/models/{engine}/serve` | Yes | Start a local engine serve via the Cookbook adapter; 503/422 honest failures, never a fake started state (Phase F P3-76) |
| GET | `/api/analytics/stats` | Yes | Opt-in activity, Chat usage by provider and aggregate stream health for the signed-in account |
| GET | `/api/analytics/summary` | Yes | Opt-in completed Chat requests, reported tokens, reply time and estimated cost in one date range |
| POST | `/api/analytics/chat-stream` | Yes | Record opt-in counts of observed sequence gaps and slow visible reply updates without saving reply data. Stored → 204; not opted in (or a record failure) → 200 `{"recorded": false, "reason": "not_opted_in" | "record_failed"}` — the route never implies "recorded" when nothing was stored (Phase 2B batch OPT-7) |
| GET | `/api/analytics/my-events` | Yes | Inspect the caller's own recorded telemetry events (newest first, `?limit=` 1–100); owner-scoped, flag-gated (SG-0174) |
| GET | `/api/providers` | Yes | Provider status |
| GET | `/api/providers/status` | Yes | Circuit breaker + quota states (Phase 6.4d) |
| GET | `/api/gateway/status` | Yes | Smart gateway status |
| POST | `/api/gateway/config` | Yes | Save Smart gateway endpoint + key |
| POST | `/api/gateway/sync` | Yes | Sync models from the Smart gateway |
| POST | `/api/chat/stream` | Yes | Stream chat response (SSE) |
| POST | `/api/chat/repair-structured-output` | Yes | One bounded repair attempt for a reply that failed structured-output validation (P1 validation + compute, SG-0348): re-runs the model once with the exact mismatches quoted, validates the new reply (format + optional arbitrary `json_schema`, invalid schema is 422), and returns 200 with the validation even when the repair still fails; a transport failure (provider error or empty reply) is a 502 envelope instead (stabilisation batch 7, D-STAB7-3). A previous reply that already validates returns as-is with attempts 0 |
| GET | `/api/chat/last-failed-turn` | Yes | Read private generation details for the last failed first turn or follow-up in a visible conversation |
| PATCH | `/api/chats/{chat_id}/messages/{message_id}` | Yes | Edit assistant/code-block message preserving prior version (Phase 8 P8-CHAT-1) |
| POST | `/api/chats/{chat_id}/messages/{message_id}/restore` | Yes | Restore a preserved reply version, undoably (Phase 8 P8-CHAT-1) |
| POST | `/api/chats/{chat_id}/side-ask` | Yes | Ephemeral anchored side-chat answer (Phase 8 P8-CHAT-1) |
| POST | `/api/chats/{chat_id}/multi-ask` | Yes | Ask 2–4 models in parallel for tabbed comparison (Phase 8 P8-CHAT-1) |
| POST | `/api/chats/{chat_id}/append-exchange` | Yes | Explicitly add side/multi exchange to chat (Phase 8 P8-CHAT-1) |
| POST | `/api/chat/code-run` | Yes | Run Python code block in sandbox with zero approved tools (Phase 8 P8-CHAT-1) |
| GET | `/api/chat/export-folder` | Yes | Export a chat folder/group as zip (Phase 8 P8-CHAT-1) |
| POST | `/api/agent/run` | Yes | Run agent loop (SSE streaming). `plan_first: true` (Phase 19 P19-PLAN, opt-in) first proposes numbered steps with no tools offered and waits for the user's plan decision before the tool loop starts; per-tool approval still applies |
| POST | `/api/agent/plan/decide` | Yes | Decide a chat Agent Plan first plan (Phase 19 P19-PLAN): steps validated against the gate's recorded proposal (other account / unknown / already decided = uniform 404), per-step edit/note/skip applied, invalid annotations 422 with the plan left open; approve starts the loop with the annotated direction, reject ends the run with nothing done |
| POST | `/api/agent/approve/{approval_id}` | Yes | Approve or deny a pending tool call opened by the signed-in account. The decision writes a durable `code_agent.approval` audit row (approval id + decision + owner only; audit failure never breaks the decision) |
| POST | `/api/code-agent/run` | Yes | Run Code or Design with built-in approval requirements and additional saved or requested review settings (SSE). The stream opens with a `recipient` event (model + provider) before any step (SG-0139) |
| GET | `/api/designs/{project_id}/{filename}` | Yes | Serve the saved Design file, only to the recorded owner (legacy ownerless projects stay readable by any authenticated account). A project owned by another account answers 404 "Not found", indistinguishable from a missing project (stabilisation batch 7, D-STAB7-4). `preview=1` embeds supported project assets. Adding `inline_assets=1` prepares the preview for the browser's sandboxed iframe with bearer authentication. HEAD checks availability. A regular GET preserves the original bytes. |
| POST | `/api/designs/{project_id}/claim` | Yes | Claim a legacy (ownerless) Design project for the signed-in account. Returns the owner and whether the project was legacy. A project already owned by another account returns 404 "Design project not found" — indistinguishable from a missing project (stabilisation batch 7, D-STAB7-4) — and its owner is never changed. |
| POST | `/api/code-agent/plan/decide` | Yes | Decide an annotated plan (Phase 17 P17-PLAN): steps read back from the owner's recorded plan-mode run (other account = 404), per-step edit/comment/skip applied, decision exactly-once and recorded as a `plan_decision` run step; approve returns the execution task (edited steps + guidance + skipped as do-not-do), reject returns none |
| POST | `/api/code-agent/code-map` | Yes | Codebase AST graph query |
| GET | `/api/code-agent/debt` | Yes | Read-only `shortcut:` debt scan (.py/.js/.ts/.tsx, rot-first, each with a `resolve_task`) (Phase 3 P3-56) |
| GET | `/api/code-agent/workspace/tree` | Yes | Bounded workspace file tree with git status overlay; secret-like files listed, never previewed/diffed (Phase 8 P8-CODE-1) |
| GET | `/api/code-agent/workspace/preview` | Yes | Text preview of a contained workspace file; binary and secret-like files refused (Phase 8 P8-CODE-1) |
| GET | `/api/code-agent/workspace/scopes` | Yes | Monorepo scope discovery (package.json/pnpm/Cargo manifests) (Phase 8 P8-CODE-1) |
| POST | `/api/code-agent/workspace/file` | Yes | Human coding: save a file you wrote yourself, path-contained, secret files refused, no model (Phase 9 P9-EXIST) |
| POST | `/api/code-agent/workspace/run` | Yes | Human coding: run your own .py/.js file, bounded (Phase 9 P9-EXIST) |
| GET | `/api/code-agent/git/status` | Yes | Typed argv-only git status (Phase 8 P8-CODE-1) |
| GET | `/api/code-agent/git/diff` | Yes | Typed git diff; secret-like files never diffed (Phase 8 P8-CODE-1) |
| GET | `/api/code-agent/git/log` | Yes | Typed git log (Phase 8 P8-CODE-1) |
| GET | `/api/code-agent/git/review` | Yes | Deterministic review gate: secrets, conflict markers, protected config, out-of-scope files (Phase 8 P8-CODE-1) |
| GET | `/api/code-agent/git/commit-draft` | Yes | Commit message draft from the working tree (Phase 8 P8-CODE-1) |
| POST | `/api/code-agent/git/commit` | Yes | Explicit-path commit (never `-A`, hooks run, secrets refused) (Phase 8 P8-CODE-1) |
| GET | `/api/code-agent/git/pr-draft` | Yes | Pull-request draft from branch diff (Phase 8 P8-CODE-1) |
| POST | `/api/code-agent/git/pr` | Yes | Create PR via `gh` after explicit confirm (pushes branch; gh absent = honest error) (Phase 8 P8-CODE-1) |
| GET | `/api/quick-notes` | Yes | Owner quick notes, pinned first, search, paged with total (Phase 8 P8-GAP-2; P19-EVERYDAY) |
| GET | `/api/quick-notes/export` | Yes | Quick-notes JSON export, complete, share links never included (P19-EVERYDAY) |
| POST | `/api/quick-notes/import` | Yes | Import a quick-notes export back, additive, duplicates/invalid skipped+counted, never shared (P19-EVERYDAY) |
| POST | `/api/quick-notes` | Yes | Create quick note (Phase 8 P8-GAP-2) |
| PATCH | `/api/quick-notes/{note_id}` | Yes | Edit/pin own quick note (Phase 8 P8-GAP-2) |
| DELETE | `/api/quick-notes/{note_id}` | Yes | Delete own quick note (Phase 8 P8-GAP-2) |
| POST | `/api/quick-notes/{note_id}/share` | Yes | Create hashed-token read-only share link, 1–90d expiry (Phase 8 P8-GAP-2) |
| DELETE | `/api/quick-notes/{note_id}/share` | Yes | Revoke quick-note share link (Phase 8 P8-GAP-2) |
| GET | `/api/notes/shared` | No | Shared-note shell; token in fragment, never URL path (SB-08) |
| POST | `/api/notes/shared` | No | Snapshot note for fragment token in body, expiry/revoke (SB-08) |
| GET | `/api/activity` | Yes | Own activity feed: chats/notes/calendar/egress metadata only (Phase 8 P8-GAP-2) |
| GET | `/api/caldav/accounts` | Yes | CalDAV accounts (password write-only, never returned) (Phase 8 P8-GAP-2) |
| POST | `/api/caldav/accounts` | Yes | Add CalDAV collection, Fernet-encrypted password, SSRF guard (Phase 8 P8-GAP-2) |
| DELETE | `/api/caldav/accounts/{account_id}` | Yes | Remove CalDAV account (Phase 8 P8-GAP-2) |
| POST | `/api/caldav/accounts/{account_id}/sync` | Yes | Two-way CalDAV sync; ETag conflicts reported, never silently overwritten (Phase 8 P8-GAP-2) |
| GET | `/api/telemetry/config` | Yes | OTEL/Langfuse export config (secret never returned) (Phase 8 P8-GAP-2) |
| PUT | `/api/telemetry/config` | Yes | Opt-in telemetry export config, default off (Phase 8 P8-GAP-2) |
| POST | `/api/telemetry/export` | Yes | Manual telemetry export of egress metadata only, no message text (Phase 8 P8-GAP-2) |
| GET | `/api/eval-suites/presets` | Yes | Eval preset packs (Phase 8 P8-EVAL-1) |
| POST | `/api/eval-suites/presets/{preset_id}/import` | Yes | Import preset as unapproved suite (Phase 8 P8-EVAL-1) |
| POST | `/api/eval-suites` | Yes | Create eval suite (unapproved) (Phase 8 P8-EVAL-1) |
| GET | `/api/eval-suites` | Yes | List own eval suites (Phase 8 P8-EVAL-1) |
| GET | `/api/eval-suites/{suite_id}` | Yes | Eval suite detail (Phase 8 P8-EVAL-1) |
| PATCH | `/api/eval-suites/{suite_id}` | Yes | Edit eval suite (Phase 8 P8-EVAL-1) |
| POST | `/api/eval-suites/{suite_id}/approve` | Yes | Approve suite for model spend (Phase 8 P8-EVAL-1) |
| DELETE | `/api/eval-suites/{suite_id}` | Yes | Delete eval suite (Phase 8 P8-EVAL-1) |
| POST | `/api/eval-suites/{suite_id}/cases` | Yes | Add eval case (version bump) (Phase 8 P8-EVAL-1) |
| DELETE | `/api/eval-suites/{suite_id}/cases/{case_id}` | Yes | Delete eval case (Phase 8 P8-EVAL-1) |
| POST | `/api/eval-suites/{suite_id}/import-jsonl` | Yes | Import cases from JSONL (Phase 8 P8-EVAL-1) |
| GET | `/api/eval-suites/{suite_id}/export` | Yes | Export suite (Phase 8 P8-EVAL-1) |
| POST | `/api/eval-suites/{suite_id}/cases/from-feedback` | Yes | Case from thumbs-down feedback (Phase 8 P8-EVAL-1) |
| POST | `/api/eval-suites/{suite_id}/run` | Yes | Run models×cases matrix (Phase 8 P8-EVAL-1) |
| POST | `/api/eval-suites/{suite_id}/score-offline` | Yes | Offline scoring, no model call (Phase 8 P8-EVAL-1) |
| GET | `/api/eval-suites/{suite_id}/runs/{run_id}` | Yes | Eval run detail (Phase 8 P8-EVAL-1) |
| GET | `/api/eval-suites/{suite_id}/runs/{run_id}/export` | Yes | Trace-shaped run export (Phase 8 P8-EVAL-1) |
| POST | `/api/eval-suites/{suite_id}/baseline` | Yes | Pin regression baseline (Phase 8 P8-EVAL-1) |
| POST | `/api/eval-suites/{suite_id}/gate` | Yes | Regression gate vs baseline (Phase 8 P8-EVAL-1) |
| POST | `/api/eval-suites/{suite_id}/results/{result_id}/label` | Yes | Human pass/fail label (Phase 8 P8-EVAL-1) |
| GET | `/api/eval-suites/{suite_id}/calibration` | Yes | Agreement/confusion/kappa calibration (Phase 8 P8-EVAL-1) |
| POST | `/api/eval-suites/{suite_id}/proposals` | Yes | Create improvement proposal (Phase 8 P8-EVAL-1) |
| POST | `/api/eval-suites/{suite_id}/proposals/draft-from-failures` | Yes | Draft proposal from failures (Phase 8 P8-EVAL-1) |
| POST | `/api/eval-suites/{suite_id}/proposals/{proposal_id}/evaluate` | Yes | A/B evaluate proposal (Phase 8 P8-EVAL-1) |
| POST | `/api/eval-suites/{suite_id}/proposals/{proposal_id}/approve` | Yes | Approve proposal (Phase 8 P8-EVAL-1) |
| POST | `/api/eval-suites/{suite_id}/proposals/{proposal_id}/reject` | Yes | Reject proposal (Phase 8 P8-EVAL-1) |
| POST | `/api/eval-suites/{suite_id}/proposals/{proposal_id}/apply` | Yes | Apply approved proposal with snapshot (Phase 8 P8-EVAL-1) |
| POST | `/api/eval-suites/{suite_id}/proposals/{proposal_id}/rollback` | Yes | Exact proposal rollback (Phase 8 P8-EVAL-1) |
| GET | `/api/agents/skill-usage` | Yes | Skill usage/stale across agents (Phase 8 P8-AGENT-1) |
| POST | `/api/agents/route` | Yes | Suggest-only agent routing with reasons (Phase 8 P8-AGENT-1) |
| POST | `/api/agents/import/dry-run` | Yes | Agent bundle import dry-run (Phase 8 P8-AGENT-1) |
| POST | `/api/agents/import` | Yes | Import agent bundle (skills by reference, no code/MCP enable) (Phase 8 P8-AGENT-1) |
| POST | `/api/agents/{agent_id}/duplicate` | Yes | Duplicate agent incl. knowledge sources (Phase 8 P8-AGENT-1) |
| GET | `/api/agents/{agent_id}/export` | Yes | Export agent bundle (Phase 8 P8-AGENT-1) |
| GET | `/api/agents/{agent_id}/versions` | Yes | Agent config version history (Phase 8 P8-AGENT-1) |
| POST | `/api/agents/{agent_id}/versions/{version}/restore` | Yes | Restore config as new version (Phase 8 P8-AGENT-1) |
| GET | `/api/agents/{agent_id}/stats` | Yes | Per-agent run quality stats (Phase 8 P8-AGENT-1) |
| GET | `/api/ext/actions-filters` | Yes | Own declarative reply actions + inlet redact filters (Phase 8 P8-EXT-1) |
| PUT | `/api/ext/actions-filters` | Yes | Save actions/filters (session-only, PAT blocked) (Phase 8 P8-EXT-1) |
| POST | `/api/ext/filters/preview` | Yes | Preview redact filter on sample text (Phase 8 P8-EXT-1) |
| POST | `/api/models/ollama/copy` | Yes | Copy local Ollama model (Phase 8 P8-EXT-1) |
| POST | `/api/models/ollama/create` | Yes | Create Ollama model from existing (allowlisted params) (Phase 8 P8-EXT-1) |
| GET | `/api/knowledge/kb-status` | Yes | Knowledge base index status incl. outdated-chunk count (Phase 8 P8-MEM-1; P22-RAG-EXTRACT) |
| POST | `/api/knowledge/reindex` | Yes | Owner-scoped resumable reindex batches (`limit`/`after`/`only_outdated`, user chunk settings, safe swap) (Phase 8 P8-MEM-1; P22-RAG-EXTRACT) |
| GET | `/api/memory/summary` | Yes | Memory summary by scope (Phase 8 P8-MEM-1) |
| GET | `/api/memory/summary.md` | Yes | Living-page memory export (Markdown) (Phase 8 P8-MEM-1) |
| GET | `/api/memory/audit` | Yes | Memory quality audit, stated formula (Phase 8 P8-MEM-1) |
| POST | `/api/memory/check` | Yes | Deterministic contradiction check, abstains (Phase 8 P8-MEM-1) |
| POST | `/api/memory/{memory_id}/review` | Yes | Approve/reject pending memory (Phase 8 P8-MEM-1) |
| POST | `/api/memory/sweep` | Yes | Verbatim past-chat memory sweep, dry-run default (Phase 8 P8-MEM-1) |
| GET | `/api/distribution/pages/{page_id}/diff` | Yes | Published snapshot vs current diff (Phase 8 P8-LIFE-1) |
| POST | `/api/distribution/revoke-all` | Yes | Revoke all published pages (kill switch) (Phase 8 P8-LIFE-1) |
| GET | `/api/distribution/embeds/{widget_id}/usage` | Yes | Embed usage history (Phase 8 P8-LIFE-1) |
| GET | `/api/life/entries` | Yes | Own life entries (Phase 8 P8-LIFE-1) |
| POST | `/api/life/entries` | Yes | Add life entry (Phase 8 P8-LIFE-1) |
| PATCH | `/api/life/entries/{entry_id}` | Yes | Edit life entry (Phase 8 P8-LIFE-1) |
| DELETE | `/api/life/entries/{entry_id}` | Yes | Delete life entry (Phase 8 P8-LIFE-1) |
| GET | `/api/life/summary` | Yes | Life summary, currencies never summed (Phase 8 P8-LIFE-1) |
| GET | `/api/life/export` | Yes | Life data JSON export, complete with total (Phase 8 P8-LIFE-1; P19-EVERYDAY) |
| POST | `/api/life/import` | Yes | Import a life-data export back, additive, duplicates/invalid skipped+counted (P19-EVERYDAY) |
| POST | `/api/life/reminders/notify-due` | Yes | Notify due reminders, deduped (Phase 8 P8-LIFE-1) |
| POST | `/api/life/calculate` | Yes | Safe calculator (Phase 8 P8-LIFE-1) |
| POST | `/api/life/convert` | Yes | Unit converter (Phase 8 P8-LIFE-1) |
| POST | `/api/everyday/pdf` | Yes | PDF merge/split-by-pages/rotate/shrink, stateless download (P17-CAPABILITY) |
| POST | `/api/everyday/format` | Yes | Tidy/check JSON/CSV/XML, CSV↔JSON, DOCTYPE refused (P17-CAPABILITY) |
| POST | `/api/everyday/password` | Yes | Password maker, entropy stated, never stored (P17-CAPABILITY) |
| POST | `/api/everyday/split` | Yes | Bill splitter with settle-up transfers, exact minor units (P17-CAPABILITY) |
| GET | `/api/everyday/habits` | Yes | Own habits with streaks (P17-CAPABILITY) |
| POST | `/api/everyday/habits` | Yes | Add habit (P17-CAPABILITY) |
| POST | `/api/everyday/habits/{habit_id}/check` | Yes | Tick/un-tick a habit day (P17-CAPABILITY) |
| DELETE | `/api/everyday/habits/{habit_id}` | Yes | Delete habit + check-ins (P17-CAPABILITY) |
| PATCH | `/api/everyday/habits/{habit_id}` | Yes | Edit habit in place (RL seam row) |
| POST | `/api/everyday/money` | Yes | Loan EMI/interest/GST/discount/currency at user's own rate, stateless (P18-EVERYDAY) |
| POST | `/api/everyday/dates` | Yes | Days between/age/working days, add to a date, stateless (P18-EVERYDAY) |
| POST | `/api/everyday/text` | Yes | Count/case/lines/link name/markdown table, stateless (P18-EVERYDAY) |
| POST | `/api/everyday/colour` | Yes | Colour convert + WCAG contrast check, stateless (P18-EVERYDAY) |
| POST | `/api/everyday/image` | Yes | Photo resize/convert/shrink-to-KB, metadata stripped, stateless download (P18-EVERYDAY) |
| GET | `/api/workflows/{workflow_id}/versions` | Yes | Workflow version history (Phase 8 P8-LIFE-1) |
| POST | `/api/workflows/{workflow_id}/versions/{version_id}/restore` | Yes | Restore workflow version (Phase 8 P8-LIFE-1) |
| GET | `/api/workflows/{workflow_id}/bundle` | Yes | Checksummed workflow bundle export (Phase 8 P8-LIFE-1) |
| POST | `/api/workflows/import-bundle` | Yes | Import workflow bundle (Phase 8 P8-LIFE-1) |
| POST | `/api/workflows/{workflow_id}/bulk-run` | Yes | Bulk run up to 20 (Phase 8 P8-LIFE-1) |
| GET | `/api/media-gen/status` | Yes | Video/music adapter status, honest unavailable (Phase 8 P8-MEDIA-1) |
| POST | `/api/voice/notes` | Yes | Save voice note audio + transcript (Phase 8 P8-MEDIA-1) |
| POST | `/api/image/remove-background` | Yes | Remove background (engine or labelled local) (Phase 8 P8-MEDIA-1) |
| POST | `/api/image/compare` | Yes | Two-photo deterministic diff stats (Phase 8 P8-MEDIA-1) |
| POST | `/api/learn/progress` | Yes | Save learner progress (Phase 8 P8-RESEARCH-1) |
| GET | `/api/learn/progress` | Yes | Learner progress + resume list (Phase 8 P8-RESEARCH-1) |
| POST | `/api/research/clarify` | Yes | Clarifying questions before searching (Phase 8 P8-RESEARCH-1) |
| GET | `/api/research/focuses` | Yes | Research source focuses (Phase 8 P8-RESEARCH-1) |
| POST | `/api/research/double-check` | Yes | Claim double-check with spans (Phase 8 P8-RESEARCH-1) |
| GET | `/api/research/suggestions` | Yes | Own-history search suggestions (Phase 8 P8-RESEARCH-1) |
| POST | `/api/security-review/export` | Yes | SARIF/GitHub annotation export (defensive) (Phase 8 P8-RESEARCH-1) |
| POST | `/api/security-review/scope-check` | Yes | scope.yaml enforcement check (Phase 8 P8-RESEARCH-1) |
| POST | `/api/security-review/evidence-report` | Yes | Evidence report from validated findings (Phase 8 P8-RESEARCH-1) |
| GET | `/api/telemetry/contract` | Yes | Telemetry contract v1 (Phase 8 P8-MISC-1) |
| POST | `/api/telemetry/conformance` | Yes | Telemetry conformance check (Phase 8 P8-MISC-1) |
| GET | `/api/chat/code-execution/admin` | Yes | Code-execution admin status (Phase 8 P8-MISC-1) |
| POST | `/api/code-agent/lsp` | Yes | LSP-lite queries (Phase 8 P8-MISC-1) |
| POST | `/api/code-agent/ghost-text` | Yes | Ghost-text completion (Phase 8 P8-MISC-1) |
| POST | `/api/code-agent/next-edit` | Yes | Next-edit suggestion, abstains (Phase 8 P8-MISC-1) |
| POST | `/api/models/what-if` | Yes | Model what-if simulation (estimate) (Phase 8 P8-MISC-1) |
| POST | `/api/models/cluster-fit` | Yes | Cluster fit estimate (Phase 8 P8-MISC-1) |
| GET | `/api/models/storage-plan` | Yes | Storage planner (Phase 8 P8-MISC-1) |
| POST | `/api/models/batch-inference` | Yes | Batch dataset inference (Phase 8 P8-MISC-1) |
| GET | `/api/models/ollama/{model}/modelfile` | Yes | Ollama Modelfile show (Phase 8 P8-MISC-1) |
| GET | `/api/system/subscription-clis` | Yes | Detect subscription CLIs (Phase 8 P8-MISC-1) |
| POST | `/api/system/subscription-clis/{cli_id}/ask` | Yes | Confirm-gated subscription CLI ask (Phase 8 P8-MISC-1) |
| GET | `/api/image/admin` | Yes | Image engines admin (Phase 8 P8-MISC-1) |
| POST | `/api/knowledge/grounded-answer` | Yes | Source-grounded-only answer with abstention (Phase 8 P8-MISC-1) |
| GET | `/api/briefing/today` | Yes | Daily brief: calendar+email, deterministic (Phase 8 P8-CHAT-2) |
| GET | `/api/chats/{chat_id}/overview` | Yes | Conversation overview map (Phase 8 P8-CHAT-2) |
| POST | `/api/chats/{chat_id}/lock` | Yes | Lock/unlock chat (Phase 8 P8-CHAT-2) |
| POST | `/api/chats/{chat_id}/messages/{message_id}/favourite` | Yes | Favourite message (Phase 8 P8-CHAT-2) |
| POST | `/api/chats/{chat_id}/messages/{message_id}/rewrite` | Yes | Rewrite reply in a style, version kept (Phase 8 P8-CHAT-2) |
| POST | `/api/chats/{chat_id}/messages/{message_id}/drafts` | Yes | Multiple reply drafts, unsaved until applied (Phase 8 P8-CHAT-2) |
| POST | `/api/chats/{chat_id}/message-pair` | Yes | Add manual message pair (Phase 8 P8-CHAT-2) |
| POST | `/api/chats/{chat_id}/background-command` | Yes | Background command to chat, approval tiers (Phase 8 P8-CHAT-2) |
| GET | `/api/chats/{chat_id}/background-command/{job_id}` | Yes | Background command status (Phase 8 P8-CHAT-2) |
| POST | `/api/email/accounts/{account_id}/search` | Yes | Email server SEARCH (Phase 8 P8-CHAT-2) |
| GET | `/api/version` | Yes | Ollama-compatible version (Sangam key required) (Phase 8 P8-CONN-1) |
| GET | `/api/tags` | Yes | Ollama-compatible model list (Phase 8 P8-CONN-1) |
| POST | `/api/generate` | Yes | Ollama-compatible generate; /api/chat also served (Phase 8 P8-CONN-1) |
| POST | `/api/chat` | Yes | Ollama-compatible chat (Phase 8 P8-CONN-1) |
| GET | `/api/code-agent/depth/panes` | Yes | Browser pane sessions (Phase 8 P8-CODE-2) |
| POST | `/api/code-agent/depth/panes` | Yes | Open browser pane (throwaway profile) (Phase 8 P8-CODE-2) |
| POST | `/api/code-agent/depth/panes/{pane_id}/act` | Yes | Record pane action (Phase 8 P8-CODE-2) |
| POST | `/api/code-agent/depth/batch/plan` | Yes | Batch/headless plan (Phase 8 P8-CODE-2) |
| GET | `/api/code-agent/depth/machines` | Yes | SSH machine registry (key-path only) (Phase 8 P8-CODE-2) |
| POST | `/api/code-agent/depth/machines` | Yes | Add SSH machine, passwords refused (Phase 8 P8-CODE-2) |
| POST | `/api/code-agent/depth/helpers` | Yes | Code-graph/deploy/CI helper shapes (Phase 8 P8-CODE-2) |
| POST | `/api/eval-suites/{suite_id}/temperature-fit` | Yes | Temperature fitting ECE/Brier/NLL (Phase 8 P8-EVAL-2) |
| POST | `/api/eval-depth/skill-gate` | Yes | Per-skill security+eval CI gate (Phase 8 P8-EVAL-2) |
| POST | `/api/eval-depth/corpus/import` | Yes | External corpus import to unapproved suite (Phase 8 P8-EVAL-2) |
| POST | `/api/eval-depth/visual-benchmark` | Yes | Visual-vs-text retrieval harness (Phase 8 P8-EVAL-2) |
| GET | `/api/eval-depth/image-templates` | Yes | Image prompt template gallery (Phase 8 P8-EVAL-2) |
| POST | `/api/eval-depth/image-templates/{template_id}/render` | Yes | Render template preview (Phase 8 P8-EVAL-2) |
| POST | `/api/eval-depth/trained-models/train` | Yes | Training request (honest 422, no GPU training) (Phase 8 P8-EVAL-2) |
| POST | `/api/eval-depth/trained-models` | Yes | Register trained model/LoRA (Phase 8 P8-EVAL-2) |
| GET | `/api/eval-depth/trained-models` | Yes | List trained models (Phase 8 P8-EVAL-2) |
| PATCH | `/api/eval-depth/trained-models/{model_id}` | Yes | Edit trained model (Phase 8 P8-EVAL-2) |
| POST | `/api/eval-depth/trained-models/{model_id}/activate` | Yes | Activate/rollback trained model (Phase 8 P8-EVAL-2) |
| DELETE | `/api/eval-depth/trained-models/{model_id}` | Yes | Delete trained model (Phase 8 P8-EVAL-2) |
| GET | `/api/eval-depth/serving` | Yes | Trained-model serving view (Phase 8 P8-EVAL-2) |
| GET | `/api/writing/dictionary` | Yes | Local dictionary/thesaurus lookup (Phase 8 P8-CONN-2) |
| POST | `/api/writing/wordlist` | Yes | Own wordlist add (Phase 8 P8-CONN-2) |
| POST | `/api/writing/tag` | Yes | Rule POS tagger (Phase 8 P8-CONN-2) |
| POST | `/api/knowledge/entities/classify` | Yes | Entity typing (Phase 8 P8-CONN-2) |
| POST | `/api/research/prediction-report` | Yes | Prediction report scaffold (Phase 8 P8-CONN-2) |
| POST | `/api/knowledge/seed` | Yes | URL seeder discovery (Phase 8 P8-CONN-2) |
| GET | `/api/media-history` | Yes | Unified media history (Phase 8 P8-CONN-2) |
| GET | `/api/artifacts/{artifact_id}/mcp` | Yes | Artifact MCP bindings (Phase 8 P8-CONN-2) |
| POST | `/api/artifacts/{artifact_id}/mcp/bindings` | Yes | Bind MCP tool to artifact (consent) (Phase 8 P8-CONN-2) |
| POST | `/api/artifacts/{artifact_id}/mcp/call` | Yes | Artifact MCP call, bound tools only (Phase 8 P8-CONN-2) |
| POST | `/api/artifacts/{artifact_id}/export` | Yes | Export document/sheet/slides locally (PDF/Word/Excel/PowerPoint/HTML/MD/TXT/CSV), unsaved draft too (Phase 9 P9-EXIST) |
| POST | `/api/artifacts/import-sheet` | Yes | Import a CSV/Excel file as an owner-scoped spreadsheet — formulas, formats, widths, all sheets (Phase 10 P10-SHEET) |
| POST | `/api/artifacts/{artifact_id}/export` | Yes | Export document/sheet/slides locally (PDF/Word/Excel/PowerPoint/HTML/MD/TXT/CSV), unsaved draft too; drag-editor decks export positioned PowerPoint/PDF with speaker notes (Phase 9 P9-EXIST, Phase 10 P10-SLIDES); Word export can mark tracked changes (real w:ins/w:del) against a saved revision (P15-OFFICE) |
| POST | `/api/connectors/{name}/import` | Yes | Cloud-picker import to Knowledge (Phase 8 P8-CONN-2) |
| GET | `/api/agents/shared` | No | Shared-agent shell; token in fragment (SB-08) |
| POST | `/api/agents/shared` | No | Sanitised agent card for token in body, expiry/revoke (SB-08) |
| GET | `/api/agents/skill-graph` | Yes | Skill graph (Phase 8 P8-AGENT-2) |
| GET | `/api/agents/registry-freshness` | Yes | Local registry freshness (Phase 8 P8-AGENT-2) |
| POST | `/api/agents/registry-freshness/refresh` | Yes | Reload local registry (Phase 8 P8-AGENT-2) |
| GET | `/api/agents/model-skills` | Yes | Per-model skill bindings (Phase 8 P8-AGENT-2) |
| PUT | `/api/agents/model-skills` | Yes | Save per-model skill binding (Phase 8 P8-AGENT-2) |
| DELETE | `/api/agents/model-skills/{model_id}` | Yes | Delete per-model skill binding (Phase 8 P8-AGENT-2) |
| POST | `/api/agents/route/dry-run` | Yes | Agent dry-route preview (Phase 8 P8-AGENT-2) |
| POST | `/api/agents/code-review/two-axis` | Yes | Two-axis code review (Phase 8 P8-AGENT-2) |
| POST | `/api/agents/{agent_id}/share` | Yes | Share agent by link / revoke (Phase 8 P8-AGENT-2) |
| GET | `/api/agents/{agent_id}/diary` | Yes | Agent diary (Phase 8 P8-AGENT-2) |
| POST | `/api/agents/{agent_id}/diary` | Yes | Add diary entry (Phase 8 P8-AGENT-2) |
| DELETE | `/api/agents/{agent_id}/diary/{entry_id}` | Yes | Delete diary entry (Phase 8 P8-AGENT-2) |
| GET | `/api/teams/council/lenses` | Yes | Council lens library (Phase 8 P8-AGENT-2) |
| POST | `/api/teams/council/dry-route` | Yes | Council dry-route preview (Phase 8 P8-AGENT-2); seat distribution across supplied models is hypothetical preview only — a real run is one model, three lenses, never multi-model routing (PROG-PREOWNER-02) |
| GET | `/api/chats` | Yes | Search visible titles and messages with `q` and filter by archive, model, group, project, date, tag or cited source URL or ID. Pass `X-Sangam-History-Cursor` as the `before` parameter with the same filters to continue beyond the first 100 chats. |
| POST | `/api/chats` | Yes | Create a chat owned by the signed-in account |
| POST | `/api/chats/import` | Yes | Restore up to 50,000 messages from a version 1 Sangam JSON transcript up to 32 MiB into a new private chat with fresh IDs. A transcript whose export provenance says legacy imports ownerless (claimable via the chat claim endpoint); an owned-provenance transcript imports importer-owned and is audited (`chat.import`); an old transcript without provenance imports importer-owned, as before |
| GET | `/api/chats/{id}` | Yes | Get one page of a chat's history: `limit` (default 200, clamped 1–200) and `before=<message_id>` (exclusive cursor; no `before` returns the latest page, chronological within the page). `message_count` is the total, `history_revision` the full-history revision, `has_more` whether older messages exist. A chat with ≤ 200 messages behaves as before; there is no whole-history read — page with `before` cursors, or use the streaming JSON export. |
| PATCH | `/api/chats/{id}` | Yes | Rename or group a conversation |
| PUT | `/api/chats/{id}/archive` | Yes | Archive or restore a conversation |
| DELETE | `/api/chats/{id}` | Yes | Delete a chat only its effective owner may delete: the caller directly owns it (`Chat.owner_id`) or owns it via its project (`Project.user_id`); a chat effectively owned by another account — including one directly owned by another account inside the caller's own project — returns 404 "Chat not found" (stabilisation batch 7, D-STAB7-4), and an ownerless chat with no project returns 403 (claim it first). A successful delete is recorded in the audit log (`chat.delete`). The delete also detaches the deleter's own notebook sources pointing at the chat (`kind="chat"`, `ref` is the chat id, every notebook of theirs); another account's sources pointing at the same chat are never touched. |
| POST | `/api/chats/{id}/claim` | Yes | Claim a legacy (ownerless) chat for the signed-in account. Returns the owner and whether the chat was legacy. A chat effectively owned by another account — directly (`Chat.owner_id`) or via its project (`Project.user_id`) — returns 404 "Chat not found" — indistinguishable from a missing chat (stabilisation batch 7, D-STAB7-4) — and its owner is never changed; the claim is recorded in the audit log (`chat.claim`) as well as on the row. After the claim a chat with no project is listed, read and deleted only by the claimer; its messages and attachments inherit the chat owner for access, and a chat-generated-media blob referenced only by the newly claimed chat becomes claimable afterwards. |
| GET | `/api/chats/{id}/summary` | Yes | Rolling summary + topics |
| GET | `/api/chats/{id}/export` | Yes | Download Markdown or stream a version 1 Sangam JSON transcript with attachment references. The JSON export carries ownership provenance (`conversation.provenance`: legacy flag + opaque owner id, never email/name); Markdown is unchanged. An export by someone other than the chat's effective owner is audited (`chat.export`) |
| GET | `/api/chats/{id}/share` | Yes | Read snapshot status or preview exact text, optionally for a saved message |
| PUT | `/api/chats/{id}/share` | Yes | Publish a reviewed project conversation or message snapshot |
| DELETE | `/api/chats/{id}/share` | Yes | Revoke the account's active conversation or message snapshot |
| GET | `/api/privacy/chat-shares` | Yes | List active snapshot metadata without bearer tokens |
| GET | `/api/chats/shared` | No | Open the text-only recipient page |
| POST | `/api/chats/shared` | No | Read a snapshot using its unexpired bearer token in the request body |
| POST | `/api/chats/{id}/messages` | Yes | Append message (used by Agent mode) |
| POST | `/api/chats/{id}/messages/{message_id}/artifacts/{position}` | Yes | Save or reopen one generated artifact from the saved reply. Links are private to the account and retain the original revision. |
| POST | `/api/chats/{id}/messages/{message_id}/document` | Yes | Save a reply once, or reopen the same account's existing Documents artifact |
| POST | `/api/chats/{id}/messages/{message_id}/code-document` | Yes | Save or reopen the same rendered code selection as a private Documents artifact |
| POST | `/api/chats/{id}/messages/{message_id}/tool-calls/{tool_call_id}/retry` | Yes | Re-run one failed read-only tool call from a saved reply in place (P1 continue-retry, SG-0378); mutating tools are never re-run, completed calls and bad stored arguments are 422, wrong owner is 404; the turn's text is not regenerated |
| GET | `/api/chats/{id}/messages/{message_id}/attachments/{attachment_id}` | Yes | Read an uploaded-file preview or stored input or generated media linked to a visible chat message |
| GET | `/api/chats/{id}/messages/{message_id}/last-failure` | Yes | Read the current account's last failed regeneration of a saved reply |
| POST | `/api/chats/{id}/branches` | Yes | Create an account-owned conversation from a visible saved message prefix, with an optional edited prompt |
| GET | `/api/chats/{id}/instructions` | Yes | Read conversation instructions, saved memory and archive review preferences |
| PUT | `/api/chats/{id}/instructions` | Yes | Update conversation preferences with the previously read values |
| GET | `/api/privacy/archive-review` | Yes | List archived conversations due for manual retention review |
| PUT | `/api/messages/{id}/labels` | Yes | Update an individual message's pin, favorite and tags |
| POST | `/api/messages/{id}/feedback` | Yes | Message quality feedback (up/down + note) |
| POST | `/api/files` | Yes | Upload a document and optionally link it to a project |
| GET | `/api/files` | Yes | Search upload metadata with an optional owned project filter. `q` matches the filename OR the extracted file text (Phase 2B batch OPT-7). Paginate by offset or pass both `cursor_created_at` and `cursor_id` from the last row. |
| GET | `/api/files/{id}/preview` | Yes | Read a bounded extracted-text preview |
| GET | `/api/files/{file_id}/passage` | Yes | Exact chunk passage for a citation anchor (`chunk_index` or `element_id`) with neighbouring chunks; same visibility gate as preview, other-owner 404, out-of-range anchor honest 404 (Phase 4 P4-G1) |
| GET | `/api/files/{id}/view` | Yes | Serve a rendered preview inline — PDF and images only (Phase 2B batch OPT-7); other types answer 400, never served inline |
| GET | `/api/files/{id}/download` | Yes | Download the original bytes of an owned upload |
| PATCH | `/api/files/{id}` | Yes | Rename an owned upload (Phase 2B batch OPT-7): the extension must stay the same, the disk file is renamed too, a no-op returns the current row; wrong owner or missing row answers 404 |
| POST | `/api/files/{id}/move` | Yes | Move an owned upload between the caller's own projects (Phase 2B batch OPT-7): `project_id` null unlinks it from all of the caller's projects; a target project owned by another account answers 404 |
| DELETE | `/api/files/{id}` | Yes | Delete an owned upload and its search chunks. Incomplete cleanup after a deletion commits returns `file_cleanup_pending`. The delete also detaches the deleter's own notebook sources backed by the file: `kind="file"` sources (`ref` is the file id) and, since the Phase 1 follow-up, `kind="url"` sources (`file_id` is the file id); a second account's sources are never touched. |
| POST | `/api/files/{id}/claim` | Yes | Claim a legacy (ownerless) upload for the signed-in account. Returns the owner and whether the row was legacy. A row already owned by another account returns 404 "Uploaded file not found" — indistinguishable from a missing row (stabilisation batch 7, D-STAB7-4) — and its owner is never changed; the claim is recorded in the audit log (`file.claim`) as well as on the row. After the claim the row is visible, previewable, downloadable (when original bytes exist) and deletable only by the claimer. |
| GET | `/api/projects` | Yes | List active or archived projects for the signed-in account, or projects shared with them (`?shared=true`, P1 workspace-features, SG-0732); `q=` searches name/instructions (P15-CAPABILITY) |
| POST | `/api/projects` | Yes | Create a project with optional Chat instructions, memory, default model and model-tool setting |
| POST | `/api/projects/import` | Yes | Restore a version 1 or 2 snapshot into a new project. A conversation whose provenance says legacy, or names another account as owner, imports ownerless (visible to the project owner, never silently re-owned); a legacy v2 UploadedFile source restores ownerless, while a legacy Artifact/Notebook/NotebookSource is dropped with a warning count (`dropped_sources`) and an audit row (`project.import`); snapshots without provenance import importer-owned, as before |
| GET | `/api/projects/{id}` | Yes | Read project settings and linked sources (owner or member; members see their role, P1 workspace-features, SG-0732) |
| GET | `/api/projects/{id}/search` | Yes | Search project conversations, files, saved documents, notes and webpages |
| GET | `/api/projects/{id}/export` | Yes | Download a project transcript and source manifest, optionally with saved source text, memory, source settings and the project plan. Each exported conversation carries ownership provenance (legacy flag + opaque owner id); v2 sources carry a legacy flag (files from the row owner, documents/notes/webpages are owner-filtered so never legacy) |
| GET | `/api/projects/{id}/pack-preview` | Yes | Preview a "Pack project" export (Phase 3 P3-1, renamed P3-50): per-file token counts (cl100k_base), total tokens, excluded/redacted lists + per-file inclusion (included/excluded + reason) — shown before exporting |
| GET | `/api/projects/{id}/pack` | Yes | Download a "Pack project" export (Phase 3 P3-1, renamed P3-50): the project's linked files, documents, notes and webpages as one AI-friendly Markdown or XML file, secret-scrubbed; `include`/`ignore` globs, `fail_on_secrets` (default strict), `max_tokens_per_part` (default 100,000) and `part` params; multi-part download without `?part=` is a 409 with the part list |
| POST | `/api/projects/{project_id}/pack-to-chat` | Yes | Copy a pack to chat (Phase 3 P3-50): creates a chat in the project and appends one user message per part carrying the pack; owner-only, like chat creation; strict 422 creates no chat |
| PUT | `/api/projects/{id}` | Yes | Update project settings with an optional expected settings revision (editor members may change name/instructions/default_model only, P1 workspace-features, SG-0732) |
| PUT | `/api/projects/{id}/archive` | Yes | Archive or restore a project and keep its sources |
| GET | `/api/projects/{id}/members` | Yes | List a project's members (owner + members, P1 workspace-features, SG-0732) |
| GET | `/api/projects/{id}/tasks` | Yes | List a project's tasks (owner + members; tasks belong to the project owner, P1 workspace-completeness, SG-0093) |
| POST | `/api/projects/{id}/tasks` | Yes | Create a task scoped to a project (owner only; non-owners get the 404, P1 workspace-completeness, SG-0093) |
| POST | `/api/projects/{id}/members` | Yes | Grant an account access to a project by username, as viewer or editor (owner only, P1 workspace-features, SG-0732) |
| DELETE | `/api/projects/{id}/members/{user_id}` | Yes | Revoke a member's access; a member may remove themselves (P1 workspace-features, SG-0732) |
| GET | `/api/projects/{id}/deletion-review` | Yes | Review project deletion counts and the current review revision |
| DELETE | `/api/projects/{id}` | Yes | Confirm reviewed deletion, revoke project shares and retain conversations privately |
| PUT | `/api/projects/{id}/source-settings/{kind}/{source_id}` | Yes | Set priority and trust for a linked source |
| PUT | `/api/projects/{id}/chats/{chat_id}` | Yes | Assign or remove a conversation |
| POST | `/api/projects/{id}/chats/{chat_id}/replies/{message_id}/document` | Yes | Save a reply as a reusable Document in its project |
| GET | `/api/projects/{id}/plan` | Yes | Read project tasks, milestones, progress and the next task |
| POST | `/api/projects/{id}/plan` | Yes | Create a task or milestone |
| PUT | `/api/projects/{id}/plan/{item_id}` | Yes | Update a task or milestone with an expected revision |
| DELETE | `/api/projects/{id}/plan/{item_id}` | Yes | Delete a task or milestone with an expected revision |
| POST | `/api/projects/{pid}/specs` | Yes | Create a project spec: advance constitution → spec → clarify → plan → tasks, publish each stage as a versioned spec artifact (Phase 3 P3-12) |
| GET | `/api/projects/{pid}/specs` | Yes | List a project's specs with live chain state (Phase 3 P3-12) |
| PUT | `/api/projects/{id}/files/{file_id}` | Yes | Add or remove a file reference |
| PUT | `/api/projects/{id}/documents/{artifact_id}` | Yes | Add or remove a saved document reference |
| GET | `/api/projects/{id}/note-options` | Yes | Find eligible notebook notes by title or notebook name |
| PUT | `/api/projects/{id}/notes/{note_id}` | Yes | Add or remove a notebook note reference |
| GET | `/api/projects/{id}/webpage-options` | Yes | Find eligible saved notebook webpages by URL or notebook name |
| PUT | `/api/projects/{id}/webpages/{source_id}` | Yes | Add or remove a saved webpage reference |
| POST | `/api/media/upload` | Yes | Upload an image or audio file as an account-owned attachment |
| GET | `/api/media/{media_id}` | Yes | Serve stored media file, owner-required by default (Phase 5): an owned sidecar serves only to its owner, a legacy (ownerless) sidecar is not served here — it stays reachable through the chat attachment route, which checks the caller can see the referencing message. |
| DELETE | `/api/media/{media_id}` | Yes | Delete one of the caller's own media files, bytes + sidecar (P16-LEFTOVERS; owner-required — another account's or legacy ownerless media is the same 404 as missing, claim legacy first). Enables real Undo for agent-created media such as edit_photo copies |
| POST | `/api/media/{media_id}/claim` | Yes | Claim a legacy (ownerless) media sidecar for the signed-in account. Returns the owner and whether the sidecar was legacy. A sidecar already owned by another account returns 404 "Media not found" — indistinguishable from a missing sidecar (stabilisation batch 7, D-STAB7-4) — and its owner is never changed; the claim is recorded in the audit log (`media.claim`) as well as in the sidecar. After the claim the media is servable only by the claimer. A media id with no sidecar returns 404. |
| GET | `/api/media/{media_id}/export` | Yes | Export one media attachment as a `sangam.media` v1 bundle (bytes + recipe, new id on import) (Phase 3 P3-36) |
| POST | `/api/media/import` | Yes | Import a `sangam.media` v1 bundle; new id assigned, recipe restored verbatim (Phase 3 P3-36) |
| POST | `/api/media/{media_id}/rerun` | Yes | Re-execute the stored recipe exactly (same prompt/model/seed/parameters) through the existing generation seam; new artifact linked via `source_media_id`; no recipe → 409, never invented (Phase 3 P3-36) |
| POST | `/api/media/{media_id}/vary` | Yes | Edit the stored recipe (prompt/seed/parameters) and re-execute it; new artifact linked to the original (Phase 3 P3-36) |
| POST | `/api/chat-generated-media/{media_id}/claim` | Yes | Claim a legacy chat-generated media blob for the signed-in account. Claimable only when the caller effectively owns every referencing chat (`Chat.owner_id`, else the owning user of its project); a blob referenced by another account's chat, or by chats of different owners, returns 404 "Chat-generated media not found" — indistinguishable from a missing blob (stabilisation batch 7, D-STAB7-4) — and stays legacy, while an unreferenced blob or one referenced only by an ownerless chat returns 409. The claim is recorded in the `chat_generated_media_ownership` table and in the audit log (`generated_media.claim`); the blob bytes are never altered. After the claim the blob's bytes serve only to the claimer. |
| GET | `/api/user/settings` | Yes | Get all settings (Phase 2) |
| PUT | `/api/user/settings` | Yes | Update settings |
| GET | `/api/memory` | Yes | List or rank saved memories visible to this account, including installation memories |
| POST | `/api/memory` | Yes | Save a memory |
| DELETE | `/api/memory/{id}` | Yes | Forget a visible memory |
| GET | `/api/memory/stats` | Yes | Count visible saved memories by kind |
| POST | `/api/memory/consolidate` | Yes | Decay + prune stale memories |
| PUT | `/api/memory/{id}/move` | Yes | Move a visible memory to a group or folder while retaining its ID |
| GET | `/api/memory/rooms` | Yes | Rooms/drawers hierarchy + counts |
| GET | `/api/memory/rooms/{room}/{drawer}` | Yes | Memories in one room/drawer |
| POST | `/api/memory/extract` | Yes | On-demand LLM fact extraction, saved as semantic memories (Batch 4); the response names the provider recipient (`recipient`, null with no model configured) and the background chat path writes a `memory.extract` audit row (SG-0139) |
| GET | `/api/memory/entities` | Yes | List memory entities (Batch 4) |
| GET | `/api/memory/entities/{name}/timeline` | Yes | Entity timeline, open + closed relations (Batch 4) |
| POST | `/api/memory/entities/extract` | Yes | LLM extraction + entity/relation upsert, heuristic fallback without a model (Batch 4); the response names the provider recipient (`recipient`, null on the heuristic fallback) (SG-0139) |
| POST | `/api/memory/transcripts` | Yes | Store a verbatim transcript message, no cap (Batch 4) |
| GET | `/api/memory/transcripts` | Yes | List transcripts, newest first (Batch 4) |
| GET | `/api/memory/transcripts/{transcript_id}` | Yes | Read one transcript |
| PUT | `/api/memory/{id}` | Yes | Update the supplied fields of a visible memory, including kind and scope (project scope needs an owned project, chat scope a visible chat; P14-CAPABILITY) |
| POST | `/api/memory/reflect` | Yes | Read-only reflection over visible account memories and entity timelines, with 503 when unavailable |
| POST | `/api/notebooks` | Yes | Create a notebook (Batch 4) |
| GET | `/api/notebooks` | Yes | List notebooks (Batch 4) |
| GET | `/api/notebooks/{id}` | Yes | Get a notebook (Batch 4) |
| PUT | `/api/notebooks/{id}` | Yes | Update a notebook (Batch 4) |
| DELETE | `/api/notebooks/{id}` | Yes | Delete a notebook + children (Batch 4) |
| POST | `/api/notebooks/{id}/sources` | Yes | Add a notebook source (file/url/note/chat) (Batch 4) |
| GET | `/api/notebooks/{id}/sources` | Yes | List notebook sources (Batch 4) |
| PUT | `/api/notebooks/{id}/sources/{source_id}/context` | Yes | Set a source context mode (Batch 4) |
| DELETE | `/api/notebooks/{id}/sources/{source_id}` | Yes | Delete notebook source (RL seam row) |
| GET | `/api/notebooks/{id}/transform-library` | Yes | Built-in content-transform library (Summarise, Extract timeline, FAQ, Key claims) (Phase 3 P3-28) |
| POST | `/api/notebooks/{id}/transform-library/seed` | Yes | Seed the built-in transform library into the notebook (idempotent) (Phase 3 P3-28) |
| POST | `/api/notebooks/{id}/saved-transforms/{transform_id}/run` | Yes | Run a saved transform on the notebook (transform + note + insights; 503 with no model) (Phase 3 P3-28) |
| GET | `/api/notebooks/{id}/retrieve` | Yes | Retrieve notebook context honouring context modes (Batch 4) |
| POST | `/api/notebooks/{id}/notes` | Yes | Add a notebook note (Batch 4) |
| GET | `/api/notebooks/{id}/notes` | Yes | List notebook notes with outgoing links (Batch 4) |
| GET | `/api/notebooks/{id}/notes/{note_id}` | Yes | Get a note with outgoing wiki-links (Batch 4) |
| POST | `/api/notebooks/{id}/notes/from-chat` | Yes | Save a chat message as a note; 404 if missing (Batch 4) |
| GET | `/api/notebooks/{id}/notes/{note_id}/backlinks` | Yes | Notes linking [[this title]] (Batch 4) |
| PUT | `/api/notebooks/{id}/notes/{note_id}` | Yes | Update a note; title change renames with link propagation (Deep-read merge) |
| DELETE | `/api/notebooks/{id}/notes/{note_id}` | Yes | Delete notebook note (RL seam row) |
| POST | `/api/notebooks/{id}/notes/{note_id}/extract-section` | Yes | Extract a section into a new note; source keeps a [[link]] (Deep-read merge) |
| GET | `/api/notebooks/{id}/notes/{note_id}/expand` | Yes | Token-budgeted graph-expansion retrieval from a seed note (Deep-read merge) |
| POST | `/api/notebooks/{id}/transforms` | Yes | Run a prompt over sources; stored as transform + note (Batch 4) |
| GET | `/api/notebooks/{id}/transforms` | Yes | List notebook transforms (Batch 4) |
| GET | `/api/settings/providers` | Yes | Provider key status for the signed-in account (legacy rows `legacy: true`, no masked fragment) |
| PUT | `/api/settings/providers/{id}/key` | Yes | Save the signed-in account's API key (audited `provider_key.set`); the id/local checks come from `providers/config_validation.py::validate_provider_configuration` (registered id, local needs no key; unknown id 404, local provider 400, blank key 422) |
| POST | `/api/settings/providers/{id}/key/test` | Yes | Test a candidate provider key WITHOUT persisting it (REF-3 / D-REF-19d); a rejected key is never stored |
| DELETE | `/api/settings/providers/{id}/key` | Yes | Remove the signed-in account's key, or a legacy (ownerless) key (audited `provider_key.delete` when a row is deleted) |
| GET | `/api/settings/providers/{id}/models/refresh` | Yes | Re-fetch models for one provider using the signed-in account's key (400 when none); when the fetch returns zero models the key is probed (`providers/model_discovery.py::probe_provider_key`, per-shape auth-error code) and a rejected key returns success=false with `key_invalid: true` instead of a silent empty success |
| POST | `/api/settings/providers/{provider_id}/auto-assign` | Yes | Test the provider key, then assign language/embedding role defaults on success only (Phase 3 P3-28) |
| GET | `/api/settings/providers/{provider_id}/role-defaults` | Yes | Stored role defaults for one provider (404 when none assigned) (Phase 3 P3-28) |
| GET | `/api/knowledge/graph` | Yes | Unified knowledge graph (Phase 3) |
| GET | `/api/knowledge/graph/enrichers` | Yes | Registry of pluggable graph enrichers: small typed actions keyed by node type (file_imports, file_dependents, symbol_callers, symbol_callees, entity_related, entity_web_sources) with declared input/output types (Phase 3 P3-39) |
| POST | `/api/knowledge/graph/enrich` | Yes | Run one enricher on one graph node; returns only the delta (new nodes/edges, each citing its source) — pure additions, never rewrites or deletes existing graph content; per-enricher failure → 200 with empty delta + `errors` (Phase 3 P3-39) |
| GET | `/api/knowledge/graph/mind-map` | Yes | Mind-map view of a Knowledge collection: explorable concept graph (entities/topics + relationships) from the existing graph store, read-only (Phase 3 P3-62) |
| GET | `/api/learnings` | Yes | List learnings (recorded decisions, gotchas, ruled-out approaches) with scope filters (Phase 3 P3-15) |
| POST | `/api/learnings` | Yes | Save a learning as a file-backed Markdown record; defense scan refuses credentials (Phase 3 P3-15) |
| GET | `/api/learnings/{learning_id}` | Yes | One learning with its overrides (Phase 3 P3-15) |
| POST | `/api/learnings/{learning_id}/supersede` | Yes | Supersede a learning (derived, never rewrites the file) (Phase 3 P3-15) |
| GET | `/api/learnings/context` | Yes | Learnings injected into the next run's context, scoped per-user / per-project / per-team (Phase 3 P3-15) |
| POST | `/api/learnings/check` | Yes | Decision check: does a change contradict a recorded learning (deterministic glob/symbol + keyword match, no LLM in the gate) (Phase 3 P3-15) |
| GET | `/api/learnings/overrides` | Yes | List recorded decision-check overrides (Phase 3 P3-15) |
| POST | `/api/learnings/overrides` | Yes | Record an explicit override for one run (Phase 3 P3-15) |
| GET | `/api/knowledge/search` | Yes | Search visible saved memories, document filenames and conversation text |
| GET | `/api/knowledge/memory/{memory_id}` | Yes | Preview a saved memory visible to the current account |
| GET | `/api/knowledge/retrieve` | Yes | Hybrid retrieval over documents (Phase 2) |
| GET | `/api/knowledge/documents/{file_id}/structure` | Yes | Parsed document structure: sections + elements with `belongs_to` chains, table interpretations, LaTeX equations, image nodes with caption status (Phase 3 P3-25) |
| POST | `/api/knowledge/ingest-url` | Yes | Ingest a public page as a document (Phase 2) |
| POST | `/api/knowledge/extract` | Yes | Read one public page or document as clean structured content (title, Markdown, headings with anchors, classified links, images, spreadsheet-ready tables with CSV/records, structured lists, code blocks, JSON-LD/OpenGraph metadata, discovered feeds; feed/PDF/CSV/JSON URLs return entries/page text/tables/data); `save:true` stores it owner-scoped in Knowledge (P17-EXTRACT, deepened P18-EXTRACT) |
| POST | `/api/workflows` | Yes | Create a DAG workflow (Phase 3) |
| POST | `/api/workflows/preview` | Yes | Validate a draft workflow and list nodes in execution order |
| POST | `/api/workflows/effect-preview` | Yes | SB-02: exact send effects (recipient/destination) + ack hash for an unsaved definition, for the plain confirm before arming |
| GET | `/api/workflows/{workflow_id}/effect-preview` | Yes | SB-02: exact send effects + ack hash/current for a saved workflow (enable-toggle confirm) |
| GET | `/api/workflows` | Yes | List workflows (Phase 3) |
| GET | `/api/workflows/{id}` | Yes | Get workflow (Phase 3) |
| PUT | `/api/workflows/{id}` | Yes | Update workflow, version bumps on definition change (Phase 3) |
| DELETE | `/api/workflows/{id}` | Yes | Delete workflow (Phase 3) |
| POST | `/api/workflows/{id}/run` | Yes | Run workflow manually — 202, executes in the background; poll the single-run GET for live status (SG-0637) |
| GET | `/api/workflows/{id}/runs` | Yes | List workflow runs (Phase 3) |
| GET | `/api/workflows/{id}/runs/{run_id}` | Yes | Single-run live status incl. derived summary + blocked node (SG-0634/0645) |
| GET | `/api/workflows/{id}/runs/{run_id}/events` | Yes | Audit trail for one run — lifecycle transitions + human decisions, in order (SG-0640) |
| GET | `/api/workflows/{id}/runs/{run_id}/export` | Yes | Export one run as minimal JSON (`sangam-workflow-run/1`) attachment (OPT-6, 2026-12-08) |
| POST | `/api/workflows/{id}/runs/{run_id}/pause` | Yes | Pause a running run; takes effect at the next node boundary, checkpoint kept (202; SG-0635) |
| POST | `/api/workflows/{id}/runs/{run_id}/cancel` | Yes | Cancel a running/paused run; completed outputs kept, status `cancelled` (202; SG-0635) |
| POST | `/api/workflows/{id}/runs/{run_id}/resume` | Yes | Resume a paused/awaiting/failed/interrupted run from its checkpoint, succeeded nodes reused (202; SG-0635/0636/0641/0643) |
| POST | `/api/workflows/{id}/runs/{run_id}/redirect` | Yes | Redirect a paused/awaiting run — resume with an input patch for the remaining nodes (202; SG-0635) |
| GET | `/api/workflow-runs` | Yes | Recent workflow run summaries for the signed-in account; `?status=` filters (SG-0641) |
| GET | `/api/permissions/tools` | Yes | Full permission matrix (tier per tool) + the account's stored choices (SG-0638/0639) |
| PUT | `/api/permissions/tools/{tool}` | Yes | Set one stored per-tool choice (`ask` / `allow_always` / `deny_always`) (SG-0639) |
| POST | `/api/workflows/{id}/runs/{run_id}/replay` | Yes | Replay a run with the same input (Phase 3) |
| GET | `/api/workflows/{workflow_id}/app` | Yes | App Mode form definition for a workflow — inputs as a fillable form (Phase F P3-76) |
| POST | `/api/workflows/{workflow_id}/app/run` | Yes | Run a workflow from its App Mode form (202) (Phase F P3-76) |
| POST | `/api/workflows/{workflow_id}/runs/{run_id}/rerun-changed` | Yes | Partial re-execution: re-run only nodes whose fingerprint changed since the given run (202) (Phase F P3-76) |
| POST | `/api/workflows/{workflow_id}/runs/{run_id}/rerun-from-step` | Yes | Re-run one step and everything downstream; succeeded upstream steps reused from checkpoint (202) (Phase 10 P10-AUTO) |
| POST | `/api/workflows/{id}/webhook` | Yes | Webhook trigger, token-authenticated (Phase 3) |
| GET | `/api/mcp-catalogue` | Yes | Local curated tool-server catalogue (no remote registry) (Phase 8 P8-BIG-1) |
| GET | `/api/mcp-servers` | Yes | List caller's tool servers; secrets never returned (Phase 8 P8-BIG-1) |
| POST | `/api/mcp-servers/from-catalogue` | Yes | Add catalogue tool server disabled pending exact-command approval (Phase 8 P8-BIG-1) |
| POST | `/api/mcp-servers` | Yes | Add custom tool server disabled pending approval (Phase 8 P8-BIG-1) |
| PUT | `/api/mcp-servers/{server_id}` | Yes | Edit tool server; command/URL change disables and disconnects (Phase 8 P8-BIG-1) |
| POST | `/api/mcp-servers/{server_id}/enable` | Yes | Approve exact hash-pinned command/URL and enable/connect (Phase 8 P8-BIG-1) |
| POST | `/api/mcp-servers/{server_id}/disable` | Yes | Disable and disconnect tool server (Phase 8 P8-BIG-1) |
| DELETE | `/api/mcp-servers/{server_id}` | Yes | Delete tool server (Phase 8 P8-BIG-1) |
| POST | `/api/media-jobs` | Yes | Create a media worker job, runs in background (Phase 4); the job result records the engine recipient (`recipient`, per-stage `recipient` + top-level `recipients` for pipelines) on every terminal path (SG-0139); video kinds (P1 vision cluster, SG-0696/0697): `video_frames` (ffprobe probe + timestamped frame inventory, frames saved as image media attachments) and `video_summary` (frames + audio-track transcript via staged STT + deterministic extractive summary; frames are merged into the result before transcription, so a no-engine failure still preserves them) |
| GET | `/api/media-jobs` | Yes | List media jobs (Phase 4) |
| GET | `/api/media-edit/capabilities` | Yes | Local no-AI video/audio editing availability + operation catalogue (P16-CAPABILITY): system ffmpeg/ffprobe presence and version, plain unavailable note when missing; `local_edit` media-job kind runs trim/join/GIF/extract/mute/speed/shrink/poster (video) and trim/join/clean/even-volume/cut-silence/speed/volume-fade (audio) on this computer — no engine recipient is recorded, options are whitelisted/bounded, MOV/MKV/FLAC uploads accepted |
| GET | `/api/media-jobs/{id}` | Yes | Poll one media job (Phase 4) |
| GET | `/api/motion/engines` | Yes | Motion explainer engine status: which render engine is available (Manim CE via `SANGAM_MOTION_ENGINE_PYTHON`, manimgx unavailable here, fake engine never API-selectable) + honest unavailability reason (Phase 3 P3-41) |
| GET | `/api/motion/templates` | Yes | Motion explainer scene templates (Fourier, Projectile) with declared steps + timestamps (Phase 3 P3-41) |
| POST | `/api/media-jobs/{id}/approve` | Yes | Resume a checkpoint-paused pipeline job; revision cap enforced (Batch 11) |
| POST | `/api/media-jobs/{id}/cancel` | Yes | Request cooperative cancel of a media job; stops after the current stage/span, keeps partial results, status `cancelled` (P1 resilience, SG-0429) |
| POST | `/api/media-jobs/{id}/retry` | Yes | Start a fresh attempt of a failed or cancelled media job as a new job with the same kind+input; the original row stays as the record, other statuses are 409, wrong owner is 404 (P1 continue-retry, SG-0379) |
| DELETE | `/api/media-jobs/{id}` | Yes | Delete own media job (RL seam row) |
| POST | `/api/data-analysis/datasets` | Yes | Create an owner-scoped dataset from pasted CSV (≤ 1 MB / 10,000 rows / 50 columns); returns the preview (sample rows, row count, column types, estimated cells, confirm flag) (SG-0706) |
| GET | `/api/data-analysis/datasets` | Yes | List the signed-in account's datasets |
| GET | `/api/data-analysis/datasets/{id}` | Yes | One dataset + preview; another account gets 404 |
| POST | `/api/data-analysis/runs` | Yes | Start a stepwise analysis run (202); over-threshold datasets (rows > 5,000 or cells > 25,000) need `confirmed: true`, otherwise 409 + preview (SG-0706) |
| GET | `/api/data-analysis/runs` | Yes | List the signed-in account's runs |
| GET | `/api/data-analysis/runs/{id}` | Yes | Poll one run: per-step `pending`/`running`/`done` status + partial results, then the full deterministic result (SG-0710) |
| POST | `/api/data-analysis/runs/{id}/rerun` | Yes | Replay the same spec over the same dataset (202); the deterministic engine must return the identical result hash (SG-0707) |
| GET | `/api/data-analysis/runs/{id}/report` | Yes | Download the run's Markdown report; 409 while the run is unfinished (SG-0708) |
| GET | `/api/data-analysis/runs/{id}/dataset.csv` | Yes | Download the transformed dataset as CSV; 409 while the run is unfinished (SG-0708) |
| POST | `/api/data-analysis/runs/{id}/artifact` | Yes | Turn a completed run's output into an artifact: chart artifact from the run's recommended chart, or doc artifact with the run report when there is no chart; 409 while unfinished, 404 for another account (SG-0340) |
| POST | `/api/documents/summarize` | Yes | Extractive summary of an owned file or inline text (short/medium/long, paragraph/bullets); 422 + bounded preview over the 2,000,000-character limit (SG-0316, SG-0328) |
| POST | `/api/documents/extract-structured` | Yes | Schema-driven structured extraction (text/number/date/email/money/percent) with evidence excerpts; absent fields return null (SG-0317, SG-0321) |
| POST | `/api/documents/compare` | Yes | Compare two documents: similarity, common/only-in-A/only-in-B sentences, per-section overlap (SG-0318) |
| POST | `/api/documents/report` | Yes | Assemble a structured report (executive summary, per-document sourced sections, key facts, comparison) from 1–20 documents (SG-0323) |
| POST | `/api/documents/synthesize` | Yes | Multi-file synthesis: keyword retrieval per file, answer with per-file citations (SG-0320) |
| GET | `/api/documents/{id}/segments` | Yes | Section/page segmentation of an owned file; citations read `filename · p.N · §Section` (SG-0324) |
| POST | `/api/voice/dub` | Yes | True dubbing: timed segments -> fitted SRT/VTT/word-level ASS (Batch 11) |
| POST | `/api/voice/tts/chunked` | Yes | Chunked long-form TTS, WAV join with silence gaps (Batch 11) |
| POST | `/api/voice/audiobook` | Yes | Audiobook plan: chapters/spans/deterministic seeds + manifest (Batch 11) |
| POST | `/api/diagrams/validate` | Yes | Typed-IR validation: architecture/erd/sequence/workflow/timeline (Batch 11); Batch 12 adds architecture `unpinned-measured` parity, `self-loop`, duplicate message/transition ids, typed-id format, `bad-evidence-ref` shape |
| POST | `/api/diagrams/verify` | Yes | Layout verifier: 4px grid, single accent, budgets, overlap (Batch 11); Batch 12 adds measured overlap (WxH px + suggested move), `clipped` (canvas bounds, default 800×600), `low-contrast` (WCAG ≥ 3.0), `canvas`/`background` params |
| POST | `/api/diagrams/export` | Yes | Standalone HTML+SVG diagram export (Batch 11) |
| GET | `/api/diagrams/types` | Yes | Renderable diagram-type catalogue — exactly the 5 types the IR renders (architecture, sequence, erd, workflow, timeline) with template ids (Phase 3 P3-10) |
| POST | `/api/diagrams/import-ir` | Yes | Import Mermaid (flowchart/sequence), PlantUML (class/sequence), draw.io XML or Excalidraw JSON into the typed diagram IR — line-numbered fatal errors, `verify_layout` on every import, nothing imported silently (Phase 3 P3-10) |
| POST | `/api/diagrams/export-svg` | Yes | Standalone SVG diagram export — no external refs, no `url()`, tokens resolved to concrete values (Phase 3 P3-10) |
| POST | `/api/diagrams/export-png` | Yes | Standalone 2x PNG diagram export via Pillow (Phase 3 P3-10) |
| POST | `/api/diagrams/story` | Yes | Diagram story (Phase D P3-70): dependency-first steps over architecture IR (cycle breaks recorded), narration, markdown, Manim scene code + storyboard passing the motion pipeline validators; honest 1920x1080 engine-required video block, no fake video |
| POST | `/api/posters/export-svg` | Yes | Standalone SVG poster export — design JSON in, images embedded as data URIs, no external refs (Phase 10 P10-DESIGN) |
| POST | `/api/posters/export-png` | Yes | PNG/JPG poster export at 1x/2x/3x via Pillow in the vendored fonts, from the same design JSON (`format: "jpg"` flattens transparency onto paper white; Phase 10 P10-DESIGN, Phase 11 P11-DESIGN) |
| GET | `/api/figures/examples` | Yes | List built-in example figures (Phase 3 P3-23) |
| GET | `/api/figures/examples/{slug}` | Yes | One built-in example figure (Phase 3 P3-23) |
| POST | `/api/figures/validate` | Yes | Audit a figure model — intersections, readout/model agreement, label fit; returns the report (Phase 3 P3-23) |
| POST | `/api/design-systems` | Yes | Create a design-system contract (tokens + evidence + version) (Batch 11) |
| GET | `/api/design-systems` | Yes | List design-system contracts (Batch 11) |
| POST | `/api/design-systems/{id}/critique` | Yes | Measured prototype critique: contrast, hairline, shadow, type (Batch 11) |
| POST | `/api/design-systems/{id}/transform` | Yes | bolder/quieter/distill as parameterised token operations (Batch 11) |
| POST | `/api/design-systems/import-markdown` | Yes | Design-guide import + lint: preview or save as a contract (P29-REF) |
| GET | `/api/design-systems/{id}/export` | Yes | Export design tokens as CSS, token JSON or a design guide (P29-REF) |
| POST | `/api/media/graph/validate` | Yes | Node-graph validation: typed sockets, cycles, fixed registry (Batch 11) |
| POST | `/api/media/graph/run` | Yes | Node-graph execution using existing engines, with account-owned image outputs |
| POST | `/api/media/overlay` | Yes | Non-destructive SVG annotation overlay render (Batch 11) |
| GET | `/api/images/{id}/grid` | Yes | Coordinate-grid spec for an image (grid_token binds media + dimensions) (Phase 3 P3-24) |
| GET | `/api/images/{id}/grid.png` | Yes | The image with its coordinate grid rendered on it, for vision-model input (Phase 3 P3-24) |
| GET | `/api/images/{id}/overlays` | Yes | Saved overlay strokes for an image (Phase 3 P3-24) |
| POST | `/api/images/{id}/overlays` | Yes | Save overlay strokes for an image (validated; out-of-bounds / grid-ungrounded strokes rejected) (Phase 3 P3-24) |
| POST | `/api/images/{id}/overlays/render` | Yes | Re-render an image + overlay as a standalone annotated SVG (Phase 3 P3-24) |
| POST | `/api/images/{id}/overlays/sessions` | Yes | Start a stepwise overlay session (one stroke per turn, max 20) (Phase 3 P3-24) |
| GET | `/api/images/{id}/overlays/sessions/{sid}` | Yes | One stepwise overlay session (Phase 3 P3-24) |
| POST | `/api/images/{id}/overlays/sessions/{sid}/turn` | Yes | Add exactly one stroke to a stepwise overlay session (Phase 3 P3-24) |
| POST | `/api/media/storyboard` | Yes | Scene plan -> still-image prompts; no video rendered (Batch 11) |
| POST | `/api/image/mask` | Yes | PNG mask in/out with edge feathering; server never invents a mask (Batch 11) |
| GET | `/api/connectors` | Yes | List OAuth connectors + status for the signed-in account (Phase 5); per-connector source/capabilities/permissions/granted permissions/backend (connector programme) |
| POST | `/api/connectors` | Yes | Install a custom connector from a validated manifest (connector programme; 409 re-install, 422 invalid manifest) |
| GET | `/api/connectors/search` | Yes | Search across the caller's connected, read-granted apps; results source-attributed, per-connector failures in `errors` (connector programme) |
| GET | `/api/connectors/{name}/authorize` | Yes | OAuth authorize URL (Phase 5) |
| GET | `/api/connectors/{name}/callback` | Yes | OAuth callback, token stored encrypted under the signed-in account (Phase 5); stores the granted permission set and registers the connector's tools (connector programme) |
| DELETE | `/api/connectors/{name}` | Yes | Disconnect the signed-in account's OAuth connector (Phase 5); unregisters the connector's tools (connector programme) |
| GET | `/api/connectors/{name}/search` | Yes | Search one connected service, results source-attributed (connector programme) |
| GET | `/api/connectors/{name}/items/{item_id}` | Yes | Read one item from a connected service (connector programme) |
| POST | `/api/connectors/{name}/actions` | Yes | Perform an authorized action in a connected service (connector programme) |
| PUT | `/api/connectors/{name}/permissions` | Yes | Narrow the granted permission set to a subset of the declared permissions (connector programme) |
| GET | `/api/connectors/{name}/health` | Yes | Connection health: healthy/degraded/unavailable + checks (connector programme) |
| GET | `/api/connectors/{name}/audit` | Yes | Owner-scoped connector audit rows for one connector (connector programme) |
| GET | `/api/security/allowlist` | Yes | List target allowlist (Batch 2) |
| POST | `/api/security/allowlist` | Yes | Add allowlist target (Batch 2) |
| DELETE | `/api/security/allowlist/{target_id}` | Yes | Remove allowlist target (Batch 2) |
| GET | `/api/security/catalog` | Yes | Curated security tool catalog, data only (Batch 2) |
| POST | `/api/security/catalog/{name}/enable` | Yes | Enable/disable a catalog entry (Batch 2) |
| POST | `/api/security/runs` | Yes | Create a PENDING security run (Batch 2) |
| GET | `/api/security/runs` | Yes | List security runs (Batch 2) |
| GET | `/api/security/runs/{run_id}` | Yes | Get one security run (Batch 2) |
| POST | `/api/security/runs/{run_id}/approve` | Yes | Approve + execute a run (Batch 2); P35 atomic pending→executing claim — concurrent approvals execute exactly once, loser 409 |
| POST | `/api/security/runs/{run_id}/phase` | Yes | Advance run phase Recon→Reporter (Batch 2) |
| POST | `/api/security/runs/{run_id}/browser` | Yes | Browser agent, automation/security-test modes (Batch 2). SG-0652: validates every navigate/download URL before running; download actions are fetched server-side into the run's downloads dir, never sent to the driver. SG-0659/SG-0653 (2026-12-05): continuous scope enforcement (driver re-check after every navigate/click/submit + Python result-URL re-validation, `browser.out_of_scope` audit row, `stopped: true` + `out_of_scope`/`out_of_scope_urls` in the response) and profile cleanup at run end (browser state removed, `screenshots/` + `downloads/` kept). SG-0650/SG-0651/SG-0657 (2026-12-05): `submit` action (form/purchase/message) + `extract` with a `fields` schema; a consequential action list needs a matching `review_id` from the review endpoint, else 403; confirmed executions write `browser.submit_confirmed` |
| POST | `/api/security/runs/{run_id}/browser/review` | Yes | SG-0650/SG-0657 form-review stage: same gates as the browser POST, executes nothing — returns the fill plan (filled values shown, password-field values redacted) + `review_id` + `plan_hash` binding the review to that exact submission plan (15 min, in-process, hash only); writes a `browser.form_reviewed` audit row |
| POST | `/api/security/runs/{run_id}/browser/cancel` | Yes | SG-0655 cancel for an in-flight browser run, owner-checked only: 200 {cancelled_requested: true} while a run is in flight (idempotent), 409 when none is in flight; stop after the current action, partial results kept, run status unchanged; download-only runs are cancellable while fetching (2026-12-05); a cancelled invocation sets `SecurityRun.browser_cancelled` |
| POST | `/api/security/runs/{run_id}/browser/pause` | Yes | SG-0655 pause for an in-flight browser run (2026-12-06, D-BR2-4), owner-checked only: 200 {pause_requested: true} while a run is in flight (idempotent), 409 when none is in flight; stop after the current action, partial results kept, remaining actions held in the in-process paused session, profile cleanup skipped so resume continues in the same profile dir |
| POST | `/api/security/runs/{run_id}/browser/resume` | Yes | SG-0655 resume (or abandon) a paused browser run (2026-12-06, D-BR2-4), owner-checked only: 409 when no paused session; runs the remaining actions in the same profile dir, optional body actions validated and appended after the remaining plan (bounded steering at a pause boundary); a combined list with a consequential action needs a matching review_id; {"abandon": true} drops the session + cleans the profile; a second pause stores a fresh session |
| GET | `/api/security/runs/{run_id}/browser/barrier` | Yes | SG-0656 latest access barrier for a run (2026-12-06, D-BR2-5), owner-checked only: structured {kind, url, detected_at} from the latest browser.barrier_detected audit row (poc_reference JSON, summary fallback for older rows); {barrier: null} when none; durable via the audit row |
| GET | `/api/security/runs/{run_id}/browser/judge` | Yes | Latest post-run browser judge verdict for a run (Phase 3 P3-17), owner-checked only: structured verdict from the latest `browser.judged` audit row (poc_reference JSON); {judge: null} when no browser invocation has been judged yet; unavailable verdicts (no model configured / unparseable model reply) report available: false with success null, never an invented verdict |
| GET | `/api/security/runs/{run_id}/downloads` | Yes | List files saved by SG-0652 downloads for the run, owner-checked only (filename + size, no server paths) |
| GET | `/api/security/runs/{run_id}/downloads/{filename}` | Yes | Serve one saved download to the run owner only, as octet-stream with no-store + nosniff |
| GET | `/api/security/runs/{run_id}/browser/live` | Yes | SG-0654 snapshot live view: in-flight flag + mode + started_at, per-action `progress` from the driver's progress file while running (2026-12-05), plus on-disk PNG screenshots (filename + size + mtime + serve URL), owner-checked only, never extracted/typed text; while in flight also `cancel_requested` and `pause_requested` (SG-0655, 2026-12-06); a paused run reports `browser_paused` + `browser_paused_remaining` (D-BR2-4) |
| GET | `/api/security/runs/{run_id}/browser/screenshots/{filename}` | Yes | Serve one live screenshot to the run owner only, as image/png with no-store + nosniff; .png only, no traversal/symlink |
| GET | `/api/security/runs/{run_id}/audit` | Yes | Audit log for a run (Batch 2) |
| POST | `/api/security/runs/{run_id}/findings` | Yes | Add a finding (Batch 2) |
| GET | `/api/security/runs/{run_id}/findings` | Yes | List findings (Batch 2) |
| POST | `/api/security/findings/{finding_id}/validate` | Yes | Set validation verdict (Batch 2) |
| POST | `/api/security/runs/{run_id}/report` | Yes | Gated report (refuses unless findings PASS) (Batch 2) |
| GET | `/api/memory/export` | Yes | Export up to 200 of the caller's own memories by default (legacy `user_id=""` rows are never exported to any account; list/read paths still show them). Add `all=true` to stream the caller's inventory, optionally filtered by kind. Each row carries the opaque `user_id`. A store failure before streaming returns 503. |
| POST | `/api/memory/import` | Yes | Restore up to 1000 exported memory rows with fresh IDs: legacy rows restore as legacy, the importer's own rows restore as theirs, and a row owned by another account is refused with 422 (nothing is imported). Audited (`memory.import`). Imported rows keep no `chat_id` or linked-memory links from the export. |
| POST | `/api/memory/{id}/claim` | Yes | Claim a legacy (ownerless) memory for the signed-in account. A memory owned by another account returns 404 "Memory not found" — indistinguishable from a missing memory (stabilisation batch 7, D-STAB7-4) — and is unchanged; a re-claim by the current owner is a 200 no-op with no second audit row (`memory.claim`). |
| POST | `/api/memory/forget` | Yes | Bulk forget visible memories by filter, with confirmation required |
| GET | `/api/agents` | Yes | List custom agents (Phase 3) |
| POST | `/api/agents` | Yes | Create custom agent |
| GET | `/api/agents/{id}` | Yes | Get agent |
| PUT | `/api/agents/{id}` | Yes | Update agent |
| DELETE | `/api/agents/{id}` | Yes | Delete agent |
| POST | `/api/agents/{id}/run` | Yes | Run agent (SSE; optional `model` override in the body — the picked Hub model — else the agent's saved model, else the default; P0 leftovers batch SG-0045) |
| GET | `/api/agents/{id}/knowledge-sources` | Yes | List a custom agent's attached knowledge sources (P1 workspace-features, SG-0720) |
| POST | `/api/agents/{id}/knowledge-sources` | Yes | Attach a caller-owned file, project, or notebook to a custom agent (P1 workspace-features, SG-0720); idempotent re-attach returns the existing row |
| DELETE | `/api/agents/{id}/knowledge-sources/{source_id}` | Yes | Detach a knowledge source from a custom agent (P1 workspace-features, SG-0720) |
| POST | `/api/agents/{id}/delegate` | Yes | Delegate a task to a saved agent in the background (202; same loop/budgets/approvals, notification on finish) (Phase 8 P8-BIG-1) |
| GET | `/api/delegated-runs` | Yes | List delegated background agent runs for the caller (Phase 8 P8-BIG-1) |
| GET | `/api/agent-templates` | Yes | List curated agent templates, optionally filtered by division (Phase 3 P3-13) |
| GET | `/api/agent-templates/{slug}` | Yes | One agent template with its composed system prompt (Phase 3 P3-13) |
| POST | `/api/agent-templates/{slug}/instantiate` | Yes | Create a custom agent from a template; idempotent by agent name (Phase 3 P3-13) |
| GET | `/api/team-templates` | Yes | List ready-made team templates (Phase 3 P3-13) |
| GET | `/api/team-templates/{slug}` | Yes | One team template with its member template slugs (Phase 3 P3-13) |
| POST | `/api/team-templates/{slug}/instantiate` | Yes | Create one custom agent per member template; skips members already owned (Phase 3 P3-13) |
| GET | `/api/teams` | Yes | List agent teams |
| POST | `/api/teams/run` | Yes | Run team (fan-out/fan-in) |
| POST | `/api/teams/run/stream` | Yes | Stream team run (SSE per specialist, Phase 6.4a) |
| POST | `/api/teams/retry-agent` | Yes | Retry single specialist |
| POST | `/api/teams/stop-agent` | Yes | Stop one specialist in the caller's active team run |
| POST | `/api/teams/export` | Yes | Export the caller's agents as a portable JSON roster (Phase 3 P3-13) |
| POST | `/api/teams/import/dry-run` | Yes | Preview a roster import: would-create / already-exists / unknown + preview token; writes nothing (Phase 3 P3-13) |
| POST | `/api/teams/import` | Yes | Import a roster; requires the dry-run preview token for exactly that roster, refuses unknown entries (Phase 3 P3-13) |
| POST | `/api/teams/{team_id}/mailbox/messages` | Yes | Send an inter-agent message to a team member's inbox (owner-scoped; optional run link; synchronous delivery) (Phase 3 P3-31) |
| GET | `/api/teams/{team_id}/mailbox/inbox` | Yes | List the caller's inbox for one agent in a team, unread first (Phase 3 P3-31) |
| GET | `/api/teams/{team_id}/mailbox/outbox` | Yes | List the caller's outbox for one agent in a team (Phase 3 P3-31) |
| POST | `/api/teams/{team_id}/mailbox/messages/{message_id}/read` | Yes | Mark one mailbox message read (Phase 3 P3-31) |
| GET | `/api/teams/{team_id}/board` | Yes | Kanban board for a team: todo / doing / blocked / done cards with owners (Phase 3 P3-31) |
| POST | `/api/teams/{team_id}/board/tasks` | Yes | Add a kanban card (team task, optionally run-linked) (Phase 3 P3-31) |
| POST | `/api/teams/{team_id}/board/tasks/{task_id}/move` | Yes | Move a kanban card; refused with a reason when the move cannot hold (done on a running linked run, finished run back to doing, blocked straight to done) (Phase 3 P3-31) |
| GET | `/api/teams/{team_id}/monitor` | Yes | Live per-agent monitor for a team: state, tokens, context %, model (Phase 3 P3-31) |
| POST | `/api/teams/{team_id}/monitor/{agent_id}/switch-model` | Yes | Switch one team agent's model (catalog-validated, persisted per-agent override) (Phase 3 P3-31) |
| POST | `/api/teams/{team_id}/monitor/{agent_id}/restart` | Yes | Restart one team agent as a new run through the existing team specialist seam (Phase 3 P3-31) |
| GET | `/api/runs` | Yes | Agent run history |
| POST | `/api/runs` | Yes | Record a completed agent run |
| GET | `/api/runs/live` | Yes | Current account run records with an active-only filter for Activity |
| GET | `/api/runs/{run_id}` | Yes | Run detail with steps |
| POST | `/api/runs/{run_id}/cancel` | Yes | Cancel a running agent run (Phase 3 P3-3) |
| POST | `/api/runs/{run_id}/resume` | Yes | Resume an interrupted or failed run as a new linked run; the old run keeps its checkpointed steps (Phase 3 P3-3) |
| POST | `/api/runs/{run_id}/review` | Yes | Fresh-context review of a finished run (Phase 3 P3-37): a NEW reviewer run sees only the run's task + the files it changed + build output, never the build conversation; verdict (approve / approve_with_fixes / block / unknown — unknown never blocks) is appended as a `kind="review"` step and surfaced via `review_verdict` |
| POST | `/api/runs/{run_id}/remember` | Yes | Remember step for a finished run (Phase 3 P3-37): deterministic, quote-backed lesson extraction (`Learning:` lines + recovered `error` steps) into the P3-15 learnings-as-files store with `source: run:<id>`, deduped by source run; disabled stores nothing |
| POST | `/api/runs/{run_id}/verify` | Yes | Independent post-run verification (Phase 3 P3-43): scans the run's diff for deleted/skipped tests, silenced lint rules and weakened gates (every finding names rule/file/line/evidence) + GitHub combined-status CI check where reachable (unreachable CI is `unknown` and never blocks; a reachable CI failure forces FAIL); verdict recorded as a `kind="verification"` step, surfaced via `verification_verdict`; 422 when no diff exists — no vacuous verdict ever recorded; the scanner never reads the run's answer/done content, so the verdict is independent of the run's claims |
| POST | `/api/runs/{run_id}/restore` | Yes | Restore a finished run to before it ran (Phase 4 P4-E1): scope code \| conversation \| both; code restores pre-run file bytes from the run-file snapshots (modified → pre-run bytes, created → deleted, deleted → recreated, over-cap skipped with reason, outside-workspace refused; shell edits are not snapshotted and the response says so), conversation rewinds via the P3-59 checkpoint; terminal runs only, owner-scoped, outcome recorded as a `restore` step |
| POST | `/api/selfbuild/corrections` | Yes | Record a user correction for the self-build rule (Phase 3 P3-43): same correction twice (exact normalised-text match) proposes exactly one trial helper; nothing is created until Apply |
| GET | `/api/selfbuild/helpers` | Yes | List the caller's self-build helpers, trial first (Phase 3 P3-43) |
| POST | `/api/selfbuild/helpers/{helper_id}/apply` | Yes | Apply a trial helper — memory note → learning, saved prompt → `SavedPrompt` row, routine → disabled `RunTrigger` (`enabled=False`); no code path applies a helper without this endpoint (Phase 3 P3-43) |
| POST | `/api/selfbuild/helpers/{helper_id}/undo` | Yes | Undo an applied helper (learning superseded with a neutral title, rows deleted); idempotent (Phase 3 P3-43) |
| GET | `/api/presets` | Yes | List the declarative setup presets (Researcher / Coder / Writer) with the full change list per preset (Phase 3 P3-45) |
| POST | `/api/presets/{name}/preview` | Yes | Dry-run a preset: real diff of what would change against live state (Phase 3 P3-45) |
| POST | `/api/presets/{name}/apply` | Yes | Apply a preset as one reversible action (tools, default prompt, agent defaults, settings); idempotent; records a full prior-value snapshot in a per-user `setup_presets.json` store (Phase 3 P3-45) |
| POST | `/api/presets/{name}/undo` | Yes | Undo an applied preset — restores the snapshot exactly; idempotent; user-edited prompt/agent rows are kept and reported as `retained_modified` (Phase 3 P3-45) |
| GET | `/api/runs/{run_id}/tool-journal` | Yes | Tool-call journal for a run — exactly-once execution record (Phase 3 P3-3) |
| GET | `/api/runs/{run_id}/board` | Yes | Live run board derived from the run's recorded steps — lifecycle or loop shape, stage cards with provider/cost/quality, waiting gate, replay timeline (Phase 3 P3-11) |
| POST | `/api/runs/estimate` | Yes | Pre-run cost estimate + scored provider decision log from the real routing scores; unknown price/latency stays null, never invented (Phase 3 P3-11) |
| POST | `/api/crew/decompose` | Yes | Decompose a task into sub-tasks for a crew run (Phase 3 P3-16) |
| POST | `/api/crew/runs` | Yes | Start a crew run: coordinator + one worker run per sub-task, each in its own git worktree (Phase 3 P3-16) |
| GET | `/api/crew/runs` | Yes | List crew runs (Phase 3 P3-16) |
| GET | `/api/crew/runs/{crew_id}` | Yes | Crew run detail with per-worker status + merged synthesis (Phase 3 P3-16) |
| GET | `/api/crew/runs/{crew_id}/workers/{worker_id}/diff` | Yes | One worker's diff (tracked + untracked, capped) (Phase 3 P3-16) |
| POST | `/api/crew/runs/{crew_id}/review-notes` | Yes | Line-anchored review note on a worker diff, fed back into the agent loop (Phase 3 P3-16) |
| POST | `/api/crew/runs/{crew_id}/cancel` | Yes | Cancel a crew run (Phase 3 P3-16) |
| GET | `/api/crew/runs/{crew_id}/monitor` | Yes | Live per-worker monitor for a crew run, read off each worker's real `AgentRun` row (Phase 3 P3-31) |
| POST | `/api/crew/runs/{crew_id}/monitor/{worker_id}/restart` | Yes | Restart one crew worker with notes through the existing crew rerun seam (Phase 3 P3-31) |
| GET | `/api/redteam/probes` | Yes | List red-team guardrail probes by category — metadata only, no probe text and no canary value (Phase 3 P3-5) |
| POST | `/api/redteam/run` | Yes | Run the red-team probe corpus against Sangam's guardrail + mock provider; returns the score report (Phase 3 P3-5) |
| POST | `/api/writing/purge-invisible` | Yes | Strip invisible format characters from pasted text; returns cleaned text + removed count (Phase 3 P3-6) |
| POST | `/api/writing/citation` | Yes | Generate a BibTeX citation from title/author/year/venue metadata (Phase 3 P3-6) |
| POST | `/api/writing/rewrite` | Yes | Rewrite text in a tone preset via the configured provider (Phase 3 P3-6) |
| POST | `/api/writing/rewrite-comments` | Yes | Rewrite code comments/docstrings only in a chosen persona; refuses with 422 if non-comment code changes (Phase 3 P3-6) |
| POST | `/api/writing/polish` | Yes | Writing polish check (Phase 3 P3-20): offline grammar check over a draft; returns suggestions with spans + replacements (fix/review), engine + not_checked honesty fields; stateless, opt-in, English only |
| POST | `/api/writing/polish/apply` | Yes | Apply accepted writing-polish suggestions to text; span-verified (mismatches skipped with a reason) (Phase 3 P3-20) |
| POST | `/api/security-review/scan` | Yes | Scan pasted code for hardcoded secrets, injection sinks, unsafe deserialization and path traversal; findings carry severity + redacted evidence (Phase 3 P3-7) |
| GET | `/api/security-review/routing-benchmark` | Yes | Run the skill-router regression benchmark; returns pass/fail counts (Phase 3 P3-7) |
| POST | `/api/security-review/poc-run` | Yes | PoC-validated security review, recon → exploit → validate → report; only validated findings reported, with CVSS + OWASP + fix patch (Phase 3 P3-14) |
| GET | `/api/security-review/taxonomy` | Yes | OWASP vulnerability taxonomy checklist, automated vs checklist-only (Phase 3 P3-14) |
| POST | `/api/run-budgets` | Yes | Create a run budget: per-agent / per-project / global token and spend caps with hard stops (Phase 3 P3-3) |
| GET | `/api/run-budgets` | Yes | List run budgets with spend ledgers + in-flight reserved totals (Phase 3 P3-3; P30 reservations) |
| GET | `/api/run-budgets/{budget_id}` | Yes | Get one run budget (Phase 3 P3-3) |
| PUT | `/api/run-budgets/{budget_id}` | Yes | Update a run budget (Phase 3 P3-3) |
| DELETE | `/api/run-budgets/{budget_id}` | Yes | Delete a run budget (Phase 3 P3-3) |
| POST | `/api/run-budgets/{budget_id}/reset` | Yes | Reset a budget's spend ledger to zero (Phase 3 P3-3) |
| POST | `/api/run-triggers` | Yes | Create a scheduled (cron) or webhook trigger; the webhook token is shown once at creation (Phase 3 P3-3) |
| GET | `/api/run-triggers` | Yes | List run triggers with enabled state and last/next fire (Phase 3 P3-3) |
| GET | `/api/run-triggers/{trigger_id}` | Yes | Get one run trigger (Phase 3 P3-3) |
| PUT | `/api/run-triggers/{trigger_id}` | Yes | Update a run trigger (Phase 3 P3-3) |
| DELETE | `/api/run-triggers/{trigger_id}` | Yes | Delete a run trigger (Phase 3 P3-3) |
| POST | `/api/run-triggers/{trigger_id}/fire` | Yes | Fire a trigger now (manual fire; never advances the cron schedule) (Phase 3 P3-3) |
| POST | `/api/run-triggers/{trigger_id}/webhook` | Yes | Webhook fire for a trigger, token-authenticated (Phase 3 P3-3) |
| GET | `/api/approvals/pending` | Yes | List pending permission approvals — the durable "Needs you" inbox (Phase 3 P3-3) |
| POST | `/api/approvals/{approval_id}/decide` | Yes | Allow or deny a pending approval; a second decision is refused (Phase 3 P3-3) |
| GET | `/api/approvals/strip` | Yes | Approval strip feed (Phase F P3-72): pending approvals + parked questions for the always-visible strip under the tab strip, polled on the live-runs interval |
| POST | `/api/approvals/{approval_id}/always` | Yes | Approve + store a per-tool always-allow rule (Phase F P3-72); stage gates and questions are refused 422 — a gate is never blanket-approved; revoke via `PUT /permissions/tools` |
| POST | `/api/approvals/questions` | Yes | Park up to 4 validated multi-choice questions on an owned run for inline answering (Phase F P3-72) |
| POST | `/api/approvals/{approval_id}/answer` | Yes | Answer parked questions inline, exactly once; answers resume the waiting run via the edited-instruction channel (Phase F P3-72) |
| GET | `/api/repo-agent-templates` | Yes | Nine ready-made repo-agent templates (Phase F P3-72): Night Shift, PR Reviewer, CI Fixer, Issue Triage, Deps & Security, Ship Log, Release Prep, Memory Gardener, Prod Watch — output waits for your click |
| POST | `/api/repo-agent-templates/{slug}/instantiate` | Yes | Instantiate a repo-agent template with the always-ask policy that enforces output-waits-for-click (Phase F P3-72) |
| GET | `/api/routine-templates` | Yes | Routine templates (Phase F P3-72): PR Triage and Weekly Recap Monday routines, created disabled |
| POST | `/api/routine-templates/{slug}/instantiate` | Yes | Instantiate a routine template, disabled until the user enables it (Phase F P3-72) |
| GET | `/api/insights/repeated-tasks` | Yes | Repeated-task miner (Phase F P3-72): deterministic clustering over own user messages + run titles, proposals only, never auto-create |
| GET | `/api/insights/memory-effectiveness` | Yes | Memory-effectiveness ranking (Phase F P3-72): access count / recency / importance with the basis disclosed |
| GET | `/api/insights/weekly-recap` | Yes | Weekly recap (Phase F P3-72): read-only 7-day aggregation over run/step logs; longest run by step count, labelled |
| GET | `/api/teams/pipeline/{run_id}/lead-report` | Yes | Team lead report (Phase F P3-72): one consolidated report per team run — pipeline, verdicts, findings, unmet goals |
| POST | `/api/voice/dictation-stats` | Yes | On-device dictation stats (Phase F P3-72): words, WPM, streak — counted locally, never sent anywhere |
| GET | `/api/plan-usage` | Yes | Plan-usage pill feed (Phase F P3-72): provider plan limits where known; honest unknown renders nothing, never an invented number |
| POST | `/api/evidence/validate` | Yes | Evidence-contract gate for agent answers (Phase F P3-73): typed record claim/basis/confidence (observed\|derived\|inferred)/authority/limitations/unknowns — uncited observed/derived claim refused, limitations always required, inferred requires unknowns |
| POST | `/api/evidence/verification-template` | Yes | Showcase-verification template (Phase F P3-73): "verified" requires the original, the method, and a check count of at least 1, else refused |
| GET | `/api/library/tool-catalog` | Yes | Generated tool catalog (Phase F P3-73): generated on-read from the live registry + result schemas + prompts + contracts with a content fingerprint; rendered searchable in Library Reference |
| GET | `/api/library/practice-fixtures` | Yes | Recorded-session practice fixtures (Phase F P3-73): verified browser recordings as reproducible fixtures via the replay cassette, zero model calls; unverified refused |
| GET | `/api/artifacts` | Yes | List artifacts with optional type, title and current-content filters |
| POST | `/api/artifacts` | Yes | Create artifact |
| GET | `/api/artifacts/{id}` | Yes | Get artifact |
| PUT | `/api/artifacts/{id}` | Yes | Update artifact (new version) |
| POST | `/api/artifacts/{id}/duplicate` | Yes | Save-as-new copy of the latest version as its own version 1; type/language kept, history/manifest/share links do not carry over; owner-scoped 404 (P14-CAPABILITY — a saved diagram is an artifact, no separate diagram entity) |
| DELETE | `/api/artifacts/{id}` | Yes | Delete artifact |
| GET | `/api/artifacts/{id}/versions` | Yes | Version history |
| GET | `/api/artifacts/{id}/diff` | Yes | Compare source from two saved revisions of the same artifact |
| GET | `/api/artifacts/{id}/changes` | Yes | Review changes between two saved document versions: readable added/removed/changed hunks with word segments (P15-OFFICE track-changes-lite; documents/specs only, owner-scoped 404) |
| POST | `/api/artifacts/{id}/changes/apply` | Yes | Apply keep/undo decisions per change, returning reviewed text as a draft only — nothing saved, history never rewritten (P15-OFFICE) |
| POST | `/api/artifacts/{id}/signed-url` | Yes | Create a 15-minute download link, optionally pinned to the saved revision |
| GET | `/api/artifacts/download` | No | Download an artifact revision with a valid signed token |
| POST | `/api/artifacts/retention/prune` | Yes | Delete stale artifacts, explicit only (Phase 1) |
| POST | `/api/artifacts/from-data` | Yes | Structured visualization: rows in, chart artifact out (bar/line only) (SG-0338) |
| POST | `/api/artifacts/{id}/regenerate` | Yes | Deterministic regeneration across all 7 artifact types (new version; 409 on stale expected_version; 404 for another account) (SG-0345) |
| POST | `/api/artifacts/{id}/render-check` | Yes | Run the P3-53 render checker over an HTML artifact server-side (one headless-Chromium session across widths/rounds, `backend/render_snapshot.js` ported verbatim from the P3-53 probe) and return the per-width/per-rule report + `done`/`verdict`/`rounds`/`failing_rules`/`reason`; owner-only (404 for another account), 422 for non-HTML, 503 when no Chromium is available; the latest verdict is stored on the locked `json_store` (`history/artifact_render_check.json`) and surfaced on `GET /artifacts/{id}` only when it matches the current version; delete removes the record (Phase 3 P3-55 — closes the P3-53 open follow-up) |
| POST | `/api/artifacts/{artifact_id}/reproduce` | Yes | Re-run an artifact's recorded reproduce manifest (prompt/model/seed/params/source version + deterministic rebuild inputs) via `regenerate_content` (read-only, no new version); reports `match` only on a byte-identical rebuild, otherwise `differs` with reason + diff summary; model-only recipes report `differs` ("needs a live provider"), never a match; no manifest → 422 (Phase 3 P3-48) |
| POST | `/api/artifacts/import-external` | Yes | Import an external binary artifact: http(s) only, SSRF guard, ≤ 5 MB, allowlisted content types; stored as an owner-scoped upload (SG-0376) |
| POST | `/api/spec/build` | Yes | Build spec from prompt (Phase 4) |
| POST | `/api/spec/to-task` | Yes | Convert spec to task |
| POST | `/api/quality/preview` | Yes | Preview quality cleanup diff |
| GET | `/api/automations` | Yes | List automations (Phase 5) |
| GET | `/api/scheduled-runs` | Yes | Plain scheduled-runs state: on/off, whether the owner switched it on in the UI or it came from the launch environment, and how to turn it on (Round L) |
| PUT | `/api/scheduled-runs` | Yes | Owner switch for scheduled runs (session-only; a PAT or paired phone cannot flip it). The switch alone runs nothing — each automation/workflow/trigger must still be switched on itself, and send/spend/publish/delete still ask (Round L) |
| POST | `/api/automations` | Yes | Create automation |
| GET | `/api/automations/{id}` | Yes | Get automation |
| PUT | `/api/automations/{id}` | Yes | Update automation |
| DELETE | `/api/automations/{id}` | Yes | Delete automation |
| POST | `/api/automations/{id}/run` | Yes | Run now; the result names the provider recipient (`recipient`, or `recipient: null` + `recipient_note` when the action makes no provider call) and the run is recorded in the notification inbox + audit log (SG-0139/SG-0647) |
| GET | `/api/automations/{id}/briefings` | Yes | List delivered briefings for a briefing automation (P1 workspace-features, SG-0724) |
| POST | `/api/automation-integrations` | Yes | Create result-posting integration: Slack / GitHub / webhook-out; secret stored Fernet-encrypted, never returned (Phase 3 P3-29) |
| GET | `/api/automation-integrations` | Yes | List the caller's result-posting integrations (`secret_set` only, never the secret) (Phase 3 P3-29) |
| GET | `/api/automation-integrations/{integration_id}` | Yes | Get one integration (Phase 3 P3-29) |
| PUT | `/api/automation-integrations/{integration_id}` | Yes | Update integration; omitted secret keeps the stored one (Phase 3 P3-29) |
| DELETE | `/api/automation-integrations/{integration_id}` | Yes | Delete integration (Phase 3 P3-29) |
| GET | `/api/automation-integrations/{integration_id}/attempts` | Yes | List recent post attempts for an integration (Phase 3 P3-29) |
| POST | `/api/automation-integrations/{integration_id}/test` | Yes | Test post to the integration (no run; attempt row recorded) (Phase 3 P3-29) |
| GET | `/api/notifications` | Yes | Scheduled-task notification inbox, owner-scoped, newest first (`unread_only`, `limit` 1–200) (SG-0647) |
| POST | `/api/notifications/{note_id}/read` | Yes | Mark one of the caller's notifications read (SG-0647) |
| POST | `/api/notifications/reconcile` | Yes | Backfill notifications for the caller's terminal runs / pre-batch automations that have none; re-running is a no-op (SG-0647) |
| GET | `/api/telling` | Yes | Proactive telling digest: needs-you + info, quiet-hours held count, one spoken sentence when voice session active or urgent enabled (P47-TELLING, REQ-C-V5) |
| POST | `/api/telling/collect` | Yes | Next-open deterministic scan (approvals/reminders/calendar/budget/unread notifications) into the telling queue + one re-tell escalation, returns the digest (P47-TELLING) |
| GET | `/api/telling/what-needs-me` | Yes | Plain-words approvals + failures + reminders + deadlines digest, no model (P47-TELLING) |
| POST | `/api/telling/{event_id}/ack` | Yes | Acknowledge one telling, owner-scoped, idempotent (P47-TELLING) |
| POST | `/api/telling/ack-all` | Yes | Acknowledge all pending tellings or one importance (P47-TELLING) |
| POST | `/api/telling/spoken` | Yes | Mark tellings spoken so nothing is said twice (P47-TELLING) |
| GET | `/api/telling/settings` | Yes | Telling prefs: quiet hours, per-source toggles, spoken-urgent (P47-TELLING) |
| PUT | `/api/telling/settings` | Yes | Save telling prefs, validated (P47-TELLING) |
| GET | `/api/undo` | Yes | Undo journal: owner's reversible actions, newest first, plain-words labels (P48-UNDO) |
| POST | `/api/undo/last` | Yes | Undo the most recent journal entry, exactly once (P48-UNDO) |
| POST | `/api/undo/{entry_id}` | Yes | Undo one journal entry: real restore/soft-delete snapshot, owner-scoped (P48-UNDO) |
| POST | `/api/night/queue` | Yes | Queue a pinned task for tonight inside explicit budget caps (P48-NIGHT) |
| GET | `/api/night/queue` | Yes | Tonight's queued/running/finished night items, owner-scoped (P48-NIGHT) |
| POST | `/api/night/queue/{item_id}/cancel` | Yes | Cancel a queued night item (P48-NIGHT) |
| POST | `/api/night/run-due` | Yes | Run due night items now (same runner as scheduler tick; caps re-checked) (P48-NIGHT) |
| GET | `/api/night/report` | Yes | Morning report: done/failed/needs-you/still-queued + caps committed (P48-NIGHT) |
| GET | `/api/night/suggestions` | Yes | Night idea suggestions mined from your own unfinished work — suggestion-only, no model/spend/write, redacted, no-repeat (P49-NIGHT) |
| GET | `/api/night/settings` | Yes | Night envelope: enabled, max items, per-item/per-night caps (P48-NIGHT) |
| PUT | `/api/night/settings` | Yes | Save night envelope, validated (P48-NIGHT) |
| POST | `/api/compare` | Yes | Parallel model comparison (Phase 6.4c); P35 idempotency key + budget reservation, replay returns the stored result (blind: same letters/run id) |
| POST | `/api/compare/stream` | Yes | Parallel model comparison (SSE); accepts a single model for a per-model retry leg (P1 continue-retry, SG-0388) while the non-streaming `/api/compare` still requires at least two |
| POST | `/api/compare/synthesize` | Yes | Ensemble synthesis (P1 multi-model-eval, SG-0713): one model combines 2–4 supplied replies; a failed synthesis (provider failure or empty reply) is a 502 envelope, never a stitched fallback (stabilisation batch 7, D-STAB7-3) |
| POST | `/api/compare/review` | Yes | Independent review (P1 multi-model-eval, SG-0714): a second model critiques a reply; verdict parsed deterministically from the `Verdict:` first line (unparseable → uncertain); reviewer failure is a 502 |
| POST | `/api/compare/analyze` | Yes | Deterministic comparative analysis (P1 validation + compute, SG-0230): per-reply stats, shared/unique claims, disagreements (numeric conflicts, opposite verdicts), cited-source comparison, deterministic summary — no model call, never a synthesis |
| POST | `/api/prompt-ide/runs` | Yes | Run a workbench prompt against 2–3 models side by side through the existing compare seam; run persisted for reopening, token counts are estimates (chars/4), labelled as such (Phase 3 P3-32) |
| GET | `/api/prompt-ide/runs` | Yes | List saved workbench comparison runs (Phase 3 P3-32) |
| GET | `/api/prompt-ide/runs/{run_id}` | Yes | Get one saved workbench run with per-leg outputs (Phase 3 P3-32) |
| POST | `/api/prompt-ide/annotations` | Yes | Rate one run output thumbs-up/down (+1/−1) with an optional note; re-rating upserts (Phase 3 P3-32) |
| GET | `/api/prompt-ide/annotations` | Yes | List the caller's annotations (Phase 3 P3-32) |
| DELETE | `/api/prompt-ide/annotations/{annotation_id}` | Yes | Delete one annotation (Phase 3 P3-32) |
| GET | `/api/prompt-ide/dataset` | Yes | Rated-trace dataset view: good/bad/unrated/all + model + date filters (Phase 3 P3-32) |
| POST | `/api/output/validate` | Yes | Validate an output against an arbitrary JSON Schema (P1 validation + compute, SG-0475): schema validated first, invalid schema is 422 with the exact schema errors |
| POST | `/api/routing/evaluate` | Yes | Evaluate routing rules on a message |
| GET | `/api/routing/presets` | Yes | Named task presets (P1 routing-cost-eval, SG-0716): coding/research/writing/learning capability needs + preference; vision (chat_image_input) and multimodal (chat_image_input + chat_audio_input) added by the P1 vision cluster (SG-0699) |
| GET | `/api/routing/performance` | Yes | Recorded per-model latency/cost from the user's own runs (P1 routing-cost-eval, SG-0715) |
| POST | `/api/routing/select` | Yes | Latency/cost-aware model selection (P1 routing-cost-eval, SG-0715/0716): capability match first, then latency/cost/context; over-cap candidates excluded, refusal when none fit; `required_capabilities` (P1 vision cluster, SG-0699) names ModelCapabilities flags, unioned with the preset's needs, 422 on an unknown flag |
| GET | `/api/routing/health` | Yes | Per-provider health + quota state (failures, last 429, quota-exhausted flags, cooldowns) (Phase 3 P3-26) |
| POST | `/api/routing/fallback-chain` | Yes | Dry-run preview of the fallback chain for a model alias (ordered providers, dedup, cap 4) (Phase 3 P3-26) |
| POST | `/api/routing/multimodal` | Yes | Pre-flight check for a multimodal message against one model's recorded capabilities (P1 vision cluster, SG-0695): per-part support for text/image/audio/video + routable + missing flags; video has no model flag and is reported unsupported with the local frame-analysis reason |
| POST | `/api/evals/tasks` | Yes | Create an evaluation task; starts UNAPPROVED (P1 routing-cost-eval, SG-0718) |
| GET | `/api/evals/tasks` | Yes | List the user's evaluation tasks |
| POST | `/api/evals/tasks/{id}/approve` | Yes | Approve an evaluation task for model runs (P1 routing-cost-eval, SG-0718) |
| POST | `/api/evals/tasks/{id}/run` | Yes | Run an approved task against 1–4 models and store deterministic scores (409 unless approved) |
| GET | `/api/evals/tasks/{id}/results` | Yes | Scored runs for one evaluation task |
| GET | `/api/evals/results` | Yes | Per-model eval pass rate / average score (P1 routing-cost-eval, SG-0718) |
| GET | `/api/prompts` | Yes | List the caller's saved prompts, with `?q=` search and `?category=` filter (P1 workspace-features, SG-0722) |
| POST | `/api/prompts` | Yes | Save a prompt to the caller's personal prompt library (P1 workspace-features, SG-0722) |
| GET | `/api/prompts/{id}` | Yes | Get a saved prompt (P1 workspace-features, SG-0722) |
| PUT | `/api/prompts/{id}` | Yes | Update a saved prompt (P1 workspace-features, SG-0722) |
| DELETE | `/api/prompts/{id}` | Yes | Delete a saved prompt (P1 workspace-features, SG-0722) |
| POST | `/api/prompts/{id}/use` | Yes | Record one "Use in chat" insertion and return the prompt body (P1 workspace-features, SG-0722) |
| POST | `/api/prompts/{prompt_id}/versions` | Yes | Save a new version of a prompt: snapshots the current bytes first, so old versions stay byte-identical (Phase 3 P3-32) |
| GET | `/api/prompts/{prompt_id}/versions` | Yes | List versions of a saved prompt (Phase 3 P3-32) |
| GET | `/api/prompts/{prompt_id}/versions/{version}` | Yes | Get one prompt version (Phase 3 P3-32) |
| GET | `/api/suggestions` | Yes | Proactive cross-task suggestions for the caller: workflow runs needing attention, unapproved eval tasks, open tasks (P1 workspace-features, SG-0733) |
| POST | `/api/arena/vote` | Yes | Record an account's Arena vote and accept an optional retry key |
| GET | `/api/arena/leaderboard` | Yes | Win rates by model |
| POST | `/api/voice/tts` | Yes | Text-to-speech |
| POST | `/api/voice/stt` | Yes | Speech-to-text |
| GET | `/api/voice/voices` | Yes | Available voices |
| GET | `/api/voice/status` | Yes | Voice engine availability and the per-request narration text limit |
| POST | `/api/voice/vad` | Yes | Voice activity detection: deterministic energy/silence segmentation of a WAV recording, no engine needed (SG-0678) |
| GET | `/api/voice/engine` | Yes | Local speech-engine status: configured base URL, reachable/unreachable, engine name/version when it answers (Phase 3 P3-9) |
| POST | `/api/voice/engine/test` | Yes | Probe a local speech-engine base URL (loopback/private hosts only); returns reachable/unreachable + engine identity (Phase 3 P3-9) |
| POST | `/api/voice/summarize` | Yes | Summarize a recording: staged STT + deterministic extractive summary of the transcript (SG-0683) |
| POST | `/api/voice/summarize-text` | Yes | Summarize an existing transcript with the same extractive summarizer (SG-0683) |
| POST | `/api/voice/detect-language` | Yes | Audio-language detection: engine-reported language first, local stopword detector over the transcript second, unknown when neither can say (SG-0684) |
| GET | `/api/voice/manifest` | Yes | Voice-session tool manifest derived from the live chat registry (voice tools = chat tools, chart pair conditional in both) + honest capabilities: no wake word, no live speech-to-speech (P47-VOICE, SG-0676 stays Partial) |
| POST | `/api/voice/instant-command` | Yes | Deterministic no-model command (open/time/note/remind/calculate/what-needs-me), works with nothing connected (P48-WAKE) |
| GET | `/api/voice/egress` | Yes | Per-mode voice/chat egress table from live config: what leaves this computer, keys never shown (P48-WAKE) |
| POST | `/api/voice/approval-decision` | Yes | Spoken yes/no decision for a pending approval, exactly once; sensitive tools (delete/publish/spend/send/activate/run code) and unclear speech decide nothing and require the on-screen card (P47-VOICE) |
| POST | `/api/voice/ask` | Yes | Voice interaction with tools and web search: transcript -> shared ToolExecutor (read-only `web_search`/`calculate_arithmetic` only) -> answer spoken back via TTS (SG-0685) |
| POST | `/api/image/generate` | Yes | Generate images owned by the signed-in account |
| GET | `/api/image/status` | Yes | Image engine status |
| POST | `/api/learn/lesson` | Yes | Generate a lesson, optionally using a validated learner-edited outline; the response names the provider recipient (`recipient`: model + provider) (SG-0139) |
| POST | `/api/learn/feedback` | Yes | Tutor feedback; the response names the provider recipient (SG-0139) |
| POST | `/api/learn/outline` | Yes | Generate lesson outline; the response names the provider recipient (SG-0139) |
| POST | `/api/learn/quiz` | Yes | Generate lesson quiz; the response names the provider recipient (SG-0139) |
| POST | `/api/learn/grade` | Yes | Grade quiz answers + feedback (pure comparison — no provider call, no `recipient` field) (SG-0139) |
| GET | `/api/learn/scopes` | Yes | @-mention scope picker: Library folders + Knowledge collections a lesson can be scoped to (Phase 3 P3-61) |
| POST | `/api/learn/roundtable` | Yes | Multi-agent classroom roundtable: Teacher poses the question, Sceptic / Applier / Questioner discuss in fixed order, Teacher summarises; max 3 rounds, ~120-word turns (Phase 3 P3-61) |
| POST | `/api/learn/slides` | Yes | Generate a slide deck from a lesson: teacher-emitted JSON, strictly parsed, capped at 10 slides (Phase 3 P3-61) |
| POST | `/api/learn/scenario` | Yes | Generate a guided scenario: deterministic steps with choices, small state, terminal outcomes (Phase 3 P3-61) |
| POST | `/api/learn/scenario/advance` | No | Advance a guided scenario one step: pure deterministic transition, no model call, no user data (Phase 3 P3-61) |
| POST | `/api/learn/pbl` | Yes | Start a project-based learning session: teacher proposes goal, deliverables, 3–5 milestones with a check each (Phase 3 P3-61) |
| GET | `/api/learn/pbl` | Yes | List the caller's PBL sessions (Phase 3 P3-61) |
| GET | `/api/learn/pbl/{session_id}` | Yes | One PBL session with its milestones (Phase 3 P3-61) |
| POST | `/api/learn/pbl/{session_id}/milestones/{milestone_id}/submit` | Yes | Submit text for one PBL milestone (Phase 3 P3-61) |
| POST | `/api/learn/pbl/{session_id}/milestones/{milestone_id}/review` | Yes | Tutor reviews a milestone submission: verdict `done` / `needs-work` + hint (Phase 3 P3-61) |
| POST | `/api/learn/interactive` | Yes | Deep Interactive exercise (five types, material-grounded, no code execution) (Phase F P3-76) |
| GET | `/api/learn/teaching-profile` | Yes | The caller's per-owner teaching profile (Phase F P3-76) |
| PUT | `/api/learn/teaching-profile` | Yes | Update the caller's teaching profile (Phase F P3-76) |
| GET | `/api/auth/status` | No | Registration open? |
| POST | `/api/auth/register` | No | Create account |
| POST | `/api/auth/login` | No | Sign in |
| POST | `/api/auth/forgot-password` | No | Request reset token |
| POST | `/api/auth/reset-password` | No | Reset with token |
| POST | `/api/auth/logout` | Yes | Sign out |
| GET | `/api/auth/me` | Yes | Current user |
| GET | `/api/skills/` | Yes | List skills |
| GET | `/api/skills/categories` | Yes | List categories |
| GET | `/api/skills/{id}` | Yes | Skill detail |
| POST | `/api/skills/execute` | Yes | Execute skill |
| POST | `/api/skills/chain` | Yes | Chain skills |
| POST | `/api/skills/auto-suggest` | Yes | Suggest skills |
| POST | `/api/skills/{id}/pin` | Yes | Pin a skill to a version |
| GET | `/api/skills/packs` | Yes | List skill packs |
| POST | `/api/skills/packs/{name}/enable` | Yes | Enable pack |
| POST | `/api/skills/packs/{name}/disable` | Yes | Disable pack |
| GET | `/api/skills/checks` | Yes | Repo-wide skill checks (frontmatter, links, parse, eval) |
| GET | `/api/skills/lock` | Yes | Skills lockfile verification status |
| GET | `/api/skills/config-audit` | Yes | Config audit: secret-looking keys in skill configs (values redacted) |
| GET | `/api/skills/discover` | Yes | Repository skill discovery (loaded / discovered / unparseable + cooking workspace record) |
| GET | `/api/skills/provenance` | Yes | Per-skill provenance review (source, author, license, attribution) |
| GET | `/api/skills/{name}/checks` | Yes | Per-skill checks |
| GET | `/api/skills/{name}/checklist` | Yes | One skill's validation checklist items, parsed from its SKILL.md (Phase 3 P3-22) |
| GET | `/api/skills/{name}/changelog` | Yes | Versioned skill-save changelog (Phase D P3-71): every save over an existing SKILL.md archives the prior content under `.skill-history/` and appends an entry (seq/time/prior+new SHA-256/note/line-delta) — no silent overwrite remains |
| GET | `/api/skills/template` | Yes | The template-skill SKILL.md (Phase 3 P3-52): spec-minimal frontmatter (exactly `name` + `description`), the starting point for every new Sangam skill |
| POST | `/api/skills/scaffold` | Yes | Scaffold a new skill from the template (draft-only; Phase 3 P3-52) |
| GET | `/api/skills/{name}/conformance` | Yes | Standalone spec-conformance verdict for one skill (name slug == dir, description 1–1024, instructions with Examples + Guidelines, ≤500 lines; non-spec extra keys = warning, never failure) (Phase 3 P3-52) |
| POST | `/api/skills/documents/edit` | Yes | Run-merging find/replace edit for docx/pptx/xlsx documents; PDF edit refused with a regenerate-instead message (Phase 3 P3-52) |
| POST | `/api/skills/{name}/checklist/validate` | Yes | Run a skill's validation checklist against supplied evidence; a missing item or a missing checklist fails the step (Phase 3 P3-22) |
| POST | `/api/skills/install` | Yes | Hash-verified skill install + auto-scan |
| POST | `/api/skills/install/dry-run` | Yes | Install preview (files + hashes, writes nothing) |
| POST | `/api/skills/verify` | Yes | Recompute lockfile hashes (OK/MISMATCH per skill) |
| POST | `/api/skills/{name}/scan` | Yes | Server-side supply-chain / injection scan |
| POST | `/api/skills/{name}/run` | Yes | Review a skill script and its arguments, then run that version once after the owning account approves. Changes to the script contents require review again. |
| POST | `/api/skills/{name}/update` | Yes | Update an installed skill in place (403 on hash mismatch, 409 on name mismatch; invalidates pending runs) |
| DELETE | `/api/skills/{name}` | Yes | Remove an installed skill (409 for pack skills or while dependents exist) |
| POST | `/api/skills/packs/{pack}/pin` | Yes | Pin a skill pack version (packs-lock.json) |
| DELETE | `/api/skills/packs/{pack}/pin` | Yes | Unpin a skill pack |
| POST | `/api/skills/recommend` | Yes | Stack-aware skill recommendations |
| POST | `/api/skills/documents/generate` | Yes | Generate docx/pdf/pptx/xlsx (file download) |
| POST | `/api/engineering` | Yes | Create engineering pipeline |
| GET | `/api/engineering` | Yes | List engineering pipelines |
| GET | `/api/engineering/{id}` | Yes | Get engineering pipeline + stages |
| GET | `/api/engineering/{id}/stages` | Yes | List engineering pipeline stages |
| POST | `/api/engineering/{id}/advance` | Yes | Advance pipeline stage (422 on out-of-order / missing prerequisite) |
| GET | `/api/extensions` | Yes | List extensions |
| POST | `/api/extensions/{name}/enable` | Yes | Enable extension |
| POST | `/api/extensions/{name}/disable` | Yes | Disable extension |
| GET | `/api/features` | Yes | List feature flags |
| POST | `/api/features/{name}` | Yes | Toggle feature |
| POST | `/api/devices/pairing/start` | Yes | Start a LAN pairing (LAN_ENABLED must be on; 10 per 15 min per host) (Batch 6) |
| GET | `/api/devices/pairing` | Yes | List pairings for the host, incl. codes (Batch 6) |
| GET | `/api/devices/pairing/{pairing_id}` | Yes | Pairing status: pending/approved/denied/expired/claimed (Batch 6) |
| POST | `/api/devices/pairing/{pairing_id}/approve` | Yes | Approve a pending pairing (Batch 6) |
| POST | `/api/devices/pairing/{pairing_id}/deny` | Yes | Deny a pending pairing (Batch 6) |
| POST | `/api/devices/pairing/claim` | **No** | Claim an approved pairing with its code -> device token, exactly once; rate-limited (Batch 6) |
| GET | `/api/devices` | Yes | List paired devices (never token hashes or raw tokens) (Batch 6) |
| DELETE | `/api/devices/{device_id}` | Yes | Revoke one paired device (Batch 6) |
| POST | `/api/devices/revoke-all` | Yes | Revoke all paired devices (Batch 6) |
| GET | `/api/devices/lan` | Yes | Host LAN IPv4 addresses + binding hints (Batch 6) |
| GET | `/api/devices/cert` | Yes | LAN certificate fingerprint / existence (Batch 6) |
| POST | `/api/devices/cert/regenerate` | Yes | New self-signed cert; revokes all devices + expires pending pairings (Batch 6) |
| GET | `/api/models/hardware` | Yes | Host CPU/RAM/VRAM detection; VRAM unknown unless nvidia-smi answers (Batch 7) |
| GET | `/api/models/catalogue` | Yes | Built-in model catalogue estimates, embeddings marked non-runnable (Batch 7) |
| POST | `/api/models/recommend` | Yes | Ranked fit/speed/quality/context recommendations (Batch 7); Batch 13 adds shown per-use-case weights, weighted scores, bandwidth speed estimate, measured-benchmark override |
| GET | `/api/models/recommend` | Yes | Scriptable recommend-JSON (Phase 3 P3-19): same ranked fit/speed/quality/context payload as POST, via query params for curl/agents |
| GET | `/api/models/advisor/providers` | Yes | Configured providers' models scored against this machine (Phase 3 P3-19): local Ollama models matched to the catalogue, cloud models marked remote, Ollama reachability probe |
| POST | `/api/models/route` | Yes | smart-gateway strategy choice (priority / cost-optimized / headroom / quota-weighted / round-robin / fail-closed) with reasons + session pinning (Batch 13) |
| POST | `/api/models/benchmark` | Yes | Timed generation via provider stream; local-only unless allow_remote=true (Batch 7) |
| GET | `/api/models/benchmarks` | Yes | Stored benchmark results, newest first (Batch 7) |
| POST | `/api/models/ollama/pull` | Yes | Start an Ollama pull (202 + poll id) (Batch 7) |
| GET | `/api/models/ollama/pulls/{pull_id}` | Yes | Poll an Ollama pull (Batch 7); owner-scoped — 404 for other accounts, active-pull dedup is per-owner (2026-12-05) |
| DELETE | `/api/models/ollama/{model}` | Yes | Delete an Ollama model (Batch 7) |
| POST | `/api/quality/lint` | Yes | Offline deterministic grammar/spell/repetition lint, candidate issues only (Batch 7) |
| GET | `/api/quality/adhd-style` | Yes | Prompt-level ADHD style block; wired into chat behind adhdFriendly (Deep-read Wave-1) |
| POST | `/api/quality/check` | Yes | ranked findings-shaped ranked findings (must-fix first, fix + if-skipped, not-checked footer); detect-only (Batch 13) |
| POST | `/api/quality/humanize` | Yes | Natural rewrite for readability only; states it does not evade AI detectors (Batch 13) |
| POST | `/api/quality/report` | Yes | Per-message quality report: readability, slop, structure, lint count, ADHD pre-send check (Batch 13) |
| GET | `/api/diagrams/catalogue` | Yes | Editorial diagram templates (13 types) (Batch 7) |
| POST | `/api/diagrams/lint` | Yes | Statically checkable style-guide issues only (Batch 7) |
| GET | `/api/diagrams/brands` | Yes | Saved brand profiles (Batch 7) |
| POST | `/api/diagrams/brands` | Yes | Create a brand profile (Batch 7) |
| POST | `/api/diagrams/brands/apply` | Yes | Substitute a brand into a template (Batch 7) |
| POST | `/api/diagrams/import` | Yes | Best-effort mermaid/drawio/excalidraw import to Mermaid (Batch 7) |
| POST | `/api/image/vary` | Yes | Vary an image via engine variations (422 if unsupported) (Batch 7) |
| POST | `/api/image/upscale` | Yes | Upscale; engine or labelled Pillow local resize (Batch 7) |
| POST | `/api/image/inpaint` | Yes | Inpaint with a mask via engine edits (422 if unsupported) (Batch 7) |
| POST | `/api/image/outpaint` | Yes | Outpaint with a border mask via engine edits (422 if unsupported) (Batch 7) |
| POST | `/api/image/image-prompt` | Yes | Image-prompt (img2img) via engine edits (422 if unsupported) (Batch 7) |
| POST | `/api/image/describe` | Yes | Describe an image via a vision chat model; 503 with no model (Batch 7) |
| POST | `/api/image/analyze` | Yes | Deterministic local image analysis (P1 vision cluster, SG-0688/0689/0694): format, dimensions, brightness, contrast, dominant colours, EXIF subset, plus optional DOM UI inventory, diagram validation, chart CSV preview; facts about pixels only, never a description of what the image depicts |
| POST | `/api/image/caption` | Yes | Caption one image via the configured vision model; returns the P3-25 node shape, `awaiting_vision_model` when no model is configured (Phase 3 P3-27) |
| POST | `/api/image/edit` | Yes | Instruction-driven local image editing (P1 vision cluster, SG-0692): rotate/flip/grayscale/crop/resize plus P15-CREATIVE local finishing (brightness/contrast/colour/sharpness ±%, blur, aspect crop, convert jpg/png/webp, EXIF orientation, 40MP bound) via Pillow, no engine; unmapped instructions are 422 (general instruction-driven editing is provider-dependent) |
| GET | `/api/code-graph/find-code` | Yes | symbol-search layer-style code search, lexical + PageRank re-rank (Deep-read Wave-2) |
| GET | `/api/code-graph/file-api` | Yes | File-scoped code API (Deep-read Wave-2) |
| GET | `/api/code-graph/find-all` | Yes | Find all symbols matching a pattern (Deep-read Wave-2) |
| GET | `/api/code-graph/repo-map` | Yes | Repository map: clusters/hubs/hotspots (Deep-read Wave-2) |
| GET | `/api/code-graph/trace` | Yes | Trace calls in/out/both for a symbol (Deep-read Wave-2) |
| GET | `/api/code-graph/affected` | Yes | Blast radius for a symbol (Deep-read Wave-2); Batch 13 adds an evidence block (sources + limitations) |
| GET | `/api/code-graph/impact` | Yes | Cross-file impact analysis: callers, files touched, risk note, evidence (Batch 13) |
| GET | `/api/code-graph/blast-radius` | Yes | Blast radius for an edited file from the code graph, shown right after an agent edit (Phase 3 P3-15) |
| GET | `/api/code-graph/orphans` | Yes | Dead-code candidates (no caller, not exported, not main); candidates only, nothing deleted (Batch 13) |
| POST | `/api/code-graph/explain-change` | Yes | Explain a unified diff via the graph: files, symbols, per-symbol impact (Batch 13) |
| GET | `/api/code-graph/diagnosis` | Yes | Architecture diagnosis over the code graph (Phase D P3-70): deterministic, model-free — SCC dependency cycles with `file:line` edges, fan-in/out + instability, most-coupled pairs with evidence, symbol/file hotspots, layer breaks with source lines (segment/prefix layers, default frontend > api_routes > backend, `?layers=` override, unlayered listed never guessed), limitations counted from graph stats; embeds a one-page explainer (conclusion first, every claim cited to `file:line`, uncited claim refused) |
| POST | `/api/code-graph/walkthrough` | Yes | PR walkthrough marked on the diagram (Phase D P3-70): impact-ordered steps over a unified diff, each naming its diagram component with marks beside the unchanged validated diagram; new files stepped with an honest note |
| GET | `/api/code-graph/export` | Yes | Graph export, JSON or standalone HTML (Deep-read Wave-2) |
| GET | `/api/code-graph/diagram` | Yes | Architecture diagram IR generated from the code graph (Deep-read Wave-2) |
| GET | `/api/code-graph/files` | Yes | Lightweight file list for file-linking (OPT-1): ~16 KB, never blocks — `building` + empty list while the background build runs (Phase 2B) |
| GET | `/api/code-graph/status` | Yes | Background-build state + progress: idle/building/ready/failed, files_done/files_total (OPT-1, Phase 2B) |
| POST | `/api/code-graph/tour` | Yes | Guided tour: dependency-ordered walkthrough of the code graph, notes are the only LLM part (no model → honest structure-only state); stored as a Library document, re-generation records the previous document (Phase 3 P3-62) |
| GET | `/api/code-graph/domains` | Yes | Domain view: structural graph grouped into business domains/flows/steps as a horizontal graph; every domain lists its supporting nodes/edges as evidence, empty domains never shown (Phase 3 P3-62) |
| GET | `/api/code-graph/review` | Yes | Graph-reviewer integrity check: dangling edges, orphaned nodes, nodes with no source, stale fingerprints; gaps reported as gaps, never as proof of absence (Phase 3 P3-62) |
| GET | `/api/knowledge/graph/check` | Yes | Fingerprint drift vs the cached code graph (Deep-read Wave-2) |
| GET | `/api/devices/discovery` | Yes | mDNS LAN discovery; 403 unless LAN_ENABLED (Deep-read Wave-2) |
| GET | `/api/system/doctor` | Yes | System health report with fix hints, never 500s (Deep-read Wave-2) |
| GET | `/api/engineering/{spec_id}/chain` | Yes | the spec chain chain state for a spec (Deep-read Wave-2) |
| POST | `/api/engineering/{spec_id}/chain/advance` | Yes | Advance the the spec chain chain stage (Deep-read Wave-2) |
| POST | `/api/engineering/{spec_id}/chain/finish` | Yes | Finish chain; gated on package-referencing review verdicts (Deep-read Wave-2) |
| POST | `/api/engineering/{pid}/chain/converge` | Yes | Convergence loop: re-run stored checks until converged, round cap 3, stall detection (Phase 3 P3-12) |
| POST | `/api/projects/{project_id}/grill` | Yes | Start a grill interview (Phase 3 P3-54): one question per round over 7 design branches, hard cap 10 rounds (7 branches + up to 3 clarification follow-ups; a vague answer re-asks the same branch and counts against the cap) |
| GET | `/api/projects/{project_id}/grill/{session_id}` | Yes | Grill session state (Phase 3 P3-54) |
| POST | `/api/projects/{project_id}/grill/{session_id}/answer` | Yes | Answer a grill question (Phase 3 P3-54) |
| POST | `/api/projects/{project_id}/grill/{session_id}/finish` | Yes | Finish a grill interview — writes GLOSSARY.md + ADR notes as versioned project artifacts, with cap-left-open branches listed as open items (Phase 3 P3-54) |
| GET | `/api/projects/{project_id}/glossary` | Yes | Read the project's GLOSSARY.md (Phase 3 P3-54) |
| PUT | `/api/projects/{project_id}/glossary` | Yes | Save the project's GLOSSARY.md (every save is a new version; the agent loop loads it every turn as a `[Project glossary]` system message) (Phase 3 P3-54) |
| POST | `/api/projects/{project_id}/diagnose` | Yes | Start a diagnosing-bugs run (Phase 3 P3-54): strict phase order reproduce → minimise → hypothesise → instrument → fix → regression-test |
| GET | `/api/projects/{project_id}/diagnose/{session_id}` | Yes | Diagnosing-bugs session state (Phase 3 P3-54) |
| POST | `/api/projects/{project_id}/diagnose/{session_id}/advance` | Yes | Advance a diagnosing-bugs session; reproduce must record `reproduced: true` + failing output, fix before red is 409, completion needs a passing regression step (Phase 3 P3-54) |
| POST | `/api/projects/{project_id}/handoff` | Yes | Write a structured handoff doc (goal / decisions / done / pending / glossary terms / next step) as a versioned project artifact, optionally derived from a run record (Phase 3 P3-54) |
| GET | `/api/projects/{project_id}/handoff/latest` | Yes | Latest handoff's parsed resume context + resume prompt for a fresh run (Phase 3 P3-54) |
| GET | `/api/engineering/{pid}/chain/converge` | Yes | Latest convergence round report (Phase 3 P3-12) |
| POST | `/api/engineering/{pid}/chain/bugs` | Yes | Record a bug (assess) on a pipeline (Phase 3 P3-12) |
| GET | `/api/engineering/{pid}/chain/bugs` | Yes | List a pipeline's bugs with latest status (Phase 3 P3-12) |
| POST | `/api/engineering/{pid}/chain/bugs/{bug_id}/fix` | Yes | Record a bug fix attempt: runs its test command for real, 5-round cap (Phase 3 P3-12) |
| POST | `/api/engineering/{pid}/chain/bugs/{bug_id}/verify` | Yes | Record a bug verdict: verified / partial / failed (Phase 3 P3-12) |
| POST | `/api/engineering/{pid}/chain/ideas` | Yes | Record an idea (intake) on a pipeline (Phase 3 P3-12) |
| GET | `/api/engineering/{pid}/chain/ideas` | Yes | List a pipeline's ideas with latest stage (Phase 3 P3-12) |
| POST | `/api/engineering/{pid}/chain/ideas/{idea_id}/advance` | Yes | Advance an idea: research → define → shape → decide (go / needs-clarification / kill) (Phase 3 P3-12) |
| POST | `/api/engineering/{spec_id}/chain/review-package` | Yes | Build a BASE/HEAD diff review package; 422 on empty diff (Deep-read Wave-2) |
| POST | `/api/engineering/{spec_id}/chain/review/{axis}` | Yes | Spec or quality review over a review package (Deep-read Wave-2) |
| POST | `/api/engineering/{spec_id}/chain/review/{axis}/fix` | Yes | Fix loop, 5-round cap, fresh context on rounds 4-5 (Deep-read Wave-2) |
| POST | `/api/engineering/{spec_id}/chain/tasks/{task_id}/run` | Yes | Real per-task agent run + test ledger row (Deep-read Wave-2) |
| GET | `/api/goals` | Yes | Goals with task counts; `q=` searches title/description (P15-CAPABILITY) (Deep-read Wave-2) |
| POST | `/api/goals` | Yes | Create a goal (tree via parent_id) (Deep-read Wave-2) |
| GET | `/api/goals/{goal_id}` | Yes | Goal tree: subgoals + tasks (Deep-read Wave-2) |
| PATCH | `/api/goals/{goal_id}` | Yes | Update goal title/description/status (Deep-read Wave-2) |
| DELETE | `/api/goals/{goal_id}` | Yes | Delete a goal; its tasks detach, not deleted (P10-AGENT) |
| GET | `/api/goals/{goal_id}/tasks` | Yes | Tasks of a goal (Deep-read Wave-2) |
| POST | `/api/goals/{goal_id}/tasks` | Yes | Create a task under a goal (Deep-read Wave-2) |
| GET | `/api/tasks` | Yes | Open tasks (or all with ?open=false; ?goal_id= / ?project_id= scope, SG-0093); `q=` searches title/description (P15-CAPABILITY) (Deep-read Wave-2) |
| GET | `/api/tasks/{task_id}` | Yes | One task (Deep-read Wave-2) |
| PATCH | `/api/tasks/{task_id}` | Yes | Update task status/priority/work_ref/assignee (Deep-read Wave-2) |
| DELETE | `/api/tasks/{task_id}` | Yes | Delete one task (P10-AGENT) |
| POST | `/api/durable-tasks` | Yes | Enqueue a durable task (201 + task; kind general/document) (Phase 3 P3-21) |
| GET | `/api/durable-tasks` | Yes | List the account's durable tasks (Phase 3 P3-21) |
| GET | `/api/durable-tasks/{task_id}` | Yes | One durable task (Phase 3 P3-21) |
| POST | `/api/durable-tasks/{task_id}/cancel` | Yes | Cancel a queued/claimed durable task (Phase 3 P3-21) |
| POST | `/api/durable-tasks/{task_id}/retry` | Yes | Re-queue a failed durable task (Phase 3 P3-21) |
| POST | `/api/durable-tasks/{task_id}/document-progress` | Yes | Save document-task section checkpoints into the task row (Phase 3 P3-21) |
| POST | `/api/knowledge/crawl` | Yes | BFS deep crawl; requires approved:true, RunStore-mirrored (Deep-read Wave-2) |
| GET | `/api/knowledge/crawls/{crawl_id}` | Yes | Deep-crawl job status/pages (Deep-read Wave-2) |
| POST | `/api/knowledge/crawls/{crawl_id}/cancel` | Yes | Request cooperative cancel of a running crawl; stops before the next page fetch, keeps fetched pages, status `cancelled` (P1 resilience, SG-0429) |
| GET | `/api/notebooks/{notebook_id}/insights` | Yes | Notebook insight rows (Deep-read Wave-2) |
| POST | `/api/notebooks/{notebook_id}/insights/{insight_id}/save-as-note` | Yes | Promote an insight row to a note (Deep-read Wave-2) |
| GET | `/api/notebooks/{notebook_id}/saved-transforms` | Yes | Saved prompt transformations (Deep-read Wave-2) |
| POST | `/api/notebooks/{notebook_id}/saved-transforms` | Yes | Save a prompt transformation (Deep-read Wave-2) |
| POST | `/api/lessons/from-outline` | Yes | Lesson dict from an outline (Deep-read Wave-2) |
| POST | `/api/lessons/player` | Yes | Create an account-owned lesson player. A transient session is released on completion or expires after 15 minutes. |
| GET | `/api/lessons/player/{player_id}` | Yes | Lesson player snapshot (Deep-read Wave-2) |
| POST | `/api/lessons/player/{player_id}/start` | Yes | Start lesson playback (Deep-read Wave-2) |
| POST | `/api/lessons/player/{player_id}/pause` | Yes | Pause lesson playback (Deep-read Wave-2) |
| POST | `/api/lessons/player/{player_id}/resume` | Yes | Resume lesson playback at the same scene (Deep-read Wave-2) |
| POST | `/api/lessons/player/{player_id}/play-step` | Yes | Advance one action in an owned lesson and return an owned audio reference when voice narration succeeds |
| POST | `/api/lessons/player/{player_id}/interrupt` | Yes | Interrupt with a learner question (Deep-read Wave-2) |
| POST | `/api/lessons/player/{player_id}/end-discussion` | Yes | End discussion, return to paused cursor (Deep-read Wave-2) |
| POST | `/api/lessons/player/{player_id}/answer` | Yes | Answer a lesson question action (Deep-read Wave-2) |
| POST | `/api/skills/creator/draft` | Yes | Draft a contract-format skill (Deep-read Wave-2) |
| POST | `/api/skills/creator/evaluate` | Yes | Skill-creator eval loop: test prompts, evaluate, rewrite (Deep-read Wave-2) |
| POST | `/api/skills/creator/publish` | Yes | Publish a skill; refuses unless eval passed + checks pass (Deep-read Wave-2) |
| POST | `/api/skills/import/preview` | Yes | Dry-run curated import: hashes + scan, writes nothing (Deep-read Wave-2) |
| POST | `/api/skills/import/install` | Yes | Explicit per-skill install from a preview; hash-drift refused (Deep-read Wave-2) |
| GET | `/api/skills/personas` | Yes | File-based persona registry listing (Deep-read Wave-2) |
| GET | `/api/skills/personas/suggest` | Yes | Task-based persona suggestions (Deep-read Wave-2) |
| GET | `/api/skills/personas/validate` | Yes | Roster validation report (Deep-read Wave-2) |
| POST | `/api/teams/council/deliberate` | Yes | Council Deliberate mode — one model, three lenses (Skeptic/Builder/Pragmatist viewpoints on the same model, not a multi-model discussion; verdict and `panel_truth` say so, PROG-PREOWNER-02); splits returned, never manufactured consensus (Deep-read Wave-2); Batch 13 adds panel/profile/manual members, domain-seat locking, Chairman synthesis, enforcement re-prompts, session metadata, verdict-specific kill criteria; the response names the provider recipient (SG-0139). Stabilisation batch 12 (2026-12-07, D-STAB12-7) adds modes: `full` (default, unchanged), `duo` (exactly 2 lenses; a 1–1 tie is broken only by a pre-locked domain seat, otherwise the tie stands — never by mining chairman prose), `triad` (exactly 3 lenses; verdict carries "Strongest argument per option" extracted deterministically from Round-2 "strengthen" sentences); unknown mode or a panel size mismatching the mode → 422; P34-AUTO-AGENT adds an optional client `idempotency_key` + budget gate — outcome ledger appended exactly once, a still-running replay is a plain 409 |
| POST | `/api/teams/debate/scenarios` | Yes | Scenario branches: same debate under 1-3 injected variables, stated as assumptions (Batch 13) |
| GET | `/api/teams/debate/jobs/{job_id}/report` | Yes | Closing report for a finished debate: position ledger, quoted disagreements, what would change it (Batch 13); owner-scoped — 404 for other accounts (2026-12-05) |
| POST | `/api/teams/debate/estimate` | Yes | Debate cost estimate before start (Deep-read Wave-2) |
| POST | `/api/teams/debate/run` | Yes | Start a capped debate job (202 + poll id) (Deep-read Wave-2); the 202 response and the job record the provider recipient; 422 when no model is configured (SG-0139); P34-AUTO-AGENT adds an optional client `idempotency_key` + global budget reservation before any model call — exactly-once, a replay returns the stored result |
| GET | `/api/teams/debate/jobs/{job_id}` | Yes | Debate job status/result (Deep-read Wave-2); owner-scoped — 404 for other accounts (2026-12-05) |
| POST | `/api/teams/debate/jobs/{job_id}/stop` | Yes | Hard-stop a running debate job (Deep-read Wave-2) |
| GET | `/api/teams/hive/agents` | Yes | Hive agent registry (Deep-read Wave-2) |
| POST | `/api/teams/hive/agents` | Yes | Create a hive agent (Deep-read Wave-2) |
| POST | `/api/teams/hive/agents/{agent_id}/archive` | Yes | Archive a hive agent (Deep-read Wave-2) |
| GET | `/api/teams/hive/agents/{agent_id}/inbox` | Yes | Hive agent inbox (Deep-read Wave-2) |
| GET | `/api/teams/hive/agents/{agent_id}/outbox` | Yes | Hive agent outbox (Deep-read Wave-2) |
| POST | `/api/teams/hive/messages` | Yes | Send a hive message (routed, bounce-never-drop) (Deep-read Wave-2) |
| POST | `/api/teams/hive/route` | Yes | Route queued hive messages (Deep-read Wave-2) |
| POST | `/api/teams/hive/closing` | Yes | Closing-time broadcast (Deep-read Wave-2) |
| GET | `/api/teams/hive/closing/acks` | Yes | Collect closing-time ACKs (Deep-read Wave-2) |
| POST | `/api/teams/hive/breaker/beat` | Yes | Server-side breaker tick (state in hive/breaker.json) (Deep-read Wave-2) |
| GET | `/api/teams/hooks/queue` | Yes | External-agent approval queue: pending + head (Deep-read Wave-2) |
| POST | `/api/teams/hooks/queue/decide` | Yes | Decide the head approval only; stale clicks refused (Deep-read Wave-2) |
| POST | `/api/teams/hooks/phone/issue` | Yes | Issue a one-decision phone approval token (Deep-read Wave-2) |
| POST | `/api/teams/hooks/phone/consume` | Yes | Consume a phone token and apply its decision (Deep-read Wave-2) |
| GET | `/api/teams/worktrees` | Yes | List git worktrees for a repo (Deep-read Wave-2) |
| POST | `/api/teams/worktrees` | Yes | Create a git worktree (Deep-read Wave-2) |
| POST | `/api/teams/worktrees/remove` | Yes | Remove a git worktree (Deep-read Wave-2) |
| POST | `/api/teams/worktrees/run` | Yes | Run an argv command inside a worktree (Deep-read Wave-2) |
| POST | `/api/teams/worktrees/annotate` | Yes | Validate diff-line review comments against a diff (Deep-read Wave-2) |
| GET | `/api/knowledge/catalogue` | Yes | Curated MCP-server + LLM-pattern catalogue (Batch 9) |
| POST | `/api/knowledge/packs` | Yes | the workspace pack-style workspace pack (Batch 9) |
| POST | `/api/knowledge/code-map/refresh` | Yes | Refresh code memory if stale (Batch 9) |
| POST | `/api/knowledge/code-map/change-impact` | Yes | Callers + tests + layers for a symbol (Batch 9) |
| POST | `/api/knowledge/code-map/analysis` | Yes | Code-map analysis incl. hubs + surprising links (Batch 9) |
| POST | `/api/knowledge/watched-folders` | Yes | Create a watched-folder source (stored path + name) and run the first sync; owner-scoped; duplicate path → 409; outside the workspace root → 422 (Phase 3 P3-38) |
| GET | `/api/knowledge/watched-folders` | Yes | List the caller's watched-folder sources with per-source sync status (Phase 3 P3-38) |
| GET | `/api/knowledge/watched-folders/{source_id}` | Yes | One watched-folder source with its mirrored-file list (Phase 3 P3-38) |
| POST | `/api/knowledge/watched-folders/{source_id}/sync` | Yes | Sync now: SHA-256 scan, re-ingest only added/changed files via the existing Chroma pipeline, delete removed files (chunks + `UploadedFile` row); disabled source → 409 (Phase 3 P3-38) |
| POST | `/api/knowledge/watched-folders/{source_id}/check` | Yes | Stale check without ingest: reports added/changed/removed counts and marks the source stale (Phase F P3-76) |
| PATCH | `/api/knowledge/watched-folders/{source_id}` | Yes | Rename / enable / disable a watched-folder source (Phase 3 P3-38) |
| DELETE | `/api/knowledge/watched-folders/{source_id}` | Yes | Delete a watched-folder source and remove its mirrored files (chunks + `UploadedFile` rows) so the content stops being retrievable (Phase 3 P3-38) |
| GET | `/api/memory/observations` | Yes | Observation ledger list (Batch 9) |
| GET | `/api/memory/observations-context` | Yes | Top observations as a chat context block (Batch 9) |
| POST | `/api/memory/observations` | Yes | Mint an observation (defense-checked) (Batch 9) |
| GET | `/api/memory/observations/{id}` | Yes | One observation (Batch 9) |
| POST | `/api/memory/observations/{id}/refine` | Yes | Strengthen/weaken an observation (Batch 9) |
| POST | `/api/memory/observations/{id}/supersede` | Yes | Supersede an observation (Batch 9) |
| POST | `/api/memory/ops/preview` | Yes | memory-op ops preview, never writes (Batch 9) |
| POST | `/api/memory/ops/apply` | Yes | Apply previewed ops (confirm + known ids only) (Batch 9) |
| GET | `/api/memory/notes` | Yes | Browsable Markdown memory notes (Batch 9) |
| POST | `/api/memory/notes` | Yes | Write a dated, typed Markdown memory note (Batch 9) |
| GET | `/api/memory/notes/{id}` | Yes | One Markdown memory note (Batch 9) |
| POST | `/api/memory/notes/normalize` | Yes | Merge duplicate Markdown notes, with report (Batch 9) |
| GET | `/api/research/search-provider` | Yes | Effective search provider and the account's web-search preference |
| GET | `/api/research/source-plugins` | Yes | Registered research-source plugins with their status (Phase 3 P3-8; federated scholar MCP is a follow-up, listed as planned) |
| POST | `/api/research/jobs` | Yes | Create a deep-research job (Batch 9) |
| GET | `/api/research/jobs` | Yes | List recent research jobs for the signed-in account (`q=` searches question, report, learnings and sources, P13/P14-CAPABILITY; `limit`/`offset` + `total`/`has_more` page older jobs, P15-CAPABILITY) |
| GET | `/api/research/jobs/{id}` | Yes | Research job state (Batch 9) |
| DELETE | `/api/research/jobs/{id}` | Yes | Delete own research job + ledger row (P13-CAPABILITY) |
| POST | `/api/research/jobs/{id}/plan/decide` | Yes | Annotate a research plan before it runs (Phase 18 P18-PLAN): steps read back from the owner's stored plan (other account = 404), per-search edit/note/skip applied; approve makes the reviewed plan authoritative at run time (no planner replaces it, note joins that search, skipped never searched), reject blocks the run (409) until re-reviewed; already-ran job = 409 |
| POST | `/api/research/jobs/{id}/run` | Yes | Run a research job (Batch 9) |
| POST | `/api/research/jobs/{id}/report` | Yes | Cited report (422 on uncited claims) (Batch 9) |
| POST | `/api/research/pixel-read` | Yes | Render a page to screenshot tiles and read them with the configured vision model; honest statuses when no model / render fails; requires `pixelRagEnabled` (Phase 3 P3-27) |
| POST | `/api/research/jobs/{id}/slides` | Yes | Guarded slide/lesson outline from the report (Batch 9) |
| GET | `/api/research/jobs/{id}/source-graph` | Yes | Source graph over the job's own sources (Batch 9) |
| GET | `/api/notebooks/{id}/timeline` | Yes | Notebook source timeline (Batch 9) |
| POST | `/api/notebooks/{id}/deep-research` | Yes | Notebook-scoped deep-research job (Batch 9) |
| POST | `/api/agent/runtime/plan` | Yes | Tool-call dependency planning (Batch 10) |
| POST | `/api/agent/runtime/contract` | Yes | Freeze a per-turn tool contract (Batch 10) |
| POST | `/api/agent/runtime/contract/check` | Yes | Check one tool against a contract (Batch 10) |
| POST | `/api/agent/runtime/compact` | Yes | Structured compaction + branch save (Batch 10) |
| GET | `/api/agent/runtime/branches` | Yes | List compaction branches (Batch 10) |
| POST | `/api/agent/runtime/branches/{id}/resume` | Yes | Resume a branch as a child branch (Batch 10) |
| POST | `/api/agent/runtime/runs/{id}/steer` | Yes | Inject a steering message mid-run (Batch 10) |
| POST | `/api/agent/runtime/runs/{id}/abort` | Yes | Abort a run at the next step boundary (Batch 10) |
| GET | `/api/agent/runtime/runs/{id}/steering` | Yes | Queued steering + abort state (Batch 10) |
| POST | `/api/agent/runtime/approvals/defer` | Yes | Defer a risky call to the tray (Batch 10) |
| GET | `/api/agent/runtime/approvals/tray` | Yes | The "Needs you" approval tray (Batch 10) |
| POST | `/api/agent/runtime/approvals/{id}/decide` | Yes | Decide a deferred approval, exactly once (Batch 10) |
| POST | `/api/agent/runtime/sandbox` | Yes | Per-run sandbox preview / create (confirm) (Batch 10) |
| POST | `/api/agent/runtime/sandbox/verify` | Yes | Verify gate preview / run (confirm) (Batch 10) |
| POST | `/api/agent/runtime/flow` | Yes | Ticket graph: order + frontier + branch review (Batch 10) |
| POST | `/api/agent/runtime/hive/drain` | Yes | Inbox drain + critical-only escalation (Batch 10) |
| GET | `/api/agent/runtime/drivers` | Yes | Supervised external runtimes, detection only (Batch 10) |
| GET | `/api/agent/runtime/drivers/{name}/detect` | Yes | Detect one external runtime binary (Batch 10) |
| POST | `/api/agent/runtime/eval/propose` | Yes | Propose a change from an eval delta, never apply (Batch 10) |
| POST | `/api/skills/propose-from-transcript` | Yes | Draft a skill from a chat transcript (Batch 10) |
| POST | `/api/skills/propose-from-runs` | Yes | Draft skills from run-history clusters (Batch 10) |
| POST | `/api/skills/drafts/save` | Yes | Save a user-reviewed skill draft (not installed) (Batch 10) |
| GET | `/api/skills/{name}/trigger-eval` | Yes | Trigger-accuracy eval for a skill (Batch 10) |
| POST | `/api/skills/{name}/eval-blind` | Yes | Blind A/B gate scored from supplied outputs (Batch 10) |
| POST | `/api/skills/{name}/bootstrap` | Yes | Approval-gated bootstrap skill body (Batch 10) |
| POST | `/api/skills/stack-suggest` | Yes | Suggest skills from Sangam's own registry for a workspace's detected stack (suggest-only; `project_path` must resolve inside the workspace root); each suggestion names only a real registry skill, with install action (`none`/`enable-pack`/`unavailable`) + dry-run preview + `unmapped_stack` (Phase 3 P3-57) |
| POST | `/api/skills/stack-install` | Yes | One-click install of one suggested skill; pack enable is hash-verified against the registry manifest (refused 409 on mismatch) (Phase 3 P3-57) |
| POST | `/api/skills/registry-audit` | Yes | (Re)build the SHA-256 registry manifest from the audited registry (Phase 3 P3-57) |
| GET | `/api/skills/registry-audit` | Yes | Read the SHA-256 registry manifest statuses (`ok`/`mismatch`/`missing`/`unrecorded`) (Phase 3 P3-57) |

| GET | `/api/devqa/node-catalogue` | Yes | Typed workflow node catalogue (Batch 12) |
| GET | `/api/devqa/workflow-templates` | Yes | workflow depth-style starter graphs: chatbot / agent / workflow (Batch 12) |
| GET | `/api/devqa/workflow-templates/{name}` | Yes | One starter graph (Batch 12) |
| POST | `/api/devqa/workflows/validate` | Yes | Strict workflow validation incl. variable-pool scoping (Batch 12) |
| POST | `/api/devqa/workflows/{workflow_id}/runs/{run_id}/resume` | Yes | Resume an awaiting_input run, exactly once (Batch 12) |
| POST | `/api/devqa/spec/constitution/check` | Yes | the spec chain constitution gate (keyword-overlap heuristic) (Batch 12) |
| POST | `/api/devqa/spec/mvp-order` | Yes | P1-only MVP task order with dependency checks (Batch 12) |
| POST | `/api/devqa/crawl/order` | Yes | Crawl frontier order: bfs / dfs / best_first (Batch 12) |
| POST | `/api/devqa/crawl/filter` | Yes | Crawl FilterChain: content_type / domain / keyword (Batch 12) |
| POST | `/api/devqa/crawl/chunk` | Yes | Markdown chunking: paragraph / heading / fixed (Batch 12) |
| POST | `/api/devqa/crawl/link-graph` | Yes | Link graph over crawled pages (Batch 12) |
| POST | `/api/devqa/security/scope/validate` | Yes | Validate a scope file (domains / CIDRs / excluded) (Batch 12) |
| POST | `/api/devqa/security/scope/check` | Yes | Hard scope check for a target (Batch 12) |
| POST | `/api/devqa/security/findings/dedup` | Yes | Finding dedup by fingerprint (Batch 12) |
| POST | `/api/devqa/security/findings/cvss-guard` | Yes | CVSS score + version guard before validation (Batch 12) |
| POST | `/api/devqa/security/coverage` | Yes | Coverage ledger: probed vs discovered (Batch 12) |
| POST | `/api/devqa/security/gates` | Yes | Sandbox pre-flight gates, failing closed (Batch 12) |
| GET | `/api/devqa/security/checklist/{phase}` | Yes | Guided security phase checklist (Batch 12) |
| POST | `/api/devqa/security/categories/reject` | Yes | Excluded-category import rejection, wholesale (Batch 12) |
| POST | `/api/devqa/security/tools/availability` | Yes | Tool availability probing, never installs (Batch 12) |
| POST | `/api/devqa/qa/cassette-to-test` | Yes | Generate a pytest case from a cassette, review-only (Batch 12) |
| POST | `/api/devqa/qa/replay-diff` | Yes | Replay diff with noise stripping (Batch 12) |
| POST | `/api/devqa/qa/js-lint` | Yes | JS best-practices lint findings, never rewrites (Batch 12) |
| POST | `/api/devqa/qa/suite-report` | Yes | Suite report; quarantined passes are not green (Batch 12) |
| GET | `/api/devqa/qa/test-tags` | Yes | Test tags: cold / live / quarantined (Batch 12) |
| GET | `/api/devqa/platform/health-actions` | Yes | Sangam-side health action catalogue with risk + undo (Batch 12) |
| POST | `/api/devqa/platform/services` | Yes | Register a local service URL for health checks (Batch 12) |
| GET | `/api/devqa/platform/services` | Yes | List registered services (Batch 12) |
| POST | `/api/devqa/platform/services/{service_id}/check` | Yes | Probe a service now, record in uptime history (Batch 12) |
| GET | `/api/devqa/platform/services/{service_id}/uptime` | Yes | Uptime summary (unknown until checks exist) (Batch 12) |
| POST | `/api/devqa/platform/notifications/webhook` | Yes | webhook inbox-shaped webhook-in (secret-gated inbox) (Batch 12) |
| GET | `/api/devqa/platform/notifications` | Yes | In-app notification inbox (Batch 12) |
| POST | `/api/devqa/platform/notifications/{note_id}/read` | Yes | Mark a notification read (Batch 12) |
| GET | `/api/devqa/platform/vm-profiles` | Yes | pre-flight gates-style VM profiles, documented configs only (Batch 12) |
| GET | `/api/devqa/platform/platform-checks-catalog` | Yes | safe half of the platform checks: read-only checks + documented tweaks (Batch 12) |
| POST | `/api/devqa/platform/analytics/event` | Yes | Taxonomy-validated analytics event (Batch 12) |
| POST | `/api/devqa/platform/analytics/funnel` | Yes | Simple session funnel over supplied events (Batch 12) |
| GET | `/api/devqa/chat/prompt-templates` | Yes | Prompt template library (Batch 12) |
| POST | `/api/devqa/chat/folders` | Yes | Create a chat folder (Batch 12) |
| GET | `/api/devqa/chat/folders` | Yes | List chat folders (Batch 12) |
| POST | `/api/devqa/chat/folders/{folder_id}/chats` | Yes | Add a chat to a folder (Batch 12) |
| POST | `/api/devqa/chat/presets/share` | Yes | Share a model preset (settings only, never keys/history) (Batch 12) |
| GET | `/api/devqa/chat/presets` | Yes | List model presets (Batch 12) |
| GET | `/api/quality-loop/capabilities` | Yes | List derived capabilities with their trace basis (Phase 3 P3-63) |
| POST | `/api/quality-loop/capabilities/{capability}/criteria` | Yes | Save a new version of per-capability eval criteria (Phase 3 P3-63) |
| GET | `/api/quality-loop/capabilities/{capability}/criteria` | Yes | Latest criteria version for a capability (Phase 3 P3-63) |
| GET | `/api/quality-loop/runs/{run_id}/score` | Yes | Score a finished run's trace against its capability criteria, with per-check evidence; 409 for a running run (Phase 3 P3-63) |
| POST | `/api/quality-loop/datasets` | Yes | Create a versioned eval dataset (Phase 3 P3-63) |
| GET | `/api/quality-loop/datasets` | Yes | List eval datasets (Phase 3 P3-63) |
| POST | `/api/quality-loop/datasets/{name}/collect` | Yes | Collect failed/low-scoring traces into a new dataset version (Phase 3 P3-63) |
| GET | `/api/quality-loop/datasets/{name}/versions/{version}` | Yes | Read one pinned dataset version (Phase 3 P3-63) |
| POST | `/api/quality-loop/datasets/{name}/versions/{version}/score` | Yes | Score a pinned dataset version (Phase 3 P3-63) |
| GET | `/api/quality-loop/compare-models` | Yes | Re-score recorded calls per provider/model (recorded labels only; unlabelled calls counted and excluded) (Phase 3 P3-63) |
| POST | `/api/quality-loop/measurements` | Yes | Record a before/after improve measurement pinned to a dataset version (Phase 3 P3-63) |
| GET | `/api/quality-loop/measurements` | Yes | List improve measurements with their deltas (Phase 3 P3-63) |
| GET | `/api/quality-loop/tools/costs` | Yes | Tool cost tiers + destructiveness declarations (Phase 3 P3-63) |
| GET | `/api/runs/{run_id}/summary` | Yes | Two-level summary of a completed run: per-turn summaries feeding a run-level summary, extractive by default (Phase 3 P3-64) |
| GET | `/api/runs/approaches` | Yes | Find successful approaches by task goal; each shows its source run, reuse count and last outcome (Phase 3 P3-64) |
| POST | `/api/runs/{run_id}/reuse-approach` | Yes | Mark an approach reused on a run (Phase 3 P3-64) |
| GET | `/api/memory/embedding-consistency` | Yes | Embedding-model consistency status: ok / never_recorded / model_changed (Phase 3 P3-64) |
| POST | `/api/memory/embedding-reembed` | Yes | Record a re-embed pass, clearing the model-change block (Phase 3 P3-64) |
| POST | `/api/teams/pipeline/lookout` | Yes | Pre-flight danger scan of a task briefing before an unattended team run: clear / caution / block (Phase 3 P3-65) |
| GET | `/api/teams/pipeline/goals` | Yes | List durable goal artifacts (Phase 3 P3-65) |
| POST | `/api/teams/pipeline/goals` | Yes | Create a goal artifact without starting a loop (Phase 3 P3-65) |
| GET | `/api/teams/pipeline/goals/{artifact_id}` | Yes | Read one goal artifact with its checkpoints and evidence (Phase 3 P3-65) |
| GET | `/api/teams/pipeline/goals/{artifact_id}/export` | Yes | Export a goal artifact for handoff (Phase 3 P3-65) |
| POST | `/api/teams/pipeline/goals/import` | Yes | Import a goal artifact, resuming from its checkpoints (Phase 3 P3-65) |
| PATCH | `/api/teams/pipeline/goals/{artifact_id}/checkpoints` | Yes | Update a goal artifact's checkpoints; done-without-evidence coerces to unverified (Phase 3 P3-65) |
| GET | `/api/teams/pipeline/skill-proposals` | Yes | List skill-extraction proposals (Phase 3 P3-65) |
| POST | `/api/teams/pipeline/skill-proposals/{proposal_id}/approve` | Yes | Approve a skill proposal; returns a draft only, writes no file (Phase 3 P3-65) |
| POST | `/api/teams/pipeline` | Yes | Start a staged team run: plan → spec → execute → verify → fix loop (Phase 3 P3-65) |
| GET | `/api/teams/pipeline/{run_id}/verdicts` | Yes | List structured reviewer verdicts for a team run (Phase 3 P3-65) |
| GET | `/api/teams/pipeline/{run_id}/goal` | Yes | Read the goal artifact attached to a team run (Phase 3 P3-65) |
| GET | `/api/teams/pipeline/{run_id}/skill-proposals` | Yes | List skill-extraction proposals from a team run (Phase 3 P3-65) |
| GET | `/api/notifications/gotify` | Yes | Read the Gotify push-channel config (token masked) (Phase 3 P3-66) |
| PUT | `/api/notifications/gotify` | Yes | Save the Gotify push-channel config: server URL + app token + per-event toggles (Phase 3 P3-66) |
| DELETE | `/api/notifications/gotify` | Yes | Remove the Gotify push-channel config (Phase 3 P3-66) |
| POST | `/api/notifications/gotify/test` | Yes | Send a test push via the configured Gotify server; reports the real outcome (Phase 3 P3-66) |
| GET | `/api/notifications/gotify/deliveries` | Yes | List Gotify delivery attempts with honest outcomes (Phase 3 P3-66) |
| GET | `/api/notifications/channels` | Yes | Multi-channel notifications (Phase F P3-74): Telegram/Discord/Slack/email channel configs on the Gotify model (encrypted secret, masked reads, per-event toggles OFF by default) |
| GET | `/api/notifications/channels/{channel}` | Yes | Read one channel config, secret masked (Phase F P3-74) |
| PUT | `/api/notifications/channels/{channel}` | Yes | Save one channel config + per-event matrix (runs/backups/scheduled_tasks/system); saving re-enables an auto-disabled channel (Phase F P3-74) |
| DELETE | `/api/notifications/channels/{channel}` | Yes | Remove one channel config (Phase F P3-74) |
| POST | `/api/notifications/channels/{channel}/test` | Yes | Send-test per channel; reports the real outcome; a successful test re-enables an auto-disabled channel (Phase F P3-74) |
| GET | `/api/notifications/channels/{channel}/deliveries` | Yes | Channel delivery log with honest outcomes; a channel auto-disables after 3 consecutive failed deliveries, reason shown (Phase F P3-74) |
| POST | `/api/backups/run` | Yes | Run a scheduled-backup snapshot now (Phase F P3-74): SQLite online backup + Chroma copy with a sha256 manifest, restore-into-scratch verification on every backup (verify failure = backup failure) |
| GET | `/api/backups` | Yes | List backup runs with verification outcomes (Phase F P3-74) |
| GET | `/api/backups/{backup_id}` | Yes | One backup run with its manifest and verification detail (Phase F P3-74) |
| POST | `/api/backups/{backup_id}/verify` | Yes | Re-verify a backup: restore into scratch, integrity check, row-count compare, Chroma hash check (Phase F P3-74) |
| GET | `/api/ops/resources` | Yes | Ops resource strip feed (Phase F P3-74): host CPU/memory/disk + DB health for the Runs page; honest "unavailable" when a metric cannot be read |
| POST | `/api/review/rag-diagnosis` | Yes | RAG failure diagnostics (Phase F P3-75 A3): deterministic retrieval/ranking/chunking/generation classification with evidence numbers |
| POST | `/api/review/citations/validate` | Yes | Exact-quote citation validator (Phase F P3-75 A2): a citation that does not quote its source exactly is refused |
| POST | `/api/review/panel/regroup` | Yes | LLM panel regroup (Phase F P3-75 A4): anonymised shuffled rebuttals regrouped by finding, UPHOLD/REJECT/CONCEDE/MISSED, CONTESTED named, unreadable rebuttals named |
| POST | `/api/review/release-brief` | Yes | Release radar brief (Phase F P3-75 A5): release-note impact ranking + patch-noise filtering; also a `dependency-brief` automation action (dry-run, no delivery) |
| POST | `/api/review/audit-chain` | Yes | Hash-chained audit append/verify (Phase F P3-75 A6): SHA-256 chain, tamper-evident; invented trust scores confirmed SKIP |
| POST | `/api/review/skill-proposal` | Yes | Self-improving skill proposal (Phase F P3-75 A7): binary-criteria scoring of current vs proposed, diff shown; proposal-only |
| POST | `/api/review/skill-proposal/apply` | Yes | Apply a skill proposal (Phase F P3-75 A7): requires `approved=true`, goes through the versioned save; no silent-overwrite path |
| POST | `/api/review/scope-creep` | Yes | Scope creep detector (Phase F P3-75 A8): diff vs stated intent → keep/split/justify |
| POST | `/api/review/commit-history` | Yes | Commit archaeologist (Phase F P3-75 A9): read-only local git history — introducing commit, timeline, co-changes, authorship, revert/workaround/TODO/issue signals; path-safety checked |
| POST | `/api/review/dependency-check` | Yes | Dependency doctor + upgrade advisor (Phase F P3-75 A10): manifest checks (stdlib pins, backports, unpinned, duplicates/conflicting) + upgrade verdict from version delta and note signals |
| POST | `/api/review/stalled-projects` | Yes | Project graveyard audit (Phase F P3-75 A11): stalled-work audit over supplied/Sangam projects, cause signals, pulse ranking, one recommendation; no machine-wide scanning |
| POST | `/api/writing/first-reader` | Yes | First reader pass (Phase F P3-75 A12): skim view + passage attention scaffold, report-only, labelled simulated, never rewrites |
| POST | `/api/review/token-report` | Yes | Token/context optimisation report (Phase F P3-75 A13/A14): measured compact-table serialisation and anomaly-keeping compaction on Sangam fixtures; irregular data refused, JSON kept |
| POST | `/api/review/dashboard` | Yes | Dashboard canvas (Phase F P3-75 A15): validated dashboard spec (chart/KPI/table panels) rendered as one script-free HTML artifact; no second canvas |
| POST | `/api/hunt-campaigns` | Yes | Create a hunt campaign with an explicit scope record (own code / own systems / allowlisted target; anything else refused) (Phase 3 P3-67) |
| GET | `/api/hunt-campaigns` | Yes | List hunt campaigns (Phase 3 P3-67) |
| GET | `/api/hunt-campaigns/{campaign_id}` | Yes | Read one hunt campaign with its stage history (Phase 3 P3-67) |
| POST | `/api/hunt-campaigns/{campaign_id}/advance` | Yes | Advance a campaign to the next stage (invalid transitions rejected; resume from last completed stage) (Phase 3 P3-67) |
| POST | `/api/hunt-campaigns/{campaign_id}/brain` | Yes | Add an endpoint to the campaign brain (dedup by kind + identifier; out-of-scope rejected) (Phase 3 P3-67) |
| POST | `/api/hunt-campaigns/{campaign_id}/findings` | Yes | Add a finding to a campaign (Phase 3 P3-67) |
| POST | `/api/hunt-campaigns/{campaign_id}/triage` | Yes | Batch-triage all findings through the fixed 7-Question Gate (Phase 3 P3-67) |
| POST | `/api/hunt-campaigns/{campaign_id}/chains` | Yes | Build an analytic A→B chain over validated findings only (never executed) (Phase 3 P3-67) |
| POST | `/api/hunt-campaigns/{campaign_id}/dupcheck` | Yes | Dupcheck findings against campaign history and the P3-7 SecurityFinding table (Phase 3 P3-67) |
| POST | `/api/hunt-campaigns/{campaign_id}/learn` | Yes | Record approaches + outcomes at the learn stage (Phase 3 P3-67) |
| POST | `/api/hunt-campaigns/{campaign_id}/report` | Yes | Render the canonical campaign report (Phase 3 P3-67) |
| POST | `/api/hunt-campaigns/{campaign_id}/render-check` | Yes | Verify rendered report copies match the canonical source; fails on drift (Phase 3 P3-67) |
| POST | `/api/hunt-campaigns/{campaign_id}/dry-run-plans` | Yes | Create a binding dry-run plan for destructive campaign ops (changes nothing) (Phase 3 P3-67) |
| POST | `/api/hunt-campaigns/{campaign_id}/dry-run-plans/{plan_id}/execute` | Yes | Execute exactly the stored dry-run plan, once (Phase 3 P3-67) |
| POST | `/api/hunt-campaigns/{campaign_id}/engagement-plan` | Yes | Show the defensive engagement plan: RoE confirmations + allowlisted checks + stop rule; born unapproved, owner-session only (RAA-G, given #124) |
| POST | `/api/hunt-campaigns/{campaign_id}/engagement-plan/approve` | Yes | Approve the exact shown plan (hash-bound); probe stages refuse until approved, owner-session only (RAA-G) |
| POST | `/api/hunt-campaigns/{campaign_id}/fix-verify` | Yes | Blue-team fix verification: re-run approved proof check, honest before/after record, counts only (RAA-G) |
| GET | `/api/folder-grants` | Yes | List chosen-folder grants; owner-session only (Round Z) |
| POST | `/api/folder-grants` | Yes | Grant a folder read or read+write; owner-session only (Round Z) |
| POST | `/api/folder-grants/validate` | Yes | Validate a folder path before granting; owner-session only (Round Z) |
| PATCH | `/api/folder-grants/{grant_id}` | Yes | Change a folder grant; owner-session only (Round Z) |
| DELETE | `/api/folder-grants/{grant_id}` | Yes | Revoke a folder grant; owner-session only (Round Z) |
| GET | `/api/computer-control/status` | Yes | Computer-control state + platform honesty; owner-session only, born off (RAA-F) |
| PUT | `/api/computer-control/settings` | Yes | Enable/disable computer control + approval mode; owner-session only (RAA-F) |
| POST | `/api/computer-control/session` | Yes | Grant an expiring computer-control session scope; owner-session only (RAA-F) |
| DELETE | `/api/computer-control/session` | Yes | Revoke the computer-control session scope; owner-session only (RAA-F) |
| POST | `/api/computer-control/stop` | Yes | Computer-control kill switch: off + revoke + cancel pending; owner-session only (RAA-F) |
| GET | `/api/computer-control/pending` | Yes | Computer-control approvals waiting for the owner; owner-session only (RAA-F) |
| POST | `/api/computer-control/pending/{pending_id}/approve` | Yes | Approve the exact pending computer action (hash-bound); owner-session only (RAA-F) |
| POST | `/api/computer-control/pending/{pending_id}/deny` | Yes | Deny the pending computer action; owner-session only (RAA-F) |
| GET | `/api/computer-control/activity` | Yes | Computer-control audit log (no typed text/screenshots); owner-session only (RAA-F) |
| POST | `/api/computer-control/action` | Yes | Owner's own manual computer action from Settings; owner-session only (RAA-F) |
| POST | `/api/memory/recall-with-mode` | Yes | Knowledge recall through the three-mode ladder (semantic → SQLite FTS → local keyword) with the serving mode recorded (Phase 3 P3-67) |
| GET | `/api/decisions/engines` | Yes | List decision engines and their status (provider-model / local, local honestly not-evaluated when unreachable) (Phase 3 P3-68) |
| GET | `/api/decisions` | Yes | List typed decisions with their probabilities, thresholds and outcomes (Phase 3 P3-68) |
| POST | `/api/decisions/ask` | Yes | Ask a typed decision (choice / yes-no / score) and route by the confidence threshold (Phase 3 P3-68) |
| POST | `/api/decisions/photo-vs-record` | Yes | Two-photo reference-vs-target decision (match / mismatch / can't-tell) (Phase 3 P3-68) |
| POST | `/api/decisions/{decision_id}/confirm` | Yes | Record the user's verdict on a decision (correct / incorrect) — the only way an outcome becomes known (Phase 3 P3-68) |
| GET | `/api/decisions/calibration` | Yes | Calibration report over recorded decisions (counts only; accuracy null when no outcome is known) (Phase 3 P3-68) |

#### Backward compatibility policy (SG-0602, 2026-12-05)

Guaranteed stable — a change here fails the compat pins in `tests/test_backward_compat.py` and must be a deliberate, recorded decision, never a side effect:
- The error envelope (`contracts.error_envelope`): `{error: {code, message, details}, correlation_id}`; messages are secret-redacted. Since the 2026-12-06 code-quality batch (SG-0590), every HTTP error carries it alongside the legacy `detail` key — the central `HTTPException` / `RequestValidationError` handlers in `main.py`, the CSRF 403, and the rate-limit 429 (code from `contracts.http_error_code`); the 500 middleware path already did. Since the 2026-12-07 stabilisation batch 7 (D-STAB7-2), `contracts.http_error_body` is the single constructor for all of them (the 500 middleware path and the validation handler are rewired onto it) and `detail` is a string on every unified error: validation errors carry `detail` = `"Request validation failed"` with the full field-error list at `error.details.errors`. Validation-error `details` carry only `loc`/`msg`/`type`, never submitted values. A dict `detail` is honoured by the same constructor (`message`/`error` → `error.message`, a string `code` → `error.code`) — the two pre-existing dict sites stay dicts because the frontend reads them as dicts (file-delete 503 `{"code": "file_cleanup_pending", ...}`, security-report 422 `{"error": ..., "unvalidated": [...]}`). Whole-request failures are HTTP errors with this envelope, never bare-200 `{"error": ...}` bodies: `/compare/synthesize` and `/chat/repair-structured-output` transport failures are 502s, code-graph query errors are 400/404/422 at the route boundary; per-leg/per-item errors stay 200 inside their items. `request_id` and `correlation_id` both carry the same value, documented aliases (legacy key vs envelope key).
- The pagination block (`contracts.paginate`): `{items, pagination: {total, limit, offset, has_more}}`; `limit` clamps to 1–200.
- User settings: version 1 shape plus migration behaviour — a versionless blob migrates to v1 (unknown keys dropped, invalid values reset to schema defaults, stamped `settingsVersion: 1`); a future version is refused, never guessed forward.
- Project snapshots: version 2 shape plus v1 import (the five v2 sections default to `[]`); an unknown version is refused.
- `GET /version` (`{version, latest_version, update_available}`) and `GET /api/about` (`{version, latest_version, update_available, changelog, documents, support}`): evolution is additive-only — new optional fields may appear, existing fields never change type or meaning or disappear.

May change without a compat decision: internal-only fields, new endpoints, UI text and layout.

Deliberate exceptions (decided elsewhere, pinned by the same suite — not failures): HTTP `/api/system/backup` stays removed (404; Phase 5 ownership decision — whole-DB export to any authenticated user; the operator CLI is the backup path); legacy rows' original download/delete stay 404 for every account (Phase 5); analytics routes stay 404 while `FEATURE_ANALYTICS` is off.

#### About and telemetry (SG-0173 / SG-0174, 2026-12-05)

- About: `GET /api/about` (version, changelog parsed live from repo-root `CHANGELOG.md`, the allowlisted in-repo documents, and a support note naming the in-app documentation plus the project repository `https://github.com/keshria-hacker/sangam` — no support e-mail or status URL exists, so none is claimed) and `GET /api/about/doc/{name}` (allowlist only: `changelog`, `credits`, `notice`, `architecture`). The Settings > General About section renders it, with documents opening in-app.
- Telemetry: anonymous performance telemetry is opt-in and off by default. The persisted path (`analytics.record_event`) records only when the `FEATURE_ANALYTICS` flag is on AND the caller's `analyticsOptIn` is `true`, failing closed otherwise; the only persisted performance sample is the bounded `ChatStreamSample` schema (counts only, extra fields forbidden). The in-memory provider ledger (`contracts.TelemetryLedger`: provider, model, latency, token counts, cost, success, redacted error category, request correlation id — never message content, user identifiers, file contents or provider keys) is recorded at the single chat-stream USAGE site only when the caller's opt-in resolves true for that stream (`chat_stream_routes.telemetry_opted_in_for_user`, one shared helper with the persisted path). Inspection is local-only: `GET /analytics/my-events` returns the caller's own recorded events; nothing is ever sent to a network endpoint.
| DELETE | `/api/artifacts/{artifact_id}/kv` | Yes | Clear artifact kv (Phase 7 P7-11) |
| GET | `/api/artifacts/{artifact_id}/kv` | Yes | List artifact kv (Phase 7 P7-11) |
| POST | `/api/artifacts/{artifact_id}/kv/batch` | Yes | Atomic batch: every op applies or none does (one transaction). (Phase 7 P7-11) |
| DELETE | `/api/artifacts/{artifact_id}/kv/entry` | Yes | Delete artifact kv entry (Phase 7 P7-11) |
| GET | `/api/artifacts/{artifact_id}/kv/entry` | Yes | Get artifact kv entry (Phase 7 P7-11) |
| PUT | `/api/artifacts/{artifact_id}/kv/entry` | Yes | Set artifact kv entry (Phase 7 P7-11) |
| GET | `/api/automations/{automation_id}/runs` | Yes | Run history with state diffs (P7-10), newest first, capped. |
| GET | `/api/background-turns/{turn_id}` | Yes | Get background turn (Phase 7 P7-13) |
| POST | `/api/background-turns/{turn_id}/cancel` | Yes | Cancel background turn (Phase 7 P7-13) |
| POST | `/api/background-turns/{turn_id}/steer` | Yes | Steer background turn (Phase 7 P7-13) |
| GET | `/api/budgets` | Yes | The caller's budget policy + current day/month spend. (Phase 7 P7-3) |
| PUT | `/api/budgets` | Yes | Replace the caller's budget policy (all-null clears caps). (Phase 7 P7-3) |
| POST | `/api/budgets/preflight` | Yes | Dry-run the worst-case estimate + cap check for one call. (Phase 7 P7-3) |
| GET | `/api/budgets/usage` | Yes | All-modality ledger analytics for the caller (p95, cache, …). (Phase 7 P7-3) |
| GET | `/api/budgets/usage.csv` | Yes | The caller's own ledger rows as CSV (bounded, newest last). (Phase 7 P7-3) |
| GET | `/api/calendar/events` | Yes | Expanded occurrences overlapping [start, end) (default: next 30d); `q=` searches all time with `limit`/`offset`, exact `total`/`has_more` (P15-CAPABILITY). (Phase 7 P7-8) |
| POST | `/api/calendar/events` | Yes | Create calendar event (Phase 7 P7-8) |
| DELETE | `/api/calendar/events/{event_id}` | Yes | Delete calendar event (Phase 7 P7-8) |
| GET | `/api/calendar/events/{event_id}` | Yes | Get calendar event (Phase 7 P7-8) |
| PUT | `/api/calendar/events/{event_id}` | Yes | Update calendar event (Phase 7 P7-8) |
| DELETE | `/api/calendar/events/{event_id}/exceptions` | Yes | Remove event exception (Phase 7 P7-8) |
| POST | `/api/calendar/events/{event_id}/exceptions` | Yes | Skip one occurrence of a recurring event (adds an exdate). (Phase 7 P7-8) |
| GET | `/api/calendar/export.ics` | Yes | Export calendar (Phase 7 P7-8) |
| POST | `/api/calendar/import` | Yes | Import .ics text (JSON ``{ics_text}`` or a raw text/calendar body). (Phase 7 P7-8) |
| POST | `/api/calendar/reminders/run` | Yes | Fire the caller's due reminders now (the loop does this minutely). (Phase 7 P7-8) |
| GET | `/api/calendar/subscriptions` | Yes | List subscriptions (Phase 7 P7-8) |
| POST | `/api/calendar/subscriptions` | Yes | Create subscription (Phase 7 P7-8) |
| DELETE | `/api/calendar/subscriptions/{sub_id}` | Yes | Delete subscription (Phase 7 P7-8) |
| POST | `/api/calendar/subscriptions/{sub_id}/sync` | Yes | Sync one subscription (Phase 7 P7-8) |
| POST | `/api/chat/temporary/stream` | Yes | Stream one temporary-chat reply, persisting nothing (P7-1). |
| POST | `/api/chats/import/preview` | Yes | Count what an import file holds, without writing anything (P7-1). |
| GET | `/api/chats/{chat_id}/background-turns` | Yes | List background turns (Phase 7 P7-13) |
| POST | `/api/chats/{chat_id}/background-turns` | Yes | Start (or queue behind the running turn) a detached reply. (Phase 7 P7-13) |
| POST | `/api/chats/{chat_id}/compact` | Yes | Compact chat (Phase 7 P7-13) |
| GET | `/api/chats/{chat_id}/context` | Yes | Chat context (Phase 7 P7-13) |
| POST | `/api/chats/{chat_id}/follow-up-suggestions` | Yes | Follow up suggestions (Phase 7 P7-13) |
| GET | `/api/chats/{chat_id}/tree` | Yes | Chat tree (Phase 7 P7-13) |
| POST | `/api/context-efficiency/cache/invalidate` | Yes | Context efficiency cache invalidate (Phase 7 P7-7) |
| POST | `/api/context-efficiency/preview` | Yes | Context efficiency preview (Phase 7 P7-7) |
| GET | `/api/context-efficiency/raw/{raw_id}` | Yes | The retained original behind a ``[sangam:raw id=…]`` marker. (Phase 7 P7-7) |
| GET | `/api/context-efficiency/stats` | Yes | Context efficiency stats (Phase 7 P7-7) |
| POST | `/api/devices/pairing/request` | **No** (public/token-gated) | Request pairing (Phase 7 P7-2b) |
| POST | `/api/distribution/annotations` | Yes | Thumbs + correction on one assistant reply (feeds the eval loop). (Phase 7 P7-14) |
| GET | `/api/distribution/embeds` | Yes | List embeds (Phase 7 P7-14) |
| POST | `/api/distribution/embeds` | Yes | Create embed (Phase 7 P7-14) |
| DELETE | `/api/distribution/embeds/{widget_id}` | Yes | Revoke embed (Phase 7 P7-14) |
| PUT | `/api/distribution/embeds/{widget_id}` | Yes | Update embed (Phase 7 P7-14) |
| GET | `/api/distribution/overview` | Yes | Sharing section one-call overview: published pages, widgets, tokens (prefix+scopes only), dropdown id+title rows (Round S RS-D) |
| GET | `/api/distribution/publish-sources` | Yes | Publish picker search/load-more over all owner artifacts+notes, exact totals (Round Y RY-B) |
| GET | `/api/distribution/eval-loop/datasets` | Yes | List datasets (Phase 7 P7-14) |
| POST | `/api/distribution/eval-loop/datasets` | Yes | Collect thumbs/corrections into an (unapproved) eval dataset. (Phase 7 P7-14) |
| DELETE | `/api/distribution/eval-loop/datasets/{dataset_id}` | Yes | Delete dataset (Phase 7 P7-14) |
| GET | `/api/distribution/eval-loop/datasets/{dataset_id}` | Yes | Get dataset (Phase 7 P7-14) |
| POST | `/api/distribution/eval-loop/datasets/{dataset_id}/approve` | Yes | Approve dataset (Phase 7 P7-14) |
| PATCH | `/api/distribution/eval-loop/datasets/{dataset_id}/cases/{case_id}` | Yes | Patch case (Phase 7 P7-14) |
| GET | `/api/distribution/eval-loop/datasets/{dataset_id}/results` | Yes | Dataset results (Phase 7 P7-14) |
| POST | `/api/distribution/eval-loop/datasets/{dataset_id}/run` | Yes | Run an APPROVED dataset against models; deterministic scoring. (Phase 7 P7-14) |
| POST | `/api/distribution/packages/export` | Yes | Export package (Phase 7 P7-14) |
| POST | `/api/distribution/packages/import` | Yes | Import package (Phase 7 P7-14) |
| GET | `/api/distribution/pages` | Yes | List pages (Phase 7 P7-14) |
| POST | `/api/distribution/pages` | Yes | Publish page (Phase 7 P7-14) |
| DELETE | `/api/distribution/pages/{page_id}` | Yes | Revoke page (Phase 7 P7-14) |
| POST | `/api/distribution/pages/{page_id}/republish` | Yes | Fresh snapshot + fresh token (the old link dies immediately). (Phase 7 P7-14) |
| GET | `/api/email/accounts` | Yes | List email accounts (Phase 7 P7-9) |
| POST | `/api/email/accounts` | Yes | Create email account (Phase 7 P7-9) |
| DELETE | `/api/email/accounts/{account_id}` | Yes | Delete email account (Phase 7 P7-9) |
| PUT | `/api/email/accounts/{account_id}` | Yes | Update email account (Phase 7 P7-9) |
| POST | `/api/email/accounts/{account_id}/sync` | Yes | Sync email account (Phase 7 P7-9) |
| POST | `/api/email/accounts/{account_id}/test` | Yes | Test email account (Phase 7 P7-9) |
| GET | `/api/email/drafts` | Yes | List email drafts; `q=` searches subject/body/recipients (Phase 7 P7-9, P14-CAPABILITY) |
| POST | `/api/email/drafts` | Yes | Create email draft (Phase 7 P7-9) |
| GET | `/api/email/drafts/{draft_id}` | Yes | Read one email draft |
| DELETE | `/api/email/drafts/{draft_id}` | Yes | Delete email draft (Phase 7 P7-9) |
| PUT | `/api/email/drafts/{draft_id}` | Yes | Update email draft (Phase 7 P7-9) |
| POST | `/api/email/drafts/{draft_id}/duplicate` | Yes | Copy a draft to reuse it; copy is a fresh draft, never sent, threading dropped (P13-CAPABILITY) |
| POST | `/api/email/drafts/{draft_id}/send` | Yes | Explicit user send. Requires confirm=true (UI confirm dialog). (Phase 7 P7-9) |
| GET | `/api/email/folders` | Yes | List email folders (Phase 7 P7-9) |
| GET | `/api/email/messages` | Yes | List email messages (Phase 7 P7-9) |
| GET | `/api/email/messages/{message_id}` | Yes | Get email message (Phase 7 P7-9) |
| GET | `/api/email/messages/{message_id}/attachments/{attachment_id}` | Yes | Download email attachment (Phase 7 P7-9) |
| POST | `/api/email/messages/{message_id}/flags` | Yes | Local seen/flagged state (not pushed back to IMAP in this batch). (Phase 7 P7-9) |
| POST | `/api/email/messages/{message_id}/reply-draft` | Yes | Reply draft (optionally AI-written). NEVER sends. (Phase 7 P7-9) |
| POST | `/api/email/messages/{message_id}/triage` | Yes | Triage email message (Phase 7 P7-9) |
| POST | `/api/email/triage` | Yes | Triage email bulk (Phase 7 P7-9) |
| PUT | `/api/gateway/aliases` | Yes | Gateway put aliases (Phase 7 P7-4) |
| GET | `/api/gateway/info` | Yes | What Settings → Security → Your Sangam key renders. (Phase 7 P7-4) |
| GET | `/api/group-chats` | Yes | List groups (Phase 7 P7-17) |
| POST | `/api/group-chats` | Yes | Create group (Phase 7 P7-17) |
| DELETE | `/api/group-chats/{group_id}` | Yes | Delete group (Phase 7 P7-17) |
| GET | `/api/group-chats/{group_id}` | Yes | Get group (Phase 7 P7-17) |
| PATCH | `/api/group-chats/{group_id}` | Yes | Patch group (Phase 7 P7-17) |
| POST | `/api/group-chats/{group_id}/messages/{message_id}/redo` | Yes | Redo one speaker's reply; the old text stays in its versions. (Phase 7 P7-17) |
| POST | `/api/group-chats/{group_id}/turn` | Yes | Send one user message; participants reply in speaking order. (Phase 7 P7-17) |
| POST | `/api/models/hf/download` | Yes | Hf download (Phase 7 P7-16) |
| GET | `/api/models/hf/downloads/{job_id}` | Yes | Hf download status (Phase 7 P7-16) |
| POST | `/api/models/hf/downloads/{job_id}/cancel` | Yes | Hf download cancel (Phase 7 P7-16) |
| POST | `/api/models/hf/inspect` | Yes | Hf inspect (Phase 7 P7-16) |
| GET | `/api/models/llama-cpp/logs` | Yes | Llama cpp logs (Phase 7 P7-16) |
| POST | `/api/models/llama-cpp/start` | Yes | Llama cpp start (Phase 7 P7-16) |
| GET | `/api/models/llama-cpp/status` | Yes | Llama cpp status (Phase 7 P7-16) |
| POST | `/api/models/llama-cpp/stop` | Yes | Llama cpp stop (Phase 7 P7-16) |
| GET | `/api/models/local-files` | Yes | GGUF files Sangam downloaded (LOCAL_MODELS_DIR), with fit marks. (Phase 7 P7-16) |
| POST | `/api/notebooks/{nb_id}/notes/{note_id}/rewrite` | Yes | AI-rewrite a note (or an exact selection of it) — P7-11. |
| GET | `/api/notes` | Yes | The caller's notes across every notebook (P7-11 attach picker); `q=` title/content (wildcards literal), `offset` + `total`/`has_more` (P15-CAPABILITY). |
| GET | `/api/notify` | Yes | The caller's externally-posted notifications, newest first. (Phase 7 P7-17) |
| POST | `/api/notify` | Yes | Post one notification into the caller's inbox. (Phase 7 P7-17) |
| GET | `/api/opensearch.xml` | **No** (public/token-gated) | Opensearch description (Phase 7 P7-17) |
| GET | `/api/opensearch-suggest` | Session cookie if present | Browser search suggestions from caller chat titles only; anonymous empty (Phase 8 P8-BIG-1) |
| GET | `/api/podcasts` | Yes | List podcasts (Phase 7 P7-17) |
| POST | `/api/podcasts` | Yes | Create podcast (Phase 7 P7-17) |
| GET | `/api/podcasts/profiles` | Yes | Podcast profiles (Phase 7 P7-17) |
| DELETE | `/api/podcasts/{episode_id}` | Yes | Delete podcast (Phase 7 P7-17) |
| GET | `/api/podcasts/{episode_id}` | Yes | Get podcast (Phase 7 P7-17) |
| PATCH | `/api/podcasts/{episode_id}` | Yes | Patch podcast (Phase 7 P7-17) |
| POST | `/api/podcasts/{episode_id}/lines/{index}/audio` | Yes | Render one script line (per-speaker voice check / redo lane). (Phase 7 P7-17) |
| POST | `/api/podcasts/{episode_id}/render` | Yes | Render the whole episode to one audio file via the TTS lane. (Phase 7 P7-17) |
| POST | `/api/podcasts/{episode_id}/script/generate` | Yes | Generate podcast script (Phase 7 P7-17) |
| POST | `/api/prompts/render` | Yes | Render ``{{variables}}`` in an ad-hoc body (templates, preview). (Phase 7 P7-11) |
| GET | `/api/public/embed.js` | **No** (public/token-gated) | Embed script (Phase 7 P7-14) |
| POST | `/api/public/embed/{widget_id}/chat` | **No** (public/token-gated) | Embed chat (Phase 7 P7-14) |
| GET | `/api/public/page` | **No** (public/token-gated) | Public page shell (Phase 7 P7-14) |
| POST | `/api/public/page` | **No** (public/token-gated) | Public page content (Phase 7 P7-14) |
| POST | `/api/routing/auto` | Yes | Preview what an auto/combo/alias model would pick right now (Phase 7 P7-6) |
| GET | `/api/routing/quota` | Yes | Live provider-reported quota per linked provider (P7-6). |
| POST | `/api/routing/quota/refresh` | Yes | Routing quota refresh (Phase 7 P7-6) |
| GET | `/api/search` | Yes | Focused search route (Phase 7 P7-17) |
| GET | `/api/search/focus-presets` | Yes | Search focus presets (Phase 7 P7-17) |
| GET | `/api/security/api-tokens` | Yes | List api tokens (Phase 7 P7-2) |
| POST | `/api/security/api-tokens` | Yes | Create api token (Phase 7 P7-2) |
| DELETE | `/api/security/api-tokens/{token_id}` | Yes | Revoke api token (Phase 7 P7-2) |
| GET | `/api/security/totp` | Yes | Totp status (Phase 7 P7-2) |
| POST | `/api/security/totp/disable` | Yes | Totp disable (Phase 7 P7-2) |
| POST | `/api/security/totp/enroll` | Yes | Totp enroll (Phase 7 P7-2) |
| POST | `/api/security/totp/verify` | Yes | Totp verify (Phase 7 P7-2) |
| POST | `/api/settings/providers/{provider_id}/keys` | Yes | Add another key to the caller's pool for a provider (P7-5). |
| DELETE | `/api/settings/providers/{provider_id}/keys/{key_id}` | Yes | Remove one pool key (siblings keep serving). (Phase 7 P7-5) |
| PATCH | `/api/settings/providers/{provider_id}/keys/{key_id}` | Yes | Edit one pool key: label/priority/enabled, replace its secret (Phase 7 P7-5) |
| POST | `/api/settings/providers/{provider_id}/keys/{key_id}/reenable` | Yes | Manually re-enable a terminal/cooled/model-locked key (P7-5). |
| GET | `/api/tools/openapi/servers` | Yes | List servers (Phase 7 P7-12) |
| POST | `/api/tools/openapi/preview` | Yes | Preview OpenAPI import: host, operations, effect tiers, signed token (SB-07) |
| POST | `/api/tools/openapi/servers` | Yes | Import server, default-off, host-confirmed (Phase 7 P7-12, SB-07) |
| DELETE | `/api/tools/openapi/servers/{server_id}` | Yes | Delete server (Phase 7 P7-12) |
| PATCH | `/api/tools/openapi/servers/{server_id}` | Yes | Patch server (Phase 7 P7-12) |
| POST | `/api/tools/openapi/servers/{server_id}/call` | Yes | Call server operation (Phase 7 P7-12) |
| PATCH | `/api/tools/openapi/servers/{server_id}/operations/{operation_id}` | Yes | Patch operation (Phase 7 P7-12) |
| POST | `/api/tools/openapi/servers/{server_id}/test` | Yes | Test server (Phase 7 P7-12) |
| GET | `/api/tools/programmatic/catalog` | Yes | Programmatic catalog (Phase 7 P7-12) |
| POST | `/api/tools/programmatic/run` | Yes | Programmatic run (Phase 7 P7-12) |
| GET | `/api/tools/search` | Yes | Deferred tool search (Phase 7 P7-13) |
| GET | `/api/workflows/catalog` | Yes | Typed node catalogue (47 entries: 46 builder steps + Subgraph, each with plain-language search keywords) the grouped, searchable canvas palette/forms render from. (Phase 7 P7-15, Phase 11 P11-PALETTE) |
| PUT | `/api/workflows/external/config` | Yes | Save (or clear, with an empty URL) the caller's graph server. (Phase 7 P7-15) |
| GET | `/api/workflows/external/jobs/{prompt_id}` | Yes | Poll one queued prompt on the caller's graph server. (Phase 7 P7-15) |
| GET | `/api/workflows/external/status` | Yes | Honest state of the user-run graph-server lane. (Phase 7 P7-15) |
| POST | `/api/workflows/external/submit` | Yes | Queue a prompt graph on the caller's own graph server. (Phase 7 P7-15) |
| POST | `/api/workflows/external/test` | Yes | Probe a candidate graph-server URL without saving it. (Phase 7 P7-15) |
| POST | `/api/workflows/playground/step` | Yes | Step a (possibly unsaved) graph by N nodes; persists nothing. (Phase 7 P7-15) |
| GET | `/api/workflows/templates` | Yes | Starter templates gallery (definitions, not yet saved). (Phase 7 P7-15) |
| POST | `/api/workflows/templates/{template_id}/instantiate` | Yes | Create a real workflow from a gallery template. (Phase 7 P7-15) |
| POST | `/api/workflows/{workflow_id}/runs/{run_id}/rerun-plan` | Yes | Rerun plan (Phase 7 P7-15) |
| POST | `/api/workflows/test-node` | Yes | Test one automation step with pin/mock data (Phase 9 P9-AUTO) |
| POST | `/api/workflows/ai-assist` | Yes | AI drafts/edits/explains an automation; saved only on explicit user action, never auto-activated (Phase 9 P9-AUTO) |
| POST | `/api/auth/change-password` | Yes | Change password; revokes other sessions (Phase 7 P7-11b) |
| POST | `/api/auth/delete-account` | Yes | Delete own account + owned data; password + typed username, owner-session only (defect 13) |
| POST | `/api/chats/{chat_id}/auto-title-tags` | Yes | System-model title/tags, heuristic fallback; custom titles kept without force (Phase 7 P7-11b) |
| POST | `/api/composer/complete` | Yes | Ghost completion, opt-in gated server-side (Phase 7 P7-11b) |
| GET | `/api/user/profile` | Yes | Display name/bio/avatar profile (Phase 7 P7-11b) |
| PUT | `/api/user/profile` | Yes | Update profile (Phase 7 P7-11b) |
| GET | `/api/knowledge/retrieval-tuning` | Yes | Retrieval tuning settings (Phase 7 P7-11b) |
| POST | `/api/knowledge/retrieval-preview` | Yes | Score sample docs with tuning values (Phase 7 P7-11b) |
| GET | `/api/ledgers/proof/message/{message_id}` | Yes | Proof ledger for one answer (Phase 7 P7-18) |
| GET | `/api/ledgers/proof/message/{message_id}/export` | Yes | Audit bundle export JSON/Markdown with integrity hash (Phase 7 P7-18) |
| GET | `/api/ledgers/proof/run/{run_id}` | Yes | Proof ledger for one run (Phase 7 P7-18) |
| GET | `/api/ledgers/egress/catalogue` | Yes | All network uses: trigger/what leaves/to whom/control (Phase 7 P7-18) |
| GET | `/api/ledgers/egress/events` | Yes | Recent egress events, metadata only (Phase 7 P7-18) |
| GET | `/api/ledgers/egress/summary` | Yes | Egress summary by destination/locality (Phase 7 P7-18) |
| POST | `/api/ledgers/egress/preflight` | Yes | What would leave, to whom, before a run (Phase 7 P7-18) |
| GET | `/api/ledgers/abstention/decisions` | Yes | Recorded abstention decisions (Phase 7 P7-18) |
| GET | `/api/ledgers/abstention/calibration` | Yes | Calibration from user verdicts; honest-empty (Phase 7 P7-18) |
| POST | `/api/ledgers/abstention/{decision_id}/verdict` | Yes | Judge one decision (Phase 7 P7-18) |
| POST | `/api/ledgers/abstention/check` | Yes | Gate-check preview (Phase 7 P7-18) |
| GET | `/api/ledgers/improvement/proposals` | Yes | Self-improvement proposals (Phase 7 P7-18) |
| POST | `/api/ledgers/improvement/mine` | Yes | Mine judged decisions for threshold proposals (Phase 7 P7-18) |
| POST | `/api/ledgers/improvement/proposals` | Yes | Manual threshold proposal (Phase 7 P7-18) |
| POST | `/api/ledgers/improvement/proposals/{proposal_id}/approve` | Yes | Approve proposal (Phase 7 P7-18) |
| POST | `/api/ledgers/improvement/proposals/{proposal_id}/reject` | Yes | Reject proposal (Phase 7 P7-18) |
| POST | `/api/ledgers/improvement/proposals/{proposal_id}/apply` | Yes | Apply approved proposal if pinned eval passes (Phase 7 P7-18) |
| POST | `/api/ledgers/improvement/proposals/{proposal_id}/rollback` | Yes | Roll back applied proposal (Phase 7 P7-18) |

| GET | `/api/knowledge/retrieval-tuning` | Yes | Resolved retrieval tuning values (Phase 7 P7-11b) |
| POST | `/api/knowledge/retrieval-preview` | Yes | Preview retrieval with candidate tuning (Phase 7 P7-11b) |
| GET | `/api/ledgers/abstention/calibration` | Yes | Calibrated abstention calibration summary (Phase 7 P7-18) |
| GET | `/api/ledgers/abstention/decisions` | Yes | Abstention decision records (Phase 7 P7-18) |
| POST | `/api/ledgers/abstention/check` | Yes | Check a calibrated abstention decision (Phase 7 P7-18) |
| POST | `/api/ledgers/abstention/{decision_id}/verdict` | Yes | Record a verdict on an abstention decision (Phase 7 P7-18) |
| GET | `/api/ledgers/egress/catalogue` | Yes | Egress catalogue of data-leaving paths (Phase 7 P7-18) |
| GET | `/api/ledgers/egress/events` | Yes | Egress ledger events (Phase 7 P7-18) |
| GET | `/api/ledgers/egress/summary` | Yes | Egress ledger summary (Phase 7 P7-18) |
| POST | `/api/ledgers/egress/preflight` | Yes | Egress preflight warnings for a planned send (Phase 7 P7-18) |
| GET | `/api/ledgers/improvement/proposals` | Yes | Self-improvement proposals (Phase 7 P7-18) |
| POST | `/api/ledgers/improvement/mine` | Yes | Mine improvement proposals from records (Phase 7 P7-18) |
| POST | `/api/ledgers/improvement/proposals` | Yes | Create an improvement proposal (Phase 7 P7-18) |
| POST | `/api/ledgers/improvement/proposals/{proposal_id}/apply` | Yes | Apply an approved improvement proposal (Phase 7 P7-18) |
| POST | `/api/ledgers/improvement/proposals/{proposal_id}/approve` | Yes | Approve an improvement proposal (Phase 7 P7-18) |
| POST | `/api/ledgers/improvement/proposals/{proposal_id}/reject` | Yes | Reject an improvement proposal (Phase 7 P7-18) |
| POST | `/api/ledgers/improvement/proposals/{proposal_id}/rollback` | Yes | Roll back an applied improvement proposal (Phase 7 P7-18) |
| GET | `/api/ledgers/proof/message/{message_id}` | Yes | Proof ledger for one message (Phase 7 P7-18) |
| GET | `/api/ledgers/proof/message/{message_id}/export` | Yes | Export a message proof ledger (Phase 7 P7-18) |
| GET | `/api/ledgers/proof/run/{run_id}` | Yes | Proof ledger for one run (Phase 7 P7-18) |
| GET | `/api/user/profile` | Yes | Display name / bio / avatar + username (Phase 7 P7-11b) |
| PUT | `/api/user/profile` | Yes | Update profile, settings-backed (Phase 7 P7-11b) |
| GET | `/api/user/personalization` | Yes | Personalization settings: variables, labels, folder defaults, task templates, custom CSS, language/location (Phase 8 P8-PREF-1) |
| PUT | `/api/user/personalization` | Yes | Update personalization; custom CSS sanitized with removals named (Phase 8 P8-PREF-1) |
| POST | `/api/user/personalization/preview` | Yes | Preview variable substitution and missing names (Phase 8 P8-PREF-1) |
| GET | `/api/user/data-export` | Yes | Owner-scoped my-data JSON export with secret-like settings scrubbed (Phase 8 P8-PREF-1) |
| POST | `/api/user/data-import` | Yes | Allowlisted my-data import with skipped keys reported (Phase 8 P8-PREF-1) |
| POST | `/api/user/profile/avatar` | Yes | Upload validated avatar photo, owner-only (Phase 8 P8-CHAT-1) |
| GET | `/api/user/profile/avatar` | Yes | Serve caller avatar photo (Phase 8 P8-CHAT-1) |
| DELETE | `/api/user/profile/avatar` | Yes | Remove caller avatar photo (Phase 8 P8-CHAT-1) |
| POST | `/api/auth/change-password` | Yes | Change the signed-in account password (Phase 7) |
| POST | `/api/chats/{chat_id}/auto-title-tags` | Yes | System-model title + tags with heuristic fallback (Phase 7 P7-11b) |
| POST | `/api/composer/complete` | Yes | Ghost Tab completion, model or heuristic (Phase 7 P7-11b) |

### 13.3 Database schema

192 tables on 2026-12-29. Regenerate with
`python scripts/count_docs_numbers.py --arch-13-3`.

| Table | Defined in |
| --- | --- |
| `abstention_decisions` | `mainfiles/backend/ledger_models.py` |
| `account_budgets` | `mainfiles/backend/budget_models.py` |
| `agent_approvals` | `mainfiles/backend/agent_approval_models.py` |
| `agent_runs` | `mainfiles/backend/models.py` |
| `analytics_events` | `mainfiles/backend/models.py` |
| `annotation_eval_cases` | `mainfiles/backend/distribution_models.py` |
| `annotation_eval_datasets` | `mainfiles/backend/distribution_models.py` |
| `annotation_eval_results` | `mainfiles/backend/distribution_models.py` |
| `approach_reuses` | `mainfiles/backend/run_memory_models.py` |
| `arena_results` | `mainfiles/backend/models.py` |
| `artifact_kv_entries` | `mainfiles/backend/models.py` |
| `artifact_versions` | `mainfiles/backend/models.py` |
| `artifacts` | `mainfiles/backend/models.py` |
| `auth_sessions` | `mainfiles/backend/models.py` |
| `automation_integrations` | `mainfiles/backend/automation_integration_models.py` |
| `automation_runs` | `mainfiles/backend/models.py` |
| `automations` | `mainfiles/backend/models.py` |
| `background_turns` | `mainfiles/backend/models.py` |
| `backup_runs` | `mainfiles/backend/backup_models.py` |
| `blind_preferences` | `mainfiles/backend/models.py` |
| `briefing_deliveries` | `mainfiles/backend/models.py` |
| `budget_reservations` | `mainfiles/backend/run_guardrail_models.py` |
| `caldav_accounts` | `mainfiles/backend/caldav_models.py` |
| `caldav_links` | `mainfiles/backend/caldav_models.py` |
| `calendar_events` | `mainfiles/backend/calendar_models.py` |
| `calendar_subscriptions` | `mainfiles/backend/calendar_models.py` |
| `chat_generated_media` | `mainfiles/backend/models.py` |
| `chat_generated_media_ownership` | `mainfiles/backend/models.py` |
| `chat_media_references` | `mainfiles/backend/models.py` |
| `chat_message_shares` | `mainfiles/backend/models.py` |
| `chat_reply_failures` | `mainfiles/backend/models.py` |
| `chat_reply_origins` | `mainfiles/backend/models.py` |
| `chat_shares` | `mainfiles/backend/models.py` |
| `chat_turn_failures` | `mainfiles/backend/models.py` |
| `chats` | `mainfiles/backend/models.py` |
| `computer_control_audit` | `mainfiles/backend/computer_control_models.py` |
| `computer_control_pending` | `mainfiles/backend/computer_control_models.py` |
| `computer_control_state` | `mainfiles/backend/computer_control_models.py` |
| `crawl_jobs` | `mainfiles/backend/crawl_models.py` |
| `crawl_pages` | `mainfiles/backend/crawl_models.py` |
| `crawl_resume_states` | `mainfiles/backend/crawl_models.py` |
| `crew_runs` | `mainfiles/backend/crew_models.py` |
| `custom_agent_diary_entries` | `mainfiles/backend/models.py` |
| `custom_agent_knowledge_sources` | `mainfiles/backend/models.py` |
| `custom_agent_versions` | `mainfiles/backend/models.py` |
| `custom_agents` | `mainfiles/backend/models.py` |
| `data_analysis_datasets` | `mainfiles/backend/models.py` |
| `data_analysis_runs` | `mainfiles/backend/models.py` |
| `decision_records` | `mainfiles/backend/typed_decision_models.py` |
| `design_projects` | `mainfiles/backend/models.py` |
| `diagram_brands` | `mainfiles/backend/diagram_models.py` |
| `durable_conversations` | `mainfiles/backend/durable_conversation_models.py` |
| `durable_tasks` | `mainfiles/backend/durable_task_models.py` |
| `egress_events` | `mainfiles/backend/ledger_models.py` |
| `email_accounts` | `mainfiles/backend/email_models.py` |
| `email_attachments` | `mainfiles/backend/email_models.py` |
| `email_drafts` | `mainfiles/backend/email_models.py` |
| `email_messages` | `mainfiles/backend/email_models.py` |
| `embed_usage` | `mainfiles/backend/distribution_models.py` |
| `embed_widgets` | `mainfiles/backend/distribution_models.py` |
| `embedding_consistency` | `mainfiles/backend/embedding_guard_models.py` |
| `engineering_pipelines` | `mainfiles/backend/engineering_models.py` |
| `engineering_stages` | `mainfiles/backend/engineering_models.py` |
| `eval_results` | `mainfiles/backend/models.py` |
| `eval_suite_cases` | `mainfiles/backend/eval_suite_models.py` |
| `eval_suite_gates` | `mainfiles/backend/eval_suite_models.py` |
| `eval_suite_proposals` | `mainfiles/backend/eval_suite_models.py` |
| `eval_suite_results` | `mainfiles/backend/eval_suite_models.py` |
| `eval_suite_runs` | `mainfiles/backend/eval_suite_models.py` |
| `eval_suites` | `mainfiles/backend/eval_suite_models.py` |
| `eval_tasks` | `mainfiles/backend/models.py` |
| `folder_grants` | `mainfiles/backend/folder_grant_models.py` |
| `goals` | `mainfiles/backend/goal_models.py` |
| `gotify_channels` | `mainfiles/backend/gotify_models.py` |
| `gotify_delivery_attempts` | `mainfiles/backend/gotify_models.py` |
| `group_conversations` | `mainfiles/backend/polish_models.py` |
| `group_messages` | `mainfiles/backend/polish_models.py` |
| `habit_checkins` | `mainfiles/backend/habit_models.py` |
| `habits` | `mainfiles/backend/habit_models.py` |
| `hook_approvals` | `mainfiles/backend/hook_models.py` |
| `hunt_brain_endpoints` | `mainfiles/backend/hunt_models.py` |
| `hunt_campaign_findings` | `mainfiles/backend/hunt_models.py` |
| `hunt_campaign_stages` | `mainfiles/backend/hunt_models.py` |
| `hunt_campaigns` | `mainfiles/backend/hunt_models.py` |
| `hunt_chains` | `mainfiles/backend/hunt_models.py` |
| `hunt_dry_run_plans` | `mainfiles/backend/hunt_models.py` |
| `hunt_learn_records` | `mainfiles/backend/hunt_models.py` |
| `improvement_proposals` | `mainfiles/backend/ledger_models.py` |
| `integration_post_attempts` | `mainfiles/backend/automation_integration_models.py` |
| `learner_progress` | `mainfiles/backend/learn/progress_models.py` |
| `ledger_state` | `mainfiles/backend/ledger_models.py` |
| `life_entries` | `mainfiles/backend/life_models.py` |
| `mcp_servers` | `mainfiles/backend/mcp_catalogue_models.py` |
| `media_jobs` | `mainfiles/backend/models.py` |
| `memory_entities` | `mainfiles/backend/memory/graph_models.py` |
| `memory_entity_aliases` | `mainfiles/backend/memory/graph_models.py` |
| `memory_entity_links` | `mainfiles/backend/memory/entity_models.py` |
| `memory_log` | `mainfiles/backend/memory/log_models.py` |
| `memory_relations` | `mainfiles/backend/memory/graph_models.py` |
| `memory_transcripts` | `mainfiles/backend/memory/transcript_models.py` |
| `messages` | `mainfiles/backend/models.py` |
| `model_benchmarks` | `mainfiles/backend/model_fit_models.py` |
| `model_skill_bindings` | `mainfiles/backend/models.py` |
| `night_items` | `mainfiles/backend/night_models.py` |
| `night_reports` | `mainfiles/backend/night_models.py` |
| `note_link_index` | `mainfiles/backend/note_graph_models.py` |
| `notebook_insights` | `mainfiles/backend/models.py` |
| `notebook_notes` | `mainfiles/backend/models.py` |
| `notebook_saved_transforms` | `mainfiles/backend/models.py` |
| `notebook_sources` | `mainfiles/backend/models.py` |
| `notebook_transforms` | `mainfiles/backend/models.py` |
| `notebooks` | `mainfiles/backend/models.py` |
| `notifications` | `mainfiles/backend/models.py` |
| `notify_channels` | `mainfiles/backend/notify_models.py` |
| `notify_delivery_attempts` | `mainfiles/backend/notify_models.py` |
| `observations` | `mainfiles/backend/memory/observation_models.py` |
| `openapi_tool_servers` | `mainfiles/backend/models.py` |
| `paired_devices` | `mainfiles/backend/lan_pairing.py` |
| `password_reset_tokens` | `mainfiles/backend/models.py` |
| `pbl_sessions` | `mainfiles/backend/learn/pbl_models.py` |
| `pending_pairings` | `mainfiles/backend/lan_pairing.py` |
| `personal_api_tokens` | `mainfiles/backend/account_security_models.py` |
| `phone_approval_tokens` | `mainfiles/backend/phone_approval_models.py` |
| `pipeline_chain_reviews` | `mainfiles/backend/spec_chain_models.py` |
| `pipeline_review_packages` | `mainfiles/backend/spec_chain_models.py` |
| `pipeline_task_runs` | `mainfiles/backend/spec_chain_models.py` |
| `podcast_episodes` | `mainfiles/backend/polish_models.py` |
| `project_documents` | `mainfiles/backend/models.py` |
| `project_files` | `mainfiles/backend/models.py` |
| `project_members` | `mainfiles/backend/models.py` |
| `project_notes` | `mainfiles/backend/models.py` |
| `project_plan_items` | `mainfiles/backend/models.py` |
| `project_saved_replies` | `mainfiles/backend/models.py` |
| `project_webpages` | `mainfiles/backend/models.py` |
| `projects` | `mainfiles/backend/models.py` |
| `prompt_versions` | `mainfiles/backend/models.py` |
| `provider_keys` | `mainfiles/backend/models.py` |
| `provider_model_lockouts` | `mainfiles/backend/models.py` |
| `provider_role_defaults` | `mainfiles/backend/models.py` |
| `published_pages` | `mainfiles/backend/distribution_models.py` |
| `quality_criteria` | `mainfiles/backend/quality_loop_models.py` |
| `quality_datasets` | `mainfiles/backend/quality_loop_models.py` |
| `quality_measurements` | `mainfiles/backend/quality_loop_models.py` |
| `quick_notes` | `mainfiles/backend/quick_note_models.py` |
| `research_jobs` | `mainfiles/backend/research/deep_research_models.py` |
| `research_run_ledger` | `mainfiles/backend/research/deep_research_models.py` |
| `run_annotations` | `mainfiles/backend/models.py` |
| `run_approaches` | `mainfiles/backend/run_memory_models.py` |
| `run_budgets` | `mainfiles/backend/run_guardrail_models.py` |
| `run_file_snapshots` | `mainfiles/backend/run_snapshot_models.py` |
| `run_idempotency_claims` | `mainfiles/backend/run_guardrail_models.py` |
| `run_resume_links` | `mainfiles/backend/run_guardrail_models.py` |
| `run_summaries` | `mainfiles/backend/run_memory_models.py` |
| `run_triggers` | `mainfiles/backend/run_guardrail_models.py` |
| `saved_chat_artifacts` | `mainfiles/backend/models.py` |
| `saved_chat_code` | `mainfiles/backend/models.py` |
| `saved_prompts` | `mainfiles/backend/models.py` |
| `security_allowlist_targets` | `mainfiles/backend/security_models.py` |
| `security_audit` | `mainfiles/backend/security_models.py` |
| `security_catalog_settings` | `mainfiles/backend/security_models.py` |
| `security_findings` | `mainfiles/backend/security_models.py` |
| `security_runs` | `mainfiles/backend/security_models.py` |
| `spec_chain_artifacts` | `mainfiles/backend/spec_chain_models.py` |
| `standing_answers` | `mainfiles/backend/memory/standing_models.py` |
| `tasks` | `mainfiles/backend/goal_models.py` |
| `team_agent_models` | `mainfiles/backend/team_mailbox_models.py` |
| `team_goal_artifacts` | `mainfiles/backend/team_pipeline_models.py` |
| `team_lookout_scans` | `mainfiles/backend/team_pipeline_models.py` |
| `team_messages` | `mainfiles/backend/team_mailbox_models.py` |
| `team_pipeline_runs` | `mainfiles/backend/team_pipeline_models.py` |
| `team_skill_proposals` | `mainfiles/backend/team_pipeline_models.py` |
| `team_tasks` | `mainfiles/backend/team_mailbox_models.py` |
| `team_verdicts` | `mainfiles/backend/team_pipeline_models.py` |
| `telemetry_configs` | `mainfiles/backend/telemetry_models.py` |
| `telling_events` | `mainfiles/backend/telling_models.py` |
| `tool_call_journal` | `mainfiles/backend/run_guardrail_models.py` |
| `tool_permissions` | `mainfiles/backend/models.py` |
| `totp_credentials` | `mainfiles/backend/account_security_models.py` |
| `totp_recovery_codes` | `mainfiles/backend/account_security_models.py` |
| `trained_models` | `mainfiles/backend/eval_depth_models.py` |
| `undo_journal` | `mainfiles/backend/undo_journal_models.py` |
| `uploaded_files` | `mainfiles/backend/models.py` |
| `usage_ledger` | `mainfiles/backend/budget_models.py` |
| `user_preferences` | `mainfiles/backend/models.py` |
| `users` | `mainfiles/backend/models.py` |
| `watched_files` | `mainfiles/backend/kb_sync_models.py` |
| `watched_folders` | `mainfiles/backend/kb_sync_models.py` |
| `workbench_runs` | `mainfiles/backend/models.py` |
| `workflow_run_events` | `mainfiles/backend/models.py` |
| `workflow_runs` | `mainfiles/backend/models.py` |
| `workflow_versions` | `mainfiles/backend/workflow_models.py` |
| `workflows` | `mainfiles/backend/models.py` |

<!-- 192 tables. Regenerate: python scripts/count_docs_numbers.py --arch-13-3 -->

### 13.4 Startup sequence

1. Launcher (`start.py` or the desktop shell) names the data
   home and starts the backend; a foreign process on the port is
   reported, never killed.
2. Backend resolves/reconciles the data home (§5.3), quarantining
   authority if the database was adopted or swapped (§5.4).
3. Migrations run to head; table metadata is complete before any
   lazy route loads (§3.2).
4. `/health` answers as soon as the app can serve; background
   workers and router warm-up start behind it (§3.5).
5. Frontend boots behind the watchdog (§4.1): welcome first, then
   login, then the workspace. A newer served frontend than the
   cached one triggers the reload banner, never a silent mix.

### 13.5 Ports

| Port | Service | Modes |
|---|---|---|
| 5500 | Frontend static server | Browser mode |
| 8001 | Backend API; also serves the frontend same-origin | All modes (LAN address too, only while phone linking is on) |

---

*History behind links, as promised: programme state in
[docs/planning/CURRENT_STATE.md](docs/planning/CURRENT_STATE.md),
changes in [CHANGELOG.md](CHANGELOG.md), handover in
[docs/planning/HANDOVER.md](docs/planning/HANDOVER.md), security
in [SECURITY.md](SECURITY.md).*
