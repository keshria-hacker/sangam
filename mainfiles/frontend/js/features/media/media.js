/**
 * Media tab — Phase 4 (all-in-one plan): media work as observable jobs.
 *
 * Create a job (transcribe / TTS / dub / image), then poll it from the
 * list below. Results render natively: transcript text, an audio
 * player for TTS/dub output, or generated images. Voice cloning is
 * not offered here — it was proposed as consent-gated and the user
 * has not confirmed it.
 */
import { apiFetch, apiPost } from '../../shared/http.js';
import { escapeHtml, setWorkspaceDraftStatus, plural } from '../../shared/utils.js';
import { showToast } from '../../shared/toast.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { wireGuardedDownloadLinks } from '../../shared/downloads.js';
import {
  retryFormDraft, saveExtraDraft, wireExtraDraft, wireFormDraft,
} from '../../shared/inline_editor_back.js';

// FIX7-SCREENS: the local-edit and ref2 panels both ask what this
// computer can do when Media opens — one shared answer (in-flight
// plus a short window, so installing an engine still shows up on a
// later open) instead of two identical requests on a phone.
let capsCache = null;
function mediaCapabilities() {
  if (!capsCache || Date.now() - capsCache.at > 15000) {
    const promise = apiFetch('/media-edit/capabilities').then((r) => r.json());
    capsCache = { at: Date.now(), promise };
    promise.catch(() => { if (capsCache?.promise === promise) capsCache = null; });
  }
  return capsCache.promise;
}


// G4: gallery cards and announcements showed raw kind codes
// ("tts", "dub", "local_edit"); use the words the create form uses.
const KIND_LABELS = {
  tts: 'Text to speech', dub: 'Voice a script',
  transcribe: 'Transcribe audio', image: 'Generate image',
  video: 'Generate video', music: 'Generate music',
  audiobook: 'Audiobook', motion: 'Motion video',
  video_frames: 'Video frames', video_summary: 'Video summary',
  local_edit: 'Edit on this computer', fetch_url: 'Save from a link',
  storyboard_video: 'Storyboard film',
};
const kindLabel = (kind) => KIND_LABELS[kind] || String(kind || 'Media');

// H4: gallery chips showed raw status codes ("awaiting_approval",
// "succeeded"); say what state the job is in, plainly.
const STATUS_LABELS = {
  pending: 'Waiting', running: 'Working…',
  awaiting_approval: 'Waiting for your approval',
  succeeded: 'Done', failed: 'Failed', cancelled: 'Cancelled',
};
const statusLabel = (status) => STATUS_LABELS[status]
  || String(status || '').replaceAll('_', ' ');

// P24-UI17: validation marks and focuses the blamed field (the
// toast/status words stay); typing or picking a file clears it.
function markInvalid(field) {
  if (!field) return;
  field.setAttribute('aria-invalid', 'true');
  const clear = () => field.removeAttribute('aria-invalid');
  field.addEventListener('input', clear, { once: true });
  field.addEventListener('change', clear, { once: true });
  field.focus();
}

// REF-9 (D-REF-17): media-job tracking lives here, in the Track tab —
// creation and tracking in one surface. The Runs tab keeps only a
// labelled link to this tab.
export async function renderMediaTab(bodyEl, { initialTab = 'create' } = {}) {
  // P7-UI-2 prompt-first lane: composer panel first, gallery below.
  // The old Create/Track inner tab row is gone — tracking is the
  // gallery on the same surface. initialTab='track' scrolls to it.
  bodyEl.innerHTML = `
    <div class="sg-lane">
      <div data-media-panel="create"></div>
      <div data-media-panel="local-edit"></div>
      <div data-media-panel="ref2"></div>
      <div data-media-panel="track"></div>
    </div>`;
  const createPanel = bodyEl.querySelector('[data-media-panel="create"]');
  const trackPanel = bodyEl.querySelector('[data-media-panel="track"]');
  const goGallery = () => trackPanel.scrollIntoView({ block: 'start' });
  const goCreate = () => bodyEl.querySelector('#mjText')?.focus();
  renderCreatePanel(bodyEl, createPanel, goGallery);
  renderLocalEditPanel(bodyEl, bodyEl.querySelector('[data-media-panel="local-edit"]'), goGallery);
  renderRef2Panel(bodyEl, bodyEl.querySelector('[data-media-panel="ref2"]'), goGallery);
  renderTrackPanel(bodyEl, trackPanel, goCreate);
  loadJobs(bodyEl);
  if (initialTab === 'track') goGallery();
}

function renderCreatePanel(bodyEl, panel, goTrack) {
  panel.innerHTML = `
      <section class="sg-panel sg-prompt-panel">
        <div class="sg-panel-head"><h3 class="sg-panel-title">New media job</h3></div>
        <textarea id="mjText" name="text" class="sg-prompt-box" rows="3"
          placeholder="Describe it — a video, an image, music, text to voice, or a recording to write out as text…"
          aria-label="Media job input"></textarea>
        <div class="sg-prompt-row">
          <select id="mjKind" name="kind" class="provider-key-input" aria-label="Media job kind">
            <option value="tts">Text to speech</option>
            <option value="dub">Voice a script</option>
            <option value="transcribe">Transcribe audio</option>
            <option value="image">Generate image</option>
            <option value="video">Generate video</option>
            <option value="music">Generate music</option>
          </select>
          <button class="btn-primary" id="mjCreateBtn">Create job</button>
        </div>
        <div id="mjCreateStatus" class="settings-hint" role="status"></div>
      </section>`;
  const kindInput = panel.querySelector('#mjKind');
  const textInput = panel.querySelector('#mjText');
  const create = panel.querySelector('#mjCreateBtn');
  const status = panel.querySelector('#mjCreateStatus');
  // RM-D: one placeholder for every kind told the customer to
  // describe "a recording to write out as text", but Transcribe
  // needs the gallery code — typing words only earned a refusal
  // after pressing Create. Say what each kind needs up front.
  const KIND_PLACEHOLDERS = {
    tts: 'Type the words to speak…',
    dub: 'Type the script to voice…',
    transcribe: 'Paste the code shown under the recording in the gallery, e.g. mj-…',
    image: 'Describe the image…',
    video: 'Describe the video…',
    music: 'Describe the music…',
  };
  const syncKindPlaceholder = () => {
    textInput.placeholder = KIND_PLACEHOLDERS[kindInput.value]
      || 'Describe it…';
  };
  kindInput.addEventListener('change', syncKindPlaceholder);
  syncKindPlaceholder();
  const readDraft = () => JSON.stringify([kindInput.value, textInput.value]);
  let saved = readDraft();
  const syncDraft = () => setWorkspaceDraftStatus(bodyEl, readDraft() !== saved);
  kindInput.addEventListener('change', syncDraft);
  textInput.addEventListener('input', syncDraft);
  // RAAD: the media-job words (and kind) vanished on reload with
  // no warning. Keep them on this device, account-scoped like
  // chat drafts; nothing runs until Create job is pressed again.
  wireFormDraft(panel, 'media-job', {
    only: '#mjText, #mjKind',
    onRestore: () => { syncKindPlaceholder(); syncDraft(); },
  });

  // SG-0010: a media job keeps running server-side after its POST
  // returns 202, so the tab must keep warning about it until the job
  // reaches a terminal state (watchJob, module scope, polls until
  // then). A job paused for approval stays pending: it still needs
  // the user. Closing the tab never cancels the job: closeTabs()
  // only stops jobs-store jobs, and media jobs are deliberately not
  // registered there — the confirm says "leave submitted server
  // requests running", which is exactly what happens.

  create.addEventListener('click', async () => {
    if (create.disabled) return;
    const submitted = readDraft();
    const kind = kindInput.value;
    const text = textInput.value.trim();
    if (!text) {
      status.textContent = kind === 'transcribe' ? 'Paste the code shown under the recording in the gallery.' : 'Enter text or a prompt.';
      markInvalid(textInput);
      return;
    }
    // RX-B: over-long words met a generic server refusal that
    // named no limit. Name it here, words kept, nothing sent.
    const limit = ['image', 'video', 'music'].includes(kind) ? 2000 : 8000;
    if (kind !== 'transcribe' && text.length > limit) {
      status.textContent = `That is too long — this can be up to ${limit.toLocaleString()} characters, and this is ${text.length.toLocaleString()}. Shorten it, then create the job. Nothing was sent.`;
      markInvalid(textInput);
      return;
    }
    const payload = { kind };
    if (kind === 'transcribe') payload.media_id = text;
    else if (kind === 'image' || kind === 'video' || kind === 'music') payload.prompt = text;
    else payload.text = text;
    create.disabled = true;
    bodyEl.setAttribute('data-workspace-pending-action', '');
    status.textContent = 'Submitting job…';
    let createdJobId = null;
    try {
      const data = await (await apiPost('/media-jobs', payload)).json();
      if (!bodyEl.isConnected) return;
      createdJobId = data.id || null;
      saved = submitted;
      syncDraft();
      status.textContent = 'Started — watch it in the gallery below.';
      showToast({ type: 'success', title: 'Media job started' });
      loadJobs(bodyEl);
      // REF-9 (D-REF-17): creation and tracking share this surface —
      // a created job opens on the Track tab so the user watches it
      // where it lives, instead of staying on the form.
      goTrack();
      if (createdJobId) watchJob(bodyEl, status, createdJobId);
    } catch (err) {
      status.textContent = `Create failed: ${err?.message || String(err)}`;
    } finally {
      create.disabled = false;
      // Keep the pending marker while a created job is still running;
      // watchJob() clears it at a terminal state. Only a failed
      // submit (no job created) clears it here.
      if (!createdJobId) bodyEl.removeAttribute('data-workspace-pending-action');
    }
  });
}

// P16-CAPABILITY: everyday video/audio editing on this computer.
// No AI, no key, no cost — the system ffmpeg does the work and the
// files never leave this machine. When ffmpeg is missing the panel
// says so plainly and disables itself instead of failing later.
// Round W-C: every number box carried min=0 — volume change
// (backend range -24..24 dB) could not be stepped below 0, and
// a typed out-of-range or unreadable number was silently dropped
// so the server default ran instead of the person's number.
// Bounds below mirror backend/local_media_edit.py.
const LOCAL_EDIT_FIELDS = {
  video_trim: [['start_s', 'Start (seconds)', 0, 0], ['end_s', 'End (seconds, blank = to the end)', '', 0]],
  audio_trim: [['start_s', 'Start (seconds)', 0, 0], ['end_s', 'End (seconds, blank = to the end)', '', 0]],
  video_to_gif: [['start_s', 'Start (seconds)', 0, 0], ['end_s', 'End (seconds, max 60s of GIF)', 5, 0],
                 ['width', 'Width (pixels, 64–960)', 480, 64, 960], ['fps', 'Frames per second (1–24)', 12, 1, 24]],
  video_speed: [['speed', 'Speed (0.25 slow – 4 fast)', 2, 0.25, 4]],
  audio_speed: [['speed', 'Speed (0.25 slow – 4 fast)', 1.5, 0.25, 4]],
  video_shrink: [['max_height', 'Tallest picture (pixels, 144–1080)', 480, 144, 1080]],
  video_poster: [['at_s', 'Moment (seconds)', 1, 0]],
  audio_join: [['gap_s', 'Quiet gap between (seconds, up to 5)', 0.5, 0, 5]],
  audio_volume_fade: [['volume_db', 'Volume change (dB, −24 quieter to +24 louder)', 0, -24, 24],
                      ['fade_in_s', 'Fade in (seconds, up to 30)', 0, 0, 30],
                      ['fade_out_s', 'Fade out (seconds, up to 30)', 0, 0, 30]],
};
const LOCAL_EDIT_FORMAT_OPS = new Set(['video_extract_audio', 'audio_trim', 'audio_join',
  'audio_clean', 'audio_even_volume', 'audio_cut_silence', 'audio_speed', 'audio_volume_fade']);

function renderLocalEditPanel(bodyEl, panel, goTrack) {
  panel.innerHTML = `
      <section class="sg-panel">
        <div class="sg-panel-head"><h3 class="sg-panel-title">Edit video or audio on this computer</h3></div>
        <p class="settings-hint" data-le-note>Trim, join, make a GIF, clean up a voice
          recording and more. Runs here — no AI, no key, no cost, nothing leaves this machine.</p>
        <div class="sg-prompt-row">
          <select data-le-op class="provider-key-input" aria-label="Edit to do"></select>
        </div>
        <label class="settings-hint">Which media? Copy the code shown under it in the gallery below — several codes, separated by commas, to join them
          <input data-le-ids class="provider-key-input" type="text"
                 placeholder="e.g. mj-a1b2c3d4e5f6" aria-label="Media to edit, by its gallery code">
        </label>
        <div data-le-fields></div>
        <div class="sg-prompt-row">
          <label class="settings-hint" data-le-format-wrap hidden>Save sound as
            <select data-le-format class="provider-key-input" aria-label="Sound format">
              <option value="mp3">MP3 (smaller)</option><option value="wav">WAV (exact)</option>
            </select></label>
          <label class="settings-hint" data-le-fast-wrap hidden>
            <input data-le-fast type="checkbox"> Fast trim (cut may land on a nearby keyframe)</label>
          <button class="btn-primary" data-le-run>Edit on this computer</button>
        </div>
        <div data-le-status class="settings-hint" role="status"></div>
      </section>`;
  const opSel = panel.querySelector('[data-le-op]');
  const fieldsBox = panel.querySelector('[data-le-fields]');
  const status = panel.querySelector('[data-le-status]');
  const runBtn = panel.querySelector('[data-le-run]');
  // P40-UI33: switching the edit keeps each edit's typed values —
  // coming back finds your numbers, not the defaults.
  const fieldValues = {};
  let shownOp = '';
  const syncFields = () => {
    if (shownOp) {
      fieldValues[shownOp] = {};
      fieldsBox.querySelectorAll('[data-le-field]').forEach((input) => {
        fieldValues[shownOp][input.dataset.leField] = input.value;
      });
    }
    shownOp = opSel.value;
    const fields = LOCAL_EDIT_FIELDS[opSel.value] || [];
    fieldsBox.innerHTML = fields.map(([key, label, value, min, max]) =>
      `<label class="settings-hint">${escapeHtml(label)}
         <input class="provider-key-input" type="number" step="any" min="${min}"${max != null ? ` max="${max}"` : ''}
                data-le-field="${key}" data-le-label="${escapeHtml(label)}"
                data-le-min="${min}"${max != null ? ` data-le-max="${max}"` : ''}
                value="${escapeHtml(fieldValues[shownOp]?.[key] ?? value)}" aria-label="${escapeHtml(label)}">
       </label>`).join('');
    panel.querySelector('[data-le-format-wrap]').hidden = !LOCAL_EDIT_FORMAT_OPS.has(opSel.value);
    panel.querySelector('[data-le-fast-wrap]').hidden = opSel.value !== 'video_trim';
    const note = opSel.selectedOptions[0]?.dataset.note;
    if (note) status.textContent = note;
  };
  opSel.addEventListener('change', syncFields);
  // RAH-D: the numbers beside the kept edit pick/codes/format
  // (trim start/end, speed, …) reset on reload — fieldValues
  // only lived in memory. Keep them on this device, per edit,
  // account-scoped like the form draft below.
  fieldsBox.addEventListener('input', () => {
    if (!shownOp) return;
    fieldValues[shownOp] = {};
    fieldsBox.querySelectorAll('[data-le-field]').forEach((input) => {
      fieldValues[shownOp][input.dataset.leField] = input.value;
    });
    // RAU-D: numbers that could not be kept were silent —
    // they reset on reload unnamed (poster/motion twins).
    if (!saveExtraDraft('media-local-edit-fields', fieldValues)) {
      status.textContent = 'These edit numbers could not be kept '
        + 'on this device — they will reset on reload.';
    } else if (status.textContent.startsWith(
        'These edit numbers could not be kept')) {
      status.textContent = '';
    }
  });
  wireExtraDraft(panel, 'media-local-edit-fields', (saved) => {
    if (!saved || typeof saved !== 'object') return;
    for (const [op, values] of Object.entries(saved).slice(0, 40)) {
      if (!values || typeof values !== 'object') continue;
      fieldValues[op] = {};
      for (const [key, value] of Object.entries(values).slice(0, 20)) {
        if (typeof value === 'string' && value.length <= 40) {
          fieldValues[op][key] = value;
        }
      }
    }
    // Re-render the shown edit from the kept numbers without
    // capturing the on-screen defaults over them first.
    if (shownOp) { shownOp = ''; syncFields(); }
  });
  // RAE-D: edit pick/codes/format reset on reload beside the
  // kept media-job words. Keep them on this device; the
  // operation options load later, so that pick is held
  // pending and re-applied when capabilities arrive.
  const syncLeDraft = () => setWorkspaceDraftStatus(panel,
    panel.querySelector('[data-le-ids]').value.trim() !== ''
    || panel.querySelector('[data-le-format]').value !== 'mp3'
    || panel.querySelector('[data-le-fast]').checked,
    { warnOnUnload: false });
  panel.addEventListener('input', syncLeDraft);
  panel.addEventListener('change', syncLeDraft);
  wireFormDraft(panel, 'media-local-edit', {
    only: '[data-le-op], [data-le-ids], [data-le-format], '
      + '[data-le-fast]',
    onRestore: () => { syncFields(); syncLeDraft(); },
  });
  // P40-UI33: no operation is known yet, so Run cannot fire an empty
  // operation while capabilities load — or after they fail to load.
  runBtn.disabled = true;
  runBtn.title = 'Checking if editing on this computer is ready…';
  status.textContent = 'Checking if editing on this computer is ready…';
  mediaCapabilities().then((caps) => {
    if (!panel.isConnected) return;
    opSel.innerHTML = (caps.operations || []).map((op) =>
      `<option value="${escapeHtml(op.id)}" data-note="${escapeHtml(op.note)}">${escapeHtml(op.label)}</option>`).join('');
    if (!caps.available || !opSel.value) {
      runBtn.disabled = true;
      panel.querySelector('[data-le-note]').textContent = caps.note
        || 'Local editing is not available on this computer.';
    } else {
      runBtn.disabled = false;
      runBtn.title = '';
      status.textContent = '';
    }
    retryFormDraft(panel);
    syncFields();
  }).catch(() => {
    if (!panel.isConnected) return;
    runBtn.disabled = true;
    status.textContent = 'Could not check local editing on this computer, so this panel is paused. Reload the tab to try again.';
  });
  runBtn.addEventListener('click', async () => {
    if (runBtn.disabled) return;
    const mediaIds = panel.querySelector('[data-le-ids]').value
      .split(/[,\s]+/).map((v) => v.trim()).filter(Boolean);
    if (!mediaIds.length) { status.textContent = 'Paste the code of the media to edit — it is shown under each gallery item.'; markInvalid(panel.querySelector('[data-le-ids]')); return; }
    if (mediaIds.length > 20) { status.textContent = `That is ${mediaIds.length} codes — at most 20 can be edited together. Remove some, then try again. Nothing was started.`; markInvalid(panel.querySelector('[data-le-ids]')); return; }
    const editOptions = {};
    for (const input of fieldsBox.querySelectorAll('[data-le-field]')) {
      if (input.value === '') continue;
      const value = Number(input.value);
      const min = Number(input.dataset.leMin);
      const max = input.dataset.leMax == null
        ? null : Number(input.dataset.leMax);
      if (!Number.isFinite(value) || value < min
          || (max != null && value > max)) {
        status.textContent = max != null
          ? `${input.dataset.leLabel} must be between ${min} and ${max}. Nothing was started.`
          : `${input.dataset.leLabel} must be ${min} or more. Nothing was started.`;
        markInvalid(input);
        return;
      }
      editOptions[input.dataset.leField] = value;
    }
    if (LOCAL_EDIT_FORMAT_OPS.has(opSel.value)) {
      editOptions.format = panel.querySelector('[data-le-format]').value;
    }
    if (opSel.value === 'video_trim' && panel.querySelector('[data-le-fast]').checked) {
      editOptions.fast = true;
    }
    runBtn.disabled = true;
    bodyEl.setAttribute('data-workspace-pending-action', '');
    status.textContent = 'Editing on this computer…';
    let createdJobId = null;
    try {
      const data = await (await apiPost('/media-jobs', {
        kind: 'local_edit', operation: opSel.value,
        media_ids: mediaIds, edit_options: editOptions,
      })).json();
      if (!bodyEl.isConnected) return;
      createdJobId = data.id || null;
      status.textContent = 'Editing started — watch it in the gallery below.';
      showToast({ type: 'success', title: 'Local edit started' });
      loadJobs(bodyEl);
      goTrack();
      if (createdJobId) watchJob(bodyEl, status, createdJobId);
    } catch (err) {
      status.textContent = `Could not start: ${err?.message || String(err)}`;
    } finally {
      runBtn.disabled = !opSel.value;
      if (!createdJobId) bodyEl.removeAttribute('data-workspace-pending-action');
    }
  });
}


// Round T-C: the gallery used to stop silently at the newest
// 100 jobs — older work had no card, and search found its name
// but nothing to act on. Cards now page from the server
// (50 at a time, honest "Showing X of Y", Load more), and the
// search runs server-side over every job, so a match is always
// a real, actionable card.
const GALLERY_PAGE = 50;

function renderTrackPanel(bodyEl, panel, goCreate) {
  panel.innerHTML = `
      <section class="sg-panel" data-mj-gallery>
        <div class="sg-panel-head"><h3 class="sg-panel-title">Gallery</h3>
          <button class="btn-secondary btn-sm" type="button" data-mj-refresh-all >Refresh gallery</button>
        </div>
        <label class="settings-hint">Search history
          <input class="provider-key-input" type="search" data-media-history-q
                 placeholder="Prompt, kind, or status…" aria-label="Search media history">
        </label>
        <div data-media-history role="status"></div>
        <div id="mjList" class="sg-gallery"></div>
        <div data-mj-pager></div>
      </section>`;
  // RAG-D: the history search reset on reload beside the kept
  // job words. Keep it, and restore it into the list filter so
  // the first load already honours it.
  wireFormDraft(panel, 'media-history-search', {
    only: '[data-media-history-q]',
    onRestore: () => {
      const input = panel.querySelector('[data-media-history-q]');
      const list = panel.querySelector('#mjList');
      if (list) list.dataset.searchQ = input?.value.trim() || '';
      loadJobs(bodyEl, { reset: true });
    },
  });
  let historyTimer = null;
  panel.querySelector('[data-media-history-q]')?.addEventListener('input', (event) => {
    clearTimeout(historyTimer);
    const q = event.target.value.trim();
    // Debounced; loadJobs' load-version guard means a slow
    // earlier search never overwrites a newer one.
    historyTimer = setTimeout(() => {
      if (!panel.isConnected) return;
      const list = panel.querySelector('#mjList');
      if (list) list.dataset.searchQ = q;
      loadJobs(bodyEl, { reset: true });
    }, 300);
  });
  panel.addEventListener('click', (event) => {
    if (event.target.closest('[data-mj-create]')) goCreate();
    if (event.target.closest('[data-mj-retry]')) loadJobs(bodyEl);
    if (event.target.closest('[data-mj-refresh-all]')) loadJobs(bodyEl);
    if (event.target.closest('[data-mj-load-more]')) {
      loadJobs(bodyEl, { append: true });
    }
    if (event.target.closest('[data-mj-clear-search]')) {
      const input = panel.querySelector('[data-media-history-q]');
      if (input) {
        input.value = '';
        // RAG-D: tell the kept draft too, or the cleared
        // search resurrects on reload.
        input.dispatchEvent(new Event('input', { bubbles: true }));
        input.focus();
      }
      const list = panel.querySelector('#mjList');
      if (list) list.dataset.searchQ = '';
      loadJobs(bodyEl, { reset: true });
    }
  });
}

const TERMINAL_JOB_STATUSES = new Set(['succeeded', 'failed', 'cancelled']);

// SG-0033: announce a job outcome once, in the tab's persistent
// live region and as a global toast, so a screen-reader user hears
// the completion without watching the list. Announced only from
// watchJob — never from loadJobs, which also runs on Refresh and
// initial load. The text always names the job id and status so a
// repeated announcement is not suppressed as identical.
function announceJobOutcome(statusEl, jobId, kind, jobStatus, error) {
  const label = kind ? `${kindLabel(kind)} job ${jobId}` : `Media job ${jobId}`;
  let text;
  let type;
  let title;
  if (jobStatus === 'succeeded') {
    text = `${label} finished.`;
    type = 'success';
    title = 'Media job finished';
  } else if (jobStatus === 'failed') {
    text = error ? `${label} failed: ${error}` : `${label} failed.`;
    type = 'error';
    title = 'Media job failed';
  } else if (jobStatus === 'cancelled') {
    text = `${label} was cancelled. Anything already finished stays in the gallery.`;
    type = 'info';
    title = 'Media job cancelled';
  } else if (jobStatus === 'awaiting_approval') {
    text = `${label} is waiting for your approval.`;
    type = 'info';
    title = 'Media job waiting for your approval';
  } else {
    return;
  }
  if (statusEl) statusEl.textContent = text;
  showToast({ type, title, message: text });
}

// SG-0010 (see renderMediaTab): poll a job until a terminal state,
// announcing the outcome and clearing the pending marker then.
function watchJob(bodyEl, statusEl, jobId) {
  let approvalAnnounced = false;
  let jobEtag = null; // P51-PERF-MOBILE: unchanged job -> 304/0 B
  let pollInFlight = false;
  let failures = 0;
  let done = false;
  let delay = 2000;
  let timer = null;
  const schedule = () => { timer = setTimeout(poll, delay); };
  async function poll() {
    if (!bodyEl.isConnected) return;
    // P40-UI33 + P40-PERF: a hidden tab (phone locked, app switched) does not
    // poll; the job keeps running server-side and the next visible
    // poll announces the outcome. Slow polls never overlap.
    if (document.hidden || pollInFlight) { schedule(); return; }
    pollInFlight = true;
    try {
      const res = await apiFetch(`/media-jobs/${encodeURIComponent(jobId)}`, {
        headers: jobEtag ? { 'X-Sangam-If-None-Match': jobEtag } : {},
      });
      // 304 = job unchanged since the last poll: keep watching on
      // the same cadence, nothing to announce or re-render.
      const data = res.status === 304 ? null : await res.json();
      if (res.status !== 304) jobEtag = res.headers.get('etag') || jobEtag;
      failures = 0; delay = 2000;
      if (res.status === 304) {
        // unchanged; fall through to reschedule below
      } else if (!data || typeof data.status !== 'string') {
        // Cannot see a job status at all (e.g. a fixture list
        // response): treat as terminal so the marker cannot stick
        // forever. Nothing to announce without a status.
        done = true;
        if (bodyEl.isConnected) {
          bodyEl.removeAttribute('data-workspace-pending-action');
          loadJobs(bodyEl);
        }
      }
      if (data && data.status === 'awaiting_approval' && !approvalAnnounced) {
        // Paused for approval: not terminal — keep polling — but
        // announce once and re-render so the paused state is
        // visible in the list.
        approvalAnnounced = true;
        if (bodyEl.isConnected) {
          announceJobOutcome(statusEl, jobId, data.kind, data.status, data.error);
          loadJobs(bodyEl);
        }
      }
      if (data && TERMINAL_JOB_STATUSES.has(data.status)) {
        done = true;
        if (bodyEl.isConnected) {
          announceJobOutcome(statusEl, jobId, data.kind, data.status, data.error);
          bodyEl.removeAttribute('data-workspace-pending-action');
          loadJobs(bodyEl);
        }
      }
    } catch {
      // Transient poll failure: keep watching (backing off to 15s);
      // the marker stays until a poll proves the job finished.
      failures += 1;
      delay = Math.min(15000, 2000 * 2 ** failures);
    } finally {
      pollInFlight = false;
    }
    if (!done && bodyEl.isConnected) schedule();
  }
  schedule();
}

async function loadJobs(bodyEl, { append = false, reset = false } = {}) {
  const box = bodyEl.querySelector('#mjList');
  if (!box) return;
  if (append && box.dataset.loadingMore) return;
  const current = String(Number(box.dataset.loadVersion || '0') + 1);
  box.dataset.loadVersion = current;
  // SG-0033: capture focus before the wipe destroys the focused row,
  // so the re-render can restore it by job id — the list is
  // newest-first, so indexes shift when a job is added. The capture
  // is stashed on the list: a stale load that returns early leaves it
  // for the winning load to honour.
  if (box.contains(document.activeElement)) {
    const focusedRow = document.activeElement.closest('[data-job-id]');
    if (focusedRow) box.dataset.focusJobId = focusedRow.dataset.jobId;
    const buttons = [...box.querySelectorAll('.mj-refresh-btn')];
    box.dataset.focusJobIndex = String(Math.max(0, buttons.indexOf(document.activeElement)));
    box.dataset.restoreListFocus = '1';
  }
  // P40-UI33: a refresh keeps the shown jobs on screen (labelled if
  // it fails) instead of wiping to Loading / an error-only box.
  if (!box.dataset.hasJobs && !append) box.innerHTML = '<p class="settings-hint" role="status">Loading your media…</p>';
  const q = box.dataset.searchQ || '';
  const shownBefore = append
    ? box.querySelectorAll('[data-job-id].sg-card').length
    : Number(box.dataset.shown || '0');
  // A refresh keeps as many cards as the person had loaded;
  // a new search starts again from the first page.
  const target = append ? shownBefore + GALLERY_PAGE
    : reset ? GALLERY_PAGE
    : Math.max(GALLERY_PAGE, shownBefore);
  const pager = bodyEl.querySelector('[data-mj-pager]');
  if (append) {
    box.dataset.loadingMore = '1';
    const btn = pager?.querySelector('[data-mj-load-more]');
    if (btn) { btn.disabled = true; btn.textContent = 'Loading more…'; }
  }
  try {
    const jobs = [];
    let total = 0;
    let offset = append ? shownBefore : 0;
    while (offset < target) {
      const limit = Math.min(100, target - offset);
      const params = new URLSearchParams(
        { limit: String(limit), offset: String(offset) });
      if (q) params.set('q', q);
      const data = await (await apiFetch(
        `/media-jobs?${params}`)).json();
      if (!bodyEl.isConnected || box.dataset.loadVersion !== current) return;
      const page = data.jobs || [];
      jobs.push(...page);
      total = Number(data.total ?? jobs.length);
      offset += page.length;
      if (!page.length || offset >= total) break;
    }
    const shown = (append ? shownBefore : 0) + jobs.length;
    box.dataset.shown = String(shown);
    box.dataset.total = String(total);
    box.dataset.hasJobs = shown ? '1' : '';
    const historyBox = bodyEl.querySelector('[data-media-history]');
    if (historyBox) {
      historyBox.innerHTML = q && total
        ? `<p class="settings-hint">${plural(total, 'matching item')}:</p>`
        : '';
    }
    if (pager) {
      pager.innerHTML = total > shown
        ? `<p class="settings-hint" role="status">Showing ${shown} of ${plural(total, 'item')}${q ? ' matching your search' : ''}.</p>`
          + '<button class="btn-secondary btn-sm" type="button" data-mj-load-more '
          + `aria-label="Load more media items, showing ${shown} of ${total}">Load more</button>`
        : total > GALLERY_PAGE
          ? `<p class="settings-hint" role="status">Showing all ${plural(total, 'item')}${q ? ' matching your search' : ''}.</p>`
          : '';
    }
    if (!jobs.length && !append) {
      // REF-9 (principle 4): the empty state names the job, the one
      // action that fills it, and where that action lives — in the
      // empty state itself. One wording: the Runs mirror is gone.
      box.innerHTML = q
        ? '<div class="sg-empty"><p>No history matches that search.</p>'
          + '<div class="sg-empty-actions"><button class="btn-secondary btn-sm" type="button" data-mj-clear-search>Clear search</button></div></div>'
        : '<div class="sg-empty"><p>No media jobs yet. Your results will collect here.</p>'
          + '<div class="sg-empty-actions"><button class="btn-secondary btn-sm" type="button" data-mj-create>Create a media job</button></div></div>';
      restoreListFocus(bodyEl, box);
      // D-P4-A1-3: the early return below used to skip loadRecentJobs,
      // so "Recent jobs" stayed on "Loading…" forever on an account
      // with no jobs. The recent list loads on every path out of here.
      return;
    }
    const cardsHtml = jobs.map((j) => {
      const r = j.result || {};
      // Round S-B: cards named only the kind — two jobs of one
      // kind were indistinguishable, and approval was blind.
      // The words the user typed now name the card.
      const rawTitle = String(j.title || '').trim();
      const title = j.kind === 'local_edit' && /^[a-z_]+$/.test(rawTitle)
        ? rawTitle.replaceAll('_', ' ') : rawTitle;
      let resultHtml = title
        ? `<p class="settings-hint">${escapeHtml(title)}</p>` : '';
      // RAT-D: downloads carried no filename and landed under
      // the server path name; carry the card's own title, like
      // motion/poster/research downloads (own letters kept).
      const downloadName = (url, suffix = '') => {
        const base = String(title || kindLabel(j.kind)).trim()
          .replace(/[^\p{L}\p{M}\p{N}_-]+/gu, '-')
          .replace(/^-+|-+$/g, '').slice(0, 80).replace(/-+$/, '')
          || 'media-result';
        const ext = String(url || '').split(/[?#]/)[0]
          .match(/\.([A-Za-z0-9]{2,5})$/)?.[1];
        return `${base}${suffix}${ext ? `.${ext}` : ''}`;
      };
      if (j.status === 'awaiting_approval') {
        resultHtml += '<p class="settings-hint">This job is paused. Approve it to let it continue, or cancel it.</p>';
      }
      if (j.status === 'succeeded' && r.text) {
        resultHtml += `<p data-mj-result-text>${escapeHtml(r.text.slice(0, 300))}</p>`;
        // Round S-B: a long transcript ended mid-sentence with
        // no sign it was cut and no way to read the rest.
        if (r.text_truncated) {
          resultHtml += `<p class="settings-hint">Showing the first part of ${escapeHtml(String(r.text_length || ''))} characters. `
            + `<button class="btn-secondary btn-sm mj-full-text-btn" type="button" data-job-id="${escapeHtml(j.id)}">See the full text</button></p>`;
        }
      }
      // Round W-C: a Done card with no text, file or picture
      // showed a blank body — success with nothing to show and
      // no word why. Name it; a picture with no address showed
      // a broken-image box (below).
      const hasResult = Boolean(r.text || r.url
        || (Array.isArray(r.images) && r.images.some((im) => im?.url)));
      if (j.status === 'succeeded' && !hasResult) {
        resultHtml += '<p class="settings-hint">This finished, but Sangam has no result to show for it. Try again, or delete this card.</p>';
      }
      if (j.status === 'succeeded' && r.url) {
        // P16-CAPABILITY: render by the real type — a trimmed video
        // is a video player, a GIF/poster is a picture, sound is audio.
        const mime = r.mime_type || '';
        const resultName = escapeHtml(title || kindLabel(j.kind));
        if (mime.startsWith('video/')) resultHtml += `<video class="media-result-video" controls src="${escapeHtml(r.url)}" aria-label="Video result: ${resultName}"></video>`;
        else if (mime.startsWith('image/')) resultHtml += `<img src="${escapeHtml(r.url)}" alt="Picture result: ${resultName}" class="media-result-img">`;
        else resultHtml += `<audio class="media-result-audio" controls src="${escapeHtml(r.url)}" aria-label="Sound result: ${resultName}"></audio>`;
        if (r.operation_label) resultHtml += `<br>${escapeHtml(r.operation_label)} — done on this computer.`;
        if (r.note) resultHtml += `<br>${escapeHtml(r.note)}`;
        resultHtml += `<br><a class="media-download-link" href="${escapeHtml(r.url)}" download="${escapeHtml(downloadName(r.url))}" aria-label="Download result: ${escapeHtml(title || kindLabel(j.kind))}">Download result</a>`;
      }
      if (j.status === 'succeeded' && !r.url && Array.isArray(r.images)) {
        resultHtml += r.images.map((im, index) => im?.url
          ? `<img src="${escapeHtml(im.url)}" alt="Generated picture ${index + 1}: ${escapeHtml(title || kindLabel(j.kind))}" class="media-result-img">`
            + `<br><a class="media-download-link" href="${escapeHtml(im.url)}" download="${escapeHtml(downloadName(im.url, `-${index + 1}`))}" aria-label="Download picture ${index + 1}: ${escapeHtml(title || kindLabel(j.kind))}">Download picture</a>`
          : '<p class="settings-hint">One picture could not be shown — it has no file here. Try again.</p>').join('');
      }
      if (j.status === 'failed' && j.error) {
        const errorText = String(j.error);
        resultHtml += `<br>Error: ${escapeHtml(errorText.slice(0, 600))}`
          + (errorText.length > 600
            ? ' <span class="settings-hint">(the rest of this message was cut short here)</span>' : '');
      }
      if (j.status === 'cancelled') resultHtml += `<br>Cancelled. Anything already finished stays in the gallery.`;
      return `<article class="sg-card" data-job-id="${escapeHtml(j.id)}"><div class="sg-card-head"><strong>${escapeHtml(kindLabel(j.kind))}</strong><span class="kn-chip">${escapeHtml(statusLabel(j.status))}</span></div><div class="sg-card-body">${resultHtml}</div><div class="sg-card-foot"><span class="settings-hint">Code: <code>${escapeHtml(j.id)}</code>${r.media_id ? ` · copy this code to edit or transcribe the result` : ''}</span>
        ${j.status === 'awaiting_approval'
          ? `<button class="btn-primary btn-sm mj-approve-btn" type="button" data-job-id="${escapeHtml(j.id)}" aria-label="Approve and continue: ${escapeHtml(kindLabel(j.kind))} job ${escapeHtml(j.id)}">Approve and continue</button>` : ''}
        ${['pending', 'running', 'awaiting_approval'].includes(j.status)
          ? `<button class="btn-secondary btn-sm mj-cancel-btn" type="button" data-job-id="${escapeHtml(j.id)}" aria-label="Cancel ${escapeHtml(kindLabel(j.kind))} job ${escapeHtml(j.id)}">Cancel</button>` : ''}
        ${['failed', 'cancelled'].includes(j.status)
          ? `<button class="btn-secondary btn-sm mj-retry-btn" type="button" data-job-id="${escapeHtml(j.id)}" aria-label="Retry ${escapeHtml(kindLabel(j.kind))} job ${escapeHtml(j.id)}">Retry</button>` : ''}
        ${['succeeded', 'failed', 'cancelled'].includes(j.status)
          ? `<button class="btn-secondary btn-sm mj-delete-btn" type="button" data-job-id="${escapeHtml(j.id)}" aria-label="Delete ${escapeHtml(kindLabel(j.kind))} job ${escapeHtml(j.id)} from the gallery">Delete</button>` : ''}
        <button class="btn-secondary btn-sm mj-refresh-btn" type="button" data-job-id="${escapeHtml(j.id)}" aria-label="Refresh ${escapeHtml(kindLabel(j.kind))} job ${escapeHtml(j.id)}">Refresh</button></div></article>`;
    }).join('');
    if (append) box.insertAdjacentHTML('beforeend', cardsHtml);
    else box.innerHTML = cardsHtml;
    // RAJ-D: result/picture downloads refuse an error/empty
    // reply in plain words instead of saving it as the file.
    wireGuardedDownloadLinks(box, (message) => showToast(
      { type: 'error', title: 'Download failed', message }),
      (name) => showToast(
        { type: 'success', title: `Downloaded ${name}` }));
    box.querySelectorAll('.mj-refresh-btn:not([data-wired])').forEach((btn) => {
      btn.dataset.wired = '1';
      btn.addEventListener('click', () => loadJobs(bodyEl));
    });
    // Round S-B: one action at a time per card — Approve stayed
    // clickable beside a running Cancel (and the other way
    // round), so two opposite orders could race.
    const lockCard = (btn) => {
      const card = btn.closest('[data-job-id].sg-card');
      card?.querySelectorAll('button').forEach((b) => { b.disabled = true; });
      return () => {
        if (card?.isConnected) {
          card.querySelectorAll('button').forEach((b) => { b.disabled = false; });
        }
      };
    };
    box.querySelectorAll('.mj-full-text-btn:not([data-wired])').forEach((btn) => {
      btn.dataset.wired = '1';
      btn.addEventListener('click', async () => {
        if (btn.disabled) return;
        btn.disabled = true;
        btn.textContent = 'Loading the full text…';
        try {
          const data = await (await apiFetch(
            `/media-jobs/${encodeURIComponent(btn.dataset.jobId)}`)).json();
          const card = btn.closest('[data-job-id].sg-card');
          const holder = card?.querySelector('[data-mj-result-text]');
          if (holder && typeof data.result?.text === 'string') {
            holder.textContent = data.result.text;
            // Round W-C: removing the pressed button dropped
            // keyboard focus to the page top.
            holder.tabIndex = -1;
            btn.closest('p')?.remove();
            holder.focus({ preventScroll: true });
          } else {
            btn.disabled = false;
            btn.textContent = 'See the full text';
            showToast({ type: 'error', title: 'Could not load the full text' });
          }
        } catch (err) {
          btn.disabled = false;
          btn.textContent = 'See the full text';
          showToast({ type: 'error', title: 'Could not load the full text',
            message: err?.message || String(err) });
        }
      });
    });
    // SG-0379 (D-CR-11): a failed or cancelled job can start a fresh
    // attempt with the same kind + input; the original row stays as
    // the record. The retried job is watched like a fresh create.
    box.querySelectorAll('.mj-retry-btn:not([data-wired])').forEach((btn) => {
      btn.dataset.wired = '1';
      btn.addEventListener('click', async () => {
        if (btn.disabled) return;
        const unlock = lockCard(btn);
        bodyEl.setAttribute('data-workspace-pending-action', '');
        try {
          const data = await (await apiPost(`/media-jobs/${encodeURIComponent(btn.dataset.jobId)}/retry`, {})).json();
          if (!bodyEl.isConnected) return;
          showToast({ type: 'success', title: `Media job retried — new job ${data.id}` });
          await loadJobs(bodyEl);
          if (data.id) watchJob(bodyEl, bodyEl.querySelector('#mjCreateStatus'), data.id);
          else bodyEl.removeAttribute('data-workspace-pending-action');
        } catch (err) {
          if (bodyEl.isConnected) {
            showToast({ type: 'error', title: 'Could not retry the media job', message: err?.message || String(err) });
            bodyEl.removeAttribute('data-workspace-pending-action');
          }
        } finally {
          unlock();
        }
      });
    });
    // H4: the gallery had no way to approve, cancel or delete a
    // job — an approval-paused job announced itself and then
    // stranded the person here.
    box.querySelectorAll('.mj-approve-btn:not([data-wired]), .mj-cancel-btn:not([data-wired])').forEach((btn) => {
      btn.dataset.wired = '1';
      btn.addEventListener('click', async () => {
        if (btn.disabled) return;
        const approve = btn.classList.contains('mj-approve-btn');
        const unlock = lockCard(btn);
        try {
          await apiPost(`/media-jobs/${encodeURIComponent(btn.dataset.jobId)}/${approve ? 'approve' : 'cancel'}`, {});
          showToast({ type: 'success',
            title: approve ? 'Approved — the job continues' : 'Cancelling the job' });
          await loadJobs(bodyEl);
          if (approve) watchJob(bodyEl, bodyEl.querySelector('#mjCreateStatus'), btn.dataset.jobId);
        } catch (err) {
          showToast({ type: 'error',
            title: approve ? 'Could not approve the job' : 'Could not cancel the job',
            message: err?.message || String(err) });
          unlock();
        }
      });
    });
    box.querySelectorAll('.mj-delete-btn:not([data-wired])').forEach((btn) => {
      btn.dataset.wired = '1';
      btn.addEventListener('click', async () => {
        if (btn.disabled) return;
        // RAS judge: guard before the confirm — a
        // double-click opened a second confirm (studio twin).
        btn.disabled = true;
        const approved = await showConfirmDialog({
          title: 'Delete this from the gallery?',
          message: 'You can undo this straight after deleting. The result file stays on this computer; only this gallery card goes.',
          confirmLabel: 'Delete',
        });
        if (!approved) { btn.disabled = false; return; }
        const unlock = lockCard(btn);
        try {
          const deleted = await (await apiFetch(
            `/media-jobs/${encodeURIComponent(btn.dataset.jobId)}`,
            { method: 'DELETE' })).json().catch(() => ({}));
          showToast({ type: 'success', title: 'Deleted from the gallery',
            ...(deleted.undo_journal_id ? {} : { message: 'It was too large to keep an undo copy.' }),
            ...(deleted.undo_journal_id ? { action: { label: 'Undo', run: async () => {
              try {
                const result = await (await apiFetch(
                  `/undo/${encodeURIComponent(deleted.undo_journal_id)}`,
                  { method: 'POST', headers: { 'Content-Type': 'application/json' },
                    body: '{}' })).json();
                showToast({ type: 'success', title: 'Undone',
                  message: result.message || '' });
                await loadJobs(bodyEl);
              } catch (err) {
                showToast({ type: 'error', title: 'Could not undo',
                  message: err?.message });
              }
            } } } : {}) });
          await loadJobs(bodyEl);
        } catch (err) {
          showToast({ type: 'error', title: 'Delete failed',
            message: err?.message || String(err) });
          unlock();
        }
      });
    });
    if (!append) restoreListFocus(bodyEl, box);
  } catch {
    if (bodyEl.isConnected && box.dataset.loadVersion === current && append) {
      const pagerEl = bodyEl.querySelector('[data-mj-pager]');
      if (pagerEl) {
        pagerEl.innerHTML = '<p class="settings-hint" role="status">Could not load more — the items above are still here. '
          + '<button class="btn-secondary btn-sm" type="button" data-mj-load-more aria-label="Try again to load more media items">Try again</button></p>';
      }
    } else if (bodyEl.isConnected && box.dataset.loadVersion === current) {
      if (box.dataset.hasJobs) {
        box.querySelector('[data-mj-stale]')?.remove();
        box.insertAdjacentHTML('afterbegin',
          '<p class="settings-hint" data-mj-stale>Could not refresh — the jobs below may be out of date. '
          + '<button class="btn-secondary btn-sm" type="button" data-mj-retry aria-label="Retry loading your media">Retry</button></p>');
      } else {
        box.innerHTML = '<p class="settings-hint">Could not load media jobs.</p>'
          + '<button class="btn-secondary btn-sm" type="button" data-mj-retry aria-label="Retry loading your media">Retry</button>';
      }
      restoreListFocus(bodyEl, box);
    }
  } finally {
    delete box.dataset.loadingMore;
  }
}

// SG-0033: after a list re-render, return focus to the same job's
// Refresh control by job id, falling back to the same index (clamped)
// when that job is gone, and to the Create button when the list has
// no focusable row. Only restores focus the wipe itself dropped — if
// the user has already moved on, focus stays where they put it.
function restoreListFocus(bodyEl, box) {
  if (box.dataset.restoreListFocus !== '1') return;
  delete box.dataset.restoreListFocus;
  const jobId = box.dataset.focusJobId;
  const index = Number(box.dataset.focusJobIndex || '0');
  delete box.dataset.focusJobId;
  delete box.dataset.focusJobIndex;
  if (document.activeElement !== document.body) return;
  const buttons = [...box.querySelectorAll('.mj-refresh-btn')];
  const target = (jobId && buttons.find((b) => b.dataset.jobId === jobId))
    || buttons[Math.min(Math.max(index, 0), buttons.length - 1)]
    || bodyEl.querySelector('#mjCreateBtn');
  target?.focus({ preventScroll: true });
}

// P16-REF2: save from a link + storyboard film. Both run on this
// computer; when a tool is missing the panel says so plainly and
// disables that half instead of failing later. No names/branding.
function renderRef2Panel(bodyEl, panel, goTrack) {
  panel.innerHTML = `
      <section class="sg-panel">
        <div class="sg-panel-head"><h3 class="sg-panel-title">Save from a link, or make a storyboard film</h3></div>
        <h4 class="sg-subhead">Save from a link</h4>
        <p class="settings-hint" data-r2-fetch-note>Checking this computer…</p>
        <label class="settings-hint">Link to a video or audio page
          <input data-r2-url class="provider-key-input" type="url"
                 placeholder="https://…" aria-label="Link to save from">
        </label>
        <div class="sg-prompt-row">
          <label class="settings-hint">Save
            <select data-r2-mode class="provider-key-input" aria-label="Save video or audio only">
              <option value="video">Video</option><option value="audio">Audio only</option>
            </select></label>
          <label class="settings-hint">Tallest picture
            <select data-r2-height class="provider-key-input" aria-label="Tallest picture">
              <option value="360">360p</option><option value="480">480p</option>
              <option value="720" selected>720p</option><option value="1080">1080p</option>
            </select></label>
          <button class="btn-primary" data-r2-fetch>Save on this computer</button>
        </div>
        <h4 class="sg-subhead">Storyboard film</h4>
        <p class="settings-hint" data-r2-story-note></p>
        <label class="settings-hint">Storyboard — one scene per line: Title | words | seconds
          <textarea data-r2-scenes class="sg-prompt-box" rows="4"
            placeholder="Welcome | A calm start. | 3&#10;The idea | One thing at a time. | 4"
            aria-label="Storyboard scenes"></textarea>
        </label>
        <div class="sg-prompt-row">
          <button class="btn-primary" data-r2-story>Make the film here</button>
        </div>
        <div data-r2-status class="settings-hint" role="status"></div>
      </section>`;
  const status = panel.querySelector('[data-r2-status]');
  const fetchBtn = panel.querySelector('[data-r2-fetch]');
  // RAE-D: link/mode/height/storyboard words reset on reload
  // beside the kept media-job words — keep them on this device.
  const syncR2Draft = () => setWorkspaceDraftStatus(panel,
    panel.querySelector('[data-r2-url]').value.trim() !== ''
    || panel.querySelector('[data-r2-scenes]').value.trim() !== ''
    || panel.querySelector('[data-r2-mode]').value !== 'video'
    || panel.querySelector('[data-r2-height]').value !== '720',
    { warnOnUnload: false });
  panel.addEventListener('input', syncR2Draft);
  panel.addEventListener('change', syncR2Draft);
  wireFormDraft(panel, 'media-ref2', {
    only: '[data-r2-url], [data-r2-mode], [data-r2-height], '
      + '[data-r2-scenes]',
    onRestore: syncR2Draft,
  });
  const storyBtn = panel.querySelector('[data-r2-story]');
  mediaCapabilities().then((caps) => {
    if (!panel.isConnected) return;
    panel.querySelector('[data-r2-fetch-note]').textContent =
      caps.fetch_url?.note || '';
    fetchBtn.disabled = !caps.fetch_url?.available;
    fetchBtn.title = fetchBtn.disabled ? (caps.fetch_url?.note || 'Saving from a link is not available on this computer') : '';
    if (fetchBtn.disabled) fetchBtn.dataset.capsOff = '1';
    panel.querySelector('[data-r2-story-note]').textContent =
      caps.storyboard_video?.note || '';
    storyBtn.disabled = !caps.storyboard_video?.available;
    storyBtn.title = storyBtn.disabled ? (caps.storyboard_video?.note || 'Making a storyboard film is not available on this computer') : '';
    if (storyBtn.disabled) storyBtn.dataset.capsOff = '1';
  }).catch(() => {
    if (panel.isConnected) status.textContent = 'Could not check this computer.';
  });
  let ref2Busy = false;
  const submit = async (payload, label) => {
    // P40-UI33: one job at a time from this panel — a double-click or
    // the sibling button cannot start (and spend on) a second job.
    if (ref2Busy) return;
    ref2Busy = true;
    fetchBtn.disabled = storyBtn.disabled = true;
    bodyEl.setAttribute('data-workspace-pending-action', '');
    status.textContent = label;
    let jobId = null;
    try {
      const data = await (await apiPost('/media-jobs', payload)).json();
      if (!bodyEl.isConnected) return;
      jobId = data.id || null;
      status.textContent = 'Started — watch it in the gallery below.';
      loadJobs(bodyEl); goTrack();
      if (jobId) watchJob(bodyEl, status, jobId);
    } catch (err) {
      status.textContent = `Could not start: ${err?.message || String(err)}`;
    } finally {
      ref2Busy = false;
      // Buttons return only if capabilities allowed them in the first
      // place (their note says why when they stay disabled).
      if (!fetchBtn.dataset.capsOff) fetchBtn.disabled = false;
      if (!storyBtn.dataset.capsOff) storyBtn.disabled = false;
      if (!jobId) bodyEl.removeAttribute('data-workspace-pending-action');
    }
  };
  fetchBtn.addEventListener('click', () => {
    const url = panel.querySelector('[data-r2-url]').value.trim();
    if (!url) { status.textContent = 'Paste a link first.'; markInvalid(panel.querySelector('[data-r2-url]')); return; }
    if (url.length > 2000 || /\s/.test(url)
        || !/^https?:\/\//i.test(url)) {
      status.textContent = 'Paste one complete link starting with http:// or https://, with no spaces. Nothing was started.';
      markInvalid(panel.querySelector('[data-r2-url]'));
      return;
    }
    submit({ kind: 'fetch_url', url,
             fetch_mode: panel.querySelector('[data-r2-mode]').value,
             max_height: Number(panel.querySelector('[data-r2-height]').value) },
           'Saving on this computer…');
  });
  storyBtn.addEventListener('click', () => {
    // RX-B: the old split silently dropped everything after
    // the third '|' and turned a bad/zero seconds value into
    // 3. Words may contain '|' — only the last part is the
    // seconds, and it must be a number from 1 to 30, named
    // by scene. Title/words over the film's limits refuse
    // plainly instead of being cut in the render.
    const lines = panel.querySelector('[data-r2-scenes]').value
      .split('\n').map((l) => l.trim()).filter(Boolean);
    if (!lines.length) { status.textContent = 'Write at least one scene.'; markInvalid(panel.querySelector('[data-r2-scenes]')); return; }
    if (lines.length > 30) {
      status.textContent = `That is ${lines.length} scenes — one film can have at most 30. Remove some, then try again. Nothing was started.`;
      markInvalid(panel.querySelector('[data-r2-scenes]'));
      return;
    }
    const scenes = [];
    for (const [index, line] of lines.entries()) {
      const parts = line.split('|').map((v) => v.trim());
      const title = parts[0] || '';
      let body = '';
      let seconds = 3;
      if (parts.length === 2) {
        body = parts[1];
      } else if (parts.length >= 3) {
        const last = parts.at(-1);
        seconds = Number(last);
        if (!last || !Number.isFinite(seconds)
            || seconds < 1 || seconds > 30) {
          status.textContent = `Scene ${index + 1} must last 1 to 30 seconds — write it as: Title | words | seconds. Nothing was started.`;
          markInvalid(panel.querySelector('[data-r2-scenes]'));
          return;
        }
        body = parts.slice(1, -1).join(' | ');
      }
      if (title.length > 120 || body.length > 600) {
        status.textContent = `Scene ${index + 1} is too long — a title can be up to 120 characters and the words up to 600, so nothing is cut from the film. Shorten it, then try again. Nothing was started.`;
        markInvalid(panel.querySelector('[data-r2-scenes]'));
        return;
      }
      scenes.push({ title, body, seconds });
    }
    submit({ kind: 'storyboard_video', scenes, title: 'storyboard' },
           'Making the film on this computer…');
  });
}
