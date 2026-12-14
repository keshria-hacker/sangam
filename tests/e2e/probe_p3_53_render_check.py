"""Standalone browser probe for batch P3-53 (render checker + finish gate).

Drives the P3-53 machinery end to end in the REAL browser against a
fresh scratch DB (no live keys, no user data):

1. CHECK 1 — generate an HTML artifact via the UI: log in through the
   real UI, open Create, click the "HTML starter" template, confirm,
   and run the render check (``check_generated_html``) over the created
   artifact's HTML at 1440/1024/820/768/390. The report is written to
   ``test-results/p3-53-probe/render-check-report.json`` (internal
   verification only; nothing is sent anywhere) and must list
   per-width, per-rule PASS/WARN/FAIL with a "passed" verdict.
2. CHECK 2 — plant a violation (via a test artifact): an HTML artifact
   carrying all six violations at once (broken image, broken shader,
   below-AA contrast, misaligned content column, placeholder text,
   invented stat). The finish gate with a no-op fixer must hold the
   finish ("not-converged", done=False, at most 3 rounds); with a
   fixer that repairs the HTML it must release on round 2.

``render_html_snapshot`` / ``check_generated_html`` /
``finish_generated_html_via_browser`` are the production ``render``
implementation for ``backend.render_finish_gate.finish_generated_html``
(D-P53-4): the probe module is importable, so generation code calls
the same render the probe verifies.

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_53_render_check.py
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
ARTIFACTS = ROOT / "test-results" / "p3-53-probe"

if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))

from backend.render_check import WIDTHS, check_render, format_report_text  # noqa: E402
from backend.render_finish_gate import finish_generated_html  # noqa: E402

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

# The planted violation (CHECK 2): one artifact carrying all six
# violations at once, so the gate must name every failing rule.
PLANTED_HTML = """<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Planted</title>
<style>body{font-family:system-ui;margin:0}</style></head>
<body>
<div style="margin-left:16px;margin-right:64px">
<h1>Quarterly report</h1>
<p>Lorem ipsum dolor sit amet.</p>
<p style="color:#999999;background:#ffffff">Grey on white, below AA.</p>
<p>Growth this quarter: <span data-stat>98%</span> of users agree.</p>
<img src="data:image/png;base64,not-a-real-png" alt="hero chart">
<canvas id="gl" width="300" height="150"></canvas>
<script>
  // The page's own shader code reports its compile failure the way
  // real shader code does (try/catch around compile + a recorded
  // error) — the checker judges what the render reports.
  window.__shaderErrors = ["ERROR: 0:3: 'gl_FragColor' : syntax error"];
</script>
</div>
</body></html>"""

GROUNDED_VALUES = ["42"]


def _fix_planted(html: str, findings: list[dict]) -> str | None:
    """The fixer for CHECK 2: repairs every planted violation."""
    fixed = html
    fixed = fixed.replace("<p>Lorem ipsum dolor sit amet.</p>",
                          "<p>Revenue grew steadily this quarter.</p>")
    fixed = fixed.replace('style="color:#999999;background:#ffffff"',
                          'style="color:#222222;background:#ffffff"')
    fixed = fixed.replace("<span data-stat>98%</span>",
                          "<span data-stat>42</span>")
    fixed = fixed.replace(
        '<img src="data:image/png;base64,not-a-real-png" alt="hero chart">', "")
    fixed = fixed.replace('<canvas id="gl" width="300" height="150"></canvas>', "")
    fixed = fixed.replace(
        'window.__shaderErrors = ["ERROR: 0:3: \'gl_FragColor\' : syntax error"];',
        "window.__shaderErrors = [];")
    fixed = fixed.replace("margin-right:64px", "margin-right:16px")
    return fixed if fixed != html else None


SNAPSHOT_JS = r"""
() => {
  const vw = window.innerWidth;
  const describe = (el) => {
    const cls = String(el.className && el.className.baseVal !== undefined ? el.className.baseVal : (el.className || '')).slice(0, 60);
    return `${el.tagName}${el.id ? '#' + el.id : ''}${cls ? '.' + cls : ''} "${(el.textContent || '').trim().slice(0, 40)}"`;
  };
  const isHidden = (el) => { const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden') return true;
    const r = el.getBoundingClientRect(); return r.width === 0 && r.height === 0; };
  const lum = (r, g, b) => {
    const f = (c) => { c /= 255; return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4); };
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
  };
  const parse = (s) => { const m = s && s.match(/rgba?\(([^)]+)\)/); if (!m) return null;
    const p = m[1].split(',').map(Number); return {r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1}; };
  const effBg = (el) => { let n = el;
    while (n && n !== document.documentElement) { const cs = getComputedStyle(n);
      if (cs.backgroundImage && cs.backgroundImage !== 'none') return 'image';
      const c = parse(cs.backgroundColor); if (c && c.a > 0) return c; n = n.parentElement; }
    // A standalone generated page usually sets no body background: the
    // canvas behind a transparent body is the browser default (white),
    // not black — treating transparent as black measured 1.00:1 on the
    // HTML starter (black text on default white) and failed it.
    const bodyBg = parse(getComputedStyle(document.body).backgroundColor);
    return (bodyBg && bodyBg.a > 0) ? bodyBg : {r: 255, g: 255, b: 255, a: 1}; };
  const out = {width: vw, text: (document.body.innerText || ''),
    visuals: [], shaders: [], text_samples: [], content_column: null,
    stats: [], page_errors: []};
  for (const img of document.querySelectorAll('img')) {
    if (isHidden(img)) continue;
    const r = img.getBoundingClientRect();
    out.visuals.push({el: describe(img), rendered_w: Math.round(r.width),
      rendered_h: Math.round(r.height), natural_w: img.naturalWidth,
      natural_h: img.naturalHeight,
      has_fallback: Boolean(img.dataset.fallback) || Boolean(img.closest('[data-fallback]')),
      blank: false});
  }
  for (const cv of document.querySelectorAll('canvas')) {
    if (isHidden(cv)) continue;
    const r = cv.getBoundingClientRect();
    let blank = false;
    try { const ctx = cv.getContext('2d');
      if (ctx && cv.width > 0 && cv.height > 0) {
        const d = ctx.getImageData(0, 0, Math.min(cv.width, 8), Math.min(cv.height, 8)).data;
        const seen = new Set();
        for (let i = 0; i < d.length; i += 4) seen.add(d[i] + ',' + d[i + 1] + ',' + d[i + 2] + ',' + d[i + 3]);
        blank = seen.size <= 1;
      }
    } catch (e) { /* unreadable canvas is not blank evidence */ }
    out.visuals.push({el: describe(cv), rendered_w: Math.round(r.width),
      rendered_h: Math.round(r.height), natural_w: cv.width, natural_h: cv.height,
      has_fallback: false, blank});
  }
  for (const el of document.querySelectorAll('[data-visual]')) {
    if (isHidden(el)) continue;
    const r = el.getBoundingClientRect();
    const hasContent = (el.innerText || '').trim() !== '' || el.querySelector('img,canvas,svg');
    out.visuals.push({el: describe(el), rendered_w: Math.round(r.width),
      rendered_h: Math.round(r.height), natural_w: Math.round(r.width),
      natural_h: Math.round(r.height), has_fallback: false, blank: !hasContent});
  }
  const shaderErrors = (window.__shaderErrors || []).slice();
  for (const cv of document.querySelectorAll('canvas')) {
    let kind = 'canvas2d'; const errors = [];
    try { const gl = cv.getContext('webgl2') || cv.getContext('webgl');
      if (gl) { kind = 'webgl'; const err = gl.getError();
        if (err !== 0) errors.push('WebGL error 0x' + err.toString(16)); }
    } catch (e) { errors.push(String(e)); }
    if (kind === 'webgl' || errors.length || shaderErrors.length) {
      out.shaders.push({el: describe(cv), kind, errors: errors.concat(shaderErrors),
        context_failed: false, blank: false});
    }
  }
  if (window.__webglFailed) {
    out.shaders.push({el: 'CANVAS', kind: 'webgl', errors: [],
      context_failed: true, blank: false});
  }
  let n = 0;
  for (const el of document.querySelectorAll('body *')) {
    if (n >= 300) break;
    if (isHidden(el)) continue;
    let hasText = false;
    for (const ch of el.childNodes) { if (ch.nodeType === 3 && ch.textContent.trim()) { hasText = true; break; } }
    if (!hasText) continue;
    const cs = getComputedStyle(el);
    const fg = parse(cs.color); const bg = effBg(el);
    if (!fg || !bg || bg === 'image') continue;
    const L1 = lum(fg.r, fg.g, fg.b) + 0.05, L2 = lum(bg.r, bg.g, bg.b) + 0.05;
    const ratio = Math.max(L1, L2) / Math.min(L1, L2);
    const size = parseFloat(cs.fontSize);
    const large = size >= 24 || (size >= 18.66 && parseInt(cs.fontWeight) >= 700);
    n += 1;
    out.text_samples.push({el: describe(el), ratio: Math.round(ratio * 100) / 100,
      need: large ? 3.0 : 4.5});
  }
  let col = document.querySelector('main') || document.querySelector('[data-content-column]');
  if (!col) { let best = null, bestLen = 0;
    for (const ch of document.body.children) { const len = (ch.innerText || '').length;
      if (len > bestLen) { bestLen = len; best = ch; } }
    col = best; }
  if (col) { const r = col.getBoundingClientRect();
    out.content_column = {left: Math.round(r.left), right: Math.round(r.right), viewport: vw}; }
  for (const el of document.querySelectorAll('[data-stat]')) {
    out.stats.push({el: describe(el), value: (el.textContent || '').trim()});
  }
  return out;
}
"""


def render_html_snapshot(page, html: str, width: int) -> dict:
    """Render one HTML page at one width and collect its snapshot.

    The production ``render`` for ``finish_generated_html`` (D-P53-4):
    ``page`` is a Playwright page used only for render checks, so the
    app page is never disturbed. Page errors mentioning shaders are
    folded into the shader entries — a shader that throws at load is
    a broken shader, not silence.
    """
    errors: list[str] = []
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
    page.set_viewport_size({"width": width, "height": 800})
    page.set_content(html, wait_until="load")
    page.wait_for_timeout(400)
    snap = page.evaluate(SNAPSHOT_JS)
    snap["width"] = width
    shader_mentions = [e for e in errors
                       if re.search(r"shader|glsl|webgl", e, re.I)]
    if shader_mentions:
        if not snap["shaders"]:
            snap["shaders"].append({"el": "CANVAS", "kind": "webgl",
                                    "errors": shader_mentions,
                                    "context_failed": False, "blank": False})
        else:
            snap["shaders"][0]["errors"].extend(shader_mentions)
    snap["page_errors"] = errors
    return snap


def check_generated_html(page, html: str, *, source_values=None,
                         label: str = "") -> dict:
    """One entry point (D-P53-3): render any generated HTML at all five
    widths and return the render-check report."""
    snapshots = []
    for width in WIDTHS:
        snap = render_html_snapshot(page, html, width)
        if source_values is not None:
            snap["grounded_values"] = list(source_values)
        snapshots.append(snap)
    return check_render(snapshots, label=label)


def finish_generated_html_via_browser(page, html: str, *, fix=None,
                                      source_values=None,
                                      label: str = "") -> dict:
    """Run the finish gate over generated HTML with the real browser
    render. Returns the gate outcome (``done`` is True only on pass)."""
    return finish_generated_html(
        html, render=lambda h, w: render_html_snapshot(page, h, w),
        fix=fix, source_values=source_values, label=label)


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
        headers={"Content-Type": "application/json",
                 **({"Authorization": f"Bearer {token}"} if token else {})},
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=30) as resp:
        return resp.status, json.loads(resp.read() or b"{}")


class Backend:
    def __init__(self, port, env, backend_cwd):
        self.port = port
        self.env = env
        self.cwd = backend_cwd
        self.proc = None
        self.log_handle = None

    def start(self, log_name):
        self.log_handle = (ARTIFACTS / log_name).open("w", encoding="utf-8")
        self.proc = subprocess.Popen(
            [sys.executable, "-u", "-c", BOOT.format(port=self.port)],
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


def _ensure_logged_in(page):
    try:
        page.locator("#authUsername").wait_for(state="visible", timeout=3000)
    except Exception:  # noqa: BLE001 — no login form; session restoring
        page.wait_for_selector("#authOverlay.hidden", state="attached", timeout=30000)
        expect(page.locator("#messageInput")).to_be_visible(timeout=30000)
        return
    page.locator("#authUsername").fill("p353probe")
    page.locator("#authPassword").fill("Probe-Test-Password-123")
    page.locator("#authSubmit").click()
    expect(page.locator("#authOverlay")).to_have_class(
        re.compile("hidden"), timeout=30000)
    expect(page.locator("#messageInput")).to_be_visible(timeout=30000)


def _api_get(page, path):
    return page.evaluate(
        "async (p) => { const {apiGet} = await import('/js/shared/http.js');"
        " return await (await apiGet(p)).json(); }", path)


def _open_tab(page, tab_id, visible_selector):
    page.evaluate(
        "async (t) => { const {openToolTab} = await import('/js/features/tabs/tabs.js');"
        " openToolTab(t); }", tab_id)
    expect(page.locator(visible_selector)).to_be_visible(timeout=15000)


def _probe(frontend_url, backend_url) -> int:
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            context = browser.new_context(
                viewport={"width": 1280, "height": 900}, service_workers="block")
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
                f"{json.dumps(backend_url + '/api')});")
            status, _ = _api(
                backend_url, "/api/auth/register",
                {"username": "p353probe", "password": "Probe-Test-Password-123"})
            assert status in (200, 201), f"register failed: {status}"
            page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
            _ensure_logged_in(page)

            # ---- CHECK 1: generate an HTML artifact via the UI
            print("CHECK 1: create an HTML artifact via the UI (HTML starter)")
            _open_tab(page, "create.documents", "#createTemplates")
            page.locator(".create-tpl", has_text="HTML starter").click()
            expect(page.locator('[data-test-id="confirm-overlay"]')).to_be_visible(
                timeout=10000)
            page.locator("[data-confirm-ok]").click()
            expect(page.locator(".create-html-frame")).to_be_visible(timeout=30000)
            listed = _api_get(page, "/artifacts?type=html")
            html_items = [a for a in listed.get("artifacts", [])
                          if a.get("type") == "html"]
            assert html_items, f"no HTML artifact listed: {listed}"
            artifact_id = html_items[0]["id"]
            artifact = _api_get(page, f"/artifacts/{artifact_id}")
            assert artifact.get("content"), "created artifact has no content"
            print(f"  created HTML artifact {artifact_id} "
                  f"({len(artifact['content'])} chars)")

            check_page = context.new_page()
            report = check_generated_html(
                check_page, artifact["content"],
                label=f"HTML starter artifact {artifact_id}")
            (ARTIFACTS / "render-check-report.json").write_text(
                json.dumps(report, indent=2), encoding="utf-8")
            print(format_report_text(report))
            assert report["verdict"] == "passed", (
                f"UI-generated artifact failed the render check: "
                f"{report['failing_rules']}")
            assert len(report["table"]) == 45, (
                f"report must list 9 rules x 5 widths, got {len(report['table'])}")
            assert {(row["rule"], row["width"]) for row in report["table"]} == {
                (rule, width) for rule in
                ("EMPTY-VISUAL", "BROKEN-SHADER", "CONTRAST-DROP",
                 "MISALIGNED-COLUMNS", "PLACEHOLDER-TEXT", "INVENTED-DATA",
                 "EYEBROW-OVERUSE", "ACCENT-WORD", "FAKE-FORM")
                for width in WIDTHS}

            # ---- CHECK 2: planted violation — the gate must hold, then release
            print("CHECK 2: planted violation — gate holds, then releases")
            # The UI session holds the token; create via the page so the
            # artifact belongs to the logged-in probe user.
            created = page.evaluate(
                "async (html) => { const {apiPost} = await import('/js/shared/http.js');"
                " return await (await apiPost('/artifacts', {title: 'P3-53 planted',"
                " type: 'html', content: html})).json(); }", PLANTED_HTML)
            assert created.get("id"), f"planted artifact create failed: {created}"
            planted_art = _api_get(page, f"/artifacts/{created['id']}")
            assert planted_art.get("content") == PLANTED_HTML

            held = finish_generated_html_via_browser(
                check_page, planted_art["content"], fix=None,
                source_values=GROUNDED_VALUES, label="planted, no fixer")
            print(f"  no-fixer gate: verdict={held['verdict']} "
                  f"rounds={held['rounds']} failing={held['failing_rules']}")
            assert held["done"] is False
            assert held["verdict"] == "not-converged"
            assert held["rounds"] <= 3
            for rule in ("EMPTY-VISUAL", "BROKEN-SHADER", "CONTRAST-DROP",
                         "MISALIGNED-COLUMNS", "PLACEHOLDER-TEXT",
                         "INVENTED-DATA"):
                assert rule in held["failing_rules"], (
                    f"planted {rule} did not fail in the real browser: "
                    f"{held['failing_rules']}")

            stuck = finish_generated_html_via_browser(
                check_page, planted_art["content"], fix=lambda h, _f: h,
                source_values=GROUNDED_VALUES, label="planted, stuck fixer")
            assert stuck["done"] is False
            assert stuck["verdict"] == "not-converged"
            assert stuck["rounds"] <= 3
            assert "no progress" in stuck["reason"]

            released = finish_generated_html_via_browser(
                check_page, planted_art["content"], fix=_fix_planted,
                source_values=GROUNDED_VALUES, label="planted, fixed")
            print(f"  fixing gate: verdict={released['verdict']} "
                  f"rounds={released['rounds']}")
            assert released["done"] is True
            assert released["verdict"] == "passed"
            assert released["rounds"] == 2
            assert "Lorem" not in released["html"]
            print("  gate released on round 2 after the fix")
            if page_errors:
                print(f"  (note: {len(page_errors)} page error(s) on the app page)")
            print("PROBE OK: render check + finish gate verified in the real browser")
            return 0
        finally:
            browser.close()


def main() -> int:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sangam-p353-") as temporary:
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
        code_workspace.mkdir()
        backend_cwd = snapshot / "backend-cwd"
        backend_cwd.mkdir()
        env = {k: v for k, v in os.environ.items() if k.upper() in {
            "PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "USERPROFILE",
            "APPDATA", "LOCALAPPDATA", "HOME"}}
        env.update(
            TEST_MODE="1", SANGAM_MOCK_PROVIDER="1", PYTHONUNBUFFERED="1",
            PYTHONPATH=str(snapshot / "mainfiles"),
            MASTER_KEY=Fernet.generate_key().decode(),
            DATABASE_URL=f"sqlite+aiosqlite:///{snapshot / 'probe.db'}",
            ALLOWED_ORIGINS=json.dumps([frontend_url, frontend_alias]),
            FEATURE_MCP="false", FEATURE_LEARNING="true",
            OLLAMA_AUTO_START="false",
            VOICE_TTS_ENGINE="none", VOICE_STT_ENGINE="none",
            IMAGE_GEN_ENGINE="none",
            WORKSPACE_ROOT=str(code_workspace))
        backend = Backend(port, env, backend_cwd)
        try:
            backend.start("backend.log")
            return _probe(frontend_url, backend_url)
        finally:
            backend.stop()
            frontend.shutdown()
            frontend.server_close()


if __name__ == "__main__":
    raise SystemExit(main())
