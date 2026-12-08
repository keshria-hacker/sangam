/**
 * Theme tokens settings section (SG-0175, D-EXT-7).
 *
 * Settings > Appearance > Theme tokens. Each overridable token (see
 * `shared/theme_tokens.js`) shows its current effective value and a
 * text input for an override; an invalid value is refused with a
 * message and the previous value stays. Reset per token and reset-all
 * clear the overrides. Persistence is the `customThemeTokens` setting
 * (JSON string) via the settings store; the server validates the same
 * rules and 422s an invalid map. Overrides apply live through
 * `appearance.js` (inline custom properties on the document root).
 */
import { getSetting, setSetting } from '../../shared/settings_store.js';
import {
  THEME_TOKENS,
  isValidTokenValue,
  parseStoredThemeTokens,
  validateThemeTokens,
} from '../../shared/theme_tokens.js';
import { escapeHtml } from '../../shared/utils.js';

console.log('[Module] settings/theme_tokens.js loaded');

function readStoredMap() {
  const parsed = parseStoredThemeTokens(getSetting('customThemeTokens'));
  return parsed.ok ? parsed.map : {};
}

function effectiveValue(tokenName) {
  return getComputedStyle(document.documentElement).getPropertyValue(tokenName).trim();
}

export function renderThemeTokensSection(container) {
  const wrap = document.createElement('div');
  wrap.className = 'sp-custom-section';
  wrap.innerHTML = `
    <h3 class="sp-section-title"><i class="fa-solid fa-palette"></i> Theme tokens</h3>
    <p class="settings-hint">Override theme colors and corner radii (41 tokens: accent, surfaces, text, borders, semantic colors, code chrome, radii). Colors accept #rgb, #rrggbb, rgb(), rgba(), hsl() or hsla(); radii accept px or rem (up to 999px). Setting an accent derives its soft variant and text-on-accent automatically unless you set those too. Overrides apply immediately and survive theme switches; clearing one restores the theme default.</p>
    <div class="sp-section-body" data-tokens-body></div>
    <p class="settings-hint" data-tokens-error role="status" hidden></p>
    <button type="button" class="btn-secondary btn-sm" data-tokens-reset-all>Reset all theme tokens</button>`;
  container.appendChild(wrap);
  const body = wrap.querySelector('[data-tokens-body]');
  const errorEl = wrap.querySelector('[data-tokens-error]');

  function showError(message) {
    errorEl.hidden = !message;
    errorEl.textContent = message || '';
  }

  function render() {
    const stored = readStoredMap();
    body.innerHTML = THEME_TOKENS.map((token) => {
      const isCustom = Object.prototype.hasOwnProperty.call(stored, token.name);
      const current = effectiveValue(token.name);
      return `<div class="sp-setting-row">
        <div class="sp-setting-info">
          <div class="sp-setting-label"><code>${escapeHtml(token.name)}</code>${isCustom ? ' <span class="settings-hint">(custom)</span>' : ''}</div>
          <div class="sp-setting-desc">${escapeHtml(token.description)} Current: <code data-token-current="${escapeHtml(token.name)}">${escapeHtml(current || '—')}</code></div>
        </div>
        <div class="sp-setting-right">
          <input type="text" data-token-input="${escapeHtml(token.name)}" value="${escapeHtml(isCustom ? stored[token.name] : '')}"
                 placeholder="${escapeHtml(current || token.name)}" aria-label="Override ${escapeHtml(token.name)}"
                 spellcheck="false" autocomplete="off" class="theme-token-input">
          <button type="button" class="btn-secondary btn-sm" data-token-reset="${escapeHtml(token.name)}"
                  aria-label="Reset ${escapeHtml(token.name)}" title="Reset ${escapeHtml(token.name)} to theme default" ${isCustom ? '' : 'disabled'}>Reset</button>
        </div>
      </div>`;
    }).join('');
    body.querySelectorAll('[data-token-input]').forEach((input) => {
      input.addEventListener('change', () => {
        const name = input.dataset.tokenInput;
        const value = input.value.trim();
        const next = readStoredMap();
        if (!value) delete next[name];
        else next[name] = value;
        const checked = validateThemeTokens(next);
        if (!checked.ok) {
          showError(checked.error);
          render();
          return;
        }
        showError('');
        setSetting('customThemeTokens', JSON.stringify(checked.map));
        render();
      });
    });
    body.querySelectorAll('[data-token-reset]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const next = readStoredMap();
        delete next[btn.dataset.tokenReset];
        setSetting('customThemeTokens', JSON.stringify(next));
        showError('');
        render();
      });
    });
  }

  wrap.querySelector('[data-tokens-reset-all]').addEventListener('click', () => {
    setSetting('customThemeTokens', '{}');
    showError('');
    render();
  });

  document.addEventListener('sangam:settings-changed', (e) => {
    if (!wrap.isConnected) return;
    const key = e.detail?.key;
    if (key === 'customThemeTokens' || key === '*') render();
  });

  render();
}
