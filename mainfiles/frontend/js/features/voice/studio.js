/**
 * Voice — text-to-speech and speech-to-text playground.
 *
 * Separate entry from the Create Hub templates. Uses /api/voice/* endpoints.
 */
import { apiFetch, plainApiMessage } from '../../shared/http.js';
import { showToast } from '../../shared/toast.js';
import { copyTextToClipboard, setWorkspaceDraftStatus, plural } from '../../shared/utils.js';
import { finishJob, startJob, stopJob } from '../../core/jobs.js';
import { wireFormDraft } from '../../shared/inline_editor_back.js';
// P27-UI20: mark + focus the blamed field (toast/status words stay);
// typing or picking clears it. Copied per lazy module, as rounds 17-19.
function markInvalid(field) {
  if (!field) return;
  field.setAttribute('aria-invalid', 'true');
  const clear = () => field.removeAttribute('aria-invalid');
  field.addEventListener('input', clear, { once: true });
  field.addEventListener('change', clear, { once: true });
  field.focus();
}


export function renderVoiceStudio(bodyEl) {
  bodyEl.innerHTML = `
    <div class="voice-studio">

      <section class="vs-section">
        <h3>Read text aloud</h3>
        <textarea id="vsTtsText" name="ttsText" rows="4" aria-label="Text to read aloud" placeholder="Type the words to hear them spoken…"></textarea>
        <div class="vs-controls">
          <label class="settings-hint">Reading voice
            <select id="vsVoice" class="provider-key-input" aria-label="Reading voice"><option value="">Default voice</option></select></label>
          <label class="settings-hint">Speed
            <select id="vsSpeed" class="provider-key-input" aria-label="Speech speed">
              <option value="0.75">0.75×</option><option value="1" selected>1×</option>
              <option value="1.25">1.25×</option><option value="1.5">1.5×</option>
            </select></label>
          <button class="btn-secondary" id="vsClean" type="button">Clean for reading</button>
          <button class="btn-secondary" id="vsStop" type="button" disabled title="Nothing is being read aloud yet" aria-label="Stop reading aloud">Stop</button>
          <button class="btn-primary" id="vsSpeak" type="button" aria-label="Read aloud: read this text aloud">Read aloud</button>
        </div>
        <p class="settings-hint" id="vsCount" role="status"></p>
        <p class="settings-hint hidden" id="vsVoiceNote" role="status"></p>
        <p class="settings-hint">Clean for reading removes formatting marks and links so they are not read aloud. One reading holds up to 8,000 characters.</p>
        <p id="vsTtsStatus" role="status"></p>
        <audio id="vsAudio" controls class="hidden"></audio>
        <div class="vs-controls vs-download-row hidden">
          <a id="vsDownloadAudio" class="btn-secondary hidden" download="sangam-voice.wav">Download audio</a>
        </div>
      </section>

      <section class="vs-section">
        <h3>Turn speech into text</h3>
        <div class="vs-controls">
          <button class="btn-secondary" id="vsRecord" type="button">
            <i class="fa-solid fa-circle-dot" aria-hidden="true"></i> Record
          </button>
          <span id="vsRecStatus" class="vs-status" role="status"></span>
          <label class="settings-hint">Language
            <select id="vsLanguage" class="provider-key-input" aria-label="Spoken language">
              <option value="auto" selected>Detect automatically</option>
              <option value="en">English</option><option value="hi">Hindi</option>
              <option value="es">Spanish</option><option value="fr">French</option>
              <option value="de">German</option><option value="ja">Japanese</option>
            </select></label>
          <label class="settings-hint"><input type="checkbox" id="vsSaveNote">
            Save as a voice note (keeps the audio with its transcript)</label>
        </div>
        <textarea id="vsSttOut" rows="4" aria-label="Words from your speech" placeholder="The words you speak appear here — you can fix them before copying…"></textarea>
        <div class="vs-controls">
          <button class="btn-secondary" id="vsTidyTranscript" type="button">Tidy transcript</button>
          <button class="btn-secondary" id="vsCopyTranscript" type="button">Copy transcript</button>
          <button class="btn-secondary" id="vsDownloadTranscript" type="button">Download transcript (.txt)</button>
          <button class="btn-secondary" id="vsDownloadSubtitles" type="button">Download subtitles (.srt)</button>
        </div>
        <p class="settings-hint">This records your microphone. To capture sound from a tab or screen, share it and tick "share audio" when asked — Sangam cannot hear your speakers on its own. The recording is deleted once the words are written; only the text stays.</p>
        <label class="settings-hint"><input type="checkbox" id="vsShareAudio"> Also capture shared tab/screen audio (browser will ask you to pick)</label>
      </section>

      <section class="vs-section">
        <h3>Dictation stats</h3>
        <p id="vsDictStats" class="settings-hint" role="status">Loading…</p>
      </section>
    </div>`;

  const voiceSel = bodyEl.querySelector('#vsVoice');
  const textEl = bodyEl.querySelector('#vsTtsText');
  const ttsStatus = bodyEl.querySelector('#vsTtsStatus');
  const speakBtn = bodyEl.querySelector('#vsSpeak');
  const stopBtn = bodyEl.querySelector('#vsStop');
  const syncStopTitle = () => { stopBtn.title = stopBtn.disabled
    ? 'Nothing is being read aloud yet' : 'Stop reading aloud'; };
  const audioEl = bodyEl.querySelector('#vsAudio');
  audioEl.addEventListener('ended', () => { stopBtn.disabled = true; syncStopTitle(); });
  let audioUrl = '';
  let synthesis;
  let transcription;
  let disposed = false;
  let completed = '';
  const speedSel = bodyEl.querySelector('#vsSpeed');
  const fingerprint = () => JSON.stringify([textEl.value.trim(), voiceSel.value, speedSel.value]);
  // P40-UI33: audio made from earlier words/voice/speed says so when
  // the inputs move on — it is never presented as the current text.
  const syncStaleAudio = () => {
    if (completed && fingerprint() === completed && ttsStatus.textContent.startsWith('The audio is for')) {
      ttsStatus.textContent = 'Audio ready.';
    } else if (completed && fingerprint() !== completed && (audioUrl || ttsStatus.textContent.startsWith('Audio ready') || ttsStatus.textContent.startsWith('No voice engine'))) {
      ttsStatus.textContent = 'The audio is for your earlier words. Press Speak again for the words now shown.';
    }
  };
  const syncDraft = () => setWorkspaceDraftStatus(textEl, Boolean(textEl.value.trim()) && fingerprint() !== completed);
  const syncRequests = () => bodyEl.toggleAttribute('data-workspace-pending-action', Boolean(synthesis || transcription));
  const countEl = bodyEl.querySelector('#vsCount');
  const syncCount = () => {
    const n = textEl.value.length;
    countEl.textContent = n > 8000
      ? `${n.toLocaleString()} characters — over the 8,000 limit for one reading. Shorten it or read it in parts.`
      : `${n.toLocaleString()} of 8,000 characters.`;
  };
  textEl.addEventListener('input', () => { syncDraft(); syncCount(); syncStaleAudio(); });
  // RAAD: words typed to be read aloud vanished on reload with no
  // warning (measured in Chromium). Keep them on this device,
  // account-scoped like chat drafts; voice/speed start at defaults.
  wireFormDraft(textEl.closest('.vs-section'), 'voice-tts', {
    only: '#vsTtsText',
    onRestore: () => { syncDraft(); syncCount(); },
  });
  syncCount();
  bodyEl.querySelector('#vsClean').addEventListener('click', async (event) => {
    const btn = event.currentTarget;
    if (!textEl.value.trim()) {
      ttsStatus.textContent = 'Enter text first, then clean it.';
      markInvalid(textEl);
      return;
    }
    if (btn.disabled) return;
    btn.disabled = true;
    const submittedText = textEl.value;
    try {
      const res = await apiFetch('/everyday/text', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'speakable', text: submittedText }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(plainApiMessage(res.status, data.detail));
      if (textEl.value !== submittedText) {
        // P40-UI33: words typed while cleaning are never wiped.
        ttsStatus.textContent = 'That clean was for your earlier words, so your newer words are kept as typed. Press Clean again to clean them.';
        return;
      }
      textEl.value = data.output;
      syncDraft(); syncCount();
      ttsStatus.textContent = `Cleaned for reading: ${data.words} words, about ${data.speaking_minutes} minutes`
        + (data.part_count > 1 ? `, in ${data.part_count} parts.` : '.');
    } catch (err) {
      ttsStatus.textContent = `Could not clean the text. ${err.message}`;
    } finally {
      btn.disabled = false;
    }
  });
  voiceSel.addEventListener('change', () => { syncDraft(); syncStaleAudio(); });
  speedSel.addEventListener('change', () => { syncDraft(); syncStaleAudio(); });

  // P40-UI33: a failed voice list is named, not a silent fake-empty
  // (Default only, as if no voices exist), with a retry in place.
  const voiceNote = bodyEl.querySelector('#vsVoiceNote');
  const loadVoices = () => {
    voiceNote.classList.add('hidden');
    return apiFetch('/voice/voices').then((response) => response.json()).then(({ voices }) => {
      if (disposed || !Array.isArray(voices)) return;
      const selected = voiceSel.value;
      voiceSel.replaceChildren(new Option('Default', ''), ...voices.map((voice) => new Option(voice.name || voice.id, voice.id)));
      voiceSel.value = selected;
    }).catch(() => {
      if (disposed) return;
      voiceNote.textContent = 'Could not load the voice list, so only Default is shown. ';
      const retry = document.createElement('button');
      retry.type = 'button'; retry.className = 'btn-secondary btn-sm';
      retry.textContent = 'Try again';
      retry.addEventListener('click', loadVoices);
      voiceNote.appendChild(retry);
      voiceNote.classList.remove('hidden');
    });
  };
  void loadVoices();

  const downloadAudio = bodyEl.querySelector('#vsDownloadAudio');
  function releaseAudio() {
    downloadAudio.classList.add('hidden');
    downloadAudio.closest('.vs-download-row')?.classList.add('hidden');
    downloadAudio.removeAttribute('href');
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
      markInvalid(textEl);
      return;
    }
    if (text.length > 8000) {
      // P40-UI33: hold plainly instead of sending a doomed request
      // (the server limit is 8,000) or falling back to reading it all.
      ttsStatus.textContent = `That is ${text.length.toLocaleString()} characters — over the 8,000 limit for one reading. Shorten it or read it in parts. Nothing was sent.`;
      markInvalid(textEl);
      return;
    }
    const submitted = fingerprint();
    const request = new AbortController();
    synthesis = request;
    speakBtn.disabled = true;
    stopBtn.disabled = false; syncStopTitle();
    ttsStatus.textContent = 'Preparing audio…';
    syncRequests();
    try {
      const res = await apiFetch('/voice/tts', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text, voice: voiceSel.value || undefined,
            speed: Number(bodyEl.querySelector('#vsSpeed')?.value || 1) }),
        signal: request.signal,
      });
      if (!res.ok) throw new Error(plainApiMessage(res.status));
      const blob = await res.blob();
      if (disposed || request.signal.aborted) return;
      // RAY-D: a 200 error page became the player and the
      // sangam-voice.wav download; empty likewise.
      if (blob.size === 0) throw new Error('The audio came back empty, so nothing was rendered. Try again.');
      if (!blob.type.startsWith('audio/')) throw new Error('The audio came back as an error page, so nothing was rendered. Sign in again, then retry.');
      releaseAudio();
      audioUrl = URL.createObjectURL(blob);
      audioEl.src = audioUrl;
      audioEl.classList.remove('hidden');
      // P15-CREATIVE: the spoken audio is downloadable, with the
      // extension matching what the engine actually returned.
      const ext = { 'audio/mpeg': 'mp3', 'audio/ogg': 'ogg',
        'audio/mp4': 'm4a', 'audio/wav': 'wav', 'audio/x-wav': 'wav' }[
        (blob.type || '').split(';')[0]] || 'wav';
      downloadAudio.href = audioUrl;
      downloadAudio.download = `sangam-voice.${ext}`;
      downloadAudio.classList.remove('hidden');
      downloadAudio.closest('.vs-download-row')?.classList.remove('hidden');
      completed = submitted;
      syncDraft();
      ttsStatus.textContent = 'Audio ready.';
      void audioEl.play().catch(() => { /* The audio controls remain available. */ });
    } catch (err) {
      // P9-EXIST: no voice engine / no provider must not dead-end —
      // the browser itself can read aloud, honestly labelled.
      if (!disposed && !request.signal.aborted && 'speechSynthesis' in window) {
        window.speechSynthesis.cancel();
        const utter = new SpeechSynthesisUtterance(text);
        utter.rate = Number(bodyEl.querySelector('#vsSpeed')?.value || 1);
        utter.onend = utter.onerror = () => { stopBtn.disabled = true; syncStopTitle(); };
        window.speechSynthesis.speak(utter);
        completed = submitted; syncDraft();
        ttsStatus.textContent = 'No voice service is connected, so your browser is reading this aloud. Connect one in Settings to download the audio.';
      } else if (!disposed && !request.signal.aborted) {
        ttsStatus.textContent = `Could not prepare audio. ${err.message} Connect a voice service in Settings, or use a browser with built-in speech.`;
      }
    } finally {
      synthesis = null;
      speakBtn.disabled = false;
      // Stop stays live only while audio is playing or the browser
      // is reading; a finished/failed request has nothing to stop.
      if (!audioUrl && !window.speechSynthesis?.speaking) stopBtn.disabled = true; syncStopTitle();
      syncRequests();
    }
  });
  stopBtn.addEventListener('click', () => {
    stopBtn.disabled = true; syncStopTitle();
    if ('speechSynthesis' in window) window.speechSynthesis.cancel();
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
    session.displayStream?.getTracks().forEach((track) => track.stop());
    session.stream = null;
    session.displayStream = null;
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
      if (bodyEl.querySelector('#vsShareAudio')?.checked) {
        try {
          const display = await navigator.mediaDevices.getDisplayMedia({ video: true, audio: true });
          const displayAudio = display.getAudioTracks();
          display.getVideoTracks().forEach((t) => t.stop());
          if (displayAudio.length) {
            session.displayStream = display;
            session.stream = new MediaStream([
              ...session.stream.getAudioTracks(), ...displayAudio]);
          } else {
            display.getTracks().forEach((t) => t.stop());
            recStatus.textContent = 'No shared audio was granted — recording microphone only.';
          }
        } catch {
          recStatus.textContent = 'Shared audio not granted — recording microphone only.';
        }
      }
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
        session.chunks = []; // delete-after-transcribe: audio never kept
        const form = new FormData();
        const extension = { 'audio/mp4': 'm4a', 'audio/ogg': 'ogg' }[blob.type.split(';')[0]] || 'webm';
        form.append('file', blob, `recording.${extension}`);
        const saveNote = bodyEl.querySelector('#vsSaveNote')?.checked;
        form.append('language', bodyEl.querySelector('#vsLanguage')?.value || 'auto');
        try {
          const res = await apiFetch(saveNote ? '/voice/notes' : '/voice/stt',
            { method: 'POST', body: form, signal: request.signal });
          const data = await res.json();
          if (!disposed && !request.signal.aborted) {
            const heard = (data.text || data.transcript || '').trim();
            if (!heard && !saveNote) {
              // P40-UI33: silence is named; existing words stay.
              recStatus.textContent = 'No words were heard in that recording. Your words above are unchanged — try again closer to the microphone.';
            } else if (heard && output.value.trim() && output.value.trim() !== heard) {
              // P40-UI33: never wipe words already in the box (typed or
              // an earlier transcript being fixed) for a new recording.
              output.value = `${output.value.replace(/\s+$/, '')}\n\n${heard}`;
              recStatus.textContent = saveNote
                ? 'Voice note saved. Its transcript was added below your words.'
                : 'Transcription ready — added below your words so nothing was replaced.';
            } else {
              if (heard) output.value = heard;
              recStatus.textContent = saveNote
                ? (data.transcript ? 'Voice note saved with its transcript.'
                   : `Voice note saved. ${data.note || ''}`)
                : 'Transcription ready.';
            }
          }
        } catch (error) {
          // RO-A: the server's plain reason (listening not set up,
          // recording too large, …) was thrown away and only
          // "Transcription failed." showed, after the recording
          // was already deleted. Say the reason and that the
          // words above are unchanged.
          if (!disposed && !request.signal.aborted) {
            recStatus.textContent = `Could not turn that recording into words. ${error?.message || 'Try again.'} Your words above are unchanged.`;
          }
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
      recStatus.textContent = /denied|notallowed|permission/i.test(error?.name || error?.message || '')
        ? 'Microphone access was not allowed, so nothing was recorded. Allow the microphone for Sangam in your browser, then press Record again.'
        : 'Could not start recording. Check a microphone is connected and not busy in another app, then press Record again.';
      finishJob(session.job, 'failed', error.message);
    }
  });
  // P21-CREATIVE-EVERYDAY: tidy the transcript on this device
  // (filler sounds, stutters, timestamps, capitalisation). The text
  // is replaced only on success; failure leaves it untouched.
  bodyEl.querySelector('#vsTidyTranscript').addEventListener('click', async (event) => {
    const btn = event.currentTarget;
    if (!output.value.trim()) {
      recStatus.textContent = 'Nothing to tidy yet.';
      markInvalid(output);
      return;
    }
    if (btn.disabled) return;
    btn.disabled = true;
    const submittedTranscript = output.value;
    try {
      const res = await apiFetch('/everyday/text', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'transcript', text: submittedTranscript }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(plainApiMessage(res.status, data.detail));
      if (output.value !== submittedTranscript) {
        recStatus.textContent = 'That tidy was for your earlier words, so your newer words are kept as typed. Press Tidy again to tidy them.';
        return;
      }
      output.value = data.output;
      recStatus.textContent = `Transcript tidied: ${plural(data.fillers_removed, 'filler sound')} and ${plural(data.repeats_removed, 'repeat')} removed. Check names and numbers.`;
    } catch (err) {
      recStatus.textContent = `Could not tidy the transcript. ${err.message}`;
    } finally {
      btn.disabled = false;
    }
  });
  // P15-CREATIVE: transcript is editable; copy/download what is shown.
  bodyEl.querySelector('#vsCopyTranscript').addEventListener('click', async () => {
    if (!output.value.trim()) { recStatus.textContent = 'Nothing to copy yet.'; return; }
    try {
      await copyTextToClipboard(output.value);
      recStatus.textContent = 'Transcript copied.';
    } catch { output.select(); recStatus.textContent = 'Press Ctrl+C to copy the selected transcript.'; }
  });
  bodyEl.querySelector('#vsDownloadTranscript').addEventListener('click', () => {
    if (!output.value.trim()) { recStatus.textContent = 'Nothing to download yet.'; return; }
    const url = URL.createObjectURL(new Blob([output.value], { type: 'text/plain' }));
    const link = document.createElement('a');
    link.href = url; link.download = 'transcript.txt'; link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
  // P22-CREATIVE-EVERYDAY: subtitles from the transcript, timed
  // from its timestamps when present, estimated (and said so) when
  // not. The transcript itself is never replaced.
  bodyEl.querySelector('#vsDownloadSubtitles').addEventListener('click', async (event) => {
    const btn = event.currentTarget;
    if (!output.value.trim()) {
      recStatus.textContent = 'Nothing to subtitle yet.';
      markInvalid(output);
      return;
    }
    if (btn.disabled) return;
    btn.disabled = true;
    // RAL judge: words edited while subtitles were made
    // downloaded silently stale (diagram/document exports
    // name the earlier words).
    const submittedSubtitles = output.value;
    try {
      const res = await apiFetch('/everyday/text', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'subtitles', text: submittedSubtitles }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(plainApiMessage(res.status, data.detail));
      const url = URL.createObjectURL(new Blob([data.output], { type: 'text/plain' }));
      const link = document.createElement('a');
      link.href = url; link.download = 'subtitles.srt'; link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      recStatus.textContent = output.value !== submittedSubtitles
        ? `${data.note} It holds the earlier words — you typed more while it was made.`
        : data.note;
    } catch (err) {
      recStatus.textContent = `Could not make subtitles. ${err.message}`;
    } finally {
      btn.disabled = false;
    }
  });
  void (async () => {
    const el = bodyEl.querySelector('#vsDictStats');
    try {
      const { getDictationSessions } = await import('./controller.js');
      const sessions = getDictationSessions();
      const res = await apiFetch('/voice/dictation-stats', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ sessions }),
      });
      const stats = await res.json();
      if (!disposed && el) {
        el.textContent = stats.sessions
          ? `${stats.words} words dictated in ${plural(stats.sessions, 'session')} · ${stats.words_per_minute} words/min · ${stats.streak_days}-day streak. Counted on this device; never sent anywhere.`
          : 'No dictation yet. Tap the mic button in the composer to talk, then tap it again to keep your words.';
      }
    } catch {
      if (!disposed && el) el.textContent = 'Dictation stats unavailable.';
    }
  })();
  return () => {
    disposed = true;
    if (recording) stopJob(recording.job);
    synthesis?.abort();
    transcription?.abort();
    releaseAudio();
  };
}
