# Sangam — Architecture & Implementation Guide

Latest milestone (Phase 51 batches 1–126 merged, 2026-12-22, HEAD `16f541900`, 4,078 commits; batches 1–125 merged at `5ae14d9fd`, 4,068 commits; batches 1–124 merged at `68c250f0c`, 4,060 commits; batches 1–123 merged at `55aff7c1b`, 4,044 commits; batches 1–122 merged at `73f413649`, 4,034 commits; batches 1–121 merged at `ea1e623db`, 4,028 commits; batches 1–120 merged at `4faeaf439`, 4,012 commits; batches 1–119 merged at `d797f086e`, 4,000 commits; batches 1–118 merged at `c5b8ae14f`, 3,990 commits; batches 1–117 merged at `d3df27855`, 3,978 commits; batches 1–116 merged at `0efc799ff`, 3,968 commits; batches 1–115 merged at `d0a0b1e8a`, 3,958 commits; batches 1–114 merged at `fd73398f0`, 3,950 commits; batches 1–113 merged at `31bcd7742`, 3,938 commits; batches 1–112 merged at `d0802e031`, 3,926 commits; batches 1–111 merged at `e97b911ed`, 3,914 commits; batches 1–110 merged at `96ac47f66`, 3,904 commits; batches 1–109 merged at `6193601a6`, 3,894 commits; batches 1–108 merged at `1a7f1dbab`, 3,882 commits; batches 1–107 merged at `d3372a47f`, 3,872 commits; batches 1–106 merged at `2224be789`, 3,862 commits; batches 1–105 merged at `f4a91e535`, 3,852 commits; batches 1–104 merged at `43819186e`, 3,844 commits; batches 1–103 merged at `44af66385`, 3,834 commits; batches 1–102 merged at `5d4e4e79c`, 3,826 commits; batches 1–101 merged at `80409d213`, 3,818 commits; batches 1–100 merged at `dca1e77e6`, 3,808 commits; batches 1–99 merged at `24bbb36f0`, 3,796 commits; batches 1–98 merged at `bec27168b`, 3,786 commits; batches 1–97 merged at `756aa264e`, 3,774 commits; batches 1–96 merged at `643df4018`, 3,768 commits; batches 1–95 merged at `94b454ebd`, 3,760 commits; batches 1–94 merged at `682ce6525`, 3,750 commits; batches 1–93 merged at `bf549b207`, 3,740 commits; batches 1–92 merged at `2375ee9b1`, 3,731 commits; batches 1–91 merged at `b1324c4f4`, 3,720 commits; batches 1–90 merged at `5d52a232d`, 3,707 commits; batches 1–89 merged at `393004369`; batches 1–88 merged at `ebcfc118a`, 3,689 commits; batches 1–87 merged at `ea9e06d54`, 3,682 commits; batches 1–86 merged at `281b83d12`, 3,675 commits; batches 1–85 merged at `37adf5bd9`, 3,668 commits; batches 1–84 merged at `fcf347155`, 3,661 commits; batches 1–83 merged at `51935757c`, 3,657 commits, final tested ZIP head; batches 1–82 merged at `63fd6ed5e`, 3,652 commits; batches 1–81 merged at `9cde139c5`, 3,647 commits; batches 1–80 merged at `435923be9`, 3,641 commits; batches 1–79 merged at `b7c8160eb`, 3,635 commits; batches 1–78 merged at `650770afb`, 3,628 commits; batches 1–77 merged at `3c5d73002`, 3,621 commits; batches 1–76 merged at `c1747cf43`, 3,614 commits; batches 1–75 merged at `f3e50793a`, 3,606 commits, was the delivered ZIP head; ZIP delivered, owner testing until 2026-12-21 22:00 IST, deadline extended from 18:00 IST; batch 82 B/C/E blocked awaiting owner approval, no edits; batch 81 C+E was likewise blocked): counts 729/4 Partial/0, first-load pin 452,667 / 455,000 B gz (2,333 B headroom, batch 126 seam; 452,342, 2,658 B headroom, batch 124 seam, unchanged batch 125 seam; 452,024, 2,976 B headroom, batch 123 seam; 451,636, 3,364 B headroom, batch 122 seam; 451,444, 3,556 B headroom, batch 121 seam; 450,547, 4,453 B headroom, batch 120 seam; 450,245, 4,755 B headroom, batch 119 seam; 454,405, 595 B headroom, batch 117 seam; 453,919, 1,081 B headroom, batch 114 seam; 453,467, 1,533 B headroom, batch 113 seam; 452,762, 2,238 B headroom, batch 112 seam; 5,918 B headroom, batch 101; 454,222, 778 B headroom, batch 100 seam; 453,273, 1,727 B headroom, batch 98 seam; 452,866, 2,134 B headroom, batch 91; 454,841, 159 B headroom, batch 90; 454,745, 255 B headroom, batch 88; 454,653, 347 B headroom, batch 87; 454,631, 369 B headroom, batch 85; 454,109, 891 B headroom, batch 82; batch 81 pin 453,883, 1,117 B headroom; batch 80 pin 453,668, 1,332 B headroom; batch 79 pin 453,332, 1,668 B headroom; batch 78 pin 453,157, 1,843 B headroom; batch 77 pin 453,231, 1,769 B headroom; batch 76 pin 453,855, 1,145 B headroom; batch 75 pin 453,808, 1,192 B headroom), 1,354 `/api` routes / 111 route modules / 188 tables / 199 frontend JS / 1,602 test files at base HEAD (measured at batch 127-F; 1,598 test files at batch 126-F; 1,587 test files at batch 124-F; 1,579 test files at batch 122-F; 1,572 test files at batch 121-F; 1,562 test files at batch 119-F; 198 frontend JS / 1,557 test files at batch 118-F; 1,553 test files at batch 117-F; 1,549 test files at batch 116-F; 1,545 test files at batch 115-F; 1,540 test files at batch 114-F; 1,535 test files at batch 113-F; 1,530 test files at batch 112-F; 1,526 test files at batch 111-F; 1,522 test files at batch 110-F; 1,517 test files at batch 109-F; 1,513 test files at batch 108-F; 1,509 test files at batch 107-F; 1,505 test files at batch 106-F; 1,501 test files at batch 105-F; 1,497 test files at batch 104-F; 1,494 test files at batch 103-F; 1,491 test files at batch 102-F; 1,487 test files at batch 100 seam; 1,482 test files at batch 99 seam; 1,478 test files at batch 98 seam; 1,473 test files at batch 97 seam; 1,471 test files at batch 96 seam; 1,468 test files at batch 95 seam; 1,464 test files at batch 95; 1,460 test files at batch 94; 1,457 test files at batch 93; 1,453 test files at batch 92; 1,448 test files at batch 91; 1,445 test files at batch 89; 1,443 test files at batch 88; 1,440 test files at batch 87; 1,436 test files at batch 86; 1,431 test files at batch 85; 1,426 test files at batch 83; 1,423 test files at batch 82; 1,419 test files at batch 81; 1,415 test files at batch 80; 1,410 test files at batch 79; 1,405 test files at batch 78), EPICS.md 19 epics/90 stories/761 points, local only, no push without owner word. Windows GUI/installer proof remains the owner's laptop retest; not claimed perfect. Current state, gates and handover: `docs/planning/HANDOVER.md`; all 122 given links: `docs/planning/ALL_GIVEN_LINKS.md`; continuation truth: `docs/planning/RESUME.md` head. Dated milestones below keep their own numbers.

## Table of Contents

1. [Project Overview](#1-project-overview)
2. [Directory Structure](#2-directory-structure)
3. [Backend Architecture](#3-backend-architecture)
4. [Frontend Architecture](#4-frontend-architecture)
5. [Data Flow](#5-data-flow)
6. [Authentication System](#6-authentication-system)
7. [Provider & Model System](#7-provider--model-system)
8. [Chat Streaming](#8-chat-streaming)
9. [Skills System](#9-skills-system)
10. [Web Search](#10-web-search)
11. [Document Processing](#11-document-processing)
12. [Testing](#12-testing)
13. [Configuration Reference](#13-configuration-reference)
14. [Data Flow Diagram](#data-flow-diagram-complete)
15. [Recent Additions (Phase 50 to Phase 6 onwards — Dec 2026 programme and stabilisation)](#15-recent-additions-phase-51-to-phase-6-onwards--dec-2026-programme-and-stabilisation)

---

## 1. Project Overview

**Sangam** is a privacy-first, universal AI chat platform that unifies multiple Large Language Models (LLMs) into a single interface. It connects to cloud provider APIs (OpenAI, Anthropic, Gemini, etc.) and local models (Ollama) simultaneously, allowing users to switch between providers mid-conversation.

**Core Philosophy:** One interface, any model. No lock-in, no simulated responses — every chat is a real API call to a real provider. (Production chats, that is: the test suite runs against a mock/test provider — `mainfiles/backend/providers/mock_provider.py` — so "every chat" does not cover test runs.)

### Key Features
- Multi-provider chat with live model discovery
- Real-time streaming responses (Server-Sent Events, canonical `response_event` protocol)
- Document upload + text extraction (PDF, DOCX, XLSX, code, etc.)
- Web search augmentation (DuckDuckGo out of the box, Tavily/Brave optional). DuckDuckGo tries the Lite POST first and falls back to the HTML endpoint (`html.duckduckgo.com/html/`, `result__a` + `uddg` redirect decoding) when Lite hangs, fails, or returns no parseable results, with a 10-minute per-process cooldown skipping Lite after a Lite failure; search errors chain the cause and name host + kind + status per endpoint attempted (never the query). The search client is proxy-safe (`trust_env=False` + explicit proxy — httpx 0.27.2 cannot parse `[::1]`/`[fd8b:…]` `no_proxy` entries) and honours the standard CA-bundle env vars (`SSL_CERT_FILE`, `REQUESTS_CA_BUNDLE`, `CURL_CA_BUNDLE`) as its TLS trust store; it sends browser navigation headers (no `br` — httpx cannot decode brotli) and retries DuckDuckGo's bot-check page (up to 3 attempts, backoff 1 s / 2 s) instead of reporting it as "no results" (OPT-6, 2026-12-08; measured live: research jobs that failed every run now complete with 8 sources / 8 learnings).
- In-app API key management (no server restarts)
- Conversation history with bucketed date grouping + rolling cross-session summaries
- Response Intelligence: intent/style classification, clarification gate, uncertainty hedging; output-quality eval harness (`response_intelligence/output_eval.py`, fixture-only checkers for layout, assumption, debugging, refactoring, minimal-edit, preservation, verified-vs-inference behaviours, plus the response-quality cluster: citation grounding/accuracy, uncertainty communication, facts-vs-recommendations, minimal disclaimers, no-repetition, output consistency, format preservation, evidence status) — test-time only, no production output gate. Tool results are semantically validated (`tools/result_validation.py`: the original 12 builtin tools — calculator recompute, web-search relevance/completeness, file-result path match, write/edit size and replacement counts, code/bash return shapes, image URL/media shape, code-map shapes, chart title/rows), wired into the executor so an invalid result is an error, never a good result. Per-tool result shapes are validated first (`tools/result_schemas.py`: a JSON Schema per builtin tool's successful result, all 90 covered) — a shape failure is flagged with a warning and the raw result is used, never an error, never a crash (SG-0393). Tool necessity is judged by one labelled eval set (`response_intelligence/tool_necessity_eval.py`, 94 cases, test-time only): need accuracy, tool-selection accuracy and zero false positives on the no-tool slice; the chat provider path executes model tool calls through `ToolExecutor.execute_planned` (parallel within a group, sequential across `reads` dependencies), retries transient failures only for read-only tools (max 2), interrupts in-flight tools on cancellation, and appends a tailored fallback message when a tool's external integration is unavailable (`tools/fallbacks.py`: web_search, generate_image, code_map). Research curation ranks by credibility and recency as well as retrieved text; research reports carry an automatic Evidence status section for conflicting or thin evidence. Ordinary Chat searches the web automatically when the request needs current information (`response_intelligence/current_info.py`, 48-case labelled eval, test-time only: detection accuracy 48/48, 0 false positives on the no-search slice); the search is surfaced to the user as a `web_search_auto` SSE event plus a note on the reply, and the `webSearchEnabled` account setting opts out. Research ranking is explicit and inspectable (`research/deep_research.py`: relevance up to +0.15, credibility, recency, primary-source preference; `compare_sources` names the best source per dimension with per-source rank reasons; `research_eval.py` pairwise eval 13/13 plus comparison 13/13, test-time only). Research reports gain an integrated Synthesis section (`synthesize_learnings`, grouped by claim/topic with all sources cited, keyword-recombined so no paragraph copies a source sentence; `measure_copy` flags >= 8-word verbatim runs). Chat behaviour is deterministic where it can be: deictic follow-ups resolve against the most recent substantive prior user turn (`response_intelligence/reference_resolution.py`, 24-case labelled eval 24/24, test-time only), and a completed stream that yields no visible reply is classified before saving (`response_intelligence/refusal.py`: content_filter / reasoning-only / empty-length / empty-reply notices, provider refusal text preserved verbatim) instead of saving a blank reply
- Paper / Ink theme system (light Paper default / dark Ink / system / high contrast / OLED black) — warm paper/chalk design tokens. Text contrast is WCAG AA (4.5:1 normal, 3:1 large/UI) in both themes, measured from computed styles: the light default accent is #8A4B12 (5.81:1 on chalk paper, computed from the token pair; earlier #96501A/#B8651B values are superseded), and small accent text on low-alpha accent tints (agent badge, reasoning-effort chip, active toggle pill) uses the darker `--accent-soft` step instead of the accent itself
- Extensible Skills system + skill packs
- Local authentication (scrypt password hashing, login lockout, forgot/reset flow)
- Ollama auto-detection and auto-start (Sangam launches `ollama serve` in the background if installed but not running)
- **Studio shell**: minimal sidebar (New chat, Search, profile), browser-style tabs, Inspector panel, Activity (run history)
- **One Sangam key gateway**: provider/local keys added once inside Sangam; other tools use one Sangam key + base URL against `/v1/models`, `/v1/chat/completions`, `/v1/embeddings`, `/v1/responses`, `/v1/messages` (+ `count_tokens`) and `/v1beta/models…` (budget-checked, PAT-auth)
- **Calendar / Email / Automations / Budgets**: recurrence + iCal/CalDAV calendar; IMAP inbox with drafts (never auto-sends); check-first automations; soft/hard spend caps with usage ledger
- **Mobile QR pairing**: opt-in same-Wi-Fi pairing, host approval, revocable device tokens (TLS optional, `LAN_REQUIRE_TLS` off by default); QR carries the best-ranked real LAN address (virtual/VPN adapters last, never loopback), pairing start refuses with plain steps when provably unreachable, and LAN mode on makes the next normal start bind Wi-Fi via a machine-local marker (LanGate toggle still enforced per request)
- **Knowledge graph**: unified graph of memories, docs, code, chats with provenance
- **Agent Hub**: custom agents with tools, approval policies, cost budgets, run history
- **Multi-agent Teams**: fan-out/fan-in with SSE streaming per specialist
- **Create Hub**: typed artifacts (docs, diagrams, code, HTML) with version history
- **Code Agent**: agentic coding (write_file/edit_file/run_bash) with approvals
- **Design**: UI prototype generation with sandboxed preview
- **Learning Mode**: teacher lessons + Socratic tutor
- **Automations**: scheduled agent tasks and chat messages
- **Routes & Combos**: keyword model routing, model chains, quotas
- **Model Compare & Arena**: parallel comparison, voting, leaderboard
- **Voice**: local-first TTS/STT with pluggable engines, plus deterministic local VAD, staged recording summarization, audio-language detection (engine-first, local stopword fallback), and voice->tool spoken answers; real-time two-way conversation needs a live real-time voice engine and is not implemented (SG-0676 BLOCKED)
- **Vision** (P1 vision cluster, SG-0688/0689/0692/0694/0695/0696/0697/0699): deterministic local analysis only — `backend/vision/` holds image structural facts (Pillow), DOM UI inventory (stdlib), multimodal part validation against recorded model capabilities, and ffprobe/ffmpeg video probe + timestamped frame inventory; `POST /image/analyze` and `POST /image/edit` (small mapped instruction vocabulary, engine-free Pillow ops); mp4 video upload as media kind `video` with `video_frames` / `video_summary` media-job kinds; capability-aware routing via `POST /routing/select` `required_capabilities` plus `vision` / `multimodal` presets. Open-ended visual interpretation, OCR, semantic frame content, general instruction-driven editing and live-model narrative summaries need a live vision/generation provider and are not implemented (BLOCKED)
- **Image Generation**: style presets with pluggable engines

---

## 2. Directory Structure

```
<repo root>/
├── Dockerfile / Dockerfile.all         # Docker builds
├── docker-compose.yml / docker-compose.all.yml
├── mainfiles/                  # Application code
│   ├── backend/                # FastAPI Python backend (imported as `backend.*`)
│   │   ├── main.py             # App entrypoint, lifespan, CORS, security headers, router mounts
│   │   ├── config.py           # Typed settings from .env (pydantic-settings)
│   │   ├── database.py         # Async SQLAlchemy engine + session factory (SQLite)
│   │   ├── models.py           # SQLAlchemy ORM tables
│   │   ├── schemas.py          # Pydantic request/response models
│   │   ├── api.py              # API facade — mounts handlers from api_routes/
│   │   ├── api_routes/         # 111 route modules (all listed in §3.4; 4 are helpers with no routes of their own: `chat_audio.py`, `chat_media.py`, `common.py`, `memory_access.py`)
│   │   │   ├── chat_stream_routes.py   # /chat/stream SSE pipeline
│   │   │   ├── code_agent_routes.py    # /agent/*, /code-agent/*
│   │   │   ├── crew_routes.py          # /crew/* (P3-16)
│   │   │   ├── learnings_routes.py     # /learnings/*, /code-graph/blast-radius (P3-15)
│   │   │   ├── agent_templates_routes.py # /agent-templates, /team-templates, /teams/export + import (P3-13)
│   │   │   ├── agent_mcp_routes.py     # POST /mcp/agents/{id} (P3-33)
│   │   │   ├── agents_routes.py        # /agents CRUD + run
│   │   │   ├── teams_routes.py         # /teams, /teams/run/stream SSE
│   │   │   ├── team_mailbox_routes.py  # /api/teams/{id}/mailbox + board + monitor, /api/crew/runs/{id}/monitor (P3-31)
│   │   │   ├── knowledge_routes.py     # /knowledge/graph, /knowledge/search, /knowledge/retrieve, /knowledge/ingest-url
│   │   │   ├── artifacts_routes.py     # /artifacts + versions
│   │   │   ├── automations_routes.py   # /automations CRUD + run-now
│   │   │   ├── automation_integrations_routes.py   # /api/automation-integrations CRUD + test
│   │   │   ├── compare_routes.py       # /compare, /arena/*
│   │   │   ├── prompt_ide_routes.py    # /api/prompt-ide/*, /api/prompts/{id}/versions (P3-32)
│   │   │   ├── voice_routes.py         # /voice/*
│   │   │   ├── image_routes.py         # /image/*
│   │   │   ├── learn_routes.py         # /learn/*
│   │   │   ├── quality_routes.py       # /quality/preview
│   │   │   ├── quality_loop_routes.py  # /api/quality-loop/* (P3-63)
│   │   │   ├── run_memory_routes.py    # /api/runs/{id}/summary, /api/runs/approaches, /api/memory/embedding-* (P3-64)
│   │   │   ├── team_pipeline_routes.py # /api/teams/pipeline/* (P3-65)
│   │   │   ├── gotify_routes.py        # /api/notifications/gotify/* (P3-66)
│   │   │   ├── hunt_campaign_routes.py # /api/hunt-campaigns/* + /api/memory/recall-with-mode (P3-67)
│   │   │   ├── typed_decisions_routes.py # /api/decisions/* (P3-68)
│   │   │   ├── spec_routes.py          # /spec/build, /spec/to-task
│   │   │   ├── spec_workflow_routes.py   # /projects/{id}/specs, /engineering/{id}/chain/* (P3-12)
│   │   │   ├── runs_routes.py          # /runs history
│   │   │   ├── settings_routes.py      # /user/settings
│   │   │   ├── memory_routes.py        # /memory*
│   │   │   ├── gateway_routes.py     # /gateway/*
│   │   │   ├── features_routes.py      # /features flags
│   │   │   ├── extensions_routes.py    # /extensions
│   │   │   ├── media_routes.py         # /media/*
│   │   │   ├── analytics_routes.py     # /analytics/*
│   │   │   ├── chats_routes.py         # chat CRUD, summary, feedback
│   │   │   ├── models_routes.py        # model catalogue
│   │   │   ├── providers_routes.py     # keys, refresh, /providers/status
│   │   │   ├── files_routes.py         # document upload
│   │   │   └── common.py               # SSE framing helpers
│   │   ├── auth.py             # Local auth (register, login, logout, sessions, CSRF, lockout)
│   │   ├── llm.py              # Provider facade — model resolution, streaming
│   │   ├── code_agent.py       # Agentic coding loop (write_file/edit_file/run_bash, approvals)
│   │   ├── code_graph.py       # AST code graph
│   │   ├── knowledge_graph.py  # Unified knowledge graph builder
│   │   ├── graph_provenance.py # Edge provenance (EXTRACTED/INFERRED/AMBIGUOUS)
│   │   ├── automations.py      # Automation scheduler
│   │   ├── spec_chain.py       # Spec → plan → tasks → coverage chain (the retired spec wizard.py retired)
│   │   ├── instincts.py        # Learned coding patterns (confidence-scored)
│   │   ├── gateway_config.py # smart gateway config
│   │   ├── feature_flags.py    # Runtime feature flags (persisted)
│   │   ├── domain.py / response_policy.py  # Response policy rules
│   │   ├── capability_orchestration.py  # Clarification gate
│   │   ├── response_events.py  # Canonical SSE event model
│   │   ├── response_intelligence/  # Intent/style classification
│   │   ├── response_quality/   # AI-slop cleanup + ADHD formatting
│   │   ├── response_postprocessor.py   # Uncertainty hedging
│   │   ├── context_manager.py  # Context truncation / token budgeting
│   │   ├── memory/             # Typed memory store (episodic/semantic/procedural)
│   │   ├── summarizer.py       # Rolling chat summarization
│   │   ├── security.py         # Fernet encryption (MASTER_KEY) + CSRF
│   │   ├── prompt_injection.py # Prompt-injection detection
│   │   ├── document.py         # File text extraction
│   │   ├── rag.py              # Document chunking + vector retrieval
│   │   ├── websearch.py        # Web search (DuckDuckGo/Tavily/Brave)
│   │   ├── analytics/          # Local-first analytics
│   │   ├── learn/              # Learning mode (lessons, tutor)
│   │   ├── image_gen/          # Image generation engines
│   │   ├── voice/              # TTS/STT engines
│   │   ├── mcp/                # MCP client
│   │   ├── extensions/         # Extension registry + versioned public contract (docs/extensions/CONTRACT.md v1.0.0; contract.py allowlists the stable import roots, examples/hello_extension.py is the worked example)
│   │   ├── skills/             # Skills registry, executor, packs
│   │   ├── teams/              # Multi-agent teams (streaming.py)
│   │   ├── tools/              # Tool-calling registry + executor
│   │   ├── ratelimit.py        # Rate limiting (+ ratelimit_redis.py)
│   │   ├── middleware/         # ASGI middleware
│   │   ├── migrations/         # Alembic migration scripts (verified mirror of the startup schema — see §3.2)
│   │   └── providers/          # Provider adapters + registry
│   │       ├── __init__.py / base.py / registry.py
│   │       ├── model_discovery.py / key_resolver.py
│   │       ├── fallback_chain.py   # Circuit breakers + quotas + fallback
│   │       ├── ollama.py / openai_compatible.py
│   │       ├── anthropic.py / gemini.py / nvidia.py
│   │       ├── litellm_fallback.py / compat.py / inaccessible.py
│   │       └── enhanced/       # Intelligent routing layer
│   ├── frontend/               # Static frontend (served via scripts/serve_frontend.py, gzip — OPT-8)
│   │   ├── index.html          # Single-page application HTML
│   │   ├── css/style.css       # Complete design system
│   │   ├── js/
│   │   │   ├── app.js          # Main bootstrap
│   │   │   ├── core/           # state.js, nav.js, jobs.js
│   │   │   ├── shared/         # 59 modules (http, markdown, settings_store, i18n, terminal, …)
│   │   │   └── ├── features/       # 113 files in 37 feature areas (agents, knowledge, create, …)
│   │   ├── assets/logo.png     # Sangam brand logo
│   │   └── package.json        # {"type": "module"} for node --check
│   ├── config/
│   │   ├── providers.yaml      # Reference provider registry (docs only)
│   │   └── skills/             # Skill definitions (SKILL.md files)
│   ├── history/                # SQLite database (sangam.db)
│   ├── uploads/                # Uploaded file storage
│   └── logs/                   # Rotating application logs (loguru)
├── tests/                      # Unified test tree (655 `test_*.py` files: 649 top-level, 4 integration/, 1 manual/, 1 fixture project — count from `scripts/count_docs_numbers.py`)
│   ├── conftest.py             # Shared fixtures
│   ├── integration/            # HTTP-level API tests
│   ├── e2e/                    # Playwright golden paths
│   └── test_*.py               # Unit tests per module
├── scripts/                    # check_frontend_modules.mjs, quality.sh, e2e_walkthrough.py, …
├── start.py                    # Launcher: venv, deps, env, then both servers
├── start.bat / start.sh        # One-command start (Windows / Unix)
├── .env / .env.example         # Environment configuration
├── pyproject.toml              # Ruff, mypy, pytest, coverage, bandit config
├── requirements.txt            # Python dependencies
├── README.md                   # Project README
└── ARCHITECTURE.md             # This file
```

## 3. Backend Architecture

### 3.1 Technology Stack

| Layer | Technology | Purpose |
|-------|-----------|---------|
| Web Framework | **FastAPI** (0.141) | Async REST API with auto-docs |
| ASGI Server | **Uvicorn** (0.34) | Production-grade Python ASGI server |
| Database | **SQLite + aiosqlite** | Local persistence, zero config |
| ORM | **SQLAlchemy 2.0** (async) | Type-safe database access |
| Validation | **Pydantic v2** | Request/response validation |
| LLM Client | **LiteLLM** (1.56) | Unified API for 100+ LLM providers |
| HTTP Client | **httpx** (0.27) | Async HTTP for model APIs + web search |
| Logging | **loguru** | Structured logs to stdout + rotating file (`mainfiles/logs/app.log`) |

### 3.2 Application Lifespan (`main.py`)

```python
@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    (BASE_DIR / "history").mkdir(parents=True, exist_ok=True)
    (BASE_DIR / "logs").mkdir(parents=True, exist_ok=True)
    await init_db()       # Create all SQLAlchemy tables
    yield
    _cleanup_ollama()                  # Terminate auto-started Ollama, if any
    await close_rate_limit_store()     # Close Redis connection, if any
```

The lifespan handler runs on startup:
1. Creates the `uploads/`, `history/`, and `logs/` directories if missing
2. Runs `Base.metadata.create_all` to create all database tables, then applies the idempotent startup migrations (`_add_missing_columns`, `_rebuild_provider_keys_pk`) that bring existing databases up to the current schema
3. Warms the FastAPI route materialisation (Phase 2B batch OPT-3, D-OPT3-2): iterates `app.router.routes` and calls `effective_candidates()` (+ `effective_low_priority_routes()`) on each `_IncludedRouter`, so the first request after startup no longer pays the ~1.8 s lazy materialisation of ~580 routes (FastAPI 0.141.1). Best-effort, guarded by `hasattr` checks so a future FastAPI version degrades to the old first-request behaviour instead of failing startup. Lifespan grows by the warm-up (~0.2 s → ~2.1 s); the work moves, it is not removed.
4. Starts the Ollama status refresher (OPT-3, D-OPT3-3): a background task probes Ollama immediately and every 30 s, caching the status string; `/health` serves only the last-known cached value (initial `"unknown"`), never blocks on a probe — this also removes the blackhole tail-risk of a firewall that stalls the probe for the full 2 s timeout on every uncached call. The task is cancelled on shutdown.

On shutdown it terminates an auto-started Ollama child process and closes the rate-limit store.

Startup imports are lazy (OPT-3, D-OPT3-1): `import backend.main` costs ~2.9 s, down from ~6.1 s — litellm is deferred inside `providers/{anthropic,gemini,litellm_fallback}.py` (function-level import at the single `acompletion` site + PEP 562 `__getattr__`, so existing `backend.providers.<module>.litellm.acompletion` patches keep working), chromadb is deferred in `rag.py` / `memory/store.py`, and the format libraries (pandas, openpyxl, docx, pptx, pypdf, pytesseract/PIL) are deferred in `document.py` via `__getattr__` + an explicit `_lazy()` helper that preserves the module's patchable surface (`OCR_AVAILABLE, PdfReader, PdfReadError, Image`-as-module, `Presentation, DocxDocument, pytesseract, pd, openpyxl`) — bare global lookups inside functions do NOT consult module `__getattr__`, which is why the helper exists. RSS at idle roughly halves (~340 MB → ~171 MB). The first chat turn after a restart used to be slower (deferred imports landed there, 2.5–4.2 s vs 1.5 s); WB-STARTUP (2026-12-16) prices the turn from the bundled table and warms LiteLLM/Chroma/tiktoken in the background, so the first chat no longer imports all of LiteLLM before the first token (measured 5–6 s → 0.6 s after warm). One side effect the lazy litellm import removed: importing litellm used to set `TIKTOKEN_CACHE_DIR` to its bundled tokenizers dir (which ships the cl100k_base BPE every model uses); `context_manager._ensure_tiktoken_cache_dir()` now restores that pointer without importing litellm (via `importlib.util.find_spec`), called first inside `_get_encoding_for_model` — without it the first turn would try an unbounded network download of the BPE and hang behind a blackholing firewall. Per-request, `user_preferences` is read once per chat turn via `get_user_preference()` in `api_routes/common.py` (cached on `request.state`, detached shallow copy — never `db.expunge`, which broke callers mutating the held row); project import is one Core executemany instead of 2,000 ORM appends (in-process 193 ms → 57 ms). Phase 4 P4-G7 (2026-12-11) deferred the last three single-use heavy imports the same way — tenacity (skill retry loop), PIL (OpenRouter image decode), numpy (voice VAD) are function-local, pinned by `tests/test_p4_g7_cold_start.py`; spawn-to-first-`/health` median ~5.15 s → ~4.80 s on the build machine, remaining cost being 904-route registration breadth. Phase 10 P10-PERF (2026-12-13) attacked that breadth without deferring route registration: cProfile showed ~46% of the ~5.3 s CPU `import backend.main` was FastAPI building 2,836 route/dependency `ModelField`s for only 817 distinct field definitions (the auth dependency's `authorization` header field alone was rebuilt 1,179 times, once per authenticated route), each with a fresh pydantic `TypeAdapter`. `backend/field_adapter_cache.py` (installed first thing in `backend/api.py`, guarded like the P9-PERF route-match cache, kill switch `SANGAM_FIELD_CACHE=0`) shares one stateless `TypeAdapter` per distinct (mode, config, annotation, metadata, attributes) definition — each field keeps its own `field_info` — and caches typed signatures per dependency callable. Measured interleaved A/B (5 fresh processes each, contended VM): import CPU median 5.35 s → 4.32 s (−19%), peak RSS 149.1 → 144.3 MB, spawn-to-`/health` wall median 6.34 s → 5.52 s; OpenAPI document byte-identical with the cache off vs on (2,367,112 bytes, same SHA-256), route count unchanged by the cache (1,294 on the P10-PERF branch base; 1,300 after the Phase 10 Wave 1 merges). Deferred route registration landed as a measured slice in Phase 27 P27-PERF (`backend/lazy_routes.py`): 30 route modules (271 routes) register on first request to their prefix plus background preload, leaving 987 eager routes at import (111 route modules and 182 SQLAlchemy tables at Phase 27 close); import CPU median 3.88 s → 3.29 s interleaved, OpenAPI canonical byte-identical, no shadowing proven, `SANGAM_LAZY_ROUTES=0` restores eager registration. Phase 28 P28-PERF extended lazy registration to 53 modules / 584 routes (674 eager; import CPU median 4.21 s → 3.63 s interleaved, OpenAPI byte-identical, no-shadow proven both orders). Phase 29 P29-PERF extended it to 72 modules / 789 routes (469 eager) by resolving re-exported handler names through a module-level `__getattr__` in `backend.api`, Phase 30 P30-PERF to 77 modules / 855 routes (405 eager; import CPU median 3.575 s → 3.380 s interleaved, OpenAPI byte-identical, no-shadow proven both orders), and Q3-QUALITY (2026-12-16) to 79 modules / 916 routes (notebooks + agents; 344 eager; import CPU median 2.50 s → 2.41 s interleaved, OpenAPI byte-identical). Phase 31 P31-PERF extended it to 84 modules / 1,037 routes (233 eager shared, 7 eager public; import CPU median 2.517 s → 2.450 s interleaved, OpenAPI byte-identical for the lazy slice), and Phase 32 P32-PERF to 90 modules / 1,132 routes (170 eager shared, 2 eager public; import CPU median 2.522 s → 2.176 s interleaved, OpenAPI byte-identical for the lazy slice), Phase 33 P33-PERF to 94 modules / 1,169 routes (147 eager shared, 2 eager public; import CPU median 2.244 s → 2.215 s interleaved, OpenAPI byte-identical), and Phase 34 P34-PERF to 98 modules / 1,220 routes (97 eager shared, 1 eager public; fit+models and run_memory+runs dependency-ordered pairs; import CPU median 2.238 s → 2.049 s interleaved, peak RSS −2.1 MB, OpenAPI byte-identical), Phase 35 P35-PERF to 100 modules / 1,267 routes (51 eager shared, 0 eager public; projects helpers in light `backend.project_access`, providers public `/api/health` is not the readiness probe; import CPU median 2.350 s → 2.152 s interleaved, peak RSS −2.3 MB, OpenAPI byte-identical), and Phase 36 P36-PERF to 102 modules / 1,281 routes (37 eager shared, 0 eager public; media helpers in light `backend.media_store`, media-job executor imported at call time by `tools.builtin`; import CPU median 2.249 s → 2.204 s interleaved, peak RSS −0.6 MB, OpenAPI byte-identical). Phase 37 P37-PERF kept the eager route set at that first-paint floor and deferred what table registration / package re-exports dragged in instead: the Habit tables moved from the 348 KB `backend.everyday` to light `backend.habit_models` (identical re-exports, both registration lists), and the `backend.learn` / `backend.memory` package inits resolve public names lazily (PEP 562, cached identical objects; memory's table-bearing submodules register explicitly, still 184 tables at import) — everyday, learn classmates/scenario/scoping/slides (+ `multimodal_rag`), and memory benchmark/consolidation/consolidate_observations/extract_llm/pinned/visibility no longer compile at import (import CPU median 2.254 s → 2.229 s interleaved over 15 pairs, noisy; peak RSS −1.0 MB, 15/15; OpenAPI byte-identical). Cold start is still breadth-bound on the 37 eager core routes, but the launcher now waits patiently (180 s readiness) and opens the browser by itself when ready (WB-STARTUP), so a slow cold start is messaged, not a failure. P30-PERF also swept every stored `*_json` blob reader: a deeply nested stored value now degrades like an unparseable one (RecursionError-guarded, AST-pinned) instead of 500ing the read. P22-PERF (2026-12-14) stripped the alias attributes pydantic drops for a standalone field from the adapter cache key (849 → 649 adapters at import, kill switch `SANGAM_ADAPTER_ALIAS_CACHE=0`) and cached `get_path_param_names` by path (`SANGAM_PATH_PARAM_CACHE=0`); import CPU median 3.98 s → 3.91 s interleaved, OpenAPI byte-identical.

#### Robustness: corrupt database-stored JSON (stabilisation batch 6, 2026-12-06)

Database columns that hold JSON (`*_json`, `settings_json`, `tags`) are normally written by the app, but a corrupt, hand-edited or legacy row must never 500 a read. The one guarded pattern is `backend/jsonutil.py::loads_or(raw, default)` — `json.loads` wrapped in `try/except (ValueError, TypeError)`, returning the caller's default on corrupt input, on empty input, or when the parsed value is not the promised shape (dict vs list) — the same exception types and fallback shape as the older inline guards (`agents_routes.py`, `chat_stream_routes.py`). Degraded behaviour is decided per site: read/list views degrade to the empty default and the row stays visible; content-extraction endpoints where the corrupt blob *is* the content (data-analysis artifact/report/CSV download, media-job approve, a corrupt run spec in the background runner) fail that one read with a named 422 (or a failed run with a named error), never an unhandled 500 and never a fabricated empty artifact; the stream route skips a corrupt media listing and keeps streaming instead of killing the SSE stream mid-response. Uploads: a malformed (non-numeric or negative) `Content-Length` header is a client error — 400 — while an oversize declared length stays 413, both before any body bytes are read (the read-based `max_bytes + 1` cap is the backstop). `tests/test_stab6_robustness.py` pins the behaviour with rows corrupted directly in the scratch DB. Deliberately out of scope: `json.loads` on non-DB values (LLM output, provider SSE frames, request bodies, file reads) and the hook-queue/phone-store persistence — `_queue()`/`_phone_store()` in `deep_routes.py` still build a fresh in-memory store per call, so a phone token issued by one call is unknown to the next call's store (consume answers 400 "unknown token"); backing the stores with the now-existing `hook_approvals`/`phone_approval_tokens` tables is a separate batch.

#### Database schema and migrations

There is one schema story. The live path is startup migration: `init_db` (`mainfiles/backend/database.py`) runs `Base.metadata.create_all` for fresh databases, then `_add_missing_columns` (ALTERs for columns added after a table already exists) and `_rebuild_provider_keys_pk` (composite `(provider_id, user_id)` PK) for existing databases. Every model change that affects an existing database needs its column in `_add_missing_columns` (or a rebuild) — `create_all` alone never alters an existing table.

The Alembic chain (`mainfiles/backend/alembic.ini`, `migrations/env.py`, `migrations/versions/`, 77 revisions, single head `f17spd1a2b3c4` (fix round 17 speed indexes; fix round 16 speed indexes; fix round 7 model-benchmark owner scope; fix round 6 ToolPermission unique index with safest-first dedupe; fix round 5 secret-at-rest column widths; fix round 3 undo `updated_at`; Phase 48 P48-NIGHT night_items/night_reports + P48-UNDO undo_journal; Phase 47 P47-TELLING telling_events; Phase 32 P32-AUTO-AGENT idempotency claims; Phase 30 P30-AUTO-AGENT budget reservations; Phase 22 P22-AUTO-AGENT automation run-lease columns; Phase 19 P19-AUTO-AGENT automation idempotency indexes; Phase 17 P17-CAPABILITY habits table; Phase 15 P15-PERF email folder-count covering index; Phase 13 P13-PERF history/chat-list indexes + derived trigram `messages_fts` with sync triggers, mirrored from `database.ensure_perf_indexes`; the P15 opt-in files/email FTS derived tables exist only when `SANGAM_FILES_FTS`/`SANGAM_EMAIL_FTS` is on and are created/dropped by `ensure_perf_indexes`, never by a revision; Phase 8 P8-AGENT-2; Phase 7 P7-18 ledgers; Phase 5 P5-C added `engineering_pipelines.user_id`, nullable, legacy rows ownerless-readable)) is a verified mirror of the same schema, not a second live path: `alembic upgrade head` on an empty database must produce exactly the `create_all` schema — table/column sets, NOT NULL/PK flags, indexes and foreign keys — enforced by `tests/test_alembic_chain.py`. New schema changes must land in both places (model + startup handling, plus a new Alembic revision). `env.py` imports `backend.api` so its `target_metadata` is the full 188-table metadata (measured 2026-12-17 at Phase 48 close by `scripts/count_docs_numbers.py`; 133 at Phase 6 close, 162 at Phase 7 close, 180 at Phase 8 close — see §15); `alembic revision --autogenerate` against a fully upgraded database must be empty. Startup never runs Alembic, and no database is ever stamped automatically: for a database built by `create_all`, `alembic stamp head` is the documented way to adopt Alembic tracking. History: the chain was broken until stabilisation batch 1 (2026-12-06) — revision `d4e5f6a7b8c9` existed twice and the chain was forked with 3 heads; the arena revision was re-issued as `fa40fdcf16c8`, the chain linearized, and a catch-up revision (`ee0d4b2b6eb5`) closed the ~67-table gap to `create_all`. The rename was safe: no database had ever recorded a revision (the only database in the repo had an empty `alembic_version` table). Stabilisation batch 6 (2026-12-06) closed the last known gap of the same kind: `hook_approvals` and `phone_approval_tokens` were defined in `hook_monitor.py` / `phone_approval.py`, which `deep_routes.py` imported lazily inside handlers, so startup `create_all` never created them (80 tables, not 82) — both modules are now imported at the top of `deep_routes.py` and explicitly in `database.init_db`/`reset_db`, and revision `668a2ccbe121` creates the two tables in Alembic (including the `token_hash` unique index); the chain test's fresh-DB builder imports both modules too, so the 82-table set is the deterministic startup set.

### 3.3 CORS Configuration

```python
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.ALLOWED_ORIGINS,  # ["http://localhost:5500", "http://127.0.0.1:5500", "http://localhost:3000"]
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

The CORS middleware allows the frontend (running on port 5500) to call the backend (port 8001). Additional middleware stacks on top of CORS (request order): `RequestIDMiddleware` → `RequestLoggingMiddleware` → `SecurityHeadersMiddleware` (CSP, `X-Frame-Options`, HSTS in production) → `RateLimitMiddleware` → CORS → CSRF validation. Phase 14 P14-STRESS added the global request-body cap (`middleware/body_limit.py`, innermost: ordinary routes 8 MiB, recorded large tier 40 MiB for imports/chat/gateway/office content, multipart at the upload cap + overhead; plain-language 413, chunked counted while streaming). Phase 5 P5-B added selective JSON gzip (`middleware/json_gzip.py`: materialised/streaming JSON ≥1 KB, SSE byte-for-byte untouched) and a shared SSL context (`backend/http_client.py`: one cached `httpx.create_ssl_context()` for all outbound clients — per-client CA-bundle reload cost ~27 ms per construction and dominated `/api/models`). LAN deployments add explicit origins via `SANGAM_EXTRA_ORIGINS`; `create_app()` deduplicates them and drops any entry containing `*` (2026-12-05, SG-0152) — a wildcard in the env var can never open CORS to every origin.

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
| `deferred_routes.py` | Deferred gaps (Phase 8 P8-GAP-2): quick notes + share-note + activity feed (`/quick-notes*`, `/activity`, public `/notes/shared/{token}`), CalDAV accounts/sync (`/caldav/accounts*`), opt-in telemetry export (`/telemetry/*`); external sends recorded in the egress ledger, secrets write-only |
| `eval_depth_routes.py` | Eval/model depth (Phase 8 P8-EVAL-2): temperature fitting (`/eval-suites/{id}/temperature-fit`), per-skill CI gate, corpus import, visual-vs-text fixture benchmark, preview-template gallery, trained-model/LoRA registry (`/eval-depth/*`); no training or live benchmark claims |
| `eval_suites_routes.py` | Eval suites (Phase 8 P8-EVAL-1): suites/cases/runs/judges/gates/calibration/proposals (`/eval-suites/*`), owner-scoped; model calls only on an approved suite with an explicit run request; P36 run/evaluate/draft exactly-once intent claim + global budget reservation (judge calls count toward the run cap), per-proposal evaluate mutex, conditional proposal transitions, stored replies secret-scrubbed |
| `life_routes.py` | Private life data (Phase 8 P8-LIFE-1): owner-scoped manual records — reminders/money/shopping/places/health (`/life/entries*`), deterministic summary + JSON export (`/life/summary`, `/life/export`), due-reminder notifications, safe calculator + unit converter (`/life/calculate`, `/life/convert`); no connected accounts or purchases |
| `everyday_routes.py` | Everyday tools (Phase 17 P17-CAPABILITY): PDF merge/split/rotate/shrink, JSON/CSV/XML tidy+check, password maker, bill splitter — stateless, nothing stored — plus owner-scoped habits (`/everyday/*`); P18-EVERYDAY adds loan/GST/discount/currency-at-user-rate, dates/age, text tools, colour contrast, photo shrink-to-KB (metadata stripped); focus timer + QR client-side; no AI, no network |

`api.py` re-exports every handler so `backend.main` mounts `router`/`public_router` from one stable import surface, and tests can patch `backend.api.*` as before. Where handler names collide across route modules (`get_run`/`list_runs`/`create_run`), the historically surviving unqualified binding is preserved and every shadowed handler is also exposed under a qualified alias (`runs_get_run`, `security_list_runs`, `data_analysis_create_run`, …) — Phase 6 P6-A; route registration is by decorator side effect and unaffected.

---

## 4. Frontend Architecture

### 4.1 Single-Page Application

The frontend is a vanilla JS SPA served as static files. There is no build step, no framework — just HTML, CSS, and JS loaded directly.

**Libraries (vendored — stabilisation batch 8, 2026-12-07, D-STAB8-2):** the app
used to load its rendering libraries from cdnjs/jsdelivr at runtime, so an
offline first load lost code highlighting, math, diagrams, and the DOMPurify
sanitizer. The exact same versions are now vendored verbatim under
`mainfiles/frontend/js/vendor/` and pinned by SHA-256 in
`scripts/vendor_manifest.json` (verified by
`scripts/vendor_frontend_libs.py --check` and
`tests/test_stab8_vendor_libs.py`); there is no CDN dependency left in the
shipped frontend. Fonts and icons were already self-hosted.

| Library | Version | Purpose | Source |
|---------|---------|---------|--------|
| Font Awesome | 6.5.1 | Icons (free tier) | Self-hosted (`assets/fontawesome/`) |
| Fonts (Sora / Inter / JetBrains Mono) | — | Display / body / code | Self-hosted (`assets/fonts/fonts.css`) |
| Highlight.js | 11.11.0 | Code syntax highlighting | Vendored (`js/vendor/highlight.min.js` + `js/vendor/highlight/*.min.css`; themes github-dark/github at 11.11.0, atom-one-dark/nord at 11.9.0 — the versions the app used from CDN) |
| Marked | 15.0.7 | Markdown → HTML rendering | Vendored (`js/vendor/marked.min.js`) |
| DOMPurify | 3.2.4 | HTML sanitization | Vendored (`js/vendor/purify.min.js`) |
| KaTeX | 0.16.9 | LaTeX math rendering (SRI integrity hashes kept — now on the dynamic loader, see below) | Vendored (`js/vendor/katex/` — JS + CSS + 60 font files; the CSS's relative `fonts/...` URLs are preserved) |
| Mermaid | 10.6.1 | Diagram rendering (on-demand Preview button) | Vendored (`js/vendor/mermaid.min.js`) |

**Frontend performance (Phase 2B batch OPT-8, 2026-12-08):** the static server
is `scripts/serve_frontend.py` (stdlib-only `ThreadingHTTPServer` + gzip,
brotli when installed; compressible types only, files ≥ 1 KB, `Vary:
Accept-Encoding`, `no-store` on `index.html`, `Last-Modified`/304
preserved), launched by `start.py` instead of plain `python -m http.server`
— first load 6.37 MB → 0.78 MB static-only (60 requests), 6.55 MB → 0.86 MB
full-stack. Mermaid and KaTeX are lazy: no eager tag in `index.html`;
`shared/markdown.js` `ensureMermaid()` / `ensureKaTeX()` load them on first
use (one shared in-flight promise each, SRI kept for KaTeX, CSS injected on
first math use); `renderMermaidSvg` awaits the loader, `enhanceMath`
upgrades equations in place once KaTeX lands (source text is the fallback).
`auto-render.min.js` is not loaded at all — no `renderMathInElement`
caller exists. `GET /api/features` is deduped by `shared/features.js`
`getFeatures()` (one shared in-flight request + cache, 7× → 1 at startup;
toggle POSTs seed the cache from their response). `assets/logo.png` is
256×256 (20 KB, was 1024×1024 / 1.4 MB). The remaining first load is
dominated by woff2 fonts (~430 KB of 862 KB, already compressed). No
FastAPI `GZipMiddleware` (frontend is a separate static process; SSE +
gzip is a flushing risk) and no brotli dependency (module not installed;
gzip captures the win). DCL is contention-dominated on the dev VM and is
not claimed as a win — transfer bytes, request count, and JS heap are the
measured metrics (probe: `~/workspace/sangam-optimise/opt8/`).

**Vendor update procedure** (D-STAB8-4): bump version + URL in
`scripts/vendor_manifest.json`, run
`scripts/vendor_frontend_libs.py --refresh` (downloads, writes the new hashes,
prints them for review), commit manifest + files together; the test then pins
the new hashes. `scripts/vendor_frontend_libs.py --download` restores the
vendored tree from the pinned URLs — this is also the recovery path for the
binary KaTeX fonts (`js/vendor/katex/fonts/*.woff2|*.woff|*.ttf`, 60 files,
~1.0 MB), which the GitHub connector snapshot push cannot carry (UTF-8 only):
a snapshot push must exclude them, like the e2e visual-baseline PNGs.
**CSP:** the markdown pipeline CSP injected by `markdown.js`
(`getMarkdownCSP`) is `script-src 'self' 'unsafe-inline'; style-src 'self'
'unsafe-inline'; font-src 'self' data:` — no CDN origin remains. The server
CSP in `main.py` still allows `cdnjs.cloudflare.com` deliberately (D-STAB8-5):
that header also governs user-authored design previews served via
`/api/designs`, which may legitimately load CDN libraries. **Service worker**
(`sw.js`, cache `sangam-v3`): the old CDN URL patterns are gone — same-origin
vendored files are cached by the origin branch like any other asset. Note the
pre-batch-8 service worker never actually cached CDN responses (it only
cached same-origin responses), so the CDN patterns bought no offline fallback
at all. **Known dead theme:** highlight.js ships no top-level
`dracula.min.css` at 11.9.0 or 11.11.0 (only `base16/dracula`), so the old
`CODE_THEME_URLS['dracula']` URL 404'd on both CDNs and the theme never
worked; the entry is removed, not vendored (the settings UI only offers
auto/github/github-dark in any case).

### 4.2 Layout Structure

```
┌──────────┬──────────────────────────────────────┬────────────┐
│ SIDEBAR  │  TAB STRIP                            │ INSPECTOR  │
│ (minimal,│  [Chat*] [Overview] [Work] ... [+]    │ (right,    │
│ D-SB-12..│                                       │ Ctrl+Shift │
│ 15)      │  ACTIVE TAB CONTENT                   │ +I)        │
│ New chat │  (chat, destination page, feature     │ contextual │
│ Search   │   tab, etc.)                          │ details    │
│ History  │                                       │            │
│ Profile  │                                       │            │
│          │  COMPOSER (chat tab only)             │            │
│          │  [Attach] [Textarea] [Send] [Mode]    │            │
│          │  [Tools] [Tune]                       │            │
└──────────┴──────────────────────────────────────┴────────────┘
```

The sidebar is minimal (sidebar minimal, D-SB-12..D-SB-15): brand (plain,
non-interactive), New chat, the Search-chats field (Filters funnel docked
in it), the chat history, and the profile row — three buttons total. The
five top-level destinations (Overview first, then Work, Create, Knowledge,
Library; `core/nav.js` `NAV_ITEMS` is still the registry) open from the
command palette (`Ctrl+P`, "Open …") and the top-bar workspace tabs, not
from the sidebar — the rail that rendered them is gone. Chat lives in the
pinned tab. Settings lives in the palette (`Ctrl+,`) and the profile popup
(Preferences, Account Settings — plus Usage and Keyboard shortcuts,
D-SB-19), not in the sidebar. Notifications live in the palette ("Open
notifications", D-SB-14); the mobile topbar keeps its own bell. The
**chat-focused sidebar** provides searchable history, New Chat, profile
actions, and width resize via the `#sidebarResize` separator. Since
Phase 23 (P23-UI-COMPACT) one toggle button outside the sidebar
(`#sidebarToggle`, "Close sidebar"/"Open sidebar", `aria-expanded`)
opens/closes it on desktop — the choice is remembered, the old 60 px
collapsed rail stays gone, and on phones the same system drives the
drawer; the sidebar content law above is unchanged. The main chat tab is pinned and never
closes. Clicking a destination sub-tab, palette action, or slash
command for a surface that is already open focuses the existing tab instead of
opening a second one (Phase 2C REF-10, D-REF-16: focus, never duplicate). The
Inspector (right panel) shows contextual details. Runs tracks background jobs
(live runs + run history).

#### Information-architecture map (Phase 2C REF-14)

One canonical home per job (Phase 2C §4 principle 1): every other appearance
is a labelled link to it, never a second list. Counts below are all from
`scripts/count_docs_numbers.py` (top-level destinations, destination sections,
Settings categories/sections — the same pinning as the feature-tab count).

| Top-level destination | Opens | Contains |
|-----------------------|-------|----------|
| **Overview** | `home` | Recent chats/jobs, suggestions, setup banner — the front door (Phase 2C REF-10, OQ-1). Polish round (2026-12-09, D-POL-14 variant B): one combined empty state when recent work and attention are both empty, plus an Explore Sangam row (Knowledge / Library / Settings) filling the page bottom. |
| **Work** | `work.*` | 12 sections (plain-language labels, Phase 8 P8-UI-1; ids unchanged): Agents, Code, Workflows, Activity, Saved outputs, Security, Engineering, Calendar (P7-8), Email (P7-9), Automations (P9-EXIST), Quality & checks, Night work (P49-NIGHT). |
| **Create** | `create.*` | 10 sub-views (P7-UI-2 de-nested Pipeline/Diagrams/Writing/Motion grouping; primary + More; P10-DESIGN added Poster): Documents, Image, Voice, Design, Poster, Media, Data, Diagrams, Writing, Motion. |
| **Knowledge** | `knowledge.*` | 12 tabs, content first, utilities last (refine-other-tabs, D-TAB-2/3/4; P3-15 adds Learnings; P3-38 adds Watched folders): Graph, Memories, Learnings, Files, Research, Projects, Notebooks, Learn, Memory tools, Workspace pack, Crawl, Watched folders. |
| **Library** | `library.*` | 5 tabs: Skills, Tool servers, Extensions, Prompts, Reference. |
| **Chat** (pinned tab, not a destination) | `main` | Streaming chat with the composer, every provider, RAG, web search, voice, images, multi-model compare, Council mode, agent and team runs. |

Settings is not a destination — it lives in the command palette ("Open Settings", `Ctrl+,`) and the profile popup (Preferences → General, Account Settings → Privacy & Data; sidebar minimal, D-SB-13/19) and opens `settings.*`: 12 categories × 34 custom sections (Provider API keys, Model catalog, Doctor, Usage, Budgets (P7-3), Security — tokens/2FA/Sangam key (P7-2/P7-4), Distribution (P7-14), Model Fit, Evaluation tasks, Telling you things (P47-TELLING), Push notifications, Backups, Privacy/Egress + Inspector ledgers (P7-18), …; P7-UI-2 decomposed Settings into grouped sections).

One-router tab model (polish round, D-POL-6): every *feature* entry routes through `openToolTab` — palette, slash `/runs` `/agents` `/workflows`, home "Open Runs", inspector "Open Runs", palette "Open Runs". `showToolSection` is only for destination-*internal* sections (Settings categories, Knowledge Learn `study`, Usage). In-hub cross-links (e.g. Runs home "See X in Y", agents hub → Runs) stay `showToolSection` — destination-internal navigation.

**Feature tabs — 30** (`features/tabs/features.js`, one registry; a feature tab
opened from inside a destination focuses that destination's section):

| Destination | Feature tabs |
|-------------|--------------|
| Work (12) | Agents, Code, Workflows, Activity, Saved outputs, Security, Engineering, Calendar, Email, Automations, Quality & checks, Night work |
| Create (9) | Documents, Diagrams, Image, Voice, Design, Poster, Media, Multi-step media, Data |
| Knowledge (3) | Files, Research, Projects |
| Settings (1) | Models |
| Library (5) | Skills, Tool servers, Extensions, Prompts, Reference |

**Knowledge vs Library, stated once** (D-REF-10): Knowledge is the user's own
material — "Your own material — memories, files, research, projects,
notebooks." Library is reusable tools and reference — "Reusable tools — skills, MCP servers,
extensions, prompts, reference catalogue." (D-TAB-4: the Reference catalogue moved from
Knowledge to Library — it is reference documentation for MCP servers and AI app
patterns, not the user's own material.) Each destination shows its one-line subtitle under its
heading.

### 4.3 Module Organization

The frontend uses a **feature-based module structure** under `frontend/js/` — each
feature owns its own DOM, state, and logic. 197 modules total (verified by
`scripts/check_frontend_modules.mjs` — every file parses + links; the table
below names the feature areas, not every file). (History: FIN-2 added the
112th, `shared/saved_themes.js`; Phase 3 P3-6 added the 113th,
`features/create/writing_studio.js`; Phase 7 brought the total to 137 —
1 `app.js` + 3 `core/` + 99 `features/` + 27 `shared/` + 7 `vendor/`, measured 2026-12-12 at the P7-19 milestone.)

**Core** (`js/core/`):
| Module | Responsibility |
|--------|----------------|
| `state.js` | Central signal store — `[get, set]` pairs for providers, models, chats, messages, selectedModel, temperature, maxTokens, reasoningEffort, webSearchEnabled, settings, etc. Also `createComputed` / `createSyncedSignal` helpers |
| `nav.js` | Compatibility hook for future tool navigation; the current UI keeps the sidebar focused on chat history |
| `jobs.js` | Background job tracking for Runs |

**Shared** (`js/shared/`):
| Module | Responsibility |
|--------|----------------|
| `constants.js` | `DEFAULT_SETTINGS`, `CHAT_BUCKETS`, `STORAGE_KEYS`, provider color/label maps |
| `http.js` | `apiFetch`, `apiGet/apiPost/apiPut/apiDelete`, `streamChatCompletion`, `parseSSE` |
| `markdown.js` | Streaming-safe markdown → HTML (marked + highlight.js + KaTeX). `enhanceTables()` scopes single-row headers (`scope="col"`) and converts a first body column to `<th scope="row">` only when the table is conservatively label-like: single-row header, at least two columns and body rows, uniform grid, no spanning, non-empty non-numeric/date-like first column, non-numeric label header (all-or-nothing per table; single-row key-value, headerless and numeric-first-column tables stay unscoped). |
| `toast.js` | Toast notifications |
| `utils.js` | `escapeHtml`, `formatDate`, `debounce`, etc. |
| `settings_schema.js` | Typed settings schema (12 categories, 175 settings); full labels/descriptions load lazily with the Settings page (Phase 43) |
| `settings_core.js` | Generated eager slice of the schema (key/type/default/option values, `scripts/generate_settings_core.mjs`; do not edit by hand) so first load skips the full schema |
| `settings_store.js` | Settings persistence (server-backed via `/api/user/settings`) |
| `runlog.js` | Shared live execution log (agent steps, tool calls) |
| `terminal.js` | Terminal viewer (`createTerminalViewer`): scrollable log region with per-line out/err kinds, ANSI + control-character stripping, error highlighting, search with match count, Copy visible, Clear, auto-scroll unless scrolled up, 2000-line cap with dropped-lines note; used by the Code Agent run log (2026-12-05) |
| `focus_trap.js` | Focus trap utility for modals (a11y) |
| `i18n.js` | `t()` + `setLang()` — all 22 scheduled Indian languages in the picker (12 + English full core catalogue, 10 core packs with English fallback; further i18n held by owner) |

**Features** (`js/features/`):
| Module | Responsibility |
|--------|----------------|
| `auth/` | Login, register, forgot/reset password, session check, logout |
| `chat/` | SSE streaming orchestration, send/regenerate, file attachments, clarification cards, agent mode. `data_chart.js` renders bar/line chart artifacts: both kinds share a `chartControls()` helper (Highlight select, persistent selected state, `role="status"` selection announcement, data filter with "`<n> of <total> values`" announcement, CSV download); the line chart additionally scrolls the selected point into view, while the bar table does not overflow at 320 pixels so it has no scroll region. |
| `models/` | Model selector dropdown, provider status badges |
| `settings/` | `settings.js` (legacy modal: theme, API keys) + `settings_page.js` (schema-driven full page) |
| `sidebar/` | Chat history list (bucketed by date), new chat, delete chat |
| `tabs/` | Mount-once persistent tab manager (main chat pinned); a lazy tab shows a `role="status"` Loading state with `aria-busy` while its module loads, and a failed load shows an error with a Retry button that re-imports the module — re-showing a mounted tab never reloads it |
| `agents/` | Agent Hub: custom agent CRUD, run with streaming, approval cards |
| `teams/` | Multi-agent team UI |
| `knowledge/` | Knowledge graph (SVG), search, MCP manager, memory browser |
| `create/` | Artifact hub: docs, diagrams, code, HTML + version history |
| `code-agent/` | Agentic coding UI with RunLog |
| `design/` | Design: prototype gen + iframe preview |
| `learn/` | Learning mode: lessons, skill importer |
| `library/` | Skills, MCP servers, extensions, templates browser |
| `automations/` | Scheduled task CRUD + run-now |
| `routing/` | Model routing rules, combos, quota display |
| `inspector/` | Right-panel contextual inspector (Ctrl+Shift+I) |
| `home/` | Home dashboard |
| `analytics/` | Insights dashboard |
| `image/` | Image generation UI |
| `voice/` | Voice controls (TTS/STT) |
| `composer/` | Composer popovers (Mode, Tools, Tune) |
| `palette/` | Command palette (Ctrl+P); commands are contributed through `features/palette/contributions.js` (`registerPaletteCommand`), never by editing `palette.js` — the built-in "Open Extensions" command is contributed from `builtin_contributions.js` |
| `presets/` | UI presets (Minimal, Standard, Studio, etc.) |
| `compare/` | Conversation/model comparison (side-by-side replies, arena leaderboard) |
| `media/` | Media: create long audio/video jobs and track them (Create › Media / Multi-step media) |
| `notifications/` | Notifications bell + inbox (unread items, automation briefings linked) |
| `runs/` | Runs + Artifacts tabs: live runs, run history, saved-outputs list |
| `setup/` | First-run setup wizard (provider keys, Ollama, account) |
| `work/` | Work destination sections (Agents, Code, Workflows, Activity, Saved outputs, Security, Engineering, Calendar, Email, Quality & checks) |
| `workflows/` | Workflow builder: step-by-step workflows, replay, per-workflow runs |

**Extension contract (SG-0172, 2026-12-06, v1.0.0 — `docs/extensions/CONTRACT.md`).** The versioned public surface for extensions is `backend/extensions/contract.py`: `CONTRACT_VERSION = "1.0.0"` plus the `PUBLIC_SURFACE` allowlist (`backend.extensions`, `backend.contracts`, `backend.tools.schemas`, `backend.tools.registry`, `backend.skills.registry`, `backend.feature_flags`); everything else under `backend.*` is internal. `GET /api/extensions` declares the contract version it speaks as the additive `contract_version` field. The worked example is `backend/extensions/examples/hello_extension.py` (a read-only greeting tool registered through the public surface only); the guard test `tests/test_extension_contract.py` AST-scans it and fails on a hidden internal import. There is no plugin marketplace and no dynamic loading from untrusted sources. **Custom shortcuts, palette extensions, theme tokens (SG-0175, 2026-12-06).** The 11 rebindable keyboard actions live in `shared/shortcuts.js` (canonical binding strings, reserved-binding denylist, duplicate rejection; the `customShortcuts` setting stores overrides as JSON, validated server-side in `schema_migration.py`); the palette extension point is `features/palette/contributions.js`; the 49 overridable theme tokens live in `shared/theme_tokens.js` (grouped: Accent 3, Surfaces 11, Text 4, Borders 5, Semantic 12, Code chrome 5, Corner radius 9 — Phase 2D FIN-1 set of 41, expanded from the original 13 and to 49 in Phase 38 P38-CUSTOMIZE; the `customThemeTokens` setting, applied as inline custom properties by `appearance.js`, with accent auto-derivation + WCAG AA contrast guard — see §4.5 and `docs/extensions/CONTRACT.md`). Both settings surfaces are custom sections in Settings (Shortcuts under General, Theme Studio under Appearance — the section id stays `theme-tokens`).

**Boot sequence (`app.js` `init()`):**
1. Initialize DOM references
2. Initialize global state — settings loaded from server (`/api/user/settings`)
3. Initialize core: auth → nav → tabs → jobs
4. Initialize feature modules
5. `initializeAuth()` — validates session, then `startApplication()` on success
6. Register service worker (PWA), apply i18n language

### 4.4 State Management

The frontend uses a central **signal-based reactive store** (`core/state.js`):

```javascript
// state.js — createSignal returns a [get, set, subscribe] tuple
export function createSignal(initialValue) {
  let value = initialValue;
  const subscribers = new Set();

  const get = () => value;

  const set = (newValue) => {
    const nextValue = typeof newValue === 'function' ? newValue(value) : newValue;
    if (Object.is(nextValue, value)) return;
    value = nextValue;
    subscribers.forEach((fn) => fn(value));
  };

  const subscribe = (fn) => {
    subscribers.add(fn);
    return () => subscribers.delete(fn);
  };

  return [get, set, subscribe];
}

// State is exported as destructured [get, set] pairs
export const [getProviders, setProviders] = createSignal([]);
export const [getChats, setChats] = createSignal([]);
export const [getMessages, setMessages] = createSignal([]);
export const [getActiveChatId, setActiveChatId] = createSignal(null);
export const [getSelectedModel, setSelectedModel] = createSignal(null);
export const [getIsGenerating, setIsGenerating] = createSignal(false);
export const [getTemperature, setTemperature] = createSignal(0.7);
export const [getMaxTokens, setMaxTokens] = createSignal('1024');
export const [getReasoningEffort, setReasoningEffort] = createSignal('medium');
export const [getWebSearchEnabled, setWebSearchEnabled] = createSignal(false);
export const [getSidebarCollapsed, setSidebarCollapsed] = createSignal(false);
export const [getBackendReachable, setBackendReachable] = createSignal(null);
```

Components subscribe to signals they care about — when state changes, only dependent UI updates.

Workspace draft and pending-action markers are DOM attributes, not store state: an editable surface calls `setWorkspaceDraftStatus(root, dirty)` (`shared/utils.js`), which sets `data-workspace-draft` on its mount and fires `sangam:workspace-draft-changed` so the tab strip shows the unsaved dot; a submitted request sets `data-workspace-pending-action` while it is in flight. `closeTabs()` (`features/tabs/tabs.js`) confirms before closing a tab with a draft, a registered client job, or a pending request, and distinguishes the two outcomes in its prompt: registered client jobs are stopped on confirm, while submitted server requests are left running. A surface whose work continues server-side after its response (for example a Media job after its 202) must keep the pending marker until the work reaches a terminal state, or the tab will close silently. The Pipeline does the same via `watchPipelineJob` (`features/media/studio.js`), which polls `GET /media-jobs/{id}` every 2s after a pipeline create (202) or an Approve until a terminal state (`succeeded`/`failed`); `awaiting_approval` keeps the marker while polling continues, and confirming the close never cancels the job (pipeline jobs are not registered in the client job store). When a Media job reaches its outcome, `watchJob` (`features/media/media.js`) announces it through both the `#mjCreateStatus` live region (`role=status`) and a toast, always naming the job id, kind and status ("tts job mj-one succeeded.", "tts job mj-one failed: \<error\>", "tts job mj-one is awaiting approval."); `awaiting_approval` is announced once while polling continues. Announcements come only from `watchJob`, never from a list reload. The Runs (`features/runs/runs.js`) announces live-run transitions the same way, in its persistent sr-only `#runsLiveStatus` region (`role=status`) plus a toast: `renderLive` diffs each 5s poll (and each local-job change) against the previous live list, so a run moving to needs-you, a local job reaching done/failed/stopped, and a server run leaving the live list (its durable status resolved with one `GET /runs/{id}` lookup; cancelled/finished fallback for runs with no durable row) are each announced once, naming run id and status, while a bare refresh announces nothing and focus never moves. A Media list refresh preserves keyboard focus: `loadJobs` stashes the focused row's job id and button index on `#mjList` before re-rendering, and `restoreListFocus()` restores focus by job id (same clamped index, then the create button as fallbacks) only when focus dropped to `document.body`.

Chat composer drafts are preserved client-side (P4-G6, D-G01-1…4): `features/chat/draft_recovery.js` keeps an account- and API-scoped `localStorage` snapshot (legacy `sessionStorage` snapshots migrate on first read), **default ON** with an explicit Privacy & Data opt-out stored as a separate preference key; disabling deletes the snapshot and sign-out removes recoverable text while keeping the preference. The snapshot holds unsent per-chat drafts, extra Chat-workspace drafts, interrupted-reply transcripts, and *pending submitted drafts*: at submit, before the composer clears, the exact typed text is stored as pending for that chat/tab and cleared only when the turn completes successfully (including saved clarification); a plain provider/network error transitions it back into the composer, a reload mid-turn restores it into the composer (a partial reply also restores for Continue, and successful Continue clears the composer copy), and newer typed text is never overwritten — pending text is prepended. This is deliberately client-only: the server no-save contract is unchanged (failed/interrupted turns create no orphan chat/message rows and the last-failed-turn record contains no prompt), and no prompt text is sent to or stored by the server for preservation. Boundaries: text only (local `File` attachments cannot restore after reload); extra Chat tabs need workspace-memory recovery for unsent drafts, while submitted pending drafts save regardless.

### 4.5 Design System

*(Rewritten 2026-12-08, Phase 2D batch FIN-9, Pass 1 — D-FIN9-2; token values, theme modes and defaults re-read from `style.css` / `settings_schema.js` 2026-12-14, P17-DOCS-REFS. Values below are read from `style.css:141-270`.)*

Sangam uses a **Paper / Ink** design language — warm chalk-paper chrome matching the welcome artwork. Five theme modes (`theme` setting, default Light/Paper): Light (Paper), Dark (Ink), System (resolves via `prefers-color-scheme`), High contrast (`data-theme="dark"` + `data-high-contrast`), OLED black (`data-theme="oled"`) — applied in `features/settings/appearance.js`, live with no reload; the header toggle cycles all five with a toast naming the new theme. The default accent is marigold, not a brand hue.

Appearance settings (Settings → Appearance; `shared/settings_schema.js`, mirrored in `backend/schema_migration.py`): `theme` (light/dark/system/contrast/oled, default light), `accentColor` (amber/blue/teal, default amber — the 3 fixed accents as one-click swatches; a free colour picker (Phase 2D FIN-3) writes the `--accent` token instead), `fontFamily` (Sangam/system/serif, default Sangam), `fontSize` 11–20 (default 14, applied as `--font-scale = size/15`), `density` (comfortable/compact/roomy, default comfortable — three wired steps applied app-wide via `body[data-density]` spacing re-scale, Phase 8/9; the Phase 2D stored-but-unconsumed note is superseded), `codeTheme` (auto/github/github-dark, default auto), `reduceMotion` (boolean), `customThemeTokens` (JSON map of token overrides, default `'{}'`), `savedThemes` (JSON string of named saved themes, default `'{"version":1,"themes":[]}'`).

| Token | INK (dark) | PAPER (light) |
|-------|------------|---------------|
| `--bg-base` (page ground) | `#1C1A17` | `#F3EDE0` |
| `--bg-surface` (chrome) | `#23201B` | `#F8F3E8` |
| `--bg-elevated` (raised cards) | `#2A2620` | `#FCF9F1` |
| `--bg-elevated-2` (wells/insets) | `#353027` | `#E9DFCB` |
| `--accent` | `#DFA66B` | `#8A4B12` |
| `--accent-soft` | `#EBC08D` | `#74400F` |
| `--on-accent` | `#241A12` | `#FFF9F0` |
| `--text-primary` | `#EFE7D8` | `#262019` |
| `--text-secondary` | `#B4AA97` | `#5C5344` |
| `--text-tertiary` | `#B0A58F` | `#5C5344` |
| `--font-display` | Sora | Sora |
| `--font-body` | Inter | Inter |
| `--font-mono` | JetBrains Mono | JetBrains Mono |

**Overridable tokens: 49** (Phase 2D FIN-1, expanded from the original 13 to 41, then Phase 38 P38-CUSTOMIZE to 49 — `shared/theme_tokens.js`, contract `docs/extensions/CONTRACT.md`): Accent 3, Surfaces 11 (`--bg-base/surface/elevated/elevated-2/elevated-3/hover/active` + `--input-bg/user-bubble/composer-bg/glass-bg`), Text 4, Borders 5 (`--border/border-strong/border-soft/focus-ring/scrollbar`), Semantic 12 (5 base + 5 softs + `--danger-strong/on-danger`), Code chrome 5 (all `--code-block-*`), Corner radius 9. Overrides apply as inline custom properties on the document root and survive theme switches; the server validates the same rules and 422s invalid maps. An overridden `--accent` auto-derives `--accent-soft` (HSL lightness ±10 points away from the theme background, clamped [5%, 95%]) and `--on-accent` (`#FFFFFF` or `#000000`, whichever contrasts higher) unless explicitly overridden — the derived pair always clears WCAG AA (worst case 4.58:1); explicit overrides always win; opaque accents only. The editor is the visual Theme Studio (Phase 2D FIN-2, Settings → Appearance → Theme Studio): colour pickers with a hex field per colour token, px number + slider per radius token, plain-language labels, a live preview strip (button, card, chat bubble, code block, badge), named saved themes (per-account, up to 50, create/rename/delete/apply/duplicate), JSON import/export, and a labelled reset ladder (one token, one group, whole theme to its preset, everything to defaults — saved themes are kept). The `--accent` row lives in the Studio's dedicated Accent section (FIN-3): a free colour picker + hex/rgb input with the 3 fixed accents as one-click swatches; a saved theme also captures the optional `accent` preset name active at save time (FIN-3, D-FIN-3-4), and applying a theme without it leaves the current preset untouched. No arbitrary CSS injection is ever accepted (D-FIN-4); the syntax-highlight palette stays linked to the code theme (D-FIN-2); type/spacing/layout tokens stay internal. Roomy density has since landed (three wired steps, above); the line-height choice remains a documented open item (D-FIN9-F-3).

Semantic surface aliases keep raised/sunken layering consistent across the chrome, cards, popovers and dialogs:

| Alias | Maps to | Used for |
|-------|---------|----------|
| `--surface-page` | `--bg-base` | page ground |
| `--surface-panel` | `--bg-surface` | sidebar, topbar, suggestion cards |
| `--surface-raised` | `--bg-elevated` | modals, popovers, dialogs, dropdowns |
| `--surface-sunken` | `--bg-elevated-2` | active rows, wells, inset fields |

Design rules:

- **No pure `#FFF` / `#000` in Paper/Ink** — surfaces are warm chalk papers and deep ink charcoals; the one deliberate exception is the OLED-black mode's true-black ground (`#000`).
- **Color is rare and semantic** — `--success` / `--warning` / `--danger` / `--info` / `--reasoning` exist only for status/state, never for chrome.
- **Typography** — Sora (display), Inter (body), JetBrains Mono (code); the Settings font size (11–20, default 14) maps to a `--font-scale` multiplier (`size/15`) applied to messages, composer, suggestion cards and welcome copy.
- **Interaction states** — every control defines default / hover / focus-visible / active / disabled; micro-interactions run at 120 ms (fast) / 200 ms (medium) on `cubic-bezier(.4,0,.2,1)`.
- **Motion & contrast** — `prefers-reduced-motion` collapses animation; `forced-colors` keeps focus rings visible under Windows High Contrast (P18-UI11: text fields get the same 3px focus ring as every other control — `input:focus` no longer suppresses it — and under forced colours focus plus selected/checked/pressed state are outlines, since shadows and background-only state are stripped). JS smooth scrolling honours the same preference through the shared `prefersReducedMotion()` helper (OS preference or the in-app reduce-motion setting), including chat autoscroll, which jumps instantly instead of animating while a reply streams.

The full token reference lives in the design tokens section at the top of `frontend/css/style.css`.

---

## 5. Data Flow

### 5.1 Chat Flow (Complete Request Lifecycle)

```
USER                   FRONTEND                         BACKEND                       PROVIDER API
 │                        │                                │                              │
 │  Type message          │                                │                              │
 │───────────────────────>│                                │                              │
 │                        │  POST /api/chat/stream         │                              │
 │                        │───────────────────────────────>│                              │
 │                        │                                │  Validate auth token         │
 │                        │                                │  Validate message schema     │
 │                        │                                │  Resolve model (400 if unknown) │
 │                        │                                │                              │
 │                        │                                │  [Optional] Web search       │
 │                        │                                │  [Optional] File RAG context │
 │                        │                                │  [Optional] Response Intel:  │
 │                        │                                │   intent/style guidance,     │
 │                        │                                │   clarification gate,        │
 │                        │                                │   cross-session memory,      │
 │                        │                                │   context truncation         │
 │                        │                                │                              │
 │                        │                                │  If new chat:                │
 │                        │                                │    - Create Chat row in DB   │
 │                        │                                │                              │
 │                        │   SSE: chat_id frame           │                              │
 │                        │<───────────────────────────────│   Call LLM provider          │
 │                        │   SSE: response_event          │──────────────────────────────>│
 │                        │<───────────────────────────────│   (message_start, text_delta, │
 │                        │   SSE: response_event          │    reasoning_delta, …)        │
 │                        │<───────────────────────────────│<──────────────────────────────│
 │                        │   ...                         │                              │
 │                        │   SSE: response_event          │                              │
 │                        │   (message_end + usage)         │                              │
 │                        │<───────────────────────────────│                              │
 │                        │   SSE: data=[DONE]            │   Persist user+assistant      │
 │                        │<───────────────────────────────│   messages atomically         │
 │                        │                                │                              │
 │  See streaming text    │                                │                              │
 │<───────────────────────│                                │                              │
```

### 5.2 SSE Event Protocol

The backend uses Server-Sent Events (text/event-stream) with two frame categories:

**1. Legacy/plain frames** (compatibility + lifecycle):

```
event: chat_id
data: abc123def456

event: error
data: Provider API key not linked

: heartbeat 1728153600        (SSE comment — sent during long silent stretches)

data: [DONE]
```

- `chat_id` (sent once): The database ID of the chat (useful when creating a new chat)
- `error`: Fatal error — streaming terminated (also emitted alongside the canonical error event)
- **Resilience contracts (2026-12-05, SG-0402/0403/0425/0426/0429)** — `providers/resilience.py` holds the single tables: `RETRY_POLICIES` (per-operation attempts/base_delay/max_delay + uniform 0–25% jitter; chat stream, response-events stream, catalog fetch, provider probe), `PROVIDER_RETRY_CONTRACTS` (per-provider retryable statuses, rate-limit statuses, transient error codes, Retry-After handling — all 11 registry providers), and `PROVIDER_TIMEOUTS` (per-provider stream per-read + connect timeouts; catalog 20s, probe 5s). Timeouts are per-read/idle, never total stream budgets, so a slow-but-alive stream is never cut off (D-R1). `response_events.normalize_error` consults the provider contract when the provider is known (501 is not retried for known providers; Anthropic 529 is); 408 and transient error codes (`overloaded`, `server_error`, `service_unavailable`, `temporarily_unavailable`, `internal_error`) are retryable for every provider including unknown ones; auth/quota/model-not-found are never retryable. A 429 with a usable `Retry-After` is surfaced, never silently waited: the `error` event carries `retryable: true` plus `retry_after_seconds` and the message states the wait (D-R2). Streams retry before the first chunk only, never after a chunk is yielded; media completion is never auto-retried (billed, non-idempotent, D-R3). The idempotent model-catalog fetch retries transient failures via `retry_async` per the catalog policy. Cancellation is cooperative and keeps partial results (D-R4): Chat SSE abort (frontend `AbortController`, backend task cancel), `POST /media-jobs/{job_id}/cancel` (stops after the current stage/span, keeps completed stages, job `cancelled`, Runs mirror `CANCELLED`), and `POST /knowledge/crawls/{job_id}/cancel` (stops before the next page fetch, keeps fetched pages, job `cancelled`). Both cancel endpoints are owner-only and return 409 when the job is not running.
- `[DONE]` data: Signal that streaming completed successfully
- Heartbeat comments (`: heartbeat <ts>`) keep the connection alive during long provider stalls
- `suggestion` (sent at most once, before the reply streams): the route-level capability-escalation offer for this turn — `{"kind": "code"}` when `capability_decide` selected the Code path, `{"kind": "artifact"}` when it selected the artifact workspace. Chat renders it as a one-tap chip on the finalized reply ("Open in Code Agent" opens the Code tab prefilled with the user's request; "Open as artifact" reuses the message's Save-as-document action). It is an offer, never an auto-action: the reply streams normally either way, and a suggestion failure degrades to no chip without breaking the stream. Only `chat` task mode, never `reply_media` turns or clarified turns (the clarification gate returns before the stream generator runs).

**2. Canonical `response_event` frames** (the primary protocol, built by `ResponseEventBuilder` in `response_events.py`):

```
event: response_event
data: {"type": "message_start", "sequence": 0, "message_id": "…", "request_id": "…", "provider": "ollama", "model": "…"}

event: response_event
data: {"type": "text_delta", "sequence": 1, "message_id": "…", "content": "Hello"}

event: response_event
data: {"type": "message_end", "sequence": 9, "finish_reason": "stop", "usage": {…}}
```

Every frame carries a monotonic `sequence` number plus `message_id`/`request_id` correlation IDs. Event types (`ResponseEventType`): `message_start`, `text_start`, `text_delta`, `text_end`, `reasoning_start/delta/end`, `tool_start/input_delta/end/result`, `citation`, `clarification_request`, `artifact_start/delta/end`, `usage`, `message_end`, `error`. The builder enforces lifecycle invariants (e.g. `message_start` must be first; the client controller enforces the same rule).

### 5.3 SSE Parsing in Frontend

The frontend parses frames with an async generator (`parseSSE()` in `shared/http.js`) that normalizes CRLF line endings, splits frames on blank lines, and yields `{ event, data }` objects. `features/chat/response_controller.js` consumes them: `response_event` payloads drive a client-side state machine (message/text/reasoning/tool/clarification/artifact lifecycle), while legacy `chat_id`/`error`/`[DONE]` frames are handled for compatibility. Text deltas are buffered and flushed via `requestAnimationFrame` (16ms batch window), so a burst of deltas produces one DOM update; smooth scrolling (`scrollToBottom(true)`, `features/chat/autoscroll.js`) reaches the bottom monotonically, while the per-token streaming path stays instant (`behavior: auto`) and a user scroll-up disengages follow until Jump-to-latest is used.

---

## 6. Authentication System

### 6.1 Design

Single-user, local-only authentication. No OAuth, no third-party identity providers. The first user to register creates the account (`registration_open` is true only while the `users` table is empty); subsequent visitors are prompted to sign in. Includes brute-force login lockout (sliding-window rate limit after consecutive failures) and a forgot-password / reset-token flow (single-use tokens, 30-minute expiry).

### 6.2 Password Hashing

```python
def _hash_password(password: str, salt: str) -> str:
    return hashlib.scrypt(
        password.encode("utf-8"),
        salt=bytes.fromhex(salt),
        n=2**14, r=8, p=1
    ).hex()  # 64 bytes → 128 hex chars
```

Uses **scrypt** with N=16384, r=8, p=1 — memory-hard, resistant to GPU/ASIC attacks.

### 6.3 Session Tokens

```python
def _issue_token() -> str:
    return secrets.token_urlsafe(32)  # 43 chars, cryptographically random

def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
```

- Token is issued to the client once (stored in `localStorage`)
- Only the SHA-256 hash is stored in the database
- Sessions expire after 30 days
- CSRF protection via double-submit cookie (`sangam_csrf` cookie + `X-CSRF-Token` header) — enforced for cookie-based sessions; Bearer-token clients skip CSRF (they are not cookie-exposed)

### 6.4 Auth Flow

```
┌─────────────────┐          ┌─────────────────┐          ┌──────────┐
│                 │  GET      │                 │          │          │
│   Frontend      │ ─────────>│   /auth/status  │ ───────> │  SQLite  │
│                 │           │                 │          │          │
│                 │<──────────│  registration   │<──────── │          │
│                 │    open?  │                 │  count   │          │
│                 │           │                 │          │          │
│                 │  POST     │                 │          │          │
│                 │ ─────────>│  /auth/register │ ───────> │  Create  │
│                 │           │   or /login     │          │  user +  │
│                 │<──────────│                 │<──────── │ session  │
│                 │  token    │                 │  token   │          │
│                 │           │                 │          │          │
│                 │  GET      │                 │          │          │
│                 │ ─────────>│  /auth/me       │ ───────> │  Verify  │
│                 │           │                 │          │  token   │
│                 │<──────────│  {username}     │<──────── │          │
│                 │           │                 │          │          │
└─────────────────┘          └─────────────────┘          └──────────┘
```

### 6.5 Design ownership

Generated Design projects live on disk under `designs/<project_id>/`; ownership is recorded in the `design_projects` table (`backend/design_ownership.py`, `DesignProject` in `models.py`), not in the files. A project with a recorded owner is served only to that account: `GET /api/designs/{project_id}/{filename}` checks ownership before serving a preview, a download, or any linked asset, and the Code Agent denies a `read_file`, `list_files`, `write_file`, or `edit_file` call on another account's design before the tool runs. A project with no ownership row (or a NULL owner) is legacy and stays readable by any authenticated account, the same compatibility rule as legacy ownerless chats and uploads, so no historic file is rewritten. A legacy project is claimed by the first authenticated Code Agent write to it, or explicitly with `POST /api/designs/{project_id}/claim`; claiming never overwrites an existing owner. A real claim also writes a durable `security_audit` row (action `design.claim`, `run_id` carrying the project id) in the same commit as the owner write — the file/chat claim precedent — so no claim is silent; a no-op re-claim by the current owner and a refused claim by another account write nothing. CSS `@import`, JavaScript module imports, and dynamic asset requests are out of scope: the preview inliner leaves them untouched, so they are served, if at all, only through the same owner-checked route.

### 6.6 Legacy ownership inventory

Legacy ownership is inventoried, not guessed. `backend/legacy_inventory.py` opens a Sangam SQLite database read-only (SQLite `mode=ro`, SELECTs only) and counts legacy records per category as **known** (direct owner column non-NULL), **inferable** (no direct owner, but a foreign-key chain reaches an owned project or chat), or **unknown** (no owner and no inferable link, or unreferenced). Categories: `uploaded_files` (including URL-ingested placeholders with `stored_path=""` and rows whose disk file is gone), `Message.file_ids` chat attachments, `chat_generated_media` (no owner column and no timestamp column — the worst gap, attributable only via `chat_media_references` → `Message` → `Chat`), `uploads/media/` sidecars and orphan bytes, `design_projects` rows plus on-disk `designs/` directories with no row, ownerless `chats`/`messages`, `project_files`/`project_documents`/`project_saved_replies` link rows, and `provider_keys` (global keys with no owner column at all, counted only). Memories live in ChromaDB, not in this SQLite database, so they are out of scope here. The reversible migration plan is `docs/planning/LEGACY_OWNERSHIP_MIGRATION_PLAN.md`: inventory first, stop creating new ownerless rows, claim endpoints one category at a time following the Design pattern (§6.5), dry-run adoption of inferable rows with an audit record, quarantine (never delete or guess-owner) for unknown rows, and enforcement only last. No migration code, schema change, or enforcement change ships with the inventory. Phase 1 (2026-12-03, SG-0094/SG-0147) stops new ownerless rows: every URL/crawl-ingested `UploadedFile` row is now owned at creation — ingest-url and crawl set `owner_id` from the authenticated account (`knowledge_routes.py`), notebook URL ingest-on-add sets it from the caller (`notebooks_routes.py`), and project-import excerpts (files and webpages) set it from the importing project's owner (`projects_routes.py`). Unauthenticated creation is rejected by `get_current_user` before any row exists. Owner delete of a `stored_path=""` row skips the unlink (no original bytes exist); the non-empty-path safety check is unchanged. No historic row is touched; claim endpoints are Phase 2. Phase 2, first category (2026-12-03, SG-0094/SG-0147): `POST /api/files/{id}/claim` (`backend/file_ownership.py`, route in `api_routes/files_routes.py`) claims a legacy `UploadedFile` row for the signed-in account, mirroring the Design claim — a row owned by someone else returns 404 "Uploaded file not found" — indistinguishable from a missing row (stabilisation batch 7, D-STAB7-4) — and is never overwritten, a re-claim by the current owner is a 200 no-op, and the claim is recorded both on the row and as a durable `security_audit` row (action `file.claim`, run_id carrying the file id), since that is the codebase's only audit table. Claiming changes only what the existing gates key off `owner_id`: preview and the Files list (`visible_to`) admit only the claimer afterwards, and original download and delete go from available-to-no-one to available-to-the-claimer; a `stored_path=""` placeholder gains preview/list/delete but still has no original bytes to download. No enforcement change, no quarantine, no deletion, no guessed owners. Phase 2, second category (2026-12-03, SG-0094/SG-0147): `POST /api/media/{media_id}/claim` (`backend/media_ownership.py`, route in `api_routes/media_routes.py`) claims a legacy media sidecar for the signed-in account, writing `owner_id` into the sidecar JSON (`<UPLOAD_DIR>/media/<id>.json`) — the same shape as the file claim, since the sidecar is the media's ownership record and `load_media_attachment` already enforces an owner match. A sidecar owned by someone else returns 403 and is never overwritten, a re-claim by the current owner is a 200 no-op that does not rewrite the sidecar, and the claim is recorded both in the sidecar and as a durable `security_audit` row (action `media.claim`, run_id carrying the media id). After the claim the media is servable only by the claimer; there is no media list or delete route, so a claim proves servability only. A sidecar with no bytes is still claimable (serving then 404s for everyone); bytes with no sidecar and a malformed sidecar have no claimable ownership record and return 404. The sidecar write is atomic (temp file + rename), and a failed audit commit restores the original sidecar bytes. No enforcement change, no quarantine, no deletion, no guessed owners; chat-generated media and chats are later Phase 2 categories. Phase 2, third category (2026-12-03, SG-0094/SG-0147): `POST /api/chat-generated-media/{media_id}/claim` (`backend/generated_media_ownership.py`, route in `api_routes/chats_routes.py`) claims a legacy chat-generated media blob for the signed-in account. Audit first: a blob (`chat_generated_media` — binary bytes, no owner column, no timestamp) is attributable only via `chat_media_references` → `Message` → `Chat`, and one blob can be referenced by many chats after branching/forking, so the claim rule is exact — claimable only when the blob exists, has at least one referencing chat, and the caller effectively owns every referencing chat (`Chat.owner_id`, else the owning user of its project, the same ownership `Chat.visible_to` keys off). A blob referenced by another account's chat, or by chats of different owners, returns 403 and stays legacy; an unreferenced blob (no provenance — prunable only via `prune_generated_media`, never claimable) or one referenced only by an ownerless chat (claim the chat first) returns 409; a missing blob returns 404. There is no owner column to write and the blob bytes must never be altered, so the claim is recorded in a new table, `chat_generated_media_ownership` (`ChatGeneratedMediaOwnership` in `models.py`, created by `Base.metadata.create_all` on startup — the `DesignProject` precedent, no data migration), plus a durable `security_audit` row (action `generated_media.claim`, run_id carrying the media id); a re-claim by the recorded owner is a 200 no-op with no second audit row. Generated bytes serve only through `GET /chats/{chat_id}/messages/{message_id}/attachments/{attachment_id}`, gated by chat scope; the serve route also checks the ownership table before returning generated bytes, so a claimed blob serves only to its recorded owner even if a later fork/copy adds a reference from another account's chat, while an unclaimed blob serves exactly as before. No enforcement change, no quarantine, no deletion, no guessed owners; Phase 2, fourth and last category (2026-12-03, SG-0094/SG-0147): `POST /api/chats/{chat_id}/claim` (`backend/chat_ownership.py`, route in `api_routes/chats_routes.py`) claims a legacy (ownerless) chat for the signed-in account. Audit first: a chat's effective owner is `Chat.owner_id` when set, else the owning user of its project (`Project.user_id` where `Chat.project_id` is set) — the same ownership `Chat.visible_to` keys off — else None (ownerless legacy chat); messages and their attachments already inherit the chat owner for access via `visible_chat_scope` / `_chat_scope`, and the chat-generated-media claim uses the same effective-owner rule for its referencing chats. The claim rule is exact — a chat effectively owned by another account (directly, or via its project) returns 403 and is never overwritten; an ownerless chat in the claimer's own project is claimable and records the claimer as its direct owner; a chat already owned by the caller is a 200 no-op; a missing chat returns 404. The claim is recorded both on the row (`owner_id`) and as a durable `security_audit` row (action `chat.claim`, run_id carrying the chat id); a re-claim by the current owner is a 200 no-op with no second audit row. After the claim a chat with no project is listed, read and deleted only by the claimer (before the claim a legacy chat was deletable by any authenticated account); a chat-generated-media blob referenced only by the newly claimed chat becomes claimable afterwards, closing the previous category's 409 loop. No enforcement change, no quarantine, no deletion, no guessed owners; Phase 2 is complete. Phase 3 (2026-12-03, SG-0094/SG-0147): inferable auto-adoption, dry-run first, as an operator CLI only (`backend/legacy_adoption.py`) — there is no HTTP endpoint, since adoption writes ownership for other accounts and there is no admin role; the operator runs it against a copy of the database, never the live file (a path resolving to `history/sangam.db` is refused). `dry-run` opens the database read-only and reports exactly which rows would be adopted and by whom (row id, category, inferred owner, structured FK inference chain plus the same chain as a readable string), every legacy row considered and not adopted with its reason, and the inheritance counts (messages in adopted chats, attachments referencing adopted files). `adopt` is a separate explicit action requiring `--report` (the reviewed dry-run JSON) and `--confirm`, and refuses unless the recomputed adoptable set matches the report exactly. Adoption is one transaction: `security_audit` rows (action `legacy.adoption`, run_id carrying the row id) recording the pre-adoption NULL owner and the inference chain are written first, then the owner writes — `owner_id` for `uploaded_files` and `chats`, a `chat_generated_media_ownership` row for generated-media blobs, whose bytes are never altered. `rollback` restores `owner_id` to NULL for exactly the adopted rows (audit-first, action `legacy.adoption.rollback`) and skips — never blindly NULLs — any row whose owner changed since adoption. Adoption is stricter than the inventory counts: a file linked to projects of two owners and a blob whose referencing chats disagree, already have a direct owner, are ownerless, or do not exist are excluded, never adopted; messages, attachments, link rows, media sidecars and designs have no adoptable owner record and inherit or keep their Phase 2 claim path. No enforcement change, no quarantine, no deletion, no guessed owners; the next steps are Phase 4 (quarantine) and Phase 5 (enforcement). Phase 4 (2026-12-03, SG-0094/SG-0147): unknown rows quarantine, not deletion, as an operator CLI only (`backend/legacy_quarantine.py`) — there is no HTTP endpoint, since removal deletes rows other accounts can still read and there is no admin role; the operator runs it against a copy of the database, never the live file (a path resolving to `history/sangam.db` is refused). `review` opens the database read-only and lists exactly the inventory-unknown rows (uploaded files with no link to an owned project, chats with no project or an ownerless project, messages of unknown chats, unreferenced or ownerless-referenced generated-media blobs, ownerless media sidecars and bytes with no sidecar, ownerless design rows and disk dirs with no row) with category, label, `created_at` and `review_at` (`created_at` + the operator-set retention period, `--retention-days` required, no default) and eligibility; known and inferable rows never appear, including multi-owner files/blobs (inventory-inferable), and a blob with a `chat_generated_media_ownership` row is never listed (it has a recorded owner). Quarantine means listed in the report: listed rows stay legacy-readable, are not hidden, not deleted, and keep their (absent) owner; there is no quarantine column and no schema change. `remove` is a separate explicit per-row action requiring `--report`, `--category`, `--row-id`, `--retention-days` equal to the report's, and `--confirm`, and refuses unless the row is still listed and eligible in the reviewed report and on recompute; it runs as one transaction with a `security_audit` row (action `legacy.quarantine.remove`, pre-removal state) written first. Removable: `uploaded_files` (row, plus disk bytes only inside the review's `--uploads-dir`), `chats` (row plus its own messages; blobs survive as rows), ownerless media sidecars with a timestamp (sidecar plus same-stem bytes), and listed timestamp-less media_disk items (bytes with no sidecar, malformed sidecars, sidecars with no created_at field) once the operator sets a review date for them (operator-set review-date split, 2026-12-04, SG-0094/SG-0147: new set-review-date / clear-review-date operator subcommands record an effective created_at in an operator-side JSON dates file passed as --review-dates; the review then applies the normal retention clock and marks the item created_at_source "operator"; setting writes a security_audit row, action legacy.quarantine.set_review_date, before the dates file is written, and refuses a row that already has a clock, a future date, or a category outside the covered set (media_disk, uploads_disk, orphan design_projects); removal follows the existing discipline, refusing when the reviewed report applied dates but no --review-dates was given, or the reviewed operator date differs from the fresh recompute's). Plain uploads listing gap (2026-12-04, SG-0094/SG-0147): top-level `uploads/` files with no `uploaded_files` row are now listed as `uploads_disk` (row id the file's uploads-relative filename; a file matching any row's `stored_path` is that row's bytes and is never listed; subdirectories never enumerated, symlinks follow the `media_disk` pattern) in the inventory (unknown provenance, known/inferable always 0) and the review, and removable through the same operator-set review-date clock and remove discipline (disk file only, audit-first), and ownerless `design_projects` rows with a `created_at` clock (row plus its `designs/<project_id>/` directory under the review's `--designs-dir`, removed with `shutil.rmtree` after the commit; a row whose directory is already missing still succeeds with `disk_removed` True and the path reported — the missing-bytes precedent). Removing a file also deletes the `NotebookSource` rows backed by it (`kind="file"` via `ref`, `kind="url"` via `file_id`) and removing a chat deletes its `kind="chat"` sources — all accounts, in the same transaction (the operator CLI has no signed-in user to scope to, asymmetric with `DELETE /api/chats/{id}` which keeps other accounts' sources), reported as `notebook_sources_removed`; `ProjectWebpage` links on a deleted source cascade away. Never removable by this action: `messages` (with their parent chat), `chat_generated_media` blobs (prunable only via `prune_generated_media`; no timestamp, so they can never age out), disk directories with no `design_projects` row (no timestamp and no row to delete, so they are listed but never eligible without an operator-set review date — no clock is invented for them; see below), and anything else with no timestamp (chat_generated_media blobs stay prune-only; a timestamp-less media_disk item becomes removable only through an operator-set review date, above). Link rows are counted, not listed; provider keys are out of scope. No enforcement change, no auto-delete, no guessed owners; the next step is Phase 5 (enforcement). Phase 5 (2026-12-03, SG-0094/SG-0147), the last phase: the split gates are tightened with the legacy-allowance preserved for any row never claimed or adopted. Legacy original download/delete were already owner-only (`GET /files/{id}/download` and `DELETE /files/{id}` require `owner_id == user.id`; no other route serves `UploadedFile` original bytes), so no code change there — two-account tests lock in that legacy originals stay 404 for everyone while list/preview stay open. `GET /system/backup` is removed: it exported the whole DB + `uploads/` to any authenticated user, admin-only is unimplementable (no admin role), and an owner-scoped export is not feasible in a narrow slice; backup is the operator CLI (`python -m cli backup`), restore was already CLI-only. `load_media_attachment` and `media_file_response` now default to `require_owner=True`, so the unscoped `GET /media/{id}` no longer serves legacy sidecars to any account that knows an id; the legacy-allowance lives only in explicit `require_owner=False` opt-ins at already-scoped sites (the chat attachment route, `resolve_media_json` / `media_content_parts`, a media job's own audio transcription), and message media renders through the chat attachment route so legacy images/audio in old messages keep rendering. No rows deleted, quarantined or re-owned; claimed/adopted rows keep their Phase 2/3 access; the requirements stay Partially implemented — residual splits remain (legacy chat delete by any account, RAG retrieval of legacy chunks, exports dropping owner fields, `provider_keys`, single-owner legacy decision). Phase 1 follow-up (2026-12-03, SG-0094/SG-0147): owner delete of a URL-ingested file now also deletes the deleter's own `kind="url"` `NotebookSource` rows backed by that file (`NotebookSource.file_id == file_id`), in the same commit as the file delete and only after chunk/unlink cleanup succeeds — the URL source's whole retrievable content was the ingested document, so the row is deleted rather than left with `file_id` cleared; `ProjectWebpage` links on the deleted sources cascade away. Crawl rows are never referenced by `NotebookSource.file_id`, and a `kind="file"` source was already detached by the existing delete. RAG legacy-chunks split (2026-12-04, SG-0094/SG-0147): the last Phase 5 residual leg besides exports/`provider_keys`/single-owner-legacy — all four RAG call sites now select files through the shared RAG-only rule in `backend/rag_visibility.py` (owner, or ownerless-and-linked via the caller's project or a chat visible to them; `deletion_pending` excluded; filter before the global-sweep limit), so an unlinked legacy file returns no chunks to any account while staying listable/previewable, and the chat-stream and notebook extracted-text fallbacks close with the selection. The owner-only RAG variant was explicitly not adopted (it would cut RAG for legacy files legitimately used via the caller's own project/chat); keeping owner-or-linked is the decided final RAG rule (single-owner-legacy decision, 2026-12-04, migration plan §5). Dangling-links split (2026-12-04, SG-0094/SG-0147): deleting a file now also strips its id from every message's `file_ids` on both delete paths (owner delete and quarantine remove, all accounts, same transaction/commit, reported as `messages_updated` on the CLI) — the id is a pointer to the deleter's file, not the other account's content, so the HTTP deleter-only `NotebookSource` precedent does not apply; `ProjectFile` rows need no code change (their `ON DELETE CASCADE` FKs already remove every account's links on both paths, locked in by test); pre-existing dangling ids are not migrated and still degrade gracefully (404 preview). Quarantine designs-removal split (2026-12-04, SG-0094/SG-0147): an eligible ownerless `design_projects` row is now removable by the operator CLI (`remove_row()` `design_projects` branch, remove CLI `--designs-dir` mirroring `--uploads-dir`); the row is deleted in the audit-first transaction and its `designs/<project_id>/` directory is removed with `shutil.rmtree` after the commit, only when it resolves inside the review's designs directory, is a real directory, and the id matches the design id pattern; a row whose directory is already missing still succeeds (`disk_removed` True, path reported — the missing-bytes precedent); orphan disk dirs stay listed but never eligible without an operator-set review date (no clock invented for them — see the orphan-design-dirs sentence below); no `NotebookSource`/`Message`/`ProjectFile` cleanup applies, since no reference to a design project exists anywhere; owned rows are never removable by this path. Stale file pointers split (2026-12-04, SG-0094/SG-0147): deleting a file now also clears its id from every crawl page's `file_id` on both delete paths (owner delete and quarantine remove, same transaction/commit, reported as `crawl_pages_cleared` on the CLI, table-existence-guarded on both paths) — the page row is kept as crawl history and `""` is the table's existing "no indexed document" sentinel; the audit also found the crawl tables are never created on a fresh database (the `crawl_job` import lived only inside the two crawl endpoints, so `create_all` never saw the models — fixed by moving the import to the top of `knowledge_routes.py`, probe-verified). Workflow-JSON `file_ids` and the `NotebookNote` / `NotebookInsight` / `NotebookTransform` stale pointers are deliberately left (display-only provenance, or already filtered by `rag_visible_file_ids`), each locked in by test; pre-existing dangling pointers are not migrated. Orphan design dirs split (2026-12-04, SG-0094/SG-0147): a disk directory with no `design_projects` row now takes an operator-set review date (category `design_projects`, same dates-file format version 1 — no new category; the row leg never consults an operator date, so a record timestamp always wins) and removes through a row-less `rmtree` branch in `remove_row` (audit-only transaction, `shutil.rmtree` after the commit, no DB delete — the audit row is the record); a row appearing between set-date and removal ends the orphan leg (a claim unlists the id; an ownerless row flips it to the row leg on re-review). The same batch fixes a row-leg symlink hole found by probe: the symlink check ran on the resolved target and could never fire, so a symlinked row dir deleted its target's tree — the check now runs on the unresolved `designs/<id>` path, shared by both legs. Chroma orphan chunks split (2026-12-04, SG-0094/SG-0147): the HTTP owner delete already removes a file's chunks from the `document_chunks` collection inline and fails closed with 503 `file_cleanup_pending` when the store is down (the file stays `deletion_pending`, hence invisible to retrieval, and the delete is retryable); the quarantine operator CLI cannot reach Chroma (stdlib-only), so its removal result reports `chunks_removed: False` and names the operator sweep `scripts/prune_orphan_chunks.py`, which deletes only chunks whose `file_id` matches no `uploaded_files` row (dry run without `--confirm`, each candidate re-checked before deleting) and also removes pre-existing orphans. Retrieval needs no change: every retrieval call selects `file_ids` by SQL first through `rag_visibility.py`, so an orphan chunk can never reach a user.

### 6.7 Browser-run safety boundaries

The browser agent (`backend/browser_agent.py`, driver `backend/browser_driver.mjs`, route `POST /api/security/runs/{run_id}/browser` plus the review/cancel/live/download/judge routes in §13.2) is the only browser surface. Its safety boundaries, decided before any browser-automation capability is built, are:

- **Run gates first.** A run must be `executed`, and each mode needs its own approval flag on the run (`browser_automation_approved` / `browser_security_approved`); the two modes are never merged. Scope is re-checked at browser time and the run is owner-checked (404 for another account). The driver is synchronous, subprocess Node, 120 s timeout, at most 50 actions, and only `navigate` / `click` / `type` / `submit` / `extract` / `screenshot`; the route runs it via `asyncio.to_thread` so the event loop is not blocked while it runs. Pause/resume (stop-after-current-action holding state, resume in the same profile) and cancel are covered below.
- **Form review + per-action confirmation (SG-0650/SG-0657, implemented 2026-12-05).** A consequential action is a `submit` (`{selector, purpose}` — `form` / `purchase` / `message`, the driver executes it as a click on the selector plus the scope re-check) or a `click` whose selector matches a pinned pattern list (`type=submit`, `submit`, `checkout`, `place-order`, `buy-now`, `purchase`, `pay-now`, `send-message`, `send`, … — purpose inferred; a consequential control whose selector matches none of the patterns is not gated, and its selector is still in the `browser.<mode>` audit row). Before submitting, the caller reviews the fill plan via `POST /api/security/runs/{run_id}/browser/review` (same gates as the browser POST, executes nothing): filled values are shown, password-field values are redacted, and the response carries a `review_id` + `plan_hash` binding the review to that exact submission plan (any change to a filled value or the submit needs a new review). The browser POST requires the matching, unexpired (15 min) review for a consequential list, else 403 before anything runs; only the hash is stored (in-process, never a filled value). A confirmed execution writes a `browser.submit_confirmed` audit row (purpose + selector, never values); the review writes `browser.form_reviewed`. `extract` accepts an optional `fields` schema (1–20 `{name: selector}`) and returns structured records (`fields` + `missing`, per-field 2000-char cap); schemaless `extract` still returns page/element text.
- **Downloads (SG-0652, implemented 2026-12-03; download UI added 2026-12-06, D-BR2-3).** Downloads inherit the run gates plus a per-URL allowlist check enforced by the route (`POST /api/security/runs/{run_id}/browser` validates every navigate and download URL with `validate_download_url()` — http/https only, no credentials in the URL, host on the allowlist — before anything runs; the first failure rejects the whole request with 403). The `download` action shape is validated by `browser_agent.validate_actions` but is never forwarded to the driver: the route fetches server-side via `security_guardrails.fetch_download()` into `<profile_root>/<run.id>/downloads/` (25 MB per-file cap from `MAX_UPLOAD_SIZE_MB`, Content-Length pre-check plus streamed cap, extension/MIME allowlist — pdf/txt/csv/json/md/xml/images/audio only, no executables, scripts, markup or archives — and a magic sniff that rejects HTML/script/executable/archive bytes whatever the extension claims; the run owner is always known, so there is no legacy-open rule). Saved files are listed (`GET /security/runs/{run_id}/downloads`) and served (`GET /security/runs/{run_id}/downloads/{filename}`) owner-checked only (404 for another account), as `octet-stream` with `no-store` + `nosniff`; saves and rejections are audited as `browser.download_saved` / `browser.download_rejected` (URL + reason only, ≤200 chars). Scope is port-aware since 2026-12-05 (D-BR-7): a bare host pattern admits only the scheme default port (443 https / 80 http), a pinned `host:port` pattern only its port, in Python `check_scope` and driver `isUrlInScope` alike. The driver itself still cannot download — only explicit `download` actions are fetched, server-side; the download UI (per-run Downloads on the Security page runs list — the durable home — plus a Downloads toggle on the Runs-centre live browser row, both reading the list endpoint with same-origin links to the serve endpoint) was added 2026-12-06. A 2026-12-05 real-driver experiment (local test server only: a click on a `Content-Disposition: attachment` PDF link) found the clicked file lands nowhere in the run profile — the driver takes no download action, so Chromium's temp download is discarded when the context closes and the profile keeps no copy.
- **Live view (SG-0654, implemented 2026-12-03, snapshot slice; per-action progress added 2026-12-05).** The driver writes `browser.progress.json` into the run profile after each action (current action/URL + completed/total — never typed text, extracted text, or field values), so there IS a per-action progress signal to expose now. The live slice is: an in-process registry in `browser_agent.py` (`set/get/clear_browser_live`, thread-safe dict keyed by run id) holding mode + started_at while the driver runs, set before `run_browser_actions` and cleared in a `finally` block; `GET /api/security/runs/{run_id}/browser/live` (owner-checked only) returning the in-flight flag + mode + started_at, the whitelisted `progress` object while a run is in flight (omitted when the file is missing/corrupt, never a 500; never surfaced for a finished run), plus the `*.png` screenshots on disk under `<profile_root>/<run.id>/screenshots/` (filename + size + mtime + same-origin serve URL, oldest first, latest = newest by mtime); and `GET /api/security/runs/{run_id}/browser/screenshots/{filename}` serving one PNG to the run owner only as `image/png` with `no-store` + `nosniff` (.png only, bare name, resolved-under-dir, real file, not a symlink). Live payloads never carry extracted or typed text, results, or server paths. `GET /api/runs/live?active_only=true` includes a terminal security run while its run id is in the registry and enriches that record with `browser_running` / `browser_mode` / `browser_started_at` / `browser_latest_screenshot` / `browser_progress`; a paused run is included the same way (2026-12-06, D-BR2-4) and enriched with `browser_paused` / `browser_paused_remaining` / `browser_mode` from the paused session. The Runs centre shows a "Live — browser running (mode)" badge, a "Step N/M: action" line, and the latest screenshot image, refreshed by its existing 5 s poll. Limits: the registry is in-process only (does not survive a restart or span workers — making it durable via a disk marker was rejected: a stale marker after a crash would report a dead run as live forever, while the in-process flag correctly auto-clears on restart; the on-disk screenshots are the durable part); no live view exists before approval and there is no frontend trigger for the browser POST (a trigger without an action-composer UI cannot start a meaningful run, so it needs a product decision, not a button); a security run is already terminal SUCCEEDED before browsing, so the live flag is the only in-flight signal.
- **Intervention (SG-0655, implemented 2026-12-03, cancel slice; pause/resume added 2026-12-06, D-BR2-4).** Cancel means stop after the current action, keep partial results, status `cancelled`, and cannot resume — that was the whole story until pause/resume landed: pause is the same stop-after-current-action boundary but HOLDING state. `POST /api/security/runs/{run_id}/browser/pause` (owner-checked only) returns 200 `{pause_requested: true}` while a browser run is in flight (idempotent) and 409 when none is in flight; it sets an in-process pause flag plus an on-disk `pause.requested` marker the driver polls at the top of each action iteration (cancel is checked first, so cancel wins when both are set). The route stores the remaining validated actions in an in-process paused session (same durability limit as the live/cancel registries — lost on restart; the durable record is the `browser.paused` audit row), returns `paused: true` + the remaining count, and SKIPS profile cleanup so resume continues in the same profile dir (cookies/storage survive). `POST /api/security/runs/{run_id}/browser/resume` (409 when no paused session) runs the remaining actions in the same profile; optional body `actions` are validated and APPENDED after the remaining plan — the bounded interactive steering at a pause boundary (full live mid-run action injection is out of scope: steering happens only at a pause boundary, never mid-action, and the current action always finishes first). A combined resumed list with a consequential action needs a matching `review_id` for that combined list (D-BR-2). A pause during the download phase stops the fetch loop and holds the unfetched downloads; `{"abandon": true}` drops the session, runs cleanup, and writes `browser.pause_abandoned`. A fresh browser POST supersedes a paused session (audited as `browser.pause_abandoned`). No new DB column: paused is transient and a column would go stale on restart; paused state is surfaced via `GET .../browser/live` (`browser_paused` + `browser_paused_remaining`) and `GET /api/runs/live` enrichment (paused records are included under `active_only=true` like live ones). The Runs centre shows a Pause button next to Cancel while a browser run is in flight, and a "Paused — N actions left" line with Resume + Abandon while paused. `POST /api/security/runs/{run_id}/browser/cancel` (owner-checked only: another account 404, unauthenticated 401) returns 200 `{cancelled_requested: true}` while a browser run is in flight (idempotent on repeat) and 409 when none is in flight (finished runs and pending runs). Download-only requests set the live flag too (2026-12-05), so they are cancellable while their fetches run. It sets an in-process cancel flag in `browser_agent.py` (same lock pattern as the live registry) and creates an on-disk marker `<profile_root>/<run.id>/cancel.requested`; the driver polls the marker at the top of each action iteration, breaks, appends a cancelled marker result, and falls through the existing `finally` + single `console.log`, so partial results and screenshots already on disk survive. No kill path, no signal handling — killing the driver would lose in-memory results and risk an orphaned Chromium / locked profile. The route checks the flag between download fetches (so a cancel during the download phase stops later downloads; already-saved files stay saved) and before the driver starts (pre-start cancel skips the driver), and reads it synchronously the moment the driver returns, with no `await` before the `finally` clears the live entry — so a cancel that arrives after the driver has returned is a 409, not a cancelled response for a completed run. The current action still finishes (up to its 30 s navigate / 15 s other timeout) before the break takes effect. The run itself is never cancelled: `run.status` is unchanged, no `mirror_runstore` call — durable cancelled state is the `browser.cancel_requested` / `browser.cancelled` audit rows plus the response's `cancelled: true` plus `SecurityRun.browser_cancelled` (added 2026-12-05, D-BR-6; model column + `_add_missing_columns` ALTER, exposed in the run list/detail), so the state is queryable from the run record itself. `GET /api/security/runs/{run_id}/browser/live` exposes `cancel_requested` (and `pause_requested`) while a run is in flight, `GET /api/runs/live` enriches the record with `browser_cancel_requested`, and the Runs centre shows a Cancel button next to the Live badge (only for a server record with a run in flight; it disables to "Cancelling…" once requested and disappears with the row on the next 5 s poll, with focus restored). Steering is a separate approved action list, never the unauthenticated agent-runtime `_STEERING` dict (`agent_runtime_routes.py` has no `get_current_user` / owner check — it must not be reused). Limits: the flag and the live registry are in-process only (do not survive a restart or span workers).
- **Login / CAPTCHA / access detection (SG-0656, detection only).** `detect_access_barrier()` in `browser_agent.py` is a pure function over the existing driver output: it spots a login redirect (URL path/query tokens `login` / `signin` / `sign-in` / `auth` / `captcha` / `challenge`), a login title, a sign-in phrase together with a password prompt in extracted text, CAPTCHA markers (`recaptcha` / `hcaptcha` / `captcha`, "verify you are human"), access-denied markers, or HTTP 401/403 — since 2026-12-05 from the navigate response status directly, as well as in a driver error string. A lone "login" / "account" word in ordinary prose does not fire, and timeout / mechanical failures are errors, never barriers. The driver also stops early between actions (D-BR-8): after each navigate/click it checks the live URL + title with the same signal classes (`detectBarrierSignal` in the driver) and stops with a `barrier` marker result, so no further action runs after a barrier; text markers are still detected only at end of run (the Python detector covers them). On a barrier the route adds a `browser.barrier_detected` audit row (kind + URL only) and returns `{"barrier": {...}, "stopped": true}`; the run status is unchanged, there is no auto-retry, no bypass, no login attempt, and no credential storage. Evidence is a matched signal phrase, a page title, or a URL only (≤200 chars) — typed text, password-field values, and full page text are never echoed. Hard prohibitions: no CAPTCHA/WAF bypass tooling, no automated login, no agent-invented credentials, no retry past a barrier; the only response to a barrier is detect + stop + hand off to the user. The handoff UI (2026-12-06, D-BR2-5) is the Security page per-run "Access barrier" block, fed by `GET /security/runs/{run_id}/browser/barrier` — the latest `browser.barrier_detected` audit row as structured `{kind, url, detected_at}` (stored in the row's `poc_reference` as JSON; older rows fall back to parsing the human summary) — showing the barrier type + the blocked URL + what the user can do next: provide credentials through the review flow (a new browser run with a reviewed action list; credentials are never auto-filled, never typed past a barrier) or abandon the run (already terminal; nothing further runs). The barrier record is durable via the audit row, so the handoff survives a restart. Remaining gap: the password-field values in a form review are redacted by the review endpoint instead of a `validate_actions` guard.
- **Continuous scope enforcement + profile cleanup (SG-0659/SG-0653, implemented 2026-12-05).** Scope is enforced twice: the driver receives the run allowlist (`allowedPatterns`; an empty allowlist denies everything), re-checks the live URL after every navigate, click and submit via `isUrlInScope` (mirrors Python `check_scope`: exact host or `*.example.com` subdomains only, never the apex; port-aware since 2026-12-05 — a bare host pattern admits only the scheme default port, a pinned `host:port` pattern only its port), and stops the run with an out-of-scope result; the Python side re-validates every result URL (`check_result_urls_in_scope`, catching mid-run redirects the pre-run check never saw), merges the driver and Python flags, writes a `browser.out_of_scope` audit row, and returns `stopped: true` plus `out_of_scope` / `out_of_scope_urls`. The route calls `cleanup_browser_profile(profile_dir)` after the audit commit (failure logged, never breaks the response): browser state (cookies, storage, caches) is removed while `screenshots/` and `downloads/` are kept; a missing profile is a no-op. Real-driver containment was verified 2026-12-05 (SG-0658, local test server only, 23/23 probes in `~/workspace/browser-driver-verify/run_real_driver_probes.mjs`): pages cannot `fetch()` a `file://` URL (including host credentials), storage set in one run's profile is invisible in another's, and out-of-scope network is stopped by the driver. Recorded boundary: the driver launches Chromium with `--no-sandbox` unconditionally, because the Chromium process sandbox cannot be enabled in this environment at all — as root Chromium refuses to run with it on, and as a non-root user the sandboxed browser process crashes on launch (SIGTRAP, this VM lacks the kernel support the sandbox needs; probed 2026-12-05 with `chromiumSandbox: true`). The sandbox is therefore a deployment-environment property, not a driver toggle: on a host where the agent runs non-root on a sandbox-capable kernel, the flag should be dropped. SG-0648 is Implemented (2026-12-06, D-BR2-1): the probes were re-run and extended (29/29 — cookie separation across profiles added to the storage/file/scope probes, `test-results/br2-real-driver.log`), the stale "no playwright-core" decision text corrected, and the sandbox limitation named explicitly in the row's decision text rather than claimed.

### 6.8 Secret and PII redaction (2026-12-05, SG-0148/SG-0365/SG-0543/SG-0582)

One redaction vocabulary lives in `backend/response_events.py` (`redact_secrets`, `redact_pii`, `redact_secrets_and_pii`) and is mirrored in `backend/contracts.py` (`_SECRET_PATTERNS`); a drift test pins the two pattern sets to parity. Since the 2026-12-06 stabilisation batch 3 (D-STAB3-1/D-STAB3-2) the `response_events` set is the CANONICAL one: `llm.sanitize_error` (used by the eval/compare/chat-stream routes, `[:500]` cap preserved at each call site) and the opt-in `hooks.redact_sensitive_hook` both delegate to `redact_secrets` instead of keeping private pattern lists — the old `sanitize_error` list missed GitHub/AWS/Slack/Hugging Face/GitLab tokens, JWTs and private keys (and its Bearer pattern never matched: a raw string with a doubled backslash), and the old hook list covered only 4 shapes. The old generic 40+-char catch-alls are dropped, not narrowed: a bare long base64/hex run is not attributable to a credential, and redacting it destroyed diagnostic value — git SHAs, SHA-256 and content hashes now survive redaction, pinned by test. `memory/defense.py` mirrors the full canonical coverage as named `block` entries (it keeps its own list because it needs `(name, severity)` metadata and block-vs-redact semantics) and now masks block matches in `redacted_text`, so a scan report cannot itself leak the secret. `contracts` keeps its own parity-guarded list deliberately — its marker contract differs (`[REDACTED]`, `Bearer ` prefix preserved) for the public error envelope. `cassette.py`'s `_SECRET_BODY_KEYS` is separate by purpose: it matches JSON key *names* in recorded cassettes, not secret values. Patterns cover GitHub/AWS/Slack/Hugging Face/GitLab tokens, generic `api_key`/`secret`/`password`/`token`/`client_secret` assignments (key name preserved, value replaced), private-key blocks and JWT-shaped tokens; PII covers e-mail, phone, SSN-like and card-like (15–16 digits only, so 13-digit millisecond timestamps are not redacted) numbers and IPv4. Redaction is applied at the logging boundary, not at call sites: `backend/log_redaction.py` provides a stdlib `RedactingFilter` (redacts `record.msg`/`record.args`, including nested values) installed once on the root logger and a loguru patcher, both wired in `main.py` — so all ~170 backend `logger.*` calls are covered instead of the two call sites `redact_secrets` originally had. Skill execution results/errors and script stdout/stderr are redacted before return (`skills/executor.py`, `skills_v2_routes.py`). Boundaries, recorded: free-form names are not pattern-matchable and are NOT claimed redacted; formatted exception tracebacks are produced after log filtering, so the redaction boundary for tracebacks is `normalize_error`; provider-key values are never logged (names-only presence checks).
### 6.9 Ownership checks: which layer to use (2026-12-07, D-OPT9-6)

Ownership is checked in three places because three different questions are being answered — they are layers, not competing implementations of one check, and unifying them was deliberately rejected (P2-5). A new route author picks by question: (1) **Row claim / row visibility** — the per-domain ownership modules (`backend/chat_ownership.py`, `file_ownership.py`, `design_ownership.py`, `generated_media_ownership.py`, `media_ownership.py`, plus `legacy_adoption.py` / `legacy_inventory.py` / `legacy_quarantine.py` for the operator CLIs). Each domain keeps its own claim flow because each domain's legacy shape differs (project-linked vs standalone, blobs with no owner column, sidecar JSON, on-disk design dirs); the claim rule is always row + durable `security_audit` row in one commit, never overwriting an existing owner. (2) **Visibility inside a query** — the SQL scope helpers (`api_routes/common.py::visible_chat_scope`, `Chat.visible_to` / `UploadedFile.visible_to` in `models.py`). These are the query-time projection of (1)'s visibility rule, not a second check — a route that lists or reads rows filters with them; a route that changes ownership calls (1). (3) **Agent tool-call permission** — `backend/permission_policy.py` (`RiskPolicy`, `PERMISSION_MATRIX`: blacklist > whitelist > tool default). This never decides row ownership; it decides whether an agent may run a (possibly destructive) tool call, and is imported only by `permissions_routes.py`, `code_agent.py` and `hooks.py`. No wrong-owner hole was found by the auth scan, and no facade module is provided — a facade nobody calls would be a fourth way, not a unification. See §6.5–§6.6 for the claim and legacy rules themselves.
---

## 7. Provider & Model System

### 7.1 Supported Providers

| Provider | ID | Cloud/Local | Key Required | LiteLLM Prefix |
|----------|-----|-------------|--------------|-----------------|
| Anthropic | `anthropic` | Cloud | Yes | `anthropic/` |
| OpenAI | `openai` | Cloud | Yes | `openai/` |
| NVIDIA NIM | `nvidia` | Cloud | Yes | `nvidia_nim/` |
| Together AI | `together` | Cloud | Yes | `together_ai/` |
| Groq | `groq` | Cloud | Yes | (none) |
| OpenRouter | `openrouter` | Cloud | Yes | (none) |
| DeepSeek | `deepseek` | Cloud | Yes | `deepseek/` |
| Mistral | `mistral` | Cloud | Yes | (none) |
| Gemini | `gemini` | Cloud | Yes | `gemini/` |
| Ollama | `ollama` | Local | No | `ollama/` |
| Smart gateway | `gateway` | Local proxy | Optional | OpenAI-compatible base URL |

### 7.2 Model Discovery — Two-Tier System

**Tier 1: Live API Fetch** (`fetch_models_from_provider` in `providers/model_discovery.py`)

For each provider with a linked API key, the backend queries the provider's actual model listing endpoint:

| Provider | API Endpoint | Auth Method |
|----------|-------------|-------------|
| OpenAI | `GET /v1/models` | Bearer token |
| Anthropic | `GET /v1/models` | x-api-key header |
| Gemini | `GET /v1beta/models` | Query param (`key=`) |
| NVIDIA NIM | `GET /v1/models` | Bearer token |
| Together/Groq/OpenRouter | `GET /v1/models` | Bearer token |
| DeepSeek/Mistral | `GET /v1/models` | Bearer token |

Models are filtered to remove non-chat ones (embedding, vision, dall-e, whisper, moderation, rerank, etc.) using keyword matching against `_NON_CHAT_MARKERS`.

**Tier 2: Curated Fallback** (`CURATED_MODELS`)

If live fetch fails (offline, bad key), curated defaults are shown so the provider isn't invisible:

```python
CURATED_MODELS = {
    "claude-sonnet-4":   ModelInfo(id="claude-sonnet-4", …, litellm_id="anthropic/claude-sonnet-4"),
    "gpt-4o":            ModelInfo(id="gpt-4o", …, litellm_id="openai/gpt-4o"),
    "nim-llama-3-3-70b": ModelInfo(id="nim-llama-3-3-70b", …, litellm_id="nvidia_nim/meta/llama-3.3-70b-instruct"),
    # ... (full list in providers/compat.py)
}
```

### 7.3 Ollama Integration

Ollama gets special treatment:

```python
async def list_ollama_models():
    # 1. Query local Ollama server: GET /api/tags
    # 2. If unreachable, try to auto-start `ollama serve` in background
    # 3. Query again after a delay
    # 4. Return real pulled models only
```

The `_try_start_ollama()` function in `providers/ollama.py` **actually spawns** a detached `ollama serve` process (located via `shutil.which("ollama")`) when the server is unreachable and the binary is installed. It runs at most once per backend process; the child handle is tracked globally and terminated by `_cleanup_ollama()` on application shutdown (see the `main.py` lifespan). If Ollama is not installed, discovery simply returns no local models — you can still run `ollama serve` manually if you prefer.

### 7.4 Model Resolution

Model IDs flow through the system in this format:

- **Ollama models:** `ollama:llama3.2` (accepted input) → resolved to `ollama::llama3.2` with `litellm_id="ollama/llama3.2"`
- **Dynamic cloud models:** `openai::openai/gpt-4o` → `::` separator between provider_id and litellm_id (this is the format `/api/models` returns)
- **Curated models:** `::`-prefixed IDs matched against `CURATED_MODELS` by litellm_id

The `_resolve_model()` function in `llm.py` handles all three formats; unknown IDs make `/api/chat/stream` fail fast with a 400 `Unknown model`.

### 7.5 Provider Key Management

Users can link API keys entirely from the Settings UI — no `.env` editing required. Keys are **per-account** (2026-12-04, SG-0094/SG-0147): the `provider_keys` table has a nullable `user_id` FK to `users.id` and a composite PK `(provider_id, user_id)`, so each account holds at most one key per provider. Resolution for a user is their own DB key first, then the operator env key as an explicit fallback, then no key. Rows with `user_id = NULL` are legacy (pre-scoping, unattributed — provenance does not exist and must not be guessed): they are **never resolved**, are listed as legacy presence only with no masked fragment, are deletable by any authenticated account, and are replaced by an owned row when an account re-enters the key (re-entry, not silent re-assignment; there is no claim flow for legacy keys). Key set/delete writes a `security_audit` row (`provider_key.set` / `provider_key.delete`, no key material).

- **PUT** `/api/settings/providers/{id}/key` — Save a new key for the signed-in account (stored in SQLite `provider_keys` table, encrypted with Fernet)
- **DELETE** `/api/settings/providers/{id}/key` — Remove the signed-in account's key, or a legacy (ownerless) key
- **GET** `/api/settings/providers` — List all providers with masked key status for the signed-in account (legacy rows show `legacy: true` with no masked fragment)

The `resolve_api_key()` function checks the caller's own database key first (Fernet-encrypted `provider_keys` table), then falls back to `.env` values:

```python
async def resolve_api_key(provider_id: str, db: AsyncSession, user_id: str | None = None) -> str | None:
    db_keys = await get_db_keys(db, user_id=user_id)
    if provider_id in db_keys:
        return db_keys[provider_id]
    return get_static_env_key(provider_id)
```

With no user context at all (background work with no account in scope), `get_db_keys` returns `{}` and only the env fallback applies — never another account's key and never a legacy row. On request paths the resolver falls back to the `tool_owner_id` context variable `bind_tool_owner` sets, so call sites that do not thread the user explicitly still resolve as the requesting account. The OAuth callback stores the user id from the verified state token on the `oauth:<name>` row, and the gateway status/config routes resolve through the same user-scoped resolver.

---

## 8. Chat Streaming

### 8.1 Route Handler (`POST /api/chat/stream`)

The request body (`ChatStreamRequest`) includes:

```json
{
    "chat_id": null,         // null = create new chat
    "model": "openai::openai/gpt-4o",
    "messages": [{"role": "user", "content": "Hello"}],
    "file_ids": [],
    "temperature": 0.7,
    "max_tokens": 1024,
    "regenerate": false,
    "web_search": false,
    "reasoning_effort": "medium"
}
```

Processing pipeline (implemented in `api_routes/chat_stream_routes.py`; in order, all best-effort steps fail open with a log warning):
1. **Model validation** — unknown models are rejected with a fast 400 before any resources are allocated
2. **Web search** (optional) — live results injected as a system message
3. **Chat resolution** — find existing or create new `Chat` record
4. **File context** — RAG retrieval over attached files, folded into the latest user message
5. **Response Intelligence** — intent/style analysis → system-prompt guidance (including the output-quality behaviours: assumption checks, error detection/reconsideration, debugging diagnosis-first, behaviour-preserving refactoring, minimal edits, implementation summaries, preservation, separated explanation/code, verified-vs-inference, and content-driven layout selection — comparison requests get a comparison-table structure; plus the response-quality cluster: citation grounding (cite only retrieved ids), uncertainty communication, facts-vs-recommendations separation, minimal disclaimers, no-repetition, output consistency, and preservation of an explicitly requested format — JSON, table, numbered list, bullet list or code block — which is recorded in `constraints["structure"]` and wins over inferred layouts); user's stored preferences override detected style. A fixture-only output eval harness (`response_intelligence/output_eval.py`) pins these behaviours with good/degraded fixture replies; it runs in tests only and never gates a live reply. The calculator tool verifies bounded arithmetic exactly (four operations plus integer powers and modulo) and capability routing detects arithmetic anywhere in the message, with a date guard; tool results are semantically validated in the executor
6. **Clarification gate** — ambiguous short requests short-circuit into a `clarification_request` event with interpretation options (no provider call)
7. **Cross-session memory** — relevant past-chat summaries injected as context
8. **Safe context truncation** — token budgeting before provider routing
9. **Stream** — `llm.stream_response_events()` yields canonical response events; SSE heartbeats keep the connection alive
10. **Persist atomically** — user + assistant messages saved in one commit (orphaned-chat cleanup on disconnect/error); rolling summarization fires in the background
11. **Uncertainty post-processing** — hedges are applied to the *stored* text only, never the live stream

Performance bounds on this path (P1 performance cluster, 2026-12-05). Concurrency is a separate concern from the per-minute rate limits in `ratelimit.py`: `backend/concurrency.py` caps in-flight work at per-user 4 / global 16 concurrent chat generations and per-user 2 / global 8 concurrent uploads; excess work is rejected fast with 429 + `Retry-After`, never queued silently. The generation guard sits after validation, so 400/413/415 fast failures never consume a slot, and the clarification short-circuit takes no slot. Stage timings come from `backend/stage_timing.py` (`StageTimer`): the streamed `generation_details` event carries `stage_timings_ms` (`retrieval_ms` when files are attached, `memory_recall_ms` when saved memory applies, `context_build_ms`, generation `first_text_ms` + total, `tool_execution_ms`, `persistence_ms`) plus a `Stage timings | …` log line; the stored `generation_json` is re-serialised after persistence so it matches the streamed event. `first_text_ms` is measured from route entry, so it includes auth, chat creation, memory recall and context build; memory recall skips the embedding query entirely when the collection is empty (an empty collection has no records for any scope), and since stabilisation batch 4 (2026-12-06) also when the calling account has no in-scope memories — a cheap scoped existence probe (`collection.get`, ids only, limit 1, same `where` as the query) runs before the embedding, so an empty account costs ~1 ms instead of ~350 ms (measured: 343.7 ms -> 0.9 ms median on a 300/200-memory fixture). The recall keyword pool is bounded by term relevance, not by an insertion-ordered cap: a `where_document` prefilter (`hybrid_retrieval.keyword_where_document`, at most 32 terms x 3 case variants) fetches full documents only for records containing a query term (6 rows fetched of 300 for a rare-term query; the 500 cap stays as the degenerate-case bound, with a zero-match fallback to the unfiltered pool); a stopwords-only query skips the pool fetch. The document-RAG hybrid path (`rag.retrieve_hybrid_chunks`) uses the same prefilter. Recall performs no Chroma writes in steady state: `touch_memory` touches a record on its first recall and at most once an hour after that (`TOUCH_MIN_INTERVAL_SECONDS = 3600`), so `access_count` / `last_accessed` are hour-granular, not per-turn exact (steady-state recall 400.7 ms -> 375.0 ms mean over 10 repeated turns; the top record's access_count goes 10 -> 1). Populated-account recall and hybrid RAG latencies are embedding-dominated (~300-400 ms) and flat within run-to-run jitter on the fixture; recall quality is unchanged — before/after top_k identical on all 8 memory + 4 RAG fixture queries. Known limit: ChromaDB 1.5.9 `$contains` is case-sensitive (`PRAGMA case_sensitive_like = ON`), so a mixed-case-only term occurrence (`GitHub`, `iPhone`) can be missed by the keyword side; the vector side is case-insensitive and still finds such records semantically. All tool-output and log bounds live in one table, `backend/resource_limits.py` (26 entries: tool result 8000 chars, skill stdout/stderr 8000, upload 25 MB, chat messages ≤ 200, `max_tokens` ≤ 128 000, and the rest). On the frontend, `response_controller.js` coalesces text deltas through a 16 ms rAF flush and exposes `destroy()` (cancels pending rAF, clears all three buffers, marks finalized) and `getRenderStats()` (flush count, total/max flush ms); `chat.js` destroys the controller after each stream. The generating indicator is set only once generation is committed — after the routing evaluation — so a routing abort never flashes a false "Generating" state; measured 97–114 ms after Send in the real app. Measured budgets: TTFT median ~100 ms / p95 ~150 ms on the isolated suite with the deterministic provider fixture (43 ms median in the real app with the mock provider); 500 streamed deltas render with p95 frame gap 33.3 ms; a 1000-message history load is a single indexed query (~30 ms focused). Chat history is paged since stabilisation batch 5 (2026-12-06): `GET /api/chats/{id}` returns the latest 200 messages by default (`limit` 1–200, `before` cursor for older pages, `has_more` + total `message_count`), still streamed in 64 KiB chunks, and the history revision is one aggregate query (`SELECT COUNT(*), group_concat(id, char(0) ORDER BY id) FROM messages WHERE chat_id = ?`, hashed exactly like the old id-list hash, so the digest is byte-identical) instead of loading every message id into Python — measured on 1,000/25,000-message fixtures: revision read 17.2/221.9 ms → 8.8/44.2 ms, 275 KB/5.8 MB traced peak → 50 KB/674 KB; full history read 201/3,931 ms → 64/105 ms for the 200-message tail page, 3.1/72 MB traced peak → 0.8 MB, 0.53/13.2 MB response → 0.11 MB; a stream turn on the 25k chat 807.6 ms → 262.4 ms (the three per-turn revision scans were ~666 ms of it, now ~133 ms). The first GET to the route costs ~1,030 ms even on the pre-batch code (first-call warm-up, measured 1,081 ms baseline) while steady state is ~21–26 ms for the page, so the hot-path test warms the route before timing it. The frontend opens on the latest page and offers an explicit "Load older messages" button (scroll position preserved across prepends); Find searches loaded messages only and says so. Comparison pages through the whole history deliberately. The buffered 25,000-message case still exceeds a 512 MiB cap (SG-0159) — the streaming JSON export remains the whole-history path. Stabilisation batch 12 (2026-12-07, D-STAB12-1/D-STAB12-2) adds a pure-function temporal factor to recall scoring (`memory/retrieval.py::score_memory_candidates` + `temporal_factors`): candidates whose content-word Jaccard similarity is ≥ 0.25 form a near-duplicate fact group, the newest member is the current instance and older members are demoted ×0.5 for current/neutral queries (only when ≥ 60 s older than the newest member — records created within the same minute are effectively simultaneous, so no member is "superseded" among them; this guard was added after the full suite caught a real regression in the batch-4 recall fixture, see the batch-12 VERIFIED section), never for past-intent queries (markers: before / previously / used to / earlier / in the past / former / history / what was / did i / was my / was the); the current instance gets no boost (×1.0). The entity signal as a parallel third fused rank was tried and REJECTED on Sangam's own fixtures (0.5 vector / 0.3 keyword / 0.2 entity blend: MRR 0.762 vs 0.786 baseline; a third RRF rank is vacuous because the rerank blend ignores RRF scores) — the pre-existing additive entity boost stays. Fixture evidence (`tests/data/memory_recall_eval.json`, 10 memories / 7 queries, simulated vector rankings, no model calls): baseline recall@3 7/7, recall@5 7/7, top-1 4/7, MRR 0.786; shipped recall@3 7/7, recall@5 7/7, top-1 6/7, MRR 0.929, with no recall regression. The batch-4 bounds (keyword pool cap 500, embedding skipped when the account has no memories, touch throttled) are untouched.

### 8.2 Provider Routing (`stream_response_events`)

`llm.py` is a facade over the `providers/` package. `stream_response_events()` (and the chunk-level `stream_completion()`) delegate to `providers/__init__.py`, where the enhanced routing layer (`providers/enhanced/`) scores providers on cost/latency/capability before dispatching:

```python
async def stream_response_events(model_id, messages, db, temperature, max_tokens, reasoning_effort, message_id, request_id):
    model = _resolve_model(model_id)  # Convert app model_id → ModelInfo
    if model.provider_id == "ollama":
        async for event in ollama_provider.stream_response_events(...):
            yield event
        return

    # Cloud provider: OpenAI-compatible adapter or LiteLLM fallback
    api_key = await resolve_api_key(model.provider_id, db)
    async for event in provider.stream_response_events(...):
        yield event
```

Events are built by `ResponseEventBuilder` (`response_events.py`), which normalizes provider-specific chunks (including reasoning content) into the canonical event stream. Unknown/inaccessible models are filtered through `inaccessible.py` markers.

**Ollama streaming** uses its native `/api/chat` endpoint with SSE parsing for better support of reasoning models:

```python
payload = {"model": model.name, "messages": messages, "stream": True, "options": {...}}
async with client.stream("POST", endpoint, json=payload) as response:
    async for line in response.aiter_lines():
        chunk = json.loads(line)
        content = chunk.get("message", {}).get("content", "")
        if content:
            yield content
```

### 8.3 Agent tool behaviour (2026-12-05, SG-0264/0265/0268/0269/0273/0277/0278/0282/0284)

**Tool necessity (SG-0264/0265/0278).** One decision judges all three rows: `capability_decide` over the Phase 6 `tool_need`/`capability_hint` from `classify_query_mode` + `detect_intent_signals`. The offered tool set is `decision.filtered_tools`, which the chat provider path uses directly as the tools the model may call — narrowing it genuinely narrows what the model can call. The fall-through offers no tools with `tool_requirement="none"` (previously it offered all 12 while claiming none were needed); code/artifact escalation branches and analysis+filesystem context deliberately keep all tools (pinned by existing tests). The no-tool branches offer nothing from the builtin vocabulary but pass through any enabled non-builtin tool — the heuristic cannot judge a tool outside its vocabulary, and the provider loop drops model calls for unoffered tools (a custom `test_tool` in `tests/test_e2e.py` proved it: with only that tool registered, a signalless message offered [] and the model call was dropped). A labelled eval set (`response_intelligence/tool_necessity_eval.py`, 58 cases: 19 no-tool, 13 file, 9 web, 5 code-exec, 6 calc incl. the "March 3/4" date-guard negative, 2 charts, 5 code/artifact with selection N/A) scores the real pipeline: need accuracy 58/58, tool-selection accuracy 53/53, 0 false positives on the no-tool slice (thresholds ≥ 0.90 / ≥ 0.90 / 0). The eval is test-time only; live-model quality is never claimed from it. Heuristics that make the thresholds: explicit edit/write keywords, a filename/path token implying filesystem context, "weather" as a current-information web trigger, and the direct-answer branch running after the explicit and web-context branches.

**Parallel / sequential execution (SG-0268/0269).** `ToolExecutor.execute_planned(calls)` plans groups via `agent_runtime/loop.py::plan_tool_calls` (`reads` edges → later groups; duplicate/unknown-dep/cycle → ValueError), runs groups in order with `execute_multiple` inside a group, and returns results in input order. The chat provider path calls `execute_planned` (model calls carry no `reads`, so they land in one group — behaviour unchanged, the planner is now the execution mechanism). Runtime matrix: Chat provider path — parallel within a turn, sequential across turns; ToolExecutor — `execute_planned` honours `reads`; Code agent loop — SEQUENTIAL BY DESIGN (per-call approval gates block on user decisions, budget/loop-detection are per-call; parallelising would change approval UX); Workflows — DAG topological order, a node sees only earlier nodes' outputs via `{{nodes.x}}` templates, tool nodes read-only allowlisted (web_search, code_map); Skills — `execute_chain` runs steps sequentially, each step receiving accumulated context; agent_runtime `/plan` endpoint — planning only, no execution.

**Chat tool retries (SG-0273).** Bounded retry inside `ToolExecutor._execute_inner` around the handler invocation only: max 2 retries (3 attempts), backoff `retry_backoff_base * (attempt+1)` (default 0.1 s, injectable for tests). Retried only when the tool is read-only (`tool_def.read_only`) AND the failure is transient (`TimeoutError`, `ConnectionError`, `OSError` raised by the handler). NEVER retried: validation errors, unknown/disabled tools, hook blocks, semantic-validation failures, handler error dicts (already classified errors), any mutating tool (write_file, edit_file, run_bash, execute_code, generate_image — a failed write may have partially applied; retry could double-apply). Retry attempts are logged. Workflow node retries and skill retries are unchanged (already verified).

**Cancellation (SG-0277).** `ToolExecutor.cancel_all()` interrupts in-flight tools: `execute_multiple` tracks its in-flight tasks in `_active_tasks` (removed on completion), and `cancel_all()` cancels them; a child `CancelledError` becomes an error ToolResult (`error="cancelled"`), while cancellation of the gather itself (stream Stop) still propagates `CancelledError`. Matrix: ToolExecutor (chat provider path, clarification) — in-flight tools ARE interrupted via task cancellation, proven by test; Chat stream Stop — closing the SSE stream cancels the stream task and `CancelledError` propagates through the provider loop (executor re-raises it), plus the existing browser check that Stop cancels an Agent initialisation; Code agent `run_agent` — abort is step-boundary only BY DESIGN (never kills a tool mid-call — half-written files); Workflows — `should_stop` checked between nodes only, in-flight node runs to its timeout; Skills executor — task cancellation propagates (tenacity retries only `RETRYABLE_EXCEPTIONS`; `CancelledError` is not retried), proven by test; Media jobs / crawls — cancel flags checked between steps, in-flight step runs to completion (existing flag tests); Browser agent — driver early-stop between actions.

**Semantic result validation (SG-0282).** `tools/result_validation.py` now validates all 12 builtin tools: calculate_arithmetic (recompute), web_search (relevance/completeness), read_file (path match), list_files (entry shapes), write_file (`ok` + path matches requested + `size == len(content)`), edit_file (`ok` + path matches + `replacements == 1`), execute_code (`returncode` is int, `stdout`/`stderr` are strings — a non-zero returncode is legitimate, not invalid), run_bash (`ok` is bool + `returncode` int + `stdout`/`stderr` strings + `command` matches requested command), generate_image (`image_url` + `media_id` non-empty strings, `mime_type` starts with `image/`, `markdown` contains the URL), code_map (shape of explain/path results), bar_chart/line_chart (non-empty title matching the request, rows list of {label non-empty str, value finite number}, `kind` matches for line). Relative returned paths are resolved in workspace terms (the same as relative requested paths), not against the process CWD. An invalid result becomes an error ToolResult, never a good result; handler error dicts are never validated.

**Connector tools (2026-12-06, SG-0671, connector programme).** A connected connector's capabilities become tools named `connector_<name>_<search|read|action>` in the same global tool registry and the same `ToolExecutor` path as builtins and MCP tools (`mcp_<server>_<tool>`). They are registered on OAuth connect and unregistered on disconnect; the handler runs the capability through `backend/connector_service.py`, so the same server-side permission enforcement applies — a tool call without the permission returns an executor error result, never a silent empty result. See `docs/connectors/CUSTOM_CONNECTOR.md` for the manifest, permission model, and boundaries.

**Mock provider through the agent loop (OPT-2, Phase 2B, 2026-12-07, F-OPT2).** The mock provider (`providers/mock_provider.py`, enabled only by `TEST_MODE=1` + `SANGAM_MOCK_PROVIDER=1`) used to be wired only into the chat-stream path; the agent loop (`code_agent.run_agent` → `_llm_with_tools`) went straight to litellm and failed every mock run with `No API key configured for provider 'mock'`. `_llm_with_tools` now branches first: when the resolved provider is `mock` and the test flags are on, it delegates to `MockProvider.complete_with_tools` and returns a duck-typed litellm `ModelResponse` (`.choices[0].message.{content, tool_calls}`, `.finish_reason`, `.usage=None` — usage unknown, never estimated); `_resolve_model` still raises for the mock when the flags are off, so the mock is unreachable in production, and the live-provider path (key resolution order, litellm call) is untouched. The mock's tool behaviour is scripted and deterministic, in priority order: after a tool observation it returns a final answer (runs terminate in at most 2 model calls); an explicit JSON directive `{"tool": ..., "arguments": {...}}` in the task is emitted verbatim; the Design Studio task shape `Save the entry page at <path>` emits `write_file` with a canned responsive HTML page embedding the brief; verb heuristics cover `list_files` / `read_file` / `write_file` / `code_map` (arguments parsed from the task); otherwise a final text answer echoing the task. `web_search` is deliberately not a heuristic (the live search path is dead in this environment — F-OPT7); a chosen tool is emitted only if the run offers it. This unlocks local agent runs, Code Agent file writes (which park on the existing durable approval gate — `write_file` is approval-gated by default — and resume via `POST /agent/approve/{id}`), and Design Studio generation without a live key. There is no server-side pause endpoint for agent runs: Cancel is the client-side SSE abort (the UI Stop button), Pause is the approval park, Resume is approving or re-running; an abandoned parked run resolves as `timeout` after the 120 s approval window, never hangs, and the server stays healthy. Measured live (fresh server, mock on): agent `list_files` run 0.03 s, code-agent write with approval 0.47 s, design generate 0.54 s, live-provider model with no key still fails with the exact old error in 0.01 s (before: all three mock surfaces failed in ~0.02 s with the key error).

**Per-integration fallbacks (SG-0284).** `tools/fallbacks.py` maps a tool to the markers of its integration being unavailable and a tailored message (what is unavailable + the alternative); the executor appends the message to the result content when a handler error dict or handler exception matches, so the model can relay it and the turn continues as ordinary chat (never crash/hang). Matrix: web_search (DuckDuckGo via httpx/bs4 — deps missing / network failure / non-200), generate_image (image-gen engine — flag off / no account / engine failure), code_map (code graph — build failure), provider-level unsupported model tool use → ordinary chat (existing, fixture-tested), Ollama without tools → `allow_tools=False` (existing). File tools and calculator/charts have no external integration — errors already specific, no fallback entry. `execute_code` has no entry: its schema enum (`language: ["python"]`) rejects other languages in argument validation before the handler runs, so its "Unsupported language" branch is unreachable through the executor (pinned by test). `run_bash` has no entry (local sandbox; a timeout is a failure, not an unavailable integration).

### 8.4 Automatic web search + research ranking and synthesis (2026-12-05, SG-0286/0287/0291/0292/0293/0294/0295)

**Automatic current-information detection (SG-0286/SG-0287).** Ordinary Chat previously searched the web only when the user asked — Research mode or the per-reply Web search toggle. The chat route now also searches automatically: `response_intelligence/current_info.py::needs_current_info` (pure, deterministic) fires on recency language ("latest", "today", "current", "recent", "yesterday", "breaking", "up to date", "news", "what happened", "who won", "this week/month/morning", "right now", "just announced", "what's new"), explicit web-search verbs ("search the web/for/online", "web search", "look up", "google", "find information", "browse the web") and "weather" (inherently current, per D-AB-1). Suppressors always win: negation ("without/no/don't/do not/never search", "no web", "offline", "from memory"), file scope ("search my files", "in this project/codebase", "recent files", "current project/account/file/directory/balance/code") and first-person history ("what did/have i", "my schedule/calendar"). A bare "search" alone does not fire ("the history of search engines" stays a plain question); a bare "google" does (matches the existing explicit web-search keyword). The route applies it only when the client did not request search, the turn carries no audio input (the audio contract forbids web search on those turns), and the account allows web search (`webSearchEnabled` is the opt-out for both paths); the manual `web_search: true` path is unchanged. The auto-trigger is visible: `web_search_auto: true` in the run details and a `web_search_auto` SSE event (reason) rendered by the frontend as a small "Searched the web automatically — {reason}" note on the reply (`chat-auto-search`, plain text, not a chip — the search already happened). A labelled eval (`response_intelligence/current_info_eval.py`, 48 cases: 24 search / 24 no-search, test-time only) scores the real detector: detection accuracy 48/48, 0 false positives, 0 false negatives (thresholds ≥ 0.90 / 0). Live web-search results are never claimed from the eval — the browser check uses the fixture search.

**Research ranking (SG-0291/0292/0293/0294).** `research/deep_research.py` ranks retrieved sources by a recorded rule set (not tuned to any live corpus): base URL 0.3 + retrieved text 0.5 + length up to 0.2; semantic relevance to the question up to +0.15 (weighted keyword recall, title counts double); credibility authoritative +0.15 / low −0.2; recency ≤1y +0.15, ≤3y +0.05, >10y −0.1; primary source +0.15 / tertiary −0.05; capped at 1.0. The relevance weight is 0.15 by design: a retrieved source's base is already ~0.8, so a 0.25 term saturated the cap for every fully-relevant source and left credibility/recency/primary with nothing to differentiate (the ranking eval caught it: 7/13 pairs at 0.25, 13/13 at 0.15). Credibility (`assess_credibility`: explicit field wins, else .gov/.edu/.ac.* domain, else "standard") and source kind (`assess_source_kind`: explicit `source_kind` wins, else a `source_type` mapping — official-statement/research-paper/dataset/documentation/press-release/law → primary; news/blog/review/summary/commentary → secondary; encyclopaedia/aggregator/directory → tertiary — else "unknown", never guessed primary) are explicit assessments attached to every curated source (`credibility_level`, `source_kind`, `relevance_score`), not hidden score terms. `compare_sources` returns the ranked list with a `rank_reasons` list per source plus a `comparison` summary (best per dimension, counts by credibility and kind). `run_job` passes `job.question` as the ranking query. A pairwise eval (`research/research_eval.py`, 13 pairs, test-time only, fixed "now" 2026-12-05) proves each dimension moves the ranking in isolation (identical text, differing only in that dimension) and the comparison view agrees with the scores (13/13). No live credibility lookup is invented.

**Research synthesis (SG-0295).** `write_report` gains a "## Synthesis" section: `synthesize_learnings` groups learnings by `claim_key` when present (otherwise by first-keyword topic) and writes one integrated paragraph per group citing ALL of its sources, built by keyword-level recombination (distinctive content words in first-appearance order, capped at 12) — never by copying a source sentence. `measure_copy` flags a paragraph whose longest verbatim word-run with any single source is ≥ 8 words or ≥ half its words. The synthesis eval (`research_eval.py`, fixture learnings: two two-source claims + one singleton, test-time only) requires every multi-source group to yield one paragraph citing ≥ 2 sources with no paragraph a copy (measured longest runs 1 word, ratios ≤ 0.09); the stitched-quotes baseline (one paragraph per source, quoting its text) fails both checks, proving the section adds integration rather than restating the Evidence notes. Findings / Evidence status / Sources / Evidence notes and the uncited-claim 422 are unchanged. Live-model synthesis quality (the model writing integrated prose) stays out of scope — only the deterministic structure and its measurement close here.

**Research verification (SG-0300/0301/0302/0303).** Date-aware ranking now works end-to-end, not only in the eval: `websearch.SearchResult` carries `published_at` (Tavily `published_date`, Brave `page_age` passed through — `_recency_bonus` only credits ISO-parseable dates; DuckDuckGo Lite supplies none, so on the default provider date-aware ranking degrades to credibility-only and a dateless source earns no bonus and no penalty), propagated by `_default_search` and `run_job` into sources and learnings, so a fresh authoritative source ranks above a stale weak one in a real job. `run_job` spends a depth level only while `assess_evidence` says the evidence is insufficient (fewer than 2 sources or fewer than 40 words) and stops as soon as it is sufficient; the per-round assessments are recorded on the job (`ResearchJob.evidence_json`, surfaced as `evidence` in the job output) — a job whose evidence stays thin after depth is exhausted still completes `done` and its report labels the findings provisional. Report claims are checked semantically as well as structurally: `assess_claim_support` requires at least two shared content words (≥ 5 letters) between a claim and each cited source — the threshold is two, not one, because a single shared word let a pasta recipe "support" a Mars claim via "water" — and unknown ids count as unsupported; unsupported claims are flagged in the report's "## Evidence status" section and returned as `claim_support` by the report route, never silently dropped. Ordinary provider replies are now covered by a citation-grounding check too: `response_intelligence/output_eval.py::check_reply_url_grounding` verifies every URL a reply cites against the turn's retrieved web-result URLs (normalised: trailing punctuation and one trailing slash stripped, scheme+host lowercased); the chat route runs it when the turn used web search and stores the result additively in `generation_details` as `citation_grounding` (`{passed, note, unknown_urls}`), yielding a `citation_grounding` SSE event on failure — the reply is never rewritten or blocked, and the Inspector shows a "Citations ungrounded" row only when the check failed. This is the one production-called checker in `output_eval.py` (its "Test-time only" note records the exception); bracket-id grounding stays with the research-report path, because the provider is never shown system ids and hyphenated bracket tokens in free text are ambiguous (a date like `[2024-06-01]` would false-positive). Live web-search results and their dates, live-model claim quality, and live-provider citation behaviour stay out of scope.

### 8.5 Chat behaviour (2026-12-05, SG-0351/0352/0353/0356/0363/0477/0502)

**Reference resolution (SG-0352/SG-0353).** Deictic follow-ups ("Explain that", "Summarize the previous one", "Do the same thing again") resolve against the most recent substantive prior USER turn: `response_intelligence/reference_resolution.py::find_antecedent` skips deictic follow-ups and turns under 3 words, extracts the topic (a `what is`/`explain`/`tell me about`/`describe`/`define X` question → X, an imperative `write`/`build`/`create` … X → X, else the first sentence, truncated to 120 chars), and `expand_followup_reference` appends ` [referring to: {topic}]` to the provider-bound message only — the stored user message keeps the original words. A message is a deictic follow-up only when it is ≤ 140 chars, contains a deictic word or phrase (`it`, `that`, `this`, `them`, `those`, `he`, `she`, `they`, possessives, "the previous one", "the previous", "same thing", "the same"), and is in follow-up shape; complementizer "that" ("I think that …") and expletive "it" ("It is raining") are excluded, as are follow-ups with no deictic ("why?") and messages that already name their topic. `derive_interpretations` names the resolved antecedent in clarification options when one exists. A labelled eval (`response_intelligence/reference_resolution_eval.py`, 24 cases: 13 expect expansion, 11 expect unchanged, test-time only) scores the real resolver: accuracy 24/24, 0 false expansions, 0 false negatives (thresholds ≥ 0.90 / 0). General anaphora in live replies stays out of scope.

**Context budget and instructions (SG-0351).** The chat route sends the current transcript and saved instructions (chat + project instructions + stored response-style preferences) within the configured context budget; truncation drops the oldest history first and keeps essential system messages (including chat instructions), the last user message and complete tool interactions, reporting the drop in a `context_budget` SSE event. Chat (conversation-scoped) instructions are sent after project (project-scoped) instructions, so conversation scope wins on conflict, and chat instructions survive truncation. Live-model obedience to the instructions stays out of scope.

**Rolling summary (SG-0356).** The summariser stores the rolling summary on `Chat.summary`, and the route now reads it: when the provider-bound transcript exceeds the context budget and a summary exists, the route inserts it as an essential system message `[Conversation summary so far]` before truncation (`context_manager.py` classifies the marker essential), so decisions recorded in dropped turns stay in context. When the transcript fits, no summary is injected. Decisions honoured in live replies stay out of scope.

**Memory and preferences (SG-0363).** Stored memory is injected only when authorized (`use_saved_memory` on, not a regenerate, not a project chat, not `disable_saved_memory`); the route-level test drives the real recall path and proves another account's stored memory never reaches the provider prompt. The route's preference block reads `formality`/`expertise` from the `settings_json` blob — the store the live Settings UI writes — with the legacy `UserPreference` columns as fallback (those columns are never written since the `/user/preferences` endpoint was removed in Phase 8 B3, so reading them alone had no effect). Provider acceptance of personalization stays out of scope.

**Per-turn recall cost (Phase 2B batch OPT-4, 2026-12-07, F-OPT6).** `memory/retrieval.py::recall` no longer pays ChromaDB's per-call embedding-function cost: all product embedding goes through `backend/embeddings.py`, one process-wide tuned `ONNXMiniLM_L6_V2` subclass (session created once — the stock `DefaultEmbeddingFunction` rebuilt it per call, ~290 ms — dynamic batch-max padding instead of fixed 256 tokens, `intra_op_num_threads=2`, per-text LRU cache of 1024 entries; env `SANGAM_EMBED_THREADS` / `SANGAM_EMBED_CACHE_SIZE`, 0 disables the cache). Queries use precomputed vectors (`query_embeddings=`), saves/indexing use `add(..., embeddings=...)`; if the tuned embedding fails or a collection rejects the precomputed vector for any reason (e.g. a custom-EF collection with a different dimension), the call falls back to the stock `query_texts` / plain `add` path — the collection's own embedding function is authoritative, and a failure of the fallback propagates exactly as before. The vectors are the same model and math (max |stock − tuned| = 6.3e-09), so top-k results are unchanged. Touches are deferred, not removed: `recall()` stages due records via `store.queue_touch()` (the batch-4 throttle — first recall, else ≥1 h — factored into pure `_touch_due()`) and one batched `col.update` flushes them 5 s after the turn, off the `memory_recall_ms` stage and past TTFT; `touch_memory` stays the immediate-write API and `flush_pending_touches()` is awaitable. The access signal is preserved (`scoring.access_boost` and the `should_prune` "never recalled" guard still feed on it); a process exit inside the 5 s window loses that hour's touches (best-effort by design). Measured on the survey fixtures: steady-state recall 398.2 ms → 9.4 ms, live server first-text 466 ms → 52 ms plain / 823 ms → 57 ms file-attached.

**Feedback (SG-0477).** The reloaded assistant renderer renders thumbs up/down only when the message has an id; an interrupted in-session reply (`msg.id === null`) keeps Copy/Regenerate/Continue and renders no feedback buttons (its POST would otherwise go to `/messages/null/feedback` → 404). A failed turn has no message row at all — the UI shows the retry card, so feedback is N/A by design. The browser matrix `verify_chat_feedback_matrix` covers plain, artifact, code, research, tool-call and media replies (each posts `{"value": "up"}` to `/messages/{id}/feedback`, flips active, toggles off on re-click), saved feedback rendering active on load, and the interrupted case. Server-side persistence is proven by `tests/test_message_feedback.py` (8 tests).

**Refusal classification (SG-0502).** The route captures the stream's finish reason (`MESSAGE_END`) and whether any reasoning deltas arrived, and classifies a completed stream before saving (`response_intelligence/refusal.py::classify_completed_reply`): `content_filter` with no answer text → "The provider declined to generate a reply for this request." (`refusal: "content_filter"`); reasoning with no answer → the reasoning-only notice; an empty `length` finish → the output-limit notice; a bare empty `stop` → the generic empty-reply notice; provider refusal text (deterministic phrase match) is preserved verbatim and flagged `provider_text`. Reasoning stays on its own field and never enters the saved text or a notice; normal replies and tool/media/artifact turns never get a notice. The notice renders as ordinary assistant text and the Inspector already maps `content_filter` to "The provider filtered the reply", so no frontend change was needed. Live-provider refusal behaviour stays out of scope.

---

## 9. Skills System

### 9.1 Skill Definition Format

Skills are defined as `SKILL.md` files in `mainfiles/config/skills/<skill-name>/SKILL.md` using YAML front matter:

```markdown
---
id: api-design
name: API Design Assistant
category: engineering
invocation: both
parameters:
  - name: spec_type
    type: string
    description: Type of API specification needed
    required: true
  - name: model
    type: string
    description: Specific model to use
    required: false
    default: default
tags: [api, design, rest]
---

You are an API design expert. Given the following requirements...
```

### 9.2 Skill Categories

| Category | Example |
|----------|---------|
| `engineering` | Code review, architecture, API design, debugging |
| `design` | UI/UX feedback |
| `behavioral` | Interview coaching |
| `productivity` | Task planning, web search assistant |
| `knowledge` | Research assistant |
| `system` | DevOps, deployment |
| `personal` | Career advice |
| `misc` | Other |

### 9.3 Skill Registry

The `SkillRegistry` class:
1. Scans `mainfiles/config/skills/` for `SKILL.md` files
2. Parses YAML front matter + body
3. Validates parameters, categories, invocation types
4. Supports dependency resolution (`resolve()` — DFS traversal with cycle detection)
5. Supports parameterized prompt building (`build_prompt()` — `{{param}}` placeholders in the body are substituted with the typed values after the `str.format` pass, so braces inside a value are never re-interpreted as format fields; unknown placeholders are left untouched)
6. Cross-runtime tool acceptance (`check_runtime_tools()` / `default_runtime_tools()`): a skill's declared `allowed_tools` are checked against the tools the runtime offers (the 12 pinned builtin names unioned with the live tool-registry names); a skill declaring no tools is unconstrained. `run_skill_checks` fails a skill whose declared tools the runtime cannot offer ("runtime-tools" check).
7. Spec-identifier dialect (stabilisation batch 11, D-STAB11-4): Sangam follows the agentskills.io spec with one systematic dialect — the spec's `name` (slug matching the parent directory, `^[a-z0-9]+(-[a-z0-9]+)*$`, 1–64 chars) lives in Sangam's `id`; `name` holds the human display title. `run_skill_checks` enforces it ("spec-identifier" check: a present `id` must satisfy the spec name rule and equal the parent dir name; an absent `id` is tolerated — the registry falls back to a slugified name, `registry.py:415`). The check also enforces `compatibility` (1–500 chars when declared) and `metadata` (string→string map when declared). Descriptions carry a "Use when …" clause per the spec's SHOULD (all 24 pack skills; the 5 installed user skills are lock-hashed and untouched).

Agent task templates live in `skills/templates.py` (`AGENT_TASK_TEMPLATES`): code review → `code-review`, research → `literature-review`, debugging → `debugging`, testing → `tdd`, docs → `docs-writing`, project planning → `sdd-workflow`. Each template maps to one bundled skill with typed inputs plus default budgets (`max_iterations`, `max_tools_per_run`, `timeout_seconds`); `resolve_template()` validates params against the skill's declared schema with the executor's validation model and renders the prompt.

### 9.4 Skill Router

The `SkillRouter` handles execution:
1. **Resolve dependencies** — run dependent skills first (DFS order)
2. **Build prompt** — substitute parameters into the template
3. **Execute** — call the model with the skill prompt (uses default model from `default_model_id()`)
4. **Chain** — run multiple skills sequentially, passing context between them

Runtime limits (enforced in `SkillExecutor`, not merely declared): dependency depth cap 5 (a deeper nesting — including a dependency cycle — returns a structured depth error without calling the model); at most 4 concurrent model calls (semaphore around the model call only, so a parent can never deadlock on a child); at most 3 attempts for transient model failures (tenacity retry); at most 20 steps per chain (longer chains are refused up front and execute nothing). Tool budget (`max_tools_per_run`) and the per-run injection budget live in the code-agent loop and `progressive_injection`. A skill whose declared tools are not offered by the runtime is refused before any model call, with the missing tools named; `/skills/execute` and `/skills/chain` accept an optional `available_tools` to narrow the runtime universe.

### 9.5 Skill API Endpoints

| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/api/skills/` | GET | List all skills (filterable by category, invocation, search) |
| `/api/skills/discover` | GET | Discover supported skills already present in the repository — every SKILL.md under the config + pack sources with its load status (loaded / discovered / unparseable), the provenance license per skill, and the external cooking reference workspace record (D:/projects/cooking, absent in this checkout) |
| `/api/skills/provenance` | GET | Complete per-skill provenance review — one record per discovered skill (source, author, license, attribution requirement) |
| `/api/skills/categories` | GET | List available categories |
| `/api/skills/{id}` | GET | Get skill detail with params, dependencies, prompt preview |
| `/api/skills/execute` | POST | Execute a skill with parameters |
| `/api/skills/auto-suggest` | POST | Suggest skills based on context |
| `/api/skills/chain` | POST | Execute a chain of skills sequentially |
| `/api/skills/{name}/update` | POST | Update an installed skill in place from a source dir (403 when the installed hash mismatches the lock, 409 when the source names a different skill; pending approval-gated runs for the skill are invalidated) |
| `/api/skills/{name}` | DELETE | Remove an installed skill (409 for bundled pack skills — disable the pack instead — and while another installed skill depends on it, naming the dependents; deletes the dir + lock entry and invalidates pending runs) |

Workflows have a `skill` node type (`config.skill`, `config.params` rendered as templates, `config.output_type` in `string|integer|number|boolean|object|array`): params are validated against the skill's declared schema by the executor, and a result that cannot coerce to the declared output type fails the node with a dead letter.

### 9.6 Frontend Skills Browser

Skills are browsed in the **Library tab** (`features/library/`), which provides:
- **Search** — filter by name, description, tags
- **Category filters** — engineering, design, behavioral, productivity, knowledge, system, personal, misc
- **Detail panel** — parameters with validation, dependencies, execute button
- **Execution** — runs `/api/skills/execute`, shows result
- **Skill packs** — enable/disable bundled packs (spec-driven, diagramming, science, agent-loop)
- **Discovered in this repository (SG-0099/SG-0109)** — the Library Skills tab lists every SKILL.md found in the repo with its status (Loaded, Available in a disabled pack with an Enable button, or Unparseable with the reason), its provenance license, and the external cooking reference workspace record (`D:/projects/cooking`, identified in the Oct 2026 research docs, not present in this checkout — 0 skills scanned). Discovery never enables packs and never changes what the registry loads; the per-skill provenance review (source, author UNKNOWN where unrecorded, MIT project license, attribution requirement, upstream inspiration with UNKNOWN upstream license where not legally assessed) is published at `GET /skills/provenance` and in `THIRD_PARTY_CREDITS.md`.

The legacy skills modal (`features/skills/skills.js`) is deprecated in favor of the Library tab.
- `loadSkills()` moved from `init()` to `openSkillsModal()` so it runs after authentication (fixes 401 on first load)
- Category filter buttons now match backend `SkillCategory` enum values

---

## 10. Web Search

### 10.1 Architecture

```
┌──────────┐    POST /api/chat/stream     ┌──────────┐
│ Frontend │  (web_search: true)           │ Backend  │
│          │ ─────────────────────────────>│          │
│          │                               │          │
│          │                               │  websearch.web_search(query)
│          │                               │          │
│          │                               │  ┌──────┴──────┐
│          │                               │  │ DuckDuckGo  │ (free, no key)
│          │                               │  │ Tavily      │ (if configured)
│          │                               │  │ Brave       │ (if configured)
│          │                               │  └──────┬──────┘
│          │                               │          │
│          │                               │  Inject results as system message
│          │                               │          │
│          │  SSE: stream + web results    │          │
│          │<──────────────────────────────│          │
└──────────┘                               └──────────┘
```

### 10.2 DuckDuckGo Integration (Default)

No API key required. Uses the DuckDuckGo Lite HTML endpoint:

```python
response = await client.post(
    "https://lite.duckduckgo.com/lite/",
    data={"q": query, "kl": ""},
    headers={"User-Agent": "Mozilla/5.0 ..."}
)
```

The HTML response is parsed with regex to extract:
- **Anchors** with `class='result-link'` → title + URL
- **Cells** with `class='result-snippet'` → snippet text

### 10.3 Tavily / Brave Integration (Optional)

Set in `.env`:
```dotenv
WEB_SEARCH_PROVIDER=tavily   # or "brave"
WEB_SEARCH_API_KEY=tvly-xxx  # or your Brave API key
```

Both use JSON APIs for structured, higher-quality results.

### 10.4 Context Format

Search results are formatted as a system message injected into the model's context:

```
Web search results for the user's question (query):
- Title (URL): Snippet text
- ...

Use the sources above to answer when relevant. Cite the source URL
when you base a claim on a search result.
```

---

## 11. Document Processing

### 11.1 Supported Formats

| Extension | Library | Method |
|-----------|---------|--------|
| `.txt`, `.md` | — | `read_text()` |
| `.json`, `.html`, `.xml` | — | `read_text()` |
| `.py`, `.java`, `.js`, `.c`, ... | — | `read_text()` (source code) |
| `.pdf` | pypdf | `PdfReader().pages` |
| `.docx` | python-docx | Paragraph text extraction |
| `.csv` | pandas | `read_csv()` → `to_string()` |
| `.xlsx` | openpyxl | Cell-by-cell iteration |
| `.pptx` | python-pptx | Slide + shape text extraction |

### 11.2 File Upload Flow

```
1. User selects file(s) in frontend
2. Frontend sends POST /api/files with multipart form data
3. Backend validates:
   - Filename is not empty
   - Extension is in ALLOWED_UPLOAD_EXTENSIONS
   - File size < MAX_UPLOAD_SIZE_MB
4. File is saved to uploads/ directory with UUID prefix
5. Text is extracted via extract_text()
6. UploadedFile record is created in database
7. Response includes file_id, filename, extension, size, preview (first 300 chars)
8. Frontend stores file_id for use in chat messages
```

### 11.3 File Attachment in Chat (RAG)

When a message is sent with `file_ids`, the backend uses **Retrieval-Augmented Generation (RAG)** instead of full-text concatenation:

1. The user's latest message text is embedded using the tuned ONNX model (`all-MiniLM-L6-v2`, Phase 2B batch OPT-4, 2026-12-07 — `backend/embeddings.py`: one process-wide session, dynamic padding, per-text cache; precomputed vectors passed as `query_embeddings=`, stock `query_texts` path as fallback)
2. The top-5 most similar chunks are retrieved from the vector index (filtered by `file_ids`)
3. Only those relevant chunks are injected into the prompt, prefixed with their source filenames
4. If RAG fails (e.g., vector index unavailable), the system falls back to full extracted text from the database

```
[User's original message]

[Attached files]
--- From document.pdf ---
[relevant chunk 1]
--- From document.pdf ---
[relevant chunk 2]
--- From data.csv ---
[relevant chunk]
```

**RAG Pipeline (backend/rag.py):**

| Step | Function | Description |
|------|----------|-------------|
| Chunk | `chunk_text()` | Paragraph-aware splitting (~500 tokens, 100-token overlap) |
| Index | `index_document()` | Chunk → embed → store in ChromaDB collection |
| Retrieve | `retrieve_relevant_chunks()` | Embed query → top-k L2 distance search |
| Cleanup | `delete_document_chunks()` | Remove all chunks for a deleted file |

**Key properties:**
- Keyword search folds spelling variants before BM25 scoring and spells them back in the Chroma `where_document` prefilter (`backend/hybrid_retrieval.py`): accents, compound/digraph spellings, Indic anusvara/chillu, kana variants, Ethiopic/Georgian/Urdu variant letters, tech names (cpp/C++), grouped numbers/fractions/units, amount phrases (lakh/crore/compound cardinals) and clock times (canonical tokens, coverage counted once) meet in both directions; a fold the prefilter cannot spell is treated as a defect. Extraction dispatch routes a mislabelled body (HTML/CSV/JSON/SVG served as text/plain or octet-stream) by its shape/extension, SVG stated text is read never rendered, and published/modified dates are handed out only when they name a real date (first valid candidate wins). Fetched bodies decode through one shared decoder (`backend/ingest_url.py::decode_body`) with superset codecs for gbk/euc-kr/big5 labels, ISO-2022 signature detection, and scored recovery when a legacy declaration lies. Extraction reads embedded app-state payloads (including Nuxt devalue) as published and states that in warnings; it never runs JavaScript. P35-EXTRACT-RAG adds spoken-year, STD-landline, frequency-phrase and night/noon-time canonicals (prefilter-spelled, citation-folded; biweekly and unit conversions stay unfolded as ambiguous/arithmetic), published form controls as labelled lines (hidden/password values never surface, chrome forms stay boilerplate), plain-text metadata descriptions, cap warnings that coexist with true totals, list-intro/blockquote/tiny-unit chunk context, and inline-HTML-to-markdown conversion outside code fences. P36-EXTRACT-RAG adds glued-unit, duration-fraction, form-abbreviation, trunk-0-mobile, military-time and spoken half-amount canonicals (prefilter-spelled, citation-folded), HTML-table-in-markdown rendering and recording with cap totals, meter/progress/data values and media/svg labels as published, structured unit/contact facts, and nested-heading parent chains on oversized subsection chunks. P37-EXTRACT-RAG adds period-adverb (every day/daily, hourly), glued-rs/litre, degree/country-acronym, address-shortening, compass/pincode/cannot-compound, kWh, cubic-unit and serial/reference-number folding (prefilter-spelled, citation-folded; canonical prefilter spellings are no longer starved by variant terms), markdown autolinks and reference link/image titles, lettered/roman ordered-list labels as published, datalist options and input constraints/help as stated lines, structured rating scales and dropped published fields, headed code-fence chunk context, and WHATWG charset label aliases. P38-EXTRACT-RAG adds calendar-date canonicals (16/12/2026 = 16 December 2026, day-first, impossible dates emit nothing), renamed-city/festival/title aliases, unit-plural shortenings, glued watt/volt, kmph/mbps phrases, finance acronyms (ITR/TDS/PF/SIP/BHK), form phrases (ph no, email id, std + class, hall ticket/admit card) and online/upto/payslip compounds (prefilter-spelled, citation-folded), optgroup/output/del-ins-date extraction honesty, markdown image titles, cancelled-event status and structured dropped fields, and headed blockquote/table + setext chunk context.
- ChromaDB runs in embedded mode — no external service required
- Vector index stored on disk at `mainfiles/.chromadb/` (overridable via `CHROMA_DB_PATH`; `TEST_MODE=1` without an explicit path uses a temp-dir store instead, so test/probe backends never write fixture data into the real index — P4-G8)
- All RAG operations catch exceptions and log warnings; chat never breaks
- Configurable chunk size (`CHUNK_SIZE`), overlap (`CHUNK_OVERLAP`), and top-k (`TOP_K`)
- **Retrieval grade floor (Phase 2B batch OPT-4, 2026-12-07, D-OPT4-5).** `GET /knowledge/retrieve` grades evidence with `grade_results(results, threshold, query)` (`api_routes/knowledge_routes.py`): `strong` requires the top hybrid score ≥ threshold AND the top-scored result to cover a strict majority (> 0.5) of the query's content terms (`hybrid_retrieval.query_term_coverage`, same tokenizer as BM25). The hybrid score's keyword component is BM25 max-normalised per call, so one generic shared term maxed it and unrelated queries graded `strong` ("zebra-striped quantum widgets" 0.6365 on a teal-widgets doc); with the floor it grades `weak` while on-topic queries (coverage 1.0) still grade `strong` with unchanged scores. The floor changes only the grade label — ranking, returned results, and the corrective-retry inputs are untouched; stopwords-only queries skip the floor (grade by score); the `llm_grade` override path is untouched. The grade does not filter results.
- **Indexing is precomputed too (OPT-4).** `index_document()` embeds chunks with the same tuned function and passes `embeddings=` to `collection.add` (was ~484 ms per 2-chunk doc via the stock path, now ~4.9 ms after the one-time model load); a collection that rejects the precomputed vectors falls back to a plain `add` through its own embedding function.
- **RAG-only visibility (SG-0094/SG-0147, 2026-12-04):** chunk metadata carries no owner, so retrieval authorization lives entirely in the SQL file-selection step, not in Chroma. `backend/rag_visibility.py` (`rag_visible_to()` / `rag_visible_file_ids()`) is the single shared rule used by all four call sites — `GET /knowledge/retrieve`, chat streaming, notebook retrieve, and the workflow retrieve node: a file's chunks are retrievable iff `owner_id` is the caller, or the file is ownerless *and* linked to the caller via one of their projects (`project_files` → `projects.user_id`) or referenced in `Message.file_ids` of a chat visible to them (`Chat.visible_to`, delimiter-matched, never a bare substring match). `deletion_pending` rows are excluded, and the filter runs *before* the `limit(200)` global sweep so legacy rows cannot crowd owned ones out. This is deliberately stricter than list/preview (`UploadedFile.visible_to` is untouched — a legacy file stays listable/previewable while returning no chunks), and filtering the selection also closes the chat-stream and notebook extracted-text fallbacks, which operate on the same selected files. The stricter owner-only variant (no legacy file in RAG at all) was not adopted: it would cut RAG for legacy files a user legitimately uses via their own project or a visible chat, and that is now the decided final RAG rule (single-owner-legacy decision, 2026-12-04, migration plan §5).

### 11.4 Data-analysis workspace (2026-12-05, SG-0701–SG-0710)

The **Data workbench** (`mainfiles/frontend/js/features/create/data_analysis.js`, the `data` subview of `features/create/hub.js`, promoted to registry tab `create.data` in Phase 2C REF-10 (OQ-3) so it is palette/slash-reachable — the SG-0017 audit covers 25 tabs from there) works over an owner-scoped dataset created from pasted CSV. The engine (`mainfiles/backend/data_analysis.py`) is pure stdlib with no I/O: `parse_csv` (header row, numeric-vs-text type inference, caps 1 MB / 10,000 rows / 50 columns), declarative cleaning ops (`trim`, `dedup`, `drop_empty`, `fill_missing` mean/median/mode/constant, `normalize_numbers` with re-typing), per-column statistics + Pearson correlation + `verify_claim` recompute, a deterministic bar/line chart recommender (the existing `renderDataChart` supports only bar/line, so scatter is never recommended), and a stepwise runner (`preview → cleaning → statistics → chart → report`) that yields `running`/`done` events with partial results. Runs execute as FastAPI background tasks (the media-jobs pattern) and persist per-step status + partials so the frontend's 1 s poll renders the artifact pane live (SG-0710). Every run stores method, parameters, assumptions, dataset SHA-256 and a deterministic result hash; `POST /runs/{id}/rerun` replays the same spec and must return the identical hash (SG-0707). Reports (Markdown) and transformed datasets (CSV) download from the finished run (SG-0708); "Insert results into a document" creates a doc artifact via `POST /api/artifacts` (SG-0709). Large datasets (rows > 5,000 or cells > 25,000) need `confirmed: true` on the run, otherwise 409 + preview (SG-0706). **Sandboxing boundary (D-DA2): there is no arbitrary Python execution.** User code runs only as declarative ops or as a whitelisted expression subset (`ast`: literals, column names, arithmetic/comparison/boolean/conditional, calls to `abs`/`min`/`max`/`round` only; no Attribute, Subscript, Import, Lambda, comprehension, assignment or dunders; 200-node cap; no builtins/globals/I/O). Full arbitrary Python is out of scope, blocked on a containment proof — no Docker exists in this environment, so `run_isolated_command` would fall back to a host subprocess. Persistence: `data_analysis_datasets` (owner, name, CSV text, SHA-256, row count, columns JSON) and `data_analysis_runs` (owner, dataset, spec/method JSON, status, steps JSON, result JSON + hash, error). File-backed datasets (pick an owned uploaded CSV) are the recorded follow-up, not built here.

### 11.5 Document/artifact capability (2026-12-05, SG-0316–SG-0328, SG-0335–SG-0345, SG-0376)

The document engine (`mainfiles/backend/document_capability.py`) is deterministic and provider-free: extractive summarization (TF-scored sentences, short/medium/long + bullets, every sentence verbatim from the source), schema-driven structured extraction (regex for email/date/money/percent/number + keyword-anchored text fields, validated JSON with evidence excerpts, absent fields null), document comparison (similarity + common/only-in-A/only-in-B sentences + per-section Jaccard overlap; P18-PERF: exact difflib char ratio for small pairs, linear word-3-gram Dice above 16,000 combined chars because the char ratio hung >60 s at 100 KB — `similarity_method` states which, `SANGAM_DOC_COMPARE_EXACT=1` forces exact), report generation (executive summary + per-document sourced sections + key-facts table + comparison for 2+ documents), and cross-file synthesis (keyword retrieval per file, answer with per-file citations). Provenance is section headings + PDF page numbers: `segment_document` splits PDFs per page (via `PdfReader`), DOCX by heading styles, and plain text by Markdown/numbered/ALL-CAPS headings; chunks carry `{page, section}` and citations read `filename · p.N · §Section` (SG-0324). Large documents are accepted to 2,000,000 characters, processed in 200,000-character chunks, and refused with 422 + a bounded preview above that (SG-0328). P19-PERF: sentence pieces are capped at 2,000 chars (a break-less document previously hung summarisation and produced unbounded summaries/answers); section overlap is exact under a work budget and bounded-candidate above it (`section_overlap_method` states which, rows capped with a count); report executive summaries come from per-document summaries when the concatenation exceeds the cap, key facts are capped per kind with counts, synthesis enforces the cap, extraction precomputes lines and caches whole-text matches per field type, all six document routes run off the event loop, and `segment_document` enforces the PDF page/char caps and DOCX zip guard. **Follow-up file retention (SG-0325, D-DOC-3):** within one conversation, attached files are reused on follow-ups with no new attachment regardless of provider/model — the old provider-prefix gate on the chat-stream fallback was removed; reuse is bounded to the 10 most recent user messages' attachments, owner-scoped and RAG-visible only, and recorded through provenance so the Inspector shows it. API: `POST /api/documents/summarize|extract-structured|compare|report|synthesize` and `GET /api/documents/{id}/segments`, all owner-scoped (another account's file is 404).

Artifacts gain a seventh type, `react`, executed in the existing sandboxed iframe (`sandbox="allow-scripts"`, no `allow-same-origin`) through a dependency-free bundled mini-React runtime (`mainfiles/frontend/js/shared/react_artifact.js`): a documented subset — one `App` functional component, JSX elements, `{expressions}`, `useState`, `onClick`, `.map`, conditionals, `className`/`style` — transpiled to `h()` calls in the browser; the backend rejects imports, fetch, effects, and DOM/window access with 422. Full React (other hooks, effects, libraries) is out of scope. The structured visualization pipeline is rows/CSV in → the existing `recommend_chart` (bar/line only) → chart artifact via `POST /api/artifacts/from-data` (SG-0338); data-analysis run outputs become artifacts via `POST /api/data-analysis/runs/{id}/artifact` — a chart artifact from the run's recommended chart, or a doc artifact with the run report when there is no chart (SG-0340). `POST /api/artifacts/{id}/regenerate` deterministically regenerates every artifact type (with caller-supplied source it re-derives from that source; without it, it re-validates and canonically re-serializes the current content), always creating a new version with a 409 guard on stale `expected_version`; model-driven regeneration stays out, blocked on live provider acceptance (SG-0345). External binary artifacts arrive via `POST /api/artifacts/import-external`: http(s) only, SSRF guard (hostname resolved once, private/loopback/link-local/reserved/multicast addresses refused, connection pinned to a validated address with TLS verified against the hostname — P15-STRESS; redirects refused), ≤ 5 MB, content-type allowlist (png/jpeg/webp/gif/wav/mp3/pdf); bytes are stored as an owner-scoped `UploadedFile` and opened in Documents, never inlined into artifact text and never executed as code (SG-0376). Generated React artifacts also open in Documents (`chats_routes` allowlist). The single-owner-legacy residual is untouched: the imported file is owned by the importing account, and notebooks/artifacts still drop legacy sources on import with no migration and no nullable `user_id` (2026-12-04, migration plan §5).

### 11.6 Workflow task controls + permission matrix (2026-12-05, SG-0634–SG-0645)

Workflow runs are cross-workspace tasks (`mainfiles/backend/workflows.py`, routes in `api_routes/workflows_routes.py`). A run started from any tab surface executes in the background: `POST /workflows/{id}/run`, replay and resume return 202 with the run row and execute via Starlette `BackgroundTasks` (the media-job pattern), so a slow node never blocks the response; webhook runs stay synchronous because external callers need the result. The run row is created before the response, so the run is pollable from any workspace via `GET /workflows/{id}/runs/{run_id}` and the Activity feed (`GET /api/workflow-runs`, with a `?status=` filter — `awaiting_input` lists blocked runs). Node results + outputs persist after every node (the engine awaits an async-capable `on_node_done` callback), so the checkpoint is durable mid-run and live status reads the same rows restart recovery reads. **Controls (D-WF-4):** in-process pause/cancel flags (the media-job cancel pattern) are checked between nodes — a pause or cancel takes effect at the next node boundary and keeps completed outputs; `POST .../runs/{id}/pause` (running only) and `.../cancel` (running/paused) return 202. `POST .../runs/{id}/resume` resumes a `paused` / `awaiting_input` / `failed` / `interrupted` run from its checkpoint — succeeded nodes are reused, never re-executed; it accepts `human_input` (only the values the blocked node asked for) and an optional `input_patch`. `POST .../runs/{id}/redirect` is resume-with-patch for a paused/awaiting run (a running run must be paused first — redirecting mid-node would change the input of a node already executing). Resumes create a new run row linked via `replay_of`; replay still re-runs the whole workflow from its original input. **Restart recovery (D-WF-5):** on startup, runs left `running` are marked `interrupted` with their checkpoint preserved, and resume from there. **Audit trail (D-WF-6):** every lifecycle transition and human decision is a `WorkflowRunEvent` row (`workflow_run_events`: run/workflow/user, event, detail, timestamp) readable via `GET .../runs/{run_id}/events`; per-node outcomes live in `node_results_json`. **Summary (D-WF-8):** the run detail carries a derived `summary` (total/completed/failed/skipped/awaiting_input/pending + `blocked: {node_id, prompt}`), computed from node results + definition, never stored separately. All run endpoints are owner-scoped (another account gets 404); wrong-state transitions are 409 (pause/cancel/redirect) or 422 (resume). The frontend (`features/workflows/workflows.js`) polls a running run every 2 s, auto-refreshes the runs list while a run executes, and shows Pause/Resume/Cancel/Redirect + a human-input field + a redirect-input field per run state. **Step idempotency (P15-AUTO-AGENT):** every internal save step (note/calendar/task/email draft/inbox notify/memory/file append, sub-workflow children) carries a stable intent key — a hash of logical-run scope + step id + rendered payload — used as (part of) the row's primary key or existing dedup column (calendar `external_uid`, notification `dedup_key`, a tiny `.sangam-intents/` ledger for file appends), so a retry or resume that re-runs a step whose effect already landed recognises it instead of duplicating; a new run, replay, re-run-from-step, or edited step is a new intent and creates anew. Resume inherits the original run's scope (recorded in the resumed row's `idempotency_key` under a `sangam-resume-scope:` prefix); external `http_request`/webhook/ntfy steps send the key as an `Idempotency-Key` header (the author's own header wins) — dedupe there is the other server's choice, and model/image/voice spend and Gotify pushes stay honestly unpreventable. The devqa resume endpoint (`POST /api/devqa/workflows/{id}/runs/{run_id}/resume`) is untouched: it replays from scratch with the limitation stated. **Run idempotency (P19-AUTO-AGENT):** a partial unique index on `(workflow_id, idempotency_key)` covers exactly the dedupe-eligible rows (pending/running/paused/awaiting_input/succeeded/succeeded_with_errors/failed), excluding resume-scope keys (reused by every resume of one logical run) and cancelled/interrupted rows (a retry frees the key); a losing concurrent insert returns the winner's run instead of executing twice, user keys may not use the reserved `sangam-resume-scope:`/`sched:` prefixes, and a second partial index allows one live resume per parent run. Existing databases gain both indexes at startup in guarded savepoints (a legacy database with pre-existing duplicates keeps the check-then-insert fallback); Alembic revision `p19auto1a2b3` mirrors them. **Client-intent claims (P32/P33-AUTO-AGENT):** automation run-now, agent delegate, crew start, foreground agent/chat-agent/code-agent streaming runs, team run/stream/retry and crew review-notes rerun claim one durable `run_idempotency_claims` row per client intent (hashed key, scoped per operation+target) before any spend; exactly one execution wins a double-click/retry/concurrent replay, a replay returns the original run (streaming paths re-stream the recorded steps, secret-scrubbed, with a plain deduplicated marker), pre-effect refusals release the claim, and an undecidable claim fails closed (503). Team paths also reserve the global budget worst case and record a `kind="team"` run row.

**Permission matrix (D-WF-9, SG-0638/0639):** `PERMISSION_MATRIX` in `permission_policy.py` maps every registered built-in tool to a tier — `ask` for mutating/irreversible tools (`write_file`, `edit_file`, `run_bash`, `execute_code`, `generate_image`), `allow` for read-only/pure-compute tools (`web_search`, `read_file`, `list_files`, `code_map`, `calculate_arithmetic`, `create_bar_chart`, `create_line_chart`), `deny` reserved to the blacklist rules — pinned by a drift test (matrix keys == registry tools). Persisted per-tool choices live in `tool_permissions` (`user_id`, `tool`, `choice` ∈ `ask` / `allow_always` / `deny_always`) with `GET /api/permissions/tools` + `PUT /api/permissions/tools/{tool}`; "allow once" is the per-call approval decision, not a stored choice. Precedence in `RiskPolicy.evaluate`: blacklist deny > stored `deny_always` > stored `allow_always` > stored `ask` > whitelist > policy default; a stored allow never skips a blacklist denial. `code_agent.run_agent` (which already takes `user_id` + `db`) loads the stored choice and passes it to `evaluate`; a missing session degrades to the matrix default, never to a grant. P18-AUTO-AGENT: the loop-intercepted tools (`ask_user` / `wait_timer` / `diary_write`) evaluate the same policy — a stored `deny_always` blocks all three, a stored ask gates `wait_timer`/`diary_write` (`ask_user`'s question is its own gate) — and approval gates are owned by the run's user, not the request context. One tool call's arguments are bounded (1 MiB serialised, 64 nesting levels; `tools/schemas.py`) before repair, hooks or handlers. The exactly-once journal treats a reused call id with a different tool/arguments as a new intent claiming a derived key, never as a replay of the first call.

### 11.7 Export/import + settings upgrade path (2026-12-05, SG-0097/SG-0168/SG-0169/SG-0171)

Every export/download surface is non-overwriting by construction in exactly one of four ways (D-EX-1): (a) browser download — the download never writes in-app state, and the browser owns the file-collision decision; (b) versioned save — artifact/document updates append a new `ArtifactVersion` and reject a stale `expected_version` with 409; (c) review-dialog import — settings import lists the changes and applies them only on Apply; (d) create-new import — project/chat/memory/artifact imports create fresh rows and ids. No surface silently overwrites existing in-app content, so no new confirmation dialog was added — a confirm on every browser download would be theatre. The one genuine pre-export confirm is the Projects export sharing warning ("Export …? Review the downloaded file before sharing it."). The full inventory, with the per-surface check, is `docs/planning/EXPORT_DOWNLOAD_SURFACES.md`; the browser check is `verify_export_download_surfaces` in `tests/e2e/verify_workspace_tabs.py`. Out of scope by design (D-EX-2): in-place edit saves are not export/download surfaces — notebook note update (in-place content replace, no version check), the design-system transform (overwrites the contract file in place), and design-studio saves.

Project portability (D-EX-4/D-EX-5): project export v2 carries config + conversations + linked documents/notes/files/webpages + plan as text (exports exclude local file paths by design); import creates fresh ids, so round-trip equality is by content. Whole-DB bytes round-trip via the CLI — `cli.backup_zip` → `cli.restore_zip` into a clean data dir, verified by row/value + byte equality and `integrity_check`. HTTP `/api/system/backup` stays removed (404) — the deliberate Phase 5 decision: a whole-DB export to any authenticated user would bypass per-file ownership, and no admin role exists. Standalone user-owned artifacts not linked to a project round-trip via the CLI backup (whole DB), not via project export. The single-owner-legacy rules are untouched: legacy documents/notes/webpages still drop on import with counts, no migration, no nullable `user_id`.

Versioned migration utilities (D-EX-7/D-EX-8) live in the pure module `mainfiles/backend/schema_migration.py`: `migrate_project_snapshot(data)` (v1→v2 carries project + conversations verbatim, defaults the five v2 sections `documents/notes/files/webpages/plan` to `[]`, stamps version 2; v2 passes through after a structural check; missing/unknown/non-integer version → `ValueError`, never guess forward) and `migrate_settings(raw)` (the version marker is the `settingsVersion` key inside the stored blob, absent = version 0; v0→v1 drops unknown keys and resets invalid values to schema defaults, stamping `settingsVersion: 1`; an unknown future version → `ValueError`). Both return a report `{from_version, to_version, dropped_keys, reset_keys, changed}`. Deep validation stays at the import boundary (`POST /projects/import` via `_IMPORT_SCHEMA`); migration is a shape upgrade. Frontend `settings_schema.js` is the source of truth for keys/defaults; the Python module carries a hand-written 179-entry `SETTINGS_TABLE` of the same schema, pinned by a drift test that parses the JS file (the backend must not depend on frontend file layout at import time). CLI: `python -m cli migrate-project <in.json> <out.json>`.

Settings upgrade path (D-EX-10/D-EX-11): `GET /user/settings` migrates a stored legacy blob on read and persists the migrated form (a one-time upgrade write derived from the user's own values); the response gains additive `migrated: bool` + `migration: {from_version, to_version, dropped_keys, reset_keys}` (empty/None when nothing changed) and the frontend reads only `data.settings`. A corrupt (non-JSON) stored blob still returns `{}` as before; a blob whose version is newer than the build (or a non-integer marker) serves `{}` with a migration error and the stored blob is left untouched — never guess, never destroy. `PUT /user/settings` validates every known key against the schema — wrong-typed value, out-of-range number, unknown select option, or non-list/bad-entry multiselect → 422 listing the bad keys, and nothing is stored. Unknown keys on PUT are dropped (migration) and reported as `dropped_keys`, not a 422, so old clients sending retired keys are not bricked. Boundary (D-EX-12): SG-0171 closes only the config/settings upgrade path; SG-0172–SG-0175 are untouched. No DB/alembic migration — settings live in the `user_preferences` blob, so there is no schema change.

---

## 12. Testing

### 12.1 Test Suite Overview

The test suite is a single unified tree at `tests/` (693 `test_*.py` files after Phase 51 complete: 687 top-level; 686 (680) at Phase 50 complete; 679 (673) at Phase 49 complete; 671 (665) at Phase 48 complete; 663 (657) at Phase 47 complete; 655 (649) at Phase 46 complete; 648 (642) at Phase 45 complete; 642 (636) at Phase 44 complete; 636 (630) at Phase 43 complete; 630 (624) at Phase 42 complete; 624 (618) at Phase 41 complete; 618 (612) at Phase 40 complete; 616 (610) at the Phase 40 seam; 610 (604) after the Phase 39 late defect fixes; 608 (602) at the Phase 39 milestone, incl. the Phase 38 post-milestone local-model fix,
4 in `integration/`, plus 1 in `manual/` and 1 fixture project, both excluded
from collection by `norecursedirs`). P36-CREATIVE-EVERYDAY (2026-12-16) adds eight no-AI everyday text actions (newspaper bill, parking charge, cricket run rate, SMS segments, candle batch, bread hydration, slow motion, subnet) on the existing `POST /everyday/text` route and `everyday_tool` agent tool — no new route, tool or table; see `docs/planning/phase36/P36-CREATIVE-EVERYDAY.md`.
Latest milestone (fix-and-perfect round 7 FINAL, 2026-12-18): **Fix-and-perfect round 7 FINAL (2026-12-18; phases stopped, no push, no new features): 102 numbered defect/fix groups total (83 milestone + UIUX 10 + submission 7 + customer 2, records docs/planning/fix7/FIX7-UIUX.md, FIX7-SUBMIT.md, FIX7-CUSTOMER.md); UIUX measured WCAG AA on all 36 screens light+dark (worst text leaf 4.65:1 light / 5.02:1 dark; placeholder + field-boundary contrast, 44px first-screen/composer targets, skip link, named landmarks, label-in-name, theme-color, plain voice words; probe 9/9); submission first-open/demo/startup stabilized (clean console, calm banner+logs, Python detection, honest README quick-start + demo script; probe 30/30); customer journeys end-to-end 48/48 (exact-name tool never narrowed away, quick-note content alias); final seam fixes (README stale push state corrected — Phase 50 pushed bf07a074 and retested, post-Phase-50 local only; ruff 21 errors in the new probes/test fixed, tests clean; tabs heap check symmetric two-batch min-of-samples, standalone 0.5MB; /auth/status definite HTTP error now reaches the saved-session retry dialog after 3 quick attempts instead of 90s still-starting, smoke fixture moved /auth/me -> /auth/status); delta verification 191 passed (test_fix7_uiux/submit/customer + auth/startup/tool-selection/deferred/screens/design-tokens/docs-drift/jarvis neighbours, isolated --cached-embeddings /dev/shm/f7d); browser tabs 406 + smoke 155 PASS (561) rerun on the merged frontend; gates green (slop 0 FAIL/1 WARN, icons clean, skills 46, reference 95, ruff tests clean, frontend 186 modules parse + link, duplication route duplicates=0); shape 1,352 endpoint rows / 111 route modules / 1,282 protected + 18 public router routes / 2,374 OpenAPI paths / 188 tables / Alembic 75 (head f7sec1a2b3c4) / 186 JS / 733 test files (727 top-level) / 30 tabs / 94 tools / 181 settings / first-load 453,064 B gz source (budget 455,000, 1,936 B headroom) / 2,024 commits incl. final commit; suite 9,752 passed-equivalent / 0 genuine / 112 skipped of 9,889 = milestone 9,731/0/112 of 9,868 + 21 new tests delta-verified on top (no full rerun claimed, no single green full run claimed); counts 729/4/0; honest remaining: owner laptop/phone/Windows retest pending after a push he instructs (nothing post-Phase-50 on his laptop, no push made), 4 Partials stay Partial (SG-0095, SG-0184, SG-0189, SG-0676), wake word not shipped, cold local-model first reply seconds-scale, QR lifecycle not exercisable in this VM, desktop-density/semantic-colour/code-palette notes in FIX7-UIUX.md; no zero-defect claim**. Milestone before UIUX/submission/customer merge: **Fix-and-perfect round 7 COMPLETE (2026-12-18; phases stopped, 83 numbered defects/fix groups merged (chat/voice 33, Jarvis 19, screens 7, speed 5, reliability 4, security 12, blackbox 3) + seam fixes (advisor providers user_id NameError, undo workflow-definition RecursionError guard, doctor router include idempotent under module reload, parseSSE final-frame acceptance opt-in for chat only so agent/team truncation detection stays strict, pasted-file upload keeps placeholder name, shape/first-load/OpenAPI pins re-based to measured truth), milestone 9,731 passed-equivalent / 0 genuine / 112 skipped of 9,868 collected (24 round-robin sections over 726 top-level files + integration reconciled: raw 9,701 passed / 55 failed / 112 skipped — 25 known virtual-adapter LAN environment failures (batch6 17 + p7-qr 6 + p23-link 2), 30 seam/shape failures fixed and delta-verified; no single green full run claimed), browser tabs 406 + smoke 155 PASS (561), gates green (slop 0 FAIL/1 WARN, icons, skills 46, reference 95, ruff tests clean, frontend 186 modules parse + link, duplication route duplicates=0), shape 1,352 endpoint rows / 111 route modules / 1,282 protected + 18 public router routes / 2,374 OpenAPI paths / 188 tables / Alembic 75 (head `f7sec1a2b3c4`) / 186 JS / 730 test files (726 top-level) / 30 tabs / 94 tools / 181 settings / first-load 452,280 B gz source (319,548 B served wire; budget 455,000), counts 729/4/0, local only, no push, owner retest pending; UIUX + submission + customer-requirements batches pending merge by coordinator, who will amend final numbers)** (records `docs/planning/fix7/*.md`).

Previous milestone (fix-and-perfect round 6 complete, 2026-12-18): **Fix-and-perfect round 6 COMPLETE (2026-12-18; phases stopped, 79 numbered defects/fix groups merged (chat/voice 27, Jarvis 18, screens 13 CLS groups, speed 4, reliability 4, security 10, blackbox 3) + seam fixes (lazy tools registry empty-read autoload + registry-instance shadowing, providers.executor lazy attr, 6 tables dropped by deferred hooks/security imports restored at api/main/alembic registration, /models cache incomplete-never-fresh + explicit-refresh force + refresh-failed notice, draft-privacy empty-snapshot keys), milestone 9,604 passed-equivalent / 0 genuine / 112 skipped of 9,741 collected (24 round-robin sections over 717 top-level files reconciled: raw 9,541 passed / 88 failed / 112 skipped — 25 known virtual-adapter LAN environment failures (batch6 17 + p7-qr 6 + p23-link 2), 63 seam/shape failures fixed and delta-verified incl. 4 disk-full split-run artifacts proven green standalone; no single green full run claimed), browser tabs 406 + smoke 155 PASS (561), gates green (slop 0 FAIL/1 WARN, icons, skills 46, reference 95, ruff tests clean), shape 188 tables / Alembic 74 (head `f6rel1a2b3c4`) / 186 JS / 723 test files (717 top-level) / 30 tabs / 94 tools / 181 settings / first-load 449,361 B gz source (318,429 B served wire; budget 455,000), counts 729/4/0, local only, no push, owner retest pending** (records `docs/planning/fix6/*.md`).

Previous milestone (fix-and-perfect round 4 complete, 2026-12-18): **9,443 passed-equivalent / 0 genuine / 112 skipped of 9,580 collected (24 round-robin sections over 703 top-level files + integration 42/42 reconciled: raw 9,397 passed / 39 failed / 31 errors / 112 skipped of 9,579 — 25 known virtual-adapter LAN environment failures (batch6 17 + p7-qr 6 + p23-link 2), 14 seam/shape failures fixed and delta-verified, 31 disk-full split-run errors in section 7 proven green standalone in the delta set, +1 seam regression test after the raw run; no single green full run claimed)**; tabs 406 PASS + smoke 155 PASS; shape 1,352 routes / 111 modules / 188 tables / Alembic 72 (head `f3undo1a2b3`) / 186 JS / 709 test files (703 top-level) / 30 tabs / 94 tools / 46 step types / 181 settings / 49 tokens / 20 artwork / 68 variants / 178 icons / 46 skills / lazy 102/1,303 / first-load 436,313 B gz source (325,270 B served wire after JS/HTML/CSS comment-strip, -20% vs round 3 wire 406,568; budget 455,000, 18,687 B headroom); counts 729/4/0, local only, no push, owner retest pending. Previous: round 3 complete 9,346 passed-equivalent / 0 genuine / 112 skipped of 9,483.
Latest milestone (Phase 51 close, 2026-12-17): **9,219 passed-equivalent / 0 genuine / 112 skipped of 9,356 collected (24 round-robin sections over 687 top-level files + integration 42/42 reconciled: raw 9,202 passed / 38 failed / 112 skipped — 25 known virtual-adapter LAN environment failures, 2 vision disk-full environment failures, 11 shape/genuine seam failures fixed and delta-verified; +4 fix tests after the milestone, affected files re-run; no single green full run claimed)**; smoke 155 PASS, tabs 406 PASS, fresh-DB desktop+mobile zero page errors. The Phase 50 milestone was 9,150 passed-equivalent of 9,287. (Phase 50 close,
2026-12-17): **9,150 passed-equivalent / 0 genuine / 112 skipped of 9,287 collected** (reconciled in
24 round-robin sections over 680 top-level files + integration 42/42: raw 9,135 passed / 40 failed /
112 skipped — 25 known virtual-adapter LAN environment failures, 15 shape/genuine seam failures fixed and
delta-verified over the previously-failing non-LAN files; no
single green full run claimed); smoke 155 PASS, tabs 406 PASS, fresh-DB
desktop+mobile zero page errors. The Phase 49 milestone was 9,078 passed-equivalent of 9,215. The Phase 48 milestone was 9,002 passed-equivalent of 9,139. The Phase 47 milestone was 8,900 passed-equivalent of 9,037. The Phase 46 milestone was 8,796 passed-equivalent of 8,933. The Phase 45 milestone was 8,727 passed-equivalent of 8,864; the Phase 44 milestone was 8,634 passed-equivalent of 8,771; the Phase 43 milestone was 8,576 passed-equivalent of 8,713; the Phase 42 milestone was 8,563 passed-equivalent of 8,700; the Phase 41 milestone was 8,501 passed-equivalent of 8,640; the Phase 40 milestone was 8,429 passed-equivalent of 8,568 (whole-night A-to-Z + live tiny-local-model testing followed it; reports `docs/planning/phase40/P40-NIGHT-TESTING.md` and `P40-LOCAL-MODEL-LIVE-TEST.md`); the Phase 39 milestone was 8,344 passed-equivalent of 8,481; the Phase 38 milestone was 8,267 passed-equivalent of 8,404. The white-box/black-box verification + Q1–Q3 refinement that
followed Phase 30, before Phase 31 (2026-12-16, `docs/planning/WHITE_BLACK_BOX_VERIFICATION_2026-12-16.md`)
is not a new full-suite milestone claim: its final regression was tabs 406 PASS
+ smoke 155 PASS, delta suite 58 passed + neighbours 23 passed, and the Q3
full-suite coverage run measured **86.39% union** (100,319/116,118 statements;
7,617 passed / 39 failed / 7 errors / 112 skipped under coverage, failures
classified environmental/pin-rot/LAN-adapter, none Q3-caused). The Phase 37 milestone
(8,202 passed-equivalent of 8,314), Phase 36 milestone
(8,112 passed-equivalent of 8,249) and Phase 35 milestone
(8,041 passed-equivalent of 8,178) are the prior records; the
Phase 49 total above supersedes them. The dated totals below are the historical record. Phase 2D adds 6 files to the 240 of FIN-1: `test_saved_themes.py` (FIN-2), `test_fin4_hardcoded_values.py` (FIN-4), `test_fin5_error_wording.py` + `test_fin5_search_ranking.py` (FIN-5), `test_lint_tests_zero.py` (FIN-7), `test_smoke_route_handlers.py` (FIN-10). As of Phase 2B batch OPT-10 (2026-12-08):
**3,595 passed, 108 skipped, 0 unreconciled failures** — full isolated suite
reconciled in sixths + integration (`--cached-embeddings --timeout 2700
--scratch-dir /dev/shm/sangam-opt10-<part>`); 3,703 tests collected. The 5 in-split
failures were all genuine OPT-7/OPT-8 regressions fixed in-batch (the design-slop
gate broken by OPT-7 CSS, the duplication audit drifted by OPT-7's new module,
the OPT-6 loop-yield test's timing floor, Alembic `fileConfig` disabling existing
loggers, and stale e2e locators from OPT-7 labels plus the OPT-8 features cache
— each re-proven in the clean re-runs, see `docs/planning/RESUME.md` OPT-10) — so the reconciled total is 3,595 in-split
+ integration, all failures accounted for. Skipped count is unchanged at 108. No
single green run is claimed. At Phase 2C batch REF-15 (final deep verification, 2026-12-08) the reconciled
suite is **3,631 passed / 108 skipped / 0 unreconciled failures (3,739 collected)** — sixths + integration, logs
`test-results/isolated-pytest-ref15-{s1,s2,s3,s4,s5,s6,s1r,s6r}.log`; the single in-split failure was the known OPT-3 timing artifact, re-proven 3/3 standalone. Caveat: splits S2–S5 ran on intermediate snapshots predating the last e2e-only fixes, so no single green run is claimed for REF-15 either (see `docs/planning/RESUME.md`, REF-15 section). At FIN-10 (final deep verification, 2026-12-08) the reconciled suite is **3,735 passed / 108 skipped / 75 subtests passed / 0 unreconciled failures (3,848 collected)** — sixths + integration, logs `~/workspace/sangam-final/logs/fin10/isolated-pytest-fin10-{s1..s6,int}.log`; the 5 in-split failures were all re-proven standalone 3/3 (known split-ordering/timing families, none a regression). No single green run is claimed (see `docs/planning/RESUME.md`, FIN-10 section). Later milestones supersede those counts: Phase 5 P5-D (2026-12-11) reconciled **5,619 passed-equivalent / 0 real failures / 112 skipped**; Phase 6 P6-G (2026-12-11) reconciled **5,656 passed-equivalent / 0 real failures / 112 skipped**. Phase 7 batches P7-1…P7-17 + P7-UI-1/2 each landed with their own new/neighbour tests and probes (evidence in `~/workspace/sangam-phase7/evidence/`); the Phase 7 milestone (P7-19) reconciled suite is **5,836 passed-equivalent / 0 real failures / 112 skipped** and Phase 8 closed at **5,944 passed-equivalent** (47 genuine failures found and fixed + delta-verified; see §15 / CHANGELOG). No single green full run is claimed for either. The backend package is importable via the path setup in
`tests/conftest.py` (plus `PYTHONPATH=mainfiles` in CI).

Representative modules:

| Area | Files | Coverage |
|-----------|-------|----------|
| Authentication | `test_auth.py` | Password hashing, tokens, session lifecycle, brute-force lockout |
| API surface | `test_api.py`, `tests/integration/test_api_*.py` | Route behavior, auth gates, chat/model/file endpoints |
| Documents + RAG | `test_document.py`, `test_rag.py` | Extraction, truncation, chunking, retrieval |
| Models/providers | `test_models.py`, `test_providers.py`, `test_provider_adapters.py`, `test_llm.py` | Live fetch, filtering, Ollama discovery, curated fallback, routing |
| Enhanced routing | `test_enhanced_routing.py`, `test_standalone_routing.py` | Provider scoring, resilience, fallback dispatch |
| Response intelligence | `test_response_intelligence.py`, `test_capability_orchestration.py`, `test_clarification.py`, `test_response_events.py` | Ambiguity triggers, clarification gate, canonical SSE events |
| Policy + postprocessing | `test_policy_domain.py`, `test_policy_integration.py`, `test_policy_module.py`, `test_postprocessor.py` | Response policy rules, uncertainty hedging |
| Web search | `test_websearch.py` | DuckDuckGo parser, format_context, providers |
| Memory + feedback | `test_memory.py`, `test_message_feedback.py`, `test_preferences.py` | Cross-session memory, message feedback, user preferences |
| Streaming + frontend contract | `test_streaming.py`, `test_frontend_response_controller.py` | SSE frame format, client state machine |
| Phase 3: Knowledge + Agents | `test_phase3.py` | Knowledge graph, approval gate (approve/deny), run history |
| Phase 4: Create + Learn | `test_phase4.py` | Artifacts, spec wizard, quality preview |
| Phase 5: Automations | `test_phase5.py` | Automation CRUD, scheduler |
| Phase 6: Behaviors | `test_phase6_behaviors.py` | Budget stop, settings roundtrip, 1k-node graph perf, routing |
| Phase 6: Teams streaming | `test_teams_streaming.py` | SSE streaming, per-agent retry |
| Phase 6: Graph provenance | `test_graph_provenance.py` | Edge provenance, memory wings |
| Phase 6: Compare + Arena | `test_compare_arena.py` | Parallel compare, leaderboard |
| Phase 6: Fallback chain | `test_fallback_chain.py` | Circuit breakers, quotas, fallback |
| E2E (Playwright) | `tests/e2e/` | Smoke boot, authentication, composer popovers, Settings, chat, knowledge, and responsive layout flows |
| Other | `test_startup.py`, `test_schemas.py`, `test_skill_registry.py`, `test_skills.py`, `test_executor_coverage.py`, `test_context_manager.py`, `test_prompt_injection_new.py`, `test_ratelimit_redis.py`, `test_main.py`, `test_e2e.py` | Launcher, validation, skills, context truncation, injection detection, Redis limiter |

**Frontend module validation:** `scripts/check_frontend_modules.mjs` parses and links
all 198 frontend JS files (1 `app.js` + 3 `core/` + 120 `features/` + 67 `shared/` + 7
`vendor/`, counted by `scripts/count_docs_numbers.py`) through V8 (`node --experimental-vm-modules`). This catches
import/export errors that `node --check` misses.

**UI gates (stabilisation batch 10):** a UI change counts as done only when it
passes the thirteen-item finish gate in `docs/planning/UI_FINISH_GATE.md` (item 8, the Theme Studio contrast check, added by Phase 2D batch FIN-2; items 11–13 added by Phase 3 P3-44). Two
checkers enforce the checkable parts. `scripts/design-slop-check.py` is a
deterministic static checker over the frontend (rules SLOP-01…SLOP-09:
hardcoded colours/spacing/px, static inline styles, `.style.display`
assignments, purple-to-blue gradients, the deliberate 10px/12px card-radius
split as a WARN); it exits 0 clean, 2 on findings, 1 on an unscannable target
or stale waiver, and waivers live in `scripts/design-slop-waivers.json`
(max 15, each with a reason). `tests/e2e/verify_responsive.py` renders 30
surfaces plus the project-delete dialog at 1280/768/390 in real Chromium
(dark theme, plus a fresh light-theme render for contrast — a mid-page theme
flip measures the CSS transition mid-flight, not a real page load) and fails
on page-level overflow, elements sticking out of the viewport, tap targets
under 24px at 390px, below-AA contrast, or content missing at the narrow
width. Design tokens live in `mainfiles/frontend/css/style.css` (`--space-*`,
`--radius-*`, `--text-*`); visibility toggles use the `.hidden` class, never
inline `display` styles (the one exception is the `utils.js` show/hide helper,
which must restore `table-row`/`table-cell`).

### 12.2 Running Tests

```bash
# pytest (the runner — asyncio_mode=auto via pyproject.toml; fixtures in tests/conftest.py)
# Windows: direct pytest is safe on a real install since P23-QA-WINDOWS —
# root/tests conftest force an in-memory DATABASE_URL + temporary state
# before any backend import and the session guard refuses to start if
# anything still points at live data (QA-01/QA-06).
venv\Scripts\python.exe -m pytest tests -v

# Linux: plain `pytest tests` fails at collection in this shell — use the isolated runner
.venv-linux/bin/python scripts/run_isolated_tests.py --cached-embeddings --scratch-dir /dev/shm/sangam-suite

# with coverage (what CI runs)
PYTHONPATH=mainfiles TEST_MODE=1 python -m pytest tests -q --cov=backend --cov-report=term-missing
```

### 12.3 CI Pipeline (GitHub Actions)

The `.github/workflows/ci.yml` has three jobs (`verify`, `browser-release`, `security` — counted by `scripts/count_docs_numbers.py`):

**verify** — checkout, Python 3.13, Node 22, install deps (root `requirements.txt` + `mainfiles/backend/requirements-dev.txt`), `compileall` on `mainfiles/backend`/`start.py`/`scripts`/`tests`, run the unified pytest suite with pytest-cov (`PYTHONPATH=mainfiles`, `TEST_MODE=1`), enforce the coverage gate (66%, see `pyproject.toml`), `node --check` every file under `mainfiles/frontend/js`, and validate the frontend module graph with `scripts/check_frontend_modules.mjs`.

**browser-release** — installs Playwright 1.64.0 + Chromium and runs `scripts/verify_browser_release.py --download-fixtures` (two isolated Chromium suites for streaming, state restoration, tabs, attachments and provider switching; the gate fails if either suite fails or skips a check).

> **Note:** the coverage gate `fail_under=66` in `pyproject.toml` is unchanged. Its origin was the measured pytest baseline (66.27% on Linux/CI, 66.47% on Windows, as of 2026-10-07, 1148 passed / 100 skipped on the unified tree) rather than the historical 76%. The current measured coverage is the Q3 union **86.39%** (100,319/116,118 statements, full suite in 10 sections, 2026-12-16; see §12.1) — the gate was deliberately not raised yet (recorded follow-up decision), so 66 is a floor, not the measured value. Raise `fail_under` in `pyproject.toml` (and the workflow) when that decision is taken.

**security** — Bandit static analysis and Safety dependency scan, uploaded as build artifacts (both non-blocking).

### 12.4 Rollback

The rollback plan for significant architecture changes is `docs/planning/ROLLBACK_PLAN.md` (SG-0137): schema-migration rollback (reverse table-rebuild, with the rehearsed `provider_keys` PK shape and its precondition), snapshot-push rollback via the sync record, configuration rollback, and per-batch release revert in a scratch worktree first. Rehearsals: `scripts/rehearse_provider_keys_rollback.py`.

---

## 13. Configuration Reference

### 13.1 Environment Variables (`.env`)

```dotenv
# --- Application ---
APP_NAME=Sangam                              # App title in API responses (configurable)
ENV=development                                # development | production (enables HSTS)
APP_DEBUG=false                                # FastAPI debug (maps to settings.DEBUG)
API_PREFIX=/api                                # URL prefix for all routes
ALLOWED_ORIGINS=["http://localhost:5500","http://127.0.0.1:5500","http://localhost:3000"]

# --- Security ---
MASTER_KEY=                                    # Fernet key for encrypting provider keys at rest
                                               # (start.py generates this automatically on first run)

# --- Storage ---
MAX_UPLOAD_SIZE_MB=25                          # File upload limit

# --- Provider API Keys (only set what you use) ---
OPENAI_API_KEY=sk-...
ANTHROPIC_API_KEY=sk-ant-...
NVIDIA_NIM_API_KEY=nvapi-...
TOGETHER_API_KEY=...
GROQ_API_KEY=gsk_...
OPENROUTER_API_KEY=sk-or-...
DEEPSEEK_API_KEY=sk-...
MISTRAL_API_KEY=...
GEMINI_API_KEY=AIza...
GATEWAY_API_KEY=...                          # optional (local proxy)

# --- Local Runtimes ---
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_AUTO_START=true        # Set false when managing the Ollama server separately
LM_STUDIO_BASE_URL=http://localhost:1234/v1
VLLM_BASE_URL=http://localhost:8001/v1

# --- Web Search (optional, DuckDuckGo is default) ---
WEB_SEARCH_PROVIDER=          # tavily, brave, or blank for DuckDuckGo
WEB_SEARCH_API_KEY=           # Required for Tavily/Brave
WEB_SEARCH_MAX_RESULTS=5
```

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
| GET | `/api/notes/shared/{token}` | No | Public escaped read-only shared quick-note page, hashed token, expiry/revoke (Phase 8 P8-GAP-2) |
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
| GET | `/api/agents/shared/{token}` | Yes | Shared agent card (sanitised) (Phase 8 P8-AGENT-2) |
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
| POST | `/api/teams/council/dry-route` | Yes | Council dry-route preview (Phase 8 P8-AGENT-2) |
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
| POST | `/api/teams/council/deliberate` | Yes | Council Deliberate mode; splits returned, never manufactured consensus (Deep-read Wave-2); Batch 13 adds panel/profile/manual members, domain-seat locking, Chairman synthesis, enforcement re-prompts, session metadata, verdict-specific kill criteria; the response names the provider recipient (SG-0139). Stabilisation batch 12 (2026-12-07, D-STAB12-7) adds modes: `full` (default, unchanged), `duo` (exactly 2 lenses; a 1–1 tie is broken only by a pre-locked domain seat, otherwise the tie stands — never by mining chairman prose), `triad` (exactly 3 lenses; verdict carries "Strongest argument per option" extracted deterministically from Round-2 "strengthen" sentences); unknown mode or a panel size mismatching the mode → 422; P34-AUTO-AGENT adds an optional client `idempotency_key` + budget gate — outcome ledger appended exactly once, a still-running replay is a plain 409 |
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
| POST | `/api/tools/openapi/servers` | Yes | Import server (Phase 7 P7-12) |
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
### 13.3 Database Schema

┌───────────────────┐       ┌───────────────────┐
│       users       │       │   auth_sessions   │
├───────────────────┤       ├───────────────────┤
│ id (PK)           │──┐    │ id (PK)           │
│ username (unique) │  └───>│ user_id (FK)      │
│ password_salt     │       │ token_hash (uniq) │
│ password_hash     │       │ expires_at (idx)  │
│ created_at        │       │ created_at        │
└───────────────────┘       └───────────────────┘

┌────────────────────────────┐
│  password_reset_tokens     │
├────────────────────────────┤
│ id (PK)                    │
│ user_id (FK)               │
│ token_hash (idx)           │
│ used (single-use flag)     │
│ expires_at (idx, 30 min)   │
│ created_at                 │
└────────────────────────────┘

┌──────────────────────┐       ┌────────────────────────┐
│       chats          │       │     messages           │
├──────────────────────┤       ├────────────────────────┤
│ id (PK)              │──┐    │ id (PK)                │
│ title                │  └───>│ chat_id (FK)           │
│ model                │       │ role                   │
│ summary (rolling)    │       │ content (TEXT)         │
│ key_topics           │       │ model                  │
│ summarized_at        │       │ file_ids (comma-sep)   │
│ created_at           │       │ response_time          │
│ updated_at           │       │ feedback (up|down)     │
└──────────────────────┘       │ feedback_note          │
                               │ created_at             │
┌───────────────────┐          └────────────────────────┘
│   uploaded_files  │
├───────────────────┤       ┌───────────────────┐
│ id (PK)           │       │  provider_keys    │
│ filename          │       ├───────────────────┤
│ stored_path       │       │ provider_id (PK)  │
│ extension         │       │ api_key_encrypted │
│ size_bytes        │       │   (LargeBinary)   │
│ extracted_text    │       │ updated_at        │
│ created_at        │       └───────────────────┘
└───────────────────┘

┌───────────────────────────────┐
│      user_preferences         │
├───────────────────────────────┤
│ user_id (PK, FK → users)      │
│ response_style (concise|      │
│   balanced|detailed)          │
│ formality (casual|neutral|    │
│   formal)                     │
│ expertise_level (beginner|    │
│   general|expert)             │
│ settings_json (TEXT)          │  ← Phase 2: typed settings
│ updated_at                    │
└───────────────────────────────┘

┌───────────────────┐       ┌───────────────────┐
│   custom_agents   │       │    agent_runs     │
├───────────────────┤       ├───────────────────┤
│ id (PK)           │       │ id (PK)           │
│ user_id (FK)      │       │ user_id (FK)      │
│ name              │       │ agent_id (FK)     │
│ system_prompt     │       │ status            │
│ tools_json        │       │ created_at        │
│ created_at        │       └───────────────────┘
└───────────────────┘          ↑ Phase 3: Agent Hub

┌───────────────────┐       ┌───────────────────┐
│    artifacts      │       │ artifact_versions │
├───────────────────┤       ├───────────────────┤
│ id (PK)           │──┐    │ id (PK)           │
│ user_id (FK)      │  └──>│ artifact_id (FK)  │
│ title             │       │ version           │
│ type              │       │ content           │
│ content           │       │ created_at        │
│ created_at        │       └───────────────────┘
└───────────────────┘          ↑ Phase 4: Create Hub

┌───────────────────┐       ┌───────────────────┐
│   automations     │       │  arena_results    │
├───────────────────┤       ├───────────────────┤
│ id (PK)           │       │ id (PK)           │
│ user_id (FK)      │       │ user_id (FK)      │
│ name              │       │ prompt            │
│ trigger           │       │ winner_model      │
│ action            │       │ loser_model       │
│ config_json       │       │ models_compared   │
│ enabled           │       │ created_at        │
│ last_run          │       └───────────────────┘
│ next_run          │          ↑ Phase 6: Arena
│ created_at        │
└───────────────────┘
   ↑ Phase 5: Automations
```


> The diagram above is the Phase-0 core subset (12 tables), kept for orientation — it is NOT the whole schema. The full inventory below is generated from the tree (`python scripts/count_docs_numbers.py --arch-13-3`, which greps `__tablename__` across `mainfiles/backend/`): 188 tables.

| Table | Defined in |
| --- | --- |
| `abstention_decisions` | `mainfiles/backend/ledgers.py` |
| `account_budgets` | `mainfiles/backend/budgets.py` |
| `agent_approvals` | `mainfiles/backend/hooks.py` |
| `agent_runs` | `mainfiles/backend/models.py` |
| `analytics_events` | `mainfiles/backend/models.py` |
| `annotation_eval_cases` | `mainfiles/backend/distribution.py` |
| `annotation_eval_datasets` | `mainfiles/backend/distribution.py` |
| `annotation_eval_results` | `mainfiles/backend/distribution.py` |
| `approach_reuses` | `mainfiles/backend/run_memory.py` |
| `arena_results` | `mainfiles/backend/models.py` |
| `artifact_kv_entries` | `mainfiles/backend/models.py` |
| `artifact_versions` | `mainfiles/backend/models.py` |
| `artifacts` | `mainfiles/backend/models.py` |
| `auth_sessions` | `mainfiles/backend/models.py` |
| `automation_integrations` | `mainfiles/backend/automation_integrations.py` |
| `automation_runs` | `mainfiles/backend/models.py` |
| `automations` | `mainfiles/backend/models.py` |
| `background_turns` | `mainfiles/backend/models.py` |
| `backup_runs` | `mainfiles/backend/backup_jobs.py` |
| `blind_preferences` | `mainfiles/backend/models.py` |
| `briefing_deliveries` | `mainfiles/backend/models.py` |
| `budget_reservations` | `mainfiles/backend/run_guardrails.py` |
| `caldav_accounts` | `mainfiles/backend/caldav_sync.py` |
| `caldav_links` | `mainfiles/backend/caldav_sync.py` |
| `calendar_events` | `mainfiles/backend/calendar_events.py` |
| `calendar_subscriptions` | `mainfiles/backend/calendar_events.py` |
| `chat_generated_media` | `mainfiles/backend/models.py` |
| `chat_generated_media_ownership` | `mainfiles/backend/models.py` |
| `chat_media_references` | `mainfiles/backend/models.py` |
| `chat_message_shares` | `mainfiles/backend/models.py` |
| `chat_reply_failures` | `mainfiles/backend/models.py` |
| `chat_reply_origins` | `mainfiles/backend/models.py` |
| `chat_shares` | `mainfiles/backend/models.py` |
| `chat_turn_failures` | `mainfiles/backend/models.py` |
| `chats` | `mainfiles/backend/models.py` |
| `crawl_jobs` | `mainfiles/backend/crawl_job.py` |
| `crawl_pages` | `mainfiles/backend/crawl_job.py` |
| `crawl_resume_states` | `mainfiles/backend/crawl_job.py` |
| `crew_runs` | `mainfiles/backend/crew.py` |
| `custom_agent_diary_entries` | `mainfiles/backend/models.py` |
| `custom_agent_knowledge_sources` | `mainfiles/backend/models.py` |
| `custom_agent_versions` | `mainfiles/backend/models.py` |
| `custom_agents` | `mainfiles/backend/models.py` |
| `data_analysis_datasets` | `mainfiles/backend/models.py` |
| `data_analysis_runs` | `mainfiles/backend/models.py` |
| `decision_records` | `mainfiles/backend/typed_decisions.py` |
| `design_projects` | `mainfiles/backend/models.py` |
| `diagram_brands` | `mainfiles/backend/diagrams.py` |
| `durable_conversations` | `mainfiles/backend/durable_conversations.py` |
| `durable_tasks` | `mainfiles/backend/durable_tasks.py` |
| `egress_events` | `mainfiles/backend/ledgers.py` |
| `email_accounts` | `mainfiles/backend/email_inbox.py` |
| `email_attachments` | `mainfiles/backend/email_inbox.py` |
| `email_drafts` | `mainfiles/backend/email_inbox.py` |
| `email_messages` | `mainfiles/backend/email_inbox.py` |
| `embed_usage` | `mainfiles/backend/distribution.py` |
| `embed_widgets` | `mainfiles/backend/distribution.py` |
| `embedding_consistency` | `mainfiles/backend/embedding_guard.py` |
| `engineering_pipelines` | `mainfiles/backend/engineering_pipeline.py` |
| `engineering_stages` | `mainfiles/backend/engineering_pipeline.py` |
| `eval_results` | `mainfiles/backend/models.py` |
| `eval_suite_cases` | `mainfiles/backend/eval_suites.py` |
| `eval_suite_gates` | `mainfiles/backend/eval_suites.py` |
| `eval_suite_proposals` | `mainfiles/backend/eval_suites.py` |
| `eval_suite_results` | `mainfiles/backend/eval_suites.py` |
| `eval_suite_runs` | `mainfiles/backend/eval_suites.py` |
| `eval_suites` | `mainfiles/backend/eval_suites.py` |
| `eval_tasks` | `mainfiles/backend/models.py` |
| `goals` | `mainfiles/backend/goal_models.py` |
| `gotify_channels` | `mainfiles/backend/gotify.py` |
| `gotify_delivery_attempts` | `mainfiles/backend/gotify.py` |
| `group_conversations` | `mainfiles/backend/polish_cluster.py` |
| `group_messages` | `mainfiles/backend/polish_cluster.py` |
| `habit_checkins` | `mainfiles/backend/everyday.py` |
| `habits` | `mainfiles/backend/everyday.py` |
| `hook_approvals` | `mainfiles/backend/hook_monitor.py` |
| `hunt_brain_endpoints` | `mainfiles/backend/hunt_campaign.py` |
| `hunt_campaign_findings` | `mainfiles/backend/hunt_campaign.py` |
| `hunt_campaign_stages` | `mainfiles/backend/hunt_campaign.py` |
| `hunt_campaigns` | `mainfiles/backend/hunt_campaign.py` |
| `hunt_chains` | `mainfiles/backend/hunt_campaign.py` |
| `hunt_dry_run_plans` | `mainfiles/backend/hunt_campaign.py` |
| `hunt_learn_records` | `mainfiles/backend/hunt_campaign.py` |
| `improvement_proposals` | `mainfiles/backend/ledgers.py` |
| `integration_post_attempts` | `mainfiles/backend/automation_integrations.py` |
| `learner_progress` | `mainfiles/backend/learn/progress.py` |
| `ledger_state` | `mainfiles/backend/ledgers.py` |
| `life_entries` | `mainfiles/backend/life_data.py` |
| `mcp_servers` | `mainfiles/backend/mcp_catalogue.py` |
| `media_jobs` | `mainfiles/backend/models.py` |
| `memory_entities` | `mainfiles/backend/memory/graph.py` |
| `memory_entity_aliases` | `mainfiles/backend/memory/graph.py` |
| `memory_entity_links` | `mainfiles/backend/memory/entities.py` |
| `memory_log` | `mainfiles/backend/memory/log.py` |
| `memory_relations` | `mainfiles/backend/memory/graph.py` |
| `memory_transcripts` | `mainfiles/backend/memory/transcripts.py` |
| `messages` | `mainfiles/backend/models.py` |
| `model_benchmarks` | `mainfiles/backend/model_fit.py` |
| `model_skill_bindings` | `mainfiles/backend/models.py` |
| `night_items` | `mainfiles/backend/night_models.py` |
| `night_reports` | `mainfiles/backend/night_models.py` |
| `note_link_index` | `mainfiles/backend/note_graph.py` |
| `notebook_insights` | `mainfiles/backend/models.py` |
| `notebook_notes` | `mainfiles/backend/models.py` |
| `notebook_saved_transforms` | `mainfiles/backend/models.py` |
| `notebook_sources` | `mainfiles/backend/models.py` |
| `notebook_transforms` | `mainfiles/backend/models.py` |
| `notebooks` | `mainfiles/backend/models.py` |
| `notifications` | `mainfiles/backend/models.py` |
| `notify_channels` | `mainfiles/backend/notify_channels.py` |
| `notify_delivery_attempts` | `mainfiles/backend/notify_channels.py` |
| `observations` | `mainfiles/backend/memory/observations.py` |
| `openapi_tool_servers` | `mainfiles/backend/models.py` |
| `paired_devices` | `mainfiles/backend/lan_pairing.py` |
| `password_reset_tokens` | `mainfiles/backend/models.py` |
| `pbl_sessions` | `mainfiles/backend/learn/pbl.py` |
| `pending_pairings` | `mainfiles/backend/lan_pairing.py` |
| `personal_api_tokens` | `mainfiles/backend/account_security.py` |
| `phone_approval_tokens` | `mainfiles/backend/phone_approval.py` |
| `pipeline_chain_reviews` | `mainfiles/backend/spec_chain.py` |
| `pipeline_review_packages` | `mainfiles/backend/spec_chain.py` |
| `pipeline_task_runs` | `mainfiles/backend/spec_chain.py` |
| `podcast_episodes` | `mainfiles/backend/polish_cluster.py` |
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
| `published_pages` | `mainfiles/backend/distribution.py` |
| `quality_criteria` | `mainfiles/backend/quality_loop.py` |
| `quality_datasets` | `mainfiles/backend/quality_loop.py` |
| `quality_measurements` | `mainfiles/backend/quality_loop.py` |
| `quick_notes` | `mainfiles/backend/quick_notes.py` |
| `research_jobs` | `mainfiles/backend/research/deep_research.py` |
| `research_run_ledger` | `mainfiles/backend/research/deep_research.py` |
| `run_annotations` | `mainfiles/backend/models.py` |
| `run_approaches` | `mainfiles/backend/run_memory.py` |
| `run_budgets` | `mainfiles/backend/run_guardrails.py` |
| `run_file_snapshots` | `mainfiles/backend/run_file_snapshots.py` |
| `run_idempotency_claims` | `mainfiles/backend/run_guardrails.py` |
| `run_resume_links` | `mainfiles/backend/run_guardrails.py` |
| `run_summaries` | `mainfiles/backend/run_memory.py` |
| `run_triggers` | `mainfiles/backend/run_guardrails.py` |
| `saved_chat_artifacts` | `mainfiles/backend/models.py` |
| `saved_chat_code` | `mainfiles/backend/models.py` |
| `saved_prompts` | `mainfiles/backend/models.py` |
| `security_allowlist_targets` | `mainfiles/backend/security_guardrails.py` |
| `security_audit` | `mainfiles/backend/security_guardrails.py` |
| `security_catalog_settings` | `mainfiles/backend/security_guardrails.py` |
| `security_findings` | `mainfiles/backend/security_guardrails.py` |
| `security_runs` | `mainfiles/backend/security_guardrails.py` |
| `spec_chain_artifacts` | `mainfiles/backend/spec_chain.py` |
| `standing_answers` | `mainfiles/backend/memory/standing.py` |
| `tasks` | `mainfiles/backend/goal_models.py` |
| `team_agent_models` | `mainfiles/backend/team_mailbox.py` |
| `team_goal_artifacts` | `mainfiles/backend/team_pipeline.py` |
| `team_lookout_scans` | `mainfiles/backend/team_pipeline.py` |
| `team_messages` | `mainfiles/backend/team_mailbox.py` |
| `team_pipeline_runs` | `mainfiles/backend/team_pipeline.py` |
| `team_skill_proposals` | `mainfiles/backend/team_pipeline.py` |
| `team_tasks` | `mainfiles/backend/team_mailbox.py` |
| `team_verdicts` | `mainfiles/backend/team_pipeline.py` |
| `telemetry_configs` | `mainfiles/backend/telemetry_export.py` |
| `telling_events` | `mainfiles/backend/telling_models.py` |
| `tool_call_journal` | `mainfiles/backend/run_guardrails.py` |
| `tool_permissions` | `mainfiles/backend/models.py` |
| `totp_credentials` | `mainfiles/backend/account_security.py` |
| `totp_recovery_codes` | `mainfiles/backend/account_security.py` |
| `trained_models` | `mainfiles/backend/eval_depth.py` |
| `undo_journal` | `mainfiles/backend/undo_journal_models.py` |
| `uploaded_files` | `mainfiles/backend/models.py` |
| `usage_ledger` | `mainfiles/backend/budgets.py` |
| `user_preferences` | `mainfiles/backend/models.py` |
| `users` | `mainfiles/backend/models.py` |
| `watched_files` | `mainfiles/backend/kb_sync.py` |
| `watched_folders` | `mainfiles/backend/kb_sync.py` |
| `workbench_runs` | `mainfiles/backend/models.py` |
| `workflow_run_events` | `mainfiles/backend/models.py` |
| `workflow_runs` | `mainfiles/backend/models.py` |
| `workflow_versions` | `mainfiles/backend/workflows.py` |
| `workflows` | `mainfiles/backend/models.py` |

<!-- 188 tables. Regenerate: python scripts/count_docs_numbers.py --arch-13-3 -->


### 13.4 Startup Sequence

The `start.py` launcher:
1. **Ensure virtual environment** — creates `venv/` if missing
2. **Install dependencies** — `pip install -r requirements.txt` (with SHA-256 caching)
3. **Bootstrap `.env`** — creates `.env` from `.env.example` if missing and fills in a valid `MASTER_KEY` when the value is blank
4. **Free stale ports** — clears only a stale Sangam process holding port 8001 or 5500; a foreign application on either port is never killed and is reported in plain words instead (WB-STARTUP)
5. **Start frontend first** — `python scripts/serve_frontend.py --port 5500` serving `mainfiles/frontend/` with gzip (OPT-8; was plain `python -m http.server`, which served the 6.37 MB first load uncompressed) (started before the backend so the backend's stdout pipe is not inherited)
6. **Start backend** — `uvicorn backend.main:app --host 127.0.0.1 --port 8001` with `mainfiles/` on `PYTHONPATH`, stdout piped through the launcher (LAN mode binds Wi-Fi on the next normal start after it is enabled)
7. **Wait and open the browser** — waits patiently for readiness (180 s, plain progress; a cold backend can need 13–22 s) and opens the browser by itself when Sangam is ready, with one calm "Sangam is running — open this address" line; JS/CSS are served `no-cache` (revalidate) so a pull cannot leave stale modules, and a user updating from a pre-fix copy should hard-refresh once (`Ctrl+Shift+R`)
8. **Monitor** — watches both processes; terminates both on Ctrl+C

The launcher imports `pandas` only on Windows (Phase 6 P6-D — the import exists solely to surface a Windows AppLocker/Application-Control DLL block; off Windows it cost ~0.94 s and ~50 MB idle RSS for a check that can never fire there). This bootstrap behavior is intentional: first-time setup is friction-free, and the generated `MASTER_KEY` is required to encrypt provider API keys safely at rest.

### 13.5 Ports

| Service | URL | Description |
|---------|-----|-------------|
| Frontend | http://127.0.0.1:5500 | Chat interface |
| Backend API | http://127.0.0.1:8001 | REST API |
| API Docs | http://127.0.0.1:8001/docs | Swagger UI |
| Ollama | http://localhost:11434 | Local LLM runtime (if installed) |

---

## Data Flow Diagram (Complete)

```
┌─────────────────────────────────────────────────────────────────────────┐
│                           FRONTEND (port 5500)                          │
│                                                                         │
│  ┌──────────────────────────────────────────────────────────────────┐   │
│  │  app.js → nav.js (destination registry) → state.js (signals)     │   │
│  │  ┌──────────┐┌──────────┐┌──────────┐┌──────────┐┌──────────┐  │   │
│  │  │ Chat     ││ Agents   ││Knowledge ││ Create   ││ Learn    │  │   │
│  │  │ (pinned) ││ Hub+Teams││ Graph    ││ Hub      ││ Mode     │  │   │
│  │  └──────────┘└──────────┘└──────────┘└──────────┘└──────────┘  │   │
│  │  ┌──────────┐┌──────────┐┌──────────┐┌──────────────────┐     │   │
│  │  │ Code     ││ Library  ││ Insights ││ Automations etc. │     │   │
│  │  │ Agent    ││ (skills) ││          ││                    │     │   │
│  │  └──────────┘└──────────┘└──────────┘└──────────────────┘     │   │
│  │  tabs/ (mount-once) │ inspector/ │ tray/ (jobs)                │   │
│  └──────────────────────────────────────────────────────────────────┘   │
│                            │                                            │
│              apiFetch() / streamChatCompletion() / parseSSE()            │
│                            │                                            │
└────────────────────────────┼───────────────────────────────────────────┘
                             │
┌────────────────────────────┼───────────────────────────────────────────┐
│                    BACKEND (port 8001)                                  │
│                            │                                            │
│  ┌─────────────────────────┴─────────────────────────────────────────┐ │
│  │  main.py — FastAPI app + CORS + lifespan                          │ │
│  │  ├── /api/auth/* — auth.py (register, login, logout, session)     │ │
│  │  ├── /api/* — handlers in api_routes/                          │ │
│  │  └── /api/skills/* — skills/api_skills.py (skills CRUD + execute) │ │
│  └─────────────────────────┬─────────────────────────────────────────┘ │
│                            │                                            │
│  ┌─────────────────────────┴─────────────────────────────────────────┐ │
│  │  LLM Layer (llm.py)                                               │ │
│  │  ├── list_models() → live API fetch + curated fallback            │ │
│  │  ├── list_provider_status() → online/offline/needs_key per provider│ │
│  │  ├── stream_response_events() → provider adapters or LiteLLM     │ │
│  │  └── resolve_api_key() → DB keys (Fernet) or .env fallback       │ │
│  └─────────────────────────┬─────────────────────────────────────────┘ │
│                            │                                            │
│  ┌──────────┐  ┌──────────┴──────────┐  ┌───────────────────────────┐  │
│  │ SQLite   │  │ Document Extraction  │  │ Web Search                │  │
│  │(mainfiles│  │ (document.py)        │  │ (websearch.py)            │  │
│  │/history/ │  │ PDF  DOCX  XLSX     │  │ DuckDuckGo  Tavily  Brave │  │
│  │sangam.db)│  │ CSV  PPTX  Code     │  │                           │  │
│  └──────────┘  └─────────────────────┘  └───────────────────────────┘  │
│                            │                                            │
└────────────────────────────┼───────────────────────────────────────────┘
                             │
              ┌──────────────┴──────────────┐
              │                              │
       ┌────────┴────────┐          ┌─────────┴────────┐
       │  Ollama Server  │          │  Cloud Provider  │
       │  (localhost:    │          │  APIs            │
       │   11434)        │          │  (OpenAI,        │
       │  Local models   │          │   Anthropic,     │
       │                 │          │   Gemini, etc.)  │
       └─────────────────┘          └──────────────────┘
```
---

## 15. Recent Additions (Phase 51 to Phase 6 onwards — Dec 2026 programme and stabilisation)

> The Phase-6 heading used to carry the date 2026-10-09. The section now also holds the Dec-2026 programme additions (SG-0248/0260/0262, SG-0712–0716, SG-0699, eval/routing work) and the stabilisation batches, so the heading is renamed rather than the history rewritten.

### Drag Slide Editor (Phase 10 P10-SLIDES, `c2ffc0d5`)
- `backend/slide_deck.py`: deck model — validated JSON (`sangam_slides: 1`) stored in the existing owner-scoped `slides` artifact (no new table/route); percent-positioned text/picture/shape/table blocks (picture crop fractions, table rows/header), layouts, paper/chalk/plain themes, speaker notes; markdown decks convert in and back out. Save path refuses a broken deck (422) before touching the saved version.
- `backend/document_export.py`: deck PowerPoint (positioned boxes/shapes/pictures with native crop/tables/notes, theme background); document footnotes export as real Word footnotes / linked HTML notes / numbered PDF-text notes (P14-OFFICE) and landscape PDF (one 960x540 page per slide; JPEG embeds directly, 8-bit PNG decoded stdlib-only; remote pictures never fetched, skipped with a note). Other formats use the deck's markdown form. P21-OFFICE adds OpenDocument export (ODT/ODS/ODP, stdlib zip/XML via `backend/odf.py`; ODS in `spreadsheet.export_ods` with translated formulas + cached values; ODP positioned like PowerPoint) so files move both ways with LibreOffice, plus inline bold/italic/code/links in Word/HTML/ODT export and markdown speaker notes as real presentation notes; anything a format cannot carry is named in the export note. P22-OFFICE completes the ODS shape: charts embed as OpenDocument chart objects over the live cells (shared `_chart_layout` with the Excel exporter), the saved filter writes a database range with filter-hidden rows, print areas write print ranges, and `import_ods` reads charts/filter/print areas/column widths/frozen panes back; ODP picture crop writes native `fo:clip` measured in the picture's natural size (proven against LibreOffice rendering) and alt text travels into ODP/PPTX.
- `frontend/js/features/create/slide_editor.js`: slide list with drag reorder (+ arrow buttons), draggable/resizable blocks, double-click text editing, picture upload resized in-browser, Present mode (keyboard/fullscreen). No AI needed.

### Teams Streaming
- `backend/teams/streaming.py`: `stream_team_run()` yields SSE events per specialist
- `POST /api/teams/run/stream`: SSE endpoint with disconnect handling
- `POST /api/teams/retry-agent`: Retry single specialist

### Knowledge Graph Provenance
- Edges have `provenance`: EXTRACTED (from data), INFERRED (heuristic), AMBIGUOUS (uncertain)
- Memory wings: `wing:{kind}` hub nodes group memories by type
- `backend/graph_provenance.py`: `AnswerProvenance` tracks "used in this answer"

### Code Graph Per-Ecosystem Coverage (2026-12-05, SG-0248/0260/0262)

- Supported ecosystems are exactly Python (stdlib `ast`) and JavaScript/TypeScript (pure-Python scanner, `JS_EXTRACTOR_ID py-js-regex-v1`); `discover_files` indexes only `.py` `.js` `.jsx` `.mjs` `.cjs` `.ts` `.tsx`. No other ecosystem is claimed.
- **Build off the event loop (OPT-1, Phase 2B, D-OPT1-1/D-OPT1-2).** The graph is built in a threadpool/background daemon thread, never synchronously inside an async route handler: `ensure_fresh_graph_async()` serves a cached fresh graph at once, serves a stale graph at once while a single-flight background rebuild runs, and builds a cold graph in `asyncio.to_thread` (concurrent cold callers share one build). Build state + progress is `GET /code-graph/status`; startup kicks off a background warm-up build (off when `TEST_MODE=1`). The graph maps Sangam's own code only: any directory named `vendor` is pruned, `*.min.*` files, files over 1 MiB, and files with a line over 100,000 chars are skipped (thresholds ~6x/100x above the largest/longest first-party source; the vendored 2.9 MB single-line `mermaid.min.js` used to cost ~78–97 s in the extractor alone). Skips are counted in `stats` (`skipped_minified` / `skipped_long_line` / `skipped_oversize` / `skipped_dirs` / `skipped_files`), never silent. A cold build of the whole tree takes ~8 s. Chat render no longer fetches the 7.3 MB export for file-linking — it fetches `GET /code-graph/files` (~16 KB, `building` + empty list while the graph builds).

| Capability | Python | JavaScript / TypeScript |
|---|---|---|
| Discovery | `.py` files, `ast` parse | `.js` `.jsx` `.mjs` `.cjs` `.ts` `.tsx`, regex scanner |
| Symbols | functions, classes, methods, module-level names | functions, methods, classes, `const` arrow functions, TS `interface`/`type` (kind `type`) |
| `calls` edges | extracted from `ast` calls | extracted from call expressions; cross-file resolved by `resolve_symbol` (unique → INFERRED, ambiguous → dropped + counted, never guessed) |
| `imports` edges | `import` / `from` (absolute + relative) | `import` / `require`, incl. explicit-extension relative imports (`./utils.js`) |
| `extends` edges | class bases | not recorded — the scanner records no bases (honest gap) |
| TS `interface`/`type` | n/a | kind `type`, no members, no `calls` edges (honest gap) |
| JSX markup | n/a | ignored (honest gap) |
| Refresh | stat-based freshness (`refresh_if_stale`) + rebuild; impact re-derived | same |
| Impact analysis | `impact_analysis` / `affected` span files via `calls` + `imports` | same |

- "Semantic" search over the graph is BM25 + PageRank over symbol text (`code_graph_queries.find_code`); the graph stores no definition bodies (only `body_hash`), so there is no embedding-based semantic search over code.
- Change-aware test selection (stabilisation batch 11, D-STAB11-2): `scripts/select-affected-tests.py` maps changed files to affected tests over the same graph — changed test → itself; every symbol defined in a changed Python file through `impact_analysis` (test callers selected, ambiguous/unresolvable symbols reported, never guessed); test files importing the changed file; JS modules by rule to the e2e files whose text references them (JS does not cross the Python/JS call boundary — proven by probe); CSS/docs/scripts by a documented rule table; anything else is listed unmapped. Output is deterministic (sorted tests, `--json` with per-test reasons); `--graph` loads/saves a graph JSON validated with `check_freshness` (a full-tree build takes ~8 s since OPT-1, Phase 2B — vendored/minified files are no longer indexed and the build runs off the event loop; it was ~3 minutes before that, dominated by the vendored `mermaid.min.js`). The selector supplements, never replaces, full-suite verification per batch.
- Context gathering before edits (SG-0260): `ToolExecutor.execute_planned` gathers context for every mutating target (`write_file` / `edit_file`) before its group executes — `code_graph_queries.gather_edit_context` (outline ≤ 20 symbols, imports, importer files, caller files ≤ 10, freshness note) — and prefixes it onto the first mutating call's result content plus `result.data["context_gathered"]`. The write still executes (gather, never refuse); a graph failure yields a note and execution proceeds. No synthetic tool result is emitted (an orphan `tool_call_id` would break strict providers).
- Complete-file generation (SG-0246): `response_intelligence/completeness.py` `assess_code_completeness` checks a generated file (parses in its language, no truncation/placeholder marker) and `POST /chats/{id}/messages/{mid}/code-document` returns the additive `completeness` assessment; the file is always saved verbatim (never blocked, never silently fixed) and the UI warns in `.code-document-status`. A `length`-finished chat reply with text gets `generation_details.truncated: true`, surfaced as a "Reply truncated" row in the Inspector.
- File-path links (SG-0249): the shared Markdown renderer (`shared/markdown.js` `linkFilePaths`) wraps workspace-relative paths in prose as `.md-file-link` anchors only when the path is in the known-files registry (populated from a code-included Knowledge graph load or `/code-graph/export`); paths inside code fences/inline code and paths outside the graph index stay plain text. Clicking a link opens Knowledge on the file's first code symbol (`knowledge.js` `openCodeFile`).

### Model Compare & Arena
- `POST /api/compare`: Parallel execution across 2-4 models
- `POST /api/arena/vote`, `GET /api/arena/leaderboard`: Win rate tracking
- `ArenaResult` model
- Blind comparison (SG-0712, 2026-12-05): the Compare tab shuffles the selected models into Model A/B/C/D slots per run; names/providers stay hidden from cards, status, and recipient note until an Arena vote, which reveals the mapping. The vote posts the real model ids from the client-side map. The `data-model` attributes still carry real ids (needed for stream routing + voting) — they are not visible text.
- Ensemble synthesis (SG-0713, 2026-12-05): `POST /api/compare/synthesize` runs one synthesis-model call over the already-streamed replies (no model re-run); a failed synthesis is a 502 envelope, never a stitched fallback (stabilisation batch 7, D-STAB7-3). Attribution lists the contributing models.
- Independent review (SG-0714, 2026-12-05): `POST /api/compare/review` sends a reply to a second model; the verdict is parsed deterministically from the `Verdict: sound|issues|uncertain` first line (unparseable → `uncertain`); reviewer failure is a 502.
- Latency/cost-aware routing (SG-0715/0716, 2026-12-05): `backend/model_routing.py` ranks candidates by capability-match count, then latency (recorded per-model average reply time from `MESSAGE_SENT` analytics events via `GET /routing/performance`), cost (LiteLLM table via `providers/pricing.model_prices`, unknown stays unknown), or context window. `POST /routing/select` excludes candidates whose estimated cost (default 1000 in / 500 out tokens) exceeds the caller's `routingCostCapUsd` per-run cap and refuses when none fit. Named presets (`GET /routing/presets`): coding (tools+reasoning, latency), research (citations+documents, latency), writing (structured_output, cost), learning (largest context, then cost), vision (chat_image_input, latency) and multimodal (chat_image_input+chat_audio_input, latency) (P1 vision cluster, SG-0699). `POST /routing/select` also takes `required_capabilities`, unioned with the preset's needs and validated against the `ModelCapabilities` flag names. Capability needs are a soft score, never a hard filter. The cap governs selection only — there is no server-side enforcement on chat sends. `POST /routing/multimodal` (P1 vision cluster, SG-0695) pre-flights a multimodal message against one model's recorded capabilities (per-part support + routable + missing flags).
- Evaluation tasks (SG-0718, 2026-12-05): `EvalTask`/`EvalResult` models; tasks are created unapproved and only run after an explicit approve (`POST /evals/tasks/{id}/approve`; run refuses 409 otherwise). `backend/eval_scoring.py` scores deterministically (expected-contains + `output_eval` no-repetition + minimal-disclaimers; empty reply scores 0). `GET /evals/results` aggregates per-model pass rate / average score. All endpoints owner-scoped (404 for another user's task). Live-model quality is never claimed from these scores.

### Provider Resilience
- `backend/providers/fallback_chain.py`: `FallbackChain` with circuit breakers + quotas
- `GET /api/providers/status`: Expose breaker states + quota usage

### Automations
- `backend/automations.py`: Scheduler (hourly/daily/weekly/cron)
- `Automation` model, `/api/automations` CRUD
- Briefing action (SG-0724): a `briefing` automation delivers a deterministic monitored-updates digest (open tasks, workflow runs needing attention, new files, new chats since the last run) as a `Briefing: <name>` chat + a `BriefingDelivery` row; a model-written narrative summary would need a live provider and is out of scope
- Proactive suggestions (SG-0733): `backend/suggestions.py` computes `GET /suggestions` read-only from the caller's own state (workflow runs failed/paused/awaiting_input/interrupted, unapproved eval tasks, started-but-unfinished tasks); the Home "Suggested next steps" section renders it with client-side dismissal

### Frontend Module Validation
- `scripts/check_frontend_modules.mjs`: Validates ES module imports/exports via V8
- Run: `node --experimental-vm-modules scripts/check_frontend_modules.mjs`
- Catches bugs that `node --check` misses (e.g. wrong relative import paths)

### Phase 6 — Refine deeper (2026-12-11; complete)

Phase 6 is a refinement pass, not a feature phase: counts stay 729/4/0 and no
route, table, or migration was added (904 routes, 133 tables, 37 Alembic
revisions, 124 frontend modules). Milestone verification (P6-G) reconciled
5,656 passed-equivalent / 0 real failures / 112 skipped; smoke 154/0/1,
tabs 368/0, gates 7, frontend 124/124, slop 0 FAIL, fresh-DB 30/30.
White-box/black-box verification and click-to-run remain gated.

- **P6-A backend quality:** `api.py` facade name collisions resolved with
  qualified aliases (see §3.4); four dead `import httpx` leftovers removed;
  the ~3,169-finding ruff backlog classified (convention/lazy-import/complexity/
  style — kept deliberately, no mass churn).
- **P6-B accessibility + UX micro-polish:** focus-ring contrast raised above
  the 3:1 non-text minimum in both themes; graph-node/hint-link/tab-close hit
  areas enlarged (26/27/24 px); checkboxes/radios 16 px with `accent-color`;
  dimmed-but-operable text no longer opacity-reduced; automation card controls
  named with their item; auth errors tied to fields (`aria-invalid` +
  `aria-describedby`, focus to first); profile popup is a labelled dialog with
  arrow keys; mode popover arrows/Home/End; Agents/Automations lists announce
  specific loading (`role=status`) and load errors (`role=alert`); the
  high-contrast token set completed (black page ground); Theme Studio warns on
  the accent-vs-ground pair too. Physical screen-reader validation remains
  not possible in this environment (unchanged).
- **P6-C stress/edge resilience (error contracts):** memory-recall ladder
  term-prefilters its pool, so exact-term memories stay findable past 10k rows
  when the semantic rung serves nothing (owner filter applies to both fetches);
  malformed provider streams fail honestly — final SSE frame flushed at EOF,
  4 MiB/frame cap, mistyped Anthropic/Ollama/NVIDIA frames raise a named
  `RuntimeError` instead of leaking `KeyError`/`JSONDecodeError`; a corrupt
  (non-dict) settings blob reads as LAN-off (fail-closed) instead of 500ing
  device-token checks; upload storage failure (disk full / not writable) is an
  honest **507** naming storage, with no partial file or row left behind.
  Known limits recorded, not hidden: projects list is unbounded by contract
  (2,000 rows ≈ 569 KB), a 20,000-message chat page read is ~700–800 ms warm.
- **P6-D performance margins:** launcher `pandas` import is Windows-only
  (see §13.4); `tiktoken` is deferred to first token count in
  `context_manager.py` (first chat turn pays ~0.05 s once; a fresh
  `import backend.main` loads no tiktoken). Idle RSS and first-load wire
  re-measured with no change needed; long cache headers for unversioned
  vendor/font filenames were rejected (stale-code risk on upgrade).
- **P6-E documentation accuracy:** this audit — naming drift fixed to Sangam
  in current-facing docs and the `APP_NAME` code default (P6-F,
  still configurable), stale counts corrected against
  `scripts/count_docs_numbers.py`, §3.4 completed to all 88 route modules,
  §13.3 regenerated at 133 tables, historical logs left historical.
- **P6-F naming + P6-G milestone:** `APP_NAME` default aligned to Sangam;
  profile dialog completed with `aria-modal`; reconciled verification as
  above, with split-run artifacts proven standalone and no single green
  full run claimed.

### Phase 7 — Full extraction of the big ones (2026-12-12; P7-1…P7-18 + P7-11b + P7-UI-1/2 landed, P7-19 surfaces verified)

Goal (Abhishek): **install only Sangam, use everything** — no other software
needed for any feature. Target set (ideas only unless licence allows adapt,
credits in `THIRD_PARTY_NOTICES.md` + ADAPTED_CODE_REGISTER.md, no
names/branding in product): open-webui, odysseus, OmniRoute (MIT),
locally-uncensored, LibreChat (MIT), AnythingLLM, Dify, ComfyUI (scoped:
graph-authoring UX only), plus big chat products (ChatGPT/Codex/Claude/
Gemini/Grok/Copilot) as feature research. Same-feature variants were
compared and the best picked or combined. Single-person shape throughout;
team/multi-user deprioritised (owner-scoping stays as security).
Counts stay **729/4/0**; local only, no push. Current shape measured
2026-12-16 at verification + Q1–Q3 refinement close (base `eff22c31`; latest
full-suite milestone Phase 30 close: suite 7,654 passed-equivalent / 0 genuine / 112 skipped of 7,766 collected,
full reconciliation in 24 sections round-robin, no single green full run
claimed; verification final regression smoke 155 PASS, tabs 406 PASS, coverage
86.39% union — see §12.1; Phase 29 close was suite 7,582 passed-equivalent of
7,694, Phase 28 close was suite
7,481 passed of 7,593, Phase 27 close was suite
7,409 passed-equivalent of 7,521, Phase 26 close was suite
7,326 passed-equivalent of 7,438, Phase 25 close was suite
7,202 passed-equivalent of 7,314, Phase 24 close was suite
7,182 passed-equivalent of 7,294, Phase 23 close was suite
7,101 passed-equivalent of 7,213, Phase 22 close was suite
7,027 passed-equivalent of 7,139, Phase 21 close was suite
6,944 passed-equivalent of 7,056, Phase 20 close was suite
6,882 passed-equivalent of 6,994, Phase 19 close was suite
6,852 passed-equivalent of 6,964, Phase 18 close was suite
6,794 passed-equivalent of 6,906, Phase 17 close was suite 6,728
passed-equivalent of 6,840, Phase 16 close was suite 6,642
passed-equivalent of 6,754, Phase 15 close 6,601 of 6,713,
Phase 14 close 6,533 of 6,645, Phase 13 close 6,478 of 6,590)
(`scripts/count_docs_numbers.py` + live-route walk; Phase 9 close was
1294 routes / 109 modules / 397 test files / 151 JS / 28 tabs / Create 9):
**1,329 `/api` routes** (§13.2 rows, … → 1289 → 1294 → 1300 (P10-SHEET +1,
P10-AGENT +2, P10-AUTO +1, P10-DESIGN posters +2) → 1302
(P13-CAPABILITY +2: research-job delete, draft duplicate) → 1303
(P14-CAPABILITY +1: artifact duplicate/save-as-new) → 1305
(P15-OFFICE +2: document change review/apply) → 1306
(P16-LEFTOVERS +1: owner-only media delete) → 1307
(P16-CAPABILITY +1: local media-edit capabilities) → 1308
(P17-PLAN +1: inline plan annotation decide) → 1309
(P17-EXTRACT +1: structured web page read) → 1317
(P17-CAPABILITY +8: everyday PDF/format/password/split/habits) → 1318
(P18-PLAN +1: research plan annotation decide) → 1323
(P18-EVERYDAY +5: everyday money/dates/text/colour/image) → 1324
(P19-PLAN +1: chat Agent Plan first decide) → 1327
(P19-EVERYDAY +3: life import, quick-notes export/import) → 1329
(P29-REF +2: design-guide import-markdown + token export), 0 stale;
`/v1/*` gateway and `/mcp/*` sit outside `/api` by design), **111 route
modules**, **184 tables**, **68 Alembic revisions** (single head
`p32auto1a2b3`), **608 test files** (602 top-level), **156 frontend JS
modules**, 29 feature tabs, Work 11 sections, Create 10 sub-views,
Knowledge 12, Library 5, Settings 12 categories × 33 custom sections,
168 schema settings, 49 Theme Studio tokens, 65 agent tools (P17 extract_web_page +
everyday_tool), 46 automation step types (47-entry catalogue, P17
web_extract), 20 artwork images / 68 variants, 179 named subset icons,
46 indexed skills, lazy routes 102 modules / 1,281 routes (37 eager shared, 0 eager public),
first-load text wire 449,895 B gzipped at Phase 39 close
(budget <455,000 B, 5,105 B headroom; pinned by `tests/test_p12_perf.py`,
`tests/test_p14_perf.py` and `tests/test_p26_perf_stress.py`).
After the Phase 39 late defect fixes (same evening): **610 test
files** (604 top-level), **169 schema settings** (`backgroundScope`),
first-load 453,796 B gz (1,204 B headroom) — Auto routing falls
back to a working/local model for virtual selections, the model
box is one plain line per row, secondary composer controls live
behind More, background artwork can show everywhere, phone
touch/form floors are 44px/16px with conditional static
revalidation (ETag/304, `X-Sangam-If-None-Match` through the
service worker), and the desktop-app end-stage requirement is
recorded in `docs/planning/DESKTOP_APP_REQUIREMENT.md` (gate
stands, not started).
Phase 40 complete (2026-12-17; office/extract/auto/UI33/creative/
perf/docs, seam `ae10675a`, milestone `d622a842`, night testing
`93600248`, live local model `faa48faf`): **618 test
files** (612 top-level; 616 (610) at the seam), **170 schema settings** (`inspectorWidth`),
first-load 452,364 B gz (2,636 B headroom; P40-PERF chart lazy-load
reclaimed ~3.1 KB, P40-UI33 eager settings/CSS added back ~0.6 KB),
OpenAPI paths unchanged at 2,334 (P40-AUTO `idempotency_key`
schema fields re-based the hash pin). Milestone 8,429
passed-equivalent / 0 genuine / 112 skipped of 8,568, tabs 406 +
smoke 155. Counts 729/4/0; Phase 39–40 local only (Phase 38 pushed
`5152b7be` and pulled).
Phase 41 complete (2026-12-17; office/extract/auto/UI34/creative/
perf/docs, seam `fdb80b59`, milestone fixes `b184e55a`): **624 test
files** (618 top-level), **171 schema settings** (`messageSpacing`),
first-load 452,594 B gz (2,406 B headroom), OpenAPI paths unchanged
at 2,334 (P41-AUTO `idempotency_key` fields re-based the hash pin).
Milestone 8,501 passed-equivalent / 0 genuine / 112 skipped of
8,640, tabs 406 + smoke 155. Counts 729/4/0; Phase 39–41 local
only (Phase 38 pushed `5152b7be` and pulled).
Phase 42 complete (2026-12-17; office/extract/auto/UI35/creative/
perf/docs, seam `cd235825`, milestone fix `22abf64b`): **630 test
files** (624 top-level), **172 schema settings** (`codeLinesWrap`),
first-load 452,886 B gz (2,114 B headroom), OpenAPI paths unchanged
at 2,334 (P42-AUTO `idempotency_key` fields re-based the hash pin;
P42-PERF cached OpenAPI bytes byte-identical alone).
Milestone 8,563 passed-equivalent / 0 genuine / 112 skipped of
8,700, tabs 406 + smoke 155. Counts 729/4/0; Phase 39–42 local
only (Phase 38 pushed `5152b7be` and pulled).
Phase 43 complete (2026-12-17; office/extract/auto/UI36/creative/
perf/docs, seams `1d729069`/`80f1f34d`/`d429dcab`): **636 test
files** (630 top-level), **173 schema settings**
(`analyticsDefaultRange`), **157 frontend JS**, first-load
440,908 B gz (14,092 B headroom), OpenAPI paths unchanged
at 2,334 (P43-AUTO `idempotency_key` fields re-based the hash
pin; cached 2,331,709 B).
Milestone 8,576 passed-equivalent / 0 genuine / 112 skipped of
8,713, tabs 406 + smoke 155. Counts 729/4/0; Phase 39–43 local
only (Phase 38 pushed `5152b7be` and pulled).
Phase 44 complete (2026-12-17; office/extract/auto/UI37/creative/
perf/docs, seam `ec7db2e9`): **642 test
files** (636 top-level), **174 schema settings**
(`calendarDefaultView`), **157 frontend JS**, first-load
441,144 B gz (13,856 B headroom), OpenAPI paths unchanged
at 2,334 (P44-AUTO `idempotency_key` fields re-based the hash
pin).
Milestone 8,634 passed-equivalent / 0 genuine / 112 skipped of
8,771, tabs 406 + smoke 155. Counts 729/4/0; Phase 39–44 local
only (Phase 38 pushed `5152b7be` and pulled).
Phase 45 complete (2026-12-17; office/extract/auto/UI38/creative/
perf/docs, seams `eaa56c58`/`1735f1fc`): **648 test files**
(642 top-level), **175 schema settings**
(`filesDefaultSort`), **157 frontend JS**, first-load
441,473 B gz (13,527 B headroom), OpenAPI paths unchanged
at 2,334, lazy 102 modules / 1,281 routes, coverage 86.39%
last measured.
Milestone 8,727 passed-equivalent / 0 genuine / 112 skipped of
8,864, tabs 406 + smoke 155. Counts 729/4/0; Phase 39–45 local
only in this tree (Phase 38 pushed `5152b7be` and pulled;
push till Phase 44 instructed 2026-12-17 and running separately, its result not claimed here).
Phase 46 complete (2026-12-17; chat streaming/Thinking/composer,
office/extract/auto/UI39/creative/perf/docs, Jarvis requirements
REQ-A..REQ-K, seams `7b3274d3`/`174ccb5d`/`2c66f77c`/`799427d6`/
`36ddbe20`): **655 test files** (649 top-level), **176 settings**
(schema, `designPreviewWidth`), **157 frontend JS**, first-load
444,427 B gz (10,573 B headroom under the 455,000 budget), OpenAPI
paths unchanged at 2,334 (P46-AUTO `idempotency_key` fields
re-based the hash pin, served 2,344,061 B), lazy 102 modules /
1,281 routes, 178 icons, coverage 86.39% last measured.
Milestone 8,796 passed-equivalent / 0 genuine / 112 skipped of
8,933, tabs 406 + smoke 155. Counts 729/4/0; Phase 44 pushed
`805c5ee4` and pulled/retested, Phase 45–46 local only; chat not
claimed fixed for the owner until his laptop retest.
Phase 47 complete (2026-12-17; Jarvis core workflow/surface/telling/voice
slices in code, REQ-L, UI40, office 471 functions/everyday/perf, seams
`b2a775fa`/`cc81cfee`/`2a16090f`): **663 test files** (657 top-level),
**177 settings** (schema, `messageActionsVisibility`), **160 frontend JS**,
first-load 448,426 B gz (6,574 B headroom under the 455,000 budget), OpenAPI
paths 2,352 (telling +8 routes, voice +2; served 2,359,608 B), lazy 102
modules / 1,291 routes, 178 icons, 78 tools, 185 tables, Alembic 69
(single head `p47tell1a2b3`), coverage 86.39% last measured.
Milestone 8,900 passed-equivalent / 0 genuine / 112 skipped of
9,037, tabs 406 + smoke 155. Counts 729/4/0; Phase 44 pushed
`805c5ee4` and pulled/retested, Phase 45–47 local only; chat not
claimed fixed for the owner until his laptop retest, workflow/surface/
telling/voice retest pending.
Phase 48 complete (2026-12-17; undo journal/delegation/night/wake-instant/UI41/office 477 functions/perf, seams
`f0ca8d17`/`eb991000`/`c3cd5132`): **671 test files** (665 top-level),
**178 settings** (schema, `homeRecentChats`), **161 frontend JS**,
first-load 450,075 B gz (4,925 B headroom under the 455,000 budget), OpenAPI
paths 2,372 (undo +3, night +7, voice +2; served 2,378,564 B), lazy 102
modules / 1,303 routes, 178 icons, 86 tools, 188 tables, Alembic 71
(single head `p48night1a2b3`), coverage 86.39% last measured.
Milestone 9,002 passed-equivalent / 0 genuine / 112 skipped of
9,139, tabs 406 + smoke 155. Counts 729/4/0; Phase 44 pushed
`805c5ee4` and pulled/retested, Phase 45–48 local only; owner retest
pending, wake word honestly not shipped.
Phase 49 complete (2026-12-17; undo coverage/night mining+Night work/wake-detector-lab/UI42/office 488 functions/perf/docs, seam
`7b0e9ab4`): **679 test files** (673 top-level),
**179 settings** (schema, `copyMessageFormat`), **162 frontend JS**,
first-load 452,642 B gz (2,358 B headroom under the 455,000 budget), OpenAPI
paths 2,374 (night suggestions +1 eager route; served 2,380,618 B), lazy 102
modules / 1,303 routes, 178 icons, 86 tools, 188 tables, Alembic 71
(single head `p48night1a2b3`), coverage 86.39% last measured.
Milestone 9,078 passed-equivalent / 0 genuine / 112 skipped of
9,215, tabs 406 + smoke 155. Counts 729/4/0; Phase 44 pushed
`805c5ee4` and pulled/retested, Phase 45–49 local only; owner retest
pending, wake word honestly not shipped.
Phase 51 complete (2026-12-17; Jarvis automation/extensions tools 90→94/UI44 chat parity+quoteStyle 181 settings/office 502 functions/perf-mobile first-load 426,415 B gz, JS 162→186/extract-RAG/auto-agent exactly-once/docs; then stop-phases fix-and-perfect: owner Phase 50 laptop photo fixes first (local-model 47 s "hi": warm on select + keep-alive 30m + stable tiny context + plain-chat tool-loop skip + tool-description embedding cache + trivial-turn extraction skip/cap — measured qwen2.5:0.5b raw cold TTFT 4.68 s, warm 0.09 s; Sangam warm "hi" TTFT 0.11–0.48 s, select-warm 1.17 s, cold 15.7 s incl. first-chat warm-up overlap, not claimed fixed for the owner until his retest; composer More compact grouped menu with counters in a quiet meta line, on-screen clamp, closes on send/outside/Escape; stale "Why did the last reply fail?" hidden during a live reply; plain elapsed progress with fallback offer; calm single-opacity Thinking pulse)): **693 test files** (687 top-level), **181 settings**, **186 frontend JS**, first-load 426,415 B gz (28,585 B headroom under the 455,000 budget), OpenAPI paths 2,374 (served 2,384,876 B), lazy 102 modules / 1,303 routes, 178 icons, 94 tools, 188 tables, Alembic 71 (single head `p48night1a2b3`), coverage 86.39% last measured. Milestone 9,219 passed-equivalent / 0 genuine / 112 skipped of 9,356 collected (24 round-robin sections over 687 top-level files + integration 42/42 reconciled: raw 9,202 passed / 38 failed / 112 skipped — 25 known virtual-adapter LAN environment failures, 2 vision disk-full environment failures, 11 shape/genuine seam failures fixed and delta-verified; +4 fix tests after the milestone, affected files re-run; no single green full run claimed), tabs 406 + smoke 155. Counts 729/4/0; Phase 44 pushed `805c5ee4` and pulled/retested, Phase 45–51 local only; owner retest pending, wake word honestly not shipped.
Phase 50 complete (2026-12-17; Jarvis night/telling tools 86→90/UI43 chat parity+messageActionLabels 180 settings/office GROUPBY-PIVOTBY 492 functions/perf conditional chat detail+exactly-once siblings/extract-search depth/workflow playground budget+exactly-once/docs): **686 test files** (680 top-level),
**180 settings**, **162 frontend JS**,
first-load 454,510 B gz (490 B headroom under the 455,000 budget), OpenAPI
paths 2,374 (served 2,382,867 B), lazy 102
modules / 1,303 routes, 178 icons, 90 tools, 188 tables, Alembic 71
(single head `p48night1a2b3`), coverage 86.39% last measured.
Milestone 9,150 passed-equivalent / 0 genuine / 112 skipped of
9,287, tabs 406 + smoke 155. Counts 729/4/0; Phase 44 pushed
`805c5ee4` and pulled/retested, Phase 45–50 local only; owner retest
pending, wake word honestly not shipped. (Historical
P7-19 part B
surfaces verified: smoke 154/0/1, tabs 368/0, slop 0 FAIL/1 WARN,
frontend 146/146, fresh-DB 30/30, isolated gates/Alembic/drift/
preferences/ledgers 47 passed. No Phase 7 full-suite total is claimed
here (part A separate). Remaining ~116 WEAKER/LACKS checklist rows +
deferred items were closed in Phase 8 (CalDAV, OTEL/MCP Apps shapes,
prompt/skill proposals landed; egress beyond chat remains catalogued, not
recorded). Phase 8 (2026-12-12, complete) closed all 2,136 analysed rows
(808 built · 777 already perfect · 504 closed with recorded reason · 0
remaining; 27 flagged for the owner, 20 blocked) and did the inside-tabs UI
perfection pass. Phase 9 "Refine more" is complete (UI/STRESS/BACKEND/PERF/FUNC/DOCS +
I18N/WELCOME/FLOW/EXIST/AUTO/AGENT-LIVE/FIX; milestone at `a9d5d81c`
6,073 passed-equivalent, delta-verified at close: smoke 155, tabs 406,
fresh-DB 31/31, sweep 52/52+8/8). Welcome-first chalk Krishna artwork,
paper theme, empty-scene backgrounds default / devotional secondary,
all 22 scheduled languages (12 + English full core catalogue, 10 core packs; further i18n held by owner),
n8n-class automation builder (ideas only), agent-does-everything-live
(48 tools, any model), non-AI completeness. No packaging — Sangam runs
from code. Phase 10 P10-AGENT deepens agent-live to **62 tools**: every
artifact type (sheet/slides/chart/react/figure included), read/update/
delete existing work, automation on/off, projects/goals/tasks; deletes
and automation on/off join publish/spend behind the chat approval gate
(email still has no send tool); weaker-model repair (malformed
directives/arguments repaired syntactically, one bounded repair round
on the structured fallback, validation errors teach the retry);
id-taking tools are offered with their list companion; every mutating
tool carries a server undo descriptor (delete / restore / honest
cannot-undo, `tools/undo.py`) and long runs show elapsed progress.
White-box/black-box verification and push remain gated on the owner's
explicit instruction.
Phase 10 P10-AUTO (automation builder depth, branch `p10-auto`):
44 engine step types (+10: data_transform, date_time, file_list/
file_append, calendar_list, note_search, email_list, email_draft
draft-never-send, task_create/task_list — all owner-scoped),
per-step retry with exponential backoff (attempt errors + delays in
history), continue-on-error and error-branch wires
(`on: "error"|"success"`), run-history step inspection
(input/output/attempts/duration) + re-run-from-step, 16-template
plain-language gallery (category + needs-AI flag; templates and
imports start paused/manual), bundle export scrubbing literal
credentials + plain-JSON import. n8n mechanisms ideas only (A122).
Counts stay **729/4/0**; local only, no push. (Historical, measured at
the Phase 7 consolidation, base `6ede22c9`: **1082 `/api` routes**,
**158 tables**, **50 Alembic revisions** (single head `p717a1b2c3d4`),
**362 test files**, **137 frontend JS modules**, Library 5, Settings
12 categories × 29 custom sections — superseded by the Phase 10 Wave 1
shape above.) P7-18 (new
ideas: Proof/Egress ledgers, calibrated abstention extension,
self-improvement loop) landed at `4120a6a0`. P7-19 milestone suite
(part A, reconciled 16 isolated sections, 362 files exactly once):
5,768 passed / 68 failed / 112 skipped as-run; 2 failures proven
split-run artifacts standalone, the other 66 genuine (tool-selection
leak, privacy wiring, design/docs drift, stale pins) fixed and every
affected file re-run green — 5,836 passed-equivalent / 0 failed /
112 skipped effective (file-level re-runs, not a fresh full run;
evidence `~/workspace/sangam-phase7/evidence/P7-19-suite.md`).
White-box/black-box, click-to-run and push remain gated.

New subsystems, by batch (landed hashes on `integration/full-program`;
per-batch evidence `~/workspace/sangam-phase7/evidence/P7-*.md`):

- **P7-1 `7375b7f3` foreign chat import + temporary chat + message queue:**
  ChatGPT/Claude/Gemini export parsers (visible branch only, skipped parts
  counted), preview-before-import, no-save temporary stream, queue during
  streaming.
- **P7-2 `aeb8cf87` security foundation:** scoped personal API tokens
  (hashed, revocable) + stdlib TOTP 2FA with recovery codes
  (`account_security.py`, 3 tables) — prerequisite for LAN/API exposure.
- **P7-2b `abe37d9b` mobile QR pairing:** same-origin frontend serving,
  LanGate, request-bound host approval, cookie device token; phone on the
  same LAN pairs by QR (`POST /api/devices/pairing/request`, public).
- **P7-3 `db4b06cd` budgets + usage ledger:** soft/hard daily+monthly caps
  enforced on sends, worst-case preflight, all-modality `usage_ledger`
  with p95/cache/savings analytics + CSV (`budgets.py`).
- **P7-4 `924d8f7c` ONE SANGAM KEY:** inbound OpenAI-compatible `/v1`
  gateway (`/v1/models`, `/v1/chat/completions`, `/v1/embeddings`) over
  Sangam models/agents/combos/aliases, PAT-auth, budget-checked; user adds
  provider/local keys once inside Sangam and uses one Sangam key + base
  URL everywhere (`gateway_v1_routes.py`; `GET /api/gateway/info`,
  `PUT /api/gateway/aliases`).
- **P7-5 `a72b937a` routing resilience:** multi-key pool per provider
  (priority + LRU rotation), per-connection cooldown, per-model lockout,
  terminal states with manual re-enable.
- **P7-6 `b39d996b` auto models + quota telemetry:** selectable
  `auto/cheap|fast|coding|thrifty`, combo strategies, model aliases,
  routing decision shown, live provider quota (honest "unknown").
- **P7-7 `d3f84cce` context efficiency:** lossless-only compression
  (dedup, tabular JSON, command-aware truncation + raw-retrieve marker),
  opt-in and fidelity-measured; exact-match response cache, prompt-cache
  affinity, context-relay handoff on fallback. Lossy engines skipped.
- **P7-8 `5c11634d` calendar core:** events/recurrence (DST-correct,
  exdates), reminders, iCal import/subscribe/export, model tools
  (`calendar_events.py`, stdlib only). CalDAV deferred.
- **P7-9 `98cd3559` email:** IMAP inbox, triage, reply drafts, explicit
  confirmed send — never auto-sends (`email_inbox.py`, stdlib only,
  encrypted app passwords, SSRF-validated hosts).
- **P7-10 `0e73a841` programmable automations:** check-first actions
  (URL/file/internal), model only on change, persisted state, expiry,
  weekday/weekend schedules, run history with state diffs.
- **P7-11 `2de4a3b6` artifact KV + notes:** scoped artifact key-value
  storage + JS bridge (atomic batch, caps), attach-note-to-chat, note
  AI-rewrite, prompt `{{variables}}` rendering.
- **P7-12 `f5a77f65` programmatic tools:** sandboxed Python calling
  approved tools (AST allowlist, isolated process, rlimits) + OpenAPI
  tool-server import (spec → approved operations).
- **P7-13 `4dc69177` chat depth:** background turns (detached, steer,
  cancel, queue), conversation fork tree, context meter, manual
  compaction, follow-up suggestions, deferred tool search. OTEL/Langfuse
  export and MCP Apps shape deferred honestly.
- **P7-14 `e7371835` personal distribution:** published pages and embed
  widgets (token-gated public routes, revocation kills the link),
  export/import packages, annotation → dataset → approved eval loop.
  Publish-as-API is the P7-4 gateway (agent-as-model).
- **P7-15 `e496c958` graph canvas:** port-drag connect, typed config
  forms, subgraphs, templates gallery, playground step, rerun-plan
  preview over the existing workflow engine; user-run graph-server lane
  (no bundled engine, no model zoo).
- **P7-16 `6ede22c9` local engines:** 10-engine detection (fingerprint-
  verified, never guessed), model linking, fit marks, HF quant
  inspect → confirm → fit-checked download, llama.cpp serve lifecycle
  for a binary already present. No bundled/installed engines.
- **P7-17 `bceac74e` polish cluster:** topic-push/notify ingress,
  OpenSearch description + focus search presets, conversational group
  chat (speaking order, per-speaker redo), multi-speaker podcast studio.
- **P7-11b `034e1d0c` Open WebUI depth:** 64 new preference keys (110
  total, `preferences.py` + `preferences_routes.py`), composer triggers,
  ghost completion, system-model title/tags, profile/password, retrieval
  tuning. Checklist 209 rows; ~116 WEAKER/LACKS remain (next queue).
- **P7-18 `4120a6a0` ledgers + abstention:** Proof Ledger, Egress Ledger
  (chat turns recorded; other paths catalogued in Privacy), calibrated
  abstention gates (RAG + memory-write), self-improvement threshold
  proposals (`ledger_routes.py`, Alembic `p718a1b2c3d4`).
- **P7-UI-1 `4ff9e8cc` + P7-UI-2 `73c9ec51` inside-tabs UI:** panel
  hierarchy composition system, prose cut, density wired, Knowledge
  landing/grouping (12 → 6 + More), Create de-nested, Settings
  decomposed, card catalogues. UI inside tabs was the named weakness;
  tab structure itself unchanged.
- Merge fixes between batches: `eb35fad9`, `cc1096c0` (Alembic chain
  linearised P7-1>5>2>10>8>3>9), `59a7afa9`, `577ab79c` (LanGate static
  passthrough for `/v1`).

Explicit skips honoured: SSO/RBAC empire, Postgres/Redis scaling,
subscription-as-API/stealth/proxies, lossy compression, bundled engines,
diffusion model zoo, marketplace hosting. Deferred honestly per batch
evidence (CalDAV, OTEL export, OpenSearch suggestions, quick-notes/
activity-feed/GitHub-KB-sync follow-ups, podcast music beds).

### Spreadsheet grid + formulas (Phase 10 P10-SHEET)

A `sheet` artifact's content is a JSON workbook (`{"sangam_sheet": 1,
"sheets": [{name, cells: {A1: {v, fmt}}, col_widths, rows, cols}]}`) or
legacy Phase 9 CSV text, which opens as a one-sheet workbook and is
upgraded on first edit. Persistence, versions, drafts and owner scoping
are the existing artifact flow — no new table. `backend/spreadsheet.py`
owns the model, a hand-written tokenizer/parser/evaluator (arithmetic,
comparisons, concatenation, cell/range/cross-sheet refs, SUM/AVERAGE/
MIN/MAX/COUNT/COUNTA/IF/IFERROR/AND/OR/NOT/ROUND/ABS/SQRT/POWER/MOD/
INT/LEN/UPPER/LOWER/TRIM/CONCAT/LEFT/RIGHT/MID/DATE/YEAR/MONTH/DAY/
TODAY, plus P30-OFFICE daily-driver families — COUNTIF/COUNTIFS/
SUMIF/SUMIFS/AVERAGEIF/AVERAGEIFS/MAXIFS/MINIFS, VLOOKUP/HLOOKUP/
INDEX/MATCH/XLOOKUP/IFNA/ISNA, MEDIAN/LARGE/SMALL/COUNTBLANK/
SUMPRODUCT, TEXTJOIN/SUBSTITUTE/REPT/EXACT/PROPER/VALUE, EDATE/
EOMONTH/WEEKDAY/DATEVALUE — with Excel semantics for ROUND halves,
SEARCH/criteria wildcards and DATE/TIME overflow, and `_xlfn.`/
`COM.MICROSOFT.` file spellings written and read; errors are values
— `#DIV/0!`, `#VALUE!`, `#REF!`, `#NAME?`, `#N/A`, `#NUM!`,
`#CIRC!` — and arbitrary code is never evaluated), number/currency (₹,
Indian digit grouping)/percent/date formatting, structural edits with
reference shifting (insert/delete row/column, fill with relative-ref
adjustment), and CSV/XLSX import+export (XLSX keeps real formulas,
formats, widths and every sheet via openpyxl; CSV writes computed
values, formula-injection-guarded). The browser grid
(`frontend/js/features/create/spreadsheet.js` + `spreadsheet_core.js`,
a mirror of the Python engine kept in agreement by a shared test) is
the sheet editor in Create › Documents: keyboard navigation, in-cell
and formula-bar editing, copy/paste (internal copies adjust relative
refs), fill handle + Ctrl+D/Ctrl+R, row/column insert/delete, column
width drag, formats, multiple sheets with rename, undo, selection
sum/average, and CSV/Excel import via `POST /api/artifacts/import-sheet`
(owner-scoped, 5 MB cap). Document export of a workbook never emits
raw JSON: XLSX/CSV go through the spreadsheet module, other formats
render computed values. Works fully with no AI provider. Counts stay
729/4/0. P33-OFFICE makes defined names authorable (Named ranges
panel; `defined_name_from_spec`/`upsert_defined_name`/
`delete_defined_name` mirrored in the JS core), lets a list
validation rule take `source: "name"` and a chart take `"name"`
(+ `"sheet"` source sheet), both resolved live with the stored
range as fallback, and evaluates bounded `LAMBDA`/`ISOMITTED`
(depth 64, 200k calls, `#CALC!` past the caps) in both engines.
P35-OFFICE writes Excel's `_xlpm.` LET/LAMBDA variable spelling
on XLSX export (scope-aware in `_xlsx_formula`, rule formulas
included; ODS keeps LibreOffice's bare spelling), round-trips
hidden cell names through ODS (`range-usable-as="hidden"`;
hidden formula names are named in the export note), separates
dotted workbook names from sheet-local names in ODS validation/
chart sources against the workbook's real sheets/names, and
re-links a chart to a named heading table when a literal series
title (XLSX `title.v`, ODS `loext:label-string`) matches the
heading words — no match, no guess. P23-OFFICE adds optional cell `link` (http/https/mailto
(depth 64, 200k calls, `#CALC!` past the caps) in both engines. P34-OFFICE adds the LAMBDA helpers MAP/REDUCE/SCAN/BYROW/BYCOL/MAKEARRAY in both engines (bounded, honest errors; LibreOffice cannot calculate them, so ODS export says so and preserves the spelling) and re-links a name-fed chart to its named range on XLSX/ODS import when exactly one name points at the exported cells (never guessing between two names). P23-OFFICE adds optional cell `link` (http/https/mailto
only) and `note` plus sheet `hidden` to the workbook JSON, carried
through XLSX/ODS import+export in both engines; leading-zero codes
stay text while aggregates still read them as numbers. Phase 11
P11-OFFICE extends the sheet model with
`freeze_rows`/`freeze_cols` and `charts` (see the Phase 11 wave-1
bullet below). P10-STRESS abuse bounds: computed strings/integers and cell
text are capped (power-tower and concat-doubling formulas are
`#VALUE!`, never hangs, in both engines), XLSX imports check declared
uncompressed size before expansion, CSV imports refuse over-cap files
instead of truncating, poster PNG export budgets layer-overlay
pixels, deck/markdown/PPTX/PDF-image exports are size-bounded, and
workflow bundle scrubbing covers credentials inside URLs, header
lines and JSON bodies.

### Phase 10 — existence gaps (2026-12-13; complete)

- **P10-DESIGN canvas/poster design-by-hand:** Create → Poster
  (`features/design/poster-canvas.js`) — poster/social/print sizes +
  custom, text/shape/image layers (own files or bundled chalk
  artwork; no remote URLs), drag/resize/rotate, layer list + reorder,
  theme-token colours/fonts stored as concrete values, undo/redo,
  starter layouts, save/load as owner-scoped versioned `poster`
  artifacts (design JSON content, validated/canonicalised on
  create/update/regenerate and in the agent `create_artifact` tool),
  standalone SVG + Pillow PNG/JPG (1×/2×/3×) export via
  `backend/poster_design.py` + `posters_routes.py`. No AI needed;
  no new table/migration. Counts stay **729/4/0**; i18n expansion
  still held (new strings follow the feature-UI English house style).
- **Phase 11 (2026-12-13; complete):** wave 1 — P11-ART adds Shiv ji,
  Ganesh ji, Maa Durga, Maa Lakshmi and Vishnu Bhagawan chalk artwork
  to the Devotional secondary set (19 manifest images, 64 responsive
  variants; empty scenes stay the default, artwork stays lazy).
  P11-DESIGN gives poster raster export the real vendored fonts
  (Sora/Inter/JetBrains Mono + serif), wrap/line-spacing controls,
  festival/birthday/sale/minimal starter layouts, 3× + JPG export and
  an agent layout shortcut. P11-OFFICE adds sheet charts
  (bar/line/pie, native Excel charts on XLSX export, best-effort
  import), freeze panes, sort (formula references follow moved cells;
  other-sheet references never move), view-only filter, print view +
  print-ready sheet PDF, budget/marks/inventory templates, slide
  section/quote/comparison/picture-left layouts, Sangam-artwork slide
  insert, a two-slides-per-page PDF handout with speaker notes, and
  letter/leave/notice/resume document templates with insert tools and
  print page setup. P11-PALETTE rebuilds the automation step palette
  as grouped (Start/Do/Think (AI)/Decide/Data/Send), collapsible,
  plain-language searchable rows with recently-used, keyboard
  navigation and drag-to-canvas. P11-STRESS-DOCS stress-hardens these
  surfaces (bounded poster overlays/source images, stable sort,
  formula-injection-guarded CSV/Excel text, bounded sparse-sheet
  rectangle exports, honest malformed-XLSX/layout-shortcut errors).
  Wave 2: P11-AUTO-AGENT timeout/partial-failure honesty
  (`succeeded_with_errors`), resume/idempotency, trigger fingerprints,
  wait-until, weaker-model argument repair, approval audit;
  P11-PERF SQLite connection pooling (`SANGAM_DB_POOL=0` kill switch),
  lazy highlight.js, gzip-9 (first-load 462,045 B gz, budget-pinned);
  P11-UI4 modal welcome/login inert shell, artwork focal/clamp,
  plain-first copy. No new routes/tables; counts stay **729/4/0**;
  i18n held; milestone record in RESUME.md.
- **Phase 12 (2026-12-13; complete):** daily-driver depth, no new
  routes/tables/migrations (1,300 `/api` routes, 110 route modules,
  180 tables, Alembic 61, 155 frontend JS, 29 feature tabs).
  P12-OFFICE: opt-in multi-series sheet charts (`"multi": true`,
  max 8 series, gaps never zero, pie/legacy single; grid/print/
  HTML/PDF legends, native XLSX multi-series round-trip), saved
  filter + print area on the sheet (structural-edit follow, print
  hides filtered rows with a note, data exports keep every row,
  XLSX auto-filter/print-area round-trip), document Contents
  (editor outline + HTML `#part-N` anchors). P12-AUTO-AGENT:
  `execute_definition` gains a non-consuming `stop_probe` polled
  every 50 ms mid-step and in retry backoff — pause/cancel interrupt
  promptly, the step stays `pending`/`interrupted` with
  `may_have_applied` on side-effecting node types, resume re-runs
  it; paused/awaiting cancel finalizes in the route; synchronous
  runs commit + checkpoint live and honour their own run id;
  email/chat trigger fingerprints key on newest creation stamp +
  count (fire on new, not delete/read); argument repair renames
  hyphen/camelCase spellings when unambiguous. P12-DESIGN: bundled
  Noto Sans/Serif Devanagari subsets (SIL OFL 1.1, full licence
  beside the files; TTF export + unicode-range-lazy woff2, never
  first-load), per-run mixed-script raster rendering with
  conjunct-safe breaking, snap/alignment guides, place-on-page,
  fit-words-to-box. P12-UI5: roving-tabindex history (one Tab stop,
  36 px rows), `content-visibility` on rows/messages, truthful
  loopback offline banner, honest capped-count chips. P12-PERF:
  Font Awesome subset on first load (182 icons, 23,310 B raw /
  4,245 B gz; `ensureFullFontAwesome()` lazy-loads the full sheet
  when message HTML names an fa-* class; drift-pinned generator
  `scripts/subset_fontawesome.py`), first-load text wire 447,330 B
  gz measured, budget-pinned <455,000 B; BM25 counts query terms
  only (~1.9x, identical scores pinned). P12-STRESS: honest import
  bounds (diagram 1,000 nodes/2M chars/64 MP export, extraction
  2M chars/64 MB zip/64 MP OCR, calendar 2,000-event whole refusal
  + non-iCalendar refusal, settings data-import caps, distribution
  drops reported), deep-nesting JSON guards, backup-manifest path
  safety, streaming long-history data export. P12-CAPABILITY:
  search semantics through existing routes (notes SQL filter before
  cap, calendar `q=` all-time, email syntax parse with 422 on
  malformed dates, files `kind=`), multi-file upload with per-file
  results, quick-notes edit/search/undo, calendar overflow/
  duplicate, email load-more/bulk mark (never auto-sends), human
  coding unsaved/truncated-save guards. Counts stay **729/4/0**;
  i18n held; milestone record in RESUME.md.
- **Phase 13 (2026-12-13; complete):** refine more (1,302 `/api`
  routes, 110 route modules, 180 tables, Alembic 62 head
  `p13perf1a2b3`, 155 frontend JS, 29 feature tabs).
  P13-OFFICE: picked chart columns (`"cols"`, XLSX native series
  round-trip), multi-column saved filter (list shape, P12 dict
  still reads), multiple print areas (`print_area` re-derived as
  first), sheet find & replace (typed values only, formulas never
  rewritten). P13-PERF: covering indexes
  `ix_messages_chat_history` (chat_id, created_at, id) +
  `ix_chats_updated_id`, upgraded in place at startup; chat search
  trigram FTS candidate filter verified by the exact LIKE
  predicate (semantics byte-identical, `SANGAM_CHAT_FTS=0` kill
  switch drops the derived index). P13-AUTO-AGENT: missed schedule
  slots counted into run history (skipped, never burst-run),
  unresolved template refs recorded per step, `workflow`
  sub-workflow step (45 step types / 46-entry catalogue,
  owner-scoped, disabled child stays off, cycles refused, nesting
  cap 3), weaker-model argument repair (wrapper unwrap,
  `"null"`-for-optional, `minItems`). P13-CAPABILITY: files sort,
  research search/delete, email draft copy, calendar next
  occurrence, memory edit with defense scan (routes +2).
  P13-UI6: surface promotion only when no authored primary,
  roving tabindex (calendar grid, Library switches, Settings
  nav), plain connection copy. P13-STRESS: sheet-name hang, MIME
  abuse skipped-and-counted, bounded user regex, bundle/history
  credential scrub, template/loop caps, SSRF/backup/calendar
  edges. Milestone genuine fixes: export same-timestamp tie order
  (created_at, rowid), devqa catalogue `workflow` entry. Counts
  stay **729/4/0**; i18n held; milestone record in RESUME.md.
- **P10-UI round 3 (2026-12-13):** fresh-eyes audit of every surface
  (29 features + 6 destinations + chat/welcome/auth, empty + filled +
  error, desktop + mobile, keyboard). P0: Calendar/Email/pairing base
  styles sat inside a `max-width:760px` block for want of one closing
  brace (since P7-8) — desktop month grid collapsed to a vertical list;
  brace restored, stray close removed, depth pinned by test. Surface
  layer duplicate-title check now also matches the active sub-tab.
  Comfort/overlap fixes (hub header, empty-in-grid, briefing checkbox
  rows, 36px disclosure rows, calendar/slide/forgot-password targets),
  plain names first on Saved outputs + Extensions (exact name kept one
  line deeper), poster/sheet intro de-duplication, poster Open disabled
  when nothing saved, phone poster canvas before open-row. No routes,
  tables or counts change (729/4/0); i18n held; sidebar unchanged.
- **P19-PLAN chat Agent Plan first (2026-12-14):** opt-in `plan_first`
  on `POST /api/agent/run`. The planning call is offered no tools, so
  nothing runs before approval; the run waits on an owner-scoped plan
  gate (`POST /api/agent/plan/decide`, steps validated against the
  recorded proposal, exactly-once, invalid annotations leave the plan
  open). Approved annotations become authoritative direction for the
  existing loop; per-tool approval is unchanged. Unparseable plan /
  model acting first / cut-off reply / reject / review timeout all
  end the run with nothing done. Routes 1,324; counts 729/4/0.

P19-OFFICE: file extraction (`backend/document.py`) preserves office
structure on import — DOCX body order with Markdown table rows,
headers/footers/footnotes; PPTX tables/charts/groups/speaker notes;
CSV/TSV delimiter and encoding sniffing with values as written;
XLSX unpadded rows; aligned PDF tables reconstructed as Markdown.
Caps stay bounded and truncation is stated in the extracted text.

P35-UI28 (2026-12-16, UI round 28, canvas editors): poster canvas,
slide editor and diagrams unseen-state honesty — snapshot-exact
saves (edits during a save stay unsaved), one file operation at a
time with siblings disabled, re-ask/keep-words when the page
changes during open/import, slide layout changes keep every block,
table edits never silently truncate and Escape cancels, diagram
source download no longer marks the diagram saved, stale preview
export blocked, dead-end loads retry in place, backend caps
(100 layers / 200 slides / 100 blocks) refused early in plain
words, focus restored across canvas re-renders. No routes, tables
or counts change (729/4/0); all three modules lazy, first-load
unchanged (measured 448,751 B gz < 455,000; the recorded
448,154 B seam was resolved by P35-DOCS — 448,751 B is the
Phase 34/35-close value). Record:
`docs/planning/phase35/P35-UI28.md`.

P36-OFFICE (2026-12-16, everyday formulas): 70 functions
that read `#NAME?` now evaluate identically in
`backend/spreadsheet.py` (`_everyday_call`) and the JS
core (`everydayCall`) — rounding variants, PRODUCT/SUMSQ,
sample/population spread statistics, trig/log/exp,
GCD/LCM/FACT/COMBIN/PERMUT, XOR and the IS/TYPE/N/T info
family, CHAR/CODE/CLEAN, TEXTBEFORE/TEXTAFTER, clock
parts, DATEDIF/DAYS/NETWORKDAYS/WORKDAY/WEEKNUM/
ISOWEEKNUM, XMATCH/LOOKUP, and CHOOSECOLS/CHOOSEROWS/
WRAPROWS/WRAPCOLS spilling like the P31 array family.
Newer names ride Excel's `_xlfn.` spelling in XLSX and
ODS (LibreOffice-verified: XOR/ISOWEEKNUM/DAYS then
calculate there, the XMATCH family is preserved and
named in the ODS export note); CEILING/FLOOR ride ODS
`COM.MICROSOFT.*`. A pre-existing defined name or LET
variable with one of these spellings (Fact the LAMBDA)
keeps its meaning and wins at call time. No routes,
tables or counts change (729/4/0). Record:
`docs/planning/phase36/P36-OFFICE.md`.
P37-OFFICE (2026-12-16, recorded leftovers): dotted
spellings (STDEV.S … CEILING.MATH, NETWORKDAYS/
WORKDAY.INTL), YEARFRAC all bases, TEXTSPLIT and
REGEXTEST/REGEXEXTRACT/REGEXREPLACE evaluate in both
engines; REGEX runs on a bounded Pike-VM written in
Python and JS (never native backtracking regex — a
user pattern cannot hang the grid; caps refuse
#VALUE!). RAND/RANDBETWEEN are volatile: fresh per
recalculation, stable within one pass. XLSX `_xlfn.`
and ODS `COM.MICROSOFT.*` spellings LibreOffice-
verified both ways. No routes, tables or counts change
(729/4/0). Record: `docs/planning/phase37/P37-OFFICE.md`.
P36-UI29 (2026-12-16, UI round 29, Create tools): Design studio,
Writing studio and Data analysis unseen-state honesty —
confirm-before-overwrite with dialog-edit recheck, stale guide
export blocked and earlier-words labelling, fire-once submits
with focus restore, polish suggestions cleared when the draft
changes and accept keeping newer words, data Run blocked until
reload after a CSV edit, Run/Load disabled for the whole run,
large-run confirmation tied to the exact operations, bounded
poll retry in place, per-run insert state across poll
re-renders. No routes, tables or counts change (729/4/0); all
three modules lazy, first-load unchanged (walk 448,422 B gz at
base and branch omitted manifest.json 329 B; reconciled at
Phase 36 close — recorded 448,751 B stands, < 455,000). Record:
`docs/planning/phase36/P36-UI29.md`.
P36-DOCS (2026-12-16, docs accuracy vs Phase 35-close tree):
shape re-measured and confirmed (1,329 `/api` routes, 111 route
modules, 184 tables, Alembic 68, 155 frontend JS, 578 test
files (572 top-level), 29 tabs, 65 tools, 46 step types, 135
settings, 179 icons, 46 skills, lazy 100/1,267 (51 eager
shared, 0 eager public), first-load 448,751 B gz unchanged,
counts 729/4/0, reference inventory 95, credits A1–A130, 1,544
commits at base `684d0db5`). Stale current claims fixed:
DESIGN.md round ranges now include UI28, §15 heading/TOC name
Phase 35, §12.1 prior records are Phase 34/33/32 superseded by
Phase 35, the P35-UI28 first-load seam reads resolved, notices
§5 rows are in phase order, docs/DESIGN and credits re-verified.
No code, routes, tables or counts change. Record:
`docs/planning/phase36/P36-DOCS.md`.

Phase 36 close (2026-12-16): lazy routes 102 modules / 1,281
routes (37 eager shared, 0 eager public; media+media_jobs
slice 12, OpenAPI byte-identical), shape 1,329 routes / 111
modules / 184 tables / Alembic 68 / 584 test files (578
top-level) / first-load 448,751 B gz; milestone 8,112
passed-equivalent / 0 genuine / 112 skipped of 8,249, tabs
406 + smoke 155. Counts 729/4/0. See RESUME Phase 36
COMPLETE section.

P37-CREATIVE-EVERYDAY (2026-12-16, branch `p37-creative`):
eight no-AI everyday tools on existing surfaces (tiffin
bill, coffee brew, resin mix, drip irrigation, library
fine, excess baggage, barcode check, cron explainer); no
new route/tool/table; 585 test files (579 top-level) in
this worktree; first-load 448,751 B gz unchanged. Counts
729/4/0. Record: `docs/planning/phase37/P37-CREATIVE-EVERYDAY.md`.

P38-CREATIVE-EVERYDAY (2026-12-16, branch `p38-creative`):
eight no-AI everyday tools on existing surfaces (room rent
split by days stayed, maid/cook wage, water tanker, spray
mix, poultry feed, tailor cloth, biogas yield, chit fund);
no new route/tool/table; 591 test files (585 top-level) in
this worktree; life.js stays out of the first-load graph.
Counts 729/4/0. Record:
`docs/planning/phase38/P38-CREATIVE-EVERYDAY.md`.
Phase 37 close (2026-12-16): dotted/YEARFRAC/TEXTSPLIT/REGEX/
RAND formula parity both engines, period-adverb/acronym
search + metadata-honest extraction, Learn/PBL exactly-once,
UI round 30, 8 no-AI tools, startup deferral, docs accuracy;
shape 1,329 routes / 111 modules / 184 tables / Alembic 68 /
590 test files (584 top-level) / lazy 102/1,281 (37 eager
shared, 0 eager public) / first-load 448,751 B gz; milestone
8,202 passed-equivalent / 0 genuine / 112 skipped of 8,314,
tabs 406 + smoke 155. Counts 729/4/0. Phase 36 pushed to
GitHub (remote `3f464983`); Phase 37 local only. See RESUME
Phase 37 COMPLETE section.

Phase 38 close (2026-12-16): A-variant/MIRR/EFFECT/
DAYS360/omitted-argument formula parity both engines,
date/renamed-city/finance search + cancelled-event
extraction, single-call exactly-once family, UI round
31, 8 no-AI tools, startup table-split deferral, docs
accuracy, see-through tab bar default, customize set
(164 settings, 49 tokens), composer customization,
sidebar edge line, artifact side panel beside chat by
default; shape 1,329 routes / 111 modules / 184 tables /
Alembic 68 / 156 JS / 601 test files (595 top-level) at
milestone, 602 (596) after the post-milestone local-model
fix (proxy loopback bypass, plain local-model errors,
Windows Ollama auto-start dirs, free local calls never
budget-cap-refused; 9 delta tests, real Windows + Ollama
retest pending) /
lazy 102/1,281 (37 eager shared, 0 eager public) /
first-load 448,665 B gz; milestone 8,267
passed-equivalent / 0 genuine / 112 skipped of 8,404,
tabs 406 + smoke 155. Counts 729/4/0. Phase 36 pushed
to GitHub (remote `3f464983`); Phase 37–38 local only.
See RESUME Phase 38 COMPLETE section.

Phase 39 close (2026-12-16): classic
financial/statistical tail + IPMT type-1 fix both
engines, renamed-place/acronym search + upload/link/
caption/frontmatter/structured-field extraction,
image ops/generate/rerun exactly-once + budget gate,
UI round 32 Email/Calendar honesty, picker
Start-here/hidden per user + saved-theme tab bar +
letter spacing + exact chat width (168 settings),
laundry/generator/tent/crochet/pickle/tractor/flour-
mill/borewell no-AI tools, table-split deferral +
email/ledger/hunt/team/crawl exactly-once races,
docs accuracy; shape 1,329 routes / 111 modules /
184 tables / Alembic 68 / 156 JS / 608 test files
(602 top-level) / lazy 102/1,281 (37 eager shared,
0 eager public) / first-load 449,895 B gz; milestone
8,344 passed-equivalent / 0 genuine / 112 skipped of
8,481, tabs 406 + smoke 155. Counts 729/4/0. Phase 36
pushed to GitHub (remote `3f464983`); Phase 37–39
local only. See RESUME Phase 39 COMPLETE section.
Late defect fixes followed the same evening (chatfix /
mobile / desktop-record; QR pairing works on a real
phone 2026-12-16, laptop + mobile-quality retests
pending): 610 test files (604 top-level), 169 settings,
first-load 453,796 B gz, delta new 20 + neighbours 356
passed, tabs 406 + smoke 155. Push state: Phase 38 pushed
2026-12-16 (remote `5152b7be`) and pulled by the owner;
Phase 39+ local only. See RESUME Phase 39 late
defect-fix addendum.

Phase 40 close (2026-12-17): regression/hyperbolic/math-text
spreadsheet tail both engines, extraction depth, automation/
workflow exactly-once + AI-assist budget, UI round 33
Voice/Media/Teams honesty + inspector width (170 settings), 8
everyday tools, conditional polls + chart lazy-load, docs
accuracy; milestone 8,429 passed-equivalent / 0 genuine / 112
skipped of 8,568 (raw 8,418/38/112), tabs 406 + smoke 155.
Whole-night A-to-Z testing (white 1,329 ops 0 5xx, black 15
destinations 0 page errors; 3 defects fixed: rate-limiter
double-count, limiter leak, search cap) and live tiny local
model (Ollama 0.40.22 + qwen2.5:0.5b Q4_K_M, 54 checks 49 pass;
agent/automation-on-local + budget known-zero defects fixed)
merged after the milestone; consolidation delta 100 passed.
Shape 1,329 routes / 111 modules / 184 tables / Alembic 68 /
156 JS / 618 test files (612 top-level) / lazy 102/1,281 /
first-load 452,364 B gz. Counts 729/4/0. Phase 38 pushed
`5152b7be` and pulled; Phase 39–40 local only. QR pairing works
on a real phone; laptop chat + mobile-quality retests pending.
See RESUME Phase 40 COMPLETE section.

Phase 41 close (2026-12-17): distribution/DOLLAR/FIXED
spreadsheet family both engines, extraction/search depth,
trigger/integration/budget exactly-once + spend gates, UI
round 34 + message spacing (171 settings), 8 everyday
tools, registry-fsync/startup/ETag-poll/crew-merge perf,
docs accuracy; milestone 8,501 passed-equivalent / 0
genuine / 112 skipped of 8,640 (raw 8,490/38/112), tabs
406 + smoke 155. Shape 1,329 routes / 111 modules / 184
tables / Alembic 68 / 156 JS / 624 test files (618
top-level) / lazy 102/1,281 / first-load 452,594 B gz.
Counts 729/4/0. Phase 38 pushed `5152b7be` and pulled;
Phase 39–41 local only. QR pairing works on a real phone;
laptop chat + mobile-quality retests pending. See RESUME
Phase 41 COMPLETE section.

Phase 42 close (2026-12-17): bond-coupon spreadsheet family
both engines (ODDF* LibreOffice-unverified), extraction/search
depth, group/podcast/typed/two-axis/media-graph/engineering
exactly-once + local/free never cap-refused, UI round 35 +
code-lines-wrap (172 settings), 8 everyday tools, bounded web
search + cached OpenAPI + conditional polls, docs accuracy;
milestone 8,563 passed-equivalent / 0 genuine / 112 skipped
of 8,700 (raw 8,558/30/112), tabs 406 + smoke 155. Shape
1,329 routes / 111 modules / 184 tables / Alembic 68 / 156
JS / 630 test files (624 top-level) / lazy 102/1,281 /
first-load 452,886 B gz. Counts 729/4/0. Phase 38 pushed
`5152b7be` and pulled; Phase 39–42 local only. QR pairing
works on a real phone; laptop chat + mobile-quality retests
pending. See RESUME Phase 42 COMPLETE section.

Phase 43 close (2026-12-17): SUBTOTAL/AGGREGATE/AMORDEGRC/
AMORLINC/ISERR/ERROR.TYPE spreadsheet family both engines
(397 functions, LibreOffice round-trip), renamed-place/food/
acronym search + metadata-honest extraction, spec-workflow
exactly-once + verified-bug terminal + Windows test-command
paths, UI round 36 + usage-range setting (173 settings),
samosa/kite/leaf-plate/broom/wick/jute/metro/filter-candle
tools, settings-schema lazy first-load cut + single-flight
mobile polls + crew-rerun exactly-once, docs accuracy;
milestone 8,576 passed-equivalent / 0 genuine / 112 skipped
of 8,713 (raw 8,559/36/6/112), tabs 406 + smoke 155. Shape
1,329 routes / 111 modules / 184 tables / Alembic 68 / 157
JS / 636 test files (630 top-level) / lazy 102/1,281 /
first-load 440,908 B gz. Counts 729/4/0. Phase 38 pushed
`5152b7be` and pulled; Phase 39–43 local only. QR pairing
works on a real phone; laptop chat + mobile-quality retests
pending. See RESUME Phase 43 COMPLETE section.

Phase 44 close (2026-12-17): Phase 44 COMPLETE (2026-12-17): database+matrix spreadsheet functions both engines (413 functions, LibreOffice round-trip), renamed-place/food/acronym/compound search + DC/scholarly extraction honesty, agent create/import/duplicate/diary/share exactly-once + annotate/crew races closed, UI round 37 Calendar/Email/Automations honesty + calendar-default-view setting (174 settings), roti/chai/paneer/dung-cake/handloom/ration/cooler/dry-fruit no-AI tools, crew conditional poll + one-serialisation conditional answers + static gzip exactly-once, docs accuracy; milestone 8,634 passed-equivalent / 0 genuine / 112 skipped of 8,771 (raw 8,619 passed / 36 failed / 4 errors / 112 skipped reconciled in 24 sections + integration 42/42: 25 known virtual-adapter LAN environment failures, 9 seam failures fixed and delta-verified, 2 failures + 4 errors proven split-run artifacts standalone; no single green full run claimed), browser release tabs+smoke PASS, gates green (slop 0 FAIL/1 deliberate WARN, modules 157/157, icons/skills 46/reference 95). Shape 1,329 routes / 111 modules / 184 tables / Alembic 68 / 157 JS / 642 test files (636 top-level) / 29 tabs / 65 tools / 46 step types / 174 settings / 49 tokens / 20 artwork / 68 variants / 179 icons / 46 skills / lazy 102/1,281 / first-load 441,144 B gz. Counts 729/4/0. Phase 38 pushed `5152b7be` and pulled; Phase 39-44 local only, no push without fresh explicit instruction. QR pairing works on real phone; laptop chat + mobile-quality retests pending, chat/mobile not claimed fixed/perfect for him. Desktop-app requirement recorded only, packaging gate stands; language held, flagged untouched.

Phase 45 close (2026-12-17): engineering conversion spreadsheet
functions both engines (454 functions, LibreOffice round-trip),
renamed-place/food/acronym/compound search + details/table/
longdesc/FAQ extraction honesty, notebook create/source/note
exactly-once + default-transform budget reserve, UI round 38
Library/Files/Code honesty + files-default-sort setting (175
settings) + Files stale-row inert/focus-restore seam fixes,
clay-pot/notebook-bundle/cycle-repair/milk-packet/invitation/
seed-packet/vegetable-crate/soap no-AI tools, ops-poll/skill-run
off event loop + calendar SQL prefilter, docs accuracy;
milestone 8,727 passed-equivalent / 0 genuine / 112 skipped of
8,864 (24 sections + integration 42/42 reconciled: raw section
runs hit /dev/shm disk-full under parallel workers, every
failing file re-run standalone — 25 known virtual-adapter LAN
environment failures, 7 OpenAPI-pin seam failures fixed and
delta-verified, rest proven disk-full artifacts; no single
green full run claimed), tabs 406 + smoke 155. Shape 1,329
routes / 111 modules / 184 tables / Alembic 68 / 157 JS / 648
test files (642 top-level) / 29 tabs / 65 tools / 46 step types
/ 175 settings / 49 tokens / 20 artwork / 68 variants / 179
icons / 46 skills / lazy 102/1,281 / first-load 441,473 B gz.
Counts 729/4/0. Phase 38 pushed `5152b7be` and pulled; Phase
39–45 local only in this tree (push till Phase 44 instructed 2026-12-17 and running separately, its result not claimed here).
QR pairing works on a real phone; laptop chat
+ mobile-quality retests pending, chat/mobile not claimed
fixed/perfect for him. See RESUME Phase 45 COMPLETE section.

Phase 46 close (2026-12-17): chat experience priority #1 (real
streaming, one expandable Thinking panel, calm composer, honest
benchmark), spreadsheet SUMX/RANDARRAY/ARRAYTOTEXT/
VALUETOTEXT/NUMBERVALUE both engines (461 functions),
extraction/search depth, project/task/member exactly-once, UI
round 39 + design-preview-width (176 settings), 8 everyday
tools, reminder/trigger perf, docs accuracy, Jarvis
requirements REQ-A..REQ-K (114 given links); milestone 8,796
passed-equivalent / 0 genuine / 112 skipped of 8,933 (24
round-robin sections + integration 42/42: raw 8,779/42/112, 25
known virtual-adapter LAN failures, 17 seam failures fixed and
delta-verified; no single green full run claimed), tabs 406 +
smoke 155. Shape 1,329 routes / 111 modules / 184 tables /
Alembic 68 / 157 JS / 655 test files (649 top-level) / 29 tabs /
65 tools / 46 step types / 176 settings / 49 tokens / 20
artwork / 68 variants / 178 icons / 46 skills / lazy 102/1,281 /
first-load 444,427 B gz. Counts 729/4/0. Phase 44 pushed
`805c5ee4` and pulled/retested; Phase 45–46 local only. Chat
not claimed fixed for him until his laptop retest. See RESUME
Phase 46 COMPLETE section.

Phase 47 close (2026-12-17): Jarvis core slices in code — workflow
graph tools, capability manifest + surface/settings/model tools
with visible execution, proactive telling engine, voice = chat
(same registry/approval; wake word + SG-0676 honestly open),
REQ-L Open Ultron (116 given links), UI round 40 + message-actions
setting (177 settings), spreadsheet BESSELI/J/K/Y/DELTA/GESTEP/
FREQUENCY/REPLACE/EXPAND/ENCODEURL both engines (471 functions),
8 everyday tools, formula parse cache; milestone 8,900
passed-equivalent / 0 genuine / 112 skipped of 9,037 (24
round-robin sections + integration 42/42: raw 8,796/87/112, 25
known virtual-adapter LAN failures, 62 seam failures fixed and
delta-verified; no single green full run claimed), tabs 406 +
smoke 155, real local model qwen2.5:0.5b streaming probe (cold
TTFT 4.30s/64 chunks, warm 0.23s). Shape 1,339 routes / 111
modules / 185 tables / Alembic 69 / 160 JS / 663 test files (657
top-level) / 29 tabs / 78 tools / 46 step types / 177 settings /
49 tokens / 20 artwork / 68 variants / 178 icons / 46 skills /
lazy 102/1,291 / first-load 448,426 B gz. Counts 729/4/0. Phase
44 pushed `805c5ee4` and pulled/retested; Phase 45–47 local only.
Chat not claimed fixed for him until his laptop retest;
workflow/surface/telling/voice retest pending. See RESUME
Phase 47 COMPLETE section.

Phase 48 close (2026-12-17): undo journal (persistent journal with real restore, soft-delete and file snapshots; list_undoable/undo_action tools 78→80, +3 routes), delegation x4 (list_agents/delegate_to_agent/get_delegation/cancel_delegation, →84), night queue + morning report (queue_for_night/night_report, →86 tools, +7 routes, night_items/night_reports, Alembic p48night1a2b3, explicit per-item/per-night caps, exactly-once runner, quiet-hours hold; nothing auto-activates/publishes/sends, no vendor-quota claim), wake-word feasibility verdict honestly not shipped (disabled setting + push-to-talk, SG-0676 stays Partial) + instant no-model commands + per-mode egress table (+2 voice routes), UI round 41 chat parity (Thinking Expand choice no longer overwritten by auto-collapse — the P1 fix, homeRecentChats setting 178, telling conditional poll), office reference-inspection HYPERLINK/AREAS/ISFORMULA/FORMULATEXT/SHEET/SHEETS in both engines (477 functions; CELL/INFO stay #NAME?, no faked platform identity) + 8 everyday tools, perf startup one-scan column upgrade (201→2 statements) + telling read-only conditional poll; milestone 9,002
passed-equivalent / 0 genuine / 112 skipped of 9,139 (24
round-robin sections + integration 42/42: raw 8,892/93/112, 25
known virtual-adapter LAN failures, 1 artifact standalone-green,
62 shape pins + 5 genuine fixed and delta-verified; no single
green full run claimed), tabs 406 + smoke 155, gates green.
Shape 1,351 routes / 111 modules / 188 tables / Alembic 71 / 161 JS /
671 test files (665 top-level) / 29 tabs / 86 tools / 46 step types /
178 settings / 49 tokens / 20 artwork / 68 variants / 178 icons /
46 skills / lazy 102/1,303 / first-load 450,075 B gz. Counts
729/4/0. Phase 44 pushed `805c5ee4` and pulled/retested; Phase
45–48 local only, push offer pending his answer. Owner retest
pending. See RESUME Phase 48 COMPLETE section.

Phase 49 close (2026-12-17): undo coverage depth (calendar/automation/life/task/goal/project journal, conflict guards, bell-panel undo list), night idea mining (suggestion-only, no model/spend/write) + Night work surface (+1 route, tabs 30, surfaces 37), wake detector lab-proven (product wake word honestly not shipped, SG-0676 Partial), UI round 42 chat parity (LAN copy, draft never replaced, copyMessageFormat 179 settings), office DBCS/width family both engines (488 functions) + 8 everyday tools, perf init_db 210→11 + conditional chat-list + exactly-once creates, docs/search/extraction depth; milestone 9,078 passed-equivalent / 0 genuine / 112 skipped of 9,215 (24 round-robin sections + integration 42/42: raw 9,016/87/112, 25 known virtual-adapter LAN failures, 62 shape/genuine fixed and delta-verified; no single green full run claimed), tabs 406 + smoke 155, gates green. Shape 1,352 routes / 111 modules / 188 tables / Alembic 71 / 162 JS / 679 test files (673 top-level) / 30 tabs / 86 tools / 46 step types / 179 settings / 49 tokens / 20 artwork / 68 variants / 178 icons / 46 skills / lazy 102/1,303 / first-load 452,642 B gz. Counts 729/4/0. Phase 44 pushed `805c5ee4` and pulled/retested; Phase 45–49 local only, push offer pending his answer. Owner retest pending. See RESUME Phase 49 COMPLETE section.

Phase 51 close (2026-12-17): Phase 51 COMPLETE (2026-12-17; Jarvis automation/extensions tools 90→94, UI44 chat parity + quoteStyle 181 settings, office 502 functions + 8 everyday tools, extract/RAG depth, auto-agent exactly-once/CAS depth, perf/mobile first-load 454,510→426,415 B gz with 24 lazy i18n packs (JS 162→186), docs accuracy; then STOP PHASES order 2026-12-17 23:24 IST — fix-and-perfect only, no new features/count growth, no next phase dispatched: owner Phase 50 laptop photo fixes first (local-model 47 s "hi": warm on select + keep-alive 30m + stable tiny context + plain-chat tool-loop skip + tool-description embedding cache + trivial-turn extraction skip/cap — measured qwen2.5:0.5b raw cold TTFT 4.68 s, warm 0.09 s; Sangam warm "hi" TTFT 0.11–0.48 s, select-warm 1.17 s, cold 15.7 s incl. first-chat warm-up overlap, not claimed fixed for the owner until his retest; composer More compact grouped menu with counters in a quiet meta line, on-screen clamp, closes on send/outside/Escape; stale "Why did the last reply fail?" hidden during a live reply; plain elapsed progress with fallback offer; calm single-opacity Thinking pulse)); milestone 9,219 passed-equivalent / 0 genuine / 112 skipped of 9,356 collected (24 round-robin sections over 687 top-level files + integration 42/42 reconciled: raw 9,202 passed / 38 failed / 112 skipped — 25 known virtual-adapter LAN environment failures, 2 vision disk-full environment failures, 11 shape/genuine seam failures fixed and delta-verified; +4 fix tests after the milestone, affected files re-run; no single green full run claimed), browser tabs 406 PASS + smoke 155 PASS, gates green. Shape 1,352 routes / 111 modules / 188 tables / Alembic 71 / 186 JS / 693 test files (687 top-level) / 30 tabs / 94 tools / 46 step types / 181 settings / 49 tokens / 20 artwork / 68 variants / 178 icons / 46 skills / lazy 102/1,303 / first-load 426,415 B gz (budget 455,000, 28,585 B headroom). Counts 729/4/0 (Partials SG-0095, SG-0184, SG-0189, SG-0676). Phase 44 pushed `805c5ee4` and pulled/retested on his laptop; Phase 45–51 local only, push offer pending his answer, no further push without fresh explicit instruction. Owner retest pending; QR pairing works on real phone, mobile-quality retest pending. Desktop-app requirement recorded only, packaging gate stands; language held, flagged untouched, wake word honestly not shipped (SG-0676 Partial). See RESUME Phase 51 COMPLETE section.
Phase 50 close (2026-12-17): Jarvis depth (re-audit Have 9 /
Partial 14 / Missing 6 of 29 sections; list_night_queue/
cancel_night_item/get+set_telling_preferences tools 86→90,
journaled undo, approval/voice tiers), UI round 43 chat parity
(collapsed Thinking defers render, message-action honesty,
messageActionLabels 180 settings), office GROUPBY/PIVOTBY/
PERCENTOF/TRIMRANGE both engines (492 functions; CELL/INFO stay
#NAME?) + 8 everyday tools, perf conditional chat-detail reload,
workflow playground/test-node spend gate + exactly-once/CAS
depth, extract/search depth, docs accuracy; milestone 9,150
passed-equivalent / 0 genuine / 112 skipped of 9,287 (24
round-robin sections + integration 42/42: raw 9,135/40/112, 25
known virtual-adapter LAN failures, 15 shape/genuine seam
failures fixed and delta-verified; no single green full run
claimed), tabs 406 + smoke 155, gates green. Shape 1,352 routes /
111 modules / 188 tables / Alembic 71 / 162 JS / 686 test files
(680 top-level) / 30 tabs / 90 tools / 46 step types / 180
settings / 49 tokens / 20 artwork / 68 variants / 178 icons / 46
skills / lazy 102/1,303 / first-load 454,510 B gz. Counts
729/4/0. Phase 44 pushed `805c5ee4` and pulled/retested; Phase
45–50 local only, push offer pending his answer. Owner retest
pending; wake word honestly not shipped. See RESUME Phase 50
COMPLETE section.
