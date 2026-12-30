"""P51B127-D desktop start/second-launch/port-busy/TLS/frozen wording.

Probed defects: --check reused the real-launch port-busy message
("Sangam opened ... nothing was opened", and a running Sangam
called "another application" with advice to close it); an
inherited SANGAM_TLS=1 survived into the plain-HTTP backend
child (https advertised, http served); --check --lan never said
phone traffic is unencrypted; second-launch refusal did not say
the open Sangam was not closed; frozen entry told the owner to
unzip again without keeping SangamData/.env.
"""

import json
import os
import socket
from pathlib import Path

from desktop import shell

ROOT = Path(__file__).resolve().parent.parent


def test_backend_child_env_forces_plain_http_truth():
    env = {"SANGAM_TLS": "1", "SANGAM_DESKTOP": "0",
           "SANGAM_BOUND_HOST": "0.0.0.0", "SANGAM_BOUND_PORT": "8001"}
    shell._apply_backend_mode_env("127.0.0.1", 18099, env)
    assert env == {"SANGAM_TLS": "0", "SANGAM_DESKTOP": "1",
                   "SANGAM_BOUND_HOST": "127.0.0.1",
                   "SANGAM_BOUND_PORT": "18099"}
    # Shell-spawned env already forces TLS off even on LAN.
    spawned = shell.backend_env(
        ROOT, host="0.0.0.0", port=8001, base_env={"SANGAM_TLS": "1"})
    assert spawned["SANGAM_TLS"] == "0"


def test_port_busy_message_present_tense():
    msg = shell._port_busy_message(8001, 54321)
    assert "is opening on a different port (54321)" in msg
    assert "Sangam opened" not in msg
    assert "did not close" in msg and "sign in again" in msg


def test_check_port_message_foreign_vs_running_vs_free():
    foreign = shell._check_port_message(8001, 54321, None)
    assert "already used by another application" in foreign
    assert "would use a different port (54321)" in foreign
    assert "only a check; nothing was opened" in foreign
    assert "Sangam opened" not in foreign
    running = shell._check_port_message(8001, 54321, 8001)
    assert "already running (or starting) on port 8001" in running
    assert "another application" not in running
    assert "not closed or changed" in running
    assert "no second background service" in running
    assert shell._check_port_message(8001, 8001, None) is None


def test_check_while_sangam_running_names_it(tmp_path, monkeypatch, capsys):
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen(1)
    busy = sock.getsockname()[1]
    (tmp_path / "desktop-instance.json").write_text(json.dumps(
        {"pid": os.getppid(), "port": busy, "lan": False}), encoding="utf-8")
    monkeypatch.setattr(shell, "data_home", lambda _root: tmp_path)
    try:
        assert shell.main(["--check", "--port", str(busy)]) == 0
    finally:
        sock.close()
    out = capsys.readouterr().out
    assert f"already running (or starting) on port {busy}" in out
    assert "another application" not in out
    assert "not closed or changed" in out
    # Lock record untouched: check must not kill/change the runner.
    rec = json.loads((tmp_path / "desktop-instance.json").read_text(encoding="utf-8"))
    assert rec["port"] == busy


def test_check_lan_states_plain_http(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(shell, "data_home", lambda _root: tmp_path)
    assert shell.main(["--check", "--lan"]) == 0
    out = capsys.readouterr().out
    assert "plain HTTP" in out and "not encrypted" in out
    assert "--no-lan" in out
    capsys.readouterr()
    assert shell.main(["--check", "--no-lan"]) == 0
    assert "not encrypted" not in capsys.readouterr().out


def test_second_launch_refusal_says_open_sangam_not_closed():
    for argv, rec in ((["--port", "9000"], {"pid": 1, "port": 8001}),
                      (["--no-lan"], {"pid": 1, "port": 8001, "lan": True})):
        msg = shell._second_launch_conflict(argv, 8001, rec)
        assert msg and "was not closed" in msg
        assert "nothing was changed" in msg
    src = (ROOT / "desktop" / "shell.py").read_text(encoding="utf-8")
    assert "second launch refused" in src


def test_frozen_entry_keeps_data_wording():
    src = (ROOT / "desktop" / "sangam_desktop.py").read_text(
        encoding="utf-8")
    assert "Keep your SangamData folder and .env file" in src
    assert "must " in src and "not replace them" in src
