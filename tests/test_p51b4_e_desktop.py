"""Phase 51 batch 4, agent E — desktop/structure/frozen first-open.

New defects only (batch 3's S-logo, bridge raises, localhost alias,
dead-backend hang and master-key race are not repeated):

* Sangam could still open in the browser via loopback spellings
  browsers resolve but the bridge did not know (localhost., 127.1,
  0.0.0.0, inet_aton forms, percent-encoded host).
* A simultaneous launch could steal a fresh, still-empty instance
  lock and become a second backend owner.
* Attaching to a lock whose owner pid was recycled (or which never
  recorded a backend) waited on the splash forever.
* A window wider/taller than its screen kept its top-left reachable
  while minimize/maximize/close and the composer sat off-screen;
  resize_to could move the window a billion pixels away.
* Empty/whitespace frozen env overrides sent user data to the
  program folder; MASTER_KEY=" " looked configured but was empty.
* Corrupt icon/logo (interrupted unzip) broke first open instead of
  falling back; splash buttons clicked before the pywebview API
  arrived were dead; build scripts did not verify the pieces the
  first open needs.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

from desktop import shell
from desktop.shell import InstanceLock, WindowBridge
from desktop.titlebar import SPLASH_HTML

_ROOT = Path(__file__).resolve().parent.parent


def test_open_external_refuses_every_loopback_spelling_of_sangam():
    opened = []
    bridge = WindowBridge(opener=lambda u: opened.append(u) or True)
    bridge.app_port = 8001
    for url in (
        "http://localhost.:8001/",
        "http://sub.localhost:8001/",
        "http://127.1:8001/",
        "http://127.0.0.1.:8001/",
        "http://0.0.0.0:8001/",
        "http://[::]:8001/",
        "http://[::1]:8001/",
        "http://2130706433:8001/",
        "http://0x7f000001:8001/",
        "http://0177.0.0.1:8001/",
        "http://%6cocalhost:8001/",
        "http://0:8001/",
    ):
        assert bridge.open_external(url) is False, url
    assert opened == []
    # Other local dev servers and real outside links still open.
    assert bridge.open_external("http://localhost:3000/") is True
    assert bridge.open_external("http://127.0.0.1:3000/") is True
    assert bridge.open_external("https://example.com/") is True
    # Whitespace/control characters: parser and browser disagree.
    assert bridge.open_external("https://example.com/a b") is False
    assert bridge.open_external("https://example.com/\n") is False


def test_open_external_reports_no_browser_honestly():
    bridge = WindowBridge(opener=lambda _u: False)
    assert bridge.open_external("https://example.com/") is False


def test_fresh_empty_lock_is_a_launch_in_progress_not_stale(tmp_path):
    lock = InstanceLock(tmp_path)
    lock.path.write_text("", encoding="utf-8")  # winner created, not yet written
    started = time.monotonic()
    assert lock.claim(8002) is False
    assert time.monotonic() - started < 5  # bounded wait, no hang
    assert lock.path.read_text(encoding="utf-8") == ""  # not stolen


def test_old_corrupt_lock_is_still_reclaimed(tmp_path):
    lock = InstanceLock(tmp_path)
    lock.path.write_text("not json", encoding="utf-8")
    old = time.time() - 3600
    os.utime(lock.path, (old, old))
    assert lock.claim(8002) is True
    record = lock.record()
    assert record["port"] == 8002 and record["started_at"] > 0


def test_starting_too_long_only_when_backend_never_coming(tmp_path):
    lock = InstanceLock(tmp_path)
    now = time.time()
    lock.path.write_text(json.dumps(
        {"pid": 4242, "port": 8001, "started_at": now - 3600}), encoding="utf-8")
    # Recycled owner pid / backend never recorded: hopeless attach.
    assert lock.starting_too_long(pid_alive=lambda _pid: True, now=now) is True
    # A live recorded backend means keep waiting, however slow.
    lock.path.write_text(json.dumps(
        {"pid": 4242, "port": 8001, "backend_pid": 4243,
         "started_at": now - 3600}), encoding="utf-8")
    assert lock.starting_too_long(pid_alive=lambda _pid: True, now=now) is False
    assert lock.starting_too_long(pid_alive=lambda _pid: False, now=now) is True
    # Fresh lock and legacy lock (no started_at) are never judged.
    lock.path.write_text(json.dumps(
        {"pid": 4242, "port": 8001, "started_at": now}), encoding="utf-8")
    assert lock.starting_too_long(pid_alive=lambda _pid: False, now=now) is False
    lock.path.write_text(json.dumps({"pid": 4242, "port": 8001}), encoding="utf-8")
    assert lock.starting_too_long(pid_alive=lambda _pid: False, now=now) is False


def test_clamp_to_screens_keeps_controls_and_composer_on_screen():
    laptop = [(0, 0, 1366, 768)]
    big = {"width": 3000, "height": 2000, "x": 0, "y": 0, "maximized": False}
    out = shell.clamp_to_screens(big, laptop)
    assert out["width"] <= 1366 and out["height"] <= 768
    assert out["x"] + out["width"] <= 1366 and out["y"] + out["height"] <= 768
    # Mostly off the right edge: controls were off-screen.
    shifted = {"width": 1280, "height": 700, "x": 1200, "y": 0, "maximized": False}
    out = shell.clamp_to_screens(shifted, laptop)
    assert out["x"] + out["width"] <= 1366
    # Spanning two monitors with controls on the second is deliberate.
    spanning = {"width": 3000, "height": 700, "x": 0, "y": 0, "maximized": False}
    two = [(0, 0, 1920, 1080), (1920, 0, 1920, 1080)]
    assert shell.clamp_to_screens(spanning, two) == spanning
    # Ordinary on-screen window untouched.
    normal = {"width": 1280, "height": 700, "x": 40, "y": 40, "maximized": False}
    assert shell.clamp_to_screens(normal, laptop) == normal


def test_resize_to_cannot_move_window_off_the_world():
    moves = []

    class FakeWindow:
        def move(self, x, y):
            moves.append((x, y))

        def resize(self, w, h):
            pass

    bridge = WindowBridge()
    bridge.bind(FakeWindow())
    assert bridge.resize_to(1280, 820, 10**9, -(10**9), "se") is True
    assert moves == [(15360, -7680)]


def test_window_state_maximized_must_be_a_real_bool(tmp_path):
    (tmp_path / "desktop-window.json").write_text(json.dumps(
        {"width": 1280, "height": 820, "x": 0, "y": 0, "maximized": "false"}),
        encoding="utf-8")
    assert shell.load_window_state(tmp_path)["maximized"] is False


def test_frozen_env_empty_overrides_do_not_redirect_data(tmp_path):
    env = shell.backend_env(
        tmp_path, host="127.0.0.1", port=8001, frozen=True,
        base_env={"DATABASE_URL": "", "UPLOAD_DIR": "  ",
                  "WORKSPACE_ROOT": "", "CHROMA_DB_PATH": ""})
    data = str(tmp_path / "SangamData")
    assert env["UPLOAD_DIR"].startswith(data)
    assert env["WORKSPACE_ROOT"].startswith(data)
    assert env["CHROMA_DB_PATH"].startswith(data)
    assert "SangamData" in env["DATABASE_URL"]
    # A real override is still respected.
    env2 = shell.backend_env(
        tmp_path, host="127.0.0.1", port=8001, frozen=True,
        base_env={"UPLOAD_DIR": "/elsewhere/uploads"})
    assert env2["UPLOAD_DIR"] == "/elsewhere/uploads"


def test_master_key_quoted_whitespace_is_empty_and_regenerated(tmp_path, monkeypatch):
    monkeypatch.delenv("MASTER_KEY", raising=False)  # P51B95-D env key wins
    (tmp_path / ".env").write_text('MASTER_KEY=" "\n', encoding="utf-8")
    shell.ensure_master_key(tmp_path, frozen=True)
    text = (tmp_path / ".env").read_text(encoding="utf-8")
    assert 'MASTER_KEY=" "' not in text
    assert "MASTER_KEY=" in text and len(text.split("=", 1)[1].strip()) >= 40
    # A real key with a trailing comment is left exactly as it is.
    (tmp_path / ".env").write_text("MASTER_KEY=abc123 # my note\n", encoding="utf-8")
    shell.ensure_master_key(tmp_path, frozen=True)
    assert (tmp_path / ".env").read_text(encoding="utf-8") == \
        "MASTER_KEY=abc123 # my note\n"


def test_corrupt_icon_and_logo_fall_back_instead_of_breaking_launch(tmp_path):
    (tmp_path / "desktop").mkdir()
    (tmp_path / "desktop" / "Sangam.ico").write_bytes(b"not an icon")
    assert shell._window_icon(tmp_path) is None
    real = (_ROOT / "desktop" / "Sangam.ico").read_bytes()
    (tmp_path / "desktop" / "Sangam.ico").write_bytes(real)
    assert shell._window_icon(tmp_path).endswith("Sangam.ico")
    # Truncated logo.png -> text-mark splash, not a broken image.
    logo_dir = tmp_path / "mainfiles" / "frontend" / "assets"
    logo_dir.mkdir(parents=True)
    (logo_dir / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\nIHDR-truncated")
    assert "data:image/png" not in shell._splash_html(tmp_path)
    (logo_dir / "logo.png").write_bytes(
        (_ROOT / "mainfiles/frontend/assets/logo.png").read_bytes())
    assert "data:image/png" in shell._splash_html(tmp_path)


def test_splash_clicks_before_api_ready_are_queued_not_dropped():
    assert "function sgCall" in SPLASH_HTML
    # P51B109-D: calls carry a plain-failure message + false-is-fail.
    assert "sgCall('close_window', null, sgCloseFail, true)" in SPLASH_HTML
    assert "sgCall('minimize_window', null," in SPLASH_HTML


def test_build_scripts_verify_first_open_pieces_and_venv_python():
    sh = (_ROOT / "desktop/build-desktop.sh").read_text(encoding="utf-8")
    assert "venv-desktop/bin/python" in sh and "VENV_PYVER" in sh
    for needed in ("frontend/index.html", "frontend/assets/logo.png", "Sangam.ico"):
        assert needed in sh
    ps1 = (_ROOT / "desktop/build-desktop.ps1").read_text(encoding="utf-8")
    for needed in ("frontend\\index.html", "frontend\\assets\\logo.png", "Sangam.ico"):
        assert needed in ps1
    spec = (_ROOT / "desktop/Sangam.spec").read_text(encoding="utf-8")
    assert "data files for" in spec  # collect_data_files failure is loud
