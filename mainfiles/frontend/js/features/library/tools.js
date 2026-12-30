/**
 * Library → Extensions → Tools (P7-12): programmatic tool calling +
 * OpenAPI tool-server import.
 *
 * Programmatic: the user approves tools per run (checkboxes, grouped
 * by tier; confirm-tier also needs the elevated-confirmation box),
 * writes Python that calls tools.<name>(...) in a sandbox with no
 * filesystem/network of its own, and gets a compact result.
 * OpenAPI: import a spec by URL or paste; operations become tools
 * (enable/disable per server and per operation, test call, direct
 * call). Auth secrets are write-only — the API never echoes them.
 */
import { apiGet, apiPost, apiPatch, apiDelete } from '../../shared/http.js';
import { addPasswordShowHide } from '../../shared/password_toggle.js';
import { showToast } from '../../shared/toast.js';
import { escapeHtml, syncRovingTabStops } from '../../shared/utils.js';
import { showConfirmDialog } from '../../shared/confirm.js';

const TIER_LABEL = {
  safe: 'Safe (read-only)',
  caution: 'Caution (writes)',
  confirm: 'Confirm (destructive / approval)',
  blocked: 'Never programmatic',
};

let toolsLoadSeq = 0;

function captureToolsDrafts(host) {
  const body = host.querySelector('[data-tools-body]');
  if (!body?.querySelector('[data-program]')) return null;
  const active = body.contains(document.activeElement) ? document.activeElement : null;
  const importValues = {};
  for (const field of body.querySelectorAll('[data-import-form] [name]')) {
    importValues[field.name] = field.type === 'checkbox' ? field.checked : field.value;
  }
  return {
    program: body.querySelector('[data-program]').value,
    programEdited: body.querySelector('[data-program]').dataset.edited === '1',
    approved: [...body.querySelectorAll('[data-approve-tool]:checked')].map((el) => el.dataset.approveTool),
    confirmElevated: body.querySelector('[data-confirm-elevated]')?.checked,
    output: body.querySelector('[data-program-output]')?.textContent || '',
    importValues,
    importEdited: body.querySelector('[data-import-form]')?.dataset.edited === '1',
    focusName: active?.name || (active?.hasAttribute('data-program') ? 'program' : null),
    detailsOpen: host.querySelector('details')?.open,
  };
}

export function renderToolsPanel(host) {
  // P14-UI7: developer depth one click deeper. Open by default this
  // panel put 61 approve-tool checkboxes and two primaries on the
  // beginner Extensions screen (94 Tab stops measured).
  host.innerHTML = `
    <details class="lib-tools sg-panel sg-panel-collapse">
      <summary>Tools for developers</summary>
      <p class="settings-hint">Run Python that calls approved tools and
        returns a compact result, or import an OpenAPI tool server so its
        operations become tools. The code runs in a sandbox with no
        filesystem or network of its own — tools are its only way out.</p>
      <div data-tools-body><p class="settings-hint" role="status">Loading tools…</p></div>
    </details>`;
  load(host).catch((err) => {
    const body = host.querySelector('[data-tools-body]');
    if (body) {
      body.innerHTML = `<p class="settings-hint" role="alert">Could not load tools: ${escapeHtml(err?.message || String(err))}</p>
        <button type="button" class="btn-secondary btn-sm" data-tools-retry>Try again</button>`;
      body.querySelector('[data-tools-retry]')?.addEventListener('click', (event) => {
        event.currentTarget.disabled = true;
        const wasOpen = host.querySelector('details')?.open;
        renderToolsPanel(host);
        const details = host.querySelector('details');
        if (details && wasOpen) details.open = true;
        details?.querySelector('summary')?.focus({ preventScroll: true });
      });
    }
  });
}

async function load(host) {
  const seq = ++toolsLoadSeq;
  const drafts = captureToolsDrafts(host);
  // Partial-load honesty: one failed half must not blank the other.
  const [catalogResult, serversResult] = await Promise.allSettled([
    (async () => (await apiGet('/tools/programmatic/catalog')).json())(),
    (async () => (await apiGet('/tools/openapi/servers')).json())(),
  ]);
  if (!host.isConnected || seq !== toolsLoadSeq) return;
  if (catalogResult.status === 'rejected' && serversResult.status === 'rejected') {
    throw catalogResult.reason;
  }
  const notes = [];
  if (catalogResult.status === 'rejected') notes.push('The tool catalogue could not load — showing tool servers only.');
  if (serversResult.status === 'rejected') notes.push('Tool servers could not load — showing the tool catalogue only.');
  render(host,
    catalogResult.status === 'fulfilled' ? catalogResult.value.tools || [] : [],
    serversResult.status === 'fulfilled' ? serversResult.value.servers || [] : [],
    drafts, notes);
}

function render(host, tools, servers, drafts = null, notes = []) {
  const body = host.querySelector('[data-tools-body]');
  if (!body) return;
  const byTier = { safe: [], caution: [], confirm: [], blocked: [] };
  for (const t of tools) (byTier[t.tier] || byTier.caution).push(t);
  const shownServers = servers.slice(0, 20);
  body.innerHTML = `
    ${notes.map((note) => `<p class="settings-hint" role="alert">${escapeHtml(note)} <button type="button" class="btn-secondary btn-sm" data-tools-retry>Try again</button></p>`).join('')}
    <h4>Programmatic tool calling</h4>
    <p class="settings-hint">Approve tools for this run, then write Python:
      <code>tools.calculate_arithmetic(expression="6*7")</code>, assign the
      answer to <code>result</code>. Imports: math, json, re, statistics,
      itertools, collections, datetime, decimal, fractions, random.</p>
    ${['safe', 'caution', 'confirm'].map((tier) => `
      <fieldset class="lib-tools-tier">
        <legend>${TIER_LABEL[tier]}</legend>
        ${byTier[tier].length > 50 ? `<p class="settings-hint">Showing the first 50 of ${byTier[tier].length} tools in this group.</p>` : ''}
        ${byTier[tier].slice(0, 50).map((t) => `
          <label class="lib-tools-check">
            <input type="checkbox" data-approve-tool="${escapeHtml(t.name)}"
              ${tier === 'safe' && t.name === 'calculate_arithmetic' ? 'checked' : ''}
              ${t.enabled ? '' : 'disabled'}>
            <code>${escapeHtml(t.name)}</code>
            <span class="settings-hint">${escapeHtml(t.description || '')}${t.enabled ? '' : ' (disabled)'}</span>
          </label>`).join('') || '<p class="settings-hint">None.</p>'}
      </fieldset>`).join('')}
    ${byTier.blocked.length ? `<p class="settings-hint">Never callable from a program (they execute code themselves): ${byTier.blocked.map((t) => `<code>${escapeHtml(t.name)}</code>`).join(', ')}</p>` : ''}
    <label class="lib-tools-check">
      <input type="checkbox" data-confirm-elevated>
      I confirm this run may use confirm-tier tools I approved above
    </label>
    <label>Program
      <textarea data-program rows="6" spellcheck="false"
        aria-label="Programmatic tool program">a = tools.calculate_arithmetic(expression="6*7")
b = tools.calculate_arithmetic(expression="100/8")
result = {"product": a["exact_result"], "quotient": b["exact_result"]}</textarea>
    </label>
    <button type="button" class="btn-primary btn-sm" data-run-program>Run in sandbox</button>
    <pre data-program-output aria-live="polite"></pre>

    <h4>OpenAPI tool servers</h4>
    <div data-servers>
      ${servers.length > shownServers.length ? `<p class="settings-hint">Showing the first ${shownServers.length} of ${servers.length} tool servers.</p>` : ''}
      ${shownServers.map((s) => serverHtml(s)).join('') || '<p class="settings-hint">No tool servers imported yet.</p>'}
    </div>
    <form data-import-form>
      <h5>Import a tool server</h5>
      <label>Spec URL <input name="spec_url" type="url" placeholder="https://example.com/openapi.json"></label>
      <label>…or paste spec (JSON/YAML) <textarea name="spec_text" rows="4" spellcheck="false"></textarea></label>
      <label>Name (optional) <input name="name" type="text"></label>
      <label>Base URL (optional override) <input name="base_url" type="url" placeholder="https://api.example.com"></label>
      <label>Auth
        <select name="auth_type">
          <option value="none">None</option>
          <option value="bearer">Bearer token</option>
          <option value="api_key_header">API key header</option>
          <option value="api_key_query">API key query parameter</option>
          <option value="basic">Basic (user:password)</option>
        </select>
      </label>
      <label>Auth name (header/parameter, optional) <input name="auth_name" type="text" placeholder="X-API-Key"></label>
      <label>Auth secret (stored encrypted, never shown again)
        <input name="auth_secret" type="password" autocomplete="off"></label>
      <label class="lib-tools-check">
        <input type="checkbox" name="allow_private_host">
        Allow private/local host (only for your own local/LAN tool server)
      </label>
      <button type="submit" class="btn-primary btn-sm">Import tool server</button>
    </form>`;
  addPasswordShowHide(body.querySelector('[name="auth_secret"]'), 'secret');
  syncRovingTabStops(body.querySelector('[data-servers]'), '[data-server-action]');
  body.querySelectorAll('[data-tools-retry]').forEach((btn) => btn.addEventListener('click', () => {
    btn.disabled = true;
    load(host).catch(() => { btn.disabled = false; });
  }));
  // Restore typed words a reload (toggle/import) would have wiped.
  if (drafts) {
    const program = body.querySelector('[data-program]');
    if (drafts.programEdited) { program.value = drafts.program; program.dataset.edited = '1'; }
    for (const box of body.querySelectorAll('[data-approve-tool]')) {
      if (!box.disabled) box.checked = drafts.approved.includes(box.dataset.approveTool);
    }
    const confirmBox = body.querySelector('[data-confirm-elevated]');
    if (confirmBox) confirmBox.checked = Boolean(drafts.confirmElevated);
    const out = body.querySelector('[data-program-output]');
    if (out && drafts.output) out.textContent = drafts.output;
    if (drafts.importEdited) {
      const form = body.querySelector('[data-import-form]');
      form.dataset.edited = '1';
      for (const field of form.querySelectorAll('[name]')) {
        if (!(field.name in drafts.importValues)) continue;
        if (field.type === 'checkbox') field.checked = drafts.importValues[field.name];
        else field.value = drafts.importValues[field.name];
      }
    }
    if (drafts.focusName === 'program') program.focus({ preventScroll: true });
    else if (drafts.focusName) {
      body.querySelector(`[data-import-form] [name="${drafts.focusName}"]`)?.focus({ preventScroll: true });
    }
  }
  wire(host, body);
}

function serverHtml(s) {
  return `
    <div class="lib-row" data-server="${escapeHtml(s.id)}">
      <div class="lib-row-main" style="overflow-wrap:anywhere">
        <strong>${escapeHtml(s.name)}</strong>
        <span class="settings-hint">${escapeHtml(s.base_url)} · auth: ${escapeHtml(s.auth_type)}${s.has_auth ? ' (set)' : ''}${s.allow_private_host ? ' · private host allowed' : ''}</span>
        ${s.last_test ? `<span class="settings-hint">Last test: ${s.last_test.ok ? 'ok' : 'failed'} (${escapeHtml(s.last_test.operation_id)}${s.last_test.status ? `, HTTP ${s.last_test.status}` : ''})</span>` : ''}
        <ul class="lib-tools-ops">
          ${s.operations.length > 50 ? `<li class="settings-hint">Showing the first 50 of ${s.operations.length} operations.</li>` : ''}
          ${s.operations.slice(0, 50).map((op) => `
            <li>
              <label class="lib-tools-check">
                <input type="checkbox" data-op-enabled="${escapeHtml(op.operation_id)}" ${op.enabled ? 'checked' : ''}>
                <code>${escapeHtml(op.method)} ${escapeHtml(op.path)}</code>
                <span class="lib-kind">${escapeHtml(op.tier)}</span>
                <span class="settings-hint">${escapeHtml(op.summary || op.operation_id)} · tool <code>${escapeHtml(op.tool_name)}</code></span>
              </label>
            </li>`).join('')}
        </ul>
      </div>
      <label class="switch" title="${s.enabled ? 'Disable' : 'Enable'}">
        <input type="checkbox" data-server-enabled aria-label="${escapeHtml(s.name)} on" ${s.enabled ? 'checked' : ''}>
        <span class="switch-track"><span class="switch-thumb"></span></span>
      </label>
      <button type="button" class="btn-secondary btn-sm" data-server-action data-server-test aria-label="Test call to ${escapeHtml(s.name)}">Test call</button>
      <button type="button" class="btn-secondary btn-sm" data-server-action data-server-delete aria-label="Delete tool server ${escapeHtml(s.name)}">Delete</button>
      <pre data-server-output aria-live="polite"></pre>
    </div>`;
}

function wire(host, body) {
  const programField = body.querySelector('[data-program]');
  programField?.addEventListener('input', () => {
    programField.dataset.edited = '1';
    programField.removeAttribute('aria-invalid');
  });
  const importForm = body.querySelector('[data-import-form]');
  importForm?.addEventListener('input', () => { importForm.dataset.edited = '1'; });
  body.querySelector('[data-run-program]')?.addEventListener('click', async (ev) => {
    const btn = ev.currentTarget;
    const out = body.querySelector('[data-program-output]');
    if (!programField.value.trim()) {
      out.textContent = 'Write a program first.';
      programField.setAttribute('aria-invalid', 'true');
      programField.focus();
      return;
    }
    const approvedBoxes = [...body.querySelectorAll('[data-approve-tool]:checked')];
    const approved = approvedBoxes.map((el) => el.dataset.approveTool);
    const confirmBox = body.querySelector('[data-confirm-elevated]');
    const needsConfirm = approvedBoxes.some((el) => el.closest('.lib-tools-tier')
      ?.querySelector('legend')?.textContent.startsWith('Confirm'));
    if (needsConfirm && !confirmBox.checked) {
      out.textContent = 'You approved a confirm-tier tool — tick the confirmation box first, or untick that tool.';
      confirmBox.focus();
      return;
    }
    btn.disabled = true;
    out.textContent = 'Running…';
    try {
      const res = await (await apiPost('/tools/programmatic/run', {
        code: programField.value,
        approved_tools: approved,
        confirm_elevated: body.querySelector('[data-confirm-elevated]').checked,
      })).json();
      out.textContent = JSON.stringify(res, null, 2);
    } catch (err) {
      out.textContent = `Error: ${err?.message || err}`;
    } finally {
      btn.disabled = false;
    }
  });

  let importBusy = false;
  importForm?.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    if (importBusy) return;
    const formEl = ev.currentTarget;
    const urlField = formEl.elements.spec_url;
    const textField = formEl.elements.spec_text;
    if (!urlField.value.trim() && !textField.value.trim()) {
      showToast({ type: 'error', title: 'Paste a spec or give its URL first' });
      urlField.setAttribute('aria-invalid', 'true');
      urlField.focus();
      return;
    }
    urlField.removeAttribute('aria-invalid');
    const form = new FormData(formEl);
    const payload = Object.fromEntries(form.entries());
    payload.allow_private_host = form.get('allow_private_host') === 'on';
    importBusy = true;
    const submitBtn = formEl.querySelector('[type="submit"]');
    submitBtn.disabled = true;
    let imported = false;
    try {
      // SB-07 preview + host confirmation: the spec is untrusted and
      // can declare a different host than it was fetched from. Show
      // the exact host, operations and effect tiers first; import
      // only under the signed preview token, starting disabled.
      const preview = await (await apiPost('/tools/openapi/preview', payload)).json();
      const ops = preview.operations.slice(0, 20)
        .map((op) => `${op.method} ${op.path} (${op.effect})`).join('\n');
      const more = preview.operations.length > 20
        ? `\n…and ${preview.operations.length - 20} more` : '';
      const warn = preview.host_differs_from_spec
        ? `\n\nWarning: the spec came from ${preview.spec_host} but calls will go to ${preview.host}.` : '';
      const ok = await showConfirmDialog({
        title: `Import tools from ${preview.host}?`,
        message: `Calls${payload.auth_type && payload.auth_type !== 'none' ? ' and your auth secret' : ''} will go to ${preview.base_url}.\n\n${ops}${more}${warn}\n\nThe server and every operation start turned off — turn on only what you trust.`,
        confirmLabel: 'Import (starts off)',
      });
      if (!ok) return;
      await apiPost('/tools/openapi/servers', {
        ...payload,
        preview_token: preview.preview_token,
        confirm_host: preview.host,
      });
      imported = true;
      // The import form's job is done; do not restore its secret.
      formEl.dataset.edited = '';
      for (const field of formEl.querySelectorAll('[name]')) {
        if (field.type === 'checkbox') field.checked = false;
        else field.value = '';
      }
      showToast({ type: 'success', title: 'Tool server imported' });
      await load(host);
    } catch (err) {
      showToast(imported
        ? { type: 'error', title: 'Tool server imported, but the list could not refresh', message: 'Do not import it again — reopen this panel to see it.' }
        : { type: 'error', title: 'Import failed', message: err?.message || String(err) });
    } finally {
      importBusy = false;
      if (submitBtn.isConnected) submitBtn.disabled = false;
    }
  });

  body.querySelectorAll('[data-server]').forEach((row) => {
    const id = row.dataset.server;
    row.querySelector('[data-server-enabled]')?.addEventListener('change', async (ev) => {
      const cb = ev.target;
      cb.disabled = true;
      try {
        await apiPatch(`/tools/openapi/servers/${id}`, { enabled: cb.checked });
        await load(host);
      } catch (err) {
        cb.checked = !cb.checked;
        cb.disabled = false;
        showToast({ type: 'error', title: 'Could not turn it on or off', message: err?.message || String(err) });
      }
    });
    row.querySelectorAll('[data-op-enabled]').forEach((cb) => {
      cb.addEventListener('change', async () => {
        cb.disabled = true;
        try {
          await apiPatch(`/tools/openapi/servers/${id}/operations/${cb.dataset.opEnabled}`,
            { enabled: cb.checked });
          await load(host);
        } catch (err) {
          cb.checked = !cb.checked;
          cb.disabled = false;
          showToast({ type: 'error', title: 'Could not turn it on or off', message: err?.message || String(err) });
        }
      });
    });
    let testBusy = false;
    row.querySelector('[data-server-test]')?.addEventListener('click', async (event) => {
      if (testBusy) return;
      testBusy = true;
      const testBtn = event.currentTarget;
      testBtn.disabled = true;
      const out = row.querySelector('[data-server-output]');
      out.textContent = 'Testing…';
      try {
        const res = await (await apiPost(`/tools/openapi/servers/${id}/test`, {})).json();
        out.textContent = JSON.stringify(res, null, 2);
      } catch (err) {
        out.textContent = `Error: ${err?.message || err}`;
      } finally {
        testBusy = false;
        if (testBtn.isConnected) testBtn.disabled = false;
      }
    });
    let deleteBusy = false;
    row.querySelector('[data-server-delete]')?.addEventListener('click', async (event) => {
      if (deleteBusy) return;
      deleteBusy = true;
      const deleteBtn = event.currentTarget;
      deleteBtn.disabled = true;
      const name = deleteBtn.getAttribute('aria-label').replace('Delete tool server ', '');
      const ok = await showConfirmDialog({
        title: 'Delete this tool server?',
        message: `“${name}” and its operations will be permanently removed.`,
        confirmLabel: 'Delete',
      });
      if (!ok) { deleteBusy = false; deleteBtn.disabled = false; deleteBtn.focus(); return; }
      let deleted = false;
      try {
        await apiDelete(`/tools/openapi/servers/${id}`);
        deleted = true;
        showToast({ type: 'success', title: 'Tool server deleted' });
        await load(host);
        host.querySelector('[data-import-form] [type="submit"]')?.focus({ preventScroll: true });
      } catch (err) {
        deleteBusy = false;
        if (deleteBtn.isConnected) deleteBtn.disabled = false;
        showToast(deleted
          ? { type: 'error', title: 'Tool server deleted, but the list could not refresh' }
          : { type: 'error', title: 'Delete failed', message: err?.message || String(err) });
      }
    });
  });
}
