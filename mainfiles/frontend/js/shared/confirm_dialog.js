/**
 * One confirmation pattern (Phase 2C D-REF-20, M-P42).
 *
 * The styled overlay used for chat delete is the ONLY confirmation
 * pattern: every user-facing confirm — delete, discard-unsaved,
 * revoke, remove, stop/abandon, and the consent prompts that used to
 * be native `window.confirm()` dialogs — goes through
 * showConfirmDialog(). It returns a Promise<boolean>: true only when
 * the user presses the confirm button. Cancel, Escape, and clicking
 * the backdrop all resolve false and restore focus to the opener.
 *
 * The overlay is a fresh element per open (same markup/CSS classes as
 * the old chat-delete singleton), so two callers can never fight over
 * one dialog's buttons. Focus is trapped inside while open and the
 * body scroll lock is held while any confirm is open.
 *
 * Wording family for destructive actions: "permanently removed"
 * (see the call sites). Non-destructive confirms keep their own
 * explanatory message and use a btn-primary confirm button.
 *
 * FIX43-D: the dialog itself lazy-loads on first confirm (see
 * confirm.js, the eager shim that remembers the opener); first
 * load no longer ships it for a dialog most sessions never open.
 */
import {
  popOverlayHistory, pushOverlayHistory, trapFocus,
} from './focus_trap.js';
import { lockBodyScroll, unlockBodyScroll } from './utils.js';

let confirmNumber = 0;
// RAZ-D: confirms were guarded per caller only, so a second
// path (Back, a tab, another button) stacked a second modal
// over the first and the two decisions raced. One confirm at
// a time: a second ask while one is open answers cancel, so
// the first decision stands alone and nothing is discarded,
// deleted or sent by the stacked ask.
let confirmOpen = false;

export function showConfirmDialog({ title, message, confirmLabel = 'Delete', cancelLabel = 'Cancel', danger = true }, openerHint = null) {
  if (confirmOpen) return Promise.resolve(false);
  confirmOpen = true;
  // FIX37-C: the opener may already be disabled (double-click
  // guard), which drops focus to <body>; the eager shim captured
  // the last focused control at call time and passes it here.
  const opener = (document.activeElement
    && document.activeElement !== document.body)
    ? document.activeElement : openerHint;
  return new Promise((resolve) => {
    const overlay = document.createElement('div');
    overlay.className = 'confirm-overlay';
    // P3-47 (D-P47-3): stable test hook — probes select by
    // [data-test-id="confirm-overlay"], never by the styling class.
    overlay.dataset.testId = 'confirm-overlay';
    const id = ++confirmNumber;
    overlay.innerHTML = `
      <div class="confirm-dialog" role="alertdialog" aria-modal="true" aria-labelledby="confirmTitle-${id}" aria-describedby="confirmMessage-${id}">
        <h3 id="confirmTitle-${id}"></h3>
        <p id="confirmMessage-${id}"></p>
        <div class="confirm-actions">
          <button class="btn-secondary" type="button" data-confirm-cancel></button>
          <button class="${danger ? 'btn-danger' : 'btn-primary'}" type="button" data-confirm-ok></button>
        </div>
      </div>`;
    overlay.querySelector('h3').textContent = title;
    const messageEl = overlay.querySelector('p');
    // Multi-line messages keep their line breaks (native confirm()
    // rendered \n as breaks; plain textContent would collapse them).
    for (const [index, line] of String(message).split('\n').entries()) {
      if (index) messageEl.append(document.createElement('br'));
      messageEl.append(document.createTextNode(line));
    }
    const cancelButton = overlay.querySelector('[data-confirm-cancel]');
    const okButton = overlay.querySelector('[data-confirm-ok]');
    cancelButton.textContent = cancelLabel;
    okButton.textContent = confirmLabel;
    let settled = false;
    // RM-E: phone Back cancels the confirm (the Escape twin) instead
    // of switching the tab underneath it or leaving Sangam.
    const backClose = () => close(false);
    const close = (value) => {
      if (settled) return;
      settled = true;
      confirmOpen = false;
      popOverlayHistory(backClose);
      releaseTrap();
      overlay.remove();
      unlockBodyScroll();
      resolve(value);
      // The caller re-enables the opener in its await continuation
      // (a microtask); restore on the next tick, and only if focus
      // was actually lost — never steal a focus the caller moved.
      setTimeout(() => {
        if (opener?.isConnected && !opener.disabled
            && (!document.activeElement
              || document.activeElement === document.body)) {
          opener.focus();
        }
      }, 0);
    };
    overlay.addEventListener('click', (event) => {
      if (event.target === overlay) close(false);
    });
    overlay.addEventListener('keydown', (event) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        event.stopPropagation();
        close(false);
      }
    });
    cancelButton.addEventListener('click', () => close(false));
    okButton.addEventListener('click', () => close(true));
    lockBodyScroll();
    // RI-D: a native modal <dialog> (share, projects, …) sits in
    // the top layer and makes everything outside it inert, so a
    // body-level confirm opened from inside one was visible in
    // the DOM but unreachable — revoking a public link could
    // never be confirmed. Mount inside the open modal instead.
    const host = document.querySelector('dialog[open]') || document.body;
    host.appendChild(overlay);
    // SG-0033: trap Tab inside the dialog (shared/focus_trap.js, not
    // the weaker utils.js trapFocus which has no restore) and restore
    // focus to the opener on every close path — all three funnel
    // through close(). The trap focuses the first control (Cancel) on
    // open; keep the explicit focus too so it lands synchronously.
    const releaseTrap = trapFocus(overlay);
    pushOverlayHistory(backClose);
    cancelButton.focus();
  });
}
