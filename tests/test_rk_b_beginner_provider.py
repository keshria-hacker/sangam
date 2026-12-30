"""Round K lane B: beginner/provider honesty.

Reproduced in Chromium (desktop + 390px, fresh no-model account):
- Setup key test: no-credits / rate-limit / provider-trouble all read
  "couldn't reach ... check your connection" (backend collapsed every
  non-invalid probe outcome), and a valid key listing zero models
  still said "Provider connected".
- Settings refresh with a rejected key toasted success
  "Fetched 0 models from the API"; the refresh endpoint itself
  reported success=True when the provider was unreachable.
- Key-pool rows never showed the resting minutes or the stopped
  reason (the mapped label was compared to the raw state).
- The welcome card's "Open Settings" landed on General with no key
  field anywhere; every other connect button lands on the keys.
- Pool add/replace toasts never said the key is untested.

Fake keys only; provider calls are monkeypatched, no network.
"""
from __future__ import annotations

import asyncio
import gzip
import importlib
import os
import re
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

from cryptography.fernet import Fernet as _Fernet  # noqa: E402

os.environ.setdefault("MASTER_KEY", _Fernet.generate_key().decode())

import pytest  # noqa: E402

_ROOT = Path(__file__).resolve().parents[1]
_FRONTEND = _ROOT / "mainfiles" / "frontend"
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _read(rel: str) -> str:
    return (_ROOT / rel).read_text(encoding="utf-8")


# ------------------------------------------------------------- probe shapes
class _Resp:
    def __init__(self, status, body):
        self.status_code = status
        self._body = body
        self.is_success = 200 <= status < 300

    def json(self):
        return self._body


def _probe(monkeypatch, status, body):
    from backend.providers import model_discovery
    from backend.providers.base import ProviderConfig

    class _Client:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def get(self, url, headers=None):
            return _Resp(status, body)

    monkeypatch.setattr(model_discovery, "async_client",
                        lambda **kw: _Client())
    config = ProviderConfig(
        provider_id="openai", label="OpenAI", local=False,
        env_key_name="OPENAI_API_KEY", api_base="https://example.invalid/v1",
        model_endpoint="https://example.invalid/v1/models")
    return asyncio.run(model_discovery.probe_provider_key("sk-fake", config))


@pytest.mark.parametrize("status,body,outcome", [
    (401, {"error": {"code": "invalid_api_key"}}, "invalid_key"),
    (402, {"error": {"code": "insufficient_quota"}}, "no_credits"),
    (429, {"error": {"code": "insufficient_quota",
                     "message": "You exceeded your current quota"}}, "no_credits"),
    (400, {"error": {"message": "Your credit balance is too low"}}, "no_credits"),
    (429, {"error": {"code": "rate_limit_exceeded"}}, "rate_limited"),
    (503, {"error": {"message": "overloaded"}}, "error"),
])
def test_probe_names_credits_and_rate_limit(monkeypatch, status, body, outcome):
    result = _probe(monkeypatch, status, body)
    assert result.outcome == outcome, result
    assert result.http_status == status


# ------------------------------------------------------------- API reasons
def _api_client(tmp_path, monkeypatch):
    os.environ["CHROMA_DB_PATH"] = str(tmp_path / "chroma")
    import backend.rag as rag_mod

    importlib.reload(rag_mod)
    rag_mod._client = None
    rag_mod._collection = None
    from backend import memory as memory_mod
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    memory_mod.reset_memory_for_testing()
    monkeypatch.setattr(settings, "DATABASE_URL",
                        "sqlite+aiosqlite:" + "//" + f"/{tmp_path}/test.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(settings, "MASTER_KEY", os.environ["MASTER_KEY"])
    (tmp_path / "uploads").mkdir(parents=True, exist_ok=True)
    reset_engine_for_testing()
    assert "history/sangam.db" not in str(settings.DATABASE_URL)

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


@pytest.fixture
def client(tmp_path, monkeypatch):
    return _api_client(tmp_path, monkeypatch)


def _auth(client, username="rk_b_user"):
    r = client.post("/api/auth/register",
                    json={"username": username, "password": "StrongPass123!"})
    assert r.status_code == 201, r.text
    data = r.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


class _Probe:
    def __init__(self, outcome):
        self.outcome = outcome
        self.detail = ""


def _patch(monkeypatch, probe_outcome, fetch_result=None):
    from backend import llm
    from backend.providers import model_discovery

    async def fake_fetch(**kwargs):
        return fetch_result if fetch_result is not None else []

    async def fake_probe(api_key, config, timeout_seconds=20.0):
        return _Probe(probe_outcome)

    monkeypatch.setattr(llm, "fetch_models_from_provider", fake_fetch)
    monkeypatch.setattr(model_discovery, "probe_provider_key", fake_probe)


@pytest.mark.parametrize("outcome,reason", [
    ("invalid_key", "key_invalid"),
    ("no_credits", "no_credits"),
    ("rate_limited", "rate_limited"),
    ("unreachable", "unreachable"),
    ("error", "provider_error"),
])
def test_key_test_reports_plain_reason(client, monkeypatch, outcome, reason):
    headers = _auth(client)
    _patch(monkeypatch, outcome)
    r = client.post("/api/settings/providers/openai/key/test",
                    json={"api_key": "sk-fake"}, headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["success"] is False
    assert body["reason"] == reason
    assert body["key_invalid"] is (outcome == "invalid_key")


def test_key_test_valid_but_no_models_says_empty(client, monkeypatch):
    headers = _auth(client)
    _patch(monkeypatch, "valid", fetch_result=[])
    r = client.post("/api/settings/providers/openai/key/test",
                    json={"api_key": "sk-fake"}, headers=headers)
    body = r.json()
    assert body["success"] is True and body["count"] == 0
    assert body["reason"] == "empty"


@pytest.mark.parametrize("outcome,success,reason", [
    ("invalid_key", False, "key_invalid"),
    ("no_credits", False, "no_credits"),
    ("unreachable", False, "unreachable"),
    ("error", False, "provider_error"),
    ("valid", True, "empty"),
])
def test_refresh_never_claims_success_it_did_not_prove(
        client, monkeypatch, outcome, success, reason):
    headers = _auth(client)
    r = client.put("/api/settings/providers/openai/key",
                   json={"api_key": "sk-fake-saved"}, headers=headers)
    assert r.status_code == 200, r.text
    _patch(monkeypatch, outcome)
    r = client.get("/api/settings/providers/openai/models/refresh",
                   headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["success"] is success, body
    assert body["reason"] == reason, body


def test_auto_assign_failure_carries_reason(client, monkeypatch):
    headers = _auth(client)
    client.put("/api/settings/providers/openai/key",
               json={"api_key": "sk-fake-saved"}, headers=headers)
    _patch(monkeypatch, "no_credits")
    r = client.post("/api/settings/providers/openai/auto-assign",
                    headers=headers)
    body = r.json()
    assert body["success"] is False and body["assigned"] is None
    assert body["reason"] == "no_credits"


# ------------------------------------------------------------- frontend words
def test_setup_names_each_key_failure_plainly():
    setup = _read("mainfiles/frontend/js/features/setup/setup.js")
    assert "no_credits" in setup and "no credits" in setup
    assert "rate_limited" in setup and "limiting requests" in setup
    assert "provider_error" in setup
    # Valid key, zero models: never "connected", never saved as ready.
    assert "lists no models" in setup
    assert "result.count" in setup


def test_settings_refresh_and_pool_are_honest():
    sections = _read("mainfiles/frontend/js/features/settings/sections.js")
    # Refresh branches on the verdict instead of always toasting success.
    assert "data.success" in sections and "key_invalid" in sections
    assert "no credits" in sections
    # Pool resting/stopped detail compares the raw state, not the label.
    assert "entry.state === 'cooldown'" in sections
    assert "entry.state === 'terminal'" in sections
    assert "entryState === 'cooldown'" not in sections
    # Pool add/replace say the saved key is untested, like the main save.
    assert sections.count("not tested yet") >= 3


def test_welcome_card_lands_on_the_keys():
    models = _read("mainfiles/frontend/js/features/models/models.js")
    block = models[models.index("onboardingOpenSettings"):]
    block = block[:block.index("handleLoadError")]
    assert "provider-keys" in block
    assert "openSettings()" not in block


def test_first_load_headroom_restored_honestly():
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen: set[Path] = set()
    stack = [_FRONTEND / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    files = list(seen) + [_FRONTEND / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    total = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0)) for p in files)
    # Budget never raised; lane restores real headroom from 56 B.
    assert total <= 454_600, total
