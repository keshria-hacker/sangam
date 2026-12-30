/**
 * Welcome store — the tiny eager slice of welcome.js (FIX18-SPEED).
 *
 * The welcome panel itself (artwork, shlokas, language table, stage
 * wiring) lazy-loads only when the auth screen actually shows: a
 * returning signed-in user never downloads or parses it. Auth still
 * needs these storage helpers on every boot (known-user mark, the
 * language choice carried into a new account), so they live here.
 * WELCOME_LANG_CODES mirrors WELCOME_LANGUAGES in welcome.js —
 * pinned equal by tests/test_fix18_speed.py.
 */

export const WELCOME_LANG_KEY = 'sangam:welcome-lang';
export const WELCOME_KNOWN_KEY = 'sangam:welcome-known-user';

export const WELCOME_LANG_CODES = [
  'en', 'hi', 'bn', 'ta', 'te', 'mr', 'gu', 'kn', 'ml', 'pa', 'or',
  'as', 'ur', 'sa', 'ne', 'kok', 'mai', 'doi', 'brx', 'sat', 'mni',
  'ks', 'sd',
];

export function storedWelcomeLang() {
  try {
    const v = localStorage.getItem(WELCOME_LANG_KEY);
    if (v && WELCOME_LANG_CODES.includes(v)) return v;
  } catch { /* storage unavailable */ }
  const nav = (navigator.language || 'en').slice(0, 2).toLowerCase();
  return WELCOME_LANG_CODES.includes(nav) ? nav : 'en';
}

export function isReturningUser() {
  try { return localStorage.getItem(WELCOME_KNOWN_KEY) === '1'; }
  catch { return false; }
}

export function markKnownUser() {
  try { localStorage.setItem(WELCOME_KNOWN_KEY, '1'); } catch { /* ok */ }
}
