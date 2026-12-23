"""OPT-7 (files + surfaces polish): regression tests.

Covers D-OPT7-1 (image upload + rendered view endpoint, helpful 415),
D-OPT7-2 (rename + move), D-OPT7-3 (content search), D-OPT7-7
(analytics 204 honesty). The frontend label/theme/notifications
changes are verified by the Playwright probes in
~/workspace/sangam-optimise/opt7/ (probe-browser-after.py); the model
dropdown fix is frontend-only and covered there too.
"""
from __future__ import annotations

import asyncio
import base64
import os
import secrets
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def _api_client(tmp_path, monkeypatch):
    import backend.api_routes.files_routes  # noqa: F401 — registers handlers
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.feature_flags import reset_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/opt7.db")
    reset_engine_for_testing()
    reset_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth_headers(client, username="opt7_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _second_client(client, username):
    """Second account on its own TestClient (own cookie jar) over the same
    app — the test_legacy_phase2_files_claim.py precedent: registration
    only creates the first account, so seed the user directly in the DB,
    then log in."""
    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from fastapi.testclient import TestClient

    async def _seed():
        async with AsyncSessionLocal() as db:
            salt = secrets.token_hex(16)
            db.add(User(username=username, password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()

    asyncio.run(_seed())
    other = TestClient(client.app)
    other.__enter__()
    r = other.post("/api/auth/login",
                   json={"username": username, "password": "StrongPass123!"})
    assert r.status_code == 200, r.text
    data = r.json()
    return other, {"Authorization": f"Bearer {data['access_token']}",
                   "X-CSRF-Token": data["csrf_token"]}


def _upload(client, headers, name, content, mime):
    r = client.post("/api/files", headers=headers,
                    files={"file": (name, content, mime)})
    assert r.status_code == 200, r.text
    return r.json()


def _make_pdf_bytes():
    import io

    from pypdf import PdfWriter

    w = PdfWriter()
    w.add_blank_page(200, 200)
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


def test_png_upload_accepted_and_viewable(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    with client:
        h = _auth_headers(client)
        body = _upload(client, h, "img.png", PNG_1X1, "image/png")
        assert body["extension"] == "png"
        # No OCR text is stored for an image without OCR: the preview is
        # empty (not a "[OCR not available…]" placeholder) and the
        # rendered view is the image itself.
        preview = client.get(f"/api/files/{body['file_id']}/preview", headers=h)
        assert preview.status_code == 200, preview.text
        assert preview.json()["preview"] is None
        view = client.get(f"/api/files/{body['file_id']}/view", headers=h)
        assert view.status_code == 200, view.text
        assert view.headers["content-type"].startswith("image/png")
        assert "inline" in view.headers["content-disposition"]
        assert view.content == PNG_1X1


def test_pdf_view_inline_and_txt_view_rejected(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    with client:
        h = _auth_headers(client)
        pdf = _upload(client, h, "real.pdf", _make_pdf_bytes(), "application/pdf")
        view = client.get(f"/api/files/{pdf['file_id']}/view", headers=h)
        assert view.status_code == 200, view.text
        assert view.headers["content-type"].startswith("application/pdf")
        assert "inline" in view.headers["content-disposition"]
        assert view.content[:4] == b"%PDF"

        txt = _upload(client, h, "notes.txt", b"hello", "text/plain")
        view = client.get(f"/api/files/{txt['file_id']}/view", headers=h)
        assert view.status_code == 400, view.text
        assert "No rendered view" in view.json()["detail"]

        missing = client.get("/api/files/000000000000/view", headers=h)
        assert missing.status_code == 404, missing.text


def test_zip_rejected_with_helpful_message(tmp_path, monkeypatch):
    import io
    import zipfile

    client = _api_client(tmp_path, monkeypatch)
    with client:
        h = _auth_headers(client)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("a.txt", "hello")
        r = client.post("/api/files", headers=h,
                        files={"file": ("a.zip", buf.getvalue(), "application/zip")})
        assert r.status_code == 415, r.text
        detail = r.json()["detail"]
        assert "That file type is not supported here" in detail
        assert ".png" not in detail  # the accepted types are named
        assert "not supported" in detail


def test_files_content_search(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    with client:
        h = _auth_headers(client)
        body = _upload(client, h, "notes.txt",
                       b"tealquokka widgets are the finest widgets.\n", "text/plain")
        by_content = client.get("/api/files", headers=h, params={"q": "tealquokka"})
        assert by_content.status_code == 200, by_content.text
        assert [f["id"] for f in by_content.json()["files"]] == [body["file_id"]]
        by_name = client.get("/api/files", headers=h, params={"q": "notes.txt"})
        assert [f["id"] for f in by_name.json()["files"]] == [body["file_id"]]
        by_neither = client.get("/api/files", headers=h, params={"q": "quasiflobber"})
        assert by_neither.json()["files"] == []


def test_rename_keeps_extension_and_disk_file(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    with client:
        h = _auth_headers(client)
        body = _upload(client, h, "notes.txt", b"hello", "text/plain")
        fid = body["file_id"]
        renamed = client.patch(f"/api/files/{fid}", headers=h, json={"filename": "renamed.txt"})
        assert renamed.status_code == 200, renamed.text
        assert renamed.json()["filename"] == "renamed.txt"
        assert renamed.json()["extension"] == "txt"
        # The original bytes are still downloadable under the new name:
        # the disk file was renamed, not orphaned.
        dl = client.get(f"/api/files/{fid}/download", headers=h)
        assert dl.status_code == 200, dl.text
        assert dl.content == b"hello"
        listed = client.get("/api/files", headers=h).json()["files"]
        assert [f["filename"] for f in listed] == ["renamed.txt"]

        wrong_ext = client.patch(f"/api/files/{fid}", headers=h, json={"filename": "renamed.md"})
        assert wrong_ext.status_code == 400, wrong_ext.text
        assert ".txt" in wrong_ext.json()["detail"]
        missing = client.patch("/api/files/000000000000", headers=h, json={"filename": "x.txt"})
        assert missing.status_code == 404, missing.text


def test_rename_wrong_owner_404(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    with client:
        h = _auth_headers(client)
        body = _upload(client, h, "notes.txt", b"hello", "text/plain")
        other, h_bob = _second_client(client, "opt7_bob")
        r = other.patch(f"/api/files/{body['file_id']}", headers=h_bob,
                        json={"filename": "stolen.txt"})
        assert r.status_code == 404, r.text
        # The owner's name is untouched.
        listed = client.get("/api/files", headers=h).json()["files"]
        assert listed[0]["filename"] == "notes.txt"


def test_move_between_projects(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    with client:
        h = _auth_headers(client)
        body = _upload(client, h, "notes.txt", b"hello", "text/plain")
        fid = body["file_id"]
        p1 = client.post("/api/projects", headers=h, json={"name": "p-one"}).json()["id"]
        p2 = client.post("/api/projects", headers=h, json={"name": "p-two"}).json()["id"]

        moved = client.post(f"/api/files/{fid}/move", headers=h, json={"project_id": p1})
        assert moved.status_code == 200, moved.text
        assert moved.json() == {"file_id": fid, "project_id": p1}
        assert [f["id"] for f in client.get("/api/files", headers=h, params={"project_id": p1}).json()["files"]] == [fid]

        moved = client.post(f"/api/files/{fid}/move", headers=h, json={"project_id": p2})
        assert moved.status_code == 200, moved.text
        assert client.get("/api/files", headers=h, params={"project_id": p1}).json()["files"] == []
        assert [f["id"] for f in client.get("/api/files", headers=h, params={"project_id": p2}).json()["files"]] == [fid]

        moved = client.post(f"/api/files/{fid}/move", headers=h, json={"project_id": None})
        assert moved.status_code == 200, moved.text
        assert moved.json() == {"file_id": fid, "project_id": None}
        assert client.get("/api/files", headers=h, params={"project_id": p2}).json()["files"] == []

        assert client.post(f"/api/files/{fid}/move", headers=h,
                           json={"project_id": "000000000000"}).status_code == 404
        other, h_bob = _second_client(client, "opt7_bob")
        assert other.post(f"/api/files/{fid}/move", headers=h_bob,
                          json={"project_id": p1}).status_code == 404


def test_chat_stream_not_opted_in_is_honest(tmp_path, monkeypatch):
    from backend.config import settings

    monkeypatch.setattr(settings, "FEATURE_ANALYTICS", True)
    client = _api_client(tmp_path, monkeypatch)
    with client:
        h = _auth_headers(client)
        path = "/api/analytics/chat-stream"
        sample = {"missing_events": 0, "render_updates": 3, "slow_render_updates": 1}
        # Not opted in: the sample is NOT stored, and the response says so
        # instead of implying "recorded" with a 204.
        r = client.post(path, headers=h, json=sample)
        assert r.status_code == 200, r.text
        assert r.json() == {
            "recorded": False, "reason": "not_opted_in",
            "detail": "Usage analytics are not opted in for this account. "
                      "Turn on Usage analytics in Settings to record stream samples.",
        }
        stats = client.get("/api/analytics/stats", headers=h, params={"days": 1}).json()
        # Chat-stream samples are not counted in total_events (that counts
        # usage events); they surface in stream_health instead.
        assert stats["stream_health"]["render_updates"] == 0
        assert stats["stream_health"]["numbered_streams"] == 0

        # Opted in: the same sample is stored, 204 as before.
        assert client.put("/api/user/settings", headers=h,
                          json={"settings": {"analyticsOptIn": True}}).status_code == 200
        r = client.post(path, headers=h, json=sample)
        assert r.status_code == 204, r.text
        stats = client.get("/api/analytics/stats", headers=h, params={"days": 1}).json()
        assert stats["stream_health"]["render_updates"] == 3
        assert stats["stream_health"]["numbered_streams"] == 1
