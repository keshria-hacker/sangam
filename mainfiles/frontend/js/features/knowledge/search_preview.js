import { apiFetch } from '../../shared/http.js';

export async function previewKnowledgeResult(type, id, {
  label, mount = document.body, returnFocus,
} = {}) {
  if (type !== 'memory' && type !== 'document') return;
  const memory = type === 'memory';
  const title = memory ? 'Saved memory' : label || 'Uploaded file';
  const path = memory ? `/knowledge/memory/${encodeURIComponent(id)}`
    : `/files/${encodeURIComponent(id)}/preview`;
  const dialog = document.createElement('dialog');
  const controller = new AbortController();
  dialog.className = 'file-preview-dialog';
  dialog.setAttribute('aria-label', title);
  dialog.innerHTML = `
    <h2></h2><p role="status">Loading preview…</p>
    <pre role="region" tabindex="0" aria-label="Saved text" hidden></pre>
    <form method="dialog">
      <button type="button" class="btn-secondary" data-preview-retry hidden>Retry preview</button>
      <button class="btn-secondary" autofocus>Close preview</button>
    </form>`;
  const preview = dialog.querySelector('pre');
  const retry = dialog.querySelector('[data-preview-retry]');
  const status = dialog.querySelector('[role=status]');
  dialog.querySelector('h2').textContent = title;
  dialog.addEventListener('close', () => {
    controller.abort();
    dialog.remove();
    if (returnFocus?.isConnected) returnFocus.focus();
  }, { once: true });
  mount.append(dialog);
  dialog.showModal();
  retry.addEventListener('click', () => load(true));
  await load(false);

  async function load(fromRetry) {
    retry.disabled = true;
    status.textContent = 'Loading preview…';
    try {
      const data = await (await apiFetch(path, { signal: controller.signal })).json();
      if (!dialog.open || !dialog.isConnected) return;
      preview.textContent = (memory ? data.content : data.preview) || 'No saved text is available.';
      preview.hidden = false;
      if (fromRetry && [document.body, retry].includes(document.activeElement)) preview.focus();
      retry.hidden = true;
      status.textContent = 'Preview ready.';
    } catch (error) {
      if (!dialog.open || !dialog.isConnected) return;
      status.textContent = error.message;
      retry.hidden = false;
    } finally {
      retry.disabled = false;
    }
  }
}
