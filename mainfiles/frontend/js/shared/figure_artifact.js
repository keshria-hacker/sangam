/**
 * figure_artifact.js — SVG isometric explainer figures (Phase 3 P3-23,
 * reference #89 wheresryan22/anatomy, ADAPT, SVG-only).
 *
 * A figure artifact's content is its JSON model (see
 * backend/isometric_figures.py): state variables, axis-aligned box
 * parts, readouts computed from the same model. This module projects
 * the model to SVG — the same 2:1 dimetric math the backend audit
 * uses (`sx = (x - y) * COS30 * SCALE`,
 * `sy = (x + y) * 0.5 * SCALE - z * SCALE`), paints parts back to
 * front, shades each part in four tones resolved from live theme
 * tokens, and wires pointer/keyboard interaction with eased motion.
 *
 * SVG-only: no canvas, no WebGL, no scripts — a figure that needs
 * them is rejected by the backend validator before it can be saved.
 * Every number shown comes from the same model that moves the parts:
 * readouts are evaluated from the target state the moment it changes,
 * while the parts ease toward it (or snap under reduced motion).
 */
import { apiPost } from './http.js';
import { showToast } from './toast.js';
import { escapeHtml } from './utils.js';

console.log('[Module] shared/figure_artifact.js loaded');

export const FIGURE_SCALE = 16;
const ISO_COS = 0.8660254037844386;
const MARGIN = 28;
const DRAG_PX_PER_STEP = 24;
const EASE_MS = 180;

// Tone role -> the theme token the base colour is read from at render
// time, so light and dark themes both work (D-P323-4).
const TONE_TOKENS = {
  brass: '--accent',
  steel: '--text-secondary',
  pin: '--text-primary',
  spring: '--info',
  key: '--warning',
};
const TONE_FALLBACKS = {
  brass: '#96501A',
  steel: '#5F594F',
  pin: '#201D17',
  spring: '#2F6FB3',
  key: '#965F19',
};

export function projectIso(x, y, z) {
  return [
    (x - y) * ISO_COS * FIGURE_SCALE,
    (x + y) * 0.5 * FIGURE_SCALE - z * FIGURE_SCALE,
  ];
}

// ------------------------------------------------------------------
// Tiny expression evaluator — the JS mirror of
// backend/isometric_figures.py evaluate_expr (same grammar, same
// conformance cases): numbers, identifiers, + - * / %, parens, unary
// minus, comparisons (== != < <= > >=, yielding 0/1 so they can be
// summed), and min/max/abs. Booleans coerce to 0/1 in arithmetic.
// ------------------------------------------------------------------
function tokenizeFigureExpr(expr) {
  const tokens = [];
  const re = /\s*(?:(\d+(?:\.\d+)?)|([A-Za-z_][A-Za-z0-9_]*)|(==|!=|<=|>=|[+\-*/%(),<>]))/y;
  let lastIndex = 0;
  while (lastIndex < expr.length) {
    re.lastIndex = lastIndex;
    const match = re.exec(expr);
    if (!match || match.index !== lastIndex) {
      throw new Error(`Cannot parse expression near ${JSON.stringify(expr.slice(lastIndex, lastIndex + 12))}.`);
    }
    lastIndex = re.lastIndex;
    if (match[1] !== undefined) tokens.push(['num', match[1]]);
    else if (match[2] !== undefined) tokens.push(['name', match[2]]);
    else tokens.push(['op', match[3]]);
  }
  tokens.push(['end', '']);
  return tokens;
}

export function evaluateFigureExpr(expr, env) {
  if (typeof expr !== 'string' || !expr.trim()) {
    throw new Error('A readout expression must be a non-empty string.');
  }
  if (expr.length > 400) throw new Error('A readout expression is too long (max 400 characters).');
  const tokens = tokenizeFigureExpr(expr);
  let pos = 0;
  const peek = () => tokens[pos];
  const take = (kind, value) => {
    const token = tokens[pos];
    if (kind !== undefined && token[0] !== kind) throw new Error(`Expected ${kind}, found ${JSON.stringify(token[1])}.`);
    if (value !== undefined && token[1] !== value) throw new Error(`Expected ${JSON.stringify(value)}, found ${JSON.stringify(token[1])}.`);
    pos += 1;
    return token;
  };
  const toNum = (v) => (typeof v === 'boolean' ? (v ? 1 : 0) : v);
  function parseComparison() {
    let left = parseAdditive();
    while (peek()[0] === 'op' && ['==', '!=', '<', '<=', '>', '>='].includes(peek()[1])) {
      const op = take('op')[1];
      const right = parseAdditive();
      const a = toNum(left);
      const b = toNum(right);
      left = { '==': a === b, '!=': a !== b, '<': a < b, '<=': a <= b, '>': a > b, '>=': a >= b }[op];
    }
    return left;
  }
  function parseAdditive() {
    let value = parseMultiplicative();
    while (peek()[0] === 'op' && ['+', '-'].includes(peek()[1])) {
      const op = take('op')[1];
      const rhs = parseMultiplicative();
      value = op === '+' ? toNum(value) + toNum(rhs) : toNum(value) - toNum(rhs);
    }
    return value;
  }
  function parseMultiplicative() {
    let value = parseUnary();
    while (peek()[0] === 'op' && ['*', '/', '%'].includes(peek()[1])) {
      const op = take('op')[1];
      const rhs = parseUnary();
      if (op === '*') value = toNum(value) * toNum(rhs);
      else if (op === '/') {
        if (toNum(rhs) === 0) throw new Error('Division by zero.');
        value = toNum(value) / toNum(rhs);
      } else {
        if (toNum(rhs) === 0) throw new Error('Modulo by zero.');
        value = toNum(value) % toNum(rhs);
      }
    }
    return value;
  }
  function parseUnary() {
    if (peek()[0] === 'op' && peek()[1] === '-') {
      take('op', '-');
      return -toNum(parseUnary());
    }
    return parsePrimary();
  }
  function parsePrimary() {
    const [kind, value] = peek();
    if (kind === 'num') {
      take('num');
      return parseFloat(value);
    }
    if (kind === 'name') {
      take('name');
      if (value === 'true') return true;
      if (value === 'false') return false;
      if (['min', 'max', 'abs'].includes(value) && peek()[0] === 'op' && peek()[1] === '(') {
        take('op', '(');
        const args = [parseComparison()];
        while (peek()[0] === 'op' && peek()[1] === ',') {
          take('op', ',');
          args.push(parseComparison());
        }
        take('op', ')');
        if (value === 'abs') {
          if (args.length !== 1) throw new Error('abs() takes exactly one argument.');
          return Math.abs(toNum(args[0]));
        }
        if (!args.length) throw new Error(`${value}() needs at least one argument.`);
        return value === 'min' ? Math.min(...args.map(toNum)) : Math.max(...args.map(toNum));
      }
      if (!(value in env)) throw new Error(`Unknown identifier ${JSON.stringify(value)}.`);
      return env[value];
    }
    if (peek()[0] === 'op' && peek()[1] === '(') {
      take('op', '(');
      const value = parseComparison();
      take('op', ')');
      return value;
    }
    throw new Error(`Unexpected token ${JSON.stringify(value)}.`);
  }
  const value = parseComparison();
  if (peek()[0] !== 'end') throw new Error(`Unexpected trailing input ${JSON.stringify(peek()[1])}.`);
  if (typeof value === 'number' && !Number.isFinite(value)) {
    throw new Error('A readout evaluated to a non-finite number.');
  }
  return value;
}

// ------------------------------------------------------------------
// Colour: four tones from one live token base (D-P323-4).
// ------------------------------------------------------------------
function parseHex(color) {
  // Six-digit form first: the alternation must try {6} before {3},
  // or '#D99A62' parses as the 3-digit 'D99' -> '#DD9999' (pink brass).
  const match = /#([0-9a-f]{6}|[0-9a-f]{3})/i.exec(color || '');
  if (!match) return null;
  let hex = match[1];
  if (hex.length === 3) hex = [...hex].map((c) => c + c).join('');
  return [parseInt(hex.slice(0, 2), 16), parseInt(hex.slice(2, 4), 16), parseInt(hex.slice(4, 6), 16)];
}

function shade(rgb, amount) {
  // amount > 0 mixes toward white, < 0 toward black.
  const target = amount > 0 ? 255 : 0;
  const t = Math.abs(amount);
  return `rgb(${rgb.map((c) => Math.round(c + (target - c) * t)).join(', ')})`;
}

function resolveToneBases(container) {
  const computed = getComputedStyle(container);
  const bases = {};
  for (const [tone, token] of Object.entries(TONE_TOKENS)) {
    bases[tone] = parseHex(computed.getPropertyValue(token).trim()) || parseHex(TONE_FALLBACKS[tone]);
  }
  return bases;
}

function toneShades(base) {
  return {
    top: shade(base, 0.22),
    left: shade(base, 0),
    right: shade(base, -0.14),
    edge: shade(base, -0.32),
  };
}

// ------------------------------------------------------------------
// Geometry: resolve a part's coordinates against a state, project its
// three visible faces (top, +y left, +x right), depth-sort parts.
// ------------------------------------------------------------------
function resolveCoord(coord, state) {
  if (typeof coord === 'number') return coord;
  if (coord && typeof coord === 'object' && typeof coord.state === 'string') {
    return state[coord.state] * (coord.scale ?? 1) + (coord.offset ?? 0);
  }
  throw new Error(`Invalid coordinate ${JSON.stringify(coord)}.`);
}

function partGeometry(part, state) {
  return {
    at: part.at.map((c) => resolveCoord(c, state)),
    size: part.size.map((c) => resolveCoord(c, state)),
  };
}

function boxFaces(geometry) {
  const [x0, y0, z0] = geometry.at;
  const [w, d, h] = geometry.size;
  const x1 = x0 + w;
  const y1 = y0 + d;
  const z1 = z0 + h;
  const p = (x, y, z) => projectIso(x, y, z);
  return {
    // Visible faces for the camera in the +x/+y octant: top (z1),
    // the +y face (left of the figure), the +x face (right).
    left: [p(x0, y1, z0), p(x1, y1, z0), p(x1, y1, z1), p(x0, y1, z1)],
    right: [p(x1, y0, z0), p(x1, y1, z0), p(x1, y1, z1), p(x1, y0, z1)],
    top: [p(x0, y0, z1), p(x1, y0, z1), p(x1, y1, z1), p(x0, y1, z1)],
  };
}

function depthKey(part, state) {
  const { at } = partGeometry(part, state);
  return [at[0] + at[1], at[2], part.id];
}

function compareDepth(a, b) {
  for (let i = 0; i < 3; i += 1) {
    if (a[i] < b[i]) return -1;
    if (a[i] > b[i]) return 1;
  }
  return 0;
}

function pointsAttr(points) {
  return points.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(' ');
}

function checkFigureModel(model) {
  if (!model || typeof model !== 'object' || model.kind !== 'figure' || model.version !== 1) {
    throw new Error('A figure needs a model object with kind "figure" and version 1.');
  }
  if (!model.title || !Array.isArray(model.parts) || !model.parts.length) {
    throw new Error('A figure needs a title and at least one part.');
  }
  if (!model.state || !Object.keys(model.state).length) {
    throw new Error('A figure needs at least one state variable.');
  }
  if (!Array.isArray(model.readouts) || !model.readouts.length) {
    throw new Error('A figure needs at least one readout.');
  }
}

// ------------------------------------------------------------------
// Renderer.
// ------------------------------------------------------------------
export function renderFigureArtifact(container, content) {
  let model;
  try {
    model = typeof content === 'string' ? JSON.parse(content) : content;
    checkFigureModel(model);
  } catch (err) {
    container.innerHTML = `<p class="settings-hint figure-error">This figure could not be shown: ${escapeHtml(err?.message || String(err))}</p>`;
    return null;
  }
  const sourceText = typeof content === 'string' ? content : JSON.stringify(model);
  container.innerHTML = '';
  container.classList.add('figure-host');

  const stateSpecs = model.state;
  const constants = model.constants || {};
  const target = {};
  const displayed = {};
  for (const [name, spec] of Object.entries(stateSpecs)) {
    target[name] = spec.default;
    displayed[name] = spec.default;
  }
  const controls = Array.isArray(model.controls) ? model.controls : [];
  let selected = 0;

  const figure = document.createElement('figure');
  figure.className = 'figure-card';
  figure.dataset.figureTitle = model.title;
  const head = document.createElement('figcaption');
  head.className = 'figure-head';
  const titleEl = document.createElement('span');
  titleEl.className = 'figure-title';
  titleEl.textContent = model.title;
  head.appendChild(titleEl);
  if (model.concept) {
    const conceptEl = document.createElement('span');
    conceptEl.className = 'figure-concept';
    conceptEl.textContent = model.concept;
    head.appendChild(conceptEl);
  }
  figure.appendChild(head);

  const stage = document.createElement('div');
  stage.className = 'figure-stage';
  stage.tabIndex = 0;
  stage.setAttribute('role', 'group');
  stage.setAttribute('aria-label', `${model.title}. ${model.hint || ''}`);
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.classList.add('figure-svg');
  svg.setAttribute('role', 'img');
  svg.setAttribute('aria-label', model.title);
  stage.appendChild(svg);
  figure.appendChild(stage);

  if (model.hint) {
    const hintEl = document.createElement('p');
    hintEl.className = 'figure-hint';
    hintEl.textContent = model.hint;
    figure.appendChild(hintEl);
  }

  const readoutsEl = document.createElement('dl');
  readoutsEl.className = 'figure-readouts';
  const readoutDds = {};
  for (const readout of model.readouts) {
    const wrapper = document.createElement('div');
    wrapper.className = 'figure-readout';
    const dt = document.createElement('dt');
    dt.textContent = readout.label || readout.id;
    const dd = document.createElement('dd');
    dd.setAttribute('aria-live', 'polite');
    dd.dataset.readoutId = readout.id;
    wrapper.append(dt, dd);
    readoutsEl.appendChild(wrapper);
    readoutDds[readout.id] = dd;
  }
  figure.appendChild(readoutsEl);

  const keysEl = document.createElement('p');
  keysEl.className = 'figure-keys';
  keysEl.textContent = controls.length
    ? '← → choose a part · ↑ ↓ change its value · drag a part up or down · click a part to choose it'
    : 'Drag the figure to explore it';
  figure.appendChild(keysEl);
  container.appendChild(figure);

  // Stable viewBox: bounds over the full sampled state space, so the
  // frame never jumps while parts move.
  const sampleValues = (spec) => [spec.min, spec.default, spec.max];
  const boundStates = [{}];
  for (const [name, spec] of Object.entries(stateSpecs)) {
    const next = [];
    for (const base of boundStates) {
      for (const value of sampleValues(spec)) next.push({ ...base, [name]: value });
    }
    boundStates.length = 0;
    boundStates.push(...next.slice(0, 81));
  }
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  for (const sample of boundStates) {
    for (const part of model.parts) {
      const geometry = partGeometry(part, sample);
      const [x0, y0, z0] = geometry.at;
      const [w, d, h] = geometry.size;
      for (const dx of [0, 1]) {
        for (const dy of [0, 1]) {
          for (const dz of [0, 1]) {
            const [sx, sy] = projectIso(x0 + dx * w, y0 + dy * d, z0 + dz * h);
            minX = Math.min(minX, sx);
            maxX = Math.max(maxX, sx);
            minY = Math.min(minY, sy);
            maxY = Math.max(maxY, sy);
          }
        }
      }
    }
  }
  const viewW = Math.ceil(maxX - minX) + MARGIN * 2;
  const labelExtra = model.parts.some((p) => p.label) ? 18 : 0;
  const viewH = Math.ceil(maxY - minY) + MARGIN * 2 + labelExtra;
  // Points stay in raw projected coordinates; the viewBox origin does
  // the positioning (translating the points as well would double-shift
  // the figure off the card).
  svg.setAttribute('viewBox',
    `${Math.floor(minX - MARGIN)} ${Math.floor(minY - MARGIN - labelExtra)} ${viewW} ${viewH}`);

  // Part groups, painted back to front (depth key at the default state).
  const sortedParts = [...model.parts].sort((a, b) => compareDepth(depthKey(a, target), depthKey(b, target)));
  const svgNS = 'http://www.w3.org/2000/svg';
  const partGroups = new Map();
  const partLabelEls = new Map();
  const labelsGroup = document.createElementNS(svgNS, 'g');
  labelsGroup.classList.add('figure-labels');
  for (const part of sortedParts) {
    const group = document.createElementNS(svgNS, 'g');
    group.classList.add('figure-part');
    group.dataset.partId = part.id;
    group.dataset.depth = String(depthKey(part, target)[0]);
    const faces = {};
    for (const face of ['left', 'right', 'top']) {
      const polygon = document.createElementNS(svgNS, 'polygon');
      polygon.classList.add('figure-face', `figure-face-${face}`);
      polygon.dataset.face = face;
      group.appendChild(polygon);
      faces[face] = polygon;
    }
    if (part.label) {
      // Labels are annotations, not part of the 3D scene: they live in
      // a separate group painted after every part, so a part in front
      // can never cover a part behind it. (Labels inside their own
      // part's group were hidden by the pin stacks in front of the
      // plug and key — only "Body" survived.)
      const text = document.createElementNS(svgNS, 'text');
      text.classList.add('figure-label');
      text.setAttribute('text-anchor', 'middle');
      text.textContent = part.label;
      labelsGroup.appendChild(text);
      partLabelEls.set(part.id, text);
    }
    group.addEventListener('click', () => {
      const index = controls.findIndex((c) => (c.parts || []).includes(part.id));
      if (index >= 0) selectControl(index);
    });
    svg.appendChild(group);
    partGroups.set(part.id, { group, faces, part });
  }
  // The label overlay goes on top of every part group.
  svg.appendChild(labelsGroup);

  let toneBases = resolveToneBases(container);
  function applyTones() {
    for (const { group, faces, part } of partGroups.values()) {
      const shades = toneShades(toneBases[part.tone] || toneBases.steel);
      faces.top.setAttribute('fill', shades.top);
      faces.left.setAttribute('fill', shades.left);
      faces.right.setAttribute('fill', shades.right);
      for (const polygon of Object.values(faces)) polygon.setAttribute('stroke', shades.edge);
    }
  }
  applyTones();
  // Re-tint a figure already on screen when the theme changes.
  const themeObserver = new MutationObserver(() => {
    toneBases = resolveToneBases(container);
    applyTones();
  });
  themeObserver.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });

  function evaluateReadouts(state) {
    const env = { ...constants, ...state };
    const values = {};
    for (const readout of model.readouts) {
      const value = evaluateFigureExpr(readout.expr, env);
      env[readout.id] = value;
      values[readout.id] = value;
    }
    return values;
  }

  function formatReadout(readout, value) {
    if (readout.map && typeof value === 'boolean') {
      return readout.map[String(value)] ?? String(value);
    }
    if (typeof readout.format === 'string') {
      return readout.format.replace('{value}', String(typeof value === 'boolean' ? (value ? 1 : 0) : value));
    }
    return String(value);
  }

  function updateReadouts() {
    const values = evaluateReadouts(target);
    for (const readout of model.readouts) {
      const dd = readoutDds[readout.id];
      if (dd) dd.textContent = formatReadout(readout, values[readout.id]);
    }
    return values;
  }

  function drawParts(state, readoutValues) {
    for (const { group, faces, part } of partGroups.values()) {
      const geometry = partGeometry(part, state);
      const polygons = boxFaces(geometry);
      for (const face of ['left', 'right', 'top']) {
        faces[face].setAttribute('points', pointsAttr(polygons[face]));
      }
      const labelEl = partLabelEls.get(part.id);
      if (labelEl) {
        const cx = geometry.at[0] + geometry.size[0] / 2;
        const cy = geometry.at[1] + geometry.size[1] / 2;
        const cz = geometry.at[2] + geometry.size[2];
        const [sx, sy] = projectIso(cx, cy, cz);
        labelEl.setAttribute('x', String(sx));
        labelEl.setAttribute('y', String(sy - 8));
      }
      if (part.turns_when) {
        // The part turns when its readout is true (the lock plug at
        // 4/4). The rotation itself is CSS (transform-box: fill-box,
        // origin at the part's own centre — see style.css); this only
        // toggles the class.
        const turns = readoutValues?.[part.turns_when] === true;
        group.classList.toggle('figure-turns', turns);
      }
    }
  }

  function selectControl(index) {
    if (!controls.length) return;
    selected = Math.max(0, Math.min(controls.length - 1, index));
    for (const { group } of partGroups.values()) group.classList.remove('figure-selected');
    for (const partId of controls[selected].parts || []) {
      partGroups.get(partId)?.group.classList.add('figure-selected');
    }
    stage.setAttribute('aria-label',
      `${model.title}. Selected: ${controls[selected].label || controls[selected].state}. ${model.hint || ''}`);
  }

  function setValue(name, value) {
    const spec = stateSpecs[name];
    if (!spec) return;
    const clamped = Math.max(spec.min, Math.min(spec.max, value));
    if (clamped === target[name]) return;
    target[name] = clamped;
    updateReadouts();
    startEasing();
  }

  const reduceMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
  let easing = false;
  function startEasing() {
    if (reduceMotion) {
      Object.assign(displayed, target);
      drawParts(displayed, evaluateReadouts(target));
      return;
    }
    if (easing) return;
    easing = true;
    const start = performance.now();
    const from = { ...displayed };
    const tick = (now) => {
      const t = Math.min(1, (now - start) / EASE_MS);
      const eased = 1 - (1 - t) * (1 - t) * (1 - t);
      let done = t >= 1;
      for (const name of Object.keys(target)) {
        displayed[name] = from[name] + (target[name] - from[name]) * eased;
        if (Math.abs(displayed[name] - target[name]) > 0.005) done = false;
      }
      drawParts(displayed, evaluateReadouts(target));
      if (!done) requestAnimationFrame(tick);
      else {
        Object.assign(displayed, target);
        drawParts(displayed, evaluateReadouts(target));
        easing = false;
      }
    };
    requestAnimationFrame(tick);
  }

  stage.addEventListener('keydown', (event) => {
    if (!controls.length) return;
    const control = controls[selected];
    const spec = stateSpecs[control.state];
    if (!spec) return;
    if (event.key === 'ArrowLeft') {
      event.preventDefault();
      selectControl(selected - 1);
    } else if (event.key === 'ArrowRight') {
      event.preventDefault();
      selectControl(selected + 1);
    } else if (event.key === 'ArrowUp') {
      event.preventDefault();
      setValue(control.state, target[control.state] + (spec.step || 1));
    } else if (event.key === 'ArrowDown') {
      event.preventDefault();
      setValue(control.state, target[control.state] - (spec.step || 1));
    }
  });

  let drag = null;
  svg.addEventListener('pointerdown', (event) => {
    const group = event.target.closest?.('.figure-part');
    const index = group ? controls.findIndex((c) => (c.parts || []).includes(group.dataset.partId)) : -1;
    if (index >= 0) selectControl(index);
    if (index < 0 || !controls.length) return;
    const control = controls[selected];
    drag = { control, startY: event.clientY, startValue: target[control.state] };
    svg.setPointerCapture?.(event.pointerId);
    event.preventDefault();
  });
  svg.addEventListener('pointermove', (event) => {
    if (!drag) return;
    const spec = stateSpecs[drag.control.state];
    const steps = Math.round((drag.startY - event.clientY) / DRAG_PX_PER_STEP);
    setValue(drag.control.state, drag.startValue + steps * (spec.step || 1));
  });
  const endDrag = () => { drag = null; };
  svg.addEventListener('pointerup', endDrag);
  svg.addEventListener('pointercancel', endDrag);

  selectControl(0);
  updateReadouts();
  drawParts(displayed, evaluateReadouts(target));

  const handle = {
    model,
    getState: () => ({ ...target }),
    getSelected: () => (controls[selected]?.state ?? null),
    selectControl,
    setValue,
    container,
    destroy() {
      themeObserver.disconnect();
    },
  };
  container._figure = handle;
  return handle;
}

// ------------------------------------------------------------------
// Fenced ```figure blocks in rendered markdown (D-P323-11): the
// model emits ONE fenced figure block; the central markdown hook
// (finalizeMarkdownRender) enhances it inline, with the source kept
// in a disclosure and a Save button that posts the validated model
// to /api/artifacts.
// ------------------------------------------------------------------
export function enhanceFigureBlocks(container) {
  for (const code of container.querySelectorAll('pre > code[class*="language-figure"]')) {
    const pre = code.closest('pre');
    if (!pre || pre.dataset.figureEnhanced === '1') continue;
    const text = code.textContent || '';
    let model;
    try {
      model = JSON.parse(text);
      checkFigureModel(model);
    } catch {
      // A block mid-stream (or a genuinely bad block) stays as source
      // — the next finalize pass retries it, and the save path would
      // 422 it. Never hide the source behind a broken figure.
      if (!pre.parentElement.querySelector('.figure-invalid-note')) {
        const note = document.createElement('p');
        note.className = 'settings-hint figure-invalid-note';
        note.textContent = 'This figure block could not be read — showing the source as-is.';
        pre.after(note);
      }
      continue;
    }
    pre.dataset.figureEnhanced = '1';
    const wrapper = document.createElement('div');
    wrapper.className = 'figure-block';
    const host = document.createElement('div');
    wrapper.appendChild(host);
    renderFigureArtifact(host, text);

    const details = document.createElement('details');
    details.className = 'figure-source';
    const summary = document.createElement('summary');
    summary.textContent = 'Figure source';
    details.appendChild(summary);
    const block = pre.closest('.code-block') || pre;
    block.replaceWith(wrapper);
    details.appendChild(block);
    wrapper.appendChild(details);

    const actions = document.createElement('div');
    actions.className = 'figure-actions';
    const saveBtn = document.createElement('button');
    saveBtn.type = 'button';
    saveBtn.className = 'btn-secondary btn-sm';
    saveBtn.textContent = 'Save figure';
    const status = document.createElement('span');
    status.className = 'settings-hint';
    status.setAttribute('role', 'status');
    actions.append(saveBtn, status);
    wrapper.appendChild(actions);
    saveBtn.addEventListener('click', async () => {
      if (saveBtn.disabled) return;
      saveBtn.disabled = true;
      status.textContent = 'Saving figure…';
      try {
        const result = await (await apiPost('/artifacts', {
          title: model.title || 'Figure', type: 'figure', content: text,
        })).json();
        if (!result.id) throw new Error('The server did not return a figure.');
        status.textContent = 'Saved to Artifacts.';
        showToast({ type: 'success', title: 'Figure saved' });
        saveBtn.textContent = 'Open saved figure';
        saveBtn.disabled = false;
        saveBtn.addEventListener('click', async () => {
          const { openArtifactWorkspace } = await import('../tabs/tabs.js');
          const tab = openArtifactWorkspace(result.id);
          if (tab) document.getElementById(`tab-${tab}`)?.focus();
        }, { once: true });
      } catch (err) {
        status.textContent = `Could not save figure. ${err?.message || String(err)}`;
        saveBtn.disabled = false;
      }
    });
  }
}
