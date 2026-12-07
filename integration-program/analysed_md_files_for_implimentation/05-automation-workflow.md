# 🔄 Automation/Workflow: Comprehensive Technical Documentation

> **Archive note (2026-12-07):** Oct-2026 research on third-party projects; a historical research archive, not a Sangam current-state claim.

> **Purpose**: Detailed documentation of automation tools, workflow systems, orchestration patterns, and business process automation from multiple open-source projects.

> **Source Projects**: n8n, awesome-n8n-templates, agency-agents, OpenMAIC (agent runtime), LangFlow (workflows), Dify (workflows), claw-code, OmniRoute

---

## 📚 Table of Contents

1. [n8n Workflow Automation Platform](#n8n-workflow-automation-platform)
2. [Workflow Templates & Use Cases](#workflow-templates--use-cases)
3. [Agent-Based Automation](#agent-based-automation)
4. [Automation Governance](#automation-governance)
5. [Integration Patterns](#integration-patterns)
6. [Agent Orchestration](#agent-orchestration)
7. [Scheduled & Event-Driven Automation](#scheduled--event-driven-automation)
8. [Code Examples](#code-examples)

---

## n8n Workflow Automation Platform

### Overview

**n8n** is a workflow automation platform that enables:
- Visual workflow building
- 1000+ integrations
- Custom code nodes
- Conditional logic and branching
- Error handling and retry
- Scheduling and triggers

**Architecture:**
```
┌─────────────────────────────────────────────────────────────┐
│                        n8n Platform                           │
├─────────────────────────────────────────────────────────────┤
│  Workflow Editor                                              │
│  ├── Visual drag-and-drop interface                           │
│  ├── Node palette (500+ nodes)                                │
│  ├── Expression editor                                         │
│  ├── Debug/execute panel                                       │
│  └── Version control integration                               │
├─────────────────────────────────────────────────────────────┤
│  Workflow Execution                                            │
│  ├── Data flow between nodes                                   │
│  ├── Error handling & retry                                    │
│  ├── Parallel execution                                        │
│  ├── Wait/sleep nodes                                          │
│  └── Webhook & schedule triggers                                │
├─────────────────────────────────────────────────────────────┤
│  Integrations                                                  │
│  ├── App nodes (Slack, Google, etc.)                           │
│  ├── HTTP Request node                                         │
│  ├── Code node (JavaScript/Python)                             │
│  ├── MCP integration                                           │
│  └── Custom nodes                                              │
└─────────────────────────────────────────────────────────────┘
```

### Installation

```bash
# Docker
docker run -it --rm \
  --name n8n \
  -p 5678:5678 \
  -v ~/.n8n:/home/node/.n8n \
  n8nio/n8n

# npm
npm install -g n8n
n8n start

# npx
npx n8n
```

### Workflow Structure

**Node Types:**
- **Trigger nodes**: Start workflows (webhook, schedule, event)
- **Action nodes**: Perform actions (send message, create record)
- **Logic nodes**: Control flow (if/else, switch, merge)
- **Transformation nodes**: Modify data (set, edit, aggregate)
- **Code nodes**: Custom JavaScript/Python
- **App nodes**: Pre-built integrations

**Workflow Example:**
```json
{
  "nodes": [
    {
      "parameters": {
        "httpMethod": "POST",
        "path": "webhook",
        "responseMode": "onReceived"
      },
      "id": "webhook",
      "name": "Webhook",
      "type": "n8n-nodes-base.webhook",
      "typeVersion": 1
    },
    {
      "parameters": {
        "operation": "append",
        "documentId": "={{ $json.body.documentId }}"
      },
      "id": "update-doc",
      "name": "Update Document",
      "type": "n8n-nodes-base.google-docs",
      "typeVersion": 1
    },
    {
      "parameters": {
        "channel": "general",
        "text": "Document updated: {{ $json.body.documentId }}"
      },
      "id": "notify",
      "name": "Notify Slack",
      "type": "n8n-nodes-base.slack",
      "typeVersion": 1
    }
  ],
  "connections": {
    "Webhook": {
      "main": [
        [
          { "node": "Update Document", "type": "main", "index": 0 }
        ]
      ]
    },
    "Update Document": {
      "main": [
        [
          { "node": "Notify Slack", "type": "main", "index": 0 }
        ]
      ]
    }
  }
}
```

---

## Workflow Templates & Use Cases

### From awesome-n8n-templates (1000+ templates)

**Categories:**

#### AI & LLM Integration
- ChatGPT assistants
- LLM-powered content generation
- RAG pipelines
- AI image generation
- Text analysis and classification

#### Communication
- Email automation (Gmail, Outlook)
- Slack notifications and bots
- Discord bots
- Telegram bots
- WhatsApp automation

#### Data & Storage
- Google Sheets automation
- Database operations (PostgreSQL, MySQL, etc.)
- Airtable integration
- Notion integration
- Data transformation and enrichment

#### Document Processing
- PDF processing
- Document generation
- OCR and text extraction
- Email parsing

#### Business Operations
- HR and recruitment workflows
- Lead management
- Customer support automation
- Reporting and analytics

#### Development & DevOps
- GitHub/GitLab integrations
- CI/CD notifications
- Deployment automation
- Monitoring alerts

#### Marketing
- Social media posting
- Email marketing
- Lead generation
- Content scheduling

### Notable Template Examples

**AI Product Imagines:**
- Automated product image generation
- AI-powered variations
- Batch processing

**AI Research RAG and Data Analysis:**
- Research paper analysis
- Data extraction from documents
- Knowledge base building

**Database and Storage:**
- Automated backups
- Data synchronization
- Query automation

**DevOps:**
- Deployment notifications
- Incident management
- Status page updates

**Gmail and Email Automation:**
- Email sorting and filtering
- Automated responses
- Attachment processing

**Google Drive and Google Sheets:**
- File synchronization
- Data import/export
- Spreadsheet automation

**HR and Recruitment:**
- Resume screening
- Interview scheduling
- Onboarding workflows

**Instagram Twitter Social Media:**
- Content scheduling
- Cross-posting
- Analytics collection

**Notion:**
- Database synchronization
- Task management
- Document generation

**OpenAI and LLMs:**
- Chatbot integration
- Content generation
- Text processing

**PDF and Document Processing:**
- PDF to text
- Document summarization
- Data extraction

**Slack:**
- Bot creation
- Notification routing
- Channel management

**Telegram:**
- Bot workflows
- Message automation
- Group management

**WhatsApp:**
- Message automation
- Business API integration
- Notification delivery

**WordPress:**
- Content publishing
- Comment management
- Analytics integration

---

## Agent-Based Automation

### Agency Agents - Specialized Automation Agents

**100+ specialized AI agents for automation:**

**Sales Automation:**
- Outbound Strategist: Signal-based prospecting, multi-channel sequences
- Sales Outreach: Cold prospecting, objection handling
- Offer & Lead Gen Strategist: Top-of-funnel offers

**Marketing Automation:**
- Growth Hacker: Rapid user acquisition, viral loops
- Content Creator: Multi-platform content, editorial calendars
- SEO Specialist: Technical SEO, content strategy
- Social Media Strategist: Cross-platform campaigns
- Email Marketing Strategist: Lifecycle email, deliverability
- Multi-Platform Publisher: One-click Chinese multi-platform publishing

**Operations Automation:**
- IT Service Manager: ITIL 4 service management
- Infrastructure Maintainer: System reliability, performance
- Automation Governance Architect: Workflow auditing

**Support Automation:**
- Support Responder: Customer service, issue resolution
- Analytics Reporter: Data analysis, dashboards
- Finance Tracker: Financial planning, budget management

**Development Automation:**
- Frontend Developer: React/Vue/Angular, UI implementation
- Backend Architect: API design, database architecture
- DevOps Automator: CI/CD, infrastructure automation
- Code Reviewer: Constructive code review
- Technical Writer: Developer docs, API reference

**Specialized Automation:**
- Accounts Payable Agent: Payment processing, vendor management
- Data Consolidation Agent: Sales data aggregation
- Report Distribution Agent: Automated report delivery
- Sales Data Extraction Agent: Excel monitoring, metrics extraction

### Agent Automation Patterns

**Pattern 1: Sequential Agent Handoff**
```python
# Agents pass work sequentially
class SequentialAutomation:
    def __init__(self):
        self.agents = [
            LeadScraperAgent(),
            LeadQualifierAgent(),
            OutreachGeneratorAgent(),
            FollowUpSchedulerAgent(),
        ]

    async def execute(self, input_data):
        result = input_data
        for agent in self.agents:
            result = await agent.execute(result)
        return result
```

**Pattern 2: Parallel Agent Processing**
```python
# Multiple agents work in parallel
class ParallelAutomation:
    async def execute(self, input_data):
        tasks = [
            MarketResearchAgent().execute(input_data),
            CompetitorAnalysisAgent().execute(input_data),
            TrendAnalysisAgent().execute(input_data),
        ]
        results = await asyncio.gather(*tasks)
        return self.synthesize(results)
```

**Pattern 3: Conditional Agent Routing**
```python
# Route to appropriate agent based on task
class RoutedAutomation:
    def route(self, task):
        if task.type == 'cold_outreach':
            return OutreachAgent()
        elif task.type == 'content_creation':
            return ContentAgent()
        elif task.type == 'data_analysis':
            return AnalysisAgent()
```

### Agent Automation from OpenMAIC

**Agent Runtime Features:**
- Durable sessions (survive restarts)
- Follow-up instructions during execution
- Replayable event history
- Cancellation support
- Lease-based execution

**24 Built-in Skills:**
- Curriculum planning
- Deep research
- Interactive content
- Lecture content
- Workshop facilitation
- Vocational training
- Slide/stage craft
- PPTX import
- Editing
- Style reuse

**User-authored skills:**
- Stored per owner
- Create, read, patch through runtime
- Custom workflow definitions

---

## Automation Governance

### From Agency Agents - Automation Governance Architect

**Responsibilities:**
- Evaluate business automations at scale
- Assess automation risks
- Define governance policies
- Monitor automation health

**Governance Considerations:**

**1. Risk Assessment**
- Data sensitivity
- Financial impact
- Reputational risk
- Compliance requirements

**2. Approval Workflows**
- Who can create automations
- Review requirements
- Testing requirements
- Deployment approval

**3. Monitoring**
- Automation health dashboards
- Error rate tracking
- Performance metrics
- Cost tracking

**4. Documentation**
- Workflow documentation
- Data flow diagrams
- Integration inventory
- Change logs

**5. Access Control**
- Who can modify automations
- Environment separation
- Credential management
- Audit trails

---

## Integration Patterns

### Webhook Pattern

**From n8n and various projects:**
```typescript
// Webhook receiver
app.post('/webhook/n8n', (req, res) => {
  const { body, headers } = req;

  // Process webhook
  handleWebhookEvent(body, headers);

  // Respond quickly
  res.json({ received: true });
});

// Webhook sender (n8n-style)
async function sendWebhook(url: string, data: any) {
  const response = await fetch(url, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-Webhook-Signature': sign(data), // Optional
    },
    body: JSON.stringify(data),
  });

  return response.json();
}
```

### API Integration Pattern

**From n8n HTTP Request node:**
```typescript
// Generic API integration
interface ApiRequest {
  url: string;
  method: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
  headers?: Record<string, string>;
  body?: any;
  query?: Record<string, string>;
  timeout?: number;
  retries?: number;
}

async function apiRequest(request: ApiRequest): Promise<any> {
  const { url, method, headers, body, query, timeout = 30000, retries = 3 } = request;

  const fullUrl = new URL(url);
  if (query) {
    Object.entries(query).forEach(([k, v]) => fullUrl.searchParams.set(k, v));
  }

  for (let attempt = 0; attempt < retries; attempt++) {
    try {
      const response = await fetch(fullUrl.toString(), {
        method,
        headers: {
          'Content-Type': 'application/json',
          ...headers,
        },
        body: body ? JSON.stringify(body) : undefined,
      });

      if (!response.ok) {
        throw new ApiError(response.status, await response.text());
      }

      return await response.json();
    } catch (error) {
      if (attempt === retries - 1) throw error;
      await sleep(Math.pow(2, attempt) * 1000); // Exponential backoff
    }
  }
}
```

### Data Transformation Pattern

**From n8n transformation nodes:**
```typescript
// Data transformation utilities
interface TransformNode {
  operation: 'set' | 'edit' | 'remove' | 'aggregate' | 'filter';
  rules: Rule[];
}

// Set field
function setField(data: any, field: string, value: any): any {
  const keys = field.split('.');
  const result = { ...data };
  let current = result;

  for (let i = 0; i < keys.length - 1; i++) {
    current[keys[i]] = current[keys[i]] || {};
    current = current[keys[i]];
  }

  current[keys[keys.length - 1]] = value;
  return result;
}

// Expression evaluation (n8n-style)
function evaluateExpression(expression: string, data: any): any {
  // Handle expressions like {{ $json.body.id }}
  const regex = /{{\s*\$json\.([^}]+)\s*}}/g;
  return expression.replace(regex, (_, path) => {
    return JSON.parse(`${JSON.stringify(getValue(data, path))}`);
  });
}
```

### Batch Processing Pattern

**From n8n batch operations:**
```typescript
// Process items in batches
async function processInBatches(
  items: any[],
  processor: (batch: any[]) => Promise<any[]>,
  batchSize: number = 100
): Promise<any[]> {
  const results: any[] = [];

  for (let i = 0; i < items.length; i += batchSize) {
    const batch = items.slice(i, i + batchSize);
    const batchResults = await processor(batch);
    results.push(...batchResults);

    // Optional: rate limiting
    await sleep(100);
  }

  return results;
}
```

---

## Agent Orchestration

### From LangFlow/Dify/OpenMAIC

**Multi-Agent Workflow Patterns:**

**1. Directed Acyclic Graph (DAG) Orchestration**
```typescript
// DAG-based workflow
interface WorkflowNode {
  id: string;
  agent: Agent;
  inputs: string[];  // Node IDs that must complete first
  outputs: string[]; // Node IDs to trigger after completion
}

class DAGWorkflow {
  private nodes: Map<string, WorkflowNode>;
  private completed: Set<string> = new Set();

  async execute(entryNodeId: string): Promise<any> {
    const entryNode = this.nodes.get(entryNodeId);
    return this.executeNode(entryNode);
  }

  private async executeNode(node: WorkflowNode): Promise<any> {
    // Wait for inputs
    const inputResults = await Promise.all(
      node.inputs.map(id => this.getResult(id))
    );

    // Execute agent
    const result = await node.agent.execute(inputResults);

    // Store result
    this.completed.add(node.id);
    this.storeResult(node.id, result);

    // Trigger outputs
    await Promise.all(
      node.outputs.map(id => this.executeNode(this.nodes.get(id)!))
    );

    return result;
  }
}
```

**2. State Machine Orchestration (OpenMAIC pattern)**
```typescript
// Playback state machine
type PlaybackState =
  | 'idle'
  | 'loading'
  | 'playing'
  | 'paused'
  | 'live'
  | 'transitioning';

class PlaybackStateMachine {
  private state: PlaybackState = 'idle';
  private context: PlaybackContext;

  async transition(event: PlaybackEvent): Promise<void> {
    const nextState = this.getNextState(this.state, event);

    if (nextState === this.state) return;

    await this.onExit(this.state);
    this.state = nextState;
    await this.onEnter(this.state, event);
  }

  private getNextState(current: PlaybackState, event: PlaybackEvent): PlaybackState {
    const transitions: Record<PlaybackState, Partial<Record<PlaybackEvent['type'], PlaybackState>>> = {
      idle: { play: 'loading' },
      loading: { loaded: 'playing' },
      playing: { pause: 'paused', end: 'idle', live: 'live' },
      paused: { resume: 'playing', stop: 'idle' },
      live: { end: 'idle' },
    };

    return transitions[current]?.[event.type] || current;
  }
}
```

**3. Agent Chain Pattern (awesome-llm-apps)**
```python
# Chain of agents for complex task
class AgentChain:
    def __init__(self, agents):
        self.agents = agents

    async def execute(self, task):
        context = {'task': task, 'history': []}

        for agent in self.agents:
            result = await agent.execute(context)
            context['history'].append({
                'agent': agent.name,
                'result': result,
            })
            context['current'] = result

        return context['current']
```

### LangGraph Orchestration (from OpenMAIC)

**Director Graph Pattern:**
```python
from langgraph.graph import StateGraph, END

# Define state
class ClassroomState(TypedDict):
    topic: str
    outline: List[OutlineItem]
    current_scene: int
    scenes: List[Scene]
    discussion_history: List[Message]
    whiteboard_content: str

# Create graph
workflow = StateGraph(ClassroomState)

# Add nodes
workflow.add_node("generate_outline", generate_outline_node)
workflow.add_node("generate_scene", generate_scene_node)
workflow.add_node("agent_discussion", agent_discussion_node)
workflow.add_node("whiteboard_action", whiteboard_action_node)

# Define edges
workflow.add_edge("generate_outline", "generate_scene")
workflow.add_conditional_edges(
    "generate_scene",
    should_continue_discussion,
    {"continue": "agent_discussion", "end": END}
)
workflow.add_edge("agent_discussion", "generate_scene")

# Compile
app = workflow.compile()
```

---

## Scheduled & Event-Driven Automation

### Scheduled Execution Patterns

**From n8n schedule triggers:**

**Cron-based scheduling:**
```typescript
// Cron expression parser
interface CronSchedule {
  minute: string;  // 0-59 or *
  hour: string;    // 0-23 or *
  dayOfMonth: string; // 1-31 or *
  month: string;   // 1-12 or *
  dayOfWeek: string; // 0-7 (0 and 7 are Sunday) or *
}

function parseCron(expression: string): CronSchedule {
  const [minute, hour, dayOfMonth, month, dayOfWeek] = expression.split(' ');
  return { minute, hour, dayOfMonth, month, dayOfWeek };
}

function shouldRun(schedule: CronSchedule, now: Date): boolean {
  const minuteOk = matchesPattern(schedule.minute, now.getMinutes());
  const hourOk = matchesPattern(schedule.hour, now.getHours());
  const dayOk = matchesPattern(schedule.dayOfMonth, now.getDate());
  const monthOk = matchesPattern(schedule.month, now.getMonth() + 1);
  const weekdayOk = matchesPattern(schedule.dayOfWeek, now.getDay());

  return minuteOk && hourOk && dayOk && monthOk && weekdayOk;
}
```

**Interval-based scheduling:**
```typescript
// Interval execution
class IntervalScheduler {
  private intervalId: NodeJS.Timeout | null = null;
  private running = false;

  start(intervalMs: number, task: () => Promise<void>) {
    this.running = true;

    const execute = async () => {
      if (!this.running) return;
      try {
        await task();
      } catch (error) {
        console.error('Scheduled task failed:', error);
      }

      if (this.running) {
        this.intervalId = setTimeout(execute, intervalMs);
      }
    };

    // Start immediately or after interval
    this.intervalId = setTimeout(execute, 0);
  }

  stop() {
    this.running = false;
    if (this.intervalId) {
      clearTimeout(this.intervalId);
    }
  }
}
```

### Event-Driven Automation

**Event processing pipeline:**
```typescript
interface Event {
  id: string;
  type: string;
  source: string;
  timestamp: Date;
  payload: any;
  metadata?: Record<string, any>;
}

class EventProcessor {
  private handlers: Map<string, EventHandler[]> = new Map();
  private queue: Event[] = [];
  private processing = false;

  on(eventType: string, handler: EventHandler) {
    if (!this.handlers.has(eventType)) {
      this.handlers.set(eventType, []);
    }
    this.handlers.get(eventType)!.push(handler);
  }

  async emit(event: Event) {
    this.queue.push(event);
    this.processQueue();
  }

  private async processQueue() {
    if (this.processing) return;
    this.processing = true;

    while (this.queue.length > 0) {
      const event = this.queue.shift()!;
      const handlers = this.handlers.get(event.type) || [];

      for (const handler of handlers) {
        try {
          await handler(event);
        } catch (error) {
          console.error(`Handler failed for event ${event.id}:`, error);
        }
      }
    }

    this.processing = false;
  }
}
```

### Always-on Agent Pattern (from awesome-llm-apps)

**Hacker News Briefing Agent:**
```python
# Scheduled agent that runs periodically
class AlwaysOnAgent:
    def __init__(self, schedule: CronSchedule, task: Callable):
        self.schedule = schedule
        self.task = task
        self.last_run = None

    async def run_loop(self):
        while True:
            now = datetime.now()

            if self.should_run(now):
                try:
                    await self.task()
                    self.last_run = now
                except Exception as e:
                    await self.handle_error(e)

            await asyncio.sleep(60)  # Check every minute

    def should_run(self, now: datetime) -> bool:
        # Check if schedule matches
        return matches_cron(self.schedule, now)
```

**Release Radar Agent:**
```python
# Watch dependencies and brief on changes
class ReleaseRadarAgent:
    def __init__(self, dependencies: List[Dependency], notifiers: List[Notifier]):
        self.dependencies = dependencies
        self.notifiers = notifiers
        self.latest_versions = {}

    async def check(self):
        alerts = []

        for dep in self.dependencies:
            latest = await self.get_latest_version(dep)

            if latest != self.latest_versions.get(dep.name):
                change_type = self.classify_change(dep, self.latest_versions.get(dep.name), latest)

                if change_type in ['breaking', 'security', 'major']:
                    alerts.append(ReleaseAlert(dep, change_type, latest))

                self.latest_versions[dep.name] = latest

        if alerts:
            await self.notify(alerts)

    async def notify(self, alerts: List[ReleaseAlert]):
        briefing = self.generate_briefing(alerts)

        for notifier in self.notifiers:
            await notifier.send(briefing)
```

---

## Code Examples

### n8n-style Workflow Execution Engine
```typescript
// workflow-engine.ts
interface WorkflowNode {
  id: string;
  name: string;
  type: string;
  parameters: Record<string, any>;
  options?: {
    retry?: number;
    timeout?: number;
    errorWorkflow?: string;
  };
}

interface WorkflowConnection {
  sourceNodeId: string;
  sourceIndex: number;
  targetNodeId: string;
  targetIndex: number;
}

interface Workflow {
  id: string;
  name: string;
  nodes: WorkflowNode[];
  connections: WorkflowConnection[];
  settings: {
    executionOrder: 'v1' | 'v2';
    timeout?: number;
    saveManualExecutions?: boolean;
  };
}

class WorkflowEngine {
  private workflows: Map<string, Workflow> = new Map();

  async execute(workflowId: string, inputData?: any): Promise<ExecutionResult> {
    const workflow = this.workflows.get(workflowId);
    if (!workflow) throw new Error(`Workflow ${workflowId} not found`);

    const execution = new Execution(workflow, inputData);
    await execution.run();

    return execution.getResult();
  }
}

class Execution {
  private workflow: Workflow;
  private inputData: any;
  private results: Map<string, any[]> = new Map();
  private activeNodes: Set<string> = new Set();
  private completedNodes: Set<string> = new Set();

  constructor(workflow: Workflow, inputData: any) {
    this.workflow = workflow;
    this.inputData = inputData;
  }

  async run(): Promise<void> {
    // Find trigger nodes (no incoming connections)
    const triggerNodes = this.workflow.nodes.filter(
      node => !this.hasIncomingConnections(node.id)
    );

    // Start trigger nodes
    await Promise.all(
      triggerNodes.map(node => this.executeNode(node, this.inputData))
    );
  }

  private async executeNode(node: WorkflowNode, inputData: any): Promise<void> {
    if (this.completedNodes.has(node.id)) return;

    this.activeNodes.add(node.id);

    try {
      // Execute node with retry
      const result = await this.executeWithRetry(node, inputData);

      // Store result
      this.results.set(node.id, [result]);
      this.completedNodes.add(node.id);

      // Execute connected nodes
      const connections = this.getOutgoingConnections(node.id);
      await Promise.all(
        connections.map(conn =>
          this.executeNode(
            this.workflow.nodes.find(n => n.id === conn.targetNodeId)!,
            result
          )
        )
      );
    } catch (error) {
      console.error(`Node ${node.name} failed:`, error);
      this.activeNodes.delete(node.id);
      throw error;
    }
  }

  private async executeWithRetry(
    node: WorkflowNode,
    inputData: any
  ): Promise<any> {
    const maxRetries = node.options?.retry ?? 0;

    for (let attempt = 0; attempt <= maxRetries; attempt++) {
      try {
        const nodeInstance = this.createNodeInstance(node);
        return await nodeInstance.execute(inputData);
      } catch (error) {
        if (attempt === maxRetries) throw error;
        await this.sleep(Math.pow(2, attempt) * 1000);
      }
    }
  }

  private createNodeInstance(node: WorkflowNode): NodeInstance {
    // Create appropriate node instance based on type
    const NodeClass = NodeRegistry.get(node.type);
    return new NodeClass(node);
  }

  private hasIncomingConnections(nodeId: string): boolean {
    return this.workflow.connections.some(
      conn => conn.targetNodeId === nodeId
    );
  }

  private getOutgoingConnections(nodeId: string): WorkflowConnection[] {
    return this.workflow.connections.filter(
      conn => conn.sourceNodeId === nodeId
    );
  }

  private sleep(ms: number): Promise<void> {
    return new Promise(resolve => setTimeout(resolve, ms));
  }
}
```

### n8n Webhook + Slack Notification Workflow
```typescript
// webhook-slack-workflow.ts
import { WorkflowEngine } from './workflow-engine';

// Define workflow
const workflow = {
  id: 'webhook-to-slack',
  name: 'Webhook to Slack Notification',
  nodes: [
    {
      id: 'webhook',
      name: 'Webhook Trigger',
      type: 'n8n-nodes-base.webhook',
      parameters: {
        httpMethod: 'POST',
        path: 'notify',
        responseMode: 'onReceived',
      },
    },
    {
      id: 'format-message',
      name: 'Format Message',
      type: 'n8n-nodes-base.code',
      parameters: {
        code: `
          const body = $input.first().json.body;
          return {
            channel: body.channel || 'general',
            text: body.text || 'New webhook received',
            attachments: [{
              title: body.title,
              text: body.description,
              color: '#36a64f'
            }]
          };
        `,
      },
    },
    {
      id: 'slack',
      name: 'Send to Slack',
      type: 'n8n-nodes-base.slack',
      parameters: {
        operation: 'post',
        channel: '={{ $json.channel }}',
        text: '={{ $json.text }}',
        attachments: '={{ $json.attachments }}',
      },
      options: {
        retry: 3,
      },
    },
  ],
  connections: {
    webhook: {
      main: [[{ node: 'format-message', type: 'main', index: 0 }]],
    },
    format-message: {
      main: [[{ node: 'slack', type: 'main', index: 0 }]],
    },
  },
  settings: {
    executionOrder: 'v1',
    saveManualExecutions: false,
  },
};

// Set up webhook server
import express from 'express';
const app = express();
app.use(express.json());

const engine = new WorkflowEngine();
engine.registerWorkflow(workflow);

app.post('/webhook/notify', async (req, res) => {
  const execution = await engine.execute('webhook-to-slack', req.body);
  res.json({ executed: true, executionId: execution.id });
});

app.listen(3000, () => {
  console.log('Webhook server running on port 3000');
});
```

### Scheduled Automation with Database Check
```typescript
// scheduled-database-check.ts
import { CronSchedule, shouldRun } from './scheduling';

interface DatabaseRecord {
  id: string;
  status: 'pending' | 'processing' | 'completed' | 'failed';
  updatedAt: Date;
  data: any;
}

class DatabaseAutomation {
  private schedule: CronSchedule;
  private db: Database;

  constructor(schedule: CronSchedule, db: Database) {
    this.schedule = schedule;
    this.db = db;
  }

  async run() {
    console.log('Running database automation...');

    // Find records that need processing
    const pendingRecords = await this.db.query<DatabaseRecord>(
      `SELECT * FROM records
       WHERE status = 'pending'
       AND updatedAt < NOW() - INTERVAL '1 hour'
       ORDER BY updatedAt ASC
       LIMIT 100`
    );

    for (const record of pendingRecords) {
      try {
        await this.processRecord(record);
      } catch (error) {
        console.error(`Failed to process record ${record.id}:`, error);
        await this.db.update(record.id, {
          status: 'failed',
          errorMessage: error.message,
        });
      }
    }

    console.log(`Processed ${pendingRecords.length} records`);
  }

  private async processRecord(record: DatabaseRecord) {
    // Update status
    await this.db.update(record.id, { status: 'processing' });

    // Process the record
    const result = await this.doProcessing(record.data);

    // Update with result
    await this.db.update(record.id, {
      status: 'completed',
      result,
      processedAt: new Date(),
    });
  }

  private async doProcessing(data: any): Promise<any> {
    // Business logic here
    return { processed: true, ...data };
  }

  start() {
    const scheduler = new IntervalScheduler();
    scheduler.start(60000, () => {
      const now = new Date();
      if (shouldRun(this.schedule, now)) {
        this.run();
      }
    });
  }
}
```

### Multi-Agent Sales Automation
```python
# sales-automation.py
from typing import List, Dict
import asyncio

class SalesAutomationPipeline:
    def __init__(self):
        self.agents = [
            LeadScraperAgent(),
            LeadEnrichmentAgent(),
            LeadScoringAgent(),
            PersonalizationAgent(),
            OutreachAgent(),
            FollowUpAgent(),
        ]

    async def process_lead(self, lead: Dict) -> Dict:
        result = lead.copy()
        result['pipeline_history'] = []

        for agent in self.agents:
            print(f"Running {agent.name}...")
            agent_result = await agent.execute(result)
            result.update(agent_result)
            result['pipeline_history'].append({
                'agent': agent.name,
                'timestamp': datetime.now().isoformat(),
                'data': agent_result,
            })

        return result

    async def process_leads_batch(self, leads: List[Dict]) -> List[Dict]:
        # Process in parallel with rate limiting
        semaphore = asyncio.Semaphore(10)  # Max 10 concurrent

        async def process_with_limit(lead):
            async with semaphore:
                return await self.process_lead(lead)

        tasks = [process_with_limit(lead) for lead in leads]
        return await asyncio.gather(*tasks)

# Individual agents
class LeadScraperAgent:
    name = "Lead Scraper"

    async def execute(self, context: Dict) -> Dict:
        # Scrape leads from sources
        leads = await self.scrape_sources(context.get('sources', []))
        return {'leads': leads}

    async def scrape_sources(self, sources: List[str]) -> List[Dict]:
        # Implementation...
        pass

class LeadScoringAgent:
    name = "Lead Scorer"

    async def execute(self, context: Dict) -> Dict:
        leads = context.get('leads', [])
        scored_leads = []

        for lead in leads:
            score = await self.calculate_score(lead)
            scored_leads.append({**lead, 'score': score})

        return {
            'scored_leads': scored_leads,
            'high_priority_leads': [l for l in scored_leads if l['score'] >= 80],
        }

    async def calculate_score(self, lead: Dict) -> int:
        # Scoring logic...
        return 85  # Example

class OutreachAgent:
    name = "Outreach Generator"

    async def execute(self, context: Dict) -> Dict:
        high_priority = context.get('high_priority_leads', [])

        outreach_messages = []
        for lead in high_priority:
            message = await self.generate_outreach(lead)
            outreach_messages.append({
                'lead_id': lead['id'],
                'message': message,
                'status': 'pending',
            })

        return {'outreach_messages': outreach_messages}

    async def generate_outreach(self, lead: Dict) -> str:
        # Generate personalized outreach...
        return f"Hi {lead.get('name')}, I noticed..."

# Run pipeline
async def main():
    pipeline = SalesAutomationPipeline()

    initial_lead = {
        'id': 'lead-123',
        'email': 'prospect@example.com',
        'company': 'Acme Corp',
        'sources': [' Linkedin', 'Website'],
    }

    result = await pipeline.process_lead(initial_lead)
    print(f"Final result: {result}")

asyncio.run(main())
```

### Automation Governance Check
```typescript
// automation-governance.ts
interface AutomationPolicy {
  id: string;
  name: string;
  riskLevel: 'low' | 'medium' | 'high';
  requiresApproval: boolean;
  approvers: string[];
  maxExecutionFrequency: string; // e.g., "1/hour"
  allowedDataTypes: string[];
  forbiddenOperations: string[];
}

interface Automation {
  id: string;
  name: string;
  workflow: Workflow;
  owner: string;
  policyViolations?: PolicyViolation[];
}

class AutomationGovernance {
  private policies: AutomationPolicy[];

  constructor(policies: AutomationPolicy[]) {
    this.policies = policies;
  }

  evaluate(automation: Automation): GovernanceResult {
    const violations: PolicyViolation[] = [];

    // Find applicable policy
    const policy = this.findApplicablePolicy(automation);

    if (!policy) {
      violations.push({
        type: 'NO_POLICY',
        message: 'No policy found for this automation type',
        severity: 'high',
      });
      return { approved: false, violations };
    }

    // Check risk level
    if (this.assessRisk(automation) > this.riskLevelToInt(policy.riskLevel)) {
      violations.push({
        type: 'RISK_TOO_HIGH',
        message: `Automation risk exceeds policy limit (${policy.riskLevel})`,
        severity: 'high',
      });
    }

    // Check data types
    const usedDataTypes = this.extractDataTypes(automation.workflow);
    const forbiddenData = usedDataTypes.filter(dt =>
      !policy.allowedDataTypes.includes(dt)
    );

    if (forbiddenData.length > 0) {
      violations.push({
        type: 'DATA_TYPE_NOT_ALLOWED',
        message: `Uses forbidden data types: ${forbiddenData.join(', ')}`,
        severity: 'high',
      });
    }

    // Check operations
    const operations = this.extractOperations(automation.workflow);
    const forbiddenOps = operations.filter(op =>
      policy.forbiddenOperations.includes(op)
    );

    if (forbiddenOps.length > 0) {
      violations.push({
        type: 'OPERATION_FORBIDDEN',
        message: `Uses forbidden operations: ${forbiddenOps.join(', ')}`,
        severity: 'high',
      });
    }

    const approved = violations.length === 0;
    return { approved, violations };
  }

  private assessRisk(automation: Automation): number {
    let risk = 0;

    // Factors that increase risk
    if (automation.workflow.settings?.timeout) risk += 1;
    if (automation.workflow.nodes.some(n => n.type.includes('write'))) risk += 2;
    if (automation.workflow.nodes.some(n => n.type.includes('delete'))) risk += 3;
    if (automation.workflow.nodes.some(n => n.type.includes('payment'))) risk += 5;

    return risk;
  }

  private extractDataTypes(workflow: Workflow): string[] {
    // Analyze workflow to determine data types used
    return [];
  }

  private extractOperations(workflow: Workflow): string[] {
    // Analyze workflow to determine operations performed
    return workflow.nodes.map(n => n.type);
  }

  private findApplicablePolicy(automation: Automation): AutomationPolicy | null {
    // Match automation to policy based on type, owner, etc.
    return this.policies.find(p => /* matching logic */) || null;
  }
}
```

---

## 📊 Automation Technology Comparison

| Feature | n8n | Agency Agents | OpenMAIC Agent Runtime | LangFlow/Dify Workflows |
|---------|-----|---------------|------------------------|--------------------------|
| **Visual Editor** | ✅ | ❌ (agent files) | ✅ (classroom builder) | ✅ |
| **Pre-built Integrations** | 500+ | Agent expertise | Provider integrations | Component library |
| **Code Customization** | JS/Python nodes | Agent prompts | TypeScript/React | Python components |
| **Scheduling** | ✅ Cron, intervals | Agent-initiated | Scheduled jobs | Via triggers |
| **Error Handling** | Retry, error workflows | Agent recovery | Session resilience | Node error handling |
| **Multi-Agent** | ❌ (single workflow) | ✅ Orchestrator agent | ✅ LangGraph | ✅ Multi-agent flows |
| **Governance** | Permissions, logging | Agent specialization | Owner scoping | User/team management |
| **Deployment** | Self-host, cloud | Agent files | Docker, Vercel (<=1.1.x) | Docker, cloud |
| **AI Integration** | Via nodes | Core capability | Core capability | Core capability |

---

## 🔑 Key Takeaways for Sangam

### Automation Capabilities to Implement

1. **Workflow Engine** (n8n pattern)
   - Visual workflow builder
   - Node-based execution
   - Error handling and retry
   - Scheduling options

2. **Integration Library** (n8n pattern)
   - Pre-built integrations for common services
   - HTTP request node for custom APIs
   - Code nodes for custom logic

3. **Agent-Based Automation** (Agency Agents pattern)
   - Specialized agents for different tasks
   - Agent orchestration
   - Agent skills system

4. **Governance Framework** (Agency Agents pattern)
   - Risk assessment
   - Approval workflows
   - Monitoring and audit
   - Access control

5. **Scheduled Automation** (n8n pattern)
   - Cron expressions
   - Interval-based execution
   - Timezone support

6. **Event-Driven Automation** (multiple patterns)
   - Webhook receivers
   - Event processing pipeline
   - Event sourcing

7. **Multi-Agent Orchestration** (OpenMAIC/LangGraph pattern)
   - DAG-based workflows
   - State machine transitions
   - Agent chains
   - Conditional routing

### Technical Architecture

1. **Workflow storage**: Serialize workflows as JSON
2. **Execution engine**: Async execution with retry support
3. **Node system**: Pluggable node types
4. **Trigger system**: Webhook, schedule, event triggers
5. **Data flow**: JSON-based data passing between nodes
6. **Observability**: Execution logs, error tracking, metrics

### Integration Points

1. **API integrations**: REST, GraphQL, webhooks
2. **AI model integration**: LLM calls, embeddings, etc.
3. **Data source integration**: Databases, files, APIs
4. **Notification integration**: Slack, email, etc.
5. **Agent integration**: MCP, skills, tool use

---

*This documentation captures automation/workflow patterns from multiple open-source projects for integration into Sangam.*
