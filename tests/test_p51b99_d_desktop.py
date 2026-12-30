"""P51B99-D: frozen backend child plain-failure validation.

Probed on the frozen Linux build before fixing: ``--sangam-backend
--port 99999`` silently wrapped to port 34463 and served forever
(the shell waits on the port it asked for, so first open would
hang with no plain failure), ``--port 0`` bound an ephemeral port,
``--host <hostname>`` went through DNS, and without the shell's
env the child banner told the owner to open a browser at the
wrong port. The shell's own ``--port`` already refused bad ports;
the child now shares the rule.
"""
import argparse

import pytest

from desktop import shell


@pytest.mark.parametrize("bad", ["0", "99999", "65536", "-1", "abc", ""])
def test_backend_port_refused_plainly(bad):
    with pytest.raises(argparse.ArgumentTypeError):
        shell._valid_port_arg(bad)


@pytest.mark.parametrize("good", ["1", "8001", "65535"])
def test_backend_port_accepted(good):
    assert shell._valid_port_arg(good) == int(good)


@pytest.mark.parametrize("bad", ["localhost", "not-a-host.invalid",
                                 "", "127.0.0.1:8001", "999.1.1.1"])
def test_backend_host_must_be_ip_literal(bad):
    with pytest.raises(argparse.ArgumentTypeError):
        shell._valid_host_arg(bad)


@pytest.mark.parametrize("good", ["127.0.0.1", "0.0.0.0", "::1"])
def test_backend_host_ip_literals_accepted(good):
    assert shell._valid_host_arg(good) == good


@pytest.mark.parametrize("argv", [
    ["--sangam-backend", "--port", "99999"],
    ["--sangam-backend", "--port", "0"],
    ["--sangam-backend", "--host", "example.com"],
    ["--port", "99999"],
    ["--port", "abc"],
])
def test_main_refuses_bad_backend_args_without_hanging(argv, capsys):
    with pytest.raises(SystemExit) as exc:
        shell.main(argv)
    assert exc.value.code == 2
    err = capsys.readouterr().err
    assert "Traceback" not in err
    assert "port must" in err or "host must" in err


def test_backend_mode_env_fills_gaps_only():
    env = {}
    shell._apply_backend_mode_env("127.0.0.1", 18099, env)
    assert env == {"SANGAM_DESKTOP": "1",
                   "SANGAM_BOUND_HOST": "127.0.0.1",
                   "SANGAM_BOUND_PORT": "18099",
                   "SANGAM_TLS": "0"}
    # P51B127-D: the argv bind is the truth and is forced - an
    # inherited SANGAM_TLS=1 must not make this plain-HTTP
    # listener advertise https. (Shell-spawned values already
    # agree with argv, so that path is unchanged.)
    env2 = {"SANGAM_BOUND_PORT": "8001", "SANGAM_DESKTOP": "0",
            "SANGAM_TLS": "1"}
    shell._apply_backend_mode_env("0.0.0.0", 18099, env2)
    assert env2["SANGAM_BOUND_PORT"] == "18099"
    assert env2["SANGAM_BOUND_HOST"] == "0.0.0.0"
    assert env2["SANGAM_TLS"] == "0"
    assert env2["SANGAM_DESKTOP"] == "1"
