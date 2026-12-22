"""P16-CAPABILITY: local (no-AI) video/audio editing via system ffmpeg.

Trim/join/GIF/extract/mute/speed/shrink/poster + audio trim/join/
clean/even-volume/cut-silence/speed/volume-fade, as observable
media jobs. Real ffmpeg fixtures; skipped plainly when the binary
is absent, and the missing-binary path itself is tested.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.local_media_edit import (  # noqa: E402
    LocalEditError,
    capabilities,
    probe_media,
    run_operation,
    validate_operation,
)

_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None
needs_ffmpeg = pytest.mark.skipif(not _FFMPEG, reason="ffmpeg/ffprobe not installed")


def _make_video(path: Path, *, seconds=3, size="128x96", audio=True, color="red"):
    cmd = ["ffmpeg", "-v", "error", "-y",
           "-f", "lavfi", "-i", f"color=c={color}:s={size}:d={seconds}:r=15"]
    if audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:d={seconds}",
                "-shortest", "-c:a", "aac"]
    cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120, check=False)
    assert proc.returncode == 0, proc.stderr
    return path


def _make_wav(path: Path, *, seconds=2, freq=220, volume="0.2", pad_s=0):
    src = f"sine=frequency={freq}:d={seconds}"
    filt = f"volume={volume}"
    if pad_s:
        filt += f",adelay={int(pad_s * 1000)}:all=1,apad=pad_dur={pad_s}"
    proc = subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", src,
         "-af", filt, str(path)], capture_output=True, text=True, timeout=120, check=False)
    assert proc.returncode == 0, proc.stderr
    return path


# ------------------------------------------------------------- validation

def test_validate_operation_bounds_and_whitelist():
    assert validate_operation("video_trim", {"start_s": 1, "end_s": 2}, 1)["fast"] is False
    with pytest.raises(LocalEditError, match="That edit is not known here"):
        validate_operation("explode", {}, 1)
    with pytest.raises(LocalEditError, match="needs between 2 and 10"):
        validate_operation("video_join", {}, 1)
    with pytest.raises(LocalEditError, match="End must be after start"):
        validate_operation("audio_trim", {"start_s": 2, "end_s": 1}, 1)
    with pytest.raises(LocalEditError, match="not known here"):
        validate_operation("video_mute", {"filter": "evil"}, 1)
    with pytest.raises(LocalEditError, match="between 0.25 and 4"):
        validate_operation("audio_speed", {"speed": 99}, 1)
    with pytest.raises(LocalEditError, match="at most 60 seconds"):
        validate_operation("video_to_gif", {"start_s": 0, "end_s": 90}, 1)
    with pytest.raises(LocalEditError, match="Nothing to change"):
        validate_operation("audio_volume_fade", {}, 1)


def test_capabilities_degrade_plainly_without_ffmpeg(monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda _name: None)
    caps = capabilities()
    assert caps["available"] is False
    assert caps["needs_ai_or_key"] is False
    assert "not installed" in caps["note"]
    assert len(caps["operations"]) >= 12
    with pytest.raises(LocalEditError, match="not installed"):
        run_operation("video_mute", [Path("x.mp4")], Path("/tmp"))


# ------------------------------------------------------------------- ops

@needs_ffmpeg
def test_video_trim_accurate_and_fast(tmp_path):
    src = _make_video(tmp_path / "a.mp4")
    out = run_operation("video_trim", [src], tmp_path / "o",
                        {"start_s": 1, "end_s": 2})
    assert out["output"]["duration_s"] == pytest.approx(1.0, abs=0.35)
    assert out["mime_type"] == "video/mp4"
    fast = run_operation("video_trim", [src], tmp_path / "o2",
                         {"start_s": 1, "end_s": 2, "fast": True})
    assert fast["output"]["duration_s"] == pytest.approx(1.0, abs=0.5)
    assert "keyframe" in fast["note"]
    with pytest.raises(LocalEditError, match="past the end"):
        run_operation("video_trim", [src], tmp_path / "o3", {"start_s": 99})


@needs_ffmpeg
def test_video_join_mixed_sizes_and_missing_audio(tmp_path):
    a = _make_video(tmp_path / "a.mp4", seconds=2, size="128x96", audio=True)
    b = _make_video(tmp_path / "b.mp4", seconds=2, size="64x64",
                    audio=False, color="blue")
    out = run_operation("video_join", [a, b], tmp_path / "o", {})
    assert out["output"]["duration_s"] == pytest.approx(4.0, abs=0.5)
    assert (out["output"]["width"], out["output"]["height"]) == (128, 96)
    assert out["output"]["has_audio"] is True
    assert "silence" in out["note"]


@needs_ffmpeg
def test_video_gif_extract_mute_speed_shrink_poster(tmp_path):
    src = _make_video(tmp_path / "a.mp4", seconds=3, size="256x192")
    gif = run_operation("video_to_gif", [src], tmp_path / "o",
                        {"start_s": 0, "end_s": 1, "width": 128})
    assert gif["path"].read_bytes()[:6] in (b"GIF87a", b"GIF89a")
    snd = run_operation("video_extract_audio", [src], tmp_path / "o", {})
    assert snd["output"]["has_audio"] and not snd["output"]["has_video"]
    mute = run_operation("video_mute", [src], tmp_path / "o", {})
    assert mute["output"]["has_audio"] is False
    fast = run_operation("video_speed", [src], tmp_path / "o", {"speed": 2})
    assert fast["output"]["duration_s"] == pytest.approx(1.5, abs=0.4)
    small = run_operation("video_shrink", [src], tmp_path / "o",
                          {"max_height": 144})
    assert small["output"]["height"] == 144
    poster = run_operation("video_poster", [src], tmp_path / "o", {"at_s": 1})
    assert poster["path"].read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    silent = _make_video(tmp_path / "s.mp4", seconds=1, audio=False)
    with pytest.raises(LocalEditError, match="no sound track"):
        run_operation("video_extract_audio", [silent], tmp_path / "o", {})


@needs_ffmpeg
def test_audio_trim_join_clean_and_friends(tmp_path):
    voice = _make_wav(tmp_path / "v.wav", seconds=2)
    trim = run_operation("audio_trim", [voice], tmp_path / "o",
                         {"start_s": 0.5, "end_s": 1.5, "format": "wav"})
    assert trim["output"]["duration_s"] == pytest.approx(1.0, abs=0.2)
    joined = run_operation("audio_join", [voice, voice], tmp_path / "o",
                           {"gap_s": 0.5})
    assert joined["output"]["duration_s"] == pytest.approx(4.5, abs=0.3)
    for op, opts in [("audio_clean", {}), ("audio_even_volume", {}),
                     ("audio_speed", {"speed": 0.5}),
                     ("audio_volume_fade", {"volume_db": 6, "fade_in_s": 0.5,
                                            "fade_out_s": 0.5})]:
        out = run_operation(op, [voice], tmp_path / "o", opts)
        assert out["output"]["has_audio"], op
    clean = run_operation("audio_clean", [voice], tmp_path / "o", {})
    assert "not AI" in clean["note"]
    padded = _make_wav(tmp_path / "p.wav", seconds=1, pad_s=1)
    assert probe_media(padded)["duration_s"] == pytest.approx(3.0, abs=0.3)
    cut = run_operation("audio_cut_silence", [padded], tmp_path / "o", {})
    assert cut["output"]["duration_s"] < 2.0


@needs_ffmpeg
def test_wrong_kind_input_is_plain_error(tmp_path):
    voice = _make_wav(tmp_path / "v.wav", seconds=1)
    with pytest.raises(LocalEditError, match="no video picture"):
        run_operation("video_mute", [voice], tmp_path / "o", {})


# ------------------------------------------------------------------- API

def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/test.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    reset_engine_for_testing()
    import asyncio

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="p16_cap_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _upload(client, h, path: Path, mime: str):
    with path.open("rb") as fh:
        resp = client.post("/api/media/upload",
                           files={"file": (path.name, fh, mime)}, headers=h)
    assert resp.status_code == 200, resp.text
    return resp.json()["id"]


def _poll(client, job_id, h, timeout=30.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        body = client.get(f"/api/media-jobs/{job_id}", headers=h).json()
        if body["status"] in ("succeeded", "failed", "cancelled"):
            return body
        time.sleep(0.2)
    raise AssertionError(f"job {job_id} did not finish")


@needs_ffmpeg
def test_local_edit_job_end_to_end(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    caps = client.get("/api/media-edit/capabilities", headers=h)
    assert caps.status_code == 200 and caps.json()["available"] is True
    assert caps.json()["needs_ai_or_key"] is False

    video_id = _upload(client, h, _make_video(tmp_path / "clip.mp4"),
                       "video/mp4")
    resp = client.post("/api/media-jobs", json={
        "kind": "local_edit", "operation": "video_trim",
        "media_ids": [video_id],
        "edit_options": {"start_s": 1, "end_s": 2}}, headers=h)
    assert resp.status_code == 202, resp.text
    job = _poll(client, resp.json()["id"], h)
    assert job["status"] == "succeeded", job
    result = job["result"]
    assert result["mime_type"] == "video/mp4"
    assert result["ran_on"] == "this computer"
    assert "recipient" not in result  # local work has no engine recipient
    assert result["output"]["duration_s"] == pytest.approx(1.0, abs=0.35)
    media = client.get(result["url"], headers=h)
    assert media.status_code == 200 and len(media.content) > 0

    # Audio clean-up through the same job kind.
    wav_id = _upload(client, h, _make_wav(tmp_path / "voice.wav"), "audio/wav")
    resp = client.post("/api/media-jobs", json={
        "kind": "local_edit", "operation": "audio_clean",
        "media_ids": [wav_id], "edit_options": {}}, headers=h)
    assert resp.status_code == 202, resp.text
    job = _poll(client, resp.json()["id"], h)
    assert job["status"] == "succeeded", job
    assert "not AI" in job["result"]["note"]


@needs_ffmpeg
def test_local_edit_validation_and_ownership(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    video_id = _upload(client, h, _make_video(tmp_path / "clip.mp4", seconds=2),
                       "video/mp4")
    # Unknown operation / bad options / wrong kind / missing media: 422, no job.
    for payload in [
        {"kind": "local_edit", "operation": "explode", "media_ids": [video_id]},
        {"kind": "local_edit", "operation": "video_trim",
         "media_ids": [video_id], "edit_options": {"start_s": 2, "end_s": 1}},
        {"kind": "local_edit", "operation": "audio_clean",
         "media_ids": [video_id]},
        {"kind": "local_edit", "operation": "video_mute",
         "media_ids": ["000000000000"]},
        {"kind": "local_edit", "media_ids": [video_id]},
    ]:
        resp = client.post("/api/media-jobs", json=payload, headers=h)
        assert resp.status_code == 422, (payload, resp.text)
    # Another account cannot edit this account's media. Single-user
    # design: a second register 403s, so seed it directly (the
    # test_data_analysis pattern) and log in on its own client.
    import asyncio
    import secrets

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from fastapi.testclient import TestClient

    async def seed():
        salt = secrets.token_hex(16)
        async with AsyncSessionLocal() as db:
            db.add(User(username="p16_cap_other", password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()

    asyncio.run(seed())
    other_client = TestClient(client.app)
    login = other_client.post("/api/auth/login", json={
        "username": "p16_cap_other", "password": "StrongPass123!"})
    assert login.status_code == 200, login.text
    data = login.json()
    other = {"Authorization": f"Bearer {data['access_token']}",
             "X-CSRF-Token": data["csrf_token"]}
    resp = other_client.post("/api/media-jobs", json={
        "kind": "local_edit", "operation": "video_mute",
        "media_ids": [video_id]}, headers=other)
    assert resp.status_code == 422, resp.text


@needs_ffmpeg
def test_mov_upload_accepted_for_local_edit(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    mov = _make_video(tmp_path / "phone.mov", seconds=2)
    media_id = _upload(client, h, mov, "video/quicktime")
    resp = client.post("/api/media-jobs", json={
        "kind": "local_edit", "operation": "video_mute",
        "media_ids": [media_id]}, headers=h)
    assert resp.status_code == 202, resp.text
    job = _poll(client, resp.json()["id"], h)
    assert job["status"] == "succeeded", job
    assert job["result"]["output"]["has_audio"] is False
