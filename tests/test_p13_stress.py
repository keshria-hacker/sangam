"""P13-STRESS: stress/edge/recovery hunt (Phase 13).

Surfaces re-checked after Phases 10-12: spreadsheet/poster/slides
normalisation, email MIME parsing, calendar recurrence/import,
automation extract regex + template rendering + history snapshots,
workflow bundle credential scrubbing, SSRF guard, backup verify,
workspace file steps, and skill-package archive install.

Every abuse case must end in an honest error value/message or a
bounded, reported degradation — never a hang, a 500, silent
truncation/data loss, or a credential leak.
"""
from __future__ import annotations

import asyncio
import json
import os
import socket
import sqlite3
import sys
import time
import zipfile
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"
os.environ.setdefault("SANGAM_MOCK_PROVIDER", "1")
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


# --- spreadsheet -------------------------------------------------------

def test_sheet_duplicate_long_name_does_not_hang():
    from backend.spreadsheet import normalize_workbook

    name = "A" * 31  # Excel's max; suffixing used to truncate back to itself
    wb = normalize_workbook({"sangam_sheet": 1, "sheets": [
        {"name": name, "cells": {}}, {"name": name, "cells": {}},
        {"name": name, "cells": {}}]})
    names = [s["name"] for s in wb["sheets"]]
    assert len({n.lower() for n in names}) == 3
    assert all(len(n) <= 31 for n in names)


def test_sheet_col_widths_inf_and_flood_are_bounded():
    from backend.spreadsheet import normalize_workbook

    wb = normalize_workbook({"sangam_sheet": 1, "sheets": [
        {"name": "S", "cells": {}, "col_widths": {"A": float("inf"),
                                                  "B": 120}}]})
    assert wb["sheets"][0]["col_widths"] == {"B": 120}
    flood = {f"A{i}": 100 for i in range(50_000)}
    flood["A"] = 111
    started = time.monotonic()
    wb = normalize_workbook({"sangam_sheet": 1, "sheets": [
        {"name": "S", "cells": {}, "col_widths": flood}]})
    assert time.monotonic() - started < 2
    assert len(wb["sheets"][0]["col_widths"]) <= 200


# --- slides ------------------------------------------------------------

def test_deck_duplicate_slide_and_block_ids_are_made_unique():
    from backend.slide_deck import parse_deck

    deck = parse_deck(json.dumps({"sangam_slides": 1, "slides": [
        {"id": "s", "blocks": [
            {"id": "b", "kind": "text", "text": "one"},
            {"id": "b", "kind": "text", "text": "two"}]},
        {"id": "s", "blocks": [{"id": "b", "kind": "text", "text": "x"}]},
    ]}))
    slide_ids = [s["id"] for s in deck["slides"]]
    assert len(set(slide_ids)) == 2
    for slide in deck["slides"]:
        block_ids = [b["id"] for b in slide["blocks"]]
        assert len(set(block_ids)) == len(block_ids)
    # Content is preserved, only ids are disambiguated.
    assert deck["slides"][0]["blocks"][1]["text"] == "two"


# --- email MIME --------------------------------------------------------

def _nested_mail(depth: int) -> bytes:
    body = b"hello"
    for i in range(depth):
        boundary = f"B{i}".encode()
        body = (b"Content-Type: multipart/mixed; boundary=" + boundary
                + b"\r\n\r\n--" + boundary + b"\r\n" + body
                + b"\r\n--" + boundary + b"--\r\n")
    return b"From: a@b.c\r\nSubject: x\r\nMIME-Version: 1.0\r\n" + body


def test_email_nested_multipart_is_honest_error_not_recursion():
    from backend.email_inbox import parse_raw_message

    assert parse_raw_message(_nested_mail(3))["body_text"] == "hello"
    started = time.monotonic()
    with pytest.raises(ValueError, match="(?i)multipart|parts|nested"):
        parse_raw_message(_nested_mail(1000))
    assert time.monotonic() - started < 2


def test_email_part_flood_is_honest_error_not_minutes():
    from backend.email_inbox import parse_raw_message

    parts = b"".join(
        b"--B\r\nContent-Type: application/octet-stream\r\n"
        b"Content-Disposition: attachment; filename=f%d\r\n\r\nx\r\n" % i
        for i in range(5000))
    raw = (b"From: a@b.c\r\nSubject: x\r\nMIME-Version: 1.0\r\n"
           b"Content-Type: multipart/mixed; boundary=B\r\n\r\n"
           + parts + b"--B--\r\n")
    started = time.monotonic()
    with pytest.raises(ValueError, match="(?i)parts|multipart"):
        parse_raw_message(raw)
    assert time.monotonic() - started < 2


def test_email_huge_address_header_is_bounded():
    from backend.email_inbox import parse_raw_message

    raw = (b"From: Sender <a@b.c>\r\nTo: "
           + b",".join(b"u%d@x.y" % i for i in range(20_000))
           + b"\r\nSubject: hello\r\n\r\nbody text")
    started = time.monotonic()
    parsed = parse_raw_message(raw)
    assert time.monotonic() - started < 3
    assert parsed["subject"] == "hello"
    assert parsed["sender"] == "a@b.c"
    assert 0 < len(parsed["recipients"]) <= 50
    assert parsed["body_text"] == "body text"


# --- calendar ----------------------------------------------------------

def test_calendar_overflow_and_inf_are_honest_errors():
    from backend.calendar_events import (
        CalendarError,
        normalise_event_payload,
        parse_ics,
        validate_recurrence,
    )

    with pytest.raises(CalendarError):
        normalise_event_payload(
            {"title": "x", "starts_at": "9999-12-31T23:00:00Z"})
    with pytest.raises(CalendarError):
        normalise_event_payload(
            {"title": "x", "starts_at": "9999-12-31", "all_day": True})
    with pytest.raises(CalendarError):
        validate_recurrence({"freq": "daily", "interval": float("inf")})
    with pytest.raises(CalendarError):
        validate_recurrence({"freq": "daily", "count": float("inf")})
    # An ICS event whose end overflows is skipped honestly, not a 500.
    result = parse_ics(
        "BEGIN:VCALENDAR\nBEGIN:VEVENT\nSUMMARY:x\n"
        "DTSTART:99991231T230000Z\nDURATION:P10D\nEND:VEVENT\n"
        "BEGIN:VEVENT\nSUMMARY:ok\nDTSTART:20260101T100000Z\n"
        "END:VEVENT\nEND:VCALENDAR")
    assert [e["title"] for e in result["events"]] == ["ok"]
    assert result["skipped"] == 1


def test_calendar_exdate_and_reminder_floods_are_capped():
    from backend.calendar_events import (
        CalendarError,
        parse_ics,
        validate_recurrence,
        validate_reminders,
    )

    with pytest.raises(CalendarError):
        validate_recurrence({"freq": "daily", "exdates": [
            "2026-01-01T00:00:00Z"] * 5000})
    with pytest.raises(CalendarError):
        validate_reminders(list(range(100_000)))
    exdates = ",".join(f"202601{i % 28 + 1:02d}T100000Z"
                        for i in range(50_000))
    started = time.monotonic()
    result = parse_ics(
        "BEGIN:VCALENDAR\nBEGIN:VEVENT\nSUMMARY:x\n"
        "DTSTART:20260101T100000Z\nRRULE:FREQ=DAILY;COUNT=10\n"
        f"EXDATE:{exdates}\nEND:VEVENT\nEND:VCALENDAR")
    assert time.monotonic() - started < 2
    # Either honestly skipped or stored exdates are bounded.
    for event in result["events"]:
        assert len(event["recurrence"].get("exdates", [])) <= 1000


# --- backup verify -----------------------------------------------------

def _backup_folder(tmp_path, manifest, *, quoted_table=False):
    folder = tmp_path / "sangam-backup-test"
    folder.mkdir(parents=True)
    conn = sqlite3.connect(folder / "sangam.db")
    conn.execute('CREATE TABLE "a""b" (x)' if quoted_table
                 else "CREATE TABLE t (x)")
    conn.commit()
    conn.close()
    (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return folder


def test_backup_verify_corrupt_table_counts_do_not_crash(tmp_path):
    from backend.backup_jobs import verify_backup_folder

    for counts in (123, "abc", ["t"], None):
        folder = _backup_folder(tmp_path / str(type(counts).__name__), {
            "sangam_backup": 1, "files": [],
            "database": {"path": "sangam.db", "table_counts": counts}})
        ok, detail = verify_backup_folder(folder)
        assert ok is False and detail


def test_backup_verify_quoted_table_name_verifies(tmp_path):
    from backend.backup_jobs import verify_backup_folder

    folder = _backup_folder(tmp_path, {
        "sangam_backup": 1, "files": [],
        "database": {"path": "sangam.db", "table_counts": {'a"b': 0}}},
        quoted_table=True)
    ok, detail = verify_backup_folder(folder)
    assert ok is True, detail


def test_backup_verify_copy_failure_is_reported_not_raised(
        tmp_path, monkeypatch):
    from backend import backup_jobs

    folder = _backup_folder(tmp_path, {
        "sangam_backup": 1, "files": [],
        "database": {"path": "sangam.db", "table_counts": {"t": 0}}})

    def disk_full(*_args, **_kwargs):
        raise OSError("No space left on device")

    monkeypatch.setattr(backup_jobs.shutil, "copy2", disk_full)
    ok, detail = backup_jobs.verify_backup_folder(folder)
    assert ok is False and "space" in detail.lower()


# --- SSRF guard --------------------------------------------------------

def test_ssrf_guard_cgnat_port_and_control_chars(monkeypatch):
    from backend.ingest_url import IngestUrlError, validate_url

    # CGNAT shared address space is not public.
    with pytest.raises(IngestUrlError):
        validate_url("http://100.64.0.1/admin")
    with pytest.raises(IngestUrlError):
        validate_url("http://8.8.8.8:99999/")
    with pytest.raises(IngestUrlError):
        validate_url("http://8.8.8.8:0/")
    with pytest.raises(IngestUrlError):
        validate_url("https://8.8.8.8/\x01\x02")
    with pytest.raises(IngestUrlError):
        validate_url("https://8.8.8.8/" + "a" * 100_000)
    assert validate_url("https://8.8.8.8/page") == "8.8.8.8"

    def no_dns(*_args, **_kwargs):
        raise socket.gaierror("offline")

    monkeypatch.setattr(socket, "getaddrinfo", no_dns)
    with pytest.raises(IngestUrlError, match="resolved"):
        validate_url("https://nonexistent.example/page")


# --- credential scrubbing ----------------------------------------------

def test_bundle_scrub_covers_prefixed_cookie_userinfo_and_bare_keys():
    from backend.workflows import workflow_bundle

    secrets = ["LEAK" + suffix for suffix in (
        "1clientsecret", "2cookie", "3userinfo", "4skkeyvalue1234567890",
        "5ghpvalue1234567890abcd", "6AWSVALUE1234", "7privatekeybody")]
    definition = {"nodes": [{"id": "a", "type": "http_request", "config": {
        "url": ("https://user:" + secrets[2]
                + "@api.example.com/v1?client_secret=" + secrets[0]),
        "headers": ["Cookie: session=" + secrets[1] + "; theme=dark"],
        "body": ("key sk-" + secrets[3] + " and ghp_" + secrets[4]
                 + " and AKIA" + secrets[5]),
        "note": ("-----BEGIN " "PRIVATE KEY-----\n" + secrets[6]
                 + "\n-----END PRIVATE KEY-----"),
        "templated": "api_key={{input.key}}",
    }}], "edges": []}
    out = json.dumps(workflow_bundle("t", definition))
    for secret in secrets:
        assert secret not in out
    assert "{{input.key}}" in out  # template refs are not secrets


# --- automation rendering / history / regex ----------------------------

def test_render_template_amplification_is_capped():
    from backend.workflows import WorkflowError, render_template

    assert render_template("hi {{input.name}}", {"name": "Ada"}, {}) == "hi Ada"
    with pytest.raises(WorkflowError, match="(?i)large|limit"):
        render_template("{{nodes.x}}" * 20_000, {}, {"x": "A" * 100_000})


def test_loop_total_output_is_capped():
    from backend.workflows import execute_definition

    definition = {"nodes": [{"id": "l", "type": "loop", "config": {
        "items": json.dumps(list(range(200_000))),
        "item_template": "x" * 100 + "{{item}}"}}], "edges": []}
    _outputs, results, error = asyncio.run(
        execute_definition(definition, {}))
    assert error and results["l"]["status"] == "failed"


def test_history_snapshot_truncation_actually_truncates():
    from backend.workflows import execute_definition

    definition = {"nodes": [{"id": "a", "type": "text",
                             "config": {"text": "hi"}}], "edges": []}
    _outputs, results, error = asyncio.run(execute_definition(
        definition, {"blob": "x" * 100_000}))
    assert error is None
    snapshot = results["a"]["input"]
    assert snapshot.get("truncated") is True
    assert len(json.dumps(snapshot)) < 9_000


def test_extract_regex_catastrophic_pattern_times_out_honestly(monkeypatch):
    import backend.resource_limits as limits
    from backend.workflows import execute_definition

    monkeypatch.setattr(limits, "USER_REGEX_TIMEOUT_SECONDS", 0.3)
    definition = {"nodes": [{"id": "e", "type": "extract", "config": {
        "pattern": "(?P<v>(a+)+$)", "source": "input.text"}}], "edges": []}
    started = time.monotonic()
    _outputs, results, error = asyncio.run(execute_definition(
        definition, {"text": "a" * 40 + "b"}))
    assert time.monotonic() - started < 5
    # Either the bounded engine proves no-match fast, or it times
    # out honestly — what must never happen is the pre-fix hang.
    assert (error and "pattern" in error.lower()
            and results["e"]["status"] == "failed") or \
        (error is None and _outputs["e"] == [])


def test_automation_check_regex_catastrophic_pattern_times_out(monkeypatch):
    import backend.resource_limits as limits
    from backend.automations import _extract

    monkeypatch.setattr(limits, "USER_REGEX_TIMEOUT_SECONDS", 0.3)
    assert _extract({"extract_regex": r"price: (\d+)"},
                    "price: 42") == "42"
    started = time.monotonic()
    with pytest.raises(RuntimeError, match="(?i)pattern"):
        _extract({"extract_regex": "(a+)+$"}, "a" * 40 + "b")
    assert time.monotonic() - started < 5  # timeout or fast no-match


def test_extract_pattern_and_match_flood_are_bounded():
    from backend.workflows import WorkflowError, validate_definition

    with pytest.raises(WorkflowError):
        validate_definition({"nodes": [{"id": "e", "type": "extract",
                                        "config": {"pattern": "a" * 5000}}],
                             "edges": []})


# --- workspace file steps ----------------------------------------------

def test_file_read_is_bounded_and_reports_truncation(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.workflows import execute_definition

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", str(tmp_path))
    (tmp_path / "big.txt").write_bytes(b"x" * 2_000_000)
    definition = {"nodes": [{"id": "r", "type": "file_read",
                             "config": {"path": "big.txt"}}], "edges": []}
    outputs, _results, error = asyncio.run(
        execute_definition(definition, {}))
    assert error is None
    assert len(outputs["r"]["content"]) == 262_144
    assert outputs["r"]["truncated"] is True


def test_file_write_is_atomic_on_failure(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.workflows import execute_definition

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", str(tmp_path))
    target = tmp_path / "note.txt"
    target.write_text("original", encoding="utf-8")
    definition = {"nodes": [{"id": "w", "type": "file_write", "config": {
        "path": "note.txt", "content": "replacement"}}], "edges": []}
    outputs, _results, error = asyncio.run(
        execute_definition(definition, {}))
    assert error is None and target.read_text(encoding="utf-8") == "replacement"

    def disk_full(*_args, **_kwargs):
        raise OSError("No space left on device")

    monkeypatch.setattr(os, "replace", disk_full)
    # Different bytes: P15-AUTO-AGENT makes a same-bytes rewrite a
    # recognised no-op, which would never reach os.replace.
    definition["nodes"][0]["config"]["content"] = "replacement-2"
    _outputs, results, error = asyncio.run(
        execute_definition(definition, {}))
    assert error and results["w"]["status"] == "failed"
    # The previous file survives a failed write; no tmp litter remains.
    assert target.read_text(encoding="utf-8") == "replacement"
    assert [p.name for p in tmp_path.iterdir()] == ["note.txt"]


# --- skill package archive ---------------------------------------------

def test_package_archive_member_flood_and_backslash_refused(tmp_path):
    from backend.skills.package import install_package_archive

    flood = tmp_path / "flood.zip"
    with zipfile.ZipFile(flood, "w") as archive:
        archive.writestr("pkg/package.yaml", "name: pkg\nversion: 1\n")
        for i in range(6000):
            archive.writestr(f"pkg/f{i}.txt", "x")
    with pytest.raises(ValueError, match="(?i)too many|members|files"):
        install_package_archive(flood, packs_root=tmp_path / "packs")

    slip = tmp_path / "slip.zip"
    with zipfile.ZipFile(slip, "w") as archive:
        archive.writestr("pkg\\..\\evil.txt", "x")
    with pytest.raises(ValueError, match="(?i)unsafe|member"):
        install_package_archive(slip, packs_root=tmp_path / "packs")
