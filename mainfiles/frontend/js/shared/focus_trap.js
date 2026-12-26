/* Focus trap: Tab stays in the dialog; release() restores focus.
   Newest trap only; dropped focus re-enters on Tab (P23-UI16). */
const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), ' +
  'textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';
const stack = [];

/* RL-E: phone Back closes the top overlay calmly, never leaves Sangam.
   Opening an overlay pushes one history entry (carrying the current
   tab); Back pops it and closes only that overlay. Closing by tap /
   Escape consumes the entry again, so Back afterwards behaves as it
   did before the overlay opened. RI-E only handled Back when an
   earlier in-app entry existed — on the first entry (fresh open)
   Back exited Sangam with the drawer/picker/menu still open. */
const overlays = [];
let consumingPops = 0;
let pendingConsumes = 0;
let consumeTimer = null;
let pendingPush = null;
function pushOverlayEntry() {
  const tab = history.state?.sangamTab || 'main';
  history.pushState({ sangamTab: tab, sangamOverlay: 1 }, '');
}
export function pushOverlayHistory(close) {
  if (overlays.includes(close)) return;
  overlays.push(close);
  // A manual-close consumption traversal is still in flight: pushing
  // now would be truncated when it lands (measured in Chromium), so
  // the entry is pushed when that popstate arrives instead.
  if (consumingPops > 0) { pendingPush = close; return; }
  pushOverlayEntry();
}
export function popOverlayHistory(close) {
  const at = overlays.indexOf(close);
  if (at < 0) return;
  const wasTop = at === overlays.length - 1;
  overlays.splice(at, 1);
  if (!wasTop) return;
  // Consume next tick, not now: choosing a destination closes the
  // overlay and synchronously pushes a tab entry; a history.back()
  // issued first would land after and truncate it (measured). If
  // the current entry is no longer an overlay entry, it stays as
  // the Back target under the new tab — exactly right.
  pendingConsumes += 1;
  consumeTimer ??= setTimeout(() => {
    consumeTimer = null;
    if (overlays.length || !history.state?.sangamOverlay) {
      pendingConsumes = 0;
      return;
    }
    while (pendingConsumes > 0) {
      pendingConsumes -= 1;
      consumingPops += 1;
      history.back();
    }
  }, 0);
}
/* popstate owner (tabs.js): true when this Back was ours. */
export function overlayHistoryBack() {
  if (consumingPops > 0) {
    consumingPops -= 1;
    if (!consumingPops && pendingPush) {
      const close = pendingPush;
      pendingPush = null;
      if (overlays.includes(close)) pushOverlayEntry();
    }
    return true;
  }
  const close = overlays.pop();
  if (!close) return false;
  close();
  return true;
}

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
