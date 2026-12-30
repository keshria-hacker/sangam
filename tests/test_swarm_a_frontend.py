"""SWARM-A frontend first-paint/hang fixes.

1. sw.js: response never waits on cache.put; bounded network wait
   when a cached copy exists; the isStatic tautology is gone
   (API/downloads/pair page are not intercepted).
2. Desktop never registers the SW and removes an existing
   registration + caches (lazy module, zero first-load bytes).
3. appearance.js resize: rAF-coalesced, width-only, i18n skipped
   when language+overrides unchanged; one full-doc i18n scan max.
4. surfaces.css flip moved out of pre-auth init() to after
   sign-in at idle / first interaction.
"""
import json
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FRONTEND / rel).read_text(encoding="utf-8")


# ---------------------------------------------------------------- sw.js

def test_sw_no_tautology_no_api_intercept():
    sw = _read("sw.js")
    assert "|| url.origin === self.location.origin" not in sw
    assert "url.pathname.startsWith('/api/')) return;" in sw
    assert "await cache.put" not in sw
    assert "FETCH_TIMEOUT_MS" in sw
    # Pinned behaviour kept: conditional revalidation, cache name.
    assert "X-Sangam-If-None-Match" in sw
    assert "resp.status === 304" in sw
    assert "const CACHE = 'sangam-shell-' + SHELL_VERSION;" in sw
    assert "headers.has('range')" in sw


_SW_HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const code = fs.readFileSync(process.argv[2], 'utf8');
const scenario = process.argv[3];

function makeResponse(status, body) {
  return {
    status, body,
    headers: { get: (n) => (n === 'etag' ? '"v1"' : null) },
    clone() { return makeResponse(status, body); },
  };
}

async function run() {
  const listeners = {};
  let putCalled = false;
  let putResolve;
  const cachedResp = makeResponse(200, 'cached');
  const freshResp = makeResponse(200, 'fresh');
  const store = new Map();
  if (scenario !== 'no-cache') store.set('req', cachedResp);
  const cache = {
    match: async () => store.get('req') || undefined,
    put: () => { putCalled = true; return new Promise((r) => { putResolve = r; }); },
  };
  const sandbox = {
    console, URL, Headers, Promise, setTimeout,
    Response: { error: () => makeResponse(0, 'error') },
    caches: {
      open: async () => cache,
      match: async () => store.get('req'),
      keys: async () => [], delete: async () => true,
    },
    fetch: scenario === 'slow'
      ? () => new Promise(() => {})               // hung backend
      : async () => freshResp,
  };
  sandbox.self = sandbox;
  sandbox.location = { origin: 'http://127.0.0.1:5500' };
  sandbox.addEventListener = (name, fn) => { listeners[name] = fn; };
  sandbox.skipWaiting = () => {};
  sandbox.clients = { claim: async () => {} };
  if (scenario === 'slow') {
    // Fire the fetch-timeout immediately instead of after 3s.
    const realSetTimeout = setTimeout;
    sandbox.setTimeout = (fn) => realSetTimeout(fn, 0);
  }
  vm.createContext(sandbox);
  vm.runInContext(code, sandbox);

  function dispatch(url, mode) {
    let responded = null;
    const waits = [];
    const event = {
      request: {
        method: 'GET', url, mode: mode || 'cors',
        headers: new Headers(),
      },
      respondWith(p) { responded = p; },
      waitUntil(p) { waits.push(p); },
    };
    listeners.fetch(event);
    return { responded, waits };
  }

  const out = {};
  // Non-static same-origin paths are NOT intercepted.
  for (const path of ['/api/chat', '/pair', '/downloads/x.zip', '/manifest.json']) {
    out['intercept' + path] = dispatch('http://127.0.0.1:5500' + path).responded !== null;
  }
  out['intercept/'] = dispatch('http://127.0.0.1:5500/', 'navigate').responded !== null;
  out['interceptCrossOrigin'] =
    dispatch('https://example.com/js/x.js').responded !== null;

  // Static asset: response must arrive even though cache.put
  // never resolves (the returning-user stall).
  const { responded, waits } = dispatch('http://127.0.0.1:5500/js/app.js');
  out.interceptStatic = responded !== null;
  const resp = await Promise.race([
    responded,
    new Promise((r) => setTimeout(() => r('TIMED-OUT'), 1000)),
  ]);
  out.body = resp && resp.body;
  out.putCalled = putCalled;
  // Background waitUntil stays pending until the put settles.
  let waitSettled = false;
  Promise.all(waits).then(() => { waitSettled = true; });
  await new Promise((r) => setTimeout(r, 20));
  out.waitPendingWhilePutPending = !waitSettled;
  if (putResolve) putResolve();
  await new Promise((r) => setTimeout(r, 20));
  out.waitSettledAfterPut = waitSettled;
  console.log(JSON.stringify(out));
}
run().catch((e) => { console.error(e); process.exit(1); });
"""


def _run_sw(scenario, tmp_path):
    node = shutil.which("node")
    assert node, "node required for sw.js behaviour test"
    harness = tmp_path / "sw_harness.js"
    harness.write_text(_SW_HARNESS, encoding="utf-8")
    result = subprocess.run(
        [node, str(harness), str(FRONTEND / "sw.js"), scenario],
        capture_output=True, text=True, timeout=30, check=False)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout.strip().splitlines()[-1])


def test_sw_response_never_waits_for_cache_put(tmp_path):
    out = _run_sw("fresh", tmp_path)
    assert out["body"] == "fresh"          # returned despite hung put
    assert out["putCalled"] is True        # still cached in background
    assert out["waitPendingWhilePutPending"] is True
    assert out["waitSettledAfterPut"] is True
    assert out["interceptStatic"] is True
    assert out["intercept/"] is True
    assert out["interceptCrossOrigin"] is False
    for path in ("/api/chat", "/pair", "/downloads/x.zip", "/manifest.json"):
        assert out["intercept" + path] is False, path


def test_sw_slow_network_serves_cached(tmp_path):
    out = _run_sw("slow", tmp_path)
    assert out["body"] == "cached"


def test_sw_no_cache_awaits_network(tmp_path):
    out = _run_sw("no-cache", tmp_path)
    assert out["body"] == "fresh"
    assert out["putCalled"] is True


# ------------------------------------------------- desktop SW removal

def test_desktop_removes_sw_web_registers_at_idle():
    module = _read("js/shared/service_worker.js")
    assert "getRegistrations()" in module
    assert "r.unregister()" in module
    assert "caches.delete(k)" in module
    assert "sangam-desktop" in module
    assert "sangam-titlebar" in module
    assert "window.pywebview" in module
    assert "register('/sw.js')" in module
    assert "requestIdleCallback" in module
    # Desktop removal must not surface as a diagnostics error.
    desktop_branch = module.split("isDesktopShell())")[1].split("return;")[0]
    assert "__sangamSwError" not in desktop_branch


def test_app_js_lazy_loads_sw_module():
    app = _read("js/app.js")
    assert "import('./shared/service_worker.js')" in app
    assert "navigator.serviceWorker.register" not in app
    # Lazy chunk: not a static import, so zero first-load bytes.
    assert "from './shared/service_worker.js'" not in app


# ------------------------------------------------------------- resize

def test_resize_coalesced_width_only_i18n_skipped():
    appearance = _read("js/features/settings/appearance.js")
    assert "window.addEventListener('resize', () => applyPreferences())" \
        not in appearance
    assert "requestAnimationFrame" in appearance
    assert "window.innerWidth === lastWidth" in appearance
    assert "applyPreferences({ fromResize: true })" in appearance
    assert "fromResize && signature === lastI18nSig" in appearance
    # Overrides set before setLang: one full-document i18n scan,
    # not setLang's scan plus a second explicit applyI18n.
    personalization = appearance.split("export function applyPersonalization")[1]
    personalization = personalization.split("function applyAnnouncementBanner")[0]
    assert personalization.index("setLabelOverrides") \
        < personalization.index("setLang(langCode)")
    assert "applyI18n(); } catch" not in personalization


# ------------------------------------------------------ surfaces flip

def test_surfaces_flip_after_auth_not_pre_auth():
    app = _read("js/app.js")
    assert "surfaceStyles.media = 'all'" in app  # FIX13 pin kept
    init_body = app.split("async function init()")[1]
    assert "surfaceStyles" not in init_body
    start_body = app.split("export async function startApplication()")[1]
    assert "scheduleSurfaceStyles();" in start_body
    # Idle flip with an interaction fast-path, so an immediately
    # opened surface is never unstyled.
    assert "requestIdleCallback(flipSurfaceStyles" in app
    assert "['pointerdown', 'keydown']" in app
    assert "document.addEventListener(t, flipSurfaceStyles, true)" in app
