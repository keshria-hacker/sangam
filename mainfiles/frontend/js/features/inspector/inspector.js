/**
 * Inspector — right-side contextual panel (Sangam-native, Phase 2).
 *
 * Shows: current model, context usage, active run details, selected message.
 * Toggle with the inspector button or Ctrl+Shift+I.
 */
import { getSelectedModel, subscribeSelectedModel } from '../../core/state.js';
import { getActiveJobs } from '../../core/jobs.js';
import { escapeHtml, webLink } from '../../shared/utils.js';
import { apiFetch, apiGet } from '../../shared/http.js';
import { showGlobalHttpBanner } from '../settings/http-banner.js';
import { isPromptSource, promptSourceLabel } from '../chat/message_view.js';
import { popOverlayHistory, pushOverlayHistory } from '../../shared/focus_trap.js';


let visible = false;
let selection = null;
let returnFocus = null;
let liveRunsSeq = 0;

function releaseSelection() {
  selection?.failureRequest?.abort();
  selection?.unsubscribe();
  selection = null;
}

function clearSelection() {
  releaseSelection();
  renderMessage();
}

export function inspectMessage(message, { origin, subscribeMessages, chatId }) {
  // P26-PERF: the panel is created on first use, not at app init
  // (this module is lazy-loaded; see app.js). No workspace, no panel.
  if (!ensurePanel() || !origin.getClientRects().length) return;
  releaseSelection();
  const unsubscribe = subscribeMessages((messages) => {
    if (!messages.includes(message)) clearSelection();
  });
  selection = { message, origin, unsubscribe, chatId };
  showMessageSelection(origin);
  void loadReplyFailure(selection);
}

export function inspectFailedTurn(attempt, { origin, signal, firstTurn }) {
  if (!ensurePanel() || signal.aborted || !origin.getClientRects().length) return;
  releaseSelection();
  const close = () => {
    if (selection === current) clearSelection();
  };
  const current = { attempt, origin, firstTurn, unsubscribe: () => signal.removeEventListener('abort', close) };
  selection = current;
  signal.addEventListener('abort', close, { once: true });
  showMessageSelection(origin);
}

function showMessageSelection(origin) {
  returnFocus = origin;
  if (!visible) toggleInspector(origin, 'inspectorMessageTitle');
  else {
    renderMessage();
    document.getElementById('inspectorMessageTitle')?.focus();
  }
}

function messageRow(label, value) {
  return `<div class="insp-row"><dt>${label}</dt><dd><strong>${escapeHtml(String(value))}</strong></dd></div>`;
}

function generationRows(details) {
  if (!details || typeof details !== 'object') return '';
  const rows = [
    ['Temperature', details.temperature ?? 'Provider default'],
    ['Reply limit', details.max_tokens ?? 'Provider default'],
    ['Requested reasoning effort', details.reasoning_effort ?? 'Provider default'],
    ['Output style', details.output_style],
    ['Reply format', { image: 'Image', audio: 'Audio' }[details.reply_media]],
    ['Task mode', details.task_mode],
    ['Web search', details.web_search === true ? 'On' : 'Off'],
    ['Model tools', details.allow_tools === false ? 'Skipped' : 'Provider and application defaults'],
  ];
  const labels = {
    top_p: 'Top-p', top_k: 'Top-k', frequency_penalty: 'Frequency penalty',
    presence_penalty: 'Presence penalty', repeat_penalty: 'Repetition penalty',
  };
  for (const [key, label] of Object.entries(labels)) {
    if (Number.isFinite(details.sampling?.[key])) rows.push([label, details.sampling[key]]);
  }
  for (const [key, label] of [['input_tokens', 'Input tokens'], ['output_tokens', 'Output tokens']]) {
    if (Number.isFinite(details.usage?.[key])) rows.push([label, details.usage[key].toLocaleString()]);
  }
  if (Number.isFinite(details.first_text_ms) && details.first_text_ms >= 0) {
    rows.push(['First reply text from stream start', `${details.first_text_ms.toLocaleString()} ms`]);
  }
  if (Number.isFinite(details.estimated_cost_usd)) {
    rows.push(['Estimated token cost', details.estimated_cost_usd.toLocaleString('en-US', {
      style: 'currency', currency: 'USD', maximumFractionDigits: 6,
    })]);
  }
  if (Number.isFinite(details.provider_cost_usd)) {
    rows.push(['Provider-reported cost', details.provider_cost_usd.toLocaleString('en-US', {
      style: 'currency', currency: 'USD', maximumFractionDigits: 6,
    })]);
  }
  // SG-0246 (D-CODE-2): a length-finished reply WITH text is partial,
  // not a refusal — the flag is set in generation_details; the row
  // appears only when set.
  if (details.truncated === true) {
    rows.push(['Reply truncated', 'Yes — the provider stopped at its output limit; the reply may be incomplete']);
  }
  // SG-0303 (D-RV-5): a reply that cites URLs this turn did not
  // retrieve — the flag is set in generation_details; the row appears
  // only when the check failed, never on ordinary replies.
  if (details.citation_grounding && details.citation_grounding.passed === false) {
    const unknown = Array.isArray(details.citation_grounding.unknown_urls)
      ? details.citation_grounding.unknown_urls.join(', ') : '';
    rows.push(['Citations ungrounded',
      unknown
        ? `Yes — the reply cites URLs this turn did not retrieve: ${unknown}`
        : 'Yes — the reply cites URLs this turn did not retrieve']);
  }
  // SG-0348 (D-VC-3): a reply that does not match the shape the user
  // asked for — the flag is set in generation_details; the row appears
  // only when the check failed, never on ordinary replies. The
  // mismatches name the exact failure, and the repair hint names the
  // repair endpoint.
  if (details.output_validation && details.output_validation.valid === false) {
    const mismatches = Array.isArray(details.output_validation.mismatches)
      ? details.output_validation.mismatches.join('; ') : '';
    rows.push(['Output shape invalid',
      mismatches
        ? `Yes — the reply does not match the requested ${details.output_validation.format || 'shape'}: ${mismatches}`
        : 'Yes — the reply does not match the requested shape']);
  }
  // SG-0305 (D-RQ3-6): a reply to a request that expressed
  // uncertainty, with no hedge in it — the flag is set in
  // generation_details; the row appears only when the check failed,
  // never on ordinary replies.
  if (details.uncertainty_communication && details.uncertainty_communication.passed === false) {
    rows.push(['Uncertainty not communicated',
      details.uncertainty_communication.note
        ? `Yes — ${details.uncertainty_communication.note}`
        : 'Yes — the reply states thin-evidence claims flatly, with no hedge']);
  }
  return rows.filter(([, value]) => value !== undefined).map(([label, value]) => messageRow(label, value)).join('');
}

const FAILURE_LABELS = {
  authentication_error: 'Provider authentication failed',
  content_filter: 'The provider filtered the reply',
  context_length: 'The request exceeded the model context',
  invalid_request: 'The provider rejected the request',
  model_not_found: 'The model was unavailable',
  network_error: 'Provider connection failed',
  provider_unavailable: 'The provider was unavailable',
  quota_exceeded: 'Provider usage or billing limit reached',
  rate_limit: 'Provider request limit reached',
  stream_error: 'The response stream ended before completion',
  timeout: 'The provider timed out',
};

function failureRows(attempt) {
  const category = Object.hasOwn(FAILURE_LABELS, attempt.category)
    ? FAILURE_LABELS[attempt.category] : 'The provider could not complete the reply';
  const when = Date.parse(attempt.attempted_at);
  const attempted = Number.isFinite(when)
    ? new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(when) : '';
  return `
    ${messageRow('Error', category)}
    ${messageRow('Attempted model', attempt.model)}
    ${attempted ? messageRow('Attempted', attempted) : ''}
    ${Number.isFinite(attempt.generation?.duration_ms)
      ? messageRow('Elapsed time', `${attempt.generation.duration_ms.toLocaleString()} ms`) : ''}
    ${generationRows(attempt.generation)}`;
}

function renderReplyFailure() {
  const section = document.querySelector('#inspectorMessage [data-reply-failure]');
  if (!section) return;
  const attempt = selection?.failure;
  section.hidden = !attempt && !selection?.failureRequest && !selection?.failureUnavailable;
  if (attempt) {
    section.innerHTML = `
      <h5>Last failed regeneration</h5>
      <dl class="insp-details">${failureRows(attempt)}</dl>`;
  } else if (selection?.failureUnavailable) {
    section.innerHTML = '<p role="status">Could not load failed regeneration details.</p>'
      + '<button type="button" class="btn-secondary btn-sm">Retry failure details</button>';
    section.querySelector('button').addEventListener('click', () => {
      document.getElementById('inspectorMessageTitle')?.focus();
      void loadReplyFailure(selection);
    });
  } else {
    section.innerHTML = selection?.failureRequest ? '<p role="status">Checking for a failed regeneration…</p>' : '';
  }
}

async function loadReplyFailure(current) {
  const savedId = (id) => typeof id === 'string' && /^[a-f0-9]{12}$/.test(id);
  if (!current || current.message.role !== 'assistant' || !savedId(current.chatId) || !savedId(current.message.id)) return;
  const request = new AbortController();
  current.failureRequest = request;
  current.failureUnavailable = false;
  renderReplyFailure();
  try {
    const path = `/chats/${current.chatId}/messages/${current.message.id}/last-failure`;
    const { attempt } = await (await apiFetch(path, { signal: request.signal })).json();
    if (selection === current) current.failure = attempt;
  } catch (error) {
    if (selection === current && !request.signal.aborted && error?.status !== 404) current.failureUnavailable = true;
  } finally {
    if (selection === current) {
      current.failureRequest = null;
      renderReplyFailure();
    }
  }
}

/** REF-10 (D-REF-16-E): exported so the visible Inspector button and the
 *  palette action can toggle the panel; the keyboard shortcut is unchanged. */
// RS-E: phone Back closes the panel only (Escape twin), never leaves
// Sangam with the draft; manual close unregisters, no dead entry.
const closeInspectorForBack = () => { if (visible) toggleInspector(); };

export function toggleInspector(origin = document.activeElement, focusId = 'inspectorTitle') {
  const panel = ensurePanel();
  if (!panel) return;
  visible = !visible;
  if (visible) pushOverlayHistory(closeInspectorForBack);
  else popOverlayHistory(closeInspectorForBack);
  panel.classList.toggle('hidden', !visible);
  panel.classList.toggle('open', visible);
  document.dispatchEvent(new CustomEvent('sangam:inspector-toggled', { detail: { visible } }));
  if (visible) {
    returnFocus = origin;
    renderOverview();
    renderMessage();
    (document.getElementById(focusId) || document.getElementById('inspectorTitle')).focus();
    void loadLiveRuns();
  } else {
    const target = returnFocus?.getClientRects().length ? returnFocus
      : document.querySelector('#tabStrip [role="tab"][aria-selected="true"]');
    returnFocus = null;
    target?.focus({ preventScroll: true });
  }
}

/** Live runs from the server, shown in the Inspector on open (UX-refine
 *  wave): review evidence without opening the Work tab. REF-2 (D-REF-1 +
 *  D-REF-17): this is a labelled filtered view of Runs (live runs only),
 *  not a second list — the full history lives in Runs. Failures render
 *  as a one-line note, never a toast — the Inspector is a side view. */
async function loadLiveRuns() {
  const section = document.getElementById('inspectorLiveRuns');
  const seq = ++liveRunsSeq;
  const request = document.createElement('p');
  request.className = 'settings-hint';
  request.setAttribute('role', 'status');
  request.textContent = 'Loading live runs…';
  // P47-UI40: reopening/refreshing must not wipe runs already
  // shown; they stay until fresh ones replace them.
  const hadShown = Boolean(section.querySelector('.insp-ev-item'));
  if (!hadShown) {
    section.innerHTML = '<h4>Live runs</h4><p class="settings-hint">Filtered view of Runs — live runs only.</p>';
  }
  section.append(request);
  try {
    const data = await (await apiGet('/runs/live')).json();
    if (!request.isConnected || seq !== liveRunsSeq) return;
    const runs = (Array.isArray(data.runs) ? data.runs : [])
      .filter((r) => r && typeof r === 'object');
    section.innerHTML = `<h4>Live runs</h4>
      <p class="settings-hint">Filtered view of Runs — live runs only.</p>` + (runs.length
      ? runs.slice(0, 5).map((r) => `
        <div class="insp-ev-item"><strong>${escapeHtml(r.title || r.kind || 'run')}</strong>
          <span>${escapeHtml(r.state || '')} · ${escapeHtml(r.kind || '')}</span></div>`).join('')
      : '<p class="settings-hint">No live runs right now.</p>')
      + (runs.length > 5 ? `<p class="settings-hint">Showing 5 of ${runs.length} live runs.</p>` : '') +
      `<button type="button" class="btn-secondary" data-insp-open-runs>Open Activity</button>`;
    section.querySelector('[data-insp-open-runs]')?.addEventListener('click', async () => {
      try {
        const { openToolTab } = await import('../tabs/tabs.js');
        openToolTab('work.activity');
      } catch {
        request.textContent = 'Could not open Activity. Reload Sangam and try again.';
        section.append(request);
      }
    });
  } catch {
    if (seq !== liveRunsSeq) return;
    // P31-UI24: failure was a dead end with no retry and no route on.
    // P47-UI40: runs already shown stay, labelled possibly stale.
    if (hadShown) request.setAttribute('data-insp-runs-stale', '1');
    request.setAttribute('role', 'alert');
    request.textContent = hadShown
      ? 'Could not refresh live runs — the runs above may be out of date. '
      : 'Could not load live runs. ';
    const retry = document.createElement('button');
    retry.type = 'button';
    retry.className = 'btn-secondary btn-sm';
    retry.setAttribute('data-insp-runs-retry', '');
    retry.textContent = 'Try again';
    retry.addEventListener('click', () => void loadLiveRuns());
    request.append(retry);
  }
}

function renderOverview() {
  const overview = document.getElementById('inspectorOverview');
  const model = getSelectedModel();
  const jobs = getActiveJobs();

  let html = '';

  // Model section
  if (!model) {
    html += `<section class="insp-section"><h4>Model</h4>
      <p class="settings-hint">No model selected yet. Chat needs a key or a local model; documents, notes and automations work without one.</p></section>`;
  }
  if (model) {
    html += `<section class="insp-section">
      <h4>Model</h4>
      <div class="insp-row"><span>Name</span><strong>${escapeHtml(model.name || model.id)}</strong></div>
      <div class="insp-row"><span>Provider</span><strong>${escapeHtml(model.provider || '')}</strong></div>
      ${model.capabilities ? `<div class="insp-row"><span>Capabilities</span><strong>${escapeHtml(Object.keys(model.capabilities).filter((k) => model.capabilities[k] === true).join(', ') || '—')}</strong></div>` : ''}
    </section>`;
  }
  // Active runs
  if (jobs.length) {
    html += `<section class="insp-section"><h4>Active runs (${jobs.length})</h4>` +
      jobs.slice(0, 10).map((j) => `
        <div class="insp-job">
          <div class="insp-job-title">${escapeHtml(j.title)}</div>
          <div class="insp-row"><span>Status</span><strong>${escapeHtml(j.status || '')}</strong></div>
          <div class="insp-row"><span>Elapsed</span><strong>${Math.floor((Date.now() - j.startedAt) / 1000)}s</strong></div>
          ${j.tokens ? `<div class="insp-row"><span>Tokens</span><strong>${j.tokens.toLocaleString()}</strong></div>` : ''}
          ${j.cost ? `<div class="insp-row"><span>Cost</span><strong>$${j.cost.toFixed(4)}</strong></div>` : ''}
        </div>`).join('') + (jobs.length > 10 ? `<p class="settings-hint">Showing the first 10 of ${jobs.length} active runs.</p>` : '') + `</section>`;
  }

  overview.innerHTML = html;
}

function renderMessage() {
  const body = document.getElementById('inspectorMessage');
  if (!body) return;
  const focused = body.contains(document.activeElement);
  if (selection && !selection.origin.getClientRects().length) {
    releaseSelection();
  }
  if (!selection) {
    body.innerHTML = '<p class="settings-hint">Choose Inspect from a reply’s More menu.</p>';
    if (visible && focused) document.getElementById('inspectorTitle').focus({ preventScroll: true });
    return;
  }
  if (selection.attempt) {
    body.innerHTML = `<h4 id="inspectorMessageTitle" tabindex="-1">${selection.firstTurn ? 'Failed first turn' : 'Failed follow-up'}</h4>
      <dl class="insp-details">${failureRows(selection.attempt)}</dl>`;
    return;
  }
  const m = selection.message;
  const toolHtml = (m.tool_calls && m.tool_calls.length)
    ? `<div class="insp-evidence"><h5>Tool calls (${m.tool_calls.length})</h5>` + m.tool_calls.slice(0, 20).map((t) => `
      <div class="insp-ev-item"><strong>${escapeHtml(t.name || 'tool')}</strong>
        <span>${escapeHtml(t.status || 'done')}</span>
        ${t.result ? `<pre>${escapeHtml(String(t.result).slice(0, 500))}</pre>${String(t.result).length > 500 ? '<p class="settings-hint">Result cut at 500 characters.</p>' : ''}` : ''}
      </div>`).join('') + (m.tool_calls.length > 20 ? `<p class="settings-hint">Showing the first 20 of ${m.tool_calls.length} tool calls.</p>` : '') + `</div>` : '';
  const sources = (m.citations || []).filter((source) => source && typeof source === 'object');
  const citations = sources.filter((source) => !isPromptSource(source));
  const context = sources.filter(isPromptSource);
  const sourceRows = (entries, heading, label) => entries.length
    ? `<div class="insp-evidence"><h5>${heading} (${entries.length})</h5>` + entries.slice(0, 20).map((source) => {
      const title = escapeHtml(source.title || source.label || 'Source');
      const url = webLink(source.url);
      // SG-0086 Gap 9: the excerpt is evidence too — Chat renders the same
      // citation behind a "Preview source" disclosure, but the Inspector
      // showed the title and link only, so a keyboard/screen-reader user
      // inspecting a message never got the excerpt text. Same field order
      // and 2400-character slice as citationMarkup in message_view.js;
      // a source with no excerpt text gets no disclosure (nothing to
      // expose). The Inspector re-renders only on selection/show/hide,
      // so the native disclosure needs no open-state preservation.
      const excerpt = [source.content, source.snippet, source.text, source.reason]
        .find((value) => typeof value === 'string' && value.trim());
      return `<div class="insp-ev-item"><strong>${title}</strong>
        ${label ? `<span>${label(source)}</span>` : ''}
        ${url ? `<a href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer">Open source<span class="sr-only"> ${title} (opens in new tab)</span></a>` : ''}
        ${excerpt ? `<details class="citation-preview"><summary>Preview source<span class="sr-only"> ${title}</span></summary><p>${escapeHtml(excerpt.slice(0, 2400))}</p></details>` : ''}
      </div>`;
    }).join('') + (entries.length > 20 ? `<p class="settings-hint">Showing the first 20 of ${entries.length}.</p>` : '') + '</div>' : '';
  const citeHtml = sourceRows(citations, 'Citations');
  const contextHtml = sourceRows(context, 'Context supplied to the model', promptSourceLabel);
  const artHtml = (m.artifacts && m.artifacts.length)
    ? `<div class="insp-evidence"><h5>Artifacts (${m.artifacts.length})</h5>` + m.artifacts.slice(0, 20).map((a) => `
      <div class="insp-ev-item"><strong>${escapeHtml(a.title || 'Untitled')}</strong>
        <span>${escapeHtml(a.type || '')}</span></div>`).join('') + (m.artifacts.length > 20 ? `<p class="settings-hint">Showing the first 20 of ${m.artifacts.length} artifacts.</p>` : '') + `</div>` : '';
  body.innerHTML = `<h4 id="inspectorMessageTitle" tabindex="-1">Message</h4>
    <dl class="insp-details">
      ${messageRow('Role', m.role || '')}
      ${messageRow('Model', m.model || '')}
      ${m.interrupted ? messageRow('Status', m.incompleteStream ? 'Response interrupted' : 'Stopped') : ''}
      ${Number.isFinite(m.response_time)
        ? messageRow(m.interrupted ? 'Elapsed time' : 'Reply time', `${m.response_time.toFixed(1)} s`) : ''}
      ${Number.isFinite(m.tokens) ? messageRow('Tokens', m.tokens.toLocaleString()) : ''}
      ${generationRows(m.generation)}
    </dl>
    <section class="insp-evidence" data-reply-failure hidden></section>
    <div class="insp-msg-preview">${escapeHtml((m.content || '').slice(0, 300))}</div>
    ${(m.content || '').length > 300 ? `<p class="settings-hint">Preview cut — showing the first 300 of ${(m.content || '').length.toLocaleString()} characters.</p>` : ''}
    ${toolHtml}${citeHtml}${contextHtml}${artHtml}
    ${(!toolHtml && !citeHtml && !contextHtml && !artHtml) ? '<p class="settings-hint">No tool calls, sources, or artifacts on this message.</p>' : ''}
    <section class="insp-evidence" data-proof-ledger hidden></section>`;
  renderReplyFailure();
  void loadProofLedger(m);
}


// P7-18: Proof Ledger — claim-level provenance for the inspected reply,
// fetched from the ledger endpoint (sources/memories/tools/routing/
// verdicts/egress unified server-side). Export links download the
// audit bundle. Failures stay silent: the Inspector evidence above
// already rendered from local data.
async function loadProofLedger(message) {
  const host = document.querySelector('[data-proof-ledger]');
  if (!host || !message?.id) return;
  try {
    const ledger = await (await apiGet(
      `/ledgers/proof/message/${encodeURIComponent(message.id)}`)).json();
    if (!host.isConnected) return;
    // P47-UI40: malformed ledger shapes render plainly, never crash
    // into the could-not-load wipe.
    const summary = ledger?.claim_summary && typeof ledger.claim_summary === 'object'
      ? ledger.claim_summary : {};
    const allEgress = (Array.isArray(ledger?.egress) ? ledger.egress : [])
      .filter((e) => e && typeof e === 'object');
    const allClaims = (Array.isArray(ledger.claims) ? ledger.claims : [])
      .filter((c) => c && typeof c === 'object');
    const egress = allEgress.slice(0, 20).map((e) =>
      `<div class="insp-ev-item"><strong>${escapeHtml(e.destination_label)}</strong>
        <span>${escapeHtml(e.locality)} · ~${(Number(e.bytes_approx) || 0).toLocaleString()} bytes · ${escapeHtml(Object.keys(e.categories && typeof e.categories === 'object' ? e.categories : {}).join(', '))}</span></div>`).join('');
    const claims = allClaims.slice(0, 12).map((c) =>
      `<div class="insp-ev-item"><span>${escapeHtml(c.status)}</span>
        <span>${escapeHtml(c.claim)}</span></div>`).join('');
    host.innerHTML = `<h5>Proof ledger</h5>
      <p class="settings-hint">${Number(summary.supported) || 0} supported · ${Number(summary.weak) || 0} weak · ${Number(summary.unsupported) || 0} unsupported claims · ${Number(ledger.memories_recalled) || 0} memories recalled</p>
      ${claims}${allClaims.length > 12 ? `<p class="settings-hint">Showing the first 12 of ${allClaims.length} claims. Export the audit bundle for all of them.</p>` : ''}${egress}${allEgress.length > 20 ? `<p class="settings-hint">Showing the first 20 of ${allEgress.length} data-leaving records.</p>` : ''}
      <p class="settings-hint">${escapeHtml(ledger.method_note || '')}</p>
      <button type="button" class="btn-secondary" data-proof-export="json">Export audit bundle (JSON)</button>
      <button type="button" class="btn-secondary" data-proof-export="md">Export audit bundle (Markdown)</button>`;
    host.hidden = false;
    for (const button of host.querySelectorAll('[data-proof-export]')) {
      button.addEventListener('click', async () => {
        if (button.disabled) return;
        button.disabled = true;
        const format = button.dataset.proofExport;
        try {
          const response = await apiFetch(
            `/ledgers/proof/message/${encodeURIComponent(message.id)}/export?format=${format}`);
          const blob = await response.blob();
          // P47-UI40: an empty bundle is not a successful download.
          if (blob.size === 0) throw new Error('empty audit bundle');
          // RAY-D: a 200 error page saved as the proof bundle;
          // JSON is genuine only for the JSON pick.
          if (blob.type.startsWith('text/html')
              || ((blob.type.startsWith('application/json')
                || blob.type.startsWith('text/json'))
                && format !== 'json')
              || /\+json(;|$)/.test(blob.type)
              || blob.type.startsWith('application/problem+json')
              || blob.type.startsWith('application/problem+xml')
              || blob.type.startsWith('application/xhtml+xml')
              || blob.type.startsWith('application/xml')
              || blob.type.startsWith('text/xml')
              || /\+xml(;|$)/.test(blob.type)
              || (blob.type.startsWith('text/plain')
                && format !== 'md')
              || blob.type === '') {
            throw new Error('error page audit bundle');
          }
          const url = URL.createObjectURL(blob);
          const link = document.createElement('a');
          link.href = url;
          link.download = `proof-${message.id}.${format}`;
          link.click();
          setTimeout(() => URL.revokeObjectURL(url), 1000);
        } catch {
          const note = document.createElement('p');
          note.className = 'settings-hint';
          note.setAttribute('role', 'alert');
          note.textContent = 'Could not download the audit bundle. Try again.';
          host.append(note);
        } finally {
          button.disabled = false;
        }
      });
    }
  } catch {
    // P31-UI24: silent failure left the person unsure whether there
    // was no ledger or it simply never loaded.
    if (!host.isConnected) return;
    // P47-UI40: a ledger already shown stays on a failed refresh,
    // labelled possibly out of date, instead of being wiped.
    if (host.querySelector('.insp-ev-item') && !host.querySelector('[data-proof-stale]')) {
      const note = document.createElement('p');
      note.className = 'settings-hint';
      note.setAttribute('role', 'alert');
      note.setAttribute('data-proof-stale', '1');
      note.textContent = 'Could not refresh the proof ledger — the one below may be out of date. ';
      const retry = document.createElement('button');
      retry.type = 'button';
      retry.className = 'btn-secondary btn-sm';
      retry.setAttribute('data-proof-retry', '');
      retry.textContent = 'Try again';
      retry.addEventListener('click', () => void loadProofLedger(message));
      note.append(retry);
      host.prepend(note);
      host.hidden = false;
      return;
    }
    if (host.querySelector('[data-proof-stale]')) return;
    host.innerHTML = '<h5>Proof ledger</h5><p class="settings-hint" role="alert">Could not load the proof ledger. '
      + '<button type="button" class="btn-secondary btn-sm" data-proof-retry>Try again</button></p>';
    host.hidden = false;
    host.querySelector('[data-proof-retry]')?.addEventListener('click', () => void loadProofLedger(message));
  }
}

export function initInspector() {
  // App-shell hook (UX-refine wave): the LAN HTTP-fallback warning must
  // render globally, not only inside Settings \u2192 Devices. P26-PERF:
  // app.js now calls showGlobalHttpBanner() itself and lazy-loads this
  // module on first Inspector use, so initInspector only remains for
  // callers that want the panel built eagerly; the banner call stays
  // (idempotent) so either entry point is safe alone.
  showGlobalHttpBanner();
  ensurePanel();
}

// P26-PERF: panel DOM + listeners, built once on first use instead of
// at app init. The Ctrl+Shift+I shortcut itself lives in app.js (a
// tiny handler that lazy-loads this module), so it works before the
// panel exists and can never double-toggle after it does.
function ensurePanel() {
  const existing = document.getElementById('inspectorPanel');
  if (existing?.querySelector('#inspectorBody')) return existing;
  // index.html ships an empty placeholder so aria-controls targets
  // exist before this lazy module loads; fill it in place.
  const panel = existing || document.createElement('aside');
  panel.id = 'inspectorPanel';
  panel.className = 'inspector-panel hidden';
  panel.setAttribute('aria-labelledby', 'inspectorTitle');
  panel.innerHTML = `
    <div class="inspector-header">
      <h3 id="inspectorTitle" tabindex="-1"><i class="fa-solid fa-circle-info" aria-hidden="true"></i> Inspector</h3>
      <button type="button" class="icon-btn" id="inspectorClose" aria-label="Close inspector"><i class="fa-solid fa-xmark" aria-hidden="true"></i></button>
    </div>
    <div class="inspector-body" id="inspectorBody">
      <div id="inspectorOverview"></div>
      <section class="insp-section" id="inspectorMessage"></section>
      <section class="insp-section" id="inspectorLiveRuns"></section>
    </div>`;
  if (!existing) {
    const workspace = document.querySelector('.workspace-content');
    if (!workspace) return null;
    workspace.appendChild(panel);
  }
  panel.querySelector('#inspectorClose').addEventListener('click', () => toggleInspector());
  panel.addEventListener('keydown', (event) => {
    if (!visible || event.key !== 'Escape') return;
    event.preventDefault();
    event.stopPropagation();
    toggleInspector();
  });
  document.addEventListener('sangam:workspace-visibility-changed', () => {
    if (selection && !selection.origin.getClientRects().length) clearSelection();
  });
  const refreshOverview = () => { if (visible) renderOverview(); };
  document.addEventListener('sangam:jobs-changed', refreshOverview);
  subscribeSelectedModel(refreshOverview);
  return panel;
}
