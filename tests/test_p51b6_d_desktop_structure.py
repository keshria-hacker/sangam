"""Phase 51 batch 6 agent D: desktop logo, plain startup, clean tree.

Owner defect: the Sangam logo in the tab/title bar was very small,
black and blurry. Root cause measured in Chromium: the mark occupies
only ~56% of the logo.png canvas, so the old 18px box showed a ~10px
glyph, and with no theme filter the near-black mark sat on the dark
bar at ~1.3:1 contrast. Pins: 28px box in the 40px merged row, the
256px source rendered at 42px and cropped (glyph ~23x24.5px measured,
centred), icon-512 in srcset for retina, the app's --logo-filter
token (black on light, inverted on dark) in bar and splash, splash
logo 84px box / 126px render, logo not HTML-draggable out of the
drag region.

Desktop robustness: window creation failures are plain words with
backend/lock cleanup (not a traceback pop-up + orphaned backend),
the plain-error message only claims a log was saved when it was,
the backend child does not duplicate the splash alarm as a pop-up,
the entry point guards its own import, and the spec disables
PyInstaller's windowed traceback.

Structure: the dead destructive manual repro script stays gone, and
runtime stores (hive, append-intent ledger, agent worktrees, skill
save history) are git- and Docker-ignored so using Sangam never
pollutes the working tree.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from desktop import shell  # noqa: E402
from desktop.titlebar import TITLEBAR_JS, splash_html  # noqa: E402


def test_titlebar_logo_big_sharp_and_theme_filtered():
    js = TITLEBAR_JS
    # 28px box in the 40px bar; source at 42px cropped by the box.
    assert ".sg-mark{width:28px;height:28px" in js
    assert ".sg-mark img{width:42px;height:42px" in js
    assert "width:18px;height:18px" not in js  # the tiny old box
    # Theme-aware: reuses the app token, black fallback on light.
    assert "filter:var(--logo-filter,brightness(0))" in js
    # Current high-res mark as the sole desktop source: icon-512's
    # padding is stable, so the crop geometry holds whether or not
    # logo.png is pre-cropped for the in-app surfaces.
    assert 'src="/assets/icon-512.png"' in js
    assert "/assets/logo.png" not in js
    # Dragging the mark drags the window, not an HTML image ghost.
    assert 'draggable="false"' in js
    assert "-webkit-user-drag:none" in js
    # Inactive window quiets the mark but keeps it visible.
    assert ".sg-mark{opacity:.8}" in js
    # Merged-row geometry untouched: 40px bar, 46px controls.
    assert "--sangam-titlebar-h:40px" in js
    assert "button{width:46px" in js


def test_splash_logo_big_sharp_and_theme_filtered():
    html = splash_html("data:image/png;base64,AAAA")
    assert "--logo-filter:brightness(0);" in html
    assert "--logo-filter:brightness(0) invert(1);" in html
    assert ".sg-mark{width:28px;height:28px" in html
    # Logo embedded once as --sg-logo; mark paints it at 42px in the
    # 28px box, big logo at 126px in the 84px box (same crop as the
    # old two <img> copies).
    assert html.count("data:image/png;base64,") == 1
    assert "background-size:42px 42px" in html
    assert ".logo{width:84px;height:84px" in html
    assert "background-size:126px 126px" in html
    assert html.count("filter:var(--logo-filter)") == 2
    assert "width:18px;height:18px" not in html
    assert ".logo{width:64px" not in html


def test_plain_startup_error_only_claims_saved_log_when_saved(
    tmp_path, monkeypatch, capsys
):
    # Point the data home at a writable tmp dir: log really saved,
    # and the message names that real path (not SangamData, which
    # does not exist in a source checkout).
    monkeypatch.setattr(shell, "data_home", lambda *_a, **_k: tmp_path)
    monkeypatch.setattr(shell, "is_frozen", lambda: False)
    try:
        raise RuntimeError("boom")  # noqa: TRY301 - real traceback for the log
    except RuntimeError as exc:
        shell._plain_startup_error(exc, show_dialog=False)
    err = capsys.readouterr().err
    assert "Sangam could not start." in err
    assert "RuntimeError: boom" in err
    assert str(tmp_path / "logs" / "desktop-backend.log") in err
    assert "SangamData/logs" not in err
    log = (tmp_path / "logs" / "desktop-backend.log").read_text(encoding="utf-8")
    assert "RuntimeError: boom" in log
    assert "Traceback" in log  # detail in the log, not in the dialog


def test_plain_startup_error_honest_when_log_cannot_be_saved(
    tmp_path, monkeypatch, capsys
):
    # Data home under a regular file: mkdir/open must fail there.
    blocker = tmp_path / "file"
    blocker.write_text("x", encoding="utf-8")
    monkeypatch.setattr(
        shell, "data_home", lambda *_a, **_k: blocker / "data"
    )
    monkeypatch.setattr(shell, "is_frozen", lambda: True)
    # Temp fallback also unwritable: point it under the blocker too.
    import tempfile

    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(blocker / "tmp"))
    shell._plain_startup_error(RuntimeError("read-only"), show_dialog=False)
    err = capsys.readouterr().err
    assert "could not be saved to a log file" in err
    assert "is saved in" not in err


def test_backend_child_and_sandbox_never_pop_traceback():
    src = (_ROOT / "desktop" / "shell.py").read_text(encoding="utf-8")
    # Backend child logs only; the splash is the owner's one message.
    assert "_plain_startup_error(exc, show_dialog=False)" in src
    # Sandbox child failure is plain stderr for the code-run panel.
    assert "Sangam code runner could not start" in src
    # Window creation sits inside the plain-words cleanup guard.
    assert "Window creation is a real first-open failure point" in src
    guard = src.split("Window creation is a real first-open failure point", 1)[1]
    assert "webview.create_window(" in guard
    assert "stop_backend(backend_proc)" in guard
    assert "lock.release()" in guard


def test_entry_point_guards_import_and_spec_kills_traceback_popup():
    entry = (_ROOT / "desktop" / "sangam_desktop.py").read_text(encoding="utf-8")
    assert "_fail_plainly" in entry
    assert "except BaseException" in entry
    spec = (_ROOT / "desktop" / "Sangam.spec").read_text(encoding="utf-8")
    assert "disable_windowed_traceback=True" in spec
    assert "disable_windowed_traceback=False" not in spec


def test_dead_manual_repro_stays_gone():
    # It ran a destructive DB script at import (DELETE FROM
    # auth_sessions, printed a token), used the pre-mainfiles
    # 'backend' path, collected 0 tests and was excluded everywhere.
    assert not (_ROOT / "tests" / "manual" / "test_chat_manual.py").exists()
    assert not (_ROOT / "tests" / "manual").exists()
    pyproject = (_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "tests/manual" not in pyproject
    assert 'norecursedirs = ["tests/fixtures"]' in pyproject


def test_runtime_stores_never_pollute_the_tree():
    gitignore = (_ROOT / ".gitignore").read_text(encoding="utf-8")
    dockerignore = (_ROOT / ".dockerignore").read_text(encoding="utf-8")
    for pattern in (
        "mainfiles/hive/",
        ".sangam-intents/",
        ".sangam-worktrees/",
        ".skill-history/",
    ):
        assert pattern in gitignore, pattern
    for pattern in (
        "mainfiles/hive/",
        "**/.sangam-intents/",
        "**/.sangam-worktrees/",
        "**/.skill-history/",
    ):
        assert pattern in dockerignore, pattern
    # The old single-file hive rule is gone (whole store is user data).
    assert "mainfiles/hive/outcomes.json" not in gitignore
    assert "mainfiles/hive/outcomes.json" not in dockerignore
    # Source that merely shares a name is not hidden.
    assert (_ROOT / "mainfiles" / "backend" / "hive.py").exists()
    assert (_ROOT / "mainfiles" / "backend" / "skills" / "versioning.py").exists()


def test_no_written_name_in_top_row():
    # Owner: logo / tabs / controls only, minimal Chrome-like row.
    # The name survives as accessible name + tooltip, not visible text.
    js = TITLEBAR_JS
    assert "sg-name" not in js
    assert ">Sangam</span>" not in js
    assert 'aria-label="Sangam" title="Sangam"' in js
    assert "aria-label', 'Sangam window controls'" in js
    # Soft state change, reference motion range, no layout jump.
    assert "transition:background-color .12s ease" in js
    html = splash_html("data:image/png;base64,AAAA")
    bar = html.split("</div>", 1)[0]
    assert "sg-name" not in html
    assert 'aria-label="Sangam" title="Sangam"' in html
    assert "<h1>Sangam</h1>" in html  # splash heading stays; row has no name
    assert bar.count("Sangam") >= 1  # aria/title only in the row


def test_taskbar_ico_legible_at_every_size():
    # Owner: taskbar icon was a small black blur. Every size is now
    # rendered from the cropped current mark on a chalk tile.
    # Inspect in a subprocess: the suite stubs PIL in-process.
    import subprocess

    code = (
        "from PIL import Image;"
        f"ico=Image.open(r'{_ROOT / 'desktop' / 'Sangam.ico'}');"
        # Batch 7: full DPI ladder (exact pin in p51b7a tests); the
        # batch-6 sizes must all still be present.
        "assert {(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),"
        "(256,256)} <= set(ico.info['sizes']), ico.info['sizes'];"
        "floors={16:30,24:60,32:100};"
        "[exec(\"ico.size=(s,s); im=ico.convert('RGBA'); px=list(im.getdata());"
        "opaque=sum(1 for p in px if p[3]>200);"
        "dark=sum(1 for p in px if p[3]>200 and sum(p[:3])/3<80);"
        "light=sum(1 for p in px if p[3]>200 and sum(p[:3])/3>200);"
        "assert opaque>s*s*0.9,(s,opaque);"
        "assert dark>=floors.get(s,200),(s,dark);"
        "assert light>dark,(s,light,dark)\") "
        "for s in (16,24,32,48,64,128,256)];"
        "print('ico legible')"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], check=False, capture_output=True, text=True
    )
    assert result.returncode == 0, result.stdout + result.stderr
    # Generator is checked in and derives from icon-512 cropped.
    gen = (_ROOT / "desktop" / "make_icon.py").read_text(encoding="utf-8")
    assert "icon-512.png" in gen and "getbbox" in gen
