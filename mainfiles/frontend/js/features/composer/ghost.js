/**
 * Ghost Tab completion (P7-11b): pause-triggered continuation from
 * POST /composer/complete (system model, heuristic fallback labelled
 * server-side), shown as ghost text after the draft; Tab accepts,
 * Esc/typing dismisses. Off unless promptAutocomplete is enabled —
 * the server enforces the same gate (cost guard).
 */
import { apiPost } from '../../shared/http.js';
import { getSetting } from '../../shared/settings_store.js';
import { replaceTextareaRange } from '../../shared/utils.js';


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
    seq += 1; // FIX9-CHAT: an in-flight reply must not resurrect it
    overlay.remove(); clearTimeout(timer); delete textarea.dataset.ghostInit;
  }, { once: true });

  function show() {
    if (!ghost) { overlay.textContent = ''; overlay.hidden = true; return; }
    // Mirror the textarea box so the ghost sits after the draft text.
    const style = getComputedStyle(textarea);
    overlay.style.left = `${textarea.offsetLeft}px`;
    overlay.style.top = `${textarea.offsetTop}px`;
    overlay.style.width = `${textarea.offsetWidth}px`;
    overlay.style.height = `${textarea.offsetHeight}px`;
    overlay.style.font = style.font;
    overlay.style.padding = style.padding;
    overlay.style.lineHeight = style.lineHeight;
    // FIX7-CHAT: mirror the textarea scroll, or a long draft shows
    // the ghost lines away from the caret.
    overlay.scrollTop = textarea.scrollTop;
    overlay.hidden = false;
    overlay.textContent = '';
    const typed = document.createElement('span');
    typed.style.visibility = 'hidden';
    typed.textContent = textarea.value;
    const rest = document.createElement('span');
    rest.textContent = ghost;
    overlay.append(typed, rest);
  }
  // FIX9-CHAT: clearing also cancels the pending timer and
  // stales any in-flight request — Escape/blur before the ghost
  // appeared used to let it pop up anyway 650 ms later.
  function clear() {
    ghost = '';
    clearTimeout(timer);
    timer = null;
    seq += 1;
    show();
  }

  textarea.addEventListener('input', () => {
    clear();
    clearTimeout(timer);
    seq += 1; // FIX7-CHAT: any edit stales an in-flight request
    if (getSetting('promptAutocomplete') !== true) return;
    const draft = textarea.value;
    if (draft.trim().length < 4) return;
    const mine = ++seq;
    timer = setTimeout(async () => {
      try {
        const res = await apiPost('/composer/complete',
          { draft, model: getModel?.() || null });
        const data = await res.json();
        // FIX7-CHAT: turning autocomplete off mid-request must not
        // still show the ghost.
        if (mine !== seq || textarea.value !== draft
            || getSetting('promptAutocomplete') !== true) return; // stale
        ghost = typeof data?.completion === 'string' ? data.completion : '';
        show();
      } catch { /* no ghost is fine */ }
    }, 650);
  }, { signal });

  textarea.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && timer && !ghost
        && !e.isComposing && e.keyCode !== 229) {
      // FIX9-CHAT: cancel the pending ghost, but let Escape keep
      // its other job (stopping a reply) — no preventDefault.
      clear();
      return;
    }
    if (!ghost || e.isComposing || e.keyCode === 229) return;
    // FIX40-A: only plain Tab accepts. Shift+Tab is focus-back
    // (FIX39-A menu rule) — it spliced the ghost into the draft
    // and kept focus instead of moving to the previous control.
    if (e.key === 'Tab' && !e.shiftKey && !e.ctrlKey && !e.metaKey
        && !e.altKey) {
      // FIX2-CHAT: the ghost completes the END of the draft; with
      // the caret elsewhere (or a selection) Tab keeps its normal
      // job instead of splicing the completion mid-text.
      if (textarea.selectionStart !== textarea.value.length
          || textarea.selectionEnd !== textarea.value.length) return;
      e.preventDefault(); e.stopImmediatePropagation();
      const pos = textarea.selectionStart ?? textarea.value.length;
      replaceTextareaRange(textarea, pos, pos, ghost);
      clear();
      textarea.dispatchEvent(new Event('input', { bubbles: true }));
    } else if (e.key === 'Escape') {
      // Dismissing the ghost must not also stop a running reply.
      e.preventDefault(); e.stopImmediatePropagation(); clear();
    }
  }, { capture: true, signal });
  textarea.addEventListener('blur', clear, { signal });
}
