"""Code-quality cluster (SG-0590/0591/0592, D-CQ-1–D-CQ-9).

SG-0590: every HTTP error carries the pinned error envelope (plus the
legacy ``detail`` key) — 404, 401, 422, CSRF 403, rate-limit 429 — via the
central handlers in main.py, not per-route edits.
SG-0591: the shared HTTP timeouts and the chart row cap have one home
each (config.Settings + http_fetch_timeout(); tools/charts.py), and the
values in effect are the centralised ones.
SG-0592: the top duplicated blocks are deduplicated — provider
ProviderConfig table (registry is the single home), ALLOWED_MIME_TYPES
(common.py), _parse_reflection (reflection.py), _hash_token
(token_hash.py) — with identity assertions proving the shared object is
the one in effect.

SAFETY: per-test tmp_path SQLite file + fresh ChromaDB dir, TEST_MODE=1
before backend imports. No public internet. No live provider.
"""
from __future__ import annotations

import asyncio
import hashlib
import importlib
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"


_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.config import settings  # noqa: E402
from backend.database import (  # noqa: E402
    Base,
    get_engine,
    reset_engine_for_testing,
)
from backend.main import create_app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

PROD_DB_MARKER = "history/sangam.db"


def _make_instance(base: Path, monkeypatch):
    """A fresh app instance on its own DB + uploads dir."""
    os.environ["CHROMA_DB_PATH"] = str(base / "chroma")
    import backend.rag as rag_mod

    importlib.reload(rag_mod)
    rag_mod._client = None
    rag_mod._collection = None
    from backend import memory as memory_mod

    memory_mod.reset_memory_for_testing()
    db_path = base / "test.db"
    uploads_dir = base / "uploads"
    uploads_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "DATABASE_URL", "sqlite+aiosqlite:///" + str(db_path))
    monkeypatch.setattr(settings, "UPLOAD_DIR", uploads_dir)
    reset_engine_for_testing()
    assert PROD_DB_MARKER not in str(settings.DATABASE_URL), "SAFETY ABORT"

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app()), db_path, uploads_dir


def _auth_headers(client, username):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    assert r.status_code == 201, r.text
    data = r.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _assert_envelope(body, code):
    """The pinned error shape: error.{code,message,details} + correlation_id."""
    assert set(body) >= {"error", "correlation_id", "detail"}, body
    assert set(body["error"]) == {"code", "message", "details"}, body
    assert body["error"]["code"] == code, body
    assert isinstance(body["error"]["message"], str) and body["error"]["message"], body
    assert isinstance(body["correlation_id"], str) and body["correlation_id"], body


# ------------------------------------------------------- SG-0590: envelope


def test_404_carries_envelope_and_keeps_detail(tmp_path, monkeypatch):
    """SG-0590: a route HTTPException (404) returns error.* + detail."""
    client, _, _ = _make_instance(tmp_path, monkeypatch)
    headers = _auth_headers(client, "cq404")
    r = client.get("/api/projects/does-not-exist", headers=headers)
    assert r.status_code == 404, r.text
    body = r.json()
    _assert_envelope(body, "not_found")
    assert body["detail"] == "That project could not be found. It may have been deleted."
    assert body["error"]["message"] == "That project could not be found. It may have been deleted."


def test_401_carries_envelope(tmp_path, monkeypatch):
    """SG-0590: an unauthenticated request returns 401 with the envelope."""
    client, _, _ = _make_instance(tmp_path, monkeypatch)
    r = client.get("/api/projects")
    assert r.status_code == 401, r.text
    _assert_envelope(r.json(), "unauthorized")


def test_422_validation_carries_envelope_without_echoing_input(tmp_path, monkeypatch):
    """SG-0590: a request-validation 422 returns the envelope; the
    details carry only loc/msg/type, never the submitted values."""
    client, _, _ = _make_instance(tmp_path, monkeypatch)
    r = client.post("/api/auth/register", json={})
    assert r.status_code == 422, r.text
    body = r.json()
    _assert_envelope(body, "validation_error")
    # P51B111-A: plain field sentence, not the jargon phrase.
    assert body["error"]["message"] == (
        "Username is required. "
        "(1 more thing also needs fixing.)")
    assert "SecretValue123!" not in r.text
    for err in body["error"]["details"]["errors"]:
        assert set(err) == {"loc", "msg", "type"}, err


def test_csrf_403_carries_envelope(tmp_path, monkeypatch):
    """SG-0590: the CSRF middleware 403 returns the envelope, not bare detail.

    The TestClient keeps the session cookie set by register, so a POST
    without the X-CSRF-Token header is a genuine CSRF failure.
    """
    client, _, _ = _make_instance(tmp_path, monkeypatch)
    data = client.post("/api/auth/register",
                       json={"username": "cqcsrf", "password": "StrongPass123!"}).json()
    headers = {"Authorization": f"Bearer {data['access_token']}"}
    r = client.post("/api/projects", json={"name": "x"}, headers=headers)
    assert r.status_code == 403, r.text
    body = r.json()
    _assert_envelope(body, "forbidden")
    assert "could not confirm this request" in body["detail"]


def test_rate_limit_429_carries_envelope(monkeypatch):
    """SG-0590: the rate-limit middleware 429 returns the envelope.

    TEST_MODE disables the limiter at import, so the test flips the
    module flag off and drives a tiny app past the 60/min IP limit.
    """
    import backend.ratelimit as ratelimit_mod
    from backend.ratelimit import RateLimitMiddleware
    from backend.ratelimit_redis import reset_rate_limit_store_for_testing
    from fastapi import FastAPI

    reset_rate_limit_store_for_testing()
    monkeypatch.setattr(ratelimit_mod, "TEST_MODE", False)
    app = FastAPI()

    @app.get("/api/ping")
    def _ping():
        return {"ok": True}

    app.add_middleware(RateLimitMiddleware)
    client = TestClient(app, raise_server_exceptions=False)
    last = None
    for _ in range(61):
        last = client.get("/api/ping")
    assert last is not None and last.status_code == 429, last.text if last else None
    body = last.json()
    _assert_envelope(body, "rate_limited")
    assert body["detail"] == ("Too many requests just now. "
                              "Wait a moment, then try again.")
    assert last.headers.get("X-RateLimit-Remaining") == "0"


def test_http_error_code_map_covers_statuses():
    """SG-0590: the shared status -> code map used by the handler."""
    from backend.contracts import http_error_body, http_error_code

    assert http_error_code(400) == "bad_request"
    assert http_error_code(401) == "unauthorized"
    assert http_error_code(403) == "forbidden"
    assert http_error_code(404) == "not_found"
    assert http_error_code(409) == "conflict"
    assert http_error_code(413) == "payload_too_large"
    assert http_error_code(422) == "validation_error"
    assert http_error_code(429) == "rate_limited"
    assert http_error_code(500) == "internal_error"
    assert http_error_code(502) == "bad_gateway"
    assert http_error_code(503) == "service_unavailable"
    assert http_error_code(418) == "http_error"
    body = http_error_body(404, "Project not found", correlation_id="cid123")  # P51B110-A: bare not-found goes plain
    assert body["detail"] == "That project could not be found. It may have been deleted."
    assert body["request_id"] == "cid123"
    assert body["error"] == {"code": "not_found", "message": "That project could not be found. It may have been deleted.",
                             "details": {}}
    # A dict detail lands in details verbatim (and is redacted as a message).
    body = http_error_body(400, {"code": "x", "hint": "y"}, correlation_id="c")
    assert body["error"]["details"] == {"code": "x", "hint": "y"}
    # Secrets in the message are redacted by the envelope.
    body = http_error_body(500, "boom sk-abcdefghijklmnop", correlation_id="c")
    assert "sk-abcdefghijklmnop" not in body["error"]["message"]


# ------------------------------------------------------- SG-0591: config


def test_shared_http_timeouts_are_the_centralised_values():
    """SG-0591: the timeout values in effect come from config.Settings."""
    import httpx
    from backend.config import http_fetch_timeout

    assert settings.HTTP_FETCH_TIMEOUT_SECONDS == 15.0
    assert settings.HTTP_CONNECT_TIMEOUT_SECONDS == 8.0
    assert settings.HTTP_PROBE_TIMEOUT_SECONDS == 2.0
    timeout = http_fetch_timeout()
    assert isinstance(timeout, httpx.Timeout)
    assert timeout.connect == 8.0
    assert timeout.read == 15.0 and timeout.write == 15.0 and timeout.pool == 15.0
    from backend.ingest_url import FETCH_TIMEOUT_SECONDS

    assert FETCH_TIMEOUT_SECONDS == settings.HTTP_FETCH_TIMEOUT_SECONDS == 15.0


def test_chart_row_cap_has_one_home():
    """SG-0591: the chart row cap is one value owned by tools/charts.py."""
    from backend import artifact_capability, data_analysis
    from backend.tools.charts import MAX_CHART_ROWS, MAX_ROWS

    assert MAX_CHART_ROWS == 20
    assert MAX_ROWS == MAX_CHART_ROWS  # back-compat alias
    assert data_analysis.MAX_CHART_ROWS == 20
    assert artifact_capability.MAX_CHART_ROWS == 20
    # The importers reference the shared module attribute, not a copy.
    from backend.tools import charts

    assert data_analysis.MAX_CHART_ROWS is charts.MAX_CHART_ROWS
    assert artifact_capability.MAX_CHART_ROWS is charts.MAX_CHART_ROWS


# ------------------------------------------------------- SG-0592: dedup


def test_provider_configs_come_from_the_registry_table():
    """SG-0592: providers/__init__ no longer re-states the static
    ProviderConfig table — every config + class comes from registry.py."""
    from backend.providers import _ensure_initialized, registry
    from backend.providers.anthropic import AnthropicProvider
    from backend.providers.gemini import GeminiProvider
    from backend.providers.nvidia import NVIDIAProvider
    from backend.providers.ollama import OllamaProvider
    from backend.providers.openai_compatible import (
        DeepSeekProvider,
        GroqProvider,
        MistralProvider,
        OpenAIProvider,
        OpenRouterProvider,
        SmartGatewayProvider,
        TogetherProvider,
    )

    _ensure_initialized()
    expected_classes = {
        "openai": OpenAIProvider, "anthropic": AnthropicProvider,
        "nvidia": NVIDIAProvider, "together": TogetherProvider,
        "groq": GroqProvider, "openrouter": OpenRouterProvider,
        "deepseek": DeepSeekProvider, "mistral": MistralProvider,
        "gemini": GeminiProvider, "ollama": OllamaProvider,
        "gateway": SmartGatewayProvider,
    }
    expected_bases = {
        "openai": "https://api.openai.com/v1",
        "anthropic": "https://api.anthropic.com/v1",
        "nvidia": "https://integrate.api.nvidia.com/v1",
        "together": "https://api.together.xyz/v1",
        "groq": "https://api.groq.com/openai/v1",
        "openrouter": "https://openrouter.ai/api/v1",
        "deepseek": "https://api.deepseek.com/v1",
        "mistral": "https://api.mistral.ai/v1",
        "gemini": "https://generativelanguage.googleapis.com/v1beta",
        # P40-LOCAL-MODEL: ollama base follows the configured
        # OLLAMA_BASE_URL (isolated runs point it at a dead port).
        "ollama": None,
    }
    for pid, cls in expected_classes.items():
        cfg = registry.get_config(pid)
        assert cfg is not None, pid
        assert registry.get_provider_class(pid) is cls, pid
    for pid, base in expected_bases.items():
        if base is None:
            from backend.config import settings

            want = (settings.OLLAMA_BASE_URL or "").rstrip("/")
        else:
            want = base
        assert registry.get_config(pid).api_base == want, pid
    assert registry.get_config("anthropic").extra_headers == {
        "anthropic-version": "2023-06-01"}
    assert registry.get_config("gemini").json_path == "models"
    assert registry.get_config("ollama").local is True
    assert registry.get_config("openai").local is False


def test_mime_types_have_one_home():
    """SG-0592: files_routes uses common.ALLOWED_MIME_TYPES, not a copy."""
    from backend.api_routes import common, files_routes

    assert files_routes.ALLOWED_MIME_TYPES is common.ALLOWED_MIME_TYPES
    assert files_routes.ALLOWED_MIME_TYPES["pdf"] == ["application/pdf"]
    assert files_routes.ALLOWED_MIME_TYPES["py"] == ["text/x-python", "text/plain"]


def test_reflection_parser_has_one_home():
    """SG-0592: memory_v2_routes uses reflection.parse_reflection."""
    from backend.api_routes.memory_v2_routes import _parse_reflection
    from backend.reflection import parse_reflection

    assert _parse_reflection is parse_reflection
    parsed = _parse_reflection(
        '{"observations": [{"text": "likes tea", "evidence": ["m1"]}], '
        '"mental_model": "tea person", "open_questions": []}',
        {"m1"})
    assert parsed is not None
    assert parsed["observations"] == [{"text": "likes tea", "evidence": ["m1"]}]
    assert _parse_reflection("not json at all", set()) is None


def test_token_hash_has_one_home():
    """SG-0592: auth / lan_pairing / phone_approval share token_hash."""
    from backend import auth, lan_pairing, phone_approval
    from backend.token_hash import hash_token

    assert auth._hash_token is hash_token
    assert lan_pairing._hash_token is hash_token
    assert phone_approval._hash_token is hash_token
    assert hash_token("abc123") == hashlib.sha256(b"abc123").hexdigest()
    assert hash_token("abc123") == hash_token("abc123")
    assert hash_token("abc123") != hash_token("xyz789")
