# 🤖 AI/LLM/Agents: Comprehensive Technical Documentation

> **Archive note (2026-12-07):** Oct-2026 research on third-party projects; a historical research archive, not a Sangam current-state claim.

> **Purpose**: Detailed documentation of AI agent frameworks, LLM applications, RAG systems, and multi-agent orchestration patterns extracted from multiple open-source projects.

> **Source Projects**: awesome-llm-apps, Dify, LangFlow, OpenMAIC, Mem0, Agency Agents, OpenHands, claw-code, OmniRoute, Hindsight, mempalace, graphify

---

## 📚 Table of Contents

1. [Agent Frameworks Overview](#agent-frameworks-overview)
2. [LLM Integration Patterns](#llm-integration-patterns)
3. [RAG (Retrieval Augmented Generation)](#rag-retrieval-augmented-generation)
4. [Multi-Agent Systems](#multi-agent-systems)
5. [Agent Memory Systems](#agent-memory-systems)
6. [Agent Skills & Tools](#agent-skills--tools)
7. [Specialized AI Agents](#specialized-ai-agents)
8. [Implementation Patterns](#implementation-patterns)
9. [Code Examples](#code-examples)

---

## Agent Frameworks Overview

### Dify (LLM App Development Platform)

**Core Capabilities:**
- Visual workflow builder for AI workflows
- Comprehensive model support (hundreds of LLMs from multiple providers)
- Prompt IDE with model comparison
- RAG pipeline (document ingestion to retrieval)
- Autonomous agents with sandbox capabilities
- LLMOps (monitoring, analytics, iteration)
- Backend-as-a-Service with APIs

**Architecture:**
```
┌─────────────────────────────────────────────┐
│                  Dify Platform               │
├─────────────────────────────────────────────┤
│  Workflow Builder (Visual Canvas)            │
│  ├── Node-based visual editing               │
│  ├── Built-in nodes (LLM, Tool, Decision...) │
│  └── Custom node development                 │
├─────────────────────────────────────────────┤
│  Model Integration Layer                     │
│  ├── OpenAI, Azure, Anthropic, Gemini...     │
│  ├── Llama3, Mistral, and open-source        │
│  ├── Any OpenAI API-compatible model         │
│  └── Provider management                     │
├─────────────────────────────────────────────┤
│  RAG Pipeline                                │
│  ├── Document ingestion (PDF, PPT, etc.)     │
│  ├── Text extraction                          │
│  ├── Embedding generation                     │
│  ├── Vector storage                           │
│  └── Retrieval optimization                   │
├─────────────────────────────────────────────┤
│  Agent System                                │
│  ├── Autonomous agents with sandbox          │
│  ├── Tool integration (Marketplace, MCP)     │
│  ├── Custom API connections                   │
│  └── Chat app or workflow step               │
└─────────────────────────────────────────────┘
```

**Key Features:**
- Docker-based self-hosting
- Cloud option available
- API for all functionalities
- Observability integrations (Opik, Langfuse, Arize Phoenix)
- Multi-language support

---

### LangFlow (Visual AI Agent Builder)

**Core Capabilities:**
- Visual builder interface for quick iteration
- Source code access for Python customization
- Interactive playground for testing
- Multi-agent orchestration
- Deploy as API or export as JSON
- Deploy as MCP server
- Observability with LangSmith, LangFuse

**Installation Options:**
```bash
# Desktop (Windows/macOS) - easiest
# Download from langflow.org/desktop

# Python (recommended)
uv pip install langflow -U
uv run langflow run  # Runs at http://127.0.0.1:7860

# Docker
docker run -p 7860:7860 langflowai/langflow:latest
```

**Architecture:**
```
┌─────────────────────────────────────────────┐
│                  LangFlow                    │
├─────────────────────────────────────────────┤
│  Visual Builder Interface                    │
│  ├── Drag-and-drop components                │
│  ├── Flow visualization                      │
│  └── Real-time preview                       │
├─────────────────────────────────────────────┤
│  Component Library                           │
│  ├── LLM components (all major providers)    │
│  ├── Vector database integrations            │
│  ├── Tool components                         │
│  └── Custom Python components                │
├─────────────────────────────────────────────┤
│  Deployment Options                          │
│  ├── Standalone API server                   │
│  ├── MCP server for agent clients            │
│  ├── JSON export for Python apps             │
│  └── Docker deployment                       │
└─────────────────────────────────────────────┘
```

---

### OpenMAIC (Multi-Agent Interactive Classroom)

**Core Capabilities:**
- One-click lesson generation from topics/documents
- Multi-agent classroom (AI teachers + AI classmates)
- Rich scene types: slides, quizzes, interactive simulations, PBL
- Whiteboard & TTS integration
- Export to PPTX and HTML
- Agent workbench integration (OpenClaw, Codex, DeepSeek, WorkBuddy)

**Technical Architecture:**
```typescript
// Project Structure
OpenMAIC/
├── app/                        # Next.js App Router
│   ├── api/                    # Generation, media, persistence, agent APIs
│   │   ├── agent/              # Durable session, event, material, skill control
│   │   ├── stages/             # Owner-scoped course CRUD
│   │   ├── generate/           # Images, video, TTS, voice registration
│   │   ├── generate-classroom/ # Async classroom job submission + polling
│   │   ├── chat/               # Multi-agent discussion (SSE streaming)
│   │   ├── pbl/                # Project-Based Learning endpoints
│   │   ├── persistence/        # Embedded persistence service
│   │   └── export-video/       # MP4 video export
│   ├── classroom/[id]/         # Classroom playback page
│   └── page.tsx                # Home page
├── lib/                        # Core business logic
│   ├── generation/             # Two-stage lesson generation pipeline
│   ├── orchestration/          # LangGraph multi-agent orchestration
│   ├── playback/               # Playback state machine
│   ├── action/                 # Action execution engine
│   ├── ai/                     # LLM provider abstraction
│   ├── audio/                  # TTS & ASR providers
│   ├── media/                  # Image & video generation
│   └── persistence/            # Browser/server persistence
├── components/                 # React UI components
│   ├── slide-renderer/         # Canvas-based slide editor & renderer
│   ├── scene-renderers/        # Quiz, Interactive, PBL renderers
│   ├── whiteboard/             # SVG-based whiteboard
│   └── workbench/              # Pro workbench UI
└── packages/                   # Workspace packages
    ├── @openmaic/dsl/          # Course/slide data contract
    ├── @openmaic/renderer/     # Slide DSL renderer
    ├── @openmaic/editor/       # Slide editing core
    ├── @openmaic/generation/   # Generation contracts & pipeline
    └── @openmaic/storage/      # Persistence primitives
```

**Generation Pipeline (Two-Stage):**
1. **Outline Stage**: AI analyzes input → generates structured lesson outline
2. **Scenes Stage**: Each outline item → rich scene (slide, quiz, interactive, PBL)

**Key Features:**
- 24 built-in skills for different teaching styles
- User-authored skills stored per owner
- Deep Interactive Mode: 3D, simulations, games, mind maps, online programming
- 12 locales across 11 languages
- PostgreSQL for server-side persistence
- SSE streaming for real-time multi-agent chat
- Pluggable storage (PostgreSQL, S3, browser)

---

### awesome-llm-apps (100+ AI Agent Templates)

**Categories:**

#### Agent Skills
- Project Graveyard: Analyzes abandoned side projects
- First Reader: Simulates reader feedback
- Scope Creep Detector: Validates diff scope
- Commit Archaeologist: Reconstructs code history
- Dependency Doctor: Checks dependency manifests
- Self-Improving Agent Skills: Auto-optimizes using evals

#### Starter AI Agents (Single-file, API key only)
- AI Blog to Podcast Agent
- AI Breakup Recovery Agent
- AI Data Analysis Agent
- AI Medical Imaging Agent
- AI Meme Generator Agent (Browser Use)
- AI Music Generator Agent
- AI Travel Agent
- AI x402 Paying Agent
- Gemini Multimodal Agent
- Mixture of Agents
- xAI Finance Agent
- OpenAI Research Agent
- Web Scraping AI Agent

#### Advanced AI Agents
- AI Home Renovation Agent (with Nano Banana Pro)
- DevPulse AI - Multi-Agent Signal Intelligence
- AI Deep Research Agent
- AI VC Due Diligence Agent Team
- AI Research Planner & Executor
- AI Consultant Agent
- AI System Architect Agent
- AI Financial Coach Agent
- AI Movie Production Agent
- AI Investment Agent
- Earnings Call Analyst Agent
- AI Health & Fitness Agent
- AI Product Launch Intelligence Agent
- AI Fraud Investigation Agent
- AI Journalist Agent
- AI Mental Wellbeing Agent
- AI Meeting Agent
- AI Self-Evolving Agent
- AI Sales Intelligence Agent Team
- AI Social Media News and Podcast Agent
- Trust-Gated Multi-Agent Research Team

#### Always-on Agents
- Hacker News Briefing Agent (scheduled)
- Release Radar Agent (dependency monitoring)

#### Multi-Agent Teams
- AI Competitor Intelligence Agent Team
- AI Finance Agent Team
- AI Game Design Agent Team
- AG2 Adaptive Research Team
- AI Legal Agent Team
- AI Recruitment Agent Team
- AI Real Estate Agent Team
- AI Services Agency (CrewAI)
- AI Teaching Agent Team
- Multimodal Coding Agent Team
- Multimodal Design Agent Team
- Multimodal UI/UX Feedback Agent Team
- AI Travel Planner Agent Team
- LLM Panel Agent Team

#### Voice AI Agents
- AI Audio Tour Agent
- Customer Support Voice Agent
- Insurance Claim Live Agent Team
- Voice RAG Agent
- OpenSource Voice Dictation Agent

#### Generative UI Agents
- Generative UI Starter Project (chat-driven kanban)
- AI Financial Coach Agent (interactive cards)
- AI Dashboard Canvas Agent
- AI MCP App Builder
- MCP Apps Generative UI Showcase
- AI Shadcn Component Generator
- AI Deep Research Agent (live workspace cards)

#### Autonomous Game-Playing Agents
- AI 3D Pygame Agent
- AI Chess Agent
- AI Tic-Tac-Toe Agent

#### MCP AI Agents
- Browser MCP Agent
- GitHub MCP Agent
- Notion MCP Agent
- AI Travel Planner MCP Agent Team
- Multi-MCP Agent Router
- OpenAI Remote MCP Tool Bridge

#### RAG Systems (20+ implementations)
- Agentic RAG with Embedding Gemma
- Agentic RAG with Reasoning
- AI Blog Search (RAG)
- Autonomous RAG
- Contextual AI RAG Agent
- Corrective RAG (CRAG)
- Typed Agentic RAG with Pydantic AI
- Deepseek Local RAG Agent
- Gemini Agentic RAG
- Hybrid Search RAG
- Llama 3.1 Local RAG
- Local Hybrid Search RAG
- Multimodal Agentic RAG
- Local RAG Agent
- RAG-as-a-Service
- RAG Agent with Cohere
- Basic RAG Chain
- RAG with Database Routing
- Vision RAG
- RAG Failure Diagnostics Clinic
- Knowledge Graph RAG with Citations

#### LLM Apps with Memory
- AI ArXiv Agent with Memory
- AI Travel Agent with Memory
- Llama3 Stateful Chat
- LLM App with Personalized Memory
- Local ChatGPT Clone with Memory
- Multi-LLM Application with Shared Memory

#### LLM Optimization Tools
- Toonify Token Optimization (30-60% cost reduction)
- Headroom Context Optimization (50-90% reduction)

#### LLM Fine-tuning
- Gemma 3 Fine-tuning (4-bit LoRA with Unsloth)
- Llama 3.2 Fine-tuning (30 lines, free on Colab)

---

## LLM Integration Patterns

### Multi-Provider Support Pattern

**From OpenMAIC Configuration:**
```yaml
providers:
  openai:
    preset: openai
    apiKey: ${OPENAI_API_KEY}
  anthropic:
    preset: anthropic
    apiKey: ${ANTHROPIC_API_KEY}
  minimax:
    preset: minimax
    apiKey: ${MINIMAX_API_KEY}
  tokendance:
    preset: tokendance
    apiKey: ${TOKENDANCE_API_KEY}
  bedrock:
    preset: bedrock
    models: [us.anthropic.claude-sonnet-5, us.anthropic.claude-opus-4-8]
  lemonade:  # Local AI
    preset: lemonade
    baseUrl: http://localhost:13305/v1
  funasr:  # Local ASR
    preset: funasr-asr
    baseUrl: http://localhost:8000/v1

slots:
  llm: openai:gpt-5.5
  course.outline: anthropic:claude-sonnet-4-6
  tts: minimax
  asr: funasr
  image: minimax
  video: minimax
  webSearch: minimax
```

**Supported Providers:**
- OpenAI (including Azure OpenAI)
- Anthropic
- Amazon Bedrock
- Google Gemini
- DeepSeek
- Qwen
- Kimi
- MiniMax
- Grok (xAI)
- OpenRouter
- TokenDance
- Doubao
- Tencent Hunyuan/TokenHub
- Xiaomi MiMo
- GLM (Zhipu)
- Ollama
- Lemonade (local)
- FunASR (local)
- Any OpenAI-compatible API

### Slot-Based Model Assignment

**Concept**: Different tasks use different models optimized for that task.

```yaml
slots:
  llm:              # Default chat model
  course.outline:   # Outline generation
  course.content:   # Content generation
  tts:              # Text-to-speech
  asr:              # Speech recognition
  image:            # Image generation
  video:            # Video generation
  webSearch:        # Web search
  agent:            # Agent runtime (needs tool calling)
```

### Provider Presets Pattern

```yaml
providers:
  openai:
    preset: openai          # Built-in preset
    apiKey: ${KEY}
  custom:
    preset: custom          # Custom configuration
    baseUrl: https://custom.ai/v1
    apiKey: ${KEY}
    models: [model-1, model-2]
```

---

## RAG (Retrieval Augmented Generation)

### RAG Implementation Spectrum

**From Simple to Complex:**

1. **Basic RAG Chain**
   - Minimal retrieval pipeline
   - Single source documents
   - Simple embedding + retrieval

2. **Standard RAG**
   - Document chunking
   - Vector storage
   - Similarity search
   - Context injection

3. **Advanced RAG Patterns:**
   - **Hybrid Search RAG**: Keyword + vector search
   - **Agentic RAG**: Agent decides what to retrieve
   - **Corrective RAG (CRAG)**: Self-grading retrieval with retries
   - **Multimodal RAG**: Text, PDF, images, audio, video
   - **Knowledge Graph RAG**: Multi-hop answers with citations
   - **RAG with Database Routing**: Route queries to appropriate database

4. **RAG Enhancements:**
   - Query rewriting
   - Web search fallback
   - Self-correction
   - Citation tracking
   - Evidence grading

### RAG Implementation from Crawl4AI

**Web Data Extraction for RAG:**
```python
import asyncio
from crawl4ai import AsyncWebCrawler, BrowserConfig, CrawlerRunConfig

async def crawl_for_rag(url: str):
    async with AsyncWebCrawler() as crawler:
        result = await crawler.arun(
            url=url,
            config=CrawlerRunConfig(
                markdown_generator=DefaultMarkdownGenerator(
                    content_filter=PruningContentFilterLXML(threshold=0.48)
                )
            )
        )
        return result.markdown.fit_markdown  # Clean markdown for RAG
```

**Features:**
- Clean markdown generation (headings, lists, tables, code)
- Content filtering (remove menus, footers, boilerplate)
- Citation generation
- Structured data extraction (CSS/XPath/LLM-based)
- Topic/regex/sentence chunking
- Cosine similarity for query matching

### Mem0 Memory System for RAG Enhancement

**New Memory Algorithm (April 2026):**

| Benchmark | Old | New | Tokens | Latency p50 |
|-----------|-----|-----|--------|-------------|
| LoCoMo | 71.4 | **92.5** | 7.0K | 0.88s |
| LongMemEval | 67.8 | **94.4** | 6.8K | 1.09s |
| BEAM (1M) | — | **64.1** | 6.7K | 1.00s |
| BEAM (10M) | — | **48.6** | 6.9K | 1.05s |

**Key Innovations:**
- Single-pass ADD-only extraction (one LLM call, no UPDATE/DELETE)
- Agent-generated facts as first-class citizens
- Entity linking across memories
- Multi-signal retrieval (semantic + BM25 + entity matching)
- Temporal reasoning for time-aware retrieval

**Memory Types:**
- User memory (preferences, history)
- Session memory (current conversation context)
- Agent memory (agent state, learned behaviors)

---

## Multi-Agent Systems

### Agent Team Patterns

**From awesome-llm-apps:**

1. **Specialist Teams**
   - Each agent has specific expertise
   - Coordinator/router agent manages workflow
   - Example: AI Finance Agent Team (20 lines of Python)

2. **Panel/Review Teams**
   - Multiple agents review same input
   - Anonymous review with debate
   - Example: LLM Panel Agent Team (three vendors review diff)

3. **Hierarchical Teams**
   - Lead agent decomposes tasks
   - Worker agents execute
   - Example: AI Services Agency (CrewAI)

4. **Adaptive Teams**
   - Dynamic agent selection based on task
   - Fallback mechanisms
   - Example: AG2 Adaptive Research Team

5. **Trust-Gated Teams**
   - Every agent verified
   - Hash-chained audit trail
   - Example: Trust-Gated Multi-Agent Research Team

### OpenMAIC Multi-Agent Classroom

**Agent Roles:**
- **AI Teacher**: Delivers lectures, answers questions, guides discussions
- **AI Classmates**: Participate in discussions, ask questions, debate
- **Director Agent**: Orchestrates the overall classroom flow (LangGraph)

**Interaction Modes:**
- Classroom Discussion (agents proactively initiate, students join anytime)
- Roundtable Debate (multiple personas discuss with whiteboard)
- Q&A Mode (free-form questions, teacher responds with slides/diagrams)
- Whiteboard (agents draw in real-time)

**Orchestration (LangGraph):**
```python
# Director graph manages:
# - Scene transitions
# - Agent activation/deactivation
# - Discussion flow
# - Action execution (speech, whiteboard, effects)
```

### Agent Communication Patterns

1. **Message Passing**
   - Agents communicate via structured messages
   - Can be synchronous or asynchronous

2. **Shared State**
   - Common context/state accessible to all agents
   - Examples: classroom state, document context

3. **Hierarchical Control**
   - Manager agent directs worker agents
   - Task decomposition and assignment

4. **Peer Collaboration**
   - Equal-status agents collaborate
   - Consensus or voting mechanisms

---

## Agent Memory Systems

### Mem0 Architecture

**Core Components:**
```python
from mem0 import Memory

memory = Memory()

# Add memories from conversation
memory.add(messages, user_id="user123")

# Search relevant memories
results = memory.search(query="user preference", filters={"user_id": "user123"}, top_k=3)

# memories stored include:
# - User preferences
# - Past interactions
# - Learned facts
# - Entity relationships
```

**Memory Layers:**
1. **User Memory**: Persistent across sessions
2. **Session Memory**: Current conversation context
3. **Agent Memory**: Agent-specific learned behaviors

**Storage Options:**
- Managed cloud platform
- Self-hosted server (Docker)
- Library-only (testing/prototyping)

**Integrations:**
- ChatGPT with Memory
- Browser Extension (ChatGPT, Perplexity, Claude)
- LangGraph support
- CrewAI integration
- CLI for terminal usage

### Memory Algorithm Improvements

**Old → New (April 2026):**
- Single-pass ADD-only extraction
- Agent-generated facts as first-class
- Entity linking and embedding
- Multi-signal retrieval (semantic + keyword + entity)
- Temporal reasoning for time-aware queries

---

## Agent Skills & Tools

### Agent Skills Pattern (from awesome-llm-apps)

**Skill Structure:**
```
agent_skills/
├── project-graveyard/
│   ├── SKILL.md          # Skill definition
│   ├── scripts/          # Implementation code
│   └── tests/            # Evaluation tests
├── first-reader/
├── scope-creep-detector/
├── commit-archaeologist/
├── dependency-doctor/
└── self-improving-agent-skills/
```

**Installation:**
```bash
npx skills add https://github.com/Shubhamsaboo/awesome-llm-apps/tree/main/agent_skills/project-graveyard
```

**Skill Categories:**
1. **Code Analysis Skills**
   - Project Graveyard
   - First Reader
   - Scope Creep Detector
   - Commit Archaeologist
   - Dependency Doctor

2. **Self-Improving Skills**
   - Skills that rewrite themselves against evals

3. **Meta Skills**
   - Advisor Orchestrator Worker (meta loop with multiple models)

### MCP (Model Context Protocol)

**From awesome-llm-apps MCP Agents:**
- Browser MCP Agent
- GitHub MCP Agent
- Notion MCP Agent
- AI Travel Planner MCP Agent Team
- Multi-MCP Agent Router
- OpenAI Remote MCP Tool Bridge

**MCP Server Deployment:**
```bash
# Deploy flow as MCP server
# Turns workflows into tools for MCP clients
```

### Tool Integration Patterns

1. **Built-in Tools**
   - File system access
   - Command execution
   - Web browsing

2. **External API Tools**
   - Third-party service integrations
   - Custom API connections

3. **MCP Tools**
   - Standardized tool protocol
   - Cross-platform tool sharing

4. **Marketplace Tools**
   - Pre-built tool packages
   - Community contributions

---

## Specialized AI Agents

### From Agency Agents (100+ Specialized Agents)

**Engineering Division (40+ agents):**
- Frontend Developer (React/Vue/Angular)
- Backend Architect (API, database, scalability)
- Mobile App Builder (iOS/Android/React Native/Flutter)
- AI Engineer (ML models, deployment, AI integration)
- DevOps Automator (CI/CD, infrastructure)
- Network Engineer (Cisco, Juniper, Palo Alto)
- Rapid Prototyper
- Senior Developer (Laravel/Livewire)
- Embedded Firmware Engineer
- Incident Response Commander
- Solidity Smart Contract Engineer
- Codebase Onboarding Engineer
- Technical Writer
- Code Reviewer
- Database Optimizer
- Git Workflow Master
- Software Architect
- SRE
- AI Data Remediation Engineer
- Data Engineer
- And many more...

**Design Division (10 agents):**
- UI Designer
- UX Researcher
- UX Architect
- Brand Guardian
- Visual Storyteller
- Whimsy Injector
- Image Prompt Engineer
- Inclusive Visuals Specialist
- Persona Walkthrough Specialist
- UI Finish-Gate Reviewer

**Marketing Division (40+ agents):**
- Growth Hacker
- Content Creator
- Twitter Engager
- TikTok Strategist
- Instagram Curator
- Reddit Community Builder
- SEO Specialist
- And many platform-specific agents (WeChat, Zhihu, Baidu, etc.)

**Sales Division (10 agents):**
- Outbound Strategist
- Discovery Coach
- Deal Strategist
- Sales Engineer
- Proposal Strategist
- Pipeline Analyst
- Account Strategist
- Sales Coach
- Sales Outreach
- Offer & Lead Gen Strategist

**And many more divisions:**
- Paid Media (7 agents)
- Product (6 agents)
- Project Management (7 agents)
- Testing (9 agents)
- Security (12 agents)
- Support (6 agents)
- Spatial Computing (6 agents)
- Specialized (50+ agents)

---

## Implementation Patterns

### Pattern 1: Agent Factory
```python
# Create agents dynamically based on task
def create_agent(agent_type: str, config: dict):
    if agent_type == "researcher":
        return ResearchAgent(config)
    elif agent_type == "writer":
        return WritingAgent(config)
    elif agent_type == "reviewer":
        return ReviewAgent(config)
```

### Pattern 2: Chain of Agents
```python
# Sequential agent processing
class AgentChain:
    def __init__(self, agents: List[Agent]):
        self.agents = agents

    def process(self, input_data):
        result = input_data
        for agent in self.agents:
            result = agent.execute(result)
        return result
```

### Pattern 3: Agent Router
```python
# Route tasks to appropriate agents
class AgentRouter:
    def route(self, task: Task) -> Agent:
        if task.type == "research":
            return self.research_agent
        elif task.type == "analysis":
            return self.analysis_agent
        elif task.type == "writing":
            return self.writing_agent
```

### Pattern 4: Collaborative Agents
```python
# Multiple agents working together
class CollaborativeTeam:
    def __init__(self, agents: List[Agent]):
        self.agents = agents

    async def collaborate(self, task: Task):
        # Divide task among agents
        subtasks = self.divide_task(task)
        # Execute in parallel
        results = await asyncio.gather(
            *[agent.execute(subtask) for agent, subtask in zip(self.agents, subtasks)]
        )
        # Synthesize results
        return self.synthesize(results)
```

### Pattern 5: Self-Evolving Agents
```python
# Agent that improves its own workflows
class SelfEvolvingAgent:
    def execute(self, task):
        result = self.do_task(task)
        feedback = self.evaluate(result)
        if feedback.improvement_needed:
            self.rewrite_workflow(feedback)
        return result
```

---

## Code Examples

### Basic Agent with Memory (Mem0 pattern)
```python
from openai import OpenAI
from mem0 import Memory

openai_client = OpenAI()
memory = Memory()

def chat_with_memories(message: str, user_id: str = "default_user") -> str:
    # Retrieve relevant memories
    relevant_memories = memory.search(
        query=message,
        filters={"user_id": user_id},
        top_k=3
    )
    memories_str = "\n".join(
        f"- {entry['memory']}" for entry in relevant_memories["results"]
    )

    # Generate response with memories
    system_prompt = f"""You are a helpful AI. Answer based on query and memories.
User Memories:
{memories_str}"""

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": message}
    ]
    response = openai_client.chat.completions.create(
        model="gpt-5-mini",
        messages=messages
    )
    assistant_response = response.choices[0].message.content

    # Create new memories
    messages.append({"role": "assistant", "content": assistant_response})
    memory.add(messages, user_id=user_id)

    return assistant_response
```

### Web Crawling for RAG (Crawl4AI pattern)
```python
import asyncio
from crawl4ai import AsyncWebCrawler, BrowserConfig, CrawlerRunConfig, CacheMode
from crawl4ai.content_filter_strategy import PruningContentFilterLXML
from crawl4ai.markdown_generation_strategy import DefaultMarkdownGenerator

async def crawl_page_for_rag(url: str) -> str:
    run_config = CrawlerRunConfig(
        cache_mode=CacheMode.BYPASS,
        markdown_generator=DefaultMarkdownGenerator(
            content_filter=PruningContentFilterLXML(
                threshold=0.48,
                threshold_type="fixed",
                min_word_threshold=0
            )
        ),
    )

    async with AsyncWebCrawler(config=BrowserConfig(headless=True)) as crawler:
        result = await crawler.arun(url=url, config=run_config)
        return result.markdown.fit_markdown
```

### Structured Data Extraction (Crawl4AI)
```python
import asyncio, json
from crawl4ai import AsyncWebCrawler, BrowserConfig, CrawlerRunConfig, CacheMode, JsonCssExtractionStrategy

schema = {
    "name": "Quotes",
    "baseSelector": "div.quote",
    "fields": [
        {"name": "text", "selector": "span.text", "type": "text"},
        {"name": "author", "selector": "small.author", "type": "text"},
        {"name": "tags", "selector": "a.tag", "type": "list", "fields": [{"name": "tag", "type": "text"}]},
    ],
}

async def extract_structured_data(url: str) -> list:
    run_config = CrawlerRunConfig(
        extraction_strategy=JsonCssExtractionStrategy(schema),
        scan_full_page=True,
        scroll_delay=0.5,
        cache_mode=CacheMode.BYPASS,
    )

    async with AsyncWebCrawler(config=BrowserConfig(headless=True)) as crawler:
        result = await crawler.arun(url=url, config=run_config)
        return json.loads(result.extracted_content)
```

### LLM Extraction (Crawl4AI)
```python
import os, asyncio
from pydantic import BaseModel, Field
from crawl4ai import AsyncWebCrawler, CrawlerRunConfig, CacheMode, LLMConfig, LLMExtractionStrategy

class ModelFee(BaseModel):
    model_name: str = Field(..., description="Name of the model.")
    input_fee: str = Field(..., description="Fee for input tokens.")
    output_fee: str = Field(..., description="Fee for output tokens.")

async def extract_with_llm(url: str) -> str:
    run_config = CrawlerRunConfig(
        cache_mode=CacheMode.BYPASS,
        extraction_strategy=LLMExtractionStrategy(
            llm_config=LLMConfig(
                provider="openai/gpt-4o-mini",
                api_token=os.getenv("OPENAI_API_KEY")
            ),
            schema=ModelFee.model_json_schema(),
            extraction_type="schema",
            instruction="Extract every model name with its input and output token fee.",
        ),
    )

    async with AsyncWebCrawler() as crawler:
        result = await crawler.arun(url=url, config=run_config)
        return result.extracted_content
```

### Multi-Agent Team (Conceptual)
```python
from typing import List
import asyncio

class MultiAgentTeam:
    def __init__(self, agents: List[Agent], coordinator: Agent):
        self.agents = agents
        self.coordinator = coordinator

    async def execute(self, task: Task) -> Result:
        # Coordinator breaks down task
        subtasks = await self.coordinator.plan(task)

        # Assign to specialists
        assignments = self.assign_subtasks(subtasks)

        # Execute in parallel
        results = await asyncio.gather(*assignments)

        # Coordinator synthesizes
        return await self.coordinator.synthesize(results)
```

---

## 📊 Comparison Matrix

### Agent Frameworks Comparison

| Feature | Dify | LangFlow | OpenMAIC | awesome-llm-apps |
|---------|------|----------|----------|------------------|
| Visual Builder | ✅ | ✅ | ✅ | ❌ |
| Code Access | Limited | ✅ (Python) | ✅ (TypeScript) | ✅ (varies) |
| Multi-Agent | ✅ | ✅ | ✅ (LangGraph) | ✅ (many examples) |
| RAG Pipeline | ✅ | ✅ | ✅ | ✅ (20+ examples) |
| Memory | Basic | Basic | Session | Varies |
| API | ✅ | ✅ | ✅ | Varies |
| MCP Support | Coming | ✅ | Via skill | ✅ (examples) |
| Self-host | ✅ | ✅ | ✅ | Varies |
| Cloud Option | ✅ | Via partners | Demo available | N/A |
| Specialized Focus | General LLM apps | General workflows | Education | Various domains |

### Agent Memory Comparison

| System | Types | Retrieval | Scalability | Self-host | Cloud |
|--------|-------|-----------|-------------|-----------|-------|
| Mem0 | User, Session, Agent | Semantic + BM25 + Entity + Temporal | 1M+ tokens tested | ✅ | ✅ |
| Dify | Session | Basic | Limited | ✅ | ✅ |
| LangFlow | Session | Basic | Limited | ✅ | ✅ |
| Custom implementations | Varies | Varies | Varies | ✅ | N/A |

---

## 🔑 Key Takeaways for Sangam

### Must-Have Features
1. **Multi-provider LLM support** (like Dify/LangFlow/OpenMAIC)
2. **Visual workflow builder** (like Dify/LangFlow)
3. **Multi-agent orchestration** (like OpenMAIC/LangFlow)
4. **RAG pipeline** (document ingestion to retrieval)
5. **Memory system** (user, session, agent levels like Mem0)
6. **Agent skills/tool system** (like awesome-llm-apps)
7. **API-first design** (all platforms expose APIs)
8. **Self-hosting option** (like Coolify/Dify/LangFlow)

### Advanced Features to Consider
1. **MCP server support** (emerging standard)
2. **Generative UI** (agents that render UI, not just text)
3. **Self-improving agents** (skills that optimize themselves)
4. **Always-on agents** (scheduled/background agents)
5. **Trust/governance layer** (audit trails, verification)
6. **Token optimization** (reduce costs without losing quality)

### Technology Choices
- **Orchestration**: LangGraph (proven in OpenMAIC)
- **Memory**: Mem0 algorithm (state-of-the-art benchmarks)
- **Web data**: Crawl4AI (open-source, LLM-optimized)
- **UI**: React/Next.js (proven in multiple projects)
- **Deployment**: Docker-based with self-hosting

---

*This documentation captures AI/LLM/agent patterns from multiple open-source projects for integration into Sangam.*
