"""Swarm C hang findings (owner build: pywebview 6.2.1, white
"not responding" first open).

Pins: pywebview ceiling <7, WM_SETICON via SendMessageTimeoutW +
SMTO_ABORTIFHUNG (never synchronous), splash page-side 45s watchdog
(still-starting + Close + log) with the logo embedded once, and
bootstrap alive-but-never-ready escalation surfacing the log tail.
"""
from pathlib import Path

from desktop import shell
from desktop.titlebar import SPLASH_HTML, splash_html

ROOT = Path(__file__).resolve().parents[1]
ICO = ROOT / "desktop" / "Sangam.ico"


def test_pywebview_pinned_below_7():
    req = (ROOT / "desktop" / "requirements-desktop.txt").read_text(encoding="utf-8")
    line = next(ln for ln in req.splitlines() if ln.startswith("pywebview"))
    assert line.strip() == "pywebview>=5.0,<7"


class _Native:
    Handle = 4242


class _Window:
    native = _Native()


class _FakeUser32:
    def __init__(self, dpi=96, send_ok=True):
        self.dpi, self.send_ok = dpi, send_ok
        self.loads, self.messages, self.destroyed = [], [], []
        self._next = 1000

    def GetDpiForWindow(self, hwnd):  # noqa: N802,ARG002
        return self.dpi

    def LoadImageW(self, _i, path, kind, cx, cy, flags):  # noqa: N802,ARG002
        self.loads.append(cx)
        self._next += 1
        return self._next

    def SendMessageTimeoutW(self, hwnd, msg, wparam, lparam,  # noqa: N802
                            flags, timeout, result):
        self.messages.append((hwnd, msg, wparam, lparam, flags, timeout))
        return 1 if self.send_ok else 0

    def DestroyIcon(self, handle):  # noqa: N802
        self.destroyed.append(handle)
        return 1


def setup_function():
    shell._WINDOW_ICON_HANDLES.clear()


def test_icon_send_is_timeout_abort_if_hung_never_synchronous():
    fake = _FakeUser32()
    assert shell.apply_windows_window_icon(
        _Window(), str(ICO), user32=fake, platform="win32")
    assert [(m[4], m[5]) for m in fake.messages] == [(0x0002, 500)] * 2
    src = (ROOT / "desktop" / "shell.py").read_text(encoding="utf-8")
    assert "user32.SendMessageW(" not in src  # no synchronous send left


def test_icon_send_failure_not_cached_and_retries():
    fake = _FakeUser32(send_ok=False)  # hung window: abort-if-hung
    assert not shell.apply_windows_window_icon(
        _Window(), str(ICO), user32=fake, platform="win32")
    fake.send_ok = True  # window recovered: next event must retry
    assert shell.apply_windows_window_icon(
        _Window(), str(ICO), user32=fake, platform="win32")
    assert len(fake.loads) == 4  # reloaded, not a cached false success
    assert fake.destroyed == [1001, 1002]  # first pair replaced, not leaked
    # And now it is cached.
    assert shell.apply_windows_window_icon(
        _Window(), str(ICO), user32=fake, platform="win32")
    assert len(fake.loads) == 4


def test_splash_watchdog_45s_close_and_log_page_side():
    html = splash_html("data:image/png;base64,AAAA")
    assert "}, 45000);" in html
    assert "setInterval(sgWatchdog, 5000)" in html  # P51B100-D
    assert "Still starting" in html
    assert "SangamData/logs/desktop-backend.log" in html
    # Watchdog offers Close and never overwrites an error state.
    watchdog = html.split("var sgWatchdog", 1)[1].split("setTimeout", 1)[0]
    assert "sg-close-main" in watchdog and "close.hidden = false" in watchdog
    # P51B76-D/P51B100-D: never overwrites a FRESH status (slow
    # escalation included); silence past 35s is judged instead.
    assert "now - sgLastStatusAt <= 35000" in watchdog
    # 'slow' escalation kind: Close shown, spinner kept.
    assert "kind === 'slow'" in html
    assert "__SANGAM" not in html and "__SANGAM" not in SPLASH_HTML


def test_splash_logo_embedded_once():
    html = splash_html("data:image/png;base64,AAAA")
    assert html.count("data:image/png;base64,AAAA") == 1
    assert "--sg-logo:url(" in html
    assert html.count("background-image:var(--sg-logo)") == 2
    assert 'class="has-logo"' in html
    assert 'class="no-logo"' in SPLASH_HTML  # text fallback intact


def test_backend_log_tail_bounded(tmp_path):
    log = tmp_path / "desktop-backend.log"
    log.write_text("\n".join(f"line {i}" for i in range(500)) + "\n", encoding="utf-8")
    tail = shell._backend_log_tail(log)
    assert tail.splitlines()[-1] == "line 499"
    assert len(tail.splitlines()) <= 12
    assert len(tail) <= 1600
    assert shell._backend_log_tail(tmp_path / "missing.log") == ""
    log.write_text("", encoding="utf-8")
    assert shell._backend_log_tail(log) == ""


def test_slow_start_message_surfaces_tail_and_log_path():
    msg = shell._slow_start_message(181.9, "Traceback: boom")
    assert "181s" in msg
    assert "desktop-backend.log" in msg
    assert "Last log lines:\nTraceback: boom" in msg
    assert "still trying" in msg  # not terminal, honestly
    assert "log is empty" in shell._slow_start_message(200, "")


def test_bootstrap_timeout_is_error_with_retry_not_endless_slow():
    # Owner requirement 2026-12-26: a timeout is plain words on
    # the splash with Try again / Close, never an endless slow
    # splash. Try again keeps waiting on a live backend.
    src = (ROOT / "desktop" / "shell.py").read_text(encoding="utf-8")
    boot = src[src.index("def bootstrap():"):src.index("except Exception as exc:", src.index("def bootstrap():"))]
    assert "timeout_s=BACKEND_TIMEOUT_SECONDS" in boot
    assert 'show_error("timeout")' in boot
    # show_error lives beside bootstrap (shared with its
    # exception guard); the log tail rides its error text.
    show = src[src.index("def show_error"):src.index("def bootstrap():")]
    assert "_backend_log_tail(log_path)" in show
    assert "retry_requested" in show
    assert "escalated = True" not in boot
