/**
 * Diagrams section — Create > Diagrams (Batch 7, diagram-design analogue).
 *
 * Catalogue picker -> template inserted into an editor -> live Mermaid
 * preview -> lint results -> brand select -> import file input -> export
 * buttons. Export is frontend-only: Export SVG serializes the rendered
 * Mermaid SVG element; Export PNG draws it onto a canvas. If Mermaid has
 * not rendered (CDN missing, invalid source), the buttons show a plain
 * "diagram not rendered yet" state instead of failing silently.
 *
 * Honest limits, stated in the UI: lint covers only what is statically
 * checkable (accent count, node count, label length, title). Overlap and
 * clipping checks are visual. Import is best-effort (see backend).
 */
import { apiGet, apiPost } from '../../shared/http.js';
import { showToast } from '../../shared/toast.js';
import { escapeHtml, setWorkspaceDraftStatus } from '../../shared/utils.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { renderMermaidSvg, mermaidDiagramText } from '../../shared/markdown.js';

console.log('[Module] create/diagrams.js loaded');

let catalogue = [];
let renderSeq = 0;
const previewIds = new WeakMap();

async function loadCatalogue() {
  if (catalogue.length) return catalogue;
  const data = await (await apiGet('/diagrams/catalogue')).json();
  catalogue = (data && data.diagrams) || [];
  return catalogue;
}

async function loadBrands() {
  const data = await (await apiGet('/diagrams/brands')).json();
  return (data && data.brands) || [];
}

function download(filename, blob) {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}

async function renderPreview(root) {
  const editor = root.querySelector('[data-diag-editor]');
  const preview = root.querySelector('[data-diag-preview]');
  const code = editor.value;
  const seq = ++renderSeq;
  previewIds.set(root, seq);
  preview.replaceChildren();
  // The text view is derived from the source, not the render, so it is
  // updated before the Mermaid check: it stays available when the CDN is
  // missing and when the source fails to render.
  const textEl = root.querySelector('[data-diag-text]');
  if (textEl) textEl.innerHTML = mermaidDiagramText(code);
  // OPT-8: renderMermaidSvg loads Mermaid on first use, so there is no
  // "not loaded yet" state anymore — the text view above stays available
  // while the lib loads, and a failed load lands in the catch below.
  try {
    const svg = await renderMermaidSvg(code);
    if (!root.isConnected || previewIds.get(root) !== seq || editor.value !== code) return;
    preview.innerHTML = svg;
  } catch (err) {
    if (!root.isConnected || previewIds.get(root) !== seq || editor.value !== code) return;
    preview.innerHTML = `<p class="team-error">Mermaid could not render this diagram: ${escapeHtml(err?.message || String(err))}</p>`;
  }
}

function renderBrandOptions(root, brands) {
  const sel = root.querySelector('[data-diag-brand]');
  const previous = sel.value;
  sel.innerHTML = '<option value="">Default style</option>' + brands.map((b) =>
    `<option value="${escapeHtml(b.id)}">${escapeHtml(b.name)} (${escapeHtml(b.accent)})</option>`).join('');
  if (brands.some(({ id }) => id === previous)) sel.value = previous;
}

export async function renderDiagramsSection(bodyEl) {
  bodyEl.innerHTML = `
    <div class="diagrams-section">
      <h3>Diagrams</h3>
      <div class="settings-hint diagrams-onboarding">
        <strong>Style guide:</strong> one accent color for the one or two things that matter,
        1px hairlines, no shadows, coordinates on a 4px grid. Lint checks only what is
        statically checkable (accent count, node count, label length, title) — overlap and
        clipping are visual checks on the rendered diagram. Imports are best-effort:
        only basic shapes and connectors convert; the rest becomes warnings, never invented nodes.
      </div>
      <details class="advanced-section"><summary>Advanced: brand style</summary>
      <div class="diagrams-brand-row">
        <input type="text" class="provider-key-input" data-diag-brand-name placeholder="Brand name" aria-label="Brand name">
        <input type="text" class="provider-key-input" data-diag-brand-accent placeholder="#3A7BD5" aria-label="Brand accent color">
        <button class="btn-secondary btn-sm" type="button" data-diag-brand-create>Create your brand</button>
      </div>
      </details>
      <div class="diagrams-picker" data-diag-picker><p class="settings-hint">Loading catalogue…</p></div>
      <div class="diagrams-editor-row">
        <textarea class="provider-key-input diag-source-textarea" data-diag-editor rows="12" placeholder="Pick a diagram type to load its template…" aria-label="Diagram source"></textarea>
      </div>
      <div class="diagrams-editor-actions">
        <select class="provider-key-input" data-diag-brand aria-label="Brand"><option value="">Default style</option></select>
        <button class="btn-secondary btn-sm" type="button" data-diag-apply-brand>Apply brand</button>
        <button class="btn-secondary btn-sm" type="button" data-diag-lint>Run lint</button>
        <button class="btn-secondary btn-sm" type="button" data-diag-export-source>Download source</button>
        <button class="btn-secondary btn-sm" type="button" data-diag-export-svg>Export SVG</button>
        <button class="btn-secondary btn-sm" type="button" data-diag-export-png>Export PNG</button>
        <button class="btn-secondary btn-sm" type="button" data-diag-open-import>Import file</button>
        <input type="file" data-diag-import hidden accept=".mmd,.mermaid,.drawio,.xml,.excalidraw,.json">
      </div>
      <div data-diag-lint-out role="status"></div>
      <div data-diag-import-out role="status"></div>
      <div class="diagrams-preview" data-diag-preview><p class="settings-hint">Live preview appears here.</p></div>
      <div data-diag-text></div>
    </div>`;

  const picker = bodyEl.querySelector('[data-diag-picker]');
  const editor = bodyEl.querySelector('[data-diag-editor]');
  const preview = bodyEl.querySelector('[data-diag-preview]');
  const lintOut = bodyEl.querySelector('[data-diag-lint-out]');
  const importOut = bodyEl.querySelector('[data-diag-import-out]');
  const brandForm = bodyEl.querySelector('.diagrams-brand-row');
  const brandName = brandForm.querySelector('[data-diag-brand-name]');
  const brandAccent = brandForm.querySelector('[data-diag-brand-accent]');
  const brandCreate = brandForm.querySelector('[data-diag-brand-create]');
  let savedSource = '';
  let savedBrand = JSON.stringify(['', '']);
  let sourceRevision = 0;
  let brandRevision = 0;
  let lintRevision = 0;
  let activeRequests = 0;
  let debounce = null;
  const readBrand = () => JSON.stringify([brandName.value, brandAccent.value]);
  const syncBrand = () => setWorkspaceDraftStatus(brandForm, savedBrand !== readBrand());
  const syncSource = () => setWorkspaceDraftStatus(editor, savedSource !== editor.value);
  brandForm.addEventListener('input', syncBrand);

  async function post(path, payload) {
    activeRequests += 1;
    bodyEl.setAttribute('data-workspace-pending-action', '');
    try {
      return await (await apiPost(path, payload)).json();
    } finally {
      activeRequests -= 1;
      bodyEl.toggleAttribute('data-workspace-pending-action', activeRequests > 0);
    }
  }

  async function refreshBrands() {
    const revision = ++brandRevision;
    const brands = await loadBrands();
    if (bodyEl.isConnected && revision === brandRevision) renderBrandOptions(bodyEl, brands);
  }

  function sourceChanged(delay = 0) {
    sourceRevision += 1;
    lintOut.replaceChildren();
    importOut.replaceChildren();
    syncSource();
    clearTimeout(debounce);
    preview.replaceChildren();
    if (delay) debounce = setTimeout(() => bodyEl.isConnected && renderPreview(bodyEl), delay);
    else void renderPreview(bodyEl);
  }

  editor.addEventListener('input', () => sourceChanged(400));
  function replaceSource(value) {
    editor.value = value;
    sourceChanged();
  }

  const confirmReplace = async () => {
    if (!editor.value || editor.value === savedSource) return true;
    return showConfirmDialog({
      title: 'Replace the unsaved diagram source?',
      message: 'Your unsaved diagram source will be permanently removed.',
      confirmLabel: 'Replace',
      danger: false,
    });
  };

  async function renderCatalogue() {
    try {
      const cats = await loadCatalogue();
      if (!bodyEl.isConnected) return;
      picker.innerHTML = cats.map((c) =>
        `<button class="btn-secondary btn-sm" type="button" data-diag-type="${escapeHtml(c.id)}">${escapeHtml(c.name)}</button>`).join('') +
        `<p class="settings-hint">${cats.map((c) => `${escapeHtml(c.name)} — ${escapeHtml(c.use)}`).join(' · ')}</p>`;
      picker.querySelectorAll('[data-diag-type]').forEach((btn) => {
        btn.addEventListener('click', async () => {
          const entry = cats.find((c) => c.id === btn.dataset.diagType);
          if (entry && await confirmReplace()) replaceSource(entry.template);
        });
      });
    } catch {
      picker.innerHTML = '<p class="team-error">Catalogue unavailable.</p>';
    }
  }

  brandCreate.addEventListener('click', async () => {
    const submitted = readBrand();
    const name = brandName.value.trim();
    const accent = brandAccent.value.trim() || '#3A7BD5';
    if (!name) { showToast({ type: 'info', title: 'Name your brand first' }); return; }
    brandCreate.disabled = true;
    try {
      await post('/diagrams/brands', { name, accent });
      if (!bodyEl.isConnected) return;
      savedBrand = submitted;
      syncBrand();
      showToast({ type: 'success', title: 'Brand saved' });
      try { await refreshBrands(); }
      catch { showToast({ type: 'error', title: 'Could not reload brand options' }); }
    } catch (err) {
      if (bodyEl.isConnected) showToast({ type: 'error', title: 'Could not save brand', message: err?.message || String(err) });
    } finally {
      brandCreate.disabled = false;
    }
  });

  bodyEl.querySelector('[data-diag-apply-brand]').addEventListener('click', async () => {
    const brandId = bodyEl.querySelector('[data-diag-brand]').value;
    if (!brandId) { showToast({ type: 'info', title: 'Pick a brand first' }); return; }
    const revision = ++sourceRevision;
    try {
      const data = await post('/diagrams/brands/apply', { template: editor.value, brand_id: brandId });
      if (!bodyEl.isConnected || revision !== sourceRevision) return;
      replaceSource(data.mermaid || editor.value);
      showToast({ type: 'success', title: 'Brand applied' });
    } catch (err) {
      if (bodyEl.isConnected && revision === sourceRevision) {
        showToast({ type: 'error', title: 'Could not apply brand', message: err?.message || String(err) });
      }
    }
  });

  bodyEl.querySelector('[data-diag-lint]').addEventListener('click', async () => {
    const revision = ++lintRevision;
    const source = editor.value;
    const current = () => bodyEl.isConnected && lintRevision === revision && editor.value === source;
    try {
      const data = await post('/diagrams/lint', { mermaid: source });
      if (!current()) return;
      const issues = data.issues || [];
      lintOut.innerHTML = issues.length
        ? `<ul>${issues.map((i) => `<li>[${escapeHtml(i.level)}] ${escapeHtml(i.rule)}: ${escapeHtml(i.message)}</li>`).join('')}</ul>`
        : '<p class="settings-hint">Lint passed — no statically checkable issues. Overlap/clipping still need a visual check.</p>';
      if (data.note) lintOut.innerHTML += `<p class="settings-hint">${escapeHtml(data.note)}</p>`;
    } catch (err) {
      if (current()) lintOut.innerHTML = `<p class="team-error">Lint failed: ${escapeHtml(err?.message || String(err))}</p>`;
    }
  });

  const importInput = bodyEl.querySelector('[data-diag-import]');
  bodyEl.querySelector('[data-diag-open-import]').addEventListener('click', () => importInput.click());
  importInput.addEventListener('change', async (e) => {
    const file = e.target.files && e.target.files[0];
    e.target.value = '';
    if (!file || !(await confirmReplace())) return;
    const revision = ++sourceRevision;
    const name = file.name.toLowerCase();
    const format = name.endsWith('.drawio') || name.endsWith('.xml') ? 'drawio'
      : (name.endsWith('.excalidraw') ? 'excalidraw' : 'mermaid');
    try {
      const content = await file.text();
      if (!bodyEl.isConnected || sourceRevision !== revision) return;
      const data = await post('/diagrams/import', { format, content });
      if (!bodyEl.isConnected || sourceRevision !== revision) return;
      replaceSource(data.mermaid || '');
      importOut.innerHTML = (data.warnings || []).map((w) => `<p class="settings-hint">${escapeHtml(w)}</p>`).join('');
    } catch (err) {
      if (bodyEl.isConnected && sourceRevision === revision) {
        importOut.innerHTML = `<p class="team-error">Import failed: ${escapeHtml(err?.message || String(err))}</p>`;
      }
    }
  });

  bodyEl.querySelector('[data-diag-export-source]').addEventListener('click', () => {
    if (!editor.value.trim()) { showToast({ type: 'info', title: 'Enter a diagram first' }); return; }
    download('diagram.mmd', new Blob([editor.value], { type: 'text/plain;charset=utf-8' }));
    savedSource = editor.value;
    syncSource();
  });

  const currentSvg = () => preview.querySelector('svg');
  bodyEl.querySelector('[data-diag-export-svg]').addEventListener('click', () => {
    const lastSvg = currentSvg();
    if (!lastSvg) { showToast({ type: 'info', title: 'Diagram not rendered yet' }); return; }
    const text = new XMLSerializer().serializeToString(lastSvg);
    download('diagram.svg', new Blob([text], { type: 'image/svg+xml' }));
  });

  bodyEl.querySelector('[data-diag-export-png]').addEventListener('click', () => {
    const lastSvg = currentSvg();
    if (!lastSvg) { showToast({ type: 'info', title: 'Diagram not rendered yet' }); return; }
    const text = new XMLSerializer().serializeToString(lastSvg);
    const url = URL.createObjectURL(new Blob([text], { type: 'image/svg+xml;charset=utf-8' }));
    const img = new Image();
    img.onload = () => {
      // Explicit dimensions: rasterised SVGs often report no natural size,
      // and the old code silently produced a 0x0 (or default) canvas.
      // Prefer the decoded image size, then the SVG viewBox, then the
      // width/height attributes, then a sane default.
      const vb = (lastSvg.getAttribute('viewBox') || '').split(/[\s,]+/).map(Number);
      const vbW = vb.length === 4 && Number.isFinite(vb[2]) && vb[2] > 0 ? vb[2] : 0;
      const vbH = vb.length === 4 && Number.isFinite(vb[3]) && vb[3] > 0 ? vb[3] : 0;
      const attrW = Number.parseFloat(lastSvg.getAttribute('width') || '');
      const attrH = Number.parseFloat(lastSvg.getAttribute('height') || '');
      const w = Math.max(1, Math.round(img.naturalWidth || vbW || (Number.isFinite(attrW) && attrW > 0 ? attrW : 0) || 800));
      const h = Math.max(1, Math.round(img.naturalHeight || vbH || (Number.isFinite(attrH) && attrH > 0 ? attrH : 0) || 600));
      const canvas = document.createElement('canvas');
      canvas.width = w;
      canvas.height = h;
      const ctx = canvas.getContext('2d');
      if (!ctx) {
        URL.revokeObjectURL(url);
        showToast({ type: 'error', title: 'PNG export failed: canvas unavailable' });
        return;
      }
      // Opaque background: Mermaid SVGs are transparent, and a transparent
      // PNG renders as a black box on dark backgrounds.
      ctx.fillStyle = '#ffffff';
      ctx.fillRect(0, 0, w, h);
      ctx.drawImage(img, 0, 0, w, h);
      URL.revokeObjectURL(url);
      canvas.toBlob((blob) => {
        if (blob) { download('diagram.png', blob); }
        else { showToast({ type: 'error', title: 'PNG export failed: could not encode image' }); }
      }, 'image/png');
    };
    img.onerror = () => { URL.revokeObjectURL(url); showToast({ type: 'error', title: 'PNG export failed: could not load diagram image' }); };
    img.src = url;
  });

  await Promise.all([renderCatalogue(), refreshBrands().catch(() => {
    if (bodyEl.isConnected) showToast({ type: 'error', title: 'Could not load brands' });
  })]);
}
