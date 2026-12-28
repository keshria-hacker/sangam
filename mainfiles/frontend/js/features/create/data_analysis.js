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
import {
  retryFormDraft, wireFormDraft,
} from '../../shared/inline_editor_back.js';
import {
  escapeHtml, plural, setWorkspaceDraftStatus,
} from '../../shared/utils.js';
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

// P46-UI39: malformed columns/rows render plainly, never crash.
function normalizeColumns(columns) {
  if (!Array.isArray(columns)) return [];
  return columns.filter((c) => c && typeof c === 'object' && c.name != null)
    .map((c) => ({ name: String(c.name), kind: String(c.kind || 'text') }));
}

function sampleTable(columns, rows) {
  columns = normalizeColumns(columns);
  rows = Array.isArray(rows) ? rows.filter((r) => r && typeof r === 'object') : [];
  if (!rows.length) return '<p class="settings-hint">No rows.</p>';
  const head = columns.map((c) => `<th scope="col">${escapeHtml(c.name)} (${escapeHtml(c.kind)})</th>`).join('');
  const body = rows.map((row) => `<tr>${columns.map((c) => `<td>${escapeHtml(cellText(row[c.name]))}</td>`).join('')}</tr>`).join('');
  return `<table class="data-table"><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`;
}

function statsTable(stats) {
  const cols = (stats?.columns && typeof stats.columns === 'object'
    && !Array.isArray(stats.columns)) ? stats.columns : {};
  const entries = Object.entries(cols);
  if (!entries.length) return '<p class="settings-hint">No numeric columns.</p>';
  const num = (v) => (Number.isFinite(Number(v)) && v !== null && v !== ''
    ? Number(v).toFixed(4) : '—');
  const rows = entries.map(([name, s]) => {
    if (!s || typeof s !== 'object' || !Number(s.count)
        || !Number.isFinite(Number(s.mean))) {
      return `<tr><th scope="row">${escapeHtml(name)}</th><td colspan="6">No numeric values.</td></tr>`;
    }
    return `<tr><th scope="row">${escapeHtml(name)}</th><td>${Number(s.count)}</td><td>${num(s.mean)}</td>`
      + `<td>${num(s.median)}</td><td>${num(s.stdev)}</td>`
      + `<td>${escapeHtml(cellText(s.min))}</td><td>${escapeHtml(cellText(s.max))}</td></tr>`;
  }).join('');
  const correlations = (Array.isArray(stats?.correlations)
    ? stats.correlations.filter((c) => c && typeof c === 'object') : []).map((c) => {
    const value = c.value === null || !Number.isFinite(Number(c.value))
      ? 'undefined (constant column)' : Number(c.value).toFixed(4);
    return `<p class="settings-hint">Correlation ${escapeHtml(c.x)} / ${escapeHtml(c.y)}: ${escapeHtml(value)}</p>`;
  }).join('');
  return `<table class="data-table"><thead><tr><th scope="col">Column</th><th scope="col">Count</th>`
    + `<th scope="col">Mean</th><th scope="col">Median</th><th scope="col">Stdev</th>`
    + `<th scope="col">Min</th><th scope="col">Max</th></tr></thead><tbody>${rows}</tbody></table>${correlations}`;
}

export async function renderDataSection(container) {
  container.innerHTML = `
    <section class="data-analysis" aria-label="Data analysis workspace">
      <h3 class="sr-only">Explore data</h3>
      <header class="create-ed-bar">
        <span class="settings-hint">Safe by design: only the steps you pick run — no code you paste is executed.</span>
      </header>
      <p class="settings-hint">Paste CSV data (rows of text from a spreadsheet), preview it, pick cleaning steps, then run the
        analysis. Large datasets ask for confirmation before an expensive run starts.</p>
      <div class="data-form">
        <label>Dataset name <input id="daName" name="dataset-name" type="text" class="provider-key-input" value="Untitled dataset" maxlength="120"></label>
        <label>CSV data <textarea id="daCsv" name="csv" class="provider-key-input" rows="6" spellcheck="false" autocapitalize="off" placeholder="city,population&#10;Springfield,30750&#10;Shelbyville,21400" aria-label="CSV data"></textarea></label>
        <button type="button" class="btn-primary" id="daLoad">Load dataset</button>
      </div>
      <p class="settings-hint" id="daStatus" role="status"></p>
      <button type="button" class="btn-secondary" data-da-poll-retry hidden>Check the run again</button>
      <div id="daPreview" class="data-preview"></div>
      <div id="daOps" class="data-ops" hidden>
        <h3>Operations</h3>
        <label><input type="checkbox" id="daOpTrim" name="op-trim"> Trim whitespace</label>
        <label><input type="checkbox" id="daOpDedup" name="op-dedup"> Drop duplicate rows</label>
        <label><input type="checkbox" id="daOpDropEmpty" name="op-drop-empty"> Drop empty rows</label>
        <label><input type="checkbox" id="daOpNormalize" name="op-normalize"> Normalise numbers ($1,000 / 12% → 1000 / 0.12)</label>
        <fieldset class="data-fieldset">
          <legend>Fill missing values</legend>
          <label>Column <select id="daFillColumn" name="fill-column" class="provider-key-input"></select></label>
          <label>Method
            <select id="daFillMethod" name="fill-method" class="provider-key-input">
              <option value="">— none —</option>
              <option value="mean">Mean</option>
              <option value="median">Median</option>
              <option value="mode">Mode</option>
              <option value="constant">Constant</option>
            </select>
          </label>
          <label>Constant value <input id="daFillValue" name="fill-value" type="text" class="provider-key-input" placeholder="Used only for Constant"></label>
        </fieldset>
        <fieldset class="data-fieldset">
          <legend>Derived column (sandboxed expression)</legend>
          <label>New column <input id="daDeriveColumn" name="derive-column" type="text" class="provider-key-input" placeholder="e.g. density"></label>
          <label>Expression <input id="daDeriveExpr" name="derive-expr" type="text" class="provider-key-input" placeholder="e.g. population / area"></label>
          <p class="settings-hint">Column names, numbers, + - * / % ( ) comparisons, abs, min, max, round.
            No imports, attributes, or file access — anything else is rejected.</p>
        </fieldset>
        <fieldset class="data-fieldset">
          <legend>Verify a calculation</legend>
          <label>Column <select id="daClaimColumn" name="claim-column" class="provider-key-input"></select></label>
          <label>Operation
            <select id="daClaimOp" name="claim-op" class="provider-key-input">
              <option value="mean">Mean</option>
              <option value="median">Median</option>
              <option value="min">Min</option>
              <option value="max">Max</option>
              <option value="sum">Sum</option>
              <option value="count">Count</option>
            </select>
          </label>
          <label>Claimed value <input id="daClaimValue" name="claim-value" type="text" inputmode="decimal" class="provider-key-input" placeholder="e.g. 26075"></label>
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
  let runActive = false;
  let loadedCsv = null;
  let loadedName = null;
  let pendingRun = null;
  let pollFailures = 0;
  let runEtag = null; // P42-PERF: conditional 1 s run poll
  let pollInFlight = false; // P43-PERF: slow phone links never stack polls
  let insertedRunId = null;
  let insertBusy = false;
  let pendingInsertKey = null; // RAT-D insert intent, kept on failure
  let runDatasetName = '';
  let runSpecKey = null; // operations the shown run used
  const retryBtn = container.querySelector('[data-da-poll-retry]');

  // RAB-D: pasted CSV and the operation words vanished on
  // reload with no warning (measured desktop + 390px), and
  // closing the tab never asked. Keep the words on this
  // device, account-scoped like chat drafts; nothing loads
  // or runs until Load is pressed again. RAC-D: the cleaning
  // switches and fill/claim picks were the RAB-D residual —
  // they reset on reload beside the kept CSV (measured:
  // drop-duplicates came back unticked). RAE-D: the fill/claim
  // column picks were the RAC-D residual (city/area came back
  // none, measured desktop + 390px); they are held pending
  // until Load recreates the column options.
  const draftFields = '#daName, #daCsv, #daFillValue, '
    + '#daDeriveColumn, #daDeriveExpr, #daClaimValue, '
    + '#daOpTrim, #daOpDedup, #daOpDropEmpty, #daOpNormalize, '
    + '#daFillMethod, #daClaimOp, #daFillColumn, #daClaimColumn';
  const syncDraft = () => setWorkspaceDraftStatus(container,
    $('#daCsv').value.trim() !== ''
      || $('#daName').value.trim() !== 'Untitled dataset'
      || ['#daFillValue', '#daDeriveColumn', '#daDeriveExpr',
        '#daClaimValue'].some((sel) => $(sel).value.trim() !== '')
      || ['#daOpTrim', '#daOpDedup', '#daOpDropEmpty',
        '#daOpNormalize'].some((sel) => $(sel).checked)
      || $('#daFillMethod').value !== ''
      || $('#daClaimOp').value !== 'mean',
    { warnOnUnload: false });
  container.addEventListener('input', syncDraft);
  container.addEventListener('change', syncDraft);
  wireFormDraft(container, 'data-analysis', {
    only: draftFields, max: 500000, onRestore: syncDraft,
  });

  function csvStale() {
    return dataset && ($('#daCsv').value !== loadedCsv
      || ($('#daName').value.trim() || 'Untitled dataset') !== loadedName);
  }
  // RAN-D: downloads/insert after the data or operations
  // changed said a plain "Downloaded"/"Inserted", never that
  // the file holds the earlier run. Compare with the run's
  // own snapshot so edits during the run count too.
  function runStale() {
    if (runSpecKey === null) return false;
    if (csvStale()) return true;
    try { return JSON.stringify(buildSpec()) !== runSpecKey; }
    catch { return true; }
  }
  function syncRunEnabled() {
    $('#daRun').disabled = starting || runActive || loading || !dataset || csvStale();
    // P46-UI39: Load during a starting run swapped the dataset
    // under the run that was just starting.
    $('#daLoad').disabled = loading || runActive || starting;
  }
  ['#daCsv', '#daName'].forEach((sel) => $(sel).addEventListener('input', () => {
    // RAS-D: operations edits cancelled a large-run
    // confirmation; CSV/name edits left it live for data no
    // longer on screen. Cancel it the same way.
    if (pendingRun && !$('#daConfirmBox').hidden) {
      pendingRun = null;
      $('#daConfirmBox').hidden = true;
      statusEl.textContent = 'The data changed since the confirmation was asked, so nothing ran. Load the dataset again, then press Run analysis to confirm the current data.';
      syncRunEnabled();
      return;
    }
    if (csvStale() && !runActive) {
      // RAP-D: operations edits named the earlier run below;
      // CSV/name edits only said "load again", so the results
      // stood as current beside newer data.
      statusEl.textContent = 'The data on screen has changed since it was loaded. Load the dataset again before running, so the run uses the words you see.'
        + (resultsShown
          ? ' The results below are for the earlier run.' : '');
    } else if (dataset && !runActive && !loading) {
      statusEl.textContent = resultsShown && runStale()
        ? 'Dataset loaded. The results below are for the earlier operations. Run the analysis again for the operations now picked.'
        : 'Dataset loaded.';
    }
    syncRunEnabled();
  }));
  // Editing operations after a large-run confirmation prompt cancels
  // that confirmation: it was for the earlier operations.
  let resultsShown = false;
  opsEl.addEventListener('input', () => {
    if (resultsShown && !runActive && !starting) {
      // RAP-D: editing back to the run's own operations left
      // the earlier-operations word standing — a false stale.
      statusEl.textContent = runStale()
        ? 'The operations changed — the results below are for the earlier operations. Run the analysis again for the operations now picked.'
        : 'The operations match the results below again.';
    }
    if (pendingRun && !$('#daConfirmBox').hidden) {
      pendingRun = null;
      $('#daConfirmBox').hidden = true;
      statusEl.textContent = 'The operations changed since the confirmation was asked, so nothing ran. Press Run analysis again to confirm the current operations.';
      syncRunEnabled();
    }
  });
  opsEl.addEventListener('change', () => opsEl.dispatchEvent(new Event('input', { bubbles: true })));
  syncRunEnabled();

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
    if (!run || typeof run !== 'object') return;
    const steps = (run.steps && typeof run.steps === 'object') ? run.steps : {};
    const cleaning = steps.cleaning?.result;
    const statistics = steps.statistics?.result;
    const chart = steps.chart?.result?.chart;
    const result = run.result;
    let html = '';
    if (cleaning) {
      html += `<h3>Cleaned data</h3><p class="settings-hint">${Number(cleaning.before_rows) || 0} rows before, `
        + `${Number(cleaning.after_rows) || 0} rows after.</p>`;
      if (Array.isArray(cleaning.op_reports) && cleaning.op_reports.length) {
        html += `<ul>${cleaning.op_reports.filter((r) => r && typeof r === 'object').map((r) => `<li>${escapeHtml(r.op)}: ${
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
        + `${(Array.isArray(result.method) ? result.method : []).map((m) => `<li>${escapeHtml(m)}</li>`).join('')}`
        + `${(Array.isArray(result.assumptions) ? result.assumptions : []).map((a) => `<li>${escapeHtml(a)}</li>`).join('')}</ul></details>`;
    }
    if (run.status === 'failed') {
      html += `<p class="team-error" role="alert">Run failed: ${escapeHtml(run.error || 'Sangam did not say why. Try running it again.')}</p>`;
    }
    if (html) resultsShown = true;
    if (artifactEl.dataset.html === html) return;
    artifactEl.dataset.html = html;
    const activeId = artifactEl.contains(document.activeElement) ? document.activeElement.id : null;
    artifactEl.innerHTML = html;
    if (activeId) document.getElementById(activeId)?.focus();
    const chartEl = $('#daChart');
    if (chartEl && chart?.chart) renderDataChart(chartEl, JSON.stringify(chart.chart));
    // RAB-D: a plain anchor download saved the server's error
    // reply as the report/CSV file (or left Sangam) when the
    // run was gone or the sign-in had ended. Fetch it here so
    // a failure is plain words and nothing is downloaded; the
    // href stays for right-click / open-in-new-tab.
    for (const [id, suffix] of [['#daReportLink', '-report.md'],
      ['#daDatasetLink', '.csv']]) {
      const link = $(id);
      if (!link) continue;
      link.addEventListener('click', async (event) => {
        if (event.metaKey || event.ctrlKey || event.shiftKey
            || event.altKey || event.button !== 0) return;
        event.preventDefault();
        // RAK-D: a double-click downloaded the same file
        // twice; refuse the second click while one is running,
        // like the guarded media downloads.
        if (link.dataset.downloading) return;
        link.dataset.downloading = '1';
        try {
          const path = new URL(link.href).pathname
            .replace(/^.*(\/data-analysis\/)/, '/$1');
          const res = await apiFetch(path);
          const blob = await res.blob();
          if (blob.size === 0) {
            throw new Error('The download came back empty, so nothing was downloaded. Run the analysis again.');
          }
          // RAU-D: a 200 HTML/JSON error page (ended sign-in
          // behind a proxy) saved as the report/CSV itself.
          // RAZ-D: a type-less error body too (plain text is
          // the genuine report/CSV file, so it stays whole).
          if (blob.type === ''
              || blob.type.startsWith('text/html')
              || blob.type.startsWith('application/json')
              || blob.type.startsWith('application/problem+json')
              || blob.type.startsWith('application/problem+xml')
              || blob.type.startsWith('application/xhtml+xml')
              || blob.type.startsWith('application/xml')
              || blob.type.startsWith('text/xml')
              || blob.type.startsWith('text/json')  // RAX judge +json/+xml suffix error pages
              || /\+json(;|$)/.test(blob.type)
              || /\+xml(;|$)/.test(blob.type)) {
            throw new Error('The download came back as an error page, not the file itself. Sign in again, then retry.');
          }
          // RAO-D: the server names these analysis-<run-id>, so
          // two datasets' files landed indistinguishable beside
          // the name the person typed. Carry that name (own
          // letters kept, like the poster/diagram downloads).
          const base = String(runDatasetName || 'analysis').trim()
            .replace(/[^\p{L}\p{M}\p{N}_-]+/gu, '-')
            .replace(/^-+|-+$/g, '').slice(0, 80)
            .replace(/-+$/, '') || 'analysis';
          const name = `${base}${suffix}`;
          const { downloadBlob } = await import('../../shared/downloads.js');
          downloadBlob(blob, name);
          showToast({ type: 'success', title: `Downloaded ${name}`,
            ...(runStale() ? { message: 'It holds the earlier run — your newer data or operations are not in it. Run the analysis again for the words now on screen.' } : {}) });
        } catch (err) {
          showToast({ type: 'error', title: 'Download failed',
            message: `${err?.message || String(err)} Nothing was downloaded.` });
        } finally {
          delete link.dataset.downloading;
        }
      });
    }
    const insertBtn = $('#daInsertDoc');
    if (insertBtn) {
      const thisRun = run.id;
      if (insertedRunId === thisRun) {
        insertBtn.disabled = true;
        $('#daInsertStatus').textContent = 'Already inserted into a document.';
      }
      insertBtn.addEventListener('click', async () => {
        if (insertBtn.disabled || insertBusy || insertedRunId === thisRun) return;
        if (!lastReport) {
          $('#daInsertStatus').textContent = 'This run has no report to insert, so no document was created.';
          return;
        }
        insertBusy = true;
        insertBtn.disabled = true;
        const insertStatus = $('#daInsertStatus');
        try {
          // RAT-D: one intent per insert — a lost response
          // retried into a second document (sheet-import twin).
          pendingInsertKey = pendingInsertKey
            || globalThis.crypto?.randomUUID?.()
            || `k-${Date.now()}-${Math.random().toString(36).slice(2)}`;
          const response = await apiPost('/artifacts', {
            title: `Analysis of ${runDatasetName || 'dataset'}`,
            type: 'doc', content: lastReport,
            idempotency_key: pendingInsertKey,
          });
          const artifact = await response.json();
          if (!artifact?.id) throw new Error('The document was not returned, so Sangam cannot say it was created.');
          pendingInsertKey = null;
          insertedRunId = thisRun;
          const staleInsert = runStale();
          insertStatus.textContent = `Inserted into document “${artifact.title || artifact.id}”.`
            + (staleInsert ? ' It holds the earlier run — your newer data or operations are not in it.' : '');
          showToast({ type: 'success', title: 'Document created',
                      message: 'Analysis results were inserted into a new document.'
                        + (staleInsert ? ' It holds the earlier run — run the analysis again for the words now on screen.' : '') });
        } catch (err) {
          insertStatus.textContent = `Could not insert into a document: ${err.message} Try again.`;
          insertBtn.disabled = false;
        } finally { insertBusy = false; }
      });
    }
  }

  async function pollRun() {
    // P43-PERF: one check at a time — on a link slower than the 1 s
    // interval, ticks used to pile up overlapping requests whose
    // answers could render out of order (and burn phone data).
    if (pollInFlight) return;
    pollInFlight = true;
    try { await pollRunOnce(); } finally { pollInFlight = false; }
  }

  async function pollRunOnce() {
    if (!runId || document.hidden) return; // P40-PERF: no 1 s poll while hidden
    const thisRun = runId;
    try {
      const res = await apiFetch(`/data-analysis/runs/${thisRun}`, {
        headers: runEtag ? { 'X-Sangam-If-None-Match': runEtag } : {},
      });
      if (thisRun !== runId) return;
      if (res.status === 304) { pollFailures = 0; return; } // unchanged
      runEtag = res.headers.get('etag') || runEtag;
      const run = await res.json();
      if (thisRun !== runId) return;
      if (!run || typeof run !== 'object') throw new Error('bad run answer');
      pollFailures = 0;
      retryBtn.hidden = true;
      renderSteps(run.steps);
      renderArtifact(run);
      if (run.status === 'done' || run.status === 'failed') {
        stopPolling();
        runActive = false;
        syncRunEnabled();
        // RAQ-D: edits while the run ran were named on
        // download/insert, but this line said a plain
        // "finished" over results for the earlier run.
        statusEl.textContent = run.status === 'done'
          ? (runStale()
            ? 'Analysis finished. The results below are for the earlier run — your newer data or operations are not in them. Run the analysis again for the words now on screen.'
            : 'Analysis finished.')
          : `Analysis failed: ${run.error || 'Sangam did not say why. Try again.'}`;
      }
    } catch (err) {
      if (thisRun !== runId) return;
      pollFailures += 1;
      if (pollFailures >= 5) {
        stopPolling();
        statusEl.textContent = 'Sangam could not check on the run. It may still be running — check again in a moment.';
        retryBtn.hidden = false;
        retryBtn.focus();
      } else {
        statusEl.textContent = 'Sangam could not check on the run just now — trying again…';
      }
    }
  }
  retryBtn.addEventListener('click', () => {
    retryBtn.hidden = true;
    pollFailures = 0;
    statusEl.textContent = 'Checking the run again…';
    stopPolling();
    pollTimer = setInterval(pollRun, 1000);
    pollRun();
    $('#daRun').focus();
  });

  function startPolling(id) {
    runId = id;
    runEtag = null;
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
    if (fillMethod && !fillColumn) {
      throw Object.assign(new Error('Pick the column to fill, or set the fill method back to none.'), { field: '#daFillColumn' });
    }
    if (fillMethod === 'constant' && !$('#daFillValue').value.trim()) {
      throw Object.assign(new Error('Give the constant value to fill with, or pick another method.'), { field: '#daFillValue' });
    }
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
        throw Object.assign(new Error('A derived column needs both a name and an expression.'),
          { field: deriveColumn ? '#daDeriveExpr' : '#daDeriveColumn' });
      }
      ops.push({ op: 'derive', column: deriveColumn, expression: deriveExpr });
    }
    let claim = null;
    const claimColumn = $('#daClaimColumn').value;
    const claimValue = $('#daClaimValue').value.trim();
    if (claimValue !== '' && !claimColumn) {
      throw Object.assign(new Error('Pick the column to check, or clear the claimed value.'), { field: '#daClaimColumn' });
    }
    if (claimColumn && claimValue !== '') {
      const numeric = Number(claimValue);
      if (!Number.isFinite(numeric)) {
        throw Object.assign(new Error('The claimed value must be a number.'), { field: '#daClaimValue' });
      }
      claim = { column: claimColumn, operation: $('#daClaimOp').value, value: numeric };
    }
    return { ops, claim };
  }

  async function startRun(confirmed) {
    if (starting) return;
    if (!dataset || runActive || loading) return;
    if (csvStale()) {
      statusEl.textContent = 'The data on screen has changed since it was loaded. Load the dataset again before running.';
      markInvalid($('#daCsv'));
      return;
    }
    let spec;
    if (confirmed && pendingRun) {
      spec = pendingRun.spec;
    } else {
      try {
        spec = buildSpec();
      } catch (err) {
        statusEl.textContent = err.message;
        if (err.field) markInvalid($(err.field));
        return;
      }
    }
    starting = true;
    syncRunEnabled();
    $('#daConfirm').disabled = true;
    $('#daConfirmBox').hidden = true;
    statusEl.textContent = confirmed ? 'Running confirmed analysis…' : 'Starting analysis…';
    const thisSpecKey = JSON.stringify(spec);
    try {
      const response = await apiPost('/data-analysis/runs',
        { dataset_id: dataset.id, ops: spec.ops, claim: spec.claim, confirmed });
      const run = await response.json();
      if (!run?.id) throw new Error('The run start did not return a run id, so Sangam cannot follow it here. Check Activity before starting another.');
      pendingRun = null;
      runSpecKey = thisSpecKey;
      runActive = true;
      pollFailures = 0;
      retryBtn.hidden = true;
      runDatasetName = dataset.name || loadedName || 'dataset';
      insertedRunId = null;
      pendingInsertKey = null;
      artifactEl.dataset.html = '';
      statusEl.textContent = 'Analysis running — results appear below as each step finishes.';
      startPolling(run.id);
    } catch (err) {
      if (err.status === 409 && err.detail?.confirm_required) {
        pendingRun = { spec };
        const preview = err.detail.preview || {};
        $('#daConfirmText').textContent = `This dataset has ${Number(preview.row_count) || '?'} rows `
          + `(${Number(preview.estimated_cells) || '?'} estimated cells). Confirm to run the analysis with the operations above, or cancel.`;
        $('#daConfirmBox').hidden = false;
        statusEl.textContent = 'Confirmation needed before this large run starts.';
        $('#daConfirm').focus();
      } else {
        statusEl.textContent = `Could not start the run: ${err.message} Your data and operations are unchanged — try again.`;
      }
    } finally {
      starting = false;
      $('#daConfirm').disabled = false;
      syncRunEnabled();
    }
  }

  $('#daLoad').addEventListener('click', async (ev) => {
    if (loading || runActive || starting) return;
    const name = $('#daName').value.trim() || 'Untitled dataset';
    const csvText = $('#daCsv').value;
    if (!csvText.trim()) {
      statusEl.textContent = 'Paste CSV data first, then load the dataset.';
      markInvalid($('#daCsv'));
      return;
    }
    loading = true;
    pendingRun = null;
    $('#daConfirmBox').hidden = true;
    syncRunEnabled();
    statusEl.textContent = 'Loading dataset…';
    try {
      const response = await apiPost('/data-analysis/datasets', { name, csv_text: csvText });
      const loaded = await response.json();
      // P46-UI39: validate before swapping state — a malformed
      // answer used to half-load (dataset set, screen crashed).
      const preview = (loaded?.preview && typeof loaded.preview === 'object')
        ? loaded.preview : {};
      if (!loaded?.id || !Array.isArray(preview.columns)) {
        throw new Error('The dataset answer came back incomplete, so nothing was loaded from it.');
      }
      dataset = loaded;
      runSpecKey = null;
      loadedCsv = csvText;
      loadedName = name;
      resultsShown = false;
      const columns = normalizeColumns(preview.columns);
      previewEl.innerHTML = `<h3>Preview — ${escapeHtml(dataset.name || name)}</h3>`
        + `<p class="settings-hint">${plural(Number(preview.row_count) || 0, 'row')} · `
        + `${Number(preview.estimated_cells) || 0} estimated cells · first ${plural(Math.min(PREVIEW_ROWS, Number(preview.row_count) || PREVIEW_ROWS), 'row')} shown.</p>`
        + (Array.isArray(preview.warnings) ? preview.warnings : [])
          .map((w) => `<p class="team-error">${escapeHtml(w)}</p>`).join('')
        + sampleTable(columns, preview.sample_rows || []);
      const fillSelect = $('#daFillColumn');
      const claimSelect = $('#daClaimColumn');
      const fillBefore = fillSelect.value;
      const claimBefore = claimSelect.value;
      fillSelect.innerHTML = '<option value="">— none —</option>'
        + columns.map((c) => `<option value="${escapeHtml(c.name)}">${escapeHtml(c.name)}</option>`).join('');
      claimSelect.innerHTML = '<option value="">— none —</option>'
        + columns.filter((c) => c.kind === 'numeric')
          .map((c) => `<option value="${escapeHtml(c.name)}">${escapeHtml(c.name)}</option>`).join('');
      // Keep column picks that still exist in the new dataset.
      if (columns.some((c) => c.name === fillBefore)) fillSelect.value = fillBefore;
      if (columns.some((c) => c.name === claimBefore && c.kind === 'numeric')) {
        claimSelect.value = claimBefore;
      }
      // RAE-D: re-apply column picks kept across a reload.
      retryFormDraft(container);
      opsEl.hidden = false;
      artifactEl.innerHTML = '';
      artifactEl.dataset.html = '';
      stepsEl.innerHTML = '';
      statusEl.textContent = csvStale()
        ? 'Dataset loaded, but the data on screen changed while loading. Load the dataset again before running, so the run uses the words you see.'
        : preview.confirm_required
          ? 'Dataset loaded. This is a large dataset — running it will ask for confirmation first.'
          : 'Dataset loaded.';
    } catch (err) {
      statusEl.textContent = `Could not load the dataset: ${err.message}`
        + (dataset ? ' The earlier dataset is still loaded, but it does not match the data on screen.' : ' Nothing was loaded — check the CSV and try again.');
    } finally {
      loading = false;
      syncRunEnabled();
      if (document.activeElement === document.body) $('#daLoad').focus();
    }
  });

  $('#daRun').addEventListener('click', () => startRun(false));
  $('#daConfirm').addEventListener('click', () => startRun(true));
  $('#daCancel').addEventListener('click', () => {
    pendingRun = null;
    $('#daConfirmBox').hidden = true;
    statusEl.textContent = 'Run cancelled before starting. Nothing ran.';
    syncRunEnabled();
    $('#daRun').focus();
  });

  return () => { stopPolling(); };
}
