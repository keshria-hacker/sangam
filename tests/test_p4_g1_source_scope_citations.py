"""P4-G1 (competitive gaps G-08 + G-17): per-question watched-folder
source scoping, jump-to-passage citations, offline boundary line.

Backend coverage here: the watched-folder allow-list genuinely
constrains chat retrieval (scoped-out chunk never reaches the
provider, via attachment and via scope-fill; unscoped = today's
behaviour; empty scope excludes every watched file; an unknown
folder id never widens the scope), retrieved chunks become persisted
citations carrying the chunk anchor, and the passage route returns
the exact chunk with neighbours under the preview visibility gate
(other owner = 404, out-of-range anchor = honest 404). The offline
boundary line is frontend logic over the real /providers probe and
is covered by the real-Chromium probe recorded in the batch brief.

Live async-client flow (register -> cookies), fresh SQLite DB + fresh
ChromaDB dir per test; canned provider stream records its messages.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest
from cryptography.fernet import Fernet as _Fernet
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

os.environ.setdefault("MASTER_KEY", _Fernet.generate_key().decode())

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import backend.api_routes.knowledge_routes  # noqa: E402,F401 — registers watched tables
from backend import llm  # noqa: E402
from backend import ratelimit as _ratelimit  # noqa: E402
from backend.api_routes import chat_stream_routes as csr  # noqa: E402
from backend.config import settings  # noqa: E402
from backend.database import (  # noqa: E402
    AsyncSessionLocal,
    Base,
    get_engine,
    reset_engine_for_testing,
)
from backend.kb_sync import WatchedFile, WatchedFolder  # noqa: E402
from backend.main import create_app  # noqa: E402
from backend.models import User  # noqa: E402
from backend.providers.base import ModelInfo  # noqa: E402
from backend.response_events import ResponseEventBuilder  # noqa: E402

_ratelimit.TEST_MODE = True

PROD_DB_MARKER = "history/sangam.db"
MARKER_A = "ZEBRA-ALPHA-1111"
MARKER_B = "GIRAFFE-BETA-2222"
QUERY = "What does the savanna report say about grazing animals and open grassland?"


def _bind_test_engine(tmp_path, monkeypatch) -> None:
    test_db = tmp_path / "test.db"
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{test_db}"
    reset_engine_for_testing()
    assert PROD_DB_MARKER not in str(settings.DATABASE_URL), "SAFETY ABORT"
    monkeypatch.setattr(settings, "MASTER_KEY", os.environ["MASTER_KEY"])
    os.environ["CHROMA_DB_PATH"] = str(tmp_path / "chroma")
    import importlib

    import backend.rag as rag_mod

    importlib.reload(rag_mod)
    rag_mod._client = None
    rag_mod._collection = None


@pytest.fixture
async def client(tmp_path, monkeypatch):
    _bind_test_engine(tmp_path, monkeypatch)
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    app = create_app()
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as ac:
        yield ac
    await engine.dispose()


@pytest.fixture
async def auth_client(client):
    resp = await client.post(
        "/api/auth/register",
        json={"username": "p4g1_user", "password": "StrongPass123!"},
    )
    assert resp.status_code == 201, resp.text
    csrf = client.cookies.get("sangam_csrf")
    if csrf:
        client.headers["X-CSRF-Token"] = csrf
    return client


@pytest.fixture
def stream_recorder(monkeypatch):
    seen: dict = {"messages": None}

    async def stream_fixture(**request):
        seen["messages"] = request.get("messages")
        builder = ResponseEventBuilder(
            "ollama", request["model_id"], request["message_id"])
        yield builder.message_start()
        for event in builder.text_delta("Saved fixture reply"):
            yield event
        yield builder.text_end()
        yield builder.message_end()

    monkeypatch.setattr(llm, "stream_response_events", stream_fixture)
    return seen


@pytest.fixture
def test_model(monkeypatch):
    orig = csr.get_catalog_model

    def _patched(model_id):
        if model_id == "ollama::test-model":
            return ModelInfo(
                id=model_id, name="test-model", provider_id="ollama",
                provider_label="Ollama", litellm_id="ollama/test-model",
                context_window=128000)
        return orig(model_id)

    monkeypatch.setattr(csr, "get_catalog_model", _patched)


def _provider_text(messages) -> str:
    return "\n".join(str(m.get("content") or "") for m in (messages or []))


async def _stream(auth_client, body: dict) -> str:
    resp = await auth_client.post("/api/chat/stream", json=body)
    assert resp.status_code == 200, resp.text
    return resp.text


async def _upload_text(auth_client, filename: str, text: str) -> str:
    resp = await auth_client.post(
        "/api/files",
        files={"file": (filename, text.encode("utf-8"), "text/plain")},
    )
    assert resp.status_code in (200, 201), resp.text
    body = resp.json()
    return body.get("id") or body.get("file_id")


async def _user_id() -> str:
    async with AsyncSessionLocal() as db:
        return await db.scalar(
            select(User.id).where(User.username == "p4g1_user"))


async def _two_watched_folders(auth_client):
    """Two uploaded files, each mirrored by its own watched folder."""
    file_a = await _upload_text(
        auth_client, "alpha.txt",
        f"The {MARKER_A} savanna report describes zebras. "
        "Zebras have stripes and graze at dawn. The savanna report "
        "covers grazing animals, stripes, dawn light and open grassland.")
    file_b = await _upload_text(
        auth_client, "beta.txt",
        f"The {MARKER_B} savanna report describes giraffes. "
        "Giraffes have long necks and eat acacia leaves. The savanna "
        "report covers grazing animals, long necks, acacia leaves "
        "and open grassland.")
    user_id = await _user_id()
    async with AsyncSessionLocal() as db:
        db.add_all([
            WatchedFolder(id="wf-p4g1aaaaaa", user_id=user_id,
                          name="Folder A", path="/tmp/p4g1-a", enabled=True),
            WatchedFolder(id="wf-p4g1bbbbbb", user_id=user_id,
                          name="Folder B", path="/tmp/p4g1-b", enabled=True),
        ])
        await db.flush()
        db.add_all([
            WatchedFile(source_id="wf-p4g1aaaaaa", rel_path="alpha.txt",
                        file_id=file_a, sha256="a" * 64),
            WatchedFile(source_id="wf-p4g1bbbbbb", rel_path="beta.txt",
                        file_id=file_b, sha256="b" * 64),
        ])
        await db.commit()
    return file_a, file_b, "wf-p4g1aaaaaa", "wf-p4g1bbbbbb"


def _body(**extra):
    return {
        "model": "ollama::test-model",
        "messages": [{"role": "user", "content": QUERY}],
        **extra,
    }


# ------------------------------------------------------------- scoping

async def test_scope_drops_unticked_folder_chunk_even_when_attached(
    auth_client, stream_recorder, test_model,
):
    """Allow-list: both files attached, only folder A ticked — B's
    chunk never reaches the provider."""
    file_a, file_b, folder_a, _folder_b = await _two_watched_folders(auth_client)
    await _stream(auth_client, _body(
        file_ids=[file_a, file_b], watched_folder_ids=[folder_a]))
    text = _provider_text(stream_recorder["messages"])
    assert MARKER_A in text
    assert MARKER_B not in text


async def test_unscoped_is_todays_behaviour(
    auth_client, stream_recorder, test_model,
):
    """No watched_folder_ids: attached files ground the turn exactly
    as before scoping existed, and no watched file is auto-added."""
    file_a, file_b, _fa, _fb = await _two_watched_folders(auth_client)
    await _stream(auth_client, _body(file_ids=[file_a, file_b]))
    text = _provider_text(stream_recorder["messages"])
    assert MARKER_A in text
    assert MARKER_B in text

    await _stream(auth_client, _body())
    text = _provider_text(stream_recorder["messages"])
    assert MARKER_A not in text
    assert MARKER_B not in text


async def test_scope_fill_adds_ticked_folder_files(
    auth_client, stream_recorder, test_model,
):
    """Ticking a folder with nothing attached pulls its files into
    retrieval; the unticked folder stays out."""
    _file_a, _file_b, folder_a, _folder_b = await _two_watched_folders(auth_client)
    await _stream(auth_client, _body(watched_folder_ids=[folder_a]))
    text = _provider_text(stream_recorder["messages"])
    assert MARKER_A in text
    assert MARKER_B not in text


async def test_empty_scope_excludes_every_watched_file(
    auth_client, stream_recorder, test_model,
):
    """An explicit empty allow-list is honoured: attached watched
    files are dropped, nothing is added."""
    file_a, file_b, _fa, _fb = await _two_watched_folders(auth_client)
    await _stream(auth_client, _body(
        file_ids=[file_a, file_b], watched_folder_ids=[]))
    text = _provider_text(stream_recorder["messages"])
    assert MARKER_A not in text
    assert MARKER_B not in text


async def test_unknown_folder_id_never_widens_scope(
    auth_client, stream_recorder, test_model,
):
    """An unknown (or other-owner) folder id contributes nothing and
    does not turn the scope off: unticked watched files stay out."""
    file_a, file_b, _fa, _fb = await _two_watched_folders(auth_client)
    await _stream(auth_client, _body(
        file_ids=[file_a, file_b],
        watched_folder_ids=["wf-doesnotexist"]))
    text = _provider_text(stream_recorder["messages"])
    assert MARKER_A not in text
    assert MARKER_B not in text


async def test_direct_upload_unaffected_by_scope(
    auth_client, stream_recorder, test_model,
):
    """A directly uploaded file (mirrored by no watched folder) is an
    explicit attachment and survives any watched-folder scope."""
    _file_a, _file_b, folder_a, _fb = await _two_watched_folders(auth_client)
    direct = await _upload_text(
        auth_client, "direct.txt",
        "The DIRECT-DELTA-3333 savanna report describes elephants. "
        "Elephants have trunks and large ears. The savanna report "
        "covers grazing animals, trunks, large ears and open grassland.")
    await _stream(auth_client, _body(
        file_ids=[direct], watched_folder_ids=[folder_a]))
    text = _provider_text(stream_recorder["messages"])
    assert "DIRECT-DELTA-3333" in text
    assert MARKER_A in text
    assert MARKER_B not in text


# ------------------------------------------------------------ citations

async def test_retrieved_chunks_become_anchored_citations(
    auth_client, stream_recorder, test_model,
):
    """The reply carries a citation per retrieved chunk with the
    file + chunk anchor, live in the provenance event and persisted
    on the saved message; the scoped-out file has no citation."""
    file_a, file_b, folder_a, _fb = await _two_watched_folders(auth_client)
    sse = await _stream(auth_client, _body(
        file_ids=[file_a, file_b], watched_folder_ids=[folder_a]))
    provenance = None
    for block in sse.split("\n\n"):
        if "event: provenance" in block:
            data = next(line[6:] for line in block.splitlines()
                        if line.startswith("data: "))
            provenance = json.loads(data)
    assert provenance is not None, sse[-2000:]
    citations = provenance.get("citations") or []
    assert citations, provenance
    assert all(c["file_id"] == file_a for c in citations)
    assert all(isinstance(c["chunk_index"], int) for c in citations)
    assert any(MARKER_A in c["text"] for c in citations)

    chat_id = re.search(r"event: chat_id\ndata: (\S+)", sse).group(1)
    resp = await auth_client.get(f"/api/chats/{chat_id}")
    assert resp.status_code == 200, resp.text
    messages = resp.json()["messages"]
    assistant = [m for m in messages if m["role"] == "assistant"][-1]
    saved = [c for c in assistant.get("citations") or []
             if c.get("source_type") == "document_chunk"]
    assert saved, assistant.get("citations")
    assert all(c["file_id"] == file_a for c in saved)
    assert all(c["file_id"] != file_b for c in saved)
    # The anchor must land on the cited passage itself.
    anchor = saved[0]
    resp = await auth_client.get(
        f"/api/files/{anchor['file_id']}/passage",
        params={"chunk_index": anchor["chunk_index"]})
    assert resp.status_code == 200, resp.text
    assert MARKER_A in resp.json()["passage"]


# -------------------------------------------------------------- passage

async def _long_file(auth_client) -> tuple[str, int]:
    """A file whose marker sits in a later chunk; returns
    (file_id, chunk_index_of_marker)."""
    from backend.rag import chunk_text

    filler = ("Savanna grass grows tall after the rains and the herds "
              "move across the plain in long lines. ") * 40
    text = f"{filler}\n\nThe {MARKER_A} passage is the cited one.\n\n{filler}"
    file_id = await _upload_text(auth_client, "long.txt", text)
    # Ingest chunks with the user's retrieval tuning (defaults
    # chunkSize 1200 chars / chunkOverlap 200 chars -> 300/50 approx
    # tokens), not chunk_text's own 500/100 defaults; the passage
    # anchor indexes the ingested chunks.
    chunks = chunk_text(text, chunk_size=300, overlap=50)
    index = next(i for i, c in enumerate(chunks) if MARKER_A in c)
    assert index > 0, "marker must not be in the first chunk"
    return file_id, index


async def test_passage_returns_exact_chunk_with_neighbours(auth_client):
    file_id, index = await _long_file(auth_client)
    resp = await auth_client.get(
        f"/api/files/{file_id}/passage", params={"chunk_index": index})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["file_id"] == file_id
    assert body["filename"] == "long.txt"
    assert body["chunk_index"] == index
    assert MARKER_A in body["passage"]
    assert body["before"], "neighbouring context must ride along"
    assert body["chunk_count"] and body["chunk_count"] > index


async def test_passage_out_of_range_is_honest_404(auth_client):
    file_id, _index = await _long_file(auth_client)
    resp = await auth_client.get(
        f"/api/files/{file_id}/passage", params={"chunk_index": 9999})
    assert resp.status_code == 404, resp.text


async def test_passage_requires_an_anchor(auth_client):
    file_id, _index = await _long_file(auth_client)
    resp = await auth_client.get(f"/api/files/{file_id}/passage")
    assert resp.status_code == 422, resp.text


async def test_passage_other_owner_is_404(auth_client, client):
    """Owner scoping: another account gets the same 404 as a missing
    file — no passage leakage through a citation anchor."""
    file_id, index = await _long_file(auth_client)
    # Registration is single-account; seed the second user directly
    # and log in (test_provider_keys_scoping pattern).
    import secrets

    from backend.auth import _hash_password

    async with AsyncSessionLocal() as db:
        salt = secrets.token_hex(16)
        db.add(User(username="p4g1_other", password_salt=salt,
                    password_hash=_hash_password("StrongPass123!", salt)))
        await db.commit()
    app = client._transport.app  # noqa: SLF001 — test harness reuse
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as other:
        resp = await other.post(
            "/api/auth/login",
            json={"username": "p4g1_other", "password": "StrongPass123!"})
        assert resp.status_code == 200, resp.text
        csrf = other.cookies.get("sangam_csrf")
        if csrf:
            other.headers["X-CSRF-Token"] = csrf
        resp = await other.get(
            f"/api/files/{file_id}/passage", params={"chunk_index": index})
        assert resp.status_code == 404, resp.text
        assert MARKER_A not in resp.text
