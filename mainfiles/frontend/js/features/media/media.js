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
import { escapeHtml, setWorkspaceDraftStatus } from '../../shared/utils.js';
import { showToast } from '../../shared/toast.js';
import { showToolSection } from '../tabs/tabs.js';

console.log('[Module] media.js loaded');

export async function renderMediaTab(bodyEl) {
  bodyEl.innerHTML = `
    <div class="library">
      <h2>Media jobs</h2>
      <p class="settings-hint">Long media work runs as a background job: create it, watch it in this list and in the Runs centre, and collect the result when it finishes.</p>
      <section>
        <h3>Create media job</h3>
        <div class="kn-mem-controls">
          <select id="mjKind" class="provider-key-input" aria-label="Media job kind">
            <option value="tts">Text to speech</option>
            <option value="dub">Voice a script (subtitles are in Studio)</option>
            <option value="transcribe">Transcribe audio</option>
            <option value="image">Generate image</option>
          </select>
          <input type="text" id="mjText" class="provider-key-input" placeholder="Text, prompt, or audio media id…" aria-label="Media job input" style="flex:1">
          <button class="btn-secondary" id="mjCreateBtn">Create job</button>
        </div>
        <div id="mjCreateStatus" class="settings-hint" role="status"></div>
      </section>
      <section>
        <h3>Jobs</h3>
        <p class="settings-hint"><button class="btn-secondary btn-sm" type="button" id="mjActivityLink">Track all jobs in Work → Activity</button> Creation stays here; tracking lives in Activity.</p>
        <div id="mjList" class="kn-mem-list"></div>
      </section>
    </div>`;

  bodyEl.querySelector('#mjActivityLink').addEventListener('click', () => {
    showToolSection('work', 'activity');
  });

  const kindInput = bodyEl.querySelector('#mjKind');
  const textInput = bodyEl.querySelector('#mjText');
  const create = bodyEl.querySelector('#mjCreateBtn');
  const status = bodyEl.querySelector('#mjCreateStatus');
  const readDraft = () => JSON.stringify([kindInput.value, textInput.value]);
  let saved = readDraft();
  const syncDraft = () => setWorkspaceDraftStatus(bodyEl, readDraft() !== saved);
  kindInput.addEventListener('change', syncDraft);
  textInput.addEventListener('input', syncDraft);

  // SG-0010: a media job keeps running server-side after its POST
  // returns 202, so the tab must keep warning about it until the job
  // reaches a terminal state. Poll the created job and clear the
  // pending marker only then (succeeded / failed). A job paused for
  // approval stays pending: it still needs the user. If the poll
  // cannot see a job status at all (e.g. a fixture list response),
  // treat that as terminal so the marker cannot stick forever.
  // Closing the tab never cancels the job: closeTabs() only stops
  // jobs-store jobs, and media jobs are deliberately not registered
  // there — the confirm says "leave submitted server requests
  // running", which is exactly what happens.
  const TERMINAL_JOB_STATUSES = new Set(['succeeded', 'failed']);
  function watchJob(jobId) {
    const timer = setInterval(async () => {
      if (!bodyEl.isConnected) { clearInterval(timer); return; }
      try {
        const data = await (await apiFetch(`/media-jobs/${encodeURIComponent(jobId)}`)).json();
        if (!data || typeof data.status !== 'string' || TERMINAL_JOB_STATUSES.has(data.status)) {
          clearInterval(timer);
          if (bodyEl.isConnected) {
            bodyEl.removeAttribute('data-workspace-pending-action');
            loadJobs(bodyEl);
          }
        }
      } catch {
        // Transient poll failure: keep watching; the marker stays
        // until a later poll proves the job finished.
      }
    }, 2000);
  }

  create.addEventListener('click', async () => {
    if (create.disabled) return;
    const submitted = readDraft();
    const kind = kindInput.value;
    const text = textInput.value.trim();
    if (!text) {
      status.textContent = kind === 'transcribe' ? 'Enter an audio media ID.' : 'Enter text or a prompt.';
      textInput.focus();
      return;
    }
    const payload = { kind };
    if (kind === 'transcribe') payload.media_id = text;
    else if (kind === 'image') payload.prompt = text;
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
      status.textContent = `Job ${data.id} created (${data.status}).`;
      showToast({ type: 'success', title: 'Media job created' });
      loadJobs(bodyEl);
      if (createdJobId) watchJob(createdJobId);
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

  loadJobs(bodyEl);
}

async function loadJobs(bodyEl) {
  const box = bodyEl.querySelector('#mjList');
  const current = String(Number(box.dataset.loadVersion || '0') + 1);
  box.dataset.loadVersion = current;
  box.innerHTML = '<p class="settings-hint">Loading…</p>';
  try {
    const data = await (await apiFetch('/media-jobs')).json();
    if (!bodyEl.isConnected || box.dataset.loadVersion !== current) return;
    const jobs = data.jobs || [];
    if (!jobs.length) {
      box.innerHTML = '<p class="settings-hint">No media jobs yet.</p>';
      return;
    }
    box.innerHTML = jobs.map((j) => {
      const r = j.result || {};
      let resultHtml = '';
      if (j.status === 'succeeded' && r.text) resultHtml = `<br>${escapeHtml(r.text.slice(0, 300))}`;
      if (j.status === 'succeeded' && r.url) resultHtml = `<br><audio controls src="${escapeHtml(r.url)}"></audio>`;
      if (j.status === 'succeeded' && r.images) resultHtml = r.images.map((im) => `<br><img src="${escapeHtml(im.url || '')}" alt="Generated image" style="max-width:240px">`).join('');
      if (j.status === 'failed' && j.error) resultHtml = `<br>Error: ${escapeHtml(j.error.slice(0, 200))}`;
      return `<div class="kn-mem"><span class="kn-mem-content"><strong>${escapeHtml(j.kind)}</strong> · ${escapeHtml(j.status)}${resultHtml}</span>
        <button class="btn-secondary mj-refresh-btn">Refresh</button></div>`;
    }).join('');
    box.querySelectorAll('.mj-refresh-btn').forEach((btn) => {
      btn.addEventListener('click', () => loadJobs(bodyEl));
    });
  } catch {
    if (bodyEl.isConnected && box.dataset.loadVersion === current) {
      box.innerHTML = '<p class="settings-hint">Could not load media jobs.</p>';
    }
  }
}
