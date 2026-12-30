"""
api.py — HTTP API surface (facade).

The actual route handlers live in ``backend/api_routes/``, split by resource:

- ``api_routes/common.py``             SSE framing + upload-content helpers
- ``api_routes/providers_routes.py``   provider keys, model refresh, websearch, health
- ``api_routes/files_routes.py``       document upload
- ``api_routes/chats_routes.py``       chat CRUD, preferences, summary, feedback
- ``api_routes/models_routes.py``      model catalogue
- ``api_routes/chat_stream_routes.py`` chat streaming pipeline

This facade keeps the historical import surface stable: ``backend.main`` mounts
``router``/``public_router`` from here, and tests import or patch
``backend.api.<name>`` as before. Shared module objects (``llm``, ``websearch``,
``settings``, ``uuid``, ``extract_text``, ...) are re-exported so
``patch("backend.api.llm...")`` keeps working — the route modules import the
very same module objects, so a patch on either path affects both.

P29-PERF/P30-PERF: handler names re-exported from lazy route modules (see
``backend.lazy_routes``) are not imported at startup; module-level
``__getattr__`` below loads the owning module on first attribute
access and caches the name, so ``backend.api.<name>`` and
``from backend.api import <name>`` behave exactly as before.

Handler names that collide across route modules (``get_run``/``list_runs``
in runs/security/workflows, ``create_run`` in security/data-analysis) are
re-exported under qualified aliases (``runs_get_run``, ``security_get_run``,
``workflows_get_run``, ``security_create_run``, ``data_analysis_create_run``,
...); the unqualified names keep their historical bindings (workflows
``get_run``/``list_runs``, data-analysis ``create_run``). No name is imported
twice — pinned by ``tests/test_p6_a_backend_quality.py``.
"""
import importlib
import uuid  # noqa: F401 — tests patch backend.api.uuid.uuid4

# P10-PERF: shared TypeAdapter + typed-signature caches must be
# installed before any route module registers its fields (the auth
# dependency's header field alone was rebuilt 1,179 times). Guarded:
# stock FastAPI construction if its internals move. See
# field_adapter_cache.py for the profile and measurements.
from . import field_adapter_cache as _field_adapter_cache  # noqa: F401 — installs on import
from .lazy_routes import ensure_module as _ensure_lazy_module
from .lazy_routes import lazy_enabled as _lazy_routes_enabled

# P27-PERF: table registration is not route registration. These
# domain modules define tables whose route modules are lazy; import
# them eagerly (measured ~0.08 s CPU) so Base.metadata holds all
# 182 tables at startup and any create_all — init_db, reset_db, or
# a test fixture — creates every table before a lazy route loads.
# P28-PERF adds the nine domain modules behind its 23 lazy route
# modules (21 tables: email, engineering pipeline, habits, hooks,
# life, phone approval, research, team mailbox/pipeline).
# P29-PERF adds the domain modules behind its 19 lazy route
# modules (10 tables: backup runs, crew runs, diagram brands,
# learner progress, memory transcripts, PBL sessions, spec-chain
# artifacts + pipeline task/review tables).
# P31-PERF adds the domain modules behind its five lazy route
# modules (19 tables: distribution pages/embeds/annotation-eval,
# polish group-chat/podcast, deferred quick-notes/CalDAV/telemetry,
# workflow versions — plus calendar + account-security tables that
# only these eager route modules used to pull in transitively).
# P32-PERF adds crawl_job + kb_sync (knowledge), gotify and
# lan_pairing (devices) for the same reason. P33-PERF adds budgets:
# its account_budgets/usage_ledger tables were registered only via
# the now-lazy gateway_v1 route module. P34-PERF adds the domains
# behind fit/models/run_memory/runs: model_benchmarks (model_fit),
# embedding_consistency (embedding_guard), run_approaches/
# run_summaries/approach_reuses (run_memory), run_file_snapshots
# and durable_conversations. P35-PERF adds goal_models: its
# goals/tasks tables were registered only via the now-lazy
# projects route module (providers' tables live in models).
# P37-PERF swaps everyday for habit_models: the habits tables were
# the only reason startup compiled the 348 KB everyday module.
# P38-PERF swaps email_inbox/ledgers/hunt_campaign/team_pipeline
# (183 KB combined, lazy routes + call-time importers only) for
# their light *_models table modules, same precedent.
# P39-PERF swaps the next registration-only set (model_fit,
# run_memory, budgets, team_mailbox, polish_cluster, eval_depth,
# eval_suites, quality_loop, crawl_job, spec_chain, distribution,
# life_data) for their light *_models table modules, same precedent.
# P40-PERF swaps the remaining registration-only set (deep_research,
# notify_channels/gotify, note_graph, automation_integrations,
# caldav_sync, backup_jobs, account_security, hook_monitor,
# phone_approval, diagrams, engineering_pipeline, embedding_guard,
# quick_notes, telemetry_export, durable_conversations,
# run_file_snapshots, learn pbl/progress, memory graph/log/
# observations/standing/entities/transcripts) the same way;
# notify_models registers here explicitly now that notifications
# imports dispatch at call time instead of pulling the channel
# stack into every startup.
# P41-PERF swaps the last heavy registration set (workflows
# 266 KB, kb_sync, crew, calendar_events, durable_tasks,
# mcp_catalogue, typed_decisions) the same way; their scheduler/
# reconcile/loop work moved to the deferred-startup background
# task in main.py, so the compile no longer sits before first
# paint at all.
from . import (  # noqa: F401, I001 — registration order is load-bearing
    account_security_models,  # P40-PERF: tables (was via account_security)
    automation_integration_models,  # P40-PERF: tables (was via automation_integrations)
    backup_models,  # P40-PERF: tables (was via backup_jobs)
    budget_models,  # P39-PERF: budget tables (was via budgets)
    caldav_models,  # P40-PERF: tables (was via caldav_sync)
    calendar_models,  # P41-PERF: tables (was via calendar_events)
    crawl_models,  # P39-PERF: crawl tables (was via crawl_job)
    crew_models,  # P41-PERF: table (was via crew)
    diagram_models,  # P40-PERF: tables (was via diagrams)
    distribution_models,  # P39-PERF: distribution tables (was via distribution)
    durable_conversation_models,  # P40-PERF: tables (was via durable_conversations)
    durable_task_models,  # P41-PERF: table (was via durable_tasks)
    email_models,  # P38-PERF: email tables (was via email_inbox, 55 KB)
    engineering_models,  # P40-PERF: tables (was via engineering_pipeline)
    eval_depth_models,  # P39-PERF: trained-model table (was via eval_depth)
    eval_suite_models,  # P39-PERF: eval-suite tables (was via eval_suites)
    embedding_guard_models,  # P40-PERF: tables (was via embedding_guard)
    goal_models,  # P35-PERF: goals/tasks tables (was via projects_routes)
    gotify_models,  # P40-PERF: tables (was via gotify)
    habit_models,  # P37-PERF: habits tables (was via everyday, 348 KB)
    hook_models,  # P40-PERF: tables (was via hook_monitor)
    agent_approval_models,  # FIX16-SPEED: agent_approvals table, light (was hooks)
    hunt_models,  # P38-PERF: hunt tables (was via hunt_campaign)
    kb_sync_models,  # P41-PERF: tables (was via kb_sync)
    lan_pairing,
    ledger_models,  # P38-PERF: ledger tables (was via ledgers)
    life_models,  # P39-PERF: life table (was via life_data)
    mcp_catalogue_models,  # P41-PERF: table (was via mcp_catalogue)
    model_fit_models,  # P39-PERF: benchmark table (was via model_fit)
    note_graph_models,  # P40-PERF: note_link_index table (was via note_graph)
    night_models,  # SWARM-B: night tables (was via notifications_routes)
    notify_models,  # P40-PERF: notify tables (was transitive via notifications)
    phone_approval_models,  # P40-PERF: tables (was via phone_approval)
    polish_models,  # P39-PERF: polish tables (was via polish_cluster)
    quality_loop_models,  # P39-PERF: quality tables (was via quality_loop)
    quick_note_models,  # P40-PERF: tables (was via quick_notes)
    run_snapshot_models,  # P40-PERF: tables (was via run_file_snapshots)
    run_guardrail_models,  # P38-PERF: guardrail tables (was transitive via team_pipeline)
    run_memory_models,  # P39-PERF: run-memory tables (was via run_memory)
    security_models,  # FIX16-SPEED: security_* tables, light (was security_guardrails)
    spec_chain_models,  # P39-PERF: spec-chain tables (was via spec_chain)
    team_mailbox_models,  # P39-PERF: mailbox tables (was via team_mailbox)
    team_pipeline_models,  # P38-PERF: team tables (was via team_pipeline)
    typed_decision_models,  # P41-PERF: table (was transitive via crew/code_agent)
    telemetry_models,  # P40-PERF: tables (was via telemetry_export)
    telling_models,  # SWARM-B: telling table (was via notifications_routes)
    undo_journal_models,  # SWARM-B: undo table (was via notifications_routes)
    workflow_models,  # P41-PERF: table (was via workflows, 266 KB)
)
from .learn import pbl_models as _learn_pbl_tables  # noqa: F401
from .learn import progress_models as _learn_progress_tables  # noqa: F401
# P37-PERF: memory/__init__ is lazy now; its table-bearing submodules
# (7 tables) register explicitly here, as they did via the old eager
# package import. Benchmark/consolidation/pinned stay deferred.
# P40-PERF: those submodules' tables live in light *_models modules.
from .memory import entity_models as _memory_entities_tables  # noqa: F401
from .memory import graph_models as _memory_graph_tables  # noqa: F401
from .memory import log_models as _memory_log_tables  # noqa: F401
from .memory import observation_models as _memory_observations_tables  # noqa: F401
from .memory import standing_models as _memory_standing_tables  # noqa: F401
from .memory import transcript_models as _memory_transcripts_tables  # noqa: F401
from .research import deep_research_models as _deep_research_tables  # noqa: F401

# RT-D cold start: llm/websearch (providers + httpx stack) are
# re-exported for backward-compatible patching
# (patch("backend.api.llm...")), but importing them here pulled the
# whole provider/HTTP stack into startup. They now resolve through
# module __getattr__ below (_LAZY_MODULES) on first access and cache
# the real module object, so a patch on either path still affects
# both, exactly as the docstring above promises.
from .api_routes.chat_stream_routes import (  # noqa: F401, I001 — registration order is load-bearing
    SSE_HEARTBEAT_INTERVAL,
    chat_stream,
)
from .api_routes.settings_routes import (  # noqa: F401, I001 — registration order is load-bearing
    get_user_settings,
    put_user_settings,
)
# P32-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. Re-exported names resolve through
# __getattr__ below, loading the module on first access.
if not _lazy_routes_enabled():
    from .api_routes.knowledge_routes import (  # noqa: F401, I001 — registration order is load-bearing
        get_knowledge_graph,
        search_knowledge,
    )
# Phase 3 P3-64: run-memory routes register on the shared router, and
# BEFORE runs_routes: GET /runs/approaches is a literal path that
# GET /runs/{run_id} would otherwise swallow (fit_routes precedent).
# P34-PERF lazy pair (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. runs_routes imports run_memory_routes
# first, so the literal wins on every load path; re-exported
# names resolve through __getattr__ below.
if not _lazy_routes_enabled():
    from .api_routes import run_memory_routes  # noqa: F401
    from .api_routes.runs_routes import (  # noqa: F401, I001 — registration order is load-bearing
        get_run as runs_get_run,
        list_runs as runs_list_runs,
        record_run,
    )
# Phase 3 P3-16: crew routes register on the shared router (side effect).
# P29-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. Re-exported names resolve through
# __getattr__ below, loading the module on first access.
if not _lazy_routes_enabled():
    from .api_routes.crew_routes import (  # noqa: F401, I001 — registration order is load-bearing
        add_review_notes,
        cancel_crew_run,
        decompose_crew_task,
        get_crew_run,
        get_worker_diff,
        list_crew_runs,
        start_crew_run,
    )
# P32-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. Helpers eager chats/projects need live in
# backend.artifact_staging; re-exported names resolve through
# __getattr__ below, loading the module on first access.
if not _lazy_routes_enabled():
    from .api_routes.artifacts_routes import (  # noqa: F401, I001 — registration order is load-bearing
        create_artifact,
        delete_artifact,
        get_artifact,
        list_artifacts,
        list_versions,
        update_artifact,
    )
# P29-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. Re-exported names resolve through
# __getattr__ below, loading the module on first access.
if not _lazy_routes_enabled():
    from .api_routes.spec_routes import (  # noqa: F401, I001 — registration order is load-bearing
        build_spec_doc,
        spec_to_task,
    )
# P29-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. Re-exported names resolve through
# __getattr__ below, loading the module on first access.
if not _lazy_routes_enabled():
    from .api_routes.quality_routes import (  # noqa: F401, I001 — registration order is load-bearing
        get_adhd_style,
        lint_quality,
        preview_quality,
    )
# Batch 7: fit routes register BEFORE models_routes so that
# GET /models/hardware is not shadowed by GET /models/{provider}.
# P34-PERF lazy pair (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. models_routes imports fit_routes first,
# so the literals win on every load path.
if not _lazy_routes_enabled():
    from .api_routes import fit_routes  # noqa: F401
# P27-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import diagrams_routes  # noqa: F401
# P27-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import posters_routes  # noqa: F401  # P10-DESIGN: poster export
# P27-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import figures_routes  # noqa: F401  # P3-23: isometric explainer figures
# P29-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. Re-exported names resolve through
# __getattr__ below, loading the module on first access.
if not _lazy_routes_enabled():
    from .api_routes.automations_routes import (  # noqa: F401, I001 — registration order is load-bearing
        create_automation,
        delete_automation,
        get_automation,
        get_scheduled_runs,
        list_automations,
        put_scheduled_runs,
        run_automation_now,
        update_automation,
    )
# P29-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. Re-exported names resolve through
# __getattr__ below, loading the module on first access.
if not _lazy_routes_enabled():
    from .api_routes.connectors_routes import (  # noqa: F401, I001 — registration order is load-bearing
        connector_authorize,
        connector_callback,
        disconnect_connector,
        list_connectors,
    )
# P36-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. Re-exported names resolve through
# __getattr__ below, loading the module on first access.
if not _lazy_routes_enabled():
    from .api_routes.media_jobs_routes import (  # noqa: F401, I001 — registration order is load-bearing
        create_media_job,
        get_media_job,
        list_media_jobs,
    )
# P29-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. Re-exported names resolve through
# __getattr__ below, loading the module on first access.
if not _lazy_routes_enabled():
    from .api_routes.security_routes import (  # noqa: F401, I001 — registration order is load-bearing
        add_allowlist,
        add_finding,
        advance_phase,
        approve_run,
        build_report,
        create_run as security_create_run,
        delete_allowlist,
        get_catalog,
        get_run as security_get_run,
        list_audit,
        list_allowlist,
        list_findings,
        list_runs as security_list_runs,
        run_browser,
        set_catalog_enabled,
        validate_finding,
    )
# P29-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. Re-exported names resolve through
# __getattr__ below, loading the module on first access.
if not _lazy_routes_enabled():
    from .api_routes.memory_v2_routes import (  # noqa: F401, I001 — registration order is load-bearing
        create_transcript,
        extract_entities,
        extract_memory_llm,
        get_entity_timeline,
        list_memory_entities,
        list_transcript_rows,
        reflect_memories,
        update_memory_endpoint,
    )
# Q3-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. Re-exported names resolve through
# __getattr__ below, loading the module on first access.
if not _lazy_routes_enabled():
    from .api_routes.notebooks_routes import (  # noqa: F401, I001 — registration order is load-bearing
        add_notebook_source,
        create_notebook,
        create_notebook_note,
        delete_notebook,
        get_note_backlinks,
        get_notebook,
        get_notebook_note,
        list_notebook_notes,
        list_notebook_sources,
        list_notebook_transforms,
        list_notebooks,
        note_from_chat,
        retrieve_notebook,
        run_notebook_transform,
        set_source_context,
        update_notebook,
    )
# P31-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. Re-exported names resolve through
# __getattr__ below, loading the module on first access.
if not _lazy_routes_enabled():
    from .api_routes.workflows_routes import (  # noqa: F401, I001 — registration order is load-bearing
        cancel_run,
        create_workflow,
        delete_workflow,
        get_run,
        get_run as workflows_get_run,
        get_workflow,
        list_recent_workflow_runs,
        list_run_events,
        list_runs,
        list_runs as workflows_list_runs,
        list_workflows,
        pause_run,
        redirect_run,
        replay_run,
        resume_run,
        run_workflow,
        webhook_run,
    )
# P27-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import permissions_routes  # noqa: F401
# P3-21: importing the module registers the durable-task endpoints
# (/durable-tasks) — the pi-durable task queue + document runtime.
# P27-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import durable_tasks_routes  # noqa: F401
# P3-3: importing the module registers the run-guardrail endpoints
# (/run-budgets, /run-triggers, /approvals, /runs/{id}/tool-journal).
# P31-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. Public trigger webhook is prefix-covered.
if not _lazy_routes_enabled():
    from .api_routes import run_guardrails_routes  # noqa: F401
# P3-29: importing the module registers the automation-integration
# endpoints (/automation-integrations, /.../attempts, /.../test).
# P27-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import automation_integrations_routes  # noqa: F401
# P3-5: importing the module registers the red-team guardrail-probing
# endpoints (/redteam/probes, /redteam/run).
# P27-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import redteam_routes  # noqa: F401
# Phase 3 P3-54: importing the module registers the failure-mode
# endpoints (grill / glossary / diagnose / handoff per project).
# P28-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import failure_modes_routes  # noqa: F401
# P3-6: importing the module registers the Writing Studio endpoints
# (/writing/purge-invisible, /writing/citation, /writing/rewrite,
# /writing/rewrite-comments).
# P28-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import writing_routes  # noqa: F401
# P3-7: importing the module registers the security-review endpoints
# (POST /security-review/scan, GET /security-review/routing-benchmark).
# P27-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import security_review_routes  # noqa: F401
# P3-67: importing the module registers the hunt-campaign endpoints
# (/hunt-campaigns/*, POST /memory/recall-with-mode).
# P27-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import hunt_campaign_routes  # noqa: F401
# P3-41: importing the module registers the motion explainer endpoints
# (GET /motion/engines, GET /motion/templates).
# P27-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import motion_routes  # noqa: F401
# Batch 12: importing the module registers all /devqa/* endpoints.
# P27-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import devqa_routes  # noqa: F401
# P27-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import eval_routes  # noqa: F401 — SG-0718 eval tasks
# P27-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import eval_suites_routes  # noqa: F401 — P8-EVAL-1 eval suites/gates/proposals
# P27-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import eval_depth_routes  # noqa: F401 — P8-EVAL-2 temperature/skill-gate/corpus/visual/templates/registry
# P27-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import quality_loop_routes  # noqa: F401 — P3-63 agent quality loop
# P27-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import output_validation_routes  # noqa: F401 — SG-0475 output validation
# P32-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import gotify_routes  # noqa: F401 — P3-66 Gotify push channel
# P28-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import account_security_routes  # noqa: F401 — P7-2 PATs + TOTP 2FA
# P29-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import ops_routes  # noqa: F401 — P3-74 channels/backups/ops resources
# P27-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import typed_decisions_routes  # noqa: F401 — P3-68 typed decisions
# SWARM-B-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. SG-0647 inbox + telling/undo/night (21 routes,
# ~286 ms cumulative import measured 2026-12-20): the bell poll is
# after sign-in, not first paint, and the background preload covers
# it; its tables register above via the light *_models modules.
if not _lazy_routes_enabled():
    from .api_routes import notifications_routes  # noqa: F401 — SG-0647
# P28-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import calendar_routes  # noqa: F401 — P7-8 calendar core
# P28-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import email_routes  # noqa: F401 — P7-9 email inbox
# P28-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import prompts_routes  # noqa: F401 — SG-0722 personal prompt library
# P28-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import artifact_kv_routes  # noqa: F401 — P7-11 artifact KV storage
# RZ-A: owner-chosen shared folders (/folder-grants); eager, small,
# Settings-only surface.
from .api_routes import folder_grants_routes  # noqa: F401
# RAA-F: computer controller (/computer-control); eager, small,
# Settings-only surface, born off.
from .api_routes import computer_control_routes  # noqa: F401
# P28-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import conn2_routes  # noqa: F401 — P8-CONN-2 dictionary/seeder/media-history/artifact-MCP
# P28-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import tools_routes  # noqa: F401 — P7-12 programmatic + OpenAPI tools
# P29-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import chat_depth_routes  # noqa: F401 — P7-13 background turns/fork tree/compact/follow-ups/tool search
# P31-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. P7-14 publish/embed/packages/annotation-eval; public page/embed prefix-covered.
if not _lazy_routes_enabled():
    from .api_routes import distribution_routes  # noqa: F401
# P28-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import life_routes  # noqa: F401 — P8-LIFE-1 private life data
# P28-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import everyday_routes  # noqa: F401 — P17-CAPABILITY everyday tools
# P31-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. P7-17 notify ingress/OpenSearch/group chat/podcast; OpenSearch prefix-covered.
if not _lazy_routes_enabled():
    from .api_routes import polish_routes  # noqa: F401
# P33-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. No startup caller fetches its profile route.
if not _lazy_routes_enabled():
    from .api_routes import preferences_routes  # noqa: F401 — P7-11b title/tags, ghost completion, profile, retrieval tuning
# P30-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. P29 kept it eager as ordering-sensitive
# before chats_routes; P30 re-checked every path: no method+shape
# collides with an eager chats route (no-shadow proof pins it).
if not _lazy_routes_enabled():
    from .api_routes import chat_perfection_routes  # noqa: F401 — P8-CHAT-1 edit/versions, side/multi ask, code-run, folder export, avatar photo
# P27-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import ledger_routes  # noqa: F401 — P7-18 proof/egress ledgers, abstention, improvement
# P27-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import mcp_catalogue_routes  # noqa: F401 — P8-BIG-1 MCP catalogue
# P31-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. P8-GAP-2 notes/activity/CalDAV/telemetry; shared-note prefix-covered.
if not _lazy_routes_enabled():
    from .api_routes import deferred_routes  # noqa: F401
# P3-45: importing the module registers the setup-preset endpoints
# (GET /presets, POST /presets/{name}/preview|apply|undo).
# P27-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import setup_presets_routes  # noqa: F401
# P3-32: importing the module registers the prompt-IDE endpoints
# (/prompt-ide/runs, /prompt-ide/annotations, /prompt-ide/dataset,
# /prompts/{id}/versions) on the shared router.
# P28-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import prompt_ide_routes  # noqa: F401
# P27-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import suggestions_routes  # noqa: F401 — SG-0733 proactive suggestions
# P27-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import selfbuild_routes  # noqa: F401 — P3-43 self-build rule
# P32-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. Its literal /chats/shared is on the public
# router, mounted before the shared router, so it cannot be
# shadowed by eager GET /chats/{chat_id} in either order.
if not _lazy_routes_enabled():
    from .api_routes import chat_share_routes  # noqa: F401
# P30-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. Re-exported names resolve through
# __getattr__ below, loading the module on first access.
if not _lazy_routes_enabled():
    from .api_routes.compare_routes import (  # noqa: F401, I001 — registration order is load-bearing
        arena_leaderboard,
        arena_vote,
        compare_models,
    )
from .api_routes.chats_routes import (  # noqa: F401, I001 — registration order is load-bearing
    append_messages,
    create_chat,
    delete_chat,
    get_chat,
    get_chat_summary,
    list_chats,
    submit_feedback,
)

# Importing the route modules registers all endpoints on the shared routers.
from .api_routes.common import (  # noqa: F401, I001 — registration order is load-bearing
    ALLOWED_MIME_TYPES,
    MAGIC_AVAILABLE,
    _background_tasks,
    _get_magic,
    _magic,
    public_router,
    router,
    sse_event,
    sse_response_event,
)
# P33-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. Re-exported name resolves through
# __getattr__ below, loading the module on first access; eager
# chats uses the light backend.file_preview helper instead.
if not _lazy_routes_enabled():
    from .api_routes.files_routes import upload_file  # noqa: F401
# P35-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. Helpers eager chats/chat_stream need live
# in backend.project_access.
if not _lazy_routes_enabled():
    from .api_routes import projects_routes  # noqa: F401
# P28-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import project_plan_routes  # noqa: F401
from .api_routes.features_routes import get_features  # noqa: F401
# P29-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. Re-exported names resolve through
# __getattr__ below, loading the module on first access.
if not _lazy_routes_enabled():
    from .api_routes.extensions_routes import (  # noqa: F401, I001 — registration order is load-bearing
        disable_extension,
        enable_extension,
        list_extensions,
    )
# P36-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. Helpers eager chats/chat_stream need live
# in backend.media_store. Re-exported names resolve through
# __getattr__ below, loading the module on first access.
if not _lazy_routes_enabled():
    from .api_routes.media_routes import (  # noqa: F401, I001 — registration order is load-bearing
        get_media,
        load_media_attachment,
        upload_media,
    )
# P30-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. Re-exported names resolve through
# __getattr__ below, loading the module on first access.
if not _lazy_routes_enabled():
    from .api_routes.memory_routes import (  # noqa: F401, I001 — registration order is load-bearing
        create_memory,
        get_memory_stats,
        remove_memory,
        run_consolidation,
        search_memories,
    )
# P29-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. Re-exported names resolve through
# __getattr__ below, loading the module on first access.
if not _lazy_routes_enabled():
    from .api_routes.voice_routes import (  # noqa: F401, I001 — registration order is load-bearing
        get_voice_engine,
        get_voice_status,
        get_voices,
        speech_to_text,
        test_voice_engine,
        text_to_speech,
    )
# P30-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. Re-exported names resolve through
# __getattr__ below, loading the module on first access.
if not _lazy_routes_enabled():
    from .api_routes.image_routes import (  # noqa: F401, I001 — registration order is load-bearing
        describe_image_endpoint,
        generate_image_endpoint,
        get_image_status,
        image_prompt_endpoint,
        inpaint_image_endpoint,
        outpaint_image_endpoint,
        upscale_image_endpoint,
        vary_image_endpoint,
    )
# P29-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. Re-exported names resolve through
# __getattr__ below, loading the module on first access.
if not _lazy_routes_enabled():
    from .api_routes.image_overlays_routes import (  # noqa: F401, I001 — registration order is load-bearing
        get_image_overlays,
        get_stepwise_session,
        image_grid,
        image_grid_png,
        render_image_overlays,
        save_image_overlays,
        start_stepwise_session,
        stepwise_turn,
    )
# P29-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. Re-exported names resolve through
# __getattr__ below, loading the module on first access.
if not _lazy_routes_enabled():
    from .api_routes.teams_routes import (  # noqa: F401, I001 — registration order is load-bearing
        get_teams,
        run_team_endpoint,
    )
# Phase 3 P3-65: importing this module registers the team-pipeline
# routes (staged pipeline, verdicts, goal artifacts, Lookout scan,
# skill proposals) on the shared router.
# P28-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import team_pipeline_routes  # noqa: F401
# P28-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import team_mailbox_routes  # noqa: F401
# P29-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. Re-exported names resolve through
# __getattr__ below, loading the module on first access.
if not _lazy_routes_enabled():
    from .api_routes.learn_routes import (  # noqa: F401, I001 — registration order is load-bearing
        answer_feedback,
        create_lesson,
    )
# P29-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. Re-exported names resolve through
# __getattr__ below, loading the module on first access.
if not _lazy_routes_enabled():
    from .api_routes.analytics_routes import (  # noqa: F401, I001 — registration order is load-bearing
        analytics_stats,
    )
# P29-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. Re-exported names resolve through
# __getattr__ below, loading the module on first access.
if not _lazy_routes_enabled():
    from .api_routes.data_analysis_routes import (  # noqa: F401, I001 — registration order is load-bearing
        create_dataset,
        create_run,
        create_run as data_analysis_create_run,
    )
# P29-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. Re-exported names resolve through
# __getattr__ below, loading the module on first access.
if not _lazy_routes_enabled():
    from .api_routes.document_capability_routes import (  # noqa: F401, I001 — registration order is load-bearing
        compare_document_pair,
        document_segments,
        extract_structured_document,
        report_from_documents,
        summarize_document,
        synthesize_from_files,
    )
# P34-PERF lazy pair with fit_routes (see lazy_routes.py); eager
# if SANGAM_LAZY_ROUTES=0. Re-exported names resolve through
# __getattr__ below, loading the module (and fit first) on access.
if not _lazy_routes_enabled():
    from .api_routes.models_routes import (  # noqa: F401, I001 — registration order is load-bearing
        _to_model_info,
        get_models,
        get_provider_models,
    )
# P35-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. Re-exported names resolve through
# __getattr__ below, loading the module on first access. Its
# public /health is not the launcher readiness probe (that is
# the app-level /health in backend.main).
if not _lazy_routes_enabled():
    from .api_routes.providers_routes import (  # noqa: F401, I001 — registration order is load-bearing
        clear_inaccessible_models,
        delete_provider_key,
        get_providers,
        get_websearch,
        health,
        list_provider_keys,
        refresh_provider_models,
        set_provider_key,
    )
# P30-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. Re-exported names resolve through
# __getattr__ below, loading the module on first access.
if not _lazy_routes_enabled():
    from .api_routes.gateway_routes import (  # noqa: F401, I001 — registration order is load-bearing
        gateway_config,
        gateway_status,
        gateway_sync,
    )
# Q3-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. Re-exported names resolve through
# __getattr__ below, loading the module on first access.
if not _lazy_routes_enabled():
    from .api_routes.agents_routes import (  # noqa: F401, I001 — registration order is load-bearing
        create_agent,
        delete_agent,
        get_agent,
        list_agents,
        run_custom_agent,
        update_agent,
    )
# P3-13: importing this module registers the agent-template + team-roster
# routes on the shared router.
# P28-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import agent_templates_routes  # noqa: F401
# P29-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. Re-exported names resolve through
# __getattr__ below, loading the module on first access.
if not _lazy_routes_enabled():
    from .api_routes.code_agent_routes import (  # noqa: F401, I001 — registration order is load-bearing
        chat_agent_run,
        code_agent_run,
    )
# Batch 5: importing these modules registers their routes (engineering on
# the shared router; skills v2 on the skills router) and pipeline tables.
# P27-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import engineering_routes  # noqa: F401
# Phase 3 P3-15: learnings-as-files routes (learnings, decision check,
# overrides) on the shared router.
# P27-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import learnings_routes  # noqa: F401
# Phase 3 P3-12: the per-project spec workflow routes (specs, converge,
# bug-fix, idea assessment) on the shared router.
# P28-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import spec_workflow_routes  # noqa: F401
# P32-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. Registers on the skills router, not the
# shared one; the middleware loads it before routing and the
# OpenAPI hook force-loads it before schema generation.
if not _lazy_routes_enabled():
    from .api_routes import skills_v2_routes  # noqa: F401
# Batch 6: importing this module registers the LAN device routes on the
# shared router (host) and the claim route on the public router, plus the
# paired_devices table on Base.metadata.
# P32-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. Tables live in backend.lan_pairing
# (eager-imported above), so metadata is complete at startup.
if not _lazy_routes_enabled():
    from .api_routes import devices_routes  # noqa: F401
# Deep-read Wave-2: importing these modules registers their routes on
# the shared router (code-graph, goals, and the deep-routes wrappers
# for council/debate/hive/hooks/worktrees/skills-creator/personas/lessons).
# P28-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import code_graph_routes  # noqa: F401
# P28-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import deep_routes  # noqa: F401
# P28-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import goals_routes  # noqa: F401
# Batch 9 (memory/research): importing this module registers the
# observation / research-job tables and all batch routes on the
# shared router.
# P28-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import memory_research_routes  # noqa: F401
# Batch 10 (agent runtime + skills): importing this module registers
# the runtime endpoints (plan/contract/compact/steering/tray/sandbox/
# flow/hive/drivers/eval) on the shared router.
# P27-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import agent_runtime_routes  # noqa: F401
# P28-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import ambient_routes  # noqa: F401 — P3-72 ambient mechanisms
# P27-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import evidence_routes  # noqa: F401 — P3-73 evidence mechanisms
# P27-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import review_routes  # noqa: F401 — P3-75 review mechanisms
# Batch 11 (unified media + design): importing this module registers
# the pipeline routes (true dub, chunked TTS, audiobook, diagram
# validate/verify/export, design systems, node graph, overlay,
# storyboard) on the shared router.
# P28-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import media_pipeline_routes  # noqa: F401
# Doctor lives in its own module with its own router; include it on the
# shared router so it is served (and authenticated) like /system/*.
from .doctor import router as _doctor_router

# FIX7 seam: idempotent — a reload of this module (tests do) must
# not include the doctor router on the shared router twice.
if not getattr(router, "_doctor_included", False):
    router.include_router(_doctor_router)
    router._doctor_included = True  # type: ignore[attr-defined]
# P29-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. Re-exported names resolve through
# __getattr__ below, loading the module on first access.
if not _lazy_routes_enabled():
    from .api_routes.routing_routes import evaluate_routing  # noqa: F401
# P27-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import budget_routes  # noqa: F401 — P7-3 budgets + usage ledger
# P33-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0. Its routers live in
# backend.protocol_routers, mounted by main at startup.
if not _lazy_routes_enabled():
    from .api_routes import gateway_v1_routes  # noqa: F401 — P7-4 /v1 gateway + /gateway/info|aliases
# P33-PERF lazy route module (see lazy_routes.py); eager if
# SANGAM_LAZY_ROUTES=0 (main mounts the light mcp_router either way;
# importing here in eager mode registers its handlers at startup).
if not _lazy_routes_enabled():
    from .api_routes import agent_mcp_routes  # noqa: F401 — P3-33 per-agent MCP
# P27-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import declarative_ext_routes  # noqa: F401 — P8-EXT-1 declarative actions/filters
# P27-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import context_efficiency_routes  # noqa: F401 — P7-7 compression/cache/relay
from .config import settings  # noqa: F401
from .database import AsyncSessionLocal, get_db  # noqa: F401
from .models import Chat, Message, ProviderKey, UploadedFile, UserPreference  # noqa: F401
# Round O lane E: backend.rag (218 KB) re-exports resolve lazily
# below (_LAZY_MODULE_REEXPORTS) — nothing eager needs them at
# startup; the background warm-up loads rag during welcome/sign-in.
from .schemas import (  # noqa: F401, I001 — registration order is load-bearing
    ChatDetailOut,
    ChatOut,
    ChatStreamRequest,
    FeedbackIn,
    FileUploadOut,
    ModelInfo,
    ProviderKeyIn,
    ProviderKeyOut,
    ProviderModelEntry,
    ProviderStatus,
    RefreshModelsOut,
    UserPreferenceIn,
    UserPreferenceOut,
)


# P29-PERF/P30-PERF/P31-PERF/P32-PERF/P33-PERF: lazy re-exports. Names backend.api historically imported
# from route modules that now register lazily; __getattr__ loads the
# owning module (registering its routes) on first access and caches
# the resolved name in globals, so later access is a plain lookup.
# In eager mode (SANGAM_LAZY_ROUTES=0) the conditional imports above
# bind every name at startup and __getattr__ is never consulted.
_LAZY_REEXPORTS: dict[str, tuple[str, str]] = {
    "add_allowlist": ("security_routes", "add_allowlist"),
    "add_finding": ("security_routes", "add_finding"),
    "add_review_notes": ("crew_routes", "add_review_notes"),
    "add_notebook_source": ("notebooks_routes", "add_notebook_source"),
    "create_agent": ("agents_routes", "create_agent"),
    "create_notebook": ("notebooks_routes", "create_notebook"),
    "create_notebook_note": ("notebooks_routes", "create_notebook_note"),
    "delete_agent": ("agents_routes", "delete_agent"),
    "delete_notebook": ("notebooks_routes", "delete_notebook"),
    "get_agent": ("agents_routes", "get_agent"),
    "get_note_backlinks": ("notebooks_routes", "get_note_backlinks"),
    "get_notebook": ("notebooks_routes", "get_notebook"),
    "get_notebook_note": ("notebooks_routes", "get_notebook_note"),
    "list_agents": ("agents_routes", "list_agents"),
    "list_notebook_notes": ("notebooks_routes", "list_notebook_notes"),
    "list_notebook_sources": ("notebooks_routes", "list_notebook_sources"),
    "list_notebook_transforms": ("notebooks_routes", "list_notebook_transforms"),
    "list_notebooks": ("notebooks_routes", "list_notebooks"),
    "note_from_chat": ("notebooks_routes", "note_from_chat"),
    "retrieve_notebook": ("notebooks_routes", "retrieve_notebook"),
    "run_custom_agent": ("agents_routes", "run_custom_agent"),
    "run_notebook_transform": ("notebooks_routes", "run_notebook_transform"),
    "set_source_context": ("notebooks_routes", "set_source_context"),
    "update_agent": ("agents_routes", "update_agent"),
    "update_notebook": ("notebooks_routes", "update_notebook"),
    "advance_phase": ("security_routes", "advance_phase"),
    "analytics_stats": ("analytics_routes", "analytics_stats"),
    "answer_feedback": ("learn_routes", "answer_feedback"),
    "approve_run": ("security_routes", "approve_run"),
    "arena_leaderboard": ("compare_routes", "arena_leaderboard"),
    "arena_vote": ("compare_routes", "arena_vote"),
    "build_report": ("security_routes", "build_report"),
    "build_spec_doc": ("spec_routes", "build_spec_doc"),
    "cancel_crew_run": ("crew_routes", "cancel_crew_run"),
    "chat_agent_run": ("code_agent_routes", "chat_agent_run"),
    "code_agent_run": ("code_agent_routes", "code_agent_run"),
    "compare_document_pair": ("document_capability_routes", "compare_document_pair"),
    "compare_models": ("compare_routes", "compare_models"),
    "connector_authorize": ("connectors_routes", "connector_authorize"),
    "connector_callback": ("connectors_routes", "connector_callback"),
    "create_automation": ("automations_routes", "create_automation"),
    "create_dataset": ("data_analysis_routes", "create_dataset"),
    "create_lesson": ("learn_routes", "create_lesson"),
    "create_memory": ("memory_routes", "create_memory"),
    "create_run": ("data_analysis_routes", "create_run"),
    "create_transcript": ("memory_v2_routes", "create_transcript"),
    "data_analysis_create_run": ("data_analysis_routes", "create_run"),
    "decompose_crew_task": ("crew_routes", "decompose_crew_task"),
    "delete_allowlist": ("security_routes", "delete_allowlist"),
    "delete_automation": ("automations_routes", "delete_automation"),
    "describe_image_endpoint": ("image_routes", "describe_image_endpoint"),
    "disable_extension": ("extensions_routes", "disable_extension"),
    "disconnect_connector": ("connectors_routes", "disconnect_connector"),
    "document_segments": ("document_capability_routes", "document_segments"),
    "enable_extension": ("extensions_routes", "enable_extension"),
    "evaluate_routing": ("routing_routes", "evaluate_routing"),
    "extract_entities": ("memory_v2_routes", "extract_entities"),
    "extract_memory_llm": ("memory_v2_routes", "extract_memory_llm"),
    "extract_structured_document": ("document_capability_routes", "extract_structured_document"),
    "gateway_config": ("gateway_routes", "gateway_config"),
    "gateway_status": ("gateway_routes", "gateway_status"),
    "gateway_sync": ("gateway_routes", "gateway_sync"),
    "generate_image_endpoint": ("image_routes", "generate_image_endpoint"),
    "get_adhd_style": ("quality_routes", "get_adhd_style"),
    "get_automation": ("automations_routes", "get_automation"),
    "get_catalog": ("security_routes", "get_catalog"),
    "get_crew_run": ("crew_routes", "get_crew_run"),
    "get_entity_timeline": ("memory_v2_routes", "get_entity_timeline"),
    "get_image_overlays": ("image_overlays_routes", "get_image_overlays"),
    "get_image_status": ("image_routes", "get_image_status"),
    "get_memory_stats": ("memory_routes", "get_memory_stats"),
    "get_scheduled_runs": ("automations_routes", "get_scheduled_runs"),
    "get_stepwise_session": ("image_overlays_routes", "get_stepwise_session"),
    "get_teams": ("teams_routes", "get_teams"),
    "get_voice_engine": ("voice_routes", "get_voice_engine"),
    "get_voice_status": ("voice_routes", "get_voice_status"),
    "get_voices": ("voice_routes", "get_voices"),
    "get_worker_diff": ("crew_routes", "get_worker_diff"),
    "image_grid": ("image_overlays_routes", "image_grid"),
    "image_grid_png": ("image_overlays_routes", "image_grid_png"),
    "image_prompt_endpoint": ("image_routes", "image_prompt_endpoint"),
    "inpaint_image_endpoint": ("image_routes", "inpaint_image_endpoint"),
    "lint_quality": ("quality_routes", "lint_quality"),
    "list_allowlist": ("security_routes", "list_allowlist"),
    "list_audit": ("security_routes", "list_audit"),
    "list_automations": ("automations_routes", "list_automations"),
    "list_connectors": ("connectors_routes", "list_connectors"),
    "list_crew_runs": ("crew_routes", "list_crew_runs"),
    "list_extensions": ("extensions_routes", "list_extensions"),
    "list_findings": ("security_routes", "list_findings"),
    "list_memory_entities": ("memory_v2_routes", "list_memory_entities"),
    "list_transcript_rows": ("memory_v2_routes", "list_transcript_rows"),
    "outpaint_image_endpoint": ("image_routes", "outpaint_image_endpoint"),
    "preview_quality": ("quality_routes", "preview_quality"),
    "put_scheduled_runs": ("automations_routes", "put_scheduled_runs"),
    "reflect_memories": ("memory_v2_routes", "reflect_memories"),
    "remove_memory": ("memory_routes", "remove_memory"),
    "render_image_overlays": ("image_overlays_routes", "render_image_overlays"),
    "report_from_documents": ("document_capability_routes", "report_from_documents"),
    "run_automation_now": ("automations_routes", "run_automation_now"),
    "run_browser": ("security_routes", "run_browser"),
    "run_consolidation": ("memory_routes", "run_consolidation"),
    "run_team_endpoint": ("teams_routes", "run_team_endpoint"),
    "save_image_overlays": ("image_overlays_routes", "save_image_overlays"),
    "search_memories": ("memory_routes", "search_memories"),
    "security_create_run": ("security_routes", "create_run"),
    "security_get_run": ("security_routes", "get_run"),
    "security_list_runs": ("security_routes", "list_runs"),
    "set_catalog_enabled": ("security_routes", "set_catalog_enabled"),
    "spec_to_task": ("spec_routes", "spec_to_task"),
    "speech_to_text": ("voice_routes", "speech_to_text"),
    "start_crew_run": ("crew_routes", "start_crew_run"),
    "start_stepwise_session": ("image_overlays_routes", "start_stepwise_session"),
    "stepwise_turn": ("image_overlays_routes", "stepwise_turn"),
    "summarize_document": ("document_capability_routes", "summarize_document"),
    "synthesize_from_files": ("document_capability_routes", "synthesize_from_files"),
    "test_voice_engine": ("voice_routes", "test_voice_engine"),
    "text_to_speech": ("voice_routes", "text_to_speech"),
    "update_automation": ("automations_routes", "update_automation"),
    "update_memory_endpoint": ("memory_v2_routes", "update_memory_endpoint"),
    "upscale_image_endpoint": ("image_routes", "upscale_image_endpoint"),
    "validate_finding": ("security_routes", "validate_finding"),
    "vary_image_endpoint": ("image_routes", "vary_image_endpoint"),
    "cancel_run": ("workflows_routes", "cancel_run"),
    "create_workflow": ("workflows_routes", "create_workflow"),
    "delete_workflow": ("workflows_routes", "delete_workflow"),
    "get_run": ("workflows_routes", "get_run"),
    "workflows_get_run": ("workflows_routes", "get_run"),
    "get_workflow": ("workflows_routes", "get_workflow"),
    "list_recent_workflow_runs": ("workflows_routes", "list_recent_workflow_runs"),
    "list_run_events": ("workflows_routes", "list_run_events"),
    "list_runs": ("workflows_routes", "list_runs"),
    "workflows_list_runs": ("workflows_routes", "list_runs"),
    "list_workflows": ("workflows_routes", "list_workflows"),
    "pause_run": ("workflows_routes", "pause_run"),
    "redirect_run": ("workflows_routes", "redirect_run"),
    "replay_run": ("workflows_routes", "replay_run"),
    "resume_run": ("workflows_routes", "resume_run"),
    "run_workflow": ("workflows_routes", "run_workflow"),
    "webhook_run": ("workflows_routes", "webhook_run"),
    "create_artifact": ("artifacts_routes", "create_artifact"),
    "delete_artifact": ("artifacts_routes", "delete_artifact"),
    "get_artifact": ("artifacts_routes", "get_artifact"),
    "get_knowledge_graph": ("knowledge_routes", "get_knowledge_graph"),
    "list_artifacts": ("artifacts_routes", "list_artifacts"),
    "list_versions": ("artifacts_routes", "list_versions"),
    "search_knowledge": ("knowledge_routes", "search_knowledge"),
    "update_artifact": ("artifacts_routes", "update_artifact"),
    "upload_file": ("files_routes", "upload_file"),
    "_to_model_info": ("models_routes", "_to_model_info"),
    "get_models": ("models_routes", "get_models"),
    "get_provider_models": ("models_routes", "get_provider_models"),
    "record_run": ("runs_routes", "record_run"),
    "runs_get_run": ("runs_routes", "get_run"),
    "runs_list_runs": ("runs_routes", "list_runs"),
    "clear_inaccessible_models": ("providers_routes", "clear_inaccessible_models"),
    "delete_provider_key": ("providers_routes", "delete_provider_key"),
    "get_providers": ("providers_routes", "get_providers"),
    "get_websearch": ("providers_routes", "get_websearch"),
    "health": ("providers_routes", "health"),
    "list_provider_keys": ("providers_routes", "list_provider_keys"),
    "refresh_provider_models": ("providers_routes", "refresh_provider_models"),
    "set_provider_key": ("providers_routes", "set_provider_key"),
    "create_media_job": ("media_jobs_routes", "create_media_job"),
    "get_media_job": ("media_jobs_routes", "get_media_job"),
    "list_media_jobs": ("media_jobs_routes", "list_media_jobs"),
    "get_media": ("media_routes", "get_media"),
    "load_media_attachment": ("media_routes", "load_media_attachment"),
    "upload_media": ("media_routes", "upload_media"),
}


# FIX17-SPEED: backend.document (58 KB) was compiled at startup
# only to re-export two names here; no eager module imports it
# (files/knowledge routes are lazy and import it themselves).
# Round O lane E adds backend.rag's two re-exports the same way.
# The names resolve through __getattr__ on first access, exactly
# like the lazy route re-exports above.
_LAZY_MODULES: dict[str, str] = {
    "llm": "backend.llm",
    "websearch": "backend.websearch",
}

_LAZY_MODULE_REEXPORTS: dict[str, tuple[str, str]] = {
    "extract_text": ("backend.document", "extract_text"),
    "truncate_preview": ("backend.document", "truncate_preview"),
    "index_document": ("backend.rag", "index_document"),
    "retrieve_relevant_chunks": ("backend.rag", "retrieve_relevant_chunks"),
}


def __getattr__(name: str):
    lazy_module = _LAZY_MODULES.get(name)
    if lazy_module is not None:
        value = importlib.import_module(lazy_module)
        globals()[name] = value
        return value
    module_target = _LAZY_MODULE_REEXPORTS.get(name)
    if module_target is not None:
        module_name, attr = module_target
        value = getattr(importlib.import_module(module_name), attr)
        globals()[name] = value
        return value
    target = _LAZY_REEXPORTS.get(name)
    if target is None:
        raise AttributeError(
            f"module {__name__!r} has no attribute {name!r}")
    module_name, attr = target
    _ensure_lazy_module(module_name)
    value = getattr(
        importlib.import_module(f"backend.api_routes.{module_name}"),
        attr)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(_LAZY_REEXPORTS)
                  | set(_LAZY_MODULE_REEXPORTS) | set(_LAZY_MODULES))
