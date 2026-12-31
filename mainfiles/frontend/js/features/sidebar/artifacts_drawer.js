/** Read-only drawer. Render only on selection, and never attach a storage bridge. */
import { apiFetch, apiPost } from '../../shared/http.js';
import { validArtifactId } from '../../shared/artifact_ids.js';
import { buildArtifactSrcdoc, guardArtifactFrame } from '../../shared/artifact_kv_bridge.js';
import { renderCodePreview, renderDiagram } from '../../shared/artifact_preview.js';
import { renderMarkdown } from '../../shared/markdown.js';
import { renderDataChart } from '../chat/data_chart.js';
import { getActiveTabId, openArtifactWorkspace, showTool } from '../tabs/tabs.js';

const demo = `<!doctype html>
<html lang="en"><meta charset="utf-8">
<title>Counter</title>
<style>
  body { font: 16px system-ui; margin: 0; background: #faf9f6; color: #202020;
         display: grid; place-content: center; min-height: 100vh; text-align: center }
  output { font: 64px Georgia; margin: 16px }
  button { padding: 12px 24px; background: #202020; color: white;
           border: none; border-radius: 10px; cursor: pointer; font: inherit }
</style>
Counter
<output id="count" aria-live="polite">0</output>
<button type="button">Add one</button>
<script>
  const count = document.querySelector('output');
  document.querySelector('button').onclick = () => count.value = Number(count.value) + 1;
</script></html>`;

export function mountArtifactsDrawer(panel, signal, close, html) {
  panel.innerHTML = `
    <header><h2>Artifacts</h2>
      <button type="button" class="icon-btn" aria-label="Close artifact panel">
        <i class="fa-solid fa-xmark" aria-hidden="true"></i>
      </button>
    </header>
    <div class="artifact-actions">
      <button type="button" class="btn-secondary btn-sm" data-draft hidden>Preview draft</button>
      <button type="button" class="btn-secondary btn-sm" data-demo>HTML demo</button>
      <button type="button" class="btn-secondary btn-sm" data-all>All saved outputs</button>
    </div>
    <div class="artifact-actions">
      <h3>Recent</h3>
      <button type="button" class="btn-secondary btn-sm" data-refresh>Refresh</button>
    </div>
    <p class="settings-hint" role="status"></p>
    <div class="artifact-recent"></div>
    <div class="artifact-actions" data-options hidden>
      <h3 tabindex="-1"></h3>
      <button type="button" class="btn-secondary btn-sm" data-source>View source</button>
      <button type="button" class="btn-primary btn-sm" data-save hidden>Save and edit</button>
      <button type="button" class="btn-secondary btn-sm" data-open>Open in tab</button>
    </div>
    <div class="artifact-display" role="region" aria-label="Artifact preview"></div>`;
  const find = selector => panel.querySelector(selector);
  const status = find('[role="status"]');
  const list = find('.artifact-recent');
  const display = find('.artifact-display');
  const options = find('[data-options]');
  const source = find('[data-source]');
  const open = find('[data-open]');
  const save = find('[data-save]');
  let selection, dispose, request;
  const sample = { title: 'Counter', type: 'html', content: demo, editable: true };
  const chat = html ? { title: 'Chat HTML', type: 'html', content: html, editable: true } : null;
  let current;
  save.onclick = async () => {
    const art = current;
    if (!art?.editable || save.disabled) return;
    save.disabled = true;
    save.textContent = 'Saving…';
    art.key ??= globalThis.crypto?.randomUUID?.()
      || `html-${Date.now()}-${Math.random().toString(36).slice(2)}`;
    try {
      const data = await (await apiPost('/artifacts', {
        title: art.title, type: 'html', content: art.content, idempotency_key: art.key,
      })).json();
      if (!validArtifactId(data.id)) throw new Error('Missing artifact ID');
      if (signal.aborted) return;
      art.id = data.id;
      if (art === current) {
        open.hidden = false;
        save.hidden = true;
        openArtifactWorkspace(art.id);
      } else status.textContent = 'Saved in Documents.';
    } catch {
      if (!signal.aborted) status.textContent = 'Could not confirm the save. Retry or check Saved outputs.';
    } finally {
      save.disabled = false;
      save.textContent = 'Save and edit';
    }
  };
  const cleanup = () => {
    dispose?.();
    dispose = null;
    display.replaceChildren();
    display.classList.remove('assistant-response');
  };
  signal.addEventListener('abort', () => {
    request?.abort();
    cleanup();
  }, { once: true });

  async function render(art, raw = false) {
    cleanup();
    const token = {};
    selection = token;
    const content = String(art.content ?? '');
    current = art;
    const type = art.type === 'code' && /^html?$/i.test(art.language) ? 'html' : art.type;
    options.hidden = false;
    options.querySelector('h3').textContent = art.title || 'Untitled';
    open.hidden = !validArtifactId(art.id);
    save.hidden = !art.editable || !open.hidden;
    open.onclick = () => openArtifactWorkspace(art.id);
    source.textContent = raw ? 'Preview' : 'View source';
    source.onclick = () => render(art, !raw);
    source.hidden = !['html', 'react', 'diagram', 'chart', 'doc', 'markdown'].includes(type);
    try {
      if (raw || type === 'code') {
        renderCodePreview(display, content, art.language || type);
      } else if (type === 'html' || type === 'react') {
        const srcdoc = type === 'html' ? buildArtifactSrcdoc(content, null)
          : (await import('../../shared/react_artifact.js')).reactArtifactDocument(content);
        if (signal.aborted || token !== selection) return;
        const frame = document.createElement('iframe');
        frame.setAttribute('sandbox', 'allow-scripts');
        frame.title = type === 'html' ? 'HTML preview' : 'React preview';
        frame.srcdoc = srcdoc;
        display.append(frame);
        dispose = guardArtifactFrame(frame);
      } else if (type === 'doc' || type === 'markdown') {
        display.classList.add('assistant-response');
        display.innerHTML = renderMarkdown(content);
      } else if (type === 'diagram') {
        display.innerHTML = renderDiagram(content, { showSyntax: false });
      } else if (type !== 'chart' || !renderDataChart(display, content)) {
        renderCodePreview(display, content, 'plaintext');
      }
    } catch {
      display.textContent = 'Preview unavailable. Open the source to inspect this output.';
    }
  }

  function local(art) {
    request?.abort();
    status.textContent = '';
    void render(art);
  }

  async function load(id) {
    request?.abort();
    const controller = new AbortController();
    request = controller;
    status.textContent = id ? 'Loading preview…' : 'Loading saved outputs…';
    try {
      const path = id ? `/artifacts/${encodeURIComponent(id)}` : '/artifacts?limit=12';
      const data = await (await apiFetch(path, { signal: controller.signal })).json();
      if (controller.signal.aborted) return;
      status.textContent = '';
      if (id) {
        if (data.id !== id) throw new Error('Unexpected artifact');
        return render(data);
      }
      const items = (data.artifacts || []).filter(art => validArtifactId(art.id));
      if (!items.length) status.textContent = 'No saved outputs yet. Try the HTML demo.';
      list.replaceChildren(...items.map(art => {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'btn-secondary btn-sm';
        const title = document.createElement('span');
        title.textContent = art.title || 'Untitled';
        const type = document.createElement('small');
        type.textContent = art.type;
        button.append(title, type);
        button.addEventListener('click', () => load(art.id));
        return button;
      }));
    } catch {
      if (!controller.signal.aborted) status.textContent = id
        ? 'Could not open this output. Refresh the list and try again.'
        : 'Could not load outputs. Try Refresh.';
    }
  }

  find('header button').onclick = close;
  find('[data-all]').onclick = () => showTool('work.artifacts');
  find('[data-demo]').onclick = () => local(sample);
  find('[data-refresh]').onclick = () => load();
  const editor = document.getElementById(`tabbody-${getActiveTabId()}`)?.querySelector('[data-preview-type]');
  const draft = editor?.querySelector('#ceContent:not([hidden])');
  if (draft) {
    const preview = find('[data-draft]');
    preview.hidden = false;
    preview.onclick = () => local({
      title: editor.querySelector('#ceTitle')?.value || 'Current draft',
      type: editor.dataset.previewType, content: draft.value,
    });
  }
  if (chat) {
    const fromChat = document.createElement('button');
    fromChat.type = 'button';
    fromChat.className = 'btn-secondary btn-sm';
    fromChat.textContent = 'Chat HTML';
    fromChat.onclick = () => local(chat);
    find('.artifact-actions').prepend(fromChat);
    void render(chat);
  }
  void load();
}
