# 🎙️ Voice/Audio/Speech: Comprehensive Technical Documentation

> **Archive note (2026-12-07):** Oct-2026 research on third-party projects; a historical research archive, not a Sangam current-state claim.

> **Purpose**: Detailed documentation of voice cloning, text-to-speech, speech-to-text, audio processing, and voice-related features from multiple open-source projects.

> **Source Projects**: VoiceStudio, OpenMAIC, awesome-llm-apps (voice agents), Browser Use

---

## 📚 Table of Contents

1. [VoiceStudio: Complete Voice Platform](#voicestudio-complete-voice-platform)
2. [Text-to-Speech (TTS) Systems](#text-to-speech-tts-systems)
3. [Speech-to-Text (STT/ASR) Systems](#speech-to-text-stt-asr-systems)
4. [Voice Cloning Technology](#voice-cloning-technology)
5. [Video Dubbing](#video-dubbing)
6. [Audiobook & Dictation](#audiobook--dictation)
7. [Integration Patterns](#integration-patterns)
8. [Local vs Cloud Processing](#local-vs-cloud-processing)
9. [Code Examples](#code-examples)

---

## VoiceStudio: Complete Voice Platform

### Overview

**VoiceStudio** is an open-source voice platform supporting:
- Voice cloning
- Voice design
- Video dubbing
- Dictation
- Transcription
- Audiobook creation
- Support for **646 languages**

**Architecture:**
```
┌─────────────────────────────────────────────────────────────┐
│                     VoiceStudio Platform                      │
├─────────────────────────────────────────────────────────────┤
│  Desktop Application (Electron)                               │
│  ├── Voice Cloning Workspace                                  │
│  ├── Voice Design Workspace                                   │
│  ├── Video Dubbing Workspace                                  │
│  ├── Model Management Workspace                               │
│  └── Dictation Widget (floating)                              │
├─────────────────────────────────────────────────────────────┤
│  Backend Services                                              │
│  ├── Speech Engine (k2-fsa/OmniVoice default)                 │
│  ├── Model Management                                           │
│  ├── Local API Server                                          │
│  └── MCP Server (for agents)                                   │
├─────────────────────────────────────────────────────────────┤
│  Supported Engines (plugable)                                  │
│  ├── OmniVoice (default)                                       │
│  ├── SpeechT5                                                    │
│  ├── Coqui TTS                                                   │
│  └── Other compatible engines                                   │
└─────────────────────────────────────────────────────────────┘
```

### Installation

```bash
# One-command install (macOS/Linux)
curl -fsSL https://voicestudio.sh/install | sh

# Windows (PowerShell)
irm https://voicestudio.sh/install | iex

# Specific version
curl -fsSL https://voicestudio.sh/install | sh -s -- --version X.Y.Z

# Build from source
curl -fsSL https://voicestudio.sh/install | sh -s -- --main
```

**Requirements:**
- macOS: Apple Silicon (native), Intel (app UI only, needs remote backend)
- Windows: x64, Windows on ARM (experimental)
- Linux: AMD64, ARM64
- Node.js 22+, Bun, Rust/Cargo (for building from source)

### Hardware Support

| Hardware | Support |
|----------|---------|
| NVIDIA GPU (Windows/Linux) | CUDA acceleration |
| Apple Silicon | Metal (MPS) acceleration |
| No dedicated GPU | CPU (slower, ~5GB PyTorch) |
| Windows on ARM | Experimental (native app, x64 Python under emulation) |
| Intel Mac | App UI only (needs remote backend) |

### Workspaces

#### 1. Voice Cloning Workspace

**Features:**
- Clone voices from reference recordings
- Built-in demo voices
- Clean reference recording requirements
- Text-to-speech with cloned voices

**Workflow:**
1. Open Voice Cloning workspace
2. Select or add voice (upload reference recording)
3. Enter text to synthesize
4. Generate audio

#### 2. Video Dubbing Workspace

**Features:**
- Upload video files
- Extract audio
- Translate/generate new audio
- Sync dubbed audio with video
- Export dubbed video

**Workflow:**
1. Upload video
2. Extract/analyze audio
3. Generate translated speech
4. Sync timing
5. Export

#### 3. Voice Design Workspace

**Features:**
- Design custom voices from description
- Adjust voice parameters
- Preview generated voices
- Save voice presets

**Voice Description Examples:**
- "Warm female teacher voice, calm and encouraging, mid-pitch"
- "Professional male narrator, deep and authoritative"
- "Cheerful child voice, bright and energetic"

#### 4. Model Management Workspace

**Features:**
- List installed models
- Download new models
- Update existing models
- Configure model settings

### Local API & MCP

**Local API:**
- REST API for integration
- Run speech tasks programmatically
- Connect from other applications

**MCP Server:**
- Model Context Protocol support
- agents can use voice capabilities
- Standardized tool interface

```bash
# Install skills for coding agents
npx skills add debpalash/VoiceStudio
```

---

## Text-to-Speech (TTS) Systems

### TTS Provider Options (from OpenMAIC)

**Cloud Providers:**
- OpenAI TTS
- Azure TTS
- Google Cloud TTS
- Amazon Polly
- Minimax TTS
- And more...

**Local Providers:**
- OmniVoice (VoiceStudio default)
- SpeechT5
- Coqui TTS
- VoxCPM2 (with voice cloning)
- Lemonade (local AI provider)

### TTS Configuration Pattern (OpenMAIC)

```yaml
# openmaic.yml
providers:
  openai-tts:
    preset: openai
    apiKey: ${OPENAI_API_KEY}
  azure-tts:
    preset: azure
    apiKey: ${AZURE_TTS_KEY}
    region: ${AZURE_REGION}
  minimax-tts:
    preset: minimax
    apiKey: ${MINIMAX_API_KEY}
  voxcpm:
    preset: voxcpm-tts
    baseUrl: http://localhost:8000/v1
    options:
      backend: vllm-omni  # or python-api, nano-vllm
  lemonade-tts:
    preset: lemonade-tts
    baseUrl: http://localhost:13305/v1

slots:
  tts: openai-tts  # Default TTS provider
```

### TTS Voice Management (VoxCPM2 Pattern)

**Three Voice Modes:**

1. **Auto Voice** (default)
   - AI generates voice prompt from agent persona
   - No manual setup required
   - Different voices for different agents

2. **Prompt Voice**
   - Describe voice in natural language
   - Example: "warm female teacher voice, calm and encouraging, mid-pitch"
   - Consistent voice across generations

3. **Clone Voice**
   - Upload reference audio clip
   - Or record in browser
   - Voice stored locally (IndexedDB)
   - Sent to TTS backend on each synthesis

### TTS Quality Considerations

**Factors affecting quality:**
- Model version
- Voice prompt quality
- Sampling rate
- Audio processing
- Language support

**VoiceStudio quality features:**
- Multiple engine options
- Model-specific optimization
- Benchmark documentation

---

## Speech-to-Text (STT/ASR) Systems

### ASR Provider Options (from OpenMAIC)

**Cloud Providers:**
- OpenAI Whisper
- Azure Speech-to-Text
- Google Cloud Speech-to-Text
- And more...

**Local Providers:**
- FunASR (primary local option)
- Lemonade ASR
- Whisper.cpp
- Other Whisper implementations

### FunASR Setup (from OpenMAIC)

```bash
# Install dependencies
python -m pip install torch torchaudio
python -m pip install "funasr==1.4.0" fastapi uvicorn python-multipart

# Add vLLM for Fun-ASR-Nano on NVIDIA GPUs
python -m pip install vllm

# Start server
funasr-server --device cuda --model fun-asr-nano

# CPU-only setup
funasr-server --device cpu --model sensevoice
```

**Configuration:**
```yaml
# openmaic.yml
providers:
  funasr:
    preset: funasr-asr
    baseUrl: http://localhost:8000/v1

slots:
  asr: funasr
```

**Supported Models:**
- SenseVoiceSmall
- Paraformer
- Fun-ASR-Nano

### ASR Integration Pattern

**From OpenMAIC audio extraction:**
```typescript
// Extract transcript from audio/video
async function extractTranscript(audioFile: File, asrProvider: ASRProvider) {
  // Send to ASR provider
  const result = await asrProvider.transcribe(audioFile);

  return {
    transcript: result.text,
    timestamps: result.timestamps,  // Word-level or segment-level
    speakers: result.speakers,        // If speaker diarization available
  };
}
```

**Features from VoiceStudio:**
- Dictation mode (real-time transcription)
- Audio file transcription
- Speaker identification (some engines)
- Multiple language support

### Dictation Widget (VoiceStudio)

**Features:**
- Floating widget for quick access
- Real-time speech-to-text
- Insert text into any application
- Works across applications

---

## Voice Cloning Technology

### Voice Cloning Approaches

**From VoiceStudio:**

1. **Reference-Based Cloning**
   - Upload clean reference audio
   - Extract voice characteristics
   - Apply to TTS generation

2. **Prompt-Based Generation** (VoxCPM2)
   - Describe voice in text
   - AI generates appropriate voice
   - No reference audio needed

3. **Fine-Tuned Models**
   - Train on specific voice samples
   - Higher quality for target voice
   - More setup required

### Voice Cloning Requirements

**Reference Audio Quality:**
- Clean recording (minimal background noise)
- Consistent volume
- Sufficient length (typically 10-60 seconds)
- Good microphone quality

**Legal/Ethical:**
- Clone voices only with permission
- Respect voice ownership
- Follow license terms for models

### VoiceStudio Voice Cloning Workflow

```bash
# 1. Open Voice Cloning workspace
# 2. Select "Add Voice" or choose demo voice
# 3. Upload reference recording (clean audio)
# 4. Enter text
# 5. Generate
# 6. Download or use generated audio
```

### VoxCPM2 Integration (OpenMAIC)

**Deployment options:**
```yaml
providers:
  voxcpm:
    preset: voxcpm-tts
    baseUrl: http://localhost:8000/v1
    options:
      backend: vllm-omni  # Options: vllm-omni, python-api, nano-vllm
```

**Backend types:**
| Backend | Endpoint | Use Case |
|---------|----------|----------|
| vLLM-Omni | `/v1/audio/speech` | GPU servers, OpenAI-compatible |
| Python API | `/tts/upload` | Official VoxCPM Python runtime |
| Nano-vLLM | `/generate` | Lightweight deployment |

---

## Video Dubbing

### Video Dubbing Pipeline (VoiceStudio)

**Steps:**
1. **Upload Video**
   - Support various video formats
   - Extract audio track

2. **Analyze Audio**
   - Transcription (if needed)
   - Timing analysis
   - Speaker identification (optional)

3. **Generate Translation/Speech**
   - Translate content (if needed)
   - Generate speech in target voice/language
   - Match timing/pacing

4. **Sync Audio**
   - Align speech with video timing
   - Handle pauses, emphasis
   - Adjust for natural flow

5. **Export**
   - Combine new audio with video
   - Export final video
   - Choose quality/format options

### Dubbing Considerations

**Challenges:**
- Timing synchronization
- Lip-sync (if visible)
- Natural pacing
- Emotional matching
- Background audio handling

**VoiceStudio approach:**
- Timeline-based editing
- Audio waveform visualization
- Manual adjustment options
- Batch processing for multiple segments

---

## Audiobook & Dictation

### Audiobook Creation (VoiceStudio)

**Features:**
- Batch processing
- Chapter management
- Consistent voice throughout
- Pause/emphasis control
- Export in various formats

**Workflow:**
1. Upload text (book, document)
2. Choose voice
3. Configure pacing/pauses
4. Generate audiobook
5. Export (MP3, WAV, etc.)

### Dictation (VoiceStudio)

**Dictation Widget:**
- Floating always-available widget
- Real-time transcription to text
- Works across applications
- Quick start/stop

**Use cases:**
- Note-taking
- Message composition
- Document dictation
- Quick inputs

---

## Integration Patterns

### Local API Pattern (VoiceStudio)

```typescript
// REST API integration
interface VoiceStudioAPI {
  // Voice management
  getVoices(): Promise<Voice[]>;
  createVoice(reference: AudioFile): Promise<Voice>;
  deleteVoice(voiceId: string): Promise<void>;

  // Synthesis
  synthesize(voiceId: string, text: string, options?: SynthesisOptions): Promise<Audio>;

  // Dubbing
  startDubbing(video: VideoFile, options: DubbingOptions): Promise<Job>;
  getDubbingStatus(jobId: string): Promise<JobStatus>;
  downloadDubbedVideo(jobId: string): Promise<File>;

  // Transcription
  transcribe(audio: AudioFile): Promise<Transcription>;
}

// Example usage
async function dubVideo(videoUrl: string, targetVoice: string) {
  const api = new VoiceStudioAPI({ baseUrl: 'http://localhost:8080' });

  const job = await api.startDubbing({
    videoUrl,
    voiceId: targetVoice,
    language: 'target-language',
  });

  // Poll until complete
  while (true) {
    const status = await api.getDubbingStatus(job.id);
    if (status === 'completed') break;
    await sleep(1000);
  }

  return api.downloadDubbedVideo(job.id);
}
```

### MCP Server Integration

```typescript
// MCP tool definitions (VoiceStudio)
import { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js';
import { z } from 'zod';

const server = new McpServer({
  name: 'voicestudio',
  version: '1.0.0',
});

// Voice tools
server.tool('list-voices', {}, async () => {
  const voices = await getVoices();
  return {
    content: [{
      type: 'text',
      text: JSON.stringify(voices, null, 2),
    }],
  };
});

server.tool('synthesize-speech', {
  text: z.string().min(1),
  voiceId: z.string(),
}, async ({ text, voiceId }) => {
  const audio = await synthesize(voiceId, text);
  return {
    content: [{
      type: 'audio',
      data: audio.base64,
      mimeType: audio.mimeType,
    }],
  };
});

server.tool('transcribe-audio', {
  audioData: z.string(),  // base64 encoded audio
}, async ({ audioData }) => {
  const transcription = await transcribe(audioData);
  return {
    content: [{
      type: 'text',
      text: transcription.text,
    }],
  };
});
```

### Agent Integration (awesome-llm-apps Voice Agents)

**Voice AI Agent Examples:**
- AI Audio Tour Agent (location-based audio tours)
- Customer Support Voice Agent (docs-grounded voice answers)
- Insurance Claim Live Agent Team (voice claims with webcam)
- Voice RAG Agent (ask PDFs, hear answers)
- OpenSource Voice Dictation Agent (Wispr Flow clone)

**Voice Agent Architecture:**
```
┌─────────────────────────────────────────────────────────────┐
│                     Voice Agent Architecture                   │
├─────────────────────────────────────────────────────────────┤
│  Input Layer                                                  │
│  ├── Microphone (live speech)                                 │
│  ├── audio file upload                                        │
│  └── Text input (fallback)                                    │
├─────────────────────────────────────────────────────────────┤
│  Speech Processing                                             │
│  ├── ASR (speech-to-text)                                      │
│  ├── Language detection (optional)                             │
│  └── Speaker identification (optional)                         │
├─────────────────────────────────────────────────────────────┤
│  AI Processing                                                 │
│  ├── LLM processing (with context/memory)                      │
│  ├── RAG (if grounded in documents)                            │
│  └── Tool use (if needed)                                      │
├─────────────────────────────────────────────────────────────┤
│  Response Generation                                           │
│  ├── Text response generation                                  │
│  ├── TTS (text-to-speech)                                      │
│  └── Audio output                                               │
└─────────────────────────────────────────────────────────────┘
```

---

## Local vs Cloud Processing

### VoiceStudio Approach

**Local Processing:**
- All voice processing on your hardware
- No API keys required for local engines
- Privacy (audio stays local)
- GPU acceleration when available
- CPU fallback when no GPU

**Remote Options:**
- Optional remote workers
- Usage analytics (opt-in consent)
- Cloud processing for heavier workloads

### OpenMAIC Approach

**Provider Configuration:**
```yaml
# Mix of local and cloud providers
providers:
  openai:
    preset: openai
    apiKey: ${OPENAI_API_KEY}
  anthropic:
    preset: anthropic
    apiKey: ${ANTHROPIC_API_KEY}
  funasr:  # Local ASR
    preset: funasr-asr
    baseUrl: http://localhost:8000/v1
  lemonade:  # Local AI
    preset: lemonade
    baseUrl: http://localhost:13305/v1

slots:
  llm: openai:gpt-5.5       # Cloud LLM
  tts: lemonade             # Local TTS
  asr: funasr              # Local ASR
```

**Benefits of mixed approach:**
- Use cloud for quality/capability
- Use local for privacy/cost/offline
- Flexibility per feature

### Considerations

| Factor | Local | Cloud |
|--------|-------|-------|
| Privacy | Audio stays on device | Sent to provider |
| Cost | Hardware cost only | Per-use pricing |
| Quality | Varies by hardware/model | Usually higher |
| Speed | GPU accelerated or CPU | Network latency + processing |
| Offline | Yes | No |
| Setup | More complex | Simple API |
| Languages | Variable | Often more supported |

---

## Code Examples

### Voice Cloning with VoiceStudio API (Conceptual)
```typescript
// client.ts
import { VoiceStudioClient } from './voice-studio-client';

const client = new VoiceStudioClient({
  baseUrl: 'http://localhost:8080',
});

// List available voices
const voices = await client.getVoices();
console.log('Available voices:', voices.map(v => v.name));

// Clone a voice from reference audio
const referenceAudio = await readFile('reference.wav');
const clonedVoice = await client.createVoice({
  name: 'My Cloned Voice',
  referenceAudio,
  referenceDuration: 30,  // seconds
});

// Synthesize speech
const audio = await client.synthesize({
  voiceId: clonedVoice.id,
  text: 'Hello, this is my cloned voice speaking!',
  options: {
    speed: 1.0,
    pitch: 1.0,
  },
});

// Save audio
await writeFile('output.wav', audio.buffer);
```

### Video Dubbing Workflow
```typescript
async function dubVideoWorkflow() {
  const client = new VoiceStudioClient();

  // 1. Upload video
  const video = await client.uploadVideo('./input.mp4');

  // 2. Start dubbing job
  const job = await client.startDubbing({
    videoId: video.id,
    sourceLanguage: 'en',
    targetLanguage: 'es',
    targetVoiceId: 'spanish-narrator',
    preserveTiming: true,
  });

  console.log(`Dubbing job started: ${job.id}`);

  // 3. Monitor progress
  while (true) {
    const status = await client.getJobStatus(job.id);
    console.log(`Status: ${status.phase} - ${status.progress}%`);

    if (status.phase === 'completed') {
      break;
    } else if (status.phase === 'failed') {
      throw new Error(status.error);
    }

    await sleep(5000);
  }

  // 4. Download result
  const dubbedVideo = await client.downloadResult(job.id);
  await writeFile('./output-dubbed.mp4', dubbedVideo);

  console.log('Dubbed video saved!');
}
```

### TTS with Multiple Providers (OpenMAIC pattern)
```typescript
// tts-provider.ts
import { OpenAI } from '@ai-sdk/openai';
import { speak } from 'ai';
import { FunASRClient } from './funasr-client';

interface TTSConfig {
  provider: 'openai' | 'azure' | 'funasr' | 'voxcpm';
  config: Record<string, unknown>;
}

class TTSProvider {
  private configs: Map<string, TTSConfig> = new Map();

  addConfig(provider: string, config: TTSConfig) {
    this.configs.set(provider, config);
  }

  async speak(text: string, voice?: string): Promise<Blob> {
    const config = this.configs.get(this.defaultProvider);

    switch (config.provider) {
      case 'openai': {
        const openai = new OpenAI({ apiKey: config.config.apiKey });
        const { audio } = await speak({
          model: openai.audio.speechModel(),
          text,
          voice: voice || 'alloy',
        });
        return audio; // Blob
      }

      case 'funasr': {
        const client = new FunASRClient(config.config.baseUrl);
        const audio = await client.speak({
          text,
          model: config.config.model || 'funasr-turbo',
        });
        return audio;
      }

      case 'voxcpm': {
        const client = new VoxCPMClient(config.config.baseUrl);
        const audio = await client.generate({
          text,
          voicePrompt: config.config.voicePrompt,
          backend: config.config.backend || 'vllm-omni',
        });
        return audio;
      }

      default:
        throw new Error(`Unknown provider: ${config.provider}`);
    }
  }

  async streamSpeak(text: string, onChunk?: (chunk: Blob) => void): Promise<Blob> {
    // Streaming TTS implementation
    // Provider-dependent support
  }
}
```

### ASR Integration
```typescript
// asr-provider.ts
interface ASRResult {
  text: string;
  segments: Array<{
    text: string;
    start: number;
    end: number;
    confidence?: number;
  }>;
  speakers?: Array<{
    id: number;
    segments: Array<{ start: number; end: number }>;
  }>;
}

class ASRProvider {
  async transcribe(audio: File | Blob, options?: {
    language?: string;
    speakers?: boolean;
    timestamps?: boolean;
  }): Promise<ASRResult> {
    // Provider-specific implementation
  }

  async transcribeStreaming(
    audioStream: ReadableStream,
    onSegment: (segment: ASRResult['segments'][0]) => void,
  ): Promise<void> {
    // Real-time transcription
  }
}

// FunASR client
class FunASRClient implements ASRProvider {
  private baseUrl: string;

  constructor(baseUrl: string) {
    this.baseUrl = baseUrl;
  }

  async transcribe(audio: File, options?: { language?: string }): Promise<ASRResult> {
    const formData = new FormData();
    formData.append('file', audio, audio.name);
    if (options?.language) {
      formData.append('language', options.language);
    }

    const response = await fetch(`${this.baseUrl}/v1/audio/transcriptions`, {
      method: 'POST',
      body: formData,
    });

    const data = await response.json();
    return {
      text: data.text,
      segments: data.segments?.map(s => ({
        text: s.text,
        start: s.start,
        end: s.end,
        confidence: s.confidence,
      })) || [],
    };
  }
}
```

### Voice Agent with Memory (awesome-llm-apps pattern)
```typescript
// voice-agent.ts
import { Memory } from 'mem0';
import { TTSProvider } from './tts-provider';
import { ASRProvider } from './asr-provider';
import { ChatCompletion } from 'ai';

class VoiceAgent {
  private memory: Memory;
  private tts: TTSProvider;
  private asr: ASRProvider;
  private userId: string;

  constructor(userId: string) {
    this.userId = userId;
    this.memory = new Memory();
    this.tts = new TTSProvider();
    this.asr = new ASRProvider();
  }

  async processAudio(audio: Blob): Promise<Blob> {
    // 1. Transcribe audio
    const transcript = await this.asr.transcribe(audio);
    console.log('User said:', transcript.text);

    // 2. Retrieve relevant memories
    const memories = await this.memory.search({
      query: transcript.text,
      user_id: this.userId,
      top_k: 3,
    });

    const context = memories.results.map(m => m.memory).join('\n');

    // 3. Generate response
    const response = await this.generateResponse(transcript.text, context);
    console.log('Agent response:', response);

    // 4. Add to memory
    await this.memory.add([
      { role: 'user', content: transcript.text },
      { role: 'assistant', content: response },
    ], { user_id: this.userId });

    // 5. Convert to speech
    const audioResponse = await this.tts.speak(response);

    return audioResponse;
  }

  private async generateResponse(userMessage: string, context: string): Promise<string> {
    const messages = [
      { role: 'system', content: `You are a helpful voice assistant. Use this context: ${context}` },
      { role: 'user', content: userMessage },
    ];

    const response = await ChatCompletion.create({
      model: 'gpt-4o',
      messages,
    });

    return response.message.content;
  }
}
```

---

## 📊 Voice Technology Comparison

| Feature | VoiceStudio | OpenMAIC TTS | OpenMAIC ASR | Cloud Providers |
|---------|-------------|--------------|--------------|-----------------|
| **TTS Engines** | Multiple (OmniVoice, etc.) | Multiple providers | - | OpenAI, Azure, Google, etc. |
| **ASR Engines** | Multiple | FunASR, Lemonade, cloud | Cloud + local | OpenAI Whisper, Azure, etc. |
| **Voice Cloning** | ✅ | Via VoxCPM2 | ❌ | Limited (Azure, etc.) |
| **Video Dubbing** | ✅ | ❌ | ❌ | Limited |
| **Dictation** | ✅ (floating widget) | ❌ | ❌ | Via assistants |
| **Audiobook** | ✅ | ❌ | ❌ | Some |
| **Languages** | 646 | Varies by provider | Varies by provider | Varies |
| **Local Processing** | ✅ | Optional | Optional | ❌ |
| **GPU Acceleration** | CUDA, Metal | Via local engines | CUDA (FunASR) | N/A |
| **API** | ✅ Local API | Via providers | Via providers | ✅ |
| **MCP Support** | ✅ | Via skills | Via skills | Emerging |

---

## 🔑 Key Takeaways for Sangam

### Voice Capabilities to Implement

1. **Multi-provider TTS** (like OpenMAIC)
   - Cloud providers (OpenAI, Azure, Google)
   - Local providers (OmniVoice, VoxCPM2, etc.)
   - Configurable per use case

2. **ASR Integration** (like OpenMAIC/VoiceStudio)
   - Multiple providers
   - Local options for privacy
   - Real-time and batch modes

3. **Voice Cloning** (like VoiceStudio/VoxCPM2)
   - Reference audio-based
   - Prompt-based generation
   - Voice management UI

4. **Voice Design** (like VoiceStudio)
   - Natural language voice description
   - Parameter adjustment
   - Preset management

5. **Video Dubbing** (like VoiceStudio)
   - Video upload/processing
   - Audio extraction
   - Voice generation
   - Sync and export

6. **Dictation** (like VoiceStudio)
   - Floating widget
   - Cross-application
   - Real-time transcription

7. **Agent Voice Integration** (like awesome-llm-apps)
   - Voice input for agents
   - Voice output from agents
   - Grounded voice responses (RAG)

### Technical Considerations

1. **Hardware abstraction**
   - CPU fallback when no GPU
   - CUDA for NVIDIA
   - Metal for Apple Silicon

2. **Local-first design**
   - Privacy benefits
   - Cost control
   - Offline capability

3. **Provider abstraction**
   - Easy to add new providers
   - Consistent interface
   - Fallback options

4. **Quality vs. speed tradeoffs**
   - Quality settings
   - Speed settings
   - Different models for different needs

5. **Language support**
   - Multi-language TTS
   - Multi-language ASR
   - Language detection

6. **Integration points**
   - REST API for external use
   - MCP for agent integration
   - Skill system for coding agents

---

*This documentation captures voice/audio/speech patterns from multiple open-source projects for integration into Sangam.*
