/**
 * Service-worker setup (SWARM-A hang fix), lazy-loaded after sign-in
 * so it costs zero first-load bytes.
 *
 * Desktop (pywebview shell) must NOT have a service worker: the
 * shell serves the same local backend every launch, so offline
 * caching buys nothing, and a returning-user registration put
 * Cache Storage on the critical path of every asset — the white
 * "not responding" first paint. On desktop we therefore never
 * register, and one-time remove any registration + caches an
 * earlier build left in the WebView2 profile. (Unregistering does
 * not stop the worker controlling the current page; it is gone
 * from the next launch, and the current sw.js no longer blocks
 * responses on cache writes meanwhile.)
 *
 * Web keeps the PWA worker, registered at idle: it is never needed
 * for first paint, and deferring the decision also lets the
 * desktop title-bar markers land before we judge — pywebview
 * injects its API / the shell injects #sangam-titlebar after load,
 * so an instant check could mistake desktop for web and register.
 */

function isDesktopShell() {
  return document.documentElement.classList.contains('sangam-desktop')
    || Boolean(document.getElementById('sangam-titlebar'))
    || Boolean(window.pywebview);
}

async function removeServiceWorker() {
  const registrations = await navigator.serviceWorker.getRegistrations();
  await Promise.all(registrations.map((r) => r.unregister()));
  if (window.caches) {
    const keys = await caches.keys();
    await Promise.all(keys.map((k) => caches.delete(k)));
  }
  window.__sangamSwState = 'desktop-removed';
}

function setup() {
  if (!('serviceWorker' in navigator)) {
    window.__sangamSwError = 'service workers unsupported in this browser';
    return;
  }
  if (isDesktopShell()) {
    removeServiceWorker().catch(() => { /* next launch retries */ });
    return;
  }
  // Failure is recorded (Devices diagnostics reads it) instead of
  // swallowed — over LAN HTTP there is no secure context, so
  // registration legitimately fails there.
  navigator.serviceWorker.register('/sw.js').catch((err) => {
    window.__sangamSwError = String(err && err.message || err);
  });
}

export function initServiceWorker() {
  if (window.requestIdleCallback) {
    window.requestIdleCallback(setup, { timeout: 2000 });
  } else {
    setTimeout(setup, 800);
  }
}
