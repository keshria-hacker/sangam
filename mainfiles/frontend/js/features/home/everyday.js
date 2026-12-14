/**
 * Everyday section (P8-GAP-2) — quick notes, activity, and (behind
 * one disclosure) CalDAV sync + opt-in telemetry export. Plain
 * language first; secrets are write-only and never shown back.
 */
import { apiFetch, apiPatch, apiPost } from '../../shared/http.js';
import { showToast } from '../../shared/toast.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { escapeHtml, syncRovingTabStops } from '../../shared/utils.js';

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
      <div class="sg-prompt-row">
        <input type="search" data-qn-search class="provider-key-input"
          placeholder="Search notes…" aria-label="Search notes">
      </div>
      <div class="sg-prompt-row">
        <button type="button" class="btn-secondary btn-sm" data-qn-export>Export notes</button>
        <label class="btn-secondary btn-sm">Import notes
          <input type="file" data-qn-import accept="application/json,.json" hidden></label>
      </div>
      <div data-qn-undo></div>
      <div data-qn-list><p class="settings-hint" role="status">Loading notes…</p></div>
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

  // P12-CAPABILITY: notes can be searched, read in full, edited in
  // place, and a delete can be undone. Before this the card showed
  // 160 characters with no way to open, edit or recover a note.
  let noteQuery = '';
  let noteLimit = 50;
  async function loadNotes() {
    try {
      const params = new URLSearchParams({ limit: String(noteLimit) });
      if (noteQuery) params.set('q', noteQuery);
      const data = await (await apiFetch(`/quick-notes?${params}`)).json();
      const notes = data.notes || [];
      q('[data-qn-list]').innerHTML = notes.length ? notes.map((n) => `
        <div class="home-card" data-note="${escapeHtml(n.id)}">
          <span class="home-card-title">${n.pinned ? 'Pinned · ' : ''}${escapeHtml(n.title)}</span>
          <span class="home-card-desc" data-qn-text>${escapeHtml(n.body || '')}</span>
          <span data-qn-actions>
            <button type="button" class="btn-secondary btn-sm" data-act="edit" data-qn-action aria-label="Edit note ${escapeHtml(n.title)}">Edit</button>
            <button type="button" class="btn-secondary btn-sm" data-act="pin" data-qn-action aria-label="${n.pinned ? 'Unpin' : 'Pin'} note ${escapeHtml(n.title)}">${n.pinned ? 'Unpin' : 'Pin'}</button>
            <button type="button" class="btn-secondary btn-sm" data-act="share" data-qn-action aria-label="Share link for note ${escapeHtml(n.title)}">${n.shared ? 'Shared — new link' : 'Share link'}</button>
            ${n.shared ? `<button type="button" class="btn-secondary btn-sm" data-act="revoke" data-qn-action aria-label="Revoke share link for note ${escapeHtml(n.title)}">Revoke</button>` : ''}
            <button type="button" class="btn-secondary btn-sm" data-act="delete" data-qn-action aria-label="Delete note ${escapeHtml(n.title)}">Delete</button>
          </span>
          <span data-qn-editor hidden>
            <input type="text" data-qn-edit-title class="provider-key-input"
              value="${escapeHtml(n.title)}" aria-label="Note title">
            <textarea data-qn-edit-body rows="4" class="sg-prompt-box"
              aria-label="Note text">${escapeHtml(n.body || '')}</textarea>
            <button type="button" class="btn-primary btn-sm" data-act="save" aria-label="Save note ${escapeHtml(n.title)}">Save note</button>
            <button type="button" class="btn-secondary btn-sm" data-act="cancel" aria-label="Cancel editing note ${escapeHtml(n.title)}">Cancel</button>
          </span>
        </div>`).join('')
        : `<p class="settings-hint">${noteQuery
          ? 'No notes match that search.'
          : 'No notes yet — add your first above.'}</p>`;
      if (notes.length) {
        // P19-EVERYDAY: exact total + a way past the first page.
        const foot = document.createElement('p');
        foot.className = 'settings-hint';
        foot.textContent = `Showing ${notes.length} of ${data.total ?? notes.length} notes.`;
        q('[data-qn-list]').appendChild(foot);
        if (data.has_more) {
          const more = document.createElement('button');
          more.type = 'button';
          more.className = 'btn-secondary btn-sm';
          more.textContent = 'Show more notes';
          more.addEventListener('click', () => { noteLimit += 50; loadNotes(); });
          q('[data-qn-list]').appendChild(more);
        }
      }
      syncRovingTabStops(q('[data-qn-list]'), '[data-qn-action]');
      q('[data-qn-list]').querySelectorAll('[data-note]').forEach((card) => {
        const id = card.dataset.note;
        const note = notes.find((n) => n.id === id);
        card.querySelectorAll('[data-act]').forEach((btn) => {
          btn.addEventListener('click', async () => {
            try {
              if (btn.dataset.act === 'edit') {
                card.querySelector('[data-qn-editor]').hidden = false;
                card.querySelector('[data-qn-actions]').hidden = true;
                card.querySelector('[data-qn-text]').hidden = true;
                card.querySelector('[data-qn-edit-title]').focus();
                return;
              }
              if (btn.dataset.act === 'cancel') { await loadNotes(); return; }
              if (btn.dataset.act === 'save') {
                await apiPatch(`/quick-notes/${id}`, {
                  title: card.querySelector('[data-qn-edit-title]').value,
                  body: card.querySelector('[data-qn-edit-body]').value });
                showToast({ type: 'success', title: 'Note saved' });
              } else if (btn.dataset.act === 'pin') {
                await apiPatch(`/quick-notes/${id}`, { pinned: !note.pinned });
              } else if (btn.dataset.act === 'share') {
                const res = await (await apiPost(`/quick-notes/${id}/share`, { days: 7 })).json();
                const link = new URL(res.url, location.origin).href;
                try {
                  await navigator.clipboard.writeText(link);
                  showToast({ type: 'success', title: 'Share link copied',
                    message: 'Anyone with the link can read this note for 7 days.' });
                } catch {
                  showToast({ type: 'error', title: 'Sharing is on, but the link could not be copied',
                    message: link });
                }
              } else if (btn.dataset.act === 'revoke') {
                await apiFetch(`/quick-notes/${id}/share`, { method: 'DELETE' });
              } else if (btn.dataset.act === 'delete') {
                const ok = await showConfirmDialog({
                  title: 'Delete this note?',
                  message: `“${note.title}” will be deleted. You can undo right after.`,
                  confirmLabel: 'Delete',
                });
                if (!ok) return;
                await apiFetch(`/quick-notes/${id}`, { method: 'DELETE' });
                const undoBar = q('[data-qn-undo]');
                undoBar.innerHTML = `<p class="settings-hint">Note deleted.
                  <button type="button" class="btn-secondary btn-sm"
                    data-qn-undo-btn>Undo</button></p>`;
                undoBar.querySelector('[data-qn-undo-btn]')
                  .addEventListener('click', async () => {
                    // Undo restores title/body/pin. A share link is NOT
                    // restored — the old link stays dead, on purpose.
                    await apiPost('/quick-notes', { title: note.title,
                      body: note.body, pinned: note.pinned });
                    undoBar.innerHTML = '';
                    await loadNotes();
                  });
              }
              await loadNotes();
            } catch (e) { showToast({ type: 'error', title: 'Note action failed', message: e.message }); }
          });
        });
      });
    } catch {
      const list = q('[data-qn-list]');
      list.innerHTML = `<p class="settings-hint" role="alert">Notes could not be loaded just now.
        <button type="button" class="btn-secondary btn-sm" data-qn-retry>Try again</button></p>`;
      list.querySelector('[data-qn-retry]')?.addEventListener('click', () => loadNotes());
    }
  }

  let noteSearchTimer = null;
  q('[data-qn-search]').addEventListener('input', (e) => {
    clearTimeout(noteSearchTimer);
    noteSearchTimer = setTimeout(() => {
      noteQuery = e.target.value.trim();
      noteLimit = 50;
      loadNotes();
    }, 300);
  });

  q('[data-qn-export]').addEventListener('click', async () => {
    try {
      const data = await (await apiFetch('/quick-notes/export')).json();
      const url = URL.createObjectURL(new Blob(
        [JSON.stringify(data, null, 2)], { type: 'application/json' }));
      const a = document.createElement('a');
      a.href = url; a.download = 'sangam-quick-notes.json'; a.click();
      URL.revokeObjectURL(url);
    } catch (e) { showToast({ type: 'error', title: 'Notes not exported', message: e.message }); }
  });
  q('[data-qn-import]').addEventListener('change', async (event) => {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (!file) return;
    if (!await showConfirmDialog({
      title: 'Import notes?',
      message: 'Notes from this file will be added. Notes already here '
        + 'stay and are not duplicated; nothing is deleted. Imported '
        + 'notes are private — no share links come with them.',
      confirmLabel: 'Import',
    })) return;
    try {
      const payload = JSON.parse(await file.text());
      const result = await (await apiPost('/quick-notes/import', payload)).json();
      if (result.detail) throw new Error(result.detail);
      showToast({ type: 'success', title: 'Notes imported',
        message: `${result.imported} added, `
          + `${result.skipped_duplicates} already here, `
          + `${result.skipped_invalid} could not be read.` });
      noteLimit = 50;
      await loadNotes();
    } catch (e) { showToast({ type: 'error', title: 'Notes not imported', message: e.message }); }
  });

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
    } catch {
      q('[data-activity]').innerHTML = `<p class="settings-hint" role="alert">Activity could not be loaded just now.
        <button type="button" class="btn-secondary btn-sm" data-activity-retry>Try again</button></p>`;
      q('[data-activity-retry]')?.addEventListener('click', () => loadActivity());
    }
  }

  async function loadSync() {
    const host = q('[data-caldav]');
    try {
      const data = await (await apiFetch('/caldav/accounts')).json();
      const accounts = data.accounts || [];
      host.innerHTML = `<h4>CalDAV calendar sync</h4>` + (accounts.map((a) => `
        <p>${escapeHtml(a.name)} · ${escapeHtml(a.username)} @ ${escapeHtml(a.collection_url)}
          ${a.last_error ? `<span class="settings-hint">Last error: ${escapeHtml(a.last_error)}</span>` : ''}
          <button type="button" class="btn-secondary btn-sm" data-sync="${escapeHtml(a.id)}" aria-label="Sync ${escapeHtml(a.name)} now">Sync now</button>
          <button type="button" class="btn-secondary btn-sm" data-del="${escapeHtml(a.id)}" aria-label="Remove CalDAV account ${escapeHtml(a.name)}">Remove</button></p>`).join('')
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
        const name = b.getAttribute('aria-label').replace('Remove CalDAV account ', '');
        const ok = await showConfirmDialog({
          title: 'Remove this CalDAV account?',
          message: `“${name}” will stop syncing. Events already in Sangam stay.`,
          confirmLabel: 'Remove',
        });
        if (!ok) return;
        try {
          await apiFetch(`/caldav/accounts/${b.dataset.del}`, { method: 'DELETE' });
          await loadSync();
        } catch (e) {
          showToast({ type: 'error', title: 'CalDAV account could not be removed',
            message: e?.message || String(e) });
        }
      }));
    } catch {
      host.innerHTML = `<p class="settings-hint" role="alert">CalDAV could not be loaded just now.
        <button type="button" class="btn-secondary btn-sm" data-caldav-retry>Try again</button></p>`;
      host.querySelector('[data-caldav-retry]')?.addEventListener('click', () => loadSync());
    }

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
