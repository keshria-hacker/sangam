"""Standalone browser probe for batch P3-39 (pluggable graph enrichers).

Drives the P3-39 surfaces end to end in the REAL browser against a
fresh scratch DB with the mock provider (no live keys, no user data):

1. isolated source snapshot + fresh sqlite DB + mock provider;
2. a real code workspace on disk: ``a_core.py`` defines ``core`` and
   imports ``b_helper``; ``z_late.py`` defines ``late_caller`` calling
   ``core``; 55 filler files (2 functions each) push the symbol count
   past the Knowledge graph's 100-symbol display cap, so
   ``late_caller`` is a REAL neighbour the base graph does not show —
   the enricher must genuinely grow the graph, not re-list it;
3. a real stored memory-graph relation (Ada --wrote--> Notes) seeded
   in the probe DB, so the entity node exists in the graph;
4. open Knowledge > Graph with code included, click the ``core``
   symbol node, run "Show imports" from the Expand menu (a new
   ``file:b_helper.py`` node appears), run "Find callers" (a new
   ``code:z_late.py#late_caller`` node appears), then run "Related
   entities" on the Ada node (already in the graph — reported
   honestly, nothing duplicated);
5. 0 page errors throughout, no traceback in the backend log.

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_39_graph_enrichers.py
Screenshots + backend logs land in test-results/p3-39-probe/ (internal
verification only; nothing is sent anywhere).
"""
from __future__ import annotations

import functools
import json
import os
import re
import shutil
import socket
import sqlite3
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
ARTIFACTS = ROOT / "test-results" / "p3-39-probe"

BOOT = """
import faulthandler; faulthandler.enable()
import uvicorn; uvicorn.run('backend.main:app', host='127.0.0.1', port={port})
"""


def _api(backend_url, path, data=None, *, token=None, csrf=None,
         method=None, cookies=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if csrf:
        headers["X-CSRF-Token"] = csrf
    if cookies:
        headers["Cookie"] = cookies
    req = urllib.request.Request(
        backend_url + path,
        data=json.dumps(data).encode() if data is not None else None,
        headers=headers,
        method=method or ("POST" if data is not None else "GET"),
    )
    # A plain opener (no cookie jar): the browser owns the session
    # after login, and its cookies are passed explicitly via
    # ``cookies`` — a jar here would silently send the stale
    # pre-login session cookie and trip the CSRF check.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


def _browser_cookies(context) -> str:
    """The browser context's cookies as one Cookie header value."""
    return "; ".join(f"{c['name']}={c['value']}" for c in context.cookies())


class Backend:
    """The probe backend: start, graceful stop."""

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
            [sys.executable, "-u", "-c", BOOT.replace("{port}", str(self.port))],
            cwd=self.cwd, env=self.env,
            stdout=self.log_handle, stderr=subprocess.STDOUT)
        self.wait_ready()

    def wait_ready(self, timeout=120):
        backend_url = f"http://127.0.0.1:{self.port}"
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError(
                    f"backend exited {self.proc.returncode} during start")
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


def _seed_code_workspace(code_workspace: Path) -> None:
    """A real repo: core + helper + a late caller past the graph cap.

    Symbol order is file-sorted: a_core (core), b_helper (helper),
    then 55 filler files x 2 functions = 110, then z_late
    (late_caller) — 113 symbols total, so the Knowledge graph's
    first-100 display cap hides late_caller until an enricher
    fetches it.
    """
    (code_workspace / "a_core.py").write_text(
        "import b_helper\n\n\ndef core():\n    return b_helper.helper()\n",
        encoding="utf-8")
    (code_workspace / "b_helper.py").write_text(
        "def helper():\n    return 1\n", encoding="utf-8")
    for i in range(55):
        (code_workspace / f"f{i:02d}_fill.py").write_text(
            f"def fill_a_{i}():\n    return {i}\n\n\n"
            f"def fill_b_{i}():\n    return {i + 1}\n",
            encoding="utf-8")
    (code_workspace / "z_late.py").write_text(
        "import a_core\n\n\ndef late_caller():\n    return a_core.core()\n",
        encoding="utf-8")


def _seed_relation(db_path: Path, username: str) -> None:
    """One real stored memory-graph relation, via sqlite3 (the auth
    tokens are opaque, so the user id is read from the users table)."""
    conn = sqlite3.connect(str(db_path), timeout=10)
    try:
        row = conn.execute(
            "SELECT id FROM users WHERE username = ?", (username,)).fetchone()
        assert row, f"user {username} not in probe DB"
        user_id = row[0]
        conn.execute(
            "INSERT INTO memory_relations "
            "(id, user_id, subject, predicate, object, valid_from, "
            " valid_to, superseded_by, confidence, source_ref, provenance)"
            " VALUES (?, ?, 'Ada', 'wrote', 'Notes', "
            " '2026-01-01 00:00:00', NULL, NULL, 0.9, 'mem:1', 'extracted')",
            ("rel-probe-1", user_id))
        conn.commit()
    finally:
        conn.close()


def main() -> int:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sangam-p339-") as temporary:
        snapshot = Path(temporary)
        paths = subprocess.check_output(
            ["git", "ls-files", "-z", "mainfiles"], cwd=ROOT).decode().split("\0")
        new_paths = subprocess.check_output(
            ["git", "ls-files", "--others", "--exclude-standard", "-z",
             "mainfiles/frontend/js", "mainfiles/backend"],
            cwd=ROOT).decode().split("\0")
        paths.extend(p for p in new_paths if p.endswith((".py", ".js")))
        for relative in filter(None, dict.fromkeys(paths)):
            source = ROOT / relative
            if source.is_file():
                dest = snapshot / relative
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, dest)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(QuietHandler, directory=str(snapshot / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever, daemon=True).start()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        frontend_url = f"http://127.0.0.1:{frontend.server_port}"
        frontend_alias = f"http://localhost:{frontend.server_port}"
        backend_url = f"http://127.0.0.1:{port}"
        code_workspace = snapshot / "code-workspace"
        code_workspace.mkdir(parents=True)
        _seed_code_workspace(code_workspace)
        backend_cwd = snapshot / "backend-cwd"
        backend_cwd.mkdir()
        env = {k: v for k, v in os.environ.items() if k.upper() in {
            "PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "USERPROFILE",
            "APPDATA", "LOCALAPPDATA", "HOME"}}
        env.update(
            TEST_MODE="1", SANGAM_MOCK_PROVIDER="1", PYTHONUNBUFFERED="1",
            PYTHONPATH=str(snapshot / "mainfiles"),
            MASTER_KEY=Fernet.generate_key().decode(),
            DATABASE_URL=f"sqlite+aiosqlite:///{snapshot / 'sangam.db'}",
            ALLOWED_ORIGINS=json.dumps([frontend_url, frontend_alias]),
            FEATURE_MCP="false", FEATURE_LEARNING="true",
            OLLAMA_AUTO_START="false",
            VOICE_TTS_ENGINE="none", VOICE_STT_ENGINE="none",
            IMAGE_GEN_ENGINE="none",
            WORKSPACE_ROOT=str(code_workspace))
        backend = Backend(snapshot, port, env, backend_cwd)
        try:
            backend.start("backend.log")
            return _probe(frontend_url, backend_url, snapshot / "sangam.db")
        finally:
            backend.stop()
            frontend.shutdown()
            frontend.server_close()


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def copyfile(self, source, outputfile):
        with suppress(BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            super().copyfile(source, outputfile)


def _ensure_logged_in(page, frontend_url):
    try:
        page.locator("#authUsername").wait_for(state="visible", timeout=3000)
    except Exception:  # noqa: BLE001 — no login form; session restoring
        page.wait_for_selector("#authOverlay.hidden", state="attached", timeout=30000)
        expect(page.locator("#messageInput")).to_be_visible(timeout=30000)
        return
    page.locator("#authUsername").fill("p339probe")
    page.locator("#authPassword").fill("Probe-Test-Password-123")
    page.locator("#authSubmit").click()
    expect(page.locator("#authOverlay")).to_have_class(
        re.compile("hidden"), timeout=30000)
    expect(page.locator("#messageInput")).to_be_visible(timeout=30000)


def _open_tab(page, tab_id, visible_selector):
    page.evaluate(
        "async (t) => { const {openToolTab} = await import('/js/features/tabs/tabs.js');"
        " openToolTab(t); }", tab_id)
    expect(page.locator(visible_selector)).to_be_visible(timeout=15000)


def _click_node(page, node_id):
    """Click a graph node circle. ``force``: with 100+ nodes the
    force layout overlaps circles, so a hit-test click can land on
    a neighbour — the click still goes through the real handler."""
    page.locator(f".kn-node[data-node-id=\"{node_id}\"]").click(
        force=True, timeout=15000)


def _probe(frontend_url, backend_url, db_path) -> int:
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            context = browser.new_context(
                viewport={"width": 1280, "height": 900}, service_workers="block")
            page = context.new_page()
            page_errors: list[str] = []
            page.on("pageerror", lambda err: page_errors.append(str(err)))
            page.route("**/*", lambda route: route.continue_()
                       if route.request.url.startswith((frontend_url + "/", backend_url + "/"))
                       else route.abort())
            context.add_init_script(
                "if (window === window.top) localStorage.setItem('sangam-api-base', "
                f"{json.dumps(backend_url + '/api')});")
            status, auth = _api(backend_url, "/api/auth/register", {
                "username": "p339probe", "password": "Probe-Test-Password-123"})
            assert status in (200, 201), f"register failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page, frontend_url)
            # The browser now holds the live session: read its token
            # from localStorage instead of signing in again via the
            # API — a second sign-in would delete the browser's
            # session ("keep only the latest") and the Hub's own
            # fetches would 401.
            token = page.evaluate(
                "() => localStorage.getItem('sangam-access-token')")
            assert token, "browser login left no access token"
            csrf = next((c["value"] for c in context.cookies()
                         if c["name"] == "sangam_csrf"), None)
            assert csrf, "browser login left no CSRF cookie"
            cookies = _browser_cookies(context)

            # Seed the relation now (user row exists; the graph has
            # not loaded yet, so the entity node appears on first load).
            _seed_relation(db_path, "p339probe")

            # ---- Check 0: the registry lists all six enrichers ----
            print("CHECK 0: registry via the API")
            status, body = _api(
                backend_url, "/api/knowledge/graph/enrichers",
                token=token, csrf=csrf, cookies=cookies)
            assert status == 200, f"registry failed: {status} {body}"
            assert [e["id"] for e in body["enrichers"]] == [
                "file_imports", "file_dependents", "symbol_callers",
                "symbol_callees", "entity_related", "entity_web_sources"]
            print("  registry: 6 enrichers")

            # ---- Check 1: open the graph with code included ----
            print("CHECK 1: open Knowledge Graph with code included")
            _open_tab(page, "knowledge", "button[data-knsection='graph']")
            page.locator("#knIncludeCode").check()
            core = ".kn-node[data-node-id=\"code:a_core.py#core\"]"
            expect(page.locator(core)).to_be_visible(timeout=60000)
            # late_caller is past the 100-symbol display cap: it must
            # NOT be in the base graph.
            expect(page.locator(
                ".kn-node[data-node-id=\"code:z_late.py#late_caller\"]")
                ).to_have_count(0, timeout=5000)
            expect(page.locator(
                ".kn-node[data-node-id=\"ent:Ada\"]")).to_be_visible(timeout=15000)
            print("  base graph shows core + Ada, hides late_caller")

            # ---- Check 2: Expand menu on the core node ----
            print("CHECK 2: Expand menu on the core node")
            _click_node(page, "code:a_core.py#core")
            detail = page.locator("#knDetail")
            expect(detail).to_be_visible(timeout=15000)
            expect(detail.locator("h5", has_text="Expand")).to_be_visible(timeout=15000)
            for label in ("Show imports", "Find dependents",
                          "Find callers", "Find callees"):
                expect(detail.locator(
                    "[data-enricher]", has_text=label)).to_be_visible(timeout=5000)
            print("  Expand menu: 4 enrichers for a symbol node")

            # ---- Check 3: Show imports grows the graph ----
            print("CHECK 3: Show imports on core")
            detail.locator("[data-enricher=\"file_imports\"]").click()
            enrich_status = detail.locator("[data-kn-enrich-status]")
            expect(enrich_status).to_contain_text(
                "Added 1 node(s), 1 connection(s).", timeout=30000)
            expect(page.locator(
                ".kn-node[data-node-id=\"file:b_helper.py\"]")
                ).to_be_visible(timeout=15000)
            print("  file:b_helper.py node appeared")

            # ---- Check 4: Find callers grows the graph ----
            print("CHECK 4: Find callers on core")
            detail.locator("[data-enricher=\"symbol_callers\"]").click()
            expect(enrich_status).to_contain_text(
                "Added 1 node(s), 1 connection(s).", timeout=30000)
            expect(page.locator(
                ".kn-node[data-node-id=\"code:z_late.py#late_caller\"]")
                ).to_be_visible(timeout=15000)
            print("  code:z_late.py#late_caller node appeared")

            # ---- Check 5: entity enricher reports honestly ----
            print("CHECK 5: Related entities on Ada (already in graph)")
            _click_node(page, "ent:Ada")
            expect(detail.locator("h5", has_text="Expand")).to_be_visible(timeout=15000)
            expect(detail.locator(
                "[data-enricher=\"entity_related\"]")).to_be_visible(timeout=5000)
            expect(detail.locator(
                "[data-enricher=\"entity_web_sources\"]")).to_be_visible(timeout=5000)
            detail.locator("[data-enricher=\"entity_related\"]").click()
            expect(enrich_status).to_contain_text(
                "Already in the graph (1 neighbour(s) found).", timeout=30000)
            # No duplicate Notes node was added.
            expect(page.locator(
                ".kn-node[data-node-id=\"ent:Notes\"]")).to_have_count(1, timeout=5000)
            print("  no duplicate node; honest already-in-graph report")

            page.screenshot(path=str(ARTIFACTS / "graph-enrichers.png"))
            assert not page_errors, f"page errors: {page_errors}"
            log = (ARTIFACTS / "backend.log").read_text(encoding="utf-8")
            assert "Traceback" not in log, "backend log contains a traceback"
            print("PASS: all P3-39 probe checks passed")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
