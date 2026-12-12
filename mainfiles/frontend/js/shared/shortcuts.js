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

export const SHORTCUT_ACTIONS = [
  { id: 'new-chat', label: 'New chat', defaultBinding: 'ctrl+k', description: 'Start a new chat.' },
  { id: 'open-palette', label: 'Open command palette', defaultBinding: 'ctrl+p', description: 'Open the command palette.' },
  { id: 'search-content', label: 'Search everything', defaultBinding: 'ctrl+shift+f', description: 'Open the palette in everything search mode.' },
  { id: 'open-settings', label: 'Open settings', defaultBinding: 'ctrl+,', description: 'Open Settings.' },
  { id: 'switch-model', label: 'Switch model', defaultBinding: 'ctrl+m', description: 'Open the model selector.' },
  { id: 'copy-last', label: 'Copy last response', defaultBinding: 'ctrl+shift+c', description: 'Copy the last assistant message.' },
  { id: 'regenerate', label: 'Regenerate last response', defaultBinding: 'ctrl+shift+r', description: 'Regenerate the last response.' },
  { id: 'toggle-theme', label: 'Toggle theme', defaultBinding: 'ctrl+shift+t', description: 'Cycle through the themes: Dark, Light, System, High contrast.' },
  { id: 'toggle-web-search', label: 'Toggle web search', defaultBinding: 'alt+w', description: 'Toggle web search for the next reply.' },
  { id: 'shortcuts-help', label: 'Show keyboard shortcuts', defaultBinding: 'ctrl+/', description: 'Open the shortcuts help dialog.' },
  { id: 'focus-composer', label: 'Focus message input', defaultBinding: '/', description: 'Move focus to the message input.' },
  { id: 'toggle-format-bar', label: 'Toggle formatting bar', defaultBinding: 'alt+f', description: 'Show or hide the composer formatting bar.' },
  { id: 'edit-last-prompt', label: 'Edit last prompt', defaultBinding: 'alt+e', description: 'Edit your last message.' },
  { id: 'export-chat', label: 'Export chat', defaultBinding: 'ctrl+shift+e', description: 'Download the current chat as Markdown.' },
  { id: 'side-chat', label: 'Side chat', defaultBinding: 'alt+s', description: 'Ask a side question about the last reply.' },
  // P8-AGENT-2 breadth: tab shortcuts + destinations + composer actions
  // (35 rebindable actions in total).
  { id: 'tab-1', label: 'Go to tab 1', defaultBinding: 'alt+1', description: 'Switch to the first open tab (Chat).' },
  { id: 'tab-2', label: 'Go to tab 2', defaultBinding: 'alt+2', description: 'Switch to the second open tab.' },
  { id: 'tab-3', label: 'Go to tab 3', defaultBinding: 'alt+3', description: 'Switch to the third open tab.' },
  { id: 'tab-4', label: 'Go to tab 4', defaultBinding: 'alt+4', description: 'Switch to the fourth open tab.' },
  { id: 'tab-5', label: 'Go to tab 5', defaultBinding: 'alt+5', description: 'Switch to the fifth open tab.' },
  { id: 'next-tab', label: 'Next tab', defaultBinding: 'alt+]', description: 'Switch to the next open tab.' },
  { id: 'prev-tab', label: 'Previous tab', defaultBinding: 'alt+[', description: 'Switch to the previous open tab.' },
  { id: 'close-tab', label: 'Close tab', defaultBinding: 'alt+x', description: 'Close the current tab (Chat stays).' },
  { id: 'open-agents', label: 'Open Agents', defaultBinding: 'alt+a', description: 'Open the Agent Hub.' },
  { id: 'open-skills', label: 'Open Skills', defaultBinding: 'alt+k', description: 'Open the Skills library.' },
  { id: 'open-library', label: 'Open Library', defaultBinding: 'alt+l', description: 'Open the Library.' },
  { id: 'open-knowledge', label: 'Open Knowledge', defaultBinding: 'alt+o', description: 'Open Knowledge (files and projects).' },
  { id: 'open-code', label: 'Open Code', defaultBinding: 'alt+c', description: 'Open the Code workspace.' },
  { id: 'open-home', label: 'Open Home', defaultBinding: 'alt+h', description: 'Open Home.' },
  { id: 'focus-search', label: 'Search chats', defaultBinding: 'ctrl+shift+k', description: 'Focus the chat search box.' },
  { id: 'stop-generation', label: 'Stop generating', defaultBinding: 'alt+.', description: 'Stop the current reply.' },
  { id: 'attach-file', label: 'Attach a file', defaultBinding: 'alt+shift+a', description: 'Open the file picker for the composer.' },
  { id: 'voice-input', label: 'Dictate', defaultBinding: 'alt+v', description: 'Start or stop dictation.' },
  { id: 'scroll-top', label: 'Scroll to top', defaultBinding: 'alt+shift+t', description: 'Scroll the conversation to the top.' },
  { id: 'scroll-bottom', label: 'Scroll to bottom', defaultBinding: 'alt+shift+b', description: 'Scroll the conversation to the latest message.' },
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

/** Effective bindings: stored overrides merged over the defaults. */
export function getEffectiveShortcuts(stored) {
  const effective = {};
  for (const action of SHORTCUT_ACTIONS) effective[action.id] = action.defaultBinding;
  const parsed = parseStoredShortcuts(stored);
  if (parsed.ok) Object.assign(effective, parsed.map);
  return effective;
}

/**
 * True when a keydown event matches a canonical binding. `ctrl` matches
 * Ctrl or Cmd, as the hard-coded handlers always did.
 */
export function bindingMatchesEvent(binding, event) {
  const parsed = parseBinding(binding);
  if (!parsed) return false;
  const key = event.key?.toLowerCase?.() ?? '';
  if (key !== parsed.key) return false;
  // `ctrl` in a binding means ctrl-or-meta (see parseBinding).
  if (parsed.modifiers.includes('ctrl') !== Boolean(event.ctrlKey || event.metaKey)) return false;
  if (parsed.modifiers.includes('alt') !== Boolean(event.altKey)) return false;
  if (parsed.modifiers.includes('shift') !== Boolean(event.shiftKey)) return false;
  return true;
}

/** The action id whose effective binding matches the event, or null. */
export function matchShortcutEvent(event, stored) {
  const effective = getEffectiveShortcuts(stored);
  for (const [actionId, binding] of Object.entries(effective)) {
    if (bindingMatchesEvent(binding, event)) return actionId;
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
