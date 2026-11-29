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
import { apiFetch } from '../../shared/http.js';
import { escapeHtml, setWorkspaceDraftStatus } from '../../shared/utils.js';
import { showToast } from '../../shared/toast.js';

console.log('[Module] routes.js loaded');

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
      <h3><i class="fa-solid fa-route"></i> Routes, Combos & Quota</h3>

      <section class="routes-section">
        <h4>Routing rules <button class="btn-secondary btn-sm" id="routeAdd">+ Add rule</button></h4>
        <p class="settings-hint">The first enabled rule that matches any keyword selects the model for the message.</p>
        <div id="routeList" role="list" aria-label="Routing rules in priority order"></div>
        <p class="settings-hint" role="status" data-route-list-status></p>
      </section>

      <section class="routes-section">
        <h4>Combos</h4>
        <p class="settings-hint">Save an ordered list of models for later reference.</p>
        <div id="comboList"></div>
        <button class="btn-secondary btn-sm" id="comboAdd">+ Add combo</button>
      </section>

      <section class="routes-section">
        <h4>Usage</h4>
        <div id="quotaView"><p class="settings-hint">Loading…</p></div>
        <button class="btn-secondary btn-sm" id="quotaOpen" type="button">Open full usage in Settings → Usage</button>
      </section>
    </div>`;

  renderRouteList(bodyEl);
  renderComboList(bodyEl);
  loadQuota(bodyEl);

  bodyEl.querySelector('#routeAdd')?.addEventListener('click', () => showRouteForm(bodyEl));
  bodyEl.querySelector('#comboAdd')?.addEventListener('click', () => showComboForm(bodyEl));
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
      <i class="fa-solid fa-arrow-right"></i>
      <span class="route-model">${escapeHtml(r.model_id)}</span>
      <label class="switch"><input type="checkbox" data-i="${i}" aria-label="Enable rule for ${escapeHtml(r.keywords)}"${ruleEnabled(r) ? ' checked' : ''}>
        <span class="switch-track"><span class="switch-thumb"></span></span></label>
      ${iconAction('edit', 'Edit rule', 'fa-pen')}
      ${iconAction('earlier', 'Move rule earlier', 'fa-arrow-up', i === 0)}
      ${iconAction('later', 'Move rule later', 'fa-arrow-down', i === rules.length - 1)}
      ${iconAction('delete', 'Delete rule', 'fa-trash')}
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
  list.onclick = (event) => {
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
    latest.splice(index, 1);
    if (action === 'delete') {
      setRoutes(latest);
      renderRouteList(bodyEl);
      status.textContent = 'Routing rule removed.';
      focusRule(Math.min(index, latest.length - 1), 'edit');
      return;
    }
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
      select.append(new Option(`${preceding} (saved, unavailable)`, preceding));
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
        status.textContent = 'No models are connected. Link a provider, then reload models.';
        retry.hidden = false;
        return;
      }
      options = '<option value="">Choose a model…</option>' + choices.map((model) => {
        const name = model.name || model.id;
        const label = model.provider ? `${name} (${model.provider})` : name;
        return `<option value="${escapeHtml(model.id)}">${escapeHtml(label)}</option>`;
      }).join('');
      form.querySelectorAll('select').forEach(fill);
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

function protectFormDraft(form, addButton, hasChanges = () =>
  [...form.querySelectorAll('input, select')].some((control) => control.value.trim())) {
  const update = () => setWorkspaceDraftStatus(form, hasChanges());
  form.addEventListener('input', update);
  form.addEventListener('change', update);
  return () => {
    setWorkspaceDraftStatus(form, false);
    form.remove();
    addButton.focus();
  };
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
    <input class="provider-key-input" data-route-kw placeholder="Comma-separated keywords" aria-label="Keywords" required>
    <select class="provider-key-input" data-route-model aria-label="Model" required disabled></select>
    <fieldset data-requires-models disabled><button class="btn-primary btn-sm" type="submit">Save</button></fieldset>
    <button class="btn-secondary btn-sm" type="button" data-route-cancel>Cancel</button>
    ${modelLoadStatus}
    <p class="settings-hint" role="alert" data-route-error hidden></p>`;
  list.before(form);
  const kwInput = form.querySelector('[data-route-kw]');
  const modelInput = form.querySelector('[data-route-model]');
  const original = selection?.rule;
  if (original) {
    kwInput.value = original.keywords;
    modelInput.append(new Option(`${original.model_id} (saved)`, original.model_id));
    modelInput.disabled = false;
    form.querySelector('[data-requires-models]').disabled = false;
  }
  const close = protectFormDraft(form, bodyEl.querySelector('#routeAdd'), () =>
    kwInput.value.trim() !== (original?.keywords.trim() || '') || modelInput.value !== (original?.model_id || ''));
  loadFormModels(form);
  kwInput.focus();
  form.querySelector('[data-route-cancel]').addEventListener('click', close);
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const keywords = kwInput.value.split(',').map((value) => value.trim()).filter(Boolean).join(', ');
    const model_id = modelInput.value.trim();
    if (!keywords) { showToast({ type: 'info', message: 'Enter at least one keyword.' }); kwInput.focus(); return; }
    if (!model_id) { showToast({ type: 'info', message: 'Choose a model.' }); return; }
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
      <span><strong>${escapeHtml(c.name)}</strong>: ${escapeHtml(c.steps.join(' → '))}</span>
      <button class="icon-btn" data-del="${i}" aria-label="Delete combo"><i class="fa-solid fa-trash"></i></button>
    </div>`).join('')
    : '<p class="settings-hint">No combos yet. Example: "Fast draft" = gpt-4o-mini → gpt-4o.</p>';
  list.querySelectorAll('[data-del]').forEach((b) => b.addEventListener('click', () => {
    const combos = getCombos();
    combos.splice(Number(b.dataset.del), 1);
    setSetting('modelCombos', JSON.stringify(combos));
    renderComboList(bodyEl);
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
    <input class="provider-key-input" data-combo-name placeholder="Combo name" aria-label="Combo name" required>
    <div data-combo-steps>
      <select class="provider-key-input" data-combo-step aria-label="Model step 1" required disabled></select>
    </div>
    <fieldset data-requires-models disabled>
      <button class="btn-secondary btn-sm" type="button" data-combo-add-step>Add step</button>
      <button class="btn-primary btn-sm" type="submit">Save</button>
    </fieldset>
    <button class="btn-secondary btn-sm" type="button" data-combo-cancel>Cancel</button>
    ${modelLoadStatus}`;
  list.before(form);
  const nameInput = form.querySelector('[data-combo-name]');
  const close = protectFormDraft(form, bodyEl.querySelector('#comboAdd'));
  const fill = loadFormModels(form);
  nameInput.focus();
  form.querySelector('[data-combo-add-step]').addEventListener('click', () => {
    const steps = form.querySelector('[data-combo-steps]');
    const step = document.createElement('select');
    step.className = 'provider-key-input';
    step.dataset.comboStep = '';
    step.setAttribute('aria-label', `Model step ${steps.childElementCount + 1}`);
    fill(step);
    steps.appendChild(step);
    step.focus();
  });
  form.querySelector('[data-combo-cancel]').addEventListener('click', close);
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const name = nameInput.value.trim();
    const steps = [...form.querySelectorAll('[data-combo-step]')].map((el) => el.value.trim()).filter(Boolean);
    if (!name) { showToast({ type: 'info', message: 'Enter a combo name.' }); nameInput.focus(); return; }
    if (!steps.length) { showToast({ type: 'info', message: 'Choose at least one model step.' }); return; }
    const combos = getCombos();
    combos.push({ name, steps });
    setSetting('modelCombos', JSON.stringify(combos));
    close();
    renderComboList(bodyEl);
    showToast({ type: 'success', title: 'Combo added' });
  });
}

async function loadQuota(bodyEl) {
  const view = bodyEl.querySelector('#quotaView');
  try {
    const availability = await (await apiFetch('/features')).json();
    if (!availability.features?.analytics) {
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
      <p class="settings-hint">Set per-run cost caps in Settings → Agents & Safety.</p>`;
  } catch {
    view.textContent = 'Could not load usage.';
  }
}
