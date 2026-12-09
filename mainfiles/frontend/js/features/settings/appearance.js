/**
 * Appearance — applies theme / font / density settings to the document.
 *
 * Phase 8 B2: replaces the deleted settings.js applySettings(). Reads from
 * the typed settings store (settings_store.js), not the legacy
 * localStorage 'sangam-settings' blob. Re-applies on 'sangam:settings-changed'.
 */
import { getSetting, setSetting, startSettingsSync } from '../../shared/settings_store.js';
import { applyThemeTokens } from '../../shared/theme_tokens.js';
import { CODE_THEME_URLS } from '../../shared/constants.js';
import { showToast } from '../../shared/toast.js';

console.log('[Module] settings/appearance.js loaded');

let wired = false;

/** Apply current appearance settings to the document. */
export function applyAppearance() {
  const theme = getSetting('theme') || 'dark';
  const root = document.documentElement;
  const effective = theme === 'system'
    ? (window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light')
    : theme;
  root.setAttribute('data-theme', effective === 'contrast' ? 'dark' : effective);
  root.toggleAttribute('data-high-contrast', effective === 'contrast');
  root.dataset.accent = getSetting('accentColor');
  root.dataset.fontFamily = getSetting('fontFamily');

  // D-SB-2: every theme toggle in the DOM (the mobile-topbar button —
  // the sidebar-footer one is gone) shows the current theme's icon.
  for (const toggle of document.querySelectorAll('[data-theme-toggle]')) {
    const themeIcon = toggle.querySelector('i');
    if (themeIcon) themeIcon.className = effective === 'light' ? 'fa-solid fa-sun' : 'fa-solid fa-moon';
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
  applyThemeTokens(getSetting('customThemeTokens'));
}

// REF-4 (D-REF-13): the toggle cycles all four themes in stored-value
// order — Dark → Light → System → High contrast — and names the new theme
// in a toast. The old implementation read the *effective* data-theme
// attribute and wrote only 'light'/'dark', silently destroying a stored
// 'system'/'contrast' choice on the first click (plan §8 S3).
const THEME_CYCLE = ['dark', 'light', 'system', 'contrast'];
const THEME_LABELS = { dark: 'Dark', light: 'Light', system: 'System', contrast: 'High contrast' };

/** Toggle theme (header button + Ctrl+Shift+T): cycle all four themes. */
export function toggleTheme() {
  const cur = getSetting('theme') || 'dark';
  const next = THEME_CYCLE[(THEME_CYCLE.indexOf(cur) + 1) % THEME_CYCLE.length];
  setSetting('theme', next);
  showToast({ type: 'info', title: `Theme: ${THEME_LABELS[next]}` });
}

/** Bind the header theme toggles; re-apply appearance on any settings change. */
export function initAppearance() {
  applyAppearance();
  if (wired) return;
  wired = true;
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
  document.addEventListener('sangam:settings-changed', (e) => {
    const key = e.detail?.key;
    if (!key || key === '*' || ['theme', 'accentColor', 'fontFamily', 'fontSize', 'codeTheme', 'density', 'reduceMotion', 'customThemeTokens'].includes(key)) {
      applyAppearance();
    }
  });
}
