/**
 * Security (P7-2) — Settings custom section (Privacy & Data).
 *
 * Personal API tokens (scoped, shown once, revocable) and TOTP
 * two-factor authentication (enrol with QR + secret, verify, recovery
 * codes shown once, disable needs password + code).
 *
 * Conventions (devices.js precedent): apiGet/apiPost/apiDelete return
 * the RAW Response — call .json() first; showToast takes an OBJECT;
 * state-changing calls go through apiPost/apiDelete so the CSRF header
 * is attached. Secrets (new token, TOTP secret, recovery codes) are
 * rendered once from the creation response and never re-fetched.
 */
import { apiDelete, apiGet, apiPost } from '../../shared/http.js';
import { showToast } from '../../shared/toast.js';
import { escapeHtml } from '../../shared/utils.js';
import { showConfirmDialog } from '../../shared/confirm.js';

console.log('[Module] settings/security.js loaded');

const SCOPE_LABELS = {
  read: 'Read only — view chats, models and settings; no changes.',
  chat: 'Chat — read, plus create chats and send messages.',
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
    script.onerror = () => resolve(false);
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
    await navigator.clipboard.writeText(text);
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
  try {
    tokens = (await (await apiGet('/security/api-tokens')).json()).tokens;
    totp = await (await apiGet('/security/totp')).json();
  } catch {
    tokens = null;
  }
  if (!wrap.isConnected) return;
  if (!Array.isArray(tokens) || !totp) {
    body.innerHTML = '<p class="settings-hint">Could not load security settings.</p>';
    return;
  }

  const render = () => {
    body.innerHTML = `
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
            : `<button class="btn-secondary btn-sm" type="button" data-token-revoke="${escapeHtml(row.id)}">Revoke</button>`}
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
    renderTotp();
  };

  const reloadTokens = async () => {
    tokens = (await (await apiGet('/security/api-tokens')).json()).tokens;
    if (wrap.isConnected) render();
  };

  const wireTokens = () => {
    body.querySelector('[data-pat-create]')?.addEventListener('click', async () => {
      const name = body.querySelector('[data-pat-name]').value.trim();
      if (!name) { status.textContent = 'Give the token a name first.'; return; }
      const scope = body.querySelector('input[name="pat-scope"]:checked')?.value || 'read';
      const expiryRaw = body.querySelector('[data-pat-expiry]').value.trim();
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
              <button class="btn-secondary btn-sm" type="button" data-copy-token>Copy</button>
            </div>`;
          slot.querySelector('[data-copy-token]')?.addEventListener('click', () => {
            void copyText(created.token, status, 'Token');
          });
        }
        status.textContent = `Token "${created.name}" created.`;
      } catch (error) {
        if (wrap.isConnected) status.textContent = `Could not create token. ${error.message}`;
      }
    });

    for (const button of body.querySelectorAll('[data-token-revoke]')) {
      button.addEventListener('click', async () => {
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
        } catch (error) {
          if (wrap.isConnected) status.textContent = `Could not revoke. ${error.message}`;
        }
      });
    }
  };

  const renderTotp = () => {
    const area = body.querySelector('[data-totp-area]');
    if (!area) return;
    if (totp.enabled) {
      area.innerHTML = `
        <p>Two-factor authentication is <strong>on</strong>.
           <span class="settings-hint">${escapeHtml(String(totp.recovery_codes_remaining))} recovery code(s) left.</span></p>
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
      area.querySelector('[data-totp-disable]')?.addEventListener('click', async () => {
        const password = area.querySelector('[data-totp-disable-password]').value;
        const code = area.querySelector('[data-totp-disable-code]').value.trim();
        if (!password || !code) { status.textContent = 'Enter your password and a code first.'; return; }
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
    area.querySelector('[data-totp-enroll]')?.addEventListener('click', async () => {
      const password = area.querySelector('[data-totp-enroll-password]').value;
      if (!password) { status.textContent = 'Enter your password first.'; return; }
      status.textContent = 'Starting enrolment…';
      try {
        const enroll = await (await apiPost('/security/totp/enroll', { password })).json();
        if (!wrap.isConnected) return;
        const slot = area.querySelector('[data-totp-enroll-area]');
        slot.innerHTML = `
          <p class="settings-hint">Scan this with your authenticator app, or enter the secret manually. Then type the 6-digit code it shows.</p>
          <div class="qr-wrap"><canvas data-totp-qr width="220" height="220" aria-label="Authenticator enrolment QR code"></canvas></div>
          <div class="provider-status-row">
            <span>Secret</span>
            <code data-totp-secret style="font-family:var(--font-mono);word-break:break-all;">${escapeHtml(enroll.secret)}</code>
            <button class="btn-secondary btn-sm" type="button" data-copy-secret>Copy</button>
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
        slot.querySelector('[data-totp-verify]')?.addEventListener('click', async () => {
          const code = slot.querySelector('[data-totp-verify-code]').value.trim();
          if (!code) { status.textContent = 'Enter the 6-digit code first.'; return; }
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
          } catch (error) {
            if (wrap.isConnected) status.textContent = `Could not verify. ${error.message}`;
          }
        });
      } catch (error) {
        if (wrap.isConnected) status.textContent = `Could not start enrolment. ${error.message}`;
      }
    });
  };

  render();
}
