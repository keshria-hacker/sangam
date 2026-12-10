import { apiFetch } from '../../shared/http.js';
import { originalFileDownload } from '../../shared/downloads.js';
import { attachImageOverlay } from '../image/overlays.js';

const IMAGE_TYPES = new Set(['image/png', 'image/jpeg', 'image/webp', 'image/gif']);
const MEDIA_EXTENSIONS = {
  'image/png': 'png', 'image/jpeg': 'jpg', 'image/webp': 'webp', 'image/gif': 'gif',
  'audio/wav': 'wav', 'audio/x-wav': 'wav', 'audio/wave': 'wav', 'audio/mpeg': 'mp3', 'audio/mp3': 'mp3',
  'audio/ogg': 'ogg', 'audio/webm': 'webm', 'video/webm': 'webm', 'audio/mp4': 'm4a', 'audio/x-m4a': 'm4a',
};

export function renderChatAttachment(root, { chatId, messageId, attachmentId, kind }) {
  const lifetime = new AbortController();
  let mediaUrl;
  let overlayDispose = null;
  // P3-24: image attachments mount the annotated-SVG overlay layer
  // (attachment id is the media id). Additive — the image still shows
  // if the overlay cannot load.
  async function mountOverlay(preview) {
    if (overlayDispose || !/^[a-f0-9]{12}$/.test(attachmentId || '')) return;
    try {
      const mounted = await attachImageOverlay(preview, { mediaId: attachmentId });
      if (mounted) overlayDispose = () => mounted.destroy();
    } catch {
      // Overlay failure never blocks the image itself.
    }
  }
  root.innerHTML = `
    <section class="chat-attachment-view">
      <h2 tabindex="-1">Chat attachment</h2>
      <p data-attachment-status role="status"></p>
      <div data-attachment-content></div>
      <button type="button" class="btn-secondary btn-sm" data-attachment-retry hidden>Retry preview</button>
    </section>`;
  const heading = root.querySelector('h2');
  if (root.id) {
    heading.id = `${root.id}-title`;
    heading.parentElement.setAttribute('aria-labelledby', heading.id);
  }
  const status = root.querySelector('[data-attachment-status]');
  const content = root.querySelector('[data-attachment-content]');
  const retry = root.querySelector('[data-attachment-retry]');

  async function load() {
    retry.hidden = true;
    overlayDispose?.();
    overlayDispose = null;
    status.textContent = 'Loading attachment…';
    content.setAttribute('aria-busy', 'true');
    const path = `/chats/${chatId}/messages/${messageId}/attachments/${attachmentId}`;
    try {
      const response = await apiFetch(path, { signal: lifetime.signal });
      const mediaType = response.headers.get('content-type')?.split(';', 1)[0] || '';
      if (mediaType === 'application/json') {
        const file = await response.json();
        if (lifetime.signal.aborted || !root.isConnected) return;
        heading.textContent = file.filename || 'Uploaded file';
        status.textContent = file.preview ? 'Extracted text preview' : 'No extracted text is available.';
        content.replaceChildren();
        if (file.preview) {
          const text = document.createElement('pre');
          text.className = 'artifact-source';
          text.setAttribute('role', 'region');
          text.setAttribute('aria-label', 'Extracted text preview');
          text.tabIndex = 0;
          text.textContent = file.preview;
          content.replaceChildren(text);
        }
        if (file.original_download_available) {
          content.append(originalFileDownload(file, { signal: lifetime.signal }));
        }
        return;
      }
      const image = IMAGE_TYPES.has(mediaType);
      const audio = mediaType.startsWith('audio/') || (kind === 'audio' && mediaType === 'video/webm');
      if (!image && !audio) throw new Error('This attachment format is unavailable in the viewer.');
      const blob = await response.blob();
      if (lifetime.signal.aborted || !root.isConnected) return;
      const disposition = response.headers.get('content-disposition') || '';
      const filename = /filename="([a-z0-9 _.-]{1,96})"/i.exec(disposition)?.[1];
      const preview = document.createElement(image ? 'img' : 'audio');
      heading.textContent = image ? 'Image attachment' : 'Audio attachment';
      if (image) preview.alt = filename || 'Image from the saved message';
      else {
        preview.controls = true;
        preview.preload = 'metadata';
        preview.setAttribute('aria-label', filename || 'Audio from the saved message');
      }
      if (mediaUrl) URL.revokeObjectURL(mediaUrl);
      mediaUrl = URL.createObjectURL(blob);
      preview.addEventListener('error', () => {
        if (preview.isConnected) {
          status.textContent = 'Could not display this attachment.';
          retry.hidden = false;
        }
      }, { once: true });
      preview.src = mediaUrl;
      if (image) {
        preview.addEventListener('load', () => { void mountOverlay(preview); }, { once: true });
        if (preview.complete && preview.naturalWidth) void mountOverlay(preview);
      }
      const download = document.createElement('a');
      download.className = 'btn-secondary btn-sm chat-attachment-download';
      download.href = mediaUrl;
      download.download = filename || `${image ? 'image' : 'audio'}-attachment.${MEDIA_EXTENSIONS[mediaType] || 'bin'}`;
      download.textContent = image ? 'Download image' : 'Download audio';
      content.replaceChildren(preview, download);
      status.textContent = '';
    } catch (error) {
      if (lifetime.signal.aborted || !root.isConnected) return;
      status.textContent = `Could not load attachment. ${error?.message || String(error)}`;
      retry.hidden = false;
    } finally {
      content.removeAttribute('aria-busy');
    }
  }

  retry.addEventListener('click', () => {
    heading.focus();
    void load();
  });
  void load();
  return () => {
    lifetime.abort();
    overlayDispose?.();
    content.querySelector('audio')?.pause();
    if (mediaUrl) URL.revokeObjectURL(mediaUrl);
  };
}
