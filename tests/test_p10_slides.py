"""P10-SLIDES: drag slide editor — deck model, persistence, export.

Provider-free: a deck is JSON in the existing owner-scoped ``slides``
artifact; old markdown decks still open (converted) and export.
"""
from __future__ import annotations

import io
import json
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import pytest  # noqa: E402


def _png_data_uri() -> str:
    # 1x1 PNG (conftest mocks PIL, so no Pillow in tests).
    return ("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8Xw8AAwMCAO+ip1sAAAAASUVORK5CYII=")


def _deck() -> dict:
    return {
        "sangam_slides": 1,
        "theme": "paper",
        "slides": [
            {"id": "s1", "layout": "title", "notes": "Welcome everyone", "blocks": [
                {"id": "b1", "kind": "text", "x": 8, "y": 30, "w": 84, "h": 22,
                 "text": "My talk", "size": 44, "bold": True, "align": "center"},
                {"id": "b2", "kind": "shape", "shape": "rect", "x": 40, "y": 58,
                 "w": 20, "h": 2, "fill": "#8A4B12"},
            ]},
            {"id": "s2", "layout": "title-points", "notes": "", "blocks": [
                {"id": "b3", "kind": "text", "x": 6, "y": 6, "w": 88, "h": 14,
                 "text": "Main idea", "size": 32, "bold": True},
                {"id": "b4", "kind": "text", "x": 6, "y": 24, "w": 55, "h": 60,
                 "text": "• Point one\n• Point two", "size": 20},
                {"id": "b5", "kind": "image", "x": 66, "y": 24, "w": 28, "h": 40,
                 "src": _png_data_uri(), "alt": "A small square"},
            ]},
        ],
    }


def test_deck_parse_normalise_and_reject():
    from backend.slide_deck import SlideDeckError, is_deck_content, parse_deck

    deck = parse_deck(json.dumps(_deck()))
    assert deck["theme"] == "paper" and len(deck["slides"]) == 2
    assert deck["slides"][0]["notes"] == "Welcome everyone"
    assert is_deck_content(json.dumps(_deck()))
    assert not is_deck_content("# Old markdown deck\n- point")
    # Out-of-range geometry is clamped, not stored raw.
    raw = _deck()
    raw["slides"][0]["blocks"][0]["x"] = 500
    assert parse_deck(json.dumps(raw))["slides"][0]["blocks"][0]["x"] <= 100
    for bad in (
        '{"sangam_slides": 1, "slides": []}',
        '{"sangam_slides": 1, "slides": [{"blocks": [{"kind": "video"}]}]}',
        '{"sangam_slides": 1, "slides": [{"blocks": [{"kind": "image",'
        ' "src": "javascript:alert(1)"}]}]}',
        '{"sangam_slides": 1, "slides": [{"blocks": [{"kind": "text",'
        ' "text": "x", "fill": "red;evil"}]}]}',
        '{"sangam_slides": 99, "slides": [{"blocks": []}]}',
    ):
        with pytest.raises(SlideDeckError):
            parse_deck(bad)


def test_markdown_deck_converts_and_roundtrips():
    from backend.slide_deck import deck_to_markdown, markdown_to_deck

    deck = markdown_to_deck("# One\n- a\n- b\n\n---\n\n# Two\n- c\n")
    assert len(deck["slides"]) == 2
    texts = [b.get("text", "") for s in deck["slides"] for b in s["blocks"]]
    assert any("One" in t for t in texts) and any("Point" not in t and "a" in t for t in texts)
    md = deck_to_markdown(parse_roundtrip := deck)
    assert "# One" in md and "- a" in md and "---" in md and "# Two" in md
    assert parse_roundtrip["slides"][0]["layout"]


def test_pptx_export_is_positioned_with_notes_and_image(real_pil):
    from backend.document_export import export_document
    from pptx import Presentation

    out = export_document("My talk", json.dumps(_deck()), "slides", "pptx")
    prs = Presentation(io.BytesIO(out.data))
    assert len(prs.slides._sldIdLst) == 2
    first = prs.slides[0]
    texts = [sh.text_frame.text for sh in first.shapes if sh.has_text_frame]
    assert "My talk" in texts
    title_shape = next(sh for sh in first.shapes
                       if sh.has_text_frame and sh.text_frame.text == "My talk")
    # x=8% of 13.33in slide width, roughly.
    assert abs(title_shape.left / 914400 - 1.07) < 0.15
    assert first.notes_slide.notes_text_frame.text == "Welcome everyone"
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    kinds = [sh.shape_type for sh in prs.slides[1].shapes]
    assert MSO_SHAPE_TYPE.PICTURE in kinds


def test_pdf_export_is_landscape_one_page_per_slide():
    from backend.document_export import export_document

    out = export_document("My talk", json.dumps(_deck()), "slides", "pdf")
    assert out.data.startswith(b"%PDF")
    assert out.data.count(b"/Type /Page") >= 2
    assert b"960 540" in out.data  # landscape slide page
    assert b"My talk" in out.data and b"Main idea" in out.data


def test_other_formats_and_old_markdown_still_export():
    from backend.document_export import DocumentExportError, export_document

    md = export_document("My talk", json.dumps(_deck()), "slides", "md")
    assert b"# My talk" in md.data and b"Point one" in md.data
    html = export_document("My talk", json.dumps(_deck()), "slides", "html")
    assert b"My talk" in html.data
    old = export_document("Talk", "# One\n- a\n\n---\n\n# Two\n- b\n", "slides", "pptx")
    assert old.data[:2] == b"PK"
    with pytest.raises(DocumentExportError):
        export_document("T", '{"sangam_slides": 1, "slides": []}', "slides", "pptx")


def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p10.db")
    reset_engine_for_testing()
    import asyncio

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _second_auth(client):
    """Registration closes after the first account; seed the second."""
    import asyncio
    import secrets

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User

    creds = {"username": "slide_other", "password": "StrongPass123!"}
    salt = secrets.token_hex(16)

    async def _seed():
        async with AsyncSessionLocal() as db:
            db.add(User(username=creds["username"], password_salt=salt,
                        password_hash=_hash_password(creds["password"], salt)))
            await db.commit()

    asyncio.run(_seed())
    data = client.post("/api/auth/login", json=creds).json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_deck_save_load_owner_scoped_and_validated(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    owner, other = _auth(client, "slide_owner"), _second_auth(client)
    created = client.post("/api/artifacts", headers=owner, json={
        "title": "My talk", "type": "slides", "content": json.dumps(_deck())})
    assert created.status_code == 201, created.text
    art_id = created.json()["id"]
    got = client.get(f"/api/artifacts/{art_id}", headers=owner)
    assert got.status_code == 200
    assert json.loads(got.json()["content"])["slides"][0]["notes"] == "Welcome everyone"
    # Another account cannot read, save over, or export it.
    assert client.get(f"/api/artifacts/{art_id}", headers=other).status_code == 404
    assert client.put(f"/api/artifacts/{art_id}", headers=other,
                      json={"content": "{}"}).status_code == 404
    assert client.post(f"/api/artifacts/{art_id}/export", headers=other,
                       json={"format": "pptx"}).status_code == 404
    # Invalid deck JSON is refused with a plain message, nothing saved.
    bad = client.put(f"/api/artifacts/{art_id}", headers=owner, json={
        "content": '{"sangam_slides": 1, "slides": []}', "expected_version": 1})
    assert bad.status_code == 422 and "slide" in bad.json()["detail"].lower()
    exported = client.post(f"/api/artifacts/{art_id}/export", headers=owner,
                           json={"format": "pdf"})
    assert exported.status_code == 200 and exported.content.startswith(b"%PDF")


def test_frontend_slide_editor_surface():
    js = _ROOT / "mainfiles/frontend/js/features/create"
    editor = (js / "slide_editor.js").read_text(encoding="utf-8")
    for needle in ("Add slide", "Duplicate slide", "Delete slide", "Speaker notes",
                   "Present", "Add text", "Add picture", "Add shape",
                   "draggable", "requestFullscreen"):
        assert needle in editor, needle
    hub = (js / "hub.js").read_text(encoding="utf-8")
    assert "slide_editor" in hub
