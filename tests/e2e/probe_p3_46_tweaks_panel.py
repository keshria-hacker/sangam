"""Standalone browser probe for batch P3-46 (manifest-driven tweaks panel).

Drives the P3-46 surfaces end to end in the REAL browser against a fresh
scratch DB with the mock provider (no live keys, no user data):

1. isolated source snapshot + fresh sqlite DB + mock provider;
2. Create > Diagrams: the Tweaks panel mounts beside the Mermaid preview;
   a pasted flowchart renders; moving the node-spacing slider widens the
   gap between same-rank nodes live; the label-size slider grows the SVG
   text; the accent select re-strokes the nodes; the diagram source in
   the editor is unchanged by every tweak;
3. Reset restores the exact defaults (gaps, font size, stroke, sliders);
4. Save persists across a full page reload (slider still 2, gap still wide);
5. Create > Documents: a diagram artifact's preview gets the same panel
   (native renderer — viewBox widens with node spacing) and a code
   artifact's preview gets the artifact panel (font scale grows the code
   text, line width caps it); Save writes surfaceTweaks to /user/settings
   and the artifact content is unchanged by every tweak;
6. 0 page errors.

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_46_tweaks_panel.py
Screenshots + backend logs land in test-results/p3-46-probe/ (internal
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
ARTIFACTS = ROOT / "test-results" / "p3-46-probe"

MERMAID_FLOWCHART = """flowchart TD
    A[One] --> C[Three]
    B[Two] --> C[Three]"""

MINI_DIAGRAM = "A[Start]\nB[End]\nA --> B"

CODE_SAMPLE = "def greet(name):\n    return f'Hello, {name}!'\n"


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
    with tempfile.TemporaryDirectory(prefix="sangam-p346-") as temporary:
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
            DATABASE_URL=f"sqlite+aiosqlite:///{snapshot.as_posix()}/probe.db",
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
    page.locator("#authUsername").fill("p346probe")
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


def _confirm_if_shown(page):
    """Confirm dialogs (discard draft / replace source); accept when shown."""
    try:
        page.locator("[data-confirm-ok]").wait_for(state="visible", timeout=3000)
    except Exception:  # noqa: BLE001 — no confirm dialog; proceed
        return
    page.locator("[data-confirm-ok]").click()
    page.locator('[data-test-id="confirm-overlay"]').wait_for(state="detached", timeout=10000)


def _expand_panel(panel):
    """Open the collapsible <details> panel so its buttons are clickable."""
    panel.locator("summary").click()
    expect(panel.locator('[data-tweak-id="nodeSpacing"], [data-tweak-id="fontScale"]')
           .first).to_be_visible(timeout=15000)


def _set_range(page, panel, tweak_id, value):
    """Set a panel range slider to a value and fire the input event."""
    panel.locator(f'[data-tweak-id="{tweak_id}"]').evaluate(
        "(el, v) => { el.value = String(v);"
        " el.dispatchEvent(new Event('input', { bubbles: true })); }",
        value,
    )


def _set_select(page, panel, tweak_id, value):
    panel.locator(f'[data-tweak-id="{tweak_id}"]').evaluate(
        "(el, v) => { el.value = v;"
        " el.dispatchEvent(new Event('input', { bubbles: true }));"
        " el.dispatchEvent(new Event('change', { bubbles: true })); }",
        value,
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
            status, _ = _api(
                backend_url,
                "/api/auth/register",
                {"username": "p346probe", "password": "Probe-Test-Password-123"},
            )
            assert status in (200, 201), f"register failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page, frontend_url)

            # ============ Check 1: Tweaks panel beside the Mermaid preview
            print("CHECK 1: Tweaks panel mounts beside the diagram preview")
            _open_tab(page, "create.diagrams", "[data-diag-editor]")
            panel = page.locator('[data-diag-tweaks] .tweaks-panel')
            expect(panel).to_be_attached(timeout=30000)
            expect(panel.locator('[data-tweak-id="nodeSpacing"]')).to_be_attached()
            expect(panel.locator('[data-tweak-id="edgeCurvature"]')).to_be_attached()
            expect(panel.locator('[data-tweak-id="labelSize"]')).to_be_attached()
            expect(panel.locator('[data-tweak-id="themeAccent"]')).to_be_attached()
            _expand_panel(panel)
            editor = page.locator("[data-diag-editor]")
            editor.fill(MERMAID_FLOWCHART)
            preview = page.locator("[data-diag-preview]")
            expect(preview.locator("svg")).to_be_visible(timeout=30000)

            def node_rects():
                # One bounding box per node group (Mermaid renders two
                # rects per node, so rects are not 1:1 with nodes).
                return preview.locator("svg .node").evaluate_all(
                    "els => els.map(e => { const r = e.getBoundingClientRect();"
                    " return {x: r.x, y: r.y, w: r.width}; })"
                )

            def label_font_size():
                return float(
                    preview.locator("svg text").first.evaluate(
                        "el => getComputedStyle(el).fontSize.replace('px', '')"
                    )
                )

            def node_stroke():
                return preview.locator("svg .node rect").first.evaluate(
                    "el => getComputedStyle(el).stroke"
                )

            # wait_until conditions as named functions (ruff PLC3002:
            # a lambda called directly must be inlined — these read
            # better named, and _gap_widened is used by three checks).
            # base_gap/base_font/base_stroke are bound below; closures
            # resolve them at call time, after the baselines are read.
            def _gap_widened():
                rs = node_rects()
                return rs if rs[1]["x"] - rs[0]["x"] > base_gap + 20 else None

            def _gap_reset():
                rs = node_rects()
                return rs if abs((rs[1]["x"] - rs[0]["x"]) - base_gap) < 1 else None

            def _font_grew():
                f = label_font_size()
                return f if f > base_font + 2 else None

            def _stroke_changed():
                s = node_stroke()
                return s if s != base_stroke else None

            try:
                base_rects = wait_until(
                    "3 Mermaid nodes to render",
                    lambda: (node_rects() if len(node_rects()) == 3 else None),
                    timeout=30,
                )
            except AssertionError:
                diag = preview.evaluate(
                    "el => ({ nodes: el.querySelectorAll('svg .node').length,"
                    " rects: el.querySelectorAll('svg .node rect').length,"
                    " texts: el.querySelectorAll('svg text').length,"
                    " html: el.innerHTML.slice(0, 2000) })"
                )
                print(f"  DIAGNOSTIC nodes={diag['nodes']} rects={diag['rects']} texts={diag['texts']}")
                print(f"  DIAGNOSTIC html: {diag['html']}")
                raise
            # A and B share a rank (both point at C): their horizontal gap
            # is the node spacing; A and C share a column: vertical gap is
            # the rank spacing. Both scale with the nodeSpacing tweak.
            base_gap = base_rects[1]["x"] - base_rects[0]["x"]
            base_font = label_font_size()
            base_stroke = node_stroke()
            print(f"  base gap={base_gap:.1f}px font={base_font}px stroke={base_stroke}")
            assert base_gap > 0

            # ============ Check 2: live-apply (sliders + select)
            print("CHECK 2: tweaks live-apply to the surface, source untouched")
            _set_range(page, panel, "nodeSpacing", 2)
            wide = wait_until(
                "node gap to widen after nodeSpacing=2",
                _gap_widened,
                timeout=30,
            )
            wide_gap = wide[1]["x"] - wide[0]["x"]
            print(f"  nodeSpacing=2: gap {base_gap:.1f} -> {wide_gap:.1f}px")
            _set_range(page, panel, "labelSize", 1.5)
            big_font = wait_until(
                "label font to grow after labelSize=1.5",
                _font_grew,
                timeout=30,
            )
            print(f"  labelSize=1.5: font {base_font} -> {big_font}px")
            _set_select(page, panel, "themeAccent", "amber")
            accented = wait_until(
                "node stroke to change after accent=amber",
                _stroke_changed,
                timeout=30,
            )
            print(f"  themeAccent=amber: stroke {base_stroke} -> {accented}")
            expect(editor).to_have_value(MERMAID_FLOWCHART)
            print("  diagram source unchanged by every tweak")

            # ============ Check 3: Reset restores exact defaults
            print("CHECK 3: Reset restores the exact defaults")
            panel.locator("button", has_text="Reset").click()
            reset_gap = wait_until(
                "node gap to return to base after Reset",
                _gap_reset,
                timeout=30,
            )
            assert abs(label_font_size() - base_font) < 0.5, (
                f"font after Reset: {label_font_size()} != {base_font}")
            assert node_stroke() == base_stroke, (
                f"stroke after Reset: {node_stroke()} != {base_stroke}")
            assert panel.locator('[data-tweak-id="nodeSpacing"]').input_value() == "1"
            assert panel.locator('[data-tweak-id="labelSize"]').input_value() == "1"
            assert panel.locator('[data-tweak-id="themeAccent"]').input_value() == "default"
            print(f"  Reset: gap back to {reset_gap[1]['x'] - reset_gap[0]['x']:.1f}px, sliders at defaults")

            # ============ Check 4: Save persists across a full reload
            print("CHECK 4: Save persists across reload")
            _set_range(page, panel, "nodeSpacing", 2)
            wait_until(
                "node gap to widen again before Save",
                _gap_widened,
                timeout=30,
            )
            with page.expect_response(
                lambda r: r.url.endswith("/api/user/settings") and r.request.method == "PUT",
                timeout=30000,
            ):
                panel.locator("button", has_text="Save").click()
            expect(panel.locator(".tweaks-status")).to_have_text("Saved", timeout=15000)
            page.reload(wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page, frontend_url)
            _open_tab(page, "create.diagrams", "[data-diag-editor]")
            panel = page.locator('[data-diag-tweaks] .tweaks-panel')
            expect(panel).to_be_attached(timeout=30000)
            _expand_panel(panel)
            assert panel.locator('[data-tweak-id="nodeSpacing"]').input_value() == "2", (
                "saved nodeSpacing did not survive reload")
            editor = page.locator("[data-diag-editor]")
            editor.fill(MERMAID_FLOWCHART)
            preview = page.locator("[data-diag-preview]")
            expect(preview.locator("svg")).to_be_visible(timeout=30000)
            saved_gap = wait_until(
                "reloaded preview to keep the saved spacing",
                _gap_widened,
                timeout=30,
            )
            print(f"  after reload: slider=2, gap {saved_gap[1]['x'] - saved_gap[0]['x']:.1f}px")
            page.screenshot(path=str(ARTIFACTS / "diagram-tweaks-saved.png"))

            # ============ Check 5: artifact diagram preview (native renderer)
            print("CHECK 5: diagram artifact preview has the panel (native renderer)")
            _open_tab(page, "create.documents", "#createNewBtn")
            page.locator("#createNewBtn").click()
            page.locator('[data-newtype="diagram"]').click()
            expect(page.locator("#ceContent")).to_be_visible(timeout=15000)
            page.locator("#ceContent").fill(MINI_DIAGRAM)
            art_preview = page.locator("#cePreview")
            expect(art_preview.locator("svg.create-diagram-svg")).to_be_visible(timeout=30000)
            art_panel = page.locator("[data-tweaks-slot] .tweaks-panel")
            expect(art_panel).to_be_attached(timeout=30000)
            _expand_panel(art_panel)

            def art_viewbox_width():
                return art_preview.locator("svg.create-diagram-svg").evaluate(
                    "el => el.viewBox.baseVal.width"
                )

            def _viewbox_is(target):
                def _check():
                    w = art_viewbox_width()
                    return w if w == target else None

                return _check

            base_vb = art_viewbox_width()
            # The diagram surface's saved nodeSpacing=2 (CHECK 4) applies
            # here on mount too — same surface, same saved tweaks — and
            # the panel opens showing the saved value, not the default.
            assert base_vb == 840, f"native viewBox width with saved spacing: {base_vb}"
            assert art_panel.locator('[data-tweak-id="nodeSpacing"]').input_value() == "2"
            print("  saved nodeSpacing=2 applied on mount (viewBox 840, slider 2)")
            _set_range(page, art_panel, "nodeSpacing", 1)
            wait_until(
                "native viewBox to narrow after nodeSpacing=1",
                _viewbox_is(440),
                timeout=30,
            )
            print("  nodeSpacing=1: native viewBox width 840 -> 440")
            _set_range(page, art_panel, "nodeSpacing", 2)
            wide_vb = wait_until(
                "native viewBox to widen after nodeSpacing=2",
                _viewbox_is(840),
                timeout=30,
            )
            print(f"  nodeSpacing=2: native viewBox width 440 -> {wide_vb}")
            expect(page.locator("#ceContent")).to_have_value(MINI_DIAGRAM)
            # Reset restores the manifest default (1), not the saved value.
            art_panel.locator("button", has_text="Reset").click()
            wait_until(
                "native viewBox to return to defaults after Reset",
                _viewbox_is(440),
                timeout=30,
            )
            assert art_panel.locator('[data-tweak-id="nodeSpacing"]').input_value() == "1"
            print("  Reset restores the native viewBox (440) and the default slider; artifact source unchanged")
            page.locator("#ceBack").click()
            _confirm_if_shown(page)

            # ============ Check 6: artifact code preview + server persistence
            print("CHECK 6: code artifact preview tweaks + Save to /user/settings")
            # Wide viewport: at 1280px the preview column is already
            # narrower than the 480px line-width minimum, so the cap
            # would be invisible. At 2000px the column is ~800px wide.
            page.set_viewport_size({"width": 2000, "height": 1000})
            _open_tab(page, "create.documents", "#createNewBtn")
            page.locator("#createNewBtn").click()
            page.locator('[data-newtype="code"]').click()
            expect(page.locator("#ceContent")).to_be_visible(timeout=15000)
            page.locator("#ceContent").fill(CODE_SAMPLE)
            expect(art_preview.locator(".create-code-pre")).to_be_visible(timeout=30000)
            art_panel = page.locator("[data-tweaks-slot] .tweaks-panel")
            expect(art_panel).to_be_attached(timeout=30000)
            _expand_panel(art_panel)

            def code_font_size():
                return float(
                    art_preview.locator(".create-code-pre").evaluate(
                        "el => getComputedStyle(el).fontSize.replace('px', '')"
                    )
                )

            def code_max_width():
                return art_preview.locator(".create-code-pre").evaluate(
                    "el => getComputedStyle(el).maxWidth"
                )

            def _code_font_grew():
                f = code_font_size()
                return f if f > base_code_font + 2 else None

            def _code_width_capped():
                w = code_max_width()
                return w if "480" in w else None

            base_code_font = code_font_size()
            base_code_width = art_preview.locator(".create-code-pre").evaluate(
                "el => el.getBoundingClientRect().width"
            )
            _set_range(page, art_panel, "fontScale", 1.5)
            big_code_font = wait_until(
                "code font to grow after fontScale=1.5",
                _code_font_grew,
                timeout=30,
            )
            print(f"  fontScale=1.5: code font {base_code_font} -> {big_code_font}px")
            # 600px would be a no-op: the preview column is already
            # narrower. The 480px minimum caps the pre visibly.
            _set_range(page, art_panel, "lineWidth", 480)
            capped = wait_until(
                "code max-width to cap after lineWidth=480",
                _code_width_capped,
                timeout=30,
            )
            capped_width = art_preview.locator(".create-code-pre").evaluate(
                "el => el.getBoundingClientRect().width"
            )
            assert capped_width < base_code_width, (
                f"code width did not shrink: {capped_width} >= {base_code_width}")
            print(f"  lineWidth=480: max-width {capped}, rendered width "
                  f"{base_code_width:.1f} -> {capped_width:.1f}px")
            expect(page.locator("#ceContent")).to_have_value(CODE_SAMPLE)
            with page.expect_response(
                lambda r: r.url.endswith("/api/user/settings") and r.request.method == "PUT",
                timeout=30000,
            ):
                art_panel.locator("button", has_text="Save").click()
            expect(art_panel.locator(".tweaks-status")).to_have_text("Saved", timeout=15000)
            stored = api_get(page, "/user/settings")["settings"]["surfaceTweaks"]
            tweaks = json.loads(stored)
            assert tweaks["artifact"]["fontScale"] == 1.5, tweaks
            assert tweaks["artifact"]["lineWidth"] == 480, tweaks
            assert tweaks["diagram"]["nodeSpacing"] == 2, tweaks
            print(f"  server stored surfaceTweaks: {stored}")
            page.screenshot(path=str(ARTIFACTS / "artifact-tweaks-saved.png"))

            assert not page_errors, f"page errors: {page_errors}"
            print("PASS: all P3-46 probe checks passed")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main())
