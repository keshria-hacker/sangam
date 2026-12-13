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
import { ARTWORK, artworkUrl } from '../../shared/artwork.js';

const THEMES = {
  paper: { label: 'Paper', bg: '#F3EDE0', ink: '#262019', accent: '#8A4B12' },
  chalk: { label: 'Chalkboard', bg: '#1C1A17', ink: '#EFE7D8', accent: '#DFA66B' },
  plain: { label: 'Plain white', bg: '#FFFFFF', ink: '#1A1A1A', accent: '#8A4B12' },
};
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
  const slides = [];
  for (const part of text.split(/^\s*---\s*$/m)) {
    let head = '';
    const points = [];
    for (const line of part.split('\n')) {
      const s = line.trim();
      if (s.startsWith('#') && !head) head = s.replace(/^#+\s*/, '');
      else if (/^[-*+]\s+/.test(s)) points.push(`• ${s.replace(/^[-*+]\s+(\[[ xX]\]\s+)?/, '')}`);
      else if (s) points.push(s);
    }
    if (head || points.length) {
      const layout = slides.length === 0 && !points.length ? 'title' : 'title-points';
      slides.push({ id: nextId('s'), layout, notes: '',
        blocks: layoutBlocks(layout, head, points.join('\n')) });
    }
  }
  if (!slides.length) slides.push(newSlide('title'));
  return { sangam_slides: 1, theme: 'paper', slides };
}

function blockHtml(block, theme) {
  const style = `left:${block.x}%;top:${block.y}%;width:${block.w}%;height:${block.h}%`;
  if (block.kind === 'shape') {
    const radius = block.shape === 'ellipse' ? '50%' : '2px';
    return `<div class="slide-block slide-shape" data-block="${block.id}" style="${style};background:${escapeHtml(block.fill || theme.accent)};border-radius:${radius}" aria-label="Shape"></div>`;
  }
  if (block.kind === 'image') {
    return `<div class="slide-block" data-block="${block.id}" style="${style}"><img class="slide-picture" src="${escapeHtml(block.src || '')}" alt="${escapeHtml(block.alt || 'Picture')}" draggable="false"></div>`;
  }
  const size = `${(block.size || 20) / 12.8}cqw`;
  return `<div class="slide-block slide-text" data-block="${block.id}" style="${style};font-size:${size};font-weight:${block.bold ? '700' : '400'};text-align:${block.align || 'left'};color:${escapeHtml(block.color || theme.ink)}">${escapeHtml(block.text || '')}</div>`;
}

function slideHtml(slide, theme) {
  return slide.blocks.map((b) => blockHtml(b, theme)).join('');
}

export function mountSlideEditor(container, { content = '', readOnly = false, onChange = () => {} } = {}) {
  const deck = parseDeckContent(content);
  let current = 0;
  let selectedId = null;
  let destroyed = false;

  container.innerHTML = `
    <div class="slide-editor">
      <div class="slide-toolbar" role="toolbar" aria-label="Slide tools">
        <label class="settings-hint">New slide
          <select class="provider-key-input" data-layout-picker ${readOnly ? 'disabled' : ''}>
            ${LAYOUTS.map(([v, l]) => `<option value="${v}">${l}</option>`).join('')}
          </select></label>
        <button type="button" class="btn-secondary btn-sm" data-act="add-slide" ${readOnly ? 'disabled' : ''}><i class="fa-solid fa-plus" aria-hidden="true"></i> Add slide</button>
        <button type="button" class="btn-secondary btn-sm" data-act="duplicate-slide" ${readOnly ? 'disabled' : ''}>Duplicate slide</button>
        <button type="button" class="btn-secondary btn-sm" data-act="delete-slide" ${readOnly ? 'disabled' : ''}>Delete slide</button>
        <span class="slide-toolbar-sep" aria-hidden="true"></span>
        <button type="button" class="btn-secondary btn-sm" data-act="add-text" ${readOnly ? 'disabled' : ''}><i class="fa-solid fa-font" aria-hidden="true"></i> Add text</button>
        <button type="button" class="btn-secondary btn-sm" data-act="add-picture" ${readOnly ? 'disabled' : ''}><i class="fa-solid fa-image" aria-hidden="true"></i> Add picture</button>
        <label class="settings-hint">Sangam artwork
          <select class="provider-key-input" data-artwork-picker ${readOnly ? 'disabled' : ''}>
            ${ARTWORK.map((a) => `<option value="${a.id}">${escapeHtml(a.label)}</option>`).join('')}
          </select></label>
        <button type="button" class="btn-secondary btn-sm" data-act="add-artwork" ${readOnly ? 'disabled' : ''}>Add artwork</button>
        <label class="settings-hint">Shape
          <select class="provider-key-input" data-shape-picker ${readOnly ? 'disabled' : ''}>
            <option value="rect">Rectangle</option><option value="ellipse">Ellipse</option><option value="line">Line</option>
          </select></label>
        <button type="button" class="btn-secondary btn-sm" data-act="add-shape" ${readOnly ? 'disabled' : ''}>Add shape</button>
        <span class="slide-toolbar-sep" aria-hidden="true"></span>
        <label class="settings-hint">Look
          <select class="provider-key-input" data-theme-picker ${readOnly ? 'disabled' : ''}>
            ${Object.entries(THEMES).map(([v, t]) => `<option value="${v}">${t.label}</option>`).join('')}
          </select></label>
        <label class="settings-hint">Layout
          <select class="provider-key-input" data-apply-layout ${readOnly ? 'disabled' : ''}>
            ${LAYOUTS.map(([v, l]) => `<option value="${v}">${l}</option>`).join('')}
          </select></label>
        <button type="button" class="btn-primary btn-sm" data-act="present"><i class="fa-solid fa-play" aria-hidden="true"></i> Present</button>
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
      </div>
      <div class="slide-workspace">
        <ol class="slide-list" aria-label="Slides — drag to reorder"></ol>
        <div class="slide-stage">
          <div class="slide-canvas" aria-label="Slide canvas. Drag blocks to move them; double-click text to type."></div>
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

  function renderList() {
    listEl.innerHTML = deck.slides.map((s, i) => `
      <li class="slide-thumb${i === current ? ' selected' : ''}" draggable="${readOnly ? 'false' : 'true'}"
          data-index="${i}" tabindex="0" aria-label="Slide ${i + 1}${i === current ? ', current' : ''}. Drag to reorder, or use the arrow buttons.">
        <span class="slide-thumb-num">${i + 1}</span>
        <span class="slide-thumb-stage" style="background:${theme().bg}">${slideHtml(s, theme())}</span>
        <span class="slide-thumb-move">
          <button type="button" data-move="-1" aria-label="Move slide ${i + 1} up" ${readOnly || i === 0 ? 'disabled' : ''}><i class="fa-solid fa-arrow-up" aria-hidden="true"></i></button>
          <button type="button" data-move="1" aria-label="Move slide ${i + 1} down" ${readOnly || i === deck.slides.length - 1 ? 'disabled' : ''}><i class="fa-solid fa-arrow-down" aria-hidden="true"></i></button>
        </span>
      </li>`).join('');
    listEl.querySelectorAll('.slide-thumb').forEach((el) => {
      const i = Number(el.dataset.index);
      el.addEventListener('click', (e) => {
        if (e.target.closest('[data-move]')) return;
        current = i; selectedId = null; render();
      });
      el.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); current = i; selectedId = null; render(); }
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
  }

  function moveSlide(from, to) {
    if (readOnly || from === to || from < 0 || to < 0
        || from >= deck.slides.length || to >= deck.slides.length) return;
    const [moved] = deck.slides.splice(from, 1);
    deck.slides.splice(to, 0, moved);
    current = to;
    render(); emit();
  }

  function renderCanvas() {
    canvasEl.style.setProperty('background', theme().bg);
    canvasEl.innerHTML = slideHtml(slide(), theme())
      + (selected() && !readOnly
        ? `<div class="slide-resize" data-resize aria-label="Drag to resize"></div>` : '');
    canvasEl.querySelectorAll('[data-block]').forEach((el) => {
      const block = slide().blocks.find((b) => b.id === el.dataset.block);
      if (!block) return;
      if (block.id === selectedId) el.classList.add('selected');
      el.addEventListener('pointerdown', (e) => startDrag(e, block, el));
      el.addEventListener('dblclick', () => editText(block, el));
    });
    const handle = canvasEl.querySelector('[data-resize]');
    if (handle && selected()) {
      const b = selected();
      handle.style.setProperty('left', `${b.x + b.w}%`);
      handle.style.setProperty('top', `${b.y + b.h}%`);
      handle.addEventListener('pointerdown', (e) => startResize(e, b));
    }
    notesEl.value = slide().notes || '';
    countEl.textContent = `Slide ${current + 1} of ${deck.slides.length}`
      + (readOnly ? ' — read-only version' : ' — drag blocks to move, double-click text to type');
    applyLayout.value = slide().layout || 'blank';
    renderBlockTools();
  }

  function renderBlockTools() {
    const block = selected();
    toolsEl.hidden = !block || readOnly;
    if (!block) return;
    toolsEl.querySelector('[data-block-kind]').textContent =
      block.kind === 'text' ? 'Text block' : block.kind === 'image' ? 'Picture' : 'Shape';
    toolsEl.querySelectorAll('[data-bact]').forEach((btn) => {
      const textOnly = ['smaller', 'bigger', 'bold', 'align'].includes(btn.dataset.bact);
      btn.disabled = textOnly && block.kind !== 'text';
    });
    const colour = toolsEl.querySelector('[data-block-colour]');
    colour.value = block.kind === 'shape' ? (block.fill || '#8A4B12')
      : (block.color || theme().ink);
    colour.disabled = block.kind === 'image';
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
      const live = canvasEl.querySelector(`[data-block="${block.id}"]`);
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
      const live = canvasEl.querySelector(`[data-block="${block.id}"]`);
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
    if (readOnly || block.kind !== 'text') return;
    selectedId = block.id;
    const area = document.createElement('textarea');
    area.className = 'slide-text-edit';
    area.value = block.text || '';
    area.setAttribute('aria-label', 'Edit text');
    el.replaceChildren(area);
    area.focus(); area.select();
    area.addEventListener('input', () => { block.text = area.value; emit(); });
    area.addEventListener('blur', () => { render(); emit(); });
    area.addEventListener('pointerdown', (e) => e.stopPropagation());
  }

  canvasEl.addEventListener('pointerdown', (e) => {
    if (e.target === canvasEl) { selectedId = null; renderCanvas(); }
  });
  notesEl.addEventListener('input', () => { slide().notes = notesEl.value; emit(); });
  themePicker.addEventListener('change', () => { deck.theme = themePicker.value; render(); emit(); });
  applyLayout.addEventListener('change', () => {
    const texts = slide().blocks.filter((b) => b.kind === 'text');
    const pictures = slide().blocks.filter((b) => b.kind === 'image');
    slide().layout = applyLayout.value;
    slide().blocks = [...layoutBlocks(applyLayout.value,
      texts[0]?.text || '', texts[1]?.text || ''), ...pictures];
    selectedId = null;
    render(); emit();
  });

  container.querySelectorAll('[data-act]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const act = btn.dataset.act;
      if (act === 'present') return present();
      if (readOnly) return;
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
        deck.slides.splice(current, 1);
        current = clamp(current, 0, deck.slides.length - 1);
        selectedId = null;
      } else if (act === 'add-text') {
        const block = textBlock(30, 42, 40, 14, 'Type here', 24);
        slide().blocks.push(block); selectedId = block.id;
      } else if (act === 'add-shape') {
        const shape = container.querySelector('[data-shape-picker]').value;
        const block = { id: nextId('b'), kind: 'shape', shape,
          x: 38, y: shape === 'line' ? 50 : 38, w: 24, h: shape === 'line' ? 1.2 : 20,
          fill: theme().accent };
        slide().blocks.push(block); selectedId = block.id;
      } else if (act === 'add-picture') {
        container.querySelector('[data-picture-file]').click();
        return;
      } else if (act === 'add-artwork') {
        addArtwork(container.querySelector('[data-artwork-picker]').value);
        return;
      }
      render(); emit();
    });
  });

  async function addArtwork(id) {
    const art = ARTWORK.find((a) => a.id === id);
    if (!art) return;
    try {
      // Same-origin Sangam artwork, stored in the deck as a picture so
      // PowerPoint/PDF exports embed it like an uploaded photo.
      const width = art.widths.includes(768) ? 768 : art.widths[0];
      const res = await fetch(artworkUrl(id, width));
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const url = URL.createObjectURL(await res.blob());
      const img = new Image();
      img.onload = () => {
        URL.revokeObjectURL(url);
        const canvas = document.createElement('canvas');
        canvas.width = img.width; canvas.height = img.height;
        canvas.getContext('2d').drawImage(img, 0, 0);
        const block = { id: nextId('b'), kind: 'image', x: 58, y: 18,
          w: 36, h: 56, src: canvas.toDataURL('image/jpeg', 0.85),
          alt: art.label };
        slide().blocks.push(block); selectedId = block.id;
        render(); emit();
      };
      img.onerror = () => {
        URL.revokeObjectURL(url);
        showToast({ type: 'error', title: 'That artwork could not be read' });
      };
      img.src = url;
    } catch {
      showToast({ type: 'error', title: 'That artwork could not be added' });
    }
  }

  container.querySelector('[data-picture-file]').addEventListener('change', (event) => {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (!file) return;
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => {
      URL.revokeObjectURL(url);
      // Resize in the browser so decks stay small enough to save/export.
      const scale = Math.min(1, 1280 / Math.max(img.width, img.height));
      const canvas = document.createElement('canvas');
      canvas.width = Math.max(1, Math.round(img.width * scale));
      canvas.height = Math.max(1, Math.round(img.height * scale));
      canvas.getContext('2d').drawImage(img, 0, 0, canvas.width, canvas.height);
      const src = canvas.toDataURL('image/jpeg', 0.85);
      const block = { id: nextId('b'), kind: 'image', x: 62, y: 24, w: 32, h: 42,
        src, alt: file.name.replace(/\.[^.]+$/, '') };
      slide().blocks.push(block); selectedId = block.id;
      render(); emit();
    };
    img.onerror = () => {
      URL.revokeObjectURL(url);
      showToast({ type: 'error', title: 'That picture could not be read' });
    };
    img.src = url;
  });

  toolsEl.querySelectorAll('[data-bact]').forEach((btn) => {
    btn.addEventListener('click', () => {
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
        const copy = JSON.parse(JSON.stringify(block));
        copy.id = nextId('b');
        copy.x = clamp(copy.x + 3, 0, 100 - copy.w);
        copy.y = clamp(copy.y + 3, 0, 100 - copy.h);
        slide().blocks.push(copy); selectedId = copy.id;
      } else if (act === 'delete') {
        slide().blocks = slide().blocks.filter((b) => b.id !== block.id);
        selectedId = null;
      }
      render(); emit();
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
    let index = current;
    const overlay = document.createElement('div');
    overlay.className = 'slide-present';
    overlay.setAttribute('role', 'dialog');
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
      document.removeEventListener('keydown', onKey, true);
      overlay.remove();
      if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
      current = index;
      if (!destroyed) render();
    };
    const onKey = (e) => {
      if (['ArrowRight', 'ArrowDown', 'PageDown', ' '].includes(e.key)) { e.preventDefault(); go(index + 1); }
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
