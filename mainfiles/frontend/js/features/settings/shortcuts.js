/**
 * Shortcuts settings section (SG-0175, D-EXT-5).
 *
 * Settings > General > Shortcuts. Each rebindable action shows its
 * effective binding; clicking a binding starts capture mode ("Press
 * keys…") and the next key press becomes the new binding. Invalid
 * bindings (reserved, duplicate, unknown key) are refused with a
 * message and the previous binding stays. Reset per action and reset-all
 * restore the defaults. Persistence is the `customShortcuts` setting
 * (JSON string) via the settings store; the server validates the same
 * rules and 422s an invalid map.
 */
import { getSetting, setSetting } from '../../shared/settings_store.js';
import {
  SHORTCUT_ACTIONS,
  bindingDisplayParts,
  getEffectiveShortcuts,
  parseStoredShortcuts,
  validateShortcutsMap,
} from '../../shared/shortcuts.js';
import { escapeHtml } from '../../shared/utils.js';

console.log('[Module] settings/shortcuts.js loaded');

function readStoredMap() {
  const parsed = parseStoredShortcuts(getSetting('customShortcuts'));
  return parsed.ok ? parsed.map : {};
}

export function renderShortcutsSection(container) {
  const wrap = document.createElement('div');
  wrap.className = 'sp-custom-section';
  wrap.innerHTML = `
    <h3 class="sp-section-title"><i class="fa-solid fa-keyboard" aria-hidden="true"></i> Shortcuts</h3>
    <p class="settings-hint">Rebind the keyboard shortcuts. Click a binding, then press the new keys. Escape cancels. Single letters need a modifier (except /); browser-reserved combinations are refused.</p>
    <div class="sp-section-body" data-shortcuts-body></div>
    <p class="settings-hint" data-shortcuts-error role="status" hidden></p>
    <button type="button" class="btn-secondary btn-sm" data-shortcuts-reset-all>Reset all shortcuts</button>`;
  container.appendChild(wrap);
  const body = wrap.querySelector('[data-shortcuts-body]');
  const errorEl = wrap.querySelector('[data-shortcuts-error]');
  let capturing = null;

  function showError(message) {
    errorEl.hidden = !message;
    errorEl.textContent = message || '';
  }

  function render() {
    const effective = getEffectiveShortcuts(getSetting('customShortcuts'));
    const stored = readStoredMap();
    body.innerHTML = SHORTCUT_ACTIONS.map((action) => {
      const parts = bindingDisplayParts(effective[action.id]);
      const isCustom = Object.prototype.hasOwnProperty.call(stored, action.id);
      return `<div class="sp-setting-row">
        <div class="sp-setting-info">
          <div class="sp-setting-label">${escapeHtml(action.label)}${isCustom ? ' <span class="settings-hint">(custom)</span>' : ''}</div>
          <div class="sp-setting-desc">${escapeHtml(action.description)}</div>
        </div>
        <div class="sp-setting-right">
          <button type="button" class="btn-secondary btn-sm" data-shortcut-capture="${escapeHtml(action.id)}"
                  aria-label="Rebind ${escapeHtml(action.label)}">${parts.map((p) => `<kbd>${escapeHtml(p)}</kbd>`).join('')}</button>
          <button type="button" class="btn-secondary btn-sm" data-shortcut-reset="${escapeHtml(action.id)}"
                  aria-label="Reset ${escapeHtml(action.label)}" title="Reset ${escapeHtml(action.label)} to default" ${isCustom ? '' : 'disabled'}>Reset</button>
        </div>
      </div>`;
    }).join('');
    body.querySelectorAll('[data-shortcut-capture]').forEach((btn) => {
      btn.addEventListener('click', () => startCapture(btn));
    });
    body.querySelectorAll('[data-shortcut-reset]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const next = readStoredMap();
        delete next[btn.dataset.shortcutReset];
        saveMap(next);
      });
    });
  }

  function saveMap(next) {
    const checked = validateShortcutsMap(next);
    if (!checked.ok) {
      showError(checked.error);
      return false;
    }
    showError('');
    setSetting('customShortcuts', JSON.stringify(checked.map));
    render();
    return true;
  }

  function stopCapture() {
    if (!capturing) return;
    document.removeEventListener('keydown', onCaptureKey, true);
    capturing = null;
    render();
  }

  function onCaptureKey(e) {
    if (!capturing) return;
    e.preventDefault();
    e.stopPropagation();
    if (e.key === 'Escape') {
      stopCapture();
      return;
    }
    if (['Control', 'Alt', 'Shift', 'Meta'].includes(e.key)) return;
    const parts = [];
    if (e.ctrlKey || e.metaKey) parts.push('ctrl');
    if (e.altKey) parts.push('alt');
    if (e.shiftKey) parts.push('shift');
    parts.push(e.key.toLowerCase());
    const candidate = parts.join('+');
    const next = { ...readStoredMap(), [capturing]: candidate };
    document.removeEventListener('keydown', onCaptureKey, true);
    capturing = null;
    if (!saveMap(next)) render();
  }

  function startCapture(btn) {
    const actionId = btn.dataset.shortcutCapture;
    capturing = actionId;
    btn.innerHTML = '<kbd>Press keys…</kbd>';
    btn.focus();
    document.addEventListener('keydown', onCaptureKey, true);
  }

  wrap.querySelector('[data-shortcuts-reset-all]').addEventListener('click', () => {
    stopCapture();
    saveMap({});
  });

  document.addEventListener('sangam:settings-changed', (e) => {
    if (!wrap.isConnected) return;
    const key = e.detail?.key;
    if (key === 'customShortcuts' || key === '*') render();
  });

  render();
}
