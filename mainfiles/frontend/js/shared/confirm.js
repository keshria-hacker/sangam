/** Eager confirm shim; dialog lazy-loads (FIX43-D). Failed load = cancel. */
let lastFocused = null;
document.addEventListener('focusin', (event) => {
  if (event.target && event.target !== document.body) {
    lastFocused = event.target;
  }
});

let dialogLoad = null;
// RBA-D: one confirm at a time from the first ask, lazy
// load included — a second ask queued behind the load and
// could stack/race once the first opened. It answers
// cancel at once; the first decision stands alone.
let confirmPending = false;

export function showConfirmDialog(options) {
  if (confirmPending) return Promise.resolve(false);
  confirmPending = true;
  const openerHint = (document.activeElement
    && document.activeElement !== document.body)
    ? document.activeElement : lastFocused;
  if (!dialogLoad) {
    dialogLoad = import('./confirm_dialog.js')
      .catch(() => { dialogLoad = null; return null; });
  }
  return dialogLoad.then((m) => (m
    ? m.showConfirmDialog(options, openerHint)
    : false)).finally(() => { confirmPending = false; });
}
