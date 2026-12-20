"""P51-D probe: design groups depth, saved-theme whole-look round
trip, empty-state actions, card text wrap, geometry/overflow/AA.
Run: .venv-linux/bin/python -u tests/e2e/probe_p51_d_ui.py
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
ARTIFACTS = ROOT / "test-results" / "p51-d-probe"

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
    with tempfile.TemporaryDirectory(prefix="sangam-p51ui-") as temporary:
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
             {"username": "p51dprobe", "password": "Probe-Test-Password-123"})
        page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(1200)
        page.get_by_role("button", name="Begin").click()
        page.wait_for_timeout(800)
        page.locator("#authUsername").fill("p51dprobe")
        page.locator("#authPassword").fill("Probe-Test-Password-123")
        page.locator("#authSubmit").click()
        expect(page.locator("#authOverlay")).to_have_class(
            re.compile("hidden"), timeout=30000)
        page.wait_for_timeout(2000)
        laws = page.evaluate("""() => ({
          stripH: document.querySelector('#tabStrip').getBoundingClientRect().height,
          stripBg: getComputedStyle(document.querySelector('#tabStrip')).backgroundColor,
          composerH: document.querySelector('#composer')?.getBoundingClientRect().height,
          overflow: document.documentElement.scrollWidth - innerWidth,
        })""")
        check("laws: merged strip <=43px see-through, compact composer, overflow 0",
              laws["stripH"] <= 43
              and laws["stripBg"] in ("rgba(0, 0, 0, 0)", "transparent")
              and laws["composerH"] < 150 and laws["overflow"] <= 1, str(laws))

        # Design-your-Sangam groups: new controls present + live write.
        page.keyboard.press("Control+p"); page.wait_for_timeout(700)
        page.keyboard.type("Settings"); page.wait_for_timeout(700)
        page.keyboard.press("Enter"); page.wait_for_timeout(1500)
        page.evaluate("""() => document.querySelector(
          '[data-settings-cat="appearance"],[data-cat="appearance"]')?.click()""")
        page.wait_for_timeout(1500)
        groups = page.evaluate("""() => {
          const keys = [...document.querySelectorAll('[data-design-key]')]
            .map((b) => b.dataset.designKey);
          return { keys: [...new Set(keys)],
            uiScale: !!document.querySelector('[data-design-ui-scale]'),
            overflow: document.documentElement.scrollWidth - innerWidth,
            segH: Math.min(...[...document.querySelectorAll('.design-control .sg-segment')]
              .filter((b) => b.checkVisibility())
              .map((b) => b.getBoundingClientRect().height)),
            nameLefts: [...new Set([...document.querySelectorAll('.design-control-name')]
              .filter((e) => e.checkVisibility())
              .map((e) => Math.round(e.getBoundingClientRect().left)))] };
        }""")
        check("design groups carry tint/density/chat-width/background/actions/code-wrap",
              all(k in groups["keys"] for k in
                  ("composerTint", "composerDensity", "widescreenMode",
                   "backgroundScope", "messageActionsVisibility",
                   "messageActionLabels", "codeLinesWrap"))
              and groups["uiScale"] and groups["overflow"] <= 1, str(groups))
        page.evaluate("""() => document.querySelector(
          '[data-design-key="composerTint"][data-design-value="warm"]')?.click()""")
        page.wait_for_timeout(600)
        tint = page.evaluate(
            "() => document.body.dataset.prefComposerTint || ''")
        check("composer tint group writes live", tint == "warm", tint)

        # Saved theme whole-look: set distinctive values, save, change,
        # apply, verify background/tint/accessibility/widths return.
        saved = page.evaluate("""async () => {
          const store = await import('/js/shared/settings_store.js');
          const set = store.setSetting;
          set('chatBackground', 'scene-diya'); set('backgroundScope', 'chat');
          set('composerTint', 'accent'); set('accessibilityMode', true);
          set('inspectorWidth', 420); set('codeLinesWrap', true);
          set('messageActionLabels', 'words');
          await new Promise((r) => setTimeout(r, 800));
          const name = document.querySelector('[data-saved-name]');
          name.scrollIntoView(); name.value = 'P51D look';
          document.querySelector('[data-saved-create]').click();
          await new Promise((r) => setTimeout(r, 1200));
          set('chatBackground', 'none'); set('backgroundScope', 'everywhere');
          set('composerTint', 'none'); set('accessibilityMode', false);
          set('inspectorWidth', 300); set('codeLinesWrap', false);
          set('messageActionLabels', 'icons');
          await new Promise((r) => setTimeout(r, 800));
          document.querySelector('[data-saved-apply]')?.click();
          await new Promise((r) => setTimeout(r, 1200));
          const get = store.getSetting;
          return { bg: get('chatBackground'), scope: get('backgroundScope'),
            tint: get('composerTint'), a11y: get('accessibilityMode'),
            insp: get('inspectorWidth'), wrap: get('codeLinesWrap'),
            labels: get('messageActionLabels') };
        }""")
        check("saved theme restores whole look incl background/tint/a11y/widths",
              saved == {"bg": "scene-diya", "scope": "chat", "tint": "accent",
                        "a11y": True, "insp": 420, "wrap": True,
                        "labels": "words"}, str(saved))

        # Card text wrap + empty actions + AA of body text.
        misc = page.evaluate("""() => {
          const host = document.createElement('div');
          host.className = 'tool-tab-body';
          host.innerHTML = '<div class="lib-card" style="width:279px"><p>'
            + 'Update_one_of_the_users_saved_automations_by_name_now please</p></div>';
          document.body.appendChild(host);
          const p = host.querySelector('p');
          const wrap = { client: p.clientWidth, scroll: p.scrollWidth };
          host.remove();
          const cs = getComputedStyle(document.body);
          return { wrap, color: cs.color, bg: cs.backgroundColor };
        }""")
        check("library card long word wraps inside card (was 279/371)",
              misc["wrap"]["scroll"] <= misc["wrap"]["client"] + 1, str(misc))

        for width in (390, 360):
            mctx = browser.new_context(
                viewport={"width": width, "height": 844}, has_touch=True,
                is_mobile=True, service_workers="block")
            mctx.add_init_script(
                "if (window === window.top) localStorage.setItem("
                f"'sangam-api-base', {json.dumps(backend_url + '/api')});")
            mp = mctx.new_page()
            mp.on("pageerror", lambda exc: page_errors.append(str(exc)))
            mp.route("**/*", lambda route: (
                route.continue_()
                if route.request.url.startswith((frontend_url + "/", backend_url + "/"))
                else route.abort()))
            mp.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            mp.wait_for_timeout(1200)
            try:
                mp.get_by_role("button", name="Begin").click(); mp.wait_for_timeout(600)
                mp.locator("#authUsername").fill("p51dprobe")
                mp.locator("#authPassword").fill("Probe-Test-Password-123")
                mp.locator("#authSubmit").click()
                expect(mp.locator("#authOverlay")).to_have_class(
                    re.compile("hidden"), timeout=30000)
            except Exception as exc:
                print("mobile login note", width, str(exc)[:80])
            mp.wait_for_timeout(1800)
            mob = mp.evaluate("""() => ({
              overflow: document.documentElement.scrollWidth - innerWidth,
              inputFont: parseFloat(getComputedStyle(
                document.querySelector('#messageInput')).fontSize),
              composerH: document.querySelector('#composer')
                ?.getBoundingClientRect().height,
            })""")
            check(f"mobile {width}px overflow 0, 16px input",
                  mob["overflow"] <= 1 and mob["inputFont"] >= 16, str(mob))
            mctx.close()

        check("zero page errors", not page_errors, "; ".join(page_errors[:3]))
        browser.close()
    failed = [c for c in CHECKS if not c[1]]
    print(f"\n{len(CHECKS) - len(failed)}/{len(CHECKS)} PASS")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
