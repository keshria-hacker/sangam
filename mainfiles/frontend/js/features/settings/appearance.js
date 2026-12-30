// Appearance — applies theme/font/density from the typed settings
// store; re-applies on 'sangam:settings-changed'.
import { getSetting, setSetting, startSettingsSync } from '../../shared/settings_store.js';
import { CODE_THEME_URLS, STORAGE_KEYS } from '../../shared/constants.js';
import { showToast } from '../../shared/toast.js';
import { apiFetch } from '../../shared/http.js';
import { SETTING_KEYS } from '../../shared/settings_core.js';
import { applyI18n, resolveInitialLang, setLang, setLabelOverrides } from '../../shared/i18n.js';


let wired = false;

// RL-E speed: artwork_core.js (1.4 KB gz) lazy-loads only when a
// scene/devotional chat background is actually chosen; none /
// gradient / dots / grid / image never fetch it, and the pre-paint
// cache in index.html already paints a returning user's art, so
// the async resolve does not flash. Latest call wins (resize).
let artworkPromise = null;
let artworkSeq = 0;

// theme_tokens.js loads lazily (custom tokens / colour vision only);
// re-reads on resolve so a change during the fetch wins.
let themeTokensModule = null;
let themeTokensPromise = null;
function applyThemeTokensLazy() {
  const stored = getSetting('customThemeTokens');
  const cv = getSetting('colourVision') || 'off'; // palette: lazy module
  if (themeTokensModule) {
    themeTokensModule.applyThemeTokens(stored);
    themeTokensModule.applyColourVision(cv);
    return;
  }
  const hasTokens = typeof stored === 'string'
    ? !['', '{}'].includes(stored.trim())
    : Boolean(stored && typeof stored === 'object'
      && Object.keys(stored).length);
  if (!hasTokens && cv === 'off') {
    const style = document.documentElement.style;
    let stale = false;
    for (let i = 0; i < style.length; i += 1) {
      const name = style[i];
      if (name.startsWith('--')
          && name !== '--ui-scale' && name !== '--chrome-bottom') {
        stale = true;
        break;
      }
    }
    if (!stale) return;
  }
  if (!themeTokensPromise) {
    themeTokensPromise = import('../../shared/theme_tokens.js')
      .then((m) => {
        themeTokensModule = m;
        m.applyThemeTokens(getSetting('customThemeTokens'));
        m.applyColourVision(getSetting('colourVision') || 'off');
      })
      .catch(() => { themeTokensPromise = null; });
  }
}

/** Apply current appearance settings to the document. */
export function applyAppearance() {
  const theme = getSetting('theme') || 'light';
  const root = document.documentElement;
  const effective = theme === 'system'
    ? (window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light')
    : theme;
  root.setAttribute('data-theme', effective === 'contrast' ? 'dark' : effective); // oled keeps its own token set
  root.toggleAttribute('data-high-contrast', effective === 'contrast');
  // Browser chrome follows the paper/ink ground.
  document.querySelector('meta[name="theme-color"]')?.setAttribute(
    'content', effective === 'light' ? '#F3EDE0' : effective === 'oled' ? '#000000' : '#1C1A17');
  root.dataset.accent = getSetting('accentColor');
  root.dataset.colourVision = getSetting('colourVision') || 'off';
  root.dataset.fontFamily = getSetting('fontFamily');

  // Every theme toggle shows the current icon and names it (RJ-E).
  for (const toggle of document.querySelectorAll('[data-theme-toggle]')) {
    const themeIcon = toggle.querySelector('i');
    if (themeIcon) themeIcon.className = effective === 'light' ? 'fa-solid fa-sun' : 'fa-solid fa-moon';
    const now = THEME_LABELS[theme] || THEME_LABELS[effective] || 'Light';
    toggle.setAttribute('aria-label', `Change theme (now ${now})`);
    toggle.setAttribute('title', `Theme: ${now} — tap to change (Ctrl+Shift+T)`);
  }

  const fontSize = getSetting('fontSize') ?? 14;
  document.body.setAttribute('data-font-size', String(fontSize));
  document.body.style.setProperty('--font-scale', String(fontSize / 15));
  document.body.setAttribute('data-density', String(getSetting('density') || 'comfortable'));
  document.body.toggleAttribute('data-reduce-motion', Boolean(getSetting('reduceMotion')));

  const selectedCodeTheme = getSetting('codeTheme');
  const codeTheme = selectedCodeTheme === 'auto' || effective === 'contrast'
    ? (effective === 'light' ? 'github' : 'github-dark')
    : selectedCodeTheme;
  const themeEl = document.getElementById('hljs-theme');
  if (themeEl && CODE_THEME_URLS[codeTheme]) {
    themeEl.href = CODE_THEME_URLS[codeTheme];
    document.body.setAttribute('data-code-theme', codeTheme);
  }

  // SG-0175 (D-EXT-7): user theme-token overrides apply as inline custom
  // properties on the document root, after the theme values above.
  applyThemeTokensLazy();
}

// P51B21-C: corner/line-height presets are CSS keyed by data-pref.

// P7-11b: every preference key is applied as body[data-pref-<kebab>] so
// CSS + chat behaviours share one source of truth; theme keys also set
// CSS vars (UI scale, any-installed-font, chat background, banner).
const PREF_KEYS = SETTING_KEYS; // P43-PERF: keys only, no schema parse
function kebab(key) { return key.replace(/[A-Z]/g, (c) => '-' + c.toLowerCase()); }
function safeFont(name) {
  const clean = String(name || '').replace(/[^a-zA-Z0-9 \-]/g, '').trim().slice(0, 80);
  return clean ? `'${clean}', ` : '';
}
export function applyPreferences(options = {}) {
  for (const key of PREF_KEYS) {
    const value = getSetting(key);
    if (value === undefined || value === null) continue;
    document.body.dataset['pref' + key[0].toUpperCase() + key.slice(1)] =
      typeof value === 'object' ? JSON.stringify(value) : String(value);
    document.body.setAttribute(`data-pref-${kebab(key)}`,
      typeof value === 'object' ? JSON.stringify(value) : String(value));
  }
  const scale = Number(getSetting('uiScale')) || 1;
  document.body.style.setProperty('--ui-scale', String(scale));
  document.documentElement.style.setProperty('--ui-scale', String(scale));
  document.documentElement.style.fontSize = `${Math.round(16 * scale)}px`;
  const font = safeFont(getSetting('customFontFamily'));
  if (font) document.body.style.setProperty('--font-body', `${font}ui-sans-serif, system-ui, sans-serif`);
  else document.body.style.removeProperty('--font-body');
  const display = safeFont(getSetting('displayFontFamily'));
  if (display) document.body.style.setProperty('--font-display', `${display}ui-sans-serif, system-ui, sans-serif`);
  else document.body.style.removeProperty('--font-display');
  const mono = safeFont(getSetting('monoFontFamily'));
  if (mono) document.body.style.setProperty('--font-mono', `${mono}ui-monospace, monospace`);
  else document.body.style.removeProperty('--font-mono');
  document.body.style.setProperty('--chat-bg-opacity', String(getSetting('chatBackgroundOpacity') ?? 0.35));
  // P38-TABBAR: strength of the Solid / Soft-tint tab bar (the style
  // itself rides body[data-pref-tab-bar-style] above; see-through is
  // the CSS default and needs no variable). Clamped so a hand-edited
  // value can never push the tint past its AA-checked cap.
  const tabBarOpacity = Number(getSetting('tabBarOpacity'));
  document.body.style.setProperty('--tab-bar-opacity',
    String(Number.isFinite(tabBarOpacity) ? Math.min(1, Math.max(0, tabBarOpacity)) : 1));
  document.body.style.setProperty('--chat-bg-blur', `${Number(getSetting('chatBackgroundBlur')) || 0}px`);
  // P39-UI32-CUSTOM: exact chat column width. 0 (the default) leaves
  // the Widescreen preset in charge; a set value is held to
  // 560-1600px and moves messages + composer together. Inline on
  // body so it wins over the preset rules; removing it is exact.
  const chatPx = Number(getSetting('chatColumnWidth')) || 0;
  if (chatPx > 0) {
    const px = `${Math.min(1600, Math.max(560, Math.round(chatPx)))}px`;
    document.body.style.setProperty('--chat-column-width', px);
    document.body.style.setProperty('--chat-max-w', px);
  } else {
    document.body.style.removeProperty('--chat-column-width');
    document.body.style.removeProperty('--chat-max-w');
  }
  // P40-UI33: details/inspector panel width (300px default is exact;
  // phones stack full-width in CSS regardless).
  const inspPx = Number(getSetting('inspectorWidth')) || 300;
  document.body.style.setProperty('--inspector-width',
    `${Math.min(560, Math.max(240, Math.round(inspPx)))}px`);
  // P51B20-C: panel share on body too (pre-painted from cache), so
  // the split grid is right before the tabs renderer runs.
  const panelPx = Number(getSetting('panelWidth'));
  document.body.style.setProperty('--panel-share',
    `${Number.isFinite(panelPx) ? Math.min(70, Math.max(30, Math.round(panelPx))) : 50}%`);
  // P9-WELCOME artwork backgrounds: perfect variant for this viewport,
  // fetched only when chosen (this runs after sign-in, never first-load).
  const bgId = getSetting('chatBackground');
  const img = String(getSetting('chatBackgroundImage') || '').trim();
  const seq = ++artworkSeq;
  const applyArt = (art, backgroundVariant) => {
    if (seq !== artworkSeq) return;
    if (art && art.group !== 'welcome') {
      const artUrl = new URL(backgroundVariant(art.id), document.baseURI).href;
      const artPos = `${art.focal[0]}% ${art.focal[1]}%`;
      document.body.style.setProperty('--chat-bg-image', `url("${artUrl}")`);
      document.body.style.setProperty('--chat-bg-position', artPos);
    // P51B22-C: cache the resolved variant so the pre-paint script
    // in index.html can paint scene/god artwork before boot (it
    // only trusts the cache when the saved id still matches).
      try {
        localStorage.setItem('sangam:bg-art',
          JSON.stringify([art.id, artUrl, artPos]));
      } catch { /* private mode: boot still paints it */ }
    } else if (/^(https?:|data:image\/|\/)/.test(img)) {
      document.body.style.setProperty(
        '--chat-bg-image', `url("${img.replace(/"/g, '')}")`);
      document.body.style.removeProperty('--chat-bg-position');
    } else {
      document.body.style.removeProperty('--chat-bg-image');
      document.body.style.removeProperty('--chat-bg-position');
    }
  };
  if (typeof bgId === 'string' && /^(scene|god)-/.test(bgId)) {
    artworkPromise ??= import('../../shared/artwork_core.js')
      .catch(() => { artworkPromise = null; return null; });
    void artworkPromise.then((m) => {
      if (m) applyArt(m.artworkById(bgId), m.backgroundVariant);
    });
  } else {
    applyArt(null, null);
  }
  applyAnnouncementBanner();
  syncChromeBottom();
  applyPersonalization(Boolean(options.fromResize));
  checkVersionNotices();
}

// largest type look move the tab strip, so publish its real bottom.
function syncChromeBottom() {
  const tab = document.getElementById('tabStrip');
  if (tab) document.documentElement.style.setProperty(
    '--chrome-bottom', `${Math.round(tab.getBoundingClientRect().bottom)}px`);
}

// P8-PREF-1: language/direction, own button words, opt-in own CSS.
// CSS mirror of backend sanitize_custom_css: nothing that loads,
// sends, or runs; the server already sanitized before storing.
const CSS_DANGEROUS = /@import|url\s*\(|expression\s*\(|javascript:|vbscript:|behavior\s*:|-moz-binding|<\/?\s*style|@font-face|@charset/i;
export function sanitizeCssClient(css) {
  return String(css || '').slice(0, 8000).split(/(?<=\})/)
    .filter((chunk) => chunk.trim() && !CSS_DANGEROUS.test(chunk) && !chunk.includes('<'))
    .join('').trim();
}
// SWARM-A: unchanged language+overrides skips i18n on resize;
// overrides set before setLang = one full scan, not two.
let lastI18nSig = null;
export function applyPersonalization(fromResize = false) {
  try {
    const langCode = resolveInitialLang(getSetting('language'), navigator.languages);
    const overrides = getSetting('labelOverrides') || '{}';
    const signature = `${langCode}\0${overrides}`;
    if (!(fromResize && signature === lastI18nSig)) {
      setLabelOverrides(overrides);
      if (setLang(langCode) !== langCode) applyI18n();
      lastI18nSig = signature;
    }
  } catch {}
  let style = document.getElementById('sangam-custom-css');
  const css = getSetting('customCssEnabled') ? sanitizeCssClient(getSetting('customCss')) : '';
  if (!css) { style?.remove(); return; }
  if (!style) {
    style = document.createElement('style');
    style.id = 'sangam-custom-css';
    document.head.appendChild(style);
  }
  if (style.textContent !== css) style.textContent = css;
  // P14-PERF: first load ships subset Font Awesome fonts (only the
  // icons Sangam's UI names, unicode-range scoped). Custom CSS that
  // names Font Awesome may use any icon, so lazy-load the full sheet
  // — the same fallback message HTML gets in shared/markdown.js.
  if (/font\s*awesome|\bfa-/i.test(css)) {
    import('../../shared/markdown.js')
      .then((m) => m.ensureFullFontAwesomeSheet())
      .catch(() => {});
  }
}
function applyAnnouncementBanner() {
  const text = String(getSetting('announcementBanner') || '').trim();
  let banner = document.getElementById('announcementBanner');
  if (!text || sessionStorage.getItem('sangam:banner-dismissed') === text) {
    banner?.remove(); return;
  }
  if (!banner) {
    banner = document.createElement('div');
    banner.id = 'announcementBanner';
    banner.className = 'announcement-banner';
    banner.setAttribute('role', 'status');
    document.body.prepend(banner);
  }
  banner.dataset.type = getSetting('announcementBannerType') || 'info';
  banner.textContent = text;
  const close = document.createElement('button');
  close.type = 'button'; close.textContent = '✕'; close.setAttribute('aria-label', 'Dismiss announcement');
  close.addEventListener('click', () => {
    sessionStorage.setItem('sangam:banner-dismissed', text); banner.remove();
  });
  banner.appendChild(close);
}
let versionChecked = false;
async function checkVersionNotices() {
  if (versionChecked) return;
  // WB-STARTUP: /api/version needs auth; calling it on the welcome
  // screen produced a 401 console error on every cold open. Wait
  // until a session exists (applyAppearance runs again after login).
  if (!localStorage.getItem(STORAGE_KEYS.ACCESS_TOKEN) && !document.cookie.includes('sangam_csrf=')) return;
  versionChecked = true;
  try {
    const res = await apiFetch('/version', {}, false);
    if (!res.ok) return;
    const data = await res.json();
    const version = String(data.version || '');
    if (!version) return;
    const seen = localStorage.getItem('sangam:seen-version');
    if (seen && seen !== version && getSetting('whatsNewOnLogin') !== false) {
      showToast({ type: 'info', title: `Sangam ${version}`, message: "What's new is in Settings → About → Changelog." });
    } else if (seen && seen !== version && getSetting('updateToasts') !== false) {
      showToast({ type: 'info', title: `Updated to Sangam ${version}` });
    }
    localStorage.setItem('sangam:seen-version', version);
  } catch { /* offline: no notice, honestly */ }
}

// REF-4 (D-REF-13): the toggle cycles all four themes in stored-value
// order — Dark → Light → System → High contrast — and names the new theme
// in a toast. The old implementation read the *effective* data-theme
// attribute and wrote only 'light'/'dark', silently destroying a stored
// 'system'/'contrast' choice on the first click (plan §8 S3).
const THEME_CYCLE = ['dark', 'light', 'system', 'contrast', 'oled'];
const THEME_LABELS = { dark: 'Dark', light: 'Light', system: 'System', contrast: 'High contrast', oled: 'OLED black' };

/** Toggle theme (header button + Ctrl+Shift+T): cycle all four themes. */
export function toggleTheme() {
  const cur = getSetting('theme') || 'light';
  const next = THEME_CYCLE[(THEME_CYCLE.indexOf(cur) + 1) % THEME_CYCLE.length];
  setSetting('theme', next);
  showToast({ type: 'info', title: `Theme: ${THEME_LABELS[next]}` });
}

/** Bind the header theme toggles; re-apply appearance on any settings change. */
export function initAppearance() {
  applyAppearance();
  applyPreferences();
  checkVersionNotices();
  if (wired) return;
  wired = true;
  if (window.ResizeObserver) {
    const ro = new ResizeObserver(syncChromeBottom);
    for (const el of document.querySelectorAll('.app-shell,#tabStrip')) {
      ro.observe(el);
    }
  }
  // D-SB-2: the theme toggle is the mobile-topbar button only now (the
  // sidebar-footer #themeToggle is gone) — class-bound so it keeps
  // working; #themeToggle is not referenced anywhere any more.
  for (const toggle of document.querySelectorAll('[data-theme-toggle]')) {
    toggle.addEventListener('click', toggleTheme);
  }
  // OPT-7 (D-OPT7-5): re-read server settings when the page regains
  // focus or an out-of-band PUT lands, so the theme (and every other
  // appearance setting) applies live without a reload.
  startSettingsSync();
  window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => {
    if (getSetting('theme') === 'system') applyAppearance();
  });
  // SWARM-A: rAF-coalesce resize; width-only (artwork variant),
  // height-only = mobile URL bar, chrome is RO-covered above.
  let resizeRaf = 0;
  let lastWidth = window.innerWidth;
  window.addEventListener('resize', () => {
    if (resizeRaf || window.innerWidth === lastWidth) return;
    resizeRaf = requestAnimationFrame(() => {
      resizeRaf = 0;
      lastWidth = window.innerWidth;
      applyPreferences({ fromResize: true });
    });
  }, { passive: true });
  document.addEventListener('sangam:settings-changed', (e) => {
    const key = e.detail?.key;
    applyPreferences();
    if (!key || key === '*' || ['theme', 'accentColor', 'fontFamily', 'fontSize', 'codeTheme', 'density', 'reduceMotion', 'customThemeTokens', 'cornerStyle', 'colourVision', 'language', 'labelOverrides'].includes(key)) {
      applyAppearance();
    }
  });
}
