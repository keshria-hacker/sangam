/** Eager confirm shim; dialog lazy-loads (FIX43-D). Failed load = cancel. */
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
