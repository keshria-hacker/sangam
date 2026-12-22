"""P51B124-F media/image/audio plain re-probe deeper + docs.

Retry of blocked 123-F. Re-probed first at base 55aff7c1b:
media import/upload and kept voice notes already refused
damaged picture/audio/video plainly (P51B108-F/109-F/118-F
hold), and huge pictures were refused by pixel count. But a
recording sent only to be heard (voice typing, summarize,
detect-language, voice ask) got no content check — garbage
renamed .mp3, a picture renamed .mp3 and a .txt file all
reached the speech engine and answered with the engine
state, masking the damage; empty-sound containers (wav with
no sound, 36-byte mp4 with empty boxes, flac sync only,
ogg/webm header plus garbage) imported and kept with
success; a damaged or 144-megapixel avatar photo was kept
on magic bytes alone; an over-limit picture was decoded
whole before any size refusal; and the everyday photo
tools read a huge picture fully into memory before their
pixel refusal. Docs re-based to batches 1-123 / 55aff7c1b.
Tabs/journeys live results are in P51B124-F.md.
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

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

_JARGON = ("SECRETXYZ", "BytesIO", "cannot identify", "Pillow",
           "RIFF", "codec", "base64", "mime", "extension",
           "No STT engine", "not set up")


def _plain(message):
    assert message and message.endswith("."), message
    for word in _JARGON:
        assert word not in message, (word, message)
    return message


def _wav(frames=800) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(8000)
        wav.writeframes(b"\x00\x00" * frames)
    return buf.getvalue()


def _png(real_pil, size=(8, 8)) -> bytes:
    buf = io.BytesIO()
    real_pil.new("RGB", size, (255, 0, 0)).save(buf, format="PNG")
    return buf.getvalue()


def _box(kind: bytes, body: bytes = b"") -> bytes:
    return struct.pack(">I", 8 + len(body)) + kind + body


def _ebml(doctype: bytes, tail: bytes) -> bytes:
    def elem(elem_id: bytes, body: bytes) -> bytes:
        return elem_id + bytes([0x80 | len(body)]) + body
    header_body = (elem(b"\x42\x86", b"\x01")
                   + elem(b"\x42\x82", doctype)
                   + elem(b"\x42\x87", b"\x02"))
    header = b"\x1a\x45\xdf\xa3" + bytes([0x80 | len(header_body)]) \
        + header_body
    return header + tail


def _ogg(pages: int) -> bytes:
    def page(packet: bytes, seq: int) -> bytes:
        head = (b"OggS\x00\x02" + b"\x00" * 8 + struct.pack("<I", 1)
                + struct.pack("<I", seq) + b"\x00\x00\x00\x00"
                + bytes([1, len(packet)]))
        body = head + packet
        crc = 0
        for byte in body:
            crc ^= byte << 24
            for _ in range(8):
                crc = ((crc << 1) ^ 0x04C11DB7) & 0xFFFFFFFF \
                    if crc & 0x80000000 else (crc << 1) & 0xFFFFFFFF
        return body[:22] + struct.pack("<I", crc) + body[26:]
    out = page(b"\x01vorbis" + b"\x00" * 23, 0)
    if pages > 1:
        out += page(b"\x00" * 40, 1)
    return out


def test_empty_and_damaged_media_refused_unit(real_pil, monkeypatch):
    from backend.api_routes.image_routes import _decode_b64
    from backend.api_routes.media_routes import _av_damage_message
    from backend.chat_perfection import validate_avatar
    from backend.config import settings
    from backend.everyday import EverydayError, image_tool
    from fastapi import HTTPException

    # Empty-sound containers refused plainly, every kind.
    empty_mp4 = (_box(b"ftyp", b"isom\x00\x00\x00\x00isom")
                 + _box(b"moov") + _box(b"mdat"))
    zero_channel_wav = bytearray(_wav())
    zero_channel_wav[22:24] = b"\x00\x00"  # fmt channels = 0
    damaged = [
        (_wav(0), "wav"), (bytes(zero_channel_wav), "wav"),
        (empty_mp4, "mp4"), (empty_mp4, "mov"),
        (b"fLaC" + bytes([0x80]) + (34).to_bytes(3, "big")
         + b"\x00" * 34 + b"\xff\xf8", "flac"),
        (_ogg(1) + b"SECRETXYZ", "ogg"),
        (_ebml(b"webm", b"\x00"), "webm"),
        (_ebml(b"matroska", b"SECRETXYZ"), "mkv"),
        (b"SECRETXYZ garbage", "mp3"),
    ]
    for data, ext in damaged:
        message = _av_damage_message(data, ext)
        assert message is not None, ext
        _plain(message)
    # Real shapes still pass, unchanged.
    real_mp4 = (_box(b"ftyp", b"isom\x00\x00\x00\x00isom")
                + _box(b"mdat", b"\x00" * 32)
                + _box(b"moov", b"\x00" * 16))
    for data, ext in ((_wav(), "wav"), (real_mp4, "mp4"),
                      (_ogg(2), "ogg"),
                      (_ebml(b"webm", b"\x18\x53\x80\x67"
                             + b"\x00" * 32), "webm"),
                      (b"fLaC" + bytes([0x80])
                       + (34).to_bytes(3, "big") + b"\x00" * 34
                       + b"\xff\xf8" + b"\x00" * 60, "flac")):
        assert _av_damage_message(data, ext) is None, ext

    # Avatar: damaged and huge pictures refused, real kept.
    assert validate_avatar(_png(real_pil)) == ("png", "image/png")
    assert validate_avatar(
        b"\x89PNG\r\n\x1a\nSECRETXYZ garbage") is None
    assert validate_avatar(
        _png(real_pil, (11000, 10000))) is None  # 110 megapixels
    assert validate_avatar(b"<svg onload=alert(1)>") is None

    # Over-limit picture refused by size before decoding;
    # a real picture still decodes.
    monkeypatch.setattr(settings, "MAX_UPLOAD_SIZE_MB", 1)
    huge_b64 = base64.b64encode(b"\x00" * 2_000_000).decode()
    try:
        _decode_b64(huge_b64, "image_b64")
    except HTTPException as exc:
        assert exc.status_code == 422
        assert "too large (over 1 MB)" in _plain(exc.detail)
    else:  # pragma: no cover - over-limit picture accepted
        raise AssertionError("huge picture accepted")
    real = base64.b64encode(_png(real_pil)).decode()
    assert _decode_b64(real, "image_b64") == _png(real_pil)

    # Everyday photo tool: damaged and huge refused plainly,
    # a real photo still converts.
    for data in (b"SECRETXYZ garbage", _png(real_pil, (7000, 7000))):
        try:
            image_tool(data, "jpg")
        except EverydayError as exc:
            _plain(str(exc))
        else:  # pragma: no cover - damaged/huge photo accepted
            raise AssertionError("photo accepted")
    out, mime, _info = image_tool(_png(real_pil), "jpg")
    assert mime == "image/jpeg" and out.startswith(b"\xff\xd8")


def test_media_image_audio_api_plain_states(tmp_path, monkeypatch,
                                            real_pil):
    from backend.config import settings
    from backend.database import (
        Base,
        get_engine,
        reset_engine_for_testing,
    )
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p51b124f.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "up")
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    reset_engine_for_testing()
    app = create_app()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    client = TestClient(app, raise_server_exceptions=False)
    data = client.post(
        "/api/auth/register",
        json={"username": "p51b124f_user",
              "password": "StrongPass123!"}).json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}

    def refused(response, status=422):
        assert response.status_code == status, response.text
        _plain(response.json()["detail"])
        return response

    garbage = b"SECRETXYZ garbage not media"
    # A recording sent only to be heard is checked at the
    # door, before any engine state, on every surface.
    for path in ("/api/voice/stt", "/api/voice/summarize",
                 "/api/voice/detect-language", "/api/voice/ask"):
        for name, blob, mime in (
                ("n.mp3", garbage, "audio/mpeg"),
                ("n.mp3", _png(real_pil), "audio/mpeg"),
                ("n.wav", _wav(0), "audio/wav"),
                ("n.txt", garbage, "text/plain")):
            refused(client.post(
                path, headers=headers,
                files={"file": (name, blob, mime)}))
    # A real recording passes the door (engine state answers).
    heard = client.post(
        "/api/voice/stt", headers=headers,
        files={"file": ("n.wav", _wav(), "audio/wav")})
    assert heard.status_code in (200, 503), heard.text

    # Empty-sound media cannot be imported or kept.
    empty_mp4 = (_box(b"ftyp", b"isom\x00\x00\x00\x00isom")
                 + _box(b"moov") + _box(b"mdat"))
    for name, mime, blob in (("x.mp4", "video/mp4", empty_mp4),
                             ("x.wav", "audio/wav", _wav(0))):
        refused(client.post(
            "/api/media/import", headers=headers,
            json={"format": "sangam.media", "version": 1,
                  "attachment": {"filename": name,
                                 "mime_type": mime},
                  "data_b64": base64.b64encode(blob).decode()}))
    kept = client.post(
        "/api/media/import", headers=headers,
        json={"format": "sangam.media", "version": 1,
              "attachment": {"filename": "x.wav",
                             "mime_type": "audio/wav"},
              "data_b64": base64.b64encode(_wav()).decode()})
    assert kept.status_code == 201, kept.text
    refused(client.post(
        "/api/voice/notes", headers=headers,
        files={"file": ("n.wav", _wav(0), "audio/wav")}))

    # Avatar: damaged/huge refused, real photo kept.
    refused(client.post(
        "/api/user/profile/avatar", headers=headers,
        files={"file": ("a.png",
                        b"\x89PNG\r\n\x1a\nSECRETXYZ garbage",
                        "image/png")}))
    refused(client.post(
        "/api/user/profile/avatar", headers=headers,
        files={"file": ("a.png", _png(real_pil, (11000, 10000)),
                        "image/png")}))
    avatar = client.post(
        "/api/user/profile/avatar", headers=headers,
        files={"file": ("a.png", _png(real_pil), "image/png")})
    assert avatar.status_code == 200, avatar.text

    # Over-limit picture refused plainly by size.
    monkeypatch.setattr(settings, "MAX_UPLOAD_SIZE_MB", 1)
    refused(client.post(
        "/api/image/analyze", headers=headers,
        json={"image_b64": base64.b64encode(
            b"\x00" * 2_000_000).decode()}))
    refused(client.post(
        "/api/image/mask", headers=headers,
        json={"mask_b64": base64.b64encode(
            b"\x00" * 2_000_000).decode()}))


def test_docs_current_to_batch123():
    def read(rel):
        return (_ROOT / rel).read_text(encoding="utf-8")
    for rel in ("README.md", "docs/README.md",
                "docs/planning/HANDOVER.md", "ARCHITECTURE.md"):
        text = read(rel)
        assert "55aff7c1b" in text, rel
        assert "73f413649" in text, rel  # batch-122 seam, history
        assert "ea1e623db" in text, rel  # batch-121 seam, history
        assert "729" in text and "4 Partial" in text, rel
        assert "452,024" in text, rel
    assert "batches 1–123 merged" in read("README.md")
    assert "1,587" in read("README.md")
    assert "4,044 commits" in read("ARCHITECTURE.md")
    assert "2,976 B headroom" in read("ARCHITECTURE.md")
    index = read("docs/README.md")
    assert "1,122 tracked" in index and "1,102 tracked" in index
    assert "| `docs/planning/` | 1,011 |" in index
    assert "999 → 1,011" in index
    assert "983 → 991" in index
    links = read("docs/planning/ALL_GIVEN_LINKS.md")
    nums = [int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|",
                                       links, re.M)]
    assert nums == list(range(1, 123))
    assert "count stays 122" in links
    assert "55aff7c1b" in links
    assert "batches 19–125" in links
    rows = json.loads(read(
        "docs/planning/FEATURE_TRACEABILITY.json"))
    assert Counter(r["observed_status"] for r in rows) == {
        "Implemented": 729, "Partially implemented": 4}
