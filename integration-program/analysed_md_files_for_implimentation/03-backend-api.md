# 🔌 Backend/API: Comprehensive Technical Documentation

> **Archive note (2026-12-07):** Oct-2026 research on third-party projects; a historical research archive, not a Sangam current-state claim.

> **Purpose**: Detailed documentation of backend architectures, API design patterns, database systems, and server-side implementations from multiple open-source projects.

> **Source Projects**: Coolify, Dify, LangFlow, OpenMAIC, Mem0, Crawl4AI, MemPalace, Hindsight, Keploy, OmniRoute, Overmind, OpenWebUI

---

## 📚 Table of Contents

1. [Backend Architecture Patterns](#backend-architecture-patterns)
2. [API Design Patterns](#api-design-patterns)
3. [Database Systems](#database-systems)
4. [Authentication & Authorization](#authentication--authorization)
5. [Background Jobs & Async Processing](#background-jobs--async-processing)
6. [File Storage & Media Handling](#file-storage--media-handling)
7. [Monitoring & Observability](#monitoring--observability)
8. [Deployment & Infrastructure](#deployment--infrastructure)
9. [Code Examples](#code-examples)

---

## Backend Architecture Patterns

### Multi-Tenant Architecture (OpenMAIC)

**Purpose**: Support multiple users/owners with isolated data

**Implementation:**
```typescript
// Owner resolution middleware
function resolveOwner(request: Request): Owner {
  // Check authentication
  const user = await authenticate(request);
  if (user) return { type: 'authenticated', id: user.id };

  // Check access code (shared deployments)
  const accessCode = request.headers.get('x-access-code');
  if (accessCode === ACCESS_CODE) {
    return { type: 'shared', id: SHARED_OWNER_ID };
  }

  // Anonymous (per-browser cookie)
  const cookie = request.cookies.get('owner_id');
  if (cookie) return { type: 'anonymous', id: cookie.value };

  // Create new anonymous owner
  const newId = generateOwnerId();
  return { type: 'anonymous', id: newId };
}

// Owner-scoped queries
async function getCourses(owner: Owner) {
  if (owner.type === 'anonymous') {
    return db.courses.where({ owner_id: owner.id });
  }
  // Shared or authenticated get all accessible courses
}
```

**Ownership Modes:**
| Mode | Setting | Behavior |
|------|---------|----------|
| Single user | `OWNER_SINGLE_USER=true` | One library for everyone |
| Shared team | `PERSISTENCE_SHARED_OWNER_ID=id` | One library for team |
| Anonymous | (default) | One library per browser |
| Authenticated | Custom auth methods | One library per user account |

### Monorepo Architecture (OpenMAIC, Coolify)

**OpenMAIC Package Structure:**
```yaml
OpenMAIC/
├── app/                        # Next.js application
├── lib/                        # Core business logic
├── components/                 # React components
├── packages/                   # Shared packages
│   ├── @openmaic/dsl/          # Data contract & validators
│   ├── @openmaic/renderer/     # Slide renderer
│   ├── @openmaic/editor/       # Slide editing
│   ├── @openmaic/importer/     # PPTX importer
│   ├── @openmaic/generation/   # Generation pipeline
│   ├── @openmaic/storage/      # Persistence
│   ├── pptxgenjs/              # PowerPoint generation
│   └── mathml2omml/            # Math conversion
├── render-service/             # Video export service
├── skills/                     # Agent skills
├── configs/                    # Shared config
└── public/                     # Static assets
```

**Coolify Structure:**
```yaml
Coolify/
├── app/                        # Laravel application
│   ├── Http/                   # Controllers, middleware
│   ├── Models/                 # Eloquent models
│   ├── Services/               # Business logic
│   ├── Jobs/                   # Queue jobs
│   └── ...
├── database/                   # Migrations, seeders
├── config/                     # Configuration
├── routes/                     # Route definitions
├── public/                     # Static assets
└── resources/                  # Views, assets
```

### Service-Oriented Architecture

**Render Service (OpenMAIC video export):**
```yaml
# Separate service for video rendering
render-service/
├── Dockerfile
├── package.json
├── src/
│   ├── producer/              # Hyperframes project generation
│   └── ...
```

**Purpose:**
- Chromium + FFmpeg on Node 22
- Isolated from main app
- Optional capability (can degrade to ZIP download)

### Python Backend Services

**MemPalace (Rust + Python):**
```yaml
MemPalace/
├── crates/                     # Rust crates
├── mempalace/                  # Python package
├── deploy/
├── docs/
└── ...
```

**Hindsight (Multi-service):**
```yaml
hindsight/
├── hindsight-api/              # API service
├── hindsight-cli/              # CLI tool
├── hindsight-control-plane/    # Control plane
├── hindsight-embed/            # Embedding service
├── hindsight-extensions/       # Extensions
├── hindsight-integrations/     # Integrations
└── ...
```

---

## API Design Patterns

### REST API Patterns

**OpenMAIC API Structure:**
```typescript
// app/api/ structure
app/api/
├── agent/                      # Agent runtime API
│   ├── routes/                 # Session, event, material, skill control
│   └── ...
├── stages/                     # Course CRUD
│   ├── [id]/                  # Individual course operations
│   └── ...
├── generate/                   # Media generation
│   ├── images/
│   ├── video/
│   ├── tts/
│   └── voice-registration/
├── generate-classroom/         # Async job submission
│   ├── submit/
│   └── status/[jobId]/
├── chat/                       # Multi-agent chat
│   └── stream/                 # SSE endpoint
├── pbl/                        # Project-based learning
├── persistence/                # Embedded persistence service
│   ├── runtime/
│   ├── documents/
│   └── assets/
├── export-video/               # MP4 export
├── materials/                  # Material management
├── quiz-grade/                 # Quiz grading
├── parse-pdf/                  # PDF parsing
├── transcription/              # Audio transcription
└── ...
```

**API Response Patterns:**
```typescript
// Success response
{
  "success": true,
  "data": { ... },
  "meta": {
    "timestamp": "2026-10-11T...",
    "requestId": "abc123"
  }
}

// Error response
{
  "success": false,
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Invalid input",
    "details": { ... }
  }
}

// Async job response
{
  "success": true,
  "jobId": "job_123",
  "status": "processing",
  "statusUrl": "/api/generate-classroom/status/job_123"
}
```

### Streaming API Pattern (SSE)

**OpenMAIC Chat Stream:**
```typescript
// app/api/chat/stream/route.ts
import { NextRequest } from 'next/server';

export const dynamic = 'force-dynamic';

export async function GET(request: NextRequest) {
  const { searchParams } = new URL(request.url);
  const courseId = searchParams.get('courseId');
  const sessionId = searchParams.get('sessionId');

  const stream = new TransformStream();
  const writer = stream.writable.getWriter();

  // Start agent interaction
  const agentSession = await startAgentSession(courseId, sessionId);

  // Stream events
  agentSession.on('event', async (event) => {
    await writer.write(
      new TextEncoder().encode(`data: ${JSON.stringify(event)}\n\n`)
    );
  });

  // Return streaming response
  return new Response(stream.readable, {
    headers: {
      'Content-Type': 'text/event-stream',
      'Cache-Control': 'no-cache',
      'Connection': 'keep-alive',
    },
  });
}
```

**Client consumption:**
```typescript
// EventSource-based consumption
const eventSource = new EventSource('/api/chat/stream?courseId=...');

eventSource.onmessage = (event) => {
  const data = JSON.parse(event.data);
  switch (data.type) {
    case 'agent_message':
      appendMessage(data.content);
      break;
    case 'action':
      executeAction(data.action);
      break;
    case 'scene_change':
      navigateToScene(data.sceneId);
      break;
  }
};
```

### GraphQL Considerations

**Not directly observed in major projects, but:**
- Could be used for complex queries
- Alternative to REST for certain use cases
- Federation for microservices

### WebSocket Patterns

**For real-time features:**
- Live classroom interactions
- Collaborative editing
- Real-time updates
- Presence indicators

### MCP (Model Context Protocol)

**Integration Pattern (from multiple projects):**
```typescript
// MCP server implementation
import { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js';

const server = new McpServer({
  name: 'sangam',
  version: '1.0.0',
});

// Register tools
server.tool('create_course', {
  title: z.string(),
  topic: z.string(),
}, async ({ title, topic }) => {
  const course = await createCourse({ title, topic });
  return {
    content: [{ type: 'text', text: JSON.stringify(course) }],
  };
});

// Start server
const transport = new StdioServerTransport();
await server.connect(transport);
```

**Projects with MCP support:**
- LangFlow (deploy flows as MCP servers)
- Dify (MCP tool integration)
- awesome-llm-apps (multiple MCP agent examples)
- OpenMAIC (skill-based integration)

---

## Database Systems

### PostgreSQL (Primary Choice)

**Projects using PostgreSQL:**
- OpenMAIC (required, with Docker setup)
- Coolify (Laravel + PostgreSQL)
- MemPalace
- Dify (self-hosted)
- LangFlow

**OpenMAIC Database Setup:**
```bash
# Development database
pnpm db:up  # Starts PostgreSQL in Docker

# Connection string
DATABASE_URL=postgres://openmaic:openmaic-dev@127.0.0.1:5432/openmaic

# Production
pnpm db:up --production
```

**Database Features Used:**
- Course storage
- Learner runtime records
- Assets (optionally S3)
- Durable agent sessions
- Session materials
- User skills
- Revision counters
- Freshness events

**Schema Patterns:**
```sql
-- Courses table
CREATE TABLE courses (
  id UUID PRIMARY KEY,
  owner_id UUID NOT NULL,
  title TEXT NOT NULL,
  topic TEXT,
  outline JSONB,
  stages JSONB,
  created_at TIMESTAMPTZ DEFAULT NOW(),
  updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- Agent sessions table
CREATE TABLE agent_sessions (
  id UUID PRIMARY KEY,
  owner_id UUID NOT NULL,
  status TEXT NOT NULL,
  lease_until TIMESTAMPTZ,
  heartbeat_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Revision counters
CREATE TABLE stage_revisions (
  stage_id UUID PRIMARY KEY,
  revision INTEGER DEFAULT 0,
  updated_at TIMESTAMPTZ DEFAULT NOW()
);
```

### Vector Databases (for AI/RAG)

**From Mem0 and RAG implementations:**
- Qdrant (Mem0 default)
- Pinecone
- Weaviate
- Chroma
- Milvus
- Elasticsearch (hybrid search)

**Mem0 Vector Storage:**
```python
from mem0 import Memory

memory = Memory(
    vector_store={
        "provider": "qdrant",
        "config": {
            "host": "localhost",
            "port": 6333,
        }
    }
)
```

### SQLite (Lightweight Options)

**Use cases:**
- Local development
- Simple deployments
- Embedded scenarios

### Redis (Caching/Sessions)

**Common uses across projects:**
- Session storage
- Caching
- Rate limiting
- Pub/sub for real-time

---

## Authentication & Authorization

### Access Code Pattern (OpenMAIC)

**Simple deployment protection:**
```env
# .env.local
ACCESS_CODE=your-secret-code-here
```

```typescript
// middleware.ts
export function middleware(request: Request) {
  const accessCode = request.cookies.get('access_code');
  const expectedCode = process.env.ACCESS_CODE;

  if (!expectedCode) {
    // No code set, no protection
    return NextResponse.next();
  }

  if (accessCode === expectedCode) {
    return NextResponse.next();
  }

  // Show access code prompt
  return NextResponse.redirect(new URL('/access-code', request.url));
}
```

**Important considerations:**
- Code stored in signed HTTP-only cookie (7-day expiry)
- Rate limiting behind trusted proxy
- All API routes gated when code is set

### JWT Patterns

**From various projects:**
```typescript
// Token structure
interface TokenPayload {
  sub: string;           // User/owner ID
  exp: number;           // Expiration
  iat: number;           // Issued at
  scopes?: string[];     // Permissions
}

// Validation
function validateToken(token: string): TokenPayload {
  return jwt.verify(token, SECRET_KEY, {
    algorithms: ['HS256'],
  });
}
```

### API Key Patterns

**From Mem0 CLI:**
```bash
# Agent signup (no email, no OTP)
mem0 init --agent --agent-caller claude-code

# Add memory
mem0 add "I am using mem0"

# Search
mem0 search "am I using mem0"
```

**From Coolify/CSS:**
```bash
# API token generation
curl -X POST https://coolify.io/api/auth/token \
  -H "Authorization: Bearer $USER_TOKEN" \
  -d '{"name": "my-api-token"}'
```

### Multi-Tenant Authorization

**From OpenMAIC owner-scoped routes:**
```typescript
// Stage mutations restricted to owner
async function updateStage(stageId: string, owner: Owner, updates: StageUpdate) {
  const stage = await db.stages.findUnique({
    where: { id: stageId }
  });

  if (stage.owner_id !== owner.id && owner.type !== 'admin') {
    throw new UnauthorizedError('Not your stage');
  }

  return db.stages.update({
    where: { id: stageId },
    data: updates,
  });
}

// Stage reads can use capability token
async function getStage(stageId: string, capabilityToken?: string) {
  if (capabilityToken) {
    const capability = await validateCapabilityToken(capabilityToken);
    if (capability.stageId !== stageId) {
      throw new UnauthorizedError('Invalid capability');
    }
  }
  // ... fetch stage
}
```

---

## Background Jobs & Async Processing

### Async Job Pattern (OpenMAIC)

**Classroom Generation as Async Job:**
```typescript
// Job submission
app.post('/api/generate-classroom/submit', async (req, res) => {
  const { topic, materials } = await req.json();

  const job = await db.jobs.create({
    data: {
      type: 'classroom_generation',
      status: 'pending',
      input: { topic, materials },
    }
  });

  // Start processing (could be queue-based)
  processClassroomGeneration(job.id);

  res.json({
    jobId: job.id,
    statusUrl: `/api/generate-classroom/status/${job.id}`,
  });
});

// Status polling
app.get('/api/generate-classroom/status/:jobId', async (req, res) => {
  const job = await db.jobs.findUnique({
    where: { id: req.params.jobId }
  });

  res.json({
    status: job.status,
    progress: job.progress,
    result: job.status === 'completed' ? job.result : null,
  });
});
```

### Queue Patterns

**From Coolify:**
- Deployment jobs
- Backup jobs
- SSL certificate generation
- Domain validation

**Queue implementation options:**
- Redis-backed queues (Bull, Celery)
- Database-backed queues
- Cloud queues (SQS, etc.)

### Durable Execution (OpenMAIC Agent Runtime)

**Agent session features:**
```typescript
interface AgentSession {
  id: string;
  owner_id: string;
  status: 'running' | 'paused' | 'completed' | 'failed';
  lease_until: Date;
  heartbeat_at: Date;
  checkpoint: AgentState;
}

// Lease-based execution
async function acquireLease(sessionId: string, ttl: number) {
  const updated = await db.agent_sessions.updateMany({
    where: {
      id: sessionId,
      status: 'running',
      lease_until: null,
    },
    data: {
      lease_until: new Date(Date.now() + ttl),
      heartbeat_at: new Date(),
    }
  });

  return updated.count > 0;
}

// Heartbeat
async function heartbeat(sessionId: string) {
  await db.agent_sessions.update({
    where: { id: sessionId },
    data: {
      lease_until: new Date(Date.now() + LEASE_TTL),
      heartbeat_at: new Date(),
    }
  });
}
```

**Features:**
- Resumable after worker restart
- Follow-up instructions during execution
- Replayable event history
- Cancellation support

---

## File Storage & Media Handling

### Storage Abstraction (OpenMAIC)

**Pluggable storage:**
```typescript
// @openmaic/storage package
interface StorageProvider {
  // Documents
  saveDocument(ownerId: string, doc: Document): Promise<StoredDocument>;
  getDocument(id: string): Promise<StoredDocument>;
  listDocuments(ownerId: string): Promise<StoredDocument[]>;

  // Assets
  uploadAsset(ownerId: string, file: File): Promise<Asset>;
  getAssetUrl(assetId: string): Promise<string>;
  deleteAsset(assetId: string): Promise<void>;

  // Runtime data
  saveRuntimeRecord(record: RuntimeRecord): Promise<void>;
  getRuntimeRecords(ownerId: string): Promise<RuntimeRecord[]>;
}

// Implementations
class PostgresStorageProvider implements StorageProvider { ... }
class S3StorageProvider implements StorageProvider { ... }
class BrowserStorageProvider implements StorageProvider { ... }
```

### Media Processing Pipeline (OpenMAIC)

**Supported inputs:**
- PDF
- Word documents
- PowerPoint presentations
- Spreadsheets
- Text files
- Images
- Audio
- Video

**Extraction providers:**
- MinerU (advanced: tables, formulas, OCR)
- FunASR (local speech recognition)
- Lemonade (local AI provider)
- Cloud providers (AliDocMind, etc.)

**Local extraction (ffmpeg/ffprobe):**
```typescript
// Video/audio extraction
async function extractMedia(file: File) {
  // Extract audio transcript
  const transcript = await runFfmpeg(
    ['-i', file.path, '-vn', '-acodec', 'pcm_s16le', '-f', 'wav', '-']
  );

  // Extract keyframes
  const keyframes = await runFfmpeg(
    ['-i', file.path, '-vf', 'fps=1', 'frame_%04d.png']
  );

  return { transcript, keyframes };
}
```

### Video Export Pipeline (OpenMAIC)

**Hyperframes-based rendering:**
```typescript
// Browser generates project
async function exportVideo(classroomId: string) {
  // 1. Generate Hyperframes project in browser
  const project = await generateHyperframesProject(classroomId);

  // 2. Send to render service
  const response = await fetch('/api/export-video/render', {
    method: 'POST',
    body: JSON.stringify({ project }),
  });

  // 3. Poll for completion
  const jobId = await response.json();
  const result = await pollUntilComplete(`/api/export-video/status/${jobId}`);

  // 4. Download
  return result.downloadUrl;
}
```

**Render service:**
- Chromium + FFmpeg
- Node 22
- Isolated container
- Configurable concurrency (`RENDER_MAX_CONCURRENCY`)

---

## Monitoring & Observability

### Logging Patterns

**From Coolify:**
```typescript
// Structured logging
logger.info('Deployment started', {
  deploymentId: deployment.id,
  applicationId: application.id,
  serverId: server.id,
});

logger.error('Deployment failed', {
  deploymentId: deployment.id,
  error: error.message,
  stack: error.stack,
});
```

### Metrics

**From various projects:**
- Request duration
- Error rates
- Queue depths
- Resource usage

### Tracing

**Distributed tracing:**
- Request IDs across services
- Span tracking
- Integration with tracing systems

### LLM Observability (Dify)

**Integrations:**
- Opik
- Langfuse
- Arize Phoenix

**Features:**
- Log analysis
- Performance monitoring
- Prompt iteration
- Dataset management

---

## Deployment & Infrastructure

### Docker-Based Deployment

**Coolify Docker Compose:**
```yaml
# docker-compose.yml
version: '3.8'

services:
  coolify:
    image: coolify/server:latest
    ports:
      - "3000:3000"
    environment:
      - DATABASE_URL=postgres://...
    volumes:
      - coolify_data:/app/data
    depends_on:
      - postgres

  postgres:
    image: postgres:16
    environment:
      - POSTGRES_PASSWORD=...
    volumes:
      - postgres_data:/var/lib/postgresql/data

volumes:
  coolify_data:
  postgres_data:
```

**OpenMAIC Docker Compose:**
```yaml
version: '3.8'

services:
  app:
    build: .
    ports:
      - "3000:3000"
    environment:
      - DATABASE_URL=postgres://openmaic:openmaic-dev@postgres:5432/openmaic
      - ACCESS_CODE=${ACCESS_CODE}
    volumes:
      - openmaic_data:/app/data
    depends_on:
      - postgres

  postgres:
    image: postgres:16
    environment:
      - POSTGRES_PASSWORD=${PERSISTENCE_POSTGRES_PASSWORD}
    volumes:
      - openmaic_postgres:/var/lib/postgresql/data

volumes:
  openmaic_data:
  openmaic_postgres:
```

### Multi-Server Deployment (Coolify)

**Architecture:**
```
┌─────────────────────────────────────────────────────────────┐
│                    Coolify Management Server                 │
│  ┌─────────────────────────────────────────────────────┐    │
│  │  Dashboard & API                                     │    │
│  │  Server Management                                   │    │
│  │  Deployment Orchestration                            │    │
│  └─────────────────────────────────────────────────────┘    │
└─────────────────────────────────────────────────────────────┘
                              │
              ┌───────────────┼───────────────┐
              │               │               │
    ┌─────────▼─────┐ ┌──────▼──────┐ ┌─────▼─────────┐
    │  Server 1     │ │  Server 2   │ │  Server N      │
    │  ┌─────────┐  │ │ ┌─────────┐ │ │ ┌───────────┐ │
    │  │ App 1   │  │ │ │ App 3   │ │ │ │ App 5    │ │
    │  │ App 2   │  │ │ │ App 4   │ │ │ │ Database │ │
    │  │ Database│  │ │ └─────────┘ │ │ └───────────┘ │
    │  └─────────┘  │ └─────────────┘ └───────────────┘
    └───────────────┘
```

### Self-Hosted vs Cloud Options

**Pattern across projects:**

| Project | Self-Hosted | Cloud | Notes |
|---------|-------------|-------|-------|
| Dify | ✅ Docker | ✅ Dify Cloud | Both options |
| LangFlow | ✅ Docker/Python | Via partners | Desktop available |
| Coolify | ✅ Recommended | ✅ Coolify Cloud | Self-host primary |
| OpenMAIC | ✅ Docker/Local | ✅ Demo site | Demo for evaluation |
| Mem0 | ✅ Docker | ✅ Mem0 Platform | Cloud has more features |
| OpenWebUI | ✅ Docker | - | Self-host focus |
| VoiceStudio | ✅ Electron | - | Local-first |

---

## Code Examples

### Database Connection Setup (OpenMAIC pattern)
```typescript
// lib/db/connection.ts
import { Pool } from 'pg';

const pool = new Pool({
  connectionString: process.env.DATABASE_URL,
  max: 20,
  idleTimeoutMillis: 30000,
  connectionTimeoutMillis: 2000,
});

pool.on('error', (err) => {
  console.error('Unexpected error on idle client', err);
  process.exit(-1);
});

export async function query<T>(text: string, params?: unknown[]): Promise<T[]> {
  const start = Date.now();
  const result = await pool.query<T>(text, params);
  const duration = Date.now() - start;

  console.log('Executed query', {
    text: text.substring(0, 100),
    duration,
    rows: result.rowCount,
  });

  return result.rows;
}

export async function getClient() {
  return pool.connect();
}
```

### API Route Handler (Next.js App Router)
```typescript
// app/api/courses/[id]/route.ts
import { NextRequest, NextResponse } from 'next/server';
import { getCourse, updateCourse, deleteCourse } from '@/lib/db/courses';
import { requireOwner } from '@/lib/auth';

export async function GET(
  request: NextRequest,
  { params }: { params: Promise<{ id: string }> }
) {
  try {
    const { id } = await params;
    const owner = await requireOwner(request);
    const course = await getCourse(id, owner);

    if (!course) {
      return NextResponse.json(
        { error: 'Course not found' },
        { status: 404 }
      );
    }

    return NextResponse.json({ course });
  } catch (error) {
    console.error('GET course error:', error);
    return NextResponse.json(
      { error: 'Internal server error' },
      { status: 500 }
    );
  }
}

export async function PATCH(
  request: NextRequest,
  { params }: { params: Promise<{ id: string }> }
) {
  try {
    const { id } = await params;
    const owner = await requireOwner(request);
    const updates = await request.json();

    const course = await updateCourse(id, owner, updates);
    return NextResponse.json({ course });
  } catch (error) {
    console.error('PATCH course error:', error);
    return NextResponse.json(
      { error: error.message || 'Update failed' },
      { status: 400 }
    );
  }
}

export async function DELETE(
  request: NextRequest,
  { params }: { params: Promise<{ id: string }> }
) {
  try {
    const { id } = await params;
    const owner = await requireOwner(request);
    await deleteCourse(id, owner);

    return NextResponse.json({ success: true });
  } catch (error) {
    console.error('DELETE course error:', error);
    return NextResponse.json(
      { error: 'Delete failed' },
      { status: 500 }
    );
  }
}
```

### Background Job Processing
```typescript
// lib/jobs/processor.ts
import { queue } from 'async';
import { db } from '@/lib/db';

const jobQueue = async.queue(async (job: Job) => {
  await processJob(job);
}, {
  concurrency: 5,
  errorHandler: (err, job) => {
    console.error(`Job ${job.id} failed:`, err);
    db.jobs.update({
      where: { id: job.id },
      data: { status: 'failed', error: err.message },
    });
  },
});

async function processJob(job: Job) {
  // Update status
  await db.jobs.update({
    where: { id: job.id },
    data: { status: 'processing' },
  });

  try {
    // Process based on type
    switch (job.type) {
      case 'classroom_generation':
        await generateClassroom(job);
        break;
      case 'video_export':
        await exportVideo(job);
        break;
      case 'material_extraction':
        await extractMaterial(job);
        break;
    }

    // Mark complete
    await db.jobs.update({
      where: { id: job.id },
      data: { status: 'completed', result: job.result },
    });
  } catch (error) {
    throw error; // Will be caught by errorHandler
  }
}

// Submit job
export async function submitJob(type: string, input: Record<string, unknown>) {
  const job = await db.jobs.create({
    data: {
      type,
      status: 'pending',
      input,
    },
  });

  jobQueue.push(job);
  return job.id;
}
```

### SSE Streaming Response
```typescript
// app/api/stream/route.ts
import { NextRequest } from 'next/server';
import { ExecutionEvent } from '@/lib/types';

export async function GET(request: NextRequest) {
  const { searchParams } = new URL(request.url);
  const sessionId = searchParams.get('sessionId');

  if (!sessionId) {
    return new Response('Missing sessionId', { status: 400 });
  }

  // Create transform stream for SSE
  const { readable, writable } = new TransformStream();
  const writer = writable.getWriter();

  // Start async operations
  const execution = await startExecution(sessionId);

  // Stream events
  execution.on('event', async (event: ExecutionEvent) => {
    const payload = `data: ${JSON.stringify(event)}\n\n`;
    await writer.write(new TextEncoder().encode(payload));
  });

  execution.on('complete', async () => {
    await writer.write(new TextEncoder().encode(`data: ${JSON.stringify({ type: 'complete' })}\n\n`));
    await writer.close();
  });

  execution.on('error', async (error) => {
    await writer.write(new TextEncoder().encode(
      `data: ${JSON.stringify({ type: 'error', error: error.message })}\n\n`
    ));
    await writer.close();
  });

  return new Response(readable, {
    headers: {
      'Content-Type': 'text/event-stream',
      'Cache-Control': 'no-cache',
      'Connection': 'keep-alive',
      'X-Accel-Buffering': 'no', // Disable nginx buffering
    },
  });
}
```

### Auth Middleware
```typescript
// middleware.ts
import { NextResponse } from 'next/server';
import type { NextRequest } from 'next/server';

export async function middleware(request: NextRequest) {
  // Paths that don't require auth
  const publicPaths = ['/access-code', '/api/health', '/api/auth/login'];
  if (publicPaths.some(p => request.nextUrl.pathname.startsWith(p))) {
    return NextResponse.next();
  }

  // Check access code cookie
  const accessCode = request.cookies.get('access_code')?.value;
  const expectedCode = process.env.ACCESS_CODE;

  if (!expectedCode) {
    // No code configured, allow all (dev mode)
    return NextResponse.next();
  }

  if (accessCode !== expectedCode) {
    // Redirect to access code page
    return NextResponse.redirect(
      new URL('/access-code', request.url)
    );
  }

  return NextResponse.next();
}

export const config = {
  matcher: ['/((?!_next/static|_next/image|favicon.ico).*)'],
};
```

### Storage Abstraction
```typescript
// lib/storage/provider.ts
import { S3Client, PutObjectCommand, GetObjectCommand } from '@aws-sdk/client-s3';
import { db } from '@/lib/db';

interface Asset {
  id: string;
  owner_id: string;
  filename: string;
  content_type: string;
  size: number;
  storage_type: 'postgres' | 's3';
  storage_path?: string;
  s3_key?: string;
  created_at: Date;
}

interface StorageProvider {
  upload(ownerId: string, file: FileInfo): Promise<Asset>;
  download(assetId: string): Promise<Buffer>;
  getUrl(assetId: string): Promise<string>;
  delete(assetId: string): Promise<void>;
  list(ownerId: string): Promise<Asset[]>;
}

// PostgreSQL storage
class PostgresStorageProvider implements StorageProvider {
  async upload(ownerId: string, file: FileInfo): Promise<Asset> {
    const buffer = await file.toBuffer();

    // Store in database
    const asset = await db.assets.create({
      data: {
        owner_id: ownerId,
        filename: file.name,
        content_type: file.type,
        size: buffer.length,
        storage_type: 'postgres',
        file_data: buffer, // bytea column
      },
    });

    return asset;
  }

  async download(assetId: string): Promise<Buffer> {
    const asset = await db.assets.findUnique({
      where: { id: assetId },
    });

    if (!asset || asset.storage_type !== 'postgres') {
      throw new Error('Asset not found');
    }

    return asset.file_data;
  }

  // ... other methods
}

// S3 storage
class S3StorageProvider implements StorageProvider {
  private s3: S3Client;

  constructor() {
    this.s3 = new S3Client({
      region: process.env.AWS_REGION!,
      credentials: {
        accessKeyId: process.env.AWS_ACCESS_KEY_ID!,
        secretAccessKey: process.env.AWS_SECRET_ACCESS_KEY!,
      },
    });
  }

  async upload(ownerId: string, file: FileInfo): Promise<Asset> {
    const key = `assets/${ownerId}/${crypto.randomUUID()}-${file.name}`;

    await this.s3.send(new PutObjectCommand({
      Bucket: process.env.S3_BUCKET!,
      Key: key,
      Body: await file.toBuffer(),
      ContentType: file.type,
    }));

    const asset = await db.assets.create({
      data: {
        owner_id: ownerId,
        filename: file.name,
        content_type: file.type,
        size: file.size,
        storage_type: 's3',
        s3_key: key,
      },
    });

    return asset;
  }

  async getUrl(assetId: string): Promise<string> {
    const asset = await db.assets.findUnique({
      where: { id: assetId },
    });

    if (!asset || asset.storage_type !== 's3' || !asset.s3_key) {
      throw new Error('Asset not found');
    }

    const command = new GetObjectCommand({
      Bucket: process.env.S3_BUCKET!,
      Key: asset.s3_key,
    });

    const url = await this.s3.getSignedUrl(command, { expiresIn: 3600 });
    return url;
  }

  // ... other methods
}
```

---

## 📊 Technology Stack Comparison

| Component | OpenMAIC | Coolify | Dify | Mem0 | Recommendations |
|-----------|----------|---------|------|------|-----------------|
| **Language** | TypeScript/Next.js | PHP/Laravel | TypeScript | Python | TS for full-stack |
| **Database** | PostgreSQL | PostgreSQL/MySQL | PostgreSQL/SQLite | PostgreSQL/Qdrant | PostgreSQL primary |
| **Cache** | - | Redis | Redis | - | Redis for caching |
| **File Storage** | PostgreSQL/S3 | Local/Disk | Configurable | Configurable | S3 + local fallback |
| **Queue** | Inline/async | Laravel Queue | Celery | - | Redis-backed queue |
| **Real-time** | SSE | WebSockets | WebSocket | - | SSE for simple, WS for complex |
| **Auth** | Access code + custom | Laravel Auth | Multiple options | API keys | JWT + API keys |
| **Deployment** | Docker/TS | Docker/PHP | Docker | Docker/Python | Docker standard |

---

## 🔑 Key Takeaways for Sangam

### Backend Architecture
1. **Start with monolith, design for splitting** (Coolify, OpenMAIC patterns)
2. **PostgreSQL as primary database** (most projects)
3. **Add Redis for caching/queues when needed**
4. **Separate heavy processing into services** (video render, etc.)
5. **Support both self-hosted and cloud deployment**

### API Design
1. **RESTful design with clear resource hierarchies**
2. **Async job pattern for long operations** (generation, exports)
3. **SSE for streaming real-time updates**
4. **Consider MCP for AI agent integration**
5. **Version APIs for backward compatibility**

### Security
1. **Access code for simple deployments**
2. **JWT for authenticated users**
3. **Owner scoping for multi-tenant data**
4. **Capability tokens for delegated access**
5. **Rate limiting on public endpoints**

### Storage
1. **Abstract storage for flexibility** (DB vs S3)
2. **Handle multiple file types**
3. **Process media (transcription, keyframes)**
4. **Support export in multiple formats**

### Deployment
1. **Docker-first deployment**
2. **Environment-based configuration**
3. **Health checks and readiness**
4. **Backup/restore capabilities**
5. **Easy local development setup**

---

*This documentation captures backend/API patterns from multiple open-source projects for integration into Sangam.*
