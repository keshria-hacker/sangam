/** Sangam i18n (P9-I18N): 22 scheduled languages, honest coverage; full packs for 13, core packs fall back to English. */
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
export const LOCAL_LANG_KEY = 'sangam:language';

let lang = 'en';
let labelOverrides = {};

export function getLanguageMeta(code = lang) { return BY_CODE[code] || BY_CODE.en; }
export function getLang() { return lang; }
export function isRtl(code = lang) { return RTL_LANGS.has(code); }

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
export function effectiveReplyLanguage(setting, uiLang) {
  return setting === 'follow' ? (uiLang || lang) : (setting || 'auto');
}
export function formatDate(value, options) {
  try { return new Intl.DateTimeFormat(getLanguageMeta().locale, options).format(value); }
  catch { return String(value); }
}
/** BCP-47 tag for browser speech recognition / synthesis. */
export function speechLocale(code = lang) { return getLanguageMeta(code).locale; }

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
