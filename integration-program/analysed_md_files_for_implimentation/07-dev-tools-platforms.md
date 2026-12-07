# 🛠️ Developer Tools/Platforms: Comprehensive Technical Documentation

> **Archive note (2026-12-07):** Oct-2026 research on third-party projects; a historical research archive, not a Sangam current-state claim.

> **Purpose**: Detailed documentation of developer tools, platform architectures, IDE integrations, CLI tools, deployment systems, and development infrastructure from multiple open-source projects.

> **Source Projects**: Coolify, Dify, LangFlow, OpenMAIC, Mem0, Hindsight, Keploy, claw-code, OmniRoute, Overmind, OpenWebUI, agency-agents, spec-kit, graphify

---

## 📚 Table of Contents

1. [Deployment Platforms](#deployment-platforms)
2. [IDE & Editor Integration](#ide--editor-integration)
3. [CLI Tools](#cli-tools)
4. [Development Infrastructure](#development-infrastructure)
5. [Platform Architecture Patterns](#platform-architecture-patterns)
6. [Configuration Management](#configuration-management)
7. [Tool Installation & Distribution](#tool-installation--distribution)
8. [Code Examples](#code-examples)

---

## Deployment Platforms

### Coolify (Self-Hosted PaaS)

**Purpose**: Open-source alternative to Heroku, Netlify, Vercel

**Core Capabilities:**
- Deploy any application (GitHub, GitLab, Bitbucket, Gitea)
- Build with Nixpacks, Railpack, Dockerfile, Docker Compose, prebuilt images
- Run 300+ one-click services (databases, tools)
- Automated deployments on Git push
- Pull request previews
- Custom domains with automatic HTTPS
- Reverse proxies and health checks
- Multiple server management
- Container terminals
- Database and storage backups
- Scheduled tasks
- Environment variables and secrets
- Notifications
- API, CLI, MCP, and dashboard access
- Team-based access controls

**Architecture:**
```
┌─────────────────────────────────────────────────────────────┐
│                      Coolify Platform                        │
├─────────────────────────────────────────────────────────────┤
│  Management Server                                           │
│  ├── Dashboard (Next.js)                                     │
│  ├── API Server                                               │
│  ├── SSH Connection Manager                                  │
│  ├── Docker Orchestration                                    │
│  └── Configuration Storage                                   │
├─────────────────────────────────────────────────────────────┤
│  Deployed Servers (one or more)                             │
│  ├── Application Containers                                  │
│  ├── Database Containers (300+ services)                    │
│  ├── Network Configuration                                   │
│  ├── Storage Volumes                                         │
│  └── Resource Monitoring                                     │
└─────────────────────────────────────────────────────────────┘
```

**Installation:**
```bash
curl -fsSL https://cdn.coollabs.io/coolify/install.sh | bash
```

**Deployment Options:**
- Single server (Coolify + resources on one machine)
- Multiple servers (Coolify on one, resources on others)
- Coolify Cloud (managed option)

### Dify (LLM App Development Platform)

**Purpose**: Open-source LLM app development platform

**Deployment:**
```bash
cd dify
cd docker
cp .env.example .env
docker compose up -d
```

**Access:** http://localhost/install

**Requirements:**
- CPU >= 2 Core
- RAM >= 4 GiB

**Features:**
- Visual workflow builder
- Model management (hundreds of LLMs)
- Prompt IDE
- RAG pipeline
- Agent sandbox
- LLMOps monitoring
- Backend-as-a-Service APIs

**Deployment Options:**
- Self-hosted (Docker Compose)
- Dify Cloud
- Enterprise (SSO, RBAC, SLAs)

### LangFlow (Visual AI Builder)

**Purpose**: Platform for building and deploying AI agents and workflows

**Desktop Installation:**
```bash
# Download from langflow.org/desktop
# Windows and macOS available
```

**Python Installation:**
```bash
uv pip install langflow -U
uv run langflow run  # http://127.0.0.1:7860
```

**Docker:**
```bash
docker run -p 7860:7860 langflowai/langflow:latest
```

**Features:**
- Visual builder interface
- Source code access (Python)
- Interactive playground
- Multi-agent orchestration
- API deployment
- MCP server deployment
- JSON export
- Observability integrations

### OpenMAIC (Educational Platform)

**Purpose**: Multi-agent interactive classroom platform

**Prerequisites:**
- Node.js >= 22.19
- pnpm >= 10
- PostgreSQL 16

**Development Setup:**
```bash
git clone https://github.com/THU-MAIC/OpenMAIC.git
cd OpenMAIC
pnpm install
pnpm db:up  # Start PostgreSQL
pnpm dev    # Start development
```

**Production Build:**
```bash
pnpm build && DATABASE_URL=postgres://... pnpm start
```

**Docker Deployment:**
```bash
cp .env.example .env.local
# Edit .env.local with API keys
docker compose up --build
```

**Key Configuration:**
- `openmaic.yml` - Provider and slot configuration
- `.env.local` - API keys, secrets
- PostgreSQL required for server-side persistence

### Mem0 (Memory Layer)

**Purpose**: Intelligent memory layer for AI assistants

**Library (pip):**
```bash
pip install mem0ai
```

**Self-Hosted Server:**
```bash
cd server && make bootstrap
# Or:
cd server && docker compose up -d  # http://localhost:3000
```

**Cloud Platform:**
1. Sign up at app.mem0.ai
2. Use SDK or API keys
3. Import from OSS if needed

**CLI:**
```bash
npm install -g @mem0/cli
mem0 init
mem0 add "Prefers dark mode"
mem0 search "What does Alice prefer?"
```

**Agent Signup (5 seconds):**
```bash
npm install -g @mem0/cli
mem0 init --agent --agent-caller claude-code
mem0 add "I am using mem0"
mem0 search "am I using mem0"
```

### Hindsight (AI Observability)

**Purpose**: AI system observability and monitoring platform

**Structure:**
```
hindsight/
├── hindsight-api/           # API service
├── hindsight-cli/           # CLI tool
├── hindsight-control-plane/ # Control plane
├── hindsight-embed/         # Embedding service
├── hindsight-extensions/   # Extensions
├── hindsight-integration-tests/
├── hindsight-integrations/  # Integrations
├── monitoring/              # Monitoring
└── ...
```

### Keploy (API Testing)

**Purpose**: API testing and mocking platform

**Language:** Go

**Structure:**
```
keploy/
├── cli/                     # CLI tool
├── pkg/                     # Packages
├── tests/                   # Tests
├── tools/                   # Tools
└── ...
```

---

## IDE & Editor Integration

### Coding Agent Integrations

**Supported Tools (from multiple projects):**

| Tool | Integration Method | Notes |
|------|-------------------|-------|
| Claude Code | Install script, skills | Primary support in many projects |
| Cursor | Install script, skills | Full support |
| Codex | Install script, skills | Growing support |
| OpenCode | Install script | ~119 agent limit |
| Gemini CLI | Install script | Supported |
| Windsurf | Install script | Supported |
| Aider | Install script | Supported |
| VS Code | Extensions | Various |
| Antigravity | Install script | Supported |
| Kimi | Install script | Supported |
| Hermes | Install script | Supported |
| Vibe | Install script | Supported |
| DeepSeek | Skills | Supported |
| Osaurus | Install script | Supported |

### Installation Script Pattern (Agency Agents)

```bash
#!/bin/bash
# scripts/install.sh

# Install all agents to Claude Code
./scripts/install.sh --tool claude-code

# Install specific division
./scripts/install.sh --tool claude-code --division engineering

# Install specific agents
./scripts/install.sh --tool cursor --agent frontend-developer,ui-designer

# Interactive wizard
./scripts/install.sh  # Pick tools + teams

# List available
./scripts/install.sh --list teams
./scripts/install.sh --list agents
```

**Multi-tool installation:**
```bash
# Generate integration files for all tools
./scripts/convert.sh

# Install interactively
./scripts/install.sh

# Target specific tool
./scripts/install.sh --tool antigravity
./scripts/install.sh --tool gemini-cli
./scripts/install.sh --tool opencode
./scripts/install.sh --tool copilot
./scripts/install.sh --tool openclaw
./scripts/install.sh --tool cursor
./scripts.install.sh --tool aider
./scripts.install.sh --tool windsurf
./scripts.install.sh --tool kimi
./scripts.install.sh --tool codex
./scripts.install.sh --tool osaurus
./scripts.install.sh --tool hermes
./scripts.install.sh --tool vibe
./scripts.install.sh --tool dsh
```

### Skills Installation Pattern

**Standard skills installation:**
```bash
# From GitHub repo
npx skills add tt-a1i/archify -g

# Specific skill
npx skills add https://github.com/mem0ai/mem0 --skill mem0

# From local path
npx skills add ./path/to/skill
```

**Skill categories:**
- Reference skills (always on, load knowledge)
- Pipeline skills (run on demand, execute workflows)

### OpenMAIC Skill Integration

**Purpose:** Generate classrooms from messaging apps or IDE

**Supported workbenches:**
- OpenClaw
- Codex
- DeepSeek
- WorkBuddy
- And more

**Installation:**
```bash
# OpenClaw
clawhub install openmaic

# Other workbenches
# Import skills/openmaic/ folder
```

**Configuration:**
```json
{
  "skills": {
    "entries": {
      "openmaic": {
        "config": {
          "accessCode": "sk-xxx",  // Hosted mode
          "repoDir": "/path/to/OpenMAIC",  // Self-hosted
          "url": "http://localhost:3000"
        }
      }
    }
  }
}
```

### MCP (Model Context Protocol) Integration

**From multiple projects:**

**MCP Server Deployment:**
```bash
# Connect Claude Code to MCP server
claude mcp add --transport http crawl4ai https://api.crawl4ai.com/mcp \
  --header "Authorization: Bearer $CRAWL4AI_KEY"
```

**LangFlow MCP:**
- Deploy flows as MCP servers
- Turn workflows into tools for MCP clients

**Dify MCP:**
- Marketplace tools
- MCP server connections
- Custom API tools

**Crawl4AI MCP:**
- Cloud or self-hosted
- Scrape, search, extract through MCP

---

## CLI Tools

### Crawl4AI CLI (`crwl`)

```bash
# Page as Markdown
crwl https://news.ycombinator.com -o markdown

# Deep crawl, breadth first, max 10 pages
crwl https://docs.crawl4ai.com --deep-crawl bfs --max-pages 10

# Ask question about page (needs LLM key)
crwl https://www.example.com/products -q "Extract all product prices"
```

### Mem0 CLI

```bash
# Install
npm install -g @mem0/cli  # or: pip install mem0-cli

# Initialize
mem0 init

# Add memory
mem0 add "Prefers dark mode and vim keybindings" --user-id alice

# Search
mem0 search "What does Alice prefer?" --user-id alice
```

**Agent mode:**
```bash
mem0 init --agent --agent-caller claude-code
mem0 add "I am using mem0"
mem0 search "am I using mem0"
```

### VoiceStudio CLI

**Installation:**
```bash
# macOS/Linux
curl -fsSL https://voicestudio.sh/install | sh

# Windows PowerShell
irm https://voicestudio.sh/install | iex
```

**Version management:**
```bash
# Specific version
curl -fsSL https://voicestudio.sh/install | sh -s -- --version X.Y.Z

# Build from main
curl -fsSL https://voicestudio.sh/install | sh -s -- --main

# Uninstall
curl -fsSL https://voicestudio.sh/install | sh -s -- --uninstall
```

### Keploy CLI

**Go-based CLI:**
```bash
# Installation varies by platform
# See keploy.sh or GitHub releases
```

### n8n CLI

**n8n provides:**
- Workflow management CLI
- Execution controls
- Configuration management

---

## Development Infrastructure

### Docker-Based Development

**Common pattern across projects:**

```yaml
# docker-compose.yml pattern
version: '3.8'

services:
  app:
    build: .
    ports:
      - "${PORT:-3000}:${PORT:-3000}"
    environment:
      - NODE_ENV=${NODE_ENV:-development}
      - DATABASE_URL=${DATABASE_URL}
      - API_KEY=${API_KEY}
    volumes:
      - .:/app
      - /app/node_modules
    depends_on:
      - database

  database:
    image: postgres:16
    environment:
      - POSTGRES_PASSWORD=${DB_PASSWORD}
    volumes:
      - db_data:/var/lib/postgresql/data
    ports:
      - "5432:5432"

volumes:
  db_data:
```

### Database Setup Patterns

**PostgreSQL (most common):**

From OpenMAIC:
```bash
# Development database
pnpm db:up

# Connection string
DATABASE_URL=postgres://openmaic:openmaic-dev@127.0.0.1:5432/openmaic

# Custom port
OPENMAIC_DB_PORT=5433 pnpm db:up
```

**Database features:**
- Separate Docker project (`openmaic-dev-db`)
- Shared across checkouts
- Own container and volume
- Doesn't interfere with compose stack
- `pnpm db:down` to stop (keeps data)

### Build Systems

**pnpm workspace (OpenMAIC, VoiceStudio):**
```json
// package.json
{
  "private": true,
  "packageManager": "pnpm@10.12.0",
  "scripts": {
    "dev": "pnpm -r run dev",
    "build": "pnpm -r run build",
    "test": "pnpm -r run test"
  },
  "pnpm": {
    "overrides": {},
    "patchedDependencies": {}
  }
}
```

**Turborepo (VoiceStudio):**
```json
// turbo.json
{
  "pipeline": {
    "build": {
      "dependsOn": ["^build"],
      "outputs": [".next/**", "!.next/cache/**", "dist/**"]
    },
    "test": {
      "dependsOn": ["build"]
    },
    "dev": {
      "cache": false
    }
  }
}
```

### Environment Configuration

**Pattern across projects:**

```bash
# .env.example
NODE_ENV=development
DATABASE_URL=postgres://user:pass@localhost:5432/db
API_KEY=your-api-key-here
ACCESS_CODE=your-secret-code

# Copy to .env.local for actual use
cp .env.example .env.local
```

**From OpenMAIC (.env.local):**
```env
# API keys (kept local, referenced in openmaic.yml)
OPENAI_API_KEY=sk-...
ANTHROPIC_API_KEY=sk-ant-...

# Database
DATABASE_URL=postgres://openmaic:openmaic-dev@127.0.0.1:5432/openmaic

# Deployment
ACCESS_CODE=your-secret-code
PERSISTENCE_POSTGRES_PASSWORD=random-password

# Features
NEXT_PUBLIC_PRO_WORKBENCH_ENABLED=true
OPENMAIC_AGENT_RUNTIME_ENABLED=true
```

**From OpenMAIC (openmaic.yml):**
```yaml
providers:
  openai:
    preset: openai
    apiKey: ${OPENAI_API_KEY}
  anthropic:
    preset: anthropic
    apiKey: ${ANTHROPIC_API_KEY}

slots:
  llm: openai:gpt-5.5
  course.outline: anthropic:claude-sonnet-4-6
  tts: minimax
```

**Key pattern:** Credentials in `.env.local`, references in config file via `${VAR}` syntax.

### Development Scripts

**Common patterns:**

```json
// package.json scripts
{
  "scripts": {
    "dev": "next dev",
    "build": "next build",
    "start": "next start",
    "lint": "next lint",
    "test": "vitest",
    "test:e2e": "playwright test",
    "db:up": "docker compose -p openmaic-dev-db up -d",
    "db:down": "docker compose -p openmaic-dev-db down",
    "db:migrate": "drizzle-kit migrate",
    "db:generate": "drizzle-kit generate",
    "db:studio": "drizzle-kit studio"
  }
}
```

---

## Platform Architecture Patterns

### Monorepo Architecture

**OpenMAIC structure:**
```
OpenMAIC/
├── app/                        # Next.js App Router
│   ├── api/                    # API routes
│   ├── classroom/[id]/         # Dynamic routes
│   └── page.tsx
├── lib/                        # Core business logic
│   ├── generation/             # Generation pipeline
│   ├── orchestration/          # LangGraph
│   ├── playback/               # State machine
│   ├── ai/                     # LLM abstraction
│   ├── audio/                  # TTS/ASR
│   ├── media/                  # Image/video
│   └── ...
├── components/                 # React components
│   ├── slide-renderer/
│   ├── scene-renderers/
│   ├── whiteboard/
│   └── ...
├── packages/                   # Shared packages
│   ├── @openmaic/dsl/
│   ├── @openmaic/renderer/
│   ├── @openmaic/editor/
│   ├── @openmaic/generation/
│   ├── @openmaic/storage/
│   └── ...
├── render-service/             # Separate service
├── skills/                     # Agent skills
├── configs/                    # Shared config
└── public/                     # Static assets
```

**Benefits:**
- Shared types and utilities
- Consistent tooling
- Atomic commits across packages
- Single version management

### Multi-Service Architecture

**Coolify pattern:**
```
Coolify Platform
├── Management Server
│   ├── Dashboard
│   ├── API
│   └── Orchestrator
└── Deployed Resources (multiple servers)
    ├── Server 1
    │   ├── App 1
    │   ├── App 2
    │   └── Database
    ├── Server 2
    │   ├── App 3
    │   └── App 4
    └── Server N
```

### Service-Oriented Architecture

**Render Service (OpenMAIC):**
- Separate container/service
- Chromium + FFmpeg + Node 22
- Isolated from main app
- Optional capability
- Configurable concurrency

### Plugin/Extension Architecture

**Hindsight structure:**
```
hindsight/
├── hindsight-extensions/   # Extension system
├── hindsight-integrations/ # Third-party integrations
├── hindsight-embed/        # Embedding provider
└── ...
```

**Agency Agents structure:**
```
agency-agents/
├── engineering/             # Engineering division
├── design/                   # Design division
├── marketing/                # Marketing division
├── sales/                    # Sales division
├── product/                  # Product division
├── testing/                  # Testing division
├── security/                 # Security division
├── support/                  # Support division
├── specialized/             # Specialized agents
└── ...
```

### Configuration Hierarchy

**From OpenMAIC:**
1. `openmaic.yml` - Provider/slot configuration (server)
2. `.env.local` - Secrets and API keys (local only)
3. Runtime settings - User-configurable in app
4. Code defaults - Fallback values

**Security considerations:**
- Credentials never in config file
- Config validated at startup
- Invalid config fails loudly
- Force-off switches for capabilities

---

## Configuration Management

### YAML Configuration (OpenMAIC pattern)

**Benefits:**
- Human-readable
- Supports comments
- Validation at startup
- Variable substitution (`${VAR}`)
- Hierarchical structure

**Example:**
```yaml
providers:
  openai:
    preset: openai
    apiKey: ${OPENAI_API_KEY}
  anthropic:
    preset: anthropic
    apiKey: ${ANTHROPIC_API_KEY}
  custom:
    preset: custom
    baseUrl: https://api.example.com/v1
    apiKey: ${CUSTOM_API_KEY}
    models: [model-1, model-2]

slots:
  llm: openai:gpt-5.5
  course.outline: anthropic:claude-sonnet-4-6
  tts: minimax
  asr: funasr
  image: minimax

# Capability control
capabilities:
  imageGeneration:
    enabled: true
  videoGeneration:
    enabled: false  # Force off
  webSearch:
    enabled: true
```

### Environment Variable Patterns

**From multiple projects:**

**Required variables:**
```bash
# OpenMAIC
DATABASE_URL=postgres://...

# Coolify
COOLIFY_DOMAIN=coolify.example.com
DATABASE_URL=postgres://...

# Dify
NEXTAUTH_URL=http://localhost:3000
DATABASE_URL=postgres://...
```

**Optional variables:**
```bash
# Feature flags
NEXT_PUBLIC_PRO_WORKBENCH_ENABLED=true

# Configuration
ACCESS_CODE=secret
PERSISTENCE_SHARED_OWNER_ID=team-123

# External services
S3_BUCKET=my-bucket
S3_REGION=us-east-1
```

### Configuration Validation

**Pattern (OpenMAIC):**
```typescript
// Validate configuration at startup
function validateConfig(config: ServerConfig): ValidationResult {
  const errors: string[] = [];

  // Check required fields
  if (!config.providers) {
    errors.push('providers is required');
  }

  // Validate each provider
  for (const [name, provider] of Object.entries(config.providers)) {
    if (!provider.apiKey && !isLocalProvider(provider)) {
      errors.push(`Provider ${name} requires apiKey or local baseUrl`);
    }
  }

  // Validate slots reference valid providers
  for (const [slot, value] of Object.entries(config.slots)) {
    const [providerName, modelName] = parseSlotValue(value);
    if (!config.providers[providerName]) {
      errors.push(`Slot ${slot} references unknown provider ${providerName}`);
    }
  }

  return {
    valid: errors.length === 0,
    errors,
  };
}
```

---

## Tool Installation & Distribution

### Skill Distribution (npx skills pattern)

**From multiple projects:**

```bash
# Install global skill
npx skills add tt-a1i/archify -g

# Install specific skill
npx skills add https://github.com/mem0ai/mem0 --skill mem0

# Install from path
npx skills add ./skills/openmaic

# List installed skills
npx skills list
```

### Package Distribution

**npm:**
```bash
# Publish package
npm publish

# Install
npm install package-name

# Global CLI
npm install -g @mem0/cli
```

**PyPI:**
```bash
# Publish
pip install build twine
python -m build
twine upload dist/*

# Install
pip install package-name
pip install mem0ai[nlp]
```

**GitHub Releases:**
```bash
# Download from releases page
# Or use installation script
curl -fsSL https://example.com/install | sh
```

### Agent Installation (Agency Agents pattern)

**Desktop app (Agency Agents App):**
- macOS, Linux, Windows
- Browse entire roster
- Install with click
- Auto-update

**Homebrew (macOS):**
```bash
brew install --cask msitarzewski/agency-agents/agency-agents
```

**Manual installation:**
```bash
# Copy agents to Claude Code directory
cp engineering/*.md ~/.claude/agents/

# Then activate in sessions
# "Hey Claude, activate Frontend Developer mode..."
```

---

## Code Examples

### Docker Compose Setup (Coolify pattern)
```yaml
# docker-compose.yml
version: '3.8'

services:
  coolify:
    image: coolify/server:latest
    container_name: coolify
    restart: unless-stopped
    ports:
      - "${COOLIFY_PORT:-3000}:3000"
    environment:
      - NODE_ENV=production
      - DATABASE_URL=postgres://coolify:${DB_PASSWORD}@postgres:5432/coolify
      - COOLIFY_DOMAIN=${COOLIFY_DOMAIN:-localhost}
      - CREDENTIALS_COOKIE_SAME_SITE=Lax
      - CREDENTIALS_COOKIE_SECURE=false
    volumes:
      - coolify_data:/app/data
      - /var/run/docker.sock:/var/run/docker.sock
    depends_on:
      postgres:
        condition: service_healthy
    networks:
      - coolify-network

  postgres:
    image: postgres:16-alpine
    container_name: coolify-postgres
    restart: unless-stopped
    environment:
      - POSTGRES_USER=coolify
      - POSTGRES_PASSWORD=${DB_PASSWORD:-changeme}
      - POSTGRES_DB=coolify
    volumes:
      - postgres_data:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U coolify"]
      interval: 10s
      timeout: 5s
      retries: 5
    networks:
      - coolify-network

volumes:
  coolify_data:
  postgres_data:

networks:
  coolify-network:
    driver: bridge
```

### pnpm Workspace Configuration
```yaml
# pnpm-workspace.yaml
packages:
  - 'app'
  - 'lib/*'
  - 'components/*'
  - 'packages/*'
  - '!packages/*/test-fixtures'

# package.json
{
  "name": "openmaic",
  "version": "1.0.0",
  "private": true,
  "scripts": {
    "dev": "pnpm --filter app dev",
    "build": "pnpm -r run build",
    "build:app": "pnpm --filter app build",
    "db:up": "docker compose -p openmaic-dev-db -f scripts/db/docker-compose.yml up -d",
    "db:down": "docker compose -p openmaic-dev-db -f scripts/db/docker-compose.yml down",
    "db:migrate": "pnpm --filter @openmaic/db migrate",
    "db:generate": "pnpm --filter @openmaic/db generate",
    "db:studio": "pnpm --filter @openmaic/db studio",
    "lint": "pnpm --filter './' run lint",
    "typecheck": "pnpm --filter './' run typecheck",
    "test": "pnpm --filter './' run test",
    "test:e2e": "pnpm --filter app run test:e2e"
  },
  "packageManager": "pnpm@10.12.0"
}
```

### Multi-Provider Configuration System
```typescript
// config/provider-config.ts
import { z } from 'zod';

// Provider schema
const providerSchema = z.object({
  preset: z.enum(['openai', 'anthropic', 'gemini', 'azure', 'bedrock', 'custom', ...]),
  apiKey: z.string().optional(),
  baseUrl: z.string().optional(),
  models: z.array(z.string()).optional(),
  config: z.record(z.string(), z.unknown()).optional(),
});

// Slot schema
const slotSchema = z.object({
  model: z.string().optional(),
  api: z.enum(['completions', 'responses']).optional(),
  thinking: z.object({
    effort: z.enum(['low', 'medium', 'high']).optional(),
  }).optional(),
  enabled: z.boolean().optional(),
});

// Full config schema
export const serverConfigSchema = z.object({
  providers: z.record(z.string(), providerSchema),
  slots: z.record(z.string(), z.union([z.string(), slotSchema])),
  capabilities: z.record(z.string(), z.boolean()).optional(),
  accessCode: z.string().optional(),
  ownerMode: z.enum(['single', 'shared', 'anonymous']).optional(),
});

// Load config
export function loadConfig(
  yamlPath: string,
  env: Record<string, string>
): ServerConfig {
  const yamlContent = fs.readFileSync(yamlPath, 'utf-8');
  const rawConfig = parseYaml(yamlContent);

  // Substitute environment variables
  const config = substituteEnvVars(rawConfig, env);

  // Validate
  const result = serverConfigSchema.safeParse(config);
  if (!result.success) {
    throw new ConfigValidationError(result.error);
  }

  return result.data;
}

// Substitute ${VAR} patterns
function substituteEnvVars(obj: unknown, env: Record<string, string>): unknown {
  if (typeof obj === 'string') {
    return obj.replace(/\$\{(\w+)\}/g, (_, varName) => {
      return env[varName] || obj; // Keep original if not found
    });
  }

  if (Array.isArray(obj)) {
    return obj.map(item => substituteEnvVars(item, env));
  }

  if (obj && typeof obj === 'object') {
    return Object.fromEntries(
      Object.entries(obj).map(([key, value]) => [
        key,
        substituteEnvVars(value, env),
      ])
    );
  }

  return obj;
}
```

### Agent Skill System
```typescript
// skills/skill-system.ts
interface Skill {
  name: string;
  description: string;
  version: string;
  entryPoint: string;
  handlers: SkillHandler[];
  config?: SkillConfig;
}

interface SkillHandler {
  name: string;
  description: string;
  parameters: z.ZodSchema;
  handler: (params: Record<string, unknown>, context: SkillContext) => Promise<SkillResult>;
}

interface SkillContext {
  userId?: string;
  workspaceId?: string;
  config: Record<string, unknown>;
  logger: Logger;
}

class SkillRegistry {
  private skills: Map<string, Skill> = new Map();

  register(skill: Skill) {
    this.skills.set(skill.name, skill);
  }

  async execute(
    skillName: string,
    handlerName: string,
    params: Record<string, unknown>,
    context: SkillContext
  ): Promise<SkillResult> {
    const skill = this.skills.get(skillName);
    if (!skill) {
      throw new Error(`Skill ${skillName} not found`);
    }

    const handler = skill.handlers.find(h => h.name === handlerName);
    if (!handler) {
      throw new Error(`Handler ${handlerName} not found in skill ${skillName}`);
    }

    // Validate parameters
    const validatedParams = handler.parameters.parse(params);

    // Execute handler
    return handler.handler(validatedParams, context);
  }

  listSkills(): SkillInfo[] {
    return Array.from(this.skills.values()).map(skill => ({
      name: skill.name,
      description: skill.description,
      version: skill.version,
      handlers: skill.handlers.map(h => ({
        name: h.name,
        description: h.description,
        parameters: h.parameters,
      })),
    }));
  }
}

// Example skill
const openmaicSkill: Skill = {
  name: 'openmaic',
  description: 'Generate interactive classrooms from topics or documents',
  version: '1.0.0',
  entryPoint: './skills/openmaic/SKILL.md',
  handlers: [
    {
      name: 'generate_classroom',
      description: 'Generate a classroom from a topic',
      parameters: z.object({
        topic: z.string().min(1),
        style: z.enum(['lecture', 'workshop', 'interactive', 'deep_dive']).optional(),
        materials: z.array(z.string()).optional(),
        voiceId: z.string().optional(),
      }),
      handler: async (params, context) => {
        const { topic, style, materials, voiceId } = params;

        // Submit generation job
        const job = await submitGenerationJob({
          topic,
          style,
          materials,
          voiceId,
          ownerId: context.userId,
        });

        // Poll for completion
        const result = await pollJobCompletion(job.id);

        return {
          type: 'classroom_generated',
          classroomId: result.classroomId,
          classroomUrl: result.url,
          jobId: job.id,
        };
      },
    },
    {
      name: 'get_classroom',
      description: 'Get classroom details',
      parameters: z.object({
        classroomId: z.string(),
      }),
      handler: async (params, context) => {
        const classroom = await getClassroom(params.classroomId);
        return {
          type: 'classroom_info',
          classroom,
        };
      },
    },
  ],
};
```

### MCP Server Implementation
```typescript
// mcp-server.ts
import { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js';
import { StdioServerTransport } from '@modelcontextprotocol/sdk/server/stdio.js';
import { z } from 'zod';

// Create server
const server = new McpServer({
  name: 'sangam',
  version: '1.0.0',
});

// Tool: Create classroom
server.tool('create_classroom', {
  topic: z.string().min(1, 'Topic is required'),
  style: z.enum(['lecture', 'workshop', 'interactive', 'deep_dive']).optional()
    .describe('Teaching style'),
  includeQuiz: z.boolean().optional()
    .describe('Include quiz scenes'),
  includeInteractive: z.boolean().optional()
    .describe('Include interactive scenes'),
}, async ({ topic, style, includeQuiz, includeInteractive }) => {
  const classroom = await createClassroom({
    topic,
    style: style || 'lecture',
    options: {
      includeQuiz: includeQuiz ?? true,
      includeInteractive: includeInteractive ?? false,
    },
  });

  return {
    content: [
      {
        type: 'text',
        text: JSON.stringify({
          classroomId: classroom.id,
          title: classroom.title,
          url: `/classroom/${classroom.id}`,
          scenes: classroom.scenes.length,
        }, null, 2),
      },
    ],
  };
});

// Tool: Get classroom status
server.tool('get_classroom_status', {
  classroomId: z.string().min(1, 'Classroom ID is required'),
}, async ({ classroomId }) => {
  const classroom = await getClassroom(classroomId);

  if (!classroom) {
    return {
      content: [{ type: 'text', text: `Classroom ${classroomId} not found` }],
      isError: true,
    };
  }

  return {
    content: [
      {
        type: 'text',
        text: JSON.stringify({
          id: classroom.id,
          title: classroom.title,
          status: classroom.status,
          scenes: classroom.scenes.length,
          created: classroom.createdAt,
        }, null, 2),
      },
    ],
  };
});

// Tool: List classrooms
server.tool('list_classrooms', {
  ownerId: z.string().optional()
    .describe('Filter by owner (omit for all accessible)'),
  limit: z.number().min(1).max(100).optional()
    .describe('Maximum number to return'),
}, async ({ ownerId, limit }) => {
  const classrooms = await listClassrooms({
    ownerId,
    limit: limit || 20,
  });

  return {
    content: [
      {
        type: 'text',
        text: JSON.stringify(classrooms, null, 2),
      },
    ],
  };
});

// Start server
async function main() {
  const transport = new StdioServerTransport();
  await server.connect(transport);
  console.error('MCP server running on stdin/stdout');
}

main().catch(console.error);
```

### CLI Tool Structure
```typescript
// cli.ts
#!/usr/bin/env node

import { Command } from 'commander';
import { add } from './commands/add';
import { search } from './commands/search';
import { init } from './commands/init';
import { configure } from './commands/configure';

const program = new Command();

program
  .name('sangam')
  .description('Sangam CLI - All-in-one AI platform CLI')
  .version('1.0.0');

// Initialize
program
  .command('init')
  .description('Initialize Sangam configuration')
  .option('--agent', 'Initialize as agent')
  .option('--agent-caller <caller>', 'Agent caller name', 'unknown')
  .option('--email <email>', 'Initialize with email')
  .action(async (options) => {
    await init(options);
  });

// Add memory
program
  .command('add')
  .description('Add a memory')
  .argument('<memory>', 'Memory text')
  .option('--user-id <id>', 'User ID')
  .option('--session-id <id>', 'Session ID')
  .action(async (memory, options) => {
    await add(memory, options);
  });

// Search memories
program
  .command('search')
  .description('Search memories')
  .argument('<query>', 'Search query')
  .option('--user-id <id>', 'User ID')
  .option('--top-k <n>', 'Number of results', '5')
  .action(async (query, options) => {
    await search(query, options);
  });

// Configure
program
  .command('configure')
  .description('Configure Sangam settings')
  .argument('<key>', 'Setting key')
  .argument('[value]', 'Setting value')
  .action(async (key, value) => {
    await configure(key, value);
  });

program.parse();
```

---

## 📊 Platform Comparison

| Feature | Coolify | Dify | LangFlow | OpenMAIC | Mem0 |
|---------|---------|------|----------|----------|------|
| **Type** | PaaS/Deployment | LLM App Platform | AI Builder | Educational Platform | Memory Layer |
| **Self-host** | ✅ Docker | ✅ Docker | ✅ Docker/Python | ✅ Docker/Pnpm | ✅ Docker/Python |
| **Cloud option** | ✅ Coolify Cloud | ✅ Dify Cloud | Via partners | ✅ Demo site | ✅ Mem0 Platform |
| **Primary tech** | Next.js + Laravel | TypeScript | Python | Next.js + TypeScript | Python |
| **Database** | PostgreSQL/MySQL | PostgreSQL/SQLite | Configurable | PostgreSQL (required) | PostgreSQL + Qdrant |
| **Deployment** | Single/Multi-server | Docker Compose | Docker/Pip/Desktop | Docker/pnpm | Docker/pip |
| **API** | ✅ Full API | ✅ Full API | ✅ API/MCP | ✅ API | ✅ API/SDK |
| **GUI** | ✅ Dashboard | ✅ Web UI | ✅ Visual builder | ✅ Web UI | ✅ Dashboard (self-host) |
| **CLI** | ✅ Limited | ❌ | ❌ | ❌ | ✅ mem0 CLI |
| **LLM Integration** | ❌ | ✅ Core | ✅ Core | ✅ Core | ✅ (uses LLM) |

---

## 🔑 Key Takeaways for Sangam

### Platform Architecture

1. **Start with container-based deployment** (Docker standard)
2. **Support both self-hosted and cloud options**
3. **Use monorepo for related packages**
4. **Separate heavy processing into services**
5. **Design for multi-tenancy from start**

### Developer Experience

1. **CLI for common operations** (init, add, search pattern)
2. **Skills system for extensibility** (npx skills pattern)
3. **IDE integration** (support multiple coding agents)
4. **MCP compatibility** (emerging standard)
5. **Good error messages and validation**

### Configuration

1. **YAML for structured config** (human-readable, hierarchical)
2. **Environment variables for secrets** (never in config files)
3. **Variable substitution** (`${VAR}` pattern)
4. **Validation at startup** (fail fast on bad config)
5. **Sensible defaults** with override capability

### Distribution

1. **npm/pip for libraries**
2. **GitHub releases for binaries**
3. **Installation scripts** (curl | sh pattern)
4. **Homebrew for macOS** (when applicable)
5. **Desktop app option** (Electron for complex tools)

### Infrastructure

1. **PostgreSQL as primary database** (most versatile)
2. **Redis for caching/queues** (when needed)
3. **Docker Compose for local dev**
4. **Environment-based configuration**
5. **Health checks and readiness probes**

---

*This documentation captures developer tools/platform patterns from multiple open-source projects for integration into Sangam.*
