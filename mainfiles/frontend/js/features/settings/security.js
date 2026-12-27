/**
 * Security (P7-2) — Settings custom section (Privacy & Data).
 *
 * Your Sangam key (P7-4: one key + base URL for every model/agent/
 * workspace/combo, OpenAI-compatible), personal API tokens (scoped,
 * shown once, revocable) and TOTP
 * two-factor authentication (enrol with QR + secret, verify, recovery
 * codes shown once, disable needs password + code).
 *
 * Conventions (devices.js precedent): apiGet/apiPost/apiDelete return
 * the RAW Response — call .json() first; showToast takes an OBJECT;
 * state-changing calls go through apiPost/apiDelete so the CSRF header
 * is attached. Secrets (new token, TOTP secret, recovery codes) are
 * rendered once from the creation response and never re-fetched.
 */
import { apiDelete, apiGet, apiPost, apiPut } from '../../shared/http.js';
import { addPasswordShowHide } from '../../shared/password_toggle.js';
import { showToast } from '../../shared/toast.js';
import { copyTextToClipboard, escapeHtml, plural } from '../../shared/utils.js';
import { showConfirmDialog } from '../../shared/confirm.js';


// Validation marks and focuses the blamed field (UI rounds 17-20).
function markInvalid(field) {
  if (!field) return;
  field.setAttribute('aria-invalid', 'true');
  const clear = () => field.removeAttribute('aria-invalid');
  field.addEventListener('input', clear, { once: true });
  field.addEventListener('change', clear, { once: true });
  field.focus();
}

const SCOPE_LABELS = {
  read: 'Read only — view chats, models and settings; no changes.',
  chat: 'Chat — read, create chats, send messages, and use the /v1 gateway (your Sangam key).',
  notify: 'Notify only — post notifications into your Sangam inbox (POST /api/notify); nothing else.',
  'admin-lite': 'Admin-lite — use the full API, except account security, provider keys and device pairing.',
};

let qrLoadPromise = null;
function ensureQrLibrary() {
  if (window.SangamQR) return Promise.resolve(true);
  if (qrLoadPromise) return qrLoadPromise;
  qrLoadPromise = new Promise((resolve) => {
    const script = document.createElement('script');
    script.src = 'js/vendor/qrcode.min.js';
    script.onload = () => resolve(!!window.SangamQR);
    script.onerror = () => { qrLoadPromise = null; resolve(false); };
    document.head.appendChild(script);
  });
  return qrLoadPromise;
}

function fmtDate(iso) {
  if (!iso) return '—';
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleString();
}

async function copyText(text, statusEl, label) {
  try {
    await copyTextToClipboard(text);
    statusEl.textContent = `${label} copied.`;
  } catch {
    statusEl.textContent = `Copy failed — select the ${label.toLowerCase()} and copy it manually.`;
  }
}

export async function renderSecuritySection(container) {
  const wrap = document.createElement('div');
  wrap.className = 'sp-custom-section';
  wrap.innerHTML = `
    <h3 class="sp-section-title"><i class="fa-solid fa-shield-halved" aria-hidden="true"></i> Security</h3>
    <p class="settings-hint">Personal API tokens for scripts and other tools, and two-factor authentication for sign-in. Tokens are shown once when created and stored only as a hash — if you lose one, revoke it and create another.</p>
    <div class="sp-section-body" data-security-body><p class="settings-hint">Loading…</p></div>
    <p role="status" data-security-status></p>`;
  container.appendChild(wrap);
  const body = wrap.querySelector('[data-security-body]');
  const status = wrap.querySelector('[data-security-status]');

  let tokens = null;
  let totp = null;
  let gateway = null;
  try {
    tokens = (await (await apiGet('/security/api-tokens')).json()).tokens;
    totp = await (await apiGet('/security/totp')).json();
  } catch {
    tokens = null;
  }
  try {
    gateway = await (await apiGet('/gateway/info')).json();
  } catch {
    gateway = null; // the Sangam-key panel says so; tokens/TOTP still work
  }
  if (!wrap.isConnected) return;
  if (!Array.isArray(tokens) || !totp) {
    body.innerHTML = `<p class="settings-hint" role="alert">Could not load security settings.</p>
      <button type="button" class="btn-secondary btn-sm" data-security-retry>Try again</button>`;
    body.querySelector('[data-security-retry]').addEventListener('click', (event) => {
      if (event.currentTarget.disabled) return;
      event.currentTarget.disabled = true;
      wrap.remove();
      void renderSecuritySection(container);
    });
    return;
  }

  // One write at a time in this section: a double-clicked Create
  // made two live secrets and showed only the second; token and
  // Sangam-key creation racing also wiped each other's shown-once
  // secret when the list reloaded.
  let writing = false;
  async function once(btn, run) {
    if (writing || !btn || btn.disabled) return;
    writing = true;
    btn.disabled = true;
    try { await run(); } finally {
      writing = false;
      if (btn.isConnected && !btn.dataset.keepDisabled) btn.disabled = false;
    }
  }
  const enterSubmits = (input, button) => {
    input?.addEventListener('keydown', (event) => {
      if (event.key === 'Enter') { event.preventDefault(); button?.click(); }
    });
  };

  const render = () => {
    body.innerHTML = `
      <div data-sangam-key></div>
      <h4>Personal API tokens</h4>
      <div data-token-list>${tokens.length ? `<ul>${tokens.map((row) => `
        <li>
          <strong>${escapeHtml(row.name)}</strong>
          <span style="font-family:var(--font-mono);">${escapeHtml(row.prefix)}…</span>
          <span class="settings-hint">${escapeHtml((row.scopes || []).join(', '))}</span>
          <span class="settings-hint">created ${escapeHtml(fmtDate(row.created_at))}</span>
          <span class="settings-hint">last used ${escapeHtml(fmtDate(row.last_used_at))}</span>
          ${row.expires_at ? `<span class="settings-hint">expires ${escapeHtml(fmtDate(row.expires_at))}</span>` : ''}
          ${row.revoked_at
            ? '<span class="settings-hint">revoked</span>'
            : `<button class="btn-secondary btn-sm" type="button" data-token-revoke="${escapeHtml(row.id)}" aria-label="Revoke API token ${escapeHtml(row.name)}">Revoke</button>`}
        </li>`).join('')}</ul>`
        : '<p class="settings-hint">No API tokens yet.</p>'}
      </div>
      <div data-token-created></div>
      <div class="provider-status-row">
        <label for="pat-name">New token name</label>
        <input type="text" id="pat-name" class="provider-key-input" data-pat-name
               placeholder="e.g. backup script" autocomplete="off" maxlength="80">
      </div>
      <fieldset data-pat-scopes>
        <legend class="settings-hint">What may this token do?</legend>
        ${Object.entries(SCOPE_LABELS).map(([scope, label]) => `
          <label><input type="radio" name="pat-scope" value="${scope}" ${scope === 'read' ? 'checked' : ''}> ${escapeHtml(label)}</label>`).join('')}
      </fieldset>
      <div class="provider-status-row">
        <label for="pat-expiry">Expires after (days, blank = never)</label>
        <input type="number" id="pat-expiry" class="provider-key-input" data-pat-expiry
               min="1" max="3650" placeholder="90" autocomplete="off">
      </div>
      <div class="qp-actions">
        <button class="btn-primary btn-sm" type="button" data-pat-create>Create token</button>
      </div>
      <h4>Two-factor authentication</h4>
      <div data-totp-area></div>`;
    wireTokens();
    renderSangamKey();
    renderTotp();
  };

  const reloadTokens = async () => {
    tokens = (await (await apiGet('/security/api-tokens')).json()).tokens;
    if (wrap.isConnected) render();
  };

  const wireTokens = () => {
    body.querySelector('[data-pat-create]')?.addEventListener('click', (event) => {
      void once(event.currentTarget, async () => {
      const nameInput = body.querySelector('[data-pat-name]');
      const name = nameInput.value.trim();
      if (!name) {
        status.textContent = 'Give the token a name first.';
        markInvalid(nameInput);
        return;
      }
      const scope = body.querySelector('input[name="pat-scope"]:checked')?.value || 'read';
      const expiryInput = body.querySelector('[data-pat-expiry]');
      const expiryRaw = expiryInput.value.trim();
      if (expiryRaw && (!/^\d+$/.test(expiryRaw)
          || Number(expiryRaw) < 1 || Number(expiryRaw) > 3650)) {
        status.textContent = 'Expiry must be a whole number of days, 1 to 3650 — or blank for never.';
        markInvalid(expiryInput);
        return;
      }
      const payload = { name, scopes: [scope] };
      if (expiryRaw) payload.expires_in_days = Number(expiryRaw);
      status.textContent = 'Creating token…';
      try {
        const created = await (await apiPost('/security/api-tokens', payload)).json();
        if (!wrap.isConnected) return;
        await reloadTokens();
        const slot = body.querySelector('[data-token-created]');
        if (slot) {
          slot.innerHTML = `
            <p class="settings-hint" role="alert">Copy this token now — it will not be shown again.</p>
            <div class="provider-status-row">
              <code data-created-token style="font-family:var(--font-mono);word-break:break-all;">${escapeHtml(created.token)}</code>
              <button class="btn-secondary btn-sm" type="button" data-copy-token aria-label="Copy the new token">Copy</button>
            </div>`;
          slot.querySelector('[data-copy-token]')?.addEventListener('click', () => {
            void copyText(created.token, status, 'Token');
          });
        }
        status.textContent = `Token "${created.name}" created.`;
        slot?.querySelector('[data-copy-token]')?.focus();
      } catch (error) {
        if (wrap.isConnected) status.textContent = `Could not create token. ${error.message}`;
      }
      });
    });
    enterSubmits(body.querySelector('[data-pat-name]'),
      body.querySelector('[data-pat-create]'));
    enterSubmits(body.querySelector('[data-pat-expiry]'),
      body.querySelector('[data-pat-create]'));

    for (const button of body.querySelectorAll('[data-token-revoke]')) {
      button.addEventListener('click', (event) => {
        void once(event.currentTarget, async () => {
        const confirmed = await showConfirmDialog({
          title: 'Revoke this token?',
          message: 'Anything using it stops working immediately. This cannot be undone.',
          confirmLabel: 'Revoke',
        });
        if (!confirmed) return;
        try {
          await apiDelete(`/security/api-tokens/${button.dataset.tokenRevoke}`);
          if (!wrap.isConnected) return;
          status.textContent = 'Token revoked.';
          await reloadTokens();
          body.querySelector('[data-pat-name]')?.focus();
        } catch (error) {
          if (wrap.isConnected) status.textContent = `Could not revoke. ${error.message}`;
        }
        });
      });
    }
  };


  // P7-4 ONE SANGAM KEY: provider keys/local models are added once in
  // Settings → Models; this key + base URL reaches all of them (and
  // agents, workspaces, combos, aliases) from any OpenAI-compatible
  // tool. The key is a chat-scope token, shown once.
  const renderSangamKey = () => {
    const area = body.querySelector('[data-sangam-key]');
    if (!area) return;
    if (!gateway) {
      area.innerHTML = '<h4>Your Sangam key</h4><p class="settings-hint">Gateway information unavailable.</p>';
      return;
    }
    const spend = gateway.spend || {};
    const money = (v) => (typeof v === 'number' ? `$${v.toFixed(4)}` : '—');
    const aliases = gateway.aliases || {};
    const aliasRows = Object.entries(aliases).map(([alias, target]) => `
      <li><code style="font-family:var(--font-mono);">${escapeHtml(alias)}</code>
        <span class="settings-hint">→ ${escapeHtml(target)}</span>
        <button class="btn-secondary btn-sm" type="button" data-alias-remove="${escapeHtml(alias)}" aria-label="Remove model alias ${escapeHtml(alias)}">Remove</button></li>`).join('');
    const curlExample = (key) => `curl ${gateway.chat_completions_url} \\
  -H "Authorization: Bearer ${key}" \\
  -H "Content-Type: application/json" \\
  -d '{"model":"auto","messages":[{"role":"user","content":"Hello"}]}'`;
    area.innerHTML = `
      <h4>Your Sangam key</h4>
      <p class="settings-hint">One key for everything in Sangam: every provider model and local model you added in Settings → Models, plus your agents (<code>agent/name</code>), workspaces (<code>workspace/name</code>), combos (<code>combo/name</code>) and <code>auto</code>. Use it in any tool that speaks the OpenAI API, or the Anthropic Messages API (<code>POST ${escapeHtml(gateway.messages_url || '')}</code> with the key as <code>x-api-key</code>; token counting there is a local estimate) — routing, fallback, your key pool and budgets apply underneath. Agent/workspace models carry their instructions and knowledge; they do not run Sangam tools for external callers (your tool's own tools pass through).</p>
      <div class="provider-status-row">
        <span>Base URL</span>
        <code data-gateway-base style="font-family:var(--font-mono);word-break:break-all;">${escapeHtml(gateway.base_url)}</code>
        <button class="btn-secondary btn-sm" type="button" data-copy-base aria-label="Copy the base URL">Copy</button>
      </div>
      <p class="settings-hint">${escapeHtml(String(gateway.model_count))} models available to this key · spent today ${money(spend.daily?.spent_usd)} · this month ${money(spend.monthly?.spent_usd)} · ${escapeHtml(String(gateway.usage_30d?.calls ?? 0))} calls in 30 days · limit ${escapeHtml(String(gateway.rate_limit_per_minute))} requests/minute per key. Caps live in Settings → Usage → Budgets.</p>
      <div data-sangam-key-created></div>
      <div class="qp-actions">
        <button class="btn-primary btn-sm" type="button" data-sangam-key-create>Create my Sangam key</button>
      </div>
      <pre data-gateway-curl style="font-family:var(--font-mono);white-space:pre-wrap;word-break:break-all;">${escapeHtml(curlExample('YOUR_SANGAM_KEY'))}</pre>
      <div class="qp-actions">
        <button class="btn-secondary btn-sm" type="button" data-copy-curl>Copy example</button>
      </div>
      <h5>Model aliases</h5>
      <p class="settings-hint">Give a model, agent, workspace or combo a short name other tools can use, e.g. <code>fast</code> → <code>auto</code>.</p>
      <div data-alias-list>${aliasRows ? `<ul>${aliasRows}</ul>` : '<p class="settings-hint">No aliases yet.</p>'}</div>
      <div class="provider-status-row">
        <label for="gateway-alias-name">Alias</label>
        <input type="text" id="gateway-alias-name" class="provider-key-input" data-alias-name placeholder="fast" autocomplete="off" maxlength="80">
        <label for="gateway-alias-target">Points to</label>
        <input type="text" id="gateway-alias-target" class="provider-key-input" data-alias-target placeholder="auto" autocomplete="off" maxlength="200">
      </div>
      <div class="qp-actions">
        <button class="btn-secondary btn-sm" type="button" data-alias-add>Add alias</button>
      </div>`;
    area.querySelector('[data-copy-base]')?.addEventListener('click', () => {
      void copyText(gateway.base_url, status, 'Base URL');
    });
    area.querySelector('[data-copy-curl]')?.addEventListener('click', () => {
      void copyText(area.querySelector('[data-gateway-curl]').textContent, status, 'Example');
    });
    area.querySelector('[data-sangam-key-create]')?.addEventListener('click', (event) => {
      void once(event.currentTarget, async () => {
      status.textContent = 'Creating your Sangam key…';
      try {
        const created = await (await apiPost('/security/api-tokens',
          { name: 'Sangam key', scopes: ['chat'] })).json();
        if (!wrap.isConnected) return;
        await reloadTokens();
        const slot = body.querySelector('[data-sangam-key-created]');
        const curl = body.querySelector('[data-gateway-curl]');
        if (curl) curl.textContent = curlExample(created.token);
        if (slot) {
          slot.innerHTML = `
            <p class="settings-hint" role="alert">Copy your Sangam key now — it will not be shown again. Paste it as the API key in your other tool, with the base URL above.</p>
            <div class="provider-status-row">
              <code data-created-sangam-key style="font-family:var(--font-mono);word-break:break-all;">${escapeHtml(created.token)}</code>
              <button class="btn-secondary btn-sm" type="button" data-copy-sangam-key aria-label="Copy your Sangam key">Copy</button>
            </div>`;
          slot.querySelector('[data-copy-sangam-key]')?.addEventListener('click', () => {
            void copyText(created.token, status, 'Sangam key');
          });
        }
        status.textContent = 'Your Sangam key is ready.';
        slot?.querySelector('[data-copy-sangam-key]')?.focus();
      } catch (error) {
        if (wrap.isConnected) status.textContent = `Could not create key. ${error.message}`;
      }
      });
    });
    const saveAliases = async (next) => {
      const saved = await (await apiPut('/gateway/aliases', { aliases: next })).json();
      gateway.aliases = saved.aliases;
      renderSangamKey();
    };
    area.querySelector('[data-alias-add]')?.addEventListener('click', (event) => {
      void once(event.currentTarget, async () => {
      const aliasNameInput = area.querySelector('[data-alias-name]');
      const aliasTargetInput = area.querySelector('[data-alias-target]');
      const name = aliasNameInput.value.trim();
      const target = aliasTargetInput.value.trim();
      if (!name) {
        status.textContent = 'Give the alias a name first.';
        markInvalid(aliasNameInput);
        return;
      }
      if (!target) {
        status.textContent = 'Say what the alias points to first.';
        markInvalid(aliasTargetInput);
        return;
      }
      if (aliases[name] && aliases[name] !== target && !await showConfirmDialog({
        title: `Repoint alias "${name}"?`,
        message: `"${name}" already points to ${aliases[name]}. `
          + `Other tools using "${name}" will start reaching ${target} instead.`,
        confirmLabel: 'Repoint alias',
        danger: false,
      })) return;
      try {
        await saveAliases({ ...aliases, [name]: target });
        status.textContent = `Alias "${name}" saved.`;
        body.querySelector('[data-alias-name]')?.focus();
      } catch (error) {
        if (wrap.isConnected) status.textContent = `Could not save alias. ${error.message}`;
      }
      });
    });
    enterSubmits(area.querySelector('[data-alias-name]'),
      area.querySelector('[data-alias-add]'));
    enterSubmits(area.querySelector('[data-alias-target]'),
      area.querySelector('[data-alias-add]'));
    for (const button of area.querySelectorAll('[data-alias-remove]')) {
      button.addEventListener('click', (event) => {
        void once(event.currentTarget, async () => {
        const next = { ...aliases };
        delete next[button.dataset.aliasRemove];
        try {
          await saveAliases(next);
          status.textContent = 'Alias removed.';
          body.querySelector('[data-alias-name]')?.focus();
        } catch (error) {
          if (wrap.isConnected) status.textContent = `Could not remove alias. ${error.message}`;
        }
        });
      });
    }
  };

  const renderTotp = () => {
    const area = body.querySelector('[data-totp-area]');
    if (!area) return;
    if (totp.enabled) {
      area.innerHTML = `
        <p>Two-factor authentication is <strong>on</strong>.
           <span class="settings-hint">${escapeHtml(plural(totp.recovery_codes_remaining, 'recovery code'))} left.</span></p>
        <p class="settings-hint">To turn it off, enter your password and a current authenticator code (or a recovery code).</p>
        <div class="provider-status-row">
          <label for="totp-disable-password">Password</label>
          <input type="password" id="totp-disable-password" class="provider-key-input" data-totp-disable-password autocomplete="current-password">
        </div>
        <div class="provider-status-row">
          <label for="totp-disable-code">Authentication code</label>
          <input type="text" id="totp-disable-code" class="provider-key-input" data-totp-disable-code
                 autocomplete="one-time-code" inputmode="numeric" placeholder="123456">
        </div>
        <div class="qp-actions">
          <button class="btn-secondary btn-sm" type="button" data-totp-disable>Turn off two-factor authentication</button>
        </div>`;
      addPasswordShowHide(area.querySelector('[data-totp-disable-password]'));
      area.querySelector('[data-totp-disable]')?.addEventListener('click', (event) => {
        void once(event.currentTarget, async () => {
        const passwordInput = area.querySelector('[data-totp-disable-password]');
        const codeInput = area.querySelector('[data-totp-disable-code]');
        const password = passwordInput.value;
        const code = codeInput.value.trim();
        if (!password) {
          status.textContent = 'Enter your password first.';
          markInvalid(passwordInput);
          return;
        }
        if (!code) {
          status.textContent = 'Enter a code first.';
          markInvalid(codeInput);
          return;
        }
        try {
          await apiPost('/security/totp/disable', { password, code });
          if (!wrap.isConnected) return;
          totp = { enabled: false, pending: false, recovery_codes_remaining: 0 };
          status.textContent = 'Two-factor authentication is off.';
          showToast({ type: 'success', title: 'Security', message: 'Two-factor authentication turned off.' });
          renderTotp();
        } catch (error) {
          if (wrap.isConnected) status.textContent = `Could not turn it off. ${error.message}`;
        }
        });
      });
      enterSubmits(area.querySelector('[data-totp-disable-code]'),
        area.querySelector('[data-totp-disable]'));
      return;
    }

    area.innerHTML = `
      <p class="settings-hint">Add an authenticator app (any TOTP app) so sign-in needs your password plus a 6-digit code. ${totp.pending ? 'An enrolment was started but not verified — starting again replaces it.' : ''}</p>
      <div class="provider-status-row">
        <label for="totp-enroll-password">Password</label>
        <input type="password" id="totp-enroll-password" class="provider-key-input" data-totp-enroll-password autocomplete="current-password">
      </div>
      <div class="qp-actions">
        <button class="btn-primary btn-sm" type="button" data-totp-enroll>Set up authenticator</button>
      </div>
      <div data-totp-enroll-area></div>`;
    addPasswordShowHide(area.querySelector('[data-totp-enroll-password]'));
    area.querySelector('[data-totp-enroll]')?.addEventListener('click', (event) => {
      void once(event.currentTarget, async () => {
      const passwordInput = area.querySelector('[data-totp-enroll-password]');
      const password = passwordInput.value;
      if (!password) {
        status.textContent = 'Enter your password first.';
        markInvalid(passwordInput);
        return;
      }
      status.textContent = 'Starting enrolment…';
      try {
        const enroll = await (await apiPost('/security/totp/enroll', { password })).json();
        if (!wrap.isConnected) return;
        const slot = area.querySelector('[data-totp-enroll-area]');
        slot.innerHTML = `
          <p class="settings-hint">Scan this with your authenticator app, or enter the secret manually. Then type the 6-digit code it shows.</p>
          <div class="qr-wrap"><canvas data-totp-qr width="220" height="220" role="img" aria-label="Authenticator enrolment QR code"></canvas></div>
          <div class="provider-status-row">
            <span>Secret</span>
            <code data-totp-secret style="font-family:var(--font-mono);word-break:break-all;">${escapeHtml(enroll.secret)}</code>
            <button class="btn-secondary btn-sm" type="button" data-copy-secret aria-label="Copy the authenticator secret">Copy</button>
          </div>
          <div class="provider-status-row">
            <label for="totp-verify-code">6-digit code</label>
            <input type="text" id="totp-verify-code" class="provider-key-input" data-totp-verify-code
                   autocomplete="one-time-code" inputmode="numeric" placeholder="123456">
          </div>
          <div class="qp-actions">
            <button class="btn-primary btn-sm" type="button" data-totp-verify>Verify and turn on</button>
          </div>
          <div data-recovery-codes></div>`;
        slot.querySelector('[data-copy-secret]')?.addEventListener('click', () => {
          void copyText(enroll.secret, status, 'Secret');
        });
        const canvas = slot.querySelector('[data-totp-qr]');
        if (canvas && await ensureQrLibrary() && wrap.isConnected) {
          if (!window.SangamQR?.drawToCanvas(canvas, enroll.otpauth_uri, 4)) {
            canvas.parentElement.innerHTML = '<p class="settings-hint">QR unavailable. Enter the secret manually.</p>';
          }
        } else if (canvas) {
          canvas.parentElement.innerHTML = '<p class="settings-hint">QR unavailable. Enter the secret manually.</p>';
        }
        status.textContent = 'Enrolment started — verify a code to turn it on.';
        slot.querySelector('[data-totp-verify-code]')?.focus();
        slot.querySelector('[data-totp-verify]')?.addEventListener('click', (event) => {
          void once(event.currentTarget, async () => {
          const codeInput = slot.querySelector('[data-totp-verify-code]');
          const code = codeInput.value.trim().replace(/\s+/g, '');
          if (!/^\d{6}$/.test(code)) {
            status.textContent = 'Enter the 6-digit code from your authenticator app.';
            markInvalid(codeInput);
            return;
          }
          try {
            const verified = await (await apiPost('/security/totp/verify', { code })).json();
            if (!wrap.isConnected) return;
            totp = { enabled: true, pending: false, recovery_codes_remaining: verified.recovery_codes.length };
            const codesSlot = slot.querySelector('[data-recovery-codes]');
            codesSlot.innerHTML = `
              <p class="settings-hint" role="alert">Two-factor authentication is on. Save these recovery codes somewhere safe — each works once if you lose your authenticator, and they will not be shown again.</p>
              <ul>${verified.recovery_codes.map((codeRow) => `<li><code style="font-family:var(--font-mono);">${escapeHtml(codeRow)}</code></li>`).join('')}</ul>
              <div class="qp-actions">
                <button class="btn-secondary btn-sm" type="button" data-copy-recovery>Copy recovery codes</button>
                <button class="btn-primary btn-sm" type="button" data-recovery-done>Done</button>
              </div>`;
            codesSlot.querySelector('[data-copy-recovery]')?.addEventListener('click', () => {
              void copyText(verified.recovery_codes.join('\n'), status, 'Recovery codes');
            });
            codesSlot.querySelector('[data-recovery-done]')?.addEventListener('click', () => renderTotp());
            status.textContent = 'Two-factor authentication is on.';
            showToast({ type: 'success', title: 'Security', message: 'Two-factor authentication turned on.' });
            // Verifying again would only error over the recovery
            // codes; enrol/verify are done until Done is pressed.
            const verifyBtn = slot.querySelector('[data-totp-verify]');
            verifyBtn.dataset.keepDisabled = '1';
            verifyBtn.disabled = true;
            area.querySelector('[data-totp-enroll]').disabled = true;
            codesSlot.querySelector('[data-copy-recovery]')?.focus();
          } catch (error) {
            if (wrap.isConnected) status.textContent = `Could not verify. ${error.message}`;
          }
          });
        });
        enterSubmits(slot.querySelector('[data-totp-verify-code]'),
          slot.querySelector('[data-totp-verify]'));
      } catch (error) {
        if (wrap.isConnected) status.textContent = `Could not start enrolment. ${error.message}`;
      }
      });
    });
    enterSubmits(area.querySelector('[data-totp-enroll-password]'),
      area.querySelector('[data-totp-enroll]'));
  };

  render();
}
