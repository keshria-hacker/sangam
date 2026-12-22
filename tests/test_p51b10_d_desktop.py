"""Phase 51 batch 10 agent D: desktop/taskbar/structure.

Owner: Chrome merged tab row (min/max/close, no written Sangam),
taskbar icon = 1st/current detailed logo with inner logo enlarged,
proper window, browser must not open, structure clean.

NEW defects found and fixed this batch:
1. 500% display scaling asks for 80/120/160px icons; 160 was the
   one standard size still missing from Sangam.ico (batch 9 left
   it as an honest leftover), so the big icon resampled 144px.
2. ``open_external`` refused Sangam itself only via loopback
   spellings. In LAN mode Sangam also answers on the machine's
   Wi-Fi address / hostname / .local name (the phone-QR identity),
   and a clicked link to that address on Sangam's port opened
   Sangam in the browser. IPv6 zone-id loopback ([::1%25lo]) and
   out-of-range ports on outside links also slipped through.
3. Sangam.spec bundled the whole config/ tree, including
   gitignored user-local files present on the build machine: the
   LAN TLS private key (config/lan-cert/) and the lan-enabled
   marker, which would make the packaged app start in LAN mode
   on someone else's machine. Datas are now walked file by file
   with those paths excluded.

Windows cannot run in this VM; Win32 logic is tested via an
injected fake user32 and the owner's rebuilt .exe is the proof.
"""

from __future__ import annotations

import os
import struct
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


def test_every_standard_scaling_step_100_to_500_exact():
    sizes = _ico_sizes()
    assert 160 in sizes
    # small (16) / taskbar (24) / big (32) at 100%..500%.
    for dpi in (96, 120, 144, 168, 192, 216, 240, 288, 336, 384, 432, 480):
        for base in (16, 24, 32):
            want = round(base * dpi / 96)
            assert want in sizes, (dpi, base, want, sizes)
        small, big = shell.windows_icon_sizes(dpi)
        assert small in sizes and big in sizes, dpi
    assert shell.windows_icon_sizes(480) == (80, 160)  # 500%


class _Window:
    class native:  # noqa: N801 - mirrors pywebview shape
        Handle = 4242


class _FakeUser32:
    def __init__(self, dpi):
        self.dpi = dpi
        self.loads, self.messages = [], []

    def GetDpiForWindow(self, hwnd):  # noqa: N802,ARG002
        return self.dpi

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


def test_500_percent_window_gets_exact_80_and_160_icons():
    shell._WINDOW_ICON_HANDLES.clear()
    fake = _FakeUser32(dpi=480)
    assert shell.apply_windows_window_icon(
        _Window(), str(_ICO), user32=fake, platform="win32")
    assert fake.loads == [80, 160]
    assert fake.messages == [(4242, 0, 2080), (4242, 1, 2160)]


def test_open_external_refuses_sangam_via_lan_identity(monkeypatch):
    monkeypatch.setattr(
        shell, "_own_machine_hosts",
        lambda: {"192.168.1.50", "my-laptop", "my-laptop.local"})
    opened = []
    bridge = shell.WindowBridge(opener=opened.append)
    bridge.app_port = 8001
    for refused in (
        "http://192.168.1.50:8001/",
        "http://my-laptop:8001/chat",
        "http://my-laptop.local:8001/",
        "http://[::1%25lo]:8001/",      # zone-id loopback
        "https://example.com:99999/",   # out-of-range port
    ):
        assert bridge.open_external(refused) is False, refused
    # Another local service / another machine on the same port is a
    # legitimate outside link and still opens in the browser.
    assert bridge.open_external("http://192.168.1.50:3000/") is True
    assert bridge.open_external("http://192.168.1.51:8001/") is True
    assert bridge.open_external("https://example.com/page") is True
    assert len(opened) == 3


def test_spec_never_bundles_user_local_config():
    spec = (_ROOT / "desktop" / "Sangam.spec").read_text(encoding="utf-8")
    # Whole-tree datas are gone; the walk excludes user-local paths.
    assert '(str(MAINFILES / "config"), "config")' not in spec
    assert '(str(MAINFILES / "frontend"), "frontend")' not in spec
    for blocked in ("config/lan-cert", "config/lan-enabled",
                    "config/feature_flags.json", "config/omniroute.json",
                    "config/gateway.json"):
        assert blocked in spec, blocked
    assert "_tree_datas(MAINFILES / \"config\", \"config\")" in spec


def test_top_row_and_browser_rules_held():
    bar = TITLEBAR_JS.split("bar.innerHTML =", 1)[1].split(
        "document.body", 1)[0]
    assert ">Sangam<" not in bar
    assert bar.index("sg-mark") < bar.index("sg-controls")
    for control in ("sg-min", "sg-max", "sg-close"):
        assert f'id="{control}"' in bar
    # Real tab strip moved into the same row, before the controls.
    assert "bar.insertBefore(tabStrip, bar.querySelector('.sg-controls'))" \
        in TITLEBAR_JS
    assert "--sangam-titlebar-h:40px" in TITLEBAR_JS
    assert "width:46px" in TITLEBAR_JS
    src = (_ROOT / "desktop" / "shell.py").read_text(encoding="utf-8")
    assert "frameless=True" in src
    assert 'webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = False' in src
    assert src.count("webbrowser.open") == 2  # docstring + clicked link
