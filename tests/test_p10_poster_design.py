"""P10-DESIGN: canvas/poster design-by-hand (no AI needed).

A poster is a `poster` artifact whose content is the design JSON
(canvas size, background, ordered layers). These tests pin the
validator/normaliser, the standalone SVG + Pillow PNG exporters, the
owner-scoped save/load/export API, and the agent tool seam — all
provider-free.
"""
from __future__ import annotations

import base64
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

# 1x1 red PNG.
_RED_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAQAAAAECAIAAAAmkwkpAAAAEElEQVR4nGP8z4AATAxEcQ"
    "Az0QEHOoQ+uAAAAABJRU5ErkJggg=="
)


def sample_design(**overrides):
    design = {
        "version": 1,
        "width": 1080,
        "height": 1350,
        "background": "#F3EDE0",
        "layers": [
            {"id": "band", "type": "shape", "shape": "rect", "name": "Band",
             "x": 0, "y": 0, "w": 1080, "h": 220, "fill": "#8A4B12"},
            {"id": "title", "type": "text", "name": "Title",
             "x": 80, "y": 320, "w": 920, "h": 260,
             "text": "Spring fair\nAll are welcome", "font": "display",
             "font_size": 96, "bold": True, "align": "center",
             "color": "#262019"},
            {"id": "dot", "type": "shape", "shape": "ellipse", "name": "Dot",
             "x": 490, "y": 700, "w": 100, "h": 100, "fill": "#B3541E",
             "rotation": 30, "opacity": 0.9},
        ],
    }
    design.update(overrides)
    return design


# ------------------------------------------------------------------ model

def test_presets_cover_poster_and_social_sizes():
    from backend.poster_design import POSTER_PRESETS

    by_id = {p["id"]: p for p in POSTER_PRESETS}
    assert by_id["instagram-square"]["width"] == 1080
    assert by_id["instagram-portrait"]["height"] == 1350
    assert by_id["story"]["height"] == 1920
    assert by_id["a4-poster"]["width"] < by_id["a4-poster"]["height"]
    assert all(p["label"] for p in POSTER_PRESETS)


def test_validate_normalises_and_drops_unknown_keys():
    from backend.poster_design import validate_poster_design

    raw = sample_design()
    raw["layers"][0]["fill"] = "#8a4b12"
    raw["layers"][0]["onclick"] = "evil()"
    raw["surprise"] = True
    design = validate_poster_design(raw)
    assert design["width"] == 1080 and design["background"] == "#F3EDE0"
    assert design["layers"][0]["fill"] == "#8A4B12"
    assert "onclick" not in design["layers"][0]
    assert "surprise" not in design
    # Defaults are filled so the editor/exporters never guess.
    assert design["layers"][1]["rotation"] == 0
    assert design["layers"][1]["opacity"] == 1
    assert design["layers"][1]["hidden"] is False


def test_validate_rejects_bad_designs():
    from backend.poster_design import PosterDesignError, validate_poster_design

    bad = [
        "not a dict",
        sample_design(width=10),
        sample_design(width=99999),
        sample_design(background="red"),
        sample_design(background="url(evil)"),
        sample_design(layers=[{"id": "x", "type": "video"}]),
        sample_design(layers=[{"id": "x", "type": "text", "text": "hi",
                               "font": "comic-sans", "x": 0, "y": 0,
                               "w": 100, "h": 50}]),
        sample_design(layers=[{"id": "x", "type": "image",
                               "source": {"kind": "url",
                                          "url": "https://evil.example/x.png"},
                               "x": 0, "y": 0, "w": 100, "h": 50}]),
        sample_design(layers=[{"id": "x", "type": "image",
                               "source": {"kind": "artwork",
                                          "artwork_id": "../../etc/passwd"},
                               "x": 0, "y": 0, "w": 100, "h": 50}]),
        sample_design(layers=[{"id": "x", "type": "shape", "shape": "rect",
                               "x": 0, "y": 0, "w": -5, "h": 50}]),
        sample_design(layers=[{"id": "dup", "type": "shape", "shape": "rect",
                               "x": 0, "y": 0, "w": 10, "h": 10},
                              {"id": "dup", "type": "shape", "shape": "rect",
                               "x": 0, "y": 0, "w": 10, "h": 10}]),
    ]
    for design in bad:
        with pytest.raises(PosterDesignError):
            validate_poster_design(design)


def test_canonical_content_round_trips():
    from backend.poster_design import (
        canonical_poster_content,
        parse_poster_content,
    )

    content = canonical_poster_content(json.dumps(sample_design()))
    design = parse_poster_content(content)
    assert design["layers"][1]["text"].startswith("Spring fair")
    assert canonical_poster_content(content) == content
    from backend.poster_design import PosterDesignError

    with pytest.raises(PosterDesignError):
        parse_poster_content("{not json")
    with pytest.raises(PosterDesignError):
        parse_poster_content("")


# ----------------------------------------------------------------- export

def test_svg_export_is_standalone_and_escaped():
    from backend.poster_design import export_poster_svg, validate_poster_design

    design = validate_poster_design(sample_design())
    design["layers"][1]["text"] = "Fish & <Chips>"
    svg = export_poster_svg(design)
    assert svg.startswith('<?xml version="1.0"')
    assert 'viewBox="0 0 1080 1350"' in svg
    assert "Fish &amp; &lt;Chips&gt;" in svg
    assert "<Chips>" not in svg
    assert 'fill="#F3EDE0"' in svg  # background
    assert "rotate(30" in svg  # layer rotation honoured
    assert "http://" not in svg.replace("http://www.w3.org/2000/svg", "")
    # RAE-I: text layers clip via a same-document url(#clip-...)
    # like image layers already did; external refs stay banned.
    assert "url(http" not in svg and "<script" not in svg


def test_svg_transparent_background_and_hidden_layers():
    from backend.poster_design import export_poster_svg, validate_poster_design

    raw = sample_design(background=None)
    raw["layers"][2]["hidden"] = True
    svg = export_poster_svg(validate_poster_design(raw))
    assert 'fill="#F3EDE0"' not in svg
    assert "<ellipse" not in svg


def test_svg_embeds_resolved_image_as_data_uri():
    from backend.poster_design import export_poster_svg, validate_poster_design

    raw = sample_design(layers=[{
        "id": "pic", "type": "image", "name": "Photo",
        "x": 10, "y": 10, "w": 200, "h": 100,
        "source": {"kind": "file", "file_id": "abc123abc123"},
    }])
    svg = export_poster_svg(
        validate_poster_design(raw),
        resolve_image=lambda _layer: (_RED_PNG, "image/png"))
    assert "data:image/png;base64," in svg
    from backend.poster_design import PosterDesignError

    with pytest.raises(PosterDesignError):
        export_poster_svg(validate_poster_design(raw),
                          resolve_image=lambda _layer: None)


def test_png_export_size_pixels_and_scale(real_pil):
    from backend.poster_design import render_poster_png, validate_poster_design

    design = validate_poster_design(sample_design())
    png = render_poster_png(design)
    assert png.startswith(b"\x89PNG")
    img = real_pil.open(io.BytesIO(png))
    assert img.size == (1080, 1350)
    assert img.convert("RGB").getpixel((540, 100)) == (0x8A, 0x4B, 0x12)
    assert img.convert("RGB").getpixel((40, 1300)) == (0xF3, 0xED, 0xE0)
    img2 = real_pil.open(io.BytesIO(render_poster_png(design, scale=2)))
    assert img2.size == (2160, 2700)
    from backend.poster_design import PosterDesignError

    # P11-DESIGN: 3x is a real export scale now; 4x stays refused.
    with pytest.raises(PosterDesignError):
        render_poster_png(design, scale=4)


def test_png_export_draws_image_and_text_layers(real_pil):
    from backend.poster_design import render_poster_png, validate_poster_design

    raw = sample_design(width=400, height=300, layers=[
        {"id": "pic", "type": "image", "name": "Photo",
         "x": 0, "y": 0, "w": 200, "h": 300, "fit": "fill",
         "source": {"kind": "data",
                    "data_url": "data:image/png;base64,"
                                + base64.b64encode(_RED_PNG).decode()}},
        {"id": "t", "type": "text", "name": "Words",
         "x": 220, "y": 20, "w": 160, "h": 100, "text": "Hello poster",
         "font_size": 40, "color": "#262019"},
    ])
    img = real_pil.open(io.BytesIO(
        render_poster_png(validate_poster_design(raw)))).convert("RGB")
    assert img.getpixel((100, 150))[0] > 200  # red image half
    # Text ink exists somewhere in the right half.
    right = img.crop((220, 20, 380, 120))
    assert min(right.convert("L").getdata()) < 100


# -------------------------------------------------------------------- API

def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path / 'poster.db'}")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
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
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _second_auth(client, username):
    """Second account, seeded directly (registration closes after the
    first account) — the test_document_artifact_capability pattern."""
    import asyncio
    import secrets

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from fastapi.testclient import TestClient

    creds = {"username": username, "password": "StrongPass123!"}

    async def seed():
        salt = secrets.token_hex(16)
        async with AsyncSessionLocal() as db:
            db.add(User(username=username, password_salt=salt,
                        password_hash=_hash_password(creds["password"], salt)))
            await db.commit()

    asyncio.run(seed())
    reader = TestClient(client.app)
    login = reader.post("/api/auth/login", json=creds)
    assert login.status_code == 200, login.text
    data = login.json()
    return reader, {"Authorization": f"Bearer {data['access_token']}",
                    "X-CSRF-Token": data["csrf_token"]}


def test_poster_artifact_save_load_update_owner_scoped(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "poster_owner")
    content = json.dumps(sample_design())
    created = client.post("/api/artifacts", json={
        "title": "Spring fair poster", "type": "poster", "content": content},
        headers=headers)
    assert created.status_code == 201, created.text
    artifact_id = created.json()["id"]

    listed = client.get("/api/artifacts?type=poster", headers=headers).json()
    assert [a["id"] for a in listed["artifacts"]] == [artifact_id]
    got = client.get(f"/api/artifacts/{artifact_id}", headers=headers).json()
    assert json.loads(got["content"])["width"] == 1080

    edited = sample_design()
    edited["layers"][1]["text"] = "Autumn fair"
    updated = client.put(f"/api/artifacts/{artifact_id}", json={
        "title": "Autumn fair poster", "content": json.dumps(edited),
        "expected_version": 1}, headers=headers)
    assert updated.status_code == 200, updated.text
    assert updated.json()["version"] == 2

    # Invalid poster content is refused on create and on update.
    assert client.post("/api/artifacts", json={
        "title": "Bad", "type": "poster", "content": "{nope"},
        headers=headers).status_code == 422
    assert client.put(f"/api/artifacts/{artifact_id}", json={
        "content": json.dumps(sample_design(width=5)),
        "expected_version": 2}, headers=headers).status_code == 422

    # Another account cannot see or change it.
    other, other_headers = _second_auth(client, "poster_snoop")
    assert other.get(f"/api/artifacts/{artifact_id}",
                     headers=other_headers).status_code == 404
    assert other.put(f"/api/artifacts/{artifact_id}", json={
        "content": content}, headers=other_headers).status_code == 404


def test_poster_export_endpoints(tmp_path, monkeypatch, real_pil):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "poster_exporter")
    design = sample_design()

    svg = client.post("/api/posters/export-svg", json={"design": design},
                      headers=headers)
    assert svg.status_code == 200, svg.text
    assert svg.headers["content-type"].startswith("image/svg+xml")
    assert "Spring fair" in svg.text

    png = client.post("/api/posters/export-png",
                      json={"design": design, "scale": 1}, headers=headers)
    assert png.status_code == 200, png.text
    assert real_pil.open(io.BytesIO(png.content)).size == (1080, 1350)

    assert client.post("/api/posters/export-png",
                       json={"design": sample_design(width=5)},
                       headers=headers).status_code == 422
    assert client.post("/api/posters/export-png",
                       json={"design": design}).status_code in (401, 403)


def test_poster_export_with_own_file_and_artwork(tmp_path, monkeypatch,
                                                  real_pil):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "poster_images")
    upload = client.post(
        "/api/files",
        files={"file": ("dot.png", _RED_PNG, "image/png")}, headers=headers)
    assert upload.status_code == 200, upload.text
    file_id = upload.json()["file_id"]

    design = sample_design(width=400, height=300, layers=[
        {"id": "pic", "type": "image", "name": "Photo",
         "x": 0, "y": 0, "w": 200, "h": 300, "fit": "fill",
         "source": {"kind": "file", "file_id": file_id}},
        {"id": "art", "type": "image", "name": "Artwork",
         "x": 200, "y": 0, "w": 200, "h": 300, "fit": "cover",
         "source": {"kind": "artwork", "artwork_id": "scene-diya"}},
    ])
    png = client.post("/api/posters/export-png", json={"design": design},
                      headers=headers)
    assert png.status_code == 200, png.text
    assert real_pil.open(io.BytesIO(png.content)).size == (400, 300)

    # Another account's export cannot embed the owner's file.
    other, other_headers = _second_auth(client, "poster_image_snoop")
    denied = other.post("/api/posters/export-png", json={"design": design},
                        headers=other_headers)
    assert denied.status_code == 404, denied.text


def test_agent_tool_can_create_poster_and_rejects_bad():
    from backend.tools import feature_tools as ft

    assert "poster" in ft._ARTIFACT_TOOL_TYPES
    assert "poster" in ft.create_artifact_tool.description.lower()
    enum = ft.create_artifact_tool.parameters["properties"]["type"]["enum"]
    assert "poster" in enum


def test_frontend_poster_surface_is_wired():
    js = _ROOT / "mainfiles/frontend/js"
    poster = (js / "features/design/poster-canvas.js").read_text(encoding="utf-8")
    for label in ("Everything stays on this device until you save.",  # P10-UI: intro de-duplicated "Add text", "Add shape",
                  "Add image", "Layers", "Save poster", "Download PNG",
                  "Download SVG", "Undo", "Redo", "Instagram post"):
        assert label in poster, label
    feats = (js / "features/tabs/features.js").read_text(encoding="utf-8")
    assert "create.poster" in feats
    hub = (js / "features/create/hub.js").read_text(encoding="utf-8")
    assert "'poster'" in hub and "Poster" in hub
    home = (js / "features/home/home.js").read_text(encoding="utf-8")
    assert "create.poster" in home
