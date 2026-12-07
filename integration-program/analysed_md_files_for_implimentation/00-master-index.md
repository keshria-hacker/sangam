# 📚 Sangam Project: Comprehensive AI/Technology Knowledge Base

> **Superseded (2026-12-07, stabilisation batch 13).** Keep `00-master-index-V2.md` as the index. This original claims "50+ open-source projects" with no reconciliation against V2's 66 or the 94-entry `docs/planning/REFERENCE_INVENTORY.json` (17 reviewed / 47 mentioned-only / 30 not-reviewed). Research archive only — no Sangam current-state claims.

> **Purpose**: This document serves as a master index and overview of all collected knowledge from various open-source projects, organized for building "Sangam" — an all-in-one integrated application.

> **Created**: October 2026
> **Source**: Analysis of 50+ open-source projects across AI, web development, automation, voice, image processing, and more

---

## 🗂️ Documentation Index

| File | Focus Area | Description |
|------|------------|-------------|
| `01-ai-llm-agents.md` | AI/LLM/Agents | LLM applications, agent frameworks, RAG pipelines, multi-agent systems |
| `02-frontend-ui.md` | Frontend/UI/UX | Web interfaces, component libraries, design systems, visual tools |
| `03-backend-api.md` | Backend/API | APIs, servers, databases, microservices, deployment platforms |
| `04-voice-audio.md` | Voice/Audio/Speech | TTS, STT, voice cloning, audio processing, speech recognition |
| `05-automation-workflow.md` | Automation/Workflow | n8n workflows, automation tools, RPA, business process automation |
| `06-image-video-vision.md` | Image/Video/Vision | Image generation, video processing, computer vision, multimedia |
| `07-dev-tools-platforms.md` | Developer Tools/Platforms | IDEs, CLI tools, deployment, monitoring, development infrastructure |
| `08-security-privacy.md` | Security/Privacy | Security tools, privacy engineering, compliance, penetration testing |
| `09-data-science-ml.md` | Data Science/ML | Data pipelines, ML models, embeddings, vector databases, analytics |
| `10-testing-eval.md` | Testing/Evaluation | Testing frameworks, evaluation tools, quality assurance, benchmarks |
| `11-integration-patterns.md` | Integration Patterns | How different systems connect, MCP, APIs, interoperability |
| `12-architecture-patterns.md` | Architecture | System design, microservices, event-driven, scalable architectures |

---

## 🎯 Project Categories Overview

### 🤖 AI & LLM Ecosystem
- **Agent Frameworks**: LangFlow, Dify, OpenHands, awesome-llm-apps
- **RAG Systems**: Multiple RAG implementations, Crawl4AI for data extraction
- **Memory Systems**: Mem0 for persistent agent memory
- **Agent Collections**: Agency Agents (100+ specialized agents)

### 🎨 Frontend & UI
- **Web Applications**: OpenWebUI, Overmind, OmniRoute
- **Design Tools**: Archify (diagramming), various UI generators
- **Component Systems**: Multiple UI frameworks and component libraries

### ⚙️ Backend & Infrastructure
- **Deployment**: Coolify (PaaS alternative to Heroku/Vercel)
- **API Platforms**: Dify, LangFlow API capabilities
- **Database**: Multiple integration patterns

### 🎙️ Voice & Audio
- **VoiceStudio**: Complete voice cloning, TTS, STT, dubbing in 646 languages
- **OpenMAIC**: Educational platform with TTS integration
- **Browser Use**: Browser automation with voice capabilities

### 🔄 Automation & Workflow
- **n8n**: Workflow automation platform with 1000+ templates
- **Agency Agents**: Specialized automation agents for various tasks
- **Integration**: Multiple integration patterns and tools

### 🖼️ Image & Video
- **Generation**: Multiple AI image generation approaches
- **Processing**: Video dubbing, transcription, keyframe extraction
- **Educational**: OpenMAIC interactive visualizations

### 🛠️ Developer Tools
- **IDE Integration**: Claude Code, Cursor, Codex, OpenCode support
- **Deployment**: Coolify, Docker-based solutions
- **Monitoring**: Various observability tools

### 🔒 Security
- **Security Agents**: Specialized security audit and testing agents
- **Privacy**: Data protection and compliance tools
- **Authentication**: Multiple auth patterns and implementations

---

## 🏗️ Key Technical Patterns Identified

### 1. Multi-Agent Orchestration
Multiple projects implement multi-agent systems:
- **OpenMAIC**: LangGraph-based multi-agent classroom
- **awesome-llm-apps**: Various multi-agent team implementations
- **Agency Agents**: 100+ specialized agents for different domains

### 2. RAG (Retrieval Augmented Generation)
- **Multiple implementations**: From simple chains to agentic RAG
- **Data sources**: Web scraping (Crawl4AI), documents, databases
- **Vector stores**: Various embedding and retrieval approaches

### 3. Voice/Speech Integration
- **TTS**: Multiple providers (OpenAI, Azure, local models)
- **STT**: Speech recognition with multiple engines
- **Voice cloning**: VoiceStudio's comprehensive approach
- **Dubbing**: Video dubbing with timing synchronization

### 4. Deployment Patterns
- **Self-hosted**: Coolify, Dify, LangFlow all support self-hosting
- **Cloud options**: Many offer both self-hosted and cloud versions
- **Docker-based**: Most modern tools use Docker for deployment

### 5. API-First Design
- **REST APIs**: Most platforms expose REST APIs
- **MCP**: Model Context Protocol gaining traction
- **WebSocket**: Real-time features in many applications

---

## 🔄 Integration Opportunities for Sangam

### Core Capabilities to Combine
1. **AI Agent Orchestration** - From LangFlow/Dify/OpenMAIC
2. **Voice Interface** - From VoiceStudio
3. **Web Automation** - From Browser Use
4. **Data Pipeline** - From Crawl4AI
5. **Memory System** - From Mem0
6. **Deployment Platform** - From Coolify patterns
7. **UI Generation** - From multiple generative UI projects
8. **Workflow Automation** - From n8n patterns

### Technical Stack Considerations
- **Frontend**: React/Next.js patterns (OpenWebUI, OpenMAIC, OmniRoute)
- **Backend**: Multiple language options (Python, Node.js, Go)
- **Database**: PostgreSQL common choice, with vector DB for AI
- **Real-time**: WebSocket for live interactions
- **Deployment**: Docker-based with self-hosting options

---

## 📊 Comparison Matrices

### AI Agent Platforms
| Platform | Visual Builder | API | Multi-Agent | RAG | Memory | Deployment |
|----------|---------------|-----|-------------|-----|--------|------------|
| Dify | ✅ | ✅ | ✅ | ✅ | Basic | Self/Cloud |
| LangFlow | ✅ | ✅ | ✅ | ✅ | Basic | Self/Cloud |
| OpenMAIC | ✅ | ✅ | ✅ | ✅ | Session | Self |
| awesome-llm-apps | ❌ | Varies | ✅ | ✅ | Varies | Varies |

### Voice/Audio Solutions
| Solution | TTS | STT | Voice Clone | Languages | Local | API |
|----------|-----|-----|-------------|-----------|-------|-----|
| VoiceStudio | ✅ | ✅ | ✅ | 646 | ✅ | ✅ |
| OpenMAIC | ✅ | ✅ | Partial | Multiple | Optional | ✅ |

---

## 🎓 Learning from Project Architectures

### OpenMAIC Architecture (Educational Multi-Agent)
```
┌─────────────────────────────────────────────────────────────┐
│                      OpenMAIC Platform                       │
├─────────────────────────────────────────────────────────────┤
│  Frontend (Next.js/React)                                    │
│  ├── Classroom Playback                                      │
│  ├── Slide Renderer (Canvas-based)                           │
│  ├── Whiteboard (SVG-based)                                  │
│  └── Workbench (Pro mode)                                    │
├─────────────────────────────────────────────────────────────┤
│  API Layer                                                   │
│  ├── Generation API (async jobs)                             │
│  ├── Chat API (SSE streaming)                                │
│  ├── Persistence API                                         │
│  └── Agent Runtime API                                       │
├─────────────────────────────────────────────────────────────┤
│  Core Libraries                                              │
│  ├── Generation Pipeline (2-stage: outline → scenes)        │
│  ├── LangGraph Orchestration                                 │
│  ├── Playback State Machine                                  │
│  └── Action Execution Engine                                 │
├─────────────────────────────────────────────────────────────┤
│  Providers (pluggable)                                       │
│  ├── LLM (OpenAI, Anthropic, Gemini, local...)              │
│  ├── TTS (multiple providers)                                │
│  ├── ASR (FunASR, etc.)                                      │
│  └── Media (image, video generation)                         │
└─────────────────────────────────────────────────────────────┘
```

### Coolify Deployment Architecture
```
┌─────────────────────────────────────────────────────────────┐
│                      Coolify Platform                        │
├─────────────────────────────────────────────────────────────┤
│  Dashboard (Next.js)                                         │
│  ├── Server Management                                       │
│  ├── Application Deployments                                 │
│  ├── Database Management                                     │
│  └── Service Marketplace (300+ one-click)                   │
├─────────────────────────────────────────────────────────────┤
│  Core Services                                               │
│  ├── SSH Connection Management                               │
│  ├── Docker Orchestration                                    │
│  ├── Domain/HTTPS Automation                                 │
│  └── Backup/restore Systems                                  │
└─────────────────────────────────────────────────────────────┘
```

---

## 🚀 Recommendations for Sangam

### Phase 1: Core Foundation
1. **Select primary stack**: React/Next.js for frontend, Python/Node for backend
2. **Implement core AI orchestration**: Learn from LangFlow/Dify patterns
3. **Add voice capabilities**: Integrate VoiceStudio-like features
4. **Build deployment layer**: Self-hosting option like Coolify

### Phase 2: Advanced Features
1. **Multi-agent system**: Implement LangGraph-style orchestration
2. **Memory layer**: Add Mem0-like persistent memory
3. **RAG pipeline**: Add document ingestion and retrieval
4. **Workflow automation**: Add n8n-style automation

### Phase 3: Integration & Expansion
1. **API platform**: Expose all functionality via API
2. **MCP support**: Add Model Context Protocol compatibility
3. **Plugin system**: Allow third-party extensions
4. **Mobile support**: Expand to mobile platforms

---

## 📁 File Organization

All documentation files are stored in `/tmp/sangam-project-docs/`:

```
/tmp/sangam-project-docs/
├── README.md (this file)
├── 01-ai-llm-agents.md
├── 02-frontend-ui.md
├── 03-backend-api.md
├── 04-voice-audio.md
├── 05-automation-workflow.md
├── 06-image-video-vision.md
├── 07-dev-tools-platforms.md
├── 08-security-privacy.md
├── 09-data-science-ml.md
├── 10-testing-eval.md
├── 11-integration-patterns.md
└── 12-architecture-patterns.md
```

---

## 🔍 How to Use This Knowledge

1. **For feature implementation**: Check the relevant domain file for patterns and approaches
2. **For tech stack decisions**: Compare multiple approaches documented across files
3. **For architecture design**: Reference architecture patterns and project structures
4. **For integration**: See how different systems connect and communicate
5. **For future analysis**: All similar approaches are preserved for comparison

---

*This documentation is built from analyzing 50+ open-source projects to inform the development of Sangam, an all-in-one integrated application.*
