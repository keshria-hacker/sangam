"""Standalone browser probe for P41-UI34-CUSTOM-MOBILE.

Real Chromium, fresh scratch DB, mock provider, desktop + mobile.
Studio/Polish/Notifications honesty, message spacing, 44px summary
targets. Screenshots internal only; text-only reporting.

Run: .venv-linux/bin/python -u tests/e2e/probe_p41_ui34_custom_mobile.py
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
ARTIFACTS = ROOT / "test-results" / "p41-ui34-probe"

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
    with tempfile.TemporaryDirectory(prefix="sangam-p41ui-") as temporary:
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
             {"username": "p41uiprobe", "password": "Probe-Test-Password-123"})
        page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(1200)
        check("welcome screen still first",
              page.evaluate("() => !!document.querySelector('#authOverlay:not(.hidden)')"))
        page.get_by_role("button", name="Begin").click()
        page.wait_for_timeout(800)
        page.locator("#authUsername").fill("p41uiprobe")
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
            if (r = fail(inj.failJobs && method === 'GET' && url.endsWith('/media-jobs'))) return r;
            if (r = fail(inj.failProfiles && url.includes('/podcasts/profiles'))) return r;
            if (r = fail(inj.failNotifs && method === 'GET' && url.endsWith('/notifications'))) return r;
            if (r = fail(inj.failSearch && url.includes('/search?'))) return r;
            if (inj.delayPatch && method === 'PATCH' && url.includes('/podcasts/'))
              await new Promise((res) => setTimeout(res, 1500));
            return orig(...args);
          };
        }""")

        # --- Studio: create a pipeline job, then failed refresh keeps it ---
        _open_feature(page, "create.studio", "Multi-step media")
        page.wait_for_selector("#studioText", timeout=10000)
        page.locator("#studioText").fill("hello pipeline from probe")
        page.locator("#studioCreate").click()
        page.wait_for_timeout(3000)
        cards = page.locator("#studioJobs .sg-card").count()
        check("studio pipeline job created and listed", cards >= 1, str(cards))
        # Force a refresh through the retry path: fail, trigger loadJobs
        # by creating another job is spendy; instead dispatch via retry
        # after a failed load triggered from the module is not exposed,
        # so reload the section with failures on and check honest error,
        # then turn failures off and use Try again.
        page.evaluate("() => { window.__inject.failJobs = true; }")
        page.evaluate("""async () => {
          const host = document.createElement('div');
          host.id = 'probeStudio2';
          document.body.appendChild(host);
          const m = await import('/js/features/media/studio.js');
          await m.renderStudioSection(host);
        }""")
        page.wait_for_timeout(1500)
        note = page.evaluate(
            "() => document.querySelector('#probeStudio2 [data-studio-jobs-note]')?.textContent || ''")
        check("studio failed first load named with retry, not fake-empty",
              "Could not load pipeline jobs" in note and "Try again" in note, repr(note))
        page.evaluate("() => { window.__inject.failJobs = false; }")
        page.locator("#probeStudio2 [data-studio-jobs-retry]").click()
        page.wait_for_timeout(2000)
        cards2 = page.locator("#probeStudio2 #studioJobs .sg-card").count()
        check("studio retry loads the jobs", cards2 >= 1, str(cards2))
        # Failed refresh now keeps shown cards labelled.
        page.evaluate("() => { window.__inject.failJobs = true; }")
        page.evaluate("""async () => {
          // approve/retry absent; re-render is a fresh load, so instead
          // click create with empty text? Use the watcher's loadJobs by
          // creating a second job in the probe host.
          const host = document.querySelector('#probeStudio2');
          host.querySelector('#studioText').value = 'second pipeline job';
          host.querySelector('#studioCreate').click();
        }""")
        page.wait_for_timeout(3000)
        page.evaluate("() => { window.__inject.failJobs = false; }")
        kept = page.evaluate("""() => ({
          cards: document.querySelectorAll('#probeStudio2 #studioJobs .sg-card').length,
          note: document.querySelector('#probeStudio2 [data-studio-jobs-note]')?.textContent || '',
        })""")
        check("studio failed refresh keeps shown jobs labelled",
              kept["cards"] >= 1 and "may be out of date" in kept["note"], str(kept))

        # --- Studio stale subtitles: build, edit, downloads held ---
        page.evaluate("""() => {
          const host = document.querySelector('#probeStudio2');
          host.querySelector('#studioDub').closest('details').open = true;
          host.querySelector('#studioDub').value = JSON.stringify(
            {segments: [{start: 0, end: 2.5, text: 'Hello'}], script: 'Hello'});
        }""")
        page.locator("#probeStudio2 #studioDubBtn").click()
        page.wait_for_timeout(2000)
        dl = page.evaluate(
            "() => document.querySelector('#probeStudio2 [data-subtitle-download=\"srt\"]').disabled")
        check("subtitle download enabled after build", dl is False, str(dl))
        page.evaluate("""() => {
          const box = document.querySelector('#probeStudio2 #studioDub');
          box.value = box.value + ' ';
          box.dispatchEvent(new Event('input', {bubbles: true}));
        }""")
        page.wait_for_timeout(300)
        stale = page.evaluate("""() => ({
          dl: document.querySelector('#probeStudio2 [data-subtitle-download="srt"]').disabled,
          out: document.querySelector('#probeStudio2 #studioDubOut').textContent,
        })""")
        check("editing holds stale subtitle downloads + labels output",
              stale["dl"] is True and "earlier words" in stale["out"], str(stale)[:160])

        # --- Podcast: profiles failure does not hide episodes; typed-while-saving kept ---
        page.evaluate("() => { window.__inject.failProfiles = true; }")
        page.evaluate("""async () => {
          const host = document.createElement('div');
          host.id = 'probePodcast';
          document.body.appendChild(host);
          const m = await import('/js/features/polish/polish.js');
          await m.renderPodcastSection(host);
        }""")
        page.wait_for_timeout(2000)
        pod = page.evaluate("""() => ({
          tts: document.querySelector('#probePodcast [data-pod-tts]').textContent,
          status: document.querySelector('#probePodcast [data-pod-status]').textContent,
        })""")
        check("podcast voice-lane failure named, section still loads",
              "Could not check the voice lane" in pod["tts"], str(pod))
        page.evaluate("() => { window.__inject.failProfiles = false; }")
        page.locator("#probePodcast [data-pod-speakers]").fill("Host | host |  | curious")
        page.locator("#probePodcast [data-pod-create]").click()
        page.wait_for_timeout(2000)
        page.locator("#probePodcast [data-pod-script]").fill("Host: first line")
        page.evaluate("() => { window.__inject.delayPatch = true; }")
        page.locator("#probePodcast [data-pod-save-script]").click()
        page.wait_for_timeout(400)
        page.locator("#probePodcast [data-pod-script]").fill("Host: first line\nHost: typed while saving")
        page.wait_for_timeout(2500)
        page.evaluate("() => { window.__inject.delayPatch = false; }")
        pod2 = page.evaluate("""() => ({
          script: document.querySelector('#probePodcast [data-pod-script]').value,
          status: document.querySelector('#probePodcast [data-pod-status]').textContent,
        })""")
        check("podcast typed-while-saving words kept + named unsaved",
              "typed while saving" in pod2["script"] and "newer edits are kept" in pod2["status"],
              str(pod2))

        # --- Notifications: failed refresh keeps shown list ---
        page.evaluate("""async () => {
          const m = await import('/js/features/notifications/notifications.js');
          m.openNotificationsPanel();
        }""")
        page.wait_for_timeout(2000)
        before = page.evaluate(
            "() => document.querySelectorAll('#notificationsPanel [data-notifications-list] li').length")
        page.evaluate("() => { window.__inject.failNotifs = true; }")
        page.evaluate("""async () => {
          const m = await import('/js/features/notifications/notifications.js');
          m.openNotificationsPanel();
        }""")
        page.wait_for_timeout(1500)
        page.evaluate("() => { window.__inject.failNotifs = false; }")
        notif = page.evaluate("""() => ({
          items: document.querySelectorAll('#notificationsPanel [data-notifications-list] li').length,
          status: document.querySelector('#notificationsPanel [data-notifications-status]')?.textContent || '',
        })""")
        check("notifications failed refresh keeps/labels or honest error",
              (before == 0 and "Could not load notifications" in notif["status"])
              or (notif["items"] == before and "may be out of date" in notif["status"]),
              f"before={before} {notif}")

        # --- Message spacing setting ---
        page.keyboard.press("Control+,")
        page.wait_for_timeout(2000)
        if page.locator("#spSearchInput").count():
            page.locator("#spSearchInput").fill("Space between messages")
            page.wait_for_timeout(800)
            row = page.locator('.sp-setting-row[data-key="messageSpacing"] select')
            if row.count():
                row.select_option("roomy")
                page.wait_for_timeout(600)
                gap = page.evaluate("""() => {
                  const host = document.createElement('div');
                  host.className = 'messages';
                  host.innerHTML = '<div>a</div><div>b</div>';
                  document.body.appendChild(host);
                  const g = getComputedStyle(host).gap;
                  host.remove();
                  return g;
                }""")
                check("message spacing roomy applies (32px gap)", gap == "32px", gap)
                page.locator('.sp-setting-row[data-key="messageSpacing"] .sp-reset-btn').click()
                page.wait_for_timeout(600)
                gap2 = page.evaluate("""() => {
                  const host = document.createElement('div');
                  host.className = 'messages';
                  host.innerHTML = '<div>a</div><div>b</div>';
                  document.body.appendChild(host);
                  const g = getComputedStyle(host).gap;
                  host.remove();
                  return g;
                }""")
                check("message spacing reset exact (24px gap)", gap2 == "24px", gap2)
            else:
                check("message spacing row present", False, "row missing")
        else:
            check("settings search reachable", False, "no #spSearchInput")
        page.evaluate("() => { document.querySelector('#probeStudio2')?.remove(); document.querySelector('#probePodcast')?.remove(); }")
        page.wait_for_timeout(300)
        check("no desktop horizontal overflow",
              page.evaluate("() => document.documentElement.scrollWidth <= innerWidth + 1"))
        context.close()

        # --- Mobile 390 touch ---
        mctx = browser.new_context(
            viewport={"width": 390, "height": 844}, has_touch=True,
            is_mobile=True, device_scale_factor=2, service_workers="block")
        mpage = mctx.new_page()
        mpage.on("pageerror", lambda exc: page_errors.append(str(exc)))
        wire = {"requests": 0, "bytes": 0}
        def _on_resp(resp):
            wire["requests"] += 1
            with suppress(ValueError):
                wire["bytes"] += int(resp.headers.get("content-length") or 0)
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
        mpage.locator("#authUsername").fill("p41uiprobe")
        mpage.locator("#authPassword").fill("Probe-Test-Password-123")
        mpage.locator("#authSubmit").click()
        expect(mpage.locator("#authOverlay")).to_have_class(
            re.compile("hidden"), timeout=30000)
        mpage.wait_for_timeout(2000)
        _open_feature(mpage, "create.studio", "Multi-step media")
        mpage.wait_for_selector("#studioText", timeout=10000)
        mob = mpage.evaluate("""() => {
          const sum = document.querySelector('#studioDiagramTitle');
          const r = sum?.getBoundingClientRect();
          const btn = document.querySelector('#studioCreate')?.getBoundingClientRect();
          return {
            summaryH: r ? Math.round(r.height) : null,
            createH: btn ? Math.round(btn.height) : null,
            overflow: document.documentElement.scrollWidth - innerWidth,
            coarse: matchMedia('(pointer: coarse)').matches,
            inputFont: getComputedStyle(document.querySelector('#studioText')).fontSize,
          };
        }""")
        print(f"MEASURE mobile studio: {mob}")
        check("mobile summary target 44px + create 44px + 16px text + no overflow",
              mob["summaryH"] is not None and mob["summaryH"] >= 44
              and mob["createH"] >= 44 and mob["inputFont"] == "16px"
              and mob["overflow"] <= 1, str(mob))
        mpage.screenshot(path=str(ARTIFACTS / "mobile-studio.png"))
        mctx.close()
        browser.close()
    check("no page errors desktop+mobile", not page_errors, "; ".join(page_errors[:3]))
    failed = [c for c in CHECKS if not c[1]]
    print(f"PROBE {len(CHECKS) - len(failed)}/{len(CHECKS)} PASS")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
