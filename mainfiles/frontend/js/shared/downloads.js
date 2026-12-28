import { apiFetch, plainApiMessage } from './http.js';

export function downloadBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

// RAJ-D: media result/picture downloads were plain anchors, so a
// gone file or an ended sign-in saved the server's error reply
// as the result. Fetch in-page like the data downloads: an error
// or empty reply is plain words and nothing is downloaded; the
// href stays for right-click / open-in-new-tab. Blob links are
// already checked where they are made, so they pass through.
export function wireGuardedDownloadLinks(root, onError, onSuccess) {
  root.querySelectorAll(
    'a.media-download-link[href]:not([data-guarded-download])',
  ).forEach((link) => {
    if (link.href.startsWith('blob:')) return;
    link.dataset.guardedDownload = '1';
    link.addEventListener('click', async (event) => {
      if (event.metaKey || event.ctrlKey || event.shiftKey
          || event.altKey || event.button !== 0) return;
      event.preventDefault();
      if (link.dataset.downloading) return;
      link.dataset.downloading = '1';
      try {
        const response = await fetch(link.href, {
          credentials: 'include', cache: 'no-store',
        });
        if (!response.ok) {
          const body = await response.json().catch(() => ({}));
          throw new Error(plainApiMessage(response.status,
            body.detail, response.statusText, null,
            body.error?.message));
        }
        const blob = await response.blob();
        if (blob.size === 0) {
          throw new Error('That file came back empty. Please try again.');
        }
        const disposition = response.headers
          .get('Content-Disposition') || '';
        let name = link.getAttribute('download')
          || disposition.match(/filename\*?=(?:UTF-8'')?"?([^";]+)"?/i)?.[1]
          || new URL(link.href).pathname.split('/').pop()
          || 'download';
        try { name = decodeURIComponent(name); } catch { /* keep */ }
        if (!/\.[A-Za-z0-9]{2,5}$/.test(name) && blob.type.includes('/')) {
          name += `.${blob.type.split('/')[1].split(';')[0]}`;
        }
        // RAU-D: an ended sign-in behind a proxy can answer
        // 200 with an error page; saving that body under the
        // result name is saving the error itself (RAZ-D: the
        // one shared judge below, plain/type-less included).
        refuseErrorPage(blob, name);
        downloadBlob(blob, name);
        // RAN-D: guarded downloads landed in silence, unlike
        // the neighbouring downloads that name the file.
        onSuccess?.(name);
      } catch (error) {
        onError?.(`Could not download. ${error?.message || error}`
          + ' Nothing was downloaded.');
      } finally {
        delete link.dataset.downloading;
      }
    });
  });
}

// RAU judge: a 200 HTML/JSON error page (ended sign-in
// behind a proxy) must never save under an export/file
// name — the RAU-D guarded-link rule, for every export.
const PLAIN_FILE_EXTS = new Set(['txt', 'md', 'markdown', 'csv',
  'log', 'srt', 'vtt', 'text', 'css', 'js', 'ts', 'py', 'java',
  'c', 'cpp', 'h', 'rs', 'go', 'rb', 'php', 'sh', 'yml', 'yaml',
  'toml', 'ini', 'mmd',
  // RAZ judge: jsonl/ndjson/tsv are genuine text names.
  'jsonl', 'ndjson', 'tsv']);
const KNOWN_FILE_EXTS = new Set(['mp4', 'mp3', 'wav', 'ogg',
  'webm', 'mov', 'png', 'jpg', 'jpeg', 'gif', 'webp', 'avif',
  'pdf', 'zip', 'docx', 'xlsx', 'pptx', 'odt', 'ods', 'odp',
  'ics', 'json', 'html', 'htm', 'svg', 'xml', 'epub', 'mobi',
  'excalidraw', 'drawio',
  // RAZ judge: fresh known binary/structured names refuse
  // plain/type-less error bodies like the names above.
  'tar', 'gz', '7z', 'apk', 'exe', 'dmg', 'iso', 'bin',
  'db', 'sqlite', 'parquet', 'onnx', 'gguf', 'woff2',
  'ttf', 'ico', 'bmp', 'tiff', 'heic', 'flac', 'aac',
  'm4a', 'avi', 'mkv', 'doc', 'xls', 'ppt', 'rtf',
  'azw3', 'cbz', 'psd', 'obj', 'stl', 'dwg', 'gcode']);

function refuseErrorPage(blob, filename) {
  const ext = String(filename || '').split('.').pop()
    ?.toLowerCase();
  // RAW judge: cross-type error pages too (see above).
  // RAZ judge: problem+json/xml is an error reply under
  // any name, even the .json/.xml name it saved under.
  if (blob.type.startsWith('application/problem+json')
      || blob.type.startsWith('application/problem+xml')
      || (blob.type.startsWith('text/html')
        && ext !== 'html' && ext !== 'htm')
      || ((blob.type.startsWith('application/json')
        || blob.type.startsWith('text/json')
        || /\+json(;|$)/.test(blob.type)  // RAX judge
        || blob.type.startsWith('application/problem+json'))
        && ext !== 'json')
      || blob.type.startsWith('application/xhtml+xml')
      || blob.type.startsWith('application/problem+xml')
      // RAX-D: plain-XML error page too (see above); a
      // genuine .xml/.svg file keeps its name.
      || ((blob.type.startsWith('application/xml')
        || blob.type.startsWith('text/xml')
              || /\+xml(;|$)/.test(blob.type))
        && ext !== 'xml' && ext !== 'svg')
      // RAZ-D: a text/plain or type-less error body saved
      // under a known binary/structured name too; plain is
      // the genuine file only for text names, and a
      // type-less body only refuses under a known name.
      || (blob.type.startsWith('text/plain')
        && !PLAIN_FILE_EXTS.has(ext))
      || (!blob.type && KNOWN_FILE_EXTS.has(ext))) {
    throw new Error('That file came back as an error page, '
      + 'not the file itself. Sign in again, then retry.');
  }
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
  refuseErrorPage(blob, filename); // error page never saves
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
  refuseErrorPage(blob, 'folder.zip'); // error page never saves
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
      refuseErrorPage(blob, file.filename); // error page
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
