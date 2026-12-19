/**
 * Theme Studio — Settings > Appearance (Phase 2D batch FIN-2, D-FIN-2-1…D-FIN-2-7).
 *
 * Replaces the old text-input-only token section (SG-0175, D-EXT-7):
 * a visual editor with real colour pickers (swatch + hex field) for
 * every overridable token (49, grouped per FIN-1's THEME_TOKEN_GROUPS),
 * plain-language labels (raw CSS variable names are hidden), a preview
 * strip showing the live theme on representative components, named saved
 * themes (create / rename / delete / apply / duplicate), import/export
 * JSON, and a labelled reset ladder (one token, one group, whole theme
 * to its preset, everything to defaults).
 *
 * Accent freedom (FIN-3, D-FIN-3-1…D-FIN-3-5): the Accent section at
 * the top is the single `--accent` control — a free colour picker plus
 * a hex/rgb field, with Amber / Blue / Teal as one-click preset
 * swatches (a swatch selects the preset and clears the custom accent).
 * It writes the same `--accent` token the old token row wrote, so
 * FIN-1's auto-derivation and AA guard apply unchanged; the section
 * also shows the derived soft/on-accent values and their measured
 * contrast ratio live. Saved themes capture the accent preset in an
 * optional `accent` field (D-FIN-3-4); a theme without one leaves the
 * current preset untouched on apply.
 *
 * Persistence is the `customThemeTokens` setting (JSON string) for the
 * live overrides and the `savedThemes` setting for named themes — same
 * user_preferences row, server-validated (422 on an invalid map). Old
 * `customThemeTokens` values migrate forward unchanged (D-FIN-1-4).
 * Edits apply live to the whole app through `appearance.js`; the
 * preview strip is the at-a-glance view, not a separate sandbox.
 *
 * No arbitrary CSS injection, ever (D-FIN-4 — no free-form stylesheet
 * field). No per-surface themes (D-FIN-5 — global only). The syntax
 * palette stays preset-linked to the code theme (D-FIN-2).
 *
 * Contrast (D-FIN-2-3, gate item 8): the editor WARNS live when an
 * effective pair is below WCAG AA 4.5:1 (text on accent, main text on
 * page background) — it never rejects an explicit value (D-FIN-1-3),
 * so no stored map is ever invalidated by a pair rule.
 */
import { getSetting, setSetting } from '../../shared/settings_store.js';
import { getDefault } from '../../shared/settings_schema.js';
import {
  isValidTokenValue,
  parseStoredThemeTokens,
  validateThemeTokens,
} from '../../shared/theme_tokens.js';
// FIX18-SPEED: presentation catalogue is Settings-lazy, not first-load.
import {
  THEME_TOKENS,
  THEME_TOKEN_GROUPS,
} from '../../shared/theme_tokens_catalogue.js';
import {
  ACCENT_PRESETS,
  MAX_THEME_IMPORT_BYTES,
  SAVED_THEMES_VERSION,
  checkThemeContrastPairs,
  colorToPickerHex,
  newSavedThemeId,
  parseStoredSavedThemes,
  parseThemeImport,
  themeExportObject,
  validateSavedThemes,
} from '../../shared/saved_themes.js';
import { escapeHtml, syncRovingTabStops } from '../../shared/utils.js';
import { disclosureHtml } from '../../shared/disclosure.js';
import { showToast } from '../../shared/toast.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { downloadText } from '../../shared/downloads.js';


// Validation marks and focuses the blamed field (UI rounds 17-20
// pattern); typing clears the mark.
function markInvalid(field) {
  if (!field) return;
  field.setAttribute('aria-invalid', 'true');
  const clear = () => field.removeAttribute('aria-invalid');
  field.addEventListener('input', clear, { once: true });
  field.addEventListener('change', clear, { once: true });
  field.focus();
}

const THEME_MODE_LABELS = { dark: 'Dark', light: 'Light', system: 'System', contrast: 'High contrast' };
const ACCENT_PRESET_LABELS = { amber: 'Amber', blue: 'Blue', teal: 'Teal' };
const GROUP_LABELS = new Map(THEME_TOKEN_GROUPS.map((g) => [g.id, g.label]));

function readStoredMap() {
  const parsed = parseStoredThemeTokens(getSetting('customThemeTokens'));
  return parsed.ok ? parsed.map : {};
}

function readStoredThemes() {
  const parsed = parseStoredSavedThemes(getSetting('savedThemes'));
  return parsed.ok ? parsed.store : { version: SAVED_THEMES_VERSION, themes: [] };
}

function effectiveValue(tokenName) {
  return getComputedStyle(document.documentElement).getPropertyValue(tokenName).trim();
}

function tokenCount(map) {
  return Object.keys(map).length;
}

function slugify(name) {
  return name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '') || 'theme';
}

// P7-UI-2 preset gallery: one-click looks before the token editor.
// A preset is a theme mode + accent preset + token map applied through
// the same validated settings the editor writes — OLED true black is
// pure #000 surfaces, not a new theme mode, so saved themes, import/
// export and the contrast guard all keep working unchanged.
const THEME_PRESETS = [
  { id: 'sangam-dark', description: 'Warm dark ink paper, for evenings.', label: 'Sangam Dark', theme: 'dark', accent: 'amber',
    tokens: {}, swatches: ['#171512', '#221E19', '#D99A62', '#F2EAD9'] },
  { id: 'paper-light', description: 'Warm paper — the default, matching the chalk artwork.', label: 'Paper Light', theme: 'light', accent: 'amber',
    tokens: {}, swatches: ['#F4F1EA', '#FFFFFF', '#96501A', '#2B2118'] },
  { id: 'oled-black', description: 'True black surfaces, easy on OLED screens.', label: 'OLED true black', theme: 'dark', accent: 'teal',
    tokens: { '--bg-base': '#000000', '--bg-surface': '#000000',
      '--bg-elevated': '#0A0A0A', '--bg-elevated-2': '#111111',
      '--bg-elevated-3': '#161616', '--bg-hover': '#1A1A1A',
      '--bg-active': '#222222', '--code-block-bg': '#000000',
      '--border-soft': '#262626', '--border': '#333333' },
    swatches: ['#000000', '#0A0A0A', '#72DEC8', '#FFFFFF'] },
  { id: 'midnight', description: 'Deep blue dark for late work.', label: 'Midnight', theme: 'dark', accent: 'blue',
    tokens: { '--bg-base': '#0B1220', '--bg-surface': '#101A2E',
      '--bg-elevated': '#16233C', '--bg-elevated-2': '#1C2C4A' },
    swatches: ['#0B1220', '#16233C', '#8EC0FF', '#E8EEF7'] },
  { id: 'warm-sepia', description: 'Soft cream light, gentle on the eyes.', label: 'Warm Sepia', theme: 'light', accent: 'amber',
    tokens: { '--bg-base': '#F7EFE3', '--bg-surface': '#FDF8EF',
      '--bg-elevated': '#FFFFFF', '--bg-elevated-2': '#F1E4D0' },
    swatches: ['#F7EFE3', '#FFFFFF', '#96501A', '#3A2A1A'] },
  { id: 'high-contrast', description: 'Strongest contrast for readability.', label: 'High contrast', theme: 'contrast', accent: 'blue',
    tokens: {}, swatches: ['#000000', '#1A1A1A', '#8EC0FF', '#FFFFFF'] },
];
const QUICK_CORNERS = [
  { id: 'sharp', label: 'Sharp', tokens: { '--radius-md': '4px', '--radius-lg': '6px', '--radius-xl': '8px' } },
  { id: 'default', label: 'Default', tokens: {} },
  { id: 'round', label: 'Round', tokens: { '--radius-md': '20px', '--radius-lg': '26px', '--radius-xl': '32px' } },
];

export function renderThemeTokensSection(container) {
  const wrap = document.createElement('div');
  wrap.className = 'sp-custom-section';
  wrap.innerHTML = `
    <h3 class="sp-section-title"><i class="fa-solid fa-palette" aria-hidden="true"></i> Colours and corners</h3>
    <div data-preset-gallery></div>
    <div data-quick-mix></div>
    ${disclosureHtml({ summary: 'accepted colour formats',
      bodyHtml: '<p class="settings-hint">Colours: #rgb, #rrggbb, rgb(), hsl(). Corner roundness: px or rem. Clearing a value restores the preset.</p>' })}
    <div class="studio-preview" data-studio-preview role="group" aria-label="Theme preview">
      <span class="btn-primary studio-preview-btn" aria-hidden="true">Accent button</span>
      <div class="studio-preview-card">Card <span class="studio-preview-muted">muted text</span></div>
      <div class="studio-preview-bubble">Chat bubble</div>
      <pre class="studio-preview-code">code block</pre>
      <span class="studio-preview-badge">Badge</span>
    </div>
    <div class="studio-accent" data-accent-section>
      <h4 class="sp-section-subtitle">Accent</h4>
      <p class="settings-hint">Any colour, both themes. Soft variant and text-on-accent derive automatically (WCAG AA).</p>
      <div class="studio-row studio-accent-row">
        <input type="color" data-accent-picker aria-label="Pick accent colour" class="studio-picker">
        <input type="text" data-accent-input aria-label="Accent colour (hex or rgb)"
          placeholder="#2F6FB3" spellcheck="false" autocomplete="off" class="theme-token-input">
        <span class="studio-accent-swatches" role="group" aria-label="Accent presets">
          ${ACCENT_PRESETS.map((preset) => `<button type="button" class="btn-secondary btn-sm studio-swatch" data-accent-swatch="${preset}" aria-label="${ACCENT_PRESET_LABELS[preset]} accent preset">${ACCENT_PRESET_LABELS[preset]}</button>`).join('')}
        </span>
        <span class="settings-hint" data-accent-state></span>
      </div>
      <p class="settings-hint" data-accent-derived></p>
    </div>
    <div class="studio-tabbar" data-tabbar-section>
      <h4 class="sp-section-subtitle">Tab bar</h4>
      <p class="settings-hint">The bar of tabs at the top. See-through blends with the page — that is the default. Pick a look and watch the real tab bar change; your choice is saved for you.</p>
      <div class="studio-row" role="group" aria-label="Tab bar look">
        <button type="button" class="btn-secondary btn-sm" data-tabbar-style="transparent" aria-pressed="true">See-through</button>
        <button type="button" class="btn-secondary btn-sm" data-tabbar-style="solid" aria-pressed="false">Solid bar</button>
        <button type="button" class="btn-secondary btn-sm" data-tabbar-style="tint" aria-pressed="false">Soft colour tint</button>
        <button type="button" class="btn-secondary btn-sm" data-tabbar-reset>Reset tab bar</button>
      </div>
      <div class="studio-row">
        <label class="studio-label" for="studio-tabbar-strength">Strength</label>
        <input type="range" id="studio-tabbar-strength" data-tabbar-strength min="0" max="100" step="5"
          aria-label="Tab bar strength" aria-describedby="studio-tabbar-strength-hint" class="studio-range">
        <span class="settings-hint studio-tabbar-value" data-tabbar-strength-value></span>
        <span class="settings-hint" id="studio-tabbar-strength-hint" data-tabbar-strength-hint>Strength applies to Solid bar and Soft colour tint.</span>
      </div>
      <div class="studio-tabbar-preview" aria-hidden="true">
        <div class="tab-strip">
          <span class="tab tab-active"><i class="fa-solid fa-comment" aria-hidden="true"></i><span>Chat</span></span>
          <span class="tab"><i class="fa-solid fa-folder-open" aria-hidden="true"></i><span>Files</span></span>
          <span class="tab"><i class="fa-solid fa-gear" aria-hidden="true"></i><span>Settings</span></span>
        </div>
      </div>
    </div>
    <p class="settings-hint studio-warning" data-contrast-warnings role="status" hidden></p>
    <div data-saved-themes></div>
    <details class="sg-disclosure studio-import-export">
      <summary>Show details: import or export a look</summary>
      <p class="settings-hint">Theme JSON in or out. Invalid imports are refused with a named error.</p>
      <div class="studio-row">
        <button type="button" class="btn-secondary btn-sm" data-export-current-download>Download current theme</button>
        <button type="button" class="btn-secondary btn-sm" data-export-current-copy>Copy current theme</button>
        <button type="button" class="btn-secondary btn-sm" data-export-dtcg>Download design tokens (DTCG)</button>
        <button type="button" class="btn-secondary btn-sm" data-import-file-btn>Import from file…</button>
        <input type="file" accept=".json,application/json" data-import-file hidden>
      </div>
      <label class="studio-label" for="studio-import-paste">Or paste theme JSON</label>
      <textarea id="studio-import-paste" data-import-paste rows="3" spellcheck="false" autocomplete="off"
        placeholder='{"kind": "sangam-theme", "version": 1, "name": "My theme", "theme": "dark", "tokens": {}}'></textarea>
      <div class="studio-row">
        <button type="button" class="btn-secondary btn-sm" data-import-paste-btn>Import pasted theme</button>
      </div>
      <p class="settings-hint" data-import-status role="status" hidden></p>
    </details>
    <details class="sg-disclosure" data-token-editor>
      <summary>Show details: fine-tune every colour</summary>
      <div class="sp-section-body" data-tokens-body></div>
    </details>
    <p class="settings-hint" data-tokens-error role="status" hidden></p>
    <div class="studio-row">
      <button type="button" class="btn-secondary btn-sm" data-tokens-reset-all>Reset colours to preset defaults</button>
      <button type="button" class="btn-secondary btn-sm" data-appearance-reset-all>Reset everything to defaults</button>
    </div>`;
  container.appendChild(wrap);
  const body = wrap.querySelector('[data-tokens-body]');
  const errorEl = wrap.querySelector('[data-tokens-error]');
  const savedEl = wrap.querySelector('[data-saved-themes]');
  const importStatusEl = wrap.querySelector('[data-import-status]');
  const warningsEl = wrap.querySelector('[data-contrast-warnings]');
  const accentPicker = wrap.querySelector('[data-accent-picker]');
  const accentInput = wrap.querySelector('[data-accent-input]');
  const accentStateEl = wrap.querySelector('[data-accent-state]');
  const accentDerivedEl = wrap.querySelector('[data-accent-derived]');

  // Live picker/slider writes must not trigger a full re-render while
  // the user is still dragging (it would rebuild the control under
  // their pointer). setSetting dispatches synchronously, so a flag set
  // just before it is seen — and cleared — by the listener below.
  let suppressRenderOnce = false;
  let renamingId = null;

  function showError(message) {
    errorEl.hidden = !message;
    errorEl.textContent = message || '';
  }

  function showImportStatus(message, isError) {
    importStatusEl.hidden = !message;
    importStatusEl.textContent = message || '';
    importStatusEl.dataset.error = isError ? 'true' : 'false';
  }

  /** Live contrast warnings from the EFFECTIVE values (gate item 8). */
  function updateWarnings() {
    const pairs = checkThemeContrastPairs({
      accent: effectiveValue('--accent'),
      onAccent: effectiveValue('--on-accent'),
      textPrimary: effectiveValue('--text-primary'),
      bgBase: effectiveValue('--bg-base'),
      inputBg: effectiveValue('--input-bg'),
      userBubble: effectiveValue('--user-bubble'),
      composerBg: effectiveValue('--composer-bg'),
      dangerStrong: effectiveValue('--danger-strong'),
      onDanger: effectiveValue('--on-danger'),
      focusRing: effectiveValue('--focus-ring'),
    });
    const failing = pairs.filter((p) => !p.passes);
    if (!failing.length) {
      warningsEl.hidden = true;
      warningsEl.textContent = '';
      return;
    }
    warningsEl.hidden = false;
    warningsEl.textContent = failing.map((p) => (
      p.pair === 'accent'
        ? `Contrast warning: text on the accent colour is ${p.ratio.toFixed(2)}:1, below the 4.5:1 WCAG AA minimum.`
        : p.pair === 'accent-text'
          ? `Contrast warning: the accent colour as text (links, selected states) on the page background is ${p.ratio.toFixed(2)}:1, below the 4.5:1 WCAG AA minimum.`
          : p.pair === 'focus-ring'
            ? `Contrast warning: the keyboard focus outline on the page background is ${p.ratio.toFixed(2)}:1, below the 3:1 minimum for outlines.`
            : `Contrast warning: ${{ text: 'main text on the page background', 'input-text': 'text in typing boxes', 'bubble-text': 'text in your messages', 'composer-text': 'text in the message box', 'danger-text': 'text on the delete button' }[p.pair] || 'main text'} is ${p.ratio.toFixed(2)}:1, below the 4.5:1 WCAG AA minimum.`
    )).join(' ');
  }

  function writeTokens(next) {
    const checked = validateThemeTokens(next);
    if (!checked.ok) {
      showError(checked.error);
      render();
      return false;
    }
    showError('');
    // FIN-3: a write that changes nothing must not dispatch. Text
    // inputs fire a native `change` on blur when their value changed
    // since focus — so moving focus from the accent field into a token
    // field re-fires the accent handler with the already-stored value.
    // Dispatching then would re-render and rebuild the token field
    // under the user's (or a probe's) pointer mid-fill. The map is
    // already stored, so skipping the dispatch is a pure no-op.
    const current = readStoredMap();
    const nextKeys = Object.keys(checked.map);
    const same = nextKeys.length === Object.keys(current).length
      && nextKeys.every((key) => current[key] === checked.map[key]);
    if (same) return true;
    setSetting('customThemeTokens', JSON.stringify(checked.map));
    return true;
  }

  // FIN-3 (D-FIN-3-1/2): the Accent section is the single --accent
  // control. It mirrors the effective accent into the picker + text
  // field, marks the active preset (or Custom), and shows the derived
  // soft/on-accent values with their measured contrast ratio, so the
  // AA guard is visible as well as probed. It only updates values —
  // the section DOM is static, so its listeners (wired once below)
  // survive every render.
  function renderAccent() {
    const stored = readStoredMap();
    const isCustom = Object.prototype.hasOwnProperty.call(stored, '--accent');
    const preset = getSetting('accentColor') || 'amber';
    const accent = effectiveValue('--accent');
    const soft = effectiveValue('--accent-soft');
    const onAccent = effectiveValue('--on-accent');
    accentPicker.value = colorToPickerHex(isCustom ? stored['--accent'] : accent) || '#000000';
    accentInput.value = isCustom ? stored['--accent'] : '';
    accentInput.placeholder = accent || '#2F6FB3';
    for (const btn of wrap.querySelectorAll('[data-accent-swatch]')) {
      btn.setAttribute('aria-pressed', (!isCustom && btn.dataset.accentSwatch === preset) ? 'true' : 'false');
    }
    accentStateEl.textContent = isCustom
      ? 'Custom accent'
      : `Preset: ${ACCENT_PRESET_LABELS[preset] || preset}`;
    // D-POL-2 (R-46): the derived values are chips, not one run-on line.
    const [pair] = checkThemeContrastPairs({ accent, onAccent });
    accentDerivedEl.innerHTML = pair
      ? `<span class="derived-chip">Soft <code>${escapeHtml(soft || '—')}</code></span><span class="derived-chip">Text on accent <code>${escapeHtml(onAccent || '—')}</code></span><span class="derived-chip">Contrast ${pair.ratio.toFixed(2)}:1${pair.passes ? ' (WCAG AA)' : ' — below the 4.5:1 WCAG AA minimum'}</span>`
      : '';
  }

  // Picker drag: live write without a re-render (see
  // suppressRenderOnce) so the picker keeps working while dragged;
  // the derived readout updates directly.
  accentPicker.addEventListener('input', () => {
    const hex = accentPicker.value.toUpperCase();
    accentInput.value = hex;
    const next = readStoredMap();
    next['--accent'] = hex;
    const checked = validateThemeTokens(next);
    if (!checked.ok) { showError(checked.error); return; }
    showError('');
    suppressRenderOnce = true;
    setSetting('customThemeTokens', JSON.stringify(checked.map));
    updateWarnings();
    renderAccent();
  });

  // Precise path: hex, rgb(), hsl() (incl. alpha) — the same forms
  // the token validator accepts. Empty clears the custom accent and
  // the preset takes over again.
  accentInput.addEventListener('change', () => {
    const raw = accentInput.value.trim();
    const next = readStoredMap();
    if (!raw) {
      delete next['--accent'];
    } else if (!isValidTokenValue('--accent', raw)) {
      // Keep the typed value and focus: re-rendering threw both
      // away, so fixing one character meant starting over.
      showError(`That is not a colour Sangam understands: ${JSON.stringify(accentInput.value)}. Try a hex value like #B45309.`);
      markInvalid(accentInput);
      return;
    } else {
      next['--accent'] = raw;
    }
    writeTokens(next);
  });

  // Preset swatch: select the preset and clear the custom accent, so
  // the preset's own light/dark shades apply (D-FIN-3-1).
  wrap.querySelectorAll('[data-accent-swatch]').forEach((btn) => {
    btn.addEventListener('click', () => {
      setSetting('accentColor', btn.dataset.accentSwatch);
      const next = readStoredMap();
      delete next['--accent'];
      writeTokens(next);
    });
  });

  // P38-TABBAR: the Tab bar section. Static DOM like Accent — render
  // only mirrors the stored choice into pressed states + the slider,
  // so listeners survive. Every write applies live to the real strip
  // (appearance.js) and to the preview, which reuses the strip's own
  // classes. See-through is the default; Reset returns to it.
  const tabbarStrength = wrap.querySelector('[data-tabbar-strength]');
  const tabbarStrengthValue = wrap.querySelector('[data-tabbar-strength-value]');
  function renderTabBar() {
    const style = getSetting('tabBarStyle') || 'transparent';
    for (const btn of wrap.querySelectorAll('[data-tabbar-style]')) {
      btn.setAttribute('aria-pressed', btn.dataset.tabbarStyle === style ? 'true' : 'false');
    }
    const opacity = Number(getSetting('tabBarOpacity'));
    const pct = Math.round((Number.isFinite(opacity) ? Math.min(1, Math.max(0, opacity)) : 1) * 100);
    tabbarStrength.value = String(pct);
    tabbarStrength.disabled = style === 'transparent';
    tabbarStrengthValue.textContent = `${pct}%`;
  }
  wrap.querySelectorAll('[data-tabbar-style]').forEach((btn) => {
    btn.addEventListener('click', () => setSetting('tabBarStyle', btn.dataset.tabbarStyle));
  });
  tabbarStrength.addEventListener('input', () => {
    tabbarStrengthValue.textContent = `${tabbarStrength.value}%`;
    // Live drag without a re-render (see suppressRenderOnce).
    suppressRenderOnce = true;
    setSetting('tabBarOpacity', Number(tabbarStrength.value) / 100);
  });
  wrap.querySelector('[data-tabbar-reset]').addEventListener('click', () => {
    setSetting('tabBarStyle', getDefault('tabBarStyle'));
    setSetting('tabBarOpacity', getDefault('tabBarOpacity'));
    showToast({ type: 'success', title: 'Tab bar reset to see-through' });
  });

  // Returns '' on success, the named error on failure (no re-render on
  // failure, so the name field keeps its value and the caller can show
  // the error on the saved-themes line).
  function writeThemes(store) {
    const checked = validateSavedThemes(store);
    if (!checked.ok) {
      showError(checked.error);
      return checked.error;
    }
    showError('');
    setSetting('savedThemes', JSON.stringify(checked.store));
    return '';
  }

  function renderSavedThemes() {
    const store = readStoredThemes();
    const rows = store.themes.map((theme) => {
      const isRenaming = renamingId === theme.id;
      const nameCell = isRenaming
        ? `<input type="text" data-rename-input="${escapeHtml(theme.id)}" value="${escapeHtml(theme.name)}"
             aria-label="Rename theme ${escapeHtml(theme.name)}" class="provider-key-input studio-name-input">
           <button type="button" class="btn-secondary btn-sm" data-rename-save="${escapeHtml(theme.id)}" aria-label="Save name for theme ${escapeHtml(theme.name)}">Save name</button>
           <button type="button" class="btn-secondary btn-sm" data-rename-cancel="${escapeHtml(theme.id)}" aria-label="Cancel renaming theme ${escapeHtml(theme.name)}">Cancel</button>`
        : `<strong>${escapeHtml(theme.name)}</strong>
           <span class="settings-hint">${escapeHtml(THEME_MODE_LABELS[theme.theme] || theme.theme)} · ${tokenCount(theme.tokens)} ${tokenCount(theme.tokens) === 1 ? 'override' : 'overrides'}</span>`;
      return `<div class="sp-setting-row" data-saved-row="${escapeHtml(theme.id)}">
        <div class="sp-setting-info">${nameCell}</div>
        <div class="sp-setting-right studio-actions">
          <button type="button" class="btn-secondary btn-sm" data-saved-apply="${escapeHtml(theme.id)}" data-saved-action aria-label="Apply theme ${escapeHtml(theme.name)}">Apply</button>
          <button type="button" class="btn-secondary btn-sm" data-saved-duplicate="${escapeHtml(theme.id)}" data-saved-action aria-label="Duplicate theme ${escapeHtml(theme.name)}">Duplicate</button>
          <button type="button" class="btn-secondary btn-sm" data-saved-export="${escapeHtml(theme.id)}" data-saved-action aria-label="Export theme ${escapeHtml(theme.name)}">Export</button>
          <button type="button" class="btn-secondary btn-sm" data-saved-rename="${escapeHtml(theme.id)}" data-saved-action aria-label="Rename theme ${escapeHtml(theme.name)}">Rename</button>
          <button type="button" class="btn-secondary btn-sm" data-saved-delete="${escapeHtml(theme.id)}" data-saved-action aria-label="Delete theme ${escapeHtml(theme.name)}">Delete</button>
        </div>
      </div>`;
    }).join('');
    savedEl.innerHTML = `
      <h4 class="sp-section-subtitle">Saved themes</h4>
      <p class="settings-hint">Applying a saved theme restores colours, radii, mode, accent and the tab bar look.</p>
      ${store.themes.length ? rows : '<p class="settings-hint" data-saved-empty>No saved themes yet — design one above and save it here.</p>'}
      <div class="studio-row">
        <input type="text" data-saved-name placeholder="Name for the current theme" aria-label="Name for the current theme"
          spellcheck="false" autocomplete="off" class="provider-key-input studio-name-input">
        <button type="button" class="btn-secondary btn-sm" data-saved-create>Save current theme</button>
      </div>
      <p class="settings-hint" data-saved-error role="status" hidden></p>`;
    syncRovingTabStops(savedEl, '[data-saved-action]');
    const savedErrorEl = savedEl.querySelector('[data-saved-error]');
    const showSavedError = (message) => {
      savedErrorEl.hidden = !message;
      savedErrorEl.textContent = message || '';
    };

    savedEl.querySelector('[data-saved-create]').addEventListener('click', () => {
      const nameInput = savedEl.querySelector('[data-saved-name]');
      const name = nameInput.value.trim();
      if (!name) {
        showSavedError('Give the theme a name first.');
        markInvalid(nameInput);
        return;
      }
      const next = { version: SAVED_THEMES_VERSION, themes: [...store.themes, {
        id: newSavedThemeId(), name, theme: getSetting('theme') || 'dark',
        // D-FIN-3-4: capture the accent preset; the custom accent (if
        // any) already rides along in tokens['--accent'].
        accent: getSetting('accentColor') || 'amber', tokens: readStoredMap(),
        // P39-UI32-CUSTOM: capture the tab-bar look too (P38-TABBAR
        // leftover), so a saved theme restores the whole top of the app.
        tabBar: { style: getSetting('tabBarStyle') || 'transparent',
          opacity: Number.isFinite(Number(getSetting('tabBarOpacity')))
            ? Math.min(1, Math.max(0, Number(getSetting('tabBarOpacity')))) : 1 },
      }] };
      const err = writeThemes(next);
      if (!err) {
        renamingId = null;
        showSavedError('');
        showToast({ type: 'success', title: `Theme "${name}" saved` });
        render();
      } else {
        showSavedError(err);
        markInvalid(nameInput);
      }
    });
    savedEl.querySelector('[data-saved-name]').addEventListener('keydown', (event) => {
      if (event.key === 'Enter') savedEl.querySelector('[data-saved-create]').click();
    });

    savedEl.querySelectorAll('[data-saved-apply]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const theme = readStoredThemes().themes.find((t) => t.id === btn.dataset.savedApply);
        if (!theme) return;
        setSetting('theme', theme.theme);
        // D-FIN-3-4: restore the captured preset — but only when the
        // theme captured one. A FIN-2 theme (no accent field) leaves
        // the current preset untouched, never resets it.
        if (theme.accent !== undefined) setSetting('accentColor', theme.accent);
        // P39-UI32-CUSTOM: same presence rule for the tab-bar look.
        if (theme.tabBar !== undefined) {
          setSetting('tabBarStyle', theme.tabBar.style);
          setSetting('tabBarOpacity', theme.tabBar.opacity);
        }
        setSetting('customThemeTokens', JSON.stringify(theme.tokens));
        showToast({ type: 'success', title: `Theme "${theme.name}" applied` });
        render();
      });
    });
    savedEl.querySelectorAll('[data-saved-duplicate]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const storeNow = readStoredThemes();
        const theme = storeNow.themes.find((t) => t.id === btn.dataset.savedDuplicate);
        if (!theme) return;
        // Duplicate generates its own non-colliding name (D-FIN-2-2 is
        // about refusing a *chosen* duplicate name, not about blocking
        // duplication itself); the new name is shown in the list.
        const taken = new Set(storeNow.themes.map((t) => t.name.toLowerCase()));
        let name = `${theme.name} copy`;
        let n = 2;
        while (taken.has(name.toLowerCase())) name = `${theme.name} copy (${n++})`;
        const next = { version: SAVED_THEMES_VERSION, themes: [...storeNow.themes, {
          id: newSavedThemeId(), name, theme: theme.theme, tokens: { ...theme.tokens },
          // D-FIN-3-4: a duplicate carries the accent preset too.
          ...(theme.accent !== undefined ? { accent: theme.accent } : {}),
          ...(theme.tabBar !== undefined ? { tabBar: { ...theme.tabBar } } : {}),
        }] };
        const err = writeThemes(next);
        if (!err) {
          showToast({ type: 'success', title: `Theme duplicated as "${name}"` });
          render();
        } else {
          showSavedError(err);
        }
      });
    });
    savedEl.querySelectorAll('[data-saved-export]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const theme = readStoredThemes().themes.find((t) => t.id === btn.dataset.savedExport);
        if (!theme) return;
        downloadText(JSON.stringify(themeExportObject(theme), null, 2),
          `sangam-theme-${slugify(theme.name)}.json`, 'application/json');
        showToast({ type: 'success', title: `Theme "${theme.name}" downloaded` });
      });
    });
    savedEl.querySelectorAll('[data-saved-rename]').forEach((btn) => {
      btn.addEventListener('click', () => {
        renamingId = btn.dataset.savedRename;
        render();
        const input = savedEl.querySelector(`[data-rename-input="${renamingId}"]`);
        if (input) { input.focus(); input.select(); }
      });
    });
    savedEl.querySelectorAll('[data-rename-save]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const id = btn.dataset.renameSave;
        const renameInput = savedEl.querySelector(`[data-rename-input="${id}"]`);
        const name = renameInput.value.trim();
        if (!name) {
          showSavedError('Give the theme a name first.');
          markInvalid(renameInput);
          return;
        }
        const storeNow = readStoredThemes();
        const next = { version: SAVED_THEMES_VERSION, themes: storeNow.themes.map((t) => (
          t.id === id ? { ...t, name } : t)) };
        const err = writeThemes(next);
        if (!err) {
          renamingId = null;
          render();
          savedEl.querySelector(`[data-saved-rename="${id}"]`)?.focus();
        } else {
          showSavedError(err);
          markInvalid(renameInput);
        }
      });
    });
    savedEl.querySelectorAll('[data-rename-input]').forEach((renameInput) => {
      renameInput.addEventListener('keydown', (event) => {
        if (event.key === 'Enter') {
          savedEl.querySelector(`[data-rename-save="${renameInput.dataset.renameInput}"]`)?.click();
        } else if (event.key === 'Escape') {
          const id = renameInput.dataset.renameInput;
          renamingId = null;
          render();
          savedEl.querySelector(`[data-saved-rename="${id}"]`)?.focus();
        }
      });
    });
    savedEl.querySelectorAll('[data-rename-cancel]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const id = btn.dataset.renameCancel;
        renamingId = null;
        render();
        savedEl.querySelector(`[data-saved-rename="${id}"]`)?.focus();
      });
    });
    savedEl.querySelectorAll('[data-saved-delete]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const storeNow = readStoredThemes();
        const theme = storeNow.themes.find((t) => t.id === btn.dataset.savedDelete);
        if (!theme) return;
        const ok = await showConfirmDialog({
          title: `Delete theme "${theme.name}"?`,
          message: `"${theme.name}" will be permanently removed.`,
          confirmLabel: 'Delete',
        });
        if (!ok) return;
        const next = { version: SAVED_THEMES_VERSION,
          themes: storeNow.themes.filter((t) => t.id !== theme.id) };
        const err = writeThemes(next);
        if (!err) {
          showToast({ type: 'success', title: `Theme "${theme.name}" deleted` });
          render();
        } else {
          showSavedError(err);
        }
      });
    });
  }

  function importThemeText(text) {
    if (text.length > MAX_THEME_IMPORT_BYTES) {
      showImportStatus('Choose a theme file under 256 KB.', true);
      return;
    }
    const parsed = parseThemeImport(text);
    if (!parsed.ok) {
      showImportStatus(parsed.error, true);
      return;
    }
    const store = readStoredThemes();
    const next = { version: SAVED_THEMES_VERSION, themes: [...store.themes, parsed.theme] };
    const checked = validateSavedThemes(next);
    if (!checked.ok) {
      showImportStatus(checked.error, true);
      return;
    }
    const err = writeThemes(next);
    if (!err) {
      showImportStatus(`Imported theme "${parsed.theme.name}".`, false);
      showToast({ type: 'success', title: `Theme "${parsed.theme.name}" imported` });
      render();
    } else {
      showImportStatus(err, true);
    }
  }

  function renderTokens() {
    const stored = readStoredMap();
    body.innerHTML = THEME_TOKEN_GROUPS.map((group) => {
      // FIN-3 (D-FIN-3-2): the --accent row lives in the Accent section
      // above — it is the single accent control. The group's token set
      // is unchanged (group reset still clears --accent); only this
      // row's rendering moved.
      const tokens = THEME_TOKENS.filter((t) => t.group === group.id && t.name !== '--accent');
      const rows = tokens.map((token) => {
        const isCustom = Object.prototype.hasOwnProperty.call(stored, token.name);
        const current = effectiveValue(token.name);
        const control = token.kind === 'color'
          ? `<input type="color" data-token-picker="${escapeHtml(token.name)}"
               value="${escapeHtml(colorToPickerHex(isCustom ? stored[token.name] : current) || '#000000')}"
               aria-label="Pick ${escapeHtml(token.label)}" class="studio-picker">
             <input type="text" data-token-input="${escapeHtml(token.name)}" value="${escapeHtml(isCustom ? stored[token.name] : '')}"
               placeholder="${escapeHtml(current || token.name)}" aria-label="Override ${escapeHtml(token.label)}"
               spellcheck="false" autocomplete="off" class="theme-token-input">`
          : (() => {
            // Lengths: the number field is the precise path (px, 0–999)
            // and the slider is the quick path (0–64px); a stored rem
            // value shows as its px equivalent and writes back as px.
            const px = (() => {
              const raw = isCustom ? stored[token.name] : current;
              const m = /^(\d+(?:\.\d+)?)(px|rem)$/.exec(String(raw || '').trim());
              if (!m) return '';
              return String(m[2] === 'rem' ? Math.round(Number(m[1]) * 16) : Number(m[1]));
            })();
            return `<input type="range" min="0" max="64" step="1" data-token-range="${escapeHtml(token.name)}"
                 value="${escapeHtml(px === '' ? '0' : String(Math.min(64, Number(px))))}"
                 aria-label="Adjust ${escapeHtml(token.label)}" class="studio-range">
               <input type="number" min="0" max="999" step="1" data-token-input="${escapeHtml(token.name)}"
                 value="${escapeHtml(px)}" placeholder="${escapeHtml(current || token.name)}"
                 aria-label="Override ${escapeHtml(token.label)} in pixels" class="theme-token-input studio-number">`;
          })();
        return `<div class="sp-setting-row">
          <div class="sp-setting-info">
            <div class="sp-setting-label">${escapeHtml(token.label)}${isCustom ? ' <span class="settings-hint">(custom)</span>' : ''}</div>
            <div class="sp-setting-desc">${escapeHtml(token.description)} Current: <code data-token-current="${escapeHtml(token.name)}">${escapeHtml(current || '—')}</code></div>
          </div>
          <div class="sp-setting-right studio-control">
            ${control}
            <button type="button" class="btn-secondary btn-sm" data-token-reset="${escapeHtml(token.name)}"
                    aria-label="Reset ${escapeHtml(token.label)}" title="Reset ${escapeHtml(token.label)} to theme default" ${isCustom ? '' : 'disabled'}>Reset</button>
          </div>
        </div>`;
      }).join('');
      return `<section class="studio-group" data-token-group="${escapeHtml(group.id)}">
        <div class="studio-group-head">
          <h4 class="sp-section-subtitle">${escapeHtml(group.label)}</h4>
          <button type="button" class="btn-secondary btn-sm" data-group-reset="${escapeHtml(group.id)}">Reset ${escapeHtml(group.label)} to preset</button>
        </div>
        ${group.id === 'accent' ? '<p class="settings-hint">The accent colour itself is picked in the Accent section above; its softer variant and text colour are set here.</p>' : ''}
        ${rows}
      </section>`;
    }).join('');

    body.querySelectorAll('[data-token-picker]').forEach((picker) => {
      picker.addEventListener('input', () => {
        const name = picker.dataset.tokenPicker;
        const hex = picker.value.toUpperCase();
        const sibling = body.querySelector(`[data-token-input="${CSS.escape(name)}"]`);
        if (sibling) sibling.value = hex;
        const next = readStoredMap();
        next[name] = hex;
        // Live write without a re-render (see suppressRenderOnce): the
        // picker must keep working while it is dragged.
        const checked = validateThemeTokens(next);
        if (!checked.ok) { showError(checked.error); return; }
        showError('');
        suppressRenderOnce = true;
        setSetting('customThemeTokens', JSON.stringify(checked.map));
        updateWarnings();
      });
    });
    body.querySelectorAll('[data-token-input]').forEach((input) => {
      input.addEventListener('change', () => {
        const name = input.dataset.tokenInput;
        const token = THEME_TOKENS.find((t) => t.name === name);
        const raw = input.value.trim();
        const next = readStoredMap();
        if (!raw) {
          delete next[name];
        } else if (token && token.kind === 'length') {
          // Number field: plain px. Anything else is refused with the
          // token's own validation message (rem values belong in the
          // JSON escape hatch, not this field).
          if (!/^\d+(?:\.\d+)?$/.test(raw) || !isValidTokenValue(name, `${raw}px`)) {
            showError(`That is not a size Sangam understands: ${JSON.stringify(input.value)}. Type a number of pixels, like 12.`);
            markInvalid(input);
            return;
          }
          next[name] = `${raw}px`;
        } else if (!isValidTokenValue(name, raw)) {
          showError(`That is not a colour Sangam understands: ${JSON.stringify(input.value)}. Try a hex value like #B45309.`);
          markInvalid(input);
          return;
        } else {
          next[name] = raw;
        }
        writeTokens(next);
      });
    });
    body.querySelectorAll('[data-token-range]').forEach((range) => {
      range.addEventListener('input', () => {
        const name = range.dataset.tokenRange;
        const number = body.querySelector(`[data-token-input="${CSS.escape(name)}"]`);
        if (number) number.value = range.value;
        const next = readStoredMap();
        next[name] = `${range.value}px`;
        const checked = validateThemeTokens(next);
        if (!checked.ok) { showError(checked.error); return; }
        showError('');
        suppressRenderOnce = true;
        setSetting('customThemeTokens', JSON.stringify(checked.map));
      });
    });
    body.querySelectorAll('[data-token-reset]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const next = readStoredMap();
        delete next[btn.dataset.tokenReset];
        writeTokens(next);
      });
    });
    body.querySelectorAll('[data-group-reset]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const groupId = btn.dataset.groupReset;
        const names = new Set(THEME_TOKENS.filter((t) => t.group === groupId).map((t) => t.name));
        const next = readStoredMap();
        for (const name of names) delete next[name];
        if (writeTokens(next)) {
          showToast({ type: 'success', title: `${GROUP_LABELS.get(groupId)} reset to preset` });
        }
      });
    });
  }


  function presetIsCurrent(preset) {
    const stored = readStoredMap();
    const keys = Object.keys(preset.tokens);
    return (getSetting('theme') || 'dark') === preset.theme
      && Object.keys(stored).length === keys.length
      && keys.every((k) => stored[k] === preset.tokens[k]);
  }

  function renderPresetGallery() {
    const host = wrap.querySelector('[data-preset-gallery]');
    host.innerHTML = `
      <div class="sg-preset-grid" role="group" aria-label="Theme presets">
        ${THEME_PRESETS.map((preset) => `
          <button type="button" class="sg-preset-card" data-theme-preset="${preset.id}"
            aria-pressed="${presetIsCurrent(preset)}">
            <span class="sg-preset-preview" aria-hidden="true" style="background:${preset.swatches[0]}">
              <span class="sg-preset-preview-panel" style="background:${preset.swatches[1]}">
                <span class="sg-preset-preview-line" style="background:${preset.swatches[3]}"></span>
                <span class="sg-preset-preview-line sg-preset-preview-line-short" style="background:${preset.swatches[3]}"></span>
                <span class="sg-preset-preview-btn" style="background:${preset.swatches[2]};color:${preset.swatches[0]}">Button</span>
              </span>
            </span>
            <span class="sg-preset-label">${escapeHtml(preset.label)}</span>
            <span class="sg-preset-desc">${escapeHtml(preset.description || '')}</span>
            ${presetIsCurrent(preset) ? '<span class="kn-chip">Current</span>' : ''}
          </button>`).join('')}
      </div>
      <p class="settings-hint">Applying a preset replaces custom token overrides — save your theme first to keep it.</p>`;
    host.querySelectorAll('[data-theme-preset]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const preset = THEME_PRESETS.find((x) => x.id === btn.dataset.themePreset);
        if (!preset) return;
        setSetting('theme', preset.theme);
        setSetting('accentColor', preset.accent);
        writeTokens({ ...preset.tokens });
        showToast({ type: 'success', title: `Theme: ${preset.label}` });
        render();
      });
    });
    const mix = wrap.querySelector('[data-quick-mix]');
    const density = getSetting('density') || 'comfortable';
    const storedTokens = readStoredMap();
    const currentCorners = QUICK_CORNERS.find((c) =>
      ['--radius-md', '--radius-lg', '--radius-xl']
        .every((name) => (storedTokens[name] || '') === (c.tokens[name] || '')))?.id;
    mix.innerHTML = `
      <div class="sg-quick-mix">
        <span class="sg-quick-mix-label">Quick mix</span>
        <span class="sg-segmented" role="group" aria-label="Density">
          ${['compact', 'comfortable', 'roomy'].map((d) => `
            <button type="button" class="sg-segment" data-quick-density="${d}"
              aria-pressed="${density === d}">${d[0].toUpperCase() + d.slice(1)}</button>`).join('')}
        </span>
        <span class="sg-segmented" role="group" aria-label="Corners">
          ${QUICK_CORNERS.map((c) => `
            <button type="button" class="sg-segment" data-quick-corners="${c.id}"
              aria-pressed="${currentCorners === c.id}">${c.label}</button>`).join('')}
        </span>
      </div>`;
    mix.querySelectorAll('[data-quick-density]').forEach((btn) => {
      btn.addEventListener('click', () => { setSetting('density', btn.dataset.quickDensity); render(); });
    });
    mix.querySelectorAll('[data-quick-corners]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const corner = QUICK_CORNERS.find((c) => c.id === btn.dataset.quickCorners);
        const next = readStoredMap();
        for (const name of ['--radius-md', '--radius-lg', '--radius-xl']) delete next[name];
        Object.assign(next, corner.tokens);
        writeTokens(next);
        render();
      });
    });
  }

  function render() {
    renderPresetGallery();
    renderSavedThemes();
    renderTokens();
    renderAccent();
    renderTabBar();
    updateWarnings();
  }

  wrap.querySelector('[data-export-current-download]').addEventListener('click', () => {
    const exported = themeExportObject({
      name: 'My theme', theme: getSetting('theme') || 'dark', tokens: readStoredMap(),
      accent: getSetting('accentColor') || 'amber',
    });
    downloadText(JSON.stringify(exported, null, 2), 'sangam-theme-my-theme.json', 'application/json');
    showToast({ type: 'success', title: 'Current theme downloaded' });
  });
  wrap.querySelector('[data-export-current-copy]').addEventListener('click', async () => {
    const exported = themeExportObject({
      name: 'My theme', theme: getSetting('theme') || 'dark', tokens: readStoredMap(),
      accent: getSetting('accentColor') || 'amber',
    });
    try {
      await navigator.clipboard.writeText(JSON.stringify(exported, null, 2));
      showToast({ type: 'success', title: 'Current theme copied' });
    } catch {
      showImportStatus('Could not copy — your browser blocked clipboard access.', true);
    }
  });
  wrap.querySelector('[data-export-dtcg]').addEventListener('click', () => {
    // P8-DESIGN-1: DTCG-format design tokens ($value/$type, grouped)
    // from the effective values, for use in other design tools.
    const groups = {};
    for (const token of THEME_TOKENS) {
      const value = effectiveValue(token.name);
      if (!value) continue;
      const group = groups[token.group] || (groups[token.group] = {});
      group[token.name.replace(/^--/, '')] = {
        $value: value,
        $type: token.kind === 'color' ? 'color' : 'dimension',
        $description: token.description || token.label,
      };
    }
    downloadText(JSON.stringify({ sangam: groups }, null, 2),
      'sangam-design-tokens.json', 'application/json');
    showToast({ type: 'success', title: 'Design tokens downloaded' });
  });
  const importFile = wrap.querySelector('[data-import-file]');
  wrap.querySelector('[data-import-file-btn]').addEventListener('click', () => importFile.click());
  importFile.addEventListener('change', async () => {
    const file = importFile.files?.[0];
    importFile.value = '';
    if (!file) return;
    try {
      if (file.size > MAX_THEME_IMPORT_BYTES) throw new Error('Choose a theme file under 256 KB.');
      importThemeText(await file.text());
    } catch (error) {
      showImportStatus(error.message, true);
    }
  });
  wrap.querySelector('[data-import-paste-btn]').addEventListener('click', () => {
    const pasteInput = wrap.querySelector('[data-import-paste]');
    if (!pasteInput.value.trim()) {
      showImportStatus('Paste a theme first, then import it.', true);
      markInvalid(pasteInput);
      return;
    }
    importThemeText(pasteInput.value);
  });

  wrap.querySelector('[data-tokens-reset-all]').addEventListener('click', async () => {
    const ok = await showConfirmDialog({
      title: 'Reset all theme tokens?',
      message: 'All token overrides will be removed and the theme returns to its preset defaults.',
      confirmLabel: 'Reset tokens',
      danger: false,
    });
    if (!ok) return;
    setSetting('customThemeTokens', '{}');
    showError('');
    showToast({ type: 'success', title: 'Theme tokens reset to preset' });
    render();
  });
  wrap.querySelector('[data-appearance-reset-all]').addEventListener('click', async () => {
    const ok = await showConfirmDialog({
      title: 'Reset everything to defaults?',
      message: 'Resets the theme mode, density, accent colour, tab bar look, font family, font size, code theme, reduce motion and all theme token overrides to their defaults. Your saved themes are kept.',
      confirmLabel: 'Reset everything',
      danger: false,
    });
    if (!ok) return;
    for (const key of ['theme', 'density', 'accentColor', 'tabBarStyle', 'tabBarOpacity', 'fontFamily', 'fontSize', 'codeTheme', 'reduceMotion', 'customThemeTokens']) {
      setSetting(key, getDefault(key));
    }
    showError('');
    showToast({ type: 'success', title: 'Appearance reset to defaults' });
    render();
  });

  document.addEventListener('sangam:settings-changed', (e) => {
    if (!wrap.isConnected) return;
    if (suppressRenderOnce) {
      suppressRenderOnce = false;
      return;
    }
    const key = e.detail?.key;
    if (['customThemeTokens', 'savedThemes', 'theme', 'accentColor', 'density', 'tabBarStyle', 'tabBarOpacity', '*'].includes(key)) render();
  });

  render();
}
