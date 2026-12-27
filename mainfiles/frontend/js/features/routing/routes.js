/**
 * Routes / Combos / Quota UI (Sangam-native, Phase 5).
 *
 * Routes: conditional model routing (e.g. "code → codemodel").
 * Combos: model chains (draft → refine).
 * Quota: usage display from analytics.
 *
 * Stored in settings (no backend table needed for Phase 5).
 */
import { getSetting, getSettingsAccount, getSettingsSaveState, setSetting } from '../../shared/settings_store.js';
import { apiFetch, plainApiMessage } from '../../shared/http.js';
import { getFeatures } from '../../shared/features.js';
import { escapeHtml, setWorkspaceDraftStatus } from '../../shared/utils.js';
import { showToast } from '../../shared/toast.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import {
  armInlineEditorBack, disarmInlineEditorBack, editorVisible,
} from '../../shared/inline_editor_back.js';
import { getModels } from '../../core/state.js';

// RM-B: plain human names everywhere in Automatic model choice —
// presets, rules, combos, aliases, quota and performance used to
// show raw slugs ("mock::smoke-test", "cost-optimized", "openai").
const PROVIDER_LABELS = {
  openai: 'OpenAI', anthropic: 'Anthropic', gemini: 'Gemini',
  groq: 'Groq', deepseek: 'DeepSeek', mistral: 'Mistral',
  openrouter: 'OpenRouter', together: 'Together AI',
  nvidia: 'NVIDIA NIM', azure: 'Azure OpenAI',
  ollama: 'Ollama · on this computer', mock: 'Mock',
  auto: 'Auto', combo: 'Combo', alias: 'Alias', gateway: 'Gateway',
};
const AUTO_LABELS = {
  auto: 'Auto', 'auto/cheap': 'Auto · Cheap',
  'auto/fast': 'Auto · Fast', 'auto/coding': 'Auto · Coding',
  'auto/thrifty': 'Auto · Thrifty (free/local only)',
};

function humanProviderName(providerId) {
  return PROVIDER_LABELS[providerId] || providerId || 'Unknown provider';
}

function humanModelName(modelId, candidates) {
  const id = String(modelId || '');
  if (!id) return 'No model';
  if (AUTO_LABELS[id]) return AUTO_LABELS[id];
  if (id.startsWith('combo:')) return `Combo: ${id.slice(6)}`;
  const pool = candidates || getModels();
  const model = pool.find((m) => m?.id === id);
  if (model?.name) {
    const provider = humanProviderName(model.provider);
    return model.name.toLowerCase().includes(provider.split(' ·')[0].toLowerCase())
      ? model.name : `${model.name} (${provider})`;
  }
  if (id.includes('::')) {
    const [provider, ...rest] = id.split('::');
    const pretty = rest.join('::').replace(/[-_]+/g, ' ').trim();
    return `${pretty || id} (${humanProviderName(provider)}, not connected now)`;
  }
  return id;
}

function strategyLabel(strategy) {
  const found = COMBO_STRATEGIES.find(([value]) => value === strategy);
  return found ? found[1] : (strategy || 'Priority — steps in written order');
}

// P27-UI20: mark + focus the blamed field (toast/status words stay);
// typing or picking clears it. Copied per lazy module, as rounds 17-19.
function markInvalid(field) {
  if (!field) return;
  field.setAttribute('aria-invalid', 'true');
  const clear = () => field.removeAttribute('aria-invalid');
  field.addEventListener('input', clear, { once: true });
  field.addEventListener('change', clear, { once: true });
  field.focus();
}


let pendingRoutingAccount;
document.addEventListener('sangam:settings-changed', ({ detail }) => {
  if (detail?.key === 'routingRules' || detail?.key === '*') pendingRoutingAccount = getSettingsAccount()?.signal;
});
document.addEventListener('sangam:settings-save-state', () => {
  if (['idle', 'saved'].includes(getSettingsSaveState())) pendingRoutingAccount = undefined;
});

export function getRoutes() {
  try {
    const stored = getSetting('routingRules');
    const rules = typeof stored === 'string' ? JSON.parse(stored || '[]') : stored;
    return Array.isArray(rules) ? rules.filter((rule) =>
      typeof rule?.keywords === 'string' && typeof rule.model_id === 'string' && rule.model_id.trim()) : [];
  } catch { return []; }
}

export function setRoutes(rules) {
  setSetting('routingRules', JSON.stringify(rules));
}

export const COMBO_STRATEGIES = [
  ['priority', 'Priority — steps in written order'],
  ['auto', 'Auto — balanced cost/speed/quota'],
  ['cost-optimized', 'Cheapest first'],
  ['headroom', 'Most quota remaining first'],
  ['quota-weighted', 'Highest quota fraction first'],
  ['reset-aware', 'Quota resetting soonest first'],
  ['fill-first', 'Fill soonest-resetting window first'],
  ['least-used', 'Least used first'],
  ['round-robin', 'Round-robin'],
  ['weighted', 'Weighted random (quota + cost)'],
  ['p2c', 'Power of two choices'],
  ['random', 'Random'],
  ['context-optimized', 'Best context fit first'],
  ['lkgp', 'Last known good first'],
];

export function getAliases() {
  try {
    const aliases = JSON.parse(getSetting('modelAliases') || '{}');
    if (!aliases || typeof aliases !== 'object' || Array.isArray(aliases)) return {};
    return Object.fromEntries(Object.entries(aliases)
      .filter(([name, target]) => typeof name === 'string' && typeof target === 'string' && target.trim()));
  } catch { return {}; }
}

export function getCombos() {
  try {
    const combos = JSON.parse(getSetting('modelCombos') || '[]');
    return Array.isArray(combos) ? combos.filter((combo) =>
      typeof combo?.name === 'string' && Array.isArray(combo.steps) &&
      combo.steps.every((step) => typeof step === 'string')) : [];
  } catch { return []; }
}

/** Evaluate routing rules against a message. Returns model_id or null.
 * Phase 7: evaluates on the backend so every client and automation uses it.
 * Falls back to local evaluation if the backend is unreachable.
 */
export async function evaluateRoutes(message) {
  const owner = getSettingsAccount()?.signal;
  const submittedRules = getSetting('routingRules');
  const editedHere = () => owner && owner === pendingRoutingAccount;
  if (editedHere()) return evaluateRoutesLocal(message);
  try {
    const res = await (await apiFetch('/routing/evaluate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message }),
      signal: owner,
    })).json();
    if (owner?.aborted || owner !== getSettingsAccount()?.signal) return null;
    if (editedHere() || submittedRules !== getSetting('routingRules')) return evaluateRoutesLocal(message);
    if (res && res.matched) return res.model_id;
    return null;
  } catch {
    return owner?.aborted || owner !== getSettingsAccount()?.signal ? null : evaluateRoutesLocal(message);
  }
}

/** Local fallback for routing evaluation (same logic as backend). */
export function evaluateRoutesLocal(message) {
  const rules = getRoutes();
  const lower = message.toLowerCase();
  for (const r of rules) {
    if (!ruleEnabled(r)) continue;
    const keywords = (r.keywords || '').toLowerCase().split(',').map((k) => k.trim()).filter(Boolean);
    if (keywords.some((k) => lower.includes(k))) {
      return r.model_id;
    }
  }
  return null;
}

function ruleEnabled(rule) {
  return rule.enabled === undefined || Boolean(rule.enabled);
}

export async function renderRoutesTab(bodyEl) {
  bodyEl.innerHTML = `
    <div class="routes-view">
      <!-- P51B85-C: no second heading — the section title above is
           "Automatic model choice" — the old rules/combos heading
           was the same section under its old name. -->

      <section class="routes-section">
        <h4>Routing rules <button class="btn-secondary btn-sm" id="routeAdd">+ Add rule</button></h4>
        <p class="settings-hint">The first enabled rule that matches any keyword selects the model for the message.</p>
        <div id="routeList" role="list" aria-label="Routing rules in priority order"></div>
        <p class="settings-hint" role="status" data-route-list-status></p>
      </section>

      <section class="routes-section">
        <h4>Combos</h4>
        <p class="settings-hint">Save a named list of models with a routing strategy. A combo is selectable as a model in the picker; the strategy decides which step answers first and the rest are fallbacks. When a reply fails with a rate limit or server error, Sangam automatically tries the next step.</p>
        <div id="comboList"></div>
        <button class="btn-secondary btn-sm" id="comboAdd">+ Add combo</button>
      </section>

      <section class="routes-section">
        <h4>Model aliases</h4>
        <p class="settings-hint">Give a model, an Auto variant, or a combo a short name (for example <code>fast</code> → Auto · Fast). Aliases appear in the model picker.</p>
        <div id="aliasList"></div>
        <button class="btn-secondary btn-sm" id="aliasAdd">+ Add alias</button>
      </section>

      <section class="routes-section">
        <h4>Provider quota</h4>
        <p class="settings-hint">Quota exactly as each provider reports it — from rate-limit response headers, or its key address where one exists. Unknown means the provider has not reported quota yet; Sangam never estimates it.</p>
        <div id="quotaTelemetry"><p class="settings-hint">Loading…</p></div>
        <button class="btn-secondary btn-sm" id="quotaRefresh" type="button">Refresh quota</button>
      </section>

      <section class="routes-section">
        <h4>Context efficiency</h4>
        <p class="settings-hint">These save time and cost on long conversations: long tool output is shrunk in a way Sangam can undo exactly (the original is kept), an identical question can reuse its earlier reply, a conversation stays with one model where that helps, and a short summary is handed over if the model changes. The first two are off until you turn them on.</p>
        <div id="efficiencyToggles"></div>
        <label>How long a reused reply stays fresh (minutes)
          <input type="number" id="efficiencyCacheTtl" min="1" max="10080" step="1"
            class="provider-key-input" aria-label="How long a reused reply stays fresh, in minutes">
        </label>
        <div id="efficiencyStats"><p class="settings-hint">Loading…</p></div>
        <button class="btn-secondary btn-sm" id="efficiencyCacheClear" type="button">Clear response cache</button>
      </section>

      <section class="routes-section">
        <h4>Model presets</h4>
        <p class="settings-hint">The best connected model for each task, picked by what it can do, recorded reply speed, and estimated cost. If no connected model can do everything a task needs, Sangam says so instead of calling the closest one a recommendation.</p>
        <div id="routePresets"><p class="settings-hint">Loading…</p></div>
      </section>

      <section class="routes-section">
        <h4>Model performance</h4>
        <p class="settings-hint">Recorded reply speed (latency) and cost from your own completed Chat requests — no live probing.</p>
        <div id="routePerformance"><p class="settings-hint">Loading…</p></div>
        <label>Per-run cost cap (USD, 0 = no limit)
          <input type="number" id="routeCostCap" min="0" max="100" step="0.01" class="provider-key-input" aria-label="Per-run cost cap in USD">
        </label>
        <p class="settings-hint">The cap excludes models whose estimated run cost exceeds it from preset selection.</p>
      </section>

      <!-- FIX34-C: no Evaluation-tasks link card here — the Model
           score checks section is on this same Settings page, so the
           card duplicated its heading and pointed at itself. -->

      <section class="routes-section">
        <h4>Usage summary</h4>
        <div id="quotaView"><p class="settings-hint">Loading…</p></div>
        <button class="btn-secondary btn-sm" id="quotaOpen" type="button">Open full usage in Settings → Usage</button>
      </section>
    </div>`;

  renderRouteList(bodyEl);
  renderComboList(bodyEl);
  renderAliasList(bodyEl);
  loadQuotaTelemetry(bodyEl);
  renderEfficiency(bodyEl);
  loadQuota(bodyEl);
  loadPresets(bodyEl);
  loadPerformance(bodyEl);

  bodyEl.querySelector('#routeAdd')?.addEventListener('click', () => showRouteForm(bodyEl));
  bodyEl.querySelector('#comboAdd')?.addEventListener('click', () => showComboForm(bodyEl));
  bodyEl.querySelector('#aliasAdd')?.addEventListener('click', () => showAliasForm(bodyEl));
  bodyEl.querySelector('#quotaRefresh')?.addEventListener('click', async (event) => {
    event.target.disabled = true;
    try {
      await apiFetch('/routing/quota/refresh', { method: 'POST' });
      await loadQuotaTelemetry(bodyEl);
    } catch { showToast({ type: 'info', message: 'Could not refresh quota.' }); }
    event.target.disabled = false;
  });
  // UI-simplify: Quota was a second, smaller copy of Settings → Usage.
  // The numbers stay here on the card; the full view lives in Settings.
  bodyEl.querySelector('#quotaOpen')?.addEventListener('click', () => {
    import('../tabs/tabs.js').then((m) => m.showToolSection('settings', 'usage')).catch(() => {});
  });
}

function renderRouteList(bodyEl) {
  const list = bodyEl.querySelector('#routeList');
  const rules = getRoutes();
  const snapshot = JSON.stringify(rules);
  const status = bodyEl.querySelector('[data-route-list-status]');
  const iconAction = (action, label, icon, disabled = false) => `<button class="icon-btn" type="button"
    data-route-action="${action}" title="${label}" aria-label="${label}"${disabled ? ' disabled' : ''}>
    <i class="fa-solid ${icon}" aria-hidden="true"></i></button>`;
  list.innerHTML = rules.length ? rules.map((r, i) => `
    <div class="route-row" data-route-index="${i}" role="listitem">
      <span class="route-kw">${escapeHtml(r.keywords)}</span>
      <i class="fa-solid fa-arrow-right" aria-hidden="true"></i>
      <span class="route-model">${escapeHtml(humanModelName(r.model_id))}</span>
      <label class="switch"><input type="checkbox" data-i="${i}" aria-label="Rule for ${escapeHtml(r.keywords)} on"${ruleEnabled(r) ? ' checked' : ''}>
        <span class="switch-track"><span class="switch-thumb"></span></span></label>
      ${iconAction('edit', 'Edit rule', 'fa-pen')}
      ${iconAction('earlier', 'Move rule earlier', 'fa-arrow-up', i === 0)}
      ${iconAction('later', 'Move rule later', 'fa-arrow-down', i === rules.length - 1)}
      ${iconAction('delete', `Delete rule for ${escapeHtml(r.keywords)}`, 'fa-trash')}
    </div>`).join('')
    : '<p class="settings-hint" role="listitem">No routing rules yet.</p>';
  const currentRules = () => {
    const latest = getRoutes();
    if (JSON.stringify(latest) === snapshot) return latest;
    renderRouteList(bodyEl);
    status.textContent = 'Routing rules changed. Review the refreshed list.';
    return null;
  };
  const focusRule = (index, action) => {
    const row = list.querySelector(`[data-route-index="${index}"]`);
    const next = row?.querySelector(`[data-route-action="${action}"]:not([disabled])`)
      || row?.querySelector('[data-route-action="edit"]') || bodyEl.querySelector('#routeAdd');
    next.focus();
  };
  list.onclick = async (event) => {
    const button = event.target.closest('[data-route-action]');
    if (!button || button.disabled) return;
    const latest = currentRules();
    if (!latest) { bodyEl.querySelector('#routeAdd').focus(); return; }
    const index = Number(button.closest('[data-route-index]').dataset.routeIndex);
    const rule = latest[index];
    const action = button.dataset.routeAction;
    if (action === 'edit') {
      showRouteForm(bodyEl, { rule, index, snapshot });
      return;
    }
    if (action === 'delete') {
      // RZ-C: rule delete was the last instant delete here
      // (combo/alias ask since RY-G) — ask first, naming the
      // rule; Cancel keeps it, and a change while deciding
      // deletes nothing.
      const approved = await showConfirmDialog({
        title: `Delete routing rule “${rule.keywords}”?`,
        message: `Messages with “${rule.keywords}” will no longer `
          + `go to ${humanModelName(rule.model_id)}. `
          + 'The model itself stays.',
        confirmLabel: 'Delete rule',
      });
      if (!approved) return;
      const fresh = currentRules();
      if (!fresh) {
        showToast({ type: 'info', title: 'That rule changed',
          message: 'Nothing was deleted. Review the refreshed list.' });
        bodyEl.querySelector('#routeAdd').focus();
        return;
      }
      fresh.splice(index, 1);
      setRoutes(fresh);
      renderRouteList(bodyEl);
      status.textContent = 'Routing rule removed.';
      focusRule(Math.min(index, fresh.length - 1), 'edit');
      return;
    }
    latest.splice(index, 1);
    const next = index + (action === 'earlier' ? -1 : 1);
    latest.splice(next, 0, rule);
    setRoutes(latest);
    renderRouteList(bodyEl);
    status.textContent = `Moved ${rule.keywords} to position ${next + 1} of ${latest.length}.`;
    focusRule(next, action);
  };
  list.onchange = (event) => {
    const input = event.target;
    const latest = currentRules();
    if (!latest) { bodyEl.querySelector('#routeAdd').focus(); return; }
    latest[Number(input.dataset.i)].enabled = input.checked;
    setRoutes(latest);
    renderRouteList(bodyEl);
    list.querySelector(`[data-i="${input.dataset.i}"]`)?.focus();
  };
}

function loadFormModels(form) {
  const status = form.querySelector('[data-model-status]');
  const retry = form.querySelector('[data-model-retry]');
  const controls = form.querySelector('[data-requires-models]');
  let options = '';
  const fill = (select) => {
    const preceding = select.value;
    select.innerHTML = options;
    if (preceding && ![...select.options].some((option) => option.value === preceding)) {
      select.append(new Option(`${humanModelName(preceding)} (saved, unavailable)`, preceding));
    }
    select.value = preceding;
    select.disabled = !options && !preceding;
  };
  async function load() {
    retry.hidden = true;
    status.textContent = 'Loading connected models…';
    try {
      const data = await (await apiFetch('/models')).json();
      if (!form.isConnected) return;
      const models = Array.isArray(data) ? data : data?.models;
      if (!Array.isArray(models)) throw new Error('Invalid model catalog');
      const choices = models.filter((model) => typeof model?.id === 'string' && model.id);
      if (!choices.length) {
        status.textContent = 'No models are connected yet. Add a provider key in Keys, or start Ollama in Local models, then reload models.';
        retry.hidden = false;
        return;
      }
      options = '<option value="">Choose a model…</option>' + choices.map((model) => {
        const name = model.name || model.id;
        const label = model.provider ? `${name} (${humanProviderName(model.provider)})` : name;
        return `<option value="${escapeHtml(model.id)}">${escapeHtml(label)}</option>`;
      }).join('');
      form.querySelectorAll('select:not([data-combo-strategy])').forEach(fill);
      controls.disabled = false;
      status.textContent = '';
    } catch {
      if (!form.isConnected) return;
      status.textContent = 'Could not load models.';
      retry.hidden = false;
    }
  }
  retry.addEventListener('click', load);
  load();
  return fill;
}

/* RY-E: phone Back is these forms' Cancel, and Cancel itself no
   longer throws typed words away silently (measured 390px: Back
   hid the dirty routing/combo form unseen with no question, and
   dirty Cancel removed it with no question). A form navigated
   away from lets Back continue; a save in flight refuses; keeping
   editing keeps the words and re-arms Back; focus returns to the
   Add button. Save still closes at once via close(). */
function protectFormDraft(form, addButton, hasChanges = () =>
  [...form.querySelectorAll('input, select')].some((control) => control.value.trim())) {
  const update = () => setWorkspaceDraftStatus(form, hasChanges());
  form.addEventListener('input', update);
  form.addEventListener('change', update);
  const words = () => JSON.stringify(
    [...form.querySelectorAll('input, select')].map((c) => c.value));
  const close = () => {
    disarmInlineEditorBack(form);
    setWorkspaceDraftStatus(form, false);
    form.remove();
    addButton.focus();
  };
  const arm = () => armInlineEditorBack(form, {
    visible: () => editorVisible(form), close: cancel });
  async function cancel(closer) {
    if (form.querySelector('[type="submit"]')?.disabled) {
      if (closer) arm();
      return;
    }
    if (hasChanges()) {
      const snapshot = words();
      const approved = await showConfirmDialog({
        title: 'Discard your unsaved words?',
        message: 'What you typed in this form has not been saved '
          + 'and will be permanently removed.',
        confirmLabel: 'Discard changes', cancelLabel: 'Keep editing',
      });
      if (!approved || words() !== snapshot) {
        if (approved) {
          showToast({ type: 'info', title: 'Your newer words were kept',
            message: 'The form changed while you were deciding, so nothing was discarded.' });
        }
        if (closer && form.isConnected) arm();
        return;
      }
    }
    close();
  }
  arm();
  return { close, cancel };
}

const modelLoadStatus = `<span class="settings-hint" role="status" data-model-status></span>
    <button class="btn-secondary btn-sm" type="button" data-model-retry hidden>Reload models</button>`;

function showRouteForm(bodyEl, selection) {
  const existing = bodyEl.querySelector('[data-route-form]');
  if (existing) { existing.querySelector('input, select')?.focus(); return; }
  const list = bodyEl.querySelector('#routeList');
  const form = document.createElement('form');
  form.className = 'route-row';
  form.dataset.routeForm = '';
  form.innerHTML = `
    <input class="provider-key-input" data-route-kw placeholder="Keywords * (comma-separated)" aria-label="Keywords (needed)" required>
    <select class="provider-key-input" data-route-model aria-label="Model (needed)" required disabled></select>
    <fieldset data-requires-models disabled><button class="btn-primary btn-sm" type="submit" aria-label="Save routing rule">Save</button></fieldset>
    <button class="btn-secondary btn-sm" type="button" data-route-cancel aria-label="Cancel routing rule">Cancel</button>
    ${modelLoadStatus}
    <p class="settings-hint" role="alert" data-route-error hidden></p>`;
  list.before(form);
  const kwInput = form.querySelector('[data-route-kw]');
  const modelInput = form.querySelector('[data-route-model]');
  const original = selection?.rule;
  if (original) {
    kwInput.value = original.keywords;
    modelInput.append(new Option(`${humanModelName(original.model_id)} (saved)`, original.model_id));
    modelInput.disabled = false;
    form.querySelector('[data-requires-models]').disabled = false;
  }
  const { close, cancel } = protectFormDraft(form, bodyEl.querySelector('#routeAdd'), () =>
    kwInput.value.trim() !== (original?.keywords.trim() || '') || modelInput.value !== (original?.model_id || ''));
  loadFormModels(form);
  kwInput.focus();
  form.querySelector('[data-route-cancel]').addEventListener('click', () => void cancel(null));
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const keywords = kwInput.value.split(',').map((value) => value.trim()).filter(Boolean).join(', ');
    const model_id = modelInput.value.trim();
    if (!keywords) { showToast({ type: 'info', message: 'Enter at least one keyword.' }); markInvalid(kwInput); return; }
    if (!model_id) { showToast({ type: 'info', message: 'Choose a model.' }); markInvalid(modelInput); return; }
    const rules = getRoutes();
    if (selection) {
      const target = JSON.stringify(original);
      const matches = rules.map((rule, index) => ({ rule, index }))
        .filter(({ rule }) => JSON.stringify(rule) === target);
      const index = JSON.stringify(rules) === selection.snapshot ? selection.index
        : matches.length === 1 ? matches[0].index : -1;
      if (index < 0) {
        const error = form.querySelector('[data-route-error]');
        error.hidden = false;
        error.textContent = 'This rule changed before your edit was saved. Your draft is still in the form.';
        renderRouteList(bodyEl);
        return;
      }
      rules[index] = { ...rules[index], keywords, model_id };
    } else {
      rules.push({ keywords, model_id, enabled: true });
    }
    setRoutes(rules);
    close();
    renderRouteList(bodyEl);
    showToast({ type: 'success', title: original ? 'Routing rule updated' : 'Route added' });
  });
}

function renderComboList(bodyEl) {
  const list = bodyEl.querySelector('#comboList');
  const combos = getCombos();
  list.innerHTML = combos.length ? combos.map((c, i) => `
    <div class="route-row">
      <span><strong>${escapeHtml(c.name)}</strong> (${escapeHtml(strategyLabel(c.strategy))}): ${escapeHtml(c.steps.map((step) => humanModelName(step)).join(' → '))}</span>
      <button class="icon-btn" data-del="${i}" aria-label="Delete combo ${escapeHtml(c.name)}"><i class="fa-solid fa-trash" aria-hidden="true"></i></button>
    </div>`).join('')
    : '<p class="settings-hint">No combos yet. Example: "Fast draft" = a small fast model first, then a stronger model if it fails.</p>';
  list.querySelectorAll('[data-del]').forEach((b) => b.addEventListener('click', async () => {
    // RY-G: delete asks first, naming the combo (it deleted
    // instantly with no confirm or undo).
    const combo = getCombos()[Number(b.dataset.del)];
    if (!combo) { renderComboList(bodyEl); return; }
    const approved = await showConfirmDialog({
      title: `Delete combo “${combo.name}”?`,
      message: 'This removes the combo from your model choices. '
        + 'The models themselves stay.',
      confirmLabel: 'Delete combo',
    });
    if (!approved) return;
    const combos = getCombos();
    const index = combos.findIndex(
      (c) => JSON.stringify(c) === JSON.stringify(combo));
    if (index < 0) {
      renderComboList(bodyEl);
      showToast({ type: 'info', title: 'That combo changed',
        message: 'Nothing was deleted. Review the refreshed list.' });
      return;
    }
    combos.splice(index, 1);
    setSetting('modelCombos', JSON.stringify(combos));
    renderComboList(bodyEl);
    // Deleting dropped keyboard focus to the page top.
    (list.querySelector('[data-del]') || bodyEl.querySelector('#comboAdd'))?.focus();
  }));
}

function showComboForm(bodyEl) {
  const existing = bodyEl.querySelector('[data-combo-form]');
  if (existing) { existing.querySelector('input')?.focus(); return; }
  const list = bodyEl.querySelector('#comboList');
  const form = document.createElement('form');
  form.className = 'route-row';
  form.dataset.comboForm = '';
  form.innerHTML = `
    <input class="provider-key-input" data-combo-name placeholder="Combo name *" aria-label="Combo name (needed)" required>
    <select class="provider-key-input" data-combo-strategy aria-label="Combo routing strategy">
      ${COMBO_STRATEGIES.map(([value, label]) => `<option value="${value}">${label}</option>`).join('')}
    </select>
    <div data-combo-steps>
      <select class="provider-key-input" data-combo-step aria-label="Model step 1 (needed)" required disabled></select>
    </div>
    <fieldset data-requires-models disabled>
      <button class="btn-secondary btn-sm" type="button" data-combo-add-step>Add step</button>
      <button class="btn-primary btn-sm" type="submit" aria-label="Save model combo">Save</button>
    </fieldset>
    <button class="btn-secondary btn-sm" type="button" data-combo-cancel aria-label="Cancel model combo">Cancel</button>
    ${modelLoadStatus}`;
  list.before(form);
  const nameInput = form.querySelector('[data-combo-name]');
  const { close, cancel } = protectFormDraft(form, bodyEl.querySelector('#comboAdd'), () =>
    Boolean(nameInput.value.trim()
      || form.querySelector('[data-combo-strategy]').value !== 'priority'
      || [...form.querySelectorAll('[data-combo-step]')].some((el) => el.value)));
  const fill = loadFormModels(form);
  nameInput.focus();
  form.querySelector('[data-combo-add-step]').addEventListener('click', () => {
    const steps = form.querySelector('[data-combo-steps]');
    const step = document.createElement('select');
    step.className = 'provider-key-input';
    step.dataset.comboStep = '';
    // Count step selects, not children: the required-field
    // marker span sits inside the container too (PR #25 smoke).
    step.setAttribute('aria-label',
      `Model step ${steps.querySelectorAll('[data-combo-step]').length + 1}`);
    fill(step);
    steps.appendChild(step);
    step.focus();
  });
  form.querySelector('[data-combo-cancel]').addEventListener('click', () => void cancel(null));
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const name = nameInput.value.trim();
    const steps = [...form.querySelectorAll('[data-combo-step]')].map((el) => el.value.trim()).filter(Boolean);
    if (!name) { showToast({ type: 'info', message: 'Enter a combo name.' }); markInvalid(nameInput); return; }
    if (!steps.length) {
      showToast({ type: 'info', message: 'Choose at least one model step.' });
      markInvalid(form.querySelector('[data-combo-step]'));
      return;
    }
    const combos = getCombos();
    combos.push({ name, steps, strategy: form.querySelector('[data-combo-strategy]').value });
    setSetting('modelCombos', JSON.stringify(combos));
    close();
    renderComboList(bodyEl);
    showToast({ type: 'success', title: 'Combo added' });
  });
}

/** Per-run cost cap for routing selection (SG-0715, D-EVAL-6), USD. 0 = no limit. */
export function getRoutingCostCap() {
  const raw = Number(getSetting('routingCostCapUsd'));
  return Number.isFinite(raw) && raw > 0 ? raw : 0;
}

export function setRoutingCostCap(value) {
  setSetting('routingCostCapUsd', value);
}

function renderAliasList(bodyEl) {
  const list = bodyEl.querySelector('#aliasList');
  if (!list) return;
  const aliases = getAliases();
  const names = Object.keys(aliases).sort();
  list.innerHTML = names.length ? names.map((name) => `
    <div class="route-row">
      <span><strong>${escapeHtml(name)}</strong> → ${escapeHtml(humanModelName(aliases[name]))}</span>
      <button class="icon-btn" data-alias-del="${escapeHtml(name)}" aria-label="Delete alias ${escapeHtml(name)}"><i class="fa-solid fa-trash" aria-hidden="true"></i></button>
    </div>`).join('')
    : '<p class="settings-hint">No aliases yet. Example: "fast" → Auto · Fast.</p>';
  list.querySelectorAll('[data-alias-del]').forEach((b) => b.addEventListener('click', async () => {
    // RY-G: delete asks first, naming the alias.
    const name = b.dataset.aliasDel;
    const target = getAliases()[name];
    if (target === undefined) { renderAliasList(bodyEl); return; }
    const approved = await showConfirmDialog({
      title: `Delete alias “${name}”?`,
      message: `This removes the short name “${name}” `
        + `(${humanModelName(target)}) from your model choices.`,
      confirmLabel: 'Delete alias',
    });
    if (!approved) return;
    const aliases = getAliases();
    if (aliases[name] !== target) {
      renderAliasList(bodyEl);
      showToast({ type: 'info', title: 'That alias changed',
        message: 'Nothing was deleted. Review the refreshed list.' });
      return;
    }
    delete aliases[name];
    setSetting('modelAliases', JSON.stringify(aliases));
    renderAliasList(bodyEl);
    (list.querySelector('[data-alias-del]') || bodyEl.querySelector('#aliasAdd'))?.focus();
  }));
}

function showAliasForm(bodyEl) {
  const existing = bodyEl.querySelector('[data-alias-form]');
  if (existing) { existing.querySelector('input')?.focus(); return; }
  const list = bodyEl.querySelector('#aliasList');
  const form = document.createElement('form');
  form.className = 'route-row';
  form.dataset.aliasForm = '';
  form.innerHTML = `
    <input class="provider-key-input" data-alias-name placeholder="Alias * (e.g. fast)" aria-label="Alias name (needed)" required pattern="[a-z0-9][a-z0-9._-]{0,63}">
    <select class="provider-key-input" data-alias-target aria-label="Alias target model (needed)" required disabled></select>
    <fieldset data-requires-models disabled><button class="btn-primary btn-sm" type="submit" aria-label="Save model alias">Save</button></fieldset>
    <button class="btn-secondary btn-sm" type="button" data-alias-cancel aria-label="Cancel model alias">Cancel</button>
    ${modelLoadStatus}`;
  list.before(form);
  const nameInput = form.querySelector('[data-alias-name]');
  const { close, cancel } = protectFormDraft(form, bodyEl.querySelector('#aliasAdd'), () =>
    Boolean(nameInput.value.trim()
      || form.querySelector('[data-alias-target]').value));
  loadFormModels(form);
  nameInput.focus();
  form.querySelector('[data-alias-cancel]').addEventListener('click', () => void cancel(null));
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const name = nameInput.value.trim().toLowerCase();
    const target = form.querySelector('[data-alias-target]').value.trim();
    if (!/^[a-z0-9][a-z0-9._-]{0,63}$/.test(name) || name.startsWith('auto')) {
      showToast({ type: 'info', message: 'Alias names are lowercase letters, digits, dots, dashes or underscores, and cannot start with "auto".' });
      markInvalid(nameInput);
      return;
    }
    const targetInput = form.querySelector('[data-alias-target]');
    if (!target) { showToast({ type: 'info', message: 'Choose a target model.' }); markInvalid(targetInput); return; }
    const aliases = getAliases();
    aliases[name] = target;
    setSetting('modelAliases', JSON.stringify(aliases));
    close();
    renderAliasList(bodyEl);
    showToast({ type: 'success', title: 'Alias added' });
  });
}

async function loadQuotaTelemetry(bodyEl) {
  const view = bodyEl.querySelector('#quotaTelemetry');
  if (!view) return;
  try {
    const data = await (await apiFetch('/routing/quota')).json();
    if (!view.isConnected) return;
    const rows = data.providers || [];
    if (!rows.length) {
      view.innerHTML = '<p class="settings-hint">No providers linked yet.</p>';
      return;
    }
    view.innerHTML = rows.map((row) => {
      if (!row.known) {
        return `<p><strong>${escapeHtml(humanProviderName(row.provider_id))}</strong>: quota unknown — this provider has not reported it yet.</p>`;
      }
      const parts = [];
      for (const bucketName of ['requests', 'tokens', 'credits']) {
        const bucket = row[bucketName];
        if (!bucket) continue;
        const remaining = bucket.remaining == null ? 'remaining unknown'
          : `${Number(bucket.remaining).toLocaleString()} remaining`;
        const limit = bucket.limit == null ? '' : ` of ${Number(bucket.limit).toLocaleString()}`;
        const fraction = bucket.remaining_fraction == null ? ''
          : ` (${Math.round(bucket.remaining_fraction * 100)}%)`;
        const reset = bucket.reset_in_seconds == null ? ''
          : `, resets in ${Math.max(1, Math.round(bucket.reset_in_seconds / 60))} min`;
        parts.push(`${bucketName}: ${remaining}${limit}${fraction}${reset}`);
      }
      const stale = row.stale ? ' (stale — window has reset since; routing treats headroom as unknown)' : '';
      return `<p><strong>${escapeHtml(humanProviderName(row.provider_id))}</strong>: ${escapeHtml(parts.join('; ') || 'reported without remaining numbers')}${escapeHtml(stale)}</p>`;
    }).join('');
  } catch {
    if (view.isConnected) view.textContent = 'Could not load provider quota.';
  }
}

async function loadPresets(bodyEl) {
  const view = bodyEl.querySelector('#routePresets');
  const cap = getRoutingCostCap();
  try {
    const presets = await (await apiFetch('/routing/presets')).json();
    const models = await (await apiFetch('/models')).json();
    const candidates = (Array.isArray(models) ? models : models?.models || [])
      .filter((m) => typeof m?.id === 'string');
    const rows = [];
    for (const preset of presets.presets || []) {
      try {
        const decision = await (await apiFetch('/routing/select', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ task: preset.task, candidates, max_cost_usd: cap }),
        })).json();
        rows.push({ preset, decision });
      } catch {
        rows.push({ preset, decision: null });
      }
    }
    if (!view.isConnected) return;
    view.innerHTML = rows.length ? rows.map(({ preset, decision }) => {
      if (!decision) return `<p class="settings-hint">${escapeHtml(preset.label)}: could not load a recommendation.</p>`;
      if (decision.refused) return `<p><strong>${escapeHtml(preset.label)}</strong>: ${cap > 0 ? `no model fits the $${cap.toFixed(2)} per-run cost cap` : 'no model available'}.</p>`;
      const cost = decision.estimated_cost_usd == null ? 'cost unknown' : `est. $${Number(decision.estimated_cost_usd).toFixed(4)} per run`;
      const latency = decision.avg_duration_ms == null ? 'no recorded runs' : `about ${Math.round(decision.avg_duration_ms)} ms a reply`;
      // RR-A: a model matching none of the needs was still shown
      // as the recommendation ("Vision: X — matches 0 of 1"), and
      // Learning read "matches 0 of 0". Say plainly when no
      // connected model can do the task, and name what is missing.
      const needWords = {
        tools: 'use tools', reasoning: 'reason step by step',
        citations: 'cite sources', documents: 'read documents',
        structured_output: 'follow a set format',
        chat_image_input: 'see pictures', chat_audio_input: 'hear sound',
      };
      const label = preset.task === 'multimodal' ? 'Pictures and sound'
        : preset.task === 'vision' ? 'Seeing pictures' : preset.label;
      const needs = Array.isArray(preset.needs) ? preset.needs : [];
      const chosen = candidates.find((m) => m.id === decision.model_id);
      const caps = chosen?.capabilities || {};
      const missing = needs.filter((need) => !caps[need])
        .map((need) => needWords[need] || 'do everything this task needs');
      const name = escapeHtml(humanModelName(decision.model_id, candidates));
      if (!needs.length) {
        return `<p><strong>${escapeHtml(label)}</strong>: ${name} — picked for long study material, ${escapeHtml(cost)}, ${escapeHtml(latency)}.</p>`;
      }
      if (missing.length) {
        return `<p><strong>${escapeHtml(label)}</strong>: no connected model can ${escapeHtml(missing.join(' and '))} yet. Closest is ${name}, ${escapeHtml(cost)}, ${escapeHtml(latency)}.</p>`;
      }
      return `<p><strong>${escapeHtml(label)}</strong>: ${name} — can do everything this task needs, ${escapeHtml(cost)}, ${escapeHtml(latency)}.</p>`;
    }).join('') : '<p class="settings-hint">No presets available.</p>';
  } catch {
    if (view.isConnected) view.textContent = 'Could not load presets.';
  }
}

async function loadPerformance(bodyEl) {
  const view = bodyEl.querySelector('#routePerformance');
  const capInput = bodyEl.querySelector('#routeCostCap');
  capInput.value = getRoutingCostCap() || '';
  capInput.addEventListener('change', () => {
    const value = Number(capInput.value);
    setRoutingCostCap(Number.isFinite(value) && value > 0 ? value : 0);
    loadPresets(bodyEl);
  });
  try {
    const data = await (await apiFetch('/routing/performance')).json();
    if (!view.isConnected) return;
    const rows = data.models || [];
    view.innerHTML = rows.length ? `<table class="cmp-lb" aria-label="Model performance">
      <thead><tr><th scope="col">Model</th><th scope="col">Runs</th><th scope="col">Avg reply</th><th scope="col">Avg cost</th></tr></thead>
      <tbody>${rows.map((r) => `<tr><th scope="row">${escapeHtml(humanModelName(r.model))}</th><td>${r.runs}</td>
      <td>${r.avg_duration_ms == null ? '—' : `${r.avg_duration_ms} ms`}</td>
      <td>${r.avg_cost_usd == null ? '—' : `$${Number(r.avg_cost_usd).toFixed(4)}`}</td></tr>`).join('')}</tbody></table>`
      : '<p class="settings-hint">No recorded Chat runs yet — run a chat reply first.</p>';
  } catch {
    if (view.isConnected) view.textContent = 'Could not load performance.';
  }
}

/**
 * REF-5 (D-REF-5-A4): evaluation tasks as their own Settings section
 * (Settings → Providers & routing → Evaluation tasks). The same markup
 * and wiring the Routes tab used to host; the Routes tab keeps a link.
 */
export function renderEvalTasksSection(container) {
  const wrap = document.createElement('div');
  wrap.className = 'sp-custom-section';
  wrap.innerHTML = `
    <h3 class="sp-section-title"><i class="fa-solid fa-clipboard-check" aria-hidden="true"></i> Model score checks</h3>
    <div class="sp-section-body">
      <p class="settings-hint">User-approved tasks that score models on the same prompt. A task only runs after you approve it.</p>
      <div id="routeEvalTasks"><p class="settings-hint">Loading…</p></div>
      <div id="routeEvalResults"><p class="settings-hint">Loading…</p></div>
      <button class="btn-secondary btn-sm" id="evalTaskAdd">+ Add evaluation task</button>
    </div>`;
  container.appendChild(wrap);
  loadEvalTasks(wrap);
}

// P36-AUTO-AGENT: one idempotency key per eval-task run intent,
// kept while the outcome is unknown so a retry re-shows the
// original results instead of spending again.
const evalTaskIntents = new Map();
function evalTaskIntentKey(taskId, model) {
  const scope = JSON.stringify([taskId, model]);
  const current = evalTaskIntents.get(taskId);
  if (!current || current.scope !== scope) {
    evalTaskIntents.set(taskId, { scope,
      key: globalThis.crypto?.randomUUID?.()
        || `k-${Date.now()}-${Math.random().toString(36).slice(2)}` });
  }
  return evalTaskIntents.get(taskId).key;
}

async function refreshEvalTasks(bodyEl) {
  const view = bodyEl.querySelector('#routeEvalTasks');
  const resultsView = bodyEl.querySelector('#routeEvalResults');
  try {
    const [tasksData, summary, models] = await Promise.all([
      (await apiFetch('/evals/tasks')).json(),
      (await apiFetch('/evals/results')).json(),
      (await apiFetch('/models')).json().catch(() => []),
    ]);
    if (!view.isConnected) return;
    const tasks = tasksData.tasks || [];
    const catalog = (Array.isArray(models) ? models : models?.models || [])
      .filter((m) => typeof m?.id === 'string');
    const modelOptions = catalog.map((m) => `<option value="${escapeHtml(m.id)}">${escapeHtml(humanModelName(m.id, catalog))}</option>`).join('');
    view.innerHTML = tasks.length ? tasks.map((t) => `
      <div class="route-row" data-eval-task="${escapeHtml(t.id)}">
        <span><strong>${escapeHtml(t.name)}</strong> — ${escapeHtml(t.approved ? 'approved' : 'awaiting approval')} · ${t.result_count} runs</span>
        ${t.approved ? '' : `<button class="btn-secondary btn-sm" data-eval-approve type="button" aria-label="Approve evaluation task ${escapeHtml(t.name)}">Approve</button>`}
        <select class="provider-key-input" data-eval-model aria-label="Model to run ${escapeHtml(t.name)}">${modelOptions}</select>
        <button class="btn-secondary btn-sm" data-eval-run type="button" aria-label="Run evaluation task ${escapeHtml(t.name)}" ${t.approved && catalog.length ? '' : 'disabled'}>Run</button>
      </div>`).join('') : '<p class="settings-hint">No evaluation tasks yet.</p>';
    const byModel = summary.by_model || [];
    if (!resultsView.isConnected) return;
    resultsView.innerHTML = byModel.length ? `<table class="cmp-lb" aria-label="Evaluation scores by model">
      <thead><tr><th scope="col">Model</th><th scope="col">Runs</th><th scope="col">Pass rate</th><th scope="col">Avg score</th></tr></thead>
      <tbody>${byModel.map((r) => `<tr><th scope="row">${escapeHtml(humanModelName(r.model))}</th><td>${r.runs}</td>
      <td>${(Number(r.pass_rate) * 100).toFixed(0)}%</td><td>${Number(r.avg_score).toFixed(2)}</td></tr>`).join('')}</tbody></table>`
      : '<p class="settings-hint">No evaluation runs yet.</p>';
  } catch {
    if (view.isConnected) view.textContent = 'Could not load evaluation tasks.';
  }
}

function loadEvalTasks(bodyEl) {
  const view = bodyEl.querySelector('#routeEvalTasks');
  const addBtn = bodyEl.querySelector('#evalTaskAdd');
  // Wired once: refreshEvalTasks re-renders innerHTML (which never
  // removes listeners on `view` itself), and a create re-calls the
  // loader — without the guard, approve/run would fire twice.
  if (!addBtn.dataset.evalWired) {
    addBtn.dataset.evalWired = '1';
    addBtn.addEventListener('click', () => showEvalTaskForm(bodyEl));
  }
  if (!view.dataset.evalWired) {
    view.dataset.evalWired = '1';
    view.addEventListener('click', async (event) => {
      const approveBtn = event.target.closest('[data-eval-approve]');
      const runBtn = event.target.closest('[data-eval-run]');
      if ((!approveBtn && !runBtn) || (runBtn && runBtn.disabled)) return;
      const row = event.target.closest('[data-eval-task]');
      const taskId = row?.dataset.evalTask;
      if (!taskId) return;
      if (approveBtn) {
        if (approveBtn.disabled) return;
        approveBtn.disabled = true;
        try {
          await apiFetch(`/evals/tasks/${taskId}/approve`, { method: 'POST' });
          await refreshEvalTasks(bodyEl);
        } catch (err) {
          showToast({ type: 'error', title: 'Could not approve that task',
            message: err?.message || String(err) });
          approveBtn.disabled = false;
        }
        return;
      }
      const modelSelect = row.querySelector('[data-eval-model]');
      const model = modelSelect?.value;
      if (!model) {
        showToast({ type: 'info', message: 'Connect a model first.' });
        markInvalid(modelSelect);
        return;
      }
      runBtn.disabled = true;
      try {
        const res = await apiFetch(`/evals/tasks/${taskId}/run`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ models: [model],
            idempotency_key: evalTaskIntentKey(taskId, model) }),
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
          if (res.status !== 409) evalTaskIntents.delete(taskId);
          throw new Error(plainApiMessage(res.status, data?.detail));
        }
        evalTaskIntents.delete(taskId);
        showToast({ type: 'success', title: data.deduplicated
          ? 'Showing the original run — it was not run again'
          : 'Evaluation run finished' });
      } catch (err) {
        showToast({ type: 'info', message: `Evaluation run failed. ${err?.message || ''}` });
      } finally {
        await refreshEvalTasks(bodyEl);
      }
    });
  }
  refreshEvalTasks(bodyEl);
}

function showEvalTaskForm(bodyEl) {
  const existing = bodyEl.querySelector('[data-eval-task-form]');
  if (existing) { existing.querySelector('input')?.focus(); return; }
  const list = bodyEl.querySelector('#routeEvalTasks');
  const form = document.createElement('form');
  form.className = 'route-row';
  form.dataset.evalTaskForm = '';
  form.innerHTML = `
    <input class="provider-key-input" data-eval-name placeholder="Task name *" aria-label="Evaluation task name (needed)" required>
    <input class="provider-key-input" data-eval-prompt placeholder="Prompt to run against each model *" aria-label="Evaluation task prompt (needed)" required>
    <input class="provider-key-input" data-eval-expected placeholder="Expected text (optional)" aria-label="Expected text in the reply">
    <button class="btn-primary btn-sm" type="submit">Save task</button>
    <button class="btn-secondary btn-sm" type="button" data-eval-cancel>Cancel</button>`;
  list.before(form);
  const nameInput = form.querySelector('[data-eval-name]');
  const { close, cancel } = protectFormDraft(form, bodyEl.querySelector('#evalTaskAdd'), () =>
    [...form.querySelectorAll('input')].some((control) => control.value.trim()));
  nameInput.focus();
  form.querySelector('[data-eval-cancel]').addEventListener('click', () => void cancel(null));
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const nameInput = form.querySelector('[data-eval-name]');
    const promptInput = form.querySelector('[data-eval-prompt]');
    const name = nameInput.value.trim();
    const prompt = promptInput.value.trim();
    const expected = form.querySelector('[data-eval-expected]').value.trim();
    if (!name) {
      showToast({ type: 'info', message: 'Give the task a name first.' });
      markInvalid(nameInput);
      return;
    }
    if (!prompt) {
      showToast({ type: 'info', message: 'Write the prompt to run first.' });
      markInvalid(promptInput);
      return;
    }
    const submitBtn = form.querySelector('[type="submit"]');
    if (submitBtn.disabled) return;
    submitBtn.disabled = true;
    try {
      await apiFetch('/evals/tasks', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name, prompt, expected_contains: expected || null }),
      });
      close();
      showToast({ type: 'success', title: 'Evaluation task saved — approve it to run' });
      refreshEvalTasks(bodyEl);
    } catch (err) {
      showToast({ type: 'info', message: `Could not save the task. ${err?.message || ''}` });
    } finally {
      submitBtn.disabled = false;
    }
  });
}

async function loadQuota(bodyEl) {
  const view = bodyEl.querySelector('#quotaView');
  try {
    // OPT-8: shared getter — one /features request for the whole startup.
    const features = await getFeatures();
    if (!features?.analytics) {
      view.textContent = 'Turn on Analytics in Settings to see usage.';
      return;
    }
    const data = await (await apiFetch('/analytics/summary')).json();
    const s = data.summary || {};
    const tokens = Number.isFinite(s.tokens) ? s.tokens.toLocaleString() : 'Unavailable';
    const cost = Number.isFinite(s.cost_usd) ? `$${s.cost_usd.toFixed(6)}` : 'Unavailable';
    view.innerHTML = `
      <div class="memory-stats">
        <span class="memory-stat"><strong>Completed Chat requests</strong>${Number(s.messages || 0).toLocaleString()}</span>
        <span class="memory-stat"><strong>Reported tokens</strong>${tokens}</span>
        <span class="memory-stat"><strong>Estimated cost</strong>${cost}</span>
      </div>
      <p class="settings-hint">Opted-in usage for the last ${Number(data.days || 14)} days.</p>
      <p class="settings-hint">Set the per-run cost cap above, under Model performance.</p>`;
  } catch {
    view.textContent = 'Could not load usage.';
  }
}


// P7-7 context efficiency: toggles write the same settings keys the
// backend reads; stats are the measured in-process counters.
// FIX42-D: plain words first (DESIGN law) — the old labels were pure
// jargon with no hint what turning them on does for the person.
const EFFICIENCY_TOGGLES = [
  ['contextCompression', 'Shrink long tool output without losing anything', false],
  ['responseCache', 'Reuse an identical reply instead of asking again', false],
  ['promptCacheAffinity', 'Keep the same model for a conversation when possible', true],
  ['contextRelay', 'Hand over a summary when the model changes', true],
];

function renderEfficiency(bodyEl) {
  const toggles = bodyEl.querySelector('#efficiencyToggles');
  if (!toggles) return;
  toggles.innerHTML = EFFICIENCY_TOGGLES.map(([key, label, fallback]) => {
    const value = getSetting(key);
    const checked = value === undefined ? fallback : Boolean(value);
    return `<label class="switch-row"><span>${escapeHtml(label)}</span>
      <span class="switch"><input type="checkbox" data-efficiency="${key}" aria-label="${escapeHtml(label)}"${checked ? ' checked' : ''}>
      <span class="switch-track"><span class="switch-thumb"></span></span></span></label>`;
  }).join('');
  toggles.querySelectorAll('[data-efficiency]').forEach((input) => {
    input.addEventListener('change', () => setSetting(input.dataset.efficiency, input.checked));
  });
  // P51B85-C: the reused-reply lifetime lives with the reuse
  // switch (it was the one efficiency row left above the section,
  // while the four switches were edited in both places).
  const ttl = bodyEl.querySelector('#efficiencyCacheTtl');
  if (ttl) {
    ttl.value = Number(getSetting('responseCacheTtlMinutes')) || 60;
    ttl.addEventListener('change', () => {
      const n = Number(ttl.value);
      if (!Number.isFinite(n) || n < 1 || n > 10080) {
        ttl.value = Number(getSetting('responseCacheTtlMinutes')) || 60;
        return;
      }
      setSetting('responseCacheTtlMinutes', n);
    });
  }
  bodyEl.querySelector('#efficiencyCacheClear')?.addEventListener('click', async (event) => {
    event.target.disabled = true;
    try {
      const result = await apiFetch('/context-efficiency/cache/invalidate', {
        method: 'POST', body: JSON.stringify({}),
      });
      showToast({ type: 'info', message: `Cleared ${result?.removed ?? 0} cached replies.` });
      await loadEfficiencyStats(bodyEl);
    } catch { showToast({ type: 'info', message: 'Could not clear the cache.' }); }
    event.target.disabled = false;
  });
  loadEfficiencyStats(bodyEl);
}

async function loadEfficiencyStats(bodyEl) {
  const el = bodyEl.querySelector('#efficiencyStats');
  if (!el) return;
  try {
    const stats = await apiFetch('/context-efficiency/stats');
    const c = stats.compression || {};
    const cache = stats.cache || {};
    el.innerHTML = `<p class="settings-hint">Compression: ${c.requests || 0} requests, `
      + `${(c.saved_chars || 0).toLocaleString()} chars saved (~${(c.saved_est_tokens || 0).toLocaleString()} est. tokens). `
      + `Cache: ${cache.hits || 0} hits / ${cache.misses || 0} misses, ${cache.entries || 0} stored, `
      + `~${(cache.saved_est_tokens || 0).toLocaleString()} est. tokens not re-sent. `
      + `Raw originals retained: ${stats.raw_entries || 0}.</p>`;
  } catch {
    el.innerHTML = '<p class="settings-hint">Efficiency stats unavailable.</p>';
  }
}
