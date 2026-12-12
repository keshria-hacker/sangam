/**
 * Everyday section (P8-GAP-2) — quick notes, activity, and (behind
 * one disclosure) CalDAV sync + opt-in telemetry export. Plain
 * language first; secrets are write-only and never shown back.
 */
import { apiFetch, apiPost } from '../../shared/http.js';
import { showToast } from '../../shared/toast.js';
import { escapeHtml } from '../../shared/utils.js';

console.log('[Module] home/everyday.js loaded');

export async function renderEverydaySection(container) {
  container.innerHTML = `
    <section class="home-section" aria-label="Quick notes and activity">
      <h3>Quick notes</h3>
      <div class="sg-prompt-row">
        <input type="text" data-qn-title class="provider-key-input"
          placeholder="Note title" aria-label="Note title">
        <button type="button" class="btn-primary btn-sm" data-qn-add>Add note</button>
      </div>
      <textarea data-qn-body rows="2" class="sg-prompt-box"
        placeholder="Write it down…" aria-label="Note text"></textarea>
      <div data-qn-list><p class="settings-hint">Loading notes…</p></div>
      <h3>Recent activity</h3>
      <div data-activity><p class="settings-hint">Loading…</p></div>
      <details class="sg-panel sg-panel-collapse">
        <summary>Sync &amp; export (optional)</summary>
        <p class="settings-hint">CalDAV keeps your calendar in two-way sync
          with a server you choose. Telemetry export sends only activity
          metadata (never message text) to a collector you choose, only
          when you turn it on and press Export.</p>
        <div data-caldav></div>
        <div data-telemetry></div>
      </details>
    </section>`;
  const q = (sel) => container.querySelector(sel);

  async function loadNotes() {
    try {
      const data = await (await apiFetch('/quick-notes')).json();
      const notes = data.notes || [];
      q('[data-qn-list]').innerHTML = notes.length ? notes.map((n) => `
        <div class="home-card" data-note="${escapeHtml(n.id)}">
          <span class="home-card-title">${n.pinned ? 'Pinned · ' : ''}${escapeHtml(n.title)}</span>
          <span class="home-card-desc">${escapeHtml((n.body || '').slice(0, 160))}</span>
          <span>
            <button type="button" class="btn-secondary btn-sm" data-act="pin">${n.pinned ? 'Unpin' : 'Pin'}</button>
            <button type="button" class="btn-secondary btn-sm" data-act="share">${n.shared ? 'Shared — new link' : 'Share link'}</button>
            ${n.shared ? '<button type="button" class="btn-secondary btn-sm" data-act="revoke">Revoke</button>' : ''}
            <button type="button" class="btn-secondary btn-sm" data-act="delete">Delete</button>
          </span>
        </div>`).join('')
        : '<p class="settings-hint">No notes yet — add your first above.</p>';
      q('[data-qn-list]').querySelectorAll('[data-note]').forEach((card) => {
        const id = card.dataset.note;
        card.querySelectorAll('[data-act]').forEach((btn) => {
          btn.addEventListener('click', async () => {
            try {
              if (btn.dataset.act === 'pin') {
                const note = notes.find((n) => n.id === id);
                await apiFetch(`/quick-notes/${id}`, { method: 'PATCH',
                  body: JSON.stringify({ pinned: !note.pinned }) });
              } else if (btn.dataset.act === 'share') {
                const res = await (await apiPost(`/quick-notes/${id}/share`, { days: 7 })).json();
                await navigator.clipboard?.writeText(new URL(res.url, location.origin).href).catch(() => {});
                showToast({ type: 'success', title: 'Share link copied',
                  message: 'Anyone with the link can read this note for 7 days.' });
              } else if (btn.dataset.act === 'revoke') {
                await apiFetch(`/quick-notes/${id}/share`, { method: 'DELETE' });
              } else if (btn.dataset.act === 'delete') {
                await apiFetch(`/quick-notes/${id}`, { method: 'DELETE' });
              }
              await loadNotes();
            } catch (e) { showToast({ type: 'error', title: 'Note action failed', message: e.message }); }
          });
        });
      });
    } catch { q('[data-qn-list]').innerHTML = '<p class="settings-hint">Notes unavailable.</p>'; }
  }

  q('[data-qn-add]').addEventListener('click', async () => {
    try {
      await apiPost('/quick-notes', { title: q('[data-qn-title]').value,
        body: q('[data-qn-body]').value });
      q('[data-qn-title]').value = ''; q('[data-qn-body]').value = '';
      await loadNotes(); await loadActivity();
    } catch (e) { showToast({ type: 'error', title: 'Could not add note', message: e.message }); }
  });

  async function loadActivity() {
    try {
      const data = await (await apiFetch('/activity?limit=15')).json();
      const items = data.items || [];
      q('[data-activity]').innerHTML = items.length
        ? `<ul>${items.map((i) => `<li>${escapeHtml(i.kind)} · ${escapeHtml(i.title)} <span class="settings-hint">${escapeHtml((i.at || '').slice(0, 16).replace('T', ' '))}</span></li>`).join('')}</ul>`
        : '<p class="settings-hint">Nothing yet.</p>';
    } catch { q('[data-activity]').innerHTML = '<p class="settings-hint">Activity unavailable.</p>'; }
  }

  async function loadSync() {
    const host = q('[data-caldav]');
    try {
      const data = await (await apiFetch('/caldav/accounts')).json();
      const accounts = data.accounts || [];
      host.innerHTML = `<h4>CalDAV calendar sync</h4>` + (accounts.map((a) => `
        <p>${escapeHtml(a.name)} · ${escapeHtml(a.username)} @ ${escapeHtml(a.collection_url)}
          ${a.last_error ? `<span class="settings-hint">Last error: ${escapeHtml(a.last_error)}</span>` : ''}
          <button type="button" class="btn-secondary btn-sm" data-sync="${escapeHtml(a.id)}">Sync now</button>
          <button type="button" class="btn-secondary btn-sm" data-del="${escapeHtml(a.id)}">Remove</button></p>`).join('')
        || '<p class="settings-hint">No CalDAV calendar connected.</p>') + `
        <div class="sg-prompt-row">
          <input type="url" data-cd-url class="provider-key-input" placeholder="https://server/calendars/you/personal/" aria-label="CalDAV collection URL">
          <input type="text" data-cd-user class="provider-key-input" placeholder="Username" aria-label="CalDAV username">
          <input type="password" data-cd-pass class="provider-key-input" placeholder="Password (stored encrypted)" aria-label="CalDAV password">
          <button type="button" class="btn-secondary btn-sm" data-cd-add>Connect</button>
        </div>`;
      host.querySelector('[data-cd-add]').addEventListener('click', async () => {
        try {
          await apiPost('/caldav/accounts', { collection_url: host.querySelector('[data-cd-url]').value,
            username: host.querySelector('[data-cd-user]').value,
            password: host.querySelector('[data-cd-pass]').value });
          await loadSync();
        } catch (e) { showToast({ type: 'error', title: 'CalDAV not connected', message: e.message }); }
      });
      host.querySelectorAll('[data-sync]').forEach((b) => b.addEventListener('click', async () => {
        const res = await (await apiPost(`/caldav/accounts/${b.dataset.sync}/sync`, {})).json();
        showToast({ type: res.ok ? 'success' : 'error', title: 'CalDAV sync',
          message: res.ok ? `Pulled ${res.pulled}, pushed ${res.pushed}, conflicts ${res.conflicts.length}.`
            : (res.error || 'Sync failed') });
        await loadSync(); await loadActivity();
      }));
      host.querySelectorAll('[data-del]').forEach((b) => b.addEventListener('click', async () => {
        await apiFetch(`/caldav/accounts/${b.dataset.del}`, { method: 'DELETE' });
        await loadSync();
      }));
    } catch { host.innerHTML = '<p class="settings-hint">CalDAV unavailable.</p>'; }

    const tel = q('[data-telemetry]');
    try {
      const cfg = await (await apiFetch('/telemetry/config')).json();
      tel.innerHTML = `<h4>Telemetry export (off by default)</h4>
        <div class="sg-prompt-row">
          <select data-tel-kind class="provider-key-input" aria-label="Export kind">
            <option value="otlp"${cfg.kind === 'otlp' ? ' selected' : ''}>OpenTelemetry (OTLP)</option>
            <option value="langfuse"${cfg.kind === 'langfuse' ? ' selected' : ''}>Langfuse</option>
          </select>
          <input type="url" data-tel-url class="provider-key-input" value="${escapeHtml(cfg.endpoint || '')}"
            placeholder="https://collector.example/v1/traces" aria-label="Collector endpoint">
          <input type="password" data-tel-secret class="provider-key-input"
            placeholder="${cfg.secret_set ? 'Secret saved (encrypted)' : 'Secret (optional)'}" aria-label="Collector secret">
          <label class="kn-toggle"><input type="checkbox" data-tel-on${cfg.enabled ? ' checked' : ''}> On</label>
          <button type="button" class="btn-secondary btn-sm" data-tel-save>Save</button>
          <button type="button" class="btn-secondary btn-sm" data-tel-export>Export now</button>
        </div>
        ${cfg.last_error ? `<p class="settings-hint">Last error: ${escapeHtml(cfg.last_error)}</p>` : ''}`;
      tel.querySelector('[data-tel-save]').addEventListener('click', async () => {
        try {
          await apiFetch('/telemetry/config', { method: 'PUT', body: JSON.stringify({
            kind: tel.querySelector('[data-tel-kind]').value,
            endpoint: tel.querySelector('[data-tel-url]').value,
            secret: tel.querySelector('[data-tel-secret]').value || null,
            enabled: tel.querySelector('[data-tel-on]').checked }) });
          showToast({ type: 'success', title: 'Export settings saved' });
          await loadSync();
        } catch (e) { showToast({ type: 'error', title: 'Not saved', message: e.message }); }
      });
      tel.querySelector('[data-tel-export]').addEventListener('click', async () => {
        try {
          const res = await (await apiPost('/telemetry/export', {})).json();
          showToast({ type: res.ok ? 'success' : 'error', title: 'Telemetry export',
            message: res.ok ? `Sent metadata for ${res.events} events.` : (res.error || 'Failed') });
        } catch (e) { showToast({ type: 'error', title: 'Export failed', message: e.message }); }
      });
    } catch { tel.innerHTML = '<p class="settings-hint">Telemetry settings unavailable.</p>'; }
  }

  await Promise.all([loadNotes(), loadActivity(), loadSync()]);
}
