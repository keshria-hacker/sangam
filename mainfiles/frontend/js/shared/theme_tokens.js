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

export const THEME_TOKEN_GROUPS = [
  { id: 'accent', label: 'Accent' },
  { id: 'surfaces', label: 'Surfaces' },
  { id: 'text', label: 'Text' },
  { id: 'borders', label: 'Borders' },
  { id: 'semantic', label: 'Semantic' },
  { id: 'code', label: 'Code chrome' },
  { id: 'radius', label: 'Corner radius' },
];

export const THEME_TOKENS = [
  // Accent (D-FIN-1-2: --accent-soft / --on-accent are auto-derived from
  // --accent when not explicitly overridden).
  { name: '--accent', label: 'Accent', kind: 'color', group: 'accent', description: 'Actions, links and selected states.' },
  { name: '--accent-soft', label: 'Accent (soft)', kind: 'color', group: 'accent', description: 'Softer accent for secondary emphasis. Derived from the accent unless set here.' },
  { name: '--on-accent', label: 'Text on accent', kind: 'color', group: 'accent', description: 'Text placed on the accent color. Derived from the accent unless set here.' },
  // Surfaces
  { name: '--bg-base', label: 'Page background', kind: 'color', group: 'surfaces', description: 'The page ground.' },
  { name: '--bg-surface', label: 'Panel background', kind: 'color', group: 'surfaces', description: 'Sidebar, topbar and panels.' },
  { name: '--bg-elevated', label: 'Raised background', kind: 'color', group: 'surfaces', description: 'Cards, popovers, dropdowns and modals.' },
  { name: '--bg-elevated-2', label: 'Sunken background', kind: 'color', group: 'surfaces', description: 'Wells, active rows and inset fields.' },
  { name: '--bg-elevated-3', label: 'Raised background (deeper)', kind: 'color', group: 'surfaces', description: 'Deeper raised layer, e.g. nested cards.' },
  { name: '--bg-hover', label: 'Hover background', kind: 'color', group: 'surfaces', description: 'Hover state for rows and buttons.' },
  { name: '--bg-active', label: 'Active background', kind: 'color', group: 'surfaces', description: 'Pressed / active state for rows and buttons.' },
  // P38-CUSTOMIZE: visible surfaces that were fixed colours before.
  { name: '--input-bg', label: 'Typing box background', kind: 'color', group: 'surfaces', description: 'Background of text fields and dropdowns.' },
  { name: '--user-bubble', label: 'Your message background', kind: 'color', group: 'surfaces', description: 'Background of your own messages in a chat.' },
  { name: '--composer-bg', label: 'Message box background', kind: 'color', group: 'surfaces', description: 'Background of the box you type your message in.' },
  { name: '--glass-bg', label: 'Floating panel background', kind: 'color', group: 'surfaces', description: 'Background of floating panels and popovers.' },
  // Text
  { name: '--text-primary', label: 'Primary text', kind: 'color', group: 'text', description: 'Main body text.' },
  { name: '--text-secondary', label: 'Secondary text', kind: 'color', group: 'text', description: 'Supporting text.' },
  { name: '--text-tertiary', label: 'Tertiary text', kind: 'color', group: 'text', description: 'Muted text.' },
  { name: '--text-disabled', label: 'Disabled text', kind: 'color', group: 'text', description: 'Disabled / unavailable text.' },
  // Borders
  { name: '--border', label: 'Border', kind: 'color', group: 'borders', description: 'Default borders and dividers.' },
  { name: '--border-strong', label: 'Strong border', kind: 'color', group: 'borders', description: 'Emphasised borders.' },
  { name: '--border-control', label: 'Field border', kind: 'color', group: 'borders', description: 'Outline around boxes you type or choose in. Keep it clearly visible against the background.' },
  { name: '--border-soft', label: 'Soft border', kind: 'color', group: 'borders', description: 'Subtle borders and dividers.' },
  { name: '--focus-ring', label: 'Keyboard focus outline', kind: 'color', group: 'borders', description: 'Outline shown around the control you reached with the keyboard.' },
  { name: '--scrollbar', label: 'Scrollbar', kind: 'color', group: 'borders', description: 'The scrollbar thumb colour.' },
  // Semantic
  { name: '--success', label: 'Success', kind: 'color', group: 'semantic', description: 'Success states and confirmations.' },
  { name: '--success-soft', label: 'Success (soft)', kind: 'color', group: 'semantic', description: 'Soft success background tint.' },
  { name: '--warning', label: 'Warning', kind: 'color', group: 'semantic', description: 'Warning states.' },
  { name: '--warning-soft', label: 'Warning (soft)', kind: 'color', group: 'semantic', description: 'Soft warning background tint.' },
  { name: '--danger', label: 'Danger', kind: 'color', group: 'semantic', description: 'Errors and destructive actions.' },
  { name: '--danger-soft', label: 'Danger (soft)', kind: 'color', group: 'semantic', description: 'Soft danger background tint.' },
  { name: '--danger-strong', label: 'Delete button background', kind: 'color', group: 'semantic', description: 'Background of strong destructive buttons.' },
  { name: '--on-danger', label: 'Text on delete button', kind: 'color', group: 'semantic', description: 'Text placed on the delete button background.' },
  { name: '--info', label: 'Info', kind: 'color', group: 'semantic', description: 'Informational states.' },
  { name: '--info-soft', label: 'Info (soft)', kind: 'color', group: 'semantic', description: 'Soft info background tint.' },
  { name: '--reasoning', label: 'Reasoning', kind: 'color', group: 'semantic', description: 'Thinking / reasoning states.' },
  { name: '--reasoning-soft', label: 'Reasoning (soft)', kind: 'color', group: 'semantic', description: 'Soft reasoning background tint.' },
  // Code chrome (the syntax-highlight palette itself stays preset-linked
  // to the code theme — D-FIN-2 — and is NOT overridable).
  { name: '--code-block-bg', label: 'Code block background', kind: 'color', group: 'code', description: 'Code block background.' },
  { name: '--code-block-border-hover', label: 'Code block hover border', kind: 'color', group: 'code', description: 'Code block border on hover.' },
  { name: '--code-block-header-bg', label: 'Code block header', kind: 'color', group: 'code', description: 'Code block header background.' },
  { name: '--code-block-header-border', label: 'Code block header border', kind: 'color', group: 'code', description: 'Code block header divider.' },
  { name: '--code-block-btn-hover-bg', label: 'Code block button hover', kind: 'color', group: 'code', description: 'Code block button background on hover.' },
  // Corner radius
  { name: '--radius-xs', label: 'Corner radius (extra small)', kind: 'length', group: 'radius', description: 'Smallest corner radius.' },
  { name: '--radius-sm', label: 'Corner radius (small)', kind: 'length', group: 'radius', description: 'Small corner radius.' },
  { name: '--radius-md', label: 'Corner radius', kind: 'length', group: 'radius', description: 'Medium corner radius for cards and buttons.' },
  { name: '--radius-lg', label: 'Corner radius (large)', kind: 'length', group: 'radius', description: 'Large corner radius.' },
  { name: '--radius-xl', label: 'Corner radius (extra large)', kind: 'length', group: 'radius', description: 'Largest corner radius.' },
  { name: '--radius-4', label: 'Corner radius (4px step)', kind: 'length', group: 'radius', description: 'Inline code and chip radius.' },
  { name: '--radius-10', label: 'Corner radius (10px step)', kind: 'length', group: 'radius', description: 'Card and panel radius step.' },
  { name: '--radius-12', label: 'Corner radius (12px step)', kind: 'length', group: 'radius', description: 'Card and panel radius step.' },
  { name: '--radius-pill', label: 'Corner radius (pill)', kind: 'length', group: 'radius', description: 'Pill and badge radius.' },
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
  const derived = deriveAccentTokens(map['--accent'], root.getAttribute('data-theme') === 'dark');
  if (derived) {
    if (!Object.prototype.hasOwnProperty.call(map, '--accent-soft')) {
      root.style.setProperty('--accent-soft', derived.accentSoft);
    }
    if (!Object.prototype.hasOwnProperty.call(map, '--on-accent')) {
      root.style.setProperty('--on-accent', derived.onAccent);
    }
    const accentRgb = parseColorToRgb(map['--accent']);
    root.style.setProperty('--accent-rgb', accentRgb.slice(0, 3).join(', '));
  } else {
    root.style.removeProperty('--accent-rgb');
  }
  return map;
}

export function clearThemeTokens() {
  const root = document.documentElement;
  for (const token of THEME_TOKENS) root.style.removeProperty(token.name);
  root.style.removeProperty('--accent-rgb');
}
