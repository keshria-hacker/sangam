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
import { apiFetch, apiGet, apiPost, apiDelete } from '../../shared/http.js';
import { escapeHtml, setWorkspaceDraftStatus, syncRovingTabStops, plural } from '../../shared/utils.js';
import { showConfirmDialog } from '../../shared/confirm.js';

// P38-AUTO-AGENT: one idempotency key per user intent, scoped to
// the exact form content, kept only while the outcome is unknown
// (network failure, 409 still running) and rotated after a
// definitive answer — a deliberate re-run still runs, a lost
// response retried by hand re-shows the original instead of
// spending again. Copied per lazy module (learn.js precedent).
const intentKeys = new Map();
function intentKey(slot, scope) {
  const current = intentKeys.get(slot);
  if (!current || current.scope !== scope) {
    intentKeys.set(slot, { scope, key: globalThis.crypto?.randomUUID?.()
      || `k-${Date.now()}-${Math.random().toString(36).slice(2)}` });
  }
  return intentKeys.get(slot).key;
}
function intentSettled(slot, err) {
  if (!err || (err?.status && err.status !== 409)) intentKeys.delete(slot);
}


function renderRows(recs) {
  return `<div class="fit-ranked">${recs.map((r) => `
    <div class="fit-row">
      <strong>${escapeHtml(r.name)}</strong>
      <span>${escapeHtml(r.quant)} · ${escapeHtml(String(r.est_memory_gb))} GB est.</span>
      <span class="fit-label ${r.fits ? 'fit-ok' : 'fit-no'}">${escapeHtml(r.fits_label)}</span>
      <span>speed: ${escapeHtml(r.speed_class)} · quality: ${escapeHtml(r.quality_class)} · context: ${escapeHtml(String(r.context))}</span>
      ${r.bottleneck && r.bottleneck !== 'none' ? `<span>bottleneck: ${escapeHtml(r.bottleneck)}</span>` : ''}
      ${r.runnable === false ? '<span>Search-matching model (embeddings) — it cannot chat.</span>' : ''}
      ${r.license ? `<span>Licence: ${escapeHtml(r.license)}</span>` : ''}
      ${r.recommended_quant ? `<span>Best quant that fits: ${escapeHtml(r.recommended_quant)} · fastest: ${escapeHtml(r.fastest_quant || '')}</span>` : ''}
      ${r.fits_multi_gpu ? '<span>Fits split across multiple GPUs.</span>' : ''}
    </div>`).join('')}</div>`;
}

function renderProviderRows(models) {
  return `<div class="fit-ranked">${models.map((m) => `
    <div class="fit-row">
      <strong>${escapeHtml(m.name)}</strong>
      <span>${escapeHtml(m.provider_label || m.provider)}${m.local === true ? ' · local' : m.local === false ? ' · cloud' : ' · via gateway'}</span>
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
      ${r.runnable === false ? '<span>Search-matching model (embeddings) — it cannot chat.</span>'
        : r.ollama_model
          ? `<button class="btn-secondary btn-sm" type="button" data-fit-action data-cookbook-download="${escapeHtml(r.ollama_model)}" data-cookbook-fits="${r.fits ? '1' : ''}" data-cookbook-name="${escapeHtml(r.name)}" data-cookbook-est="${escapeHtml(String(r.est_memory_gb))}" aria-label="Download ${escapeHtml(r.name)}">Download</button>
             <button class="btn-secondary btn-sm" type="button" data-fit-action data-cookbook-serve="${escapeHtml(r.ollama_model)}" aria-label="Serve &amp; test: ${escapeHtml(r.name)}">Serve &amp; test</button>
             <button class="btn-secondary btn-sm" type="button" data-fit-action data-cookbook-serve-engine="lm-studio" aria-label="Serve ${escapeHtml(r.name)} with LM Studio">LM Studio</button>
             <button class="btn-secondary btn-sm" type="button" data-fit-action data-cookbook-serve-engine="vllm" aria-label="Serve ${escapeHtml(r.name)} with vLLM">vLLM</button>`
          : '<span>No one-click download for this model.</span>'}
      <span role="status" data-cookbook-status></span>
    </div>`).join('')}</div>`;
}

// P7-16: local engine rows with per-model fit marks, cross-engine
// linked duplicates, HF quant rows, and downloaded GGUF files.
function fitMarkLabel(fit) {
  if (!fit) return '';
  const marks = {
    fits_gpu: 'Fits in VRAM', fits_unified: 'Fits in unified memory', fits_multi_gpu: 'Fits split across GPUs',
    cpu_offload: 'Runs partly on CPU', fits_ram_cpu: 'Fits in RAM (CPU)',
    too_big: 'Too big for this machine', unknown: 'Fit unknown',
  };
  return marks[fit.mark] || fit.mark;
}

function renderEngineRows(engines) {
  return `<div class="fit-ranked">${Object.values(engines).map((e) => `
    <div class="fit-row">
      <strong>${escapeHtml(e.label)}</strong>
      <span class="fit-label ${e.reachable ? 'fit-ok' : 'fit-no'}">${escapeHtml(e.reachable ? `Reachable · ${plural(e.model_count, 'model')}` : e.status.replaceAll('_', ' '))}</span>
      ${e.base_url ? `<span>${escapeHtml(e.base_url)}</span>` : ''}
      ${e.reachable ? (e.models || []).map((m) => `
        <span>${escapeHtml(m.id)} — ${escapeHtml(fitMarkLabel(m.fit))}${m.fit?.est_memory_gb != null ? ` · ~${escapeHtml(String(m.fit.est_memory_gb))} GB` : ''}${m.fit?.notice ? ` · ${escapeHtml(m.fit.notice)}` : ''}</span>`).join('')
        : `<span>${escapeHtml(e.error || e.hint || '')}</span>`}
    </div>`).join('')}</div>`;
}

function renderLinkedRows(linked) {
  if (!linked.length) return '';
  return `<div class="fit-ranked">${linked.map((g) => `
    <div class="fit-row">
      <strong>Linked: ${escapeHtml(g.display_name)}</strong>
      <span>${escapeHtml(g.note)}</span>
      ${g.duplicate_bytes ? `<span>Duplicate copies hold ~${escapeHtml((g.duplicate_bytes / 1e9).toFixed(2))} GB beyond the smallest copy.</span>` : ''}
    </div>`).join('')}</div>`;
}

function renderHfRows(data) {
  const licence = data.license
    ? `<p class="settings-hint">Licence: ${escapeHtml(data.license)} — ${escapeHtml(data.license_note || '')}</p>`
    : `<p class="settings-hint">${escapeHtml(data.license_note || '')}</p>`;
  return licence + `<div class="fit-ranked">${(data.files || []).map((f) => `
    <div class="fit-row" data-hf-row="${escapeHtml(f.filename)}">
      <strong>${escapeHtml(f.filename)}</strong>
      ${f.size_bytes ? `<span>${escapeHtml((f.size_bytes / 1e9).toFixed(2))} GB</span>` : '<span>size unknown</span>'}
      <span class="fit-label ${f.fit.mark.startsWith('fits') ? 'fit-ok' : 'fit-no'}">${escapeHtml(fitMarkLabel(f.fit))}</span>
      ${data.recommended_filename === f.filename ? '<span>Recommended for this machine</span>' : ''}
      ${f.fit.notice ? `<span>${escapeHtml(f.fit.notice)}</span>` : ''}
      <button class="btn-secondary btn-sm" type="button" data-fit-action data-hf-download="${escapeHtml(f.filename)}" data-hf-mark="${escapeHtml(f.fit.mark)}" data-hf-size="${escapeHtml(String(f.size_bytes || ''))}" data-hf-notice="${escapeHtml(f.fit.notice || '')}" aria-label="Download ${escapeHtml(f.filename)}">Download</button>
      <span role="status" data-hf-row-status></span>
    </div>`).join('')}</div>`;
}

export function renderModelFitSection(container) {
  const wrap = document.createElement('div');
  wrap.className = 'sp-custom-section fit-section';
  wrap.innerHTML = `
    <h3 class="sp-section-title"><i class="fa-solid fa-microchip" aria-hidden="true"></i> Models for this computer</h3>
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
            <option value="embeddings">Search matching (embeddings)</option>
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
      <h3 class="sp-section-title"><i class="fa-solid fa-book-open" aria-hidden="true"></i> Recommended for this computer</h3>
      <p class="settings-hint">Recommended local models for this machine, with fit status. These run through Ollama, a free app on this computer — if it is not installed yet, get it from ollama.com/download and open it once. Download installs the model into Ollama; Serve &amp; test proves the installed model answers. LM Studio / vLLM buttons prove those local servers answer with their loaded model. A server that is not running says so honestly instead of pretending to succeed.</p>
      <p role="status" data-fit-cookbook-status></p>
      <div data-fit-cookbook-out></div>
      <button class="btn-secondary btn-sm" type="button" data-fit-cookbook-retry hidden>Retry recommendations</button>
      <hr>
      <h3 class="sp-section-title"><i class="fa-solid fa-server" aria-hidden="true"></i> Servers on this computer</h3>
      <p class="settings-hint">Detect local model servers (inference servers) you already run (Ollama, LM Studio, llama.cpp, vLLM, Jan, GPT4All, KoboldCpp, text-generation-webui, LocalAI, MLX on Apple Silicon). Sangam bundles and installs no engine; a server that is not running says so honestly. Models carry fit marks for this machine, including a “runs partly on CPU” notice, and the same model served by several engines is linked.</p>
      <div class="fit-form">
        <button class="btn-secondary btn-sm" type="button" data-fit-engines>Detect local servers</button>
      </div>
      <p role="status" data-fit-engines-status></p>
      <div data-fit-engines-out></div>
      <div data-fit-linked-out></div>
      <details>
        <summary>Plan a purchase (what-if) and storage</summary>
        <p class="settings-hint">Simulate hardware you do not own yet — estimates for planning, clearly labelled simulated. Storage shows what local models hold and what duplicates waste.</p>
        <form class="fit-form" data-fit-whatif-form>
          <label>RAM (GB)
            <input class="provider-key-input" type="number" data-fit-whatif-ram value="32" min="1" max="4096">
          </label>
          <label>VRAM per GPU (GB, 0 = none)
            <input class="provider-key-input" type="number" data-fit-whatif-vram value="16" min="0" max="1024">
          </label>
          <label>GPUs
            <input class="provider-key-input" type="number" data-fit-whatif-gpus value="1" min="0" max="16">
          </label>
          <button class="btn-secondary btn-sm" type="submit">Simulate</button>
          <button class="btn-secondary btn-sm" type="button" data-fit-storage>Storage plan</button>
        </form>
        <p role="status" data-fit-whatif-status></p>
        <div data-fit-whatif-out></div>
      </details>
      <form class="fit-form" data-fit-hf-form>
        <label>Hugging Face GGUF repo (owner/name)
          <input class="provider-key-input" type="text" data-fit-hf-repo placeholder="bartowski/Llama-3.1-8B-Instruct-GGUF" maxlength="300">
        </label>
        <button class="btn-secondary btn-sm" type="submit" data-fit-hf-inspect>Inspect quants</button>
      </form>
      <p class="settings-hint">Inspecting downloads nothing. Each quant shows its size and fit mark; downloading asks for confirmation first, resumes if interrupted, and verifies the file.</p>
      <p role="status" data-fit-hf-status></p>
      <div data-fit-hf-out></div>
      <div data-fit-local-files></div>
      <div class="fit-form">
        <label>llama.cpp model file (downloaded name or full .gguf path)
          <input class="provider-key-input" type="text" data-fit-llama-model maxlength="1000">
        </label>
        <label>Port
          <input class="provider-key-input" type="number" data-fit-llama-port value="8080" min="1024" max="65535">
        </label>
        <button class="btn-secondary btn-sm" type="button" data-fit-llama-start>Start llama.cpp server</button>
        <button class="btn-secondary btn-sm" type="button" data-fit-llama-stop aria-label="Stop the local model server">Stop</button>
        <button class="btn-secondary btn-sm" type="button" data-fit-llama-logs-btn>Logs</button>
      </div>
      <p role="status" data-fit-llama-status></p>
      <pre data-fit-llama-logs hidden></pre>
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
        <button class="btn-secondary btn-sm hub-danger" type="button" data-fit-delete>Delete model</button>
      </div>
      <details>
        <summary>Copy or customise a local model</summary>
        <p class="settings-hint">Copy the model above under a new name, or create your
        own version of it with a system prompt and temperature. The original stays untouched.</p>
        <div class="fit-form">
          <label>New model name
            <input class="provider-key-input" type="text" data-fit-ollama-new-name placeholder="my-llama" maxlength="200">
          </label>
          <label>System prompt (optional, for Create)
            <input class="provider-key-input" type="text" data-fit-ollama-system placeholder="You are a terse assistant." maxlength="2000">
          </label>
          <label>Temperature (optional, 0–2)
            <input class="provider-key-input" type="number" data-fit-ollama-temp min="0" max="2" step="0.1" placeholder="0.7">
          </label>
          <button class="btn-secondary btn-sm" type="button" data-fit-copy>Copy model</button>
          <button class="btn-secondary btn-sm" type="button" data-fit-create>Create my version</button>
        </div>
      </details>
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
    // RAS judge: guard before the confirm — a double-click
    // opened two confirms and could start two downloads.
    dlBtn.setAttribute('aria-disabled', 'true');
    // RL-B: a model marked "does not fit" downloaded with one
    // click and no warning — a beginner could pull tens of GB
    // that can never run here. Confirm first, in plain words;
    // downloading anyway stays possible (another machine, later
    // upgrade), it just cannot happen by accident.
    if (!dlBtn.dataset.cookbookFits) {
      const approved = await showConfirmDialog({
        title: `${dlBtn.dataset.cookbookName} does not fit this computer`,
        message: `It needs about ${dlBtn.dataset.cookbookEst} GB of memory, more than this computer has for it, so it will not run here even after downloading. Download it anyway?`,
        confirmLabel: 'Download anyway',
        danger: false,
      });
      if (!approved) {
        dlBtn.removeAttribute('aria-disabled');
        status.textContent = 'Download cancelled — pick a model marked "fits on this machine" to chat locally.';
        return;
      }
    }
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
      const slot = `cookbook-${ollamaModel}`;
      const data = await (await apiPost('/models/benchmark', {
        model_id: `ollama::${ollamaModel}`,
        idempotency_key: intentKey(slot, ollamaModel),
      })).json();
      intentSettled(slot);
      const { tok_per_s, ttft_s } = data;
      status.textContent = `${ollamaModel} is served: ${tok_per_s} tokens/s · first text ${ttft_s}s.`;
    } catch (error) {
      intentSettled(`cookbook-${ollamaModel}`, error);
      status.textContent = `Could not serve ${ollamaModel}. ${error.message}`;
    } finally {
      serveBtn.removeAttribute('aria-disabled');
    }
  }

  async function cookbookServeEngine(row, engine, label) {
    const status = row.querySelector('[data-cookbook-status]');
    status.textContent = `Testing ${label}…`;
    try {
      const data = await (await apiPost(`/models/${engine}/serve`, {})).json();
      status.textContent = `${data.label} is serving ${data.model}: ${data.reply}`;
    } catch (error) {
      status.textContent = `Could not serve with ${label}. ${error.message}`;
    }
  }

  cookbookOut.addEventListener('click', (event) => {
    const engineBtn = event.target.closest('[data-cookbook-serve-engine]');
    if (engineBtn) {
      cookbookServeEngine(engineBtn.closest('[data-cookbook-row]'), engineBtn.dataset.cookbookServeEngine, engineBtn.textContent.trim());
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
      syncRovingTabStops(cookbookOut, '[data-fit-action]');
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
        ? `Local Ollama is reachable (${plural(ollama.models, 'model')} installed).`
        : 'Local Ollama is not reachable — benchmarks are unavailable until it is running.';
      providersStatus.textContent = rows.length
        ? `${plural(rows.length, 'model')} from your providers. ${localNote}`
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
      const data = await (await apiPost('/models/benchmark', {
        model_id: submitted.model || null, allow_remote: submitted.allowRemote,
        idempotency_key: intentKey('benchmark', JSON.stringify(submitted)),
      })).json();
      intentSettled('benchmark');
      const { model_id, ttft_s, tok_per_s, tokens, token_source_note, token_source } = data;
      if (data.deduplicated && data.detail) benchmarkStatus.textContent = data.detail;
      benchmarkDraftSaved = submitted;
      benchmarkStatus.textContent = `${model_id} · First text ${ttft_s}s · ${tok_per_s} tokens/s · ${tokens} tokens (${token_source_note || token_source})`;
    } catch (error) {
      intentSettled('benchmark', error);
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
      // FIX50-D: conditional 3 s poll — unchanged is 304/0 B and
      // the downloading line simply stays, cadence unchanged.
      const res = await apiFetch(`/models/ollama/pulls/${encodeURIComponent(action.id)}`, {
        headers: action.etag ? { 'X-Sangam-If-None-Match': action.etag } : {},
      });
      if (res.status === 304) {
        setTimeout(() => pollDownload(action), 3000);
        return;
      }
      action.etag = res.headers.get('etag') || action.etag;
      const { status, detail } = await res.json();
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
      // RAZ-D: guard before the confirm — a double-click
      // opened two delete confirms and could delete twice;
      // and a name changed while deciding deleted the
      // earlier model unnamed.
      modelAction = { model };
      syncActions();
      const approvedDelete = await showConfirmDialog({
        title: `Delete the installed Ollama model ${model}?`,
        message: 'This model will be permanently removed from Ollama.',
        confirmLabel: 'Delete',
      });
      if (!approvedDelete) {
        modelAction = null;
        syncActions();
        return;
      }
      if (ollamaModel.value.trim() !== model) {
        modelAction = null;
        syncActions();
        ollamaStatus.textContent = `The model name changed while you were deciding, so the earlier model ${model} was not deleted. Press Delete again for the name now in the box.`;
        return;
      }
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

  // P7-16: local engines detect + HF quant download + llama.cpp
  // lifecycle. Downloads are confirm-first and fit-checked by the
  // backend too; the confirm text carries the fit notice so CPU
  // offload / too-big overrides are explicit user decisions.
  const enginesBtn = wrap.querySelector('[data-fit-engines]');
  const enginesStatus = wrap.querySelector('[data-fit-engines-status]');
  const enginesOut = wrap.querySelector('[data-fit-engines-out]');
  const linkedOut = wrap.querySelector('[data-fit-linked-out]');
  const hfForm = wrap.querySelector('[data-fit-hf-form]');
  const hfRepo = wrap.querySelector('[data-fit-hf-repo]');
  const hfStatus = wrap.querySelector('[data-fit-hf-status]');
  const hfOut = wrap.querySelector('[data-fit-hf-out]');
  const localFilesOut = wrap.querySelector('[data-fit-local-files]');
  const llamaModel = wrap.querySelector('[data-fit-llama-model]');
  const llamaPort = wrap.querySelector('[data-fit-llama-port]');
  const llamaStatus = wrap.querySelector('[data-fit-llama-status]');
  const llamaLogs = wrap.querySelector('[data-fit-llama-logs]');
  let hfRepoInspected = '';

  async function loadLocalFiles() {
    try {
      const data = await (await apiGet('/models/local-files')).json();
      const files = data.files || [];
      localFilesOut.innerHTML = files.length
        ? `<div class="fit-ranked">${files.map((f) => `
            <div class="fit-row"><strong>${escapeHtml(f.filename)}</strong>
            <span>${escapeHtml((f.size_bytes / 1e9).toFixed(2))} GB · ${escapeHtml(fitMarkLabel(f.fit))}</span>
            <button class="btn-secondary btn-sm" type="button" data-llama-use="${escapeHtml(f.filename)}">Use with llama.cpp</button></div>`).join('')}</div>`
        : '';
    } catch { localFilesOut.innerHTML = ''; }
  }
  localFilesOut.addEventListener('click', (event) => {
    const btn = event.target.closest('[data-llama-use]');
    if (btn) { llamaModel.value = btn.dataset.llamaUse; llamaModel.focus(); }
  });

  async function loadLlamaStatus() {
    try {
      const s = await (await apiGet('/models/llama-cpp/status')).json();
      llamaStatus.textContent = !s.available
        ? `llama.cpp server: ${s.binary_reason}`
        : s.running
          ? `llama.cpp server running (${s.health || 'checking'}) at ${s.base_url} with ${s.model_path}.`
          : `llama.cpp binary ready (${s.binary}); no server started by Sangam is running.`;
    } catch (error) {
      llamaStatus.textContent = `Could not check llama.cpp status. ${error.message}`;
    }
  }

  enginesBtn.addEventListener('click', async () => {
    enginesStatus.textContent = 'Probing local engines…';
    try {
      const data = await (await apiGet('/models/local-engines')).json();
      enginesStatus.textContent = `${data.reachable_count} of ${data.probed_count} local engines reachable. ${data.note}`;
      enginesOut.innerHTML = renderEngineRows(data.engines || {});
      linkedOut.innerHTML = renderLinkedRows(data.linked_models || []);
    } catch (error) {
      enginesStatus.textContent = `Could not detect local engines. ${error.message}`;
    }
    loadLocalFiles();
    loadLlamaStatus();
  });

  hfForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const repo = hfRepo.value.trim();
    if (!repo) { hfStatus.textContent = 'Enter a repo as owner/name.'; hfRepo.focus(); return; }
    hfStatus.textContent = `Inspecting ${repo} (nothing downloads)…`;
    try {
      const data = await (await apiPost('/models/hf/inspect', { repo })).json();
      hfRepoInspected = data.repo;
      hfStatus.textContent = data.files.length
        ? `${plural(data.files.length, 'GGUF quant')} in ${data.repo}. ${data.note}`
        : data.note;
      hfOut.innerHTML = renderHfRows(data);
      syncRovingTabStops(hfOut, '[data-fit-action]');
    } catch (error) {
      hfStatus.textContent = `Could not inspect ${repo}. ${error.message}`;
      hfOut.innerHTML = '';
    }
  });

  async function pollHfDownload(row, jobId, filename) {
    const status = row.querySelector('[data-hf-row-status]');
    for (;;) {
      await new Promise((resolve) => setTimeout(resolve, 2000));
      if (!wrap.isConnected || !row.isConnected) return;
      try {
        const job = await (await apiGet(`/models/hf/downloads/${encodeURIComponent(jobId)}`)).json();
        if (job.status === 'success') {
          status.textContent = `${filename} downloaded and verified.`;
          loadLocalFiles();
          return;
        }
        if (job.status === 'error' || job.status === 'cancelled') {
          status.textContent = `Download ${job.status}. ${job.detail || ''}`;
          return;
        }
        const pct = job.bytes_total ? ` ${Math.round(100 * job.bytes_done / job.bytes_total)}%` : '';
        status.textContent = `Downloading ${filename}…${pct}`;
      } catch (error) {
        status.textContent = `Could not check the download. ${error.message}`;
        return;
      }
    }
  }

  hfOut.addEventListener('click', async (event) => {
    const btn = event.target.closest('[data-hf-download]');
    if (!btn || btn.getAttribute('aria-disabled') === 'true') return;
    const { hfDownload: filename, hfMark: mark, hfSize: size, hfNotice: notice } = btn.dataset;
    const sizeText = size ? `${(Number(size) / 1e9).toFixed(2)} GB` : 'unknown size';
    // RAS judge: guard before the confirm (double-click).
    btn.setAttribute('aria-disabled', 'true');
    const approved = await showConfirmDialog({
      title: `Download ${filename} (${sizeText})?`,
      message: `${notice || ''} The file downloads to Sangam's local models folder, resumes if interrupted, and is verified before use.`,
      confirmLabel: mark === 'too_big' ? 'Download anyway' : 'Download',
      danger: false,
    });
    if (!approved) { btn.removeAttribute('aria-disabled'); return; }
    const row = btn.closest('[data-hf-row]');
    const status = row.querySelector('[data-hf-row-status]');
    status.textContent = `Starting download for ${filename}…`;
    try {
      const job = await (await apiPost('/models/hf/download', {
        repo: hfRepoInspected || hfRepo.value.trim(),
        filename,
        confirm_download: true,
        acknowledge_offload: mark === 'cpu_offload' || mark === 'fits_ram_cpu',
        force: mark === 'too_big',
      })).json();
      await pollHfDownload(row, job.id, filename);
    } catch (error) {
      status.textContent = `Could not download ${filename}. ${error.message}`;
    } finally {
      btn.removeAttribute('aria-disabled');
    }
  });

  wrap.querySelector('[data-fit-llama-start]').addEventListener('click', async () => {
    const model = llamaModel.value.trim();
    if (!model) { llamaStatus.textContent = 'Enter a downloaded filename or a .gguf path.'; llamaModel.focus(); return; }
    llamaStatus.textContent = 'Starting llama.cpp server…';
    try {
      const body = model.includes('/') || model.includes('\\')
        ? { model_path: model, port: llamaPort.valueAsNumber || 8080 }
        : { filename: model, port: llamaPort.valueAsNumber || 8080 };
      const s = await (await apiPost('/models/llama-cpp/start', body)).json();
      llamaStatus.textContent = `llama.cpp server ${s.health} at ${s.base_url} with ${s.model_path}.`;
    } catch (error) {
      llamaStatus.textContent = `Could not start llama.cpp server. ${error.message}`;
    }
  });
  wrap.querySelector('[data-fit-llama-stop]').addEventListener('click', async () => {
    try {
      const s = await (await apiPost('/models/llama-cpp/stop', {})).json();
      llamaStatus.textContent = s.stopped ? 'llama.cpp server stopped.' : (s.note || 'Nothing to stop.');
    } catch (error) {
      llamaStatus.textContent = `Could not stop llama.cpp server. ${error.message}`;
    }
  });
  wrap.querySelector('[data-fit-llama-logs-btn]').addEventListener('click', async () => {
    try {
      const data = await (await apiGet('/models/llama-cpp/logs?lines=100')).json();
      llamaLogs.hidden = false;
      llamaLogs.textContent = (data.logs || []).join('\n') || 'No logs yet.';
    } catch (error) {
      llamaStatus.textContent = `Could not load llama.cpp logs. ${error.message}`;
    }
  });
  loadLocalFiles();
  loadLlamaStatus();

  // P8-EXT-1: copy / create-from-existing (progressive disclosure above).
  async function copyOrCreateLocalModel(create) {
    if (modelAction) return;
    const source = ollamaModel.value.trim();
    const destination = wrap.querySelector('[data-fit-ollama-new-name]').value.trim();
    if (!source || !destination) {
      ollamaStatus.textContent = 'Enter the existing model above and a new model name.';
      return;
    }
    modelAction = { model: destination };
    syncActions();
    ollamaStatus.textContent = create ? `Creating ${destination} from ${source}…` : `Copying ${source} to ${destination}…`;
    try {
      if (create) {
        const system = wrap.querySelector('[data-fit-ollama-system]').value.trim();
        const tempRaw = wrap.querySelector('[data-fit-ollama-temp]').value;
        const parameters = tempRaw === '' ? {} : { temperature: Number(tempRaw) };
        const created = await (await apiPost('/models/ollama/create',
          { model: destination, from_model: source, system, parameters,
            idempotency_key: intentKey('ollama-create',
              JSON.stringify([destination, source, system, parameters])) })).json();
        intentSettled('ollama-create');
        ollamaStatus.textContent = created.deduplicated
          ? `Already created ${destination} — not created twice.`
          : `Created ${destination} from ${source}. It now appears in the model picker.`;
      } else {
        const copied = await (await apiPost('/models/ollama/copy',
          { source, destination,
            idempotency_key: intentKey('ollama-copy', `${source}->${destination}`) })).json();
        intentSettled('ollama-copy');
        ollamaStatus.textContent = copied.deduplicated
          ? `Already copied ${source} to ${destination} — not copied twice.`
          : `Copied ${source} to ${destination}.`;
      }
    } catch (error) {
      ollamaStatus.textContent = `Could not ${create ? 'create' : 'copy'} ${destination}. ${error.message}`;
    } finally {
      modelAction = null;
      syncActions();
    }
  }
  wrap.querySelector('[data-fit-copy]').addEventListener('click', () => copyOrCreateLocalModel(false));
  wrap.querySelector('[data-fit-create]').addEventListener('click', () => copyOrCreateLocalModel(true));
  pull.addEventListener('click', () => changeLocalModel(false));
  remove.addEventListener('click', () => changeLocalModel(true));
  pullRetry.addEventListener('click', () => pollDownload(modelAction));

  // P8-MISC-1 what-if + storage planner (plain, labelled simulated).
  const whatifForm = wrap.querySelector('[data-fit-whatif-form]');
  const whatifStatus = wrap.querySelector('[data-fit-whatif-status]');
  const whatifOut = wrap.querySelector('[data-fit-whatif-out]');
  whatifForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const ram = wrap.querySelector('[data-fit-whatif-ram]').valueAsNumber || null;
    const vram = wrap.querySelector('[data-fit-whatif-vram]').valueAsNumber || 0;
    const gpuCount = wrap.querySelector('[data-fit-whatif-gpus]').valueAsNumber || 0;
    const gpus = Array.from({ length: gpuCount }, (_, i) => (
      { name: `Simulated GPU ${i + 1}`, vram_gb: vram, backend: 'cuda' }));
    whatifStatus.textContent = 'Simulating…';
    try {
      const data = await (await apiPost('/models/what-if',
        { ram_gb: ram, gpus })).json();
      const rows = data.recommendations || [];
      whatifStatus.textContent =
        `Simulated hardware: ${rows.filter((r) => r.fits).length} of ${rows.length} models fit. Estimates only.`;
      whatifOut.innerHTML = rows.length
        ? (rows.length > 8 ? `<p class="settings-hint">Showing the first 8 of ${rows.length} models.</p>` : '')
          + renderRows(rows.slice(0, 8))
        : '';
    } catch (error) {
      whatifStatus.textContent = `Could not simulate. ${error.message}`;
    }
  });
  wrap.querySelector('[data-fit-storage]').addEventListener('click', async () => {
    whatifStatus.textContent = 'Checking storage…';
    try {
      const data = await (await apiGet('/models/storage-plan')).json();
      const gb = (bytes) => `${((bytes || 0) / 1e9).toFixed(2)} GB`;
      whatifStatus.textContent =
        `Local models hold ${gb(data.total_known_bytes)} known`
        + (data.duplicate_bytes ? `, duplicates waste ${gb(data.duplicate_bytes)}` : '')
        + (data.free_disk_bytes != null ? `, free disk ${gb(data.free_disk_bytes)}` : '')
        + `. ${data.note || ''}`;
      whatifOut.innerHTML = '';
    } catch (error) {
      whatifStatus.textContent = `Could not check storage. ${error.message}`;
    }
  });
  syncActions();
}
