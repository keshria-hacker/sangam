"""Standalone browser probe for P38-TABBAR.

Real Chromium, fresh scratch DB, mock provider. The tab bar must be
see-through by default (desktop + mobile, paper light + ink dark +
high contrast), customizable in Theme Studio (See-through / Solid
bar / Soft colour tint + strength slider, live preview, reset),
persisted per user on the server, with AA tab-text contrast measured
from computed styles and the Phase 23 strip height (43px) kept.
Welcome/artwork unaffected. Screenshots internal only.

Run: .venv-linux/bin/python -u tests/e2e/probe_p38_tabbar.py
"""
from __future__ import annotations

import functools
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from contextlib import suppress
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from cryptography.fernet import Fernet
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
ARTIFACTS = ROOT / "test-results" / "p38-tabbar-probe"

BOOT = """
import faulthandler; faulthandler.enable()
from unittest.mock import AsyncMock
import backend.providers.ollama as local_provider
local_provider.OllamaProvider.list_models = AsyncMock(return_value=[])
from backend import providers
providers.fetch_ollama_models = AsyncMock(return_value=[])
from backend.providers import model_discovery
model_discovery._ollama_reachable = AsyncMock(return_value=False)
import uvicorn; uvicorn.run('backend.main:app', host='127.0.0.1', port={port})
"""

CHECKS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    CHECKS.append((name, ok, detail))
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}")


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def copyfile(self, source, outputfile):
        with suppress(BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            super().copyfile(source, outputfile)


def _api(backend_url, path, data=None, *, token=None, method=None):
    req = urllib.request.Request(
        backend_url + path,
        data=json.dumps(data).encode() if data is not None else None,
        headers={
            "Content-Type": "application/json",
            **({"Authorization": f"Bearer {token}"} if token else {}),
        },
        method=method or ("POST" if data is not None else "GET"),
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


def main() -> int:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sangam-p38tab-") as temporary:
        snapshot = Path(temporary)
        paths = (subprocess.check_output(
            ["git", "ls-files", "-z", "mainfiles"], cwd=ROOT)
            .decode().split("\0"))
        new_paths = (subprocess.check_output(
            ["git", "ls-files", "--others", "--exclude-standard", "-z",
             "mainfiles/frontend/js", "mainfiles/backend"], cwd=ROOT)
            .decode().split("\0"))
        paths.extend(p for p in new_paths if p.endswith((".py", ".js")))
        for relative in filter(None, dict.fromkeys(paths)):
            source = ROOT / relative
            if source.is_file():
                dest = snapshot / relative
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, dest)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(QuietHandler,
                              directory=str(snapshot / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever, daemon=True).start()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        frontend_url = f"http://127.0.0.1:{frontend.server_port}"
        frontend_alias = f"http://localhost:{frontend.server_port}"
        backend_url = f"http://127.0.0.1:{port}"
        backend_cwd = snapshot / "backend-cwd"
        backend_cwd.mkdir()
        env = {k: v for k, v in os.environ.items()
               if k.upper() in {"PATH", "HOME", "TEMP", "TMP"}}
        env.update(
            TEST_MODE="1", SANGAM_MOCK_PROVIDER="1", PYTHONUNBUFFERED="1",
            PYTHONPATH=str(snapshot / "mainfiles"),
            MASTER_KEY=Fernet.generate_key().decode(),
            DATABASE_URL=f"sqlite+aiosqlite:///{snapshot}/probe.db",
            ALLOWED_ORIGINS=json.dumps([frontend_url, frontend_alias]),
            FEATURE_MCP="false", OLLAMA_AUTO_START="false",
            VOICE_TTS_ENGINE="none", VOICE_STT_ENGINE="none",
            IMAGE_GEN_ENGINE="none",
        )
        log_handle = (ARTIFACTS / "backend.log").open("w", encoding="utf-8")
        proc = subprocess.Popen(
            [sys.executable, "-u", "-c", BOOT.format(port=port)],
            cwd=backend_cwd, env=env, stdout=log_handle,
            stderr=subprocess.STDOUT)
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            deadline = time.monotonic() + 120
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    raise RuntimeError(f"backend exited {proc.returncode}")
                try:
                    with opener.open(backend_url + "/api/health", timeout=1) as resp:
                        if resp.status == 200:
                            break
                except (OSError, urllib.error.URLError):
                    time.sleep(0.5)
            else:
                raise RuntimeError("backend startup timed out")
            return _probe(frontend_url, backend_url)
        finally:
            if proc.poll() is None:
                proc.terminate()
                with suppress(subprocess.TimeoutExpired):
                    proc.wait(timeout=10)
            log_handle.close()
            frontend.shutdown()
            frontend.server_close()


# Computed-style measurement: strip/topbar backgrounds (alpha-aware,
# incl. color(srgb ...) from color-mix), tab text contrast composited
# over the page ground, strip height, theme attributes.
MEASURE = """() => {
  const parse = (s) => {
    let m = s.match(/rgba?\\(([^)]+)\\)/);
    if (m) { const p = m[1].split(',').map(Number);
      return {r:p[0], g:p[1], b:p[2], a:p.length > 3 ? p[3] : 1}; }
    m = s.match(/color\\(srgb ([^)]+)\\)/);
    if (m) { const p = m[1].split(/\\s*\\/\\s*|\\s+/).map(Number);
      return {r:p[0]*255, g:p[1]*255, b:p[2]*255, a:p.length > 3 ? p[3] : 1}; }
    return null;
  };
  const over = (fg, bg) => ({r: fg.r*fg.a + bg.r*(1-fg.a),
    g: fg.g*fg.a + bg.g*(1-fg.a), b: fg.b*fg.a + bg.b*(1-fg.a), a: 1});
  const lum = (c) => { const f = (v) => { v /= 255;
      return v <= 0.03928 ? v/12.92 : Math.pow((v+0.055)/1.055, 2.4); };
    return 0.2126*f(c.r) + 0.7152*f(c.g) + 0.0722*f(c.b); };
  const cr = (a, b) => { const la = lum(a), lb = lum(b);
    return (Math.max(la,lb)+0.05) / (Math.min(la,lb)+0.05); };
  const strip = document.querySelector('#tabStrip');
  const topbar = document.querySelector('.mobile-topbar');
  const active = document.querySelector('#tabStrip .tab-active');
  const inactive = document.querySelector(
    '#tabStrip .tab:not(.tab-active)') || active;
  const bodyBg = parse(getComputedStyle(document.body).backgroundColor);
  const stripBg = parse(getComputedStyle(strip).backgroundColor);
  const stripFlat = over(stripBg, bodyBg);
  const activeBg = parse(getComputedStyle(active).backgroundColor);
  return {
    stripBg: getComputedStyle(strip).backgroundColor,
    stripAlpha: stripBg.a,
    topbarAlpha: topbar ? parse(getComputedStyle(topbar).backgroundColor).a : null,
    topbarVisible: topbar ? getComputedStyle(topbar).display !== 'none' : false,
    stripHeight: strip.getBoundingClientRect().height,
    activeAlpha: activeBg.a,
    activeContrast: cr(parse(getComputedStyle(active).color),
                       over(activeBg, stripFlat)),
    inactiveContrast: cr(parse(getComputedStyle(inactive).color), stripFlat),
    theme: document.documentElement.getAttribute('data-theme'),
    highContrast: document.documentElement.hasAttribute('data-high-contrast'),
    prefStyle: document.body.getAttribute('data-pref-tab-bar-style'),
    overflow: document.documentElement.scrollWidth
      - document.documentElement.clientWidth,
  };
}"""


def _probe(frontend_url, backend_url) -> int:
    page_errors: list[str] = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        context = browser.new_context(
            viewport={"width": 1280, "height": 900}, service_workers="block")
        page = context.new_page()
        page.on("pageerror", lambda exc: page_errors.append(str(exc)))
        page.route("**/*", lambda route: (
            route.continue_()
            if route.request.url.startswith((frontend_url + "/", backend_url + "/"))
            else route.abort()))
        context.add_init_script(
            "if (window === window.top) localStorage.setItem("
            f"'sangam-api-base', {json.dumps(backend_url + '/api')});")
        _api(backend_url, "/api/auth/register",
             {"username": "p38tabprobe", "password": "Probe-Test-Password-123"})
        page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)

        # Welcome/artwork unaffected: the auth/welcome overlay is up.
        page.wait_for_timeout(1200)
        welcome = page.evaluate("""() => ({
          overlay: !!document.querySelector('#authOverlay:not(.hidden)'),
          text: document.body.innerText.slice(0, 400)})""")
        check("welcome screen still first", welcome["overlay"],
              welcome["text"].replace("\n", " | ")[:120])
        page.screenshot(path=str(ARTIFACTS / "01-welcome.png"))

        page.get_by_role("button", name="Begin").click()
        page.wait_for_timeout(800)
        page.locator("#authUsername").fill("p38tabprobe")
        page.locator("#authPassword").fill("Probe-Test-Password-123")
        page.locator("#authSubmit").click()
        expect(page.locator("#authOverlay")).to_have_class(
            re.compile("hidden"), timeout=30000)
        page.wait_for_timeout(1500)

        # --- Default: see-through on paper light, 43px strip, AA ---
        m = page.evaluate(MEASURE)
        check("default strip transparent (light)", m["stripAlpha"] == 0, str(m))
        check("default pref is transparent", m["prefStyle"] == "transparent")
        check("strip height 43px (Phase 23)", abs(m["stripHeight"] - 43) <= 1,
              str(m["stripHeight"]))
        check("active tab chip solid + AA (light)",
              m["activeAlpha"] == 1 and m["activeContrast"] >= 4.5,
              f"alpha={m['activeAlpha']} cr={m['activeContrast']:.2f}")
        check("inactive tab text AA on page ground (light)",
              m["inactiveContrast"] >= 4.5, f"{m['inactiveContrast']:.2f}")
        page.screenshot(path=str(ARTIFACTS / "02-desktop-light-transparent.png"))

        # --- Theme Studio: Tab bar section ---
        page.locator("#profileSection").click()
        page.wait_for_timeout(500)
        page.locator("#preferencesBtn").click()
        page.wait_for_timeout(2000)
        page.locator("button.sp-cat", has_text="Appearance").first.click()
        page.wait_for_timeout(1500)
        section = page.locator("[data-tabbar-section]")
        check("Theme Studio Tab bar section renders", section.count() == 1)
        section.scroll_into_view_if_needed()
        pressed = page.evaluate("""() => Object.fromEntries(
          [...document.querySelectorAll('[data-tabbar-style]')]
            .map(b => [b.dataset.tabbarStyle, b.getAttribute('aria-pressed')]))""")
        check("See-through pressed by default",
              pressed == {"transparent": "true", "solid": "false",
                          "tint": "false"}, str(pressed))
        slider = page.locator("[data-tabbar-strength]")
        check("strength slider disabled while see-through",
              slider.is_disabled())
        preview_alpha = page.evaluate(
            "() => getComputedStyle(document.querySelector("
            "'.studio-tabbar-preview .tab-strip')).backgroundColor")
        check("live preview strip transparent too",
              preview_alpha in ("rgba(0, 0, 0, 0)", "transparent"),
              preview_alpha)

        # Solid: full bar, then strength 50% halves it.
        page.locator('[data-tabbar-style="solid"]').click()
        page.wait_for_timeout(600)
        m = page.evaluate(MEASURE)
        check("Solid bar fills the strip", m["stripAlpha"] == 1, m["stripBg"])
        check("slider enabled for Solid", not slider.is_disabled())
        page.evaluate("""() => { const s = document.querySelector(
          '[data-tabbar-strength]'); s.value = '50';
          s.dispatchEvent(new Event('input', {bubbles: true})); }""")
        page.wait_for_timeout(600)
        m = page.evaluate(MEASURE)
        check("strength 50% halves Solid alpha",
              abs(m["stripAlpha"] - 0.5) < 0.02, m["stripBg"])
        page.screenshot(path=str(ARTIFACTS / "03-studio-solid-50.png"))

        # Tint at full strength: 18% accent cap, still AA.
        page.locator('[data-tabbar-style="tint"]').click()
        page.evaluate("""() => { const s = document.querySelector(
          '[data-tabbar-strength]'); s.value = '100';
          s.dispatchEvent(new Event('input', {bubbles: true})); }""")
        page.wait_for_timeout(600)
        m = page.evaluate(MEASURE)
        check("Soft tint alpha = 18% cap", abs(m["stripAlpha"] - 0.18) < 0.02,
              m["stripBg"])
        check("inactive tab text AA on full tint (light)",
              m["inactiveContrast"] >= 4.5, f"{m['inactiveContrast']:.2f}")
        page.screenshot(path=str(ARTIFACTS / "04-studio-tint.png"))

        # Persisted per user on the server + across reload.
        page.wait_for_timeout(1500)
        server = page.evaluate("""async () => {
          const base = localStorage.getItem('sangam-api-base');
          const token = localStorage.getItem('sangam-access-token');
          const r = await fetch(base + '/user/settings',
            {headers: {Authorization: 'Bearer ' + token}});
          return {status: r.status, body: await r.json()};
        }""")
        settings = server["body"].get("settings", server["body"])
        check("choice persisted server-side per user",
              server["status"] == 200
              and settings.get("tabBarStyle") == "tint"
              and float(settings.get("tabBarOpacity", 0)) == 1.0,
              json.dumps(settings)[:200])
        page.reload(wait_until="domcontentloaded")
        page.wait_for_timeout(2500)
        m = page.evaluate(MEASURE)
        check("tint survives reload", m["prefStyle"] == "tint"
              and abs(m["stripAlpha"] - 0.18) < 0.02, str(m["stripBg"]))

        # Reset returns to see-through.
        page.locator("#profileSection").click()
        page.wait_for_timeout(500)
        page.locator("#preferencesBtn").click()
        page.wait_for_timeout(2000)
        page.locator("button.sp-cat", has_text="Appearance").first.click()
        page.wait_for_timeout(1200)
        page.locator("[data-tabbar-reset]").scroll_into_view_if_needed()
        page.locator("[data-tabbar-reset]").click()
        page.wait_for_timeout(600)
        m = page.evaluate(MEASURE)
        check("Reset tab bar → see-through",
              m["prefStyle"] == "transparent" and m["stripAlpha"] == 0,
              m["stripBg"])

        # --- Dark + high contrast: still transparent, still AA ---
        for theme, label in (("dark", "ink dark"), ("contrast", "high contrast")):
            page.evaluate("""async (theme) => {
              const store = await import('./js/shared/settings_store.js');
              store.setSetting('theme', theme);
            }""", theme)
            page.wait_for_timeout(700)
            m = page.evaluate(MEASURE)
            check(f"transparent + AA ({label})",
                  m["stripAlpha"] == 0 and m["inactiveContrast"] >= 4.5
                  and m["activeContrast"] >= 4.5,
                  f"theme={m['theme']} hc={m['highContrast']} "
                  f"inactive={m['inactiveContrast']:.2f} "
                  f"active={m['activeContrast']:.2f}")
            page.screenshot(
                path=str(ARTIFACTS / f"05-desktop-{theme}-transparent.png"))
        page.evaluate("""async () => {
          const store = await import('./js/shared/settings_store.js');
          store.setSetting('theme', 'light');
        }""")
        page.wait_for_timeout(700)

        # --- Mobile: topbar + strip see-through, no overflow ---
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(800)
        m = page.evaluate(MEASURE)
        check("mobile topbar visible + transparent",
              m["topbarVisible"] and m["topbarAlpha"] == 0, str(m))
        check("mobile strip transparent + AA",
              m["stripAlpha"] == 0 and m["inactiveContrast"] >= 4.5,
              f"{m['inactiveContrast']:.2f}")
        check("no horizontal overflow (mobile)", m["overflow"] <= 1,
              str(m["overflow"]))
        page.screenshot(path=str(ARTIFACTS / "06-mobile-transparent.png"))
        page.evaluate("""async () => {
          const store = await import('./js/shared/settings_store.js');
          store.setSetting('tabBarStyle', 'solid');
        }""")
        page.wait_for_timeout(700)
        m = page.evaluate(MEASURE)
        check("mobile Solid covers topbar + strip",
              m["topbarAlpha"] == 1 and m["stripAlpha"] == 1, str(m))
        page.screenshot(path=str(ARTIFACTS / "07-mobile-solid.png"))

        check("0 page errors", not page_errors, "; ".join(page_errors[:3]))
        browser.close()
    failed = [c for c in CHECKS if not c[1]]
    print(f"\n{len(CHECKS) - len(failed)}/{len(CHECKS)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
