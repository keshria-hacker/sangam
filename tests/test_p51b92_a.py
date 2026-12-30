"""P51B92-A: backend probe base-URL normalisation.

B91 fixed main._probe_ollama_status only. A copy-pasted
OLLAMA_BASE_URL with surrounding spaces (or a trailing slash
after the space) still broke every other probe: fit advisor
said unreachable, local-engine detection probed a blank/space
base, and model discovery raised httpx.InvalidURL (not an
HTTPError) out of _ollama_reachable/fetch_ollama_models.
"""

import asyncio


class _Resp:
    status_code = 200

    def __init__(self, payload=None):
        self._payload = {"models": [{"name": "m1"}]} if payload is None else payload

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


def _client_factory(seen, payload=None):
    class _Client:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def get(self, url, **kw):
            seen["url"] = url
            return _Resp(payload)

    return lambda *a, **kw: _Client()


def test_settings_strip_base_url_whitespace_and_slash():
    from backend.config import Settings

    s = Settings(
        OLLAMA_BASE_URL=" http://localhost:11434/ ",
        LM_STUDIO_BASE_URL="\thttp://localhost:1234/v1// ",
        MLX_BASE_URL="   ",
        SEARXNG_BASE_URL=" http://localhost:8888/ ",
    )
    assert s.OLLAMA_BASE_URL == "http://localhost:11434"
    assert s.LM_STUDIO_BASE_URL == "http://localhost:1234/v1"
    # Blank optional base stays blank (honest not-configured),
    # never a truthy string of spaces.
    assert not s.MLX_BASE_URL
    assert s.SEARXNG_BASE_URL == "http://localhost:8888"


def test_fit_probe_normalises_runtime_base_and_payload(monkeypatch):
    from backend.api_routes import fit_routes

    seen = {}
    monkeypatch.setattr(fit_routes, "async_client", _client_factory(seen))
    monkeypatch.setattr(fit_routes.settings, "OLLAMA_BASE_URL",
                        " http://localhost:11434// ")
    out = asyncio.run(fit_routes._probe_ollama())
    assert seen["url"] == "http://localhost:11434/api/tags"
    assert out == {"reachable": True, "models": 1}

    # 200 with a non-Ollama shape is not Ollama reachable, and a
    # models value that is not a list must not be len()-counted.
    for payload in ([], "ok", {"models": "abc"}, {"models": {"a": 1}}):
        monkeypatch.setattr(fit_routes, "async_client",
                            _client_factory(seen, payload))
        out = asyncio.run(fit_routes._probe_ollama())
        assert out["reachable"] is False, payload
        assert out["models"] == 0, payload


def test_local_engine_base_normalises_and_blank_is_none(monkeypatch):
    from backend import local_engines

    spec = next(s for s in local_engines.ENGINE_SPECS if s["id"] == "ollama")
    monkeypatch.setattr(local_engines.settings, "OLLAMA_BASE_URL",
                        " http://localhost:11434/ ")
    assert local_engines.engine_base(spec) == "http://localhost:11434"
    monkeypatch.setattr(local_engines.settings, "OLLAMA_BASE_URL", "   ")
    assert local_engines.engine_base(spec) is None


def test_ollama_reachable_normalises_and_never_raises(monkeypatch):
    from backend.providers import model_discovery as md
    from backend.providers import ollama

    seen = {}
    monkeypatch.setattr(ollama, "async_client", _client_factory(seen))
    assert asyncio.run(md._ollama_reachable(" http://localhost:11434// ")) is True
    assert seen["url"] == "http://localhost:11434/api/tags"

    # Malformed bases are unreachable data, not an exception:
    # httpx.InvalidURL is not an HTTPError subclass.
    monkeypatch.setattr(ollama, "async_client",
                        _client_factory(seen))  # would succeed if called
    import httpx

    class _BadClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def get(self, url, **kw):
            raise httpx.InvalidURL("bad")

    monkeypatch.setattr(ollama, "async_client", lambda *a, **kw: _BadClient())
    assert asyncio.run(md._ollama_reachable("localhost:11434")) is False


def test_fetch_ollama_models_malformed_base_is_unavailable(monkeypatch):
    import httpx
    from backend.providers import model_discovery as md

    class _BadClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def get(self, url, **kw):
            raise httpx.InvalidURL("bad")

    monkeypatch.setattr(md, "async_client", lambda *a, **kw: _BadClient())
    incomplete = set()
    out = asyncio.run(md.fetch_ollama_models(
        "localhost:11434", incomplete=incomplete))
    assert out == []
    assert incomplete == {"ollama"}
