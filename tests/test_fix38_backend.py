"""FIX38-BACKEND: backend/Jarvis reliability+security regressions.

Group 1 (secret scrub parity): passphrase_hint, drivers/driver
licence, dl/vat/ein/tax-id numbers, cvv_number, mpin,
session/cookie/auth/bearer/totp/auth-code/private *_value,
card-number *_value, credit/debit_card_no, biometric/
fingerprint/face templates, voice_print, retina_scan,
dob_value, license_key_value and kerberos_keytab rode through
one or more scrubbers.
Group 2 (voice): bill/invoice/expel/encrypt/rent/accept-offer/
file-claim/report-spam compounds were voice-approvable; clear
spoken forms decided nothing.
Group 3 (instant): quarter-hour spans saved due-less or fell
through, decimal timers fell through, and a word clock
("at five thirty pm") saved due-less titled with the time.
Group 4 (SSE): an event:done/complete/end empty frame yielded
{} and let later frames in, event:keep-alive and
{"type":"ping"} yielded as reply frames, and a bare END /
[END] terminator raised malformed-JSON.
Group 5 (approvals/undo/history): a megabyte of plain prose
took 10-22 s to scrub in undo/history and a 50k-key payload
~13 s, though no pattern can match either.
Group 6 (telling/night): "10pm"/"9:30pm"/"22.00"/bare "22"/
"2200" quiet times were refused/corrupt while "7:5" worked.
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


def test_fix38_scrub_parity_labels():
    from backend.agent_runtime.approval import _is_secret_key
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets
    from backend.undo_journal import scrub_payload
    from backend.workflows import _SECRET_KEY_RE, _redact_for_history

    labels = [
        "passphrase_hint", "drivers_license", "driver_license",
        "dl_number", "vat_number", "ein_number",
        "tax_id_number", "cvv_number", "mpin",
        "session_value", "cookie_value", "auth_value",
        "bearer_value", "totp_value", "auth_code_value",
        "private_value", "card_number_value", "credit_card_no",
        "debit_card_no", "biometric_template",
        "fingerprint_template", "face_template", "voice_print",
        "retina_scan", "dob_value", "license_key_value",
        "kerberos_keytab",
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
                 "author_value=42", "maiden_name=required"):
        assert redact_secrets(text) == text, text
    # Undo bookkeeping: after_fingerprint must stay readable or
    # undo conflict checks compare against a redaction marker.
    assert not _is_secret_key("after_fingerprint")
    # P51B101-G: P51-C exempts only Sangam's own 64-hex state
    # hash; a short non-hash value stays redacted.
    _fp = "a" * 64
    assert scrub_payload({"after_fingerprint": _fp}) == {
        "after_fingerprint": _fp}
    assert scrub_payload({"after_fingerprint": "abc123"})[
        "after_fingerprint"] != "abc123"
    for label in ("sort_key", "cache_key", "status_code",
                  "account_id", "public_key"):
        assert not _is_secret_key(label), label
        assert not _SECRET_KEY_RE.search(label), label


def test_fix38_voice_sensitive_and_spoken():
    from backend.voice.session import is_sensitive_tool, parse_spoken_decision

    for tool in ("bill_customer", "invoice_client", "expel_user",
                 "encrypt_files", "rent_car", "rent_vehicle",
                 "accept_offer", "file_claim", "report_spam"):
        assert is_sensitive_tool(tool), tool
    for tool in ("create_note", "read_file", "web_search",
                 "turn_on_light", "open_note", "open_tab",
                 "pin_note", "follow_user", "mute_user",
                 "mark_read", "set_timer", "play_music",
                 "schedule_meeting", "join_meeting",
                 "cancel_delegation", "cancel_night_item"):
        assert not is_sensitive_tool(tool), tool
    for text in ("yes go for it", "yes sure", "yes absolutely",
                 "of course yes", "yes of course",
                 "sounds good do it", "go ahead please thanks",
                 "yes please proceed thanks", "haan bilkul kar do",
                 "thik hai karo", "karo please", "yes karo",
                 "ok karo", "proceed please thanks",
                 "yes allow it", "grant permission",
                 "permission granted", "approved go ahead",
                 "yes approved proceed"):
        assert parse_spoken_decision(text) is True, text
    for text in ("no stop please", "please stop it",
                 "stop it please", "band karo please",
                 "please cancel it", "please reject",
                 "please deny", "do not proceed", "dont proceed",
                 "never proceed", "of course not",
                 "nahi chahiye please"):
        assert parse_spoken_decision(text) is False, text
    for text in ("maybe yes", "yes but wait", "fine",
                 "alright", "yes no", "not sure", "hold on",
                 "sounds good"):
        assert parse_spoken_decision(text) is None, text


def test_fix38_instant_quarter_decimal_word_clock():
    from backend.instant_commands import parse_instant_command as parse

    # Quarter hour, reminder both positions and timer.
    assert parse("remind me in quarter hour to call")["due"] == {
        "kind": "in_minutes", "minutes": 15}
    assert parse("remind me in a quarter hour to call")["due"] == {
        "kind": "in_minutes", "minutes": 15}
    assert parse("remind me to call in quarter hour")["due"] == {
        "kind": "in_minutes", "minutes": 15}
    assert parse("remind me to call in a quarter hour")["due"] == {
        "kind": "in_minutes", "minutes": 15}
    assert parse("set a timer for quarter hour")[
        "timer_seconds"] == 900
    assert parse("set a timer for a quarter hour")[
        "timer_seconds"] == 900
    # Decimal timer, like the decimal reminder span.
    assert parse("set a timer for 1.5 hours")[
        "timer_seconds"] == 5400
    assert parse("set a timer for 2.5 minutes")[
        "timer_seconds"] == 150
    # Word clock with am/pm, both positions and tomorrow.
    assert parse("remind me at five thirty pm to call")["due"] == {
        "kind": "next_at", "hour": 17, "minute": 30}
    assert parse("remind me to call at five thirty pm")["due"] == {
        "kind": "next_at", "hour": 17, "minute": 30}
    assert parse("remind me at five forty five pm to call")[
        "due"] == {"kind": "next_at", "hour": 17, "minute": 45}
    assert parse("remind me at five oh five pm to call")["due"] == {
        "kind": "next_at", "hour": 17, "minute": 5}
    assert parse("remind me at twelve thirty am to call")["due"] == {
        "kind": "next_at", "hour": 0, "minute": 30}
    assert parse("remind me tomorrow at five thirty pm to call")[
        "due"] == {"kind": "day_at", "day": "tomorrow",
                   "hour": 17, "minute": 30}
    # No am/pm refuses whole like "at 5:30"; plain titles stay.
    assert parse("remind me at five thirty to call") is None
    assert parse("remind me to call at five thirty") is None
    assert parse("remind me to call five thirty friends") == {
        "command": "reminder", "title": "call five thirty friends",
        "due": {"kind": "none"}}


def test_fix38_sse_terminal_event_and_ping_type():
    import asyncio

    import httpx
    from backend.providers.base import iter_json_sse

    async def collect(body: bytes):
        response = httpx.Response(200, content=body)
        return [frame async for frame in iter_json_sse(response)]

    # event: done/complete/end with an empty payload ends the
    # stream; frames after it stay out of the reply.
    assert asyncio.run(collect(
        b'data: {"a": 1}\n\nevent: done\ndata: {}\n\n'
        b'data: {"b": 2}\n\n')) == [{"a": 1}]
    assert asyncio.run(collect(
        b'event: complete\ndata: {}\n\ndata: {"a": 1}\n\n')) == []
    assert asyncio.run(collect(
        b'event: end\ndata: {}\n\ndata: {"a": 1}\n\n')) == []
    # A real payload on a done event still yields.
    assert asyncio.run(collect(
        b'event: done\ndata: {"a": 1}\n\n')) == [{"a": 1}]
    # keep-alive spelling and {"type": "ping"} are plumbing.
    assert asyncio.run(collect(
        b'event: keep-alive\ndata: {}\n\ndata: {"a": 1}\n\n')) == [
            {"a": 1}]
    assert asyncio.run(collect(
        b'event: ping\ndata: {"type": "ping"}\n\n'
        b'data: {"a": 1}\n\n')) == [{"a": 1}]
    assert asyncio.run(collect(
        b'data: {"type": "heartbeat"}\n\ndata: {"a": 1}\n\n')) == [
            {"a": 1}]
    # Bare END / [END] terminators end a good reply cleanly.
    assert asyncio.run(collect(
        b'data: {"a": 1}\n\ndata: END\n\ndata: {"b": 2}\n\n')) == [
            {"a": 1}]
    assert asyncio.run(collect(
        b'data: {"a": 1}\n\ndata: [END]\n\ndata: {"b": 2}\n\n')) == [
            {"a": 1}]
    # A genuinely malformed frame still raises honestly.
    try:
        asyncio.run(collect(b'data: {bad}\n\n'))
    except RuntimeError:
        pass
    else:  # pragma: no cover
        raise AssertionError("malformed frame must raise")


def test_fix38_plain_scrub_fast_path():
    import time

    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets
    from backend.undo_journal import scrub_payload
    from backend.workflows import _redact_for_history

    prose = "the quick brown fox jumps over the lazy dog " * 20000
    started = time.monotonic()
    assert scrub_payload({"a": prose}) == {"a": prose}
    assert _redact_for_history({"a": prose}) == {"a": prose}
    assert redact_secrets(prose) == prose
    assert redact_error_message(prose) == prose
    many = {f"k{i}": i for i in range(50000)}
    assert scrub_payload(many) == many
    assert _redact_for_history(many) == many
    assert time.monotonic() - started < 10
    # Anything naming a secret still takes the full scrub.
    assert SECRET not in scrub_payload(
        {"a": f"the password is {SECRET} today"})["a"]
    assert SECRET not in _redact_for_history(
        {"a": f"api_key={SECRET}"})["a"]
    assert scrub_payload(
        {"note": {"title": "hi"}, "password": SECRET}) == {
            "note": {"title": "hi"},
            "password": "[redacted — never journaled]"}
    assert _redact_for_history(
        {"note": {"title": "hi"}, "password": SECRET}) == {
            "note": {"title": "hi"}, "password": "[redacted]"}


def test_fix38_telling_time_spellings():
    from datetime import datetime

    from backend.night import default_run_after
    from backend.telling import quiet_window, validate_prefs

    # Every spelling is the same quiet time, stored HH:MM.
    for start, end in (("10pm", "7am"), ("10 pm", "7 am"),
                       ("22.00", "07.00"), ("22", "7"),
                       ("2200", "0700")):
        prefs = validate_prefs({"quiet_start": start,
                                "quiet_end": end})
        assert prefs["quiet_start"] == "22:00", start
        assert prefs["quiet_end"] == "07:00", end
        inside, ends = quiet_window(
            {"quiet_start": start, "quiet_end": end,
             "timezone": "UTC"},
            datetime(2026, 12, 19, 23, 0, tzinfo=UTC))
        assert inside is True, start
        assert ends == datetime(2026, 12, 20, 7, 0), start
        assert default_run_after(
            {"quiet_start": start, "quiet_end": end,
             "timezone": "UTC"},
            datetime(2026, 12, 19, 12, 0)) == datetime(
                2026, 12, 19, 22, 0), start
    prefs = validate_prefs({"quiet_start": "9:30pm",
                            "quiet_end": "6:30am"})
    assert prefs["quiet_start"] == "21:30"
    assert prefs["quiet_end"] == "06:30"
    # Equal times in mixed spellings are no quiet hours.
    noon = datetime(2026, 12, 19, 12, 0, tzinfo=UTC)
    equal = {"quiet_start": "10pm", "quiet_end": "22:00",
             "timezone": "UTC"}
    assert quiet_window(equal, noon) == (False, None)
    assert default_run_after(equal, noon.replace(tzinfo=None)) == \
        datetime(2026, 12, 19, 23, 0)
    # Corrupt spellings stay corrupt.
    for bad in ("22:00:00", "24:00", "23:60", "13pm", "junk"):
        try:
            validate_prefs({"quiet_start": bad,
                            "quiet_end": "07:00"})
        except ValueError:
            pass
        else:  # pragma: no cover
            raise AssertionError(f"{bad} must be refused")
