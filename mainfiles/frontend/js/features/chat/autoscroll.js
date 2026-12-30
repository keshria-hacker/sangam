const FOLLOW_THRESHOLD_PX = 220;
const REENGAGE_THRESHOLD_PX = 60;
const SMOOTH_SCROLL_SETTLE_MS = 400;

import { prefersReducedMotion } from '../../shared/utils.js';
import { getSetting } from '../../shared/settings_store.js';

export function createAutoscroll({ chatScroll, scrollBottomBtn, welcomeScreen }) {
  let following = true;
  let newBelow = false;
  let settling = false;
  let settleTimer = null;
  const listeners = new AbortController();
  const showingWelcome = () => welcomeScreen && !welcomeScreen.classList.contains('hidden');

  function distanceFromBottom() {
    return chatScroll.scrollHeight - chatScroll.scrollTop - chatScroll.clientHeight;
  }

  function updateJumpButton() {
    // P50-UI43: auto-scroll off must still mark new text below.
    const pinned = following && getSetting('autoScrollResponses') !== false;
    if (pinned || distanceFromBottom() < REENGAGE_THRESHOLD_PX) newBelow = false;
    scrollBottomBtn?.classList.toggle('hidden', pinned || distanceFromBottom() < FOLLOW_THRESHOLD_PX);
    // P49-UI42: scrolled up reading while a reply streams in, the
    // plain arrow said nothing about the new text below.
    if (scrollBottomBtn) {
      if (newBelow) scrollBottomBtn.dataset.newBelow = '';
      else delete scrollBottomBtn.dataset.newBelow;
      scrollBottomBtn.setAttribute('aria-label',
        newBelow ? 'New reply below — scroll to latest' : 'Scroll to latest');
      scrollBottomBtn.title = newBelow ? 'New reply below' : 'Scroll to latest';
    }
  }

  function finishScroll() {
    settling = false;
    updateJumpButton();
  }

  function scrollToBottom(smooth = true) {
    if (showingWelcome()) return;
    // SG-0033: a JS scrollTo({ behavior: 'smooth' }) is NOT covered by the
    // CSS prefers-reduced-motion guard, so downgrade to an instant jump
    // when reduced motion is requested (OS preference or the in-app
    // data-reduce-motion setting) — same pattern as the trio batch's
    // scrollIntoView sites. This is the single choke point: every chat
    // scrollToBottom(true) caller (send, typing node, clarify, error,
    // agent steps) flows through here. The per-token streaming path
    // already passes smooth=false via scrollToBottomIfNearBottom.
    // Downgrading also skips the settle window, so a user scroll-up
    // during a generation start is honoured immediately instead of
    // being ignored for SMOOTH_SCROLL_SETTLE_MS.
    const effectiveSmooth = smooth && !prefersReducedMotion();
    if (effectiveSmooth) {
      settling = true;
      clearTimeout(settleTimer);
      settleTimer = setTimeout(finishScroll, SMOOTH_SCROLL_SETTLE_MS);
    }
    chatScroll.scrollTo({ top: chatScroll.scrollHeight, behavior: effectiveSmooth ? 'smooth' : 'auto' });
  }

  function onScroll() {
    if (settling || !chatScroll.clientHeight) return;
    const distance = distanceFromBottom();
    // Different thresholds prevent trackpad momentum from flipping follow mode repeatedly.
    if (following && distance > FOLLOW_THRESHOLD_PX) following = false;
    else if (!following && distance < REENGAGE_THRESHOLD_PX) following = true;
    updateJumpButton();
  }

  function resumeFollow() {
    following = true;
    clearTimeout(settleTimer);
    scrollToBottom(false);
    finishScroll();
    // FIX27-A: hiding the focused jump button dropped keyboard
    // focus to <body>; land in the composer instead.
    if (document.activeElement === scrollBottomBtn
        || !document.activeElement || document.activeElement === document.body) {
      chatScroll.parentElement?.querySelector(
        '[data-chat-field="messageInput"], #messageInput')?.focus();
    }
  }

  chatScroll.addEventListener('scroll', onScroll, { passive: true, signal: listeners.signal });
  scrollBottomBtn?.addEventListener('click', resumeFollow, { signal: listeners.signal });
  const resize = new ResizeObserver(() => {
    if (!chatScroll.clientHeight) return;
    // FIX5-CHAT-VOICE: a composer growing (multiline draft) shrinks
    // this viewport — only re-pin when the reader was actually at
    // the bottom, never yank someone reading history near it.
    if (following && distanceFromBottom() < FOLLOW_THRESHOLD_PX) {
      scrollToBottom(false);
    }
    updateJumpButton();
  });
  resize.observe(chatScroll);
  // FIX12-CHATBOX: the jump button floats above the composer, not on
  // it. Its resting bottom tracks the composer-wrap height (chips,
  // follow-ups and multiline drafts all grow it).
  const composerWrap = chatScroll.parentElement?.querySelector('.composer-wrap');
  const placeJumpButton = () => {
    if (scrollBottomBtn && composerWrap) {
      scrollBottomBtn.style.bottom = `${composerWrap.offsetHeight + 12}px`;
    }
  };
  const composerResize = composerWrap ? new ResizeObserver(placeJumpButton) : null;
  if (composerWrap) composerResize.observe(composerWrap);
  placeJumpButton();

  return {
    scrollToBottom,
    capture() {
      if (chatScroll.clientHeight) return { top: chatScroll.scrollTop, following };
    },
    restore(position) {
      clearTimeout(settleTimer);
      following = position?.following ?? true;
      if (following) scrollToBottom(false);
      else chatScroll.scrollTop = position.top;
      finishScroll();
    },
    noteNewContent() {
      if ((!following || getSetting('autoScrollResponses') === false)
          && distanceFromBottom() >= FOLLOW_THRESHOLD_PX) {
        newBelow = true;
        updateJumpButton();
      }
    },
    scrollToBottomIfNearBottom() {
      if (getSetting('autoScrollResponses') === false) return; // P7-11b toggle
      if (following && distanceFromBottom() < FOLLOW_THRESHOLD_PX) scrollToBottom(false);
    },
    resetFollow() {
      newBelow = false;
      clearTimeout(settleTimer);
      settling = false;
      following = true;
      if (showingWelcome()) chatScroll.scrollTo({ top: 0, behavior: 'instant' });
      updateJumpButton();
    },
    dispose() {
      listeners.abort();
      resize.disconnect();
      composerResize?.disconnect();
      clearTimeout(settleTimer);
    },
  };
}
