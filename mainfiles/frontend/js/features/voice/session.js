/**
 * Voice session (P47-VOICE) — talk to Sangam, Sangam talks back.
 *
 * A spoken turn is transcribed and sent through the SAME chat send
 * a typed turn uses: same model, same tools, same approval gate.
 * There is no second voice brain and no voice-only tool list.
 * Replies are spoken by default while the session is on (server
 * TTS, browser read-aloud fallback) and shown as captions here and
 * in the transcript. Interrupt by tapping Interrupt / the
 * microphone, or by speaking loudly (level monitor, headphones
 * work best). Ending the session restores the user's own
 * auto-speak / auto-send settings untouched — the session flag is
 * separate and never persisted.
 *
 * No wake word: no on-device engine is bundled and browser speech
 * recognition is not on-device everywhere, so always-listening
 * would be neither private nor honest (see /voice/manifest).
 */
import { showToast } from '../../shared/toast.js';
import {
  cleanForSpeech, getDictState, isSpeaking, onVoiceState,
  stopAllVoice, stopSpeaking, toggleRecording,
} from './controller.js';
// FIX5: getDictState also gates approval speech (below).

let active = false;
let announcedApprovals = new Set();
let bargeStream = null;
let bargeStarting = false; // FIX3-CHAT: one monitor start at a time
let bargeTimer = null;
let bargeLoudChecks = 0;
let speakingSince = 0;

export function isVoiceSessionActive() { return active; }

function captionEl() { return document.getElementById('voiceCaption'); }
function captionTextEl() {
  return document.querySelector('[data-voice-caption-text]');
}

export function setVoiceCaption(text) {
  const el = captionTextEl();
  if (el && text) el.textContent = text;
}

function syncSessionUi() {
  const bar = captionEl();
  if (bar) bar.hidden = !active;
  const btn = document.getElementById('voiceSessionBtn');
  if (btn) {
    btn.setAttribute('aria-pressed', active ? 'true' : 'false');
    btn.classList.toggle('toggle-on', active);
    const label = btn.querySelector('[data-voice-session-label]');
    if (label) label.textContent = active ? 'Voice on' : 'Voice conversation';
  }
  const interrupt = document.querySelector('[data-voice-interrupt]');
  if (interrupt) interrupt.hidden = !(active && isSpeaking());
}

/** Start listening for the next spoken turn. */
export function listenForTurn() {
  if (!active) return;
  const dict = getDictState();
  if (dict === 'idle') {
    void toggleRecording();
    setVoiceCaption('Listening… speak, then tap the microphone to send.');
  } else if (dict === 'transcribing') {
    // FIX5-CHAT-VOICE: honest caption — it is not listening yet.
    setVoiceCaption('Finishing transcription… tap the microphone when ready to speak.');
  } else {
    setVoiceCaption('Listening… speak, then tap the microphone to send.');
  }
}

/** Barge-in: stop the spoken reply cleanly and listen instead. */
export function bargeIn() {
  stopBargeMonitor();
  stopSpeaking();
  if (active) listenForTurn();
}

export function startVoiceSession() {
  if (active) return;
  active = true;
  window.__sangamVoiceSession = true;
  announcedApprovals = new Set();
  syncSessionUi();
  setVoiceCaption(
    'Voice on. Replies will be read aloud and shown here. '
    + 'Tap Interrupt to stop Sangam talking.');
  listenForTurn();
}

export function stopVoiceSession() {
  if (!active) return;
  active = false;
  window.__sangamVoiceSession = false;
  stopBargeMonitor();
  // FIX2-CHAT: ending the session also ends listening — before, the
  // mic kept recording (caption bar hidden) and the transcript
  // landed in the composer later, unasked.
  stopAllVoice();
  syncSessionUi();
}

export function toggleVoiceSession() {
  if (active) stopVoiceSession();
  else startVoiceSession();
}

/** A finished reply: caption it (spoken by maybeAutoSpeak). */
export function noteVoiceReply(text) {
  if (!active || !text) return;
  const clean = cleanForSpeech(text);
  if (clean.length <= 280) { setVoiceCaption(clean); return; }
  // FIX5: truncate at a word boundary, not mid-word.
  let cut = clean.lastIndexOf(' ', 280);
  if (cut <= 40) cut = 280;
  // FIX9-CHAT: never split a surrogate pair (emoji) at the cut.
  const code = clean.charCodeAt(cut - 1);
  if (code >= 0xD800 && code <= 0xDBFF) cut -= 1;
  setVoiceCaption(`${clean.slice(0, cut)}…`);
}

// FIX9-CHAT: ctx.close()/resume() return undefined in some
// browsers — .catch on undefined crashed barge-in before it fired.
function settleCtxPromise(result) {
  try { result?.catch?.(() => {}); } catch { /* noop */ }
}
function closeCtx(ctx) {
  try { settleCtxPromise(ctx?.close?.()); } catch { /* noop */ }
}

// --- Speak-to-interrupt monitor -------------------------------------
// While Sangam speaks in a session, watch the microphone level. A
// loud, sustained level after a short grace period is treated as
// the user talking over Sangam: stop speech, start listening.
// Speakers can false-trigger this — the caption says headphones
// work best, and tap Interrupt always works. The mic stream is
// closed the moment speech ends or the session stops.
const BARGE_RMS = 0.22;
const BARGE_CHECKS = 3; // ~300 ms sustained
const BARGE_GRACE_MS = 700;

async function startBargeMonitor() {
  if (!speakingSince) speakingSince = Date.now();
  if (!active || bargeStream || bargeStarting
      || !navigator.mediaDevices?.getUserMedia) return;
  bargeStarting = true;
  try {
    bargeStream = await navigator.mediaDevices.getUserMedia({ audio: true });
  } catch { return; } // tap interrupt still works
  finally { bargeStarting = false; }
  if (!active || !isSpeaking()) { stopBargeMonitor(); return; }
  let ctx;
  try {
    ctx = new (window.AudioContext || window.webkitAudioContext)();
  } catch {
    // FIX7-CHAT: no AudioContext left the barge mic stream open
    // with no monitor and no retry — release it; tap Interrupt
    // still works.
    stopBargeMonitor();
    return;
  }
  // FIX4-CHAT-VOICE: a context created outside a user gesture can
  // start suspended — the analyser then reads silence forever and
  // speak-to-interrupt silently never fires.
  try { settleCtxPromise(ctx.resume?.()); } catch { /* noop */ }
  let analyser;
  try {
    // FIX8-CHAT: source/analyser setup throwing left the mic
    // stream open with no monitor (same leak FIX7 closed for the
    // AudioContext constructor).
    const source = ctx.createMediaStreamSource(bargeStream);
    analyser = ctx.createAnalyser();
    analyser.fftSize = 512;
    source.connect(analyser);
  } catch {
    closeCtx(ctx);
    stopBargeMonitor();
    return;
  }
  const samples = new Float32Array(analyser.fftSize);
  bargeLoudChecks = 0;
  bargeTimer = window.setInterval(() => {
    try {
      analyser.getFloatTimeDomainData(samples);
    } catch {
      // FIX9-CHAT: a dead analyser threw every 100 ms forever,
      // mic open, monitor dead. Stop cleanly; tap Interrupt works.
      stopBargeMonitor();
      return;
    }
    let sum = 0;
    for (const v of samples) sum += v * v;
    const rms = Math.sqrt(sum / samples.length);
    if (Date.now() - speakingSince > BARGE_GRACE_MS && rms > BARGE_RMS) {
      bargeLoudChecks += 1;
      if (bargeLoudChecks >= BARGE_CHECKS) bargeIn();
    } else {
      bargeLoudChecks = 0;
    }
  }, 100);
  bargeStream.__ctx = ctx;
}

function stopBargeMonitor() {
  if (bargeTimer) { window.clearInterval(bargeTimer); bargeTimer = null; }
  if (bargeStream) {
    bargeStream.getTracks().forEach((t) => t.stop());
    closeCtx(bargeStream.__ctx);
    bargeStream = null;
  }
  bargeLoudChecks = 0;
}

/** Wire the session button, caption bar, and event hooks once. */
export function initVoiceSession() {
  const btn = document.getElementById('voiceSessionBtn');
  if (!btn || btn.dataset.voiceSessionWired) return;
  btn.dataset.voiceSessionWired = '1';
  btn.addEventListener('click', () => {
    if (!active && window.__sangamVoiceInputReady === false) {
      showToast({ type: 'info', title: 'Voice input is not ready',
        message: 'Install a speech-to-text engine, or turn on '
          + 'Browser voice typing in Settings, then try again.' });
      return;
    }
    toggleVoiceSession();
  });
  document.querySelector('[data-voice-interrupt]')
    ?.addEventListener('click', () => bargeIn());
  document.querySelector('[data-voice-stop]')
    ?.addEventListener('click', () => stopVoiceSession());
  document.querySelector('[data-voice-listen]')
    ?.addEventListener('click', () => listenForTurn());

  onVoiceState((state) => {
    syncSessionUi();
    if (!active) return;
    // FIX5-CHAT-VOICE: barge-in covers TTS fetching too — speaking
    // over Sangam while it fetched did nothing, then the reply
    // started over the user.
    if (state === 'speaking' || state === 'fetching') {
      if (state === 'speaking') speakingSince = Date.now();
      void startBargeMonitor();
    } else if (state === 'idle') {
      stopBargeMonitor();
      speakingSince = 0; // FIX6-CHAT: grace restarts each reply
    }
  });
  document.addEventListener('sangam:dictation-interim', (e) => {
    if (active && e.detail?.text) setVoiceCaption(`Hearing: ${e.detail.text}`);
  });
  document.addEventListener('sangam:dictation-transcribed', (e) => {
    if (active && e.detail?.text) {
      setVoiceCaption(`You said: ${e.detail.text}`);
    }
  });
  // Two-way telling: an approval arriving mid-session is announced
  // in the caption and spoken, once per approval. Sensitive ones
  // say plainly that a tap on the card is required.
  document.addEventListener('sangam:approval-pending', async (e) => {
    if (!active) return;
    const { id, label, sensitive } = e.detail || {};
    if (!id || announcedApprovals.has(id)) return;
    announcedApprovals.add(id);
    // FIX48-D: bound the session set (telling-spoken precedent);
    // only recent approvals can be re-offered, and the approval
    // card itself remains the backstop.
    while (announcedApprovals.size > 512) {
      announcedApprovals.delete(announcedApprovals.values().next().value);
    }
    const prompt = sensitive
      ? `Approval needed: ${label || 'a request'}. This one needs your tap on Allow or Deny.`
      : `Approval needed: ${label || 'a request'}. Say yes or no, or tap Allow or Deny.`;
    setVoiceCaption(prompt);
    // FIX5-CHAT-VOICE: never talk over a spoken reply or a live
    // recording (the mic would transcribe Sangam itself) — the
    // caption carries it, and the card is tappable either way.
    if (isSpeaking() || getDictState() === 'recording') return;
    const { speak } = await import('./controller.js');
    if (active && !isSpeaking() && getDictState() !== 'recording') void speak(prompt);
  });
  syncSessionUi();
}
