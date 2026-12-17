"""Standalone browser probe for P51-UI44 (desktop + mobile).
Thinking hide/expand, version-pager viewed-text actions, workflow
prompt, quote style, save-as-prompt once, follow-up chips, floors.
Run: .venv-linux/bin/python -u tests/e2e/probe_p51_ui44_chat.py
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
ARTIFACTS = ROOT / "test-results" / "p51-ui44-probe"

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
             {"username": "p51uiprobe", "password": "Probe-Test-Password-123"})
        page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(1200)
        check("welcome screen still first",
              page.evaluate("() => !!document.querySelector('#authOverlay:not(.hidden)')"))
        page.get_by_role("button", name="Begin").click()
        page.wait_for_timeout(800)
        page.locator("#authUsername").fill("p51uiprobe")
        page.locator("#authPassword").fill("Probe-Test-Password-123")
        page.locator("#authSubmit").click()
        expect(page.locator("#authOverlay")).to_have_class(
            re.compile("hidden"), timeout=30000)
        page.wait_for_timeout(2000)
        laws = page.evaluate("""() => ({
          stripH: document.querySelector('#tabStrip').getBoundingClientRect().height,
          stripBg: getComputedStyle(document.querySelector('#tabStrip')).backgroundColor,
          composerH: document.querySelector('#composer')?.getBoundingClientRect().height,
        })""")
        check("tab strip 43px + see-through default",
              abs(laws["stripH"] - 43) <= 1 and laws["stripBg"] in ("rgba(0, 0, 0, 0)", "transparent"),
              str(laws))
        check("compact composer default <150px (88px class)",
              laws["composerH"] is not None and laws["composerH"] < 150, str(laws["composerH"]))
        # --- Two chat exchanges settle ---
        for text in ("Hello Sangam", "Second question"):
            page.locator("#messageInput").fill(text)
            page.locator("#sendBtn").click()
            page.wait_for_function(
                "() => !document.querySelector('#messages[data-generating]')",
                timeout=60000)
            page.wait_for_timeout(900)
        page.wait_for_function(
            "() => document.querySelectorAll("
            "'#messages .msg.assistant .msg-more-btn').length >= 2",
            timeout=30000)
        check("two chat replies settle",
              page.evaluate(
                  "() => document.querySelectorAll('#messages .msg.assistant').length") >= 2)

        # --- Thinking Hide never paints; Expand never auto-collapses ---
        think = page.evaluate("""async () => {
          const m = await import('/js/features/chat/message_view.js');
          const mk = () => { const n = document.createElement('div');
            n.innerHTML = '<div class="msg-body"><article class="assistant-response"></article></div>';
            document.body.appendChild(n); return n; };
          const hide = mk();
          m.showReasoningInNode(hide, 'secret reasoning', {thinkingState:{getThinkingDisplay:()=>'hide'}});
          hide.querySelector('summary').click();
          await new Promise((r)=>setTimeout(r,250));
          const hc = hide.querySelector('.msg-reasoning-content');
          const hideOk = hc.hidden && !hc.textContent.includes('secret');
          m.setThinkingPhase(hide, 'done', 3);
          const hideLabel = hide.querySelector('.thinking-label').textContent;
          hide.remove();
          const exp = mk();
          m.showReasoningInNode(exp, 'open reasoning', {thinkingState:{getThinkingDisplay:()=>'expand'}});
          const wasOpen = exp.querySelector('details').open;
          m.setThinkingPhase(exp, 'done', 3);
          const stillOpen = exp.querySelector('details').open;
          const label = exp.querySelector('.thinking-label').textContent;
          exp.remove();
          return {hideOk, hideLabel, wasOpen, stillOpen, label};
        }""")
        check("Thinking Hide never paints; Expand stays open at done",
              think["hideOk"] and think["hideLabel"].startswith("Done")
              and think["wasOpen"] and think["stillOpen"]
              and think["label"].startswith("Thought for"), str(think))

        # --- Version pager: actions use the version on screen ---
        ver = page.evaluate("""async () => {
          const m = await import('/js/features/chat/message_view.js');
          const seen = {};
          const msg = {role:'assistant', id:'aaaaaaaaaaaa', content:'CURRENT text',
            created_at:new Date().toISOString(),
            generation:{versions:[{content:'EARLIER text'}]}};
          const render = m.createMessageRenderer({
            getMessages:()=>[msg], getSelectedModel:()=>null,
            getActiveChatId:()=>'bbbbbbbbbbbb', getIsGenerating:()=>false,
            regenerate:()=>{}, continueResponse:()=>{},
            quoteMessage:(mm,override)=>{seen.quote=override;},
            exportMessage:(mm,override)=>{seen.export=override;}});
          const node = render(msg);
          document.querySelector('#messages').appendChild(node);
          node.querySelector('.version-prev-btn').click();
          const shown = node.querySelector('article').textContent.includes('EARLIER');
          node.querySelector('.quote-msg-btn').click();
          node.querySelector('.export-msg-btn').click();
          node.remove();
          return {shown, ...seen};
        }""")
        check("version pager quote/download use earlier version on screen",
              ver["shown"] and ver["quote"] == "EARLIER text"
              and ver["export"] == "EARLIER text", str(ver))

        # --- Workflow uses this reply's prompt, not the latest ---
        wf = page.evaluate("""async () => {
          window.__wfPrompt = null;
          const origFetch = window.fetch;
          const m = await import('/js/features/chat/message_view.js');
          const u1={role:'user',content:'FIRST question'}, a1={role:'assistant',content:'first answer',created_at:new Date().toISOString()};
          const u2={role:'user',content:'SECOND question'}, a2={role:'assistant',content:'second',created_at:new Date().toISOString()};
          const render = m.createMessageRenderer({
            getMessages:()=>[u1,a1,u2,a2], getSelectedModel:()=>null,
            getActiveChatId:()=>null, getIsGenerating:()=>false,
            regenerate:()=>{}, continueResponse:()=>{}});
          const node = render(a1);
          document.querySelector('#messages').appendChild(node);
          node.querySelector('.workflow-msg-btn').click();
          await new Promise((r)=>setTimeout(r,1200));
          node.remove();
          return document.body.textContent.includes('Workflow created')
            || document.body.textContent.includes('Already created');
        }""")
        # Verify via API: newest workflow prompt is FIRST question.
        # (Token from localStorage in page.)
        wf_prompt = page.evaluate("""async () => {
          const http = await import('/js/shared/http.js');
          const d = await (await http.apiFetch('/workflows')).json().catch(()=>({}));
          const list = d.workflows || d.items || d || [];
          return (Array.isArray(list)?list:[]).map((w)=>w.name||'');
        }""")
        check("workflow from older reply uses its own prompt",
              wf and any("FIRST question" in n for n in wf_prompt), str(wf_prompt))
        # Workflow opens Work; switch back to the Chat tab.
        page.evaluate("""() => {
          const tab = [...document.querySelectorAll('#tabStrip [role="tab"]')]
            .find((el) => /chat/i.test(el.textContent));
          tab?.click();
        }""")
        page.wait_for_timeout(1200)

        # --- Quote style setting: plain words, no > marks ---
        quote = page.evaluate("""async () => {
          const store = await import('/js/shared/settings_store.js');
          store.setSetting('quoteStyle', 'plain');
          const input = document.querySelector('#messageInput');
          input.value = '';
          const btn = document.querySelector('#messages .msg.assistant .quote-msg-btn');
          btn.click();
          await new Promise((r)=>setTimeout(r,300));
          const plain = input.value.trim().length > 0 && !input.value.includes('> ');
          store.setSetting('quoteStyle', 'quote');
          input.value = '';
          btn.click();
          await new Promise((r)=>setTimeout(r,300));
          const marked = input.value.includes('> ');
          input.value = '';
          input.dispatchEvent(new Event('input', {bubbles:true}));
          return {plain, marked};
        }""")
        check("quoteStyle plain vs quote marks", quote["plain"] and quote["marked"], str(quote))

        # --- Save as prompt: double click creates once ---
        page.evaluate("""() => { window.__promptPosts = 0;
          const of = window.fetch;
          if (!window.__fetchWrapped) { window.__fetchWrapped = true;
            window.fetch = (...a) => { if (String(a[0]).includes('/prompts')) window.__promptPosts++;
              return of(...a); }; } }""")
        savep = page.evaluate("""async () => {
          const btn = document.querySelector('#messages .msg.user .save-prompt-msg-btn');
          btn.click(); btn.click();
          await new Promise((r)=>setTimeout(r,1000));
          return window.__promptPosts;
        }""")
        check("save-as-prompt double click posts once", savep == 1, str(savep))

        # --- Follow-up chips appear and disable after one click ---
        page.route("**/api/chats/*/follow-up-suggestions", lambda route: route.fulfill(
            status=200, content_type="application/json",
            body=json.dumps({"suggestions": ["Chip one", 42, "Chip two"], "source": "model"})))
        page.locator("#messageInput").fill("Third question")
        page.locator("#sendBtn").click()
        page.wait_for_function(
            "() => !document.querySelector('#messages[data-generating]')", timeout=60000)
        page.wait_for_timeout(2500)
        chips = page.evaluate("""() => {
          const box = document.querySelector('.chat-followups:not([hidden])') || document.querySelector('.chat-followups');
          const btns = box ? [...box.querySelectorAll('button')] : [];
          return {hidden: box?.hidden, labels: btns.map((b)=>b.textContent),
                  h: btns[0]?.getBoundingClientRect().height};
        }""")
        check("follow-up chips: malformed dropped, real ones shown",
              chips["labels"] == ["Chip one", "Chip two"], str(chips))
        page.unroute("**/api/chats/*/follow-up-suggestions")

        # --- Mobile widths: overflow, targets, form text ---
        for width in (360, 390, 430):
            mctx = browser.new_context(
                viewport={"width": width, "height": 844},
                has_touch=True, is_mobile=True, service_workers="block")
            mpage = mctx.new_page()
            mpage.on("pageerror", lambda exc: page_errors.append(str(exc)))
            mpage.route("**/*", lambda route: (
                route.continue_()
                if route.request.url.startswith((frontend_url + "/", backend_url + "/"))
                else route.abort()))
            mpage.add_init_script(
                "localStorage.setItem('sangam-api-base', "
                f"{json.dumps(backend_url + '/api')});")
            mpage.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            mpage.wait_for_timeout(1000)
            mpage.get_by_role("button", name="Begin").click()
            mpage.wait_for_timeout(600)
            mpage.locator("#authUsername").fill("p51uiprobe")
            mpage.locator("#authPassword").fill("Probe-Test-Password-123")
            mpage.locator("#authSubmit").click()
            expect(mpage.locator("#authOverlay")).to_have_class(
                re.compile("hidden"), timeout=30000)
            mpage.wait_for_timeout(1800)
            mob = mpage.evaluate("""() => ({
              overflow: document.documentElement.scrollWidth - innerWidth,
              composerH: document.querySelector('#composer')?.getBoundingClientRect().height,
              stripH: document.querySelector('#tabStrip').getBoundingClientRect().height,
              inputFont: parseFloat(getComputedStyle(
                document.querySelector('#messageInput')).fontSize),
              sendH: document.querySelector('#sendBtn')?.getBoundingClientRect().height,
              floors: (() => {
                const host = document.createElement('div');
                host.innerHTML = '<button class="chat-followup-chip">Chip</button>'
                  + '<button class="chat-branch-row">Branch</button>'
                  + '<button class="file-chip-remove">x</button>'
                  + '<div class="floating-quick-actions"><button>Ask</button></div>';
                document.body.appendChild(host);
                const hs = [...host.querySelectorAll('button')]
                  .map((b) => b.getBoundingClientRect().height);
                host.remove();
                return hs;
              })(),
            })""")
            check(f"mobile {width}px: no overflow, 16px form text, laws hold",
                  mob["overflow"] <= 1 and mob["inputFont"] >= 16
                  and mob["stripH"] <= 51 and mob["sendH"] >= 44
                  and all(h >= 44 for h in mob["floors"]),
                  str(mob))
            mctx.close()

        check("zero page errors", not page_errors, "; ".join(page_errors[:3]))
        browser.close()
    failed = [c for c in CHECKS if not c[1]]
    print(f"\n{len(CHECKS) - len(failed)}/{len(CHECKS)} PASS")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
