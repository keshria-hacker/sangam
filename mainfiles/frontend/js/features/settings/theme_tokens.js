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
  LOOK_KEYS,
  MAX_THEME_IMPORT_BYTES,
  MAX_THEME_NAME_LENGTH,
  SAVED_THEMES_VERSION,
  checkThemeContrastPairs,
  colorToPickerHex,
  newSavedThemeId,
  parseStoredSavedThemes,
  parseThemeImport,
  themeExportObject,
  validateSavedThemes,
} from '../../shared/saved_themes.js';
import { copyTextToClipboard, escapeHtml, syncRovingTabStops } from '../../shared/utils.js';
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

const THEME_MODE_LABELS = { mono: 'Mono', dark: 'Ink (dark)', light: 'Paper (light)', system: 'System', contrast: 'High contrast', oled: 'OLED black' };
const ACCENT_PRESET_LABELS = { auto: 'Theme default', amber: 'Marigold', blue: 'Blue', teal: 'Teal', leaf: 'Leaf', plum: 'Plum', clay: 'Clay' };
const GROUP_LABELS = new Map(THEME_TOKEN_GROUPS.map((g) => [g.id, g.label]));
// P51B120-C: plain group names for beginners (catalogue ids unchanged).
const PLAIN_GROUP_LABELS = { surfaces: 'Backgrounds', semantic: 'Meaning colours',
  code: 'Code block', radius: 'Corners' };
const plainGroupLabel = (group) => PLAIN_GROUP_LABELS[group.id] || group.label;

// P51B120-C: validator errors name the field for developers; the
// person sees plain words and what to do next.
function plainThemeError(error) {
  const text = String(error || '');
  if (text.startsWith('Duplicate saved theme name')) {
    return 'A saved theme already uses that name. Pick another name.';
  }
  if (text.includes('name must be 1-')) {
    return 'Keep the name to 64 characters or fewer.';
  }
  if (text.includes('must be valid JSON')) {
    return 'Sangam could not read that theme. Paste the whole theme text and try again.';
  }
  if (text.startsWith('Unknown') || text.startsWith('Unsupported')
      || text.includes('kind must be')) {
    return 'That theme has a part Sangam does not understand, so nothing was imported.';
  }
  return text;
}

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
  { id: 'mono', description: 'Charcoal on warm white with soft grey panels.', label: 'Mono (default)', theme: 'mono', accent: 'auto',
    tokens: {}, swatches: ['#FAFAF8', '#FFFFFF', '#101010', '#191919'] },
  { id: 'paper-light', description: 'Warm paper with marigold accents and a lotus at dawn.', label: 'Paper', theme: 'light', accent: 'amber',
    tokens: {}, swatches: ['#F3EDE0', '#FCF9F1', '#8A4B12', '#262019'],
    look: { density: 'comfortable', cornerStyle: 'soft', fontFamily: 'default', fontSize: 14, lineHeight: 'comfortable', composerSize: 'compact', composerRadius: 'soft', chatBackground: 'scene-lotus-dawn', welcomeArt: 'chalk' } },
  { id: 'sangam-dark', description: 'Warm ink paper, for evenings.', label: 'Ink evening', theme: 'dark', accent: 'amber',
    tokens: {}, swatches: ['#1C1A17', '#2A2620', '#DFA66B', '#EFE7D8'],
    look: { density: 'comfortable', cornerStyle: 'soft', fontFamily: 'default', fontSize: 14, lineHeight: 'comfortable' } },
  { id: 'reading-room', description: 'Serif text, roomier lines, larger type — for long reading.', label: 'Reading room', theme: 'light', accent: 'leaf',
    tokens: { '--bg-base': '#F7EFE3', '--bg-surface': '#FDF8EF', '--bg-elevated': '#FFFFFF', '--bg-elevated-2': '#F1E4D0' },
    swatches: ['#F7EFE3', '#FFFFFF', '#2F5D3A', '#3A2A1A'],
    look: { density: 'roomy', cornerStyle: 'soft', fontFamily: 'serif', fontSize: 16, lineHeight: 'roomy', messageSpacing: 'roomy' } },
  { id: 'focus-compact', description: 'Tighter spacing, smaller text — more on screen, still calm.', label: 'Focus compact', theme: 'light', accent: 'blue',
    tokens: {}, swatches: ['#F3EDE0', '#FCF9F1', '#255C9E', '#262019'],
    look: { density: 'compact', cornerStyle: 'sharp', fontFamily: 'system', fontSize: 13, lineHeight: 'compact', composerDensity: 'compact', messageSpacing: 'compact' } },
  { id: 'oled-black', description: 'True black surfaces, easy on OLED screens.', label: 'OLED true black', theme: 'oled', accent: 'teal',
    tokens: {}, swatches: ['#000000', '#0A0A0A', '#72DEC8', '#EFE7D8'],
    look: { density: 'comfortable', cornerStyle: 'soft', fontFamily: 'default', fontSize: 14, lineHeight: 'comfortable' } },
  // 2026-12-22 owner order: more themes + pictures. Each ready look
  // pairs a chalk scene with matching colours.
  { id: 'monsoon-courtyard', description: 'Rain-washed stone, banana leaves, one diya — calm grey-green paper.', label: 'Monsoon courtyard', theme: 'light', accent: 'teal',
    tokens: { '--bg-base': '#ECEDE6', '--bg-surface': '#F7F8F2', '--bg-elevated': '#FFFFFF', '--bg-elevated-2': '#DEE3D8' },
    swatches: ['#ECEDE6', '#FFFFFF', '#1F6F5B', '#26302A'],
    look: { density: 'comfortable', cornerStyle: 'soft', fontFamily: 'default', fontSize: 14, lineHeight: 'comfortable', chatBackground: 'scene-monsoon-courtyard', backgroundScope: 'everywhere' } },
  { id: 'river-sunrise', description: 'First light on still water, lotus at the edges — soft peach paper.', label: 'River sunrise', theme: 'light', accent: 'clay',
    tokens: { '--bg-base': '#F6EBDD', '--bg-surface': '#FCF5EA', '--bg-elevated': '#FFFFFF', '--bg-elevated-2': '#EFE0CB' },
    swatches: ['#F6EBDD', '#FFFFFF', '#A6532B', '#33241A'],
    look: { density: 'comfortable', cornerStyle: 'soft', fontFamily: 'default', fontSize: 14, lineHeight: 'comfortable', chatBackground: 'scene-river-sunrise', backgroundScope: 'everywhere' } },
  { id: 'moon-temple', description: 'Crescent moon, temple pond, floating diyas — deep evening ink.', label: 'Moon temple', theme: 'dark', accent: 'amber',
    tokens: { '--bg-base': '#191D24', '--bg-surface': '#222834', '--bg-elevated': '#2A3242', '--bg-elevated-2': '#151922' },
    swatches: ['#191D24', '#2A3242', '#DFA66B', '#EFE7D8'],
    look: { density: 'comfortable', cornerStyle: 'soft', fontFamily: 'default', fontSize: 14, lineHeight: 'comfortable', chatBackground: 'scene-moon-temple', backgroundScope: 'everywhere' } },
  { id: 'rangoli-morning', description: 'White rangoli, marigold bowl, morning sun — warm festive paper.', label: 'Rangoli morning', theme: 'light', accent: 'amber',
    tokens: { '--bg-base': '#F5EAD8', '--bg-surface': '#FCF4E6', '--bg-elevated': '#FFFFFF', '--bg-elevated-2': '#EEDFC6' },
    swatches: ['#F5EAD8', '#FFFFFF', '#8A4B12', '#2E2115'],
    look: { density: 'comfortable', cornerStyle: 'soft', fontFamily: 'serif', fontSize: 15, lineHeight: 'comfortable', chatBackground: 'scene-rangoli-morning', backgroundScope: 'everywhere' } },
  { id: 'high-contrast', description: 'Strongest contrast for readability.', label: 'High contrast', theme: 'contrast', accent: 'blue',
    tokens: {}, swatches: ['#000000', '#161616', '#8BDCFF', '#FFFFFF'],
    look: { density: 'comfortable', cornerStyle: 'soft', fontFamily: 'system', fontSize: 15, lineHeight: 'roomy', reduceMotion: true } },
];

export function renderThemeTokensSection(container) {
  const wrap = document.createElement('div');
  wrap.className = 'sp-custom-section';
  wrap.innerHTML = `
    <h3 class="sp-section-title"><i class="fa-solid fa-palette" aria-hidden="true"></i> Design your Sangam</h3>
    <p class="settings-hint">Pick a ready look, or change each part yourself. Everything applies at once and is saved for you; background pictures are just below.</p>
    <!-- P51B86-C: ready looks first (they were ~2,800px down, below
         124 design controls), then preview/saved/accent, then the
         part-by-part groups. Same controls, same persistence. -->
    <div data-preset-gallery></div>
    <div class="studio-preview" data-studio-preview role="group" aria-label="Theme preview">
      <div class="studio-preview-user">Your message</div>
      <div class="studio-preview-reply">Sangam replies directly on the background — no white box, no black box.</div>
      <div class="studio-preview-composer"><span>Message Sangam…</span><span class="btn-primary studio-preview-btn" aria-hidden="true">Send</span></div>
      <pre class="studio-preview-code">code block</pre>
      <span class="studio-preview-badge">Badge</span>
    </div>
    <div data-saved-themes></div>
    <div class="studio-accent" data-accent-section>
      <h4 class="sp-section-subtitle">Accent</h4>
      <p class="settings-hint">Any colour, both themes. The softer shade and the text colour on it are worked out for you, so text stays readable.</p>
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
      <!-- G5: warning beside Accent too. -->
      <p class="settings-hint studio-warning" data-contrast-warnings role="status" hidden></p>
    </div>
    <div data-design-groups></div>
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
    ${disclosureHtml({ summary: 'accepted colour formats',
      bodyHtml: '<p class="settings-hint">Colours: #rgb, #rrggbb, rgb(), hsl(). Corner roundness: px or rem. Clearing a value brings back the ready look colour.</p>' })}
    <details class="sg-disclosure studio-import-export">
      <summary>Show details: import or export a look</summary>
      <p class="settings-hint">Bring a saved look in, or take yours out as a file. A look Sangam cannot read is refused and nothing changes.</p>
      <div class="studio-row">
        <button type="button" class="btn-secondary btn-sm" data-export-current-download>Download current theme</button>
        <button type="button" class="btn-secondary btn-sm" data-export-current-copy>Copy current theme</button>
        <button type="button" class="btn-secondary btn-sm" data-export-dtcg>Download colours for design tools</button>
        <button type="button" class="btn-secondary btn-sm" data-import-file-btn>Import from file…</button>
        <input type="file" accept=".json,application/json" data-import-file hidden>
      </div>
      <label class="studio-label" for="studio-import-paste">Or paste a theme you copied</label>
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
      <button type="button" class="btn-secondary btn-sm" data-appearance-reset-all>Reset design to Sangam default</button>
    </div>`;
  container.appendChild(wrap);
  const body = wrap.querySelector('[data-tokens-body]');
  const errorEl = wrap.querySelector('[data-tokens-error]');
  const savedEl = wrap.querySelector('[data-saved-themes]');
  const importStatusEl = wrap.querySelector('[data-import-status]');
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
  // P51B101-C: a design re-render rebuilds the saved-themes block;
  // typed words there must survive it (only a successful save
  // clears the name field, on purpose).
  let clearSavedNameOnce = false;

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
    // G5: both warning homes stay in sync.
    const warningEls = wrap.querySelectorAll('[data-contrast-warnings]');
    if (!failing.length) {
      for (const el of warningEls) { el.hidden = true; el.textContent = ''; }
      return;
    }
    const warningText = failing.map((p) => (
      p.pair === 'accent'
        ? `Contrast warning: text on the accent colour is ${p.ratio.toFixed(2)}:1, below the readable minimum of 4.5:1.`
        : p.pair === 'accent-text'
          ? `Contrast warning: links and selected words on the page background are ${p.ratio.toFixed(2)}:1, below the readable minimum of 4.5:1.`
          : p.pair === 'accent-mark'
            ? `Contrast warning: accent marks (selected outlines and progress) on the page background are ${p.ratio.toFixed(2)}:1, below the 3:1 minimum for marks — they may be hard to see.`
            : p.pair === 'focus-ring'
              ? `Contrast warning: the keyboard focus outline on the page background is ${p.ratio.toFixed(2)}:1, below the 3:1 minimum for outlines.`
            : `Contrast warning: ${{ text: 'main text on the page background', 'input-text': 'text in typing boxes', 'bubble-text': 'text in your messages', 'composer-text': 'text in the message box', 'danger-text': 'text on the delete button' }[p.pair] || 'main text'} is ${p.ratio.toFixed(2)}:1, below the readable minimum of 4.5:1.`
    )).join(' ');
    for (const el of warningEls) { el.hidden = false; el.textContent = warningText; }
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
    const preset = getSetting('accentColor') || getDefault('accentColor');
    const accent = effectiveValue('--accent');
    const soft = effectiveValue('--accent-soft');
    const onAccent = effectiveValue('--on-accent');
    accentPicker.value = colorToPickerHex(isCustom ? stored['--accent'] : accent) || '#000000';
    // P51B101-C: an invalid colour the user is still fixing (or a
    // field they are typing in) is their words — a re-render from
    // another control used to wipe it and orphan the error line.
    if (accentInput.getAttribute('aria-invalid') !== 'true'
        && document.activeElement !== accentInput) {
      accentInput.value = isCustom ? stored['--accent'] : '';
    }
    accentInput.placeholder = accent || '#2F6FB3';
    for (const btn of wrap.querySelectorAll('[data-accent-swatch]')) {
      btn.setAttribute('aria-pressed', (!isCustom && btn.dataset.accentSwatch === preset) ? 'true' : 'false');
    }
    // P51B101-C: one Tab stop for the swatch row, arrows move.
    syncRovingTabStops(wrap.querySelector('.studio-accent-swatches'),
      '[data-accent-swatch]',
      wrap.querySelector('[data-accent-swatch][aria-pressed="true"]'));
    accentStateEl.textContent = isCustom
      ? 'Custom accent'
      : `Preset: ${ACCENT_PRESET_LABELS[preset] || preset}`;
    // D-POL-2 (R-46): the derived values are chips, not one run-on line.
    const [pair] = checkThemeContrastPairs({ accent, onAccent });
    accentDerivedEl.innerHTML = pair
      ? `<span class="derived-chip">Soft <code>${escapeHtml(soft || '—')}</code></span><span class="derived-chip">Text on accent <code>${escapeHtml(onAccent || '—')}</code></span><span class="derived-chip">Contrast ${pair.ratio.toFixed(2)}:1${pair.passes ? ' (readable)' : ' — hard to read, below 4.5:1'}</span>`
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
    // H5/RK-D: the first custom colour applies through a lazy
    // module, after this synchronous read — re-check warnings and
    // the derived Soft/Text/Contrast readout once it has landed,
    // or both showed the previous colour's values.
    requestAnimationFrame(() => { updateWarnings(); renderAccent(); });
    setTimeout(() => { updateWarnings(); renderAccent(); }, 350);
    renderAccent();
    refreshCurrentMarks();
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
    if (writeTokens(next)) {
      // RK-D: same lazy-apply lag as the picker — refresh the
      // derived readout once the new colour is really on screen.
      requestAnimationFrame(() => { updateWarnings(); renderAccent(); });
      setTimeout(() => { updateWarnings(); renderAccent(); }, 350);
    }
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
    tabbarStrength.setAttribute('aria-valuetext', `${pct} percent`);
    tabbarStrength.disabled = style === 'transparent';
    tabbarStrengthValue.textContent = `${pct}%`;
    syncRovingTabStops(wrap.querySelector('[aria-label="Tab bar look"]'),
      '[data-tabbar-style]',
      wrap.querySelector('[data-tabbar-style][aria-pressed="true"]'));
  }
  wrap.querySelectorAll('[data-tabbar-style]').forEach((btn) => {
    btn.addEventListener('click', () => setSetting('tabBarStyle', btn.dataset.tabbarStyle));
  });
  tabbarStrength.addEventListener('input', () => {
    tabbarStrengthValue.textContent = `${tabbarStrength.value}%`;
    tabbarStrength.setAttribute('aria-valuetext', `${tabbarStrength.value} percent`);
    // Live drag without a re-render (see suppressRenderOnce).
    suppressRenderOnce = true;
    setSetting('tabBarOpacity', Number(tabbarStrength.value) / 100);
    refreshCurrentMarks();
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
      const plain = plainThemeError(checked.error);
      showError(plain);
      return plain;
    }
    showError('');
    setSetting('savedThemes', JSON.stringify(checked.store));
    return '';
  }

  // P51B95-C: a saved theme reads Current only while every part it
  // captured still matches (mode, tokens, and accent/tab-bar/look
  // when present — an old theme without a field says nothing about
  // it, same presence rule as apply). Own CSS on means the screen
  // is not the saved look, so it never reads Current then.
  function savedThemeIsCurrent(theme) {
    const stored = readStoredMap();
    const keys = Object.keys(theme.tokens);
    return (getSetting('theme') || getDefault('theme')) === theme.theme
      && !getSetting('customCssEnabled')
      // P51B95-C: applying never clears the user's banner or
      // message-box words and a saved theme never captures them,
      // so while either is set the screen is not this look.
      && !getSetting('announcementBanner')
      && !getSetting('composerPlaceholder')
      // P51B120-C: a saved look never captures your background
      // image link, so an image-background look can never claim
      // Current -- the link on screen may not be the saved one.
      && theme.look?.chatBackground !== 'image'
      && Object.keys(stored).length === keys.length
      && keys.every((k) => stored[k] === theme.tokens[k])
      && (theme.accent === undefined
        || (getSetting('accentColor') || getDefault('accentColor')) === theme.accent)
      && (theme.tabBar === undefined
        || ((getSetting('tabBarStyle') || 'transparent') === theme.tabBar.style
          && Number(getSetting('tabBarOpacity') ?? 1) === theme.tabBar.opacity))
      && (theme.look === undefined
        || Object.entries(theme.look).every(([k, v]) => getSetting(k) === v));
  }

  function renderSavedThemes() {
    // P51B101-C: capture typed words (and focus in them) before the
    // rebuild — changing any design control used to wipe a typed
    // theme name and revert a half-typed rename.
    const prevName = clearSavedNameOnce ? ''
      : (savedEl.querySelector('[data-saved-name]')?.value || '');
    clearSavedNameOnce = false;
    const prevRename = savedEl.querySelector('[data-rename-input]')?.value;
    const prevFocus = document.activeElement;
    const focusWasName = prevFocus?.hasAttribute?.('data-saved-name');
    const focusWasRename = prevFocus?.hasAttribute?.('data-rename-input');
    const store = readStoredThemes();
    const rows = store.themes.map((theme) => {
      const isRenaming = renamingId === theme.id;
      const nameCell = isRenaming
        ? `<input type="text" data-rename-input="${escapeHtml(theme.id)}" value="${escapeHtml(theme.name)}"
             aria-label="Rename theme ${escapeHtml(theme.name)}" class="provider-key-input studio-name-input">
           <button type="button" class="btn-secondary btn-sm" data-rename-save="${escapeHtml(theme.id)}" aria-label="Save name for theme ${escapeHtml(theme.name)}">Save name</button>
           <button type="button" class="btn-secondary btn-sm" data-rename-cancel="${escapeHtml(theme.id)}" aria-label="Cancel renaming theme ${escapeHtml(theme.name)}">Cancel</button>`
        : `<strong>${escapeHtml(theme.name)}</strong>
           ${savedThemeIsCurrent(theme) ? '<span class="kn-chip">Current</span>' : ''}
           <span class="settings-hint">${escapeHtml(THEME_MODE_LABELS[theme.theme] || theme.theme)} · ${tokenCount(theme.tokens)} own ${tokenCount(theme.tokens) === 1 ? 'colour' : 'colours'}</span>`;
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
      <p class="settings-hint">Applying restores the whole saved look. Your banner, message-box words, background image link and own CSS text stay yours; applying turns own styling off.</p>
      ${store.themes.length ? rows : '<p class="settings-hint" data-saved-empty>No saved themes yet — design one above and save it here.</p>'}
      <div class="studio-row">
        <input type="text" data-saved-name placeholder="Name for the current theme" aria-label="Name for the current theme"
          spellcheck="false" autocomplete="off" class="provider-key-input studio-name-input">
        <button type="button" class="btn-secondary btn-sm" data-saved-create>Save current theme</button>
      </div>
      <p class="settings-hint" data-saved-error role="status" hidden></p>`;
    syncRovingTabStops(savedEl, '[data-saved-action]');
    if (prevName) savedEl.querySelector('[data-saved-name]').value = prevName;
    if (prevRename !== undefined && renamingId) {
      const renameField = savedEl.querySelector('[data-rename-input]');
      if (renameField) renameField.value = prevRename;
    }
    if (focusWasName || focusWasRename) {
      const field = savedEl.querySelector(
        focusWasName ? '[data-saved-name]' : '[data-rename-input]');
      if (field) {
        field.focus();
        field.setSelectionRange?.(field.value.length, field.value.length);
      }
    }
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
      const newId = newSavedThemeId();
      const next = { version: SAVED_THEMES_VERSION, themes: [...store.themes, {
        id: newId, name, theme: getSetting('theme') || getDefault('theme'),
        // D-FIN-3-4: capture the accent preset; the custom accent (if
        // any) already rides along in tokens['--accent'].
        accent: getSetting('accentColor') || getDefault('accentColor'), tokens: readStoredMap(),
        // P39-UI32-CUSTOM: capture the tab-bar look too (P38-TABBAR
        // leftover), so a saved theme restores the whole top of the app.
        tabBar: { style: getSetting('tabBarStyle') || 'transparent',
          opacity: Number.isFinite(Number(getSetting('tabBarOpacity')))
            ? Math.min(1, Math.max(0, Number(getSetting('tabBarOpacity')))) : 1 },
        look: Object.fromEntries(LOOK_KEYS.map((k) => [k, getSetting(k)])),
      }] };
      const err = writeThemes(next);
      if (!err) {
        renamingId = null;
        clearSavedNameOnce = true;
        showSavedError('');
        showToast({ type: 'success', title: `Theme "${name}" saved` });
        render();
        // P51B4-D: the re-render rebuilt the name field/button and
        // dropped focus to <body>; land on the new theme's Apply.
        savedEl.querySelector(`[data-saved-apply="${newId}"]`)?.focus();
      } else {
        showSavedError(err);
        markInvalid(nameInput);
      }
    });
    savedEl.querySelector('[data-saved-name]').addEventListener('keydown', (event) => {
      if (event.key === 'Enter') savedEl.querySelector('[data-saved-create]').click();
    });

    savedEl.querySelectorAll('[data-saved-apply]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const theme = readStoredThemes().themes.find((t) => t.id === btn.dataset.savedApply);
        if (!theme) return;
        // P51B120-C: like a ready look, ask before replacing
        // colours set by hand -- applying used to drop them silently.
        const storedNow = readStoredMap();
        const replaces = Object.keys(storedNow).length
          && !(Object.keys(storedNow).length === Object.keys(theme.tokens).length
            && Object.entries(theme.tokens).every(([k, v]) => storedNow[k] === v));
        if (replaces) {
          const ok = await showConfirmDialog({
            title: `Use the "${theme.name}" theme?`,
            message: 'This replaces the colours you set yourself. Save your current theme first if you want to keep them.',
            confirmLabel: 'Use this theme', danger: false,
          });
          if (!ok) return;
        }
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
        if (theme.look !== undefined) {
          for (const [k, v] of Object.entries(theme.look)) setSetting(k, v);
        }
        // P51B5-D: a saved theme is the whole look, but it never
        // carries the user's own CSS (importing CSS would be a code
        // path). Applying turns that styling off; the text is kept.
        setSetting('customCssEnabled', false);
        setSetting('customThemeTokens', JSON.stringify(theme.tokens));
        showToast({ type: 'success', title: `Theme "${theme.name}" applied` });
        render();
        savedEl.querySelector(`[data-saved-apply="${theme.id}"]`)?.focus();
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
        // P51B3-D: a 64-character name + " copy" broke the name limit,
        // so duplicating a longest-allowed theme always failed. Trim
        // the base so the copy suffix always fits.
        const fit = (suffix) => `${theme.name.slice(0, MAX_THEME_NAME_LENGTH - suffix.length).trimEnd()}${suffix}`;
        let name = fit(' copy');
        let n = 2;
        while (taken.has(name.toLowerCase())) name = fit(` copy (${n++})`);
        const next = { version: SAVED_THEMES_VERSION, themes: [...storeNow.themes, {
          id: newSavedThemeId(), name, theme: theme.theme, tokens: { ...theme.tokens },
          // D-FIN-3-4: a duplicate carries the accent preset too.
          ...(theme.accent !== undefined ? { accent: theme.accent } : {}),
          ...(theme.tabBar !== undefined ? { tabBar: { ...theme.tabBar } } : {}),
          ...(theme.look !== undefined ? { look: { ...theme.look } } : {}),
        }] };
        const err = writeThemes(next);
        if (!err) {
          showToast({ type: 'success', title: `Theme duplicated as "${name}"` });
          render();
          savedEl.querySelector(`[data-saved-duplicate="${theme.id}"]`)?.focus();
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
          // P51B4-D: the deleted row held focus; land on the name
          // field instead of dropping the keyboard user to <body>.
          savedEl.querySelector('[data-saved-name]')?.focus();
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
      showImportStatus(plainThemeError(parsed.error), true);
      return;
    }
    const store = readStoredThemes();
    const next = { version: SAVED_THEMES_VERSION, themes: [...store.themes, parsed.theme] };
    const checked = validateSavedThemes(next);
    if (!checked.ok) {
      showImportStatus(plainThemeError(checked.error), true);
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
    // P51B101-C: same typed-words rule as the accent field — an
    // invalid token value being fixed survives a re-render.
    const invalidTyped = new Map(
      [...body.querySelectorAll('[data-token-input][aria-invalid="true"]')]
        .map((i) => [i.dataset.tokenInput, i.value]));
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
               placeholder="${escapeHtml(current || token.name)}" aria-label="Your own colour for ${escapeHtml(token.label)}"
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
                 aria-label="Adjust ${escapeHtml(token.label)}" aria-valuetext="${escapeHtml(px === '' ? '0' : String(Math.min(64, Number(px))))} pixels" class="studio-range">
               <input type="number" min="0" max="999" step="1" data-token-input="${escapeHtml(token.name)}"
                 value="${escapeHtml(px)}" placeholder="${escapeHtml(current || token.name)}"
                 aria-label="Your own size for ${escapeHtml(token.label)} in pixels" class="theme-token-input studio-number">`;
          })();
        return `<div class="sp-setting-row">
          <div class="sp-setting-info">
            <div class="sp-setting-label">${escapeHtml(token.label)}${isCustom ? ' <span class="settings-hint">(custom)</span>' : ''}</div>
            <div class="sp-setting-desc">${escapeHtml(token.description)} Current: <code data-token-current="${escapeHtml(token.name)}">${escapeHtml(current || '—')}</code></div>
          </div>
          <div class="sp-setting-right studio-control">
            ${control}
            <button type="button" class="btn-secondary btn-sm" data-token-reset="${escapeHtml(token.name)}"
                    aria-label="Reset ${escapeHtml(token.label)}" title="Reset ${escapeHtml(token.label)} to the ready look" ${isCustom ? '' : 'disabled'}>Reset</button>
          </div>
        </div>`;
      }).join('');
      // P51B6-C: a group reset with nothing to reset is a dead
      // control (per-token Reset already disables itself). The
      // accent group counts --accent too, though its row lives in
      // the Accent section above.
      const groupHasOverride = THEME_TOKENS.some((t) => t.group === group.id
        && Object.prototype.hasOwnProperty.call(stored, t.name));
      return `<section class="studio-group" data-token-group="${escapeHtml(group.id)}">
        <div class="studio-group-head">
          <h4 class="sp-section-subtitle">${escapeHtml(plainGroupLabel(group))}</h4>
          <button type="button" class="btn-secondary btn-sm" data-group-reset="${escapeHtml(group.id)}" ${groupHasOverride ? '' : 'disabled'}>Reset ${escapeHtml(plainGroupLabel(group))}</button>
        </div>
        ${group.id === 'accent' ? '<p class="settings-hint">The accent colour itself is picked in the Accent section above; its softer variant and text colour are set here.</p>' : ''}
        ${rows}
      </section>`;
    }).join('');

    for (const [name, value] of invalidTyped) {
      const field = body.querySelector(`[data-token-input="${CSS.escape(name)}"]`);
      if (field) { field.value = value; field.setAttribute('aria-invalid', 'true'); }
    }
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
        requestAnimationFrame(updateWarnings); setTimeout(updateWarnings, 350); // H5 lazy first apply
        refreshCurrentMarks();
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
        range.setAttribute('aria-valuetext', `${range.value} pixels`);
        const next = readStoredMap();
        next[name] = `${range.value}px`;
        const checked = validateThemeTokens(next);
        if (!checked.ok) { showError(checked.error); return; }
        showError('');
        suppressRenderOnce = true;
        setSetting('customThemeTokens', JSON.stringify(checked.map));
        refreshCurrentMarks();
      });
    });
    body.querySelectorAll('[data-token-reset]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const next = readStoredMap();
        delete next[btn.dataset.tokenReset];
        writeTokens(next);
        // P51B4-D: after a reset the Reset button disables itself, so
        // focusing it did nothing and focus fell to <body>. Land on
        // the token's own field, ready to type a new value.
        body.querySelector(`[data-token-input="${CSS.escape(btn.dataset.tokenReset)}"]`)?.focus();
      });
    });
    body.querySelectorAll('[data-group-reset]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const groupId = btn.dataset.groupReset;
        const names = new Set(THEME_TOKENS.filter((t) => t.group === groupId).map((t) => t.name));
        const next = readStoredMap();
        for (const name of names) delete next[name];
        if (writeTokens(next)) {
          showToast({ type: 'success', title: `${PLAIN_GROUP_LABELS[groupId] || GROUP_LABELS.get(groupId)} reset` });
          // P51B6-C: the reset button now disables itself, so
          // focusing it dropped focus to <body>; land on the
          // group's first field instead.
          body.querySelector(`[data-token-group="${groupId}"] [data-token-input]`)?.focus();
        }
      });
    });
  }


  // P51B3-D: a ready look is the whole look. Presets used to set only
  // a subset, so "Paper (default)" left background artwork, welcome,
  // message-box buttons and panel widths wherever they were — and
  // still read "Current". Every look key now starts from its Sangam
  // default and the preset overrides its own choices, except comfort:
  // reduceMotion/accessibilityMode are the user's to keep (a preset
  // may still ask for calmer motion, never switch comfort off).
  function presetLook(preset) {
    const look = {};
    for (const key of LOOK_KEYS) {
      if (key === 'accessibilityMode' || key === 'reduceMotion') continue;
      look[key] = getDefault(key);
    }
    return { ...look, ...(preset.look || {}) };
  }

  function presetIsCurrent(preset) {
    const stored = readStoredMap();
    const keys = Object.keys(preset.tokens);
    return (getSetting('theme') || getDefault('theme')) === preset.theme
      && (getSetting('accentColor') || getDefault('accentColor')) === preset.accent
      && (getSetting('tabBarStyle') || 'transparent') === 'transparent'
      && Number(getSetting('tabBarOpacity') ?? 1) === getDefault('tabBarOpacity')
      && !getSetting('customCssEnabled')
      // P51B95-C: a preset never clears the user's banner or
      // message-box words, so while either is set the screen is
      // not the preset and it must not read Current.
      && !getSetting('announcementBanner')
      && !getSetting('composerPlaceholder')
      && Object.keys(stored).length === keys.length
      && keys.every((k) => stored[k] === preset.tokens[k])
      && Object.entries(presetLook(preset)).every(([k, v]) => getSetting(k) === v);
  }

  // P51B101-C: live picker/slider writes suppress the full
  // re-render (it would rebuild the control under the pointer),
  // but that left "Current" chips, aria-pressed and the reset
  // buttons claiming the old look — Paper still read Current after
  // text size 14->17, and Reset colours stayed disabled after the
  // first custom colour. Refresh those marks in place instead.
  function refreshCurrentMarks() {
    const stored = readStoredMap();
    const resetAllBtn = wrap.querySelector('[data-tokens-reset-all]');
    if (resetAllBtn) resetAllBtn.disabled = !Object.keys(stored).length;
    for (const btn of wrap.querySelectorAll('[data-theme-preset]')) {
      const preset = THEME_PRESETS.find((x) => x.id === btn.dataset.themePreset);
      if (!preset) continue;
      const current = presetIsCurrent(preset);
      btn.setAttribute('aria-pressed', String(current));
      const chip = btn.querySelector('.kn-chip');
      if (current && !chip) {
        const el = document.createElement('span');
        el.className = 'kn-chip';
        el.textContent = 'Current';
        btn.appendChild(el);
      } else if (!current && chip) chip.remove();
    }
    const themes = readStoredThemes().themes;
    for (const row of savedEl.querySelectorAll('[data-saved-row]')) {
      const theme = themes.find((t) => t.id === row.dataset.savedRow);
      const strong = row.querySelector('strong');
      if (!theme || !strong) continue;
      const chip = row.querySelector('.kn-chip');
      if (savedThemeIsCurrent(theme) && !chip) {
        const el = document.createElement('span');
        el.className = 'kn-chip';
        el.textContent = 'Current';
        strong.after(el);
      } else if (!savedThemeIsCurrent(theme) && chip) chip.remove();
    }
    for (const btn of body.querySelectorAll('[data-token-reset]')) {
      btn.disabled = !Object.prototype.hasOwnProperty.call(
        stored, btn.dataset.tokenReset);
    }
    for (const btn of body.querySelectorAll('[data-group-reset]')) {
      btn.disabled = !THEME_TOKENS.some((t) => t.group === btn.dataset.groupReset
        && Object.prototype.hasOwnProperty.call(stored, t.name));
    }
  }

  function renderPresetGallery() {
    const host = wrap.querySelector('[data-preset-gallery]');
    host.innerHTML = `
      <h4 class="sp-section-subtitle">Ready looks</h4>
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
      <p class="settings-hint">A ready look sets the whole design together, keeps your motion and touch choices, your banner and message-box words, and turns your own CSS off (text kept).</p>`;
    // P51B101-C: ready looks are one Tab stop with arrows (the
    // card-wall rule), landing on the current look.
    syncRovingTabStops(host, '[data-theme-preset]',
      host.querySelector('[data-theme-preset][aria-pressed="true"]'));
    host.querySelectorAll('[data-theme-preset]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const preset = THEME_PRESETS.find((x) => x.id === btn.dataset.themePreset);
        if (!preset) return;
        const stored = readStoredMap();
        const replaces = Object.keys(stored).length
          && !(Object.keys(stored).length === Object.keys(preset.tokens).length
            && Object.entries(preset.tokens).every(([k, v]) => stored[k] === v));
        if (replaces) {
          const ok = await showConfirmDialog({
            title: `Use the ${preset.label} look?`,
            message: 'This replaces the colours you set yourself. Save your current theme first if you want to keep them.',
            confirmLabel: 'Use this look', danger: false,
          });
          if (!ok) return;
        }
        setSetting('theme', preset.theme);
        setSetting('accentColor', preset.accent);
        setSetting('tabBarStyle', getDefault('tabBarStyle'));
        setSetting('tabBarOpacity', getDefault('tabBarOpacity'));
        // P51B5-D: own CSS would keep overriding the ready look while
        // it read Current. Turn it off (text kept), like Reset design.
        setSetting('customCssEnabled', false);
        for (const [k, v] of Object.entries(presetLook(preset))) setSetting(k, v);
        writeTokens({ ...preset.tokens });
        showToast({ type: 'success', title: `Look: ${preset.label}` });
        render();
        wrap.querySelector(`[data-theme-preset="${preset.id}"]`)?.focus();
      });
    });

  }


  // FIX46-L: the plain grouped controls — every part of the interface
  // in one deliberate place, beginner words first.
  // P51B84-SETTINGS: these are now the ONLY editors for their keys
  // (the duplicate schema rows in Appearance/Chat/General are gone;
  // see FRIENDLY_EDITOR_ONLY_KEYS).
  const DESIGN_GROUPS = [
    ['Mode', [
      ['theme', 'Theme', [['mono', 'Mono'], ['light', 'Paper'], ['dark', 'Ink'], ['system', 'System'], ['contrast', 'High contrast'], ['oled', 'OLED']]],
      // PPT-C slide 15: colour-blind mode sits with Mode, where the
      // owner looked for it in Appearance — not at the page bottom.
      ['colourVision', 'Colour vision (colour-blind)', [['off', 'Off'],
        ['deuteranopia', 'Red-green · deuteranopia'],
        ['protanopia', 'Red-green · protanopia'],
        ['tritanopia', 'Blue-yellow · tritanopia']]],
    ]],
    ['Text', [
      ['fontFamily', 'Font', [['default', 'Sangam'], ['system', 'System'], ['serif', 'Serif']]],
      ['lineHeight', 'Line spacing', [['compact', 'Compact'], ['comfortable', 'Comfortable'], ['roomy', 'Roomy'], ['extra', 'Extra']]],
      ['letterSpacing', 'Letter spacing', [['normal', 'Normal'], ['wide', 'Wide'], ['wider', 'Wider']]],
      ['codeLinesWrap', 'Wrap long code lines', [[true, 'Wrap'], [false, 'Scroll']]],
      ['collapseCodeBlocks', 'Code blocks start', [[false, 'Open'], [true, 'Collapsed']]],
      ['codeTheme', 'Code colours', [['auto', 'Follow look'], ['github', 'Light'], ['github-dark', 'Dark']]],
    ]],
    ['Messages', [
      ['chatBubble', 'Your messages', [[false, 'Soft'], [true, 'Stronger bubble']]],
      ['showMessageAvatars', 'Pictures beside messages', [[false, 'Off'], [true, 'On']]],
      ['showMessageTimes', 'Message times', [[false, 'Off'], [true, 'On']]],
      ['chatHoverPreviews', 'Chat previews', [[true, 'On hover'], [false, 'Off']]],
      ['floatingQuickActions', 'Selection actions', [[true, 'Show'], [false, 'Hide']]],
      ['displayUsername', 'Your name on messages', [[false, '“You”'], [true, 'My name']]],
      ['quoteStyle', 'Quote into draft as', [['quote', 'Quote marks'], ['plain', 'Plain words']]],
      ['chatDirection', 'Message direction', [['auto', 'Automatic'], ['ltr', 'Left to right'], ['rtl', 'Right to left']]],
    ]],
    ['Space & corners', [
      ['density', 'Spacing', [['compact', 'Compact'], ['comfortable', 'Comfortable'], ['roomy', 'Roomy']]],
      ['cornerStyle', 'Corners', [['sharp', 'Sharp'], ['soft', 'Soft'], ['round', 'Round']]],
      ['messageSpacing', 'Between messages', [['compact', 'Compact'], ['comfortable', 'Comfortable'], ['roomy', 'Roomy']]],
      ['messageActionsVisibility', 'Message actions', [['latest', 'Latest only'], ['always', 'Always'], ['hover', 'On hover']]],
      ['messageActionLabels', 'Action labels', [['icons', 'Icon only'], ['words', 'Icon and word']]],
    ]],
    ['Message box', [
      ['composerSize', 'Size', [['compact', 'Compact'], ['comfortable', 'Comfortable'], ['roomy', 'Roomy']]],
      ['composerRadius', 'Corners', [['square', 'Squarer'], ['soft', 'Soft'], ['round', 'Round']]],
      ['composerTransparency', 'See-through', [['solid', 'Solid'], ['soft', 'Soft'], ['clear', 'Clearer']]],
      ['composerTint', 'Tint', [['none', 'None'], ['warm', 'Warm paper'], ['accent', 'Accent']]],
      ['composerDensity', 'Button spacing', [['compact', 'Compact'], ['comfortable', 'Comfortable'], ['roomy', 'Roomy']]],
      ['composerShowAttach', 'Attach button', [[true, 'Show'], [false, 'Hide']]],
      ['composerShowSources', 'Sources button', [[true, 'Show'], [false, 'Hide']]],
      ['composerShowMode', 'Mode button', [[true, 'Show'], [false, 'Hide']]],
      ['composerShowTools', 'Tools button', [[true, 'Show'], [false, 'Hide']]],
      ['composerShowTune', 'Tune button', [[true, 'Show'], [false, 'Hide']]],
      ['composerShowBackground', 'Background button', [[true, 'Show'], [false, 'Hide']]],
      ['composerShowTemporary', 'Temporary button', [[true, 'Show'], [false, 'Hide']]],
      ['composerShowActivity', 'Activity button', [[true, 'Show'], [false, 'Hide']]],
      ['composerShowTokenCounter', 'Size counter', [[true, 'Show'], [false, 'Hide']]],
      ['showInputSelections', 'Selected tools', [[true, 'Show'], [false, 'Hide']]],
    ]],
    ['Bars & panels', [
      ['sidebarBorder', 'Sidebar edge', [['hidden', 'Hidden'], ['soft', 'Soft'], ['clear', 'Clear']]],
      ['panelSide', 'Side panel', [['left', 'Left'], ['right', 'Right']]],
      ['artifactOpenMode', 'Files open', [['beside', 'Beside chat'], ['tab', 'Full tab']]],
      ['widescreenMode', 'Chat width', [['narrow', 'Narrow'], ['default', 'Default'], ['wide', 'Wide'], ['full', 'Full']]],
      // P51B84-SETTINGS: Top bar had two editors on this page (here
      // and the Tab bar block below, with strength + preview). The
      // Tab bar block below is the one place.
      ['sidebarHover', 'Sidebar controls', [[true, 'Hover or button'], [false, 'Button only']]],
      ['sidebarStartsOpen', 'Sidebar starts', [[true, 'Open'], [false, 'Closed']]],
      ['homeRecentChats', 'Recent chats on Home', [['3', '3'], ['5', '5'], ['8', '8']]],
      ['displayChatTitleInTab', 'Chat title in browser tab', [[true, 'Show'], [false, 'Hide']]],
    ]],
    ['Background', [
      ['backgroundScope', 'Background shows', [['everywhere', 'Everywhere'], ['chat', 'Only in chat']]],
    ]],
    ['Welcome', [
      ['welcomeArt', 'Artwork', [['chalk', 'Chalk'], ['oil', 'Oil'], ['motif', 'Diya motif']]],
      ['welcomeGreeting', 'Greeting', [[true, 'Show'], [false, 'Hide']]],
      ['welcomeShloka', 'Daily shloka', [[true, 'Show'], [false, 'Hide']]],
    ]],
    ['Motion & comfort', [
      ['reduceMotion', 'Reduce motion', [[true, 'Calm'], [false, 'Normal']]],
      ['accessibilityMode', 'Larger touch areas', [[true, 'On'], [false, 'Off']]],
      ['fadeStreamingText', 'Reply text fades in', [[true, 'Fade'], [false, 'Plain']]],
    ]],
  ];
  function renderDesignGroups() {
    const host = wrap.querySelector('[data-design-groups]');
    if (!host) return;
    const fontSize = Number(getSetting('fontSize')) || 14;
    const uiScale = Number(getSetting('uiScale')) || 1;
    const bgPct = Math.round((Number(getSetting('chatBackgroundOpacity')) || 0) * 100);
    host.innerHTML = `<div class="design-groups">${DESIGN_GROUPS.map(([label, controls]) => `
      <div class="design-group"><h4 class="design-group-label">${escapeHtml(label)}</h4>
      ${controls.map(([key, name, options]) => `
        <span class="design-control"><span class="design-control-name" id="design-${key}">${escapeHtml(name)}</span>
        <span class="sg-segmented" role="group" aria-labelledby="design-${key}">
          ${options.map(([v, l]) => `<button type="button" class="sg-segment" data-design-key="${key}" data-design-value="${escapeHtml(String(v))}" aria-pressed="${getSetting(key) === v}" aria-label="${escapeHtml(`${label} ${name}: ${l}`)}">${escapeHtml(l)}</button>`).join('')}
        </span></span>`).join('')}
      ${label === 'Messages' ? '<span class="design-control"><span class="design-control-name">Sangam replies</span><span class="settings-hint">On the background — no white box, no black box.</span></span>' : ''}
      ${label === 'Text' ? `<span class="design-control"><label class="design-control-name" for="design-font-size">Text size</label>
        <input type="range" id="design-font-size" data-design-font-size min="11" max="20" step="1" value="${fontSize}" class="studio-range" aria-label="Text size" aria-valuetext="${fontSize} pixels">
        <span class="settings-hint" data-design-font-size-value>${fontSize}px</span></span>
        <span class="design-control"><label class="design-control-name" for="design-ui-scale">Interface size</label>
        <input type="range" id="design-ui-scale" data-design-ui-scale min="0.9" max="1.5" step="0.05" value="${uiScale}" class="studio-range" aria-label="Interface size" aria-valuetext="${Math.round(uiScale * 100)} percent">
        <span class="settings-hint" data-design-ui-scale-value>${Math.round(uiScale * 100)}%</span></span>` : ''}
      ${label === 'Mode' ? `<span class="design-control" data-colour-vision-preview><span class="design-control-name">Status colours</span>
        <span class="settings-hint">${['success', 'warning', 'danger', 'info'].map((k) => `<span style="color:var(--${k});font-weight:650">● ${k[0].toUpperCase() + k.slice(1)}</span>`).join(' · ')}</span>
        <span class="settings-hint">Colour vision keeps these tellable apart without red versus green alone; icons and words stay too. Saved themes and Reset design never switch it off.</span></span>` : ''}
      ${label === 'Motion & comfort' ? `<span class="design-control" data-screen-reader-guide tabindex="-1"><span class="design-control-name">Screen reader</span>
        <span class="settings-hint">Sangam works with your device's screen reader — NVDA, JAWS, VoiceOver or TalkBack. There is no screen-reader switch to turn on in Sangam; buttons and messages carry names for it. Larger touch areas and Reduce motion are here, and text size, colour vision and high contrast are in this Design page too.</span></span>` : ''}
      ${label === 'Background' ? `<span class="design-control"><label class="design-control-name" for="design-bg-strength">Background strength</label>
        <input type="range" id="design-bg-strength" data-design-bg-strength min="0" max="100" step="5" value="${bgPct}" class="studio-range" aria-label="Background artwork strength" aria-valuetext="${bgPct} percent">
        <span class="settings-hint" data-design-bg-value>${bgPct}%</span></span>` : ''}
      </div>`).join('')}</div>`;
    // P51B101-C: 121 segment buttons were 121 Tab stops. Each
    // control group is now one stop (landing on the chosen value)
    // with Arrow/Home/End inside it, like the category nav.
    host.querySelectorAll('.sg-segmented').forEach((group) => {
      syncRovingTabStops(group, '.sg-segment',
        group.querySelector('[aria-pressed="true"]'));
    });
    host.querySelectorAll('[data-design-key]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const raw = btn.dataset.designValue;
        setSetting(btn.dataset.designKey, raw === 'true' ? true : raw === 'false' ? false : raw);
        render();
        // Re-rendering rebuilds the button; keep keyboard focus on it
        // instead of dropping the user back to the top of the page.
        host.querySelector(`[data-design-key="${btn.dataset.designKey}"][data-design-value="${raw}"]`)?.focus();
      });
    });
    const size = host.querySelector('[data-design-font-size]');
    size?.addEventListener('input', () => {
      host.querySelector('[data-design-font-size-value]').textContent = `${size.value}px`;
      size.setAttribute('aria-valuetext', `${size.value} pixels`);
      suppressRenderOnce = true;
      setSetting('fontSize', Number(size.value));
      refreshCurrentMarks();
    });
    const scale = host.querySelector('[data-design-ui-scale]');
    scale?.addEventListener('input', () => {
      host.querySelector('[data-design-ui-scale-value]').textContent = `${Math.round(Number(scale.value) * 100)}%`;
      scale.setAttribute('aria-valuetext', `${Math.round(Number(scale.value) * 100)} percent`);
      suppressRenderOnce = true;
      setSetting('uiScale', Number(scale.value));
      refreshCurrentMarks();
    });
    const bg = host.querySelector('[data-design-bg-strength]');
    bg?.addEventListener('input', () => {
      host.querySelector('[data-design-bg-value]').textContent = `${bg.value}%`;
      bg.setAttribute('aria-valuetext', `${bg.value} percent`);
      suppressRenderOnce = true;
      setSetting('chatBackgroundOpacity', Number(bg.value) / 100);
      refreshCurrentMarks();
    });
  }

  function render() {
    // P51B6-C: "Reset colours" with no overrides is a dead control.
    const resetAllBtn = wrap.querySelector('[data-tokens-reset-all]');
    if (resetAllBtn) resetAllBtn.disabled = !Object.keys(readStoredMap()).length;
    renderDesignGroups();
    renderPresetGallery();
    renderSavedThemes();
    renderTokens();
    renderAccent();
    renderTabBar();
    updateWarnings();
  }

  wrap.querySelector('[data-export-current-download]').addEventListener('click', () => {
    const exported = themeExportObject({
      name: 'My theme', theme: getSetting('theme') || getDefault('theme'), tokens: readStoredMap(),
      accent: getSetting('accentColor') || getDefault('accentColor'),
      tabBar: { style: getSetting('tabBarStyle') || 'transparent',
        opacity: Number.isFinite(Number(getSetting('tabBarOpacity')))
          ? Math.min(1, Math.max(0, Number(getSetting('tabBarOpacity')))) : 1 },
      look: Object.fromEntries(LOOK_KEYS.map((k) => [k, getSetting(k)])),
    });
    downloadText(JSON.stringify(exported, null, 2), 'sangam-theme-my-theme.json', 'application/json');
    showToast({ type: 'success', title: 'Current theme downloaded' });
  });
  wrap.querySelector('[data-export-current-copy]').addEventListener('click', async () => {
    const exported = themeExportObject({
      name: 'My theme', theme: getSetting('theme') || getDefault('theme'), tokens: readStoredMap(),
      accent: getSetting('accentColor') || getDefault('accentColor'),
      tabBar: { style: getSetting('tabBarStyle') || 'transparent',
        opacity: Number.isFinite(Number(getSetting('tabBarOpacity')))
          ? Math.min(1, Math.max(0, Number(getSetting('tabBarOpacity')))) : 1 },
      look: Object.fromEntries(LOOK_KEYS.map((k) => [k, getSetting(k)])),
    });
    try {
      await copyTextToClipboard(JSON.stringify(exported, null, 2));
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
    // P51B120-C: a refused import marks and focuses the pasted
    // words, so the person can fix them where they are.
    if (importStatusEl.dataset.error === 'true') markInvalid(pasteInput);
  });

  wrap.querySelector('[data-tokens-reset-all]').addEventListener('click', async () => {
    const ok = await showConfirmDialog({
      title: 'Reset your own colours?',
      message: 'Every colour you set yourself will be removed and the ready look colours come back. Your saved themes are kept.',
      confirmLabel: 'Reset colours',
      danger: false,
    });
    if (!ok) return;
    setSetting('customThemeTokens', '{}');
    showError('');
    showToast({ type: 'success', title: 'Your own colours reset' });
    render();
    // P51B95-C: this button now disables itself, so focus fell to
    // <body>; land on Reset design, the next control in the row.
    wrap.querySelector('[data-appearance-reset-all]')?.focus();
  });
  wrap.querySelector('[data-appearance-reset-all]').addEventListener('click', async () => {
    const ok = await showConfirmDialog({
      title: 'Reset design to the Sangam default?',
      message: 'Resets mode, accent and your own colours, text, spacing and corners, messages, tab bar, sidebar and panels, background artwork, welcome screen, message box, announcement banner, motion and comfort choices to the Sangam default. Your colour-vision choice, saved themes and chats are kept.',
      confirmLabel: 'Reset design',
      danger: false,
    });
    if (!ok) return;
    // P51B5-D: derive from LOOK_KEYS — the hand-kept copy missed
    // every look key added after it was written (fade, Home count,
    // previews...), so "Reset design" left them behind. Extras are
    // the non-look design keys reset also owns.
    for (const key of [...new Set([...LOOK_KEYS, 'theme', 'accentColor',
      'tabBarStyle', 'tabBarOpacity', 'chatBackgroundImage',
      'composerPlaceholder', 'hapticFeedback', 'customCssEnabled',
      // P51B11-C: the banner is the user's own words (like the
      // message-box words above) — reset clears it, a saved theme
      // never exports it.
      'announcementBanner', 'announcementBannerType',
      'customThemeTokens'])]) {
      setSetting(key, getDefault(key));
    }
    showError('');
    showToast({ type: 'success', title: 'Design reset to the Sangam default' });
    render();
  });

  document.addEventListener('sangam:settings-changed', (e) => {
    if (!wrap.isConnected) return;
    if (suppressRenderOnce) {
      suppressRenderOnce = false;
      return;
    }
    const key = e.detail?.key;
    // P51B4-D: derive the sync list from LOOK_KEYS instead of a
    // hand-kept copy — the copy missed chatBackground, fontSize,
    // panel/inspector/chat widths and background blur/opacity, so a
    // change made on another surface (generic row, chat background
    // bar) left the sliders and the preset "Current" claim stale.
    if (key === '*' || LOOK_KEYS.includes(key)
        || ['customThemeTokens', 'savedThemes', 'theme', 'accentColor',
          'tabBarStyle', 'tabBarOpacity', 'customCssEnabled',
          'announcementBanner', 'composerPlaceholder', 'colourVision',
          'chatBackgroundImage'].includes(key)) render();
  });

  render();
}
