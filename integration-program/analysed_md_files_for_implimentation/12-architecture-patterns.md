# 🏗️ Architecture Patterns: Comprehensive Technical Documentation

> **Archive note (2026-12-07):** Oct-2026 research on third-party projects; a historical research archive, not a Sangam current-state claim.

> **Purpose**: Detailed documentation of system architecture patterns, design principles, scalability approaches, and structural patterns from multiple open-source projects.

> **Source Projects**: OpenMAIC, Coolify, Dify, LangFlow, Mem0, Crawl4AI, agency-agents, n8n, OmniRoute, Hindsight, Keploy

---

## 📚 Table of Contents

1. [Monolith vs Microservices](#monolith-vs-microservices)
2. [Layered Architecture](#layered-architecture)
3. [Event-Driven Architecture](#event-driven-architecture)
4. [Multi-Tenant Architecture](#multi-tenant-architecture)
5. [Plugin/Extension Architecture](#plugin-extension-architecture)
6. [Service-Oriented Architecture](#service-oriented-architecture)
7. [Data Architecture Patterns](#data-architecture-patterns)
8. [Scalability Patterns](#scalability-patterns)
9. [Deployment Architecture](#deployment-architecture)
10. [Code Examples](#code-examples)

---

## Monolith vs Microservices

### Modular Monolith (OpenMAIC Pattern)

**Structure:**
```
OpenMAIC/
├── app/                        # Next.js application (UI + API routes)
├── lib/                        # Core business logic (modular)
│   ├── generation/             # Generation pipeline module
│   ├── orchestration/          # Agent orchestration module
│   ├── playback/               # Playback state machine module
│   ├── ai/                     # AI provider abstraction module
│   ├── audio/                  # Audio/TTS/ASR module
│   ├── media/                  # Media generation module
│   ├── persistence/            # Data persistence module
│   └── ...
├── components/                 # UI components (modular by feature)
├── packages/                   # Shared libraries (npm workspace)
│   ├── @openmaic/dsl/          # Data contract
│   ├── @openmaic/renderer/     # Rendering logic
│   ├── @openmaic/editor/       # Editing logic
│   ├── @openmaic/generation/   # Generation contracts
│   ├── @openmaic/storage/      # Storage abstraction
│   └── ...
├── render-service/             # Separate service for heavy processing
└── skills/                     # Agent skills (extension point)
```

**Characteristics:**
- Single deployment unit
- Internal module boundaries
- Shared database
- Clear separation of concerns
- Easy to develop and deploy
- Can extract services later

**Benefits:**
- Simpler deployment and operations
- Atomic transactions across modules
- Easier debugging and development
- Lower operational overhead

**Trade-offs:**
- Can become harder to scale independently
- Module boundaries need discipline
- Larger codebase to navigate

### Multi-Service Architecture (Coolify Pattern)

**Architecture:**
```
Coolify Platform
├── Management Server (monolith)
│   ├── Dashboard UI
│   ├── API Server
│   ├── SSH Connection Manager
│   ├── Docker Orchestrator
│   └── Configuration Storage
│
└── Deployed Resources (multiple servers)
    ├── Server A (applications)
    │   ├── App Container 1
    │   ├── App Container 2
    │   └── Database Container
    │
    ├── Server B (applications)
    │   ├── App Container 3
    │   └── Cache Container
    │
    └── Server N (specialized)
        ├── GPU Server (AI workloads)
        └── Storage Server (backups)
```

**Characteristics:**
- Central management + distributed resources
- SSH-based server connections
- Docker-based deployments
- Resource isolation
- Horizontal scaling

### Microservice Considerations

**When to split:**
- Different scaling requirements
- Independent deployment needs
- Team autonomy
- Technology diversity
- Fault isolation requirements

**From Hindsight (multi-service example):**
```
hindsight/
├── hindsight-api/           # API service
├── hindsight-cli/           # CLI tool
├── hindsight-control-plane/ # Control plane
├── hindsight-embed/         # Embedding service
├── hindsight-extensions/   # Extension service
├── hindsight-integration-tests/
├── hindsight-integrations/  # Integration service
└── monitoring/              # Monitoring service
```

---

## Layered Architecture

### Common Layering Pattern

**From multiple projects:**

```
┌─────────────────────────────────────────┐
│           Presentation Layer            │
│  (UI, API routes, CLI, webhooks)       │
├─────────────────────────────────────────┤
│           Application Layer             │
│  (Use cases, workflows, orchestration)  │
├─────────────────────────────────────────┤
│            Domain Layer                 │
│  (Business logic, entities, rules)      │
├─────────────────────────────────────────┤
│         Infrastructure Layer            │
│  (Database, external services, etc.)    │
└─────────────────────────────────────────┘
```

### OpenMAIC Layer Implementation

**Presentation Layer:**
- Next.js App Router
- React components
- API routes (/api/*)
- Client-side state (Zustand)

**Application Layer:**
- Generation pipeline (outline → scenes)
- Classroom orchestration
- Agent runtime execution
- Export workflows

**Domain Layer:**
- Course entity
- Scene entity
- Agent entity
- Material entity
- Domain rules and validation

**Infrastructure Layer:**
- PostgreSQL storage
- S3 asset storage
- LLM provider clients
- TTS/ASR providers
- File system operations

### Dependency Flow

**Best practice (from Clean Architecture):**
- Dependencies point inward
- Domain layer has no dependencies
- Application layer depends on domain
- Infrastructure depends on application/domain
- Presentation depends on application

```typescript
// Domain layer (no dependencies)
interface Course {
  id: string;
  title: string;
  topic: string;
  scenes: Scene[];
  // Business rules enforced in domain
}

// Application layer (depends on domain)
class CourseCreationUseCase {
  constructor(
    private courseRepository: CourseRepository,  // Interface
    private outlineGenerator: OutlineGenerator,  // Interface
  ) {}

  async execute(input: CreateCourseInput): Promise<Course> {
    // Application logic orchestrating domain objects
  }
}

// Infrastructure layer (implements interfaces)
class PostgresCourseRepository implements CourseRepository {
  // Implements domain interface with PostgreSQL
}

class LangGraphOutlineGenerator implements OutlineGenerator {
  // Implements domain interface with LangGraph
}
```

---

## Event-Driven Architecture

### Event Processing Patterns

**From various projects:**

```typescript
// Event bus pattern
interface EventBus {
  subscribe(eventType: string, handler: EventHandler): void;
  unsubscribe(eventType: string, handlerId: string): void;
  publish(event: Event): void;
}

class InMemoryEventBus implements EventBus {
  private handlers: Map<string, Set<EventHandler>> = new Map();
  private asyncHandlers: Map<string, Set<AsyncEventHandler>> = new Map();

  subscribe(eventType: string, handler: EventHandler | AsyncEventHandler) {
    const handlers = handler.length === 1 ? this.asyncHandlers : this.handlers;

    if (!handlers.has(eventType)) {
      handlers.set(eventType, new Set());
    }

    handlers.get(eventType)!.add(handler as any);
  }

  async publish(event: Event): Promise<void> {
    const syncHandlers = this.handlers.get(event.type);
    const asyncHandlers = this.asyncHandlers.get(event.type);

    // Execute sync handlers
    if (syncHandlers) {
      for (const handler of syncHandlers) {
        handler(event);
      }
    }

    // Execute async handlers (don't await - fire and forget)
    if (asyncHandlers) {
      for (const handler of asyncHandlers) {
        handler(event).catch(err => console.error('Async handler error:', err));
      }
    }
  }
}
```

### Event Sourcing (from agent runtime patterns)

**From OpenMAIC agent sessions:**

```typescript
// Event-sourced agent session
interface AgentEvent {
  type: string;
  timestamp: Date;
  payload: Record<string, unknown>;
}

interface AgentSession {
  id: string;
  ownerId: string;
  currentState: AgentState;
  events: AgentEvent[];  // Full event history
  currentRevision: number;
}

class EventSourcedSession {
  private events: AgentEvent[] = [];

  async appendEvent(event: Omit<AgentEvent, 'timestamp'>): Promise<void> {
    this.events.push({
      ...event,
      timestamp: new Date(),
    });

    // Apply to state
    this.applyEvent(event);

    // Persist
    await this.saveEvent(event);
  }

  private applyEvent(event: AgentEvent): void {
    switch (event.type) {
      case 'session_started':
        this.currentState = { status: 'running', ...event.payload };
        break;
      case 'task_assigned':
        this.currentState.tasks.push(event.payload.taskId);
        break;
      case 'task_completed':
        this.currentState.tasks = this.currentState.tasks.filter(
          t => t !== event.payload.taskId
        );
        break;
      case 'session_paused':
        this.currentState.status = 'paused';
        break;
      // ... more event types
    }

    this.currentRevision++;
  }

  // Replay from events (for recovery)
  async replay(events: AgentEvent[]): Promise<AgentState> {
    this.currentState = initialState();
    this.events = [];
    this.currentRevision = 0;

    for (const event of events) {
      this.applyEvent(event);
    }

    return this.currentState;
  }
}
```

### Pub/Sub Pattern

**From real-time features:**

```typescript
// Pub/Sub for cross-service communication
interface PubSub {
  publish(channel: string, message: unknown): Promise<void>;
  subscribe(channel: string, handler: MessageHandler): Promise<Subscription>;
  unsubscribe(subscription: Subscription): void;
}

class RedisPubSub implements PubSub {
  constructor(private redis: RedisClient) {}

  async publish(channel: string, message: unknown): Promise<void> {
    await this.redis.publish(channel, JSON.stringify(message));
  }

  async subscribe(channel: string, handler: MessageHandler): Promise<Subscription> {
    const subscriber = this.redis.duplicateAsSubscriber();

    await subscriber.subscribe(channel);

    const subscription: Subscription = {
      channel,
      cancel: () => subscriber.unsubscribe(channel),
    };

    subscriber.on('message', (ch, message) => {
      if (ch === channel) {
        handler(JSON.parse(message));
      }
    });

    return subscription;
  }
}

// Usage
const pubsub = new RedisPubSub(redisClient);

// Publisher
await pubsub.publish('classroom-updates', {
  type: 'scene_changed',
  classroomId: 'abc123',
  sceneId: 'scene456',
  timestamp: Date.now(),
});

// Subscriber
const subscription = await pubsub.subscribe('classroom-updates', (message) => {
  switch (message.type) {
    case 'scene_changed':
      updateUIForScene(message.classroomId, message.sceneId);
      break;
  }
});

// Cleanup
// subscription.cancel();
```

---

## Multi-Tenant Architecture

### Tenant Isolation Strategies

**From OpenMAIC owner scoping:**

```typescript
// Multi-tenant modes
type TenantMode = 'single' | 'shared' | 'anonymous' | 'authenticated';

interface TenantContext {
  mode: TenantMode;
  id: string;
  email?: string;
}

// Database-level isolation (per-tenant tables/DBs)
// - Highest isolation
// - More expensive (N databases)
// - Complex migrations

// Schema-level isolation (per-tenant schemas)
// - Good isolation
// - Shared database instance
// - Manageable migrations

// Row-level isolation (tenant_id column)
// - Simplest
// - Shared resources
// - Risk of cross-tenant data leaks
// - Most common for SaaS

// OpenMAIC uses row-level with multiple modes
interface OwnerScopedEntity {
  ownerId: string;           // Primary owner
  sharedOwnerId?: string;    // For shared team mode
  anonymousOwnerId?: string; // For anonymous mode
}
```

### Tenant Context Resolution

**From OpenMAIC middleware:**

```typescript
async function resolveTenantContext(request: Request): Promise<TenantContext> {
  // 1. Authenticated user (highest priority)
  const user = await authenticateUser(request);
  if (user) {
    return {
      mode: 'authenticated',
      id: user.id,
      email: user.email,
    };
  }

  // 2. Shared team (access code + shared owner)
  const accessCode = request.headers.get('x-access-code');
  if (accessCode && process.env.OWNER_MODE === 'shared') {
    const isValid = await verifyAccessCode(accessCode);
    if (isValid) {
      return {
        mode: 'shared',
        id: process.env.SHARED_OWNER_ID!,
      };
    }
  }

  // 3. Single user mode (all access same owner)
  if (process.env.OWNER_SINGLE_USER === 'true') {
    return {
      mode: 'single',
      id: process.env.SINGLE_OWNER_ID || 'default',
    };
  }

  // 4. Anonymous (per-browser)
  const cookieStore = await cookies();
  let ownerId = cookieStore.get('owner_id')?.value;

  if (!ownerId) {
    ownerId = crypto.randomUUID();
    // Set cookie for future requests
  }

  return {
    mode: 'anonymous',
    id: ownerId,
  };
}
```

### Tenant Data Access

```typescript
// Tenant-aware repository
class TenantAwareRepository<T extends OwnerScopedEntity> {
  constructor(
    private db: Database,
    private tableName: string,
  ) {}

  async findForTenant(tenant: TenantContext, id: string): Promise<T | null> {
    const query = {
      where: {
        id,
        [this.getOwnerColumn(tenant.mode)]: tenant.id,
      },
    };

    return this.db this.tableName.findUnique(query);
  }

  async listForTenant(tenant: TenantContext, options?: ListOptions): Promise<T[]> {
    const query = {
      where: {
        [this.getOwnerColumn(tenant.mode)]: tenant.id,
      },
      ...options,
    };

    return this.db this.tableName.findMany(query);
  }

  async createForTenant(
    tenant: TenantContext,
    data: Omit<T, keyof OwnerScopedEntity>,
  ): Promise<T> {
    const ownerData = this.buildOwnerData(tenant);

    return this.db this.tableName.create({
      data: {
        ...data,
        ...ownerData,
      },
    });
  }

  private getOwnerColumn(mode: TenantMode): string {
    switch (mode) {
      case 'authenticated':
        return 'ownerId';
      case 'shared':
        return 'sharedOwnerId';
      case 'anonymous':
        return 'anonymousOwnerId';
      case 'single':
        return 'ownerId';  // All same
    }
  }

  private buildOwnerData(tenant: TenantContext): Record<string, string> {
    const data: Record<string, string> = {};

    if (tenant.mode === 'authenticated') {
      data.ownerId = tenant.id;
    } else if (tenant.mode === 'shared') {
      data.sharedOwnerId = tenant.id;
    } else if (tenant.mode === 'anonymous') {
      data.anonymousOwnerId = tenant.id;
    } else if (tenant.mode === 'single') {
      data.ownerId = tenant.id;
    }

    return data;
  }
}
```

---

## Plugin/Extension Architecture

### From Agency Agents (Specialized Division)

**Extension points:**
- Agent skills (50+ specialized agents)
- Integration agents (Claude, Cursor, Codex, etc.)
- Domain-specific agents (marketing, sales, engineering, etc.)

**Agent skill structure:**
```
agency-agents/
├── engineering/
│   ├── engineering-frontend-developer.md
│   ├── engineering-backend-architect.md
│   └── ...
├── design/
├── marketing/
├── sales/
├── product/
├── testing/
├── security/
├── support/
├── specialized/
│   ├── agents-orchestrator.md
│   ├── mcp-builder.md
│   ├── document-generator.md
│   └── ...
└─ division.json  # Agent categorization
```

### Plugin System Design

```typescript
// Plugin system
interface Plugin {
  name: string;
  version: string;
  description: string;
  capabilities: PluginCapability[];
  initialize?: (context: PluginContext) => Promise<void>;
  hooks: PluginHooks;
}

interface PluginContext {
  config: Record<string, unknown>;
  logger: Logger;
  services: ServiceRegistry;
  events: EventEmitter;
}

interface PluginHooks {
  // Lifecycle hooks
  onStartup?: () => Promise<void>;
  onShutdown?: () => Promise<void>;

  // Feature hooks
  onClassroomGenerated?: (data: ClassroomGeneratedEvent) => Promise<void>;
  onMemoryAdded?: (data: MemoryAddedEvent) => Promise<void>;
  onUserMessage?: (data: UserMessageEvent) => Promise<void>;

  // Extension points
  customTools?: ToolDefinition[];
  customRoutes?: RouteDefinition[];
  customComponents?: ComponentDefinition[];
}

class PluginManager {
  private plugins: Map<string, Plugin> = new Map();
  private contexts: Map<string, PluginContext> = new Map();

  async load(plugin: Plugin, config: Record<string, unknown>) {
    const context: PluginContext = {
      config,
      logger: this.logger,
      services: this.services,
      events: this.events,
    };

    this.plugins.set(plugin.name, plugin);
    this.contexts.set(plugin.name, context);

    // Initialize if has init function
    if (plugin.initialize) {
      await plugin.initialize(context);
    }

    // Register hooks
    this.registerHooks(plugin);

    this.logger.info(`Plugin loaded: ${plugin.name}`);
  }

  private registerHooks(plugin: Plugin) {
    const context = this.contexts.get(plugin.name)!;

    // Lifecycle hooks
    if (plugin.hooks.onStartup) {
      this.events.on('startup', plugin.hooks.onStartup);
    }

    if (plugin.hooks.onShutdown) {
      this.events.on('shutdown', plugin.hooks.onShutdown);
    }

    // Feature hooks
    if (plugin.hooks.onClassroomGenerated) {
      this.events.on('classroom:generated', plugin.hooks.onClassroomGenerated);
    }

    // Register custom tools
    if (plugin.hooks.customTools) {
      for (const tool of plugin.hooks.customTools) {
        this.toolRegistry.register(tool);
      }
    }

    // Register custom routes
    if (plugin.hooks.customRoutes) {
      for (const route of plugin.hooks.customRoutes) {
        this.router.register(route);
      }
    }
  }

  async unload(name: string) {
    const plugin = this.plugins.get(name);
    if (!plugin) return;

    // Call shutdown hook
    if (plugin.hooks.onShutdown) {
      await plugin.hooks.onShutdown();
    }

    // Cleanup
    this.plugins.delete(name);
    this.contexts.delete(name);

    this.logger.info(`Plugin unloaded: ${name}`);
  }

  getPlugin(name: string): Plugin | undefined {
    return this.plugins.get(name);
  }

  listPlugins(): PluginInfo[] {
    return Array.from(this.plugins.values()).map(p => ({
      name: p.name,
      version: p.version,
      description: p.description,
      capabilities: p.capabilities,
      enabled: true,
    }));
  }
}
```

---

## Service-Oriented Architecture

### Render Service (OpenMAIC)

**Separate service for heavy processing:**

```yaml
# docker-compose.yml
services:
  app:
    # Main application
    build: .
    ports:
      - "3000:3000"
    environment:
      - RENDER_SERVICE_URL=http://render-service:3001

  render-service:
    # Separate video rendering service
    build:
      context: ./render-service
      args:
        - RENDER_MAX_CONCURRENCY=4
    ports:
      - "3001:3001"
    volumes:
      - render-cache:/cache
      - render-projects:/projects
    deploy:
      resources:
        limits:
          cpus: '2.0'
          memory: 4G
```

**Characteristics:**
- Chromium + FFmpeg + Node.js 22
- Isolated container
- Optional capability
- Configurable concurrency
- Fallback available (ZIP download instead of MP4)

### Worker/Queue Pattern

**From various async processing implementations:**

```typescript
// Worker service pattern
class WorkerService {
  private queue: TaskQueue;
  private processors: Map<string, Processor> = new Map();

  registerProcessor(taskType: string, processor: Processor) {
    this.processors.set(taskType, processor);
  }

  async start(concurrency: number = 1) {
    for (let i = 0; i < concurrency; i++) {
      this.spawnWorker(`worker-${i}`);
    }
  }

  private async spawnWorker(id: string) {
    console.log(`Starting worker ${id}`);

    while (true) {
      try {
        const task = await this.queue.dequeue();

        console.log(`Worker ${id} processing task ${task.id}`);

        const processor = this.processors.get(task.type);
        if (!processor) {
          await this.queue.fail(task.id, new Error(`Unknown task type: ${task.type}`));
          continue;
        }

        const result = await processor.process(task);

        await this.queue.complete(task.id, result);

      } catch (error) {
        console.error(`Worker error:`, error);
        await sleep(5000);  // Back off on error
      }
    }
  }
}

// Example processors
workers.registerProcessor('generate_classroom', new ClassroomGenerationProcessor());
workers.registerProcessor('export_video', new VideoExportProcessor());
workers.registerProcessor('transcribe_audio', new AudioTranscriptionProcessor());

// Start with 4 workers
workers.start(4);
```

### API Gateway Pattern

**Considerations for Sangam:**
- Single entry point for all services
- Authentication at gateway
- Rate limiting at gateway
- Request routing
- Load balancing
- SSL termination

**Can be implemented with:**
- Reverse proxy (nginx, traefik)
- API gateway service
- Load balancer with routing

---

## Data Architecture Patterns

### Database Selection

**From multiple projects:**

| Use Case | Recommended | Examples |
|----------|-------------|----------|
| Primary application data | PostgreSQL | OpenMAIC, Coolify, Dify, LangFlow |
| Document storage | PostgreSQL JSONB / MongoDB | OpenMAIC (JSONB) |
| Caching | Redis | Various projects |
| Vector search | Qdrant / Pinecone / pgvector | Mem0, RAG implementations |
| File storage | S3 / local filesystem | OpenMAIC (PostgreSQL or S3) |
| Real-time data | Redis Pub/Sub / WebSocket | Real-time features |

### Storage Abstraction

**From OpenMAIC storage package:**

```typescript
// @openmaic/storage - Pluggable storage
interface StorageProvider {
  // Documents
  saveDocument(ownerId: string, doc: Document): Promise<StoredDocument>;
  getDocument(id: string): Promise<StoredDocument | null>;
  listDocuments(ownerId: string): Promise<StoredDocument[]>;
  deleteDocument(id: string): Promise<void>;

  // Assets (images, audio, video)
  uploadAsset(ownerId: string, file: FileInfo): Promise<Asset>;
  getAsset(assetId: string): Promise<Buffer>;
  getAssetUrl(assetId: string): Promise<string>;
  deleteAsset(assetId: string): Promise<void>;

  // Runtime data
  saveRuntimeRecord(record: RuntimeRecord): Promise<void>;
  getRuntimeRecords(ownerId: string): Promise<RuntimeRecord[]>;
}

// Implementations
class PostgresStorageProvider implements StorageProvider {
  // Store documents and assets in PostgreSQL (bytea for assets)
}

class S3StorageProvider implements StorageProvider {
  // Store assets in S3, metadata in PostgreSQL
}

class BrowserStorageProvider implements StorageProvider {
  // Store in browser IndexedDB (for embedders)
}
```

### Data Flow Patterns

**Request flow:**
```
Client Request
    ↓
[Authentication Middleware]
    ↓
[Authorization Check]
    ↓
[Request Validation]
    ↓
[Application Logic]
    ↓
[Data Access Layer]
    ↓
[Database/External Service]
    ↓
[Response Formatting]
    ↓
Client Response
```

**Async job flow:**
```
Request to Start Job
    ↓
[Validate Request]
    ↓
[Create Job Record (pending)]
    ↓
[Add to Queue]
    ↓
[Return Job ID + Status URL]

Queue Processing
    ↓
[Dequeue Job]
    ↓
[Update Status (processing)]
    ↓
[Execute Task]
    ↓
[Update Status (completed/failed)]
    ↓
[Store Result]
```

---

## Scalability Patterns

### Horizontal Scaling

**From Coolify (multi-server):**

```
┌─────────────────────────────────────────┐
│          Load Balancer / DNS             │
└─────────────────┬───────────────────────┘
                  │
    ┌─────────────┼─────────────┐
    │             │             │
┌───▼───┐   ┌────▼────┐   ┌───▼───┐
│Server 1│   │Server 2 │   │Server N│
│        │   │         │   │        │
│ App 1  │   │ App 3   │   │ App 5  │
│ App 2  │   │ App 4   │   │ DB     │
│ DB     │   │         │   │        │
└────────┘   └─────────┘   └────────┘
```

### Caching Strategy

**From various projects:**

```typescript
// Cache strategies
interface CacheStrategy {
  get(key: string): Promise<CachedValue | null>;
  set(key: string, value: unknown, ttl?: number): Promise<void>;
  delete(key: string): Promise<void>;
  invalidate pattern?: string): Promise<void>;
}

class MultiLevelCache implements CacheStrategy {
  private l1Cache: MemoryCache;    // Fast, small
  private l2Cache: RedisCache;     // Medium speed, larger

  async get(key: string): Promise<CachedValue | null> {
    // Try L1 first
    let value = await this.l1Cache.get(key);
    if (value) return value;

    // Try L2
    value = await this.l2Cache.get(key);
    if (value) {
      // Populate L1
      await this.l1Cache.set(key, value, ttlShort);
      return value;
    }

    return null;
  }

  async set(key: string, value: unknown, ttl?: number) {
    const ttlL1 = ttl ? Math.min(ttl, 60) : 60;  // L1 shorter TTL
    const ttlL2 = ttl || 3600;  // L2 longer TTL

    await this.l1Cache.set(key, value, ttlL1);
    await this.l2Cache.set(key, value, ttlL2);
  }

  async invalidate(pattern: string) {
    // L1: can't pattern match, need to track keys
    await this.l1Cache.invalidateByPattern(pattern);

    // L2: Redis supports pattern matching
    await this.l2Cache.invalidateByPattern(pattern);
  }
}
```

### Backpressure Handling

**From async processing:**

```typescript
// Queue with backpressure
class BackpressureQueue {
  private queue: Task[] = [];
  private maxSize: number;
  private waitingConsumers: Set<Consumer> = new Set();

  constructor(maxSize: number = 1000) {
    this.maxSize = maxSize;
  }

  async enqueue(task: Task): Promise<void> {
    if (this.queue.length >= this.maxSize) {
      // Queue full - wait for space
      await this.waitForSpace();
    }

    this.queue.push(task);
    this.notifyConsumers();
  }

  async dequeue(): Promise<Task> {
    if (this.queue.length === 0) {
      // Queue empty - wait for task
      return this.waitForTask();
    }

    return this.queue.shift()!;
  }

  private async waitForSpace(): Promise<void> {
    return new Promise(resolve => {
      const check = () => {
        if (this.queue.length < this.maxSize) {
          resolve();
        } else {
          this.waitingConsumers.add({ resolve });
        }
      };
      check();
    });
  }

  private notifyConsumers(): void {
    // Notify waiting consumers that space is available
    for (const consumer of this.waitingConsumers) {
      if (this.queue.length < this.maxSize) {
        consumer.resolve();
        this.waitingConsumers.delete(consumer);
      }
    }
  }
}
```

---

## Deployment Architecture

### Docker-Based Deployment

**Standard pattern:**

```yaml
# docker-compose.yml
version: '3.8'

services:
  app:
    build:
      context: .
      dockerfile: Dockerfile
      args:
        - NODE_ENV=production
    ports:
      - "${PORT:-3000}:${PORT:-3000}"
    environment:
      - NODE_ENV=production
      - DATABASE_URL=${DATABASE_URL}
      - REDIS_URL=${REDIS_URL}
    env_file:
      - .env.production
    volumes:
      - app_data:/app/data
      - /app/node_modules
    depends_on:
      postgres:
        condition: service_healthy
      redis:
        condition: service_started
    restart: unless-stopped
    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:3000/health"]
      interval: 30s
      timeout: 10s
      retries: 3
      start_period: 40s

  postgres:
    image: postgres:16-alpine
    environment:
      - POSTGRES_USER=${DB_USER}
      - POSTGRES_PASSWORD=${DB_PASSWORD}
      - POSTGRES_DB=${DB_NAME}
    volumes:
      - postgres_data:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U ${DB_USER}"]
      interval: 10s
      timeout: 5s
      retries: 5
    restart: unless-stopped

  redis:
    image: redis:7-alpine
    volumes:
      - redis_data:/data
    command: redis-server --appendonly yes
    healthcheck:
      test: ["CMD", "redis-cli", "ping"]
      interval: 10s
      timeout: 5s
      retries: 5
    restart: unless-stopped

volumes:
  app_data:
  postgres_data:
  redis_data:
```

### Multi-Environment Deployment

**From Coolify:**

- Development environment (local Docker)
- Staging environment (separate server)
- Production environment (multiple servers option)
- Environment-specific configuration
- Separate databases per environment
- Domain/HTTPS per environment

### Zero-Downtime Deployment

**Strategies:**
1. **Blue-green deployment**
   - Run new version alongside old
   - Switch traffic when ready
   - Quick rollback if needed

2. **Rolling update**
   - Update instances one at a time
   - Maintain capacity during update
   - Health checks ensure readiness

3. **Canary deployment**
   - Route small % of traffic to new version
   - Gradually increase if healthy
   - Monitor metrics during rollout

---

## System Design Principles

### From Project Analysis

**1. Start Simple**
- Begin with modular monolith
- Extract services when needed
- Don't over-engineer early

**2. Design for Observability**
- Structured logging
- Metrics collection
- Distributed tracing (when needed)
- Health endpoints

**3. Build for Failure**
- Timeout everywhere
- Retry with backoff
- Circuit breakers
- Graceful degradation

**4. Security by Default**
- Validate all input
- Authenticate all requests
- Authorize all access
- Encrypt sensitive data

**5. Configuration Management**
- Environment-based config
- Secrets separate from config
- Validation at startup
- Sensible defaults

**6. Testing Strategy**
- Unit tests for logic
- Integration tests for boundaries
- E2E tests for critical paths
- Performance tests for key operations

**7. Extensibility**
- Plugin/extension points
- Provider abstractions
- Hook systems
- API-first design

---

## Code Examples

### Modular Monolith Structure
```typescript
// apps/web (Next.js frontend + API)
apps/web/
├── src/
│   ├── app/                    # Next.js App Router
│   ├── components/             # UI components
│   ├── lib/
│   │   ├── auth/               # Authentication
│   │   ├── db/                 # Database access
│   │   └── validations/        # Input validation
│   └── ...

// packages/shared (shared code)
packages/shared/
├── src/
│   ├── types/                  # Shared TypeScript types
│   ├── utils/                  # Shared utilities
│   └── ...

// packages/domain (domain logic)
packages/domain/
├── src/
│   ├── entities/               # Domain entities
│   ├── services/               # Domain services
│   ├── repositories/           # Repository interfaces
│   └── ...

// packages/infrastructure (implementations)
packages/infrastructure/
├── src/
│   ├── db/                     # Database implementations
│   ├── ai/                     # AI provider implementations
│   ├── storage/                # Storage implementations
│   └── ...

// services/worker (background processing)
services/worker/
├── src/
│   ├── processors/             # Task processors
│   ├── queue/                  # Queue management
│   └── ...
```

### Health Check Endpoint
```typescript
// app/api/health/route.ts
import { NextResponse } from 'next/server';
import { db } from '@/lib/db';
import { redis } from '@/lib/redis';

export async function GET() {
  const checks = {
    database: await checkDatabase(),
    redis: await checkRedis(),
    diskSpace: await checkDiskSpace(),
  };

  const allHealthy = Object.values(checks).every(c => c.healthy);

  return NextResponse.json({
    status: allHealthy ? 'healthy' : 'degraded',
    timestamp: new Date().toISOString(),
    uptime: process.uptime(),
    version: process.env.npm_package_version,
    checks: {
      database: {
        status: checks.database.healthy ? 'ok' : 'error',
        latency_ms: checks.database.latency,
        ...checks.database.details,
      },
      redis: {
        status: checks.redis.healthy ? 'ok' : 'error',
        latency_ms: checks.redis.latency,
        ...checks.redis.details,
      },
      diskSpace: {
        status: checks.diskSpace.healthy ? 'ok' : 'warning',
        free_gb: checks.diskSpace.freeGB,
      },
    },
  }, {
    status: allHealthy ? 200 : 503,
  });
}

async function checkDatabase(): Promise<HealthCheckResult> {
  const start = Date.now();

  try {
    await db.query('SELECT 1');
    return {
      healthy: true,
      latency: Date.now() - start,
      details: { connections: await getConnectionCount() },
    };
  } catch (error) {
    return {
      healthy: false,
      latency: Date.now() - start,
      details: { error: error.message },
    };
  }
}

async function checkRedis(): Promise<HealthCheckResult> {
  const start = Date.now();

  try {
    const pong = await redis.ping();
    return {
      healthy: pong === 'PONG',
      latency: Date.now() - start,
    };
  } catch (error) {
    return {
      healthy: false,
      latency: Date.now() - start,
      details: { error: error.message },
    };
  }
}

async function checkDiskSpace(): Promise<HealthCheckResult> {
  const fs = require('fs');
  const path = require('path');

  const stats = await fs.promises.stat(path.resolve(__dirname, '../../..'));

  // Check if at least 1GB free (adjust as needed)
  const healthy = stats.blocks * stats.blksize > 1024 * 1024 * 1024;

  return {
    healthy,
    details: {
      freeGB: Math.round(stats.blocks * stats.blksize / (1024 * 1024 * 1024)),
    },
  };
}

interface HealthCheckResult {
  healthy: boolean;
  latency?: number;
  details?: Record<string, unknown>;
}
```

### Configuration Validation
```typescript
// lib/config/validation.ts
import { z } from 'zod';
import { parseYaml } from './yaml';

// Configuration schemas
const databaseConfigSchema = z.object({
  type: z.enum(['postgres', 'mysql', 'sqlite']),
  host: z.string().optional(),
  port: z.number().min(1).max(65535).optional(),
  database: z.string().optional(),
  username: z.string().optional(),
  password: z.string().optional(),
  connectionString: z.string().optional(),
});

const providerConfigSchema = z.object({
  preset: z.enum(['openai', 'anthropic', 'gemini', 'azure', 'bedrock', 'custom', 'local']),
  apiKey: z.string().optional(),
  baseUrl: z.string().url().optional(),
  models: z.array(z.string()).optional(),
  config: z.record(z.string(), z.unknown()).optional(),
});

const serverConfigSchema = z.object({
  providers: z.record(z.string(), providerConfigSchema),
  slots: z.record(z.string(), z.union([
    z.string(),
    z.object({
      model: z.string().optional(),
      api: z.enum(['completions', 'responses']).optional(),
      thinking: z.object({
        effort: z.enum(['low', 'medium', 'high']).optional(),
      }).optional(),
      enabled: z.boolean().optional(),
    }),
  ])),
  capabilities: z.record(z.string(), z.boolean()).optional(),
  accessCode: z.string().min(16).optional(),
  ownerMode: z.enum(['single', 'shared', 'anonymous']).optional(),
  sharedOwnerId: z.string().optional(),
});

// Load and validate
export async function loadServerConfig(
  yamlPath: string,
  env: NodeJS.ProcessEnv,
): Promise<z.infer<typeof serverConfigSchema>> {
  const yamlContent = await fs.readFile(yamlPath, 'utf-8');
  const raw = parseYaml(yamlContent);

  // Substitute environment variables
  const substituted = substituteEnvVars(raw, env);

  // Validate
  const result = serverConfigSchema.safeParse(substituted);

  if (!result.success) {
    const errors = result.error.errors.map(e => ({
      path: e.path.join('.'),
      message: e.message,
    }));

    throw new ConfigValidationError('Server configuration invalid', errors);
  }

  // Additional validation
  validateProviderReferences(result.data);

  return result.data;
}

function validateProviderReferences(config: z.infer<typeof serverConfigSchema>): void {
  for (const [slotName, slotValue] of Object.entries(config.slots)) {
    let providerName: string;

    if (typeof slotValue === 'string') {
      // Format: "provider:model" or just "provider"
      const parts = slotValue.split(':');
      providerName = parts[0];
    } else if (slotValue.model) {
      // Format: { model: "provider:model" }
      const parts = slotValue.model.split(':');
      providerName = parts[0];
    } else {
      continue;
    }

    if (!config.providers[providerName]) {
      throw new ConfigValidationError(
        `Slot "${slotName}" references unknown provider "${providerName}"`
      );
    }
  }
}
```

### Circuit Breaker
```typescript
// lib/circuit-breaker.ts
interface CircuitState {
  failures: number;
  lastFailure: number;
  openUntil: number;
}

class CircuitBreaker {
  private state: CircuitState = {
    failures: 0,
    lastFailure: 0,
    openUntil: 0,
  };

  private readonly failureThreshold: number;
  private readonly resetTimeout: number;
  private readonly halfOpenMaxRequests: number;
  private halfOpenRequests: number = 0;

  constructor(
    failureThreshold = 5,
    resetTimeoutMs = 60000,
    halfOpenMaxRequests = 3,
  ) {
    this.failureThreshold = failureThreshold;
    this.resetTimeout = resetTimeoutMs;
    this.halfOpenMaxRequests = halfOpenMaxRequests;
  }

  allowRequest(): boolean {
    const now = Date.now();

    // Closed - allow requests
    if (this.state.openUntil <= now && this.state.failures < this.failureThreshold) {
      return true;
    }

    // Open - reject requests
    if (this.state.openUntil > now) {
      return false;
    }

    // Half-open - allow limited requests
    if (this.halfOpenRequests < this.halfOpenMaxRequests) {
      this.halfOpenRequests++;
      return true;
    }

    return false;
  }

  recordSuccess(): void {
    this.state.failures = 0;
    this.halfOpenRequests = 0;
    this.state.openUntil = 0;
  }

  recordFailure(): void {
    this.state.failures++;
    this.state.lastFailure = Date.now();

    if (this.state.failures >= this.failureThreshold) {
      this.state.openUntil = Date.now() + this.resetTimeout;
      this.halfOpenRequests = 0;
    }
  }

  getState(): 'closed' | 'open' | 'half_open' {
    const now = Date.now();

    if (this.state.openUntil > now) {
      return 'open';
    }

    if (this.state.failures > 0 && this.state.openUntil <= now) {
      return 'half_open';
    }

    return 'closed';
  }
}

// Usage wrapper
async function withCircuitBreaker<T>(
  breaker: CircuitBreaker,
  operation: () => Promise<T>,
  name: string,
): Promise<T> {
  if (!breaker.allowRequest()) {
    throw new CircuitBreakerOpenError(name, breaker.getState());
  }

  try {
    const result = await operation();
    breaker.recordSuccess();
    return result;
  } catch (error) {
    breaker.recordFailure();
    throw error;
  }
}

// Example usage
const apiBreaker = new CircuitBreaker(5, 60000);

async function callExternalApi() {
  return withCircuitBreaker(apiBreaker, () =>
    fetch('https://api.example.com/data').then(r => r.json())
  , 'external-api');
}
```

---

## 📊 Architecture Comparison

| Aspect | Modular Monolith | Microservices | Multi-Service |
|--------|------------------|---------------|---------------|
| **Complexity** | Low-Medium | High | Medium-High |
| **Deployment** | Single unit | Independent | Central + distributed |
| **Scaling** | Vertical + horizontal | Per-service | Per-resource |
| **Database** | Shared | Per-service | Shared/separate |
| **Transactions** | ACID | Eventual/ Saga | Depends |
| **Communication** | Direct calls | Network (sync/async) | SSH + API |
| **Team structure** | Single team | Per-service teams | Central + deploy teams |
| **Best for** | Most startups, initial phases | Large orgs, diverse needs | PaaS, deployment platforms |

---

## 🔑 Key Takeaways for Sangam

### Initial Architecture
1. **Start with modular monolith** (proven in OpenMAIC, others)
2. **Clear module boundaries** (domain-driven)
3. **Single database initially** (PostgreSQL)
4. **Extract services when needed** (heavy processing, scaling)

### Key Architectural Decisions
1. **Multi-tenant from start** (owner scoping like OpenMAIC)
2. **Async processing for heavy tasks** (queue + workers)
3. **Provider abstractions** (AI, storage, etc.)
4. **Plugin/extension system** (skills, integrations)
5. **API-first** (REST + MCP for AI agents)

### Operational Considerations
1. **Docker-based deployment** (standard across projects)
2. **Health checks** (essential for orchestration)
3. **Logging and metrics** (observability)
4. **Configuration validation** (fail fast on bad config)
5. **Database migrations** (version-controlled schema changes)

### Scalability Approach
1. **Horizontal scaling** when needed (Coolify pattern)
2. **Caching strategy** (multi-level where appropriate)
3. **Queue-based backpressure** (handle load spikes)
4. **Circuit breakers** (protect against cascading failures)

---

*This documentation captures architecture patterns from multiple open-source projects for integration into Sangam.*
