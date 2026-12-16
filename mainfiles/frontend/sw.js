/**
 * Sangam service worker — fresh-first (Phase 5), cheap revalidation
 * (P39-MOBILE).
 *
 * - API calls (/api/*): network-only, never cached.
 * - Static assets (css/js/fonts/icons/artwork): NETWORK-first so UI
 *   updates are visible after a normal reload — no stale pinning —
 *   but revalidation is conditional: the cached copy's ETag is sent
 *   back (X-Sangam-If-None-Match; the real header is forbidden
 *   in fetch and the browser strips it) and a 304 answer serves the cached bytes.
 *   Before P39-MOBILE this fetched with cache:'no-cache' and, on the
 *   phone/LAN path, every reload re-downloaded everything (measured
 *   in Chromium mobile emulation: warm reload = 93 requests, all
 *   200, ~2.35 MB decoded) even though the server had ETags ready.
 *   Now an unchanged reload costs one small 304 per asset and the
 *   same freshness guarantee: any changed file still comes fresh
 *   in the same load.
 * - Versioned cache; old caches purged on activate.
 */
const CACHE = 'sangam-v4';
const STATIC_PATTERNS = [
  /\/css\//, /\/js\//, /\/assets\//, /favicon\.ico$/,
];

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

async function freshFirst(request) {
  const cache = await caches.open(CACHE);
  const cached = await cache.match(request);
  const etag = cached && cached.headers.get('etag');
  const headers = new Headers(request.headers);
  // If-None-Match is a forbidden fetch header (the browser strips
  // it), so the ETag travels in a Sangam header the static server
  // reads as the conditional (frontend_static via lan_pairing/main).
  if (etag) headers.set('X-Sangam-If-None-Match', etag);
  const resp = await fetch(request.url, {
    method: 'GET',
    headers,
    credentials: 'same-origin',
    // Bypass the HTTP cache: freshness is decided by the ETag
    // exchange above, not by heuristic HTTP-cache freshness
    // (WB-STARTUP stale-module pinning).
    cache: 'no-store',
  });
  if (resp.status === 304 && cached) return cached;
  if (resp && resp.status === 200) {
    // Cache only successful same-origin responses (caller checked).
    await cache.put(request, resp.clone());
  }
  return resp;
}

self.addEventListener('fetch', (event) => {
  const { request } = event;
  if (request.method !== 'GET' || request.headers.has('range')) return;
  const url = new URL(request.url);

  // Never cache API traffic (also never fail offline on it)
  if (url.pathname.startsWith('/api/')) {
    event.respondWith(fetch(request, { cache: 'no-store' }));
    return;
  }

  const isStatic = STATIC_PATTERNS.some((re) => re.test(url.href)) ||
    url.origin === self.location.origin;

  if (isStatic && url.origin === self.location.origin) {
    event.respondWith(
      freshFirst(request).catch(() =>
        caches.match(request).then((cached) => cached || Response.error()))
    );
  }
  // Cross-origin / non-static: default browser behavior.
});
