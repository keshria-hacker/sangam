"""Standalone browser probe for P43-UI36-CUSTOM.

Real Chromium, fresh scratch DB, mock provider, desktop + mobile.
Analytics/Setup presets/Workspace presets honesty, default range,
44px analytics controls. Screenshots internal only; text-only reporting.

Run: .venv-linux/bin/python -u tests/e2e/probe_p43_ui36_custom.py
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
ARTIFACTS = ROOT / "test-results" / "p43-ui36-probe"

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
    with tempfile.TemporaryDirectory(prefix="sangam-p43ui-") as temporary:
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
             {"username": "p43uiprobe", "password": "Probe-Test-Password-123"})
        page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(1200)
        check("welcome screen still first",
              page.evaluate("() => !!document.querySelector('#authOverlay:not(.hidden)')"))
        page.get_by_role("button", name="Begin").click()
        page.wait_for_timeout(800)
        page.locator("#authUsername").fill("p43uiprobe")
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
          window.__inject = {};
          const json = (obj, status = 200) => new Response(JSON.stringify(obj),
            {status, headers: {'Content-Type': 'application/json'}});
          window.fetch = async (...args) => {
            const url = String(args[0]);
            const method = (args[1] && args[1].method) || 'GET';
            const inj = window.__inject;
            if (url.includes('/analytics/stats')) {
              if (inj.failStats) return json({detail: 'Injected failure'}, 500);
              return json({enabled: true, days: 14, total_events: 3,
                per_day: [{day: '2026-12-16', count: 3}, {count: 1}],
                by_type: [{type: 'chat_message', count: 3}, {count: 1}],
                top_models: [{model: 'm1', count: 3}],
                summary: {messages: 3, input_tokens: 10, output_tokens: 20,
                  cost_usd: 0.01, token_samples: 3, cost_samples: 3,
                  first_text_samples: 3, duration_samples: 3,
                  average_first_text_ms: 100, average_duration_ms: 500},
                by_provider: [], by_provider_model: [], fallbacks: null,
                stream_health: null});
            }
            if (url.includes('/arena/leaderboard'))
              return json({leaderboard: [], total_votes: 0});
            if (url.endsWith('/presets') && method === 'GET')
              return json({applied_preset: null, presets: [{
                name: 'researcher', label: 'Researcher',
                description: 'For research.',
                change_list: [{kind: 'settings', key: 'density', value: 'compact'}]}]});
            if (url.includes('/presets/researcher/preview')) {
              if (inj.failPreview) return json({detail: 'Injected failure'}, 500);
              return json({changes: [{label: 'Density', previous: 'comfortable',
                next: 'compact', changed: true}]});
            }
            return orig(...args);
          };
        }""")

        # --- Analytics: shown stats survive a failed refresh ---
        page.evaluate("""async () => {
          const host = document.createElement('div');
          host.id = 'probeAnalytics';
          document.body.appendChild(host);
          const m = await import('/js/features/analytics/analytics.js');
          await m.renderAnalyticsTab(host);
        }""")
        page.wait_for_timeout(800)
        shown = page.evaluate(
            "() => document.querySelector('#probeAnalytics #analyticsContent')?.textContent || ''")
        check("analytics stats render (malformed rows tolerated)",
              "Chat usage" in shown and "events in" in shown, shown[:120])
        page.evaluate("() => { window.__inject.failStats = true; }")
        page.locator("#probeAnalytics [data-analytics-refresh]").click()
        page.wait_for_timeout(800)
        after = page.evaluate("""() => ({
          content: document.querySelector('#probeAnalytics #analyticsContent')?.textContent || '',
          status: document.querySelector('#probeAnalytics [data-analytics-status]')?.textContent || '',
          retry: !!document.querySelector('#probeAnalytics [data-analytics-retry]'),
        })""")
        check("failed refresh keeps shown stats, labelled, retry in place",
              "Chat usage" in after["content"] and "may be out of date" in after["status"]
              and after["retry"], str(after)[:200])
        page.evaluate("() => { window.__inject.failStats = false; }")
        page.locator("#probeAnalytics [data-analytics-retry]").click()
        page.wait_for_timeout(800)
        status = page.evaluate(
            "() => document.querySelector('#probeAnalytics [data-analytics-status]')?.textContent || ''")
        check("analytics retry recovers", status.strip() == "", repr(status))

        # --- Customization: default range 30 opens on 30 ---
        page.evaluate("""async () => {
          const store = await import('/js/shared/settings_store.js');
          store.setSetting('analyticsDefaultRange', '30');
          const host = document.createElement('div');
          host.id = 'probeAnalytics30';
          document.body.appendChild(host);
          const m = await import('/js/features/analytics/analytics.js');
          await m.renderAnalyticsTab(host);
        }""")
        page.wait_for_timeout(800)
        rng = page.evaluate(
            "() => document.querySelector('#probeAnalytics30 #analyticsDays')?.value")
        check("analytics opens on chosen default range", rng == "30", str(rng))

        # --- Setup presets: preview failure keeps earlier preview ---
        page.evaluate("""async () => {
          const host = document.createElement('div');
          host.id = 'probeSetup';
          document.body.appendChild(host);
          const m = await import('/js/features/setup-presets/setup_presets.js');
          await m.renderSetupPresets(host);
        }""")
        page.wait_for_timeout(800)
        page.locator("#probeSetup [data-preview]").click()
        page.wait_for_timeout(800)
        prev = page.evaluate(
            "() => document.querySelector('#probeSetup [data-preview-region]')?.textContent || ''")
        check("setup preset preview renders", "1 change would apply" in prev, prev[:120])
        page.evaluate("() => { window.__inject.failPreview = true; }")
        page.locator("#probeSetup [data-preview]").click()
        page.wait_for_timeout(800)
        prev2 = page.evaluate("""() => ({
          text: document.querySelector('#probeSetup [data-preview-region]')?.textContent || '',
          retry: !!document.querySelector('#probeSetup [data-preview-retry]'),
          apply: !!document.querySelector('#probeSetup [data-apply]'),
        })""")
        check("failed re-preview keeps earlier preview labelled + retry",
              "1 change would apply" in prev2["text"] and "may be out of date" in prev2["text"]
              and prev2["retry"] and prev2["apply"], str(prev2)[:200])
        page.evaluate("() => { window.__inject.failPreview = false; }")
        page.locator("#probeSetup [data-preview-retry]").click()
        page.wait_for_timeout(800)
        prev3 = page.evaluate(
            "() => document.querySelector('#probeSetup [data-preview-region]')?.textContent || ''")
        check("preview retry recovers", "may be out of date" not in prev3
              and "1 change would apply" in prev3, prev3[:120])

        # --- Workspace presets render + apply ---
        page.evaluate("""async () => {
          const host = document.createElement('div');
          host.id = 'probeWorkspace';
          document.body.appendChild(host);
          const m = await import('/js/features/settings/sections.js');
          await m.renderPresetsSection(host);
        }""")
        page.wait_for_timeout(800)
        page.locator("#probeWorkspace [data-preset='minimal']").click()
        page.wait_for_timeout(800)
        ws = page.evaluate(
            "() => document.querySelector('#probeWorkspace [data-preset-status]')?.textContent || ''")
        check("workspace preset applies with plain status",
              "Minimal preset applied" in ws, ws)

        # --- Mobile 390 touch: analytics + preset targets ---
        mctx = browser.new_context(
            viewport={"width": 390, "height": 844}, has_touch=True,
            is_mobile=True, device_scale_factor=2, service_workers="block")
        mpage = mctx.new_page()
        mpage.on("pageerror", lambda exc: page_errors.append(str(exc)))
        mpage.route("**/*", lambda route: (
            route.continue_()
            if route.request.url.startswith((frontend_url + "/", backend_url + "/"))
            else route.abort()))
        mctx.add_init_script(
            "if (window === window.top) localStorage.setItem("
            f"'sangam-api-base', {json.dumps(backend_url + '/api')});")
        mpage.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
        mpage.wait_for_timeout(1000)
        mpage.get_by_role("button", name="Begin").click()
        mpage.wait_for_timeout(600)
        mpage.locator("#authUsername").fill("p43uiprobe")
        mpage.locator("#authPassword").fill("Probe-Test-Password-123")
        mpage.locator("#authSubmit").click()
        expect(mpage.locator("#authOverlay")).to_have_class(
            re.compile("hidden"), timeout=30000)
        mpage.wait_for_timeout(1500)
        mob = mpage.evaluate("""async () => {
          const host = document.createElement('div');
          document.body.appendChild(host);
          const m = await import('/js/features/analytics/analytics.js');
          await m.renderAnalyticsTab(host);
          const h = (el) => el ? Math.round(el.getBoundingClientRect().height) : null;
          const out = {
            selectH: h(host.querySelector('#analyticsDays')),
            refreshH: h(host.querySelector('[data-analytics-refresh]')),
            overflow: document.documentElement.scrollWidth - innerWidth,
            coarse: matchMedia('(pointer: coarse)').matches,
          };
          host.remove();
          return out;
        }""")
        print(f"MEASURE mobile 390: {mob}")
        check("mobile analytics controls 44px + no overflow",
              mob["coarse"] and mob["selectH"] >= 44 and mob["refreshH"] >= 44
              and mob["overflow"] <= 1, str(mob))
        mctx.close()
        browser.close()
    check("no page errors desktop+mobile", not page_errors, "; ".join(page_errors[:3]))
    failed = [c for c in CHECKS if not c[1]]
    print(f"PROBE {len(CHECKS) - len(failed)}/{len(CHECKS)} PASS")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
