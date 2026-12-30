import { $, createEl, addClass, removeClass, escapeHtml } from './utils.js';
import { TOAST_TYPES, TOAST_ICONS } from './constants.js';

const VISIBLE_TOASTS = new Map();

// FIX19/RT-E/RY-E: raw codes/HTTP/runtime wording never reach the person in any toast.
function plainToastText(value) {
  const text = (value instanceof Error ? value.message
    : String(value ?? '')).replace(/^\w+Error:\s*/, '');
  const t = text.trim();
  // Plain sentence + stuck-on codes: keep the sentence.
  const stuck = t.match(/^(.+[.!:])\s*[a-z]\w*(_\w+)+\.?$/);
  if (stuck?.[1].includes(' ')) return stuck[1].replace(/:$/, '.');
  return /^(?:HTTP \d{3}\b|\d{3} (?:Bad|Unauthorized|Forbidden|Not|Conflict|Unprocessable|Too|Internal|Service|Gateway|Method|Payload)|[A-Za-z]\w*(_\w+)+(:.*)?$|(?:Internal [Ss]erver [Ee]rror|Request validation failed|Failed to fetch|undefined|null|NaN)$|Cannot (?:read|set|access)|\w+ is not (?:a function|defined)|Unexpected (?:token|end)|Failed to (?:fetch|load|execute)|Load failed|NetworkError|The (?:operation was|user) aborted|signal is aborted|QuotaExceeded|\[object |\{)/.test(t)
    || /status code \d{3}|traceback|errno|SQLITE|ECONNREFUSED|\.py:\d+/i.test(t)
    ? 'Something went wrong in Sangam. Try again.' : text;
}

export function showToast({ type = 'info', title = '', message = '', duration, action }) {
  title = plainToastText(title);
  message = plainToastText(message);
  // Optional action (Undo); never steals focus.
  const hasAction = action && typeof action.label === 'string'
    && action.label.trim() && typeof action.run === 'function';
  duration ??= Math.min(12000, Math.max(hasAction ? 10000 : 4200,
    2500 + (title.length + message.length) * 45));
  if (!Number.isFinite(duration)) duration = 4200;
  document.dispatchEvent(new CustomEvent('sangam:toast', {
    detail: { type, title },
  }));
  const container = $('#toastContainer');
  if (!container) {
    console.warn('Toast container not found');
    return;
  }

  const dedupKey = `${type}:${title}:${message}`;
  if (!hasAction && VISIBLE_TOASTS.has(dedupKey)) {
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
    // Leave dedup at once: a repeat during exit is a new toast.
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
        showToast({ type: 'error',
          title: `${action.label.trim()} did not work`,
          message: 'Try again.' });
      } finally { remove(); }
    });
  }
  // Countdown line pauses with hover/focus, like this timer.
  toast._remaining = duration;
  toast._startedAt = Date.now();
  toast._dismissTimer = setTimeout(remove, duration);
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
  if (bar) {
    bar.style.setProperty('--toast-ms', `${duration}ms`);
    bar.style.animation = 'none'; void bar.offsetWidth; bar.style.animation = '';
  }
  toast._remaining = duration;
  toast._startedAt = Date.now();
  clearTimeout(toast._dismissTimer);
  // Pause wins over a dedup refresh; resume re-arms _remaining.
  if (!toast._paused) {
    toast._dismissTimer = setTimeout(() => {
      toast.querySelector('.toast-close')?.click();
    }, duration);
  }
}

export function showError(message, title = '', duration) {
  showToast({ type: TOAST_TYPES.ERROR, title, message, duration });
}

