# Sangam All-in-One Architecture Analysis

> **Archive note (2026-12-07):** Oct-2026 research on third-party projects; a historical research archive, not a Sangam current-state claim.

## Scope

This is an analysis-only deliverable. It uses the 15 planning documents in `analysed_md_files_for_implimentation` and the 66 reference projects under `D:\projects\cooking`. No source code, dependencies, deployment files, or Git history were changed.

The central recommendation is to evolve Sangam into a **modular AI operating environment**, not a bundle of copied applications:

> One identity, one workspace, one conversation/context layer, one provider gateway, one job/event system, and many capabilities exposed through consistent contracts.

## Current Sangam baseline

Sangam already has a strong starting point:

- Python 3.11–3.14 backend with FastAPI-style routing and pytest.
- Vanilla JavaScript frontend with modular feature folders and a current tab-based workspace.
- Provider registry and adapters for multiple model providers, fallback/resilience logic, model discovery, and encrypted provider-key handling.
- Routes for chat, agents, teams, compare, knowledge, memory, files, media, voice, images, automations, analytics, runs, routing, extensions, MCP, and settings.
- Memory, RAG, knowledge-graph/provenance, skills/packs, teams, extensions, MCP, response policy/intelligence, code-agent, voice, image, and learning modules already exist.
- Alembic migrations, Docker Compose, Redis-aware rate limiting, CI, coverage gates, and a launcher that provisions a local virtual environment.

The largest architectural risk is not lack of features. It is **feature convergence**: modules need common identity, workspace, artifact, run, event, authorization, provider, and storage contracts so that chat, agents, workflows, media, knowledge, and integrations compose instead of becoming separate silos.

## Evidence synthesized from the notes

### AI and agents

Use Dify/LangFlow/OpenMAIC patterns for provider abstraction, visual flows, multi-agent orchestration, RAG, API-first execution, and self-hosting. Use Mem0-style multi-level memory with semantic, keyword, entity, and temporal retrieval. Use skills and MCP as controlled tool surfaces rather than allowing arbitrary model-generated code.

### Frontend and UX

The current vanilla frontend can remain the first delivery surface. The target interaction model should be a workspace shell with chat, tabs, command palette, artifacts, runs, canvas, files, and contextual side panels. Adopt accessible primitives, a tokenized design system, responsive layouts, keyboard navigation, streaming state, and generative UI only behind validated schemas.

### Backend and platform

Start as a modular monolith. Use PostgreSQL as the source of truth, Redis for cache/queues when needed, abstract local/S3-compatible object storage, SSE for streaming, WebSockets for bidirectional collaboration, and workers for long-running media/agent/workflow tasks. Keep API versioning and domain boundaries clear so heavy services can be extracted later.

### Voice and media

Provide provider-neutral TTS/STT interfaces with local-first options, hardware-aware execution, voice profiles, transcription, dictation, dubbing, keyframe/media extraction, and export jobs. Media processing must be asynchronous and observable.

### Automation and integrations

Use n8n-style node workflows, triggers, retries, schedules, webhooks, connectors, code-node restrictions, dead-letter handling, approval gates, risk assessment, and audit trails. Standardize REST/JSON, OAuth/API-key credential vaulting, signed webhooks, idempotency keys, retries, backoff, circuit breakers, and rate limits. Add MCP as a first-class tool protocol.

### Security and privacy

Use tenant/workspace scoping, RBAC, capability tokens, strict validation, encrypted secrets, TLS, CSP/security headers, rate limiting, audit logging, retention/deletion/export controls, secure worker isolation, resource limits, and secret/dependency/code scanning. Security must be part of every capability contract.

### Data, memory, and knowledge

Use hybrid retrieval, metadata filters, reranking, provenance, entity/relationship extraction, contradiction handling, graph-enhanced RAG, token/cost tracking, and index synchronization. Do not make vector search the only retrieval mechanism.

### Testing and evaluation

Use unit, integration, API contract, browser E2E, accessibility, visual regression, security scanning, performance testing, provider contract tests, and AI evaluation suites. Track quality, latency, cost, token use, error rates, and reliability over time.

### Architecture

Prefer a modular monolith with explicit domain boundaries, an internal event bus, durable runs/jobs, provider adapters, plugin/extension contracts, and extraction seams. Use circuit breakers, backpressure, idempotency, health checks, migrations, observability, and configuration validation from the start.

## Target architecture

```text
Web / PWA / future desktop clients
              |
        API + realtime gateway
              |
     Identity / workspace / policy
              |
  ┌───────────┼──────────────────────┐
  |           |                      |
Conversation  Capability runtime     Integration gateway
and context   (agents, skills,        (providers, MCP,
              workflows, tools)       OAuth, webhooks)
  |           |                      |
  └───────────┼──────────────────────┘
              |
       Run + event + job plane
              |
  ┌───────────┼──────────────────────┐
  |           |                      |
Knowledge     Media workers           Artifact/storage
and memory    voice/image/video       local/S3 + exports
              |
 PostgreSQL + vector/search indexes + Redis
```

### Bounded modules

1. **Identity and workspace** — users, organizations, memberships, roles, policies, API keys, sessions.
2. **Conversation/context** — chats, messages, attachments, context windows, summaries, citations, model settings.
3. **Provider gateway** — normalized chat/embedding/image/audio interfaces, model registry, routing, fallback, budgets, health.
4. **Capability runtime** — agents, teams, skills, tools, MCP servers, permissions, approval requirements.
5. **Workflow runtime** — versioned DAGs, triggers, schedules, retries, approvals, execution state, replay.
6. **Knowledge and memory** — ingestion, chunking, embeddings, hybrid search, memories, graph entities, provenance.
7. **Media runtime** — upload, transcription, synthesis, image/video jobs, transforms, exports.
8. **Run/job/event plane** — durable run state, event envelopes, progress, cancellation, retries, dead letters, audit.
9. **Integration gateway** — connectors, OAuth, webhooks, syncs, rate limits, circuit breakers, credential references.
10. **Artifacts and storage** — files, generated documents, images, audio, videos, diagrams, datasets, signed URLs.
11. **Observability and quality** — logs, traces, metrics, token/cost ledger, evaluations, feedback, health.
12. **Extension system** — manifests, permissions, versioning, capability registration, sandbox boundary.

### Cross-cutting contracts

- Every durable object has `tenant_id`/workspace ownership, creator, timestamps, lifecycle state, and audit metadata.
- Every long operation produces a `run_id`, emits typed progress events, supports cancellation, and stores an error/retry state.
- Every provider call records provider/model, latency, tokens, cost estimate, request correlation, and redacted error information.
- Every integration uses a credential reference, not raw secrets; external calls have timeout, retry, rate-limit, and circuit-breaker policy.
- Every tool/skill declares input/output JSON Schema, permissions, side effects, resource limits, and approval requirements.
- Every artifact has a storage abstraction, content type, ownership, provenance, retention policy, and export/delete behavior.

## Recommended product surfaces

The app should feel like one workspace with progressive disclosure:

- **Chat**: primary surface; model, agent, workflow, knowledge, memory, files, voice, and artifacts attach to the conversation.
- **Command palette**: search/open/create any capability, run, artifact, workflow, provider, or setting.
- **Runs**: one unified activity view for chat generations, agents, workflows, media jobs, imports, and exports.
- **Knowledge**: sources, collections, ingestion status, citations, graph exploration, and memory controls.
- **Agents**: create/configure agents, teams, skills, tools, approvals, budgets, and evaluations.
- **Automations**: visual workflow builder, triggers, connectors, schedules, execution history, and governance.
- **Create**: image, audio, video, diagrams, slides, documents, games, simulations, and export pipelines.
- **Developer**: API keys, MCP servers, extensions, webhooks, schemas, logs, and CLI.
- **Settings**: identity, providers, routing, privacy, security, appearance, storage, retention, and feature flags.

## Phased roadmap

### Phase 0 — Convergence and foundation

- Define domain entities and IDs: workspace, conversation, message, run, job, artifact, source, memory, agent, workflow, integration.
- Establish API error envelopes, pagination, correlation IDs, event envelopes, and authorization dependencies.
- Consolidate the existing route/module duplication around service interfaces.
- Add a durable run/job model and event stream abstraction.
- Add workspace ownership checks to every route and background operation.
- Standardize provider call telemetry, budgets, retries, fallback, and redaction.
- Define a capability manifest schema shared by skills, tools, MCP, agents, and workflow nodes.

**Exit gate:** existing chat, auth, provider settings, memory, knowledge, skills, and job flows work through the shared contracts with no cross-tenant access.

### Phase 1 — One workspace experience

- Finish the unified tab/workspace shell, command palette, runs center, artifact panel, and responsive/mobile behavior.
- Make chat the composition surface for model, agent, workflow, files, knowledge collections, memory, and voice.
- Add robust file/artifact lifecycle, previews, signed download URLs, retention, and export.
- Add accessibility and visual regression coverage.

**Exit gate:** a user can start in chat, invoke a capability, monitor its run, inspect its artifact, and continue the same context without switching products.

### Phase 2 — Knowledge, memory, and research

- Implement ingestion pipelines for documents, URLs, code, images, audio, and video transcripts.
- Add hybrid retrieval, reranking, citations, provenance, collection permissions, and index status.
- Add user/session/agent/workspace memory with explicit save, inspect, forget, export, and retention controls.
- Add graph entities and relationships only where they improve retrieval or explainability.

**Exit gate:** answers expose source provenance, retrieval quality is evaluated, memory is controllable, and ingestion failures are resumable.

### Phase 3 — Agents and workflow runtime

- Add versioned agent definitions, teams, skills, tools, MCP servers, and approvals.
- Add visual DAG workflows with typed inputs/outputs, triggers, schedules, retries, timeouts, idempotency, replay, and dead letters.
- Add governance policies for writes, deletes, payments, external communication, secrets, and high-risk tools.
- Add a safe code node or sandbox only after resource and network isolation are proven.

**Exit gate:** every agent/workflow action is permissioned, observable, resumable, and auditable.

### Phase 4 — Voice and media studio

- Add streaming STT and TTS with cloud/local providers and language detection.
- Add voice profiles, dictation, transcription, voice responses, and grounded spoken answers.
- Add image generation/editing, OCR, video analysis, keyframes, dubbing, subtitles, and export.
- Move all heavy processing to workers with progress events and resource quotas.

**Exit gate:** media jobs survive refresh/restart, report progress, preserve provenance, and enforce workspace budgets.

### Phase 5 — Ecosystem and platform

- Publish versioned REST and MCP APIs.
- Add OAuth connector framework, signed webhooks, sync jobs, and connector health.
- Add extension registry/SDK with manifests, permissions, schema validation, compatibility checks, and isolation.
- Add CLI for initialization, provider/config validation, memory search, runs, workflows, and diagnostics.
- Add self-hosted Docker deployment, backups/restores, upgrades, health/readiness probes, and optional hosted control plane.

**Exit gate:** external developers can build a connector/capability without importing Sangam internals, and self-hosted upgrades are reproducible.

## Priority decisions

### Build now

- Contract convergence, identity/workspace scoping, durable runs/events, provider gateway, artifact abstraction, unified frontend workspace, security baseline, and testing/evaluation.

### Build after the foundation

- Hybrid knowledge/memory, visual workflows, agent teams, MCP ecosystem, voice, media, and connector marketplace.

### Do not build yet

- Full microservices split, custom foundation model training, broad social collaboration, unrestricted autonomous browser agents, arbitrary third-party code execution, and a complete Coolify-like deployment product.

## Main risks and mitigations

| Risk | Mitigation |
|---|---|
| Feature sprawl | Capability registry, roadmap gates, one workspace contract, explicit non-goals |
| Provider instability/cost | Routing, budgets, retries, circuit breakers, cache, telemetry, local fallback |
| Unsafe autonomy | Tool schemas, least privilege, approval policies, sandboxing, audit logs |
| Data leakage | Workspace scoping, encrypted secrets, signed URLs, retention/deletion, redaction |
| Queue/job complexity | Durable state machine, idempotency, cancellation, dead letters, replay |
| Retrieval quality | Hybrid search, reranking, citations, eval datasets, provenance |
| UI fragmentation | Shared design tokens, primitives, workspace shell, accessibility and visual tests |
| Premature microservices | Modular monolith with explicit seams and worker isolation |
| License/maintenance burden | Adapter-based integration, license review, no blind code copying |
| AI quality regressions | Versioned prompts/models, golden evals, feedback, cost/latency dashboards |

## Reference-project mapping

| Reference group | Sangam lesson |
|---|---|
| Dify, LangFlow, OpenMAIC | Provider abstraction, visual flows, agent runtime, RAG, API-first |
| Mem0, MemPalace | Multi-level memory, recall lifecycle, hybrid/temporal retrieval |
| OmniRoute, llmfit | Provider/model routing, health, hardware-aware local model selection |
| OpenWebUI, OpenMAIC, OpenDesign | Chat UX, responsive workspace, accessible component/design primitives |
| n8n and workflow templates | Nodes, triggers, connectors, schedules, retries, governance |
| VoiceStudio, OmniVoice | Local/cloud voice, cloning/design, transcription, dubbing, hardware abstraction |
| Crawl4AI, codebase-memory-mcp, graphify | Web/document/code ingestion, AST indexing, graph-aware retrieval |
| Agency Agents, awesome-llm-apps | Specialist agents, skills, reusable patterns, team orchestration |
| OpenHands, claw-code, ECC, superpowers | Coding-agent workflows, tools, skills, checkpoints, harness integration |
| Coolify, Dify deployment patterns | Docker, self-hosting, health checks, backups, config validation |
| OpenMontage, MiroFish | Orchestrated media/storyboard and simulation-style long-running runs |
| Archify, diagram-design | Deterministic diagram generation and export |
| Keploy, Playwright, e2e, testing practices | Contract, browser, API-recording, visual, accessibility, and regression testing |
| Hindsight, observability integrations | Traces, token/cost telemetry, quality feedback, failure analysis |
| Strix, pentest-agents, hackingtool | Security workflows only with explicit authorization and isolation |
| Paperclip, open-notebook, munder-difflin | Artifact-centric workspaces, documents, content pipelines |
| Freebuff, iwe, PersonalJarvis, pi, ponytail | Personal assistant ergonomics, extensibility, memory, and local-first operation |

## Success metrics

- One authenticated workspace can compose chat, agents, workflows, knowledge, memory, files, voice, media, and integrations.
- 100% of durable capability runs have run IDs, progress, cancellation, error state, and audit record.
- 100% of tenant-owned routes enforce workspace authorization.
- Provider calls expose latency, token, cost, and failure telemetry.
- Retrieval answers expose citations/provenance and meet agreed evaluation thresholds.
- Critical user journeys pass browser, accessibility, and visual regression tests.
- Self-hosted install, backup, restore, upgrade, and health checks are reproducible.
- New providers, tools, connectors, and workflow nodes can be added through contracts without modifying unrelated domains.
