/**
 * Eager shim for the one confirmation pattern (see
 * confirm_dialog.js for the dialog itself).
 *
 * FIX43-D: first load was over its 455,000 B gz budget and the
 * dialog ships only when a confirm actually opens. This shim
 * stays eager for one reason — FIX37-C: callers disable the
 * opener before confirming (double-click guard), and disabling
 * the focused button drops focus to <body> before the dialog
 * opens, so the last focused control must be remembered from
 * boot, not from first confirm. It is captured synchronously at
 * call time and handed to the lazy dialog.
 *
 * A failed dialog load resolves false (cancel): a destructive
 * action never proceeds because its confirmation could not load.
 */
let lastFocused = null;
document.addEventListener('focusin', (event) => {
  if (event.target && event.target !== document.body) {
    lastFocused = event.target;
  }
});

let dialogLoad = null;

export function showConfirmDialog(options) {
  const openerHint = (document.activeElement
    && document.activeElement !== document.body)
    ? document.activeElement : lastFocused;
  if (!dialogLoad) {
    dialogLoad = import('./confirm_dialog.js')
      .catch(() => { dialogLoad = null; return null; });
  }
  return dialogLoad.then((m) => (m
    ? m.showConfirmDialog(options, openerHint)
    : false));
}
