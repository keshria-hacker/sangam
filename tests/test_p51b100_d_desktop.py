"""P51B100-D: title-bar geometry, splash watchdog, startup log.

Probed before fixing:
- Coarse-pointer app CSS grows tabs/tab-add to 44px (tab-close
  40-44px); inside the 40px merged row (36px content box,
  overflow hidden) they were clipped.
- The splash page watchdog judged total time, not silence: at
  45s it overwrote fresh bootstrap progress (every ~10s) with
  its generic line and the two flipped until ready/escalation;
  a slow state suppressed it forever, so a Python hang after
  escalation froze the elapsed time/log tail on screen.
- OS maximize/restore during the splash updated only the app
  setter (not yet defined): the splash button kept saying
  "Maximize" while maximized.
- _StartWatchdog garbage timeouts: NaN fired on first poll
  (killing a healthy start), a string raised, negative fired
  at once — the newer watchdogs already sane-clamp.
- Startup log: wall-clock seconds only (same-second phases
  looked simultaneous), embedded newlines could forge a line,
  no lock across watchdog/bootstrap threads; and --check
  created SangamData/logs with a misleading "shell start".
"""
import re
from pathlib import Path

import pytest

from desktop import shell
from desktop.titlebar import SPLASH_HTML, TITLEBAR_JS


def test_merged_row_geometry_caps_coarse_tabs_to_row():
    # 40px row, 46px controls, top resize edge clear of controls.
    assert "--sangam-titlebar-h:36px" in TITLEBAR_JS
    assert "width:46px;height:var(--sangam-titlebar-h)" in TITLEBAR_JS
    assert 'data-dir="n"]{top:0;left:10px;right:146px' in TITLEBAR_JS
    # Coarse 44px tabs would clip in the 36px content box.
    assert "#tabStrip .tab{height:32px;min-height:32px;max-height:32px}" \
        in TITLEBAR_JS
    assert "#tabStrip .tab-add{width:32px;height:32px" in TITLEBAR_JS
    assert "#tabStrip .tab .tab-close{width:24px;height:24px" \
        in TITLEBAR_JS


def test_splash_watchdog_judges_silence_not_total_time():
    assert "sgLastStatusAt" in SPLASH_HTML
    assert "now - sgLastStatusAt <= 35000" in SPLASH_HTML
    assert "No update for" in SPLASH_HTML
    # Slow log tail survives the stale watchdog line.
    assert "sgSplashSlow && sgLastStatusText" in SPLASH_HTML
    # Error is terminal: later progress never overwrites it.
    assert "if (sgSplashError && kind !== 'error') return;" in SPLASH_HTML
    # Old permanent slow suppression is gone.
    assert "if (sgSplashError || sgSplashSlow) return;" not in SPLASH_HTML


def test_os_maximize_restore_syncs_main_button_only():
    # The splash is now a small fixed window with no maximize
    # button to sync; OS maximize/restore syncs the main window.
    src = Path(shell.__file__).read_text(encoding="utf-8")
    for name in ("def on_maximized", "def on_restored"):
        seg = src.split(name, 1)[1][:900]
        assert "__sangamSetMaximized" in seg
        assert "__sangamSplashSetMaximized" not in seg


@pytest.mark.parametrize("kw", [
    {"splash_timeout": float("nan")},
    {"splash_timeout": float("inf")},
    {"splash_timeout": -5},
    {"splash_timeout": "x"},
    {"splash_timeout": True},
    {"app_timeout": None},
    {"poll_seconds": float("nan")},
    {"poll_seconds": "x"},
])
def test_start_watchdog_garbage_timeouts_never_fire_early(kw):
    fired = []
    wd = shell._StartWatchdog(fired.append, **kw)
    wd.arm(now=100.0)
    assert wd.check(now=101.0) is None  # healthy start survives
    assert fired == []
    assert wd.check(now=100.0 + 91.0) == "splash"  # still judges


def test_start_watchdog_garbage_now_and_clock():
    fired = []
    wd = shell._StartWatchdog(fired.append, clock=lambda: 50.0)
    wd.arm(now=float("nan"))
    assert wd.check(now="x") is None
    assert wd.check(now=50.0 + 91.0) == "splash"
    wd2 = shell._StartWatchdog(
        fired.append, clock=lambda: (_ for _ in ()).throw(RuntimeError))
    wd2.arm()
    assert wd2.check(now=10.0) is None


def test_startup_log_elapsed_one_line_plain(tmp_path):
    shell._startup_log(tmp_path, "shell start")
    shell._startup_log(tmp_path, "phase one\n2099-01-01 fake phase")
    shell._startup_log(tmp_path, "  spaced   phase  ")
    lines = (tmp_path / "logs" / "desktop-startup.log") \
        .read_text(encoding="utf-8").splitlines()
    assert len(lines) == 3  # no forged fourth line
    for line in lines:
        assert re.match(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} "
                        r"\+\d+\.\d+s \S", line), line
    assert lines[1].endswith("phase one 2099-01-01 fake phase")
    assert lines[2].endswith("spaced phase")


def test_check_creates_no_startup_log(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(shell, "app_root", lambda: tmp_path)
    monkeypatch.setattr(shell, "data_home", lambda root=None: tmp_path / "data")
    assert shell.main(["--check"]) == 0
    out = capsys.readouterr().out
    assert "Browser will NOT open" in out
    assert not (tmp_path / "data").exists()
