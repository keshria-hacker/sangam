"""P51B118-D: desktop title bar / merged tab row plain states, round 2.

Probed before fixing (Node DOM stub executing TITLEBAR_JS, plus the
splash script executed the same way):
- toggle_maximize / toggle_fullscreen return the new STATE, and the
  shell returns the unchanged state when the toggle could not happen
  (no window, backend without it, a caught raise) — so the
  P51B109-D reject-only failure word never fired for the real
  failures and Maximize/F11 looked dead. The maximize button in
  full screen exits full screen in the shell, but nothing resynced
  the JS flag: the label kept saying "Exit full screen", resize
  handles stayed hidden, Escape would re-enter full screen.
- Split view: both panes carry aria-selected="true", so Ctrl+W
  said "Chat stays open." while a closable tool tab was active
  beside Chat, and Ctrl+Tab stepped from the beside tab. A pinned
  tool tab was also blamed on Chat. With no active tab,
  Ctrl+Shift+Tab / Ctrl+PgUp landed on the second-last tab.
- Escape in full screen exited full screen even with a dialog
  open or an IME composition in progress, eating the key the
  dialog/composition owned.
- Resize-edge grabs died silently (bridge late, geometry
  unreadable, shell refusing the resize); the wheel over the
  overflowing tab row did nothing (hidden scrollbar); a menu
  pref double-click sent the same wanted value twice; the splash
  maximize button and F11 / Ctrl+Tab / PgDn / 1-9 / Shift+T died
  silently during a slow start.
"""
import json
import shutil
import subprocess

import pytest

from desktop import shell
from desktop.titlebar import SPLASH_HTML, TITLEBAR_JS

HARNESS = r'''
'use strict';
const fs = require('fs');
const src = fs.readFileSync(process.argv[2], 'utf8');
class El {
  constructor(tag) {
    this.tagName = (tag || 'div').toUpperCase();
    this.children = []; this.parentNode = null;
    this.attrs = {}; this.listeners = {}; this.dataset = {};
    this.style = {}; this._text = ''; this._html = '';
    this.className = ''; this.id = ''; this.hidden = false; this.title = '';
    this.scrollLeft = 0; this.scrollWidth = 0; this.clientWidth = 0;
    this.classList = {
      _s: new Set(),
      add(c) { this._s.add(c); }, remove(c) { this._s.delete(c); },
      contains(c) { return this._s.has(c); },
      toggle(c, force) { if (force === undefined) force = !this._s.has(c);
        force ? this._s.add(c) : this._s.delete(c); return force; },
    };
  }
  setAttribute(k, v) { this.attrs[k] = String(v); if (k === 'id') this.id = v;
    if (k === 'class') this.className = v; }
  getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
  hasAttribute(k) { return k in this.attrs; }
  removeAttribute(k) { delete this.attrs[k]; }
  appendChild(c) { c.parentNode = this; this.children.push(c); register(c); return c; }
  insertBefore(c, ref) { c.parentNode = this;
    const i = this.children.indexOf(ref);
    i < 0 ? this.children.push(c) : this.children.splice(i, 0, c);
    register(c); return c; }
  remove() { if (this.parentNode) { const i = this.parentNode.children.indexOf(this);
    if (i >= 0) this.parentNode.children.splice(i, 1); this.parentNode = null; } }
  addEventListener(t, fn) { (this.listeners[t] = this.listeners[t] || []).push(fn); }
  removeEventListener(t, fn) { const a = this.listeners[t] || [];
    const i = a.indexOf(fn); if (i >= 0) a.splice(i, 1); }
  dispatch(t, ev) { ev = ev || {}; ev.target = ev.target || this;
    ev.preventDefault = ev.preventDefault || (() => { ev._pd = true; });
    ev.stopPropagation = ev.stopPropagation || (() => { ev._sp = true; });
    (this.listeners[t] || []).slice().forEach(fn => fn(ev)); return ev; }
  click() { this.clicked = (this.clicked || 0) + 1; this.dispatch('click', {}); }
  focus() { doc.activeElement = this; }
  contains(o) { let n = o; while (n) { if (n === this) return true; n = n.parentNode; } return false; }
  closest(sel) { let n = this; while (n) { if (match(n, sel)) return n; n = n.parentNode; } return null; }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
  querySelectorAll(sel) {
    const parts = sel.trim().split(/\s+/);
    let cur = [this];
    for (const part of parts) {
      const next = [];
      for (const root of cur) walk(root, el => { if (el !== root && match(el, part)) next.push(el); });
      cur = next;
    }
    return cur;
  }
  set innerHTML(html) {
    this._html = html; this.children = [];
    const re = /<(\/?)(\w+)((?:\s+[\w-]+(?:="[^"]*")?)*)\s*>/g; let m;
    const stack = [this];
    const voidTags = new Set(['img', 'br', 'input', 'path', 'rect']);
    while ((m = re.exec(html))) {
      if (m[1]) { if (stack.length > 1) stack.pop(); continue; }
      const el = new El(m[2]);
      const attrRe = /([\w-]+)(?:="([^"]*)")?/g; let a;
      while ((a = attrRe.exec(m[3]))) el.setAttribute(a[1], a[2] || '');
      if (el.attrs.class) el.className = el.attrs.class;
      stack[stack.length - 1].appendChild(el);
      if (!voidTags.has(m[2])) stack.push(el);
    }
  }
  get innerHTML() { return this._html; }
  set textContent(t) { this._text = String(t); this.children = []; }
  get textContent() { return this._text + this.children.map(c => c.textContent).join(''); }
}
function walk(el, fn) { fn(el); el.children.forEach(c => walk(c, fn)); }
function match(el, sel) {
  // support comma lists at top level for closest/query in new code
  if (sel.includes(',')) return sel.split(',').some(s => match(el, s.trim()));
  let rest = sel;
  const tag = rest.match(/^[a-zA-Z][\w-]*/);
  if (tag) { if (el.tagName !== tag[0].toUpperCase()) return false; rest = rest.slice(tag[0].length); }
  while (rest) {
    let m;
    if ((m = rest.match(/^#([\w-]+)/))) { if (el.id !== m[1]) return false; }
    else if ((m = rest.match(/^\.([\w-]+)/))) {
      const cls = (el.className || '').split(/\s+/);
      if (!cls.includes(m[1]) && !el.classList.contains(m[1])) return false;
    } else if ((m = rest.match(/^\[([\w-]+)(?:="([^"]*)")?\]/))) {
      if (!(m[1] in el.attrs)) return false;
      if (m[2] !== undefined && el.attrs[m[1]] !== m[2]) return false;
    } else return false;
    rest = rest.slice(m[0].length);
  }
  return true;
}
let registry = {};
function register(el) { walk(el, e => { if (e.id) registry[e.id] = e; }); }
function makeWorld(api) {
  registry = {};
  const docEl = new El('html'); const head = new El('head'); const body = new El('body');
  docEl.appendChild(head); docEl.appendChild(body);
  const shellEl = new El('div'); shellEl.className = 'app-shell'; body.appendChild(shellEl);
  const strip = new El('div'); strip.id = 'tabStrip'; strip.className = 'tab-strip';
  strip.setAttribute('role', 'tablist');
  const mainTab = new El('div'); mainTab.id = 'mainTab';
  mainTab.className = 'tab tab-pinned tab-active';
  mainTab.setAttribute('role', 'tab'); mainTab.setAttribute('aria-selected', 'true');
  mainTab.setAttribute('data-tab-id', 'main');
  const list = new El('div'); list.className = 'tab-list'; list.id = 'toolTabList';
  const add = new El('button'); add.id = 'tabAdd'; add.className = 'tab-add';
  strip.appendChild(mainTab); strip.appendChild(list); strip.appendChild(add);
  shellEl.appendChild(strip);
  const auth = new El('div'); auth.id = 'authOverlay';
  auth.className = 'auth-overlay hidden'; body.appendChild(auth);
  const doc = {
    documentElement: docEl, head, body, activeElement: body, _listeners: {},
    createElement: t => new El(t),
    getElementById: id => registry[id] || null,
    querySelector: sel => docEl.querySelector(sel),
    querySelectorAll: sel => docEl.querySelectorAll(sel),
    addEventListener(t, fn) { (this._listeners[t] = this._listeners[t] || []).push(fn); },
    removeEventListener(t, fn) { const a = this._listeners[t] || [];
      const i = a.indexOf(fn); if (i >= 0) a.splice(i, 1); },
    dispatch(t, ev) { ev.target = ev.target || body;
      ev.preventDefault = ev.preventDefault || (() => { ev._pd = true; });
      ev.stopPropagation = ev.stopPropagation || (() => { ev._sp = true; });
      (this._listeners[t] || []).slice().forEach(fn => fn(ev)); return ev; },
  };
  global.document = doc; global.doc = doc;
  const win = {
    pywebview: api ? { api } : undefined,
    location: { href: 'http://127.0.0.1:8001/', origin: 'http://127.0.0.1:8001' },
    innerWidth: 1280, _listeners: {},
    addEventListener(t, fn) { (this._listeners[t] = this._listeners[t] || []).push(fn); },
    removeEventListener(t, fn) { const a = this._listeners[t] || [];
      const i = a.indexOf(fn); if (i >= 0) a.splice(i, 1); },
    dispatch(t, ev) { ev = ev || {}; ev.target = ev.target || body;
      ev.preventDefault = ev.preventDefault || (() => { ev._pd = true; });
      ev.stopPropagation = ev.stopPropagation || (() => { ev._sp = true; });
      (this._listeners[t] || []).slice().forEach(fn => fn(ev)); return ev; },
    open: () => null,
  };
  global.window = win;
  global.MutationObserver = class { observe() {} disconnect() {} };
  global.getComputedStyle = () => ({ display: 'flex' });
  global.requestAnimationFrame = fn => { fn(); return 1; };
  global.cancelAnimationFrame = () => {};
  eval(src);
  return { doc, win, body, mainTab, list, strip };
}
function addTab(w, id, opts) {
  opts = opts || {};
  const el = new El('div');
  el.className = 'tab' + (opts.active ? ' tab-active' : '') + (opts.pinned ? ' tab-pinned' : '');
  el.id = 'tab-' + id;
  el.setAttribute('role', 'tab');
  el.setAttribute('aria-selected', String(!!opts.selected));
  el.setAttribute('data-tab-id', id);
  if (opts.beside) el.setAttribute('data-beside', '');
  if (!opts.pinned) {
    const close = new El('button'); close.className = 'tab-close';
    el.appendChild(close); el._close = close;
  }
  w.list.appendChild(el);
  return el;
}
const tick = ms => new Promise(r => setTimeout(r, ms || 30));
function statusText(w) {
  const el = w.doc.getElementById('sg-titlebar-status');
  return el ? (el.hidden ? '(hidden) ' : '') + el.textContent : '(no status element)';
}
const out = {};
(async () => {
  // 1. Maximize button exits full screen: label/flag must follow.
  let fsState = true;
  let w = makeWorld({
    toggle_maximize: () => { fsState = false; return Promise.resolve(false); },
    is_fullscreen: () => Promise.resolve(fsState),
  });
  w.win.__sangamSetFullscreen(true);
  w.doc.getElementById('sg-max').click(); await tick();
  out.fs_exit_via_max_label = w.doc.getElementById('sg-max').getAttribute('aria-label');
  out.fs_exit_via_max_flag = !!w.win.__sgFullscreen;
  out.fs_exit_via_max_class = w.doc.documentElement.classList.contains('sangam-fullscreen');

  // 2. Maximize failure (state unchanged) must say plainly.
  w = makeWorld({
    toggle_maximize: () => Promise.resolve(false),
    is_fullscreen: () => Promise.resolve(false),
  });
  w.doc.getElementById('sg-max').click(); await tick();
  out.max_fail_status = statusText(w);
  // success still flips label, no status
  w = makeWorld({
    toggle_maximize: () => Promise.resolve(true),
    is_fullscreen: () => Promise.resolve(false),
  });
  w.doc.getElementById('sg-max').click(); await tick();
  out.max_ok_label = w.doc.getElementById('sg-max').getAttribute('aria-label');
  out.max_ok_status = statusText(w);

  // 3. F11 failure (state unchanged) must say plainly; success flips.
  w = makeWorld({ toggle_fullscreen: () => Promise.resolve(false) });
  w.doc.dispatch('keydown', { key: 'F11' }); await tick();
  out.f11_fail_status = statusText(w);
  out.f11_fail_flag = !!w.win.__sgFullscreen;
  w = makeWorld({ toggle_fullscreen: () => Promise.resolve(true) });
  w.doc.dispatch('keydown', { key: 'F11' }); await tick();
  out.f11_ok_flag = !!w.win.__sgFullscreen;
  out.f11_ok_status = statusText(w);

  // 4. Split view: beside Chat (aria-selected) + active tool tab.
  w = makeWorld({});
  w.mainTab.className = 'tab tab-pinned';
  w.mainTab.setAttribute('data-beside', '');
  const tool = addTab(w, 'notes', { active: true, selected: true });
  w.doc.dispatch('keydown', { key: 'w', ctrlKey: true }); await tick();
  out.split_ctrl_w_close_clicked = !!(tool._close && tool._close.clicked);
  out.split_ctrl_w_status = statusText(w);
  w.doc.dispatch('keydown', { key: 'Tab', ctrlKey: true }); await tick();
  out.split_ctrl_tab_main_clicked = !!w.mainTab.clicked;
  out.split_ctrl_tab_tool_clicked = !!tool.clicked;

  // 5. Pinned tool tab active: Ctrl+W wording must not blame Chat.
  w = makeWorld({});
  w.mainTab.className = 'tab tab-pinned';
  w.mainTab.setAttribute('aria-selected', 'false');
  addTab(w, 'notes', { active: true, selected: true, pinned: true });
  w.doc.dispatch('keydown', { key: 'w', ctrlKey: true }); await tick();
  out.pinned_tool_ctrl_w_status = statusText(w);

  // 6. No active/selected tab: Ctrl+Shift+Tab / Ctrl+PgUp -> last tab.
  w = makeWorld({});
  w.mainTab.className = 'tab tab-pinned';
  w.mainTab.setAttribute('aria-selected', 'false');
  const t2 = addTab(w, 'a', {});
  const t3 = addTab(w, 'b', {});
  w.doc.dispatch('keydown', { key: 'Tab', ctrlKey: true, shiftKey: true }); await tick();
  out.noactive_shift_tab_last = !!t3.clicked;
  out.noactive_shift_tab_mid = !!t2.clicked;
  w.doc.dispatch('keydown', { key: 'PageUp', ctrlKey: true }); await tick();
  out.noactive_pgup_last = !!t3.clicked;

  // 7. Escape in full screen with a dialog open / IME composing:
  //    the dialog/composition owns Escape, full screen stays.
  let fsCalls = 0;
  w = makeWorld({ toggle_fullscreen: () => { fsCalls++; return Promise.resolve(false); } });
  w.win.__sangamSetFullscreen(true);
  const dlg = new El('dialog'); dlg.setAttribute('open', ''); w.body.appendChild(dlg);
  const ev1 = w.doc.dispatch('keydown', { key: 'Escape' }); await tick();
  out.esc_dialog_fs_calls = fsCalls;
  out.esc_dialog_prevented = !!ev1._pd;
  dlg.remove();
  w.win.__sangamSetFullscreen(true);
  const ev2 = w.doc.dispatch('keydown', { key: 'Escape', isComposing: true }); await tick();
  out.esc_ime_fs_calls = fsCalls;
  out.esc_ime_prevented = !!ev2._pd;
  w.win.__sangamSetFullscreen(true);
  const ev3 = w.doc.dispatch('keydown', { key: 'Escape' }); await tick();
  out.esc_plain_fs_calls = fsCalls;

  // 8. Resize grab failures say plainly once.
  w = makeWorld({ window_geometry: () => Promise.reject(new Error('boom')),
                  resize_to: () => Promise.resolve(true) });
  let handle = w.body.querySelectorAll('.sg-resize')[0];
  handle.dispatch('pointerdown', { button: 0, pointerId: 1, screenX: 10, screenY: 10 });
  await tick();
  out.resize_geo_reject_status = statusText(w);
  w = makeWorld({ window_geometry: () => Promise.resolve(null),
                  resize_to: () => Promise.resolve(true) });
  handle = w.body.querySelectorAll('.sg-resize')[0];
  handle.dispatch('pointerdown', { button: 0, pointerId: 1, screenX: 10, screenY: 10 });
  await tick();
  out.resize_geo_null_status = statusText(w);
  w = makeWorld({ window_geometry: () => Promise.resolve({ x: 0, y: 0, width: 1000, height: 700 }),
                  resize_to: () => Promise.resolve(false) });
  handle = w.body.querySelectorAll('.sg-resize')[2]; // e
  handle.dispatch('pointerdown', { button: 0, pointerId: 1, screenX: 10, screenY: 10 });
  await tick();
  w.win.dispatch('pointermove', { pointerId: 1, screenX: 60, screenY: 10 });
  await tick();
  out.resize_refused_status = statusText(w);
  w.win.dispatch('pointerup', { pointerId: 1, screenX: 60, screenY: 10 });
  await tick();

  // 9. Wheel over overflowing tab list scrolls tabs (Chrome).
  w = makeWorld({});
  w.list.scrollWidth = 900; w.list.clientWidth = 300; w.list.scrollLeft = 0;
  const wev = w.list.dispatch('wheel', { deltaY: 120, deltaX: 0 });
  // wheel listener may be on strip (bubbling in real DOM); try strip too
  if (!w.list.scrollLeft) w.strip.dispatch('wheel', { deltaY: 120, deltaX: 0, target: w.list });
  out.wheel_scroll_left = w.list.scrollLeft;

  // 10. Geometry / no Sangam word in the merged row.
  const barHtml = (() => { const ww = makeWorld({}); return ww.doc.getElementById('sangam-titlebar').innerHTML; })();
  out.row_has_sangam_word_text = />\s*Sangam\s*</.test(barHtml);

  // 11. Menu Full screen failure keeps menu + check, says plainly;
  //     success closes the menu.
  w = makeWorld({
    get_desktop_prefs: () => Promise.resolve(
      { always_on_top: false, start_maximized: false, remember_window: true }),
    is_fullscreen: () => Promise.resolve(false),
    toggle_fullscreen: () => Promise.resolve(false),
  });
  let bar11 = w.doc.getElementById('sangam-titlebar');
  bar11.dispatch('contextmenu', { target: bar11, clientX: 100 }); await tick();
  let items11 = w.doc.getElementById('sg-window-menu').querySelectorAll('button');
  items11[3].click(); await tick(); await tick();
  out.menu_fs_fail_status = statusText(w);
  out.menu_fs_fail_menu_open = !!(w.doc.getElementById('sg-window-menu') && w.doc.getElementById('sg-window-menu').parentNode);
  out.menu_fs_fail_checked = items11[3].getAttribute('aria-checked');
  w = makeWorld({
    get_desktop_prefs: () => Promise.resolve(
      { always_on_top: false, start_maximized: false, remember_window: true }),
    is_fullscreen: () => Promise.resolve(false),
    toggle_fullscreen: () => Promise.resolve(true),
  });
  bar11 = w.doc.getElementById('sangam-titlebar');
  bar11.dispatch('contextmenu', { target: bar11, clientX: 100 }); await tick();
  items11 = w.doc.getElementById('sg-window-menu').querySelectorAll('button');
  items11[3].click(); await tick(); await tick();
  out.menu_fs_ok_menu_open = !!(w.doc.getElementById('sg-window-menu') && w.doc.getElementById('sg-window-menu').parentNode);
  out.menu_fs_ok_flag = !!w.win.__sgFullscreen;

  // 12. Pref double-click sends one save; after it lands, the next
  //     click toggles back.
  let prefCalls = [];
  let prefResolve = null;
  w = makeWorld({
    get_desktop_prefs: () => Promise.resolve(
      { always_on_top: false, start_maximized: false, remember_window: true }),
    is_fullscreen: () => Promise.resolve(false),
    set_desktop_pref: (k, v) => { prefCalls.push([k, v]);
      return new Promise(r => { prefResolve = () => r(
        { always_on_top: v, start_maximized: false, remember_window: true }); }); },
  });
  const bar12 = w.doc.getElementById('sangam-titlebar');
  bar12.dispatch('contextmenu', { target: bar12, clientX: 100 }); await tick();
  const items12 = w.doc.getElementById('sg-window-menu').querySelectorAll('button');
  items12[0].click(); items12[0].click(); await tick();
  out.pref_double_calls = prefCalls.length;
  prefResolve(); await tick();
  out.pref_double_checked = items12[0].getAttribute('aria-checked');
  items12[0].click(); await tick();
  out.pref_second_wanted = prefCalls.length > 1 ? prefCalls[1][1] : null;
  if (prefResolve) prefResolve(); await tick();

  console.log(JSON.stringify(out, null, 1));
})().catch(e => { console.error(e && e.stack || e); process.exit(1); });

'''

SPLASH_HARNESS = r'''
'use strict';
const fs = require('fs');
const html = fs.readFileSync(process.argv[2], 'utf8');
const script = html.match(/<script>([\s\S]*)<\/script>/)[1];
const realSetTimeout = setTimeout;
function makeWorld(api) {
  const els = {};
  const mk = id => {
    const el = { id, listeners: {}, attrs: {}, hidden: false, textContent: '',
      innerHTML: '<svg></svg>', title: '',
      addEventListener(t, fn) { (this.listeners[t] = this.listeners[t] || []).push(fn); },
      setAttribute(k, v) { this.attrs[k] = String(v); },
      getAttribute(k) { return this.attrs[k] || null; },
      click() { (this.listeners.click || []).forEach(fn => fn({})); },
      focus() {} };
    els[id] = el; return el;
  };
  ['sg-min', 'sg-close', 'sg-close-main', 'sg-retry-main', 'sg-status', 'sg-spinner']
    .forEach(mk);
  els['sg-status'].textContent = 'Starting Sangam…';
  const drag = mk('drag');
  const docListeners = {};
  global.document = {
    getElementById: id => els[id] || null,
    querySelector: sel => sel === '.sg-drag' ? drag : null,
    addEventListener(t, fn) { (docListeners[t] = docListeners[t] || []).push(fn); },
  };
  global.window = { pywebview: api ? { api } : undefined };
  // Splash watchdog timers (45s) must not hold the probe open.
  global.setTimeout = () => 0;
  global.setInterval = () => 0;
  eval(script);
  global.setTimeout = realSetTimeout;
  return { els, docListeners };
}
const tick = () => new Promise(r => realSetTimeout(r, 30));
function key(w, ev) {
  ev.preventDefault = () => { ev._pd = true; };
  ev.stopPropagation = () => { ev._sp = true; };
  (w.docListeners.keydown || []).forEach(fn => fn(ev));
  return ev;
}
const out = {};
(async () => {
  // Small fixed splash: no maximize; error shows Try again/Close,
  // Enter retries, Esc closes.
  let retryCalls = 0, closeCalls = 0;
  let w = makeWorld({
    retry_startup: () => { retryCalls++; return Promise.resolve(true); },
    close_window: () => { closeCalls++; return Promise.resolve(true); },
  });
  global.window.__sangamSplashStatus('Sangam stopped while starting.', 'error');
  out.splash_error_retry_shown = w.els['sg-retry-main'].hidden === false;
  out.splash_error_close_shown = w.els['sg-close-main'].hidden === false;
  out.splash_error_spinner_hidden = w.els['sg-spinner'].hidden === true;
  key(w, { key: 'Enter', target: { tagName: 'BODY' } }); await tick();
  out.splash_enter_retries = retryCalls;
  out.splash_retry_status = w.els['sg-status'].textContent;
  key(w, { key: 'Escape' }); await tick();
  out.splash_esc_closes = closeCalls;

  w = makeWorld({});
  out.splash_f11 = key(w, { key: 'F11' })._pd === true;
  out.splash_f11_status = w.els['sg-status'].textContent;
  out.splash_ctrl_tab = key(w, { key: 'Tab', ctrlKey: true })._pd === true;
  out.splash_ctrl_1 = key(w, { key: '1', ctrlKey: true })._pd === true;
  out.splash_ctrl_pgdn = key(w, { key: 'PageDown', ctrlKey: true })._pd === true;
  out.splash_ctrl_shift_t = key(w, { key: 'T', ctrlKey: true, shiftKey: true })._pd === true;
  out.splash_tab_status = w.els['sg-status'].textContent;
  console.log(JSON.stringify(out, null, 1));
})().catch(e => { console.error(e && e.stack || e); process.exit(1); });

'''


def _run_node(tmp_path_factory, name, harness, payload_name, payload):
    node = shutil.which("node")
    if not node:
        pytest.skip("node not available for title-bar JS probe")
    tmp = tmp_path_factory.mktemp(name)
    (tmp / payload_name).write_text(payload, encoding="utf-8")
    (tmp / "harness.js").write_text(harness, encoding="utf-8")
    run = subprocess.run(
        [node, str(tmp / "harness.js"), str(tmp / payload_name)],
        capture_output=True, text=True, timeout=60, check=False)
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


@pytest.fixture(scope="module")
def probe(tmp_path_factory):
    return _run_node(tmp_path_factory, "p51b118d", HARNESS,
                     "titlebar.js", TITLEBAR_JS)


@pytest.fixture(scope="module")
def splash_probe(tmp_path_factory):
    return _run_node(tmp_path_factory, "p51b118d-splash", SPLASH_HARNESS,
                     "splash.html", SPLASH_HTML)


def test_maximize_exiting_fullscreen_resyncs_label_and_flag(probe):
    assert probe["fs_exit_via_max_label"] == "Maximize"
    assert probe["fs_exit_via_max_flag"] is False
    assert probe["fs_exit_via_max_class"] is False


def test_unchanged_toggle_state_says_plainly(probe):
    assert "could not change the window size" in probe["max_fail_status"]
    assert probe["max_ok_label"] == "Restore"
    assert "could not" not in probe["max_ok_status"]
    assert "could not change full screen" in probe["f11_fail_status"]
    assert probe["f11_fail_flag"] is False
    assert probe["f11_ok_flag"] is True
    assert "could not" not in probe["f11_ok_status"]


def test_menu_fullscreen_failure_keeps_menu_and_check(probe):
    assert "could not change full screen" in probe["menu_fs_fail_status"]
    assert probe["menu_fs_fail_menu_open"] is True
    assert probe["menu_fs_fail_checked"] == "false"
    assert probe["menu_fs_ok_menu_open"] is False
    assert probe["menu_fs_ok_flag"] is True


def test_pref_double_click_sends_one_save_then_toggles_back(probe):
    assert probe["pref_double_calls"] == 1
    assert probe["pref_double_checked"] == "true"
    assert probe["pref_second_wanted"] is False


def test_split_view_tab_keys_use_the_active_tab(probe):
    assert probe["split_ctrl_w_close_clicked"] is True
    assert "Chat stays open" not in probe["split_ctrl_w_status"]
    assert probe["split_ctrl_tab_main_clicked"] is True
    assert probe["split_ctrl_tab_tool_clicked"] is False


def test_pinned_tool_tab_wording_is_truthful(probe):
    assert "pinned" in probe["pinned_tool_ctrl_w_status"]
    assert "unpin" in probe["pinned_tool_ctrl_w_status"]
    assert "Chat" not in probe["pinned_tool_ctrl_w_status"]


def test_no_active_tab_previous_lands_on_last(probe):
    assert probe["noactive_shift_tab_last"] is True
    assert probe["noactive_shift_tab_mid"] is False
    assert probe["noactive_pgup_last"] is True


def test_escape_layers_dialog_and_ime_over_fullscreen(probe):
    assert probe["esc_dialog_fs_calls"] == 0
    assert probe["esc_dialog_prevented"] is False
    assert probe["esc_ime_fs_calls"] == 0
    assert probe["esc_ime_prevented"] is False
    assert probe["esc_plain_fs_calls"] == 1


def test_resize_grab_failures_say_plainly_once(probe):
    for key in ("resize_geo_reject_status", "resize_geo_null_status",
                "resize_refused_status"):
        assert "could not resize the window" in probe[key], key


def test_wheel_scrolls_overflowing_tab_row(probe):
    assert probe["wheel_scroll_left"] == 120


def test_merged_row_geometry_and_no_sangam_word(probe):
    assert probe["row_has_sangam_word_text"] is False
    assert "--sangam-titlebar-h:36px" in TITLEBAR_JS
    assert "width:46px;height:var(--sangam-titlebar-h)" in TITLEBAR_JS
    # Status pill above the window menu it can fail from.
    assert "z-index:2147483002" in TITLEBAR_JS


def test_shell_toggle_contract_the_js_relies_on():
    # Unchanged state is how the shell reports a toggle that could
    # not happen; the JS turns exactly that into the plain word.
    bridge = shell.WindowBridge()
    assert bridge.toggle_maximize() is False
    assert bridge.toggle_fullscreen() is False
    assert bridge.is_fullscreen() is False


def test_splash_error_retry_close_keys_and_dead_keys(splash_probe):
    assert splash_probe["splash_error_retry_shown"] is True
    assert splash_probe["splash_error_close_shown"] is True
    assert splash_probe["splash_error_spinner_hidden"] is True
    assert splash_probe["splash_enter_retries"] == 1
    assert "Trying again" in splash_probe["splash_retry_status"]
    assert splash_probe["splash_esc_closes"] == 1
    assert splash_probe["splash_f11"] is True
    assert "Full screen opens after Sangam loads" in \
        splash_probe["splash_f11_status"]
    assert splash_probe["splash_ctrl_tab"] is True
    assert splash_probe["splash_ctrl_1"] is True
    assert splash_probe["splash_ctrl_pgdn"] is True
    assert splash_probe["splash_ctrl_shift_t"] is True
    assert "Tabs open after you sign in" in splash_probe["splash_tab_status"]
