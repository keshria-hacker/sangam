# 🔗 Integration Patterns: Comprehensive Technical Documentation

> **Archive note (2026-12-07):** Oct-2026 research on third-party projects; a historical research archive, not a Sangam current-state claim.

> **Purpose**: Detailed documentation of integration patterns, interoperability approaches, API communication, service connections, and system integration strategies from multiple open-source projects.

> **Source Projects**: Crawl4AI, Mem0, Dify, LangFlow, OpenMAIC, n8n, awesome-n8n-templates, agency-agents (integrations), open-webui, omniroute, graphify

---

## 📚 Table of Contents

1. [API Integration Patterns](#api-integration-patterns)
2. [Model Context Protocol (MCP)](#model-context-protocol-mcp)
3. [Agent Integration Patterns](#agent-integration-patterns)
4. [Database Integration](#database-integration)
5. [Third-Party Service Integration](#third-party-service-integration)
6. [Real-time Communication](#real-time-communication)
7. [Data Exchange Formats](#data-exchange-formats)
8. [Authentication Integration](#authentication-integration)
9. [Code Examples](#code-examples)

---

## API Integration Patterns

### REST API Integration

**Standard REST pattern from multiple projects:**

```typescript
// Generic REST client
interface ApiClientConfig {
  baseUrl: string;
  apiKey?: string;
  timeout?: number;
  retries?: number;
  retryDelay?: number;
}

class ApiClient {
  private config: ApiClientConfig;
  private cache: Map<string, CachedResponse> = new Map();

  constructor(config: ApiClientConfig) {
    this.config = {
      timeout: 30000,
      retries: 3,
      retryDelay: 1000,
      ...config,
    };
  }

  async request<T>(method: string, path: string, options: RequestOptions = {}): Promise<T> {
    const url = new URL(path, this.config.baseUrl);
    const cacheKey = this.generateCacheKey(method, url, options);

    // Check cache
    if (options.cache !== false) {
      const cached = this.cache.get(cacheKey);
      if (cached && Date.now() - cached.timestamp < cached.ttl) {
        return cached.data as T;
      }
    }

    // Build request
    const fetchOptions: RequestInit = {
      method,
      headers: {
        'Content-Type': 'application/json',
        ...options.headers,
      },
      signal: this.createTimeoutSignal(this.config.timeout),
    };

    if (this.config.apiKey) {
      fetchOptions.headers['Authorization'] = `Bearer ${this.config.apiKey}`;
    }

    if (options.body) {
      fetchOptions.body = JSON.stringify(options.body);
    }

    // Execute with retry
    const response = await this.executeWithRetry(
      () => fetch(url.toString(), fetchOptions),
      options.retries !== undefined ? options.retries : this.config.retries,
    );

    const data = await response.json();

    // Cache successful GET responses
    if (method === 'GET' && response.ok) {
      this.cache.set(cacheKey, {
        data,
        timestamp: Date.now(),
        ttl: this.getTtlFromHeaders(response),
      });
    }

    return data as T;
  }

  // Convenience methods
  async get<T>(path: string, options?: RequestOptions): Promise<T> {
    return this.request<T>('GET', path, options);
  }

  async post<T>(path: string, body?: unknown, options?: RequestOptions): Promise<T> {
    return this.request<T>('POST', path, { ...options, body });
  }

  async put<T>(path: string, body?: unknown, options?: RequestOptions): Promise<T> {
    return this.request<T>('PUT', path, { ...options, body });
  }

  async delete<T>(path: string, options?: RequestOptions): Promise<T> {
    return this.request<T>('DELETE', path, options);
  }
}
```

### Webhook Integration

**From n8n and various projects:**

```typescript
// Webhook receiver
interface WebhookHandler {
  signature?: string;  // For verification
  eventId?: string;    // For idempotency
  eventType?: string;
  timestamp?: number;
  data: unknown;
}

class WebhookService {
  private handlers: Map<string, WebhookHandlerFn> = new Map();
  private processedEvents: Set<string> = new Set();

  register(eventType: string, handler: WebhookHandlerFn) {
    this.handlers.set(eventType, handler);
  }

  async handle(request: Request): Promise<Response> {
    // Verify signature if configured
    const signature = request.headers.get('X-Signature');
    if (signature && this.verifySignature) {
      const body = await request.text();
      if (!this.verifySignature(body, signature)) {
        return Response.json({ error: 'Invalid signature' }, { status: 401 });
      }
    } else {
      // Re-parse body if not verified
      // (would need to cache the text)
    }

    const payload: WebhookHandler = await request.json();

    // Check for duplicate events
    if (payload.eventId) {
      if (this.processedEvents.has(payload.eventId)) {
        return Response.json({ received: true, duplicate: true });
      }
      this.processedEvents.add(payload.eventId);
      // Clean up old event IDs periodically
    }

    // Route to handler
    const handler = this.handlers.get(payload.eventType);
    if (handler) {
      try {
        await handler(payload);
      } catch (error) {
        console.error(`Webhook handler error for ${payload.eventType}:`, error);
        // Don't fail the webhook response, but log
      }
    }

    return Response.json({ received: true });
  }

  async send(url: string, payload: unknown, options?: WebhookSendOptions): Promise<void> {
    const response = await fetch(url, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...(options?.signature ? { 'X-Signature': options.signature } : {}),
        ...(options?.headers || {}),
      },
      body: JSON.stringify(payload),
    });

    if (!response.ok) {
      throw new WebhookSendError(response.status, await response.text());
    }
  }
}
```

### GraphQL Integration

```typescript
// GraphQL client
interface GraphQLRequest {
  query: string;
  variables?: Record<string, unknown>;
  operationName?: string;
}

interface GraphQLResponse<T> {
  data?: T;
  errors?: Array<{ message: string; locations?: Array<{ line: number; column: number }> }>;
}

class GraphQLClient {
  constructor(
    private endpoint: string,
    private headers: Record<string, string> = {}
  ) {}

  async query<T>(request: GraphQLRequest): Promise<T> {
    const response = await fetch(this.endpoint, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...this.headers,
      },
      body: JSON.stringify(request),
    });

    const result: GraphQLResponse<T> = await response.json();

    if (result.errors) {
      throw new GraphQLError(result.errors);
    }

    if (!result.data) {
      throw new GraphQLError([{ message: 'No data returned' }]);
    }

    return result.data;
  }

  // Shorthand methods
  async mutate<T>(mutation: string, variables?: Record<string, unknown>): Promise<T> {
    return this.query<T>({ query: mutation, variables });
  }
}
```

---

## Model Context Protocol (MCP)

### MCP Overview

**From multiple projects adopting MCP:**
- LangFlow: Deploy flows as MCP servers
- Dify: MCP tool integration
- awesome-llm-apps: MCP agent examples
- Crawl4AI: MCP for agents
- OpenMAIC: Skill-based integration

**MCP provides:**
- Standardized tool protocol
- Cross-platform tool sharing
- AI agent interoperability

### MCP Server Implementation

```typescript
// mcp-server.ts
import { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js';
import { StdioServerTransport } from '@modelcontextprotocol/sdk/server/stdio.js';
import { z } from 'zod';

// Create server
const server = new McpServer({
  name: 'sangam-tools',
  version: '1.0.0',
});

// Tool: Search memories
server.tool('search_memories', {
  query: z.string().min(1).describe('Search query'),
  user_id: z.string().optional().describe('Filter by user ID'),
  limit: z.number().min(1).max(20).default(5).describe('Number of results'),
}, async ({ query, user_id, limit }) => {
  const results = await memory.search({
    query,
    user_id,
    limit,
  });

  return {
    content: [
      {
        type: 'text',
        text: JSON.stringify({
          query,
          results: results.map(r => ({
            memory: r.memory,
            score: r.score,
            created: r.created_at,
            tags: r.tags,
          })),
          total: results.length,
        }, null, 2),
      },
    ],
  };
});

// Tool: Add memory
server.tool('add_memory', {
  content: z.string().min(1).describe('Memory content'),
  user_id: z.string().describe('User ID'),
  tags: z.array(z.string()).optional().describe('Memory tags'),
  metadata: z.record(z.string(), z.unknown()).optional().describe('Additional metadata'),
}, async ({ content, user_id, tags, metadata }) => {
  const result = await memory.add({
    content,
    user_id,
    tags,
    metadata,
  });

  return {
    content: [
      {
        type: 'text',
        text: JSON.stringify({
          success: true,
          memory_id: result.id,
          message: 'Memory added successfully',
        }, null, 2),
      },
    ],
  };
});

// Tool: Create classroom
server.tool('create_classroom', {
  topic: z.string().min(1).describe('Classroom topic'),
  style: z.enum(['lecture', 'workshop', 'interactive', 'deep_dive'])
    .optional()
    .describe('Teaching style'),
  duration_minutes: z.number().min(5).max(120).default(30)
    .describe('Expected duration in minutes'),
  include_quiz: z.boolean().default(true).describe('Include quiz scenes'),
  include_interactive: z.boolean().default(false).describe('Include interactive scenes'),
}, async ({ topic, style, duration_minutes, include_quiz, include_interactive }) => {
  const classroom = await classroomService.create({
    topic,
    style: style || 'lecture',
    duration_minutes,
    include_quiz,
    include_interactive,
  });

  return {
    content: [
      {
        type: 'text',
        text: JSON.stringify({
          classroom_id: classroom.id,
          title: classroom.title,
          url: `/classroom/${classroom.id}`,
          status: classroom.status,
          estimated_duration: classroom.estimated_duration_minutes,
        }, null, 2),
      },
    ],
  };
});

// Tool: Generate image
server.tool('generate_image', {
  prompt: z.string().min(10).describe('Image generation prompt'),
  width: z.number().min(256).max(2048).default(1024).describe('Image width'),
  height: z.number().min(256).max(2048).default(1024).describe('Image height'),
  style: z.enum(['vivid', 'natural', 'cinematic']).default('vivid').describe('Image style'),
  negative_prompt: z.string().optional().describe('What to avoid in the image'),
}, async ({ prompt, width, height, style, negative_prompt }) => {
  const images = await imageService.generate({
    prompt,
    width,
    height,
    style,
    negative_prompt,
  });

  return {
    content: [
      {
        type: 'text',
        text: `Generated ${images.length} image(s):\n${images.map((img, i) =>
          `Image ${i + 1}:\n${img.url}\nDimensions: ${img.width}x${img.height}\n`
        ).join('\n')}`,
      },
      ...images.map(img => ({
        type: 'image',
        data: img.base64,
        mimeType: 'image/png',
      })),
    ],
  };
});

// Tool: Web search
server.tool('web_search', {
  query: z.string().min(1).describe('Search query'),
  max_results: z.number().min(1).max(20).default(5).describe('Max results'),
  language: z.string().regex(/^[a-z]{2}(-[A-Z]{2})?$/).optional()
    .describe('Language code (e.g., en, en-US)'),
}, async ({ query, max_results, language }) => {
  const results = await searchService.search({
    query,
    max_results,
    language,
  });

  return {
    content: [
      {
        type: 'text',
        text: JSON.stringify({
          query,
          results: results.map(r => ({
            title: r.title,
            url: r.url,
            snippet: r.snippet,
            published: r.published_at,
          })),
        }, null, 2),
      },
    ],
  };
});

// Tool: Transcribe audio
server.tool('transcribe_audio', {
  audio_data: z.string().describe('Base64 encoded audio data'),
  language: z.string().regex(/^[a-z]{2}$/).optional()
    .describe('Audio language code'),
  timestamps: z.boolean().default(false).describe('Include word timestamps'),
}, async ({ audio_data, language, timestamps }) => {
  const transcript = await asrService.transcribe({
    audio: Buffer.from(audio_data, 'base64'),
    language,
    timestamps,
  });

  return {
    content: [
      {
        type: 'text',
        text: JSON.stringify({
          text: transcript.text,
          duration: transcript.duration,
          language: transcript.detected_language,
          segments: transcript.segments,
        }, null, 2),
      },
    ],
  };
});

// Start server
async function main() {
  const transport = new StdioServerTransport();
  await server.connect(transport);
  console.error('MCP server ready');
}

main().catch(console.error);
```

### MCP Client Integration

```typescript
// mcp-client.ts
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js';

class McpClient {
  private client: Client;
  private transport: StdioClientTransport;

  constructor(serverCommand: string, serverArgs: string[]) {
    this.client = new Client({
      name: 'sangam-client',
      version: '1.0.0',
    });

    this.transport = new StdioClientTransport({
      command: serverCommand,
      args: serverArgs,
    });
  }

  async connect() {
    await this.client.connect(this.transport);

    // List available tools
    const tools = await this.client.listTools();
    console.log('Available tools:', tools.tools.map(t => t.name));
  }

  async callTool(name: string, args: Record<string, unknown>) {
    const result = await this.client.callTool({
      name,
      arguments: args,
    });

    return result;
  }

  async listTools() {
    const tools = await this.client.listTools();
    return tools.tools;
  }
}

// Usage
async function main() {
  const client = new McpClient('node', ['./mcp-server.js']);
  await client.connect();

  // Search memories
  const searchResult = await client.callTool('search_memories', {
    query: 'What projects am I working on?',
    limit: 5,
  });

  console.log('Search results:', searchResult.content[0].text);

  // Create classroom
  const classroomResult = await client.callTool('create_classroom', {
    topic: 'JavaScript Basics',
    style: 'interactive',
    include_quiz: true,
  });

  console.log('Classroom created:', classroomResult.content[0].text);
}

main();
```

---

## Agent Integration Patterns

### Agent Orchestration Integration

**From OpenMAIC/LangFlow/Dify:**

```typescript
// Multi-agent orchestration
interface Agent {
  id: string;
  name: string;
  description: string;
  capabilities: string[];
  execute: (context: AgentContext) => Promise<AgentResult>;
}

interface AgentContext {
  task: Task;
  history: ConversationHistory;
  sharedState: SharedState;
  tools: ToolSet;
}

interface AgentResult {
  output: string;
  actions: Action[];
  nextAgents?: string[];  // Agents to hand off to
  handoverReason?: string;
}

class AgentOrchestrator {
  private agents: Map<string, Agent> = new Map();
  private router: AgentRouter;

  register(agent: Agent) {
    this.agents.set(agent.id, agent);
  }

  async execute(task: Task, initialAgent?: string): Promise<ExecutionResult> {
    const context: AgentContext = {
      task,
      history: [],
      sharedState: {},
      tools: this.getAvailableTools(),
    };

    let currentAgentId = initialAgent || this.router.selectInitialAgent(task, this.agents);
    const executionLog: AgentExecution[] = [];

    const maxHandoffs = 10;
    let handoffCount = 0;

    while (currentAgentId && handoffCount < maxHandoffs) {
      const agent = this.agents.get(currentAgentId);
      if (!agent) throw new Error(`Agent not found: ${currentAgentId}`);

      // Execute agent
      const result = await agent.execute(context);

      executionLog.push({
        agentId: currentAgentId,
        agentName: agent.name,
        input: context,
        output: result,
        timestamp: new Date(),
      });

      // Update context
      context.history.push({
        agent: currentAgentId,
        content: result.output,
      });

      // Apply shared state changes
      if (result.sharedStateUpdates) {
        Object.assign(context.sharedState, result.sharedStateUpdates);
      }

      // Determine next agent
      currentAgentId = result.nextAgents?.[0] ||
                        this.router.selectNextAgent(result, context, this.agents);

      if (currentAgentId) {
        handoffCount++;
        context.history.push({
          type: 'handoff',
          from: agent.id,
          to: currentAgentId,
          reason: result.handoverReason,
        });
      }
    }

    return {
      finalOutput: context.history[context.history.length - 1]?.content,
      executionLog,
      sharedState: context.sharedState,
    };
  }
}
```

### Agent Skills Integration

**From awesome-llm-apps/agency-agents:**

```typescript
// Skill system
interface Skill {
  name: string;
  description: string;
  version: string;
  metadata?: SkillMetadata;
  handlers: SkillHandler[];
}

interface SkillHandler {
  name: string;
  description: string;
  parameters: z.ZodSchema;
  execute: (params: Record<string, unknown>, context: SkillExecutionContext) => Promise<SkillResult>;
}

interface SkillExecutionContext {
  userId: string;
  workspaceId: string;
  config: Record<string, unknown>;
  logger: Logger;
  memory?: MemoryAccessor;
  tools?: ToolSet;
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
    context: SkillExecutionContext
  ): Promise<SkillResult> {
    const skill = this.skills.get(skillName);
    if (!skill) throw new Error(`Skill not found: ${skillName}`);

    const handler = skill.handlers.find(h => h.name === handlerName);
    if (!handler) throw new Error(`Handler not found: ${handlerName}`);

    // Validate parameters
    const validatedParams = handler.parameters.parse(params);

    // Execute
    return handler.execute(validatedParams, context);
  }

  async executeWithAutoRouting(
    intent: string,
    params: Record<string, unknown>,
    context: SkillExecutionContext
  ): Promise<SkillResult> {
    // Determine appropriate skill and handler based on intent
    const routing = this.routeIntent(intent);

    return this.execute(routing.skillName, routing.handlerName, params, context);
  }

  private routeIntent(intent: string): { skillName: string; handlerName: string } {
    // NLP-based routing or keyword matching
    if (intent.includes('classroom') || intent.includes('lesson') || intent.includes('teach')) {
      return { skillName: 'openmaic', handlerName: 'create_classroom' };
    }
    if (intent.includes('memory') || intent.includes('remember') || intent.includes('preference')) {
      return { skillName: 'mem0', handlerName: 'add_memory' };
    }
    if (intent.includes('image') || intent.includes('generate') && intent.includes('picture')) {
      return { skillName: 'image', handlerName: 'generate' };
    }
    // ... more routing
  }
}

// Usage in agent
class AgentWithSkills {
  constructor(
    private skillRegistry: SkillRegistry,
    private llm: LLM,
  ) {}

  async processUserMessage(message: string, context: ChatContext) {
    // Determine if skill needed
    const needsSkill = await this.llm.determineIntent(message);

    if (needsSkill?.skillName) {
      // Execute skill
      const result = await this.skillRegistry.executeWithAutoRouting(
        needsSkill.intent,
        needsSkill.parameters,
        {
          userId: context.userId,
          workspaceId: context.workspaceId,
          config: context.config,
          logger: this.logger,
          memory: this.memory,
        }
      );

      return result.output;
    }

    // Regular chat
    return this.llm.chat(message, context);
  }
}
```

---

## Database Integration

### Multi-Database Support

**From various projects:**

```typescript
// Database abstraction
interface DatabaseConfig {
  type: 'postgres' | 'mysql' | 'sqlite' | 'mongodb' | 'redis';
  host?: string;
  port?: number;
  database?: string;
  username?: string;
  password?: string;
  connectionString?: string;
  options?: Record<string, unknown>;
}

class DatabaseManager {
  private connections: Map<string, DatabaseConnection> = new Map();
  private defaultConnection: string;

  constructor(defaultConnection: string = 'default') {
    this.defaultConnection = defaultConnection;
  }

  async connect(config: DatabaseConfig, name: string = 'default'): Promise<void> {
    const connection = await this.createConnection(config);
    this.connections.set(name, connection);

    if (name === this.defaultConnection) {
      this.defaultConnection = name;
    }
  }

  getConnection(name?: string): DatabaseConnection {
    const connectionName = name || this.defaultConnection;
    const connection = this.connections.get(connectionName);

    if (!connection) {
      throw new Error(`Database connection not found: ${connectionName}`);
    }

    return connection;
  }

  async migrate(config: MigrationConfig, connectionName?: string): Promise<void> {
    const connection = this.getConnection(connectionName);
    await connection.runMigrations(config);
  }
}

// Usage with PostgreSQL (common choice)
const db = new DatabaseManager();
await db.connect({
  type: 'postgres',
  host: process.env.DB_HOST,
  port: parseInt(process.env.DB_PORT || '5432'),
  database: process.env.DB_NAME,
  username: process.env.DB_USER,
  password: process.env.DB_PASSWORD,
}, 'primary');

// Multi-tenant database routing
class TenantDatabaseRouter {
  private tenantConfigs: Map<string, DatabaseConfig> = new Map();

  async route(tenantId: string): Promise<DatabaseConnection> {
    // Check if tenant has dedicated database
    const config = this.tenantConfigs.get(tenantId);

    if (config) {
      // Return or create tenant-specific connection
      return this.getOrCreateTenantConnection(tenantId, config);
    }

    // Use shared database with tenant scoping
    return db.getConnection('shared');
  }
}
```

### Vector Database Integration

**From Mem0 and RAG implementations:**

```python
# Vector store abstraction
from abc import ABC, abstractmethod
from typing import List, Optional

class VectorStore(ABC):
    @abstractmethod
    async def add(
        self,
        collection: str,
        ids: List[str],
        vectors: List[List[float]],
        documents: Optional[List[dict]] = None,
    ) -> None:
        pass

    @abstractmethod
    async def search(
        self,
        collection: str,
        query_vector: List[float],
        limit: int = 10,
        filters: Optional[dict] = None,
    ) -> List[SearchResult]:
        pass

    @abstractmethod
    async def delete(self, collection: str, ids: List[str]) -> None:
        pass

    @abstractmethod
    async def list_collections(self) -> List[str]:
        pass

class QdrantVectorStore(VectorStore):
    def __init__(self, host: str = "localhost", port: int = 6333):
        self.client = QdrantClient(host=host, port=port)

    async def add(
        self,
        collection: str,
        ids: List[str],
        vectors: List[List[float]],
        documents: Optional[List[dict]] = None,
    ) -> None:
        points = []
        for i, (id, vector) in enumerate(zip(ids, vectors)):
            points.append(PointStruct(
                id=id,
                vector=vector,
                payload=documents[i] if documents else {},
            ))

        await self.client.upsert(collection_name=collection, points=points)

    async def search(
        self,
        collection: str,
        query_vector: List[float],
        limit: int = 10,
        filters: Optional[dict] = None,
    ) -> List[SearchResult]:
        response = await self.client.search(
            collection_name=collection,
            query_vector=query_vector,
            limit=limit,
            query_filter=filters,
            with_payload=True,
        )

        return [
            SearchResult(
                id=hit.id,
                vector=hit.vector,
                payload=hit.payload,
                score=hit.score,
            )
            for hit in response
        ]

class MemoryWithVectorStore:
    def __init__(
        self,
        vector_store: VectorStore,
        embedder: Embedder,
        hybrid_search: bool = True,
    ):
        self.vector_store = vector_store
        self.embedder = embedder
        self.hybrid_search = hybrid_search

    async def add_memory(
        self,
        content: str,
        user_id: str,
        metadata: Optional[dict] = None,
    ) -> str:
        # Generate embedding
        embedding = await self.embedder.embed(content)

        # Generate ID
        memory_id = generate_id()

        # Store
        await self.vector_store.add(
            collection=f"memories:{user_id}",
            ids=[memory_id],
            vectors=[embedding],
            documents=[{
                "content": content,
                "metadata": metadata,
                "created_at": datetime.now().isoformat(),
            }],
        )

        return memory_id

    async def search_memories(
        self,
        query: str,
        user_id: str,
        limit: int = 10,
        filters: Optional[dict] = None,
    ) -> List[Memory]:
        # Generate query embedding
        query_embedding = await self.embedder.embed(query)

        # Search
        results = await self.vector_store.search(
            collection=f"memories:{user_id}",
            query_vector=query_embedding,
            limit=limit * 2,  # Get more for re-ranking
            filters=filters,
        )

        # Convert to Memory objects
        memories = [
            Memory(
                id=r.id,
                content=r.payload["content"],
                score=r.score,
                metadata=r.payload.get("metadata", {}),
                created_at=r.payload.get("created_at"),
            )
            for r in results
        ]

        # Re-rank if needed
        if self.hybrid_search and len(memories) > limit:
            memories = self.rerank(memories, query)[:limit]

        return memories
```

---

## Third-Party Service Integration

### Integration Categories from n8n Templates

**Communication services:**
- Email: Gmail, Outlook, SMTP
- Messaging: Slack, Discord, Telegram, WhatsApp
- Social: Twitter, LinkedIn, Instagram

**Storage services:**
- Cloud: Google Drive, Dropbox, OneDrive
- Databases: PostgreSQL, MySQL, MongoDB, Firebase
- Spreadsheets: Google Sheets, Airtable, Notion

**AI/ML services:**
- LLMs: OpenAI, Anthropic, Google, Azure
- Image generation: DALL-E, Stable Diffusion
- Speech: Whisper, TTS providers

**Productivity:**
- CRM: HubSpot, Salesforce
- Project management: Jira, Trello, Asana
- Documentation: Confluence, Notion, Google Docs

### Integration Pattern with Rate Limiting

```typescript
// Rate-limited API client
class RateLimitedClient {
  private rateLimits: Map<string, RateLimitWindow> = new Map();
  private queue: Map<string, TaskQueue> = new Map();

  async request<T>(
    service: string,
    request: ApiRequest,
    rateLimit?: RateLimitConfig,
  ): Promise<T> {
    const serviceKey = service;
    const limitConfig = rateLimit || this.getDefaultRateLimit(service);

    // Check rate limit
    const rateLimit = this.getRateLimit(serviceKey, limitConfig);
    await rateLimit.waitIfLimited();

    // Execute request
    const result = await this.executeRequest(service, request);

    // Record usage
    rateLimit.recordUsage();

    return result;
  }

  private getRateLimit(service: string, config: RateLimitConfig): RateLimitWindow {
    let rateLimit = this.rateLimits.get(service);

    if (!rateLimit) {
      rateLimit = new RateLimitWindow(config);
      this.rateLimits.set(service, rateLimit);
    }

    return rateLimit;
  }
}

class RateLimitWindow {
  private config: RateLimitConfig;
  private tokens: number;
  private lastRefill: number;

  constructor(config: RateLimitConfig) {
    this.config = config;
    this.tokens = config.limit;
    this.lastRefill = Date.now();
  }

  async waitIfLimited(): Promise<void> {
    this.refill();

    if (this.tokens < 1) {
      const waitTime = this.calculateWaitTime();
      await sleep(waitTime);
      this.refill();
    }

    this.tokens--;
  }

  private refill(): void {
    const now = Date.now();
    const elapsed = now - this.lastRefill;
    const refillAmount = (elapsed / 1000) * this.config.rate;

    if (refillAmount > 0) {
      this.tokens = Math.min(
        this.config.limit,
        this.tokens + refillAmount
      );
      this.lastRefill = now;
    }
  }

  private calculateWaitTime(): number {
    const tokensNeeded = 1;
    const tokensPerSecond = this.config.rate;
    return (tokensNeeded / tokensPerSecond) * 1000;
  }

  recordUsage(): void {
    this.tokens = Math.max(0, this.tokens - 1);
  }
}
```

### OAuth Integration

```typescript
// OAuth flow
class OAuthProvider {
  constructor(
    private clientId: string,
    private clientSecret: string,
    private redirectUri: string,
    private authEndpoint: string,
    private tokenEndpoint: string,
    private scopes: string[],
  ) {}

  // Generate authorization URL
  getAuthorizationUrl(state: string, extraParams?: Record<string, string>): string {
    const params = new URLSearchParams({
      client_id: this.clientId,
      redirect_uri: this.redirectUri,
      response_type: 'code',
      scope: this.scopes.join(' '),
      state,
      ...extraParams,
    });

    return `${this.authEndpoint}?${params.toString()}`;
  }

  // Exchange code for token
  async exchangeCode(code: string): Promise<OAuthToken> {
    const response = await fetch(this.tokenEndpoint, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/x-www-form-urlencoded',
      },
      body: new URLSearchParams({
        grant_type: 'authorization_code',
        code,
        redirect_uri: this.redirectUri,
        client_id: this.clientId,
        client_secret: this.clientSecret,
      }),
    });

    if (!response.ok) {
      throw new OAuthError('Token exchange failed', await response.text());
    }

    return response.json();
  }

  // Refresh token
  async refreshToken(refreshToken: string): Promise<OAuthToken> {
    const response = await fetch(this.tokenEndpoint, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/x-www-form-urlencoded',
      },
      body: new URLSearchParams({
        grant_type: 'refresh_token',
        refresh_token: refreshToken,
        client_id: this.clientId,
        client_secret: this.clientSecret,
      }),
    });

    if (!response.ok) {
      throw new OAuthError('Token refresh failed', await response.text());
    }

    return response.json();
  }

  // Make authenticated request
  async request(path: string, token: OAuthToken, options?: RequestOptions): Promise<Response> {
    return fetch(`${this.apiBaseUrl}${path}`, {
      ...options,
      headers: {
        'Authorization': `Bearer ${token.access_token}`,
        'Content-Type': 'application/json',
        ...options?.headers,
      },
    });
  }
}
```

---

## Real-time Communication

### Server-Sent Events (SSE)

**From OpenMAIC and other projects:**

```typescript
// SSE Server
import { ReadableStream } from 'stream/web';

interface SSEEvent {
  id?: string;
  event?: string;
  data: unknown;
  retry?: number;
}

class SSEServer {
  async stream(request: Request, eventGenerator: AsyncGenerator<SSEEvent>): Promise<Response> {
    const stream = new ReadableStream({
      async start(controller) {
        let eventId = 0;

        try {
          for await (const event of eventGenerator) {
            const data = `id: ${++eventId}\n` +
                        (event.event ? `event: ${event.event}\n` : '') +
                        `data: ${JSON.stringify(event.data)}\n\n`;

            controller.enqueue(new TextEncoder().encode(data));

            // Check client disconnection
            if (controller.desiredSize === 0) {
              break;
            }
          }
        } catch (error) {
          console.error('SSE stream error:', error);
        } finally {
          controller.close();
        }
      },
    });

    return new Response(stream, {
      headers: {
        'Content-Type': 'text/event-stream',
        'Cache-Control': 'no-cache',
        'Connection': 'keep-alive',
        'X-Accel-Buffering': 'no',  // Disable nginx buffering
      },
    });
  }
}

// Usage in API route
app.get('/api/stream', async (request: Request) => {
  const url = new URL(request.url);
  const sessionId = url.searchParams.get('sessionId');

  const eventGenerator = eventGeneratorForSession(sessionId);

  return sseServer.stream(request, eventGenerator);
});

// Event generator
async function* eventGeneratorForSession(sessionId: string): AsyncGenerator<SSEEvent> {
  const session = await getSession(sessionId);

  session.on('message', (message) => {
    // This would need to be hooked into the generator somehow
    // In practice, use a queue or callback pattern
  });

  // Yield events as they occur
  while (session.active) {
    const event = await session.nextEvent();
    yield {
      event: event.type,
      data: event.payload,
    };

    if (event.type === 'close') break;
  }
}
```

### WebSocket

```typescript
// WebSocket server
import { WebSocketServer, WebSocket } from 'ws';

interface WebSocketClient {
  ws: WebSocket;
  userId?: string;
  subscriptions: Set<string>;
}

class WebSocketService {
  private wss: WebSocketServer;
  private clients: Map<string, WebSocketClient> = new Map();
  private messageHandlers: Map<string, MessageHandler> = new Map();

  constructor(port: number) {
    this.wss = new WebSocketServer({ port });

    this.wss.on('connection', (ws, req) => {
      const client: WebSocketClient = {
        ws,
        subscriptions: new Set(),
      };

      ws.on('message', (data) => {
        this.handleMessage(client, data);
      });

      ws.on('close', () => {
        this.handleDisconnect(client);
      });

      ws.on('error', (error) => {
        console.error('WebSocket error:', error);
        this.handleDisconnect(client);
      });

      this.clients.set(req.socket.remoteAddress, client);
    });
  }

  subscribe(client: WebSocketClient, channel: string) {
    client.subscriptions.add(channel);

    // Join channel group
    this.joinChannel(channel, client);
  }

  unsubscribe(client: WebSocketClient, channel: string) {
    client.subscriptions.delete(channel);
    this.leaveChannel(channel, client);
  }

  broadcast(channel: string, message: unknown, exclude?: WebSocketClient) {
    const clients = this.getChannelClients(channel);

    for (const client of clients) {
      if (client !== exclude && client.ws.readyState === WebSocket.OPEN) {
        client.ws.send(JSON.stringify(message));
      }
    }
  }

  private handleMessage(client: WebSocketClient, data: Buffer) {
    let message: WebSocketMessage;

    try {
      message = JSON.parse(data.toString());
    } catch {
      client.ws.send(JSON.stringify({ error: 'Invalid JSON' }));
      return;
    }

    const handler = this.messageHandlers.get(message.type);
    if (handler) {
      handler(client, message);
    } else {
      client.ws.send(JSON.stringify({ error: `Unknown message type: ${message.type}` }));
    }
  }

  registerHandler(type: string, handler: MessageHandler) {
    this.messageHandlers.set(type, handler);
  }
}
```

### Real-time Collaboration (CRDT pattern)

```typescript
// Simple CRDT-like collaborative editing
class CollaborativeDocument {
  private document: Map<string, ContentNode> = new Map();
  private revisions: Map<string, Revision> = new Map();
  private clients: Map<string, ClientState> = new Map();

  async applyOperation(
    clientId: string,
    operation: Operation,
  ): Promise<ApplyResult> {
    const client = this.clients.get(clientId);
    if (!client) {
      return { success: false, error: 'Unknown client' };
    }

    // Transform operation against concurrent operations
    const transformedOp = this.transformOperation(operation, client.lastSeenRevision);

    // Apply operation
    const newRevision = this.applyOperationToDocument(transformedOp);

    // Update client state
    client.lastSeenRevision = newRevision.id;

    // Broadcast to other clients
    this.broadcast({
      type: 'operation',
      clientId,
      operation: transformedOp,
      revision: newRevision,
    }, clientId);

    return {
      success: true,
      revision: newRevision,
    };
  }

  private transformOperation(
    operation: Operation,
    againstRevision: string,
  ): Operation {
    // Get operations since client's last revision
    const concurrentOps = this.getConcurrentOperations(againstRevision);

    // Transform against each concurrent operation
    let transformed = operation;
    for (const concurrentOp of concurrentOps) {
      transformed = this.transformAgainst(transformed, concurrentOp);
    }

    return transformed;
  }

  private transformAgainst(op1: Operation, op2: Operation): Operation {
    // OT (Operational Transformation) logic
    // This is simplified - real CRDTs are more complex

    if (op1.type === 'insert' && op2.type === 'insert') {
      if (op1.position > op2.position) {
        return { ...op1, position: op1.position + op2.text.length };
      }
    }

    if (op1.type === 'delete' && op2.type === 'insert') {
      if (op1.position >= op2.position) {
        return { ...op1, position: op1.position + op2.text.length };
      }
    }

    if (op1.type === 'insert' && op2.type === 'delete') {
      if (op1.position > op2.position) {
        const deleteLength = op2.length || op2.text.length;
        return { ...op1, position: Math.max(0, op1.position - deleteLength) };
      }
    }

    return op1;
  }
}
```

---

## Data Exchange Formats

### JSON

**Standard format across all projects:**

```typescript
// JSON schemas for validation
import { z } from 'zod';

// Course schema
const CourseSchema = z.object({
  id: z.string().uuid(),
  title: z.string().min(1).max(200),
  topic: z.string().max(1000).optional(),
  description: z.string().max(2000).optional(),
  style: z.enum(['lecture', 'workshop', 'interactive', 'deep_dive']).optional(),
  status: z.enum(['draft', 'generating', 'ready', 'published']),
  ownerId: z.string(),
  createdAt: z.string().datetime(),
  updatedAt: z.string().datetime(),
  scenes: z.array(SceneSchema).optional(),
});

// Memory schema
const MemorySchema = z.object({
  id: z.string(),
  content: z.string().min(1),
  userId: z.string(),
  sessionId: z.string().optional(),
  tags: z.array(z.string()).optional(),
  metadata: z.record(z.unknown()).optional(),
  score: z.number().min(0).max(1).optional(),
  createdAt: z.string().datetime(),
});

// API response schema
const ApiResponseSchema = z.object({
  success: z.boolean(),
  data: z.unknown().optional(),
  error: z.object({
    code: z.string(),
    message: z.string(),
    details: z.unknown().optional(),
  }).optional(),
  meta: z.object({
    requestId: z.string().uuid(),
    timestamp: z.string().datetime(),
  }).optional(),
});
```

### JSON Lines / NDJSON

**For streaming and logs:**

```typescript
// NDJSON streaming
async function* streamAsNDJSON(dataStream: AsyncIterable<unknown>): AsyncGenerator<string> {
  for await (const item of dataStream) {
    yield JSON.stringify(item) + '\n';
  }
}

// Parse NDJSON stream
async function* parseNDJSON(stream: ReadableStream<string>): AsyncGenerator<unknown> {
  const decoder = new TextDecoder();
  let buffer = '';

  const reader = stream.getReader();

  while (true) {
    const { done, value } = await reader.read();

    if (done) break;

    buffer += decoder.decode(value);

    // Process complete lines
    const lines = buffer.split('\n');
    buffer = lines.pop() || '';  // Keep incomplete line in buffer

    for (const line of lines) {
      if (line.trim()) {
        yield JSON.parse(line);
      }
    }
  }

  // Process remaining buffer
  if (buffer.trim()) {
    yield JSON.parse(buffer);
  }
}
```

### Protocol Buffers (for performance)

```protobuf
// service.proto
syntax = "proto3";

package sangam;

service ClassroomService {
  rpc CreateClassroom(CreateClassroomRequest) returns (Classroom);
  rpc GetClassroom(GetClassroomRequest) returns (Classroom);
  rpc ListClassrooms(ListClassroomsRequest) returns (ListClassroomsResponse);
  rpc GenerateClassroom(GenerateClassroomRequest) returns (stream GenerationProgress);
}

message CreateClassroomRequest {
  string title = 1;
  string topic = 2;
  string style = 3;
}

message Classroom {
  string id = 1;
  string title = 2;
  string topic = 3;
  string style = 4;
  string status = 5;
  int64 created_at = 6;
  repeated Scene scenes = 7;
}

message Scene {
  string id = 1;
  string type = 2;  // slide, quiz, interactive, pbl
  int32 order = 3;
  bytes content = 4;  // Serialized scene content
}

message GenerationProgress {
  string classroom_id = 1;
  string status = 2;
  float progress = 3;
  string current_stage = 4;
  string message = 5;
}
```

---

## Authentication Integration

### API Key Patterns

**From Mem0 CLI and various APIs:**

```typescript
// API key management
interface ApiKey {
  id: string;
  key: string;  // Hashed storage
  name: string;
  ownerId: string;
  scopes: string[];
  created: Date;
  expires: Date | null;
  lastUsed: Date | null;
  active: boolean;
}

class ApiKeyManager {
  async create(ownerId: string, name: string, scopes: string[], expiresIn?: number): Promise<ApiKey> {
    const key = this.generateSecureKey();
    const hashedKey = this.hashKey(key);

    const apiKey = await db.apiKeys.create({
      data: {
        key: hashedKey,
        name,
        ownerId,
        scopes,
        expires: expiresIn ? new Date(Date.now() + expiresIn) : null,
        active: true,
      },
    });

    // Return plaintext key once (for user to save)
    return {
      ...apiKey,
      key,  // Only returned once
    };
  }

  async validate(key: string): Promise<ApiKey | null> {
    const hashedKey = this.hashKey(key);

    const apiKey = await db.apiKeys.findFirst({
      where: {
        key: hashedKey,
        active: true,
        expires: { gt: new Date() },
      },
    });

    if (apiKey) {
      // Update last used
      await db.apiKeys.update({
        where: { id: apiKey.id },
        data: { lastUsed: new Date() },
      });
    }

    return apiKey;
  }

  async revoke(keyId: string): Promise<void> {
    await db.apiKeys.update({
      where: { id: keyId },
      data: { active: false },
    });
  }

  private generateSecureKey(): string {
    // Generate 32 bytes = 256 bits of entropy
    const bytes = crypto.randomBytes(32);
    return `sk_${bytes.toString('hex')}`;
  }

  private hashKey(key: string): string {
    return crypto.createHash('sha256').update(key).digest('hex');
  }
}
```

### Session Management

```typescript
// Session management
interface Session {
  id: string;
  userId: string;
  createdAt: Date;
  expiresAt: Date;
  ipAddress: string;
  userAgent: string;
  data: Record<string, unknown>;  // Session data
}

class SessionManager {
  private cookieName = 'session_id';
  private cookieOptions: CookieOptions = {
    httpOnly: true,
    secure: process.env.NODE_ENV === 'production',
    sameSite: 'lax',
    maxAge: 7 * 24 * 60 * 60,  // 7 days
  };

  async createSession(userId: string, request: Request): Promise<string> {
    const session = await db.sessions.create({
      data: {
        userId,
        createdAt: new Date(),
        expiresAt: new Date(Date.now() + this.cookieOptions.maxAge * 1000),
        ipAddress: request.headers.get('X-Forwarded-For') || 'unknown',
        userAgent: request.headers.get('User-Agent') || 'unknown',
        data: {},
      },
    });

    return session.id;
  }

  async getSession(sessionId: string): Promise<Session | null> {
    const session = await db.sessions.findUnique({
      where: { id: sessionId },
    });

    if (!session) return null;

    if (session.expiresAt < new Date()) {
      await this.destroySession(sessionId);
      return null;
    }

    return session;
  }

  async destroySession(sessionId: string): Promise<void> {
    await db.sessions.delete({
      where: { id: sessionId },
    });
  }

  // Middleware integration
  async authenticateRequest(request: Request): Promise<User | null> {
    const cookieHeader = request.headers.get('Cookie');
    const cookies = parseCookies(cookieHeader);
    const sessionId = cookies[this.cookieName];

    if (!sessionId) return null;

    const session = await this.getSession(sessionId);
    if (!session) return null;

    const user = await db.users.findUnique({
      where: { id: session.userId },
    });

    return user;
  }
}
```

---

## Code Examples

### Complete Integration Service

```typescript
// services/integration-service.ts
import { ApiClient } from './api-client';
import { WebSocketService } from './websocket';
import { MemoryStore } from './memory';
import { EventEmitter } from 'events';

interface IntegrationConfig {
  name: string;
  type: 'rest' | 'graphql' | 'websocket' | 'webhook';
  config: Record<string, unknown>;
  enabled: boolean;
  rateLimit?: RateLimitConfig;
}

class IntegrationService extends EventEmitter {
  private integrations: Map<string, Integration> = new Map();
  private apiClients: Map<string, ApiClient> = new Map();
  private wsServices: Map<string, WebSocketService> = new Map();

  register(config: IntegrationConfig) {
    const integration = new Integration(config);
    this.integrations.set(config.name, integration);

    // Create appropriate client
    switch (config.type) {
      case 'rest':
      case 'graphql':
        const client = new ApiClient({
          baseUrl: config.config.baseUrl,
          apiKey: config.config.apiKey,
          timeout: config.config.timeout,
          retries: config.config.retries,
        });
        this.apiClients.set(config.name, client);
        break;

      case 'websocket':
        const ws = new WebSocketService(
          config.config.url,
          config.config.options,
        );
        this.wsServices.set(config.name, ws);
        break;
    }

    if (config.enabled) {
      this.enable(config.name);
    }
  }

  async enable(name: string) {
    const integration = this.integrations.get(name);
    if (!integration) throw new Error(`Integration not found: ${name}`);

    integration.enabled = true;

    // Test connection
    try {
      await this.testConnection(name);
      integration.status = 'connected';
    } catch (error) {
      integration.status = 'error';
      integration.lastError = error.message;
    }

    this.emit('integration:status', { name, status: integration.status });
  }

  async disable(name: string) {
    const integration = this.integrations.get(name);
    if (!integration) return;

    integration.enabled = false;
    integration.status = 'disabled';

    this.emit('integration:status', { name, status: 'disabled' });
  }

  async call(
    integrationName: string,
    operation: string,
    params?: Record<string, unknown>,
  ): Promise<unknown> {
    const client = this.apiClients.get(integrationName);
    if (!client) throw new Error(`No client for integration: ${integrationName}`);

    const integration = this.integrations.get(integrationName);
    if (!integration?.enabled) {
      throw new Error(`Integration not enabled: ${integrationName}`);
    }

    // Log the call
    await this.logIntegrationCall({
      integration: integrationName,
      operation,
      params,
      timestamp: new Date(),
    });

    // Execute
    const result = await client.request(operation, params);

    // Log result
    await this.logIntegrationResult({
      integration: integrationName,
      operation,
      success: true,
      timestamp: new Date(),
    });

    return result;
  }

  async testConnection(name: string): Promise<boolean> {
    const integration = this.integrations.get(name);

    // Perform connection test based on type
    switch (integration.type) {
      case 'rest':
        const response = await this.call(name, '/health');
        return response?.status === 'ok';

      case 'graphql':
        const result = await this.call(name, '__schema');
        return !!result;

      case 'websocket':
        return this.testWebSocketConnection(name);

      default:
        throw new Error(`Unknown integration type: ${integration.type}`);
    }
  }
}

// Usage
const integrationService = new IntegrationService();

// Register integrations
integrationService.register({
  name: 'memory',
  type: 'rest',
  config: {
    baseUrl: 'http://localhost:3001',
    apiKey: process.env.MEMORY_API_KEY,
  },
  enabled: true,
});

integrationService.register({
  name: 'search',
  type: 'rest',
  config: {
    baseUrl: 'http://localhost:3002',
  },
  enabled: true,
  rateLimit: {
    limit: 100,
    rate: 10,  // 10 requests per second
  },
});

integrationService.register({
  name: 'real-time',
  type: 'websocket',
  config: {
    url: 'ws://localhost:3003',
  },
  enabled: true,
});

// Use integrations
const memories = await integrationService.call('memory', '/memories/search', {
  query: 'test',
  limit: 10,
});

const searchResults = await integrationService.call('search', '/search', {
  q: 'test',
});
```

### Webhook Integration Example

```typescript
// webhooks/slack-webhook.ts
import { WebhookService } from '../services/webhook';

const webhookService = new WebhookService({
  verifySignature: verifySlackSignature,
});

// Register Slack event handlers
webhookService.register('message', async (payload) => {
  const event = payload.data as SlackMessageEvent;

  // Handle message events
  if (event.subtype === 'message_changed') {
    await handleMessageEdit(event);
  } else if (event.subtype === 'message_deleted') {
    await handleMessageDelete(event);
  } else {
    await handleMessage(event);
  }
});

webhookService.register('reaction_added', async (payload) => {
  await handleReactionAdded(payload.data as ReactionEvent);
});

webhookService.register('app_mention', async (payload) => {
  // Handle mentions - might trigger agent response
  const event = payload.data as SlackMentionEvent;

  const response = await agentService.processMessage({
    channel: event.channel,
    user: event.user,
    text: event.text,
    timestamp: event.ts,
  });

  if (response) {
    await slackService.sendMessage(event.channel, response);
  }
});

// Express route
app.post('/webhooks/slack', async (req, res) => {
  const response = await webhookService.handle(req);
  res.send(response);
});
```

### Multi-Service Data Sync

```typescript
// services/data-sync.ts
class DataSyncService {
  private syncs: Map<string, SyncConfig> = new Map();

  configureSync(
    name: string,
    source: DataSource,
    destination: DataSource,
    options: SyncOptions = {},
  ) {
    this.syncs.set(name, {
      name,
      source,
      destination,
      options,
      status: 'configured',
      lastSync: null,
      error: null,
    });
  }

  async startSync(name: string, trigger?: SyncTrigger): Promise<SyncResult> {
    const sync = this.syncs.get(name);
    if (!sync) throw new Error(`Sync not found: ${name}`);

    sync.status = 'running';
    sync.lastAttempt = new Date();

    try {
      // Fetch from source
      const data = await sync.source.fetch(sync.options.query);

      // Transform if needed
      const transformed = sync.options.transform ?
        sync.options.transform(data) : data;

      // Push to destination
      await sync.destination.push(transformed);

      sync.status = 'completed';
      sync.lastSync = new Date();
      sync.lastCount = data.length;

      this.emit('sync:completed', { name, count: data.length });

      return { success: true, count: data.length };
    } catch (error) {
      sync.status = 'failed';
      sync.error = error.message;

      this.emit('sync:failed', { name, error: error.message });

      throw error;
    }
  }

  async startScheduledSyncs() {
    for (const [name, sync] of this.syncs) {
      if (sync.options.schedule) {
        // Schedule based on cron or interval
        scheduleSync(name, sync.options.schedule);
      }
    }
  }
}

// Example: Sync memories to search index
const memoryToSearchSync = dataSyncService.configureSync(
  'memory-to-search',
  new Mem0Source({ user_id: 'all' }),
  new SearchIndexDestination({ index: 'memories' }),
  {
    schedule: 'every 5 minutes',
    transform: (memories) => memories.map(m => ({
      id: m.id,
      text: m.content,
      metadata: m.metadata,
      updated_at: m.updatedAt,
    })),
    onConflict: 'update',  // upsert behavior
  },
);
```

---

## 📊 Integration Technology Comparison

| Integration Type | REST | GraphQL | WebSocket | MCP | Webhooks |
|------------------|------|---------|-----------|-----|----------|
| **Direction** | Request-response | Request-response | Bidirectional | Request-response | Event-driven |
| **Real-time** | Polling | Subscription | Native | No | Yes (push) |
| **Complexity** | Low | Medium | Medium-High | Medium | Low-Medium |
| **Caching** | Easy | Moderate | No | Easy | N/A |
| **Type safety** | Manual | Schema | Manual | Schema | Manual |
| **Use cases** | CRUD, queries | Flexible queries | Live updates | AI tools | Events, notifications |

---

## 🔑 Key Takeaways for Sangam

### Integration Architecture
1. **Abstract integration layer** (pluggable providers/services)
2. **Standardize on REST for most APIs** (with GraphQL where beneficial)
3. **MCP for AI tool integration** (emerging standard)
4. **Webhooks for event-driven** (with signature verification)
5. **WebSockets for real-time** (where needed)

### Integration Patterns
1. **Rate limiting per service** (respect provider limits)
2. **Retry with backoff** (handle transient failures)
3. **Caching appropriate responses** (reduce API calls)
4. **Connection pooling** (efficient resource use)
5. **Circuit breakers** (fail fast when services down)

### Data Exchange
1. **JSON for most APIs** (universal support)
2. **JSON Schema/Zod for validation** (type safety)
3. **Consider Protobuf for performance** (internal services)
4. **NDJSON for streaming** (large data, logs)

### Authentication
1. **API keys for service-to-service** (with scoped permissions)
2. **OAuth for user authorization** (third-party services)
3. **JWT for session management** (stateless, scalable)
4. **Rotate keys regularly** (security best practice)

### Reliability
1. **Idempotency keys** (safe retries)
2. **Signature verification** (webhook security)
3. **Health checks** (connection monitoring)
4. **Dead letter queues** (failed integrations)
5. **Monitoring and alerting** (integration health)

---

*This documentation captures integration patterns from multiple open-source projects for integration into Sangam.*
