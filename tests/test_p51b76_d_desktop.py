"""P51B76-D desktop/frozen/installer defect hunt.

Probed defects, each pinned:
- title-bar injection queued behind a hung splash evaluate_js
  (frameless window left with no controls);
- bootstrap load_url unguarded (thread died, splash forever);
- backend BELOW_NORMAL forever (warm-up protection never lifted);
- splash watchdog overwriting the slow-start log-tail escalation;
- extension registration the one unstaggered desktop warm job;
- service worker awaiting Cache Storage unbounded (white screen);
- build script wildcard paths ([brackets]) + Remove-Item prompt
  hang on a non-empty preserve folder.
"""
import threading
import time
from pathlib import Path
from types import SimpleNamespace

from desktop import shell

ROOT = Path(__file__).resolve().parents[1]


def test_titlebar_not_blocked_by_hung_splash_eval():
    release = threading.Event()
    done = []

    class Window:
        def evaluate_js(self, script):
            if script == "hang":
                release.wait(5)
            done.append(script)

    window = Window()
    shell._eval_js_async(window, "hang", key="splash-status")
    time.sleep(0.2)  # splash eval now parked in the worker
    shell._eval_js_async(window, "TITLEBAR", critical=True)
    deadline = time.monotonic() + 2
    while "TITLEBAR" not in done and time.monotonic() < deadline:
        time.sleep(0.02)
    release.set()
    assert "TITLEBAR" in done


def test_load_app_url_retries_then_succeeds():
    calls = []

    class Window:
        def load_url(self, url):
            calls.append(url)
            if len(calls) < 3:
                raise RuntimeError("renderer busy")

    assert shell._load_app_url(Window(), "http://127.0.0.1:8001",
                               sleep_fn=lambda _s: None) is True
    assert len(calls) == 3


def test_load_app_url_failure_is_reported_not_raised():
    class Window:
        def load_url(self, url):
            raise RuntimeError("window gone")

    assert shell._load_app_url(Window(), "http://127.0.0.1:8001",
                               sleep_fn=lambda _s: None) is False
    # Garbage attempts/sleep never raise into bootstrap.
    assert shell._load_app_url(Window(), "x", attempts="many",
                               sleep_fn=None) is False


def test_restore_backend_priority_windows_only():
    seen = {}

    class Kernel32:
        def OpenProcess(self, access, inherit, pid):
            seen["open"] = (access, inherit, pid)
            return 4242

        def SetPriorityClass(self, handle, priority):
            seen["set"] = (handle, priority)
            return 1

        def CloseHandle(self, handle):
            seen["close"] = handle
            return 1

    proc = SimpleNamespace(pid=1234)
    assert shell._restore_backend_priority(
        proc, platform="win32", kernel32=Kernel32()) is True
    assert seen["open"] == (0x0200, False, 1234)
    assert seen["set"] == (4242, 0x20)  # NORMAL_PRIORITY_CLASS
    assert seen["close"] == 4242
    # Off Windows / no proc / garbage pid: plain no-op, never raises.
    assert shell._restore_backend_priority(
        proc, platform="linux", kernel32=Kernel32()) is False
    assert shell._restore_backend_priority(
        None, platform="win32", kernel32=Kernel32()) is False
    assert shell._restore_backend_priority(
        SimpleNamespace(pid="x"), platform="win32",
        kernel32=Kernel32()) is False


def test_splash_watchdog_never_overwrites_slow_escalation():
    # P51B100-D: freshness, not permanent suppression — a fresh
    # slow escalation is never overwritten, a stale one (Python
    # hung after escalating) keeps its log tail and gains a plain
    # no-update line instead of freezing forever.
    src = (ROOT / "desktop/titlebar.py").read_text(encoding="utf-8")
    assert "sgSplashSlow = kind === 'slow'" in src
    assert "now - sgLastStatusAt <= 35000" in src
    assert "sgSplashSlow && sgLastStatusText" in src


def test_extension_registration_staggered_on_desktop():
    src = (ROOT / "mainfiles/backend/main.py").read_text(encoding="utf-8")
    i = src.index("async def _register_extensions_bg")
    snippet = src[i:i + 600]
    assert "_desktop_warm_delay(3.0)" in snippet
    assert snippet.index("_desktop_warm_delay") < snippet.index(
        "to_thread(_register_extensions)")


def test_service_worker_cache_lookup_is_bounded():
    src = (ROOT / "mainfiles/frontend/sw.js").read_text(encoding="utf-8")
    assert "CACHE_TIMEOUT_MS" in src
    assert "Promise.race" in src
    # No unbounded await of Cache Storage on the response path.
    assert "const cache = await caches.open(CACHE);\n  const cached" not in src


def test_build_script_literal_paths_and_no_prompt_hang():
    src = (ROOT / "desktop/build-desktop.ps1").read_text(encoding="utf-8")
    assert src.count("LiteralPath") >= 20
    for bare in ("Test-Path $", "Move-Item $", "Remove-Item $",
                 "Get-Item $", "Set-Content -Path", "Add-Content -Path",
                 "Tee-Object -FilePath"):
        assert bare not in src, bare
    # Preserve folder removed only when empty (no confirmation prompt).
    assert "Get-ChildItem -LiteralPath $PreserveDir" in src
