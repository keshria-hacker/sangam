"""P51B109-F features/audio+video import plain states + docs.

Probed first at base 1a7f1dbab: media import checked only the
claimed name/type for audio/video, so plain text renamed
.mp3/.wav/.ogg/.m4a/.flac/.webm/.mp4/.mov/.mkv imported with
success (all 9), as did header-only truncated files; upload had
no audio/video content check of its own (libmagic only, absent
on plain Windows). Docs re-based to batches 1-108 / 1a7f1dbab.
Tabs/journeys live results are in P51B109-F.md.
"""
import asyncio
import base64
import io
import json
import os
import re
import struct
import sys
import wave
from collections import Counter
from pathlib import Path

import pytest
from fastapi import HTTPException

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

_GARBAGE = b"this is plain text, not media at all, renamed"
_KINDS = [("x.mp3", "audio/mpeg"), ("x.wav", "audio/wav"),
          ("x.ogg", "audio/ogg"), ("x.m4a", "audio/mp4"),
          ("x.flac", "audio/flac"), ("x.webm", "video/webm"),
          ("x.mp4", "video/mp4"), ("x.mov", "video/quicktime"),
          ("x.mkv", "video/x-matroska")]


def _wav() -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(8000)
        wav.writeframes(b"\x00\x00" * 800)
    return buf.getvalue()


def _mp3() -> bytes:
    # One complete MPEG1 Layer III frame: 128 kbps, 44.1 kHz.
    frame = b"\xff\xfb\x90\x00" + b"\x00" * 413
    assert len(frame) == 417
    return frame * 4


def _ogg() -> bytes:
    def page(packet: bytes, seq: int) -> bytes:
        segments = bytes([len(packet)])
        head = (b"OggS\x00\x02" + b"\x00" * 8 + struct.pack("<I", 1)
                + struct.pack("<I", seq) + b"\x00\x00\x00\x00"
                + bytes([1]) + segments)
        body = head + packet
        crc = 0
        for byte in body:
            crc ^= byte << 24
            for _ in range(8):
                crc = ((crc << 1) ^ 0x04C11DB7) & 0xFFFFFFFF \
                    if crc & 0x80000000 else (crc << 1) & 0xFFFFFFFF
        return body[:22] + struct.pack("<I", crc) + body[26:]
    return page(b"\x01vorbis" + b"\x00" * 23, 0) + page(b"\x00" * 40, 1)


def _flac() -> bytes:
    streaminfo = bytes([0x80]) + (34).to_bytes(3, "big") + b"\x00" * 34
    return b"fLaC" + streaminfo + b"\xff\xf8" + b"\x00" * 60


def _bmff(brand: bytes) -> bytes:
    def box(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", 8 + len(body)) + kind + body
    return (box(b"ftyp", brand + b"\x00\x00\x00\x00" + brand)
            + box(b"mdat", b"\x00" * 32) + box(b"moov", b"\x00" * 16))


def _ebml(doctype: bytes) -> bytes:
    def elem(elem_id: bytes, body: bytes) -> bytes:
        return elem_id + bytes([0x80 | len(body)]) + body
    header_body = (elem(b"\x42\x86", b"\x01")
                   + elem(b"\x42\x82", doctype)
                   + elem(b"\x42\x87", b"\x02"))
    header = b"\x1a\x45\xdf\xa3" + bytes([0x80 | len(header_body)]) \
        + header_body
    return header + b"\x18\x53\x80\x67" + b"\x00" * 32


_REAL = {"mp3": _mp3, "wav": _wav, "ogg": _ogg, "flac": _flac,
         "m4a": lambda: _bmff(b"M4A "), "mp4": lambda: _bmff(b"isom"),
         "mov": lambda: _bmff(b"qt  "),
         "mkv": lambda: _ebml(b"matroska"),
         "webm": lambda: _ebml(b"webm")}


def _import(attachment, data: bytes):
    from backend.api_routes.media_routes import MediaImportIn, import_media

    class _User:
        id = "p51b109f-user"
    return asyncio.run(import_media(
        MediaImportIn(format="sangam.media", version=1,
                      attachment=attachment,
                      data_b64=base64.b64encode(data).decode()),
        current_user=_User()))


def test_av_import_garbage_and_truncated_plain(tmp_path, monkeypatch):
    from backend.config import settings
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    for filename, mime in _KINDS:
        with pytest.raises(HTTPException) as exc:
            _import({"filename": filename, "mime_type": mime}, _GARBAGE)
        detail = exc.value.detail
        assert "does not look like the" in detail, (filename, detail)
        assert "Nothing was imported" in detail
        for jargon in ("mime", "extension", "base64", "codec"):
            assert jargon not in detail
    truncated = [
        ("y.mp4", "video/mp4", b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 8),
        ("y.wav", "audio/wav", b"RIFF\x24\x00\x00\x00WAVEfmt "),
        ("y.mp3", "audio/mpeg", b"ID3\x03\x00\x00\x00\x00\x00\x00"),
        ("y.flac", "audio/flac", b"fLaC" + b"\x00" * 10),
        ("y.mkv", "video/x-matroska", b"\x1a\x45\xdf\xa3\x84\x42\x82"),
        ("y.ogg", "audio/ogg", b"OggS\x00" + b"\x00" * 30),
        # Cross-kind: a real wav renamed .mp3, webm renamed .mkv.
        ("y.mp3", "audio/mpeg", _wav()),
        ("y.mkv", "video/x-matroska", _ebml(b"webm")),
    ]
    for filename, mime, data in truncated:
        with pytest.raises(HTTPException) as exc:
            _import({"filename": filename, "mime_type": mime}, data)
        assert "Nothing was imported" in exc.value.detail, filename
    # Real-shaped files of every kind still import.
    for filename, mime in _KINDS:
        ext = filename.rsplit(".", 1)[-1]
        made = _import({"filename": filename, "mime_type": mime},
                       _REAL[ext]())
        assert made["size_bytes"] > 0, filename


def test_av_upload_and_import_api_plain(tmp_path, monkeypatch):
    import backend.models  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p51b109f.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path / "up"))
    reset_engine_for_testing()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    client = TestClient(create_app())
    creds = {"username": "p51b109f_user", "password": "StrongPass123!"}
    data = client.post("/api/auth/register", json=creds).json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}

    bad_import = client.post("/api/media/import", headers=headers, json={
        "format": "sangam.media", "version": 1,
        "attachment": {"filename": "x.mp4", "mime_type": "video/mp4"},
        "data_b64": base64.b64encode(_GARBAGE).decode()})
    assert bad_import.status_code == 422
    assert "does not look like the video kind" in \
        bad_import.json()["detail"]
    assert "Nothing was imported" in bad_import.json()["detail"]

    bad_upload = client.post(
        "/api/media/upload", headers=headers,
        files={"file": ("x.mp3", _GARBAGE, "audio/mpeg")})
    assert bad_upload.status_code == 415, bad_upload.text
    assert "does not look like the audio kind" in \
        bad_upload.json()["detail"]

    good_upload = client.post(
        "/api/media/upload", headers=headers,
        files={"file": ("x.wav", _wav(), "audio/wav")})
    assert good_upload.status_code == 200, good_upload.text
    assert good_upload.json()["kind"] == "audio"


def test_docs_current_to_batch108():
    def read(rel):
        return (_ROOT / rel).read_text(encoding="utf-8")
    for rel in ("README.md", "docs/README.md",
                "docs/planning/HANDOVER.md", "ARCHITECTURE.md"):
        text = read(rel)
        assert "1a7f1dbab" in text, rel
        assert "d3372a47f" in text, rel  # batch-107 seam, as history
        assert "729" in text and "4 Partial" in text, rel
    assert "batches 1–108 merged" in read("README.md")
    assert "1,517" in read("README.md")
    assert "3,882 commits" in read("ARCHITECTURE.md")
    assert "450,245" in read("ARCHITECTURE.md")
    index = read("docs/README.md")
    assert "1,029 tracked" in index and "1,024 tracked" in index
    assert "| `docs/planning/` | 1,016 |" in index
    assert "913 → 918" in index
    assert "908 → 913" in index
    links = read("docs/planning/ALL_GIVEN_LINKS.md")
    nums = [int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|",
                                       links, re.M)]
    assert nums == list(range(1, 123))
    assert "count stays 122" in links
    assert "1a7f1dbab" in links
    assert "batches 19–126" in links
    rows = json.loads(read(
        "docs/planning/FEATURE_TRACEABILITY.json"))
    assert Counter(r["observed_status"] for r in rows) == {
        "Implemented": 729, "Partially implemented": 4}
