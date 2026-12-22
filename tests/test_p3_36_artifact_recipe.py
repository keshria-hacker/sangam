"""P3-36: artifact recipe (provenance) + re-run / vary (#79 ComfyUI, ADAPT).

Non-vacuity: images are generated through the real save path
(``generate_images`` -> ``save_media_file``) with a fake engine, and
the recipe read back is asserted EQUAL to the inputs — the seed is
asserted equal, not merely present. Re-run produces a NEW artifact
id linked to the original with an identical recipe; vary with an
edited prompt produces a new artifact whose recipe holds the EDITED
prompt and the same seed. A pre-batch legacy row with no recipe
shows "recipe unknown", never an invented recipe. Export -> import
round-trips the recipe.
"""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import sys

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import base64 as _base64

import backend.image_gen.service as svc  # noqa: E402
from backend.artifact_recipe import (  # noqa: E402
    ArtifactRecipe,
    recipe_from_dict,
)
from backend.image_gen import generate_images, reset_image_gen_for_testing  # noqa: E402
from backend.image_gen.engines import GeneratedImage, PromptControls  # noqa: E402

# A real 1x1 transparent PNG: the upload route validates content
# type by magic bytes, so fake "PNG" bytes would 415 there.
_PNG = _base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")


class _FakeEngine:
    name = "fake-img"

    def is_available(self):
        return True

    def generate(self, _prompt, _negative_prompt="", _size="1024x1024", n=1, **_kwargs):
        return [GeneratedImage(_PNG, "image/png") for _ in range(n)]


@pytest.fixture(autouse=True)
def _reset_img(tmp_path, monkeypatch):
    from backend.config import settings

    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(svc, "resolve_image_engine", lambda _cfg: _FakeEngine())
    reset_image_gen_for_testing()
    yield
    reset_image_gen_for_testing()


def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "FEATURE_IMAGE_GEN", True)
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{tmp_path}/p336.db"
    assert "history/sangam.db" not in str(settings.DATABASE_URL)
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    reset_image_gen_for_testing()
    return TestClient(create_app())


def _auth(client):
    creds = {"username": "p336_user", "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


def _generate(client, headers, prompt="a red barn at dusk", seed=42):
    resp = client.post("/api/image/generate", json={
        "prompt": prompt, "style": "photographic", "size": "1024x1024",
        "seed": seed, "steps": 20, "cfg": 7.0,
    }, headers=headers)
    assert resp.status_code == 200, resp.text
    images = resp.json()["images"]
    assert len(images) == 1
    return images[0]


# --- recipe capture ----------------------------------------------------------

def test_generate_images_records_recipe_equal_to_inputs():
    attachments = generate_images(
        "a red barn at dusk", style="photographic", size="1024x1024",
        controls=PromptControls(seed=42, steps=20, cfg=7.0), owner_id="u1")
    assert len(attachments) == 1
    recipe = attachments[0].recipe
    assert recipe is not None
    # Non-vacuity: every asserted value EQUALS the input (seed equal,
    # not merely present).
    assert recipe.prompt == "a red barn at dusk"
    assert recipe.seed == 42
    assert recipe.model == "fake-img"
    assert recipe.engine == "configured"
    assert recipe.parameters["style"] == "photographic"
    assert recipe.parameters["size"] == "1024x1024"
    assert recipe.parameters["steps"] == 20
    assert recipe.parameters["cfg"] == 7.0
    # The recipe survives a reload from the disk sidecar.
    from backend.api_routes.media_routes import load_media_attachment

    reloaded = load_media_attachment(attachments[0].id, user_id="u1")
    assert reloaded is not None and reloaded.recipe is not None
    assert reloaded.recipe.prompt == "a red barn at dusk"
    assert reloaded.recipe.seed == 42
    assert reloaded.recipe.model == "fake-img"


def test_generate_images_without_controls_records_unknown_seed():
    attachments = generate_images("a cat", owner_id="u1")
    recipe = attachments[0].recipe
    assert recipe is not None
    assert recipe.prompt == "a cat"
    assert recipe.seed is None  # unknown, never invented
    assert recipe.model == "fake-img"
    assert [label for label, _ in recipe.display_lines() if label == "Seed"][0] == "Seed"
    assert dict(recipe.display_lines())["Seed"] == "unknown"


def test_recipe_from_dict_never_invents():
    assert recipe_from_dict(None) is None
    assert recipe_from_dict({}) is None
    assert recipe_from_dict("not-a-dict") is None
    # A malformed stored recipe is unknown, not fatal.
    assert recipe_from_dict({"prompt": "x", "seed": "not-an-int"}) is None
    assert recipe_from_dict({"prompt": "x", "seed": 7}).seed == 7


def test_empty_recipe_displays_unknown_everywhere():
    lines = dict(ArtifactRecipe().display_lines())
    assert lines["Prompt"] == "unknown"
    assert lines["Model"] == "unknown"
    assert lines["Engine"] == "unknown"
    assert lines["Seed"] == "unknown"
    assert lines["Style"] == "unknown"
    assert lines["Parameters"] == "unknown"


# --- re-run / vary (API) -----------------------------------------------------

def test_rerun_produces_new_linked_artifact_with_identical_recipe(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    first = _generate(client, headers)
    assert first["recipe"]["prompt"] == "a red barn at dusk"
    assert first["recipe"]["seed"] == 42

    resp = client.post(f"/api/media/{first['id']}/rerun", json={}, headers=headers)
    assert resp.status_code == 200, resp.text
    second = resp.json()["images"][0]
    assert second["id"] != first["id"], "re-run must produce a NEW artifact id"
    assert resp.json()["source_media_id"] == first["id"]
    recipe = second["recipe"]
    assert recipe["prompt"] == "a red barn at dusk"
    assert recipe["seed"] == 42
    assert recipe["model"] == first["recipe"]["model"]
    assert recipe["parameters"] == first["recipe"]["parameters"]
    assert recipe["source_media_id"] == first["id"]
    # The new bytes are servable too.
    assert client.get(f"/api/media/{second['id']}", headers=headers).status_code == 200


def test_vary_edits_prompt_and_keeps_seed(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    first = _generate(client, headers)

    resp = client.post(f"/api/media/{first['id']}/vary",
                       json={"prompt": "a blue barn at dusk"}, headers=headers)
    assert resp.status_code == 200, resp.text
    varied = resp.json()["images"][0]
    assert varied["id"] != first["id"]
    assert varied["recipe"]["prompt"] == "a blue barn at dusk"
    assert varied["recipe"]["seed"] == 42, "vary without a seed keeps the recipe seed"
    assert varied["recipe"]["source_media_id"] == first["id"]
    assert varied["recipe"]["parameters"]["steps"] == 20


def test_vary_with_explicit_seed_overrides(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    first = _generate(client, headers)

    resp = client.post(f"/api/media/{first['id']}/vary",
                       json={"seed": 7}, headers=headers)
    assert resp.status_code == 200, resp.text
    varied = resp.json()["images"][0]
    assert varied["recipe"]["seed"] == 7
    assert varied["recipe"]["prompt"] == "a red barn at dusk"


def test_vary_with_blank_prompt_is_rejected(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    first = _generate(client, headers)
    resp = client.post(f"/api/media/{first['id']}/vary",
                       json={"prompt": "   "}, headers=headers)
    assert resp.status_code == 422, resp.text


def test_rerun_unknown_media_404(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    assert client.post("/api/media/0123456789ab/rerun", json={}, headers=headers).status_code == 404
    assert client.post("/api/media/0123456789ab/vary", json={"prompt": "x"},
                       headers=headers).status_code == 404


def test_hosted_recipe_rerun_without_key_is_422(tmp_path, monkeypatch):
    """A hosted (OpenRouter) recipe re-runs through the hosted seam,
    which needs the caller's key — without it the re-run is a 422,
    not a 500 and not a silent configured-engine run."""
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    first = _generate(client, headers)
    # Rewrite the stored sidecar's recipe to the hosted shape (the
    # bytes and owner stay the test account's own generation).
    sidecar = tmp_path / "uploads" / "media" / f"{first['id']}.json"
    data = json.loads(sidecar.read_text(encoding="utf-8"))
    data["recipe"]["engine"] = "openrouter"
    data["recipe"]["model"] = "openai/gpt-image-1"
    sidecar.write_text(json.dumps(data), encoding="utf-8")
    resp = client.post(f"/api/media/{first['id']}/rerun", json={}, headers=headers)
    assert resp.status_code == 422, resp.text
    assert "OpenRouter" in resp.json()["detail"]


# --- legacy rows ---------------------------------------------------------------

def test_legacy_media_without_recipe_shows_unknown_and_cannot_rerun(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    # A pre-batch row: an upload has no recipe at all.
    resp = client.post("/api/media/upload", files={"file": ("old.png", _PNG, "image/png")},
                       headers=headers)
    assert resp.status_code in (200, 201), resp.text
    legacy_id = resp.json()["id"]
    assert resp.json().get("recipe") is None
    # The stored sidecar itself carries no recipe key at all.
    sidecar = json.loads(
        (tmp_path / "uploads" / "media" / f"{legacy_id}.json").read_text(encoding="utf-8"))
    assert "recipe" not in sidecar
    assert recipe_from_dict(None) is None  # "recipe unknown", never invented
    assert client.post(f"/api/media/{legacy_id}/rerun", json={}, headers=headers).status_code == 409
    assert client.post(f"/api/media/{legacy_id}/vary", json={"prompt": "x"},
                       headers=headers).status_code == 409


# --- export / import round-trip -------------------------------------------------

def test_media_export_import_round_trips_recipe(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    first = _generate(client, headers)

    resp = client.get(f"/api/media/{first['id']}/export", headers=headers)
    assert resp.status_code == 200, resp.text
    bundle = resp.json()
    assert bundle["format"] == "sangam.media" and bundle["version"] == 1
    assert bundle["attachment"]["recipe"]["prompt"] == "a red barn at dusk"
    assert bundle["attachment"]["recipe"]["seed"] == 42

    resp = client.post("/api/media/import", json=bundle, headers=headers)
    assert resp.status_code == 201, resp.text
    imported = resp.json()
    assert imported["id"] != first["id"], "import stores a NEW attachment id"
    assert imported["recipe"]["prompt"] == "a red barn at dusk"
    assert imported["recipe"]["seed"] == 42
    assert imported["recipe"]["model"] == "fake-img"
    assert imported["recipe"]["parameters"]["steps"] == 20
    assert client.get(f"/api/media/{imported['id']}", headers=headers).status_code == 200


def test_media_import_rejects_bad_bundle(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    assert client.post("/api/media/import", json={
        "format": "sangam.media", "version": 1,
        "attachment": {"filename": "x.png", "mime_type": "image/png"},
        "data_b64": "!!!not-base64!!!",
    }, headers=headers).status_code == 422
    assert client.post("/api/media/import", json={
        "format": "sangam.media", "version": 1,
        "attachment": {"filename": "x.txt", "mime_type": "text/plain"},
        "data_b64": "aGVsbG8=",
    }, headers=headers).status_code == 422


# --- transcript export carries the recipe ---------------------------------------

def test_transcript_export_carries_recipe():
    from backend.transcript import serialise_transcript_message

    att = {
        "id": "aabbccddeeff", "kind": "image", "filename": "generated_1.png",
        "mime_type": "image/png",
        "recipe": {"prompt": "a red barn at dusk", "seed": 42, "model": "fake-img"},
    }
    entry = serialise_transcript_message({
        "id": "msg1", "role": "assistant", "content": "here it is", "model": "m",
        "created_at": None, "file_ids": "",
        "media_json": json.dumps([att]),
    })
    assert entry["media"][0]["recipe"]["prompt"] == "a red barn at dusk"
    assert entry["media"][0]["recipe"]["seed"] == 42
    # An attachment with no recipe exports no recipe key at all.
    entry2 = serialise_transcript_message({
        "id": "msg2", "role": "assistant", "content": "old", "model": "m",
        "created_at": None, "file_ids": "",
        "media_json": json.dumps([{k: v for k, v in att.items() if k != "recipe"}]),
    })
    assert "recipe" not in entry2["media"][0]


def test_scrub_keeps_integer_generation_seed_only():
    """P51B110-G: replay/single-call scrubbing redacted the recipe
    seed (42 -> ***REDACTED***) because "seed" is a wallet-phrase
    segment, hiding the reproducibility parameter from the owner.
    Integer generation seeds stay; seed phrases/values scrub."""
    from backend.run_history import scrub_replay_value

    assert scrub_replay_value({"recipe": {"seed": 42}}) == {
        "recipe": {"seed": 42}}
    assert scrub_replay_value({"wildcard_seed": 7}) == {"wildcard_seed": 7}
    assert scrub_replay_value({"seed_phrase": "alpha bravo"}) == {
        "seed_phrase": "***REDACTED***"}
    assert scrub_replay_value({"seed_value": "Zx9Qw8Er7Ty6"}) == {
        "seed_value": "***REDACTED***"}
    assert scrub_replay_value({"wallet_seed": 123456}) == {
        "wallet_seed": "***REDACTED***"}
    assert scrub_replay_value({"seed": "not-a-generation-seed"}) == {
        "seed": "***REDACTED***"}
