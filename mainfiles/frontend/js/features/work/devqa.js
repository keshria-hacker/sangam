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
      <p class="settings-hint">Starter workflow templates, writing checks, guarded security
      helpers, service health, and chat organisation — all in one place.</p>
      <section>
        <h3>Workflow starters</h3>
        <p class="settings-hint">Pick a starter graph, then create it as a workflow in the
        Workflows section. Starter graphs use only real node types.</p>
        <div id="dqTemplates" class="kn-mem-list">${EMPTY('Loading starter templates…')}</div>
      </section>
      <section>
        <h3>Writing check</h3>
        <p class="settings-hint">Paste text to check it. Suggestions only — nothing is rewritten for you.</p>
        <textarea id="dqLintText" class="provider-key-input" rows="4" style="width:100%" aria-label="Text to check"></textarea>
        <button type="button" class="btn-secondary" id="dqLintBtn" style="margin-top:var(--space-4)" disabled>Check writing</button>
        <p class="settings-hint" id="dqLintStatus" role="status"></p>
        <div id="dqLintOut" class="kn-mem-list">${EMPTY('No text checked yet.')}</div>
      </section>
      <section>
        <h3>Security scope check</h3>
        <p class="settings-hint">Security tools only ever run against systems you own, with
        per-run approval. The scope check lives with the real security runs
        in Work &gt; Security.</p>
        <button class="btn-primary btn-sm" id="dqGoSecurity" type="button">Open Security</button>
      </section>
      <section>
        <h3>Service health</h3>
        <p class="settings-hint">Register a local service URL you run, then probe it. Uptime
        comes only from probes actually recorded — no history means unknown, not 100%.</p>
        <form class="kn-mem-controls" id="dqSvcForm">
          <input type="text" id="dqSvcName" class="provider-key-input" placeholder="Service name" aria-label="Service name" style="flex:1">
          <input type="text" id="dqSvcUrl" class="provider-key-input" placeholder="https://localhost:PORT/health" aria-label="Service URL" style="flex:1">
          <button type="submit" class="btn-secondary" id="dqSvcBtn" disabled>Register</button>
        </form>
        <p class="settings-hint" id="dqSvcStatus" role="status"></p>
        <div id="dqSvcOut" class="kn-mem-list">${EMPTY('Loading registered services…')}</div>
        <button type="button" class="btn-secondary btn-sm" id="dqSvcRetry" hidden>Retry loading services</button>
      </section>
      <section>
        <h3>Notifications</h3>
        <div id="dqNotifOut" class="kn-mem-list">${EMPTY('No notifications yet.')}</div>
      </section>
      <section>
        <h3>Chat organisation</h3>
        <p class="settings-hint">Prompt templates to reuse, folders to group chats, and
        shareable model presets (settings only — never keys or history).</p>
        <div id="dqChatOut" class="kn-mem-list">${EMPTY('Loading chat organisation…')}</div>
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
  serviceName.addEventListener('input', syncDraft);
  serviceUrl.addEventListener('input', syncDraft);
  syncDraft();

  find('#dqGoSecurity').addEventListener('click', () => {
    import('../tabs/tabs.js').then((m) => m.showToolSection('work', 'security'));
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
    show('#dqTemplates', list.length ? list.map((t) => `
      <div class="kn-mem-row"><strong>${escapeHtml(t.label)}</strong>
      <p class="settings-hint">${escapeHtml(t.desc)}</p>
      <details><summary>Starter graph (JSON)</summary><pre>${escapeHtml(JSON.stringify(t.definition, null, 2))}</pre></details></div>`).join('')
      : EMPTY('No starter templates are available right now.'));
  }).catch(() => show('#dqTemplates', EMPTY('Could not load starter templates.')));
  void loadServices();

  void get('/devqa/platform/notifications').then((data) => {
    const list = data.notifications || [];
    show('#dqNotifOut', list.length ? list.map((n) => `
      <div class="kn-mem-row"><strong>${escapeHtml(n.title)}</strong>
      <p class="settings-hint">${escapeHtml(n.body || '')} — ${escapeHtml(n.source)}${n.read ? ' (read)' : ''}</p></div>`).join('')
      : EMPTY('No notifications yet. Webhook notifications need a secret configured on the server first.'));
  }).catch(() => show('#dqNotifOut', EMPTY('Could not load notifications.')));

  void Promise.all([get('/devqa/chat/prompt-templates'), get('/devqa/chat/folders')]).then(([tpls, folders]) => {
    const pt = (tpls.templates || []).map((t) => `<div class="kn-mem-row"><strong>${escapeHtml(t.title)}</strong><p class="settings-hint">${escapeHtml(t.prompt)}</p></div>`).join('');
    const fl = (folders.folders || []).map((f) => `<div class="kn-mem-row"><strong>Folder: ${escapeHtml(f.name)}</strong><p class="settings-hint">${(f.chat_ids || []).length} chat(s)</p></div>`).join('');
    show('#dqChatOut', `<h4>Prompt templates</h4>${pt || EMPTY('No prompt templates.')}
      <h4>Chat folders</h4>${fl || EMPTY('No chat folders yet — create one from the API or here later; folders group chats, they never move chat history.')}`);
  }).catch(() => show('#dqChatOut', EMPTY('Could not load chat organisation.')));
}
