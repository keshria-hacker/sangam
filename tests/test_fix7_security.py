"""FIX7-SEC regression tests (phases stopped, fix only).

Pins the round-7 security fixes: artifact-JSON style XSS sinks
(spreadsheet/poster/slides/tabs), vision pixel cap, XML ENTITY
refusal, OAuth state key material, benchmark owner scoping,
attachment cache headers, HF body/disk caps, OpenSearch hardening,
password-change credential revocation. Every credential synthetic.
See docs/planning/fix7/FIX7-SEC.md.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import io
import json
import os
import struct
import subprocess
import sys
import zlib
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/a.db")
    reset_engine_for_testing()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    return TestClient(create_app())


def _register(client, username="fix7_user"):
    r = client.post("/api/auth/register",
                    json={"username": username,
                          "password": "StrongPass123!"})
    assert r.status_code in (200, 201), r.text
    return r.json()


def _headers(auth):
    return {"Authorization": f"Bearer {auth['access_token']}",
            "X-CSRF-Token": auth["csrf_token"]}


# ------------------------------------------------ artifact-JSON style XSS

def test_spreadsheet_conditional_colours_sanitised():
    script = """
import { safeColour, conditionalStyles }
  from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const evil = 'red" onmouseover="alert(1)';
const sheet = { name: 'S', cells: {}, conditional: [
  { kind: 'top10', range: 'A1:A2', values: [], rank: 2,
    fill: evil, font: '#006100', bold: true },
  { kind: 'data_bar', range: 'B1:B2', values: [], colour: evil,
    axis_colour: evil,
    min: { type: 'num', value: '0' }, max: { type: 'num', value: '100' } },
  { kind: 'colour_scale', range: 'C1:C2', values: [],
    stops: [{ type: 'min', colour: evil },
            { type: 'max', colour: '#63be7b' }] },
]};
const styles = conditionalStyles(sheet, { A1: 5, A2: 6, B1: 1, B2: 2,
  C1: 0, C2: 10 });
console.log(JSON.stringify({
  safe: [safeColour('#ffc7ce'), safeColour('red'),
         safeColour('rgb(1, 2, 3)'), safeColour(evil),
         safeColour('url(javascript:x)'), safeColour(42)],
  styles,
}));
"""
    out = subprocess.run(["node", "--input-type=module", "-e", script],
                         check=False, cwd=_ROOT, capture_output=True,
                         text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    got = json.loads(out.stdout.strip().splitlines()[-1])
    assert got["safe"] == ["#ffc7ce", "red", "rgb(1, 2, 3)",
                           None, None, None]
    blob = json.dumps(got["styles"])
    assert "onmouseover" not in blob
    assert got["styles"]["A1"]["font"] == "#006100"
    assert "fill" not in got["styles"]["A1"]
    assert got["styles"]["B2"]["bar"]["colour"] == "#638EC6"


def test_poster_slide_tab_renderers_escape_artifact_fields():
    poster = (_ROOT / "mainfiles/frontend/js/features/design"
              / "poster-canvas.js").read_text(encoding="utf-8")
    for needle in ("safePosterColour(layer.color",
                   "safePosterColour(layer.fill",
                   "safePosterNumber(layer.x",
                   "['left', 'center', 'right'].includes(layer.align)",
                   "['fill', 'cover', 'contain'].includes(layer.fit)"):
        assert needle in poster, needle
    assert "font-size:${layer.font_size}" not in poster
    assert "color:${layer.color}" not in poster

    slides = (_ROOT / "mainfiles/frontend/js/features/create"
              / "slide_editor.js").read_text(encoding="utf-8")
    assert 'data-block="${escapeHtml(block.id)}"' in slides
    assert 'data-block="${block.id}"' not in slides
    assert "safeNum(block.x" in slides
    assert "['left', 'center', 'right'].includes(block.align)" in slides

    tabs = (_ROOT / "mainfiles/frontend/js/features/tabs"
            / "tabs.js").read_text(encoding="utf-8")
    assert "${escapeHtml(t.title)}" in tabs
    assert "<span>${t.title}</span>" not in tabs

    sheet = (_ROOT / "mainfiles/frontend/js/features/create"
             / "spreadsheet.js").read_text(encoding="utf-8")
    assert 'data-merge="${escapeHtml(merge.area)}"' in sheet


# ------------------------------------------------------- vision pixel cap

def _png_with_dimensions(width, height):
    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IEND", b""))


def test_vision_analyze_refuses_declared_pixel_bomb(real_pil):
    from backend.vision.analysis import analyze_image

    with pytest.raises(ValueError, match="40 megapixels"):
        analyze_image(_png_with_dimensions(10000, 5000))


def test_vision_analyze_still_reads_small_image(real_pil):
    from backend.vision.analysis import analyze_image

    buf = io.BytesIO()
    real_pil.new("RGB", (4, 3), (10, 20, 30)).save(buf, "PNG")
    result = analyze_image(buf.getvalue())
    assert result["width"] == 4 and result["height"] == 3


# ------------------------------------------------------------ XML entities

_ENTITY = (b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY x "boom">]>'
           b"<r>&x;</r>")


def test_remote_xml_parsers_refuse_entities():
    from backend.caldav_sync import CalDavError, parse_report
    from backend.kb_sync import WatchedFolderError, parse_feed_entries
    from backend.url_seeder import SeederError, parse_sitemap

    with pytest.raises(WatchedFolderError):
        parse_feed_entries(_ENTITY)
    with pytest.raises(SeederError):
        parse_sitemap(_ENTITY)
    with pytest.raises(CalDavError):
        parse_report(_ENTITY.decode(), "https://example.invalid/cal/")


def test_remote_xml_parsers_still_read_normal_input():
    from backend.url_seeder import parse_sitemap

    pages, children = parse_sitemap(
        b'<?xml version="1.0"?>'
        b'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        b"<url><loc>https://example.invalid/a</loc></url></urlset>")
    assert pages == ["https://example.invalid/a"] and children == []


# ------------------------------------------------------- OAuth state keys

def test_oauth_state_not_forgeable_with_old_known_fallback(monkeypatch):
    from backend import connectors
    from backend.config import settings

    monkeypatch.setattr(settings, "MASTER_KEY", "")
    state = connectors.make_state("github", "user-1")
    nonce, _sig = state.split(".", 1)
    forged_sig = hmac.new(
        hashlib.sha256(b"sangam-dev-fallback").digest(),
        f"{nonce}:github:user-1".encode(), hashlib.sha256).hexdigest()
    assert connectors.verify_state(f"{nonce}.{forged_sig}") is None
    # The genuine state still verifies (single-use).
    assert connectors.verify_state(state) == ("github", "user-1")
    assert connectors.verify_state(state) is None


# -------------------------------------------------- benchmark owner scope

def test_benchmark_list_shows_only_own_runs(tmp_path, monkeypatch):
    from backend.database import AsyncSessionLocal
    from backend.model_fit_models import ModelBenchmark
    from backend.models import User

    client = _client(tmp_path, monkeypatch)
    auth = _register(client)

    async def _seed():
        async with AsyncSessionLocal() as db:
            me = (await db.execute(
                User.__table__.select())).first()
            db.add_all([
                ModelBenchmark(id="b-mine", user_id=me.id,
                               model_id="m1", prompt="my words"),
                ModelBenchmark(id="b-other", user_id="someone-else",
                               model_id="m1", prompt="their words"),
                ModelBenchmark(id="b-legacy", user_id=None,
                               model_id="m1", prompt="legacy words"),
            ])
            await db.commit()

    asyncio.run(_seed())
    r = client.get("/api/models/benchmarks", headers=_headers(auth))
    assert r.status_code == 200, r.text
    # FIX41-C: the light list omits prompt entirely; owner scope
    # is pinned by id — only my run is listed.
    rows = r.json()["benchmarks"]
    assert [b["id"] for b in rows] == ["b-mine"]
    assert all("prompt" not in b for b in rows)


# ------------------------------------------------ attachment cache headers

def test_private_exports_are_no_store(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    auth = _register(client)
    for path in ("/api/user/data-export", "/api/calendar/export.ics"):
        r = client.get(path, headers=_headers(auth))
        assert r.status_code == 200, (path, r.text)
        assert r.headers.get("cache-control") == "private, no-store", path


# ------------------------------------------------------------- HF caps

class _FakeStreamResponse:
    status_code = 200

    def __init__(self, chunks):
        self._chunks = chunks

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def raise_for_status(self):
        return None

    def iter_bytes(self, _size):
        yield from self._chunks


def test_hf_download_stops_at_published_size(tmp_path, monkeypatch):
    from backend import local_engines

    monkeypatch.setattr(
        local_engines.httpx, "stream",
        lambda *_a, **_k: _FakeStreamResponse([b"GGUF" + b"x" * 100]))
    with pytest.raises(ValueError, match="published size"):
        local_engines.download_hf_file(
            "owner/repo", "model.gguf", tmp_path, expected_size=10)
    assert not list(tmp_path.glob("*.part"))


# ------------------------------------------------------------ OpenSearch

def test_opensearch_suggest_literal_and_private(tmp_path, monkeypatch):
    from backend.database import AsyncSessionLocal
    from backend.models import Chat, User

    client = _client(tmp_path, monkeypatch)
    auth = _register(client)

    async def _seed():
        async with AsyncSessionLocal() as db:
            me = (await db.execute(User.__table__.select())).first()
            db.add_all([
                Chat(id="c1fix7", title="100% done plan", owner_id=me.id),
                Chat(id="c2fix7", title="1000 other things",
                     owner_id=me.id),
            ])
            await db.commit()

    asyncio.run(_seed())
    r = client.get("/api/opensearch-suggest",
                   params={"q": "100%"}, headers=_headers(auth))
    assert r.status_code == 200, r.text
    assert r.headers.get("cache-control") == "private, no-store"
    assert r.json()[1] == ["100% done plan"]


# ------------------------------------------- password-change revocation

def test_change_password_revokes_devices_and_pats(tmp_path, monkeypatch):
    from backend.account_security_models import PersonalApiToken
    from backend.database import AsyncSessionLocal
    from backend.lan_pairing import PairedDevice
    from backend.models import User
    from sqlalchemy import select

    client = _client(tmp_path, monkeypatch)
    auth = _register(client)

    async def _seed():
        async with AsyncSessionLocal() as db:
            me = (await db.execute(User.__table__.select())).first()
            db.add_all([
                PairedDevice(
                    id="dev-fix7", user_id=me.id,
                    token_hash=hashlib.sha256(b"synthetic").hexdigest(),
                    expires_at=datetime.now(UTC) + timedelta(days=30)),
                PersonalApiToken(
                    id="pat-fix7", user_id=me.id, name="synthetic",
                    token_hash=hashlib.sha256(b"synthetic2").hexdigest(),
                    prefix="sg_pat_x"),
            ])
            await db.commit()

    asyncio.run(_seed())
    r = client.post("/api/auth/change-password",
                    json={"current_password": "StrongPass123!",
                          "new_password": "EvenStronger456!"},
                    headers=_headers(auth))
    assert r.status_code == 200, r.text
    assert r.json()["devices_revoked"] == 1

    async def _check():
        async with AsyncSessionLocal() as db:
            device = await db.scalar(select(PairedDevice).where(
                PairedDevice.id == "dev-fix7"))
            pat = await db.scalar(select(PersonalApiToken).where(
                PersonalApiToken.id == "pat-fix7"))
            return device.revoked_at, pat.revoked_at

    device_revoked, pat_revoked = asyncio.run(_check())
    assert device_revoked is not None and pat_revoked is not None
    # The current session survives the change.
    me = client.get("/api/auth/me", headers=_headers(auth))
    assert me.status_code == 200, me.text
