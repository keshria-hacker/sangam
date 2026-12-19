"""FIX36-BACKEND: backend/Jarvis reliability+security regressions.

Group 1 (secret scrub parity): ssh/gpg/pgp and vendor *_key,
puk/confirmation/invite/login/signin/one-time codes, plural
backup/recovery codes, mongo/ldap URLs, mnemonic_phrase,
identity labels, credential-file/aws_credentials/keystore/
gift_card/serial_key/pass_code and a bare JWT rode through
one or more scrubbers.
Group 2 (voice): arm/firewall/port/download/deny/invoice/
position/bank/phone/identity/call-recording/user-tracking/
camera/screen/visibility compounds were voice-approvable;
clear spoken forms decided nothing.
Group 3 (instant): clock-before-day forms fell through or
saved the wrong due (17:30 tomorrow -> tomorrow 09:00);
compound/abbreviated spans and timers fell through or saved
due-less; vague/unit-less/dot-clock times saved due-less.
Group 4 (SSE): a lower-case [done] terminator and bare
ping/keepalive frames killed a good reply as malformed JSON.
Group 5 (approvals): the preview walk was exponential in
branching (50-wide to depth 6) for a 500-char preview.
Group 6 (telling/night): equal quiet times spelled with
padding spaces read as quiet all day; a single-digit hour
(7:00) was corrupt while 07:00 worked.
"""
from __future__ import annotations

import os
import sys
from datetime import UTC
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

SECRET = "Xq7Zk9mPw2vL8nRt4yHs6dF3jK5bN1cV"


def test_fix36_scrub_parity_labels():
    from backend.agent_runtime.approval import _is_secret_key
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets
    from backend.undo_journal import scrub_payload
    from backend.workflows import _SECRET_KEY_RE, _redact_for_history

    labels = [
        "ssh_key", "gpg_key", "pgp_key", "paypal_key",
        "mailchimp_key", "gemini_key", "grok_key",
        "deepseek_key", "provisioning_key", "enrollment_key",
        "puk_code", "confirmation_code", "invite_code",
        "login_code", "signin_code", "one_time_code",
        "backup_codes", "recovery_codes", "mongo_uri",
        "ldap_url", "mnemonic_phrase", "ssn_number",
        "social_security_number", "aadhaar_card", "iban_number",
        "card_cvv", "national_id", "gst_number", "ifsc",
        "bank_ifsc", "security_answer", "maiden_name",
        "mother_maiden_name", "credential_file",
        "credentials_file", "aws_credentials", "keystore",
        "gift_card", "serial_key", "pass_code",
        "certificate_key", "key_file", "security_question",
    ]
    for label in labels:
        for form in (f"{label}={SECRET}", f'"{label}": "{SECRET}"'):
            assert SECRET not in redact_secrets(form), form
            assert SECRET not in redact_error_message(form), form
        assert _is_secret_key(label), label
        assert _SECRET_KEY_RE.search(label), label
        assert scrub_payload({label: SECRET})[label] != SECRET, label
        assert _redact_for_history({label: SECRET})[label] != SECRET, label
    jwt = f"eyJhbGciOiJIUzI1NiJ9.{SECRET}.{SECRET}"
    assert SECRET not in redact_secrets(f"got {jwt} back")
    assert SECRET not in redact_error_message(f"got {jwt} back")
    for text in ("sort_key=42", "cache_key=42", "status_code=200",
                 "account_id=42", "public_key=abc12345",
                 "token_count=42", "gift card is required"):
        assert redact_secrets(text) == text, text
    for label in ("sort_key", "cache_key", "status_code",
                  "account_id", "public_key"):
        assert not _is_secret_key(label), label
        assert not _SECRET_KEY_RE.search(label), label


def test_fix36_voice_sensitive_compounds_and_spoken():
    from backend.voice.session import is_sensitive_tool, parse_spoken_decision

    for tool in (
            "sudo_command", "chmod_file", "chown_file",
            "deny_request", "arm_alarm", "stop_engine",
            "turn_off_firewall", "open_port", "expose_service",
            "download_file", "import_file", "create_invoice",
            "convert_money", "open_position", "set_leverage",
            "update_bank_details", "change_phone",
            "confirm_identity", "scan_id", "capture_funds",
            "hire_person", "fire_person", "record_call",
            "transcribe_call", "listen_call", "monitor_user",
            "track_user", "locate_user", "find_phone",
            "ring_phone", "backup_device", "sync_device",
            "start_camera", "stop_camera", "capture_photo",
            "record_screen", "cast_screen", "stream_video",
            "go_public", "set_visibility", "change_visibility",
            "add_collaborator", "spy_on_user",
            "present_screen", "make_private"):
        assert is_sensitive_tool(tool), tool
    for tool in ("create_note", "read_file", "web_search",
                 "turn_on_light", "open_note", "open_tab",
                 "pin_note", "follow_user", "mute_user",
                 "mark_read", "set_timer", "play_music",
                 "schedule_meeting", "join_meeting",
                 "cancel_delegation", "cancel_night_item"):
        assert not is_sensitive_tool(tool), tool
    for text in ("please proceed", "proceed please",
                 "yes proceed", "okay proceed",
                 "approve please thanks", "yes approved",
                 "i approve", "permit it", "confirm that",
                 "yes confirmed", "sure thing", "of course",
                 "yep do it", "yeah do it", "do that",
                 "yes do that", "please do that",
                 "haan ji kar do", "theek hai please",
                 "bilkul kar do", "zaroor kar do",
                 "okay sure do it", "absolutely yes",
                 "definitely", "certainly", "yes certainly",
                 "go ahead and do it"):
        assert parse_spoken_decision(text) is True, text
    for text in ("absolutely not", "definitely not",
                 "no do not", "please do not", "do not do that",
                 "don't do that", "cancel please thanks",
                 "no cancel it", "stop doing it",
                 "reject please thanks", "deny please thanks",
                 "not allowed", "no not allowed", "never do it",
                 "mat karna", "nahi mat karo", "ruk jao please",
                 "band kar do", "nahi band karo", "no stop it",
                 "please stop", "halt", "abort", "abort it",
                 "cancel everything", "please do not do that"):
        assert parse_spoken_decision(text) is False, text
    for text in ("maybe yes", "yes but wait", "fine",
                 "alright", "yes no", "do it later maybe"):
        assert parse_spoken_decision(text) is None, text


def test_fix36_instant_clock_day_compound_abbrev():
    from backend.instant_commands import parse_instant_command as parse

    # Clock-before-day, both positions; the trailing 24-hour
    # form used to save tomorrow 09:00 titled "call at 17:30".
    assert parse("remind me at 5 pm tomorrow to call")["due"] == {
        "kind": "day_at", "day": "tomorrow", "hour": 17, "minute": 0}
    assert parse("remind me tomorrow 5 pm to call")["due"] == {
        "kind": "day_at", "day": "tomorrow", "hour": 17, "minute": 0}
    assert parse("remind me at 5 pm on monday to call")["due"] == {
        "kind": "weekday_at", "weekday": 0, "hour": 17,
        "minute": 0, "allow_today": True}
    trailing = parse("remind me to call at 17:30 tomorrow")
    assert trailing["title"] == "call"
    assert trailing["due"] == {"kind": "day_at", "day": "tomorrow",
                                "hour": 17, "minute": 30}
    assert parse("remind me to call tomorrow 17:30")["due"] == {
        "kind": "day_at", "day": "tomorrow", "hour": 17, "minute": 30}
    assert parse("remind me to call at 5 pm on monday")["due"] == {
        "kind": "weekday_at", "weekday": 0, "hour": 17,
        "minute": 0, "allow_today": True}
    # Compound spans, both positions.
    assert parse("remind me in 2 minutes 30 seconds to call")[
        "due"] == {"kind": "in_seconds", "seconds": 150}
    assert parse("remind me to call in 2 minutes 30 seconds")[
        "due"] == {"kind": "in_seconds", "seconds": 150}
    assert parse("remind me in 1 day 2 hours to call")["due"] == {
        "kind": "in_minutes", "minutes": 1560}
    assert parse("remind me in 1 week 2 days to call")["due"] == {
        "kind": "in_minutes", "minutes": 12960}
    # Abbreviated spans never save due-less titled with the span.
    assert parse("remind me in 90m to call")["due"] == {
        "kind": "in_minutes", "minutes": 90}
    assert parse("remind me in 1h 30m to call")["due"] == {
        "kind": "in_minutes", "minutes": 90}
    assert parse("remind me to call in 90m")["due"] == {
        "kind": "in_minutes", "minutes": 90}
    # Timer compounds/abbreviations.
    assert parse("set a timer for 1 hour 30 minutes")[
        "timer_seconds"] == 5400
    assert parse("set a timer for 2 minutes 30 seconds")[
        "timer_seconds"] == 150
    assert parse("set a timer for 5m")["timer_seconds"] == 300
    assert parse("set timer for 1h 30m")["timer_seconds"] == 5400
    # Vague / unit-less / bare dot-clock stated times refuse
    # whole, never a due-less reminder titled with the time.
    for text in ("remind me in 5 to call",
                 "remind me later to call",
                 "remind me soon to call",
                 "remind me to call later",
                 "remind me in a bit to call",
                 "remind me in a while to call",
                 "remind me before dinner to call",
                 "remind me at 5.30 to call"):
        assert parse(text) is None, text
    # A plain task still saves plainly.
    assert parse("remind me to send weekly report") == {
        "command": "reminder", "title": "send weekly report",
        "due": {"kind": "none"}}


def test_fix36_sse_done_case_and_ping_frames():
    import asyncio

    import httpx
    from backend.providers.base import iter_json_sse

    async def collect(body: bytes):
        response = httpx.Response(200, content=body)
        return [frame async for frame in iter_json_sse(response)]

    assert asyncio.run(collect(
        b'data: {"a": 1}\n\ndata: [done]\n\ndata: {"b": 2}\n\n')) == [
            {"a": 1}]
    assert asyncio.run(collect(
        b'data: {"a": 1}\ndata: [Done]\n')) == [{"a": 1}]
    assert asyncio.run(collect(
        b'data: ping\n\ndata: {"a": 1}\n\n')) == [{"a": 1}]
    # Ping with no blank line must not merge into the next frame.
    assert asyncio.run(collect(
        b'data: keepalive\ndata: {"a": 1}\n\n')) == [{"a": 1}]
    assert asyncio.run(collect(
        b'data: heartbeat\n\n')) == []
    # A genuinely malformed frame still raises honestly.
    try:
        asyncio.run(collect(b'data: {bad}\n\n'))
    except RuntimeError:
        pass
    else:  # pragma: no cover
        raise AssertionError("malformed frame must raise")


def test_fix36_approval_preview_branching_budget():
    import time

    from backend.agent_runtime.approval import (
        AsyncApprovalChannel,
        _redact_preview,
    )

    # Shared sub-structure referenced 50x per level: depth/width
    # caps alone walked it exponentially (30s+); the node budget
    # bounds the whole preview walk.
    dag: object = ["y" * 20] * 50
    for _ in range(5):
        dag = [dag] * 50
    started = time.monotonic()
    channel = AsyncApprovalChannel()
    item = channel.defer("r", "delete_note", {"a": dag},
                         owner_id="alice")
    assert time.monotonic() - started < 5
    assert len(item.args_preview) <= 500
    assert "[...]" in item.args_preview
    # Ordinary args are unchanged, secrets still redacted.
    assert _redact_preview(
        {"note": {"title": "hi"}, "password": SECRET}) == {
            "note": {"title": "hi"}, "password": "[redacted]"}


def test_fix36_telling_equal_spelling_and_single_digit():
    from datetime import datetime

    from backend.night import default_run_after
    from backend.telling import in_quiet_hours, quiet_window, validate_prefs

    noon = datetime(2026, 12, 19, 12, 0, tzinfo=UTC)
    # Equal times spelled with padding spaces are no quiet
    # hours, not quiet all day.
    for prefs in ({"quiet_start": "22:00 ", "quiet_end": "22:00",
                   "timezone": "UTC"},
                  {"quiet_start": "22:00", "quiet_end": " 22:00",
                   "timezone": "UTC"},
                  {"quiet_start": "7:00", "quiet_end": "07:00",
                   "timezone": "UTC"}):
        assert quiet_window(prefs, noon) == (False, None), prefs
        assert in_quiet_hours(prefs, noon) is False, prefs
    # Night default falls back to 23:00 for the equal spelling.
    assert default_run_after(
        {"quiet_start": "22:00 ", "quiet_end": "22:00",
         "timezone": "UTC"},
        datetime(2026, 12, 19, 12, 0)) == datetime(2026, 12, 19, 23, 0)
    # Single-digit hour is the same quiet time as zero-padded.
    inside, ends = quiet_window(
        {"quiet_start": "7:00", "quiet_end": "9:00",
         "timezone": "UTC"},
        datetime(2026, 12, 19, 8, 0, tzinfo=UTC))
    assert inside is True
    assert ends == datetime(2026, 12, 19, 9, 0)
    prefs = validate_prefs({"quiet_start": " 7:00 ",
                            "quiet_end": "9:00"})
    assert prefs["quiet_start"] == "07:00"
    assert prefs["quiet_end"] == "09:00"
    # Ordinary overnight window unchanged.
    inside, ends = quiet_window(
        {"quiet_start": "22:00", "quiet_end": "07:00",
         "timezone": "UTC"},
        datetime(2026, 12, 19, 23, 0, tzinfo=UTC))
    assert inside is True
    assert ends == datetime(2026, 12, 20, 7, 0)
