"""P51B109-D: title-bar / merged tab row plain states.

Probed before fixing (Node DOM stub executing TITLEBAR_JS):
- Close/Minimize with no pywebview bridge yet, a rejected bridge
  promise, or the bridge's honest ``false`` all died silently — a
  dead-looking button with no word. Same for the right-click
  desktop-settings menu (prefs reject/garbage swallowed the click,
  native menu already suppressed), a failed pref toggle, and a
  refused outside link (``open_external`` false = dead click).
- In full screen the maximize button still said "Maximize" while
  clicking it exits full screen (shell truth).
- Ctrl+W on the pinned Chat tab and Ctrl+5 with no such tab were
  silent: this capture handler suppresses the app's own toasts
  ("Chat stays open." / "That tab is not open.").
- The menu's Full screen item showed the check glyph but was a
  plain menuitem with no aria-checked, so it never announced.
- Splash minimize/close/maximize died silently when the bridge
  queue ran out, rejected/threw, or returned false.
"""
import json
import shutil
import subprocess

import pytest

from desktop import shell
from desktop.titlebar import SPLASH_HTML, TITLEBAR_JS

HARNESS = r"""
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
  appendChild(c) { c.parentNode = this; this.children.push(c); register(c); return c; }
  insertBefore(c, ref) { c.parentNode = this;
    const i = this.children.indexOf(ref);
    i < 0 ? this.children.push(c) : this.children.splice(i, 0, c);
    register(c); return c; }
  remove() { if (this.parentNode) { const i = this.parentNode.children.indexOf(this);
    if (i >= 0) this.parentNode.children.splice(i, 1); this.parentNode = null; } }
  addEventListener(t, fn) { (this.listeners[t] = this.listeners[t] || []).push(fn); }
  dispatch(t, ev) { ev = ev || {}; ev.target = ev.target || this;
    ev.preventDefault = ev.preventDefault || (() => { ev._pd = true; });
    ev.stopPropagation = ev.stopPropagation || (() => { ev._sp = true; });
    (this.listeners[t] || []).slice().forEach(fn => fn(ev)); return ev; }
  click() { this.dispatch('click', {}); }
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
    dispatch(t, ev) { ev.preventDefault = ev.preventDefault || (() => { ev._pd = true; });
      ev.stopPropagation = ev.stopPropagation || (() => { ev._sp = true; });
      (this._listeners[t] || []).slice().forEach(fn => fn(ev)); return ev; },
  };
  global.document = doc; global.doc = doc;
  const win = {
    pywebview: api ? { api } : undefined,
    location: { href: 'http://127.0.0.1:8001/', origin: 'http://127.0.0.1:8001' },
    innerWidth: 1280, _listeners: {},
    addEventListener(t, fn) { (this._listeners[t] = this._listeners[t] || []).push(fn); },
    removeEventListener() {},
    open: () => null,
  };
  global.window = win;
  global.MutationObserver = class { observe() {} disconnect() {} };
  global.getComputedStyle = () => ({ display: 'flex' });
  global.requestAnimationFrame = fn => { fn(); return 1; };
  global.cancelAnimationFrame = () => {};
  eval(src);
  return { doc, win, body };
}
const tick = ms => new Promise(r => setTimeout(r, ms || 30));
function statusText(w) {
  const el = w.doc.getElementById('sg-titlebar-status');
  return el ? (el.hidden ? '(hidden) ' : '') + el.textContent : '(no status element)';
}
const out = {};
(async () => {
  let w = makeWorld(null);
  w.doc.getElementById('sg-close').click();
  await tick(2300);
  out.no_bridge_close = statusText(w);

  w = makeWorld({
    close_window: () => Promise.resolve(false),
    minimize_window: () => Promise.reject(new Error('boom')),
    open_external: () => Promise.resolve(false),
    get_desktop_prefs: () => Promise.reject(new Error('boom')),
    is_fullscreen: () => Promise.resolve(false),
  });
  w.doc.getElementById('sg-close').click(); await tick();
  out.close_false = statusText(w);
  w.doc.getElementById('sg-min').click(); await tick();
  out.min_reject = statusText(w);
  const bar = w.doc.getElementById('sangam-titlebar');
  bar.dispatch('contextmenu', { target: bar, clientX: 100 }); await tick();
  out.menu_reject = statusText(w);
  out.menu_absent = !w.doc.getElementById('sg-window-menu');
  const a = new El('a'); a.href = 'https://example.com/x';
  a.setAttribute('href', 'https://example.com/x'); w.body.appendChild(a);
  w.doc.dispatch('click', { target: a }); await tick();
  out.external_false = statusText(w);

  w = makeWorld({});
  const maxBtn = w.doc.getElementById('sg-max');
  w.win.__sangamSetMaximized(true);
  out.max_label = maxBtn.getAttribute('aria-label');
  w.win.__sangamSetFullscreen(true);
  out.fs_label = maxBtn.getAttribute('aria-label');
  w.win.__sangamSetFullscreen(false);
  out.after_fs_label = maxBtn.getAttribute('aria-label');
  w.win.__sangamSetMaximized(false);
  out.restored_label = maxBtn.getAttribute('aria-label');

  w = makeWorld({});
  w.doc.dispatch('keydown', { key: 'w', ctrlKey: true }); await tick();
  out.ctrl_w_pinned = statusText(w);
  w.doc.dispatch('keydown', { key: '5', ctrlKey: true }); await tick();
  out.ctrl_5_missing = statusText(w);
  w.doc.documentElement.classList.add('sg-tabs-hidden');
  w.doc.dispatch('keydown', { key: 't', ctrlKey: true }); await tick();
  out.ctrl_t_hidden = statusText(w);

  let prefResult = () => Promise.reject(new Error('boom'));
  w = makeWorld({
    get_desktop_prefs: () => Promise.resolve(
      { always_on_top: false, start_maximized: false, remember_window: true }),
    is_fullscreen: () => Promise.resolve(true),
    set_desktop_pref: (k, v) => prefResult(k, v),
  });
  const bar5 = w.doc.getElementById('sangam-titlebar');
  bar5.dispatch('contextmenu', { target: bar5, clientX: 100 }); await tick();
  const items = w.doc.getElementById('sg-window-menu').querySelectorAll('button');
  out.fs_item_role = items[3].getAttribute('role');
  out.fs_item_checked = items[3].getAttribute('aria-checked');
  items[0].click(); await tick();
  out.pref_fail_status = statusText(w);
  out.pref_fail_checked = items[0].getAttribute('aria-checked');
  prefResult = (k, v) => Promise.resolve(
    { always_on_top: v, start_maximized: false, remember_window: true });
  items[0].click(); await tick();
  out.pref_ok_checked = items[0].getAttribute('aria-checked');

  w = makeWorld({ get_desktop_prefs: () => Promise.resolve(null),
                  is_fullscreen: () => Promise.resolve(false) });
  const bar6 = w.doc.getElementById('sangam-titlebar');
  bar6.dispatch('contextmenu', { target: bar6, clientX: 100 }); await tick();
  out.garbage_prefs = statusText(w);
  out.garbage_menu_absent = !w.doc.getElementById('sg-window-menu');

  console.log(JSON.stringify(out));
})();
"""


@pytest.fixture(scope="module")
def probe(tmp_path_factory):
    node = shutil.which("node")
    if not node:
        pytest.skip("node not available for title-bar JS probe")
    tmp = tmp_path_factory.mktemp("p51b109d")
    (tmp / "titlebar.js").write_text(TITLEBAR_JS, encoding="utf-8")
    (tmp / "harness.js").write_text(HARNESS, encoding="utf-8")
    run = subprocess.run(
        [node, str(tmp / "harness.js"), str(tmp / "titlebar.js")],
        capture_output=True, text=True, timeout=60, check=False)
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout.strip().splitlines()[-1])


def test_bridge_failures_say_plainly(probe):
    assert "could not close the window" in probe["no_bridge_close"]
    assert "taskbar" in probe["no_bridge_close"]
    assert "could not close the window" in probe["close_false"]
    assert "could not minimize" in probe["min_reject"]
    assert "settings could not be opened" in probe["menu_reject"]
    assert probe["menu_absent"] is True
    assert "could not be opened in your browser" in probe["external_false"]
    assert "settings could not be opened" in probe["garbage_prefs"]
    assert probe["garbage_menu_absent"] is True


def test_fullscreen_button_label_is_truthful(probe):
    assert probe["max_label"] == "Restore"
    assert probe["fs_label"] == "Exit full screen"
    assert probe["after_fs_label"] == "Restore"
    assert probe["restored_label"] == "Maximize"


def test_tab_key_noops_say_plainly(probe):
    assert probe["ctrl_w_pinned"] == "Chat stays open."
    assert probe["ctrl_5_missing"] == "That tab is not open."
    assert probe["ctrl_t_hidden"] == "Tabs open after you sign in."


def test_menu_fullscreen_state_and_pref_save(probe):
    assert probe["fs_item_role"] == "menuitemcheckbox"
    assert probe["fs_item_checked"] == "true"
    assert "could not be saved" in probe["pref_fail_status"]
    assert probe["pref_fail_checked"] == "false"  # old check kept
    assert probe["pref_ok_checked"] == "true"


def test_bridge_false_contract_the_js_relies_on():
    bridge = shell.WindowBridge()
    assert bridge.minimize_window() is False
    assert bridge.close_window() is False


def test_splash_buttons_fail_plainly():
    assert "function sgFail(text)" in SPLASH_HTML
    # Error words own the status line; a failed Try again/Close
    # appends its own line instead of dying silently.
    assert "sgSplashError" in SPLASH_HTML
    assert "could not close the window yet" in SPLASH_HTML
    assert "could not minimize the window yet" in SPLASH_HTML
    assert "could not try again yet" in SPLASH_HTML
    assert "could not change the window size yet" not in SPLASH_HTML
    assert "else { done(); sgFail(failText); }" in SPLASH_HTML  # queue exhausted (P51B123-D busy reset)


def test_merged_row_geometry_held():
    assert "--sangam-titlebar-h:36px" in TITLEBAR_JS
    assert "width:46px;height:var(--sangam-titlebar-h)" in TITLEBAR_JS
    assert "#sg-titlebar-status" in TITLEBAR_JS
    assert "role', 'status'" in TITLEBAR_JS
