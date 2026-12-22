"""P24-AUTO-AGENT: automation + agent reliability hunt.

Failing-first findings pinned here:
- DST fall-back: ``parse_schedule`` with a timezone mapped the next
  wall-clock time with fold=0, so during the repeated hour it returned
  a next_run in the PAST — the scheduler would fire, advance to another
  past time, and burst duplicate runs for up to an hour.
- Bundle/history secret scrubbing missed numeric secret values
  (``pin: 123456``, ``api_key: 12345678``), ``ssh_key``/``pgp_key``
  names, a secret used as a dict key, and a secret in the workflow
  name — while the bundle readme claimed no secrets were included.
- The run export (a file meant to be handed to someone else) carried
  the raw definition, raw run input/output and raw event details,
  secrets included, unlike the scrubbed bundle.
- Windows file-step traps: a UTF-16LE file (Windows Notepad /
  PowerShell default) read back as mojibake presented as success;
  backslash paths meant a subfolder on Windows but a literal
  backslash-named file elsewhere; reserved device names / trailing
  dots / ADS colons were accepted on one OS and mangled or refused
  by Windows.
Email still has NO send tool (pinned below).
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from datetime import datetime
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

_SK = "sk-" + "A" * 30


def _run(coro):
    return asyncio.run(coro)


# ---------------------------------------------------------------------------
# DST fall-back: next_run must never be in the past
# ---------------------------------------------------------------------------

def test_dst_fall_back_next_run_never_in_past():
    from backend.automations import parse_schedule

    # 2026-11-01 America/New_York: 02:00 EDT -> 01:00 EST, so
    # 01:00-01:59 happens twice (05:00-05:59Z then 06:00-06:59Z).
    # Ambiguous wall times fire once, at their first occurrence.
    cases = [
        # During the second 01:30 (EST): a minutely cron's next
        # first-occurrence wall minute is 02:00 EST = 07:00Z, not
        # 01:31 EDT = 05:31Z (in the past -> duplicate burst).
        ("* * * * *", "2026-11-01T06:30:00+00:00",
         "2026-11-01T07:00:00+00:00"),
        ("*/15 * * * *", "2026-11-01T06:10:00+00:00",
         "2026-11-01T07:00:00+00:00"),
        # Just before the repeat: 01:59 EDT -> 02:00 EST.
        ("* * * * *", "2026-11-01T05:59:00+00:00",
         "2026-11-01T07:00:00+00:00"),
        # Daily 01:30 already fired at its first occurrence today;
        # computing during the repeat must give tomorrow, not today
        # again and not a past time.
        ("daily@01:30", "2026-11-01T06:15:00+00:00",
         "2026-11-02T06:30:00+00:00"),
        ("30 1 * * *", "2026-11-01T06:15:00+00:00",
         "2026-11-02T06:30:00+00:00"),
        # Before the first 01:30 it still fires today (EDT).
        ("daily@01:30", "2026-11-01T04:00:00+00:00",
         "2026-11-01T05:30:00+00:00"),
    ]
    for trigger, now, expected in cases:
        got = parse_schedule(trigger, datetime.fromisoformat(now),
                             tz_name="America/New_York")
        assert got == datetime.fromisoformat(expected), (trigger, now, got)
        assert got > datetime.fromisoformat(now)


def test_dst_spring_gap_still_fires_that_day():
    from backend.automations import parse_schedule

    # 2026-03-08: 02:00 EST -> 03:00 EDT; 02:30 does not exist.
    # Established behaviour: it still fires that day (03:30 EDT).
    got = parse_schedule("daily@02:30",
                         datetime.fromisoformat("2026-03-08T06:00:00+00:00"),
                         tz_name="America/New_York")
    assert got == datetime.fromisoformat("2026-03-08T07:30:00+00:00")


def test_missed_slots_across_fall_back_counts_no_burst():
    from backend.automations import missed_schedule_slots

    # Due at the first 01:00 EDT, Sangam wakes during the repeat:
    # later first-occurrence slots up to 06:30Z are 01:15/01:30/01:45
    # EDT only — the repeated hour is not a second set of slots.
    missed = missed_schedule_slots(
        "*/15 * * * *",
        datetime.fromisoformat("2026-11-01T05:00:00+00:00"),
        datetime.fromisoformat("2026-11-01T06:30:00+00:00"),
        tz_name="America/New_York")
    assert missed == 3


# ---------------------------------------------------------------------------
# Secrets: numeric values, key-material names, dict keys, bundle name
# ---------------------------------------------------------------------------

def test_bundle_and_history_scrub_numeric_and_key_material_secrets():
    from backend.workflows import _redact_for_history, workflow_bundle

    definition = {"nodes": [{
        "id": "call", "type": "http_request",
        "config": {
            "pin": 123456,
            "otp": 987654,
            "api_key": 12345678,
            "ssh_key": "LEAK-SSH",
            "pgp_key": "LEAK-PGP",
            "headers": {_SK: "x"},
            "token_count": 5,
            "max_tokens": 2000,
            "monkey": "keep-me",
            "pinned_output": "keep-me-too",
        },
    }], "edges": []}
    bundle = workflow_bundle(f"deploy {_SK}", definition)
    dumped = json.dumps(bundle)
    for secret in ("123456", "987654", "12345678", "LEAK-SSH",
                   "LEAK-PGP", _SK):
        assert secret not in dumped, secret
    assert bundle["scrubbed"], "scrubbed paths must be named"
    config = bundle["definition"]["nodes"][0]["config"]
    # Counts/limits and ordinary lookalikes stay readable.
    assert config["token_count"] == 5
    assert config["max_tokens"] == 2000
    assert config["monkey"] == "keep-me"
    assert config["pinned_output"] == "keep-me-too"

    history = _redact_for_history({
        "ssh_key": "LEAK-SSH", _SK: 1, "pin": 123456,
        "token_count": 5, "author": "Ada",
    })
    dumped = json.dumps(history)
    assert "LEAK-SSH" not in dumped
    assert _SK not in dumped
    assert "123456" not in dumped
    assert history["token_count"] == 5


def test_run_export_scrubs_secrets():
    from backend.workflows import scrub_for_export

    document = {
        "workflow": {"name": f"deploy {_SK}"},
        "definition": {"nodes": [{
            "id": "call", "type": "http_request",
            "config": {"api_key": "LEAK-KEY", "pin": 123456,
                       "url": "https://example.com/hook"},
        }]},
        "run": {
            "input": {"password": "LEAK-PASS", "name": "Ada"},
            "output": {"call": f"used {_SK}"},
            "error": "failed with token=LEAK-TOKEN",
        },
        "events": [{"event": "run.failed",
                    "detail": f"boom {_SK}"}],
    }
    dumped = json.dumps(scrub_for_export(document))
    for secret in (_SK, "LEAK-KEY", "LEAK-PASS", "LEAK-TOKEN", "123456"):
        assert secret not in dumped, secret
    # Ordinary evidence survives the scrub.
    assert "Ada" in dumped
    assert "https://example.com/hook" in dumped


# ---------------------------------------------------------------------------
# Windows file-step traps
# ---------------------------------------------------------------------------

def test_file_read_decodes_utf16_and_bom(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.workflows import execute_definition

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    # Windows Notepad / PowerShell Out-File default: UTF-16LE + BOM.
    (tmp_path / "notes.txt").write_bytes(
        "héllo\nworld\n".encode("utf-16"))
    (tmp_path / "bom.txt").write_bytes(
        b"\xef\xbb\xbf" + b"plain\n")
    definition = {"nodes": [
        {"id": "a", "type": "file_read", "config": {"path": "notes.txt"}},
        {"id": "b", "type": "file_read", "config": {"path": "bom.txt"}},
    ], "edges": []}
    out, _results, err = _run(execute_definition(definition, {}))
    assert err is None
    assert out["a"]["content"] == "héllo\nworld\n"
    assert out["b"]["content"] == "plain\n"


def test_file_steps_backslash_path_is_portable(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.workflows import execute_definition

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    definition = {"nodes": [
        {"id": "save", "type": "file_write",
         "config": {"path": "notes\\today.txt", "content": "hi\n"}},
    ], "edges": []}
    out, _results, err = _run(execute_definition(definition, {}))
    assert err is None
    # A subfolder on every OS — never a literal backslash-named file.
    assert (tmp_path / "notes" / "today.txt").read_bytes() == b"hi\n"
    assert not (tmp_path / "notes\\today.txt").exists()
    assert out["save"]["bytes"] == 3


@pytest.mark.parametrize("bad", [
    "con.txt", "notes/NUL", "aux.md", "com1.txt", "lpt9",
    "report.txt.", "report.txt ", "data.txt:stream",
])
def test_file_write_refuses_windows_mangled_names(tmp_path, monkeypatch,
                                                  bad):
    from backend.config import settings
    from backend.workflows import execute_definition

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    definition = {"nodes": [
        {"id": "save", "type": "file_write",
         "config": {"path": bad, "content": "hi"}},
    ], "edges": []}
    _out, results, err = _run(execute_definition(definition, {}))
    assert err is not None
    assert results["save"]["status"] == "failed"
    assert "Windows" in results["save"]["error"]


def test_automation_file_check_decodes_utf16(tmp_path, monkeypatch):
    from backend.automations import _check_value
    from backend.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    (tmp_path / "watched.txt").write_bytes("price 42\n".encode("utf-16"))
    value = _run(_check_value(
        object(), None, {"kind": "file", "path": "watched.txt"}))
    assert value == "price 42\n"


# ---------------------------------------------------------------------------
# Standing rule: email never auto-sends
# ---------------------------------------------------------------------------

def test_agent_has_no_email_send_tool():
    from backend.agent_runtime.tool_audit import audit_tool_surface

    names = {row["name"] for row in audit_tool_surface()["tools"]}
    assert not any("send" in name and "mail" in name for name in names)
    assert "email_create_draft" in names
