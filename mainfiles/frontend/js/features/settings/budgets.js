/**
 * Settings → Usage → Budgets (Phase 7 P7-3).
 *
 * Per-account daily/monthly soft + hard USD caps enforced on sends
 * (worst-case pre-flight before the provider call), plus the
 * all-modality usage ledger analytics. Not gated by the analytics
 * feature flag: budgets are enforcement, not telemetry. Unknown
 * prices are shown as unknown — never a guessed number.
 */
import { apiFetch } from '../../shared/http.js';
import { escapeHtml, plural } from '../../shared/utils.js';
import { showToast } from '../../shared/toast.js';

function markInvalid(field) {
  if (!field) return;
  field.setAttribute('aria-invalid', 'true');
  const clear = () => field.removeAttribute('aria-invalid');
  field.addEventListener('input', clear, { once: true });
  field.addEventListener('change', clear, { once: true });
  field.focus();
}

const currency = new Intl.NumberFormat(undefined, {
  style: 'currency', currency: 'USD', minimumFractionDigits: 2,
  maximumFractionDigits: 6,
});

function money(value) {
  if (!Number.isFinite(value)) return 'Unknown';
  if (value > 0 && value < 0.000001) return '<$0.000001';
  return currency.format(value);
}

function count(value) {
  return Number.isFinite(value) ? value.toLocaleString() : '—';
}

function capInput(id, label, value) {
  return `<label class="settings-field">${label}
    <input id="${id}" type="number" min="0" step="0.01" inputmode="decimal"
      class="provider-key-input" placeholder="No cap"
      value="${value == null ? '' : escapeHtml(String(value))}">
  </label>`;
}

function readCap(host, id) {
  const raw = host.querySelector(`#${id}`)?.value?.trim();
  if (!raw) return null;
  const value = Number(raw);
  // P42-UI35: 0 is a real cap (spend nothing) and a negative or
  // unreadable cap must never silently become "no cap".
  return Number.isFinite(value) && value >= 0 ? value : undefined;
}

function spendLine(label, spend, soft, hard) {
  if (!spend) return '';
  const caps = [
    soft != null ? `soft ${money(soft)}` : null,
    hard != null ? `hard ${money(hard)}` : null,
  ].filter(Boolean).join(' · ') || 'no cap';
  const unknown = spend.unknown_cost_entries
    ? ` (${plural(spend.unknown_cost_entries, 'call')} with unknown cost — spend is a lower bound)`
    : '';
  return `<div><dt>${label}</dt><dd>${money(spend.spent_usd)} of ${caps}${unknown}</dd></div>`;
}

function ledgerTable(title, rows, keyLabel, keyField) {
  if (!rows?.length) return '';
  return `<div class="analytics-table-scroll" role="region"
      aria-label="Scroll ${escapeHtml(title)}" tabindex="0">
    <table class="cmp-lb"><caption>${escapeHtml(title)}</caption>
    <thead><tr><th scope="col">${keyLabel}</th><th scope="col">Calls</th>
      <th scope="col">Input tokens</th><th scope="col">Output tokens</th>
      <th scope="col">Cached input</th><th scope="col">Estimated cost</th>
      <th scope="col">Errors</th><th scope="col">Refused</th></tr></thead>
    <tbody>${rows.map((row) => `<tr><th scope="row">${escapeHtml(row[keyField] || '—')}</th>
      <td>${count(row.calls)}</td><td>${count(row.input_tokens)}</td>
      <td>${count(row.output_tokens)}</td><td>${count(row.cached_input_tokens)}</td>
      <td>${money(row.cost_usd)}${row.unknown_cost_calls ? ` + ${count(row.unknown_cost_calls)} unknown` : ''}</td>
      <td>${count(row.errors)}</td><td>${count(row.refused)}</td></tr>`).join('')}
    </tbody></table></div>`;
}

export async function renderBudgetsSection(host, notice = '') {
  host.innerHTML = `<h3 class="sp-section-title">Budgets</h3>
    <div class="sp-section-body"><p class="settings-hint">Loading…</p></div>`;
  const body = host.querySelector('.sp-section-body');
  // P42-UI35: caps and usage load independently — a usage failure
  // must not hide editable caps, and a caps failure must not offer
  // a form that would overwrite unknown caps.
  const [statusResult, usageResult] = await Promise.allSettled([
    (async () => (await apiFetch('/budgets')).json())(),
    (async () => (await apiFetch('/budgets/usage?days=30')).json())(),
  ]);
  if (!host.isConnected) return;
  if (statusResult.status === 'rejected') {
    body.innerHTML = `<p class="settings-hint settings-error-hint">${escapeHtml(notice || `Could not load budgets: ${statusResult.reason?.message || String(statusResult.reason)}`)}</p>
      <p><button type="button" class="btn-secondary" data-budget-retry>Try again</button></p>`;
    body.querySelector('[data-budget-retry]').addEventListener('click',
      () => renderBudgetsSection(host));
    return;
  }
  const status = statusResult.value;
  const usage = usageResult.status === 'fulfilled' ? usageResult.value : null;
  const policy = status.policy || {};
  const totals = usage?.totals || {};
  const latency = usage?.latency_ms || {};
  body.innerHTML = `
    <p class="settings-hint">Limits are checked before every model call using a
      worst-case estimate (full prompt + maximum reply). A warning limit
      only warns; a stopping limit refuses the call before it can spend,
      or asks you first. Leave a limit empty for no limit. Models with unknown prices are recorded
      as unknown cost, never guessed.</p>
    <dl class="analytics-usage">
      ${spendLine('Spent today (UTC)', status.spend?.daily, policy.daily_soft_usd, policy.daily_hard_usd)}
      ${spendLine('Spent this month (UTC)', status.spend?.monthly, policy.monthly_soft_usd, policy.monthly_hard_usd)}
    </dl>
    <div class="settings-grid">
      ${capInput('budgetDailySoft', 'Daily warning limit (USD)', policy.daily_soft_usd)}
      ${capInput('budgetDailyHard', 'Daily stopping limit (USD)', policy.daily_hard_usd)}
      ${capInput('budgetMonthlySoft', 'Monthly warning limit (USD)', policy.monthly_soft_usd)}
      ${capInput('budgetMonthlyHard', 'Monthly stopping limit (USD)', policy.monthly_hard_usd)}
      <label class="settings-field">When a stopping limit would be crossed
        <select id="budgetOnHard" class="provider-key-input">
          <option value="refuse" ${policy.on_hard_cap !== 'ask' ? 'selected' : ''}>Refuse the call</option>
          <option value="ask" ${policy.on_hard_cap === 'ask' ? 'selected' : ''}>Ask me first</option>
        </select></label>
      <label class="settings-field">When a model's price is unknown
        <select id="budgetUnknownPrice" class="provider-key-input">
          <option value="allow" ${policy.unknown_price === 'allow' || !policy.unknown_price ? 'selected' : ''}>Allow and record unknown cost</option>
          <option value="ask" ${policy.unknown_price === 'ask' ? 'selected' : ''}>Ask me first</option>
          <option value="refuse" ${policy.unknown_price === 'refuse' ? 'selected' : ''}>Refuse the call</option>
        </select></label>
    </div>
    <details class="advanced-section">
      <summary>Per-provider and per-model stopping limits (JSON)</summary>
      <p class="settings-hint">Example: {"openai": {"daily_hard_usd": 2}} — keys are
        provider ids or full model ids.</p>
      <label class="settings-field">Per-provider limits
        <textarea id="budgetPerProvider" class="provider-key-input" rows="3"
          spellcheck="false">${escapeHtml(JSON.stringify(policy.per_provider || {}, null, 2))}</textarea></label>
      <label class="settings-field">Per-model limits
        <textarea id="budgetPerModel" class="provider-key-input" rows="3"
          spellcheck="false">${escapeHtml(JSON.stringify(policy.per_model || {}, null, 2))}</textarea></label>
    </details>
    <p class="budget-actions"><button type="button" class="btn-primary" id="budgetSave">Save budgets</button>
       <button type="button" class="btn-secondary" id="budgetCsv">Download usage CSV (30 days)</button></p>
    <p data-budget-status role="status"></p>
    ${usage ? `<h4>Usage ledger — last 30 days, all modalities</h4>
    <dl class="analytics-usage">
      <div><dt>Calls</dt><dd>${count(totals.calls)}</dd></div>
      <div><dt>Estimated cost</dt><dd>${money(totals.cost_usd)}${totals.unknown_cost_calls ? ` + ${count(totals.unknown_cost_calls)} unknown` : ''}</dd></div>
      <div><dt>Reply speed — typical / slow / slowest (latency p50 / p95 / p99)</dt><dd>${latency.samples
        ? `${count(Math.round(latency.p50))} / ${count(Math.round(latency.p95))} / ${count(Math.round(latency.p99))} ms (${count(latency.samples)} calls)`
        : 'Unavailable'}</dd></div>
      <div><dt>Error rate</dt><dd>${usage.error_rate == null ? 'Unavailable' : `${(usage.error_rate * 100).toFixed(1)}%`}</dd></div>
      <div><dt>Cached input tokens</dt><dd>${count(usage.cache?.cached_input_tokens)}</dd></div>
      <div><dt>Cache savings (upper bound)</dt><dd>${money(usage.cache?.savings_upper_bound_usd)}</dd></div>
      <div><dt>Worst-case estimate minus actual</dt><dd>${money(usage.estimate_vs_actual?.worst_case_minus_actual_usd)}</dd></div>
    </dl>
    <p class="settings-hint">${escapeHtml(usage.cache?.note || '')}</p>
    ${ledgerTable('Usage by modality', usage.by_modality, 'Modality', 'modality')}
    ${ledgerTable('Usage by provider', usage.by_provider, 'Provider', 'provider')}
    ${ledgerTable('Usage by model', usage.by_model, 'Model', 'model')}`
    : '<p class="settings-hint settings-error-hint">Usage totals could not load just now. Your limits above are still editable.</p>'}`;

  body.querySelector('#budgetCsv').addEventListener('click', async (ev) => {
    const csvBtn = ev.currentTarget;
    if (csvBtn.disabled) return;
    csvBtn.disabled = true;
    try {
      const blob = await (await apiFetch('/budgets/usage.csv?days=30')).blob();
      // RAY-D: a 200 error page saved as the usage CSV.
      if (blob.size === 0) throw new Error('The usage file came back empty, so nothing was downloaded. Try again.');
      if (blob.type.startsWith('text/html')
          || blob.type.startsWith('application/json')
          || blob.type.startsWith('text/json')
          || /\+json(;|$)/.test(blob.type)
          || blob.type.startsWith('application/problem+json')
          || blob.type.startsWith('application/problem+xml')
          || blob.type.startsWith('application/xhtml+xml')
          || blob.type.startsWith('application/xml')
          || blob.type.startsWith('text/xml')
          || /\+xml(;|$)/.test(blob.type)) {
        throw new Error('The usage file came back as an error page, so nothing was downloaded. Sign in again, then retry.');
      }
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = 'sangam-usage.csv';
      link.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      showToast({ type: 'error', title: 'Could not download usage CSV',
        message: err?.message || String(err) });
    } finally { csvBtn.disabled = false; }
  });
  body.querySelector('#budgetSave').addEventListener('click', async (ev) => {
    const saveBtn = ev.currentTarget;
    if (saveBtn.disabled) return;
    const statusEl = body.querySelector('[data-budget-status]');
    let perProvider;
    let perModel;
    try {
      perProvider = JSON.parse(body.querySelector('#budgetPerProvider').value || '{}');
      if (!perProvider || typeof perProvider !== 'object' || Array.isArray(perProvider)) throw new Error();
    } catch {
      statusEl.textContent = 'Per-provider limits must be a JSON object, like {"openai": {"daily_hard_usd": 2}}.';
      markInvalid(body.querySelector('#budgetPerProvider'));
      return;
    }
    try {
      perModel = JSON.parse(body.querySelector('#budgetPerModel').value || '{}');
      if (!perModel || typeof perModel !== 'object' || Array.isArray(perModel)) throw new Error();
    } catch {
      statusEl.textContent = 'Per-model limits must be a JSON object.';
      markInvalid(body.querySelector('#budgetPerModel'));
      return;
    }
    const capFields = [
      ['budgetDailySoft', 'Daily warning limit'], ['budgetDailyHard', 'Daily stopping limit'],
      ['budgetMonthlySoft', 'Monthly warning limit'], ['budgetMonthlyHard', 'Monthly stopping limit'],
    ];
    const caps = {};
    for (const [id, label] of capFields) {
      caps[id] = readCap(body, id);
      if (caps[id] === undefined) {
        statusEl.textContent = `${label} must be 0 or more, or empty for no limit.`;
        markInvalid(body.querySelector(`#${id}`));
        return;
      }
    }
    for (const [softId, hardId, windowLabel] of [
      ['budgetDailySoft', 'budgetDailyHard', 'Daily'],
      ['budgetMonthlySoft', 'budgetMonthlyHard', 'Monthly'],
    ]) {
      if (caps[softId] != null && caps[hardId] != null && caps[softId] > caps[hardId]) {
        statusEl.textContent = `${windowLabel} warning limit cannot be more than the stopping limit.`;
        markInvalid(body.querySelector(`#${softId}`));
        return;
      }
    }
    saveBtn.disabled = true;
    const submitted = [...body.querySelectorAll('input, select, textarea')]
      .map((field) => field.value);
    const payload = {
      daily_soft_usd: caps.budgetDailySoft,
      daily_hard_usd: caps.budgetDailyHard,
      monthly_soft_usd: caps.budgetMonthlySoft,
      monthly_hard_usd: caps.budgetMonthlyHard,
      on_hard_cap: body.querySelector('#budgetOnHard').value,
      unknown_price: body.querySelector('#budgetUnknownPrice').value,
      per_provider: perProvider,
      per_model: perModel,
    };
    try {
      const response = await apiFetch('/budgets', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      await response.json();
    } catch (err) {
      statusEl.textContent = `Could not save budgets: ${err?.message || String(err)}`;
      saveBtn.disabled = false;
      return;
    }
    // P42-UI35: saved is saved — a refresh failure or newer typing
    // must not read as a failed save or be wiped by the re-render.
    showToast({ type: 'success', title: 'Budgets saved' });
    const current = [...body.querySelectorAll('input, select, textarea')]
      .map((field) => field.value);
    if (JSON.stringify(current) !== JSON.stringify(submitted)) {
      statusEl.textContent = 'Budgets saved. Your newer edits are kept unsaved.';
      saveBtn.disabled = false;
      return;
    }
    try {
      await renderBudgetsSection(host,
        'Budgets saved, but this screen could not refresh. Try again to see the saved caps.');
      const fresh = host.querySelector('[data-budget-status]');
      if (fresh && !host.querySelector('[data-budget-retry]')) {
        fresh.textContent = 'Budgets saved.';
      }
    } finally {
      saveBtn.disabled = false;
    }
  });
}
