"""P51B125-D: desktop final frozen + build/install plain recheck.

Static probe before fixing: 0/16 (no PowerShell/cmd here; the
owner laptop is the Windows proof):

- The installer said set-aside data "replaces any data in the
  install folder" / "newest copy wins" -- false since P51B124-D
  refuses both-copies in preflight and restoring never deletes.
- Build packaging/incomplete/start-check failures said only
  "the log above shows where" with no do-not-use / next step,
  and the could-not-run start check lacked the "Do not use
  this build" its timeout/exit-code siblings carry. Same class
  in the Linux build script.
- Three installer preflight failures (path too long, Start
  menu folder unusable, shortcuts cannot be created) carried
  a raw reason and "Nothing was installed" but no next step;
  the preflight footer only promises nothing changed.
- Build Done (ps1 + bat) never named the install step, so a
  first-time owner could stop at the portable exe and Windows
  Search would never find Sangam.
- ``Sangam --check`` output (copied into build/install logs,
  photographed by the owner) opened with raw launch-plan
  jargon and never said it does not open Sangam/the browser.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD_PS1 = "desktop/build-desktop.ps1"
BUILD_BAT = "desktop/build-desktop.bat"
BUILD_SH = "desktop/build-desktop.sh"
INSTALL = "desktop/install/install-sangam.ps1"


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def _seg(src, frag, width=420):
    i = src.index(frag)
    return src[i:i + width]


def test_installer_set_aside_restore_never_claims_replacing():
    src = _read(INSTALL)
    assert "it replaces any data in the install folder" not in src
    assert "newest copy, so it wins" not in src
    seg = _seg(src, "Found data set aside")
    assert "Nothing already in the install folder is replaced" in seg


def test_build_packaging_failures_say_do_not_use_and_next_step():
    src = _read(BUILD_PS1)
    for frag in ("Packaging stopped before",
                 "is not from this build",
                 "no _internal folder",
                 "is incomplete (missing",
                 "is empty). The log"):
        seg = _seg(src, frag, 340)
        assert "Do not use this build" in seg, frag
        assert "run this again" in seg, frag
    seg = _seg(src, "build environment was not created", 340)
    assert "Delete any half-made venv-desktop folder" in seg
    seg = _seg(src, "could not be run for its start check", 340)
    assert "Do not use this build" in seg
    assert "run this again" in seg


def test_linux_build_incomplete_failures_say_do_not_use():
    src = _read(BUILD_SH)
    assert src.count("Do not use this build") >= 4
    for frag in ("was not created", "no _internal folder",
                 "missing or empty", "is not from this build"):
        seg = _seg(src, frag, 340)
        assert "Do not use this build" in seg, frag
        assert "run this again" in seg, frag


def test_installer_preflight_failures_carry_a_next_step():
    src = _read(INSTALL)
    # Preflight footer only says nothing changed, so each of
    # these must name what to do next itself.
    seg = _seg(src, "install path would be too long")
    assert "Nothing was installed" in seg
    assert "portable copy" in seg and "dist\\Sangam" in seg
    for frag in ("Start menu folder ($StartMenuDir) could not be used",
                 "Windows could not create shortcuts"):
        seg = _seg(src, frag)
        assert "Nothing was installed" in seg, frag
        assert "run this installer again" in seg, frag


def test_build_done_names_the_install_for_search_step():
    for rel in (BUILD_PS1, BUILD_BAT):
        src = _read(rel)
        done = src[src.index("Done. Your desktop app"):]
        assert "Windows Search finds Sangam" in done, rel
        assert "install-sangam.bat" in done, rel


def test_check_opens_with_plain_what_this_is_line():
    src = _read("desktop/shell.py")
    plain = src.index("Sangam start check: this only checks")
    detail = src.index("Sangam desktop check: root=")
    assert plain < detail
    seg = src[plain:detail]
    assert "does not open Sangam or the browser" in seg
    assert "if a" in seg and "ABSENT, follow that line" in seg
    # The ABSENT line itself names the free fix and next step.
    seg = _seg(src, "ABSENT - install", 220)
    assert "free Microsoft Edge" in seg
    assert "then open" in seg and "Sangam again" in seg


def test_scripts_stay_ascii_crlf():
    for rel in (BUILD_PS1, BUILD_BAT, INSTALL,
                "desktop/install/uninstall-sangam.ps1"):
        raw = (ROOT / rel).read_bytes()
        raw.decode("ascii")
        assert b"\r\n" in raw
        assert b"\n" not in raw.replace(b"\r\n", b"")
