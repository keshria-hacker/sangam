/**
 * Quality loop — Phase 3 P3-63 (agent quality loop, ideas only from
 * overmind-core/overmind; no branding).
 *
 * Renders into the Runs tab, extending the existing run detail instead
 * of adding a second runs view:
 * - one finished run's score + per-check basis (renderRunQuality),
 * - the capability graph, versioned eval datasets, compare-models,
 *   and before/after improve measurements (renderQualityPanel).
 *
 * P3-63-F1: the loop is operable from the UI alone — creation forms
 * for criteria and measurements, plus a per-version dataset detail
 * view wired to the existing version-detail route. The API is
 * untouched; all numbers still come from GET/POST /quality-loop/*.
 *
 * Nothing here invents a score: a run with no criteria says so, a
 * check with no evidence says so, and an unlabelled call is counted,
 * never guessed. All numbers come from GET/POST /quality-loop/*.
 */
import { apiFetch, apiPost, plainApiMessage } from '../../shared/http.js';
import { showToast } from '../../shared/toast.js';
import { escapeHtml, plural } from '../../shared/utils.js';


// P29-UI22: success is only toasted after a checked reply;
// validation marks/focuses the blamed field; submits fire once.
async function jsonOrThrow(res) {
  const data = await res.json().catch(() => ({}));
  if (!res.ok || data?.detail) throw new Error(plainApiMessage(res.status, data?.detail));
  return data;
}

function markInvalid(field) {
  if (!field) return;
  field.setAttribute('aria-invalid', 'true');
  const clear = () => field.removeAttribute('aria-invalid');
  field.addEventListener('input', clear, { once: true });
  field.addEventListener('change', clear, { once: true });
  field.focus();
}

function guardForm(event) {
  const btn = event.target.querySelector('button[type="submit"]');
  if (btn?.disabled) return false;
  if (btn) btn.disabled = true;
  return () => { if (btn) btn.disabled = false; };
}

function checkRows(checks) {
  if (!Array.isArray(checks) || !checks.length) return '<p class="settings-hint">No checks recorded.</p>';
  return `<ul>${checks.map((check) => {
    const criterion = check?.criterion || {};
    const label = `${escapeHtml(criterionLabel(criterion.type))}`
      + (criterion.value !== undefined ? ` (${escapeHtml(String(criterion.value).slice(0, 80))})` : '');
    const state = check?.no_evidence
      ? 'no evidence'
      : (check?.passed ? 'pass' : 'fail');
    const evidence = check?.evidence ? escapeHtml(String(check.evidence).slice(0, 300)) : '';
    return `<li>${label} · <strong>${state}</strong>${evidence ? ` — ${evidence}` : ''}</li>`;
  }).join('')}</ul>`;
}

function scoreBlock(scored) {
  if (!scored) return '<p class="settings-hint">Quality score unavailable.</p>';
  if (scored.scored === false) {
    return `<p class="settings-hint">Not scored: ${escapeHtml(String(scored.reason || 'no criteria defined'))}</p>`;
  }
  const pct = Math.round(Number(scored.score || 0) * 100);
  return `<p>Quality score: <strong>${pct}%</strong> (${scored.passed ? 'all checks passed' : 'some checks failed'})`
    + ` · capability ${escapeHtml(String(scored.capability || ''))}`
    + ` · criteria v${Number(scored.criteria_version || 0)}`
    + ` · trace ${escapeHtml(String(scored.trace_ref || scored.run_id || ''))}</p>`
    + checkRows(scored.checks);
}

export async function renderRunQuality(container, runId) {
  if (!container) return;
  container.innerHTML = '<p class="settings-hint" role="status">Loading quality score…</p>';
  try {
    const res = await apiFetch(`/quality-loop/runs/${encodeURIComponent(runId)}/score`);
    const data = await res.json();
    if (!res.ok) {
      container.innerHTML = `<p class="settings-hint">Quality score unavailable: ${escapeHtml(String(data?.detail || `HTTP ${res.status}`))}</p>`;
      return;
    }
    container.innerHTML = `<h4>Quality loop</h4>${scoreBlock(data)}`;
  } catch (err) {
    container.innerHTML = `<p class="settings-hint">Quality score unavailable: ${escapeHtml(err?.message || String(err))}</p>`;
  }
}

function capabilityRows(graph) {
  const caps = Array.isArray(graph?.capabilities) ? graph.capabilities : [];
  if (!caps.length) return '<p class="settings-hint">No capabilities yet — capabilities are derived from finished runs, so none appear until a run is recorded.</p>';
  return `<ul>${caps.map((cap) => `<li><strong>${escapeHtml(String(cap.kind || cap.id))}</strong>`
    + ` · ${plural(cap.run_count, 'run')}`
    + (Array.isArray(cap.tools) && cap.tools.length ? ` · tools: ${cap.tools.map((t) => escapeHtml(String(t))).join(', ')}` : ' · no tools recorded')
    + (Array.isArray(cap.models) && cap.models.length ? ` · models: ${cap.models.map((m) => escapeHtml(String(m))).join(', ')}` : '')
    + ` · traces: ${escapeHtml(String((cap.trace_refs || []).length))}</li>`).join('')}</ul>`;
}

// ---------------------------------------------------------------------------
// P3-63-F1: criterion rows shared by the criteria form and both
// measurement-criteria groups, so the three forms cannot drift apart.
// A criterion is {"type": ..., "value": ...} — the same 8 types the
// backend validates (quality_loop.CRITERION_TYPES). Numeric types are
// parsed here (int for step/token counts, number for cost); anything
// unparseable is a client-side validation error, never a silent submit.
// ---------------------------------------------------------------------------

const CRITERION_TYPES = [
  'expected_content', 'max_steps', 'min_steps', 'max_tokens',
  'max_cost_usd', 'required_outcome', 'forbidden_tool', 'required_tool',
];
// FIX33-C: the picker showed raw stored names (expected_content,
// max_steps...). Plain words first; stored values unchanged.
const CRITERION_LABELS = {
  expected_content: 'Reply contains',
  max_steps: 'Most steps allowed',
  min_steps: 'Fewest steps required',
  max_tokens: 'Most tokens allowed',
  max_cost_usd: 'Highest cost allowed (US dollars)',
  required_outcome: 'Required outcome',
  forbidden_tool: 'Tool that must not be used',
  required_tool: 'Tool that must be used',
};
const criterionLabel = (t) => CRITERION_LABELS[t] || String(t || 'check');
const INT_CRITERION_TYPES = new Set(['max_steps', 'min_steps', 'max_tokens']);
const NUMBER_CRITERION_TYPES = new Set(['max_steps', 'min_steps', 'max_tokens', 'max_cost_usd']);

function criterionRowHtml(criterion) {
  // P4-A4 (F-P2-28): a saved criterion pre-fills its row (selected type
  // + value); no argument keeps the blank row.
  const type = criterion?.type || 'expected_content';
  const value = criterion?.value ?? '';
  return `<div data-criterion-row>
    <select name="type" class="provider-key-input" aria-label="Criterion type">${CRITERION_TYPES.map((t) => `<option value="${t}"${t === type ? ' selected' : ''}>${criterionLabel(t)}</option>`).join('')}</select>
    <input type="text" name="value" class="provider-key-input" maxlength="200" required placeholder="value" aria-label="Criterion value" value="${escapeHtml(String(value))}">
    <button type="button" class="btn-secondary" data-quality-remove-criterion aria-label="Remove criterion">Remove</button>
  </div>`;
}

function readCriteriaRows(groupEl) {
  const rows = Array.from(groupEl?.querySelectorAll('[data-criterion-row]') || []);
  if (!rows.length) throw new Error('Add at least one criterion.');
  return rows.map((row) => {
    const type = row.querySelector('select[name="type"]')?.value || '';
    const valueInput = row.querySelector('input[name="value"]');
    const raw = (valueInput?.value || '').trim();
    if (!raw) {
      const err = new Error(`The "${criterionLabel(type)}" check needs a value.`);
      err.field = valueInput;
      throw err;
    }
    if (NUMBER_CRITERION_TYPES.has(type)) {
      const num = INT_CRITERION_TYPES.has(type) ? Number.parseInt(raw, 10) : Number(raw);
      if (!Number.isFinite(num) || num < 0 || (INT_CRITERION_TYPES.has(type) && !Number.isInteger(num))) {
        const err = new Error(`The "${criterionLabel(type)}" check needs a non-negative ${INT_CRITERION_TYPES.has(type) ? 'whole number' : 'number'} value.`);
        err.field = valueInput;
        throw err;
      }
      return { type, value: num };
    }
    return { type, value: raw };
  });
}

function datasetEntryRows(entries) {
  if (!Array.isArray(entries) || !entries.length) return '<p class="settings-hint">No entries in this version.</p>';
  return `<ul>${entries.map((e) => `<li><strong>${escapeHtml(String(e.trace_ref || e.run_id || 'trace'))}</strong>`
    + ` · score ${Math.round(Number(e.score || 0) * 100)}%`
    + ` · ${e.passed ? 'pass' : 'fail'}`
    + ` · run ${escapeHtml(String(e.status || ''))}`
    + ` · criteria v${Number(e.criteria_version || 0)}`
    + (e.model ? ` · ${escapeHtml(String(e.model))}` : '')
    + `</li>`).join('')}</ul>`;
}

export async function renderQualityPanel(container) {
  if (!container) return;
  container.innerHTML = '<p class="settings-hint" role="status">Loading quality loop…</p>';
  let graph = null;
  let datasets = [];
  let measurements = [];
  let tools = [];
  try {
    const [graphRes, dsRes, mRes, toolsRes] = await Promise.all([
      apiFetch('/quality-loop/capabilities'),
      apiFetch('/quality-loop/datasets'),
      apiFetch('/quality-loop/measurements'),
      apiFetch('/quality-loop/tools/costs'),
    ]);
    // A failed part used to render as an honest-looking empty list.
    for (const res of [graphRes, dsRes, mRes, toolsRes]) {
      if (!res.ok) throw new Error(plainApiMessage(res.status));
    }
    graph = await graphRes.json();
    datasets = (await dsRes.json()).datasets || [];
    measurements = (await mRes.json()).measurements || [];
    tools = (await toolsRes.json()).tools || [];
  } catch (err) {
    container.innerHTML = `<p class="settings-hint" role="alert">Quality loop unavailable: ${escapeHtml(err?.message || String(err))}. Nothing below is shown rather than showing empty lists that may not be true.</p>
      <button type="button" class="btn-secondary" data-quality-retry>Try again</button>`;
    container.querySelector('[data-quality-retry]').addEventListener('click', (ev) => {
      ev.currentTarget.disabled = true;
      void renderQualityPanel(container);
    });
    return;
  }
  const datasetOptions = datasets.map((d) => `<option value="${escapeHtml(String(d.name))}">${escapeHtml(String(d.name))} (v${Number(d.version) || 0}, ${Number(d.entry_count) || 0} entries)</option>`).join('');
  const capabilityKinds = Array.isArray(graph?.capabilities) ? graph.capabilities.map((c) => String(c.kind || c.id)).filter(Boolean) : [];
  const capabilityOptions = capabilityKinds.map((k) => `<option value="${escapeHtml(k)}">`).join('');
  container.innerHTML = `
    <h4>Capability graph</h4>
    <p class="settings-hint">Derived from your finished runs — never hand-authored. A capability with no supporting traces is never shown.</p>
    ${capabilityRows(graph)}
    <h4>Eval criteria</h4>
    <p class="settings-hint">Define what a good trace looks like for one capability. Every save creates a new criteria version; old versions are kept so a score's basis stays recoverable.</p>
    <form data-quality-criteria aria-label="Define eval criteria for a capability">
      <label>Capability
        <input type="text" name="capability" class="provider-key-input" maxlength="64" required placeholder="code-agent" list="quality-capability-list" aria-label="Capability">
        <datalist id="quality-capability-list">${capabilityOptions}</datalist>
      </label>
      <div data-criteria-group role="group" aria-label="Criteria">${criterionRowHtml()}</div>
      <!-- P4-A4 (F-P2-28): the current version's criteria load here when a
           capability is picked — the form is no longer add-only. -->
      <p class="settings-hint" data-quality-criteria-status role="status"></p>
      <button type="button" class="btn-secondary" data-quality-add-criterion data-quality-criteria-target="criteria" >Add criterion</button>
      <button type="submit" class="btn-secondary">Save criteria (new version)</button>
      <p class="settings-hint" data-quality-form-error role="alert"></p>
    </form>
    <h4>Eval datasets</h4>
    ${datasets.length ? `<ul>${datasets.map((d) => `<li><strong>${escapeHtml(String(d.name))}</strong> · v${Number(d.version) || 0} · ${Number(d.entry_count) || 0} entries · from ${escapeHtml(String(d.created_from || ''))} <button type="button" class="btn-secondary" data-quality-dataset-view data-name="${escapeHtml(String(d.name))}" data-version="${Number(d.version) || 0}">View v${Number(d.version) || 0}</button></li>`).join('')}</ul>` : '<p class="settings-hint">No eval datasets yet. Failed or low-scoring traces are collected into a dataset from a finished run.</p>'}
    <div data-quality-dataset-detail role="region" aria-label="Dataset version detail"></div>
    <form data-quality-collect aria-label="Collect low-scoring traces into a dataset">
      <label>Dataset name
        <input type="text" name="name" class="provider-key-input" maxlength="120" required placeholder="low-scoring-runs">
      </label>
      <button type="submit" class="btn-secondary">Create dataset + collect low-scoring traces</button>
    </form>
    <h4>Compare models</h4>
    ${datasets.length ? `<form data-quality-compare aria-label="Compare models on a pinned dataset version">
      <label>Dataset
        <select name="dataset" class="provider-key-input">${datasetOptions}</select>
      </label>
      <label>Version
        <input type="number" name="version" class="provider-key-input" min="1" value="1" required>
      </label>
      <button type="submit" class="btn-secondary">Compare recorded calls</button>
    </form>
    <div data-quality-compare-result role="region" aria-label="Compare-models result"></div>
    <p class="settings-hint">Re-scores recorded calls only — no live re-runs, no provider calls. Calls with no recorded model label are counted under “unlabelled” and excluded.</p>`
    : '<p class="settings-hint">Compare-models needs a dataset first.</p>'}
    <h4>Improve measurements</h4>
    ${datasets.length ? `<form data-quality-measurement aria-label="Record a before/after measurement on a pinned dataset version">
      <label>Dataset
        <select name="dataset" class="provider-key-input">${datasetOptions}</select>
      </label>
      <label>Version
        <input type="number" name="version" class="provider-key-input" min="1" value="${Number(datasets[0]?.version) || 1}" required>
      </label>
      <label>Label
        <input type="text" name="label" class="provider-key-input" maxlength="200" required placeholder="prompt change, before → after">
      </label>
      <label>Before criteria</label>
      <div data-before-criteria-group role="group" aria-label="Before criteria">${criterionRowHtml()}</div>
      <button type="button" class="btn-secondary" data-quality-add-criterion data-quality-criteria-target="before" >Add before criterion</button>
      <label>After criteria</label>
      <div data-after-criteria-group role="group" aria-label="After criteria">${criterionRowHtml()}</div>
      <button type="button" class="btn-secondary" data-quality-add-criterion data-quality-criteria-target="after" >Add after criterion</button>
      <button type="submit" class="btn-secondary">Record measurement</button>
      <p class="settings-hint" data-quality-form-error role="alert"></p>
    </form>
    <p class="settings-hint">Re-scores one pinned dataset version with the old and the new criteria and records the delta with the version. No automatic prompt rewriting — measurement only, you decide.</p>` : '<p class="settings-hint">A measurement needs a dataset first — create one above, then collect low-scoring traces into it.</p>'}
    ${measurements.length ? `<ul>${measurements.map((m) => {
      const before = Number(m?.before?.mean_score ?? 0);
      const after = Number(m?.after?.mean_score ?? 0);
      const delta = Number(m?.delta ?? (after - before));
      return `<li><strong>${escapeHtml(String(m.label || ''))}</strong> · ${escapeHtml(String(m.dataset_name || ''))} v${Number(m.dataset_version) || 0}`
        + ` · before ${Math.round(before * 100)}% → after ${Math.round(after * 100)}%`
        + ` · delta ${delta >= 0 ? '+' : ''}${Math.round(delta * 100)}%</li>`;
    }).join('')}</ul>` : '<p class="settings-hint">No before/after measurements yet. A measurement re-scores one pinned dataset version with the old and the new criteria and records the delta with the version.</p>'}
    <h4>Tool costs</h4>
    ${tools.length ? `<details class="advanced-section"><summary>${plural(tools.filter((t) => t.cost_tier && t.cost_tier !== 'free').length, 'tool')} declare a non-free cost tier; ${tools.filter((t) => t.safety_level === 'destructive').length} declare destructive — full list (${plural(tools.length, 'tool')})</summary><ul>${tools.map((t) => `<li><strong>${escapeHtml(String(t.name))}</strong> · ${escapeHtml(String(t.cost_tier))} / ${escapeHtml(String(t.safety_level))}</li>`).join('')}</ul></details>` : '<p class="settings-hint">No tools registered.</p>'}`;
  const collectForm = container.querySelector('[data-quality-collect]');
  collectForm?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const name = collectForm.elements.name.value.trim();
    if (!name) {
      showToast({ type: 'error', title: 'Dataset not created', message: 'Give the dataset a name first.' });
      markInvalid(collectForm.elements.name);
      return;
    }
    const done = guardForm(event);
    if (!done) return;
    try {
      await jsonOrThrow(await apiPost('/quality-loop/datasets', { name, created_from: 'manual' }));
      const collected = await jsonOrThrow(await apiPost(`/quality-loop/datasets/${encodeURIComponent(name)}/collect`, {}));
      showToast({ type: 'success', title: `Dataset ${name} v${collected?.version || 1}`, message: `${plural(collected?.added || 0, 'low-scoring trace')} collected` });
      await renderQualityPanel(container);
    } catch (err) {
      showToast({ type: 'error', title: 'Dataset collect failed', message: err?.message || String(err) });
    } finally { done(); }
  });
  // P3-63-F1: add/remove criterion rows (shared by all three forms).
  container.querySelectorAll('[data-quality-add-criterion]').forEach((button) => {
    button.addEventListener('click', () => {
      const target = button.dataset.qualityCriteriaTarget;
      const group = target === 'before'
        ? container.querySelector('[data-before-criteria-group]')
        : target === 'after'
          ? container.querySelector('[data-after-criteria-group]')
          : container.querySelector('[data-criteria-group]');
      group?.insertAdjacentHTML('beforeend', criterionRowHtml());
    });
  });
  // Delegated: rows are added dynamically, so their Remove buttons
  // cannot be wired once at render time. Wired once per container —
  // renderQualityPanel re-renders innerHTML on success, and the
  // container element (with this flag) survives.
  if (!container.dataset.qualityRemoveWired) {
    container.dataset.qualityRemoveWired = '1';
    container.addEventListener('click', (event) => {
      const button = event.target?.closest?.('[data-quality-remove-criterion]');
      if (!button || !container.contains(button)) return;
      const row = button.closest('[data-criterion-row]');
      const group = row?.parentElement;
      // Keep at least one row per group — the backend needs 1+ criteria.
      if (group && group.querySelectorAll('[data-criterion-row]').length > 1) {
        const next = row.nextElementSibling?.querySelector('[data-quality-remove-criterion]')
          || row.previousElementSibling?.querySelector('[data-quality-remove-criterion]');
        row.remove();
        // Focus lands on a sibling Remove, not the page top.
        (next || group.querySelector('input[name="value"]'))?.focus();
      } else {
        showToast({ type: 'info', title: 'Keep at least one criterion',
          message: 'A form needs one criterion — change this row instead of removing it.' });
        row?.querySelector('input[name="value"]')?.focus();
      }
    });
  }
  const criteriaForm = container.querySelector('[data-quality-criteria]');
  criteriaForm?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const errorEl = criteriaForm.querySelector('[data-quality-form-error]');
    if (errorEl) errorEl.textContent = '';
    const capability = criteriaForm.elements.capability.value.trim();
    if (!capability) {
      if (errorEl) errorEl.textContent = 'Capability is required.';
      markInvalid(criteriaForm.elements.capability);
      return;
    }
    let criteria;
    try {
      criteria = readCriteriaRows(criteriaForm.querySelector('[data-criteria-group]'));
    } catch (err) {
      if (errorEl) errorEl.textContent = err?.message || String(err);
      markInvalid(err.field);
      return;
    }
    const done = guardForm(event);
    if (!done) return;
    try {
      const saved = await jsonOrThrow(await apiPost(`/quality-loop/capabilities/${encodeURIComponent(capability)}/criteria`, { criteria }));
      showToast({ type: 'success', title: `Criteria v${saved?.criteria?.version || 1} saved`, message: `Capability ${capability}: ${criteria.length} criterion/criteria` });
      await renderQualityPanel(container);
    } catch (err) {
      if (errorEl) errorEl.textContent = err?.message || String(err);
      showToast({ type: 'error', title: 'Criteria save failed', message: err?.message || String(err) });
    } finally { done(); }
  });
  // P4-A4 (F-P2-28): picking a capability loads its current criteria
  // version into the form — saving then creates the next version. The
  // load runs on capability change only, so it never clobbers rows the
  // user is editing for the capability already shown.
  const capabilityInput = criteriaForm?.elements.capability;
  capabilityInput?.addEventListener('change', async () => {
    const group = criteriaForm.querySelector('[data-criteria-group]');
    const statusEl = criteriaForm.querySelector('[data-quality-criteria-status]');
    const capability = capabilityInput.value.trim();
    if (!capability) {
      group.innerHTML = criterionRowHtml();
      if (statusEl) statusEl.textContent = '';
      return;
    }
    try {
      const data = await (await apiFetch(`/quality-loop/capabilities/${encodeURIComponent(capability)}/criteria`)).json();
      if (!criteriaForm.isConnected || capabilityInput.value.trim() !== capability) return;
      if (data?.defined && Array.isArray(data.criteria) && data.criteria.length) {
        group.innerHTML = data.criteria.map((c) => criterionRowHtml(c)).join('');
        if (statusEl) statusEl.textContent = `Showing criteria v${Number(data.version) || 0} — saving creates v${(Number(data.version) || 0) + 1}.`;
      } else {
        group.innerHTML = criterionRowHtml();
        if (statusEl) statusEl.textContent = 'No saved criteria for this capability yet — saving creates v1.';
      }
    } catch (err) {
      if (statusEl) statusEl.textContent = `Could not load saved criteria: ${err?.message || String(err)}`;
    }
  });
  const measurementForm = container.querySelector('[data-quality-measurement]');
  measurementForm?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const errorEl = measurementForm.querySelector('[data-quality-form-error]');
    if (errorEl) errorEl.textContent = '';
    const label = measurementForm.elements.label.value.trim();
    if (!label) {
      if (errorEl) errorEl.textContent = 'Label is required.';
      markInvalid(measurementForm.elements.label);
      return;
    }
    const version = Number(measurementForm.elements.version.value);
    if (!Number.isInteger(version) || version < 1) {
      if (errorEl) errorEl.textContent = 'Version must be a whole number, 1 or more.';
      markInvalid(measurementForm.elements.version);
      return;
    }
    let beforeCriteria;
    let afterCriteria;
    try {
      beforeCriteria = readCriteriaRows(measurementForm.querySelector('[data-before-criteria-group]'));
      afterCriteria = readCriteriaRows(measurementForm.querySelector('[data-after-criteria-group]'));
    } catch (err) {
      if (errorEl) errorEl.textContent = err?.message || String(err);
      markInvalid(err.field);
      return;
    }
    const done = guardForm(event);
    if (!done) return;
    try {
      const recorded = await jsonOrThrow(await apiPost('/quality-loop/measurements', {
        dataset_name: measurementForm.elements.dataset.value,
        dataset_version: version,
        label,
        before_criteria: beforeCriteria,
        after_criteria: afterCriteria,
      }));
      const delta = Number(recorded?.delta ?? (recorded?.measurement?.delta ?? 0));
      showToast({ type: 'success', title: `Measurement recorded: ${label}`, message: `Delta ${delta >= 0 ? '+' : ''}${Math.round(delta * 100)}% on ${recorded?.measurement?.dataset_name || ''} v${recorded?.measurement?.dataset_version || ''}` });
      await renderQualityPanel(container);
    } catch (err) {
      if (errorEl) errorEl.textContent = err?.message || String(err);
      showToast({ type: 'error', title: 'Measurement failed', message: err?.message || String(err) });
    } finally { done(); }
  });
  let datasetViewSeq = 0;
  container.querySelectorAll('[data-quality-dataset-view]').forEach((button) => {
    button.addEventListener('click', async () => {
      const detailEl = container.querySelector('[data-quality-dataset-detail]');
      const name = button.dataset.name;
      const version = Number(button.dataset.version) || 1;
      if (!detailEl || !name) return;
      const seq = ++datasetViewSeq;
      detailEl.innerHTML = '<p class="settings-hint" role="status">Loading dataset version…</p>';
      try {
        const res = await apiFetch(`/quality-loop/datasets/${encodeURIComponent(name)}/versions/${version}`);
        const data = await res.json();
        if (seq !== datasetViewSeq || !detailEl.isConnected) return;
        if (!res.ok) throw new Error(plainApiMessage(res.status, data?.detail));
        const ds = data?.dataset || {};
        const entries = Array.isArray(ds.entries) ? ds.entries : [];
        detailEl.innerHTML = `<h4>Dataset ${escapeHtml(String(ds.name || name))} · v${Number(ds.version || version)}</h4>`
          + `<p class="settings-hint">From ${escapeHtml(String(ds.created_from || ''))} · ${entries.length} ${entries.length === 1 ? 'entry' : 'entries'} · created ${escapeHtml(String(ds.created_at || ''))}</p>`
          + datasetEntryRows(entries)
          + `<button type="button" class="btn-secondary" data-quality-dataset-close>Close detail</button>`;
        detailEl.querySelector('[data-quality-dataset-close]')?.addEventListener('click', () => {
          detailEl.innerHTML = '';
          button.focus();
        });
      } catch (err) {
        if (seq !== datasetViewSeq || !detailEl.isConnected) return;
        detailEl.innerHTML = `<p class="settings-hint">Dataset version unavailable: ${escapeHtml(err?.message || String(err))}</p>`;
      }
    });
  });
  const compareForm = container.querySelector('[data-quality-compare]');
  compareForm?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const resultEl = container.querySelector('[data-quality-compare-result]');
    const dataset = compareForm.elements.dataset.value;
    const version = Number(compareForm.elements.version.value);
    if (!Number.isInteger(version) || version < 1) {
      if (resultEl) resultEl.innerHTML = '<p class="settings-hint">Version must be a whole number, 1 or more. Nothing was compared.</p>';
      markInvalid(compareForm.elements.version);
      return;
    }
    const done = guardForm(event);
    if (!done) return;
    if (resultEl) resultEl.innerHTML = '<p class="settings-hint" role="status">Comparing recorded calls…</p>';
    try {
      const res = await apiFetch(`/quality-loop/compare-models?dataset=${encodeURIComponent(dataset)}&version=${version}`);
      const data = await res.json();
      if (!res.ok) throw new Error(plainApiMessage(res.status, data?.detail));
      const rows = Array.isArray(data.per_model) ? data.per_model : [];
      if (resultEl) {
        resultEl.innerHTML = rows.length
          ? `<ul>${rows.map((r) => `<li><strong>${escapeHtml(String(r.model))}</strong> · ${plural(r.calls, 'call')} · mean ${Math.round(Number(r.mean_score || 0) * 100)}% · pass rate ${Math.round(Number(r.pass_rate || 0) * 100)}%</li>`).join('')}</ul>`
            + `<p class="settings-hint">${plural(data.unlabelled, 'unlabelled call')} excluded (of ${Number(data.total) || 0} total).</p>`
          : `<p class="settings-hint">No labelled calls in ${escapeHtml(dataset)} v${version} — ${plural(data.unlabelled, 'unlabelled call')} counted, none compared.</p>`;
      }
    } catch (err) {
      if (resultEl) resultEl.innerHTML = `<p class="settings-hint">Compare failed: ${escapeHtml(err?.message || String(err))}</p>`;
    } finally { done(); }
  });
  // P8-EVAL-1: eval suites panel (suites/runs/gates/proposals) lives
  // in its own module, rendered below the quality loop.
  const evalEl = document.createElement('div');
  evalEl.setAttribute('data-eval-suites', '');
  container.appendChild(evalEl);
  import('./evalsuites.js').then((m) => m.renderEvalSuites(evalEl)).catch(() => {
    evalEl.innerHTML = '<p class="settings-hint">Test suites unavailable.</p>';
  });
}
