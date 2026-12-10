"""Phase 3 P3-24 — annotated SVG overlays on images (reference #85, sketchvlm).

Covers: adaptive coordinate grid + grid-token binding, gridded PNG
render, stroke validation (every rejection class), SVG rendering under
the diagram style rules (1px hairlines, one accent, 4px label snap),
standalone annotated-SVG re-render, stepwise one-stroke-per-turn
sessions, overlay save/load through the API, ownership, and the
non-destructive guarantee (source bytes byte-identical after every
overlay operation).

Non-vacuity: an out-of-bounds stroke and a grid-ungrounded stroke are
rejected (never rendered); a stepwise turn carrying two strokes is
rejected; the source-bytes test fails if any overlay path rewrites the
source file (it hashes the served bytes before and after).
"""
from __future__ import annotations

import asyncio
import hashlib
import os
import struct
import sys
import zlib
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.diagrams import DEFAULT_ACCENT  # noqa: E402
from backend.image_overlays import (  # noqa: E402
    MAX_STROKES,
    OverlayError,
    append_stepwise_turn,
    compute_grid,
    grid_token_for,
    image_dimensions,
    new_stepwise_session,
    render_annotated_svg,
    render_grid_png,
    render_overlay_svg,
    validate_strokes,
)
from backend.main import create_app  # noqa: E402
from backend.ratelimit_redis import reset_rate_limit_store_for_testing  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

# tests/conftest.py stubs PIL (for the OCR tests) with a module that has
# no Image.new/open — every test in this file needs the real Pillow, so
# the conftest `real_pil` fixture is applied file-wide (same pattern as
# tests/test_vision.py) and the backend imports PIL lazily inside its
# functions. The fixture PNGs below are therefore encoded with the
# stdlib only, never with PIL at module level.
pytest.importorskip("PIL")


@pytest.fixture(autouse=True)
def _use_real_pil(real_pil):
    yield


def _png_bytes(width=800, height=600) -> bytes:
    """A real PNG (solid white) encoded with the stdlib only."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        out = kind + data
        return struct.pack(">I", len(data)) + out + struct.pack(">I", zlib.crc32(out) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    raw = b"".join(b"\x00" + b"\xff\xff\xff" * width for _ in range(height))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


PNG_800 = _png_bytes()


def _token(media_id="abcdef012345", width=800, height=600):
    return grid_token_for(media_id, compute_grid(width, height))


ARROW = {"id": "a1", "kind": "arrow", "points": [[100, 100], [300, 200]], "label": "Start here"}
OUTLINE = {"id": "o1", "kind": "outline", "points": [[450, 120], [650, 320]], "label": "Dial"}
LABEL = {"id": "l1", "kind": "label", "points": [[500, 500]], "label": "Baseline"}


# --------------------------------------------------------------------- grid


def test_grid_adapts_to_resolution_with_min_cell():
    grid = compute_grid(800, 600)
    assert (grid["cols"], grid["rows"]) == (40, 30)  # 800/20, 600/20
    assert grid["cell_w"] == 20.0 and grid["cell_h"] == 20.0
    small = compute_grid(100, 80)
    assert (small["cols"], small["rows"]) == (5, 4)  # coarser, never <20px cells
    tiny = compute_grid(10, 10)
    assert (tiny["cols"], tiny["rows"]) == (1, 1)


def test_grid_rejects_bad_dimensions():
    for width, height in ((0, 600), (800, 0), (-5, 600)):
        with pytest.raises(OverlayError):
            compute_grid(width, height)


def test_grid_token_binds_image_and_grid():
    grid = compute_grid(800, 600)
    first = grid_token_for("abcdef012345", grid)
    assert first == grid_token_for("abcdef012345", compute_grid(800, 600))
    assert first != grid_token_for("abcdef012346", grid)  # another image
    assert first != grid_token_for("abcdef012345", compute_grid(801, 600))


def test_image_dimensions_and_grid_png_round_trip():
    assert image_dimensions(PNG_800) == (800, 600)
    grid = compute_grid(800, 600)
    gridded = render_grid_png(PNG_800, grid)
    assert gridded != PNG_800  # the grid is drawn on
    assert image_dimensions(gridded) == (800, 600)
    assert gridded[:8] == b"\x89PNG\r\n\x1a\n"
    with pytest.raises(OverlayError):
        image_dimensions(b"not an image at all")


# ------------------------------------------------------------------ strokes


def test_validate_accepts_all_kinds():
    strokes = validate_strokes(
        [ARROW, OUTLINE, LABEL, {"id": "m1", "kind": "marker", "points": [[10, 10]], "label": None}],
        grid_token=_token(),
    )
    assert [s["kind"] for s in strokes] == ["arrow", "outline", "label", "marker"]
    assert strokes[0]["label"] == "Start here"


def test_validate_rejects_ungrounded_strokes():
    # Non-vacuity: no grid token (or a token for another image) means
    # the strokes were never grounded — they must never render.
    with pytest.raises(OverlayError, match="grid_token"):
        validate_strokes([ARROW], grid_token=None)
    with pytest.raises(OverlayError, match="grid_token"):
        validate_strokes([ARROW], grid_token="")
    # A token for a different grid is caught at the API layer (see the
    # API tests); here the unit contract is that the token is required.


def test_validate_rejects_out_of_bounds_stroke():
    # Non-vacuity: an out-of-bounds stroke is rejected, never rendered.
    for bad in (
        {"kind": "arrow", "points": [[100, 100], [1001, 200]]},
        {"kind": "arrow", "points": [[-1, 100], [300, 200]]},
        {"kind": "label", "points": [[500, 5001]], "label": "Nope"},
    ):
        with pytest.raises(OverlayError, match="out of bounds"):
            validate_strokes([bad], grid_token=_token())


def test_validate_rejects_bad_shapes():
    cases = [
        ([{"kind": "squiggle", "points": [[1, 1]]}], "unknown kind"),
        ([{"kind": "arrow", "points": [[1, 1]]}], "exactly 2 points"),
        ([{"kind": "label", "points": [[1, 1], [2, 2]], "label": "x"}], "exactly 1 point"),
        ([{"kind": "label", "points": [[1, 1]]}], "needs label text"),
        ([{"kind": "arrow", "points": [[1.5, 1], [2, 2]]}], "must be integers"),
        ([{"kind": "arrow", "points": [["1", 1], [2, 2]]}], "must be numbers"),
        ([{"id": "d", "kind": "arrow", "points": [[1, 1], [2, 2]]},
          {"id": "d", "kind": "arrow", "points": [[3, 3], [4, 4]]}], "duplicate stroke id"),
        ([{"kind": "label", "points": [[1, 1]], "label": "x" * 121}], "too long"),
        ("not a list", "must be a list"),
        ([{"kind": "marker", "points": [[1, 1]]}] * (MAX_STROKES + 1), "at most"),
    ]
    for strokes, match in cases:
        with pytest.raises(OverlayError, match=match):
            validate_strokes(strokes, grid_token=_token())


# -------------------------------------------------------------------- render


def test_render_svg_obeys_diagram_style_rules():
    svg = render_overlay_svg(
        [ARROW, OUTLINE, LABEL], width=800, height=600, accent=DEFAULT_ACCENT
    )
    assert svg.startswith('<svg xmlns="http://www.w3.org/2000/svg"')
    assert 'viewBox="0 0 800 600"' in svg
    assert 'stroke-width="1"' in svg  # 1px hairlines
    assert 'vector-effect="non-scaling-stroke"' in svg
    assert svg.count(DEFAULT_ACCENT) >= 1  # the one accent
    # No other hex colour anywhere: one accent, nothing else.
    import re

    colours = set(re.findall(r"#[0-9a-fA-F]{6}", svg))
    assert colours == {DEFAULT_ACCENT}, f"extra colours: {colours}"
    for label in ("Start here", "Dial", "Baseline"):
        assert label in svg
    # Label anchors sit on the 4px grid.
    for m in re.finditer(r'<text x="([\d.]+)" y="([\d.]+)"', svg):
        assert float(m.group(1)) % 4 == 0, m.group(0)
        assert float(m.group(2)) % 4 == 0, m.group(0)


def test_render_svg_escapes_labels():
    svg = render_overlay_svg(
        [{"kind": "label", "points": [[100, 100]], "label": "<script>alert(1)</script>"}],
        width=800, height=600,
    )
    assert "<script>" not in svg
    assert "&lt;script&gt;" in svg


def test_render_annotated_svg_embeds_image_and_strokes():
    svg = render_annotated_svg(
        PNG_800, "image/png", [ARROW, LABEL], grid=compute_grid(800, 600)
    )
    assert svg.startswith('<?xml version="1.0" encoding="UTF-8"?>')
    assert 'xlink:href="data:image/png;base64,' in svg
    assert "Start here" in svg and "Baseline" in svg
    assert 'stroke-width="1"' in svg
    with pytest.raises(OverlayError):
        render_annotated_svg(PNG_800, "image/tiff", [ARROW], grid=compute_grid(800, 600))
    with pytest.raises(OverlayError):
        render_overlay_svg([ARROW], width=800, height=600, accent="red")


def test_render_restyles_without_model():
    first = render_overlay_svg([ARROW], width=800, height=600, accent="#111111")
    second = render_overlay_svg([ARROW], width=800, height=600, accent="#222222")
    assert "#111111" in first and "#222222" not in first
    assert "#222222" in second and "#111111" not in second
    # Same strokes, only the accent changed.
    assert first.replace("#111111", "#222222") == second


# ----------------------------------------------------------------- stepwise


def test_stepwise_appends_exactly_one_stroke_per_turn():
    session = new_stepwise_session(media_id="abcdef012345", grid_token=_token())
    assert session["turns"] == 0 and session["strokes"] == []
    session = append_stepwise_turn(session, ARROW)
    assert session["turns"] == 1 and len(session["strokes"]) == 1
    session = append_stepwise_turn(session, LABEL)
    assert session["turns"] == 2 and len(session["strokes"]) == 2
    assert [s["id"] for s in session["strokes"]] == ["a1", "l1"]


def test_stepwise_rejects_two_strokes_in_one_turn():
    # Non-vacuity: a turn is exactly one stroke object, never a list.
    session = new_stepwise_session(media_id="abcdef012345", grid_token=_token())
    with pytest.raises(OverlayError, match="exactly one stroke"):
        append_stepwise_turn(session, [ARROW, LABEL])
    assert session["turns"] == 0 and session["strokes"] == []


def test_stepwise_rejects_bad_turn_and_caps_turns():
    session = new_stepwise_session(
        media_id="abcdef012345", grid_token=_token(), max_turns=1
    )
    session = append_stepwise_turn(session, ARROW)
    with pytest.raises(OverlayError, match="complete"):
        append_stepwise_turn(session, LABEL)
    with pytest.raises(OverlayError):
        new_stepwise_session(media_id="abcdef012345", grid_token=_token(), max_turns=21)
    capped = new_stepwise_session(media_id="abcdef012345", grid_token=_token(), max_turns=2)
    capped = append_stepwise_turn(capped, ARROW)
    with pytest.raises(OverlayError, match="duplicate stroke id"):
        append_stepwise_turn(capped, dict(ARROW))
    bad = new_stepwise_session(media_id="abcdef012345", grid_token=_token())
    with pytest.raises(OverlayError, match="out of bounds"):
        append_stepwise_turn(bad, {"kind": "arrow", "points": [[0, 0], [2000, 0]]})


# ---------------------------------------------------------------------- API


def _api_client(tmp_path, monkeypatch):
    from backend.config import settings

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/test.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    reset_engine_for_testing()
    reset_rate_limit_store_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


@pytest.fixture
def client(tmp_path, monkeypatch):
    return _api_client(tmp_path, monkeypatch)


def _auth_headers(client, username="p324_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


def _upload_image(client, headers, data=PNG_800, filename="test.png"):
    r = client.post(
        "/api/media/upload",
        files={"file": (filename, data, "image/png")},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _source_hash(client, headers, media_id):
    r = client.get(f"/api/media/{media_id}", headers=headers)
    assert r.status_code == 200, r.text
    return hashlib.sha256(r.content).hexdigest()


def test_api_grid_and_grid_png(client):
    headers = _auth_headers(client)
    media_id = _upload_image(client, headers)
    r = client.get(f"/api/images/{media_id}/grid", headers=headers)
    assert r.status_code == 200, r.text
    grid = r.json()
    assert (grid["width"], grid["height"]) == (800, 600)
    assert (grid["cols"], grid["rows"]) == (40, 30)
    assert len(grid["grid_token"]) == 32
    r = client.get(f"/api/images/{media_id}/grid.png", headers=headers)
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    assert image_dimensions(r.content) == (800, 600)
    assert r.content != PNG_800  # gridded copy, not the source
    assert client.get("/api/images/000000000000/grid", headers=headers).status_code == 404


def test_api_save_requires_grounded_token(client):
    headers = _auth_headers(client)
    media_id = _upload_image(client, headers)
    token = client.get(f"/api/images/{media_id}/grid", headers=headers).json()["grid_token"]
    base = f"/api/images/{media_id}/overlays"
    # No token at all.
    assert client.post(base, json={"strokes": [ARROW]}, headers=headers).status_code == 422
    # A token for another image / grid.
    assert client.post(
        base, json={"strokes": [ARROW], "grid_token": "0" * 32}, headers=headers
    ).status_code == 422
    # Grounded token, but an out-of-bounds stroke: rejected, never saved.
    bad = dict(ARROW, points=[[0, 0], [1001, 0]])
    assert client.post(
        base, json={"strokes": [bad], "grid_token": token}, headers=headers
    ).status_code == 422
    assert client.get(base, headers=headers).json()["strokes"] == []


def test_api_overlay_round_trip_and_clear(client):
    headers = _auth_headers(client)
    media_id = _upload_image(client, headers)
    token = client.get(f"/api/images/{media_id}/grid", headers=headers).json()["grid_token"]
    base = f"/api/images/{media_id}/overlays"
    assert client.get(base, headers=headers).json()["strokes"] == []
    r = client.post(
        base, json={"strokes": [ARROW, OUTLINE, LABEL], "grid_token": token}, headers=headers
    )
    assert r.status_code == 200, r.text
    assert [s["id"] for s in r.json()["strokes"]] == ["a1", "o1", "l1"]
    assert [s["id"] for s in client.get(base, headers=headers).json()["strokes"]] == [
        "a1", "o1", "l1",
    ]
    # Saving an empty list clears the overlay.
    assert client.post(
        base, json={"strokes": [], "grid_token": token}, headers=headers
    ).status_code == 200
    assert client.get(base, headers=headers).json()["strokes"] == []


def test_api_overlay_never_modifies_source_bytes(client):
    # Non-vacuity: hash the served source before and after every overlay
    # operation — if any path rewrote the file, this fails.
    headers = _auth_headers(client)
    media_id = _upload_image(client, headers)
    before = _source_hash(client, headers, media_id)
    token = client.get(f"/api/images/{media_id}/grid", headers=headers).json()["grid_token"]
    assert client.get(f"/api/images/{media_id}/grid.png", headers=headers).status_code == 200
    assert client.post(
        f"/api/images/{media_id}/overlays",
        json={"strokes": [ARROW, LABEL], "grid_token": token},
        headers=headers,
    ).status_code == 200
    assert client.post(
        f"/api/images/{media_id}/overlays/render",
        json={},
        headers=headers,
    ).status_code == 200
    assert _source_hash(client, headers, media_id) == before


def test_api_render_restyles_without_model(client):
    headers = _auth_headers(client)
    media_id = _upload_image(client, headers)
    token = client.get(f"/api/images/{media_id}/grid", headers=headers).json()["grid_token"]
    base = f"/api/images/{media_id}/overlays"
    client.post(base, json={"strokes": [ARROW], "grid_token": token}, headers=headers)
    r = client.post(base + "/render", json={"accent": "#123456"}, headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert "#123456" in body["svg"] and "Start here" in body["svg"]
    assert body["svg"].startswith('<?xml version="1.0" encoding="UTF-8"?>')
    assert 'xlink:href="data:image/png;base64,' in body["svg"]
    # Default render uses the single diagram accent; strokes unchanged.
    default = client.post(base + "/render", json={}, headers=headers).json()
    assert DEFAULT_ACCENT in default["svg"]
    assert [s["id"] for s in default["strokes"]] == ["a1"]
    assert client.post(base + "/render", json={"accent": "red"}, headers=headers).status_code == 422


def test_api_stepwise_session_flow(client):
    headers = _auth_headers(client)
    media_id = _upload_image(client, headers)
    base = f"/api/images/{media_id}/overlays/sessions"
    r = client.post(base, json={"max_turns": 2}, headers=headers)
    assert r.status_code == 200, r.text
    session = r.json()
    assert session["turns"] == 0 and session["strokes"] == []
    sid = session["session_id"]
    # Turn 1: exactly one stroke.
    r = client.post(f"{base}/{sid}/turn", json={"stroke": ARROW}, headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["turns"] == 1 and len(r.json()["strokes"]) == 1
    # A turn with no stroke, or with a list, is rejected.
    assert client.post(f"{base}/{sid}/turn", json={}, headers=headers).status_code == 422
    assert client.post(
        f"{base}/{sid}/turn", json={"stroke": [ARROW, LABEL]}, headers=headers
    ).status_code == 422
    # Turn 2: the second stroke; the session is now complete.
    r = client.post(f"{base}/{sid}/turn", json={"stroke": LABEL}, headers=headers)
    assert r.json()["turns"] == 2 and len(r.json()["strokes"]) == 2
    assert client.post(f"{base}/{sid}/turn", json={"stroke": OUTLINE}, headers=headers).status_code == 422
    # Session state reads back; unknown session 404s.
    assert client.get(f"{base}/{sid}", headers=headers).json()["turns"] == 2
    assert client.get(f"{base}/000000000000", headers=headers).status_code == 404
    assert client.post(base, json={"max_turns": 21}, headers=headers).status_code == 422


def test_api_overlay_ownership(client):
    # Registration only creates the first account, so seed the second
    # account directly in the DB, then log in (the Phase 2 precedent).
    import secrets

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User

    headers = _auth_headers(client, "p324_owner")

    async def _seed():
        async with AsyncSessionLocal() as db:
            salt = secrets.token_hex(16)
            db.add(User(username="p324_other", password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()

    asyncio.run(_seed())
    other_client = TestClient(client.app)
    other_client.__enter__()
    r = other_client.post("/api/auth/login",
                          json={"username": "p324_other", "password": "StrongPass123!"})
    assert r.status_code == 200, r.text
    data = r.json()
    other = {"Authorization": f"Bearer {data['access_token']}",
             "X-CSRF-Token": data["csrf_token"]}
    media_id = _upload_image(client, headers)
    # The other account uses its own client: the first client's cookie
    # jar still carries the owner's session.
    for path in (
        f"/api/images/{media_id}/grid",
        f"/api/images/{media_id}/overlays",
    ):
        assert other_client.get(path, headers=other).status_code == 404
    token = client.get(f"/api/images/{media_id}/grid", headers=headers).json()["grid_token"]
    assert other_client.post(
        f"/api/images/{media_id}/overlays",
        json={"strokes": [ARROW], "grid_token": token},
        headers=other,
    ).status_code == 404
    assert client.get("/api/images/000000000000/overlays", headers=headers).status_code == 404
