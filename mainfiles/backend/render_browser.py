"""Server-side browser render for the P3-53 render checker
(Phase 3 batch P3-55, D-P55-4, #29 taste-skill).

The production ``render`` for ``backend.render_finish_gate.finish_generated_html``:
headless Chromium (sync Playwright, the same stack the P3-53 probe used)
renders a generated HTML document at the taste-skill widths and collects
one snapshot dict per width with ``render_snapshot.js``. The checker
itself stays Playwright-free (``backend/render_check.py``); only this
module imports Playwright, and the artifact route imports this module
lazily inside the handler, so importing the app never pulls in a browser.

``BrowserRenderSession`` holds one Chromium session across widths and
gate rounds (launching once, not once per width). ``collect_render_snapshots``
/ ``check_generated_html`` are the one-shot conveniences; the route and
the finish service drive a session directly so a multi-round gate does
not relaunch the browser per round.

A machine with no Chromium gets ``BrowserUnavailableError`` — the route
turns that into a 503 with a clear message, never a 500 and never a
faked report.

SB-08 egress: artifact HTML is untrusted. The render session aborts
every network request (http/https/ws/wss/file/ftp — anything that is
not an inline ``data:``/``blob:``/``about:`` resource), blocks
service workers and downloads, so a render check can never fetch a
private address, phone home, or exfiltrate through a subresource.
External assets simply render as failed loads, which the checker
already reports honestly (EMPTY-VISUAL / fallback rules).
"""
from __future__ import annotations

import re
from contextlib import suppress
from pathlib import Path

from .render_check import WIDTHS, check_render

_SNAPSHOT_JS_PATH = Path(__file__).with_name("render_snapshot.js")
_SETTLE_MS = 400


_INLINE_SCHEMES = ("data:", "blob:", "about:")


def _block_network_request(route) -> None:
    """Playwright route handler: continue inline, abort the rest."""
    url = (route.request.url or "").lower()
    if url.startswith(_INLINE_SCHEMES):
        route.continue_()
    else:
        route.abort("blockedbyclient")


class BrowserUnavailableError(RuntimeError):
    """No usable headless Chromium is available for the render check."""


def _load_snapshot_js() -> str:
    try:
        return _SNAPSHOT_JS_PATH.read_text(encoding="utf-8")
    except OSError as exc:
        raise BrowserUnavailableError(
            f"render snapshot collector missing: {_SNAPSHOT_JS_PATH}"
        ) from exc


class BrowserRenderSession:
    """One headless-Chromium session serving ``render(html, width)``.

    Usable as the ``render`` callable ``finish_generated_html`` wants:
    ``session(html, width)`` returns one snapshot dict. Use as a context
    manager so the browser is always closed, even when a round raises.
    """

    def __init__(self):
        self._playwright = None
        self._browser = None
        self._page = None
        self._snapshot_js = _load_snapshot_js()

    def __enter__(self) -> BrowserRenderSession:
        try:
            # Deferred: Playwright is imported only when a real render
            # is requested, so importing this module (and the app) never
            # pulls in a browser.
            from playwright.sync_api import sync_playwright  # noqa: PLC0415
        except ImportError as exc:
            raise BrowserUnavailableError(
                "Playwright is not installed; the render check needs it"
            ) from exc
        try:
            self._playwright = sync_playwright().start()
            self._browser = self._playwright.chromium.launch()
            context = self._browser.new_context(
                service_workers="block", accept_downloads=False)
            self._page = context.new_page()
            # SB-08: no egress from untrusted artifact HTML. Only
            # inline resources may load; every network/file request
            # is aborted before it leaves the browser.
            self._page.route("**/*", _block_network_request)
        except Exception as exc:
            self.close()
            raise BrowserUnavailableError(
                f"headless Chromium could not be launched: {exc}"
            ) from exc
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()

    def close(self) -> None:
        if self._page is not None:
            with suppress(Exception):
                self._page.close()
        if self._browser is not None:
            with suppress(Exception):
                self._browser.close()
        if self._playwright is not None:
            with suppress(Exception):
                self._playwright.stop()
        self._page = None
        self._browser = None
        self._playwright = None

    def snapshot(self, html: str, width: int) -> dict:
        """Render ``html`` at ``width`` and collect its snapshot."""
        if self._page is None:
            raise BrowserUnavailableError("render session is not open")
        page = self._page
        errors: list[str] = []

        def _record_page_error(err) -> None:
            errors.append(str(err))

        def _record_console(msg) -> None:
            if msg.type == "error":
                errors.append(msg.text)

        page.on("pageerror", _record_page_error)
        page.on("console", _record_console)
        page.set_viewport_size({"width": width, "height": 800})
        page.set_content(html, wait_until="load")
        page.wait_for_timeout(_SETTLE_MS)
        snap = page.evaluate(self._snapshot_js)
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

    def __call__(self, html: str, width: int) -> dict:
        return self.snapshot(html, width)


def collect_render_snapshots(html: str, *, source_values=None) -> list[dict]:
    """Render ``html`` at every width in one browser session."""
    snapshots = []
    with BrowserRenderSession() as session:
        for width in WIDTHS:
            snap = session.snapshot(html, width)
            if source_values is not None:
                snap["grounded_values"] = list(source_values)
            snapshots.append(snap)
    return snapshots


def check_generated_html(html: str, *, source_values=None, label: str = "") -> dict:
    """One entry point: render any generated HTML at all five widths
    and return the render-check report (same shape as the P3-53 probe's
    ``check_generated_html``)."""
    return check_render(
        collect_render_snapshots(html, source_values=source_values), label=label)
