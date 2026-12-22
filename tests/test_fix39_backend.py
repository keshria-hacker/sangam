"""FIX39-BACKEND: backend/Jarvis reliability+security regressions.

Group 1 (secret scrub parity): the *_no spelling of identity/
financial numbers, cvv/cvc codes, secret-question answer,
session-id value/cookie id, biometric identifiers, medical/
insurance/policy/imei/sim numbers, seed-phrase value,
license-key code, subscription key, password-hash value, a
bare passport label and psk rode through one or more scrubbers.
Group 2 (voice): set-public/update-software/apply-loan/
open-bank-account/handover/tip/offer-job/accept-job/
prescribe compounds were voice-approvable; clear spoken forms
decided nothing.
Group 3 (instant): "at five o'clock pm" saved due-less titled
with the clock, "at five thirty in the evening" refused whole,
"in three quarters of an hour" / "in 1/2 hour" saved due-less,
and the three-quarters / one-and-a-half timers fell through.
Group 4 (SSE): a terminal event with no data line did not end
the stream, message_stop/stream_end/close empty frames yielded
{}, a ping/heartbeat type with a timestamp yielded, a
keepalive "{ }" yielded, a terminal empty frame at EOF yielded
{}, and a bare DONE. terminator raised malformed-JSON.
Group 5 (destructive bash): reading cloud/kube/docker/gh
credentials or .netrc, deleting the remote default branch,
kubectl delete all/pv, pulumi destroy and cryptsetup luksErase
were allow-tier; whole-tree checkout/restore, stash clear/drop,
remote feature-branch delete and mirror push were allow-tier.
Group 6 (telling/night): "10 p.m."/"22h30"/"730am"/"22 : 00"
quiet times were refused/corrupt while "10pm" worked.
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


def test_fix39_scrub_parity_labels():
    from backend.agent_runtime.approval import _is_secret_key
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets
    from backend.undo_journal import scrub_payload
    from backend.workflows import _SECRET_KEY_RE, _redact_for_history

    labels = [
        "aadhaar_no", "pan_no", "ssn_no", "social_security_no",
        "bank_account_no", "account_no", "routing_no", "iban_no",
        "ration_card_no", "driving_licence_no",
        "medical_record_no", "insurance_no", "policy_no",
        "imei_no", "sim_no", "cvv_code", "cvc_code",
        "secret_question_answer", "session_id_value", "cookie_id",
        "fingerprint_id", "face_id_data", "iris_scan",
        "palm_print", "biometric_data", "health_id",
        "seed_phrase_value", "license_key_code",
        "subscription_key", "password_hash_value", "passport",
        "psk",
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
                 "author_value=42", "policy_id=42",
                 "insurance_type=health", "passport_type=regular",
                 "maiden_name=required"):
        assert redact_secrets(text) == text, text
        assert redact_error_message(text) == text, text
    # Undo bookkeeping stays readable (FIX38 pin, kept).
    assert not _is_secret_key("after_fingerprint")
    for label in ("sort_key", "cache_key", "status_code",
                  "account_id", "public_key", "policy_id"):
        assert not _is_secret_key(label), label
        assert not _SECRET_KEY_RE.search(label), label


def test_fix39_voice_sensitive_and_spoken():
    from backend.voice.session import is_sensitive_tool, parse_spoken_decision

    for tool in ("set_public", "update_software", "apply_loan",
                 "open_bank_account", "handover_account",
                 "tip_driver", "offer_job", "accept_job",
                 "prescribe_medicine"):
        assert is_sensitive_tool(tool), tool
    for tool in ("create_note", "read_file", "web_search",
                 "turn_on_light", "open_note", "pin_note",
                 "follow_user", "mute_user", "mark_read",
                 "set_timer", "play_music", "schedule_meeting",
                 "join_meeting", "schedule_interview",
                 "rate_driver", "cancel_delegation",
                 "cancel_night_item"):
        assert not is_sensitive_tool(tool), tool
    for text in ("do that please", "yes please do that",
                 "go for it please", "approved please",
                 "i approve it", "yes i approve", "yes confirm",
                 "confirmed go ahead", "bilkul karo",
                 "haan bilkul", "ji karo", "chalo karo",
                 "chalo kar do", "manzoor hai", "yes manzoor"):
        assert parse_spoken_decision(text) is True, text
    for text in ("dont do that", "no dont", "cancel please now",
                 "reject please now", "deny please now",
                 "no reject it", "i reject", "i deny",
                 "not approved", "band karo abhi",
                 "reject kar do", "nahi manzoor",
                 "permission nahi", "no permission"):
        assert parse_spoken_decision(text) is False, text
    for text in ("maybe yes", "yes but wait", "fine",
                 "alright", "yes no", "not sure", "hold on",
                 "sounds good"):
        assert parse_spoken_decision(text) is None, text


def test_fix39_instant_oclock_daypart_fraction():
    from backend.instant_commands import parse_instant_command as parse

    # O'clock with am/pm, both positions and tomorrow.
    assert parse("remind me at five o'clock pm to call")["due"] == {
        "kind": "next_at", "hour": 17, "minute": 0}
    assert parse("remind me to call at five o'clock pm")["due"] == {
        "kind": "next_at", "hour": 17, "minute": 0}
    assert parse("remind me at 5 o'clock pm to call")["due"] == {
        "kind": "next_at", "hour": 17, "minute": 0}
    assert parse(
        "remind me tomorrow at five o'clock pm to call")["due"] == {
        "kind": "day_at", "day": "tomorrow", "hour": 17,
        "minute": 0}
    # No am/pm stays ambiguous and refuses whole.
    assert parse("remind me at five o'clock to call") is None
    assert parse("remind me to call at five o'clock") is None
    # Word/digit clock in the morning/afternoon/evening.
    assert parse(
        "remind me at five thirty in the evening to call")["due"] == {
        "kind": "next_at", "hour": 17, "minute": 30}
    assert parse(
        "remind me to call at five thirty in the evening")["due"] == {
        "kind": "next_at", "hour": 17, "minute": 30}
    assert parse(
        "remind me at five forty five in the evening to call")[
        "due"] == {"kind": "next_at", "hour": 17, "minute": 45}
    assert parse(
        "remind me at five oh five in the morning to call")["due"] == {
        "kind": "next_at", "hour": 5, "minute": 5}
    assert parse("remind me at 5:30 in the evening to call")["due"] == {
        "kind": "next_at", "hour": 17, "minute": 30}
    assert parse(
        "remind me at twelve thirty in the afternoon to call")[
        "due"] == {"kind": "next_at", "hour": 12, "minute": 30}
    assert parse(
        "remind me tomorrow at five thirty in the evening to call")[
        "due"] == {"kind": "day_at", "day": "tomorrow",
                   "hour": 17, "minute": 30}
    # Three-quarters / fraction spans, both positions.
    assert parse("remind me in three quarters of an hour to call")[
        "due"] == {"kind": "in_minutes", "minutes": 45}
    assert parse("remind me in three quarter hour to call")["due"] == {
        "kind": "in_minutes", "minutes": 45}
    assert parse("remind me to call in three quarters of an hour")[
        "due"] == {"kind": "in_minutes", "minutes": 45}
    assert parse("remind me in 3/4 hour to call")["due"] == {
        "kind": "in_minutes", "minutes": 45}
    assert parse("remind me in 1/2 hour to call")["due"] == {
        "kind": "in_minutes", "minutes": 30}
    assert parse("remind me to call in 1/2 hour")["due"] == {
        "kind": "in_minutes", "minutes": 30}
    # Timers: three quarters and one-and-a-half.
    assert parse("set a timer for three quarters of an hour")[
        "timer_seconds"] == 2700
    assert parse("set a timer for three quarter hour")[
        "timer_seconds"] == 2700
    assert parse("set a timer for one and a half hours")[
        "timer_seconds"] == 5400
    # Plain titles stay titles.
    assert parse("remind me to call five thirty friends") == {
        "command": "reminder", "title": "call five thirty friends",
        "due": {"kind": "none"}}


def test_fix39_sse_terminal_no_data_and_ping_ts():
    import asyncio

    import httpx
    from backend.providers.base import iter_json_sse

    async def collect(body: bytes):
        response = httpx.Response(200, content=body)
        return [frame async for frame in iter_json_sse(response)]

    # Terminal event with no data line ends the stream.
    assert asyncio.run(collect(
        b'event: done\n\ndata: {"a": 1}\n\n')) == []
    assert asyncio.run(collect(
        b'data: {"a": 1}\n\nevent: complete\n\n'
        b'data: {"b": 2}\n\n')) == [{"a": 1}]
    assert asyncio.run(collect(
        b'event: finished\n\ndata: {"a": 1}\n\n')) == []
    # message_stop/stream_end/close empty frames end it too.
    assert asyncio.run(collect(
        b'data: {"a": 1}\n\nevent: message_stop\ndata: {}\n\n'
        b'data: {"b": 2}\n\n')) == [{"a": 1}]
    assert asyncio.run(collect(
        b'event: stream_end\ndata: {}\n\ndata: {"a": 1}\n\n')) == []
    assert asyncio.run(collect(
        b'event: close\ndata: { }\n\ndata: {"a": 1}\n\n')) == []
    # A real payload on a terminal event still yields.
    assert asyncio.run(collect(
        b'event: done\ndata: {"usage": 1}\n\n')) == [{"usage": 1}]
    # Ping/heartbeat type with only a timestamp is plumbing.
    assert asyncio.run(collect(
        b'data: {"type": "ping", "ts": 123}\n\n'
        b'data: {"a": 1}\n\n')) == [{"a": 1}]
    assert asyncio.run(collect(
        b'event: ping\ndata: {"type": "ping", "ts": 123}\n\n'
        b'data: {"a": 1}\n\n')) == [{"a": 1}]
    assert asyncio.run(collect(
        b'data: {"type": "heartbeat", "timestamp": 1}\n\n'
        b'data: {"a": 1}\n\n')) == [{"a": 1}]
    # Keepalive "{ }" (spaced empty object) is plumbing.
    assert asyncio.run(collect(
        b'event: keepalive\ndata: { }\n\ndata: {"a": 1}\n\n')) == [
            {"a": 1}]
    # Terminal empty frame at EOF yields no {} frame.
    assert asyncio.run(collect(
        b'data: {"a": 1}\n\nevent: done\ndata: {}')) == [{"a": 1}]
    # Bare DONE. / [DONE]. terminators end a good reply cleanly.
    assert asyncio.run(collect(
        b'data: {"a": 1}\n\ndata: DONE.\n\ndata: {"b": 2}\n\n')) == [
            {"a": 1}]
    assert asyncio.run(collect(
        b'data: [DONE].\n\ndata: {"a": 1}\n\n')) == []
    # A genuinely malformed frame still raises honestly.
    try:
        asyncio.run(collect(b'data: {bad}\n\n'))
    except RuntimeError:
        pass
    else:  # pragma: no cover
        raise AssertionError("malformed frame must raise")


def test_fix39_destructive_bash_tiers():
    from backend.run_guardrails import classify_shell_command as classify

    for cmd in (
            "cat ~/.aws/credentials", "cat ~/.netrc",
            "cat ~/.kube/config", "cat ~/.docker/config.json",
            "cat ~/.config/gh/hosts.yml", "cat /etc/gshadow",
            "head $HOME/.aws/credentials",
            "git push origin --delete main",
            "git push origin --delete refs/heads/master",
            "git push origin :main",
            # P51B101-G: FIX43 moved --mirror to block (it
            # force-pushes every ref); pinned there too.
            "git push --mirror origin",
            "kubectl delete all --all", "kubectl delete pv data",
            "pulumi destroy",
            "cryptsetup luksErase /dev/sda"):
        verdict = classify(cmd)
        assert verdict.tier == "block", (cmd, verdict)
    for cmd in (
            "git checkout -- .", "git restore .",
            "git stash clear", "git stash drop",
            "git push origin --delete feature"):
        verdict = classify(cmd)
        assert verdict.tier == "ask", (cmd, verdict)
    for cmd in (
            "cat /etc/passwd", "cat ~/.ssh/id_rsa.pub",
            "cat ~/.bashrc", "ls ~/.ssh",
            "git push origin feature", "git checkout feature",
            "git checkout -- file.txt", "git restore file.txt",
            "kubectl delete pod mypod", "rm -rf ./build"):
        verdict = classify(cmd)
        assert verdict.tier != "block", (cmd, verdict)
    assert classify("git push origin feature").tier == "allow"
    assert classify("git checkout feature").tier == "allow"
    assert classify("cat ~/.ssh/id_rsa.pub").tier == "allow"


def test_fix39_telling_time_spellings():
    from datetime import datetime

    from backend.night import default_run_after
    from backend.telling import quiet_window, validate_prefs

    # Every spelling is the same quiet time, stored HH:MM.
    for start, end in (("10 p.m.", "7 a.m."), ("10P.M.", "7A.M."),
                       ("22h", "7h"), ("22h00", "7h00"),
                       ("22 : 00", "07 : 00"),
                       ("1000pm", "700am")):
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
    prefs = validate_prefs({"quiet_start": "22h30",
                            "quiet_end": "730am"})
    assert prefs["quiet_start"] == "22:30"
    assert prefs["quiet_end"] == "07:30"
    prefs = validate_prefs({"quiet_start": "1230pm",
                            "quiet_end": "0700am"})
    assert prefs["quiet_start"] == "12:30"
    assert prefs["quiet_end"] == "07:00"
    # Corrupt spellings stay corrupt.
    for bad in ("22:00:00", "24:00", "23:60", "13pm", "junk",
                "25h", "22h60", "1360pm"):
        try:
            validate_prefs({"quiet_start": bad,
                            "quiet_end": "07:00"})
        except ValueError:
            pass
        else:  # pragma: no cover
            raise AssertionError(f"{bad} must be refused")
