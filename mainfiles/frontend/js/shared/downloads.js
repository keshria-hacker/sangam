import { apiFetch, plainApiMessage } from './http.js';

export function downloadBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function downloadText(text, filename, type = 'text/plain') {
  downloadBlob(new Blob([text], { type: `${type};charset=utf-8` }), filename);
}

export async function downloadConversationExport(chatId, format, { signal } = {}) {
  const known = { markdown: 'md', md: 'md', json: 'json', txt: 'txt', pdf: 'pdf' };
  const extension = known[format] || 'md';
  const path = `/chats/${encodeURIComponent(chatId)}/export?format=${extension === 'md' ? 'markdown' : extension}`;
  const response = await apiFetch(path, { signal, cache: 'no-store', redirect: 'error' });
  // P51B124-H: an error reply used to download as a "successful"
  // export file, and the server's chat-title filename was ignored
  // for sangam-chat-<id>. Say the plain reason; keep the title.
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(plainApiMessage(response.status, body.detail,
      response.statusText, null, body.error?.message));
  }
  const blob = await response.blob();
  if (signal?.aborted) return false;
  // RAG judge: an empty reply saved as a successful export.
  if (blob.size === 0) {
    throw new Error('That export came back empty. Please try again.');
  }
  const disposition = response.headers.get('content-disposition') || '';
  const named = /filename\*=UTF-8''([^;]+)/i.exec(disposition)?.[1]
    || /filename="([^"]+)"/i.exec(disposition)?.[1];
  let filename = `sangam-chat-${chatId}.${extension}`;
  if (named) { try { filename = decodeURIComponent(named); } catch { filename = named; } }
  downloadBlob(blob, filename);
  return true;
}

/** P8-CHAT-1: export a whole folder (group) of chats as one zip. */
export async function downloadFolderExport(groupName, { signal } = {}) {
  const path = `/chat/export-folder?group_name=${encodeURIComponent(groupName)}`;
  const response = await apiFetch(path, { signal, cache: 'no-store', redirect: 'error' });
  // RAG judge: an error/empty reply saved as a successful zip.
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(plainApiMessage(response.status, body.detail,
      response.statusText, null, body.error?.message));
  }
  const blob = await response.blob();
  if (signal?.aborted) return false;
  if (blob.size === 0) {
    throw new Error('That export came back empty. Please try again.');
  }
  downloadBlob(blob, `sangam-folder-${groupName}.zip`);
  return true;
}

export function originalFileDownload(file, { signal } = {}) {
  const wrapper = document.createElement('div');
  const button = document.createElement('button');
  button.className = 'btn-secondary btn-sm';
  button.type = 'button';
  button.textContent = 'Download original';
  button.setAttribute('aria-label', `Download original ${file.filename}`);
  const status = document.createElement('p');
  status.setAttribute('role', 'status');
  wrapper.append(button, status);
  button.addEventListener('click', async () => {
    if (button.hasAttribute('aria-disabled') || signal?.aborted) return;
    button.setAttribute('aria-disabled', 'true');
    status.textContent = 'Preparing the original file…';
    try {
      const response = await apiFetch(`/files/${encodeURIComponent(file.file_id)}/download`, {
        signal, cache: 'no-store', redirect: 'error',
      });
      // RAG judge: an error/empty reply saved as the file.
      if (!response.ok) {
        const body = await response.json().catch(() => ({}));
        throw new Error(plainApiMessage(response.status, body.detail,
          response.statusText, null, body.error?.message));
      }
      const blob = await response.blob();
      if (!button.isConnected || signal?.aborted) return;
      if (blob.size === 0) {
        throw new Error('That file came back empty. Please try again.');
      }
      downloadBlob(blob, file.filename);
      status.textContent = 'Download started.';
    } catch (error) {
      if (button.isConnected && !signal?.aborted) {
        status.textContent = `Could not download the original file. ${error.message}`;
      }
    } finally {
      button.removeAttribute('aria-disabled');
    }
  });
  return wrapper;
}

export function downloadCsv(rows, filename) {
  const csv = rows.map((row) => row.map((cell) => {
    // Keep numeric chart data numeric and treat supplied text as literal.
    const text = String(cell);
    const literal = typeof cell === 'string' && (/^[=+@-]/.test(text.trimStart()) || /^[\t\r\n]/.test(text))
      ? "'" + text : text;
    return '"' + literal.replaceAll('"', '""') + '"';
  }).join(',')).join('\r\n');
  downloadText(csv, filename, 'text/csv');
}
