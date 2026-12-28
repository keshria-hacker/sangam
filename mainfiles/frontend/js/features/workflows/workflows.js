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
import { apiFetch, plainApiMessage } from '../../shared/http.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { escapeHtml, prefersReducedMotion, setWorkspaceDraftStatus, syncRovingTabStops, plural } from '../../shared/utils.js';
import { showToast } from '../../shared/toast.js';
import { rememberedCount, rememberCount, skeletonCards, skeletonRows } from '../../shared/surface.js';
import { popOverlayHistory, pushOverlayHistory } from '../../shared/focus_trap.js';

// RX-C: phone Back is the canvas/app-form's Cancel — it closes
// only that editor, asking about unsaved changes exactly as the
// Close button does and staying armed while a save/run is in
// flight or the person keeps editing, instead of switching tab
// underneath and leaving it open unseen (measured 390px: Back
// from a dirty canvas landed on Chat). Navigated away from by
// tap, Back first lands back on this tab/section still armed
// ('suspend'); manual closes disarm, so no dead Back remains.
function armCanvasBack(box, handler) {
  let armed = false;
  let suspended = false;
  let dead = false;
  const rearm = () => {
    if (!dead && !armed && box.isConnected) {
      armed = true;
      pushOverlayHistory(closer);
    }
  };
  const closer = () => {
    armed = false;
    if (!box.isConnected) { history.back(); return undefined; }
    if (!box.offsetParent) {
      if (!suspended) { suspended = true; armed = true; return 'suspend'; }
      return 'pass';
    }
    suspended = false;
    return handler(rearm);
  };
  const onVisible = () => {
    if (!box.isConnected) { disarm(); return; }
    if (box.offsetParent) rearm();
  };
  const onTap = () => setTimeout(onVisible, 0);
  document.addEventListener('sangam:tab-changed', onVisible);
  document.addEventListener('sangam:section-selected', onVisible);
  document.addEventListener('click', onTap, true);
  rearm();
  const disarm = () => {
    dead = true;
    document.removeEventListener('sangam:tab-changed', onVisible);
    document.removeEventListener('sangam:section-selected', onVisible);
    document.removeEventListener('click', onTap, true);
    if (armed) { armed = false; popOverlayHistory(closer); }
  };
  return disarm;
}
const canvasDisarms = new WeakMap();
function disarmCanvasBack(box) {
  canvasDisarms.get(box)?.();
  canvasDisarms.delete(box);
}
const CANVAS_PLACEHOLDER = '<p class="settings-hint">Open a workflow\'s canvas from its row above. Add steps from the palette (Start, Do, Think (AI), Decide, Data, Send), drag them, and connect wires from a step\'s right port. Click a step to set it up in plain fields — expressions and JSON are one click deeper. Test one step, pin sample data, or run the whole flow and watch each step\'s result. Every edit keeps the previous version — History restores it. A bundle shares a workflow as a file with no keys inside.</p>';
function closeCanvasBox(bodyEl, box, opener, focusLabel) {
  disarmCanvasBack(box);
  canvasLoads.set(box, {});
  delete box.dataset.workflowId;
  setWorkspaceDraftStatus(box, false);
  const state = workflowViews.get(bodyEl);
  if (state?.canvasTitle) state.canvasTitle.textContent = 'How workflows work';
  box.innerHTML = CANVAS_PLACEHOLDER;
  const target = [...bodyEl.querySelectorAll('button')]
      .find((b) => b.getAttribute('aria-label') === focusLabel)
    || (opener?.isConnected ? opener : null);
  target?.focus();
}


const canvasLoads = new WeakMap();
const workflowViews = new WeakMap();

const EXAMPLE = JSON.stringify({
  nodes: [
    { id: 'greet', type: 'text', config: { template: 'Hello {{input.name}}' } },
    { id: 'shout', type: 'transform', config: { op: 'upper' } },
  ],
  edges: [{ from: 'greet', to: 'shout' }],
}, null, 2);

// SB-02: before a workflow with send steps is switched on, saved
// while on, stepped in the playground or test-run, the owner sees
// the exact recipient/destination (server-computed) and confirms
// exactly that. The returned ack hash is bound to those effects;
// editing a recipient invalidates it and asks again.
const sendPreviewCache = new Map();
const sendConfirmed = new Set();
async function confirmSendAck(definition, actionLabel) {
  const key = JSON.stringify(definition);
  let preview = sendPreviewCache.get(key);
  if (!preview) {
    const res = await apiFetch('/workflows/effect-preview', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ definition }),
    });
    preview = await res.json();
    if (!res.ok) throw new Error(plainApiMessage(res.status, preview.detail));
    sendPreviewCache.set(key, preview);
  }
  if (!preview.send_effects?.length) return { ok: true, ack: null };
  // Same exact definition already confirmed this session (e.g.
  // playground stepping): do not nag per step. Any edit changes
  // the key and asks again.
  if (sendConfirmed.has(key)) return { ok: true, ack: preview.effect_ack_hash };
  const lines = preview.send_effects.map((e) => `• Step ${e.node}: ${e.detail}`).join('\n');
  const ok = await showConfirmDialog({
    title: 'This workflow can send things by itself',
    message: `${lines}\n\n${actionLabel} only if every recipient and destination above is exactly right. Nothing is sent until it runs.`,
    confirmLabel: actionLabel,
    danger: false,
  });
  if (ok) sendConfirmed.add(key);
  return { ok, ack: ok ? preview.effect_ack_hash : null };
}

let appFormSeq = 0;
async function openAppForm(bodyEl, workflow) {
  // P3-76 App Mode: named inputs only, rendered as a simple form in
  // the canvas section; submitting queues the normal workflow run.
  const state = workflowViews.get(bodyEl);
  const canvas = state?.canvas;
  if (!canvas) return;
  // RX-C: opening the app form used to silently destroy a dirty
  // canvas (or a half-filled app form) in the same box; ask first,
  // and never while a save/run is in flight.
  if (canvas.hasAttribute('data-workspace-pending-action')) return;
  if (canvas.dataset.workspaceDraft === 'true') {
    const approvedDiscard = await showConfirmDialog({
      title: 'Discard unsaved changes?',
      message: 'Your unsaved changes in this section will be permanently removed.',
      confirmLabel: 'Discard changes',
    });
    if (!approvedDiscard) return;
  }
  const opener = document.activeElement;
  disarmCanvasBack(canvas);
  delete canvas.dataset.workflowId;
  setWorkspaceDraftStatus(canvas, false);
  const seq = ++appFormSeq;
  canvas.innerHTML = '<p class="settings-hint" role="status">Loading app form…</p>';
  try {
    const schema = await (await apiFetch(`/workflows/${encodeURIComponent(workflow.id)}/app`)).json();
    if (seq !== appFormSeq || !canvas.isConnected) return;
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
        <button class="btn-primary" type="submit"${workflow.enabled ? '' : ' disabled title="Switch this workflow on first, then run it."'}>Run app</button>
        <button class="btn-secondary" type="button" data-wf-app-close>Close</button>
        ${workflow.enabled ? '' : '<p class="settings-hint">This workflow is switched off. Switch it on in the list above first — you will be shown any send steps to confirm.</p>'}
      </form>
      <p role="status" data-wf-app-status></p>`;
    let appRunPending = false;
    const appForm = canvas.querySelector('[data-wf-app-form]');
    const appWords = () => JSON.stringify(
      [...appForm.querySelectorAll('input, select, textarea')]
        .map((el) => (el.type === 'checkbox' ? el.checked : el.value)));
    const appBaseline = appWords();
    const syncAppDraft = () => setWorkspaceDraftStatus(
      canvas, appWords() !== appBaseline);
    appForm.addEventListener('input', syncAppDraft);
    appForm.addEventListener('change', syncAppDraft);
    const cancelAppForm = async (rearm) => {
      if (appRunPending) { rearm?.(); return; }
      if (appWords() !== appBaseline) {
        const judged = appWords();
        const ok = await showConfirmDialog({
          title: 'Discard your unsaved app form changes?',
          message: 'What you typed has not been run. '
            + 'Discarding loses those changes.',
          confirmLabel: 'Discard my changes',
        });
        if (!ok) { if (canvas.isConnected) rearm?.(); return; }
        if (appForm.isConnected && appWords() !== judged) {
          showToast({ type: 'info', title: 'Your newer words were kept',
            message: 'The form changed while you were deciding, so nothing was discarded.' });
          if (canvas.isConnected) rearm?.();
          return;
        }
      }
      closeCanvasBox(bodyEl, canvas, opener,
        `App form for ${workflow.name}`);
    };
    canvasDisarms.set(canvas, armCanvasBack(canvas, cancelAppForm));
    canvas.querySelector('[data-wf-app-close]')
      .addEventListener('click', () => void cancelAppForm(null));
    canvas.querySelector('[data-wf-app-form]').addEventListener('submit', async (event) => {
      event.preventDefault();
      if (appRunPending) return;
      const status = canvas.querySelector('[data-wf-app-status]');
      for (const item of schema.inputs || []) {
        const field = event.currentTarget.elements[item.name];
        if (!field || item.type === 'boolean') continue;
        const blank = String(field.value ?? '').trim() === '';
        if (item.required && blank) {
          field.setAttribute('aria-invalid', 'true');
          status.textContent = `${item.label || item.name} is required.`;
          field.focus();
          return;
        }
        if (item.type === 'number' && !blank && !Number.isFinite(Number(field.value))) {
          field.setAttribute('aria-invalid', 'true');
          status.textContent = `${item.label || item.name} must be a number.`;
          field.focus();
          return;
        }
        field.removeAttribute('aria-invalid');
      }
      const inputs = {};
      for (const item of schema.inputs || []) {
        const field = event.currentTarget.elements[item.name];
        if (field && item.type === 'boolean') inputs[item.name] = field.checked;
        else if (field && field.value !== '') {
          inputs[item.name] = item.type === 'number' ? Number(field.value) : field.value;
        }
      }
      status.textContent = 'Running…';
      appRunPending = true;
      const submitBtn = event.currentTarget.querySelector('button[type="submit"]');
      if (submitBtn) submitBtn.disabled = true;
      const scope = `app:${workflow.id}:${JSON.stringify(inputs)}`;
      try {
        const data = await (await apiFetch(`/workflows/${encodeURIComponent(workflow.id)}/app/run`, {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ inputs, idempotency_key: intentKey(scope) }),
        })).json();
        clearIntentKey(scope);
        status.textContent = data.deduplicated
          ? `That run already started (${runStatusLabel(data.status)}) — not run twice. See Workflow runs below.`
          : `Run ${runStatusLabel(data.status)}. See Workflow runs below.`;
        void loadRuns(bodyEl, workflow);
      } catch (err) {
        status.textContent = `Could not run: ${err?.message || String(err)}`;
      } finally {
        appRunPending = false;
        if (submitBtn) submitBtn.disabled = false;
      }
    });
  } catch (err) {
    if (seq !== appFormSeq || !canvas.isConnected) return;
    canvas.innerHTML = `<p class="settings-hint" role="alert">Could not load the app form: ${escapeHtml(err?.message || String(err))}</p>
      <button class="btn-secondary" type="button" data-wf-app-retry>Try again</button>`;
    canvas.querySelector('[data-wf-app-retry]').addEventListener('click', (event) => {
      event.currentTarget.disabled = true;
      void openAppForm(bodyEl, workflow);
    });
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
        <div id="wfList" class="kn-mem-list">${skeletonRows(rememberedCount('workflows', 3), 'sg-skel-note', 'Loading workflows…')}</div>
      </section>
      <section>
        <!-- P4-A4 (F-P2-32, D-P4-A4-3): this section is an explainer until a
             workflow's Canvas button opens a real canvas — it is labelled
             as one, and its text is visible, not a collapsed disclosure. -->
        <h3 id="wfCanvasTitle">How workflows work</h3>
        <div id="wfCanvas">${CANVAS_PLACEHOLDER}</div>
      </section>
      <section aria-labelledby="wfTemplatesTitle">
        <h3 id="wfTemplatesTitle">Start from a template</h3>
        <div id="wfTemplates" class="wf-template-grid">${skeletonCards(rememberedCount('wf-templates', 6), 'Loading templates…')}</div>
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
              <input type="file" accept="application/json,.json" id="wfBundleImport" class="sr-only"></label>
          </div>
          <textarea id="wfDefinition" class="provider-key-input w-full font-mono" rows="12" spellcheck="false" autocapitalize="off" style="margin-top:var(--space-4)" aria-label="Workflow definition JSON">${escapeHtml(EXAMPLE)}</textarea>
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
      catch { definitionInput.setAttribute('aria-invalid', 'true'); definitionInput.focus(); throw new Error('Definition is not valid JSON.'); }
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
      definitionInput.setAttribute('aria-invalid', 'true');
      definitionInput.focus();
      return;
    }
    definitionInput.removeAttribute('aria-invalid');
    if (!name) {
      status.textContent = 'Give the workflow a name.';
      nameInput.setAttribute('aria-invalid', 'true');
      nameInput.focus();
      return;
    }
    nameInput.removeAttribute('aria-invalid');
    const submitted = fingerprint();
    create.disabled = true;
    createSection.setAttribute('data-workspace-pending-action', '');
    try {
      const res = await apiFetch('/workflows', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name, definition, trigger: 'manual',
          idempotency_key: intentKey(`wf-create:${submitted}`) }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(plainApiMessage(res.status, data.detail));
      if (!bodyEl.isConnected) return;
      clearIntentKey(`wf-create:${submitted}`);
      created = submitted;
      syncDraft();
      status.textContent = data.deduplicated
        ? 'Already created — not created twice. The secret code for its web address was shown once with the first answer.'
        : `Created. Special web address for other apps (webhook): ${data.webhook_url} (secret code shown once — copy it now).`;
      showToast({ type: 'success', title: 'Workflow created' });
      // P33-UI26: do not reload templates/external here — re-rendering
      // the graph-server section wiped a typed prompt graph.
      void loadWorkflows(bodyEl);
    } catch (err) {
      status.textContent = `Create failed: ${err?.message || String(err)}`;
    } finally {
      create.disabled = false;
      createSection.removeAttribute('data-workspace-pending-action');
    }
  });

  let bundleImportBusy = false;
  bodyEl.querySelector('#wfBundleImport')?.addEventListener('change', async (event) => {
    const file = event.target.files[0];
    if (!file || bundleImportBusy) return;
    bundleImportBusy = true;
    event.target.disabled = true;
    const status = bodyEl.querySelector('#wfCreateStatus');
    status.textContent = 'Importing bundle…';
    try {
      const bundle = JSON.parse(await file.text());
      const res = await apiFetch('/workflows/import-bundle', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ bundle,
          idempotency_key: intentKey(`wf-bundle:${bundle.checksum || JSON.stringify(bundle)}`) }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(plainApiMessage(res.status, data.detail));
      clearIntentKey(`wf-bundle:${bundle.checksum || JSON.stringify(bundle)}`);
      status.textContent = data.deduplicated
        ? `Already imported “${data.name}” — not imported twice.`
        : `Imported “${data.name}” (manual trigger).`;
      void loadWorkflows(bodyEl);
    } catch (err) {
      status.textContent = `Import failed: ${err?.message || err}`;
    } finally {
      bundleImportBusy = false;
      event.target.disabled = false;
      event.target.value = '';
    }
  });

  // P9-AUTO describe-it drafting: the model drafts, the human approves.
  // The draft is shown first; only the explicit "Open draft" click saves
  // it (disabled — never auto-activated) and opens it on the canvas.
  let describeBusy = false;
  bodyEl.querySelector('#wfDescribe')?.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' && !event.isComposing) {
      event.preventDefault();
      bodyEl.querySelector('#wfDescribeBtn')?.click();
    }
  });
  bodyEl.querySelector('#wfDescribeBtn')?.addEventListener('click', async (event) => {
    if (describeBusy) return;
    const btn = event.currentTarget;
    const input = bodyEl.querySelector('#wfDescribe');
    const out = bodyEl.querySelector('#wfDescribeOut');
    const description = input.value.trim();
    if (!description) {
      out.textContent = 'Describe the automation in a sentence first.';
      input.setAttribute('aria-invalid', 'true');
      input.focus();
      return;
    }
    input.removeAttribute('aria-invalid');
    describeBusy = true;
    btn.disabled = true;
    out.textContent = 'Drafting…';
    try {
      const res = await apiFetch('/workflows/ai-assist', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ mode: 'draft', description,
          idempotency_key: intentKey(`ai-draft:${description}`) }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(plainApiMessage(res.status, data.detail));
      clearIntentKey(`ai-draft:${description}`);
      const steps = (data.definition.nodes || []).map((n) => n.id).join(' → ');
      const changed = input.value.trim() !== description;
      out.innerHTML = `<p class="settings-hint">Draft “${escapeHtml(data.name)}”: ${escapeHtml(steps)}. Nothing is saved or switched on yet.${changed ? ' You changed the description while drafting — kept your newer description above; this draft is for the earlier words.' : ''}</p>
        <button class="btn-primary" id="wfDescribeOpen" type="button">Open draft on canvas</button>
        <p class="settings-hint" role="status" data-wf-describe-status></p>`;
      let openDraftBusy = false;
      out.querySelector('#wfDescribeOpen').addEventListener('click', async (openEvent) => {
        if (openDraftBusy) return;
        openDraftBusy = true;
        const openBtn = openEvent.currentTarget;
        openBtn.disabled = true;
        const note = out.querySelector('[data-wf-describe-status]');
        try {
          const created = await (await apiFetch('/workflows', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name: data.name, definition: data.definition, trigger: 'manual', enabled: false,
              idempotency_key: intentKey(`wf-draft-open:${data.name}:${JSON.stringify(data.definition)}`) }),
          })).json();
          if (!created.id) throw new Error(created.detail || 'Could not open the draft.');
          clearIntentKey(`wf-draft-open:${data.name}:${JSON.stringify(data.definition)}`);
          openBtn.textContent = 'Opened on canvas';
          await loadWorkflows(bodyEl);
          void openCanvas(bodyEl, created.id);
        } catch (err) {
          openDraftBusy = false;
          openBtn.disabled = false;
          note.textContent = `Could not open the draft: ${err?.message || err}`;
        }
      });
    } catch (err) {
      out.textContent = err?.message || String(err);
    } finally {
      describeBusy = false;
      btn.disabled = false;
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
let templatesSeq = 0;
async function loadTemplates(bodyEl) {
  const box = bodyEl.querySelector('#wfTemplates');
  if (!box) return;
  const seq = ++templatesSeq;
  try {
    const data = await (await apiFetch('/workflows/templates')).json();
    if (!box.isConnected || seq !== templatesSeq) return;
    const allTemplates = data.templates || [];
    const shownTemplates = allTemplates.slice(0, 24);
    rememberCount('wf-templates', shownTemplates.length);
    box.innerHTML = (allTemplates.length > shownTemplates.length
      ? `<p class="settings-hint">Showing the first ${shownTemplates.length} of ${allTemplates.length} templates.</p>` : '')
      + shownTemplates.map((t) => `
      <div class="wf-template-card" style="overflow-wrap:anywhere">
        <strong>${escapeHtml(t.name)}</strong>
        <p class="settings-hint">${escapeHtml(t.description)}</p>
        <p class="settings-hint">${escapeHtml(t.category || 'Starters')} · ${(t.definition.nodes || []).length} steps · ${t.needs_ai ? 'needs a model' : 'works without AI'}${t.definition.subgraphs ? ' · reusable steps' : ''}</p>
        <button class="btn-secondary btn-sm" type="button" data-template="${escapeHtml(t.id)}" aria-label="Use template: ${escapeHtml(t.name)}">Use template</button>
      </div>`).join('') || '<p class="settings-hint">No templates right now — describe your automation above instead.</p>';
    syncRovingTabStops(box, '[data-template]');
    box.querySelectorAll('[data-template]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        btn.disabled = true;
        try {
          const res = await apiFetch(`/workflows/templates/${encodeURIComponent(btn.dataset.template)}/instantiate`, {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ idempotency_key: intentKey(`wf-template:${btn.dataset.template}`) }),
          });
          const wf = await res.json();
          if (!res.ok) throw new Error(plainApiMessage(res.status, wf.detail));
          clearIntentKey(`wf-template:${btn.dataset.template}`);
          showToast({ type: 'success', title: wf.deduplicated
            ? `Already created “${wf.name}” — not created twice`
            : `Created “${wf.name}” from template — paused until you switch it on` });
          await loadWorkflows(bodyEl);
          void openCanvas(bodyEl, wf.id);
        } catch (err) {
          showToast({ type: 'error', title: `Template failed: ${err?.message || err}` });
        } finally { btn.disabled = false; }
      });
    });
  } catch {
    if (box.isConnected && seq === templatesSeq) {
      box.innerHTML = '<p class="settings-hint" role="alert">Could not load templates.</p>'
        + '<button class="btn-secondary" type="button" data-wf-templates-retry>Try again</button>';
      box.querySelector('[data-wf-templates-retry]').addEventListener('click', (event) => {
        event.currentTarget.disabled = true;
        void loadTemplates(bodyEl);
      });
    }
  }
}

// P7-15 external lane: a graph server the user runs themselves.
// Unconfigured is an honest state, never a faked "connected".
let externalSeq = 0;
function captureExternalDraft(box) {
  const url = box.querySelector('[data-wf-ext-url]');
  const prompt = box.querySelector('#wfExtPrompt');
  if (!url && !prompt) return null;
  const active = box.contains(document.activeElement) ? document.activeElement : null;
  return {
    url: url?.value, urlEdited: url?.dataset.edited === '1',
    prompt: prompt?.value, promptEdited: prompt?.dataset.edited === '1',
    focus: active === url ? 'url' : active === prompt ? 'prompt' : null,
  };
}
async function loadExternal(bodyEl) {
  const box = bodyEl.querySelector('#wfExternal');
  if (!box) return;
  const seq = ++externalSeq;
  const draft = captureExternalDraft(box);
  let status;
  try {
    status = await (await apiFetch('/workflows/external/status')).json();
  } catch {
    if (box.isConnected && seq === externalSeq) {
      box.innerHTML = '<p class="settings-hint" role="alert">Could not check your graph server.</p>'
        + '<button class="btn-secondary" type="button" data-wf-ext-retry>Try again</button>';
      box.querySelector('[data-wf-ext-retry]').addEventListener('click', (event) => {
        event.currentTarget.disabled = true;
        void loadExternal(bodyEl);
      });
    }
    return;
  }
  if (!box.isConnected || seq !== externalSeq) return;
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
    <textarea id="wfExtPrompt" class="provider-key-input w-full font-mono" rows="6" spellcheck="false" autocapitalize="off"
      aria-label="Prompt graph JSON">{"1": {"class_type": "ExampleNode", "inputs": {}}}</textarea>
    <div class="kn-mem-controls">
      <button class="btn-primary" type="button" data-wf-ext-submit ${status.configured ? '' : 'disabled title="Connect your graph server first"'}>Send to my server</button>
      <span class="settings-hint" role="status" data-wf-ext-job></span>
    </div>
    <div data-wf-ext-outputs></div>`;
  // Restore words typed before this re-render (connect success used
  // to wipe the prompt graph); server values win only when untouched.
  const urlField = box.querySelector('[data-wf-ext-url]');
  const promptField = box.querySelector('#wfExtPrompt');
  if (draft?.urlEdited) { urlField.value = draft.url; urlField.dataset.edited = '1'; }
  if (draft?.promptEdited) { promptField.value = draft.prompt; promptField.dataset.edited = '1'; }
  urlField.addEventListener('input', () => { urlField.dataset.edited = '1'; urlField.removeAttribute('aria-invalid'); });
  promptField.addEventListener('input', () => { promptField.dataset.edited = '1'; promptField.removeAttribute('aria-invalid'); });
  if (draft?.focus === 'url') urlField.focus({ preventScroll: true });
  if (draft?.focus === 'prompt') promptField.focus({ preventScroll: true });
  const say = (msg) => { box.querySelector('[data-wf-ext-status]').textContent = msg; };
  let externalBusy = false;
  const setExternalBusy = (busy) => {
    externalBusy = busy;
    for (const btn of box.querySelectorAll('[data-wf-ext-connect], [data-wf-ext-disconnect], [data-wf-ext-submit]')) {
      btn.disabled = busy || (btn.hasAttribute('data-wf-ext-submit') && !status.configured);
    }
  };
  box.querySelector('[data-wf-ext-connect]').addEventListener('click', async () => {
    if (externalBusy) return;
    const url = urlField.value.trim();
    if (!url) {
      say('Give the URL of a graph server you run, e.g. http://127.0.0.1:8188');
      urlField.setAttribute('aria-invalid', 'true');
      urlField.focus();
      return;
    }
    setExternalBusy(true);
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
      if (!res.ok) throw new Error(plainApiMessage(res.status, saved.detail));
      say(test.reachable ? `Connected to ${saved.base_url}.` : `Saved ${saved.base_url}, but it is not answering yet: ${test.detail}`);
      await loadExternal(bodyEl);
      // No busy reset here: loadExternal re-rendered fresh controls,
      // and this closure's old status would re-disable Submit.
    } catch (err) {
      say(`Could not connect: ${err?.message || err}`);
      setExternalBusy(false);
    }
  });
  box.querySelector('[data-wf-ext-disconnect]')?.addEventListener('click', async () => {
    if (externalBusy) return;
    const approved = await showConfirmDialog({
      title: 'Disconnect your graph server?',
      message: 'Sangam will forget this server address. Your typed prompt graph stays here.',
      confirmLabel: 'Disconnect',
    });
    if (!approved) return;
    setExternalBusy(true);
    try {
      const res = await apiFetch('/workflows/external/config', {
        method: 'PUT', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ base_url: '' }),
      });
      if (!res.ok) throw new Error(plainApiMessage(res.status));
    } catch (err) {
      say(`Could not disconnect: ${err?.message || err}. It is still configured.`);
      setExternalBusy(false);
      return;
    }
    await loadExternal(bodyEl);
  });
  box.querySelector('[data-wf-ext-submit]').addEventListener('click', async () => {
    if (externalBusy) return;
    const jobEl = box.querySelector('[data-wf-ext-job]');
    const outEl = box.querySelector('[data-wf-ext-outputs]');
    let prompt;
    try { prompt = JSON.parse(promptField.value); }
    catch {
      jobEl.textContent = 'Prompt graph is not valid JSON.';
      promptField.setAttribute('aria-invalid', 'true');
      promptField.focus();
      return;
    }
    setExternalBusy(true);
    jobEl.textContent = 'Submitting…';
    let submittedId = null;
    try {
      const res = await apiFetch('/workflows/external/submit', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ prompt }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(plainApiMessage(res.status, data.detail));
      submittedId = data.prompt_id;
      jobEl.textContent = `Queued on your server (${data.prompt_id}). Polling…`;
      let finished = false;
      for (let i = 0; i < 60 && box.isConnected; i += 1) {
        await new Promise((r) => setTimeout(r, 2000));
        const poll = await (await apiFetch(`/workflows/external/jobs/${encodeURIComponent(data.prompt_id)}`)).json();
        jobEl.textContent = `Job ${poll.status}.`;
        const files = Object.entries(poll.outputs || {})
          .map(([nid, names]) => `Node ${nid}: ${names.join(', ')}`).join(' · ');
        if (files) outEl.innerHTML = `<p class="settings-hint" style="overflow-wrap:anywhere">${escapeHtml(files)}</p>`;
        if (['succeeded', 'failed'].includes(poll.status)) { finished = true; break; }
      }
      if (!finished && box.isConnected) {
        jobEl.textContent = `Job ${submittedId} is still running on your server — Sangam stopped checking after 2 minutes. It was not cancelled.`;
      }
    } catch (err) {
      jobEl.textContent = submittedId
        ? `Job ${submittedId} was submitted, but Sangam could not check it: ${err?.message || err}`
        : `Submit failed: ${err?.message || err}`;
    } finally { if (box.isConnected) setExternalBusy(false); }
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
    rememberCount('workflows', Math.min(items.length, 50));
    if (!items.length) {
      box.innerHTML = '<p class="settings-hint">No workflows yet. Start from a ready-made template below, or describe one above and let Sangam draft it.</p><button class="btn-primary btn-sm" id="wfStartTemplate" type="button">Start from a template</button>';
      box.querySelector('#wfStartTemplate')?.addEventListener('click', () => {
        bodyEl.querySelector('#wfTemplates')?.scrollIntoView({ behavior: prefersReducedMotion() ? 'auto' : 'smooth', block: 'start' });
      });
      return;
    }
    const shownItems = items.slice(0, 50);
    box.innerHTML = (items.length > shownItems.length
      ? `<p class="settings-hint">Showing the first ${shownItems.length} of ${items.length} workflows.</p>` : '')
      + shownItems.map((w) => `
      <div class="kn-mem wf-list-row" data-id="${escapeHtml(w.id)}" data-enabled="${w.enabled ? '1' : '0'}" role="group" aria-label="${escapeHtml(w.name)}">
        <span class="kn-mem-content wf-row-title"><strong>${escapeHtml(w.name)}</strong> <span class="settings-hint">· starts ${escapeHtml(triggerLabel(w.trigger, w.timezone))} · ${w.enabled ? (w.scheduler_enabled === false && w.trigger !== 'manual' ? 'on, but scheduled runs are off — turn them on at the top of the Automations page, or it will not run by itself' : 'on') : 'off'}</span></span>
        <label class="switch wf-toggle" title="${w.enabled ? 'Switch off' : 'Switch on'}">
          <input type="checkbox" class="wf-enabled-toggle"${w.enabled ? ' checked' : ''} aria-label="Workflow ${escapeHtml(w.name)} on">
          <span class="settings-hint">${w.enabled ? 'On' : 'Off'}</span>
        </label>
        <div class="wf-row-run">
          <input type="text" class="provider-key-input wf-run-input flex-1" placeholder='Input for this run, e.g. {"name": "Ada"}' aria-label="Input for running ${escapeHtml(w.name)}">
          <button class="btn-secondary wf-run-btn" type="button" aria-label="Run ${escapeHtml(w.name)}"${w.enabled ? '' : ' disabled title="Switch it on first — you will be shown any send steps to confirm — then run it."'}>Run</button>
          <button class="btn-secondary wf-bulk-btn" type="button" aria-label="Run many: ${escapeHtml(w.name)}" title="${w.enabled ? 'Run once for each item in a list in the input box (max 20)' : 'Switch it on first, then run it.'}"${w.enabled ? '' : ' disabled'}>Run many</button>
        </div>
        <div class="wf-row-actions">
          <button class="btn-secondary wf-canvas-btn" type="button" aria-label="Open canvas for ${escapeHtml(w.name)}">Open canvas</button>
          <button class="btn-secondary wf-runs-btn" type="button" aria-label="Activity for ${escapeHtml(w.name)}">Activity</button>
          <button class="btn-secondary wf-app-btn" type="button" aria-label="App form for ${escapeHtml(w.name)}">App form</button>
          <button class="btn-secondary wf-history-btn" type="button" aria-label="History for ${escapeHtml(w.name)}">History</button>
          <button class="btn-secondary wf-bundle-btn" type="button" aria-label="Download bundle for ${escapeHtml(w.name)}">Download bundle</button>
          <button class="icon-btn wf-del-btn" type="button" title="Delete workflow" aria-label="Delete workflow ${escapeHtml(w.name)}"><i class="fa-solid fa-trash" aria-hidden="true"></i></button>
        </div>
        <span class="settings-hint wf-row-status" data-wf-row-status role="status"></span>
      </div>`).join('');
    for (const [index, row] of [...box.querySelectorAll('.wf-list-row')].entries()) {
      const workflow = shownItems[index];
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
          setRunStatus(state, id, 'Type the input like {"name": "Ada"} — or leave it empty.');
          field.focus();
          return;
        }
        const release = beginWorkflowRun(state, id, 'Running workflow…');
        const scope = `run:${id}:${submitted}`;
        void loadRuns(bodyEl, workflow);
        try {
          const data = await (await apiFetch(`/workflows/${encodeURIComponent(id)}/run`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ input, idempotency_key: intentKey(scope) }),
          })).json();
          clearIntentKey(scope);
          draft.submitted = submitted;
          syncRunDrafts(state);
          setRunStatus(state, id, `Run ${runStatusLabel(data.status)}.`);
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
      const toggle = row.querySelector('.wf-enabled-toggle');
      toggle.addEventListener('change', async () => {
        const wantOn = toggle.checked;
        toggle.disabled = true;
        try {
          const detail = await (await apiFetch(`/workflows/${encodeURIComponent(id)}`)).json();
          let ack = null;
          if (wantOn) {
            // Show recipient/destination plainly before arming.
            const confirmed = await confirmSendAck(detail.definition, 'Switch on');
            if (!confirmed.ok) {
              toggle.checked = false;
              setRunStatus(state, id, 'Not switched on — nothing will send.');
              return;
            }
            ack = confirmed.ack;
          }
          const res = await apiFetch(`/workflows/${encodeURIComponent(id)}`, {
            method: 'PUT', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name: detail.name, definition: detail.definition,
              trigger: detail.trigger, enabled: wantOn, effect_ack_hash: ack }),
          });
          const data = await res.json();
          if (!res.ok) throw new Error(plainApiMessage(res.status, data.detail));
          workflow.enabled = data.enabled;
          setRunStatus(state, id, !data.enabled
            ? 'Switched off. It will not run or send.'
            : data.scheduler_enabled === false && data.trigger !== 'manual'
              ? 'Switched on, but scheduled runs are off, so it will not run by itself. Turn scheduled runs on at the top of the Automations page. Run still works while it is switched on.'
              : data.trigger === 'manual'
                ? 'Switched on. It runs only when you press Run — to make it run by itself, open its canvas and change Starts.'
                : 'Switched on. It will run by itself when it starts; send steps you confirmed may send then.');
          void loadWorkflows(bodyEl);
        } catch (err) {
          toggle.checked = !wantOn;
          setRunStatus(state, id, `Could not switch ${wantOn ? 'on' : 'off'}: ${err?.message || err}`);
        } finally { toggle.disabled = false; }
      });
      row.querySelector('.wf-runs-btn').addEventListener('click', () => loadRuns(bodyEl, workflow));
      let bundleBusy = false;
      row.querySelector('.wf-bundle-btn').addEventListener('click', async (event) => {
        if (bundleBusy) return;
        bundleBusy = true;
        const bundleBtn = event.currentTarget;
        bundleBtn.disabled = true;
        try {
          const bundle = await (await apiFetch(`/workflows/${encodeURIComponent(id)}/bundle`)).json();
          const url = URL.createObjectURL(new Blob(
            [JSON.stringify(bundle, null, 2)], { type: 'application/json' }));
          const a = document.createElement('a');
          a.href = url; a.download = 'sangam-workflow-bundle.json'; a.click();
          URL.revokeObjectURL(url);
          setRunStatus(state, id, 'Bundle downloaded (no keys inside).');
        } catch (err) { setRunStatus(state, id, `Bundle failed: ${err?.message || err}`); }
        finally { bundleBusy = false; bundleBtn.disabled = false; }
      });
      let historyBusy = false;
      row.querySelector('.wf-history-btn').addEventListener('click', async (event) => {
        if (historyBusy) return;
        historyBusy = true;
        const historyBtn = event.currentTarget;
        historyBtn.disabled = true;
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
          if (await showConfirmDialog({ title: 'Restore previous version?', message: summary, confirmLabel: 'Restore', danger: false })) {
            await apiFetch(`/workflows/${encodeURIComponent(id)}/versions/${encodeURIComponent(latest.id)}/restore`,
              { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
            setRunStatus(state, id, 'Restored. The version you replaced is kept in History.');
            void loadWorkflows(bodyEl);
          }
        } catch (err) { setRunStatus(state, id, `History failed: ${err?.message || err}`); }
        finally { historyBusy = false; if (historyBtn.isConnected) historyBtn.disabled = false; }
      });
      row.querySelector('.wf-bulk-btn').addEventListener('click', async () => {
        let inputs;
        try {
          inputs = JSON.parse(field.value || '[]');
          if (!Array.isArray(inputs) || !inputs.length) throw new Error();
        } catch {
          field.setAttribute('aria-invalid', 'true');
          setRunStatus(state, id, 'Bulk run needs a JSON array of inputs, e.g. [{"name":"Ada"},{"name":"Bo"}].');
          field.focus();
          return;
        }
        field.removeAttribute('aria-invalid');
        const release = beginWorkflowRun(state, id, 'Queueing bulk runs…');
        if (!release) return;
        const scope = `bulk:${id}:${field.value}`;
        try {
          const data = await (await apiFetch(`/workflows/${encodeURIComponent(id)}/bulk-run`, {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ inputs, idempotency_key: intentKey(scope) }),
          })).json();
          // Keep the key after a partial refusal: pressing Bulk
          // again retries only the missing runs, never duplicates
          // the queued ones.
          if (!data.refused) clearIntentKey(scope);
          setRunStatus(state, id, data.refused
            ? `Queued ${plural(data.count, 'run')}; ${data.refused} not started — ${data.refused_reason || 'daily cap reached'}. See Activity.`
            : `Queued ${plural(data.count, 'run')}. See Activity.`);
        } catch (err) { setRunStatus(state, id, `Bulk run failed: ${err?.message || err}`); }
        finally { release(); }
      });
      row.querySelector('.wf-canvas-btn').addEventListener('click', () => openCanvas(bodyEl, id));
      row.querySelector('.wf-app-btn').addEventListener('click', () => openAppForm(bodyEl, workflow));
      let deleteBusy = false;
      row.querySelector('.wf-del-btn').addEventListener('click', async (event) => {
        if (state.pending.has(id) || deleteBusy) return;
        deleteBusy = true;
        const deleteBtn = event.currentTarget;
        deleteBtn.disabled = true;
        const approvedDelete = await showConfirmDialog({
          title: 'Delete this workflow?',
          message: 'You can undo this straight after deleting — the workflow comes back switched off. Its runs will be permanently removed and do not come back.',
          confirmLabel: 'Delete',
        });
        if (!approvedDelete) { deleteBusy = false; deleteBtn.disabled = false; return; }
        try {
          const deleted = await (await apiFetch(`/workflows/${encodeURIComponent(id)}`, { method: 'DELETE' })).json().catch(() => ({}));
          showToast({ type: 'success', title: 'Workflow deleted',
            ...(deleted.undo_journal_id ? { action: { label: 'Undo', run: async () => {
              try {
                const result = await (await apiFetch(
                  `/undo/${encodeURIComponent(deleted.undo_journal_id)}`,
                  { method: 'POST', headers: { 'Content-Type': 'application/json' },
                    body: '{}' })).json();
                showToast({ type: 'success', title: 'Undone',
                  message: result.message || '' });
                if (box.isConnected) void loadWorkflows(bodyEl);
              } catch (err) {
                showToast({ type: 'error', title: 'Could not undo',
                  message: err?.message });
              }
            } } } : {}) });
          state.drafts.delete(id);
          state.status.delete(id);
          syncRunDrafts(state);
          if (state.selection?.id === id) {
            state.selection = null;
            void loadRecentRuns(bodyEl);
          }
          if (box.isConnected) void loadWorkflows(bodyEl);
        } catch (error) {
          deleteBusy = false;
          if (deleteBtn.isConnected) deleteBtn.disabled = false;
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

// H4: rows said "starts manual" / "starts daily@09:00" /
// "starts event:email" — say it the way the canvas picker does.
function triggerLabel(trigger, timezone) {
  const known = {
    manual: 'when you run it', hourly: 'every hour',
    'event:email': 'when new email arrives',
    'event:calendar': "when today's calendar changes",
    'event:file': 'when a file changes',
    'event:chat': 'when you send a chat message',
  };
  if (known[trigger]) return known[trigger];
  const day = /^(daily|weekdays|weekends)(?:@(\d{2}:\d{2}))?$/.exec(trigger || '');
  if (day) {
    const base = day[1] === 'daily' ? 'every day' : day[1];
    if (!day[2]) return base;
    // RK-A: say the real timezone — India time is not world time.
    const zone = timezone === 'Asia/Kolkata' || timezone === 'Asia/Calcutta'
      ? 'India time (IST)'
      : timezone ? `${timezone} time` : 'world time (UTC)';
    return `${base} at ${day[2]} ${zone}`;
  }
  return trigger ? `on your schedule code (${trigger})` : 'when you run it';
}

function runStatusLabel(status) {
  // Plain language for run states (P11-AUTO-AGENT, RK-D).
  return {
    succeeded: 'finished',
    succeeded_with_errors: 'finished, but some steps failed',
    awaiting_input: 'waiting for your answer',
  }[status] || String(status || '').replaceAll('_', ' ');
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
    // H4: a switched-off workflow's Run stays disabled — it
    // used to look ready and only refuse after the click.
    row.querySelector('.wf-run-btn').disabled = pending || row.dataset.enabled !== '1';
    const bulk = row.querySelector('.wf-bulk-btn');
    if (bulk) bulk.disabled = pending || row.dataset.enabled !== '1';
    row.querySelector('.wf-del-btn').disabled = pending;
    const status = row.querySelector('[data-wf-row-status]');
    // RP-C: the off reason lived only in Run's hover title —
    // invisible on a phone. Say it on the row until a run
    // message replaces it.
    const message = state.status.get(id)
      || (row.dataset.enabled === '1' ? ''
        : 'Switched off — switch it on first, then Run works. '
          + 'You will be shown any send steps to confirm.');
    if (status.textContent !== message) status.textContent = message;
  }
  const id = state.selection?.id;
  for (const button of state.history.querySelectorAll('.wf-replay-btn, .wf-pause-btn, .wf-cancel-btn, .wf-resume-btn, .wf-redirect-btn')) button.disabled = state.pending.has(id);
  const status = state.history.querySelector('[data-wf-history-status]');
  if (status && status.textContent !== (state.status.get(id) || '')) status.textContent = state.status.get(id) || '';
  const canvasRun = state.canvas.querySelector('#wfCanvasRunBtn');
  if (canvasRun) {
    canvasRun.disabled = state.pending.has(state.canvas.dataset.workflowId)
      || state.canvas.hasAttribute('data-workspace-pending-action')
      || canvasRun.dataset.stayDisabled === '1';
  }
}

// P31-AUTO-AGENT: one idempotency key per user intent. The key is
// kept while the outcome is unknown (a lost response retried by
// hand returns the run that already started instead of running the
// flow — and spending/sending — twice) and rotated after success,
// so deliberately running the same input again is a new run.
const intentKeys = new Map();
function intentKey(scope) {
  if (!intentKeys.has(scope)) {
    intentKeys.set(scope, globalThis.crypto?.randomUUID?.()
      || `k-${Date.now()}-${Math.random().toString(36).slice(2)}`);
  }
  return intentKeys.get(scope);
}
function clearIntentKey(scope) { intentKeys.delete(scope); }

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
// P33-UI26: a poll error or the 2-minute budget ending says so in
// plain words instead of leaving a stale "running" status.
async function pollRun(bodyEl, workflow, runId) {
  const state = workflowViews.get(bodyEl);
  const workflowId = workflow.id;
  for (let attempt = 0; attempt < 60; attempt += 1) {
    await new Promise((resolve) => setTimeout(resolve, 2000));
    if (!bodyEl.isConnected) return;
    let data;
    try {
      const res = await apiFetch(`/workflows/${encodeURIComponent(workflowId)}/runs/${encodeURIComponent(runId)}`);
      if (!res.ok) throw new Error(plainApiMessage(res.status));
      data = await res.json();
    } catch {
      if (bodyEl.isConnected && state.selection?.id === workflowId) {
        setRunStatus(state, workflowId, 'Could not check this run — open Activity to see its latest state.');
      }
      return;
    }
    if (!bodyEl.isConnected) return;
    if (state.selection?.id === workflowId) setRunStatus(state, workflowId, `Run ${runStatusLabel(data.status)}.`);
    if (['succeeded', 'succeeded_with_errors', 'failed', 'cancelled', 'awaiting_input', 'paused', 'interrupted'].includes(data.status)) {
      if (state.selection?.id === workflowId) void loadRuns(bodyEl, workflow);
      return;
    }
  }
  if (bodyEl.isConnected && state.selection?.id === workflowId) {
    setRunStatus(state, workflowId, 'Still running — Sangam stopped checking after 2 minutes. Open Activity for the latest state.');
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
    box.innerHTML = '<p class="settings-hint">Recent runs across all workflows — open one to see its steps, or use a workflow’s Activity button for all of its runs.</p>'
      + runs.map((r) => {
        const summary = r.summary
          ? `${r.summary.completed} completed · ${r.summary.failed} failed · ${r.summary.skipped} skipped${r.summary.awaiting_input ? ` · ${r.summary.awaiting_input} waiting for your answer` : ''}${r.summary.pending ? ` · ${r.summary.pending} pending` : ''}`
          : '';
        const when = r.started_at ? new Date(r.started_at).toLocaleString() : '';
        const open = r.workflow_id
          ? ` <button class="btn-secondary btn-sm wf-recent-open" type="button" data-workflow="${escapeHtml(r.workflow_id)}" data-name="${escapeHtml(r.workflow_name)}" aria-label="Open runs of ${escapeHtml(r.workflow_name)}">Open</button>` : '';
        return `<div class="kn-mem" style="flex-wrap:wrap"><span class="kn-mem-content" style="overflow-wrap:anywhere;flex:1 1 12rem;min-width:0"><strong>${escapeHtml(runStatusLabel(r.status))}</strong> · ${escapeHtml(r.workflow_name)}${summary ? `<br>${escapeHtml(summary)}` : ''}${when ? `<br>${escapeHtml(when)}` : ''}</span>${open}</div>`;
      }).join('');
    for (const btn of box.querySelectorAll('.wf-recent-open')) {
      btn.addEventListener('click', () => void loadRuns(bodyEl,
        { id: btn.dataset.workflow, name: btn.dataset.name }));
    }
  } catch {
    if (ownsBox()) {
      box.innerHTML = '<p class="settings-hint" role="status">Could not load recent runs.</p><button class="btn-secondary" type="button">Retry recent runs</button>';
      box.querySelector('button').addEventListener('click', () => loadRecentRuns(bodyEl));
    }
  }
}

function captureRunDrafts(box) {
  const drafts = new Map();
  for (const field of box.querySelectorAll('.wf-human-input, .wf-redirect-input')) {
    if (field.value) drafts.set(`${field.className}:${field.dataset.run}`, field.value);
  }
  const active = box.contains(document.activeElement) ? document.activeElement : null;
  const focusKey = active?.matches('.wf-human-input, .wf-redirect-input')
    ? `${active.className}:${active.dataset.run}` : null;
  return { drafts, focusKey };
}

async function loadRuns(bodyEl, workflow, { restoreReplay = false } = {}) {
  const state = workflowViews.get(bodyEl);
  const { history: box, title } = state;
  const { id: workflowId, name } = workflow;
  const selection = { id: workflowId, name };
  const moved = state.selection?.id !== workflowId;
  state.selection = selection;
  title.textContent = `Workflow runs · ${name}`;
  title.style.overflowWrap = 'anywhere';
  if (moved) box.innerHTML = '<p class="settings-hint" role="status">Loading runs…</p>';
  const ownsHistory = () => box.isConnected && state.selection === selection;
  try {
    // FIX42-E: the view shows 20 runs; ask for 20, not 100.
    const data = await (await apiFetch(`/workflows/${encodeURIComponent(workflowId)}/runs?limit=20`)).json();
    if (!ownsHistory()) return;
    const runs = data.runs || [];
    const shownRuns = runs.slice(0, 20);
    const focusedReplay = restoreReplay && document.activeElement?.matches('.wf-replay-btn');
    // P33-UI26: the 3s live refresh must never wipe an answer being
    // typed for a waiting run, nor drop its focus.
    const { drafts: runDrafts, focusKey: runFocusKey } = captureRunDrafts(box);
    const cut = (text, max) => (String(text).length > max ? `${String(text).slice(0, max)}…` : String(text));
    const markup = shownRuns.map((r) => {
      const stepRows = (r.steps && r.steps.length)
        ? r.steps.map((st) => [st.node_id, st])
        : Object.entries(r.node_results || {});
      const nodes = stepRows.map(([nid, nr]) =>
        `<details class="diag-group"><summary>${escapeHtml(nid)}: ${escapeHtml(runStatusLabel(nr.status))}${nr.pinned ? ' (saved sample)' : ''}${nr.attempts > 1 ? ` · ${nr.attempts} attempts` : ''}${typeof nr.duration_ms === 'number' ? ` · ${Math.round(nr.duration_ms)} ms` : ''}${nr.error ? ` — ${escapeHtml(cut(nr.error, 120))}` : ''}</summary>`
        + (nr.interrupted && nr.note ? `<span class="settings-hint">${escapeHtml(nr.note)}<br></span>` : '')
        + `<span class="settings-hint" style="overflow-wrap:anywhere">Saw: ${escapeHtml(cut(nr.input_preview ?? JSON.stringify(nr.input ?? {}), 400))}<br>Gave: ${escapeHtml(cut(nr.output_preview ?? JSON.stringify(nr.output ?? null), 400))}</span>`
        + ` <button class="btn-secondary btn-sm wf-rerun-from-btn" type="button" data-run="${escapeHtml(r.id)}" data-node="${escapeHtml(nid)}" title="Re-run this step and everything after it; earlier steps are reused">Re-run from this step</button></details>`).join('');
      const summary = r.summary
        ? `${r.summary.completed} completed · ${r.summary.failed} failed · ${r.summary.skipped} skipped${r.summary.awaiting_input ? ` · ${r.summary.awaiting_input} waiting for your answer` : ''}${r.summary.pending ? ` · ${r.summary.pending} pending` : ''}`
        : '';
      const blocked = r.blocked
        ? `<br>Waiting at step “${escapeHtml(r.blocked.node_id)}”: ${escapeHtml(cut(r.blocked.prompt, 200))}` : '';
      // Controls (D-WF-4, SG-0635): running runs pause/cancel; paused,
      // failed and interrupted runs resume from their checkpoint;
      // awaiting-input runs resume with the value the node asked for;
      // paused / awaiting-input runs redirect with a new input patch.
      const runName = `${name} run (${r.status})`;
      let controls = `<button class="btn-secondary wf-replay-btn" data-run="${escapeHtml(r.id)}" aria-label="Replay ${escapeHtml(runName)}">Replay</button>`
        + ` <button class="btn-secondary wf-rerun-changed-btn" data-run="${escapeHtml(r.id)}" aria-label="Re-run changed steps of ${escapeHtml(runName)}" title="Re-run only steps whose definition changed since this run">Re-run changed</button>`
        + ` <button class="btn-secondary wf-export-btn" data-run="${escapeHtml(r.id)}" aria-label="Export ${escapeHtml(runName)}">Export</button>`;
      if (r.status === 'running') {
        controls += ` <button class="btn-secondary wf-pause-btn" data-run="${escapeHtml(r.id)}" aria-label="Pause ${escapeHtml(runName)}">Pause</button>`
          + ` <button class="btn-secondary wf-cancel-btn" data-run="${escapeHtml(r.id)}" aria-label="Cancel ${escapeHtml(runName)}">Cancel</button>`;
      }
      if (['paused', 'failed', 'interrupted'].includes(r.status)) {
        controls += ` <button class="btn-secondary wf-resume-btn" data-run="${escapeHtml(r.id)}" aria-label="Resume ${escapeHtml(runName)}">Resume</button>`;
      }
      // P12-AUTO-AGENT: a paused or waiting-for-you run can be
      // cancelled too (it ends now; finished steps are kept).
      if (['paused', 'awaiting_input'].includes(r.status)) {
        controls += ` <button class="btn-secondary wf-cancel-btn" data-run="${escapeHtml(r.id)}" aria-label="Cancel ${escapeHtml(runName)}">Cancel</button>`;
      }
      if (r.status === 'awaiting_input') {
        controls += ` <input type="text" class="provider-key-input wf-human-input flex-1" data-run="${escapeHtml(r.id)}" placeholder="Your answer" aria-label="Your answer for this waiting run">`
          + ` <button class="btn-secondary wf-resume-btn" data-run="${escapeHtml(r.id)}" aria-label="Resume ${escapeHtml(runName)} with your answer">Resume</button>`;
      }
      if (['paused', 'awaiting_input'].includes(r.status)) {
        controls += ` <input type="text" class="provider-key-input wf-redirect-input flex-1" data-run="${escapeHtml(r.id)}" placeholder='New input as JSON, e.g. {"name": "Bo"}' aria-label="New input for this run, as JSON">`
          + ` <button class="btn-secondary wf-redirect-btn" data-run="${escapeHtml(r.id)}" aria-label="Redirect ${escapeHtml(runName)} with the new input">Redirect</button>`;
      }
      return `<div class="kn-mem" style="flex-wrap:wrap">
        <span class="kn-mem-content" style="overflow-wrap:anywhere;flex:1 1 12rem;min-width:0"><strong>${escapeHtml(runStatusLabel(r.status))}</strong>${r.error ? ` — ${escapeHtml(cut(r.error, 120))}` : ''}${summary ? `<br>${escapeHtml(summary)}` : ''}${blocked}<br>${nodes}</span>
        ${controls}
      </div>`;
    }).join('');
    box.innerHTML = `<p class="settings-hint wf-history-status" data-wf-history-status role="status"></p>
      ${runs.length > shownRuns.length ? `<p class="settings-hint">Showing the first ${shownRuns.length} of ${runs.length} runs.</p>` : ''}
      ${markup || '<p class="settings-hint">No runs yet — run this workflow to see them here.</p>'}`;
    for (const field of box.querySelectorAll('.wf-human-input, .wf-redirect-input')) {
      const key = `${field.className}:${field.dataset.run}`;
      if (runDrafts.has(key)) field.value = runDrafts.get(key);
      if (key === runFocusKey) field.focus({ preventScroll: true });
    }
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
    const controlAction = async (btn, path, body, verb, scope = null) => {
      const release = beginWorkflowRun(state, workflowId, `${verb}…`);
      if (!release) return;
      try {
        const res = await apiFetch(path, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(body || {}),
        });
        const payload = await res.json();
        if (!res.ok) throw new Error(plainApiMessage(res.status, payload.detail));
        if (scope) clearIntentKey(scope);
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
          const scope = `replay:${btn.dataset.run}`;
          const data = await (await apiFetch(
            `/workflows/${encodeURIComponent(workflowId)}/runs/${encodeURIComponent(btn.dataset.run)}/replay`,
            { method: 'POST', headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ idempotency_key: intentKey(scope) }) },
          )).json();
          clearIntentKey(scope);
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
          const scope = `rerun-changed:${btn.dataset.run}`;
          const data = await (await apiFetch(
            `/workflows/${encodeURIComponent(workflowId)}/runs/${encodeURIComponent(btn.dataset.run)}/rerun-changed`,
            { method: 'POST', headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ idempotency_key: intentKey(scope) }) },
          )).json();
          clearIntentKey(scope);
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
      btn.addEventListener('click', () => {
        const scope = `rerun-from:${btn.dataset.run}:${btn.dataset.node}`;
        controlAction(
          btn, `/workflows/${encodeURIComponent(workflowId)}/runs/${encodeURIComponent(btn.dataset.run)}/rerun-from-step`,
          { node_id: btn.dataset.node, idempotency_key: intentKey(scope) },
          `Re-running from ${btn.dataset.node}`, scope);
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
          if (!res.ok) throw new Error(plainApiMessage(res.status));
          const blob = await res.blob();
          // RAY-D: a 200 error page saved as the run JSON and
          // reported exported (genuine JSON keeps its file).
          if (blob.size === 0) throw new Error('The run export came back empty, so nothing was downloaded. Try again.');
          if (blob.type.startsWith('text/html')
            || /\+json(;|$)/.test(blob.type)
            || blob.type.startsWith('application/problem+json')
            || blob.type.startsWith('application/problem+xml')
            || blob.type.startsWith('application/xhtml+xml')
            || blob.type.startsWith('application/xml')
            || blob.type.startsWith('text/xml')
            || /\+xml(;|$)/.test(blob.type)) {
            throw new Error('The run export came back as an error page, so nothing was downloaded. Sign in again, then retry.');
          }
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
  web_extract: { url: 'https://example.com/article' },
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
  email: { to: '', subject: '{{input.subject}}', body: '{{input.text}}', mode: 'draft', confirm_send: false },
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
  workflow: { workflow_id: '', input: {} },
};

// P11-PALETTE: calm, grouped, searchable step palette. Plain language
// first (group name + one-line purpose), developer depth one glance
// deeper (the step type in small mono text). Groups collapse so the
// canvas opens on a short list, not a wall of every step; search looks
// through name, description, type and plain-word keywords, and opens
// every group that has a match. No step is ever hidden for good: a
// catalogue entry whose category is unknown lands in "More".
const PALETTE_CATEGORIES = ['Start', 'Do', 'Think (AI)', 'Decide', 'Data', 'Send'];
const PALETTE_GROUP_HINTS = {
  Start: 'How it begins',
  Do: 'Get things done',
  'Think (AI)': 'Ask a model',
  Decide: 'Choose, repeat, wait',
  Data: 'Read and shape information',
  Send: 'Tell someone',
  More: 'More steps',
  'Recently used': 'Steps you added lately',
};
const PALETTE_RECENT_KEY = 'sangam.wfPaletteRecent';
const PALETTE_RECENT_MAX = 6;

function paletteRecentTypes() {
  try {
    const raw = JSON.parse(localStorage.getItem(PALETTE_RECENT_KEY) || '[]');
    if (!Array.isArray(raw)) return [];
    // Tampered/oversized storage must not duplicate rows or make the
    // palette walk an unbounded list on every render.
    return [...new Set(raw.filter((t) => typeof t === 'string'))]
      .slice(0, PALETTE_RECENT_MAX);
  } catch { return []; }
}

function paletteRememberType(type) {
  try {
    const next = [type, ...paletteRecentTypes().filter((t) => t !== type)]
      .slice(0, PALETTE_RECENT_MAX);
    localStorage.setItem(PALETTE_RECENT_KEY, JSON.stringify(next));
  } catch { /* private mode: recents are a nicety, never an error */ }
}

function paletteMatches(entry, query) {
  // Cap the query: a pasted megabyte must not become 100k search
  // terms re-checked against every step on every keystroke.
  const terms = query.slice(0, 80).toLowerCase().split(/\s+/)
    .filter(Boolean).slice(0, 8);
  if (!terms.length) return true;
  const haystack = [entry.label, entry.description, entry.type, entry.category,
    ...(entry.keywords || [])].join(' ').toLowerCase();
  return terms.every((term) => haystack.includes(term));
}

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
  const opener = document.activeElement;
  disarmCanvasBack(box);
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
  let statusText = wf.enabled ? ''
    : 'This workflow is switched off, so Run is unavailable. Switch it on in the list above first.';
  let zoom = 1;
  // Small screens start in list view — dragging tiny nodes is hostile.
  let viewMode = window.matchMedia?.('(max-width: 640px)').matches ? 'list' : 'canvas';
  let connectFrom = null;
  let paletteQuery = '';
  // Start + Do open by default (the two a first flow needs); the rest
  // are one tap away. Searching opens every group with a match.
  const paletteOpenGroups = new Set(['Start', 'Do', 'Recently used']);
  let paletteFocusType = null; // restore focus after add-triggered render
  const playground = { outputs: {}, results: {}, next: null, done: false };
  const invalidConfigs = new Map();
  // RX-C: a trigger-only change and typed AI/group/playground
  // words are unsaved changes too — they used to leave the draft
  // flag clean, so Back/close/opening another canvas discarded
  // them with no question.
  let savedTrigger = wf.trigger || 'manual';
  const canvasWords = () => JSON.stringify(
    ['wfAiAsk', 'wfGroupName', 'wfPlayInput'].map(
      (id) => box.querySelector(`#${id}`)?.value
        ?? (id === 'wfPlayInput' ? '{}' : '')));
  let savedWords = JSON.stringify(['', '', '{}']);
  const canvasSnapshot = () => JSON.stringify(
    [def, wf.trigger || 'manual', canvasWords(), invalidConfigs.size]);
  const canvasDirty = () => invalidConfigs.size > 0
    || JSON.stringify(def) !== saved
    || (wf.trigger || 'manual') !== savedTrigger
    || canvasWords() !== savedWords;
  const syncDraft = () => setWorkspaceDraftStatus(box, canvasDirty());
  const cancelCanvas = async (rearm) => {
    if (busy) { rearm?.(); return; }
    if (canvasDirty()) {
      const judged = canvasSnapshot();
      const ok = await showConfirmDialog({
        title: 'Discard unsaved workflow canvas changes?',
        message: 'Your unsaved workflow canvas changes will be permanently removed.',
        confirmLabel: 'Discard changes',
      });
      if (!ok) { if (box.isConnected) rearm?.(); return; }
      if (box.isConnected && canvasSnapshot() !== judged) {
        showToast({ type: 'info', title: 'Your newer words were kept',
          message: 'The canvas changed while you were deciding, so nothing was discarded.' });
        rearm?.();
        return;
      }
    }
    closeCanvasBox(bodyEl, box, opener, `Open canvas for ${wf.name}`);
  };

  function setBusy(value) {
    busy = value;
    box.toggleAttribute('data-workspace-pending-action', busy);
    const save = box.querySelector('#wfCanvasSaveBtn');
    const run = box.querySelector('#wfCanvasRunBtn');
    const close = box.querySelector('#wfCanvasCloseBtn');
    if (close) close.disabled = busy;
    if (save) save.disabled = busy;
    if (run) run.disabled = busy || state.pending.has(workflowId)
      || run.dataset.stayDisabled === '1';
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

  function paletteGroups() {
    const entries = [...catalog.values()];
    const groups = [];
    if (!paletteQuery.trim()) {
      const recent = paletteRecentTypes()
        .map((type) => catalog.get(type)).filter(Boolean);
      if (recent.length) groups.push({ name: 'Recently used', items: recent });
    }
    for (const cat of PALETTE_CATEGORIES) {
      const items = entries.filter((e) => e.category === cat
        && paletteMatches(e, paletteQuery));
      if (items.length) groups.push({ name: cat, items });
    }
    const more = entries.filter((e) => !PALETTE_CATEGORIES.includes(e.category)
      && paletteMatches(e, paletteQuery));
    if (more.length) groups.push({ name: 'More', items: more });
    return groups;
  }

  function paletteItemHtml(entry) {
    return `<li><button class="wf-palette-item" type="button" draggable="true"
      data-add-type="${escapeHtml(entry.type)}"
      aria-label="Add step: ${escapeHtml(entry.label)}. ${escapeHtml(entry.description)}">
      <span class="wf-palette-item-main">
        <span class="wf-palette-item-label">${escapeHtml(entry.label)}</span>
        <span class="wf-palette-item-desc">${escapeHtml(entry.description)}</span>
      </span>
      <span class="wf-palette-item-type" aria-hidden="true">${escapeHtml(entry.type)}</span>
    </button></li>`;
  }

  function paletteGroupsHtml() {
    const groups = paletteGroups();
    const searching = Boolean(paletteQuery.trim());
    if (!groups.length) {
      return `<div class="wf-palette-empty">
        <p>No step matches “${escapeHtml(paletteQuery.trim().slice(0, 80))}”.</p>
        <p class="settings-hint">Try a plainer word — like email, file, wait or picture — or clear the search to see every step.</p>
        <button class="btn-secondary" type="button" id="wfPaletteClear">Clear search</button>
      </div>`;
    }
    return groups.map((group) => {
      const open = searching || paletteOpenGroups.has(group.name);
      const panelId = `wfPaletteGroup-${group.name.replace(/[^A-Za-z0-9]+/g, '-')}`;
      return `<section class="wf-palette-group">
        <button class="wf-palette-group-head" type="button" data-palette-group="${escapeHtml(group.name)}"
          aria-expanded="${open}" aria-controls="${panelId}">
          <span class="wf-palette-group-name">${escapeHtml(group.name)}</span>
          <span class="wf-palette-group-hint">${escapeHtml(PALETTE_GROUP_HINTS[group.name] || '')}</span>
          <span class="wf-palette-count">${group.items.length}</span>
          <span class="wf-palette-chevron" aria-hidden="true">${open ? '▾' : '▸'}</span>
        </button>
        <ul class="wf-palette-items" id="${panelId}"${open ? '' : ' hidden'}>
          ${group.items.map(paletteItemHtml).join('')}
        </ul>
      </section>`;
    }).join('');
  }

  function paletteStatusText() {
    const total = catalog.size;
    if (!paletteQuery.trim()) return `${total} steps. Open a group, or search.`;
    const shown = paletteGroups()
      .reduce((sum, g) => sum + g.items.length, 0);
    return shown === 1 ? '1 step matches.' : `${shown} steps match.`;
  }

  function paletteHtml() {
    return `<div class="wf-palette" role="group" aria-label="Add a step">
      <div class="wf-palette-top">
        <span class="wf-palette-title">Add a step</span>
        <span class="settings-hint">Click to add it, or drag it onto the canvas.</span>
      </div>
      <input type="search" id="wfPaletteSearch" class="provider-key-input wf-palette-search"
        placeholder="Search steps — try email, file, wait…" aria-label="Search steps"
        autocomplete="off" maxlength="80" value="${escapeHtml(paletteQuery)}">
      <p class="settings-hint wf-palette-status" id="wfPaletteStatus" role="status">${escapeHtml(paletteStatusText())}</p>
      <div id="wfPaletteGroups">${paletteGroupsHtml()}</div>
    </div>`;
  }

  // Search re-renders only the groups, so typing never loses focus or
  // caret position (the old palette rebuilt the whole canvas per key).
  function refreshPalette() {
    const groups = box.querySelector('#wfPaletteGroups');
    if (!groups) return;
    groups.innerHTML = paletteGroupsHtml();
    const status = box.querySelector('#wfPaletteStatus');
    if (status) status.textContent = paletteStatusText();
    wirePaletteItems();
  }

  function render() {
    // FIX13-UIAUTO: a re-render (zoom, select, connect, add) used to
    // wipe the AI-ask / subgraph-name / playground words and drop
    // focus to <body>. Capture both, restore after wiring.
    const keptWords = {};
    for (const id of ['wfAiAsk', 'wfGroupName', 'wfPlayInput']) {
      const el = box.querySelector(`#${id}`);
      if (el) keptWords[id] = el.value;
    }
    const active = box.contains(document.activeElement)
      ? document.activeElement : null;
    const keptFocus = active ? {
      id: active.id || '',
      node: active.dataset?.node || '',
      port: active.dataset?.portOut || '',
      addType: active.dataset?.addType || '',
      group: active.dataset?.paletteGroup || '',
    } : null;
    if (state.canvasTitle) state.canvasTitle.textContent = `Canvas · ${wf.name}`;
    const subgraphNames = Object.keys(def.subgraphs || {});
    // FIX13-UIAUTO placement: one deliberate grid. Title + Starts on
    // one line; then palette rail (left, desktop) beside the work
    // column — toolbar directly above the canvas with view/zoom on
    // the left and Run/Save anchored right, editor under the canvas,
    // AI + grouping as secondary rows below, playground last. On
    // narrow screens the work column comes first, palette after it,
    // so the canvas is never buried under the step list.
    // RK-A: daily 9:00 can mean India time; the timezone lives
    // in the definition settings, the trigger stays daily@09:00.
    const startsValue = wf.trigger === 'daily@09:00' && def.settings?.timezone
      ? `daily@09:00@${def.settings.timezone}` : (wf.trigger || 'manual');
    box.innerHTML = `
      <div class="wf-canvas-head">
        <div class="wf-canvas-title">
          <strong>${escapeHtml(wf.name)}</strong>
          <span class="settings-hint"><span data-wf-version>Version ${escapeHtml(String(wf.version || 1))}</span> · drag steps to move them; drag from a step's right dot onto another step to connect them. Arrow keys move a focused step.</span>
        </div>
        <div class="wf-canvas-starts">
          <label>Starts <select id="wfCanvasTrigger" class="provider-key-input" aria-label="How this automation starts">
            ${[['manual', 'When I run it'], ['daily@09:00', 'Every day at 9:00 world time (UTC)'], ['daily@09:00@Asia/Kolkata', 'Every day at 9:00 India time (IST)'], ['hourly', 'Every hour'], ['event:email', 'When new email arrives'], ['event:calendar', "When today's calendar changes"], ['event:file', 'When a file changes'], ['event:chat', 'When I send a chat message']]
              .map(([v, label]) => `<option value="${v}"${startsValue === v ? ' selected' : ''}>${label}</option>`).join('')}
            ${!['manual', 'daily@09:00', 'daily@09:00@Asia/Kolkata', 'hourly', 'event:email', 'event:calendar', 'event:file', 'event:chat'].includes(startsValue)
              ? `<option value="${escapeHtml(startsValue)}" selected>${escapeHtml(triggerLabel(wf.trigger, def.settings?.timezone))}</option>` : ''}
          </select></label>
          <span class="settings-hint">Also starts from a form or a web link (webhook).</span>
        </div>
      </div>
      <div class="wf-canvas-layout">
      <div class="wf-canvas-main">
        <div class="wf-canvas-toolbar" role="toolbar" aria-label="Canvas tools">
          <button class="btn-secondary" id="wfCanvasViewBtn" type="button" aria-pressed="${viewMode === 'list'}">${viewMode === 'canvas' ? 'List view' : 'Canvas view'}</button>
          <span class="wf-zoom" role="group" aria-label="Canvas zoom">
            <button class="btn-secondary wf-zoom-btn" id="wfCanvasZoomOut" type="button" aria-label="Zoom out" title="Zoom out"${zoom <= 0.4 ? ' disabled' : ''}>−</button>
            <span class="wf-zoom-level" aria-hidden="true">${Math.round(zoom * 100)}%</span>
            <button class="btn-secondary wf-zoom-btn" id="wfCanvasZoomIn" type="button" aria-label="Zoom in" title="Zoom in"${zoom >= 2 ? ' disabled' : ''}>+</button>
          </span>
          <span class="wf-toolbar-spacer"></span>
          <button class="btn-secondary" id="wfCanvasRunBtn"${busy || state.pending.has(workflowId) || !wf.enabled ? ' disabled' : ''}${wf.enabled ? '' : ' data-stay-disabled="1" title="This workflow is switched off. Switch it on in the list above first — you will be shown any send steps to confirm — then run it."'}>Run</button>
          <button class="btn-primary" id="wfCanvasSaveBtn"${busy ? ' disabled' : ''}>Save canvas</button>
          <button class="btn-secondary" id="wfCanvasCloseBtn" type="button"${busy ? ' disabled' : ''}>Close canvas</button>
        </div>
        <p class="settings-hint wf-canvas-status" id="wfCanvasStatus" role="status">${wf.enabled ? '' : 'This workflow is switched off, so Run is unavailable. Switch it on in the list above first.'}</p>
        <div id="wfPlanOut"></div>
      ${viewMode === 'canvas' ? `
      <div class="wf-canvas" id="wfCanvasArea" tabindex="0" role="region" aria-label="Workflow canvas. Tab to a step, arrow keys move it, Enter selects it.">
        <div class="wf-canvas-inner" style="transform: scale(${zoom})">
          <svg id="wfCanvasEdges" class="wf-canvas-edges" aria-hidden="true" focusable="false"></svg>
          ${def.nodes.map((n) => {
            const st = lastResults?.[n.id]?.status || '';
            const outs = def.edges.filter((e) => e.from === n.id).map((e) => e.to);
            const label = `Step ${n.id}, ${catalog.get(n.type)?.label || n.type}`
              + (st ? `, ${st}` : '')
              + (outs.length ? `, connects to ${outs.join(', ')}` : ', no outgoing wire')
              + (multiSelected.has(n.id) ? ', in group selection' : '');
            return `<div class="${nodeClass(n)}" data-node="${escapeHtml(n.id)}"
              style="left:${n.x}px;top:${n.y}px" role="group" tabindex="0"
              ${n.id === selectedId ? 'aria-current="true"' : ''}
              aria-label="${escapeHtml(label)}">
              <span class="wf-port wf-port-in" data-port-in="${escapeHtml(n.id)}" aria-hidden="true"></span>
              <strong>${escapeHtml(n.id)}</strong><span>${escapeHtml(catalog.get(n.type)?.label || n.type)}</span>
              ${st ? `<span class="wf-node-status">${escapeHtml(st)}</span>` : ''}
              <button class="wf-port wf-port-out" type="button" data-port-out="${escapeHtml(n.id)}"
                aria-pressed="${connectFrom === n.id}"
                aria-label="Connect from ${escapeHtml(n.id)}" title="Drag or click, then click a target step. Escape cancels."></button>
            </div>`;
          }).join('')}
        </div>
      </div>` : `
      <div class="wf-list-view" id="wfCanvasArea">
        <ol class="wf-list-nodes">
          ${def.nodes.map((n) => {
            const st = lastResults?.[n.id]?.status || '';
            const outs = def.edges.filter((e) => e.from === n.id).map((e) => e.to);
            return `<li><button class="btn-secondary wf-list-node${n.id === selectedId ? ' wf-list-node-selected' : ''}" type="button" data-node="${escapeHtml(n.id)}"${n.id === selectedId ? ' aria-current="true"' : ''}>
              <strong>${escapeHtml(n.id)}</strong> · ${escapeHtml(catalog.get(n.type)?.label || n.type)}${st ? ` · ${escapeHtml(st)}` : ''}${outs.length ? ` → ${outs.map(escapeHtml).join(', ')}` : ''}
            </button></li>`;
          }).join('')}
        </ol>
      </div>`}
      <div class="wf-canvas-editor" id="wfCanvasEditor"></div>
      </div>
      ${paletteHtml()}
      </div>
      <div class="wf-canvas-secondary">
        <div class="kn-mem-controls wf-ai-row">
          <input type="text" id="wfAiAsk" class="provider-key-input flex-1" placeholder="Ask AI to change or explain this flow…" aria-label="Ask AI about this flow">
          <button class="btn-secondary" id="wfAiEditBtn" type="button">AI edit</button>
          <button class="btn-secondary" id="wfAiExplainBtn" type="button">Explain</button>
          <button class="btn-secondary" id="wfAiDebugBtn" type="button">Debug</button>
        </div>
        <div class="kn-mem-controls wf-group-row">
          <input type="text" id="wfGroupName" class="provider-key-input" placeholder="Name for the reusable group" aria-label="Name for the reusable group">
          <button class="btn-secondary" id="wfGroupBtn" type="button">Group selected steps to reuse</button>
          <button class="btn-secondary" id="wfPlanBtn" type="button">Preview re-run plan</button>
          <button class="btn-secondary" id="wfRerunChangedBtn" type="button">Re-run changed</button>
          ${subgraphNames.length ? `<span class="settings-hint">Reusable groups: ${subgraphNames.map(escapeHtml).join(', ')}</span>` : ''}
        </div>
      </div>
      <section class="wf-playground" aria-labelledby="wfPlaygroundTitle">
        <h4 id="wfPlaygroundTitle">Playground — step through without saving a run</h4>
        <label for="wfPlayInput">Input JSON</label>
        <textarea id="wfPlayInput" class="provider-key-input w-full font-mono" rows="3" spellcheck="false" autocapitalize="off" aria-label="Test input (JSON)">{}</textarea>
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
    for (const [id, value] of Object.entries(keptWords)) {
      const el = box.querySelector(`#${id}`);
      if (el && el.value !== value) el.value = value;
    }
    syncDraft();
    if (keptFocus && document.activeElement === document.body) {
      const target = (keptFocus.id && box.querySelector(`#${CSS.escape(keptFocus.id)}`))
        || (keptFocus.port && box.querySelector(`[data-port-out="${CSS.escape(keptFocus.port)}"]`))
        || (keptFocus.node && box.querySelector(`[data-node="${CSS.escape(keptFocus.node)}"]`))
        || (keptFocus.group && box.querySelector(`[data-palette-group="${CSS.escape(keptFocus.group)}"]`))
        || null;
      target?.focus({ preventScroll: true });
    }
  }

  function playgroundOutputHtml() {
    const rows = Object.entries(playground.results || {}).map(([nid, r]) => {
      const out = playground.outputs?.[nid];
      const shown = out === undefined ? '' : ` — ${escapeHtml(JSON.stringify(out).slice(0, 300))}`;
      return `<div class="settings-hint">${escapeHtml(nid)}: ${escapeHtml(runStatusLabel(r.status))}${r.error ? ` — ${escapeHtml(String(r.error).slice(0, 200))}` : ''}${shown}</div>`;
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
    if (!ids.length) { showStatus('Select at least one step first (shift-click for several).'); return; }
    if (!name) { showStatus('Give the reusable group a name first.'); return; }
    def.subgraphs = def.subgraphs || {};
    if (def.subgraphs[name]) { showStatus(`A reusable group named “${name}” already exists.`); return; }
    const grouped = def.nodes.filter((n) => ids.includes(n.id));
    if (grouped.some((n) => n.type === 'subgraph')) {
      showStatus('A reusable group cannot be grouped again here — open it up first.');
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
    showStatus(`Grouped ${ids.join(', ')} into the reusable group “${name}”. Save to keep it.`);
    render();
  }

  function expandInstance(node) {
    const name = node.config?.subgraph;
    const inner = def.subgraphs?.[name];
    if (!inner) { showStatus(`The reusable group “${name}” could not be found.`); return; }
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
      if (f.kind === 'checkbox') {
        return `<label><input type="checkbox" data-wf-field="${escapeHtml(f.name)}"${value === true ? ' checked' : ''}> ${escapeHtml(f.label)}</label>`;
      }
      return `<label>${escapeHtml(f.label)} <input class="provider-key-input" data-wf-field="${escapeHtml(f.name)}"
        type="${f.kind === 'number' ? 'number' : 'text'}" value="${escapeHtml(value)}"></label>`;
    }).join('');
    ed.innerHTML = `
      <h4>Step: ${escapeHtml(node.id)}${meta ? ` <span class="settings-hint">${escapeHtml(meta.description)}</span>` : ''}</h4>
      <div class="kn-mem-controls">
        <label>Type <select id="wfEdType" class="provider-key-input">
          ${Object.keys(CANVAS_NODE_TYPES).map((t) => `<option value="${t}"${t === node.type ? ' selected' : ''}>${escapeHtml(catalog.get(t)?.label || t)}</option>`).join('')}
        </select></label>
        <label>Run only if <input type="text" id="wfEdRunIf" class="provider-key-input" placeholder="{{nodes.check.branch}}" value="${escapeHtml(node.run_if || '')}"></label>
        ${node.type === 'subgraph' ? '<button class="btn-secondary" id="wfEdExpand" type="button">Open up this group</button>' : ''}
        <button class="btn-secondary wf-ed-delete" id="wfEdDelete" type="button">Delete step</button>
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
      <details class="diag-group"${invalidConfigs.has(node.id) ? ' open' : ''}>
        <summary>Advanced: expressions, saved sample data, JSON</summary>
        <label><input type="checkbox" id="wfEdPinToggle"${'pinned_output' in node ? ' checked' : ''}> Use saved sample data (this step does not run; later steps use this)</label>
        <textarea id="wfEdPin" class="provider-key-input w-full font-mono" rows="3" spellcheck="false" autocapitalize="off" aria-label="Saved sample data (JSON)">${escapeHtml('pinned_output' in node ? JSON.stringify(node.pinned_output) : '{"sample": true}')}</textarea>
        <label for="wfEdConfig">Settings (JSON)</label>
        <textarea id="wfEdConfig" spellcheck="false" autocapitalize="off" aria-invalid="${invalidConfigs.has(node.id)}" aria-describedby="wfConfigHint" class="provider-key-input w-full font-mono" rows="6">${escapeHtml(invalidConfigs.get(node.id) ?? JSON.stringify(node.config || {}, null, 2))}</textarea>
        <p id="wfConfigHint" class="settings-hint"${invalidConfigs.has(node.id) ? '' : ' hidden'}>Enter a valid JSON object to save this step.</p>
      </details>
      ${last ? `<details class="diag-group"><summary>Last run: ${escapeHtml(runStatusLabel(last.status))}${last.pinned ? ' (saved sample)' : ''}</summary>
        ${last.error ? `<p class="settings-hint">${escapeHtml(last.error.slice(0, 300))}</p>` : ''}
        <p class="settings-hint">Saw: ${escapeHtml(JSON.stringify(last.input ?? {}).slice(0, 400))}</p>
        <p class="settings-hint">Gave: ${escapeHtml(JSON.stringify(last.output ?? null).slice(0, 400))}</p></details>` : ''}
      <div class="kn-mem-controls">
        <label>Wire from <select id="wfEdFrom" class="provider-key-input" aria-label="Wire from step">${def.nodes.map((n) => `<option value="${escapeHtml(n.id)}">${escapeHtml(n.id)}</option>`).join('')}</select></label>
        <label>to <select id="wfEdTo" class="provider-key-input" aria-label="Wire to step">${def.nodes.map((n) => `<option value="${escapeHtml(n.id)}">${escapeHtml(n.id)}</option>`).join('')}</select></label>
        <label>when <select id="wfEdEdgeOn" class="provider-key-input" aria-label="When this wire runs">
          <option value="">normally</option>
          <option value="success">only if it works</option>
          <option value="error">only if it fails (rescue path)</option>
        </select></label>
        <button class="btn-secondary" id="wfEdAddEdge" type="button">Add wire</button>
      </div>
      <div>${def.edges.map((e) => `<span class="lib-kind">${escapeHtml(e.from)} → ${escapeHtml(e.to)}${e.on === 'error' ? ' (if it fails)' : e.on === 'success' ? ' (if it works)' : ''} <button class="icon-btn wf-edge-del" data-from="${escapeHtml(e.from)}" data-to="${escapeHtml(e.to)}" data-on="${escapeHtml(e.on || '')}" aria-label="Delete wire ${escapeHtml(e.from)} to ${escapeHtml(e.to)}" title="Delete this wire">×</button></span> `).join('') || '<p class="settings-hint">No wires yet — connect two steps to pass work between them.</p>'}</div>`;
    ed.querySelectorAll('[data-wf-field]').forEach((field) => {
      field.addEventListener('input', () => {
        const metaField = (meta?.fields || []).find((f) => f.name === field.dataset.wfField);
        node.config = node.config || {};
        let nextValue = metaField?.kind === 'number'
          ? Number(field.value)
          : metaField?.kind === 'checkbox' ? field.checked : field.value;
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
        // P50-AUTO: one intent per test click — a lost response
        // replays instead of spending on the step again.
        const confirmed = await confirmSendAck({ nodes: [node], edges: [] }, 'Test this step for real');
        if (!confirmed.ok) { out.textContent = 'Not tested — nothing was sent.'; return; }
        const testScope = `wf-test-node:${node.id}:${JSON.stringify(node)}:${JSON.stringify(input)}`;
        const res = await apiFetch('/workflows/test-node', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ node, input, node_outputs: playground.outputs || {},
            effect_ack_hash: confirmed.ack,
            idempotency_key: intentKey(testScope) }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(plainApiMessage(res.status, data.detail));
        clearIntentKey(testScope);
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
    ed.querySelector('#wfEdDelete').addEventListener('click', async () => {
      const approved = await showConfirmDialog({
        title: `Delete step “${node.id}”?`,
        message: 'The step and its wires are removed from the canvas. '
          + 'Nothing is saved until you press Save canvas, and History '
          + 'keeps the previous saved version.',
        confirmLabel: 'Delete step',
      });
      if (!approved) return;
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

  function addNodeOfType(type, x, y) {
    let base = type;
    let i = 1;
    while (def.nodes.some((n) => n.id === base)) base = `${type}${++i}`;
    const config = { ...(CANVAS_NODE_TYPES[type] || {}) };
    if (type === 'subgraph') config.subgraph = Object.keys(def.subgraphs || {})[0] || '';
    def.nodes.push({ id: base, type, config,
      x: typeof x === 'number' ? Math.round(x) : 20 + (def.nodes.length % 3) * 220,
      y: typeof y === 'number' ? Math.round(y) : 20 + Math.floor(def.nodes.length / 3) * 110 });
    selectedId = base;
    paletteRememberType(type);
    paletteFocusType = type;
    render();
  }

  function wirePaletteItems() {
    box.querySelector('#wfPaletteClear')?.addEventListener('click', () => {
      paletteQuery = '';
      const search = box.querySelector('#wfPaletteSearch');
      if (search) { search.value = ''; search.focus(); }
      refreshPalette();
    });
    box.querySelectorAll('[data-palette-group]').forEach((head) => {
      head.addEventListener('click', () => {
        const name = head.dataset.paletteGroup;
        if (paletteOpenGroups.has(name)) paletteOpenGroups.delete(name);
        else paletteOpenGroups.add(name);
        refreshPalette();
        box.querySelector(`[data-palette-group="${CSS.escape(name)}"]`)?.focus();
      });
    });
    const items = [...box.querySelectorAll('#wfPaletteGroups [data-add-type]')];
    const visibleItems = () => items.filter((el) => !el.closest('[hidden]'));
    items.forEach((btn) => {
      btn.addEventListener('click', () => addNodeOfType(btn.dataset.addType));
      btn.addEventListener('dragstart', (e) => {
        e.dataTransfer?.setData('application/x-sangam-step', btn.dataset.addType);
        e.dataTransfer?.setData('text/plain', btn.dataset.addType);
        if (e.dataTransfer) e.dataTransfer.effectAllowed = 'copy';
      });
      btn.addEventListener('keydown', (e) => {
        const visible = visibleItems();
        const index = visible.indexOf(btn);
        if (e.key === 'ArrowDown' && index < visible.length - 1) {
          e.preventDefault(); visible[index + 1].focus();
        } else if (e.key === 'ArrowUp') {
          e.preventDefault();
          if (index > 0) visible[index - 1].focus();
          else box.querySelector('#wfPaletteSearch')?.focus();
        } else if (e.key === 'Home' && visible.length) {
          e.preventDefault(); visible[0].focus();
        } else if (e.key === 'End' && visible.length) {
          e.preventDefault(); visible[visible.length - 1].focus();
        } else if (e.key === 'Escape') {
          e.preventDefault();
          box.querySelector('#wfPaletteSearch')?.focus();
        }
        // Enter / Space: native button click adds the step.
      });
    });
  }

  async function latestRunId() {
    // FIX42-E: only the newest id is needed — one light row.
    const data = await (await apiFetch(`/workflows/${encodeURIComponent(workflowId)}/runs?limit=1`)).json();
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
        if (!res.ok) throw new Error(plainApiMessage(res.status, data.detail));
        planSets = { rerun: new Set(data.plan.rerun || []), reuse: new Set(data.plan.reuse || []) };
        showStatus(`Re-run plan vs last run: re-running ${(data.plan.rerun || []).join(', ') || 'nothing'}; `
          + `reusing ${(data.plan.reuse || []).join(', ') || 'nothing'}`
          + (data.plan.fingerprints_missing ? ' (old run has no fingerprints, so nothing is provably unchanged)' : '')
          + '. Nothing was executed.');
        render();
      } catch (err) { showStatus(`Plan failed: ${err?.message || err}`); }
    });
    box.querySelector('#wfRerunChangedBtn').addEventListener('click', async () => {
      if (busy) return;
      setBusy(true);
      try {
        const runId = await latestRunId();
        if (!runId) { showStatus('No previous run to re-run changed steps from.'); return; }
        const scope = `rerun-changed:${runId}`;
        const data = await (await apiFetch(
          `/workflows/${encodeURIComponent(workflowId)}/runs/${encodeURIComponent(runId)}/rerun-changed`,
          { method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ idempotency_key: intentKey(scope) }) })).json();
        clearIntentKey(scope);
        const plan = data.plan || {};
        showStatus(`Partial re-run ${data.status}: re-running ${(plan.rerun || []).join(', ') || 'nothing'}; reusing ${(plan.reuse || []).join(', ') || 'nothing'}.`);
        if (data.id && data.status === 'running') void pollRun(bodyEl, { id: workflowId, name: wf.name }, data.id);
        void loadRuns(bodyEl, { id: workflowId, name: wf.name });
      } catch (err) { showStatus(`Re-run changed failed: ${err?.message || err}`); }
      finally { if (ownsCanvas()) setBusy(false); }
    });
    const playStep = async (steps) => {
      const status = box.querySelector('#wfPlayStatus');
      let input;
      try { input = JSON.parse(box.querySelector('#wfPlayInput').value || '{}'); }
      catch { status.textContent = 'Input is not valid JSON.'; return; }
      status.textContent = 'Stepping…';
      try {
        // P50-AUTO: one intent per checkpoint step — a lost
        // response replays the checkpoint instead of re-running
        // (and re-spending on) the same nodes.
        const confirmed = await confirmSendAck(def, 'Run these steps for real');
        if (!confirmed.ok) { status.textContent = 'Not run — nothing was sent.'; return; }
        const playScope = `wf-playground:${playground.next || 'start'}:${steps}:${JSON.stringify(playground.results || {})}`;
        const res = await apiFetch('/workflows/playground/step', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ definition: def, input,
            outputs: playground.outputs, node_results: playground.results, steps,
            effect_ack_hash: confirmed.ack,
            idempotency_key: intentKey(playScope) }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(plainApiMessage(res.status, data.detail));
        clearIntentKey(playScope);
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
    const paletteSearch = box.querySelector('#wfPaletteSearch');
    paletteSearch?.addEventListener('input', (e) => {
      paletteQuery = e.target.value;
      refreshPalette();
    });
    paletteSearch?.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && paletteQuery) {
        e.preventDefault();
        paletteQuery = '';
        paletteSearch.value = '';
        refreshPalette();
      } else if (e.key === 'ArrowDown' || e.key === 'Enter') {
        const first = box.querySelector('#wfPaletteGroups [data-add-type]:not([hidden])');
        const visible = [...box.querySelectorAll('#wfPaletteGroups [data-add-type]')]
          .find((el) => !el.closest('[hidden]'));
        if (visible || first) {
          e.preventDefault();
          (visible || first).focus();
        }
      }
    });
    wirePaletteItems();
    if (paletteFocusType) {
      const target = [...box.querySelectorAll('[data-add-type]')]
        .find((el) => el.dataset.addType === paletteFocusType
          && !el.closest('[hidden]'));
      paletteFocusType = null;
      target?.focus();
    }
    // Drag a palette step onto the canvas to place it where it lands;
    // click-to-add (and keyboard Enter) keeps working everywhere,
    // including touch screens and list view.
    const canvasArea = box.querySelector('#wfCanvasArea');
    canvasArea?.addEventListener('dragover', (e) => {
      if (e.dataTransfer?.types?.includes('application/x-sangam-step')) {
        e.preventDefault();
        e.dataTransfer.dropEffect = 'copy';
      }
    });
    canvasArea?.addEventListener('drop', (e) => {
      const type = e.dataTransfer?.getData('application/x-sangam-step');
      if (!type || !catalog.has(type)) return;
      e.preventDefault();
      if (viewMode === 'canvas') {
        const inner = box.querySelector('.wf-canvas-inner');
        const rect = inner.getBoundingClientRect();
        addNodeOfType(type,
          Math.max(0, (e.clientX - rect.left) / zoom - 76),
          Math.max(0, (e.clientY - rect.top) / zoom - 30));
      } else {
        addNodeOfType(type);
      }
    });
    const aiAsk = async (mode) => {
      const ask = box.querySelector('#wfAiAsk').value.trim()
        || (mode === 'explain' ? 'What does this automation do?' : '');
      if (!ask) { showStatus('Tell the AI what to change first.'); return; }
      showStatus(mode === 'edit' ? 'AI is drafting the change…' : 'Asking…');
      try {
        const res = await apiFetch('/workflows/ai-assist', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ mode, description: ask, definition: def,
            idempotency_key: intentKey(`ai-${mode}:${ask}:${JSON.stringify(def)}`) }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(plainApiMessage(res.status, data.detail));
        clearIntentKey(`ai-${mode}:${ask}:${JSON.stringify(def)}`);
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
    if (box._wfEscapeKey) box.removeEventListener('keydown', box._wfEscapeKey);
    box._wfEscapeKey = (event) => {
      if (event.key === 'Escape' && connectFrom) {
        event.preventDefault();
        connectFrom = null;
        showStatus('Connecting cancelled.');
        render();
      }
    };
    box.addEventListener('keydown', box._wfEscapeKey);
    box.querySelector('#wfAiAsk')?.addEventListener('keydown', (event) => {
      if (event.key === 'Enter' && !event.isComposing) {
        event.preventDefault();
        void aiAsk('explain');
      }
    });
    box.querySelector('#wfGroupName')?.addEventListener('keydown', (event) => {
      if (event.key === 'Enter' && !event.isComposing) {
        event.preventDefault();
        groupSelected();
      }
    });
    box.querySelector('#wfAiEditBtn')?.addEventListener('click', () => aiAsk('edit'));
    box.querySelector('#wfAiExplainBtn')?.addEventListener('click', () => aiAsk('explain'));
    box.querySelector('#wfAiDebugBtn')?.addEventListener('click', () => aiAsk('debug'));
    box.querySelector('#wfCanvasCloseBtn')?.addEventListener(
      'click', () => void cancelCanvas(null));
    for (const id of ['wfAiAsk', 'wfGroupName', 'wfPlayInput']) {
      box.querySelector(`#${id}`)?.addEventListener('input', syncDraft);
    }
    box.querySelector('#wfCanvasTrigger')?.addEventListener('change', (e) => {
      const [trigger, timezone] = e.target.value.split(/@(?=[A-Za-z]+\/)/);
      wf.trigger = trigger;
      def.settings = { ...(def.settings || {}) };
      if (timezone) def.settings.timezone = timezone;
      else delete def.settings.timezone;
      if (!Object.keys(def.settings).length) delete def.settings;
      syncDraft();
      showStatus('Start changed — Save to keep it.');
    });
    box.querySelector('#wfCanvasSaveBtn').addEventListener('click', async () => {
      if (busy) return;
      if (invalidConfigs.size) {
        const badId = [...invalidConfigs.keys()][0];
        showStatus(`Step "${badId}" has settings that are not valid yet. Fix them in the Advanced box for that step, then save.`);
        selectedId = badId;
        render();
        const cfg = box.querySelector('#wfEdConfig');
        if (cfg) { cfg.focus(); cfg.scrollIntoView({ block: 'nearest' }); }
        return;
      }
      const submitted = JSON.stringify(def);
      setBusy(true);
      showStatus('Saving canvas…');
      try {
        let ack = null;
        if (wf.enabled) {
          const confirmed = await confirmSendAck(JSON.parse(submitted), 'Save switched on');
          if (!confirmed.ok) {
            showStatus('Not saved — the send steps were not confirmed. Nothing changed.');
            return;
          }
          ack = confirmed.ack;
        }
        const res = await apiFetch(`/workflows/${encodeURIComponent(workflowId)}`, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            name: wf.name, definition: JSON.parse(submitted), trigger: wf.trigger || 'manual', enabled: !!wf.enabled,
            effect_ack_hash: ack,
          }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(plainApiMessage(res.status, data.detail));
        if (!ownsCanvas()) return;
        wf.version = data.version;
        box.querySelector('[data-wf-version]').textContent = `Version ${wf.version}`;
        saved = submitted;
        savedTrigger = wf.trigger || 'manual';
        savedWords = canvasWords();
        syncDraft();
        showStatus(`Saved (v${data.version}).${data.enabled && data.scheduler_enabled === false && data.trigger !== 'manual' ? ' Switched on, but scheduled runs are off, so it will not run by itself. Turn scheduled runs on at the top of the Automations page.' : ''}`);
        showToast({ type: 'success', title: 'Workflow saved' });
        void loadWorkflows(bodyEl);
      } catch (err) {
        if (ownsCanvas()) {
          showStatus(`Save failed: ${err?.message || String(err)}`);
          // H4: point at the blamed step and its first empty
          // field instead of leaving the person to hunt.
          const blamed = /Step '([^']+)'/.exec(String(err?.message || ''))?.[1];
          if (blamed && def.nodes.some((n) => n.id === blamed)) {
            selectedId = blamed;
            render();
            showStatus(`Save failed: ${err?.message || String(err)}`);
            const empty = [...box.querySelectorAll('[data-wf-field]')]
              .find((f) => !String(f.value || '').trim());
            const target = empty || box.querySelector('[data-wf-field]');
            if (target) {
              target.setAttribute('aria-invalid', 'true');
              target.addEventListener('input',
                () => target.removeAttribute('aria-invalid'), { once: true });
              target.focus();
              target.scrollIntoView({ block: 'nearest' });
            }
          }
        }
      } finally {
        if (ownsCanvas()) setBusy(false);
      }
    });
    box.querySelector('#wfCanvasRunBtn').addEventListener('click', async () => {
      if (busy) return;
      // H4: Run runs the saved workflow. Unsaved edits used to
      // be silently left out, so the result did not match the
      // canvas in front of the person.
      if (invalidConfigs.size || JSON.stringify(def) !== saved) {
        showStatus('Save the canvas first — Run uses the saved workflow, and your unsaved edits would be left out.');
        box.querySelector('#wfCanvasSaveBtn')?.focus();
        return;
      }
      const release = beginWorkflowRun(state, workflowId, 'Running workflow…');
      if (!release) return;
      const workflow = { id: workflowId, name: wf.name };
      setBusy(true);
      showStatus('Running workflow…');
      void loadRuns(bodyEl, workflow);
      try {
        const scope = `canvas-run:${workflowId}`;
        const res = await apiFetch(`/workflows/${encodeURIComponent(workflowId)}/run`, {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ input: {}, idempotency_key: intentKey(scope) }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(plainApiMessage(res.status, data.detail));
        clearIntentKey(scope);
        if (!ownsCanvas()) return;
        lastResults = data.node_results || null;
        showStatus(`Run ${runStatusLabel(data.status)}.`);
        setRunStatus(state, workflowId, `Run ${runStatusLabel(data.status)}.`);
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
        // The nested Connect port is a real button: its Enter/Space
        // must reach it, not be swallowed as a node selection.
        if (event.target.closest('[data-port-out]')) return;
        const node = def.nodes.find((n) => n.id === el.dataset.node);
        if (node && viewMode === 'canvas'
            && ['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(event.key)) {
          event.preventDefault();
          const step = event.shiftKey ? 40 : 10;
          if (event.key === 'ArrowLeft') node.x = Math.max(0, node.x - step);
          if (event.key === 'ArrowRight') node.x += step;
          if (event.key === 'ArrowUp') node.y = Math.max(0, node.y - step);
          if (event.key === 'ArrowDown') node.y += step;
          el.style.left = `${node.x}px`;
          el.style.top = `${node.y}px`;
          drawEdges(box);
          syncDraft();
          showStatus(`${node.id} moved to ${Math.round(node.x)}, ${Math.round(node.y)}. Save to keep it.`);
          return;
        }
        if (event.key !== 'Enter' && event.key !== ' ') return;
        event.preventDefault();
        if (event.shiftKey) {
          if (multiSelected.has(el.dataset.node)) multiSelected.delete(el.dataset.node);
          else multiSelected.add(el.dataset.node);
          selectedId = el.dataset.node;
          render();
          return;
        }
        selectedId = el.dataset.node;
        render();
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
  canvasDisarms.set(box, armCanvasBack(box, cancelCanvas));
}
