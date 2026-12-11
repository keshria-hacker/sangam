/**
 * Workflows tab — Phase 3 (all-in-one plan): visual DAG workflows.
 *
 * The builder here is deliberately a JSON definition editor, not a
 * drag-and-drop canvas: a canvas that cannot validate cycles or show
 * node results is decoration, and this tab must show real runs. The
 * definition format is documented inline (node types, edges) and the
 * example pre-fills a working two-node workflow. Runs show per-node
 * status, including the failed node (dead letter) on a failed run.
 */
import { apiFetch } from '../../shared/http.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { escapeHtml, setWorkspaceDraftStatus } from '../../shared/utils.js';
import { showToast } from '../../shared/toast.js';

console.log('[Module] workflows.js loaded');

const canvasLoads = new WeakMap();
const workflowViews = new WeakMap();

const EXAMPLE = JSON.stringify({
  nodes: [
    { id: 'greet', type: 'text', config: { template: 'Hello {{input.name}}' } },
    { id: 'shout', type: 'transform', config: { op: 'upper' } },
  ],
  edges: [{ from: 'greet', to: 'shout' }],
}, null, 2);

async function openAppForm(bodyEl, workflow) {
  // P3-76 App Mode: named inputs only, rendered as a simple form in
  // the canvas section; submitting queues the normal workflow run.
  const state = workflowViews.get(bodyEl);
  const canvas = state?.canvas;
  if (!canvas) return;
  canvas.innerHTML = '<p class="settings-hint">Loading app form…</p>';
  try {
    const schema = await (await apiFetch(`/workflows/${encodeURIComponent(workflow.id)}/app`)).json();
    const fields = (schema.inputs || []).map((item) => `
      <label>${escapeHtml(item.label)}${item.required ? ' *' : ''}
        <input class="provider-key-input" name="${escapeHtml(item.name)}"
          type="${item.type === 'number' ? 'number' : 'text'}"
          value="${escapeHtml(item.default ?? '')}" ${item.required ? 'required' : ''}>
      </label>`).join('');
    canvas.innerHTML = `
      <h4>${escapeHtml(schema.title || workflow.name)}</h4>
      ${schema.description ? `<p class="settings-hint">${escapeHtml(schema.description)}</p>` : ''}
      <form data-wf-app-form class="field-stack">${fields || '<p class="settings-hint">This workflow takes no inputs.</p>'}
        <button class="btn-primary" type="submit">Run app</button>
      </form>
      <p role="status" data-wf-app-status></p>`;
    canvas.querySelector('[data-wf-app-form]').addEventListener('submit', async (event) => {
      event.preventDefault();
      const status = canvas.querySelector('[data-wf-app-status]');
      const inputs = {};
      for (const item of schema.inputs || []) {
        const field = event.currentTarget.elements[item.name];
        if (field && field.value !== '') {
          inputs[item.name] = item.type === 'number' ? Number(field.value) : field.value;
        }
      }
      status.textContent = 'Running…';
      try {
        const data = await (await apiFetch(`/workflows/${encodeURIComponent(workflow.id)}/app/run`, {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ inputs }),
        })).json();
        status.textContent = `Run ${data.status}. See Workflow runs below.`;
        void loadRuns(bodyEl, workflow);
      } catch (err) {
        status.textContent = `Could not run: ${err?.message || String(err)}`;
      }
    });
  } catch (err) {
    canvas.innerHTML = `<p class="settings-hint" role="alert">Could not load the app form: ${escapeHtml(err?.message || String(err))}</p>`;
  }
}

export async function renderWorkflowsTab(bodyEl) {
  bodyEl.innerHTML = `
    <div class="library">
      <p class="settings-hint">Build step-by-step automations from typed nodes. The code node runs restricted expressions only — no arbitrary code execution. Runs execute in the background; pause, resume, cancel, or redirect them from the runs list below.</p>
      <section data-workflow-create>
        <h3>Create workflow</h3>
        <div class="kn-mem-controls">
          <input type="text" id="wfName" class="provider-key-input flex-1" placeholder="Workflow name" aria-label="Workflow name">
          <button class="btn-secondary" id="wfCreateBtn">Create</button>
          <button class="btn-secondary" id="wfPreviewBtn" type="button">Preview execution order</button>
        </div>
        <textarea id="wfDefinition" class="provider-key-input w-full font-mono" rows="12" style="margin-top:var(--space-4)" aria-label="Workflow definition JSON">${escapeHtml(EXAMPLE)}</textarea>
        <div id="wfCreateStatus" class="settings-hint" role="status"></div>
        <div id="wfPreviewStatus" role="status"></div>
      </section>
      <section>
        <h3>Your workflows</h3>
        <div id="wfList" class="kn-mem-list"></div>
      </section>
      <section>
        <!-- P4-A4 (F-P2-32, D-P4-A4-3): this section is an explainer until a
             workflow's Canvas button opens a real canvas — it is labelled
             as one, and its text is visible, not a collapsed disclosure. -->
        <h3 id="wfCanvasTitle">How workflows work</h3>
        <div id="wfCanvas"><p class="settings-hint">Open a workflow's canvas from its row above to drag nodes, connect them, and edit configs — cycles are rejected on save, and the latest run colours each node by its result. Nodes (16): text, transform, retrieve, memory_save, http_fetch, llm, agent, tool, code, condition, loop, crawl, extract, prompt_transform, human_input, skill. Runs are idempotent by key; resume failed or interrupted runs from their last completed step — succeeded nodes are never re-executed. Failed nodes are kept as dead letters.</p></div>
      </section>
      <section aria-labelledby="wfRunsTitle">
        <h3 id="wfRunsTitle">Workflow runs</h3>
        <div id="wfRuns" class="kn-mem-list"><p class="settings-hint">Loading recent runs…</p></div>
      </section>
    </div>`;

  const preview = bodyEl.querySelector('#wfPreviewBtn');
  const create = bodyEl.querySelector('#wfCreateBtn');
  const createSection = bodyEl.querySelector('[data-workflow-create]');
  const nameInput = bodyEl.querySelector('#wfName');
  const definitionInput = bodyEl.querySelector('#wfDefinition');
  const previewStatus = bodyEl.querySelector('#wfPreviewStatus');
  workflowViews.set(bodyEl, {
    list: bodyEl.querySelector('#wfList'),
    history: bodyEl.querySelector('#wfRuns'),
    title: bodyEl.querySelector('#wfRunsTitle'),
    canvas: bodyEl.querySelector('#wfCanvas'),
    canvasTitle: bodyEl.querySelector('#wfCanvasTitle'),
    drafts: new Map(), pending: new Set(), status: new Map(), selection: null,
  });
  const fingerprint = () => JSON.stringify([nameInput.value, definitionInput.value]);
  let created = fingerprint();
  const syncDraft = () => setWorkspaceDraftStatus(createSection, fingerprint() !== created);
  createSection.addEventListener('input', syncDraft);
  definitionInput.addEventListener('input', () => { previewStatus.replaceChildren(); });
  preview.addEventListener('click', async () => {
    const source = definitionInput.value;
    preview.disabled = true;
    previewStatus.textContent = 'Validating definition…';
    try {
      let definition;
      try { definition = JSON.parse(source); }
      catch { throw new Error('Definition is not valid JSON.'); }
      const data = await (await apiFetch('/workflows/preview', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ definition }),
      })).json();
      if (definitionInput.value !== source) return;
      const order = document.createElement('ol');
      for (const { id, type } of data.nodes) {
        const item = document.createElement('li');
        item.textContent = `${id} (${type})`;
        order.append(item);
      }
      previewStatus.replaceChildren('Validated. No workflow was saved or run.', order);
    } catch (error) {
      if (definitionInput.value === source) previewStatus.textContent = error.message;
    } finally {
      preview.disabled = false;
    }
  });
  create.addEventListener('click', async () => {
    if (create.disabled) return;
    const name = nameInput.value.trim();
    const status = bodyEl.querySelector('#wfCreateStatus');
    let definition;
    try {
      definition = JSON.parse(definitionInput.value);
    } catch {
      status.textContent = 'Definition is not valid JSON.';
      return;
    }
    if (!name) { status.textContent = 'Give the workflow a name.'; return; }
    const submitted = fingerprint();
    create.disabled = true;
    createSection.setAttribute('data-workspace-pending-action', '');
    try {
      const res = await apiFetch('/workflows', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name, definition, trigger: 'manual' }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
      if (!bodyEl.isConnected) return;
      created = submitted;
      syncDraft();
      status.textContent = `Created. Webhook: ${data.webhook_url} (token shown once — copy it now).`;
      showToast({ type: 'success', title: 'Workflow created' });
      loadWorkflows(bodyEl);
    } catch (err) {
      status.textContent = `Create failed: ${err?.message || String(err)}`;
    } finally {
      create.disabled = false;
      createSection.removeAttribute('data-workspace-pending-action');
    }
  });

  loadWorkflows(bodyEl);
  // P4-A4 (F-P2-26): the runs section lists recent runs across all
  // workflows instead of an empty-state message while runs exist.
  void loadRecentRuns(bodyEl);
}

async function loadWorkflows(bodyEl) {
  const state = workflowViews.get(bodyEl);
  const box = state.list;
  const request = Symbol();
  state.listRequest = request;
  if (!box.hasChildNodes()) box.innerHTML = '<p class="settings-hint" role="status">Loading workflows…</p>';
  try {
    const data = await (await apiFetch('/workflows')).json();
    if (!box.isConnected || state.listRequest !== request) return;
    const items = data.workflows || [];
    if (!items.length) {
      box.innerHTML = '<p class="settings-hint">No workflows yet. Start from a ready-made template, or create one above.</p><button class="btn-primary btn-sm" id="wfStartTemplate" type="button">Start from a template</button>';
      box.querySelector('#wfStartTemplate')?.addEventListener('click', () => {
        import('../tabs/tabs.js').then((m) => m.showToolSection('work', 'devqa'));
      });
      return;
    }
    box.innerHTML = items.map((w) => `
      <div class="kn-mem wf-list-row" data-id="${escapeHtml(w.id)}" role="group" aria-label="${escapeHtml(w.name)}">
        <span class="kn-mem-content"><strong>${escapeHtml(w.name)}</strong> · trigger ${escapeHtml(w.trigger)}</span>
        <input type="text" class="provider-key-input wf-run-input flex-1" placeholder='Run input JSON, e.g. {"name": "Ada"}' aria-label="Run input JSON">
        <button class="btn-secondary wf-run-btn" type="button">Run</button>
        <button class="btn-secondary wf-runs-btn">Runs</button>
        <button class="btn-secondary wf-canvas-btn">Canvas</button>
        <button class="btn-secondary wf-app-btn" type="button">App form</button>
        <button class="icon-btn wf-del-btn" title="Delete workflow" aria-label="Delete workflow"><i class="fa-solid fa-trash"></i></button>
        <span class="settings-hint wf-row-status" data-wf-row-status role="status"></span>
      </div>`).join('');
    for (const [index, row] of [...box.querySelectorAll('.wf-list-row')].entries()) {
      const workflow = items[index];
      const { id } = workflow;
      const field = row.querySelector('.wf-run-input');
      const draft = state.drafts.get(id) ?? { value: '', submitted: '' };
      field.value = draft.value;
      field.addEventListener('input', () => {
        field.removeAttribute('aria-invalid');
        draft.value = field.value;
        state.drafts.set(id, draft);
        syncRunDrafts(state);
      });
      const button = row.querySelector('.wf-run-btn');
      button.addEventListener('click', async () => {
        if (state.pending.has(id)) return;
        const submitted = field.value;
        let input = {};
        try {
          input = JSON.parse(submitted || '{}');
          if (!input || typeof input !== 'object' || Array.isArray(input)) throw new Error();
        } catch {
          field.setAttribute('aria-invalid', 'true');
          setRunStatus(state, id, 'Use a JSON object for workflow input.');
          field.focus();
          return;
        }
        const release = beginWorkflowRun(state, id, 'Running workflow…');
        void loadRuns(bodyEl, workflow);
        try {
          const data = await (await apiFetch(`/workflows/${encodeURIComponent(id)}/run`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ input }),
          })).json();
          draft.submitted = submitted;
          syncRunDrafts(state);
          setRunStatus(state, id, `Run ${data.status}.`);
          // Background run (D-WF-2): the 202 response only starts it;
          // poll the single-run endpoint for the live outcome.
          if (data.id && data.status === 'running') void pollRun(bodyEl, workflow, data.id);
          if (state.selection?.id === id && box.isConnected) void loadRuns(bodyEl, workflow);
        } catch (err) {
          setRunStatus(state, id, `Run request failed: ${err?.message || String(err)}`);
        } finally {
          release();
        }
      });
      row.querySelector('.wf-runs-btn').addEventListener('click', () => loadRuns(bodyEl, workflow));
      row.querySelector('.wf-canvas-btn').addEventListener('click', () => openCanvas(bodyEl, id));
      row.querySelector('.wf-app-btn').addEventListener('click', () => openAppForm(bodyEl, workflow));
      row.querySelector('.wf-del-btn').addEventListener('click', async () => {
        if (state.pending.has(id)) return;
        const approvedDelete = await showConfirmDialog({
          title: 'Delete this workflow?',
          message: 'This workflow and its runs will be permanently removed.',
          confirmLabel: 'Delete',
        });
        if (!approvedDelete) return;
        try {
          await apiFetch(`/workflows/${encodeURIComponent(id)}`, { method: 'DELETE' });
          state.drafts.delete(id);
          state.status.delete(id);
          syncRunDrafts(state);
          if (state.selection?.id === id) {
            state.selection = null;
            void loadRecentRuns(bodyEl);
          }
          if (box.isConnected) void loadWorkflows(bodyEl);
        } catch (error) {
          setRunStatus(state, id, `Could not delete workflow: ${error.message}`);
        }
      });
    }
    syncRunControls(state);
  } catch {
    if (box.isConnected && state.listRequest === request) {
      box.innerHTML = '<p class="settings-hint" role="status">Could not load workflows.</p><button class="btn-secondary" type="button">Retry workflows</button>';
      box.querySelector('button').addEventListener('click', () => loadWorkflows(bodyEl));
    }
  }
}

function syncRunDrafts(state) {
  setWorkspaceDraftStatus(state.list, [...state.drafts.values()].some(({ value, submitted }) => value !== submitted));
}

function setRunStatus(state, id, message) {
  state.status.set(id, message);
  syncRunControls(state);
}

function syncRunControls(state) {
  state.list.toggleAttribute('data-workspace-pending-action', state.pending.size > 0);
  for (const row of state.list.querySelectorAll('.wf-list-row')) {
    const { id } = row.dataset;
    const pending = state.pending.has(id);
    row.querySelector('.wf-run-btn').disabled = pending;
    row.querySelector('.wf-del-btn').disabled = pending;
    const status = row.querySelector('[data-wf-row-status]');
    const message = state.status.get(id) || '';
    if (status.textContent !== message) status.textContent = message;
  }
  const id = state.selection?.id;
  for (const button of state.history.querySelectorAll('.wf-replay-btn, .wf-pause-btn, .wf-cancel-btn, .wf-resume-btn, .wf-redirect-btn')) button.disabled = state.pending.has(id);
  const status = state.history.querySelector('[data-wf-history-status]');
  if (status && status.textContent !== (state.status.get(id) || '')) status.textContent = state.status.get(id) || '';
  const canvasRun = state.canvas.querySelector('#wfCanvasRunBtn');
  if (canvasRun) {
    canvasRun.disabled = state.pending.has(state.canvas.dataset.workflowId)
      || state.canvas.hasAttribute('data-workspace-pending-action');
  }
}

function beginWorkflowRun(state, id, message) {
  if (state.pending.has(id)) return null;
  state.pending.add(id);
  setRunStatus(state, id, message);
  return () => {
    state.pending.delete(id);
    syncRunControls(state);
  };
}

// Poll one background run until it reaches a terminal (or paused /
// awaiting-input) state, then refresh the runs list (D-WF-2, SG-0634).
// Stops silently when the tab is closed, the run disappears, or the
// poll budget (2 minutes) runs out.
async function pollRun(bodyEl, workflow, runId) {
  const state = workflowViews.get(bodyEl);
  const workflowId = workflow.id;
  for (let attempt = 0; attempt < 60; attempt += 1) {
    await new Promise((resolve) => setTimeout(resolve, 2000));
    if (!bodyEl.isConnected) return;
    let data;
    try {
      const res = await apiFetch(`/workflows/${encodeURIComponent(workflowId)}/runs/${encodeURIComponent(runId)}`);
      if (!res.ok) return;
      data = await res.json();
    } catch {
      return;
    }
    if (!bodyEl.isConnected) return;
    if (state.selection?.id === workflowId) setRunStatus(state, workflowId, `Run ${data.status}.`);
    if (['succeeded', 'failed', 'cancelled', 'awaiting_input', 'paused', 'interrupted'].includes(data.status)) {
      if (state.selection?.id === workflowId) void loadRuns(bodyEl, workflow);
      return;
    }
  }
}

// P4-A4 (F-P2-26): recent runs across all workflows (GET /workflow-runs,
// the Activity endpoint — no new backend needed). Renders only while no
// workflow is selected, so a late response never clobbers a selected
// workflow's runs; the per-workflow Runs button still drills into one
// workflow's full list.
async function loadRecentRuns(bodyEl) {
  const state = workflowViews.get(bodyEl);
  const { history: box, title } = state;
  const request = Symbol();
  state.recentRequest = request;
  if (state.selection) return;
  title.textContent = 'Workflow runs';
  box.innerHTML = '<p class="settings-hint" role="status">Loading recent runs…</p>';
  const ownsBox = () => box.isConnected && state.selection === null && state.recentRequest === request;
  try {
    const data = await (await apiFetch('/workflow-runs?limit=5')).json();
    if (!ownsBox()) return;
    const runs = data.runs || [];
    if (!runs.length) {
      box.innerHTML = '<p class="settings-hint">No workflow runs yet — run a workflow to see them here.</p>';
      return;
    }
    box.innerHTML = '<p class="settings-hint">Recent runs across all workflows — open a workflow’s Runs to see all of its runs.</p>'
      + runs.map((r) => {
        const summary = r.summary
          ? `${r.summary.completed} completed · ${r.summary.failed} failed · ${r.summary.skipped} skipped${r.summary.awaiting_input ? ` · ${r.summary.awaiting_input} awaiting input` : ''}${r.summary.pending ? ` · ${r.summary.pending} pending` : ''}`
          : '';
        const when = r.started_at ? new Date(r.started_at).toLocaleString() : '';
        return `<div class="kn-mem"><span class="kn-mem-content"><strong>${escapeHtml(r.status)}</strong> · ${escapeHtml(r.workflow_name)}${summary ? `<br>${escapeHtml(summary)}` : ''}${when ? `<br>${escapeHtml(when)}` : ''}</span></div>`;
      }).join('');
  } catch {
    if (ownsBox()) {
      box.innerHTML = '<p class="settings-hint" role="status">Could not load recent runs.</p><button class="btn-secondary" type="button">Retry recent runs</button>';
      box.querySelector('button').addEventListener('click', () => loadRecentRuns(bodyEl));
    }
  }
}

async function loadRuns(bodyEl, workflow, { restoreReplay = false } = {}) {
  const state = workflowViews.get(bodyEl);
  const { history: box, title } = state;
  const { id: workflowId, name } = workflow;
  const selection = { id: workflowId, name };
  const moved = state.selection?.id !== workflowId;
  state.selection = selection;
  title.textContent = `Workflow runs · ${name}`;
  if (moved) box.innerHTML = '<p class="settings-hint" role="status">Loading runs…</p>';
  const ownsHistory = () => box.isConnected && state.selection === selection;
  try {
    const data = await (await apiFetch(`/workflows/${encodeURIComponent(workflowId)}/runs`)).json();
    if (!ownsHistory()) return;
    const runs = data.runs || [];
    const focusedReplay = restoreReplay && document.activeElement?.matches('.wf-replay-btn');
    const markup = runs.map((r) => {
      const nodes = Object.entries(r.node_results || {}).map(([nid, nr]) =>
        `${escapeHtml(nid)}: ${escapeHtml(nr.status)}${nr.error ? ` — ${escapeHtml(nr.error.slice(0, 120))}` : ''}`).join('<br>');
      const summary = r.summary
        ? `${r.summary.completed} completed · ${r.summary.failed} failed · ${r.summary.skipped} skipped${r.summary.awaiting_input ? ` · ${r.summary.awaiting_input} awaiting input` : ''}${r.summary.pending ? ` · ${r.summary.pending} pending` : ''}`
        : '';
      const blocked = r.blocked
        ? `<br>Blocked on ${escapeHtml(r.blocked.node_id)}: ${escapeHtml(r.blocked.prompt.slice(0, 200))}` : '';
      // Controls (D-WF-4, SG-0635): running runs pause/cancel; paused,
      // failed and interrupted runs resume from their checkpoint;
      // awaiting-input runs resume with the value the node asked for;
      // paused / awaiting-input runs redirect with a new input patch.
      let controls = `<button class="btn-secondary wf-replay-btn" data-run="${escapeHtml(r.id)}">Replay</button>`
        + ` <button class="btn-secondary wf-rerun-changed-btn" data-run="${escapeHtml(r.id)}" title="Re-run only steps whose definition changed since this run">Re-run changed</button>`
        + ` <button class="btn-secondary wf-export-btn" data-run="${escapeHtml(r.id)}">Export</button>`;
      if (r.status === 'running') {
        controls += ` <button class="btn-secondary wf-pause-btn" data-run="${escapeHtml(r.id)}">Pause</button>`
          + ` <button class="btn-secondary wf-cancel-btn" data-run="${escapeHtml(r.id)}">Cancel</button>`;
      }
      if (['paused', 'failed', 'interrupted'].includes(r.status)) {
        controls += ` <button class="btn-secondary wf-resume-btn" data-run="${escapeHtml(r.id)}">Resume</button>`;
      }
      if (r.status === 'awaiting_input') {
        controls += ` <input type="text" class="provider-key-input wf-human-input flex-1" data-run="${escapeHtml(r.id)}" placeholder="Answer for ${escapeHtml(r.blocked?.node_id || 'blocked node')}" aria-label="Human input for blocked node">`
          + ` <button class="btn-secondary wf-resume-btn" data-run="${escapeHtml(r.id)}">Resume</button>`;
      }
      if (['paused', 'awaiting_input'].includes(r.status)) {
        controls += ` <input type="text" class="provider-key-input wf-redirect-input flex-1" data-run="${escapeHtml(r.id)}" placeholder='Redirect input JSON, e.g. {"name": "Bo"}' aria-label="Redirect input JSON">`
          + ` <button class="btn-secondary wf-redirect-btn" data-run="${escapeHtml(r.id)}">Redirect</button>`;
      }
      return `<div class="kn-mem">
        <span class="kn-mem-content"><strong>${escapeHtml(r.status)}</strong>${r.error ? ` — ${escapeHtml(r.error.slice(0, 120))}` : ''}${summary ? `<br>${escapeHtml(summary)}` : ''}${blocked}<br>${nodes}</span>
        ${controls}
      </div>`;
    }).join('');
    box.innerHTML = `<p class="settings-hint wf-history-status" data-wf-history-status></p>
      ${markup || '<p class="settings-hint">No runs yet — run this workflow to see them here.</p>'}`;
    syncRunControls(state);
    if (focusedReplay) {
      title.tabIndex = -1;
      title.focus({ preventScroll: true });
    }
    // Live refresh (D-WF-1, SG-0634): while any run is executing,
    // reload the list so node status updates without a manual refresh.
    // D-OPT6-5: never swap the buttons under an in-flight control
    // action — while a pause/cancel/resume is pending, re-arm the
    // timer instead of re-rendering (a click retried across a
    // re-render was the plausible cause of a doubled pause POST).
    if (runs.some((r) => r.status === 'running')) {
      const refreshLater = () => {
        if (!ownsHistory()) return;
        if (state.pending.has(workflowId)) {
          setTimeout(refreshLater, 3000);
          return;
        }
        void loadRuns(bodyEl, workflow);
      };
      setTimeout(refreshLater, 3000);
    }
    const controlAction = async (btn, path, body, verb) => {
      const release = beginWorkflowRun(state, workflowId, `${verb}…`);
      if (!release) return;
      try {
        const res = await apiFetch(path, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(body || {}),
        });
        const payload = await res.json();
        if (!res.ok) throw new Error(payload.detail || `HTTP ${res.status}`);
        setRunStatus(state, workflowId, `${verb} ${payload.status}.`);
        if (payload.id && payload.status === 'running') void pollRun(bodyEl, workflow, payload.id);
      } catch (err) {
        setRunStatus(state, workflowId, `${verb} request failed: ${err?.message || String(err)}`);
        return;
      } finally {
        release();
      }
      if (box.isConnected && state.selection?.id === workflowId) void loadRuns(bodyEl, workflow);
    };
    box.querySelectorAll('.wf-replay-btn').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const release = beginWorkflowRun(state, workflowId, 'Replaying run…');
        if (!release) return;
        try {
          const data = await (await apiFetch(
            `/workflows/${encodeURIComponent(workflowId)}/runs/${encodeURIComponent(btn.dataset.run)}/replay`,
            { method: 'POST' },
          )).json();
          setRunStatus(state, workflowId, `Replay ${data.status}.`);
          if (data.id && data.status === 'running') void pollRun(bodyEl, workflow, data.id);
        } catch (err) {
          setRunStatus(state, workflowId, `Replay request failed: ${err?.message || String(err)}`);
          return;
        } finally {
          release();
        }
        if (box.isConnected && state.selection?.id === workflowId) void loadRuns(bodyEl, workflow, { restoreReplay: true });
      });
    });
    box.querySelectorAll('.wf-rerun-changed-btn').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const release = beginWorkflowRun(state, workflowId, 'Re-running changed steps…');
        if (!release) return;
        try {
          const data = await (await apiFetch(
            `/workflows/${encodeURIComponent(workflowId)}/runs/${encodeURIComponent(btn.dataset.run)}/rerun-changed`,
            { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' },
          )).json();
          const plan = data.plan || {};
          setRunStatus(state, workflowId,
            `Partial re-run ${data.status}: re-running ${(plan.rerun || []).join(', ') || 'nothing'}; reusing ${(plan.reuse || []).join(', ') || 'nothing'}.`);
          if (data.id && data.status === 'running') void pollRun(bodyEl, workflow, data.id);
        } catch (err) {
          setRunStatus(state, workflowId, `Re-run changed failed: ${err?.message || String(err)}`);
          return;
        } finally { release(); }
        if (box.isConnected && state.selection?.id === workflowId) void loadRuns(bodyEl, workflow);
      });
    });
    box.querySelectorAll('.wf-export-btn').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const runId = btn.dataset.run;
        try {
          const res = await apiFetch(
            `/workflows/${encodeURIComponent(workflowId)}/runs/${encodeURIComponent(runId)}/export`,
            { method: 'GET' },
            false,
          );
          if (!res.ok) throw new Error(`HTTP ${res.status}`);
          const blob = await res.blob();
          const url = URL.createObjectURL(blob);
          const a = document.createElement('a');
          a.href = url;
          a.download = `workflow-run-${runId}.json`;
          document.body.appendChild(a);
          a.click();
          a.remove();
          setTimeout(() => URL.revokeObjectURL(url), 5000);
          setRunStatus(state, workflowId, 'Run exported.');
        } catch (err) {
          setRunStatus(state, workflowId, `Export request failed: ${err?.message || String(err)}`);
        }
      });
    });
    box.querySelectorAll('.wf-pause-btn').forEach((btn) => {
      btn.addEventListener('click', () => controlAction(
        btn, `/workflows/${encodeURIComponent(workflowId)}/runs/${encodeURIComponent(btn.dataset.run)}/pause`,
        null, 'Pausing run'));
    });
    box.querySelectorAll('.wf-cancel-btn').forEach((btn) => {
      btn.addEventListener('click', () => controlAction(
        btn, `/workflows/${encodeURIComponent(workflowId)}/runs/${encodeURIComponent(btn.dataset.run)}/cancel`,
        null, 'Cancelling run'));
    });
    box.querySelectorAll('.wf-resume-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        const runId = btn.dataset.run;
        const run = runs.find((x) => x.id === runId);
        let humanInput = {};
        if (run?.status === 'awaiting_input' && run?.blocked) {
          const field = box.querySelector(`.wf-human-input[data-run="${runId}"]`);
          const value = field?.value ?? '';
          if (!value.trim()) {
            field?.setAttribute('aria-invalid', 'true');
            field?.focus();
            return;
          }
          humanInput = { [run.blocked.node_id]: value };
        }
        controlAction(
          btn, `/workflows/${encodeURIComponent(workflowId)}/runs/${encodeURIComponent(runId)}/resume`,
          { human_input: humanInput }, 'Resuming run');
      });
    });
    box.querySelectorAll('.wf-redirect-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        const runId = btn.dataset.run;
        const field = box.querySelector(`.wf-redirect-input[data-run="${runId}"]`);
        let inputPatch;
        try {
          inputPatch = JSON.parse(field?.value || '');
          if (!inputPatch || typeof inputPatch !== 'object' || Array.isArray(inputPatch)) throw new Error();
        } catch {
          field?.setAttribute('aria-invalid', 'true');
          setRunStatus(state, workflowId, 'Use a JSON object for the redirect input.');
          field?.focus();
          return;
        }
        controlAction(
          btn, `/workflows/${encodeURIComponent(workflowId)}/runs/${encodeURIComponent(runId)}/redirect`,
          { input_patch: inputPatch }, 'Redirecting run');
      });
    });
  } catch {
    if (ownsHistory()) {
      box.innerHTML = '<p class="settings-hint" role="status">Could not load runs.</p><button class="btn-secondary" type="button">Retry history</button>';
      box.querySelector('button').addEventListener('click', () => loadRuns(bodyEl, workflow));
    }
  }
}

// ---------------------------------------------------------------------------
// Batch 3: visual canvas. This is NOT decoration over the JSON editor: it
// edits the same definition (nodes carry x/y, which the engine ignores),
// validates through the same PUT endpoint (cycles are a 422, shown
// inline), and colours nodes from the latest run's node_results, so a
// failed node (dead letter) is visible on the canvas itself.
// ---------------------------------------------------------------------------

const CANVAS_NODE_TYPES = {
  text: { template: 'Hello {{input.name}}' },
  transform: { op: 'upper' },
  retrieve: { query: '{{input.q}}', top_k: 5 },
  memory_save: { content: '{{input.text}}', kind: 'semantic' },
  http_fetch: { url: 'https://example.com' },
  llm: { prompt: '{{input.q}}' },
  agent: { team: 'research', task: '{{input.task}}' },
  tool: { tool: 'web_search', args: { query: '{{input.q}}' } },
  code: { expression: 'len(input) + 1' },
  condition: { left: '{{input.n}}', op: '>', right: '5' },
  loop: { items: '["a", "b"]', item_template: 'got {{item}}' },
  crawl: { url: 'https://example.com', max_pages: 5, max_depth: 1 },
  extract: { pattern: '(?P<word>[a-z]+)' },
  prompt_transform: { system: 'You are helpful.', user: '{{input.q}}' },
  // D-OPT6-6: the palette used to stop at 14 — human_input and skill
  // are real API node types and belong here too. A skill node needs a
  // real skill id before it can run (an empty id fails the node with
  // a dead letter until the user fills one in).
  human_input: { prompt: 'Provide a value' },
  skill: { skill: '', params: {} },
};

async function openCanvas(bodyEl, workflowId) {
  const box = bodyEl.querySelector('#wfCanvas');
  if (box.hasAttribute('data-workspace-pending-action')) return;
  if (box.dataset.workspaceDraft === 'true') {
    const approvedDiscard = await showConfirmDialog({
      title: 'Discard unsaved workflow canvas changes?',
      message: 'Your unsaved workflow canvas changes will be permanently removed.',
      confirmLabel: 'Discard changes',
    });
    if (!approvedDiscard) return;
  }
  const state = workflowViews.get(bodyEl);
  box.dataset.workflowId = workflowId;
  setWorkspaceDraftStatus(box, false);
  const load = {};
  canvasLoads.set(box, load);
  const ownsCanvas = () => box.isConnected && canvasLoads.get(box) === load;
  box.innerHTML = '<p class="settings-hint">Loading canvas…</p>';
  let wf;
  try {
    wf = await (await apiFetch(`/workflows/${encodeURIComponent(workflowId)}`)).json();
  } catch {
    if (ownsCanvas()) box.innerHTML = '<p class="settings-hint">Could not load workflow.</p>';
    return;
  }
  if (!ownsCanvas()) return;
  const def = wf.definition || { nodes: [], edges: [] };
  def.nodes = def.nodes || [];
  def.edges = def.edges || [];
  def.nodes.forEach((n, i) => {
    if (typeof n.x !== 'number') n.x = 20 + (i % 3) * 220;
    if (typeof n.y !== 'number') n.y = 20 + Math.floor(i / 3) * 110;
  });
  let selectedId = def.nodes[0]?.id || null;
  let lastResults = null;
  let saved = JSON.stringify(def);
  let busy = false;
  let statusText = '';
  const invalidConfigs = new Map();
  const syncDraft = () => setWorkspaceDraftStatus(box, invalidConfigs.size > 0 || JSON.stringify(def) !== saved);

  function setBusy(value) {
    busy = value;
    box.toggleAttribute('data-workspace-pending-action', busy);
    box.querySelector('#wfCanvasSaveBtn').disabled = busy;
    box.querySelector('#wfCanvasRunBtn').disabled = busy || state.pending.has(workflowId);
  }

  function showStatus(message) {
    statusText = message;
    box.querySelector('#wfCanvasStatus').textContent = message;
  }

  function render() {
    // P4-A4 (F-P2-32, D-P4-A4-3): a real canvas is open now, so the
    // section heading says so instead of the explainer title.
    if (state.canvasTitle) state.canvasTitle.textContent = `Canvas · ${wf.name}`;
    box.innerHTML = `
      <div class="wf-canvas-head">
        <strong>${escapeHtml(wf.name)}</strong> <span class="settings-hint">v${wf.version || 1} · drag nodes to move them; click one to edit it. On a small screen, scroll inside the canvas to reach nodes off to the side.</span>
        <div class="kn-mem-controls">
          <select id="wfCanvasAddType" class="provider-key-input" aria-label="Node type to add">
            ${Object.keys(CANVAS_NODE_TYPES).map((t) => `<option value="${t}">${t}</option>`).join('')}
          </select>
          <button class="btn-secondary" id="wfCanvasAddBtn">Add node</button>
          <button class="btn-primary" id="wfCanvasSaveBtn"${busy ? ' disabled' : ''}>Save canvas</button>
          <button class="btn-secondary" id="wfCanvasRunBtn"${busy || state.pending.has(workflowId) ? ' disabled' : ''}>Run</button>
        </div>
        <p class="settings-hint" id="wfCanvasStatus" role="status"></p>
      </div>
      <div class="wf-canvas" id="wfCanvasArea">
        <svg id="wfCanvasEdges" class="wf-canvas-edges"></svg>
        ${def.nodes.map((n) => {
          const st = lastResults?.[n.id]?.status || '';
          return `<div class="wf-node wf-node-${st}" data-node="${escapeHtml(n.id)}"
            style="left:${n.x}px;top:${n.y}px" role="button" tabindex="0" aria-label="Node ${escapeHtml(n.id)}">
            <strong>${escapeHtml(n.id)}</strong><span>${escapeHtml(n.type)}</span>
            ${st ? `<span class="wf-node-status">${escapeHtml(st)}</span>` : ''}
          </div>`;
        }).join('')}
      </div>
      <div class="wf-canvas-editor" id="wfCanvasEditor"></div>`;
    drawEdges(box);
    showStatus(statusText);
    syncDraft();
    wireCanvas(bodyEl, box, wf, def, (id) => { selectedId = id; renderEditor(); });
    renderEditor();
  }

  function drawEdges(scope) {
    const svg = scope.querySelector('#wfCanvasEdges');
    if (!svg) return;
    const area = scope.querySelector('#wfCanvasArea');
    const w = area.clientWidth || 700;
    const h = area.clientHeight || 420;
    // Size the edge layer to the full node extent, not just the visible
    // viewport: with overflow:hidden the old code clipped edges to nodes
    // off-screen on a phone, and the nodes themselves were unreachable.
    // With overflow:auto on .wf-canvas, the layer + nodes now define the
    // scrollable area, so scrolling reveals both.
    const contentW = Math.max(w, ...def.nodes.map((n) => (n.x || 0) + 160));
    const contentH = Math.max(h, ...def.nodes.map((n) => (n.y || 0) + 80));
    svg.style.width = `${contentW}px`;
    svg.style.height = `${contentH}px`;
    svg.setAttribute('viewBox', `0 0 ${contentW} ${contentH}`);
    svg.innerHTML = def.edges.map((e) => {
      const a = def.nodes.find((n) => n.id === e.from);
      const b = def.nodes.find((n) => n.id === e.to);
      if (!a || !b) return '';
      return `<line x1="${a.x + 70}" y1="${a.y + 28}" x2="${b.x + 70}" y2="${b.y + 28}" class="wf-edge" />`;
    }).join('');
  }

  function renderEditor() {
    const ed = box.querySelector('#wfCanvasEditor');
    if (!ed) return;
    const node = def.nodes.find((n) => n.id === selectedId);
    if (!node) { ed.innerHTML = '<p class="settings-hint">Select a node to edit it.</p>'; return; }
    const last = lastResults?.[node.id];
    ed.innerHTML = `
      <h4>Node: ${escapeHtml(node.id)}</h4>
      <div class="kn-mem-controls">
        <label>Type <select id="wfEdType" class="provider-key-input">
          ${Object.keys(CANVAS_NODE_TYPES).map((t) => `<option value="${t}"${t === node.type ? ' selected' : ''}>${t}</option>`).join('')}
        </select></label>
        <label>Run only if <input type="text" id="wfEdRunIf" class="provider-key-input" placeholder="{{nodes.check.branch}}" value="${escapeHtml(node.run_if || '')}"></label>
        <button class="btn-secondary" id="wfEdDelete">Delete node</button>
      </div>
      <label for="wfEdConfig">Config (JSON)</label>
      <textarea id="wfEdConfig" aria-invalid="${invalidConfigs.has(node.id)}" aria-describedby="wfConfigHint" class="provider-key-input w-full font-mono" rows="6">${escapeHtml(invalidConfigs.get(node.id) ?? JSON.stringify(node.config || {}, null, 2))}</textarea>
      <p id="wfConfigHint" class="settings-hint"${invalidConfigs.has(node.id) ? '' : ' hidden'}>Enter a valid JSON object to save this node.</p>
      ${last ? `<p class="settings-hint">Last run: ${escapeHtml(last.status)}${last.error ? ` — ${escapeHtml(last.error.slice(0, 200))}` : ''}</p>` : ''}
      <div class="kn-mem-controls">
        <label>Edge from <select id="wfEdFrom" class="provider-key-input">${def.nodes.map((n) => `<option value="${escapeHtml(n.id)}">${escapeHtml(n.id)}</option>`).join('')}</select></label>
        <label>to <select id="wfEdTo" class="provider-key-input">${def.nodes.map((n) => `<option value="${escapeHtml(n.id)}">${escapeHtml(n.id)}</option>`).join('')}</select></label>
        <button class="btn-secondary" id="wfEdAddEdge">Add edge</button>
      </div>
      <div>${def.edges.map((e) => `<span class="lib-kind">${escapeHtml(e.from)} → ${escapeHtml(e.to)} <button class="icon-btn wf-edge-del" data-from="${escapeHtml(e.from)}" data-to="${escapeHtml(e.to)}" aria-label="Delete edge">×</button></span> `).join('') || '<p class="settings-hint">No edges yet.</p>'}</div>`;
    ed.querySelector('#wfEdType').addEventListener('change', (e) => {
      node.type = e.target.value;
      node.config = { ...(CANVAS_NODE_TYPES[node.type] || {}) };
      invalidConfigs.delete(node.id);
      render();
    });
    ed.querySelector('#wfEdRunIf').addEventListener('input', (e) => {
      node.run_if = e.target.value.trim() || undefined;
      if (!node.run_if) delete node.run_if;
      syncDraft();
    });
    ed.querySelector('#wfEdConfig').addEventListener('input', (e) => {
      const raw = e.target.value;
      try {
        const config = JSON.parse(raw);
        if (!config || typeof config !== 'object' || Array.isArray(config)) throw new Error();
        node.config = config;
        invalidConfigs.delete(node.id);
      } catch {
        invalidConfigs.set(node.id, raw);
      }
      e.target.setAttribute('aria-invalid', String(invalidConfigs.has(node.id)));
      ed.querySelector('#wfConfigHint').hidden = !invalidConfigs.has(node.id);
      syncDraft();
    });
    ed.querySelector('#wfEdDelete').addEventListener('click', () => {
      def.nodes = def.nodes.filter((n) => n.id !== node.id);
      def.edges = def.edges.filter((e) => e.from !== node.id && e.to !== node.id);
      invalidConfigs.delete(node.id);
      selectedId = def.nodes[0]?.id || null;
      render();
    });
    ed.querySelector('#wfEdAddEdge').addEventListener('click', () => {
      const from = ed.querySelector('#wfEdFrom').value;
      const to = ed.querySelector('#wfEdTo').value;
      if (from === to) { showToast({ type: 'error', title: 'A node cannot connect to itself' }); return; }
      if (!def.edges.some((e) => e.from === from && e.to === to)) def.edges.push({ from, to });
      render();
    });
    ed.querySelectorAll('.wf-edge-del').forEach((btn) => {
      btn.addEventListener('click', () => {
        def.edges = def.edges.filter((e) => !(e.from === btn.dataset.from && e.to === btn.dataset.to));
        render();
      });
    });
  }

  function wireCanvas(bodyElScope, scope, wfObj, defObj, setSelected) {
    scope.querySelector('#wfCanvasAddBtn').addEventListener('click', () => {
      const type = scope.querySelector('#wfCanvasAddType').value;
      let base = type;
      let i = 1;
      while (defObj.nodes.some((n) => n.id === base)) base = `${type}${++i}`;
      defObj.nodes.push({ id: base, type, config: { ...(CANVAS_NODE_TYPES[type] || {}) },
                          x: 20 + (defObj.nodes.length % 3) * 220, y: 20 + Math.floor(defObj.nodes.length / 3) * 110 });
      setSelected(base);
      render();
    });
    scope.querySelector('#wfCanvasSaveBtn').addEventListener('click', async () => {
      if (busy) return;
      if (invalidConfigs.size) {
        showStatus('Fix the invalid node configuration before saving.');
        return;
      }
      const submitted = JSON.stringify(defObj);
      setBusy(true);
      showStatus('Saving canvas…');
      try {
        const res = await apiFetch(`/workflows/${encodeURIComponent(workflowId)}`, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            name: wfObj.name, definition: JSON.parse(submitted), trigger: wfObj.trigger || 'manual', enabled: wfObj.enabled !== false,
          }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
        if (!ownsCanvas()) return;
        wfObj.version = data.version;
        saved = submitted;
        syncDraft();
        showStatus(`Saved (v${data.version}).`);
        showToast({ type: 'success', title: 'Workflow saved' });
        void loadWorkflows(bodyElScope);
      } catch (err) {
        if (ownsCanvas()) showStatus(`Save failed: ${err?.message || String(err)}`);
      } finally {
        if (ownsCanvas()) setBusy(false);
      }
    });
    scope.querySelector('#wfCanvasRunBtn').addEventListener('click', async () => {
      if (busy) return;
      const release = beginWorkflowRun(state, workflowId, 'Running workflow…');
      if (!release) return;
      const workflow = { id: workflowId, name: wfObj.name };
      setBusy(true);
      showStatus('Running workflow…');
      void loadRuns(bodyElScope, workflow);
      try {
        const res = await apiFetch(`/workflows/${encodeURIComponent(workflowId)}/run`, {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ input: {} }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
        if (!ownsCanvas()) return;
        lastResults = data.node_results || null;
        showStatus(`Run ${data.status}.`);
        setRunStatus(state, workflowId, `Run ${data.status}.`);
        if (data.id && data.status === 'running') void pollRun(bodyElScope, { id: workflowId, name: wfObj.name }, data.id);
        render();
        if (state.selection?.id === workflowId) void loadRuns(bodyElScope, workflow);
      } catch (err) {
        if (ownsCanvas()) {
          const message = `Run request failed: ${err?.message || String(err)}`;
          showStatus(message);
          setRunStatus(state, workflowId, message);
        }
      } finally {
        release();
        if (ownsCanvas()) setBusy(false);
      }
    });
    scope.querySelectorAll('[data-node]').forEach((el) => {
      el.addEventListener('click', () => setSelected(el.dataset.node));
      el.addEventListener('keydown', (event) => {
        if (event.key !== 'Enter' && event.key !== ' ') return;
        event.preventDefault();
        setSelected(el.dataset.node);
      });
      el.addEventListener('pointerdown', (e) => {
        const node = defObj.nodes.find((n) => n.id === el.dataset.node);
        if (!node) return;
        const startX = e.clientX - node.x;
        const startY = e.clientY - node.y;
        const move = (ev) => {
          if (!el.isConnected) {
            up();
            return;
          }
          node.x = Math.max(0, ev.clientX - startX);
          node.y = Math.max(0, ev.clientY - startY);
          el.style.left = `${node.x}px`;
          el.style.top = `${node.y}px`;
          drawEdges(scope);
          syncDraft();
        };
        const up = () => {
          document.removeEventListener('pointermove', move);
          document.removeEventListener('pointerup', up);
          document.removeEventListener('pointercancel', up);
        };
        document.addEventListener('pointermove', move);
        document.addEventListener('pointerup', up);
        document.addEventListener('pointercancel', up);
      });
    });
  }

  render();
}
