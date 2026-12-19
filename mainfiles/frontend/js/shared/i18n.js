/**
 * Sangam i18n foundation (P9-I18N) — every Indian language, honestly.
 *
 * All 22 scheduled languages of India are present in the picker with
 * their native name. Twelve of them (Hindi, Bengali, Tamil, Telugu,
 * Marathi, Gujarati, Kannada, Malayalam, Punjabi, Odia, Assamese,
 * Urdu) plus English translate the full core catalogue; the other ten
 * (Sanskrit, Nepali, Sindhi, Konkani, Maithili, Dogri, Santali,
 * Kashmiri, Manipuri, Bodo) carry a core pack — greeting, welcome and
 * navigation essentials — and fall back to English for the rest.
 * Arabic and Spanish stay as legacy core packs. Coverage is always
 * computed from the catalogue and shown in the picker; Sangam never
 * claims a language is finished when it is not.
 *
 * Contract kept from the earlier core-word packs: t(key), setLang(),
 * getLang(), isRtl(), applyI18n(), setLabelOverrides()
 * (packCoverage/renderLanguagePicker live in ./i18n_picker.js,
 * FIX28-E: Settings-only, lazy — first load does not ship them)
 * (the person's own words for core buttons still win over every pack).
 *
 * Fonts are offline-first system stacks per script (see style.css
 * html[data-script=...]); no CDN font is ever fetched for a language.
 * If a device lacks a script font, the browser's own fallback chain
 * renders it — the words are still correct Unicode.
 */
import { EN, CATALOGUE_KEYS } from './i18n_catalogue.js';

export { CATALOGUE_KEYS };

/** Loaded packs by code. English is eager (the universal fallback);
 * every other pack loads on demand (P51-PERF-MOBILE: first load used
 * to ship all 25 packs, 34,319 B gz, for the one language picked).
 * STRINGS fills in as packs arrive; t() falls back to English until
 * then, exactly as core packs already fall back per key. */
export const STRINGS = { en: EN };
const packLoads = new Map(); // code -> in-flight promise (single-flight)

/** Load one language pack (no-op for English / already loaded).
 * Resolves true when the pack is usable, false when the fetch failed
 * (English fallback stays; a later setLang retries). Concurrent
 * callers share one request. */
export function ensureLang(code) {
  if (!code || code === 'en' || STRINGS[code]) return Promise.resolve(true);
  if (!packLoads.has(code)) {
    packLoads.set(code, import(`./i18n_packs/${code}.js`)
      .then((m) => { STRINGS[code] = m.default; return true; })
      .catch(() => false)
      .finally(() => packLoads.delete(code)));
  }
  return packLoads.get(code);
}

/** Language registry. `scheduled` = Eighth Schedule of the Constitution
 * of India. Manipuri core strings use Bengali script (long used for
 * Manipuri alongside Meetei Mayek, shown as its native name); Sindhi
 * and Kashmiri use Arabic script and therefore right-to-left layout. */
// FIX43-D: the full registry (native/english names, scheduled
// flags) lives in ./i18n_languages.js for the lazy Settings
// picker; first load keeps only what boot needs per language —
// script, direction, locale — as [script, dir, locale].
const LANGUAGE_META = {
  en: ['latin', 'ltr', 'en-IN'],
  hi: ['devanagari', 'ltr', 'hi-IN'],
  bn: ['bengali', 'ltr', 'bn-IN'],
  ta: ['tamil', 'ltr', 'ta-IN'],
  te: ['telugu', 'ltr', 'te-IN'],
  mr: ['devanagari', 'ltr', 'mr-IN'],
  gu: ['gujarati', 'ltr', 'gu-IN'],
  kn: ['kannada', 'ltr', 'kn-IN'],
  ml: ['malayalam', 'ltr', 'ml-IN'],
  pa: ['gurmukhi', 'ltr', 'pa-IN'],
  or: ['odia', 'ltr', 'or-IN'],
  as: ['bengali', 'ltr', 'as-IN'],
  ur: ['nastaliq', 'rtl', 'ur-IN'],
  sa: ['devanagari', 'ltr', 'sa-IN'],
  ne: ['devanagari', 'ltr', 'ne-IN'],
  sd: ['arabic', 'rtl', 'sd-IN'],
  kok: ['devanagari', 'ltr', 'kok-IN'],
  mai: ['devanagari', 'ltr', 'mai-IN'],
  doi: ['devanagari', 'ltr', 'doi-IN'],
  sat: ['olchiki', 'ltr', 'sat-IN'],
  ks: ['arabic', 'rtl', 'ks-IN'],
  mni: ['bengali', 'ltr', 'mni-IN'],
  brx: ['devanagari', 'ltr', 'brx-IN'],
  ar: ['arabic', 'rtl', 'ar-SA'],
  es: ['latin', 'ltr', 'es-ES'],
};
const BY_CODE = Object.fromEntries(Object.entries(LANGUAGE_META)
  .map(([code, [script, dir, locale]]) => [code, { code, script, dir, locale }]));
const RTL_LANGS = new Set(Object.entries(LANGUAGE_META)
  .filter(([, [, dir]]) => dir === 'rtl').map(([code]) => code));
export const LANGUAGE_CODES = Object.keys(LANGUAGE_META);
export const LOCAL_LANG_KEY = 'sangam:language';

let lang = 'en';
let labelOverrides = {};
const listeners = new Set();

export function getLanguageMeta(code = lang) { return BY_CODE[code] || BY_CODE.en; }
export function getLang() { return lang; }
export function isRtl(code = lang) { return RTL_LANGS.has(code); }
export function onLangChange(fn) { listeners.add(fn); return () => listeners.delete(fn); }

/** Pre-login / device choice. The account setting wins once loaded;
 * this local copy is what the welcome screen can set before sign-in. */
export function getStoredLang() {
  try {
    const v = localStorage.getItem(LOCAL_LANG_KEY);
    return v && BY_CODE[v] ? v : null;
  } catch { return null; }
}

/** Which language to show first: a deliberate non-English account
 * choice wins, then the device choice made before sign-in, then the
 * account value (English), then a scheduled browser language. */
export function resolveInitialLang(accountLang, browserLangs) {
  if (accountLang && accountLang !== 'en' && BY_CODE[accountLang]) return accountLang;
  const stored = getStoredLang();
  if (stored) return stored;
  // First run (account still at its English default, no device choice):
  // greet the person in their browser's scheduled language if we have it.
  // An explicit English pick writes the device choice, so it still wins.
  for (const tag of browserLangs || []) {
    const code = String(tag).toLowerCase().split('-')[0];
    if (BY_CODE[code] && code !== 'en') return code;
  }
  if (accountLang && BY_CODE[accountLang]) return accountLang;
  return 'en';
}

export function setLang(code) {
  if (!BY_CODE[code]) return lang;
  if (!STRINGS[code]) {
    // Pack still loading: labels show English for the one small
    // fetch, then re-apply in place. A stale arrival (the person
    // already picked another language) only fills the cache — it
    // never repaints over the newer choice.
    void ensureLang(code).then((ok) => {
      if (!ok || lang !== code) return;
      applyI18n();
      for (const fn of listeners) { try { fn(code); } catch { /* listener's problem */ } }
      if (typeof document !== 'undefined' && document.dispatchEvent) {
        document.dispatchEvent(new CustomEvent('sangam:language-changed', { detail: { language: code } }));
      }
    });
  }
  lang = code;
  const meta = BY_CODE[code];
  if (typeof document !== 'undefined' && document.documentElement) {
    const root = document.documentElement;
    root.setAttribute('lang', meta.locale);
    root.setAttribute('dir', meta.dir === 'rtl' ? 'rtl' : 'ltr');
    root.setAttribute('data-script', meta.script);
    root.setAttribute('data-language', code);
  }
  try { localStorage.setItem(LOCAL_LANG_KEY, code); } catch { /* private mode */ }
  applyI18n();
  for (const fn of listeners) { try { fn(code); } catch { /* listener's problem */ } }
  if (typeof document !== 'undefined' && document.dispatchEvent) {
    document.dispatchEvent(new CustomEvent('sangam:language-changed', { detail: { language: code } }));
  }
  return lang;
}

function interpolate(template, params) {
  if (!params) return template;
  return template.replace(/\{(\w+)\}/g, (m, name) => {
    if (!(name in params)) return m;
    const v = params[name];
    return typeof v === 'number' ? formatNumber(v) : String(v);
  });
}

/**
 * Translate a catalogue key. Fallback chain: the person's own label
 * override → chosen language → English → the key itself (visible in
 * development, never a blank). With {count}, plural forms resolve via
 * Intl.PluralRules: t('chats_count', {count: 2}) reads chats_count.other.
 */
export function t(key, params) {
  let lookup = key;
  if (params && typeof params.count === 'number'
      && (STRINGS[lang]?.[`${key}.other`] || STRINGS.en[`${key}.other`])) {
    let category = 'other';
    try { category = new Intl.PluralRules(getLanguageMeta().locale).select(params.count); } catch { /* keep other */ }
    lookup = STRINGS[lang]?.[`${key}.${category}`] || STRINGS.en[`${key}.${category}`]
      ? `${key}.${category}` : `${key}.other`;
  }
  const raw = labelOverrides[lookup] || labelOverrides[key]
    || STRINGS[lang]?.[lookup] || STRINGS.en[lookup] || key;
  return interpolate(raw, params);
}

export function formatNumber(value, options) {
  try { return new Intl.NumberFormat(getLanguageMeta().locale, options).format(value); }
  catch { return String(value); }
}
export function formatDate(value, options = { dateStyle: 'medium' }) {
  const d = value instanceof Date ? value : new Date(value);
  if (Number.isNaN(d.getTime())) return '';
  try { return new Intl.DateTimeFormat(getLanguageMeta().locale, options).format(d); }
  catch { return d.toLocaleDateString(); }
}
export function formatRelative(value, unit = 'day') {
  try { return new Intl.RelativeTimeFormat(getLanguageMeta().locale, { numeric: 'auto' }).format(value, unit); }
  catch { return String(value); }
}

/** BCP-47 tag for browser speech recognition / synthesis. */
export function speechLocale(code = lang) { return getLanguageMeta(code).locale; }

/** Reply language: 'follow' tracks the interface language live;
 * 'auto' still matches the language the person writes in. */
export function effectiveReplyLanguage(setting, uiLang = lang) {
  if (setting === 'follow') return uiLang;
  return setting || 'auto';
}

/** Label the DOM. Elements opt in with data-i18n (text),
 * data-i18n-aria, data-i18n-placeholder, data-i18n-title. */
export function applyI18n(root = typeof document !== 'undefined' ? document : null) {
  if (!root || !root.querySelectorAll) return 0;
  let applied = 0;
  root.querySelectorAll('[data-i18n]').forEach((el) => {
    el.textContent = t(el.getAttribute('data-i18n')); applied += 1;
  });
  root.querySelectorAll('[data-i18n-aria]').forEach((el) => {
    el.setAttribute('aria-label', t(el.getAttribute('data-i18n-aria'))); applied += 1;
  });
  root.querySelectorAll('[data-i18n-placeholder]').forEach((el) => {
    el.setAttribute('placeholder', t(el.getAttribute('data-i18n-placeholder'))); applied += 1;
  });
  root.querySelectorAll('[data-i18n-title]').forEach((el) => {
    el.setAttribute('title', t(el.getAttribute('data-i18n-title'))); applied += 1;
  });
  return applied;
}

/** The person's own words for core buttons win over packs. */
export function setLabelOverrides(raw) {
  try {
    const parsed = typeof raw === 'string' ? JSON.parse(raw || '{}') : (raw || {});
    labelOverrides = {};
    for (const [k, v] of Object.entries(parsed)) {
      if (k in STRINGS.en && typeof v === 'string' && v.trim()) {
        labelOverrides[k] = v.trim().slice(0, 40);
      }
    }
  } catch { labelOverrides = {}; }
}
