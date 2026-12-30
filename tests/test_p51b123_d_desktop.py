"""P51B123-D — desktop QR/titlebar, round after 117/118 (122-D retry).

Probed before fixing (/tmp/s123d/probe.py):
- Requested identity was frozen only at APPROVAL (117-D): a
  re-presentation between the host reading the waiting row and
  clicking Approve renamed the device/address/browser, so the
  click approved a different device than the one read.
- Host-only Wi-Fi ranges (VirtualBox 192.168.56.x, Docker
  172.17.x) reported unnamed counted as reachable: the QR
  encoded an address no phone can open, with no plain warning.
- TLS QR warning covered expired/damaged/unreadable only:
  not-yet-valid and key missing/mismatch/damaged (and a
  certificate naming no IP address) warned nothing, although
  the fingerprint beside the QR cannot match the phone.
- Devices fetchJson answered 304 with data:null while its etag
  cache outlived the section render: reopening Devices said
  "No pairings waiting" / "No devices paired yet" and the
  Approve button never appeared until something changed.
- The phone counted down to the laptop's expiry timestamp on
  the phone's clock (fast clock = live code "expired"), and a
  Wi-Fi drop past expiry kept retrying a dead code.
- Title bar: minimize/close double-clicks queued twice through
  the late-bridge queue; holding F11 flipped full screen per
  auto-repeat; right-clicking Minimize/Maximize/Close opened
  the settings menu; the menu survived blur/resize with a
  stale Full-screen check.
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import pytest  # noqa: E402
from backend import lan_pairing  # noqa: E402
from backend.api_routes import devices_routes  # noqa: E402
from backend.config import settings  # noqa: E402
from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.main import create_app  # noqa: E402
from backend.ratelimit_redis import reset_rate_limit_store_for_testing  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from desktop.titlebar import TITLEBAR_JS  # noqa: E402


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p51b123d.db")
    for var in ("SANGAM_BOUND_HOST", "SANGAM_TLS", "SANGAM_DESKTOP"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(lan_pairing, "LAN_MARKER_FILE",
                        tmp_path / "lan-enabled")
    reset_engine_for_testing()
    reset_rate_limit_store_for_testing()
    lan_pairing.PAIRINGS.clear()
    lan_pairing.reset_lan_gate_cache()

    async def _create_all():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _lan_ready(client, monkeypatch):
    monkeypatch.setenv("SANGAM_BOUND_HOST", "0.0.0.0")
    monkeypatch.setattr(devices_routes, "lan_ipv4_addresses",
                        lambda: ["192.168.1.42"])
    monkeypatch.setattr(devices_routes, "lan_only_virtual", lambda: False)
    creds = {"username": "p51b123d_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    h = {"Authorization": f"Bearer {data['access_token']}",
         "X-CSRF-Token": data["csrf_token"]}
    cur = client.get("/api/user/settings", headers=h).json().get(
        "settings", {})
    r = client.put("/api/user/settings",
                   json={"settings": {**cur, "LAN_ENABLED": True}},
                   headers=h)
    assert r.status_code == 200, r.text
    lan_pairing.reset_lan_gate_cache()
    return h


def _start(client, h, name="Phone"):
    r = client.post("/api/devices/pairing/start",
                    json={"device_name": name}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def _secret(data):
    return data["pair_url"].split("#s=")[1].split("&")[0]


def test_requested_identity_frozen_before_approval(client, monkeypatch):
    h = _lan_ready(client, monkeypatch)
    data = _start(client, h)
    secret = _secret(data)
    r = client.post("/api/devices/pairing/request",
                    json={"secret": secret, "device_name": "Alice phone"},
                    headers={"User-Agent": "AliceUA"})
    assert r.status_code == 200, r.text
    assert 0 < r.json()["expires_in_seconds"] <= 300
    # Re-presentation BEFORE approval must not rename the row
    # the host is about to approve.
    r = client.post("/api/devices/pairing/request",
                    json={"secret": secret,
                          "device_name": "Mallory phone"},
                    headers={"User-Agent": "MalloryUA"})
    assert r.status_code == 200, r.text
    rows = client.get("/api/devices/pairing", headers=h).json()["pairings"]
    assert rows[0]["device_name"] == "Alice phone"
    assert rows[0]["requested_ua"] == "AliceUA"
    pid = data["pairing_id"]
    r = client.post(f"/api/devices/pairing/{pid}/approve",
                    json={}, headers=h)
    assert r.status_code == 200, r.text
    r = client.post("/api/devices/pairing/claim",
                    json={"pairing_id": pid, "secret": secret,
                          "device_name": "Mallory phone"})
    assert r.status_code == 200, r.text
    assert r.json()["device_name"] == "Alice phone"
    client.cookies.clear()
    # Waiting claim reports a duration, not only a timestamp.
    data2 = _start(client, h, "Second")
    r = client.post("/api/devices/pairing/claim",
                    json={"secret": _secret(data2),
                          "device_name": "Second phone"})
    assert r.status_code == 202, r.text
    assert 0 < r.json()["expires_in_seconds"] <= 300


def test_host_only_range_unnamed_is_virtual_only():
    # Unnamed host-only addresses: QR would be dead on arrival.
    assert lan_pairing.only_virtual_lan_addresses(
        [("192.168.56.1", None, False)]) is True
    assert lan_pairing.only_virtual_lan_addresses(
        [("172.17.0.1", None, False)]) is True
    # A real-named adapter on such a subnet is a genuine LAN.
    assert lan_pairing.only_virtual_lan_addresses(
        [("192.168.56.1", "Wi-Fi", False)]) is False
    # Unknown-named ordinary Wi-Fi range stays reachable, and a
    # real address beside a host-only one keeps the QR.
    assert lan_pairing.only_virtual_lan_addresses(
        [("192.168.1.42", None, False)]) is False
    assert lan_pairing.only_virtual_lan_addresses([
        ("192.168.56.1", None, False),
        ("192.168.1.42", "Wi-Fi", False)]) is False


def test_tls_qr_warns_on_every_non_valid_cert_state(client, monkeypatch):
    h = _lan_ready(client, monkeypatch)
    monkeypatch.setenv("SANGAM_TLS", "1")
    base = {"exists": True, "fingerprint_sha256": "ab" * 32,
            "created_at": None, "expires_at": None,
            "addresses": ["192.168.1.42"], "state": "valid"}
    monkeypatch.setattr(devices_routes, "cert_info", lambda: dict(base))
    assert _start(client, h)["tls_warning"] == ""
    for state in ("not_yet_valid", "key_missing", "key_mismatch",
                  "key_damaged", "missing"):
        base.update(state=state)
        warning = _start(client, h, state)["tls_warning"]
        assert warning, state
        assert "fresh QR" in warning or "loads cleanly" in warning, warning
    # Certificate naming no IP address mismatches the QR address.
    base.update(state="valid", addresses=[])
    assert "Wi-Fi address changed" in _start(client, h, "NoSAN")["tls_warning"]


def test_devices_304_hands_back_cached_data():
    js = (_ROOT / "mainfiles/frontend/js/features/settings/devices.js"
          ).read_text(encoding="utf-8")
    assert "fetchDataCache" in js
    assert "data: fetchDataCache.get(path) ?? null" in js
    assert "status: 304, data: null" not in js


def test_phone_countdown_uses_duration_not_phone_clock():
    js = (_ROOT / "mainfiles/frontend/js/features/auth/pair.js"
          ).read_text(encoding="utf-8")
    assert "expires_in_seconds" in js
    assert "Date.now() + Math.max(0, expiresInSeconds) * 1000" in js
    # Past the deadline, retries end in the plain expired state.
    assert "Date.now() >= deadlineMs" in js
    assert "showWaiting.deadline" in js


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
const out = {};
(async () => {
  // Minimize/close double-click while bridge busy: one call each;
  // after the answer, a fresh click works again.
  let minCalls = 0, closeCalls = 0, minResolve, closeResolve;
  let w = makeWorld({
    minimize_window: () => { minCalls++; return new Promise(r => { minResolve = r; }); },
    close_window: () => { closeCalls++; return new Promise(r => { closeResolve = r; }); },
  });
  const minBtn = w.doc.getElementById('sg-min');
  const closeBtn = w.doc.getElementById('sg-close');
  minBtn.click(); minBtn.click(); await tick();
  out.min_double_calls = minCalls;
  minResolve(true); await tick();
  minBtn.click(); await tick();
  out.min_after_answer_calls = minCalls;
  minResolve(true); await tick();
  closeBtn.click(); closeBtn.click(); await tick();
  out.close_double_calls = closeCalls;
  closeResolve(true); await tick();

  // Holding F11: repeats must not flip full screen again.
  let fsCalls = 0, fsState = false;
  w = makeWorld({
    toggle_fullscreen: () => { fsCalls++; fsState = !fsState; return Promise.resolve(fsState); },
    is_fullscreen: () => Promise.resolve(fsState),
  });
  w.doc.dispatch('keydown', { key: 'F11' }); await tick();
  w.doc.dispatch('keydown', { key: 'F11', repeat: true }); await tick();
  w.doc.dispatch('keydown', { key: 'F11', repeat: true }); await tick();
  out.f11_held_calls = fsCalls;
  out.f11_held_flag = !!w.win.__sgFullscreen;
  w.doc.dispatch('keydown', { key: 'F11' }); await tick();
  out.f11_second_press_calls = fsCalls;

  // Right-click on Close/Minimize/Maximize: no settings menu.
  let prefsCalls = 0;
  w = makeWorld({
    get_desktop_prefs: () => { prefsCalls++; return Promise.resolve({ always_on_top: false }); },
    is_fullscreen: () => Promise.resolve(false),
  });
  const bar = w.doc.getElementById('sangam-titlebar');
  bar.dispatch('contextmenu', { target: w.doc.getElementById('sg-close'), clientX: 900 });
  await tick();
  out.contextmenu_close_prefs_calls = prefsCalls;
  out.contextmenu_close_menu = !!w.doc.getElementById('sg-window-menu');
  // Right-click on bar ground opens it; window blur closes it.
  bar.dispatch('contextmenu', { target: bar, clientX: 100 }); await tick();
  out.contextmenu_bar_menu = !!w.doc.getElementById('sg-window-menu');
  w.win.dispatch('blur', {}); await tick();
  // menu.remove() detaches; registry may still hold it, check parent
  const menuEl = w.doc.getElementById('sg-window-menu');
  out.menu_after_blur_attached = !!(menuEl && menuEl.parentNode);
  // Resize closes it too.
  bar.dispatch('contextmenu', { target: bar, clientX: 100 }); await tick();
  const menu2 = w.doc.getElementById('sg-window-menu');
  out.menu_reopened_attached = !!(menu2 && menu2.parentNode);
  w.win.dispatch('resize', {}); await tick();
  out.menu_after_resize_attached = !!(menu2 && menu2.parentNode);

  console.log(JSON.stringify(out));
})().catch(e => { console.error(e); process.exit(1); });

'''


@pytest.fixture(scope="module")
def probe(tmp_path_factory):
    node = shutil.which("node")
    if not node:
        pytest.skip("node not available")
    tmp = tmp_path_factory.mktemp("p51b123d")
    (tmp / "titlebar.js").write_text(TITLEBAR_JS, encoding="utf-8")
    (tmp / "harness.js").write_text(HARNESS, encoding="utf-8")
    run = subprocess.run(
        [node, str(tmp / "harness.js"), str(tmp / "titlebar.js")],
        capture_output=True, text=True, timeout=60, check=False)
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout.strip().splitlines()[-1])


def test_min_close_double_click_queues_once(probe):
    assert probe["min_double_calls"] == 1
    assert probe["min_after_answer_calls"] == 2
    assert probe["close_double_calls"] == 1


def test_held_f11_toggles_once(probe):
    assert probe["f11_held_calls"] == 1
    assert probe["f11_held_flag"] is True
    assert probe["f11_second_press_calls"] == 2


def test_contextmenu_on_window_controls_opens_no_menu(probe):
    assert probe["contextmenu_close_prefs_calls"] == 0
    assert probe["contextmenu_close_menu"] is False
    assert probe["contextmenu_bar_menu"] is True


def test_menu_closes_on_blur_and_resize(probe):
    assert probe["menu_after_blur_attached"] is False
    assert probe["menu_reopened_attached"] is True
    assert probe["menu_after_resize_attached"] is False


def test_splash_min_close_busy_and_f11_repeat_pins():
    from desktop.titlebar import SPLASH_HTML
    assert "sgBusy" in SPLASH_HTML
    assert "if (!ev.repeat)" in SPLASH_HTML
