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
 * Nothing here invents a score: a run with no criteria says so, a
 * check with no evidence says so, and an unlabelled call is counted,
 * never guessed. All numbers come from GET/POST /quality-loop/*.
 */
import { apiFetch, apiPost } from '../../shared/http.js';
import { showToast } from '../../shared/toast.js';
import { escapeHtml } from '../../shared/utils.js';

console.log('[Module] quality.js loaded');

function checkRows(checks) {
  if (!Array.isArray(checks) || !checks.length) return '<p class="settings-hint">No checks recorded.</p>';
  return `<ul>${checks.map((check) => {
    const criterion = check?.criterion || {};
    const label = `${escapeHtml(String(criterion.type || 'check'))}`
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
    + ` · ${Number(cap.run_count) || 0} run(s)`
    + (Array.isArray(cap.tools) && cap.tools.length ? ` · tools: ${cap.tools.map((t) => escapeHtml(String(t))).join(', ')}` : ' · no tools recorded')
    + (Array.isArray(cap.models) && cap.models.length ? ` · models: ${cap.models.map((m) => escapeHtml(String(m))).join(', ')}` : '')
    + ` · traces: ${escapeHtml(String((cap.trace_refs || []).length))}</li>`).join('')}</ul>`;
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
    graph = graphRes.ok ? await graphRes.json() : null;
    datasets = dsRes.ok ? (await dsRes.json()).datasets || [] : [];
    measurements = mRes.ok ? (await mRes.json()).measurements || [] : [];
    tools = toolsRes.ok ? (await toolsRes.json()).tools || [] : [];
  } catch (err) {
    container.innerHTML = `<p class="settings-hint">Quality loop unavailable: ${escapeHtml(err?.message || String(err))}</p>`;
    return;
  }
  const datasetOptions = datasets.map((d) => `<option value="${escapeHtml(String(d.name))}">${escapeHtml(String(d.name))} (v${Number(d.version) || 0}, ${Number(d.entry_count) || 0} entries)</option>`).join('');
  container.innerHTML = `
    <h4>Capability graph</h4>
    <p class="settings-hint">Derived from your finished runs — never hand-authored. A capability with no supporting traces is never shown.</p>
    ${capabilityRows(graph)}
    <h4>Eval datasets</h4>
    ${datasets.length ? `<ul>${datasets.map((d) => `<li><strong>${escapeHtml(String(d.name))}</strong> · v${Number(d.version) || 0} · ${Number(d.entry_count) || 0} entries · from ${escapeHtml(String(d.created_from || ''))}</li>`).join('')}</ul>` : '<p class="settings-hint">No eval datasets yet. Failed or low-scoring traces are collected into a dataset from a finished run.</p>'}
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
    ${measurements.length ? `<ul>${measurements.map((m) => {
      const before = Number(m?.before?.mean_score ?? 0);
      const after = Number(m?.after?.mean_score ?? 0);
      const delta = Number(m?.delta ?? (after - before));
      return `<li><strong>${escapeHtml(String(m.label || ''))}</strong> · ${escapeHtml(String(m.dataset_name || ''))} v${Number(m.dataset_version) || 0}`
        + ` · before ${Math.round(before * 100)}% → after ${Math.round(after * 100)}%`
        + ` · delta ${delta >= 0 ? '+' : ''}${Math.round(delta * 100)}%</li>`;
    }).join('')}</ul>` : '<p class="settings-hint">No before/after measurements yet. A measurement re-scores one pinned dataset version with the old and the new criteria and records the delta with the version.</p>'}
    <h4>Tool costs</h4>
    ${tools.length ? `<p class="settings-hint">${tools.filter((t) => t.cost_tier && t.cost_tier !== 'free').length} tool(s) declare a non-free cost tier; ${tools.filter((t) => t.safety_level === 'destructive').length} declare destructive. Full list: ${tools.slice(0, 12).map((t) => `${escapeHtml(String(t.name))} (${escapeHtml(String(t.cost_tier))}/${escapeHtml(String(t.safety_level))})`).join(', ')}${tools.length > 12 ? ` … +${tools.length - 12} more` : ''}</p>` : '<p class="settings-hint">No tools registered.</p>'}`;
  const collectForm = container.querySelector('[data-quality-collect]');
  collectForm?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const name = collectForm.elements.name.value.trim();
    if (!name) return;
    try {
      const created = await apiPost('/quality-loop/datasets', { name, created_from: 'manual' });
      if (!created || created.detail) throw new Error(created?.detail || 'Could not create dataset');
      const collected = await apiPost(`/quality-loop/datasets/${encodeURIComponent(name)}/collect`, {});
      showToast({ type: 'success', title: `Dataset ${name} v${collected?.version || 1}`, message: `${collected?.added || 0} low-scoring trace(s) collected` });
      await renderQualityPanel(container);
    } catch (err) {
      showToast({ type: 'error', title: 'Dataset collect failed', message: err?.message || String(err) });
    }
  });
  const compareForm = container.querySelector('[data-quality-compare]');
  compareForm?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const resultEl = container.querySelector('[data-quality-compare-result]');
    const dataset = compareForm.elements.dataset.value;
    const version = Number(compareForm.elements.version.value) || 1;
    if (resultEl) resultEl.innerHTML = '<p class="settings-hint" role="status">Comparing recorded calls…</p>';
    try {
      const res = await apiFetch(`/quality-loop/compare-models?dataset=${encodeURIComponent(dataset)}&version=${version}`);
      const data = await res.json();
      if (!res.ok) throw new Error(data?.detail || `HTTP ${res.status}`);
      const rows = Array.isArray(data.per_model) ? data.per_model : [];
      if (resultEl) {
        resultEl.innerHTML = rows.length
          ? `<ul>${rows.map((r) => `<li><strong>${escapeHtml(String(r.model))}</strong> · ${Number(r.calls) || 0} call(s) · mean ${Math.round(Number(r.mean_score || 0) * 100)}% · pass rate ${Math.round(Number(r.pass_rate || 0) * 100)}%</li>`).join('')}</ul>`
            + `<p class="settings-hint">${Number(data.unlabelled) || 0} unlabelled call(s) excluded (of ${Number(data.total) || 0} total).</p>`
          : `<p class="settings-hint">No labelled calls in ${escapeHtml(dataset)} v${version} — ${Number(data.unlabelled) || 0} unlabelled call(s) counted, none compared.</p>`;
      }
    } catch (err) {
      if (resultEl) resultEl.innerHTML = `<p class="settings-hint">Compare failed: ${escapeHtml(err?.message || String(err))}</p>`;
    }
  });
}
