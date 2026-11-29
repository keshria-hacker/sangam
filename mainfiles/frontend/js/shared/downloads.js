import { apiFetch } from './http.js';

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
  const isJson = format === 'json';
  const path = `/chats/${encodeURIComponent(chatId)}/export${isJson ? '?format=json' : ''}`;
  const response = await apiFetch(path, { signal, cache: 'no-store', redirect: 'error' });
  const blob = await response.blob();
  if (signal?.aborted) return false;
  downloadBlob(blob, `sangam-chat-${chatId}.${isJson ? 'json' : 'md'}`);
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
      const blob = await response.blob();
      if (!button.isConnected || signal?.aborted) return;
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
