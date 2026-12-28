/**
 * Everyday section (P8-GAP-2) — quick notes, activity, and (behind
 * one disclosure) CalDAV sync + opt-in telemetry export. Plain
 * language first; secrets are write-only and never shown back.
 */
import { apiFetch, apiPatch, apiPost } from '../../shared/http.js';
import { addPasswordShowHide } from '../../shared/password_toggle.js';
import { showToast } from '../../shared/toast.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { copyTextToClipboard, escapeHtml, syncRovingTabStops } from '../../shared/utils.js';
import { rememberedCount, rememberCount, skeletonRows } from '../../shared/surface.js';


// P30-UI23: validation marks and focuses the blamed field.
function markInvalid(field) {
  if (!field) return;
  field.setAttribute('aria-invalid', 'true');
  const clear = () => field.removeAttribute('aria-invalid');
  field.addEventListener('input', clear, { once: true });
  field.addEventListener('change', clear, { once: true });
  field.focus();
}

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
          <input type="file" data-qn-import accept="application/json,.json" class="sr-only"></label>
      </div>
      <div data-qn-undo></div>
      <div data-qn-list>${skeletonRows(rememberedCount('home-notes', 2), 'sg-skel-note', 'Loading notes…')}</div>
      <h3>Recent activity</h3>
      <div data-activity>${skeletonRows(rememberedCount('home-activity', 2), 'sg-skel-row', 'Loading activity…')}</div>
      <details class="sg-panel sg-panel-collapse">
        <summary>Calendar sync &amp; activity sharing (optional)</summary>
        <p class="settings-hint">Calendar sync (CalDAV) keeps your calendar the same
          here and on a server you choose. Activity sharing (telemetry)
          sends only counts and timings — never message text — to a
          collector you choose, only when you turn it on and press Export.</p>
        <div data-caldav></div>
        <div data-telemetry></div>
      </details>
    </section>`;
  const q = (sel) => container.querySelector(sel);

  // P12-CAPABILITY: notes can be searched, read in full, edited in
  // place, and a delete can be undone. Before this the card showed
  // 160 characters with no way to open, edit or recover a note.
  let noteQuery = '';
  let noteLimit = 5; // FIX6: Home shows the first few notes; more on ask
  let notesSeq = 0;
  async function loadNotes() {
    const seq = ++notesSeq;
    // An open editor's typed words survive a refresh (search,
    // show-more, another note's action) instead of vanishing.
    const openEditors = new Map();
    q('[data-qn-list]').querySelectorAll('[data-note]').forEach((card) => {
      const editor = card.querySelector('[data-qn-editor]');
      if (editor && !editor.hidden) {
        openEditors.set(card.dataset.note, {
          title: card.querySelector('[data-qn-edit-title]').value,
          body: card.querySelector('[data-qn-edit-body]').value,
        });
      }
    });
    try {
      const params = new URLSearchParams({ limit: String(noteLimit) });
      if (noteQuery) params.set('q', noteQuery);
      const data = await (await apiFetch(`/quick-notes?${params}`)).json();
      if (seq !== notesSeq) return;
      const notes = data.notes || [];
      if (!noteQuery) rememberCount('home-notes', Math.min(notes.length, 5));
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
              aria-label="Note title">
            <textarea data-qn-edit-body rows="4" class="sg-prompt-box"
              aria-label="Note text"></textarea>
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
          more.addEventListener('click', () => { more.disabled = true; noteLimit += 10; loadNotes(); });
          q('[data-qn-list]').appendChild(more);
        }
      }
      for (const [id, draft] of openEditors) {
        const card = q('[data-qn-list]').querySelector(`[data-note="${CSS.escape(id)}"]`);
        if (!card) continue;
        card.querySelector('[data-qn-editor]').hidden = false;
        card.querySelector('[data-qn-actions]').hidden = true;
        card.querySelector('[data-qn-text]').hidden = true;
        card.querySelector('[data-qn-edit-title]').value = draft.title;
        card.querySelector('[data-qn-edit-body]').value = draft.body;
      }
      syncRovingTabStops(q('[data-qn-list]'), '[data-qn-action]');
      q('[data-qn-list]').querySelectorAll('[data-note]').forEach((card) => {
        const id = card.dataset.note;
        const note = notes.find((n) => n.id === id);
        card.querySelectorAll('[data-act]').forEach((btn) => {
          btn.addEventListener('click', async () => {
            if (btn.disabled) return;
            try {
              if (btn.dataset.act === 'edit') {
                // FIX43-D: the hidden editor no longer duplicates
                // every note body in the DOM (20,000-char cap);
                // it is filled from the note when editing starts.
                // A restored draft already fills + shows it, and
                // its Edit button is hidden then, so this never
                // overwrites typed words.
                card.querySelector('[data-qn-edit-title]').value = note.title;
                card.querySelector('[data-qn-edit-body]').value = note.body || '';
                card.querySelector('[data-qn-editor]').hidden = false;
                card.querySelector('[data-qn-actions]').hidden = true;
                card.querySelector('[data-qn-text]').hidden = true;
                card.querySelector('[data-qn-edit-title]').focus();
                return;
              }
              if (btn.dataset.act === 'cancel') {
                const dirty = card.querySelector('[data-qn-edit-title]').value !== note.title
                  || card.querySelector('[data-qn-edit-body]').value !== (note.body || '');
                if (dirty && !await showConfirmDialog({
                  title: 'Discard your changes?',
                  message: 'The words you typed in this note will be lost.',
                  confirmLabel: 'Discard changes',
                })) return;
                // Close the editor first so the refresh does not
                // faithfully restore the discarded draft.
                card.querySelector('[data-qn-editor]').hidden = true;
                await loadNotes(); return;
              }
              // Every write below fires once: a pin double-click
              // toggled twice, share minted two links, delete
              // opened two confirmations.
              btn.disabled = true;
              if (btn.dataset.act === 'save') {
                const titleInput = card.querySelector('[data-qn-edit-title]');
                if (!titleInput.value.trim()) {
                  btn.disabled = false;
                  showToast({ type: 'error', title: 'Give the note a title first' });
                  markInvalid(titleInput);
                  return;
                }
                await apiPatch(`/quick-notes/${id}`, {
                  title: titleInput.value.trim(),
                  body: card.querySelector('[data-qn-edit-body]').value });
                card.querySelector('[data-qn-editor]').hidden = true;
                showToast({ type: 'success', title: 'Note saved' });
              } else if (btn.dataset.act === 'pin') {
                await apiPatch(`/quick-notes/${id}`, { pinned: !note.pinned });
              } else if (btn.dataset.act === 'share') {
                const res = await (await apiPost(`/quick-notes/${id}/share`, { days: 7 })).json();
                const link = new URL(res.url, location.origin).href;
                try {
                  await copyTextToClipboard(link);
                  showToast({ type: 'success', title: 'Share link copied',
                    message: 'Anyone with the link can read a snapshot of this note as it is now, for 7 days. Later edits stay private.' });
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
                if (!ok) { btn.disabled = false; return; }
                await apiFetch(`/quick-notes/${id}`, { method: 'DELETE' });
                const undoBar = q('[data-qn-undo]');
                undoBar.innerHTML = `<p class="settings-hint">Note deleted.
                  <button type="button" class="btn-secondary btn-sm"
                    data-qn-undo-btn>Undo</button></p>`;
                const undoBtn = undoBar.querySelector('[data-qn-undo-btn]');
                undoBtn.addEventListener('click', async () => {
                  if (undoBtn.disabled) return;
                  undoBtn.disabled = true;
                  try {
                    // Undo restores title/body/pin. A share link is NOT
                    // restored — the old link stays dead, on purpose.
                    await apiPost('/quick-notes', { title: note.title,
                      body: note.body, pinned: note.pinned });
                    undoBar.innerHTML = '';
                    await loadNotes();
                  } catch (e) {
                    undoBtn.disabled = false;
                    showToast({ type: 'error', title: 'Note not restored', message: e.message });
                  }
                });
              }
              await loadNotes();
            } catch (e) { btn.disabled = false; showToast({ type: 'error', title: 'Note action failed', message: e.message }); }
          });
        });
      });
    } catch {
      if (seq !== notesSeq) return;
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
      noteLimit = 5;
      loadNotes();
    }, 300);
  });

  q('[data-qn-export]').addEventListener('click', async (event) => {
    const btn = event.currentTarget;
    if (btn.disabled) return;
    btn.disabled = true;
    try {
      // RAY judge: an error reply ({detail}) was saved
      // as the notes export; refuse it plainly instead.
      const response = await apiFetch('/quick-notes/export');
      const data = await response.json().catch(() => null);
      if (!response.ok || !data || data.detail) {
        throw new Error('Your notes could not be exported — '
          + 'nothing was downloaded. Try again.');
      }
      const url = URL.createObjectURL(new Blob(
        [JSON.stringify(data, null, 2)], { type: 'application/json' }));
      const a = document.createElement('a');
      a.href = url; a.download = 'sangam-quick-notes.json'; a.click();
      URL.revokeObjectURL(url);
    } catch (e) { showToast({ type: 'error', title: 'Notes not exported', message: e.message }); }
    finally { btn.disabled = false; }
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
      confirmLabel: 'Import', danger: false,
    })) return;
    try {
      const payload = JSON.parse(await file.text());
      const result = await (await apiPost('/quick-notes/import', payload)).json();
      if (result.detail) throw new Error(result.detail);
      showToast({ type: 'success', title: 'Notes imported',
        message: `${result.imported} added, `
          + `${result.skipped_duplicates} already here, `
          + `${result.skipped_invalid} could not be read.` });
      noteLimit = 5;
      await loadNotes();
    } catch (e) { showToast({ type: 'error', title: 'Notes not imported', message: e.message }); }
  });

  q('[data-qn-add]').addEventListener('click', async (event) => {
    const btn = event.currentTarget;
    if (btn.disabled) return;
    const titleInput = q('[data-qn-title]');
    const bodyInput = q('[data-qn-body]');
    if (!titleInput.value.trim()) {
      showToast({ type: 'error', title: 'Give the note a title first' });
      markInvalid(titleInput);
      return;
    }
    const sentTitle = titleInput.value;
    const sentBody = bodyInput.value;
    btn.disabled = true;
    try {
      await apiPost('/quick-notes', { title: sentTitle.trim(), body: sentBody });
      // Clear only what was sent; words typed while saving stay.
      if (titleInput.value === sentTitle) titleInput.value = '';
      if (bodyInput.value === sentBody) bodyInput.value = '';
      await loadNotes(); await loadActivity();
    } catch (e) { showToast({ type: 'error', title: 'Could not add note', message: e.message }); }
    finally { btn.disabled = false; }
  });

  async function loadActivity() {
    try {
      const data = await (await apiFetch('/activity?limit=6')).json();
      const items = data.items || [];
      rememberCount('home-activity', items.length);
      q('[data-activity]').innerHTML = items.length
        ? `<ul>${items.map((i) => `<li>${escapeHtml(i.kind)} · ${escapeHtml(i.title)} <span class="settings-hint">${escapeHtml((i.at || '').slice(0, 16).replace('T', ' '))}</span></li>`).join('')}</ul>`
        : '<p class="settings-hint">Nothing yet.</p>';
    } catch {
      q('[data-activity]').innerHTML = `<p class="settings-hint" role="alert">Activity could not be loaded just now.
        <button type="button" class="btn-secondary btn-sm" data-activity-retry>Try again</button></p>`;
      q('[data-activity-retry]')?.addEventListener('click', () => loadActivity());
    }
  }

  // CalDAV and telemetry reload separately: reloading both wiped
  // whatever was typed in the other form.
  async function loadCaldav(clearForm = false) {
    const host = q('[data-caldav]');
    const typed = clearForm ? null : {
      url: host.querySelector('[data-cd-url]')?.value || '',
      user: host.querySelector('[data-cd-user]')?.value || '',
      pass: host.querySelector('[data-cd-pass]')?.value || '',
    };
    try {
      const data = await (await apiFetch('/caldav/accounts')).json();
      const accounts = data.accounts || [];
      host.innerHTML = `<h4>CalDAV calendar sync</h4>` + (accounts.map((a) => `
        <p>${escapeHtml(a.name)} · ${escapeHtml(a.username)} @ ${escapeHtml(a.collection_url)}
          ${a.last_error ? `<span class="settings-hint">Last error: ${escapeHtml(a.last_error)}</span>` : ''}
          <button type="button" class="btn-secondary btn-sm" data-sync="${escapeHtml(a.id)}" aria-label="Sync now: ${escapeHtml(a.name)}">Sync now</button>
          <button type="button" class="btn-secondary btn-sm" data-del="${escapeHtml(a.id)}" aria-label="Remove CalDAV account ${escapeHtml(a.name)}">Remove</button></p>`).join('')
        || '<p class="settings-hint">No CalDAV calendar connected.</p>') + `
        <div class="sg-prompt-row">
          <input type="url" data-cd-url class="provider-key-input" placeholder="https://server/calendars/you/personal/" aria-label="CalDAV collection URL">
          <input type="text" data-cd-user class="provider-key-input" placeholder="Username" aria-label="CalDAV username">
          <input type="password" data-cd-pass class="provider-key-input" placeholder="Password (stored encrypted)" aria-label="CalDAV password">
          <button type="button" class="btn-secondary btn-sm" data-cd-add>Connect</button>
        </div>`;
      if (typed) {
        host.querySelector('[data-cd-url]').value = typed.url;
        host.querySelector('[data-cd-user]').value = typed.user;
        host.querySelector('[data-cd-pass]').value = typed.pass;
      }
      addPasswordShowHide(host.querySelector('[data-cd-pass]'));
      host.querySelector('[data-cd-add]').addEventListener('click', async (event) => {
        const btn = event.currentTarget;
        if (btn.disabled) return;
        const urlInput = host.querySelector('[data-cd-url]');
        const userInput = host.querySelector('[data-cd-user]');
        const passInput = host.querySelector('[data-cd-pass]');
        const missing = !urlInput.value.trim() ? urlInput
          : !userInput.value.trim() ? userInput
          : !passInput.value ? passInput : null;
        if (missing) {
          showToast({ type: 'error', title: 'Fill in the CalDAV address, username and password first' });
          markInvalid(missing);
          return;
        }
        btn.disabled = true;
        try {
          await apiPost('/caldav/accounts', { collection_url: urlInput.value.trim(),
            username: userInput.value.trim(),
            password: host.querySelector('[data-cd-pass]').value });
          await loadCaldav(true);
        } catch (e) { btn.disabled = false; showToast({ type: 'error', title: 'CalDAV not connected', message: e.message }); }
      });
      host.querySelectorAll('[data-sync]').forEach((b) => b.addEventListener('click', async () => {
        if (b.disabled) return;
        b.disabled = true;
        try {
          const res = await (await apiPost(`/caldav/accounts/${b.dataset.sync}/sync`, {})).json();
          showToast({ type: res.ok ? 'success' : 'error', title: 'CalDAV sync',
            message: res.ok ? `Pulled ${res.pulled}, pushed ${res.pushed}, conflicts ${(res.conflicts || []).length}.`
              : (res.error || 'Sync failed') });
        } catch (e) {
          // This had no error handling: a refusal said nothing.
          showToast({ type: 'error', title: 'CalDAV sync failed', message: e.message });
        }
        await loadCaldav(); await loadActivity();
      }));
      host.querySelectorAll('[data-del]').forEach((b) => b.addEventListener('click', async () => {
        if (b.disabled) return;
        b.disabled = true;
        const name = b.getAttribute('aria-label').replace('Remove CalDAV account ', '');
        const ok = await showConfirmDialog({
          title: 'Remove this CalDAV account?',
          message: `“${name}” will stop syncing. Events already in Sangam stay.`,
          confirmLabel: 'Remove',
        });
        if (!ok) { b.disabled = false; return; }
        try {
          await apiFetch(`/caldav/accounts/${b.dataset.del}`, { method: 'DELETE' });
          await loadCaldav();
        } catch (e) {
          b.disabled = false;
          showToast({ type: 'error', title: 'CalDAV account could not be removed',
            message: e?.message || String(e) });
        }
      }));
    } catch {
      host.innerHTML = `<p class="settings-hint" role="alert">Calendar sync could not be loaded just now.
        <button type="button" class="btn-secondary btn-sm" data-caldav-retry>Try again</button></p>`;
      host.querySelector('[data-caldav-retry]')?.addEventListener('click', () => loadCaldav());
    }

  }

  async function loadTelemetry() {
    const tel = q('[data-telemetry]');
    try {
      const cfg = await (await apiFetch('/telemetry/config')).json();
      tel.innerHTML = `<h4>Send activity measurements (telemetry, off by default)</h4>
        <div class="sg-prompt-row">
          <select data-tel-kind class="provider-key-input" aria-label="How measurements are sent">
            <option value="otlp"${cfg.kind === 'otlp' ? ' selected' : ''}>OpenTelemetry (OTLP)</option>
            <option value="langfuse"${cfg.kind === 'langfuse' ? ' selected' : ''}>Langfuse</option>
          </select>
          <input type="url" data-tel-url class="provider-key-input" value="${escapeHtml(cfg.endpoint || '')}"
            placeholder="https://collector.example/v1/traces" aria-label="Collector address">
          <input type="password" data-tel-secret class="provider-key-input"
            placeholder="${cfg.secret_set ? 'Secret saved (encrypted)' : 'Secret (optional)'}" aria-label="Collector secret">
          <label class="kn-toggle"><input type="checkbox" data-tel-on${cfg.enabled ? ' checked' : ''}> On</label>
          <button type="button" class="btn-secondary btn-sm" data-tel-save aria-label="Save settings: activity-sharing settings">Save settings</button>
          <button type="button" class="btn-secondary btn-sm" data-tel-export>Export now</button>
        </div>
        ${cfg.last_error ? `<p class="settings-hint">Last error: ${escapeHtml(cfg.last_error)}</p>` : ''}`;
      addPasswordShowHide(tel.querySelector('[data-tel-secret]'), 'secret');
      tel.querySelector('[data-tel-save]').addEventListener('click', async (event) => {
        const btn = event.currentTarget;
        if (btn.disabled) return;
        const endpointInput = tel.querySelector('[data-tel-url]');
        if (tel.querySelector('[data-tel-on]').checked && !endpointInput.value.trim()) {
          showToast({ type: 'error', title: 'Set a collector address before turning export on' });
          markInvalid(endpointInput);
          return;
        }
        btn.disabled = true;
        try {
          await apiFetch('/telemetry/config', { method: 'PUT', body: JSON.stringify({
            kind: tel.querySelector('[data-tel-kind]').value,
            endpoint: tel.querySelector('[data-tel-url]').value,
            secret: tel.querySelector('[data-tel-secret]').value || null,
            enabled: tel.querySelector('[data-tel-on]').checked }) });
          showToast({ type: 'success', title: 'Export settings saved' });
          await loadTelemetry();
        } catch (e) { btn.disabled = false; showToast({ type: 'error', title: 'Not saved', message: e.message }); }
      });
      tel.querySelector('[data-tel-export]').addEventListener('click', async (event) => {
        const btn = event.currentTarget;
        if (btn.disabled) return;
        btn.disabled = true;
        try {
          const res = await (await apiPost('/telemetry/export', {})).json();
          showToast({ type: res.ok ? 'success' : 'error', title: 'Activity measurements',
            message: res.ok ? `Sent metadata for ${res.events} events.` : (res.error || 'Failed') });
        } catch (e) { showToast({ type: 'error', title: 'Export failed', message: e.message }); }
        finally { btn.disabled = false; }
      });
    } catch {
      tel.innerHTML = `<p class="settings-hint" role="alert">Activity-sharing settings could not be loaded just now.
        <button type="button" class="btn-secondary btn-sm" data-tel-retry>Try again</button></p>`;
      tel.querySelector('[data-tel-retry]')?.addEventListener('click', () => loadTelemetry());
    }
  }

  const loadSync = () => Promise.all([loadCaldav(), loadTelemetry()]);

  await Promise.all([loadNotes(), loadActivity(), loadSync()]);
  // FIX6: remember the settled height so the next open reserves
  // it before this section's template paints (filled Home CLS).
  container.style.minHeight = '';
  try {
    localStorage.setItem(
      `sg-home-everyday-h-${window.innerWidth <= 760 ? 'm' : 'd'}`,
      String(Math.round(container.getBoundingClientRect().height)));
  } catch { /* private mode */ }
}
