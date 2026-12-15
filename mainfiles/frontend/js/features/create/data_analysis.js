/**
 * Create > Data — the data-analysis workspace (SG-0701–SG-0710).
 *
 * A dataset (pasted CSV) plus declarative cleaning ops, a sandboxed
 * expression for derived columns, statistics with calculation
 * verification, automatic chart selection, and a stepwise run whose
 * artifact pane updates live as steps land (polled every second).
 *
 * Execution is sandboxed by construction (D-DA2): only the fixed op
 * whitelist and the whitelisted expression subset in
 * `backend/data_analysis.py` ever run. No arbitrary Python is offered
 * here — full arbitrary execution is out of scope until a containment
 * proof exists (no Docker in this environment).
 *
 * Exports renderDataSection(container). Parent (Create hub) mounts it
 * as the `data` subview. Returns a dispose function that stops polling.
 */
import { apiFetch, apiPost, getApiBaseUrl } from '../../shared/http.js';
import { showToast } from '../../shared/toast.js';
import { escapeHtml } from '../../shared/utils.js';
import { renderDataChart } from '../chat/data_chart.js';

// P25-UI18: validation marks and focuses the blamed field (the
// toast/status words stay); typing or picking clears it.
function markInvalid(field) {
  if (!field) return;
  field.setAttribute('aria-invalid', 'true');
  const clear = () => field.removeAttribute('aria-invalid');
  field.addEventListener('input', clear, { once: true });
  field.addEventListener('change', clear, { once: true });
  field.focus();
}

console.log('[Module] create/data_analysis.js loaded');

const STEP_LABELS = {
  preview: 'Preview',
  cleaning: 'Cleaning',
  statistics: 'Statistics',
  chart: 'Chart',
  report: 'Report',
};
const PREVIEW_ROWS = 5;

function cellText(value) {
  if (value === null || value === undefined) return '—';
  return String(value);
}

function sampleTable(columns, rows) {
  if (!rows.length) return '<p class="settings-hint">No rows.</p>';
  const head = columns.map((c) => `<th scope="col">${escapeHtml(c.name)} (${escapeHtml(c.kind)})</th>`).join('');
  const body = rows.map((row) => `<tr>${columns.map((c) => `<td>${escapeHtml(cellText(row[c.name]))}</td>`).join('')}</tr>`).join('');
  return `<table class="data-table"><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`;
}

function statsTable(stats) {
  const entries = Object.entries(stats?.columns || {});
  if (!entries.length) return '<p class="settings-hint">No numeric columns.</p>';
  const rows = entries.map(([name, s]) => {
    if (!s.count) return `<tr><th scope="row">${escapeHtml(name)}</th><td colspan="6">No numeric values.</td></tr>`;
    return `<tr><th scope="row">${escapeHtml(name)}</th><td>${s.count}</td><td>${s.mean.toFixed(4)}</td>`
      + `<td>${s.median.toFixed(4)}</td><td>${s.stdev.toFixed(4)}</td>`
      + `<td>${s.min}</td><td>${s.max}</td></tr>`;
  }).join('');
  const correlations = (stats?.correlations || []).map((c) => {
    const value = c.value === null ? 'undefined (constant column)' : c.value.toFixed(4);
    return `<p class="settings-hint">Correlation ${escapeHtml(c.x)} / ${escapeHtml(c.y)}: ${escapeHtml(value)}</p>`;
  }).join('');
  return `<table class="data-table"><thead><tr><th scope="col">Column</th><th scope="col">Count</th>`
    + `<th scope="col">Mean</th><th scope="col">Median</th><th scope="col">Stdev</th>`
    + `<th scope="col">Min</th><th scope="col">Max</th></tr></thead><tbody>${rows}</tbody></table>${correlations}`;
}

export async function renderDataSection(container) {
  container.innerHTML = `
    <section class="data-analysis" aria-label="Data analysis workspace">
      <header class="create-ed-bar">
        <span class="settings-hint">Safe by design: only the steps you pick run — no code you paste is executed.</span>
      </header>
      <p class="settings-hint">Paste CSV data, preview it, pick cleaning and transform steps, then run the
        analysis. Large datasets ask for confirmation before an expensive run starts.</p>
      <div class="data-form">
        <label>Dataset name <input id="daName" type="text" class="provider-key-input" value="Untitled dataset" maxlength="120"></label>
        <label>CSV data <textarea id="daCsv" class="provider-key-input" rows="6" placeholder="city,population&#10;Springfield,30750&#10;Shelbyville,21400" aria-label="CSV data"></textarea></label>
        <button type="button" class="btn-primary" id="daLoad">Load dataset</button>
      </div>
      <p class="settings-hint" id="daStatus" role="status"></p>
      <div id="daPreview" class="data-preview"></div>
      <div id="daOps" class="data-ops" hidden>
        <h3>Operations</h3>
        <label><input type="checkbox" id="daOpTrim"> Trim whitespace</label>
        <label><input type="checkbox" id="daOpDedup"> Drop duplicate rows</label>
        <label><input type="checkbox" id="daOpDropEmpty"> Drop empty rows</label>
        <label><input type="checkbox" id="daOpNormalize"> Normalise numbers ($1,000 / 12% → 1200 / 0.12)</label>
        <fieldset class="data-fieldset">
          <legend>Fill missing values</legend>
          <label>Column <select id="daFillColumn" class="provider-key-input"></select></label>
          <label>Method
            <select id="daFillMethod" class="provider-key-input">
              <option value="">— none —</option>
              <option value="mean">Mean</option>
              <option value="median">Median</option>
              <option value="mode">Mode</option>
              <option value="constant">Constant</option>
            </select>
          </label>
          <label>Constant value <input id="daFillValue" type="text" class="provider-key-input" placeholder="Used only for Constant"></label>
        </fieldset>
        <fieldset class="data-fieldset">
          <legend>Derived column (sandboxed expression)</legend>
          <label>New column <input id="daDeriveColumn" type="text" class="provider-key-input" placeholder="e.g. density"></label>
          <label>Expression <input id="daDeriveExpr" type="text" class="provider-key-input" placeholder="e.g. population / area"></label>
          <p class="settings-hint">Column names, numbers, + - * / % ( ) comparisons, abs, min, max, round.
            No imports, attributes, or file access — anything else is rejected.</p>
        </fieldset>
        <fieldset class="data-fieldset">
          <legend>Verify a calculation</legend>
          <label>Column <select id="daClaimColumn" class="provider-key-input"></select></label>
          <label>Operation
            <select id="daClaimOp" class="provider-key-input">
              <option value="mean">Mean</option>
              <option value="median">Median</option>
              <option value="min">Min</option>
              <option value="max">Max</option>
              <option value="sum">Sum</option>
              <option value="count">Count</option>
            </select>
          </label>
          <label>Claimed value <input id="daClaimValue" type="text" inputmode="decimal" class="provider-key-input" placeholder="e.g. 26075"></label>
        </fieldset>
        <button type="button" class="btn-primary" id="daRun">Run analysis</button>
        <div id="daConfirmBox" class="data-confirm" hidden>
          <p id="daConfirmText" role="status"></p>
          <button type="button" class="btn-primary" id="daConfirm">Confirm and run</button>
          <button type="button" class="btn-secondary" id="daCancel">Cancel</button>
        </div>
      </div>
      <div id="daSteps" class="data-steps" aria-live="polite"></div>
      <div id="daArtifact" class="data-artifact" aria-live="polite"></div>
    </section>`;

  const $ = (selector) => container.querySelector(selector);
  const statusEl = $('#daStatus');
  const previewEl = $('#daPreview');
  const opsEl = $('#daOps');
  const stepsEl = $('#daSteps');
  const artifactEl = $('#daArtifact');
  let dataset = null;
  let runId = null;
  let pollTimer = null;
  let lastReport = '';
  let loading = false;
  let starting = false;

  function stopPolling() {
    if (pollTimer !== null) {
      clearInterval(pollTimer);
      pollTimer = null;
    }
  }

  function renderSteps(steps) {
    const items = Object.entries(STEP_LABELS).map(([key, label]) => {
      const state = steps?.[key]?.status || 'pending';
      return `<li data-step="${key}" data-status="${state}">${escapeHtml(label)}: ${escapeHtml(state)}</li>`;
    }).join('');
    stepsEl.innerHTML = `<h3>Run progress</h3><ol class="data-steps-list">${items}</ol>`;
  }

  function renderArtifact(run) {
    const steps = run.steps || {};
    const cleaning = steps.cleaning?.result;
    const statistics = steps.statistics?.result;
    const chart = steps.chart?.result?.chart;
    const result = run.result;
    let html = '';
    if (cleaning) {
      html += `<h3>Cleaned data</h3><p class="settings-hint">${cleaning.before_rows} rows before, `
        + `${cleaning.after_rows} rows after.</p>`;
      if (cleaning.op_reports?.length) {
        html += `<ul>${cleaning.op_reports.map((r) => `<li>${escapeHtml(r.op)}: ${
          escapeHtml(Object.entries(r).filter(([k]) => k !== 'op')
            .map(([k, v]) => `${k} ${v}`).join(', '))}</li>`).join('')}</ul>`;
      }
    }
    if (statistics) {
      html += '<h3>Statistics</h3>' + statsTable(statistics.stats);
      if (statistics.claim) {
        const c = statistics.claim;
        html += `<p role="status">Calculation check: claimed ${escapeHtml(c.operation)} of `
          + `${escapeHtml(c.column)} is ${escapeHtml(String(c.claimed))}; recomputed `
          + `${escapeHtml(String(c.recomputed))} — <strong>${c.match ? 'MATCH' : 'MISMATCH'}</strong>.</p>`;
      }
    }
    if (chart?.chart) {
      html += `<h3>Recommended chart (${escapeHtml(chart.kind)})</h3>`
        + `<p class="settings-hint">${escapeHtml(chart.reason)}</p><div id="daChart"></div>`;
    } else if (chart) {
      html += `<h3>Chart</h3><p class="settings-hint">${escapeHtml(chart.reason)}</p>`;
    }
    if (result) {
      lastReport = result.report || '';
      const base = `${getApiBaseUrl()}/data-analysis/runs/${run.id}`;
      html += `<h3>Downloads</h3><p><a id="daReportLink" href="${escapeHtml(base)}/report">Download report (Markdown)</a>`
        + ` · <a id="daDatasetLink" href="${escapeHtml(base)}/dataset.csv">Download transformed dataset (CSV)</a></p>`
        + `<button type="button" class="btn-secondary" id="daInsertDoc">Insert results into a document</button>`
        + `<p class="settings-hint" id="daInsertStatus" role="status"></p>`
        + `<details class="data-method"><summary>Method and assumptions</summary><ul>`
        + `${(result.method || []).map((m) => `<li>${escapeHtml(m)}</li>`).join('')}`
        + `${(result.assumptions || []).map((a) => `<li>${escapeHtml(a)}</li>`).join('')}</ul></details>`;
    }
    if (run.status === 'failed') {
      html += `<p class="team-error" role="alert">Run failed: ${escapeHtml(run.error || 'Unknown error')}</p>`;
    }
    artifactEl.innerHTML = html;
    const chartEl = $('#daChart');
    if (chartEl && chart?.chart) renderDataChart(chartEl, JSON.stringify(chart.chart));
    const insertBtn = $('#daInsertDoc');
    if (insertBtn) {
      insertBtn.addEventListener('click', async () => {
        if (insertBtn.disabled) return;
        insertBtn.disabled = true;
        const insertStatus = $('#daInsertStatus');
        try {
          const response = await apiPost('/artifacts', {
            title: `Analysis of ${dataset?.name || 'dataset'}`,
            type: 'doc', content: lastReport,
          });
          const artifact = await response.json();
          insertStatus.textContent = `Inserted into document “${artifact.title || artifact.id}”.`;
          showToast({ type: 'success', title: 'Document created',
                      message: 'Analysis results were inserted into a new document.' });
        } catch (err) {
          insertStatus.textContent = `Could not insert into a document: ${err.message}`;
          insertBtn.disabled = false;
        }
      });
    }
  }

  async function pollRun() {
    if (!runId) return;
    try {
      const run = await (await apiFetch(`/data-analysis/runs/${runId}`)).json();
      renderSteps(run.steps);
      renderArtifact(run);
      if (run.status === 'done' || run.status === 'failed') {
        stopPolling();
        statusEl.textContent = run.status === 'done'
          ? 'Analysis finished.' : `Analysis failed: ${run.error || 'Unknown error'}`;
      }
    } catch (err) {
      stopPolling();
      statusEl.textContent = `Could not poll the run: ${err.message}`;
    }
  }

  function startPolling(id) {
    runId = id;
    stopPolling();
    renderSteps({});
    pollTimer = setInterval(pollRun, 1000);
    pollRun();
  }

  function buildSpec() {
    const ops = [];
    if ($('#daOpTrim').checked) ops.push({ op: 'trim' });
    if ($('#daOpDedup').checked) ops.push({ op: 'dedup' });
    if ($('#daOpDropEmpty').checked) ops.push({ op: 'drop_empty' });
    if ($('#daOpNormalize').checked) ops.push({ op: 'normalize_numbers' });
    const fillColumn = $('#daFillColumn').value;
    const fillMethod = $('#daFillMethod').value;
    if (fillColumn && fillMethod) {
      const op = { op: 'fill_missing', column: fillColumn, method: fillMethod };
      if (fillMethod === 'constant') {
        const raw = $('#daFillValue').value.trim();
        const numeric = Number(raw);
        op.value = raw !== '' && Number.isFinite(numeric) ? numeric : raw;
      }
      ops.push(op);
    }
    const deriveColumn = $('#daDeriveColumn').value.trim();
    const deriveExpr = $('#daDeriveExpr').value.trim();
    if (deriveColumn || deriveExpr) {
      if (!deriveColumn || !deriveExpr) {
        throw new Error('A derived column needs both a name and an expression.');
      }
      ops.push({ op: 'derive', column: deriveColumn, expression: deriveExpr });
    }
    let claim = null;
    const claimColumn = $('#daClaimColumn').value;
    const claimValue = $('#daClaimValue').value.trim();
    if (claimColumn && claimValue !== '') {
      const numeric = Number(claimValue);
      if (!Number.isFinite(numeric)) throw new Error('The claimed value must be a number.');
      claim = { column: claimColumn, operation: $('#daClaimOp').value, value: numeric };
    }
    return { ops, claim };
  }

  async function startRun(confirmed) {
    if (!dataset) return;
    if (starting) return;
    let spec;
    try {
      spec = buildSpec();
    } catch (err) {
      statusEl.textContent = err.message;
      return;
    }
    starting = true;
    $('#daRun').disabled = true;
    $('#daConfirm').disabled = true;
    $('#daConfirmBox').hidden = true;
    statusEl.textContent = confirmed ? 'Running confirmed analysis…' : 'Starting analysis…';
    try {
      const response = await apiPost('/data-analysis/runs',
        { dataset_id: dataset.id, ops: spec.ops, claim: spec.claim, confirmed });
      const run = await response.json();
      statusEl.textContent = 'Analysis running — results appear below as each step finishes.';
      startPolling(run.id);
    } catch (err) {
      if (err.status === 409 && err.detail?.confirm_required) {
        const preview = err.detail.preview || {};
        $('#daConfirmText').textContent = `This dataset has ${preview.row_count ?? '?'} rows `
          + `(${preview.estimated_cells ?? '?'} estimated cells). Confirm to run the analysis, or cancel.`;
        $('#daConfirmBox').hidden = false;
        statusEl.textContent = 'Confirmation needed before this large run starts.';
      } else {
        statusEl.textContent = `Could not start the run: ${err.message}`;
      }
    } finally {
      starting = false;
      $('#daRun').disabled = false;
      $('#daConfirm').disabled = false;
    }
  }

  $('#daLoad').addEventListener('click', async (ev) => {
    if (loading) return;
    const name = $('#daName').value.trim() || 'Untitled dataset';
    const csvText = $('#daCsv').value;
    if (!csvText.trim()) {
      statusEl.textContent = 'Paste CSV data first, then load the dataset.';
      markInvalid($('#daCsv'));
      return;
    }
    loading = true;
    ev.currentTarget.disabled = true;
    statusEl.textContent = 'Loading dataset…';
    try {
      const response = await apiPost('/data-analysis/datasets', { name, csv_text: csvText });
      dataset = await response.json();
      const preview = dataset.preview || {};
      const columns = preview.columns || [];
      previewEl.innerHTML = `<h3>Preview — ${escapeHtml(dataset.name)}</h3>`
        + `<p class="settings-hint">${preview.row_count} rows · `
        + `${preview.estimated_cells} estimated cells · first ${PREVIEW_ROWS} rows shown.</p>`
        + (preview.warnings || []).map((w) => `<p class="team-error">${escapeHtml(w)}</p>`).join('')
        + sampleTable(columns, preview.sample_rows || []);
      const fillSelect = $('#daFillColumn');
      const claimSelect = $('#daClaimColumn');
      fillSelect.innerHTML = '<option value="">— none —</option>'
        + columns.map((c) => `<option value="${escapeHtml(c.name)}">${escapeHtml(c.name)}</option>`).join('');
      claimSelect.innerHTML = '<option value="">— none —</option>'
        + columns.filter((c) => c.kind === 'numeric')
          .map((c) => `<option value="${escapeHtml(c.name)}">${escapeHtml(c.name)}</option>`).join('');
      opsEl.hidden = false;
      artifactEl.innerHTML = '';
      stepsEl.innerHTML = '';
      statusEl.textContent = preview.confirm_required
        ? 'Dataset loaded. This is a large dataset — running it will ask for confirmation first.'
        : 'Dataset loaded.';
    } catch (err) {
      statusEl.textContent = `Could not load the dataset: ${err.message}`;
    } finally {
      loading = false;
      $('#daLoad').disabled = false;
    }
  });

  $('#daRun').addEventListener('click', () => startRun(false));
  $('#daConfirm').addEventListener('click', () => startRun(true));
  $('#daCancel').addEventListener('click', () => {
    $('#daConfirmBox').hidden = true;
    statusEl.textContent = 'Run cancelled before starting.';
  });

  return () => { stopPolling(); };
}
