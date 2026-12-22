/**
 * FIX28-E first-load trim: the language picker + honest pack
 * coverage, split out of ./i18n.js. Only Settings (lazy) renders
 * the picker, so first load no longer ships the picker markup
 * builder or PACK_META (./i18n_pack_meta.js, generated). The
 * welcome screen keeps its own compact language table.
 */
import { CATALOGUE_KEYS, getLang, t } from './i18n.js';
import { LANGUAGES } from './i18n_languages.js';
import { PACK_META } from './i18n_pack_meta.js';

/** Honest coverage: catalogue keys translated vs the English source. */
export function packCoverage() {
  const total = CATALOGUE_KEYS.length;
  return Object.fromEntries(LANGUAGES.map(({ code }) => {
    const translated = PACK_META[code]?.translated ?? 0;
    return [code, { translated, total, percent: Math.round((translated / total) * 100) }];
  }));
}

/**
 * Reusable language picker — Settings embeds it, and the welcome
 * screen can embed the same component before sign-in (onPick then
 * only needs setLang, which persists locally; after sign-in the
 * account setting takes over). Native-script name first, English
 * name beside it, greeting in that language, honest coverage.
 * Search matches native name, English name and code.
 */
export function renderLanguagePicker(container, { value = getLang(), onPick } = {}) {
  if (!container) return null;
  const coverage = packCoverage();
  container.textContent = '';
  container.classList.add('lang-picker');

  const search = document.createElement('input');
  search.type = 'search';
  search.className = 'lang-picker-search';
  search.placeholder = t('search_languages');
  search.setAttribute('aria-label', t('search_languages'));
  search.dataset.langSearch = '';

  const list = document.createElement('div');
  list.className = 'lang-picker-list';
  list.setAttribute('role', 'listbox');
  list.setAttribute('aria-label', t('choose_language'));

  const buttons = new Map();
  for (const meta of LANGUAGES) {
    const cov = coverage[meta.code];
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'lang-picker-item';
    btn.dataset.langCode = meta.code;
    btn.setAttribute('role', 'option');
    btn.setAttribute('aria-selected', String(meta.code === value));
    if (meta.code === value) btn.classList.add('is-current');
    btn.lang = meta.locale;
    btn.dir = meta.dir;

    const native = document.createElement('span');
    native.className = 'lang-picker-native';
    native.textContent = meta.native;
    const english = document.createElement('span');
    english.className = 'lang-picker-english';
    english.textContent = meta.english;
    const greeting = document.createElement('span');
    greeting.className = 'lang-picker-greeting';
    greeting.textContent = PACK_META[meta.code]?.greeting || '';
    const covEl = document.createElement('span');
    covEl.className = 'lang-picker-coverage';
    covEl.textContent = cov.percent >= 100
      ? t('fully_translated')
      : t('partly_translated', { percent: cov.percent });
    btn.append(native, english, greeting, covEl);
    btn.addEventListener('click', () => {
      for (const [code, b] of buttons) {
        b.classList.toggle('is-current', code === meta.code);
        b.setAttribute('aria-selected', String(code === meta.code));
      }
      if (onPick) onPick(meta.code);
    });
    buttons.set(meta.code, btn);
    list.appendChild(btn);
  }

  search.addEventListener('input', () => {
    const q = search.value.trim().toLowerCase();
    for (const meta of LANGUAGES) {
      const hit = !q || meta.native.toLowerCase().includes(q)
        || meta.english.toLowerCase().includes(q) || meta.code === q;
      buttons.get(meta.code).hidden = !hit;
    }
  });

  container.append(search, list);
  return { search, list, buttons };
}
