"""FIX35-BACKEND: backend/Jarvis reliability+security regressions.

Group 1 (secret scrub parity): reset_code/cvv2, bank/identity
labels, quoted vendor *_key, database-family URLs, bare
csrf/xsrf, framework session cookies and bare Digest values
rode through one or more scrubbers.
Group 2 (voice): physical-access/surveillance/authority/money
compounds were voice-approvable; clear spoken forms decided
nothing.
Group 3 (instant): leading recurrences and o'clock times saved
due-less reminders; compound spans, 24-hour and dotted clocks
fell through.
Group 4 (SSE): capitalised Data: dropped every frame; [DONE]
without a blank line merged into malformed JSON.
Group 5 (undo/workflows/approvals): cyclic payloads crashed
the scrubbers; a flooding owner evicted another account's
pending approval.
Group 6 (telling/night): corrupt quiet times crashed the
scheduler; a DST-gap quiet end held tellings past the jump.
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


def test_fix35_scrub_parity_labels():
    from backend.agent_runtime.approval import _is_secret_key
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets
    from backend.undo_journal import scrub_payload
    from backend.workflows import _SECRET_KEY_RE, _redact_for_history

    labels = [
        "reset_code", "cvv2", "cvc2", "card_expiry",
        "bank_account", "ifsc_code", "sort_code", "bic_code",
        "routing_code", "wifi_key", "account_key", "service_key",
        "consumer_key", "client_key", "app_key",
        "application_key", "developer_key", "partner_key",
        "vendor_key", "terminal_key", "pos_key", "storage_key",
        "twilio_key", "mailgun_key", "razorpay_key",
        "backup_key", "recovery_key", "database_url",
        "redis_url", "jdbc_url", "mongodb_url", "postgres_url",
        "mysql_url", "conn_str", "csrf", "xsrf", "voter_id",
        "driving_license", "license_number", "ration_card",
        "tax_id", "gstin", "pan_card", "aadhaar_number",
        "uid_number", "date_of_birth", "dob",
        "gcp_service_account",
    ]
    for label in labels:
        for form in (f"{label}={SECRET}", f'"{label}": "{SECRET}"'):
            assert SECRET not in redact_secrets(form), form
            assert SECRET not in redact_error_message(form), form
        assert _is_secret_key(label), label
        assert _SECRET_KEY_RE.search(label), label
        assert scrub_payload({label: SECRET})[label] != SECRET, label
        assert _redact_for_history({label: SECRET})[label] != SECRET, label
    for form in (f"django_session={SECRET}",
                 f"laravel_session={SECRET}",
                 f"JSESSIONID={SECRET}",
                 f"Authorization: Digest {SECRET}"):
        assert SECRET not in redact_secrets(form), form
        assert SECRET not in redact_error_message(form), form
    for text in ("sort_key=42", "cache_key=42", "status_code=200",
                 "account_id=42", "public_key=abc12345",
                 "reset code is required", "token_count=42"):
        assert redact_secrets(text) == text, text
    for label in ("sort_key", "cache_key", "status_code",
                  "account_id", "public_key"):
        assert not _is_secret_key(label), label
        assert not _SECRET_KEY_RE.search(label), label


def test_fix35_voice_sensitive_compounds_and_spoken():
    from backend.voice.session import is_sensitive_tool, parse_spoken_decision

    for tool in (
            "open_door", "open_gate", "garage_open", "start_engine",
            "turn_on_camera", "turn_off_camera", "capture_screen",
            "take_screenshot", "screenshot", "webcam_capture",
            "get_location", "read_contacts", "read_call_log",
            "access_camera", "access_microphone", "track_device",
            "add_user", "create_user", "edit_user", "switch_account",
            "login_as", "cash_out", "cash_in", "invest_money",
            "claim_airdrop", "stream_live", "go_live",
            "download_data", "backup_data", "add_card",
            "add_bank_account", "accept_request", "hire_employee",
            "fire_employee", "reverse_transaction",
            "record_meeting", "call_user", "video_call",
            "dial_number", "freeze_card", "unblock_card",
            "increase_limit", "update_dns", "create_bucket",
            "make_bucket_public", "set_bucket_policy",
            "photocopy_document"):
        assert is_sensitive_tool(tool), tool
    for tool in ("create_note", "read_file", "web_search",
                 "turn_on_light", "open_note", "open_tab",
                 "pin_note", "follow_user", "mute_user",
                 "mark_read", "set_timer", "play_music",
                 "cancel_delegation", "cancel_night_item",
                 "dialogue_status", "firewall_status"):
        assert not is_sensitive_tool(tool), tool
    for text in ("yes please do it", "please yes", "yeah sure",
                 "absolutely", "go for it", "do it now",
                 "confirm please", "please confirm", "haan kar do",
                 "theek hai kar do", "kar dijiye", "ji haan",
                 "sure do it", "ok allow"):
        assert parse_spoken_decision(text) is True, text
    for text in ("nahi karna", "mat karo please", "band karo",
                 "ruk jao", "bilkul nahi"):
        assert parse_spoken_decision(text) is False, text
    for text in ("maybe yes", "yes but wait", "fine", "alright"):
        assert parse_spoken_decision(text) is None, text


def test_fix35_instant_recurring_oclock_compound_24h():
    from backend.instant_commands import parse_instant_command as parse

    # Stated recurrence / ambiguous o'clock: refuse whole,
    # never a due-less one-shot titled with the phrase.
    for text in ("remind me weekly to call",
                 "remind me monthly to pay rent",
                 "remind me yearly to renew",
                 "remind me to renew yearly",
                 "remind me at 5 o'clock to call",
                 "remind me to call at five o'clock"):
        assert parse(text) is None, text
    # A task noun is not a recurrence.
    assert parse("remind me to send weekly report") == {
        "command": "reminder", "title": "send weekly report",
        "due": {"kind": "none"}}
    # Compound spans, both positions.
    assert parse("remind me in 1 hour 30 minutes to call")["due"] == {
        "kind": "in_minutes", "minutes": 90}
    assert parse("remind me in 2 hours and 15 minutes to call")[
        "due"] == {"kind": "in_minutes", "minutes": 135}
    assert parse("remind me in an hour and a half to call")["due"] == {
        "kind": "in_minutes", "minutes": 90}
    assert parse("remind me to call in 1 hour 30 minutes")["due"] == {
        "kind": "in_minutes", "minutes": 90}
    # Unambiguous 24-hour clock, both positions; 5:30 stays
    # ambiguous and refused.
    assert parse("remind me at 17:30 to call")["due"] == {
        "kind": "next_at", "hour": 17, "minute": 30}
    assert parse("remind me to call at 09:15")["due"] == {
        "kind": "next_at", "hour": 9, "minute": 15}
    assert parse("remind me at 5:30 to call") is None
    # Dotted meridiem / dot clock.
    assert parse("remind me at 5p.m. to call")["due"] == {
        "kind": "next_at", "hour": 17, "minute": 0}
    assert parse("remind me at 5.30pm to call")["due"] == {
        "kind": "next_at", "hour": 17, "minute": 30}
    assert parse("what date is it today") == {"command": "date"}


def test_fix35_sse_capital_data_and_done_line():
    import asyncio

    import httpx
    from backend.providers.base import iter_json_sse

    async def collect(body: bytes):
        response = httpx.Response(200, content=body)
        return [frame async for frame in iter_json_sse(response)]

    assert asyncio.run(collect(b'Data: {"a": 1}\n\n')) == [{"a": 1}]
    assert asyncio.run(collect(
        b'data: {"a": 1}\n\ndata: [DONE]\ndata: {"b": 2}\n\n')) == [
            {"a": 1}]
    # Pending frame before a bare [DONE] line is delivered.
    assert asyncio.run(collect(
        b'data: {"a": 1}\ndata: [DONE]\n')) == [{"a": 1}]
    # Indented data: still works; payload spaces kept.
    assert asyncio.run(collect(
        b'  data: {"a": 1}\n\n')) == [{"a": 1}]


def test_fix35_scrubbers_survive_cycles_and_depth():
    from backend.undo_journal import scrub_payload
    from backend.workflows import _redact_for_history, _scrub_secrets

    cyclic: dict = {"password": SECRET}
    cyclic["self"] = cyclic
    assert SECRET not in str(scrub_payload(cyclic))
    assert SECRET not in str(_redact_for_history(cyclic))
    scrubbed: list[str] = []
    assert SECRET not in str(_scrub_secrets(cyclic, "x", scrubbed))
    deep: dict = {}
    cursor = deep
    for _ in range(300):
        cursor["n"] = {}
        cursor = cursor["n"]
    cursor["password"] = SECRET
    assert SECRET not in str(scrub_payload(deep))
    assert SECRET not in str(_redact_for_history(deep))
    # Ordinary shallow payloads are untouched.
    assert scrub_payload({"note": {"title": "hi"}}) == {
        "note": {"title": "hi"}}
    assert _redact_for_history({"a": [1, {"b": "c"}]}) == {
        "a": [1, {"b": "c"}]}


def test_fix35_approval_flood_never_evicts_other_owner():
    from backend.agent_runtime.approval import AsyncApprovalChannel

    channel = AsyncApprovalChannel()
    channel.MAX_ITEMS = 3
    alice = [channel.defer("r", "delete_note", {}, owner_id="alice")
             for _ in range(3)]
    bob = channel.defer("r", "delete_note", {}, owner_id="bob")
    # Alice's pending decisions all survive; bob's new item is
    # the one not stored.
    assert [i.id for i in channel.pending(
        owner_id="alice", filter_owner=True)] == [i.id for i in alice]
    assert channel.get(bob.id) is None
    # The flooding owner's own oldest still evicts first.
    channel2 = AsyncApprovalChannel()
    channel2.MAX_ITEMS = 2
    first = channel2.defer("r", "delete_note", {}, owner_id="alice")
    channel2.defer("r", "delete_note", {}, owner_id="alice")
    channel2.defer("r", "delete_note", {}, owner_id="alice")
    assert channel2.get(first.id) is None
    assert len(channel2.pending(owner_id="alice",
                                filter_owner=True)) == 2


def test_fix35_telling_corrupt_quiet_and_dst_gap():
    from datetime import datetime

    from backend.night import default_run_after
    from backend.telling import in_quiet_hours, quiet_window

    now = datetime(2026, 12, 19, 23, 0, tzinfo=UTC)
    for prefs in (None, {}, {"quiet_start": "junk",
                             "quiet_end": "07:00"},
                  {"quiet_start": 2200, "quiet_end": "07:00"},
                  {"quiet_start": "22:00:00", "quiet_end": "07:00"},
                  {"quiet_start": "25:00", "quiet_end": "07:00"}):
        assert quiet_window(prefs, now) == (False, None), prefs
        assert in_quiet_hours(prefs, now) is False, prefs
    # Night default falls back to 23:00 local instead of crashing.
    assert default_run_after(
        {"quiet_start": "junk", "quiet_end": "07:00",
         "timezone": "UTC"},
        datetime(2026, 12, 19, 12, 0)) == datetime(2026, 12, 19, 23, 0)
    # Spring forward (NY 2026-03-08, 02:00 EST -> 03:00 EDT):
    # quiet ending 02:30 ends at the 07:00 UTC jump, not 07:30.
    inside, ends = quiet_window(
        {"quiet_start": "22:00", "quiet_end": "02:30",
         "timezone": "America/New_York"},
        datetime(2026, 3, 8, 6, 0, tzinfo=UTC))
    assert inside is True
    assert ends == datetime(2026, 3, 8, 7, 0)
    # Ordinary overnight window unchanged.
    inside, ends = quiet_window(
        {"quiet_start": "22:00", "quiet_end": "07:00",
         "timezone": "UTC"}, now)
    assert inside is True
    assert ends == datetime(2026, 12, 20, 7, 0)
