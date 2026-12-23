/**
 * Sangam service worker — fresh-first (Phase 5), cheap revalidation
 * (P39-MOBILE), never on the critical path (SWARM-A hang fix).
 *
 * - API calls (/api/*): not intercepted at all. The old worker
 *   respondWith(fetch(...)) put a service-worker hop in front of
 *   every API call, including streaming chat; the browser default
 *   is identical minus the hop.
 * - Static assets (css/js/assets) and the app-shell navigation
 *   ('/' only): NETWORK-first so UI updates are visible after a
 *   normal reload — no stale pinning — but revalidation is
 *   conditional: the cached copy's ETag is sent back
 *   (X-Sangam-If-None-Match; the real If-None-Match header is
 *   forbidden in fetch and the browser strips it) and a 304 answer
 *   serves the cached bytes.
 * - Nothing else is intercepted. The old isStatic test had a
 *   same-origin tautology that routed every same-origin GET
 *   (downloads, pair page, exports) through freshFirst.
 * - The response never waits for the cache write: cache.put runs
 *   under waitUntil after the response is returned. The old
 *   Awaiting cache.put stalled every returning-user asset on
 *   Cache Storage, which on the desktop WebView2 profile could
 *   hang the whole first paint behind a white screen.
 * - When a cached copy exists, the network wait is bounded
 *   (FETCH_TIMEOUT_MS): a slow/hung backend serves the cached
 *   bytes and the fetch finishes in the background to refresh
 *   the cache. With no cached copy there is nothing to fall back
 *   to, so the fetch is awaited unbounded (first load).
 * - Versioned cache (SHELL_VERSION, handshaken with the page —
 *   see js/shared/service_worker.js); old caches purged on
 *   activate. The cache name carries the shell version so a
 *   cached fallback can never mix an old shell with new modules:
 *   bump SHELL_VERSION with any shell change, in step with
 *   window.__sangamShell in index.html (a test pins the pair).
 * - Desktop (pywebview) never registers this worker and removes
 *   any existing registration — see js/shared/service_worker.js.
 */
const SHELL_VERSION = '20261223a';
const CACHE = 'sangam-shell-' + SHELL_VERSION;
const STATIC_PATTERNS = [
  /\/css\//, /\/js\//, /\/assets\//,
];
const FETCH_TIMEOUT_MS = 3000;
// P51B76-D: Cache Storage itself can hang (corrupt/locked WebView2
// profile); caches.open/match were awaited unbounded, so the worker
// never responded even though the network was fine — white screen.
const CACHE_TIMEOUT_MS = 1500;

self.addEventListener('install', (event) => {
  // Skip waiting so updates apply promptly
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k)))
    ).then(() => self.clients.claim())
  );
});

async function cacheLookup(request) {
  try {
    const cache = await caches.open(CACHE);
    const cached = await cache.match(request);
    return { cache, cached };
  } catch (err) {
    return { cache: null, cached: null };
  }
}

async function freshFirst(request, keepAlive) {
  const lookup = await Promise.race([
    cacheLookup(request),
    new Promise((resolve) => setTimeout(() => resolve(null), CACHE_TIMEOUT_MS)),
  ]);
  const cache = lookup ? lookup.cache : null;
  const cached = lookup ? lookup.cached : null;
  const etag = cached && cached.headers.get('etag');
  const headers = new Headers(request.headers);
  // If-None-Match is a forbidden fetch header (the browser strips
  // it), so the ETag travels in a Sangam header the static server
  // reads as the conditional (frontend_static via lan_pairing/main).
  if (etag) headers.set('X-Sangam-If-None-Match', etag);
  const fetchPromise = fetch(request.url, {
    method: 'GET',
    headers,
    credentials: 'same-origin',
    // Bypass the HTTP cache: freshness is decided by the ETag
    // exchange above, not by heuristic HTTP-cache freshness
    // (WB-STARTUP stale-module pinning).
    cache: 'no-store',
  });
  // Cache only successful responses, after the caller has the
  // response — never awaited on the response path.
  const storeInBackground = (resp) => {
    if (cache && resp && resp.status === 200) {
      keepAlive(cache.put(request, resp.clone()).catch(() => {}));
    }
  };
  if (!cached) {
    const resp = await fetchPromise;
    storeInBackground(resp);
    return resp;
  }
  const winner = await Promise.race([
    fetchPromise.then((resp) => ({ resp }), (err) => ({ err })),
    new Promise((resolve) => setTimeout(() => resolve(null), FETCH_TIMEOUT_MS)),
  ]);
  if (!winner) {
    // Network too slow: serve cached now, refresh cache when the
    // fetch eventually lands (304 = already fresh, nothing to do).
    keepAlive(fetchPromise.then((resp) => {
      if (cache && resp && resp.status === 200) return cache.put(request, resp.clone());
      return null;
    }).catch(() => {}));
    return cached;
  }
  if (winner.err) return cached;
  const resp = winner.resp;
  if (resp.status === 304) return cached;
  storeInBackground(resp);
  return resp;
}

// Version handshake: the page asks its controlling worker which
// shell it serves; a mismatch (old worker, new page — or the
// reverse after an update claims an open page) makes the page
// offer a reload instead of quietly mixing old/new frontend.
self.addEventListener('message', (event) => {
  if (event.data && event.data.type === 'sangam-shell-version'
      && event.ports && event.ports[0]) {
    event.ports[0].postMessage(
      { type: 'sangam-shell-version', version: SHELL_VERSION });
  }
});

function stampShellVersion(resp) {
  if (!resp || resp.status === 304 || resp.type === 'opaque') return resp;
  try {
    const headers = new Headers(resp.headers);
    headers.set('X-Sangam-Shell-Version', SHELL_VERSION);
    return new Response(resp.body, {
      status: resp.status, statusText: resp.statusText, headers,
    });
  } catch { return resp; }  // stamping must never break serving
}

self.addEventListener('fetch', (event) => {
  const { request } = event;
  if (request.method !== 'GET' || request.headers.has('range')) return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  // Never intercept API traffic (streaming included).
  if (url.pathname.startsWith('/api/')) return;

  const isStatic = STATIC_PATTERNS.some((re) => re.test(url.pathname));
  const isAppShell = request.mode === 'navigate'
    && (url.pathname === '/' || url.pathname === '/index.html');
  if (!isStatic && !isAppShell) return;

  // waitUntil must be registered while the event is being
  // dispatched; the deferred settles when the background cache
  // work (if any) finishes, or as soon as the response is ready
  // when there is none.
  let settleBackground;
  const background = new Promise((resolve) => { settleBackground = resolve; });
  event.waitUntil(background);
  let backgroundKept = false;
  const keepAlive = (promise) => {
    backgroundKept = true;
    promise.then(settleBackground, settleBackground);
  };
  event.respondWith(
    freshFirst(request, keepAlive).then(stampShellVersion)
      .catch(() => caches.match(request)
        .then((cached) => cached || Response.error()))
      .finally(() => { if (!backgroundKept) settleBackground(); })
  );
});
