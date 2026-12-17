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

  const controller = new AbortController();
  fetchController = controller;
  try {
    const res = await apiFetch('/voice/tts', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text: text.slice(0, 4000), voice: voiceId }),
      signal: controller.signal,
    });
    if (token !== speechToken) return; // superseded
    if (!res.ok) throw new Error(`TTS ${res.status}`);
    const buf = await res.arrayBuffer();
    if (token !== speechToken) return;
    if (!buf.byteLength) throw new Error('empty audio');
    const blob = new Blob([buf], { type: res.headers.get('content-type') || 'audio/wav' });
    const audio = new Audio(URL.createObjectURL(blob));
    currentAudio = audio;
    setSpeechState('speaking', node);
    audio.onended = () => {
      if (token === speechToken) setSpeechState('idle');
      if (currentAudio === audio) currentAudio = null;
    };
    audio.onerror = () => {
      if (token === speechToken) setSpeechState('idle');
      if (currentAudio === audio) currentAudio = null;
    };
    await audio.play();
  } catch (err) {
    if (err?.name === 'AbortError' || token !== speechToken) return; // stopped, not a failure
    // Backend TTS unavailable — browser fallback
    browserSpeak(text, token, node);
  } finally {
    // FIX3-CHAT: a superseded speak() must not clear the newer
    // request's controller (Stop then could not abort it).
    if (fetchController === controller) fetchController = null;
  }
}

/** Strip markdown/code so browser read-aloud sounds like speech,
 * matching the server TTS cleaning. Captions keep the full text. */
export function cleanForSpeech(text) {
  return String(text || '')
    .replace(/```[\s\S]*?```/g, ' [code omitted] ')
    .replace(/`([^`]*)`/g, '$1')
    .replace(/!\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/^#{1,6}\s+/gm, '')
    .replace(/[*_~]{1,3}/g, '')
    .replace(/\s+/g, ' ')
    .trim();
}

async function browserSpeak(text, token, node) {
  try {
    if (!('speechSynthesis' in window)) {
      showToast({ type: 'error', title: 'No speech engine available' });
      setSpeechState('idle');
      return;
    }
    setSpeechState('speaking', node);
    const utter = new SpeechSynthesisUtterance(cleanForSpeech(text).slice(0, 4000));
    // Phase 8 C: voiceSpeed setting controls speech rate.
    try {
      const { getSetting } = await import('../../shared/settings_store.js');
      const speed = getSetting('voiceSpeed');
      if (typeof speed === 'number' && speed > 0) utter.rate = speed;
    } catch { /* use default rate */ }
    // FIX3-CHAT: Stop during the settings import must not be
    // followed by speech starting anyway.
    if (token !== speechToken) return;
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
let recordStream = null;
let recordChunks = [];
let recordTimer = null;
let recordStart = 0;
let lastBlob = null; // kept on STT failure for retry
let dictTarget = null; // P16-REF2: field dictation lands in
let dictCallback = null; // P47-VOICE: one-shot transcript consumer
let browserRec = null; // P47-VOICE: browser voice-typing session
let dictCancelled = false; // Escape during transcription: insert nothing, send nothing
let dictStarting = false; // FIX2-CHAT: getUserMedia in flight (state still idle)
let dictStartToken = 0;
let dictToken = 0; // FIX3-CHAT: transcription generation

export function getDictState() { return dictState; }

/** P47-VOICE: dictate one utterance to a callback instead of a
 * field (voice approval yes/no). Same mic/STT path as dictation. */
export function dictateOnce(callback) {
  if (dictState === 'recording') { stopRecording(false); return; }
  if (dictState !== 'idle') return;
  dictCallback = callback;
  dictTarget = null;
  void toggleRecording();
}

/** P16-REF2: dictate into the field you are in (inside Sangam only —
 * a web app has no system-wide hotkey, and the UI says so).
 * P47-VOICE: password/secret fields and data-no-dictation opt-outs
 * are never dictated into. */
export function dictateIntoFocused() {
  const el = document.activeElement;
  const ok = el && !el.disabled && !el.readOnly
    && !el.closest?.('[data-no-dictation]')
    && (el.tagName === 'TEXTAREA' || el.isContentEditable
      || (el.tagName === 'INPUT'
        && ['text', 'search', 'email', 'url', 'tel', ''].includes(el.type || '')));
  dictTarget = ok ? el : document.getElementById('messageInput');
  dictCallback = null;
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
    // P47-VOICE: insert at the caret (replacing any selection),
    // not always at the end — dictation anywhere means where you
    // are typing, with a space only where one is needed.
    const start = typeof el.selectionStart === 'number' ? el.selectionStart : el.value.length;
    const end = typeof el.selectionEnd === 'number' ? el.selectionEnd : start;
    const before = el.value.slice(0, start);
    const after = el.value.slice(end);
    const lead = before && !/[\s]$/.test(before) ? ' ' : '';
    const trail = after && !/^[\s.,!?;:]/.test(after) ? ' ' : '';
    el.value = before + lead + text + trail + after;
    const caret = (before + lead + text).length;
    el.dispatchEvent(new Event('input', { bubbles: true }));
    el.focus();
    try { el.setSelectionRange(caret, caret); } catch { /* some input types */ }
    return true;
  }
  return false;
}

/** Deliver one finished transcript: callback, else focused/composer
 * field, then auto-send when the user opted in OR a voice session
 * is on (P47-VOICE: spoken turn goes through the same chat send). */
function deliverTranscript(text) {
  if (dictCancelled) { dictCancelled = false; dictCallback = null; dictTarget = null; return; }
  const clean = String(text || '').trim();
  document.dispatchEvent(new CustomEvent('sangam:dictation-transcribed',
    { detail: { text: clean } }));
  if (dictCallback) {
    const cb = dictCallback;
    dictCallback = null;
    dictTarget = null;
    if (clean) cb(clean);
    return;
  }
  const input = document.getElementById('messageInput');
  const target = (dictTarget && dictTarget.isConnected) ? dictTarget : input;
  dictTarget = null;
  if (target && clean && insertDictated(target, clean)) {
    // FIX2-CHAT: auto-send only for the composer itself — dictating
    // into another field must not fire the chat Send button and
    // send whatever draft happened to be sitting there.
    if (target === input
        && (getSetting('voiceAutoSend') === true || window.__sangamVoiceSession)) {
      document.querySelector('[data-chat-field="sendBtn"], #sendBtn')?.click();
    }
  }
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

/** Browser voice typing, only when there is no server STT engine
 * AND the user turned Browser voice typing on. The browser may
 * process audio with its vendor — the setting says so plainly;
 * Sangam never enables this silently. Interim words ride the
 * caption event so the user sees what is being heard. */
function startBrowserDictation() {
  const Rec = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!Rec) return false;
  const rec = new Rec();
  browserRec = rec;
  rec.lang = getSetting('language') || 'en';
  rec.interimResults = true;
  rec.continuous = false;
  let finalText = '';
  rec.onresult = (e) => {
    let interim = '';
    for (const result of e.results) {
      if (result.isFinal) finalText += result[0].transcript;
      else interim += result[0].transcript;
    }
    document.dispatchEvent(new CustomEvent('sangam:dictation-interim',
      { detail: { text: (finalText + interim).trim() } }));
  };
  rec.onerror = (e) => {
    if (browserRec === rec) browserRec = null;
    setDictState('idle');
    dictCallback = null;
    if (e.error !== 'aborted' && e.error !== 'no-speech') {
      showToast({ type: 'error', title: 'Voice typing stopped',
        message: `${e.error}. Nothing was sent.` });
    }
  };
  rec.onend = () => {
    if (browserRec !== rec) return;
    browserRec = null;
    setDictState('idle');
    recordDictationStats(finalText, (Date.now() - recordStart) / 1000);
    deliverTranscript(finalText);
  };
  recordStart = Date.now();
  setDictState('recording');
  try { rec.start(); } catch { browserRec = null; setDictState('idle'); return false; }
  return true;
}

export async function toggleRecording() {
  if (dictState === 'recording') { stopRecording(false); return; }
  if (dictState !== 'idle' || dictStarting) return;
  dictCancelled = false;
  stopSpeaking(); // mic-start stops speech (tap barge-in)
  if (window.__sangamServerStt === false
      && getSetting('browserVoiceInput') === true
      && startBrowserDictation()) {
    return;
  }
  if (!navigator.mediaDevices || !window.MediaRecorder) {
    showToast({ type: 'error', title: 'Recording not supported in this browser' });
    return;
  }
  // FIX2-CHAT: while the mic prompt is pending the state is still
  // idle, so a second tap started a second recorder (the first
  // stream leaked, mic stuck on) and Stop did nothing, then
  // recording began anyway. One start at a time; a stop during
  // the prompt cancels the pending start.
  dictStarting = true;
  const startToken = ++dictStartToken;
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    if (startToken !== dictStartToken) {
      stream.getTracks().forEach((t) => t.stop());
      return;
    }
    recordChunks = [];
    recordStream = stream;
    const mime = MediaRecorder.isTypeSupported('audio/webm') ? 'audio/webm' : '';
    recorder = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
    recorder.ondataavailable = (e) => { if (e.data.size) recordChunks.push(e.data); };
    recorder.onstop = () => {
      stream.getTracks().forEach((t) => t.stop());
      if (recordStream === stream) recordStream = null;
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
    if (startToken === dictStartToken) {
      showToast({ type: 'error', title: 'Microphone unavailable', message: err?.message || String(err) });
    }
  } finally {
    if (startToken === dictStartToken) dictStarting = false;
  }
}

/** Stop recording. discard=true throws the audio away. */
export function stopRecording(discard = false) {
  if (dictStarting) { dictStartToken++; dictStarting = false; }
  if (browserRec) {
    const rec = browserRec;
    if (discard) { browserRec = null; dictCallback = null; setDictState('idle'); }
    try { discard ? rec.abort() : rec.stop(); } catch { /* already stopped */ }
    return;
  }
  if (dictState !== 'recording' || !recorder) return;
  clearInterval(recordTimer);
  if (discard) dictCallback = null;
  if (discard) {
    const r = recorder;
    recorder = null;
    recordChunks = [];
    r.onstop = () => {};
    try { r.stop(); } catch {}
    // FIX3-CHAT: discarding replaced onstop (which stopped the mic
    // tracks) with a no-op — the microphone stayed on.
    recordStream?.getTracks().forEach((t) => t.stop());
    recordStream = null;
    setDictState('idle');
  } else {
    recorder.stop();
  }
}

async function sendForTranscription() {
  const token = ++dictToken;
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
    // FIX3-CHAT: cancelled/superseded while transcribing — the old
    // transcript must not land in a new dictation/composer (and
    // auto-send) after Stop.
    if (token !== dictToken || dictCancelled) return;
    lastBlob = null; // success — drop the blob (delete-after-transcribe)
    recordDictationStats(text, (Date.now() - recordStart) / 1000);
    deliverTranscript(text);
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
  dictCallback = null; // a cancelled utterance decides nothing
  dictCancelled = true;
  dictToken++; // invalidate any in-flight transcription
  if (dictState === 'recording' || dictStarting) stopRecording(true);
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
      // FIX3-CHAT: releasing while the mic prompt is still pending
      // must cancel the pending start, not record after release.
      if (dictState === 'recording' || dictStarting) stopRecording(false);
    }
  };
  micBtn.addEventListener('pointerup', release);
  micBtn.addEventListener('pointerleave', release);
  micBtn.addEventListener('click', (e) => {
    if (suppressClick) { suppressClick = false; e.preventDefault(); return; }
    void toggleRecording();
  });
}
