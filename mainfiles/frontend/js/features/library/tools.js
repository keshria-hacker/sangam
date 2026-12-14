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
import { showToast } from '../../shared/toast.js';
import { escapeHtml, syncRovingTabStops } from '../../shared/utils.js';
import { showConfirmDialog } from '../../shared/confirm.js';

const TIER_LABEL = {
  safe: 'Safe (read-only)',
  caution: 'Caution (writes)',
  confirm: 'Confirm (destructive / approval)',
  blocked: 'Never programmatic',
};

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
      body.querySelector('[data-tools-retry]')?.addEventListener('click', () => renderToolsPanel(host));
    }
  });
}

async function load(host) {
  const [catalog, servers] = await Promise.all([
    (await apiGet('/tools/programmatic/catalog')).json(),
    (await apiGet('/tools/openapi/servers')).json(),
  ]);
  if (!host.isConnected) return;
  render(host, catalog.tools || [], servers.servers || []);
}

function render(host, tools, servers) {
  const body = host.querySelector('[data-tools-body]');
  if (!body) return;
  const byTier = { safe: [], caution: [], confirm: [], blocked: [] };
  for (const t of tools) (byTier[t.tier] || byTier.caution).push(t);
  body.innerHTML = `
    <h4>Programmatic tool calling</h4>
    <p class="settings-hint">Approve tools for this run, then write Python:
      <code>tools.calculate_arithmetic(expression="6*7")</code>, assign the
      answer to <code>result</code>. Imports: math, json, re, statistics,
      itertools, collections, datetime, decimal, fractions, random.</p>
    ${['safe', 'caution', 'confirm'].map((tier) => `
      <fieldset class="lib-tools-tier">
        <legend>${TIER_LABEL[tier]}</legend>
        ${byTier[tier].map((t) => `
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
      ${servers.map((s) => serverHtml(s)).join('') || '<p class="settings-hint">No tool servers imported yet.</p>'}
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
  syncRovingTabStops(body.querySelector('[data-servers]'), '[data-server-action]');
  wire(host, body);
}

function serverHtml(s) {
  return `
    <div class="lib-row" data-server="${escapeHtml(s.id)}">
      <div class="lib-row-main">
        <strong>${escapeHtml(s.name)}</strong>
        <span class="settings-hint">${escapeHtml(s.base_url)} · auth: ${escapeHtml(s.auth_type)}${s.has_auth ? ' (set)' : ''}${s.allow_private_host ? ' · private host allowed' : ''}</span>
        ${s.last_test ? `<span class="settings-hint">Last test: ${s.last_test.ok ? 'ok' : 'failed'} (${escapeHtml(s.last_test.operation_id)}${s.last_test.status ? `, HTTP ${s.last_test.status}` : ''})</span>` : ''}
        <ul class="lib-tools-ops">
          ${s.operations.map((op) => `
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
        <input type="checkbox" data-server-enabled aria-label="${s.enabled ? 'Disable' : 'Enable'} ${escapeHtml(s.name)}" ${s.enabled ? 'checked' : ''}>
        <span class="switch-track"><span class="switch-thumb"></span></span>
      </label>
      <button type="button" class="btn-secondary btn-sm" data-server-action data-server-test aria-label="Test call to ${escapeHtml(s.name)}">Test call</button>
      <button type="button" class="btn-secondary btn-sm" data-server-action data-server-delete aria-label="Delete tool server ${escapeHtml(s.name)}">Delete</button>
      <pre data-server-output aria-live="polite"></pre>
    </div>`;
}

function wire(host, body) {
  body.querySelector('[data-run-program]')?.addEventListener('click', async (ev) => {
    const btn = ev.currentTarget;
    const out = body.querySelector('[data-program-output]');
    const approved = [...body.querySelectorAll('[data-approve-tool]:checked')]
      .map((el) => el.dataset.approveTool);
    btn.disabled = true;
    out.textContent = 'Running…';
    try {
      const res = await (await apiPost('/tools/programmatic/run', {
        code: body.querySelector('[data-program]').value,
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

  body.querySelector('[data-import-form]')?.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const form = new FormData(ev.currentTarget);
    const payload = Object.fromEntries(form.entries());
    payload.allow_private_host = form.get('allow_private_host') === 'on';
    try {
      await apiPost('/tools/openapi/servers', payload);
      showToast({ type: 'success', title: 'Tool server imported' });
      await load(host);
    } catch (err) {
      showToast({ type: 'error', title: 'Import failed', message: err?.message || String(err) });
    }
  });

  body.querySelectorAll('[data-server]').forEach((row) => {
    const id = row.dataset.server;
    row.querySelector('[data-server-enabled]')?.addEventListener('change', async (ev) => {
      try {
        await apiPatch(`/tools/openapi/servers/${id}`, { enabled: ev.target.checked });
        await load(host);
      } catch (err) {
        showToast({ type: 'error', title: 'Toggle failed', message: err?.message || String(err) });
      }
    });
    row.querySelectorAll('[data-op-enabled]').forEach((cb) => {
      cb.addEventListener('change', async () => {
        try {
          await apiPatch(`/tools/openapi/servers/${id}/operations/${cb.dataset.opEnabled}`,
            { enabled: cb.checked });
          await load(host);
        } catch (err) {
          showToast({ type: 'error', title: 'Toggle failed', message: err?.message || String(err) });
        }
      });
    });
    row.querySelector('[data-server-test]')?.addEventListener('click', async () => {
      const out = row.querySelector('[data-server-output]');
      out.textContent = 'Testing…';
      try {
        const res = await (await apiPost(`/tools/openapi/servers/${id}/test`, {})).json();
        out.textContent = JSON.stringify(res, null, 2);
      } catch (err) {
        out.textContent = `Error: ${err?.message || err}`;
      }
    });
    row.querySelector('[data-server-delete]')?.addEventListener('click', async (event) => {
      const name = event.currentTarget.getAttribute('aria-label').replace('Delete tool server ', '');
      const ok = await showConfirmDialog({
        title: 'Delete this tool server?',
        message: `“${name}” and its operations will be permanently removed.`,
        confirmLabel: 'Delete',
      });
      if (!ok) return;
      try {
        await apiDelete(`/tools/openapi/servers/${id}`);
        showToast({ type: 'success', title: 'Tool server deleted' });
        await load(host);
      } catch (err) {
        showToast({ type: 'error', title: 'Delete failed', message: err?.message || String(err) });
      }
    });
  });
}
