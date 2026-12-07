# 🖼️ Image/Video/Vision: Comprehensive Technical Documentation

> **Archive note (2026-12-07):** Oct-2026 research on third-party projects; a historical research archive, not a Sangam current-state claim.

> **Purpose**: Detailed documentation of image generation, video processing, computer vision, multimedia handling, and visual AI capabilities from multiple open-source projects.

> **Source Projects**: VoiceStudio, OpenMAIC, awesome-llm-apps, agency-agents (design division), archify, OpenMAIC (interactive mode)

---

## 📚 Table of Contents

1. [Image Generation Systems](#image-generation-systems)
2. [Video Processing & Generation](#video-processing--generation)
3. [Computer Vision Capabilities](#computer-vision-capabilities)
4. [Multimedia Handling](#multimedia-handling)
5. [Interactive Visualizations](#interactive-visualizations)
6. [Design & Creative Tools](#design--creative-tools)
7. [Export & Rendering](#export--rendering)
8. [Code Examples](#code-examples)

---

## Image Generation Systems

### Provider Integration Patterns (from OpenMAIC)

**Supported Image Providers:**
```yaml
# openmaic.yml
providers:
  openai-image:
    preset: openai
    apiKey: ${OPENAI_API_KEY}
  minimax-image:
    preset: minimax
    apiKey: ${MINIMAX_API_KEY}
  lemonade-image:
    preset: lemonade-image
    baseUrl: http://localhost:13305/v1

slots:
  image: minimax-image  # Default image provider
```

**Image Generation Configuration:**
```typescript
interface ImageGenerationRequest {
  prompt: string;
  model?: string;
  width?: number;      // 256, 512, 1024, etc.
  height?: number;
  quality?: 'standard' | 'hd';
  style?: 'vivid' | 'natural';
  seed?: number;
  numberOfImages?: number;
}

interface ImageGenerationResult {
  images: Array<{
    url: string;
    width: number;
    height: number;
    revision: number;
  }>;
  created: number;
}
```

### Image Generation in Classroom Context (OpenMAIC)

**Use Cases:**
- Generate illustrations for slides
- Create visual aids for explanations
- Produce diagrams and visualizations
- Generate character/agent images

**Integration with Classroom Generation:**
```typescript
// During scene generation
async function generateSceneImage(scene: Scene): Promise<ImageAsset> {
  const prompt = buildImagePrompt(scene);

  const result = await imageProvider.generate({
    prompt,
    width: scene.preferredImageWidth || 1024,
    height: scene.preferredImageHeight || 768,
    style: scene.imageStyle,
  });

  return {
    id: generateId(),
    url: result.images[0].url,
    width: result.images[0].width,
    height: result.images[0].height,
    sceneId: scene.id,
  };
}
```

### Image Prompting from Agency Agents

**Image Prompt Engineer Agent:**
- Specializes in AI image generation prompts
- Works with Midjourney, DALL-E, Stable Diffusion
- Photography prompts
- Artistic style guidance
- Composition and lighting expertise

**Prompt Engineering Techniques:**
```python
# Prompt structure for image generation
def build_image_prompt(
    subject: str,
    style: str = "photorealistic",
    lighting: str = "natural",
    composition: str = "rule of thirds",
    mood: str = "neutral",
    technical: str = "8k, highly detailed"
) -> str:
    return f"""
    {subject},
    {style},
    {lighting} lighting,
    {composition} composition,
    {mood} mood,
    {technical}
    """
```

### Local Image Generation (Lemonade)

**Lemonade Local AI Provider:**
```yaml
providers:
  lemonade-image:
    preset: lemonade-image
    baseUrl: http://localhost:13305/v1

slots:
  image: lemonade-image  # Local image generation
```

**Benefits:**
- No API keys required
- Privacy (images generated locally)
- No per-image costs
- Offline capability

---

## Video Processing & Generation

### Video Export Pipeline (OpenMAIC)

**Hyperframes-based rendering:**
```typescript
// Browser generates project
async function exportVideo(classroomId: string): Promise<ExportJob> {
  // 1. Generate Hyperframes project in browser
  const project = await generateHyperframesProject(classroomId);

  // 2. Submit to render service
  const response = await fetch('/api/export-video/render', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ project }),
  });

  const job = await response.json();

  return {
    jobId: job.id,
    statusUrl: `/api/export-video/status/${job.id}`,
  };
}
```

**Render Service Requirements:**
- Chromium browser
- FFmpeg
- Node.js 22
- Isolated container (for security)
- Configurable concurrency

**Configuration:**
```yaml
# docker-compose.yml (video-export profile)
services:
  render-service:
    build:
      context: ./render-service
      args:
        RENDER_MAX_CONCURRENCY: 4
    ports:
      - "3001:3001"
    volumes:
      - render-cache:/cache
```

### Video Dubbing (VoiceStudio)

**Full dubbing pipeline:**
```
1. Upload video
   ↓
2. Extract audio track
   ↓
3. Transcribe audio (ASR)
   ↓
4. Translate text (if needed)
   ↓
5. Generate new speech (TTS)
   ↓
6. Sync audio timing
   ↓
7. Mix with video
   ↓
8. Export final video
```

**Dubbing Features:**
- Timeline-based editing
- Waveform visualization
- Timing adjustment
- Multiple voice options
- Batch processing

**Technical Implementation:**
```typescript
interface DubbingJob {
  id: string;
  videoId: string;
  sourceLanguage: string;
  targetLanguage: string;
  status: 'pending' | 'extracting' | 'transcribing' | 'translating' |
          'generating' | 'syncing' | 'exporting' | 'completed' | 'failed';
  progress: number;
  errorMessage?: string;
}

async function processDubbingJob(job: DubbingJob): Promise<void> {
  await updateJobStatus(job.id, 'extracting');
  const audio = await extractAudio(job.videoId);

  await updateJobStatus(job.id, 'transcribing');
  const transcript = await transcribe(audio, job.sourceLanguage);

  await updateJobStatus(job.id, 'translating');
  const translated = await translate(transcript, job.targetLanguage);

  await updateJobStatus(job.id, 'generating');
  const newAudio = await generateSpeech(translated, job.targetVoice);

  await updateJobStatus(job.id, 'syncing');
  const syncedAudio = await syncTiming(newAudio, audio.duration);

  await updateJobStatus(job.id, 'exporting');
  const finalVideo = await mixAudioVideo(job.videoId, syncedAudio);

  await updateJobStatus(job.id, 'completed');
  await saveResult(job.id, finalVideo);
}
```

### Video Keyframe Extraction (OpenMAIC)

**Local extraction with ffmpeg:**
```typescript
// Extract keyframes from video
async function extractKeyframes(videoPath: string, fps: number = 1): Promise<string[]> {
  const outputPattern = `/tmp/keyframes/frame_%04d.png`;

  await execFile('ffmpeg', [
    '-i', videoPath,
    '-vf', `fps=${fps}`,
    '-q:v', '2',
    outputPattern,
  ]);

  // Read generated frames
  const frames = glob.sync(outputPattern);
  return frames;
}

// Extract audio transcript
async function extractTranscript(videoPath: string, asrProvider: ASRProvider): Promise<Transcript> {
  const audioPath = '/tmp/extracted-audio.wav';

  await execFile('ffmpeg', [
    '-i', videoPath,
    '-vn',           // No video
    '-acodec', 'pcm_s16le',  // WAV format
    '-ar', '16000',  // 16kHz sample rate
    '-f', 'wav',
    audioPath,
  ]);

  const transcript = await asrProvider.transcribe(audioPath);

  return transcript;
}
```

**Requirements:**
- System ffmpeg package installed
- ffmpeg and ffprobe on PATH
- Optional: ASR provider for transcription

### Video Generation from Slides (OpenMAIC)

**Slide-to-video pipeline:**
1. Render each slide as image
2. Add transitions between slides
3. Add narration audio
4. Add effects (spotlight, laser pointer)
5. Compile to video

**Effects Supported:**
- Spotlight effect (highlighting areas)
- Laser pointer animation
- Text animations
- Transition effects

---

## Computer Vision Capabilities

### Vision RAG (from awesome-llm-apps)

**Vision RAG Capabilities:**
- Ask questions about images
- Ask questions about PDF pages
- Multi-modal document understanding
- Visual content analysis

**Implementation Pattern:**
```python
# Vision RAG agent
class VisionRAGAgent:
    def __init__(self, vector_store, llm):
        self.vector_store = vector_store
        self.llm = llm

    async def answer_question(self, image: Image, question: str) -> str:
        # Extract image features/embeddings
        image_embedding = await self.extract_image_embedding(image)

        # Find relevant context
        context = await self.vector_store.search(
            embedding=image_embedding,
            top_k=5
        )

        # Build prompt with image context
        prompt = self.build_vision_prompt(image, question, context)

        # Generate answer
        response = await self.llm.generate(prompt)

        return response.text

    async def extract_image_embedding(self, image: Image) -> List[float]:
        # Use vision model to extract embedding
        pass
```

### Image Analysis Agents (awesome-llm-apps)

**AI Medical Imaging Agent:**
- Diagnostic analysis of X-rays and scans
- Uses Gemini for medical image understanding
- Provides preliminary analysis (not diagnosis)
- Requires appropriate disclaimers

**AI Meme Generator Agent:**
- Uses browser automation (not image API)
- Drives real browser for meme creation
- Scrapes templates
- Adds custom text

### Multimodal Analysis

**From awesome-llm-apps Multimodal Agents:**
- Video analysis plus web search
- Image understanding
- Document analysis (including visual elements)
- Combined text + vision processing

---

## Multimedia Handling

### Document Media Extraction (OpenMAIC)

**Supported media extraction:**
```typescript
interface MediaExtraction {
  // PDF
  pdf?: {
    text: string;
    pages: Array<{
      pageNumber: number;
      text: string;
      images: Image[];
    }>;
  };

  // Audio
  audio?: {
    transcript: Transcript;
    duration: number;
    format: string;
  };

  // Video
  video?: {
    transcript: Transcript;
    duration: number;
    keyframes: Image[];
    thumbnail?: Image;
  };

  // Image
  image?: {
    description: string;
    extractedText?: string;  // OCR
  };
}
```

**Extraction Providers:**
- MinerU (advanced: tables, formulas, OCR)
- FunASR (local speech recognition)
- Local ffmpeg/ffprobe (video/audio)
- Cloud providers (AliDocMind)

### Supported Input Formats (OpenMAIC)

**Document inputs:**
- PDF
- Word documents (.docx)
- PowerPoint (.pptx)
- Spreadsheets (.xlsx, .csv)
- Text files (.txt, .md)
- Images (.png, .jpg, .webp, etc.)
- Audio (.mp3, .wav, .m4a, etc.)
- Video (.mp4, .mov, .webm, etc.)

### Audio Processing

**From VoiceStudio:**
- Audio format conversion
- Audio normalization
- Noise reduction (depending on engine)
- Voice isolation (some engines)

**From OpenMAIC:**
- Audio extraction from video
- Audio transcription
- Audio quality optimization

---

## Interactive Visualizations

### OpenMAIC Deep Interactive Mode

**Five Types of Interactive UI:**

**1. 3D Visualization**
```typescript
// Three.js-based 3D visualization
interface ThreeDScene {
  objects: ThreeDObject[];
  camera: CameraConfig;
  lighting: LightingConfig;
  interactivity: {
    rotate?: boolean;
    zoom?: boolean;
    pan?: boolean;
    clickHandler?: (object: ThreeDObject) => void;
  };
}

// AI-generated 3D content
async function generate3DScene(topic: string): Promise<ThreeDScene> {
  // AI generates scene configuration
  const config = await llm.generate(`
    Create a 3D visualization for: ${topic}
    Include objects, camera position, lighting, and interactions.
  `);

  return JSON.parse(config);
}
```

**2. Simulation**
```typescript
// Interactive simulation
interface Simulation {
  type: 'physics' | 'math' | 'economic' | 'ecological' | string;
  parameters: Record<string, Parameter>;
  state: SimulationState;
  controls: SimulationControl[];
  visualization: VisualizationConfig;
}

// Example: physics simulation
const physicsSimulation: Simulation = {
  type: 'physics',
  parameters: {
    gravity: { value: 9.8, min: 0, max: 20, step: 0.1 },
    mass: { value: 1, min: 0.1, max: 10, step: 0.1 },
    initialVelocity: { value: 0, min: -50, max: 50, step: 1 },
  },
  state: {
    position: 0,
    velocity: 0,
    time: 0,
  },
  controls: ['start', 'pause', 'reset', 'step'],
  visualization: {
    type: 'chart',
    xAxis: 'time',
    yAxis: 'position',
  },
};
```

**3. Game**
```typescript
// Knowledge-based mini-game
interface EducationalGame {
  topic: string;
  type: 'quiz' | 'puzzle' | 'matching' | 'adventure' | string;
  questions: Question[];
  scoring: ScoringConfig;
  feedback: FeedbackConfig;
}

// AI generates game content
async function generateEducationalGame(topic: string): Promise<EducationalGame> {
  const gameConfig = await llm.generate(`
    Create an educational game about: ${topic}
    Include questions, answers, scoring, and feedback.
  `);

  return JSON.parse(gameConfig);
}
```

**4. Mind Map**
```typescript
// Knowledge organization
interface MindMap {
  centralTopic: string;
  nodes: MindMapNode[];
  connections: MindMapConnection[];
  layout: 'tree' | 'radial' | 'freeform';
  styling: MindMapStyling;
}

interface MindMapNode {
  id: string;
  text: string;
  level: number;
  children?: string[];  // Node IDs
  metadata?: Record<string, any>;
}
```

**5. Online Programming**
```typescript
// In-browser coding environment
interface CodeEnvironment {
  language: string;
  code: string;
  compiler: {
    type: 'webassembly' | 'api' | 'iframe';
    config?: Record<string, any>;
  };
  output: {
    console: string[];
    visualizations: Visualization[];
    errors: CodeError[];
  };
  controls: {
    run: boolean;
    reset: boolean;
    save: boolean;
  };
}

// AI can guide through coding
async function createCodingExercise(topic: string): Promise<CodeEnvironment> {
  const exercise = await llm.generate(`
    Create a coding exercise about: ${topic}
    Include starter code, hints, and solution.
  `);

  return JSON.parse(exercise);
}
```

### AI Teacher Guidance in Interactive Mode

**Capabilities:**
- Highlight key areas
- Set simulation conditions
- Provide hints
- Direct attention at right moments
- Operate UI to demonstrate concepts

```typescript
// Teacher guidance actions
interface TeacherAction {
  type: 'highlight' | 'set_parameter' | 'hint' | 'focus' | 'demonstrate';
  target?: string;
  content?: string;
  timing?: {
    delay?: number;
    duration?: number;
  };
}

// Example: Teacher guides student through simulation
const guidanceSequence: TeacherAction[] = [
  { type: 'highlight', target: 'gravity-slider', content: 'Let\'s start by looking at gravity' },
  { type: 'set_parameter', target: 'gravity', content: 'Set gravity to 9.8 m/s²', parameter: { name: 'gravity', value: 9.8 } },
  { type: 'hint', content: 'What do you think will happen if we drop an object?' },
  { type: 'demonstrate', content: 'Watch how the object falls' },
];
```

### Responsive Interactive UI

**From OpenMAIC:**
> "All generated interactive UI is fully responsive — desktop, tablet, or mobile."

**Device-specific considerations:**
- Desktop: Full interaction capabilities
- Tablet: Touch-optimized controls
- Mobile: Simplified layouts, touch gestures

---

## Design & Creative Tools

### Archify (Interactive Diagramming)

**Capabilities:**
- Natural language to diagram
- Interactive HTML output
- Repository visualization
- Path tracing
- Theme customization

**Architecture Diagrams:**
```bash
# Describe architecture to Archify
"Use Archify to diagram a web request:
 Browser calls the API,
 the API checks Redis,
 and a cache miss queries PostgreSQL and fills the cache."
```

**Then continue with:**
- "Add authentication"
- "Highlight the cache-miss path"
- "Switch to the light theme"

### Design Agent Capabilities (from Agency Agents)

**Design Division Agents:**

| Agent | Capability | Use |
|-------|------------|-----|
| UI Designer | Visual design, component libraries | Interface creation |
| UX Researcher | User testing, behavior analysis | User understanding |
| UX Architect | Technical architecture, CSS systems | Implementation foundations |
| Brand Guardian | Brand identity, consistency | Brand guidelines |
| Visual Storyteller | Visual narratives, multimedia | Brand storytelling |
| Whimsy Injector | Personality, delight, micro-interactions | User delight |
| Image Prompt Engineer | AI image prompts | Midjourney, DALL-E, Stable Diffusion |
| Inclusive Visuals Specialist | Representation, bias mitigation | Authentic imagery |
| Persona Walkthrough Specialist | Persona-driven walkthroughs | UX evaluation |
| UI Finish-Gate Reviewer | Anti-generic UI review | Quality gate |

### Visual Content Generation

**From awesome-llm-apps Generative UI:**
- Chat-driven kanban boards
- Dashboard canvases with charts
- Interactive cards
- Component generators
- UI feedback systems

**Shadcn Component Generator:**
```typescript
// AI generates shadcn components
interface ComponentRequest {
  name: string;
  description: string;
  props?: PropDefinition[];
  variants?: Variant[];
  features?: string[];
}

// AI generates production-ready component
async function generateComponent(request: ComponentRequest): Promise<ComponentCode> {
  const prompt = `
    Generate a shadcn/ui component:
    Name: ${request.name}
    Description: ${request.description}
    Props: ${JSON.stringify(request.props)}
    Variants: ${JSON.stringify(request.variants)}
    Features: ${request.features?.join(', ')}

    Use Tailwind CSS, Radix UI primitives, and follow shadcn patterns.
  `;

  const code = await llm.generate(prompt);

  return {
    component: code,
    usageExample: generateUsageExample(request),
    test: generateTest(request),
  };
}
```

---

## Export & Rendering

### PPTX Export (OpenMAIC)

**PowerPoint generation:**
```typescript
// Generate editable PPTX
async function exportToPPTX(course: Course): Promise<Blob> {
  const pptx = new PptxGenJS({
    orientation: 'landscape',
    aspectRatio: '16:9',
  });

  for (const slide of course.slides) {
    const pptxSlide = pptx.addSlide();

    // Add slide title
    if (slide.title) {
      pptxSlide.addText(slide.title, {
        x: 0.5,
        y: 0.3,
        w: 9,
        h: 0.8,
        fontSize: 32,
        fontFace: 'Arial',
        color: '333333',
      });
    }

    // Add content based on slide type
    for (const element of slide.elements) {
      switch (element.type) {
        case 'text':
          pptxSlide.addText(element.content, {
            x: element.x,
            y: element.y,
            w: element.width,
            h: element.height,
            fontSize: element.fontSize,
          });
          break;
        case 'image':
          await pptxSlide.addImage(element.url, {
            x: element.x,
            y: element.y,
            w: element.width,
            h: element.height,
          });
          break;
        case 'chart':
          // Chart conversion
          break;
      }
    }
  }

  return await pptx.writeFile({ returnBlob: true });
}
```

**Features:**
- Editable slides (not just images)
- Preserves images, charts, formulas
- LaTeX formula support (via MathML conversion)

### HTML Export (OpenMAIC)

**Self-contained interactive HTML:**
```typescript
// Generate standalone HTML
async function exportToHTML(course: Course, options: {
  inlineAssets?: boolean;
  offlineMode?: boolean;
}): Promise<string> => {
  let html = `<!DOCTYPE html>
<html lang="${course.language}">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>${course.title}</title>
  `;

  // Include CSS
  html += `<style>${generateCSS(course.styles)}</style>`;

  // For offline mode, inline external assets
  if (options.inlineAssets) {
    html += await inlineExternalAssets(course);
  } else {
    html += `<script src="https://cdn.tailwindcss.com"><\/script>`;
    // ... other CDN links
  }

  html += `</head><body>`;

  // Render slides
  for (const slide of course.slides) {
    html += renderSlide(slide);
  }

  html += `</body></html>`;

  return html;
}
```

**Offline Mode Features:**
- Inline external assets as data: URIs
- Include KaTeX, Three.js, Tailwind, Google Fonts
- No CDN contact at playback time
- Works in air-gapped/intranet environments

### Video Export (OpenMAIC)

**MP4 generation pipeline:**
1. Browser generates Hyperframes project (ZIP)
2. Project sent to render service
3. Render service uses Chromium + FFmpeg
4. Renders frames
5. Encodes to MP4
6. Returns downloadable video

**Fallback:**
- Without render service: download ZIP for local CLI rendering

---

## Code Examples

### Image Generation Service
```typescript
// services/image-generation.ts
import { createProvider } from './provider-factory';

interface ImageProvider {
  generate(request: ImageGenerationRequest): Promise<ImageGenerationResult>;
  getModels(): Promise<string[]>;
}

class ImageGenerationService {
  private providers: Map<string, ImageProvider> = new Map();

  registerProvider(name: string, provider: ImageProvider) {
    this.providers.set(name, provider);
  }

  async generateImage(
    prompt: string,
    options: ImageGenerationOptions = {}
  ): Promise<ImageResult> {
    const providerName = options.provider || this.defaultProvider;
    const provider = this.providers.get(providerName);

    if (!provider) {
      throw new Error(`Provider ${providerName} not found`);
    }

    const request: ImageGenerationRequest = {
      prompt,
      model: options.model,
      width: options.width || 1024,
      height: options.height || 768,
      quality: options.quality,
      style: options.style,
      seed: options.seed,
      numberOfImages: options.numberOfImages || 1,
    };

    const startTime = Date.now();
    const result = await provider.generate(request);
    const duration = Date.now() - startTime;

    console.log('Image generation completed', {
      provider: providerName,
      promptLength: prompt.length,
      duration,
      imageCount: result.images.length,
    });

    return {
      images: result.images.map(img => ({
        url: img.url,
        width: img.width,
        height: img.height,
        provider: providerName,
      })),
      created: result.created,
      usage: {
        duration,
        provider: providerName,
      },
    };
  }

  async generateClassroomIllustration(
    topic: string,
    context: IllustrationContext
  ): Promise<ImageResult> {
    const prompt = buildIllustrationPrompt(topic, context);

    return this.generateImage(prompt, {
      provider: context.imageProvider,
      style: context.style,
      width: 1024,
      height: 768,
    });
  }
}

// Provider implementations
class OpenAIImageProvider implements ImageProvider {
  private client: OpenAI;

  constructor(apiKey: string) {
    this.client = new OpenAI({ apiKey });
  }

  async generate(request: ImageGenerationRequest): Promise<ImageGenerationResult> {
    const response = await this.client.images.generate({
      prompt: request.prompt,
      model: request.model || 'dall-e-3',
      size: `${request.width}x${request.height}`,
      quality: request.quality || 'standard',
      style: request.style || 'vivid',
      n: request.numberOfImages || 1,
    });

    return {
      images: response.data.map(img => ({
        url: img.url!,
        width: request.width,
        height: request.height,
        revision: response.created,
      })),
      created: response.created,
    };
  }

  async getModels(): Promise<string[]> {
    return ['dall-e-2', 'dall-e-3'];
  }
}
```

### Video Dubbing Service
```typescript
// services/video-dubbing.ts
import { execFile } from 'child_process';
import { promisify } from 'util';
import { transcribe } from './asr';
import { translate } from './translation';
import { synthesizeSpeech } from './tts';

const execFileAsync = promisify(execFile);

interface DubbingRequest {
  videoPath: string;
  sourceLanguage: string;
  targetLanguage: string;
  voiceId?: string;
  preserveTiming?: boolean;
}

interface DubbingResult {
  outputPath: string;
  originalDuration: number;
  newDuration: number;
}

class VideoDubbingService {
  async dubVideo(request: DubbingRequest): Promise<DubbingResult> {
    const tempDir = await createTempDir();

    try {
      // Step 1: Extract audio
      const audioPath = await this.extractAudio(request.videoPath, tempDir);

      // Step 2: Get video duration
      const { duration } = await this.getVideoInfo(request.videoPath);

      // Step 3: Transcribe
      const transcript = await transcribe(audioPath, request.sourceLanguage);

      // Step 4: Translate
      const translated = await translate(
        transcript,
        request.sourceLanguage,
        request.targetLanguage
      );

      // Step 5: Generate speech
      const dubbedAudioPath = await synthesizeSpeech(
        translated.text,
        request.voiceId,
        tempDir,
        { speed: this.calculateSpeed(transcript, translated) }
      );

      // Step 6: Sync and mix
      const outputPath = await this.mixAudioVideo(
        request.videoPath,
        dubbedAudioPath,
        tempDir,
        { preserveTiming: request.preserveTiming }
      );

      return {
        outputPath,
        originalDuration: duration,
        newDuration: await this.getAudioDuration(dubbedAudioPath),
      };
    } finally {
      // Cleanup temp files
      await this.cleanupTempDir(tempDir);
    }
  }

  private async extractAudio(videoPath: string, outputDir: string): Promise<string> {
    const audioPath = path.join(outputDir, 'audio.wav');

    await execFileAsync('ffmpeg', [
      '-i', videoPath,
      '-vn',
      '-acodec', 'pcm_s16le',
      '-ar', '16000',
      '-f', 'wav',
      audioPath,
    ]);

    return audioPath;
  }

  private async getVideoInfo(videoPath: string): Promise<{ duration: number; resolution: string }> {
    const { stdout } = await execFileAsync('ffprobe', [
      '-v', 'quiet',
      '-print_format', 'json',
      '-show_format',
      videoPath,
    ]);

    const info = JSON.parse(stdout);
    return {
      duration: parseFloat(info.format.duration),
      resolution: info.format.tags?.RESOLUTION || 'unknown',
    };
  }

  private calculateSpeed(original: Transcript, translated: TranslatedText): number {
    // Adjust speaking speed based on text length change
    const ratio = translated.wordCount / original.wordCount;
    return Math.min(1.5, Math.max(0.5, ratio));
  }

  private async mixAudioVideo(
    videoPath: string,
    audioPath: string,
    outputDir: string,
    options: { preserveTiming?: boolean }
  ): Promise<string> {
    const outputPath = path.join(outputDir, 'dubbed.mp4');

    const args = [
      '-i', videoPath,
      '-i', audioPath,
      '-c:v', 'copy',  // Copy video stream
      '-c:a', 'aac',   // Encode audio to AAC
      '-shortest',     // Match shortest stream
    ];

    if (!options.preserveTiming) {
      args.push('-filter:a', 'atempo=1.0');
    }

    args.push(outputPath);

    await execFileAsync('ffmpeg', args);

    return outputPath;
  }
}
```

### Interactive 3D Scene Generation
```typescript
// components/interactive/ThreeDScene.tsx
'use client';

import { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';

interface ThreeDSceneProps {
  config: ThreeDSceneConfig;
  onObjectClick?: (objectId: string) => void;
  isGuided?: boolean;
  guidanceSequence?: TeacherAction[];
}

export function ThreeDScene({ config, onObjectClick, isGuided, guidanceSequence }: ThreeDSceneProps) {
  const mountRef = useRef<HTMLDivElement>(null);
  const sceneRef = useRef<THREE.Scene | null>(null);
  const [isPlaying, setIsPlaying] = useState(false);

  useEffect(() => {
    if (!mountRef.current) return;

    // Scene setup
    const scene = new THREE.Scene();
    sceneRef.current = scene;

    // Camera
    const camera = new THREE.PerspectiveCamera(
      config.camera.fov || 75,
      mountRef.current.clientWidth / mountRef.current.clientHeight,
      0.1,
      1000
    );
    camera.position.set(
      config.camera.position.x,
      config.camera.position.y,
      config.camera.position.z
    );

    // Renderer
    const renderer = new THREE.WebGLRenderer({ antialias: true });
    renderer.setSize(mountRef.current.clientWidth, mountRef.current.clientHeight);
    mountRef.current.appendChild(renderer.domElement);

    // Lighting
    config.lighting.forEach(lightConfig => {
      const light = createLight(lightConfig);
      scene.add(light);
    });

    // Objects
    const objects: THREE.Mesh[] = [];
    config.objects.forEach(objConfig => {
      const object = createObject(objConfig);
      object.userData.id = objConfig.id;
      scene.add(object);
      objects.push(object);
    });

    // Interactivity
    let isDragging = false;
    let previousMousePosition = { x: 0, y: 0 };

    if (config.interactivity.rotate) {
      mountRef.current.addEventListener('mousedown', (e) => {
        isDragging = true;
        previousMousePosition = { x: e.clientX, y: e.clientY };
      });

      mountRef.current.addEventListener('mousemove', (e) => {
        if (!isDragging) return;

        const deltaMove = {
          x: e.clientX - previousMousePosition.x,
          y: e.clientY - previousMousePosition.y,
        };

        objects.forEach(obj => {
          obj.rotation.y += deltaMove.x * 0.01;
          obj.rotation.x += deltaMove.y * 0.01;
        });

        previousMousePosition = { x: e.clientX, y: e.clientY };
      });

      mountRef.current.addEventListener('mouseup', () => {
        isDragging = false;
      });
    }

    // Click handler
    if (onObjectClick) {
      mountRef.current.addEventListener('click', (e) => {
        const mouse = new THREE.Vector2();
        mouse.x = (e.clientX / mountRef.current!.clientWidth) * 2 - 1;
        mouse.y = -(e.clientY / mountRef.current!.clientHeight) * 2 + 1;

        const raycaster = new THREE.Raycaster();
        raycaster.setFromCamera(mouse, camera);

        const intersects = raycaster.intersectObjects(objects);
        if (intersects.length > 0) {
          const objectId = intersects[0].object.userData.id;
          onObjectClick(objectId);
        }
      });
    }

    // Animation loop
    const animate = () => {
      requestAnimationFrame(animate);
      renderer.render(scene, camera);
    };

    animate();

    // Cleanup
    return () => {
      renderer.dispose();
      mountRef.current?.removeChild(renderer.domElement);
    };
  }, [config]);

  return (
    <div ref={mountRef} className="w-full h-full">
      {config.interactivity.legend && (
        <div className="absolute bottom-4 left-4 bg-black/50 p-2 rounded">
          {config.interactivity.legend}
        </div>
      )}
    </div>
  );
}

function createLight(config: LightingConfig): THREE.Light {
  switch (config.type) {
    case 'ambient':
      return new THREE.AmbientLight(config.color, config.intensity);
    case 'directional':
      const light = new THREE.DirectionalLight(config.color, config.intensity);
      light.position.set(config.position.x, config.position.y, config.position.z);
      return light;
    case 'point':
      const pointLight = new THREE.PointLight(config.color, config.intensity);
      pointLight.position.set(config.position.x, config.position.y, config.position.z);
      return pointLight;
    default:
      return new THREE.AmbientLight(0xffffff, 0.5);
  }
}

function createObject(config: ObjectConfig): THREE.Mesh {
  let geometry: THREE.BufferGeometry;

  switch (config.type) {
    case 'sphere':
      geometry = new THREE.SphereGeometry(config.radius, 32, 32);
      break;
    case 'box':
      geometry = new THREE.BoxGeometry(config.width, config.height, config.depth);
      break;
    case 'cylinder':
      geometry = new THREE.CylinderGeometry(config.radiusTop, config.radiusBottom, config.height, 32);
      break;
    default:
      geometry = new THREE.BoxGeometry(1, 1, 1);
  }

  const material = new THREE.MeshStandardMaterial({
    color: config.color,
    roughness: config.roughness ?? 0.5,
    metalness: config.metalness ?? 0,
  });

  const mesh = new THREE.Mesh(geometry, material);
  mesh.position.set(config.position.x, config.position.y, config.position.z);

  if (config.rotation) {
    mesh.rotation.set(config.rotation.x, config.rotation.y, config.rotation.z);
  }

  return mesh;
}
```

### Educational Game Generator
```typescript
// generators/game-generator.ts
interface Question {
  id: string;
  question: string;
  type: 'multiple_choice' | 'true_false' | 'fill_blank' | 'matching';
  options?: string[];
  correctAnswer: string | string[];
  explanation: string;
  difficulty: 'easy' | 'medium' | 'hard';
}

interface EducationalGame {
  title: string;
  topic: string;
  description: string;
  questions: Question[];
  scoring: {
    pointsPerCorrect: number;
    timeBonus: boolean;
    streakBonus: boolean;
  };
  feedback: {
    onCorrect: string;
    onIncorrect: string;
    showExplanation: boolean;
  };
}

class GameGenerator {
  async generate(topic: string, difficulty: string = 'mixed'): Promise<EducationalGame> {
    const prompt = `
      Create an educational game about: ${topic}

      Requirements:
      - ${difficulty === 'mixed' ? 'Mix of easy, medium, and hard questions' : `All questions at ${difficulty} difficulty`}
      - At least 10 questions
      - Mix of question types (multiple choice, true/false, etc.)
      - Clear explanations for each answer
      - Engaging title and description
      - Appropriate for self-paced learning

      Output as JSON with this structure:
      {
        "title": "string",
        "topic": "string",
        "description": "string",
        "questions": [...],
        "scoring": {...},
        "feedback": {...}
      }
    `;

    const response = await llm.generate(prompt);
    const gameConfig = JSON.parse(response.text);

    return this.validateAndEnhance(gameConfig);
  }

  private validateAndEnhance(game: EducationalGame): EducationalGame {
    // Ensure minimum questions
    if (game.questions.length < 5) {
      // Add more questions
    }

    // Ensure variety in question types
    const typeCounts = countQuestionTypes(game.questions);
    if (Object.values(typeCounts).every(count => count === 0)) {
      // Add variety
    }

    return game;
  }
}
```

---

## 📊 Visual Technology Comparison

| Capability | OpenMAIC | VoiceStudio | awesome-llm-apps | Agency Design Agents |
|------------|----------|-------------|------------------|---------------------|
| **Image Generation** | ✅ (provider-based) | ❌ | ✅ (various) | ✅ (prompts) |
| **Video Generation** | ✅ (slide-to-video) | ✅ (dubbing) | ✅ (some agents) | ❌ |
| **Video Processing** | ✅ (keyframes, transcript) | ✅ (full dubbing) | ❌ | ❌ |
| **3D Visualization** | ✅ (interactive) | ❌ | ❌ | ❌ |
| **Simulations** | ✅ (interactive) | ❌ | ❌ | ❌ |
| **Educational Games** | ✅ (generated) | ❌ | ❌ | ❌ |
| **Mind Maps** | ✅ (interactive) | ❌ | ❌ | ❌ |
| **In-Browser Code** | ✅ (interactive) | ❌ | ❌ | ❌ |
| **Diagramming** | ❌ (use Archify) | ❌ | ❌ | ❌ |
| **Design Guidance** | ❌ (use agents) | ❌ | ❌ | ✅ (10 agents) |

---

## 🔑 Key Takeaways for Sangam

### Visual Capabilities to Implement

1. **Image Generation Integration**
   - Multiple providers (cloud + local)
   - Provider abstraction
   - Prompt engineering support
   - Context-aware generation

2. **Video Capabilities**
   - Video export from content
   - Video dubbing/dubbing workflow
   - Video analysis and extraction
   - Keyframe extraction

3. **Interactive Visualizations**
   - 3D scenes (Three.js or similar)
   - Physics/mathematical simulations
   - Educational games
   - Mind maps
   - Code execution environments

4. **Design Tools**
   - Diagram generation (Archify-like)
   - Component generation
   - Visual feedback systems

5. **Multimedia Processing**
   - Document media extraction
   - Audio/video handling
   - Format conversion
   - OCR capabilities

6. **Export Options**
   - PPTX (editable slides)
   - HTML (self-contained, offline-capable)
   - Video (MP4)
   - Multiple formats

### Technical Considerations

1. **Provider abstraction** for AI services
2. **Local processing options** for privacy/cost
3. **Progressive enhancement** for interactive features
4. **Responsive design** for all devices
5. **Offline capability** for exported content
6. **Performance optimization** for visual rendering
7. **Accessibility** in visual content

---

*This documentation captures image/video/vision patterns from multiple open-source projects for integration into Sangam.*
