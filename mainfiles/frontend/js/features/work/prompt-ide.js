/**
 * Prompt IDE (workbench) + LLMOps annotations UI — P3-32 (Dify ADAPT).
 *
 * A sub-view of the Work → Agents page (not a new feature tab: the
 * feature-tab count stays 25). The workbench authors a prompt,
 * versions it through the existing saved-prompts store, runs it
 * against 2–3 models side by side through the existing compare seam
 * (POST /prompt-ide/runs calls compare_models server-side — this UI
 * never re-implements parallel comparison), saves each run as a
 * reopenable record, and rates legs thumbs-up/down with a note into
 * the rated-trace dataset.
 *
 * Token counts shown here are estimates (≈ chars/4) — the compare
 * seam reports no provider usage, and the UI says so next to every
 * number rather than presenting an estimate as a measured count.
 */
import { apiGet, apiPost, apiPut } from '../../shared/http.js';
import { showToast } from '../../shared/toast.js';
import { escapeHtml } from '../../shared/utils.js';
import { readModelCatalog } from '../models/models.js';

function markInvalid(field) {
  if (!field) return;
  field.setAttribute('aria-invalid', 'true');
  const clear = () => field.removeAttribute('aria-invalid');
  field.addEventListener('input', clear, { once: true });
  field.addEventListener('change', clear, { once: true });
  field.focus();
}

export async function renderPromptIdeTab(bodyEl) {
  bodyEl.innerHTML = `
    <div class="compare-tab" id="piRoot">
      <p class="settings-hint">Author a prompt, save versions of it, run it against 2–3 models side by side, and rate the replies — the start of a good/bad trace dataset.</p>
      <div class="compare-controls">
        <label class="settings-hint" for="piPromptSelect">Saved prompt</label>
        <div class="cmp-model-row">
          <select id="piPromptSelect" aria-label="Saved prompt"><option value="">— New prompt —</option></select>
          <button class="btn-secondary btn-sm" id="piLoadPrompt" type="button" aria-label="Load the saved prompt">Load</button>
        </div>
        <label class="settings-hint" for="piTitle">Title</label>
        <input id="piTitle" type="text" maxlength="200" placeholder="Prompt title" aria-label="Prompt title">
        <label class="settings-hint" for="piPrompt">Prompt</label>
        <textarea id="piPrompt" rows="4" maxlength="8000" placeholder="Write the prompt to test…" aria-label="Workbench prompt"></textarea>
        <div class="cmp-actions">
          <button class="btn-secondary btn-sm" id="piSavePrompt" type="button">Save prompt</button>
          <button class="btn-secondary btn-sm" id="piSaveVersion" type="button">Save new version</button>
        </div>
        <p class="settings-hint" id="piVersionNote" role="status"></p>
        <div class="cmp-model-row">
          <div id="piModels" class="cmp-models"></div>
          <button class="btn-secondary btn-sm" id="piAddModel" type="button" disabled aria-describedby="piCatalogStatus">+ Add model</button>
        </div>
        <p class="settings-hint" id="piCatalogStatus" role="status"></p>
        <div class="cmp-actions">
          <button class="btn-primary" id="piRun" type="button" disabled aria-describedby="piCatalogStatus">Run against models</button>
        </div>
      </div>
      <p id="piStatus" class="settings-hint" role="status"></p>
      <div class="cmp-results hidden" id="piResults"></div>
      <div class="cmp-arena">
        <h4>Saved runs</h4>
        <div id="piHistory"><p class="cmp-muted">Loading…</p></div>
      </div>
      <div class="cmp-arena">
        <h4>Rated traces dataset</h4>
        <p class="settings-hint">Thumbs-up/down + notes on run outputs. Filter the traces below.</p>
        <div class="cmp-model-row">
          <label>Rating <select id="piDatasetFilter" aria-label="Dataset rating filter">
            <option value="all">All</option><option value="good">Good</option>
            <option value="bad">Bad</option><option value="unrated">Unrated</option>
          </select></label>
          <button class="btn-secondary btn-sm" id="piDatasetRefresh" type="button">Refresh dataset</button>
        </div>
        <div id="piDataset"><p class="cmp-muted">Loading…</p></div>
      </div>
    </div>`;

  const root = bodyEl.querySelector('#piRoot');
  const promptSelect = root.querySelector('#piPromptSelect');
  const loadBtn = root.querySelector('#piLoadPrompt');
  const titleEl = root.querySelector('#piTitle');
  const promptEl = root.querySelector('#piPrompt');
  const savePromptBtn = root.querySelector('#piSavePrompt');
  const saveVersionBtn = root.querySelector('#piSaveVersion');
  const versionNote = root.querySelector('#piVersionNote');
  const modelsEl = root.querySelector('#piModels');
  const addBtn = root.querySelector('#piAddModel');
  const catalogStatus = root.querySelector('#piCatalogStatus');
  const runBtn = root.querySelector('#piRun');
  const statusEl = root.querySelector('#piStatus');
  const resultsEl = root.querySelector('#piResults');
  const historyEl = root.querySelector('#piHistory');
  const datasetFilter = root.querySelector('#piDatasetFilter');
  const datasetRefresh = root.querySelector('#piDatasetRefresh');
  const datasetEl = root.querySelector('#piDataset');

  const names = new Map();
  const labels = new Map();
  const selected = [];
  let catalogModels = [];
  let catalogLoading = false;
  let catalogError = false;
  let currentPromptId = null;
  // RZ-D: category/tags of the loaded prompt, so an in-place save
  // (PUT) never wipes what Library set on it.
  let currentCategory = 'general';
  let currentTags = [];
  let currentRun = null;
  let runPending = false;

  function syncControls() {
    const missing = selected.some((m) => !names.has(m));
    const duplicates = new Set(selected).size !== selected.length;
    addBtn.disabled = catalogLoading || selected.length >= 3
      || [...names.keys()].every((m) => selected.includes(m));
    runBtn.disabled = runPending || catalogLoading || selected.length < 2
      || missing || duplicates || !promptEl.value.trim();
    if (catalogLoading) catalogStatus.textContent = 'Loading models…';
    else if (catalogError) catalogStatus.textContent = 'Could not load models. Reopen the tab to try again.';
    else if (names.size < 2) catalogStatus.textContent = 'Connect at least two models to run the workbench.';
    else if (missing) catalogStatus.textContent = 'Replace an unavailable model before running.';
    else if (duplicates) catalogStatus.textContent = 'Choose a different model in each picker.';
    else catalogStatus.textContent = '';
  }

  function renderModelPickers() {
    modelsEl.innerHTML = '';
    selected.forEach((modelId, idx) => {
      const wrap = document.createElement('div');
      wrap.className = 'cmp-model-picker';
      wrap.innerHTML = `
        <select aria-label="Workbench model ${idx + 1}"></select>
        <button class="btn-secondary btn-sm" type="button" aria-label="Remove model ${idx + 1}">×</button>`;
      const sel = wrap.querySelector('select');
      for (const [id, label] of labels) sel.add(new Option(label, id));
      if (!names.has(modelId)) sel.add(new Option(`${modelId} (unavailable)`, modelId));
      sel.value = modelId;
      sel.addEventListener('change', () => { selected[idx] = sel.value; syncControls(); });
      wrap.querySelector('button').addEventListener('click', () => {
        selected.splice(idx, 1);
        renderModelPickers();
      });
      modelsEl.appendChild(wrap);
    });
    syncControls();
  }

  async function loadModels() {
    if (catalogLoading) return;
    catalogLoading = true;
    syncControls();
    try {
      const { models } = await readModelCatalog(catalogModels);
      if (!root.isConnected) return;
      catalogModels = models;
      names.clear();
      labels.clear();
      for (const model of models) {
        if (typeof model?.id !== 'string' || !model.id) continue;
        const name = model.name || model.id;
        const provider = model.provider_label || model.provider || '';
        names.set(model.id, name);
        labels.set(model.id, provider ? `${name} (${provider})` : name);
      }
      if (selected.length === 0) selected.push(...[...names.keys()].slice(0, 2));
      renderModelPickers();
    } catch {
      catalogError = true;
    } finally {
      catalogLoading = false;
      if (root.isConnected) syncControls();
    }
  }

  addBtn.addEventListener('click', () => {
    if (selected.length >= 3) return;
    const unused = [...names.keys()].find((m) => !selected.includes(m));
    if (!unused) return;
    selected.push(unused);
    renderModelPickers();
  });
  promptEl.addEventListener('input', syncControls);

  async function loadPromptList() {
    try {
      const data = await (await apiGet('/prompts')).json();
      promptSelect.innerHTML = '<option value="">— New prompt —</option>';
      for (const p of data.prompts || []) {
        promptSelect.add(new Option(p.title, p.id));
      }
      if (currentPromptId) promptSelect.value = currentPromptId;
    } catch {
      // The prompt picker is a convenience; the workbench still works
      // with an unsaved prompt typed in directly.
    }
  }

  loadBtn.addEventListener('click', async () => {
    const id = promptSelect.value;
    if (!id) {
      showToast({ type: 'info', title: 'Pick a saved prompt first' });
      markInvalid(promptSelect);
      return;
    }
    try {
      const p = await (await apiGet(`/prompts/${id}`)).json();
      currentPromptId = p.id;
      currentCategory = p.category || 'general';
      currentTags = Array.isArray(p.tags) ? p.tags : [];
      titleEl.value = p.title || '';
      promptEl.value = p.body || '';
      versionNote.textContent = `Loaded “${p.title}”. Save a new version after editing to keep the previous text.`;
      syncControls();
    } catch (err) {
      showToast({ type: 'error', title: `Could not load prompt: ${err?.message || String(err)}` });
    }
  });

  savePromptBtn.addEventListener('click', async () => {
    if (savePromptBtn.disabled) return;
    const title = titleEl.value.trim();
    const body = promptEl.value.trim();
    if (!title || !body) {
      showToast({ type: 'info', title: 'Enter a title and a prompt first' });
      markInvalid(title ? promptEl : titleEl);
      return;
    }
    savePromptBtn.disabled = true;
    try {
      // RZ-D: pressing Save again used to create a second copy in
      // Library every time. Once saved/loaded, Save updates that
      // same prompt in place; "Save new version" keeps old text.
      const data = currentPromptId
        ? await (await apiPut(`/prompts/${currentPromptId}`,
            { title, body, category: currentCategory, tags: currentTags })).json()
        : await (await apiPost('/prompts', { title, body })).json();
      const wasUpdate = Boolean(currentPromptId);
      currentPromptId = data.id;
      currentCategory = data.category || currentCategory;
      currentTags = Array.isArray(data.tags) ? data.tags : currentTags;
      versionNote.textContent = wasUpdate
        ? `Saved changes to “${data.title}”.`
        : `Saved as “${data.title}”.`;
      await loadPromptList();
      showToast({ type: 'success', title: 'Prompt saved' });
    } catch (err) {
      showToast({ type: 'error', title: `Could not save prompt: ${err?.message || String(err)}` });
    } finally {
      savePromptBtn.disabled = false;
    }
  });

  saveVersionBtn.addEventListener('click', async () => {
    if (saveVersionBtn.disabled) return;
    if (!currentPromptId) {
      showToast({ type: 'info', title: 'Save the prompt first, then save a version' });
      return;
    }
    const title = titleEl.value.trim();
    const body = promptEl.value.trim();
    if (!title || !body) {
      showToast({ type: 'info', title: 'Enter a title and a prompt first' });
      markInvalid(title ? promptEl : titleEl);
      return;
    }
    saveVersionBtn.disabled = true;
    try {
      const data = await (await apiPost(`/prompts/${currentPromptId}/versions`, { title, body })).json();
      versionNote.textContent = `Saved. The previous text is kept as version ${data.version.version} — reopen it from the prompt's version list. The prompt now holds your new text.`;
      showToast({ type: 'success', title: `Version ${data.version.version} saved` });
    } catch (err) {
      showToast({ type: 'error', title: `Could not save version: ${err?.message || String(err)}` });
    } finally {
      saveVersionBtn.disabled = false;
    }
  });

  function renderResults(run) {
    currentRun = run;
    resultsEl.classList.remove('hidden');
    const cards = (run.results || []).map((leg) => {
      const label = names.get(leg.model) || leg.model;
      const meta = leg.error
        ? `<span class="cmp-status" data-status>Failed: ${escapeHtml(leg.error)}</span>`
        : `<span class="cmp-status">~${leg.tokens_est ?? 0} tokens (est.) · ${leg.elapsed_s ?? '?'}s</span>`;
      return `<div class="cmp-card" data-model="${escapeHtml(leg.model)}">
        <div class="cmp-card-head"><strong>${escapeHtml(label)}</strong>${meta}</div>
        <div class="cmp-card-body" data-body tabindex="0">${escapeHtml(leg.output || '')}</div>
        <div class="cmp-card-foot">
          <input type="text" data-note placeholder="Note (optional)" aria-label="Rating note for ${escapeHtml(label)}" maxlength="2000">
          <button class="btn-secondary btn-sm" type="button" data-pi-rate="1">Good</button>
          <button class="btn-secondary btn-sm" type="button" data-pi-rate="-1">Bad</button>
        </div>
      </div>`;
    }).join('');
    resultsEl.innerHTML = `
      <div class="cmp-grid">${cards}</div>
      <p class="settings-hint">Token counts are rough estimates, not measured usage. This run is saved — reopen it from Saved runs below.</p>`;
    resultsEl.querySelectorAll('[data-pi-rate]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        if (btn.disabled) return;
        const card = btn.closest('.cmp-card');
        const model = card?.dataset.model;
        const note = card?.querySelector('[data-note]')?.value || '';
        card?.querySelectorAll('[data-pi-rate]').forEach((b) => { b.disabled = true; });
        btn.disabled = true;
        try {
          await apiPost('/prompt-ide/annotations', {
            target_type: 'workbench_run', target_id: run.id, model,
            rating: Number(btn.dataset.piRate), note,
          });
          showToast({ type: 'success', title: 'Rating saved' });
          await loadDataset();
        } catch (err) {
          showToast({ type: 'error', title: `Could not save rating: ${err?.message || String(err)}` });
          card?.querySelectorAll('[data-pi-rate]').forEach((b) => { b.disabled = false; });
        }
      });
    });
  }

  async function runWorkbench() {
    if (runPending || runBtn.disabled) return;
    runPending = true;
    runBtn.disabled = true;
    statusEl.textContent = 'Running against models…';
    try {
      const data = await (await apiPost('/prompt-ide/runs', {
        prompt: promptEl.value.trim(),
        models: selected.filter(Boolean),
        prompt_id: currentPromptId,
      })).json();
      statusEl.textContent = 'Run finished and saved below.';
      renderResults(data);
      await loadHistory();
    } catch (err) {
      statusEl.textContent = `Run failed: ${err?.message || String(err)}`;
    } finally {
      runPending = false;
      syncControls();
    }
  }

  runBtn.addEventListener('click', runWorkbench);

  async function loadHistory() {
    try {
      const data = await (await apiGet('/prompt-ide/runs')).json();
      const runs = data.runs || [];
      historyEl.innerHTML = runs.length ? runs.map((run) => `
        <div class="hub-card" data-id="${escapeHtml(run.id)}">
          <p><strong>${escapeHtml((run.prompt || '').slice(0, 80))}${(run.prompt || '').length > 80 ? '…' : ''}</strong></p>
          <p class="cmp-muted">${escapeHtml((run.models || []).join(', '))} · ${escapeHtml(run.created_at || '')}</p>
          <button class="btn-secondary btn-sm" type="button" data-pi-reopen="${escapeHtml(run.id)}" aria-label="Reopen saved run: ${escapeHtml((run.prompt || '').slice(0, 80))}">Reopen</button>
        </div>`).join('') : '<p class="cmp-muted">No saved runs yet.</p>';
      historyEl.querySelectorAll('[data-pi-reopen]').forEach((btn) => {
        btn.addEventListener('click', async () => {
          try {
            const run = await (await apiGet(`/prompt-ide/runs/${btn.dataset.piReopen}`)).json();
            renderResults(run);
            statusEl.textContent = 'Saved run reopened.';
          } catch (err) {
            showToast({ type: 'error', title: `Could not reopen run: ${err?.message || String(err)}` });
          }
        });
      });
    } catch {
      historyEl.innerHTML = '<p class="cmp-muted" role="alert">Could not load saved runs.</p>'
        + '<button class="btn-secondary btn-sm" type="button" data-pi-history-retry>Try again</button>';
      historyEl.querySelector('[data-pi-history-retry]')
        ?.addEventListener('click', loadHistory);
    }
  }

  async function loadDataset() {
    const rating = datasetFilter.value || 'all';
    try {
      const data = await (await apiGet(`/prompt-ide/dataset?rating=${rating}`)).json();
      const entries = data.entries || [];
      datasetEl.innerHTML = entries.length ? entries.map((e) => `
        <div class="hub-card" data-pi-entry data-model="${escapeHtml(e.model)}" data-rating="${e.rating ?? ''}">
          <p><strong>${escapeHtml(e.model)}</strong> · ${e.rating === 1 ? 'Good' : e.rating === -1 ? 'Bad' : 'Unrated'} · ~${e.tokens_est ?? 0} tokens (est.) · ${e.elapsed_s ?? '?'}s</p>
          <p class="cmp-muted">${escapeHtml((e.prompt || '').slice(0, 120))}</p>
          <p>${escapeHtml((e.output || '').slice(0, 300))}</p>
          ${e.note ? `<p><em>Note: ${escapeHtml(e.note)}</em></p>` : ''}
        </div>`).join('') : '<p class="cmp-muted">No traces match this filter yet.</p>';
    } catch {
      datasetEl.innerHTML = '<p class="cmp-muted" role="alert">Could not load the dataset.</p>'
        + '<button class="btn-secondary btn-sm" type="button" data-pi-dataset-retry>Try again</button>';
      datasetEl.querySelector('[data-pi-dataset-retry]')
        ?.addEventListener('click', loadDataset);
    }
  }

  datasetFilter.addEventListener('change', loadDataset);
  datasetRefresh.addEventListener('click', loadDataset);

  await loadModels();
  await loadPromptList();
  await loadHistory();
  await loadDataset();
  syncControls();
}
