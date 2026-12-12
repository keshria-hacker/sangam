/**
 * Workflows tab — Phase 3 (all-in-one plan): visual DAG workflows.
 *
 * P7-15 graph canvas over the existing engine: drag nodes, drag from
 * a node's output port to connect, configure via typed fields (JSON
 * stays as the advanced view), group nodes into reusable subgraphs,
 * preview partial re-execution before running it, step through a
 * playground checkpoint, start from the templates gallery, publish
 * an App Mode form, or submit a prompt graph to a graph server you
 * run yourself. A list view is the small-screen fallback. The JSON
 * editor remains for exact definitions; every path validates through
 * the same engine (cycles are a 422, shown inline).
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
    const fields = (schema.inputs || []).map((item) => {
      const label = `${escapeHtml(item.label)}${item.required ? ' *' : ''}`;
      const help = item.help ? `<span class="settings-hint">${escapeHtml(item.help)}</span>` : '';
      if (item.type === 'textarea') {
        return `<label>${label}<textarea class="provider-key-input" name="${escapeHtml(item.name)}" rows="4" ${item.required ? 'required' : ''}>${escapeHtml(item.default ?? '')}</textarea>${help}</label>`;
      }
      if (item.type === 'boolean') {
        return `<label>${label} <input type="checkbox" name="${escapeHtml(item.name)}" ${item.default ? 'checked' : ''}>${help}</label>`;
      }
      if (item.type === 'select' && Array.isArray(item.options)) {
        const opts = item.options.map((o) => `<option value="${escapeHtml(o)}"${o === item.default ? ' selected' : ''}>${escapeHtml(o)}</option>`).join('');
        return `<label>${label}<select class="provider-key-input" name="${escapeHtml(item.name)}">${opts}</select>${help}</label>`;
      }
      return `<label>${label}
        <input class="provider-key-input" name="${escapeHtml(item.name)}"
          type="${item.type === 'number' ? 'number' : 'text'}"
          value="${escapeHtml(item.default ?? '')}" ${item.required ? 'required' : ''}>${help}
      </label>`;
    }).join('');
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
        if (field && item.type === 'boolean') inputs[item.name] = field.checked;
        else if (field && field.value !== '') {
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
    <div class="library workflows-canvas-first">
      <p class="settings-hint">Build automations step by step: a Start, then steps that do, decide, and tell you. Drag steps on the canvas and connect them with wires. Everything here works by hand with no AI and no cost — if you have a model connected, it can also draft a flow from your words for you to check and edit.</p>
      <section aria-labelledby="wfDescribeTitle">
        <h3 id="wfDescribeTitle">Describe an automation</h3>
        <div class="kn-mem-controls">
          <input type="text" id="wfDescribe" class="provider-key-input flex-1" placeholder="e.g. Every morning, tell me today's calendar" aria-label="Describe an automation in your words">
          <button class="btn-secondary" id="wfDescribeBtn" type="button">Draft it for me</button>
        </div>
        <div id="wfDescribeOut" role="status"></div>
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
        <div id="wfCanvas"><p class="settings-hint">Open a workflow's canvas from its row above. Add steps from the palette (Start, Do, Think (AI), Decide, Data, Send), drag them, and connect wires from a step's right port. Click a step to set it up in plain fields — expressions and JSON are one click deeper. Test one step, pin sample data, or run the whole flow and watch each step's result. Every edit keeps the previous version — History restores it. A bundle shares a workflow as a file with no keys inside.</p></div>
      </section>
      <section aria-labelledby="wfTemplatesTitle">
        <h3 id="wfTemplatesTitle">Start from a template</h3>
        <div id="wfTemplates" class="wf-template-grid"><p class="settings-hint">Loading templates…</p></div>
      </section>
      <details class="diag-group" data-workflow-create-details>
        <summary>Create from JSON (advanced)</summary>
        <section data-workflow-create>
          <h3>Create workflow</h3>
          <div class="kn-mem-controls">
            <input type="text" id="wfName" class="provider-key-input flex-1" placeholder="Workflow name" aria-label="Workflow name">
            <button class="btn-secondary" id="wfCreateBtn">Create</button>
            <button class="btn-secondary" id="wfPreviewBtn" type="button">Preview execution order</button>
            <label class="btn-secondary">Import bundle
              <input type="file" accept="application/json,.json" id="wfBundleImport" hidden></label>
          </div>
          <textarea id="wfDefinition" class="provider-key-input w-full font-mono" rows="12" style="margin-top:var(--space-4)" aria-label="Workflow definition JSON">${escapeHtml(EXAMPLE)}</textarea>
          <div id="wfCreateStatus" class="settings-hint" role="status"></div>
          <div id="wfPreviewStatus" role="status"></div>
        </section>
      </details>
      <details class="diag-group">
        <summary>Your graph server</summary>
        <section aria-labelledby="wfExternalTitle">
          <h3 id="wfExternalTitle">Your graph server</h3>
          <div id="wfExternal"><p class="settings-hint">Checking…</p></div>
        </section>
      </details>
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
      const warn = (data.warnings || []).length
        ? ` Warnings: ${data.warnings.join(' ')}` : '';
      previewStatus.replaceChildren(`Validated. No workflow was saved or run.${warn}`, order);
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
  void loadTemplates(bodyEl);
  void loadExternal(bodyEl);
    } catch (err) {
      status.textContent = `Create failed: ${err?.message || String(err)}`;
    } finally {
      create.disabled = false;
      createSection.removeAttribute('data-workspace-pending-action');
    }
  });

  bodyEl.querySelector('#wfBundleImport')?.addEventListener('change', async (event) => {
    const file = event.target.files[0];
    if (!file) return;
    const status = bodyEl.querySelector('#wfCreateStatus');
    try {
      const bundle = JSON.parse(await file.text());
      const res = await apiFetch('/workflows/import-bundle', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ bundle }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
      status.textContent = `Imported “${data.name}” (manual trigger).`;
      void loadWorkflows(bodyEl);
    } catch (err) {
      status.textContent = `Import failed: ${err?.message || err}`;
    }
    event.target.value = '';
  });

  // P9-AUTO describe-it drafting: the model drafts, the human approves.
  // The draft is shown first; only the explicit "Open draft" click saves
  // it (disabled — never auto-activated) and opens it on the canvas.
  bodyEl.querySelector('#wfDescribeBtn')?.addEventListener('click', async () => {
    const input = bodyEl.querySelector('#wfDescribe');
    const out = bodyEl.querySelector('#wfDescribeOut');
    const description = input.value.trim();
    if (!description) { out.textContent = 'Describe the automation in a sentence first.'; return; }
    out.textContent = 'Drafting…';
    try {
      const res = await apiFetch('/workflows/ai-assist', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ mode: 'draft', description }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
      const steps = (data.definition.nodes || []).map((n) => n.id).join(' → ');
      out.innerHTML = `<p class="settings-hint">Draft “${escapeHtml(data.name)}”: ${escapeHtml(steps)}. Nothing is saved or switched on yet.</p>
        <button class="btn-primary" id="wfDescribeOpen" type="button">Open draft on canvas</button>`;
      out.querySelector('#wfDescribeOpen').addEventListener('click', async () => {
        const created = await (await apiFetch('/workflows', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ name: data.name, definition: data.definition, trigger: 'manual', enabled: false }),
        })).json();
        if (!created.id) { out.textContent = created.detail || 'Could not open the draft.'; return; }
        await loadWorkflows(bodyEl);
        void openCanvas(bodyEl, created.id);
      });
    } catch (err) {
      out.textContent = err?.message || String(err);
    }
  });

  loadWorkflows(bodyEl);
  void loadTemplates(bodyEl);
  void loadExternal(bodyEl);
  // P4-A4 (F-P2-26): the runs section lists recent runs across all
  // workflows instead of an empty-state message while runs exist.
  void loadRecentRuns(bodyEl);
}

// P7-15 templates gallery: starter definitions from the API; using
// one creates a real workflow and opens it on the canvas.
async function loadTemplates(bodyEl) {
  const box = bodyEl.querySelector('#wfTemplates');
  if (!box) return;
  try {
    const data = await (await apiFetch('/workflows/templates')).json();
    if (!box.isConnected) return;
    box.innerHTML = (data.templates || []).map((t) => `
      <div class="wf-template-card">
        <strong>${escapeHtml(t.name)}</strong>
        <p class="settings-hint">${escapeHtml(t.description)}</p>
        <p class="settings-hint">${escapeHtml(t.category || 'Starters')} · ${(t.definition.nodes || []).length} steps · ${t.needs_ai ? 'needs a model' : 'works without AI'}${t.definition.subgraphs ? ' · subgraph' : ''}</p>
        <button class="btn-secondary btn-sm" type="button" data-template="${escapeHtml(t.id)}">Use template</button>
      </div>`).join('') || '<p class="settings-hint">No templates available.</p>';
    box.querySelectorAll('[data-template]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        btn.disabled = true;
        try {
          const res = await apiFetch(`/workflows/templates/${encodeURIComponent(btn.dataset.template)}/instantiate`, {
            method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}',
          });
          const wf = await res.json();
          if (!res.ok) throw new Error(wf.detail || `HTTP ${res.status}`);
          showToast({ type: 'success', title: `Created “${wf.name}” from template — paused until you switch it on` });
          await loadWorkflows(bodyEl);
          void openCanvas(bodyEl, wf.id);
        } catch (err) {
          showToast({ type: 'error', title: `Template failed: ${err?.message || err}` });
        } finally { btn.disabled = false; }
      });
    });
  } catch {
    if (box.isConnected) box.innerHTML = '<p class="settings-hint">Could not load templates.</p>';
  }
}

// P7-15 external lane: a graph server the user runs themselves.
// Unconfigured is an honest state, never a faked "connected".
async function loadExternal(bodyEl) {
  const box = bodyEl.querySelector('#wfExternal');
  if (!box) return;
  let status;
  try {
    status = await (await apiFetch('/workflows/external/status')).json();
  } catch {
    if (box.isConnected) box.innerHTML = '<p class="settings-hint">Could not check your graph server.</p>';
    return;
  }
  if (!box.isConnected) return;
  const stateLine = status.configured
    ? (status.reachable
      ? `Connected to ${status.base_url}${status.devices?.length ? ` · ${status.devices.join(', ')}` : ''}`
      : `Configured (${status.base_url}) but not answering: ${status.detail}`)
    : status.detail;
  box.innerHTML = `
    <p class="settings-hint" role="status" data-wf-ext-status>${escapeHtml(stateLine)}</p>
    <div class="kn-mem-controls">
      <input type="url" class="provider-key-input flex-1" data-wf-ext-url
        placeholder="http://127.0.0.1:8188" aria-label="Your graph server URL"
        value="${escapeHtml(status.base_url || '')}">
      <button class="btn-secondary" type="button" data-wf-ext-connect>Connect</button>
      ${status.configured ? '<button class="btn-secondary" type="button" data-wf-ext-disconnect>Disconnect</button>' : ''}
    </div>
    <label for="wfExtPrompt">Prompt graph (JSON nodes with class_type)</label>
    <textarea id="wfExtPrompt" class="provider-key-input w-full font-mono" rows="6"
      aria-label="Prompt graph JSON">{"1": {"class_type": "ExampleNode", "inputs": {}}}</textarea>
    <div class="kn-mem-controls">
      <button class="btn-primary" type="button" data-wf-ext-submit ${status.configured ? '' : 'disabled'}>Submit to my server</button>
      <span class="settings-hint" role="status" data-wf-ext-job></span>
    </div>
    <div data-wf-ext-outputs></div>`;
  const say = (msg) => { box.querySelector('[data-wf-ext-status]').textContent = msg; };
  box.querySelector('[data-wf-ext-connect]').addEventListener('click', async () => {
    const url = box.querySelector('[data-wf-ext-url]').value.trim();
    if (!url) { say('Give the URL of a graph server you run, e.g. http://127.0.0.1:8188'); return; }
    try {
      const test = await (await apiFetch('/workflows/external/test', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ base_url: url }),
      })).json();
      const res = await apiFetch('/workflows/external/config', {
        method: 'PUT', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ base_url: url }),
      });
      const saved = await res.json();
      if (!res.ok) throw new Error(saved.detail || `HTTP ${res.status}`);
      say(test.reachable ? `Connected to ${saved.base_url}.` : `Saved ${saved.base_url}, but it is not answering yet: ${test.detail}`);
      void loadExternal(bodyEl);
    } catch (err) { say(`Could not connect: ${err?.message || err}`); }
  });
  box.querySelector('[data-wf-ext-disconnect]')?.addEventListener('click', async () => {
    await apiFetch('/workflows/external/config', {
      method: 'PUT', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ base_url: '' }),
    }).catch(() => {});
    void loadExternal(bodyEl);
  });
  box.querySelector('[data-wf-ext-submit]').addEventListener('click', async () => {
    const jobEl = box.querySelector('[data-wf-ext-job]');
    const outEl = box.querySelector('[data-wf-ext-outputs]');
    let prompt;
    try { prompt = JSON.parse(box.querySelector('#wfExtPrompt').value); }
    catch { jobEl.textContent = 'Prompt graph is not valid JSON.'; return; }
    jobEl.textContent = 'Submitting…';
    try {
      const res = await apiFetch('/workflows/external/submit', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ prompt }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
      jobEl.textContent = `Queued on your server (${data.prompt_id}). Polling…`;
      for (let i = 0; i < 60 && box.isConnected; i += 1) {
        await new Promise((r) => setTimeout(r, 2000));
        const poll = await (await apiFetch(`/workflows/external/jobs/${encodeURIComponent(data.prompt_id)}`)).json();
        jobEl.textContent = `Job ${poll.status}.`;
        const files = Object.entries(poll.outputs || {})
          .map(([nid, names]) => `Node ${nid}: ${names.join(', ')}`).join(' · ');
        if (files) outEl.innerHTML = `<p class="settings-hint">${escapeHtml(files)}</p>`;
        if (['succeeded', 'failed'].includes(poll.status)) break;
      }
    } catch (err) { jobEl.textContent = `Submit failed: ${err?.message || err}`; }
  });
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
      box.innerHTML = '<p class="settings-hint">No workflows yet. Start from a ready-made template below, or create one from JSON.</p><button class="btn-primary btn-sm" id="wfStartTemplate" type="button">Start from a template</button>';
      box.querySelector('#wfStartTemplate')?.addEventListener('click', () => {
        bodyEl.querySelector('#wfTemplates')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
      });
      return;
    }
    box.innerHTML = items.map((w) => `
      <div class="kn-mem wf-list-row" data-id="${escapeHtml(w.id)}" role="group" aria-label="${escapeHtml(w.name)}">
        <span class="kn-mem-content"><strong>${escapeHtml(w.name)}</strong> · trigger ${escapeHtml(w.trigger)}</span>
        <input type="text" class="provider-key-input wf-run-input flex-1" placeholder='Run input JSON, e.g. {"name": "Ada"}' aria-label="Run input JSON">
        <button class="btn-secondary wf-run-btn" type="button">Run</button>
        <button class="btn-secondary wf-runs-btn">Activity</button>
        <button class="btn-secondary wf-canvas-btn">Canvas</button>
        <button class="btn-secondary wf-app-btn" type="button">App form</button>
        <button class="btn-secondary wf-bundle-btn" type="button">Bundle</button>
        <button class="btn-secondary wf-history-btn" type="button">History</button>
        <button class="btn-secondary wf-bulk-btn" type="button" title="Run once per object in a JSON array in the input box (max 20)">Bulk run</button>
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
      row.querySelector('.wf-bundle-btn').addEventListener('click', async () => {
        try {
          const bundle = await (await apiFetch(`/workflows/${encodeURIComponent(id)}/bundle`)).json();
          const url = URL.createObjectURL(new Blob(
            [JSON.stringify(bundle, null, 2)], { type: 'application/json' }));
          const a = document.createElement('a');
          a.href = url; a.download = 'sangam-workflow-bundle.json'; a.click();
          URL.revokeObjectURL(url);
          setRunStatus(state, id, 'Bundle downloaded (no keys inside).');
        } catch (err) { setRunStatus(state, id, `Bundle failed: ${err?.message || err}`); }
      });
      row.querySelector('.wf-history-btn').addEventListener('click', async () => {
        try {
          const data = await (await apiFetch(`/workflows/${encodeURIComponent(id)}/versions`)).json();
          if (!data.versions.length) {
            setRunStatus(state, id, `Version ${data.current_version}; no earlier versions yet.`);
            return;
          }
          const latest = data.versions[0];
          const d = latest.diff_from_current;
          const summary = `Version ${data.current_version}. Previous: v${latest.version} `
            + `(+${d.added_nodes.length}/-${d.removed_nodes.length} nodes, `
            + `${d.changed_nodes.length} changed since). Restore it?`;
          if (await showConfirmDialog({ title: 'Restore previous version?', message: summary, confirmLabel: 'Restore' })) {
            await apiFetch(`/workflows/${encodeURIComponent(id)}/versions/${encodeURIComponent(latest.id)}/restore`,
              { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
            setRunStatus(state, id, 'Restored. The version you replaced is kept in History.');
            void loadWorkflows(bodyEl);
          }
        } catch (err) { setRunStatus(state, id, `History failed: ${err?.message || err}`); }
      });
      row.querySelector('.wf-bulk-btn').addEventListener('click', async () => {
        let inputs;
        try {
          inputs = JSON.parse(field.value || '[]');
          if (!Array.isArray(inputs) || !inputs.length) throw new Error();
        } catch {
          setRunStatus(state, id, 'Bulk run needs a JSON array of inputs, e.g. [{"name":"Ada"},{"name":"Bo"}].');
          return;
        }
        try {
          const data = await (await apiFetch(`/workflows/${encodeURIComponent(id)}/bulk-run`, {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ inputs }),
          })).json();
          setRunStatus(state, id, `Queued ${data.count} run(s). See Activity.`);
        } catch (err) { setRunStatus(state, id, `Bulk run failed: ${err?.message || err}`); }
      });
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
      const stepRows = (r.steps && r.steps.length)
        ? r.steps.map((st) => [st.node_id, st])
        : Object.entries(r.node_results || {});
      const nodes = stepRows.map(([nid, nr]) =>
        `<details class="diag-group"><summary>${escapeHtml(nid)}: ${escapeHtml(nr.status)}${nr.pinned ? ' (pinned sample)' : ''}${nr.attempts > 1 ? ` · ${nr.attempts} attempts` : ''}${typeof nr.duration_ms === 'number' ? ` · ${Math.round(nr.duration_ms)} ms` : ''}${nr.error ? ` — ${escapeHtml(nr.error.slice(0, 120))}` : ''}</summary>`
        + `<span class="settings-hint">Saw: ${escapeHtml(JSON.stringify(nr.input ?? {}).slice(0, 400))}<br>Gave: ${escapeHtml(JSON.stringify(nr.output ?? null).slice(0, 400))}</span>`
        + ` <button class="btn-secondary btn-sm wf-rerun-from-btn" type="button" data-run="${escapeHtml(r.id)}" data-node="${escapeHtml(nid)}" title="Re-run this step and everything after it; earlier steps are reused">Re-run from this step</button></details>`).join('');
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
    box.querySelectorAll('.wf-rerun-from-btn').forEach((btn) => {
      btn.addEventListener('click', () => controlAction(
        btn, `/workflows/${encodeURIComponent(workflowId)}/runs/${encodeURIComponent(btn.dataset.run)}/rerun-from-step`,
        { node_id: btn.dataset.node }, `Re-running from ${btn.dataset.node}`));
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
// ---------------------------------------------------------------------------
// P7-15 graph canvas. Edits the same definition the engine runs (nodes
// carry x/y, which the engine ignores), validates through the same PUT
// endpoint (cycles are a 422, shown inline), and colours nodes from
// the latest run / playground checkpoint / partial-rerun plan.
// Connect by dragging from a node's output port onto another node (or
// click the port, then click the target); the dropdown edge editor
// stays for keyboard users. Shift-click multi-selects for grouping
// into a subgraph. List view is the small-screen fallback.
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
  human_input: { prompt: 'Provide a value' },
  skill: { skill: '', params: {} },
  note: { text: 'Why this step exists' },
  subgraph: { subgraph: '', params: {} },
  trigger: { kind: 'manual' },
  set_data: { fields: { name: '{{input.name}}' } },
  switch: { value: '{{input.kind}}', cases: [{ equals: 'a', label: 'path-a' }], default: 'other' },
  merge: {},
  split: { source: 'input.items' },
  wait: { seconds: 5 },
  http_request: { method: 'GET', url: 'https://example.com' },
  notify: { channel: 'inbox', title: 'Automation', message: '{{input.text}}' },
  calendar_create: { title: '{{input.title}}', starts_at: '{{input.starts_at}}' },
  note_create: { title: '{{input.title}}', body: '{{input.text}}' },
  email: { to: '', subject: '{{input.subject}}', body: '{{input.text}}', mode: 'draft' },
  diagram: { source: 'graph TD\n A-->B' },
  file_read: { path: 'notes.txt' },
  file_write: { path: 'out.txt', content: '{{input.text}}' },
  knowledge_search: { query: '{{input.q}}', top_k: 5 },
  image_generate: { prompt: '{{input.prompt}}' },
  voice_speak: { text: '{{input.text}}' },
  data_transform: { source: 'input.items', op: 'filter', field: '', compare: '==', value: '' },
  date_time: { op: 'now', days: 0, hours: 0 },
  file_list: { path: '.', pattern: '*' },
  file_append: { path: 'log.txt', content: '{{input.text}}\n' },
  calendar_list: { days_ahead: 7, limit: 20 },
  note_search: { query: '', limit: 20 },
  email_list: { query: '', limit: 20 },
  email_draft: { to: '', subject: '{{input.subject}}', body: '{{input.text}}' },
  task_create: { title: '{{input.title}}', priority: 'medium' },
  task_list: { status: '', limit: 20 },
};

const PALETTE_CATEGORIES = ['Start', 'Do', 'Think (AI)', 'Decide', 'Data', 'Send'];

let catalogCache = null;
async function loadCatalog() {
  if (catalogCache) return catalogCache;
  try {
    const data = await (await apiFetch('/workflows/catalog')).json();
    catalogCache = new Map((data.node_types || []).map((t) => [t.type, t]));
  } catch { catalogCache = new Map(); }
  return catalogCache;
}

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
  const catalog = await loadCatalog();
  if (!ownsCanvas()) return;
  const def = wf.definition || { nodes: [], edges: [] };
  def.nodes = def.nodes || [];
  def.edges = def.edges || [];
  def.nodes.forEach((n, i) => {
    if (typeof n.x !== 'number') n.x = 20 + (i % 3) * 220;
    if (typeof n.y !== 'number') n.y = 20 + Math.floor(i / 3) * 110;
  });
  let selectedId = def.nodes[0]?.id || null;
  const multiSelected = new Set();
  let lastResults = null;
  let planSets = null; // {rerun:Set, reuse:Set} preview colouring
  let saved = JSON.stringify(def);
  let busy = false;
  let statusText = '';
  let zoom = 1;
  // Small screens start in list view — dragging tiny nodes is hostile.
  let viewMode = window.matchMedia?.('(max-width: 640px)').matches ? 'list' : 'canvas';
  let connectFrom = null;
  let paletteQuery = '';
  const playground = { outputs: {}, results: {}, next: null, done: false };
  const invalidConfigs = new Map();
  const syncDraft = () => setWorkspaceDraftStatus(box, invalidConfigs.size > 0 || JSON.stringify(def) !== saved);

  function setBusy(value) {
    busy = value;
    box.toggleAttribute('data-workspace-pending-action', busy);
    const save = box.querySelector('#wfCanvasSaveBtn');
    const run = box.querySelector('#wfCanvasRunBtn');
    if (save) save.disabled = busy;
    if (run) run.disabled = busy || state.pending.has(workflowId);
  }

  function showStatus(message) {
    statusText = message;
    const el = box.querySelector('#wfCanvasStatus');
    if (el) el.textContent = message;
  }

  function nodeClass(n) {
    const st = lastResults?.[n.id]?.status || '';
    let cls = `wf-node wf-node-${st}`;
    if (n.id === selectedId) cls += ' wf-node-selected';
    if (multiSelected.has(n.id)) cls += ' wf-node-multi';
    if (planSets?.rerun.has(n.id)) cls += ' wf-node-rerun';
    if (planSets?.reuse.has(n.id)) cls += ' wf-node-reuse';
    if (playground.next === n.id) cls += ' wf-node-next';
    if (connectFrom === n.id) cls += ' wf-node-connecting';
    return cls;
  }

  function render() {
    if (state.canvasTitle) state.canvasTitle.textContent = `Canvas · ${wf.name}`;
    const subgraphNames = Object.keys(def.subgraphs || {});
    box.innerHTML = `
      <div class="wf-canvas-head">
        <strong>${escapeHtml(wf.name)}</strong> <span class="settings-hint">v${wf.version || 1} · drag nodes to move; drag from a node's right port onto another node to connect; shift-click to multi-select for grouping.</span>
        <div class="kn-mem-controls">
          <label>Starts <select id="wfCanvasTrigger" class="provider-key-input" aria-label="How this automation starts">
            ${[['manual', 'When I run it'], ['daily@09:00', 'Every day at 9:00'], ['hourly', 'Every hour'], ['event:email', 'When new email arrives'], ['event:calendar', "When today's calendar changes"], ['event:file', 'When a file changes'], ['event:chat', 'When I send a chat message']]
              .map(([v, label]) => `<option value="${v}"${(wf.trigger || 'manual') === v ? ' selected' : ''}>${label}</option>`).join('')}
            ${wf.trigger && !['manual', 'daily@09:00', 'hourly', 'event:email', 'event:calendar', 'event:file', 'event:chat'].includes(wf.trigger)
              ? `<option value="${escapeHtml(wf.trigger)}" selected>${escapeHtml(wf.trigger)}</option>` : ''}
          </select></label>
          <span class="settings-hint">Webhook and form starts are always available for this automation.</span>
        </div>
        <div class="wf-palette" role="group" aria-label="Step palette">
          <input type="search" id="wfPaletteSearch" class="provider-key-input" placeholder="Search steps…" aria-label="Search steps" value="${escapeHtml(paletteQuery)}">
          ${PALETTE_CATEGORIES.map((cat) => {
            const items = [...catalog.values()].filter((e) => e.category === cat
              && (!paletteQuery || `${e.label} ${e.description} ${e.type}`.toLowerCase().includes(paletteQuery.toLowerCase())));
            if (!items.length) return '';
            return `<div class="wf-palette-group"><span class="settings-hint">${escapeHtml(cat)}</span>
              ${items.map((e) => `<button class="btn-secondary wf-palette-btn" type="button" data-add-type="${escapeHtml(e.type)}" title="${escapeHtml(e.description)}">${escapeHtml(e.label)}</button>`).join('')}
            </div>`;
          }).join('') || '<p class="settings-hint">No step matches that search.</p>'}
        </div>
        <div class="kn-mem-controls">
          <input type="text" id="wfAiAsk" class="provider-key-input flex-1" placeholder="Ask AI to change or explain this flow…" aria-label="Ask AI about this flow">
          <button class="btn-secondary" id="wfAiEditBtn" type="button">AI edit</button>
          <button class="btn-secondary" id="wfAiExplainBtn" type="button">Explain</button>
          <button class="btn-secondary" id="wfAiDebugBtn" type="button">Debug</button>
        </div>
        <div class="kn-mem-controls">
          <button class="btn-secondary" id="wfCanvasViewBtn" type="button">${viewMode === 'canvas' ? 'List view' : 'Canvas view'}</button>
          <button class="btn-secondary" id="wfCanvasZoomOut" type="button" aria-label="Zoom out">−</button>
          <button class="btn-secondary" id="wfCanvasZoomIn" type="button" aria-label="Zoom in">+</button>
          <button class="btn-primary" id="wfCanvasSaveBtn"${busy ? ' disabled' : ''}>Save canvas</button>
          <button class="btn-secondary" id="wfCanvasRunBtn"${busy || state.pending.has(workflowId) ? ' disabled' : ''}>Run</button>
        </div>
        <div class="kn-mem-controls">
          <input type="text" id="wfGroupName" class="provider-key-input" placeholder="Subgraph name" aria-label="Subgraph name">
          <button class="btn-secondary" id="wfGroupBtn" type="button">Group selected into subgraph</button>
          <button class="btn-secondary" id="wfPlanBtn" type="button">Preview re-run plan</button>
          <button class="btn-secondary" id="wfRerunChangedBtn" type="button">Re-run changed</button>
          ${subgraphNames.length ? `<span class="settings-hint">Subgraphs: ${subgraphNames.map(escapeHtml).join(', ')}</span>` : ''}
        </div>
        <p class="settings-hint" id="wfCanvasStatus" role="status"></p>
        <div id="wfPlanOut"></div>
      </div>
      ${viewMode === 'canvas' ? `
      <div class="wf-canvas" id="wfCanvasArea">
        <div class="wf-canvas-inner" style="transform: scale(${zoom})">
          <svg id="wfCanvasEdges" class="wf-canvas-edges"></svg>
          ${def.nodes.map((n) => {
            const st = lastResults?.[n.id]?.status || '';
            return `<div class="${nodeClass(n)}" data-node="${escapeHtml(n.id)}"
              style="left:${n.x}px;top:${n.y}px" role="button" tabindex="0"
              aria-label="Node ${escapeHtml(n.id)} (${escapeHtml(n.type)})">
              <span class="wf-port wf-port-in" data-port-in="${escapeHtml(n.id)}" title="Input"></span>
              <strong>${escapeHtml(n.id)}</strong><span>${escapeHtml(catalog.get(n.type)?.label || n.type)}</span>
              ${st ? `<span class="wf-node-status">${escapeHtml(st)}</span>` : ''}
              <button class="wf-port wf-port-out" data-port-out="${escapeHtml(n.id)}"
                aria-label="Connect from ${escapeHtml(n.id)}" title="Drag or click, then click a target node"></button>
            </div>`;
          }).join('')}
        </div>
      </div>` : `
      <div class="wf-list-view" id="wfCanvasArea">
        <ol class="wf-list-nodes">
          ${def.nodes.map((n) => {
            const st = lastResults?.[n.id]?.status || '';
            const outs = def.edges.filter((e) => e.from === n.id).map((e) => e.to);
            return `<li><button class="btn-secondary wf-list-node${n.id === selectedId ? ' wf-list-node-selected' : ''}" type="button" data-node="${escapeHtml(n.id)}">
              <strong>${escapeHtml(n.id)}</strong> · ${escapeHtml(catalog.get(n.type)?.label || n.type)}${st ? ` · ${escapeHtml(st)}` : ''}${outs.length ? ` → ${outs.map(escapeHtml).join(', ')}` : ''}
            </button></li>`;
          }).join('')}
        </ol>
      </div>`}
      <div class="wf-canvas-editor" id="wfCanvasEditor"></div>
      <section class="wf-playground" aria-labelledby="wfPlaygroundTitle">
        <h4 id="wfPlaygroundTitle">Playground — step through without saving a run</h4>
        <label for="wfPlayInput">Input JSON</label>
        <textarea id="wfPlayInput" class="provider-key-input w-full font-mono" rows="3">{}</textarea>
        <div class="kn-mem-controls">
          <button class="btn-secondary" id="wfPlayStepBtn" type="button">Step one node</button>
          <button class="btn-secondary" id="wfPlayAllBtn" type="button">Run to end</button>
          <button class="btn-secondary" id="wfPlayResetBtn" type="button">Reset</button>
          <span class="settings-hint" role="status" id="wfPlayStatus">${playground.done ? 'Done.' : (playground.next ? `Next: ${escapeHtml(playground.next)}` : '')}</span>
        </div>
        <div id="wfPlayOut">${playgroundOutputHtml()}</div>
      </section>`;
    drawEdges(box);
    showStatus(statusText);
    syncDraft();
    wireCanvas();
    renderEditor();
  }

  function playgroundOutputHtml() {
    const rows = Object.entries(playground.results || {}).map(([nid, r]) => {
      const out = playground.outputs?.[nid];
      const shown = out === undefined ? '' : ` — ${escapeHtml(JSON.stringify(out).slice(0, 300))}`;
      return `<div class="settings-hint">${escapeHtml(nid)}: ${escapeHtml(r.status)}${r.error ? ` — ${escapeHtml(String(r.error).slice(0, 200))}` : ''}${shown}</div>`;
    }).join('');
    return rows;
  }

  function drawEdges(scope) {
    const svg = scope.querySelector('#wfCanvasEdges');
    if (!svg) return;
    const area = scope.querySelector('#wfCanvasArea');
    const w = (area.clientWidth || 700) / zoom;
    const h = (area.clientHeight || 420) / zoom;
    const contentW = Math.max(w, ...def.nodes.map((n) => (n.x || 0) + 190));
    const contentH = Math.max(h, ...def.nodes.map((n) => (n.y || 0) + 100));
    const inner = scope.querySelector('.wf-canvas-inner');
    if (inner) { inner.style.width = `${contentW}px`; inner.style.height = `${contentH}px`; }
    svg.style.width = `${contentW}px`;
    svg.style.height = `${contentH}px`;
    svg.setAttribute('viewBox', `0 0 ${contentW} ${contentH}`);
    svg.innerHTML = `<defs><marker id="wfArrow" viewBox="0 0 10 10" refX="9" refY="5"
        markerWidth="7" markerHeight="7" orient="auto-start-reverse">
        <path d="M0,0 L10,5 L0,10 z" class="wf-arrow"></path></marker></defs>`
      + def.edges.map((e) => {
        const a = def.nodes.find((n) => n.id === e.from);
        const b = def.nodes.find((n) => n.id === e.to);
        if (!a || !b) return '';
        const x1 = a.x + 152; const y1 = a.y + 30;
        const x2 = b.x - 4; const y2 = b.y + 30;
        const bend = Math.max(40, Math.abs(x2 - x1) / 2);
        return `<path d="M${x1},${y1} C${x1 + bend},${y1} ${x2 - bend},${y2} ${x2},${y2}"
          class="wf-edge" fill="none" marker-end="url(#wfArrow)" />`;
      }).join('');
  }

  function addEdge(from, to, on = '') {
    if (from === to) { showToast({ type: 'error', title: 'A node cannot connect to itself' }); return; }
    if (!def.edges.some((e) => e.from === from && e.to === to && (e.on || '') === on)) {
      def.edges.push(on ? { from, to, on } : { from, to });
      showStatus(`Connected ${from} → ${to}. Save to keep it.`);
    }
    connectFrom = null;
    render();
  }

  function groupSelected() {
    const ids = multiSelected.size ? [...multiSelected] : (selectedId ? [selectedId] : []);
    const name = (box.querySelector('#wfGroupName')?.value || '').trim()
      .replace(/[^A-Za-z0-9_-]+/g, '_');
    if (!ids.length) { showStatus('Select at least one node first (shift-click for several).'); return; }
    if (!name) { showStatus('Give the subgraph a name first.'); return; }
    def.subgraphs = def.subgraphs || {};
    if (def.subgraphs[name]) { showStatus(`A subgraph named “${name}” already exists.`); return; }
    const grouped = def.nodes.filter((n) => ids.includes(n.id));
    if (grouped.some((n) => n.type === 'subgraph')) {
      showStatus('A subgraph instance cannot be grouped again here — expand it first.');
      return;
    }
    def.subgraphs[name] = {
      nodes: grouped.map((n) => ({ ...n })),
      edges: def.edges.filter((e) => ids.includes(e.from) && ids.includes(e.to)),
    };
    let instance = name;
    let i = 1;
    while (def.nodes.some((n) => n.id === instance && !ids.includes(n.id))) instance = `${name}${++i}`;
    const first = grouped[0];
    const rewriteRef = (value) => {
      if (typeof value === 'string') {
        return value.replace(/nodes\.([A-Za-z0-9_-]+)/g,
          (m, id) => (ids.includes(id) ? `nodes.${instance}.${id}` : m));
      }
      if (Array.isArray(value)) return value.map(rewriteRef);
      if (value && typeof value === 'object') {
        return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, rewriteRef(v)]));
      }
      return value;
    };
    def.nodes = def.nodes.filter((n) => !ids.includes(n.id));
    for (const n of def.nodes) {
      n.config = rewriteRef(n.config || {});
      if (n.run_if) n.run_if = rewriteRef(n.run_if);
    }
    def.edges = def.edges
      .filter((e) => !(ids.includes(e.from) && ids.includes(e.to)))
      .map((e) => ({
        from: ids.includes(e.from) ? instance : e.from,
        to: ids.includes(e.to) ? instance : e.to,
      }))
      .filter((e) => e.from !== e.to);
    def.edges = def.edges.filter((e, idx) =>
      def.edges.findIndex((x) => x.from === e.from && x.to === e.to) === idx);
    def.nodes.push({ id: instance, type: 'subgraph',
      config: { subgraph: name, params: {} }, x: first.x, y: first.y });
    multiSelected.clear();
    selectedId = instance;
    showStatus(`Grouped ${ids.join(', ')} into subgraph “${name}”. Save to keep it.`);
    render();
  }

  function expandInstance(node) {
    const name = node.config?.subgraph;
    const inner = def.subgraphs?.[name];
    if (!inner) { showStatus(`Subgraph “${name}” is not defined.`); return; }
    const prefix = `${node.id}_`;
    const innerNodes = (inner.nodes || []).map((n, idx) => ({
      ...JSON.parse(JSON.stringify(n)),
      id: `${prefix}${n.id}`,
      x: (node.x || 20) + (idx % 3) * 220,
      y: (node.y || 20) + Math.floor(idx / 3) * 110,
      config: JSON.parse(JSON.stringify(n.config || {})
        .replace(/nodes\.([A-Za-z0-9_-]+)/g, `nodes.${prefix}$1`)),
    }));
    const hasIn = new Set((inner.edges || []).map((e) => e.to));
    const hasOut = new Set((inner.edges || []).map((e) => e.from));
    const entries = innerNodes.filter((n) => !hasIn.has(n.id.slice(prefix.length))).map((n) => n.id);
    const exits = innerNodes.filter((n) => !hasOut.has(n.id.slice(prefix.length))).map((n) => n.id);
    def.nodes = def.nodes.filter((n) => n.id !== node.id).concat(innerNodes);
    def.edges = def.edges.flatMap((e) => {
      if (e.to === node.id) return entries.map((t) => ({ from: e.from, to: t }));
      if (e.from === node.id) return exits.map((f) => ({ from: f, to: e.to }));
      return [e];
    }).concat((inner.edges || []).map((e) => ({ from: `${prefix}${e.from}`, to: `${prefix}${e.to}` })));
    selectedId = innerNodes[0]?.id || null;
    showStatus(`Expanded “${node.id}” back into ${innerNodes.length} nodes.`);
    render();
  }

  function renderEditor() {
    const ed = box.querySelector('#wfCanvasEditor');
    if (!ed) return;
    const node = def.nodes.find((n) => n.id === selectedId);
    if (!node) { ed.innerHTML = '<p class="settings-hint">Select a node to edit it.</p>'; return; }
    const last = lastResults?.[node.id];
    const meta = catalog.get(node.type);
    const fields = (meta?.fields || []).map((f) => {
      const rawValue = node.config?.[f.name] ?? f.default ?? '';
      const value = (rawValue && typeof rawValue === 'object')
        ? JSON.stringify(rawValue) : rawValue;
      if (f.kind === 'select') {
        return `<label>${escapeHtml(f.label)} <select class="provider-key-input" data-wf-field="${escapeHtml(f.name)}">
          ${(f.options || []).map((o) => `<option value="${escapeHtml(o)}"${o === value ? ' selected' : ''}>${escapeHtml(o)}</option>`).join('')}
        </select></label>`;
      }
      if (f.kind === 'textarea') {
        return `<label>${escapeHtml(f.label)}<textarea class="provider-key-input w-full" rows="3" data-wf-field="${escapeHtml(f.name)}">${escapeHtml(value)}</textarea></label>`;
      }
      return `<label>${escapeHtml(f.label)} <input class="provider-key-input" data-wf-field="${escapeHtml(f.name)}"
        type="${f.kind === 'number' ? 'number' : 'text'}" value="${escapeHtml(value)}"></label>`;
    }).join('');
    ed.innerHTML = `
      <h4>Node: ${escapeHtml(node.id)}${meta ? ` <span class="settings-hint">${escapeHtml(meta.description)}</span>` : ''}</h4>
      <div class="kn-mem-controls">
        <label>Type <select id="wfEdType" class="provider-key-input">
          ${Object.keys(CANVAS_NODE_TYPES).map((t) => `<option value="${t}"${t === node.type ? ' selected' : ''}>${escapeHtml(catalog.get(t)?.label || t)}</option>`).join('')}
        </select></label>
        <label>Run only if <input type="text" id="wfEdRunIf" class="provider-key-input" placeholder="{{nodes.check.branch}}" value="${escapeHtml(node.run_if || '')}"></label>
        ${node.type === 'subgraph' ? '<button class="btn-secondary" id="wfEdExpand" type="button">Expand subgraph</button>' : ''}
        <button class="btn-secondary" id="wfEdDelete">Delete step</button>
      </div>
      <div class="field-stack" data-wf-fields>${fields}</div>
      <div class="kn-mem-controls">
        <label>If this step fails <select id="wfEdOnError" class="provider-key-input">
          <option value="stop"${!['continue', 'branch'].includes(node.on_error) ? ' selected' : ''}>Stop the flow</option>
          <option value="continue"${node.on_error === 'continue' ? ' selected' : ''}>Keep going</option>
          <option value="branch"${node.on_error === 'branch' ? ' selected' : ''}>Run the rescue path (wires marked “if it fails”)</option>
        </select></label>
        <label>Retry <input type="number" id="wfEdRetries" class="provider-key-input" min="0" max="5" step="1" value="${node.retries || 0}" aria-label="Times to retry this step"> times</label>
        <label>Wait <input type="number" id="wfEdRetryDelay" class="provider-key-input" min="0" max="60" step="1" value="${node.retry_delay_seconds ?? ''}" placeholder="brief" aria-label="Seconds to wait before the first retry; each retry waits twice as long"> s before retrying (doubles each time)</label>
        <button class="btn-secondary" id="wfEdTest" type="button">Test this step</button>
        <span class="settings-hint" id="wfEdTestOut" role="status"></span>
      </div>
      <details class="diag-group">
        <summary>Advanced: expressions, pinned sample data, JSON</summary>
        <label><input type="checkbox" id="wfEdPinToggle"${'pinned_output' in node ? ' checked' : ''}> Pin sample data (step does not run; later steps use this)</label>
        <textarea id="wfEdPin" class="provider-key-input w-full font-mono" rows="3" aria-label="Pinned sample data (JSON)">${escapeHtml('pinned_output' in node ? JSON.stringify(node.pinned_output) : '{"sample": true}')}</textarea>
        <label for="wfEdConfig">Config (JSON)</label>
        <textarea id="wfEdConfig" aria-invalid="${invalidConfigs.has(node.id)}" aria-describedby="wfConfigHint" class="provider-key-input w-full font-mono" rows="6">${escapeHtml(invalidConfigs.get(node.id) ?? JSON.stringify(node.config || {}, null, 2))}</textarea>
        <p id="wfConfigHint" class="settings-hint"${invalidConfigs.has(node.id) ? '' : ' hidden'}>Enter a valid JSON object to save this step.</p>
      </details>
      ${last ? `<details class="diag-group"><summary>Last run: ${escapeHtml(last.status)}${last.pinned ? ' (pinned sample)' : ''}</summary>
        ${last.error ? `<p class="settings-hint">${escapeHtml(last.error.slice(0, 300))}</p>` : ''}
        <p class="settings-hint">Saw: ${escapeHtml(JSON.stringify(last.input ?? {}).slice(0, 400))}</p>
        <p class="settings-hint">Gave: ${escapeHtml(JSON.stringify(last.output ?? null).slice(0, 400))}</p></details>` : ''}
      <div class="kn-mem-controls">
        <label>Edge from <select id="wfEdFrom" class="provider-key-input">${def.nodes.map((n) => `<option value="${escapeHtml(n.id)}">${escapeHtml(n.id)}</option>`).join('')}</select></label>
        <label>to <select id="wfEdTo" class="provider-key-input">${def.nodes.map((n) => `<option value="${escapeHtml(n.id)}">${escapeHtml(n.id)}</option>`).join('')}</select></label>
        <label>when <select id="wfEdEdgeOn" class="provider-key-input" aria-label="When this wire runs">
          <option value="">normally</option>
          <option value="success">only if it works</option>
          <option value="error">only if it fails (rescue path)</option>
        </select></label>
        <button class="btn-secondary" id="wfEdAddEdge">Add edge</button>
      </div>
      <div>${def.edges.map((e) => `<span class="lib-kind">${escapeHtml(e.from)} → ${escapeHtml(e.to)}${e.on === 'error' ? ' (if it fails)' : e.on === 'success' ? ' (if it works)' : ''} <button class="icon-btn wf-edge-del" data-from="${escapeHtml(e.from)}" data-to="${escapeHtml(e.to)}" data-on="${escapeHtml(e.on || '')}" aria-label="Delete edge">×</button></span> `).join('') || '<p class="settings-hint">No edges yet.</p>'}</div>`;
    ed.querySelectorAll('[data-wf-field]').forEach((field) => {
      field.addEventListener('input', () => {
        const metaField = (meta?.fields || []).find((f) => f.name === field.dataset.wfField);
        node.config = node.config || {};
        let nextValue = metaField?.kind === 'number'
          ? Number(field.value) : field.value;
        if (['fields', 'cases', 'headers', 'params', 'value'].includes(field.dataset.wfField)) {
          try { nextValue = JSON.parse(field.value); } catch { /* keep text until valid */ }
        }
        node.config[field.dataset.wfField] = nextValue;
        invalidConfigs.delete(node.id);
        const json = ed.querySelector('#wfEdConfig');
        if (json) json.value = JSON.stringify(node.config, null, 2);
        syncDraft();
      });
    });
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
    ed.querySelector('#wfEdOnError')?.addEventListener('change', (e) => {
      if (['continue', 'branch'].includes(e.target.value)) node.on_error = e.target.value;
      else delete node.on_error;
      syncDraft();
    });
    ed.querySelector('#wfEdRetries')?.addEventListener('input', (e) => {
      const value = Math.max(0, Math.min(5, Number(e.target.value) || 0));
      if (value) node.retries = value; else delete node.retries;
      syncDraft();
    });
    ed.querySelector('#wfEdRetryDelay')?.addEventListener('input', (e) => {
      const value = Number(e.target.value);
      if (e.target.value !== '' && Number.isFinite(value)) {
        node.retry_delay_seconds = Math.max(0, Math.min(60, value));
      } else delete node.retry_delay_seconds;
      syncDraft();
    });
    const applyPin = () => {
      const toggle = ed.querySelector('#wfEdPinToggle');
      if (!toggle?.checked) { delete node.pinned_output; syncDraft(); return; }
      try {
        node.pinned_output = JSON.parse(ed.querySelector('#wfEdPin').value || 'null');
      } catch { node.pinned_output = ed.querySelector('#wfEdPin').value; }
      syncDraft();
    };
    ed.querySelector('#wfEdPinToggle')?.addEventListener('change', applyPin);
    ed.querySelector('#wfEdPin')?.addEventListener('input', applyPin);
    ed.querySelector('#wfEdTest')?.addEventListener('click', async () => {
      const out = ed.querySelector('#wfEdTestOut');
      out.textContent = 'Testing…';
      let input = {};
      try { input = JSON.parse(box.querySelector('#wfPlayInput')?.value || '{}'); } catch { /* sample input optional */ }
      try {
        const res = await apiFetch('/workflows/test-node', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ node, input, node_outputs: playground.outputs || {} }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
        out.textContent = data.status === 'succeeded'
          ? `Works — gave: ${JSON.stringify(data.output).slice(0, 200)}`
          : `${data.status}: ${data.error || data.prompt || ''}`;
      } catch (err) { out.textContent = `Test failed: ${err?.message || err}`; }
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
    ed.querySelector('#wfEdExpand')?.addEventListener('click', () => expandInstance(node));
    ed.querySelector('#wfEdDelete').addEventListener('click', () => {
      def.nodes = def.nodes.filter((n) => n.id !== node.id);
      def.edges = def.edges.filter((e) => e.from !== node.id && e.to !== node.id);
      invalidConfigs.delete(node.id);
      multiSelected.delete(node.id);
      selectedId = def.nodes[0]?.id || null;
      render();
    });
    ed.querySelector('#wfEdAddEdge').addEventListener('click', () => {
      addEdge(ed.querySelector('#wfEdFrom').value, ed.querySelector('#wfEdTo').value,
        ed.querySelector('#wfEdEdgeOn')?.value || '');
    });
    ed.querySelectorAll('.wf-edge-del').forEach((btn) => {
      btn.addEventListener('click', () => {
        def.edges = def.edges.filter((e) => !(e.from === btn.dataset.from && e.to === btn.dataset.to && (e.on || '') === (btn.dataset.on || '')));
        render();
      });
    });
  }

  async function latestRunId() {
    const data = await (await apiFetch(`/workflows/${encodeURIComponent(workflowId)}/runs`)).json();
    return (data.runs || [])[0]?.id || null;
  }

  function wireCanvas() {
    box.querySelector('#wfCanvasViewBtn').addEventListener('click', () => {
      viewMode = viewMode === 'canvas' ? 'list' : 'canvas';
      render();
    });
    box.querySelector('#wfCanvasZoomIn').addEventListener('click', () => {
      zoom = Math.min(2, +(zoom + 0.2).toFixed(2)); render();
    });
    box.querySelector('#wfCanvasZoomOut').addEventListener('click', () => {
      zoom = Math.max(0.4, +(zoom - 0.2).toFixed(2)); render();
    });
    box.querySelector('#wfGroupBtn').addEventListener('click', groupSelected);
    box.querySelector('#wfPlanBtn').addEventListener('click', async () => {
      try {
        const runId = await latestRunId();
        if (!runId) { showStatus('No previous run to compare against — run the workflow first.'); return; }
        const res = await apiFetch(
          `/workflows/${encodeURIComponent(workflowId)}/runs/${encodeURIComponent(runId)}/rerun-plan`,
          { method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ definition: def }) });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
        planSets = { rerun: new Set(data.plan.rerun || []), reuse: new Set(data.plan.reuse || []) };
        showStatus(`Re-run plan vs last run: re-running ${(data.plan.rerun || []).join(', ') || 'nothing'}; `
          + `reusing ${(data.plan.reuse || []).join(', ') || 'nothing'}`
          + (data.plan.fingerprints_missing ? ' (old run has no fingerprints, so nothing is provably unchanged)' : '')
          + '. Nothing was executed.');
        render();
      } catch (err) { showStatus(`Plan failed: ${err?.message || err}`); }
    });
    box.querySelector('#wfRerunChangedBtn').addEventListener('click', async () => {
      try {
        const runId = await latestRunId();
        if (!runId) { showStatus('No previous run to re-run changed steps from.'); return; }
        const data = await (await apiFetch(
          `/workflows/${encodeURIComponent(workflowId)}/runs/${encodeURIComponent(runId)}/rerun-changed`,
          { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' })).json();
        const plan = data.plan || {};
        showStatus(`Partial re-run ${data.status}: re-running ${(plan.rerun || []).join(', ') || 'nothing'}; reusing ${(plan.reuse || []).join(', ') || 'nothing'}.`);
        if (data.id && data.status === 'running') void pollRun(bodyEl, { id: workflowId, name: wf.name }, data.id);
        void loadRuns(bodyEl, { id: workflowId, name: wf.name });
      } catch (err) { showStatus(`Re-run changed failed: ${err?.message || err}`); }
    });
    const playStep = async (steps) => {
      const status = box.querySelector('#wfPlayStatus');
      let input;
      try { input = JSON.parse(box.querySelector('#wfPlayInput').value || '{}'); }
      catch { status.textContent = 'Input is not valid JSON.'; return; }
      status.textContent = 'Stepping…';
      try {
        const res = await apiFetch('/workflows/playground/step', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ definition: def, input,
            outputs: playground.outputs, node_results: playground.results, steps }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
        playground.outputs = data.outputs || {};
        playground.results = data.node_results || {};
        playground.next = data.next_node;
        playground.done = data.done;
        lastResults = playground.results;
        const inputValue = box.querySelector('#wfPlayInput').value;
        render();
        box.querySelector('#wfPlayInput').value = inputValue;
        box.querySelector('#wfPlayStatus').textContent = data.error
          ? `Stopped: ${data.error}` : (data.done ? 'Done — every node ran.' : `Next: ${data.next_node}`);
      } catch (err) { status.textContent = `Step failed: ${err?.message || err}`; }
    };
    box.querySelector('#wfPlayStepBtn').addEventListener('click', () => playStep(1));
    box.querySelector('#wfPlayAllBtn').addEventListener('click', () => playStep(50));
    box.querySelector('#wfPlayResetBtn').addEventListener('click', () => {
      playground.outputs = {}; playground.results = {};
      playground.next = null; playground.done = false;
      lastResults = null;
      render();
    });
    box.querySelector('#wfPaletteSearch')?.addEventListener('input', (e) => {
      paletteQuery = e.target.value;
      render();
      const search = box.querySelector('#wfPaletteSearch');
      search?.focus();
      search?.setSelectionRange(search.value.length, search.value.length);
    });
    box.querySelectorAll('[data-add-type]').forEach((btn) => {
      btn.addEventListener('click', () => addNodeOfType(btn.dataset.addType));
    });
    const aiAsk = async (mode) => {
      const ask = box.querySelector('#wfAiAsk').value.trim()
        || (mode === 'explain' ? 'What does this automation do?' : '');
      if (!ask) { showStatus('Tell the AI what to change first.'); return; }
      showStatus(mode === 'edit' ? 'AI is drafting the change…' : 'Asking…');
      try {
        const res = await apiFetch('/workflows/ai-assist', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ mode, description: ask, definition: def }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
        if (mode === 'edit') {
          def.nodes = data.definition.nodes || [];
          def.edges = data.definition.edges || [];
          if (data.definition.subgraphs) def.subgraphs = data.definition.subgraphs;
          def.nodes.forEach((n, i) => {
            if (typeof n.x !== 'number') n.x = 20 + (i % 3) * 220;
            if (typeof n.y !== 'number') n.y = 20 + Math.floor(i / 3) * 110;
          });
          selectedId = def.nodes[0]?.id || null;
          render();
          showStatus('AI draft applied to the canvas — check it, then Save. Nothing was switched on.');
        } else {
          showStatus(data.explanation || '');
        }
      } catch (err) { showStatus(err?.message || String(err)); }
    };
    box.querySelector('#wfAiEditBtn')?.addEventListener('click', () => aiAsk('edit'));
    box.querySelector('#wfAiExplainBtn')?.addEventListener('click', () => aiAsk('explain'));
    box.querySelector('#wfAiDebugBtn')?.addEventListener('click', () => aiAsk('debug'));
    box.querySelector('#wfCanvasTrigger')?.addEventListener('change', (e) => {
      wf.trigger = e.target.value;
      syncDraft();
      showStatus('Start changed — Save to keep it.');
    });
    function addNodeOfType(type) {
      let base = type;
      let i = 1;
      while (def.nodes.some((n) => n.id === base)) base = `${type}${++i}`;
      const config = { ...(CANVAS_NODE_TYPES[type] || {}) };
      if (type === 'subgraph') config.subgraph = Object.keys(def.subgraphs || {})[0] || '';
      def.nodes.push({ id: base, type, config,
        x: 20 + (def.nodes.length % 3) * 220, y: 20 + Math.floor(def.nodes.length / 3) * 110 });
      selectedId = base;
      render();
    }
    box.querySelector('#wfCanvasSaveBtn').addEventListener('click', async () => {
      if (busy) return;
      if (invalidConfigs.size) {
        showStatus('Fix the invalid node configuration before saving.');
        return;
      }
      const submitted = JSON.stringify(def);
      setBusy(true);
      showStatus('Saving canvas…');
      try {
        const res = await apiFetch(`/workflows/${encodeURIComponent(workflowId)}`, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            name: wf.name, definition: JSON.parse(submitted), trigger: wf.trigger || 'manual', enabled: wf.enabled !== false,
          }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
        if (!ownsCanvas()) return;
        wf.version = data.version;
        saved = submitted;
        syncDraft();
        showStatus(`Saved (v${data.version}).`);
        showToast({ type: 'success', title: 'Workflow saved' });
        void loadWorkflows(bodyEl);
      } catch (err) {
        if (ownsCanvas()) showStatus(`Save failed: ${err?.message || String(err)}`);
      } finally {
        if (ownsCanvas()) setBusy(false);
      }
    });
    box.querySelector('#wfCanvasRunBtn').addEventListener('click', async () => {
      if (busy) return;
      const release = beginWorkflowRun(state, workflowId, 'Running workflow…');
      if (!release) return;
      const workflow = { id: workflowId, name: wf.name };
      setBusy(true);
      showStatus('Running workflow…');
      void loadRuns(bodyEl, workflow);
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
        if (data.id && data.status === 'running') void pollRun(bodyEl, workflow, data.id);
        render();
        if (state.selection?.id === workflowId) void loadRuns(bodyEl, workflow);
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
    box.querySelectorAll('[data-node]').forEach((el) => {
      el.addEventListener('click', (event) => {
        if (event.target.closest('[data-port-out]')) return;
        const id = el.dataset.node;
        if (connectFrom && connectFrom !== id) { addEdge(connectFrom, id); return; }
        if (event.shiftKey) {
          if (multiSelected.has(id)) multiSelected.delete(id); else multiSelected.add(id);
          selectedId = id;
          render();
          return;
        }
        selectedId = id;
        render();
      });
      el.addEventListener('keydown', (event) => {
        if (event.key !== 'Enter' && event.key !== ' ') return;
        event.preventDefault();
        selectedId = el.dataset.node;
        renderEditor();
      });
      el.addEventListener('pointerdown', (e) => {
        if (e.target.closest('[data-port-out]') || viewMode !== 'canvas') return;
        const node = def.nodes.find((n) => n.id === el.dataset.node);
        if (!node) return;
        const startX = e.clientX / zoom - node.x;
        const startY = e.clientY / zoom - node.y;
        const move = (ev) => {
          if (!el.isConnected) { up(); return; }
          node.x = Math.max(0, ev.clientX / zoom - startX);
          node.y = Math.max(0, ev.clientY / zoom - startY);
          el.style.left = `${node.x}px`;
          el.style.top = `${node.y}px`;
          drawEdges(box);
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
    box.querySelectorAll('[data-port-out]').forEach((port) => {
      port.addEventListener('click', (event) => {
        event.stopPropagation();
        connectFrom = connectFrom === port.dataset.portOut ? null : port.dataset.portOut;
        showStatus(connectFrom
          ? `Connecting from ${connectFrom} — click a target node (or drag the port onto it).`
          : '');
        render();
      });
      port.addEventListener('pointerdown', (event) => {
        event.stopPropagation();
        const from = port.dataset.portOut;
        const up = (ev) => {
          document.removeEventListener('pointerup', up);
          const target = document.elementFromPoint(ev.clientX, ev.clientY)
            ?.closest?.('[data-node]');
          if (target && target.dataset.node !== from) addEdge(from, target.dataset.node);
        };
        document.addEventListener('pointerup', up);
      });
    });
  }

  render();
}
