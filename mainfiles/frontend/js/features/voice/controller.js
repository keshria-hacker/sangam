/**
 * Voice Controller — single state machine for all voice I/O (Sangam-native).
 *
 * States:
 *   speech: idle -> fetching -> speaking -> paused -> idle
 *   dictation: idle -> recording -> transcribing -> idle
 *
 * Every entry point goes through here. Stop works in every state:
 * - fetching: AbortController cancels the TTS HTTP request
 * - speaking: audio element paused + released, speechSynthesis cancelled
 * - late responses ignored via request token
 */
import { apiFetch } from '../../shared/http.js';
import { showToast } from '../../shared/toast.js';
import { getSetting } from '../../shared/settings_store.js';

console.log('[Module] voice/controller.js loaded');

// --- Speech state ---
let speechState = 'idle'; // idle | fetching | speaking | paused
let speechToken = 0;
let fetchController = null;
let currentAudio = null;
let speakingNode = null; // message node currently being spoken (for UI toggle)
const listeners = new Set();

function setSpeechState(s, node = null) {
  speechState = s;
  if (s === 'idle') speakingNode = null;
  else if (node) speakingNode = node;
  for (const fn of listeners) { try { fn(s); } catch {} }
  document.dispatchEvent(new CustomEvent('sangam:voice-state', { detail: { state: s } }));
}

export function onVoiceState(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}
export function isSpeaking() { return speechState === 'speaking' || speechState === 'fetching'; }
export function getSpeakingNode() { return speakingNode; }

/** Speak text. If already speaking this node, toggles to stop. */
export async function speak(text, node = null) {
  if (!text || !text.trim()) return;
  // Toggle: clicking speak on the active node stops it
  if (node && node === speakingNode && isSpeaking()) {
    stopSpeaking();
    return;
  }
  stopSpeaking();
  const token = ++speechToken;
  const voiceId = getSetting('voiceId') || null;
  setSpeechState('fetching', node);

  fetchController = new AbortController();
  try {
    const res = await apiFetch('/voice/tts', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text: text.slice(0, 4000), voice: voiceId }),
      signal: fetchController.signal,
    });
    if (token !== speechToken) return; // superseded
    if (!res.ok) throw new Error(`TTS ${res.status}`);
    const buf = await res.arrayBuffer();
    if (token !== speechToken) return;
    if (!buf.byteLength) throw new Error('empty audio');
    const blob = new Blob([buf], { type: res.headers.get('content-type') || 'audio/wav' });
    currentAudio = new Audio(URL.createObjectURL(blob));
    setSpeechState('speaking', node);
    currentAudio.onended = () => { if (token === speechToken) setSpeechState('idle'); currentAudio = null; };
    currentAudio.onerror = () => { if (token === speechToken) setSpeechState('idle'); currentAudio = null; };
    await currentAudio.play();
  } catch (err) {
    if (err?.name === 'AbortError' || token !== speechToken) return; // stopped, not a failure
    // Backend TTS unavailable — browser fallback
    browserSpeak(text, token, node);
  } finally {
    fetchController = null;
  }
}

async function browserSpeak(text, token, node) {
  try {
    if (!('speechSynthesis' in window)) {
      showToast({ type: 'error', title: 'No speech engine available' });
      setSpeechState('idle');
      return;
    }
    setSpeechState('speaking', node);
    const utter = new SpeechSynthesisUtterance(text.slice(0, 4000));
    // Phase 8 C: voiceSpeed setting controls speech rate.
    try {
      const { getSetting } = await import('../../shared/settings_store.js');
      const speed = getSetting('voiceSpeed');
      if (typeof speed === 'number' && speed > 0) utter.rate = speed;
    } catch { /* use default rate */ }
    utter.onend = () => { if (token === speechToken) setSpeechState('idle'); };
    utter.onerror = () => { if (token === speechToken) setSpeechState('idle'); };
    window.speechSynthesis.cancel();
    window.speechSynthesis.speak(utter);
  } catch {
    setSpeechState('idle');
  }
}

/** Stop speech in ANY state. Safe to call when idle. */
export function stopSpeaking() {
  speechToken++; // invalidate in-flight requests
  try {
    fetchController?.abort();
    fetchController = null;
    if (currentAudio) {
      currentAudio.pause();
      currentAudio.src = '';
      currentAudio = null;
    }
    if ('speechSynthesis' in window) window.speechSynthesis.cancel();
  } catch { /* noop */ }
  if (speechState !== 'idle') setSpeechState('idle');
}

// --- Dictation state ---
let dictState = 'idle'; // idle | recording | transcribing
let recorder = null;
let recordChunks = [];
let recordTimer = null;
let recordStart = 0;
let lastBlob = null; // kept on STT failure for retry
let dictTarget = null; // P16-REF2: field dictation lands in

/** P16-REF2: dictate into the field you are in (inside Sangam only —
 * a web app has no system-wide hotkey, and the UI says so). */
export function dictateIntoFocused() {
  const el = document.activeElement;
  const ok = el && (el.tagName === 'TEXTAREA' || el.isContentEditable
    || (el.tagName === 'INPUT' && ['text', 'search', ''].includes(el.type || '')));
  dictTarget = ok ? el : document.getElementById('messageInput');
  toggleRecording();
}

function insertDictated(el, text) {
  if (!el || !text) return false;
  if (el.isContentEditable) {
    el.focus();
    if (!document.execCommand('insertText', false, text)) {
      el.textContent = `${el.textContent || ''} ${text}`.trim();
    }
    el.dispatchEvent(new Event('input', { bubbles: true }));
    return true;
  }
  if ('value' in el) {
    const needsSpace = el.value && !el.value.endsWith(' ') && !el.value.endsWith('\n');
    el.value = el.value + (needsSpace ? ' ' : '') + text;
    el.dispatchEvent(new Event('input', { bubbles: true }));
    el.focus();
    return true;
  }
  return false;
}


function setDictState(s) {
  dictState = s;
  document.dispatchEvent(new CustomEvent('sangam:dict-state', { detail: { state: s } }));
  const micBtn = document.getElementById('micBtn');
  micBtn?.classList.toggle('recording', s === 'recording');
  const icon = micBtn?.querySelector('i');
  if (icon) {
    icon.classList.toggle('fa-microphone', s !== 'recording');
    icon.classList.toggle('fa-circle', s === 'recording');
  }
  const timerEl = document.getElementById('dictTimer');
  if (timerEl) timerEl.classList.toggle('hidden', s !== 'recording');
}

export async function toggleRecording() {
  if (dictState === 'recording') { stopRecording(false); return; }
  if (dictState !== 'idle') return;
  stopSpeaking(); // mic-start stops speech
  if (!navigator.mediaDevices || !window.MediaRecorder) {
    showToast({ type: 'error', title: 'Recording not supported in this browser' });
    return;
  }
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    recordChunks = [];
    const mime = MediaRecorder.isTypeSupported('audio/webm') ? 'audio/webm' : '';
    recorder = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
    recorder.ondataavailable = (e) => { if (e.data.size) recordChunks.push(e.data); };
    recorder.onstop = () => {
      stream.getTracks().forEach((t) => t.stop());
      clearInterval(recordTimer);
      sendForTranscription();
    };
    recorder.start();
    recordStart = Date.now();
    setDictState('recording');
    recordTimer = setInterval(() => {
      const el = document.getElementById('dictTimer');
      if (el) el.textContent = `${Math.floor((Date.now() - recordStart) / 1000)}s`;
    }, 500);
  } catch (err) {
    showToast({ type: 'error', title: 'Microphone unavailable', message: err?.message || String(err) });
  }
}

/** Stop recording. discard=true throws the audio away. */
export function stopRecording(discard = false) {
  if (dictState !== 'recording' || !recorder) return;
  clearInterval(recordTimer);
  if (discard) {
    const r = recorder;
    recorder = null;
    recordChunks = [];
    r.onstop = () => {};
    try { r.stop(); } catch {}
    setDictState('idle');
  } else {
    recorder.stop();
  }
}

async function sendForTranscription() {
  const blob = new Blob(recordChunks, { type: recorder?.mimeType || 'audio/webm' });
  recordChunks = [];
  recorder = null;
  if (!blob.size) { setDictState('idle'); return; }
  lastBlob = blob; // keep for retry
  setDictState('transcribing');
  const input = document.getElementById('messageInput');
  const prevPlaceholder = input ? input.placeholder : '';
  if (input) input.placeholder = 'Transcribing…';
  try {
    const form = new FormData();
    form.append('file', blob, 'dictation.webm');
    // P16-REF2: cleanup + your words (kept on this device only).
    form.append('cleanup', 'true');
    try {
      const words = localStorage.getItem('sangam.dictation.words');
      if (words) form.append('custom_words', words);
    } catch { /* words are optional */ }
    const res = await apiFetch('/voice/stt', { method: 'POST', body: form }, false);
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || `Transcription failed (${res.status})`);
    }
    const { text } = await res.json();
    lastBlob = null; // success — drop the blob (delete-after-transcribe)
    recordDictationStats(text, (Date.now() - recordStart) / 1000);
    const target = (dictTarget && dictTarget.isConnected) ? dictTarget : input;
    dictTarget = null;
    if (target && text && insertDictated(target, text)) {
      // P7-11b: auto-send after transcription (opt-in).
      if (getSetting('voiceAutoSend') === true) {
        document.querySelector('[data-chat-field="sendBtn"], #sendBtn')?.click();
      }
    }
  } catch (err) {
    showToast({
      type: 'error', title: 'Transcription failed',
      message: `${err?.message || err} — recording kept, tap mic to retry.`,
    });
  } finally {
    if (input) input.placeholder = prevPlaceholder;
    setDictState('idle');
  }
}

/** Retry the last failed transcription. */

/** Stop everything voice-related. Call on: Escape, new send, chat switch. */
export function stopAllVoice() {
  stopSpeaking();
  if (dictState === 'recording') stopRecording(true);
}


// --- Push-to-talk + dictation stats (P3-72, C13) ---
// A web app has no OS-global hotkey: push-to-talk works inside the
// composer. Hold the mic button to talk, release to transcribe; a
// short click keeps the toggle behaviour (keyboard path unchanged).

const STATS_KEY = 'sangam.dictation.sessions';

export function getDictationSessions() {
  try {
    const rows = JSON.parse(localStorage.getItem(STATS_KEY) || '[]');
    return Array.isArray(rows) ? rows : [];
  } catch { return []; }
}

function recordDictationStats(text, seconds) {
  const words = String(text || '').trim().split(/\s+/).filter(Boolean).length;
  if (!words) return;
  try {
    const rows = getDictationSessions();
    rows.push({ date: new Date().toISOString().slice(0, 10),
                words, seconds: Math.max(0, Math.round(seconds * 10) / 10) });
    localStorage.setItem(STATS_KEY, JSON.stringify(rows.slice(-1000)));
  } catch { /* counters are best-effort, on-device only */ }
}

export function wirePushToTalk(micBtn) {
  if (!micBtn || micBtn.dataset.pttWired) return;
  micBtn.dataset.pttWired = '1';
  micBtn.title = 'Dictate: click to toggle, or hold to talk and release to transcribe (inside Sangam only — a web app has no system-wide hotkey)';
  let holdTimer = null;
  let pushToTalk = false;
  let suppressClick = false;
  micBtn.addEventListener('pointerdown', (e) => {
    if (e.button !== undefined && e.button !== 0) return;
    holdTimer = window.setTimeout(() => {
      pushToTalk = true;
      if (dictState === 'idle') void toggleRecording();
    }, 350);
  });
  const release = () => {
    if (holdTimer) { window.clearTimeout(holdTimer); holdTimer = null; }
    if (pushToTalk) {
      pushToTalk = false;
      suppressClick = true;
      if (dictState === 'recording') stopRecording(false);
    }
  };
  micBtn.addEventListener('pointerup', release);
  micBtn.addEventListener('pointerleave', release);
  micBtn.addEventListener('click', (e) => {
    if (suppressClick) { suppressClick = false; e.preventDefault(); return; }
    void toggleRecording();
  });
}
