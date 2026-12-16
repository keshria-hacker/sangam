"""Standalone browser probe for P4-G6 (G-01 composer-draft preservation).

Real Chromium, fresh scratch DB, mock provider:
1. draft recovery is default-on in localStorage; an unsent draft survives reload;
2. a forced provider failure restores the exact typed text to the composer,
   and it still survives reload as an unsent draft;
3. reload mid-turn restores the submitted prompt to the composer;
4. a successful turn clears the pending draft (reload stays empty);
5. explicit opt-out deletes recoverable text and stops preservation;
6. temporary chat stays isolated and no-model feedback reflects storage.

Run: .venv-linux/bin/python -u tests/e2e/probe_p4_g6_composer_draft.py
Artifacts in test-results/p4-g6-probe/ (internal only).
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
ARTIFACTS = ROOT / "test-results" / "p4-g6-probe"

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
               if k.upper() in {"PATH", "HOME", "TEMP", "TMP", "TMPDIR"}}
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


def _check_mobile_workspace(page, composer):
    page.set_viewport_size({"width": 320, "height": 680})
    expect(page.locator("#welcomeScreen .suggestion-card").last).to_be_in_viewport(ratio=1)
    more = page.locator("#composer .composer-more")
    expect(page.locator("#tuneBtn")).to_be_hidden()
    page.evaluate("async () => (await import('/js/core/state.js')).setTemperature(0.3)")
    expect(page.locator("#tuneBtn")).to_be_visible()
    page.evaluate("async () => (await import('/js/core/state.js')).setTemperature(0.7)")
    expect(page.locator("#tuneBtn")).to_be_hidden()
    composer.fill("Keep this draft")
    more.press("Enter")
    expect(page.locator("#tuneBtn")).to_be_visible()
    sources = page.locator('#composer [data-chat-field="chatAnswerQuery"]')
    sources.check()
    sources.press("Escape")
    expect(more).to_be_focused()
    expect(sources).to_be_visible()
    sources.uncheck()
    expect(more).to_be_focused()
    expect(page.locator("#tuneBtn")).to_be_hidden()
    expect(composer).to_have_value("Keep this draft")
    check("320px starters, keyboard options and active sources", True)

    page.evaluate("async () => { (await import('/js/features/tabs/tabs.js')).openToolTab('settings'); }")
    browse = page.locator(".sp-browse")
    browse.click()
    page.keyboard.press("Escape")
    expect(browse).to_be_focused()
    browse.click()
    page.locator('#spCats [data-cat="appearance"]').click()
    expect(page.locator("#spCats")).to_be_hidden()
    expect(page.locator(".sg-preset-preview")).to_have_count(6)
    page.locator("#spSearchInput").fill("Chat line spacing")
    spacing = page.get_by_label("Chat line spacing", exact=True)
    sample = page.locator(".sp-reading-sample")
    leading = []
    for choice in ("compact", "standard", "relaxed"):
        spacing.select_option(choice)
        leading.append(sample.evaluate("el => parseFloat(getComputedStyle(el).lineHeight)"))
    assert leading[0] < leading[1] < leading[2], leading
    expect(page.locator("#spSaveStatus")).to_contain_text("Settings saved")
    page.locator("#mainTab").click()
    expect(composer).to_have_value("Keep this draft")
    page.set_viewport_size({"width": 1280, "height": 900})
    expect(more).to_be_hidden()
    expect(page.locator("#tuneBtn")).to_be_visible()
    check("mobile settings navigation, live spacing and draft retention", True)


def _probe(frontend_url, backend_url, snapshot) -> int:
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
        status, _reg = _api(backend_url, "/api/auth/register", {
            "username": "p4g6probe", "password": "Probe-Test-Password-123"})
        check("api register", status in (200, 201), f"status={status}")
        page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
        page.locator("#authBegin").click()
        page.locator("#authUsername").wait_for(state="visible", timeout=15000)
        page.locator("#authUsername").fill("p4g6probe")
        page.locator("#authPassword").fill("Probe-Test-Password-123")
        page.locator("#authSubmit").click()
        expect(page.locator("#authOverlay")).to_have_class(
            re.compile("hidden"), timeout=30000)
        composer = page.locator("#messageInput")
        expect(composer).to_be_visible(timeout=30000)
        expect(page.locator("#modelSelectorBtn")).to_contain_text(
            "Mock (smoke test)", timeout=30000)

        enabled = page.evaluate(
            "async () => (await import('/js/features/chat/draft_recovery.js'))"
            ".getDraftRecoveryPreference().enabled")
        check("draft recovery default-on", enabled is True, f"enabled={enabled}")

        _check_mobile_workspace(page, composer)
        # 1. Unsent draft survives reload from localStorage.
        composer.fill("Unsent G-01 draft")
        page.wait_for_function(
            "() => Object.keys(localStorage).some(key => "
            "key.startsWith('sangam:chat-drafts:') && "
            "localStorage.getItem(key).includes('Unsent G-01 draft'))")
        page.reload()
        expect(page.locator("#authOverlay")).to_be_hidden(timeout=30000)
        expect(composer).to_have_value("Unsent G-01 draft", timeout=30000)
        expect(page.locator("body")).to_have_attribute("data-pref-chat-line-spacing", "relaxed")
        check("unsent draft and chat line spacing survive reload", True)

        # 2. Forced provider failure restores exact typed text; reload keeps it.
        expect(page.locator("#modelSelectorBtn")).to_contain_text(
            "Mock (smoke test)", timeout=30000)
        failed_prompt = "  Simulate provider rate limit  "
        composer.fill(failed_prompt)
        page.locator("#sendBtn").click()
        expect(page.locator("#errorState")).to_be_visible(timeout=30000)
        expect(composer).to_have_value(failed_prompt, timeout=30000)
        check("provider failure restores exact prompt to composer", True)
        page.wait_for_function(
            "() => Object.keys(localStorage).some(key => "
            "key.startsWith('sangam:chat-drafts:') && "
            "localStorage.getItem(key).includes('Simulate provider rate limit'))")
        page.reload()
        expect(page.locator("#authOverlay")).to_be_hidden(timeout=30000)
        expect(composer).to_have_value(failed_prompt, timeout=30000)
        check("failed prompt survives reload in composer", True)

        # 3. Reload mid-turn restores the submitted prompt.
        expect(page.locator("#modelSelectorBtn")).to_contain_text(
            "Mock (smoke test)", timeout=30000)
        composer.fill("Interrupt this smoke reply")
        expect(page.locator("#sendBtn")).to_be_enabled(timeout=30000)
        page.locator("#sendBtn").click()
        expect(page.locator(
            '#messages [data-test-id="assistant-response"]')).to_contain_text(
                "Smoke test reply", timeout=30000)
        page.reload()
        expect(page.locator("#authOverlay")).to_be_hidden(timeout=30000)
        expect(composer).to_have_value("Interrupt this smoke reply", timeout=30000)
        check("reload mid-turn restores submitted prompt", True)

        # 4. Successful turn clears pending; reload stays empty.
        expect(page.locator("#modelSelectorBtn")).to_contain_text(
            "Mock (smoke test)", timeout=30000)
        composer.fill("Successful G-01 prompt")
        expect(page.locator("#sendBtn")).to_be_enabled(timeout=30000)
        page.locator("#sendBtn").click()
        expect(page.locator(
            '#messages [data-test-id="assistant-response"]')).to_contain_text(
                "Smoke test reply", timeout=30000)
        expect(page.locator("#stopBtn")).to_be_hidden(timeout=30000)
        expect(composer).to_have_value("")
        page.wait_for_function(
            "() => !Object.keys(localStorage).some(key => "
            "key.startsWith('sangam:chat-drafts:') && "
            "localStorage.getItem(key).includes('Successful G-01 prompt'))")
        page.reload()
        expect(page.locator("#authOverlay")).to_be_hidden(timeout=30000)
        expect(composer).to_have_value("", timeout=30000)
        check("successful turn clears pending draft", True)

        # Temporary text must never take the ordinary new-chat draft's slot.
        temporary = page.locator('#chatView [data-chat-field="chatTemporaryBtn"]')
        composer.fill("Regular draft")
        temporary.click()
        expect(temporary).to_have_attribute("aria-pressed", "true")
        expect(composer).to_have_value("")
        composer.fill("Private unsent text")
        temporary.click()
        expect(temporary).to_have_attribute("aria-pressed", "false")
        expect(composer).to_have_value("Regular draft")
        temporary.click()
        expect(temporary).to_have_attribute("aria-pressed", "true")
        composer.fill("Private unsent text")
        page.locator("#chatHistory .chat-item").first.click()
        expect(temporary).to_have_attribute("aria-pressed", "false")
        expect(composer).to_have_value("")
        composer.fill("Saved conversation draft")
        page.wait_for_function("""() => Object.keys(localStorage).some(key =>
            key.startsWith('sangam:chat-drafts:') &&
            localStorage.getItem(key).includes('Saved conversation draft'))""")
        snapshot = page.evaluate("JSON.stringify(localStorage)")
        check("history switch excludes temporary text", "Private unsent text" not in snapshot)
        page.locator("#newChatBtn").click()
        expect(composer).to_have_value("Regular draft")
        check("temporary toggle and history preserve regular draft", True)

        page.set_viewport_size({"width": 390, "height": 844})
        page.evaluate("async () => (await import('/js/core/state.js')).setSelectedModel(null)")
        composer.fill("Phone draft")
        page.locator("#sendBtn").click()
        expect(page.locator("#toastContainer")).to_contain_text("Your draft is saved in this browser")
        expect(composer).to_have_value("Phone draft")
        check("mobile no-model send keeps draft", True)

        page.evaluate("""() => {
            window.originalWrite = Storage.prototype.setItem;
            Storage.prototype.setItem = function(key, value) {
                if (key.startsWith('sangam:chat-drafts:')) throw new DOMException('Full', 'QuotaExceededError');
                return window.originalWrite.call(this, key, value);
            };
        }""")
        try:
            composer.fill("Storage full")
            page.locator("#sendBtn").click()
            expect(page.locator("#toastContainer")).to_contain_text("could not be saved")
            expect(composer).to_have_value("Storage full")
            check("storage failure keeps text and warns", True)
        finally:
            page.evaluate("() => { Storage.prototype.setItem = window.originalWrite; delete window.originalWrite; }")

        # 5. Explicit opt-out deletes recoverable text and stops preservation.
        page.evaluate(
            "async () => (await import('/js/features/chat/draft_recovery.js'))"
            ".setDraftRecoveryEnabled(false)")
        composer.fill("Opted out G-01 draft")
        page.locator("#sendBtn").click()
        expect(page.locator("#toastContainer")).to_contain_text("Draft recovery is off")
        expect(composer).to_have_value("Opted out G-01 draft")
        page.wait_for_timeout(400)
        stored = page.evaluate(
            "() => Object.keys(localStorage).some(key => "
            "key.startsWith('sangam:chat-drafts:') && "
            "localStorage.getItem(key).includes('Opted out G-01 draft'))")
        check("explicit opt-out stores no draft", stored is False)
        page.on("dialog", lambda dialog: dialog.accept())
        page.reload()
        expect(page.locator("#authOverlay")).to_be_hidden(timeout=30000)
        expect(composer).to_have_value("", timeout=30000)
        enabled = page.evaluate(
            "async () => (await import('/js/features/chat/draft_recovery.js'))"
            ".getDraftRecoveryPreference().enabled")
        check("explicit opt-out survives reload", enabled is False,
              f"enabled={enabled}")

        check("0 page errors", not page_errors, "; ".join(page_errors[:3]))
        browser.close()
    failed = [name for name, ok, _detail in CHECKS if not ok]
    print(f"{len(CHECKS) - len(failed)}/{len(CHECKS)} PASS")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
