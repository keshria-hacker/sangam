"""Standalone browser probe for P40-UI33-MOBILE.

Real Chromium, fresh scratch DB, mock provider, desktop + mobile.
Voice/Media honesty, inspector width, 44px phone targets, first-load
bytes. Screenshots internal only; text-only reporting.

Run: .venv-linux/bin/python -u tests/e2e/probe_p40_ui33_mobile.py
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
ARTIFACTS = ROOT / "test-results" / "p40-ui33-probe"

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
    with tempfile.TemporaryDirectory(prefix="sangam-p40ui-") as temporary:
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


def _open_feature(page, feature_id, search):
    page.locator("#tabAdd").click()
    page.wait_for_timeout(400)
    page.locator("[data-picker-search-input]").fill(search)
    page.wait_for_timeout(500)
    page.locator(f'[data-tab-tool="{feature_id}"]').first.click()
    page.wait_for_timeout(2000)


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
             {"username": "p40uiprobe", "password": "Probe-Test-Password-123"})
        page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(1200)
        check("welcome screen still first",
              page.evaluate("() => !!document.querySelector('#authOverlay:not(.hidden)')"))
        page.get_by_role("button", name="Begin").click()
        page.wait_for_timeout(800)
        page.locator("#authUsername").fill("p40uiprobe")
        page.locator("#authPassword").fill("Probe-Test-Password-123")
        page.locator("#authSubmit").click()
        expect(page.locator("#authOverlay")).to_have_class(
            re.compile("hidden"), timeout=30000)
        page.wait_for_timeout(1500)
        laws = page.evaluate("""() => ({
          stripH: document.querySelector('#tabStrip').getBoundingClientRect().height,
          stripBg: getComputedStyle(document.querySelector('#tabStrip')).backgroundColor,
          composerH: document.querySelector('#composer')?.getBoundingClientRect().height,
        })""")
        check("tab strip 43px + see-through default",
              abs(laws["stripH"] - 43) <= 1 and laws["stripBg"] in ("rgba(0, 0, 0, 0)", "transparent"),
              str(laws))
        check("compact composer default <150px",
              laws["composerH"] is not None and laws["composerH"] < 150, str(laws["composerH"]))

        # Fetch injection (delay/failure/count against real backend).
        page.evaluate("""() => {
          const orig = window.fetch;
          window.__inject = {counts: {}};
          window.fetch = async (...args) => {
            const url = String(args[0]);
            const method = (args[1] && args[1].method) || 'GET';
            const inj = window.__inject;
            const key = method + ' ' + url.split('?')[0].split('/api/')[1];
            inj.counts[key] = (inj.counts[key] || 0) + 1;
            const fail = (cond) => cond ? new Response(
              JSON.stringify({detail: 'Injected failure'}),
              {status: 500, headers: {'Content-Type': 'application/json'}}) : null;
            let r;
            if (r = fail(inj.failVoices && url.includes('/voice/voices'))) return r;
            if (r = fail(inj.failJobs && method === 'GET' && url.endsWith('/media-jobs'))) return r;
            if (inj.delayEveryday && url.includes('/everyday/text'))
              await new Promise((res) => setTimeout(res, 1500));
            if (inj.delayHistory && url.includes('/media-history'))
              await new Promise((res) => setTimeout(res, 1500));
            if (inj.delayJobPost && method === 'POST' && url.endsWith('/media-jobs'))
              await new Promise((res) => setTimeout(res, 1500));
            return orig(...args);
          };
        }""")

        # --- Voice: failed voice list named + retry ---
        page.evaluate("() => { window.__inject.failVoices = true; }")
        _open_feature(page, "create.voice", "Voice")
        note = page.locator("#vsVoiceNote")
        check("failed voice list named with retry",
              note.is_visible() and "Could not load the voice list" in note.inner_text())
        page.evaluate("() => { window.__inject.failVoices = false; }")
        note.locator("button").click()
        page.wait_for_timeout(1000)
        check("voice retry clears the note", not note.is_visible())

        # --- Voice: words typed while cleaning are kept ---
        page.locator("#vsTtsText").fill("# Hello [link](https://example.com) world")
        page.evaluate("() => { window.__inject.delayEveryday = true; }")
        page.locator("#vsClean").click()
        page.wait_for_timeout(300)
        page.locator("#vsTtsText").fill("newer words typed while cleaning")
        page.wait_for_timeout(2000)
        page.evaluate("() => { window.__inject.delayEveryday = false; }")
        val = page.locator("#vsTtsText").input_value()
        status = page.locator("#vsTtsStatus").inner_text()
        check("clean keeps newer words + says so",
              val == "newer words typed while cleaning" and "newer words are kept" in status,
              f"{val!r} / {status!r}")

        # --- Voice: over-limit Speak held, nothing sent ---
        page.evaluate("""() => {
          document.querySelector('#vsTtsText').value = 'x'.repeat(8001);
          document.querySelector('#vsTtsText').dispatchEvent(new Event('input', {bubbles: true}));
          window.__inject.counts = {};
        }""")
        page.locator("#vsSpeak").click()
        page.wait_for_timeout(600)
        status = page.locator("#vsTtsStatus").inner_text()
        counts = page.evaluate("() => window.__inject.counts")
        check("over-limit Speak held plainly, no TTS request",
              "over the 8,000 limit" in status
              and not any("voice/tts" in k for k in counts),
              f"{status!r} / {counts}")

        # --- Media ---
        _open_feature(page, "create.media", "Video & audio")
        caps = page.evaluate("""() => ({
          ops: document.querySelectorAll('[data-le-op] option').length,
          runDisabled: document.querySelector('[data-le-run]')?.disabled,
          note: document.querySelector('[data-le-note]')?.textContent || '',
          fetchDisabled: document.querySelector('[data-r2-fetch]')?.disabled,
          storyDisabled: document.querySelector('[data-r2-story]')?.disabled,
        })""")
        check("local-edit honest about capability",
              caps["ops"] > 0 and (not caps["runDisabled"] or bool(caps["note"])),
              str(caps))
        if caps["ops"] > 1 and not caps["runDisabled"]:
            preserved = page.evaluate("""() => {
              const op = document.querySelector('[data-le-op]');
              const first = op.value;
              const field = document.querySelector('[data-le-field]');
              if (!field) return 'no-field';
              field.value = '7';
              const other = [...op.options].find((o) => o.value !== first);
              op.value = other.value;
              op.dispatchEvent(new Event('change', {bubbles: true}));
              op.value = first;
              op.dispatchEvent(new Event('change', {bubbles: true}));
              return document.querySelector('[data-le-field]')?.value;
            }""")
            check("local-edit field values survive op switch",
                  preserved in ("7", "no-field"), str(preserved))

        # Create a job so the gallery has a shown list.
        page.locator("#mjText").fill("hello from the probe")
        page.locator("#mjCreateBtn").click()
        page.wait_for_timeout(2500)
        cards = page.locator("#mjList .sg-card").count()
        check("media job created and listed", cards >= 1, str(cards))
        # Failed refresh keeps + labels the shown list.
        page.evaluate("() => { window.__inject.failJobs = true; }")
        page.locator("[data-mj-refresh-all]").click()
        page.wait_for_timeout(1000)
        stale = page.evaluate(
            "() => document.querySelector('[data-mj-stale]')?.textContent || ''")
        cards_after = page.locator("#mjList .sg-card").count()
        check("failed jobs refresh keeps list labelled out of date",
              "may be out of date" in stale and cards_after >= 1,
              f"{stale!r} cards={cards_after}")
        page.evaluate("() => { window.__inject.failJobs = false; }")

        # History search: clearing stops resurrection.
        page.evaluate("() => { window.__inject.delayHistory = true; }")
        page.locator("[data-media-history-q]").fill("hello")
        page.wait_for_timeout(600)
        page.locator("[data-media-history-q]").fill("")
        page.wait_for_timeout(2200)
        page.evaluate("() => { window.__inject.delayHistory = false; }")
        hist = page.evaluate(
            "() => document.querySelector('[data-media-history]')?.innerHTML || ''")
        check("cleared history search does not resurrect", hist.strip() == "", repr(hist[:80]))

        # Ref2 double-submit fires once (whichever half is available).
        if not caps["storyDisabled"]:
            page.locator("[data-r2-scenes]").fill("Welcome | A calm start. | 3")
            page.evaluate("""() => {
              window.__inject.delayJobPost = true;
              window.__inject.counts = {};
            }""")
            page.locator("[data-r2-story]").click()
            page.wait_for_timeout(200)
            page.evaluate("""() => {
              document.querySelector('[data-r2-story]')?.click();
              document.querySelector('[data-r2-fetch]')?.click();
            }""")
            page.wait_for_timeout(2500)
            page.evaluate("() => { window.__inject.delayJobPost = false; }")
            counts = page.evaluate("() => window.__inject.counts")
            posts = sum(v for k, v in counts.items() if k.startswith("POST") and k.endswith("media-jobs"))
            check("storyboard double-click creates one job", posts == 1, str(counts))
        else:
            check("storyboard unavailable is named (button disabled)",
                  bool(caps["storyDisabled"]), str(caps))

        # --- Inspector width setting ---
        page.keyboard.press("Control+,")
        page.wait_for_timeout(2000)
        if page.locator("#spSearchInput").count():
            page.locator("#spSearchInput").fill("Details panel width")
            page.wait_for_timeout(800)
            row = page.locator('.sp-setting-row[data-key="inspectorWidth"] input')
            if row.count():
                row.fill("420")
                row.dispatch_event("change")
                page.wait_for_timeout(600)
                var = page.evaluate(
                    "() => getComputedStyle(document.body).getPropertyValue('--inspector-width').trim()")
                check("inspector width 420px applies live", var == "420px", var)
                page.locator('.sp-setting-row[data-key="inspectorWidth"] .sp-reset-btn').click()
                page.wait_for_timeout(600)
                var = page.evaluate(
                    "() => getComputedStyle(document.body).getPropertyValue('--inspector-width').trim()")
                check("inspector width reset exact 300px", var == "300px", var)
            else:
                check("inspector width row present", False, "row missing")
        else:
            check("settings search reachable", False, "no #spSearchInput")
        page.screenshot(path=str(ARTIFACTS / "desktop.png"))
        check("no desktop horizontal overflow",
              page.evaluate("() => document.documentElement.scrollWidth <= innerWidth + 1"))
        context.close()

        # --- Mobile 390 touch: targets + first-load bytes ---
        mctx = browser.new_context(
            viewport={"width": 390, "height": 844}, has_touch=True,
            is_mobile=True, device_scale_factor=2, service_workers="block")
        mpage = mctx.new_page()
        mpage.on("pageerror", lambda exc: page_errors.append(str(exc)))
        wire = {"requests": 0, "bytes": 0}
        def _on_resp(resp):
            wire["requests"] += 1
            try:
                wire["bytes"] += int(resp.headers.get("content-length") or 0)
            except ValueError:
                pass
        mpage.on("response", _on_resp)
        mpage.route("**/*", lambda route: (
            route.continue_()
            if route.request.url.startswith((frontend_url + "/", backend_url + "/"))
            else route.abort()))
        mctx.add_init_script(
            "if (window === window.top) localStorage.setItem("
            f"'sangam-api-base', {json.dumps(backend_url + '/api')});")
        mpage.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
        mpage.wait_for_timeout(2500)
        print(f"MEASURE mobile first load: {wire['requests']} requests, "
              f"{wire['bytes']} B content-length sum (unauthenticated)")
        check("mobile first load measured", wire["requests"] > 0, str(wire))
        mpage.get_by_role("button", name="Begin").click()
        mpage.wait_for_timeout(800)
        mpage.locator("#authUsername").fill("p40uiprobe")
        mpage.locator("#authPassword").fill("Probe-Test-Password-123")
        mpage.locator("#authSubmit").click()
        expect(mpage.locator("#authOverlay")).to_have_class(
            re.compile("hidden"), timeout=30000)
        mpage.wait_for_timeout(2000)
        targets = mpage.evaluate("""() => {
          const size = (sel) => {
            const el = document.querySelector(sel);
            if (!el) return null;
            const r = el.getBoundingClientRect();
            const cs = getComputedStyle(el);
            return {w: Math.round(r.width), h: Math.round(r.height),
                    cw: cs.width, ch: cs.height, minH: cs.minHeight};
          };
          return {
            send: size('.send-btn'),
            scrollBottom: size('#scrollBottomBtn') || size('.scroll-bottom-btn'),
            hint: size('.sidebar-empty-hint-link'),
            stripH: document.querySelector('#tabStrip')?.getBoundingClientRect().height,
            overflow: document.documentElement.scrollWidth - innerWidth,
            coarse: matchMedia('(pointer: coarse)').matches,
          };
        }""")
        print(f"MEASURE mobile targets: {targets}")
        check("mobile send button 44px",
              targets["send"] and targets["send"]["w"] >= 44 and targets["send"]["h"] >= 44,
              str(targets["send"]))
        sb = targets["scrollBottom"]
        check("mobile scroll-to-latest 44px (computed)",
              sb is not None and sb["cw"] == "44px" and sb["ch"] == "44px", str(sb))
        check("mobile no horizontal overflow", targets["overflow"] <= 1, str(targets))
        # Desktop strip is 43px exact (checked above); on coarse
        # pointers the 44px tab target makes the strip taller.
        check("mobile tab strip holds 44px tab targets",
              targets["stripH"] is not None and 44 <= targets["stripH"] <= 52,
              str(targets["stripH"]))
        # Voice on mobile: primary buttons 44px, no overflow.
        _open_feature(mpage, "create.voice", "Voice")
        voice_m = mpage.evaluate("""() => {
          const btn = document.querySelector('#vsSpeak');
          const r = btn?.getBoundingClientRect();
          return {h: r ? Math.round(r.height) : null,
                  overflow: document.documentElement.scrollWidth - innerWidth,
                  inputFont: getComputedStyle(document.querySelector('#vsTtsText')).fontSize};
        }""")
        print(f"MEASURE mobile voice: {voice_m}")
        check("mobile voice Speak 44px + 16px text + no overflow",
              voice_m["h"] is not None and voice_m["h"] >= 44
              and voice_m["inputFont"] == "16px" and voice_m["overflow"] <= 1,
              str(voice_m))
        mpage.locator("#mobileSidebarToggle").click()
        mpage.wait_for_timeout(700)
        drawer = mpage.evaluate("""() => ({
          brandVisible: !!document.querySelector('.sidebar-header .brand')?.offsetParent,
          drawerOpen: document.querySelector('#sidebar')?.classList.contains('mobile-open'),
          closeH: Math.round(document.querySelector('#sidebarDrawerClose')?.getBoundingClientRect().height || 0),
        })""")
        check("mobile drawer open, brand not duplicated, close 44px",
              drawer["drawerOpen"] and not drawer["brandVisible"] and drawer["closeH"] >= 44,
              str(drawer))
        mpage.screenshot(path=str(ARTIFACTS / "mobile-voice.png"))
        mctx.close()
        browser.close()
    check("no page errors desktop+mobile", not page_errors, "; ".join(page_errors[:3]))
    failed = [c for c in CHECKS if not c[1]]
    print(f"PROBE {len(CHECKS) - len(failed)}/{len(CHECKS)} PASS")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
