"""lazy_routes.py — deferred registration for cold route modules (P27-PERF).

Cold start is breadth-bound: importing ``backend.main`` registers
1,346 routes, and route registration + pydantic model construction
inside those modules is the largest single slice. The only real
lever recorded since Phase 21 is lazy-route architecture. P27-PERF
landed a bounded, measured slice of it (30 route modules, 271
routes); P28-PERF extends the same mechanism to 53 modules (584
routes); P29-PERF extends it to 72 modules (789 routes), adding
modules whose handler names ``backend.api`` re-exports — those
names now resolve through a module-level ``__getattr__`` in
``backend.api`` that loads the owning module on first attribute
access, so the facade surface is unchanged while import stays
lazy. P30-PERF extends it to 77 modules (855 routes; the P29
late design-guide batch had already taken the lazy total to
791 before this slice). Q3-PERF extends it to 79 modules (916
routes; notebooks + agents, whose eager reasons were single
helpers now in light modules). P31-PERF extends it to 84 modules
(1,037 routes; the five public-route modules distribution,
polish, deferred, run-guardrails and workflows — Q3's agents
precedent showed a public route is served identically when its
prefix is covered, because the middleware loads the module before
routing regardless of auth; each public path here is
prefix-covered and pinned). P32-PERF extends it to 90 modules
(1,132 routes; chat-share, gotify, knowledge, devices, artifacts
and skills_v2 — their recorded eager reasons were re-checked:
chat_share's literal ``/chats/shared`` is on the public router,
which main mounts BEFORE the shared router, so eager
``GET /chats/{chat_id}`` never sees it in either registration
order; artifacts' eager helper importers now use the light
``backend.artifact_staging`` module; devices/knowledge/gotify
tables live in domain modules backend.api now eager-imports;
skills_v2 registers on the skills router, which the same
middleware + OpenAPI hook cover). P33-PERF extends it to 94 modules
(1,169 routes; preferences, files, gateway_v1 and agent_mcp — the
recorded eager reasons were re-checked: preferences serves no
startup profile fetch (settings sections, ghost completion and
auto-title only), files' one eager helper now lives in the light
``backend.file_preview``, and gateway_v1/agent_mcp mount on router
objects that now live in the light ``backend.protocol_routers``,
so main mounts them at startup while the handlers register on
first protocol request; budgets tables are eager-imported by
backend.api). P34-PERF extends it to 98 modules (1,220 routes;
fit + models and run_memory + runs — the recorded eager reasons
were re-checked: fit/run_memory literals were shadow-bound only
while their parameterised siblings stayed eager, so each pair
now moves together and the sibling imports the literal module
first, making registration order dependency-driven on every
load path — lazy prefix, backend.api.__getattr__, or direct
import; their table domains are eager-imported by backend.api).
P35-PERF extends it to 100 modules (1,267 routes; projects and
providers — projects' eager reason was the helper web eager
chats/chat_stream import, now in the light
``backend.project_access`` (Q3/P32/P33 precedent), and no startup
caller fetches /projects (sidebar filter dialog, hub and settings
sections fetch on demand); providers had no eager helper importer
at all — its public /health is not the launcher readiness probe
(that is the app-level /health in backend.main, registered before
the included routers), and /settings/providers, /providers,
/version and /about are settings/setup/on-demand fetches the
background preload covers). P36-PERF extends it to 102 modules
(1,281 routes; media and media_jobs — media's eager reason was the
helper web eager chats/chat_stream/transcript/chat_media/
motion_explainer import, now in the light ``backend.media_store``
(Q3/P32/P33/P35 precedent), and media_jobs' was the single
``_execute_media_job`` import in eager ``tools.builtin``, now a
call-time import in the motion tool handler; no startup caller
fetches /media-jobs, /media-gen or /media-edit (Create/media tabs
on demand), and /media/{id} is fetched when a chat with stored
images opens, which the background preload covers).
All lazy modules' paths live under
prefixes nothing at first paint needs and run no top-level side
effects beyond route registration; agents owns one public
(link-shared card) route, served identically because the
middleware loads the module before routing regardless of auth. They are imported on first
request to their prefix instead of at startup. Prefixes may carry
a ``*`` segment matching exactly one path segment, for routes
under a parameterised parent (``/projects/{id}/specs``).

Safety properties, each pinned by ``tests/test_p27_perf_stress.py``
and ``tests/test_p28_perf_stress.py``:

- First-hit equivalence: the middleware imports the module before
  routing, so the request is served by the real handler (auth
  dependencies included), on both the ``/api`` and ``/api/v1``
  mounts. Late registration appends to the shared router; a
  first-match simulation over every route's concrete path proves
  no lazy route is shadowed by an eager one and no eager route
  loses to a lazy one that used to register earlier.
- OpenAPI identity: generating the schema force-loads every lazy
  module first, so the document contains every path/operation/
  schema. Canonical (sorted-key) JSON is byte-identical to the
  eager document; raw key order differs only in that lazy paths
  sort after eager ones.
- Tables: some lazy route modules pull in domain modules
  defining tables nothing else imports at startup. Table
  registration is not route registration, so ``backend.api``
  eager-imports those domain modules and ``Base.metadata``
  holds all 182 tables at import; any ``create_all`` (init_db,
  reset_db, test fixtures) is safe before a lazy route loads.
  Pinned in tests.
- First-click cost: loading a module after FastAPI's included
  routers have materialised makes the next request re-materialise
  them (~0.2-0.45 s CPU measured per first hit), so lifespan
  preloads every lazy module in the existing background warm
  thread and re-warms (``SANGAM_LAZY_PRELOAD=0`` for pure
  on-demand). The saving is therefore startup-to-ready time;
  total registration CPU is unchanged and is not claimed saved.
- Failure honesty: if a lazy module fails to import, the error
  propagates as a server error on that request — never a silent
  404 pretending the route does not exist.
- Kill switch: ``SANGAM_LAZY_ROUTES=0`` restores fully eager
  registration in the original import order (the A/B toggle used
  for the measurements in the batch record).

The import runs in a threadpool so the first hit to a prefix does
not block the event loop for other requests; a per-module lock
serialises concurrent first hits to the same module so each module
imports exactly once, without queueing behind unrelated imports.
"""

from __future__ import annotations

import importlib
import logging
import os
import re
import threading
from typing import Any

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import Response

logger = logging.getLogger(__name__)

# (module, path prefixes without the /api mount). A prefix matches
# the segment itself or anything under it. Two-segment prefixes are
# used where the first segment is shared with eager core routes
# (/agent, /memory, /writing, /library) so ordinary traffic to
# those areas never pays for a module it does not use. A ``*``
# segment (P28-PERF) matches exactly one path segment, for routes
# under a parameterised parent (``/projects/{id}/specs``) where a
# literal prefix would either miss the route or load the module on
# core traffic to the parent collection.
LAZY_ROUTE_MODULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("diagrams_routes", ("diagrams",)),
    ("posters_routes", ("posters",)),
    ("figures_routes", ("figures",)),
    ("permissions_routes", ("permissions",)),
    ("durable_tasks_routes", ("durable-tasks",)),
    ("automation_integrations_routes", ("automation-integrations",)),
    ("redteam_routes", ("redteam",)),
    ("security_review_routes", ("security-review",)),
    ("hunt_campaign_routes", ("hunt-campaigns", "memory/recall-with-mode")),
    ("motion_routes", ("motion",)),
    ("devqa_routes", ("devqa",)),
    ("eval_routes", ("evals",)),
    ("eval_suites_routes", ("eval-suites",)),
    ("eval_depth_routes", ("eval-depth", "eval-suites")),
    ("quality_loop_routes", ("quality-loop",)),
    ("output_validation_routes", ("output",)),
    ("typed_decisions_routes", ("decisions",)),
    ("ledger_routes", ("ledgers",)),
    ("mcp_catalogue_routes", ("mcp-catalogue", "mcp-servers")),
    ("setup_presets_routes", ("presets",)),
    ("suggestions_routes", ("suggestions",)),
    ("selfbuild_routes", ("selfbuild",)),
    ("engineering_routes", ("engineering",)),
    ("learnings_routes", ("learnings",)),
    ("agent_runtime_routes", ("agent/runtime",)),
    ("evidence_routes", ("evidence", "library/tool-catalog",
                         "library/practice-fixtures")),
    ("review_routes", ("review", "writing/first-reader")),
    ("budget_routes", ("budgets",)),
    ("declarative_ext_routes", ("ext",)),
    ("context_efficiency_routes", ("context-efficiency",)),
    # P28-PERF: 23 more modules (313 routes). Same selection rules
    # as P27 (unique prefixes, no names re-exported through
    # backend.api, no public routes, no top-level side effects
    # beyond registration); public-route modules (distribution,
    # polish, deferred, chat-share, run-guardrails, devices),
    # gateway_v1 (imported by main for its own routers) and
    # startup-polled notifications stay eager.
    ("failure_modes_routes", ("projects/*/diagnose",
                              "projects/*/glossary",
                              "projects/*/grill",
                              "projects/*/handoff")),
    ("writing_routes", ("writing/citation", "writing/polish",
                        "writing/purge-invisible", "writing/rewrite",
                        "writing/rewrite-comments")),
    ("account_security_routes", ("security/api-tokens",
                                 "security/totp")),
    ("calendar_routes", ("calendar",)),
    ("email_routes", ("email",)),
    ("prompts_routes", ("prompts",)),
    ("artifact_kv_routes", ("artifacts/*/kv",)),
    ("conn2_routes", ("artifacts/*/mcp",
                      "knowledge/entities/classify", "knowledge/seed",
                      "media-history", "research/prediction-report",
                      "writing/dictionary", "writing/tag",
                      "writing/wordlist")),
    ("tools_routes", ("tools",)),
    ("life_routes", ("life",)),
    ("everyday_routes", ("everyday",)),
    ("prompt_ide_routes", ("prompt-ide", "prompts/*/versions")),
    ("project_plan_routes", ("projects/*/plan",)),
    ("team_pipeline_routes", ("teams/pipeline",)),
    ("team_mailbox_routes", ("teams/*/board", "teams/*/mailbox",
                             "teams/*/monitor",
                             "crew/runs/*/monitor")),
    ("agent_templates_routes", ("agent-templates", "team-templates",
                                "teams/export", "teams/import")),
    ("spec_workflow_routes", ("engineering/*/chain",
                              "projects/*/specs")),
    ("code_graph_routes", ("code-graph", "knowledge/graph/check")),
    ("deep_routes", ("lessons", "skills/creator", "skills/import",
                     "skills/personas", "teams/council",
                     "teams/debate", "teams/hive", "teams/hooks",
                     "teams/worktrees")),
    ("goals_routes", ("goals", "tasks")),
    ("memory_research_routes", ("research", "memory/notes",
                                "memory/observations",
                                "memory/observations-context",
                                "memory/ops", "knowledge/catalogue",
                                "knowledge/code-map", "knowledge/packs",
                                "notebooks/*/deep-research",
                                "notebooks/*/timeline")),
    ("ambient_routes", ("approvals/questions", "approvals/strip",
                        "approvals/*/always", "approvals/*/answer",
                        "insights", "plan-usage",
                        "repo-agent-templates", "routine-templates",
                        "teams/pipeline/*/lead-report",
                        "voice/dictation-stats")),
    ("media_pipeline_routes", ("design-systems", "diagrams/validate",
                               "diagrams/verify", "diagrams/export",
                               "media/graph", "media/overlay",
                               "media/storyboard", "voice/audiobook",
                               "voice/dub", "voice/tts")),
    # P29-PERF: 19 more modules (205 routes). Same selection
    # rules as P27/P28 except the re-export rule: handler names
    # backend.api re-exports from these modules resolve lazily
    # through backend.api.__getattr__ (PEP 562), loading the
    # owning module on first attribute access. Kept eager:
    # public-route modules, first-paint/core-adjacent modules
    # (chat, chats, models, providers, projects, preferences,
    # settings, features, notifications/gotify bell), modules
    # other eager code imports helpers from at startup
    # (agents via agent_mcp, notebooks via chat_stream,
    # media_jobs via tools.builtin), ordering-sensitive modules
    # whose literals must beat an eager parameterised route
    # (fit before models, run_memory before runs,
    # chat_perfection before chats), compare (prompt_ide imports
    # it, so its registration order would be dependency-driven),
    # and skills_v2 (registers on the skills router, not the
    # shared router). Shared first segments use two-segment or
    # wildcard prefixes where core traffic shares the segment
    # (/agent, /chats, /memory, /notifications, /tools).
    ("analytics_routes", ("analytics", "telemetry")),
    ("automations_routes", ("automations", "briefing",
                            "scheduled-runs")),
    ("connectors_routes", ("connectors",)),
    ("crew_routes", ("crew",)),
    ("data_analysis_routes", ("data-analysis",)),
    ("document_capability_routes", ("documents",)),
    ("extensions_routes", ("extensions",)),
    ("learn_routes", ("learn",)),
    ("quality_routes", ("quality",)),
    ("routing_routes", ("routing",)),
    ("spec_routes", ("spec",)),
    ("teams_routes", ("teams",)),
    ("voice_routes", ("voice",)),
    ("image_overlays_routes", ("images",)),
    ("memory_v2_routes", ("memory/*",)),
    ("security_routes", ("security",)),
    ("code_agent_routes", ("code-agent", "agent/run",
                           "agent/approve", "agent/plan",
                           "designs")),
    ("ops_routes", ("notifications/channels", "backups", "ops")),
    ("chat_depth_routes", ("background-turns",
                           "chats/*/background-turns",
                           "chats/*/tree", "chats/*/context",
                           "chats/*/compact",
                           "chats/*/follow-up-suggestions",
                           "tools/search")),
    # P30-PERF: 5 more modules (64 routes). Same selection rules
    # as P29 (no public routes, no top-level side effects beyond
    # registration, nothing first paint needs, re-exported names
    # resolve through backend.api.__getattr__). Kept eager, with
    # the P29 reasons still standing: public-route modules
    # (artifacts, workflows, runs, distribution, polish,
    # deferred, chat-share, devices, run-guardrails, providers);
    # first-paint/core (chat-stream, chats, settings, features,
    # models, providers, projects, preferences, notifications,
    # gotify, files); modules other eager code imports helpers
    # from at startup (agents via agent_mcp + distribution,
    # notebooks via chat_stream, media_jobs via tools.builtin,
    # artifacts via chats/projects, knowledge via
    # tools.feature_tools, media via chat_stream/chats);
    # ordering-sensitive literals (fit before models,
    # run_memory before runs); skills_v2 (skills router) and
    # gateway_v1/agent_mcp (own routers mounted by main).
    # chat_perfection was recorded ordering-sensitive in P29
    # (before chats_routes); re-checked path by path in P30:
    # its /chats/{id}/... sub-paths share no method+shape with
    # an eager chats route, and the no-shadow proof in both
    # lazy orders pins that. compare is imported by the lazy
    # prompt_ide module, so loading prompt-ide also registers
    # compare (dependency-driven, harmless, pinned); the
    # reverse never happens. Shared segments use specific
    # prefixes: image owns media/*/rerun|vary only (bare
    # /media stays eager), gateway owns status|config|sync
    # only (/gateway/info|aliases stay eager in gateway_v1),
    # chat_perfection owns named chats/*/ sub-paths only
    # (bare /chats and /chats/{id} stay eager). memory owns
    # the whole memory segment: /memory/entities and friends
    # load memory_routes alongside memory_v2 (deliberate
    # sharer, pinned), and bare /memory is its own route.
    ("image_routes", ("image", "media/*/rerun",
                      "media/*/vary")),
    ("memory_routes", ("memory",)),
    ("gateway_routes", ("gateway/status", "gateway/config",
                        "gateway/sync")),
    ("compare_routes", ("compare", "arena")),
    # Q3-PERF: notebooks + agents. Their recorded eager reasons
    # (notebooks via chat_stream, agents via agent_mcp) were single
    # helpers; those now live in light modules
    # (backend.notebook_sources / backend.agent_access), so nothing
    # eager imports either route module. agents owns one public
    # routes (/agents/shared shell+POST, link-shared card, no auth by
    # design) — the lazy middleware loads the module before routing
    # regardless of auth, so the public card is served identically;
    # pinned in tests/test_q3_quality.py. notebooks also owns the
    # bare /notes list route.
    ("notebooks_routes", ("notebooks", "notes")),
    ("agents_routes", ("agents", "delegated-runs")),
    # P31-PERF: 5 public-route modules (121 routes). Their recorded
    # eager reason was "public routes", but Q3's agents slice proved
    # the mechanism serves public routes identically: the middleware
    # loads the owning module before routing, auth or not, and the
    # lifespan preload makes even that a background cost. Every
    # public path is prefix-covered below (distribution
    # /public/page + /public/embed*, polish /opensearch*, deferred
    # /notes/shared, run-guardrails trigger webhook,
    # workflows webhook) and pinned by prefix-coverage tests on both
    # mounts, including a public-router no-shadow proof. Kept eager
    # still: chat_share (its literal /chats/shared would be shadowed
    # by eager GET /chats/{chat_id} if appended late — verified),
    # devices (pairing is the phone first-run journey and its table
    # lives in the module), artifacts (eager helper importers in
    # chats/projects), plus the P30 first-paint/helper/ordering set.
    # Shared segments stay specific: deferred owns
    # telemetry/config|export only (telemetry/contract stays
    # analytics), run-guardrails owns approvals/pending +
    # approvals/*/decide only (approvals/strip etc. stay ambient),
    # polish owns the whole search segment (no other module serves
    # /search*).
    ("distribution_routes", ("distribution", "public/page",
                             "public/embed.js", "public/embed")),
    ("polish_routes", ("notify", "opensearch.xml",
                       "opensearch-suggest", "search",
                       "group-chats", "podcasts")),
    ("deferred_routes", ("quick-notes", "notes/shared",
                         "activity", "caldav",
                         "telemetry/config", "telemetry/export")),
    ("run_guardrails_routes", ("run-budgets", "run-triggers",
                               "approvals/pending",
                               "approvals/*/decide",
                               "runs/*/tool-journal")),
    ("workflows_routes", ("workflows", "workflow-runs")),
    ("chat_perfection_routes", ("chats/*/messages",
                                "chats/*/side-ask",
                                "chats/*/multi-ask",
                                "chats/*/append-exchange",
                                "chat/code-execution",
                                "chat/code-run",
                                "chat/export-folder",
                                "user/profile/avatar",
                                "chats/*/overview",
                                "chats/*/lock",
                                "chats/*/message-pair",
                                "chats/*/background-command")),
    # P32-PERF: 6 more modules (95 routes). Recorded eager reasons
    # re-checked, not assumed (see module docstring): chat_share's
    # literal public /chats/shared wins by mount order (public
    # router before shared), not registration order, so late
    # registration cannot shadow it — pinned cross-router in
    # tests/test_p32_perf_stress.py. artifacts' helpers moved to
    # backend.artifact_staging (Q3 precedent) so eager chats/
    # projects no longer import the route module. devices pairing
    # is a first-run journey, but the middleware loads the module
    # before routing (public claim included) and the lifespan
    # preload makes it a background cost; its tables live in
    # backend.lan_pairing, eager-imported by backend.api.
    # knowledge prefixes stay specific so the eager preferences
    # retrieval-tuning routes never load it; skills_v2 uses
    # skills/* so the bare GET /skills list (composer triggers)
    # loads nothing, while its DELETE /skills/{name} is covered.
    # Kept eager still: fit/run_memory (literals that eager
    # /models/{provider} and /runs/{run_id} would shadow),
    # runs/media_jobs (helper importers / live polling),
    # notifications (bell poll), preferences (profile at
    # startup), gateway_v1/agent_mcp (own routers in main), and
    # the first-paint core.
    ("chat_share_routes", ("chats/shared", "chats/*/share",
                           "privacy/chat-shares")),
    ("gotify_routes", ("notifications/gotify",)),
    ("knowledge_routes", ("knowledge/graph", "knowledge/retrieve",
                          "knowledge/documents",
                          "knowledge/ingest-url",
                          "knowledge/extract",
                          "knowledge/watched-folders",
                          "knowledge/crawl", "knowledge/crawls",
                          "knowledge/search", "knowledge/memory",
                          "knowledge/kb-status",
                          "knowledge/reindex",
                          "knowledge/grounded-answer")),
    ("devices_routes", ("devices",)),
    ("artifacts_routes", ("artifacts",)),
    ("skills_v2_routes", ("skills/*",)),
    # P33-PERF: 4 more modules (37 routes). Recorded eager reasons
    # re-checked, not assumed: preferences was "profile at
    # startup" — no startup caller fetches /user/profile (settings
    # section only; ghost completion, auto-title, retrieval tuning
    # and data export/import are likewise on-demand), and its
    # prefixes stay specific so /user/settings and the avatar image
    # (chat_perfection) never load it (exact ``$`` prefix below).
    # files' eager helper (read_file_preview, used by chats) moved
    # to backend.file_preview (Q3/P32 precedent). gateway_v1 and
    # agent_mcp were "own routers in main" — the router objects
    # (and GeminiError, whose handler main registers) now live in
    # backend.protocol_routers, so main mounts empty routers at
    # startup and the handlers register on first protocol request;
    # exact prefixes keep /api/chat/stream (chat core) from loading
    # the Ollama gateway. Kept eager still: fit/run_memory
    # (literals eager /models/{provider} and /runs/{run_id} would
    # shadow — moving the shadowers too would still shadow when
    # the bare collection loads first), runs/media_jobs (live
    # polling / eager helper importer in tools.builtin),
    # notifications (badge fetch on load), models/providers/
    # features/settings/chats/projects/chat-stream/media
    # (first-paint core or eager helper importers).
    ("preferences_routes", ("chats/*/auto-title-tags",
                            "composer/complete", "user/profile$",
                            "knowledge/retrieval-tuning",
                            "knowledge/retrieval-preview",
                            "user/personalization",
                            "user/data-export", "user/data-import")),
    ("files_routes", ("files",)),
    # Leading ``/`` = app-root only (see modules_for_path): a bare
    # "v1" prefix would also match the /api/v1/* alias tail and
    # load the gateway on ordinary versioned API traffic.
    ("gateway_v1_routes", ("/v1", "/v1beta", "api/tags$", "api/chat$",
                           "api/generate$", "gateway/info",
                           "gateway/aliases")),
    ("agent_mcp_routes", ("/mcp",)),
    # P34-PERF: 4 more modules (51 routes). Recorded eager reasons
    # re-checked, not assumed: fit/run_memory were kept eager
    # because eager GET /models/{provider} / GET /runs/{run_id}
    # would shadow their literals if they appended late — moving
    # the shadowers too only works if load order is guaranteed,
    # so models_routes imports fit_routes and runs_routes imports
    # run_memory_routes at top level: whichever path loads the
    # pair (this prefix list, in this order; backend.api
    # __getattr__; a direct import), the literals register first.
    # The shared "models"/"runs" prefixes co-load each pair on
    # first hit. projects was checked too — no startup caller
    # fetches /projects, but eager chats/chat_stream import six
    # helpers from it (project context/excerpt/memory, owned/
    # lock), whose excerpt reader pulls a helper web too deep to
    # move safely this slice, so it stays eager honestly. Kept
    # eager still: chats/chat-stream/media/projects (first-paint
    # core / eager helper importers), settings/features/
    # providers/notifications (startup fetches / badge poll),
    # media_jobs (eager helper importer in tools.builtin).
    ("fit_routes", ("models", "system/subscription-clis")),
    ("models_routes", ("models",)),
    ("run_memory_routes", ("runs", "memory/embedding-consistency",
                           "memory/embedding-reembed")),
    ("runs_routes", ("runs",)),
    # P35-PERF: 2 more modules (47 routes). Recorded eager reasons
    # re-checked, not assumed: projects stayed eager for the helper
    # web eager chats/chat_stream import (project context/excerpt/
    # memory, owned/lock) — those helpers now live in the light
    # backend.project_access and projects_routes re-exports the
    # identical objects; no startup caller fetches /projects (the
    # sidebar fetches it only inside the history-filter dialog).
    # providers had no eager helper importer; its public /health
    # is not the readiness probe (app-level /health in main), and
    # its settings/setup fetches are on-demand. Prefixes stay
    # specific: settings/providers never loads on /user/settings,
    # models/inaccessible co-loads fit/models via "models", and bare
    # /providers|/version|/about|/health|/websearch are its own.
    # Kept eager still: chats/chat-stream/media (first-paint core
    # / eager helper importers), settings/features/notifications
    # (startup fetches / badge poll), media_jobs (eager helper
    # importer in tools.builtin).
    ("projects_routes", ("projects",)),
    ("providers_routes", ("settings/providers", "websearch",
                          "models/inaccessible", "health",
                          "version", "about", "providers")),
    # P36-PERF: 2 more modules (14 routes). Recorded eager reasons
    # re-checked, not assumed: media stayed eager for the helper
    # web eager chats/chat_stream/transcript/chat_media/
    # motion_explainer import — those helpers now live in the light
    # backend.media_store and media_routes re-exports the identical
    # objects, so call-time importers/patch points are unchanged;
    # /media/{id} is fetched when a chat with stored images opens
    # (preload covers it), upload/import are composer/Create
    # actions. media_jobs stayed eager for the single
    # _execute_media_job import in eager tools.builtin — now a
    # call-time import in the motion tool handler; its fetches are
    # Create/media/studio tabs on demand, no startup poll.
    # Prefixes stay specific: media owns upload/import, the bare
    # media/*$ item and its claim/export sub-paths only (the
    # wildcard-exact ``*$`` form below) — media/graph/* and
    # media/*/rerun|vary (media_pipeline/image) never load it;
    # POST media/overlay|storyboard co-load it via media/*$
    # (recorded sharer, no method+shape clash: media has no
    # POST /media/{id}). media-jobs/media-gen/media-edit are
    # their own segments. Kept eager still:
    # chats/chat-stream (first-paint core), settings/features/
    # notifications (startup fetches / badge poll).
    ("media_routes", ("media/upload$", "media/import$",
                      "media/*$", "media/*/claim",
                      "media/*/export")),
    ("media_jobs_routes", ("media-jobs", "media-gen/status",
                           "media-edit/capabilities")),
    # SWARM-B-PERF: notifications inbox + telling/undo/night.
    # Prefixes are exact/literal/wildcard-shaped so the shared
    # segment's other owners (ops notifications/channels, gotify
    # notifications/gotify) never co-load it, and its
    # /notifications/{id}/read shape cannot shadow either literal.
    # Bell poll loads it on first hit (or the background preload
    # does); tables stay eager in api.py.
    ("notifications_routes", ("notifications$",
                              "notifications/reconcile",
                              "notifications/*/read",
                              "telling", "undo", "night")),
)

# P34-PERF: pairs whose registration order is load-bearing. The
# dependent module imports its dependency at top level
# (models_routes -> fit_routes, runs_routes -> run_memory_routes),
# so the dependency's literal routes always register first,
# whichever path loads the pair. dependency_order() models that
# guarantee for the no-shadow proofs: list and reversed lazy
# order, each made dependency-respecting.
LAZY_DEPENDENCIES: dict[str, str] = {
    "models_routes": "fit_routes",
    "runs_routes": "run_memory_routes",
}


def dependency_order(names: list[str]) -> list[str]:
    """``names`` with each dependency moved before its dependent."""
    out = list(names)
    for dependent, dependency in LAZY_DEPENDENCIES.items():
        if dependent in out and dependency in out:
            out.remove(dependency)
            out.insert(out.index(dependent), dependency)
    return out


# Refine-D: modules the frontend auto-fetches on first open
# (bell/telling, approvals/plan-usage, voice status, providers,
# models, and the boot-init feature probes) preload first, so the
# warm thread is not importing ~90 unrelated modules while the
# first screen waits on these. Order only; LAZY_ROUTE_MODULES
# order (and its no-shadow proofs) is unchanged.
# G6: the palette Search (sidebar, a first-open journey) fans out
# to /knowledge/search + /artifacts?search_content, and opening a
# chat reads chats/*/messages + chats/*/context — those four sat
# at preload positions 76-92, so a search/chat-open in the first
# seconds paid their first-hit import (~0.6-1.2 s measured for
# polish/knowledge first hits) while the warm thread imported
# unrelated modules. They preload right after the bell.
PRELOAD_PRIORITY: tuple[str, ...] = (
    "notifications_routes", "knowledge_routes", "artifacts_routes",
    "chat_perfection_routes", "chat_depth_routes", "polish_routes",
    "ambient_routes", "voice_routes",
    "providers_routes", "models_routes", "fit_routes",
    "analytics_routes", "teams_routes", "learn_routes",
    "image_routes",
)


def preload_order() -> list[str]:
    names = [name for name, _ in LAZY_ROUTE_MODULES]
    head = [n for n in PRELOAD_PRIORITY if n in names]
    return head + [n for n in names if n not in head]


# One lock per module: a single global lock made every first hit
# queue behind whatever unrelated module the preload thread was
# importing (measured seconds on first open). Each module still
# imports exactly once; different modules may import concurrently
# (Python's import lock + list-append route registration are
# thread-safe, and the no-shadow proof covers reversed order).
_locks_guard = threading.Lock()
_module_locks: dict[str, threading.Lock] = {}
_loaded: set[str] = set()


def _module_lock(name: str) -> threading.Lock:
    with _locks_guard:
        return _module_locks.setdefault(name, threading.Lock())


def lazy_enabled() -> bool:
    return os.environ.get("SANGAM_LAZY_ROUTES") != "0"


def loaded_modules() -> frozenset[str]:
    return frozenset(_loaded)


def ensure_module(name: str) -> None:
    """Import one lazy route module exactly once (thread-safe)."""
    if name in _loaded:
        return
    with _module_lock(name):
        if name in _loaded:
            return
        importlib.import_module(f"backend.api_routes.{name}")
        _loaded.add(name)


def ensure_all() -> None:
    """Load every lazy module (OpenAPI generation, route audits)."""
    for name, _prefixes in LAZY_ROUTE_MODULES:
        ensure_module(name)


def preload_all() -> None:
    """Background warm-up: first-open modules first (see above)."""
    for name in preload_order():
        ensure_module(name)


def _candidate_tails(path: str) -> list[str]:
    """Path tails after the /api and /api/<version> mounts.

    P31-PERF: the version segment is stripped only when it really
    looks like one (``v1``). The old code stripped any second
    segment, so ``/api/tools/search`` matched polish's ``search``
    prefix and ``/api/<anything>/workflows`` would load workflows —
    spurious one-time imports on unrelated traffic (harmless to
    routing, wasteful, and confusing to reason about)."""
    clean = (path or "").strip("/")
    tails = [clean]
    parts = clean.split("/") if clean else []
    if parts and parts[0] == "api":
        tails.append("/".join(parts[1:]))
        if len(parts) > 2 and re.fullmatch(r"v\d+", parts[1]):
            tails.append("/".join(parts[2:]))
    return tails


def _prefix_matches(prefix: str, tail: str) -> bool:
    # P33-PERF: a trailing ``$`` makes the prefix exact-only, for
    # routes whose segment is shared with a deeper core route
    # (/user/profile vs /user/profile/avatar, /api/chat vs
    # /api/chat/stream) where segment-or-under would load the
    # module on core traffic. P36-PERF: ``*$`` is wildcard-exact
    # (same segment count, ``*`` = one segment), for a bare
    # parameterised item (/media/{id}) whose deeper literals
    # (/media/graph, /media/{id}/rerun) belong to other modules.
    if prefix.endswith("$"):
        exact = prefix[:-1]
        if "*" not in exact:
            return tail == exact
        exact_parts = exact.split("/")
        tail_parts = tail.split("/") if tail else []
        return (len(tail_parts) == len(exact_parts)
                and all(part in ("*", segment)
                        for part, segment in zip(exact_parts,
                                                 tail_parts,
                                                 strict=True)))
    if "*" not in prefix:
        return tail == prefix or tail.startswith(prefix + "/")
    prefix_parts = prefix.split("/")
    tail_parts = tail.split("/") if tail else []
    return (len(tail_parts) >= len(prefix_parts)
            and all(part in ("*", segment)
                    for part, segment in zip(prefix_parts, tail_parts,
                                             strict=False)))


# G6: modules_for_path runs on EVERY request (middleware), and
# scanning all 103 modules / 266 prefixes each time measured
# ~1.6-2.1 ms per call on this VM — paid even by /api/chats and
# /api/auth/status, which own no lazy module. Index modules by
# the first segment of each prefix; a request only runs the exact
# matcher against modules sharing a first segment with one of its
# tails. Matching semantics and LAZY_ROUTE_MODULES order (the
# no-shadow proofs) are unchanged; the index only prunes modules
# that cannot match. Once preload finishes, the fast path below
# answers without touching the index at all.
def _build_prefix_index() -> tuple[dict[str, frozenset[str]],
                                   frozenset[str]]:
    index: dict[str, set[str]] = {}
    always: set[str] = set()
    for name, prefixes in LAZY_ROUTE_MODULES:
        for prefix in prefixes:
            pattern = prefix[1:] if prefix.startswith("/") else prefix
            first = pattern.split("/", 1)[0].removesuffix("$")
            if not first or first == "*":
                always.add(name)
            else:
                index.setdefault(first, set()).add(name)
    return ({key: frozenset(names) for key, names in index.items()},
            frozenset(always))


_PREFIX_INDEX, _ALWAYS_CANDIDATES = _build_prefix_index()


def modules_for_path(path: str) -> list[str]:
    if len(_loaded) >= len(LAZY_ROUTE_MODULES):
        return []
    tails = _candidate_tails(path)
    candidate_names = set(_ALWAYS_CANDIDATES)
    for tail in tails:
        if tail:
            candidate_names.update(
                _PREFIX_INDEX.get(tail.split("/", 1)[0], ()))
    if not candidate_names:
        return []
    out: list[str] = []
    for name, prefixes in LAZY_ROUTE_MODULES:
        if name in _loaded or name not in candidate_names:
            continue
        for prefix in prefixes:
            # P33-PERF: a leading ``/`` pins the prefix to the
            # app root (the first tail, unstripped), for protocol
            # routers mounted outside /api — otherwise "v1" would
            # match the /api/v1/* alias tail of ordinary traffic.
            candidates = tails[:1] if prefix.startswith("/") else tails
            pattern = prefix[1:] if prefix.startswith("/") else prefix
            if any(_prefix_matches(pattern, tail)
                   for tail in candidates):
                out.append(name)
                break
    return out


def ensure_for_path(path: str) -> list[str]:
    """Load any lazy modules owning ``path``; returns what loaded."""
    names = modules_for_path(path)
    for name in names:
        ensure_module(name)
    return names


class LazyRouteMiddleware:
    """Pure-ASGI: load the owning lazy module before routing.

    Added innermost in ``create_app`` so LAN gate, rate limiting,
    CSRF and security headers all run before an unauthenticated
    request can trigger a (one-time) module import.
    """

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope.get("type") in ("http", "websocket"):
            names = modules_for_path(scope.get("path", ""))
            if names:
                for name in names:
                    await run_in_threadpool(ensure_module, name)
        await self.app(scope, receive, send)


def install_openapi_hook(app: Any) -> None:
    """Force-load lazy modules before OpenAPI generation.

    FastAPI caches the generated schema on the app, so loading
    must happen before the first generation or lazy paths would
    be missing from the cached document forever.

    P42-PERF: generation is exactly-once under concurrency and
    the served document is cached as bytes. Measured at base:
    first ``/openapi.json`` from a cold app ~16 s wall here
    (lazy load + generation over 2,334 paths, Phase 40 recorded
    12.9-16.3 s / 2.32 MB), and every repeat re-serialised the
    2.32 MB dict and re-gzipped it (~90-200 ms wall via
    TestClient, no ETag). FastAPI's own check-then-set cache
    also lets concurrent first hits each generate. Now: one
    lock, one generation, then repeats serve the identical
    cached bytes (or the pre-gzipped variant), and a matching
    ``If-None-Match`` answers 304 with no body. The body is
    byte-identical to Starlette's ``JSONResponse(spec)`` —
    pinned in tests; the schema itself is unchanged. First hit
    still pays generation honestly: pre-generating at startup
    would burn seconds of CPU on every launch for a dev surface
    most sessions never open.
    """
    import gzip  # noqa: PLC0415 — dev-surface only, off startup path
    import hashlib  # noqa: PLC0415 — same
    import json  # noqa: PLC0415 — same

    original = app.openapi
    lock = threading.Lock()
    cache: dict[str, Any] = {}

    def _generate() -> dict:
        spec = cache.get("spec")
        if spec is not None:
            return spec
        with lock:
            spec = cache.get("spec")
            if spec is None:
                ensure_all()
                spec = original()
                # Starlette JSONResponse.render, exactly.
                body = json.dumps(
                    spec, ensure_ascii=False, allow_nan=False,
                    separators=(",", ":")).encode("utf-8")
                cache["body"] = body
                cache["gzip"] = gzip.compress(body, 6, mtime=0)
                digest = hashlib.sha256(body).hexdigest()[:32]
                cache["etag"] = f'"{digest}"'
                cache["etag_gzip"] = f'"{digest}-gz"'
                cache["spec"] = spec
            return spec

    def openapi_with_lazy_routes() -> dict:
        return _generate()

    app.openapi = openapi_with_lazy_routes

    openapi_url = getattr(app, "openapi_url", None)
    if not openapi_url:
        return

    def openapi_document(request: Request) -> Response:
        _generate()
        accept = request.headers.get("accept-encoding", "")
        tokens = {t.strip().split(";")[0] for t in accept.split(",")}
        gzipped = "gzip" in tokens
        etag = cache["etag_gzip" if gzipped else "etag"]
        headers = {"ETag": etag, "Cache-Control": "private, no-cache",
                   "Vary": "Accept-Encoding"}
        presented = request.headers.get("if-none-match", "")
        candidates = {part.strip().removeprefix("W/")
                      for part in presented.split(",") if part.strip()}
        if etag in candidates or "*" in candidates:
            return Response(status_code=304, headers=headers)
        if gzipped:
            headers["Content-Encoding"] = "gzip"
            return Response(content=cache["gzip"],
                            media_type="application/json", headers=headers)
        return Response(content=cache["body"],
                        media_type="application/json", headers=headers)

    # Replace FastAPI's own /openapi.json route in place (same
    # index, so it still precedes the SPA fallback). The handler
    # is a plain def: generation CPU runs in the threadpool, off
    # the event loop, exactly as FastAPI's own route did.
    routes = app.router.routes
    for index, route in enumerate(routes):
        if getattr(route, "path", None) == openapi_url:
            del routes[index]
            app.add_api_route(
                openapi_url, openapi_document, methods=["GET", "HEAD"],
                include_in_schema=False, name="openapi")
            routes.insert(index, routes.pop())
            break
