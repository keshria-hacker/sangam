"""Phase 51 batch 15 agent D: desktop/structure/frozen.

NEW defects found and fixed this batch:
1. window_geometry masked a minimized 0x0 report as the default
   1280x820, defeating merge_closing_state's implausible guard, so
   closing minimized overwrote saved size/place with 1280x820 at
   0,0. Geometry is truthful now; restore captures only plausible
   rectangles and a polluted previous falls back to the default.
2. Frozen, _window_icon/_splash_html checked the checkout paths
   (desktop/Sangam.ico, mainfiles/...) before the bundle, so a
   stale folder beside the exe put the OLD mark back on the
   taskbar/splash. Frozen now prefers _internal.
3. The spec's never-bundle/dev-page checks were case-sensitive
   and missed secret/debug files: on a Windows build machine
   Gateway.json / LAN-ENABLED (the same files the backend reads),
   test_probe.HTML, and any .env*/*.key/*.pem/log/backup inside
   frontend/config shipped in the bundle. All blocked now.

Top row/icon re-verified: 40px merged row, tab strip before
46px minimize/maximize/close, no written Sangam in the bar,
ICO ladder exact at every standard DPI step. Windows
GUI/taskbar cannot run in this VM; owner's rebuild is the
proof. Frozen Linux first-open is proved separately in
docs/planning/phase51/P51B15-D.md.
"""

from __future__ import annotations

import base64
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from desktop import shell  # noqa: E402
from desktop.titlebar import TITLEBAR_JS  # noqa: E402


class _Win:
    def __init__(self, x=0, y=0, width=0, height=0):
        self.x, self.y, self.width, self.height = x, y, width, height


def test_closing_minimized_zero_size_keeps_saved_geometry():
    bridge = shell.WindowBridge(opener=lambda _url: None)
    bridge.bind(_Win(x=0, y=0, width=0, height=0))  # minimized report
    geo = bridge.window_geometry()
    assert geo == {"x": 0, "y": 0, "width": 0, "height": 0}
    previous = {"width": 1100, "height": 700, "x": 30, "y": 40}
    merged = shell.merge_closing_state(previous, geo, maximized=False)
    assert merged == {**previous, "maximized": False}
    # A previous already polluted with the sentinel/zero rectangle
    # falls back to the calm default, never re-saves the pollution.
    polluted = {"width": 0, "height": 0, "x": -32000, "y": -32000}
    merged = shell.merge_closing_state(polluted, geo, maximized=True)
    assert merged == {"width": shell.DEFAULT_WIDTH,
                      "height": shell.DEFAULT_HEIGHT,
                      "x": None, "y": None, "maximized": True}
    # Not-yet-laid-out (None) still defaults; ordinary size truthful.
    bridge.bind(_Win(x=5, y=6, width=None, height=None))
    assert bridge.window_geometry()["width"] == shell.DEFAULT_WIDTH
    bridge.bind(_Win(x=5, y=6, width=900, height=600))
    assert bridge.window_geometry() == {
        "x": 5, "y": 6, "width": 900, "height": 600}


def test_frozen_prefers_bundled_icon_and_splash_logo(tmp_path):
    ico = (_ROOT / "desktop" / "Sangam.ico").read_bytes()
    for rel in ("desktop/Sangam.ico", "_internal/Sangam.ico"):
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(ico)
    assert shell._window_icon(tmp_path, frozen=True).endswith(
        str(Path("_internal") / "Sangam.ico"))
    assert shell._window_icon(tmp_path, frozen=False).endswith(
        str(Path("desktop") / "Sangam.ico"))

    def png(tag: bytes) -> bytes:
        return (b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + tag
                + b"IEND\xaeB`\x82")

    stale, current = png(b"stale-old-logo"), png(b"current-logo!")
    for home, raw in (("mainfiles", stale), ("_internal", current)):
        p = tmp_path / home / "frontend" / "assets" / "icon-512.png"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(raw)
    frozen_html = shell._splash_html(tmp_path, frozen=True)
    assert base64.b64encode(current).decode() in frozen_html
    assert base64.b64encode(stale).decode() not in frozen_html
    source_html = shell._splash_html(tmp_path, frozen=False)
    assert base64.b64encode(stale).decode() in source_html


def test_spec_never_bundles_case_variants_or_secret_files(tmp_path):
    spec = (_ROOT / "desktop" / "Sangam.spec").read_text(encoding="utf-8")
    start = spec.index("_NEVER_BUNDLE = {")
    end = spec.index("datas = _tree_datas")
    ns: dict = {"Path": Path}
    exec(spec[start:end], ns)  # noqa: S102 - the spec's own code

    config = tmp_path / "config"
    for rel in ("providers.yaml", "Gateway.json", "LAN-ENABLED",
                ".env", ".env.local", "lan-cert/KEY.PEM",
                "skills/api-design/SKILL.md",
                "skills/my-private/SKILL.md", "notes.bak"):
        p = config / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x", encoding="utf-8")
    got = {str(Path(s).relative_to(config))
           for s, _ in ns["_tree_datas"](config, "config")}
    assert got == {"providers.yaml",
                   str(Path("skills/api-design/SKILL.md"))}

    frontend = tmp_path / "frontend"
    for rel in ("index.html", "test_probe.HTML", "js/test_probe.JS",
                ".env", "debug.log", "assets/logo.png", "js/app.js"):
        p = frontend / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x", encoding="utf-8")
    got = {str(Path(s).relative_to(frontend))
           for s, _ in ns["_tree_datas"](frontend, "frontend")}
    assert got == {"index.html", str(Path("assets/logo.png")),
                   str(Path("js/app.js"))}


def test_top_row_icon_and_no_browser_rules_held():
    assert "--sangam-titlebar-h:40px" in TITLEBAR_JS
    assert TITLEBAR_JS.index("tabStrip") < TITLEBAR_JS.index("sg-controls")
    assert ">Sangam<" not in TITLEBAR_JS.split("sg-controls")[0]
    assert "#sangam-titlebar button{width:46px" in TITLEBAR_JS
    raw = (_ROOT / "desktop" / "Sangam.ico").read_bytes()
    count = int.from_bytes(raw[4:6], "little")
    sizes = {raw[6 + 16 * i] or 256 for i in range(count)}
    assert {16, 20, 24, 32, 40, 48, 64, 96, 128, 192, 256} <= sizes
    assert shell._ico_is_valid(_ROOT / "desktop" / "Sangam.ico")
    shell_src = (_ROOT / "desktop" / "shell.py").read_text(encoding="utf-8")
    assert 'webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = False' \
        in shell_src
    assert shell_src.count("opener or webbrowser.open") == 1
    assert "frameless=True" in shell_src
