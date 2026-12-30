"""Image generation theme tests: styles, engines, service, API, tool."""
from __future__ import annotations

import os
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import sys

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import backend.image_gen.service as svc  # noqa: E402
from backend.image_gen import (  # noqa: E402
    ImageGenError,
    enhance_prompt,
    generate_images,
    image_status,
    list_styles,
    register_image_gen_extension,
    reset_image_gen_for_testing,
)
from backend.image_gen.engines import (  # noqa: E402
    GeneratedImage,
    LocalDiffusionEngine,
    OpenAIImagesEngine,
    resolve_image_engine,
)


@pytest.fixture(autouse=True)
def _reset_img(tmp_path, monkeypatch):
    from backend.config import settings

    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    reset_image_gen_for_testing()
    yield
    reset_image_gen_for_testing()


# --- styles ---------------------------------------------------------------

def test_enhance_prompt_applies_style():
    pos, neg = enhance_prompt("a red barn", "photographic")
    assert pos.startswith("a red barn")
    assert "photograph" in pos and "best quality" in pos
    assert "blurry" in neg


def test_enhance_prompt_unknown_style_falls_back():
    pos, _ = enhance_prompt("a red barn", "nope-not-a-style")
    assert "a red barn" in pos and "best quality" in pos


def test_list_styles():
    styles = list_styles()
    ids = {s["id"] for s in styles}
    assert {"photographic", "cinematic", "anime", "none"} <= ids


# --- engines ---------------------------------------------------------------

def test_openai_engine_needs_key_for_openai_cloud(monkeypatch):
    from backend.config import settings

    monkeypatch.setattr(settings, "IMAGE_OPENAI_BASE_URL", "https://api.openai.com")
    monkeypatch.setattr(settings, "IMAGE_OPENAI_API_KEY", None)
    assert OpenAIImagesEngine().is_available() is False
    monkeypatch.setattr(settings, "IMAGE_OPENAI_API_KEY", "sk-test")
    assert OpenAIImagesEngine().is_available() is True


def test_openai_engine_local_server_needs_no_key(monkeypatch):
    from backend.config import settings

    monkeypatch.setattr(settings, "IMAGE_OPENAI_BASE_URL", "http://localhost:9000")
    monkeypatch.setattr(settings, "IMAGE_OPENAI_API_KEY", None)
    assert OpenAIImagesEngine().is_available() is True


def test_local_diffusion_engine_unavailable_without_server():
    # Nothing listening on DIFFUSION_URL in tests.
    assert LocalDiffusionEngine().is_available() is False


def test_resolve_none_when_nothing_available(monkeypatch):
    from backend.config import settings

    monkeypatch.setattr(settings, "IMAGE_OPENAI_BASE_URL", "https://api.openai.com")
    monkeypatch.setattr(settings, "IMAGE_OPENAI_API_KEY", None)
    assert resolve_image_engine("auto") is None


def test_generate_images_errors_gracefully():
    with pytest.raises(ImageGenError, match="No image engine"):
        generate_images("a cat")


class _FakeEngine:
    name = "fake-img"

    def is_available(self):
        return True

    def generate(self, prompt, _negative_prompt="", _size="1024x1024", n=1):
        assert "best quality" in prompt  # style enhancement applied
        return [GeneratedImage(b"\x89PNGfake", "image/png") for _ in range(n)]


def test_generate_images_saves_via_media_pipeline(monkeypatch):
    monkeypatch.setattr(svc, "resolve_image_engine", lambda _cfg: _FakeEngine())
    # Phase 5 (SG-0094/SG-0147): every production generate_images
    # caller passes owner_id, so the generated sidecar is owned;
    # load it as that owner under the owner-required default.
    # The ownerless (legacy) shape is covered by
    # tests/test_legacy_phase5_enforcement.py instead.
    attachments = generate_images("a cat", style="anime", n=1, owner_id="test-owner")
    assert len(attachments) == 1
    a = attachments[0]
    assert a.kind == "image" and a.mime_type == "image/png"
    assert a.url.startswith("/api/media/")
    # The file is actually on disk and servable.
    from backend.api_routes.media_routes import load_media_attachment

    assert load_media_attachment(a.id, user_id="test-owner") is not None


def test_image_status_shape(monkeypatch):
    monkeypatch.setattr(svc, "resolve_image_engine", lambda _cfg: _FakeEngine())
    status = image_status()
    assert status["engine"] == "fake-img"
    assert any(e["name"] == "openai" for e in status["engines"])
    assert len(status["styles"]) >= 5


def test_image_gen_extension_registered():
    from backend.extensions import extensions

    assert register_image_gen_extension() is True
    manifest = extensions.get("capability:image_gen")
    assert manifest is not None and manifest.version == "1.0.0"


# --- tool --------------------------------------------------------------------

def test_generate_image_tool_registered():
    import backend.tools.builtin  # noqa: F401 — auto-registers
    from backend.tools.registry import registry

    tool = registry.get("generate_image")
    assert tool is not None
    assert "prompt" in tool.parameters["properties"]


@pytest.mark.asyncio
async def test_generate_image_tool_flag_off(monkeypatch):
    import backend.tools.builtin as builtin_mod
    from backend.config import settings

    monkeypatch.setattr(settings, "FEATURE_IMAGE_GEN", False)
    result = await builtin_mod.generate_image_handler("a cat")
    assert "error" in result and "not enabled" in result["error"]


# --- API ---------------------------------------------------------------------

def _api_client(tmp_path, monkeypatch, image_on: bool):
    import backend.image_gen.service as svc_mod
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "FEATURE_IMAGE_GEN", image_on)
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{tmp_path}/test.db"
    assert "history/sangam.db" not in str(settings.DATABASE_URL)
    reset_engine_for_testing()

    import asyncio

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    svc_mod.reset_image_gen_for_testing()
    return TestClient(create_app())


def _auth(client):
    creds = {"username": "img_test_user", "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


def test_image_api_404_when_flag_off(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch, image_on=False)
    headers = _auth(client)
    assert client.get("/api/image/status", headers=headers).status_code == 404
    assert client.post("/api/image/generate", json={"prompt": "x"}, headers=headers).status_code == 404


def test_image_api_422_without_engine(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch, image_on=True)
    headers = _auth(client)
    resp = client.get("/api/image/status", headers=headers)
    assert resp.status_code == 200
    assert resp.json()["engine"] is None
    resp = client.post("/api/image/generate", json={"prompt": "a cat"}, headers=headers)
    # G4: missing setup is a plain 422 the UI can show (5xx detail
    # is deliberately masked in the web UI).
    assert resp.status_code == 422
    assert "No image engine" in resp.text


def test_image_api_generate_roundtrip(tmp_path, monkeypatch):
    import backend.image_gen.service as svc_mod

    monkeypatch.setattr(svc_mod, "resolve_image_engine", lambda _cfg: _FakeEngine())
    client = _api_client(tmp_path, monkeypatch, image_on=True)
    headers = _auth(client)
    resp = client.post(
        "/api/image/generate",
        json={"prompt": "a cat", "style": "photographic"},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    images = resp.json()["images"]
    assert len(images) == 1 and images[0]["kind"] == "image"
    # The returned attachment is servable.
    media_id = images[0]["id"]
    got = client.get(f"/api/media/{media_id}", headers=headers)
    assert got.status_code == 200


@pytest.fixture
def openrouter_image_fixture(monkeypatch, real_pil):
    import base64
    import io

    import backend.image_gen.openrouter as hosted_images
    import httpx
    # No Image patch: openrouter imports PIL lazily (P4-G7 cold start),
    # and real_pil already swapped the real Pillow into sys.modules.

    class Provider:
        image_format = "PNG"
        model = "fixture/text-image:free"
        key = "fixture-image-key"
        catalog = [
            {"id": "fixture/text-image", "name": "Fixture image", "architecture": {
                "input_modalities": ["text"], "output_modalities": ["image"]}},
            {"id": "fixture/text-image:free", "name": "Fixture image", "architecture": {
                "input_modalities": ["text"], "output_modalities": ["image"]}},
            {"id": "fixture/edit-only", "name": "Fixture edit", "architecture": {
                "input_modalities": ["text", "image"], "output_modalities": ["image"]},
             "supported_parameters": {"input_references": {"min": 1}}},
            {"id": "fixture/text-only", "architecture": {
                "input_modalities": ["text"], "output_modalities": ["text"]}},
        ]

        def __init__(self):
            self.requests = []
            self.result = None
            self.raw = io.BytesIO()
            real_pil.new("RGB", (4, 4), (15, 21, 34)).save(self.raw, format=self.image_format)

        def handle(self, request):
            self.requests.append(request)
            assert request.url.host == "openrouter.ai"
            assert request.headers["authorization"] == f"Bearer {self.key}"
            assert request.headers["accept-encoding"] == "identity"
            if request.method == "GET":
                assert request.url.path == "/api/v1/images/models"
                return httpx.Response(200, json={"data": self.catalog})
            assert request.method == "POST" and request.url.path == "/api/v1/images"
            if self.result is not None:
                return self.result
            encoded = base64.b64encode(self.raw.getvalue()).decode("ascii")
            return httpx.Response(200, json={"data": [{"b64_json": encoded}], "usage": {"cost": 0.0012}})

    provider = Provider()
    monkeypatch.setattr(hosted_images, "AsyncClient", lambda **options: httpx.AsyncClient(
        transport=httpx.MockTransport(provider.handle), **options,
    ))
    return provider


def test_openrouter_image_catalog_and_saved_output(tmp_path, monkeypatch, openrouter_image_fixture):
    import asyncio
    import json
    import secrets

    from backend.api_routes.media_routes import media_content_parts, resolve_media_json
    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from fastapi.testclient import TestClient
    from sqlalchemy import select

    provider = openrouter_image_fixture
    monkeypatch.setattr(svc, "resolve_image_engine", lambda _cfg: None)
    client = _api_client(tmp_path, monkeypatch, image_on=True)
    headers = _auth(client)
    assert "openrouter_image_models" not in client.get("/api/image/status", headers=headers).json()
    assert not provider.requests
    headers["X-OpenRouter-API-Key"] = provider.key
    catalog = client.get("/api/image/status", headers=headers)
    assert catalog.status_code == 200
    assert catalog.headers["cache-control"] == "no-store"
    assert catalog.json()["openrouter_image_models"] == [
        {"id": "fixture/text-image", "name": "Fixture image"},
        {"id": provider.model, "name": "Fixture image"},
    ]

    response = client.post("/api/image/generate", json={"openrouter_model": provider.model, "prompt": " Blue trees "},
                           headers=headers)
    assert response.status_code == 200, response.text
    assert [request.method for request in provider.requests] == ["GET", "GET", "POST"]
    assert json.loads(provider.requests[-1].content) == {
        "model": provider.model, "prompt": "Blue trees", "response_format": "b64_json",
    }
    body = response.json()
    image = body["images"][0]
    assert image["filename"] == "openrouter.png" and image["mime_type"] == "image/png"
    assert body["sidecar"] == {"engine": "openrouter", "model": provider.model, "cost_usd": 0.0012}
    assert provider.key not in response.text and provider.key not in catalog.text
    downloaded = client.get(image["url"], headers=headers)
    assert downloaded.status_code == 200 and downloaded.content == provider.raw.getvalue()
    assert downloaded.headers["cache-control"] == "private, no-store"
    assert "owner_id" not in image

    other_creds = {"username": "other_image_account", "password": "BrightTrees123!"}

    async def seed_other_account():
        salt = secrets.token_hex(16)
        async with AsyncSessionLocal() as db:
            owner = await db.scalar(select(User.id).where(User.username == "img_test_user"))
            assert owner is not None
            other = User(
                username=other_creds["username"], password_salt=salt,
                password_hash=_hash_password(other_creds["password"], salt),
            )
            db.add(other)
            await db.commit()
            return owner, other.id

    owner, other_id = asyncio.run(seed_other_account())
    other_client = TestClient(client.app)
    other_login = other_client.post("/api/auth/login", json=other_creds)
    assert other_login.status_code == 200, other_login.text
    other_headers = {"Authorization": f"Bearer {other_login.json()['access_token']}"}
    assert other_client.get(image["url"], headers=other_headers).status_code == 404
    assert resolve_media_json([image["id"]], user_id=other_id) is None
    assert resolve_media_json([image["id"]]) is None
    saved_attachment = resolve_media_json([image["id"]], user_id=owner)
    assert saved_attachment is not None and "owner_id" not in saved_attachment
    assert media_content_parts(saved_attachment, "Inspect this", user_id=owner)
    assert media_content_parts(saved_attachment, "Inspect this", user_id=other_id) is None


def test_openrouter_submission_requires_the_tab_key_and_catalog_model(tmp_path, monkeypatch, openrouter_image_fixture):
    provider = openrouter_image_fixture
    client = _api_client(tmp_path, monkeypatch, image_on=True)
    headers = _auth(client)
    body = {"openrouter_model": provider.model, "prompt": "Blue trees"}
    response = client.post("/api/image/generate", headers=headers, json=body)
    assert response.status_code == 422
    headers["X-OpenRouter-API-Key"] = provider.key
    for extras in ({"n": 2}, {"steps": 1}, {"size": "1024x1024"}, {"prompt": "  "}):
        response = client.post("/api/image/generate", headers=headers, json=body | extras)
        assert response.status_code == 422
    assert not provider.requests
    response = client.post("/api/image/generate", headers=headers, json=body | {"openrouter_model": "fixture/edit-only"})
    assert response.status_code == 422
    assert [request.method for request in provider.requests] == ["GET"]


@pytest.mark.parametrize("failure", ["remote-url", "redirect", "large-response", "invalid-image"])
def test_openrouter_rejects_unusable_output_without_an_extra_submission(
    tmp_path, monkeypatch, openrouter_image_fixture, failure,
):
    import backend.image_gen.openrouter as hosted_images
    import httpx

    provider = openrouter_image_fixture
    if failure == "redirect":
        provider.result = httpx.Response(307, headers={"location": "https://example.test/redirect"})
    elif failure == "remote-url":
        provider.result = httpx.Response(200, json={"data": [{"url": "https://example.test/image.png"}]})
    elif failure == "large-response":
        monkeypatch.setattr(hosted_images, "_MAX_ENCODED_IMAGE_BYTES", 4)
        provider.result = httpx.Response(200, content=b" " * 65541)
    else:
        provider.result = httpx.Response(200, json={"data": [{"b64_json": "bm90IGFuIGltYWdl"}]})
    client = _api_client(tmp_path, monkeypatch, image_on=True)
    headers = _auth(client) | {"X-OpenRouter-API-Key": provider.key}
    response = client.post("/api/image/generate", headers=headers,
                           json={"openrouter_model": provider.model, "prompt": "Blue trees"})
    assert response.status_code == 502
    assert [request.method for request in provider.requests] == ["GET", "POST"]
    assert not list((tmp_path / "uploads" / "media").glob("*.json"))
