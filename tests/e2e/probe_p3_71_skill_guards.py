"""Standalone browser probe for Phase D P3-71 (#91 mechanisms).

No UI surface was built or changed in this batch (assertions,
versioned saves and worst-case cost refusal are executor/API
behaviour), so this probe is the regression drive: real Chromium,
fresh scratch DB, mock provider —

1. register + open Library → Skills, tab renders;
2. POST /api/skills/drafts/save twice (changed body, with a declared
   assertion) — the second save is a versioned save: the draft dir
   gains .skill-history with the archived first SKILL.md + a
   2-entry changelog, and the checks report assertions passed;
3. install the draft, GET /api/skills/{name}/changelog answers;
4. a global token budget far below one step's worst case refuses a
   code-agent run with 429 worst-case BEFORE the provider (spent=0);
5. 0 page errors throughout.

Run: .venv-linux/bin/python -u tests/e2e/probe_p3_71_skill_guards.py
Artifacts in test-results/p3-71-probe/ (internal only).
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
ARTIFACTS = ROOT / "test-results" / "p3-71-probe"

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
    with tempfile.TemporaryDirectory(prefix="sangam-p371-") as temporary:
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
            if route.request.url.startswith(
                (frontend_url + "/", backend_url + "/"))
            else route.abort()))
        context.add_init_script(
            "if (window === window.top) localStorage.setItem("
            f"'sangam-api-base', {json.dumps(backend_url + '/api')});")
        status, _reg = _api(backend_url, "/api/auth/register", {
            "username": "p371probe", "password": "Probe-Test-Password-123"})
        check("api register", status in (200, 201), f"status={status}")
        page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
        try:
            page.locator("#authUsername").wait_for(state="visible", timeout=5000)
            page.locator("#authUsername").fill("p371probe")
            page.locator("#authPassword").fill("Probe-Test-Password-123")
            page.locator("#authSubmit").click()
        except Exception:  # noqa: BLE001 — session may already exist
            pass
        expect(page.locator("#authOverlay")).to_have_class(
            re.compile("hidden"), timeout=30000)
        expect(page.locator("#messageInput")).to_be_visible(timeout=30000)
        check("register + app shell", True)

        page.evaluate(
            "async () => { const {openToolTab} = await import("
            "'/js/features/tabs/tabs.js'); openToolTab('library.skills'); }")
        expect(page.locator("#libStackDetectBtn")).to_be_visible(timeout=15000)
        check("library skills tab renders", True)
        page.screenshot(path=str(ARTIFACTS / "library-skills.png"))

        status, auth = _api(backend_url, "/api/auth/login", {
            "username": "p371probe", "password": "Probe-Test-Password-123"})
        token, csrf = auth.get("access_token"), auth.get("csrf_token")
        check("api login", status == 200 and bool(token), f"status={status}")

        draft = {"name": "p371-guarded", "description": "guarded draft",
                 "body": "# V1\nDo the thing.",
                 "assertions": ["param:topic non-empty"]}
        status, first = _api(backend_url, "/api/skills/drafts/save", draft,
                             token, csrf)
        check("draft save v1", status == 200, f"status={status}")
        checks = {c["check"]: c["status"]
                  for c in first.get("checks", {}).get("checks", [])}
        check("assertions check passed", checks.get("assertions") == "passed",
              str(checks.get("assertions")))
        draft["body"] = "# V2\nDo the thing carefully."
        status, _second = _api(backend_url, "/api/skills/drafts/save", draft,
                               token, csrf)
        check("draft save v2", status == 200, f"status={status}")
        draft_dir = (snapshot / "mainfiles" / "config" / "skill-drafts"
                     / "p371-guarded")
        changelog = draft_dir / ".skill-history" / "changelog.jsonl"
        entries = ([json.loads(line) for line in
                    changelog.read_text(encoding="utf-8").splitlines() if line]
                   if changelog.is_file() else [])
        check("versioned save changelog", len(entries) == 2,
              f"entries={len(entries)}")
        archive = (draft_dir / ".skill-history" / entries[1]["archive"]
                   if len(entries) == 2 else None)
        check("prior version archived",
              bool(archive and archive.is_file()
                   and "# V1" in archive.read_text(encoding="utf-8")))

        status, installed = _api(
            backend_url, "/api/skills/install",
            {"source": str(draft_dir), "version": "1.0.0"}, token, csrf)
        check("install draft", status == 200, f"status={status} {installed}")
        status, log = _api(backend_url, "/api/skills/p371-guarded/changelog",
                           token=token)
        check("changelog route", status == 200 and log.get("count") == 2,
              f"status={status} count={log.get('count')}")

        status, _budget = _api(backend_url, "/api/run-budgets",
                               {"scope": "global", "token_cap": 100},
                               token, csrf)
        check("budget created", status == 201, f"status={status}")
        status, refused = _api(backend_url, "/api/code-agent/run",
                               {"task": "do a thing",
                                "model": "mock::smoke-test"}, token, csrf)
        check("worst-case refusal 429 before provider",
              status == 429 and "worst-case" in str(refused.get("detail", "")),
              f"status={status} detail={refused.get('detail')}")

        check("0 page errors", not page_errors, "; ".join(page_errors[:3]))
        browser.close()
    failed = [c for c in CHECKS if not c[1]]
    print(f"PROBE {len(CHECKS) - len(failed)}/{len(CHECKS)} PASS, "
          f"{len(page_errors)} page errors")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
