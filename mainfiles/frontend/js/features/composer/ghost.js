/**
 * Ghost Tab completion (P7-11b): pause-triggered continuation from
 * POST /composer/complete (system model, heuristic fallback labelled
 * server-side), shown as ghost text after the draft; Tab accepts,
 * Esc/typing dismisses. Off unless promptAutocomplete is enabled —
 * the server enforces the same gate (cost guard).
 */
import { apiPost } from '../../shared/http.js';
import { getSetting } from '../../shared/settings_store.js';


export function initGhostCompletion(textarea, signal, { getModel } = {}) {
  if (!textarea?.isConnected || signal?.aborted || textarea.dataset.ghostInit === '1') return;
  textarea.dataset.ghostInit = '1';
  let ghost = '';
  let timer = null;
  let seq = 0;

  const overlay = document.createElement('div');
  overlay.className = 'ghost-completion';
  overlay.setAttribute('aria-hidden', 'true');
  const composer = textarea.closest('.composer') || textarea.parentElement;
  composer.appendChild(overlay);
  signal?.addEventListener('abort', () => {
    overlay.remove(); clearTimeout(timer); delete textarea.dataset.ghostInit;
  }, { once: true });

  function show() {
    if (!ghost) { overlay.textContent = ''; overlay.hidden = true; return; }
    // Mirror the textarea box so the ghost sits after the draft text.
    const style = getComputedStyle(textarea);
    overlay.style.left = `${textarea.offsetLeft}px`;
    overlay.style.top = `${textarea.offsetTop}px`;
    overlay.style.width = `${textarea.offsetWidth}px`;
    overlay.style.font = style.font;
    overlay.style.padding = style.padding;
    overlay.style.lineHeight = style.lineHeight;
    overlay.hidden = false;
    overlay.textContent = '';
    const typed = document.createElement('span');
    typed.style.visibility = 'hidden';
    typed.textContent = textarea.value;
    const rest = document.createElement('span');
    rest.textContent = ghost;
    overlay.append(typed, rest);
  }
  function clear() { ghost = ''; show(); }

  textarea.addEventListener('input', () => {
    clear();
    clearTimeout(timer);
    if (getSetting('promptAutocomplete') !== true) return;
    const draft = textarea.value;
    if (draft.trim().length < 4) return;
    const mine = ++seq;
    timer = setTimeout(async () => {
      try {
        const res = await apiPost('/composer/complete',
          { draft, model: getModel?.() || null });
        const data = await res.json();
        if (mine !== seq || textarea.value !== draft) return; // stale
        ghost = String(data.completion || '');
        show();
      } catch { /* no ghost is fine */ }
    }, 650);
  }, { signal });

  textarea.addEventListener('keydown', (e) => {
    if (!ghost || e.isComposing || e.keyCode === 229) return;
    if (e.key === 'Tab') {
      // FIX2-CHAT: the ghost completes the END of the draft; with
      // the caret elsewhere (or a selection) Tab keeps its normal
      // job instead of splicing the completion mid-text.
      if (textarea.selectionStart !== textarea.value.length
          || textarea.selectionEnd !== textarea.value.length) return;
      e.preventDefault(); e.stopImmediatePropagation();
      const pos = textarea.selectionStart ?? textarea.value.length;
      textarea.value = textarea.value.slice(0, pos) + ghost
        + textarea.value.slice(pos);
      const next = pos + ghost.length;
      textarea.setSelectionRange(next, next);
      clear();
      textarea.dispatchEvent(new Event('input', { bubbles: true }));
    } else if (e.key === 'Escape') {
      // Dismissing the ghost must not also stop a running reply.
      e.preventDefault(); e.stopImmediatePropagation(); clear();
    }
  }, { capture: true, signal });
  textarea.addEventListener('blur', clear, { signal });
}
