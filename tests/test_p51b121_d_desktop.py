"""P51B121-D: desktop start/installer/build plain states, deeper.

Probed at base 4faeaf439 (probe 0/15 checks):

- Desktop shell echoed a pasted ``--api-key=<value>`` / ``--port
  <value>`` verbatim; ``--no-lan --lan`` silently meant loopback
  (start.py: last flag wins); a second launch silently ignored
  --lan/--no-lan/--port (asking for this-computer-only left the
  running Sangam on the Wi-Fi); a foreign app on 8001 silently
  changed Sangam's address so it looked signed-out; a damaged
  pywebview (non-ImportError) fell to the raw dialog and the
  frozen build told the owner to pip-install into Sangam.exe;
  a new MASTER_KEY over old SangamData never warned (start.py
  has since B116); --check probed loopback even for --lan.
- build/install/uninstall .ps1 echoed unexpected arguments
  verbatim, the installer echoed a refused -Version, and its
  WebView2 probe ignored a fixed-version runtime folder (false
  warning, or false reassurance beside a broken fixed folder).
- build/install/uninstall .bat: a folder/empty .ps1 passed the
  existence check - empty exits 0 and the window claimed Done
  for a build/install/uninstall that never happened.
- start.bat/start.sh picked an unsupported Python over a
  supported one behind it and refused to start.
"""
import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from desktop import shell  # noqa: E402


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8", errors="replace")


def test_shell_option_refusal_never_echoes_value(capsys):
    for argv in (["--api-key=SECRET123"], ["--port", "SECRET123"],
                 ["--sangam-backend", "--host", "SECRET123"]):
        with pytest.raises(SystemExit) as exc:
            shell.main(argv)
        assert exc.value.code == 2
        assert "SECRET123" not in capsys.readouterr().err
    with pytest.raises(SystemExit):
        shell.main(["--tlss"])
    assert "--tlss" in capsys.readouterr().err  # simple typo named


def test_lan_last_flag_wins_like_start_py(tmp_path):
    assert shell.lan_requested(tmp_path, ["--no-lan", "--lan"], {}) is True
    assert shell.lan_requested(tmp_path, ["--lan", "--no-lan"], {}) is False
    assert shell.lan_requested(tmp_path, ["--lan"], {}) is True
    assert shell.lan_requested(
        tmp_path, ["--no-lan"], {"SANGAM_LAN": "1"}) is False


def test_second_launch_options_plain_truth():
    rec_lan = {"pid": 1, "port": 8001, "lan": True}
    rec_local = {"pid": 1, "port": 8001, "lan": False}
    # No options / matching options: second window as before.
    assert shell._second_launch_conflict([], 8001, rec_lan) is None
    assert shell._second_launch_conflict(
        ["--lan", "--port", "8001"], 8001, rec_lan) is None
    assert shell._second_launch_conflict(
        ["--port=8001"], 8001, rec_local) is None
    # Differing options: plain refusal, nothing applied.
    for argv, rec in ((["--no-lan"], rec_lan), (["--lan"], rec_local),
                      (["--port", "9000"], rec_lan),
                      (["--lan"], {"pid": 1, "port": 8001})):
        msg = shell._second_launch_conflict(argv, 8001, rec)
        assert msg and "not applied" in msg and "nothing was changed" in msg
    # Lock records the running LAN state; garbage does not count.
    src = _read("desktop/shell.py")
    assert "lock.claim(port, lan=lan)" in src
    assert 'isinstance(raw.get("lan"), bool)' in src


def test_lock_claim_records_lan(tmp_path):
    lock = shell.InstanceLock(tmp_path)
    assert lock.claim(18001, lan=True) is True
    try:
        assert lock.record()["lan"] is True
    finally:
        lock.release()


def test_port_busy_plain_words_and_check_host():
    msg = shell._port_busy_message(8001, 54321)
    assert "already used by another application" in msg
    assert "did not close" in msg and "sign in again" in msg
    src = _read("desktop/shell.py")
    assert "pick_port(args.port, host=host)" in src
    assert "_port_busy_message(preferred_port, port)" in src


def test_missing_webview_words_frozen_vs_source(monkeypatch):
    monkeypatch.setattr(shell, "is_frozen", lambda: True)
    msg = shell._missing_webview_message(OSError("dll gone"))
    assert "pip install" not in msg and "Sangam.exe" not in msg
    assert "SangamData" in msg and "NOT opened in a browser" in msg
    monkeypatch.setattr(shell, "is_frozen", lambda: False)
    msg = shell._missing_webview_message(ImportError("no"))
    assert "requirements-desktop.txt" in msg
    assert f'"{sys.executable}"' in msg  # quoted: spaces in path work
    src = _read("desktop/shell.py")
    # Damaged install (any exception), checked before the log so
    # "data untouched" is literal.
    assert "except Exception as exc:  # damaged install" in src
    assert src.index("_missing_webview_message(exc)") < src.index(
        '_startup_log(state_dir, "shell start")')
    assert src.index("_webview2_runtime_present() is False") < src.index(
        '_startup_log(state_dir, "shell start")')


def test_new_master_key_over_old_data_warns(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("MASTER_KEY", raising=False)
    db = tmp_path / "SangamData" / "history" / "sangam.db"
    db.parent.mkdir(parents=True)
    db.write_bytes(b"old-data")
    shell.ensure_master_key(tmp_path, frozen=True)
    err = capsys.readouterr().err
    assert "existing data" in err and "cannot be" in err
    assert "old .env" in err
    # Second launch: real key exists, no repeat warning.
    shell.ensure_master_key(tmp_path, frozen=True)
    assert capsys.readouterr().err == ""


def test_new_master_key_fresh_data_no_warning(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("MASTER_KEY", raising=False)
    shell.ensure_master_key(tmp_path, frozen=True)
    assert capsys.readouterr().err == ""


def test_ps1_refusals_never_echo_typed_values():
    for rel in ("desktop/build-desktop.ps1",
                "desktop/install/install-sangam.ps1",
                "desktop/install/uninstall-sangam.ps1"):
        src = _read(rel)
        assert "$($UnexpectedArguments -join" not in src, rel
        assert "not repeated here" in src, rel
        assert "ShownArguments" in src, rel
    ins = _read("desktop/install/install-sangam.ps1")
    assert "The version '$Version'" not in ins
    # Fixed-version WebView2 folder honoured like the shell.
    assert "WEBVIEW2_BROWSER_EXECUTABLE_FOLDER" in ins
    assert ins.index("WEBVIEW2_BROWSER_EXECUTABLE_FOLDER") < ins.index(
        "$Guid = ")


def test_bat_empty_or_folder_script_refused_plainly():
    cases = (
        ("desktop/build-desktop.bat", "build-desktop.ps1",
         "Nothing was built or changed"),
        ("desktop/install/install-sangam.bat", "install-sangam.ps1",
         "Nothing was installed"),
        ("desktop/install/uninstall-sangam.bat", "uninstall-sangam.ps1",
         "Nothing was removed"),
    )
    for rel, script, nothing in cases:
        src = _read(rel)
        assert f'if exist "%~dp0{script}\\" goto :bad_script' in src, rel
        assert f'if not exist "%~dp0{script}" goto :bad_script' in src, rel
        assert "%%~zF==0 goto :bad_script" in src, rel
        assert "missing or" in src and nothing in src, rel
        # The shape check runs before PowerShell is invoked.
        assert src.index(":bad_script") < src.index('"%PS_EXE%" -NoProfile'), rel


def test_build_sh_typo_named_value_never_echoed(tmp_path):
    for args, shown in ((["--quite"], "--quite"),
                        (["--api-key=SECRET123"], None)):
        p = subprocess.run(
            ["bash", "desktop/build-desktop.sh", *args], cwd=ROOT, check=False,
            capture_output=True, text=True, timeout=30)
        assert p.returncode == 1
        assert "SECRET123" not in p.stdout + p.stderr
        if shown:
            assert f"does not understand: {shown}" in p.stdout
        else:
            assert "not repeated here" in p.stdout


def test_start_scripts_probe_supported_python():
    bat = _read("start.bat")
    assert bat.count("(3,11) <= sys.version_info[:2] < (3,15)") == 2
    assert "no supported Python was found" in bat
    sh = _read("start.sh")
    assert "for candidate in python3.12 python3.11 python3 python" in sh
    assert "sys.version_info[:2] < (3,15)" in sh
    assert "Nothing was changed" in sh


def test_start_sh_skips_unsupported_python(tmp_path):
    # A broken/unsupported python3.12 + python3, supported python
    # behind them: start.sh must reach the supported one (here a
    # shim that proves it was chosen, without starting Sangam).
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for name in ("python3.12", "python3"):
        f = bindir / name
        f.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        f.chmod(0o755)
    chosen = bindir / "python"
    chosen.write_text(
        "#!/bin/sh\n"
        "if [ \"$1\" = \"-c\" ]; then exit 0; fi\n"
        "echo CHOSEN-PYTHON \"$@\"\n", encoding="utf-8")
    chosen.chmod(0o755)
    # python3.11 must not resolve to the real one.
    env = dict(os.environ, PATH=f"{bindir}:/usr/bin:/bin")
    p = subprocess.run(["bash", "start.sh", "--help"], cwd=ROOT, check=False,
                       capture_output=True, text=True, env=env,
                       timeout=30)
    # /usr/bin may provide python3.11 on some machines; only the
    # skip-unsupported behaviour is pinned when it does not.
    if not (Path("/usr/bin/python3.11").exists()
            or Path("/bin/python3.11").exists()):
        assert "CHOSEN-PYTHON start.py --help" in p.stdout


def test_check_reports_busy_port_plainly(capsys):
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen(1)
    busy = sock.getsockname()[1]
    try:
        assert shell.main(["--check", "--port", str(busy)]) == 0
    finally:
        sock.close()
    out = capsys.readouterr().out
    assert f"Port {busy} is already used by another application" in out
    assert "only a check; nothing was opened" in out
    assert "Browser will NOT open" in out


def test_scripts_ascii_crlf():
    for rel in ("start.bat", "desktop/build-desktop.bat",
                "desktop/build-desktop.ps1",
                "desktop/install/install-sangam.bat",
                "desktop/install/install-sangam.ps1",
                "desktop/install/uninstall-sangam.bat",
                "desktop/install/uninstall-sangam.ps1"):
        raw = (ROOT / rel).read_bytes()
        raw.decode("ascii")  # PS5.1/cmd read these as ANSI
        assert b"\r\n" in raw and raw.replace(b"\r\n", b"").find(b"\n") == -1, rel
