/**
 * Custom theme tokens — the overridable CSS custom properties (SG-0175, D-EXT-7;
 * expanded to the full grouped set in Phase 2D batch FIN-1, D-FIN-1-1…D-FIN-1-5).
 *
 * Pure module: no DOM at import time. The overridable set is the grouped
 * theme-variable set — every token exists in `mainfiles/frontend/css/style.css`
 * under `[data-theme="light"]` / `[data-theme="dark"]` (radii in `:root`).
 * Every other custom property is internal and may change without notice
 * (see `docs/extensions/CONTRACT.md`).
 *
 * Overrides are stored as the `customThemeTokens` setting (a JSON string,
 * default `'{}'`) and applied by `applyThemeTokens()` as inline custom
 * properties on `documentElement` — inline beats the theme stylesheet,
 * so an override survives a theme switch.
 *
 * Accent auto-derivation (D-FIN-1-2): when `--accent` is overridden and
 * `--accent-soft` / `--on-accent` are NOT explicitly overridden, they are
 * derived from the accent — `--accent-soft` shifts HSL lightness 10 points
 * away from the theme background (light: darker, dark: lighter), same
 * hue/saturation, clamped to [5%, 95%]; `--on-accent` is `#FFFFFF` or
 * `#000000`, whichever contrasts higher against the accent (WCAG AA guard,
 * D-FIN-1-3: the derived pair always clears 4.5:1 — worst case 4.58:1 over
 * a 17-step RGB grid). Explicit overrides always win; derivation applies
 * only to fully-opaque accents. A parseable `--accent` also derives
 * `--accent-rgb` so the focus ring follows the accent.
 *
 * Rules (mirrored by `backend/schema_migration.py::validate_custom_theme_tokens`
 * so the server 422s what the UI refuses; keep both in sync — the drift
 * test `tests/test_extensibility_settings.py::test_theme_token_table_matches_js`
 * pins the token set key-for-key):
 * - Colors: #rgb / #rrggbb / #rrggbbaa / rgb() / rgba() / hsl() / hsla().
 *   Named colors are not accepted — they are ambiguous across themes.
 * - Lengths: px or rem, 0–999 px (D-FIN-1-6: the old 0–64 px cap predates
 *   the radius expansion — `--radius-pill`'s own theme value is 999px, so
 *   an overridable pill token must accept its own default).
 */

// FIX18-SPEED: eager slice only — name + kind, all that boot-time
// validation/apply needs. Labels/groups/descriptions live in
// theme_tokens_catalogue.js (Settings-lazy); pairs pinned equal by
// tests/test_fix18_speed.py. Accent-soft/on-accent auto-derive from
// --accent when not explicitly overridden (D-FIN-1-2).
export const THEME_TOKENS = [
  { name: '--accent', kind: 'color' },
  { name: '--accent-soft', kind: 'color' },
  { name: '--on-accent', kind: 'color' },
  { name: '--bg-base', kind: 'color' },
  { name: '--bg-surface', kind: 'color' },
  { name: '--bg-elevated', kind: 'color' },
  { name: '--bg-elevated-2', kind: 'color' },
  { name: '--bg-elevated-3', kind: 'color' },
  { name: '--bg-hover', kind: 'color' },
  { name: '--bg-active', kind: 'color' },
  { name: '--input-bg', kind: 'color' },
  { name: '--user-bubble', kind: 'color' },
  { name: '--composer-bg', kind: 'color' },
  { name: '--glass-bg', kind: 'color' },
  { name: '--text-primary', kind: 'color' },
  { name: '--text-secondary', kind: 'color' },
  { name: '--text-tertiary', kind: 'color' },
  { name: '--text-disabled', kind: 'color' },
  { name: '--border', kind: 'color' },
  { name: '--border-strong', kind: 'color' },
  { name: '--border-control', kind: 'color' },
  { name: '--border-soft', kind: 'color' },
  { name: '--focus-ring', kind: 'color' },
  { name: '--scrollbar', kind: 'color' },
  { name: '--success', kind: 'color' },
  { name: '--success-soft', kind: 'color' },
  { name: '--warning', kind: 'color' },
  { name: '--warning-soft', kind: 'color' },
  { name: '--danger', kind: 'color' },
  { name: '--danger-soft', kind: 'color' },
  { name: '--danger-strong', kind: 'color' },
  { name: '--on-danger', kind: 'color' },
  { name: '--info', kind: 'color' },
  { name: '--info-soft', kind: 'color' },
  { name: '--reasoning', kind: 'color' },
  { name: '--reasoning-soft', kind: 'color' },
  { name: '--code-block-bg', kind: 'color' },
  { name: '--code-block-border-hover', kind: 'color' },
  { name: '--code-block-header-bg', kind: 'color' },
  { name: '--code-block-header-border', kind: 'color' },
  { name: '--code-block-btn-hover-bg', kind: 'color' },
  { name: '--radius-xs', kind: 'length' },
  { name: '--radius-sm', kind: 'length' },
  { name: '--radius-md', kind: 'length' },
  { name: '--radius-lg', kind: 'length' },
  { name: '--radius-xl', kind: 'length' },
  { name: '--radius-4', kind: 'length' },
  { name: '--radius-10', kind: 'length' },
  { name: '--radius-12', kind: 'length' },
  { name: '--radius-pill', kind: 'length' },
];

export const THEME_TOKEN_NAMES = new Set(THEME_TOKENS.map((t) => t.name));
const TOKEN_BY_NAME = new Map(THEME_TOKENS.map((t) => [t.name, t]));

const HEX_RE = /^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$/;
const RGB_RE = /^rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*(?:,\s*(0|1|0?\.\d+)\s*)?\)$/;
const HSL_RE = /^hsla?\(\s*(\d{1,3})\s*,\s*(\d{1,3})%\s*,\s*(\d{1,3})%\s*(?:,\s*(0|1|0?\.\d+)\s*)?\)$/;
const LENGTH_RE = /^(\d+(?:\.\d+)?)(px|rem)$/;

/** True when `value` is a valid CSS color in the accepted forms. */
export function isValidColor(value) {
  if (typeof value !== 'string') return false;
  const v = value.trim();
  if (HEX_RE.test(v)) return true;
  let m = RGB_RE.exec(v);
  if (m) {
    const isRgba = v.toLowerCase().startsWith('rgba');
    if (!isRgba && m[4] !== undefined) return false;
    return [m[1], m[2], m[3]].every((n) => Number(n) <= 255);
  }
  m = HSL_RE.exec(v);
  if (m) {
    const isHsla = v.toLowerCase().startsWith('hsla');
    if (!isHsla && m[4] !== undefined) return false;
    return Number(m[1]) <= 360 && Number(m[2]) <= 100 && Number(m[3]) <= 100;
  }
  return false;
}

/** True when `value` is a valid length override (px/rem, 0–999 px). */
export function isValidLength(value) {
  if (typeof value !== 'string') return false;
  const m = LENGTH_RE.exec(value.trim());
  if (!m) return false;
  const px = m[2] === 'rem' ? Number(m[1]) * 16 : Number(m[1]);
  return px >= 0 && px <= 999;
}

export function isValidTokenValue(tokenName, value) {
  const token = TOKEN_BY_NAME.get(tokenName);
  if (!token) return false;
  return token.kind === 'color' ? isValidColor(value) : isValidLength(value);
}

/**
 * Validate a custom-theme-tokens map: { tokenName: value }.
 * Returns { ok: true, map } or { ok: false, error }.
 */
export function validateThemeTokens(value) {
  if (value === null || typeof value !== 'object' || Array.isArray(value)) {
    return { ok: false, error: 'Theme tokens must be an object mapping token names to values.' };
  }
  const map = {};
  for (const [name, tokenValue] of Object.entries(value)) {
    if (!THEME_TOKEN_NAMES.has(name)) {
      return { ok: false, error: `Unknown theme token: ${name}.` };
    }
    if (!isValidTokenValue(name, tokenValue)) {
      return { ok: false, error: `Invalid value for ${name}: ${JSON.stringify(tokenValue)}.` };
    }
    map[name] = String(tokenValue).trim();
  }
  return { ok: true, map };
}

/** Parse the stored `customThemeTokens` JSON string into a validated map. */
export function parseStoredThemeTokens(stored) {
  if (typeof stored !== 'string' || !stored.trim()) return { ok: true, map: {} };
  let parsed;
  try {
    parsed = JSON.parse(stored);
  } catch {
    return { ok: false, error: 'Theme tokens must be valid JSON.' };
  }
  return validateThemeTokens(parsed);
}

/** `[r, g, b]` for a #rgb / #rrggbb hex color, or null. */

// ------------------------------------------------------- colour math (FIN-1)
// Used by the accent auto-derivation below. All functions are pure.

/**
 * Parse any accepted color form into `[r, g, b, alpha]` (0–255, alpha 0–1),
 * or null when unparseable. Assumes the value already passed `isValidColor`
 * (out-of-range channels are still rejected here).
 */
export function parseColorToRgb(value) {
  if (typeof value !== 'string') return null;
  const v = value.trim();
  if (!isValidColor(v)) return null;
  let m = /^#([0-9a-fA-F]{3})$/.exec(v);
  if (m) {
    const [r, g, b] = m[1].split('').map((c) => parseInt(c + c, 16));
    return [r, g, b, 1];
  }
  m = /^#([0-9a-fA-F]{6})([0-9a-fA-F]{2})?$/.exec(v);
  if (m) {
    return [
      parseInt(m[1].slice(0, 2), 16),
      parseInt(m[1].slice(2, 4), 16),
      parseInt(m[1].slice(4, 6), 16),
      m[2] ? parseInt(m[2], 16) / 255 : 1,
    ];
  }
  m = RGB_RE.exec(v);
  if (m) {
    return [Number(m[1]), Number(m[2]), Number(m[3]), m[4] === undefined ? 1 : Number(m[4])];
  }
  m = HSL_RE.exec(v);
  if (m) {
    const [r, g, b] = hslToRgb(Number(m[1]), Number(m[2]), Number(m[3]));
    return [r, g, b, m[4] === undefined ? 1 : Number(m[4])];
  }
  return null;
}

/** `[h, s, l]` (degrees, percent, percent) for an `[r, g, b]` triple. */
export function rgbToHsl(r, g, b) {
  const rn = r / 255;
  const gn = g / 255;
  const bn = b / 255;
  const max = Math.max(rn, gn, bn);
  const min = Math.min(rn, gn, bn);
  const l = (max + min) / 2;
  if (max === min) return [0, 0, l * 100];
  const d = max - min;
  const s = l > 0.5 ? d / (2 - max - min) : d / (max + min);
  let h;
  if (max === rn) h = (gn - bn) / d + (gn < bn ? 6 : 0);
  else if (max === gn) h = (bn - rn) / d + 2;
  else h = (rn - gn) / d + 4;
  return [h * 60, s * 100, l * 100];
}

/** `[r, g, b]` (0–255) for HSL values (degrees, percent, percent). */
export function hslToRgb(h, s, l) {
  const sn = s / 100;
  const ln = l / 100;
  const c = (1 - Math.abs(2 * ln - 1)) * sn;
  const x = c * (1 - Math.abs(((h / 60) % 2) - 1));
  const m = ln - c / 2;
  let r = 0;
  let g = 0;
  let b = 0;
  if (h < 60) { r = c; g = x; } else if (h < 120) { r = x; g = c; }
  else if (h < 180) { g = c; b = x; } else if (h < 240) { g = x; b = c; }
  else if (h < 300) { r = x; b = c; } else { r = c; b = x; }
  return [Math.round((r + m) * 255), Math.round((g + m) * 255), Math.round((b + m) * 255)];
}

function rgbToHex(r, g, b) {
  return `#${[r, g, b].map((n) => Math.max(0, Math.min(255, n)).toString(16).padStart(2, '0')).join('')}`.toUpperCase();
}

/** WCAG 2.1 relative luminance of an `[r, g, b]` triple. */
export function relativeLuminance(r, g, b) {
  const f = (c) => {
    const cn = c / 255;
    return cn <= 0.03928 ? cn / 12.92 : ((cn + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
}

/** WCAG 2.1 contrast ratio between two `[r, g, b]` triples. */
export function contrastRatio(rgbA, rgbB) {
  const l1 = relativeLuminance(...rgbA);
  const l2 = relativeLuminance(...rgbB);
  return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
}

/** Accent lightness shift for `--accent-soft` (D-FIN-1-2): 10 points away
 * from the theme background — darker in light themes, lighter in dark ones. */
export const ACCENT_SOFT_LIGHTNESS_SHIFT = 10;

/**
 * Derive `--accent-soft` from an accent `[r, g, b]` triple: same hue and
 * saturation, lightness shifted `ACCENT_SOFT_LIGHTNESS_SHIFT` points away
 * from the theme background (`dark` true = dark theme = lighten).
 */
export function deriveAccentSoft(accentRgb, dark) {
  const [h, s, l] = rgbToHsl(accentRgb[0], accentRgb[1], accentRgb[2]);
  const shifted = Math.min(95, Math.max(5, l + (dark ? ACCENT_SOFT_LIGHTNESS_SHIFT : -ACCENT_SOFT_LIGHTNESS_SHIFT)));
  return rgbToHex(...hslToRgb(h, s, shifted));
}

/**
 * Derive `--on-accent` from an accent `[r, g, b]` triple: `#FFFFFF` or
 * `#000000`, whichever contrasts higher (WCAG AA guard, D-FIN-1-3 — the
 * better of the two always clears 4.5:1; worst case 4.58:1).
 */
export function deriveOnAccent(accentRgb) {
  const vsWhite = contrastRatio(accentRgb, [255, 255, 255]);
  const vsBlack = contrastRatio(accentRgb, [0, 0, 0]);
  return vsWhite >= vsBlack ? '#FFFFFF' : '#000000';
}

/**
 * Derive `{ accentSoft, onAccent }` for an accent in any accepted color
 * form, or null when the accent is unparseable or translucent (derivation
 * is defined only for fully-opaque accents — D-FIN-1-2).
 */
export function deriveAccentTokens(accent, dark) {
  const parsed = parseColorToRgb(accent);
  if (!parsed || parsed[3] < 1) return null;
  const rgb = [parsed[0], parsed[1], parsed[2]];
  return { accentSoft: deriveAccentSoft(rgb, dark), onAccent: deriveOnAccent(rgb) };
}

/* P51B15-C: pale/black custom accents made the rgba(accent) focus
 * ring invisible (1.05:1); walk lightness to >=3.5:1. */
export function deriveFocusRing(accentRgb, bgRgb) {
  if (contrastRatio(accentRgb, bgRgb) >= 3.5) {
    return rgbToHex(...accentRgb);
  }
  const [h, s, l] = rgbToHsl(accentRgb[0], accentRgb[1], accentRgb[2]);
  const darken = relativeLuminance(...bgRgb) > 0.18;
  for (let step = 2; step <= 100; step += 2) {
    const shifted = Math.min(100, Math.max(0, l + (darken ? -step : step)));
    const rgb = hslToRgb(h, s, shifted);
    if (contrastRatio(rgb, bgRgb) >= 3.5 || shifted === 0 || shifted === 100) {
      return rgbToHex(...rgb);
    }
  }
  return rgbToHex(...accentRgb);
}

/* P51B17-C: guard the ring across base+surface+elevated grounds. */
export function deriveFocusRingForGrounds(accentRgb, grounds) {
  const score = (rgb) => Math.min(
    ...grounds.map((g) => contrastRatio(rgb, g)));
  if (score(accentRgb) >= 3.5) return rgbToHex(...accentRgb);
  const [h, sat, l] = rgbToHsl(accentRgb[0], accentRgb[1], accentRgb[2]);
  let best = null;
  for (let L = 0; L <= 100; L += 1) {
    const rgb = hslToRgb(h, sat, L);
    const sc = score(rgb);
    const d = Math.abs(L - l);
    if (!best || sc > best.sc + 0.001
        || (Math.abs(sc - best.sc) <= 0.001 && d < best.d)) {
      best = { rgb, sc, d };
    }
  }
  return rgbToHex(...best.rgb);
}

// Base, panel and raised surface in the same order as the token names.
const FOCUS_GROUNDS = {
  mono: [[250, 250, 248], [242, 242, 239], [255, 255, 255]],
  light: [[243, 237, 224], [248, 243, 232], [252, 249, 241]],
  dark: [[28, 26, 23], [35, 32, 27], [42, 38, 32]],
  oled: [[0, 0, 0], [5, 5, 5], [10, 10, 10]],
};

function focusGrounds(map, themeName) {
  const defaults = FOCUS_GROUNDS[themeName] || FOCUS_GROUNDS.light;
  const names = ['--bg-base', '--bg-surface', '--bg-elevated'];
  let anyCustom = false;
  const grounds = names.map((name, i) => {
    const parsed = parseColorToRgb(map[name] || '');
    if (parsed && parsed[3] >= 1) { anyCustom = true; return parsed.slice(0, 3); }
    return defaults[i];
  });
  return { grounds, anyCustom };
}

/**
 * Apply validated token overrides to the document root as inline custom
 * properties. Pass the raw stored setting string; invalid entries are
 * ignored (the settings UI + server validation refuse them at write
 * time, so a stored invalid value can only come from an older client).
 * An overridden `--accent` also derives `--accent-soft` / `--on-accent`
 * (unless explicitly overridden) and `--accent-rgb` so the focus ring
 * follows. Call `clearThemeTokens()` to remove every override.
 */
export function applyThemeTokens(stored) {
  const parsed = parseStoredThemeTokens(stored);
  const map = parsed.ok ? parsed.map : {};
  const root = document.documentElement;
  for (const token of THEME_TOKENS) {
    if (Object.prototype.hasOwnProperty.call(map, token.name)) {
      root.style.setProperty(token.name, map[token.name]);
    } else {
      root.style.removeProperty(token.name);
    }
  }
  // Accent auto-derivation (D-FIN-1-2): fill only what the user did not
  // explicitly override; explicit values above already won. The effective
  // theme is the resolved data-theme attribute (appearance.js sets it
  // before calling here; contrast resolves to dark).
  const themeName = root.hasAttribute?.('data-mono') ? 'mono' : root.getAttribute('data-theme');
  const dark = themeName === 'dark' || themeName === 'oled';
  const derived = deriveAccentTokens(map['--accent'], dark);
  if (derived) {
    if (!Object.prototype.hasOwnProperty.call(map, '--accent-soft')) {
      root.style.setProperty('--accent-soft', derived.accentSoft);
    }
    if (!Object.prototype.hasOwnProperty.call(map, '--on-accent')) {
      root.style.setProperty('--on-accent', derived.onAccent);
    }
    const accentRgb = parseColorToRgb(map['--accent']);
    root.style.setProperty('--accent-rgb', accentRgb.slice(0, 3).join(', '));
    if (!Object.prototype.hasOwnProperty.call(map, '--focus-ring')) {
      const fg = focusGrounds(map, themeName);
      root.style.setProperty('--focus-ring', fg.anyCustom || themeName === 'mono'
        ? deriveFocusRingForGrounds(accentRgb.slice(0, 3), fg.grounds)
        : deriveFocusRing(accentRgb.slice(0, 3), fg.grounds[0]));
    }
  } else {
    root.style.removeProperty('--accent-rgb');
    /* P51B16-C: custom --bg-base alone left the derived focus
     * ring at 1.52-2.32:1; guard it (explicit ring still wins).
     * P51B17-C: menu grounds alone left it at 1.75-2.2:1. */
    const bg = parseColorToRgb(map['--bg-base'] || '');
    const fg = focusGrounds(map, themeName);
    if (fg.anyCustom
        && !Object.prototype.hasOwnProperty.call(map, '--focus-ring')
        && typeof getComputedStyle === 'function') {
      const accent = parseColorToRgb(
        getComputedStyle(root).getPropertyValue('--accent'));
      if (accent && accent[3] >= 1) {
        root.style.setProperty('--focus-ring',
          bg && bg[3] >= 1 && !map['--bg-surface'] && !map['--bg-elevated']
            ? deriveFocusRing(accent.slice(0, 3), bg.slice(0, 3))
            : deriveFocusRingForGrounds(accent.slice(0, 3), fg.grounds));
      }
    }
  }
  return map;
}

export function clearThemeTokens() {
  const root = document.documentElement;
  for (const token of THEME_TOKENS) root.style.removeProperty(token.name);
  root.style.removeProperty('--accent-rgb');
}

/**
 * Colour-vision friendly palettes (defect 14).
 *
 * One well-separated palette per kind, applied as a stylesheet of
 * CSS-variable overrides so every surface that uses the semantic
 * tokens (success/warning/danger/info, code colours, reasoning)
 * follows at once, in Paper, Ink, OLED and high-contrast alike.
 * Grounds, text and the user's accent choice stay as they are --
 * only the meaning colours move, plus two accent guards where the
 * chosen accent itself collides with the palette (leaf green under
 * red-green modes, blue/teal under blue-yellow). Palette vars are
 * !important: an inline custom-theme token must not silently defeat
 * the accessibility mode (turning the mode off restores it).
 *
 * Separation is never red-versus-green alone: red-green modes make
 * success blue/teal and danger crimson with info purple;
 * blue-yellow mode keeps green/red (tellable there) and moves info
 * to magenta. Status also gains a non-colour cue: toast edge style
 * (solid/double/dashed/dotted) and a dashed outline on invalid
 * fields, on top of the icons and words already present.
 *
 * This module is lazy-loaded (appearance.js) only when a mode is
 * on, so first load pays nothing for it.
 */
export const COLOUR_VISION_MODES = [
  'off', 'deuteranopia', 'protanopia', 'tritanopia',
];

// [success, warning, danger, info, reasoning] per mode and ground.
export const COLOUR_VISION_PALETTES = {
  deuteranopia: {
    light: ['#0B3D91', '#5C6200', '#A43450', '#7B2D8B', '#00695F'],
    dark: ['#4DA3FF', '#FFD166', '#FF8A5C', '#C9A8E0', '#5FD4C4'],
  },
  protanopia: {
    light: ['#004D5E', '#5C6200', '#A43450', '#6A3FA0', '#0B3D91'],
    dark: ['#5FD4C4', '#FFE066', '#FF8A5C', '#D0A2F7', '#4DA3FF'],
  },
  tritanopia: {
    light: ['#176324', '#78563C', '#7F1D1D', '#923A90', '#5B3A8E'],
    dark: ['#35BE5C', '#FFB26B', '#FF7D5A', '#E879C6', '#C9A8E0'],
  },
};

function _rgb(hex) {
  return [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
}

function _paletteCss(mode) {
  const rules = [];
  for (const ground of ['light', 'dark']) {
    const [success, warning, danger, info, reasoning] =
      COLOUR_VISION_PALETTES[mode][ground];
    const soft = (hex) => `rgba(${_rgb(hex).join(',')},.14)`;
    const selector = ground === 'light'
      ? `:root[data-colour-vision="${mode}"]`
      : `:root[data-theme="dark"][data-colour-vision="${mode}"],`
        + `:root[data-theme="oled"][data-colour-vision="${mode}"],`
        + `:root[data-high-contrast][data-colour-vision="${mode}"]`;
    // !important throughout: custom theme tokens are inline vars
    // on <html> and would otherwise beat this stylesheet, leaving
    // the mode on but the colours unchanged. --focus-ring follows
    // info so keyboard focus stays visible in the palette too.
    const decl = (name, value) => `--${name}:${value}!important;`;
    rules.push(`${selector}{`
      + decl('success', success) + decl('success-soft', soft(success))
      + decl('success-bg', soft(success))
      + decl('warning', warning) + decl('warning-soft', soft(warning))
      + decl('warning-bg', soft(warning))
      + decl('danger', danger) + decl('danger-strong', danger)
      + decl('danger-rgb', _rgb(danger).join(','))
      + decl('danger-soft', soft(danger))
      + decl('danger-bg', soft(danger))
      + decl('on-danger', ground === 'light' ? '#FFF9F8' : '#241A12')
      + decl('info', info) + decl('info-soft', soft(info))
      + decl('reasoning', reasoning)
      + decl('reasoning-soft', soft(reasoning))
      + decl('focus-ring', info)
      + decl('hljs-keyword', danger) + decl('hljs-string', success)
      + decl('hljs-number', info) + decl('hljs-title', reasoning)
      + decl('hljs-type', info) + decl('hljs-attr', info)
      + decl('hljs-variable', warning) + '}');
  }
  // Accent guards: only where the chosen accent collides.
  if (mode !== 'tritanopia') {
    rules.push(`:root[data-colour-vision="${mode}"][data-accent="leaf"]{`
      + '--accent:#255C9E!important;--accent-rgb:37,92,158!important;--accent-soft:#1F4A81!important;'
      + '--on-accent:#FFFFFF!important;}'
      + `:root[data-theme="dark"][data-colour-vision="${mode}"][data-accent="leaf"],`
      + `:root[data-theme="oled"][data-colour-vision="${mode}"][data-accent="leaf"]{`
      + '--accent:#8EC0FF!important;--accent-rgb:142,192,255!important;--accent-soft:#B4D6FF!important;'
      + '--on-accent:#101B2F!important;}');
  } else {
    rules.push(':root[data-colour-vision="tritanopia"][data-accent="blue"],'
      + ':root[data-colour-vision="tritanopia"][data-accent="teal"]{'
      + '--accent:#5B3A6E!important;--accent-rgb:91,58,110!important;--accent-soft:#4C2F5C!important;'
      + '--on-accent:#FFFFFF!important;}'
      + ':root[data-theme="dark"][data-colour-vision="tritanopia"][data-accent="blue"],'
      + ':root[data-theme="dark"][data-colour-vision="tritanopia"][data-accent="teal"],'
      + ':root[data-theme="oled"][data-colour-vision="tritanopia"][data-accent="blue"],'
      + ':root[data-theme="oled"][data-colour-vision="tritanopia"][data-accent="teal"]{'
      + '--accent:#C9A8E0!important;--accent-rgb:201,168,224!important;--accent-soft:#DCC2EE!important;'
      + '--on-accent:#241631!important;}');
  }
  // Non-colour status cues (edge style + dashed invalid outline).
  const scope = `:root[data-colour-vision="${mode}"]`;
  rules.push(
    `${scope} .toast.success{border-left:4px solid var(--success);}`,
    // RU-E: warning had no edge cue at all (measured 1px default
    // border under deuteranopia) — dashed completes the set.
    `${scope} .toast.warning{border-left:4px dashed var(--warning);}`,
    `${scope} .toast.error{border-left:6px double var(--danger);}`,
    `${scope} .toast.info{border-left:4px dotted var(--info);}`,
    // RU-E: info icon/progress used the accent, so the palette's
    // info colour never reached them under a colour-vision mode.
    `${scope} .toast.info .toast-icon{color:var(--info);background:var(--info-soft);}`,
    `${scope} .toast.info .toast-progress{background:var(--info);}`,
    `${scope} [aria-invalid="true"]{outline:2px dashed var(--danger);`
      + 'outline-offset:1px;}',
  );
  return rules.join('\n');
}

/** Apply (or remove, for 'off'/unknown) the colour-vision palette. */
export function applyColourVision(mode) {
  const root = document.documentElement;
  const known = COLOUR_VISION_MODES.includes(mode) ? mode : 'off';
  root.dataset.colourVision = known;
  let style = document.getElementById('sangam-colour-vision');
  if (known === 'off') {
    style?.remove();
    // RAC-F: the pre-paint cache (index.html) must not resurrect a
    // palette the user turned off.
    try { localStorage.removeItem('sangam:colour-vision'); } catch { /* storage unavailable */ }
    return known;
  }
  if (!style) {
    style = document.createElement('style');
    style.id = 'sangam-colour-vision';
    document.head.appendChild(style);
  }
  const css = _paletteCss(known);
  if (style.textContent !== css) style.textContent = css;
  // RAC-F: cache the exact palette for the index.html pre-paint
  // script (same pattern as the bg-art cache). Without it every
  // reload painted the default red/green status colours until
  // settings loaded and this lazy module arrived — measured
  // 94→760 ms of wrong colours for a deuteranopia user at 390px.
  try {
    localStorage.setItem('sangam:colour-vision',
      JSON.stringify([known, css]));
  } catch { /* storage unavailable: palette still applies live */ }
  return known;
}
