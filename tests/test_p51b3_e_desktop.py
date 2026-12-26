"""Phase 51 batch 3 agent E: desktop/structure/frozen depth.

Pins NEW defects found after batch 2 (docs/planning/phase51/P51B3-E.md):
bridge raising into JS, Sangam opening in the browser via a localhost
alias, dead-backend attach hang, master-key comment/race, --port hang,
generic "S" instead of the current logo, frozen stores leaking into
the bundle, tasklist PID substring, stale restore geometry, fullscreen
desync after reload, title-bar menu double-open.
"""

from __future__ import annotations

import json
import os
import stat
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from desktop import shell  # noqa: E402
from desktop.titlebar import SPLASH_HTML, TITLEBAR_JS, splash_html  # noqa: E402


class _BoomWindow:
    x, y, width, height = 10, 20, 1280, 820

    def minimize(self):
        raise RuntimeError("no window")

    def maximize(self):
        raise RuntimeError("no window")

    def restore(self):
        raise RuntimeError("no window")

    def destroy(self):
        raise RuntimeError("no window")

    def move(self, *_a):
        raise RuntimeError("no window")

    def resize(self, *_a):
        raise RuntimeError("no window")


def test_bridge_never_raises_into_js():
    bridge = shell.WindowBridge(opener=lambda _u: (_ for _ in ()).throw(OSError()))
    bridge.bind(_BoomWindow())
    assert bridge.minimize_window() is False
    assert bridge.toggle_maximize() is False  # state stays truthful
    assert bridge.maximized is False
    assert bridge.close_window() is False
    assert bridge.resize_to(1000, 700, 0, 0, "se") is False
    assert bridge.open_external("https://example.com") is False
    assert bridge.resize_to(True, 700, 0, 0, "se") is False


def test_open_external_refuses_sangam_itself_via_localhost_alias():
    opened = []
    bridge = shell.WindowBridge(opener=opened.append)
    bridge.app_port = 8001
    for url in ("http://127.0.0.1:8001/", "http://localhost:8001/chat",
                "http://[::1]:8001/"):
        assert bridge.open_external(url) is False, url
    # A different local dev server is still a legitimate outside link.
    assert bridge.open_external("http://localhost:3000/") is True
    assert bridge.open_external("https://example.com/") is True
    assert opened == ["http://localhost:3000/", "https://example.com/"]


def test_restore_geometry_captured_at_maximize():
    class Win(_BoomWindow):
        def maximize(self):
            pass

        def restore(self):
            pass

    bridge = shell.WindowBridge(opener=lambda _u: None)
    win = Win()
    win.x, win.y, win.width, win.height = 100, 80, 1100, 700
    bridge.bind(win)
    assert bridge.toggle_maximize() is True
    assert bridge.restore_geometry == {
        "x": 100, "y": 80, "width": 1100, "height": 700}
    merged = shell.merge_closing_state(
        bridge.restore_geometry,
        {"x": 0, "y": 0, "width": 1920, "height": 1080},
        maximized=True)
    assert merged["width"] == 1100 and merged["maximized"] is True


def test_lock_records_backend_pid_and_detects_dead_backend(tmp_path):
    lock = shell.InstanceLock(tmp_path)
    assert lock.claim(8001) is True
    assert lock.backend_dead() is False  # not recorded yet = starting
    lock.set_backend_pid(999999)
    assert lock.record()["backend_pid"] == 999999
    assert lock.backend_dead(pid_alive=lambda _pid: False) is True
    assert lock.backend_dead(pid_alive=lambda _pid: True) is False
    lock.release()


def test_lock_record_rejects_garbage_port(tmp_path):
    (tmp_path / "desktop-instance.json").write_text(
        json.dumps({"pid": 123, "port": 99999}), encoding="utf-8")
    lock = shell.InstanceLock(tmp_path)
    assert lock.record() is None
    assert lock.existing_backend_port(
        pid_alive=lambda _p: True, ready_fn=lambda _p: True) is None


def test_tasklist_pid_match_is_exact():
    csv_text = '"Sangam.exe","1234","Console","1","50,000 K"\r\n'
    assert shell._tasklist_has_pid(csv_text, 123) is False
    assert shell._tasklist_has_pid(csv_text, 1234) is True
    assert shell._tasklist_has_pid('"x.exe","50","Console","1","123 K"', 123) is False


def test_master_key_comment_only_value_is_empty(tmp_path, monkeypatch):
    monkeypatch.delenv("MASTER_KEY", raising=False)  # P51B95-D env key wins
    (tmp_path / ".env").write_text("MASTER_KEY= # fill me in\nOTHER=1\n", encoding="utf-8")
    shell.ensure_master_key(tmp_path, frozen=True)
    text = (tmp_path / ".env").read_text(encoding="utf-8")
    key_line = [ln for ln in text.splitlines() if ln.startswith("MASTER_KEY=")][0]
    assert len(key_line.split("=", 1)[1]) >= 40
    assert "OTHER=1" in text
    if os.name != "nt":
        mode = stat.S_IMODE((tmp_path / ".env").stat().st_mode)
        assert mode == 0o600


def test_frozen_env_redirects_history_stores_to_sangamdata(tmp_path):
    env = shell.backend_env(tmp_path, host="127.0.0.1", port=8001,
                            frozen=True, base_env={})
    data = tmp_path / "SangamData"
    for key in ("SANGAM_ARTIFACT_RENDER_CHECK_STORE",
                "SANGAM_ARTIFACT_REPRODUCE_STORE",
                "SANGAM_HOOK_QUEUE_PATH",
                "SANGAM_PHONE_APPROVAL_PATH",
                "SANGAM_BROWSER_PROFILE_ROOT",
                "SANGAM_BROWSER_REPLAY_ROOT",
                "SANGAM_SECURITY_WORKSPACE_ROOT"):
        assert env[key].startswith(str(data)), key


def test_window_state_clamps_corrupt_position(tmp_path):
    (tmp_path / "desktop-window.json").write_text(json.dumps(
        {"width": 1280, "height": 820, "x": 10**18, "y": -(10**18)}), encoding="utf-8")
    state = shell.load_window_state(tmp_path)
    assert -7680 <= state["x"] <= 15360
    assert -7680 <= state["y"] <= 15360


def test_current_logo_in_titlebar_and_splash(tmp_path):
    # Desktop mark source is icon-512 (stable padding; logo.png may
    # be pre-cropped for in-app surfaces) — same current mark.
    assert '<img src="/assets/icon-512.png"' in TITLEBAR_JS
    assert "__SANGAM_LOGO" not in SPLASH_HTML
    html = shell._splash_html(_ROOT)
    assert html.count("data:image/png;base64,") == 1  # embedded once, shared CSS var
    assert splash_html("https://evil.example/x.png") == SPLASH_HTML
    # The .ico is a real multi-size icon, not SVG markup.
    ico = (_ROOT / "desktop" / "Sangam.ico").read_bytes()
    assert ico[:4] == b"\x00\x00\x01\x00" and ico[4] >= 4


def test_titlebar_js_depth_guards():
    js = TITLEBAR_JS
    assert "menuToken" in js                     # double-open race
    assert "is_fullscreen" in js                 # reload truth
    assert "__sangamSetFullscreen" in js
    assert "auxclick" in js                      # middle-click external
    # P51B5-E: download attr must NOT exempt external links (the
    # webview navigated Sangam's only window away to the download).
    assert "hasAttribute('download')" not in js
    assert "ev.stopPropagation()" in js          # Escape/F11/keys
    assert "ev.button !== 0" in js               # right-click resize
    # P51B118-D: resize failures are said plainly once per grab,
    # no longer swallowed.
    assert "could not resize the window" in js
    assert "swallow(" not in js
    assert "__sangamSplashSetMaximized" not in SPLASH_HTML
    assert "retry_startup" in SPLASH_HTML


def test_spec_bundles_icon_all_platforms_and_required_collects():
    spec = (_ROOT / "desktop" / "Sangam.spec").read_text(encoding="utf-8")
    assert 'for package in ("uvicorn", "webview")' in spec
    assert "WARNING: optional package" in spec
    # Icon datas append is outside the IS_WINDOWS block.
    assert spec.index('datas.append((str(_ico), "."))') > spec.index("icon = str(candidate)")


def test_build_sh_verifies_fresh_dist():
    sh = (_ROOT / "desktop" / "build-desktop.sh").read_text(encoding="utf-8")
    assert "dist/Sangam/_internal" in sh
    assert "not from this build" in sh
    assert "3.11|3.12" in sh
    ps1 = (_ROOT / "desktop" / "build-desktop.ps1").read_text(encoding="utf-8")
    assert "venv-desktop uses Python" in ps1  # stale-venv version gate
