"""Phase 3 batch P3-27 — pixel-native RAG, stage 1 (reference #87 PixelRAG, ADAPT).

Non-vacuity throughout:
* tiling: a 2000px page slices into overlapping tiles (offsets prove the
  overlap), and a 20000px page caps at MAX_TILES with truncated=True —
  the cap is the mechanism, not the fixture;
* research: a page whose table number is LOST in text extraction still
  yields the number from the tile path (vision text lands in the source
  and the learnings), while the same run without the pixel reader has no
  number anywhere — the number comes from the pixel path, not the
  fixture; the thin-text trigger is proven by a rich-text run that never
  calls the reader, and the per-run cap by a 4-URL run that calls it
  exactly 3 times;
* degrade: a pixel reader that raises / reports render_failed leaves the
  job done, the source text-only, and no number invented;
* caption: with a vision function the P3-25 slot fills; without one (or
  on failure / empty reply) it stays "awaiting_vision_model" with
  caption None;
* gate: the pixel endpoints 403 without the pixelRagEnabled setting, and
  the SSRF rule rejects loopback/private URLs on the real validator.

Pure functions are tested directly; the pipeline is tested through the
live TestClient flow (register -> Bearer, fresh SQLite DB per test,
following the P3-8 precedent) with monkeypatched search / fetch / pixel
seams — no live model, no live network, no real browser except the
fake-driver render test (the real Chromium render is the probe's job).
"""
from __future__ import annotations

import asyncio
import base64
import importlib
import io
import json
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest
from fastapi.testclient import TestClient

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import backend.api_routes.memory_research_routes as research_routes  # noqa: E402,F401
import backend.api_routes.notebooks_routes  # noqa: E402,F401 — registers tables
from backend import pixel_rag  # noqa: E402
from backend.api_routes import image_routes  # noqa: E402,F401
from backend.config import settings  # noqa: E402
from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.ingest_url import IngestUrlError  # noqa: E402
from backend.main import create_app  # noqa: E402
from backend.multimodal_rag import image_element_node  # noqa: E402
from backend.pixel_rag import (  # noqa: E402
    MAX_TILES,
    PixelRenderError,
    caption_image_node,
    pixel_read_page,
    plan_tiles,
    render_page_tiles,
    slice_tiles,
    tiles_for_response,
    vision_messages,
)

USER = "p327_user"

# A page whose table the TEXT extraction loses: the fetch returns a
# pointer sentence only — the number 4.2M exists only in the table
# the screenshot shows. The vision reading carries it.
TABLE_URL = "https://example.com/quarterly"
THIN_TEXT = "Quarterly report — see the table on the page."
VISION_TEXT = "Q3 revenue is 4.2M (table row: Q3 | 4.2M)."
QUESTION = "What was Q3 revenue?"


def _make_png(width: int = 1280, height: int = 2000) -> bytes:
    """A deterministic tall PNG (dark table-ish bands on white) for
    tiling / render tests — no fixture file, no network."""
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(img)
    for y in range(100, height, 300):
        draw.rectangle([80, y, width - 80, y + 120], fill="black")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


# ------------------------------------------------------------- pure: tiling

def test_plan_tiles_short_page_is_one_tile():
    tiles, truncated = plan_tiles(800)
    assert tiles == [{"index": 0, "y_offset": 0, "height": 800}]
    assert truncated is False


def test_plan_tiles_overlap_keeps_rows_across_cuts():
    tiles, truncated = plan_tiles(2000)
    # 900px tiles, 100px overlap: offsets 0 / 800 / 1600.
    assert [t["y_offset"] for t in tiles] == [0, 800, 1600]
    assert [t["height"] for t in tiles] == [900, 900, 400]
    assert truncated is False


def test_plan_tiles_merges_a_tiny_final_sliver():
    # 850px page: the second offset would leave a 50px sliver (< the
    # 100px overlap), so it merges into one 850px tile.
    tiles, truncated = plan_tiles(850)
    assert tiles == [{"index": 0, "y_offset": 0, "height": 850}]
    assert truncated is False


def test_plan_tiles_caps_long_pages_and_flags_truncation():
    tiles, truncated = plan_tiles(20000)
    assert len(tiles) == MAX_TILES
    assert truncated is True
    assert tiles[0]["y_offset"] == 0
    # The cap is the mechanism: without it this page would need 25 tiles.
    assert len(plan_tiles(20000, max_tiles=100)[0]) == 25


def test_slice_tiles_roundtrip_are_real_pngs(real_pil):
    png = _make_png(1280, 2000)
    sliced = slice_tiles(png)
    assert sliced["page_width"] == 1280
    assert sliced["page_height"] == 2000
    assert sliced["truncated"] is False
    assert len(sliced["tiles"]) == 3
    from PIL import Image

    for tile in sliced["tiles"]:
        assert tile["width"] == 1280
        with Image.open(io.BytesIO(tile["png_bytes"])) as img:
            assert img.format == "PNG"
            assert img.size == (1280, tile["height"])
        import hashlib

        assert tile["sha256"] == hashlib.sha256(tile["png_bytes"]).hexdigest()
    # Response shape carries base64, not raw bytes.
    resp_tiles = tiles_for_response(sliced["tiles"])
    assert len(resp_tiles) == 3
    assert base64.b64decode(resp_tiles[0]["image_b64"]) == sliced["tiles"][0]["png_bytes"]


def test_slice_tiles_rejects_bad_bytes(real_pil):
    with pytest.raises(PixelRenderError):
        slice_tiles(b"not a png")
    with pytest.raises(PixelRenderError):
        slice_tiles(b"")


# ------------------------------------------------- driver seam: fullPage flag

def test_validate_actions_keeps_fullpage_for_screenshot():
    from backend.browser_agent import validate_actions

    clean = validate_actions([
        {"action": "navigate", "url": "https://example.com/report"},
        {"action": "screenshot", "name": "page", "fullPage": True},
    ])
    assert clean[1]["fullPage"] is True
    # And an action without it stays without it (default false downstream).
    clean2 = validate_actions([
        {"action": "navigate", "url": "https://example.com/report"},
        {"action": "screenshot", "name": "page"},
    ])
    assert "fullPage" not in clean2[1]


def test_render_page_tiles_with_fake_driver(real_pil):
    png = _make_png(1280, 2000)
    seen: dict = {}

    def fake_runner(payload, driver, timeout):
        seen["payload"] = payload
        profile = Path(payload["profileDir"])
        shot_dir = profile / "screenshots"
        shot_dir.mkdir(parents=True, exist_ok=True)
        shot = shot_dir / "page.png"
        shot.write_bytes(png)
        return {
            "results": [
                {"action": "navigate", "ok": True,
                 "url": payload["actions"][0]["url"], "status": 200},
                {"action": "screenshot", "ok": True, "screenshot": str(shot)},
            ],
            "out_of_scope": False,
        }

    # Literal public IP: validate_url passes without DNS (the fake
    # driver never fetches anything).
    sliced = asyncio.run(render_page_tiles(
        "http://93.184.216.34/report", driver_runner=fake_runner))
    assert sliced["page_height"] == 2000
    assert len(sliced["tiles"]) == 3
    actions = seen["payload"]["actions"]
    assert actions[1] == {"action": "screenshot", "name": "page",
                          "fullPage": True}
    # Single-host scope: the driver allowlist is exactly this host.
    assert seen["payload"]["allowedPatterns"] == ["93.184.216.34"]
    # The throwaway profile dir is deleted after the read.
    assert not Path(seen["payload"]["profileDir"]).exists()


def test_render_page_tiles_rejects_error_status(real_pil):
    png = _make_png()

    def fake_runner(payload, driver, timeout):
        profile = Path(payload["profileDir"])
        (profile / "screenshots").mkdir(parents=True, exist_ok=True)
        shot = profile / "screenshots" / "page.png"
        shot.write_bytes(png)
        return {"results": [
            {"action": "navigate", "ok": True, "url": "http://93.184.216.34/x",
             "status": 404},
            {"action": "screenshot", "ok": True, "screenshot": str(shot)},
        ]}

    with pytest.raises(PixelRenderError, match="HTTP 404"):
        asyncio.run(render_page_tiles(
            "http://93.184.216.34/x", driver_runner=fake_runner))


def test_pixel_read_page_rejects_loopback_url():
    # The real validator runs before any browser launch: no DNS, no
    # driver, just the SSRF rejection.
    with pytest.raises(IngestUrlError):
        asyncio.run(pixel_read_page("http://127.0.0.1:9/x", QUESTION))


# ------------------------------------------------------- vision seam: reading

def _fake_render(png: bytes):
    async def _render(url: str):
        return slice_tiles(png)

    return _render


def test_pixel_read_page_ok_with_injected_seams(real_pil):
    png = _make_png(1280, 2000)
    seen_messages: list = []

    async def fake_vision(messages):
        seen_messages.append(messages)
        # The reader must actually receive the tiles as image parts.
        parts = messages[0]["content"]
        images = [p for p in parts if p.get("type") == "image_url"]
        assert len(images) == 3
        assert images[0]["image_url"]["url"].startswith("data:image/png;base64,")
        assert QUESTION in parts[0]["text"]
        return VISION_TEXT

    result = asyncio.run(pixel_read_page(
        TABLE_URL, QUESTION, vision_fn=fake_vision, model_id="mock-vision",
        render_fn=_fake_render(png)))
    assert result["status"] == "ok"
    assert result["vision_text"] == VISION_TEXT
    assert result["vision_model"] == "mock-vision"
    assert result["tile_count"] == 3
    assert result["truncated"] is False
    assert len(result["tiles"]) == 3
    assert seen_messages, "vision function was never called"


def test_pixel_read_page_no_vision_model_still_renders(real_pil):
    png = _make_png(1280, 1000)
    result = asyncio.run(pixel_read_page(
        TABLE_URL, QUESTION, render_fn=_fake_render(png)))
    assert result["status"] == "no_vision_model"
    assert result["vision_text"] is None
    # The render is real and returned even without a reader.
    assert result["tile_count"] == 2
    assert len(result["tiles"]) == 2


def test_pixel_read_page_render_failure_is_status_not_exception():
    called = {"vision": False}

    async def fake_vision(messages):
        called["vision"] = True
        return "must not be reached"

    async def failing_render(url: str):
        raise RuntimeError("browser exploded")

    result = asyncio.run(pixel_read_page(
        TABLE_URL, QUESTION, vision_fn=fake_vision, model_id="mock-vision",
        render_fn=failing_render))
    assert result["status"] == "render_failed"
    assert "browser exploded" in (result["error"] or "")
    assert result["vision_text"] is None
    assert called["vision"] is False


def test_pixel_read_page_vision_failure_is_status(real_pil):
    png = _make_png(1280, 800)

    async def failing_vision(messages):
        raise RuntimeError("provider rejected the images")

    result = asyncio.run(pixel_read_page(
        TABLE_URL, QUESTION, vision_fn=failing_vision, model_id="mock-vision",
        render_fn=_fake_render(png)))
    assert result["status"] == "vision_failed"
    assert result["tile_count"] == 1  # the render still happened
    assert result["vision_text"] is None


def test_vision_messages_shape(real_pil):
    tiles = slice_tiles(_make_png(1280, 2000))["tiles"]
    messages = vision_messages(tiles, QUESTION)
    assert len(messages) == 1
    assert messages[0]["role"] == "user"
    parts = messages[0]["content"]
    assert parts[0]["type"] == "text"
    assert QUESTION in parts[0]["text"]
    assert "not visible" in parts[0]["text"]
    assert len([p for p in parts if p["type"] == "image_url"]) == 3


def test_vision_reader_none_when_no_model(monkeypatch):
    import backend.llm as llm_mod

    async def no_model(db, user_id=None):
        return None

    monkeypatch.setattr(llm_mod, "default_model_id", no_model)
    model_id, vision_fn = asyncio.run(pixel_rag.vision_reader(None, "u1"))
    assert model_id is None
    assert vision_fn is None


def test_vision_reader_streams_text(monkeypatch):
    import backend.llm as llm_mod

    async def a_model(db, user_id=None):
        return "mock-model"

    async def fake_stream(model_id, messages, db, **kwargs):
        yield "hello "
        yield "world"

    monkeypatch.setattr(llm_mod, "default_model_id", a_model)
    monkeypatch.setattr(llm_mod, "stream_completion", fake_stream)
    model_id, vision_fn = asyncio.run(pixel_rag.vision_reader(None, "u1"))
    assert model_id == "mock-model"
    assert asyncio.run(vision_fn([{"role": "user", "content": "x"}])) == "hello world"


# ------------------------------------------------------- caption slot (P3-25)

def _tiny_png() -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (10, 10), "red").save(buf, format="PNG")
    return buf.getvalue()


def test_caption_fills_slot_with_vision(real_pil):
    node = image_element_node("Quarterly sales chart", "sales.png")

    async def fake_vision(messages):
        return "A bar chart of quarterly revenue by region."

    filled = asyncio.run(caption_image_node(
        node, _tiny_png(), vision_fn=fake_vision, model_id="mock-vision"))
    assert filled["caption"] == "A bar chart of quarterly revenue by region."
    assert filled["caption_status"] == "captioned"
    assert filled["caption_model"] == "mock-vision"
    # The input node is untouched (a new dict is returned).
    assert node["caption"] is None
    assert node["caption_status"] == "awaiting_vision_model"


def test_caption_stays_awaiting_without_vision(real_pil):
    node = image_element_node("Quarterly sales chart", "sales.png")
    filled = asyncio.run(caption_image_node(node, _tiny_png()))
    assert filled == node
    assert filled["caption"] is None
    assert filled["caption_status"] == "awaiting_vision_model"


def test_caption_stays_awaiting_on_vision_failure(real_pil):
    node = image_element_node("Quarterly sales chart", "sales.png")

    async def failing_vision(messages):
        raise RuntimeError("provider down")

    filled = asyncio.run(caption_image_node(
        node, _tiny_png(), vision_fn=failing_vision))
    assert filled == node


def test_caption_stays_awaiting_on_empty_reply(real_pil):
    node = image_element_node("Quarterly sales chart", "sales.png")

    async def empty_vision(messages):
        return "   "

    filled = asyncio.run(caption_image_node(
        node, _tiny_png(), vision_fn=empty_vision))
    assert filled == node


# ------------------------------------------------------- API: client fixture

def _api_client(tmp_path, monkeypatch):
    os.environ["CHROMA_DB_PATH"] = str(tmp_path / "chroma")
    import backend.rag as rag_mod

    importlib.reload(rag_mod)
    rag_mod._client = None
    rag_mod._collection = None
    from backend import memory as memory_mod

    memory_mod.reset_memory_for_testing()
    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/test.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


@pytest.fixture
def client(tmp_path, monkeypatch):
    return _api_client(tmp_path, monkeypatch)


def _auth_headers(client):
    creds = {"username": USER, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _enable_pixel_rag(client, h):
    r = client.put("/api/user/settings", headers=h,
                   json={"settings": {"pixelRagEnabled": True}})
    assert r.status_code == 200, r.text


def _tiny_png_b64() -> str:
    return base64.b64encode(_tiny_png()).decode()


# ------------------------------------------------------- API: pixel-read gate

def test_pixel_read_endpoint_requires_setting(client, monkeypatch):
    h = _auth_headers(client)
    # Setting off (default): 403, and the reader is never built.
    r = client.post("/api/research/pixel-read",
                    json={"url": TABLE_URL, "question": QUESTION}, headers=h)
    assert r.status_code == 403, r.text
    assert "Pixel RAG is off" in r.json()["detail"]


def test_pixel_read_endpoint_returns_tiles_and_reading(real_pil, client, monkeypatch):
    h = _auth_headers(client)
    _enable_pixel_rag(client, h)
    png = _make_png(1280, 2000)

    async def fake_pixel(url, question, **kwargs):
        assert url == TABLE_URL
        sliced = slice_tiles(png)
        return {"status": "ok", "url": url,
                "tiles": tiles_for_response(sliced["tiles"]),
                "tile_count": len(sliced["tiles"]), "truncated": False,
                "page_width": 1280, "page_height": 2000,
                "vision_model": "mock-vision", "vision_text": VISION_TEXT,
                "error": None}

    monkeypatch.setattr(research_routes, "pixel_read_page", fake_pixel)
    r = client.post("/api/research/pixel-read",
                    json={"url": TABLE_URL, "question": QUESTION}, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "ok"
    assert body["vision_text"] == VISION_TEXT
    assert body["tile_count"] == 3
    assert base64.b64decode(body["tiles"][0]["image_b64"])[:8] == b"\x89PNG\r\n\x1a\n"


def test_pixel_read_endpoint_rejects_loopback(client):
    h = _auth_headers(client)
    _enable_pixel_rag(client, h)
    # Real validator, no monkeypatch: loopback is a 422 before any
    # browser launch.
    r = client.post("/api/research/pixel-read",
                    json={"url": "http://127.0.0.1:9/x", "question": QUESTION},
                    headers=h)
    assert r.status_code == 422, r.text


# ------------------------------------------------------- API: caption endpoint

def test_caption_endpoint_awaiting_without_model(real_pil, client, monkeypatch):
    h = _auth_headers(client)

    async def no_reader(db, user_id=None):
        return None, None

    monkeypatch.setattr(pixel_rag, "vision_reader", no_reader)
    r = client.post("/api/image/caption",
                    json={"image_b64": _tiny_png_b64(), "alt": "sales chart"},
                    headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["caption"] is None
    assert body["caption_status"] == "awaiting_vision_model"
    assert body["alt"] == "sales chart"
    assert body["model_id"] is None


def test_caption_endpoint_fills_with_vision(real_pil, client, monkeypatch):
    h = _auth_headers(client)

    async def fake_vision(messages):
        return "A bar chart of quarterly revenue by region."

    async def reader(db, user_id=None):
        return "mock-vision", fake_vision

    monkeypatch.setattr(pixel_rag, "vision_reader", reader)
    r = client.post("/api/image/caption",
                    json={"image_b64": _tiny_png_b64(), "alt": "sales chart"},
                    headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["caption"] == "A bar chart of quarterly revenue by region."
    assert body["caption_status"] == "captioned"
    assert body["model_id"] == "mock-vision"


# ------------------------------------------------------- research: non-vacuity

def _fake_search_factory(urls_by_query=None):
    async def fake_search(query, *, provider):
        slug = "".join(c if c.isalnum() else "-" for c in query.lower())[:40]
        if urls_by_query is not None:
            return urls_by_query(query)
        return [{"title": f"Result about {query}",
                 "url": f"https://example.com/{slug}-a",
                 "snippet": "evidence about the topic"}]

    return fake_search


def _create_job(client, h, question=QUESTION, breadth=2, depth=2):
    r = client.post("/api/research/jobs",
                    json={"question": question, "breadth": breadth,
                          "depth": depth, "word_budget": 2000},
                    headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def _run_job(client, h, job_id, **run_kwargs):
    r = client.post(f"/api/research/jobs/{job_id}/run",
                    json=run_kwargs or {}, headers=h)
    assert r.status_code == 200, r.text
    done = r.json()
    assert done["status"] == "done", done
    return done


def test_research_pixel_read_recovers_table_number(client, monkeypatch):
    """The number exists ONLY in the table the text fetch lost: the
    run with the pixel reader recovers it into the source + learnings;
    the control run without the reader has it nowhere."""
    h = _auth_headers(client)
    _enable_pixel_rag(client, h)

    async def fake_search(query, *, provider):
        return [{"title": "Quarterly report", "url": TABLE_URL,
                 "snippet": "Quarterly report (table inside)"}]

    async def fake_fetch(url):
        assert url == TABLE_URL
        return THIN_TEXT  # thin, and the number 4.2M is NOT in it

    async def fake_pixel(url, question, **kwargs):
        return {"status": "ok", "url": url, "tiles": [],
                "tile_count": 2, "truncated": False,
                "page_width": 1280, "page_height": 1800,
                "vision_model": "mock-vision", "vision_text": VISION_TEXT,
                "error": None}

    monkeypatch.setattr(research_routes, "_default_search", fake_search)
    monkeypatch.setattr(research_routes, "_default_fetch", fake_fetch)
    monkeypatch.setattr(research_routes, "pixel_read_page", fake_pixel)

    job = _create_job(client, h)
    done = _run_job(client, h, job["id"], pixel_read=True)
    assert done["sources"], "no sources"
    source = done["sources"][0]
    assert "4.2M" in source["text"], source["text"]
    assert "[Screenshot read" in source["text"]
    assert "mock-vision" in source["text"]
    assert source["pixel"]["status"] == "ok"
    assert source["pixel"]["tiles"] == 2
    assert "image_b64" not in json.dumps(source["pixel"]), \
        "tile bytes must never land in sources"
    assert "png_bytes" not in json.dumps(source["pixel"]), \
        "tile bytes must never land in sources"
    learnings_text = " ".join(item.get("text", "") for item in done["learnings"])
    assert "4.2M" in learnings_text

    # Control: the same fixtures, no pixel reader — the number is nowhere.
    job2 = _create_job(client, h)
    done2 = _run_job(client, h, job2["id"])
    all_text = json.dumps(done2["sources"]) + json.dumps(done2["learnings"])
    assert "4.2M" not in all_text
    assert "pixel" not in json.dumps(done2["sources"])


def test_research_pixel_failure_degrades_to_text(client, monkeypatch):
    """A pixel reader that raises leaves the job done, the source
    text-only, and no number invented."""
    h = _auth_headers(client)
    _enable_pixel_rag(client, h)

    async def fake_search(query, *, provider):
        return [{"title": "Quarterly report", "url": TABLE_URL,
                 "snippet": "Quarterly report (table inside)"}]

    async def fake_fetch(url):
        return THIN_TEXT

    async def failing_pixel(url, question, **kwargs):
        raise RuntimeError("browser exploded")

    monkeypatch.setattr(research_routes, "_default_search", fake_search)
    monkeypatch.setattr(research_routes, "_default_fetch", fake_fetch)
    monkeypatch.setattr(research_routes, "pixel_read_page", failing_pixel)

    job = _create_job(client, h)
    done = _run_job(client, h, job["id"], pixel_read=True)
    source = done["sources"][0]
    assert source["text"] == THIN_TEXT
    assert "4.2M" not in json.dumps(done["sources"])
    assert source["pixel"]["status"] == "pixel_failed"
    assert source["pixel"]["attempted"] is True


def test_research_pixel_skipped_for_rich_text(client, monkeypatch):
    """The thin-text trigger: a text-rich source never calls the reader."""
    h = _auth_headers(client)
    _enable_pixel_rag(client, h)
    calls: list[str] = []

    async def fake_search(query, *, provider):
        return [{"title": "Long report", "url": TABLE_URL,
                 "snippet": "long report"}]

    async def fake_fetch(url):
        return "Revenue analysis. " * 200  # ~3600 chars: not thin

    async def counting_pixel(url, question, **kwargs):
        calls.append(url)
        return {"status": "ok", "url": url, "tiles": [], "tile_count": 1,
                "truncated": False, "vision_model": "mock-vision",
                "vision_text": VISION_TEXT, "error": None}

    monkeypatch.setattr(research_routes, "_default_search", fake_search)
    monkeypatch.setattr(research_routes, "_default_fetch", fake_fetch)
    monkeypatch.setattr(research_routes, "pixel_read_page", counting_pixel)

    job = _create_job(client, h)
    done = _run_job(client, h, job["id"], pixel_read=True)
    assert calls == [], "pixel reader must not run for text-rich sources"
    assert "pixel" not in json.dumps(done["sources"])
    assert "4.2M" not in json.dumps(done["sources"])


def test_research_pixel_attempts_capped_per_run(client, monkeypatch):
    """Four thin URLs across the breadth round, cap 3: exactly three
    pixel attempts, no more."""
    h = _auth_headers(client)
    _enable_pixel_rag(client, h)
    calls: list[str] = []

    async def fake_search(query, *, provider):
        slug = "".join(c if c.isalnum() else "-" for c in query.lower())[:30]
        return [
            {"title": f"Result {slug}-a",
             "url": f"https://example.com/{slug}-a", "snippet": "thin"},
            {"title": f"Result {slug}-b",
             "url": f"https://example.com/{slug}-b", "snippet": "thin"},
        ]

    async def fake_fetch(url):
        return THIN_TEXT

    async def counting_pixel(url, question, **kwargs):
        calls.append(url)
        return {"status": "ok", "url": url, "tiles": [], "tile_count": 1,
                "truncated": False, "vision_model": "mock-vision",
                "vision_text": VISION_TEXT, "error": None}

    monkeypatch.setattr(research_routes, "_default_search", fake_search)
    monkeypatch.setattr(research_routes, "_default_fetch", fake_fetch)
    monkeypatch.setattr(research_routes, "pixel_read_page", counting_pixel)

    job = _create_job(client, h, breadth=2, depth=1)
    done = _run_job(client, h, job["id"], pixel_read=True)
    assert len(calls) == 3, f"expected exactly 3 pixel attempts, got {len(calls)}: {calls}"
    assert len(set(calls)) == 3  # each URL attempted once
    assert done["status"] == "done"


def test_run_with_pixel_read_but_setting_off_is_403(client, monkeypatch):
    h = _auth_headers(client)

    async def fake_search(query, *, provider):
        return [{"title": "Quarterly report", "url": TABLE_URL,
                 "snippet": "Quarterly report (table inside)"}]

    async def fake_fetch(url):
        return THIN_TEXT

    monkeypatch.setattr(research_routes, "_default_search", fake_search)
    monkeypatch.setattr(research_routes, "_default_fetch", fake_fetch)
    job = _create_job(client, h)
    r = client.post(f"/api/research/jobs/{job['id']}/run",
                    json={"pixel_read": True}, headers=h)
    assert r.status_code == 403, r.text
    assert "Pixel RAG is off" in r.json()["detail"]
