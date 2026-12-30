"""Phase 51 batch 23 agent D: FINAL frozen seam.

Small safe desktop fix found by probe this batch: desktop prefs
were strict-bool on LOAD (a hand-edited "false" string is dropped)
but save_desktop_prefs coerced with bool(), and bool("false") is
True — so a corrupt/hand-edited value flipped ON and was then
persisted as a real true. WindowBridge likewise accepted unknown
keys and non-bool prefs verbatim, so get_desktop_prefs could hand
JS a truthy "false" string. Both now apply the same strict rule
as load_desktop_prefs. ensure_data_dirs also relied on ambient
frozen state; it now states frozen=True (its SangamData layout by
definition), zero behaviour change at its frozen callers.

The rest pins the final-seam launch invariants the frozen proof
exercises: --check prints the plan without opening anything, the
frozen backend command re-invokes the same program, and user data
lives in SangamData next to the program. Frozen Linux first-open
proof (fresh SangamData, welcome/register/login/chat/code/
restart) is in docs/planning/phase51/P51B23-D.md. Windows
GUI/taskbar cannot run in this VM; the owner's rebuild is proof.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from desktop.shell import (  # noqa: E402
    DESKTOP_PREF_DEFAULTS,
    WindowBridge,
    backend_command,
    data_home,
    ensure_data_dirs,
    load_desktop_prefs,
    main,
    save_desktop_prefs,
)


def test_save_prefs_never_coerces_false_string_to_true(tmp_path):
    saved = save_desktop_prefs(tmp_path, {
        "always_on_top": "false",   # bool("false") is True: was ON
        "start_maximized": 1,       # non-bool: default, not True
        "remember_window": False,   # real bool: kept
        "evil": True,               # unknown: dropped
    })
    assert saved == {"always_on_top": False,
                     "start_maximized": False,
                     "remember_window": False}
    on_disk = json.loads(
        (tmp_path / "desktop-prefs.json").read_text(encoding="utf-8"))
    assert on_disk == saved
    assert load_desktop_prefs(tmp_path) == saved


def test_bridge_prefs_are_validated_like_load():
    bridge = WindowBridge(prefs={"always_on_top": "false",
                                 "remember_window": False,
                                 "evil": 1})
    assert bridge.get_desktop_prefs() == {
        **DESKTOP_PREF_DEFAULTS, "remember_window": False}
    assert WindowBridge(prefs="junk").get_desktop_prefs() == \
        DESKTOP_PREF_DEFAULTS
    # A real toggle still applies and reaches the sink validated.
    seen = []
    bridge = WindowBridge(prefs_sink=seen.append)
    bridge.set_desktop_pref("always_on_top", True)
    assert seen[-1]["always_on_top"] is True


def test_check_prints_plan_and_opens_nothing(capsys):
    assert main(["--check", "--no-lan"]) == 0
    out = capsys.readouterr().out
    assert "Sangam desktop check:" in out
    assert "host=127.0.0.1" in out and "lan=False" in out
    assert "Browser will NOT open" in out


def test_frozen_launch_invariants(tmp_path):
    # Frozen backend is this same program re-invoked, never a
    # separate Python or a browser.
    cmd = backend_command("127.0.0.1", 8001, frozen=True,
                          executable="Sangam.exe")
    assert cmd == ["Sangam.exe", "--sangam-backend",
                   "--host", "127.0.0.1", "--port", "8001"]
    # User data lives in SangamData next to the program, and the
    # layout the first open needs is created there (idempotent).
    assert data_home(tmp_path, frozen=True) == tmp_path / "SangamData"
    data = ensure_data_dirs(tmp_path)
    assert data == tmp_path / "SangamData"
    for sub in ("history", "uploads", "models", "workspace", "logs"):
        assert (data / sub).is_dir(), sub
    assert ensure_data_dirs(tmp_path) == data
