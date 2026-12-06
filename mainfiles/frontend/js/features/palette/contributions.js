/**
 * Command palette extension point (SG-0175, D-EXT-6).
 *
 * Pure registry — no imports, no DOM. Any feature module can contribute
 * a palette command through `registerPaletteCommand()` instead of editing
 * `features/palette/palette.js`; `palette.js::buildActions()` appends the
 * contributed commands after the built-ins. This is the palette half of
 * the extension contract (`docs/extensions/CONTRACT.md`).
 *
 * A command is `{ id, label, hint?, run }`: `id` must be unique across
 * built-ins and contributions, `label` non-empty, `run` a function
 * (sync or async; the palette awaits it and toasts on failure).
 */
const commands = new Map();

export function registerPaletteCommand(command) {
  if (!command || typeof command !== 'object') return false;
  const { id, label, hint, run } = command;
  if (typeof id !== 'string' || !id.trim()) return false;
  if (typeof label !== 'string' || !label.trim()) return false;
  if (typeof run !== 'function') return false;
  if (hint !== undefined && typeof hint !== 'string') return false;
  if (commands.has(id)) return false;
  commands.set(id, { id, label, hint, run });
  return true;
}

export function listPaletteCommands() {
  return [...commands.values()];
}

export function hasPaletteCommand(id) {
  return commands.has(id);
}

/** Test support: drop every contributed command (built-ins are unaffected). */
export function clearPaletteCommands() {
  commands.clear();
}
