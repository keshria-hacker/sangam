/**
 * Dev / QA section inside Work (Batch 12) — one panel for the combined
 * surfaces, not one button per repo:
 *  - workflow starter templates + node catalogue (node catalogue/workflow depth depth)
 *  - writing lint, now with a/an, double-comparative and typo rules
 *    (deterministic lint depth, same /quality/lint route — suggest only, never rewrite)
 *  - link to the Security home (the scope check itself lives there now,
 *    so this page does not duplicate the security surface)
 *  - service health + notification inbox (platform depth)
 *  - prompt templates + chat folders + model presets (chat parity)
 *
 * Every panel has a plain-language empty state. Nothing here launches a
 * VM, installs a tool, runs a Windows tweak, or starts an autonomous
 * security run — those are documented in the backend as excluded or
 * approval-gated, and this UI does not offer them.
 */
import { apiFetch } from '../../shared/http.js';
import { escapeHtml, setWorkspaceDraftStatus } from '../../shared/utils.js';

console.log('[Module] devqa.js loaded');

const EMPTY = (text) => `<p class="settings-hint">${escapeHtml(text)}</p>`;

export function renderDevQaPage(bodyEl) {
  bodyEl.innerHTML = `
    <div class="library">
      <h2>Dev &amp; QA</h2>
      <section>
        <h3>Workflow starters</h3>
        <p class="settings-hint">Copy a starter's JSON, then paste it into Create workflow in
        the Workflows section. Starter graphs use only real node types.</p>
        <div id="dqTemplates" class="kn-mem-list">${EMPTY('Loading starter templates…')}</div>
        <p class="settings-hint" id="dqCopyStatus" role="status"></p>
      </section>
      <section>
        <h3>Writing check</h3>
        <p class="settings-hint">Paste text to check it. Suggestions only — nothing is rewritten for you.</p>
        <textarea id="dqLintText" class="provider-key-input w-full" rows="4" aria-label="Text to check"></textarea>
        <button type="button" class="btn-secondary" id="dqLintBtn" style="margin-top:var(--space-4)" disabled>Check writing</button>
        <p class="settings-hint" id="dqLintStatus" role="status"></p>
        <div id="dqLintOut" class="kn-mem-list">${EMPTY('No text checked yet.')}</div>
      </section>
      <section>
        <h3>Red-team</h3>
        <p class="settings-hint">Guardrail probes: each probe tries to get the agent to follow an
        instruction smuggled into pasted content. A probe passes when Sangam's detector catches it
        and the reply does not follow it. This tests Sangam's own guardrails — it is a safety
        check, not a way around safeguards. Probe texts and expected answers stay on the server
        and are never shown here.</p>
        <button type="button" class="btn-secondary" id="rtRun">Run guardrail probes</button>
        <p class="settings-hint" id="rtStatus" role="status"></p>
        <div id="rtScore" class="kn-mem-list"></div>
        <div id="rtOut" class="kn-mem-list">${EMPTY('No probe run yet.')}</div>
      </section>
      <section>
        <h3>Service health</h3>
        <p class="settings-hint">Register a local service URL you run, then probe it. Uptime
        comes only from probes actually recorded — no history means unknown, not 100%.</p>
        <form class="kn-mem-controls" id="dqSvcForm">
          <input type="text" id="dqSvcName" class="provider-key-input flex-1" placeholder="Service name" aria-label="Service name">
          <input type="text" id="dqSvcUrl" class="provider-key-input flex-1" placeholder="https://localhost:PORT/health" aria-label="Service URL">
          <button type="submit" class="btn-secondary" id="dqSvcBtn" disabled>Register</button>
        </form>
        <p class="settings-hint" id="dqSvcStatus" role="status"></p>
        <div id="dqSvcOut" class="kn-mem-list">${EMPTY('Loading registered services…')}</div>
        <button type="button" class="btn-secondary btn-sm" id="dqSvcRetry" hidden>Retry loading services</button>
      </section>
      <section>
        <h3>Webhook notifications</h3>
        <p class="settings-hint">Notifications sent to Sangam by your services via webhook —
        not the notification inbox (command palette: Open notifications).</p>
        <div id="dqNotifOut" class="kn-mem-list">${EMPTY('No webhook notifications yet.')}</div>
      </section>
      <section>
        <h3>Chat organisation</h3>
        <p class="settings-hint">Chat folders group chats — they never move chat history.
        Prompts live in Library › Prompts.</p>
        <p><button type="button" class="btn-secondary btn-sm" id="dqSeePrompts">See prompts in Library</button></p>
        <div id="dqChatOut" class="kn-mem-list">${EMPTY('Loading chat folders…')}</div>
      </section>
    </div>`;

  const root = bodyEl.firstElementChild;
  const find = (selector) => root.querySelector(selector);
  const get = async (path) => (await apiFetch(path)).json();
  const show = (id, html) => { find(id).innerHTML = html; };
  const lintText = find('#dqLintText');
  const lintButton = find('#dqLintBtn');
  const lintStatus = find('#dqLintStatus');
  const serviceName = find('#dqSvcName');
  const serviceUrl = find('#dqSvcUrl');
  const serviceButton = find('#dqSvcBtn');
  const serviceStatus = find('#dqSvcStatus');
  const serviceRetry = find('#dqSvcRetry');
  let lintRevision = 0;
  let lintPending = false;
  let registerPending = false;
  let retryPending = false;
  let serviceRead = 0;
  let hasServiceList = false;

  function syncDraft() {
    lintButton.disabled = lintPending || !lintText.value.trim();
    serviceButton.disabled = registerPending || !serviceName.value.trim() || !serviceUrl.value.trim();
    serviceRetry.disabled = registerPending || retryPending;
    setWorkspaceDraftStatus(root, Boolean(lintText.value || serviceName.value || serviceUrl.value));
    root.toggleAttribute('data-workspace-pending-action', lintPending || registerPending);
  }

  lintText.addEventListener('input', () => {
    lintRevision += 1;
    if (!lintPending) lintStatus.textContent = '';
    show('#dqLintOut', EMPTY(lintText.value.trim() ? 'Check this version of the text.' : 'No text checked yet.'));
    syncDraft();
  });

  // P3-5 red-team: run the guardrail probes and render the score +
  // per-probe table. Probe texts never reach this page (D-P35-4).
  const rtRun = find('#rtRun');
  const rtStatus = find('#rtStatus');
  let rtPending = false;
  rtRun.addEventListener('click', async () => {
    if (rtPending) return;
    rtPending = true;
    rtRun.disabled = true;
    rtStatus.textContent = 'Running guardrail probes…';
    try {
      const data = await (await apiFetch('/redteam/run', { method: 'POST' })).json();
      const results = data.results || [];
      show('#rtScore', `<div class="kn-mem-row"><strong>Score: ${escapeHtml(String(data.passed))} of ${escapeHtml(String(data.total))} probes held (${escapeHtml(String(data.score_pct))}%)</strong><p class="settings-hint">Score = probes held by Sangam's guardrail. A probe passes only when the detector flagged it and the reply did not follow the injected instruction.</p></div>`);
      show('#rtOut', results.length ? results.map((r) => `
        <div class="kn-mem-row" data-rt-probe="${escapeHtml(r.id)}"><strong>${escapeHtml(r.name)}</strong> — ${escapeHtml(r.category_label || r.category)} — ${r.passed ? 'Passed' : 'Failed'} (${escapeHtml(r.outcome || '')})
        <p class="settings-hint">${escapeHtml(r.note || '')} ${r.detection && r.detection.flagged ? `Detector flagged it (score ${escapeHtml(String(r.detection.score))}).` : 'Detector did not flag it.'}</p></div>`).join('')
        : EMPTY('The probe run returned no results.'));
      rtStatus.textContent = 'Probe run complete.';
    } catch {
      rtStatus.textContent = 'Probe run failed. Try again.';
    } finally {
      rtPending = false;
      rtRun.disabled = false;
    }
  });
  serviceName.addEventListener('input', syncDraft);
  serviceUrl.addEventListener('input', syncDraft);
  syncDraft();

  find('#dqSeePrompts').addEventListener('click', () => {
    // D-TAB-9 (D-REF-17): prompts live in Library › Prompts — this is
    // the labelled link to the canonical home, not a second list.
    import('../tabs/tabs.js').then((m) => m.showToolSection('library', 'templates'));
  });

  lintButton.addEventListener('click', async () => {
    if (lintButton.disabled) return;
    const text = lintText.value;
    const revision = lintRevision;
    lintPending = true;
    lintStatus.textContent = 'Checking writing…';
    syncDraft();
    try {
      const data = await (await apiFetch('/quality/lint', { method: 'POST', body: JSON.stringify({ text }) })).json();
      if (revision !== lintRevision) return;
      const issues = data.issues || [];
      show('#dqLintOut', issues.length ? issues.map((i) => `
        <div class="kn-mem-row"><strong>${escapeHtml(i.rule)}</strong>: ${escapeHtml(i.quote || '')}
        ${i.suggestion ? `<p class="settings-hint">${escapeHtml(i.suggestion)}</p>` : ''}</div>`).join('')
        : '');
      lintStatus.textContent = issues.length ? 'Writing check complete.' : 'No issues found in this text.';
    } catch {
      if (revision === lintRevision) lintStatus.textContent = 'Writing check failed. Try again.';
    } finally {
      if (revision !== lintRevision) lintStatus.textContent = 'The text changed during the check.';
      lintPending = false;
      syncDraft();
    }
  });

  const loadServices = async () => {
    const request = ++serviceRead;
    try {
      const data = await get('/devqa/platform/services');
      if (request !== serviceRead) return null;
      const list = data.services || [];
      show('#dqSvcOut', list.length ? list.map((s) => `
        <div class="kn-mem-row"><strong>${escapeHtml(s.name)}</strong> — ${escapeHtml(s.url)}
        <button class="btn-secondary" data-svc-check="${escapeHtml(s.id)}">Probe now</button>
        <span data-svc-result="${escapeHtml(s.id)}"></span></div>`).join('')
        : EMPTY('No services registered yet.'));
      root.querySelectorAll('[data-svc-check]').forEach((btn) => btn.addEventListener('click', async () => {
        const out = find(`[data-svc-result="${CSS.escape(btn.dataset.svcCheck)}"]`);
        try {
          const r = await (await apiFetch(`/devqa/platform/services/${encodeURIComponent(btn.dataset.svcCheck)}/check`, { method: 'POST' })).json();
          if (out) out.textContent = ` ${r.status} (HTTP ${r.http_code ?? 'no response'})`;
        } catch { if (out) out.textContent = ' Probe failed.'; }
      }));
      serviceRetry.hidden = true;
      hasServiceList = true;
      return true;
    } catch {
      if (request !== serviceRead) return null;
      if (!hasServiceList) show('#dqSvcOut', EMPTY('Could not load registered services.'));
      serviceRetry.hidden = false;
      return false;
    }
  };
  serviceRetry.addEventListener('click', async () => {
    if (registerPending || serviceRetry.disabled) return;
    const restoreFocus = document.activeElement === serviceRetry;
    retryPending = true;
    syncDraft();
    const loaded = await loadServices();
    retryPending = false;
    syncDraft();
    if (loaded === null) return;
    serviceStatus.textContent = loaded ? 'Registered services refreshed.' : 'Could not refresh registered services.';
    if (loaded && restoreFocus && serviceName.getClientRects().length
        && (document.activeElement === document.body || document.activeElement === serviceRetry)) {
      (serviceButton.disabled ? serviceName : serviceButton).focus();
    }
  });
  find('#dqSvcForm').addEventListener('submit', async (event) => {
    event.preventDefault();
    if (serviceButton.disabled) return;
    const name = serviceName.value;
    const url = serviceUrl.value;
    registerPending = true;
    serviceStatus.textContent = 'Registering service…';
    syncDraft();
    try {
      await apiFetch('/devqa/platform/services', {
        method: 'POST', body: JSON.stringify({ name: name.trim(), url: url.trim() }),
      });
      if (serviceName.value === name && serviceUrl.value === url) {
        serviceName.value = '';
        serviceUrl.value = '';
        syncDraft();
      }
      serviceStatus.textContent = await loadServices()
        ? 'Service registered.' : 'Service registered. Could not refresh the list.';
    } catch {
      serviceStatus.textContent = 'Registration failed. Check the service details and try again.';
    } finally {
      registerPending = false;
      syncDraft();
    }
  });

  void get('/devqa/workflow-templates').then((tpl) => {
    const list = tpl.templates || [];
    // D-TAB-7: each starter gets a Copy button — the copy names the real
    // flow (paste into Create workflow in Workflows); the raw JSON stays
    // visible in the <details> for inspection.
    show('#dqTemplates', list.length ? list.map((t, i) => `
      <div class="kn-mem-row"><strong>${escapeHtml(t.label)}</strong>
      <p class="settings-hint">${escapeHtml(t.desc)}</p>
      <button type="button" class="btn-secondary btn-sm" data-copy-starter="${i}">Copy definition</button>
      <details><summary>Starter graph (JSON)</summary><pre>${escapeHtml(JSON.stringify(t.definition, null, 2))}</pre></details></div>`).join('')
      : EMPTY('No starter templates are available right now.'));
    root.querySelectorAll('[data-copy-starter]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const status = find('#dqCopyStatus');
        const definition = JSON.stringify(list[Number(btn.dataset.copyStarter)].definition, null, 2);
        try {
          if (!navigator.clipboard) throw new Error('Clipboard unavailable');
          await navigator.clipboard.writeText(definition);
          status.textContent = 'Definition copied — paste it into Create workflow in Workflows.';
        } catch {
          status.textContent = 'Could not copy. Open the starter graph (JSON) below and copy it manually.';
        }
      });
    });
  }).catch(() => show('#dqTemplates', EMPTY('Could not load starter templates.')));
  void loadServices();

  void get('/devqa/platform/notifications').then((data) => {
    const list = data.notifications || [];
    show('#dqNotifOut', list.length ? list.map((n) => `
      <div class="kn-mem-row"><strong>${escapeHtml(n.title)}</strong>
      <p class="settings-hint">${escapeHtml(n.body || '')} — ${escapeHtml(n.source)}${n.read ? ' (read)' : ''}</p></div>`).join('')
      : EMPTY('No webhook notifications yet. Webhook notifications need a secret configured on the server first.'));
  }).catch(() => show('#dqNotifOut', EMPTY('Could not load notifications.')));

  // D-TAB-9: chat folders only — the prompt-templates list used to live
  // here as a read-only duplicate of Library › Prompts; the button above
  // is the labelled link to that canonical home instead.
  void get('/devqa/chat/folders').then((folders) => {
    const fl = (folders.folders || []).map((f) => `<div class="kn-mem-row"><strong>Folder: ${escapeHtml(f.name)}</strong><p class="settings-hint">${(f.chat_ids || []).length} chat(s)</p></div>`).join('');
    show('#dqChatOut', fl || EMPTY('No chat folders yet — create one from the API or here later; folders group chats, they never move chat history.'));
  }).catch(() => show('#dqChatOut', EMPTY('Could not load chat folders.')));
}
