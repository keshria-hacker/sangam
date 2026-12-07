# 🎨 Frontend/UI/UX: Comprehensive Technical Documentation

> **Archive note (2026-12-07):** Oct-2026 research on third-party projects; a historical research archive, not a Sangam current-state claim.

> **Purpose**: Detailed documentation of frontend architectures, UI components, design systems, and user experience patterns from multiple open-source projects.

> **Source Projects**: OpenWebUI, OmniRoute, Overmind, Archify, OpenMAIC, VoiceStudio, coolify, n8n, agency-agents (design division)

---

## 📚 Table of Contents

1. [Frontend Framework Analysis](#frontend-framework-analysis)
2. [Web Application Architectures](#web-application-architectures)
3. [UI Component Systems](#ui-component-systems)
4. [Design Tools & Diagramming](#design-tools--diagramming)
5. [Generative UI Patterns](#generative-ui-patterns)
6. [Real-time UI Features](#real-time-ui-features)
7. [Responsive & Adaptive Design](#responsive--adaptive-design)
8. [Design System Components](#design-system-components)
9. [Code Examples](#code-examples)

---

## Frontend Framework Analysis

### Next.js/React Ecosystem

**Projects using Next.js:**
- OpenWebUI (chat interface)
- OmniRoute (multi-agent routing dashboard)
- Coolify (deployment dashboard)
- OpenMAIC (educational platform)

**Common Patterns:**
```typescript
// App Router structure (OpenMAIC, Coolify, OmniRoute)
app/
├── api/                    # API routes
│   ├── agent/
│   ├── stages/
│   ├── generate/
│   └── ...
├── classroom/[id]/         # Dynamic routes
├── page.tsx                # Home page
├── layout.tsx              # Root layout
└── ...

// Server components for data fetching
async function CourseList() {
  const courses = await fetchCourses();
  return <CourseListClient courses={courses} />;
}

// Client components for interactivity
'use client';
export function ClassroomPlayer({ courseId }) {
  // State management, event handlers, etc.
}
```

**Key Dependencies (from OpenMAIC):**
- Next.js 16
- React 19
- TypeScript 5
- Tailwind CSS 4
- Radix UI primitives
- shadcn/ui components

### Svelte Ecosystem

**Projects using Svelte:**
- OpenWebUI (uses Svelte for certain components)

**Svelte Patterns:**
```svelte
<!-- Component structure -->
<script>
  let count = 0;
  function increment() {
    count += 1;
  }
</script>

<button on:click={increment}>
  Clicked {count} times
</button>
```

---

## Web Application Architectures

### OpenWebUI Architecture

**Purpose**: AI chat interface with multiple model support

**Architecture:**
```
┌─────────────────────────────────────────────────────────────┐
│                      OpenWebUI Frontend                      │
├─────────────────────────────────────────────────────────────┤
│  Core Features                                               │
│  ├── Chat interface (messages, streams, history)            │
│  ├── Model selection & configuration                         │
│  ├── Knowledge base integration                               │
│  ├── Voice interaction (optional)                            │
│  └── File handling (uploads, attachments)                    │
├─────────────────────────────────────────────────────────────┤
│  Tech Stack                                                  │
│  ├── Svelte/SvelteKit                                        │
│  ├── TypeScript                                               │
│  ├── TailwindCSS                                              │
│  ├── i18n support                                             │
│  └── Real-time streaming (SSE/WebSocket)                     │
└─────────────────────────────────────────────────────────────┘
```

### OmniRoute Architecture

**Purpose**: Multi-agent routing and management platform

**Architecture:**
```
┌─────────────────────────────────────────────────────────────┐
│                      OmniRoute Platform                      │
├─────────────────────────────────────────────────────────────┤
│  Frontend (Next.js/React)                                    │
│  ├── Agent management dashboard                               │
│  ├── Route configuration UI                                   │
│  ├── Monitoring & analytics                                   │
│  ├── MCP integration panel                                   │
│  └── Testing workspace                                        │
├─────────────────────────────────────────────────────────────┤
│  Key Features                                                │
│  ├── Multi-agent orchestration UI                            │
│  ├── Agent selection & routing                                │
│  ├── Performance monitoring                                   │
│  └── Agent skill management                                   │
└─────────────────────────────────────────────────────────────┘
```

### Coolify Dashboard

**Purpose**: Self-hosted deployment platform

**Architecture:**
```
┌─────────────────────────────────────────────────────────────┐
│                      Coolify Dashboard                       │
├─────────────────────────────────────────────────────────────┤
│  Dashboard (Next.js)                                         │
│  ├── Server management (connect, monitor, configure)         │
│  ├── Application deployments (GitHub, GitLab, etc.)          │
│  ├── Database management (PostgreSQL, MySQL, etc.)           │
│  ├── Service marketplace (300+ one-click services)           │
│  ├── Domain & HTTPS management                                │
│  ├── Backup & restore                                         │
│  └── Team & access control                                    │
├─────────────────────────────────────────────────────────────┤
│  Technical Features                                          │
│  ├── SSH connection management                               │
│  ├── Docker orchestration UI                                 │
│  ├── Real-time logs viewer                                    │
│  ├── Terminal access                                           │
│  └── Deployment previews (PR previews)                       │
└─────────────────────────────────────────────────────────────┘
```

### Overmind Architecture

**Purpose**: AI-powered monitoring and operations platform

**Architecture:**
```
┌─────────────────────────────────────────────────────────────┐
│                      Overmind Platform                       │
├─────────────────────────────────────────────────────────────┤
│  Frontend (React)                                            │
│  ├── Monitoring dashboard                                     │
│  ├── Alert management                                         │
│  ├── Incident response UI                                     │
│  └── Operational controls                                     │
├─────────────────────────────────────────────────────────────┤
│  Backend (Python/Django)                                     │
│  ├── Event processing                                          │
│  ├── Alert generation                                         │
│  └── Integration with monitoring tools                        │
└─────────────────────────────────────────────────────────────┘
```

---

## UI Component Systems

### OpenMAIC Component Architecture

**Comprehensive Component Library:**

```typescript
// Component Organization
components/
├── slide-renderer/         # Canvas-based slide editor & renderer
│   ├── Editor/
│   │   └── Canvas/         # Interactive editing canvas
│   └── components/
│       └── element/        # Element renderers
│           ├── Text.tsx
│           ├── Image.tsx
│           ├── Shape.tsx
│           ├── Table.tsx
│           ├── Chart.tsx
│           └── ...
├── scene-renderers/        # Different scene types
│   ├── Quiz/               # Quiz scene renderer
│   ├── Interactive/        # Interactive simulation renderer
│   └── PBL/                # Project-based learning renderer
├── generation/             # Generation UI
│   ├── LessonGenerationToolbar.tsx
│   └── GenerationProgress.tsx
├── workbench/              # Pro workbench UI
│   ├── ConversationPane.tsx
│   ├── CourseReferencePane.tsx
│   └── ...
├── chat/                   # Chat interface
│   ├── ChatArea.tsx
│   ├── SessionManagement.tsx
│   └── ...
├── settings/               # Settings panel
│   ├── ProviderSettings.tsx
│   ├── TTSSettings.tsx
│   ├── ASRSelector.tsx
│   └── ...
├── whiteboard/             # SVG whiteboard
│   ├── WhiteboardCanvas.tsx
│   ├── DrawingTools.tsx
│   └── ...
├── agent/                  # Agent UI
│   ├── AgentAvatar.tsx
│   ├── AgentConfig.tsx
│   └── ...
├── ui/                     # Base primitives (shadcn/ui + Radix)
│   ├── Button.tsx
│   ├── Input.tsx
│   ├── Dialog.tsx
│   └── ...
└── ...
```

**Slide Element Renderers:**
- Text elements (various formats, animations)
- Image elements (with positioning, sizing)
- Shape elements (rectangles, circles, arrows, etc.)
- Table elements (data tables)
- Chart elements (visualizations)
- Formula elements (LaTeX rendering)
- Code elements (syntax highlighting)

### VoiceStudio Desktop UI

**Electron-based Desktop Application:**

```
VoiceStudio/
├── electron/               # Electron main process
│   ├── main.ts            # Entry point
│   ├── preload.ts         # Preload scripts
│   └── ...
├── frontend/              # React UI
│   ├── src/
│   │   ├── components/
│   │   │   ├── VoiceCloning/
│   │   │   ├── Dubbing/
│   │   │   ├── VoiceDesign/
│   │   │   ├── Models/
│   │   │   └── ...
│   │   ├── hooks/
│   │   └── ...
│   └── ...
├── native/                # Native modules
└── ...
```

**Workspace UIs:**
1. **Voice Cloning Workspace**
   - Voice selection/list
   - Reference recording upload
   - Text input for generation
   - Model management

2. **Video Dubbing Workspace**
   - Video upload/import
   - Timeline-based editing
   - Voice assignment
   - Export controls

3. **Voice Design Workspace**
   - Voice parameter controls
   - Voice preview
   - Preset management

4. **Model Management Workspace**
   - Model list/installation
   - Model configuration
   - Update management

---

## Design Tools & Diagramming

### Archify (Interactive Diagramming)

**Purpose**: Turn ideas into interactive visual diagrams

**Core Capabilities:**
- Natural language to diagram (describe what you want)
- Interactive HTML output
- Exploration and customization
- Source linking (when reading repos)
- Path tracing
- Theme switching

**Architecture:**
```
┌─────────────────────────────────────────────────────────────┐
│                      Archify System                          │
├─────────────────────────────────────────────────────────────┤
│  Input Layer                                                 │
│  ├── Natural language description                            │
│  ├── Repository reading (optional)                           │
│  └── AI agent integration                                    │
├─────────────────────────────────────────────────────────────┤
│  Generation Engine                                           │
│  ├── Diagram generation (AI-powered)                         │
│  ├── Interactive HTML creation                               │
│  └── Customization hooks                                     │
├─────────────────────────────────────────────────────────────┤
│  Output                                                       │
│  ├── Interactive HTML diagram                                │
│  ├── Exploreable visualization                               │
│  ├── Customizable (AI commands)                              │
│  └── Shareable                                                │
└─────────────────────────────────────────────────────────────┘
```

**Usage Pattern:**
```bash
# Install as skill
npx skills add tt-a1i/archify -g

# Use with AI agent
# "Use Archify to diagram a web request: Browser calls the API,
#  the API checks Redis, and a cache miss queries PostgreSQL..."
```

**Integration:**
- Cursor
- Claude Code
- Codex CLI
- OpenCode
- Kimi Work (plugin store)
- Supercode (Editor's Choice skill)

---

## Generative UI Patterns

### From awesome-llm-apps

**Generative UI Agents:**

1. **Generative UI Starter Project**
   - Chat-driven kanban board
   - Collaborative agent-user editing
   - Real-time UI updates

2. **AI Financial Coach Agent**
   - Budget/savings/debt plans as interactive cards
   - Visual data representation
   - Actionable UI elements

3. **AI Dashboard Canvas Agent**
   - Describe dashboard in chat
   - Charts assemble on live canvas
   - Dynamic layout generation

4. **AI MCP App Builder**
   - Describe MCP app → get live sandboxed instance
   - Automatic UI generation
   - Instant deployment

5. **MCP Apps Generative UI Showcase**
   - MCP apps with real interactive UI
   - Flight search example
   - Live data integration

6. **AI Shadcn Component Generator**
   - Chat to production-ready shadcn components
   - Component customization via conversation
   - Code generation

7. **AI Deep Research Agent**
   - Tool calls render as live workspace cards
   - Visual research progress
   - Interactive results

### Generative UI Architecture Pattern

```typescript
// Pattern: AI generates UI components dynamically
interface GeneratedUIComponent {
  type: 'card' | 'form' | 'chart' | 'table' | 'dashboard';
  props: Record<string, unknown>;
  data: unknown;
  actions?: Action[];
}

class GenerativeUIController {
  async generate(components: string[]): Promise<GeneratedUIComponent[]> {
    // AI generates component descriptions
    const descriptions = await this.llm.generate(components);
    // Convert to actual components
    return descriptions.map(desc => this.renderComponent(desc));
  }

  renderComponent(desc: ComponentDescription): GeneratedUIComponent {
    // Map description to component
    // Populate with data
    // Add actions
    return component;
  }
}
```

---

## Real-time UI Features

### SSE (Server-Sent Events) Pattern

**From OpenMAIC Chat System:**
```typescript
// Client-side SSE connection
function ChatStream({ onMessage }) {
  const [eventSource, setEventSource] = useState(null);

  useEffect(() => {
    const es = new EventSource('/api/chat/stream');
    es.onmessage = (event) => {
      onMessage(JSON.parse(event.data));
    };
    setEventSource(es);
    return () => es.close();
  }, [onMessage]);

  return <ChatDisplay messages={messages} />;
}
```

**Server-side:**
```typescript
// API route for SSE
app.get('/api/chat/stream', (req, res) => {
  res.setHeader('Content-Type', 'text/event-stream');
  res.setHeader('Cache-Control', 'no-cache');
  res.setHeader('Connection', 'keep-alive');

  // Send messages as they occur
  agent.on('message', (msg) => {
    res.write(`data: ${JSON.stringify(msg)}\n\n`);
  });
});
```

### Real-time Collaboration Features

**From various projects:**
1. **Live cursors** (presence)
2. **Shared state updates**
3. **Conflict resolution** (CRDTs/OT)
4. **Offline sync**

### VoiceStudio Real-time Features
- Audio playback during generation
- Progress indicators
- Real-time preview
- Waveform visualization

---

## Responsive & Adaptive Design

### OpenMAIC Responsive Approach

**Interactive Mode Responsiveness:**
- Desktop: Full interactive experiences
- Tablet: Adapted layouts
- Mobile: Touch-optimized interactions

**From OpenMAIC docs:**
> "All generated interactive UI is fully responsive — desktop, tablet, or mobile."

**Testing approach:**
- Desktop viewport testing
- iPad viewport testing
- Phone viewport testing

### OpenWebUI Responsive Design
- Mobile-first chat interface
- Adaptive message layouts
- Touch-friendly controls
- Responsive media handling

---

## Design System Components

### Agency Agents - Design Division

**Specialized Design Agents:**

| Agent | Specialty | Use Case |
|-------|-----------|----------|
| UI Designer | Visual design, component libraries, design systems | Interface creation, brand consistency |
| UX Researcher | User testing, behavior analysis | Understanding users, usability testing |
| UX Architect | Technical architecture, CSS systems | Developer-friendly foundations |
| Brand Guardian | Brand identity, consistency, positioning | Brand strategy, guidelines |
| Visual Storyteller | Visual narratives, multimedia | Brand storytelling |
| Whimsy Injector | Personality, delight, playful interactions | Micro-interactions, Easter eggs |
| Image Prompt Engineer | AI image generation prompts | Midjourney, DALL-E, Stable Diffusion |
| Inclusive Visuals Specialist | Representation, bias mitigation | Culturally accurate AI images |
| Persona Walkthrough Specialist | Persona-driven cognitive walkthroughs | User reaction simulation |
| UI Finish-Gate Reviewer | Anti-generic UI finish gate | Evidence-based design review |

### Design System Principles (from multiple projects)

1. **Component Primitives (Radix/shadcn pattern)**
   - Accessible by default
   - Headless (logic without styling)
   - Composable

2. **Tailwind CSS Approach**
   - Utility-first
   - Consistent spacing/sizing
   - Theme customization
   - Dark mode support

3. **Design Token System**
   - Colors
   - Typography
   - Spacing
   - Shadows
   - Border radius

4. **Accessibility**
   - ARIA attributes
   - Keyboard navigation
   - Screen reader support
   - Focus management

5. **Animation**
   - Micro-interactions
   - Transitions
   - Loading states
   - Feedback animations

---

## Code Examples

### Next.js App Router Structure (OpenMAIC pattern)
```typescript
// app/layout.tsx
export default function RootLayout({ children }) {
  return (
    <html lang="en" className="dark">
      <body className="bg-background text-foreground">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}

// app/page.tsx
export default function HomePage() {
  return (
    <div className="container">
      <Header />
      <MainContent />
      <Footer />
    </div>
  );
}

// app/api/generate/route.ts
export async function POST(request: Request) {
  const body = await request.json();
  const result = await generateClassroom(body);
  return Response.json(result);
}
```

### Canvas-based Slide Renderer (OpenMAIC pattern)
```typescript
// components/slide-renderer/Editor/Canvas/SlideCanvas.tsx
'use client';

export function SlideCanvas({ slide, onUpdate }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [elements, setElements] = useState(slide.elements);

  // Render elements to canvas
  useEffect(() => {
    const canvas = canvasRef.current;
    const ctx = canvas.getContext('2d');
    // Draw all elements
    elements.forEach(el => renderElement(ctx, el));
  }, [elements]);

  // Handle element selection/interaction
  function handleCanvasClick(e) {
    const element = findElementAtPosition(e, elements);
    onUpdate({ type: 'SELECT', elementId: element.id });
  }

  return (
    <canvas
      ref={canvasRef}
      onClick={handleCanvasClick}
      className="w-full h-full"
    />
  );
}
```

### SVG Whiteboard (OpenMAIC pattern)
```typescript
// components/whiteboard/WhiteboardCanvas.tsx
'use client';

export function WhiteboardCanvas({ strokes, onStroke }) {
  const [currentStroke, setCurrentStroke] = useState(null);

  function handlePointerDown(e) {
    setCurrentStroke({
      points: [{ x: e.x, y: e.y }],
      tool: currentTool,
      color: currentColor,
      width: currentWidth,
    });
  }

  function handlePointerMove(e) {
    if (currentStroke) {
      currentStroke.points.push({ x: e.x, y: e.y });
      setCurrentStroke({ ...currentStroke });
    }
  }

  function handlePointerUp() {
    if (currentStroke) {
      onStroke(currentStroke);
      setCurrentStroke(null);
    }
  }

  return (
    <svg
      className="w-full h-full"
      onPointerDown={handlePointerDown}
      onPointerMove={handlePointerMove}
      onPointerUp={handlePointerUp}
      onPointerLeave={handlePointerUp}
    >
      {strokes.map((stroke, i) => (
        <Path key={i} d={pathFromPoints(stroke.points)} />
      ))}
      {currentStroke && (
        <Path d={pathFromPoints(currentStroke.points)} />
      )}
    </svg>
  );
}
```

### Real-time Chat Interface (OpenWebUI/OpenMAIC pattern)
```typescript
// components/chat/ChatInterface.tsx
'use client';

export function ChatInterface() {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState('');
  const [streaming, setStreaming] = useState(false);

  const sendMessage = async () => {
    const userMessage = { role: 'user', content: input };
    setMessages(prev => [...prev, userMessage]);
    setInput('');
    setStreaming(true);

    const assistantMessage = { role: 'assistant', content: '' };
    setMessages(prev => [...prev, assistantMessage]);

    // SSE streaming
    const response = await fetch('/api/chat', {
      method: 'POST',
      body: JSON.stringify({ message: input }),
    });

    const reader = response.body.getReader();
    const decoder = new TextDecoder();

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      const chunk = decoder.decode(value);
      const parsed = JSON.parse(chunk);
      setMessages(prev => prev.map((m, i) =>
        i === prev.length - 1 ? { ...m, content: m.content + parsed.content } : m
      ));
    }

    setStreaming(false);
  };

  return (
    <div className="chat-container">
      <MessageList messages={messages} />
      <MessageInput
        value={input}
        onChange={setInput}
        onSend={sendMessage}
        disabled={streaming}
      />
    </div>
  );
}
```

### Generative UI Component (Pattern from awesome-llm-apps)
```typescript
// components/generative/InteractiveCard.tsx
interface InteractiveCardProps {
  title: string;
  data: Record<string, unknown>;
  actions: Action[];
  onAction: (action: Action) => void;
}

export function InteractiveCard({ title, data, actions, onAction }: InteractiveCardProps) {
  return (
    <div className="card">
      <div className="card-header">
        <h2>{title}</h2>
      </div>
      <div className="card-body">
        {Object.entries(data).map(([key, value]) => (
          <div key={key} className="data-row">
            <span className="label">{formatLabel(key)}:</span>
            <span className="value">{formatValue(value)}</span>
          </div>
        ))}
      </div>
      {actions.length > 0 && (
        <div className="card-actions">
          {actions.map(action => (
            <button
              key={action.id}
              onClick={() => onAction(action)}
              className={action.variant}
            >
              {action.label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
```

### Dashboard Canvas (Pattern from awesome-llm-apps)
```typescript
// components/dashboard/DashboardCanvas.tsx
export function DashboardCanvas({ widgets, layout }) {
  const [widgets, setWidgets] = useState(widgets);
  const [layout, setLayout] = useState(layout);

  function addWidget(widgetConfig) {
    setWidgets(prev => [...prev, widgetConfig]);
  }

  function removeWidget(widgetId) {
    setWidgets(prev => prev.filter(w => w.id !== widgetId));
  }

  function updateWidgetPosition(widgetId, position) {
    setLayout(prev => ({
      ...prev,
      [widgetId]: position,
    }));
  }

  return (
    <div className="dashboard-canvas">
      {widgets.map(widget => (
        <Widget
          key={widget.id}
          config={widget}
          position={layout[widget.id]}
          onRemove={() => removeWidget(widget.id)}
          onMove={(pos) => updateWidgetPosition(widget.id, pos)}
        />
      ))}
      <WidgetPalette onAdd={addWidget} />
    </div>
  );
}
```

### Dialog Component (Radix/shadcn pattern)
```typescript
// components/ui/dialog.tsx
import * as DialogPrimitive from '@radix-ui/react-dialog';
import { X } from 'lucide-react';

export const Dialog = DialogPrimitive.Root;
export const DialogTrigger = DialogPrimitive.Trigger;
export const DialogContent = DialogPrimitive.Content.extend(
  'div',
  {
    className: 'fixed left-[50%] top-[50%] z-50 grid w-full max-w-lg translate-x-[-50%] translate-y-[-50%] gap-4 border bg-background p-6 shadow-lg duration-200 data-[state=open]:animate-in data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=open]:fade-in-0 data-[state=closed]:zoom-out-95 data-[state=open]:zoom-in-95 data-[state=closed]:slide-out-to-left-1/2 data-[state=closed]:slide-out-to-top-[48%] data-[state=open]:slide-in-from-left-1/2 data-[state=open]:slide-in-from-top-[48%] sm:rounded-lg',
  }
);
export const DialogHeader = ({ className, ...props }) => (
  <div className={`flex flex-col space-y-1.5 text-center sm:text-left ${className || ''}`} {...props} />
);
export const DialogFooter = ({ className, ...props }) => (
  <div className={`flex flex-col-reverse sm:flex-row sm:justify-end sm:space-x-2 ${className || ''}`} {...props} />
);
export const DialogTitle = DialogPrimitive.Title;
export const DialogDescription = DialogPrimitive.Description;
export const DialogClose = DialogPrimitive.Close;
```

---

## 📊 UI Technology Comparison

| Technology | Used By | Strengths | Best For |
|------------|---------|-----------|----------|
| Next.js + React | OpenMAIC, Coolify, OmniRoute, OpenWebUI | SSR, API routes, ecosystem | Complex web apps |
| Svelte | OpenWebUI | Simpler syntax, performance | Interactive UIs |
| Electron | VoiceStudio | Desktop app, native access | Desktop applications |
| Tailwind CSS | Most projects | Utility-first, consistent | Rapid UI development |
| Radix UI | OpenMAIC, others | Accessible primitives | Design systems |
| Canvas API | OpenMAIC (slides) | Custom rendering, animations | Interactive visuals |
| SVG | OpenMAIC (whiteboard) | Vector graphics, scaling | Drawing, diagrams |

---

## 🔑 Key Takeaways for Sangam

### Frontend Stack Recommendations
1. **Framework**: Next.js + React (best ecosystem support, proven in multiple projects)
2. **Styling**: Tailwind CSS + Radix/shadcn components
3. **State**: Zustand (used by OpenMAIC) or similar
4. **Real-time**: SSE for simple cases, WebSocket for bidirectional
5. **Charts/Visualization**: Canvas for custom, SVG for vector graphics

### UI Features to Implement
1. **Chat interface** (proven pattern from OpenWebUI, OpenMAIC)
2. **Dashboard/canvas** (from OmniRoute, awesome-llm-apps)
3. **Generative UI** (agents that create UI, from awesome-llm-apps)
4. **Real-time collaboration** (presence, live updates)
5. **Responsive design** (desktop, tablet, mobile)
6. **Dark mode** (expected in AI tools)
7. **i18n** (multiple language support)

### Component Architecture
1. **Base primitives** (accessible, headless)
2. **Domain components** (chat, slides, whiteboard, etc.)
3. **Feature modules** (generation, settings, workbench)
4. **Shared utilities** (hooks, helpers, types)

### Desktop Considerations
- Electron for full desktop app (VoiceStudio pattern)
- Or web-based with PWA capabilities
- Native features: file access, audio, notifications

---

*This documentation captures frontend/UI/UX patterns from multiple open-source projects for integration into Sangam.*
