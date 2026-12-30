"""Custom minimal title bar + splash for the Sangam desktop shell.

The desktop window is frameless (no OS title bar), so the shell injects
this bar into every page the window shows — the splash first, then the
real Sangam UI. Like Chrome, there is ONE top row: the Sangam mark,
then Sangam's own tabs (the real #tabStrip element, moved into this
bar — never a copy, so tab behaviour is unchanged), then minimize /
maximize / close at the right end of the same row (46x40 each). No
separate title bar above a separate tab bar. On welcome/login (app
shell inert) the tab slot hides and the bar is just mark + controls.

Theme-aware by construction: inside Sangam the bar paints itself from
Sangam's own CSS tokens (--bg-surface, --text-primary, --bg-hover,
--border), so light / dark / OLED and every "Design your Sangam"
customization recolour it with the rest of the app — no separate
desktop theme to drift. On the splash (before Sangam loads) the same
token names are defined from the paper/ink palette with a
prefers-color-scheme switch.

Window actions go through the pywebview JS bridge
(``window.pywebview.api``): minimize_window, toggle_maximize,
close_window, window_geometry, resize_to, open_external. Dragging uses
pywebview's ``.pywebview-drag-region`` class. Edge resizing is done by
thin invisible handles that call ``resize_to`` — a frameless window
cannot rely on the OS border for that on every platform.

Nothing here opens a browser. The only browser touch is
``open_external``, and only for a link the user explicitly clicks that
points outside Sangam (http/https only, validated again in Python).
"""

from __future__ import annotations

TITLEBAR_HEIGHT_PX = 36

# Injected into the Sangam page after each load. Idempotent: a reload or
# SPA navigation that re-runs it never stacks two bars.
TITLEBAR_JS = r"""
(function () {
  if (document.getElementById('sangam-titlebar')) return;
  var api = function () {
    return (window.pywebview && window.pywebview.api) || null;
  };
  document.documentElement.classList.add('sangam-desktop');

  var style = document.createElement('style');
  style.id = 'sangam-titlebar-style';
  style.textContent = [
    ':root{--sangam-titlebar-h:36px}',
    'html.sangam-desktop body{padding-top:var(--sangam-titlebar-h);box-sizing:border-box}',
    'html.sangam-desktop .app-shell{height:calc(100vh - var(--sangam-titlebar-h));',
    'height:calc(100dvh - var(--sangam-titlebar-h))}',
    '#sangam-titlebar{position:fixed;top:0;left:0;right:0;height:var(--sangam-titlebar-h);',
    'z-index:2147483000;display:flex;align-items:stretch;box-sizing:border-box;user-select:none;',
    '-webkit-user-select:none;background:var(--bg-surface,#F8F3E8);',
    'color:var(--text-primary,#262019);border-bottom:1px solid var(--border,transparent);',
    "font-family:var(--font-body,'Inter',ui-sans-serif,system-ui,sans-serif)}",
    '#sangam-titlebar .sg-drag{flex:none;display:flex;align-items:center;gap:8px;',
    'padding:0 2px 0 10px;min-width:0}',
    /* Chrome-style merged row: the real tab strip lives in this bar. */
    '#sangam-titlebar #tabStrip{flex:1;min-width:0;box-sizing:border-box;',
    'height:var(--sangam-titlebar-h);',
    'padding:4px 4px 0;border-bottom:none;background:transparent !important;',
    'align-items:flex-end;overflow:hidden}',
    '#sangam-titlebar #tabStrip .tab-list{flex:0 1 auto;overflow-x:auto;scrollbar-width:none}',
    '#sangam-titlebar #tabStrip .tab-list::-webkit-scrollbar{display:none}',
    /* P51B100-D: coarse-pointer app CSS grows tabs/tab-add to 44px
       and tab-close to 40-44px; inside the 40px merged row (36px
       content box, overflow hidden) they were clipped top/bottom.
       The row geometry wins in the desktop window: tabs and + at
       the row's 36px rhythm, close fully visible at 24px. Browser
       and phone keep their 44px targets untouched. */
    '#sangam-titlebar #tabStrip .tab{height:32px;min-height:32px;max-height:32px}',
    '#sangam-titlebar #tabStrip .tab-add{width:32px;height:32px;min-width:32px;min-height:32px}',
    '#sangam-titlebar #tabStrip .tab .tab-close{width:24px;height:24px;min-width:24px;min-height:24px}',
    'html.sangam-desktop.sg-tabs-hidden #sangam-titlebar #tabStrip{display:none}',
    'html.sangam-desktop.sg-tabs-hidden #sangam-titlebar .sg-drag{flex:1}',
    /* One brand presence in the desktop window (owner, batch 7):
       the written "Sangam" left the merged row in batch 6, but the
       sidebar repeated logo + written name 14px below the title-bar
       mark (measured: mark y5.5-33.5, sidebar brand y54-94), and a
       narrow window repeated it again in the mobile topbar. Chrome/
       Claude desktop carry the mark once. Desktop-only: the browser
       keeps its sidebar/mobile brand, the sidebar header row and
       its toggle keep their exact geometry (no layout jump), and
       the name survives as the title-bar mark's aria-label/title. */
    /* visibility, not display, for the sidebar brand: it is the
       header row's only in-flow content, so display:none collapsed
       the row and the absolutely-positioned sidebar toggle landed
       on top of New chat (measured y104 -> y64). Hidden-but-present
       keeps the toggle row's exact geometry at every density. */
    'html.sangam-desktop .sidebar .brand{visibility:hidden}',
    'html.sangam-desktop .mobile-brand{display:none}',
    /* The logo canvas is mostly transparent padding: the mark itself
       occupies only ~56% of icon-512.png, so an 18px box showed a ~10px
       glyph (owner: very small, black, blurry). A 28px box in the 40px
       bar with the 512px source rendered at 42px and cropped by the
       box shows the glyph at ~24px, oversampled ~12x so it stays sharp
       on retina. icon-512 (not logo.png) is the desktop source: its
       padding is stable, so this geometry is correct whether or not
       logo.png is pre-cropped for the in-app surfaces. filter reuses
       the app's --logo-filter token (black on light, inverted white
       on dark) — without it the near-black mark was invisible on the
       dark bar. No written name in the row (owner): logo, tabs and
       window controls only, like Chrome; the name lives in the
       mark's aria-label/title and the toolbar label. */
    '#sangam-titlebar .sg-mark{width:28px;height:28px;flex:none;border-radius:7px;',
    'display:flex;align-items:center;justify-content:center;overflow:hidden}',
    '#sangam-titlebar .sg-mark img{width:42px;height:42px;flex:none;display:block;',
    'filter:var(--logo-filter,brightness(0));-webkit-user-drag:none;',
    'transform:translateY(1px)}',
    '#sangam-titlebar .sg-controls{display:flex;align-items:stretch;flex:none}',
    '#sangam-titlebar button{width:46px;height:var(--sangam-titlebar-h);border:none;',
    'background:transparent;color:inherit;cursor:pointer;display:flex;',
    'align-items:center;justify-content:center;padding:0;border-radius:0;',
    'transition:background-color .12s ease}',
    '#sangam-titlebar button:hover{background:var(--bg-hover,rgba(0,0,0,.06))}',
    '#sangam-titlebar button:active{background:var(--bg-active,rgba(0,0,0,.1))}',
    '#sangam-titlebar button:focus-visible{outline:2px solid var(--accent,#8A4B12);',
    'outline-offset:-2px}',
    '#sangam-titlebar #sg-close:hover{background:#E81123;color:#fff}',
    '#sangam-titlebar #sg-close:active{background:#C50F1F;color:#fff}',
    '#sangam-titlebar svg{width:10px;height:10px;flex:none}',
    '.sg-resize{position:fixed;z-index:2147482999}',
    '/* Top edge must sit ABOVE the title bar (z 3000) or the bar\n       swallows it and the window cannot be resized from the top;\n       right inset keeps it clear of min/max/close. */',
    '.sg-resize[data-dir="n"]{top:0;left:10px;right:146px;height:5px;cursor:ns-resize;z-index:2147483001}',
    '.sg-resize[data-dir="s"]{bottom:0;left:8px;right:8px;height:5px;cursor:ns-resize}',
    '.sg-resize[data-dir="w"]{left:0;top:8px;bottom:8px;width:5px;cursor:ew-resize}',
    '.sg-resize[data-dir="e"]{right:0;top:8px;bottom:8px;width:5px;cursor:ew-resize}',
    '.sg-resize[data-dir="nw"]{top:0;left:0;width:10px;height:10px;cursor:nwse-resize;z-index:2147483001}',
    '.sg-resize[data-dir="se"]{bottom:0;right:0;width:10px;height:10px;cursor:nwse-resize}',
    '.sg-resize[data-dir="ne"]{top:0;right:0;width:10px;height:10px;cursor:nesw-resize}',
    '.sg-resize[data-dir="sw"]{bottom:0;left:0;width:10px;height:10px;cursor:nesw-resize}',
    'html.sangam-maximized .sg-resize,html.sangam-fullscreen .sg-resize{display:none}',
    /* Chrome-style: empty row space drags the window, dblclick maximises. */
    '#sangam-titlebar .sg-spacer{flex:1;min-width:24px;align-self:stretch}',
    /* Inactive window: chrome quiets down (Windows/Chrome convention),
       content untouched; close hover stays truthful. */
    'html.sg-window-inactive #sangam-titlebar{color:var(--text-tertiary,var(--text-secondary,#8A7B5F))}',
    'html.sg-window-inactive #sangam-titlebar .sg-mark{opacity:.8}',
    'html.sg-window-inactive #sangam-titlebar .tab{opacity:.75}',
    /* Title-bar menu (right-click the bar): desktop settings, plain. */
    '#sg-window-menu{position:fixed;top:calc(var(--sangam-titlebar-h) + 4px);left:8px;',
    'z-index:2147483001;min-width:248px;padding:6px;border-radius:10px;',
    'background:var(--bg-elevated,var(--bg-surface,#F8F3E8));color:var(--text-primary,#262019);',
    'border:1px solid var(--border,#DFD3BC);box-shadow:0 12px 32px rgba(38,32,25,.18);',
    "font-family:var(--font-body,'Inter',ui-sans-serif,system-ui,sans-serif);font-size:13px}",
    '#sg-window-menu button{display:flex;align-items:center;gap:8px;width:100%;',
    'padding:8px 10px;border:none;border-radius:7px;background:transparent;',
    'color:inherit;cursor:pointer;text-align:left;font:inherit}',
    '#sg-window-menu button:hover,#sg-window-menu button:focus-visible{',
    'background:var(--bg-hover,rgba(0,0,0,.06));outline:none}',
    '#sg-window-menu .sg-check{width:14px;flex:none;text-align:center}',
    '#sg-window-menu .sg-hint{margin-left:auto;color:var(--text-tertiary,var(--text-secondary,#8A7B5F));font-size:11px}',
    /* P51B109-D plain states: a window/tab action that cannot happen
       says so here instead of dying silently (the desktop capture
       handler also suppresses the app's own toast for these keys). */
    '#sg-titlebar-status{position:fixed;top:calc(var(--sangam-titlebar-h) + 8px);right:8px;',
    /* Above the window menu (3001): a failed menu toggle keeps the
       menu open, and its plain failure must not hide behind it. */
    'z-index:2147483002;max-width:min(420px,calc(100vw - 16px));padding:10px 12px;',
    'border-radius:10px;background:var(--bg-elevated,var(--bg-surface,#F8F3E8));',
    'color:var(--text-primary,#262019);border:1px solid var(--border,#DFD3BC);',
    'box-shadow:0 12px 32px rgba(38,32,25,.18);font-size:13px;line-height:1.45;cursor:pointer;',
    "font-family:var(--font-body,'Inter',ui-sans-serif,system-ui,sans-serif)}",
    '#sg-titlebar-status[hidden]{display:none}'
  ].join('');
  document.head.appendChild(style);

  var bar = document.createElement('div');
  bar.id = 'sangam-titlebar';
  bar.setAttribute('role', 'toolbar');
  bar.setAttribute('aria-label', 'Sangam window controls');
  bar.innerHTML =
    '<div class="sg-drag pywebview-drag-region">' +
    '<span class="sg-mark" role="img" aria-label="Sangam" title="Sangam">' +
    '<img src="/assets/icon-512.png" width="42" height="42" draggable="false" alt="" ' +
    'onerror="this.parentNode.textContent=\'S\'"></span></div>' +
    '<div class="sg-controls">' +
    '<button type="button" id="sg-min" aria-label="Minimize" title="Minimize">' +
    '<svg viewBox="0 0 10 10" aria-hidden="true"><path d="M0 5h10" ' +
    'stroke="currentColor" stroke-width="1"/></svg></button>' +
    '<button type="button" id="sg-max" aria-label="Maximize" title="Maximize">' +
    '<svg viewBox="0 0 10 10" aria-hidden="true"><rect x="0.5" y="0.5" ' +
    'width="9" height="9" fill="none" stroke="currentColor"/></svg></button>' +
    '<button type="button" id="sg-close" aria-label="Close" title="Close">' +
    '<svg viewBox="0 0 10 10" aria-hidden="true"><path d="M0 0l10 10M10 0L0 10" ' +
    'stroke="currentColor" stroke-width="1"/></svg></button></div>';
  document.body.appendChild(bar);

  // Move Sangam's real tab strip into the title bar (Chrome-style one
  // merged row). Moving the node keeps every listener/state; the old
  // location is left empty, so there is never a duplicate tab bar.
  var tabStrip = document.getElementById('tabStrip');
  if (tabStrip) {
    bar.insertBefore(tabStrip, bar.querySelector('.sg-controls'));
    var spacer = document.createElement('div');
    spacer.className = 'sg-spacer pywebview-drag-region';
    spacer.setAttribute('aria-hidden', 'true');
    // After the + button (Chrome order: tabs, +, drag space,
    // window controls) — refine B: + stranded at the far edge of
    // an empty strip read as broken; it now follows the last tab
    // and the drag space fills what is left.
    tabStrip.appendChild(spacer);
    var syncTabs = function () {
      var shell = document.querySelector('.app-shell');
      var inApp = !!shell && !shell.hasAttribute('inert') &&
        getComputedStyle(shell).display !== 'none';
      document.documentElement.classList.toggle('sg-tabs-hidden', !inApp);
    };
    syncTabs();
    /* Observe ONLY the two elements that decide tab visibility.
       The old observer watched every class/style/hidden change in
       the whole document subtree, so streaming chat (constant class
       churn) ran syncTabs + getComputedStyle per mutation batch —
       title-bar bookkeeping taxing the exact moment the app must
       feel fastest. Sign-in toggles inert on .app-shell and the
       hidden class on #authOverlay; nothing else can change the
       answer. */
    var tabObserver = new MutationObserver(syncTabs);
    var shellEl = document.querySelector('.app-shell');
    if (shellEl) {
      tabObserver.observe(shellEl, {attributes: true, attributeFilter: ['inert']});
    }
    var authOverlay = document.getElementById('authOverlay');
    if (authOverlay) {
      tabObserver.observe(authOverlay, {attributes: true, attributeFilter: ['class']});
    }
    /* Chrome: the wheel over the tab row scrolls the tabs when
       they overflow (the row's scrollbar is hidden, so the wheel
       is the mouse user's way along it). Vertical wheel only,
       never Ctrl+wheel zoom, never when everything fits. */
    tabStrip.addEventListener('wheel', function (ev) {
      if (ev.ctrlKey || ev.metaKey) return;
      var list = tabStrip.querySelector('.tab-list');
      if (!list || list.scrollWidth <= list.clientWidth + 1) return;
      var delta = Math.abs(ev.deltaY) >= Math.abs(ev.deltaX || 0)
        ? ev.deltaY : 0;
      if (!delta) return;
      if (ev.deltaMode === 1) delta *= 33;
      else if (ev.deltaMode === 2) delta *= list.clientWidth;
      list.scrollLeft += delta;
      ev.preventDefault();
    }, {passive: false});
  }

  var maxBtn = bar.querySelector('#sg-max');
  var ICON_MAX = maxBtn.innerHTML;
  var ICON_RESTORE =
    '<svg viewBox="0 0 10 10" aria-hidden="true">' +
    '<rect x="2.5" y="0.5" width="7" height="7" fill="none" stroke="currentColor"/>' +
    '<path d="M0.5 2.5v7h7" fill="none" stroke="currentColor"/></svg>';
  /* P51B109-D: in full screen the maximize button exits full screen
     (shell truth), so its label/icon must say that — it used to keep
     saying "Maximize" while doing the opposite. One sync from both
     state setters, so leaving full screen restores the honest
     Maximize/Restore label for the state underneath. */
  var sgMaximized = false;
  var syncMaxBtn = function () {
    var fs = !!window.__sgFullscreen;
    maxBtn.innerHTML = (fs || sgMaximized) ? ICON_RESTORE : ICON_MAX;
    var label = fs ? 'Exit full screen'
      : (sgMaximized ? 'Restore' : 'Maximize');
    maxBtn.setAttribute('aria-label', label);
    maxBtn.title = label;
  };
  window.__sangamSetFullscreen = function (fs) {
    window.__sgFullscreen = !!fs;
    document.documentElement.classList.toggle('sangam-fullscreen', !!fs);
    syncMaxBtn();
  };
  window.__sangamSetMaximized = function (maximized) {
    sgMaximized = !!maximized;
    document.documentElement.classList.toggle('sangam-maximized', sgMaximized);
    syncMaxBtn();
  };

  /* P51B109-D plain states: every bridge action used to fail
     silently — no pywebview api yet, a rejected promise, or the
     bridge's honest false (close/minimize/open_external) all looked
     like a dead button, and a refused outside link looked like a
     dead click. Queue briefly for a late bridge (the splash rule),
     then say plainly what did not happen. */
  var statusEl = document.createElement('div');
  statusEl.id = 'sg-titlebar-status';
  statusEl.setAttribute('role', 'status');
  statusEl.setAttribute('aria-live', 'polite');
  statusEl.hidden = true;
  document.body.appendChild(statusEl);
  var statusTimer = null;
  var showStatus = function (text) {
    statusEl.textContent = text;
    statusEl.hidden = false;
    if (statusTimer) clearTimeout(statusTimer);
    statusTimer = setTimeout(function () { statusEl.hidden = true; }, 7000);
  };
  statusEl.addEventListener('click', function () { statusEl.hidden = true; });
  var FAIL_MIN = 'Sangam could not minimize the window. Try again in a moment.';
  var FAIL_CLOSE = 'Sangam could not close the window. Try again, ' +
    'or close Sangam from the taskbar.';
  var FAIL_MAX = 'Sangam could not change the window size. Try again in a moment.';
  var FAIL_FS = 'Sangam could not change full screen. Try again in a moment.';
  var FAIL_LINK = 'That link could not be opened in your browser. ' +
    'Sangam stayed in this window.';
  var callBridge = function (method, args, onOk, failText, falseIsFail, onFail) {
    var fail = function () {
      showStatus(failText);
      if (onFail) onFail();
    };
    var tries = 0;
    var attempt = function () {
      var a = api();
      if (a && typeof a[method] === 'function') {
        var result;
        try { result = a[method].apply(a, args || []); }
        catch (e) { fail(); return; }
        Promise.resolve(result).then(function (value) {
          if (falseIsFail && value === false) { fail(); return; }
          if (onOk) onOk(value);
        }).catch(function () { fail(); });
        return;
      }
      if (++tries < 20) { setTimeout(attempt, 100); return; }
      fail();
    };
    attempt();
  };
  /* P51B118-D: toggle_maximize / toggle_fullscreen return the new
     STATE, and the shell returns the unchanged state when the
     toggle could not happen (no window, backend without it, a
     raise it caught) — so P51B109-D's reject-only failure word
     never fired for the real failures, and the button looked dead.
     An unchanged (or non-boolean) state is the failure, said
     plainly. The maximize button in full screen exits full
     screen in the shell, but nothing resynced the JS flag: the
     label kept saying "Exit full screen", resize handles stayed
     hidden, and Escape would have re-entered full screen. Probe
     the bridge's fullscreen truth after every maximize toggle.
     One toggle at a time: a second click while the bridge is
     still answering captured the same "before" state and could
     toggle straight back. */
  var probeFullscreen = function () {
    var a = api();
    if (!a || typeof a.is_fullscreen !== 'function') {
      return Promise.resolve(null);
    }
    return Promise.resolve()
      .then(function () { return a.is_fullscreen(); })
      .then(function (fs) { return typeof fs === 'boolean' ? fs : null; })
      .catch(function () { return null; });
  };
  var maxBusy = false;
  var toggleMax = function () {
    if (maxBusy) return;
    maxBusy = true;
    var wasFs = !!window.__sgFullscreen;
    var wasMax = sgMaximized;
    var done = function () { maxBusy = false; };
    callBridge('toggle_maximize', [], function (maximized) {
      probeFullscreen().then(function (fs) {
        done();
        if (typeof maximized !== 'boolean') { showStatus(FAIL_MAX); return; }
        window.__sangamSetMaximized(maximized);
        if (fs !== null) window.__sangamSetFullscreen(fs);
        if (wasFs) {
          if (fs === true) { showStatus(FAIL_FS); return; }
          if (fs === null) window.__sangamSetFullscreen(false);
          return;
        }
        if (maximized === wasMax) showStatus(FAIL_MAX);
      });
    }, FAIL_MAX, false, done);
  };
  var fsBusy = false;
  var toggleFullscreen = function (onDone) {
    if (fsBusy) return;
    fsBusy = true;
    var done = function () { fsBusy = false; };
    /* The JS flag resets on page reload while the window stays
       full screen, so judge "unchanged" against the bridge's
       truth when it can be read, not the stale flag. */
    probeFullscreen().then(function (truth) {
      var wasFs = truth !== null ? truth : !!window.__sgFullscreen;
      if (truth !== null) window.__sangamSetFullscreen(truth);
      callBridge('toggle_fullscreen', [], function (fs) {
        done();
        if (typeof fs !== 'boolean' || fs === wasFs) {
          showStatus(FAIL_FS);
          return;
        }
        window.__sangamSetFullscreen(fs);
        if (onDone) onDone(fs);
      }, FAIL_FS, false, done);
    });
  };
  /* P51B123-D: minimize/close are one-at-a-time like the
     toggles. callBridge queues for a late bridge, so a double-
     click (or a held Enter) queued the action twice — close
     destroyed an already-destroying window and its failure
     word could land on a window that was closing fine. */
  var minBusy = false;
  var minimizeWindow = function () {
    if (minBusy) return;
    minBusy = true;
    callBridge('minimize_window', [], function () { minBusy = false; },
      FAIL_MIN, true, function () { minBusy = false; });
  };
  var closeBusy = false;
  var closeWindow = function () {
    if (closeBusy) return;
    closeBusy = true;
    callBridge('close_window', [], function () { closeBusy = false; },
      FAIL_CLOSE, true, function () { closeBusy = false; });
  };
  bar.querySelector('#sg-min').addEventListener('click', minimizeWindow);
  maxBtn.addEventListener('click', toggleMax);
  bar.querySelector('#sg-close').addEventListener('click', closeWindow);
  bar.querySelector('.sg-drag').addEventListener('dblclick', toggleMax);
  var spacerEl = bar.querySelector('.sg-spacer');
  if (spacerEl) spacerEl.addEventListener('dblclick', toggleMax);
  window.addEventListener('blur', function () {
    document.documentElement.classList.add('sg-window-inactive');
  });
  window.addEventListener('focus', function () {
    document.documentElement.classList.remove('sg-window-inactive');
  });

  // Right-click the title bar: desktop settings in one plain menu
  // (the Windows title-bar-menu convention, Sangam's own items).
  // Toggles persist through the bridge; labels say when each applies.
  var menu = null;
  var menuReturnFocus = null;
  var menuToken = 0;
  var closeMenu = function (restoreFocus) {
    menuToken++;
    if (menu) { menu.remove(); menu = null; }
    document.removeEventListener('pointerdown', menuOutside, true);
    if (restoreFocus && menuReturnFocus && menuReturnFocus.focus) {
      menuReturnFocus.focus();
    }
    menuReturnFocus = null;
  };
  var menuOutside = function (ev) {
    if (menu && !menu.contains(ev.target)) closeMenu();
  };
  var openMenu = function (atX) {
    closeMenu();
    /* Two quick right-clicks raced the async prefs fetch and built
       two menus; the orphan could never be closed. Only the latest
       open may build. Return-focus is captured now, not after the
       fetch (by then focus may already be inside the menu).
       Fullscreen truth comes from the bridge: the JS flag resets
       on page reload while the window stays full screen. */
    var token = ++menuToken;
    var returnFocus = document.activeElement;
    /* P51B109-D: a missing/rejecting bridge or garbage prefs used to
       swallow the right-click whole (native menu suppressed, no
       Sangam menu, no word). Say so plainly; a failed fullscreen
       probe alone falls back to the JS flag and the menu still
       opens. */
    callBridge('get_desktop_prefs', [], function (prefs) {
      if (token !== menuToken) return;
      if (!prefs || typeof prefs !== 'object') {
        showStatus('Desktop window settings could not be opened. ' +
          'Try again in a moment.');
        return;
      }
      var a = api();
      var fsPromise = (a && a.is_fullscreen)
        ? Promise.resolve().then(function () { return a.is_fullscreen(); })
            .catch(function () { return !!window.__sgFullscreen; })
        : Promise.resolve(!!window.__sgFullscreen);
      fsPromise.then(function (fs) {
      if (token !== menuToken) return;
      window.__sangamSetFullscreen(!!fs);
      menu = document.createElement('div');
      menu.id = 'sg-window-menu';
      menu.setAttribute('role', 'menu');
      menu.setAttribute('aria-label', 'Desktop window settings');
      var items = [
        ['always_on_top', 'Always on top', ''],
        ['start_maximized', 'Start maximized', 'next start'],
        ['remember_window', 'Remember window size and place', ''],
        ['fullscreen', 'Full screen', 'F11'],
        ['minimize', 'Minimize', ''],
        ['close', 'Close Sangam', '']
      ];
      items.forEach(function (item) {
        var btn = document.createElement('button');
        btn.type = 'button';
        /* The three prefs and Full screen are real toggle states
           (P51B109-D: Full screen showed the check glyph but, as a
           plain menuitem with no aria-checked, never announced it);
           Minimize / Close are plain actions. */
        var isToggle = item[0] === 'fullscreen' || item[0] in prefs;
        btn.setAttribute('role', isToggle ? 'menuitemcheckbox' : 'menuitem');
        var on = item[0] === 'fullscreen' ? !!window.__sgFullscreen : !!prefs[item[0]];
        if (isToggle) btn.setAttribute('aria-checked', String(on));
        btn.innerHTML = '<span class="sg-check" aria-hidden="true">' +
          (on ? '\u2713' : '') + '</span><span></span>' +
          (item[2] ? '<span class="sg-hint"></span>' : '');
        btn.children[1].textContent = item[1];
        if (item[2]) btn.children[2].textContent = item[2];
        btn.addEventListener('click', function () {
          if (item[0] === 'fullscreen') {
            /* Failure keeps the menu open with its check truthful
               and the plain word above it (P51B118-D). */
            toggleFullscreen(function () { closeMenu(); });
          } else if (item[0] === 'minimize') {
            closeMenu();
            minimizeWindow();
          } else if (item[0] === 'close') {
            closeMenu();
            closeWindow();
          } else {
            /* Update in place: reopening the menu rebuilt it and
               threw keyboard focus back to the first item after
               every toggle. A failed/refused save keeps the old
               check and says so — never a check that lies. */
            /* One save at a time per item: a fast double-click
               read the same old prefs twice and sent the same
               wanted value twice, so the second click did not
               toggle back (P51B118-D). */
            if (btn.dataset.sgBusy) return;
            btn.dataset.sgBusy = '1';
            var wanted = !prefs[item[0]];
            callBridge('set_desktop_pref', [item[0], wanted],
              function (next) {
                delete btn.dataset.sgBusy;
                if (!next || typeof next !== 'object' ||
                    !!next[item[0]] !== wanted) {
                  showStatus('That desktop setting could not be saved. ' +
                    'It stayed as it was.');
                  return;
                }
                prefs = next;
                btn.setAttribute('aria-checked', String(wanted));
                btn.querySelector('.sg-check').textContent =
                  wanted ? '\u2713' : '';
              },
              'That desktop setting could not be saved. It stayed as it was.',
              false,
              function () { delete btn.dataset.sgBusy; });
          }
        });
        menu.appendChild(btn);
      });
      /* Open where the user right-clicked (clamped on-screen),
         not always at the far left of a wide window. */
      if (typeof atX === 'number') {
        menu.style.left = Math.max(8, Math.min(atX,
          window.innerWidth - 264)) + 'px';
      }
      document.body.appendChild(menu);
      document.addEventListener('pointerdown', menuOutside, true);
      menuReturnFocus = returnFocus;
      menu.addEventListener('keydown', function (ev) {
        var btns = Array.prototype.slice.call(menu.querySelectorAll('button'));
        var i = btns.indexOf(document.activeElement);
        if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp') {
          ev.preventDefault();
          /* Focus outside the menu (i=-1): ArrowUp must land on
             the LAST item, not second-last (P51B112-D). */
          var next = i < 0
            ? btns[ev.key === 'ArrowDown' ? 0 : btns.length - 1]
            : btns[(i + (ev.key === 'ArrowDown' ? 1 : -1) + btns.length) % btns.length];
          if (next) next.focus();
        } else if (ev.key === 'Home') {
          ev.preventDefault(); if (btns[0]) btns[0].focus();
        } else if (ev.key === 'End') {
          ev.preventDefault(); if (btns.length) btns[btns.length - 1].focus();
        } else if (ev.key === 'Tab') {
          closeMenu(false);  // Tab leaves the menu, never traps in it
        }
      });
      var first = menu.querySelector('button');
      if (first) first.focus();
      });
    }, 'Desktop window settings could not be opened. Try again in a moment.');
  };
  bar.addEventListener('contextmenu', function (ev) {
    if (ev.target.closest('[role="tab"], .tab-add')) return;  // tabs keep their menu
    ev.preventDefault();
    /* P51B123-D: right-clicking Minimize/Maximize/Close opened
       the settings menu — those buttons are actions, not menu
       ground (Chrome/Windows keep their controls menu-free). */
    if (ev.target.closest('#sg-min, #sg-max, #sg-close')) return;
    openMenu(ev.clientX);
  });
  /* P51B123-D: the menu used to survive the window losing
     focus or resizing (maximize/full-screen under it), left
     floating with a stale Full-screen check. It closes like
     every native menu. */
  window.addEventListener('blur', function () { if (menu) closeMenu(); });
  window.addEventListener('resize', function () { if (menu) closeMenu(); });

  // Desktop-only keys (the browser owns these in web mode, so they
  // live here, never in the rebindable web shortcut set): Chrome tab
  // keys + F11. Ctrl+W closes the active tab, never the whole app.
  document.addEventListener('keydown', function (ev) {
    if (ev.key === 'Escape' && menu) {
      ev.preventDefault(); ev.stopPropagation(); closeMenu(true); return;
    }
    if (ev.key === 'F11') {
      ev.preventDefault(); ev.stopPropagation();
      /* P51B123-D: holding F11 auto-repeats — each repeat
         flipped full screen again, so where it landed was
         luck. One press, one toggle. An open menu closes
         first: its Full-screen check would go stale. */
      if (ev.repeat) return;
      if (menu) closeMenu();
      toggleFullscreen();
      return;
    }
    if (ev.key === 'Escape' && window.__sgFullscreen) {
      /* Layered Escape (P51B118-D): an open dialog/menu/listbox
         or an IME composition owns this Escape — exiting full
         screen instead left the dialog open and ate the key.
         Only a bare Escape exits full screen, and then
         stopPropagation keeps the app from ALSO acting on it. */
      if (ev.isComposing || ev.keyCode === 229) return;
      if (document.querySelector('dialog[open]')) return;
      if (ev.target && ev.target.closest &&
          ev.target.closest('[role="dialog"], [role="menu"], [role="listbox"]')) {
        return;
      }
      ev.preventDefault(); ev.stopPropagation();
      toggleFullscreen();
      return;
    }
    var mod = ev.ctrlKey || ev.metaKey;
    if (!mod || ev.altKey) return;
    var key0 = (ev.key || '').toLowerCase();
    if (key0 === 'w' && ev.shiftKey) {
      /* Chrome's close-window key: must not close Sangam — and
         must not die silently either (P51B112-D; the plain-state
         rule P51B109-D set for every other dead key). */
      ev.preventDefault(); ev.stopPropagation();
      showStatus('Sangam stays open. Use the Close button at the ' +
        'top right to close it.');
      return;
    }
    if (key0 === 'n') {
      /* Chrome's new-window / incognito keys: Sangam is one
         window, never a bare webview window. Say so plainly
         instead of swallowing the key. (Ctrl+Shift+T stays the
         app's theme toggle.) */
      ev.preventDefault(); ev.stopPropagation();
      showStatus('Sangam opens in one window. Use Ctrl+T for a new tab.');
      return;
    }
    var tabs = Array.prototype.slice.call(
      bar.querySelectorAll('#tabStrip [role="tab"]'));
    var key = ev.key.toLowerCase();
    var tabsVisible = !document.documentElement.classList.contains('sg-tabs-hidden');
    /* P51B109-D: this capture handler suppresses the app's own
       plain toasts ("Chat stays open.", "That tab is not open."),
       so the no-op tab keys must say it here or they read as dead
       keys. Same words as the browser app where they exist. */
    var tabsHiddenMsg = 'Tabs open after you sign in.';
    /* P51B118-D: in split view BOTH panes carry
       aria-selected="true" (the beside tab too), so the first
       selected tab is not always the active one — Ctrl+W said
       "Chat stays open." while a closable tool tab was active
       beside Chat, and Ctrl+Tab stepped from the wrong tab.
       .tab-active is the one active tab; aria-selected without
       data-beside is the fallback. */
    var activeTab = tabs.filter(function (t) {
      return t.classList && t.classList.contains('tab-active');
    })[0] || tabs.filter(function (t) {
      return t.getAttribute('aria-selected') === 'true' &&
        !t.hasAttribute('data-beside');
    })[0] || null;
    if (key === 't' && !ev.shiftKey) {
      /* Always swallow Ctrl+T in the desktop window: on welcome /
         login there is no tab to open, and letting it fall through
         hands the key to the webview default. */
      ev.preventDefault(); ev.stopPropagation();
      var add = document.getElementById('tabAdd');
      if (add && tabsVisible) add.click();
      else showStatus(tabsHiddenMsg);
    } else if (key === 'w' && !ev.shiftKey) {
      /* Ctrl+W closes the active tab, never the app. On the pinned
         Chat tab (no close button) it is a deliberate no-op —
         Chrome would close the window; Sangam must not lose the
         whole app to one keystroke. Swallow it either way, and
         say why nothing closed. */
      ev.preventDefault(); ev.stopPropagation();
      var closeBtn = activeTab && activeTab.querySelector('.tab-close');
      if (!tabsVisible) showStatus(tabsHiddenMsg);
      else if (closeBtn) closeBtn.click();
      else if (activeTab &&
          (activeTab.id === 'mainTab' ||
           activeTab.getAttribute('data-tab-id') === 'main')) {
        showStatus('Chat stays open.');
      } else if (activeTab) {
        /* A pinned tool tab has no close button either — it used
           to be blamed on Chat (P51B118-D). */
        showStatus('This tab is pinned, so it stays open. ' +
          'Right-click the tab to unpin it.');
      } else {
        showStatus('No tab is open to close.');
      }
    } else if ((ev.key === 'PageDown' || ev.key === 'PageUp' ||
        ev.key === 'Tab') && tabs.length && !tabsVisible) {
      ev.preventDefault(); ev.stopPropagation();
      showStatus(tabsHiddenMsg);
    } else if ((ev.key === 'PageDown' || ev.key === 'PageUp' ||
        ev.key === 'Tab') && tabs.length && tabsVisible) {
      ev.preventDefault(); ev.stopPropagation();
      var step = (ev.key === 'PageDown' ||
        (ev.key === 'Tab' && !ev.shiftKey)) ? 1 : -1;
      var cur = activeTab ? tabs.indexOf(activeTab) : -1;
      /* No active tab: next lands on the first, previous on the
         LAST — the wrap arithmetic landed previous on the
         second-last (P51B118-D). */
      var targetTab = cur < 0
        ? tabs[step > 0 ? 0 : tabs.length - 1]
        : tabs[(cur + step + tabs.length) % tabs.length];
      if (targetTab) targetTab.click();
    } else if (!tabs.length &&
        (ev.key === 'PageDown' || ev.key === 'PageUp' ||
         ev.key === 'Tab' || /^[1-9]$/.test(ev.key))) {
      /* No tabs rendered yet (welcome/login, first paint): these
         fell through to the webview default silently while
         Ctrl+T/Ctrl+W already said why (P51B112-D). */
      ev.preventDefault(); ev.stopPropagation();
      showStatus(tabsHiddenMsg);
    } else if (/^[1-9]$/.test(ev.key) && tabs.length) {
      ev.preventDefault(); ev.stopPropagation();
      if (!tabsVisible) { showStatus(tabsHiddenMsg); return; }
      var target = ev.key === '9' ? tabs[tabs.length - 1] : tabs[Number(ev.key) - 1];
      if (target) target.click();
      else showStatus('That tab is not open.');
    }
  }, true);

  // Make the desktop keys discoverable in Sangam's own shortcuts list.
  var grid = document.querySelector('#shortcutsOverlay .shortcuts-grid');
  if (grid && !grid.querySelector('[data-sg-desktop-keys]')) {
    [['Ctrl', 'T', 'Open a new tab (desktop)'],
     ['Ctrl', 'W', 'Close the current tab (desktop)'],
     ['Ctrl', 'Tab', 'Next tab (desktop)'],
     ['Ctrl', 'PgDn', 'Next tab (desktop)'],
     ['Ctrl', 'PgUp', 'Previous tab (desktop)'],
     ['Ctrl', '1\u20139', 'Go to a tab (desktop)'],
     ['F11', '', 'Full screen (desktop)']].forEach(function (row) {
      var div = document.createElement('div');
      div.className = 'shortcut-row';
      div.setAttribute('data-sg-desktop-keys', '1');
      div.innerHTML = '<kbd></kbd>' + (row[1] ? '<kbd></kbd>' : '') + '<span></span>';
      div.children[0].textContent = row[0];
      if (row[1]) { div.children[1].textContent = row[1]; div.children[2].textContent = row[2]; }
      else div.children[1].textContent = row[2];
      grid.appendChild(div);
    });
  }

  // Edge/corner resize handles for the frameless window.
  ['n', 's', 'e', 'w', 'ne', 'nw', 'se', 'sw'].forEach(function (dir) {
    var handle = document.createElement('div');
    handle.className = 'sg-resize';
    handle.dataset.dir = dir;
    handle.setAttribute('aria-hidden', 'true');
    document.body.appendChild(handle);
    handle.addEventListener('pointerdown', function (ev) {
      if (ev.button !== undefined && ev.button !== 0) return;
      if (document.documentElement.classList.contains('sangam-maximized')) return;
      if (document.documentElement.classList.contains('sangam-fullscreen')) return;
      ev.preventDefault();
      /* P51B118-D: a resize grab that cannot work — bridge not
         there yet, geometry unreadable, the shell refusing the
         resize — died silently and the edge felt dead. Say so
         ONCE per grab (never per drag frame). */
      var FAIL_RESIZE = 'Sangam could not resize the window. ' +
        'Try again in a moment.';
      if (!api() || typeof api().window_geometry !== 'function') {
        showStatus(FAIL_RESIZE);
        return;
      }
      var pointerId = ev.pointerId;
      var startX = ev.screenX, startY = ev.screenY;
      var geoPromise;
      try { geoPromise = api().window_geometry(); }
      catch (e) { showStatus(FAIL_RESIZE); return; }
      Promise.resolve(geoPromise).then(function (geo) {
        if (!geo || !isFinite(geo.width) || !isFinite(geo.height) ||
            !isFinite(geo.x) || !isFinite(geo.y)) {
          showStatus(FAIL_RESIZE);
          return;
        }
        var pending = null;
        var latest = null;
        var resizeFailed = false;
        var flush = function () {
          pending = null;
          if (!latest) return;
          var a = api();
          if (!a || typeof a.resize_to !== 'function') {
            if (!resizeFailed) { resizeFailed = true; showStatus(FAIL_RESIZE); }
            return;
          }
          var result;
          try {
            result = a.resize_to(latest[0], latest[1], latest[2], latest[3], dir);
          } catch (e) {
            if (!resizeFailed) { resizeFailed = true; showStatus(FAIL_RESIZE); }
            return;
          }
          Promise.resolve(result).then(function (ok) {
            if (ok === false && !resizeFailed) {
              resizeFailed = true;
              showStatus(FAIL_RESIZE);
            }
          }).catch(function () {
            if (!resizeFailed) { resizeFailed = true; showStatus(FAIL_RESIZE); }
          });
        };
        var move = function (e) {
          if (e.pointerId !== undefined && pointerId !== undefined &&
              e.pointerId !== pointerId) return;
          var dx = e.screenX - startX, dy = e.screenY - startY;
          var w = geo.width, h = geo.height, x = geo.x, y = geo.y;
          if (dir.indexOf('e') >= 0) w = geo.width + dx;
          if (dir.indexOf('s') >= 0) h = geo.height + dy;
          if (dir.indexOf('w') >= 0) { w = geo.width - dx; x = geo.x + dx; }
          if (dir.indexOf('n') >= 0) { h = geo.height - dy; y = geo.y + dy; }
          /* Latest wins: the old code dropped every move that
             arrived while a frame was pending and never flushed on
             release, so a fast drag ended short of where the user
             let go. Keep the newest geometry and flush it on up. */
          latest = [Math.round(w), Math.round(h), Math.round(x), Math.round(y)];
          if (!pending) pending = requestAnimationFrame(flush);
        };
        var up = function () {
          window.removeEventListener('pointermove', move, true);
          window.removeEventListener('pointerup', up, true);
          window.removeEventListener('pointercancel', up, true);
          if (pending) cancelAnimationFrame(pending);
          flush();
        };
        window.addEventListener('pointermove', move, true);
        window.addEventListener('pointerup', up, true);
        window.addEventListener('pointercancel', up, true);
      }).catch(function () { showStatus(FAIL_RESIZE); });
    });
  });

  // Links that leave Sangam open in the user's browser only when the
  // user clicks them; Sangam itself never leaves this window.
  var externalLink = function (ev) {
    var link = ev.target.closest ? ev.target.closest('a[href]') : null;
    if (!link) return;
    /* A download attribute must not exempt an EXTERNAL link: the
       webview then navigated Sangam's only window away to the
       download. Same-origin downloads stay native (below). */
    var url;
    try { url = new URL(link.href, window.location.href); } catch (e) { return; }
    if ((url.protocol === 'http:' || url.protocol === 'https:') &&
        url.origin !== window.location.origin) {
      ev.preventDefault();
      /* The bridge's false is a plain refusal (no browser, or
         Sangam's own address) — P51B109-D: it used to be swallowed
         and the click looked dead. */
      callBridge('open_external', [url.href], null, FAIL_LINK, true);
    }
  };
  document.addEventListener('click', externalLink, true);
  /* Middle-click fires auxclick, not click: without this it handed
     the outside link to the webview default instead of the browser. */
  document.addEventListener('auxclick', function (ev) {
    if (ev.button === 1) externalLink(ev);
  }, true);
  var nativeOpen = window.open;
  window.open = function (url) {
    if (url) {
      try {
        var parsed = new URL(url, window.location.href);
        if (parsed.origin !== window.location.origin &&
            (parsed.protocol === 'http:' || parsed.protocol === 'https:')) {
          callBridge('open_external', [parsed.href], null, FAIL_LINK, true);
          return null;
        }
      } catch (e) { /* fall through to native behaviour */ }
    }
    return nativeOpen.apply(window, arguments);
  };
})();
"""

# Shown in the window while the backend starts (cold start is
# import-bound, seconds-scale — never a dead white window). Same title
# bar, same controls; the status line is updated from Python through
# window.__sangamSplashStatus(text).
_SPLASH_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Sangam</title>
<style>
  :root{
    --bg-surface:#F8F3E8; --bg-base:#F3EDE0; --bg-hover:#EFE7D6;
    --bg-active:#E9DFCB; --border:#DFD3BC; --text-primary:#262019;
    --text-secondary:#6B5D43; --accent:#8A4B12; --on-accent:#FFF9F0;
    --logo-filter:brightness(0);
    /* The logo data URI is embedded ONCE here and shared by the
       title-bar mark and the big splash logo (it used to ride
       twice, doubling the splash HTML the renderer must parse
       before first paint on a weak laptop). */
    --sg-logo:__SANGAM_LOGO_CSS__;
    color-scheme:light;
  }
  @media (prefers-color-scheme: dark){
    :root{
      --bg-surface:#23201B; --bg-base:#1C1A17; --bg-hover:#302B23;
      --bg-active:#353027; --border:#3D382E; --text-primary:#EFE7D8;
      --text-secondary:#B4A88F; --accent:#DFA66B; --on-accent:#241A12;
      --logo-filter:brightness(0) invert(1);
      color-scheme:dark;
    }
  }
  *{box-sizing:border-box}
  html,body{height:100%;margin:0}
  body{
    background:var(--bg-base); color:var(--text-primary);
    font-family:'Inter',ui-sans-serif,system-ui,-apple-system,sans-serif;
    padding-top:36px; overflow:hidden; user-select:none; -webkit-user-select:none;
  }
  #sangam-titlebar{position:fixed;top:0;left:0;right:0;height:36px;display:flex;
    align-items:stretch;background:var(--bg-surface);
    border-bottom:1px solid var(--border)}
  #sangam-titlebar .sg-drag{flex:1;display:flex;align-items:center;gap:8px;padding:0 10px}
  /* Same geometry as the injected bar: 28px box, source at 42px cropped,
     theme filter so the near-black mark shows on the dark splash too. */
  #sangam-titlebar .sg-mark{width:28px;height:28px;border-radius:7px;display:flex;
    align-items:center;justify-content:center;overflow:hidden}
  body.has-logo #sangam-titlebar .sg-mark::before{content:"";flex:none;
    width:28px;height:28px;background-image:var(--sg-logo);
    background-repeat:no-repeat;background-size:42px 42px;
    background-position:center;filter:var(--logo-filter);
    transform:translateY(1px)}
  #sangam-titlebar .sg-controls{display:flex}
  #sangam-titlebar button{width:46px;height:36px;border:none;background:transparent;
    color:inherit;cursor:pointer;display:flex;align-items:center;justify-content:center;
    transition:background-color .12s ease}
  #sangam-titlebar button:hover{background:var(--bg-hover)}
  #sangam-titlebar #sg-close:hover{background:#E81123;color:#fff}
  #sangam-titlebar svg{width:10px;height:10px}
  main{height:100%;display:flex;flex-direction:column;align-items:center;
    justify-content:center;gap:14px;padding:24px;text-align:center}
  /* 84px box with the 256px source at 126px cropped: the glyph (56% of
     the canvas) renders ~71px instead of ~36px, still 2x oversampled
     for retina, and theme-filtered like the app logo. */
  .logo{width:84px;height:84px;border-radius:20px;overflow:hidden;
    display:flex;align-items:center;justify-content:center}
  body.has-logo .logo::before{content:"";flex:none;
    width:84px;height:84px;background-image:var(--sg-logo);
    background-repeat:no-repeat;background-size:126px 126px;
    background-position:center;filter:var(--logo-filter);
    transform:translateY(3px)}
  h1{margin:0;font-size:26px;font-weight:700;letter-spacing:-.01em}
  p{margin:0;font-size:14px;color:var(--text-secondary);max-width:400px;line-height:1.55;
    white-space:pre-wrap;overflow-wrap:anywhere;max-height:34vh;overflow-y:auto}
  /* Honest loading: an indeterminate bar that visibly moves while
     Sangam really is starting — never a fake percentage. */
  .progress{width:220px;max-width:80vw;height:5px;border-radius:99px;
    background:var(--bg-active);overflow:hidden;margin-top:4px}
  .progress-fill{width:40%;height:100%;border-radius:99px;
    background:var(--accent);animation:sg-slide 1.2s ease-in-out infinite}
  @keyframes sg-slide{0%{transform:translateX(-110%)}
    100%{transform:translateX(280%)}}
  @media (prefers-reduced-motion: reduce){
    .progress-fill{animation:none;transform:none;width:40%}}
  .sg-actions{display:flex;gap:10px;justify-content:center}
  .sg-actions button{padding:9px 18px;border:1px solid var(--border);
    border-radius:9px;background:var(--bg-surface);
    color:var(--text-primary);font:inherit;font-size:14px;cursor:pointer}
  .sg-actions #sg-retry-main{background:var(--accent);
    color:var(--on-accent);border-color:var(--accent);font-weight:600}
  button:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
</style>
</head>
<body class="__SANGAM_LOGO_CLASS__">
<div id="sangam-titlebar" role="toolbar" aria-label="Sangam window controls">
  <div class="sg-drag pywebview-drag-region">
    <span class="sg-mark" role="img" aria-label="Sangam" title="Sangam">__SANGAM_LOGO_MARK__</span>
  </div>
  <div class="sg-controls">
    <button type="button" id="sg-min" aria-label="Minimize" title="Minimize">
      <svg viewBox="0 0 10 10" aria-hidden="true"><path d="M0 5h10"
        stroke="currentColor" stroke-width="1"/></svg></button>
    <button type="button" id="sg-close" aria-label="Close" title="Close">
      <svg viewBox="0 0 10 10" aria-hidden="true"><path d="M0 0l10 10M10 0L0 10"
        stroke="currentColor" stroke-width="1"/></svg></button>
  </div>
</div>
<main>
  <div class="logo" aria-hidden="true">__SANGAM_LOGO__</div>
  <h1>Sangam</h1>
  <p id="sg-status" role="status" aria-live="polite">Starting Sangam&hellip;</p>
  <div class="progress" id="sg-spinner" role="progressbar"
    aria-label="Sangam is starting"><div class="progress-fill"></div></div>
  <div class="sg-actions">
    <button type="button" id="sg-retry-main" hidden>Try again</button>
    <button type="button" id="sg-close-main" hidden>Close Sangam</button>
  </div>
</main>
<script>
  function sgApi(){ return (window.pywebview && window.pywebview.api) || null; }
  /* The splash paints before pywebview injects its API, so an early
     click on minimize/close used to do nothing at all — the first
     thing a user tries on a slow start. Queue the call briefly
     until the bridge exists instead of dropping it. */
  /* P51B109-D: when the queue ran out, the bridge rejected/threw,
     or it honestly returned false (minimize/close), the splash
     buttons died silently. Say so in the status line — unless a
     terminal startup error owns it — without refreshing the
     watchdog's freshness clock (startup silence still judges). */
  function sgFail(text){
    /* In the error state the failure words own the status line —
       except a failed Try again/Close, which appends its own line
       so the button never dies silently. */
    if (typeof sgSplashError !== 'undefined' && sgSplashError) {
      var el0 = document.getElementById('sg-status');
      if (el0 && el0.textContent.indexOf(text) === -1) {
        el0.textContent = el0.textContent + '\n' + text;
      }
      return;
    }
    var el = document.getElementById('sg-status');
    if (el) el.textContent = text;
  }
  var sgBusy = {};
  function sgCall(method, cb, failText, falseIsFail){
    /* P51B123-D: one minimize/close at a time — the queue
       below turned a double-click into two destroys. */
    if ((method === 'minimize_window' || method === 'close_window') &&
        sgBusy[method]) return;
    sgBusy[method] = true;
    var done = function(){ sgBusy[method] = false; };
    var tries = 0;
    var attempt = function(){
      var a = sgApi();
      if (a && a[method]) {
        var r;
        try { r = a[method](); }
        catch (e) { done(); sgFail(failText); return; }
        Promise.resolve(r).then(function(v){
          done();
          if (falseIsFail && v === false) { sgFail(failText); return; }
          if (cb) cb(v);
        }).catch(function(){ done(); sgFail(failText); });
        return;
      }
      if (++tries < 50) setTimeout(attempt, 100);
      else { done(); sgFail(failText); }
    };
    attempt();
  }
  document.getElementById('sg-min').addEventListener('click', function(){
    sgCall('minimize_window', null,
      'Sangam could not minimize the window yet. Wait a moment and try again.',
      true);
  });
  /* The splash is a small fixed window (like Android Studio's):
     no maximize — the main window opens at its remembered size
     only when Sangam is ready. */
  var sgCloseFail = 'Sangam could not close the window yet. ' +
    'Wait a moment and try again, or close Sangam from the taskbar.';
  document.getElementById('sg-close-main').addEventListener('click', function(){
    sgCall('close_window', null, sgCloseFail, true);
  });
  document.getElementById('sg-close').addEventListener('click', function(){
    sgCall('close_window', null, sgCloseFail, true);
  });
  document.getElementById('sg-retry-main').addEventListener('click', function(){
    /* Try again: Python restarts or keeps waiting, honestly. The
       error state clears only when Python accepts the retry. */
    sgCall('retry_startup', function (accepted) {
      if (accepted === false) return;
      sgSplashError = false;
      sgLastStatusAt = Date.now();
      var spinner = document.getElementById('sg-spinner');
      if (spinner) spinner.hidden = false;
      var retry = document.getElementById('sg-retry-main');
      if (retry) retry.hidden = true;
      var close = document.getElementById('sg-close-main');
      if (close) close.hidden = true;
      var el = document.getElementById('sg-status');
      if (el) el.textContent = 'Trying again\u2026';
    }, 'Sangam could not try again yet. Wait a moment, or close ' +
       'Sangam and open it again.', true);
  });
  /* P51B112-D: on the splash there are no tabs yet, but Chrome's
     close/new-window/tab keys must still not reach the webview
     default or die silently during a slow start. */
  document.addEventListener('keydown', function (ev) {
    /* Keyboard: Esc closes the splash, Enter tries again when a
       failure is showing (unless focus is on a button, where Enter
       already presses that button). */
    if (ev.key === 'Escape' && !ev.repeat) {
      ev.preventDefault(); ev.stopPropagation();
      document.getElementById('sg-close').click();
      return;
    }
    if (ev.key === 'Enter' && !ev.repeat &&
        typeof sgSplashError !== 'undefined' && sgSplashError &&
        !(ev.target && ev.target.tagName === 'BUTTON')) {
      ev.preventDefault(); ev.stopPropagation();
      document.getElementById('sg-retry-main').click();
      return;
    }
    /* P51B118-D: F11 and the rest of the Chrome tab keys
       (Ctrl+Tab / PgUp / PgDn / 1-9 / Shift+T) also died
       silently or reached the webview default on the splash. */
    if (ev.key === 'F11') {
      ev.preventDefault(); ev.stopPropagation();
      if (!ev.repeat) {
        sgFail('Sangam is still starting. Full screen opens after Sangam loads.');
      }
      return;
    }
    var mod = ev.ctrlKey || ev.metaKey;
    if (!mod || ev.altKey) return;
    var k = (ev.key || '').toLowerCase();
    if (k === 'w' || k === 'n' || k === 't' ||
        ev.key === 'Tab' || ev.key === 'PageDown' ||
        ev.key === 'PageUp' || /^[1-9]$/.test(ev.key || '')) {
      ev.preventDefault(); ev.stopPropagation();
      sgFail('Sangam is still starting. Tabs open after you sign in.');
    }
  }, true);
  var sgSplashError = false;
  var sgSplashSlow = false;
  /* P51B100-D: freshness of the last status Python sent. Bootstrap
     progress lands every ~10s and the slow escalation refreshes
     with it, so the page watchdog must judge silence, not total
     time: at 45s it used to overwrite fresh progress with its
     generic line, progress overwrote it back 5s later, and the
     two flipped (aria-live chattering) until ready/escalation.
     The other side: a slow state suppressed the watchdog
     forever, so if Python hung after escalating, the elapsed
     time and log tail froze on screen with no sign. */
  var sgSplashStarted = Date.now();
  var sgLastStatusAt = sgSplashStarted;
  var sgLastStatusText = '';
  window.__sangamSplashStatus = function (text, kind) {
    if (sgSplashError && kind !== 'error') return;  // error is terminal
    sgLastStatusAt = Date.now();
    sgLastStatusText = text;
    sgSplashSlow = kind === 'slow';
    var el = document.getElementById('sg-status');
    if (el) el.textContent = text;
    if (kind === 'error') {
      sgSplashError = true;
      // Plain failure state: spinner stops (it is not still working),
      // the one useful action appears and takes focus.
      var spinner = document.getElementById('sg-spinner');
      if (spinner) spinner.hidden = true;
      var retry = document.getElementById('sg-retry-main');
      if (retry) { retry.hidden = false; retry.focus(); }
      var close = document.getElementById('sg-close-main');
      if (close) close.hidden = false;
    } else if (kind === 'slow') {
      // Alive but never ready (bootstrap escalation, log tail in the
      // text): keep the spinner (it is still trying) but offer Close.
      var slowClose = document.getElementById('sg-close-main');
      if (slowClose) slowClose.hidden = false;
    }
  };
  /* Page-side watchdog: this timer lives in the splash page itself,
     so it fires even if Python/bootstrap is hung and no status ever
     arrives through evaluate_js (the white "not responding" first
     open). At 45s still on the splash, say so plainly, offer Close,
     and name the log — then keep the elapsed time honest. Navigating
     to Sangam destroys this page and the timer with it; an error
     state already shown is never overwritten. */
  var sgWatchdog = function () {
    /* P51B76-D + P51B100-D: never overwrite a FRESH bootstrap
       status (progress every ~10s, slow escalation with the log
       tail refreshed alongside) — but silence past 35s means
       Python/bootstrap is hung, whatever the last kind was, so
       say so plainly, keep the slow log tail on screen, and keep
       the elapsed time honest. */
    if (sgSplashError) return;
    var now = Date.now();
    if (now - sgLastStatusAt <= 35000) return;
    var secs = Math.round((now - sgSplashStarted) / 1000);
    var stale = Math.round((now - sgLastStatusAt) / 1000);
    var el = document.getElementById('sg-status');
    if (el) el.textContent =
      (sgSplashSlow && sgLastStatusText ? sgLastStatusText + '\n' : '') +
      'Still starting\u2026 (' + secs + 's) ' +
      (sgLastStatusText ? 'No update for ' + stale + 's. ' : '') +
      'Sangam can take a minute on the first start. Keep this ' +
      'window open.\n' +
      'If it does not open, close Sangam and open it again. The log ' +
      'SangamData/logs/desktop-backend.log (next to Sangam.exe) says why.';
    var close = document.getElementById('sg-close-main');
    if (close) close.hidden = false;
    /* No Try again here: Python has not declared a failure, so
       there is nothing to retry yet — the button used to accept
       the click, say "Trying again…", and do nothing. Try again
       appears only with a real error from Python. */
  };
  setTimeout(function () {
    sgWatchdog();
    setInterval(sgWatchdog, 5000);
  }, 45000);
</script>
</body>
</html>
"""


def splash_html(logo_data_uri: str | None = None) -> str:
    """Splash page with the current Sangam logo embedded.

    ``SPLASH_HTML`` keeps a text fallback; the shell passes the real
    ``assets/icon-512.png`` as a data URI (the splash has no server yet,
    so a relative <img> could not load)."""
    if logo_data_uri and logo_data_uri.startswith("data:image/png;base64,"):
        # Embedded once, as the --sg-logo CSS variable both the mark
        # and the big logo paint from; no <img> copies to decode twice.
        return (_SPLASH_TEMPLATE
                .replace("__SANGAM_LOGO_CSS__", f'url("{logo_data_uri}")')
                .replace("__SANGAM_LOGO_CLASS__", "has-logo")
                .replace("__SANGAM_LOGO_MARK__", "")
                .replace("__SANGAM_LOGO__", ""))
    return (_SPLASH_TEMPLATE
            .replace("__SANGAM_LOGO_CSS__", "none")
            .replace("__SANGAM_LOGO_CLASS__", "no-logo")
            .replace("__SANGAM_LOGO_MARK__", "S")
            .replace("__SANGAM_LOGO__", "S"))


SPLASH_HTML = splash_html()
