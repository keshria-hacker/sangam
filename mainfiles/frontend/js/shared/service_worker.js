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
 *
 * Shell-version handshake (PROG-PREOWNER-04): the page carries
 * window.__sangamShell (index.html) and sw.js carries the same
 * SHELL_VERSION; the controlling worker is asked its version and
 * a mismatch — old worker under a new page, or a new worker
 * claiming an already-open old page — shows a plain reload banner
 * instead of quietly mixing old/new frontend files. Never an
 * auto-reload: a typed prompt must not be lost.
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

function askShellVersion(worker) {
  return new Promise((resolve) => {
    if (!worker) { resolve(null); return; }
    const channel = new MessageChannel();
    const timer = setTimeout(() => resolve(null), 1000);
    channel.port1.onmessage = (event) => {
      clearTimeout(timer);
      resolve(event.data && event.data.version || null);
    };
    try {
      worker.postMessage({ type: 'sangam-shell-version' },
        [channel.port2]);
    } catch { clearTimeout(timer); resolve(null); }
  });
}

function showShellUpdateBanner() {
  if (document.getElementById('sangamShellUpdate')) return;
  const bar = document.createElement('div');
  bar.id = 'sangamShellUpdate';
  bar.setAttribute('role', 'alert');
  bar.style.cssText = 'position:fixed;left:1rem;right:1rem;bottom:1rem;'
    + 'z-index:9998;background:#1C1A17;color:#F3EDE0;padding:1rem;'
    + 'border-radius:12px;font-family:sans-serif;line-height:1.5';
  bar.innerHTML = '<strong>Sangam was updated.</strong> '
    + 'This open page is still the older version, so parts may not '
    + 'match. Reload to use one clean version — finish or copy '
    + 'anything you have typed first. '
    + '<button type="button" data-shell-reload>Reload Sangam</button> '
    + '<button type="button" data-shell-dismiss>Not now</button>';
  bar.querySelector('[data-shell-reload]').addEventListener(
    'click', () => window.location.reload());
  bar.querySelector('[data-shell-dismiss]').addEventListener(
    'click', () => bar.remove());
  document.body.appendChild(bar);
}

async function checkShellHandshake() {
  const expected = window.__sangamShell;
  const controller = navigator.serviceWorker.controller;
  if (!expected || !controller) return;
  const version = await askShellVersion(controller);
  window.__sangamSwShellVersion = version;
  if (version === expected) {
    window.__sangamSwState = 'shell-match';
    document.getElementById('sangamShellUpdate')?.remove();
    return;
  }
  // A just-registered update may still be claiming this page;
  // give controllerchange a moment before warning.
  await new Promise((resolve) => setTimeout(resolve, 3000));
  const settled = await askShellVersion(
    navigator.serviceWorker.controller);
  window.__sangamSwShellVersion = settled;
  if (settled !== expected) {
    window.__sangamSwState = 'shell-mismatch';
    showShellUpdateBanner();
  } else {
    window.__sangamSwState = 'shell-match';
  }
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
  navigator.serviceWorker.addEventListener('controllerchange', () => {
    checkShellHandshake().catch(() => {});
  });
  navigator.serviceWorker.register('/sw.js')
    .then(() => checkShellHandshake())
    .catch((err) => {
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
