"""Desktop shell tests (after-round-50, agent C).

Headless by design: the shell's window logic (JS bridge, port pick,
geometry clamp, single-instance lock, window state, backend command /
env, MASTER_KEY ensure, title-bar injection contract) is plain Python
with injectable seams, so it is verified here without a GUI. The real
window (pywebview/WebView2) can only be proved on a desktop machine —
these tests deliberately never claim that.

The load-bearing product rules pinned here:
- the browser never opens for Sangam itself (no webbrowser.open of the
  app anywhere in the shell; only user-clicked outside http/https
  links, validated in Python);
- a foreign app on port 8001 is never killed — another port is picked;
- a second launch attaches to the running backend, and its lock
  release cannot remove the first instance's lock;
- the title bar is frameless-window chrome: drag region, minimize /
  maximize / close through the bridge, theme tokens from Sangam
  itself, edge resize handles.
"""

from __future__ import annotations

import json
import os
import socket
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from desktop import shell  # noqa: E402
from desktop.titlebar import SPLASH_HTML, TITLEBAR_JS  # noqa: E402


class FakeWindow:
    def __init__(self):
        self.calls = []
        self.x, self.y, self.width, self.height = 10, 20, 1280, 820

    def minimize(self):
        self.calls.append(("minimize",))

    def maximize(self):
        self.calls.append(("maximize",))

    def restore(self):
        self.calls.append(("restore",))

    def destroy(self):
        self.calls.append(("destroy",))

    def move(self, x, y):
        self.calls.append(("move", x, y))
        self.x, self.y = x, y

    def resize(self, width, height):
        self.calls.append(("resize", width, height))
        self.width, self.height = width, height


# ------------------------------------------------------------ JS bridge


def test_bridge_controls_drive_the_window():
    bridge = shell.WindowBridge(opener=lambda _url: None)
    window = FakeWindow()
    bridge.bind(window)

    assert bridge.minimize_window() is True
    assert bridge.toggle_maximize() is True  # now maximized
    assert bridge.toggle_maximize() is False  # restored
    assert bridge.close_window() is True
    assert window.calls == [("minimize",), ("maximize",), ("restore",), ("destroy",)]


def test_bridge_is_safe_before_window_exists():
    bridge = shell.WindowBridge(opener=lambda _url: None)
    assert bridge.minimize_window() is False
    assert bridge.close_window() is False
    assert bridge.toggle_maximize() is False
    assert bridge.window_geometry() is None
    assert bridge.resize_to(1000, 700, 0, 0) is False


def test_bridge_geometry_and_resize_clamp_to_minimum():
    bridge = shell.WindowBridge(opener=lambda _url: None)
    window = FakeWindow()
    bridge.bind(window)

    assert bridge.window_geometry() == {"x": 10, "y": 20, "width": 1280, "height": 820}
    # Dragging the left edge far right: width clamps at the minimum and
    # the right edge stays anchored (x moves back by the shortfall).
    assert bridge.resize_to(400, 300, 500, 400) is True
    assert ("resize", shell.MIN_WIDTH, shell.MIN_HEIGHT) in window.calls
    move = [c for c in window.calls if c[0] == "move"][0]
    assert move[1] == 500 - (shell.MIN_WIDTH - 400)
    assert move[2] == 400 - (shell.MIN_HEIGHT - 300)
    # Garbage from JS never raises into the page.
    assert bridge.resize_to("wide", None, 0, 0) is False


def test_bridge_resize_refused_while_maximized():
    bridge = shell.WindowBridge(opener=lambda _url: None)
    bridge.bind(FakeWindow())
    bridge.toggle_maximize()
    assert bridge.resize_to(1000, 700, 0, 0) is False


def test_open_external_only_http_https_user_links():
    opened = []
    bridge = shell.WindowBridge(opener=opened.append)
    assert bridge.open_external("https://example.com/page") is True
    assert bridge.open_external("http://example.com") is True
    for refused in (
        "file:///etc/passwd",
        "javascript:alert(1)",
        "ms-msdt:/id",
        "data:text/html,hi",
        "",
        None,
        42,
        "https://",
        "//example.com",
    ):
        assert bridge.open_external(refused) is False, refused
    assert opened == ["https://example.com/page", "http://example.com"]


# ------------------------------------------------------------- no browser


def test_shell_never_opens_sangam_in_a_browser():
    source = (_ROOT / "desktop" / "shell.py").read_text(encoding="utf-8")
    # The only browser touch is the validated open_external opener.
    assert source.count("webbrowser.open") == 2  # docstring + opener
    assert "self._opener = opener or webbrowser.open" in source
    # No fallback: missing pywebview stops plainly instead of browsing.
    assert "has NOT opened in a browser instead" in source
    # The window loads the loopback app URL, nothing else.
    assert 'app_url = f"http://127.0.0.1:{port}"' in source


def test_titlebar_contract_drag_controls_theme_resize():
    js = TITLEBAR_JS
    assert "pywebview-drag-region" in js  # drag strip
    for method in (
        "minimize_window",
        "toggle_maximize",
        "close_window",
        "window_geometry",
        "resize_to",
        "open_external",
    ):
        assert method in js, method
    # Theme-aware from Sangam's own tokens, not hard-coded chrome.
    assert "var(--bg-surface" in js
    assert "var(--text-primary" in js
    assert "var(--bg-hover" in js
    # Windows-position controls: 46px wide, close goes red on hover.
    assert "width:46px" in js
    assert "#E81123" in js
    # Idempotent injection + maximized state sync + edge handles.
    assert "getElementById('sangam-titlebar')" in js
    assert "__sangamSetMaximized" in js
    assert "sg-resize" in js
    # App content is pushed below the bar, not covered by it.
    assert "padding-top:var(--sangam-titlebar-h)" in js
    assert "calc(100dvh - var(--sangam-titlebar-h))" in js


def test_splash_has_controls_and_status_hook():
    assert "pywebview-drag-region" in SPLASH_HTML
    assert "__sangamSplashStatus" in SPLASH_HTML
    assert "prefers-color-scheme: dark" in SPLASH_HTML
    # Small fixed splash: minimize/close only, no maximize; the
    # main window's title bar keeps all three controls.
    for label in ('aria-label="Minimize"', 'aria-label="Close"'):
        assert label in SPLASH_HTML
    assert 'aria-label="Maximize"' not in SPLASH_HTML
    assert 'id="sg-retry-main"' in SPLASH_HTML
    for label in ('aria-label="Minimize"', 'aria-label="Maximize"', 'aria-label="Close"'):
        assert label in TITLEBAR_JS


# ----------------------------------------------------------------- ports


def test_pick_port_prefers_8001_when_free():
    assert shell.pick_port(8001, free_fn=lambda _p, _h: True) == 8001


def test_pick_port_falls_back_without_killing_foreign_app():
    # Occupy a real port, then ask for it: a different, free port is
    # returned and the occupier is untouched.
    with socket.socket() as held:
        held.bind(("127.0.0.1", 0))
        held.listen(1)
        taken = held.getsockname()[1]
        picked = shell.pick_port(taken)
        assert picked != taken
        assert shell.port_free(picked)
        # The foreign listener still works — nothing was killed.
        with socket.create_connection(("127.0.0.1", taken), timeout=2):
            pass


def test_wait_for_backend_statuses():
    class Proc:
        def __init__(self, code):
            self._code = code

        def poll(self):
            return self._code

    tick = [0.0]

    def clock():
        tick[0] += 30.0
        return tick[0]

    assert (
        shell.wait_for_backend(8001, Proc(None), ready_fn=lambda _p: True, sleep_fn=lambda _s: None)
        == "ready"
    )
    assert (
        shell.wait_for_backend(8001, Proc(1), ready_fn=lambda _p: False, sleep_fn=lambda _s: None)
        == "backend_exited"
    )
    progress = []
    assert (
        shell.wait_for_backend(
            8001,
            Proc(None),
            timeout_s=100,
            ready_fn=lambda _p: False,
            sleep_fn=lambda _s: None,
            clock=clock,
            progress_fn=progress.append,
        )
        == "timeout"
    )
    assert progress  # plain progress was reported, never a silent hang


# ------------------------------------------------------- backend launching


def test_backend_command_checkout_reuses_start_py_entry():
    cmd = shell.backend_command("127.0.0.1", 8001, frozen=False, executable="python")
    assert cmd == [
        "python",
        "-m",
        "uvicorn",
        "backend.main:app",
        "--host",
        "127.0.0.1",
        "--port",
        "8001",
        "--log-level",
        "warning",
    ]


def test_backend_command_frozen_reinvokes_the_exe():
    cmd = shell.backend_command("0.0.0.0", 8123, frozen=True, executable="Sangam.exe")
    assert cmd == ["Sangam.exe", shell.BACKEND_FLAG, "--host", "0.0.0.0", "--port", "8123"]


def test_backend_env_checkout_mirrors_start_py(tmp_path):
    env = shell.backend_env(tmp_path, host="127.0.0.1", port=8001, frozen=False, base_env={})
    assert env["PYTHONPATH"].startswith(str(tmp_path / "mainfiles"))
    assert env["SANGAM_BOUND_HOST"] == "127.0.0.1"
    assert env["SANGAM_BOUND_PORT"] == "8001"
    assert env["SANGAM_TLS"] == "0"
    assert env["SANGAM_DESKTOP"] == "1"
    assert env["SANGAM_OPEN_URL"] == "http://127.0.0.1:8001"
    assert "DATABASE_URL" not in env  # checkout data does not move


def test_backend_env_frozen_keeps_data_in_sangamdata(tmp_path):
    env = shell.backend_env(tmp_path, host="0.0.0.0", port=9000, frozen=True, base_env={})
    data = tmp_path / "SangamData"
    assert str(data / "history" / "sangam.db") in env["DATABASE_URL"]
    assert env["UPLOAD_DIR"] == str(data / "uploads")
    assert env["LOCAL_MODELS_DIR"] == str(data / "models")
    assert env["WORKSPACE_ROOT"] == str(data / "workspace")
    assert env["CHROMA_DB_PATH"] == str(data / ".chromadb")
    # An operator-set override is respected, never clobbered.
    # Batch 22: a RELATIVE sqlite file keeps its name but is
    # anchored in SangamData — relative to the frozen backend's
    # working folder it landed in the program folder and was
    # lost when that folder was replaced on update.
    env2 = shell.backend_env(
        tmp_path,
        host="127.0.0.1",
        port=8001,
        frozen=True,
        base_env={"DATABASE_URL": "sqlite:///x.db"},
    )
    assert env2["DATABASE_URL"].endswith("/SangamData/x.db")


def test_lan_decision_matches_start_py(tmp_path):
    assert shell.lan_requested(tmp_path, [], {}) is False
    assert shell.lan_requested(tmp_path, ["--lan"], {}) is True
    assert shell.lan_requested(tmp_path, [], {"SANGAM_LAN": "1"}) is True
    assert shell.lan_requested(tmp_path, ["--no-lan"], {"SANGAM_LAN": "1"}) is False
    marker = tmp_path / "mainfiles" / "config" / "lan-enabled"
    marker.parent.mkdir(parents=True)
    marker.write_text("", encoding="utf-8")
    assert shell.lan_requested(tmp_path, [], {}) is True
    assert shell.lan_requested(tmp_path, ["--no-lan"], {}) is False


def test_ensure_master_key_generates_and_preserves(tmp_path, monkeypatch):
    monkeypatch.delenv("MASTER_KEY", raising=False)  # P51B95-D env key wins
    env_file = shell.ensure_master_key(tmp_path, frozen=True)
    text = env_file.read_text(encoding="utf-8")
    assert text.startswith("MASTER_KEY=")
    key = text.strip().split("=", 1)[1]
    assert len(key) >= 40
    # Second run keeps the same key (stored provider keys depend on it).
    shell.ensure_master_key(tmp_path, frozen=True)
    assert env_file.read_text(encoding="utf-8") == text


def test_ensure_master_key_repairs_empty_shadowing_line(tmp_path, monkeypatch):
    monkeypatch.delenv("MASTER_KEY", raising=False)  # P51B95-D env key wins
    (tmp_path / ".env").write_text("MASTER_KEY=real-key-value\nMASTER_KEY=\n", encoding="utf-8")
    shell.ensure_master_key(tmp_path, frozen=True)
    text = (tmp_path / ".env").read_text(encoding="utf-8")
    assert "MASTER_KEY=real-key-value" in text
    assert text.count("MASTER_KEY=") == 1


# ------------------------------------------------------ single instance


def test_instance_lock_attach_and_stale(tmp_path):
    lock = shell.InstanceLock(tmp_path)
    assert lock.existing_backend_port() is None  # no lock yet

    lock.path.write_text(json.dumps({"pid": 424242, "port": 8123}), encoding="utf-8")
    # Live pid + answering backend -> attach to that port.
    assert lock.existing_backend_port(pid_alive=lambda _pid: True, ready_fn=lambda _p: True) == 8123
    # Dead pid or silent backend -> stale, start fresh.
    assert (
        lock.existing_backend_port(pid_alive=lambda _pid: False, ready_fn=lambda _p: True) is None
    )
    assert (
        lock.existing_backend_port(pid_alive=lambda _pid: True, ready_fn=lambda _p: False) is None
    )
    # Corrupt lock never blocks startup.
    lock.path.write_text("not json", encoding="utf-8")
    assert lock.existing_backend_port() is None


def test_instance_lock_release_only_own_lock(tmp_path):
    first = shell.InstanceLock(tmp_path)
    first.claim(8001)
    second = shell.InstanceLock(tmp_path)
    second.release()  # never claimed: must not remove the first lock
    assert first.path.exists()
    first.release()
    assert not first.path.exists()


# ---------------------------------------------------------- window state


def test_window_state_roundtrip_and_validation(tmp_path):
    state = shell.load_window_state(tmp_path)
    assert state["width"] == shell.DEFAULT_WIDTH
    assert state["maximized"] is False

    shell.save_window_state(
        tmp_path, {"width": 100, "height": 99999, "x": 5, "y": 6, "maximized": True}
    )
    loaded = shell.load_window_state(tmp_path)
    assert loaded["width"] == shell.MIN_WIDTH  # clamped up
    assert loaded["height"] == 4320  # clamped down
    assert loaded["x"] == 5 and loaded["maximized"] is True

    (tmp_path / "desktop-window.json").write_text("{broken", encoding="utf-8")
    assert shell.load_window_state(tmp_path)["width"] == shell.DEFAULT_WIDTH


def test_clamp_geometry_keeps_opposite_edge_anchored():
    assert shell.clamp_geometry(1280, 820, 10, 20) == (1280, 820, 10, 20)
    width, height, x, y = shell.clamp_geometry(100, 100, 500, 500)
    assert (width, height) == (shell.MIN_WIDTH, shell.MIN_HEIGHT)
    assert x + width == 500 + 100  # right edge unchanged
    assert y + height == 500 + 100  # bottom edge unchanged


# ------------------------------------------------------------ packaging


def test_packaging_files_exist_and_are_honest():
    desktop = _ROOT / "desktop"
    for name in (
        "shell.py",
        "titlebar.py",
        "sangam_desktop.py",
        "Sangam.spec",
        "requirements-desktop.txt",
        "build-desktop.bat",
        "build-desktop.ps1",
        "build-desktop.sh",
        "README.md",
    ):
        assert (desktop / name).is_file(), name
    spec = (desktop / "Sangam.spec").read_text(encoding="utf-8")
    assert 'name="Sangam"' in spec
    assert "console=False" in spec  # no terminal window
    assert '"frontend"' in spec  # UI bundled same-origin
    bat = (desktop / "build-desktop.bat").read_text(encoding="utf-8")
    assert "build-desktop.ps1" in bat
    # Double-click friendly: window stays open on success AND failure,
    # plain final status, log named. (Owner defect 2026-12-20: the
    # window closed before the error could be read, dist left empty.)
    assert "pause" in bat
    assert "BUILD FAILED" in bat and "desktop-build.log" in bat
    ps1 = (desktop / "build-desktop.ps1").read_text(encoding="utf-8")
    # Step output is shown AND appended to the log. Not Tee-Object:
    # PowerShell 5.1 rejects Tee-Object -LiteralPath with -Append
    # (AmbiguousParameterSet, owner build 2026-12-21).
    assert "Tee-Object" not in ps1 and "desktop-build.log" in ps1
    assert "Add-Content -LiteralPath $Log -Value $Line" in ps1
    assert "Read-Host" in ps1  # pause on done and on failure
    assert "BUILD FAILED" in ps1
    # Proof, not trust: finished exe in dist is verified after build.
    assert 'dist\\Sangam\\Sangam.exe' in ps1
    assert "LastWriteTime" in ps1
    # Plain preflight: supported Python + free disk + not running.
    assert '"3.11", "3.12"' in ps1
    assert "4GB" in ps1
    # Spec hardens the copy stage that left dist empty.
    assert "_deduped" in spec
    assert "Copying the finished app into dist" in spec
    readme = (desktop / "README.md").read_text(encoding="utf-8")
    assert "desktop\\build-desktop.bat" in readme
    # Honest limits are written down, not hidden.
    assert "does not cross-compile" in readme
    assert "SmartScreen" in readme


def test_backend_banner_never_says_browser_in_desktop_mode():
    sys.path.insert(0, str(_ROOT / "mainfiles"))
    from backend.main import startup_banner

    desktop = startup_banner({"SANGAM_DESKTOP": "1", "SANGAM_OPEN_URL": "http://127.0.0.1:8001"})
    assert desktop == "Sangam is running in its desktop window."
    web = startup_banner({"SANGAM_OPEN_URL": "http://127.0.0.1:5500"})
    assert "in your browser" in web  # web mode wording unchanged


def test_desktop_icon_is_a_real_multi_size_windows_ico():
    """Owner defect 2026-12-20: PyInstaller died converting
    mainfiles/frontend/favicon.ico — SVG markup with an .ico name —
    leaving dist empty. The desktop icon must be a genuine ICO."""
    import struct

    ico = _ROOT / "desktop" / "Sangam.ico"
    data = ico.read_bytes()
    reserved, kind, count = struct.unpack_from("<HHH", data, 0)
    assert (reserved, kind) == (0, 1)  # ICO magic, not SVG/PNG
    assert count >= 5
    sizes = set()
    for i in range(count):
        entry = 6 + i * 16
        width, height = data[entry], data[entry + 1]
        planes, bpp = struct.unpack_from("<HH", data, entry + 4)
        size, offset = struct.unpack_from("<II", data, entry + 8)
        assert (planes, bpp) == (1, 32)
        assert 0 < offset < len(data) and offset + size <= len(data)
        # Batch 8: classic DIB entries below 256px, PNG only at 256
        # (Microsoft guidance; .NET Framework System.Drawing
        # mishandles PNG frames in icons). Width 0 means 256.
        if width == 0:
            assert data[offset:offset + 8] == b"\x89PNG\r\n\x1a\n"
        else:
            assert struct.unpack_from("<I", data, offset)[0] == 40
        sizes.add((width or 256, height or 256))
    assert {(16, 16), (32, 32), (48, 48), (256, 256)} <= sizes
    # Spec + shell use this icon, never the SVG favicon.
    spec = (_ROOT / "desktop" / "Sangam.spec").read_text(encoding="utf-8")
    assert '"desktop" / "Sangam.ico"' in spec
    assert 'MAINFILES / "frontend" / "favicon.ico"' not in spec
    shell_src = (_ROOT / "desktop" / "shell.py").read_text(encoding="utf-8")
    assert '"Sangam.ico"' in shell_src
    assert '"favicon.ico"' not in shell_src


def test_frozen_backend_import_is_direct_not_by_string():
    """Owner defect 2026-12-20: exe launched, died 'No module named
    backend' — uvicorn imported backend.main:app by string, invisible
    to PyInstaller. The shell must import the app object directly and
    the spec must put mainfiles/ on sys.path before collecting, loudly."""
    shell_src = (_ROOT / "desktop" / "shell.py").read_text(encoding="utf-8")
    assert "from backend.main import app" in shell_src
    assert 'uvicorn.run("backend.main:app"' not in shell_src
    assert "_plain_startup_error" in shell_src  # no traceback pop-up
    spec = (_ROOT / "desktop" / "Sangam.spec").read_text(encoding="utf-8")
    assert "sys.path.insert(0, str(MAINFILES))" in spec
    assert spec.index("sys.path.insert(0, str(MAINFILES))") < spec.index(
        "_backend_modules = collect_submodules")
    assert '"backend.main" not in _backend_modules' in spec  # loud, not pass
    # String-loaded DB driver must be a hidden import (frozen launch
    # died in lifespan without it, Linux proof 2026-12-20).
    assert '"aiosqlite"' in spec


def test_desktop_icon_is_current_in_app_logo_and_old_favicon_gone():
    """Owner 2026-12-20: icon was the very old three-node logo; use the
    current in-app logo (assets/logo.png / icon-512.png). The stale
    SVG-as-.ico favicon is removed, index points at the real logo.
    Batch 6 follow-up: taskbar icon was a small black blur, so the
    .ico is now the cropped current mark on a chalk tile, rendered
    per size by desktop/make_icon.py from icon-512.png — it no
    longer pixel-matches the whole padded canvas, by design."""
    assert not (_ROOT / "mainfiles/frontend/favicon.ico").exists()
    index = (_ROOT / "mainfiles/frontend/index.html").read_text(encoding="utf-8")
    assert 'rel="icon" type="image/png" href="assets/logo.png"' in index
    gen = (_ROOT / "desktop" / "make_icon.py").read_text(encoding="utf-8")
    assert "icon-512.png" in gen and "getbbox" in gen
    # Inspect in a subprocess: the suite stubs PIL in-process.
    import subprocess
    code = (
        "from PIL import Image;"
        f"ico=Image.open(r'{_ROOT / 'desktop' / 'Sangam.ico'}');"
        # Batch 7: full DPI ladder (exact pin in p51b7a tests).
        "assert {(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),"
        "(256,256)} <= set(ico.info['sizes']);"
        "ico.size=(16,16); im=ico.convert('RGBA');"
        "dark=sum(1 for px in im.getdata() if px[3]>200 and sum(px[:3])/3<80);"
        "light=sum(1 for px in im.getdata() if px[3]>200 and sum(px[:3])/3>200);"
        "print(dark,light); raise SystemExit(0 if dark>=30 and light>dark else 1)"
    )
    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0


def test_frozen_code_run_sandbox_reinvokes_exe():
    """Frozen launch 2026-12-20: code Run spawned `Sangam.exe -I -c …`
    and died on the shell's argparse. Frozen sandbox must re-invoke
    the exe with --sangam-sandbox; checkout keeps python -I -c."""
    shell_src = (_ROOT / "desktop" / "shell.py").read_text(encoding="utf-8")
    assert 'SANDBOX_FLAG = "--sangam-sandbox"' in shell_src
    assert "_CHILD_RUNNER" in shell_src
    tools = (_ROOT / "mainfiles/backend/programmatic_tools.py").read_text(
        encoding="utf-8")
    assert '"--sangam-sandbox"' in tools
    assert 'getattr(sys, "frozen", False)' in tools


def test_titlebar_is_one_chrome_style_merged_tab_row():
    """Owner 2026-12-20: desktop like Chrome — tabs in the top row,
    minimize/maximize/close at the right end of the SAME row, one
    merged bar, no duplicate title bar + tab bar."""
    from desktop.titlebar import TITLEBAR_JS
    assert "insertBefore(tabStrip" in TITLEBAR_JS  # real strip moved
    assert "sg-tabs-hidden" in TITLEBAR_JS  # welcome/login: no tabs
    assert "#sangam-titlebar #tabStrip" in TITLEBAR_JS


# ------------------------------------------------------- P51-A premium


def test_clamp_to_screens_rescues_offscreen_window():
    state = {"width": 1280, "height": 820, "x": 4000, "y": 200, "maximized": False}
    out = shell.clamp_to_screens(state, [(0, 0, 1920, 1080)])
    assert out["x"] >= 0 and out["x"] + out["width"] <= 1920
    assert out["y"] >= 0 and out["y"] + out["height"] <= 1080
    # Reachable window (second monitor) is left exactly where it was.
    on_second = {"width": 1000, "height": 700, "x": 2000, "y": 100, "maximized": False}
    assert shell.clamp_to_screens(on_second, [(0, 0, 1920, 1080), (1920, 0, 1920, 1080)]) == on_second
    # Unknown screens / no saved position: untouched, never a crash.
    assert shell.clamp_to_screens(state, []) == state
    assert shell.clamp_to_screens({**state, "x": None}, [(0, 0, 800, 600)])["x"] is None
    # Title bar above the screen top is not grabbable -> rescued.
    above = {**state, "x": 100, "y": -500}
    assert shell.clamp_to_screens(above, [(0, 0, 1920, 1080)])["y"] >= 0


def test_merge_closing_state_maximized_keeps_restore_geometry():
    previous = {"width": 1100, "height": 700, "x": 50, "y": 60, "maximized": False}
    full = {"width": 1920, "height": 1040, "x": 0, "y": 0}
    merged = shell.merge_closing_state(previous, full, maximized=True)
    assert merged == {**previous, "maximized": True}  # restore size kept
    normal = shell.merge_closing_state(previous, full, maximized=False)
    assert normal["width"] == 1920 and normal["maximized"] is False
    forgotten = shell.merge_closing_state(previous, full, maximized=True, remember=False)
    assert forgotten == {"width": shell.DEFAULT_WIDTH, "height": shell.DEFAULT_HEIGHT,
                         "x": None, "y": None, "maximized": False}


def test_desktop_prefs_validated_and_bridge_allowlist(tmp_path):
    assert shell.load_desktop_prefs(tmp_path) == shell.DESKTOP_PREF_DEFAULTS
    (tmp_path / "desktop-prefs.json").write_text(
        json.dumps({"always_on_top": True, "start_maximized": "yes", "evil": True}),
        encoding="utf-8")
    prefs = shell.load_desktop_prefs(tmp_path)
    assert prefs["always_on_top"] is True
    assert prefs["start_maximized"] is False  # non-bool dropped
    assert "evil" not in prefs

    saved = []
    bridge = shell.WindowBridge(opener=lambda _u: None, prefs=prefs,
                                prefs_sink=saved.append)
    window = FakeWindow()
    window.on_top = False
    bridge.bind(window)
    assert bridge.set_desktop_pref("always_on_top", False)["always_on_top"] is False
    assert window.on_top is False  # applied live
    assert saved and saved[-1]["always_on_top"] is False
    # Allowlist + bool only: junk from the page changes nothing.
    assert bridge.set_desktop_pref("evil", True) == bridge.get_desktop_prefs()
    assert bridge.set_desktop_pref("start_maximized", 1)["start_maximized"] is False


def test_bridge_fullscreen_guarded_and_blocks_resize():
    bridge = shell.WindowBridge(opener=lambda _u: None)
    assert bridge.toggle_fullscreen() is False  # no window yet
    window = FakeWindow()
    bridge.bind(window)
    assert bridge.toggle_fullscreen() is False  # backend without it: truthful
    window.toggle_fullscreen = lambda: window.calls.append(("fullscreen",))
    assert bridge.toggle_fullscreen() is True
    assert bridge.resize_to(1000, 700, 0, 0) is False  # no resize in fullscreen
    assert bridge.toggle_fullscreen() is False


def test_titlebar_premium_contract():
    js = TITLEBAR_JS
    # Empty row space drags + double-click maximises (Chrome row).
    assert "sg-spacer pywebview-drag-region" in js
    assert "insertBefore(tabStrip, bar.querySelector('.sg-controls'))" in js
    # Inactive window quiets the chrome only.
    assert "sg-window-inactive" in js
    # Right-click desktop settings menu, tabs keep their own menu.
    assert "sg-window-menu" in js and "get_desktop_prefs" in js
    assert "set_desktop_pref" in js and 'closest(\'[role="tab"], .tab-add\')' in js
    for label in ("Always on top", "Start maximized", "Remember window size and place"):
        assert label in js
    # Desktop-only Chrome keys; Ctrl+W closes a tab, never the app.
    assert "'F11'" in js and "toggle_fullscreen" in js
    assert "key === 't'" in js and "key === 'w'" in js and "ev.key === 'Tab'" in js
    assert "data-sg-desktop-keys" in js  # discoverable in shortcuts list
    # Splash failure is a plain state, not a forever spinner.
    assert 'aria-live="polite"' in SPLASH_HTML
    assert "kind === 'error'" in SPLASH_HTML and "sg-close-main" in SPLASH_HTML
