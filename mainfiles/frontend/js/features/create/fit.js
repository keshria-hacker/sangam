/**
 * Model Fit section — Settings > Providers & routing (Batch 7).
 *
 * Hardware summary, recommend form + ranked results, benchmark button +
 * results, Ollama pull/delete. Rendered by settings_page.js into the
 * models category via safeRender. All API calls go through apiGet/apiPost/
 * apiDelete (RAW Response -> .json()), and state-changing POSTs carry the
 * CSRF token via apiFetch. Never shows a VRAM number the backend did not
 * report: "unknown" stays "unknown".
 */
import { apiGet, apiPost, apiDelete } from '../../shared/http.js';
import { escapeHtml, setWorkspaceDraftStatus } from '../../shared/utils.js';
import { showConfirmDialog } from '../../shared/confirm.js';

console.log('[Module] create/fit.js loaded');

function renderRows(recs) {
  return `<div class="fit-ranked">${recs.map((r) => `
    <div class="fit-row">
      <strong>${escapeHtml(r.name)}</strong>
      <span>${escapeHtml(r.quant)} · ${escapeHtml(String(r.est_memory_gb))} GB est.</span>
      <span class="fit-label ${r.fits ? 'fit-ok' : 'fit-no'}">${escapeHtml(r.fits_label)}</span>
      <span>speed: ${escapeHtml(r.speed_class)} · quality: ${escapeHtml(r.quality_class)} · context: ${escapeHtml(String(r.context))}</span>
      ${r.bottleneck && r.bottleneck !== 'none' ? `<span>bottleneck: ${escapeHtml(r.bottleneck)}</span>` : ''}
      ${r.runnable === false ? '<span>Embeddings model — not runnable as a chat model.</span>' : ''}
    </div>`).join('')}</div>`;
}

function renderProviderRows(models) {
  return `<div class="fit-ranked">${models.map((m) => `
    <div class="fit-row">
      <strong>${escapeHtml(m.name)}</strong>
      <span>${escapeHtml(m.provider_label || m.provider)}${m.local ? ' · local' : ' · cloud'}</span>
      <span class="fit-label ${m.fits === true || m.fits === 'remote' ? 'fit-ok' : m.fits === null ? '' : 'fit-no'}">${escapeHtml(m.fits_label)}</span>
      ${m.est_memory_gb != null ? `<span>${escapeHtml(m.quant)} · ${escapeHtml(String(m.est_memory_gb))} GB est.</span>` : ''}
      ${m.measured_tok_s != null ? `<span>measured: ${escapeHtml(String(m.measured_tok_s))} tokens/s</span>`
        : m.speed_estimate_tok_s != null ? `<span>speed estimate: ${escapeHtml(String(m.speed_estimate_tok_s))} tokens/s</span>` : ''}
      ${m.note ? `<span>${escapeHtml(m.note)}</span>` : ''}
    </div>`).join('')}</div>`;
}

// P3-35 (cookbook): recommendation rows with a one-click Download
// (only when the row carries an Ollama name — a row without one
// says so instead of guessing) and a Serve & test button that runs
// a tiny generation through the installed model, proving Ollama is
// actually serving it. Non-runnable embeddings rows get no actions.
function renderCookbookRows(recs) {
  return `<div class="fit-ranked">${recs.map((r) => `
    <div class="fit-row" data-cookbook-row="${escapeHtml(r.id)}">
      <strong>${escapeHtml(r.name)}</strong>
      <span>${escapeHtml(r.quant)} · ${escapeHtml(String(r.est_memory_gb))} GB est.</span>
      <span class="fit-label ${r.fits ? 'fit-ok' : 'fit-no'}">${escapeHtml(r.fits_label)}</span>
      ${r.runnable === false ? '<span>Embeddings model — not runnable as a chat model.</span>'
        : r.ollama_model
          ? `<button class="btn-secondary btn-sm" type="button" data-cookbook-download="${escapeHtml(r.ollama_model)}">Download</button>
             <button class="btn-secondary btn-sm" type="button" data-cookbook-serve="${escapeHtml(r.ollama_model)}">Serve &amp; test</button>
             <button class="btn-secondary btn-sm" type="button" data-cookbook-serve-engine="lm-studio">LM Studio</button>
             <button class="btn-secondary btn-sm" type="button" data-cookbook-serve-engine="vllm">vLLM</button>`
          : '<span>No one-click download for this model.</span>'}
      <span role="status" data-cookbook-status></span>
    </div>`).join('')}</div>`;
}

export function renderModelFitSection(container) {
  const wrap = document.createElement('div');
  wrap.className = 'sp-custom-section fit-section';
  wrap.innerHTML = `
    <h3 class="sp-section-title"><i class="fa-solid fa-microchip" aria-hidden="true"></i> Model Fit</h3>
    <p class="settings-hint">Model memory estimates come from published model sizes. Benchmarks measure a short reply on this installation.</p>
    <div class="sp-section-body">
      <div data-fit-hardware role="status"></div>
      <button class="btn-secondary btn-sm" type="button" data-fit-hardware-retry hidden>Retry hardware check</button>
      <form class="fit-form" data-fit-recommend-form>
        <label>Use case
          <select class="provider-key-input" data-fit-usecase aria-label="Use case">
            <option value="">Any (chat models)</option>
            <option value="chat">Chat</option>
            <option value="code">Code</option>
            <option value="reasoning">Reasoning</option>
            <option value="embeddings">Embeddings</option>
          </select>
        </label>
        <label>Minimum context (tokens)
          <input class="provider-key-input" type="number" data-fit-context value="8192" min="1024" max="131072">
        </label>
        <button class="btn-primary btn-sm" type="submit" data-fit-recommend>Recommend models</button>
      </form>
      <p role="status" data-fit-recommend-status></p>
      <div data-fit-recommend-out></div>
      <hr>
      <h3 class="sp-section-title"><i class="fa-solid fa-book-open" aria-hidden="true"></i> Cookbook — local models for this machine</h3>
      <p class="settings-hint">Recommended local models for this machine, with fit status. Download installs the model into Ollama; Serve &amp; test proves the installed model answers. LM Studio / vLLM buttons prove those local servers answer with their loaded model. A server that is not running says so honestly instead of pretending to succeed.</p>
      <p role="status" data-fit-cookbook-status></p>
      <div data-fit-cookbook-out></div>
      <button class="btn-secondary btn-sm" type="button" data-fit-cookbook-retry hidden>Retry cookbook</button>
      <hr>
      <div class="fit-form">
        <button class="btn-secondary btn-sm" type="button" data-fit-providers>Score my providers' models</button>
      </div>
      <p role="status" data-fit-providers-status></p>
      <div data-fit-providers-out></div>
      <hr>
      <form class="fit-form" data-fit-benchmark-form>
        <label>Benchmark model
          <input class="provider-key-input" type="text" data-fit-bench-model placeholder="Use default model" maxlength="200">
        </label>
        <label><input type="checkbox" data-fit-allow-remote> Allow a benchmark that may incur provider charges</label>
        <button class="btn-secondary btn-sm" type="submit" data-fit-bench>Benchmark</button>
      </form>
      <p data-fit-bench-out role="status"></p>
      <hr>
      <div class="fit-form">
        <label>Ollama model
          <input class="provider-key-input" type="text" data-fit-ollama-model placeholder="llama3.1" maxlength="200">
        </label>
        <button class="btn-secondary btn-sm" type="button" data-fit-pull>Pull model</button>
        <button class="btn-secondary btn-sm" type="button" data-fit-delete>Delete model</button>
      </div>
      <p data-fit-ollama-out role="status"></p>
      <button class="btn-secondary btn-sm" type="button" data-fit-poll-retry hidden>Retry download status</button>
    </div>`;
  container.appendChild(wrap);

  const hwEl = wrap.querySelector('[data-fit-hardware]');
  const hwRetry = wrap.querySelector('[data-fit-hardware-retry]');
  const recommendForm = wrap.querySelector('[data-fit-recommend-form]');
  const recommendStatus = wrap.querySelector('[data-fit-recommend-status]');
  const recommendations = wrap.querySelector('[data-fit-recommend-out]');
  const benchmarkForm = wrap.querySelector('[data-fit-benchmark-form]');
  const benchmarkModel = wrap.querySelector('[data-fit-bench-model]');
  const allowRemote = wrap.querySelector('[data-fit-allow-remote]');
  const benchmark = wrap.querySelector('[data-fit-bench]');
  const benchmarkStatus = wrap.querySelector('[data-fit-bench-out]');
  const ollamaModel = wrap.querySelector('[data-fit-ollama-model]');
  const pull = wrap.querySelector('[data-fit-pull]');
  const remove = wrap.querySelector('[data-fit-delete]');
  const pullRetry = wrap.querySelector('[data-fit-poll-retry]');
  const ollamaStatus = wrap.querySelector('[data-fit-ollama-out]');
  let recommendationRequest = 0;
  let recommending = false;
  let benchmarking = false;
  let benchmarkDraftSaved = { model: '', allowRemote: false };
  let savedOllamaModel = '';
  let modelAction = null;

  function syncActions() {
    setWorkspaceDraftStatus(wrap, benchmarkModel.value.trim() !== benchmarkDraftSaved.model
      || allowRemote.checked !== benchmarkDraftSaved.allowRemote || ollamaModel.value.trim() !== savedOllamaModel);
    wrap.toggleAttribute('data-workspace-pending-action', benchmarking || Boolean(modelAction));
    benchmark.setAttribute('aria-disabled', String(benchmarking));
    pull.setAttribute('aria-disabled', String(Boolean(modelAction)));
    remove.setAttribute('aria-disabled', String(Boolean(modelAction)));
  }

  async function loadHardware() {
    if (hwRetry.getAttribute('aria-disabled') === 'true') return;
    hwRetry.setAttribute('aria-disabled', 'true');
    hwEl.textContent = 'Checking hardware…';
    try {
      const hw = await (await apiGet('/models/hardware')).json();
      const ram = hw.ram_gb == null ? 'unknown' : `${hw.ram_gb} GB`;
      const vram = hw.vram_gb == null ? 'unknown' : `${hw.vram_gb} GB`;
      // P3-19: GPU inventory + backends, appended after the Batch 7
      // "RAM … · VRAM …" text so existing assertions on that text hold.
      const gpus = (hw.gpus || []).filter((g) => g.name).map((g) => (
        g.vram_gb == null ? `${g.name} (VRAM unknown)` : `${g.name} (${g.vram_gb} GB VRAM)`
      )).join(', ');
      const backends = (hw.backends || []).join(', ');
      hwEl.textContent = `Hardware: ${hw.cpu_model || 'Unknown CPU'} · ${hw.cpu_count ?? '?'} logical CPUs · RAM ${ram} · VRAM ${vram}`
        + (gpus ? ` · GPUs: ${gpus}` : '')
        + (backends ? ` · backends: ${backends}` : '');
      if (document.activeElement === hwRetry) recommendForm.querySelector('select').focus();
      hwRetry.hidden = true;
    } catch (error) {
      hwEl.textContent = `Could not check hardware. ${error.message}`;
      hwRetry.hidden = false;
    } finally {
      hwRetry.removeAttribute('aria-disabled');
    }
  }
  hwRetry.addEventListener('click', loadHardware);
  loadHardware();

  recommendForm.addEventListener('input', () => {
    recommendationRequest++;
    recommending = false;
    recommendStatus.textContent = '';
    recommendations.replaceChildren();
  });
  recommendForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (recommending) return;
    const request = ++recommendationRequest;
    const useCase = recommendForm.querySelector('select').value || null;
    const maxContext = recommendForm.querySelector('[data-fit-context]').valueAsNumber || null;
    recommending = true;
    recommendStatus.textContent = 'Ranking models…';
    try {
      const data = await (await apiPost('/models/recommend', { use_case: useCase, max_context: maxContext })).json();
      if (request !== recommendationRequest || !wrap.isConnected) return;
      const rows = data.recommendations || [];
      recommendStatus.textContent = rows.length ? `Found ${rows.length} matching models.` : 'No models match those filters.';
      recommendations.innerHTML = rows.length ? renderRows(rows) : '';
    } catch (error) {
      if (request === recommendationRequest) recommendStatus.textContent = `Could not rank models. ${error.message}`;
    } finally {
      if (request === recommendationRequest) recommending = false;
    }
  });

  benchmarkForm.addEventListener('input', syncActions);
  ollamaModel.addEventListener('input', syncActions);

  // P3-35 (cookbook): auto-load the P3-19 recommendations with
  // fit status + one-click Download / Serve & test per row. The
  // download polls the same pull endpoint the manual form uses;
  // Ollama unreachable surfaces as an honest error, never a fake
  // success. Serve & test runs a tiny generation through the
  // installed model (the existing benchmark seam).
  const cookbookOut = wrap.querySelector('[data-fit-cookbook-out]');
  const cookbookStatus = wrap.querySelector('[data-fit-cookbook-status]');
  const cookbookRetry = wrap.querySelector('[data-fit-cookbook-retry]');

  async function pollCookbookDownload(row, ollamaModel, pullId) {
    const status = row.querySelector('[data-cookbook-status]');
    for (;;) {
      await new Promise((resolve) => setTimeout(resolve, 3000));
      if (!wrap.isConnected || !row.isConnected) return;
      try {
        const { status: pullStatus, detail } = await (await apiGet(`/models/ollama/pulls/${encodeURIComponent(pullId)}`)).json();
        if (pullStatus === 'success') {
          status.textContent = `${ollamaModel} downloaded.`;
          return;
        }
        if (pullStatus === 'error') {
          status.textContent = `Could not download ${ollamaModel}. ${detail || ''}`;
          return;
        }
        status.textContent = `Downloading ${ollamaModel}…${detail ? ` ${detail}` : ''}`;
      } catch (error) {
        status.textContent = `Could not check the download for ${ollamaModel}. ${error.message}`;
        return;
      }
    }
  }

  async function cookbookDownload(row, ollamaModel) {
    const status = row.querySelector('[data-cookbook-status]');
    const dlBtn = row.querySelector('[data-cookbook-download]');
    if (dlBtn.getAttribute('aria-disabled') === 'true') return;
    dlBtn.setAttribute('aria-disabled', 'true');
    status.textContent = `Starting download for ${ollamaModel}…`;
    try {
      const { id } = await (await apiPost('/models/ollama/pull', { model: ollamaModel })).json();
      if (!id) throw new Error('The server did not return a download identifier.');
      await pollCookbookDownload(row, ollamaModel, id);
    } catch (error) {
      status.textContent = `Could not download ${ollamaModel}. ${error.message}`;
    } finally {
      dlBtn.removeAttribute('aria-disabled');
    }
  }

  async function cookbookServe(row, ollamaModel) {
    const status = row.querySelector('[data-cookbook-status]');
    const serveBtn = row.querySelector('[data-cookbook-serve]');
    if (serveBtn.getAttribute('aria-disabled') === 'true') return;
    serveBtn.setAttribute('aria-disabled', 'true');
    status.textContent = `Testing ${ollamaModel}…`;
    try {
      const { tok_per_s, ttft_s } = await (await apiPost('/models/benchmark', {
        model_id: `ollama::${ollamaModel}`,
      })).json();
      status.textContent = `${ollamaModel} is served: ${tok_per_s} tokens/s · first text ${ttft_s}s.`;
    } catch (error) {
      status.textContent = `Could not serve ${ollamaModel}. ${error.message}`;
    } finally {
      serveBtn.removeAttribute('aria-disabled');
    }
  }

  async function cookbookServeEngine(row, engine) {
    const status = row.querySelector('[data-cookbook-status]');
    status.textContent = `Testing ${engine}…`;
    try {
      const data = await (await apiPost(`/models/${engine}/serve`, {})).json();
      status.textContent = `${data.label} is serving ${data.model}: ${data.reply}`;
    } catch (error) {
      status.textContent = `Could not serve via ${engine}. ${error.message}`;
    }
  }

  cookbookOut.addEventListener('click', (event) => {
    const engineBtn = event.target.closest('[data-cookbook-serve-engine]');
    if (engineBtn) {
      cookbookServeEngine(engineBtn.closest('[data-cookbook-row]'), engineBtn.dataset.cookbookServeEngine);
      return;
    }
    const dl = event.target.closest('[data-cookbook-download]');
    if (dl) {
      cookbookDownload(dl.closest('[data-cookbook-row]'), dl.dataset.cookbookDownload);
      return;
    }
    const serve = event.target.closest('[data-cookbook-serve]');
    if (serve) cookbookServe(serve.closest('[data-cookbook-row]'), serve.dataset.cookbookServe);
  });

  async function loadCookbook() {
    if (cookbookRetry.getAttribute('aria-disabled') === 'true') return;
    cookbookRetry.setAttribute('aria-disabled', 'true');
    cookbookStatus.textContent = 'Loading cookbook…';
    try {
      const data = await (await apiGet('/models/recommend')).json();
      if (!wrap.isConnected) return;
      const rows = data.recommendations || [];
      cookbookStatus.textContent = rows.length
        ? `Found ${rows.length} recommended local models.`
        : 'No models match those filters.';
      cookbookOut.innerHTML = rows.length ? renderCookbookRows(rows) : '';
      cookbookRetry.hidden = true;
    } catch (error) {
      if (wrap.isConnected) {
        cookbookStatus.textContent = `Could not load the cookbook. ${error.message}`;
        cookbookRetry.hidden = false;
      }
    } finally {
      cookbookRetry.removeAttribute('aria-disabled');
    }
  }
  cookbookRetry.addEventListener('click', loadCookbook);
  loadCookbook();

  // P3-19: score the configured providers' live models against this
  // machine. Advisory only — nothing here changes routing.
  const providersBtn = wrap.querySelector('[data-fit-providers]');
  const providersStatus = wrap.querySelector('[data-fit-providers-status]');
  const providersOut = wrap.querySelector('[data-fit-providers-out]');
  let scoringProviders = false;
  providersBtn.addEventListener('click', async () => {
    if (scoringProviders) return;
    scoringProviders = true;
    providersStatus.textContent = 'Scoring your providers’ models…';
    try {
      const data = await (await apiGet('/models/advisor/providers')).json();
      const rows = data.models || [];
      const ollama = data.local_providers?.ollama;
      const localNote = ollama?.reachable
        ? `Local Ollama is reachable (${ollama.models} model(s) installed).`
        : 'Local Ollama is not reachable — benchmarks are unavailable until it is running.';
      providersStatus.textContent = rows.length
        ? `${rows.length} model(s) from your providers. ${localNote}`
        : `No models from linked providers. ${localNote}`;
      providersOut.innerHTML = rows.length ? renderProviderRows(rows) : '';
    } catch (error) {
      providersStatus.textContent = `Could not score your providers’ models. ${error.message}`;
    } finally {
      scoringProviders = false;
    }
  });
  benchmarkForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (benchmarking) return;
    const submitted = { model: benchmarkModel.value.trim(), allowRemote: allowRemote.checked };
    benchmarking = true;
    syncActions();
    benchmarkStatus.textContent = `Benchmarking ${submitted.model || 'the default model'}…`;
    try {
      const { model_id, ttft_s, tok_per_s, tokens, token_source_note, token_source } =
        await (await apiPost('/models/benchmark', {
          model_id: submitted.model || null, allow_remote: submitted.allowRemote,
        })).json();
      benchmarkDraftSaved = submitted;
      benchmarkStatus.textContent = `${model_id} · First text ${ttft_s}s · ${tok_per_s} tokens/s · ${tokens} tokens (${token_source_note || token_source})`;
    } catch (error) {
      benchmarkStatus.textContent = `Could not benchmark the model. ${error.message}`;
    } finally {
      benchmarking = false;
      syncActions();
    }
  });

  async function pollDownload(action) {
    if (!action?.id || action !== modelAction || action.polling || !wrap.isConnected) return;
    if (wrap.closest('.hidden, [hidden]')) {
      setTimeout(() => pollDownload(action), 3000);
      return;
    }
    action.polling = true;
    pullRetry.setAttribute('aria-disabled', 'true');
    try {
      const { status, detail } = await (await apiGet(`/models/ollama/pulls/${encodeURIComponent(action.id)}`)).json();
      if (document.activeElement === pullRetry) pull.focus();
      pullRetry.hidden = true;
      if (status === 'success') {
        savedOllamaModel = action.model;
        modelAction = null;
        ollamaStatus.textContent = `${action.model} downloaded.`;
      } else if (status === 'error') {
        modelAction = null;
        ollamaStatus.textContent = `Could not download ${action.model}. ${detail || ''}`;
      } else {
        ollamaStatus.textContent = `Downloading ${action.model}…${detail ? ` ${detail}` : ''}`;
        setTimeout(() => pollDownload(action), 3000);
      }
    } catch (error) {
      ollamaStatus.textContent = `Could not check the download for ${action.model}. ${error.message}`;
      if (error.status === 404) {
        if (document.activeElement === pullRetry) pull.focus();
        modelAction = null;
        pullRetry.hidden = true;
      } else {
        pullRetry.hidden = false;
      }
    } finally {
      action.polling = false;
      pullRetry.removeAttribute('aria-disabled');
      syncActions();
    }
  }

  async function changeLocalModel(deleting) {
    if (modelAction) return;
    const model = ollamaModel.value.trim();
    if (!model) {
      ollamaStatus.textContent = 'Enter an Ollama model name.';
      ollamaModel.focus();
      return;
    }
    if (deleting) {
      const approvedDelete = await showConfirmDialog({
        title: `Delete the installed Ollama model ${model}?`,
        message: 'This model will be permanently removed from Ollama.',
        confirmLabel: 'Delete',
      });
      if (!approvedDelete) return;
    }
    modelAction = { model };
    syncActions();
    ollamaStatus.textContent = deleting ? `Deleting ${model}…` : `Starting download for ${model}…`;
    try {
      if (deleting) {
        await apiDelete(`/models/ollama/${encodeURIComponent(model)}`);
        savedOllamaModel = model;
        ollamaStatus.textContent = `Deleted ${model}.`;
        modelAction = null;
      } else {
        const { id } = await (await apiPost('/models/ollama/pull', { model })).json();
        if (!id) throw new Error('The server did not return a download identifier.');
        modelAction.id = id;
        pollDownload(modelAction);
      }
    } catch (error) {
      modelAction = null;
      ollamaStatus.textContent = `Could not ${deleting ? 'delete' : 'download'} ${model}. ${error.message}`;
    } finally {
      syncActions();
    }
  }

  pull.addEventListener('click', () => changeLocalModel(false));
  remove.addEventListener('click', () => changeLocalModel(true));
  pullRetry.addEventListener('click', () => pollDownload(modelAction));
  syncActions();
}
