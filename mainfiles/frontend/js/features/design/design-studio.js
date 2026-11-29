/**
 * Design Studio tab — generate web prototypes with live preview (Sangam-native).
 * Uses the Code Agent backend with a design-focused brief; renders the
 * generated index.html in a sandboxed iframe with live refresh.
 */
import { apiFetch, getApiBaseUrl, parseSSE } from '../../shared/http.js';
import { showToast } from '../../shared/toast.js';
import { appendStep, clearLog } from '../../shared/runlog.js';
import { setWorkspaceDraftStatus } from '../../shared/utils.js';
import { getSetting } from '../../shared/settings_store.js';
import { finishJob, startJob } from '../../core/jobs.js';

console.log('[Module] design-studio.js loaded');

const projectKey = 'sangam:design-project';
const newProjectId = () => `proj-${Date.now().toString(36)}-${crypto.getRandomValues(new Uint32Array(1))[0].toString(36)}`;

function currentProjectId() {
  try {
    const saved = localStorage.getItem(projectKey);
    if (/^proj-[a-z0-9-]+$/i.test(saved || '')) return saved;
  } catch { /* Browser storage may be unavailable. */ }
  return newProjectId();
}

function saveProjectId(id) {
  try { localStorage.setItem(projectKey, id); } catch { /* Browser storage may be unavailable. */ }
}

/**
 * Render the Design Studio into a tab body.
 */
export function renderDesignTab(bodyEl) {
  // Stable project ID: reuse the last one so reopening the tab keeps the preview
  let projectId = currentProjectId();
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
          <div>
            <button class="icon-btn" id="dsRefresh" title="Refresh preview" aria-label="Refresh preview"><i class="fa-solid fa-rotate"></i></button>
            <button class="icon-btn" id="dsOpen" title="Open in new window" aria-label="Open in new window"><i class="fa-solid fa-up-right-from-square"></i></button>
            <button class="icon-btn" id="dsDownload" title="Download HTML" aria-label="Download HTML"><i class="fa-solid fa-download"></i></button>
          </div>
        </div>
        <iframe id="dsFrame" class="ds-frame" sandbox="allow-scripts" title="Design preview"></iframe>
      </div>
    </div>`;

  const briefEl = bodyEl.querySelector('#dsBrief');
  const genBtn = bodyEl.querySelector('#dsGenerate');
  const stopBtn = bodyEl.querySelector('#dsStop');
  const logEl = bodyEl.querySelector('#dsLog');
  const frame = bodyEl.querySelector('#dsFrame');
  const refineRow = bodyEl.querySelector('#dsRefineRow');
  const refineEl = bodyEl.querySelector('#dsRefine');
  const refineBtn = bodyEl.querySelector('#dsRefineBtn');
  const newBtn = bodyEl.querySelector('#dsNew');
  let abort = null;
  let completedBrief = '';
  let refreshTimer;
  const syncDraft = () => setWorkspaceDraftStatus(bodyEl,
    (Boolean(briefEl.value.trim()) && briefEl.value.trim() !== completedBrief) || Boolean(refineEl.value.trim()));
  briefEl.addEventListener('input', syncDraft);
  refineEl.addEventListener('input', syncDraft);

  function refreshPreview() {
    if (frame.isConnected) frame.src = `${getApiBaseUrl()}/designs/${projectId}/index.html?t=${Date.now()}`;
  }

  async function runAgent(field, refining = false) {
    if (abort) return;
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
      saveProjectId(projectId);
      if (!refining) completedBrief = description;
      else if (field.value.trim() === description) field.value = '';
      syncDraft();
      refreshPreview();
      refineRow.classList.remove('hidden');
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
    projectId = newProjectId();
    completedBrief = briefEl.value = refineEl.value = '';
    syncDraft();
    clearLog(logEl);
    frame.src = 'about:blank';
    refineRow.classList.add('hidden');
    showToast({ type: 'info', message: 'New design project started.' });
  });
  bodyEl.querySelector('#dsRefresh').addEventListener('click', refreshPreview);
  bodyEl.querySelector('#dsOpen').addEventListener('click', () => window.open(frame.src, '_blank', 'noopener,noreferrer'));
  bodyEl.querySelector('#dsDownload').addEventListener('click', () => {
    const a = document.createElement('a');
    a.href = frame.src; a.download = 'index.html'; a.click();
  });
  if (briefEl.getClientRects().length) briefEl.focus();
}
