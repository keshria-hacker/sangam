/**
 * Slide editor (P10-SLIDES) — make a presentation by hand, no AI needed.
 *
 * A deck is JSON in the slides artifact (backend/slide_deck.py owns the
 * shape); old markdown decks convert on open. Blocks are positioned in
 * percent of a 16:9 slide, so the editor, Present mode and the
 * PowerPoint/PDF exports all place things where the user put them.
 * Everything is local: pictures are resized in the browser and stored
 * in the deck; nothing is fetched.
 */
import { escapeHtml } from '../../shared/utils.js';
import { showToast } from '../../shared/toast.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { popOverlayHistory, pushOverlayHistory } from '../../shared/focus_trap.js';
import {
  armInlineEditorBack, disarmInlineEditorBack, editorVisible,
} from '../../shared/inline_editor_back.js';
import { ARTWORK, artworkUrl } from '../../shared/artwork.js';

const THEMES = {
  paper: { label: 'Paper', bg: '#F3EDE0', ink: '#262019', accent: '#8A4B12' },
  chalk: { label: 'Chalkboard', bg: '#1C1A17', ink: '#EFE7D8', accent: '#DFA66B' },
  plain: { label: 'Plain white', bg: '#FFFFFF', ink: '#1A1A1A', accent: '#8A4B12' },
};
// FIX41-D: the chalk and oil Krishna artworks share one label, so
// both pickers showed two identical options. Name the medium, the
// same words Settings uses for the welcome artwork choice.
const artworkName = (a) => a.id.endsWith('-chalk') ? `${a.label} — dry chalk`
  : a.id.endsWith('-oil') ? `${a.label} — oil` : a.label;
const LAYOUTS = [
  ['title', 'Title slide'],
  ['title-points', 'Title and points'],
  ['two-columns', 'Two columns'],
  ['picture-right', 'Words and picture'],
  ['picture-left', 'Picture and words'],
  ['section', 'New part'],
  ['quote', 'Quote'],
  ['comparison', 'Compare two ways'],
  ['big-words', 'Big words'],
  ['blank', 'Blank'],
];

let uid = 0;
const nextId = (prefix) => `${prefix}${Date.now().toString(36)}${(uid += 1)}`;
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

function textBlock(x, y, w, h, text, size, bold = false, align = 'left') {
  return { id: nextId('b'), kind: 'text', x, y, w, h, text, size, bold, align, color: null };
}

function layoutBlocks(layout, title = '', points = '') {
  if (layout === 'title') {
    return [textBlock(8, 32, 84, 24, title || 'Title', 44, true, 'center'),
      { id: nextId('b'), kind: 'shape', shape: 'rect', x: 44, y: 60, w: 12, h: 1.2, fill: '#8A4B12' },
      textBlock(20, 66, 60, 12, points, 20, false, 'center')];
  }
  if (layout === 'two-columns') {
    return [textBlock(6, 6, 88, 14, title || 'Title', 32, true),
      textBlock(6, 26, 42, 64, points, 20), textBlock(52, 26, 42, 64, '', 20)];
  }
  if (layout === 'picture-right') {
    return [textBlock(6, 6, 88, 14, title || 'Title', 32, true),
      textBlock(6, 26, 52, 64, points, 20)];
  }
  if (layout === 'picture-left') {
    return [textBlock(6, 6, 88, 14, title || 'Title', 32, true),
      textBlock(42, 26, 52, 64, points, 20)];
  }
  if (layout === 'section') {
    return [{ id: nextId('b'), kind: 'shape', shape: 'rect', x: 0, y: 38,
      w: 100, h: 24, fill: '#8A4B12' },
    { ...textBlock(8, 43, 84, 16, title || 'Next part', 40, true, 'center'), color: '#FFF7E8' }];
  }
  if (layout === 'quote') {
    return [textBlock(12, 26, 76, 36,
      points || '“A line worth remembering.”', 32, false, 'center'),
    textBlock(20, 66, 60, 10, title || '— Who said it', 18, false, 'center')];
  }
  if (layout === 'comparison') {
    return [textBlock(6, 6, 88, 14, title || 'Compare', 32, true),
      textBlock(6, 24, 42, 10, 'This way', 22, true),
      textBlock(6, 36, 42, 54, points, 20),
      textBlock(52, 24, 42, 10, 'That way', 22, true),
      textBlock(52, 36, 42, 54, '', 20)];
  }
  if (layout === 'big-words') return [textBlock(10, 30, 80, 40, title || 'One big idea', 54, true, 'center')];
  if (layout === 'blank') return [];
  return [textBlock(6, 6, 88, 14, title || 'Title', 32, true),
    textBlock(6, 26, 88, 64, points, 20)];
}

function newSlide(layout = 'title-points') {
  return { id: nextId('s'), layout, notes: '', blocks: layoutBlocks(layout) };
}

const MD_PICTURE = /!\[([^\]]{0,500})\]\(\s*(data:image\/(?:png|jpeg|gif|webp);base64,[A-Za-z0-9+/=]+|https?:\/\/[^\s()]+)(?:\s+(?:"[^"]*"|'[^']*'))?\s*\)/g;

// Natural size from a data-URI picture's header, so a converted
// Markdown picture keeps its own shape in its cell (the editor
// crops with object-fit:cover and exports stretch to the block;
// a wrong-shaped block would show two different pictures).
function pictureSize(src) {
  try {
    const b64 = src.split(',', 2)[1] || '';
    const bin = atob(b64.slice(0, 262144 - (262144 % 4)));
    const b = (i) => bin.charCodeAt(i);
    const be16 = (i) => (b(i) << 8) | b(i + 1);
    const be32 = (i) => be16(i) * 65536 + be16(i + 2);
    const le16 = (i) => b(i) | (b(i + 1) << 8);
    if (bin.startsWith('\x89PNG')) return [be32(16), be32(20)];
    if (bin.startsWith('GIF8')) return [le16(6), le16(8)];
    if (b(0) === 0xff && b(1) === 0xd8) {
      let i = 2;
      while (i + 9 < bin.length && b(i) === 0xff) {
        const marker = b(i + 1);
        if ([0xc0, 0xc1, 0xc2].includes(marker)) {
          return [be16(i + 7), be16(i + 5)];
        }
        i += 2 + be16(i + 2);
      }
    }
    if (bin.startsWith('RIFF') && bin.slice(8, 12) === 'WEBP') {
      const kind = bin.slice(12, 16);
      const le24 = (i) => b(i) | (b(i + 1) << 8) | (b(i + 2) << 16);
      if (kind === 'VP8X') return [le24(24) + 1, le24(27) + 1];
      if (kind === 'VP8L') {
        const bits = le24(21) | (b(24) << 24);
        return [(bits & 0x3fff) + 1, ((bits >> 14) & 0x3fff) + 1];
      }
      if (kind === 'VP8 ') return [le16(26) & 0x3fff, le16(28) & 0x3fff];
    }
  } catch { /* web/damaged picture: the cell shape stands */ }
  return null;
}

export function parseDeckContent(content) {
  const text = (content || '').trim();
  if (text.startsWith('{')) {
    try {
      const data = JSON.parse(text);
      if (data && data.sangam_slides === 1 && Array.isArray(data.slides) && data.slides.length) {
        return { sangam_slides: 1, theme: THEMES[data.theme] ? data.theme : 'paper',
          slides: data.slides.map((s) => ({ id: s.id || nextId('s'),
            layout: s.layout || 'blank', notes: s.notes || '',
            blocks: Array.isArray(s.blocks) ? s.blocks : [] })) };
      }
    } catch { /* fall through to markdown */ }
  }
  // Old markdown deck: # Title, - points, --- between slides.
  // Round V-A: a Markdown picture used to become a text point
  // holding its raw ![alt](data:...) syntax — the editor showed
  // base64 and every export from the editor printed it instead
  // of the picture. Pictures now become real image blocks, like
  // backend slide_deck.markdown_to_deck; speaker notes are kept
  // (pictures named in words there) and a task's done/open state
  // stays. Code-fence lines stay literal code.
  const slides = [];
  for (const part of text.split(/^\s*(?:---|\*\*\*)\s*$/m)) {
    let head = '';
    const points = [];
    const pictures = [];
    const noteLines = [];
    let inNotes = false;
    let fence = null;
    const takePictures = (value) => value.replace(MD_PICTURE,
      (_m, alt, src) => {
        pictures.push({ alt: alt.replace(/[\[\]()\r\n]+/g, ' ').trim()
          || 'Picture', src });
        return '';
      }).replace(/[ \t]{2,}/g, ' ').trim()
      .replace(/ ([.,;:!?])/g, '$1');
    const namePictures = (value) => value.replace(MD_PICTURE,
      (_m, alt) => `${alt.trim() || 'Picture'} (picture)`);
    for (const line of part.split('\n')) {
      const s = line.trim();
      if (fence) {
        if (new RegExp(`^${fence}{3,}\\s*$`).test(s)) fence = null;
        else if (s) points.push(line.replace(/\s+$/, ''));
        continue;
      }
      const opened = s.match(/^(`{3,}|~{3,})/);
      if (opened) { fence = opened[1][0] === '`' ? '`' : '~'; continue; }
      if (s.startsWith('> Speaker notes:')) {
        inNotes = true;
        noteLines.push(namePictures(s.slice(16).trim()));
        continue;
      }
      if (inNotes && s.startsWith('>')) {
        noteLines.push(namePictures(s.slice(1).trim()));
        continue;
      }
      inNotes = false;
      const heading = s.match(/^#{1,6}[ \t]+(.+?)(?:[ \t]+#+)?[ \t]*$/);
      const bullet = line.match(/^(\s*)[-*+]\s+(.*)$/);
      const quote = line.match(/^\s{0,3}>[ \t]?(.*)$/);
      if (heading) {
        const value = takePictures(heading[1].trim());
        if (!head) head = value;
        else if (value) points.push(value);
      } else if (bullet) {
        const task = bullet[2].match(/^(?:\[([ xX])\]\s+)?(.*)$/);
        let rest = takePictures(task[2]);
        if (task[1] !== undefined) {
          rest = `[${task[1].toLowerCase() === 'x' ? 'x' : ' '}] ${rest}`.trim();
        }
        if (rest) {
          const level = Math.min(
            Math.floor(bullet[1].replace(/\t/g, '    ').length / 2), 2);
          points.push(`${'  '.repeat(level)}• ${rest}`);
        }
      } else if (quote) {
        const value = takePictures(quote[1].trim());
        if (value) points.push(value);
      } else if (s && !/^([-*_])(\s*\1){2,}$/.test(s)) {
        const value = takePictures(s);
        if (value) points.push(value);
      }
    }
    if (head || points.length || pictures.length || noteLines.length) {
      const layout = slides.length === 0 && !points.length
        && !pictures.length ? 'title' : 'title-points';
      const blocks = layoutBlocks(layout, head, points.join('\n'));
      if (pictures.length) {
        if (points.length) {
          for (const block of blocks) {
            if (block.kind === 'text' && block.y === 26) block.h = 32;
          }
        }
        const bandY = points.length ? 60 : 26;
        const bandH = points.length ? 34 : 64;
        const cols = Math.min(pictures.length,
          Math.max(1, Math.ceil(Math.sqrt(pictures.length))));
        const rows = Math.ceil(pictures.length / cols);
        const cellW = (88 - 2 * (cols - 1)) / cols;
        const cellH = (bandH - 2 * (rows - 1)) / rows;
        pictures.forEach((picture, index) => {
          let x = 6 + (index % cols) * (cellW + 2);
          let y = bandY + Math.floor(index / cols) * (cellH + 2);
          let w = cellW;
          let h = cellH;
          const size = pictureSize(picture.src);
          if (size && size[0] && size[1]) {
            const natW = size[0] / 96;
            const natH = size[1] / 96;
            const scale = Math.min(cellW / 100 * 13.333 / natW,
              cellH / 100 * 7.5 / natH, 2.5);
            w = natW * scale / 13.333 * 100;
            h = natH * scale / 7.5 * 100;
            x += (cellW - w) / 2;
            y += (cellH - h) / 2;
          }
          blocks.push({ id: nextId('b'), kind: 'image',
            x: Math.round(x * 100) / 100, y: Math.round(y * 100) / 100,
            w: Math.round(w * 100) / 100, h: Math.round(h * 100) / 100,
            src: picture.src, alt: picture.alt });
        });
      }
      slides.push({ id: nextId('s'), layout,
        notes: noteLines.filter(Boolean).join('\n'), blocks });
    }
  }
  if (!slides.length) slides.push(newSlide('title'));
  return { sangam_slides: 1, theme: 'paper', slides };
}


// FIX7-SEC: deck JSON is artifact content (model-made or imported)
// and block fields land inside style="..."/data-block attributes.
// Numbers are coerced, alignment allowlisted, ids escaped.
const safeNum = (value, fallback) => {
  const number = Number(value);
  return Number.isFinite(number) ? number : fallback;
};
// FIX22-SEC: escapeHtml does not stop CSS injection — a fill/color
// of "red;position:fixed;inset:0;background:url(https://…)" broke
// out of its one declaration into a full-screen overlay plus a
// tracker fetch, against this editor's "nothing is fetched"
// promise. Only plain hex colours (what the colour input and the
// layouts produce) may pass; anything else falls back to theme.
const safeColour = (value, fallback) => (
  typeof value === 'string' && /^#[0-9a-fA-F]{3,8}$/.test(value.trim())
    ? value.trim() : fallback);

function blockHtml(block, theme) {
  const style = `left:${safeNum(block.x, 0)}%;top:${safeNum(block.y, 0)}%;`
    + `width:${safeNum(block.w, 10)}%;height:${safeNum(block.h, 10)}%`;
  if (block.kind === 'shape') {
    const radius = block.shape === 'ellipse' ? '50%' : '2px';
    return `<div class="slide-block slide-shape" data-block="${escapeHtml(block.id)}" style="${style};background:${safeColour(block.fill, theme.accent)};border-radius:${radius}" aria-label="Shape"></div>`;
  }
  if (block.kind === 'image') {
    const crop = block.crop || {};
    const fw = 1 - safeNum(crop.l, 0) - safeNum(crop.r, 0);
    const fh = 1 - safeNum(crop.t, 0) - safeNum(crop.b, 0);
    const imgStyle = (crop.l || crop.t || crop.r || crop.b)
      ? ` style="position:relative;width:${100 / fw}%;height:${100 / fh}%;`
        + `left:${-100 * safeNum(crop.l, 0) / fw}%;top:${-100 * safeNum(crop.t, 0) / fh}%;object-fit:fill"`
      : '';
    // FIX21-SEC: only embedded raster pictures render. A deck is
    // model-made or imported content; an https src would fetch a
    // tracker the moment the deck opens (this editor promises
    // nothing is fetched, and its own inserts are data:image/jpeg).
    const src = /^data:image\/(png|jpeg|gif|webp);base64,/i.test(block.src || '')
      ? block.src : '';
    if (!src) {
      return `<div class="slide-block slide-picture-missing" data-block="${escapeHtml(block.id)}" style="${style}" role="img" aria-label="${escapeHtml(block.alt || 'Picture')}"><span>${escapeHtml(block.alt || 'Picture')} (picture not embedded in this deck, so it is not loaded)</span></div>`;
    }
    return `<div class="slide-block" data-block="${escapeHtml(block.id)}" style="${style}"><img class="slide-picture" src="${escapeHtml(src)}" alt="${escapeHtml(block.alt || 'Picture')}" draggable="false"${imgStyle}></div>`;
  }
  if (block.kind === 'table') {
    const rows = Array.isArray(block.rows) && block.rows.length ? block.rows : [['']];
    const size = `${safeNum(block.size, 18) / 12.8}cqw`;
    const body = rows.map((row, r) => `<tr>${row.map((cell) => {
      const tag = r === 0 && block.header !== false ? 'th' : 'td';
      return `<${tag}>${escapeHtml(String(cell ?? ''))}</${tag}>`;
    }).join('')}</tr>`).join('');
    return `<div class="slide-block" data-block="${escapeHtml(block.id)}" style="${style}"><table class="slide-table" style="font-size:${size};color:${theme.ink}">${body}</table></div>`;
  }
  const size = `${safeNum(block.size, 20) / 12.8}cqw`;
  return `<div class="slide-block slide-text" data-block="${escapeHtml(block.id)}" style="${style};font-size:${size};font-weight:${block.bold ? '700' : '400'};text-align:${['left', 'center', 'right'].includes(block.align) ? block.align : 'left'};color:${safeColour(block.color, theme.ink)}">${escapeHtml(block.text || '')}</div>`;
}

function slideHtml(slide, theme) {
  return slide.blocks.map((b) => blockHtml(b, theme)).join('');
}

export function mountSlideEditor(container, { content = '', readOnly = false, onChange = () => {} } = {}) {
  const deck = parseDeckContent(content);
  let current = 0;
  let selectedId = null;
  let destroyed = false;
  // P35-UI28: one async picture at a time, and Present never stacks.
  let pictureBusy = false;
  let presenting = false;
  let deleteConfirmOpen = false; // RAT-D one delete confirm at a time

  container.innerHTML = `
    <div class="slide-editor">
      <div class="slide-toolbar" role="toolbar" aria-label="Slide tools">
        <label class="settings-hint">New slide
          <select class="provider-key-input" data-layout-picker ${readOnly ? 'disabled' : ''}>
            ${LAYOUTS.map(([v, l]) => `<option value="${v}">${l}</option>`).join('')}
          </select></label>
        <button type="button" class="btn-secondary btn-sm" data-act="add-slide" ${readOnly ? 'disabled' : ''}><i class="fa-solid fa-plus" aria-hidden="true"></i> Add slide</button>
        <button type="button" class="btn-secondary btn-sm" data-act="duplicate-slide" ${readOnly ? 'disabled' : ''}>Duplicate slide</button>
        <button type="button" class="btn-secondary btn-sm hub-danger" data-act="delete-slide" ${readOnly ? 'disabled' : ''}>Delete slide</button>
        <button type="button" class="btn-primary btn-sm slide-present-btn" data-act="present"><i class="fa-solid fa-play" aria-hidden="true"></i> Present</button>
        <span class="slide-toolbar-break" aria-hidden="true"></span>
        <button type="button" class="btn-secondary btn-sm" data-act="add-text" ${readOnly ? 'disabled' : ''}><i class="fa-solid fa-font" aria-hidden="true"></i> Add text</button>
        <button type="button" class="btn-secondary btn-sm" data-act="add-picture" ${readOnly ? 'disabled' : ''}><i class="fa-solid fa-image" aria-hidden="true"></i> Add picture</button>
        <label class="settings-hint">Sangam artwork
          <select class="provider-key-input" data-artwork-picker ${readOnly ? 'disabled' : ''}>
            ${ARTWORK.map((a) => `<option value="${a.id}">${escapeHtml(artworkName(a))}</option>`).join('')}
          </select></label>
        <button type="button" class="btn-secondary btn-sm" data-act="add-artwork" ${readOnly ? 'disabled' : ''}>Add artwork</button>
        <label class="settings-hint">Shape
          <select class="provider-key-input" data-shape-picker ${readOnly ? 'disabled' : ''}>
            <option value="rect">Rectangle</option><option value="ellipse">Ellipse</option><option value="line">Line</option>
          </select></label>
        <button type="button" class="btn-secondary btn-sm" data-act="add-shape" ${readOnly ? 'disabled' : ''}>Add shape</button>
        <button type="button" class="btn-secondary btn-sm" data-act="add-table" ${readOnly ? 'disabled' : ''}><i class="fa-solid fa-table" aria-hidden="true"></i> Add table</button>
        <span class="slide-toolbar-sep" aria-hidden="true"></span>
        <label class="settings-hint">Look
          <select class="provider-key-input" data-theme-picker ${readOnly ? 'disabled' : ''}>
            ${Object.entries(THEMES).map(([v, t]) => `<option value="${v}">${t.label}</option>`).join('')}
          </select></label>
        <label class="settings-hint">This slide layout
          <select class="provider-key-input" data-apply-layout ${readOnly ? 'disabled' : ''}>
            ${LAYOUTS.map(([v, l]) => `<option value="${v}">${l}</option>`).join('')}
          </select></label>
        <input type="file" accept="image/*" data-picture-file hidden aria-label="Choose a picture">
      </div>
      <div class="slide-block-tools" data-block-tools hidden>
        <span class="settings-hint" data-block-kind></span>
        <button type="button" class="btn-secondary btn-sm" data-bact="smaller">Smaller text</button>
        <button type="button" class="btn-secondary btn-sm" data-bact="bigger">Bigger text</button>
        <button type="button" class="btn-secondary btn-sm" data-bact="bold">Bold</button>
        <button type="button" class="btn-secondary btn-sm" data-bact="align">Align</button>
        <label class="settings-hint">Colour <input type="color" data-block-colour value="#262019"></label>
        <button type="button" class="btn-secondary btn-sm" data-bact="forward">Bring to front</button>
        <button type="button" class="btn-secondary btn-sm" data-bact="duplicate">Copy block</button>
        <button type="button" class="btn-danger btn-sm" data-bact="delete">Delete block</button>
        <span data-table-tools hidden>
          <button type="button" class="btn-secondary btn-sm" data-bact="add-row">Add row</button>
          <button type="button" class="btn-secondary btn-sm" data-bact="add-column">Add column</button>
          <button type="button" class="btn-secondary btn-sm" data-bact="remove-row">Remove row</button>
          <button type="button" class="btn-secondary btn-sm" data-bact="remove-column">Remove column</button>
          <span class="settings-hint">Double-click the table, or Tab to it and press Enter, to type in it — one row per line, cells separated by |</span>
        </span>
        <span data-crop-tools hidden>
          <span class="settings-hint">Crop picture:</span>
          ${['l|Left', 'r|Right', 't|Top', 'b|Bottom'].map((pair) => {
            const [edge, label] = pair.split('|');
            return `<label class="settings-hint">${label} <input type="range" min="0" max="60" step="1" value="0" data-crop="${edge}" aria-label="Crop ${label.toLowerCase()} of picture"></label>`;
          }).join('')}
          <button type="button" class="btn-secondary btn-sm" data-bact="reset-crop">Show whole picture</button>
        </span>
      </div>
      <div class="slide-workspace">
        <ol class="slide-list" aria-label="Slides. Drag to reorder, or use the arrow buttons on each slide."></ol>
        <div class="slide-stage">
          <div class="slide-canvas" role="group" aria-label="Slide canvas. Drag blocks to move them, or Tab to a block: arrow keys move it, Enter edits its words."></div>
          <p class="settings-hint slide-count" role="status"></p>
          <label class="slide-notes-label">Speaker notes
            <textarea class="slide-notes" rows="3" placeholder="Notes only you see while presenting…" ${readOnly ? 'readonly' : ''}></textarea>
          </label>
        </div>
      </div>
    </div>`;

  const listEl = container.querySelector('.slide-list');
  const canvasEl = container.querySelector('.slide-canvas');
  const notesEl = container.querySelector('.slide-notes');
  const countEl = container.querySelector('.slide-count');
  const toolsEl = container.querySelector('[data-block-tools]');
  const themePicker = container.querySelector('[data-theme-picker]');
  const layoutPicker = container.querySelector('[data-layout-picker]');
  const applyLayout = container.querySelector('[data-apply-layout]');
  themePicker.value = deck.theme;

  const slide = () => deck.slides[current];
  const theme = () => THEMES[deck.theme] || THEMES.paper;
  const selected = () => slide().blocks.find((b) => b.id === selectedId) || null;
  const emit = () => onChange(JSON.stringify(deck));

  // P22-UI15: re-rendering must not drop keyboard focus to the page
  // top. Remember which slide/block held focus and put it back.
  function restoreListFocus(before) {
    if (!before) return;
    const thumb = listEl.querySelector(`[data-slide-id="${before.slideId}"]`);
    if (!thumb) return;
    const move = before.move
      ? thumb.querySelector(`[data-move="${before.move}"]:not([disabled])`) : null;
    (move || thumb.querySelector('[data-slide-main]'))?.focus({ preventScroll: true });
  }
  function restoreCanvasFocus(blockId) {
    if (!blockId) return;
    canvasEl.querySelector(`[data-block="${blockId}"]`)
      ?.focus({ preventScroll: true });
  }
  let refocusBlock = null;
  let focusAfterDelete = null;

  function renderList() {
    const active = document.activeElement;
    const thumbEl = active?.closest?.('.slide-thumb');
    const before = thumbEl && listEl.contains(thumbEl)
      ? { slideId: thumbEl.dataset.slideId,
          move: active.dataset?.move || null } : null;
    listEl.innerHTML = deck.slides.map((s, i) => `
      <li class="slide-thumb${i === current ? ' selected' : ''}" draggable="${readOnly ? 'false' : 'true'}"
          data-index="${i}" data-slide-id="${s.id}">
        <button type="button" class="slide-thumb-main" data-slide-main
          ${i === current ? 'aria-current="true"' : ''}
          aria-label="Slide ${i + 1}${i === current ? ', current' : ''}. Drag to reorder, or use the arrow buttons.">
          <span class="slide-thumb-num">${i + 1}</span>
          <span class="slide-thumb-stage" style="background:${theme().bg}">${slideHtml(s, theme())}</span>
        </button>
        <span class="slide-thumb-move">
          <button type="button" data-move="-1" aria-label="Move slide ${i + 1} up" ${readOnly || i === 0 ? `disabled title="${readOnly ? 'This deck is read-only' : 'Already the first slide'}"` : ''}><i class="fa-solid fa-arrow-up" aria-hidden="true"></i></button>
          <button type="button" data-move="1" aria-label="Move slide ${i + 1} down" ${readOnly || i === deck.slides.length - 1 ? `disabled title="${readOnly ? 'This deck is read-only' : 'Already the last slide'}"` : ''}><i class="fa-solid fa-arrow-down" aria-hidden="true"></i></button>
        </span>
      </li>`).join('');
    listEl.querySelectorAll('.slide-thumb').forEach((el) => {
      const i = Number(el.dataset.index);
      el.querySelector('[data-slide-main]').addEventListener('click', () => {
        current = i; selectedId = null; render();
      });
      el.querySelectorAll('[data-move]').forEach((btn) => btn.addEventListener('click', () => {
        moveSlide(i, i + Number(btn.dataset.move));
      }));
      el.addEventListener('dragstart', (e) => {
        e.dataTransfer.setData('text/plain', String(i));
        e.dataTransfer.effectAllowed = 'move';
      });
      el.addEventListener('dragover', (e) => { e.preventDefault(); el.classList.add('drop-target'); });
      el.addEventListener('dragleave', () => el.classList.remove('drop-target'));
      el.addEventListener('drop', (e) => {
        e.preventDefault();
        el.classList.remove('drop-target');
        moveSlide(Number(e.dataTransfer.getData('text/plain')), i);
      });
    });
    restoreListFocus(before);
  }

  function moveSlide(from, to) {
    if (readOnly || from === to || from < 0 || to < 0
        || from >= deck.slides.length || to >= deck.slides.length) return;
    const [moved] = deck.slides.splice(from, 1);
    deck.slides.splice(to, 0, moved);
    current = to;
    render(); emit();
  }

  function blockLabel(block) {
    const kind = block.kind === 'text' ? 'Text block'
      : block.kind === 'image' ? `Picture${block.alt ? `: ${block.alt}` : ''}`
        : block.kind === 'table' ? 'Table' : 'Shape';
    const words = block.kind === 'text' && block.text
      ? `: ${block.text.replace(/\s+/g, ' ').slice(0, 60)}` : '';
    const edit = ['text', 'table'].includes(block.kind) ? ', Enter edits' : '';
    return `${kind}${words}. Arrow keys move, Alt+arrow keys resize${edit}.`;
  }

  function renderCanvas() {
    const active = document.activeElement;
    const focusedBlockId = active?.dataset?.block && canvasEl.contains(active)
      ? active.dataset.block : null;
    canvasEl.style.setProperty('background', theme().bg);
    canvasEl.innerHTML = slideHtml(slide(), theme())
      + (selected() && !readOnly
        ? `<div class="slide-resize" data-resize aria-hidden="true" title="Drag to resize, or Alt+arrow keys on the block"></div>` : '');
    canvasEl.querySelectorAll('[data-block]').forEach((el) => {
      const block = slide().blocks.find((b) => b.id === el.dataset.block);
      if (!block) return;
      if (block.id === selectedId) el.classList.add('selected');
      el.addEventListener('pointerdown', (e) => startDrag(e, block, el));
      el.addEventListener('dblclick', () => editText(block, el));
      if (readOnly) return;
      // P22-UI15: blocks were pointer-only. Now each is a Tab stop:
      // focus selects it (tools appear), arrows move, Alt+arrows
      // resize, Enter/F2 edits words — the poster canvas pattern.
      el.tabIndex = 0;
      el.setAttribute('role', 'group');
      el.setAttribute('aria-label', blockLabel(block));
      if (block.id === selectedId) el.setAttribute('aria-current', 'true');
      el.addEventListener('focus', () => {
        if (selectedId === block.id) return;
        selectedId = block.id;
        canvasEl.querySelectorAll('[data-block]').forEach((other) => {
          other.classList.toggle('selected', other === el);
          if (other === el) other.setAttribute('aria-current', 'true');
          else other.removeAttribute('aria-current');
        });
        const handle = canvasEl.querySelector('[data-resize]');
        if (handle) {
          handle.style.setProperty('left', `${block.x + block.w}%`);
          handle.style.setProperty('top', `${block.y + block.h}%`);
        }
        renderBlockTools();
      });
      el.addEventListener('keydown', (event) => {
        if (event.target.closest('textarea')) return;
        const step = event.shiftKey ? 5 : 1;
        const moves = { ArrowLeft: [-step, 0], ArrowRight: [step, 0],
          ArrowUp: [0, -step], ArrowDown: [0, step] };
        if (moves[event.key]) {
          event.preventDefault();
          const [dx, dy] = moves[event.key];
          if (event.altKey) {
            block.w = clamp(block.w + dx, 3, 100 - block.x);
            block.h = clamp(block.h + dy, 2, 100 - block.y);
            el.style.setProperty('width', `${block.w}%`);
            el.style.setProperty('height', `${block.h}%`);
          } else {
            block.x = clamp(block.x + dx, 0, 100 - block.w);
            block.y = clamp(block.y + dy, 0, 100 - block.h);
            el.style.setProperty('left', `${block.x}%`);
            el.style.setProperty('top', `${block.y}%`);
          }
          const handle = canvasEl.querySelector('[data-resize]');
          if (handle) {
            handle.style.setProperty('left', `${block.x + block.w}%`);
            handle.style.setProperty('top', `${block.y + block.h}%`);
          }
          emit();
        } else if (['Enter', 'F2'].includes(event.key)
            && ['text', 'table'].includes(block.kind)) {
          event.preventDefault();
          editText(block, el);
        } else if (event.key === 'Escape') {
          selectedId = null;
          el.classList.remove('selected');
          el.removeAttribute('aria-current');
          renderBlockTools();
        }
      });
    });
    restoreCanvasFocus(refocusBlock || focusedBlockId);
    refocusBlock = null;
    if (focusAfterDelete) {
      const where = focusAfterDelete;
      focusAfterDelete = null;
      const next = where === 'slide'
        ? listEl.querySelector('.slide-thumb.selected')
        : canvasEl.querySelector('[data-block]')
          || listEl.querySelector('.slide-thumb.selected');
      next?.focus({ preventScroll: true });
    }
    const handle = canvasEl.querySelector('[data-resize]');
    if (handle && selected()) {
      const b = selected();
      handle.style.setProperty('left', `${b.x + b.w}%`);
      handle.style.setProperty('top', `${b.y + b.h}%`);
      handle.addEventListener('pointerdown', (e) => startResize(e, b));
    }
    notesEl.value = slide().notes || '';
    countEl.textContent = `Slide ${current + 1} of ${deck.slides.length}`
      + (readOnly ? ' — read-only version' : ' — drag blocks, or Tab to one and use arrow keys');
    applyLayout.value = slide().layout || 'blank';
    renderBlockTools();
  }

  function renderBlockTools() {
    const block = selected();
    toolsEl.hidden = !block || readOnly;
    if (!block) return;
    toolsEl.querySelector('[data-block-kind]').textContent =
      block.kind === 'text' ? 'Text block' : block.kind === 'image' ? 'Picture'
        : block.kind === 'table' ? 'Table' : 'Shape';
    toolsEl.querySelectorAll('[data-bact]').forEach((btn) => {
      const textOnly = ['bold', 'align'].includes(btn.dataset.bact);
      const sized = ['smaller', 'bigger'].includes(btn.dataset.bact);
      btn.disabled = (textOnly && block.kind !== 'text')
        || (sized && !['text', 'table'].includes(block.kind));
    });
    toolsEl.querySelector('[data-table-tools]').hidden = block.kind !== 'table';
    const cropTools = toolsEl.querySelector('[data-crop-tools]');
    cropTools.hidden = block.kind !== 'image';
    if (block.kind === 'image') {
      cropTools.querySelectorAll('[data-crop]').forEach((input) => {
        input.value = Math.round(((block.crop || {})[input.dataset.crop] || 0) * 100);
      });
    }
    const colour = toolsEl.querySelector('[data-block-colour]');
    colour.value = block.kind === 'shape' ? (block.fill || '#8A4B12')
      : (block.color || theme().ink);
    colour.disabled = block.kind === 'image' || block.kind === 'table';
  }

  function render() { renderList(); renderCanvas(); }

  function startDrag(event, block, el) {
    if (readOnly || event.button !== 0) return;
    if (el.querySelector('textarea')) return;
    selectedId = block.id;
    renderCanvas();
    const rect = canvasEl.getBoundingClientRect();
    const startX = event.clientX; const startY = event.clientY;
    const orig = { x: block.x, y: block.y };
    let moved = false;
    const onMove = (e) => {
      const dx = ((e.clientX - startX) / rect.width) * 100;
      const dy = ((e.clientY - startY) / rect.height) * 100;
      if (Math.abs(dx) + Math.abs(dy) > 0.2) moved = true;
      block.x = clamp(orig.x + dx, 0, 100 - block.w);
      block.y = clamp(orig.y + dy, 0, 100 - block.h);
      const live = canvasEl.querySelector(`[data-block="${escapeHtml(block.id)}"]`);
      if (live) { live.style.setProperty('left', `${block.x}%`); live.style.setProperty('top', `${block.y}%`); }
    };
    const onUp = () => {
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
      if (moved) { render(); emit(); }
    };
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
  }

  function startResize(event, block) {
    event.preventDefault(); event.stopPropagation();
    const rect = canvasEl.getBoundingClientRect();
    const startX = event.clientX; const startY = event.clientY;
    const orig = { w: block.w, h: block.h };
    const onMove = (e) => {
      block.w = clamp(orig.w + ((e.clientX - startX) / rect.width) * 100, 3, 100 - block.x);
      block.h = clamp(orig.h + ((e.clientY - startY) / rect.height) * 100, 2, 100 - block.y);
      const live = canvasEl.querySelector(`[data-block="${escapeHtml(block.id)}"]`);
      if (live) { live.style.setProperty('width', `${block.w}%`); live.style.setProperty('height', `${block.h}%`); }
    };
    const onUp = () => {
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
      render(); emit();
    };
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
  }

  function editText(block, el) {
    if (readOnly) return;
    if (block.kind === 'table') {
      selectedId = block.id;
      const area = document.createElement('textarea');
      area.className = 'slide-text-edit';
      area.value = block.rows.map((row) => row.join(' | ')).join('\n');
      area.setAttribute('aria-label', 'Edit table — one row per line, cells separated by |. Escape cancels.');
      el.replaceChildren(area);
      area.focus();
      let cancelled = false;
      // RX-B: phone Back cancels the inline edit like Escape,
      // instead of leaving the whole editor with the edit open.
      const armTableBack = () => armInlineEditorBack(area, {
        visible: () => editorVisible(area),
        close: () => {
          cancelled = true;
          refocusBlock = block.id; area.blur();
          showToast({ type: 'info', title: 'Table edit cancelled — the table is as it was' });
        },
      });
      armTableBack();
      area.addEventListener('blur', () => {
        disarmInlineEditorBack(area);
        if (cancelled) { render(); return; }
        const rows = area.value.split('\n').map((line) => line.trim())
          .filter(Boolean)
          .map((line) => line.split('|').map((c) => c.trim()));
        // No silent truncation: over the table limits, the words
        // stay in the editor to shorten — nothing was cut off.
        const tooBig = rows.length > 12
          || rows.some((r) => r.length > 8 || r.some((c) => c.length > 200));
        if (tooBig) {
          showToast({ type: 'info', title: 'That table is too big',
            message: 'A table holds at most 12 rows, 8 cells across, and 200 characters a cell. Shorten it — nothing was cut off or saved yet.' });
          area.focus();
          armTableBack(); // still editing: Back stays armed
          return;
        }
        if (rows.length) {
          const width = Math.max(...rows.map((r) => r.length));
          block.rows = rows.map((r) => [...r, ...Array(width - r.length).fill('')]);
        } else {
          block.rows = [['']]; // clearing the words clears the table
        }
        render(); emit();
      });
      area.addEventListener('pointerdown', (e) => e.stopPropagation());
      area.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') {
          e.preventDefault(); cancelled = true;
          refocusBlock = block.id; area.blur();
          showToast({ type: 'info', title: 'Table edit cancelled — the table is as it was' });
        } else if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
          e.preventDefault(); refocusBlock = block.id; area.blur();
        }
      });
      return;
    }
    if (block.kind !== 'text') return;
    selectedId = block.id;
    const area = document.createElement('textarea');
    area.className = 'slide-text-edit';
    area.value = block.text || '';
    area.setAttribute('aria-label', 'Edit text. Escape cancels.');
    el.replaceChildren(area);
    area.focus();
    const originalText = block.text || '';
    let cancelled = false;
    // Cursor at the end, not select-all: the first keystroke must
    // never wipe the words that were already there.
    area.setSelectionRange(area.value.length, area.value.length);
    area.addEventListener('input', () => { block.text = area.value; emit(); });
    armInlineEditorBack(area, {
      visible: () => editorVisible(area),
      close: () => {
        cancelled = true;
        refocusBlock = block.id; area.blur();
        showToast({ type: 'info', title: 'Edit cancelled — the words are as they were' });
      },
    });
    area.addEventListener('blur', () => {
      disarmInlineEditorBack(area);
      if (cancelled) block.text = originalText;
      render(); emit();
    });
    area.addEventListener('pointerdown', (e) => e.stopPropagation());
    area.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') {
        e.preventDefault(); cancelled = true;
        refocusBlock = block.id; area.blur();
        showToast({ type: 'info', title: 'Edit cancelled — the words are as they were' });
      } else if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
        e.preventDefault(); refocusBlock = block.id; area.blur();
      }
    });
  }

  canvasEl.addEventListener('pointerdown', (e) => {
    if (e.target === canvasEl) { selectedId = null; renderCanvas(); }
  });
  notesEl.addEventListener('input', () => { slide().notes = notesEl.value; emit(); });
  themePicker.addEventListener('change', () => { deck.theme = themePicker.value; render(); emit(); });
  applyLayout.addEventListener('change', () => {
    const texts = slide().blocks.filter((b) => b.kind === 'text');
    const pictures = slide().blocks.filter((b) => b.kind === 'image' || b.kind === 'table');
    const shapes = slide().blocks.filter((b) => b.kind === 'shape');
    // P35-UI28: a layout change rearranges, it never deletes. The
    // first two text blocks fill the layout; every other block —
    // extra words, shapes, pictures, tables — is kept on the slide.
    const kept = [...pictures, ...shapes, ...texts.slice(2)];
    if (applyLayout.value === 'blank') kept.push(...texts.slice(0, 2));
    slide().layout = applyLayout.value;
    slide().blocks = [...layoutBlocks(applyLayout.value,
      texts[0]?.text || '', texts[1]?.text || ''), ...kept];
    selectedId = null;
    render(); emit();
    if (kept.length) {
      showToast({ type: 'info', title: 'Layout changed',
        message: `We kept your other blocks (${kept.length}) on this slide — move or delete any you no longer want.` });
    }
  });

  container.querySelectorAll('[data-act]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const act = btn.dataset.act;
      if (act === 'present') return present();
      if (readOnly) return;
      if (act === 'add-slide' || act === 'duplicate-slide') {
        if (deck.slides.length >= 200) {
          showToast({ type: 'info', title: 'This presentation is full',
            message: 'A presentation holds at most 200 slides.' });
          return;
        }
      }
      if (act === 'add-slide') {
        deck.slides.splice(current + 1, 0, newSlide(layoutPicker.value));
        current += 1; selectedId = null;
      } else if (act === 'duplicate-slide') {
        const copy = JSON.parse(JSON.stringify(slide()));
        copy.id = nextId('s');
        copy.blocks.forEach((b) => { b.id = nextId('b'); });
        deck.slides.splice(current + 1, 0, copy);
        current += 1; selectedId = null;
      } else if (act === 'delete-slide') {
        if (deck.slides.length === 1) {
          showToast({ type: 'info', title: 'A presentation needs at least one slide' });
          return;
        }
        // RAQ-D: capture the slide the confirm names — reading
        // `current` after it deleted a different slide when
        // the slide changed while deciding (block delete, RAP-D).
        const doomedSlide = slide();
        // RAT-D: guard before the confirm — a double-click
        // opened two confirms for one delete.
        if (deleteConfirmOpen) return;
        deleteConfirmOpen = true;
        const approved = await showConfirmDialog({
          title: `Delete slide ${current + 1}?`,
          message: 'This slide, its blocks and its speaker notes will be removed. You can undo straight after deleting.',
          confirmLabel: 'Delete slide',
        });
        deleteConfirmOpen = false;
        if (!approved || destroyed
            || !deck.slides.includes(doomedSlide)
            || deck.slides.length === 1) return;
        focusAfterDelete = 'slide';
        const removedAt = deck.slides.indexOf(doomedSlide);
        const [removedSlide] = deck.slides.splice(removedAt, 1);
        current = clamp(current, 0, deck.slides.length - 1);
        selectedId = null;
        render(); emit();
        showToast({ type: 'success', title: 'Slide deleted',
          action: { label: 'Undo', run: () => {
            // Insert the exact slide back; edits made since the
            // delete are kept, never overwritten by a snapshot.
            // RAS-D: say so when it cannot go back, instead of
            // a silent no-op.
            if (destroyed || deck.slides.length >= 200
                || deck.slides.some((s) => s.id === removedSlide.id)) {
              showToast({ type: 'info', title: 'Slide was not put back',
                message: 'This presentation changed since the delete, so the slide could not be restored.' });
              return;
            }
            deck.slides.splice(Math.min(removedAt, deck.slides.length),
              0, removedSlide);
            current = Math.min(removedAt, deck.slides.length - 1);
            selectedId = null;
            render(); emit();
            showToast({ type: 'success', title: 'Slide is back' });
          } } });
        return;
      } else if (['add-text', 'add-shape', 'add-table'].includes(act)
          && slide().blocks.length >= 100) {
        showToast({ type: 'info', title: 'This slide is full',
          message: 'A slide holds at most 100 blocks. Delete a block first.' });
        return;
      } else if (act === 'add-text') {
        const block = textBlock(30, 42, 40, 14, 'Type here', 24);
        slide().blocks.push(block); selectedId = block.id;
      } else if (act === 'add-shape') {
        const shape = container.querySelector('[data-shape-picker]').value;
        const block = { id: nextId('b'), kind: 'shape', shape,
          x: 38, y: shape === 'line' ? 50 : 38, w: 24, h: shape === 'line' ? 1.2 : 20,
          fill: theme().accent };
        slide().blocks.push(block); selectedId = block.id;
      } else if (act === 'add-table') {
        const block = { id: nextId('b'), kind: 'table', x: 14, y: 28, w: 72, h: 42,
          header: true, size: 18,
          rows: [['Item', 'Detail'], ['', ''], ['', '']] };
        slide().blocks.push(block); selectedId = block.id;
      } else if (act === 'add-picture') {
        container.querySelector('[data-picture-file]').click();
        return;
      } else if (act === 'add-artwork') {
        addArtwork(container.querySelector('[data-artwork-picker]').value);
        return;
      }
      render(); emit();
      // A block you just added is where your hands go next: focus it
      // so Enter edits it and arrows place it, no hunting by Tab.
      if (['add-text', 'add-shape', 'add-table'].includes(act)) {
        restoreCanvasFocus(selectedId);
      }
    });
  });

  async function addArtwork(id) {
    const art = ARTWORK.find((a) => a.id === id);
    if (!art || pictureBusy) return;
    if (slide().blocks.length >= 100) {
      showToast({ type: 'info', title: 'This slide is full',
        message: 'A slide holds at most 100 blocks. Delete a block first.' });
      return;
    }
    // The picture belongs to the slide it was asked for, even if
    // the user moves to another slide while it loads.
    const targetSlideId = slide().id;
    pictureBusy = true;
    const artBtn = container.querySelector('[data-act="add-artwork"]');
    const picBtn = container.querySelector('[data-act="add-picture"]');
    if (artBtn) artBtn.disabled = true;
    if (picBtn) picBtn.disabled = true;
    const done = () => {
      pictureBusy = false;
      if (artBtn && !readOnly) artBtn.disabled = false;
      if (picBtn && !readOnly) picBtn.disabled = false;
    };
    try {
      // Same-origin Sangam artwork, stored in the deck as a picture so
      // PowerPoint/PDF exports embed it like an uploaded photo.
      const width = art.widths.includes(768) ? 768 : art.widths[0];
      const res = await fetch(artworkUrl(id, width));
      if (!res.ok) throw new Error('That artwork could not be loaded.');
      const url = URL.createObjectURL(await res.blob());
      const img = new Image();
      img.onload = () => {
        URL.revokeObjectURL(url);
        done();
        if (destroyed) return;
        const target = deck.slides.find((sl) => sl.id === targetSlideId);
        if (!target) {
          showToast({ type: 'info', title: 'Artwork not added',
            message: 'That slide is gone, so the artwork was not added anywhere.' });
          return;
        }
        // RAP-D: the slide filled to the cap while it loaded —
        // pushing anyway broke the 100-block limit in silence.
        if (target.blocks.length >= 100) {
          showToast({ type: 'info', title: 'Artwork not added',
            message: 'That slide filled up while the artwork loaded, so it was not added anywhere.' });
          return;
        }
        const canvas = document.createElement('canvas');
        canvas.width = img.width; canvas.height = img.height;
        canvas.getContext('2d').drawImage(img, 0, 0);
        const block = { id: nextId('b'), kind: 'image', x: 58, y: 18,
          w: 36, h: 56, src: canvas.toDataURL('image/jpeg', 0.85),
          alt: art.label };
        target.blocks.push(block);
        if (target === slide()) selectedId = block.id;
        render(); emit();
        // RAO-D: landing on a slide the person has left was
        // silent — nothing on screen changed, yet the deck
        // (and its exports) gained the artwork.
        if (target !== slide()) {
          showToast({ type: 'info',
            title: `Artwork added to slide ${deck.slides.indexOf(target) + 1}`,
            message: 'You had moved to another slide while it loaded.' });
        }
      };
      img.onerror = () => {
        URL.revokeObjectURL(url);
        done();
        showToast({ type: 'error', title: 'That artwork could not be read' });
      };
      img.src = url;
    } catch {
      done();
      showToast({ type: 'error', title: 'That artwork could not be added' });
    }
  }

  container.querySelector('[data-picture-file]').addEventListener('change', (event) => {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (!file || pictureBusy) return;
    if (slide().blocks.length >= 100) {
      showToast({ type: 'info', title: 'This slide is full',
        message: 'A slide holds at most 100 blocks. Delete a block first.' });
      return;
    }
    const targetSlideId = slide().id;
    pictureBusy = true;
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => {
      URL.revokeObjectURL(url);
      pictureBusy = false;
      if (destroyed) return;
      const target = deck.slides.find((sl) => sl.id === targetSlideId);
      if (!target) {
        showToast({ type: 'info', title: 'Picture not added',
          message: 'That slide is gone, so the picture was not added anywhere.' });
        return;
      }
      if (target.blocks.length >= 100) {
        showToast({ type: 'info', title: 'Picture not added',
          message: 'That slide filled up while the picture loaded, so it was not added anywhere.' });
        return;
      }
      // Resize in the browser so decks stay small enough to save/export.
      const scale = Math.min(1, 1280 / Math.max(img.width, img.height));
      const canvas = document.createElement('canvas');
      canvas.width = Math.max(1, Math.round(img.width * scale));
      canvas.height = Math.max(1, Math.round(img.height * scale));
      canvas.getContext('2d').drawImage(img, 0, 0, canvas.width, canvas.height);
      const src = canvas.toDataURL('image/jpeg', 0.85);
      const block = { id: nextId('b'), kind: 'image', x: 62, y: 24, w: 32, h: 42,
        src, alt: file.name.replace(/\.[^.]+$/, '') };
      target.blocks.push(block);
      if (target === slide()) selectedId = block.id;
      render(); emit();
      if (target !== slide()) {
        showToast({ type: 'info',
          title: `Picture added to slide ${deck.slides.indexOf(target) + 1}`,
          message: 'You had moved to another slide while it loaded.' });
      }
    };
    img.onerror = () => {
      URL.revokeObjectURL(url);
      pictureBusy = false;
      showToast({ type: 'error', title: 'That picture could not be read' });
    };
    img.src = url;
  });

  toolsEl.querySelectorAll('[data-bact]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const block = selected();
      if (!block || readOnly) return;
      const act = btn.dataset.bact;
      if (act === 'smaller') block.size = clamp((block.size || 20) - 2, 10, 96);
      else if (act === 'bigger') block.size = clamp((block.size || 20) + 2, 10, 96);
      else if (act === 'bold') block.bold = !block.bold;
      else if (act === 'align') {
        block.align = block.align === 'left' ? 'center'
          : block.align === 'center' ? 'right' : 'left';
      } else if (act === 'forward') {
        slide().blocks = [...slide().blocks.filter((b) => b.id !== block.id), block];
      } else if (act === 'duplicate') {
        if (slide().blocks.length >= 100) {
          showToast({ type: 'info', title: 'This slide is full',
            message: 'A slide holds at most 100 blocks. Delete a block first.' });
          return;
        }
        const copy = JSON.parse(JSON.stringify(block));
        copy.id = nextId('b');
        copy.x = clamp(copy.x + 3, 0, 100 - copy.w);
        copy.y = clamp(copy.y + 3, 0, 100 - copy.h);
        slide().blocks.push(copy); selectedId = copy.id;
      } else if (act === 'add-row' && block.kind === 'table') {
        if (block.rows.length < 12) block.rows.push(block.rows[0].map(() => ''));
        else showToast({ type: 'info', title: 'A table holds at most 12 rows' });
      } else if (act === 'add-column' && block.kind === 'table') {
        if (block.rows[0].length < 8) block.rows.forEach((row) => row.push(''));
        else showToast({ type: 'info', title: 'A table holds at most 8 cells across' });
      } else if (act === 'remove-row' && block.kind === 'table') {
        if (block.rows.length > 1) block.rows.pop();
        else showToast({ type: 'info', title: 'A table needs at least one row — delete the block to remove it' });
      } else if (act === 'remove-column' && block.kind === 'table') {
        if (block.rows[0].length > 1) block.rows.forEach((row) => row.pop());
        else showToast({ type: 'info', title: 'A table needs at least one cell across — delete the block to remove it' });
      } else if (act === 'reset-crop' && block.kind === 'image') {
        delete block.crop;
      } else if (act === 'delete') {
        // RAP-D: read the owning slide before the confirm — a
        // slide change meanwhile deleted nothing yet said
        // "Block deleted", and Undo copied it elsewhere.
        const ownerSlide = slide();
        if (deleteConfirmOpen) return; // RAT-D, as delete-slide.
        deleteConfirmOpen = true;
        const approved = await showConfirmDialog({
          title: 'Delete this block?',
          message: 'This block will be removed from the slide. You can undo straight after deleting.',
          confirmLabel: 'Delete block',
        });
        deleteConfirmOpen = false;
        if (!approved || destroyed
            || !ownerSlide.blocks.includes(block)) return;
        const removedAt = ownerSlide.blocks.indexOf(block);
        ownerSlide.blocks = ownerSlide.blocks.filter((b) => b.id !== block.id);
        selectedId = null;
        focusAfterDelete = 'block';
        render(); emit();
        showToast({ type: 'success', title: 'Block deleted',
          action: { label: 'Undo', run: () => {
            // RAS-D: name a restore that cannot happen.
            if (destroyed || ownerSlide.blocks.length >= 100
                || ownerSlide.blocks.some((b) => b.id === block.id)
                || !deck.slides.includes(ownerSlide)) {
              showToast({ type: 'info', title: 'Block was not put back',
                message: 'This slide changed since the delete, so the block could not be restored.' });
              return;
            }
            ownerSlide.blocks.splice(
              Math.min(removedAt, ownerSlide.blocks.length), 0, block);
            if (slide() === ownerSlide) selectedId = block.id;
            render(); emit();
            showToast({ type: 'success', title: 'Block is back' });
          } } });
        return;
      }
      render(); emit();
    });
  });
  toolsEl.querySelectorAll('[data-crop]').forEach((input) => {
    input.addEventListener('input', () => {
      const block = selected();
      if (!block || block.kind !== 'image' || readOnly) return;
      const crop = { l: 0, t: 0, r: 0, b: 0, ...(block.crop || {}) };
      crop[input.dataset.crop] = Number(input.value) / 100;
      // Keep a visible slice: opposite edges never meet.
      if (crop.l + crop.r > 0.9) crop[input.dataset.crop] = 0.9 - (input.dataset.crop === 'l' ? crop.r : crop.l);
      if (crop.t + crop.b > 0.9) crop[input.dataset.crop] = 0.9 - (input.dataset.crop === 't' ? crop.b : crop.t);
      if (crop.l || crop.t || crop.r || crop.b) block.crop = crop;
      else delete block.crop;
      renderCanvas(); emit();
    });
  });
  toolsEl.querySelector('[data-block-colour]').addEventListener('input', (e) => {
    const block = selected();
    if (!block || readOnly) return;
    if (block.kind === 'shape') block.fill = e.target.value;
    else if (block.kind === 'text') block.color = e.target.value;
    renderCanvas(); emit();
  });

  function present() {
    if (presenting) return;
    presenting = true;
    let index = current;
    const restoreFocus = document.activeElement;
    const overlay = document.createElement('div');
    overlay.className = 'slide-present';
    overlay.setAttribute('role', 'dialog');
    overlay.setAttribute('aria-modal', 'true');
    overlay.setAttribute('aria-label', 'Presenting. Arrow keys move between slides, Escape stops.');
    overlay.tabIndex = 0;
    const stage = document.createElement('div');
    stage.className = 'slide-present-stage';
    const bar = document.createElement('div');
    bar.className = 'slide-present-bar';
    bar.innerHTML = `<button type="button" class="btn-secondary btn-sm" data-p="prev">Previous</button>
      <span data-p-count role="status"></span>
      <button type="button" class="btn-secondary btn-sm" data-p="next">Next</button>
      <button type="button" class="btn-secondary btn-sm" data-p="stop">Stop presenting</button>`;
    overlay.append(stage, bar);
    document.body.append(overlay);
    const draw = () => {
      stage.style.setProperty('background', theme().bg);
      stage.innerHTML = slideHtml(deck.slides[index], theme());
      bar.querySelector('[data-p-count]').textContent =
        `Slide ${index + 1} of ${deck.slides.length}`;
    };
    const go = (next) => { index = clamp(next, 0, deck.slides.length - 1); draw(); };
    const stop = () => {
      if (!presenting) return;
      presenting = false;
      popOverlayHistory(stop);
      document.removeEventListener('keydown', onKey, true);
      overlay.remove();
      if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
      current = index;
      if (!destroyed) render();
      // Focus returns to Present instead of dropping to the page top.
      const back = restoreFocus?.isConnected ? restoreFocus
        : container.querySelector('[data-act="present"]');
      back?.focus?.();
    };
    const onKey = (e) => {
      if (e.key === 'Tab') {
        // Modal: Tab cycles the overlay and its bar, never the page behind.
        const stops = [overlay, ...bar.querySelectorAll('button')];
        const at = stops.indexOf(document.activeElement);
        e.preventDefault();
        const next = e.shiftKey
          ? stops[(at <= 0 ? stops.length : at) - 1]
          : stops[(at + 1) % stops.length];
        next.focus();
      }
      else if (['ArrowRight', 'ArrowDown', 'PageDown', ' '].includes(e.key)) { e.preventDefault(); go(index + 1); }
      else if (['ArrowLeft', 'ArrowUp', 'PageUp'].includes(e.key)) { e.preventDefault(); go(index - 1); }
      else if (e.key === 'Home') go(0);
      else if (e.key === 'End') go(deck.slides.length - 1);
      else if (e.key === 'Escape') stop();
    };
    document.addEventListener('keydown', onKey, true);
    stage.addEventListener('click', () => go(index + 1));
    bar.querySelector('[data-p="prev"]').addEventListener('click', () => go(index - 1));
    bar.querySelector('[data-p="next"]').addEventListener('click', () => go(index + 1));
    bar.querySelector('[data-p="stop"]').addEventListener('click', stop);
    draw();
    pushOverlayHistory(stop);
    overlay.focus();
    // Fullscreen is a nicety; presenting works without it.
    overlay.requestFullscreen?.().catch(() => {});
  }

  render();
  return {
    getContent: () => JSON.stringify(deck),
    destroy: () => { destroyed = true; container.innerHTML = ''; },
  };
}
