/**
 * Computer control (Round AA Lane F) — Settings section.
 *
 * Let Sangam see this computer's screen and use its mouse and
 * keyboard, safely: off by default, the owner turns it on here,
 * Sangam asks you first before clicking or typing (every action,
 * or once for a short session you grant), delete/send/post/
 * publish/buy always ask, password and banking windows are
 * refused where Sangam can recognise them, at most 8 steps then
 * it asks to keep going, and Stop now (or pressing Esc twice, or
 * grabbing the mouse yourself) ends control at once. A paired
 * phone or access key cannot turn this on or use it.
 *
 * Real API: /computer-control/status|settings|session|stop|
 * pending|activity|action (owner session only).
 * Lazy module: loaded only when this Settings section opens, so
 * first load is unchanged.
 */
import { apiFetch } from '../../shared/http.js';
import { escapeHtml } from '../../shared/utils.js';
import { showToast } from '../../shared/toast.js';
import { showConfirmDialog } from '../../shared/confirm.js';

export const COMPUTER_SAFETY_WORDS = [
  'Computer control is off by default. Nothing can see your screen or move your mouse until you turn it on here.',
  'Sangam asks you first before clicking or typing — either before every action, or once for a short session you grant (it expires by itself). You choose.',
  'Delete, send, post, publish and buy/pay always ask you first, every time. There is no “Always” for those.',
  'Sangam reads button and field names as text first, and only takes a screenshot when a button has no name. A screenshot can show private things — messages, documents, anything on screen. Pictures are not saved to disk.',
  'Sangam refuses password boxes and banking/payment windows where it can recognise them, and will not type into a terminal. It cannot recognise every app, so close private windows first.',
  'After 8 steps Sangam stops and asks if it should keep going.',
  'Stop now ends control at once and cancels anything queued. Pressing Esc twice, or moving the mouse yourself, also ends the session.',
  'A paired phone or an access key cannot turn this on, approve actions, or control this computer. Only this signed-in computer can.',
  'Every action is written in the activity list below. What Sangam types is never written there.',
];

function toast(text, type = 'info') {
  showToast({ type, title: text });
}

async function call(path, options = {}) {
  const res = await apiFetch(`/computer-control${path}`, options);
  return res.json().catch(() => ({}));
}

function plainError(error) {
  const detail = typeof error?.message === 'string' ? error.message : '';
  if (error?.status === 403) {
    return detail && detail.length < 300 ? detail
      : 'This can only be changed from your signed-in session on this computer — a paired phone cannot use computer control.';
  }
  if (error?.status === 404) {
    return 'Computer control is not available in this copy of Sangam yet. Nothing was changed.';
  }
  if (error?.status === 0) {
    return 'Cannot reach Sangam. Is it still running? Nothing was changed.';
  }
  return detail && detail.length < 300 ? detail
    : 'Something went wrong. Nothing was changed — try again.';
}

export async function renderComputerControlSection(container) {
  container.innerHTML = `
    <h3 class="sp-section-title"><i class="fa-solid fa-keyboard" aria-hidden="true"></i>
      Computer control</h3>
    <p class="settings-hint">Let Sangam see this computer's screen and use
      its mouse and keyboard for you — opening apps, clicking, typing —
      while you watch. You stay in charge: it asks first, and you can
      stop it instantly.</p>
    <ul class="folder-safety-list">
      ${COMPUTER_SAFETY_WORDS.map((line) => `<li>${escapeHtml(line)}</li>`).join('')}
    </ul>
    <div data-cc-body><p class="settings-hint">Loading…</p></div>`;

  const body = container.querySelector('[data-cc-body]');
  let timer = null;
  let busy = false;

  function stopPolling() {
    if (timer) { clearInterval(timer); timer = null; }
  }

  async function act(fn, okMessage) {
    if (busy) return;
    busy = true;
    try {
      const result = await fn();
      if (okMessage) toast(result?.message || okMessage, 'success');
      await refresh();
    } catch (error) {
      toast(plainError(error), 'error');
    } finally {
      busy = false;
    }
  }

  function render(status, pending, activity) {
    if (!container.isConnected) { stopPolling(); return; }
    // Keep a screenshot/window view the owner just asked for
    // across activity refreshes.
    const keptView = body.querySelector('[data-cc-view]')?.innerHTML || '';
    const unavailable = !status.available;
    const sessionLeft = status.session_active && status.session_expires_at
      ? Math.max(0, Math.round(
          (Date.parse(status.session_expires_at) - Date.now()) / 60000))
      : 0;
    body.innerHTML = `
      ${unavailable ? `<p class="settings-hint" role="status"><strong>
        Computer control is not available on this computer yet.</strong>
        ${escapeHtml(status.unavailable_reason || '')}</p>` : ''}
      ${status.windows_unproven ? `<p class="settings-hint" role="status">
        This is new on Windows and has not been proven on your laptop yet.
        Try it with a harmless window first, keep your hand near the
        mouse, and use Stop now if anything looks wrong.</p>` : ''}
      <p class="settings-hint" role="status" data-cc-status>
        <strong>${status.enabled ? 'Computer control is ON.' : 'Computer control is OFF.'}</strong>
        ${status.enabled
          ? (status.approval_mode === 'per_session'
              ? (status.session_active
                  ? `Session scope is active for about ${sessionLeft} more minute(s). Steps since your last approval: ${status.steps_since_approval} of ${status.max_steps}.`
                  : 'No session scope is active, so Sangam will ask before acting.')
              : 'Sangam asks you before every click and typing action.')
          : 'Sangam cannot see your screen or move your mouse.'}
      </p>
      <fieldset class="folder-mode-fieldset" ${unavailable ? 'disabled' : ''}>
        <legend>When may Sangam click or type?</legend>
        <label class="approval-option">
          <input type="radio" name="cc-mode" value="per_action"
            ${status.approval_mode !== 'per_session' ? 'checked' : ''}>
          Ask me before every action (safest)
        </label>
        <label class="approval-option">
          <input type="radio" name="cc-mode" value="per_session"
            ${status.approval_mode === 'per_session' ? 'checked' : ''}>
          Ask me once for a short session, then act until it expires
          (delete/send/post/publish/buy still ask every time)
        </label>
      </fieldset>
      <div class="folder-grant-actions" style="flex-wrap:wrap;gap:var(--space-4)">
        ${status.enabled
          ? `<button type="button" class="btn-danger" data-cc-stop
               style="font-size:var(--text-base);padding:var(--space-5) var(--space-10)">Stop now</button>
             <button type="button" class="btn-secondary btn-sm" data-cc-off>Turn off</button>`
          : `<button type="button" class="btn-primary" data-cc-on
               ${unavailable ? 'disabled' : ''}>Turn on computer control</button>`}
        ${status.enabled && status.approval_mode === 'per_session'
            && !status.session_active
          ? `<label class="settings-hint">Session length
               <select data-cc-minutes aria-label="Session length in minutes">
                 <option value="5">5 minutes</option>
                 <option value="15" selected>15 minutes</option>
                 <option value="30">30 minutes</option>
                 <option value="60">60 minutes</option>
               </select></label>
             <button type="button" class="btn-primary btn-sm" data-cc-grant>
               Allow this session</button>`
          : ''}
        ${status.session_active
          ? `<button type="button" class="btn-secondary btn-sm" data-cc-revoke>
               End session now</button>`
          : ''}
        ${status.enabled && !unavailable
          ? `<button type="button" class="btn-secondary btn-sm" data-cc-windows>
               Show open windows</button>
             <button type="button" class="btn-secondary btn-sm" data-cc-shot>
               Take a screenshot</button>`
          : ''}
      </div>
      <div data-cc-view></div>
      <h4 class="sp-section-subtitle">Waiting for your approval</h4>
      <div data-cc-pending>
        ${pending.length ? `<ul class="folder-grant-list">${pending.map((item) => `
          <li class="folder-grant-row">
            <div class="folder-grant-main">
              <strong>${escapeHtml(item.summary)}</strong>
              <span class="settings-hint">${item.floor_kind
                ? 'This asks every time — there is no Always for it. '
                : ''}Approving allows exactly this one action.</span>
            </div>
            <div class="folder-grant-row-actions">
              <button type="button" class="btn-primary btn-sm"
                data-cc-approve="${escapeHtml(item.id)}">Approve</button>
              <button type="button" class="btn-secondary btn-sm"
                data-cc-deny="${escapeHtml(item.id)}">Deny</button>
            </div>
          </li>`).join('')}</ul>`
          : '<p class="settings-hint">Nothing is waiting. When Sangam wants to click or type, it will ask here.</p>'}
      </div>
      <h4 class="sp-section-subtitle">Activity</h4>
      <div data-cc-activity>
        ${activity.length ? `<ul class="folder-grant-list">${activity.map((item) => `
          <li class="folder-grant-row"><div class="folder-grant-main">
            <span>${escapeHtml(item.summary)}</span>
            <span class="settings-hint">${escapeHtml(item.outcome)}
              · ${escapeHtml(String(item.created_at || '').replace('T', ' ').slice(0, 19))}</span>
          </div></li>`).join('')}</ul>`
          : '<p class="settings-hint">No computer-control activity yet.</p>'}
      </div>`;

    if (keptView) {
      const view = body.querySelector('[data-cc-view]');
      if (view) view.innerHTML = keptView;
    }
    const mode = () => body.querySelector(
      'input[name="cc-mode"]:checked')?.value || 'per_action';
    body.querySelector('[data-cc-on]')?.addEventListener('click', async () => {
      const ok = await showConfirmDialog({
        title: 'Turn on computer control?',
        message: 'Sangam will be able to see this screen and, with your '
          + 'approval, use the mouse and keyboard. It asks first, '
          + 'delete/send/post/publish/buy always ask, and Stop now '
          + 'ends it instantly. You can turn it off any time.',
        confirmLabel: 'Turn on',
      }).catch(() => false);
      if (!ok) return;
      await act(() => call('/settings', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled: true, approval_mode: mode() }),
      }), 'Computer control is on. Sangam will ask you first.');
    });
    body.querySelector('[data-cc-stop]')?.addEventListener('click', () =>
      act(() => call('/stop', { method: 'POST' }),
        'Stopped. Computer control is off and nothing queued will run.'));
    body.querySelector('[data-cc-off]')?.addEventListener('click', () =>
      act(() => call('/settings', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled: false, approval_mode: mode() }),
      }), 'Computer control is off.'));
    body.querySelector('[data-cc-grant]')?.addEventListener('click', () => {
      const minutes = Number(
        body.querySelector('[data-cc-minutes]')?.value || 15);
      return act(() => call('/session', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ minutes }),
      }), `Session allowed for ${minutes} minutes. Stop now ends it instantly.`);
    });
    body.querySelector('[data-cc-revoke]')?.addEventListener('click', () =>
      act(() => call('/session', { method: 'DELETE' }),
        'Session ended. Sangam will ask before acting.'));
    body.querySelectorAll('[data-cc-approve]').forEach((btn) =>
      btn.addEventListener('click', () => act(
        () => call(`/pending/${encodeURIComponent(btn.dataset.ccApprove)}/approve`,
          { method: 'POST' }),
        'Approved. Ask Sangam to continue and it will do exactly that.')));
    body.querySelectorAll('[data-cc-deny]').forEach((btn) =>
      btn.addEventListener('click', () => act(
        () => call(`/pending/${encodeURIComponent(btn.dataset.ccDeny)}/deny`,
          { method: 'POST' }), 'Denied. Sangam will not do that.')));
    body.querySelector('[data-cc-windows]')?.addEventListener('click', async () => {
      const view = body.querySelector('[data-cc-view]');
      try {
        const result = await call('/action', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ action: 'windows' }),
        });
        view.innerHTML = `<ul class="folder-grant-list">${(result.windows || [])
          .map((w) => `<li class="folder-grant-row"><div class="folder-grant-main">
            <strong>${escapeHtml(w.title)}</strong>
            <span class="settings-hint">${escapeHtml(w.app || '')}</span>
            </div></li>`).join('') || '<li class="folder-grant-row">No open windows found.</li>'}</ul>`;
      } catch (error) { toast(plainError(error), 'error'); }
    });
    body.querySelector('[data-cc-shot]')?.addEventListener('click', async () => {
      const view = body.querySelector('[data-cc-view]');
      try {
        const result = await call('/action', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ action: 'screenshot' }),
        });
        view.innerHTML = `
          <p class="settings-hint">${escapeHtml(result.privacy_warning || '')}</p>
          <img alt="Picture of this computer's screen"
            style="max-width:100%;height:auto;border-radius:var(--radius-sm)"
            src="data:${escapeHtml(result.mime || 'image/jpeg')};base64,${result.image_base64 || ''}">`;
      } catch (error) { toast(plainError(error), 'error'); }
    });
    // Changing the mode while on re-saves it (and ends any session).
    body.querySelectorAll('input[name="cc-mode"]').forEach((radio) =>
      radio.addEventListener('change', () => {
        if (!status.enabled) return;
        act(() => call('/settings', {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ enabled: true, approval_mode: mode() }),
        }), 'Saved. Any session scope has ended.');
      }));
  }

  let lastSignature = '';
  async function refresh() {
    if (!container.isConnected) { stopPolling(); return; }
    try {
      const [status, pending, activity] = await Promise.all([
        call('/status'), call('/pending'), call('/activity'),
      ]);
      const signature = JSON.stringify([status, pending, activity]);
      if (signature === lastSignature) return;
      lastSignature = signature;
      render(status, pending.pending || [], activity.activity || []);
    } catch (error) {
      body.innerHTML = `<p class="settings-hint" role="status">${
        escapeHtml(plainError(error))}</p>`;
    }
  }

  await refresh();
  // Visible activity: pending approvals and the audit list stay
  // current while this section is open; polling stops with it.
  timer = setInterval(() => { if (!busy) refresh(); }, 4000);
}
