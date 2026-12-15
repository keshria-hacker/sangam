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

Handler names that collide across route modules (``get_run``/``list_runs``
in runs/security/workflows, ``create_run`` in security/data-analysis) are
re-exported under qualified aliases (``runs_get_run``, ``security_get_run``,
``workflows_get_run``, ``security_create_run``, ``data_analysis_create_run``,
...); the unqualified names keep their historical bindings (workflows
``get_run``/``list_runs``, data-analysis ``create_run``). No name is imported
twice — pinned by ``tests/test_p6_a_backend_quality.py``.
"""
import uuid  # noqa: F401 — tests patch backend.api.uuid.uuid4

# P10-PERF: shared TypeAdapter + typed-signature caches must be
# installed before any route module registers its fields (the auth
# dependency's header field alone was rebuilt 1,179 times). Guarded:
# stock FastAPI construction if its internals move. See
# field_adapter_cache.py for the profile and measurements.
from . import field_adapter_cache as _field_adapter_cache  # noqa: F401 — installs on import
from .lazy_routes import lazy_enabled as _lazy_routes_enabled

# P27-PERF: table registration is not route registration. These
# domain modules define tables whose route modules are lazy; import
# them eagerly (measured ~0.08 s CPU) so Base.metadata holds all
# 182 tables at startup and any create_all — init_db, reset_db, or
# a test fixture — creates every table before a lazy route loads.
# P28-PERF adds the nine domain modules behind its 23 lazy route
# modules (21 tables: email, engineering pipeline, habits, hooks,
# life, phone approval, research, team mailbox/pipeline).
from . import (  # noqa: F401
    automation_integrations,
    durable_tasks,
    email_inbox,
    engineering_pipeline,
    eval_depth,
    eval_suites,
    everyday,
    hook_monitor,
    hunt_campaign,
    ledgers,
    life_data,
    mcp_catalogue,
    phone_approval,
    quality_loop,
    team_mailbox,
    team_pipeline,
)
from .research import deep_research as _deep_research_tables  # noqa: F401

from . import (
    llm,  # noqa: F401 — re-exported for backward-compatible patching
    websearch,  # noqa: F401
)
from .api_routes.chat_stream_routes import (  # noqa: F401
    SSE_HEARTBEAT_INTERVAL,
    chat_stream,
)
from .api_routes.settings_routes import (  # noqa: F401
    get_user_settings,
    put_user_settings,
)
from .api_routes.knowledge_routes import (  # noqa: F401
    get_knowledge_graph,
    search_knowledge,
)
# Phase 3 P3-64: run-memory routes register on the shared router, and
# BEFORE runs_routes: GET /runs/approaches is a literal path that
# GET /runs/{run_id} would otherwise swallow (fit_routes precedent).
from .api_routes import run_memory_routes  # noqa: F401
from .api_routes.runs_routes import (  # noqa: F401
    get_run as runs_get_run,
    list_runs as runs_list_runs,
    record_run,
)
# Phase 3 P3-16: crew routes register on the shared router (side effect).
from .api_routes.crew_routes import (  # noqa: F401
    add_review_notes,
    cancel_crew_run,
    decompose_crew_task,
    get_crew_run,
    get_worker_diff,
    list_crew_runs,
    start_crew_run,
)
from .api_routes.artifacts_routes import (  # noqa: F401
    create_artifact,
    delete_artifact,
    get_artifact,
    list_artifacts,
    list_versions,
    update_artifact,
)
from .api_routes.spec_routes import (  # noqa: F401
    build_spec_doc,
    spec_to_task,
)
from .api_routes.quality_routes import (  # noqa: F401
    get_adhd_style,
    lint_quality,
    preview_quality,
)
# Batch 7: fit routes register BEFORE models_routes so that
# GET /models/hardware is not shadowed by GET /models/{provider}.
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
from .api_routes.automations_routes import (  # noqa: F401
    create_automation,
    delete_automation,
    get_automation,
    list_automations,
    run_automation_now,
    update_automation,
)
from .api_routes.connectors_routes import (  # noqa: F401
    connector_authorize,
    connector_callback,
    disconnect_connector,
    list_connectors,
)
from .api_routes.media_jobs_routes import (  # noqa: F401
    create_media_job,
    get_media_job,
    list_media_jobs,
)
from .api_routes.security_routes import (  # noqa: F401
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
from .api_routes.memory_v2_routes import (  # noqa: F401
    create_transcript,
    extract_entities,
    extract_memory_llm,
    get_entity_timeline,
    list_memory_entities,
    list_transcript_rows,
    reflect_memories,
    update_memory_endpoint,
)
from .api_routes.notebooks_routes import (  # noqa: F401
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
from .api_routes.workflows_routes import (  # noqa: F401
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
from .api_routes import gotify_routes  # noqa: F401 — P3-66 Gotify push channel
# P28-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import account_security_routes  # noqa: F401 — P7-2 PATs + TOTP 2FA
from .api_routes import ops_routes  # noqa: F401 — P3-74 channels/backups/ops resources
# P27-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import typed_decisions_routes  # noqa: F401 — P3-68 typed decisions
from .api_routes import notifications_routes  # noqa: F401 — SG-0647 scheduled-task notification inbox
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
# P28-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import conn2_routes  # noqa: F401 — P8-CONN-2 dictionary/seeder/media-history/artifact-MCP
# P28-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import tools_routes  # noqa: F401 — P7-12 programmatic + OpenAPI tools
from .api_routes import chat_depth_routes  # noqa: F401 — P7-13 background turns/fork tree/compact/follow-ups/tool search
from .api_routes import distribution_routes  # noqa: F401 — P7-14 publish/embed/packages/annotation-eval
# P28-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import life_routes  # noqa: F401 — P8-LIFE-1 private life data
# P28-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import everyday_routes  # noqa: F401 — P17-CAPABILITY everyday tools
from .api_routes import polish_routes  # noqa: F401 — P7-17 notify ingress/OpenSearch/group chat/podcast
from .api_routes import preferences_routes  # noqa: F401 — P7-11b title/tags, ghost completion, profile, retrieval tuning
from .api_routes import chat_perfection_routes  # noqa: F401 — P8-CHAT-1 edit/versions, side/multi ask, code-run, folder export, avatar photo (before chats_routes so /chats/export-folder wins over /chats/{id})
# P27-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import ledger_routes  # noqa: F401 — P7-18 proof/egress ledgers, abstention, improvement
# P27-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import mcp_catalogue_routes  # noqa: F401 — P8-BIG-1 MCP catalogue
from .api_routes import deferred_routes  # noqa: F401 — P8-GAP-2 notes/activity/CalDAV/telemetry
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
from .api_routes import chat_share_routes  # noqa: F401
from .api_routes.compare_routes import (  # noqa: F401
    arena_leaderboard,
    arena_vote,
    compare_models,
)
from .api_routes.chats_routes import (  # noqa: F401
    append_messages,
    create_chat,
    delete_chat,
    get_chat,
    get_chat_summary,
    list_chats,
    submit_feedback,
)

# Importing the route modules registers all endpoints on the shared routers.
from .api_routes.common import (  # noqa: F401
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
from .api_routes.files_routes import upload_file  # noqa: F401
from .api_routes import projects_routes  # noqa: F401
# P28-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import project_plan_routes  # noqa: F401
from .api_routes.features_routes import get_features  # noqa: F401
from .api_routes.extensions_routes import (  # noqa: F401
    disable_extension,
    enable_extension,
    list_extensions,
)
from .api_routes.media_routes import (  # noqa: F401
    get_media,
    load_media_attachment,
    upload_media,
)
from .api_routes.memory_routes import (  # noqa: F401
    create_memory,
    get_memory_stats,
    remove_memory,
    run_consolidation,
    search_memories,
)
from .api_routes.voice_routes import (  # noqa: F401
    get_voice_engine,
    get_voice_status,
    get_voices,
    speech_to_text,
    test_voice_engine,
    text_to_speech,
)
from .api_routes.image_routes import (  # noqa: F401
    describe_image_endpoint,
    generate_image_endpoint,
    get_image_status,
    image_prompt_endpoint,
    inpaint_image_endpoint,
    outpaint_image_endpoint,
    upscale_image_endpoint,
    vary_image_endpoint,
)
from .api_routes.image_overlays_routes import (  # noqa: F401
    get_image_overlays,
    get_stepwise_session,
    image_grid,
    image_grid_png,
    render_image_overlays,
    save_image_overlays,
    start_stepwise_session,
    stepwise_turn,
)
from .api_routes.teams_routes import (  # noqa: F401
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
from .api_routes.learn_routes import (  # noqa: F401
    answer_feedback,
    create_lesson,
)
from .api_routes.analytics_routes import (  # noqa: F401
    analytics_stats,
)
from .api_routes.data_analysis_routes import (  # noqa: F401
    create_dataset,
    create_run,
    create_run as data_analysis_create_run,
)
from .api_routes.document_capability_routes import (  # noqa: F401
    compare_document_pair,
    document_segments,
    extract_structured_document,
    report_from_documents,
    summarize_document,
    synthesize_from_files,
)
from .api_routes.models_routes import (  # noqa: F401
    _to_model_info,
    get_models,
    get_provider_models,
)
from .api_routes.providers_routes import (  # noqa: F401
    clear_inaccessible_models,
    delete_provider_key,
    get_providers,
    get_websearch,
    health,
    list_provider_keys,
    refresh_provider_models,
    set_provider_key,
)
from .api_routes.gateway_routes import (  # noqa: F401
    gateway_config,
    gateway_status,
    gateway_sync,
)
from .api_routes.agents_routes import (  # noqa: F401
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
from .api_routes.code_agent_routes import (  # noqa: F401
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
from .api_routes import skills_v2_routes  # noqa: F401
# Batch 6: importing this module registers the LAN device routes on the
# shared router (host) and the claim route on the public router, plus the
# paired_devices table on Base.metadata.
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

router.include_router(_doctor_router)
from .api_routes.routing_routes import evaluate_routing  # noqa: F401
# P27-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import budget_routes  # noqa: F401 — P7-3 budgets + usage ledger
from .api_routes import gateway_v1_routes  # noqa: F401 — P7-4 /v1 gateway + /gateway/info|aliases
# P27-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import declarative_ext_routes  # noqa: F401 — P8-EXT-1 declarative actions/filters
# P27-PERF lazy route module (see lazy_routes.py); eager if SANGAM_LAZY_ROUTES=0.
if not _lazy_routes_enabled():
    from .api_routes import context_efficiency_routes  # noqa: F401 — P7-7 compression/cache/relay
from .config import settings  # noqa: F401
from .database import AsyncSessionLocal, get_db  # noqa: F401
from .document import extract_text, truncate_preview  # noqa: F401
from .models import Chat, Message, ProviderKey, UploadedFile, UserPreference  # noqa: F401
from .rag import index_document, retrieve_relevant_chunks  # noqa: F401
from .schemas import (  # noqa: F401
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
