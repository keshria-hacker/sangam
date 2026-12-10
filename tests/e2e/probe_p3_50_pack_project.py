"""Standalone browser probe for batch P3-50 (Pack project, repomix #67).

Drives the P3-50 surfaces end to end in the REAL browser against a fresh
scratch DB with the mock provider (no live keys, no user data):

1. isolated source snapshot + fresh sqlite DB + mock provider;
2. create a project in the UI and upload two files through the Projects
   workspace; Pack project preview shows the file count and token counts
   and lists the explicit part ("Part 1 of 1");
3. Download part 1: the downloaded file is the Markdown pack (header,
   file tree, per-file contents, total tokens);
4. secret case: uploading a file with a fake OpenAI key makes the preview
   refuse the pack and NAME the file ("Pack refused … files/config.py");
   "Pack anyway (redact secrets)" retries with the secret redacted;
5. removing the secret file and previewing again succeeds strict; "Copy
   to chat" creates a new chat whose first message carries the pack —
   verified in the opened chat AND by reading the chat export back over
   the API (pack text present, fake key absent).

The planted key below is FAKE (correct shape, invented content).

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_50_pack_project.py
Screenshots + backend logs land in test-results/p3-50-probe/ (internal
verification only; nothing is sent anywhere).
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
ARTIFACTS = ROOT / "test-results" / "p3-50-probe"

# Fake secret — correct shape, invented content, never a real credential.
FAKE_OPENAI_KEY = "sk-" + "P350PROBEFAKEKEY00000"

APP_PY = "def main():\n    print('hello pack')\n\n\nif __name__ == '__main__':\n    main()\n"
NOTES_MD = "# Probe notes\n\nPack this project for the model.\n"
CONFIG_PY = f'OPENAI_API_KEY = "{FAKE_OPENAI_KEY}"\n'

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


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def copyfile(self, source, outputfile):
        with suppress(BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            super().copyfile(source, outputfile)


def _api(backend_url, path, data=None, token=None):
    req = urllib.request.Request(
        backend_url + path,
        data=json.dumps(data).encode() if data is not None else None,
        headers={
            "Content-Type": "application/json",
            **({"Authorization": f"Bearer {token}"} if token else {}),
        },
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=30) as resp:
        return resp.status, json.loads(resp.read() or b"{}")


class Backend:
    def __init__(self, snapshot, port, env, backend_cwd):
        self.snapshot = snapshot
        self.port = port
        self.env = env
        self.cwd = backend_cwd
        self.proc = None
        self.log_handle = None

    def start(self, log_name):
        self.log_handle = (ARTIFACTS / log_name).open("w", encoding="utf-8")
        self.proc = subprocess.Popen(
            [sys.executable, "-u", "-c", BOOT.format(port=self.port)],
            cwd=self.cwd,
            env=self.env,
            stdout=self.log_handle,
            stderr=subprocess.STDOUT,
        )
        self.wait_ready()

    def wait_ready(self, timeout=120):
        backend_url = f"http://127.0.0.1:{self.port}"
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError(f"backend exited {self.proc.returncode} during start")
            try:
                with opener.open(backend_url + "/api/health", timeout=1) as resp:
                    if resp.status == 200:
                        return
            except (OSError, urllib.error.URLError):
                time.sleep(0.5)
        raise RuntimeError("backend startup timed out")

    def stop(self):
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=10)
        self.proc = None
        if self.log_handle is not None:
            self.log_handle.close()
            self.log_handle = None


def api_get(page, path):
    return page.evaluate(
        "async (p) => { const {apiGet} = await import('/js/shared/http.js');"
        " return await (await apiGet(p)).json(); }",
        path,
    )


def wait_until(desc, fn, timeout=60, interval=0.5):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        try:
            value = fn()
        except Exception as exc:  # noqa: BLE001 — poll until timeout
            last = exc
            value = None
        if value:
            return value
        time.sleep(interval)
    raise AssertionError(
        f"timed out waiting for: {desc}" + (f" (last error: {last})" if last else "")
    )


def main() -> int:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sangam-p350-") as temporary:
        snapshot = Path(temporary)
        paths = (
            subprocess.check_output(["git", "ls-files", "-z", "mainfiles"], cwd=ROOT)
            .decode()
            .split("\0")
        )
        new_paths = (
            subprocess.check_output(
                [
                    "git",
                    "ls-files",
                    "--others",
                    "--exclude-standard",
                    "-z",
                    "mainfiles/frontend/js",
                    "mainfiles/backend",
                ],
                cwd=ROOT,
            )
            .decode()
            .split("\0")
        )
        paths.extend(p for p in new_paths if p.endswith((".py", ".js")))
        for relative in filter(None, dict.fromkeys(paths)):
            source = ROOT / relative
            if source.is_file():
                dest = snapshot / relative
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, dest)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(QuietHandler, directory=str(snapshot / "mainfiles/frontend")),
        )
        threading.Thread(target=frontend.serve_forever, daemon=True).start()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        frontend_url = f"http://127.0.0.1:{frontend.server_port}"
        frontend_alias = f"http://localhost:{frontend.server_port}"
        backend_url = f"http://127.0.0.1:{port}"
        code_workspace = snapshot / "code-workspace"
        code_workspace.mkdir()
        backend_cwd = snapshot / "backend-cwd"
        backend_cwd.mkdir()
        env = {
            k: v
            for k, v in os.environ.items()
            if k.upper()
            in {
                "PATH",
                "SYSTEMROOT",
                "WINDIR",
                "TEMP",
                "TMP",
                "USERPROFILE",
                "APPDATA",
                "LOCALAPPDATA",
                "HOME",
            }
        }
        env.update(
            TEST_MODE="1",
            SANGAM_MOCK_PROVIDER="1",
            PYTHONUNBUFFERED="1",
            PYTHONPATH=str(snapshot / "mainfiles"),
            MASTER_KEY=Fernet.generate_key().decode(),
            DATABASE_URL=f"sqlite+aiosqlite:///{snapshot / 'probe.db'}",
            ALLOWED_ORIGINS=json.dumps([frontend_url, frontend_alias]),
            FEATURE_MCP="false",
            FEATURE_LEARNING="true",
            OLLAMA_AUTO_START="false",
            VOICE_TTS_ENGINE="none",
            VOICE_STT_ENGINE="none",
            IMAGE_GEN_ENGINE="none",
            WORKSPACE_ROOT=str(code_workspace),
        )
        backend = Backend(snapshot, port, env, backend_cwd)
        try:
            backend.start("backend.log")
            return _probe(frontend_url, backend_url, backend, Path(temporary))
        finally:
            backend.stop()
            frontend.shutdown()
            frontend.server_close()


def _ensure_logged_in(page, frontend_url):
    try:
        page.locator("#authUsername").wait_for(state="visible", timeout=3000)
    except Exception:  # noqa: BLE001 — no login form; session restoring
        page.wait_for_selector("#authOverlay.hidden", state="attached", timeout=30000)
        expect(page.locator("#messageInput")).to_be_visible(timeout=30000)
        return
    page.locator("#authUsername").fill("p350probe")
    page.locator("#authPassword").fill("Probe-Test-Password-123")
    page.locator("#authSubmit").click()
    expect(page.locator("#authOverlay")).to_have_class(re.compile("hidden"), timeout=30000)
    expect(page.locator("#messageInput")).to_be_visible(timeout=30000)


def _open_tab(page, tab_id, visible_selector):
    page.evaluate(
        "async (t) => { const {openToolTab} = await import('/js/features/tabs/tabs.js');"
        " openToolTab(t); }",
        tab_id,
    )
    expect(page.locator(visible_selector)).to_be_visible(timeout=15000)


def _probe(frontend_url, backend_url, backend, temporary) -> int:
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            context = browser.new_context(
                viewport={"width": 1280, "height": 900},
                service_workers="block",
                accept_downloads=True,
            )
            page = context.new_page()
            page_errors: list[str] = []
            page.on("pageerror", lambda err: page_errors.append(str(err)))
            page.route(
                "**/*",
                lambda route: (
                    route.continue_()
                    if route.request.url.startswith((frontend_url + "/", backend_url + "/"))
                    else route.abort()
                ),
            )
            context.add_init_script(
                "if (window === window.top) localStorage.setItem('sangam-api-base', "
                f"{json.dumps(backend_url + '/api')});"
            )
            status, _ = _api(
                backend_url,
                "/api/auth/register",
                {"username": "p350probe", "password": "Probe-Test-Password-123"},
            )
            assert status in (200, 201), f"register failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page, frontend_url)

            # Seed files for the UI upload form.
            seed = temporary / "seed"
            seed.mkdir()
            app_py = seed / "app.py"
            app_py.write_text(APP_PY, encoding="utf-8")
            notes_md = seed / "notes.md"
            notes_md.write_text(NOTES_MD, encoding="utf-8")
            config_py = seed / "config.py"
            config_py.write_text(CONFIG_PY, encoding="utf-8")

            # ============ Check 1: create a project, set its default model
            print("CHECK 1: create project 'Probe Pack' in the UI, set mock default model")
            _open_tab(page, "knowledge.projects", "section.library h2")
            editor = page.locator("[data-project-editor]")
            expect(editor).to_be_visible(timeout=15000)
            editor.locator("input").first.fill("Probe Pack")
            editor.locator("button[type='submit']").click()
            members = page.locator("[data-project-members]")
            expect(members).to_be_visible(timeout=30000)
            print("  project created; members section shown")
            model_select = page.locator("[data-project-model]")
            wait_until(
                "mock model option in the project model select",
                lambda: (
                    "mock::smoke-test"
                    in model_select.locator("option").evaluate_all("els => els.map(e => e.value)")
                    or None
                ),
                timeout=60,
            )
            model_select.select_option("mock::smoke-test")
            editor.locator("button[type='submit']").click()
            wait_until(
                "project save settled (controls re-enabled after the PUT)",
                lambda: (
                    model_select.input_value() == "mock::smoke-test"
                    and not editor.locator("button[type='submit']").is_disabled()
                    or None
                ),
                timeout=30,
            )
            print("  default model is mock::smoke-test")

            # ============ Check 2: upload two files, pack preview shows counts + parts
            print("CHECK 2: upload app.py + notes.md, pack preview shows counts and parts")
            upload = members.locator("[data-project-upload]")
            for path in (app_py, notes_md):
                upload.locator("input[type='file']").set_input_files(str(path))
                upload.locator("button[type='submit']").click()
                expect(upload.locator("[role='status']")).to_contain_text(
                    "File uploaded and linked.", timeout=30000
                )
            files_list = members.locator("[data-files]")
            expect(files_list).to_contain_text("app.py", timeout=30000)
            expect(files_list).to_contain_text("notes.md", timeout=30000)
            print("  both files linked to the project")
            pack_status = members.locator("[data-pack-status]")
            members.locator("[data-pack-preview]").click()
            expect(pack_status).to_contain_text("2 files", timeout=30000)
            expect(pack_status).to_contain_text("tokens", timeout=30000)
            parts = members.locator("[data-pack-parts]")
            expect(parts).to_be_visible(timeout=15000)
            expect(parts).to_contain_text("Part 1 of 1", timeout=15000)
            expect(members.locator("[data-pack-to-chat]")).to_be_visible(timeout=15000)
            print(f"  preview: {pack_status.inner_text()}")

            # ============ Check 3: download part 1 — the Markdown pack
            print("CHECK 3: Download part 1 is the Markdown pack")
            with page.expect_download(timeout=30000) as dl_info:
                parts.locator("button", has_text="Download part 1").click()
            packed = Path(dl_info.value.path()).read_text(encoding="utf-8")
            assert packed.startswith("# Pack project — Probe Pack"), packed[:120]
            assert "files/app.py" in packed and "def main" in packed
            assert "files/notes.md" in packed and "Pack this project" in packed
            assert "Total tokens:" in packed
            assert FAKE_OPENAI_KEY not in packed
            print(f"  pack download OK ({len(packed)} chars)")

            # ============ Check 4: secret file refuses the pack, by name
            print("CHECK 4: secret file refuses the pack with a named failure")
            upload.locator("input[type='file']").set_input_files(str(config_py))
            upload.locator("button[type='submit']").click()
            expect(upload.locator("[role='status']")).to_contain_text(
                "File uploaded and linked.", timeout=30000
            )
            expect(files_list).to_contain_text("config.py", timeout=30000)
            members.locator("[data-pack-preview]").click()
            expect(pack_status).to_contain_text("Pack refused", timeout=30000)
            expect(pack_status).to_contain_text("files/config.py", timeout=30000)
            redact = members.locator("[data-pack-redacted]")
            expect(redact).to_be_visible(timeout=15000)
            print(f"  refusal: {pack_status.inner_text()}")
            redact.click()
            expect(pack_status).to_contain_text("redacted", timeout=30000)
            expect(pack_status).to_contain_text("3 files", timeout=30000)
            expect(parts).to_be_visible(timeout=15000)
            print("  redact retry packs 3 files with the secret redacted")

            # ============ Check 5: remove the secret file, copy to chat
            print("CHECK 5: remove config.py, then Copy to chat carries the pack")
            knowledge_list = members.locator("[data-knowledge-list]")
            knowledge_list.locator("button", has_text="Remove config.py").click()
            wait_until(
                "config.py unlinked from the project",
                lambda: "config.py" not in files_list.inner_text() or None,
                timeout=30,
            )
            members.locator("[data-pack-preview]").click()
            expect(pack_status).to_contain_text("2 files", timeout=30000)
            members.locator("[data-pack-to-chat]").click()
            expect(pack_status).to_contain_text(
                "New chat created with the pack as context", timeout=30000
            )
            print(f"  {pack_status.inner_text()}")
            expect(page.locator("text=Project pack — Probe Pack")).to_be_visible(timeout=30000)
            page.screenshot(path=str(ARTIFACTS / "pack-in-chat.png"))
            projects = api_get(page, "/projects")["projects"]
            project_id = next(p["id"] for p in projects if p["name"] == "Probe Pack")
            chats = api_get(page, f"/chats?project_id={project_id}")
            assert len(chats) == 1, f"expected 1 project chat, got {chats}"
            chat_id = chats[0]["id"]
            export = page.evaluate(
                "async (p) => { const {apiGet} = await import('/js/shared/http.js');"
                " return await (await apiGet(p)).text(); }",
                f"/chats/{chat_id}/export?format=json",
            )
            assert "files/app.py" in export, export[:300]
            assert "Use the packed project below as context" in export
            assert FAKE_OPENAI_KEY not in export
            print("  new chat carries the pack as context (verified in chat + export)")

            assert not page_errors, f"page errors: {page_errors}"
            print("PASS: all P3-50 probe checks passed")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
