"""Standalone browser probe for P39-UI32-CUSTOM.

Real Chromium, fresh scratch DB, mock provider, desktop + mobile.
Picker Start-here/hidden per user, letter spacing, exact chat width,
saved-theme tab-bar capture, Email/Calendar typed-word honesty with
fetch-level delay/failure injection against the real backend.
Screenshots internal only; text-only reporting.

Run: .venv-linux/bin/python -u tests/e2e/probe_p39_ui32_custom.py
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
ARTIFACTS = ROOT / "test-results" / "p39-ui32-probe"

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
    with tempfile.TemporaryDirectory(prefix="sangam-p39ui-") as temporary:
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
             {"username": "p39uiprobe", "password": "Probe-Test-Password-123"})
        page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(1200)
        check("welcome screen still first",
              page.evaluate("() => !!document.querySelector('#authOverlay:not(.hidden)')"))
        page.get_by_role("button", name="Begin").click()
        page.wait_for_timeout(800)
        page.locator("#authUsername").fill("p39uiprobe")
        page.locator("#authPassword").fill("Probe-Test-Password-123")
        page.locator("#authSubmit").click()
        expect(page.locator("#authOverlay")).to_have_class(
            re.compile("hidden"), timeout=30000)
        page.wait_for_timeout(1500)

        # Phase 23 laws + draft-never-lost baseline.
        laws = page.evaluate("""() => ({
          stripH: document.querySelector('#tabStrip').getBoundingClientRect().height,
          stripBg: getComputedStyle(document.querySelector('#tabStrip')).backgroundColor,
          composerH: document.querySelector('#composer')?.getBoundingClientRect().height,
        })""")
        check("tab strip 43px + see-through default",
              abs(laws["stripH"] - 43) <= 1 and laws["stripBg"] in ("rgba(0, 0, 0, 0)", "transparent"),
              str(laws))
        check("compact composer default ~131px",
              laws["composerH"] is not None and laws["composerH"] < 150, str(laws["composerH"]))
        page.locator("#messageInput").fill("draft words that must survive")

        # --- Picker defaults ---
        page.locator("#tabAdd").click()
        page.wait_for_timeout(500)
        start = page.evaluate(
            "() => [...document.querySelectorAll('[data-picker-start]')]"
            ".map(b => b.dataset.pickerStart)")
        check("Start here default order",
              start == ["create.documents", "work.automations", "work.email",
                        "work.calendar", "create.image", "knowledge.files"], str(start))
        check("Customise this menu entry present",
              page.locator("[data-picker-customise]").count() == 1)

        # --- Customise: move Email up, remove Image, hide Security ---
        page.locator("[data-picker-customise]").click()
        page.wait_for_timeout(2500)
        check("Your + menu editor opens from picker",
              page.locator("[data-p-picker]").count() == 1
              and page.evaluate(
                  "() => document.body.textContent.includes('Your + menu')"))
        page.locator('[data-p-picker-up="work.email"]').click()
        page.wait_for_timeout(400)
        page.locator('[data-p-picker-remove="create.image"]').click()
        page.wait_for_timeout(400)
        page.locator("[data-p-picker] summary").click()
        page.locator('[data-p-picker-hide="work.security"]').check()
        page.wait_for_timeout(600)
        page.locator("#tabAdd").click()
        page.wait_for_timeout(500)
        start = page.evaluate(
            "() => [...document.querySelectorAll('[data-picker-start]')]"
            ".map(b => b.dataset.pickerStart)")
        check("Start here honours user order/removal",
              start == ["create.documents", "work.email", "work.automations",
                        "work.calendar", "knowledge.files"], str(start))
        page.locator("[data-picker-search-input]").fill("security")
        page.wait_for_timeout(400)
        hidden_gone = page.evaluate(
            "() => !document.querySelector('[data-tab-tool=\"work.security\"]')")
        check("hidden feature absent from picker search", hidden_gone)
        page.keyboard.press("Escape")
        page.wait_for_timeout(300)
        draft = page.evaluate("() => document.querySelector('#messageInput')?.value")
        check("chat draft survived picker/settings trip",
              draft == "draft words that must survive", repr(draft))

        # Reset picker from the editor.
        page.locator("#tabAdd").click()
        page.wait_for_timeout(400)
        page.locator("[data-picker-customise]").click()
        page.wait_for_timeout(1500)
        page.locator("[data-p-picker-reset]").click()
        page.wait_for_timeout(600)
        page.locator("#tabAdd").click()
        page.wait_for_timeout(400)
        start = page.evaluate(
            "() => [...document.querySelectorAll('[data-picker-start]')]"
            ".map(b => b.dataset.pickerStart)")
        check("picker reset restores defaults",
              start == ["create.documents", "work.automations", "work.email",
                        "work.calendar", "create.image", "knowledge.files"], str(start))
        page.keyboard.press("Escape")

        # --- Letter spacing + exact chat width via Settings search ---
        page.locator("#spSearchInput").fill("Letter spacing")
        page.wait_for_timeout(800)
        page.locator('.sp-setting-row[data-key="letterSpacing"] select').select_option("wide")
        page.wait_for_timeout(500)
        ls = page.evaluate("() => getComputedStyle(document.body).letterSpacing")
        check("letter spacing Wide applies live", ls not in ("normal", "0px"), ls)
        page.locator("#spSearchInput").fill("Chat width")
        page.wait_for_timeout(800)
        width_input = page.locator('.sp-setting-row[data-key="chatColumnWidth"] input')
        width_input.fill("900")
        width_input.dispatch_event("change")
        page.wait_for_timeout(500)
        cw = page.evaluate(
            "() => getComputedStyle(document.body).getPropertyValue('--chat-column-width').trim()")
        check("exact chat width 900px applies live", cw == "900px", cw)
        # Reset both rows.
        for key in ("letterSpacing", "chatColumnWidth"):
            page.locator("#spSearchInput").fill(
                "Letter spacing" if key == "letterSpacing" else "Chat width")
            page.wait_for_timeout(600)
            page.locator(f'.sp-setting-row[data-key="{key}"] .sp-reset-btn').click()
            page.wait_for_timeout(400)
        ls = page.evaluate("() => getComputedStyle(document.body).letterSpacing")
        check("letter spacing reset is exact", ls in ("normal", "0px"), ls)

        # --- Saved theme captures tab-bar look ---
        # Set tint + 50% in Theme Studio (the real user path), save a
        # theme, switch to Solid, apply the theme: tint returns.
        page.locator("button.sp-cat", has_text="Appearance").first.click()
        page.wait_for_timeout(1500)
        page.locator('[data-tabbar-style="tint"]').click()
        page.evaluate("""() => { const s = document.querySelector(
          '[data-tabbar-strength]'); s.value = '50';
          s.dispatchEvent(new Event('input', {bubbles: true})); }""")
        page.wait_for_timeout(800)
        name_input = page.locator("[data-saved-name]")
        name_input.scroll_into_view_if_needed()
        name_input.fill("Probe theme")
        page.locator("[data-saved-create]").click()
        page.wait_for_timeout(1200)
        saved = page.evaluate("""async () => {
          const base = localStorage.getItem('sangam-api-base');
          const token = localStorage.getItem('sangam-access-token');
          const r = await fetch(base + '/user/settings',
            {headers: {Authorization: 'Bearer ' + token}});
          const body = await r.json();
          const settings = body.settings || body;
          return JSON.parse(settings.savedThemes || '{"themes":[]}');
        }""")
        themes = saved.get("themes", [])
        check("saved theme captured tab-bar tint 0.5",
              bool(themes) and themes[-1].get("tabBar") == {"style": "tint", "opacity": 0.5},
              json.dumps(themes[-1] if themes else {}))
        page.locator('[data-tabbar-style="solid"]').click()
        page.wait_for_timeout(800)
        pref = page.evaluate(
            "() => document.body.getAttribute('data-pref-tab-bar-style')")
        check("tab bar switched to solid before apply", pref == "solid", str(pref))
        apply_btn = page.locator("[data-saved-apply]").last
        apply_btn.scroll_into_view_if_needed()
        apply_btn.click()
        page.wait_for_timeout(1000)
        pref = page.evaluate(
            "() => document.body.getAttribute('data-pref-tab-bar-style')")
        check("applying saved theme restores tab-bar look", pref == "tint", str(pref))

        # Fetch injection helpers (delay/failure against real backend).
        page.evaluate("""() => {
          const orig = window.fetch;
          window.__inject = {};
          window.fetch = async (...args) => {
            const url = String(args[0]);
            const method = (args[1] && args[1].method) || 'GET';
            const inj = window.__inject;
            if (inj.failMessages && url.includes('/email/messages?')) {
              return new Response(JSON.stringify({detail: 'Injected failure'}),
                {status: 500, headers: {'Content-Type': 'application/json'}});
            }
            if (inj.delayDraftPut && url.includes('/email/drafts/')
                && method === 'PUT') {
              await new Promise((r) => setTimeout(r, 1600));
            }
            if (inj.delayEventPut && url.includes('/calendar/events/')
                && method === 'PUT') {
              await new Promise((r) => setTimeout(r, 1600));
            }
            if (inj.failSearch && url.includes('/calendar/events?')
                && url.includes('q=')) {
              return new Response(JSON.stringify({detail: 'Injected failure'}),
                {status: 500, headers: {'Content-Type': 'application/json'}});
            }
            if (inj.delaySearch && url.includes('/calendar/events?')
                && url.includes('q=')) {
              await new Promise((r) => setTimeout(r, 1600));
            }
            return orig(...args);
          };
        }""")

        # --- Email honesty ---
        page.locator("#tabAdd").click()
        page.wait_for_timeout(400)
        page.locator('[data-picker-start="work.email"]').click()
        page.wait_for_timeout(2000)
        page.locator('[data-email="compose"]').click()
        page.wait_for_timeout(500)
        page.locator('[data-email-draft-form] [name="to"]').fill("friend@example.com")
        page.locator('[data-email-draft-form] [name="subject"]').fill("Probe draft")
        page.locator('[data-email-draft-form] [name="body"]').fill("first words")
        page.locator('[data-email="compose"]').click()
        page.wait_for_timeout(600)
        check("compose over typed draft asks first",
              page.locator("[data-confirm-cancel]").count() == 1)
        page.locator("[data-confirm-cancel]").click()
        page.wait_for_timeout(400)
        body_val = page.locator('[data-email-draft-form] [name="body"]').input_value()
        check("declining discard keeps typed words", body_val == "first words", body_val)
        page.locator('[data-email-draft-form] [type="submit"]').click()
        page.wait_for_timeout(1500)
        check("draft saved and listed",
              "Probe draft" in page.locator("[data-email-drafts]").inner_text())
        page.locator("[data-draft-edit]").first.click()
        page.wait_for_timeout(500)
        page.locator('[data-email-draft-form] [name="body"]').fill("edited unsaved words")
        page.locator("[data-draft-send]").first.click()
        page.wait_for_timeout(600)
        check("send held over unsaved edits (no confirm, no send)",
              page.locator("[data-confirm-ok]").count() == 0
              and "older saved words" in page.locator("body").inner_text())
        # Words typed while saving stay, named unsaved.
        page.evaluate("() => { window.__inject.delayDraftPut = true; }")
        page.locator('[data-email-draft-form] [type="submit"]').click()
        page.wait_for_timeout(300)
        page.locator('[data-email-draft-form] [name="body"]').fill("typed while saving")
        page.wait_for_timeout(2200)
        page.evaluate("() => { window.__inject.delayDraftPut = false; }")
        status = page.locator("[data-email-editor-status]").inner_text()
        body_val = page.locator('[data-email-draft-form] [name="body"]').input_value()
        check("words typed while saving kept + named unsaved",
              body_val == "typed while saving" and "while saving" in status,
              f"{body_val!r} / {status!r}")
        page.locator('[data-email="cancel-editor"]').click()
        page.wait_for_timeout(500)
        check("cancel with unsaved words asks first",
              page.locator("[data-confirm-ok]").count() == 1)
        page.locator("[data-confirm-ok]").click()
        page.wait_for_timeout(400)
        check("discard closes editor",
              page.locator("[data-email-draft-form]").count() == 0)
        # Failed message load keeps + labels.
        page.evaluate("() => { window.__inject.failMessages = true; }")
        # Category select is disabled with no account; dispatch the
        # same change a connected account would fire.
        page.evaluate("""() => { const el = document.querySelector(
          '[data-email-category]'); el.value = 'urgent';
          el.dispatchEvent(new Event('change', {bubbles: true})); }""")
        page.wait_for_timeout(800)
        list_status = page.locator("[data-email-list-status]").inner_text()
        check("failed message load labelled with retry",
              "could not be loaded" in list_status and "Try again" in list_status,
              list_status[:120])
        page.evaluate("() => { window.__inject.failMessages = false; }")
        page.locator("[data-email-list-retry]").click()
        page.wait_for_timeout(1000)
        check("retry recovers message list",
              page.locator("[data-email-list-status]").inner_text().strip() == "")

        # --- Calendar honesty ---
        page.locator("#tabAdd").click()
        page.wait_for_timeout(400)
        page.locator('[data-picker-start="work.calendar"]').click()
        page.wait_for_timeout(2000)
        page.locator('[data-cal="new"]').click()
        page.wait_for_timeout(500)
        page.locator('[data-cal-form] [name="title"]').fill("Probe event")
        page.locator('[data-cal="new"]').click()
        page.wait_for_timeout(600)
        check("new event over typed edits asks first",
              page.locator("[data-confirm-cancel]").count() == 1)
        page.locator("[data-confirm-cancel]").click()
        page.wait_for_timeout(400)
        title_val = page.locator('[data-cal-form] [name="title"]').input_value()
        check("declining discard keeps event title", title_val == "Probe event", title_val)
        page.locator('[data-cal-form] [type="submit"]').click()
        page.wait_for_timeout(1500)
        check("event created and shown",
              "Probe event" in page.locator("[data-cal-body]").inner_text())
        page.locator("[data-cal-event]").first.click()
        page.wait_for_timeout(1000)
        page.evaluate("() => { window.__inject.delayEventPut = true; }")
        page.locator('[data-cal-form] [type="submit"]').click()
        page.wait_for_timeout(300)
        page.locator('[data-cal-form] [name="title"]').fill("Probe event edited")
        page.wait_for_timeout(2200)
        page.evaluate("() => { window.__inject.delayEventPut = false; }")
        cal_status = page.locator("[data-cal-form-status]").inner_text()
        title_val = page.locator('[data-cal-form] [name="title"]').input_value()
        check("event edits typed while saving kept + named unsaved",
              title_val == "Probe event edited" and "while saving" in cal_status,
              f"{title_val!r} / {cal_status!r}")
        page.locator('[data-cal-form] [type="submit"]').click()
        page.wait_for_timeout(1500)
        # Search: success, then failure keeps results, clear stops late.
        page.locator("[data-cal-search]").fill("Probe")
        page.locator('[data-cal-search-form] [type="submit"]').click()
        page.wait_for_timeout(1200)
        check("calendar search finds event",
              "match" in page.locator("[data-cal-search-results]").inner_text())
        page.evaluate("() => { window.__inject.failSearch = true; }")
        page.locator('[data-cal-search-form] [type="submit"]').click()
        page.wait_for_timeout(800)
        search_status = page.locator("[data-cal-search-status]").inner_text()
        check("failed search keeps results labelled",
              "Search failed" in search_status
              and "match" in page.locator("[data-cal-search-results]").inner_text(),
              search_status[:120])
        page.evaluate("() => { window.__inject.failSearch = false;"
                      " window.__inject.delaySearch = true; }")
        page.locator('[data-cal-search-form] [type="submit"]').click()
        page.wait_for_timeout(300)
        page.locator("[data-cal-search-clear]").click()
        page.wait_for_timeout(2200)
        page.evaluate("() => { window.__inject.delaySearch = false; }")
        check("cleared search does not resurrect",
              page.locator("[data-cal-search-results]").inner_text().strip() == "")
        overflow = page.evaluate(
            "() => document.documentElement.scrollWidth"
            " - document.documentElement.clientWidth")
        check("no horizontal overflow desktop", overflow <= 1, str(overflow))
        page.screenshot(path=str(ARTIFACTS / "01-desktop.png"))

        # --- Mobile ---
        page.set_viewport_size({"width": 390, "height": 844})
        page.reload(wait_until="domcontentloaded")
        page.wait_for_timeout(2500)
        page.locator("#tabAdd").click()
        page.wait_for_timeout(600)
        start = page.evaluate(
            "() => [...document.querySelectorAll('[data-picker-start]')]"
            ".map(b => b.dataset.pickerStart)")
        check("mobile Start here present", len(start) == 6, str(start))
        page.keyboard.press("Escape")
        overflow = page.evaluate(
            "() => document.documentElement.scrollWidth"
            " - document.documentElement.clientWidth")
        check("no horizontal overflow mobile", overflow <= 1, str(overflow))
        page.screenshot(path=str(ARTIFACTS / "02-mobile.png"))

        check("0 page errors", not page_errors, "; ".join(page_errors[:3]))
        browser.close()
    failed = [c for c in CHECKS if not c[1]]
    print(f"\n{len(CHECKS) - len(failed)}/{len(CHECKS)} PASS")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
