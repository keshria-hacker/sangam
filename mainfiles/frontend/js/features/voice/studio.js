/**
 * Voice Studio — text-to-speech and speech-to-text playground.
 *
 * Separate entry from the Create Hub templates. Uses /api/voice/* endpoints.
 */
import { apiFetch } from '../../shared/http.js';
import { showToast } from '../../shared/toast.js';
import { setWorkspaceDraftStatus } from '../../shared/utils.js';
import { finishJob, startJob, stopJob } from '../../core/jobs.js';
console.log('[Module] voice/studio.js loaded');

export function renderVoiceStudio(bodyEl) {
  bodyEl.innerHTML = `
    <div class="voice-studio">
      <h3><i class="fa-solid fa-microphone"></i> Voice Studio</h3>

      <section class="vs-section">
        <h4>Read text aloud</h4>
        <textarea id="vsTtsText" rows="4" aria-label="Text to read aloud" placeholder="Enter text to synthesize…"></textarea>
        <div class="vs-controls">
          <select id="vsVoice" class="provider-key-input" aria-label="Voice"><option value="">Default</option></select>
          <button class="btn-primary" id="vsSpeak" type="button">Speak</button>
          <button class="btn-secondary" id="vsStop" type="button">Stop</button>
        </div>
        <p id="vsTtsStatus" role="status"></p>
        <audio id="vsAudio" controls class="hidden"></audio>
      </section>

      <section class="vs-section">
        <h4>Turn speech into text</h4>
        <div class="vs-controls">
          <button class="btn-secondary" id="vsRecord" type="button">
            <i class="fa-solid fa-circle-dot"></i> Record
          </button>
          <span id="vsRecStatus" class="vs-status" role="status"></span>
        </div>
        <textarea id="vsSttOut" rows="4" aria-label="Transcription" readonly placeholder="Transcription appears here…"></textarea>
      </section>
    </div>`;

  const voiceSel = bodyEl.querySelector('#vsVoice');
  const textEl = bodyEl.querySelector('#vsTtsText');
  const ttsStatus = bodyEl.querySelector('#vsTtsStatus');
  const speakBtn = bodyEl.querySelector('#vsSpeak');
  const audioEl = bodyEl.querySelector('#vsAudio');
  let audioUrl = '';
  let synthesis;
  let transcription;
  let disposed = false;
  let completed = '';
  const fingerprint = () => JSON.stringify([textEl.value.trim(), voiceSel.value]);
  const syncDraft = () => setWorkspaceDraftStatus(textEl, Boolean(textEl.value.trim()) && fingerprint() !== completed);
  const syncRequests = () => bodyEl.toggleAttribute('data-workspace-pending-action', Boolean(synthesis || transcription));
  textEl.addEventListener('input', syncDraft);
  voiceSel.addEventListener('change', syncDraft);

  void apiFetch('/voice/voices').then((response) => response.json()).then(({ voices }) => {
    if (disposed || !Array.isArray(voices)) return;
    const selected = voiceSel.value;
    voiceSel.replaceChildren(new Option('Default', ''), ...voices.map((voice) => new Option(voice.name || voice.id, voice.id)));
    voiceSel.value = selected;
  }).catch(() => { /* The default voice is already available. */ });

  function releaseAudio() {
    if (!audioUrl) return;
    audioEl.pause();
    audioEl.removeAttribute('src');
    URL.revokeObjectURL(audioUrl);
    audioUrl = '';
  }

  speakBtn.addEventListener('click', async () => {
    const text = textEl.value.trim();
    if (synthesis) return;
    if (!text) {
      showToast({ type: 'info', title: 'Enter text first' });
      return;
    }
    const submitted = fingerprint();
    const request = new AbortController();
    synthesis = request;
    speakBtn.disabled = true;
    ttsStatus.textContent = 'Preparing audio…';
    syncRequests();
    try {
      const res = await apiFetch('/voice/tts', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text, voice: voiceSel.value || undefined }),
        signal: request.signal,
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const blob = await res.blob();
      if (disposed || request.signal.aborted) return;
      releaseAudio();
      audioUrl = URL.createObjectURL(blob);
      audioEl.src = audioUrl;
      audioEl.classList.remove('hidden');
      completed = submitted;
      syncDraft();
      ttsStatus.textContent = 'Audio ready.';
      void audioEl.play().catch(() => { /* The audio controls remain available. */ });
    } catch (err) {
      if (!disposed && !request.signal.aborted) ttsStatus.textContent = `Could not prepare audio. ${err.message}`;
    } finally {
      synthesis = null;
      speakBtn.disabled = false;
      syncRequests();
    }
  });
  bodyEl.querySelector('#vsStop').addEventListener('click', () => {
    if (synthesis) {
      synthesis.abort();
      ttsStatus.textContent = 'Audio request stopped.';
    }
    audioEl.pause();
    if (audioUrl) audioEl.currentTime = 0;
  });

  // STT (MediaRecorder)
  let recording;
  const recBtn = bodyEl.querySelector('#vsRecord');
  const recStatus = bodyEl.querySelector('#vsRecStatus');
  const output = bodyEl.querySelector('#vsSttOut');
  const releaseMicrophone = (session) => {
    session.stream?.getTracks().forEach((track) => track.stop());
    session.stream = null;
  };
  const resetRecordButton = () => {
    recBtn.textContent = 'Record';
    recBtn.disabled = false;
  };

  recBtn.addEventListener('click', async () => {
    if (recording?.recorder?.state === 'recording') {
      recording.transcribe = true;
      recBtn.disabled = true;
      recording.recorder.stop();
      return;
    }
    if (recording || transcription) return;
    const session = { chunks: [], transcribe: false };
    recording = session;
    recBtn.disabled = true;
    recStatus.textContent = 'Waiting for microphone permission…';
    session.job = startJob({
      kind: 'voice', title: 'Microphone recording', workspaceId: bodyEl.closest('.tool-tab-body')?.id,
      abort() {
        session.transcribe = false;
        if (session.recorder?.state === 'recording') session.recorder.stop();
        releaseMicrophone(session);
        if (recording === session) recording = null;
        resetRecordButton();
        recStatus.textContent = 'Recording stopped.';
      },
    });
    try {
      session.stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (disposed || recording !== session) {
        releaseMicrophone(session);
        return;
      }
      const recorder = new MediaRecorder(session.stream);
      session.recorder = recorder;
      recorder.ondataavailable = (event) => session.chunks.push(event.data);
      recorder.onstop = async () => {
        releaseMicrophone(session);
        if (disposed || recording !== session) return;
        recording = null;
        if (!session.transcribe) {
          resetRecordButton();
          recStatus.textContent = 'Recording ended.';
          finishJob(session.job, 'stopped');
          return;
        }
        finishJob(session.job, 'done');
        recBtn.textContent = 'Record';
        recStatus.textContent = 'Transcribing…';
        const request = new AbortController();
        transcription = request;
        syncRequests();
        const blob = new Blob(session.chunks, { type: recorder.mimeType || 'audio/webm' });
        const form = new FormData();
        const extension = { 'audio/mp4': 'm4a', 'audio/ogg': 'ogg' }[blob.type.split(';')[0]] || 'webm';
        form.append('audio', blob, `recording.${extension}`);
        try {
          const res = await apiFetch('/voice/stt', { method: 'POST', body: form, signal: request.signal });
          const data = await res.json();
          if (!disposed && !request.signal.aborted) {
            output.value = data.text || data.transcript || '';
            recStatus.textContent = 'Transcription ready.';
          }
        } catch {
          if (!disposed && !request.signal.aborted) recStatus.textContent = 'Transcription failed.';
        } finally {
          transcription = null;
          resetRecordButton();
          syncRequests();
        }
      };
      recorder.start();
      recBtn.textContent = 'Stop recording';
      recBtn.disabled = false;
      recStatus.textContent = 'Recording…';
    } catch (error) {
      releaseMicrophone(session);
      if (disposed || recording !== session) return;
      recording = null;
      resetRecordButton();
      recStatus.textContent = 'Could not start recording.';
      finishJob(session.job, 'failed', error.message);
    }
  });
  return () => {
    disposed = true;
    if (recording) stopJob(recording.job);
    synthesis?.abort();
    transcription?.abort();
    releaseAudio();
  };
}
