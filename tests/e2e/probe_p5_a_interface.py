"""Standalone browser probe for Phase 5 P5-A (interface refine sweep).

Real Chromium, fresh scratch DB, mock provider, seeded data. Proves:
seeded chat round-trip, palette Esc focus return, Runs form labels
stacked, long agent name inside its card, library switch accessible
names, and at 390px: Settings actions fit, Code long filename fits
with full title, tab strip compact with uniform tab heights and a
44px tab-close hit area. 0 page errors.

Run: .venv-linux/bin/python -u tests/e2e/probe_p5_a_interface.py
Artifacts in test-results/p5-a-probe/ (internal only).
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
ARTIFACTS = ROOT / "test-results" / "p5-a-probe"

BOOT = """
import faulthandler; faulthandler.enable()
from unittest.mock import AsyncMock
import backend.providers.ollama as local_provider
local_provider.OllamaProvider.list_models = AsyncMock(return_value=[])
from backend import providers
providers.fetch_ollama_models = AsyncMock(return_value=[])
from backend.providers import model_discovery
model_discovery._ollama_reachable = AsyncMock(return_value=False)
import asyncio
from backend import llm
_stream = llm.stream_response_events
async def controlled_stream(**kwargs):
    prompt = kwargs["messages"][-1]["content"]
    first_line = prompt.partition("\\n")[0].strip()
    if first_line == "Simulate provider rate limit":
        import httpx
        from backend.response_events import ResponseEventBuilder, normalize_error
        request = httpx.Request("POST", "https://provider.example.test/chat")
        response = httpx.Response(429, request=request, headers={{"Retry-After": "17"}},
                                  json={{"error": {{"code": "fixture", "message": "fixture"}}}})
        error = httpx.HTTPStatusError("fixture", request=request, response=response)
        builder = ResponseEventBuilder("mock", kwargs["model_id"], kwargs["message_id"])
        yield builder.message_start()
        yield builder.error(normalize_error(error, provider="mock"))
        return
    async for event in _stream(**kwargs):
        yield event
        if (event.type == "text_delta" and "Interrupt this smoke reply" in prompt
                and not kwargs.get("resume_prefix")):
            await asyncio.sleep(30)
llm.stream_response_events = controlled_stream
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
    with tempfile.TemporaryDirectory(prefix="sangam-p4g6-") as temporary:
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


SEED_JS = r"""
async () => {
  const base = localStorage.getItem('sangam-api-base');
  const tok = localStorage.getItem('sangam-access-token');
  const csrf = document.cookie.split('; ').find(r=>r.startsWith('sangam_csrf='))?.split('=')[1];
  const H = {'Content-Type':'application/json', Authorization:`Bearer ${tok}`, ...(csrf?{'X-CSRF-Token':csrf}:{})};
  const models = await (await fetch(base+'/models',{headers:H})).json();
  const model = (Array.isArray(models)?models:[])[0]?.id;
  const post = (p,b)=>fetch(base+p,{method:'POST',headers:H,body:JSON.stringify(b)});
  await post('/chats',{title:'Long thread about retrieval quality',model});
  await post('/agents',{name:'Quarterly planning follow-ups and the extraordinarily long research agent name 0123456789',
    description:'Does research '.repeat(8), system_prompt:'You research.', model});
  const fd=new FormData();
  fd.append('file', new Blob(['# Doc\n'+'content '.repeat(50)],{type:'text/markdown'}),
    'An_extraordinarily_long_filename_that_keeps_going_well_past_any_reasonable_column_width_to_test_truncation.md');
  await fetch(base+'/files',{method:'POST',headers:{Authorization:`Bearer ${tok}`,...(csrf?{'X-CSRF-Token':csrf}:{})},body:fd});
  return model;
}
"""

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
             {"username": "p5aprobe", "password": "Probe-Test-Password-123"})
        page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
        page.locator("#authUsername").fill("p5aprobe")
        page.locator("#authPassword").fill("Probe-Test-Password-123")
        page.locator("#authSubmit").click()
        expect(page.locator("#authOverlay")).to_have_class(re.compile("hidden"), timeout=30000)
        expect(page.locator("#messageInput")).to_be_visible(timeout=30000)
        page.evaluate(SEED_JS)
        page.reload()
        expect(page.locator("#authOverlay")).to_be_hidden(timeout=30000)
        page.wait_for_timeout(2000)

        def show(dest, sec=None):
            if sec:
                page.evaluate("async ([d,s]) => (await import('/js/features/tabs/tabs.js')).showToolSection(d,s)", [dest, sec])
            else:
                page.evaluate(f"async () => (await import('/js/features/tabs/tabs.js')).showTool('{dest}')")
            page.wait_for_timeout(1000)

        # Chat still works end to end with seeded data.
        page.locator("#chatHistory [data-chat-id]").first.click()
        page.wait_for_timeout(1000)
        expect(page.locator("#modelSelectorBtn")).to_contain_text("Mock", timeout=15000)
        page.locator("#messageInput").fill("Hello from the P5-A probe")
        page.locator("#sendBtn").click()
        expect(page.locator('#messages [data-test-id="assistant-response"]').first).to_contain_text("Smoke", timeout=30000)
        check("seeded chat sends and replies", True)

        # Palette Esc returns focus.
        page.locator("#messageInput").click()
        page.keyboard.press("Control+p")
        page.wait_for_timeout(700)
        check("palette opens on Ctrl+P", page.locator(".palette-modal").is_visible())
        page.keyboard.press("Escape")
        page.wait_for_timeout(400)
        check("palette Esc closes, focus back in composer",
              page.evaluate("() => document.activeElement.id") == "messageInput")

        # Runs form labels stack above fields (P2-5).
        show("work", "activity")
        # P7-UI-1: crew/team creation forms are collapsed panels now.
        page.evaluate("""() => { document.querySelector('[data-crew-create]')?.setAttribute('open','');
          document.querySelector('#teamTitle')?.closest('details')?.setAttribute('open',''); }""")
        geom = page.evaluate("""() => { const ta=document.querySelector('#teamBriefing');
          const label=ta.closest('label'); const lr=label.getBoundingClientRect(), tr=ta.getBoundingClientRect();
          const crew=document.querySelector('#crewSubtasks'); const cl=crew.closest('label').getBoundingClientRect();
          const cr=crew.getBoundingClientRect();
          return {labelTop:lr.top, taTop:tr.top, crewLabelTop:cl.top, crewTop:cr.top, crewW:cr.width}; }""")
        check("team briefing label above textarea", geom["labelTop"] < geom["taTop"] - 4, str(geom))
        check("crew sub-tasks label above textarea, wide field",
              geom["crewLabelTop"] < geom["crewTop"] - 4 and geom["crewW"] > 280, str(geom))

        # Agent card long title does not overflow its card (P2-6).
        show("work", "agents")
        card = page.evaluate("""() => { const c=[...document.querySelectorAll('.hub-card')]
          .find(e=>e.innerText.includes('Quarterly planning')); if(!c) return null;
          return {sw:c.scrollWidth, cw:c.clientWidth}; }""")
        check("long agent name stays inside card", bool(card) and card["sw"] <= card["cw"] + 1, str(card))

        # Library switches have accessible names (P1-3).
        for sec in ("skills", "extensions"):
            show("library", sec)
            page.locator(".switch input").first.wait_for(state="attached", timeout=15000)
            names = page.evaluate(
                "() => [...document.querySelectorAll('.switch input')].map(i=>i.getAttribute('aria-label')||'')")
            check(f"library/{sec} switches named", bool(names) and all(names), str(names[:3]))

        # Mobile 390 checks.
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(600)
        show("settings")
        sp = page.evaluate("""() => { const e=document.querySelector('.sp-actions');
          const r=e.getBoundingClientRect(); const reset=document.querySelector('#spResetAll').getBoundingClientRect();
          return {right:r.right, resetRight:reset.right, vw:innerWidth}; }""")
        check("settings actions fit 390px (P1-1)", sp["right"] <= 391 and sp["resetRight"] <= 391, str(sp))
        show("work", "code")
        page.locator(".ca-file-tree button").first.wait_for(state="attached", timeout=15000)
        page.wait_for_timeout(500)
        code = page.evaluate("""() => { const b=[...document.querySelectorAll('.ca-file-tree button')]
          .find(e=>e.textContent.includes('extraordinarily')); if(!b) return null;
          const r=b.getBoundingClientRect();
          return {right:r.right, vw:innerWidth, title:b.title, text:b.textContent}; }""")
        check("code long filename fits 390px with full title (P1-2)",
              bool(code) and code["right"] <= 391 and code["title"] == code["text"], str(code))
        tabs = page.evaluate("""() => { const strip=document.querySelector('.tab-strip').getBoundingClientRect();
          const ts=[...document.querySelectorAll('.tab')].filter(t=>t.getBoundingClientRect().width>0)
            .map(t=>Math.round(t.getBoundingClientRect().height));
          const close=document.querySelector('.tab .tab-close');
          let hit=null;
          if (close) { const r=close.getBoundingClientRect();
            const el=document.elementFromPoint(r.right+6, r.top+r.height/2);
            hit = el===close || close.contains(el); }
          return {stripH:Math.round(strip.height), tabHeights:ts, hit}; }""")
        check("mobile tab strip compact (P1-4)", tabs["stripH"] <= 54, str(tabs))
        check("tab heights uniform at 390px", max(tabs["tabHeights"]) - min(tabs["tabHeights"]) <= 2, str(tabs))
        check("tab close keeps 44px hit area", tabs["hit"] is True, str(tabs))

        check("0 page errors", not page_errors, "; ".join(page_errors[:3]))
        browser.close()
    failed = [name for name, ok, _ in CHECKS if not ok]
    print(f"{len(CHECKS) - len(failed)}/{len(CHECKS)} PASS")
    return 1 if failed else 0

if __name__ == "__main__":
    raise SystemExit(main())
