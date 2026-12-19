/**
 * Models feature - Model selection, provider listing, and live model fetching.
 */

import { getSetting } from '../../shared/settings_store.js';
import { ApiError, getApiBaseUrl, apiFetch, streamChatCompletion } from '../../shared/http.js';
import { showToast } from '../../shared/toast.js';
import { escapeHtml, bucketFor } from '../../shared/utils.js';
import {
  getProviders, setProviders, subscribeProviders, getModels, setModels, getSelectedModel, setSelectedModel,
  getActiveProviderFilter, setActiveProviderFilter
} from '../../core/state.js';
import { PROVIDER_COLORS } from '../../shared/constants.js';


let elements = {};
let catalogRequest;
let catalogState = 'loading';
let catalogRefreshFailed = false;
let providerState = 'loading';
let selectionRequired = false;
const PARTIAL_CATALOG_NOTICE = 'Some providers could not refresh. Earlier results remain available.';

// FIX2-PERF: unchanged catalogue revalidates 304/0 B; snapshot is the
// exact listed entries last confirmed, identical for every caller.
let catalogEtag = null;
let catalogSnapshot = null;

export async function readModelCatalog(previous, options) {
  const headers = { ...(options?.headers || {}),
    ...(options?.force ? { 'X-Sangam-Refresh': '1' } : {}),
    ...(catalogEtag && catalogSnapshot && !options?.force
      ? { 'X-Sangam-If-None-Match': catalogEtag } : {}) };
  const response = await apiFetch('/models', { ...options, headers });
  let entries;
  if (response.status === 304 && catalogSnapshot) {
    entries = catalogSnapshot;
  } else {
    const document = await response.json();
    entries = Array.isArray(document) ? document : document?.models;
    if (Array.isArray(entries)) {
      catalogEtag = response.headers.get('etag') || null;
      catalogSnapshot = entries;
    }
  }
  if (!Array.isArray(entries)) throw new Error('Invalid model catalog response.');
  const listed = entries.filter((model) => typeof model?.id === 'string' && model.id);
  const incomplete = new Set((response.headers.get('X-Sangam-Incomplete-Providers') || '').split(',').filter(Boolean));
  // FIX6-SPEED: server answered from its short-lived cache while a
  // refresh runs in the background — say so plainly in the picker.
  const stale = response.headers.get('X-Sangam-Models-Stale') === '1';
  const listedIds = new Set(listed.map((model) => model.id));
  const retained = previous.filter((model) => incomplete.has(model.provider) && !listedIds.has(model.id))
    .map((model) => ({ ...model, catalogStale: true }));
  const models = [...listed, ...retained];
  // Ollama is optional. Report an outage when this catalog has Ollama entries to recover.
  const partial = [...incomplete].some((provider) => provider !== 'ollama')
    || (incomplete.has('ollama') && models.some((model) => model.provider === 'ollama'));
  return { models, partial, stale };
}

function setCatalogState(state) {
  if (catalogState === state) return;
  catalogState = state;
  window.dispatchEvent(new Event('sangam:model-catalog-state'));
}

/** REF-3: current model-catalog load state ('loading' | 'ready' | 'partial' | 'stale' | 'error'). */
export function getModelCatalogState() {
  return catalogState;
}

/** P4-G1 (G-17): provider reachability probe state
 * ('loading' | 'ready' | 'unreachable' | 'error'). The composer's
 * offline boundary line keys off this so it never renders an
 * "unreachable" claim before the first real probe resolves. */
export function getProviderReachabilityState() {
  return providerState;
}

/**
 * Initialize DOM element references.
 */
export function initElements() {
  elements = {
    modelSelector: $('#modelSelector'),
    modelSelectorBtn: $('#modelSelectorBtn'),
    modelDropdown: $('#modelDropdown'),
    modelSearch: $('#modelSearch'),
    modelSearchClear: $('#modelSearchClear'),
    modelList: $('#modelList'),
    modelProviderFilters: $('#modelProviderFilters'),
    connPulse: $('#connPulse'),
    onboardingHint: $('#onboardingHint'),
    providerStatusList: $('#providerStatusList'),
  };
}

/**
 * Load providers and models from backend.
 * This is the main entry point called on app start.
 */
export async function loadProvidersAndModels(force = false) {
  // FIX5-SPEED: start warming the saved default local model now, in
  // parallel with the catalogue probe below. Before, the preload
  // only began after /models returned and selectModel ran, so the
  // cold load (seconds on a weak laptop) started a full catalogue
  // round-trip late. The backend still validates the model is
  // installed and single-flights the preload; a cloud default, an
  // empty default, or a stale id simply warms nothing, and the
  // selectModel path below still covers the no-default case.
  try {
    const saved = String(getSetting('defaultModel') || '');
    const local = saved.match(/^ollama(?:::|\/|:)(?:ollama\/)?(.+)$/);
    if (local) warmLocalModel({ provider: 'ollama', name: local[1] });
  } catch { /* warm-up is best-effort */ }
  catalogRequest?.abort();
  const request = new AbortController();
  catalogRequest = request;
  const options = { signal: request.signal, force };
  setCatalogState('loading');
  providerState = 'loading';
  if (!getModels().length || elements.modelSelector?.classList.contains('open')) {
    renderModelList(elements.modelSearch?.value);
  }
  renderConnPulse();

  // Model selection can proceed while the independent reachability checks run.
  async function loadProviderStatus() {
    let providers;
    try {
      providers = await (await apiFetch('/providers', options)).json();
      if (!Array.isArray(providers)) throw new Error('Invalid provider status response.');
      // P47-UI40: malformed rows must not crash the pulse/list.
      providers = providers.filter((p) => p && typeof p.id === 'string' && p.id);
    } catch (error) {
      if (request.signal.aborted) return;
      providerState = error instanceof ApiError && error.status === 0 ? 'unreachable' : 'error';
      // P47-UI40: a failed refresh keeps the providers already
      // shown, labelled as possibly out of date — wiping them read
      // as "no providers exist" (fake-empty).
      renderProviderStatusList();
      renderConnPulse();
      return;
    }
    if (request.signal.aborted) return;
    providerState = 'ready';
    setProviders(providers);
    renderProviderStatusList();
    renderConnPulse();
  }
  void loadProviderStatus();

  try {
    const { models, partial, stale } = await readModelCatalog(getModels(), options);
    if (request.signal.aborted) return;
    catalogRefreshFailed = false;
    setCatalogState(partial ? 'partial' : stale ? 'stale' : 'ready');
    setModels(models);

    if (!models.length) {
      if (partial) {
        if (getSelectedModel()) selectionRequired = true;
        clearSelectedModel('Choose a model', 'Some providers could not load their models');
        renderProviderFilters();
        renderModelList(elements.modelSearch?.value);
      } else {
        handleNoModels();
      }
      return;
    }

    elements.onboardingHint?.classList.add('hidden'); // models exist: no message needed

    // Select first available model or previously selected
    const selected = getSelectedModel();
    const model = selected ? models.find((m) => m.id === selected.id) : selectionRequired ? null : models[0];
    if (model) selectModel(model, { silent: true });
    else {
      selectionRequired = true;
      clearSelectedModel('Choose a model', 'The previous model is no longer listed');
    }

    renderProviderFilters();
    renderModelList(elements.modelSearch?.value);
    // OPT-7 (D-OPT7-4): the pulse is rendered when the provider list
    // resolves, which can precede the model catalog — re-render it now
    // that getModels() is populated, or "Local test model only" never
    // replaces the "No reachable providers" rendered a moment earlier.
    renderConnPulse();

    // Chat list is loaded by app.js via sidebarLoadChatList()
  } catch (err) {
    if (!request.signal.aborted) handleLoadError(err);
  }
}

/**
 * Handle case when no models are available.
 */
// Q1-CALM: exactly one surface explains "no model yet" at a time.
// While first-run setup is still owed, its panel (or the banner after
// skipping) is that surface, so the welcome hero card stays hidden;
// once setup is done/dismissed and no banner is up, the hero card is
// the one calm message. The chip is just a control label, and no
// toast repeats the news.
export function syncOnboardingHint() {
  const hint = elements.onboardingHint || document.getElementById('onboardingHint');
  if (!hint) return;
  let setupSettled = false;
  try {
    setupSettled = Boolean(localStorage.getItem('sangam:setup-done')
      || localStorage.getItem('sangam:setup-dismissed'));
  } catch { /* storage unavailable: setup panel owns the message */ }
  const setupShowing = Boolean(document.getElementById('firstRunSetup')
    || document.getElementById('setupBanner'));
  const show = setupSettled && !setupShowing && getModels().length === 0
    && catalogState !== 'loading';
  hint.classList.toggle('hidden', !show);
}

let onboardingSyncWired = false;
function wireOnboardingSync() {
  if (onboardingSyncWired) return;
  onboardingSyncWired = true;
  // Setup dismissed/skipped/finished: the hero card may become (or
  // stop being) the one message.
  window.addEventListener('sangam:setup-settled', syncOnboardingHint);
}

function handleNoModels() {
  if (getSelectedModel()) selectionRequired = true;
  clearSelectedModel('No model yet', '');
  renderProviderFilters();
  renderModelList();
  renderProviderStatusList();
  renderConnPulse();
  wireOnboardingSync();
  syncOnboardingHint();
  // Wire the onboarding card's Settings button (was dead — no listener).
  const onboardingBtn = document.getElementById('onboardingOpenSettings');
  if (onboardingBtn && !onboardingBtn.dataset.wired) {
    onboardingBtn.dataset.wired = '1';
    onboardingBtn.addEventListener('click', () => {
      import('../settings/open.js').then((m) => m.openSettings());
    });
  }
  // Q1-CALM: no toast here — the one calm setup/welcome message
  // already says it; a toast was the fifth repetition.
}

/**
 * Handle provider/model load error.
 */
function handleLoadError(err) {
  catalogRefreshFailed = true;
  setCatalogState(getModels().length ? 'stale' : 'error');
  if (catalogState === 'error') clearSelectedModel('Connection error', 'Model catalog unavailable');
  renderProviderFilters();
  renderModelList(elements.modelSearch?.value);
  showToast({ type: 'error', title: 'Could not load models', message: err.message });
}

/**
 * Q2: the model name is the plain label of this button — visible on
 * phones too (truncated by CSS, never hidden) and named for assistive
 * tech, so the button never reads as bare dots.
 */
function setModelButtonName(name) {
  const button = elements.modelSelectorBtn;
  if (!button) return;
  button.querySelector('.model-name').textContent = name;
  button.setAttribute('aria-label', `Model: ${name}. Click to switch models or providers.`);
  // FIX35-C: at 320px the name ellipsises (107px in a 48px slot);
  // the tooltip must carry the full name, not only generic words.
  button.title = `Model: ${name} — click to switch models or providers.`;
}

function clearSelectedModel(name, description) {
  setSelectedModel(null);
  setModelButtonName(name);
  elements.modelSelectorBtn.querySelector('.model-provider').textContent = description;
  updateSelectedProvider();
  // Q1-CALM: send stays clickable with no model — clicking explains
  // plainly and keeps the draft, instead of a dead button.
}

/**
 * Get provider display info.
 *
 * OPT-7 (D-OPT7-4): the mock is a built-in local test provider, never a
 * live one — /providers only lists key-linked + endpoint-up providers,
 * so the mock is absent there and used to fall through to state
 * 'unknown' → 'Status unavailable' even though it is the only working
 * model. Label it honestly as a local test model instead.
 */
const VIRTUAL_PROVIDERS = {
  auto: 'Auto routing', combo: 'Combos', alias: 'Aliases',
};

export function getProviderInfo(providerId) {
  // P7-6: virtual auto/combo/alias entries are selectors over the
  // connected providers, not providers themselves.
  if (VIRTUAL_PROVIDERS[providerId]) {
    return {
      label: VIRTUAL_PROVIDERS[providerId], state: 'online',
      statusLabel: 'Sangam picks for you',
      color: PROVIDER_COLORS[providerId] || '#9AA1AC',
    };
  }
  const status = getProviders().find((p) => p.id === providerId);
  const isMock = providerId === 'mock';
  const state = isMock && !status ? 'local' : (status?.state || 'unknown');
  return {
    label: isMock ? 'Mock' : (status?.label || providerId || 'Other models'),
    state,
    statusLabel: isMock ? 'Local test model'
      : ({ online: 'Key linked', local: 'On this computer', offline: 'Not linked — add a key in Settings' }[state]
      || (providerState === 'loading' ? 'Checking connection' : 'Status unavailable')),
    color: PROVIDER_COLORS[providerId] || '#9AA1AC',
  };
}

export function getModelCapabilityLabels(model) {
  const caps = model.capabilities || {};
  // SG-0040: the selector shows the full truthful capability set the catalog
  // already carries, with the same labels as the Models workspace
  // (catalog.js CAPABILITY_LABELS). `streaming` is True for every model and
  // `chat_image_input` is always accompanied by `vision`, so neither is a
  // discriminating indicator here.
  return [
    modelSupportsReasoning(model) && 'Reasoning',
    caps.vision && 'Vision',
    caps.tools && 'Tool calling',
    caps.chart_tools && !caps.tools && 'Chart generation',
    caps.chat_image_output && 'Image replies',
    caps.chat_audio_output && 'Audio replies',
    caps.chat_audio_input && 'WAV input',
    caps.structured_output && 'Structured output',
    caps.documents && 'Documents',
    caps.citations && 'Citations',
  ].filter(Boolean);
}

export function modelSupportsReasoning(model) {
  return Boolean(model?.capabilities?.reasoning ?? model?.supports_reasoning);
}

export function modelReasoningIsOff(model, effort) {
  if (getModelReasoningEfforts(model).includes(effort)) return effort === 'off';
  return model?.capabilities?.reasoning_off_by_default === true;
}

export function modelSupportsChatTools(model, effort) {
  const capabilities = model?.capabilities;
  return (capabilities?.tools === true || capabilities?.chart_tools === true)
    && (!capabilities.chat_tools_requires_reasoning_off || modelReasoningIsOff(model, effort));
}

export const REASONING_EFFORT_LABELS = new Map([
  ['minimal', 'Minimal'],
  ['low', 'Low'], ['medium', 'Medium'], ['high', 'High'], ['extra_high', 'Extra High'],
  ['max', 'Maximum'], ['on', 'On'], ['off', 'Off'],
]);

export function getModelReasoningEfforts(model) {
  const advertised = model?.capabilities?.reasoning_efforts;
  if (Array.isArray(advertised)) return advertised.filter((effort) => REASONING_EFFORT_LABELS.has(effort));
  // SG-0043: never invent effort choices for a model that only advertises
  // reasoning without listing its efforts. Callers treat an empty list as
  // "no adjustable reasoning", so Think becomes unavailable for such models
  // instead of sending a made-up effort to the provider.
  return [];
}

// Format context window nicely
function formatContextSize(model) {
  const ctx = model.context_window || model.max_tokens || 0;
  if (!ctx) return '';
  if (ctx >= 1000000) return Math.round(ctx/1000000) + "M";
  if (ctx >= 1000) return Math.round(ctx/1000) + "k";
  return String(ctx);
}

// P39-CHATFIX: one plain line per row. Capability soup and context
// detail live one step deeper (title + aria-label), not on the row.
const AUTO_PLAIN = {
  auto: 'Best balance for each message',
  'auto/cheap': 'Lowest cost — free and local first',
  'auto/fast': 'Fastest replies',
  'auto/coding': 'Best for code',
  'auto/thrifty': 'Free or on this computer only',
};

function modelPlainLine(model, info) {
  if (AUTO_PLAIN[model.id]) return AUTO_PLAIN[model.id];
  if (model.provider === 'ollama') return 'On this computer · free';
  if (model.provider === 'mock') return 'On this computer · test model';
  if (model.provider === 'combo' || model.provider === 'alias') {
    return model.description || info.label;
  }
  return `${info.label} · ${info.statusLabel.toLowerCase()}`;
}

function modelGroupLabel(providerId, info) {
  if (providerId === 'auto') return 'Auto — Sangam picks for you';
  if (providerId === 'ollama') return 'On this computer — free';
  return `${info.label} · ${info.statusLabel}`;
}

const syncListFade = (list) => list?.classList.toggle('menu-more-below',
  list.scrollHeight - list.scrollTop - list.clientHeight > 4);

export function renderModelList(filter = '') {
  const list = elements.modelList;
  if (!list) return;

  const focused = list.contains(document.activeElement) ? document.activeElement : null;
  const focusedId = focused?.dataset.modelId;
  const restoreFocus = () => {
    if (!focused || !elements.modelSelector?.classList.contains('open')) return;
    const target = focusedId && [...list.querySelectorAll('[data-model-id]')]
      .find((option) => option.dataset.modelId === focusedId);
    (target || elements.modelSearch).focus({ preventScroll: true });
  };
  list.innerHTML = '';
  if (catalogState === 'stale' || catalogState === 'error' || catalogState === 'partial') {
    const notice = catalogState === 'partial' ? PARTIAL_CATALOG_NOTICE
      : catalogState === 'stale' ? catalogRefreshFailed ? 'Refresh failed. Showing the last loaded models.' : 'Showing the last loaded models while they refresh.' : 'Models could not load.';
    list.innerHTML = `<p role="status" class="no-results">${notice}</p>
      <button type="button" class="btn-secondary" data-retry-models>Try loading models again</button>`;
    list.querySelector('[data-retry-models]').addEventListener('click', () => {
      elements.modelSearch.focus();
      void loadProvidersAndModels(true);
    });
  }

  const models = getModels();
  if (models.length && catalogState === 'loading') {
    list.insertAdjacentHTML('afterbegin', '<p role="status" class="no-results">Refreshing models…</p>');
  }
  if (!models.length) {
    restoreFocus();
    if (catalogState === 'loading') {
      list.innerHTML = '<p role="status" class="no-results">Loading models…</p>';
      return;
    }
    if (catalogState === 'error' || catalogState === 'partial') {
      return;
    }
    list.innerHTML = `<div class="no-results">No models to choose from yet. Connect a model in Settings, or start Ollama for a free model on this computer.<br><button class="btn-secondary" type="button" id="openProviderSettingsBtn">Open Settings to connect a model</button></div>`;
    $('#openProviderSettingsBtn')?.addEventListener('click', () => {
      closeModelDropdown();
      import('../settings/open.js').then((m) => m.openSettings());
    });
    return;
  }

  appendModelChoices(list, filter, {
    selectedId: getSelectedModel()?.id, providerFilter: getActiveProviderFilter(),
    choose: (model) => {
      selectModel(model, { silent: true });
      closeModelDropdown();
      elements.modelSelectorBtn.focus();
    },
  });
  restoreFocus();
  syncListFade(list);
}

function appendModelChoices(list, filter, { selectedId, providerFilter = 'all', choose, choices = null }) {
  const terms = filter.trim().toLocaleLowerCase().split(/\s+/).filter(Boolean);
  const grouped = new Map();
  // FIX7-CHAT: the workspace picker passes its pinned-first order;
  // re-reading getModels() here threw that order away.
  (choices || getModels())
    .filter((m) => {
      const info = getProviderInfo(m.provider);
      const fields = [m.name, m.id, m.litellm_id, info.label, ...getModelCapabilityLabels(m)]
        // FIN-5 (M-P51): the slug/id stay searchable (power users can type
        // them) but are never displayed — the option line below shows the
        // display name and provider label only.
        .filter((value) => typeof value === 'string').map((value) => value.toLocaleLowerCase());
      return (providerFilter === 'all' || m.provider === providerFilter)
        && terms.every((term) => fields.some((value) => value.includes(term)));
    })
    .forEach((m) => {
      if (!grouped.has(m.provider)) grouped.set(m.provider, []);
      grouped.get(m.provider).push(m);
    });

  if (!grouped.size) {
    const empty = document.createElement('div');
    empty.className = 'no-results';
    empty.setAttribute('role', 'status');
    empty.textContent = `No models match “${filter.trim()}”`;
    list.appendChild(empty);
    return;
  }

  // Auto/combo/alias selectors first, then providers as listed.
  const groupOrder = (pid) => ({ auto: 0, combo: 1, alias: 2 }[pid] ?? 3);
  const orderedGroups = [...grouped].sort((a, b) => groupOrder(a[0]) - groupOrder(b[0]));
  for (const [pid, models] of orderedGroups) {
    const info = getProviderInfo(pid);
    const label = document.createElement('div');
    label.className = 'model-group-label';
    label.dataset.modelGroup = pid;
    label.textContent = modelGroupLabel(pid, info);
    list.appendChild(label);

    for (const m of models) {
      const opt = document.createElement('button');
      opt.type = 'button';
      opt.className = 'model-option' + (m.id === selectedId ? ' selected' : '');
      opt.setAttribute('aria-pressed', String(m.id === selectedId));
      opt.dataset.modelProvider = pid;
      opt.dataset.modelId = m.id;
      const capabilities = getModelCapabilityLabels(m);
      const ctxStr = formatContextSize(m);
      const plain = modelPlainLine(m, info);
      const deeper = [m.description, capabilities.length
        ? `Can: ${capabilities.map((c) => c.toLowerCase()).join(', ')}` : '',
        ctxStr ? `${ctxStr} context` : ''].filter(Boolean).join(' · ');
      // FIX35-C: a long model name ellipsises in its row; the tooltip
      // starts with the full name, then the deeper detail.
      opt.title = deeper ? `${m.name || m.id} — ${deeper}` : (m.name || m.id);
      opt.setAttribute('aria-label',
        `${m.name || m.id}. ${plain}.${m.id === selectedId ? ' Selected.' : ''}${deeper ? ` ${deeper}` : ''}`);
      opt.innerHTML = `
        <span class="provider-dot" style="--dot-color:${info.color}"></span>
        <span class="model-option-meta">
          <span class="model-option-name">${escapeHtml(m.name || m.id)}</span>
          <small><span data-model-provider-name>${escapeHtml(plain)}</span>${m.catalogStale ? ' · Last listed' : ''}</small>
        </span>
        ${ctxStr ? `<span class="model-option-context">${ctxStr} context</span>` : ''}
        ${m.id === selectedId ? '<span class="model-option-check" aria-hidden="true"><i class="fa-solid fa-check" aria-hidden="true"></i></span>' : ''}
        <span class="status-dot ${escapeHtml(info.state)}" role="img" aria-label="${info.statusLabel}" title="${info.statusLabel}"></span>
      `;
      opt.addEventListener('click', () => choose(m));
      list.appendChild(opt);
    }
  }
}

function navigateModelChoices(event, search, list) {
  if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey || event.isComposing) return;
  const fromSearch = event.target === search;
  const option = event.target.closest('[data-model-id]');
  if (!fromSearch && !option) return;
  const options = [...list.querySelectorAll('[data-model-id]')];
  if (!options.length) return;
  const current = options.indexOf(option);
  let next;
  if (event.key === 'ArrowDown') next = Math.min(current + 1, options.length - 1);
  else if (event.key === 'ArrowUp') next = current < 0 ? options.length - 1 : Math.max(0, current - 1);
  else if (event.key === 'Home' && option) next = 0;
  else if (event.key === 'End' && option) next = options.length - 1;
  else if (event.key === 'Enter' && fromSearch) {
    event.preventDefault();
    if (options.length === 1) options[0].click();
    else options[0].focus();
    return;
  } else return;
  event.preventDefault();
  options[next].focus();
}

export function wireWorkspaceModelPicker(trigger, { selectedId, choose, signal }) {
  let dialog;
  let search;
  let list;

  function update() {
    const id = selectedId();
    const model = getModels().find((item) => item.id === id);
    const label = model ? model.name || model.id : id ? `Unavailable: ${id}` : 'Choose a model';
    trigger.dataset.modelId = id || '';
    trigger.textContent = label;
    trigger.setAttribute('aria-label', `Model: ${label}`);
    trigger.title = `Model: ${label} — click to switch models.`;
    if (dialog?.open) render();
  }

  function render() {
    const focused = list.contains(document.activeElement) ? document.activeElement : null;
    const focusedId = focused?.dataset.modelId;
    // P7-11b: pinned models sort first in the picker.
    let _pinned = [];
    try { _pinned = JSON.parse(getSetting('pinnedModels') || '[]'); } catch { _pinned = []; }
    const choices = [...getModels()].sort((a, b) =>
      (_pinned.includes(b.id) ? 1 : 0) - (_pinned.includes(a.id) ? 1 : 0));
    list.replaceChildren();
    const status = catalogState === 'loading' ? (choices.length ? 'Refreshing models…' : 'Loading models…')
      : catalogState === 'stale' ? catalogRefreshFailed ? 'Refresh failed. Showing the last loaded models.' : 'Showing the last loaded models while they refresh.'
        : catalogState === 'partial' ? PARTIAL_CATALOG_NOTICE
          : catalogState === 'error' ? 'Models could not load.'
          : choices.length ? '' : 'No models to choose yet. Link a provider in Settings or start Ollama.';
    if (status) {
      const note = document.createElement('p');
      note.className = 'settings-hint';
      note.setAttribute('role', 'status');
      note.textContent = status;
      list.append(note);
    }
    if (catalogState !== 'loading' && (catalogState !== 'ready' || !choices.length)) {
      const retry = document.createElement('button');
      retry.type = 'button';
      retry.className = 'btn-secondary';
      retry.textContent = 'Try loading models again';
      retry.addEventListener('click', () => {
        search.focus();
        void loadProvidersAndModels(true);
      });
      list.append(retry);
    }
    if (choices.length) {
      appendModelChoices(list, search.value, {
        selectedId: selectedId(), choices,
        choose(model) {
          choose(model.id);
          dialog?.close();
        },
      });
    }
    syncListFade(list);
    if (focused) {
      const option = focusedId && [...list.querySelectorAll('[data-model-id]')]
        .find((item) => item.dataset.modelId === focusedId);
      (option || search).focus({ preventScroll: true });
    }
  }

  trigger.addEventListener('click', () => {
    if (dialog) return;
    dialog = document.createElement('dialog');
    const mounted = dialog;
    dialog.className = 'file-preview-dialog workspace-model-dialog';
    dialog.setAttribute('aria-label', 'Choose a model');
    dialog.innerHTML = `
      <div class="workspace-model-dialog-heading">
        <h2>Choose a model</h2>
        <button class="btn-secondary" type="button">Close</button>
      </div>
      <label>Search models<input type="search" class="provider-key-input" autofocus autocomplete="off"></label>
      <div class="model-list"></div>`;
    search = dialog.querySelector('input');
    list = dialog.querySelector('.model-list');
    dialog.querySelector('button').addEventListener('click', () => dialog?.close());
    search.addEventListener('input', render);
    list.addEventListener('scroll', () => syncListFade(list),
      { passive: true });
    dialog.addEventListener('keydown', (event) => {
      if (event.key === 'Escape') event.stopPropagation();
      else navigateModelChoices(event, search, list);
    });
    dialog.addEventListener('close', () => {
      mounted.remove();
      if (dialog !== mounted) return;
      dialog = null;
      if (trigger.isConnected) trigger.focus();
    }, { once: true });
    trigger.parentElement.append(dialog);
    render();
    dialog.showModal();
  }, { signal });
  signal.addEventListener('abort', () => {
    dialog?.remove();
    dialog = null;
  }, { once: true });
  window.addEventListener('sangam:model-catalog-state', update, { signal });
  return update;
}

/**
 * Render provider filter buttons.
 */
export function renderProviderFilters() {
  const container = elements.modelProviderFilters;
  if (!container) return;

  const focusedProvider = container.contains(document.activeElement) ? document.activeElement.dataset.providerFilter : undefined;
  const providerIds = [...new Set(getModels().map((m) => m.provider))];
  if (!providerIds.includes(getActiveProviderFilter())) setActiveProviderFilter('all');

  container.innerHTML = ['all', ...providerIds].map((providerId) => {
    const label = providerId === 'all' ? 'All providers' : getProviderInfo(providerId).label;
    const active = getActiveProviderFilter() === providerId;
    return `<button type="button" class="${active ? 'active' : ''}" aria-pressed="${active}" data-provider-filter="${escapeHtml(providerId)}">${escapeHtml(label)}</button>`;
  }).join('');

  container.querySelectorAll('[data-provider-filter]').forEach((button) => {
    if (button.dataset.providerFilter === focusedProvider) button.focus({ preventScroll: true });
    button.addEventListener('click', () => {
      setActiveProviderFilter(button.dataset.providerFilter);
      container.querySelectorAll('[data-provider-filter]').forEach((item) => {
        item.classList.toggle('active', item === button);
        item.setAttribute('aria-pressed', String(item === button));
      });
      renderModelList(elements.modelSearch.value);
    });
  });
}

/**
 * Select a model and update UI.
 */
let lastWarmedLocalModel = '';
let lastWarmedAt = 0;
// P51-FIX: warm a selected local model in the background so the
// first message does not pay its cold load (47 s for "hi" on the
// owner's laptop). Fire-and-forget; the backend single-flights it.
// FIX2-CHAT: shared by the pinned and workspace-tab pickers.
// FIX6-SPEED: the same model may warm again after 10 minutes —
// keep-alive is 30 minutes, so a long-idle tab used to find the
// model unloaded with no re-warm ever sent in that session.
const REWARM_AFTER_MS = 10 * 60 * 1000;
export function warmLocalModel(model) {
  // FIX6-CHAT: the latch expires — Ollama unloads after keep-alive,
  // so reselecting the same model later must warm it again.
  if (model?.provider === 'ollama' && model.name
      && (model.name !== lastWarmedLocalModel
        || Date.now() - lastWarmedAt > REWARM_AFTER_MS)) {
    lastWarmedLocalModel = model.name;
    lastWarmedAt = Date.now();
    apiFetch(`/models/ollama?warm=${encodeURIComponent(model.name)}`)
      .catch(() => { lastWarmedLocalModel = ''; lastWarmedAt = 0; });
  }
}
export function selectModel(model, opts = {}) {
  if (!model) return;
  selectionRequired = false;
  setSelectedModel(model);
  warmLocalModel(model);
  // Notify listeners (e.g. Think mode gating on reasoning capability)
  window.dispatchEvent(new CustomEvent('sangam:model-changed', { detail: { model } }));
  setModelButtonName(model.name);
  updateSelectedProvider();

  const sendBtn = document.getElementById('sendBtn');
  if (sendBtn) sendBtn.disabled = false;
  if (!opts.silent) renderModelList(elements.modelSearch.value);
}

function updateSelectedProvider() {
  const model = getSelectedModel();
  const button = elements.modelSelectorBtn;
  const dot = button?.querySelector('.status-dot');
  if (!dot) return;
  dot.hidden = !model;
  if (!model) return;
  const info = getProviderInfo(model.provider);
  button.querySelector('.provider-dot').style.setProperty('--dot-color', info.color);
  const providerEl = button.querySelector('.model-provider');
  providerEl.textContent = info.label;
  // D-POL-15 (R-24): one model label only - when the model name already
  // contains the provider label ("Mock (smoke test)"), the second label
  // adds nothing, so hide it.
  providerEl.hidden = model.name.toLowerCase().includes(info.label.toLowerCase());
  dot.className = `status-dot ${info.state}`;
  dot.title = info.statusLabel;
  dot.setAttribute('aria-label', info.statusLabel);
}

function updateProviderLabels() {
  updateSelectedProvider();
  const query = elements.modelSearch?.value.trim();
  if (query && !elements.modelList?.contains(document.activeElement)) renderModelList(query);
  for (const group of elements.modelList?.querySelectorAll('[data-model-group]') || []) {
    const info = getProviderInfo(group.dataset.modelGroup);
    group.textContent = modelGroupLabel(group.dataset.modelGroup, info);
  }
  for (const option of elements.modelList?.querySelectorAll('[data-model-provider]') || []) {
    const info = getProviderInfo(option.dataset.modelProvider);
    const model = getModels().find((m) => m.id === option.dataset.modelId);
    if (model) option.querySelector('[data-model-provider-name]').textContent = modelPlainLine(model, info);
    const dot = option.querySelector('.status-dot');
    dot.className = `status-dot ${info.state}`;
    dot.title = info.statusLabel;
    dot.setAttribute('aria-label', info.statusLabel);
  }
  for (const filter of elements.modelProviderFilters?.querySelectorAll('[data-provider-filter]') || []) {
    if (filter.dataset.providerFilter !== 'all') filter.textContent = getProviderInfo(filter.dataset.providerFilter).label;
  }
}

// FIX31-A: cap above the anchor (dvh cap: y=-40 at 1440x500).
function fitModelDropdown() {
  const d = elements.modelDropdown, host = elements.modelSelector;
  if (!d || !host?.classList.contains('open')) return;
  const composer = d.closest('.composer');
  d.style.bottom = window.innerWidth >= 641 && composer
    ? `${host.getBoundingClientRect().top
        - composer.getBoundingClientRect().top + host.offsetHeight + 8}px`
    : '';
  d.style.maxHeight = `${Math.max(160, Math.min(440,
    d.getBoundingClientRect().bottom - 14))}px`;
}

/**
 * Open model dropdown.
 */
export function openModelDropdown() {
  // FIX23-UI: one composer surface at a time — announce so chat.js
  // closes More + Sources instead of stacking under this menu.
  window.dispatchEvent(new CustomEvent('sangam:composer-surface-open',
    { detail: { surface: 'model' } }));
  // FIX6-SPEED: opening the picker is a strong "about to chat"
  // signal — re-warm the selected local model (expiry-gated in
  // warmLocalModel, single-flighted on the backend).
  warmLocalModel(getSelectedModel());
  elements.modelSelector.classList.add('open');
  fitModelDropdown();
  elements.modelSelectorBtn.setAttribute('aria-expanded', 'true');
  elements.modelSearch.value = '';
  elements.modelSearchClear?.classList.add('hidden');
  renderModelList();
  // FIX25-UI: the selected model must be visible when the menu
  // opens — measured clipped to a sliver below the fold (its group
  // sits under the Auto picks), so the check on the current model
  // was nowhere to be seen. Scroll the list lane the minimum
  // amount; never scroll the page behind the menu.
  const list = elements.modelList;
  const selected = list?.querySelector('.model-option.selected');
  if (list && selected) {
    const lane = list.getBoundingClientRect();
    const row = selected.getBoundingClientRect();
    if (row.bottom > lane.bottom) list.scrollTop += row.bottom - lane.bottom + 6;
    else if (row.top < lane.top) list.scrollTop -= lane.top - row.top + 6;
  }
  syncListFade(list);
  elements.modelSearch.focus();
  document.addEventListener('click', outsideModelDropdown, true);
}

/**
 * Close model dropdown.
 */
export function closeModelDropdown() {
  if (!elements.modelSelector) return;
  elements.modelSelector.classList.remove('open');
  elements.modelSelectorBtn.setAttribute('aria-expanded', 'false');
  document.removeEventListener('click', outsideModelDropdown, true);
}

function outsideModelDropdown(e) {
  if (!elements.modelSelector?.contains(e.target)) closeModelDropdown();
}

/**
 * Render connection pulse indicator.
 */
export function renderConnPulse() {
  const providers = getProviders();
  const online = providers.filter((p) => p.state === 'online').length;
  const local = providers.filter((p) => p.state === 'local').length;

  // Fully replace connPulse content — clears the stale "Checking providers"
  // text node from the HTML so we don't get duplicate text.
  if (elements.connPulse) {
    // OPT-7 (D-OPT7-4): with no live provider linked, the mock is still a
    // working local test model — say so instead of "No reachable providers".
    const hasLocalTestModel = getModels().some((m) => getProviderInfo(m.provider).state === 'local');
    const statusText = providerState === 'loading' ? 'Checking providers…'
      : providerState === 'unreachable' && !providers.length ? 'Not connected to Sangam'
      : providerState === 'error' && !providers.length ? 'Provider status unavailable'
      : (providerState === 'unreachable' || providerState === 'error')
        ? 'Provider status may be out of date'
      : online ? `${online} online · ${local} local`
      : local ? 'Local providers only' : hasLocalTestModel ? 'Local test model only' : 'No reachable providers';
    const dotColor = providerState === 'ready' && (online + local || hasLocalTestModel) ? 'var(--success)' : 'var(--text-tertiary)';
    elements.connPulse.innerHTML = `<span class="pulse-dot" aria-hidden="true" style="background:${dotColor}"></span> ${statusText}`;
  }
}

/**
 * Render provider status list in sidebar.
 */
export async function renderProviderStatusList() {
  const list = elements.providerStatusList;
  if (!list) return;

  const providers = getProviders();
  if (!providers.length) {
    // OPT-7 (D-OPT7-4): "No reachable providers." reads as "nothing can
    // answer" when the local test model is in fact listed and working.
    const text = providerState === 'unreachable' ? 'Could not reach Sangam.'
      : providerState === 'error' ? 'Could not check provider status.'
      : getModels().length ? 'No live providers linked. The local test model is available in the model list.'
      : 'No reachable providers.';
    list.innerHTML = `<div class="no-results">${text}</div>`;
    return;
  }

  // Phase 7: fetch circuit breaker + quota states
  let chainStates = {};
  try {
    const data = await (await apiFetch('/providers/status')).json();
    chainStates = data.providers || {};
  } catch { /* ignore */ }
  if (providers !== getProviders() || !list.isConnected) return;

  const staleNote = providerState === 'unreachable' || providerState === 'error'
    ? '<div class="no-results" role="alert">Could not refresh provider status — the list below may be out of date.</div>'
    : '';
  list.innerHTML = staleNote + providers.map((p) => {
    const cs = chainStates[p.id];
    let healthBadge = '';
    if (cs) {
      if (cs.circuit === 'open') {
        healthBadge = `<span class="provider-health provider-health-open" title="Paused after errors — cooling down before Sangam tries it again">Cooling down</span>`;
      } else if (cs.circuit === 'half_open') {
        healthBadge = `<span class="provider-health provider-health-half" title="Testing whether it works again">Checking again</span>`;
      }
      if (cs.quota && cs.quota.remaining === 0) {
        healthBadge += ` <span class="provider-health provider-health-quota" title="Hourly limit reached">Hourly limit used</span>`;
      }
    }
    return `
    <div class="provider-status-row">
      <span class="provider-dot" style="--dot-color:${PROVIDER_COLORS[p.id] || '#9AA1AC'}"></span>
      <span class="provider-label">${escapeHtml(p.label || p.id)}</span>
      <span class="provider-state ${escapeHtml(p.state || '')}">${getProviderInfo(p.id).statusLabel}</span>
      ${healthBadge}
    </div>`;
  }).join('');
}

/**
 * Initialize model selector event listeners.
 */
export function initModelSelector() {
  initElements();
  subscribeProviders(updateProviderLabels);

  // Refresh model list when Smart gateway (or another source) syncs new models
  window.addEventListener('sangam:models-changed', () => { loadProvidersAndModels(true); });

  elements.modelList?.addEventListener('scroll',
    () => syncListFade(elements.modelList), { passive: true });
  window.addEventListener('resize', fitModelDropdown);
  elements.modelSelectorBtn?.addEventListener('keydown', (e) => {
    if (!['ArrowDown', 'ArrowUp'].includes(e.key)) return;
    e.preventDefault();
    if (!elements.modelSelector.classList.contains('open')) openModelDropdown();
  });
  elements.modelSelectorBtn?.addEventListener('click', (e) => {
    e.stopPropagation();
    elements.modelSelector.classList.contains('open') ? closeModelDropdown() : openModelDropdown();
  });
  elements.modelDropdown?.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') {
      event.stopPropagation();
      closeModelDropdown();
      elements.modelSelectorBtn.focus();
      return;
    }
    navigateModelChoices(event, elements.modelSearch, elements.modelList);
  });

  elements.modelSearch?.addEventListener('input', () => {
    renderModelList(elements.modelSearch.value);
    elements.modelSearchClear?.classList.toggle('hidden', elements.modelSearch.value.trim() === '');
  });

  elements.modelSearchClear?.addEventListener('click', () => {
    elements.modelSearch.value = '';
    elements.modelSearch.focus();
    elements.modelSearchClear.classList.add('hidden');
    renderModelList('');
  });
}
