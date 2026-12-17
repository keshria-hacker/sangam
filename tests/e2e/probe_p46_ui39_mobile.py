"""Standalone browser probe for P46-UI39.

Real Chromium, fresh scratch DB, mock provider, desktop + mobile.
Design/Poster/Data unseen-state honesty, design preview
width, 44px targets at 360/390/430. Screenshots internal only; text-only reporting.

Run: .venv-linux/bin/python -u tests/e2e/probe_p46_ui39_mobile.py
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
ARTIFACTS = ROOT / "test-results" / "p46-ui39-probe"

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
    with tempfile.TemporaryDirectory(prefix="sangam-p46ui-") as temporary:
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



INJECT = """() => {
  const orig = window.fetch;
  window.__inject = {};
  const json = (obj, status = 200) => new Response(JSON.stringify(obj),
    {status, headers: {'Content-Type': 'application/json'}});
  window.fetch = async (...args) => {
    const url = String(args[0]);
    const method = (args[1] && args[1].method) || 'GET';
    const inj = window.__inject;
    if (url.includes('/design-systems/import-markdown')) {
      if (inj.failGuide) return json({detail: 'Injected failure'}, 500);
      return json({findings: [{severity: 'error', message: 'Accent too pale', fix: 7}, null, 'junk'],
        stats: {token_count: 'many', color_count: null, section_count: 2},
        contract: {id: 'ds1', name: 42}});
    }
    if (url.includes('/designs/') && url.includes('index.html')) {
      if (inj.failPreview) return json({detail: 'Injected failure'}, 500);
      return new Response('<h1>Probe design</h1>', {status: 200,
        headers: {'Content-Type': 'text/html'}});
    }
    if (url.includes('/artifacts') && method === 'GET') {
      if (inj.failSaved) return json({detail: 'Injected failure'}, 500);
      return json({artifacts: [{id: 'po1', title: 'Probe poster'}, null, {title: 'no id'}]});
    }
    if (url.includes('/artifacts') && method === 'POST')
      return json({});
    if (url.includes('/files')) {
      if (inj.failFiles) return json({detail: 'Injected failure'}, 500);
      return json({files: [{id: 'f1', filename: 'pic.png', extension: 'png'}, null]});
    }
    if (url.includes('/data-analysis/datasets')) {
      if (inj.badDataset) return json({id: 'd9', preview: {columns: 'nope'}});
      return json({id: 'd1', name: 'Probe data', preview: {
        row_count: 'many', estimated_cells: null, warnings: 'nope',
        columns: [{name: 'city', kind: 'text'}, {name: 'pop', kind: 'numeric'}, null],
        sample_rows: [{city: 'A', pop: 3}, null]}});
    }
    if (url.includes('/data-analysis/runs') && method === 'POST')
      return json(inj.badRun ? {} : {id: 'r1'});
    if (url.includes('/data-analysis/runs/')) {
      return json({id: 'r1', status: 'done', steps: {
        cleaning: {status: 'done', result: {before_rows: 'x', after_rows: 2,
          op_reports: [{op: 'trim'}, null]}},
        statistics: {status: 'done', result: {stats: {
          columns: {pop: {count: 2, mean: 'big', median: 2, stdev: 1, min: 1, max: 3},
                    bad: null},
          correlations: 'nope'}}}},
        result: {report: '', method: 'nope', assumptions: [null]}});
    }
    return orig(...args);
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
             {"username": "p46uiprobe", "password": "Probe-Test-Password-123"})
        page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(1200)
        check("welcome screen still first",
              page.evaluate("() => !!document.querySelector('#authOverlay:not(.hidden)')"))
        page.get_by_role("button", name="Begin").click()
        page.wait_for_timeout(800)
        page.locator("#authUsername").fill("p46uiprobe")
        page.locator("#authPassword").fill("Probe-Test-Password-123")
        page.locator("#authSubmit").click()
        expect(page.locator("#authOverlay")).to_have_class(
            re.compile("hidden"), timeout=30000)
        page.wait_for_timeout(1500)
        laws = page.evaluate("""() => ({
          stripH: document.querySelector('#tabStrip').getBoundingClientRect().height,
          stripBg: getComputedStyle(document.querySelector('#tabStrip')).backgroundColor,
          composerH: document.querySelector('#composer')?.getBoundingClientRect().height,
          logo: !!document.querySelector('.brand img, .brand svg, .brand-logo'),
        })""")
        check("tab strip 43px + see-through default",
              abs(laws["stripH"] - 43) <= 1 and laws["stripBg"] in ("rgba(0, 0, 0, 0)", "transparent"),
              str(laws))
        check("compact composer default <150px (88px class)",
              laws["composerH"] is not None and laws["composerH"] < 150, str(laws["composerH"]))
        page.evaluate(INJECT)

        # --- Design: preview-width setting, guide malformed + stale ---
        page.evaluate("""async () => {
          const store = await import('/js/shared/settings_store.js');
          store.setSetting('designPreviewWidth', '390');
          const host = document.createElement('div');
          host.id = 'probeDesign'; host.style.width = '100%';
          document.body.appendChild(host);
          const m = await import('/js/features/design/design-studio.js');
          m.renderDesignTab(host);
        }""")
        page.wait_for_timeout(800)
        width = page.evaluate(
            "() => document.querySelector('#probeDesign .ds-preview-width select').value")
        check("design preview opens at chosen width", width == "390", width)
        page.locator("#probeDesign #dsGuide summary").click()
        page.locator("#probeDesign #dsGuideText").fill("# Guide\n- accent: #fff")
        page.locator("#probeDesign #dsGuideCheck").click()
        page.wait_for_timeout(900)
        guide = page.evaluate("""() => ({
          findings: document.querySelector('#probeDesign #dsGuideFindings').textContent,
          status: document.querySelector('#probeDesign #dsGuideStatus').textContent,
        })""")
        check("guide malformed findings/stats render plainly",
              "Accent too pale" in guide["findings"] and "0 tokens" in guide["status"]
              and "many" not in guide["status"] and "undefined" not in guide["status"],
              str(guide)[:220])
        page.evaluate("() => { window.__inject.failGuide = true; }")
        page.locator("#probeDesign #dsGuideCheck").click()
        page.wait_for_timeout(900)
        guide2 = page.evaluate("""() => ({
          findings: document.querySelector('#probeDesign #dsGuideFindings').textContent,
          status: document.querySelector('#probeDesign #dsGuideStatus').textContent,
        })""")
        check("failed guide check keeps findings labelled, not fake-clean",
              "Accent too pale" in guide2["findings"]
              and "may be out of date" in guide2["status"], str(guide2)[:220])
        page.evaluate("() => { window.__inject.failGuide = false; }")

        # --- Design preview refresh failure keeps shown preview ---
        page.evaluate("""() => {
          const b = document.querySelector('#probeDesign #dsRefresh');
          b.disabled = false; b.click();
        }""")
        page.wait_for_timeout(1000)
        page.evaluate("() => { window.__inject.failPreview = true; }")
        page.locator("#probeDesign #dsRefresh").click()
        page.wait_for_timeout(1000)
        prev = page.evaluate("""() => ({
          status: document.querySelector('#probeDesign #dsPreviewStatus').textContent,
          openDisabled: document.querySelector('#probeDesign #dsOpen').disabled,
          dlDisabled: document.querySelector('#probeDesign #dsDownload').disabled,
        })""")
        check("failed preview refresh keeps shown preview labelled + openable",
              "may be out of date" in prev["status"] and not prev["openDisabled"]
              and not prev["dlDisabled"], str(prev)[:220])
        page.evaluate("() => { window.__inject.failPreview = false; }")

        # --- Poster: saved list malformed, stale-keep, fake-save ---
        page.evaluate("""async () => {
          const host = document.createElement('div');
          host.id = 'probePoster'; host.style.width = '100%';
          document.body.appendChild(host);
          const m = await import('/js/features/design/poster-canvas.js');
          await m.renderPosterSection(host);
        }""")
        page.wait_for_timeout(1200)
        poster = page.evaluate("""() => ({
          options: [...document.querySelectorAll('#probePoster [data-poster-open-list] option')]
            .map((o) => o.textContent),
          files: document.querySelector('#probePoster [data-poster-files]').textContent,
        })""")
        check("poster saved/picture lists render malformed rows plainly",
              "Probe poster" in poster["options"] and "pic.png" in poster["files"]
              and "undefined" not in str(poster), str(poster)[:220])
        page.evaluate("() => { window.__inject.failSaved = true; }")
        page.evaluate(
            "() => document.querySelector('#probePoster [data-poster-open-retry]').click()")
        page.wait_for_timeout(900)
        poster2 = page.evaluate("""() => ({
          options: [...document.querySelectorAll('#probePoster [data-poster-open-list] option')]
            .map((o) => o.textContent),
          note: document.querySelector('#probePoster [data-poster-open-note]').textContent,
          stale: !!document.querySelector('#probePoster [data-poster-saved-stale]'),
        })""")
        check("failed saved-poster refresh keeps shown posters labelled",
              "Probe poster" in poster2["options"] and poster2["stale"]
              and "may be out of date" in poster2["note"], str(poster2)[:220])
        page.evaluate("() => { window.__inject.failSaved = false; }")
        page.locator("#probePoster [data-poster-save]").click()
        page.wait_for_timeout(1000)
        save = page.evaluate("""() => ({
          body: document.body.textContent,
          state: document.querySelector('#probePoster [data-poster-save-state]').textContent,
        })""")
        check("poster save with empty answer is not fake-success",
              "did not return a poster id" in save["body"]
              and "Saved ·" not in save["state"], save["state"])

        # --- Data: malformed load, run, stale ops, empty insert ---
        page.evaluate("""async () => {
          const host = document.createElement('div');
          host.id = 'probeData'; host.style.width = '100%';
          document.body.appendChild(host);
          const m = await import('/js/features/create/data_analysis.js');
          await m.renderDataSection(host);
        }""")
        page.wait_for_timeout(600)
        page.locator("#probeData #daCsv").fill("city,pop\nA,3")
        page.locator("#probeData #daLoad").click()
        page.wait_for_timeout(900)
        data = page.evaluate("""() => ({
          preview: document.querySelector('#probeData #daPreview').textContent,
          status: document.querySelector('#probeData #daStatus').textContent,
          opsHidden: document.querySelector('#probeData #daOps').hidden,
        })""")
        check("data malformed preview renders plainly, honest counts",
              "city" in data["preview"] and "0 rows" in data["preview"]
              and "many" not in data["preview"] and "undefined" not in data["preview"]
              and not data["opsHidden"], str(data)[:240])
        page.locator("#probeData #daFillColumn").select_option("pop")
        page.locator("#probeData #daLoad").click()
        page.wait_for_timeout(900)
        kept = page.evaluate(
            "() => document.querySelector('#probeData #daFillColumn').value")
        check("reloading dataset keeps column pick that still exists",
              kept == "pop", kept)
        page.locator("#probeData #daRun").click()
        page.wait_for_timeout(2200)
        run = page.evaluate("""() => ({
          artifact: document.querySelector('#probeData #daArtifact').textContent,
          status: document.querySelector('#probeData #daStatus').textContent,
        })""")
        check("data malformed stats/cleaning render plainly",
              "Statistics" in run["artifact"] and "No numeric values" in run["artifact"]
              and "undefined" not in run["artifact"] and "NaN" not in run["artifact"],
              str(run)[:260])
        page.locator("#probeData #daInsertDoc").click()
        page.wait_for_timeout(600)
        insert = page.evaluate(
            "() => document.querySelector('#probeData #daInsertStatus').textContent")
        check("insert with no report creates nothing and says so",
              "no report to insert" in insert, insert)
        page.locator("#probeData #daOpTrim").check()
        page.wait_for_timeout(400)
        stale = page.evaluate(
            "() => document.querySelector('#probeData #daStatus').textContent")
        check("editing operations labels shown results as earlier-operations",
              "results below are for the earlier operations" in stale, stale[:160])
        page.evaluate("() => { window.__inject.badDataset = true; }")
        page.locator("#probeData #daLoad").click()
        page.wait_for_timeout(900)
        bad = page.evaluate("""() => ({
          status: document.querySelector('#probeData #daStatus').textContent,
          preview: document.querySelector('#probeData #daPreview').textContent,
        })""")
        check("malformed dataset answer does not half-load over shown preview",
              "incomplete" in bad["status"] and "city" in bad["preview"],
              str(bad)[:220])

        # --- Mobile 360/390/430 touch: 44px targets, 16px floors ---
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
        mpage.locator("#authUsername").fill("p46uiprobe")
        mpage.locator("#authPassword").fill("Probe-Test-Password-123")
        mpage.locator("#authSubmit").click()
        expect(mpage.locator("#authOverlay")).to_have_class(
            re.compile("hidden"), timeout=30000)
        mpage.wait_for_timeout(1500)
        mpage.evaluate(INJECT)
        mpage.evaluate("""async () => {
          const d = document.createElement('div'); d.id = 'mDesign';
          document.body.appendChild(d);
          (await import('/js/features/design/design-studio.js')).renderDesignTab(d);
          const p = document.createElement('div'); p.id = 'mPoster';
          document.body.appendChild(p);
          await (await import('/js/features/design/poster-canvas.js')).renderPosterSection(p);
          const da = document.createElement('div'); da.id = 'mData';
          document.body.appendChild(da);
          await (await import('/js/features/create/data_analysis.js')).renderDataSection(da);
          da.querySelector('#daOps').hidden = false;
        }""")
        mpage.wait_for_timeout(1500)
        for width in (360, 390, 430):
            mpage.set_viewport_size({"width": width, "height": 844})
            mpage.wait_for_timeout(400)
            mob = mpage.evaluate("""() => {
              const h = (sel) => { const el = document.querySelector(sel);
                return el ? Math.round(el.getBoundingClientRect().height) : null; };
              const fs = (sel) => { const el = document.querySelector(sel);
                return el ? parseFloat(getComputedStyle(el).fontSize) : null; };
              return {
                briefH: h('#mDesign #dsBrief'), briefFs: fs('#mDesign #dsBrief'),
                guideSummaryH: h('#mDesign summary'),
                posterTitleH: h('#mPoster [data-poster-title]'),
                posterTitleFs: fs('#mPoster [data-poster-title]'),
                posterSaveH: h('#mPoster [data-poster-save]'),
                posterSummaryH: h('#mPoster summary'),
                dataNameH: h('#mData #daName'), dataCsvFs: fs('#mData #daCsv'),
                dataCheckLabelH: h('#mData label:has(> #daOpTrim)'),
                overflow: document.documentElement.scrollWidth - innerWidth,
                coarse: matchMedia('(pointer: coarse)').matches,
              };
            }""")
            print(f"MEASURE mobile {width}: {mob}")
            check(f"mobile {width} design/poster/data targets 44px + 16px floor",
                  mob["coarse"] and mob["briefH"] >= 44 and mob["briefFs"] >= 16
                  and mob["guideSummaryH"] >= 44 and mob["posterTitleH"] >= 44
                  and mob["posterTitleFs"] >= 16 and mob["posterSaveH"] >= 44
                  and mob["posterSummaryH"] >= 44 and mob["dataNameH"] >= 44
                  and mob["dataCsvFs"] >= 16 and mob["dataCheckLabelH"] >= 44
                  and mob["overflow"] <= 1, str(mob))
        mctx.close()
        browser.close()
    check("no page errors desktop+mobile", not page_errors, "; ".join(page_errors[:3]))
    failed = [c for c in CHECKS if not c[1]]
    print(f"PROBE {len(CHECKS) - len(failed)}/{len(CHECKS)} PASS")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
