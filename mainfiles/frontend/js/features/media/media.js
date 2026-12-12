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

console.log('[Module] media.js loaded');

// REF-9 (D-REF-17): media-job tracking lives here, in the Track tab —
// creation and tracking in one surface. The Runs tab keeps only a
// labelled link to this tab.
export async function renderMediaTab(bodyEl, { initialTab = 'create' } = {}) {
  // P7-UI-2 prompt-first lane: composer panel first, gallery below.
  // The old Create/Track inner tab row is gone — tracking is the
  // gallery on the same surface. initialTab='track' scrolls to it.
  bodyEl.innerHTML = `
    <div class="library sg-lane">
      <div data-media-panel="create"></div>
      <div data-media-panel="track"></div>
    </div>`;
  const createPanel = bodyEl.querySelector('[data-media-panel="create"]');
  const trackPanel = bodyEl.querySelector('[data-media-panel="track"]');
  const goGallery = () => trackPanel.scrollIntoView({ block: 'start' });
  const goCreate = () => bodyEl.querySelector('#mjText')?.focus();
  renderCreatePanel(bodyEl, createPanel, goGallery);
  renderTrackPanel(bodyEl, trackPanel, goCreate);
  loadJobs(bodyEl);
  if (initialTab === 'track') goGallery();
}

function renderCreatePanel(bodyEl, panel, goTrack) {
  panel.innerHTML = `
      <section class="sg-panel sg-prompt-panel">
        <div class="sg-panel-head"><h3 class="sg-panel-title">New media job</h3></div>
        <textarea id="mjText" class="sg-prompt-box" rows="3"
          placeholder="Describe it — a video, an image, music, text to voice, or an audio media id to transcribe…"
          aria-label="Media job input"></textarea>
        <div class="sg-prompt-row">
          <select id="mjKind" class="provider-key-input" aria-label="Media job kind">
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
      <section class="sg-panel" data-mj-gallery>
        <div class="sg-panel-head"><h3 class="sg-panel-title">Gallery</h3>
          <button class="btn-secondary btn-sm" type="button" data-mj-refresh-all>Refresh</button>
        </div>
        <label class="settings-hint">Search history
          <input class="provider-key-input" type="search" data-media-history-q
                 placeholder="Prompt, kind, or status…" aria-label="Search media history">
        </label>
        <div data-media-history role="status"></div>
        <div id="mjList" class="sg-gallery"></div>
      </section>`;
  let historyTimer = null;
  panel.querySelector('[data-media-history-q]')?.addEventListener('input', (event) => {
    clearTimeout(historyTimer);
    const q = event.target.value.trim();
    const box = panel.querySelector('[data-media-history]');
    if (!q) { box.innerHTML = ''; return; }
    historyTimer = setTimeout(async () => {
      try {
        const data = await (await apiFetch(
          `/media-history?q=${encodeURIComponent(q)}`)).json();
        if (!panel.isConnected) return;
        box.innerHTML = (data.items || []).length
          ? `<p class="settings-hint">${data.count} matching item(s):</p>`
            + data.items.map((i) => `<p class="settings-hint">${escapeHtml(i.kind)} · ${escapeHtml(i.status)} · ${escapeHtml(i.title)}</p>`).join('')
          : '<p class="settings-hint">No history matches that search.</p>';
      } catch {
        if (panel.isConnected) box.innerHTML = '<p class="settings-hint">Could not search history.</p>';
      }
    }, 300);
  });
  panel.addEventListener('click', (event) => {
    if (event.target.closest('[data-mj-create]')) goCreate();
    if (event.target.closest('[data-mj-retry]')) loadJobs(bodyEl);
    if (event.target.closest('[data-mj-refresh-all]')) loadJobs(bodyEl);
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
      box.innerHTML = '<div class="sg-empty"><p>No media jobs yet. Your results will collect here.</p>'
        + '<div class="sg-empty-actions"><button class="btn-secondary btn-sm" type="button" data-mj-create>Create a media job</button></div></div>';
      restoreListFocus(bodyEl, box);
      // D-P4-A1-3: the early return below used to skip loadRecentJobs,
      // so "Recent jobs" stayed on "Loading…" forever on an account
      // with no jobs. The recent list loads on every path out of here.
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
      return `<article class="sg-card" data-job-id="${escapeHtml(j.id)}"><div class="sg-card-head"><strong>${escapeHtml(j.kind)}</strong><span class="kn-chip">${escapeHtml(j.status)}</span></div><div class="sg-card-body">${resultHtml}</div><div class="sg-card-foot">
        ${['failed', 'cancelled'].includes(j.status)
          ? `<button class="btn-secondary btn-sm mj-retry-btn" type="button" data-job-id="${escapeHtml(j.id)}" aria-label="Retry ${escapeHtml(j.kind)} job ${escapeHtml(j.id)}">Retry</button>` : ''}
        <button class="btn-secondary btn-sm mj-refresh-btn" type="button" data-job-id="${escapeHtml(j.id)}" aria-label="Refresh ${escapeHtml(j.kind)} job ${escapeHtml(j.id)}">Refresh</button></div></article>`;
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
