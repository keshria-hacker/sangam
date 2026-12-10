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
import { wireSectionTabs } from '../../shared/section_tabs.js';

console.log('[Module] media.js loaded');

// REF-9 (D-REF-17): media-job tracking lives here, in the Track tab —
// creation and tracking in one surface. The Runs tab keeps only a
// labelled link to this tab.
export async function renderMediaTab(bodyEl, { initialTab = 'create' } = {}) {
  bodyEl.innerHTML = `
    <div class="library">
      <h2>Media jobs</h2>
      <p class="settings-hint">Long media work runs as a background job — start one below, watch it under Track, and collect the result when it finishes.</p>
      <div class="library-tabs" role="tablist" aria-label="Media job sections">
        <button class="library-tab${initialTab === 'create' ? ' active' : ''}" role="tab"
          data-mediatab="create" aria-selected="${initialTab === 'create'}">Create</button>
        <button class="library-tab${initialTab === 'track' ? ' active' : ''}" role="tab"
          data-mediatab="track" aria-selected="${initialTab === 'track'}">Track</button>
      </div>
      <div id="mjTabHost"></div>
    </div>`;

  const host = bodyEl.querySelector('#mjTabHost');
  const panels = new Map();
  const show = (id) => {
    tabs.select(id);
    if (id === 'track' && panels.has('track')) loadJobs(bodyEl);
    return panels.get(id);
  };
  const tabs = wireSectionTabs(bodyEl.querySelector('[role="tablist"]'), host, 'mediatab', show);
  const createPanel = document.createElement('div');
  createPanel.dataset.mediaPanel = 'create';
  tabs.panel('create').append(createPanel);
  panels.set('create', createPanel);
  const trackPanel = document.createElement('div');
  trackPanel.dataset.mediaPanel = 'track';
  tabs.panel('track').append(trackPanel);
  panels.set('track', trackPanel);
  renderCreatePanel(bodyEl, createPanel, () => tabs.select('track'));
  renderTrackPanel(bodyEl, trackPanel, () => tabs.select('create'));
  if (initialTab === 'track') {
    tabs.select('track');
    loadJobs(bodyEl);
  } else {
    loadJobs(bodyEl);
  }
}

function renderCreatePanel(bodyEl, panel, goTrack) {
  panel.innerHTML = `
      <section>
        <h3>Create media job</h3>
        <div class="kn-mem-controls">
          <select id="mjKind" class="provider-key-input" aria-label="Media job kind">
            <option value="tts">Text to speech</option>
            <option value="dub">Voice a script (subtitles are in Pipeline)</option>
            <option value="transcribe">Transcribe audio</option>
            <option value="image">Generate image</option>
          </select>
          <input type="text" id="mjText" class="provider-key-input flex-1" placeholder="Text, prompt, or audio media id…" aria-label="Media job input">
          <button class="btn-secondary" id="mjCreateBtn">Create job</button>
        </div>
        <div id="mjCreateStatus" class="settings-hint" role="status"></div>
      </section>
      <section>
        <h3>Recent jobs</h3>
        <div id="mjRecentList" class="kn-mem-list"><p class="settings-hint">Loading…</p></div>
        <button class="btn-secondary btn-sm" type="button" data-mj-track>See all jobs in Track</button>
      </section>`;

  panel.querySelector('[data-mj-track]')?.addEventListener('click', () => goTrack());
  // D-P4-A1-3: the recent-list error state carries a Retry button; it is
  // re-created on every loadRecentJobs render, so the click is delegated.
  panel.addEventListener('click', (event) => {
    if (event.target.closest('[data-mj-recent-retry]')) loadJobs(bodyEl);
  });

  const kindInput = panel.querySelector('#mjKind');
  const textInput = panel.querySelector('#mjText');
  const create = panel.querySelector('#mjCreateBtn');
  const status = panel.querySelector('#mjCreateStatus');
  const readDraft = () => JSON.stringify([kindInput.value, textInput.value]);
  let saved = readDraft();
  const syncDraft = () => setWorkspaceDraftStatus(bodyEl, readDraft() !== saved);
  kindInput.addEventListener('change', syncDraft);
  textInput.addEventListener('input', syncDraft);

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

function renderTrackPanel(bodyEl, panel, goCreate) {
  panel.innerHTML = `
      <section>
        <h3>Jobs</h3>
        <div id="mjList" class="kn-mem-list"></div>
      </section>`;
  // The empty state (rendered by loadJobs) carries its own action —
  // a button back to the Create tab. It is re-created on every list
  // render, so the click is handled by delegation on the panel.
  // D-P4-A1-3: same delegation serves the error state's Retry button.
  panel.addEventListener('click', (event) => {
    if (event.target.closest('[data-mj-create]')) goCreate();
    if (event.target.closest('[data-mj-retry]')) loadJobs(bodyEl);
  });
}

const TERMINAL_JOB_STATUSES = new Set(['succeeded', 'failed']);

// SG-0033: announce a job outcome once, in the tab's persistent
// live region and as a global toast, so a screen-reader user hears
// the completion without watching the list. Announced only from
// watchJob — never from loadJobs, which also runs on Refresh and
// initial load. The text always names the job id and status so a
// repeated announcement is not suppressed as identical.
function announceJobOutcome(statusEl, jobId, kind, jobStatus, error) {
  const label = kind ? `${kind} job ${jobId}` : `Job ${jobId}`;
  let text;
  let type;
  let title;
  if (jobStatus === 'succeeded') {
    text = `${label} succeeded.`;
    type = 'success';
    title = 'Media job finished';
  } else if (jobStatus === 'failed') {
    text = error ? `${label} failed: ${error}` : `${label} failed.`;
    type = 'error';
    title = 'Media job failed';
  } else if (jobStatus === 'awaiting_approval') {
    text = `${label} is awaiting approval.`;
    type = 'info';
    title = 'Media job awaiting approval';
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
  const timer = setInterval(async () => {
    if (!bodyEl.isConnected) { clearInterval(timer); return; }
    try {
      const data = await (await apiFetch(`/media-jobs/${encodeURIComponent(jobId)}`)).json();
      if (!data || typeof data.status !== 'string') {
        // Cannot see a job status at all (e.g. a fixture list
        // response): treat as terminal so the marker cannot stick
        // forever. Nothing to announce without a status.
        clearInterval(timer);
        if (bodyEl.isConnected) {
          bodyEl.removeAttribute('data-workspace-pending-action');
          loadJobs(bodyEl);
        }
        return;
      }
      if (data.status === 'awaiting_approval' && !approvalAnnounced) {
        // Paused for approval: not terminal — keep polling — but
        // announce once and re-render so the paused state is
        // visible in the list.
        approvalAnnounced = true;
        if (bodyEl.isConnected) {
          announceJobOutcome(statusEl, jobId, data.kind, data.status, data.error);
          loadJobs(bodyEl);
        }
        return;
      }
      if (TERMINAL_JOB_STATUSES.has(data.status)) {
        clearInterval(timer);
        if (bodyEl.isConnected) {
          announceJobOutcome(statusEl, jobId, data.kind, data.status, data.error);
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

// D-POL-2 (R-53): the Create sub-tab shows the existing jobs too,
// as a compact read-only list - the Track tab keeps the full list
// with Retry/Refresh. Refreshed whenever loadJobs runs.
async function loadRecentJobs(bodyEl) {
  const box = bodyEl.querySelector('#mjRecentList');
  if (!box || !box.isConnected) return;
  try {
    const data = await (await apiFetch('/media-jobs')).json();
    const jobs = (data.jobs || []).slice(0, 5);
    if (!jobs.length) {
      box.innerHTML = '<p class="settings-hint">No media jobs yet.</p>';
      return;
    }
    box.innerHTML = jobs.map((j) => `<div class="kn-mem"><span class="kn-mem-content"><strong>${escapeHtml(j.kind)}</strong> · ${escapeHtml(j.status)}</span></div>`).join('');
  } catch {
    if (box.isConnected) box.innerHTML = '<p class="settings-hint">Could not load recent jobs.</p>'
      + '<button class="btn-secondary btn-sm" type="button" data-mj-recent-retry>Retry</button>';
  }
}

async function loadJobs(bodyEl) {
  const box = bodyEl.querySelector('#mjList');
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
  box.innerHTML = '<p class="settings-hint">Loading…</p>';
  try {
    const data = await (await apiFetch('/media-jobs')).json();
    if (!bodyEl.isConnected || box.dataset.loadVersion !== current) return;
    const jobs = data.jobs || [];
    if (!jobs.length) {
      // REF-9 (principle 4): the empty state names the job, the one
      // action that fills it, and where that action lives — in the
      // empty state itself. One wording: the Runs mirror is gone.
      box.innerHTML = '<p class="settings-hint">No media jobs yet — create one in the Create tab.</p>'
        + '<button class="btn-primary btn-sm" type="button" data-mj-create>Create a media job</button>';
      restoreListFocus(bodyEl, box);
      // D-P4-A1-3: the early return below used to skip loadRecentJobs,
      // so "Recent jobs" stayed on "Loading…" forever on an account
      // with no jobs. The recent list loads on every path out of here.
      void loadRecentJobs(bodyEl);
      return;
    }
    box.innerHTML = jobs.map((j) => {
      const r = j.result || {};
      let resultHtml = '';
      if (j.status === 'succeeded' && r.text) resultHtml = `<br>${escapeHtml(r.text.slice(0, 300))}`;
      if (j.status === 'succeeded' && r.url) resultHtml = `<br><audio controls src="${escapeHtml(r.url)}"></audio>`;
      if (j.status === 'succeeded' && r.images) resultHtml = r.images.map((im) => `<br><img src="${escapeHtml(im.url || '')}" alt="Generated image" class="media-result-img">`).join('');
      if (j.status === 'failed' && j.error) resultHtml = `<br>Error: ${escapeHtml(j.error.slice(0, 200))}`;
      if (j.status === 'cancelled') resultHtml = `<br>Cancelled — completed work was kept.`;
      return `<div class="kn-mem" data-job-id="${escapeHtml(j.id)}"><span class="kn-mem-content"><strong>${escapeHtml(j.kind)}</strong> · ${escapeHtml(j.status)}${resultHtml}</span>
        ${['failed', 'cancelled'].includes(j.status)
          ? `<button class="btn-secondary mj-retry-btn" type="button" data-job-id="${escapeHtml(j.id)}" aria-label="Retry ${escapeHtml(j.kind)} job ${escapeHtml(j.id)}">Retry</button>` : ''}
        <button class="btn-secondary mj-refresh-btn" type="button" data-job-id="${escapeHtml(j.id)}" aria-label="Refresh ${escapeHtml(j.kind)} job ${escapeHtml(j.id)}">Refresh</button></div>`;
    }).join('');
    box.querySelectorAll('.mj-refresh-btn').forEach((btn) => {
      btn.addEventListener('click', () => loadJobs(bodyEl));
    });
    // SG-0379 (D-CR-11): a failed or cancelled job can start a fresh
    // attempt with the same kind + input; the original row stays as
    // the record. The retried job is watched like a fresh create.
    box.querySelectorAll('.mj-retry-btn').forEach((btn) => {
      btn.addEventListener('click', async () => {
        if (btn.disabled) return;
        btn.disabled = true;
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
          btn.disabled = false;
        }
      });
    });
    restoreListFocus(bodyEl, box);
  } catch {
    if (bodyEl.isConnected && box.dataset.loadVersion === current) {
      box.innerHTML = '<p class="settings-hint">Could not load media jobs.</p>'
        + '<button class="btn-secondary btn-sm" type="button" data-mj-retry>Retry</button>';
      restoreListFocus(bodyEl, box);
    }
  }
  void loadRecentJobs(bodyEl);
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
