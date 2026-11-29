const FOLLOW_THRESHOLD_PX = 220;
const REENGAGE_THRESHOLD_PX = 60;
const SMOOTH_SCROLL_SETTLE_MS = 400;

export function createAutoscroll({ chatScroll, scrollBottomBtn, welcomeScreen }) {
  let following = true;
  let settling = false;
  let settleTimer = null;
  const listeners = new AbortController();
  const showingWelcome = () => welcomeScreen && !welcomeScreen.classList.contains('hidden');

  function distanceFromBottom() {
    return chatScroll.scrollHeight - chatScroll.scrollTop - chatScroll.clientHeight;
  }

  function updateJumpButton() {
    scrollBottomBtn?.classList.toggle('hidden', following || distanceFromBottom() < FOLLOW_THRESHOLD_PX);
  }

  function finishScroll() {
    settling = false;
    updateJumpButton();
  }

  function scrollToBottom(smooth = true) {
    if (showingWelcome()) return;
    if (smooth) {
      settling = true;
      clearTimeout(settleTimer);
      settleTimer = setTimeout(finishScroll, SMOOTH_SCROLL_SETTLE_MS);
    }
    chatScroll.scrollTo({ top: chatScroll.scrollHeight, behavior: smooth ? 'smooth' : 'auto' });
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
  }

  chatScroll.addEventListener('scroll', onScroll, { passive: true, signal: listeners.signal });
  scrollBottomBtn?.addEventListener('click', resumeFollow, { signal: listeners.signal });
  const resize = new ResizeObserver(() => {
    if (!chatScroll.clientHeight) return;
    if (following) scrollToBottom(false);
    updateJumpButton();
  });
  resize.observe(chatScroll);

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
    scrollToBottomIfNearBottom() {
      if (following && distanceFromBottom() < FOLLOW_THRESHOLD_PX) scrollToBottom(false);
    },
    resetFollow() {
      clearTimeout(settleTimer);
      settling = false;
      following = true;
      if (showingWelcome()) chatScroll.scrollTo({ top: 0, behavior: 'instant' });
      updateJumpButton();
    },
    dispose() {
      listeners.abort();
      resize.disconnect();
      clearTimeout(settleTimer);
    },
  };
}
