"""Phase 6 P6-C: stress/edge resilience regressions.

Deterministic fixtures only (fake Chroma pool, MockTransport provider
streams, monkeypatched disk failure). Covers:

* 10k memories: the recall ladder's FTS/keyword pool must find an
  exact-term memory beyond the arbitrary first-500 window when the
  semantic rung serves nothing;
* malformed provider streams: SSE final frame without a trailing
  blank line is not dropped, a malformed/oversized frame is an
  honest RuntimeError (not a raw JSONDecodeError / unbounded buffer),
  Anthropic/Ollama/NVIDIA non-object chunks do not crash with
  KeyError/AttributeError;
* corrupt settings blob (valid JSON, wrong type) reads as LAN off,
  never a 500;
* disk-full on upload is an honest 507 with no partial file/row.
"""
from __future__ import annotations

import asyncio
import contextlib
import errno
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

os.environ["TEST_MODE"] = "1"

import httpx
import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


# ---------------------------------------------------------------------------
# 10k memories: ladder pool beyond the first 500
# ---------------------------------------------------------------------------

def _meta(**over):
    now = datetime.now(UTC).isoformat()
    meta = {"kind": "episodic", "chat_id": "", "user_id": "alice",
            "importance": 0.5, "created_at": now, "last_accessed": now,
            "access_count": 0, "room": "default", "drawer": "general"}
    meta.update(over)
    return meta


class _BigPool:
    """10,001 rows; the exact-term target sits past the 500 cap."""

    def __init__(self):
        self.rows = [
            (f"m{i}", f"ordinary note {i} about cooking travel weather", _meta())
            for i in range(10_000)
        ]
        self.rows.append(
            ("target", "the quasiflobber calibration code is 4711", _meta()))
        self.rows.append(
            ("bob-target", "quasiflobber calibration for bob",
             _meta(user_id="bob")))

    def count(self):
        return len(self.rows)

    def get(self, where=None, limit=None, include=None,  # noqa: ARG002 — fake Chroma signature
            where_document=None, **_kwargs):
        rows = list(self.rows)
        # Honour the owner scope the way Chroma would: the where the
        # ladder passes must keep bob's row out of alice's pool.
        if where and "quasiflobber" not in str(where):
            rows = [r for r in rows if r[2]["user_id"] == "alice"] \
                if "alice" in str(where) else rows
        if where_document:
            ors = where_document.get("$or", [where_document])
            terms = [c["$contains"] for c in ors if "$contains" in c]
            rows = [r for r in rows if any(t in r[1] for t in terms)]
        if limit is not None:
            rows = rows[:limit]
        return {"ids": [r[0] for r in rows],
                "documents": [r[1] for r in rows],
                "metadatas": [dict(r[2]) for r in rows]}


def test_ladder_finds_exact_term_beyond_500_at_10k(monkeypatch):
    import backend.embeddings as embeddings_mod
    import backend.memory.retrieval as retrieval_mod
    import backend.memory.store as store_mod
    from backend.memory.retrieval import recall_with_mode

    col = _BigPool()
    monkeypatch.setattr(store_mod, "_collection", col)
    monkeypatch.setattr(retrieval_mod, "_get_collection", lambda: col)
    monkeypatch.setattr(
        embeddings_mod, "query_embedded",
        lambda c, q, n_results=None, where=None, include=None: {  # noqa: ARG005 — stub signature
            "ids": [[]], "documents": [[]], "metadatas": [[]],
            "distances": [[]]})
    records, mode = asyncio.run(recall_with_mode(
        "quasiflobber calibration", user_id="alice", top_k=3, touch=False))
    assert mode in {"fts", "keyword"}
    assert [r.id for r in records] == ["target"]  # bob's row never leaks


# ---------------------------------------------------------------------------
# Malformed provider streams
# ---------------------------------------------------------------------------

class _FakeResponse:
    def __init__(self, lines):
        self._lines = lines

    async def aiter_bytes(self, chunk_size=None):
        # P14-STRESS: iter_json_sse reads bounded byte chunks so a
        # single endless line cannot buffer unboundedly.
        del chunk_size
        for line in self._lines:
            yield (line + "\n").encode()


def _collect_sse(lines):
    from backend.providers.base import iter_json_sse

    async def run():
        return [frame async for frame in iter_json_sse(_FakeResponse(lines))]

    return asyncio.run(run())


def test_sse_final_frame_without_trailing_blank_line_is_kept():
    frames = _collect_sse([
        'data: {"type": "a"}', "",
        'data: {"type": "message_stop"}',  # provider closes, no blank line
    ])
    assert [f["type"] for f in frames] == ["a", "message_stop"]


def test_sse_malformed_frame_is_honest_runtime_error():
    with pytest.raises(RuntimeError, match="malformed"):
        _collect_sse(['data: {"type": "a"}', "", "data: {not json", ""])


def test_sse_oversized_frame_is_bounded():
    big = "data: " + "x" * (5 * 1024 * 1024)
    with pytest.raises(RuntimeError, match="size limit|too large|oversized"):
        _collect_sse([big, ""])


def test_anthropic_malformed_frame_shapes_do_not_crash_opaquely():
    from backend.providers.anthropic import _claude_stream_chunks

    async def run(lines):
        return [c async for c in _claude_stream_chunks(_FakeResponse(lines))]

    # message_start without "message", message_delta without "delta",
    # non-dict content block / error: honest protocol error, not
    # KeyError/AttributeError.
    for lines in (
        ['data: {"type": "message_start"}', ""],
        ['data: {"type": "message_delta"}', ""],
        ['data: {"type": "content_block_delta", "delta": "oops"}', ""],
        ['data: {"type": "error", "error": "oops"}', ""],
    ):
        with pytest.raises((RuntimeError, httpx.RemoteProtocolError)):
            asyncio.run(run(lines))


def _provider_config(provider_id, label, local=False, env_key=None):
    from backend.providers.base import ProviderConfig

    return ProviderConfig(
        provider_id=provider_id, label=label, local=local,
        env_key_name=env_key, api_base="http://fixture.invalid",
        model_endpoint="http://fixture.invalid/models")


def test_ollama_malformed_chunks_are_honest_runtime_error(monkeypatch):
    import backend.providers.ollama as ollama_mod
    from backend.providers.ollama import OllamaProvider

    for body in ("not json\n", '["list"]\n',
                 '{"message": "oops", "done": true}\n',
                 '{"error": {"code": 500}}\n'):
        transport = httpx.MockTransport(
            lambda req, b=body:  # noqa: ARG005 — MockTransport handler
             httpx.Response(200, text=b))
        client_type = httpx.AsyncClient
        monkeypatch.setattr(
            ollama_mod, "async_client",
            lambda _t=transport, _c=client_type, **kw: _c(transport=_t, **kw))
        monkeypatch.setattr(ollama_mod, "_try_start_ollama", AsyncMock())
        provider = OllamaProvider(
            _provider_config("ollama", "Ollama", local=True), None)

        async def run(_p=provider):
            return [c async for c in _p.stream_completion(
                "ollama::ollama/fixture", [{"role": "user", "content": "hi"}],
                temperature=None)]

        with pytest.raises(RuntimeError, match="(?i)ollama|malformed"):
            asyncio.run(run())


def test_nvidia_malformed_chunks_are_honest_runtime_error(monkeypatch):
    import backend.providers.nvidia as nvidia_mod
    from backend.providers.nvidia import NVIDIAProvider

    for body in ('data: ["list"]\n\n',
                 'data: {"choices": ["oops"]}\n\n',
                 'data: {"choices": [{"delta": "oops"}]}\n\ndata: [DONE]\n\n'):
        transport = httpx.MockTransport(
            lambda req, b=body:  # noqa: ARG005 — MockTransport handler
             httpx.Response(200, text=b))
        client_type = httpx.AsyncClient
        monkeypatch.setattr(
            nvidia_mod, "async_client",
            lambda _t=transport, _c=client_type, **kw: _c(transport=_t, **kw))
        provider = NVIDIAProvider(
            _provider_config("nvidia", "NVIDIA", env_key="NVIDIA_API_KEY"),
            "fixture-key")

        async def run(_p=provider):
            return [c async for c in _p.stream_completion(
                "nvidia::fixture-model", [{"role": "user", "content": "hi"}],
                temperature=None, include_metadata=True)]

        # Either an honest RuntimeError, or (delta-as-string) no crash
        # and the stream still terminates honestly — never AttributeError.
        with contextlib.suppress(RuntimeError):
            asyncio.run(run())


# ---------------------------------------------------------------------------
# Corrupt settings blob: valid JSON, wrong type
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("blob", ["[]", '"text"', "123", "null", "{broken"])
def test_lan_enabled_corrupt_settings_blob_reads_off(blob):
    from backend.api_routes.devices_routes import _lan_enabled

    class _Db:
        async def get(self, _model, _pk):
            return SimpleNamespace(settings_json=blob)

    assert asyncio.run(_lan_enabled(_Db(), "alice")) is False


# ---------------------------------------------------------------------------
# Disk-full upload: honest 507, no partial file left behind
# ---------------------------------------------------------------------------

def test_upload_disk_full_is_507_and_leaves_no_partial(tmp_path, monkeypatch):
    import backend.api_routes.files_routes  # noqa: F401 — registers handlers
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.feature_flags import reset_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/p6c.db")
    upload_dir = tmp_path / "uploads"
    monkeypatch.setattr(settings, "UPLOAD_DIR", upload_dir)
    reset_engine_for_testing()
    reset_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    client = TestClient(create_app(), raise_server_exceptions=False)
    with client:
        creds = {"username": "p6c_user", "password": "StrongPass123!"}
        r = client.post("/api/auth/register", json=creds)
        data = r.json() if r.status_code == 201 else \
            client.post("/api/auth/login", json=creds).json()
        headers = {"Authorization": f"Bearer {data['access_token']}",
                   "X-CSRF-Token": data["csrf_token"]}

        real_write = Path.write_bytes

        def disk_full(self, data_bytes):
            if upload_dir in self.parents:
                # Partial write, then ENOSPC — the classic disk-full.
                real_write(self, data_bytes[:2])
                raise OSError(errno.ENOSPC, "No space left on device")
            return real_write(self, data_bytes)

        with patch.object(Path, "write_bytes", disk_full):
            resp = client.post(
                "/api/files", headers=headers,
                files={"file": ("notes.txt", b"hello world", "text/plain")})
        assert resp.status_code == 507, resp.text
        assert "space" in resp.text.lower() or "storage" in resp.text.lower()
        # No partial file, no row.
        leftovers = list(upload_dir.rglob("*")) if upload_dir.exists() else []
        assert [p for p in leftovers if p.is_file()] == []
        listed = client.get("/api/files", headers=headers)
        assert listed.status_code == 200
        assert listed.json()["files"] == []
    reset_engine_for_testing()
