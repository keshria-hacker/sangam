/**
 * Toast notification system.
 * Provides consistent, dismissible notifications with deduplication.
 */

import { $, createEl, addClass, removeClass, escapeHtml } from './utils.js';
import { TOAST_TYPES, TOAST_ICONS } from './constants.js';

const TOAST_CONTAINER_ID = 'toastContainer';
const VISIBLE_TOASTS = new Map(); // dedupKey -> toast element

/**
 * Show a toast notification.
 * @param {Object} options
 * @param {string} options.type - 'success' | 'error' | 'info' | 'warning'
 * @param {string} [options.title] - Toast title (bold)
 * @param {string} [options.message] - Toast message
 * @param {number} [options.duration=4200] - Auto-dismiss duration in ms
 */
// FIX19-CONTENT: an Error object (or raw "HTTP 500") handed over
// made reading time NaN — instant dismissal, class name shown.
function plainToastText(value) {
  let text = value instanceof Error ? value.message : String(value ?? '');
  text = text.replace(/^(?:ApiError|Error|TypeError|RangeError):\s*/, '');
  if (/^HTTP \d{3}$/.test(text.trim())
      || ['Internal Server Error', 'Internal server error',
        'Request validation failed', 'Failed to fetch'].includes(text.trim())) {
    return 'Something went wrong in Sangam. Try again.';
  }
  return text;
}

export function showToast({ type = 'info', title = '', message = '', duration, action }) {
  title = plainToastText(title);
  message = plainToastText(message);
  // P51B121-H: one optional plain action (Undo after a delete).
  // It never steals focus; it stays long enough to reach.
  const hasAction = action && typeof action.label === 'string'
    && action.label.trim() && typeof action.run === 'function';
  // FIX18-CONTENT: a long error vanished in the same 4.2s as "Saved".
  duration ??= Math.min(12000, Math.max(hasAction ? 10000 : 4200,
    2500 + (title.length + message.length) * 45));
  if (!Number.isFinite(duration)) duration = 4200;
  // P51B110-C: settings draft tracking listens for a Save outcome;
  // the toast is the one success/error signal every form shares.
  document.dispatchEvent(new CustomEvent('sangam:toast', {
    detail: { type, title },
  }));
  const container = $(`#${TOAST_CONTAINER_ID}`);
  if (!container) {
    console.warn('Toast container not found');
    return;
  }

  // Deduplication key. An action toast is never deduped into an
  // older one — its Undo must point at the latest delete.
  const dedupKey = `${type}:${title}:${message}`;
  if (!hasAction && VISIBLE_TOASTS.has(dedupKey)) {
    // Refresh existing toast timer
    const existing = VISIBLE_TOASTS.get(dedupKey);
    resetToastTimer(existing, duration);
    return;
  }
  if (hasAction && VISIBLE_TOASTS.has(dedupKey)) {
    const stale = VISIBLE_TOASTS.get(dedupKey);
    clearTimeout(stale._dismissTimer);
    stale.remove();
    VISIBLE_TOASTS.delete(dedupKey);
  }

  const toast = createEl('div', {
    class: `toast ${type}`,
    // P3-47 (D-P47-3): stable test hook — probes select by
    // [data-test-id="toast"], never by the styling class.
    dataset: { dedup: dedupKey, testId: 'toast' },
    // D-A11Y-6 + FIX37-C: each toast announces once, on itself —
    // error/warning assertively, info/success politely. The
    // container used to be role="status" around role="alert"
    // error toasts, so screen readers could announce them twice.
    role: (type === 'error' || type === 'warning') ? 'alert' : 'status',
  }, `
    <span class="toast-icon" aria-hidden="true"><i class="fa-solid ${TOAST_ICONS[type] || TOAST_ICONS.info}" aria-hidden="true"></i></span>
    <div class="toast-text">
      ${title ? `<strong>${escapeHtml(title)}</strong>` : ''}
      ${message ? `<span>${escapeHtml(message)}</span>` : ''}
    </div>
    ${hasAction ? `<button class="toast-action" type="button">${escapeHtml(action.label.trim())}</button>` : ''}
    <button class="toast-close" type="button" title="Dismiss notification" aria-label="Dismiss notification"><i class="fa-solid fa-xmark" aria-hidden="true"></i></button>
    <div class="toast-bar"></div>
  `);

  // FIX3-SCREENS-SMOOTH: dismissing a focused toast dropped keyboard
  // focus to <body>. Remember where focus was when the toast arrived
  // and hand it back if dismissal removes the focused element.
  const returnFocus = document.activeElement;
  toast._returnFocus = returnFocus;
  container.appendChild(toast);
  VISIBLE_TOASTS.set(dedupKey, toast);

  // Cap visible toasts — repeated failures must not pile up unboundedly.
  const MAX_VISIBLE = 4;
  while (container.children.length > MAX_VISIBLE) {
    const oldest = container.firstElementChild;
    if (oldest?.dataset?.dedup) VISIBLE_TOASTS.delete(oldest.dataset.dedup);
    // FIX19-CONTENT: evicting the focused toast must return focus.
    const evictHadFocus = oldest?.contains(document.activeElement);
    const evictReturn = oldest?._returnFocus;
    oldest?.remove();
    if (evictHadFocus && evictReturn?.isConnected
        && evictReturn !== document.body) {
      evictReturn.focus({ preventScroll: true });
    }
  }

  const remove = () => {
    removeClass(toast, 'visible');
    addClass(toast, 'leaving');
    const bar = toast.querySelector('.toast-bar');
    if (bar) bar.style.animationPlayState = 'paused';
    setTimeout(() => {
      const hadFocus = toast.contains(document.activeElement);
      toast.remove();
      VISIBLE_TOASTS.delete(dedupKey);
      if (hadFocus && returnFocus?.isConnected
          && returnFocus !== document.body) {
        returnFocus.focus({ preventScroll: true });
      }
    }, 180);
  };

  // Animate progress bar
  requestAnimationFrame(() => {
    const bar = toast.querySelector('.toast-bar');
    if (bar) {
      bar.style.animation = `toastShrink ${duration}ms linear forwards`;
    }
    addClass(toast, 'visible');
  });

  // Click to dismiss
  toast.querySelector('.toast-close').addEventListener('click', remove);
  if (hasAction) {
    const actionBtn = toast.querySelector('.toast-action');
    actionBtn.addEventListener('click', async () => {
      if (actionBtn.disabled) return;
      actionBtn.disabled = true;
      try { await action.run(); } finally { remove(); }
    });
  }
  // Store the dismiss timer on the element so dedup resets can re-arm it.
  toast._dismissTimer = setTimeout(remove, duration);
  // P18-UI11: a long error must not vanish while it is being read.
  // Hovering or focusing the toast pauses dismissal; leaving re-arms
  // a short grace period instead of the full duration.
  const pause = () => {
    clearTimeout(toast._dismissTimer);
    const bar = toast.querySelector('.toast-bar');
    if (bar) bar.style.animationPlayState = 'paused';
  };
  const resume = () => {
    clearTimeout(toast._dismissTimer);
    const bar = toast.querySelector('.toast-bar');
    // Unpause the progress line and dismiss when it runs out —
    // it used to stay frozen while the toast vanished under it.
    let remaining = 2500;
    const anim = bar?.getAnimations?.()[0];
    if (anim && Number.isFinite(anim.currentTime)) {
      remaining = Math.max(600, duration - anim.currentTime);
    }
    if (bar) bar.style.animationPlayState = 'running';
    toast._dismissTimer = setTimeout(remove, remaining);
  };
  toast.addEventListener('mouseenter', pause);
  toast.addEventListener('mouseleave', resume);
  toast.addEventListener('focusin', pause);
  // FIX19-CONTENT: focus moving inside must not re-arm dismissal.
  toast.addEventListener('focusout', (event) => {
    if (!toast.contains(event.relatedTarget)) resume();
  });
}

/**
 * Reset timer on existing toast (for deduplication).
 */
function resetToastTimer(toast, duration) {
  // Clear the original dismiss timer — otherwise the toast vanishes early
  // while the progress bar refills.
  if (toast._dismissTimer) clearTimeout(toast._dismissTimer);
  const bar = toast.querySelector('.toast-bar');
  if (bar) {
    bar.style.animation = 'none';
    bar.offsetHeight; // force reflow
    bar.style.animation = `toastShrink ${duration}ms linear forwards`;
  }
  // Re-arm dismissal for the full duration. Reuse the same remove path:
  // dispatch through the close button so animation + map cleanup run.
  toast._dismissTimer = setTimeout(() => {
    toast.querySelector('.toast-close')?.click();
  }, duration);
}


/**
 * Show error toast (convenience).
 */
export function showError(message, title = '', duration) {
  showToast({ type: TOAST_TYPES.ERROR, title, message, duration });
}



/**
 * Initialize toast system (called on app bootstrap).
 */
export function initToasts() {
  // Container is in HTML, nothing to do
}