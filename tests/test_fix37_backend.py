"""FIX37-BACKEND: backend/Jarvis reliability+security regressions.

Group 1 (secret scrub parity): mnemonic_words, *_seed/
seed_backup, otp_value/authenticator_code, puk2/pin2,
safe_combination/combination_code, oauth/authorization/grant/
device/user and sms/whatsapp/telegram/signal codes,
api_credentials, secret_question/hint/recovery answers,
bank_account_number/acct_number/passport_no/voter_card/
birth_date, conn_string/db_url, wrapping/emergency/
registration/vendor *_key, key_material/paper_key and
2fa/two-factor codes rode through one or more scrubbers.
Group 2 (voice): debit/reserve/unblock/reject/jailbreak and
eval/compile/server/arm-system/recording/contacts/device/
firmware/terminal/clipboard/taxes/terms/calls/profile/age/
passport/short-stock compounds were voice-approvable; clear
spoken forms decided nothing.
Group 3 (instant): bare-weekday forms saved due-less or
refused ("monday 5 pm to call", "on monday morning"), "in
1h30" saved due-less, timer "1h30m"/"1h30"/"half hour" and
reminder "in half hour" fell through, "at five" saved
due-less.
Group 4 (SSE): a bare DONE terminator, a "[done] <words>"
frame and an event:ping empty-object frame killed/yielded
into a good reply.
Group 5 (approvals/undo/history): a shared sub-structure was
re-scrubbed exponentially by undo journaling and workflow
history; a megabyte preview string was scrubbed whole for a
500-char preview.
Group 6 (telling/night): a single-digit minute ("7:5") was
corrupt while "7:05" worked (the 7:00 twin).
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

SECRET = "Zx9Qw8Er7Ty6Ui5Op4"


def test_fix37_scrub_parity_labels():
    from backend.agent_runtime.approval import _is_secret_key
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets
    from backend.undo_journal import scrub_payload
    from backend.workflows import _SECRET_KEY_RE, _redact_for_history

    labels = [
        "mnemonic_words", "signing_seed", "encryption_seed",
        "seed_backup", "ledger_seed", "trezor_seed",
        "bip39_seed", "otp_value", "authenticator_code",
        "puk2", "pin2", "safe_combination", "combination_code",
        "oauth_code", "authorization_code", "grant_code",
        "device_code", "user_code", "sms_code",
        "whatsapp_code", "telegram_code", "signal_code",
        "api_credentials", "secret_question", "hint_answer",
        "recovery_answer", "bank_account_number", "acct_number",
        "passport_no", "voter_card", "birth_date",
        "conn_string", "db_url", "wrapping_key",
        "emergency_key", "registration_key", "cloudflare_key",
        "heroku_key", "render_key", "key_material",
        "paper_key", "2fa_code", "two_factor_code",
    ]
    for label in labels:
        for form in (f"{label}={SECRET}", f'"{label}": "{SECRET}"'):
            assert SECRET not in redact_secrets(form), form
            assert SECRET not in redact_error_message(form), form
        assert _is_secret_key(label), label
        assert _SECRET_KEY_RE.search(label), label
        assert scrub_payload({label: SECRET})[label] != SECRET, label
        assert _redact_for_history({label: SECRET})[label] != SECRET, label
    for text in ("sort_key=42", "cache_key=42", "status_code=200",
                 "account_id=42", "public_key=abc12345",
                 "token_count=42", "promo_code=SUMMER10",
                 "maiden_name=required"):
        assert redact_secrets(text) == text, text
    for label in ("sort_key", "cache_key", "status_code",
                  "account_id", "public_key"):
        assert not _is_secret_key(label), label
        assert not _SECRET_KEY_RE.search(label), label


def test_fix37_voice_sensitive_and_spoken():
    from backend.voice.session import is_sensitive_tool, parse_spoken_decision

    for tool in (
            "debit_account", "reserve_hotel", "unblock_user",
            "unblock_number", "reject_document", "jailbreak_device",
            "eval_code", "compile_code", "start_server",
            "stop_server", "arm_system", "stop_recording",
            "download_contacts", "locate_device", "ring_device",
            "update_firmware", "flash_firmware", "root_device",
            "change_dns", "open_terminal", "access_terminal",
            "read_clipboard", "write_clipboard", "file_taxes",
            "accept_terms", "agree_terms", "waive_rights",
            "call_person", "answer_call", "hang_up",
            "divert_calls", "change_address", "update_address",
            "change_name", "update_profile", "verify_age",
            "confirm_age", "scan_passport", "short_stock"):
        assert is_sensitive_tool(tool), tool
    for tool in ("create_note", "read_file", "web_search",
                 "turn_on_light", "open_note", "open_tab",
                 "pin_note", "follow_user", "mute_user",
                 "mark_read", "set_timer", "play_music",
                 "schedule_meeting", "join_meeting",
                 "cancel_delegation", "cancel_night_item"):
        assert not is_sensitive_tool(tool), tool
    for text in ("yes please do it thanks", "ok do it please",
                 "please go ahead", "approved thanks",
                 "yes thank you proceed", "haan kar do please",
                 "okay kar do", "ji bilkul", "sahi hai kar do",
                 "proceed with it", "yes do it now",
                 "confirmed please", "i confirm", "i agree",
                 "agree please", "yes i agree", "accept it",
                 "yes accept", "permit please", "authorize it",
                 "i authorize", "yes authorized"):
        assert parse_spoken_decision(text) is True, text
    for text in ("no please dont", "dont do it please",
                 "nahi karo", "ruko please", "cancel kar do",
                 "rehne do", "no thanks cancel", "yes reject",
                 "disallow", "do not allow", "never allow",
                 "stop please now", "halt please", "abort please",
                 "cancel now", "no never", "kabhi nahi",
                 "nahi bilkul nahi"):
        assert parse_spoken_decision(text) is False, text
    for text in ("maybe yes", "yes but wait", "fine",
                 "alright", "yes no", "not sure", "hold on"):
        assert parse_spoken_decision(text) is None, text


def test_fix37_instant_weekday_abbrev_half():
    from backend.instant_commands import parse_instant_command as parse

    # Bare-weekday forms: same due as the on-<weekday> grammar.
    assert parse("remind me monday to call")["due"] == {
        "kind": "weekday_at", "weekday": 0, "hour": 9,
        "minute": 0, "allow_today": True}
    assert parse("remind me monday morning to call")["due"] == {
        "kind": "weekday_at", "weekday": 0, "hour": 9,
        "minute": 0, "allow_today": True}
    assert parse("remind me on monday morning to call")["due"] == {
        "kind": "weekday_at", "weekday": 0, "hour": 9,
        "minute": 0, "allow_today": True}
    assert parse("remind me monday evening to call")["due"][
        "hour"] == 18
    assert parse("remind me monday at 5 pm to call")["due"] == {
        "kind": "weekday_at", "weekday": 0, "hour": 17,
        "minute": 0, "allow_today": True}
    trailing = parse("remind me to call monday 5pm")
    assert trailing["title"] == "call"
    assert trailing["due"]["hour"] == 17
    assert parse("remind me to call monday morning")["due"][
        "hour"] == 9
    assert parse("remind me next monday morning to call")[
        "due"] == {"kind": "weekday_at", "weekday": 0,
                   "hour": 9, "minute": 0}
    assert parse("remind me to call next monday morning")[
        "due"] == {"kind": "weekday_at", "weekday": 0,
                   "hour": 9, "minute": 0}
    # Abbreviated span with bare minutes, both positions.
    assert parse("remind me in 1h30 to call")["due"] == {
        "kind": "in_minutes", "minutes": 90}
    assert parse("remind me to call in 1h30")["due"] == {
        "kind": "in_minutes", "minutes": 90}
    # Half hour, reminder and timer.
    assert parse("remind me in half hour to call")["due"] == {
        "kind": "in_minutes", "minutes": 30}
    assert parse("remind me to call in half hour")["due"] == {
        "kind": "in_minutes", "minutes": 30}
    assert parse("set a timer for half hour")[
        "timer_seconds"] == 1800
    # Timer abbreviated compounds.
    assert parse("set a timer for 1h30m")["timer_seconds"] == 5400
    assert parse("set a timer for 1h30")["timer_seconds"] == 5400
    # Word hour with no am/pm refuses whole like "at 5".
    assert parse("remind me at five to call") is None
    assert parse("remind me to call at five") is None
    # Plain tasks still save plainly.
    assert parse("remind me to call five friends") == {
        "command": "reminder", "title": "call five friends",
        "due": {"kind": "none"}}
    assert parse("remind me to call monday report") == {
        "command": "reminder", "title": "call monday report",
        "due": {"kind": "none"}}


def test_fix37_sse_done_bare_and_event_ping():
    import asyncio

    import httpx
    from backend.providers.base import iter_json_sse

    async def collect(body: bytes):
        response = httpx.Response(200, content=body)
        return [frame async for frame in iter_json_sse(response)]

    assert asyncio.run(collect(
        b'data: {"a": 1}\n\ndata: DONE\n\ndata: {"b": 2}\n\n')) == [
            {"a": 1}]
    assert asyncio.run(collect(
        b'data: {"a": 1}\ndata: done\ndata: {"b": 2}\n\n')) == [
            {"a": 1}]
    assert asyncio.run(collect(
        b'data: {"a": 1}\n\ndata: [done] thanks\n\n')) == [{"a": 1}]
    # event: ping with an empty-object payload is plumbing.
    assert asyncio.run(collect(
        b'event: ping\ndata: {}\n\ndata: {"a": 1}\n\n')) == [
            {"a": 1}]
    assert asyncio.run(collect(
        b'event: heartbeat\ndata: {}\n\n')) == []
    # A real event frame still yields its payload.
    assert asyncio.run(collect(
        b'event: message\ndata: {"a": 1}\n\n')) == [{"a": 1}]
    assert asyncio.run(collect(
        b'event: ping\ndata: {"a": 1}\n\n')) == [{"a": 1}]
    # A genuinely malformed frame still raises honestly.
    try:
        asyncio.run(collect(b'data: {bad}\n\n'))
    except RuntimeError:
        pass
    else:  # pragma: no cover
        raise AssertionError("malformed frame must raise")


def test_fix37_dag_memo_and_preview_head():
    import time

    from backend.agent_runtime.approval import (
        AsyncApprovalChannel,
        _redact_preview,
    )
    from backend.undo_journal import scrub_payload
    from backend.workflows import _redact_for_history

    # Shared sub-structure referenced 20x per level: undo and
    # history re-scrubbed it exponentially (minute+ hang).
    dag: object = ["y" * 20] * 20
    for _ in range(4):
        dag = [dag] * 20
    started = time.monotonic()
    scrubbed = scrub_payload({"a": dag})
    assert scrubbed["a"][0] is scrubbed["a"][1]
    history = _redact_for_history({"a": dag})
    assert history["a"][0] is history["a"][1]
    assert time.monotonic() - started < 10
    # Ordinary payloads unchanged, secrets still redacted,
    # cyclic payloads still depth-capped, not crashed.
    assert scrub_payload(
        {"note": {"title": "hi"}, "password": SECRET}) == {
            "note": {"title": "hi"},
            "password": "[redacted — never journaled]"}
    assert _redact_for_history(
        {"note": {"title": "hi"}, "password": SECRET}) == {
            "note": {"title": "hi"}, "password": "[redacted]"}
    cyclic: dict = {}
    cyclic["self"] = cyclic
    assert "[redacted" in str(scrub_payload(cyclic))
    assert "[redacted]" in str(_redact_for_history(cyclic))
    # A megabyte preview string is bounded before scrubbing.
    started = time.monotonic()
    channel = AsyncApprovalChannel()
    item = channel.defer("r", "delete_note",
                         {"a": "x" * 1_000_000}, owner_id="alice")
    assert time.monotonic() - started < 5
    assert len(item.args_preview) <= 500
    assert _redact_preview(
        {"note": {"title": "hi"}, "password": SECRET}) == {
            "note": {"title": "hi"}, "password": "[redacted]"}


def test_fix37_telling_single_digit_minute():
    from datetime import datetime

    from backend.night import default_run_after
    from backend.telling import in_quiet_hours, quiet_window, validate_prefs

    # "7:5" is the same quiet time as "07:05".
    inside, ends = quiet_window(
        {"quiet_start": "7:5", "quiet_end": "9:5",
         "timezone": "UTC"},
        datetime(2026, 12, 19, 8, 0, tzinfo=UTC))
    assert inside is True
    assert ends == datetime(2026, 12, 19, 9, 5)
    prefs = validate_prefs({"quiet_start": " 7:5 ",
                            "quiet_end": "9:5"})
    assert prefs["quiet_start"] == "07:05"
    assert prefs["quiet_end"] == "09:05"
    # Equal times spelled with a single-digit minute are no
    # quiet hours, and the night default falls back to 23:00.
    noon = datetime(2026, 12, 19, 12, 0, tzinfo=UTC)
    equal = {"quiet_start": "22:0", "quiet_end": "22:00",
             "timezone": "UTC"}
    assert quiet_window(equal, noon) == (False, None)
    assert in_quiet_hours(equal, noon) is False
    assert default_run_after(
        equal, datetime(2026, 12, 19, 12, 0)) == datetime(
            2026, 12, 19, 23, 0)
    # Night start honours the single-digit minute spelling.
    assert default_run_after(
        {"quiet_start": "22:5", "quiet_end": "07:00",
         "timezone": "UTC"},
        datetime(2026, 12, 19, 12, 0)) == datetime(
            2026, 12, 19, 22, 5)
    # Ordinary overnight window unchanged.
    inside, ends = quiet_window(
        {"quiet_start": "22:00", "quiet_end": "07:00",
         "timezone": "UTC"},
        datetime(2026, 12, 19, 23, 0, tzinfo=UTC))
    assert inside is True
    assert ends == datetime(2026, 12, 20, 7, 0)
