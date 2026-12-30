"""P51B114-D: build-desktop.bat/.ps1/.sh plain states.

Typo'd options, missing Python/deps/files, locked/partial dist,
log truth, exit codes and one-line owner guidance. The .sh is
exercised live in a skeleton folder with a stub venv python;
the Windows scripts are pinned statically (no PowerShell/cmd
on this machine - Windows proof stays the owner's laptop).
"""
import os
import pathlib
import shutil
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[1]
BAT = (ROOT / "desktop/build-desktop.bat").read_text(encoding="utf-8")
PS1 = (ROOT / "desktop/build-desktop.ps1").read_text(encoding="utf-8")
SH = (ROOT / "desktop/build-desktop.sh").read_text(encoding="utf-8")
README = (ROOT / "desktop/README.md").read_text(encoding="utf-8")


# --- typo'd options: refused plainly, before anything --------------

def test_ps1_typo_option_refused_before_lock_and_log():
    assert "[CmdletBinding(PositionalBinding = $false)]" in PS1
    assert "ValueFromRemainingArguments" in PS1
    refusal = PS1.index("the build does not understand")
    assert refusal < PS1.index("SangamDesktopBuild-")
    assert refusal < PS1.index('Set-Content -LiteralPath $Log')
    assert "This build takes no options" in PS1
    assert "Nothing was built or changed" in PS1
    # a passed common parameter must not change the Continue rule
    assert '$ErrorActionPreference = "Continue"' in PS1


def test_bat_typo_option_refused_before_powershell():
    assert 'if not "%~1"==""' in BAT
    assert BAT.index('if not "%~1"==""') < BAT.index('"%PS_EXE%" -NoProfile')
    assert "This build takes no options" in BAT
    assert "exit /b 1" in BAT


def test_sh_typo_option_refused_first():
    assert 'if [ "$#" -ne 0 ]' in SH
    assert SH.index('if [ "$#" -ne 0 ]') < SH.index("flock")
    assert "This build takes no options" in SH


def test_readme_one_line_guidance_matches():
    assert "build takes no options" in README
    assert "writes no new log" in README


# --- missing pieces named plainly -----------------------------------

def test_bat_missing_ps1_plain_not_stale_log():
    assert 'if not exist "%~dp0build-desktop.ps1"' in BAT
    # P51B121-D: folder/empty script refused too, same plain words.
    assert "this copy is incomplete and" in BAT
    assert "%%~zF==0 goto :bad_script" in BAT


def test_source_files_gate_both_builds():
    for src in (PS1, SH):
        assert "is missing from this Sangam folder" in src
        assert "requirements.txt" in src
        assert "Sangam.spec" in src
    # ps1 gate runs before Python probing / preserving data
    assert PS1.index("is missing from this Sangam folder") < \
        PS1.index("Python found:")
    assert SH.index("is missing from this Sangam folder") < \
        SH.index("Keeping your SangamData")


def test_missing_deps_plain_next_steps():
    # Windows: pip/venv/packaging failures carry the next step
    assert "check your internet" in PS1
    assert "half-made venv-desktop" in PS1
    assert "Packaging did not finish" in PS1
    # Linux: same, plus venv support and damaged-venv pip
    assert "could not create the build environment" in SH
    assert "python3-venv" in SH
    assert "its package installer (pip) does not run" in SH
    assert SH.count("check your internet") >= 2
    assert "packaging did not finish" in SH


# --- log truth --------------------------------------------------------

def test_bat_failure_log_claim_conditional():
    assert "exact error is in desktop-build.log" not in BAT
    assert "dist may be empty" not in BAT
    assert "If desktop-build.log was saved" in BAT
    assert "message above says exactly what happened" in BAT


def test_ps1_log_write_failure_admitted():
    assert "LogWriteFailed" in PS1
    assert "could not be kept up to date" in PS1
    assert "Send a photo of this window" in PS1
    # restore warning (with the safe path) reaches the log
    assert 'Write-Log "WARNING: $Item could not be put back' in PS1
    assert 'Write-Host "WARNING: $Item could not be put back' not in PS1


def test_ps1_preserve_restore_create_failures_plain():
    assert "could not be set aside safely" in PS1
    assert "could not be created to put your data back" in PS1


def test_sh_dist_shape_and_needed_regular_files():
    assert "is a file, not the folder a build expects" in SH
    assert '[ ! -f "$needed" ] || [ ! -s "$needed" ]' in SH
    assert "[ ! -f dist/Sangam/Sangam ]" in SH
    assert "could not be set aside safely" in SH


def test_windows_scripts_stay_ascii_crlf():
    for rel in ("desktop/build-desktop.ps1", "desktop/build-desktop.bat"):
        raw = (ROOT / rel).read_bytes()
        raw.decode("ascii")
        assert b"\r\n" in raw
        assert raw.replace(b"\r\n", b"").find(b"\n") == -1


# --- live .sh skeleton ------------------------------------------------

def _skeleton(tmp_path, stub=None, source_files=True):
    base = tmp_path / "sangam"
    (base / "desktop").mkdir(parents=True)
    shutil.copy(ROOT / "desktop/build-desktop.sh",
                base / "desktop/build-desktop.sh")
    if source_files:
        (base / "requirements.txt").write_text("x\n", encoding="utf-8")
        (base / "desktop/requirements-desktop.txt").write_text("x\n", encoding="utf-8")
        (base / "desktop/Sangam.spec").write_text("x\n", encoding="utf-8")
    if stub is not None:
        bindir = base / "venv-desktop/bin"
        bindir.mkdir(parents=True)
        py = bindir / "python"
        py.write_text(stub, encoding="utf-8")
        py.chmod(0o755)
    return base


def _run(base, *args):
    # df shim: the test tmpfs is smaller than the build's 4 GB
    # free-disk gate, which is not what these cases exercise.
    shim = base / ".shim"
    shim.mkdir(exist_ok=True)
    df = shim / "df"
    df.write_text("#!/bin/sh\necho 'Filesystem 1024-blocks Used Available Capacity Mounted'\n"
                  "echo '/dev/x 999999999 1 99999999 1% /'\n", encoding="utf-8")
    df.chmod(0o755)
    # The build checks python3 before the venv. Use the same 3.12 fixture
    # for both so a different system Python cannot mask the tested failure.
    stub = base / "venv-desktop/bin/python"
    if stub.is_file():
        (shim / "python3").symlink_to(stub)
    env = dict(os.environ, PATH=f"{shim}:/usr/bin:/bin")
    return subprocess.run(
        ["bash", "desktop/build-desktop.sh", *args],
        cwd=base, capture_output=True, text=True, env=env, timeout=60, check=False)


def test_live_sh_typo_refused_nothing_created(tmp_path):
    base = _skeleton(tmp_path)
    p = _run(base, "--quite")
    assert p.returncode == 1
    assert "does not understand: --quite" in p.stdout
    assert "takes no options" in p.stdout
    assert not (base / "venv-desktop").exists()
    assert not (base / "dist").exists()


def test_live_sh_missing_source_named_data_untouched(tmp_path):
    base = _skeleton(tmp_path, source_files=False)
    data = base / "dist/Sangam/SangamData"
    data.mkdir(parents=True)
    (data / "keep.txt").write_text("mine", encoding="utf-8")
    p = _run(base)
    assert p.returncode == 1
    assert "requirements.txt is missing from this Sangam folder" in p.stdout
    assert (data / "keep.txt").read_text(encoding="utf-8") == "mine"
    assert not (base / "dist/.sangam-preserved").exists()


def test_live_sh_dist_is_a_file_plain(tmp_path):
    base = _skeleton(tmp_path)
    (base / "dist").write_text("not a folder", encoding="utf-8")
    p = _run(base)
    assert p.returncode == 1
    assert "dist is a file, not the folder" in p.stdout


_STUB_HEAD = """#!/bin/sh
case "$*" in
  *version_info*) echo 3.12; exit 0 ;;
esac
"""


def test_live_sh_damaged_venv_pip_plain(tmp_path):
    stub = _STUB_HEAD + "exit 1\n"
    base = _skeleton(tmp_path, stub=stub)
    p = _run(base)
    assert p.returncode == 1
    assert "venv-desktop folder is damaged" in p.stdout
    assert "Delete the venv-desktop folder" in p.stdout


def test_live_sh_pip_install_failure_plain_internet(tmp_path):
    stub = _STUB_HEAD + """case "$*" in
  *"pip --version"*) echo pip; exit 0 ;;
  *"install --upgrade pip"*) exit 0 ;;
  *"pip install"*) echo "ERROR: no network" >&2; exit 1 ;;
esac
exit 0
"""
    base = _skeleton(tmp_path, stub=stub)
    p = _run(base)
    assert p.returncode == 1
    assert "BUILD FAILED: Sangam packages could not be installed" in p.stdout
    assert "check your internet" in p.stdout


def test_live_sh_packaging_failure_plain_data_restored(tmp_path):
    stub = _STUB_HEAD + """case "$*" in
  *"pip --version"*) echo pip; exit 0 ;;
  *"pip install"*) exit 0 ;;
  *PyInstaller.__version__*) echo "PyInstaller 6"; exit 0 ;;
  *"-m PyInstaller"*) echo "COLLECT died" >&2; exit 1 ;;
esac
exit 0
"""
    base = _skeleton(tmp_path, stub=stub)
    data = base / "dist/Sangam/SangamData"
    data.mkdir(parents=True)
    (data / "keep.txt").write_text("mine", encoding="utf-8")
    (base / "dist/Sangam/.env").write_text("MASTER_KEY=x", encoding="utf-8")
    p = _run(base)
    assert p.returncode == 1
    assert "BUILD FAILED: packaging did not finish" in p.stdout
    # set-aside data put back even though packaging died
    assert (data / "keep.txt").read_text(encoding="utf-8") == "mine"
    assert (base / "dist/Sangam/.env").read_text(encoding="utf-8") == "MASTER_KEY=x"
    assert not (base / "dist/.sangam-preserved").exists()
