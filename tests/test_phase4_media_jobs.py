"""Phase 4 tests: media jobs as observable background work.

Jobs are created (202), run in the background, and polled to a
terminal state. Voice/image engines are mocked — the test proves the
job plumbing (creation, polling, RunStore mirror, failure capture),
not the engines themselves.
"""
from __future__ import annotations

import os
import time
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import sys

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from unittest.mock import MagicMock, patch


def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/phase4.db")
    reset_engine_for_testing()
    import asyncio

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client):
    creds = {"username": "phase4_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


def _poll(client, job_id, h, timeout=10.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        r = client.get(f"/api/media-jobs/{job_id}", headers=h)
        assert r.status_code == 200, r.text
        body = r.json()
        if body["status"] in ("succeeded", "failed"):
            return body
        time.sleep(0.2)
    raise AssertionError(f"job {job_id} did not finish in {timeout}s")


def test_media_jobs_tts_and_image_and_failure(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)

    # Unknown kind / missing inputs rejected synchronously.
    assert client.post("/api/media-jobs", json={"kind": "clone"}, headers=h).status_code == 422
    assert client.post("/api/media-jobs", json={"kind": "tts"}, headers=h).status_code == 422

    fake_att = MagicMock()
    fake_att.id = "aud123"
    fake_att.url = "/api/media/aud123"
    fake_att.mime_type = "audio/wav"
    fake_img = MagicMock()
    fake_img.model_dump.return_value = {"id": "img1", "url": "/api/media/img1"}

    with patch("backend.feature_flags.is_enabled", return_value=True), \
         patch("backend.voice.synthesize", return_value=(b"RIFFfake", "audio/wav")), \
         patch("backend.api_routes.media_routes.save_media_file", return_value=fake_att), \
         patch("backend.image_gen.generate_images", return_value=[fake_img]):
        r = client.post("/api/media-jobs", json={"kind": "tts", "text": "Hello world"}, headers=h)
        assert r.status_code == 202, r.text
        job = _poll(client, r.json()["id"], h)
        assert job["status"] == "succeeded"
        assert job["result"]["media_id"] == "aud123"

        r = client.post("/api/media-jobs", json={"kind": "image", "prompt": "a red cat"}, headers=h)
        assert r.status_code == 202, r.text
        job = _poll(client, r.json()["id"], h)
        assert job["status"] == "succeeded"
        assert job["result"]["images"][0]["id"] == "img1"

        # Engine failure is captured on the job, not a 500.
        with patch("backend.voice.synthesize", side_effect=RuntimeError("no engine")):
            r = client.post("/api/media-jobs", json={"kind": "dub", "text": "Hi"}, headers=h)
            job = _poll(client, r.json()["id"], h)
            assert job["status"] == "failed" and job["error"] == (
                "That media job could not finish. Your files were kept — "
                "try again, or choose a different file or model.")

    r = client.get("/api/media-jobs", headers=h)
    assert r.status_code == 200 and len(r.json()["jobs"]) == 3
    # Ownership: another user's job is not visible (404, not leak).
    # (Single-user design: a second register 403s, so this is proven
    # by the job's user_id filter in list; here just check 404 for
    # a nonexistent id.)
    assert client.get("/api/media-jobs/mj-doesnotexist", headers=h).status_code == 404


def test_media_uploads_and_generated_outputs_stay_private(tmp_path, monkeypatch):
    import asyncio
    import io
    import secrets
    import wave
    from base64 import b64decode, b64encode
    from types import SimpleNamespace

    from backend.api_routes.media_routes import save_media_file
    from backend.auth import _hash_password
    from backend.config import settings
    from backend.database import AsyncSessionLocal
    from backend.image_gen.engines import GeneratedImage
    from backend.models import User
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(settings, "FEATURE_IMAGE_GEN", True)
    monkeypatch.setattr("backend.feature_flags.is_enabled", lambda _name: True)
    client = _api_client(tmp_path, monkeypatch)
    owner_headers = _auth(client)

    credentials = {"username": "second_media_reader", "password": "MediaReader123!"}

    async def seed_reader():
        salt = secrets.token_hex(16)
        async with AsyncSessionLocal() as db:
            db.add(User(username=credentials["username"], password_salt=salt,
                        password_hash=_hash_password(credentials["password"], salt)))
            await db.commit()

    asyncio.run(seed_reader())
    reader = TestClient(client.app)
    login = reader.post("/api/auth/login", json=credentials)
    assert login.status_code == 200, login.text
    reader_headers = {
        "Authorization": f"Bearer {login.json()['access_token']}",
        "X-CSRF-Token": login.json()["csrf_token"],
    }

    recording = io.BytesIO()
    with wave.open(recording, "wb") as audio:
        audio.setparams((1, 2, 8000, 0, "NONE", ""))
        audio.writeframes(bytes(1600))
    samples = recording.getvalue()
    picture = b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jR7sAAAAASUVORK5CYII="
    )
    uploaded_audio = None
    for filename, data, mime in (
        ("voice.wav", samples, "audio/wav"),
        ("picture.png", picture, "image/png"),
    ):
        upload = client.post("/api/media/upload", headers=owner_headers, files={"file": (filename, data, mime)})
        assert upload.status_code == 200, upload.text
        attachment = upload.json()
        assert client.get(attachment["url"], headers=owner_headers).content == data
        assert reader.get(attachment["url"], headers=reader_headers).status_code == 404
        if mime == "audio/wav":
            uploaded_audio = attachment
    assert uploaded_audio is not None
    legacy = save_media_file(samples, "installation.wav", "audio/wav")
    # Phase 5 enforcement: a legacy (ownerless) sidecar is no
    # longer served on the unscoped bare URL to an unrelated
    # account — the allowance is the chat attachment route, a
    # media job's own audio (proven below), or a claim.
    assert reader.get(legacy.url, headers=reader_headers).status_code == 404

    read_calls = []

    def transcribe(data, filename):
        read_calls.append((data, filename))
        return "Fixture audio transcript"

    monkeypatch.setattr("backend.voice.transcribe", transcribe)
    monkeypatch.setattr("backend.voice.synthesize", lambda *_args: (samples, "audio/wav"))
    payload = {"kind": "transcribe", "media_id": uploaded_audio["id"]}
    for job_body in (
        payload,
        {**payload, "pipeline": {"stages": [{"name": "transcript", "action": "transcribe"}]}},
    ):
        job = client.post("/api/media-jobs", json=job_body, headers=owner_headers)
        assert job.status_code == 202, job.text
        assert _poll(client, job.json()["id"], owner_headers)["status"] == "succeeded"
        restricted = reader.post("/api/media-jobs", json=job_body, headers=reader_headers)
        assert restricted.status_code == 202, restricted.text
        rejected = _poll(reader, restricted.json()["id"], reader_headers)
        assert rejected["status"] == "failed" and rejected["error"] == (
            "That media job could not finish. Your files were kept — "
            "try again, or choose a different file or model.")
    assert read_calls == [(samples, "voice.wav"), (samples, "voice.wav")]

    # Phase 5 legacy-allowance: the owner's own transcribe job can
    # still use the legacy (ownerless) audio — the job belongs to
    # the caller, so _transcribe_job_audio loads it with an
    # explicit require_owner=False even though the bare URL above
    # no longer serves it.
    legacy_job = client.post("/api/media-jobs",
                             json={"kind": "transcribe", "media_id": legacy.id},
                             headers=owner_headers)
    assert legacy_job.status_code == 202, legacy_job.text
    assert _poll(client, legacy_job.json()["id"], owner_headers)["status"] == "succeeded"

    generated = client.post("/api/media-jobs", json={"kind": "tts", "text": "Fixture"}, headers=owner_headers)
    assert generated.status_code == 202, generated.text
    output = _poll(client, generated.json()["id"], owner_headers)
    assert output["status"] == "succeeded"
    assert client.get(output["result"]["url"], headers=owner_headers).content == samples
    assert reader.get(output["result"]["url"], headers=reader_headers).status_code == 404

    image = GeneratedImage(picture, "image/png")
    engine = SimpleNamespace(
        name="fixture-image",
        generate=lambda *_args, **_kwargs: [image],
        # P39 pre-claim check: vary must exist on the engine itself,
        # not only as the stubbed route function below.
        vary=lambda *_args, **_kwargs: [image])
    monkeypatch.setattr("backend.image_gen.service._get_engine", lambda: engine)
    monkeypatch.setattr("backend.api_routes.image_routes.vary", lambda *_args: ([image], "fixture"))
    outputs = []
    for path, body in (
        ("/api/image/generate", {"prompt": "Fixture image"}),
        ("/api/image/generate", {"prompt": "Fixture image with metadata", "metadata": True}),
        ("/api/image/vary", {"image_b64": b64encode(picture).decode()}),
    ):
        produced = client.post(path, json=body, headers=owner_headers)
        assert produced.status_code == 200, produced.text
        outputs.extend(produced.json()["images"])

    for job_body in (
        {"kind": "image", "prompt": "Image job"},
        {"kind": "image", "prompt": "Staged image job",
         "pipeline": {"stages": [{"name": "illustration", "action": "image"}]}},
    ):
        produced = client.post("/api/media-jobs", json=job_body, headers=owner_headers)
        assert produced.status_code == 202, produced.text
        result = _poll(client, produced.json()["id"], owner_headers)
        assert result["status"] == "succeeded", result
        payload = result["result"]
        if "pipeline" in job_body:
            payload = payload["stage_results"]["illustration"]
        outputs.extend(payload["images"])

    graph = client.post("/api/media/graph/run", headers=owner_headers, json={"graph": {
        "nodes": [{"id": "image", "type": "image_generate", "inputs": {"prompt": "Fixture graph image"}}],
        "links": [],
    }})
    assert graph.status_code == 200, graph.text
    outputs.extend(graph.json()["results"]["image"]["image"])
    assert len(outputs) == 6
    for attachment in outputs:
        owned = client.get(attachment["url"], headers=owner_headers)
        assert owned.status_code == 200 and owned.content == picture
        assert reader.get(attachment["url"], headers=reader_headers).status_code == 404
