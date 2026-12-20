# Swarm A — frontend first-paint/perf (branch swarm-a-frontend, from 7e9753a6)

Hang-investigation priorities 1–3 done; 4 assessed, not done (below).

1. **Service worker returning-user stall** (`mainfiles/frontend/sw.js`,
   new lazy `js/shared/service_worker.js`):
   - `freshFirst` no longer awaits `cache.put` before returning the
     response; the put runs under a `waitUntil` deferred registered
     synchronously in the fetch handler.
   - `isStatic` same-origin tautology removed: only `/css/`, `/js/`,
     `/assets/` and the app-shell navigation (`/`, `/index.html`) are
     intercepted. `/api/*` is not intercepted at all (was a SW hop in
     front of every API call, streaming chat included).
   - With a cached copy, the network wait is bounded at 3 s: slow/hung
     backend serves cached bytes, fetch refreshes the cache in the
     background. No cached copy = unbounded await (first load).
   - Desktop (pywebview markers: `html.sangam-desktop`,
     `#sangam-titlebar`, `window.pywebview`) never registers the SW and
     one-time unregisters existing registrations + deletes all caches.
     Decision is deferred to idle so shell markers have landed.
     Web registers at idle as before (PWA kept). The setup module is a
     dynamic import: zero first-load bytes.
2. **appearance.js resize**: rAF-coalesced, width-only (only the
   artwork variant is viewport-dependent; height-only = mobile URL
   bar, chrome geometry is ResizeObserver-covered), and i18n skipped
   on the resize path when language+label-overrides are unchanged.
   Also deduped: overrides are set before `setLang`, so its
   `applyI18n` is the only full-document scan (was two per call).
   Other eager resize handlers audited (auth profile popup, chat
   More popover, composer prefs, tabs overflow, model dropdown):
   guarded/light, left alone.
3. **surfaces.css flip**: moved out of pre-auth `init()`; flips after
   sign-in (`startApplication`) at idle (1.2 s timeout) or on first
   pointer/key interaction, whichever first — an immediately opened
   surface is never unstyled, welcome/chat first paint carries no
   surface-sheet style recalc.
4. **Eager module graph pre-auth — assessed, not split.** Static graph
   is 44 files, 454,718 B gz (base 454,413; budget 455,000). A safe
   auth-first split is not feasible in this branch: `auth.js` itself
   statically imports tabs + composer popovers, chat statically
   imports models/tabs/popovers, and `app.js` shortcut/global
   handlers reference chat/models/sidebar functions directly.
   Splitting needs an auth/chat seam refactor with browser E2E proof,
   not a drive-by. Safe deferrals done instead: SW setup lazy+idle,
   surfaces flip post-auth/idle (shortcuts/offline were already lazy).

Tests: `tests/test_swarm_a_frontend.py` (8, incl. node-executed
sw.js: hung cache.put does not block the response, slow network
serves cached, no-cache awaits network, non-static/API/cross-origin
not intercepted) + p39-mobile + stab8-vendor + fix11/fix12 first-load
budgets = 25 passed. `check_frontend_modules.mjs`: all 198 modules
parse + link. Windows/WebView2 retest is owner proof; not claimed
fixed for him from Linux. Counts unchanged 729/4/0.
