import { apiFetch } from '../../shared/http.js';
import { getSettingsAccount } from '../../shared/settings_store.js';

const MAX_TRANSCRIPT_BYTES = 32 * 1024 * 1024;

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
    <p>Restore a Sangam JSON transcript in a new private Chat tab. Keep the original JSON for its attachment references.</p>
    <label for="chatImportFile">Conversation JSON file</label>
    <input id="chatImportFile" type="file" accept=".json,application/json">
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
      status.textContent = 'Choose a Sangam JSON file up to 32 MiB.';
      return;
    }
    status.textContent = 'Reading the transcript…';
    try {
      const transcript = JSON.parse(await file.text());
      if (lifetime.signal.aborted || request !== previewRequest) return;
      if (transcript?.format !== 'sangam.chat' || transcript.version !== 1
          || typeof transcript.conversation?.title !== 'string' || !Array.isArray(transcript.messages)) {
        throw new Error('Invalid transcript');
      }
      previewFile = file;
      const count = transcript.messages.length;
      status.textContent = `${transcript.conversation.title || 'Untitled conversation'} · ${count} saved ${count === 1 ? 'message' : 'messages'}`;
      restore.disabled = false;
    } catch {
      if (!lifetime.signal.aborted && request === previewRequest) {
        status.textContent = 'Choose a version 1 Sangam conversation JSON file.';
      }
    }
  });

  restore.addEventListener('click', async () => {
    if (submitting || !previewFile) return;
    submitting = true;
    input.disabled = close.disabled = restore.disabled = true;
    status.textContent = 'Importing conversation…';
    try {
      const response = await apiFetch('/chats/import', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: previewFile,
        signal: lifetime.signal,
      });
      const result = await response.json();
      if (lifetime.signal.aborted) return;
      const [{ openChatWorkspace }, { loadChatList }] = await Promise.all([
        import('../tabs/tabs.js'), import('./sidebar.js'),
      ]);
      if (lifetime.signal.aborted) return;
      dialog.close();
      void loadChatList();
      openedTab = openChatWorkspace(undefined, result.id, result.model || '');
    } catch (error) {
      if (!lifetime.signal.aborted) status.textContent = error.message || 'Could not import the conversation.';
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
