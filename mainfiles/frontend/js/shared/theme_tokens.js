/**
 * Custom theme tokens — the overridable CSS custom properties (SG-0175, D-EXT-7).
 *
 * Pure module: no DOM at import time. The overridable set is deliberately
 * small — the tokens an advanced user most plausibly wants to change, all
 * of which exist in `mainfiles/frontend/css/style.css` under `:root` or
 * `[data-theme="..."]`. Every other custom property is internal and may
 * change without notice (see `docs/extensions/CONTRACT.md`).
 *
 * Overrides are stored as the `customThemeTokens` setting (a JSON string,
 * default `'{}'`) and applied by `applyThemeTokens()` as inline custom
 * properties on `documentElement` — inline beats the theme stylesheet,
 * so an override survives a theme switch. A hex `--accent` also derives
 * `--accent-rgb` so the focus ring follows the accent.
 *
 * Rules (mirrored by `backend/schema_migration.py::validate_custom_theme_tokens`
 * so the server 422s what the UI refuses; keep both in sync):
 * - Colors: #rgb / #rrggbb / #rrggbbaa / rgb() / rgba() / hsl() / hsla().
 *   Named colors are not accepted — they are ambiguous across themes.
 * - Lengths: px or rem, 0–64 px (0–4 rem).
 */

export const THEME_TOKENS = [
  { name: '--accent', label: 'Accent', kind: 'color', description: 'Actions, links and selected states.' },
  { name: '--accent-soft', label: 'Accent (soft)', kind: 'color', description: 'Softer accent for secondary emphasis.' },
  { name: '--on-accent', label: 'Text on accent', kind: 'color', description: 'Text placed on the accent color.' },
  { name: '--bg-base', label: 'Page background', kind: 'color', description: 'The page ground.' },
  { name: '--bg-surface', label: 'Panel background', kind: 'color', description: 'Sidebar, topbar and panels.' },
  { name: '--bg-elevated', label: 'Raised background', kind: 'color', description: 'Cards, popovers, dropdowns and modals.' },
  { name: '--bg-elevated-2', label: 'Sunken background', kind: 'color', description: 'Wells, active rows and inset fields.' },
  { name: '--text-primary', label: 'Primary text', kind: 'color', description: 'Main body text.' },
  { name: '--text-secondary', label: 'Secondary text', kind: 'color', description: 'Supporting text.' },
  { name: '--text-tertiary', label: 'Tertiary text', kind: 'color', description: 'Muted text.' },
  { name: '--border', label: 'Border', kind: 'color', description: 'Default borders and dividers.' },
  { name: '--border-strong', label: 'Strong border', kind: 'color', description: 'Emphasised borders.' },
  { name: '--radius-md', label: 'Corner radius', kind: 'length', description: 'Medium corner radius for cards and buttons.' },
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

/** True when `value` is a valid length override (px/rem, 0–64 px). */
export function isValidLength(value) {
  if (typeof value !== 'string') return false;
  const m = LENGTH_RE.exec(value.trim());
  if (!m) return false;
  const px = m[2] === 'rem' ? Number(m[1]) * 16 : Number(m[1]);
  return px >= 0 && px <= 64;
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
export function hexToRgb(value) {
  if (typeof value !== 'string') return null;
  const v = value.trim();
  let m = /^#([0-9a-fA-F]{3})$/.exec(v);
  if (m) {
    const [r, g, b] = m[1].split('').map((c) => parseInt(c + c, 16));
    return [r, g, b];
  }
  m = /^#([0-9a-fA-F]{6})([0-9a-fA-F]{2})?$/.exec(v);
  if (m) {
    return [parseInt(m[1].slice(0, 2), 16), parseInt(m[1].slice(2, 4), 16), parseInt(m[1].slice(4, 6), 16)];
  }
  return null;
}

/**
 * Apply validated token overrides to the document root as inline custom
 * properties. Pass the raw stored setting string; invalid entries are
 * ignored (the settings UI + server validation refuse them at write
 * time, so a stored invalid value can only come from an older client).
 * A hex `--accent` also sets `--accent-rgb` so the focus ring follows.
 * Call `clearThemeTokens()` to remove every override.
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
  const accentRgb = hexToRgb(map['--accent']);
  if (accentRgb) root.style.setProperty('--accent-rgb', accentRgb.join(', '));
  else root.style.removeProperty('--accent-rgb');
  return map;
}

export function clearThemeTokens() {
  const root = document.documentElement;
  for (const token of THEME_TOKENS) root.style.removeProperty(token.name);
  root.style.removeProperty('--accent-rgb');
}
