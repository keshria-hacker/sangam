/**
 * Saved themes — named, per-account themes for the Theme Studio (Phase 2D
 * batch FIN-2, D-FIN-2-1…D-FIN-2-5).
 *
 * Pure module: no DOM at import time. A saved theme is
 * `{ id, name, theme, tokens }` — `tokens` is a `customThemeTokens` map
 * (validated by `shared/theme_tokens.js`), `theme` is the stored mode
 * (see THEME_MODES) captured when the theme was
 * created, so applying a saved theme restores the mode as well as the
 * overrides. Since FIN-3 (D-FIN-3-4) a saved theme may also carry an
 * optional `accent` field — the `accentColor` preset name
 * (see ACCENT_PRESETS) active when the theme was saved. A custom
 * accent needs no extra field: it already lives in `tokens['--accent']`
 * and wins over the preset on apply exactly as FIN-1 explicit-wins
 * dictates. A theme without `accent` (every FIN-2 theme) says nothing
 * about the accent: applying it leaves the current preset untouched.
 *
 * Storage is the `savedThemes` setting (a JSON string, default
 * `'{"version":1,"themes":[]}'`), same user_preferences row as every
 * other setting. The server mirrors these rules in
 * `backend/schema_migration.py::validate_saved_themes` and 422s an
 * invalid map; the drift test `tests/test_saved_themes.py` pins the two
 * sides. Import/export uses the `sangam-theme` envelope
 * `{ kind: "sangam-theme", version: 1, name, theme, tokens }` — an
 * unknown or extra field is refused with a named error, never silently
 * dropped (D-FIN-2-5). Since FIN-3 (D-FIN-3-4) the envelope may also
 * carry the optional `accent` preset name, carried through import and
 * export exactly like the saved-theme field.
 *
 * Contrast probe (gate item 8, D-FIN-2-3 — extends D-FIN-1-3): the
 * validator accepts explicit values as-is, so a low-contrast explicit
 * pair can exist; `checkThemeContrastPairs()` measures the effective
 * accent/on-accent and text/background pairs and the Studio warns live
 * instead of rejecting. The derived on-accent (used when `--on-accent`
 * is not explicitly overridden) always clears WCAG AA by construction
 * (D-FIN-1-3, worst case 4.58:1).
 */

import {
  THEME_TOKEN_NAMES,
  contrastRatio,
  deriveOnAccent,
  parseColorToRgb,
  validateThemeTokens,
} from './theme_tokens.js';

export const SAVED_THEMES_DEFAULT = '{"version":1,"themes":[]}';
export const SAVED_THEMES_VERSION = 1;
export const MAX_SAVED_THEMES = 50;
export const MAX_THEME_NAME_LENGTH = 64;
export const THEME_MODES = ['mono', 'dark', 'light', 'system', 'contrast', 'oled'];
export const ACCENT_PRESETS = ['auto', 'amber', 'blue', 'teal', 'leaf', 'plum', 'clay'];
// FIX46-L: a saved theme may carry the whole look, not only colours —
// the plain design choices from "Design your Sangam" (text, spacing,
// message box, panels, motion, background strength). Same presence
// rule as accent/tabBar: absent = applying leaves those choices alone.
// Allowlisted keys/values only, mirroring settings_schema.js; the
// server mirrors this in schema_migration.py::_is_valid_look.
export const LOOK_OPTIONS = {
  density: ['compact', 'comfortable', 'roomy'],
  cornerStyle: ['sharp', 'soft', 'round'],
  fontFamily: ['default', 'system', 'serif'],
  lineHeight: ['compact', 'comfortable', 'roomy', 'extra'],
  letterSpacing: ['normal', 'wide', 'wider'],
  composerSize: ['compact', 'comfortable', 'roomy'],
  composerRadius: ['soft', 'round', 'square'],
  composerTransparency: ['solid', 'soft', 'clear'],
  composerDensity: ['compact', 'comfortable', 'roomy'],
  sidebarBorder: ['soft', 'hidden', 'clear'],
  panelSide: ['right', 'left'],
  artifactOpenMode: ['beside', 'tab'],
  messageSpacing: ['compact', 'comfortable', 'roomy'],
  widescreenMode: ['narrow', 'default', 'wide', 'full'],
  // P51-D: the whole look means the whole look — background artwork,
  // composer tint, code theme and message-action look ride along too.
  // The background *image URL* never does (it is the user's own link,
  // not a look to export); 'image' alone keeps the applier's image.
  composerTint: ['none', 'warm', 'accent'],
  backgroundScope: ['everywhere', 'chat'],
  codeTheme: ['auto', 'github', 'github-dark'],
  messageActionsVisibility: ['latest', 'always', 'hover'],
  messageActionLabels: ['words', 'icons'],
  chatBackground: ['none', 'scene-lotus-dawn', 'scene-diya',
    'scene-peacock-feather', 'scene-temple-himalaya', 'scene-ganga-ghat',
    'scene-banyan', 'scene-marigold-bells', 'scene-yamuna-flute',
    'scene-tulsi-sandhya', 'scene-monsoon-courtyard', 'scene-river-sunrise', 'scene-moon-temple', 'scene-rangoli-morning', 'god-hanuman', 'god-kali', 'god-saraswati',
    'god-shri-ram', 'god-vishnu', 'god-shiv', 'god-ganesh', 'god-durga',
    'god-lakshmi', 'gradient', 'dots', 'grid', 'image'],
  // P51B2-D: message/welcome look rides along too.
  welcomeArt: ['chalk', 'oil', 'motif'],
  // P51B5-D: Home layout count is part of the look too.
  homeRecentChats: ['3', '5', '8'],
  // P51B6-C: how a quote lands in the draft is part of the look too.
  quoteStyle: ['quote', 'plain'],
  // P51B11-C: message text direction is pure display; it escaped
  // the look, so Paper read Current with messages flipped RTL and
  // saved themes dropped it.
  chatDirection: ['auto', 'ltr', 'rtl'],
  announcementBannerType: ['info', 'success', 'warning'],
};
export const LOOK_NUMBER_RANGES = {
  fontSize: [11, 20], uiScale: [0.9, 1.5], sidebarWidth: [220, 420],
  panelWidth: [30, 70], chatBackgroundOpacity: [0, 1],
  inspectorWidth: [240, 560], chatColumnWidth: [0, 1600],
  chatBackgroundBlur: [0, 24],
};
export const LOOK_BOOLEAN_KEYS = ['reduceMotion', 'chatBubble',
  'accessibilityMode', 'codeLinesWrap',
  // P51B2-D: replies on background/bubble, message pictures/times,
  // welcome greeting/shloka, sidebar start, message-box buttons.
  'assistantBubble', 'showMessageAvatars', 'showMessageTimes',
  'welcomeGreeting', 'welcomeShloka', 'sidebarStartsOpen', 'sidebarHover',
  'composerShowAttach', 'composerShowSources', 'composerShowMode',
  'composerShowTools', 'composerShowTune', 'composerShowBackground',
  'composerShowTemporary', 'composerShowActivity',
  'composerShowTokenCounter',
  // P51B5-D: pure interface-presence/motion choices that escaped the
  // look, so Paper read Current and saved themes dropped them.
  'fadeStreamingText', 'chatHoverPreviews', 'floatingQuickActions',
  'showInputSelections',
  // P51B6-C: pure display choices that escaped the look, so Paper
  // read Current and saved themes dropped them.
  'collapseCodeBlocks', 'displayUsername', 'displayChatTitleInTab'];
// P51B4-D: installed-font names are part of the look too. They were
// reset by "Reset design" but escaped saved themes and ready looks,
// so "Paper (default)" could read Current while a custom font still
// overrode the preset. Names only (appearance.js strips anything
// that is not a plain font name before use); 80 chars like safeFont.
export const LOOK_STRING_KEYS = ['customFontFamily', 'displayFontFamily',
  'monoFontFamily'];
export const LOOK_KEYS = [...Object.keys(LOOK_OPTIONS),
  ...Object.keys(LOOK_NUMBER_RANGES), ...LOOK_BOOLEAN_KEYS,
  ...LOOK_STRING_KEYS];
function checkLook(value) {
  if (!isPlainObject(value)) return { ok: false, error: 'Saved theme "look" must be an object of design choices.' };
  const look = {};
  for (const [key, v] of Object.entries(value)) {
    if (LOOK_OPTIONS[key]) {
      if (!LOOK_OPTIONS[key].includes(v)) return { ok: false, error: `Saved theme look "${key}" is not a known choice.` };
    } else if (LOOK_NUMBER_RANGES[key]) {
      const [lo, hi] = LOOK_NUMBER_RANGES[key];
      if (typeof v !== 'number' || !(v >= lo && v <= hi)) return { ok: false, error: `Saved theme look "${key}" must be ${lo} to ${hi}.` };
    } else if (LOOK_BOOLEAN_KEYS.includes(key)) {
      if (typeof v !== 'boolean') return { ok: false, error: `Saved theme look "${key}" must be true or false.` };
    } else if (LOOK_STRING_KEYS.includes(key)) {
      if (typeof v !== 'string' || v.length > 80
          || /[^a-zA-Z0-9 \-]/.test(v)) {
        return { ok: false, error: `Saved theme look "${key}" must be a plain font name.` };
      }
    } else {
      return { ok: false, error: `Unknown saved-theme look field: ${key}.` };
    }
    look[key] = v;
  }
  return { ok: true, look };
}
// P39-UI32-CUSTOM: the optional tab-bar look captured in a saved theme
// (the P38-TABBAR leftover), same presence rule as `accent`: a theme
// without `tabBar` says nothing and applying it leaves the current
// tab bar untouched. Shape { style, opacity }, opacity 0-1.
export const TAB_BAR_STYLES = ['transparent', 'solid', 'tint'];

function checkTabBar(value) {
  if (!isPlainObject(value)
      || Object.keys(value).some((k) => k !== 'style' && k !== 'opacity')
      || !TAB_BAR_STYLES.includes(value.style)
      || typeof value.opacity !== 'number'
      || !(value.opacity >= 0 && value.opacity <= 1)) {
    return { ok: false, error: 'Saved theme "tabBar" must be {style: transparent, solid or tint, opacity: 0 to 1}.' };
  }
  return { ok: true, tabBar: { style: value.style, opacity: value.opacity } };
}
export const THEME_IMPORT_KIND = 'sangam-theme';
export const MAX_THEME_IMPORT_BYTES = 256 * 1024;

const ID_RE = /^[A-Za-z0-9_-]{1,64}$/;

/** A fresh saved-theme id (UUID where available, safe fallback otherwise). */
export function newSavedThemeId() {
  try {
    if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
      return crypto.randomUUID();
    }
  } catch { /* fall through to the fallback below */ }
  return `theme-${Date.now().toString(36)}-${Math.floor(Math.random() * 0xffffff).toString(16)}`;
}

/**
 * `#RRGGBB` for a colour value in any accepted form, or null when it
 * does not parse. The alpha channel is dropped — the Studio colour
 * picker holds opaque colours only (D-FIN-2-6: the picker shows the
 * opaque equivalent of a translucent value, and changing the picker
 * writes opaque hex; the hex field stays the precise path).
 */
export function colorToPickerHex(value) {
  const parsed = parseColorToRgb(value);
  if (!parsed) return null;
  return `#${parsed.slice(0, 3).map((n) => Math.max(0, Math.min(255, n))
    .toString(16).padStart(2, '0')).join('')}`.toUpperCase();
}

function isPlainObject(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function checkNoExtraFields(obj, allowed, what) {
  for (const key of Object.keys(obj)) {
    if (!allowed.has(key)) return { ok: false, error: `Unknown ${what} field: ${key}.` };
  }
  return { ok: true };
}

/**
 * Validate one saved-theme object. Returns `{ ok: true, theme }` with
 * the normalised theme, or `{ ok: false, error }` with a named error.
 * `existingNames` (lower-cased names already stored) makes a duplicate
 * name a refusal (D-FIN-2-2); pass an empty set when the name is not
 * being checked against a store (import validates the name shape only
 * and the editor checks the duplicate itself — see
 * `validateThemeImport`).
 */
export function validateSavedThemeObject(value, existingNames = new Set()) {
  if (!isPlainObject(value)) return { ok: false, error: 'Saved theme must be an object.' };
  const extra = checkNoExtraFields(value, new Set(['id', 'name', 'theme', 'tokens', 'accent', 'tabBar', 'look']), 'saved-theme');
  if (!extra.ok) return extra;
  if (typeof value.id !== 'string' || !ID_RE.test(value.id)) {
    return { ok: false, error: 'Saved theme id must be 1-64 letters, digits, "-" or "_".' };
  }
  if (typeof value.name !== 'string' || !value.name.trim()
      || value.name.trim().length > MAX_THEME_NAME_LENGTH) {
    return { ok: false, error: `Saved theme name must be 1-${MAX_THEME_NAME_LENGTH} characters.` };
  }
  const name = value.name.trim();
  if (existingNames.has(name.toLowerCase())) {
    return { ok: false, error: `Duplicate saved theme name: ${name}.` };
  }
  if (!THEME_MODES.includes(value.theme)) {
    return { ok: false, error: 'Saved theme "theme" must be one of mono, dark, light, system, contrast, oled.' };
  }
  // D-FIN-3-4: the optional accent preset, captured at save time. A
  // missing field is not an error — every FIN-2 theme lacks it, and
  // applying such a theme leaves the current preset untouched.
  if (value.accent !== undefined && !ACCENT_PRESETS.includes(value.accent)) {
    return { ok: false, error: 'Saved theme "accent" must be one of auto, amber, blue, teal, leaf, plum, clay.' };
  }
  let tabBar;
  if (value.tabBar !== undefined) {
    const checkedBar = checkTabBar(value.tabBar);
    if (!checkedBar.ok) return checkedBar;
    tabBar = checkedBar.tabBar;
  }
  let look;
  if (value.look !== undefined) {
    const checkedLook = checkLook(value.look);
    if (!checkedLook.ok) return checkedLook;
    look = checkedLook.look;
  }
  const tokens = validateThemeTokens(value.tokens);
  if (!tokens.ok) return tokens;
  const theme = { id: value.id, name, theme: value.theme, tokens: tokens.map };
  if (value.accent !== undefined) theme.accent = value.accent;
  if (tabBar !== undefined) theme.tabBar = tabBar;
  if (look !== undefined) theme.look = look;
  return { ok: true, theme };
}

/**
 * Validate a parsed `savedThemes` store object. Returns
 * `{ ok: true, store: { version, themes } }` or `{ ok: false, error }`.
 */
export function validateSavedThemes(value) {
  if (!isPlainObject(value)) {
    return { ok: false, error: 'Saved themes must be an object with "version" and "themes".' };
  }
  const extra = checkNoExtraFields(value, new Set(['version', 'themes']), 'saved-themes');
  if (!extra.ok) return extra;
  if (value.version !== SAVED_THEMES_VERSION) {
    return { ok: false, error: `Unsupported saved-themes version: ${JSON.stringify(value.version)}.` };
  }
  if (!Array.isArray(value.themes)) {
    return { ok: false, error: 'Saved themes must be a list.' };
  }
  if (value.themes.length > MAX_SAVED_THEMES) {
    return { ok: false, error: `Too many saved themes (maximum ${MAX_SAVED_THEMES}).` };
  }
  const themes = [];
  const names = new Set();
  const ids = new Set();
  for (const raw of value.themes) {
    const checked = validateSavedThemeObject(raw, names);
    if (!checked.ok) return checked;
    if (ids.has(checked.theme.id)) {
      return { ok: false, error: `Duplicate saved theme id: ${checked.theme.id}.` };
    }
    ids.add(checked.theme.id);
    names.add(checked.theme.name.toLowerCase());
    themes.push(checked.theme);
  }
  return { ok: true, store: { version: SAVED_THEMES_VERSION, themes } };
}

/** Parse the stored `savedThemes` JSON string into a validated store. */
export function parseStoredSavedThemes(stored) {
  if (typeof stored !== 'string' || !stored.trim()) {
    return { ok: true, store: { version: SAVED_THEMES_VERSION, themes: [] } };
  }
  let parsed;
  try {
    parsed = JSON.parse(stored);
  } catch {
    return { ok: false, error: 'Saved themes must be valid JSON.' };
  }
  return validateSavedThemes(parsed);
}

/** The export envelope for one saved theme (D-FIN-2-5, D-FIN-3-4). */
export function themeExportObject(theme) {
  const exported = {
    kind: THEME_IMPORT_KIND,
    version: SAVED_THEMES_VERSION,
    name: theme.name,
    theme: theme.theme,
    tokens: theme.tokens,
  };
  // The accent preset rides along only when the theme captured one —
  // a FIN-2 theme (or one without an accent) exports without the field
  // and imports back without it.
  if (theme.accent !== undefined) exported.accent = theme.accent;
  if (theme.tabBar !== undefined) exported.tabBar = { ...theme.tabBar };
  if (theme.look !== undefined) exported.look = { ...theme.look };
  return exported;
}

/**
 * Validate a parsed theme-import object. Returns `{ ok: true, theme }`
 * with a fresh id, or `{ ok: false, error }` with a named error.
 * Unknown/extra fields are refused, never silently dropped (D-FIN-2-5).
 */
export function validateThemeImport(value) {
  if (!isPlainObject(value)) return { ok: false, error: 'Theme import must be an object.' };
  const extra = checkNoExtraFields(value, new Set(['kind', 'version', 'name', 'theme', 'tokens', 'accent', 'tabBar', 'look']), 'theme');
  if (!extra.ok) return extra;
  if (value.kind !== THEME_IMPORT_KIND) {
    return { ok: false, error: `Theme import kind must be "${THEME_IMPORT_KIND}".` };
  }
  if (value.version !== SAVED_THEMES_VERSION) {
    return { ok: false, error: `Unsupported theme version: ${JSON.stringify(value.version)}.` };
  }
  const checked = validateSavedThemeObject({
    id: newSavedThemeId(),
    name: value.name,
    theme: value.theme,
    tokens: value.tokens,
    ...(value.accent !== undefined ? { accent: value.accent } : {}),
    ...(value.tabBar !== undefined ? { tabBar: value.tabBar } : {}),
    ...(value.look !== undefined ? { look: value.look } : {}),
  });
  if (!checked.ok) return checked;
  return { ok: true, theme: checked.theme };
}

/** Parse + validate a theme-import JSON string. */
export function parseThemeImport(text) {
  if (typeof text !== 'string' || !text.trim()) {
    return { ok: false, error: 'Theme import must be valid JSON.' };
  }
  let parsed;
  try {
    parsed = JSON.parse(text);
  } catch {
    return { ok: false, error: 'Theme import must be valid JSON.' };
  }
  return validateThemeImport(parsed);
}

// ------------------------------------------------------- contrast probe (FIN-2)
// Gate item 8: every saved theme's derived pairs must clear WCAG AA.
// The probe measures EFFECTIVE values (theme defaults + overrides, as
// the Studio reads them from computed styles after applying a theme),
// so it covers derived and explicit pairs alike.

export const CONTRAST_AA_MIN = 4.5;

/**
 * Measure the contrast pairs of a theme from its effective colour
 * values. `values` is `{ accent, onAccent, textPrimary, bgBase, inputBg,
 * userBubble, composerBg, dangerStrong, onDanger, focusRing }`
 * (CSS colour strings; a missing value skips that pair). Returns one
 * entry per measurable pair: `{ pair, ratio, passes, derived }`.
 * `derived` is true when the on-accent was derived from the accent
 * (D-FIN-1-2) rather than explicitly set — a derived pair always
 * passes by construction, and the entry says so.
 */
export function checkThemeContrastPairs(values) {
  const out = [];
  const accentRgb = parseColorToRgb(values?.accent);
  if (accentRgb) {
    const onRgb = parseColorToRgb(values?.onAccent);
    if (onRgb) {
      const ratio = contrastRatio(accentRgb.slice(0, 3), onRgb.slice(0, 3));
      out.push({ pair: 'accent', ratio, passes: ratio >= CONTRAST_AA_MIN, derived: false });
    } else {
      // No explicit on-accent: the derived value (D-FIN-1-2) is used.
      const derived = deriveOnAccent(accentRgb.slice(0, 3));
      const derivedRgb = derived === '#FFFFFF' ? [255, 255, 255] : [0, 0, 0];
      const ratio = contrastRatio(accentRgb.slice(0, 3), derivedRgb);
      out.push({ pair: 'accent', ratio, passes: ratio >= CONTRAST_AA_MIN, derived: true });
    }
  }
  const textRgb = parseColorToRgb(values?.textPrimary);
  const bgRgb = parseColorToRgb(values?.bgBase);
  if (accentRgb && bgRgb) {
    // H5: links/selected words do not use the raw accent — they use
    // --accent-text, the accent mixed 30% toward the ink
    // (P51B122-I), so a white/yellow accent's links stay readable.
    // Measuring the raw accent claimed links were 1.17:1 when the
    // words on screen were ~6:1. Measure the mix when the ink is
    // known; the raw accent still shows as marks (selected
    // outlines, progress, checkboxes), a non-text pair at 3:1.
    const mix = textRgb
      ? accentRgb.slice(0, 3).map((v, i) => v * 0.3 + textRgb[i] * 0.7)
      : accentRgb.slice(0, 3);
    const ratio = contrastRatio(mix, bgRgb.slice(0, 3));
    out.push({ pair: 'accent-text', ratio, passes: ratio >= CONTRAST_AA_MIN, derived: Boolean(textRgb) });
    const mark = contrastRatio(accentRgb.slice(0, 3), bgRgb.slice(0, 3));
    out.push({ pair: 'accent-mark', ratio: mark, passes: mark >= 3, derived: false });
  }
  if (textRgb && bgRgb) {
    const ratio = contrastRatio(textRgb.slice(0, 3), bgRgb.slice(0, 3));
    out.push({ pair: 'text', ratio, passes: ratio >= CONTRAST_AA_MIN, derived: false });
  }
  // P38-CUSTOMIZE: the newly overridable text-bearing surfaces get the
  // same live AA warning (never a rejection — D-FIN-1-3). The focus
  // outline is non-text, so its floor is the WCAG 3:1 non-text minimum.
  const surfacePairs = [
    ['input-text', values?.inputBg], ['bubble-text', values?.userBubble],
    ['composer-text', values?.composerBg],
  ];
  for (const [pair, surface] of surfacePairs) {
    const surfaceRgb = parseColorToRgb(surface);
    if (textRgb && surfaceRgb) {
      const ratio = contrastRatio(textRgb.slice(0, 3), surfaceRgb.slice(0, 3));
      out.push({ pair, ratio, passes: ratio >= CONTRAST_AA_MIN, derived: false });
    }
  }
  const dangerRgb = parseColorToRgb(values?.dangerStrong);
  const onDangerRgb = parseColorToRgb(values?.onDanger);
  if (dangerRgb && onDangerRgb) {
    const ratio = contrastRatio(dangerRgb.slice(0, 3), onDangerRgb.slice(0, 3));
    out.push({ pair: 'danger-text', ratio, passes: ratio >= CONTRAST_AA_MIN, derived: false });
  }
  const focusRgb = parseColorToRgb(values?.focusRing);
  if (focusRgb && bgRgb) {
    const ratio = contrastRatio(focusRgb.slice(0, 3), bgRgb.slice(0, 3));
    out.push({ pair: 'focus-ring', ratio, passes: ratio >= 3, derived: false });
  }
  return out;
}

/**
 * The gate-8 probe for one saved theme, from its effective values
 * (see `checkThemeContrastPairs`): `{ theme, pairs, passes }`.
 * `passes` is false when any measurable pair is below WCAG AA.
 */
export function checkSavedThemeContrast(theme, effectiveValues) {
  const pairs = checkThemeContrastPairs(effectiveValues);
  return { theme: theme?.name ?? '', pairs, passes: pairs.every((p) => p.passes) };
}

// Re-exported for callers that only import this module.
export { THEME_TOKEN_NAMES };
