"""Phase 2B batch OPT-8 — frontend performance regressions.

Covers what the batch changed, at the level each change can be pinned
without a browser:

- ``scripts/serve_frontend.py`` serves gzip (brotli when installed) for the
  frontend's compressible files, keeps ``no-store`` on index.html, leaves
  already-compressed assets alone, and preserves 304 revalidation.
- mermaid/KaTeX are lazy: no eager tag in index.html, loaders in
  ``shared/markdown.js``, vendored files still on disk.
- the logo is the resized 256 px asset, not the 1.4 MB original.
- ``GET /api/features`` has exactly one call site (shared/features.js);
  every former caller goes through ``getFeatures()``.
- ``start.py`` launches the compression server, not plain ``http.server``.

The browser-level proofs (first-load MB/requests/DCL, single /api/features
request at startup, no mermaid/katex fetch on a plain-text chat load,
mermaid/katex rendering on demand, every tab still loading) live in the
Playwright probe ``~/workspace/sangam-optimise/opt8/probe_frontend.py`` and
its before/after JSON; this file pins the same contracts statically so the
suite catches a re-introduction.
"""

from __future__ import annotations

import gzip
import http.client
import os
import struct
import sys
import threading
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
for _p in (str(_ROOT / "scripts"),):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import serve_frontend  # noqa: E402

FRONTEND = _ROOT / "mainfiles" / "frontend"
INDEX_HTML = FRONTEND / "index.html"
MARKDOWN_JS = FRONTEND / "js" / "shared" / "markdown.js"
FEATURES_JS = FRONTEND / "js" / "shared" / "features.js"
START_PY = _ROOT / "start.py"


# ---------------------------------------------------------------------------
# Compression server (live, in-process, ephemeral port)
# ---------------------------------------------------------------------------


class _LiveServer:
    def __enter__(self):
        self.server = serve_frontend.build_server("127.0.0.1", 0, FRONTEND)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        return self.port

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()
        return False


def _get(port, path, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.request("GET", path, headers=headers or {})
    resp = conn.getresponse()
    body = resp.read()
    conn.close()
    return resp, body


def test_serve_frontend_gzips_text_assets():
    with _LiveServer() as port:
        resp, body = _get(port, "/css/style.css", {"Accept-Encoding": "gzip"})
        assert resp.status == 200
        assert resp.getheader("Content-Encoding") == "gzip"
        assert resp.getheader("Vary") == "Accept-Encoding"
        # FIX3-PERF: served CSS is comment-stripped (source keeps its
        # rationale comments; wire 83,786 -> 59,552 B gz measured).
        assert gzip.decompress(body) == serve_frontend._strip_css_comments(
            (FRONTEND / "css" / "style.css").read_bytes())
        # gzip -6 lands within a few hundred bytes of gzip -9 (41,030 B at
        # OPT-8; 46,403 B after the polish round grew style.css; 50,557 B
        # measured 2026-12-10 after the P3-58/61/62 CSS growth; 52,403 B
        # measured 2026-12-11 after the Phase 4 CSS growth; 53,117 B
        # measured 2026-12-11 after the Phase 5 P5-A CSS growth; 58,928 B
        # measured 2026-12-12 after Phase 7 CSS growth (calendar/email/
        # preferences/polish surfaces); 63,239 B measured 2026-12-12
        # after Phase 8 CSS growth (inside-tab surfaces, grouped nav,
        # chat panel) and P8-FIX-3's duplicate-rule/reduced-motion
        # trim; 70,144 B measured 2026-12-13 at the Phase 10
        # milestone after Phase 9/10 CSS growth (welcome/paper theme,
        # sheet/slides/poster surfaces) — the bound moves with the
        # measured size, as before: it is a tripwire against a second
        # stylesheet, not a contract on the exact byte count;
        # 72,451 B measured 2026-12-14 at Phase 17 milestone after
        # Phase 15-17 CSS growth — first-load total still 452,367 B
        # gz, inside the 455,000 B budget; 74,327 B measured
        # 2026-12-16 at the Phase 31 merge after Phase 18-30 and
        # verification-refinement CSS growth — the bound had already
        # rotted at the Phase 31 base, while first-load remained
        # inside its 455,000 B budget; 74,843 B gzip -9 measured
        # 2026-12-16 after P38-COMPOSER customization CSS — first-load
        # estimate 451,997 B gz, still inside budget; 76,744 B measured
        # 2026-12-16 at the Phase 38 milestone after the tab-bar,
        # customize, sidebar-edge and artifact-panel CSS landed on top
        # of composer — first-load total re-measured at the milestone
        # and still inside the 455,000 B budget; 78,594 B gzip -9
        # measured 2026-12-16 after the Phase 39 late defect fixes
        # (P39-CHATFIX calm composer/model box + background-everywhere
        # CSS and P39-MOBILE phone touch-target/layout CSS, both
        # intentional behaviour) — first-load total re-measured
        # 453,796 B gz, still inside the 455,000 B budget; 81,300 B
        # measured 2026-12-17 at the Phase 46 milestone after P46-CHAT
        # Thinking/composer + P46-UI39 design CSS — first-load total
        # 444,347 B gz, still inside the 455,000 B budget).
        assert len(body) < 82_500, f"style.css gzipped to {len(body)} B"


def test_serve_frontend_gzips_mermaid_below_1mb():
    with _LiveServer() as port:
        resp, body = _get(port, "/js/vendor/mermaid.min.js", {"Accept-Encoding": "gzip"})
        assert resp.status == 200
        assert resp.getheader("Content-Encoding") == "gzip"
        assert len(body) < 1_000_000, f"mermaid gzipped to {len(body)} B"
        assert gzip.decompress(body) == (FRONTEND / "js" / "vendor" / "mermaid.min.js").read_bytes()


def test_serve_frontend_identity_without_accept_encoding():
    with _LiveServer() as port:
        resp, body = _get(port, "/css/style.css")
        assert resp.status == 200
        assert resp.getheader("Content-Encoding") is None
        assert body == (FRONTEND / "css" / "style.css").read_bytes()


def test_serve_frontend_leaves_png_uncompressed():
    with _LiveServer() as port:
        resp, body = _get(port, "/assets/logo.png", {"Accept-Encoding": "gzip"})
        assert resp.status == 200
        assert resp.getheader("Content-Encoding") is None
        assert body == (FRONTEND / "assets" / "logo.png").read_bytes()


def test_serve_frontend_index_is_no_store_and_compressed():
    with _LiveServer() as port:
        resp, body = _get(port, "/", {"Accept-Encoding": "gzip"})
        assert resp.status == 200
        assert resp.getheader("Content-Encoding") == "gzip"
        assert resp.getheader("Cache-Control") == "no-store, must-revalidate"
        # FIX4-SPEED: served index.html is comment-stripped (source
        # keeps its rationale comments; 13,458 -> 10,545 B gz).
        assert gzip.decompress(body) == serve_frontend._strip_html_comments(
            (FRONTEND / "index.html").read_bytes())


def test_serve_frontend_honours_if_modified_since():
    with _LiveServer() as port:
        resp, _ = _get(port, "/css/style.css")
        last_modified = resp.getheader("Last-Modified")
        assert last_modified
        resp2, body2 = _get(
            port, "/css/style.css", {"If-Modified-Since": last_modified, "Accept-Encoding": "gzip"}
        )
        assert resp2.status == 304, f"expected 304, got {resp2.status}"
        assert body2 == b""


def test_serve_frontend_small_files_not_compressed():
    # Files under 1 KB are not worth the CPU: served identity.
    # (js/features/settings/open.js is 497 B. The old fixture,
    # js/shared/offline.js, grew past 1 KB in P12-UI5 and now
    # correctly compresses — do not use it as the small fixture.)
    with _LiveServer() as port:
        resp, body = _get(port, "/js/features/settings/open.js",
                          {"Accept-Encoding": "gzip"})
        assert resp.status == 200
        assert resp.getheader("Content-Encoding") is None
        assert body == (FRONTEND / "js" / "features" / "settings"
                        / "open.js").read_bytes()


# ---------------------------------------------------------------------------
# Lazy vendor loading
# ---------------------------------------------------------------------------


def test_index_html_has_no_eager_mermaid_or_katex():
    text = INDEX_HTML.read_text(encoding="utf-8")
    assert "mermaid.min.js" not in text
    assert "katex.min.js" not in text
    assert "auto-render.min.js" not in text
    assert "katex.min.css" not in text
    # P11-PERF: highlight.js joined the lazy set (ensureHighlight).
    assert "highlight.min.js" not in text
    # The eager libs that must stay eager are still there.
    assert "js/vendor/marked.min.js" in text
    assert "js/vendor/purify.min.js" in text


def test_lazy_loaders_reference_vendored_files():
    text = MARKDOWN_JS.read_text(encoding="utf-8")
    assert "export function ensureMermaid()" in text
    assert "export function ensureKaTeX()" in text
    assert "export function ensureHighlight()" in text
    assert "await ensureMermaid()" in text  # renderMermaidSvg loads on use
    assert "ensureKaTeX()" in text  # enhanceMath upgrades on use
    assert "ensureHighlight()" in text  # enhanceCodeBlocks upgrades on use
    for rel in (
        "js/vendor/mermaid.min.js",
        "js/vendor/katex/katex.min.js",
        "js/vendor/katex/katex.min.css",
        "js/vendor/highlight.min.js",
    ):
        assert (FRONTEND / rel).is_file(), f"lazy loader target missing: {rel}"


def test_diagrams_editor_has_no_mermaid_dead_end():
    text = (FRONTEND / "js" / "features" / "create" / "diagrams.js").read_text(encoding="utf-8")
    assert "Mermaid is not loaded yet" not in text
    assert "window.mermaid" not in text


# ---------------------------------------------------------------------------
# Logo
# ---------------------------------------------------------------------------


def test_logo_is_resized_not_the_1_4mb_original():
    # PNG IHDR parsed directly: tests/conftest.py installs empty fake PIL
    # modules into sys.modules, so `from PIL import Image` cannot open the
    # real file here (OPT-3 precedent). IHDR: width/height big-endian at
    # bytes 16-24, colour type at byte 25 (6 = RGBA).
    logo = FRONTEND / "assets" / "logo.png"
    assert logo.stat().st_size < 100_000, f"logo.png is {logo.stat().st_size} B"
    with logo.open("rb") as handle:
        header = handle.read(33)
    assert header[:8] == b"\x89PNG\r\n\x1a\n"
    width, height = struct.unpack(">II", header[16:24])
    assert (width, height) == (256, 256), f"logo.png is {width}x{height}, expected 256x256"
    assert header[25] == 6, "logo.png is not RGBA (transparency lost)"


# ---------------------------------------------------------------------------
# /api/features dedup
# ---------------------------------------------------------------------------


def test_features_fetched_from_exactly_one_call_site():
    offenders = []
    for path in sorted(FRONTEND.rglob("*.js")):
        if "vendor" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        if "apiFetch('/features')" in text or 'apiFetch("/features")' in text:
            offenders.append(path.relative_to(_ROOT).as_posix())
    assert offenders == [FEATURES_JS.relative_to(_ROOT).as_posix()], (
        f"GET /api/features must live only in shared/features.js, found in: {offenders}"
    )


def test_shared_features_module_contract():
    text = FEATURES_JS.read_text(encoding="utf-8")
    assert "export function getFeatures(signal)" in text
    assert "export function invalidateFeatureCache()" in text
    assert "export function updateFeaturesCache(features)" in text
    # One in-flight request shared by concurrent callers.
    assert "inflightFeatures" in text
    assert "Promise.race" in text  # AbortSignal callers race, never cancel


def test_former_features_callers_use_the_shared_getter():
    # app.js dropped out in the sidebar-minimal round: it bootstraps
    # modules and never reads features itself; gating lives in the
    # feature modules. tabs.js stays: it re-exports the shared getter.
    expected = {
        "js/features/tabs/tabs.js": "getFeatures",
        "js/features/analytics/stream_metrics.js": "getFeatures",
        "js/features/home/home.js": "getFeatures",
        "js/features/image/image.js": "getFeatures",
        "js/features/learn/learn.js": "getFeatures",
        "js/features/palette/palette.js": "getFeatures",
        "js/features/routing/routes.js": "getFeatures",
        "js/features/settings/sections.js": "getFeatures",
        "js/features/settings/settings_page.js": "getFeatures",
        "js/features/teams/teams.js": "getFeatures",
        "js/features/voice/voice.js": "getFeatures",
    }
    for rel, symbol in expected.items():
        text = (FRONTEND / rel).read_text(encoding="utf-8")
        assert symbol in text, f"{rel} no longer uses the shared {symbol}"
        assert "shared/features.js" in text, f"{rel} does not import shared/features.js"


def test_toggle_posts_seed_the_shared_cache():
    # nav.js dropped out in the sidebar-minimal round: it has no feature
    # toggles anymore (tab actions go through openToolTab, not toggles).
    for rel in (
        "js/features/presets/presets.js",
        "js/features/settings/sections.js",
    ):
        text = (FRONTEND / rel).read_text(encoding="utf-8")
        assert "updateFeaturesCache" in text, f"{rel} toggle does not seed the cache"


# ---------------------------------------------------------------------------
# Launcher wiring
# ---------------------------------------------------------------------------


def test_start_py_uses_compression_server():
    text = START_PY.read_text(encoding="utf-8")
    assert "serve_frontend.py" in text
    assert '"-m", "http.server"' not in text and "'-m', 'http.server'" not in text
