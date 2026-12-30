/**
 * Manifest-driven tweaks panel (Phase 3 P3-46).
 *
 * Idea adapted from nexu-io/open-design (Apache-2.0; see batch P3-46 —
 * no open-design code is copied, only the "tweaks panel" concept: a
 * declarative manifest of small, bounded, reversible adjustments to a
 * rendered surface). Sangam's panel is manifest-bounded (diagram viewer
 * + artifact preview), live-previews without persisting, and saves only
 * on an explicit Save.
 *
 * Decisions (D-P46-1…D-P46-7, batch P3-46):
 * - Tweaks are manifest data, not code: a new tweak is a manifest entry.
 * - Live-apply is preview-only; persistence needs an explicit Save.
 * - Reset restores manifest defaults exactly; clamping is the only
 *   out-of-range behaviour.
 * - Saved tweaks live in the existing user-settings store as the
 *   JSON-string setting `surfaceTweaks` (same pattern as
 *   `customShortcuts` / `savedThemes`); no new table.
 * - Defaults reproduce current rendering exactly: the applier never
 *   writes a property whose (clamped) value equals its manifest
 *   default, so "tweaks at defaults" is identical to before this batch.
 *
 * The manifests below are strict-JSON object literals (double-quoted
 * keys, no trailing commas, no comments inside the literals): the
 * Python drift test extracts them verbatim and pins them against the
 * backend validator in `backend/schema_migration.py`.
 */
import { escapeHtml } from './utils.js';

export const DIAGRAM_TWEAKS_MANIFEST = {
  "surface": "diagram",
  "label": "Diagram tweaks",
  "tweaks": [
    {
      "id": "nodeSpacing",
      "label": "Node spacing",
      "type": "range",
      "min": 0.5,
      "max": 2,
      "step": 0.05,
      "default": 1,
      "unit": "×",
      "applies_to": "param:nodeSpacing",
      "hint": "Scales the gap between diagram nodes."
    },
    {
      "id": "edgeCurvature",
      "label": "Edge curvature",
      "type": "range",
      "min": 0,
      "max": 1,
      "step": 0.05,
      "default": 1,
      "unit": "×",
      "applies_to": "param:edgeCurvature",
      "hint": "0 draws edges straight; 1 is the usual curve."
    },
    {
      "id": "labelSize",
      "label": "Label size",
      "type": "range",
      "min": 0.8,
      "max": 1.5,
      "step": 0.05,
      "default": 1,
      "unit": "×",
      "applies_to": "css:--tweak-label-size",
      "hint": "Scales node and edge labels."
    },
    {
      "id": "themeAccent",
      "label": "Theme accent",
      "type": "select",
      "options": [
        { "v": "default", "l": "Default" },
        { "v": "amber", "l": "Amber" },
        { "v": "blue", "l": "Blue" },
        { "v": "teal", "l": "Teal" }
      ],
      "default": "default",
      "applies_to": "attr:data-diagram-accent",
      "hint": "Recolours nodes and edges with a theme accent preset."
    }
  ]
};

export const ARTIFACT_TWEAKS_MANIFEST = {
  "surface": "artifact",
  "label": "Artifact tweaks",
  "tweaks": [
    {
      "id": "fontScale",
      "label": "Font scale",
      "type": "range",
      "min": 0.8,
      "max": 1.5,
      "step": 0.05,
      "default": 1,
      "unit": "×",
      "applies_to": "css:--tweak-font-scale",
      "hint": "Scales the preview text."
    },
    {
      "id": "lineWidth",
      "label": "Line width",
      "type": "range",
      "min": 480,
      "max": 1200,
      "step": 40,
      "default": 1200,
      "unit": "px",
      "applies_to": "css:--tweak-line-width",
      "hint": "Caps the preview line length."
    },
    {
      "id": "contrast",
      "label": "Contrast",
      "type": "range",
      "min": 0.8,
      "max": 1.3,
      "step": 0.05,
      "default": 1,
      "unit": "×",
      "applies_to": "css:--tweak-contrast",
      "hint": "Adjusts the preview contrast."
    }
  ]
};

export const TWEAK_MANIFESTS = {
  diagram: DIAGRAM_TWEAKS_MANIFEST,
  artifact: ARTIFACT_TWEAKS_MANIFEST,
};

/**
 * Every `applies_to` a manifest may name. A tweak whose target is not
 * in this registry fails validation — the target must resolve to a real
 * CSS custom property consumed by `style.css`, a real data attribute
 * consumed by `style.css`, or a real render parameter consumed by
 * `renderDiagram` / `renderMermaidSvg` (the Python tests pin all three).
 */
export const KNOWN_APPLIES_TO = new Set([
  'css:--tweak-label-size',
  'css:--tweak-font-scale',
  'css:--tweak-line-width',
  'css:--tweak-contrast',
  'attr:data-diagram-accent',
  'param:nodeSpacing',
  'param:edgeCurvature',
]);

/** Structural validation of one manifest; returns a list of errors (empty = valid). */
export function validateTweakManifest(manifest) {
  const errors = [];
  if (!manifest || typeof manifest !== 'object' || Array.isArray(manifest)) {
    return ['manifest must be an object'];
  }
  if (typeof manifest.surface !== 'string' || !manifest.surface) {
    errors.push('manifest.surface must be a non-empty string');
  }
  if (!Array.isArray(manifest.tweaks) || !manifest.tweaks.length) {
    errors.push('manifest.tweaks must be a non-empty array');
    return errors;
  }
  const seen = new Set();
  for (const tweak of manifest.tweaks) {
    if (!tweak || typeof tweak !== 'object') { errors.push('tweak must be an object'); continue; }
    const where = `tweak ${JSON.stringify(tweak.id)}`;
    if (typeof tweak.id !== 'string' || !/^[a-zA-Z][a-zA-Z0-9]*$/.test(tweak.id)) {
      errors.push(`${where}: id must be a camelCase string`);
      continue;
    }
    if (seen.has(tweak.id)) errors.push(`${where}: duplicate id`);
    seen.add(tweak.id);
    if (typeof tweak.label !== 'string' || !tweak.label) errors.push(`${where}: label must be a non-empty string`);
    if (!KNOWN_APPLIES_TO.has(tweak.applies_to)) {
      errors.push(`${where}: applies_to ${JSON.stringify(tweak.applies_to)} does not resolve to a known property/parameter`);
    }
    if (tweak.type === 'range') {
      const { min, max, step, default: def } = tweak;
      if (![min, max, step, def].every((n) => typeof n === 'number' && Number.isFinite(n))) {
        errors.push(`${where}: range needs numeric min/max/step/default`);
      } else {
        if (!(min < max)) errors.push(`${where}: range needs min < max`);
        if (!(step > 0)) errors.push(`${where}: range needs step > 0`);
        if (def < min || def > max) errors.push(`${where}: default ${def} is outside [${min}, ${max}]`);
      }
    } else if (tweak.type === 'select') {
      if (!Array.isArray(tweak.options) || !tweak.options.length) {
        errors.push(`${where}: select needs a non-empty options array`);
      } else if (!tweak.options.every((o) => o && typeof o.v === 'string' && typeof o.l === 'string')) {
        errors.push(`${where}: select options need {v, l} strings`);
      } else if (!tweak.options.some((o) => o.v === tweak.default)) {
        errors.push(`${where}: default ${JSON.stringify(tweak.default)} is not one of the options`);
      }
    } else if (tweak.type === 'toggle') {
      if (typeof tweak.default !== 'boolean') errors.push(`${where}: toggle default must be a boolean`);
    } else {
      errors.push(`${where}: unknown type ${JSON.stringify(tweak.type)}`);
    }
  }
  return errors;
}

/** Defaults for a manifest: { tweakId: default }. */
export function tweakDefaults(manifest) {
  const out = {};
  for (const tweak of manifest.tweaks) out[tweak.id] = tweak.default;
  return out;
}

function clampRange(tweak, value) {
  let num = typeof value === 'number' ? value : Number(value);
  if (!Number.isFinite(num)) return tweak.default;
  num = Math.min(tweak.max, Math.max(tweak.min, num));
  // Snap to the declared step grid (from min), then round off float noise.
  const steps = Math.round((num - tweak.min) / tweak.step);
  const snapped = tweak.min + steps * tweak.step;
  return Math.round(snapped * 1e6) / 1e6;
}

function normalizeOne(tweak, value) {
  if (value === undefined) return tweak.default;
  if (tweak.type === 'range') return clampRange(tweak, value);
  if (tweak.type === 'select') {
    return tweak.options.some((o) => o.v === value) ? value : tweak.default;
  }
  if (tweak.type === 'toggle') return typeof value === 'boolean' ? value : tweak.default;
  return tweak.default;
}

/**
 * Normalise a values map against a manifest: unknown ids dropped,
 * out-of-range values clamped (never applied out-of-range), invalid
 * values replaced by the manifest default. Every declared tweak is
 * always present in the result.
 */
export function normalizeTweakValues(manifest, values) {
  const out = {};
  const input = values && typeof values === 'object' && !Array.isArray(values) ? values : {};
  for (const tweak of manifest.tweaks) out[tweak.id] = normalizeOne(tweak, input[tweak.id]);
  return out;
}

function valuesEqual(a, b) {
  return JSON.stringify(a) === JSON.stringify(b);
}

/**
 * The live application of (normalised) values onto a surface element:
 * CSS custom properties, data attributes, and the `data-tweaks-applied`
 * marker. D-P46-5: a tweak at its manifest default writes nothing, so
 * defaults reproduce current rendering exactly. Returns the normalised
 * values that were applied.
 */
export function applyTweaksToElement(el, manifest, values) {
  const applied = normalizeTweakValues(manifest, values);
  let anyNonDefault = false;
  for (const tweak of manifest.tweaks) {
    const value = applied[tweak.id];
    const isDefault = valuesEqual(value, tweak.default);
    if (!isDefault) anyNonDefault = true;
    if (tweak.applies_to.startsWith('css:')) {
      const name = tweak.applies_to.slice(4);
      if (isDefault) el.style.removeProperty(name);
      else el.style.setProperty(name, tweak.unit === 'px' ? `${value}px` : String(value));
    } else if (tweak.applies_to.startsWith('attr:')) {
      const name = tweak.applies_to.slice(5);
      if (isDefault) {
        el.removeAttribute(name);
        // The accent value doubles as the swatch carrier: the theme
        // stylesheet defines --swatch-color for [data-accent-swatch],
        // which the accent rules below read. Remove it with the accent.
        if (tweak.id === 'themeAccent') el.removeAttribute('data-accent-swatch');
      } else {
        el.setAttribute(name, String(value));
        if (tweak.id === 'themeAccent') el.setAttribute('data-accent-swatch', String(value));
      }
    }
    // param:* tweaks are render parameters, not element state — the
    // caller passes them to renderDiagram / renderMermaidSvg.
  }
  if (anyNonDefault) el.setAttribute('data-tweaks-applied', '');
  else el.removeAttribute('data-tweaks-applied');
  return applied;
}

/**
 * Serialisable form of the same application, for renderers that emit
 * HTML strings (renderDiagram): { style: '--a: 1.2; ...', attrs:
 * { 'data-...': '...' }, applied: bool }. Only non-default tweaks are
 * present. CSS-var values are numbers / unitless factors here — never
 * px literals — so the string is design-slop clean.
 */
export function tweakSurfaceAttributes(manifest, values) {
  const applied = normalizeTweakValues(manifest, values);
  const styleVars = {};
  const attrs = {};
  let anyNonDefault = false;
  for (const tweak of manifest.tweaks) {
    const value = applied[tweak.id];
    if (valuesEqual(value, tweak.default)) continue;
    anyNonDefault = true;
    if (tweak.applies_to.startsWith('css:')) {
      styleVars[tweak.applies_to.slice(4)] = String(value);
    } else if (tweak.applies_to.startsWith('attr:')) {
      attrs[tweak.applies_to.slice(5)] = String(value);
      if (tweak.id === 'themeAccent') attrs['data-accent-swatch'] = String(value);
    }
  }
  const style = Object.entries(styleVars).map(([k, v]) => `${k}:${v}`).join(';');
  return { style, attrs, applied: anyNonDefault, values: applied };
}

/** Mermaid flowchart overrides for diagram tweak values (Create > Diagrams). */
export function mermaidFlowchartOverrides(values) {
  const normalized = normalizeTweakValues(DIAGRAM_TWEAKS_MANIFEST, values);
  const out = {};
  if (normalized.nodeSpacing !== 1) {
    // Mermaid's own spacing knobs (default 50); scaled by the tweak.
    out.nodeSpacing = Math.round(50 * normalized.nodeSpacing);
    out.rankSpacing = Math.round(50 * normalized.nodeSpacing);
  }
  if (normalized.edgeCurvature !== 1) {
    // The tweak is continuous 0–1; Mermaid's curve is a named style.
    // 1 is the untouched Mermaid default (no override); below it the
    // value buckets to linear / basis / step.
    const c = normalized.edgeCurvature;
    out.curve = c <= 0.33 ? 'linear' : c <= 0.66 ? 'basis' : 'step';
  }
  return out;
}

// ------------------------------------------------------------ persistence --
// The settings store is imported lazily so this module stays importable
// in Node (unit tests) without a DOM: only the panel / save paths touch
// it, and those only ever run in the browser.

export async function loadSavedTweaks() {
  const out = {};
  for (const [surfaceId, manifest] of Object.entries(TWEAK_MANIFESTS)) {
    out[surfaceId] = tweakDefaults(manifest);
  }
  try {
    const { getSetting } = await import('./settings_store.js');
    const raw = getSetting('surfaceTweaks');
    if (typeof raw !== 'string' || !raw) return out;
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return out;
    for (const [surfaceId, manifest] of Object.entries(TWEAK_MANIFESTS)) {
      if (parsed[surfaceId] && typeof parsed[surfaceId] === 'object') {
        out[surfaceId] = normalizeTweakValues(manifest, parsed[surfaceId]);
      }
    }
  } catch { /* Unparseable / store unavailable: defaults. Never throw. */ }
  return out;
}

export async function saveTweaks(surfaceId, values) {
  const manifest = TWEAK_MANIFESTS[surfaceId];
  if (!manifest) throw new Error(`unknown tweak surface: ${surfaceId}`);
  const normalized = normalizeTweakValues(manifest, values);
  const { getSetting, setSetting } = await import('./settings_store.js');
  let blob = {};
  try {
    const raw = getSetting('surfaceTweaks');
    const parsed = typeof raw === 'string' && raw ? JSON.parse(raw) : null;
    if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) blob = parsed;
  } catch { blob = {}; }
  blob[surfaceId] = normalized;
  if (!setSetting('surfaceTweaks', JSON.stringify(blob))) {
    throw new Error('could not save tweaks (settings store rejected the value)');
  }
  return normalized;
}

// Live values per surface element, so a re-render (content edit,
// source change) re-applies exactly what the panel currently shows.
const liveByElement = new WeakMap();

export function setLiveTweaks(el, surfaceId, values) {
  liveByElement.set(el, { surfaceId, values: normalizeTweaks(surfaceId, values) });
}

export function getLiveTweaks(el) {
  return liveByElement.get(el) || null;
}

function normalizeTweaks(surfaceId, values) {
  const manifest = TWEAK_MANIFESTS[surfaceId];
  return manifest ? normalizeTweakValues(manifest, values) : {};
}

// ------------------------------------------------------------------- panel --

/**
 * Mount a collapsible Tweaks panel into `slotEl` for one surface.
 * Resolves the initial values (saved > defaults), renders one control
 * per manifest tweak, live-applies via `onApply(values)` on every
 * change, and persists only on explicit Save. Calls `onApply` once
 * with the resolved initial values so the caller applies saved tweaks
 * to the first render. Returns `{ element, values }`.
 */
export async function mountTweaksPanel(slotEl, { surfaceId, onApply }) {
  const manifest = TWEAK_MANIFESTS[surfaceId];
  if (!manifest) throw new Error(`unknown tweak surface: ${surfaceId}`);
  const saved = await loadSavedTweaks();
  let live = { ...saved[surfaceId] };
  let lastSaved = { ...saved[surfaceId] };

  const panel = document.createElement('details');
  panel.className = 'tweaks-panel';
  panel.dataset.tweaksSurface = surfaceId;
  const summary = document.createElement('summary');
  summary.className = 'tweaks-summary';
  const title = document.createElement('span');
  title.textContent = 'Tweaks';
  const status = document.createElement('span');
  status.className = 'tweaks-status';
  status.setAttribute('role', 'status');
  summary.append(title, status);
  panel.append(summary);

  const controls = document.createElement('div');
  controls.className = 'tweaks-controls';
  const inputs = new Map();
  const outputs = new Map();

  const formatValue = (tweak, value) => {
    if (tweak.type === 'select') {
      const opt = tweak.options.find((o) => o.v === value);
      return opt ? opt.l : String(value);
    }
    if (tweak.type === 'toggle') return value ? 'On' : 'Off';
    return `${value}${tweak.unit || ''}`;
  };

  for (const tweak of manifest.tweaks) {
    const row = document.createElement('label');
    row.className = 'tweaks-row';
    const name = document.createElement('span');
    name.className = 'tweaks-label';
    name.textContent = tweak.label;
    if (tweak.hint) name.title = tweak.hint;
    let input;
    if (tweak.type === 'range') {
      input = document.createElement('input');
      input.type = 'range';
      input.min = String(tweak.min);
      input.max = String(tweak.max);
      input.step = String(tweak.step);
      input.value = String(live[tweak.id]);
      input.setAttribute('aria-label', tweak.label);
    } else if (tweak.type === 'select') {
      input = document.createElement('select');
      input.setAttribute('aria-label', tweak.label);
      for (const opt of tweak.options) {
        const el = document.createElement('option');
        el.value = opt.v;
        el.textContent = opt.l;
        input.append(el);
      }
      input.value = live[tweak.id];
    } else { // toggle
      input = document.createElement('input');
      input.type = 'checkbox';
      input.checked = live[tweak.id];
      input.setAttribute('aria-label', tweak.label);
    }
    input.dataset.tweakId = tweak.id;
    const output = document.createElement('output');
    output.className = 'tweaks-value';
    output.textContent = formatValue(tweak, live[tweak.id]);
    row.append(name, input, output);
    controls.append(row);
    inputs.set(tweak.id, input);
    outputs.set(tweak.id, output);
  }
  panel.append(controls);

  const syncStatus = () => {
    const dirty = !valuesEqual(live, lastSaved);
    status.textContent = dirty ? 'Unsaved changes' : '';
    status.classList.toggle('tweaks-dirty', dirty);
  };

  const syncControls = () => {
    for (const tweak of manifest.tweaks) {
      const input = inputs.get(tweak.id);
      if (tweak.type === 'toggle') input.checked = live[tweak.id];
      else input.value = String(live[tweak.id]);
      outputs.get(tweak.id).textContent = formatValue(tweak, live[tweak.id]);
    }
    syncStatus();
  };

  const actions = document.createElement('div');
  actions.className = 'tweaks-actions';
  const resetBtn = document.createElement('button');
  resetBtn.type = 'button';
  resetBtn.className = 'btn-secondary btn-sm';
  resetBtn.textContent = 'Reset';
  resetBtn.addEventListener('click', () => {
    live = tweakDefaults(manifest);
    syncControls();
    onApply({ ...live });
  });
  const saveBtn = document.createElement('button');
  saveBtn.type = 'button';
  saveBtn.className = 'btn-primary btn-sm';
  saveBtn.textContent = 'Save';
  saveBtn.addEventListener('click', async () => {
    saveBtn.disabled = true;
    try {
      lastSaved = await saveTweaks(surfaceId, live);
      live = { ...lastSaved };
      syncStatus();
      status.textContent = 'Saved';
    } catch (err) {
      status.textContent = `Save failed: ${err?.message || String(err)}`;
    } finally {
      saveBtn.disabled = false;
    }
  });
  const note = document.createElement('span');
  note.className = 'settings-hint';
  note.textContent = 'Changes preview live. Save keeps them for this surface.';
  actions.append(resetBtn, saveBtn, note);
  panel.append(actions);

  controls.addEventListener('input', (event) => {
    const input = event.target.closest('[data-tweak-id]');
    if (!input) return;
    const tweak = manifest.tweaks.find((t) => t.id === input.dataset.tweakId);
    if (!tweak) return;
    const raw = tweak.type === 'toggle' ? input.checked
      : tweak.type === 'select' ? input.value : Number(input.value);
    live[tweak.id] = normalizeOne(tweak, raw);
    outputs.get(tweak.id).textContent = formatValue(tweak, live[tweak.id]);
    syncStatus();
    onApply({ ...live });
  });

  slotEl.replaceChildren(panel);
  syncStatus();
  onApply({ ...live });
  return { element: panel, values: { ...live } };
}
