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
  SHORTCUT_ACTIONS as SHORTCUT_ACTION_BINDINGS,
  bindingDisplayParts,
  getEffectiveShortcuts,
  parseStoredShortcuts,
  validateShortcutsMap,
} from '../../shared/shortcuts.js';
// FIX18-SPEED: label/description text is Settings-lazy, not first-load.
import { SHORTCUT_ACTION_TEXT } from '../../shared/shortcuts_catalogue.js';
import { escapeHtml } from '../../shared/utils.js';

const SHORTCUT_ACTIONS = SHORTCUT_ACTION_BINDINGS.map((action) => ({
  ...action,
  label: SHORTCUT_ACTION_TEXT[action.id]?.label ?? action.id,
  description: SHORTCUT_ACTION_TEXT[action.id]?.description ?? '',
}));
import { showConfirmDialog } from '../../shared/confirm.js';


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

  function render(restoreFocusId = null) {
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
                  aria-label="${escapeHtml(parts.join(' '))} — rebind ${escapeHtml(action.label)}" aria-pressed="${capturing === action.id}">${parts.map((p) => `<kbd>${escapeHtml(p)}</kbd>`).join('')}</button>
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
        saveMap(next, btn.dataset.shortcutReset);
      });
    });
    // P31-UI24: re-rendering the rows destroyed the focused button
    // and dropped keyboard focus to <body> after every save/reset.
    if (restoreFocusId) {
      const target = body.querySelector(`[data-shortcut-capture="${CSS.escape(restoreFocusId)}"]`);
      if (target && document.activeElement === document.body) target.focus();
    }
  }

  function saveMap(next, focusId = null) {
    const checked = validateShortcutsMap(next);
    if (!checked.ok) {
      showError(checked.error);
      return false;
    }
    showError('');
    setSetting('customShortcuts', JSON.stringify(checked.map));
    render(focusId);
    return true;
  }

  function stopCapture(restore = true) {
    if (!capturing) return;
    const actionId = capturing;
    document.removeEventListener('keydown', onCaptureKey, true);
    document.removeEventListener('pointerdown', onCapturePointer, true);
    capturing = null;
    showError('');
    render(restore ? actionId : null);
  }

  // P31-UI24: capture stayed armed after clicking elsewhere, so the
  // next keypress anywhere (e.g. typing in chat) became a binding.
  function onCapturePointer(e) {
    if (!capturing) return;
    if (e.target.closest?.('[data-shortcut-capture]')) return;
    stopCapture(false);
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
    const actionId = capturing;
    document.removeEventListener('keydown', onCaptureKey, true);
    document.removeEventListener('pointerdown', onCapturePointer, true);
    capturing = null;
    if (!saveMap(next, actionId)) render(actionId);
  }

  function startCapture(btn) {
    const actionId = btn.dataset.shortcutCapture;
    if (capturing && capturing !== actionId) stopCapture(false);
    capturing = actionId;
    render();
    const fresh = body.querySelector(`[data-shortcut-capture="${CSS.escape(actionId)}"]`);
    if (fresh) {
      fresh.innerHTML = '<kbd>Press keys…</kbd>';
      fresh.setAttribute('aria-label', `${fresh.getAttribute('aria-label')} — press the new keys, or Escape to cancel`);
      fresh.focus();
    }
    showError('Press the new keys, or Escape to cancel.');
    document.addEventListener('keydown', onCaptureKey, true);
    document.addEventListener('pointerdown', onCapturePointer, true);
  }

  wrap.querySelector('[data-shortcuts-reset-all]').addEventListener('click', async (event) => {
    stopCapture(false);
    if (!Object.keys(readStoredMap()).length) {
      showError('All shortcuts already use their defaults.');
      return;
    }
    const ok = await showConfirmDialog({
      title: 'Reset all shortcuts?',
      message: 'Every custom keyboard shortcut goes back to its default. This cannot be undone.',
      confirmLabel: 'Reset all',
    });
    if (!ok) return;
    saveMap({});
    event.currentTarget.focus();
  });

  document.addEventListener('sangam:settings-changed', (e) => {
    if (!wrap.isConnected) return;
    const key = e.detail?.key;
    if ((key === 'customShortcuts' || key === '*') && !capturing) render();
  });

  render();
}
