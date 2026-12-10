"""Standalone browser probe for batch P3-23 (SVG isometric explainer figures,
reference #89 wheresryan22/anatomy, ADAPT, SVG-only).

Drives the P3-23 surfaces end to end in the REAL browser against a fresh
scratch DB with the mock provider (no live keys, no user data):

1. isolated source snapshot + fresh sqlite DB + mock provider;
2. /api/figures/examples lists the pin-tumbler-lock example and the
   example endpoint serves a model whose backend audit is valid;
3. the JS expression evaluator and iso projection in the browser agree
   with the Python implementations (same conformance cases);
4. a figure artifact created via the API opens in the Create hub and
   renders: framed card, title, hint, 19 part groups in back-to-front
   DOM order, live readout "1/4" / BLOCKED / MISS at the default state;
5. keyboard interaction visibly moves parts and updates the readout
   (ArrowRight + ArrowUp x3 -> "2/4"; solving all four cuts -> "4/4",
   plug TURNS, cache HIT, plug group rotated);
6. pointer interaction: clicking a pin stack selects its control and a
   vertical drag changes its cut (readout moves 4/4 -> 3/4);
7. dark theme: switching data-theme re-tints the part faces (fills
   change), and switching back restores the light fills; 0 page errors;
8. /figure slash command inserts the figure-mode scaffold into the
   composer;
9. a fenced ```figure block in rendered markdown enhances inline into
   an interactive figure with a Save button (the model-emission path).

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_23_isometric_figures.py
Screenshots + backend logs land in test-results/p3-23-probe/ (internal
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
import urllib.parse
import urllib.request
from contextlib import suppress
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from cryptography.fernet import Fernet
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
ARTIFACTS = ROOT / "test-results" / "p3-23-probe"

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

# Same cases as the Python evaluator tests — the two implementations
# must agree exactly (D-P323-6: one model, two renderers).
EXPR_CASES = [
    ("1 + 2 * 3", {}, 7),
    ("(1 + 2) * 3", {}, 9),
    ("10 % 3", {}, 1),
    ("-5 + 12", {}, 7),
    ("min(3, 1, 2)", {}, 1),
    ("max(3, 1, 2)", {}, 3),
    ("abs(2 - 5)", {}, 3),
    ("(cut_1==code_1)+(cut_2==code_2)", {"cut_1": 2, "cut_2": 1, "code_1": 2, "code_2": 2}, 1),
    ("pins==4", {"pins": 4}, True),
    ("pins==4", {"pins": 3}, False),
    ("a < b", {"a": 1, "b": 2}, True),
    ("a >= b", {"a": 2, "b": 2}, True),
]

# (x, y, z) -> expected (sx, sy) at FIGURE_SCALE 16, computed from the
# documented projection: sx=(x-y)*cos30*16, sy=(x+y)*0.5*16 - z*16.
PROJECTION_CASES = [
    ((0, 0, 0), (0.0, 0.0)),
    ((1, 0, 0), (13.856406460551018, 8.0)),
    ((0, 1, 0), (-13.856406460551018, 8.0)),
    ((0, 0, 1), (0.0, -16.0)),
    ((12, 6, 9), (83.13843876330611, 0.0)),
    ((1.5, 5, -1), (-48.49742261192856, 68.0)),
]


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
    with tempfile.TemporaryDirectory(prefix="sangam-p323-") as temporary:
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
            DATABASE_URL=f"sqlite+aiosqlite:///{snapshot}/probe.db",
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
            return _probe(frontend_url, backend_url, backend)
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
    page.locator("#authUsername").fill("p323probe")
    page.locator("#authPassword").fill("Probe-Test-Password-123")
    page.locator("#authSubmit").click()
    expect(page.locator("#authOverlay")).to_have_class(re.compile("hidden"), timeout=30000)
    expect(page.locator("#messageInput")).to_be_visible(timeout=30000)


def api_get(page, path):
    """GET through the browser's own session (the form login deletes any
    earlier API token — _create_session keeps only the latest)."""
    return page.evaluate(
        "async (p) => { const {apiGet} = await import('/js/shared/http.js');"
        " return await (await apiGet(p)).json(); }",
        path,
    )


def api_post(page, path, data):
    return page.evaluate(
        "async ([p, d]) => { const {apiPost} = await import('/js/shared/http.js');"
        " return await (await apiPost(p, d)).json(); }",
        [path, data],
    )


def _probe(frontend_url, backend_url, backend) -> int:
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
            status, _auth = _api(
                backend_url,
                "/api/auth/register",
                {"username": "p323probe", "password": "Probe-Test-Password-123"},
            )
            assert status in (200, 201), f"register failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page, frontend_url)

            # ============ Check 1: examples API + backend audit
            print("CHECK 1: examples API serves the lock with a valid audit")
            index = api_get(page, "/figures/examples")
            assert index["examples"] == [{
                "slug": "pin-tumbler-lock",
                "title": "Pin-tumbler lock — a cache key",
                "concept": "A cache key that skips work when nothing changed",
            }], index
            example = api_get(page, "/figures/examples/pin-tumbler-lock")
            assert example["audit"]["valid"] is True, example["audit"]
            assert example["audit"]["checks"]["samples"] == 256
            model = example["model"]
            print(f"  example valid: {len(model['parts'])} parts, "
                  f"{example['audit']['checks']['pairs_checked']} pair checks")

            # ============ Check 2: JS evaluator + projection agree with Python
            print("CHECK 2: JS evaluator and projection match the Python implementations")
            js_results = page.evaluate(
                """async ([cases, projections]) => {
                  const mod = await import('/js/shared/figure_artifact.js');
                  const exprOut = cases.map(([expr, env, expected]) => {
                    let got;
                    try { got = mod.evaluateFigureExpr(expr, env); }
                    catch (e) { got = 'ERROR:' + e.message; }
                    return [expr, got === expected, got];
                  });
                  const projOut = projections.map(([[x, y, z], [ex, ey]]) => {
                    const [sx, sy] = mod.projectIso(x, y, z);
                    return [[x, y, z], Math.abs(sx - ex) < 1e-9 && Math.abs(sy - ey) < 1e-9];
                  });
                  return {exprOut, projOut};
                }""",
                [EXPR_CASES, PROJECTION_CASES],
            )
            bad_expr = [r for r in js_results["exprOut"] if not r[1]]
            assert not bad_expr, f"JS evaluator disagrees: {bad_expr}"
            bad_proj = [r for r in js_results["projOut"] if not r[1]]
            assert not bad_proj, f"JS projection disagrees: {bad_proj}"
            print(f"  {len(EXPR_CASES)} expr cases + {len(PROJECTION_CASES)} projection cases agree")

            # ============ Check 3: figure artifact renders in the Create hub
            print("CHECK 3: figure artifact opens in the Create hub and renders")
            created = api_post(page, "/artifacts", {
                "title": "Pin-tumbler lock — a cache key", "type": "figure",
                "content": json.dumps(model, ensure_ascii=False),
            })
            assert created.get("id"), created
            artifact_id = created["id"]
            page.evaluate(
                """async (id) => {
                  const {openArtifactWorkspace} = await import('/js/features/tabs/tabs.js');
                  openArtifactWorkspace(id);
                }""",
                artifact_id,
            )
            expect(page.locator("#cePreview .figure-svg")).to_be_visible(timeout=30000)
            figure = page.locator("#cePreview .figure-card")
            expect(figure.locator(".figure-title")).to_have_text(
                "Pin-tumbler lock — a cache key", timeout=15000)
            expect(figure.locator(".figure-hint")).to_contain_text("Click a pin stack")
            parts = figure.locator(".figure-part")
            expect(parts).to_have_count(19, timeout=15000)
            # Back-to-front paint order: DOM order is non-decreasing depth.
            depths = figure.locator(".figure-part").evaluate_all(
                "els => els.map(e => Number(e.dataset.depth))")
            assert depths == sorted(depths), f"parts out of paint order: {depths}"
            # Every part has three shaded faces with fills.
            fills = figure.locator(".figure-face").evaluate_all(
                "els => els.map(e => e.getAttribute('fill'))")
            assert len(fills) == 19 * 3, f"faces: {len(fills)}"
            assert all(f and f.startswith("rgb(") for f in fills), fills[:6]
            # Default state readouts come from the model: 1/4, BLOCKED, MISS.
            expect(figure.locator('dd[data-readout-id="pins"]')).to_have_text("1/4")
            expect(figure.locator('dd[data-readout-id="plug"]')).to_have_text(
                "BLOCKED — held by pins")
            expect(figure.locator('dd[data-readout-id="cache"]')).to_have_text(
                "MISS — work runs")
            page.screenshot(path=str(ARTIFACTS / "figure-light.png"))
            # Labels are annotations painted after every part: all 7 must
            # be topmost at their own centre (a part in front must not
            # cover one — the pre-fix renderer hid Plug/Key/Pin 1-4).
            label_check = figure.evaluate(
                """() => {
                  const labels = [...document.querySelectorAll('#cePreview .figure-label')];
                  const covered = [];
                  for (const label of labels) {
                    const rect = label.getBoundingClientRect();
                    const el = document.elementFromPoint(
                      rect.x + rect.width / 2, rect.y + rect.height / 2);
                    if (el !== label) covered.push(label.textContent);
                  }
                  return { count: labels.length, covered };
                }""")
            assert label_check["count"] == 7, \
                f"expected 7 part labels, got {label_check['count']}"
            assert not label_check["covered"], \
                f"labels covered by a part in front: {label_check['covered']}"
            print("  19 parts, paint order OK, default readout 1/4 BLOCKED MISS, 7 labels on top")

            # ============ Check 4: keyboard moves parts + updates readout
            print("CHECK 4: keyboard interaction moves parts and updates the readout")
            stage = figure.locator(".figure-stage")
            keypin2_before = figure.locator(
                '[data-part-id="keypin_2"] .figure-face-top').get_attribute("points")
            stage.focus(timeout=10000)  # focus the figure for keyboard control
            page.keyboard.press("ArrowRight")  # select chamber 2
            selected = figure.evaluate(
                "el => el.closest('.figure-host')._figure.getSelected()")
            assert selected == "cut_2", f"selected: {selected}"
            for _ in range(3):
                page.keyboard.press("ArrowUp")  # cut_2: 1 -> 4 (the code)
            expect(figure.locator('dd[data-readout-id="pins"]')).to_have_text("2/4", timeout=10000)
            wait_until(
                "keypin_2 polygon to move",
                lambda: figure.locator(
                    '[data-part-id="keypin_2"] .figure-face-top').get_attribute("points")
                    != keypin2_before,
                timeout=10,
            )
            print("  ArrowRight + ArrowUp x3: readout 1/4 -> 2/4, keypin_2 moved")

            # Solve the lock: cut_1 1->2, cut_4 1->3 (cut_3 is already 1).
            page.keyboard.press("ArrowLeft")  # select chamber 1
            page.keyboard.press("ArrowUp")    # cut_1: 1 -> 2
            expect(figure.locator('dd[data-readout-id="pins"]')).to_have_text("3/4", timeout=10000)
            page.keyboard.press("ArrowRight")
            page.keyboard.press("ArrowRight")
            page.keyboard.press("ArrowRight")  # select chamber 4
            page.keyboard.press("ArrowUp")
            page.keyboard.press("ArrowUp")    # cut_4: 1 -> 3
            expect(figure.locator('dd[data-readout-id="pins"]')).to_have_text("4/4", timeout=10000)
            expect(figure.locator('dd[data-readout-id="plug"]')).to_have_text(
                "TURNS — free to rotate", timeout=10000)
            expect(figure.locator('dd[data-readout-id="cache"]')).to_have_text(
                "HIT — work skipped", timeout=10000)
            plug = figure.locator('[data-part-id="plug"]')
            assert "figure-turns" in (plug.get_attribute("class") or ""), "plug did not turn"
            transform = plug.evaluate("el => getComputedStyle(el).transform")
            assert transform and transform != "none", f"plug transform: {transform!r}"
            page.screenshot(path=str(ARTIFACTS / "figure-solved.png"))
            print("  solved: 4/4 TURNS HIT, plug rotated")

            # ============ Check 5: pointer click + drag changes a cut
            print("CHECK 5: pointer click selects a chamber, drag changes its cut")
            box = figure.locator('[data-part-id="keypin_1"]').bounding_box(timeout=10000)
            assert box, "keypin_1 has no bounding box"
            cx, cy = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
            page.mouse.move(cx, cy)
            page.mouse.down()
            page.mouse.move(cx, cy - 48, steps=8)  # drag up ~2 steps
            page.mouse.up()
            expect(figure.locator('dd[data-readout-id="pins"]')).to_have_text("3/4", timeout=10000)
            selected = figure.evaluate(
                "el => el.closest('.figure-host')._figure.getSelected()")
            assert selected == "cut_1", f"selected after click: {selected}"
            print("  drag on keypin_1: cut_1 2 -> 4, readout 4/4 -> 3/4")

            # ============ Check 6: theme switch re-tints the faces
            # The app may start in either theme, so switch to the
            # opposite one and back, asserting the fills change each way.
            print("CHECK 6: theme switch re-tints the figure, switching back restores it")
            start_theme = page.evaluate(
                "document.documentElement.getAttribute('data-theme')")
            other_theme = "light" if start_theme == "dark" else "dark"
            start_fill = figure.locator(
                '[data-part-id="body"] .figure-face-top').get_attribute("fill")
            page.evaluate(
                f"document.documentElement.setAttribute('data-theme', '{other_theme}')")
            wait_until(
                f"body face fill to change in {other_theme} theme",
                lambda: figure.locator(
                    '[data-part-id="body"] .figure-face-top').get_attribute("fill") != start_fill,
                timeout=10,
            )
            other_fill = figure.locator(
                '[data-part-id="body"] .figure-face-top').get_attribute("fill")
            assert other_fill != start_fill, "theme switch did not re-tint the faces"
            expect(figure.locator(".figure-svg")).to_be_visible(timeout=10000)
            page.screenshot(path=str(ARTIFACTS / f"figure-{other_theme}.png"))
            page.evaluate(
                f"document.documentElement.setAttribute('data-theme', '{start_theme}')")
            wait_until(
                "body face fill to restore in the starting theme",
                lambda: figure.locator(
                    '[data-part-id="body"] .figure-face-top').get_attribute("fill") == start_fill,
                timeout=10,
            )
            print(f"  fills: {start_theme} {start_fill} -> {other_theme} {other_fill} -> {start_theme} again")

            # ============ Check 7: /figure slash command inserts the scaffold
            print("CHECK 7: /figure slash command inserts the figure-mode scaffold")
            # The artifact workspace tab is active; switch back to Chat first.
            page.locator('#mainTab').click(timeout=10000)
            composer = page.locator("#messageInput")
            expect(composer).to_be_visible(timeout=15000)
            composer.click(timeout=10000)
            composer.fill("/figure")
            menu_item = page.locator('.slash-item[data-cmd="figure"]')
            expect(menu_item).to_be_visible(timeout=15000)
            expect(menu_item).to_contain_text("Explain as a figure")
            menu_item.click(timeout=10000)
            value = composer.input_value()
            assert "Explain this as a working figure" in value, value[:200]
            assert "```figure" in value, value[:200]
            composer.fill("")
            print("  /figure inserts the scaffold with the ```figure schema")

            # ============ Check 8: fenced ```figure block enhances inline
            print("CHECK 8: fenced figure block in markdown enhances inline with Save")
            fenced = "```figure\n" + json.dumps(model, ensure_ascii=False) + "\n```"
            enhanced = page.evaluate(
                """async (md) => {
                  const host = document.createElement('div');
                  host.id = 'p323-figure-probe-host';
                  document.body.appendChild(host);
                  const {renderMarkdown, finalizeMarkdownRender} = await import('/js/shared/markdown.js');
                  host.innerHTML = renderMarkdown(md);
                  finalizeMarkdownRender(host);
                  return true;
                }""",
                fenced,
            )
            assert enhanced
            probe_host = page.locator("#p323-figure-probe-host")
            expect(probe_host.locator(".figure-block .figure-svg")).to_be_visible(timeout=30000)
            expect(probe_host.locator(".figure-block .figure-actions button")).to_have_text(
                "Save figure", timeout=15000)
            expect(probe_host.locator('.figure-block dd[data-readout-id="pins"]')).to_have_text("1/4")
            expect(probe_host.locator(".figure-source")).to_contain_text("Figure source")
            print("  fenced block -> interactive figure + Save figure button")

            assert not page_errors, f"page errors: {page_errors}"
            print("PASS: all P3-23 probe checks passed")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
