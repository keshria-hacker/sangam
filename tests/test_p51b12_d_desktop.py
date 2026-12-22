"""Phase 51 batch 12 agent D: desktop/taskbar/structure/frozen.

NEW defects found by execution and fixed this batch:
1. Rebuilding wiped user data: PyInstaller's COLLECT deletes
   dist/Sangam wholesale, and the documented run location is
   dist/Sangam — so SangamData (chats/uploads/models) and .env
   (MASTER_KEY) inside it were deleted by every rebuild (proved
   with a real PyInstaller build). Both build scripts now move
   them aside and restore them, on failure too.
2. open_external opened Sangam in the browser via a backslash
   authority (http://127.0.0.1:8001\\@evil.example/ — WHATWG reads
   host 127.0.0.1:8001, urlparse read evil.example), raised
   ValueError into JS on an invalid bracketed host instead of
   refusing, and let 6to4/NAT64 embedded-loopback hosts through.
3. First launch on a small/high-scaling screen opened the
   1280x820 default wider/taller than the screen (controls
   off-screen): clamp_to_screens skipped x/y=None geometry.
   effective_min_size also mixed widest+tallest across monitors,
   fitting neither.
4. Closing while full-screen saved the whole-monitor rectangle
   as the restore geometry; closing while minimized saved the
   Windows -32000 sentinel position and taskbar-button size.
5. LAN toggle marker + TLS cert/key still lived in the frozen
   program folder (_internal/config), lost on update.

Taskbar icon/top row re-verified unchanged (26-entry ladder,
40px merged row, controls right, no written Sangam). Windows GUI
cannot run in this VM; owner's rebuilt .exe is the proof.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from desktop import shell  # noqa: E402
from desktop.titlebar import TITLEBAR_JS  # noqa: E402


def test_build_scripts_preserve_sangamdata_and_env_across_rebuild():
    ps1 = (_ROOT / "desktop" / "build-desktop.ps1").read_text(
        encoding="utf-8")
    sh = (_ROOT / "desktop" / "build-desktop.sh").read_text(
        encoding="utf-8")
    # Preserve runs before anything that deletes dist/Sangam
    # (partial-dist removal and PyInstaller), restore on failure
    # (Fail / EXIT trap) and after a successful build.
    # -LiteralPath form since P51B76-D (stale pin fixed P51B79-D:
    # the old substring matched nothing on the base either).
    # Partial-dist removal goes through the junction-safe helper
    # now (P51B87-G re-pin; preserve still runs first).
    assert ps1.index("Preserve-UserData\n") < ps1.index(
        "Remove-TreeItem $DistDir")
    assert ps1.index("Preserve-UserData\n") < ps1.index(
        '"-m", "PyInstaller"')
    assert "function Fail" in ps1 and "Restore-UserData" in ps1.split(
        "function Fail", 1)[1].split("}", 1)[0]
    assert ps1.rindex("Restore-UserData") > ps1.index(
        '"-m", "PyInstaller"')
    assert '"SangamData", ".env"' in ps1
    assert sh.index("mv \"dist/Sangam/$item\"") < sh.index(
        "PyInstaller --noconfirm")
    assert "trap restore_user_data EXIT" in sh
    assert "SangamData .env" in sh


def test_open_external_backslash_and_bad_bracket_hosts():
    opened = []
    bridge = shell.WindowBridge(
        opener=lambda url: opened.append(url) or True)
    bridge.app_port = 8001
    # WHATWG: backslash ends the authority — Sangam itself.
    assert bridge.open_external(
        "http://127.0.0.1:8001\\@evil.example/") is False
    assert bridge.open_external(
        "http://localhost:8001\\@evil.example/") is False
    # Embedded-loopback IPv6 forms are this machine, not remote.
    assert bridge.open_external(
        "http://[2002:7f00:1::]:8001/") is False
    assert bridge.open_external(
        "http://[64:ff9b::7f00:1]:8001/") is False
    # Invalid bracketed host: plain refusal, never a raise.
    assert bridge.open_external(
        "http://[::ffff:127.1]:8001/") is False
    assert bridge.open_external("http://[::1:8001/") is False
    assert opened == []
    # Legitimate links still open, including a backslash path on
    # a real outside host and public embedded-IPv4 forms.
    assert bridge.open_external(
        "http://example.com\\@127.0.0.1:8001/") is True
    assert bridge.open_external(
        "http://[2002:808:808::]:8001/") is True
    assert bridge.open_external("https://example.com/docs") is True
    assert len(opened) == 3


def test_first_launch_size_clamped_and_min_size_per_screen():
    # First launch / remember-off: x/y None, default size must
    # still fit a 1366x768 @175% screen (~780x439 logical).
    state = {"width": 1280, "height": 820, "x": None, "y": None,
             "maximized": False}
    clamped = shell.clamp_to_screens(state, [(0, 0, 780, 439)])
    assert (clamped["width"], clamped["height"]) == (780, 439)
    assert clamped["x"] is None and clamped["y"] is None
    # A big enough screen leaves the default alone.
    clamped = shell.clamp_to_screens(state, [(0, 0, 1920, 1080)])
    assert (clamped["width"], clamped["height"]) == (1280, 820)
    # Widest+tallest across different monitors fit neither; the
    # minimum must come from one real screen.
    width, height = shell.effective_min_size(
        [(0, 0, 1920, 400), (1920, 0, 800, 1080)])
    assert (width, height) == (800, 560)
    assert shell.effective_min_size([(0, 0, 780, 439)]) == (780, 439)
    assert shell.effective_min_size([]) == (860, 560)


def test_closing_fullscreen_or_minimized_keeps_restore_geometry():
    previous = {"width": 1280, "height": 820, "x": 10, "y": 10}
    monitor = {"width": 1920, "height": 1080, "x": 0, "y": 0}
    merged = shell.merge_closing_state(
        previous, monitor, maximized=False, fullscreen=True)
    assert merged == {**previous, "maximized": False}
    minimized = {"width": 160, "height": 28, "x": -32000, "y": -32000}
    merged = shell.merge_closing_state(
        previous, minimized, maximized=False)
    assert merged == {**previous, "maximized": False}
    # Ordinary closing geometry is still saved as-is.
    normal = {"width": 1100, "height": 700, "x": 30, "y": 40}
    merged = shell.merge_closing_state(
        previous, normal, maximized=False)
    assert merged == {**normal, "maximized": False}


def test_lan_marker_and_cert_live_in_sangamdata_when_frozen(tmp_path):
    root = tmp_path / "SangamApp"
    env = shell.backend_env(root, host="127.0.0.1", port=8001,
                            frozen=True, base_env={})
    data = root / "SangamData"
    assert env["SANGAM_LAN_MARKER_PATH"] == str(
        data / "config" / "lan-enabled")
    assert env["SANGAM_LAN_CERT_DIR"] == str(
        data / "config" / "lan-cert")
    # The backend module honours both overrides (fresh import).
    probe_env = {**os.environ, "TEST_MODE": "1",
                 "SANGAM_LAN_MARKER_PATH": env["SANGAM_LAN_MARKER_PATH"],
                 "SANGAM_LAN_CERT_DIR": env["SANGAM_LAN_CERT_DIR"],
                 "PYTHONPATH": str(_ROOT / "mainfiles")}
    out = subprocess.run(
        [sys.executable, "-c",
         "from backend import lan_pairing as lp;"
         "print(lp.LAN_MARKER_FILE); print(lp.CERT_DIR);"
         "lp.sync_lan_marker(True);"
         "import pathlib; print(pathlib.Path("
         "lp.LAN_MARKER_FILE).exists());"
         "lp.sync_lan_marker(False);"
         "print(pathlib.Path(lp.LAN_MARKER_FILE).exists())"],
        check=False, capture_output=True, text=True, env=probe_env,
        timeout=120)
    assert out.returncode == 0, out.stderr[-2000:]
    lines = out.stdout.strip().splitlines()
    assert lines[0] == env["SANGAM_LAN_MARKER_PATH"]
    assert lines[1] == env["SANGAM_LAN_CERT_DIR"]
    assert lines[2:] == ["True", "False"]


def test_top_row_browser_and_icon_rules_held():
    assert "--sangam-titlebar-h:40px" in TITLEBAR_JS
    assert "#sg-close" in TITLEBAR_JS and "#tabStrip" in TITLEBAR_JS
    assert ">Sangam<" not in TITLEBAR_JS
    source = (_ROOT / "desktop" / "shell.py").read_text(
        encoding="utf-8")
    # Only the opener default (plus the docstring mention).
    assert source.count("= opener or webbrowser.open") == 1
    assert source.count("webbrowser.open(") == 0
    assert 'webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = False' \
        in source
    raw = (_ROOT / "desktop" / "Sangam.ico").read_bytes()
    count = int.from_bytes(raw[4:6], "little")
    sizes = [raw[6 + 16 * i] or 256 for i in range(count)]
    assert count == 26 and sizes[0] == 16 and sizes[-1] == 256
