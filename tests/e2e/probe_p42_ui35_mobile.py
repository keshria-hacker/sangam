"""Standalone browser probe for P42-UI35-MOBILE.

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
ARTIFACTS = ROOT / "test-results" / "p42-ui35-probe"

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
             {"username": "p42uiprobe", "password": "Probe-Test-Password-123"})
        page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(1200)
        check("welcome screen still first",
              page.evaluate("() => !!document.querySelector('#authOverlay:not(.hidden)')"))
        page.get_by_role("button", name="Begin").click()
        page.wait_for_timeout(800)
        page.locator("#authUsername").fill("p42uiprobe")
        page.locator("#authPassword").fill("Probe-Test-Password-123")
        page.locator("#authSubmit").click()
        expect(page.locator("#authOverlay")).to_have_class(
            re.compile("hidden"), timeout=30000)
        page.wait_for_timeout(1500)
        laws = page.evaluate("""() => ({
          stripH: document.querySelector('#tabStrip').getBoundingClientRect().height,
          stripBg: getComputedStyle(document.querySelector('#tabStrip')).backgroundColor,
          composerH: document.querySelector('#composer')?.getBoundingClientRect().height,
          sidebar: [...document.querySelectorAll('.sidebar button')].map(b => b.textContent.trim()).filter(Boolean).slice(0, 6),
        })""")
        check("tab strip 43px + see-through default",
              abs(laws["stripH"] - 43) <= 1 and laws["stripBg"] in ("rgba(0, 0, 0, 0)", "transparent"),
              str(laws))
        check("compact composer default <150px",
              laws["composerH"] is not None and laws["composerH"] < 150, str(laws["composerH"]))

        page.evaluate("""() => {
          const orig = window.fetch;
          window.__inject = {counts: {}, puts: []};
          const json = (obj, status = 200) => new Response(JSON.stringify(obj),
            {status, headers: {'Content-Type': 'application/json'}});
          window.fetch = async (...args) => {
            const url = String(args[0]);
            const method = (args[1] && args[1].method) || 'GET';
            const inj = window.__inject;
            const key = method + ' ' + url.split('?')[0].split('/api/')[1];
            inj.counts[key] = (inj.counts[key] || 0) + 1;
            if (inj.failProgress && url.includes('/learn/progress') && method === 'GET')
              return json({detail: 'Injected failure'}, 500);
            if (inj.failScopes && url.includes('/learn/scopes'))
              return json({detail: 'Injected failure'}, 500);
            if (url.endsWith('/learn/lesson'))
              return json({topic: 'Fractions', lesson: 'A fraction is part of a whole. What is half of 8?'});
            if (url.endsWith('/learn/pbl'))
              return json({id: 'p1', topic: 'Fractions', goal: 'Build it', deliverables: ['Notes'],
                milestones: [
                  {id: 'm1', title: 'First', check: 'Done?', status: 'todo', submission: ''},
                  {id: 'm2', title: 'Second', check: 'Done?', status: 'todo', submission: ''}]});
            if (url.includes('/learn/pbl/p1/milestones/m1/submit'))
              return json({id: 'p1', topic: 'Fractions', goal: 'Build it', deliverables: ['Notes'],
                milestones: [
                  {id: 'm1', title: 'First', check: 'Done?', status: 'submitted', submission: 'did first'},
                  {id: 'm2', title: 'Second', check: 'Done?', status: 'todo', submission: ''}]});
            if (inj.failUsage && url.includes('/budgets/usage'))
              return json({detail: 'Injected failure'}, 500);
            if (inj.failBudgetsGet && method === 'GET' && url.endsWith('/budgets'))
              return json({detail: 'Injected failure'}, 500);
            if (method === 'PUT' && url.endsWith('/budgets')) {
              inj.puts.push(JSON.parse(args[1].body));
              if (inj.delayPut) await new Promise((res) => setTimeout(res, 1500));
            }
            if (inj.delayRerun && url.includes('/rerun')) {
              await new Promise((res) => setTimeout(res, 1500));
              return json({images: [{id: 'abcdef012345', url: '', filename: 'x.png',
                recipe: {prompt: 'a cat', model: 'm', engine: 'e', seed: 1, parameters: {}}}]});
            }
            return orig(...args);
          };
        }""")

        # --- Learn: progress failure named + retry; PBL words kept ---
        page.evaluate("() => { window.__inject.failProgress = true; }")
        page.evaluate("""async () => {
          const host = document.createElement('div');
          host.id = 'probeLearn';
          document.body.appendChild(host);
          const m = await import('/js/features/learn/learn.js');
          m.renderLearnTab(host);
        }""")
        page.wait_for_timeout(1500)
        prog = page.evaluate(
            "() => document.querySelector('#probeLearn [data-learner-progress]')?.textContent || ''")
        check("learn progress failure named with retry, not fake-empty",
              "Could not load your learning progress" in prog and "Try again" in prog, repr(prog))
        page.evaluate("() => { window.__inject.failProgress = false; }")
        page.locator("#probeLearn [data-progress-retry]").click()
        page.wait_for_timeout(1200)
        prog2 = page.evaluate(
            "() => document.querySelector('#probeLearn [data-learner-progress]')?.textContent || ''")
        check("learn progress retry clears the error", "Could not load" not in prog2, repr(prog2))
        page.evaluate("() => { window.__inject.failScopes = true; }")
        page.locator("#probeLearn #learnTopic").fill("Fractions @")
        page.wait_for_timeout(1000)
        scope_note = page.evaluate(
            "() => document.querySelector('#probeLearn #learnMentionList')?.textContent || ''")
        check("learn scope failure named, not fake-empty",
              "Could not load folders and files" in scope_note, repr(scope_note))
        page.evaluate("() => { window.__inject.failScopes = false; }")
        page.locator("#probeLearn #learnTopic").fill("Fractions")
        page.locator("#probeLearn #learnStart").click()
        page.wait_for_timeout(1500)
        page.locator("#probeLearn #learnPblBtn").click()
        page.wait_for_timeout(1500)
        page.locator('#probeLearn [data-ms="m1"] [data-submission]').fill("did first")
        page.locator('#probeLearn [data-ms="m2"] [data-submission]').fill("typed second words")
        page.locator('#probeLearn [data-ms="m1"] [data-submit]').click()
        page.wait_for_timeout(1500)
        pbl = page.evaluate("""() => ({
          m2: document.querySelector('#probeLearn [data-ms="m2"] [data-submission]')?.value,
          status: document.querySelector('#probeLearn [data-study-status]')?.textContent,
        })""")
        check("learn PBL other-milestone typed words survive submit",
              pbl["m2"] == "typed second words", str(pbl))

        # --- Image: vary words kept per image; re-run fires once ---
        page.evaluate("""async () => {
          localStorage.setItem('sangam-image-gallery', JSON.stringify([
            {id: 'aaaaaaaaaaaa', url: '', prompt: 'a cat', ts: 2,
             recipe: {prompt: 'a cat', model: 'm', engine: 'e', seed: 7, parameters: {}}},
            {id: 'bbbbbbbbbbbb', url: '', prompt: 'a dog', ts: 1,
             recipe: {prompt: 'a dog', model: 'm', engine: 'e', seed: 9, parameters: {}}}]));
          const host = document.createElement('div');
          host.id = 'probeImage';
          document.body.appendChild(host);
          const m = await import('/js/features/image/image.js');
          await m.renderImageTab(host);
        }""")
        page.wait_for_timeout(2000)
        page.locator("#probeImage .gallery-item").first.locator(".gallery-open").click()
        page.wait_for_timeout(500)
        page.locator("#probeImage #varyPrompt").fill("a cat in a hat")
        page.locator("#probeImage .gallery-item").nth(1).locator(".gallery-open").click()
        page.wait_for_timeout(500)
        page.locator("#probeImage .gallery-item").first.locator(".gallery-open").click()
        page.wait_for_timeout(500)
        vary = page.evaluate("() => document.querySelector('#probeImage #varyPrompt')?.value")
        check("image vary words kept per image", vary == "a cat in a hat", repr(vary))
        page.evaluate("() => { window.__inject.delayRerun = true; }")
        page.locator('#probeImage [data-act="rerun"]').click()
        page.wait_for_timeout(400)
        busy = page.evaluate("""() => ({
          rerun: document.querySelector('#probeImage [data-act="rerun"]').disabled,
          vary: document.querySelector('#probeImage [data-act="vary-run"]').disabled,
        })""")
        check("image re-run/vary disable together while spending",
              busy["rerun"] is True and busy["vary"] is True, str(busy))
        page.wait_for_timeout(2000)
        page.evaluate("() => { window.__inject.delayRerun = false; }")
        counts = page.evaluate("() => window.__inject.counts")
        reruns = sum(v for k, v in counts.items() if k.endswith("/rerun"))
        check("image re-run fired once", reruns == 1, str(counts))

        # --- Budgets: partial load, 0 cap, invalid cap, typed-while-saving ---
        page.evaluate("() => { window.__inject.failUsage = true; }")
        page.evaluate("""async () => {
          const host = document.createElement('div');
          host.id = 'probeBudgets';
          document.body.appendChild(host);
          const m = await import('/js/features/settings/budgets.js');
          await m.renderBudgetsSection(host);
        }""")
        page.wait_for_timeout(1500)
        bud = page.evaluate("""() => ({
          hasSave: !!document.querySelector('#probeBudgets #budgetSave'),
          text: document.querySelector('#probeBudgets').textContent,
        })""")
        check("budgets usage failure keeps caps editable + named",
              bud["hasSave"] and "Usage totals could not load" in bud["text"], str(bud)[:160])
        page.evaluate("() => { window.__inject.failUsage = false; }")
        page.locator("#probeBudgets #budgetDailyHard").fill("-5")
        page.locator("#probeBudgets #budgetSave").click()
        page.wait_for_timeout(600)
        invalid = page.evaluate("""() => ({
          status: document.querySelector('#probeBudgets [data-budget-status]').textContent,
          puts: window.__inject.puts.length,
          marked: document.querySelector('#probeBudgets #budgetDailyHard').getAttribute('aria-invalid'),
        })""")
        check("budgets negative cap refused plainly, nothing saved",
              "must be 0 or more" in invalid["status"] and invalid["puts"] == 0
              and invalid["marked"] == "true", str(invalid))
        page.locator("#probeBudgets #budgetDailyHard").fill("0")
        page.evaluate("() => { window.__inject.delayPut = true; }")
        page.locator("#probeBudgets #budgetSave").click()
        page.wait_for_timeout(400)
        page.locator("#probeBudgets #budgetMonthlyHard").fill("9")
        page.wait_for_timeout(2500)
        page.evaluate("() => { window.__inject.delayPut = false; }")
        saved = page.evaluate("""() => ({
          status: document.querySelector('#probeBudgets [data-budget-status]').textContent,
          monthly: document.querySelector('#probeBudgets #budgetMonthlyHard').value,
          puts: window.__inject.puts,
        })""")
        check("budgets 0 cap saved as 0; typed-while-saving kept unsaved",
              saved["puts"] and saved["puts"][-1]["daily_hard_usd"] == 0
              and saved["monthly"] == "9" and "newer edits are kept" in saved["status"],
              str(saved))

        # --- Code-wrap setting ---
        page.keyboard.press("Control+,")
        page.wait_for_timeout(2000)
        if page.locator("#spSearchInput").count():
            page.locator("#spSearchInput").fill("Wrap long code lines")
            page.wait_for_timeout(800)
            row = page.locator('.sp-setting-row[data-key="codeLinesWrap"] input[type="checkbox"]')
            if row.count():
                page.locator('.sp-setting-row[data-key="codeLinesWrap"] .switch-track').click()
                page.wait_for_timeout(600)
                wrap = page.evaluate("""() => {
                  const host = document.createElement('div');
                  host.className = 'code-block';
                  host.innerHTML = '<pre><code>x</code></pre>';
                  document.body.appendChild(host);
                  const ws = getComputedStyle(host.querySelector('code')).whiteSpace;
                  const attr = document.body.getAttribute('data-pref-code-lines-wrap');
                  host.remove();
                  return {ws, attr};
                }""")
                check("code lines wrap applies live",
                      wrap["ws"] == "pre-wrap" and wrap["attr"] == "true", str(wrap))
                page.locator('.sp-setting-row[data-key="codeLinesWrap"] .sp-reset-btn').click()
                page.wait_for_timeout(600)
                attr = page.evaluate(
                    "() => document.body.getAttribute('data-pref-code-lines-wrap')")
                check("code lines wrap reset exact (off)", attr == "false", str(attr))
            else:
                check("code lines wrap row present", False, "row missing")
        else:
            check("settings search reachable", False, "no #spSearchInput")
        page.evaluate("() => { ['probeLearn','probeImage','probeBudgets'].forEach(id => document.getElementById(id)?.remove()); }")
        check("no desktop horizontal overflow",
              page.evaluate("() => document.documentElement.scrollWidth <= innerWidth + 1"))
        context.close()

        # --- Mobile 360/390/430 touch ---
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
        mpage.locator("#authUsername").fill("p42uiprobe")
        mpage.locator("#authPassword").fill("Probe-Test-Password-123")
        mpage.locator("#authSubmit").click()
        expect(mpage.locator("#authOverlay")).to_have_class(
            re.compile("hidden"), timeout=30000)
        mpage.wait_for_timeout(2000)
        for width in (360, 390, 430):
            mpage.set_viewport_size({"width": width, "height": 844})
            mpage.wait_for_timeout(600)
            mob = mpage.evaluate("""() => {
              const h = (sel) => {
                const el = document.querySelector(sel);
                return el ? Math.round(el.getBoundingClientRect().height) : null;
              };
              const host = document.createElement('div');
              host.innerHTML = `<button class="learn-mention-item">scope</button>
                <div class="learn-quiz-opts"><label><input type="radio"> A</label></div>
                <div class="image-ops"><label>Source <input type="file"></label></div>
                <button class="model-option">model</button>
                <div class="workspace-views" data-main-split="primary">
                  <div class="tool-view" style="height:40px"></div></div>`;
              document.body.appendChild(host);
              const sheet = host.querySelector('.tool-view').getBoundingClientRect();
              const out = {
                composerH: h('#composer'), sendH: h('.send-btn'),
                modelH: h('.model-selector-btn'),
                mentionH: Math.round(host.querySelector('.learn-mention-item').getBoundingClientRect().height),
                quizH: Math.round(host.querySelector('.learn-quiz-opts label').getBoundingClientRect().height),
                fileLabelH: Math.round(host.querySelector('.image-ops label').getBoundingClientRect().height),
                modelOptionH: Math.round(host.querySelector('.model-option').getBoundingClientRect().height),
                sheetW: Math.round(sheet.width),
                overflow: document.documentElement.scrollWidth - innerWidth,
                coarse: matchMedia('(pointer: coarse)').matches,
              };
              host.remove();
              return out;
            }""")
            print(f"MEASURE mobile {width}: {mob}")
            check(f"mobile {width} targets 44px + sheet fits + no overflow",
                  mob["coarse"] and mob["sendH"] >= 44 and mob["mentionH"] >= 44
                  and mob["quizH"] >= 44 and mob["fileLabelH"] >= 44
                  and mob["modelOptionH"] >= 44 and mob["sheetW"] <= width
                  and mob["overflow"] <= 1, str(mob))
        mctx.close()
        browser.close()
    check("no page errors desktop+mobile", not page_errors, "; ".join(page_errors[:3]))
    failed = [c for c in CHECKS if not c[1]]
    print(f"PROBE {len(CHECKS) - len(failed)}/{len(CHECKS)} PASS")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
