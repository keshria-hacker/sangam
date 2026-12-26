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
import { apiFetch, plainApiMessage } from '../../shared/http.js';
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

/** FIX4-CHAT-VOICE: split long text into speakable chunks at
 * sentence/word boundaries. Replies used to be silently cut at
 * 4,000 characters mid-sentence; now every chunk is spoken in
 * order and Stop works between (and during) chunks. */
export function splitSpeechChunks(text, max = 3500) {
  const clean = String(text || '').trim();
  if (!clean) return [];
  // FIX7-CHAT: a non-positive cap looped forever; a cut at the cap
  // could split a surrogate pair (emoji read as replacement chars).
  if (!Number.isFinite(max) || max < 1) max = 3500;
  max = Math.floor(max);
  const chunks = [];
  let rest = clean;
  while (rest.length > max) {
    const window = rest.slice(0, max);
    let cut = Math.max(window.lastIndexOf('. '), window.lastIndexOf('! '),
      window.lastIndexOf('? '), window.lastIndexOf('\n'));
    if (cut < max * 0.4) cut = window.lastIndexOf(' ');
    if (cut <= 0) {
      cut = max;
      const code = rest.charCodeAt(cut - 1);
      if (code >= 0xD800 && code <= 0xDBFF && cut > 1) cut -= 1;
    } else cut += 1;
    chunks.push(rest.slice(0, cut).trim());
    rest = rest.slice(cut).trim();
  }
  if (rest) chunks.push(rest);
  return chunks.filter(Boolean);
}

let currentAudioResolve = null;

/** Speak text. If already speaking this node, toggles to stop. */
export async function speak(text, node = null) {
  if (typeof text !== 'string' || !text.trim()) return;
  // Toggle: clicking speak on the active node stops it
  if (node && node === speakingNode && isSpeaking()) {
    stopSpeaking();
    return;
  }
  // FIX7-CHAT: decide there is something to say BEFORE stopping
  // whatever is playing — a code-only reply silenced the current
  // speech and then said nothing.
  const chunks = splitSpeechChunks(cleanForSpeech(text));
  if (!chunks.length) {
    showToast({ type: 'info', title: 'Nothing to read aloud' });
    return;
  }
  stopSpeaking();
  const token = ++speechToken;
  const voiceId = getSetting('voiceId') || null;
  // FIX5-CHAT-VOICE: speech speed reaches the server engine too
  // (it supports it) — before, only the browser fallback honoured
  // the setting and the main path silently ignored it.
  const speedSetting = getSetting('voiceSpeed');
  const speed = typeof speedSetting === 'number' && speedSetting > 0
    ? Math.min(2, Math.max(0.5, speedSetting)) : null;
  // G1: no server TTS — browser voice, no doomed 503.
  // RL-B: unless Browser read-aloud is switched off — then say so
  // plainly instead of speaking anyway or failing silently.
  if (window.__sangamServerTts === false) {
    if (getSetting('browserVoiceOutput') === false) {
      showToast({ type: 'info', title: 'Browser read-aloud is off',
        message: 'Turn it on in Settings, Voice and Output, to hear replies in your browser voice.' });
      return;
    }
    browserSpeak(text, token, node);
    return;
  }
  setSpeechState('fetching', node);

  // FIX5-CHAT-VOICE: prefetch the next chunk while this one plays,
  // so long replies do not pause for a synthesis round-trip
  // between every chunk.
  const fetchChunk = async (chunk) => {
    const controller = new AbortController();
    fetchController = controller;
    try {
      const res = await apiFetch('/voice/tts', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: chunk, voice: voiceId,
          ...(speed && speed !== 1 ? { speed } : {}) }),
        signal: controller.signal,
      });
      if (!res.ok) throw new Error(plainApiMessage(res.status));
      const buf = await res.arrayBuffer();
      if (!buf.byteLength) throw new Error('empty audio');
      return { buf, type: res.headers.get('content-type') || 'audio/wav' };
    } finally {
      if (fetchController === controller) fetchController = null;
    }
  };
  let prefetched = fetchChunk(chunks[0]);
  prefetched.catch(() => {}); // handled in the loop below
  for (const [index, chunk] of chunks.entries()) {
    if (token !== speechToken) return; // stopped/superseded
    try {
      const { buf, type } = await prefetched;
      if (token !== speechToken) return;
      if (index + 1 < chunks.length) {
        prefetched = fetchChunk(chunks[index + 1]);
        prefetched.catch(() => {});
      }
      const url = URL.createObjectURL(new Blob([buf], { type }));
      const audio = new Audio(url);
      currentAudio = audio;
      setSpeechState('speaking', node);
      await new Promise((resolve) => {
        currentAudioResolve = resolve;
        let settled = false;
        const done = (failed) => {
          if (settled) return;
          settled = true;
          URL.revokeObjectURL(url);
          if (currentAudio === audio) currentAudio = null;
          if (currentAudioResolve === resolve) currentAudioResolve = null;
          // FIX7-CHAT: playback refusal (autoplay policy) or a
          // decode error ended read-aloud silently. Say so plainly
          // — unless Stop/supersede already moved the token on.
          if (failed && token === speechToken) {
            showToast({ type: 'error', title: 'Reading aloud could not start',
              message: 'Tap the speaker button again to hear this reply.' });
          }
          resolve();
        };
        audio.onended = () => done(false);
        audio.onerror = () => done(true);
        audio.play().catch(() => done(true));
      });
    } catch (err) {
      if (err?.name === 'AbortError' || token !== speechToken) return;
      if (index === 0 && getSetting('browserVoiceOutput') !== false) {
        // Backend TTS unavailable — browser fallback for the whole text
        browserSpeak(text, token, node);
      } else if (index === 0) {
        showToast({ type: 'info', title: 'Browser read-aloud is off',
          message: 'The local speech engine could not speak, and browser read-aloud is off in Settings, Voice and Output.' });
        if (token === speechToken) setSpeechState('idle');
      } else {
        // Later chunk failed: say so plainly instead of restarting
        // the whole reply in another voice or stopping silently.
        showToast({ type: 'error', title: 'Reading aloud stopped',
          message: 'The speech engine failed partway through this reply.' });
        if (token === speechToken) setSpeechState('idle');
      }
      return;
    }
  }
  if (token === speechToken) setSpeechState('idle');
}

/** Strip markdown/code so browser read-aloud sounds like speech,
 * matching the server TTS cleaning. Captions keep the full text. */
export function cleanForSpeech(text) {
  const link = (m) => { // keep sentence punctuation after a URL
    let trail = '';
    while (m && '.,!?;:'.includes(m.at(-1))) { trail = m.at(-1) + trail; m = m.slice(0, -1); }
    while (m.endsWith(')') && m.split(')').length > m.split('(').length) {
      trail = `)${trail}`; m = m.slice(0, -1);
    }
    return `link${trail}`;
  };
  return String(text || '')
    .replace(/```[\s\S]*?```/g, ' [code omitted] ')
    // FIX6-CHAT: an unclosed fence (stopped/truncated reply) was
    // read aloud in full; HTML tags and quote/list markers too.
    .replace(/```[\s\S]*$/g, ' [code omitted] ')
    .replace(/~~~[\s\S]*?(?:~~~|$)/g, ' [code omitted] ')
    // FIX8-CHAT: autolinks keep their words.
    // FIX9-CHAT: <mailto:…> vanished into the HTML strip below.
    .replace(/<mailto:([^>\s]+)>/gi, '$1')
    .replace(/<([\w.+-]+@[\w-]+(?:\.[\w-]+)+)>/g, '$1')
    .replace(/<https?:\/\/[^>\s]+>/g, 'link')
    // FIX10-CHAT: tag-shaped only (maths kept).
    .replace(/<!--[\s\S]*?-->|<\/?[A-Za-z][^>]*>|<![^>]*>/g, ' ')
    // FIX7/8-CHAT: entities spoken as words, never by name.
    .replace(/&(#x?[0-9a-f]+|[a-z]+);/gi, (m) => {
      const common = { '&amp;': '&', '&lt;': '<', '&gt;': '>', '&quot;': '"',
        '&apos;': "'", '&#39;': "'", '&#x27;': "'", '&nbsp;': ' ' }[m.toLowerCase()];
      if (common !== undefined) return common;
      try {
        const t = document.createElement('textarea');
        t.innerHTML = m;
        return t.value === m ? ' ' : t.value;
      } catch { return ' '; }
    })
    .replace(/^\s*(?:>\s?)+/gm, '')
    .replace(/^\s*(?:[-*+]|\d+[.)])\s+\[[ xX]\]\s+/gm, '')
    .replace(/^\s*(?:[-*+]|\d+[.)])\s+/gm, '')
    .replace(/^\s*(?:-{3,}|\*{3,}|_{3,})\s*$/gm, ' ')
    // FIX8-CHAT: setext underlines / table separators unspoken.
    .replace(/^\s*=+\s*$/gm, ' ')
    .replace(/^\s*(?:\|?\s*:?-{3,}:?\s*)+(?:\|\s*:?-{3,}:?\s*)*\|?\s*$/gm, ' ')
    .replace(/^\[\^[^\]]+\]:\s*/gm, '')
    .replace(/\[\^[^\]]+\]/g, '')
    .replace(/\bwww\.\S+/g, link)
    .replace(/`([^`]*)`/g, '$1')
    // FIX8-CHAT: reference links/definitions unspoken.
    .replace(/^\[(?!\^)[^\]]+\]:\s*\S+.*$/gm, ' ')
    .replace(/!\[([^\]]*)\]\((?:[^()]|\([^()]*\))*\)/g, '$1')
    .replace(/\[([^\]]*)\]\((?:[^()]|\([^()]*\))*\)/g, '$1')
    .replace(/!?\[([^\]]+)\]\[[^\]]*\]/g, '$1')
    // Maths delimiters unspoken (currency untouched).
    .replace(/\$\$([^$]+)\$\$/g, '$1')
    // FIX9-CHAT: "$5 and $10" paired as maths and both dollar
    // signs vanished; a body starting with a digit is money.
    .replace(/\$([^$\n]+)\$/g, (m, body) => (
      /[A-Za-z\\^_{}]/.test(body) && !/^\d/.test(body) ? body : m))
    // FIX5-CHAT-VOICE: bare URLs, table pipes and snake_case were
    // spoken raw ("h t t p s colon slash slash…", "user underscore
    // name"). Say them like a person would.
    .replace(/https?:\/\/\S+/g, link)
    .replace(/^\s*\|?[\s:|-]+\|\s*$/gm, ' ')
    // FIX13-CHAT: table edge pipes became leading/trailing
    // commas and emoji were spoken by name (server parity).
    .replace(/^\s*\|\s*/gm, '')
    .replace(/\s*\|\s*$/gm, '')
    .replace(/\|/g, ', ')
    .replace(/\s+,/g, ',')
    .replace(/(?:,\s*){2,}/g, ', ')
    .replace(/[\u{1F000}-\u{1FAFF}\u2600-\u27BF\uFE0F\u200D]+/gu, ' ')
    .replace(/([A-Za-z0-9])_(?=[A-Za-z0-9])/g, '$1 ')
    .replace(/^#{1,6}\s*/gm, '')
    .replace(/[*_~]{1,3}/g, '')
    .replace(/\s+/g, ' ')
    .trim();
}

async function browserSpeak(text, token, node) {
  try {
    if (!('speechSynthesis' in window)) {
      if (token === speechToken) {
        showToast({ type: 'error', title: 'No speech engine available' });
        setSpeechState('idle');
      }
      return;
    }
    let rate = 1;
    try {
      const { getSetting } = await import('../../shared/settings_store.js');
      const speed = getSetting('voiceSpeed');
      // FIX7-CHAT: clamp like the server path (0.5-2).
      if (typeof speed === 'number' && Number.isFinite(speed) && speed > 0) {
        rate = Math.min(2, Math.max(0.5, speed));
      }
    } catch { /* use default rate */ }
    // FIX3-CHAT: Stop during the settings import must not be
    // followed by speech starting anyway.
    if (token !== speechToken) return;
    setSpeechState('speaking', node);
    window.speechSynthesis.cancel();
    // FIX4-CHAT-VOICE: speak every chunk (long single utterances
    // are cut off by some browsers, and the old 4,000-char slice
    // silently dropped the rest of the reply).
    const chunks = splitSpeechChunks(cleanForSpeech(text), 1200);
    let remaining = chunks.length;
    if (!remaining) { setSpeechState('idle'); return; }
    // FIX5-CHAT-VOICE: Chrome pauses long utterances (~15 s) unless
    // resumed; and one chunk erroring can strand the queued rest
    // with no end/error ever firing — state stuck 'speaking',
    // Interrupt and the barge mic on forever. Watchdog resumes;
    // a real error cancels the rest and settles plainly.
    const watchdog = setInterval(() => {
      if (token !== speechToken) { clearInterval(watchdog); return; }
      if (window.speechSynthesis.paused) window.speechSynthesis.resume();
    }, 5000);
    let settled = false;
    const settle = (failed) => {
      if (settled) return;
      settled = true;
      clearInterval(watchdog);
      if (token !== speechToken) return;
      if (failed) {
        window.speechSynthesis.cancel();
        showToast({ type: 'error', title: 'Reading aloud stopped',
          message: 'The browser speech engine failed partway through.' });
      }
      setSpeechState('idle');
    };
    try {
      for (const chunk of chunks) {
        const utter = new SpeechSynthesisUtterance(chunk);
        utter.rate = rate;
        utter.onend = () => {
          remaining -= 1;
          if (remaining <= 0) settle(false);
        };
        utter.onerror = (e) => {
          if (e.error === 'interrupted' || e.error === 'canceled') {
            remaining -= 1;
            if (remaining <= 0) settle(false);
          } else settle(true);
        };
        window.speechSynthesis.speak(utter);
      }
    } catch {
      // FIX9-CHAT: speak()/utterance construction throwing
      // mid-queue left queued utterances speaking and the resume
      // watchdog running after the state went idle.
      if (token === speechToken) {
        try { window.speechSynthesis.cancel(); } catch { /* noop */ }
      }
      settle(true);
    }
  } catch {
    if (token === speechToken) setSpeechState('idle');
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
    // Wake the chunk loop so it sees the new token and exits.
    currentAudioResolve?.();
    currentAudioResolve = null;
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
let browserStopWanted = false; // P51B2-A: user stop vs browser auto-end
let dictCancelled = false; // Escape during transcription: insert nothing, send nothing
let dictStarting = false; // FIX2-CHAT: getUserMedia in flight (state still idle)
let dictStartToken = 0;
let dictToken = 0; // FIX3-CHAT: transcription generation
const MAX_RECORD_SECONDS = 300; // FIX5-CHAT-VOICE
let transcribingPlaceholder = '';
let transcribingInput = null; // Refine A: its placeholder owner

export function getDictState() { return dictState; }

/** P47-VOICE: dictate one utterance to a callback instead of a
 * field (voice approval yes/no). Same mic/STT path as dictation. */
export function dictateOnce(callback) {
  // FIX6-CHAT: tapped again while THIS one-shot recording runs, the
  // tap finishes it (the approval card says 'tap again when you
  // have finished') — discarding and re-listening meant voice
  // approval could never finish from its own button.
  if (dictState === 'recording' && dictCallback) {
    dictCallback = callback;
    stopRecording(false);
    return true;
  }
  if (dictState === 'transcribing' || dictStarting) {
    showToast({ type: 'info', title: 'Still transcribing',
      message: 'Wait a moment, then tap Answer by voice again.' });
    return false;
  }
  // FIX5-CHAT-VOICE: tapped while dictating into the composer, the
  // old code stopped THAT recording and delivered it there — the
  // callback (approval yes/no) never heard anything. Discard the
  // current take and listen fresh for the callback.
  if (dictState === 'recording') stopRecording(true);
  if (dictState !== 'idle') return false;
  lastBlob = null; // fresh listen intent, not a retry
  dictCallback = callback;
  dictTarget = null;
  void toggleRecording();
  return true;
}

/** P16-REF2: dictate into the field you are in (inside Sangam only —
 * a web app has no system-wide hotkey, and the UI says so).
 * P47-VOICE: password/secret fields and data-no-dictation opt-outs
 * are never dictated into. */
export function dictateIntoFocused() {
  // FIX6-CHAT: pressed while already recording, the hotkey stops
  // that take and delivers to its original field — retargeting
  // first landed the words in whatever field had focus now.
  if (dictState !== 'idle' || dictStarting) {
    void toggleRecording();
    return;
  }
  const el = document.activeElement;
  const ok = el && !el.disabled && !el.readOnly
    && !el.closest?.('[data-no-dictation]')
    && (el.tagName === 'TEXTAREA' || el.isContentEditable
      || (el.tagName === 'INPUT'
        && ['text', 'search', 'email', 'url', 'tel', ''].includes(el.type || '')));
  dictTarget = ok ? el : document.getElementById('messageInput');
  dictCallback = null;
  lastBlob = null; // fresh listen intent, not a retry
  toggleRecording();
}

function insertDictated(el, text) {
  if (!el || !text) return false;
  if (el.isContentEditable) {
    el.focus();
    // P51B5-A: this lane glued dictated words onto the word
    // before the caret ("hello"+"world") and put a space before
    // dictated punctuation — the value-field lane already
    // spaces/hugs correctly. Mirror it from the caret's own
    // preceding text when the selection is inside the field.
    let before = el.textContent || '';
    let after = '';
    const sel = window.getSelection?.();
    if (sel?.anchorNode && el.contains(sel.anchorNode)
        && sel.anchorNode.nodeType === Node.TEXT_NODE) {
      before = sel.anchorNode.textContent.slice(0, sel.anchorOffset);
      after = sel.anchorNode.textContent.slice(sel.anchorOffset);
    }
    // P51B6-A: dictating inside "(…)" gained "( hello".
    // P51B7-B: "@/-/_/#" hug too ("user@ gmail"), and this lane
    // glued onto the word after the caret ("braveworld").
    const lead = before && !/[\s(\[{“‘"'@\-_#/$₹£€*`~^=+<>|\\]$/.test(before)
      && !/^[.,!?;:।%)\]}”’]/.test(text) ? ' ' : '';
    const trail = after && !/^[\s.,!?;:।%)\]}@\-_/”’"'*`]/.test(after)
      && !/[@\-_#/(\[{“‘"'$₹£€*`~^=+<>|\\]$/.test(text) ? ' ' : '';
    if (!document.execCommand('insertText', false, lead + text + trail)) {
      const base = el.textContent || '';
      el.textContent = (base + lead + text).trim();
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
    // P51B4-A: dictated punctuation hugs the word before it.
    // P51B6-A: "( hello )" — opening marks hug the dictated
    // words, and closing marks after the caret hug them too.
    // P51B7-B: "@/-/_/#" hug the dictated words both sides.
    const lead = before && !/[\s(\[{“‘"'@\-_#/$₹£€*`~^=+<>|\\]$/.test(before)
      && !/^[.,!?;:।%)\]}”’]/.test(text) ? ' ' : '';
    const trail = after && !/^[\s.,!?;:।%)\]}@\-_/”’"'*`]/.test(after)
      && !/[@\-_#/(\[{“‘"'$₹£€*`~^=+<>|\\]$/.test(text) ? ' ' : '';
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
  if (!clean) {
    // P51B2-A: silence used to vanish silently — and a waiting
    // one-shot callback (voice approval) was stranded for the
    // next dictation to inherit. Say so plainly, settle clean.
    dictCallback = null;
    dictTarget = null;
    showToast({ type: 'info', title: "Didn't hear anything",
      message: 'Nothing was written or sent. Tap the microphone and speak again.' });
    return;
  }
  if (dictCallback) {
    const cb = dictCallback;
    dictCallback = null;
    dictTarget = null;
    if (clean) cb(clean);
    return;
  }
  const input = document.getElementById('messageInput');
  // FIX5-CHAT-VOICE: a target field that vanished mid-dictation
  // keeps the words in the composer but never auto-sends them.
  const targetWasConnected = !dictTarget || dictTarget.isConnected;
  const target = (dictTarget && dictTarget.isConnected) ? dictTarget : input;
  dictTarget = null;
  if (target && clean && insertDictated(target, clean)) {
    // FIX2-CHAT: auto-send only for the composer itself — dictating
    // into another field must not fire the chat Send button and
    // send whatever draft happened to be sitting there.
    // P51-B (owner): dictation is a voice note, not a live call —
    // the English prompt lands in the box for the user to see and
    // edit before Send. Only an active voice SESSION auto-sends.
    if (target === input && targetWasConnected
        && window.__sangamVoiceSession) {
      document.querySelector('[data-chat-field="sendBtn"], #sendBtn')?.click();
    }
  }
}


// P51B109-C: the composer dictation caption. Interim words used
// to show only inside a voice conversation (session.js), so a
// plain mic dictation showed a timer and a red dot and nothing
// being heard until stop. A voice session keeps its own caption
// bar; never show both.
function setDictCaption(text) {
  const el = document.getElementById('dictCaption');
  if (!el) return;
  const show = !!text && !window.__sangamVoiceSession;
  el.hidden = !show;
  el.textContent = show ? text : '';
  if (show) el.scrollTop = el.scrollHeight;
}

// RK-C: the old title promised a clean English prompt on every
// lane; browser voice typing cannot translate (only a local
// speech engine does), so the title now promises only what
// every lane keeps — editable words, never auto-sent.
const MIC_TITLE = 'Dictate — speak Hindi, Hinglish or English; words land editable, never auto-sent. Click to start/stop, or hold to talk.';

/** RK-C: browser voice typing hears Hinglish but cannot
 * translate it — the words landed as heard while the mic
 * promised English, with no word said. Name it plainly, like
 * the server lane's translation_note, and point at the lane
 * that does translate. Two or more Hinglish function words
 * (or any Devanagari) is the signal, so an English sentence
 * with one borrowed word stays quiet. */
function noteBrowserWordsAsHeard(text) {
  if (!text || dictCallback) return;
  const hits = (String(text).toLowerCase().match(
    /\b(mujhe|mera|meri|mere|hai|hain|tha|thi|kal|aaj|abhi|baje|chahiye|karo|karna|karke|mein|nahi|nahin|kya|kaise|kyun|kahan|batao|banao|likho|samjhao|dhanyavaad|shukriya|accha|theek|bahut)\b/g)
    || []).length;
  if (!/[ऀ-ॿ]/.test(text) && hits < 2) return;
  showToast({ type: 'info', title: 'Words shown as heard',
    message: 'Browser voice typing cannot translate Hindi/Hinglish to English, so your words are in the box as heard — edit them before sending. A local speech engine (Voice settings) translates as you speak.' });
}

function setDictState(s) {
  dictState = s;
  // P51B85-B: chat's send guard reads this (same window-flag
  // pattern as __sangamServerStt) so Send/Enter while dictating
  // into the composer stops and keeps the words instead of
  // sending the draft without them. Callback/other-field
  // dictation is not the composer's and never blocks its Send.
  window.__sangamDictState = s;
  // Refine A: every composer (main + workspace tabs) has a mic;
  // the target decides whose Send waits and where words land.
  window.__sangamDictTarget = dictTarget;
  window.__sangamDictComposer = !dictCallback && (!dictTarget
    || dictTarget.id === 'messageInput'
    || dictTarget.dataset?.chatField === 'messageInput');
  document.dispatchEvent(new CustomEvent('sangam:dict-state', { detail: { state: s } }));
  // P51B5-A: the mic announced "Dictate message" while already
  // recording — a screen-reader user could not tell it was live
  // or that tapping again stops and keeps the words.
  for (const micBtn of document.querySelectorAll(
      '#micBtn, [data-chat-field="micBtn"]')) {
    micBtn.classList.toggle('recording', s === 'recording');
    micBtn.setAttribute('aria-pressed', String(s === 'recording'));
    micBtn.setAttribute('aria-label', s === 'recording'
      ? 'Stop dictation and keep the words'
      : s === 'transcribing' ? 'Transcribing your dictation'
        : 'Dictate message');
    // P51B113-C: the tooltip kept teaching "Dictate" while live.
    micBtn.title = s === 'recording' ? 'Stop dictation and keep the words'
      : s === 'transcribing' ? 'Transcribing your dictation' : MIC_TITLE;
    const icon = micBtn.querySelector('i');
    icon?.classList.toggle('fa-microphone', s !== 'recording');
    icon?.classList.toggle('fa-circle', s === 'recording');
  }
  // Timer/caption live in the main composer only; showing them
  // there during a workspace dictation named the wrong box.
  const mainDictation = !dictTarget
    || dictTarget === document.getElementById('messageInput');
  const timerEl = document.getElementById('dictTimer');
  if (timerEl) {
    timerEl.classList.toggle('hidden',
      s !== 'recording' || !mainDictation);
    // P51B109-C: a new take briefly showed the last take's time.
    if (s === 'recording') timerEl.textContent = '0s';
  }
  setDictCaption(!mainDictation ? '' : s === 'recording'
    ? 'Listening… speak now. Tap the microphone again to keep your words.'
    : s === 'transcribing' ? 'Writing your words…' : '');
}

/* P51B8-A: browser dictation tidy mirror. */
function cleanBrowserDictation(raw) {
  let s = String(raw || '').trim();
  if (!s) return s;
  s = s.replace(/(?<![A-Za-z]-)\b(?:um+|uh+|erm+)\b(?![-\s](?:huh|hmm)\b)[,\s]*/gi, '');
  s = s.replace(/\bhmm+\b(?![-\s]huh\b)[,\s]*/gi, '');
  // P51B9-A mirror: spoken quote/backtick pairs first.
  for (const [mark, o, c] of [['single quote', '‘', '’'],
      ['double quote', '“', '”'], ['back ?ticks?', '`', '`']]) {
    s = s.replace(new RegExp(`\\b${mark}\\s+(.+?)\\s+${mark}(?=\\s|$)`, 'gi'),
      (m, inner) => `${o}${inner}${c}`);
  }
  // P51B11-A mirror: fractions/quote-unquote.
  for (const [f, m] of [['one half','½'],['one quarter','¼'],['one fourth','¼'],['three quarters','¾'],['three fourths','¾'],['three fourth','¾'],['one third','⅓'],['two thirds','⅔'],['one fifth','⅕'],['two fifths','⅖'],['three fifths','⅗'],['four fifths','⅘'],['one sixth','⅙'],['five sixths','⅚'],['one seventh','⅐'],['one eighth','⅛'],['three eighths','⅜'],['five eighths','⅝'],['seven eighths','⅞'],['one ninth','⅑'],['one tenth','⅒'],['seven tenths','7/10'],['two third','⅔'],['two fifth','⅖'],['three fifth','⅗'],['four fifth','⅘']]) s = s.replace(new RegExp(`\\b${f}\\b`, 'gi'), m);
  s = s.replace(/\bhalf\s+(?=(?:plus|minus|equals|of)\b)/gi, '½ ').replace(/\b(plus|minus|equals)\s+half\b/gi, '$1 ½')
    .replace(/\bquote\s+(.+?)\s+unquote\b/gi, '“$1”')
    .replace(/\b(half|quarter)\s+(kilo|kg|litre|liter|gram|g)\b/gi, (m,f,u)=>`${f.toLowerCase()==='half'?'½':'¼'} ${u}`); // P51B15-A
  const hiN = { ek:1,do:2,teen:3,chaar:4,paanch:5,chhe:6,chhah:6,cheh:6,saat:7,aath:8,nau:9,das:10,dus:10,gyarah:11,barah:12,baarah:12,terah:13,chaudah:14,pandrah:15,solah:16,satrah:17,atharah:18,unnees:19,bees:20,tees:30,chalees:40,chaalis:40,pachaas:50,sau:100 }; 'ikkees:21,ikkis:21,baees:22,baais:22,teeis:23,teis:23,chaubees:24,chaubis:24,pachchees:25,pachis:25,chhabbees:26,chhabis:26,sattaees:27,sattais:27,atthaeis:28,atthais:28,untees:29,untis:29,ikattees:31,battees:32,taintees:33,chauntees:34,paintees:35,chhattees:36,saintees:37,adtees:38,untaalees:39,iktaalees:41,bayaalees:42,taintaalees:43,chavaalees:44,paintaalees:45,chhiyaalees:46,saintaalees:47,artaalees:48,unchaas:49,ikyaavan:51,ikkaavan:51,baavan:52,tirpan:53,chauvan:54,pachpan:55,chhappan:56,sattavan:57,atthavan:58,unsath:59,iksath:61,baasath:62,tirsath:63,chaunsath:64,painsath:65,chhiyaasath:66,sarsath:67,arsath:68,unhattar:69,sattar:70,ikhattar:71,bahattar:72,tihattar:73,chauhattar:74,pachhattar:75,chhihattar:76,sathattar:77,athhattar:78,unnaasi:79,assi:80,ikyaasi:81,bayaasi:82,tiraasi:83,chauraasi:84,pachaasi:85,chhiyaasi:86,sattaasi:87,athaasi:88,nawaasi:89,nabbe:90,navve:90,ikyaanve:91,baanve:92,tiraanve:93,chauraanve:94,pachaanve:95,chhiyaanve:96,sattaanve:97,athaanve:98,ninyaanve:99,paintis:35,chhattis:36,saintis:37,adtis:38,untalis:39,iktalis:41,bayalis:42,taintalis:43,chavalis:44,paintaalis:45,paintalis:45,chhiyalis:46,saintalis:47,artalis:48,gyaaraah:11,athaarah:18,unchaalees:39,bahaattar:72,tihaattar:73,athahattar:78,unaasi:79,atthaasi:88,navaasi:89,atthaanve:98,ninnyaanve:99,gyaarah:11,baraah:12,teraah:13,chaudaah:14,pandraah:15,solaah:16,satraah:17,unnis:19,ikatis:31,chautees:34,chaalees:40,paintalees:45,saintalees:47,adtaalees:48,sattaavan:57,atthaavan:58,chausath:64,sadsath:67,adsath:68,athattar:78,nauvaasi:89,gyaara:11,bara:12,tera:13,chauda:14,pandra:15,sola:16,satra:17,athaara:18,unees:19,teees:23,pachees:25,athaees:28,iktees:31,paitaalees:45,saitaalees:47,athaavan:58,naasi:89,giyarah:11,giyara:11,baara:12,teraa:13,chaudaa:14,pandraa:15,solaa:16,satraa:17,bais:22,ikattis:31,battis:32,taintis:33,chauntis:34'.split(',').forEach((e)=>{const [w,v]=e.split(':');hiN[w]=+v;}); // P51B17-A 21-99
  const enN = {}; 'zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty'.split(' ').forEach((w, i) => { enN[w] = i; });
  const hiRe = Object.keys(hiN).join('|'), enRe = Object.keys(enN).join('|');
  const hiOps = { jod:'+', ghata:'-', guna:'×', bhaag:'÷', upon:'/' };
  // P51B96-B mirror: join X sau beside a maths anchor so
  // "paanch sau ka dugna" never half-converts to Paanch 2x100.
  s = s.replace(new RegExp(`\\b(${hiRe})\\s+sau\\b(?=\\s+(?:ka\\s+(?:dugna|tiguna|chauguna|panchguna|paanchguna|chhahguna|saatguna|aathguna|nauguna|dasguna|aadha|tihai|chauthai|varg|ghan|vargmool|ghanmool|square|cube|factorial)\\b|ki\\s+(?:power|ghaat)\\b|factorial\\b|pratishat\\b|feesadi\\b|feesdi\\b|guna\\s+(?:zyada|kam)\\b|varg\\b|ghan\\b))`, 'gi'), (m,a)=>`${hiN[a.toLowerCase()]*100}`)
    .replace(new RegExp(`\\b(log|ln|vargmool|ghanmool)\\s+(${hiRe})\\s+sau\\b`, 'gi'), (m,f,a)=>`${f.toLowerCase()} ${hiN[a.toLowerCase()]*100}`);
  s = s.replace(new RegExp(`\\b(${hiRe})\\s+(jod|ghata|guna|bhaag|upon)\\s+(${hiRe})\\b`, 'gi'), (m, a, o, b) => `${hiN[a.toLowerCase()]}${hiOps[o.toLowerCase()]}${hiN[b.toLowerCase()]}`)
    .replace(new RegExp(`\\b(${hiRe})\\s+barabar\\s+(${hiRe})\\b`, 'gi'), (m, a, b) => `${hiN[a.toLowerCase()]} = ${hiN[b.toLowerCase()]}`)
    .replace(new RegExp(`\\b(${hiRe})\\s+(?=(?:plus|minus|equals|barabar)\\b)`, 'gi'), (m, a) => `${hiN[a.toLowerCase()]} `)
    .replace(new RegExp(`\\b(plus|minus|equals)\\s+(${hiRe})\\b`, 'gi'), (m, o, a) => `${o} ${hiN[a.toLowerCase()]}`)
    .replace(/\bbarabar\s+(?=\d)/gi, '= ')
    .replace(new RegExp(`\\bbarabar\\s+(${hiRe})\\b`, 'gi'), (m, a) => `= ${hiN[a.toLowerCase()]}`)
    .replace(new RegExp(`\\b(${enRe})\\s+upon\\s+(${enRe})\\b`, 'gi'), (m, a, b) => `${enN[a.toLowerCase()]}/${enN[b.toLowerCase()]}`)
    .replace(/(?<=\d)\s+upon\s+(?=\d)/gi, '/')
    .replace(new RegExp(`\\b(${enRe})\\s+by\\s+(${enRe})\\b(?=\\s+(?:plus|minus|equals)\\b)`, 'gi'), (m, a, b) => `${enN[a.toLowerCase()]}/${enN[b.toLowerCase()]}`)
    .replace(/(?<=\d)\s+by\s+(?=\d+\s+(?:plus|minus|equals|pi)\b)/gi, '/')
    .replace(new RegExp(`\\b(plus|minus|equals)\\s+(${enRe})\\s+by\\s+(${enRe})\\b`, 'gi'), (m, o, a, b) => `${o} ${enN[a.toLowerCase()]}/${enN[b.toLowerCase()]}`);
  s = s.replace(new RegExp(`\\b(${hiRe})\\s+(?:bata|baten)\\s+(${hiRe})\\b(?=\\s+(?:hissa|part)\\b)`, 'gi'), (m,a,b)=>`${hiN[a.toLowerCase()]}/${hiN[b.toLowerCase()]}`).replace(new RegExp(`\\b(${hiRe})\\s+(?:bata|baten)\\s+(${hiRe})\\b`, 'gi'), (m,a,b)=>b.toLowerCase()==='do'?m:`${hiN[a.toLowerCase()]}/${hiN[b.toLowerCase()]}`); // P51B16-A bata
  s = s.replace(new RegExp(`\\b(${hiRe})\\s+(?:ratio|anupaat|is to)\\s+(${hiRe})\\b`, 'gi'), (m,a,b)=>`${hiN[a.toLowerCase()]}:${hiN[b.toLowerCase()]}`); // P51B17-A Hindi ratio
  s = s.replace(new RegExp(`\\b(?:(${hiRe})\\s+ka\\s+)?(square|cube)\\s+root(?:\\s+(?:of\\s+)?(${hiRe})\\b)?`, 'gi'), (m,a,w,b)=>(a||b)?`${w.toLowerCase()==='square'?'√':'∛'}${hiN[(a||b).toLowerCase()]}`:m).replace(new RegExp(`\\b(log|ln)\\s+(${hiRe})\\b`, 'gi'), (m,f,n)=>`${f.toLowerCase()} ${hiN[n.toLowerCase()]}`).replace(new RegExp(`\\b(${hiRe})\\s+ki\\s+power\\s+(${hiRe})\\b|\\be\\s+ki\\s+power\\s+(${hiRe})\\b`, 'gi'), (m,a,b,c)=>a?`${hiN[a.toLowerCase()]}^${hiN[b.toLowerCase()]}`:`e^${hiN[c.toLowerCase()]}`).replace(new RegExp(`\\b(${hiRe})\\s+(varg|ghan)\\b(?!\\s+(?:metres?|meters?|centimetres?|centimeters?|kilometres?|kilometers?|feet|foot)\\b)`, 'gi'), (m,n,w)=>`${hiN[n.toLowerCase()]}${w.toLowerCase()==='varg'?'²':'³'}`).replace(new RegExp(`\\b(${hiRe})\\s+ka\\s+(dugna|tiguna|chauguna|aadha|tihai|chauthai)\\b`, 'gi'), (m,n,w)=>['dugna','tiguna','chauguna'].includes(w.toLowerCase())?`${{dugna:2,tiguna:3,chauguna:4}[w.toLowerCase()]}×${hiN[n.toLowerCase()]}`:`${hiN[n.toLowerCase()]}/${{aadha:2,tihai:3,chauthai:4}[w.toLowerCase()]}`); // P51B21-A root/log/power/varg/dugna
  s = s.replace(new RegExp(`\\b(vargmool|ghanmool)\\s+(${hiRe})\\b`, 'gi'), (m,w,n)=>`${w.toLowerCase()==='vargmool'?'√':'∛'}${hiN[n.toLowerCase()]}`).replace(new RegExp(`\\b(antilog|sin|cos|tan|cot|sec|cosec)\\s+(${hiRe})\\b`, 'gi'), (m,f,n)=>`${f.toLowerCase()} ${hiN[n.toLowerCase()]}`).replace(new RegExp(`\\b(${hiRe})\\s+ki\\s+(?:power|ghaat)\\s+minus\\s+(${hiRe}|\\d+)\\b|\\b(${hiRe})\\s+ki\\s+ghaat\\s+(${hiRe})\\b|\\be\\s+ki\\s+ghaat\\s+(${hiRe})\\b`, 'gi'), (m,a,b,c,d,e)=>a?`${hiN[a.toLowerCase()]}^-${hiN[b.toLowerCase()]??b}`:c?`${hiN[c.toLowerCase()]}^${hiN[d.toLowerCase()]}`:`e^${hiN[e.toLowerCase()]}`).replace(new RegExp(`\\b(${hiRe})\\s+ka\\s+(panchguna|paanchguna|chhahguna|saatguna|aathguna|nauguna|dasguna)\\b`, 'gi'), (m,n,w)=>`${{panchguna:5,paanchguna:5,chhahguna:6,saatguna:7,aathguna:8,nauguna:9,dasguna:10}[w.toLowerCase()]}×${hiN[n.toLowerCase()]}`).replace(new RegExp(`\\b(${hiRe})\\s+ka\\s+factorial\\b|\\bfactorial\\s+(${hiRe})\\b`, 'gi'), (m,a,b)=>`${hiN[(a||b).toLowerCase()]}!`); // P51B22-A vargmool/trig/ghaat/guna/factorial
  s = s.replace(new RegExp(`\\b(${hiRe})\\s+ka\\s+(square|cube|varg|ghan)\\b`, 'gi'), (m,a,w)=>`${hiN[a.toLowerCase()]}${['square','varg'].includes(w.toLowerCase())?'²':'³'}`).replace(new RegExp(`\\b(${hiRe})\\s+ka\\s+(vargmool|ghanmool)\\b`, 'gi'), (m,a,w)=>`${w.toLowerCase()==='vargmool'?'√':'∛'}${hiN[a.toLowerCase()]}`).replace(new RegExp(`\\b(${hiRe})\\s+(?:pratishat|feesadi|feesdi|per cent)\\b`, 'gi'), (m,a)=>`${hiN[a.toLowerCase()]}%`).replace(new RegExp(`\\b(${enRe})\\s+per cent\\b`, 'gi'), (m,a)=>`${enN[a.toLowerCase()]}%`).replace(/(?<=\d\s)per cent\b/gi, '%').replace(new RegExp(`\\b(${hiRe})\\s+factorial\\b`, 'gi'), (m,a)=>`${hiN[a.toLowerCase()]}!`).replace(new RegExp(`\\b(${hiRe})\\s+guna\\s+(zyada|kam)\\b`, 'gi'), (m,a,w)=>`${hiN[a.toLowerCase()]}× ${w.toLowerCase()}`); // P51B18-A ka square/factorial
  for (let p = ''; p !== s;) { p = s; s = s.replace(/(?<=\d)\s+is to\s+(?=\d)/gi, ':'); }
  s = s.replace(new RegExp(`\\b(${enRe})\\s+is to\\s+(${enRe})\\b`, 'gi'), (m, a, b) => `${enN[a.toLowerCase()]}:${enN[b.toLowerCase()]}`);
  const mins = { "o clock":0, "o'clock":0, five:5, ten:10, fifteen:15, twenty:20, 'twenty five':25, thirty:30, 'thirty five':35, forty:40, 'forty five':45, fifty:50, 'fifty five':55 };
  const hrRe = 'one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve';
  const minRe = Object.keys(mins).sort((a, b) => b.length - a.length).join('|');
  s = s.replace(new RegExp(`\\b(${hrRe})\\s+(${minRe})\\s+(am|pm)\\b`, 'gi'), (m, h, mi, ap) => `${enN[h.toLowerCase()]}:${String(mins[mi.toLowerCase()]).padStart(2, '0')} ${ap.toLowerCase()}`)
    .replace(new RegExp(`\\b(${hrRe})\\s+(am|pm)\\b`, 'gi'), (m, h, ap) => `${enN[h.toLowerCase()]} ${ap.toLowerCase()}`)
    .replace(new RegExp(`\\b(${hrRe}|\\d{1,2})\\s+o'? ?clock\\b`, 'gi'), (m, h) => `${enN[h.toLowerCase()] ?? h}:00`)
    .replace(/\b(\d{1,2})\s+(\d{2})\s+(am|pm)\b/gi, (m, h, mi, ap) => (+h <= 12 && +mi < 60 ? `${+h}:${mi} ${ap.toLowerCase()}` : m))
    .replace(/(?<=\d\s)(?:km|kilometers?|kilometres?) per hour\b/gi, 'km/h').replace(/(?<=\d\s)kmph\b/gi, 'km/h')
    .replace(/(?<=\d\s)(?:m|meters?|metres?) per second (?:square|squared)\b/gi, 'm/s²')
    .replace(/(?<=\d\s)(?:m|meters?|metres?) per second\b/gi, 'm/s').replace(/(?<=\d\s)cm per second\b/gi, 'cm/s');
  const grk = { alpha:'α', beta:'β', gamma:'γ', delta:'δ', theta:'θ', lambda:'λ', mu:'μ', omega:'ω', pi:'π', phi:'φ', sigma:'σ' };
  const grkRe = Object.keys(grk).join('|');
  s = s.replace(new RegExp(`\\b(sin|cos|tan|cot|sec|cosec)\\s+(${grkRe})\\b`, 'gi'), (m, f, g) => `${f.toLowerCase()} ${grk[g.toLowerCase()]}`)
    .replace(new RegExp(`\\b(${grkRe})\\s+(?=(?:plus|minus|equals|equal to|greater than|less than|squared|cubed|square|cube)\\b)`, 'gi'), (m, g) => `${grk[g.toLowerCase()]} `)
    .replace(new RegExp(`\\b(plus|minus|equals)\\s+(${grkRe})\\b`, 'gi'), (m, o, g) => `${o} ${grk[g.toLowerCase()]}`)
    .replace(/\bpi\s+(?=[A-Za-z]\s+(?:squared|square|cubed|cube)\b)/gi, 'π ')
    .replace(/(?<![A-Za-z])([A-Za-z])\s+(square|cube)\b(?=\s+(?:plus|minus|equals|batao|samjhao)\b)/gi, (m, l, w) => l + (w.toLowerCase() === 'square' ? '²' : '³'))
    .replace(/(?<![A-Za-z])([B-Zb-z])\s+(square|cube)\b(?=\s*$|[.,?])/gi, (m, l, w) => l + (w.toLowerCase() === 'square' ? '²' : '³'))
    .replace(/(?<=\d)\s+(square|cube)\b(?=\s+(?:plus|minus|equals|batao|samjhao)\b|\s*$)/gi, (m, w) => (w.toLowerCase() === 'square' ? '²' : '³'))
    .replace(/\bcapital\s+(?:letter\s+)?([a-z])\b/gi, (m, l) => l.toUpperCase())
    .replace(/\bsmall\s+(?:letter\s+)?([A-Za-z])\b/gi, (m, l) => l.toLowerCase())
    .replace(/^(?:dash dash|double dash)\s+(?=[a-z][\w-]*)/i, '--');
  const rx = (p, f = 'gi') => new RegExp(p, f);
  const hiH = {}; 'ek do teen chaar paanch chhe saat aath nau das gyarah barah'.split(' ').forEach((w,i)=>{hiH[w]=i+1;}); hiH.chhah=6; hiH.cheh=6; hiH.baarah=12; // P51B18-A // P51B15-A
  const hiHRe = Object.keys(hiH).join('|');
  s = s.replace(/\b(dhai|dedh)\s+baje\b/gi, (m, w) => `${w.toLowerCase() === 'dhai' ? '2:30' : '1:30'} baje`)
    .replace(rx(`\\b(?:saadhe|saade|sadhe|sade)\\s+(${hiHRe})\\s+baje\\b`), (m, h) => `${hiH[h.toLowerCase()]}:30 baje`)
    .replace(rx(`\\b(?:sava|sawa|savaa)\\s+(${hiHRe})\\s+baje\\b`), (m, h) => `${hiH[h.toLowerCase()]}:15 baje`)
    .replace(rx(`\\bpaune\\s+(${hiHRe})\\s+baje\\b`), (m, h) => `${(hiH[h.toLowerCase()] - 2 + 12) % 12 + 1}:45 baje`)
    .replace(rx(`\\b(${hiHRe})\\s+baj(?:kar|\\s+ke)\\s+(${hiRe}|\\d{1,2})\\s+minutes?\\b`), (m,h,mi)=>{const v=hiN[mi.toLowerCase()]??+mi;return v<60?`${hiH[h.toLowerCase()]}:${String(v).padStart(2,'0')}`:m;}) // P51B17-A bajkar
    .replace(rx(`\\b(${hiHRe})\\s+baje\\b`), (m, h) => `${hiH[h.toLowerCase()]}:00 baje`); // P51B14-A plain hour
  const devH = { 'पाँच':5 }; 'एक दो तीन चार पांच छह सात आठ नौ दस ग्यारह बारह'.split(' ').forEach((w,i)=>{devH[w]=i+1;});
  const devRe = Object.keys(devH).join('|');
  s = s.replace(/(ढाई|डेढ़)\s+बजे/g, (m, w) => `${w === 'ढाई' ? '2:30' : '1:30'} बजे`)
    .replace(rx(`साढ़े\\s+(${devRe})\\s+बजे`, 'g'), (m, h) => `${devH[h]}:30 बजे`)
    .replace(rx(`सवा\\s+(${devRe})\\s+बजे`, 'g'), (m, h) => `${devH[h]}:15 बजे`)
    .replace(rx(`पौने\\s+(${devRe})\\s+बजे`, 'g'), (m, h) => `${(devH[h] - 2 + 12) % 12 + 1}:45 बजे`)
    .replace(rx(`(${devRe})\\s+बजे`, 'g'), (m, h) => `${devH[h]}:00 बजे`)
    .replace(rx(`\\bhalf past\\s+(${hrRe}|\\d{1,2})\\b`), (m, h) => `${enN[h.toLowerCase()] ?? h}:30`)
    .replace(rx(`\\bquarter past\\s+(${hrRe}|\\d{1,2})\\b`), (m, h) => `${enN[h.toLowerCase()] ?? h}:15`)
    .replace(rx(`\\bquarter to\\s+(${hrRe}|\\d{1,2})\\b`), (m, h) => `${((enN[h.toLowerCase()] ?? +h) - 2 + 12) % 12 + 1}:45`);
  const clockM = { five:5, ten:10, fifteen:15, twenty:20, 'twenty five':25 };
  const clockMRe = Object.keys(clockM).sort((a, b) => b.length - a.length).join('|');
  s = s.replace(rx(`\\b(${clockMRe}|\\d{1,2})\\s+minutes? past\\s+(${hrRe}|\\d{1,2})\\b`), (m, mi, h) => `${enN[h.toLowerCase()] ?? h}:${String(clockM[mi.toLowerCase()] ?? +mi).padStart(2, '0')}`)
    .replace(rx(`\\b(${clockMRe}|\\d{1,2})\\s+minutes? to\\s+(${hrRe}|\\d{1,2})\\b`), (m, mi, h) => `${((enN[h.toLowerCase()] ?? +h) - 2 + 12) % 12 + 1}:${String(60 - (clockM[mi.toLowerCase()] ?? +mi)).padStart(2, '0')}`);
  const qU = '(kilo|gram|litre|liter|ghanta|ghante|minutes?)'; // P51B14-A quantity/chem/pi
  const qF = { aadha:'½', aadhi:'½', aadhe:'½', adha:'½', adhi:'½', paav:'¼', pauna:'¾', dedh:'1½', dhai:'2½' }; // P51B24-A adha // P51B15-A
  s = s.replace(/\b(aadha|aadhi|adha|adhi|paav)\s+percent\b/gi, (m,f)=>f.toLowerCase()==='paav'?'¼%':'½%') // P51B17-A
    .replace(rx(`\\b(${Object.keys(qF).join('|')})\\s+${qU}\\b`), (m, f, u) => `${qF[f.toLowerCase()]} ${u}`)
    .replace(rx(`\\b(?:sava|sawa|savaa)\\s+${qU}\\b`), '1¼ $1')
    .replace(rx(`\\b(?:sava|sawa|savaa)\\s+(${hiRe})\\s+${qU}\\b`), (m, n, u) => `${hiN[n.toLowerCase()]}¼ ${u}`)
    .replace(rx(`\\b(?:saadhe|saade|sadhe|sade)\\s+(${hiRe})\\s+${qU}\\b`), (m, n, u) => `${hiN[n.toLowerCase()]}½ ${u}`) // P51B23-A saadhe/sawa quantity
    .replace(rx(`\\bpaune\\s+(${hiRe})\\s+${qU}\\b`), (m, n, u) => `${hiN[n.toLowerCase()] - 1}¾ ${u}`)
    .replace(/\b(aadha|adha|paav|paune|sava|sawa|dedh|dhai)\s+sau\b/gi, (m, f) => ({ aadha:50, adha:50, paav:25, paune:75, sava:125, sawa:125, dedh:150, dhai:250 })[f.toLowerCase()])
    .replace(rx(`\\b(?:saadhe|saade|sadhe|sade)\\s+(${hiRe})\\s+sau\\b`), (m,n)=>`${hiN[n.toLowerCase()]*100+50}`) // P51B24-A saadhe sau
    .replace(rx(`\\b(?:sava|sawa|savaa)\\s+(${hiRe})\\s+sau\\b`), (m,n)=>`${hiN[n.toLowerCase()]*100+25}`)
    .replace(rx(`\\bpaune\\s+(${hiRe})\\s+sau\\b`), (m,n)=>`${hiN[n.toLowerCase()]*100-25}`)
    .replace(rx(`\\bpaune\\s+${qU}\\b`), '¾ $1')
    // P51B78-A: bare enumerated respellings deleted. Probed:
    // 212/213 bare forms diverged from backend, which keeps
    // bare words verbatim (only fraction+scale converts) --
    // e.g. JS turned the real word in "kharaab hai" (bad)
    // into the scale "Kharab", "karod rupaye" into "Crore
    // rupaye", "paadma hai" into "Padma hai". Fraction
    // forms of every deleted variant go through the general
    // skeleton rule below (widened for crora/shankhkhhaa).
    // Absorbed markers: P51B26-A paune kilo/hazaar/lakh
    // P51B27-A crore/arab P51B28-A kharab P51B31-A padma
    // P51B32-A shankh P51B33-A mahaashankh P51B34-A split
    // P51B35-A karod/karor P51B36-A P51B37-A P51B38-A P51B39-A P51B40-A P51B41-A P51B42-A P51B43-A P51B44-A P51B45-A P51B46-A P51B47-A P51B48-A P51B49-A P51B50-A P51B51-A P51B52-A P51B53-A P51B54-A P51B55-A P51B56-A P51B57-A P51B58-A P51B59-A P51B60-A P51B61-A P51B62-A P51B63-A P51B64-A P51B65-A P51B66-A P51B67-A P51B68-A P51B69-A P51B70-A P51B71-A P51B72-A P51B73-A P51B74-A P51B75-A
    .replace(/\b((?:aadha|adha|paav|paune|sava|sawa|dedh|dhai)\s+|(?:saadhe|saade|sadhe|sade|sava|sawa|savaa|paune)\s+\w+\s+)(m+a+h+a+\s?s+h+a+n+(?:k+h+)+a*|h+[ae]+[jz]+a+r+a*|l+a+(?:kh)+a*|l+a+k+h+a*|k+a+r+o+[rd]+a*|c+r+o+r+[ae]*|a+r+a+b+a*|k+h+a+r+a+b+a*|n+e+l+a*|p+a+d+m+a+|s+h+a+n+(?:k+h+)+a*)\b/gi,(m,p,w)=>{let s=w.toLowerCase();return p+(s[0]=='m'?'mahaashankh':s[0]=='h'?'hazaar':s[0]=='l'?'lakh':/^k+h/.test(s)?'kharab':s[0]=='k'||s[0]=='c'?'crore':s[0]=='a'?'arab':s[0]=='n'?'neel':s[0]=='p'?'padma':'shankh')}) // P51B76-A P51B77-A P51B78-A maha/multi-doubled, fraction ctx is the guard (absorbs P51B38-A P51B39-A P51B40-A P51B42-A P51B43-A fraction forms; bare kept)
    .replace(/\b(aadha|adha|paav|paune|sava|sawa|dedh|dhai)\s+(hazaar|lakh|crore|arab|kharab|neel|padma|shankh|mahaashankh)\b/gi, (m,f,w)=>`${Math.round({aadha:.5,adha:.5,paav:.25,paune:.75,sava:1.25,sawa:1.25,dedh:1.5,dhai:2.5}[f.toLowerCase()]*({hazaar:1000,lakh:100000,crore:10000000,arab:1000000000,kharab:100000000000,neel:10000000000000,padma:1000000000000000,shankh:100000000000000000,mahaashankh:10000000000000000000}[w.toLowerCase()]))}`)
    .replace(rx(`\\b(?:saadhe|saade|sadhe|sade)\\s+(${hiRe})\\s+(hazaar|lakh|crore|arab|kharab|neel|padma|shankh|mahaashankh)\\b`), (m,n,w)=>`${Math.round((hiN[n.toLowerCase()]+.5)*({hazaar:1000,lakh:100000,crore:10000000,arab:1000000000,kharab:100000000000,neel:10000000000000,padma:1000000000000000,shankh:100000000000000000,mahaashankh:10000000000000000000}[w.toLowerCase()]))}`)
    .replace(rx(`\\b(?:sava|sawa|savaa)\\s+(${hiRe})\\s+(hazaar|lakh|crore|arab|kharab|neel|padma|shankh|mahaashankh)\\b`), (m,n,w)=>`${Math.round((hiN[n.toLowerCase()]+.25)*({hazaar:1000,lakh:100000,crore:10000000,arab:1000000000,kharab:100000000000,neel:10000000000000,padma:1000000000000000,shankh:100000000000000000,mahaashankh:10000000000000000000}[w.toLowerCase()]))}`)
    .replace(rx(`\\bpaune\\s+(${hiRe})\\s+(hazaar|lakh|crore|arab|kharab|neel|padma|shankh|mahaashankh)\\b`), (m,n,w)=>`${Math.round((hiN[n.toLowerCase()]-.25)*({hazaar:1000,lakh:100000,crore:10000000,arab:1000000000,kharab:100000000000,neel:10000000000000,padma:1000000000000000,shankh:100000000000000000,mahaashankh:10000000000000000000}[w.toLowerCase()]))}`)
    .replace(/\b(ek|do|teen|chaar|paanch|chhe|chhah|saat|aath|nau)\s+sau\s+(?=(?:kilo|gram|litre|liter|minutes?|seconds?|ghanta|ghante|metres?|meters?|kilometres?|kilometers?|percent)\b)/gi, (m,n)=>`${hiN[n.toLowerCase()]*100} `) // P51B18-A do sau
    .replace(/\b(aadha|aadhi|chauthai|paav)\s+hissa\b/gi, (m,f)=>`${{aadha:'½',aadhi:'½',chauthai:'¼',paav:'¼'}[f.toLowerCase()]} hissa`).replace(/\b(ek|do)\s+tihaai\b/gi, (m,n)=>n.toLowerCase()==='ek'?'⅓':'⅔') // P51B18-A hissa
    .replace(/(आधा|पाव|सवा|डेढ़|ढाई)\s+(किलो|ग्राम|लीटर|घंटा|घंटे)/g, (m, f, u) => `${({ 'आधा':'½', 'पाव':'¼', 'सवा':'1¼', 'डेढ़':'1½', 'ढाई':'2½' })[f]} ${u}`)
    .replace(/(आधा|पाव|सवा|डेढ़|ढाई)\s+सौ/g, (m, f) => ({ 'आधा':50, 'पाव':25, 'सवा':125, 'डेढ़':150, 'ढाई':250 })[f])
    .replace(/\b(h2o|co2|h2so4|hcl|naoh|nacl|c6h12o6|fe2o3|ch4|nh3|caco3)\b/gi, (m) => ({ h2o:'H₂O', co2:'CO₂', h2so4:'H₂SO₄', hcl:'HCl', naoh:'NaOH', nacl:'NaCl', c6h12o6:'C₆H₁₂O₆', fe2o3:'Fe₂O₃', ch4:'CH₄', nh3:'NH₃', caco3:'CaCO₃' })[m.toLowerCase()])
    .replace(/\bh two o\b/gi, 'H₂O').replace(/\bco two\b/gi, 'CO₂').replace(/\bo two gas\b/gi, 'O₂ gas').replace(/\bh c l\b/gi, 'HCl')
    .replace(rx(`\\b(${enRe})\\s+pi\\s+([A-Za-z])(?![A-Za-z])`), (m, n, l) => `${enN[n.toLowerCase()] ?? n}π${l}`)
    .replace(/\bpi\s+(?:into|times)\s+([A-Za-z])(?![A-Za-z])/gi, 'π × $1')
    .replace(/\bpi\s+([A-Za-z])(?![A-Za-z])(?=\s+(?:batao|samjhao|hai|equals|plus|minus)\b|$)/gi, 'π$1');
  const unitTens = {}; 'twenty thirty forty fifty sixty seventy eighty ninety'.split(' ').forEach((w,i)=>{unitTens[w]=(i+2)*10;});
  const spelledN = { ...enN, ...unitTens };
  const unitTensRe = Object.keys(unitTens).join('|'), spelledRe = Object.keys(spelledN).join('|');
  for (const [pat, mark] of 'metres? per hour=m/h;meters? per hour=m/h;kilometres? per second=km/s;kilometers? per second=km/s;centimetres? per second=cm/s;centimeters? per second=cm/s;millimetres? per second=mm/s;millimeters? per second=mm/s;miles? per minute=mi/min;yards? per second=yd/s;degrees? per minute=°/min;radians? per minute=rad/min;revolutions? per second=rps;litres? per second=L/s;liters? per second=L/s;millilitres? per minute=ml/min;milliliters? per minute=ml/min;cubic metres? per minute=m³/min;cubic meters? per minute=m³/min;square millimetres?=mm²;square millimeters?=mm²;square inch(?:es)?=in²;cubic millimetres?=mm³;cubic millimeters?=mm³;cubic yards?=yd³;cubic miles?=mi³;newtons? per metre=N/m;newtons? per meter=N/m;joules? per metre=J/m;joules? per meter=J/m;watts? per metre=W/m;watts? per meter=W/m;ohms? per metre=Ω/m;ohms? per meter=Ω/m;kilograms? per metre=kg/m;kilograms? per meter=kg/m;grams? per litre=g/L;grams? per liter=g/L;milligrams? per litre=mg/L;milligrams? per liter=mg/L;moles? per litre=mol/L;moles? per liter=mol/L;candelas? per metre=cd/m;candelas? per meter=cd/m;lumens? per watt=lm/W;decibels? per metre=dB/m;decibels? per meter=dB/m;ohm metres?=Ω·m;ohm meters?=Ω·m;volts? per metres?=V/m;volts? per meters?=V/m;amperes? per metres?=A/m;amperes? per meters?=A/m;candelas? per square metres?=cd/m²;candelas? per square meters?=cd/m²;becquerels? per kilograms?=Bq/kg;joules? per kilograms?=J/kg;watts? per square metres?=W/m²;watts? per square meters?=W/m²;newton metres?=N·m;newton meters?=N·m;pascal seconds?=Pa·s;kilograms? per cubic metres?=kg/m³;kilograms? per cubic meters?=kg/m³;feet per second=ft/s;foot per second=ft/s;miles? per hour=mph;revolutions? per minute=rpm;newtons? per square metres?=N/m²;newtons? per square meters?=N/m²;joules? per second=J/s;metres? per minute=m/min;meters? per minute=m/min;kilometres? per minute=km/min;kilometers? per minute=km/min;feet per minute=ft/min;foot per minute=ft/min;inches per second=in/s;inch per second=in/s;degrees? per second=°/s;radians? per second=rad/s;litres? per minute=L/min;liters? per minute=L/min;gallons? per minute=gal/min;cubic metres? per second=m³/s;cubic meters? per second=m³/s;square miles?=mi²;square yards?=yd²;cubic inches=in³;cubic inch=in³;cubic (?:feet|foot)=ft³;km per hour=km/h;kilomet(?:er|re)s? per hour=km/h;met(?:er|re)s? per second=m/s;m per second=m/s;cm per second=cm/s;square kilomet(?:er|re)s?=km²;square centimet(?:er|re)s?=cm²;square met(?:er|re)s?=m²;cubic centimet(?:er|re)s?=cm³;cubic met(?:er|re)s?=m³;kilograms?=kg;milligrams?=mg;grams?=g;kilomet(?:er|re)s?=km;centimet(?:er|re)s?=cm;millimet(?:er|re)s?=mm;met(?:er|re)s?=m;millilit(?:er|re)s?=ml;lit(?:er|re)s?=L;kilos?=kg;feet|foot=ft;inches|inch=in;kilowatt hours?=kWh;watt hours?=Wh;ampere hours?=Ah;volt amperes?=VA;kilowatts?=kW;watts?=W;volts?=V;amperes?=A;hertz=Hz;newtons?=N;joules?=J;calories=cal;tonnes?=tonne;tons?=tonne;quintals?=quintal;acres?=acre;hectares?=ha;milliseconds?=ms;microseconds?=µs;nanoseconds?=ns;kilobytes?=KB;megabytes?=MB;gigabytes?=GB;terabytes?=TB;pixels?=px;pascals?=Pa;ohms?=Ω;kelvins?=K;candelas?=cd;moles?=mol;lux=lux;centilit(?:er|re)s?=cl;decilit(?:er|re)s?=dl;nanomet(?:er|re)s?=nm;micromet(?:er|re)s?=µm;angstroms?=Å;milliamperes?=mA;microfarads?=µF;henry|henries=H;teslas?=T;webers?=Wb;kilojoules?=kJ;megawatts?=MW;gigawatts?=GW;horsepower=hp;lumens?=lm;decibels?=dB;kilohertz=kHz;megahertz=MHz;gigahertz=GHz;megapixels?=MP;yards?=yard;miles?=mile;pounds?=pound;ounces?=ounce;square (?:feet|foot)=ft²;picomet(?:er|re)s?=pm;femtomet(?:er|re)s?=fm;kilopascals?=kPa;megapascals?=MPa;celsius=°C;fahrenheit=°F;radians?=rad;steradians?=sr;becquerels?=Bq;grays?=Gy;sieverts?=Sv;katals?=kat;siemens=S;farads?=F;micrograms?=µg;kilolit(?:er|re)s?=kL;gallons?=gallon;pints?=pint;carats?=carat;tolas?=tola;mashas?=masha;rattis?=ratti;gaz=gaz;kos=kos;bighas?=bigha;parsecs?=pc;light years?=ly;astronomical units?=au;nautical miles?=nmi;knots?=kn;mach=Mach;nepers?=Np;bytes?=byte;bits?=bit;dpi=DPI;ppi=PPI;kilocalories=kcal;kilocalorie=kcal;electron volts?=eV;atmospheres?=atm;torr=Torr;mmhg=mmHg;psi=psi;btu=BTU;fluid ounces?=fl oz;tablespoons?=tbsp;teaspoons?=tsp;cups?=cup;leagues?=league;furlongs?=furlong;chains?=chain;rods?=rod;varas?=vara;yojans?=yojan;seers?=seer;maunds?=maund;stones?=stone;fathoms?=fathom;cubits?=cubit;spans?=span;microns?=µm;megalit(?:er|re)s?=ML;microlit(?:er|re)s?=µL;megajoules?=MJ;kilovolts?=kV;millivolts?=mV;microamperes?=µA;kiloohms?=kΩ;megaohms?=MΩ;terahertz=THz;millibars?=mbar;hectopascals?=hPa;gauss=G;darjans?=dozen;dozens?=dozen;gross=gross;rpm=rpm;rps=rps;bps=bps;kbps=kbps;mbps=Mbps;gbps=Gbps;decimet(?:er|re)s?=dm;hectomet(?:er|re)s?=hm;decamet(?:er|re)s?=dam;megamet(?:er|re)s?=Mm;gigamet(?:er|re)s?=Gm;hectolit(?:er|re)s?=hL;decalit(?:er|re)s?=daL;centigrams?=cg;decigrams?=dg;hectograms?=hg;decagrams?=dag;megagrams?=Mg;gigagrams?=Gg;kilonewtons?=kN;millinewtons?=mN;gigapascals?=GPa;bars?=bar;millijoules?=mJ;gigajoules?=GJ;terajoules?=TJ;milliwatts?=mW;terawatts?=TW;millihertzs?=mHz;gigavolts?=GV;microvolts?=µV;nanoamperes?=nA;picoamperes?=pA;kiloamperes?=kA;milliohms?=mΩ;microohms?=µΩ;gigaohms?=GΩ;millifarads?=mF;picofarads?=pF;nanofarads?=nF;millihenrys?=mH;microhenrys?=µH;milliteslas?=mT;microteslas?=µT;kilolumens?=klm;kiloluxs?=klx;millimoles?=mmol;micromoles?=µmol;nanomoles?=nmol;millikelvins?=mK;microkelvins?=µK;pairs?=pair;jodis?=jodi;scores?=score;reams?=ream;quarts?=quart;bushels?=bushel;barrels?=barrel;grains?=grain;kg=kg;km=km;cm=cm;mm=mm;ml=ml;mg=mg;g=g'.split(';').map((x)=>x.split('='))) {
    s = s.replace(rx(`(?<=\\d\\s)(?:${pat})\\b`), mark)
      .replace(rx(`\\b(?:(one|two|three|four|five|six|seven|eight|nine)\\s+)?hundred\\s+(?:${pat})\\b`), (m,n)=>`${100*(enN[(n||'one').toLowerCase()]||1)} ${mark}`) // P51B15-A
      .replace(rx(`\\b(${unitTensRe})\\s+(one|two|three|four|five|six|seven|eight|nine)\\s+(?:${pat})\\b`), (m, t, o) => `${unitTens[t.toLowerCase()] + enN[o.toLowerCase()]} ${mark}`)
      .replace(rx(`\\b(${spelledRe})\\s+(?:${pat})\\b`), (m, n) => `${spelledN[n.toLowerCase()]} ${mark}`);
  }
  s = s.replace(rx(`\\b(${hiRe})\\s+(kilo|gram|litre|liter)\\b(?!\\s+per\\s+(?:minute|second|litre|liter)\\b)`), (m, n, u) => `${hiN[n.toLowerCase()]} ${{ kilo:'kg', gram:'g' }[u.toLowerCase()] || 'L'}`); // P51B14-A
  // P51B15-A mirror: Hindi unit/percent + durations stayed words.
  s = s.replace(rx(`\\b(${hiRe})\\s+(ohm metre|ohm meter|volt per metre|volt per meter|ampere per metre|ampere per meter|candela per square metre|candela per square meter|becquerel per kilogram|joule per kilogram|watt per square metre|watt per square meter|newton metre|newton meter|pascal second|kilogram per cubic metre|kilogram per cubic meter|metre per second|meter per second|feet per second|foot per second|mile per hour|revolution per minute|newton per square metre|newton per square meter|joule per second|metre per minute|meter per minute|kilometre per minute|kilometer per minute|feet per minute|foot per minute|inch per second|degree per second|radian per second|litre per minute|liter per minute|gallon per minute|cubic metre per second|cubic meter per second|square mile|square yard|cubic inch|cubic foot|cubic feet|metre per hour|meter per hour|kilometre per second|kilometer per second|centimetre per second|centimeter per second|millimetre per second|millimeter per second|mile per minute|yard per second|degree per minute|radian per minute|revolution per second|litre per second|liter per second|millilitre per minute|milliliter per minute|cubic metre per minute|cubic meter per minute|square millimetre|square millimeter|square inch|cubic millimetre|cubic millimeter|cubic yard|cubic mile|newton per metre|newton per meter|joule per metre|joule per meter|watt per metre|watt per meter|ohm per metre|ohm per meter|kilogram per metre|kilogram per meter|gram per litre|gram per liter|milligram per litre|milligram per liter|mole per litre|mole per liter|candela per metre|candela per meter|lumen per watt|decibel per metre|decibel per meter)\\b`), (m,n,u)=>`${hiN[n.toLowerCase()]} ${{'ohm metre':'Ω·m','ohm meter':'Ω·m','volt per metre':'V/m','volt per meter':'V/m','ampere per metre':'A/m','ampere per meter':'A/m','candela per square metre':'cd/m²','candela per square meter':'cd/m²','becquerel per kilogram':'Bq/kg','joule per kilogram':'J/kg','watt per square metre':'W/m²','watt per square meter':'W/m²','newton metre':'N·m','newton meter':'N·m','pascal second':'Pa·s','kilogram per cubic metre':'kg/m³','kilogram per cubic meter':'kg/m³','metre per second':'m/s','meter per second':'m/s','feet per second':'ft/s','foot per second':'ft/s','mile per hour':'mph','revolution per minute':'rpm','newton per square metre':'N/m²','newton per square meter':'N/m²','joule per second':'J/s','metre per minute':'m/min','meter per minute':'m/min','kilometre per minute':'km/min','kilometer per minute':'km/min','feet per minute':'ft/min','foot per minute':'ft/min','inch per second':'in/s','degree per second':'°/s','radian per second':'rad/s','litre per minute':'L/min','liter per minute':'L/min','gallon per minute':'gal/min','cubic metre per second':'m³/s','cubic meter per second':'m³/s','square mile':'mi²','square yard':'yd²','cubic inch':'in³','cubic foot':'ft³','cubic feet':'ft³','metre per hour':'m/h','meter per hour':'m/h','kilometre per second':'km/s','kilometer per second':'km/s','centimetre per second':'cm/s','centimeter per second':'cm/s','millimetre per second':'mm/s','millimeter per second':'mm/s','mile per minute':'mi/min','yard per second':'yd/s','degree per minute':'°/min','radian per minute':'rad/min','revolution per second':'rps','litre per second':'L/s','liter per second':'L/s','millilitre per minute':'ml/min','milliliter per minute':'ml/min','cubic metre per minute':'m³/min','cubic meter per minute':'m³/min','square millimetre':'mm²','square millimeter':'mm²','square inch':'in²','cubic millimetre':'mm³','cubic millimeter':'mm³','cubic yard':'yd³','cubic mile':'mi³','newton per metre':'N/m','newton per meter':'N/m','joule per metre':'J/m','joule per meter':'J/m','watt per metre':'W/m','watt per meter':'W/m','ohm per metre':'Ω/m','ohm per meter':'Ω/m','kilogram per metre':'kg/m','kilogram per meter':'kg/m','gram per litre':'g/L','gram per liter':'g/L','milligram per litre':'mg/L','milligram per liter':'mg/L','mole per litre':'mol/L','mole per liter':'mol/L','candela per metre':'cd/m','candela per meter':'cd/m','lumen per watt':'lm/W','decibel per metre':'dB/m','decibel per meter':'dB/m'}[u.toLowerCase()]}`) // P51B20-A P51B21-A per-compounds
    .replace(rx(`\\b(${hiRe})\\s+(kilowatt|watt|ampere|volt)\\s+(hour|ampere)\\b`), (m,n,a,b)=>`${hiN[n.toLowerCase()]} ${{'kilowatt hour':'kWh','watt hour':'Wh','ampere hour':'Ah','volt ampere':'VA'}[`${a.toLowerCase()} ${b.toLowerCase()}`]||m}`) // P51B19-A compound units
    .replace(rx(`\\b(${hiRe})\\s+degrees?\\s+(celsius|fahrenheit)\\b`), (m,n,u)=>`${hiN[n.toLowerCase()]}°${u.toLowerCase()==='celsius'?'C':'F'}`) // P51B17-A
    .replace(rx(`\\b(${hiRe})\\s+(square|cubic|varg|ghan)\\s+(kilomet(?:er|re)s?|met(?:er|re)s?|centimet(?:er|re)s?|feet|foot)\\b`), (m,n,w,u)=>`${hiN[n.toLowerCase()]} ${{k:'km',m:'m',c:'cm',f:'ft'}[u[0].toLowerCase()]}${['square','varg'].includes(w.toLowerCase())?'²':'³'}`).replace(rx(`\\b(${hiRe})\\s+degrees?\\b`), (m,n)=>`${hiN[n.toLowerCase()]}°`) // P51B16-A
    .replace(rx(`\\b(${hiRe})\\s+(?:kilomet(?:er|re)s?|km)\\s+per\\s+hour\\b`), (m,n)=>`${hiN[n.toLowerCase()]} km/h`)
    .replace(rx(`\\b(${hiRe})\\s+(kilomet(?:er|re)s?|met(?:er|re)s?|centimet(?:er|re)s?|millimet(?:er|re)s?|milligrams?|feet|foot|inches|inch|tonnes?|tons?|quintals?|volts?|amperes?|kilowatts?|watts?|hertz|newtons?|joules?|calories|calorie|acres?|hectares?|milliseconds?|microseconds?|nanoseconds?|kilobytes?|megabytes?|gigabytes?|terabytes?|pixels?|pascals?|ohms?|kelvins?|candelas?|moles?|lux|millilit(?:er|re)s?|centilit(?:er|re)s?|decilit(?:er|re)s?|nanomet(?:er|re)s?|micromet(?:er|re)s?|angstroms?|milliamperes?|microfarads?|henry|teslas?|webers?|kilojoules?|megawatts?|gigawatts?|horsepower|lumens?|decibels?|kilohertz|megahertz|gigahertz|megapixels?|yards?|miles?|pounds?|ounces?|picomet(?:er|re)s?|femtomet(?:er|re)s?|kilopascals?|megapascals?|celsius|fahrenheit|radians?|steradians?|becquerels?|grays?|sieverts?|katals?|siemens|farads?|micrograms?|kilolit(?:er|re)s?|gallons?|pints?|carats?|tolas?|mashas?|rattis?|gaz|kos|bighas?|parsecs?|light years?|astronomical units?|nautical miles?|knots?|mach|nepers?|bytes?|bits?|dpi|ppi|kilocalories|kilocalorie|electron volts?|atmospheres?|torr|mmhg|psi|btu|fluid ounces?|tablespoons?|teaspoons?|cups?|leagues?|furlongs?|chains?|rods?|varas?|yojans?|seers?|maunds?|stones?|fathoms?|cubits?|spans?|microns?|megalitres?|megaliters?|microlitres?|microliters?|megajoules?|kilovolts?|millivolts?|microamperes?|kiloohms?|megaohms?|terahertz|millibars?|hectopascals?|gauss|darjans?|dozens?|gross|rpm|rps|bps|kbps|mbps|gbps|decimet(?:er|re)s?|hectomet(?:er|re)s?|decamet(?:er|re)s?|megamet(?:er|re)s?|gigamet(?:er|re)s?|hectolit(?:er|re)s?|decalit(?:er|re)s?|centigrams?|decigrams?|hectograms?|decagrams?|megagrams?|gigagrams?|kilonewtons?|millinewtons?|gigapascals?|bars?|millijoules?|gigajoules?|terajoules?|milliwatts?|terawatts?|millihertzs?|gigavolts?|microvolts?|nanoamperes?|picoamperes?|kiloamperes?|milliohms?|microohms?|gigaohms?|millifarads?|picofarads?|nanofarads?|millihenrys?|microhenrys?|milliteslas?|microteslas?|kilolumens?|kiloluxs?|millimoles?|micromoles?|nanomoles?|millikelvins?|microkelvins?|pairs?|jodis?|scores?|reams?|quarts?|bushels?|barrels?|grains?|kilograms?)\\b`), (m,n,u)=>`${hiN[n.toLowerCase()]} ${{kilometer:'km',kilometre:'km',meter:'m',metre:'m',centimeter:'cm',centimetre:'cm',millimeter:'mm',millimetre:'mm',milligram:'mg',feet:'ft',foot:'ft',inch:'in',tonne:'tonne',ton:'tonne',quintal:'quintal',volt:'V',ampere:'A',kilowatt:'kW',watt:'W',hertz:'Hz',newton:'N',joule:'J',calorie:'cal',calories:'cal',acre:'acre',hectare:'ha',millisecond:'ms',microsecond:'µs',nanosecond:'ns',kilobyte:'KB',megabyte:'MB',gigabyte:'GB',terabyte:'TB',pixel:'px',pascal:'Pa',ohm:'Ω',kelvin:'K',candela:'cd',mole:'mol',lux:'lux',millilitre:'ml',milliliter:'ml',centilitre:'cl',decilitre:'dl',nanometre:'nm',nanometer:'nm',micrometre:'µm',micrometer:'µm',angstrom:'Å',milliampere:'mA',microfarad:'µF',henry:'H',tesla:'T',weber:'Wb',kilojoule:'kJ',megawatt:'MW',gigawatt:'GW',horsepower:'hp',lumen:'lm',decibel:'dB',kilohertz:'kHz',megahertz:'MHz',gigahertz:'GHz',megapixel:'MP',yard:'yard',mile:'mile',pound:'pound',ounce:'ounce',picometre:'pm',picometer:'pm',femtometre:'fm',femtometer:'fm',kilopascal:'kPa',megapascal:'MPa',celsius:'°C',celsiu:'°C',fahrenheit:'°F',radian:'rad',steradian:'sr',becquerel:'Bq',gray:'Gy',sievert:'Sv',katal:'kat',siemen:'S',farad:'F',microgram:'µg',kilolitre:'kL',kiloliter:'kL',gallon:'gallon',pint:'pint',carat:'carat',tola:'tola',masha:'masha',ratti:'ratti',gaz:'gaz',kos:'kos',ko:'kos',bigha:'bigha',parsec:'pc','light year':'ly','astronomical unit':'au','nautical mile':'nmi',knot:'kn',mach:'Mach',neper:'Np',byte:'byte',bit:'bit',dpi:'DPI',ppi:'PPI',kilocalorie:'kcal','electron volt':'eV',atmosphere:'atm',torr:'Torr',mmhg:'mmHg',psi:'psi',btu:'BTU','fluid ounce':'fl oz',tablespoon:'tbsp',teaspoon:'tsp',cup:'cup',league:'league',furlong:'furlong',chain:'chain',rod:'rod',vara:'vara',yojan:'yojan',seer:'seer',maund:'maund',stone:'stone',fathom:'fathom',cubit:'cubit',span:'span',micron:'µm',megalitre:'ML',megaliter:'ML',microlitre:'µL',microliter:'µL',megajoule:'MJ',kilovolt:'kV',millivolt:'mV',microampere:'µA',kiloohm:'kΩ',megaohm:'MΩ',terahertz:'THz',millibar:'mbar',hectopascal:'hPa',gauss:'G',darjan:'dozen',dozen:'dozen',gross:'gross',rpm:'rpm',rp:'rps',bp:'bps',kbp:'kbps',mbp:'Mbps',gbp:'Gbps',gros:'gross',gaus:'G',decimetre:'dm',decimeter:'dm',hectometre:'hm',hectometer:'hm',decametre:'dam',decameter:'dam',megametre:'Mm',megameter:'Mm',gigametre:'Gm',gigameter:'Gm',hectolitre:'hL',hectoliter:'hL',decalitre:'daL',decaliter:'daL',centigram:'cg',decigram:'dg',hectogram:'hg',decagram:'dag',megagram:'Mg',gigagram:'Gg',kilonewton:'kN',millinewton:'mN',gigapascal:'GPa',bar:'bar',millijoule:'mJ',gigajoule:'GJ',terajoule:'TJ',milliwatt:'mW',terawatt:'TW',millihertz:'mHz',gigavolt:'GV',microvolt:'µV',nanoampere:'nA',picoampere:'pA',kiloampere:'kA',milliohm:'mΩ',microohm:'µΩ',gigaohm:'GΩ',millifarad:'mF',picofarad:'pF',nanofarad:'nF',millihenry:'mH',microhenry:'µH',millitesla:'mT',microtesla:'µT',kilolumen:'klm',kilolux:'klx',millimole:'mmol',micromole:'µmol',nanomole:'nmol',millikelvin:'mK',microkelvin:'µK',pair:'pair',jodi:'jodi',score:'score',ream:'ream',quart:'quart',bushel:'bushel',barrel:'barrel',grain:'grain',kilogram:'kg'}[u.toLowerCase().replace(/s$/,'')]||'cal'}`) // P51B17-A units
    .replace(rx(`\\b(${hiRe})\\s+percent\\b`), (m,n)=>`${hiN[n.toLowerCase()]}%`)
    .replace(rx(`\\b(${hiRe})\\s+(minutes?|seconds?|ghanta|ghante)\\b`), (m,n,u)=>`${hiN[n.toLowerCase()]} ${u}`)
    .replace(rx(`\\b(${hiRe})\\s+(din|hafta|hafte|mahina|mahine|saal)(?=\\s+(?:mein|me|baad|pehle|lagega|laga|lagte|hai|hoga|se)\\b|\\s*$|[.,!?])`), (m,n,u)=>`${hiN[n.toLowerCase()]} ${u}`)
    .replace(rx(`\\b(${unitTensRe})\\s+(one|two|three|four|five|six|seven|eight|nine)\\s+(minutes?|seconds?|hours?|days?|weeks?|months?|years?)\\b`), (m,t,o,u)=>`${unitTens[t.toLowerCase()]+enN[o.toLowerCase()]} ${u}`)
    .replace(rx(`\\b(${spelledRe})\\s+(minutes?|seconds?|hours?)\\b`), (m,n,u)=>`${spelledN[n.toLowerCase()]} ${u}`)
    .replace(rx(`\\b(${Object.keys(spelledN).filter((w)=>w!=='one').join('|')})\\s+(days?|weeks?|months?|years?)\\b`), (m,n,u)=>`${spelledN[n.toLowerCase()]} ${u}`);
  const ordN = {}; 'first,second,third,fourth,fifth,sixth,seventh,eighth,ninth,tenth,eleventh,twelfth,thirteenth,fourteenth,fifteenth,sixteenth,seventeenth,eighteenth,nineteenth,twentieth,twenty first,twenty second,twenty third,twenty fourth,twenty fifth,twenty sixth,twenty seventh,twenty eighth,twenty ninth,thirtieth,thirty first'.split(',').forEach((w,i)=>{ordN[w]=i+1;});
  const ordRe = Object.keys(ordN).sort((a, b) => b.length - a.length).join('|');
  const monthRe = 'january|february|march|april|may|june|july|august|september|october|november|december';
  s = s.replace(rx(`\\b(${ordRe})\\s+(${monthRe})\\b`), (m, o, mo) => `${ordN[o.toLowerCase()]} ${mo[0].toUpperCase()}${mo.slice(1).toLowerCase()}`)
    .replace(rx(`\\b(${monthRe})\\s+(${ordRe})\\b`), (m, mo, o) => `${mo[0].toUpperCase()}${mo.slice(1).toLowerCase()} ${ordN[o.toLowerCase()]}`)
    .replace(rx(`\\b(${hiRe})\\s+(${monthRe})\\b`), (m,n,mo)=>`${hiN[n.toLowerCase()]} ${mo[0].toUpperCase()}${mo.slice(1).toLowerCase()}`) // P51B15-A
    .replace(rx(`\\b(${monthRe})\\s+(${hiRe})\\b`), (m,mo,n)=>hiN[n.toLowerCase()]<=31?`${mo[0].toUpperCase()}${mo.slice(1).toLowerCase()} ${hiN[n.toLowerCase()]}`:m) // P51B17-A month+Hindi
    .replace(rx(`\\bclass\\s+(${ordRe})\\b`), (m, o) => `class ${ordN[o.toLowerCase()]}`)
    .replace(rx(`\\b(${ordRe})\\s+class\\b`), (m, o) => `class ${ordN[o.toLowerCase()]}`)
    .replace(rx(`\\b(${ordRe})\\s+board\\b`), (m, o) => `${ordN[o.toLowerCase()]}th board`)
    .replace(rx(`\\b(twenty|thirty)\\s+(one|two|three|four|five|six|seven|eight|nine)\\s+(january|february|march|april|june|july|august|september|october|november|december)\\b`), (m,t,o,mo)=>unitTens[t.toLowerCase()]+enN[o.toLowerCase()]<=31?`${unitTens[t.toLowerCase()]+enN[o.toLowerCase()]} ${mo[0].toUpperCase()}${mo.slice(1).toLowerCase()}`:m) // P51B16-A cardinal dates, may excluded
    .replace(rx(`\\b(january|february|march|april|june|july|august|september|october|november|december)\\s+(twenty|thirty)\\s+(one|two|three|four|five|six|seven|eight|nine)\\b`), (m,mo,t,o)=>unitTens[t.toLowerCase()]+enN[o.toLowerCase()]<=31?`${mo[0].toUpperCase()}${mo.slice(1).toLowerCase()} ${unitTens[t.toLowerCase()]+enN[o.toLowerCase()]}`:m)
    .replace(rx(`(?<!twenty )(?<!thirty )\\b(${spelledRe})\\s+(january|february|march|april|june|july|august|september|october|november|december)\\b`), (m,n,mo)=>spelledN[n.toLowerCase()]>=1&&spelledN[n.toLowerCase()]<=31?`${spelledN[n.toLowerCase()]} ${mo[0].toUpperCase()}${mo.slice(1).toLowerCase()}`:m)
    .replace(rx(`\\b(january|february|march|april|june|july|august|september|october|november|december)\\s+(${spelledRe})\\b(?!\\s+(?:one|two|three|four|five|six|seven|eight|nine)\\b)`), (m,mo,n)=>spelledN[n.toLowerCase()]>=1&&spelledN[n.toLowerCase()]<=31?`${mo[0].toUpperCase()}${mo.slice(1).toLowerCase()} ${spelledN[n.toLowerCase()]}`:m)
    .replace(rx(`\\b(chapter|page number|question number|roll number|seat number|room number|bus number|train number|gate number|page|question|part|section|topic|step|rule|example|figure|table|diagram|class|unit|lesson|exercise|volume|formula|standard|grade|level|stage|phase|platform|floor|rank|house number|row|seat|berth|coach|division|book|graph|experiment|ward|flight number|flat number|plot number|shop number|module|answer|problem|counter|window|chair|batch|group|team|article|version|model|type|category|position|berth number|coach number|platform number|ward number|bed number|table number|line number|lecture|session|semester|trimester|quarter|terminal|paragraph|appendix|annexure|schedule|clause|regulation|amendment|act|counter number|token number|queue number|ticket number|pnr number|section number|column|aisle|room|building|block|tower|option|edition|issue|chart|theorem|lemma|proposition|definition|law|subsection|proviso|explanation|illustration|row number|column number|window number|chapter number|verse number|flat|plot|bed|cabin|cubicle|desk|bench|shelf|rack|drawer|locker|verse|shloka|mantra|sutra|doha|chaupai|pauri|adhyaya|parva|skandha|kanda|sarga|track|bay|floor number|cubicle number|desk number|shelf number|rack number|drawer number|locker number|cabin number|bench number|shloka number|mantra number|track number|bay number|aisle number|sutra number|doha number|adhyaya number|kanda number|sarga number|parva number|skandha number|chaupai number|pauri number|gate|door|lift|hall|lab|classroom|office|shop|stall|kiosk|booth|line|scene|round|match|game|set|tip|case|method|stanza|couplet|hymn|psalm|gatha|house|sector number|sector)\\s+(${unitTensRe})\\s+(one|two|three|four|five|six|seven|eight|nine)\\b`), (m,sec,t,o)=>`${sec} ${unitTens[t.toLowerCase()]+enN[o.toLowerCase()]}`)
    .replace(rx(`\\b(chapter|page number|question number|roll number|seat number|room number|bus number|train number|gate number|page|question|part|section|topic|step|rule|example|figure|table|diagram|class|unit|lesson|exercise|volume|formula|standard|grade|level|stage|phase|platform|floor|rank|house number|row|seat|berth|coach|division|book|graph|experiment|ward|flight number|flat number|plot number|shop number|module|answer|problem|counter|window|chair|batch|group|team|article|version|model|type|category|position|berth number|coach number|platform number|ward number|bed number|table number|line number|lecture|session|semester|trimester|quarter|terminal|paragraph|appendix|annexure|schedule|clause|regulation|amendment|act|counter number|token number|queue number|ticket number|pnr number|section number|column|aisle|room|building|block|tower|option|edition|issue|chart|theorem|lemma|proposition|definition|law|subsection|proviso|explanation|illustration|row number|column number|window number|chapter number|verse number|flat|plot|bed|cabin|cubicle|desk|bench|shelf|rack|drawer|locker|verse|shloka|mantra|sutra|doha|chaupai|pauri|adhyaya|parva|skandha|kanda|sarga|track|bay|floor number|cubicle number|desk number|shelf number|rack number|drawer number|locker number|cabin number|bench number|shloka number|mantra number|track number|bay number|aisle number|sutra number|doha number|adhyaya number|kanda number|sarga number|parva number|skandha number|chaupai number|pauri number|gate|door|lift|hall|lab|classroom|office|shop|stall|kiosk|booth|line|scene|round|match|game|set|tip|case|method|stanza|couplet|hymn|psalm|gatha|house|sector number|sector)\\s+(${spelledRe})\\b`), (m, sec, n) => `${sec} ${spelledN[n.toLowerCase()]}`);
  s = s.replace(rx(`\\b(sin|cos|tan|cot|sec|cosec)\\s+(?:square|squared)\\s+(${grkRe}|[α-ω]|[A-Za-z])(?![A-Za-z])`), (m, f, g) => `${f.toLowerCase()}² ${grk[g.toLowerCase()] || g}`)
    .replace(/\blog base\s+(\d+|zero|one|two|three|four|five|six|seven|eight|nine|ten)\b/gi, (m, n) => `log${String(enN[n.toLowerCase()] ?? n).split('').map((d) => '₀₁₂₃₄₅₆₇₈₉'[+d]).join('')}`)
    .replace(/\bnatural log of\s+(?=[A-Za-z(])/gi, 'ln ')
    .replace(/\b(sin|cos|tan|cot|sec|cosec)\s+inverse\b/gi, (m,f)=>`${f.toLowerCase()}⁻¹`) // P51B17-A
    .replace(rx(`\\b(square|cube) root(?: of)?\\s+(${enRe})\\b`), (m, w, n) => `${w.toLowerCase() === 'square' ? '√' : '∛'}${enN[n.toLowerCase()]}`)
    .replace(rx(`\\broot\\s+(${enRe})\\b(?=\\s+(?:plus|minus|equals)\\b|$)`), (m, n) => `√${enN[n.toLowerCase()]}`)
    .replace(rx(`\\b(plus|minus|equals)\\s+root\\s+(${enRe})\\b`), (m, o, n) => `${o} √${enN[n.toLowerCase()]}`)
    .replace(rx(`\\b(${enRe})\\s+raise to(?: the)?(?: power)?\\s+(${enRe})\\b`), (m, a, b) => `${enN[a.toLowerCase()]} ^ ${enN[b.toLowerCase()]}`)
    .replace(/(?<![A-Za-z])([A-Za-z])\s+(union|intersection)\s+([A-Za-z])(?![A-Za-z])/gi, (m, a, o, b) => `${a} ${o.toLowerCase() === 'union' ? '∪' : '∩'} ${b}`)
    .replace(/(?<![A-Za-z])([A-Za-z])\s+(?:does not belong to|not belongs to)\s+(?:set\s+)?([A-Za-z])(?![A-Za-z])/gi, '$1 ∉ $2')
    .replace(/(?<![A-Za-z])([A-Za-z])\s+belongs to\s+(?:set\s+)?([A-Za-z])(?![A-Za-z])/gi, '$1 ∈ $2')
    .replace(/\b(for all|there exists)\s+([A-Za-z])(?![A-Za-z])/gi, (m,w,v)=>`${w.toLowerCase()==='for all'?'∀':'∃'}${v}`)
    .replace(/\b([A-Za-z]{1,3})\s+(parallel|perpendicular)(?:\s+to)?\s+([A-Za-z]{1,3})\b/gi, (m, a, o, b) => `${a} ${o.toLowerCase() === 'parallel' ? '∥' : '⊥'} ${b}`)
    .replace(rx(`\\b([A-Za-z])\\s+tends to\\s+(infinity|${enRe}|\\d+)\\b`), (m, v, n) => `${v} → ${n.toLowerCase() === 'infinity' ? '∞' : (enN[n.toLowerCase()] ?? n)}`)
    .replace(/\binfinity\s+(?=(?:plus|minus|equals)\b)/gi, '∞ ')
    .replace(/\b(plus|minus|equals)\s+infinity\b/gi, '$1 ∞')
    .replace(/\bd\s*([A-Za-z])\s+by\s+d\s*([A-Za-z])\b/gi, 'd$1/d$2')
    .replace(/\bintegral of\s+(?=[A-Za-z(])/gi, '∫ ');
  // P51B10-A mirror: spelled maths beside a maths word.
  const nums = {}; 'zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty'.split(' ').forEach((w, i) => { nums[w] = String(i); });
  Object.assign(nums, { thirty: '30', forty: '40', fifty: '50', sixty: '60', seventy: '70', eighty: '80', ninety: '90', hundred: '100' }); // P51B11-A
  const numRe = Object.keys(nums).join('|');
  const opRe = 'plus|minus|times|into|divided by|equals?|equal to|point|squared|cubed|factorial|percent|degrees?|to the power(?: of)?|power|sin|cos|tan|cosecant|cotangent|secant|cosec|sec|cot|log|ln|mod|modulo'; // P51B15-A // P51B11-A
  // P51B92-B mirror: thousand/lakh/crore compounds beside a maths word.
  const smallN = { ...enN, ...unitTens };
  const scaleN = { hundred: 100, thousand: 1000, lakh: 100000, crore: 10000000 };
  const wordRe = [...Object.keys(smallN), ...Object.keys(scaleN)].join('|');
  const scaleVal = (phrase) => {
    const words = phrase.toLowerCase().split(/\s+/).filter((w) => w !== 'and');
    if (!words.some((w) => ['thousand', 'lakh', 'crore'].includes(w))) return null;
    let total = 0, current = 0, lastBig = null;
    for (const w of words) {
      if (w in smallN) current += smallN[w];
      else if (w === 'hundred') current = (current || 1) * 100;
      else {
        if (lastBig !== null && scaleN[w] >= lastBig) return null;
        lastBig = scaleN[w]; total += (current || 1) * scaleN[w]; current = 0;
      }
    }
    return total + current;
  };
  s = s.replace(new RegExp(`\\b((?:${wordRe})(?:\\s+(?:and\\s+)?(?:${wordRe}))*)\\s+(?=(?:${opRe})\\b)`, 'gi'), (m, ph) => { const v = scaleVal(ph); return v === null ? m : `${v} `; });
  s = s.replace(new RegExp(`\\b(${opRe})\\s+((?:${wordRe})(?:\\s+(?:and\\s+)?(?:${wordRe}))*)\\b`, 'gi'), (m, op, ph) => { const v = scaleVal(ph); return v === null ? m : `${op} ${v}`; });
  s = s.replace(new RegExp(`\\bone hundred\\s+(?=(?:${opRe})\\b)`, 'gi'), '100 '); // P51B11-A
  // P51B91-B mirror: hundred compounds beside a maths word.
  const teenRe = 'ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen';
  const tailRe = `(?:\\s+(?:and\\s+)?(?:(${Object.keys(unitTens).join('|')})(?:\\s+(one|two|three|four|five|six|seven|eight|nine))?|(${teenRe})|(one|two|three|four|five|six|seven|eight|nine)))?`;
  const hundredVal = (g, i) => enN[g[i].toLowerCase()] * 100 + (g[i + 1] ? unitTens[g[i + 1].toLowerCase()] : 0) + (g[i + 2] ? enN[g[i + 2].toLowerCase()] : 0) + (g[i + 3] ? enN[g[i + 3].toLowerCase()] : 0) + (g[i + 4] ? enN[g[i + 4].toLowerCase()] : 0);
  s = s.replace(new RegExp(`\\b(one|two|three|four|five|six|seven|eight|nine)\\s+hundred${tailRe}\\s+(?=(?:${opRe})\\b)`, 'gi'), (...g) => `${hundredVal(g, 1)} `);
  s = s.replace(new RegExp(`\\b(${opRe})\\s+(one|two|three|four|five|six|seven|eight|nine)\\s+hundred${tailRe}\\b`, 'gi'), (...g) => `${g[1]} ${hundredVal(g, 2)}`);
  s = s.replace(new RegExp(`\\bone\\s+(${Object.keys(unitTens).join('|')})\\s+(one|two|three|four|five|six|seven|eight|nine)\\s+(?=(?:${opRe})\\b)`, 'gi'), (m, t, o) => `${100 + unitTens[t.toLowerCase()] + enN[o.toLowerCase()]} `);
  s = s.replace(new RegExp(`\\b(${Object.keys(unitTens).join('|')})\\s+(one|two|three|four|five|six|seven|eight|nine)\\s+(?=(?:${opRe})\\b)`, 'gi'), (m, t, o) => `${unitTens[t.toLowerCase()] + enN[o.toLowerCase()]} `)
    .replace(new RegExp(`\\b(${opRe})\\s+(${Object.keys(unitTens).join('|')})\\s+(one|two|three|four|five|six|seven|eight|nine)\\b`, 'gi'), (m, op, t, o) => `${op} ${unitTens[t.toLowerCase()] + enN[o.toLowerCase()]}`);
  s = s.replace(new RegExp(`\\b(${numRe})\\s+(?=(?:${opRe})\\b)`, 'gi'), (m, w) => `${nums[w.toLowerCase()]} `)
    .replace(new RegExp(`\\b(${opRe})\\s+(${numRe})\\b`, 'gi'), (m, o, w) => `${o} ${nums[w.toLowerCase()]}`)
    .replace(/(?<=\d)\s+point\s+(?=\d)/gi, '.');
  for (let prev = ''; prev !== s;) { prev = s; s = s.replace(new RegExp(`(?<=\\.\\d)\\s+(${numRe})\\b`, 'gi'), (m, w) => nums[w.toLowerCase()].length === 1 ? nums[w.toLowerCase()] : m); }
  s = s.replace(/(^|\b(?:plus|minus|equals|times)\s+)point\s+(\d)(?=\s+(?:plus|minus|equals|times)\b|$)/gi, '$10.$2'); // P51B11-A
  const spoken = [
    [/(?<=\w)\s+double colon\s+(?=\w)/gi, '::'], // P51B11-A first: colon rule ate it
    [/\bunderscore underscore\s+(\w+)\s+underscore underscore\b/gi, '__$1__'],
    [/(?<=[\w)])\s+to the power(?: of)? minus\s+(?=[\w(])/gi, ' ^ -'],
    [/\bnew paragraph\b/gi, '\n\n'], [/\b(?:new|next) line\b/gi, '\n'], // P51B17-A
    [/\bquestion mark\b/gi, '?'], [/\bexclamation (?:mark|point)\b/gi, '!'],
    [/\bfull stop\b/gi, '.'], [/(?<!first)(?<!second)(?<!third)(?<!fourth)(?<!fifth)(?<!sixth)(?<!seventh)(?<!eighth)(?<!class)(?<!school)(?<!free)(?<!last)(?<!next)(?<=\w)\s+period(?=\s|$)/gi, '.'], // P51B15-A
    [/(?<=\w)\s+comma(?=\s|$)/gi, ','],
    [/\bsemi[ -]?colon\b/gi, ';'], [/(?<=\w)\s+colon(?=\s|$)/gi, ':'],
    [/\bopen quote\b/gi, '“'], [/\bclose quote\b/gi, '”'],
    [/\bsquare bracket open\b/gi, '['], [/\bsquare bracket close\b/gi, ']'],
    [/\bcurly (?:bracket|brace) open\b/gi, '{'], [/\bcurly (?:bracket|brace) close\b/gi, '}'],
    [/\b(?:bracket|parenthesis|paren) open\b/gi, '('], [/\b(?:bracket|parenthesis|paren) close\b/gi, ')'],
    [/\bopen square bracket\b/gi, '['], [/\bclose square bracket\b/gi, ']'],
    [/\bopen curly (?:bracket|brace)\b/gi, '{'],
    [/\bclose curly (?:bracket|brace)\b/gi, '}'],
    [/\bopen (?:bracket|parenthesis|paren)\b/gi, '('],
    [/\bclose (?:bracket|parenthesis|paren)\b/gi, ')'],
    [/\bpurn viram\b/gi, '।'], [/\bprashna? (?:chinh|chihn)\b/gi, '?'],
    [/\balp viram\b/gi, ','], [/\bardh viram\b/gi, ';'], // P51B10-A
    [/\bvismay(?:adibodhak)? (?:chinh|chihn)\b/gi, '!'],
    [/\bhash ?tag\s+(?=\w)/gi, '#'],
    [/\bem dash\b/gi, ' — '], [/\ben dash\b/gi, '–'],
    [/(?<=\w)\s+(?:at the rate|at sign)\s+(?=\w)/gi, '@'],
    [/(?<=:)\s+slash\s+slash\s+(?=\w)/gi, '//'],
    [/(?<=[A-Za-z]:)\s+back ?slash\s+(?=\w)/gi, '\\'],
    [/(?<!dot)(?<=[A-Za-z0-9])\s+dot\s+(?=(?!dot\b)[A-Za-z0-9])/gi, '.'],
    [/(?<=\w)\s+underscore\s+(?=\w)/gi, '_'],
    [/(?<=\w)\s+hyphen\s+(?=\w)/gi, '-'],
    [/(?<=\w)\s+back ?slash\s+(?=\w)/gi, '\\'],
    [/(?<=\w)\s+(?:forward slash|slash)\s+(?=\w)/gi, '/'],
    [/\bhash sign\s+(?=\w)/gi, '#'],
    [/(?<=\d)\s+plus(?: sign)?\s+(?=\d)/gi, '+'],
    [/(?<=\d)\s+minus\s+(?=\d)/gi, '-'],
    [/(?<=\d)\s+percent(?: sign)?\b/gi, '%'],
    // P51B90-B mirror: plural/symbol sign forms.
    [/\bdollars? (?:sign|symbol)\s+(?=\d)/gi, '$'], [/\brupees? (?:sign|symbol)\s+(?=\d)/gi, '₹'],
    [/\beuros? (?:sign|symbol)\s+(?=\d)/gi, '€'], [/\bpounds? (?:sign|symbol)\s+(?=\d)/gi, '£'],
    [/(?<=\d)\s+(?:times|multiplied by)\s+(?=\d)/gi, '×'],
    [/(?<=\d)\s+divided by\s+(?=\d)/gi, '÷'],
    // P51B10-A mirror: code operators, power/root/factorial.
    [/(?<=[\w)])\s+(?:is\s+)?double equals?\s+(?=[\w(])/gi, ' == '],
    [/(?<=[\w)])\s+(?:is\s+)?not equals\s+(?=[\w(])/gi, ' != '],
    [/(?<=[\w)])\s+plus equals\s+(?=[\w(])/gi, ' += '],
    [/(?<=[\w)])\s+minus equals\s+(?=[\w(])/gi, ' -= '],
    [/(?<=[\w)])\s+times equals\s+(?=[\w(])/gi, ' *= '],
    [/(?<![A-Za-z])([A-Za-z]\w*)\s+plus plus\b(?!\s+\d)/gi, '$1++'],
    [/(?<![A-Za-z])([A-Za-z]\w*)\s+minus minus\b(?!\s+\d)/gi, '$1--'],
    [/(?<=[\w)])\s+(?:is\s+)?greater than equal to\s+(?=[\w(])/gi, ' ≥ '],
    [/(?<=[\w)])\s+(?:is\s+)?less than equal to\s+(?=[\w(])/gi, ' ≤ '],
    [/(?<=[\w)])\s+(?:is\s+)?approximately equal to\s+(?=[\w(])/gi, ' ≈ '],
    [/\bplus minus\s+(?=[\d(])/gi, '±'],
    [/(?<=[\w)])\s+to the power(?: of)?\s+(?=[\w(])/gi, ' ^ '], [/(?<=[\dA-Za-z])\s+power\s+(?=\d|[A-Za-z](?![A-Za-z]))/gi, ' ^ '], // P51B15-A
    [/\bsquare root of\s+(?=[\w(])/gi, '√'], [/\bcube root of\s+(?=[\w(])/gi, '∛'],
    [/(?<=\d)\s+factorial\b/gi, '!'],
    [/(?<![A-Za-z])([A-Za-z])\s+factorial\b/gi, '$1!'],
    [/(?<=[\w)])\s+equals(?: sign)?\s+(?=[\w(])/gi, ' = '],
    // P51B9-A mirror: or-equal/not-equal (was "< or equal to"),
    // decimal point, into/squared/degrees, variable maths,
    // spoken symbols/bullet, Devanagari marks.
    [/(?<=[\w)])\s+(?:is\s+)?greater than or equal to\s+(?=[\w(])/gi, ' ≥ '],
    [/(?<=[\w)])\s+(?:is\s+)?less than or equal to\s+(?=[\w(])/gi, ' ≤ '],
    [/(?<=[\w)])\s+(?:is\s+)?not equal to\s+(?=[\w(])/gi, ' ≠ '],
    [/(?<=[\w)])\s+(?:is\s+)?not equal\s+(?=[\w(])/gi, ' ≠ '], // P51B10-A
    [/(?<=[\w)])\s+(?:is\s+)?equal to\s+(?=[\w(])/gi, ' = '],
    [/(?<=[\w)])\s+(?:is\s+)?greater than\s+(?=[\w(])/gi, ' > '],
    [/(?<=[\w)])\s+(?:is\s+)?less than\s+(?=[\w(])/gi, ' < '],
    [/(?<=[\d)\]}])\s+squared\b/gi, '²'], [/(?<=[\d)\]}])\s+cubed\b/gi, '³'], // P51B10-A
    [/(?<=[\d²³])\s+plus\s+(?=\d)/gi, '+'],
    [/(?<=[\d²³])\s+minus\s+(?=\d)/gi, '-'],
    [/(?<=\d)\s+point\s+(?=\d)/gi, '.'],
    [/\b(split|divide)\s+(\d[\d,]*(?:\.\d+)?)\s+into\s+(?=\d)/gi, '$1 $2 among '], // P51B93-B split-into is division
    [/(?<=\d)\s+into\s+(?!\d+\s+(?:equal\s+)?parts?\b)(?=\d)/gi, '×'],
    [/(?<=\d)\s+degrees?\s+celsius\b/gi, '°C'],
    [/(?<=\d)\s+degrees?\s+fahrenheit\b/gi, '°F'],
    [/(?<=\d)\s+degrees\b/gi, '°'], [/(?<=\d)\s+degree\b/gi, '°'],
    [/(?<![A-Za-z])([A-Za-z])\s+plus\s+([A-Za-z])(?![A-Za-z])/gi, '$1 + $2'],
    [/(?<![A-Za-z])([A-Za-z])\s+minus\s+([A-Za-z])(?![A-Za-z])/gi, '$1 - $2'],
    [/\bdouble asterisk\s+(?=\w)/gi, '**'],
    [/\basterisk (?:sign|symbol)\s+(?=\w)/gi, '*'],
    [/\bpipe (?:sign|symbol)\s+(?=\w)/gi, '| '],
    [/\bampersand (?:sign|symbol)\s+(?=\w)/gi, '&'],
    [/\btilde (?:sign|symbol)\s+(?=\w)/gi, '~'],
    [/\bcaret (?:sign|symbol)\s+(?=\w)/gi, '^'],
    [/\bfat arrow\s+(?=\w)/gi, '=> '],
    [/\b(?:right )?arrow (?:sign|symbol)\s+(?=\w)/gi, '→ '],
    [/\binfinity (?:sign|symbol)\b/gi, '∞'],
    [/\bellipsis\b/gi, '…'],
    [/\bbullet point\s+(?=\w)/gi, '- '],
    // P51B11-A mirror: letter maths/signs/arrow/mod.
    [/(?<=\w)\s+at\s+(?=[\w-]+\.(?:com|in|org|net|edu|gov|io|co)\b)/gi, '@'],
    [/(?<![A-Za-z])([A-Za-z])\s+squared\b/gi, '$1²'], [/(?<![A-Za-z])([A-Za-z])\s+cubed\b/gi, '$1³'],
    [/(?<=[²³½¼¾⅓⅔])\s+plus\s+(?=[\d½¼¾⅓⅔])/gi, '+'], [/(?<=[²³½¼¾⅓⅔])\s+minus\s+(?=[\d½¼¾⅓⅔])/gi, '-'],
    [/(?<=[²³½¼¾⅓⅔])\s+plus\s+(?=[A-Za-z](?![A-Za-z]))/gi, ' + '], [/(?<=[²³½¼¾⅓⅔])\s+minus\s+(?=[A-Za-z](?![A-Za-z]))/gi, ' - '],
    [/(?<![A-Za-z])([A-Za-z])\s+plus\s+(\d)/gi, '$1 + $2'], [/(?<![A-Za-z])([A-Za-z])\s+minus\s+(\d)/gi, '$1 - $2'],
    [/(?<=\d)\s+plus\s+([A-Za-z])(?![A-Za-z])/gi, ' + $1'], [/(?<=\d)\s+minus\s+([A-Za-z])(?![A-Za-z])/gi, ' - $1'],
    [/(?<=[A-Za-z])\s+divided by\s+(?=\w)/gi, ' ÷ '],
    [/(?<![A-Za-z])([A-Za-z])\s+(?:times|into)\s+([A-Za-z])(?![A-Za-z])/gi, '$1 × $2'],
    [/(?<=\d)\s+(?:mod|modulo)\s+(?=\d)/gi, ' % '],
    [/(?<![A-Za-z])([A-Za-z])\s+(?:mod|modulo)\s+([A-Za-z])(?![A-Za-z])/gi, '$1 % $2'],
    [/(?<![A-Za-z])([A-Za-z\d])\s+arrow\s+(?=[A-Za-z\d](?![A-Za-z]))/gi, '$1 → '],
    [/\bnegative\s+(\d)/gi, '-$1'], [/\bnegative\s+([A-Za-z])(?![A-Za-z])/gi, '-$1'],
    [/(?<![A-Za-z])([A-Za-z])\s+minus\s+(-[A-Za-z])(?![A-Za-z])/gi, '$1 - $2'],
    [/\b(temperature|temp)\s+minus\s+(?=\d)/gi, '$1 -'], [/^minus\s+(?=\d)/gi, '-'],
    [/पूर्ण विराम/g, '।'], [/प्रश्न चिह्न/g, '?'],
    [/अल्प विराम/g, ','], [/अर्ध विराम/g, ';'],
    [/विस्मयादिबोधक चिह्न/g, '!'],
  ];
  for (const [re, rep] of spoken) s = s.replace(re, rep);
  s = s.replace(/([A-Za-z] [+-] [A-Za-z])\s+whole\s+(square|squared|cube|cubed)\b/gi, (m, e, w) => `(${e})${w.toLowerCase().startsWith('square') ? '²' : '³'}`)
    .replace(/([α-ω])\s+(plus|minus)\s+([α-ω])/gi, (m, a, o, b) => `${a} ${o.toLowerCase() === 'plus' ? '+' : '-'} ${b}`)
    .replace(/([α-ω])\s+(plus|minus)\s+(?=\w)/gi, (m, a, o) => `${a} ${o.toLowerCase() === 'plus' ? '+' : '-'} `)
    .replace(/([∞√]\d*)\s+(plus|minus)\s+/gi, (m, a, o) => `${a} ${o.toLowerCase() === 'plus' ? '+' : '-'} `)
    .replace(/([A-Za-z\d²³])\s+(plus|minus)\s+([α-ω])/gi, (m, a, o, b) => `${a} ${o.toLowerCase() === 'plus' ? '+' : '-'} ${b}`);
  s = s.replace(/\b(somvaar|somvar|mangalvaar|mangalvar|budhvaar|budhvar|guruvaar|guruvar|shukravaar|shukravar|shanivaar|shanivar|ravivaar|ravivar)\b|(सोमवार|मंगलवार|बुधवार|गुरुवार|शुक्रवार|शनिवार|रविवार)/gi, (m)=>({somvaar:'Monday',somvar:'Monday',mangalvaar:'Tuesday',mangalvar:'Tuesday',budhvaar:'Wednesday',budhvar:'Wednesday',guruvaar:'Thursday',guruvar:'Thursday',shukravaar:'Friday',shukravar:'Friday',shanivaar:'Saturday',shanivar:'Saturday',ravivaar:'Sunday',ravivar:'Sunday','सोमवार':'Monday','मंगलवार':'Tuesday','बुधवार':'Wednesday','गुरुवार':'Thursday','शुक्रवार':'Friday','शनिवार':'Saturday','रविवार':'Sunday'})[m.toLowerCase()]); // P51B18-A Hindi weekdays
  { const hm={janvari:'January',farvari:'February',aprail:'April',jun:'June',julaai:'July',agast:'August',sitambar:'September',aktoobar:'October',navambar:'November',disambar:'December','जनवरी':'January','फरवरी':'February','मार्च':'March','अप्रैल':'April','जून':'June','जुलाई':'July','अगस्त':'August','सितंबर':'September','अक्टूबर':'October','नवंबर':'November','दिसंबर':'December',janwary:'January',februry:'February',maarch:'March',septembar:'September',octobar:'October',novembar:'November',decembar:'December','मई':'May'}; const hmRe=Object.keys(hm).join('|'); s=s.replace(new RegExp(`\\b(${Object.keys(hiN).join('|')}|\\d{1,2})\\s+(${hmRe})\\b`,'gi'),(m,n,mo)=>{const v=hiN[n.toLowerCase()]??+n;return v<=31?`${v} ${hm[mo.toLowerCase()]}`:m;}).replace(new RegExp(`\\b(${hmRe})(?=\\s+(?:mein|me|ko|tak|se)\\b)`,'gi'),(m,mo)=>hm[mo.toLowerCase()]).replace(new RegExp(`(${Object.keys(hm).filter((k)=>/[^\x00-\x7F]/.test(k)).join('|')})(?=\\s+(?:में|को|तक|से)(?:\\s|$|[.,!?]))`,'g'),(m,mo)=>hm[mo]); } // P51B19-A Hindi months
  s = s.replace(/\b(january|february|march|april|may|june|july|august|september|october|november|december|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b/gi, (m) => m[0].toUpperCase() + m.slice(1).toLowerCase()); // P51B11-A
  s = s.replace(/[ \t]+([.,!?:;।…])(?!=)/g, '$1').replace(/[ \t]+%(?!\s+[A-Za-z0-9])/g, '%') // P51B11-A: mod % keeps space
    .replace(/[ \t]{2,}/g, ' ').replace(/ *\n */g, '\n').trim()
    .replace(/“\s+/g, '“').replace(/\s+”/g, '”')
    .replace(/‘\s+/g, '‘').replace(/\s+’/g, '’')
    .replace(/([(\[{])\s+/g, '$1').replace(/\s+([)\]}])/g, '$1')
    .replace(/(\d):\s+(\d)/g, '$1:$2')
    .replace(/(?<!for )(?<!For )(?<!print )(?<!Print )(?<!return )(?<!Return )(?<!\= )\bi(?='|\s|$|[.,!?;:](?![A-Za-z]))(?!\s+(?:in|equals|plus|minus)\b)(?!\+\+|--)/g, 'I') // P51B10-A
    .replace(/(^|[.!?।]\s+“|[.!?।]\s+|\n|^“|^- |\n- )([a-z])/g,
      (m, a, b) => a + b.toUpperCase());
  const first = /^\S+/.exec(s); // P51B11-A: no capital inside an address
  if (first && (first[0].includes('@') || first[0].includes('://') || /^www\./i.test(first[0]))) s = s[0].toLowerCase() + s.slice(1);
  if (/^small\s/i.test(String(raw || '').trim()) || /^E\s*\^/.test(s) || /^D[a-z]\/d[a-z]\b/.test(s)) s = s[0].toLowerCase() + s.slice(1);
  return s;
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
  // P51-B: Hindi/Hinglish speech must land as a clean English
  // prompt. Browser recognition has no translate task, so en-IN
  // (Indian English, hears Hinglish) is the honest browser lane;
  // the local Whisper lane translates properly server-side.
  const uiLang = getSetting('language') || 'en';
  rec.lang = (uiLang === 'en' || uiLang === 'hi') ? 'en-IN' : uiLang;
  rec.interimResults = true;
  // P51B2-A: dictation is a voice note, not one breath — a pause
  // to think must not end it (ChatGPT/Claude keep listening until
  // you tap stop). Browsers still auto-end after silence; onend
  // below restarts until the user stops or the 5-minute cap hits.
  rec.continuous = true;
  let finalText = '';
  rec.onresult = (e) => {
    // P51B113-C: onerror/onend already ignored a stale recognition;
    // a late result resurrected the "Hearing:" caption after idle.
    if (browserRec !== rec) return;
    let interim = '';
    // FIX4-CHAT-VOICE: e.results is cumulative — re-appending every
    // final on each event duplicated words ("hello hello").
    // P51B3-A: final segments often arrive without a trailing
    // space — gluing them made "hello"+"world" one word in the
    // editable prompt. Join segments with one space.
    // P51B4-A: a segment starting with punctuation ("hello" +
    // ", world") gained a space before the comma in the prompt.
    const joinSeg = (a, b) => (!a || /\s$/.test(a) || !b
      || /^\s/.test(b) || /^[.,!?;:।%)\]]/.test(b) ? a + b : `${a} ${b}`);
    for (let i = e.resultIndex || 0; i < e.results.length; i += 1) {
      const result = e.results[i];
      if (result.isFinal) finalText = joinSeg(finalText, result[0].transcript);
      else interim = joinSeg(interim, result[0].transcript);
    }
    const heard = joinSeg(finalText, interim).trim();
    document.dispatchEvent(new CustomEvent('sangam:dictation-interim',
      { detail: { text: heard } }));
    if (heard) {
      setDictCaption(`Hearing: ${heard.length > 240
        ? `…${heard.slice(-240)}` : heard}`);
    }
  };
  rec.onerror = (e) => {
    // FIX7-CHAT: a stale recognition's error (aborted, then a new
    // dictation started) idled the NEW session, cleared its
    // callback, or delivered old words to a new approval.
    if (browserRec !== rec) return;
    // P51B2-A: a thinking pause is not an error — no-speech just
    // means the browser will end and onend restarts listening.
    if (e.error === 'no-speech' && !browserStopWanted
        && (Date.now() - recordStart) / 1000 < MAX_RECORD_SECONDS) return;
    browserRec = null;
    clearInterval(recordTimer);
    setDictState('idle');
    // FIX4-CHAT-VOICE: words already heard are the user's — an
    // error after a final result delivers them instead of dropping
    // the transcript (and stranding a waiting callback).
    if (finalText.trim() && e.error !== 'aborted') {
      recordDictationStats(finalText, (Date.now() - recordStart) / 1000);
      { const heard = cleanBrowserDictation(finalText); noteBrowserWordsAsHeard(heard); deliverTranscript(heard); }
      return;
    }
    dictCallback = null;
    dictTarget = null;
    if (e.error !== 'aborted' && e.error !== 'no-speech') {
      // P51B109-C: every browser error said "tap to try again" —
      // a refused microphone permission then failed the same way
      // forever with no hint. Name the fix, like the server lane.
      const message = e.error === 'not-allowed'
        || e.error === 'service-not-allowed'
        ? 'Microphone permission was refused. Allow the microphone in your browser, then tap again. Nothing was sent.'
        : e.error === 'audio-capture'
          ? 'No microphone was found, or it is busy in another app. Check it, then tap again. Nothing was sent.'
          : e.error === 'network'
            ? 'Voice typing needs a connection and it dropped. Check your connection, then tap again. Nothing was sent.'
            : e.error === 'language-not-supported'
              ? 'Voice typing does not support this language in this browser. Nothing was sent.'
              : 'Nothing was sent. Tap the microphone to try again.';
      showToast({ type: 'error', title: 'Voice typing stopped', message });
    }
  };
  rec.onend = () => {
    if (browserRec !== rec) return;
    // P51B2-A: browser auto-end (silence) restarts the same
    // dictation; only the user's stop, discard, or the cap ends it.
    if (!browserStopWanted && dictState === 'recording'
        && (Date.now() - recordStart) / 1000 < MAX_RECORD_SECONDS) {
      try { rec.start(); return; } catch { /* settle below */ }
    }
    browserRec = null;
    clearInterval(recordTimer);
    setDictState('idle');
    recordDictationStats(finalText, (Date.now() - recordStart) / 1000);
    { const heard = cleanBrowserDictation(finalText); noteBrowserWordsAsHeard(heard); deliverTranscript(heard); }
  };
  recordStart = Date.now();
  browserStopWanted = false;
  setDictState('recording');
  try { rec.start(); } catch { browserRec = null; setDictState('idle'); return false; }
  // P51B5-A: this lane showed the recording timer but never
  // ticked it (frozen "0s" beside a live mic) and never enforced
  // the 5-minute cap while recognition stayed open — the server
  // lane does both. Same tick, same cap, same plain words.
  clearInterval(recordTimer);
  recordTimer = setInterval(() => {
    if (browserRec !== rec) { clearInterval(recordTimer); return; }
    const secs = Math.floor((Date.now() - recordStart) / 1000);
    const el = document.getElementById('dictTimer');
    if (el) el.textContent = secs >= 60 // P51B6-A: minutes form, not "125s"
        ? `${Math.floor(secs / 60)}m ${secs % 60}s` : `${secs}s`;
    if (secs >= MAX_RECORD_SECONDS) {
      showToast({ type: 'info', title: 'Recording limit reached',
        message: 'Five minutes is the longest dictation — transcribing what you said.' });
      stopRecording(false);
    }
  }, 500);
  return true;
}

// A failed or cancelled start must not route the next chat dictation
// into an old approval callback or a previously focused field.
function clearDictDestination() {
  dictCallback = null;
  dictTarget = null;
}

export async function toggleRecording() {
  if (dictState === 'recording') { stopRecording(false); return; }
  if (dictState !== 'idle' || dictStarting) return;
  // FIX4-CHAT-VOICE: the failure toast promises "tap mic to retry"
  // — make it true. A kept recording retries transcription instead
  // of starting a new one (only on the plain mic path: a callback
  // or focused-field dictation must listen fresh, never replay).
  if (lastBlob && !dictCallback) {
    const blob = lastBlob;
    dictCancelled = false;
    void sendForTranscription(blob);
    return;
  }
  dictCancelled = false;
  stopSpeaking(); // mic-start stops speech (tap barge-in)
  // RK-C: the mic is wired before initVoice learns whether a
  // local speech engine exists (__sangamServerStt still
  // undefined). An early tap fell into the recording lane and
  // failed with "No microphone was found" / a dead upload even
  // though browser voice typing was ready. Wait briefly for
  // the answer; Escape/stop during the wait cancels via the
  // start token, exactly like a pending mic prompt.
  if (window.__sangamServerStt === undefined) {
    dictStarting = true;
    const waitToken = ++dictStartToken;
    setDictCaption('Checking voice setup…');
    const deadline = Date.now() + 3000;
    while (window.__sangamServerStt === undefined
        && Date.now() < deadline && waitToken === dictStartToken) {
      await new Promise((resolve) => setTimeout(resolve, 50));
    }
    if (waitToken !== dictStartToken) return; // cancelled while waiting
    dictStarting = false;
    setDictCaption('');
  }
  // P51-B: tapping the mic is the explicit consent for this one
  // dictation. Local/server STT is preferred (offline); with none,
  // browser voice typing is the lane (the browser may process the
  // audio — the mic title and Voice settings say so plainly).
  // RK-C: still unknown after the wait (setup never answered) —
  // browser voice typing is the honest fallback, never a
  // recording posted to an engine that may not exist.
  // RL-B: Browser voice typing switched off means off — explain
  // instead of dictating through the browser anyway.
  if (window.__sangamServerStt !== true
      && getSetting('browserVoiceInput') === false
      && (window.SpeechRecognition || window.webkitSpeechRecognition)) {
    clearDictDestination();
    showToast({ type: 'info', title: 'Browser voice typing is off',
      message: 'Turn it on in Settings, Voice and Output, to dictate with your browser. Nothing was recorded or sent.' });
    return;
  }
  if (window.__sangamServerStt !== true && startBrowserDictation()) {
    return;
  }
  if (window.__sangamServerStt !== true
      && !(window.SpeechRecognition || window.webkitSpeechRecognition)) {
    clearDictDestination();
    showToast({ type: 'error', title: 'Dictation needs a speech engine',
      message: window.__sangamServerStt === undefined
        ? 'Sangam could not check the voice setup, and this app window has no browser voice typing. Wait a moment and tap the microphone again. Nothing was recorded or sent.'
        : 'No local speech engine is installed and this app window has no browser voice typing. Install faster-whisper (Voice settings) for offline Hindi/Hinglish-to-English dictation. Nothing was recorded or sent.' });
    return;
  }
  if (!navigator.mediaDevices || !window.MediaRecorder) {
    clearDictDestination();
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
  let stream = null;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    if (startToken !== dictStartToken) {
      stream.getTracks().forEach((t) => t.stop());
      return;
    }
    recordChunks = [];
    recordStream = stream;
    const mime = MediaRecorder.isTypeSupported('audio/webm') ? 'audio/webm' : '';
    recorder = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
    const currentRecorder = recorder;
    // FIX9-CHAT: a discarded recorder's late data/stop must not
    // contaminate or steal the recording that replaced it (the
    // discarded audio landed in the next transcript).
    recorder.ondataavailable = (e) => {
      if (recorder !== currentRecorder) return;
      if (e.data.size) recordChunks.push(e.data);
    };
    recorder.onstop = () => {
      if (recorder !== currentRecorder) return;
      stream.getTracks().forEach((t) => t.stop());
      if (recordStream === stream) recordStream = null;
      clearInterval(recordTimer);
      sendForTranscription();
    };
    // FIX5-CHAT-VOICE: a recorder/track failure settles the state
    // plainly instead of leaving 'recording' (and the mic) stuck.
    recorder.onerror = () => {
      // FIX7-CHAT: a discarded recorder's late error must not kill
      // the recording that replaced it.
      if (recorder !== currentRecorder) return;
      clearInterval(recordTimer);
      stream.getTracks().forEach((t) => t.stop());
      if (recordStream === stream) recordStream = null;
      recorder = null;
      recordChunks = [];
      dictCallback = null;
      dictTarget = null; // FIX11: no stale field for the next take
      setDictState('idle');
      showToast({ type: 'error', title: 'Recording stopped',
        message: 'The microphone stopped working. Nothing was sent — tap the microphone to try again.' });
    };
    recorder.start();
    recordStart = Date.now();
    setDictState('recording');
    recordTimer = setInterval(() => {
      const secs = Math.floor((Date.now() - recordStart) / 1000);
      const el = document.getElementById('dictTimer');
      if (el) el.textContent = secs >= 60 // P51B6-A: minutes form, not "125s"
        ? `${Math.floor(secs / 60)}m ${secs % 60}s` : `${secs}s`;
      // FIX5: cap one dictation at 5 minutes — beyond that the
      // upload cap rejects it and every word is lost at once.
      if (secs >= MAX_RECORD_SECONDS) {
        showToast({ type: 'info', title: 'Recording limit reached',
          message: 'Five minutes is the longest dictation — transcribing what you said.' });
        stopRecording(false);
      }
    }, 500);
  } catch (err) {
    // FIX9-CHAT: constructor/start throwing after getUserMedia
    // left the mic stream open with no recorder.
    stream?.getTracks().forEach((t) => t.stop());
    if (recordStream === stream) recordStream = null;
    recorder = null;
    if (startToken === dictStartToken) {
      clearDictDestination();
      // FIX5-CHAT-VOICE: plain words, not the browser's raw
      // DOMException text.
      const message = err?.name === 'NotAllowedError'
        ? 'Microphone permission was refused. Allow the microphone in your browser, then tap again.'
        : err?.name === 'NotFoundError'
          ? 'No microphone was found on this device.'
          : err?.name === 'NotReadableError'
            ? 'The microphone is busy in another app. Close it there, then tap again.'
            : 'The microphone could not start. Check it is connected, then tap again.';
      showToast({ type: 'error', title: 'Microphone unavailable', message });
    }
  } finally {
    if (startToken === dictStartToken) dictStarting = false;
  }
}

/** Stop recording. discard=true throws the audio away. */
export function stopRecording(discard = false) {
  if (dictStarting) {
    dictStartToken++;
    dictStarting = false;
    clearDictDestination();
  }
  if (browserRec) {
    browserStopWanted = true;
    const rec = browserRec;
    if (discard) { browserRec = null; clearInterval(recordTimer); dictCallback = null; dictTarget = null; setDictState('idle'); }
    try { discard ? rec.abort() : rec.stop(); } catch { /* already stopped */ }
    return;
  }
  if (dictState !== 'recording' || !recorder) return;
  clearInterval(recordTimer);
  if (discard) { dictCallback = null; dictTarget = null; }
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

async function sendForTranscription(retryBlob = null) {
  const token = ++dictToken;
  const blob = retryBlob || new Blob(recordChunks, { type: recorder?.mimeType || 'audio/webm' });
  recordChunks = [];
  recorder = null;
  if (!blob.size) {
    // FIX9-CHAT: an empty take must not strand a waiting callback
    // or target for the next dictation to inherit.
    dictCallback = null;
    dictTarget = null;
    setDictState('idle');
    return;
  }
  lastBlob = blob; // keep for retry
  setDictState('transcribing');
  // Refine A: placeholder in the dictating composer, not main.
  const input = (dictTarget?.tagName === 'TEXTAREA' ? dictTarget : null)
    || document.getElementById('messageInput');
  transcribingInput = input;
  const prevPlaceholder = input ? input.placeholder : '';
  transcribingPlaceholder = prevPlaceholder;
  if (input) input.placeholder = 'Transcribing…';
  try {
    const form = new FormData();
    // FIX9-CHAT: Safari records mp4 — the filename must match the
    // blob or engines that sniff by extension reject/misread it.
    const ext = blob.type.includes('mp4') ? 'm4a'
      : blob.type.includes('ogg') ? 'ogg'
        : blob.type.includes('wav') ? 'wav' : 'webm';
    form.append('file', blob, `dictation.${ext}`);
    // P16-REF2: cleanup + your words (kept on this device only).
    form.append('cleanup', 'true');
    // P51-B: Hindi/Hinglish speech -> clean English prompt.
    form.append('translate_to_english', 'true');
    try {
      const words = localStorage.getItem('sangam.dictation.words');
      if (words) form.append('custom_words', words);
    } catch { /* words are optional */ }
    const res = await apiFetch('/voice/stt', { method: 'POST', body: form }, false);
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(plainApiMessage(res.status, err?.detail));
    }
    const { text, translation_note: translationNote } = await res.json();
    // FIX9-CHAT: a non-string transcript must never be inserted
    // as "[object Object]" — and auto-sent in a voice session.
    if (typeof text !== 'string') {
      throw new Error('Transcription returned no text');
    }
    // FIX3-CHAT: cancelled/superseded while transcribing — the old
    // transcript must not land in a new dictation/composer (and
    // auto-send) after Stop.
    if (token !== dictToken || dictCancelled) return;
    lastBlob = null; // success — drop the blob (delete-after-transcribe)
    recordDictationStats(text, (Date.now() - recordStart) / 1000);
    // P51B2-A: when the engine could not translate, the server
    // says so in translation_note — it was silently dropped, so
    // Hindi words landed while the mic promised an English prompt.
    if (typeof translationNote === 'string' && translationNote.trim()) {
      showToast({ type: 'info', title: 'Words shown as heard',
        message: translationNote.trim() });
    }
    deliverTranscript(text);
  } catch (err) {
    // FIX4-CHAT-VOICE: a cancelled/superseded transcription fails
    // quietly — no error toast after Escape or a chat switch.
    if (token === dictToken && !dictCancelled) {
      dictCallback = null; // a failed utterance decides nothing
      showToast({
        type: 'error', title: 'Transcription failed',
        message: `${err?.message || err} — recording kept, tap mic to retry.`,
      });
    }
  } finally {
    // FIX4-CHAT-VOICE: only the current transcription may idle the
    // state or restore the placeholder — a stale one finishing
    // after a new recording started turned its mic UI off and left
    // dictState idle under a live recorder (second tap then leaked
    // a second stream).
    if (token === dictToken) {
      if (input && input.placeholder === 'Transcribing…') {
        input.placeholder = prevPlaceholder;
      }
      setDictState('idle');
    }
  }
}

/** Retry the last failed transcription. */

/** Stop everything voice-related. Call on: Escape, new send, chat switch. */
export function stopAllVoice() {
  stopSpeaking();
  lastBlob = null; // a discarded recording is not retried later
  dictCallback = null; // a cancelled utterance decides nothing
  dictTarget = null;
  dictCancelled = true;
  dictToken++; // invalidate any in-flight transcription
  if (dictState === 'recording' || dictStarting) stopRecording(true);
  // FIX5-CHAT-VOICE: stopping during transcription must free the
  // mic at once — the state stayed 'transcribing' until the STT
  // request returned, so the next tap did nothing and a restarted
  // voice session captioned 'Listening…' while deaf.
  if (dictState === 'transcribing') {
    const input = transcribingInput
      || document.getElementById('messageInput');
    if (input && input.placeholder === 'Transcribing…') {
      input.placeholder = transcribingPlaceholder;
    }
    setDictState('idle');
  }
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

export function wirePushToTalk(micBtn, target = null) {
  if (!micBtn || micBtn.dataset.pttWired) return;
  micBtn.dataset.pttWired = '1';
  micBtn.title = MIC_TITLE;
  let holdTimer = null;
  let pushToTalk = false;
  let suppressClickAt = 0; // FIX4-CHAT-VOICE: timestamp, not a latch
  // Refine A: a workspace mic dictates into its own composer;
  // only a fresh start retargets, a stop tap never does.
  const start = () => {
    if (dictState === 'idle' && !dictStarting) {
      dictTarget = target;
      dictCallback = null;
    }
    void toggleRecording();
  };
  micBtn.addEventListener('pointerdown', (e) => {
    if (e.button !== undefined && e.button !== 0) return;
    holdTimer = window.setTimeout(() => {
      pushToTalk = true;
      if (dictState === 'idle') start();
    }, 350);
  });
  const release = () => {
    if (holdTimer) { window.clearTimeout(holdTimer); holdTimer = null; }
    if (pushToTalk) {
      pushToTalk = false;
      suppressClickAt = Date.now();
      // FIX3-CHAT: releasing while the mic prompt is still pending
      // must cancel the pending start, not record after release.
      if (dictState === 'recording' || dictStarting) stopRecording(false);
    }
  };
  micBtn.addEventListener('pointerup', release);
  micBtn.addEventListener('pointerleave', release);
  // FIX4-CHAT-VOICE: a cancelled pointer (scroll takeover, OS
  // gesture) ends the hold like a release; and the click-suppress
  // expires — releasing off-button produced no click, and the old
  // latch then swallowed the next genuine mic tap.
  micBtn.addEventListener('pointercancel', release);
  micBtn.addEventListener('click', (e) => {
    if (Date.now() - suppressClickAt < 500) {
      suppressClickAt = 0;
      e.preventDefault();
      return;
    }
    start();
  });
}
