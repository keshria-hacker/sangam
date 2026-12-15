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
import { apiGet, apiPost, apiPut } from '../../shared/http.js';
import { showToast } from '../../shared/toast.js';
import { escapeHtml, setWorkspaceDraftStatus } from '../../shared/utils.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { renderMermaidSvg, mermaidDiagramText } from '../../shared/markdown.js';

// P25-UI18: validation marks and focuses the blamed field (the
// toast/status words stay); typing or picking clears it.
function markInvalid(field) {
  if (!field) return;
  field.setAttribute('aria-invalid', 'true');
  const clear = () => field.removeAttribute('aria-invalid');
  field.addEventListener('input', clear, { once: true });
  field.addEventListener('change', clear, { once: true });
  field.focus();
}
import {
  DIAGRAM_TWEAKS_MANIFEST,
  applyTweaksToElement,
  mermaidFlowchartOverrides,
  mountTweaksPanel,
  setLiveTweaks,
} from '../../shared/tweaks.js';

console.log('[Module] create/diagrams.js loaded');

let catalogue = [];
let renderSeq = 0;
let irTypes = [];
// P3-46: live diagram tweak values (manifest defaults when null). The
// Tweaks panel owns them; renderPreview reads them on every render, so
// a tweak survives source edits, and the panel's Save persists them.
let diagramTweaks = null;
// Last successful IR import: {diagram, nodes, source}. Standalone
// export reuses it when the editor still holds the imported source;
// otherwise the editor source is imported first.
let lastImport = null;
// A failed-verification import blocks the preview until the source
// changes: {source, findings}. A bad import never silently renders.
let blockedImport = null;
const previewIds = new WeakMap();

async function loadIrTypes() {
  if (irTypes.length) return irTypes;
  const data = await (await apiGet('/diagrams/types')).json();
  irTypes = (data && data.types) || [];
  return irTypes;
}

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
  // A failed-verification import blocks the preview for exactly this
  // source: the findings are the render, until the user edits it.
  if (blockedImport && blockedImport.source === code) {
    preview.innerHTML = `<div class="team-error"><p>Import failed verification — not rendered:</p><ul>${
      blockedImport.findings.map((f) => `<li>${escapeHtml(f.code)}: ${escapeHtml(f.message)} — ${escapeHtml(f.supportedFixes || '')}</li>`).join('')
    }</ul></div>`;
    return;
  }
  // The text view is derived from the source, not the render, so it is
  // updated before the Mermaid check: it stays available when the CDN is
  // missing and when the source fails to render.
  const textEl = root.querySelector('[data-diag-text]');
  if (textEl) textEl.innerHTML = mermaidDiagramText(code);
  // OPT-8: renderMermaidSvg loads Mermaid on first use, so there is no
  // "not loaded yet" state anymore — the text view above stays available
  // while the lib loads, and a failed load lands in the catch below.
  // P3-46: re-render with the live tweak values — node spacing / edge
  // curvature ride the Mermaid flowchart config; label size / accent
  // ride CSS custom properties on the preview element (applied by the
  // panel's onApply and surviving innerHTML swaps, since they live on
  // the container, not its children).
  try {
    const svg = await renderMermaidSvg(code, { flowchart: mermaidFlowchartOverrides(diagramTweaks || {}) });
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
      <div class="diag-canvas">
        <div class="diag-controls">
          <p class="diag-start-label">Make a diagram yourself — no AI needed. Pick a type, add boxes and arrows below, or edit the text. The preview updates as you type.</p>
          <div class="diagrams-picker" data-diag-picker><p class="settings-hint">Loading catalogue…</p></div>
          <div class="diagrams-type-row">
            <label>Diagram type
              <select class="provider-key-input" data-diag-type-chooser aria-label="Diagram type">
                <option value="">Choose a type…</option>
              </select>
            </label>
            <span class="settings-hint" data-diag-type-use></span>
          </div>
          <div class="diagrams-editor-row">
            <textarea class="provider-key-input diag-source-textarea" data-diag-editor rows="10" placeholder="Pick a diagram type to load its template…" aria-label="Diagram source"></textarea>
          </div>
          <div class="diagrams-builder" aria-label="Add boxes and arrows">
            <div class="diagrams-editor-actions">
              <input type="text" class="provider-key-input" data-diag-box placeholder="New box, e.g. Pay online" aria-label="New box name">
              <button class="btn-secondary btn-sm" type="button" data-diag-add-box>Add box</button>
            </div>
            <div class="diagrams-editor-actions">
              <input type="text" class="provider-key-input" data-diag-from placeholder="From box" aria-label="Arrow from box">
              <input type="text" class="provider-key-input" data-diag-to placeholder="To box" aria-label="Arrow to box">
              <button class="btn-secondary btn-sm" type="button" data-diag-add-arrow>Add arrow</button>
            </div>
            <p class="settings-hint">Boxes and arrows are added to the diagram text for you — you never have to learn the text format.</p>
          </div>
          <div class="diagrams-editor-actions">
            <button class="btn-secondary btn-sm" type="button" data-diag-lint>Check diagram</button>
            <span class="settings-hint">Checks labels and layout rules (lint).</span>
          </div>
          <div data-diag-lint-out role="status"></div>
          <div data-diag-import-out role="status"></div>
          <details class="diag-group">
            <summary>Import a diagram</summary>
            <div class="diagrams-editor-actions">
              <select class="provider-key-input" data-diag-import-format aria-label="Import format">
                <option value="mermaid">Mermaid</option>
                <option value="plantuml">PlantUML</option>
                <option value="drawio">draw.io</option>
                <option value="excalidraw">Excalidraw</option>
              </select>
              <button class="btn-secondary btn-sm" type="button" data-diag-import-paste>Import pasted source</button>
              <button class="btn-secondary btn-sm" type="button" data-diag-open-import>Import file</button>
              <input type="file" data-diag-import hidden accept=".mmd,.mermaid,.drawio,.xml,.excalidraw,.json,.puml,.plantuml,.txt">
            </div>
            <p class="settings-hint">An import is checked (grid, overlap, clipping, contrast) before it renders, and unparseable lines are reported with line numbers instead of dropped.</p>
          </details>
          <details class="diag-group">
            <summary>Brand style</summary>
            <div class="diagrams-editor-actions">
              <select class="provider-key-input" data-diag-brand aria-label="Brand"><option value="">Default style</option></select>
              <button class="btn-secondary btn-sm" type="button" data-diag-apply-brand>Apply brand</button>
            </div>
            <div class="diagrams-brand-row">
              <input type="text" class="provider-key-input" data-diag-brand-name placeholder="Brand name" aria-label="Brand name">
              <input type="text" class="provider-key-input" data-diag-brand-accent placeholder="#3A7BD5" aria-label="Brand accent color">
              <button class="btn-secondary btn-sm" type="button" data-diag-brand-create>Create your brand</button>
            </div>
            <p class="settings-hint">Style guide: one accent color for the one or two things that matter, 1px hairlines, no shadows, coordinates on a 4px grid.</p>
          </details>
        </div>
        <div class="diag-stage">
          <div class="diagrams-preview-row">
            <div class="diagrams-preview" data-diag-preview><p class="settings-hint">Live preview appears here.</p></div>
            <div data-diag-tweaks></div>
          </div>
          <div class="diagrams-editor-actions">
            <input type="text" class="provider-key-input" data-diag-name
              placeholder="Diagram name, e.g. Checkout flow" aria-label="Diagram name" maxlength="200">
          </div>
          <div class="diagrams-editor-actions">
            <input type="search" class="provider-key-input" data-diag-saved-search
              placeholder="Search saved diagrams by name or words inside…"
              aria-label="Search saved diagrams" maxlength="150">
          </div>
          <div class="diagrams-editor-actions">
            <select class="provider-key-input" data-diag-saved aria-label="Saved diagrams">
              <option value="">Open a saved diagram…</option>
            </select>
            <button class="btn-secondary btn-sm" type="button" data-diag-open>Open</button>
            <button class="btn-secondary btn-sm" type="button" data-diag-copy>Copy</button>
            <button class="btn-secondary btn-sm" type="button" data-diag-saved-more hidden>Load more</button>
          </div>
          <p class="settings-hint" data-diag-saved-status role="status"></p>
          <div class="diagrams-editor-actions">
            <button class="btn-primary btn-sm" type="button" data-diag-save>Save diagram</button>
            <button class="btn-secondary btn-sm" type="button" data-diag-save-as-new>Save as new</button>
            <button class="btn-secondary btn-sm" type="button" data-diag-export-svg>Export SVG</button>
            <button class="btn-secondary btn-sm" type="button" data-diag-export-png>Export PNG</button>
            <button class="btn-secondary btn-sm" type="button" data-diag-export-source>Download source</button>
          </div>
          <details class="diag-group">
            <summary>More export options</summary>
            <div class="diagrams-editor-actions">
              <button class="btn-secondary btn-sm" type="button" data-diag-export-svg2>Export SVG (standalone)</button>
              <button class="btn-secondary btn-sm" type="button" data-diag-export-png2>Export PNG (2×)</button>
            </div>
            <p class="settings-hint">Standalone exports are rendered by Sangam itself, with style tokens resolved.</p>
          </details>
          <div data-diag-text></div>
        </div>
      </div>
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
  // P14-CAPABILITY: the saved diagram being edited, if any. Save
  // updates it (a new version); Save as new always starts a fresh
  // saved diagram. Before this, every Save created another
  // indistinguishable "My diagram" and none could be reopened here.
  let openedId = null;
  let openedTitle = '';
  let openedVersion = null;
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
  // P9-EXIST plain builder: a beginner adds boxes/arrows by name; the
  // flowchart text is written for them. Save keeps the diagram in
  // Documents (diagram artifact) so it survives and can be reopened.
  const nodeId = (label) => {
    const base = label.replace(/[^A-Za-z0-9]+/g, '_').replace(/^_+|_+$/g, '') || 'Box';
    return /^[A-Za-z_]/.test(base) ? base : `N_${base}`;
  };
  const ensureFlowchart = () => {
    if (!/^\s*(%%|flowchart|graph)/m.test(editor.value) || !/flowchart|graph/.test(editor.value)) {
      editor.value = `flowchart TD\n${editor.value}`.trimEnd();
    }
  };
  const appendLine = (line) => {
    ensureFlowchart();
    editor.value = `${editor.value.trimEnd()}\n    ${line}`;
    sourceChanged();
  };
  bodyEl.querySelector('[data-diag-add-box]').addEventListener('click', () => {
    const input = bodyEl.querySelector('[data-diag-box]');
    const label = input.value.trim().replace(/[\[\]{}()]/g, '');
    if (!label) { showToast({ type: 'info', title: 'Type a box name first' }); markInvalid(input); return; }
    appendLine(`${nodeId(label)}[${label}]`);
    input.value = '';
  });
  bodyEl.querySelector('[data-diag-add-arrow]').addEventListener('click', () => {
    const fromEl = bodyEl.querySelector('[data-diag-from]');
    const toEl = bodyEl.querySelector('[data-diag-to]');
    const from = fromEl.value.trim().replace(/[\[\]{}()]/g, '');
    const to = toEl.value.trim().replace(/[\[\]{}()]/g, '');
    if (!from || !to) {
      showToast({ type: 'info', title: 'Type both box names first' });
      markInvalid(from ? toEl : fromEl);
      return;
    }
    appendLine(`${nodeId(from)}[${from}] --> ${nodeId(to)}[${to}]`);
  });
  const nameInput = bodyEl.querySelector('[data-diag-name]');
  const savedSel = bodyEl.querySelector('[data-diag-saved]');
  const savedSearch = bodyEl.querySelector('[data-diag-saved-search]');
  const savedMore = bodyEl.querySelector('[data-diag-saved-more]');
  const savedStatus = bodyEl.querySelector('[data-diag-saved-status]');
  // P15-CAPABILITY: the picker used to list only the 50 most recent
  // diagrams. Search (name + words inside, server-side) and Load
  // more (offset paging) reach older ones; empty/no-match/error
  // states say so plainly instead of looking like "none saved".
  let savedOffset = 0;
  let savedRequest = 0;
  let savedSearchTimer = null;

  async function refreshSaved(append = false) {
    const request = ++savedRequest;
    const needle = savedSearch.value.trim();
    if (!append) savedOffset = 0;
    const params = new URLSearchParams({
      type: 'diagram', limit: '50', offset: String(savedOffset),
    });
    if (needle) {
      params.set('q', needle);
      params.set('search_content', 'true');
    }
    try {
      const data = await (await apiGet(`/artifacts?${params}`)).json();
      if (!bodyEl.isConnected || request !== savedRequest) return;
      const previous = savedSel.value;
      const items = data.artifacts || [];
      const options = items.map((a) =>
        `<option value="${escapeHtml(a.id)}">${escapeHtml(a.title)}</option>`).join('');
      if (append) savedSel.insertAdjacentHTML('beforeend', options);
      else {
        savedSel.innerHTML = '<option value="">Open a saved diagram…</option>' + options;
      }
      if ([...savedSel.options].some((o) => o.value === previous)) {
        savedSel.value = previous;
      }
      savedOffset += items.length;
      const total = data.pagination?.total ?? savedOffset;
      savedMore.hidden = !data.pagination?.has_more;
      savedStatus.textContent = !total
        ? (needle ? 'No saved diagrams match that search.'
          : 'No saved diagrams yet — Save diagram keeps one here.')
        : `Showing ${savedOffset} of ${total} saved diagram${total === 1 ? '' : 's'}${needle ? ' matching' : ''}.`;
    } catch {
      if (!bodyEl.isConnected || request !== savedRequest) return;
      savedStatus.textContent = 'Could not load saved diagrams. Making diagrams still works.';
    }
  }
  savedSearch.addEventListener('input', () => {
    clearTimeout(savedSearchTimer);
    savedSearchTimer = setTimeout(() => { void refreshSaved(); }, 250);
  });
  savedMore.addEventListener('click', () => { void refreshSaved(true); });

  async function saveDiagram(asNew, btn) {
    if (!editor.value.trim()) { showToast({ type: 'info', title: 'Make a diagram first' }); markInvalid(editor); return; }
    let name = nameInput.value.trim() || openedTitle || 'Untitled diagram';
    if (asNew && openedId && name === openedTitle) name = `${name} copy`;
    btn.disabled = true;
    try {
      if (!asNew && openedId) {
        const data = await (await apiPut(`/artifacts/${encodeURIComponent(openedId)}`, {
          title: name, content: editor.value,
          ...(openedVersion ? { expected_version: openedVersion } : {}),
        })).json();
        openedVersion = data.version || openedVersion;
      } else {
        const data = await post('/artifacts',
          { title: name, type: 'diagram', content: editor.value });
        openedId = data.id;
        openedVersion = data.version || 1;
      }
      openedTitle = name;
      nameInput.value = name;
      savedSource = editor.value; syncSource();
      showToast({ type: 'success',
        title: asNew ? 'Saved as a new diagram' : 'Diagram saved',
        message: 'Find it under "Open a saved diagram" here, and in Create → Documents.' });
      savedSearch.value = '';
      await refreshSaved();
      if (openedId) savedSel.value = openedId;
    } catch (err) {
      showToast({ type: 'error', title: 'Could not save diagram', message: err?.message || String(err) });
    } finally { btn.disabled = false; }
  }
  bodyEl.querySelector('[data-diag-save]').addEventListener('click',
    (e) => { void saveDiagram(false, e.currentTarget); });
  bodyEl.querySelector('[data-diag-save-as-new]').addEventListener('click',
    (e) => { void saveDiagram(true, e.currentTarget); });

  bodyEl.querySelector('[data-diag-open]').addEventListener('click', async (e) => {
    const id = savedSel.value;
    if (!id) { showToast({ type: 'info', title: 'Pick a saved diagram first' }); markInvalid(savedSel); return; }
    if (!(await confirmReplace())) return;
    const btn = e.currentTarget;
    btn.disabled = true;
    try {
      const data = await (await apiGet(`/artifacts/${encodeURIComponent(id)}`)).json();
      if (!bodyEl.isConnected) return;
      replaceSource(data.content || '');
      openedId = data.id;
      openedTitle = data.title || '';
      openedVersion = data.version || null;
      nameInput.value = openedTitle;
      savedSource = editor.value; syncSource();
      showToast({ type: 'success', title: `Opened "${openedTitle}"` });
    } catch (err) {
      showToast({ type: 'error', title: 'Could not open diagram', message: err?.message || String(err) });
    } finally { btn.disabled = false; }
  });

  bodyEl.querySelector('[data-diag-copy]').addEventListener('click', async (e) => {
    const id = savedSel.value;
    if (!id) { showToast({ type: 'info', title: 'Pick a saved diagram first' }); markInvalid(savedSel); return; }
    const btn = e.currentTarget;
    btn.disabled = true;
    try {
      // Copy the saved diagram as-is; the editor is untouched.
      const copy = await post(`/artifacts/${encodeURIComponent(id)}/duplicate`, {});
      showToast({ type: 'success', title: `Copied as "${copy.title}"`,
        message: 'Open the copy to edit it. Nothing here changed.' });
      savedSearch.value = '';
      await refreshSaved();
      savedSel.value = copy.id;
    } catch (err) {
      showToast({ type: 'error', title: 'Could not copy diagram', message: err?.message || String(err) });
    } finally { btn.disabled = false; }
  });

  function replaceSource(value, keepOpened = false) {
    if (!keepOpened) {
      openedId = null;
      openedTitle = '';
      openedVersion = null;
    }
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
        `<button class="btn-secondary btn-sm" type="button" data-diag-type="${escapeHtml(c.id)}" title="${escapeHtml(c.use)}">${escapeHtml(c.name)}</button>`).join('');
      picker.querySelectorAll('[data-diag-type]').forEach((btn) => {
        btn.addEventListener('click', async () => {
          const entry = cats.find((c) => c.id === btn.dataset.diagType);
          if (entry && await confirmReplace()) replaceSource(entry.template);
        });
      });
      // D-P4-A3 (F-P2-18): the editor starts with a starter diagram
      // instead of an empty box — the Flowchart template, which is also
      // what the Flowchart picker chip loads. It is the saved baseline,
      // so picking another type replaces it without a "replace unsaved
      // source" prompt, and it does not flag the tab as having a draft.
      if (!editor.value) {
        const starter = cats.find((c) => c.id === 'flowchart');
        if (starter) {
          editor.value = starter.template;
          savedSource = editor.value;
          sourceChanged();
        }
      }
    } catch {
      picker.innerHTML = '<p class="team-error">Catalogue unavailable.</p>';
    }
  }

  // P3-10: the type chooser lists only the types diagram_ir can render
  // (GET /diagrams/types); picking one loads the matching template.
  async function renderIrTypes() {
    const sel = bodyEl.querySelector('[data-diag-type-chooser]');
    const useEl = bodyEl.querySelector('[data-diag-type-use]');
    try {
      const types = await loadIrTypes();
      if (!bodyEl.isConnected) return;
      sel.innerHTML = '<option value="">Choose a type…</option>' + types.map((t) =>
        `<option value="${escapeHtml(t.id)}" title="${escapeHtml(t.use)}">${escapeHtml(t.name)}</option>`).join('');
      sel.addEventListener('change', async () => {
        const entry = types.find((t) => t.id === sel.value);
        useEl.textContent = entry ? entry.use : '';
        if (!entry) return;
        const cats = await loadCatalogue();
        const template = cats.find((c) => c.id === entry.template_id);
        if (template && await confirmReplace()) replaceSource(template.template);
      });
    } catch {
      sel.innerHTML = '<option value="">Type chooser unavailable</option>';
    }
  }

  // P3-10: import pasted/file source into the IR model. Returns the
  // parsed result, or null after showing the line-numbered errors.
  // Success notes are NOT written here: the caller replaces the
  // editor source first (which clears the status area) and then
  // renders them via renderImportNotes.
  async function importIr(format, content) {
    const data = await post('/diagrams/import-ir', { format, content });
    if (data.errors && data.errors.length) {
      importOut.innerHTML = `<div class="team-error"><p>Import failed — nothing was imported:</p><ul>${
        data.errors.map((e) => `<li>${e.line != null ? `line ${e.line}: ` : ''}${escapeHtml(e.message)}</li>`).join('')
      }</ul></div>`;
      return null;
    }
    return data;
  }

  function renderImportNotes(data) {
    const notes = [];
    if (data.warnings && data.warnings.length) {
      notes.push(...data.warnings.map((w) => `<p class="settings-hint">${escapeHtml(w)}</p>`));
    }
    if (data.verification && !data.verification.valid) {
      notes.push(`<p class="team-error">Import failed verification — not rendered:</p><ul>${
        data.verification.findings.map((f) => `<li>${escapeHtml(f.code)}: ${escapeHtml(f.message)}</li>`).join('')
      }</ul>`);
    } else if (data.diagram) {
      notes.push('<p class="settings-hint">Import passed verification (4px grid, overlap, clipping, contrast).</p>');
    }
    importOut.innerHTML = notes.join('');
  }

  async function applyImportResult(data) {
    if (!data || !data.diagram) return;
    lastImport = { diagram: data.diagram, nodes: data.nodes, source: data.mermaid || '' };
    if (data.verification && !data.verification.valid) {
      // Block the preview for exactly this source until it changes.
      blockedImport = { source: data.mermaid || '', findings: data.verification.findings };
    } else {
      blockedImport = null;
    }
    replaceSource(data.mermaid || '');
    if (blockedImport) blockedImport.source = editor.value;
    if (lastImport) lastImport.source = editor.value;
    renderImportNotes(data);
  }

  // P3-10: the IR for the current editor source, for standalone export.
  // Reuses the last import when the source is unchanged; otherwise the
  // editor source is imported first (Mermaid flowchart/sequence only).
  async function currentIr() {
    if (lastImport && lastImport.source === editor.value) return lastImport;
    if (!editor.value.trim()) throw new Error('Enter a diagram first');
    const data = await importIr('mermaid', editor.value);
    if (!data || !data.diagram) {
      throw new Error('Could not import this diagram — see the import errors above.');
    }
    if (data.verification && !data.verification.valid) {
      throw new Error('Diagram failed verification — fix the reported issues first.');
    }
    lastImport = { diagram: data.diagram, nodes: data.nodes, source: editor.value };
    return lastImport;
  }

  async function exportStandalone(kind) {
    try {
      const ir = await currentIr();
      const res = await apiPost(kind === 'png' ? '/diagrams/export-png' : '/diagrams/export-svg',
        { diagram: ir.diagram, nodes: ir.nodes });
      const blob = await res.blob();
      download(kind === 'png' ? 'diagram.png' : 'diagram.svg', blob);
    } catch (err) {
      showToast({ type: 'error', title: `Standalone ${kind.toUpperCase()} export failed`, message: err?.message || String(err) });
    }
  }

  brandCreate.addEventListener('click', async () => {
    const submitted = readBrand();
    const name = brandName.value.trim();
    const accent = brandAccent.value.trim() || '#3A7BD5';
    if (!name) { showToast({ type: 'info', title: 'Name your brand first' }); markInvalid(brandName); return; }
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
    if (!brandId) { showToast({ type: 'info', title: 'Pick a brand first' }); markInvalid(bodyEl.querySelector('[data-diag-brand]')); return; }
    const revision = ++sourceRevision;
    try {
      const data = await post('/diagrams/brands/apply', { template: editor.value, brand_id: brandId });
      if (!bodyEl.isConnected || revision !== sourceRevision) return;
      replaceSource(data.mermaid || editor.value, true);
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
  // P3-10: paste import goes through /diagrams/import-ir (IR model +
  // verification), not the old text passthrough.
  bodyEl.querySelector('[data-diag-import-paste]').addEventListener('click', async () => {
    const format = bodyEl.querySelector('[data-diag-import-format]').value;
    if (!editor.value.trim()) { showToast({ type: 'info', title: 'Paste a diagram first' }); markInvalid(editor); return; }
    if (!(await confirmReplace())) return;
    try {
      const data = await importIr(format, editor.value);
      await applyImportResult(data);
    } catch (err) {
      importOut.innerHTML = `<p class="team-error">Import failed: ${escapeHtml(err?.message || String(err))}</p>`;
    }
  });
  importInput.addEventListener('change', async (e) => {
    const file = e.target.files && e.target.files[0];
    e.target.value = '';
    if (!file || !(await confirmReplace())) return;
    const revision = ++sourceRevision;
    const name = file.name.toLowerCase();
    // P3-10: every file format goes through /diagrams/import-ir. A
    // .txt file is PlantUML when it starts with @startuml, else Mermaid.
    let format = 'mermaid';
    let content = '';
    try {
      content = await file.text();
      if (name.endsWith('.drawio') || name.endsWith('.xml')) format = 'drawio';
      else if (name.endsWith('.excalidraw')) format = 'excalidraw';
      else if (name.endsWith('.puml') || name.endsWith('.plantuml')
        || content.trimStart().startsWith('@startuml')) format = 'plantuml';
      if (!bodyEl.isConnected || sourceRevision !== revision) return;
      const data = await importIr(format, content);
      if (!bodyEl.isConnected || sourceRevision !== revision) return;
      await applyImportResult(data);
    } catch (err) {
      if (bodyEl.isConnected && sourceRevision === revision) {
        importOut.innerHTML = `<p class="team-error">Import failed: ${escapeHtml(err?.message || String(err))}</p>`;
      }
    }
  });

  bodyEl.querySelector('[data-diag-export-source]').addEventListener('click', () => {
    if (!editor.value.trim()) { showToast({ type: 'info', title: 'Enter a diagram first' }); markInvalid(editor); return; }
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

  // P3-10: standalone exports from the backend (IR model, tokens
  // resolved, PNG at 2x) — separate from the client-side Mermaid
  // render exports above.
  bodyEl.querySelector('[data-diag-export-svg2]').addEventListener('click', () => void exportStandalone('svg'));
  bodyEl.querySelector('[data-diag-export-png2]').addEventListener('click', () => void exportStandalone('png'));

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

  // P3-46: manifest-driven Tweaks panel beside the Mermaid preview.
  // Live-apply only re-renders when there is source to render (an empty
  // editor keeps its placeholder); the CSS-var tweaks are applied to
  // the preview container either way, so they are in place for the
  // first render. A failed panel mount never blocks the preview.
  const tweaksSlot = bodyEl.querySelector('[data-diag-tweaks]');
  if (tweaksSlot) {
    mountTweaksPanel(tweaksSlot, {
      surfaceId: 'diagram',
      onApply: (values) => {
        diagramTweaks = values;
        setLiveTweaks(preview, 'diagram', values);
        applyTweaksToElement(preview, DIAGRAM_TWEAKS_MANIFEST, values);
        if (editor.value.trim()) void renderPreview(bodyEl);
      },
    }).catch(() => { /* Tweaks panel unavailable; preview works without it. */ });
  }

  await Promise.all([renderCatalogue(), renderIrTypes(), refreshSaved(), refreshBrands().catch(() => {
    if (bodyEl.isConnected) showToast({ type: 'error', title: 'Could not load brands' });
  })]);
}
