import { catalogSearch } from '../../shared/catalog_search.js';
import { apiFetch } from '../../shared/http.js';
import { getProviderInfo, readModelCatalog, selectModel } from './models.js';
import { getSelectedModel } from '../../core/state.js';
import { showToast } from '../../shared/toast.js';

// Plain words first; developer terms live in the Details line.
const CAPABILITY_LABELS = {
  chat_image_output: 'make images',
  chat_audio_output: 'speak replies',
  chat_audio_input: 'hear audio',
  tools: 'use tools', chart_tools: 'make charts', vision: 'see images',
  reasoning: 'think step by step', structured_output: 'structured answers',
  documents: 'read documents', citations: 'cite sources',
};

const SAMPLING_LABELS = {
  top_p: 'Top P', top_k: 'Top K',
  frequency_penalty: 'Frequency penalty', presence_penalty: 'Presence penalty',
};

export async function renderModelsWorkspace(body) {
  body.innerHTML = `
    <section class="library model-catalog">
      <details>
        <summary>Provider status</summary>
        <ul aria-label="Connected providers"><li>Checking provider connections…</li></ul>
      </details>
      <div class="artifact-pages catalog-controls">
        <label>Search models <input class="provider-key-input" type="search"></label>
        <label>Provider <select class="provider-key-input"><option value="">All providers</option></select></label>
        <label class="catalog-fit" hidden><input type="checkbox"> Fits this computer</label>
        <button type="button" class="btn-secondary" data-refresh>Refresh models</button>
      </div>
      <p role="status"></p>
      <ul aria-label="Available models"></ul>
      <button type="button" class="btn-secondary" data-more hidden>Show more models</button>
    </section>`;
  const input = body.querySelector('input');
  const select = body.querySelector('select');
  const fits = body.querySelector('.catalog-fit input');
  const refresh = body.querySelector('[data-refresh]');
  const more = body.querySelector('[data-more]');
  const status = body.querySelector('[role="status"]');
  const list = body.querySelector('[aria-label="Available models"]');
  const providerList = body.querySelector('[aria-label="Connected providers"]');
  let models = [];
  let searchModels = () => [];
  const capabilityLabels = Object.entries(CAPABILITY_LABELS);
  let limit = 50;
  let refreshRevision = 0;
  let catalogError = '';
  let partial = false;
  let successfullyLoaded = false;
  // The advisor is independent of the catalogue. Only a positive estimate
  // for a current local model qualifies, never a gateway or a test model.
  let fitMarks = new Map();
  let fitState = 'loading';
  const visibleRows = new Map();
  function estimate(model) {
    const row = fitMarks.get(model.id);
    return !model.catalogStale && model.provider === 'ollama'
      && row?.provider === model.provider && row.local === true ? row : null;
  }

  function updateRows() {
    const selected = getSelectedModel()?.id;
    for (const [model, { use, fitNote }] of visibleRows) {
      use.disabled = selected === model.id;
      use.textContent = use.disabled ? 'Selected for chat' : 'Use this model';
      const fit = estimate(model);
      const label = fit?.fits === true ? 'Likely fits' : fit?.fits === false
        ? 'May need more memory' : fit?.fits_label || '';
      fitNote.textContent = fit?.est_memory_gb ? `${label} · about ${fit.est_memory_gb} GB` : label;
    }
  }

  let filterClearedNote = '';
  // P32-UI25: long unbroken model names must not overflow phones.
  list.style.overflowWrap = 'anywhere';
  providerList.style.overflowWrap = 'anywhere';

  function display() {
    const term = input.value.trim().toLowerCase();
    const provider = select.value;
    const fitOnly = fits.checked;
    const filtered = searchModels(term, model =>
      (!provider || model.provider === provider) && (!fitOnly || estimate(model)?.fits === true));
    const result = filtered.length
      ? `${filtered.length.toLocaleString()} listed model${filtered.length === 1 ? '' : 's'}`
        + (filtered.length > limit
          ? ` Showing ${Math.min(limit, filtered.length)} of ${filtered.length.toLocaleString()}.` : '')
      : fits.checked && fitState === 'loading' ? 'Checking local model memory…'
      : fits.checked && fitState === 'unavailable' ? 'Memory estimates unavailable. Clear the fit filter or refresh models.'
      : term || select.value ? 'No matching models.'
      : fits.checked ? 'No local models are estimated to fit.'
      : 'No models to choose yet.';
    status.textContent = (catalogError
      ? successfullyLoaded ? `${catalogError} Showing the last loaded models. ${result}` : catalogError
      : partial ? `Some providers could not refresh. ${result}`
        : successfullyLoaded ? result : 'Loading models…') + filterClearedNote;
    visibleRows.clear();
    list.replaceChildren();
    more.hidden = filtered.length <= limit;
    for (const model of filtered.slice(0, limit)) {
      const item = document.createElement('li');
      const details = document.createElement('details');
      const heading = document.createElement('summary');
      const metadata = document.createElement('p');
      const info = getProviderInfo(model.provider);
      const modelName = model.name || model.id;
      heading.textContent = modelName.toLowerCase().includes(info.label.toLowerCase())
        && model.provider !== 'ollama' ? modelName
        : `${modelName} — ${model.provider === 'ollama'
          ? 'Ollama · on this computer' : info.label}`;
      const fitNote = document.createElement('span');
      fitNote.className = 'catalog-estimate';
      heading.append(fitNote);
      const capabilities = model.capabilities || {};
      const flags = capabilityLabels.filter(([key]) => capabilities[key] === true).map(([, label]) => label);
      const plain = document.createElement('p');
      plain.textContent = (flags.length ? `Can: ${flags.join(', ')}.` : 'Can: chat.')
        + (model.catalogStale ? ' Last listed — may no longer be available.' : '');
      // Developer depth one line deeper, never mixed into the plain line.
      const facts = [`Model id: ${model.id}`, `Provider: ${model.provider}`];
      if (Number.isFinite(model.context_window)) facts.push(`${model.context_window.toLocaleString()} context tokens`);
      if (Number.isFinite(capabilities.max_output_tokens)) {
        facts.push(`Up to ${capabilities.max_output_tokens.toLocaleString()} reply tokens`);
      }
      if (Array.isArray(capabilities.sampling_parameters) && capabilities.sampling_parameters.length) {
        const labels = capabilities.sampling_parameters.map((parameter) => SAMPLING_LABELS[parameter]).filter(Boolean);
        if (labels.length) facts.push(`Sampling: ${labels.join(', ')}`);
      }
      metadata.textContent = `Details: ${facts.join(' · ')}`;
      const use = document.createElement('button');
      use.type = 'button';
      use.className = 'btn-secondary btn-sm';
      visibleRows.set(model, { use, fitNote });
      use.setAttribute('aria-label', `Use ${model.name || model.id} for chat`);
      use.addEventListener('click', () => {
        selectModel(model);
        showToast({ type: 'success', title: 'Model selected',
          message: `${model.name || model.id} will answer your next message.` });
        updateRows();
        heading.focus({ preventScroll: true });
      });
      details.append(heading, plain, use, metadata);
      item.append(details);
      list.append(item);
    }
    updateRows();
  }

  async function loadCatalog() {
    const revision = ++refreshRevision;
    const refreshHadFocus = document.activeElement === refresh;
    refresh.disabled = true;
    refresh.title = 'Refreshing models…';
    status.textContent = 'Loading models…';
    const providerRequest = apiFetch('/providers').then((response) => response.json()).catch(() => null);
    fitState = 'loading';
    fitMarks.clear();
    if (successfullyLoaded) {
      if (fits.checked) display();
      else updateRows();
    }
    void apiFetch('/models/advisor/providers')
      .then((response) => (response.ok ? response.json() : null))
      .catch(() => null)
      .then((data) => {
        if (revision !== refreshRevision || !status.isConnected) return;
        fitState = Array.isArray(data?.models) ? 'ready' : 'unavailable';
        if (fitState === 'ready') {
          fitMarks = new Map(data.models.filter(row => row?.id).map(row => [row.id, row]));
        }
        if (!successfullyLoaded) return;
        // Do not collapse details or lose keyboard focus on a late estimate.
        if (fits.checked) display();
        else updateRows();
      });
    void providerRequest.then((statuses) => {
      if (revision !== refreshRevision) return;
      providerList.replaceChildren();
      const labels = { online: 'Connected — key checked', local: 'On this computer — no key needed' };
      const entries = Array.isArray(statuses)
        ? statuses.map((provider) => `${getProviderInfo(provider.id).label} · ${labels[provider.state] || 'Status unavailable — not proven ready'}`)
        : ['Provider status unavailable — not proven ready.'];
      for (const entry of entries.length ? entries
        : ['No reachable providers yet. Add a key in Keys, or start Ollama (Local models) — it needs no key.']) {
        const item = document.createElement('li');
        item.textContent = entry;
        providerList.append(item);
      }
    });
    try {
      const catalog = await readModelCatalog(models);
      if (revision !== refreshRevision || !status.isConnected) return;
      models = catalog.models;
      searchModels = catalogSearch(models, model => [
        model.name || model.id, model.id, getProviderInfo(model.provider).label, model.provider,
        ...capabilityLabels.filter(([key]) => model.capabilities?.[key] === true)
          .map(([key, label]) => `${key} ${label}`),
      ]);
      partial = catalog.partial;
      successfullyLoaded = true;
      catalogError = '';
      const selection = select.value;
      const providers = [...new Set(models.map(({ provider }) => provider).filter(Boolean))].sort();
      fits.parentElement.hidden = !providers.includes('ollama') && !fits.checked;
      select.replaceChildren(new Option('All providers', ''),
        ...providers.map((id) => new Option(
          id === 'ollama' ? 'Ollama · on this computer' : getProviderInfo(id).label, id)));
      if (providers.includes(selection)) select.value = selection;
      // P32-UI25: a vanished provider filter reset silently, so the
      // list suddenly showed every provider with no explanation.
      filterClearedNote = selection && !providers.includes(selection)
        ? ` Your provider filter was cleared because ${selection} is no longer listed.` : '';
    } catch (error) {
      catalogError = `Could not load models. ${error.message}`;
    } finally {
      refresh.disabled = false;
      refresh.title = '';
      display();
      if (refreshHadFocus && document.activeElement === document.body) refresh.focus();
    }
  }

  function filter() { limit = 50; filterClearedNote = ''; display(); }
  input.addEventListener('input', filter);
  select.addEventListener('change', filter);
  fits.addEventListener('change', filter);
  refresh.addEventListener('click', loadCatalog);
  more.addEventListener('click', () => {
    const firstNewIndex = limit;
    limit += 50;
    display();
    // Show more hides itself at the end of the list; move focus to
    // the first newly shown model instead of dropping it to <body>.
    if (more.hidden) {
      const firstNew = list.children[firstNewIndex]?.querySelector('summary');
      if (firstNew) { firstNew.tabIndex = -1; firstNew.focus(); }
      else status.focus?.();
    }
  });
  await loadCatalog();
}
