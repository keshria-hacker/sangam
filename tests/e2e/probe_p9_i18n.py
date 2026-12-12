"""Standalone browser probe for P9-I18N.

Real Chromium, fresh scratch DB, mock provider. Registers, opens
Settings > Language, switches Hindi -> Tamil -> Urdu in the picker,
checks lang/dir/script, translated shell strings, honest coverage,
search, no horizontal overflow, persistence across reload, 0 page
errors. Screenshots internal only.

Run: .venv-linux/bin/python -u tests/e2e/probe_p9_i18n.py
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
ARTIFACTS = ROOT / "test-results" / "p9-i18n-probe"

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


def _api(backend_url, path, data=None, *, token=None, csrf=None, method=None):
    req = urllib.request.Request(
        backend_url + path,
        data=json.dumps(data).encode() if data is not None else None,
        headers={
            "Content-Type": "application/json",
            **({"Authorization": f"Bearer {token}"} if token else {}),
            **({"X-CSRF-Token": csrf} if csrf else {}),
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
    with tempfile.TemporaryDirectory(prefix="sangam-p9i18n-") as temporary:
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
            return _probe(frontend_url, backend_url, snapshot)
        finally:
            if proc.poll() is None:
                proc.terminate()
                with suppress(subprocess.TimeoutExpired):
                    proc.wait(timeout=10)
            log_handle.close()
            frontend.shutdown()
            frontend.server_close()



def _probe(frontend_url, backend_url, snapshot) -> int:
    page_errors: list[str] = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        context = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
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
             {"username": "p9i18nprobe", "password": "Probe-Test-Password-123"})
        page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
        page.locator("#authUsername").fill("p9i18nprobe")
        page.locator("#authPassword").fill("Probe-Test-Password-123")
        page.locator("#authSubmit").click()
        expect(page.locator("#authOverlay")).to_have_class(re.compile("hidden"), timeout=30000)
        page.wait_for_timeout(1500)

        # Settings > General > Personalization group holds the picker.
        page.locator("#profileSection").click()
        page.wait_for_timeout(500)
        page.locator("#preferencesBtn").click()
        page.wait_for_timeout(2000)
        chip = page.locator('[data-settings-group="personalization"]')
        if chip.count():
            chip.first.click()
            page.wait_for_timeout(1500)
        picker = page.locator("[data-language-picker]")
        check("language picker renders in Settings", picker.count() >= 1)
        items = page.locator(".lang-picker-item")
        check("picker lists 25 languages (22 scheduled + en/ar/es)",
              items.count() == 25, str(items.count()))
        text = picker.first.inner_text() if picker.count() else ""
        for native in ("हिन्दी", "বাংলা", "தமிழ்", "తెలుగు", "मराठी", "ગુજરાતી",
                       "ಕನ್ನಡ", "മലയാളം", "ਪੰਜਾਬੀ", "ଓଡ଼ିଆ", "অসমীয়া", "اردو",
                       "संस्कृतम्", "ᱥᱟᱱᱛᱟᱲᱤ", "ꯃꯩꯇꯩꯂꯣꯟ", "बड़ो"):
            check(f"native name present: {native}", native in text)
        check("honest coverage shown (full + partial)",
              "Fully translated" in text and "27% translated" in text,
              text[:200].replace("\n", " | "))

        # Search narrows the list.
        page.locator("[data-lang-search]").fill("tamil")
        page.wait_for_timeout(300)
        visible = page.evaluate(
            "() => [...document.querySelectorAll('.lang-picker-item')]"
            ".filter(e => !e.hidden).map(e => e.dataset.langCode)")
        check("picker search finds Tamil only", visible == ["ta"], str(visible))
        page.locator("[data-lang-search]").fill("")
        page.wait_for_timeout(300)

        def switch(code, lang_attr, direction, new_chat, welcome):
            page.locator(f'[data-lang-code="{code}"]').click()
            page.wait_for_timeout(1200)
            state = page.evaluate("""() => ({
              lang: document.documentElement.getAttribute('lang'),
              dir: document.documentElement.getAttribute('dir'),
              script: document.documentElement.getAttribute('data-script'),
              stored: localStorage.getItem('sangam:language'),
              newChat: document.querySelector('#newChatBtn span')?.textContent,
              welcome: document.querySelector('#welcomeScreen h1')?.textContent,
              composer: document.querySelector('#messageInput')?.getAttribute('placeholder'),
              overflow: document.documentElement.scrollWidth - innerWidth,
            })""")
            check(f"{code}: lang/dir", state["lang"] == lang_attr and state["dir"] == direction, str(state))
            check(f"{code}: shell strings translated",
                  state["newChat"] == new_chat and state["welcome"] == welcome, str(state))
            check(f"{code}: persisted locally", state["stored"] == code, str(state["stored"]))
            check(f"{code}: no horizontal overflow", state["overflow"] <= 1, str(state["overflow"]))
            page.screenshot(path=str(ARTIFACTS / f"lang-{code}.png"))
            return state

        switch("hi", "hi-IN", "ltr", "नई चैट", "कहाँ से शुरू करें?")
        switch("ta", "ta-IN", "ltr", "புதிய அரட்டை", "எங்கிருந்து தொடங்கலாம்?")
        ur = switch("ur", "ur-IN", "rtl", "نئی گفتگو", "کہاں سے شروع کریں؟")
        check("ur: nastaliq script stack", ur["script"] == "nastaliq", str(ur["script"]))

        # Account persistence: the setting saves server-side; reload keeps Urdu.
        page.wait_for_timeout(2500)
        page.reload(wait_until="domcontentloaded")
        page.wait_for_timeout(3000)
        state = page.evaluate("""() => ({
          lang: document.documentElement.getAttribute('lang'),
          dir: document.documentElement.getAttribute('dir'),
          newChat: document.querySelector('#newChatBtn span')?.textContent,
        })""")
        check("urdu persists across reload (account + device)",
              state["lang"] == "ur-IN" and state["dir"] == "rtl"
              and state["newChat"] == "نئی گفتگو", str(state))
        page.screenshot(path=str(ARTIFACTS / "lang-ur-reloaded.png"))
        check("0 page errors", not page_errors, str(page_errors[:3]))
        browser.close()
    failed = [c for c in CHECKS if not c[1]]
    print(f"\n{len(CHECKS) - len(failed)}/{len(CHECKS)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
