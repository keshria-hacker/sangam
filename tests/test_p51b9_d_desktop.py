"""Phase 51 batch 9 agent D: desktop/taskbar/structure.

Owner: 1st/current detailed logo, inner logo enlarged; Chrome
merged tab row + min/max/close, no written Sangam in top row,
proper window (browser must not open), structure clean.

Measured before: batch-8 enlargement is real (dark-ink bbox
14x15 of 16px, 40x44 of 48px — ~1px margin; more growth clips
the rays), but the .ico ladder missed standard Windows scaling
sizes, so those laptops resampled a neighbour entry (blur):
175% needs 28/42/56, 225% taskbar 54, 350% 56/84/112. Also:
moving the window to a differently-scaled monitor never
re-applied the exact-DPI icon until a page load; a 64-bit HWND
above 2**31 made ToInt32 throw and silently kept the 16px icon;
the build scripts verified logo.png but not icon-512.png, the
actual title-bar/splash source. Windows cannot run in this VM;
Win32 logic is tested via an injected fake user32 and the
owner's rebuilt .exe remains the final proof.
"""

from __future__ import annotations

import os
import struct
import subprocess
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from desktop import shell  # noqa: E402
from desktop.titlebar import TITLEBAR_JS  # noqa: E402

_ICO = _ROOT / "desktop" / "Sangam.ico"


def _ico_sizes() -> list[int]:
    raw = _ICO.read_bytes()
    count = struct.unpack("<H", raw[4:6])[0]
    return [raw[6 + 16 * i] or 256 for i in range(count)]


def test_every_standard_scaling_step_has_exact_entries():
    sizes = _ico_sizes()
    # small (16 base) / taskbar (24) / big (32) at 100%..350%.
    for dpi in (96, 120, 144, 168, 192, 216, 240, 288, 336):
        for base in (16, 24, 32):
            want = round(base * dpi / 96)
            assert want in sizes, (dpi, base, want, sizes)
        small, big = shell.windows_icon_sizes(dpi)
        assert small in sizes and big in sizes, dpi
    assert shell.windows_icon_sizes(168) == (28, 56)   # 175%
    assert shell.windows_icon_sizes(336) == (56, 112)  # 350%


def test_enlarged_inner_logo_fills_tile_without_clipping():
    # Subprocess: the suite stubs PIL in-process.
    code = f"""
from PIL import Image
ico = Image.open(r"{_ICO}")
floors = {{16: (13, 14), 24: (20, 21), 32: (27, 29), 42: (35, 38), 48: (39, 43)}}
for s, (fw, fh) in floors.items():
    ico.size = (s, s)
    im = ico.convert("RGBA")
    dark = [(x, y) for y in range(s) for x in range(s)
            if im.getpixel((x, y))[3] > 200 and im.getpixel((x, y))[0] < 60]
    xs = [d[0] for d in dark]; ys = [d[1] for d in dark]
    w, h = max(xs) - min(xs) + 1, max(ys) - min(ys) + 1
    assert w >= fw and h >= fh, (s, w, h)
    assert min(xs) >= 1 and max(xs) <= s - 2, (s, min(xs), max(xs))
print("fill ok")
"""
    result = subprocess.run([sys.executable, "-c", code], check=False,
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


class _IntPtr64:
    def ToInt64(self):  # noqa: N802 - .NET spelling
        return 5_000_000_000  # > 2**31: ToInt32 would throw

    def ToInt32(self):  # noqa: N802
        raise OverflowError("too big")


class _Window:
    class native:  # noqa: N801 - mirrors pywebview shape
        Handle = _IntPtr64()


class _FakeUser32:
    def __init__(self):
        self.loads, self.messages = [], []

    def GetDpiForWindow(self, hwnd):  # noqa: N802,ARG002
        return 168

    def LoadImageW(self, _i, path, kind, cx, cy, flags):  # noqa: N802,ARG002
        self.loads.append(cx)
        return 2000 + cx

    def SendMessageTimeoutW(self, hwnd, msg, wparam, lparam,  # noqa: N802,ARG002
                            flags, timeout, result):
        assert (flags, timeout) == (0x0002, 500)  # SMTO_ABORTIFHUNG
        self.messages.append((hwnd, wparam, lparam))
        return 1

    def DestroyIcon(self, handle):  # noqa: N802,ARG002
        return 1


def test_64bit_hwnd_and_175_percent_exact_icons():
    shell._WINDOW_ICON_HANDLES.clear()
    fake = _FakeUser32()
    assert shell.apply_windows_window_icon(
        _Window(), str(_ICO), user32=fake, platform="win32")
    assert fake.loads == [28, 56]
    assert fake.messages == [(5_000_000_000, 0, 2028),
                             (5_000_000_000, 1, 2056)]


def test_moved_event_reapplies_icon_and_build_verifies_source_logo():
    src = (_ROOT / "desktop" / "shell.py").read_text(encoding="utf-8")
    assert "window.events.moved += on_moved" in src
    assert src.count("apply_windows_window_icon(window, icon)") >= 3
    for name in ("build-desktop.ps1", "build-desktop.sh"):
        build = (_ROOT / "desktop" / name).read_text(encoding="utf-8")
        assert "icon-512.png" in build, name  # title-bar/splash source
        assert "Sangam.ico" in build, name


def test_top_row_and_browser_rules_held():
    bar = TITLEBAR_JS.split("bar.innerHTML =", 1)[1].split(
        "document.body", 1)[0]
    assert ">Sangam<" not in bar
    assert bar.index("sg-mark") < bar.index("sg-controls")
    for control in ("sg-min", "sg-max", "sg-close"):
        assert f'id="{control}"' in bar
    src = (_ROOT / "desktop" / "shell.py").read_text(encoding="utf-8")
    assert "frameless=True" in src
    assert 'webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = False' in src
    assert src.count("webbrowser.open") == 2  # docstring + clicked link
