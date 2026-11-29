/**
 * Design Studio tab — generate web prototypes with live preview (Sangam-native).
 * Uses the Code Agent backend with a design-focused brief; renders the
 * generated index.html in a sandboxed iframe with live refresh.
 */
import { apiFetch, getApiBaseUrl, parseSSE } from '../../shared/http.js';
import { downloadBlob } from '../../shared/downloads.js';
import { showToast } from '../../shared/toast.js';
import { appendStep, clearLog } from '../../shared/runlog.js';
import { setWorkspaceDraftStatus } from '../../shared/utils.js';
import { getSetting, getSettingsAccount } from '../../shared/settings_store.js';
import { finishJob, startJob } from '../../core/jobs.js';

console.log('[Module] design-studio.js loaded');

const projectKey = 'sangam:design-project';
const newProjectId = () => `proj-${Date.now().toString(36)}-${crypto.getRandomValues(new Uint32Array(1))[0].toString(36)}`;

function readProjectId(key) {
  try {
    const saved = key && localStorage.getItem(key);
    if (/^proj-[a-z0-9-]+$/i.test(saved || '')) return saved;
  } catch { /* Browser storage may be unavailable. */ }
  return null;
}

function saveProjectId(key, id) {
  try { if (key) localStorage.setItem(key, id); } catch { /* Browser storage may be unavailable. */ }
}

/**
 * Render the Design Studio into a tab body.
 */
export function renderDesignTab(bodyEl) {
  const account = getSettingsAccount();
  const cacheKey = account ? `${projectKey}:${account.cacheKey}` : null;
  const savedProject = readProjectId(cacheKey);
  let projectId = savedProject || newProjectId();
  const lifetime = new AbortController();
  bodyEl.innerHTML = `
    <div class="design-studio">
      <div class="ds-main">
        <div class="ds-brief-row">
          <textarea id="dsBrief" rows="2" placeholder="Describe the page — e.g. 'A landing page for a coffee subscription with pricing tiers'…" aria-label="Design brief"></textarea>
          <button class="btn-primary" id="dsGenerate" type="button"><i class="fa-solid fa-wand-magic-sparkles"></i> Generate</button>
          <button class="btn-secondary" id="dsNew" type="button" title="Start a new design project"><i class="fa-solid fa-plus"></i> New</button>
          <button class="btn-secondary hidden" id="dsStop" type="button"><i class="fa-solid fa-stop"></i> Stop</button>
        </div>
        <div class="ds-log" id="dsLog"><div class="no-results">Describe a page above and press Generate. The preview appears on the right.</div></div>
        <div class="ds-refine-row hidden" id="dsRefineRow">
          <input type="text" id="dsRefine" class="provider-key-input" aria-label="Refinement request" placeholder="Refine — e.g. 'make the header sticky and darker'…">
          <button class="btn-secondary" id="dsRefineBtn" type="button">Refine</button>
        </div>
      </div>
      <div class="ds-preview">
        <div class="ds-preview-bar">
          <span><i class="fa-solid fa-eye"></i> Preview</span>
          <label class="ds-preview-width">Preview width
            <select class="provider-key-input" disabled>
              <option value="">Fit workspace</option>
              <option value="390">Phone (390 px)</option>
              <option value="768">Tablet (768 px)</option>
              <option value="1280">Desktop (1280 px)</option>
            </select>
          </label>
          <div>
            <button class="icon-btn" id="dsRefresh" title="Refresh preview" aria-label="Refresh preview" disabled><i class="fa-solid fa-rotate"></i></button>
            <button class="icon-btn" id="dsOpen" title="Open in new window" aria-label="Open in new window" disabled><i class="fa-solid fa-up-right-from-square"></i></button>
            <button class="icon-btn" id="dsDownload" title="Download HTML" aria-label="Download HTML" disabled><i class="fa-solid fa-download"></i></button>
          </div>
        </div>
        <p class="settings-hint" id="dsPreviewStatus" role="status" hidden></p>
        <p class="settings-hint" id="dsDownloadStatus" role="status" hidden></p>
        <div class="ds-preview-viewport" role="region" aria-label="Design preview viewport">
          <iframe id="dsFrame" class="ds-frame" sandbox="allow-scripts" title="Design preview"></iframe>
        </div>
      </div>
    </div>`;

  const briefEl = bodyEl.querySelector('#dsBrief');
  const genBtn = bodyEl.querySelector('#dsGenerate');
  const stopBtn = bodyEl.querySelector('#dsStop');
  const logEl = bodyEl.querySelector('#dsLog');
  const frame = bodyEl.querySelector('#dsFrame');
  const previewViewport = bodyEl.querySelector('.ds-preview-viewport');
  const previewWidth = bodyEl.querySelector('.ds-preview-width select');
  const refineRow = bodyEl.querySelector('#dsRefineRow');
  const refineEl = bodyEl.querySelector('#dsRefine');
  const refineBtn = bodyEl.querySelector('#dsRefineBtn');
  const newBtn = bodyEl.querySelector('#dsNew');
  const refreshBtn = bodyEl.querySelector('#dsRefresh');
  const openBtn = bodyEl.querySelector('#dsOpen');
  const downloadBtn = bodyEl.querySelector('#dsDownload');
  const downloadStatus = bodyEl.querySelector('#dsDownloadStatus');
  const previewStatus = bodyEl.querySelector('#dsPreviewStatus');
  let abort = null;
  let downloadRequest = null;
  let previewRequest = null;
  let completedBrief = '';
  let refreshTimer;
  const syncDraft = () => setWorkspaceDraftStatus(bodyEl,
    (Boolean(briefEl.value.trim()) && briefEl.value.trim() !== completedBrief) || Boolean(refineEl.value.trim()));
  briefEl.addEventListener('input', syncDraft);
  refineEl.addEventListener('input', syncDraft);

  function syncPreviewScroll() {
    if (previewViewport.clientWidth > 0 && previewViewport.scrollWidth > previewViewport.clientWidth) {
      previewViewport.tabIndex = 0;
    } else {
      previewViewport.removeAttribute('tabindex');
    }
  }
  const previewResize = new ResizeObserver(syncPreviewScroll);
  previewResize.observe(previewViewport);
  function applyPreviewWidth() {
    if (previewWidth.value) frame.style.setProperty('--ds-preview-width', `${previewWidth.value}px`);
    else frame.style.removeProperty('--ds-preview-width');
    previewViewport.scrollLeft = 0;
    syncPreviewScroll();
  }
  previewWidth.addEventListener('change', applyPreviewWidth);

  const designPath = (id) => `/designs/${id}/index.html`;
  function showPreviewStatus(message) {
    previewStatus.hidden = !message;
    previewStatus.textContent = message;
  }

  async function refreshPreview() {
    if (!frame.isConnected || lifetime.signal.aborted) return;
    previewRequest?.abort();
    const controller = new AbortController();
    previewRequest = controller;
    const signal = AbortSignal.any([controller.signal, lifetime.signal]);
    const path = designPath(projectId);
    refreshBtn.disabled = false;
    showPreviewStatus('Checking preview…');
    try {
      await apiFetch(path, { method: 'HEAD', signal, cache: 'no-store', redirect: 'error' });
      if (signal.aborted || !frame.isConnected) return;
      frame.src = `${getApiBaseUrl()}${path}?preview=1&t=${Date.now()}`;
      previewWidth.disabled = openBtn.disabled = downloadBtn.disabled = false;
      showPreviewStatus('');
    } catch (error) {
      if (signal.aborted || !frame.isConnected) return;
      openBtn.disabled = downloadBtn.disabled = true;
      showPreviewStatus(error.status === 404
        ? 'The preview file is missing. Use Refresh preview to try again.'
        : 'Could not check the preview. Use Refresh preview to try again.');
    } finally {
      if (previewRequest === controller) previewRequest = null;
    }
  }

  function showCompletedPreview() {
    refineRow.classList.remove('hidden');
    void refreshPreview();
  }

  async function runAgent(field, refining = false) {
    if (abort || lifetime.signal.aborted) return;
    const description = field.value.trim();
    if (!description) { showToast({ type: 'info', message: 'Describe the page first.' }); return; }
    const target = `designs/${projectId}/index.html`;
    const task = refining
      ? `Refine the prototype at ${target}. Keep changes inside designs/${projectId}/.\n\n${description}`
      : `Build a responsive HTML prototype for this brief. Save the entry page at ${target} and keep prototype assets inside designs/${projectId}/.\n\n${description}`;
    if (!refining) clearLog(logEl);
    genBtn.classList.add('hidden');
    refineBtn.disabled = newBtn.disabled = true;
    stopBtn.classList.remove('hidden');
    const controller = new AbortController();
    abort = controller;
    const jobId = startJob({
      kind: 'code-agent', title: 'Design prototype', workspaceId: bodyEl.closest('.tool-tab-body')?.id,
      abort: () => controller.abort(),
    });
    try {
      const res = await apiFetch('/code-agent/run', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ task, max_iterations: 15, require_approval: getSetting('requireApproval') || [] }),
        signal: controller.signal,
      });
      let completed = false;
      let ended = false;
      let lastError = '';
      for await (const { event, data } of parseSSE(res.body)) {
        if (controller.signal.aborted || !bodyEl.isConnected) break;
        if (event === 'error') throw new Error(data);
        if (!data) continue;
        const step = JSON.parse(data);
        if (step.kind === 'end') { ended = true; break; }
        if (step.kind === 'done') completed = true;
        if (step.kind === 'error') lastError = step.content || '';
        appendStep(logEl, step, { signal: controller.signal });
        if (step.kind === 'tool_result' && ['write_file', 'edit_file'].includes(step.tool)) {
          clearTimeout(refreshTimer);
          refreshTimer = setTimeout(refreshPreview, 800);
        }
      }
      if (controller.signal.aborted || !bodyEl.isConnected) {
        finishJob(jobId, 'stopped');
        return;
      }
      if (!ended || !completed) throw new Error(lastError || 'The design stream ended before a prototype was confirmed.');
      saveProjectId(cacheKey, projectId);
      if (!refining) completedBrief = description;
      else if (field.value.trim() === description) field.value = '';
      syncDraft();
      showCompletedPreview();
      finishJob(jobId, 'done');
    } catch (err) {
      if (controller.signal.aborted) finishJob(jobId, 'stopped');
      else if (bodyEl.isConnected) {
        const message = String(err?.message || err);
        appendStep(logEl, { kind: 'error', content: message });
        finishJob(jobId, 'failed', message);
      } else finishJob(jobId, 'stopped');
    } finally {
      clearTimeout(refreshTimer);
      genBtn.classList.remove('hidden');
      refineBtn.disabled = newBtn.disabled = false;
      stopBtn.classList.add('hidden');
      abort = null;
    }
  }

  genBtn.addEventListener('click', () => runAgent(briefEl));
  refineBtn.addEventListener('click', () => runAgent(refineEl, true));
  stopBtn.addEventListener('click', () => abort?.abort());
  newBtn.addEventListener('click', () => {
    if (bodyEl.dataset.workspaceDraft === 'true' && !window.confirm('Discard unsaved design changes?')) return;
    previewRequest?.abort();
    previewRequest = null;
    downloadRequest?.abort();
    downloadRequest = null;
    downloadBtn.removeAttribute('aria-disabled');
    projectId = newProjectId();
    completedBrief = briefEl.value = refineEl.value = '';
    syncDraft();
    clearLog(logEl);
    frame.src = 'about:blank';
    previewWidth.value = '';
    applyPreviewWidth();
    previewWidth.disabled = true;
    refreshBtn.disabled = openBtn.disabled = downloadBtn.disabled = true;
    showPreviewStatus('');
    downloadStatus.hidden = true;
    refineRow.classList.add('hidden');
    showToast({ type: 'info', message: 'New design project started.' });
  });
  refreshBtn.addEventListener('click', refreshPreview);
  openBtn.addEventListener('click', () => window.open(frame.src, '_blank', 'noopener,noreferrer'));
  downloadBtn.addEventListener('click', async () => {
    if (downloadRequest || lifetime.signal.aborted) return;
    const controller = new AbortController();
    downloadRequest = controller;
    const requested = projectId;
    const signal = AbortSignal.any([lifetime.signal, controller.signal]);
    downloadBtn.setAttribute('aria-disabled', 'true');
    downloadStatus.hidden = false;
    downloadStatus.textContent = 'Preparing HTML download…';
    try {
      const response = await apiFetch(designPath(requested), { signal, cache: 'no-store', redirect: 'error' });
      const html = await response.blob();
      if (signal.aborted || !frame.isConnected || requested !== projectId) return;
      downloadBlob(html, 'index.html');
      downloadStatus.textContent = 'HTML downloaded.';
    } catch {
      if (!signal.aborted && requested === projectId) downloadStatus.textContent = 'Could not download HTML. Try again.';
    } finally {
      if (downloadRequest === controller) {
        downloadRequest = null;
        downloadBtn.removeAttribute('aria-disabled');
      }
    }
  });
  function dispose() {
    lifetime.abort();
    abort?.abort();
    clearTimeout(refreshTimer);
    previewResize.disconnect();
    frame.src = 'about:blank';
    account?.signal.removeEventListener('abort', dispose);
  }
  account?.signal.addEventListener('abort', dispose, { once: true });
  if (savedProject) {
    logEl.querySelector('.no-results').textContent = 'Refine the saved prototype or start a new design.';
    showCompletedPreview();
  }
  if (briefEl.getClientRects().length) briefEl.focus();
  return dispose;
}
