"""FIX42-C hunt — backend/security/reliability.

6 defect groups fixed:

1. PAT doors still open: chunked TTS (~200 engine calls),
   and media-job shapes — motion (scene-code subprocess),
   audiobook (200 chapters span-by-span TTS), pipeline
   (50 engine stages), video/music (provider spend plus a
   caller-chosen provider_base_url paired with the server
   env key). Session-only on create and retry; single-call
   kinds unchanged.
2. Secret scrub parity: *_credentials compounds, credential
   *_hash, *_value suffixes and identity compounds rode
   through both text lists while the dict scrubbers knew
   them; cert_pem/private_pem rode through workflows.
3. Wrong-shape 500s: dub segments/turns (bool/NaN/inf
   timings, non-text text/speaker/turns) and audiobook
   chapters (non-text title/text) crashed instead of a
   plain 422 diagnostic.
4. Voice: tap-only compounds (clone_voice, generate_video,
   issue_invoice, verify_kyc, ...) were voice-approvable;
   clear Hinglish spoken decisions decided nothing.
5. Telling: quiet-time noon/midnight/o'clock spellings were
   refused/corrupt; repeat_count was a lost-update race.
6. Undo night requeue was read-check-write (same item twice,
   cap with one slot left); now a conditional claim, with
   the cap refusal rolling the claim back.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))
if str(_ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(_ROOT / "tests"))

from test_fix36_perf import _db, _user  # noqa: E402

_PAT = SimpleNamespace(
    headers={"authorization": "Bearer sg_pat_testtoken123"})


def test_pat_media_shapes_and_chunked_tts_session_only():
    from fastapi import BackgroundTasks, HTTPException

    from backend.account_security import pat_allows
    from backend.api_routes.media_jobs_routes import (
        MediaJobIn, create_media_job, retry_media_job)

    for scopes in (["admin-lite"], ["chat"], ["read"]):
        assert not pat_allows(scopes, "POST", "/api/voice/tts/chunked")
    assert pat_allows(["admin-lite"], "POST", "/api/voice/tts")

    user = SimpleNamespace(id="u1")
    blocked = [
        MediaJobIn(kind="motion", scene_code="x = 1"),
        MediaJobIn(kind="audiobook", text="hello world"),
        MediaJobIn(kind="video", prompt="a cat",
                   provider_base_url="https://example.invalid"),
        MediaJobIn(kind="music", prompt="a song"),
        MediaJobIn(kind="tts", text="hi",
                   pipeline={"stages": [{"name": "a",
                                          "action": "tts"}]}),
        MediaJobIn(kind="fetch_url", url="https://example.invalid/x"),
    ]
    for payload in blocked:
        with pytest.raises(HTTPException) as exc:
            asyncio.run(create_media_job(
                payload, BackgroundTasks(), _PAT, db=None, user=user))
        assert exc.value.status_code == 403, payload.kind
    # Neighbour unchanged: a single-call kind reaches its own
    # validation (422 for missing text), not the PAT guard.
    with pytest.raises(HTTPException) as exc:
        asyncio.run(create_media_job(
            MediaJobIn(kind="tts"), BackgroundTasks(), _PAT,
            db=None, user=user))
    assert exc.value.status_code == 422

    Session = _db()

    async def run():
        async with Session() as db:
            _user(db)
            from backend.models import MediaJob

            for kind, inp in (
                    ("motion", {}), ("audiobook", {}),
                    ("video", {"provider_base_url":
                               "https://example.invalid"}),
                    ("tts", {"pipeline": {"stages": []}})):
                db.add(MediaJob(id=f"mj-{kind}", user_id="u1",
                                kind=kind, status="failed",
                                input_json=json.dumps(inp)))
            db.add(MediaJob(id="mj-plain", user_id="u1", kind="tts",
                            status="failed",
                            input_json=json.dumps({"text": "hi"})))
            await db.commit()
            for kind in ("motion", "audiobook", "video", "tts"):
                with pytest.raises(HTTPException) as exc:
                    await retry_media_job(
                        f"mj-{kind}", BackgroundTasks(),
                        request=_PAT, db=db, user=user)
                assert exc.value.status_code == 403, kind
            out = await retry_media_job(
                "mj-plain", BackgroundTasks(), request=_PAT,
                db=db, user=user)
            assert out["kind"] == "tts" and out["id"] != "mj-plain"

    asyncio.run(run())


def test_secret_scrub_credentials_hash_value_identity():
    from backend.agent_runtime.approval import _is_secret_key
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets
    from backend.undo_journal import scrub_payload
    from backend.workflows import scrub_for_export

    for label in ("database_credentials", "smtp_credentials",
                  "wifi_credentials", "credentials_value",
                  "api_credentials_value", "otp_hash", "totp_hash",
                  "token_hash", "token_hash_value", "pin_hash",
                  "session_cookie_value", "csrf_value", "jwt_value",
                  "signature_value", "pin_code_value",
                  "aadhaar_card_number", "pan_card_number",
                  "voter_card_number", "green_card_number",
                  "social_security_card",
                  "national_insurance_number",
                  "insurance_policy_number", "card_expiry_date",
                  "bank_ifsc_code", "passport_expiry",
                  "passport_number_value", "account_number_value",
                  "license_number_value", "date_of_birth_value",
                  "cert_pem", "private_pem"):
        text = f"{label}=abc123def456"
        assert "abc123def456" not in redact_secrets(text), label
        assert "abc123def456" not in redact_error_message(text), label
        assert _is_secret_key(label), label
        assert "abc123def456" not in json.dumps(
            scrub_payload({label: "abc123def456"})), label
        assert "abc123def456" not in json.dumps(
            scrub_for_export({label: "abc123def456"})), label
    for keep in ("order_number=123456", "tracking_number=abc123",
                 "customer_id=abc123", "employee_id=abc123",
                 "content_hash=abc123def456",
                 "file_hash=abc123def456", "sort_key=abc123",
                 "cache_key=user:42"):
        assert redact_secrets(keep) == keep, keep
        assert redact_error_message(keep) == keep, keep


def test_dub_audiobook_wrong_shape_plain_422():
    from fastapi import HTTPException

    from backend.api_routes.media_pipeline_routes import (
        AudiobookIn, DubIn, audiobook_endpoint, true_dub)

    user = SimpleNamespace(id="u1")
    bad_dubs = [
        DubIn(segments=[{"start": True, "end": 2, "text": "hi"}]),
        DubIn(segments=[{"start": float("nan"), "end": 2,
                         "text": "hi"}]),
        DubIn(segments=[{"start": 0, "end": float("inf"),
                         "text": "hi"}]),
        DubIn(segments=[{"start": 0, "end": 1, "text": 123}]),
        DubIn(segments=[{"start": 0, "end": 1, "text": "hi",
                         "speaker": 123}]),
        DubIn(segments=[{"start": 0, "end": 1, "text": "hi"}],
              turns=[{"speaker": 123, "start": "x"}]),
    ]
    for payload in bad_dubs:
        with pytest.raises(HTTPException) as exc:
            asyncio.run(true_dub(payload, user=user))
        assert exc.value.status_code == 422, payload
    good = asyncio.run(true_dub(
        DubIn(segments=[{"start": 0, "end": 1, "text": "hi"}],
              turns=[{"speaker": "Asha", "start": 0, "end": 1}]),
        user=user))
    assert good["segments"][0]["speaker"] == "Asha"

    for chapters in ([{"title": 123, "text": "hi"}],
                     [{"title": "One", "text": 456}]):
        with pytest.raises(HTTPException) as exc:
            asyncio.run(audiobook_endpoint(
                AudiobookIn(chapters=chapters), user=user))
        assert exc.value.status_code == 422, chapters
    plan = asyncio.run(audiobook_endpoint(
        AudiobookIn(chapters=[{"title": "One", "text": "Hello."}]),
        user=user))
    assert plan["chapters"][0]["title"] == "One"


def test_voice_tap_only_compounds_and_hinglish_decisions():
    from backend.voice.session import (
        is_sensitive_tool, parse_spoken_decision)

    for tool in ("verify_kyc", "submit_kyc", "clone_voice",
                 "train_voice", "record_voice", "generate_video",
                 "render_video", "update_package", "fill_form",
                 "make_reservation", "rent_house",
                 "notarize_document", "file_patent",
                 "issue_invoice", "request_money", "set_budget",
                 "change_limit", "raise_limit", "update_phone",
                 "verify_phone", "make_moderator",
                 "report_content", "hide_content", "sync_files",
                 "sync_calendar", "import_calendar"):
        assert is_sensitive_tool(tool), tool
    for tool in ("join_meeting", "leave_meeting", "read_file",
                 "write_file", "edit_file", "open_browser",
                 "add_to_cart", "add_calendar_event",
                 "create_note", "web_search"):
        assert not is_sensitive_tool(tool), tool

    for phrase in ("yes do that please", "haan theek hai",
                   "bilkul theek hai", "yes kar do",
                   "please kar do", "kar do na",
                   "yes please karo", "sure karo", "allow karo",
                   "approve karo", "confirm karo",
                   "yes confirm karo"):
        assert parse_spoken_decision(phrase) is True, phrase
    for phrase in ("no mat karo", "cancel karo",
                   "band kar do please", "ruk jao na",
                   "mat karo na", "reject karo", "deny karo"):
        assert parse_spoken_decision(phrase) is False, phrase
    for phrase in ("yes no", "no yes", "yes wait", "hold on yes",
                   "haan nahi", "maybe yes"):
        assert parse_spoken_decision(phrase) is None, phrase


def test_telling_quiet_spellings_and_atomic_repeat():
    from backend.telling import parse_quiet_time, tell, validate_prefs

    assert parse_quiet_time("noon") == time(12, 0)
    assert parse_quiet_time("12 noon") == time(12, 0)
    assert parse_quiet_time("midnight") == time(0, 0)
    assert parse_quiet_time("12 midnight") == time(0, 0)
    assert parse_quiet_time("10 o'clock") == time(10, 0)
    assert parse_quiet_time("10 oclock pm") == time(22, 0)
    assert parse_quiet_time("22h30min") == time(22, 30)
    assert parse_quiet_time("22:00 hrs") == time(22, 0)
    assert parse_quiet_time("7am.") == time(7, 0)
    assert parse_quiet_time("13 o'clock") is None
    assert parse_quiet_time("25 o'clock pm") is None
    prefs = validate_prefs({"quiet_start": "10 oclock pm",
                            "quiet_end": "7am."})
    assert prefs["quiet_start"] == "22:00"
    assert prefs["quiet_end"] == "07:00"

    Session = _db()

    async def run():
        async with Session() as db:
            _user(db)
            await db.commit()
            event, created, _ = await tell(
                db, user_id="u1", source="job", importance="info",
                title="Done", dedupe_key="job:1")
            assert created and event.repeat_count == 1
            await db.commit()
            again, created, _ = await tell(
                db, user_id="u1", source="job", importance="info",
                title="Done", dedupe_key="job:1")
            assert not created
            assert again.repeat_count == 2
            await db.commit()

    asyncio.run(run())


def test_undo_night_requeue_claim_and_cap_rollback():
    Session = _db()

    async def run():
        async with Session() as db:
            _user(db)
            from backend.night import save_prefs as save_night
            from backend.night_models import NightItem
            from backend.undo_journal import (
                UndoError, journal_add, undo_entry)

            future = datetime.now(UTC).replace(tzinfo=None) \
                + timedelta(hours=6)
            db.add(NightItem(id="n-queued", user_id="u1",
                             kind="briefing", title="Queued",
                             status="queued", night_date="2026-12-20",
                             run_after=future))
            db.add(NightItem(id="n-cancelled", user_id="u1",
                             kind="briefing", title="Cancelled",
                             status="cancelled",
                             night_date="2026-12-20",
                             run_after=future))
            await db.commit()
            entry = await journal_add(
                db, "u1", action="cancel_night", surface="night",
                label="Cancelled", inverse_kind="night_requeue",
                payload={"item_id": "n-cancelled"})
            await db.commit()
            # Cap of 1 with one already queued: refusal must
            # roll the conditional claim back to cancelled.
            await save_night(db, "u1", {"max_items_per_night": 1})
            with pytest.raises(UndoError):
                await undo_entry(db, "u1", entry.id)
            item = await db.get(NightItem, "n-cancelled")
            await db.refresh(item)
            assert item.status == "cancelled"
            # Room again: the same entry now requeues exactly once.
            await save_night(db, "u1", {"max_items_per_night": 6})
            result = await undo_entry(db, "u1", entry.id)
            assert result["ok"]
            item = await db.get(NightItem, "n-cancelled")
            await db.refresh(item)
            assert item.status == "queued"

    asyncio.run(run())
