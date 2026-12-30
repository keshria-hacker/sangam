/**
 * Annotated SVG overlays on images (P3-24, reference #85 sketchvlm —
 * mechanism only, reimplemented natively; nothing copied).
 *
 * `attachImageOverlay(img, { mediaId, editable })` wraps an <img> in a
 * positioned container and renders the stored stroke list as an SVG
 * layer over exactly the image's displayed content box (letterbox
 * compensated, so strokes stay aligned at any displayed size).
 *
 * Style rules: 1px hairlines, one accent (the theme `--accent`, via
 * `currentColor`), label offsets on the 4px grid. The source image is
 * never modified — the overlay is a separate SVG layer, toggleable,
 * with a per-stroke label list. Review mode (Label / Outline / Arrow)
 * lets a reviewer mark a screenshot; strokes persist through the
 * validated overlay API, grounded in the coordinate grid the backend
 * issued for the image.
 */
import { apiGet, apiPost } from '../../shared/http.js';

const SVG_NS = 'http://www.w3.org/2000/svg';
const MAX_LABEL_CHARS = 120;

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function svgEl(tag, attrs = {}) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  return node;
}

/** Displayed content box of an <img> (object-fit: contain compensated). */
function contentBox(img) {
  const rect = img.getBoundingClientRect();
  const nw = img.naturalWidth;
  const nh = img.naturalHeight;
  if (!nw || !nh || !rect.width || !rect.height) return null;
  const scale = Math.min(rect.width / nw, rect.height / nh);
  const dw = nw * scale;
  const dh = nh * scale;
  return {
    left: rect.left + (rect.width - dw) / 2,
    top: rect.top + (rect.height - dh) / 2,
    width: dw,
    height: dh,
  };
}

function toNormalized(img, clientX, clientY) {
  const box = contentBox(img);
  if (!box || !box.width || !box.height) return null;
  const x = Math.round(((clientX - box.left) / box.width) * 1000);
  const y = Math.round(((clientY - box.top) / box.height) * 1000);
  if (x < 0 || x > 1000 || y < 0 || y > 1000) return null;
  return [x, y];
}

function snap4(value) {
  return Math.round(value / 4) * 4;
}

export async function attachImageOverlay(img, { mediaId, editable = true, onStrokesChange } = {}) {
  if (!img || !mediaId) return null;
  if (!img.complete || !img.naturalWidth) {
    await new Promise((resolve) => {
      img.addEventListener('load', resolve, { once: true });
      img.addEventListener('error', resolve, { once: true });
    });
  }
  if (!img.naturalWidth || !img.isConnected) return null;

  const width = img.naturalWidth;
  const height = img.naturalHeight;
  const base = `/images/${mediaId}`;
  let gridToken = null;
  let strokes = [];
  let visible = true;
  let tool = null;
  let dragStart = null;
  let previewEl = null;

  // ---- DOM: container > wrap(img + svg) + toolbar + label list -------
  const container = el('div', 'image-overlay');
  const wrap = el('div', 'image-overlay-wrap');
  const svg = svgEl('svg', {
    viewBox: `0 0 ${width} ${height}`,
    preserveAspectRatio: 'none',
    'data-overlay-svg': '',
    'aria-hidden': 'true',
  });
  svg.classList.add('image-overlay-svg');
  const defs = svgEl('defs');
  const marker = svgEl('marker', {
    id: 'ov-arrow', viewBox: '0 0 10 10', refX: '9', refY: '5',
    markerWidth: '8', markerHeight: '8', orient: 'auto-start-reverse',
  });
  marker.append(svgEl('path', { d: 'M 0 0 L 10 5 L 0 10 z', fill: 'currentColor' }));
  defs.append(marker);
  svg.append(defs);

  const toolbar = el('div', 'image-overlay-toolbar');
  const toggle = el('button', 'btn-secondary btn-sm', 'Hide annotations');
  toggle.type = 'button';
  toggle.setAttribute('data-overlay-toggle', '');
  toggle.setAttribute('aria-pressed', 'true');
  toolbar.append(toggle);
  const toolButtons = {};
  if (editable) {
    for (const [id, label] of [['label', 'Add label'], ['outline', 'Add outline'], ['arrow', 'Add arrow']]) {
      const button = el('button', 'btn-secondary btn-sm', label);
      button.type = 'button';
      button.setAttribute('data-overlay-tool', id);
      button.setAttribute('aria-pressed', 'false');
      button.addEventListener('click', () => setTool(tool === id ? null : id));
      toolButtons[id] = button;
      toolbar.append(button);
    }
  }
  const status = el('p', 'image-overlay-status');
  status.setAttribute('role', 'status');
  const formSlot = el('div', 'image-overlay-form-slot');
  const labels = el('ul', 'image-overlay-labels');
  labels.setAttribute('data-overlay-labels', '');

  img.replaceWith(container);
  container.append(wrap, toolbar, labels, formSlot, status);
  wrap.append(img, svg);

  function setTool(next) {
    tool = next;
    for (const [id, button] of Object.entries(toolButtons)) {
      button.setAttribute('aria-pressed', String(id === tool));
      button.classList.toggle('image-overlay-tool-active', id === tool);
    }
    wrap.classList.toggle('image-overlay-drawing', tool !== null);
    status.textContent = tool === 'label'
      ? 'Click the image to place a label.'
      : tool === 'outline'
        ? 'Drag on the image to draw an outline.'
        : tool === 'arrow'
          ? 'Drag on the image to draw an arrow.'
          : '';
  }

  // ---- rendering ------------------------------------------------------
  function px(value, extent) {
    return Math.round((value / 1000) * extent * 100) / 100;
  }

  function labelXy(points) {
    let x;
    let y;
    if (points.length === 1) {
      [x, y] = [px(points[0][0], width), px(points[0][1], height)];
    } else {
      x = (px(points[0][0], width) + px(points[1][0], width)) / 2;
      y = (px(points[0][1], height) + px(points[1][1], height)) / 2;
    }
    return [snap4(x + 8), snap4(y - 8)];
  }

  function strokeNode(stroke) {
    const group = svgEl('g', { 'data-overlay-stroke': stroke.id });
    const hair = {
      stroke: 'currentColor', 'stroke-width': '1',
      'vector-effect': 'non-scaling-stroke', fill: 'none',
    };
    const pts = stroke.points;
    if (stroke.kind === 'arrow') {
      group.append(svgEl('line', {
        x1: px(pts[0][0], width), y1: px(pts[0][1], height),
        x2: px(pts[1][0], width), y2: px(pts[1][1], height),
        ...hair, 'marker-end': 'url(#ov-arrow)',
      }));
    } else if (stroke.kind === 'outline') {
      const x1 = px(pts[0][0], width);
      const y1 = px(pts[0][1], height);
      const x2 = px(pts[1][0], width);
      const y2 = px(pts[1][1], height);
      group.append(svgEl('rect', {
        x: Math.min(x1, x2), y: Math.min(y1, y2),
        width: Math.abs(x2 - x1), height: Math.abs(y2 - y1), ...hair,
      }));
    } else if (stroke.kind === 'circle') {
      const cx = px(pts[0][0], width);
      const cy = px(pts[0][1], height);
      const r = Math.hypot(px(pts[1][0], width) - cx, px(pts[1][1], height) - cy);
      group.append(svgEl('circle', { cx, cy, r: Math.round(r * 100) / 100, ...hair }));
    } else if (stroke.kind === 'label' || stroke.kind === 'marker') {
      group.append(svgEl('circle', {
        cx: px(pts[0][0], width), cy: px(pts[0][1], height),
        r: stroke.kind === 'label' ? 3 : 4,
        fill: stroke.kind === 'label' ? 'currentColor' : 'none',
        ...(stroke.kind === 'marker' ? hair : {}),
      }));
    }
    if (stroke.label) {
      const [lx, ly] = labelXy(pts);
      const text = svgEl('text', { x: lx, y: ly, 'font-size': '14', fill: 'currentColor' });
      text.textContent = stroke.label;
      group.append(text);
    }
    return group;
  }

  function render() {
    svg.querySelectorAll('[data-overlay-stroke]').forEach((node) => node.remove());
    for (const stroke of strokes) svg.append(strokeNode(stroke));
    svg.classList.toggle('hidden', !visible);
    labels.classList.toggle('hidden', !visible || strokes.length === 0);
    labels.replaceChildren();
    for (const stroke of strokes) {
      const item = el('li');
      const button = el('button', 'btn-secondary btn-sm', stroke.label || `${stroke.kind} ${stroke.id}`);
      button.type = 'button';
      button.setAttribute('data-overlay-stroke-label', stroke.id);
      button.addEventListener('click', () => highlight(stroke.id));
      item.append(button);
      if (editable) {
        const edit = el('button', 'btn-secondary btn-sm', 'Edit label');
        edit.type = 'button';
        edit.addEventListener('click', () => editLabel(stroke));
        const remove = el('button', 'btn-secondary btn-sm', 'Delete');
        remove.type = 'button';
        remove.addEventListener('click', () => deleteStroke(stroke.id));
        item.append(edit, remove);
      }
      labels.append(item);
    }
    toggle.textContent = visible ? 'Hide annotations' : 'Show annotations';
    toggle.setAttribute('aria-pressed', String(visible));
  }

  function highlight(id) {
    svg.querySelectorAll('.image-overlay-active').forEach((node) => node.classList.remove('image-overlay-active'));
    svg.querySelector(`[data-overlay-stroke="${CSS.escape(id)}"]`)?.classList.add('image-overlay-active');
  }

  function align() {
    const box = contentBox(img);
    if (!box) return;
    const wrapRect = wrap.getBoundingClientRect();
    svg.style.left = `${box.left - wrapRect.left}px`;
    svg.style.top = `${box.top - wrapRect.top}px`;
    svg.style.width = `${box.width}px`;
    svg.style.height = `${box.height}px`;
  }

  // ---- persistence ----------------------------------------------------
  async function persist(next, { announce } = {}) {
    if (!gridToken) return false;
    try {
      const saved = await (await apiPost(`${base}/overlays`, { strokes: next, grid_token: gridToken })).json();
      strokes = saved.strokes || [];
      render();
      align();
      if (announce) status.textContent = announce;
      onStrokesChange?.(strokes);
      return true;
    } catch (error) {
      status.textContent = `Could not save annotations. ${error?.message || String(error)}`;
      return false;
    }
  }

  function editLabel(stroke) {
    const input = el('input', 'image-overlay-label-input');
    input.type = 'text';
    input.maxLength = MAX_LABEL_CHARS;
    input.value = stroke.label || '';
    input.setAttribute('aria-label', `Label for ${stroke.kind} ${stroke.id}`);
    const item = labels.querySelector(`[data-overlay-stroke-label="${CSS.escape(stroke.id)}"]`)?.closest('li');
    if (!item) return;
    item.replaceChildren(input);
    input.focus();
    input.select();
    let committed = false;
    const commit = async (save) => {
      if (committed) return;
      committed = true;
      if (save && input.value.trim()) {
        const next = strokes.map((s) => (s.id === stroke.id ? { ...s, label: input.value.trim() } : s));
        await persist(next);
      } else {
        render();
      }
    };
    input.addEventListener('keydown', (event) => {
      if (event.key === 'Enter') void commit(true);
      if (event.key === 'Escape') void commit(false);
    });
    input.addEventListener('blur', () => void commit(true));
  }

  async function deleteStroke(id) {
    await persist(strokes.filter((s) => s.id !== id), { announce: 'Annotation deleted.' });
  }

  // ---- review-mode drawing --------------------------------------------
  function addStroke(kind, points, label) {
    const id = `r${Date.now().toString(36)}${Math.floor(Math.random() * 1296).toString(36)}`;
    const stroke = { id, kind, points, label: label || null };
    return persist([...strokes, stroke], { announce: 'Annotation added.' });
  }

  /** Inline label form (no window.prompt): Enter saves, Escape skips. */
  function askLabel(kind, points) {
    const form = el('div', 'image-overlay-label-form');
    const input = el('input', 'image-overlay-label-input');
    input.type = 'text';
    input.maxLength = MAX_LABEL_CHARS;
    input.placeholder = `Label for this ${kind} (optional)`;
    input.setAttribute('aria-label', `Label for this ${kind}`);
    const save = el('button', 'btn-secondary btn-sm', 'Save annotation');
    save.type = 'button';
    const skip = el('button', 'btn-secondary btn-sm', 'No label');
    skip.type = 'button';
    form.append(input, save, skip);
    formSlot.replaceChildren(form);
    input.focus();
    let done = false;
    const finish = (label) => {
      if (done) return;
      done = true;
      formSlot.replaceChildren();
      if (label === undefined) return;
      void addStroke(kind, points, label);
    };
    save.addEventListener('click', () => finish(input.value.trim() || null));
    skip.addEventListener('click', () => finish(null));
    input.addEventListener('keydown', (event) => {
      if (event.key === 'Enter') finish(input.value.trim() || null);
      if (event.key === 'Escape') finish(undefined);
    });
  }

  function preview(kind, from, to) {
    previewEl?.remove();
    previewEl = strokeNode({ id: 'preview', kind, points: [from, to], label: null });
    previewEl.setAttribute('aria-hidden', 'true');
    svg.append(previewEl);
  }

  wrap.addEventListener('pointerdown', (event) => {
    if (!editable || !tool || event.button !== 0) return;
    const point = toNormalized(img, event.clientX, event.clientY);
    if (!point) return;
    if (tool === 'label') {
      askLabel('label', [point]);
      setTool(null);
      return;
    }
    dragStart = point;
    try {
      wrap.setPointerCapture(event.pointerId);
    } catch {
      // Pointer capture is a drag nicety; a failure must never block drawing.
    }
  });
  wrap.addEventListener('pointermove', (event) => {
    if (!dragStart || !tool || tool === 'label') return;
    const point = toNormalized(img, event.clientX, event.clientY);
    if (point) preview(tool, dragStart, point);
  });
  wrap.addEventListener('pointerup', (event) => {
    if (!dragStart || !tool || tool === 'label') return;
    const point = toNormalized(img, event.clientX, event.clientY);
    const from = dragStart;
    dragStart = null;
    previewEl?.remove();
    previewEl = null;
    if (!point || (point[0] === from[0] && point[1] === from[1])) return;
    askLabel(tool, [from, point]);
    setTool(null);
  });

  toggle.addEventListener('click', () => {
    visible = !visible;
    render();
  });

  // ---- boot: grid token + stored strokes ------------------------------
  try {
    const [grid, overlay] = await Promise.all([
      (await apiGet(`${base}/grid`)).json(),
      (await apiGet(`${base}/overlays`)).json(),
    ]);
    gridToken = grid.grid_token;
    strokes = Array.isArray(overlay.strokes) ? overlay.strokes : [];
  } catch (error) {
    status.textContent = `Annotations unavailable. ${error?.message || String(error)}`;
  }
  render();
  align();
  const observer = new ResizeObserver(() => align());
  observer.observe(img);
  observer.observe(wrap);

  return {
    element: container,
    getStrokes: () => [...strokes],
    setVisible(next) {
      visible = !!next;
      render();
    },
    destroy() {
      observer.disconnect();
      container.replaceWith(img);
    },
  };
}
