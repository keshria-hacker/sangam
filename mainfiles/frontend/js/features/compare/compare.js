/**
 * Model Compare + Arena UI.
 *
 * - Pick 2–4 models, enter a prompt, watch side-by-side streaming responses.
 * - "Pick winner" on any model card records an Arena vote.
 * - Arena leaderboard (win rates) shown below.
 */
import { apiFetch, apiPost, parseSSE } from '../../shared/http.js';
import { startJob, finishJob } from '../../core/jobs.js';
import { showToast } from '../../shared/toast.js';
import { escapeHtml, setWorkspaceDraftStatus } from '../../shared/utils.js';
import { renderRichMarkdown } from '../../shared/markdown.js';
import { readModelCatalog } from '../models/models.js';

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

export async function renderCompareTab(bodyEl) {
  bodyEl.innerHTML = `
    <div class="compare-tab">
      <div class="compare-controls">
        <textarea id="cmpPrompt" rows="3" maxlength="8000" placeholder="Enter a prompt to compare across models…" aria-label="Compare prompt"></textarea>
        <div class="cmp-model-row">
          <div id="cmpModels" class="cmp-models"></div>
          <button class="btn-secondary btn-sm" id="cmpAddModel" type="button" disabled>+ Add model</button>
          <button class="btn-secondary btn-sm" data-cmp-reload type="button" hidden>Reload models</button>
        </div>
        <p class="settings-hint" data-cmp-catalog-status role="status"></p>
        <p class="settings-hint" data-cmp-recipients aria-live="polite" hidden></p>
        <div class="cmp-actions">
          <button class="btn-primary" id="cmpRun" type="button" disabled>Compare</button>
          <button class="btn-secondary hidden" id="cmpStop" type="button" aria-label="Stop comparing">Stop</button>
        </div>
        <label class="cmp-blind"><input type="checkbox" id="cmpBlind"> Blind comparison — hide model identities until after the vote</label>
      </div>
      <p id="cmpStatus" class="settings-hint" role="status"></p>
      <p class="settings-hint" data-cmp-stale role="status" hidden>Showing replies for the earlier prompt and model picks. Run Compare again for the words and models now chosen; any vote, synthesis or analysis below still belongs to the earlier run.</p>
      <p class="settings-hint" data-cmp-reply-cap>Replies are capped at 500 tokens for a fair comparison.</p>
      <p class="settings-hint" data-cmp-cost>Each model you pick is asked separately — a paid provider charges for each reply. Synthesis and review add one call each; analysis adds none.</p>
      <p class="settings-hint" data-cmp-vote-note hidden>An Arena vote records one pair of models and up to 500 characters of the prompt.</p>
      <div class="cmp-results hidden" id="cmpResults"></div>
      <div class="cmp-ensemble hidden" id="cmpEnsemble">
        <h4>Ensemble synthesis</h4>
        <p class="settings-hint">Combine the successful replies into one synthesised answer, with per-model attribution. This is one extra model call.</p>
        <div class="cmp-ensemble-row">
          <label>Synthesis model <select id="cmpSynthModel" aria-label="Synthesis model"></select></label>
          <button class="btn-secondary btn-sm" id="cmpSynth" type="button">Synthesise one answer</button>
        </div>
        <div id="cmpSynthOut" aria-live="polite"></div>
      </div>
      <div class="cmp-analysis hidden" id="cmpAnalysis">
        <h4>Comparative analysis</h4>
        <p class="settings-hint">A deterministic comparison of the successful replies — length, structure, shared and unique claims, disagreements, and cited sources. No model call; nothing is synthesised here.</p>
        <div class="cmp-ensemble-row">
          <button class="btn-secondary btn-sm" id="cmpAnalyze" type="button">Analyse the replies</button>
        </div>
        <div id="cmpAnalysisOut" aria-live="polite"></div>
      </div>
      <div class="cmp-arena">
        <h4>Arena Leaderboard</h4>
        <div id="cmpLeaderboard" tabindex="-1"><p class="cmp-muted">Loading…</p></div>
        <p class="settings-hint" data-cmp-blind-prefs role="status"></p>
        <button class="btn-secondary btn-sm" data-cmp-leaderboard-retry type="button" hidden>Retry leaderboard</button>
      </div>
    </div>`;

  const promptEl = bodyEl.querySelector('#cmpPrompt');
  const modelsEl = bodyEl.querySelector('#cmpModels');
  const addBtn = bodyEl.querySelector('#cmpAddModel');
  const runBtn = bodyEl.querySelector('#cmpRun');
  const stopBtn = bodyEl.querySelector('#cmpStop');
  const blindEl = bodyEl.querySelector('#cmpBlind');
  const ensembleEl = bodyEl.querySelector('#cmpEnsemble');
  const synthSelect = bodyEl.querySelector('#cmpSynthModel');
  const synthBtn = bodyEl.querySelector('#cmpSynth');
  const synthOut = bodyEl.querySelector('#cmpSynthOut');
  const analysisEl = bodyEl.querySelector('#cmpAnalysis');
  const analyzeBtn = bodyEl.querySelector('#cmpAnalyze');
  const analysisOut = bodyEl.querySelector('#cmpAnalysisOut');
  const resultsEl = bodyEl.querySelector('#cmpResults');
  const statusEl = bodyEl.querySelector('#cmpStatus');
  const root = bodyEl.querySelector('.compare-tab');
  const reload = root.querySelector('[data-cmp-reload]');
  const catalogStatus = root.querySelector('[data-cmp-catalog-status]');
  const recipientNote = root.querySelector('[data-cmp-recipients]');
  const voteNote = root.querySelector('[data-cmp-vote-note]');
  const retryBoard = root.querySelector('[data-cmp-leaderboard-retry]');
  const names = new Map();
  const labels = new Map();
  const providers = new Map();

  const selected = [];
  let abort = null;
  // SG-0388 (D-CR-13): one in-flight per-model retry at a time; a new
  // main run aborts it (runCompare below).
  let retryAbort = null;
  let catalogLoading = false;
  let catalogError = false;
  let catalogIncomplete = false;
  let catalogModels = [];
  let votePending = false;
  let boardRequest = 0;
  let submitted = '';
  // SG-0712 (blind compare, P3-35): the blind run is server-side —
  // the server shuffles the two models into letter slots and keeps
  // the mapping; the client never learns it until the vote, so no
  // model id can appear in the DOM before the reveal. `blindRunId`
  // is the server run id; `revealMap` (letter -> model id) arrives
  // with the vote response. SG-0713 (ensemble): `lastSynthesis`
  // holds the rendered synthesis so the attribution line can be
  // re-labelled on reveal. SG-0714 (review): `reviews` holds one
  // verdict + critique per reviewed model.
  let blind = false;
  let blindRunId = null;
  let revealMap = null;
  let revealed = false;
  let synthPending = false;
  let blindRunning = false;
  let runGeneration = 0;
  let lastSynthesis = null;
  const reviews = new Map();
  const blindLetters = ['A', 'B', 'C', 'D'];
  const displayLabel = (model) => (names.get(model) || model);
  // A token is a blind letter or a real model id. While blind and
  // unrevealed, letters stay letters and real ids are never shown;
  // after the reveal, letters resolve through the reveal map.
  const labelFor = (token) => {
    if (blindLetters.includes(token)) {
      if (blind && !revealed) return `Model ${token}`;
      const real = revealMap ? revealMap[token] : null;
      return real ? (names.get(real) || real) : `Model ${token}`;
    }
    return displayLabel(token);
  };
  // SG-0713/0714: the last completed run's data, so the ensemble and
  // review actions (wired once, at tab scope) can use the streamed
  // outputs without re-running any model.
  let currentRun = null;
  // P35-AUTO-AGENT: one idempotency key per user intent, scoped to
  // the exact form content, kept only while the outcome is unknown
  // (network failure status 0, a dropped stream, the 409
  // still-running answer) and rotated after a definitive answer or
  // a deliberate stop — a deliberate re-run still runs, a lost
  // response retried by hand re-shows the original comparison
  // instead of spending every leg again. The prompt draft is never
  // cleared by a run, so the retry is always one click away.
  const intentSlots = { compare: { current: null },
    synth: { current: null } };
  const reviewIntents = new Map();
  const retryIntents = new Map();
  const intentKey = (slot, scope) => {
    if (!slot.current || slot.current.scope !== scope) {
      slot.current = { scope, key: globalThis.crypto?.randomUUID?.()
        || `k-${Date.now()}-${Math.random().toString(36).slice(2)}` };
    }
    return slot.current.key;
  };
  const keepIntent = (err) => !err?.status || err.status === 409;
  const cardFor = (m) => resultsEl.querySelector(`[data-model="${CSS.escape(m)}"]`);

  function renderSynthModelOptions() {
    if (!currentRun) return;
    const current = synthSelect.value;
    synthSelect.innerHTML = '';
    // P3-35: while blind and unrevealed the picker offers letters
    // (the option VALUES are letters too — a real model id in the
    // DOM would defeat the blind run); after the reveal the run is
    // re-keyed to model ids and the picker offers real names. The
    // options iterate the successful keys, which are letters while
    // blind and model ids otherwise.
    for (const m of currentRun.successful) {
      synthSelect.add(new Option(labelFor(m), m));
    }
    if ([...synthSelect.options].some((o) => o.value === current)) synthSelect.value = current;
  }

  function renderSynthesis() {
    if (!lastSynthesis) return;
    synthOut.innerHTML = '';
    const attrEl = document.createElement('p');
    attrEl.className = 'settings-hint';
    attrEl.textContent = `Based on: ${lastSynthesis.sources.map((m) => labelFor(m)).join(', ')}.`;
    const body = document.createElement('div');
    body.className = 'cmp-synth-body';
    renderRichMarkdown(body, lastSynthesis.synthesis);
    synthOut.append(attrEl, body);
  }

  function renderReview(model) {
    const entry = reviews.get(model);
    const card = cardFor(model);
    if (!entry || !card) return;
    let block = card.querySelector('[data-review-block]');
    if (!block) {
      block = document.createElement('div');
      block.className = 'cmp-review';
      block.dataset.reviewBlock = '';
      card.append(block);
    }
    block.innerHTML = `
      <p><strong>Review by ${escapeHtml(displayLabel(entry.reviewer))} — Verdict: ${escapeHtml(entry.verdict)}</strong></p>
      <p>${escapeHtml(entry.critique)}</p>`;
  }

  // SG-0712: after a vote, identities come back everywhere they were
  // hidden — card headers, synthesis attribution, review headers, and
  // the synthesis-model picker. P3-35 (D-P335-14): the comparative
  // analysis only becomes available after the reveal — attributing
  // claims to specific models makes no sense while they are hidden.
  function refreshBlindLabels() {
    renderSynthesis();
    renderAnalysis();
    for (const model of reviews.keys()) renderReview(model);
    renderSynthModelOptions();
    if (blind && revealed && currentRun && currentRun.successful.size >= 2) {
      analysisEl.classList.remove('hidden');
    }
  }

  async function synthesize() {
    if (synthPending || abort || blindRunning || retryAbort || !currentRun || currentRun.successful.size < 2) return;
    const generation = runGeneration;
    const run = currentRun;
    synthPending = true;
    synthBtn.disabled = true;
    synthOut.innerHTML = '<p class="settings-hint">Synthesising…</p>';
    const replies = [...run.successful]
      .map((m) => ({ model: m, output: run.outputs.get(m) || '' }))
      .filter((r) => r.output.trim());
    // P3-35: while blind and unrevealed, the replies and the
    // synthesis model travel as letters with the run id — the server
    // resolves them and scrubs identities from the synthesis text.
    // After the reveal the run is re-keyed to model ids and the
    // normal synthesis path applies.
    const blindActive = Boolean(run.blind && !revealed);
    const body = blindActive
      ? { prompt: run.prompt, replies, synthesis_model: synthSelect.value,
          blind_run_id: blindRunId }
      : { prompt: run.prompt, replies, synthesis_model: synthSelect.value };
    body.idempotency_key = intentKey(intentSlots.synth,
      JSON.stringify([body.prompt, replies, body.synthesis_model,
        blindActive ? blindRunId : null]));
    try {
      const data = await (await apiPost('/compare/synthesize', body)).json();
      if (generation !== runGeneration || currentRun !== run) return;
      intentSlots.synth.current = null;
      if (data.deduplicated) {
        statusEl.textContent = data.detail
          || 'This synthesis already ran, so it was not run again.';
      }
      if (data.synthesis) {
        lastSynthesis = { synthesis: data.synthesis,
          sources: blindActive ? data.sources.map((s) => s.letter) : data.sources.map((s) => s.model) };
        renderSynthesis();
      } else {
        lastSynthesis = null;
        synthOut.innerHTML = `<p class="team-error">Synthesis failed. ${escapeHtml(data.error || 'The synthesis model did not return a reply.')}</p>`;
      }
    } catch (err) {
      if (!keepIntent(err)) intentSlots.synth.current = null;
      if (generation === runGeneration && currentRun === run) {
        lastSynthesis = null;
        synthOut.innerHTML = `<p class="team-error">Synthesis failed. ${escapeHtml(err?.message || String(err))}</p>`;
      }
    } finally {
      synthPending = false;
      synthBtn.disabled = Boolean(abort || blindRunning || retryAbort);
    }
  }

  // SG-0230 (D-VC-8): deterministic comparative analysis — no model
  // call. Posts the completed replies to /compare/analyze and renders
  // the stats table, shared/unique claims, disagreements, and cited
  // sources. `analysisPending` guards double-clicks like synthPending.
  let analysisPending = false;
  let lastAnalysis = null;

  function renderAnalysis() {
    if (!lastAnalysis) return;
    const a = lastAnalysis;
    const rows = a.models.map((model) => {
      const s = a.per_model[model];
      return `<tr><th scope="row">${escapeHtml(labelFor(model))}</th>`
        + `<td>${s.words}</td><td>${s.chars}</td><td>${s.code_blocks}</td>`
        + `<td>${s.headings}</td><td>${s.list_items}</td><td>${s.tables}</td>`
        + `<td>${s.url_count}</td></tr>`;
    }).join('');
    const claimList = (claims) => claims.length
      ? `<ul>${claims.map((c) => `<li>${escapeHtml(c.text)} <span class="cmp-muted">(${c.models.map((m) => escapeHtml(labelFor(m))).join(', ')})</span></li>`).join('')}</ul>`
      : '<p class="cmp-muted">None.</p>';
    const uniqueList = a.models.map((model) => {
      const items = a.unique_claims[model] || [];
      return items.length
        ? `<p><strong>${escapeHtml(labelFor(model))} only:</strong></p><ul>${items.map((t) => `<li>${escapeHtml(t)}</li>`).join('')}</ul>`
        : '';
    }).join('');
    const disagreementList = a.disagreements.length
      ? `<ul>${a.disagreements.map((d) => `<li>${escapeHtml(d.detail)}</li>`).join('')}</ul>`
      : '<p class="cmp-muted">No disagreements found.</p>';
    const sourceList = a.cited_sources.shared.length
      ? `<p>Shared: ${a.cited_sources.shared.map((u) => escapeHtml(u)).join(', ')}</p>`
      : '<p class="cmp-muted">No cited URL is shared by two replies.</p>';
    analysisOut.innerHTML = `
      <p>${escapeHtml(a.summary)}</p>
      <table class="cmp-analysis-table" aria-label="Reply statistics">
        <thead><tr><th scope="col">Model</th><th scope="col">Words</th><th scope="col">Chars</th><th scope="col">Code blocks</th><th scope="col">Headings</th><th scope="col">List items</th><th scope="col">Tables</th><th scope="col">Cited URLs</th></tr></thead>
        <tbody>${rows}</tbody>
      </table>
      <h5>Shared claims</h5>${claimList(a.shared_claims)}
      <h5>Unique claims</h5>${uniqueList || '<p class="cmp-muted">None.</p>'}
      <h5>Disagreements</h5>${disagreementList}
      <h5>Cited sources</h5>${sourceList}`;
  }

  async function analyze() {
    // P3-35 (D-P335-14): no analysis while blind and unrevealed.
    if (analysisPending || abort || blindRunning || retryAbort || !currentRun || currentRun.successful.size < 2
      || (currentRun.blind && !revealed)) return;
    const generation = runGeneration;
    const run = currentRun;
    analysisPending = true;
    analyzeBtn.disabled = true;
    analysisOut.innerHTML = '<p class="settings-hint">Analysing…</p>';
    const replies = [...run.successful]
      .map((m) => ({ model: m, output: run.outputs.get(m) || '' }))
      .filter((r) => r.output.trim());
    try {
      const data = await (await apiPost('/compare/analyze', {
        prompt: run.prompt,
        replies,
      })).json();
      if (generation !== runGeneration || currentRun !== run) return;
      if (data.analysis) {
        lastAnalysis = data.analysis;
        renderAnalysis();
      } else {
        lastAnalysis = null;
        analysisOut.innerHTML = '<p class="team-error">Analysis failed. The comparison service did not return an analysis.</p>';
      }
    } catch (err) {
      if (generation === runGeneration && currentRun === run) {
        lastAnalysis = null;
        analysisOut.innerHTML = `<p class="team-error">Analysis failed. ${escapeHtml(err?.message || String(err))}</p>`;
      }
    } finally {
      analysisPending = false;
      analyzeBtn.disabled = Boolean(abort || blindRunning || retryAbort);
    }
  }

  const reviewPending = new Set();
  async function reviewModel(model) {
    // P3-35 (D-P335-14): no reviews while blind and unrevealed.
    if (abort || blindRunning || retryAbort || reviewPending.has(model)
      || !currentRun || !currentRun.successful.has(model)
      || (currentRun.blind && !revealed)) return;
    const generation = runGeneration;
    const run = currentRun;
    const reviewer = run.models.find((other) => other !== model && run.successful.has(other));
    if (!reviewer) return;
    const card = cardFor(model);
    if (!card) return;
    reviewPending.add(model);
    const button = card.querySelector('[data-review]');
    if (button) button.disabled = true;
    const previousReview = reviews.get(model);
    let block = card.querySelector('[data-review-block]');
    if (!block) {
      block = document.createElement('div');
      block.className = 'cmp-review';
      block.dataset.reviewBlock = '';
      card.append(block);
    }
    if (!previousReview) block.innerHTML = `<p class="settings-hint">Asking ${escapeHtml(displayLabel(reviewer))} to review…</p>`;
    if (!reviewIntents.has(model)) reviewIntents.set(model, { current: null });
    const reviewSlot = reviewIntents.get(model);
    try {
      const data = await (await apiPost('/compare/review', {
        response: run.outputs.get(model) || '',
        reviewer_model: reviewer,
        original_prompt: run.prompt,
        idempotency_key: intentKey(reviewSlot, JSON.stringify([
          run.outputs.get(model) || '', reviewer,
          run.prompt])),
      })).json();
      if (generation !== runGeneration || currentRun !== run) return;
      reviewSlot.current = null;
      if (data.deduplicated) {
        statusEl.textContent = data.detail
          || 'This review already ran, so it was not run again.';
      }
      reviews.set(model, { verdict: data.verdict, critique: data.critique, reviewer });
      renderReview(model);
    } catch (err) {
      if (!keepIntent(err)) reviewSlot.current = null;
      if (generation === runGeneration && currentRun === run && card.isConnected) {
        if (previousReview) {
          renderReview(model);
          block.insertAdjacentHTML('beforeend',
            `<p class="team-error">A new review failed, so the earlier review above still stands. ${escapeHtml(err?.message || String(err))}</p>`);
        } else {
          block.innerHTML = `<p class="team-error">Review failed. ${escapeHtml(err?.message || String(err))}</p>`;
        }
      }
    } finally {
      reviewPending.delete(model);
      if (button && card.isConnected) button.disabled = Boolean(abort || blindRunning || retryAbort);
    }
  }
  const signature = () => JSON.stringify([promptEl.value.trim(), selected]);
  const staleEl = root.querySelector('[data-cmp-stale]');
  const syncStale = () => {
    staleEl.hidden = !(currentRun && signature() !== currentRun.signature);
  };
  const syncDraft = () => {
    setWorkspaceDraftStatus(bodyEl, Boolean(
      promptEl.value.trim() && signature() !== submitted,
    ));
    syncStale();
  };
  promptEl.addEventListener('input', syncDraft);

  function syncControls() {
    const missing = selected.some((model) => !names.has(model));
    const duplicates = new Set(selected).size !== selected.length;
    addBtn.disabled = Boolean(abort || blindRunning || retryAbort) || catalogLoading || selected.length >= 4
      || [...names.keys()].every((model) => selected.includes(model));
    // FIX39-C: say why Add model is off (full / nothing left to add).
    addBtn.title = !addBtn.disabled ? ''
      : selected.length >= 4 ? 'Four models is the most you can compare at once'
      : catalogLoading ? 'Wait for the model list to load'
      : 'Every available model is already chosen';
    runBtn.disabled = Boolean(abort || blindRunning || retryAbort) || votePending || catalogLoading || selected.length < 2 || missing || duplicates
      || (blind && selected.length !== 2);
    reload.disabled = catalogLoading;
    reload.hidden = !(catalogError || catalogIncomplete || names.size < 2 || missing);
    for (const field of modelsEl.querySelectorAll('select, button')) field.disabled = Boolean(abort || blindRunning || retryAbort);
    blindEl.disabled = Boolean(abort || blindRunning || retryAbort);
    synthBtn.disabled = synthPending || Boolean(abort || blindRunning || retryAbort);
    analyzeBtn.disabled = analysisPending || Boolean(abort || blindRunning || retryAbort);
    for (const b of resultsEl.querySelectorAll('[data-winner], [data-review], .cmp-retry-btn')) {
      if (abort || blindRunning || retryAbort) b.disabled = true;
    }
    if (catalogLoading) catalogStatus.textContent = 'Loading models…';
    else if (catalogError) catalogStatus.textContent = 'Could not load models. Reload to try again.';
    else if (names.size < 2) catalogStatus.textContent = 'Connect at least two models to compare replies.';
    else if (missing) catalogStatus.textContent = 'Replace an unavailable model before comparing.';
    else if (blind && selected.length !== 2) catalogStatus.textContent = 'Blind comparison uses exactly two models.';
    else if (duplicates) catalogStatus.textContent = 'Choose a different model in each picker.';
    else if (catalogIncomplete) catalogStatus.textContent = 'Some provider catalogs could not refresh. Earlier results remain available.';
    else catalogStatus.textContent = '';
    const recipients = selected.map((id) => providers.get(id));
    // SG-0712: a blind run must not leak providers in the recipient note.
    recipientNote.hidden = selected.length < 2 || missing || duplicates || blind;
    const note = recipientNote.hidden ? '' : recipients.some((provider) => !provider)
      ? 'A provider name is unavailable for one or more selected models.'
      : `This prompt will be sent to ${new Intl.ListFormat(undefined, { type: 'conjunction' })
        .format([...new Set(recipients)])}.`;
    if (recipientNote.textContent !== note) recipientNote.textContent = note;
    // RZ-D: the cost line used to say "4 models, about 4 replies"
    // even with 2 picked. Name the real count.
    const costNote = root.querySelector('[data-cmp-cost]');
    if (costNote) {
      const n = selected.length;
      costNote.textContent = n
        ? `Each model you pick is asked separately — a paid provider charges for each reply (${n} model${n === 1 ? '' : 's'}, about ${n} repl${n === 1 ? 'y' : 'ies'}). Synthesis and review add one call each; analysis adds none.`
        : 'Each model you pick is asked separately — a paid provider charges for each reply. Synthesis and review add one call each; analysis adds none.';
    }
  }

  async function loadModels() {
    if (catalogLoading) return;
    catalogLoading = true;
    catalogError = false;
    syncControls();
    try {
      const { models, partial } = await readModelCatalog(catalogModels);
      if (!root.isConnected) return;
      catalogModels = models;
      catalogIncomplete = partial;
      names.clear();
      labels.clear();
      providers.clear();
      for (const model of models) {
        if (typeof model?.id !== 'string' || !model.id) continue;
        const name = model.name || model.id;
        const provider = model.provider_label || model.provider || (model.id.includes('::') ? model.id.split('::')[0] : '');
        names.set(model.id, name);
        providers.set(model.id, provider);
        const label = provider ? `${name} (${provider})` : name;
        labels.set(model.id, model.catalogStale ? `${label} · Last listed` : label);
      }
      if (selected.length === 0) selected.push(...[...names.keys()].slice(0, 2));
      renderModelPickers();
    } catch {
      catalogError = true;
    } finally {
      catalogLoading = false;
      if (root.isConnected) syncControls();
    }
  }

  function renderModelPickers() {
    modelsEl.innerHTML = '';
    selected.forEach((modelId, idx) => {
      const wrap = document.createElement('div');
      wrap.className = 'cmp-model-picker';
      wrap.innerHTML = `
        <select aria-label="Comparison model ${idx + 1}"></select>
        <button class="btn-secondary btn-sm" type="button" aria-label="Remove model ${idx + 1}">×</button>`;
      const sel = wrap.querySelector('select');
      for (const [id, label] of labels) sel.add(new Option(label, id));
      if (!names.has(modelId)) sel.add(new Option(`${modelId} (unavailable)`, modelId));
      sel.value = modelId;
      sel.addEventListener('change', () => {
        selected[idx] = sel.value;
        syncControls();
        syncDraft();
      });
      wrap.querySelector('button').addEventListener('click', () => {
        selected.splice(idx, 1);
        renderModelPickers();
        syncDraft();
        (modelsEl.querySelectorAll('select')[Math.min(idx, selected.length - 1)] || addBtn).focus();
      });
      modelsEl.appendChild(wrap);
    });
    syncControls();
  }

  addBtn.addEventListener('click', () => {
    if (selected.length >= 4) return;
    const unused = [...names.keys()].find((model) => !selected.includes(model));
    if (!unused) return;
    selected.push(unused);
    renderModelPickers();
    syncDraft();
    modelsEl.lastElementChild.querySelector('select').focus();
  });

  reload.addEventListener('click', loadModels);
  retryBoard.addEventListener('click', () => {
    root.querySelector('#cmpLeaderboard').focus();
    loadLeaderboard();
  });
  runBtn.addEventListener('click', () => runCompare());
  stopBtn.addEventListener('click', () => abort?.abort());
  // SG-0712: the blind toggle only affects the next run; a run already in
  // flight keeps the mapping it started with.
  blindEl.addEventListener('change', () => {
    blind = blindEl.checked;
    syncControls();
    syncDraft();
  });
  synthSelect.addEventListener('change', () => {
    if (lastSynthesis) statusEl.textContent = 'The synthesis below was made with the earlier synthesis model.';
  });
  synthBtn.addEventListener('click', () => synthesize());
  analyzeBtn.addEventListener('click', () => analyze());

  async function runCompare() {
    if (abort || blindRunning || retryAbort || runBtn.disabled) return;
    // A new main run cancels any in-flight per-model retry.
    retryAbort?.abort();
    retryAbort = null;
    const prompt = promptEl.value.trim();
    const models = selected.filter(Boolean);
    const submittedRun = signature();
    // SG-0712 (P3-35): a new run clears the previous run's synthesis,
    // reviews, and reveal. Blind runs go through the server-side
    // blind endpoint (runBlindCompare) — the client-side shuffle is
    // gone: the server shuffles and keeps the mapping.
    blind = blindEl.checked;
    if (!prompt) {
      showToast({ type: 'info', title: 'Enter a prompt first' });
      markInvalid(promptEl);
      return;
    }
    if (models.length < 2) {
      showToast({ type: 'info', title: 'Pick at least 2 models' });
      return;
    }
    if (blind && models.length !== 2) {
      showToast({ type: 'info', title: 'Blind comparison uses exactly two models' });
      statusEl.textContent = 'Blind comparison uses exactly two models.';
      return;
    }
    runGeneration += 1;
    revealed = false;
    revealMap = null;
    blindRunId = null;
    lastSynthesis = null;
    lastAnalysis = null;
    reviews.clear();
    synthOut.innerHTML = '';
    analysisOut.innerHTML = '';
    ensembleEl.classList.add('hidden');
    analysisEl.classList.add('hidden');
    staleEl.hidden = true;
    if (blind) return runBlindCompare(prompt, models, submittedRun);

    runBtn.classList.add('hidden');
    stopBtn.classList.remove('hidden');
    resultsEl.classList.remove('hidden');
    voteNote.hidden = true;
    statusEl.textContent = 'Comparing replies…';
    resultsEl.innerHTML = `<div class="cmp-grid">${models.map((m) => `
      <div class="cmp-card" data-model="${escapeHtml(m)}">
        <div class="cmp-card-head">
          <strong>${escapeHtml(displayLabel(m))}</strong>
          <span class="cmp-status" data-status aria-live="polite">Waiting…</span>
        </div>
        <div class="cmp-card-body" data-body role="region" aria-label="${escapeHtml(displayLabel(m))} response" tabindex="0"></div>
        <div class="cmp-card-foot hidden" data-foot>
          <button class="btn-primary btn-sm" data-winner type="button">Pick winner</button>
          <button class="btn-secondary btn-sm" data-review type="button">Review by another model</button>
        </div>
      </div>`).join('')}</div>`;

    abort = new AbortController();
    const request = abort;
    const job = startJob({ kind: 'compare', title: prompt.slice(0, 60),
      workspaceId: bodyEl.closest('.tool-tab-body')?.id, abort: () => request.abort() });
    const pending = new Set(models);
    const successful = new Set();
    let completed = false;
    let voted = false;
    let failure = '';
    const voteKey = Array.from(crypto.getRandomValues(new Uint32Array(4)), (part) => part.toString(16).padStart(8, '0')).join('');
    syncControls();
    const outputs = new Map(models.map((m) => [m, '']));
    currentRun = { prompt, models, outputs, successful, signature: submittedRun };

    // SG-0388 (D-CR-13): shared outcome state for the main run and
    // for a per-model retry — vote affordances appear when at least
    // two models succeeded, and the status line counts successful
    // models. The vote listener is wired once per card: a retry
    // re-runs this helper, and wiring it twice would double-vote.
    function syncOutcomes() {
      if (!root.isConnected) return;
      if (successful.size >= 2) {
        voteNote.hidden = false;
        ensembleEl.classList.remove('hidden');
        analysisEl.classList.remove('hidden');
        renderSynthModelOptions();
        for (const model of successful) {
          const card = cardFor(model);
          if (!card) continue;
          const winner = card.querySelector('[data-winner]');
          const loser = models.find((other) => other !== model && successful.has(other));
          winner.setAttribute('aria-label', `Pick winner · ${displayLabel(model)} over ${displayLabel(loser)}`);
          if (!winner.dataset.voteWired) {
            winner.dataset.voteWired = '1';
            winner.addEventListener('click', () => vote(model));
          }
          const reviewer = card.querySelector('[data-review]');
          reviewer.setAttribute('aria-label', `Ask another model to review ${displayLabel(model)}`);
          if (!reviewer.dataset.reviewWired) {
            reviewer.dataset.reviewWired = '1';
            reviewer.addEventListener('click', () => reviewModel(model));
          }
          card.querySelector('[data-foot]').classList.remove('hidden');
        }
      }
      statusEl.textContent = `${successful.size} of ${models.length} models returned a reply.`;
      if (successful.size === models.length) submitted = submittedRun;
    }

    // SG-0388 (D-CR-13): a failed leg shows its error plus a Retry
    // button. The retry re-runs only that model with the same prompt
    // and 500-token cap; the other legs' replies are kept.
    function showModelFailure(model, errorText) {
      const card = cardFor(model);
      if (!card) return;
      card.querySelector('[data-status]').textContent = 'Failed';
      const text = card.querySelector('[data-body]');
      const error = document.createElement('p');
      error.className = 'team-error';
      error.textContent = errorText || 'The model did not return a reply.';
      text.append(error);
      const retry = document.createElement('button');
      retry.type = 'button';
      retry.className = 'btn-secondary btn-sm cmp-retry-btn';
      retry.textContent = 'Retry';
      retry.setAttribute('aria-label', `Retry ${displayLabel(model)}`);
      retry.addEventListener('click', () => retryModel(model));
      text.append(retry);
    }

    // SG-0388 (D-CR-13): re-run one failed leg. The stream endpoint
    // accepts a single model for a retry (CompareStreamIn); the other
    // legs are untouched. A new main run aborts an in-flight retry
    // (runCompare aborts retryAbort), and a retry that finds its card
    // gone — a newer run rebuilt the grid — stops without touching
    // the DOM. No new job row: the comparison already has one; the
    // retry is a leg re-run, not a new comparison.
    async function retryModel(model) {
      const card = cardFor(model);
      if (!card || retryAbort || abort) return;
      retryAbort = new AbortController();
      const signal = retryAbort.signal;
      syncControls();
      const state = card.querySelector('[data-status]');
      const text = card.querySelector('[data-body]');
      state.textContent = 'Retrying…';
      text.replaceChildren();
      outputs.set(model, '');
      successful.delete(model);
      statusEl.textContent = `Retrying ${displayLabel(model)}…`;
      if (!retryIntents.has(model)) retryIntents.set(model, { current: null });
      const retrySlot = retryIntents.get(model);
      try {
        const res = await apiFetch('/compare/stream', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ prompt, models: [model], max_tokens: 500,
            idempotency_key: intentKey(retrySlot,
              JSON.stringify([prompt, model, 'retry'])) }),
          signal,
        });
        for await (const { event, data } of parseSSE(res.body)) {
          if (signal.aborted || !root.isConnected || !card.isConnected) { retryAbort.abort(); break; }
          if (event === 'error') throw new Error(data || 'Comparison stream failed.');
          if (!data) continue;
          const frame = JSON.parse(data);
          if (frame.type === 'deduplicated' && frame.detail) {
            statusEl.textContent = frame.detail;
            continue;
          }
          if (frame.type === 'compare_done') {
            if (frame.status !== 'running') retrySlot.current = null;
            break;
          }
          if (frame.model !== model) continue;
          if (frame.type === 'model_start') {
            state.textContent = 'Streaming…';
          } else if (frame.type === 'model_chunk') {
            outputs.set(model, outputs.get(model) + (frame.text || ''));
            text.textContent = outputs.get(model);
          } else if (frame.type === 'model_done' || frame.type === 'model_error') {
            const output = outputs.get(model);
            if (frame.type === 'model_done' && output.trim()) {
              successful.add(model);
              state.textContent = `Done (${frame.elapsed_s}s)`;
              renderRichMarkdown(text, output);
            } else {
              showModelFailure(model, frame.error);
            }
          }
        }
      } catch (err) {
        if (!signal.aborted && card.isConnected) {
          state.textContent = 'Failed';
          statusEl.textContent = `Retry failed. ${err?.message || String(err)}`;
        }
      } finally {
        if (retryAbort?.signal === signal) retryAbort = null;
        if (root.isConnected) {
          syncOutcomes(); syncDraft(); syncControls();
          for (const b of resultsEl.querySelectorAll('[data-winner], [data-review], .cmp-retry-btn')) b.disabled = false;
        }
      }
    }

    const vote = async (winner) => {
      const loser = models.find((model) => model !== winner && successful.has(model));
      if (!root.isConnected || !loser || voted || votePending) return;
      votePending = true;
      resultsEl.setAttribute('data-workspace-pending-action', '');
      const buttons = resultsEl.querySelectorAll('[data-winner]');
      for (const button of buttons) button.disabled = true;
      syncControls();
      statusEl.textContent = 'Saving Arena vote…';
      try {
        await apiPost('/arena/vote', {
          prompt: prompt.slice(0, 500),
          winner_model: winner,
          loser_model: loser,
          models_compared: models,
          idempotency_key: voteKey,
        });
        voted = true;
        if (root.isConnected) {
          statusEl.textContent = `Vote saved for ${names.get(winner) || winner}.`;
          loadLeaderboard();
        }
      } catch (err) {
        if (root.isConnected) statusEl.textContent = `Could not save the vote. ${err?.message || String(err)}`;
      } finally {
        votePending = false;
        for (const button of buttons) button.disabled = voted;
        resultsEl.removeAttribute('data-workspace-pending-action');
        syncControls();
      }
    };

    let dedupDetail = '';
    let dedupRunning = false;
    try {
      const res = await apiFetch('/compare/stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ prompt, models, max_tokens: 500,
          idempotency_key: intentKey(intentSlots.compare,
            JSON.stringify([prompt, models, false])) }),
        signal: abort.signal,
      });
      for await (const { event, data } of parseSSE(res.body)) {
        if (!root.isConnected || request.signal.aborted) { request.abort(); break; }
        if (event === 'error') throw new Error(data || 'Comparison stream failed.');
        if (!data) continue;
        const frame = JSON.parse(data);
        if (frame.type === 'deduplicated') {
          dedupDetail = frame.detail
            || 'This comparison already ran, so it was not run again.';
          dedupRunning = frame.status === 'running';
          continue;
        }
        if (frame.type === 'compare_done') {
          completed = pending.size === 0;
          break;
        }
        if (!pending.has(frame.model)) continue;
        const card = cardFor(frame.model);
        const state = card.querySelector('[data-status]');
        const text = card.querySelector('[data-body]');
        if (frame.type === 'model_start') {
          state.textContent = 'Streaming…';
        } else if (frame.type === 'model_chunk') {
          outputs.set(frame.model, outputs.get(frame.model) + (frame.text || ''));
          text.textContent = outputs.get(frame.model);
        } else if (frame.type === 'model_done' || frame.type === 'model_error') {
          pending.delete(frame.model);
          const output = outputs.get(frame.model);
          if (frame.type === 'model_done' && output.trim()) {
            successful.add(frame.model);
            state.textContent = `Done (${frame.elapsed_s}s)`;
            renderRichMarkdown(text, output);
          } else {
            showModelFailure(frame.model, frame.error);
          }
        }
      }
    } catch (err) {
      if (!request.signal.aborted && err?.name !== 'AbortError') {
        failure = String(err?.message || err);
      }
    } finally {
      for (const model of pending) {
        const card = cardFor(model);
        if (card) card.querySelector('[data-status]').textContent = request.signal.aborted ? 'Stopped' : 'Interrupted';
      }
      // Definitive answer (or a deliberate stop) rotates the
      // intent; an unknown outcome keeps it for the hand retry.
      if (completed || request.signal.aborted) {
        intentSlots.compare.current = null;
      }
      if (root.isConnected) {
        if (request.signal.aborted) statusEl.textContent = 'Comparison stopped. Your prompt is available.';
        else if (dedupRunning) statusEl.textContent = dedupDetail;
        else if (!completed) statusEl.textContent = failure ? `Comparison failed. ${failure}` : 'Comparison ended before receiving all results.';
        else { syncOutcomes(); if (dedupDetail) statusEl.textContent = dedupDetail; }
        syncDraft();
      }
      finishJob(job, request.signal.aborted ? 'stopped' : completed && successful.size ? 'done' : 'failed');
      runBtn.classList.remove('hidden');
      stopBtn.classList.add('hidden');
      abort = null;
      // P38 milestone: syncControls disables vote/review/retry while
      // a run is in flight; re-enable them now the run has ended
      // (the disable-only loop left Pick winner dead after a run).
      for (const b of resultsEl.querySelectorAll('[data-winner], [data-review], .cmp-retry-btn')) b.disabled = false;
      syncControls();
    }
  }

  const cardForLetter = (letter) => resultsEl.querySelector(`[data-letter="${CSS.escape(letter)}"]`);

  // P3-35 (D-P335-2/D-P335-12): the server-side blind run. One
  // non-streaming POST returns the two replies labelled A/B with no
  // model or provider identity anywhere in the response; the cards
  // carry data-letter only, so the DOM cannot leak the mapping
  // either. Picking a winner posts the letter; the vote response
  // reveals the mapping and the cards are re-labelled. Synthesise
  // stays available while blind (letters via the blind endpoint);
  // Analyse and Review stay hidden until the reveal (D-P335-14).
  async function runBlindCompare(prompt, models, submittedRun) {
    blindRunning = true;
    runBtn.classList.add('hidden');
    resultsEl.classList.remove('hidden');
    voteNote.hidden = true;
    statusEl.textContent = 'Running blind comparison…';
    resultsEl.innerHTML = `<div class="cmp-grid">${['A', 'B'].map((letter) => `
      <div class="cmp-card" data-letter="${letter}">
        <div class="cmp-card-head">
          <strong>Model ${letter}</strong>
          <span class="cmp-status" data-status aria-live="polite">Waiting…</span>
        </div>
        <div class="cmp-card-body" data-body role="region" aria-label="Model ${letter} response" tabindex="0"></div>
        <div class="cmp-card-foot hidden" data-foot>
          <button class="btn-primary btn-sm" data-winner type="button">Pick winner</button>
          <button class="btn-secondary btn-sm" data-review type="button" hidden>Review by another model</button>
        </div>
      </div>`).join('')}</div>`;

    const voteKey = Array.from(crypto.getRandomValues(new Uint32Array(4)), (part) => part.toString(16).padStart(8, '0')).join('');
    const outputs = new Map([['A', ''], ['B', '']]);
    const successful = new Set();
    let voted = false;
    currentRun = { prompt, models, outputs, successful, blind: true, signature: submittedRun };
    syncControls();

    const voteBlind = async (letter) => {
      if (!root.isConnected || voted || votePending || !successful.has(letter)) return;
      votePending = true;
      resultsEl.setAttribute('data-workspace-pending-action', '');
      const buttons = resultsEl.querySelectorAll('[data-winner]');
      for (const button of buttons) button.disabled = true;
      syncControls();
      statusEl.textContent = 'Saving blind pick…';
      try {
        const data = await (await apiPost('/arena/vote', {
          prompt: prompt.slice(0, 500),
          models_compared: models,
          blind_run_id: blindRunId,
          winner_letter: letter,
          idempotency_key: voteKey,
        })).json();
        voted = true;
        revealed = true;
        revealMap = data.reveal || null;
        if (root.isConnected) {
          // Re-key the run to real model ids now that identities
          // are known, so Synthesise / Analyse / Review use their
          // normal paths from here on.
          const revealedOutputs = new Map();
          const revealedSuccessful = new Set();
          for (const [ltr, model] of Object.entries(revealMap || {})) {
            revealedOutputs.set(model, outputs.get(ltr) || '');
            if (successful.has(ltr)) revealedSuccessful.add(model);
          }
          currentRun.outputs = revealedOutputs;
          currentRun.successful = revealedSuccessful;
          for (const [ltr, model] of Object.entries(revealMap || {})) {
            const card = cardForLetter(ltr);
            const head = card?.querySelector('.cmp-card-head strong');
            if (head) head.textContent = names.get(model) || model;
            const reviewer = card?.querySelector('[data-review]');
            if (reviewer && revealedSuccessful.has(model)) {
              reviewer.hidden = false;
              reviewer.setAttribute('aria-label', `Ask another model to review ${names.get(model) || model}`);
              reviewer.addEventListener('click', () => reviewModel(model));
            }
          }
          refreshBlindLabels();
          statusEl.textContent = `Blind pick saved for ${names.get(data.winner_model) || data.winner_model}. Identities revealed: ${['A', 'B'].map((ltr) => `Model ${ltr} = ${names.get(revealMap[ltr]) || revealMap[ltr]}`).join(', ')}.`;
          loadLeaderboard();
          loadBlindPrefs();
        }
      } catch (err) {
        if (root.isConnected) statusEl.textContent = `Could not save the blind pick. ${err?.message || String(err)}`;
      } finally {
        votePending = false;
        for (const button of buttons) button.disabled = voted;
        resultsEl.removeAttribute('data-workspace-pending-action');
        syncControls();
      }
    };

    try {
      const data = await (await apiPost('/compare', {
        prompt, models, max_tokens: 500, blind: true,
        idempotency_key: intentKey(intentSlots.compare,
          JSON.stringify([prompt, models, true])),
      })).json();
      intentSlots.compare.current = null;
      const dedupDetail = data.deduplicated ? (data.detail || '') : '';
      if (!root.isConnected) return;
      blindRunId = data.run_id;
      for (const res of data.results || []) {
        const card = cardForLetter(res.letter);
        if (!card) continue;
        const state = card.querySelector('[data-status]');
        const text = card.querySelector('[data-body]');
        if (res.error) {
          state.textContent = 'Failed';
          const error = document.createElement('p');
          error.className = 'team-error';
          error.textContent = res.error;
          text.append(error);
        } else if ((res.output || '').trim()) {
          successful.add(res.letter);
          outputs.set(res.letter, res.output);
          state.textContent = `Done (${res.elapsed_s}s)`;
          renderRichMarkdown(text, res.output);
        } else {
          state.textContent = 'Failed';
          const error = document.createElement('p');
          error.className = 'team-error';
          error.textContent = 'The model did not return a reply.';
          text.append(error);
        }
      }
      if (successful.size >= 2) {
        voteNote.hidden = false;
        ensembleEl.classList.remove('hidden');
        renderSynthModelOptions();
        for (const letter of successful) {
          const card = cardForLetter(letter);
          if (!card) continue;
          const winner = card.querySelector('[data-winner]');
          winner.setAttribute('aria-label', `Pick winner · Model ${letter}`);
          winner.addEventListener('click', () => voteBlind(letter));
          card.querySelector('[data-foot]').classList.remove('hidden');
        }
        statusEl.textContent = dedupDetail || 'Both replies are in. Pick a winner — or synthesise one answer first.';
        submitted = submittedRun;
      } else {
        statusEl.textContent = `${successful.size} of 2 models returned a reply.`;
      }
    } catch (err) {
      if (!keepIntent(err)) intentSlots.compare.current = null;
      if (root.isConnected) {
        statusEl.textContent = `Blind comparison failed. ${err?.message || String(err)}`;
        for (const letter of ['A', 'B']) {
          const card = cardForLetter(letter);
          if (card && !successful.has(letter)) {
            card.querySelector('[data-status]').textContent = 'Failed';
            if (!card.querySelector('[data-body]').textContent.trim()) {
              card.querySelector('[data-body]').textContent = 'No reply was received.';
            }
          }
        }
      }
    } finally {
      blindRunning = false;
      runBtn.classList.remove('hidden');
      for (const b of resultsEl.querySelectorAll('[data-winner], [data-review], .cmp-retry-btn')) b.disabled = false;
      if (root.isConnected) { syncControls(); syncDraft(); }
    }
  }

  // P3-35 (D-P335-8): the caller's blind-pick preference, visible
  // in the Compare tab next to the open leaderboard.
  let blindPrefsRequest = 0;
  async function loadBlindPrefs() {
    const el = root.querySelector('[data-cmp-blind-prefs]');
    if (!el || !root.isConnected) return;
    const current = ++blindPrefsRequest;
    try {
      const data = await (await apiFetch('/arena/leaderboard?blind=true')).json();
      if (!root.isConnected || current !== blindPrefsRequest) return;
      const board = data.leaderboard || [];
      const total = Number(data.total_votes);
      if (!board.length || !total) {
        el.textContent = '';
        return;
      }
      const top = board[0];
      el.textContent = `Your blind picks prefer ${names.get(top.model) || top.model} — ${top.wins} ${top.wins === 1 ? 'win' : 'wins'} in ${total} blind ${total === 1 ? 'pick' : 'picks'}.`;
    } catch {
      if (root.isConnected && current === blindPrefsRequest) {
        el.textContent = 'Could not check your blind picks.';
      }
    }
  }

  async function loadLeaderboard() {
    if (!root.isConnected) return;
    const lbEl = root.querySelector('#cmpLeaderboard');
    const current = ++boardRequest;
    const isCurrent = () => root.isConnected && current === boardRequest;
    retryBoard.hidden = true;
    lbEl.setAttribute('aria-busy', 'true');
    try {
      const data = await (await apiFetch('/arena/leaderboard')).json();
      if (!isCurrent()) return;
      const board = data.leaderboard || [];
      const total = Number(data.total_votes);
      if (!board.length) {
        lbEl.innerHTML = '<p class="cmp-muted">No votes yet. Run a comparison and pick a winner.</p>';
        return;
      }
      lbEl.innerHTML = `
        ${board.length > 20 ? `<p class="cmp-muted">Showing the top 20 of ${board.length} models.</p>` : ''}
        <table class="cmp-lb" aria-label="Arena leaderboard">
          <thead><tr><th scope="col">Model</th><th scope="col">Wins</th><th scope="col">Losses</th><th scope="col">Win rate</th></tr></thead>
          <tbody>${board.slice(0, 20).map((r) => `
            <tr><th scope="row">${escapeHtml(r.model)}</th><td>${Number(r.wins)}</td><td>${Number(r.losses)}</td>
            <td>${(Number(r.win_rate) * 100).toFixed(1)}%</td></tr>`).join('')}</tbody>
        </table>
        <p class="cmp-muted">${total} ${total === 1 ? 'vote' : 'votes'} total</p>`;
    } catch {
      if (!isCurrent()) return;
      lbEl.innerHTML = '<p class="cmp-muted">Could not load leaderboard.</p>';
      retryBoard.hidden = false;
    } finally {
      if (isCurrent()) lbEl.setAttribute('aria-busy', 'false');
    }
  }

  loadLeaderboard();
  loadBlindPrefs();
  await loadModels();
  loadBlindPrefs();
}
