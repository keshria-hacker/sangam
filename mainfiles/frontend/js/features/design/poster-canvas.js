/**
 * Poster canvas — Create > Poster (Phase 10, P10-DESIGN).
 *
 * Make a poster by hand, no AI needed: pick a size (poster/social/
 * print, or your own), add text, shapes and pictures (your files or
 * Sangam's chalk artwork), drag/resize/turn layers, reorder them,
 * undo/redo, save (a `poster` artifact — owner-scoped and versioned,
 * like documents), and download PNG, JPG or SVG at 1x/2x/3x. Starter
 * layouts (festival, birthday, announcement, event, sale, quote,
 * minimal) mirror backend/poster_design.py starter_layout_design().
 * Rendering for export is
 * the backend's job (`/posters/export-png|svg`), so the file you
 * download is the design you saved, not a screenshot.
 *
 * Colours and fonts start from the live theme tokens (paper, ink,
 * marigold accent, Sora/Inter/JetBrains Mono) but are stored as
 * concrete values in the design: changing the app theme later must
 * not silently recolour a finished poster.
 */
import {
  apiDelete, apiFetch, apiGet, apiPost, apiPostForm, apiPut, getApiBaseUrl,
} from '../../shared/http.js';
import { downloadBlob } from '../../shared/downloads.js';
import { showToast } from '../../shared/toast.js';
import { escapeHtml, setWorkspaceDraftStatus, syncRovingTabStops } from '../../shared/utils.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { ARTWORK, artworkUrl } from '../../shared/artwork.js';
import { contrastRatio, parseColorToRgb } from '../../shared/theme_tokens.js';
import {
  saveExtraDraft, wireAllDetailsBack, wireDetailsBack, wireExtraDraft,
  wireFormDraft,
} from '../../shared/inline_editor_back.js';


const PRESETS = [
  { id: 'instagram-square', label: 'Instagram post (square) — 1080 × 1080', width: 1080, height: 1080 },
  { id: 'instagram-portrait', label: 'Instagram post (portrait) — 1080 × 1350', width: 1080, height: 1350 },
  { id: 'story', label: 'Story / status (tall) — 1080 × 1920', width: 1080, height: 1920 },
  { id: 'facebook-post', label: 'Facebook / link post (wide) — 1200 × 630', width: 1200, height: 630 },
  { id: 'presentation', label: 'Presentation slide (16:9) — 1920 × 1080', width: 1920, height: 1080 },
  { id: 'a4-poster', label: 'A4 poster (print) — 1240 × 1754', width: 1240, height: 1754 },
  { id: 'a5-flyer', label: 'A5 flyer (print) — 874 × 1240', width: 874, height: 1240 },
];

// 'Sangam Devanagari' faces are vendored (fonts.css, unicode-range
// lazy) so Hindi words render the same here and in PNG/JPG export
// on any device, no system font needed (P12-DESIGN).
const FONTS = [
  { id: 'display', label: 'Heading (Sora)', css: "'Sora', 'Sangam Devanagari', ui-sans-serif, system-ui, sans-serif" },
  { id: 'body', label: 'Body (Inter)', css: "'Inter', 'Sangam Devanagari', ui-sans-serif, system-ui, sans-serif" },
  { id: 'serif', label: 'Serif', css: "'Sangam Serif', 'Sangam Serif Devanagari', Georgia, serif" },
  { id: 'mono', label: 'Mono (JetBrains Mono)', css: "'JetBrains Mono', 'Sangam Devanagari', ui-monospace, monospace" },
];

const IMAGE_EXTENSIONS = new Set(['png', 'jpg', 'jpeg', 'gif', 'webp']);

// P35-UI28: validation marks and focuses the blamed field (the
// toast/status words stay); typing or picking clears it.
function markInvalid(field) {
  if (!field) return;
  field.setAttribute('aria-invalid', 'true');
  const clear = () => field.removeAttribute('aria-invalid');
  field.addEventListener('input', clear, { once: true });
  field.addEventListener('change', clear, { once: true });
  field.focus();
  field.select?.();
}

// A saved poster whose stored design is damaged must not crash the
// editor over the page already on screen.
function isUsableDesign(value) {
  return Boolean(value) && Number.isFinite(value.width)
    && Number.isFinite(value.height) && value.width > 0 && value.height > 0
    && Array.isArray(value.layers)
    && value.layers.every((l) => l && typeof l.id === 'string'
      && ['text', 'shape', 'image'].includes(l.type));
}


// FIX7-SEC: a poster design is artifact JSON (model-made or
// imported) and layer fields land inside style="..." attributes.
// Only plain colour tokens, allowlisted keywords and finite
// numbers may pass; anything else falls back instead of breaking
// out of the attribute into an event handler.
function safePosterColour(value, fallback) {
  return typeof value === 'string'
    && /^#[0-9a-fA-F]{3,8}$/.test(value.trim()) ? value.trim() : fallback;
}
function safePosterNumber(value, fallback) {
  const number = Number(value);
  return Number.isFinite(number) ? number : fallback;
}

// FIX46-H (colour-readability reference mechanism): plain verdict
// for word colour on the page colour, WCAG ratios. A shape/photo
// under the words is not measured — the words say "page colour".
function posterTextReadability(colour, background) {
  if (!background) {
    return 'Page has no background, so how readable these words are '
      + 'depends on where you place the poster.';
  }
  const fg = parseColorToRgb(safePosterColour(colour, ''));
  const bg = parseColorToRgb(safePosterColour(background, ''));
  if (!fg || !bg) return '';
  const ratio = contrastRatio(fg.slice(0, 3), bg.slice(0, 3));
  const shown = `${ratio.toFixed(1)}:1`;
  if (ratio >= 4.5) return `Readable on the page colour (${shown}).`;
  if (ratio >= 3) {
    return `Only readable as large words on the page colour (${shown}) `
      + '— small words will be hard to read.';
  }
  return `Too faint on the page colour (${shown}) — pick a darker or `
    + 'lighter word colour.';
}

function tokenColour(name, fallback) {
  const raw = getComputedStyle(document.documentElement)
    .getPropertyValue(name).trim();
  if (/^#[0-9a-fA-F]{6}$/.test(raw)) return raw.toUpperCase();
  const rgb = raw.match(/^rgba?\((\d+),\s*(\d+),\s*(\d+)/);
  if (rgb) {
    return `#${rgb.slice(1).map((n) => Number(n).toString(16).padStart(2, '0')).join('')}`.toUpperCase();
  }
  return fallback;
}

function palette() {
  return [
    ['Paper', tokenColour('--bg-base', '#F3EDE0')],
    ['Surface', tokenColour('--bg-surface', '#FBF7EC')],
    ['Ink', tokenColour('--text-primary', '#262019')],
    ['Soft ink', tokenColour('--text-secondary', '#5C5245')],
    ['Marigold', tokenColour('--accent', '#8A4B12')],
    ['Leaf', tokenColour('--success', '#3E6B34')],
    ['Turmeric', tokenColour('--warning', '#9A6B12')],
    ['Brick', tokenColour('--danger', '#9C3B2E')],
    ['River', tokenColour('--info', '#2F5D7C')],
    ['White', '#FFFFFF'],
    ['Black', '#111111'],
  ];
}

let layerSeq = 0;
const newLayerId = () => `layer-${Date.now().toString(36)}-${(layerSeq += 1)}`;
const round = (n) => Math.round(n * 100) / 100;

function blankDesign(preset = PRESETS[1]) {
  return {
    version: 1, width: preset.width, height: preset.height,
    background: tokenColour('--bg-base', '#F3EDE0'), layers: [],
  };
}

function starterDesign(kind, preset) {
  const design = blankDesign(preset);
  const { width: w, height: h } = design;
  const ink = tokenColour('--text-primary', '#262019');
  const accent = tokenColour('--accent', '#8A4B12');
  const paper = design.background;
  const text = (name, value, x, y, tw, th, size, extra = {}) => ({
    id: newLayerId(), type: 'text', name, x, y, w: tw, h: th, rotation: 0,
    opacity: 1, hidden: false, text: value, font: 'display',
    font_size: size, bold: false, italic: false, align: 'center',
    color: ink, line_height: 1.2, ...extra,
  });
  const shape = (name, shapeKind, x, y, sw, sh, fill, extra = {}) => ({
    id: newLayerId(), type: 'shape', name, shape: shapeKind, x, y, w: sw,
    h: sh, rotation: 0, opacity: 1, hidden: false, fill, stroke: null,
    stroke_width: 0, radius: 0, ...extra,
  });
  const artwork = (name, artworkId, x, y, aw, ah, extra = {}) => ({
    id: newLayerId(), type: 'image', name, x, y, w: aw, h: ah, rotation: 0,
    opacity: 1, hidden: false,
    source: { kind: 'artwork', artwork_id: artworkId }, fit: 'cover',
    radius: 0, ...extra,
  });
  const soft = tokenColour('--text-secondary', '#5C5245');
  const brick = tokenColour('--danger', '#9C3B2E');
  if (kind === 'festival') {
    design.layers = [
      artwork('Artwork', 'scene-marigold-bells', 0, 0, w, h * 0.42),
      text('Kicker', 'WITH WARM WISHES', w * 0.1, h * 0.47, w * 0.8, h * 0.06,
        Math.round(w * 0.034), { font: 'body', bold: true, color: accent }),
      text('Title', 'Happy Diwali', w * 0.08, h * 0.54, w * 0.84, h * 0.16,
        Math.round(w * 0.1), { bold: true }),
      shape('Rule', 'line', w * 0.44, h * 0.715, w * 0.12,
        Math.max(4, w * 0.005), accent),
      text('Details', 'May your home fill with light,\nhealth and happiness.',
        w * 0.12, h * 0.76, w * 0.76, h * 0.14, Math.round(w * 0.038),
        { font: 'body', line_height: 1.45, color: soft }),
    ];
  } else if (kind === 'birthday') {
    design.layers = [
      artwork('Artwork', 'scene-lotus-dawn', w * 0.22, h * 0.07,
        w * 0.56, h * 0.32, { radius: Math.round(w * 0.04) }),
      text('Title', 'Happy birthday!', w * 0.08, h * 0.45, w * 0.84, h * 0.16,
        Math.round(w * 0.095), { bold: true }),
      shape('Rule', 'line', w * 0.44, h * 0.625, w * 0.12,
        Math.max(4, w * 0.005), accent),
      text('Details', 'Wishing you a year as bright\nas you make every day.',
        w * 0.12, h * 0.67, w * 0.76, h * 0.14, Math.round(w * 0.038),
        { font: 'body', line_height: 1.45, color: soft }),
      text('Sign-off', 'With love, from all of us', w * 0.15, h * 0.86,
        w * 0.7, h * 0.07, Math.round(w * 0.034),
        { font: 'serif', italic: true, color: accent }),
    ];
  } else if (kind === 'sale') {
    const badge = Math.min(w * 0.22, h * 0.26);
    design.layers = [
      shape('Top band', 'rect', 0, 0, w, h * 0.15, accent),
      text('Kicker', 'LIMITED TIME', w * 0.1, h * 0.04, w * 0.8, h * 0.07,
        Math.round(w * 0.04), { color: paper, bold: true, font: 'body' }),
      text('Title', 'Half price', w * 0.08, h * 0.24, w * 0.84, h * 0.2,
        Math.round(w * 0.14), { bold: true }),
      text('Details', 'Everything in the shop,\nthis weekend only.',
        w * 0.12, h * 0.47, w * 0.76, h * 0.15, Math.round(w * 0.042),
        { font: 'body', line_height: 1.45, color: soft }),
      shape('Badge', 'ellipse', (w - badge) / 2, h * 0.66, badge, badge, brick),
      text('Badge text', '50%\noff', (w - badge) / 2, h * 0.66 + badge * 0.2,
        badge, badge * 0.6, Math.round(w * 0.052),
        { color: paper, bold: true, font: 'body', line_height: 1.1 }),
    ];
  } else if (kind === 'minimal') {
    design.layers = [
      shape('Rule', 'line', w * 0.12, h * 0.2, w * 0.1,
        Math.max(4, w * 0.006), accent),
      text('Title', 'Hello.', w * 0.12, h * 0.26, w * 0.76, h * 0.18,
        Math.round(w * 0.13), { font: 'serif', align: 'left' }),
      text('Details', 'One clear message,\nwith room to breathe.',
        w * 0.12, h * 0.48, w * 0.7, h * 0.15, Math.round(w * 0.04),
        { font: 'body', align: 'left', line_height: 1.5, color: soft }),
      text('Footer', '— your name here', w * 0.12, h * 0.82, w * 0.6, h * 0.06,
        Math.round(w * 0.03), { font: 'body', align: 'left', color: accent }),
    ];
  } else if (kind === 'announcement') {
    design.layers = [
      shape('Top band', 'rect', 0, 0, w, h * 0.16, accent),
      text('Kicker', 'YOU ARE INVITED', w * 0.1, h * 0.045, w * 0.8, h * 0.07,
        Math.round(w * 0.038), { color: paper, bold: true, font: 'body' }),
      text('Title', 'Spring fair', w * 0.08, h * 0.26, w * 0.84, h * 0.2,
        Math.round(w * 0.11), { bold: true }),
      shape('Rule', 'line', w * 0.42, h * 0.47, w * 0.16, Math.max(4, w * 0.006), accent),
      text('Details', 'Saturday, 10 in the morning\nCommunity hall — all are welcome',
        w * 0.12, h * 0.53, w * 0.76, h * 0.16, Math.round(w * 0.04),
        { font: 'body', line_height: 1.45 }),
    ];
  } else if (kind === 'quote') {
    design.layers = [
      shape('Diya dot', 'ellipse', w * 0.465, h * 0.14, w * 0.07, w * 0.07, accent),
      text('Quote', '“Do your work,\nand let the result\ntake care of itself.”',
        w * 0.1, h * 0.3, w * 0.8, h * 0.34, Math.round(w * 0.062),
        { font: 'serif', line_height: 1.35 }),
      text('Source', '— Bhagavad Gita, in plain words', w * 0.15, h * 0.7,
        w * 0.7, h * 0.08, Math.round(w * 0.032),
        { font: 'body', color: tokenColour('--text-secondary', '#5C5245') }),
    ];
  } else if (kind === 'event') {
    design.layers = [
      shape('Side band', 'rect', 0, 0, w * 0.09, h, accent),
      text('Title', 'Music evening', w * 0.16, h * 0.12, w * 0.76, h * 0.18,
        Math.round(w * 0.095), { bold: true, align: 'left' }),
      text('When', 'Friday · 7 pm onwards', w * 0.16, h * 0.34, w * 0.76,
        h * 0.08, Math.round(w * 0.045), { font: 'body', align: 'left', color: accent, bold: true }),
      text('Details', 'Bring family and friends.\nTea and snacks from 6:30.',
        w * 0.16, h * 0.48, w * 0.72, h * 0.16, Math.round(w * 0.04),
        { font: 'body', align: 'left', line_height: 1.45 }),
      shape('Badge', 'ellipse', w * 0.68, Math.min(h * 0.72, h - Math.min(w * 0.2, h * 0.24) - h * 0.04),
        Math.min(w * 0.2, h * 0.24), Math.min(w * 0.2, h * 0.24), accent),
      text('Badge text', 'Free\nentry', w * 0.68,
        Math.min(h * 0.72, h - Math.min(w * 0.2, h * 0.24) - h * 0.04) + Math.min(w * 0.2, h * 0.24) * 0.22,
        Math.min(w * 0.2, h * 0.24), Math.min(w * 0.2, h * 0.24) * 0.6,
        Math.round(w * 0.04), { color: paper, bold: true, font: 'body' }),
    ];
  }
  design.layers.forEach((layer) => {
    layer.x = round(layer.x); layer.y = round(layer.y);
    layer.w = round(layer.w); layer.h = round(layer.h);
  });
  return design;
}

export async function renderPosterSection(bodyEl) {
  let preset = PRESETS[1];
  let design = starterDesign('announcement', preset);
  let selectedId = null;
  let artifactId = null;
  let version = null;
  let saveIntentKey = null; // P51-AUTO-AGENT save intent
  let title = 'Untitled poster';
  let savedJson = JSON.stringify(design); // starter layout is the clean baseline
  let history = [];
  let future = [];
  let zoom = null; // null = fit width
  let showGrid = false; // view-only guide, never saved or downloaded
  // P35-UI28: one file operation at a time. Save/Open/New/Delete/
  // Download/upload each guarded only themselves, so Open during a
  // save let the late save re-point the editor at the old poster
  // while the newly opened one was on screen.
  let opBusy = false;
  let lastDraftRaw = '';
  let designEpoch = 0; // bumped when the page is replaced wholesale
  let scale = 0.4;

  bodyEl.innerHTML = `
    <div class="poster-studio">
      <p class="poster-start">Everything stays on this device until you save.</p>
      <div class="poster-topbar">
        <label class="poster-field poster-title-field">Poster name
          <input type="text" class="provider-key-input poster-title" data-poster-title
                 value="${escapeHtml(title)}" aria-label="Poster name" maxlength="200">
        </label>
        <label class="poster-field">Size
          <select class="provider-key-input" data-poster-size aria-label="Poster size">
            ${PRESETS.map((p) => `<option value="${p.id}"${p.id === preset.id ? ' selected' : ''}>${escapeHtml(p.label)}</option>`).join('')}
            <option value="custom">My own size…</option>
          </select>
        </label>
        <span class="poster-custom hidden" data-poster-custom>
          <label class="poster-field">Width <input type="number" class="provider-key-input" data-poster-custom-w min="100" max="4000" value="1080" aria-label="Custom width in pixels"></label>
          <label class="poster-field">Height <input type="number" class="provider-key-input" data-poster-custom-h min="100" max="4000" value="1350" aria-label="Custom height in pixels"></label>
          <button type="button" class="btn-secondary btn-sm" data-poster-custom-apply>Use this size</button>
        </span>
        <span class="poster-top-actions" role="toolbar" aria-label="Poster actions">
          <button type="button" class="btn-secondary btn-sm" data-poster-undo disabled title="Nothing to undo yet"><i class="fa-solid fa-rotate-left" aria-hidden="true"></i> Undo</button>
          <button type="button" class="btn-secondary btn-sm" data-poster-redo disabled title="Nothing to redo yet"><i class="fa-solid fa-rotate-right" aria-hidden="true"></i> Redo</button>
          <button type="button" class="btn-secondary btn-sm" data-poster-new><i class="fa-solid fa-plus" aria-hidden="true"></i> New poster</button>
          <button type="button" class="btn-primary btn-sm" data-poster-save><i class="fa-solid fa-floppy-disk" aria-hidden="true"></i> Save poster</button>
          <label class="poster-field">Download size
            <select class="provider-key-input" data-poster-png-scale aria-label="Download size">
              <option value="1">Same size (1×)</option>
              <option value="2">Twice as big (2×)</option>
              <option value="3">Three times as big (3×, sharpest print)</option>
            </select>
          </label>
          <button type="button" class="btn-secondary btn-sm" data-poster-png><i class="fa-solid fa-download" aria-hidden="true"></i> Download PNG</button>
          <button type="button" class="btn-secondary btn-sm" data-poster-jpg>Download JPG</button>
          <button type="button" class="btn-secondary btn-sm" data-poster-svg>Download SVG</button>
        </span>
      </div>
      <div class="poster-open-row">
        <label class="poster-field">Open a saved poster
          <select class="provider-key-input" data-poster-open-list disabled aria-busy="true" title="Loading your saved posters…">
            <option value="">Loading…</option>
          </select>
        </label>
        <button type="button" class="btn-secondary btn-sm" data-poster-open aria-label="Open poster: the saved poster you picked">Open poster</button>
        <button type="button" class="btn-secondary btn-sm hidden" data-poster-open-retry>Try loading saved posters again</button>
        <span class="settings-hint" data-poster-open-note></span>
        <button type="button" class="btn-secondary btn-sm hidden" data-poster-delete>Delete saved poster</button>
        <span class="settings-hint" data-poster-save-state role="status"></span>
      </div>
      <div class="poster-layout">
        <div class="poster-tools">
          <h3 class="poster-tools-title">Add to your poster</h3>
          <div class="poster-add-row" role="toolbar" aria-label="Add a layer" data-poster-toolbar>
            <button type="button" class="btn-secondary btn-sm" data-poster-add-text><i class="fa-solid fa-font" aria-hidden="true"></i> Add text</button>
            <button type="button" class="btn-secondary btn-sm" data-poster-add-shape="rect"><i class="fa-solid fa-square" aria-hidden="true"></i> Add shape</button>
            <button type="button" class="btn-secondary btn-sm" data-poster-add-shape="ellipse"><i class="fa-solid fa-circle" aria-hidden="true"></i> Circle</button>
            <button type="button" class="btn-secondary btn-sm" data-poster-add-shape="triangle"><i class="fa-solid fa-play" aria-hidden="true"></i> Triangle</button>
            <button type="button" class="btn-secondary btn-sm" data-poster-add-shape="line"><i class="fa-solid fa-minus" aria-hidden="true"></i> Line</button>
            <button type="button" class="btn-secondary btn-sm" data-poster-add-image><i class="fa-solid fa-image" aria-hidden="true"></i> Add image</button>
            <input type="file" data-poster-image-file hidden accept="image/png,image/jpeg,image/gif,image/webp">
          </div>
          <details class="poster-group">
            <summary>Add a picture from your files</summary>
            <div data-poster-files><p class="settings-hint" role="status">Loading your pictures…</p></div>
          </details>
          <details class="poster-group">
            <summary>Add Sangam artwork</summary>
            <p class="settings-hint">Chalk scenes and devotional artwork, drawn for Sangam.</p>
            <div class="poster-artwork-grid" data-poster-artwork></div>
          </details>
          <details class="poster-group">
            <summary>Start from a layout</summary>
            <div class="poster-add-row" role="toolbar" aria-label="Start from a layout" data-poster-toolbar>
              <button type="button" class="btn-secondary btn-sm" data-poster-template="festival">Festival greeting</button>
              <button type="button" class="btn-secondary btn-sm" data-poster-template="birthday">Birthday</button>
              <button type="button" class="btn-secondary btn-sm" data-poster-template="announcement">Announcement</button>
              <button type="button" class="btn-secondary btn-sm" data-poster-template="event">Event</button>
              <button type="button" class="btn-secondary btn-sm" data-poster-template="sale">Sale / offer</button>
              <button type="button" class="btn-secondary btn-sm" data-poster-template="quote">Quote card</button>
              <button type="button" class="btn-secondary btn-sm" data-poster-template="minimal">Minimal</button>
              <button type="button" class="btn-secondary btn-sm" data-poster-template="blank">Blank page</button>
            </div>
            <p class="settings-hint">A layout replaces what is on the page now. You can undo it.</p>
          </details>
          <div class="poster-bg">
            <span class="poster-tools-title">Page colour</span>
            <div class="poster-swatches" data-poster-bg-swatches role="group" aria-label="Page colour"></div>
            <label class="poster-field">Own colour
              <input type="color" data-poster-bg-custom aria-label="Own page colour">
            </label>
            <label class="poster-check">
              <input type="checkbox" data-poster-bg-transparent> No background (transparent)
            </label>
          </div>
          <h3 class="poster-tools-title">Layers</h3>
          <p class="settings-hint">Top layer is in front. Use the arrows to move a layer forward or back.</p>
          <ol class="poster-layers" data-poster-layers aria-label="Layers, front first"></ol>
        </div>
        <div class="poster-stage-col">
          <div class="poster-zoom" role="toolbar" aria-label="Zoom" data-poster-toolbar>
            <button type="button" class="btn-secondary btn-sm" data-poster-zoom-out aria-label="Zoom out"><i class="fa-solid fa-minus" aria-hidden="true"></i></button>
            <button type="button" class="btn-secondary btn-sm" data-poster-zoom-fit>Fit</button>
            <button type="button" class="btn-secondary btn-sm" data-poster-zoom-in aria-label="Zoom in"><i class="fa-solid fa-plus" aria-hidden="true"></i></button>
            <button type="button" class="btn-secondary btn-sm" data-poster-grid aria-pressed="false" title="Show a guide grid on the page. The grid is only a guide — it never downloads.">Grid</button>
            <span class="settings-hint" data-poster-zoom-label></span>
          </div>
          <div class="poster-stage-scroll" data-poster-scroll tabindex="0" role="region" aria-label="Poster page — scroll to see it all">
            <div class="poster-stage-frame" data-poster-frame>
              <div class="poster-stage" data-poster-stage tabindex="0" role="application"
                   aria-label="Poster canvas. Select a layer, drag to move it, arrow keys nudge it, Delete removes it."></div>
            </div>
          </div>
          <p class="settings-hint">Drag to move — layers gently snap to the page centre, edges and each other (hold Alt to move freely) · corner square resizes · top circle turns · double-click words to edit them · arrow keys nudge · Ctrl+D duplicates a layer · Ctrl+Z undo.</p>
          <p class="sr-only" data-poster-status role="status"></p>
        </div>
        <div class="poster-props" data-poster-props></div>
      </div>
      <details class="poster-group poster-notes">
        <summary>Good to know</summary>
        <p class="settings-hint">Downloads use the same fonts you see here, at the size you picked (1×, 2× or 3×). JPG is smaller but cannot be transparent — a clear page becomes white. Hindi (Devanagari) words and the ₹ sign use Sangam's own bundled font, so they download correctly on any device. One honest limit: scripts Sangam does not bundle yet (for example Bengali or Tamil) may draw in a plainer font in PNG/JPG, or as boxes if this device has no font for them. SVG keeps font names and embeds pictures, so it opens anywhere. Saved posters live with your documents (Work → Saved outputs) and keep a version history.</p>
      </details>
    </div>`;

  const $ = (sel) => bodyEl.querySelector(sel);
  const stage = $('[data-poster-stage]');
  const frame = $('[data-poster-frame]');
  const scrollBox = $('[data-poster-scroll]');
  const status = $('[data-poster-status]');
  const saveState = $('[data-poster-save-state]');
  wireAllDetailsBack(bodyEl); // RX-B: Back closes poster groups

  const selected = () => design.layers.find((l) => l.id === selectedId) || null;
  const designJson = () => JSON.stringify(design);
  const announce = (msg) => { status.textContent = msg; };
  const OP_BUTTONS = '[data-poster-save],[data-poster-open],'
    + '[data-poster-new],[data-poster-delete],[data-poster-png],'
    + '[data-poster-jpg],[data-poster-svg],[data-poster-add-image]';
  function setOpBusy(busy) {
    opBusy = busy;
    bodyEl.querySelectorAll(OP_BUTTONS).forEach((btn) => {
      if (busy) { btn.dataset.opWasDisabled = btn.disabled ? '1' : ''; btn.disabled = true; }
      else btn.disabled = btn.dataset.opWasDisabled === '1';
    });
    if (!busy) syncDirty();
  }

  function syncDirty() {
    // RAC-D: renaming an unsaved poster was not "dirty" at all
    // (measured: no warning, name gone on reload), and the page
    // itself was never kept — reload reopened the starter
    // layout. Keep the unsaved page on this device, account-
    // scoped like chat drafts; a clean page (saved, opened,
    // new) forgets it. Too large to keep says so plainly and
    // the leave-warning stays on.
    const currentJson = designJson();
    const dirty = currentJson !== savedJson || title !== savedTitle;
    let kept = false;
    let tooLarge = false;
    if (dirty) {
      const draft = {
        designJson: currentJson, title, artifactId, version,
        savedJson, savedTitle,
      };
      const raw = JSON.stringify(draft);
      if (raw.length > 2000000) {
        tooLarge = true;
        saveExtraDraft('poster', null);
        lastDraftRaw = '';
      } else if (raw === lastDraftRaw) {
        kept = true;
      } else {
        kept = saveExtraDraft('poster', draft);
        if (kept) lastDraftRaw = raw;
      }
    } else {
      saveExtraDraft('poster', null);
      lastDraftRaw = '';
    }
    setWorkspaceDraftStatus(bodyEl, dirty,
      { warnOnUnload: dirty && !kept });
    // RAO-D: storage refusing the draft (full/unavailable)
    // showed plain "Unsaved changes", unlike too-large beside
    // it — the page then vanished on reload unnamed.
    const keptNote = kept ? ' — kept on this device'
      : tooLarge
        ? ' — too large to keep on this device, save before you leave'
        : dirty
          ? ' — could not be kept on this device, save before you leave'
          : '';
    saveState.textContent = artifactId
      ? (dirty ? `Unsaved changes${keptNote}` : `Saved · version ${version}`)
      : (dirty ? `Not saved yet${keptNote}` : '');
    $('[data-poster-undo]').disabled = !history.length;
    $('[data-poster-undo]').title = history.length ? 'Undo the last change' : 'Nothing to undo yet';
    $('[data-poster-redo]').disabled = !future.length;
    $('[data-poster-redo]').title = future.length ? 'Redo the change you undid' : 'Nothing to redo yet';
    // Undo/Redo start disabled: re-sync so enabling them does not
    // add extra Tab stops to the top toolbar (P17-UI10 probe).
    const topBar = bodyEl.querySelector('.poster-top-actions');
    syncRovingTabStops(topBar, 'button',
      topBar?.contains(document.activeElement) ? document.activeElement : undefined);
    $('[data-poster-delete]').classList.toggle('hidden', !artifactId);
  }
  let savedTitle = title;

  function pushHistory() {
    history.push(designJson());
    if (history.length > 60) history.shift();
    future = [];
  }

  function commit(mutator) {
    pushHistory();
    mutator();
    renderAll();
  }

  // ------------------------------------------------------------ stage
  function fitScale() {
    const available = Math.max(240, scrollBox.clientWidth - 32);
    return Math.min(1.5, available / design.width);
  }

  function layerStyle(layer) {
    return `left:${safePosterNumber(layer.x, 0)}px;`
      + `top:${safePosterNumber(layer.y, 0)}px;`
      + `width:${safePosterNumber(layer.w, 0)}px;`
      + `height:${safePosterNumber(layer.h, 0)}px;`
      + `transform:rotate(${safePosterNumber(layer.rotation, 0)}deg);`
      + `opacity:${safePosterNumber(layer.opacity, 1)};`;
  }

  function layerInner(layer) {
    if (layer.type === 'text') {
      const font = FONTS.find((f) => f.id === layer.font) || FONTS[1];
      const wrap = layer.wrap !== false;
      return `<div class="poster-layer-text" style="font-family:${font.css};`
        + `font-size:${safePosterNumber(layer.font_size, 32)}px;`
        + `color:${safePosterColour(layer.color, '#262019')};`
        + `font-weight:${layer.bold ? 700 : 400};`
        + `font-style:${layer.italic ? 'italic' : 'normal'};`
        + `text-align:${['left', 'center', 'right'].includes(layer.align) ? layer.align : 'left'};`
        + `line-height:${safePosterNumber(layer.line_height, 1.2)};`
        + (wrap ? '' : 'white-space:pre;overflow-x:visible;overflow-wrap:normal;')
        + `">`
        + `${escapeHtml(layer.text).replace(/\n/g, '<br>')}</div>`;
    }
    if (layer.type === 'shape') {
      const fill = safePosterColour(layer.fill, 'transparent');
      const stroke = layer.stroke && layer.stroke_width
        ? `border:${safePosterNumber(layer.stroke_width, 0)}px solid `
          + `${safePosterColour(layer.stroke, 'transparent')};` : '';
      let extra = '';
      if (layer.shape === 'ellipse') extra = 'border-radius:50%;';
      else if (layer.shape === 'triangle') {
        extra = `clip-path:polygon(50% 0,100% 100%,0 100%);`;
      } else if (layer.shape === 'rect') {
        extra = `border-radius:${Math.min(safePosterNumber(layer.radius, 0), safePosterNumber(layer.w, 0) / 2, safePosterNumber(layer.h, 0) / 2)}px;`;
      }
      return `<div class="poster-layer-shape" style="background:${fill};${stroke}${extra}"></div>`;
    }
    const src = layer.source.kind === 'artwork'
      ? artworkUrl(layer.source.artwork_id, 768)
      : layer.source.kind === 'data'
        ? layer.source.data_url
        : `${getApiBaseUrl()}/files/${encodeURIComponent(layer.source.file_id)}/view`;
    const fit = ['fill', 'cover', 'contain'].includes(layer.fit) ? layer.fit : 'cover';
    return `<img class="poster-layer-img" src="${escapeHtml(src)}" alt="" `
      + `draggable="false" style="object-fit:${fit};`
      + `border-radius:${Math.min(safePosterNumber(layer.radius, 0), safePosterNumber(layer.w, 0) / 2, safePosterNumber(layer.h, 0) / 2)}px">`;
  }

  let guides = [];  // snap guide lines shown while dragging

  // Snap a moving layer to the page edges/centre and to other
  // layers' edges/centres. Returns the snapped position plus the
  // guide lines to draw. Plain and forgiving: a small threshold,
  // and Alt while dragging turns it off.
  function snapLayerPosition(layer, x, y) {
    const threshold = 10;
    const xTargets = [0, design.width / 2, design.width];
    const yTargets = [0, design.height / 2, design.height];
    design.layers.forEach((other) => {
      if (other.id === layer.id || other.hidden) return;
      xTargets.push(other.x, other.x + other.w / 2, other.x + other.w);
      yTargets.push(other.y, other.y + other.h / 2, other.y + other.h);
    });
    const snapAxis = (pos, size, targets) => {
      let best = null;
      [pos, pos + size / 2, pos + size].forEach((edge) => {
        targets.forEach((target) => {
          const delta = target - edge;
          if (Math.abs(delta) <= threshold
              && (!best || Math.abs(delta) < Math.abs(best.delta))) {
            best = { delta, target };
          }
        });
      });
      return best;
    };
    const sx = snapAxis(x, layer.w, xTargets);
    const sy = snapAxis(y, layer.h, yTargets);
    const lines = [];
    if (sx) lines.push({ axis: 'x', at: sx.target });
    if (sy) lines.push({ axis: 'y', at: sy.target });
    return {
      x: round(x + (sx ? sx.delta : 0)),
      y: round(y + (sy ? sy.delta : 0)),
      lines,
    };
  }

  // Largest word size (10–300) whose wrapped words fit the box,
  // measured with the real font stack on a scratch canvas.
  function fitWordsToBox(layer) {
    const font = FONTS.find((f) => f.id === layer.font) || FONTS[1];
    const ctx = document.createElement('canvas').getContext('2d');
    const fits = (size) => {
      ctx.font = `${layer.italic ? 'italic ' : ''}${layer.bold ? '700 ' : '400 '}${size}px ${font.css}`;
      let lines = 0;
      const wrap = layer.wrap !== false;
      (layer.text || '').split('\n').forEach((paragraph) => {
        if (!wrap) { lines += 1; return; }
        let line = '';
        paragraph.split(/\s+/).filter(Boolean).forEach((word) => {
          const trial = line ? `${line} ${word}` : word;
          if (ctx.measureText(trial).width <= layer.w || !line) line = trial;
          else { lines += 1; line = word; }
        });
        lines += 1;
      });
      const widest = Math.max(...(layer.text || '').split('\n')
        .map((part) => ctx.measureText(part).width), 0);
      return lines * size * layer.line_height <= layer.h
        && (wrap || widest <= layer.w);
    };
    let lo = 10; let hi = 300; let best = 10;
    while (lo <= hi) {
      const mid = Math.floor((lo + hi) / 2);
      if (fits(mid)) { best = mid; lo = mid + 1; } else hi = mid - 1;
    }
    return best;
  }

  function renderStage() {
    scale = zoom ?? fitScale();
    frame.style.width = `${design.width * scale}px`;
    frame.style.height = `${design.height * scale}px`;
    stage.style.width = `${design.width}px`;
    stage.style.height = `${design.height}px`;
    stage.style.transform = `scale(${scale})`;
    stage.style.setProperty('--poster-scale', String(scale));
    stage.classList.toggle('poster-stage-transparent', !design.background);
    stage.style.background = safePosterColour(design.background, '');
    $('[data-poster-zoom-label]').textContent =
      `${design.width} × ${design.height} · ${Math.round(scale * 100)}%`;
    const gridStep = Math.max(20, Math.round(Math.min(design.width, design.height) / 12));
    stage.innerHTML = (showGrid
      ? `<span class="poster-grid-overlay" data-poster-grid-overlay aria-hidden="true" style="background-size:${gridStep}px ${gridStep}px"></span>` : '')
      + (design.layers.filter((l) => !l.hidden).map((layer) => `
      <div class="poster-layer${layer.id === selectedId ? ' is-selected' : ''}"
           data-poster-layer="${escapeHtml(layer.id)}"
           style="${layerStyle(layer)}" title="${escapeHtml(layer.name)}">
        ${layerInner(layer)}
        ${layer.id === selectedId ? `
          <span class="poster-handle poster-handle-resize" data-poster-handle="resize" aria-hidden="true"></span>
          <span class="poster-handle poster-handle-rotate" data-poster-handle="rotate" aria-hidden="true"></span>` : ''}
      </div>`).join('')
      || '<p class="poster-stage-empty">Blank page — add words, a shape or a picture from the left.</p>')
      + guides.map((guide) => (guide.axis === 'x'
        ? `<span class="poster-guide poster-guide-x" data-poster-guide="x" style="left:${guide.at}px"></span>`
        : `<span class="poster-guide poster-guide-y" data-poster-guide="y" style="top:${guide.at}px"></span>`)).join('');
  }

  // ----------------------------------------------------------- layers
  function renderLayers() {
    const list = $('[data-poster-layers]');
    const frontFirst = [...design.layers].reverse();
    list.innerHTML = frontFirst.map((layer) => `
      <li class="poster-layer-row${layer.id === selectedId ? ' is-selected' : ''}">
        <button type="button" class="poster-layer-pick" title="${escapeHtml(layer.name)}" data-poster-pick="${escapeHtml(layer.id)}"
                aria-pressed="${layer.id === selectedId}" aria-label="Select the ${escapeHtml(layer.name)} layer">
          <i class="fa-solid ${layer.type === 'text' ? 'fa-font' : layer.type === 'image' ? 'fa-image' : 'fa-shapes'}" aria-hidden="true"></i>
          <span>${escapeHtml(layer.name)}</span>
        </button>
        <button type="button" class="icon-btn poster-layer-btn" data-poster-forward="${escapeHtml(layer.id)}"
                title="Bring forward" aria-label="Bring ${escapeHtml(layer.name)} forward"><i class="fa-solid fa-arrow-up" aria-hidden="true"></i></button>
        <button type="button" class="icon-btn poster-layer-btn" data-poster-back="${escapeHtml(layer.id)}"
                title="Send back" aria-label="Send ${escapeHtml(layer.name)} back"><i class="fa-solid fa-arrow-down" aria-hidden="true"></i></button>
        <button type="button" class="icon-btn poster-layer-btn" data-poster-hide="${escapeHtml(layer.id)}"
                title="${layer.hidden ? 'Show' : 'Hide'}" aria-label="${layer.hidden ? 'Show' : 'Hide'} ${escapeHtml(layer.name)}">
          <i class="fa-solid ${layer.hidden ? 'fa-eye-slash' : 'fa-eye'}" aria-hidden="true"></i></button>
      </li>`).join('')
      || '<li class="settings-hint">No layers yet — add text, a shape or a picture above.</li>';
    list.querySelectorAll('[data-poster-pick]').forEach((btn) => {
      btn.addEventListener('click', () => {
        selectedId = btn.dataset.posterPick;
        renderAll();
      });
    });
    const move = (id, delta) => {
      const index = design.layers.findIndex((l) => l.id === id);
      const target = index + delta;
      if (index < 0) return;
      if (target < 0 || target >= design.layers.length) {
        // No silent no-op undo entry: say where the layer already is.
        announce(delta > 0
          ? 'That layer is already at the front.'
          : 'That layer is already at the back.');
        return;
      }
      commit(() => {
        [design.layers[index], design.layers[target]] =
          [design.layers[target], design.layers[index]];
        selectedId = id;
      });
    };
    list.querySelectorAll('[data-poster-forward]').forEach((btn) => {
      btn.addEventListener('click', () => move(btn.dataset.posterForward, 1));
    });
    list.querySelectorAll('[data-poster-back]').forEach((btn) => {
      btn.addEventListener('click', () => move(btn.dataset.posterBack, -1));
    });
    list.querySelectorAll('[data-poster-hide]').forEach((btn) => {
      btn.addEventListener('click', () => commit(() => {
        const layer = design.layers.find((l) => l.id === btn.dataset.posterHide);
        if (layer) layer.hidden = !layer.hidden;
      }));
    });
    syncRovingTabStops(list, 'button');
  }

  // ------------------------------------------------------------ props
  function swatchRow(current, attr) {
    return palette().map(([label, hex]) => `
      <button type="button" class="poster-swatch${hex === current ? ' is-current' : ''}"
              ${attr}="${hex}" aria-pressed="${hex === current}" title="${label} ${hex}" aria-label="${label} colour ${hex}"
              style="background:${hex}"></button>`).join('');
  }

  function renderProps() {
    const box = $('[data-poster-props]');
    const layer = selected();
    if (!layer) {
      box.innerHTML = `
        <h3 class="poster-tools-title">Selected layer</h3>
        <p class="settings-hint">Tap a layer on the page or in the Layers list to change its words, colour, size or turn.</p>`;
      return;
    }
    const colourField = layer.type === 'text' ? 'color' : 'fill';
    box.innerHTML = `
      <h3 class="poster-tools-title">${escapeHtml(layer.name)}</h3>
      <label class="poster-field">Layer name
        <input type="text" class="provider-key-input" data-prop="name" value="${escapeHtml(layer.name)}" maxlength="80">
      </label>
      ${layer.type === 'text' ? `
        <label class="poster-field">Words
          <textarea class="provider-key-input" data-prop="text" rows="4" maxlength="1000">${escapeHtml(layer.text)}</textarea>
        </label>
        <label class="poster-field">Font
          <select class="provider-key-input" data-prop="font">
            ${FONTS.map((f) => `<option value="${f.id}"${f.id === layer.font ? ' selected' : ''}>${f.label}</option>`).join('')}
          </select>
        </label>
        <label class="poster-field">Word size <span data-prop-size-label>${layer.font_size}px</span>
          <input type="range" data-prop="font_size" min="10" max="300" step="1" value="${layer.font_size}">
        </label>
        <div class="poster-add-row" role="group" aria-label="Word style">
          <button type="button" class="btn-secondary btn-sm${layer.bold ? ' is-on' : ''}" data-prop-toggle="bold" aria-pressed="${layer.bold}"><i class="fa-solid fa-bold" aria-hidden="true"></i> Bold</button>
          <button type="button" class="btn-secondary btn-sm${layer.italic ? ' is-on' : ''}" data-prop-toggle="italic" aria-pressed="${layer.italic}"><i class="fa-solid fa-italic" aria-hidden="true"></i> Italic</button>
          ${['left', 'center', 'right'].map((align) => `
            <button type="button" class="btn-secondary btn-sm${layer.align === align ? ' is-on' : ''}"
                    data-prop-align="${align}" aria-pressed="${layer.align === align}"
                    aria-label="Align ${align}"><i class="fa-solid fa-align-${align}" aria-hidden="true"></i></button>`).join('')}
        </div>
        <label class="poster-field">Line spacing <span data-prop-line-label>${layer.line_height}</span>
          <input type="range" data-prop="line_height" min="0.8" max="2.5" step="0.05" value="${layer.line_height}">
        </label>
        <label class="poster-check">
          <input type="checkbox" data-prop-wrap${layer.wrap !== false ? ' checked' : ''}> Wrap words to fit the box
        </label>
        <div class="poster-add-row">
          <button type="button" class="btn-secondary btn-sm" data-prop-fit-words><i class="fa-solid fa-expand" aria-hidden="true"></i> Fit words to the box</button>
        </div>` : ''}
      <span class="poster-tools-title">Place on page</span>
      <div class="poster-add-row" role="group" aria-label="Place on page">
        <button type="button" class="btn-secondary btn-sm" data-prop-place="left">Left</button>
        <button type="button" class="btn-secondary btn-sm" data-prop-place="centre">Centre</button>
        <button type="button" class="btn-secondary btn-sm" data-prop-place="right">Right</button>
        <button type="button" class="btn-secondary btn-sm" data-prop-place="top">Top</button>
        <button type="button" class="btn-secondary btn-sm" data-prop-place="middle">Middle</button>
        <button type="button" class="btn-secondary btn-sm" data-prop-place="bottom">Bottom</button>
      </div>
      ${layer.type === 'shape' ? `
        <label class="poster-field">Shape
          <select class="provider-key-input" data-prop="shape">
            ${[['rect', 'Rectangle'], ['ellipse', 'Circle / oval'], ['triangle', 'Triangle'], ['line', 'Line']]
              .map(([id, label]) => `<option value="${id}"${id === layer.shape ? ' selected' : ''}>${label}</option>`).join('')}
          </select>
        </label>` : ''}
      ${layer.type === 'image' ? `
        <label class="poster-field">Picture fit
          <select class="provider-key-input" data-prop="fit">
            ${[['cover', 'Fill the box (crop edges)'], ['contain', 'Whole picture (may leave gaps)'], ['fill', 'Stretch to the box']]
              .map(([id, label]) => `<option value="${id}"${id === layer.fit ? ' selected' : ''}>${label}</option>`).join('')}
          </select>
        </label>` : ''}
      ${layer.type !== 'image' ? `
        <span class="poster-tools-title">${layer.type === 'text' ? 'Word colour' : 'Fill colour'}</span>
        <div class="poster-swatches" role="group" aria-label="Colour">
          ${swatchRow(layer[colourField], 'data-prop-colour')}
        </div>
        <label class="poster-field">Own colour
          <input type="color" data-prop-colour-custom value="${layer[colourField] || '#8A4B12'}">
        </label>
        ${layer.type === 'text' ? `<p class="settings-hint" data-poster-readability role="status">${escapeHtml(posterTextReadability(layer.color, design.background))}</p>` : ''}` : ''}
      ${layer.type === 'shape' ? `
        <label class="poster-field">Outline width
          <input type="number" class="provider-key-input" data-prop="stroke_width" min="0" max="60" value="${layer.stroke_width}">
        </label>
        <label class="poster-field">Outline colour
          <input type="color" data-prop-stroke value="${layer.stroke || '#262019'}">
        </label>
        <label class="poster-field">Corner roundness
          <input type="range" data-prop="radius" min="0" max="200" step="1" value="${layer.radius}">
        </label>` : ''}
      ${layer.type === 'image' ? `
        <label class="poster-field">Corner roundness
          <input type="range" data-prop="radius" min="0" max="200" step="1" value="${layer.radius}">
        </label>` : ''}
      <label class="poster-field">Turn <span data-prop-turn-label>${layer.rotation}°</span>
        <input type="range" data-prop="rotation" min="-180" max="180" step="1" value="${layer.rotation}">
      </label>
      <label class="poster-field">See-through <span data-prop-opacity-label>${Math.round(layer.opacity * 100)}%</span>
        <input type="range" data-prop="opacity" min="10" max="100" step="1" value="${Math.round(layer.opacity * 100)}">
      </label>
      <div class="poster-add-row">
        <button type="button" class="btn-secondary btn-sm" data-prop-duplicate><i class="fa-solid fa-copy" aria-hidden="true"></i> Duplicate</button>
        <button type="button" class="btn-danger btn-sm" data-prop-delete><i class="fa-solid fa-trash" aria-hidden="true"></i> Delete layer</button>
      </div>
      <details class="poster-group">
        <summary>Exact position and size</summary>
        <div class="poster-exact">
          ${[['x', 'Left'], ['y', 'Top'], ['w', 'Width'], ['h', 'Height']].map(([field, label]) => `
            <label class="poster-field">${label}
              <input type="number" class="provider-key-input" data-prop-exact="${field}" value="${Math.round(layer[field])}">
            </label>`).join('')}
        </div>
        <p class="settings-hint">In poster pixels, from the top-left corner.</p>
      </details>`;

    wireDetailsBack(box.querySelector('details')); // RX-B
    const update = (field, value, { history = true } = {}) => {
      const apply = () => { layer[field] = value; };
      if (history) commit(apply);
      else { apply(); renderStage(); syncDirty(); }
    };
    box.querySelectorAll('[data-prop]').forEach((input) => {
      const field = input.dataset.prop;
      input.addEventListener('input', () => {
        let value = input.value;
        if (field === 'name' && !value.trim()) return; // keep the old name
        if (field === 'font_size' || field === 'rotation' || field === 'radius'
            || field === 'stroke_width' || field === 'line_height') value = Number(value);
        if (field === 'opacity') value = Number(value) / 100;
        if (field === 'stroke_width') {
          value = Number.isFinite(value) ? Math.min(60, Math.max(0, value)) : 0;
        }
        // Sliders/typing update live; one history entry on change.
        if (!input.dataset.historyTaken) {
          pushHistory();
          input.dataset.historyTaken = '1';
        }
        layer[field] = value;
        if (field === 'font_size') {
          box.querySelector('[data-prop-size-label]').textContent = `${value}px`;
        }
        if (field === 'line_height') {
          box.querySelector('[data-prop-line-label]').textContent = value;
        }
        if (field === 'rotation') {
          box.querySelector('[data-prop-turn-label]').textContent = `${value}°`;
        }
        if (field === 'opacity') {
          box.querySelector('[data-prop-opacity-label]').textContent =
            `${Math.round(value * 100)}%`;
        }
        renderStage();
        syncDirty();
      });
      input.addEventListener('change', () => {
        delete input.dataset.historyTaken;
        renderAll();
      });
    });
    box.querySelectorAll('[data-prop-toggle]').forEach((btn) => {
      btn.addEventListener('click', () => update(
        btn.dataset.propToggle, !layer[btn.dataset.propToggle]));
    });
    box.querySelectorAll('[data-prop-align]').forEach((btn) => {
      btn.addEventListener('click', () => update('align', btn.dataset.propAlign));
    });
    box.querySelector('[data-prop-wrap]')?.addEventListener('change', (e) => {
      update('wrap', e.target.checked);
    });
    box.querySelector('[data-prop-fit-words]')?.addEventListener('click', () => {
      update('font_size', fitWordsToBox(layer));
      announce('Words fitted to the box.');
    });
    box.querySelectorAll('[data-prop-place]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const place = btn.dataset.propPlace;
        commit(() => {
          if (place === 'left') layer.x = 0;
          else if (place === 'centre') layer.x = round((design.width - layer.w) / 2);
          else if (place === 'right') layer.x = round(design.width - layer.w);
          else if (place === 'top') layer.y = 0;
          else if (place === 'middle') layer.y = round((design.height - layer.h) / 2);
          else if (place === 'bottom') layer.y = round(design.height - layer.h);
        });
        announce(`Layer placed: ${place}.`);
      });
    });
    box.querySelectorAll('[data-prop-colour]').forEach((btn) => {
      btn.addEventListener('click', () => update(colourField, btn.dataset.propColour));
    });
    // FIX27-C: word/fill swatches join the page-colour row as one
    // roving Tab stop; the current colour is aria-pressed, not
    // only a ring sighted users can see.
    syncRovingTabStops(box, '[data-prop-colour]');
    box.querySelector('[data-prop-colour-custom]')?.addEventListener('change', (e) => {
      update(colourField, e.target.value.toUpperCase());
    });
    box.querySelector('[data-prop-stroke]')?.addEventListener('change', (e) => {
      commit(() => {
        layer.stroke = e.target.value.toUpperCase();
        if (!layer.stroke_width) layer.stroke_width = 4;
      });
    });
    box.querySelectorAll('[data-prop-exact]').forEach((input) => {
      input.addEventListener('change', () => {
        const field = input.dataset.propExact;
        const value = Number(input.value);
        const min = field === 'w' ? 8 : field === 'h' ? 4 : -4000;
        if (!Number.isFinite(value) || value < min || value > 8000) {
          // Blank/0 width used to make the layer vanish silently.
          input.value = Math.round(layer[field]);
          markInvalid(input);
          announce(field === 'w' || field === 'h'
            ? 'Width and height need a size above zero — the layer kept its old size.'
            : 'That position is outside the page — the layer stayed where it was.');
          return;
        }
        update(field, round(value));
      });
    });
    box.querySelector('[data-prop-duplicate]').addEventListener('click', () => {
      if (design.layers.length >= 100) {
        showToast({ type: 'info', title: 'This poster is full',
          message: 'A poster holds at most 100 layers. Delete a layer first.' });
        return;
      }
      commit(() => {
        const copy = JSON.parse(JSON.stringify(layer));
        copy.id = newLayerId();
        copy.name = `${layer.name} copy`.slice(0, 80);
        copy.x = round(copy.x + 32);
        copy.y = round(copy.y + 32);
        design.layers.splice(design.layers.indexOf(layer) + 1, 0, copy);
        selectedId = copy.id;
      });
      announce('Layer duplicated.');
    });
    box.querySelector('[data-prop-delete]').addEventListener('click', () => {
      commit(() => {
        design.layers = design.layers.filter((l) => l.id !== layer.id);
        selectedId = null;
      });
      announce('Layer deleted. Undo brings it back.');
    });
  }

  // RAG-D: the custom width/height fields kept showing the
  // starter 1080x1350 after opening/restoring a poster of a
  // different size, so Apply would resize the page to numbers
  // nobody chose. Sync them whenever the design is replaced.
  function syncCustomSizeFields() {
    const wField = $('[data-poster-custom-w]');
    const hField = $('[data-poster-custom-h]');
    if (wField) wField.value = String(design.width);
    if (hField) hField.value = String(design.height);
  }

  function renderBackground() {
    const box = $('[data-poster-bg-swatches]');
    box.innerHTML = swatchRow(design.background, 'data-poster-bg');
    syncRovingTabStops(box, '.poster-swatch');
    box.querySelectorAll('[data-poster-bg]').forEach((btn) => {
      btn.addEventListener('click', () => commit(() => {
        design.background = btn.dataset.posterBg;
      }));
    });
    $('[data-poster-bg-transparent]').checked = !design.background;
    if (design.background) $('[data-poster-bg-custom]').value = design.background;
  }

  // P35-UI28: re-rendering the layer list / property panel dropped
  // keyboard focus to the page body. Buttons and sliders get their
  // focus back; text fields do not (change fires on blur, and
  // refocusing would trap the user in the field they just left).
  function captureButtonFocus() {
    const el = document.activeElement;
    if (!el || !bodyEl.contains(el)) return null;
    if (el.tagName === 'BUTTON') {
      const key = [...el.attributes].find((a) => a.name.startsWith('data-'));
      return key ? { attr: key.name, value: key.value } : null;
    }
    if (el.tagName === 'INPUT' && el.type === 'range' && el.dataset.prop) {
      return { attr: 'data-prop', value: el.dataset.prop };
    }
    return null;
  }
  function restoreButtonFocus(before) {
    if (!before || document.activeElement !== document.body) return;
    const el = bodyEl.querySelector(
      `[${before.attr}="${CSS.escape(before.value)}"]:not([disabled])`);
    el?.focus({ preventScroll: true });
  }

  function renderAll() {
    const focusBefore = captureButtonFocus();
    renderStage();
    renderLayers();
    renderProps();
    renderBackground();
    syncDirty();
    restoreButtonFocus(focusBefore);
  }

  // ------------------------------------------------------- add layers
  function addLayer(layer) {
    if (design.layers.length >= 100) {
      showToast({ type: 'info', title: 'This poster is full',
        message: 'A poster holds at most 100 layers. Delete a layer first.' });
      return;
    }
    commit(() => {
      design.layers.push(layer);
      selectedId = layer.id;
    });
    announce(`${layer.name} added. Drag it where you want it.`);
    stage.focus();
  }

  const centreBox = (w, h) => ({
    x: round((design.width - w) / 2), y: round((design.height - h) / 2), w, h,
  });

  $('[data-poster-add-text]').addEventListener('click', () => {
    const w = Math.round(design.width * 0.7);
    addLayer({
      id: newLayerId(), type: 'text', name: 'Text', ...centreBox(w, 160),
      rotation: 0, opacity: 1, hidden: false, text: 'Your words here',
      font: 'display', font_size: Math.round(design.width * 0.06),
      bold: true, italic: false, align: 'center', wrap: true,
      color: tokenColour('--text-primary', '#262019'), line_height: 1.2,
    });
    $('[data-poster-props] [data-prop="text"]')?.select();
  });

  bodyEl.querySelectorAll('[data-poster-add-shape]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const kind = btn.dataset.posterAddShape;
      const names = { rect: 'Rectangle', ellipse: 'Circle', triangle: 'Triangle', line: 'Line' };
      const w = Math.round(design.width * (kind === 'line' ? 0.4 : 0.34));
      const h = kind === 'line' ? Math.max(6, Math.round(design.width * 0.008))
        : Math.round(w * (kind === 'rect' ? 0.62 : 1));
      addLayer({
        id: newLayerId(), type: 'shape', name: names[kind], shape: kind,
        ...centreBox(w, h), rotation: 0, opacity: 1, hidden: false,
        fill: tokenColour('--accent', '#8A4B12'), stroke: null,
        stroke_width: 0, radius: kind === 'rect' ? 16 : 0,
      });
    });
  });

  function addImageLayer(source, name, naturalW, naturalH) {
    const maxW = design.width * 0.8;
    const maxH = design.height * 0.6;
    const ratio = naturalW && naturalH ? naturalW / naturalH : 4 / 3;
    let w = maxW;
    let h = w / ratio;
    if (h > maxH) { h = maxH; w = h * ratio; }
    addLayer({
      id: newLayerId(), type: 'image', name: name.slice(0, 80) || 'Picture',
      ...centreBox(round(w), round(h)), rotation: 0, opacity: 1,
      hidden: false, source, fit: 'cover', radius: 0,
    });
  }

  const imageFileInput = $('[data-poster-image-file]');
  $('[data-poster-add-image]').addEventListener('click', () => imageFileInput.click());
  imageFileInput.addEventListener('change', async () => {
    const file = imageFileInput.files?.[0];
    imageFileInput.value = '';
    if (!file) return;
    if (opBusy) {
      showToast({ type: 'info', title: 'Wait for the current poster step to finish',
        message: 'That picture was not added. Pick it again in a moment.' });
      return;
    }
    const epoch = designEpoch;
    setOpBusy(true);
    try {
      const form = new FormData();
      form.append('file', file);
      const uploaded = await (await apiPostForm('/files', form)).json();
      if (!uploaded?.file_id) throw new Error('The upload did not return a file.');
      void refreshFiles();
      if (epoch !== designEpoch) {
        // The page was replaced while uploading: the picture is in
        // Files, but it must not land on a poster it was not for.
        showToast({ type: 'info', title: 'Picture uploaded to your files',
          message: 'It was not added to this poster because the page changed while it uploaded. Add it from "Add a picture from your files".' });
        return;
      }
      const img = new Image();
      // P46-UI39: re-check the page when decoding finishes — New,
      // Open or a layout during decode must not receive the layer.
      const land = (w, h) => {
        if (epoch !== designEpoch) {
          showToast({ type: 'info', title: 'Picture uploaded to your files',
            message: 'It was not added to this poster because the page changed while it loaded. Add it from "Add a picture from your files".' });
          return;
        }
        addImageLayer({ kind: 'file', file_id: uploaded.file_id },
          file.name.replace(/\.[^.]+$/, ''), w, h);
      };
      img.onload = () => land(img.naturalWidth, img.naturalHeight);
      img.onerror = () => land(0, 0);
      img.src = `${getApiBaseUrl()}/files/${encodeURIComponent(uploaded.file_id)}/view`;
    } catch (err) {
      showToast({ type: 'error', title: 'Could not add that picture',
                  message: err?.message || String(err) });
    } finally {
      setOpBusy(false);
    }
  });

  async function refreshFiles() {
    const box = $('[data-poster-files]');
    try {
      const data = await (await apiGet('/files')).json();
      if (!Array.isArray(data.files)) throw new Error('bad files answer');
      const pictures = data.files.filter((f) => f && typeof f === 'object'
        && f.id != null
        && IMAGE_EXTENSIONS.has(String(f.extension || '').toLowerCase()))
        .map((f) => ({ ...f, filename: String(f.filename || '(unnamed picture)') }));
      if (!bodyEl.isConnected) return;
      box.innerHTML = pictures.length ? `
        <div class="poster-artwork-grid">
          ${pictures.slice(0, 24).map((f) => `
            <button type="button" class="poster-artwork" data-poster-file="${escapeHtml(f.id)}"
                    data-poster-file-name="${escapeHtml(f.filename)}" title="${escapeHtml(f.filename)}"
                    aria-label="${escapeHtml(f.filename)} — add this picture to the poster">
              <img src="${getApiBaseUrl()}/files/${encodeURIComponent(f.id)}/view" alt="" loading="lazy">
              <span>${escapeHtml(f.filename)}</span>
            </button>`).join('')}
        </div>
        ${pictures.length > 24 ? `<p class="settings-hint">Showing the first 24 of ${pictures.length} pictures. Upload a picture above if the one you want is not here.</p>` : ''}`
        : '<p class="settings-hint">No pictures in your files yet. Use Add image above, or upload in Knowledge → Files.</p>';
      syncRovingTabStops(box, '[data-poster-file]');
      box.querySelectorAll('[data-poster-file]').forEach((btn) => {
        btn.addEventListener('click', () => {
          const img = btn.querySelector('img');
          addImageLayer({ kind: 'file', file_id: btn.dataset.posterFile },
            btn.dataset.posterFileName.replace(/\.[^.]+$/, ''),
            img.naturalWidth, img.naturalHeight);
        });
      });
    } catch {
      if (bodyEl.isConnected) {
        const hadFocus = box.contains(document.activeElement);
        // P46-UI39: a failed refresh keeps the pictures already
        // shown, labelled — wiping them read as "no pictures".
        if (box.querySelector('[data-poster-file]')) {
          box.querySelector('[data-poster-files-stale]')?.remove();
          const note = document.createElement('p');
          note.className = 'settings-hint';
          note.setAttribute('data-poster-files-stale', '');
          note.setAttribute('role', 'alert');
          note.textContent = 'Your pictures could not be refreshed just now — the ones below may be out of date.';
          box.prepend(note);
          return;
        }
        box.innerHTML = `<p class="settings-hint" role="alert">Your pictures could not be loaded just now.</p>
          <button type="button" class="btn-secondary btn-sm" data-poster-files-retry>Try again</button>`;
        const retry = box.querySelector('[data-poster-files-retry]');
        retry?.addEventListener('click', async () => {
          if (retry.disabled) return;
          retry.disabled = true;
          retry.textContent = 'Loading…';
          await refreshFiles();
          // The retry button is gone after a good load: keep focus
          // in the panel instead of dropping it to the page top.
          if (hadFocus || document.activeElement === document.body) {
            (box.querySelector('[data-poster-file]')
              || box.querySelector('[data-poster-files-retry]'))?.focus();
          }
        });
        if (hadFocus) retry?.focus();
      }
    }
  }

  const artworkBox = $('[data-poster-artwork]');
  // FIX41-D: chalk/oil Krishna twins shared one name (two identical
  // buttons). Name the medium, as Settings does for welcome artwork.
  const artworkName = (a) => a.id.endsWith('-chalk') ? `${a.label} — dry chalk`
    : a.id.endsWith('-oil') ? `${a.label} — oil` : a.label;
  artworkBox.innerHTML = ARTWORK.map((art) => `
    <button type="button" class="poster-artwork" data-poster-art="${escapeHtml(art.id)}"
            title="${escapeHtml(artworkName(art))}" aria-label="${escapeHtml(artworkName(art))} — add this artwork to the poster">
      <img src="${artworkUrl(art.id, 320)}" alt="${escapeHtml(artworkName(art))} — hand-drawn chalk artwork" loading="lazy" decoding="async" style="object-position:${art.focal[0]}% ${art.focal[1]}%">
      <span>${escapeHtml(artworkName(art))}</span>
    </button>`).join('');
  syncRovingTabStops(artworkBox, '[data-poster-art]');
  // P17-UI10: poster toolbars are one Tab stop each, arrows move within.
  bodyEl.querySelectorAll('[data-poster-toolbar]').forEach((bar) => {
    syncRovingTabStops(bar, 'button');
  });
  syncRovingTabStops(bodyEl.querySelector('.poster-top-actions'), 'button');
  artworkBox.querySelectorAll('[data-poster-art]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const img = btn.querySelector('img');
      addImageLayer({ kind: 'artwork', artwork_id: btn.dataset.posterArt },
        btn.title, img.naturalWidth, img.naturalHeight);
    });
  });

  bodyEl.querySelectorAll('[data-poster-template]').forEach((btn) => {
    btn.addEventListener('click', () => {
      designEpoch += 1;
      commit(() => {
        design = btn.dataset.posterTemplate === 'blank'
          ? blankDesign(preset)
          : starterDesign(btn.dataset.posterTemplate, preset);
        selectedId = null;
      });
      announce('Layout applied. Undo brings your previous page back.');
    });
  });

  $('[data-poster-bg-custom]').addEventListener('change', (e) => {
    commit(() => { design.background = e.target.value.toUpperCase(); });
  });
  $('[data-poster-bg-transparent]').addEventListener('change', (e) => {
    commit(() => {
      design.background = e.target.checked
        ? null : tokenColour('--bg-base', '#F3EDE0');
    });
  });

  // ------------------------------------------------------------ sizes
  const sizeSelect = $('[data-poster-size]');
  sizeSelect.addEventListener('change', () => {
    $('[data-poster-custom]').classList.toggle(
      'hidden', sizeSelect.value !== 'custom');
    if (sizeSelect.value === 'custom') return;
    const next = PRESETS.find((p) => p.id === sizeSelect.value);
    if (!next) return;
    commit(() => {
      // Scale layers with the page so the layout survives a size change.
      const sx = next.width / design.width;
      const sy = next.height / design.height;
      design.layers.forEach((layer) => {
        layer.x = round(layer.x * sx);
        layer.y = round(layer.y * sy);
        layer.w = round(layer.w * sx);
        layer.h = round(layer.h * sy);
        if (layer.type === 'text') {
          layer.font_size = Math.max(10, Math.round(layer.font_size * sx));
        }
      });
      design.width = next.width;
      design.height = next.height;
      preset = next;
    });
    syncCustomSizeFields();
    announce(`Size changed to ${next.label}. Layers were scaled to fit.`);
  });
  $('[data-poster-custom-apply]').addEventListener('click', () => {
    const wField = $('[data-poster-custom-w]');
    const hField = $('[data-poster-custom-h]');
    const w = Number(wField.value);
    const h = Number(hField.value);
    const bad = !Number.isInteger(w) || w < 100 || w > 4000 ? wField
      : !Number.isInteger(h) || h < 100 || h > 4000 ? hField : null;
    if (bad) {
      showToast({ type: 'info',
        title: 'Size must be whole numbers, 100 to 4000 pixels each way' });
      markInvalid(bad);
      return;
    }
    preset = { id: 'custom', label: `My own size — ${w} × ${h}`, width: w, height: h };
    commit(() => {
      const sx = w / design.width;
      const sy = h / design.height;
      design.layers.forEach((layer) => {
        layer.x = round(layer.x * sx); layer.y = round(layer.y * sy);
        layer.w = round(layer.w * sx); layer.h = round(layer.h * sy);
        if (layer.type === 'text') {
          layer.font_size = Math.max(10, Math.round(layer.font_size * sx));
        }
      });
      design.width = w;
      design.height = h;
    });
    announce(`Size changed to ${w} × ${h}. Layers were scaled to fit.`);
  });

  // ------------------------------------------------------------- zoom
  $('[data-poster-zoom-in]').addEventListener('click', () => {
    zoom = Math.min(3, (zoom ?? fitScale()) * 1.25);
    renderStage();
  });
  $('[data-poster-zoom-out]').addEventListener('click', () => {
    zoom = Math.max(0.05, (zoom ?? fitScale()) / 1.25);
    renderStage();
  });
  $('[data-poster-grid]').addEventListener('click', (event) => {
    showGrid = !showGrid;
    event.currentTarget.setAttribute('aria-pressed', String(showGrid));
    event.currentTarget.classList.toggle('is-on', showGrid);
    renderStage();
  });
  $('[data-poster-zoom-fit]').addEventListener('click', () => {
    zoom = null;
    renderStage();
  });
  const resizeObserver = new ResizeObserver(() => {
    if (zoom === null && bodyEl.isConnected) renderStage();
  });
  resizeObserver.observe(scrollBox);

  // --------------------------------------------------- drag / handles
  let drag = null;
  stage.addEventListener('pointerdown', (event) => {
    const layerEl = event.target.closest('[data-poster-layer]');
    if (!layerEl) {
      if (selectedId) { selectedId = null; renderAll(); }
      return;
    }
    const layer = design.layers.find((l) => l.id === layerEl.dataset.posterLayer);
    if (!layer) return;
    const wasSelected = selectedId === layer.id;
    selectedId = layer.id;
    const handle = event.target.closest('[data-poster-handle]')?.dataset.posterHandle;
    drag = {
      layer,
      mode: handle || 'move',
      startX: event.clientX,
      startY: event.clientY,
      orig: { ...layer },
      snapshot: designJson(),
      moved: false,
    };
    stage.setPointerCapture(event.pointerId);
    if (!wasSelected) renderAll();
    event.preventDefault();
  });
  stage.addEventListener('pointermove', (event) => {
    if (!drag) return;
    const dx = (event.clientX - drag.startX) / scale;
    const dy = (event.clientY - drag.startY) / scale;
    if (Math.abs(dx) + Math.abs(dy) < 1) return;
    drag.moved = true;
    const { layer, orig } = drag;
    if (drag.mode === 'move') {
      if (event.altKey) {
        guides = [];
        layer.x = round(orig.x + dx);
        layer.y = round(orig.y + dy);
      } else {
        const snapped = snapLayerPosition(
          layer, orig.x + dx, orig.y + dy);
        layer.x = snapped.x;
        layer.y = snapped.y;
        guides = snapped.lines;
      }
    } else if (drag.mode === 'resize') {
      const rad = (-orig.rotation * Math.PI) / 180;
      const localX = dx * Math.cos(rad) - dy * Math.sin(rad);
      const localY = dx * Math.sin(rad) + dy * Math.cos(rad);
      layer.w = round(Math.max(8, orig.w + localX));
      layer.h = round(Math.max(4, orig.h + localY));
      if (layer.type === 'text' && orig.w) {
        layer.font_size = Math.max(10, Math.round(
          orig.font_size * (layer.w / orig.w)));
      }
    } else if (drag.mode === 'rotate') {
      const rect = stage.getBoundingClientRect();
      const cx = rect.left + (orig.x + orig.w / 2) * scale;
      const cy = rect.top + (orig.y + orig.h / 2) * scale;
      const angle = Math.atan2(event.clientY - cy, event.clientX - cx)
        * 180 / Math.PI + 90;
      layer.rotation = Math.round(((angle + 540) % 360) - 180);
    }
    renderStage();
  });
  const endDrag = () => {
    guides = [];
    if (!drag) return;
    if (drag.moved) {
      history.push(drag.snapshot);
      if (history.length > 60) history.shift();
      future = [];
    }
    drag = null;
    renderAll();
  };
  stage.addEventListener('pointerup', endDrag);
  stage.addEventListener('pointercancel', endDrag);
  stage.addEventListener('dblclick', (event) => {
    const layerEl = event.target.closest('[data-poster-layer]');
    const layer = layerEl
      && design.layers.find((l) => l.id === layerEl.dataset.posterLayer);
    if (layer?.type === 'text') {
      selectedId = layer.id;
      renderAll();
      const input = $('[data-poster-props] [data-prop="text"]');
      input?.focus();
      input?.select();
    }
  });

  stage.addEventListener('keydown', (event) => {
    const layer = selected();
    const mod = event.ctrlKey || event.metaKey;
    if (mod && event.key.toLowerCase() === 'z') {
      event.preventDefault();
      (event.shiftKey ? redo : undo)();
      return;
    }
    if (mod && event.key.toLowerCase() === 'y') {
      event.preventDefault();
      redo();
      return;
    }
    if (mod && event.key.toLowerCase() === 'd') {
      // P15-CREATIVE: Ctrl+D duplicates the selected layer (the
      // Duplicate button's keyboard twin); undo removes the copy.
      event.preventDefault();
      const current = selected();
      if (!current) return;
      if (design.layers.length >= 100) {
        announce('This poster holds at most 100 layers. Delete a layer first.');
        return;
      }
      commit(() => {
        const copy = JSON.parse(JSON.stringify(current));
        copy.id = newLayerId();
        copy.name = `${current.name} copy`.slice(0, 80);
        copy.x = round(copy.x + 32);
        copy.y = round(copy.y + 32);
        design.layers.splice(design.layers.indexOf(current) + 1, 0, copy);
        selectedId = copy.id;
      });
      announce('Layer duplicated. Undo removes the copy.');
      stage.focus();
      return;
    }
    if (!layer) return;
    const step = event.shiftKey ? 10 : 1;
    const moves = {
      ArrowLeft: [-step, 0], ArrowRight: [step, 0],
      ArrowUp: [0, -step], ArrowDown: [0, step],
    };
    if (moves[event.key]) {
      event.preventDefault();
      commit(() => {
        layer.x = round(layer.x + moves[event.key][0]);
        layer.y = round(layer.y + moves[event.key][1]);
      });
      stage.focus();
    } else if (event.key === 'Delete' || event.key === 'Backspace') {
      event.preventDefault();
      commit(() => {
        design.layers = design.layers.filter((l) => l.id !== layer.id);
        selectedId = null;
      });
      announce('Layer deleted. Undo brings it back.');
      stage.focus();
    } else if (event.key === '[' || event.key === ']') {
      event.preventDefault();
      const index = design.layers.indexOf(layer);
      const target = index + (event.key === ']' ? 1 : -1);
      if (target < 0 || target >= design.layers.length) {
        announce(event.key === ']'
          ? 'That layer is already at the front.'
          : 'That layer is already at the back.');
        return;
      }
      commit(() => {
        [design.layers[index], design.layers[target]] =
          [design.layers[target], design.layers[index]];
      });
      stage.focus();
    }
  });

  // -------------------------------------------------------- undo/redo
  function undo() {
    if (!history.length) return;
    future.push(designJson());
    design = JSON.parse(history.pop());
    if (!design.layers.some((l) => l.id === selectedId)) selectedId = null;
    syncCustomSizeFields();
    renderAll();
    announce('Undone.');
  }
  function redo() {
    if (!future.length) return;
    history.push(designJson());
    design = JSON.parse(future.pop());
    if (!design.layers.some((l) => l.id === selectedId)) selectedId = null;
    syncCustomSizeFields();
    renderAll();
    announce('Redone.');
  }
  $('[data-poster-undo]').addEventListener('click', undo);
  $('[data-poster-redo]').addEventListener('click', redo);

  // -------------------------------------------------------- save/open
  $('[data-poster-title]').addEventListener('input', (e) => {
    title = e.target.value;
    syncDirty();
  });

  async function refreshSavedList() {
    const select = $('[data-poster-open-list]');
    const retry = $('[data-poster-open-retry]');
    const note = $('[data-poster-open-note]');
    try {
      const data = await (await apiGet('/artifacts?type=poster&limit=50')).json();
      if (!bodyEl.isConnected) return;
      // RAS-D: read the pick after the fetch — a pick made
      // while refreshing was restored over by the older one.
      const chosenBefore = select.value;
      if (!Array.isArray(data.artifacts)) throw new Error('bad posters answer');
      const posters = data.artifacts.filter((p) => p && typeof p === 'object' && p.id != null)
        .map((p) => ({ ...p, title: String(p.title || 'Untitled poster') }));
      select.innerHTML = posters.length
        ? posters.map((p) => `<option value="${escapeHtml(p.id)}">${escapeHtml(p.title)}</option>`).join('')
        : '<option value="">No saved posters yet</option>';
      select.disabled = !posters.length;
      select.title = posters.length ? '' : 'No saved posters yet — Save poster keeps one here';
      select.removeAttribute('aria-busy');
      // Keep the poster the user had picked; only fall back to the
      // open one when that pick is gone.
      if (chosenBefore && posters.some((p) => String(p.id) === chosenBefore)) {
        select.value = chosenBefore;
      } else if (artifactId) select.value = artifactId;
      const openBtn = $('[data-poster-open]');
      if (openBtn && !opBusy) { openBtn.disabled = !posters.length; openBtn.title = posters.length ? '' : 'No saved posters yet — Save poster keeps one here'; }
      retry?.classList.add('hidden');
      // The 50 cap was silent: older posters looked deleted.
      if (note) note.removeAttribute('data-poster-saved-stale');
      if (note) note.textContent = posters.length >= 50
        ? 'Showing your newest 50 saved posters.'
        : '';
    } catch {
      if (bodyEl.isConnected) {
        // P46-UI39: a failed refresh keeps the saved posters already
        // listed, labelled — wiping them read as "all deleted".
        const shown = [...select.options].some((o) => o.value);
        if (!shown) {
          select.innerHTML = '<option value="">Saved posters could not be loaded</option>';
          const openBtn = $('[data-poster-open]');
          if (openBtn) openBtn.disabled = true;
        }
        select.removeAttribute('aria-busy');
        if (note) {
          note.setAttribute('data-poster-saved-stale', '');
          note.textContent = shown
            ? 'The saved-poster list could not be refreshed — the posters shown may be out of date.'
            : 'Your saved posters are still there — this list just could not load.';
        }
        retry?.classList.remove('hidden');
      }
    }
  }
  $('[data-poster-open-retry]').addEventListener('click', async (e) => {
    const btn = e.currentTarget;
    if (btn.disabled) return;
    btn.disabled = true;
    await refreshSavedList();
    btn.disabled = false;
    if (btn.classList.contains('hidden')) {
      ($('[data-poster-open-list]').disabled
        ? $('[data-poster-save]') : $('[data-poster-open]'))?.focus();
    } else btn.focus();
  });

  async function confirmDiscard(action) {
    if (savedJson === designJson() && title === savedTitle) return true;
    return showConfirmDialog({
      title: `Discard unsaved poster changes?`,
      message: `Your unsaved changes will be permanently removed before you ${action}.`,
      confirmLabel: 'Discard changes',
    });
  }

  $('[data-poster-save]').addEventListener('click', async () => {
    if (opBusy) return;
    // Snapshot exactly what is sent: edits made while saving stay
    // unsaved instead of being marked saved by the late response.
    const content = designJson();
    const snapshotTitle = title;
    setOpBusy(true);
    try {
      if (artifactId) {
        // P51-AUTO-AGENT: one intent per poster save, kept
        // while the outcome is unknown.
        saveIntentKey = saveIntentKey || globalThis.crypto?.randomUUID?.() || `k-${Date.now()}-${Math.random().toString(36).slice(2)}`;
        const data = await (await apiPut(`/artifacts/${artifactId}`, {
          title: snapshotTitle.trim() || 'Untitled poster', content,
          expected_version: version, idempotency_key: saveIntentKey,
        })).json();
        saveIntentKey = null;
        if (data?.version == null) throw new Error('The save did not return a version, so Sangam cannot mark this poster saved. Your page here is untouched — try Save again.');
        version = data.version;
      } else {
        // RAT-D: the first save had no intent key, so a lost
        // response retried into a second copy of the poster.
        saveIntentKey = saveIntentKey || globalThis.crypto?.randomUUID?.() || `k-${Date.now()}-${Math.random().toString(36).slice(2)}`;
        const data = await (await apiPost('/artifacts', {
          title: snapshotTitle.trim() || 'Untitled poster', type: 'poster', content,
          idempotency_key: saveIntentKey,
        })).json();
        saveIntentKey = null;
        if (!data?.id) throw new Error('The save did not return a poster id, so Sangam cannot mark this poster saved. Check the Open list before saving again, so you do not make a copy.');
        artifactId = data.id;
        version = data.version;
      }
      savedJson = content;
      savedTitle = snapshotTitle;
      const newer = designJson() !== content || title !== snapshotTitle;
      showToast({ type: 'success', title: 'Poster saved',
                  message: newer
                    ? 'Saved as it was when you pressed Save — your newer changes are not saved yet.'
                    : 'Find it here under Open, and in Work → Saved outputs.' });
      await refreshSavedList();
      renderAll();
    } catch (err) {
      showToast({ type: 'error', title: 'Could not save poster',
                  message: err?.status === 409
                    ? 'This poster changed somewhere else. Open it again to get the newest version — your page here is untouched.'
                    : (err?.message || String(err)) });
    } finally {
      setOpBusy(false);
    }
  });

  $('[data-poster-open]').addEventListener('click', async () => {
    if (opBusy) return;
    const id = $('[data-poster-open-list]').value;
    if (!id) {
      showToast({ type: 'info', title: 'Save a poster first, then it appears here' });
      return;
    }
    // RAS-D: snapshot before the confirm, so edits typed
    // while deciding get the discard choice below too.
    // RBA-D: the saved-poster pick snapshots too — a
    // different pick made while deciding/fetching was
    // discarded unnamed when the earlier poster opened.
    const beforeJson = designJson();
    const beforeTitle = title;
    const pickSnapshot = id;
    // RAT-D: guard before the confirm — a double-click opened
    // two confirms (media/document delete twin).
    setOpBusy(true);
    if (!(await confirmDiscard('open another poster'))) {
      setOpBusy(false);
      return;
    }
    if ($('[data-poster-open-list]').value !== pickSnapshot) {
      setOpBusy(false);
      showToast({ type: 'info',
        message: 'Your saved-poster pick changed while you were deciding, so the earlier poster was not opened. Your newer pick is kept.' });
      return;
    }
    try {
      const data = await (await apiFetch(`/artifacts/${encodeURIComponent(id)}`)).json();
      if (!data?.id) throw new Error('That saved poster did not come back properly. Your page here is untouched.');
      const parsed = JSON.parse(data.content);
      if (!isUsableDesign(parsed)) {
        throw new Error('That saved poster is damaged and cannot be opened. Your page here is untouched.');
      }
      if ($('[data-poster-open-list]').value !== pickSnapshot) {
        showToast({ type: 'info',
          message: 'Your saved-poster pick changed while that poster was opening, so the earlier poster was not opened. Your newer pick is kept.' });
        return;
      }
      if (designJson() !== beforeJson || title !== beforeTitle) {
        // Words typed while it opened get the same discard choice.
        // RBA-D: snapshot for this confirm too — changes made
        // while deciding it were discarded unnamed.
        const decidingJson = designJson();
        const decidingTitle = title;
        const approved = await showConfirmDialog({
          title: 'Discard the changes you just made?',
          message: 'This page changed while that poster was opening. Opening it will permanently remove those newer changes.',
          confirmLabel: 'Discard changes',
        });
        if (!approved) return;
        if (designJson() !== decidingJson
            || title !== decidingTitle
            || $('[data-poster-open-list]').value !== pickSnapshot) {
          showToast({ type: 'info',
            message: 'Your poster changed while you were deciding, so the earlier poster was not opened. Your newer page and pick are kept.' });
          return;
        }
      }
      designEpoch += 1;
      design = parsed;
      artifactId = data.id;
      version = data.version;
      title = data.title || 'Untitled poster';
      savedTitle = title;
      savedJson = designJson();
      $('[data-poster-title]').value = title;
      const match = PRESETS.find(
        (p) => p.width === design.width && p.height === design.height);
      preset = match || { id: 'custom', label: 'My own size', width: design.width, height: design.height };
      sizeSelect.value = match ? match.id : 'custom';
      $('[data-poster-custom]').classList.toggle('hidden', Boolean(match));
      syncCustomSizeFields();
      selectedId = null;
      history = [];
      future = [];
      zoom = null;
      renderAll();
      announce(`Opened ${title}.`);
    } catch (err) {
      showToast({ type: 'error', title: 'Could not open that poster',
                  message: err?.message || String(err) });
    } finally {
      setOpBusy(false);
    }
  });

  $('[data-poster-new]').addEventListener('click', async () => {
    if (opBusy) return;
    // RAS-D: edits typed while the discard confirm was open
    // were discarded with the page it named.
    const beforeJson = designJson();
    const beforeTitle = title;
    setOpBusy(true); // RAT-D: guard before the confirm, as Open.
    if (!(await confirmDiscard('start a new poster'))) {
      setOpBusy(false);
      return;
    }
    if (designJson() !== beforeJson || title !== beforeTitle) {
      setOpBusy(false);
      showToast({ type: 'info',
        title: 'Your poster changed while you were deciding, so it was kept.' });
      return;
    }
    designEpoch += 1;
    design = starterDesign('announcement', preset);
    artifactId = null;
    version = null;
    title = 'Untitled poster';
    savedTitle = title;
    savedJson = designJson();
    $('[data-poster-title]').value = title;
    selectedId = null;
    history = [];
    future = [];
    syncCustomSizeFields();
    renderAll();
    setOpBusy(false);
    announce('New poster started.');
  });

  $('[data-poster-delete]').addEventListener('click', async () => {
    if (!artifactId || opBusy) return;
    // RAQ-D: capture the poster the confirm names before it —
    // reading id/title after it could delete a poster opened
    // while deciding. RAP-D: the page as deleted, so Undo
    // re-links to that saved state, not a later page.
    const deletedId = artifactId;
    const deletedVersion = version;
    const deletedJson = designJson();
    const deletedTitle = title;
    setOpBusy(true); // RAT-D: guard before the confirm, as Open.
    const approved = await showConfirmDialog({
      title: `Delete "${deletedTitle}" and all its versions?`,
      message: 'You can undo this straight after deleting — the saved poster and its versions come back. The page on screen stays until you leave.',
      confirmLabel: 'Delete',
    });
    if (!approved) { setOpBusy(false); return; }
    try {
      const deleted = await (await apiDelete(
        `/artifacts/${deletedId}`)).json().catch(() => ({}));
      // Only unlink the page if it is still that poster.
      if (artifactId === deletedId) {
        artifactId = null;
        version = null;
        savedJson = null;
      }
      showToast({ type: 'success', title: 'Saved poster deleted',
        message: deleted.undo_journal_id
          ? 'Undo brings it back with its versions.'
          : 'It was too large to keep an undo copy.',
        ...(deleted.undo_journal_id ? { action: {
          label: 'Undo', run: async () => {
            try {
              const result = await (await apiFetch(
                `/undo/${encodeURIComponent(deleted.undo_journal_id)}`,
                { method: 'POST',
                  headers: { 'Content-Type': 'application/json' },
                  body: '{}' })).json();
              const editedSince = designJson() !== deletedJson
                || title !== deletedTitle;
              showToast({ type: 'success', title: 'Undone',
                message: (result.message || '')
                  + (editedSince
                    ? ' Your newer changes on this page are not saved yet.'
                    : '') });
              if (!bodyEl.isConnected) return;
              // Re-link the page on screen to the restored poster
              // when nothing else was opened meanwhile, so the
              // next Save updates it instead of making a copy.
              // RAP-D: saved state is the deleted page — edits
              // made since the delete stay unsaved, not marked
              // saved by the undo.
              if (!artifactId) {
                artifactId = deletedId;
                version = deletedVersion;
                savedJson = deletedJson;
                savedTitle = deletedTitle;
              }
              await refreshSavedList();
              renderAll();
            } catch (err) {
              showToast({ type: 'error', title: 'Could not undo',
                message: err?.message || String(err) });
            }
          } } } : {}) });
      await refreshSavedList();
      renderAll();
    } catch (err) {
      showToast({ type: 'error', title: 'Could not delete poster',
                  message: err?.message || String(err) });
    } finally {
      setOpBusy(false);
    }
  });

  // ------------------------------------------------------------ export
  async function download(kind) {
    if (opBusy) return;
    // Snapshot: the file is the poster as it was when pressed, even
    // if editing continues while it renders.
    const snapshot = JSON.parse(designJson());
    const snapshotTitle = title;
    // RAM judge: the size pick stays live while rendering too.
    const requestedScale = (kind === 'png' || kind === 'jpg')
      ? String($('[data-poster-png-scale]').value || 1) : null;
    setOpBusy(true);
    try {
      const payload = { design: snapshot };
      if (requestedScale !== null) {
        payload.scale = Number(requestedScale);
        payload.format = kind;
      }
      const response = await apiPost(
        `/posters/export-${kind === 'svg' ? 'svg' : 'png'}`, payload);
      const blob = await response.blob();
      if (blob.size === 0) throw new Error('The download came back empty, so nothing was saved to your device. Try again.');
      // RX-B: \w stripped every non-English title — a Hindi
      // poster downloaded as '-.png'. Keep the person's own
      // letters, like the document source export does.
      const base = (snapshotTitle.trim() || 'poster')
        .replace(/[^\p{L}\p{M}\p{N}_-]+/gu, '-')
        .replace(/^-+|-+$/g, '').toLowerCase() || 'poster';
      const name = `${base}.${kind}`;
      // RAV-D: a 200 error page saved as the poster file.
      // RAZ-D: image/svg+xml is the genuine poster SVG —
      // the +xml guard refused every SVG download whole;
      // a text/plain or type-less error body saved as the
      // PNG/JPG/SVG beside it.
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
        throw new Error('The download came back as an error page, so nothing was saved to your device. Sign in again, then retry.');
      }
      downloadBlob(blob, name);
      announce(`${kind.toUpperCase()} downloaded.`);
      // RAM-D: editing stays live while the file renders, so
      // changes made meanwhile are not in it — name the
      // earlier poster instead of letting the file pass as
      // the page now on screen (diagram exports already do).
      const newer = designJson() !== JSON.stringify(snapshot);
      // RAP-D: a title-only change was named "earlier poster";
      // the file carries the earlier title, so say that.
      const titleChanged = title !== snapshotTitle;
      const scaleChanged = requestedScale !== null
        && String($('[data-poster-png-scale]').value || 1)
          !== requestedScale;
      const notes = [
        newer ? 'It holds the earlier poster — your newer changes are not in the file. Download again for the page now on screen.' : '',
        titleChanged ? 'It holds the earlier title — download again for the title now on screen.' : '',
        scaleChanged ? 'It holds the earlier size — download again for the size now picked.' : '',
      ].filter(Boolean);
      showToast({ type: 'success', title: `Downloaded ${name}`,
        message: notes.length ? notes.join(' ') : undefined });
    } catch (err) {
      // RAQ-D: the reason alone left it unclear whether a
      // file had landed; say plainly nothing was downloaded.
      const reason = err?.message || String(err);
      showToast({ type: 'error', title: `Could not download ${kind.toUpperCase()}`,
                  message: reason.includes('Nothing was downloaded')
                    ? reason : `${reason} Nothing was downloaded.` });
    } finally {
      setOpBusy(false);
    }
  }
  $('[data-poster-png]').addEventListener('click', () => download('png'));
  $('[data-poster-jpg]').addEventListener('click', () => download('jpg'));
  $('[data-poster-svg]').addEventListener('click', () => download('svg'));

  // RAF-D: the download-size pick reset on reload beside the
  // kept page (3x came back 1x, measured desktop + 390px).
  wireFormDraft(bodyEl, 'poster-download', {
    only: '[data-poster-png-scale]',
  });
  // RAC-D: put the kept page back, but only over the pristine
  // starter — never over work already on screen.
  wireExtraDraft(bodyEl, 'poster', (saved) => {
    if (!saved || artifactId || title !== 'Untitled poster'
        || savedJson !== designJson() || history.length
        || typeof saved.designJson !== 'string'
        || typeof saved.title !== 'string' || saved.title.length > 200
        || (saved.artifactId !== null
          && typeof saved.artifactId !== 'string')
        || (saved.version !== null
          && !Number.isFinite(saved.version))
        || (saved.savedJson !== null
          && typeof saved.savedJson !== 'string')
        || typeof saved.savedTitle !== 'string') return;
    let parsed;
    try { parsed = JSON.parse(saved.designJson); } catch { return; }
    if (!isUsableDesign(parsed)) return;
    design = parsed;
    title = saved.title;
    artifactId = saved.artifactId;
    version = saved.version;
    savedJson = saved.savedJson;
    savedTitle = saved.savedTitle;
    $('[data-poster-title]').value = title;
    const match = PRESETS.find(
      (presetOption) => presetOption.width === design.width
        && presetOption.height === design.height);
    preset = match || {
      id: 'custom', label: 'My own size',
      width: design.width, height: design.height,
    };
    const sizeField = $('[data-poster-size]');
    if (sizeField) sizeField.value = match ? match.id : 'custom';
    $('[data-poster-custom]')?.classList.toggle('hidden', Boolean(match));
    syncCustomSizeFields();
    selectedId = null;
    history = [];
    future = [];
    renderAll();
    announce('Your unsaved poster is back, as you left it.');
  });
  renderAll();
  void refreshSavedList();
  void refreshFiles();
  return () => resizeObserver.disconnect();
}
