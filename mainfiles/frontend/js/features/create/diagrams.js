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
import { escapeHtml, setWorkspaceDraftStatus, syncRovingTabStops } from '../../shared/utils.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { renderMermaidSvg } from '../../shared/markdown.js';
import {
  forgetFormDraft, retryFormDraft, syncFormDraft, wireFormDraft,
} from '../../shared/inline_editor_back.js';
import { mermaidDiagramText } from '../../shared/mermaid_text.js';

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
// P35-UI28: which source the visible SVG actually shows, so an
// export never ships a stale preview as the current diagram.
const previewSources = new WeakMap();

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
  previewSources.delete(root);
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
    // FIX40-C: the region label + text view carry the meaning; the
    // raw SVG would otherwise be traversed as unlabelled shapes.
    preview.querySelector('svg')?.setAttribute('aria-hidden', 'true');
    previewSources.set(root, code);
  } catch (err) {
    if (!root.isConnected || previewIds.get(root) !== seq || editor.value !== code) return;
    // RZ-D: never leak the renderer's raw parse error (token names
    // like 'SQE') to a beginner; the text view above still reads.
    preview.innerHTML = '<p class="team-error">This diagram could not be drawn yet. Check the diagram text — a missing bracket or arrow is the usual cause. Your text is kept, and the reading view above still works.</p>';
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
      <h3 class="sr-only">Make a diagram</h3>
      <div class="diag-canvas">
        <div class="diag-controls">
          <p class="diag-start-label">Make a diagram yourself — no AI needed. Pick a type, add boxes and arrows below, or edit the text. The preview updates as you type.</p>
          <div class="diagrams-picker" data-diag-picker role="group" aria-label="Diagram types"><p class="settings-hint" role="status">Loading diagram types…</p></div>
          <div class="diagrams-type-row">
            <label>Diagram type
              <select class="provider-key-input" data-diag-type-chooser aria-label="Diagram type">
                <option value="">Choose a type…</option>
              </select>
            </label>
            <span class="settings-hint" data-diag-type-use></span>
          </div>
          <div class="diagrams-editor-row">
            <textarea class="provider-key-input diag-source-textarea" data-diag-editor rows="10" spellcheck="false" autocapitalize="off" placeholder="Pick a diagram type to load its template…" aria-label="Diagram source"></textarea>
          </div>
          <div class="diagrams-builder" role="group" aria-label="Add boxes and arrows">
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
            <span class="settings-hint">Checks labels and layout, and tells you what to fix.</span>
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
            <p class="settings-hint">Sangam checks an imported diagram before drawing it. Lines it cannot read are listed with their line numbers, never dropped quietly.</p>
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
            <div class="diagrams-preview" data-diag-preview tabindex="0" role="region" aria-label="Diagram preview. The words beside it list every box and arrow."><p class="settings-hint">Live preview appears here.</p></div>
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
            <select class="provider-key-input" data-diag-saved aria-label="Open a saved diagram">
              <option value="">Open a saved diagram…</option>
            </select>
            <button class="btn-secondary btn-sm" type="button" data-diag-open aria-label="Open diagram: the saved diagram you picked">Open diagram</button>
            <button class="btn-secondary btn-sm" type="button" data-diag-copy aria-label="Copy diagram: the saved diagram you picked">Copy diagram</button>
            <button class="btn-secondary btn-sm" type="button" data-diag-saved-more hidden>Load more</button>
            <button class="btn-secondary btn-sm" type="button" data-diag-saved-retry hidden>Try loading saved diagrams again</button>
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
            <p class="settings-hint">Standalone files carry their own colours and fonts, so they look the same anywhere.</p>
          </details>
          <div data-diag-text></div>
        </div>
      </div>
    </div>`;

  const picker = bodyEl.querySelector('[data-diag-picker]');
  const editor = bodyEl.querySelector('[data-diag-editor]');
  // FIX27-C: the type chips and the type select are two doors to the
  // same choice; they disagreed (neither showed the current type,
  // and the 26 chips were 26 Tab stops). One truth marks both.
  let currentChipId = '';
  const markCurrentType = (chipId, selectValue) => {
    currentChipId = chipId || '';
    picker.querySelectorAll('[data-diag-type]').forEach((b) =>
      b.setAttribute('aria-pressed', String(b.dataset.diagType === currentChipId)));
    const sel = bodyEl.querySelector('[data-diag-type-chooser]');
    if (sel && selectValue !== undefined
        && [...sel.options].some((o) => o.value === selectValue)) {
      sel.value = selectValue;
    }
  };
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
  let pendingSaveKey = null; // P49-PERF: create intent, cleared on success
  let pendingCopyKey = null; // P50-PERF: artifact-duplicate intent {id, key}
  let pendingBrandKey = null; // P50-AUTO: diagram-brand intent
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
  // RAE-D: builder/import words are kept across reload now;
  // they also mark the tab dirty so close asks first.
  const builderWords = () => ['[data-diag-box]', '[data-diag-from]',
    '[data-diag-to]'].some((sel) =>
    bodyEl.querySelector(sel).value.trim() !== '')
    || bodyEl.querySelector('[data-diag-import-format]').value
      !== 'mermaid';
  const syncBuilder = () => setWorkspaceDraftStatus(bodyEl,
    builderWords(), { warnOnUnload: false });
  const syncSource = () => setWorkspaceDraftStatus(editor,
    savedSource !== editor.value, { warnOnUnload: false });
  // P35-UI28: one file operation at a time — Save, Save as new,
  // Open, Copy, import and standalone export each guarded only
  // themselves, so they could race and re-point the editor at a
  // diagram the user was no longer looking at.
  let opBusy = false;
  const OP_BUTTONS = '[data-diag-save],[data-diag-save-as-new],'
    + '[data-diag-open],[data-diag-copy],[data-diag-import-paste],'
    + '[data-diag-open-import],[data-diag-export-svg2],'
    + '[data-diag-export-png2],[data-diag-apply-brand]';
  function setOpBusy(busy) {
    opBusy = busy;
    bodyEl.querySelectorAll(OP_BUTTONS).forEach((btn) => { btn.disabled = busy; });
    if (!busy) syncSavedPick();
  }
  brandForm.addEventListener('input', syncBrand);
  bodyEl.querySelector('.diagrams-builder')
    .addEventListener('input', syncBuilder);
  bodyEl.querySelector('[data-diag-import-format]')
    .addEventListener('change', syncBuilder);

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
  // RZ-D: a beginner's box name may hold quotes or angle brackets
  // (Pay "now" <urgent>). Unquoted, that broke the whole preview.
  // Mermaid quoted labels carry them safely; a quote itself rides
  // as the #quot; entity Mermaid decodes back for display.
  const quotedLabel = (label) => `"${label.replaceAll('"', '#quot;')}"`;
  const nodeRef = (label) => `${nodeId(label)}[${quotedLabel(label)}]`;
  // Two different names can fold to one id (Pay now! / Pay now?):
  // the second box silently merged into the first. Give it its
  // own id instead, unless the exact box is already there.
  const uniqueNodeRef = (label) => {
    const id = nodeId(label);
    const taken = new Set([...editor.value.matchAll(/^\s*([A-Za-z_][A-Za-z0-9_]*)\s*[\[{(]/gm)].map((m) => m[1]));
    if (!taken.has(id) || editor.value.includes(nodeRef(label))
        || editor.value.includes(`${id}[${label}]`)) return nodeRef(label);
    let n = 2;
    while (taken.has(`${id}_${n}`)) n += 1;
    return `${id}_${n}[${quotedLabel(label)}]`;
  };
  const ensureFlowchart = () => {
    if (!/^\s*(%%|flowchart|graph)/m.test(editor.value) || !/flowchart|graph/.test(editor.value)) {
      editor.value = `flowchart TD\n${editor.value}`.trimEnd();
    }
  };
  const appendLine = (line) => {
    ensureFlowchart();
    editor.value = `${editor.value.trimEnd()}\n    ${line}`;
    syncFormDraft(bodyEl);
    sourceChanged();
  };
  bodyEl.querySelector('[data-diag-add-box]').addEventListener('click', () => {
    const input = bodyEl.querySelector('[data-diag-box]');
    const label = input.value.trim().replace(/[\[\]{}()]/g, '');
    if (!label) { showToast({ type: 'info', title: 'Type a box name first' }); markInvalid(input); return; }
    const line = uniqueNodeRef(label);
    if (editor.value.split('\n').some((l) => l.trim() === line || l.trim() === `${nodeId(label)}[${label}]`)) {
      showToast({ type: 'info', title: 'That box is already in the diagram' });
      markInvalid(input);
      return;
    }
    appendLine(line);
    input.value = '';
    // RAE-D: appendLine synced before the clear, so the kept
    // draft resurrected the already-added box name on reload.
    syncFormDraft(bodyEl);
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
    const line = `${uniqueNodeRef(from)} --> ${uniqueNodeRef(to)}`;
    if (editor.value.split('\n').some((l) => l.trim() === line)) {
      showToast({ type: 'info', title: 'That arrow is already in the diagram' });
      markInvalid(toEl);
      return;
    }
    appendLine(line);
  });
  const nameInput = bodyEl.querySelector('[data-diag-name]');
  // RAL-D: every export downloaded as diagram.png/.svg/.mmd
  // even with a name typed beside the buttons, so two diagrams
  // landed as the same file. Carry the person's own name (own
  // letters kept, like the poster download), else "diagram".
  const diagramFileBase = () => (bodyEl
    .querySelector('[data-diag-name]')?.value || '')
    .trim().replace(/[^\p{L}\p{M}\p{N}_-]+/gu, '-')
    .replace(/^-+|-+$/g, '').slice(0, 80) || 'diagram';
  const savedSel = bodyEl.querySelector('[data-diag-saved]');
  const savedSearch = bodyEl.querySelector('[data-diag-saved-search]');
  const savedMore = bodyEl.querySelector('[data-diag-saved-more]');
  const savedStatus = bodyEl.querySelector('[data-diag-saved-status]');
  // P15-CAPABILITY: the picker used to list only the 50 most recent
  // diagrams. Search (name + words inside, server-side) and Load
  // more (offset paging) reach older ones; empty/no-match/error
  // states say so plainly instead of looking like "none saved".
  // FIX45-C: Open/Copy diagram sat enabled with nothing picked —
  // pressing one only earned a "Pick a saved diagram first" toast
  // and a red select. They now wait, disabled with the reason,
  // until a diagram is picked (Poster/Agent pickers already do).
  function syncSavedPick() {
    const picked = Boolean(savedSel.value);
    for (const btn of bodyEl.querySelectorAll('[data-diag-open],[data-diag-copy]')) {
      btn.disabled = opBusy || !picked;
      btn.title = picked ? '' : 'Pick a saved diagram first';
    }
  }
  savedSel.addEventListener('change', syncSavedPick);
  syncSavedPick();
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
      syncSavedPick();
      savedMore.hidden = !data.pagination?.has_more;
      bodyEl.querySelector('[data-diag-saved-retry]').hidden = true;
      savedStatus.textContent = !total
        ? (needle ? 'No saved diagrams match that search.'
          : 'No saved diagrams yet — Save diagram keeps one here.')
        : `Showing ${savedOffset} of ${total} saved diagram${total === 1 ? '' : 's'}${needle ? ' matching' : ''}.`;
    } catch {
      if (!bodyEl.isConnected || request !== savedRequest) return;
      savedStatus.textContent = 'Could not load saved diagrams. Making diagrams still works, and your saved diagrams are still there.';
      bodyEl.querySelector('[data-diag-saved-retry]').hidden = false;
    }
  }
  savedSearch.addEventListener('input', () => {
    clearTimeout(savedSearchTimer);
    savedSearchTimer = setTimeout(() => { void refreshSaved(); }, 250);
  });
  savedMore.addEventListener('click', () => {
    if (savedMore.disabled) return;
    savedMore.disabled = true;
    void refreshSaved(true).finally(() => { savedMore.disabled = false; });
  });
  bodyEl.querySelector('[data-diag-saved-retry]').addEventListener('click', (e) => {
    const btn = e.currentTarget;
    if (btn.disabled) return;
    btn.disabled = true;
    void refreshSaved().finally(() => {
      btn.disabled = false;
      if (btn.hidden) savedSel.focus();
      else btn.focus();
    });
  });

  async function saveDiagram(asNew) {
    if (opBusy) return;
    if (!editor.value.trim()) { showToast({ type: 'info', title: 'Make a diagram first' }); markInvalid(editor); return; }
    // Snapshot exactly what is sent: edits made while saving stay
    // unsaved instead of being marked saved by the late response.
    const snapshot = editor.value;
    const typedName = nameInput.value;
    let name = typedName.trim() || openedTitle || 'Untitled diagram';
    if (asNew && openedId && name === openedTitle) name = `${name} copy`;
    setOpBusy(true);
    try {
      if (!asNew && openedId) {
        // P51-AUTO-AGENT: one intent per diagram save.
        pendingSaveKey = pendingSaveKey || globalThis.crypto?.randomUUID?.() || `k-${Date.now()}-${Math.random().toString(36).slice(2)}`;
        const data = await (await apiPut(`/artifacts/${encodeURIComponent(openedId)}`, {
          title: name, content: snapshot,
          idempotency_key: pendingSaveKey,
          ...(openedVersion ? { expected_version: openedVersion } : {}),
        })).json();
        pendingSaveKey = null;
        openedVersion = data.version || openedVersion;
      } else {
        pendingSaveKey = pendingSaveKey || globalThis.crypto?.randomUUID?.() || `k-${Date.now()}-${Math.random().toString(36).slice(2)}`;
        const data = await post('/artifacts',
          { title: name, type: 'diagram', content: snapshot,
            idempotency_key: pendingSaveKey });
        pendingSaveKey = null;
        openedId = data.id;
        openedVersion = data.version || 1;
      }
      openedTitle = name;
      // RAP-D: a name typed while saving was not counted as
      // newer, so the toast said plain "saved" and the kept
      // draft holding that name was forgotten below.
      const newerName = nameInput.value !== typedName;
      if (nameInput.value === typedName) nameInput.value = name;
      savedSource = snapshot; syncSource();
      const newer = editor.value !== snapshot || newerName;
      if (newer) syncFormDraft(bodyEl);
      else forgetFormDraft(bodyEl);
      showToast({ type: 'success',
        title: asNew ? 'Saved as a new diagram' : 'Diagram saved',
        message: newerName && editor.value === snapshot
          ? 'Saved under the earlier name — your newer name is not saved yet. Press Save again to keep it.'
          : newer
            ? 'Saved as it was when you pressed Save — your newer changes are not saved yet.'
            : 'Find it under "Open a saved diagram" here, and in Create → Documents.' });
      savedSearch.value = '';
      await refreshSaved();
      if (openedId) savedSel.value = openedId;
    } catch (err) {
      showToast({ type: 'error', title: 'Could not save diagram', message: err?.message || String(err) });
    } finally { setOpBusy(false); }
  }
  bodyEl.querySelector('[data-diag-save]').addEventListener('click',
    () => { void saveDiagram(false); });
  bodyEl.querySelector('[data-diag-save-as-new]').addEventListener('click',
    () => { void saveDiagram(true); });

  bodyEl.querySelector('[data-diag-open]').addEventListener('click', async () => {
    if (opBusy) return;
    const id = savedSel.value;
    if (!id) { showToast({ type: 'info', title: 'Pick a saved diagram first' }); markInvalid(savedSel); return; }
    // RAS judge: snapshot before the confirm — edits made
    // while deciding were discarded by the open (poster twin).
    // RAZ-D: the name and the saved pick snapshot too — a
    // name typed or a different pick made while deciding or
    // fetching was discarded unnamed when the earlier pick
    // opened over it.
    const before = editor.value;
    const nameSnapshot = nameInput.value;
    const pickSnapshot = savedSel.value;
    // RAU-D: guard before the confirm — a double-click
    // opened two confirms (poster RAT-D twin).
    setOpBusy(true);
    if (!(await confirmReplace())) { setOpBusy(false); return; }
    if (editor.value !== before
        || nameInput.value !== nameSnapshot
        || savedSel.value !== pickSnapshot) {
      setOpBusy(false);
      showToast({ type: 'info', message: 'Your diagram changed while you were deciding, so the saved diagram was not opened. Your newer words are kept.' });
      return;
    }
    setOpBusy(true);
    try {
      const data = await (await apiGet(`/artifacts/${encodeURIComponent(id)}`)).json();
      if (!bodyEl.isConnected) return;
      if (nameInput.value !== nameSnapshot
          || savedSel.value !== pickSnapshot) {
        showToast({ type: 'info', message: 'Your diagram name or pick changed while that saved diagram was opening, so it was not opened. Your newer name and pick are kept.' });
        return;
      }
      if (editor.value !== before) {
        // RAY-D: snapshot for this confirm too — words typed
        // while deciding it were discarded unnamed (AX twin).
        const decidingSnapshot = editor.value;
        const approved = await showConfirmDialog({
          title: 'Discard the changes you just made?',
          message: 'The diagram changed while that saved diagram was opening. Opening it will permanently remove those newer changes.',
          confirmLabel: 'Discard changes',
          danger: false,
        });
        if (!approved) return;
        if (editor.value !== decidingSnapshot
            || nameInput.value !== nameSnapshot
            || savedSel.value !== pickSnapshot) {
          showToast({ type: 'info', message: 'Your diagram changed while you were deciding, so the saved diagram was not opened. Your newer words are kept.' });
          return;
        }
      }
      replaceSource(data.content || '');
      openedId = data.id;
      openedTitle = data.title || '';
      openedVersion = data.version || null;
      nameInput.value = openedTitle;
      savedSource = editor.value; syncSource();
      forgetFormDraft(bodyEl);
      showToast({ type: 'success', title: `Opened "${openedTitle}"` });
    } catch (err) {
      showToast({ type: 'error', title: 'Could not open diagram', message: err?.message || String(err) });
    } finally { setOpBusy(false); }
  });

  bodyEl.querySelector('[data-diag-copy]').addEventListener('click', async () => {
    if (opBusy) return;
    const id = savedSel.value;
    if (!id) { showToast({ type: 'info', title: 'Pick a saved diagram first' }); markInvalid(savedSel); return; }
    setOpBusy(true);
    try {
      // Copy the saved diagram as-is; the editor is untouched.
      if (pendingCopyKey?.id !== id) {
        pendingCopyKey = { id, key: globalThis.crypto?.randomUUID?.() || `k-${Date.now()}-${Math.random().toString(36).slice(2)}` };
      }
      const copy = await post(`/artifacts/${encodeURIComponent(id)}/duplicate`,
        { idempotency_key: pendingCopyKey.key });
      pendingCopyKey = null;
      showToast({ type: 'success', title: `Copied as "${copy.title}"`,
        message: 'Open the copy to edit it. Nothing here changed.' });
      // RAT-D: a search/pick made while copying wins — clearing
      // and re-pointing after the copy wiped both.
      if (savedSearch.value === '') {
        await refreshSaved();
        if (savedSel.value === id) savedSel.value = copy.id;
      }
    } catch (err) {
      showToast({ type: 'error', title: 'Could not copy diagram', message: err?.message || String(err) });
    } finally { setOpBusy(false); }
  });

  function replaceSource(value, keepOpened = false) {
    if (!keepOpened) {
      openedId = null;
      openedTitle = '';
      openedVersion = null;
    }
    editor.value = value;
    syncFormDraft(bodyEl);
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
        `<button class="btn-secondary btn-sm" type="button" data-diag-type="${escapeHtml(c.id)}" aria-pressed="${c.id === currentChipId}" title="${escapeHtml(c.use)}">${escapeHtml(c.name)}</button>`).join('');
      syncRovingTabStops(picker, '[data-diag-type]');
      picker.querySelectorAll('[data-diag-type]').forEach((btn) => {
        btn.addEventListener('click', async () => {
          const entry = cats.find((c) => c.id === btn.dataset.diagType);
          // RAS judge: edits while deciding are kept.
          // RAU-D: guard before the confirm, as Open.
          if (!entry || opBusy) return;
          const before = editor.value;
          setOpBusy(true);
          try {
            if (await confirmReplace()) {
              if (editor.value !== before) {
                showToast({ type: 'info', message: 'Your diagram changed while you were deciding, so the template was not used. Your newer words are kept.' });
                return;
              }
              replaceSource(entry.template);
              markCurrentType(entry.id, entry.id);
            }
          } finally { setOpBusy(false); }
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
          markCurrentType(starter.id, starter.id);
          sourceChanged();
        }
      }
    } catch {
      if (!bodyEl.isConnected) return;
      picker.innerHTML = `<p class="team-error">The diagram list could not be loaded. You can still type a diagram below.</p>
        <button class="btn-secondary btn-sm" type="button" data-diag-catalogue-retry>Try loading the list again</button>`;
      const retry = picker.querySelector('[data-diag-catalogue-retry]');
      retry.addEventListener('click', async () => {
        if (retry.disabled) return;
        retry.disabled = true;
        catalogue = [];
        await renderCatalogue();
        if (document.activeElement === document.body) {
          (picker.querySelector('[data-diag-type]')
            || picker.querySelector('[data-diag-catalogue-retry]'))?.focus();
        }
      });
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
      if (currentChipId) markCurrentType(currentChipId, currentChipId);
      sel.addEventListener('change', async () => {
        const entry = types.find((t) => t.id === sel.value);
        useEl.textContent = entry ? entry.use : '';
        if (!entry) return;
        // RAT-D: snapshot before loading/deciding, like the
        // catalogue chips — edits made meanwhile were discarded.
        if (opBusy) { sel.value = currentChipId; return; }
        const before = editor.value;
        setOpBusy(true); // RAU-D: guard before loading/deciding.
        try {
          const cats = await loadCatalogue();
          const template = cats.find((c) => c.id === entry.template_id);
          if (template && await confirmReplace()) {
            if (editor.value !== before) {
              sel.value = currentChipId;
              showToast({ type: 'info', message: 'Your diagram changed while you were deciding, so the template was not used. Your newer words are kept.' });
              return;
            }
            replaceSource(template.template);
            markCurrentType(template.id, entry.id);
          } else if (template) {
            sel.value = currentChipId;
          }
        } finally { setOpBusy(false); }
      });
    } catch {
      if (!bodyEl.isConnected) return;
      sel.innerHTML = '<option value="">Type chooser could not be loaded</option>'
        + '<option value="__retry">Try loading diagram types again</option>';
      sel.addEventListener('change', async () => {
        if (sel.value !== '__retry') return;
        irTypes = [];
        sel.disabled = true;
        await renderIrTypes();
        sel.disabled = false;
        sel.focus();
      }, { once: true });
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
    // RAS-D: record the submitted source — reading the editor
    // after the import returned marked newer words as the
    // imported ones, so the next export shipped this earlier
    // diagram as current.
    const source = editor.value;
    const data = await importIr('mermaid', source);
    if (!data || !data.diagram) {
      throw new Error('Could not import this diagram — see the import errors above.');
    }
    if (data.verification && !data.verification.valid) {
      throw new Error('Diagram failed verification — fix the reported issues first.');
    }
    lastImport = { diagram: data.diagram, nodes: data.nodes, source };
    return lastImport;
  }

  async function exportStandalone(kind) {
    if (opBusy) return;
    const exportedSource = editor.value;
    const exportedBase = diagramFileBase();
    const exportedName = `${exportedBase}.${kind}`;
    setOpBusy(true);
    try {
      const ir = await currentIr();
      const res = await apiPost(kind === 'png' ? '/diagrams/export-png' : '/diagrams/export-svg',
        { diagram: ir.diagram, nodes: ir.nodes });
      const blob = await res.blob();
      if (blob.size === 0) {
        throw new Error('The export came back empty, so nothing was downloaded. Try again.');
      }
      // RAV-D: a 200 HTML/JSON error page (ended sign-in
      // behind a proxy) saved under this file name.
      // RAZ-D: image/svg+xml is the genuine standalone SVG
      // — the +xml guard refused every SVG export whole;
      // and a text/plain or type-less error body saved as
      // the PNG/SVG beside it.
      if (blob.type.startsWith('text/html')
          || blob.type.startsWith('application/json')
          || blob.type.startsWith('application/problem+json')
          || blob.type.startsWith('application/problem+xml')
          || blob.type.startsWith('application/xhtml+xml')
          || blob.type.startsWith('application/xml')
          || blob.type.startsWith('text/xml')
          || blob.type.startsWith('text/plain')
          || blob.type === ''
              || blob.type.startsWith('text/json')  // RAX judge +json/+xml suffix error pages
              || /\+json(;|$)/.test(blob.type)
              || (/\+xml(;|$)/.test(blob.type)
                && !(kind === 'svg'
                  && blob.type.startsWith('image/svg+xml')))
              || (kind !== 'svg'
                && blob.type.startsWith('image/svg+xml'))) {
        throw new Error('The export came back as an error page, so nothing was downloaded. Sign in again, then retry.');
      }
      download(exportedName, blob);
      // RAO-D: a name typed while exporting was unnamed, so
      // the file silently held the earlier name.
      const staleParts = [
        editor.value !== exportedSource
          ? 'It holds the earlier diagram — you typed more while it exported.' : '',
        diagramFileBase() !== exportedBase
          ? 'It holds the earlier name — export again for the name now on screen.' : '',
      ].filter(Boolean);
      showToast({ type: 'success',
        title: `Downloaded ${exportedName}`,
        message: staleParts.join(' ') || undefined });
    } catch (err) {
      // RAQ-D: name that nothing landed, like the client
      // PNG/SVG exports beside this one.
      const reason = err?.message || String(err);
      showToast({ type: 'error', title: `Standalone ${kind.toUpperCase()} export failed`,
        message: reason.includes('nothing was downloaded')
          ? reason : `${reason} Nothing was downloaded.` });
    } finally { setOpBusy(false); }
  }

  brandCreate.addEventListener('click', async () => {
    const submitted = readBrand();
    const name = brandName.value.trim();
    const accent = brandAccent.value.trim() || '#3A7BD5';
    if (!name) { showToast({ type: 'info', title: 'Name your brand first' }); markInvalid(brandName); return; }
    brandCreate.disabled = true;
    try {
      // P50-AUTO: one intent per brand save (diagram-brand).
      pendingBrandKey = pendingBrandKey
        || globalThis.crypto?.randomUUID?.()
        || `k-${Date.now()}-${Math.random().toString(36).slice(2)}`;
      await post('/diagrams/brands',
        { name, accent, idempotency_key: pendingBrandKey });
      pendingBrandKey = null;
      if (!bodyEl.isConnected) return;
      savedBrand = submitted;
      syncBrand();
      // RAS-D: brand words typed while saving are not in the
      // saved brand; name the earlier brand instead of a
      // plain saved over them.
      showToast({ type: 'success', title: 'Brand saved',
        message: readBrand() !== submitted
          ? 'Saved the earlier brand — your newer brand words are not saved yet. Press Create your brand again to keep them.'
          : undefined });
      try { await refreshBrands(); }
      catch { showToast({ type: 'error', title: 'Could not reload brand options' }); }
    } catch (err) {
      if (bodyEl.isConnected) showToast({ type: 'error', title: 'Could not save brand', message: err?.message || String(err) });
    } finally {
      brandCreate.disabled = false;
    }
  });

  bodyEl.querySelector('[data-diag-apply-brand]').addEventListener('click', async () => {
    if (opBusy) return;
    const brandId = bodyEl.querySelector('[data-diag-brand]').value;
    // RAM judge: the brand pick stays live while applying; a
    // newer pick meanwhile must not pass as the applied one.
    const pickedBrand = brandId;
    if (!brandId) { showToast({ type: 'info', title: 'Pick a brand first' }); markInvalid(bodyEl.querySelector('[data-diag-brand]')); return; }
    const revision = ++sourceRevision;
    // RAM-D: this button sat in OP_BUTTONS but never took
    // the guard, so a double-click (or Save/Open beside it)
    // raced the apply; and typing while it ran dropped the
    // brand in silence. One operation at a time, and the
    // kept newer words are named.
    setOpBusy(true);
    try {
      const data = await post('/diagrams/brands/apply', { template: editor.value, brand_id: brandId });
      if (!bodyEl.isConnected) return;
      if (revision !== sourceRevision) {
        showToast({ type: 'info', title: 'Brand not applied',
          message: 'The diagram changed while the brand was applying, so your newer words were kept. Press Apply brand again for the current diagram.' });
        return;
      }
      replaceSource(data.mermaid || editor.value, true);
      const pickChanged = bodyEl.querySelector('[data-diag-brand]')
        .value !== pickedBrand;
      showToast({ type: 'success', title: 'Brand applied',
        message: pickChanged
          ? 'Applied the brand you picked first — your newer pick is not applied yet. Press Apply brand again for it.'
          : undefined });
    } catch (err) {
      if (bodyEl.isConnected && revision !== sourceRevision) {
        showToast({ type: 'info', title: 'Brand not applied',
          message: 'The diagram changed while the brand was applying, so your newer words were kept. Press Apply brand again for the current diagram.' });
      } else if (bodyEl.isConnected) {
        showToast({ type: 'error', title: 'Could not apply brand', message: err?.message || String(err) });
      }
    } finally { setOpBusy(false); }
  });

  bodyEl.querySelector('[data-diag-lint]').addEventListener('click', async (e) => {
    const btn = e.currentTarget;
    if (btn.disabled) return;
    btn.disabled = true;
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
    } finally { btn.disabled = false; }
  });

  const importInput = bodyEl.querySelector('[data-diag-import]');
  bodyEl.querySelector('[data-diag-open-import]').addEventListener('click', () => importInput.click());
  // P3-10: paste import goes through /diagrams/import-ir (IR model +
  // verification), not the old text passthrough.
  bodyEl.querySelector('[data-diag-import-paste]').addEventListener('click', async () => {
    if (opBusy) return;
    const format = bodyEl.querySelector('[data-diag-import-format]').value;
    if (!editor.value.trim()) { showToast({ type: 'info', title: 'Paste a diagram first' }); markInvalid(editor); return; }
    // RAX-D: snapshot before the confirm — words typed
    // while deciding were imported over unnamed (Open twin).
    const snapshot = editor.value;
    setOpBusy(true); // RAU-D: guard before the confirm, as Open.
    if (!(await confirmReplace())) { setOpBusy(false); return; }
    if (editor.value !== snapshot) {
      setOpBusy(false);
      showToast({ type: 'info', title: 'Import not applied',
        message: 'Your diagram changed while you were deciding, so it was kept and nothing was imported. Press Import again when ready.' });
      return;
    }
    setOpBusy(true);
    try {
      const data = await importIr(format, snapshot);
      if (editor.value !== snapshot) {
        showToast({ type: 'info', title: 'Import not applied',
          message: 'The diagram changed while importing, so your newer words were kept and the import was not applied.' });
        return;
      }
      await applyImportResult(data);
    } catch (err) {
      importOut.innerHTML = `<p class="team-error">Import failed: ${escapeHtml(err?.message || String(err))}</p>`;
    } finally { setOpBusy(false); }
  });
  importInput.addEventListener('change', async (e) => {
    const file = e.target.files && e.target.files[0];
    e.target.value = '';
    if (!file || opBusy) return;
    // RAX-D: snapshot before the confirm, as paste import.
    const before = editor.value;
    setOpBusy(true); // RAU-D: guard before the confirm, as Open.
    if (!(await confirmReplace())) { setOpBusy(false); return; }
    if (editor.value !== before) {
      setOpBusy(false);
      showToast({ type: 'info', title: 'Import not applied',
        message: 'Your diagram changed while you were deciding, so it was kept and the file was not imported. Pick the file again when ready.' });
      return;
    }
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
      if (!bodyEl.isConnected) return;
      if (sourceRevision !== revision) {
        // RAX-D: typing during the import returned in silence.
        showToast({ type: 'info', title: 'Import not applied',
          message: 'Your diagram changed while importing, so your newer words were kept and the file was not imported.' });
        return;
      }
      const data = await importIr(format, content);
      if (!bodyEl.isConnected) return;
      if (sourceRevision !== revision) {
        showToast({ type: 'info', title: 'Import not applied',
          message: 'Your diagram changed while importing, so your newer words were kept and the file was not imported.' });
        return;
      }
      await applyImportResult(data);
    } catch (err) {
      if (bodyEl.isConnected && sourceRevision === revision) {
        importOut.innerHTML = `<p class="team-error">Import failed: ${escapeHtml(err?.message || String(err))}</p>`;
      }
    } finally { setOpBusy(false); }
  });

  bodyEl.querySelector('[data-diag-export-source]').addEventListener('click', () => {
    if (!editor.value.trim()) { showToast({ type: 'info', title: 'Enter a diagram first' }); markInvalid(editor); return; }
    const name = `${diagramFileBase()}.mmd`;
    download(name, new Blob([editor.value], { type: 'text/plain;charset=utf-8' }));
    // Downloading is not saving: the draft state stays truthful.
    // RAU-D: name the file that landed, like the exports beside it.
    showToast({ type: 'success', title: `Downloaded ${name}`,
      message: savedSource === editor.value
        ? 'This diagram is also saved in Sangam.'
        : 'It is not saved in Sangam yet — press Save diagram to keep it here.' });
  });

  const currentSvg = () => preview.querySelector('svg');
  const previewIsCurrent = () => {
    if (previewSources.get(bodyEl) === editor.value) return true;
    showToast({ type: 'info', title: 'The preview has not caught up yet',
      message: 'Wait for the preview to show your latest diagram, then export — so the file matches your words.' });
    void renderPreview(bodyEl);
    return false;
  };
  bodyEl.querySelector('[data-diag-export-svg]').addEventListener('click', () => {
    const lastSvg = currentSvg();
    if (!lastSvg) { showToast({ type: 'info', title: 'Diagram not rendered yet' }); return; }
    if (!previewIsCurrent()) return;
    const text = new XMLSerializer().serializeToString(lastSvg);
    const name = `${diagramFileBase()}.svg`;
    download(name, new Blob([text], { type: 'image/svg+xml' }));
    // RAL-D: client SVG/PNG downloaded in silence, unlike the
    // source/standalone exports beside them.
    showToast({ type: 'success', title: `Downloaded ${name}` });
  });

  // P3-10: standalone exports from the backend (IR model, tokens
  // resolved, PNG at 2x) — separate from the client-side Mermaid
  // render exports above.
  bodyEl.querySelector('[data-diag-export-svg2]').addEventListener('click', () => void exportStandalone('svg'));
  bodyEl.querySelector('[data-diag-export-png2]').addEventListener('click', () => void exportStandalone('png'));

  // RAL-D: the client PNG renders asynchronously with no
  // guard, so a double-click downloaded it twice and words
  // typed while it rendered were silently not in the file.
  let pngExporting = false;
  bodyEl.querySelector('[data-diag-export-png]').addEventListener('click', (event) => {
    if (pngExporting) return;
    const lastSvg = currentSvg();
    if (!lastSvg) { showToast({ type: 'info', title: 'Diagram not rendered yet' }); return; }
    if (!previewIsCurrent()) return;
    pngExporting = true;
    const pngBtn = event.currentTarget;
    pngBtn.disabled = true;
    const exportedSource = editor.value;
    const exportedBase = diagramFileBase();
    const exportedName = `${exportedBase}.png`;
    const finishPng = () => { pngExporting = false; pngBtn.disabled = false; };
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
        finishPng();
        showToast({ type: 'error', title: 'PNG export failed: canvas unavailable',
          message: 'Nothing was downloaded. Try Export SVG instead.' });
        return;
      }
      // Opaque background: Mermaid SVGs are transparent, and a transparent
      // PNG renders as a black box on dark backgrounds.
      ctx.fillStyle = '#ffffff';
      ctx.fillRect(0, 0, w, h);
      ctx.drawImage(img, 0, 0, w, h);
      URL.revokeObjectURL(url);
      canvas.toBlob((blob) => {
        finishPng();
        // RAR judge: an empty canvas blob saved as a whole
        // PNG file; refuse it plainly like other downloads.
        if (blob && blob.size > 0) {
          download(exportedName, blob);
          const staleParts = [
            editor.value !== exportedSource
              ? 'It holds the earlier diagram — you typed more while it exported.' : '',
            diagramFileBase() !== exportedBase
              ? 'It holds the earlier name — export again for the name now on screen.' : '',
          ].filter(Boolean);
          showToast({ type: 'success', title: `Downloaded ${exportedName}`,
            message: staleParts.join(' ') || undefined });
        } else {
          showToast({ type: 'error', title: 'PNG export failed: could not encode image',
            message: 'Nothing was downloaded. Try again.' });
        }
      }, 'image/png');
    };
    img.onerror = () => { URL.revokeObjectURL(url); finishPng(); showToast({ type: 'error', title: 'PNG export failed: could not load diagram image', message: 'Nothing was downloaded. Try again.' }); };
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

  // RAB-D: unsaved diagram words vanished on reload, replaced
  // by the starter template with no warning (measured desktop
  // + 390px). Keep source + name on this device, account-
  // scoped like chat drafts; a saved/opened diagram forgets
  // the draft (it lives in Sangam), and template/import/open
  // sync it so reload never resurrects replaced words.
  // RAE-D: builder/brand/import words reset beside the kept
  // source on reload (box/arrow/brand/format gone, measured
  // desktop + 390px) — keep the whole form, not just source.
  wireFormDraft(bodyEl, 'diagram', {
    only: '[data-diag-editor], [data-diag-name], [data-diag-box], '
      + '[data-diag-from], [data-diag-to], [data-diag-brand-name], '
      + '[data-diag-brand-accent], [data-diag-import-format], '
      + '[data-diag-brand], [data-diag-type-chooser], '
      + '[data-diag-saved-search]',
    max: 200000,
    onRestore: () => { sourceChanged(); syncBrand(); syncBuilder(); },
  });

  await Promise.all([renderCatalogue(), renderIrTypes(), refreshSaved(), refreshBrands().catch(() => {
    if (bodyEl.isConnected) showToast({ type: 'error', title: 'Could not load brands' });
  })]);
  if (bodyEl.isConnected) {
    retryFormDraft(bodyEl);
    const typeSel = bodyEl.querySelector('[data-diag-type-chooser]');
    if (typeSel?.value) markCurrentType(typeSel.value, typeSel.value);
  }
}
