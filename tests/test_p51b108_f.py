"""P51B108-F features/media+image plain states + docs + tabs/journeys.

Probed first at base d3372a47f: media import answered in
"data_b64 is not valid base64" / "mime_type does not match"
jargon, echoed the asked-for extension, conflated empty with
too large, and imported a damaged picture (header bytes only)
with success where upload refuses it; media export said
"Media file missing"; image ops decoded "!!!" to empty bytes
(validate=False) and failed later, and a whitespace-only
inpaint/outpaint/image-prompt prompt passed the blank check.
Docs re-based to batches 1-107 / d3372a47f / 1,024 MD.
Tabs/journeys live results are in P51B108-F.md.
"""
import asyncio
import base64
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

import pytest
from fastapi import HTTPException

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _png_b64():
    return ("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8"
            "/x8AAwMCAO+aK1sAAAAASUVORK5CYII=")


def _import(attachment, data_b64):
    from backend.api_routes.media_routes import MediaImportIn, import_media

    class _User:
        id = "p51b108f-user"
    return asyncio.run(import_media(
        MediaImportIn(format="sangam.media", version=1,
                      attachment=attachment, data_b64=data_b64),
        current_user=_User()))


def test_media_import_plain_states_no_jargon_no_echo(tmp_path, monkeypatch, real_pil):
    from backend.config import settings
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    png = _png_b64()
    cases = [
        ({"filename": "x." + "y" * 5000, "mime_type": "image/png"},
         png, "cannot be imported here"),
        ({"filename": "x.exe", "mime_type": "application/octet-stream"},
         png, "cannot be imported here"),
        ({"filename": "x.png", "mime_type": "image/png"},
         "!!!not-base64!!!", "could not be read"),
        ({"filename": "x.png", "mime_type": "text/plain"},
         png, "does not match the file it carries"),
        ({"filename": "x.png", "mime_type": "image/png"},
         base64.b64encode(b"hello").decode(),
         "does not look like the picture kind"),
        # Damaged picture: header bytes only. Upload refuses
        # this; import used to succeed with it.
        ({"filename": "x.png", "mime_type": "image/png"},
         base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"\x00" * 50).decode(),
         "damaged and cannot be opened"),
    ]
    for attachment, data, words in cases:
        with pytest.raises(HTTPException) as exc:
            _import(attachment, data)
        detail = exc.value.detail
        assert words in detail, detail
        assert "Nothing was imported" in detail
        for jargon in ("data_b64", "base64", "mime_type", "extension"):
            assert jargon not in detail
        assert "y" * 50 not in detail
    # A real picture still imports.
    made = _import({"filename": "x.png", "mime_type": "image/png"}, png)
    assert made["kind"] == "image" and made["size_bytes"] > 0


def test_image_decode_plain_states():
    from backend.api_routes.image_routes import _decode_b64
    for value, field, words in [
            (None, "image_b64", "Choose an image first"),
            ("", "image_b64", "Choose an image first"),
            ("   ", "mask_b64", "Choose a mask picture first"),
            ("!!!", "image_b64", "could not be read"),
            ("####", "other_b64", "could not be read"),
            ("aGVsbG8", "references_b64", "could not be read")]:
        with pytest.raises(HTTPException) as exc:
            _decode_b64(value, field)
        assert words in exc.value.detail
        assert "base64" not in exc.value.detail
        assert field not in exc.value.detail
    # Real and whitespace-wrapped encodings still decode.
    assert _decode_b64(base64.b64encode(b"tiny").decode(),
                       "image_b64") == b"tiny"
    wrapped = base64.encodebytes(b"tiny" * 40).decode()
    assert _decode_b64(wrapped, "image_b64") == b"tiny" * 40


def test_media_image_api_plain_states(tmp_path, monkeypatch, real_pil):
    import backend.models  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p51b108f.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path / "up"))
    reset_engine_for_testing()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    client = TestClient(create_app())
    creds = {"username": "p51b108f_user", "password": "StrongPass123!"}
    data = client.post("/api/auth/register", json=creds).json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}

    bad = client.post("/api/media/import", headers=headers, json={
        "format": "sangam.media", "version": 1,
        "attachment": {"filename": "x.png", "mime_type": "image/png"},
        "data_b64": "!!!not-base64!!!"})
    assert bad.status_code == 422
    assert "could not be read" in bad.json()["detail"]
    assert "base64" not in bad.json()["detail"]

    made = client.post("/api/media/import", headers=headers, json={
        "format": "sangam.media", "version": 1,
        "attachment": {"filename": "x.png", "mime_type": "image/png"},
        "data_b64": _png_b64()})
    assert made.status_code == 201, made.text
    exported = client.get(f"/api/media/{made.json()['id']}/export",
                          headers=headers)
    assert exported.status_code == 200, exported.text
    assert exported.json()["format"] == "sangam.media"

    missing = client.get("/api/media/abcdef012345/export",
                         headers=headers)
    assert missing.status_code == 404
    assert "was not found" in missing.json()["detail"]

    # Whitespace prompt is blank, said before any engine check;
    # unreadable picture is plain, never empty-bytes downstream.
    for path, body, words in [
            ("/api/image/inpaint",
             {"image_b64": _png_b64(), "prompt": "   "},
             "Describe what to fill in first"),
            ("/api/image/outpaint",
             {"image_b64": _png_b64(), "prompt": "  "},
             "Describe what to add around it first"),
            ("/api/image/image-prompt",
             {"image_b64": _png_b64(), "prompt": " "},
             "Describe the image first"),
            ("/api/image/compare",
             {"image_b64": "!!!", "other_b64": _png_b64()},
             "could not be read"),
            ("/api/image/mask", {"mask_b64": "!!!"},
             "mask picture could not be read")]:
        resp = client.post(path, headers=headers, json=body)
        assert resp.status_code == 422, (path, resp.text)
        assert words in resp.json()["detail"], (path, resp.text)
        assert "base64" not in resp.json()["detail"]


def test_docs_current_to_batch107():
    def read(rel):
        return (_ROOT / rel).read_text(encoding="utf-8")
    for rel in ("README.md", "docs/README.md",
                "docs/planning/HANDOVER.md", "ARCHITECTURE.md"):
        text = read(rel)
        assert "d3372a47f" in text, rel
        assert "2224be789" in text, rel  # batch-106 seam
        assert "729" in text and "4 Partial" in text, rel
    assert "batches 1–107 merged" in read("README.md")
    assert "1,513" in read("README.md")
    assert "3,872 commits" in read("ARCHITECTURE.md")
    assert "449,081" in read("ARCHITECTURE.md")
    index = read("docs/README.md")
    assert "1,024 tracked" in index and "1,019 tracked" in index
    assert "| `docs/planning/` | 913 |" in index
    assert "908 → 913" in index
    assert "903 → 908" in index
    links = read("docs/planning/ALL_GIVEN_LINKS.md")
    nums = [int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|",
                                       links, re.M)]
    assert nums == list(range(1, 123))
    assert "count stays 122" in links
    assert "d3372a47f" in links
    assert "batches 19–107" in links
    rows = json.loads(read(
        "docs/planning/FEATURE_TRACEABILITY.json"))
    assert Counter(r["observed_status"] for r in rows) == {
        "Implemented": 729, "Partially implemented": 4}
