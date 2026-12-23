"""P51B105-A: REQ-D…REQ-L later-files recheck + CLI error shape.

Defect (REQ-F2, one uniform command contract): the server CLI
commands that already printed JSON (health, workflows list/run,
knowledge retrieve, media jobs/create, runs list) rejected
``--json`` with argparse exit 2, while chat/models/notify/doctor/
gate accepted it. Worse, when Sangam was not running those
commands leaked a raw ``URLError`` traceback (the /api/v1 and
/health client paths never wrapped it, unlike the gateway path),
and a bad ``workflows run --input`` leaked ``JSONDecodeError``.
An agent or weak model following the uniform contract got a
traceback instead of one plain error naming the next step.
"""
import json
import sys
import urllib.error
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


def _refused(req, timeout=30):
    raise urllib.error.URLError(ConnectionRefusedError(111, "refused"))


def test_client_unreachable_is_plain_sangam_error(monkeypatch):
    import sangam_client as sc

    monkeypatch.setattr(sc.urllib.request, "urlopen", _refused)
    client = sc.SangamClient(base_url="http://127.0.0.1:9")
    for call in (client.health, client.list_workflows,
                 client.list_runs, client.list_media_jobs):
        with pytest.raises(sc.SangamError) as exc:
            call()
        assert exc.value.status == 0
        assert "Cannot reach Sangam at http://127.0.0.1:9" in str(exc.value)
        assert "Is it running?" in str(exc.value)


def test_cli_json_flag_and_plain_error(monkeypatch, capsys):
    import cli as cli_mod
    import sangam_client as sc

    monkeypatch.setattr(sc.urllib.request, "urlopen", _refused)
    for argv in (["health", "--json"], ["workflows", "list", "--json"],
                 ["runs", "list", "--json"], ["media", "jobs", "--json"],
                 ["knowledge", "retrieve", "x", "--json"]):
        assert cli_mod.main(argv) == 1, argv
        err = capsys.readouterr().err
        assert "Cannot reach Sangam" in err and "Traceback" not in err


def test_cli_workflows_run_bad_input_plain_error(capsys):
    import cli as cli_mod

    assert cli_mod.main(["workflows", "run", "abc",
                         "--input", "notjson", "--json"]) == 2
    err = capsys.readouterr().err
    assert "--input must be JSON" in err and "Traceback" not in err
    assert cli_mod.main(["workflows", "run", "abc",
                         "--input", "[1]"]) == 2
    assert "JSON object" in capsys.readouterr().err


def test_cli_health_json_success(monkeypatch, capsys):
    import cli as cli_mod
    import sangam_client as sc

    class Resp:
        def read(self):
            return json.dumps({"status": "ok"}).encode()

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(sc.urllib.request, "urlopen",
                        lambda req, timeout=30: Resp())
    assert cli_mod.main(["health", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {"status": "ok"}


def test_req_later_files_b105_recheck_recorded():
    # Suite Y1 re-pin: per-batch doc literals expired at the
    # development-one freeze (deleted batch records are history,
    # never re-added). Durable current-truth invariants only.
    import re
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    def read(rel):
        return (root / rel).read_text(encoding="utf-8")
    state = read("docs/planning/CURRENT_STATE.md")
    assert "development-one" in state
    assert "729 Implemented / 4 Partially / 0 Not implemented of 733" in state
    assert "454,508 / 455,000" in state
    assert "No push" in state and "no ZIP" in state
    index = read("docs/README.md")
    assert "729 Implemented / 4 Partially" in index
    assert "planning/CURRENT_STATE.md" in index
    assert "Where things live" in index
    links = read("docs/planning/ALL_GIVEN_LINKS.md")
    nums = [int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|", links, re.M)]
    assert nums == list(range(1, 123))
    for rel in ("README.md", "ARCHITECTURE.md",
                "docs/planning/HANDOVER.md"):
        assert "Sangam" in read(rel), rel
