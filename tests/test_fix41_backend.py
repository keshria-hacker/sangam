"""FIX41-C hunt — backend/security/speed.

6 defect groups fixed:

1. PAT spend/fetch doors still open: eval-proposal A/B
   evaluate (baseline+candidate cases x model), podcast
   render (TTS per script line), gateway/status GET (probe
   with the stored gateway key), workflows/external/status
   GET (probe of the owner's graph server). Session-only.
2. Secret scrub leaked session/hash/fingerprint/device/
   vehicle labels (user_session, api_hash, face_hash,
   device_fingerprint, bare puk/imei/imsi, mac_address,
   vin_number, license_plate) in both mirrored text lists
   and the dict key checks (tray/undo/workflows).
3. Media export read the whole stored file into RAM before
   the 8 MiB cap (a multi-GB video beside its copy).
   Refused by stat size first; same 422.
4. Prompt-ide dataset hauled every annotation ever made
   (20k x 2,000-char notes = ~79 MB peak for 20 entries).
   Annotations scoped to the 200 listed runs, light columns.
5. Group-chat list shipped participants/personas whole
   (50 groups = 624 KB) for an id/title picker. Omitted;
   detail whole.
6. Benchmark list shipped the prompt whole (50 x 8,000 =
   410 KB) though no screen reads it there. Omitted.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tracemalloc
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


def test_pat_spend_fetch_doors_session_only():
    from backend.account_security import pat_allows

    for method, path in (
            ("POST", "/api/eval-suites/s1/proposals/p1/evaluate"),
            ("POST", "/api/podcasts/ep1/render"),
            ("GET", "/api/gateway/status"),
            ("GET", "/api/workflows/external/status")):
        for scopes in (["admin-lite"], ["chat"], ["read"], ["notify"]):
            assert not pat_allows(scopes, method, path), (scopes, path)
    # Neighbours unchanged: proposal/podcast reads, script
    # generation (single call), gateway aliases read,
    # ordinary admin-lite writes.
    assert pat_allows(["read"], "GET", "/api/eval-suites/s1/proposals")
    assert pat_allows(["read"], "GET", "/api/podcasts/ep1")
    assert pat_allows(["admin-lite"], "POST",
                      "/api/podcasts/ep1/script/generate")
    assert pat_allows(["read"], "GET", "/api/gateway/aliases")
    assert pat_allows(["admin-lite"], "POST", "/api/quick-notes")


def test_secret_scrub_session_hash_device_labels():
    from backend.agent_runtime.approval import _is_secret_key
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets
    from backend.undo_journal import scrub_payload
    from backend.workflows import scrub_for_export

    for label in ("user_session", "auth_session", "login_session",
                  "api_hash", "session_hash", "face_hash",
                  "voice_hash", "device_fingerprint",
                  "browser_fingerprint", "canvas_fingerprint",
                  "puk", "imei", "imsi", "mac_address",
                  "device_serial", "vin_number", "chassis_number",
                  "engine_number", "vehicle_number",
                  "license_plate"):
        text = f"{label}=abc123def456"
        assert "abc123def456" not in redact_secrets(text), label
        assert "abc123def456" not in redact_error_message(text), label
        assert _is_secret_key(label), label
        assert "abc123def456" not in json.dumps(
            scrub_payload({label: "abc123def456"})), label
        assert "abc123def456" not in json.dumps(
            scrub_for_export({label: "abc123def456"})), label
    for keep in ("order_id=abc123", "customer_id=abc123",
                 "account_id=abc123", "sort_key=abc123",
                 "cache_key=user:42", "order_number=123456",
                 "tracking_number=abc123def456"):
        assert redact_secrets(keep) == keep, keep
        assert redact_error_message(keep) == keep, keep
        assert not _is_secret_key(keep.split("=")[0]), keep


def test_media_export_refuses_by_size_before_read(tmp_path, monkeypatch):
    from fastapi import HTTPException

    from backend.api_routes import media_routes
    from backend.config import settings
    from backend.media_store import save_media_file

    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "up")
    att = save_media_file(b"x" * 1024, "big.mp4", "video/mp4",
                          owner_id="u1")
    stored = media_routes._stored_media_file(att)
    assert stored is not None
    with stored.open("wb") as fh:  # sparse 64 MiB, over the cap
        fh.seek(64 * 1024 * 1024 - 1)
        fh.write(b"x")
    user = SimpleNamespace(id="u1")
    tracemalloc.start()
    with pytest.raises(HTTPException) as exc:
        asyncio.run(media_routes.export_media(att.id, current_user=user))
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert exc.value.status_code == 422
    assert peak < 2 * 1024 * 1024, peak


def test_light_lists_dataset_groups_benchmarks():
    Session = _db()

    async def run():
        async with Session() as db:
            _user(db)
            from backend.model_fit_models import ModelBenchmark
            from backend.models import RunAnnotation, WorkbenchRun
            from backend.polish_models import GroupConversation

            parts = [{"name": f"p{j}", "model": "m",
                      "system_prompt": "x" * 2000} for j in range(6)]
            for i in range(50):
                db.add(GroupConversation(
                    id=f"g{i}", user_id="u1", title=f"g{i}",
                    participants_json=json.dumps(parts)))
                db.add(ModelBenchmark(
                    id=f"b{i}", user_id="u1", model_id="m",
                    prompt="p" * 8000, ttft_s=0.1, tokens=4,
                    duration_s=1.0, tok_per_s=4.0))
            for i in range(20):
                db.add(WorkbenchRun(
                    id=f"r{i}", user_id="u1", prompt_text="q" * 100,
                    results_json=json.dumps(
                        [{"model": "m", "output": "o" * 100}])))
            db.add(RunAnnotation(
                id="a-good", user_id="u1",
                target_type="workbench_run", target_id="r0",
                model="m", rating=1, note="keep me"))
            for i in range(20000):
                db.add(RunAnnotation(
                    id=f"a{i}", user_id="u1",
                    target_type="workbench_run",
                    target_id=f"old{i}", model="m", rating=1,
                    note="n" * 2000))
            await db.commit()
            user = SimpleNamespace(id="u1")

            from backend.api_routes.polish_routes import (
                get_group, list_groups)
            out = await list_groups(db=db, user=user)
            assert len(json.dumps(out).encode()) < 50_000
            assert all("participants" not in g
                       for g in out["group_chats"])
            detail = await get_group("g0", db=db, user=user)
            assert len(detail["participants"]) == 6

            from backend.api_routes.fit_routes import list_benchmarks
            out = await list_benchmarks(db=db, user=user)
            assert len(json.dumps(out).encode()) < 50_000
            assert all("prompt" not in b for b in out["benchmarks"])
            assert out["benchmarks"][0]["model_id"] == "m"

            from backend.api_routes.prompt_ide_routes import dataset_view
            kwargs = dict(rating=None, model=None, date_from=None,
                          date_to=None, db=db, current_user=user)
            await dataset_view(**kwargs)  # warm lazy imports
            tracemalloc.start()
            out = await dataset_view(**kwargs)
            peak = tracemalloc.get_traced_memory()[1]
            tracemalloc.stop()
            assert len(out["entries"]) == 20
            rated = [e for e in out["entries"] if e["rating"] == 1]
            assert len(rated) == 1 and rated[0]["note"] == "keep me"
            assert peak < 5 * 1024 * 1024, peak

    asyncio.run(run())
