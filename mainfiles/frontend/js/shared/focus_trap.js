/* Focus trap: Tab stays in the dialog; release() restores focus.
   Newest trap only; dropped focus re-enters on Tab (P23-UI16). */
const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), ' +
  'textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';
const stack = [];

/* Phone Back closes the top overlay, never leaves Sangam (RL-E).
   RM-E: ONE history entry represents the whole overlay stack, however
   deeply nested (drawer > profile > native dialog). RL-E pushed an
   entry per overlay but a manual close consumed only one, so closing
   nested overlays by tap — or choosing a destination from one — left
   a dead entry: the next Back did nothing visible. Now Back closes
   the top overlay and re-pushes the entry while more remain; closing
   the last by tap/Escape consumes the single entry; choosing a
   destination replaces it (tabs.js), so no dead Back remains. */
const overlays = [];
let entryLive = false;
let consumingPops = 0;
let consumeTimer = null;
let pendingPush = false;
function pushOverlayEntry() {
  const tab = history.state?.sangamTab || 'main';
  history.pushState({ sangamTab: tab, sangamOverlay: 1 }, '');
  entryLive = true;
}
export function pushOverlayHistory(close) {
  if (overlays.includes(close)) return;
  overlays.push(close);
  if (entryLive && history.state?.sangamOverlay) return;
  entryLive = false;
  // A manual-close consumption traversal is still in flight: pushing
  // now would be truncated when it lands (measured in Chromium), so
  // the entry is pushed when that popstate arrives instead.
  if (consumingPops > 0) { pendingPush = true; return; }
  pushOverlayEntry();
}
export function popOverlayHistory(close) {
  const at = overlays.indexOf(close);
  if (at < 0) return;
  overlays.splice(at, 1);
  if (overlays.length) return; // the entry now stands for the rest
  // Consume next tick, not now: choosing a destination closes the
  // overlay and synchronously replaces this entry with its tab entry;
  // a history.back() issued first would land after and undo it
  // (measured). If the entry was replaced, there is nothing to eat.
  consumeTimer ??= setTimeout(() => {
    consumeTimer = null;
    if (overlays.length) return; // reopened meanwhile: entry reused
    entryLive = false;
    if (!history.state?.sangamOverlay) return;
    consumingPops += 1;
    history.back();
  }, 0);
}
/* popstate owner (tabs.js): true when this Back was ours. */
export function overlayHistoryBack() {
  if (consumingPops > 0) {
    consumingPops -= 1;
    if (!consumingPops && pendingPush) {
      pendingPush = false;
      if (overlays.length && !history.state?.sangamOverlay) {
        pushOverlayEntry();
      }
    }
    return true;
  }
  const close = overlays.pop();
  if (!close) { entryLive = false; return false; }
  entryLive = false;
  const result = close();
  // RX-C: 'suspend'/'pass' (editor navigated away from): let the
  // tab switch land, then re-push the entry for what remains
  // armed — no swallowed or dead Back, no skipped tab.
  if (result === 'suspend' || result === 'pass') {
    if (result === 'suspend') overlays.unshift(close);
    setTimeout(() => {
      if (overlays.length && !history.state?.sangamOverlay) {
        pushOverlayEntry();
      }
    }, 0);
    return false;
  }
  // Nested overlays remain (or the close reopened one, or a busy
  // dialog refused): they still need their Back entry.
  if (overlays.length && !entryLive) {
    if (consumingPops > 0) pendingPush = true;
    else if (!history.state?.sangamOverlay) pushOverlayEntry();
    else entryLive = true;
  }
  return true;
}

/* RM-E: native modal <dialog>s (filters, share, import review, …)
   were never registered, so phone Back switched the tab underneath
   them and then left Sangam with the dialog still open. Register
   every showModal() centrally: Back is the Escape twin, so a busy
   dialog that prevents 'cancel' while saving also refuses Back and
   keeps its entry; any other close path (button, Escape, backdrop,
   form method=dialog) unregisters via the 'close' event. */
if (typeof HTMLDialogElement !== 'undefined') {
  const closers = new WeakMap();
  const showModal = HTMLDialogElement.prototype.showModal;
  HTMLDialogElement.prototype.showModal = function (...args) {
    showModal.apply(this, args); // throws first if already open
    let close = closers.get(this);
    if (!close) {
      const dialog = this;
      close = () => {
        if (!dialog.open) return;
        if (!dialog.dispatchEvent(
          new Event('cancel', { cancelable: true }))) {
          pushOverlayHistory(close); // busy: Back refused, stay armed
          return;
        }
        if (dialog.open) dialog.close();
      };
      closers.set(this, close);
      this.addEventListener('close', () => popOverlayHistory(close));
    }
    pushOverlayHistory(close);
  };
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
