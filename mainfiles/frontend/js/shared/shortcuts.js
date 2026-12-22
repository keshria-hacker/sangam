/**
 * Custom keyboard shortcuts — the rebindable action set (SG-0175, D-EXT-5).
 *
 * Pure module: no DOM at import time, so it is importable by the Node
 * module check and by tests. The settings store is read lazily through
 * `getEffectiveShortcuts()` so this module never imports it (no cycle:
 * settings_store.js stays the persistence layer; this module is the
 * binding language).
 *
 * A binding is a canonical string: modifiers joined with `+`, then the
 * key — e.g. `ctrl+shift+t`, `alt+w`, `ctrl+,`, `/`. `ctrl` means
 * Ctrl on Windows/Linux and Cmd on macOS (the handlers treat
 * ctrl-or-meta as one modifier, as the hard-coded handlers always did).
 *
 * Rules (mirrored by `backend/schema_migration.py::validate_custom_shortcuts`
 * so the server 422s what the UI refuses; keep both in sync):
 * - 0–3 modifiers from ctrl/alt/shift/meta, then exactly one key.
 * - The key is a single printable character, f1–f12, or `/`.
 * - At least one modifier is required, except for `/` and F-keys (the
 *   existing focus-composer default is a bare `/`).
 * - Browser-reserved bindings are denied (ctrl/meta + w/t/n/q, and the
 *   shift variants) — the browser owns those and intercepting them is
 *   unreliable or dangerous.
 * - No two actions may share a binding; unknown action ids are rejected.
 * - Escape and Ctrl+Enter are NOT rebindable: Escape is the modal-close
 *   convention and send is the existing `composerSendKey` setting.
 */

// FIX18-SPEED: eager slice only — id + default binding, all that
// boot-time key matching needs. Labels/descriptions live in
// shortcuts_catalogue.js (Settings-lazy); ids pinned equal by
// tests/test_fix18_speed.py. 35 rebindable actions (P8-AGENT-2).
export const SHORTCUT_ACTIONS = [
  { id: 'new-chat', defaultBinding: 'ctrl+k' },
  { id: 'open-palette', defaultBinding: 'ctrl+p' },
  { id: 'search-content', defaultBinding: 'ctrl+shift+f' },
  { id: 'open-settings', defaultBinding: 'ctrl+,' },
  { id: 'switch-model', defaultBinding: 'ctrl+m' },
  { id: 'copy-last', defaultBinding: 'ctrl+shift+c' },
  { id: 'regenerate', defaultBinding: 'ctrl+shift+r' },
  { id: 'toggle-theme', defaultBinding: 'ctrl+shift+t' },
  { id: 'toggle-web-search', defaultBinding: 'alt+w' },
  { id: 'shortcuts-help', defaultBinding: 'ctrl+/' },
  { id: 'focus-composer', defaultBinding: '/' },
  { id: 'toggle-format-bar', defaultBinding: 'alt+f' },
  { id: 'edit-last-prompt', defaultBinding: 'alt+e' },
  { id: 'export-chat', defaultBinding: 'ctrl+shift+e' },
  { id: 'side-chat', defaultBinding: 'alt+s' },
  { id: 'tab-1', defaultBinding: 'alt+1' },
  { id: 'tab-2', defaultBinding: 'alt+2' },
  { id: 'tab-3', defaultBinding: 'alt+3' },
  { id: 'tab-4', defaultBinding: 'alt+4' },
  { id: 'tab-5', defaultBinding: 'alt+5' },
  { id: 'next-tab', defaultBinding: 'alt+]' },
  { id: 'prev-tab', defaultBinding: 'alt+[' },
  { id: 'close-tab', defaultBinding: 'alt+x' },
  { id: 'open-agents', defaultBinding: 'alt+a' },
  { id: 'open-skills', defaultBinding: 'alt+k' },
  { id: 'open-library', defaultBinding: 'alt+l' },
  { id: 'open-knowledge', defaultBinding: 'alt+o' },
  { id: 'open-code', defaultBinding: 'alt+c' },
  { id: 'open-home', defaultBinding: 'alt+h' },
  { id: 'focus-search', defaultBinding: 'ctrl+shift+k' },
  { id: 'stop-generation', defaultBinding: 'alt+.' },
  { id: 'attach-file', defaultBinding: 'alt+shift+a' },
  { id: 'voice-input', defaultBinding: 'alt+v' },
  { id: 'scroll-top', defaultBinding: 'alt+shift+t' },
  { id: 'scroll-bottom', defaultBinding: 'alt+shift+b' },
];

export const SHORTCUT_ACTION_IDS = new Set(SHORTCUT_ACTIONS.map((a) => a.id));

const MODIFIERS = ['ctrl', 'alt', 'shift', 'meta'];
const MODIFIER_SET = new Set(MODIFIERS);

/** Bindings the browser owns; intercepting them is unreliable or dangerous. */
export const RESERVED_BINDINGS = new Set([
  'ctrl+w', 'ctrl+t', 'ctrl+n', 'ctrl+q',
  'ctrl+shift+w', 'ctrl+shift+n',
]);

const FKEY_RE = /^f([1-9]|1[0-2])$/;

/** Parse a binding string into { modifiers: string[], key } or null. */
export function parseBinding(value) {
  if (typeof value !== 'string') return null;
  const parts = value.trim().toLowerCase().split('+').filter((p) => p !== '');
  if (!parts.length) return null;
  const key = parts[parts.length - 1];
  // `meta` is an alias for `ctrl`: the handlers treat Ctrl-or-Cmd as one
  // modifier, so `meta+k` and `ctrl+k` are the same binding.
  const modifiers = parts.slice(0, -1).map((m) => (m === 'meta' ? 'ctrl' : m));
  if (new Set(modifiers).size !== modifiers.length) return null; // repeated modifier
  if (!modifiers.every((m) => MODIFIER_SET.has(m))) return null;
  if (modifiers.length > 3) return null;
  const isSingleChar = key.length === 1 && key !== ' ' && !/\s/.test(key);
  const isFKey = FKEY_RE.test(key);
  if (!isSingleChar && !isFKey) return null;
  if (!modifiers.length && key !== '/' && !isFKey) return null;
  const normalized = [...modifiers].sort((a, b) => MODIFIERS.indexOf(a) - MODIFIERS.indexOf(b)).join('+');
  return { modifiers, key, normalized: normalized ? `${normalized}+${key}` : key };
}

/** Canonical form of a binding string, or null when invalid. */
export function normalizeBinding(value) {
  const parsed = parseBinding(value);
  return parsed ? parsed.normalized : null;
}

/** True when the binding string is valid and not browser-reserved. */

/**
 * Validate a custom-shortcuts map: { actionId: binding }.
 * Returns { ok: true, map } with normalized bindings, or
 * { ok: false, error } naming the first problem.
 */
export function validateShortcutsMap(value) {
  if (value === null || typeof value !== 'object' || Array.isArray(value)) {
    return { ok: false, error: 'Shortcuts must be an object mapping action ids to bindings.' };
  }
  const seen = new Map();
  const map = {};
  for (const [actionId, binding] of Object.entries(value)) {
    if (!SHORTCUT_ACTION_IDS.has(actionId)) {
      return { ok: false, error: `Unknown shortcut action: ${actionId}.` };
    }
    const normalized = normalizeBinding(binding);
    if (normalized === null) {
      return { ok: false, error: `Invalid binding for ${actionId}: ${JSON.stringify(binding)}.` };
    }
    if (RESERVED_BINDINGS.has(normalized)) {
      return { ok: false, error: `Binding ${normalized} for ${actionId} is reserved by the browser.` };
    }
    if (seen.has(normalized)) {
      return { ok: false, error: `Binding ${normalized} is already used by ${seen.get(normalized)}.` };
    }
    seen.set(normalized, actionId);
    map[actionId] = normalized;
  }
  return { ok: true, map };
}

/** Parse the stored `customShortcuts` JSON string into a validated map. */
export function parseStoredShortcuts(stored) {
  if (typeof stored !== 'string' || !stored.trim()) return { ok: true, map: {} };
  let parsed;
  try {
    parsed = JSON.parse(stored);
  } catch {
    return { ok: false, error: 'Shortcuts must be valid JSON.' };
  }
  return validateShortcutsMap(parsed);
}

/** Effective bindings: stored overrides over defaults.
 * FIX45-D: memoised on the stored string (one frozen entry) —
 * this runs on every keydown; a rebind is a new string. */
let _effectiveCache = null;
export function getEffectiveShortcuts(stored) {
  if (_effectiveCache && _effectiveCache.stored === stored) {
    return _effectiveCache.effective;
  }
  const effective = {};
  for (const action of SHORTCUT_ACTIONS) effective[action.id] = action.defaultBinding;
  const parsed = parseStoredShortcuts(stored);
  if (parsed.ok) Object.assign(effective, parsed.map);
  Object.freeze(effective);
  _effectiveCache = { stored, effective, parsedEntries: null };
  return effective;
}

function _matchesParsed(parsed, event) {
  if (!parsed) return false;
  const key = event.key?.toLowerCase?.() ?? '';
  if (key !== parsed.key) return false;
  // `ctrl` in a binding means ctrl-or-meta (see parseBinding).
  if (parsed.modifiers.includes('ctrl') !== Boolean(event.ctrlKey || event.metaKey)) return false;
  if (parsed.modifiers.includes('alt') !== Boolean(event.altKey)) return false;
  if (parsed.modifiers.includes('shift') !== Boolean(event.shiftKey)) return false;
  return true;
}

/**
 * True when a keydown event matches a canonical binding. `ctrl` matches
 * Ctrl or Cmd, as the hard-coded handlers always did.
 */
export function bindingMatchesEvent(binding, event) {
  return _matchesParsed(parseBinding(binding), event);
}

/** The action id whose effective binding matches the event, or null. */
export function matchShortcutEvent(event, stored) {
  getEffectiveShortcuts(stored);
  if (!_effectiveCache.parsedEntries) {
    _effectiveCache.parsedEntries = Object.entries(_effectiveCache.effective)
      .map(([actionId, binding]) => [actionId, parseBinding(binding)]);
  }
  for (const [actionId, parsed] of _effectiveCache.parsedEntries) {
    if (_matchesParsed(parsed, event)) return actionId;
  }
  return null;
}

const DISPLAY_MODIFIERS = { ctrl: 'Ctrl', alt: 'Alt', shift: 'Shift', meta: 'Cmd' };

/** Display labels for a canonical binding, e.g. ['Ctrl', 'Shift', 'T']. */
export function bindingDisplayParts(binding) {
  const parsed = parseBinding(binding);
  if (!parsed) return [];
  const parts = parsed.modifiers.map((m) => DISPLAY_MODIFIERS[m] || m);
  const key = parsed.key;
  parts.push(key.length === 1 && /[a-z]/.test(key) ? key.toUpperCase() : key);
  return parts;
}
