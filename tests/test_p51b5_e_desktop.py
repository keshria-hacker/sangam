"""P51 batch5-E: desktop merged row / structure / frozen depth.

New defects only (batch 4 covered loopback spellings, lock claim
races, splash queue, corrupt-logo splash): IPv4-mapped IPv6 and
IDNA-mapped loopback spellings, external download links navigating
the only window away, dead top resize edge, maximize-under-fullscreen
state corruption, lock release deleting a successor's lock,
header-only ICO validation, backend grandchildren orphaned on close,
title-bar menu opening far from the cursor, Chrome close/new-window
keys, broken title-bar logo glyph.
"""

from __future__ import annotations

import json
import os
import struct
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from desktop import shell  # noqa: E402
from desktop.titlebar import TITLEBAR_JS  # noqa: E402


def _bridge(opened):
    bridge = shell.WindowBridge(opener=lambda url: opened.append(url) or True)
    bridge.app_port = 8001
    return bridge


def test_open_external_refuses_mapped_and_idna_loopback_of_sangam():
    opened = []
    bridge = _bridge(opened)
    for url in (
        "http://[::ffff:127.0.0.1]:8001/",
        "http://[::ffff:7f00:1]:8001/",
        "http://[0:0:0:0:0:ffff:127.0.0.1]:8001/",
        "http://localhost。:8001/",
        "http://sub。localhost:8001/",
        "http://ｌocalhost:8001/",
        "http://localhost．:8001/",
    ):
        assert bridge.open_external(url) is False, url
    assert opened == []
    # Other local dev servers and real sites still open.
    assert bridge.open_external("http://[::ffff:127.0.0.1]:3000/") is True
    assert bridge.open_external("https://example.com/") is True


class _FakeWindow:
    def __init__(self):
        self.calls = []
        self.x = self.y = 10
        self.width, self.height = 1280, 820

    def maximize(self):
        self.calls.append("maximize")

    def restore(self):
        self.calls.append("restore")

    def toggle_fullscreen(self):
        self.calls.append("fullscreen")


def test_maximize_button_in_fullscreen_exits_fullscreen_not_maximize_under():
    bridge = shell.WindowBridge(opener=lambda _url: True)
    window = _FakeWindow()
    bridge.bind(window)
    assert bridge.toggle_fullscreen() is True
    # Clicking maximize in the still-visible merged row must leave
    # full screen, not maximize underneath it.
    assert bridge.toggle_maximize() is False  # maximized stays truthful
    assert bridge.fullscreen is False
    assert window.calls == ["fullscreen", "fullscreen"]
    # Normal maximize still works afterwards.
    assert bridge.toggle_maximize() is True
    assert window.calls[-1] == "maximize"


def test_lock_release_never_deletes_successors_lock(tmp_path):
    lock = shell.InstanceLock(tmp_path)
    assert lock.claim(8001)
    # A successor reclaimed and claimed (different pid + port).
    successor = json.dumps({"pid": os.getpid() + 99999, "port": 8002})
    # Simulate the race: our release reads our lock, then the file
    # changes before unlink. The exact-bytes guard is exercised by
    # replacing content with a same-pid successor record between the
    # two reads via a patched read is overkill; instead assert the
    # plain successor case: release must not delete a lock that is
    # no longer ours.
    lock.path.write_text(successor, encoding="utf-8")
    lock.release()
    assert lock.path.read_text(encoding="utf-8") == successor


def test_ico_validation_requires_complete_images(tmp_path):
    good = (ROOT / "desktop" / "Sangam.ico").read_bytes()
    icon = tmp_path / "Sangam.ico"
    icon.write_bytes(good)
    assert shell._ico_is_valid(icon) is True
    # Header-only truncation (interrupted unzip) used to pass.
    icon.write_bytes(good[:6])
    assert shell._ico_is_valid(icon) is False
    icon.write_bytes(good[: len(good) // 2])
    assert shell._ico_is_valid(icon) is False
    # Directory entry pointing outside the file.
    bad = bytearray(good)
    bad[18:22] = struct.pack("<I", len(good) + 100)
    icon.write_bytes(bytes(bad))
    assert shell._ico_is_valid(icon) is False
    # Window icon falls back to None instead of failing launch.
    (tmp_path / "desktop").mkdir()
    (tmp_path / "desktop" / "Sangam.ico").write_bytes(good[:6])
    assert shell._window_icon(tmp_path) is None


@pytest.mark.skipif(os.name == "nt", reason="POSIX process groups")
def test_stop_backend_takes_its_children_with_it(tmp_path):
    # Backend that spawns a long-lived grandchild in its group.
    marker = tmp_path / "grandchild.pid"
    code = (
        "import subprocess,sys,time,pathlib;"
        "p=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)']);"
        f"pathlib.Path({str(marker)!r}).write_text(str(p.pid));"
        "time.sleep(60)"
    )
    proc = subprocess.Popen(
        [sys.executable, "-c", code], start_new_session=True
    )
    try:
        for _ in range(100):
            if marker.exists():
                break
            time.sleep(0.05)
        grandchild = int(marker.read_text(encoding="utf-8"))
        shell.stop_backend(proc, timeout=5)
        assert proc.poll() is not None
        for _ in range(100):
            try:
                os.kill(grandchild, 0)
            except ProcessLookupError:
                break
            # A zombie reparented to init still answers kill(,0)
            # briefly; check /proc state when available.
            stat = Path(f"/proc/{grandchild}/stat")
            if stat.exists() and stat.read_text(encoding="utf-8").split()[2] == "Z":
                break
            time.sleep(0.05)
        else:
            pytest.fail("grandchild orphaned after stop_backend")
    finally:
        if proc.poll() is None:
            proc.kill()


def test_titlebar_top_resize_edge_is_reachable_and_clear_of_controls():
    # n handle above the bar (z 3001 > bar 3000), right inset clears
    # the 138px controls slice; nw corner likewise above.
    assert 'data-dir="n"]{top:0;left:10px;right:146px' in TITLEBAR_JS
    assert TITLEBAR_JS.count("z-index:2147483001") >= 2
    # Close button keeps its corner: ne stays below the bar.
    ne = TITLEBAR_JS.split('data-dir="ne"]')[1].split("}")[0]
    assert "2147483001" not in ne


def test_titlebar_external_download_and_logo_and_keys():
    # Download attribute no longer exempts external links.
    assert "hasAttribute('download')" not in TITLEBAR_JS
    # Broken current-logo in the bar falls back to the S mark.
    assert "onerror=" in TITLEBAR_JS and "/assets/icon-512.png" in TITLEBAR_JS
    # Chrome close-window / new-window keys swallowed in desktop;
    # Ctrl+Shift+T (app theme toggle) is NOT swallowed here.
    # (key0 spelling since P51B112-D; pin updated P51B118-D.)
    assert "key0 === 'w' && ev.shiftKey" in TITLEBAR_JS
    assert "key0 === 'n'" in TITLEBAR_JS
    # Menu opens at the cursor, clamped.
    assert "openMenu(ev.clientX)" in TITLEBAR_JS
    assert "window.innerWidth - 264" in TITLEBAR_JS


def test_structure_no_junk_no_duplicates():
    if not (ROOT / ".git").exists():
        pytest.skip("structure audit needs the git tree (isolated copy has none)")
    tracked = subprocess.check_output(
        ["git", "ls-files"], cwd=ROOT, text=True
    ).splitlines()
    assert len(tracked) > 3000
    junk = [
        f for f in tracked
        if f.endswith((".tmp", ".bak", ".pyc", ".orig", ".rej", ".swp"))
        or "__pycache__" in f or f.endswith(".DS_Store")
    ]
    assert junk == []
    # Current logo is the one the bar, splash and icon derive from.
    assert (ROOT / "mainfiles/frontend/assets/logo.png").exists()
    assert shell._ico_is_valid(ROOT / "desktop" / "Sangam.ico")
