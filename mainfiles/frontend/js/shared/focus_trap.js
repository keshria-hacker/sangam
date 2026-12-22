/* Focus trap: Tab stays in the dialog; release() restores focus.
   Newest trap only; dropped focus re-enters on Tab (P23-UI16). */
const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), ' +
  'textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';
const stack = [];

export function trapFocus(container, { focusOnOpen = true, restoreFocus = true } = {}) {
  const prev = document.activeElement;
  const token = {};
  stack.push(token);
  const controls = () => [...container.querySelectorAll(FOCUSABLE)]
    .filter((el) => el.tabIndex >= 0 && (el.offsetParent !== null || el === document.activeElement)
      && !el.closest('[inert]'));
  function onKey(e) {
    if (e.key !== 'Tab' || stack.at(-1) !== token) return;
    // P51B100-C: a native modal <dialog> (filters/group/share opened
    // from the phone drawer) is topmost and traps Tab itself; the
    // drawer's trap preventDefaulted and tried to focus an inert
    // drawer, so Tab did nothing at all inside the dialog.
    const modal = document.querySelector('dialog[open]');
    if (modal && !container.contains(modal)) return;
    const focusable = controls();
    if (!focusable.length) return;
    const first = focusable[0];
    const last = focusable.at(-1);
    const cur = document.activeElement;
    if (!container.contains(cur)) {
      e.preventDefault();
      (e.shiftKey ? last : first).focus();
    } else if (e.shiftKey && cur === first) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && cur === last) {
      e.preventDefault();
      first.focus();
    }
  }
  document.addEventListener('keydown', onKey, true);
  const initialFocus = focusOnOpen ? setTimeout(() => {
    const first = controls()[0];
    if (first) first.focus();
    else {
      if (!container.hasAttribute('tabindex')) container.setAttribute('tabindex', '-1');
      container.focus();
    }
  }, 0) : null;
  return function release() {
    clearTimeout(initialFocus);
    stack.splice(stack.indexOf(token), 1);
    document.removeEventListener('keydown', onKey, true);
    if (restoreFocus && prev && typeof prev.focus === 'function') {
      try { prev.focus(); } catch {}
    }
  };
}
