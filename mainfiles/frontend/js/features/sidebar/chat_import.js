import { apiFetch } from '../../shared/http.js';
import { getSettingsAccount } from '../../shared/settings_store.js';

// P30-UI23: a refused file marks the picker, and the input resets
// so picking the same file again actually retries.
function markInvalid(field) {
  if (!field) return;
  field.setAttribute('aria-invalid', 'true');
  field.addEventListener('change', () => field.removeAttribute('aria-invalid'), { once: true });
  field.focus();
}

const MAX_TRANSCRIPT_BYTES = 32 * 1024 * 1024;

// P7-1: import a Sangam transcript or a foreign chat export (a
// conversations.json from another chat product, or a Gemini
// MyActivity file from Google Takeout). The server parses and counts
// first (preview, no writes); the user confirms before anything is
// imported, and conversations already imported are skipped.
export function openChatImportDialog(trigger) {
  if (document.querySelector('[data-chat-import-dialog]')) return;
  const accountSignal = getSettingsAccount()?.signal;
  if (accountSignal?.aborted) return;
  const lifetime = new AbortController();
  const dialog = document.createElement('dialog');
  dialog.className = 'file-preview-dialog';
  dialog.setAttribute('data-chat-import-dialog', '');
  dialog.setAttribute('aria-labelledby', 'chatImportTitle');
  dialog.innerHTML = `
    <h2 id="chatImportTitle">Import conversation</h2>
    <p>Import a Sangam conversation JSON, a conversations.json export from
    another chat app, or a Gemini MyActivity file from Google Takeout.
    Imported chats are private to your account; ones you already imported
    are skipped.</p>
    <label for="chatImportFile">Export file</label>
    <input id="chatImportFile" type="file" accept=".json,.html,application/json,text/html">
    <p role="status" data-import-status></p>
    <form method="dialog" class="chat-share-actions">
      <button type="button" class="btn-primary" data-restore disabled>Import conversation</button>
      <button class="btn-secondary" data-close>Cancel</button>
    </form>`;
  const input = dialog.querySelector('input');
  const status = dialog.querySelector('[data-import-status]');
  const restore = dialog.querySelector('[data-restore]');
  const close = dialog.querySelector('[data-close]');
  let previewFile;
  let previewRequest = 0;
  let submitting = false;
  let openedTab;

  input.addEventListener('change', async () => {
    const request = ++previewRequest;
    const file = input.files?.[0];
    previewFile = null;
    restore.disabled = true;
    status.textContent = '';
    if (!file) return;
    if (!file.size || file.size > MAX_TRANSCRIPT_BYTES) {
      status.textContent = 'Choose an export file up to 32 MiB.';
      input.value = '';
      markInvalid(input);
      return;
    }
    status.textContent = 'Reading the export…';
    try {
      // A Sangam transcript previews locally (no round-trip, and the
      // picker stays usable before sign-in settles); foreign exports
      // are counted by the server, which owns those parsers.
      try {
        const local = JSON.parse(await file.text());
        if (local?.format === 'sangam.chat' && local.version === 1
            && typeof local.conversation?.title === 'string' && Array.isArray(local.messages)) {
          if (lifetime.signal.aborted || request !== previewRequest) return;
          previewFile = file;
          const count = local.messages.length;
          status.textContent = `${local.conversation.title || 'Untitled conversation'} · ${count} saved ${count === 1 ? 'message' : 'messages'}`;
          restore.disabled = false;
          return;
        }
      } catch { /* not JSON (e.g. Takeout HTML) — server preview below */ }
      const response = await apiFetch('/chats/import/preview', {
        method: 'POST',
        headers: { 'Content-Type': 'application/octet-stream' },
        body: file,
        signal: lifetime.signal,
      });
      const preview = await response.json();
      if (lifetime.signal.aborted || request !== previewRequest) return;
      previewFile = file;
      if (preview.format === 'sangam') {
        const count = preview.message_count;
        status.textContent = `${preview.titles?.[0] || 'Untitled conversation'} · ${count} saved ${count === 1 ? 'message' : 'messages'}`;
        restore.disabled = false;
        return;
      }
      const chats = preview.conversation_count;
      const messages = preview.message_count;
      const parts = [
        `${preview.label} · ${chats} ${chats === 1 ? 'conversation' : 'conversations'}`,
        `${messages} ${messages === 1 ? 'message' : 'messages'}`,
      ];
      if (preview.duplicate_count) {
        parts.push(`${preview.duplicate_count} already imported (will be skipped)`);
      }
      if (preview.skipped_empty) parts.push(`${preview.skipped_empty} empty (skipped)`);
      if (preview.titles?.length) parts.push(preview.titles.slice(0, 3).join(' · '));
      status.textContent = parts.join(' — ');
      restore.disabled = chats - (preview.duplicate_count || 0) <= 0;
      if (restore.disabled) status.textContent += ' — nothing new to import.';
    } catch (error) {
      if (!lifetime.signal.aborted && request === previewRequest) {
        status.textContent = error.message || 'Could not read this export file.';
        input.value = '';
        markInvalid(input);
      }
    }
  });

  restore.addEventListener('click', async () => {
    if (submitting || !previewFile) return;
    submitting = true;
    input.disabled = close.disabled = restore.disabled = true;
    status.textContent = 'Importing…';
    try {
      // P50-AUTO: one intent per import file — a lost response
      // replays instead of restoring the conversations twice.
      if (!previewFile._sangamImportKey) {
        previewFile._sangamImportKey = globalThis.crypto?.randomUUID?.()
          || `k-${Date.now()}-${Math.random().toString(36).slice(2)}`;
      }
      const response = await apiFetch('/chats/import', {
        method: 'POST',
        headers: { 'Content-Type': 'application/octet-stream',
          'X-Idempotency-Key': previewFile._sangamImportKey },
        body: previewFile,
        signal: lifetime.signal,
      });
      const result = await response.json();
      if (lifetime.signal.aborted) return;
      const [{ openChatWorkspace }, { loadChatList }] = await Promise.all([
        import('../tabs/tabs.js'), import('./sidebar.js'),
      ]);
      if (lifetime.signal.aborted) return;
      void loadChatList();
      if (result.id) {
        dialog.close();
        openedTab = openChatWorkspace(undefined, result.id, result.model || '');
      } else {
        status.textContent = 'Nothing new was imported — those conversations are already here.';
        previewFile = null;
        input.value = '';
      }
    } catch (error) {
      if (!lifetime.signal.aborted) status.textContent = error.message || 'Could not import the conversations.';
    } finally {
      submitting = false;
      input.disabled = close.disabled = false;
      restore.disabled = !previewFile;
    }
  });
  dialog.addEventListener('cancel', (event) => { if (submitting) event.preventDefault(); });
  const closeOnAccountChange = () => dialog.close();
  accountSignal?.addEventListener('abort', closeOnAccountChange, { once: true });
  dialog.addEventListener('close', () => {
    lifetime.abort();
    accountSignal?.removeEventListener('abort', closeOnAccountChange);
    dialog.remove();
    const target = openedTab ? document.getElementById(`tab-${openedTab}`) : trigger;
    if (target?.isConnected) target.focus();
  }, { once: true });
  document.body.append(dialog);
  dialog.showModal();
}
