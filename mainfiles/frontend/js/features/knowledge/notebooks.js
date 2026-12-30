/**
 * Notebooks + Memory V2 UI for the Knowledge tab (Batch 4).
 *
 * Wired from knowledge.js the same way the Study section wires learn.js:
 * a dynamic import that calls initNotebooks/initMemoryTools with the
 * tab body element. All API calls go through apiFetch (raw Response —
 * .json() is always awaited before reading fields) and all toasts use
 * the object form showToast({ message }).
 */
import { apiFetch } from '../../shared/http.js';
import { escapeHtml, setWorkspaceDraftStatus, syncRovingTabStops, plural } from '../../shared/utils.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { showToast } from '../../shared/toast.js';
import { popOverlayHistory, pushOverlayHistory } from '../../shared/focus_trap.js';

// RX-E: phone Back closes the open note (its Close note twin),
// asking about unsaved note words first, instead of switching tab
// underneath and leaving the note open unseen (measured 390px).
// One stable closer per detail box; a note already navigated away
// from lets Back continue to the previous tab.
const noteBack = new WeakMap();
function armNoteBack(box, handler) {
  let rec = noteBack.get(box);
  if (!rec) {
    rec = {};
    rec.closer = () => {
      if (!box.isConnected || !box.firstElementChild || !box.offsetParent) {
        history.back();
        return;
      }
      void rec.handler(rec.closer);
    };
    noteBack.set(box, rec);
  }
  rec.handler = handler;
  pushOverlayHistory(rec.closer);
  return rec;
}
function disarmNoteBack(box) {
  const rec = box && noteBack.get(box);
  if (rec) popOverlayHistory(rec.closer);
}
function noteDetailDirty(box) {
  const rec = box && noteBack.get(box);
  return Boolean(rec?.dirty?.());
}


// P24-UI17: validation marks and focuses the blamed field (the
// toast/status words stay); typing or picking a file clears it.
function markInvalid(field) {
  if (!field) return;
  field.setAttribute('aria-invalid', 'true');
  const clear = () => field.removeAttribute('aria-invalid');
  field.addEventListener('input', clear, { once: true });
  field.addEventListener('change', clear, { once: true });
  field.focus();
}

// P41-AUTO-AGENT: one idempotency key per spend intent, kept
// while the outcome is unknown and rotated after success.
const intentKeys = new Map();
function intentKey(scope) {
  if (!intentKeys.has(scope)) {
    intentKeys.set(scope, globalThis.crypto?.randomUUID?.()
      || `k-${Date.now()}-${Math.random().toString(36).slice(2)}`);
  }
  return intentKeys.get(scope);
}
function clearIntentKey(scope) { intentKeys.delete(scope); }

const notebookReads = new WeakMap();
const noteDraftStates = new WeakMap();
let noteUnloadWired = false;
const notebookForms = {
  note: { fields: ['nbNoteTitle', 'nbNoteContent'], button: 'nbNoteBtn' },
  source: { fields: ['nbSourceKind', 'nbSourceRef', 'nbSourceMode'], button: 'nbAddSourceBtn' },
  chat: { fields: ['nbFromChatId', 'nbFromChatMsg'], button: 'nbFromChatBtn' },
  transform: { fields: ['nbTransformName', 'nbTransformPrompt'], button: 'nbTransformBtn' },
};

function beginRead(box) {
  const request = Symbol();
  notebookReads.set(box, request);
  return () => box.isConnected && notebookReads.get(box) === request;
}

function el(bodyEl, id) {
  return bodyEl.querySelector(`#${id}`);
}

function errMessage(err) {
  return err?.message || String(err);
}

// ---------------------------------------------------------------- notebooks

export function initNotebooks(bodyEl) {
  const createBtn = el(bodyEl, 'nbCreateBtn');
  if (!createBtn || createBtn.dataset.wired) return;
  createBtn.dataset.wired = '1';
  noteDraftStates.set(bodyEl, { drafts: new Map(), pending: new Set() });
  if (!noteUnloadWired) {
    noteUnloadWired = true;
    window.addEventListener('beforeunload', (event) => {
      if (!document.querySelector('[data-notebook-dirty="true"]')) return;
      event.preventDefault();
      event.returnValue = '';
    });
  }
  createBtn.addEventListener('click', () => createNotebook(bodyEl));
  for (const field of ['nbName', 'nbDesc']) {
    el(bodyEl, field).addEventListener('input', () => syncNoteDraftStatus(bodyEl));
  }
  // H3: search notebooks by name/description (the list had no
  // search at all). Filters the loaded list; no extra requests.
  const search = el(bodyEl, 'nbSearch');
  if (search) {
    let timer = null;
    search.addEventListener('input', () => {
      clearTimeout(timer);
      timer = setTimeout(() => renderNotebookList(bodyEl), 150);
    });
  }
  // H3: the list loads once at page open; a notebook created
  // elsewhere (chat, another tab, the API) stayed invisible until
  // reload. Refresh whenever the Notebooks section is opened.
  bodyEl.querySelector('[data-knsection="notebooks"]')
    ?.addEventListener('click', () => loadNotebooks(bodyEl));
  loadNotebooks(bodyEl);
}

function syncNoteDraftStatus(bodyEl) {
  const dirty = String(Boolean(noteDraftStates.get(bodyEl).drafts.size
    || el(bodyEl, 'nbName').value || el(bodyEl, 'nbDesc').value));
  if (bodyEl.dataset.notebookDirty === dirty) return;
  bodyEl.dataset.notebookDirty = dirty;
  bodyEl.dispatchEvent(new Event('sangam:notebook-dirty-changed', { bubbles: true }));
}

function rememberDraft(bodyEl, id, kind, panel) {
  const { drafts } = noteDraftStates.get(bodyEl);
  const values = notebookForms[kind].fields.map((field) => el(panel, field).value);
  const saved = drafts.get(id) || {};
  if (kind === 'source' ? values[1] : values.some(Boolean)) saved[kind] = values;
  else delete saved[kind];
  if (Object.keys(saved).length) drafts.set(id, saved);
  else drafts.delete(id);
  syncNoteDraftStatus(bodyEl);
  return values;
}

function visibleNotebook(bodyEl, id) {
  const detail = el(bodyEl, 'nbDetail');
  return detail?.isConnected && detail.dataset.notebookId === id ? detail.firstElementChild : null;
}

async function withNotebookWrite(bodyEl, key, perform, getControl) {
  const { pending } = noteDraftStates.get(bodyEl);
  if (!bodyEl.isConnected || pending.has(key)) return;
  pending.add(key);
  bodyEl.setAttribute('data-workspace-pending-action', '');
  const control = getControl?.();
  if (control) control.disabled = true;
  try {
    await perform();
  } finally {
    pending.delete(key);
    bodyEl.toggleAttribute('data-workspace-pending-action', pending.size > 0);
    const current = getControl?.();
    if (current) current.disabled = false;
  }
}

async function saveNotebookDraft(bodyEl, id, kind, draft, path, payload, success, refresh, intentScope = null) {
  const { fields, button } = notebookForms[kind];
  const { drafts } = noteDraftStates.get(bodyEl);
  const currentControl = () => visibleNotebook(bodyEl, id)?.querySelector(`#${button}`);
  await withNotebookWrite(bodyEl, `${kind}:${id}`, async () => {
    try {
      const data = await (await apiFetch(path, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      })).json().catch(() => ({}));
      if (intentScope) clearIntentKey(intentScope);
      showToast({ type: 'success', message: data?.deduplicated ? 'Already saved — not duplicated' : success });
      const visible = visibleNotebook(bodyEl, id);
      const saved = drafts.get(id);
      if (saved?.[kind] === draft) {
        delete saved[kind];
        if (!Object.keys(saved).length) drafts.delete(id);
        if (visible) {
          const consumed = kind === 'source' ? ['nbSourceRef'] : fields;
          for (const field of consumed) el(visible, field).value = '';
        }
        syncNoteDraftStatus(bodyEl);
      }
      if (visible) refresh(visible);
    } catch (err) {
      showToast({ type: 'error', message: errMessage(err) });
    }
  }, currentControl);
}

// H3: one Undo toast shape for notebook/note/source deletes.
// No journal id (too large to keep) means no Undo button and
// plain words about it — never a broken Undo.
function deletedToast(title, undoId, afterUndo) {
  showToast({ type: 'success', title,
    message: undoId ? 'Undo brings it back.'
      : 'It was too large to keep an undo copy.',
    ...(undoId ? { action: { label: 'Undo', run: async () => {
      try {
        const result = await (await apiFetch(
          `/undo/${encodeURIComponent(undoId)}`,
          { method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: '{}' })).json();
        showToast({ type: 'success', title: 'Undone',
          message: result.message || '' });
        if (afterUndo) await afterUndo();
      } catch (err) {
        showToast({ type: 'error', title: 'Could not undo',
          message: errMessage(err) });
      }
    } } } : {}) });
}

const notebookCache = new WeakMap();

async function loadNotebooks(bodyEl) {
  const box = el(bodyEl, 'nbList');
  if (!box?.isConnected) return;
  const isCurrent = beginRead(box);
  if (!notebookCache.has(bodyEl)) {
    box.innerHTML = '<p class="settings-hint" role="status">Loading notebooks…</p>';
  }
  try {
    const data = await (await apiFetch('/notebooks')).json();
    if (!isCurrent()) return;
    notebookCache.set(bodyEl, data.notebooks || []);
    renderNotebookList(bodyEl);
  } catch {
    if (isCurrent()) {
      box.innerHTML = `<p class="settings-hint" role="alert">Notebooks could not be loaded just now.
        <button type="button" class="btn-secondary btn-sm" data-nb-retry>Try again</button></p>`;
      box.querySelector('[data-nb-retry]')?.addEventListener('click', () => loadNotebooks(bodyEl));
    }
  }
}

function renderNotebookList(bodyEl) {
  const box = el(bodyEl, 'nbList');
  if (!box?.isConnected) return;
  const items = notebookCache.get(bodyEl) || [];
  const needle = (el(bodyEl, 'nbSearch')?.value || '').trim().toLowerCase();
  const shown = needle
    ? items.filter((n) => `${n.name} ${n.description || ''}`
        .toLowerCase().includes(needle))
    : items;
  if (!items.length) {
    box.innerHTML = '<p class="settings-hint">No notebooks yet. Create one above to group sources, notes, and transforms.</p>';
    return;
  }
  if (!shown.length) {
    box.innerHTML = '<p class="settings-hint">No notebooks match that search.</p>';
    return;
  }
  box.innerHTML = shown.map((n) => `
    <div class="nb-row">
      <strong>${escapeHtml(n.name)}</strong>
      <span class="settings-hint">${escapeHtml(n.description || '')}</span>
      <button class="btn-secondary btn-sm" data-nb-open="${escapeHtml(n.id)}" data-nb-action aria-label="Open notebook ${escapeHtml(n.name)}">Open</button>
      <button class="icon-btn" data-nb-del="${escapeHtml(n.id)}" data-nb-action title="Delete notebook ${escapeHtml(n.name)}" aria-label="Delete notebook ${escapeHtml(n.name)}"><i class="fa-solid fa-trash" aria-hidden="true"></i></button>
    </div>`).join('');
  syncRovingTabStops(box, '[data-nb-action]');
  box.querySelectorAll('[data-nb-open]').forEach((btn) => {
    btn.addEventListener('click', () => openNotebook(bodyEl, btn.dataset.nbOpen));
  });
  box.querySelectorAll('[data-nb-del]').forEach((btn) => {
    const id = btn.dataset.nbDel;
    const key = `delete:${id}`;
    btn.disabled = noteDraftStates.get(bodyEl).pending.has(key);
    btn.addEventListener('click', async () => {
      const approvedDelete = await showConfirmDialog({
        title: 'Delete this notebook?',
        message: 'This notebook and its sources, notes, and transforms will be removed. You can undo straight after deleting.',
        confirmLabel: 'Delete',
      });
      if (!approvedDelete) return;
      return withNotebookWrite(bodyEl, key, async () => {
        try {
          const deleted = await (await apiFetch(
            `/notebooks/${encodeURIComponent(id)}`,
            { method: 'DELETE' })).json().catch(() => ({}));
          noteDraftStates.get(bodyEl).drafts.delete(id);
          syncNoteDraftStatus(bodyEl);
          if (!box.isConnected) return;
          const detail = el(bodyEl, 'nbDetail');
          if (detail?.dataset.notebookId === id) {
            delete detail.dataset.notebookId;
            detail.replaceChildren();
          }
          await loadNotebooks(bodyEl);
          // H3: focus landed on <body> after delete.
          (box.querySelector('[data-nb-open]')
            || el(bodyEl, 'nbName'))?.focus();
          deletedToast('Notebook deleted', deleted.undo_journal_id,
            async () => {
              await loadNotebooks(bodyEl);
              if (box.isConnected) openNotebook(bodyEl, id);
            });
        } catch (err) {
          showToast({ type: 'error', message: `Delete failed: ${errMessage(err)}` });
        }
      }, () => box.querySelector(`[data-nb-del="${CSS.escape(id)}"]`));
    });
  });
}

async function createNotebook(bodyEl) {
  const nameInput = el(bodyEl, 'nbName');
  const descriptionInput = el(bodyEl, 'nbDesc');
  const draftName = nameInput.value;
  const draftDescription = descriptionInput.value;
  const name = draftName.trim();
  const description = draftDescription.trim();
  const detail = el(bodyEl, 'nbDetail');
  const previousPanel = detail.firstElementChild;
  const createBtn = el(bodyEl, 'nbCreateBtn');
  if (!name) { showToast({ type: 'error', message: 'Give the notebook a name first.' }); markInvalid(nameInput); return; }
  await withNotebookWrite(bodyEl, 'create', async () => {
    try {
      // P45-AUTO-AGENT: one intent key per create, kept while
      // the outcome is unknown, rotated after a definitive answer.
      const scope = `nb-create:${name}:${description}`;
      const nb = await (await apiFetch('/notebooks', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name, description, idempotency_key: intentKey(scope) }),
      })).json();
      clearIntentKey(scope);
      showToast({ type: 'success', message: nb.deduplicated ? `Notebook "${nb.name}" already exists — not duplicated` : `Notebook "${nb.name}" created` });
      if (!detail.isConnected) return;
      if (nameInput.value === draftName && descriptionInput.value === draftDescription) {
        nameInput.value = '';
        descriptionInput.value = '';
        syncNoteDraftStatus(bodyEl);
      }
      await loadNotebooks(bodyEl);
      if (detail.isConnected && detail.firstElementChild === previousPanel) openNotebook(bodyEl, nb.id);
    } catch (err) {
      showToast({ type: 'error', message: `Create failed: ${errMessage(err)}` });
    }
  }, () => createBtn);
}

async function openNotebook(bodyEl, nbId) {
  const detail = el(bodyEl, 'nbDetail');
  if (!detail?.isConnected) return;
  // H3: unsaved rename/description edits are not silently
  // replaced by opening another notebook.
  const currentPanel = detail.firstElementChild;
  if (currentPanel && detail.dataset.notebookId
      && detail.dataset.notebookId !== nbId
      && (currentPanel.dataset.nbEditDirty === 'true'
        || noteDetailDirty(el(currentPanel, 'nbNoteDetail')))) {
    const approved = await showConfirmDialog({
      title: 'Discard your unsaved notebook changes?',
      message: 'Words you typed in this notebook have not been saved.',
      confirmLabel: 'Discard my changes',
    });
    if (!approved) return;
  }
  disarmNoteBack(currentPanel && el(currentPanel, 'nbNoteDetail'));
  detail.dataset.notebookId = nbId;
  const path = `/notebooks/${encodeURIComponent(nbId)}`;
  const cached = (notebookCache.get(bodyEl) || [])
    .find((n) => n.id === nbId);
  detail.innerHTML = `
    <div class="nb-detail">
      <h4 data-nb-heading>${escapeHtml(cached?.name || 'Notebook')}</h4>
      <form data-nb-edit class="kn-mem-controls">
        <input type="text" id="nbEditName" class="provider-key-input" maxlength="200"
          placeholder="Notebook name" aria-label="Notebook name"
          value="${escapeHtml(cached?.name || '')}">
        <input type="text" id="nbEditDesc" class="provider-key-input flex-1" maxlength="2000"
          placeholder="Description (optional)" aria-label="Notebook description"
          value="${escapeHtml(cached?.description || '')}">
        <button type="submit" class="btn-secondary" id="nbEditSaveBtn">Save notebook</button>
      </form>
      <p class="settings-hint" data-nb-edit-status role="status"></p>
      <section>
        <h5>Sources</h5>
        <p class="settings-hint">Choose how much of each source Sangam uses when it answers from this notebook: everything, a short summary, or leave it out.</p>
        <div class="kn-mem-controls">
          <select id="nbSourceKind" class="provider-key-input" aria-label="Source kind">
            <option value="url">Web link</option>
            <option value="note">Note in this notebook</option>
            <option value="file">Uploaded file</option>
            <option value="chat">Chat</option>
          </select>
          <input type="text" id="nbSourceRef" class="provider-key-input flex-1" placeholder="Paste a web address (https://…)" aria-label="Web address">
          <select id="nbSourcePick" class="provider-key-input flex-1" aria-label="Choose which one to add" hidden></select>
          <select id="nbSourceMode" class="provider-key-input" aria-label="How much of the source Sangam uses">
            <option value="full">Use everything</option>
            <option value="summary">Use a summary</option>
            <option value="excluded">Leave out</option>
          </select>
          <button class="btn-secondary" id="nbAddSourceBtn">Add source</button>
        </div>
        <div id="nbSources" class="kn-mem-list"></div>
      </section>
      <section>
        <h5>Find in this notebook</h5>
        <div class="kn-mem-controls">
          <input type="text" id="nbRetrieveQ" class="provider-key-input flex-1" placeholder="Ask about this notebook…" aria-label="Ask about this notebook">
          <button class="btn-secondary" id="nbRetrieveBtn">Find</button>
        </div>
        <label class="settings-hint"><input type="checkbox" id="nbStructuralToggle"> Also include notes linked to the matches</label>
        <div id="nbRetrieveResults" class="kn-mem-list"></div>
      </section>
      <section>
        <h5>Notes</h5>
        <div class="kn-mem-controls">
          <input type="search" id="nbNoteSearch" class="provider-key-input flex-1" placeholder="Search notes in this notebook…" aria-label="Search notes in this notebook" maxlength="200">
        </div>
        <div class="kn-mem-controls">
          <input type="text" id="nbNoteTitle" class="provider-key-input" placeholder="Note title" aria-label="Note title" maxlength="200">
          <input type="text" id="nbNoteContent" class="provider-key-input flex-1" placeholder="Note content — use [[Other title]] to link" aria-label="Note content">
          <button class="btn-secondary" id="nbNoteBtn">Add note</button>
        </div>
        <details class="advanced-section">
          <summary>Advanced: import from a chat</summary>
          <div class="kn-mem-controls">
            <input type="text" id="nbFromChatId" class="provider-key-input" placeholder="Chat id" aria-label="Chat id for note">
            <input type="text" id="nbFromChatMsg" class="provider-key-input" placeholder="Message id (optional — latest used)" aria-label="Message id">
            <button class="btn-secondary" id="nbFromChatBtn">Save chat message as note</button>
          </div>
        </details>
        <div id="nbNotes" class="kn-mem-list"></div>
        <div id="nbNoteDetail"></div>
      </section>
      <section>
        <h5>Transforms</h5>
        <p class="settings-hint">Ask Sangam to do something with this notebook's sources — for example, summarise them. The result is saved here and as a note.</p>
        <div class="kn-mem-controls">
          <input type="text" id="nbTransformName" class="provider-key-input" placeholder="Name for this (e.g. Summary)" aria-label="Name for this">
          <input type="text" id="nbTransformPrompt" class="provider-key-input flex-1" placeholder="What should Sangam do? e.g. Summarise the key points" aria-label="What should Sangam do">
          <button class="btn-secondary" id="nbTransformBtn">Run</button>
        </div>
        <div class="kn-mem-controls">
          <strong>Ready-made</strong>
          <span class="settings-hint">Summarise, timeline, FAQ, key claims, study guide, flashcards, quiz, briefing, mind map, data table — one click runs one and saves the result as a note.</span>
          <button class="btn-secondary btn-sm" id="nbSeedLibraryBtn">Add ready-made ones</button>
        </div>
        <div id="nbTransformLibrary" class="kn-mem-list"></div>
        <div id="nbTransforms" class="kn-mem-list"></div>
      </section>
    </div>`;
  const panel = detail.firstElementChild;
  const state = noteDraftStates.get(bodyEl);
  for (const [kind, { fields, button }] of Object.entries(notebookForms)) {
    const draft = state.drafts.get(nbId)?.[kind];
    el(panel, button).disabled = state.pending.has(`${kind}:${nbId}`);
    fields.forEach((field, index) => {
      const input = el(panel, field);
      if (draft) input.value = draft[index];
      input.addEventListener('input', () => rememberDraft(bodyEl, nbId, kind, panel));
    });
  }
  // H3: rename / edit description in place (the PUT existed;
  // the screen never offered it and the heading was a generic
  // "Notebook"). CAS on updated_at so a concurrent save refuses
  // plainly instead of overwriting.
  const editForm = panel.querySelector('[data-nb-edit]');
  const editName = el(panel, 'nbEditName');
  const editDesc = el(panel, 'nbEditDesc');
  const editStatus = panel.querySelector('[data-nb-edit-status]');
  let editBaseline = JSON.stringify([editName.value, editDesc.value]);
  let editUpdatedAt = cached?.updated_at || null;
  const syncEditDirty = () => {
    panel.dataset.nbEditDirty = String(
      JSON.stringify([editName.value, editDesc.value]) !== editBaseline);
  };
  editName.addEventListener('input', syncEditDirty);
  editDesc.addEventListener('input', syncEditDirty);
  // Refresh the heading/fields from the server (the cache can be
  // stale after an edit elsewhere); never over typed edits.
  apiFetch(path).then((r) => r.json()).then((nb) => {
    if (!panel.isConnected || panel.dataset.nbEditDirty === 'true') return;
    editName.value = nb.name || '';
    editDesc.value = nb.description || '';
    editUpdatedAt = nb.updated_at || editUpdatedAt;
    editBaseline = JSON.stringify([editName.value, editDesc.value]);
    panel.querySelector('[data-nb-heading]').textContent = nb.name || 'Notebook';
    syncEditDirty();
  }).catch(() => {
    if (panel.isConnected) {
      editStatus.textContent = 'Could not load this notebook’s name just now. The sections below still work.';
    }
  });
  editForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const name = editName.value.trim();
    if (!name) {
      editStatus.textContent = 'Give the notebook a name first.';
      markInvalid(editName);
      return;
    }
    const button = el(panel, 'nbEditSaveBtn');
    button.disabled = true;
    const sentWords = JSON.stringify([editName.value, editDesc.value]);
    try {
      const nb = await (await apiFetch(path, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name, description: editDesc.value.trim(),
          ...(editUpdatedAt
            ? { expected_updated_at: editUpdatedAt } : {}) }),
      })).json();
      editUpdatedAt = nb.updated_at || editUpdatedAt;
      panel.querySelector('[data-nb-heading]').textContent = nb.name;
      if (JSON.stringify([editName.value, editDesc.value]) === sentWords) {
        editName.value = nb.name;
        editDesc.value = nb.description || '';
        editBaseline = JSON.stringify([editName.value, editDesc.value]);
        editStatus.textContent = 'Notebook saved.';
      } else {
        // RY-A: words typed while saving stay; they are unsaved.
        editBaseline = JSON.stringify([nb.name, nb.description || '']);
        editStatus.textContent = 'Notebook saved. Your newer words '
          + 'above are not saved yet.';
      }
      syncEditDirty();
      await loadNotebooks(bodyEl);
    } catch (err) {
      editStatus.textContent = `Could not save: ${errMessage(err)}`;
    } finally {
      if (button.isConnected) button.disabled = false;
    }
  });
  const noteSearch = el(panel, 'nbNoteSearch');
  if (noteSearch) {
    let timer = null;
    noteSearch.addEventListener('input', () => {
      clearTimeout(timer);
      timer = setTimeout(() => {
        if (panel.isConnected) {
          loadNotes(bodyEl, panel, nbId, path, noteSearch.value.trim());
        }
      }, 250);
    });
  }
  panel.querySelector('#nbAddSourceBtn').addEventListener('click', () => addSource(bodyEl, panel, nbId, path));
  // RM-C: note/file/chat sources are picked by name — nobody knows
  // (or should type) an internal id. The pick writes the id into
  // the hidden ref field, so drafts and idempotency stay as they were.
  const sourceKind = el(panel, 'nbSourceKind');
  const syncSourcePicker = () => syncNotebookSourcePicker(panel, path);
  sourceKind.addEventListener('change', syncSourcePicker);
  el(panel, 'nbSourcePick').addEventListener('change', (event) => {
    el(panel, 'nbSourceRef').value = event.target.value;
    rememberDraft(bodyEl, nbId, 'source', panel);
  });
  syncSourcePicker();
  panel.querySelector('#nbRetrieveBtn').addEventListener('click', () => retrieveNotebook(panel, path));
  panel.querySelector('#nbRetrieveQ').addEventListener('keydown', (e) => {
    if (e.key === 'Enter') retrieveNotebook(panel, path);
  });
  panel.querySelector('#nbNoteBtn').addEventListener('click', () => addNote(bodyEl, panel, nbId, path));
  panel.querySelector('#nbFromChatBtn').addEventListener('click', () => noteFromChat(bodyEl, panel, nbId, path));
  panel.querySelector('#nbTransformBtn').addEventListener('click', () => runTransform(bodyEl, panel, nbId, path));
  panel.querySelector('#nbSeedLibraryBtn').addEventListener('click', () => seedTransformLibrary(bodyEl, panel, nbId, path));
  await Promise.all([loadSources(bodyEl, panel, nbId, path), loadNotes(bodyEl, panel, nbId, path), loadTransforms(panel, path), loadTransformLibrary(bodyEl, panel, nbId, path)]);
}

async function loadSources(bodyEl, panel, id, path) {
  const box = el(panel, 'nbSources');
  if (!box?.isConnected) return;
  const isCurrent = beginRead(box);
  try {
    const data = await (await apiFetch(`${path}/sources`)).json();
    if (!isCurrent()) return;
    const items = data.sources || [];
    box.innerHTML = items.length ? items.map((s) => `
      <div class="nb-row">
        <span class="kn-chip">${escapeHtml({url:'Web link',note:'Note',file:'File',chat:'Chat'}[s.kind] || s.kind)}</span>
        <span class="kn-mem-content">${escapeHtml(s.label || s.ref)}</span>
        <select class="provider-key-input" data-nb-mode="${escapeHtml(s.id)}" aria-label="How much of ${escapeHtml(s.label || s.ref)} Sangam uses">
          ${[['full', 'Use everything'], ['summary', 'Use a summary'], ['excluded', 'Leave out']].map(([m, label]) => `<option value="${m}" ${s.context_mode === m ? 'selected' : ''}>${label}</option>`).join('')}
        </select>
        <button class="btn-secondary btn-sm" data-nb-source-del="${escapeHtml(s.id)}" data-nb-source-ref="${escapeHtml(s.label || s.ref)}" aria-label="Remove source ${escapeHtml(s.label || s.ref)}">Remove</button>
      </div>`).join('') : '<p class="settings-hint">No sources yet. Add a web link, note, file or chat above.</p>';
    box.querySelectorAll('[data-nb-source-del]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const sourceId = btn.dataset.nbSourceDel;
        const approved = await showConfirmDialog({
          title: 'Remove this source?',
          message: `“${btn.dataset.nbSourceRef}” will leave this notebook. The original stays where it was, and you can undo straight after removing.`,
          confirmLabel: 'Remove',
        });
        if (!approved) return;
        btn.disabled = true;
        try {
          const deleted = await (await apiFetch(
            `${path}/sources/${encodeURIComponent(sourceId)}`,
            { method: 'DELETE' })).json().catch(() => ({}));
          await loadSources(bodyEl, panel, id, path);
          (box.querySelector('[data-nb-source-del]')
            || el(panel, 'nbSourceRef'))?.focus();
          deletedToast('Source removed', deleted.undo_journal_id,
            () => loadSources(bodyEl, panel, id, path));
        } catch (err) {
          showToast({ type: 'error',
            message: `Remove failed: ${errMessage(err)}` });
          if (btn.isConnected) btn.disabled = false;
        }
      });
    });
    box.querySelectorAll('[data-nb-mode]').forEach((sel) => {
      const sourceId = sel.dataset.nbMode;
      const key = `mode:${id}:${sourceId}`;
      sel.disabled = noteDraftStates.get(bodyEl).pending.has(key);
      sel.addEventListener('change', () => {
        const mode = sel.value;
        return withNotebookWrite(bodyEl, key, async () => {
          try {
            await apiFetch(`${path}/sources/${encodeURIComponent(sourceId)}/context`, {
              method: 'PUT',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ context_mode: mode }),
            });
            showToast({ type: 'success', message: `Saved: Sangam will ${{full:'use everything from it',summary:'use a summary of it',excluded:'leave it out'}[mode] || mode}.` });
          } catch (err) {
            showToast({ type: 'error', message: `Mode change failed: ${errMessage(err)}` });
          }
          const visible = visibleNotebook(bodyEl, id);
          if (visible) await loadSources(bodyEl, visible, id, path);
        }, () => visibleNotebook(bodyEl, id)?.querySelector(`[data-nb-mode="${CSS.escape(sourceId)}"]`));
      });
    });
  } catch {
    if (isCurrent()) box.innerHTML = '<p class="settings-hint">Could not load sources.</p>';
  }
}

async function syncNotebookSourcePicker(panel, path) {
  const kind = el(panel, 'nbSourceKind').value;
  const ref = el(panel, 'nbSourceRef');
  const pick = el(panel, 'nbSourcePick');
  const byName = kind !== 'url';
  ref.hidden = byName;
  pick.hidden = !byName;
  if (!byName) return;
  const words = { note: 'note', file: 'file', chat: 'chat' }[kind] || kind;
  pick.replaceChildren(new Option(`Loading your ${words}s…`, ''));
  try {
    let items = [];
    if (kind === 'note') {
      items = ((await (await apiFetch(`${path}/notes`)).json()).notes || [])
        .map((n) => [n.id, n.title]);
    } else if (kind === 'file') {
      items = ((await (await apiFetch('/files')).json()).files || [])
        .map((f) => [f.id, f.filename]);
    } else if (kind === 'chat') {
      const data = await (await apiFetch('/chats')).json();
      items = (Array.isArray(data) ? data : data.chats || [])
        .map((c) => [c.id, c.title || 'Untitled chat']);
    }
    if (!panel.isConnected || el(panel, 'nbSourceKind').value !== kind) return;
    pick.replaceChildren(
      new Option(items.length ? `Choose a ${words}…` : `No ${words}s yet`, ''),
      ...items.map(([value, label]) => new Option(label, value)));
    if ([...pick.options].some((o) => o.value === ref.value)) {
      pick.value = ref.value;
    } else {
      ref.value = '';
    }
  } catch {
    if (panel.isConnected) {
      pick.replaceChildren(new Option(`Could not load your ${words}s — try again`, ''));
    }
  }
}

function addSource(bodyEl, panel, id, path) {
  const draft = rememberDraft(bodyEl, id, 'source', panel);
  const [kind, ref, contextMode] = draft.map((value) => value.trim());
  if (!ref) {
    const words = { url: 'Paste a web address first.', note: 'Choose a note first.',
      file: 'Choose a file first.', chat: 'Choose a chat first.' }[kind]
      || 'Choose which one to add first.';
    showToast({ type: 'error', message: words });
    markInvalid(kind === 'url' ? el(panel, 'nbSourceRef') : el(panel, 'nbSourcePick'));
    return;
  }
  const scope = `nb-source:${id}:${kind}:${ref}:${contextMode}`;
  return saveNotebookDraft(bodyEl, id, 'source', draft, `${path}/sources`,
    { kind, ref, context_mode: contextMode, idempotency_key: intentKey(scope) },
    'Source added', (visible) => loadSources(bodyEl, visible, id, path), scope);
}

async function retrieveNotebook(panel, path) {
  const q = el(panel, 'nbRetrieveQ').value.trim();
  const box = el(panel, 'nbRetrieveResults');
  if (!box?.isConnected) return;
  const isCurrent = beginRead(box);
  if (!q) { box.innerHTML = '<p class="settings-hint">Type a question first.</p>'; markInvalid(el(panel, 'nbRetrieveQ')); return; }
  box.innerHTML = '<p class="settings-hint">Looking…</p>';
  try {
    const structural = el(panel, 'nbStructuralToggle')?.checked;
    const data = await (await apiFetch(`${path}/retrieve?q=${encodeURIComponent(q)}${structural ? '&structural=true' : ''}`)).json();
    if (!isCurrent()) return;
    const entries = data.context || [];
    if (!entries.length) {
      box.innerHTML = '<p class="settings-hint">Nothing in this notebook matches. Sources you set to “Leave out” are skipped.</p>';
      return;
    }
    const summary = data.structural?.enabled
      ? `<p class="settings-hint" id="nbStructuralSummary">Linked notes added: ${plural(data.structural.added, 'note')} via links (starting from: ${escapeHtml((data.structural.seeds || []).join(', ') || 'none')})</p>`
      : '';
    box.innerHTML = summary + entries.map((e) => `
      <div class="nb-row">
        <span class="kn-chip">${e.origin === 'structural' ? `linked note${e.relation ? ` · ${escapeHtml(e.relation)}` : ''}` : `${escapeHtml({url:'Web link',note:'Note',file:'File',chat:'Chat'}[e.kind] || e.kind)} · ${escapeHtml({full:'everything',summary:'summary',excluded:'left out'}[e.mode] || e.mode)}`}</span>
        <span class="kn-mem-content">${e.text ? escapeHtml(e.text.slice(0, 400)) : escapeHtml(e.note || e.ref || '')}</span>
      </div>`).join('');
  } catch {
    if (isCurrent()) box.innerHTML = '<p class="settings-hint">That search did not work just now. Try again.</p>';
  }
}

async function loadNotes(bodyEl, panel, id, path, query = '') {
  const box = el(panel, 'nbNotes');
  if (!box?.isConnected) return;
  const isCurrent = beginRead(box);
  try {
    const data = await (await apiFetch(
      `${path}/notes${query ? `?q=${encodeURIComponent(query)}` : ''}`)).json();
    if (!isCurrent()) return;
    const items = data.notes || [];
    box.innerHTML = items.length ? items.map((n) => `
      <div class="nb-row">
        <strong>${escapeHtml(n.title)}</strong>
        <span class="kn-mem-content">${escapeHtml((n.content || '').slice(0, 120))}</span>
        <button class="btn-secondary btn-sm" data-nb-note-view="${escapeHtml(n.id)}" aria-label="View note ${escapeHtml(n.title)}">View</button>
        <button class="btn-secondary btn-sm" data-nb-note-del="${escapeHtml(n.id)}" data-nb-note-title="${escapeHtml(n.title)}" aria-label="Delete note ${escapeHtml(n.title)}">Delete</button>
      </div>`).join('')
      : `<p class="settings-hint">${query
        ? 'No notes match that search.'
        : 'No notes yet. Add one above.'}</p>`;
    box.querySelectorAll('[data-nb-note-view]').forEach((btn) => {
      btn.addEventListener('click', () => viewNote(bodyEl, panel, id, path, btn.dataset.nbNoteView));
    });
    box.querySelectorAll('[data-nb-note-del]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const noteId = btn.dataset.nbNoteDel;
        const approved = await showConfirmDialog({
          title: `Delete note “${btn.dataset.nbNoteTitle}”?`,
          message: 'The note will be removed from this notebook. You can undo straight after deleting.',
          confirmLabel: 'Delete',
        });
        if (!approved) return;
        btn.disabled = true;
        try {
          const deleted = await (await apiFetch(
            `${path}/notes/${encodeURIComponent(noteId)}`,
            { method: 'DELETE' })).json().catch(() => ({}));
          const detailBox = el(panel, 'nbNoteDetail');
          if (detailBox?.dataset.noteId === noteId) {
            disarmNoteBack(detailBox);
            delete detailBox.dataset.noteId;
            detailBox.replaceChildren();
          }
          await loadNotes(bodyEl, panel, id, path, query);
          (box.querySelector('[data-nb-note-view]')
            || el(panel, 'nbNoteSearch'))?.focus();
          deletedToast('Note deleted', deleted.undo_journal_id,
            () => loadNotes(bodyEl, panel, id, path, query));
        } catch (err) {
          showToast({ type: 'error',
            message: `Delete failed: ${errMessage(err)}` });
          if (btn.isConnected) btn.disabled = false;
        }
      });
    });
  } catch {
    if (isCurrent()) {
      box.innerHTML = `<p class="settings-hint" role="alert">Notes could not be loaded just now.
        <button type="button" class="btn-secondary btn-sm" data-nb-notes-retry>Try again</button></p>`;
      box.querySelector('[data-nb-notes-retry]')?.addEventListener('click', () => loadNotes(bodyEl, panel, id, path, query));
    }
  }
}

function addNote(bodyEl, panel, id, path) {
  const draft = rememberDraft(bodyEl, id, 'note', panel);
  const [title, content] = draft.map((value) => value.trim());
  if (!title) { showToast({ type: 'error', message: 'Give the note a title first.' }); markInvalid(el(panel, 'nbNoteTitle')); return; }
  const scope = `nb-note:${id}:${title}:${content}`;
  return saveNotebookDraft(bodyEl, id, 'note', draft, `${path}/notes`,
    { title, content, idempotency_key: intentKey(scope) },
    'Note added', (visible) => { loadNotes(bodyEl, visible, id, path); syncNotebookSourcePicker(visible, path); }, scope);
}

function noteFromChat(bodyEl, panel, id, path) {
  const draft = rememberDraft(bodyEl, id, 'chat', panel);
  const [chatId, messageId] = draft.map((value) => value.trim());
  if (!chatId) { showToast({ type: 'error', message: 'Enter a chat id first.' }); markInvalid(el(panel, 'nbFromChatId')); return; }
  const scope = `nb-from-chat:${id}:${chatId}:${messageId}`;
  return saveNotebookDraft(bodyEl, id, 'chat', draft, `${path}/notes/from-chat`,
    { chat_id: chatId, message_id: messageId || null, idempotency_key: intentKey(scope) },
    'Chat message saved as note', (visible) => loadNotes(bodyEl, visible, id, path), scope);
}

async function viewNote(bodyEl, panel, id, path, noteId) {
  const box = el(panel, 'nbNoteDetail');
  if (!box?.isConnected) return;
  // RX-E: opening another note used to replace unsaved note words
  // silently; ask first, exactly as closing the note does.
  if (box.dataset.noteId && box.dataset.noteId !== noteId
      && noteDetailDirty(box)) {
    const approved = await showConfirmDialog({
      title: 'Discard your unsaved note changes?',
      message: 'The note words you typed have not been saved.',
      confirmLabel: 'Discard my changes',
    });
    if (!approved || !box.isConnected) return;
  }
  const isCurrent = beginRead(box);
  box.innerHTML = '<p class="settings-hint">Loading note…</p>';
  try {
    const note = await (await apiFetch(`${path}/notes/${encodeURIComponent(noteId)}`)).json();
    if (!isCurrent()) return;
    const backs = await (await apiFetch(`${path}/notes/${encodeURIComponent(noteId)}/backlinks`)).json();
    if (!isCurrent()) return;
    const links = backs.backlinks || [];
    box.dataset.noteId = noteId;
    box.innerHTML = `
      <div class="nb-note-detail">
        <h5 tabindex="-1" data-nb-note-heading>${escapeHtml(note.title)}</h5>
        <button class="btn-secondary btn-sm" id="nbCloseNoteBtn">Close note</button>
        <p>${escapeHtml(note.content || '')}</p>
        <div id="nbEditNoteBox">
          <strong>Edit note</strong>
          <div class="kn-mem-controls">
            <textarea id="nbEditNoteContent" class="provider-key-input flex-1" rows="4"
              aria-label="Note content"></textarea>
          </div>
          <div class="kn-mem-controls">
            <button class="btn-secondary btn-sm" id="nbEditNoteSaveBtn">Save note</button>
            <span class="settings-hint" id="nbEditNoteStatus" role="status"></span>
          </div>
        </div>
        <div id="nbBacklinks">
          <strong>Backlinks (${links.length})</strong>
          ${links.length ? `<ul>${links.map((b) => `<li>${escapeHtml(b.title)}</li>`).join('')}</ul>` : '<p class="settings-hint">No notes link here yet.</p>'}
        </div>
        <div class="kn-mem-controls">
          <button class="btn-secondary btn-sm" id="nbAttachNoteBtn">Attach to chat</button>
        </div>
        <div id="nbRewriteBox">
          <strong>AI rewrite</strong>
          <p class="settings-hint">Select part of the note above to rewrite only that, or rewrite the whole note. Preview first — nothing changes until you apply.</p>
          <div class="kn-mem-controls">
            <select id="nbRewriteStyle" class="provider-key-input" aria-label="Rewrite style">
              <option value="clearer">Clearer</option>
              <option value="shorter">Shorter</option>
              <option value="formal">Formal</option>
              <option value="friendly">Friendly</option>
              <option value="fix">Fix grammar</option>
            </select>
            <input type="text" id="nbRewriteInstruction" class="provider-key-input flex-1" placeholder="Extra instruction (optional)" aria-label="Extra rewrite instruction" maxlength="500">
            <button class="btn-secondary btn-sm" id="nbRewriteBtn">Rewrite</button>
          </div>
          <div id="nbRewriteResult"></div>
        </div>
        <div id="nbRenameBox">
          <strong>Rename note</strong>
          <div class="kn-mem-controls">
            <input type="text" id="nbRenameTitle" class="provider-key-input flex-1" placeholder="New title" aria-label="New note title" maxlength="200">
            <button class="btn-secondary btn-sm" id="nbRenamePreviewBtn">Preview rename</button>
            <button class="btn-secondary btn-sm" id="nbRenameApplyBtn">Apply rename</button>
          </div>
          <div id="nbRenamePreview" class="settings-hint"></div>
        </div>
      </div>`;
    // H3: edit the note's words in place (only rename/rewrite
    // existed). CAS on the title/content read here, so a note
    // changed elsewhere refuses plainly instead of overwriting.
    const editContent = el(box, 'nbEditNoteContent');
    editContent.value = note.content || '';
    const noteWords = () => JSON.stringify([
      editContent.value,
      el(box, 'nbRenameTitle').value,
      el(box, 'nbRewriteInstruction').value,
      Boolean(el(box, 'nbRewriteResult').firstElementChild),
    ]);
    const noteDirty = () => editContent.value !== (note.content || '')
      || Boolean(el(box, 'nbRenameTitle').value.trim())
      || Boolean(el(box, 'nbRewriteInstruction').value.trim())
      || Boolean(el(box, 'nbRewriteResult').firstElementChild);
    // RY-A: rename/rewrite-apply (and their previews) were not
    // busy-guarded: Back mid-apply asked to "discard" a change
    // already sent, Discard closed the note, then the apply landed
    // and reopened it. One busy count for every note write; Back/
    // Close refuse plainly while it runs, buttons disable so a
    // double tap cannot send twice.
    let noteBusy = 0;
    const syncNoteBusy = () => {
      const busy = noteBusy > 0;
      for (const id of ['nbEditNoteSaveBtn', 'nbRenamePreviewBtn',
        'nbRenameApplyBtn', 'nbRewriteBtn', 'nbAttachNoteBtn',
        'nbRewriteApplyBtn', 'nbRewriteDiscardBtn']) {
        const btn = el(box, id);
        if (btn) btn.disabled = busy;
      }
    };
    const noteWrite = async (work) => {
      noteBusy += 1;
      syncNoteBusy();
      try { return await work(); } finally {
        noteBusy -= 1;
        if (box.isConnected) syncNoteBusy();
      }
    };
    const closeNote = () => {
      disarmNoteBack(box);
      delete box.dataset.noteId;
      const owned = box.contains(document.activeElement)
        || document.activeElement === document.body;
      box.replaceChildren();
      if (owned) {
        (panel.querySelector(`[data-nb-note-view="${CSS.escape(noteId)}"]`)
          || el(panel, 'nbNoteSearch'))?.focus();
      }
    };
    async function cancelNote(closer) {
      if (noteBusy > 0) {
        if (closer) pushOverlayHistory(closer);
        showToast({ type: 'info', title: 'Wait a moment',
          message: 'This note is still saving. Nothing is lost; '
            + 'close when it finishes.' });
        return;
      }
      if (noteDirty()) {
        const snapshot = noteWords();
        const approved = await showConfirmDialog({
          title: 'Discard your unsaved note changes?',
          message: 'The note words you typed have not been saved and will be permanently removed.',
          confirmLabel: 'Discard my changes',
        });
        if (!approved || noteWords() !== snapshot) {
          if (approved) {
            showToast({ type: 'info', title: 'Your newer words were kept',
              message: 'The note changed while you were deciding, so nothing was discarded.' });
          }
          if (closer && box.firstElementChild) pushOverlayHistory(closer);
          return;
        }
      }
      closeNote();
    }
    armNoteBack(box, (closer) => cancelNote(closer)).dirty = noteDirty;
    el(box, 'nbCloseNoteBtn').addEventListener('click', () => void cancelNote(null));
    el(box, 'nbEditNoteSaveBtn').addEventListener('click', async () => {
      const status = el(box, 'nbEditNoteStatus');
      await noteWrite(async () => {
      try {
        await (await apiFetch(`${path}/notes/${encodeURIComponent(noteId)}`, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ content: editContent.value,
            expected_title: note.title,
            expected_content: note.content || '' }),
        })).json();
        showToast({ type: 'success', message: 'Note saved' });
        await viewNote(bodyEl, panel, id, path, noteId);
        await loadNotes(bodyEl, panel, id, path);
      } catch (err) {
        status.textContent = `Could not save: ${errMessage(err)}`;
      }
      });
    });
    box.querySelector('[data-nb-note-heading]')?.focus();
    const previewBox = el(box, 'nbRenamePreview');
    el(box, 'nbRenamePreviewBtn').addEventListener('click', async () => {
      const newTitle = el(box, 'nbRenameTitle').value.trim();
      if (!newTitle) { showToast({ type: 'error', message: 'Enter a new title first.' }); markInvalid(el(box, 'nbRenameTitle')); return; }
      await noteWrite(async () => {
      try {
        const data = await (await apiFetch(`${path}/notes/${encodeURIComponent(noteId)}?preview=true`, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ title: newTitle }),
        })).json();
        const dangling = data.dangling || [];
        previewBox.textContent = `Rename to "${newTitle}": will rewrite links in ${plural(data.updates_count, 'note')}; ${plural(dangling.length, 'dangling reference')}${dangling.length ? ` — e.g. ${dangling[0].raw} in ${dangling[0].note_title}` : ''}.`;
      } catch (err) {
        previewBox.textContent = `Rename preview failed: ${errMessage(err)}`;
      }
      });
    });
    el(box, 'nbAttachNoteBtn').addEventListener('click', async () => {
      try {
        const chat = await import('../chat/chat.js');
        if (!chat.attachNoteToChat(noteId)) {
          showToast({ type: 'info', message: 'Up to 5 notes per message — send or clear some first.' });
          return;
        }
        const tabs = await import('../tabs/tabs.js');
        tabs.switchTab('main');
        showToast({ type: 'success', message: `Note attached: ${note.title}` });
      } catch (err) {
        showToast({ type: 'error', message: `Attach failed: ${errMessage(err)}` });
      }
    });
    el(box, 'nbRewriteBtn').addEventListener('click', async () => {
      await noteWrite(async () => {
      const resultBox = el(box, 'nbRewriteResult');
      const selection = String(window.getSelection?.() || '');
      const payload = {
        style: el(box, 'nbRewriteStyle').value,
        instruction: el(box, 'nbRewriteInstruction').value.trim(),
        selection: selection && (note.content || '').includes(selection) ? selection : '',
        apply: false,
      };
      resultBox.innerHTML = '<p class="settings-hint">Rewriting…</p>';
      try {
        const scope = `nb-rewrite:${noteId}:${JSON.stringify(payload)}`;
        const data = await (await apiFetch(`${path}/notes/${encodeURIComponent(noteId)}/rewrite`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ ...payload, idempotency_key: intentKey(scope) }),
        })).json();
        clearIntentKey(scope);
        resultBox.innerHTML = `
          <p class="settings-hint">${payload.selection ? 'Rewritten selection' : 'Rewritten note'} — preview only:</p>
          <p data-nb-rewrite-text></p>
          <div class="kn-mem-controls">
            <button class="btn-primary btn-sm" id="nbRewriteApplyBtn">Apply rewrite</button>
            <button class="btn-secondary btn-sm" id="nbRewriteDiscardBtn">Discard</button>
          </div>`;
        resultBox.querySelector('[data-nb-rewrite-text]').textContent = data.rewritten;
        el(resultBox, 'nbRewriteDiscardBtn').addEventListener('click', () => {
          resultBox.innerHTML = '';
        });
        el(resultBox, 'nbRewriteApplyBtn').addEventListener('click', async () => {
          await noteWrite(async () => {
          try {
            // Apply the exact previewed text; the server validates
            // the selection still exists before splicing.
            const applyScope = `nb-rewrite-apply:${noteId}:${payload.selection}:${data.rewritten}`;
            await (await apiFetch(`${path}/notes/${encodeURIComponent(noteId)}/rewrite`, {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ ...payload, apply: true, rewritten: data.rewritten, idempotency_key: intentKey(applyScope) }),
            })).json();
            clearIntentKey(applyScope);
            showToast({ type: 'success', message: 'Rewrite applied' });
            // Never reopen a note the person already closed by
            // another path while the apply was in flight.
            if (box.dataset.noteId === noteId && box.firstElementChild) {
              await viewNote(bodyEl, panel, id, path, noteId);
            }
            await loadNotes(bodyEl, panel, id, path);
          } catch (err) {
            showToast({ type: 'error', message: `Apply failed: ${errMessage(err)}` });
          }
          });
        });
      } catch (err) {
        resultBox.innerHTML = `<p class="settings-hint">Rewrite failed: ${escapeHtml(errMessage(err))}</p>`;
      }
      });
    });
    el(box, 'nbRenameApplyBtn').addEventListener('click', async () => {
      const newTitle = el(box, 'nbRenameTitle').value.trim();
      if (!newTitle) { showToast({ type: 'error', message: 'Enter a new title first.' }); markInvalid(el(box, 'nbRenameTitle')); return; }
      await noteWrite(async () => {
      try {
        const data = await (await apiFetch(`${path}/notes/${encodeURIComponent(noteId)}`, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ title: newTitle }),
        })).json();
        showToast({ type: 'success', message: `Renamed — links rewritten in ${plural(data.links_rewritten_in, 'note')}.` });
        if (box.dataset.noteId === noteId && box.firstElementChild) {
          await viewNote(bodyEl, panel, id, path, noteId);
        }
        await loadNotes(bodyEl, panel, id, path);
      } catch (err) {
        showToast({ type: 'error', message: `Rename failed: ${errMessage(err)}` });
      }
      });
    });
  } catch {
    if (isCurrent()) box.innerHTML = '<p class="settings-hint">Could not load note.</p>';
  }
}

async function loadTransforms(panel, path) {
  const box = el(panel, 'nbTransforms');
  if (!box?.isConnected) return;
  const isCurrent = beginRead(box);
  try {
    const data = await (await apiFetch(`${path}/transforms`)).json();
    if (!isCurrent()) return;
    const items = data.transforms || [];
    box.innerHTML = items.length ? items.map((t) => `
      <div class="nb-row">
        <strong>${escapeHtml(t.name)}</strong>
        <span class="kn-mem-content">${escapeHtml((t.output || '').slice(0, 200))}</span>
      </div>`).join('') : '<p class="settings-hint">No transforms yet.</p>';
  } catch {
    if (isCurrent()) box.innerHTML = '<p class="settings-hint">Could not load transforms.</p>';
  }
}

function runTransform(bodyEl, panel, id, path) {
  const draft = rememberDraft(bodyEl, id, 'transform', panel);
  const [name, prompt] = draft.map((value) => value.trim());
  if (!name || !prompt) {
    showToast({ type: 'error', message: 'Enter a transform name and prompt.' });
    if (!name) markInvalid(el(panel, 'nbTransformName'));
    else markInvalid(el(panel, 'nbTransformPrompt'));
    return;
  }
  const scope = `nb-transform:${id}:${name}:${prompt}`;
  return saveNotebookDraft(bodyEl, id, 'transform', draft, `${path}/transforms`,
    { name, prompt, idempotency_key: intentKey(scope) },
    'Transform saved as a note', (visible) => {
      loadTransforms(visible, path);
      loadNotes(bodyEl, visible, id, path);
    }, scope);
}

// P3-28 (#31 open-notebook, ADAPT): built-in transform library —
// seed the four named transforms, then run any of them in one click.
async function loadTransformLibrary(bodyEl, panel, id, path) {
  const box = el(panel, 'nbTransformLibrary');
  if (!box?.isConnected) return;
  const isCurrent = beginRead(box);
  try {
    const [library, saved] = await Promise.all([
      (await apiFetch(`${path}/transform-library`)).json(),
      (await apiFetch(`${path}/saved-transforms`)).json(),
    ]);
    if (!isCurrent()) return;
    const byName = new Map((saved.saved_transforms || []).map((t) => [t.name, t.id]));
    const items = library.transforms || [];
    box.innerHTML = items.length ? items.map((t) => {
      const savedId = byName.get(t.name);
      return `
      <div class="nb-row">
        <strong>${escapeHtml(t.name)}</strong>
        <span class="kn-mem-content">${escapeHtml((t.prompt || '').slice(0, 120))}</span>
        ${savedId
          ? `<button class="btn-secondary btn-sm" data-nb-library-run="${escapeHtml(savedId)}" data-nb-library-name="${escapeHtml(t.name)}" aria-label="Run transform ${escapeHtml(t.name)}">Run</button>`
          : '<span class="settings-hint">Add ready-made ones to run</span>'}
      </div>`;
    }).join('') : '<p class="settings-hint">No built-in transforms.</p>';
    box.querySelectorAll('[data-nb-library-run]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        btn.disabled = true;
        try {
          const scope = `nb-saved-transform:${btn.dataset.nbLibraryRun}`;
          await apiFetch(`${path}/saved-transforms/${encodeURIComponent(btn.dataset.nbLibraryRun)}/run`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ idempotency_key: intentKey(scope) }),
          });
          clearIntentKey(scope);
          showToast({ type: 'success', message: `"${btn.dataset.nbLibraryName}" saved as a note` });
          await loadTransforms(panel, path);
          await loadNotes(bodyEl, panel, id, path);
        } catch (err) {
          showToast({ type: 'error', message: `Transform failed: ${errMessage(err)}` });
        } finally {
          btn.disabled = false;
        }
      });
    });
  } catch {
    if (isCurrent()) box.innerHTML = '<p class="settings-hint">Could not load the transform library.</p>';
  }
}

async function seedTransformLibrary(bodyEl, panel, id, path) {
  try {
    const scope = `nb-seed:${path}`;
    const data = await (await apiFetch(`${path}/transform-library/seed`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ idempotency_key: intentKey(scope) }),
    })).json();
    clearIntentKey(scope);
    const created = (data.created || []).length;
    showToast({ type: 'success', message: data.deduplicated || !created ? 'Built-in transforms already seeded' : `Seeded ${plural(created, 'built-in transform')}` });
    await loadTransformLibrary(bodyEl, panel, id, path);
  } catch (err) {
    showToast({ type: 'error', message: `Seed failed: ${errMessage(err)}` });
  }
}

// ------------------------------------------------------------- memory tools

export function initMemoryTools(bodyEl, refresh) {
  const form = el(bodyEl, 'memv2ExtractForm');
  const extractBtn = el(bodyEl, 'memv2ExtractBtn');
  if (!extractBtn || extractBtn.dataset.wired) return;
  extractBtn.dataset.wired = '1';
  const textField = el(bodyEl, 'memv2ExtractText');
  const updateDraft = () => setWorkspaceDraftStatus(form, Boolean(textField.value.trim()));
  textField.addEventListener('input', updateDraft);
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const submitted = textField.value.trim();
    if (extractBtn.disabled || !submitted) return;
    extractBtn.disabled = true;
    form.setAttribute('data-workspace-pending-action', '');
    try {
      if (await runExtract(bodyEl, submitted) && form.isConnected) {
        if (textField.value.trim() === submitted) textField.value = '';
        updateDraft();
        refresh();
      }
    } finally {
      extractBtn.disabled = false;
      form.removeAttribute('data-workspace-pending-action');
    }
  });
  el(bodyEl, 'memv2ReflectBtn').addEventListener('click', () => runReflect(bodyEl));
  el(bodyEl, 'memv2TimelineBtn').addEventListener('click', () => loadTimeline(bodyEl));
  el(bodyEl, 'memv2TranscriptBtn').addEventListener('click', () => loadTranscripts(bodyEl));
}

async function runExtract(bodyEl, text) {
  const box = el(bodyEl, 'memv2ExtractResults');
  box.innerHTML = '<p class="settings-hint">Extracting…</p>';
  try {
    const scope = `memory-extract:${text}`;
    const data = await (await apiFetch('/memory/extract', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text, idempotency_key: intentKey(scope) }),
    })).json();
    clearIntentKey(scope);
    if (!box.isConnected) return false;
    if (!data.model_used) {
      box.innerHTML = '<p class="settings-hint">No model is configured, so AI fact-finding is unavailable. Facts already stored by the chat loop still show in Memories above.</p>';
      return false;
    }
    const facts = data.facts || [];
    box.innerHTML = facts.length
      ? `<ul>${facts.map((f) => `<li>${escapeHtml(f)}</li>`).join('')}</ul>`
      : '<p class="settings-hint">No durable facts found in that text.</p>';
    return data.saved > 0;
  } catch (err) {
    if (box.isConnected) box.innerHTML = `<p class="settings-hint">Extraction failed: ${escapeHtml(errMessage(err))}</p>`;
    return false;
  }
}

async function runReflect(bodyEl) {
  const query = el(bodyEl, 'memv2ReflectQ').value.trim();
  const box = el(bodyEl, 'memv2ReflectResults');
  if (!query) { box.innerHTML = '<p class="settings-hint">Type a question first.</p>'; return; }
  box.innerHTML = '<p class="settings-hint">Reflecting…</p>';
  try {
    const scope = `memory-reflect:${query}`;
    const data = await (await apiFetch('/memory/reflect', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ query, idempotency_key: intentKey(scope) }),
    })).json();
    clearIntentKey(scope);
    box.innerHTML = `
      <p><strong>Mental model:</strong> ${escapeHtml(data.mental_model || '')}</p>
      ${(data.observations || []).map((o) => `<p>· ${escapeHtml(o.text)} <small>(evidence: ${escapeHtml((o.evidence || []).join(', '))})</small></p>`).join('')}
      ${(data.open_questions || []).length ? `<p><strong>Open questions:</strong> ${escapeHtml(data.open_questions.join(' · '))}</p>` : ''}`;
  } catch (err) {
    box.innerHTML = `<p class="settings-hint">Reflection unavailable: ${escapeHtml(errMessage(err))}</p>`;
  }
}

async function loadTimeline(bodyEl) {
  const name = el(bodyEl, 'memv2EntityName').value.trim();
  const box = el(bodyEl, 'memv2Timeline');
  if (!name) { box.innerHTML = '<p class="settings-hint">Enter an entity name first.</p>'; return; }
  try {
    const data = await (await apiFetch(`/memory/entities/${encodeURIComponent(name)}/timeline`)).json();
    const rels = data.relations || [];
    box.innerHTML = rels.length
      ? rels.map((r) => `<p>${escapeHtml(r.subject)} ${escapeHtml(r.predicate)} ${escapeHtml(r.object)} <small>(${escapeHtml(r.valid_from || '')} → ${escapeHtml(r.valid_to || 'open')})</small></p>`).join('')
      : '<p class="settings-hint">No relations for this entity.</p>';
  } catch (err) {
    box.innerHTML = `<p class="settings-hint">Timeline failed: ${escapeHtml(errMessage(err))}</p>`;
  }
}

async function loadTranscripts(bodyEl) {
  const chatId = el(bodyEl, 'memv2TranscriptChat').value.trim();
  const box = el(bodyEl, 'memv2TranscriptList');
  try {
    const url = chatId ? `/memory/transcripts?chat_id=${encodeURIComponent(chatId)}` : '/memory/transcripts';
    const data = await (await apiFetch(url)).json();
    const rows = data.transcripts || [];
    box.innerHTML = rows.length
      ? rows.map((t) => `<p><strong>${escapeHtml(t.role)}:</strong> ${escapeHtml((t.text || '').slice(0, 300))}</p>`).join('')
      : '<p class="settings-hint">No transcripts yet — transcripts appear after chats that save memories.</p>';
  } catch {
    box.innerHTML = '<p class="settings-hint">Could not load transcripts.</p>';
  }
}
