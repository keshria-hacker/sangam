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

TITLEBAR_HEIGHT_PX = 40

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
    ':root{--sangam-titlebar-h:40px}',
    'html.sangam-desktop body{padding-top:var(--sangam-titlebar-h);box-sizing:border-box}',
    'html.sangam-desktop .app-shell{height:calc(100vh - var(--sangam-titlebar-h));',
    'height:calc(100dvh - var(--sangam-titlebar-h))}',
    '#sangam-titlebar{position:fixed;top:0;left:0;right:0;height:var(--sangam-titlebar-h);',
    'z-index:2147483000;display:flex;align-items:stretch;user-select:none;',
    '-webkit-user-select:none;background:var(--bg-surface,#F8F3E8);',
    'color:var(--text-primary,#262019);border-bottom:1px solid var(--border,transparent);',
    "font-family:var(--font-body,'Inter',ui-sans-serif,system-ui,sans-serif)}",
    '#sangam-titlebar .sg-drag{flex:none;display:flex;align-items:center;gap:8px;',
    'padding:0 8px 0 14px;min-width:0}',
    /* Chrome-style merged row: the real tab strip lives in this bar. */
    '#sangam-titlebar #tabStrip{flex:1;min-width:0;height:var(--sangam-titlebar-h);',
    'padding:4px 4px 0;border-bottom:none;background:transparent !important;',
    'align-items:flex-end;overflow:hidden}',
    '#sangam-titlebar #tabStrip .tab-list{overflow-x:auto;scrollbar-width:none}',
    '#sangam-titlebar #tabStrip .tab-list::-webkit-scrollbar{display:none}',
    'html.sangam-desktop.sg-tabs-hidden #sangam-titlebar #tabStrip{display:none}',
    'html.sangam-desktop.sg-tabs-hidden #sangam-titlebar .sg-drag{flex:1}',
    '#sangam-titlebar .sg-mark{width:18px;height:18px;flex:none;border-radius:5px;',
    'display:flex;align-items:center;justify-content:center;',
    'background:var(--accent,#8A4B12);color:var(--on-accent,#FFF9F0);',
    'font-size:11px;font-weight:700;line-height:1}',
    '#sangam-titlebar .sg-name{font-size:13px;font-weight:600;letter-spacing:.01em;',
    'white-space:nowrap;overflow:hidden;text-overflow:ellipsis}',
    '#sangam-titlebar .sg-controls{display:flex;align-items:stretch;flex:none}',
    '#sangam-titlebar button{width:46px;height:var(--sangam-titlebar-h);border:none;',
    'background:transparent;color:inherit;cursor:pointer;display:flex;',
    'align-items:center;justify-content:center;padding:0;border-radius:0}',
    '#sangam-titlebar button:hover{background:var(--bg-hover,rgba(0,0,0,.06))}',
    '#sangam-titlebar button:active{background:var(--bg-active,rgba(0,0,0,.1))}',
    '#sangam-titlebar button:focus-visible{outline:2px solid var(--accent,#8A4B12);',
    'outline-offset:-2px}',
    '#sangam-titlebar #sg-close:hover{background:#E81123;color:#fff}',
    '#sangam-titlebar #sg-close:active{background:#C50F1F;color:#fff}',
    '#sangam-titlebar svg{width:10px;height:10px;flex:none}',
    '.sg-resize{position:fixed;z-index:2147482999}',
    '.sg-resize[data-dir="n"]{top:0;left:8px;right:8px;height:5px;cursor:ns-resize}',
    '.sg-resize[data-dir="s"]{bottom:0;left:8px;right:8px;height:5px;cursor:ns-resize}',
    '.sg-resize[data-dir="w"]{left:0;top:8px;bottom:8px;width:5px;cursor:ew-resize}',
    '.sg-resize[data-dir="e"]{right:0;top:8px;bottom:8px;width:5px;cursor:ew-resize}',
    '.sg-resize[data-dir="nw"]{top:0;left:0;width:10px;height:10px;cursor:nwse-resize}',
    '.sg-resize[data-dir="se"]{bottom:0;right:0;width:10px;height:10px;cursor:nwse-resize}',
    '.sg-resize[data-dir="ne"]{top:0;right:0;width:10px;height:10px;cursor:nesw-resize}',
    '.sg-resize[data-dir="sw"]{bottom:0;left:0;width:10px;height:10px;cursor:nesw-resize}',
    'html.sangam-maximized .sg-resize{display:none}'
  ].join('');
  document.head.appendChild(style);

  var bar = document.createElement('div');
  bar.id = 'sangam-titlebar';
  bar.setAttribute('role', 'toolbar');
  bar.setAttribute('aria-label', 'Sangam window controls');
  bar.innerHTML =
    '<div class="sg-drag pywebview-drag-region">' +
    '<span class="sg-mark" aria-hidden="true">S</span>' +
    '<span class="sg-name">Sangam</span></div>' +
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
    var syncTabs = function () {
      var shell = document.querySelector('.app-shell');
      var inApp = !!shell && !shell.hasAttribute('inert') &&
        getComputedStyle(shell).display !== 'none';
      document.documentElement.classList.toggle('sg-tabs-hidden', !inApp);
    };
    syncTabs();
    new MutationObserver(syncTabs).observe(document.body, {
      attributes: true, subtree: true,
      attributeFilter: ['inert', 'class', 'style', 'hidden']
    });
  }

  var maxBtn = bar.querySelector('#sg-max');
  var ICON_MAX = maxBtn.innerHTML;
  var ICON_RESTORE =
    '<svg viewBox="0 0 10 10" aria-hidden="true">' +
    '<rect x="2.5" y="0.5" width="7" height="7" fill="none" stroke="currentColor"/>' +
    '<path d="M0.5 2.5v7h7" fill="none" stroke="currentColor"/></svg>';
  window.__sangamSetMaximized = function (maximized) {
    document.documentElement.classList.toggle('sangam-maximized', !!maximized);
    maxBtn.innerHTML = maximized ? ICON_RESTORE : ICON_MAX;
    maxBtn.setAttribute('aria-label', maximized ? 'Restore' : 'Maximize');
    maxBtn.title = maximized ? 'Restore' : 'Maximize';
  };

  bar.querySelector('#sg-min').addEventListener('click', function () {
    if (api()) api().minimize_window();
  });
  maxBtn.addEventListener('click', function () {
    if (api()) api().toggle_maximize().then(window.__sangamSetMaximized);
  });
  bar.querySelector('#sg-close').addEventListener('click', function () {
    if (api()) api().close_window();
  });
  bar.querySelector('.sg-drag').addEventListener('dblclick', function () {
    if (api()) api().toggle_maximize().then(window.__sangamSetMaximized);
  });

  // Edge/corner resize handles for the frameless window.
  ['n', 's', 'e', 'w', 'ne', 'nw', 'se', 'sw'].forEach(function (dir) {
    var handle = document.createElement('div');
    handle.className = 'sg-resize';
    handle.dataset.dir = dir;
    handle.setAttribute('aria-hidden', 'true');
    document.body.appendChild(handle);
    handle.addEventListener('pointerdown', function (ev) {
      if (!api() || document.documentElement.classList.contains('sangam-maximized')) return;
      ev.preventDefault();
      var startX = ev.screenX, startY = ev.screenY;
      api().window_geometry().then(function (geo) {
        if (!geo) return;
        var pending = null;
        var move = function (e) {
          var dx = e.screenX - startX, dy = e.screenY - startY;
          var w = geo.width, h = geo.height, x = geo.x, y = geo.y;
          if (dir.indexOf('e') >= 0) w = geo.width + dx;
          if (dir.indexOf('s') >= 0) h = geo.height + dy;
          if (dir.indexOf('w') >= 0) { w = geo.width - dx; x = geo.x + dx; }
          if (dir.indexOf('n') >= 0) { h = geo.height - dy; y = geo.y + dy; }
          if (pending) return;
          pending = requestAnimationFrame(function () {
            pending = null;
            if (api()) api().resize_to(Math.round(w), Math.round(h),
                                       Math.round(x), Math.round(y));
          });
        };
        var up = function () {
          window.removeEventListener('pointermove', move, true);
          window.removeEventListener('pointerup', up, true);
        };
        window.addEventListener('pointermove', move, true);
        window.addEventListener('pointerup', up, true);
      });
    });
  });

  // Links that leave Sangam open in the user's browser only when the
  // user clicks them; Sangam itself never leaves this window.
  document.addEventListener('click', function (ev) {
    var link = ev.target.closest ? ev.target.closest('a[href]') : null;
    if (!link) return;
    var url;
    try { url = new URL(link.href, window.location.href); } catch (e) { return; }
    if ((url.protocol === 'http:' || url.protocol === 'https:') &&
        url.origin !== window.location.origin) {
      ev.preventDefault();
      if (api()) api().open_external(url.href);
    }
  }, true);
  var nativeOpen = window.open;
  window.open = function (url) {
    if (url) {
      try {
        var parsed = new URL(url, window.location.href);
        if (parsed.origin !== window.location.origin &&
            (parsed.protocol === 'http:' || parsed.protocol === 'https:')) {
          if (api()) api().open_external(parsed.href);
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
SPLASH_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Sangam</title>
<style>
  :root{
    --bg-surface:#F8F3E8; --bg-base:#F3EDE0; --bg-hover:#EFE7D6;
    --bg-active:#E9DFCB; --border:#DFD3BC; --text-primary:#262019;
    --text-secondary:#6B5D43; --accent:#8A4B12; --on-accent:#FFF9F0;
    color-scheme:light;
  }
  @media (prefers-color-scheme: dark){
    :root{
      --bg-surface:#23201B; --bg-base:#1C1A17; --bg-hover:#302B23;
      --bg-active:#353027; --border:#3D382E; --text-primary:#EFE7D8;
      --text-secondary:#B4A88F; --accent:#DFA66B; --on-accent:#241A12;
      color-scheme:dark;
    }
  }
  *{box-sizing:border-box}
  html,body{height:100%;margin:0}
  body{
    background:var(--bg-base); color:var(--text-primary);
    font-family:'Inter',ui-sans-serif,system-ui,-apple-system,sans-serif;
    padding-top:40px; overflow:hidden; user-select:none; -webkit-user-select:none;
  }
  #sangam-titlebar{position:fixed;top:0;left:0;right:0;height:40px;display:flex;
    align-items:stretch;background:var(--bg-surface);
    border-bottom:1px solid var(--border)}
  #sangam-titlebar .sg-drag{flex:1;display:flex;align-items:center;gap:8px;padding:0 14px}
  #sangam-titlebar .sg-mark{width:18px;height:18px;border-radius:5px;display:flex;
    align-items:center;justify-content:center;background:var(--accent);
    color:var(--on-accent);font-size:11px;font-weight:700}
  #sangam-titlebar .sg-name{font-size:13px;font-weight:600}
  #sangam-titlebar .sg-controls{display:flex}
  #sangam-titlebar button{width:46px;height:40px;border:none;background:transparent;
    color:inherit;cursor:pointer;display:flex;align-items:center;justify-content:center}
  #sangam-titlebar button:hover{background:var(--bg-hover)}
  #sangam-titlebar #sg-close:hover{background:#E81123;color:#fff}
  #sangam-titlebar svg{width:10px;height:10px}
  main{height:100%;display:flex;flex-direction:column;align-items:center;
    justify-content:center;gap:14px;padding:24px;text-align:center}
  .logo{width:64px;height:64px;border-radius:18px;background:var(--accent);
    color:var(--on-accent);display:flex;align-items:center;justify-content:center;
    font-size:32px;font-weight:700}
  h1{margin:0;font-size:26px;font-weight:700;letter-spacing:-.01em}
  p{margin:0;font-size:14px;color:var(--text-secondary);max-width:420px;line-height:1.55}
  .spinner{width:26px;height:26px;border-radius:50%;margin-top:6px;
    border:3px solid var(--border);border-top-color:var(--accent);
    animation:spin .9s linear infinite}
  @keyframes spin{to{transform:rotate(360deg)}}
  @media (prefers-reduced-motion: reduce){.spinner{animation:none}}
</style>
</head>
<body>
<div id="sangam-titlebar" role="toolbar" aria-label="Sangam window controls">
  <div class="sg-drag pywebview-drag-region">
    <span class="sg-mark" aria-hidden="true">S</span>
    <span class="sg-name">Sangam</span>
  </div>
  <div class="sg-controls">
    <button type="button" id="sg-min" aria-label="Minimize" title="Minimize">
      <svg viewBox="0 0 10 10" aria-hidden="true"><path d="M0 5h10"
        stroke="currentColor" stroke-width="1"/></svg></button>
    <button type="button" id="sg-max" aria-label="Maximize" title="Maximize">
      <svg viewBox="0 0 10 10" aria-hidden="true"><rect x="0.5" y="0.5"
        width="9" height="9" fill="none" stroke="currentColor"/></svg></button>
    <button type="button" id="sg-close" aria-label="Close" title="Close">
      <svg viewBox="0 0 10 10" aria-hidden="true"><path d="M0 0l10 10M10 0L0 10"
        stroke="currentColor" stroke-width="1"/></svg></button>
  </div>
</div>
<main>
  <div class="logo" aria-hidden="true">S</div>
  <h1>Sangam</h1>
  <p id="sg-status">Starting Sangam&hellip;</p>
  <div class="spinner" aria-hidden="true"></div>
</main>
<script>
  function sgApi(){ return (window.pywebview && window.pywebview.api) || null; }
  document.getElementById('sg-min').addEventListener('click', function(){
    if (sgApi()) sgApi().minimize_window();
  });
  document.getElementById('sg-max').addEventListener('click', function(){
    if (sgApi()) sgApi().toggle_maximize();
  });
  document.getElementById('sg-close').addEventListener('click', function(){
    if (sgApi()) sgApi().close_window();
  });
  window.__sangamSplashStatus = function (text) {
    var el = document.getElementById('sg-status');
    if (el) el.textContent = text;
  };
</script>
</body>
</html>
"""
