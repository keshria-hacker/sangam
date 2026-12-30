"""P51B112-D: desktop exact origin, plain dead keys, prefs-save truth.

Probed before fixing (/tmp/s112d):
- Title-bar injection gate was startswith("http://127.0.0.1:8001"),
  so port 80019 / host 127.0.0.1.evil.example also matched: frameless
  controls + pywebview bridge into a page that is not Sangam.
- Ctrl+Shift+W / Ctrl+N swallowed silently, Ctrl+Shift+N not handled,
  tab keys with zero tabs rendered fell through to the webview.
- A desktop-pref save that did not land (disk full / locked file)
  still returned the wanted values: menu check lied, next launch
  silently reverted. Sink raising was swallowed the same way.
- clamp_to_screens kept zero/negative sizes (min(-500, sw) = -500).
- Menu ArrowUp with focus outside landed on second-last, not last.
- Splash had no close/new-window key guard during a slow start.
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
  if (!global.__noTabs) strip.appendChild(mainTab); strip.appendChild(list); strip.appendChild(add);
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
function statusText(w){const el=w.doc.getElementById('sg-titlebar-status');return el?(el.hidden?'(hidden) ':'')+el.textContent:'(none)';}
const out={};
(async()=>{
  let w=makeWorld({});
  let ev=w.doc.dispatch('keydown',{key:'W',ctrlKey:true,shiftKey:true}); await tick();
  out.ctrl_shift_w=statusText(w); out.ctrl_shift_w_pd=!!ev._pd;
  ev=w.doc.dispatch('keydown',{key:'n',ctrlKey:true}); await tick();
  out.ctrl_n=statusText(w);
  ev=w.doc.dispatch('keydown',{key:'N',ctrlKey:true,shiftKey:true}); await tick();
  out.ctrl_shift_n=statusText(w);
  // menu arrowup from no focus -> last item
  w=makeWorld({get_desktop_prefs:()=>Promise.resolve({always_on_top:false,start_maximized:false,remember_window:true}),is_fullscreen:()=>Promise.resolve(false)});
  const bar=w.doc.getElementById('sangam-titlebar');
  bar.dispatch('contextmenu',{target:bar,clientX:100}); await tick();
  const menu=w.doc.getElementById('sg-window-menu');
  const items=menu.querySelectorAll('button');
  w.doc.activeElement=w.body;
  menu.dispatch('keydown',{key:'ArrowUp'}); await tick();
  out.arrowup_nofocus_is_last = w.doc.activeElement===items[items.length-1];
  w.doc.activeElement=w.body;
  menu.dispatch('keydown',{key:'ArrowDown'}); await tick();
  out.arrowdown_nofocus_is_first = w.doc.activeElement===items[0];
  // zero tabs
  global.__noTabs=true;
  w=makeWorld({}); global.__noTabs=false;
  ev=w.doc.dispatch('keydown',{key:'Tab',ctrlKey:true}); await tick();
  out.ctrl_tab_notabs=statusText(w); out.ctrl_tab_notabs_pd=!!ev._pd;
  ev=w.doc.dispatch('keydown',{key:'3',ctrlKey:true}); await tick();
  out.ctrl_3_notabs=statusText(w);
  ev=w.doc.dispatch('keydown',{key:'PageDown',ctrlKey:true}); await tick();
  out.ctrl_pgdn_notabs=statusText(w);
  console.log(JSON.stringify(out));
})();
"""



@pytest.fixture(scope="module")
def probe(tmp_path_factory):
    node = shutil.which("node")
    if not node:
        pytest.skip("node not available for title-bar JS probe")
    tmp = tmp_path_factory.mktemp("p51b112d")
    (tmp / "titlebar.js").write_text(TITLEBAR_JS, encoding="utf-8")
    (tmp / "harness.js").write_text(HARNESS, encoding="utf-8")
    run = subprocess.run([node, str(tmp / "harness.js"),
                          str(tmp / "titlebar.js")],
                         capture_output=True, text=True, timeout=60, check=False)
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout.strip().splitlines()[-1])


def test_window_keys_say_plainly(probe):
    assert "Sangam stays open" in probe["ctrl_shift_w"]
    assert probe["ctrl_shift_w_pd"] is True
    assert "one window" in probe["ctrl_n"]
    assert "one window" in probe["ctrl_shift_n"]


def test_tab_keys_with_no_tabs_say_plainly(probe):
    for key in ("ctrl_tab_notabs", "ctrl_3_notabs", "ctrl_pgdn_notabs"):
        assert "Tabs open after you sign in" in probe[key], key
    assert probe["ctrl_tab_notabs_pd"] is True


def test_menu_arrow_wrap_from_no_focus(probe):
    assert probe["arrowup_nofocus_is_last"] is True
    assert probe["arrowdown_nofocus_is_first"] is True


def test_splash_key_guard_present():
    assert "Sangam is still starting. Tabs open after you sign in." \
        in SPLASH_HTML


def test_is_app_url_exact_origin_only():
    app = "http://127.0.0.1:8001"
    assert shell._is_app_url("http://127.0.0.1:8001/", app)
    assert shell._is_app_url("http://127.0.0.1:8001/chat?x=1", app)
    for bad in ("http://127.0.0.1:80019/evil",
                "http://127.0.0.1.evil.example/",
                "http://127.0.0.1:8002/",
                "https://127.0.0.1:8001/",
                "http://user@127.0.0.1:8001/",
                "http://localhost:8001/", "", None, 42,
                "http://127.0.0.1:99999/"):
        assert not shell._is_app_url(bad, app), bad


def test_pref_save_failure_reverts_and_says_old():
    def boom(_p):
        raise OSError("disk full")
    bridge = shell.WindowBridge(prefs_sink=boom)
    out = bridge.set_desktop_pref("start_maximized", True)
    assert out["start_maximized"] is False  # menu says could-not-save
    assert bridge.prefs["start_maximized"] is False
    bridge = shell.WindowBridge(prefs_sink=lambda _p: False)
    assert bridge.set_desktop_pref("always_on_top", True)[
        "always_on_top"] is False
    # Legacy sinks returning None still count as saved.
    seen = []
    bridge = shell.WindowBridge(prefs_sink=seen.append)
    assert bridge.set_desktop_pref("always_on_top", True)[
        "always_on_top"] is True
    assert seen[-1]["always_on_top"] is True


def test_verified_pref_save_reads_back(tmp_path):
    assert shell._save_desktop_prefs_verified(
        tmp_path, {"always_on_top": True}) is True
    assert shell.load_desktop_prefs(tmp_path)["always_on_top"] is True
    blocker = tmp_path / "afile"
    blocker.write_text("x", encoding="utf-8")
    assert shell._save_desktop_prefs_verified(
        blocker / "sub", {"always_on_top": True}) is False


def test_clamp_to_screens_floors_impossible_size():
    out = shell.clamp_to_screens(
        {"width": -500, "height": 0, "x": None, "y": None,
         "maximized": False}, [(0, 0, 1920, 1080)])
    assert out["width"] == 480 and out["height"] == 360
    out = shell.clamp_to_screens(
        {"width": 0, "height": -1, "x": 10, "y": 10,
         "maximized": False}, [(0, 0, 1920, 1080)])
    assert out["width"] >= 480 and out["height"] >= 360
    # Small screen still caps below the floor.
    out = shell.clamp_to_screens(
        {"width": -5, "height": -5, "x": None, "y": None,
         "maximized": False}, [(0, 0, 400, 300)])
    assert out["width"] == 400 and out["height"] == 300
