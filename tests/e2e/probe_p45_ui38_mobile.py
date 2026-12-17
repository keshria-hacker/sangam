"""Standalone browser probe for P45-UI38.

Real Chromium, fresh scratch DB, mock provider, desktop + mobile.
Library/Files/Code unseen-state honesty, files default
sort, 44px targets at 360/390/430. Screenshots internal only; text-only reporting.

Run: .venv-linux/bin/python -u tests/e2e/probe_p45_ui38_mobile.py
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
ARTIFACTS = ROOT / "test-results" / "p45-ui38-probe"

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
    with tempfile.TemporaryDirectory(prefix="sangam-p45ui-") as temporary:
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
    const inj = window.__inject;
    if (url.includes('/prompts')) {
      if (inj.failPrompts) return json({detail: 'Injected failure'}, 500);
      return json({prompts: [
        {id: 'p1', title: 'Probe prompt', body: 123, tags: 'x', variables: 'y'},
        null, {title: 'no id'}]});
    }
    if (url.includes('/knowledge/catalogue')) {
      if (inj.failRef) return json({detail: 'Injected failure'}, 500);
      return json({entries: [{name: 'Ref one'}, null, {name: 5, kind: 7}],
        empty_state: ''});
    }
    if (url.includes('/library/tool-catalog')) {
      if (inj.failCatalog) return json({detail: 'Injected failure'}, 500);
      return json({tools: [{name: 'tool_one', inputs: 'x'}, null],
        tool_count: 'many', contracts: 'nope'});
    }
    if (url.includes('/library/practice-fixtures'))
      return json({fixture_count: 0, fixtures: [], skipped: []});
    if (url.includes('/projects')) {
      if (inj.badProjects) return json({projects: 'nope'});
      return json({projects: [{id: 'pr1', name: 'Probe project'}]});
    }
    if (url.includes('/artifacts'))
      return json({artifacts: [{id: 'a1', title: 'script.py'}, null, {id: 'a2'}]});
    if (url.includes('/files')) {
      if (inj.failFiles) return json({detail: 'Injected failure'}, 500);
      return json({files: [
        {id: 'f1', filename: 'notes.txt', size_bytes: 'abc', can_delete: false},
        {id: 'f2', can_delete: false}], has_more: false});
    }
    if (url.includes('/code-agent/debt')) {
      if (inj.failDebt) return json({detail: 'Injected failure'}, 500);
      return json({items: [
        {file: 'a.py', line: 'x', ceiling: 'c', resolve_task: 'Fix the shortcut'},
        null]});
    }
    if (url.includes('/code-agent/workspace/tree')) {
      if (inj.failTree) return json({detail: 'Injected failure'}, 500);
      return json({entries: [
        {name: 'main.py', path: 'main.py', type: 'file', depth: 'x'}, null],
        truncated: false, is_git: true});
    }
    if (url.includes('/code-agent/workspace/scopes')) return json({scopes: []});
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
             {"username": "p45uiprobe", "password": "Probe-Test-Password-123"})
        page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(1200)
        check("welcome screen still first",
              page.evaluate("() => !!document.querySelector('#authOverlay:not(.hidden)')"))
        page.get_by_role("button", name="Begin").click()
        page.wait_for_timeout(800)
        page.locator("#authUsername").fill("p45uiprobe")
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
        page.evaluate(INJECT)

        # --- Library Prompts: malformed rows, failed search keeps cards ---
        page.evaluate("""async () => {
          const host = document.createElement('div');
          host.id = 'probeLib'; host.style.width = '100%';
          document.body.appendChild(host);
          const m = await import('/js/features/library/library.js');
          await m.renderLibrarySection(host, 'templates');
        }""")
        page.wait_for_timeout(1200)
        lib = page.evaluate(
            "() => document.querySelector('#probeLib').textContent")
        check("library prompts render malformed rows without crashing",
              "Probe prompt" in lib and "undefined" not in lib, lib[:160])
        page.evaluate("() => { window.__inject.failPrompts = true; }")
        page.locator("#probeLib [data-prompt-search]").fill("probe")
        page.wait_for_timeout(900)
        lib2 = page.evaluate("""() => ({
          cards: document.querySelectorAll('#probeLib [data-prompt-list] .lib-card').length,
          stale: document.querySelector('#probeLib [data-prompt-stale]')?.textContent || '',
        })""")
        check("failed prompt search keeps shown cards labelled",
              lib2["cards"] == 1 and "may be out of date" in lib2["stale"],
              str(lib2)[:200])
        page.evaluate("() => { window.__inject.failPrompts = false; }")
        page.locator("#probeLib [data-prompt-retry]").click()
        page.wait_for_timeout(900)
        lib3 = page.evaluate(
            "() => !!document.querySelector('#probeLib [data-prompt-stale]')")
        check("prompt retry recovers and clears stale label", not lib3, str(lib3))

        # --- Library prompt form: Cancel asks about typed words ---
        page.locator("#probeLib [data-prompt-new]").click()
        page.wait_for_timeout(400)
        page.locator("#probeLib [data-prompt-form] [name='title']").fill("Draft words")
        page.locator("#probeLib [data-prompt-cancel]").click()
        page.wait_for_timeout(500)
        dlg = page.evaluate(
            "() => document.querySelector('[data-test-id=\"confirm-overlay\"]')?.textContent || ''")
        check("prompt Cancel asks before discarding typed words",
              "Discard the prompt you are writing?" in dlg, dlg[:160])
        page.locator("[data-confirm-cancel]").click()
        page.wait_for_timeout(400)
        kept = page.evaluate(
            "() => document.querySelector('#probeLib [data-prompt-form] [name=title]').value")
        check("answering No keeps the typed words", kept == "Draft words", kept)

        # --- Library Reference + tool catalog ---
        page.evaluate("""async () => {
          const host = document.createElement('div');
          host.id = 'probeRef'; host.style.width = '100%';
          document.body.appendChild(host);
          const m = await import('/js/features/library/library.js');
          await m.renderLibrarySection(host, 'reference');
        }""")
        page.wait_for_timeout(1500)
        ref = page.evaluate(
            "() => document.querySelector('#probeRef').textContent")
        check("reference + tool catalog render malformed rows, honest counts",
              "Ref one" in ref and "tool_one" in ref and "undefined" not in ref
              and "many tools" not in ref, ref[:200])
        page.evaluate("() => { window.__inject.failRef = true; }")
        page.locator("#probeRef [data-ref-q]").fill("ref")
        page.wait_for_timeout(1000)
        ref2 = page.evaluate("""() => ({
          cards: document.querySelectorAll('#probeRef [data-ref-list] .sg-card').length,
          stale: document.querySelector('#probeRef [data-ref-stale]')?.textContent || '',
        })""")
        check("failed catalogue search keeps shown entries labelled",
              ref2["cards"] >= 1 and "may be out of date" in ref2["stale"],
              str(ref2)[:200])

        # --- Files: malformed rows, failed browse keeps shown, sort setting ---
        page.evaluate("""async () => {
          const store = await import('/js/shared/settings_store.js');
          store.setSetting('filesDefaultSort', 'name');
          const host = document.createElement('div');
          host.id = 'probeFiles'; host.style.width = '100%';
          document.body.appendChild(host);
          const m = await import('/js/features/knowledge/files.js');
          await m.renderFilesWorkspace(host);
        }""")
        page.wait_for_timeout(1200)
        files = page.evaluate("""() => ({
          text: document.querySelector('#probeFiles').textContent,
          sort: document.querySelector('#probeFiles [data-file-sort]').value,
        })""")
        check("files open on chosen default sort; malformed rows plain",
              files["sort"] == "name" and "notes.txt" in files["text"]
              and "(unnamed file)" in files["text"] and "NaN" not in files["text"]
              and "undefined" not in files["text"], str(files)[:200])
        page.evaluate("() => { window.__inject.failFiles = true; }")
        page.locator("#probeFiles [data-file-kind]").select_option("documents")
        page.wait_for_timeout(900)
        files2 = page.evaluate("""() => ({
          rows: document.querySelectorAll('#probeFiles ul > li').length,
          status: document.querySelector('#probeFiles [data-file-status]').textContent,
          retry: !document.querySelector('#probeFiles [data-file-retry]').hidden,
        })""")
        check("failed files browse keeps shown files labelled, not fake-empty",
              files2["rows"] == 2 and "showing the files below" in files2["status"]
              and files2["retry"], str(files2)[:240])
        page.evaluate("""() => {
          window.__inject.failFiles = false;
          window.__inject.badProjects = true;
        }""")
        page.locator("#probeFiles [data-project-refresh]").click()
        page.wait_for_timeout(1200)
        files3 = page.evaluate("""() => ({
          options: [...document.querySelectorAll('#probeFiles [data-file-scope] option')]
            .map((o) => o.textContent),
          status: document.querySelector('#probeFiles [data-project-status]').textContent,
        })""")
        check("malformed project answer keeps shown project options",
              "Probe project" in files3["options"]
              and "Could not load projects" in files3["status"], str(files3)[:200])
        page.evaluate("""async () => {
          const store = await import('/js/shared/settings_store.js');
          store.setSetting('filesDefaultSort', 'newest');
          window.__inject.badProjects = false;
        }""")

        # --- Code: files tree, debt, workspace stale-keep + resolve ask ---
        page.evaluate("""async () => {
          const host = document.createElement('div');
          host.id = 'probeCode'; host.style.width = '100%';
          document.body.appendChild(host);
          const m = await import('/js/features/code-agent/code-agent.js');
          await m.renderCodePage(host);
        }""")
        page.wait_for_timeout(1500)
        code = page.evaluate(
            "() => document.querySelector('#probeCode #caFileTree').textContent")
        check("code files tree renders malformed rows plainly",
              "notes.txt" in code and "script.py" in code
              and "(untitled artifact)" in code and "undefined" not in code,
              code[:200])
        page.evaluate("() => { window.__inject.failFiles = true; }")
        page.locator("#probeCode #caFilesRefresh").click()
        page.wait_for_timeout(900)
        code2 = page.evaluate("""() => ({
          tree: document.querySelector('#probeCode #caFileTree').textContent,
          status: document.querySelector('#probeCode #caFilesStatus').textContent,
        })""")
        check("failed code-files refresh keeps shown tree labelled",
              "notes.txt" in code2["tree"] and "may be out of date" in code2["status"],
              str(code2)[:220])
        page.evaluate("() => { window.__inject.failFiles = false; }")
        page.locator("#probeCode #caDebtLoad").click()
        page.wait_for_timeout(900)
        debt = page.evaluate("""() => ({
          status: document.querySelector('#probeCode #caDebtStatus').textContent,
          list: document.querySelector('#probeCode #caDebtList').textContent,
        })""")
        check("debt ledger counts never undefined, malformed row plain",
              "undefined" not in debt["status"] and "a.py" in debt["list"],
              str(debt)[:200])
        page.locator("#probeCode #caTask").fill("My typed task")
        page.evaluate(
            "() => document.querySelector('#probeCode #caDebtList button').click()")
        page.wait_for_timeout(500)
        dlg2 = page.evaluate(
            "() => document.querySelector('[data-test-id=\"confirm-overlay\"]')?.textContent || ''")
        check("debt Resolve asks before replacing typed task",
              "Discard the task you typed?" in dlg2, dlg2[:160])
        page.locator("[data-confirm-cancel]").click()
        page.wait_for_timeout(400)
        task = page.evaluate(
            "() => document.querySelector('#probeCode #caTask').value")
        check("answering No keeps the typed task", task == "My typed task", task)
        page.evaluate("() => { window.__inject.failDebt = true; }")
        page.locator("#probeCode #caDebtLoad").click()
        page.wait_for_timeout(900)
        debt2 = page.evaluate("""() => ({
          rows: document.querySelectorAll('#probeCode #caDebtList .ca-debt-row').length,
          status: document.querySelector('#probeCode #caDebtStatus').textContent,
        })""")
        check("failed debt reload keeps shown rows labelled",
              debt2["rows"] == 1 and "may be out of date" in debt2["status"],
              str(debt2)[:200])
        page.locator("#probeCode #caWsLoad").click()
        page.wait_for_timeout(900)
        ws = page.evaluate(
            "() => document.querySelector('#probeCode #caWsTree').textContent")
        check("workspace tree renders malformed entries plainly",
              "main.py" in ws and "undefined" not in ws, ws[:160])
        page.evaluate("() => { window.__inject.failTree = true; }")
        page.locator("#probeCode #caWsLoad").click()
        page.wait_for_timeout(900)
        ws2 = page.evaluate("""() => ({
          tree: document.querySelector('#probeCode #caWsTree').textContent,
          status: document.querySelector('#probeCode #caWsStatus').textContent,
        })""")
        check("failed workspace reload keeps shown tree labelled",
              "main.py" in ws2["tree"] and "may be out of date" in ws2["status"],
              str(ws2)[:220])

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
        mpage.locator("#authUsername").fill("p45uiprobe")
        mpage.locator("#authPassword").fill("Probe-Test-Password-123")
        mpage.locator("#authSubmit").click()
        expect(mpage.locator("#authOverlay")).to_have_class(
            re.compile("hidden"), timeout=30000)
        mpage.wait_for_timeout(1500)
        mpage.evaluate(INJECT)
        mpage.evaluate("""async () => {
          const lib = document.createElement('div'); lib.id = 'mLib';
          document.body.appendChild(lib);
          await (await import('/js/features/library/library.js'))
            .renderLibrarySection(lib, 'templates');
          const files = document.createElement('div'); files.id = 'mFiles';
          document.body.appendChild(files);
          await (await import('/js/features/knowledge/files.js'))
            .renderFilesWorkspace(files);
          const code = document.createElement('div'); code.id = 'mCode';
          document.body.appendChild(code);
          await (await import('/js/features/code-agent/code-agent.js'))
            .renderCodePage(code);
        }""")
        mpage.wait_for_timeout(1800)
        for width in (360, 390, 430):
            mpage.set_viewport_size({"width": width, "height": 844})
            mpage.wait_for_timeout(400)
            mob = mpage.evaluate("""() => {
              const h = (sel) => { const el = document.querySelector(sel);
                return el ? Math.round(el.getBoundingClientRect().height) : null; };
              const fs = (sel) => { const el = document.querySelector(sel);
                return el ? parseFloat(getComputedStyle(el).fontSize) : null; };
              return {
                promptBtnH: h('#mLib [data-prompt-new]'),
                promptSearchH: h('#mLib [data-prompt-search]'),
                promptSearchFs: fs('#mLib [data-prompt-search]'),
                sortH: h('#mFiles [data-file-sort]'),
                refreshH: h('#mFiles [data-project-refresh]'),
                summaryH: h('#mFiles summary'),
                runH: h('#mCode #caHumanRun'),
                tddH: h('#mCode .ca-tdd'),
                debtH: h('#mCode #caDebtLoad'),
                overflow: document.documentElement.scrollWidth - innerWidth,
                coarse: matchMedia('(pointer: coarse)').matches,
              };
            }""")
            print(f"MEASURE mobile {width}: {mob}")
            check(f"mobile {width} library/files/code targets 44px + 16px floor",
                  mob["coarse"] and mob["promptBtnH"] >= 44
                  and mob["promptSearchH"] >= 44 and mob["promptSearchFs"] >= 16
                  and mob["sortH"] >= 44 and mob["refreshH"] >= 44
                  and mob["summaryH"] >= 44 and mob["runH"] >= 44
                  and mob["tddH"] >= 44 and mob["debtH"] >= 44
                  and mob["overflow"] <= 1, str(mob))
        mctx.close()
        browser.close()
    check("no page errors desktop+mobile", not page_errors, "; ".join(page_errors[:3]))
    failed = [c for c in CHECKS if not c[1]]
    print(f"PROBE {len(CHECKS) - len(failed)}/{len(CHECKS)} PASS")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
