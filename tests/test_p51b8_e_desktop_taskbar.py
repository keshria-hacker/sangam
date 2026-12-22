"""Phase 51 batch 8 agent E: Windows taskbar icon delivery.

Owner defect (again): taskbar icon small/black/blurry/ugly; written
"Sangam" out of the top merged tabs+close row; Chrome merged row;
current logo sharp; browser must not open.

Root cause batches 6-7 could not see from the .ico alone: pywebview
sets the WinForms form icon via ``System.Drawing.Icon(path)``, and
that constructor returns *the smallest image in the file* (16px).
The taskbar upscales that one bitmap to 24/30/36px, so the exact
DPI ladder in the .ico never reached the running window. The shell
now LoadImage+WM_SETICONs exact small/big sizes for the window DPI.

Second cause: every .ico entry was PNG-compressed. Microsoft's
guidance is PNG only at 256px, classic DIB below; .NET Framework's
System.Drawing mishandles PNG frames in icons. Entries <256 are
DIB now, pixel-identical artwork.

Windows itself cannot run in this VM: the Win32 calls are tested
through an injected fake user32, and the owner's rebuilt .exe on
his taskbar remains the final proof.
"""

from __future__ import annotations

import os
import re
import struct
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from desktop import shell  # noqa: E402
from desktop.titlebar import TITLEBAR_JS, splash_html  # noqa: E402

_ICO = _ROOT / "desktop" / "Sangam.ico"
_LADDER = [16, 20, 24, 28, 30, 32, 36, 40, 42, 48, 54, 56, 60, 64,
           72, 80, 84, 96, 108, 112, 120, 128, 144, 160, 192, 256]  # b9/b10: +175/225/350/500%


class _IntPtr:
    def __init__(self, value):
        self._value = value

    def ToInt32(self):  # noqa: N802 - .NET spelling
        return self._value


class _Native:
    def __init__(self, hwnd):
        self.Handle = _IntPtr(hwnd)


class _Window:
    def __init__(self, hwnd=4242):
        self.native = _Native(hwnd)


class _FakeUser32:
    def __init__(self, dpi=144, fail_big=False):
        self.dpi = dpi
        self.fail_big = fail_big
        self.loads = []
        self.messages = []
        self.destroyed = []
        self._next = 1000

    def GetDpiForWindow(self, hwnd):  # noqa: N802,ARG002 - Win32 spelling
        return self.dpi

    def LoadImageW(self, _inst, path, kind, cx, cy, flags):  # noqa: N802
        self.loads.append((path, kind, cx, cy, flags))
        if self.fail_big and cx > 24:
            return 0
        self._next += 1
        return self._next

    def SendMessageTimeoutW(self, hwnd, msg, wparam, lparam,  # noqa: N802
                            flags, timeout, result):
        self.messages.append((hwnd, msg, wparam, lparam, flags, timeout))
        return 1  # sent; previous handle rides in result, .NET-owned

    def DestroyIcon(self, handle):  # noqa: N802
        self.destroyed.append(handle)
        return 1


def setup_function():
    shell._WINDOW_ICON_HANDLES.clear()


def test_windows_icon_sizes_match_system_metrics():
    # SM_CXSMICON/SM_CXICON at each common display scaling; every
    # size is an exact Sangam.ico entry (no resampling).
    assert shell.windows_icon_sizes(96) == (16, 32)    # 100%
    assert shell.windows_icon_sizes(120) == (20, 40)   # 125%
    assert shell.windows_icon_sizes(144) == (24, 48)   # 150%
    assert shell.windows_icon_sizes(192) == (32, 64)   # 200%
    assert shell.windows_icon_sizes(240) == (40, 80)   # 250%
    assert shell.windows_icon_sizes(0) == (16, 32)     # unknown DPI
    for dpi in (96, 120, 144, 192, 240, 288, 384):
        small, big = shell.windows_icon_sizes(dpi)
        assert small in _LADDER and big in _LADDER, dpi


def test_exact_dpi_icons_sent_to_window_not_smallest_entry():
    user32 = _FakeUser32(dpi=144)  # 150% laptop: taskbar wants 36,
    # system big icon is 48, small is 24 — never the 16px entry.
    assert shell.apply_windows_window_icon(
        _Window(), str(_ICO), user32=user32, platform="win32")
    assert [(c[2], c[3]) for c in user32.loads] == [(24, 24), (48, 48)]
    assert all(c[1] == 1 and c[4] == 0x10 for c in user32.loads)
    # WM_SETICON ICON_SMALL then ICON_BIG with the loaded handles.
    # SMTO_ABORTIFHUNG (0x0002), 500ms cap: never a synchronous hang.
    assert user32.messages == [
        (4242, 0x80, 0, 1001, 0x0002, 500),
        (4242, 0x80, 1, 1002, 0x0002, 500),
    ]
    assert user32.destroyed == []  # live handles + .NET's previous kept


def test_reapply_same_dpi_is_noop_and_dpi_change_replaces_own_handles():
    user32 = _FakeUser32(dpi=96)
    window = _Window()
    assert shell.apply_windows_window_icon(
        window, str(_ICO), user32=user32, platform="win32")
    assert shell.apply_windows_window_icon(
        window, str(_ICO), user32=user32, platform="win32")
    assert len(user32.loads) == 2  # second call cached
    user32.dpi = 192  # moved to a 200% monitor
    assert shell.apply_windows_window_icon(
        window, str(_ICO), user32=user32, platform="win32")
    assert [(c[2], c[3]) for c in user32.loads[2:]] == [(32, 32), (64, 64)]
    # Only our own replaced handles are destroyed, after re-setting.
    assert user32.destroyed == [1001, 1002]


def test_icon_apply_never_breaks_launch():
    user32 = _FakeUser32()
    # Off Windows: no Win32 calls at all.
    assert not shell.apply_windows_window_icon(
        _Window(), str(_ICO), user32=user32, platform="linux")
    assert user32.loads == []
    # No native handle yet / no icon file: plain False.
    bare = _Window()
    bare.native = None
    assert not shell.apply_windows_window_icon(
        bare, str(_ICO), user32=user32, platform="win32")
    assert not shell.apply_windows_window_icon(
        _Window(), None, user32=user32, platform="win32")
    # LoadImage failure cleans up the partial handle, sets nothing.
    failing = _FakeUser32(dpi=144, fail_big=True)
    assert not shell.apply_windows_window_icon(
        _Window(99), str(_ICO), user32=failing, platform="win32")
    assert failing.messages == []
    assert failing.destroyed == [1001]


def test_ico_entries_dib_below_256_png_at_256():
    raw = _ICO.read_bytes()
    assert raw[:4] == b"\x00\x00\x01\x00"
    count = struct.unpack("<H", raw[4:6])[0]
    assert count == len(_LADDER)
    for i in range(count):
        entry = raw[6 + 16 * i:22 + 16 * i]
        size = entry[0] or 256
        assert size == _LADDER[i]
        assert entry[1] == entry[0]
        planes, bpp, nbytes, offset = struct.unpack("<HHII", entry[4:16])
        assert (planes, bpp) == (1, 32)
        payload = raw[offset:offset + nbytes]
        assert len(payload) == nbytes
        if size >= 256:
            assert payload[:8] == b"\x89PNG\r\n\x1a\n"
        else:
            # DIB: BITMAPINFOHEADER, height doubled (XOR+AND masks).
            assert struct.unpack("<IiiHH", payload[:16]) == (
                40, size, size * 2, 1, 32)
    gen = (_ROOT / "desktop" / "make_icon.py").read_text(encoding="utf-8")
    assert "def write_ico" in gen and "def _dib_entry" in gen


def test_top_row_mark_tabs_controls_no_written_sangam():
    js = TITLEBAR_JS
    bar_html = js.split("bar.innerHTML =", 1)[1].split("document.body", 1)[0]
    assert ">Sangam<" not in bar_html  # no written name in the row
    assert "sg-name" not in js
    # Mark first, controls last; the real tab strip is moved between.
    assert bar_html.index("sg-mark") < bar_html.index("sg-controls")
    assert "bar.insertBefore(tabStrip, bar.querySelector('.sg-controls'))" in js
    for control in ("sg-min", "sg-max", "sg-close"):
        assert f'id="{control}"' in bar_html
    # One merged 40px row, Chrome-size 46px window controls.
    assert "--sangam-titlebar-h:40px" in js
    assert "#sangam-titlebar button{width:46px" in js
    # Sidebar/mobile written brand hidden in desktop window only.
    assert "html.sangam-desktop .sidebar .brand{visibility:hidden}" in js
    assert "html.sangam-desktop .mobile-brand{display:none}" in js
    # Splash row: mark + controls, no written name (heading is body).
    html = splash_html("data:image/png;base64,AAAA")
    splash_bar = html.split('id="sangam-titlebar"', 1)[1].split("</div>", 1)[0]
    assert ">Sangam<" not in splash_bar


def test_shell_wiring_shown_and_loaded_and_browser_never_opens():
    src = (_ROOT / "desktop" / "shell.py").read_text(encoding="utf-8")
    assert "window.events.shown += on_shown" in src
    assert src.count("apply_windows_window_icon(window, icon)") >= 2
    assert "frameless=True" in src
    assert 'webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = False' in src
    # The only browser touch is the user-clicked outside link
    # (the other mention is the module docstring stating the rule).
    assert "self._opener = opener or webbrowser.open" in src
    assert src.count("webbrowser.open") == 2


def test_owner_pick_inner_logo_enlarged_all_taskbar_sizes():
    # Owner pick 2026-12-20: 1st/current detailed logo, inner logo
    # bigger (less padding) at every taskbar size.
    src = (_ROOT / "desktop" / "make_icon.py").read_text(encoding="utf-8")
    fills = {int(s): float(f) for s, f in
             # Batch 13 raised the 36px fill to 1.00; the old
             # 0\.\d+ pattern silently dropped that entry.
             re.findall(r"(?m)^\s+(\d+): \(((?:0\.\d+|1\.00)),", src)}
    for size in (16, 20, 24, 30, 32, 36, 40, 48):
        assert fills[size] >= 0.94, (size, fills[size])
    assert fills[256] >= 0.80
