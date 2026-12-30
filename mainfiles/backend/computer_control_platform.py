"""computer_control_platform.py — RAA-F platform layer.

One small interface the service drives; two implementations:

- ``WindowsBackend``: ctypes against user32/gdi32/kernel32 only —
  no new dependency. Mouse, keyboard (Unicode typing), window
  list/focus, child-control text (button/field names first, the
  accessibility-text-first mechanism), password-box detection via
  the ES_PASSWORD style, screenshot via BitBlt + Pillow (already
  a declared dependency) downscaled to JPEG. This code has NOT
  run on a real Windows desktop yet — the owner laptop is the
  proof, and the UI/docs say so. Every call checks its Win32
  result and raises plain words instead of faking success.
- ``UnavailableBackend``: everywhere else (Linux/macOS today).
  ``available`` is False with a plain reason; the service refuses
  before touching it. Tests inject their own fake backend —
  there is deliberately no environment switch that turns a fake
  into a production success.
"""
from __future__ import annotations

import sys
from typing import Any

UNAVAILABLE_REASON = (
    "Computer control is not available on this computer yet. "
    "It works on Windows first; this computer is not running "
    "Windows, so Sangam cannot see or control its screen here.")


class PlatformError(Exception):
    """Plain-words platform failure."""


class UnavailableBackend:
    name = "unavailable"
    available = False
    unavailable_reason = UNAVAILABLE_REASON

    def __getattr__(self, item: str) -> Any:
        raise PlatformError(UNAVAILABLE_REASON)


# Virtual-key codes for the named keys the service allows.
_VK = {
    "enter": 0x0D, "tab": 0x09, "esc": 0x1B, "escape": 0x1B,
    "space": 0x20, "backspace": 0x08, "delete": 0x2E,
    "insert": 0x2D, "home": 0x24, "end": 0x23,
    "pageup": 0x21, "pagedown": 0x22,
    "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
    "ctrl": 0x11, "control": 0x11, "alt": 0x12, "shift": 0x10,
    "return": 0x0D, "del": 0x2E, "spacebar": 0x20, "bksp": 0x08,
    "capslock": 0x14,
    **{f"f{i}": 0x6F + i for i in range(1, 13)},
}


def _vk_for(key: str) -> int:
    name = key.strip().lower()
    if name in _VK:
        return _VK[name]
    if len(name) == 1 and name.isalnum():
        return ord(name.upper())
    raise PlatformError(
        f"Sangam does not know the key {key!r}. Use a named key "
        "like enter, tab, esc, up, or a single letter.")


class WindowsBackend:
    """ctypes user32/gdi32 implementation. Windows-unproven."""

    name = "windows"
    available = True
    unavailable_reason = ""

    def __init__(self) -> None:
        import ctypes

        self._ctypes = ctypes
        self._user32 = ctypes.windll.user32  # type: ignore[attr-defined]
        self._gdi32 = ctypes.windll.gdi32  # type: ignore[attr-defined]
        self._kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        # DPI awareness so coordinates match the real screen.
        try:
            self._user32.SetProcessDPIAware()
        except Exception:  # noqa: BLE001 — best effort only
            pass

    # -- screen -------------------------------------------------
    def screen_size(self) -> tuple[int, int]:
        width = self._user32.GetSystemMetrics(0)  # SM_CXSCREEN
        height = self._user32.GetSystemMetrics(1)  # SM_CYSCREEN
        if not width or not height:
            raise PlatformError(
                "Sangam could not read this screen's size.")
        return int(width), int(height)

    def screenshot(self) -> tuple[bytes, str, int, int]:
        """JPEG bytes of the primary screen, downscaled to 1280 wide.

        BitBlt into a 32-bit DIB, then Pillow (declared dependency)
        encodes. The picture is returned to the caller only — it
        is never written to disk by this layer.
        """
        ctypes = self._ctypes
        width, height = self.screen_size()

        class BITMAPINFOHEADER(ctypes.Structure):
            _fields_ = [
                ("biSize", ctypes.c_uint32),
                ("biWidth", ctypes.c_int32),
                ("biHeight", ctypes.c_int32),
                ("biPlanes", ctypes.c_uint16),
                ("biBitCount", ctypes.c_uint16),
                ("biCompression", ctypes.c_uint32),
                ("biSizeImage", ctypes.c_uint32),
                ("biXPelsPerMeter", ctypes.c_int32),
                ("biYPelsPerMeter", ctypes.c_int32),
                ("biClrUsed", ctypes.c_uint32),
                ("biClrImportant", ctypes.c_uint32),
            ]

        screen_dc = self._user32.GetDC(0)
        if not screen_dc:
            raise PlatformError(
                "Sangam could not look at this screen just now.")
        mem_dc = self._gdi32.CreateCompatibleDC(screen_dc)
        header = BITMAPINFOHEADER()
        header.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        header.biWidth = width
        header.biHeight = -height  # top-down
        header.biPlanes = 1
        header.biBitCount = 32
        bits = ctypes.c_void_p()
        bitmap = self._gdi32.CreateDIBSection(
            mem_dc, ctypes.byref(header), 0, ctypes.byref(bits),
            None, 0)
        try:
            if not bitmap or not bits:
                raise PlatformError(
                    "Sangam could not take a picture of this screen.")
            old = self._gdi32.SelectObject(mem_dc, bitmap)
            ok = self._gdi32.BitBlt(
                mem_dc, 0, 0, width, height, screen_dc, 0, 0,
                0x00CC0020)  # SRCCOPY
            if not ok:
                raise PlatformError(
                    "Sangam could not take a picture of this screen.")
            raw = ctypes.string_at(bits, width * height * 4)
            self._gdi32.SelectObject(mem_dc, old)
        finally:
            if bitmap:
                self._gdi32.DeleteObject(bitmap)
            if mem_dc:
                self._gdi32.DeleteDC(mem_dc)
            self._user32.ReleaseDC(0, screen_dc)

        from io import BytesIO

        from PIL import Image

        image = Image.frombytes("RGBA", (width, height), raw,
                                "raw", "BGRA").convert("RGB")
        if width > 1280:
            image = image.resize(
                (1280, max(1, int(height * 1280 / width))))
        out = BytesIO()
        image.save(out, format="JPEG", quality=70)
        return out.getvalue(), "image/jpeg", image.width, image.height

    # -- windows ------------------------------------------------
    def _window_text(self, hwnd: int) -> str:
        length = self._user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return ""
        buffer = self._ctypes.create_unicode_buffer(length + 1)
        self._user32.GetWindowTextW(hwnd, buffer, length + 1)
        return buffer.value.strip()

    def _window_app(self, hwnd: int) -> str:
        pid = self._ctypes.c_ulong(0)
        self._user32.GetWindowThreadProcessId(
            hwnd, self._ctypes.byref(pid))
        if not pid.value:
            return ""
        handle = self._kernel32.OpenProcess(0x1000, False, pid.value)
        if not handle:
            return ""
        try:
            buffer = self._ctypes.create_unicode_buffer(1024)
            size = self._ctypes.c_ulong(1024)
            if self._kernel32.QueryFullProcessImageNameW(
                    handle, 0, buffer, self._ctypes.byref(size)):
                return buffer.value.replace("\\", "/").rsplit("/", 1)[-1]
            return ""
        finally:
            self._kernel32.CloseHandle(handle)

    def list_windows(self) -> list[dict[str, str]]:
        ctypes = self._ctypes
        found: list[dict[str, str]] = []

        @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p,
                            ctypes.c_void_p)
        def callback(hwnd, _lparam):
            if self._user32.IsWindowVisible(hwnd):
                title = self._window_text(hwnd)
                if title:
                    found.append({
                        "id": str(int(hwnd)),
                        "title": title[:200],
                        "app": self._window_app(hwnd),
                    })
            return len(found) < 60

        self._user32.EnumWindows(callback, 0)
        return found

    def active_window(self) -> dict[str, str]:
        hwnd = self._user32.GetForegroundWindow()
        if not hwnd:
            return {"id": "", "title": "", "app": ""}
        return {"id": str(int(hwnd)),
                "title": self._window_text(hwnd)[:200],
                "app": self._window_app(hwnd)}

    def element_texts(self) -> list[str]:
        """Button/field names in the active window (text first).

        Child-control window text covers classic Win32 controls;
        modern apps may expose little here, which is exactly when
        the service falls back to a screenshot — never before.
        Password boxes are named as such, never read.
        """
        ctypes = self._ctypes
        hwnd = self._user32.GetForegroundWindow()
        if not hwnd:
            return []
        texts: list[str] = []

        @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p,
                            ctypes.c_void_p)
        def callback(child, _lparam):
            style = self._user32.GetWindowLongW(child, -16)  # GWL_STYLE
            if style & 0x0020:  # ES_PASSWORD
                texts.append("[password box — Sangam will not type here]")
            else:
                text = self._window_text(child)
                if text:
                    texts.append(text[:120])
            return len(texts) < 200

        self._user32.EnumChildWindows(hwnd, callback, 0)
        return texts

    def element_at(self, x: int, y: int) -> dict | None:
        """Name the control at a point (F2 label verification).

        WindowFromPoint gives the child control under the cursor;
        its window text is the button/field name for classic
        Win32 controls. Modern apps may expose nothing — then
        None, and the service asks every time instead of
        trusting the model's label. Password style is reported,
        never the contents."""
        ctypes = self._ctypes

        class POINT(ctypes.Structure):
            _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

        hwnd = self._user32.WindowFromPoint(POINT(int(x), int(y)))
        if not hwnd:
            return None
        style = self._user32.GetWindowLongW(hwnd, -16)  # GWL_STYLE
        if style & 0x0020:  # ES_PASSWORD
            return {"label": "", "password": True}
        label = self._window_text(hwnd)
        if not label:
            return None
        return {"label": label[:120], "password": False}

    def focus_is_password_box(self) -> bool:
        ctypes = self._ctypes

        class GUITHREADINFO(ctypes.Structure):
            _fields_ = [
                ("cbSize", ctypes.c_uint32),
                ("flags", ctypes.c_uint32),
                ("hwndActive", ctypes.c_void_p),
                ("hwndFocus", ctypes.c_void_p),
                ("hwndCapture", ctypes.c_void_p),
                ("hwndMenuOwner", ctypes.c_void_p),
                ("hwndMoveSize", ctypes.c_void_p),
                ("hwndCaret", ctypes.c_void_p),
                ("rcCaret", ctypes.c_long * 4),
            ]

        info = GUITHREADINFO()
        info.cbSize = ctypes.sizeof(GUITHREADINFO)
        if not self._user32.GetGUIThreadInfo(0, ctypes.byref(info)):
            return False
        if not info.hwndFocus:
            return False
        style = self._user32.GetWindowLongW(info.hwndFocus, -16)
        return bool(style & 0x0020)  # ES_PASSWORD

    def focus_window(self, window_id: str) -> None:
        try:
            hwnd = int(window_id)
        except (TypeError, ValueError):
            raise PlatformError(
                "That window could not be found any more.") from None
        if not self._user32.IsWindow(hwnd):
            raise PlatformError(
                "That window could not be found any more. "
                "Ask Sangam to look at the screen again.")
        self._user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        if not self._user32.SetForegroundWindow(hwnd):
            raise PlatformError(
                "Windows would not bring that window to the front. "
                "Click it yourself, then ask Sangam again.")

    def open_app(self, name: str) -> None:
        # ShellExecuteW with a bare program name, no shell, no
        # arguments — the service already refused shell hosts,
        # paths and metacharacters before this point.
        result = self._ctypes.windll.shell32.ShellExecuteW(  # type: ignore[attr-defined]
            None, "open", name, None, None, 1)  # SW_SHOWNORMAL
        if int(result) <= 32:
            raise PlatformError(
                f"Sangam could not open {name!r} on this computer. "
                "Check the app name, or open it yourself first.")

    # -- mouse --------------------------------------------------
    def cursor_pos(self) -> tuple[int, int]:
        class POINT(self._ctypes.Structure):
            _fields_ = [("x", self._ctypes.c_long),
                        ("y", self._ctypes.c_long)]

        point = POINT()
        if not self._user32.GetCursorPos(self._ctypes.byref(point)):
            raise PlatformError(
                "Sangam could not see where the mouse is.")
        return int(point.x), int(point.y)

    def esc_pressed(self) -> bool:
        # High bit = key currently down.
        return bool(self._user32.GetAsyncKeyState(0x1B) & 0x8000)

    def mouse_move(self, x: int, y: int) -> None:
        if not self._user32.SetCursorPos(int(x), int(y)):
            raise PlatformError("Sangam could not move the mouse.")

    def mouse_click(self, x: int, y: int, button: str = "left",
                    clicks: int = 1) -> None:
        self.mouse_move(x, y)
        down, up = {
            "left": (0x0002, 0x0004),
            "right": (0x0008, 0x0010),
            "middle": (0x0020, 0x0040),
        }[button]
        for _ in range(max(1, min(2, clicks))):
            self._user32.mouse_event(down, 0, 0, 0, 0)
            self._user32.mouse_event(up, 0, 0, 0, 0)

    def mouse_scroll(self, x: int, y: int, delta: int) -> None:
        self.mouse_move(x, y)
        self._user32.mouse_event(0x0800, 0, 0, int(delta), 0)

    def mouse_drag(self, x: int, y: int, to_x: int, to_y: int) -> None:
        import time

        self.mouse_move(x, y)
        self._user32.mouse_event(0x0002, 0, 0, 0, 0)  # left down
        try:
            steps = 12
            for i in range(1, steps + 1):
                self.mouse_move(
                    int(x + (to_x - x) * i / steps),
                    int(y + (to_y - y) * i / steps))
                time.sleep(0.02)
        finally:
            self._user32.mouse_event(0x0004, 0, 0, 0, 0)  # left up

    # -- keyboard -----------------------------------------------
    def _send_key(self, vk: int, up: bool = False) -> None:
        self._user32.keybd_event(vk, 0, 0x0002 if up else 0, 0)

    def press_keys(self, keys: list[str]) -> None:
        codes = [_vk_for(k) for k in keys]
        for code in codes:
            self._send_key(code)
        for code in reversed(codes):
            self._send_key(code, up=True)

    def type_text(self, text: str) -> None:
        # KEYEVENTF_UNICODE via SendInput: types any character
        # without depending on the keyboard layout.
        ctypes = self._ctypes

        class KEYBDINPUT(ctypes.Structure):
            _fields_ = [
                ("wVk", ctypes.c_uint16),
                ("wScan", ctypes.c_uint16),
                ("dwFlags", ctypes.c_uint32),
                ("time", ctypes.c_uint32),
                ("dwExtraInfo", ctypes.c_size_t),
            ]

        class INPUT(ctypes.Structure):
            class _Union(ctypes.Union):
                _fields_ = [("ki", KEYBDINPUT),
                            ("padding", ctypes.c_byte * 32)]

            _anonymous_ = ("u",)
            _fields_ = [("type", ctypes.c_uint32), ("u", _Union)]

        for char in text:
            for flags in (0x0004, 0x0004 | 0x0002):  # UNICODE, +KEYUP
                event = INPUT()
                event.type = 1  # INPUT_KEYBOARD
                event.ki.wVk = 0
                event.ki.wScan = ord(char)
                event.ki.dwFlags = flags
                sent = self._user32.SendInput(
                    1, ctypes.byref(event), ctypes.sizeof(INPUT))
                if sent != 1:
                    raise PlatformError(
                        "Sangam could not type on this computer.")


_BACKEND: Any = None


def get_backend() -> Any:
    """The platform backend for this computer (cached)."""
    global _BACKEND
    if _BACKEND is None:
        if sys.platform.startswith("win"):
            try:
                _BACKEND = WindowsBackend()
            except Exception:  # noqa: BLE001 — honest unavailable
                _BACKEND = UnavailableBackend()
        else:
            _BACKEND = UnavailableBackend()
    return _BACKEND
