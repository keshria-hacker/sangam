/** Non-modal desktop panels. Hover never changes the saved startup preference. */
import { getSetting, getSettingsAccount } from '../../shared/settings_store.js';

export function initDesktopPanels({ appShell, sidebar, sidebarToggle }, revealChats, transientChats) {
  const strip = document.getElementById('tabStrip');
  const toggle = document.getElementById('artifactsToggle');
  const drawer = document.getElementById('artifactsDrawer');
  if (!strip || !drawer || !toggle) return;
  const desktop = matchMedia('(min-width:901px)');
  const chatsOpen = () => sidebarToggle.getAttribute('aria-expanded') === 'true';
  let lifetime;
  let timer, pending, entered;
  let auto = getSetting('sidebarHover') !== false;
  new ResizeObserver(() => {
    appShell.style.setProperty('--tabs-height', `${strip.offsetHeight}px`);
  }).observe(strip);

  function cancel() {
    clearTimeout(timer);
    pending = null;
  }

  function hideArtifacts(restore = false) {
    cancel();
    if (entered === drawer) entered = null;
    lifetime?.abort();
    lifetime = null;
    drawer.hidden = true;
    drawer.replaceChildren();
    toggle.setAttribute('aria-expanded', 'false');
    toggle.title = 'Open artifacts';
    toggle.setAttribute('aria-label', toggle.title);
    if (restore) toggle.focus();
  }

  async function showArtifacts(keyboard = false, html) {
    if (!desktop.matches || !drawer.hidden) return;
    const controller = new AbortController();
    lifetime = controller;
    const { signal } = controller;
    getSettingsAccount()?.signal.addEventListener('abort', () => hideArtifacts(), { once: true, signal });
    toggle.setAttribute('aria-expanded', 'true');
    toggle.title = 'Close artifacts';
    toggle.setAttribute('aria-label', toggle.title);
    drawer.hidden = false;
    drawer.textContent = 'Loading artifacts…';
    try {
      const { mountArtifactsDrawer } = await import('./artifacts_drawer.js');
      if (signal.aborted) return;
      mountArtifactsDrawer(drawer, signal, () => hideArtifacts(true), html);
      if (keyboard && document.activeElement === toggle) drawer.querySelector('button')?.focus();
    } catch {
      if (!signal.aborted) drawer.textContent = 'Could not load artifacts. Close and reopen to retry.';
    }
  }

  appShell.addEventListener('sangam:preview-html', event => {
    if (typeof event.detail !== 'string' || !desktop.matches) return;
    hideArtifacts();
    void showArtifacts(false, event.detail);
  });
  toggle.addEventListener('click', event => {
    cancel();
    if (drawer.hidden) void showArtifacts(event.detail === 0);
    else hideArtifacts(true);
  });
  for (const control of [toggle, drawer]) control.addEventListener('keydown', event => {
    if (!drawer.hidden && event.key === 'Escape' && !event.defaultPrevented && !event.isComposing) {
      event.preventDefault();
      event.stopPropagation();
      hideArtifacts(true);
    }
  });

  function reset() {
    entered = null;
    if (!drawer.hidden && drawer.contains(document.activeElement)) toggle.focus();
    hideArtifacts();
  }
  desktop.addEventListener('change', reset);
  document.addEventListener('sangam:tab-changed', reset);
  document.addEventListener('sangam:settings-changed', event => {
    if (!['*', 'sidebarHover'].includes(event.detail?.key)) return;
    auto = getSetting('sidebarHover') !== false;
    cancel();
    entered = null;
  });

  function busy(panel) {
    return panel.classList.contains('is-resizing')
      || panel.querySelector('input:focus, textarea:focus, [contenteditable]:focus, :focus-visible, [aria-haspopup][aria-expanded="true"]');
  }
  function schedule(panel, open) {
    if (pending === panel) return;
    cancel();
    pending = panel;
    timer = setTimeout(() => {
      pending = null;
      if (appShell.inert || !desktop.matches || !auto) return;
      if (!open && busy(panel)) return;
      if (open && entered && panel !== entered && !busy(entered)) {
        if (entered === sidebar) revealChats(false);
        else hideArtifacts();
      }
      if (panel === sidebar) revealChats(open);
      else if (open) void showArtifacts();
      else hideArtifacts();
      entered = open ? panel : null;
    }, open ? 150 : 220);
  }

  // Listen passively instead of putting invisible hit targets over scrollbars.
  appShell.addEventListener('pointermove', event => {
    if (!auto || !desktop.matches || event.pointerType !== 'mouse' || event.buttons) return;
    const target = event.target;
    if (sidebar.contains(target) || drawer.contains(target)) {
      entered = sidebar.contains(target) ? sidebar : drawer;
      cancel();
      return;
    }
    if (!target.closest('.workspace-content, .approval-strip')) return cancel();
    const x = document.documentElement.dir === 'rtl' ? innerWidth - event.clientX : event.clientX;
    if (x <= 6 && !chatsOpen()) return schedule(sidebar, true);
    if (x >= innerWidth - 6 && drawer.hidden) return schedule(drawer, true);
    if (entered) return schedule(entered, false);
    cancel();
  }, { passive: true });
  appShell.addEventListener('pointerleave', cancel);
  appShell.addEventListener('pointerdown', cancel, true);
  window.addEventListener('blur', cancel);

  // A click or keyboard navigation back to the workspace also dismisses
  // transient panels. Do not intercept the original gesture.
  function resume(event) {
    if (!desktop.matches || !event.target.closest('.workspace-content')) return;
    cancel();
    if (!drawer.hidden) hideArtifacts();
    if (chatsOpen() && (entered === sidebar || transientChats())) revealChats(false);
    entered = null;
  }
  appShell.addEventListener('pointerdown', resume);
  appShell.addEventListener('focusin', resume);
}
