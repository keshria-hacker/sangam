import { $, createEl, addClass, removeClass, escapeHtml } from './utils.js';
import { TOAST_TYPES, TOAST_ICONS } from './constants.js';

const TOAST_CONTAINER_ID = 'toastContainer';
const VISIBLE_TOASTS = new Map(); // dedupKey -> toast element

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
  // One optional plain action (Undo); never steals focus.
  const hasAction = action && typeof action.label === 'string'
    && action.label.trim() && typeof action.run === 'function';
  duration ??= Math.min(12000, Math.max(hasAction ? 10000 : 4200,
    2500 + (title.length + message.length) * 45));
  if (!Number.isFinite(duration)) duration = 4200;
  document.dispatchEvent(new CustomEvent('sangam:toast', {
    detail: { type, title },
  }));
  const container = $(`#${TOAST_CONTAINER_ID}`);
  if (!container) {
    console.warn('Toast container not found');
    return;
  }

  // An action toast is never deduped into an older one.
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
    dataset: { dedup: dedupKey, testId: 'toast' },
    // Each toast announces once, on itself.
    role: (type === 'error' || type === 'warning') ? 'alert' : 'status',
  }, `
    <span class="toast-icon" aria-hidden="true"><i class="fa-solid ${TOAST_ICONS[type] || TOAST_ICONS.info}" aria-hidden="true"></i></span>
    <div class="toast-text">
      ${title ? `<strong>${escapeHtml(title)}</strong>` : ''}
      ${message ? `<span>${escapeHtml(message)}</span>` : ''}
    </div>
    ${hasAction ? `<button class="toast-action" type="button">${escapeHtml(action.label.trim())}</button>` : ''}
    <button class="toast-close" type="button" title="Dismiss notification" aria-label="Dismiss notification"><i class="fa-solid fa-xmark" aria-hidden="true"></i></button>
    <span class="toast-progress" aria-hidden="true" style="--toast-ms:${duration}ms"></span>
  `);

  // Hand focus back if dismissal removes the focused element.
  const returnFocus = document.activeElement;
  toast._returnFocus = returnFocus;
  container.appendChild(toast);
  VISIBLE_TOASTS.set(dedupKey, toast);

  const MAX_VISIBLE = 4;
  while (container.children.length > MAX_VISIBLE) {
    const oldest = container.firstElementChild;
    if (oldest?.dataset?.dedup) VISIBLE_TOASTS.delete(oldest.dataset.dedup);
    const evictHadFocus = oldest?.contains(document.activeElement);
    const evictReturn = oldest?._returnFocus;
    oldest?.remove();
    if (evictHadFocus && evictReturn?.isConnected
        && evictReturn !== document.body) {
      evictReturn.focus({ preventScroll: true });
    }
  }

  const remove = () => {
    // Leave the dedup map at once: the same message shown again
    // during the exit animation is a new toast (measured: it vanished).
    if (toast._leaving) return;
    toast._leaving = true;
    clearTimeout(toast._dismissTimer);
    if (VISIBLE_TOASTS.get(dedupKey) === toast) {
      VISIBLE_TOASTS.delete(dedupKey);
    }
    removeClass(toast, 'visible');
    addClass(toast, 'leaving');
    setTimeout(() => {
      const hadFocus = toast.contains(document.activeElement);
      toast.remove();
      if (hadFocus && returnFocus?.isConnected
          && returnFocus !== document.body) {
        returnFocus.focus({ preventScroll: true });
      }
    }, 180);
  };

  requestAnimationFrame(() => addClass(toast, 'visible'));

  toast.querySelector('.toast-close').addEventListener('click', remove);
  if (hasAction) {
    const actionBtn = toast.querySelector('.toast-action');
    actionBtn.addEventListener('click', async () => {
      if (actionBtn.disabled) return;
      actionBtn.disabled = true;
      try { await action.run(); } catch {
        // A failed Undo must say so, not vanish as an unhandled error.
        showToast({ type: 'error',
          title: `${action.label.trim()} did not work`,
          message: 'Try again.' });
      } finally { remove(); }
    });
  }
  // Dismiss timer on the element so dedup resets can re-arm it;
  // the countdown line pauses with hover/focus (CSS) like this timer.
  toast._remaining = duration;
  toast._startedAt = Date.now();
  toast._dismissTimer = setTimeout(remove, duration);
  // Hover/focus pauses dismissal; leaving re-arms the remainder.
  const pause = () => {
    if (toast._paused) return;
    toast._paused = true;
    clearTimeout(toast._dismissTimer);
    toast._remaining = Math.max(600,
      toast._remaining - (Date.now() - toast._startedAt));
  };
  const resume = () => {
    if (!toast._paused) return;
    toast._paused = false;
    clearTimeout(toast._dismissTimer);
    toast._startedAt = Date.now();
    toast._dismissTimer = setTimeout(remove, toast._remaining);
  };
  toast.addEventListener('mouseenter', pause);
  toast.addEventListener('mouseleave', resume);
  toast.addEventListener('focusin', pause);
  // FIX19-CONTENT: focus moving inside must not re-arm dismissal.
  toast.addEventListener('focusout', (event) => {
    if (!toast.contains(event.relatedTarget)) resume();
  });
}

function resetToastTimer(toast, duration) {
  if (toast._dismissTimer) clearTimeout(toast._dismissTimer);
  const bar = toast.querySelector('.toast-progress');
  if (bar) { // restart the countdown line with the new duration
    bar.style.setProperty('--toast-ms', `${duration}ms`);
    bar.style.animation = 'none'; void bar.offsetWidth; bar.style.animation = '';
  }
  toast._remaining = duration;
  toast._startedAt = Date.now();
  clearTimeout(toast._dismissTimer);
  // Pause wins over a dedup refresh (the CSS countdown is paused;
  // measured: the timer dismissed it under the pointer). Resume
  // re-arms from _remaining; otherwise re-arm via the close button.
  if (!toast._paused) {
    toast._dismissTimer = setTimeout(() => {
      toast.querySelector('.toast-close')?.click();
    }, duration);
  }
}


export function showError(message, title = '', duration) {
  showToast({ type: TOAST_TYPES.ERROR, title, message, duration });
}



export function initToasts() {
  // Container is in HTML, nothing to do
}