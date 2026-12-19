import { apiFetch } from '../../shared/http.js';
import { readModelCatalog } from './models.js';

const CAPABILITY_LABELS = {
  chat_image_output: 'Image replies',
  chat_audio_output: 'Audio replies',
  chat_audio_input: 'WAV input',
  streaming: 'Streaming', tools: 'Tools', chart_tools: 'Chart generation', vision: 'Image input',
  reasoning: 'Reasoning', structured_output: 'Structured output', documents: 'Documents', citations: 'Citations',
};

const SAMPLING_LABELS = {
  top_p: 'Top P', top_k: 'Top K',
  frequency_penalty: 'Frequency penalty', presence_penalty: 'Presence penalty',
};

export async function renderModelsWorkspace(body) {
  body.innerHTML = `
    <section class="library">
      <details>
        <summary>Provider status</summary>
        <ul aria-label="Connected providers"><li>Checking provider connections…</li></ul>
      </details>
      <div class="artifact-pages">
        <label>Search models <input class="provider-key-input" type="search"></label>
        <label>Provider <select class="provider-key-input"><option value="">All providers</option></select></label>
        <button type="button" class="btn-secondary" data-refresh>Refresh catalogue</button>
      </div>
      <p role="status"></p>
      <ul aria-label="Available models"></ul>
      <button type="button" class="btn-secondary" data-more hidden>Show more models</button>
    </section>`;
  const input = body.querySelector('input');
  const select = body.querySelector('select');
  const refresh = body.querySelector('[data-refresh]');
  const more = body.querySelector('[data-more]');
  const status = body.querySelector('[role="status"]');
  const list = body.querySelector('[aria-label="Available models"]');
  const providerList = body.querySelector('[aria-label="Connected providers"]');
  let models = [];
  let limit = 50;
  let refreshRevision = 0;
  let catalogError = '';
  let partial = false;
  let successfullyLoaded = false;
  // P3-69 (D-P3-69-3): local-model fit marks from the existing advisor
  // endpoint, keyed by model id. Empty until/unless the advisor
  // answers — a failed advisor fetch leaves the catalog unmarked
  // rather than guessing whether a model fits this machine.
  let fitMarks = new Map();
  let filterClearedNote = '';
  // P32-UI25: long unbroken model names must not overflow phones.
  list.style.overflowWrap = 'anywhere';
  providerList.style.overflowWrap = 'anywhere';

  function display() {
    const term = input.value.trim().toLowerCase();
    const filtered = models.filter((model) => (!select.value || model.provider === select.value)
      && `${model.name} ${model.id}`.toLowerCase().includes(term));
    const result = filtered.length
      ? `${filtered.length.toLocaleString()} available model${filtered.length === 1 ? '' : 's'}`
        + (filtered.length > limit
          ? ` Showing ${Math.min(limit, filtered.length)} of ${filtered.length.toLocaleString()}.` : '')
      : term || select.value ? 'No matching models.' : 'No selectable models.';
    status.textContent = (catalogError
      ? successfullyLoaded ? `${catalogError} Showing the last loaded catalog. ${result}` : catalogError
      : partial ? `Some providers could not refresh. ${result}`
        : successfullyLoaded ? result : 'Loading models…') + filterClearedNote;
    list.replaceChildren();
    more.hidden = filtered.length <= limit;
    for (const model of filtered.slice(0, limit)) {
      const item = document.createElement('li');
      const details = document.createElement('details');
      const heading = document.createElement('summary');
      const metadata = document.createElement('p');
      heading.textContent = model.name || model.id;
      const capabilities = model.capabilities || {};
      const flags = Object.entries(CAPABILITY_LABELS).filter(([key]) => capabilities[key] === true).map(([, label]) => label);
      const facts = [model.id, model.provider, model.catalogStale && 'Last listed', ...flags];
      // P3-69: mark local models with their hardware fit; remote
      // models consume no local memory and get no mark.
      const fit = fitMarks.get(model.id);
      if (fit && fit.local && fit.fits_label) {
        facts.push(fit.est_memory_gb ? `${fit.fits_label} (est. ${fit.est_memory_gb} GB)` : fit.fits_label);
      }
      if (Number.isFinite(model.context_window)) facts.push(`${model.context_window.toLocaleString()} context tokens`);
      if (Number.isFinite(capabilities.max_output_tokens)) {
        facts.push(`Up to ${capabilities.max_output_tokens.toLocaleString()} reply tokens`);
      }
      if (Array.isArray(capabilities.sampling_parameters) && capabilities.sampling_parameters.length) {
        const labels = capabilities.sampling_parameters.map((parameter) => SAMPLING_LABELS[parameter]).filter(Boolean);
        if (labels.length) facts.push(labels.join(', '));
      }
      metadata.textContent = facts.filter(Boolean).join(' · ');
      details.append(heading, metadata);
      item.append(details);
      list.append(item);
    }
  }

  async function loadCatalog() {
    const revision = ++refreshRevision;
    const refreshHadFocus = document.activeElement === refresh;
    refresh.disabled = true;
    refresh.title = 'Refreshing the catalogue…';
    status.textContent = 'Loading models…';
    const providerRequest = apiFetch('/providers').then((response) => response.json()).catch(() => null);
    // P3-69: fit marks load alongside the catalog; failure is silent
    // (unmarked catalog), never a catalog error.
    void apiFetch('/models/advisor/providers')
      .then((response) => (response.ok ? response.json() : null))
      .then((data) => {
        if (revision !== refreshRevision || !data || !Array.isArray(data.models)) return;
        fitMarks = new Map(data.models.map((row) => [row.id, row]));
        if (successfullyLoaded) display();
      })
      .catch(() => {});
    void providerRequest.then((statuses) => {
      if (revision !== refreshRevision) return;
      providerList.replaceChildren();
      const labels = { online: 'Connected', local: 'On this computer' };
      const entries = Array.isArray(statuses)
        ? statuses.map((provider) => `${provider.label || provider.id} · ${labels[provider.state] || 'Status unavailable'}`)
        : ['Provider status unavailable.'];
      for (const entry of entries.length ? entries : ['No reachable providers.']) {
        const item = document.createElement('li');
        item.textContent = entry;
        providerList.append(item);
      }
    });
    try {
      const catalog = await readModelCatalog(models);
      if (revision !== refreshRevision || !status.isConnected) return;
      models = catalog.models;
      partial = catalog.partial;
      successfullyLoaded = true;
      catalogError = '';
      const selection = select.value;
      const providers = [...new Set(models.map(({ provider }) => provider).filter(Boolean))].sort();
      select.replaceChildren(new Option('All providers', ''), ...providers.map((id) => new Option(id, id)));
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
