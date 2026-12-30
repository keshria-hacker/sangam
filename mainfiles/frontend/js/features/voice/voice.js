/**
 * Voice feature — compatibility layer over ./controller.js.
 *
 * All voice I/O goes through the Voice Controller state machine.
 * This module keeps the existing exports (initVoice, speakText,
 * stopSpeaking, maybeAutoSpeak, refreshVoiceSettings) so callers
 * don't change.
 */
import { apiFetch, apiPost } from '../../shared/http.js';
import { getFeatures } from '../../shared/features.js';
import { showToast } from '../../shared/toast.js';
import { escapeHtml } from '../../shared/utils.js';
import { getSetting, setSetting } from '../../shared/settings_store.js';
import {
  speak, stopSpeaking as controllerStop, stopAllVoice, getDictState,
  toggleRecording, onVoiceState, getSpeakingNode, wirePushToTalk, dictateIntoFocused,
} from './controller.js';
import {
  initVoiceSession, isVoiceSessionActive, noteVoiceReply, stopVoiceSession,
} from './session.js';


let voiceEnabled = false;
let voiceStatus = null;

export function isVoiceEnabled() { return voiceEnabled; }

/** Called once at app startup. Returns true when voice UI should show. */
export async function initVoice() {
  const micBtn = document.getElementById('micBtn');
  if (micBtn && !micBtn.dataset.wired) {
    micBtn.dataset.wired = '1';
    // Refine A: explicit target, so the send guard can tell the
    // main composer from a workspace composer's dictation.
    wirePushToTalk(micBtn, document.getElementById('messageInput'));
  }
  // OPT-8: shared getter — one /features request for the whole startup.
  voiceEnabled = !!(await getFeatures()).voice;
  // P51-B (owner: mic missing in desktop chat box): the mic beside
  // Send is ALWAYS visible, every width, desktop included. Whether
  // a lane is ready decides what a tap does (local engine, browser
  // voice typing, or a plain explanation) — never invisibility.
  micBtn?.classList.remove('hidden');
  if (!voiceEnabled) {
    document.getElementById('voiceSessionBtn')?.classList.add('hidden');
    // P51B5-A: the always-visible mic still recorded here, then
    // posted to a disabled voice lane and failed — and the
    // cancel button/global stops were never wired. Dictation
    // falls back to the browser lane on the user's tap (the
    // P51-B law); only the voice session stays hidden.
    window.__sangamServerStt = false;
    window.__sangamServerTts = false;
    wireDictCancel();
    wireGlobalStops();
    return false;
  }
  try {
    voiceStatus = await (await apiFetch('/voice/status')).json();
  } catch {
    voiceStatus = null;
  }
  // RL-B: the Browser voice typing / Browser read-aloud switches
  // now tell the truth. They default on (tap mic / Speak is the
  // consent for that one use, P51-B), and turning one off really
  // stops that browser lane — before, both showed off while
  // dictation and read-aloud worked anyway. A real server engine
  // still enables its lane either way.
  const browserIn = !!(window.SpeechRecognition
    || window.webkitSpeechRecognition)
    && getSetting('browserVoiceInput') !== false;
  const browserOut = 'speechSynthesis' in window
    && getSetting('browserVoiceOutput') !== false;
  const serverIn = !!(voiceStatus && voiceStatus.stt_engine);
  const serverOut = !!(voiceStatus && voiceStatus.tts_engine);
  window.__sangamVoice = browserOut || serverOut;
  window.__sangamServerTts = serverOut;
  // P51-B: controller prefers local/server STT (offline), else
  // browser voice typing on explicit mic tap.
  window.__sangamServerStt = serverIn;
  window.__sangamVoiceInputReady = browserIn || serverIn;
  micBtn?.classList.remove('hidden'); // P51-B: always beside Send
  initVoiceSession();

  wireDictCancel();
  wireGlobalStops();
  return true;
}

/** Cancel button discards the recording; shown while recording. */
function wireDictCancel() {
  const cancelBtn = document.getElementById('dictCancelBtn');
  if (cancelBtn && !cancelBtn.dataset.wired) {
    cancelBtn.dataset.wired = '1';
    cancelBtn.addEventListener('click', async () => {
      const { stopRecording } = await import('./controller.js');
      stopRecording(true);
      // P51B109-C: cancelling hid this button and dropped focus
      // to <body> at both widths; hand it back to the mic toggle.
      document.getElementById('micBtn')?.focus({ preventScroll: true });
    });
  }
  // Show/hide cancel button with dictation state
  if (!cancelBtn?.dataset.stateWired) {
    if (cancelBtn) cancelBtn.dataset.stateWired = '1';
    document.addEventListener('sangam:dict-state', (e) => {
      cancelBtn?.classList.toggle('hidden', e.detail.state !== 'recording');
    });
  }
}

/** Stop voice on Escape, before sending, and on chat switch. */
function wireGlobalStops() {
  if (window.__sangamVoiceStops) return;
  window.__sangamVoiceStops = true;
  document.addEventListener('keydown', (e) => {
    // FIX6-CHAT: Escape that cancels an IME candidate, closes a
    // dialog, or cancels a message edit is not a voice stop.
    if (e.key === 'Escape' && !e.isComposing && e.keyCode !== 229
        && !e.target?.closest?.('dialog, .msg-edit-textarea')) {
      // P47-VOICE: Escape ends a voice session, not just speech.
      if (isVoiceSessionActive()) stopVoiceSession();
      stopAllVoice();
    }
    // P16-REF2: dictate into the field you are in (Sangam only).
    if (e.ctrlKey && e.shiftKey && e.code === 'Space' && !e.repeat
        && !e.isComposing && e.keyCode !== 229) {
      e.preventDefault();
      dictateIntoFocused();
    }
  });
  document.addEventListener('sangam:before-send', () => {
    // A spoken turn sends through chat: stop talking, keep session.
    if (isVoiceSessionActive()) controllerStop();
    else stopAllVoice();
  });
  document.addEventListener('sangam:chat-switched', () => {
    if (isVoiceSessionActive()) controllerStop();
    else stopAllVoice();
  });
}

// --- Re-exports over the controller ---

/** Speak text aloud (toggle if the same node is speaking). */
export async function speakText(text, node = null) {
  return speak(text, node);
}

export function stopSpeaking() {
  controllerStop();
}

/** Auto-speak hook for completed assistant messages (setting-gated). */
export function maybeAutoSpeak(text) {
  if (!voiceEnabled) return;
  try {
    // P47-VOICE: spoken by default inside a voice session,
    // whatever the standing auto-speak setting says; the caption
    // mirrors the reply. Outside a session the setting rules.
    // FIX5-CHAT-VOICE: never speak over live dictation — the mic
    // would transcribe Sangam's own reply as the user's words.
    const dictating = getDictState() === 'recording';
    if (isVoiceSessionActive()) {
      noteVoiceReply(text);
      if (!dictating) speak(text);
    } else if (getSetting('voiceAutoSpeak') && !dictating) speak(text);
  } catch { /* noop */ }
}

export { onVoiceState, stopAllVoice, toggleRecording, getSpeakingNode };

// --- Settings UI (container-scoped; the legacy modal is gone) ---

/**
 * Phase 8 B2: container-scoped voice settings for the Settings page.
 * Builds the same UI as refreshVoiceSettings but inside `host`.
 */
export async function renderVoiceSettings(host) {
  if (!host || host.dataset.voiceWired) return;
  host.dataset.voiceWired = '1';
  host.innerHTML = '<p class="settings-hint">Loading voice settings…</p>';
  const settings = null; // legacy
  const status = voiceStatus || {};
  const ttsEngine = status.tts_engine;
  const sttEngine = status.stt_engine;

  // D-P4-A3 (F-P2-06): the engine status is a short list with full
  // labels and punctuation, not run-on fragments ("TTS unavailable
  // STT unavailable"); the no-voices line is a sentence.
  let voicesHtml = '<p class="settings-hint">Using the default voice — no other voices installed.</p>';
  try {
    const voices = await (await apiFetch('/voice/voices')).json();
    if (Array.isArray(voices) && voices.length) {
      voicesHtml = `<select data-voice-select class="provider-key-input" aria-label="TTS voice">` +
        `<option value="">Default voice</option>` +
        voices.map((v) => `<option value="${escapeHtml(v.id)}"${getSetting('voiceId') === v.id ? ' selected' : ''}>${escapeHtml(v.name)} (${escapeHtml(v.engine)})</option>`).join('') +
        `</select>`;
    }
  } catch { /* keep the explanatory default */ }

  // P3-9: Engine section — local speech engine (VoiceStudio local-API
  // shape). The engine itself is a separate local service; Sangam only
  // stores its base URL (voiceEngineBaseUrl setting) and probes it.
  const engineUrl = getSetting('voiceEngineBaseUrl') || '';
  host.innerHTML = `
    <ul class="voice-status-list">
      <li><strong>Speaking (read aloud):</strong> ${ttsEngine ? escapeHtml(ttsEngine) : 'no local engine — your browser voice is used when Browser read-aloud below is on'}</li>
      <li><strong>Listening (dictation):</strong> ${sttEngine ? escapeHtml(sttEngine) : 'no local engine — browser voice typing is used when it is on below'}</li>
    </ul>
    <div class="memory-controls">${voicesHtml}</div>
    <div class="voice-settings-row">
      <span class="switch-label">Speak replies aloud by default</span>
      <label class="switch">
        <input type="checkbox" data-voice-autospeak aria-label="Read responses aloud automatically"${getSetting('voiceAutoSpeak') ? ' checked' : ''}>
        <span class="switch-track"><span class="switch-thumb"></span></span>
      </label>
    </div>
    <p class="settings-hint">When on, typed-chat replies are read aloud too, through the voice engine above (browser read-aloud if no engine is installed). Voice conversation always speaks while it is on. You can also say or type “speak replies aloud”.</p>
    <div class="voice-settings-row">
      <span class="switch-label">Wake word</span>
      <label class="switch">
        <input type="checkbox" data-voice-wakeword disabled aria-label="Wake word (not available yet)">
        <span class="switch-track"><span class="switch-thumb"></span></span>
      </label>
    </div>
    <p class="settings-hint">Not available yet — Sangam is not always listening, and this switch cannot turn a wake word on. The “hey Sangam” detector is proven in the lab on sample audio (small on-device model, checked on this computer only, never recorded or sent), but it is not bundled, there is no always-on microphone capture outside a browser tab, and it has not been measured with your voice on your laptop. If it ever ships it will be off by default, with a mic-live indicator that cannot be hidden and one-tap mute. Until then tap the microphone beside Send, speak, and tap it again — your words land in the message box, editable, and nothing sends until you press Send.</p>
    <p class="settings-hint">Voice conversation lives in the chat composer's More menu: speak, and Sangam answers aloud with captions, using the same tools as typed chat. Ctrl+Shift+Space dictates into the field you are in. The microphone is only on while you speak. Instant commands need no model: try “what needs me”, “note: buy milk”, “remind me to call home in 2 hours”, or “instant help”.</p>
    <h4 class="sp-section-subtitle">Voice in this browser</h4>
    <p class="settings-hint">Simple speak-and-listen using your browser — not a live voice conversation. The Browser voice typing and Browser read-aloud switches are just below this section.</p>
    <div class="memory-controls">
      <button type="button" class="btn-secondary btn-sm" data-voice-tts-test>Hear a test sentence</button>
      <button type="button" class="btn-secondary btn-sm" data-voice-stt-test>Try voice typing</button>
    </div>
    <p class="settings-hint" data-voice-browser-out aria-live="polite"></p>
    <h4 class="sp-section-subtitle">What leaves this computer</h4>
    <p class="settings-hint">For each chat and voice mode, exactly what is sent and to whom — built from your current engines and addresses, not a promise. “Conditional” means another program (your browser or a gateway) decides, so Sangam cannot promise.</p>
    <div data-voice-egress><p class="settings-hint">Checking your current setup…</p></div>
    <h4 class="sp-section-subtitle">Engine</h4>
    <p class="settings-hint">Local speech engine (TTS + STT) running on this machine or your private network. Only local addresses are used — the engine itself is a separate service, not part of Sangam.</p>
    <div class="memory-controls">
      <input type="url" data-voice-engine-url class="provider-key-input" placeholder="http://127.0.0.1:8000" value="${escapeHtml(engineUrl)}" aria-label="Local speech engine base URL">
      <button type="button" class="btn-secondary btn-sm" data-voice-engine-test>Test connection</button>
    </div>
    <p class="settings-hint" data-voice-engine-status role="status">Checking engine…</p>
    ${!ttsEngine && !sttEngine ? '<p class="settings-hint">No local voice engine is installed, so the browser lanes above do the speaking and listening. A local engine (kokoro for speaking, faster-whisper for listening) keeps voice fully on this computer; it is an extra install, not required to use voice.</p>' : ''}`;

  const statusEl = host.querySelector('[data-voice-engine-status]');
  // P3-9 race guard (found by the P3-9 probe): the Test button and the
  // URL change handler both refresh the status line asynchronously.
  // Each refresh takes a sequence number; a stale response never
  // overwrites a newer result.
  let engineStatusSeq = 0;
  const renderEngineStatus = (result, seq) => {
    if (!statusEl || (seq !== undefined && seq !== engineStatusSeq)) return;
    if (!result || !result.configured) {
      statusEl.textContent = 'No local engine configured.';
      return;
    }
    if (result.reachable) {
      const version = result.version ? ` ${result.version}` : '';
      statusEl.textContent = `Engine reachable — ${result.name || 'local speech engine'}${version}.`;
    } else {
      statusEl.textContent = `Engine unreachable — ${result.detail || 'the engine did not answer.'}`;
    }
  };
  const refreshEngineStatus = async (delayMs = 0) => {
    const seq = ++engineStatusSeq;
    if (delayMs) await new Promise((resolve) => setTimeout(resolve, delayMs));
    if (seq !== engineStatusSeq) return;
    try {
      renderEngineStatus(await (await apiFetch('/voice/engine')).json(), seq);
    } catch {
      if (seq === engineStatusSeq && statusEl) statusEl.textContent = 'Engine status unavailable — reopen Settings to try again.';
    }
  };
  void refreshEngineStatus();

  host.querySelector('[data-voice-engine-url]')?.addEventListener('change', (e) => {
    setSetting('voiceEngineBaseUrl', e.target.value.trim());
    if (statusEl) statusEl.textContent = 'Saved — checking engine…';
    // The settings save is debounced (~800 ms), so the status read
    // waits until the save has landed before probing the saved URL.
    void refreshEngineStatus(1500);
  });
  host.querySelector('[data-voice-engine-test]')?.addEventListener('click', async (e) => {
    const btn = e.currentTarget;
    const url = host.querySelector('[data-voice-engine-url]')?.value.trim() || '';
    if (!url) {
      if (statusEl) statusEl.textContent = 'Enter a local engine URL first.';
      return;
    }
    btn.disabled = true;
    if (statusEl) statusEl.textContent = 'Testing connection…';
    try {
      const res = await apiPost('/voice/engine/test', { base_url: url }, false);
      const data = await res.json().catch(() => ({}));
      const seq = ++engineStatusSeq;
      if (!res.ok) {
        if (statusEl) statusEl.textContent = `Could not test — ${data.detail || res.status}.`;
      } else {
        renderEngineStatus(data, seq);
      }
    } catch (err) {
      if (statusEl) statusEl.textContent = `Could not test — ${err?.message || String(err)}.`;
    } finally {
      btn.disabled = false;
    }
  });

  // P48-WAKE egress table: rendered from /voice/egress so the
  // words always match the live engine/address configuration.
  const egressEl = host.querySelector('[data-voice-egress]');
  if (egressEl) {
    const LEAVES_LABEL = { stays: 'Stays here', local: 'Local network',
      leaves: 'Leaves this computer', conditional: 'Depends' };
    apiFetch('/voice/egress').then((res) => res.json()).then((data) => {
      if (!egressEl.isConnected || !Array.isArray(data?.rows)) return;
      egressEl.innerHTML = data.rows.map((row) => `
        <div class="voice-egress-row">
          <p><strong>${escapeHtml(row.mode)}</strong> — ${escapeHtml(LEAVES_LABEL[row.leaves] || row.leaves)}</p>
          <p class="settings-hint">${escapeHtml(row.what)} To: ${escapeHtml(row.to)} ${escapeHtml(row.current || '')}</p>
        </div>`).join('')
        + `<p class="settings-hint">${escapeHtml(data.note || '')}</p>`;
    }).catch(() => {
      if (egressEl.isConnected) {
        egressEl.innerHTML = '<p class="settings-hint">Could not check '
          + 'the current setup — reopen Settings to try again. '
          + 'Nothing about your setup was changed.</p>';
      }
    });
  }

  // P51B84-SETTINGS: browser-voice test buttons moved here from
  // Personalization, with the switches below — one voice place.
  const browserOut = host.querySelector('[data-voice-browser-out]');
  host.querySelector('[data-voice-tts-test]')?.addEventListener('click', () => {
    if (!('speechSynthesis' in window)) {
      if (browserOut) browserOut.textContent = 'This browser does not offer reading aloud.';
      return;
    }
    window.speechSynthesis.cancel();
    const utter = new SpeechSynthesisUtterance('Hello from Sangam. This is your browser reading aloud.');
    if (browserOut) browserOut.textContent = 'Speaking the test sentence with your browser voice…';
    utter.onend = () => { if (browserOut) browserOut.textContent = 'Test sentence finished. If you heard nothing, check this device\'s volume and browser sound permission.'; };
    utter.onerror = () => { if (browserOut) browserOut.textContent = 'Your browser could not speak the test sentence. Check this device\'s volume and browser sound permission.'; };
    window.speechSynthesis.speak(utter);
  });
  host.querySelector('[data-voice-stt-test]')?.addEventListener('click', () => {
    const Rec = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!Rec) {
      if (browserOut) browserOut.textContent = 'This browser does not offer voice typing.';
      return;
    }
    const rec = new Rec();
    if (browserOut) browserOut.textContent = 'Listening… speak now. It stops by itself after a pause.';
    rec.onresult = (e) => { if (browserOut) browserOut.textContent = `Heard: ${e.results[0][0].transcript}`; };
    rec.onerror = (e) => {
      const plain = { 'not-allowed': 'microphone permission was refused', 'no-speech': 'no speech was heard', 'audio-capture': 'no microphone was found', network: 'the browser speech service could not be reached' }[e.error]
        || 'voice typing stopped';
      if (browserOut) browserOut.textContent = `Voice typing stopped — ${plain}. Nothing was saved.`;
    };
    rec.onend = () => {
      if (browserOut && browserOut.textContent.startsWith('Listening')) {
        browserOut.textContent = 'Voice typing stopped. Nothing was heard, so nothing was saved.';
      }
    };
    rec.start();
  });
  host.querySelector('[data-voice-autospeak]')?.addEventListener('change', (e) => {
    setSetting('voiceAutoSpeak', e.target.checked);
    if (!e.target.checked) controllerStop();
  });
  host.querySelector('[data-voice-select]')?.addEventListener('change', (e) => {
    setSetting('voiceId', e.target.value || '');
  });
}
