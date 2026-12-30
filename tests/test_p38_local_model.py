"""P38-LOCAL-MODEL — real-user defect: "local model unable to use give error".

Abhishek's laptop (Phase 36 copy) could not use his local Ollama model
(smollm2:360m, working in his Phase 22 QA). Reproduced here against a
fake Ollama HTTP server (no real engine in this VM) through the real
user journey: register with NO API keys anywhere, list models, chat.

Root causes found and pinned by these tests:

1. Proxy environment: httpx honours HTTP_PROXY/ALL_PROXY for loopback
   too unless NO_PROXY names it, so with any proxy in the environment
   (VPN/corporate/dev tooling) Ollama silently vanished from the model
   list and chat failed with a raw connection error while cloud
   providers kept working. The common bracketed ``[::1]`` NO_PROXY
   entry additionally crashed httpx client construction outright.
2. Raw error text: engine absent / model not downloaded surfaced
   httpx boilerplate ("All connection attempts failed", a 404 line
   with an MDN link) instead of plain words and the one next step.
3. Auto-start discovery: Windows Ollama installs under
   %LOCALAPPDATA%\\Programs\\Ollama; a Sangam process whose PATH lacks
   it never auto-started Ollama, and a failed first attempt was never
   retried for the life of the process.
4. Budget: a known-free local call was refused by a hard cap that
   earlier paid calls had already crossed — the no-money fallback
   must always work.
"""
from __future__ import annotations

import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

os.environ["TEST_MODE"] = "1"

import pytest
from backend.config import settings

MODEL_ID = "ollama::ollama/smollm2:360m"


class _FakeOllama(BaseHTTPRequestHandler):
    requests: list = []
    chat_status = 200

    def log_message(self, *args):  # noqa: D102
        pass

    def _send(self, code, body: bytes, ctype="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        _FakeOllama.requests.append(("GET", self.path))
        if self.path == "/api/tags":
            self._send(200, json.dumps({"models": [
                {"name": "smollm2:360m", "model": "smollm2:360m",
                 "size": 725_000_000},
            ]}).encode())
        elif self.path == "/api/version":
            self._send(200, b'{"version":"0.9.0"}')
        else:
            self._send(404, b'{"error":"not found"}')

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        _FakeOllama.requests.append(
            ("POST", self.path, raw.decode("utf-8", "replace")[:500]))
        if self.path == "/api/show":
            self._send(200, json.dumps({
                "capabilities": ["completion"],
                "details": {"parameter_size": "360M"},
            }).encode())
        elif self.path == "/api/chat":
            if _FakeOllama.chat_status != 200:
                self._send(_FakeOllama.chat_status, json.dumps({
                    "error": "model 'smollm2:360m' not found, "
                             "try pulling it first",
                }).encode())
                return
            lines = [
                {"model": "smollm2:360m",
                 "message": {"role": "assistant", "content": "Namaste! "},
                 "done": False},
                {"model": "smollm2:360m",
                 "message": {"role": "assistant",
                             "content": "I am your local model."},
                 "done": True, "done_reason": "stop",
                 "prompt_eval_count": 12, "eval_count": 7},
            ]
            self._send(200, ("\n".join(json.dumps(x) for x in lines)
                             + "\n").encode(), "application/x-ndjson")
        else:
            self._send(404, b'{"error":"not found"}')


@pytest.fixture()
def fake_ollama(monkeypatch):
    _FakeOllama.requests = []
    _FakeOllama.chat_status = 200
    server = ThreadingHTTPServer(("127.0.0.1", 0), _FakeOllama)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    monkeypatch.setattr(settings, "OLLAMA_BASE_URL", base)
    monkeypatch.setattr(settings, "OLLAMA_AUTO_START", False)
    yield base
    server.shutdown()


async def _auth(client):
    """Fresh DB + registered user; no provider key is ever configured."""
    from backend.database import reset_db

    await reset_db()
    resp = await client.post("/api/auth/register", json={
        "username": "localuser", "password": "TestPass123!"})
    assert resp.status_code in (200, 201), resp.text
    data = resp.json()
    headers = {"Authorization":
               f"Bearer {data.get('access_token') or data.get('token', '')}"}
    csrf = resp.cookies.get("sangam_csrf") or data.get("csrf_token")
    if csrf:
        headers["X-CSRF-Token"] = csrf
    return headers


async def _chat(client, headers, model_id=MODEL_ID):
    return await client.post("/api/chat/stream", headers=headers, json={
        "model": model_id,
        "messages": [{"role": "user", "content": "Say hello in one line"}],
    })


@pytest.mark.asyncio
async def test_local_model_journey_no_api_keys(client, fake_ollama):
    """The no-money path: no keys, local model listed, chat answers."""
    headers = await _auth(client)
    resp = await client.get("/api/models", headers=headers)
    assert resp.status_code == 200, resp.text
    ollama = [m for m in resp.json() if m.get("provider") == "ollama"]
    assert [m["id"] for m in ollama] == [MODEL_ID]

    resp = await _chat(client, headers)
    assert resp.status_code == 200, resp.text
    assert "I am your local model." in resp.text
    assert "event: error" not in resp.text


@pytest.mark.asyncio
async def test_local_model_works_with_proxy_environment(
        client, fake_ollama, monkeypatch):
    """A proxy in the environment must not hide the local engine."""
    headers = await _auth(client)
    for var in ("ALL_PROXY", "all_proxy", "HTTP_PROXY", "http_proxy",
                "HTTPS_PROXY", "https_proxy"):
        monkeypatch.setenv(var, "http://127.0.0.1:9")
    monkeypatch.delenv("NO_PROXY", raising=False)
    monkeypatch.delenv("no_proxy", raising=False)

    resp = await client.get("/api/models", headers=headers)
    assert resp.status_code == 200, resp.text
    assert any(m.get("provider") == "ollama" for m in resp.json()), resp.text

    resp = await _chat(client, headers)
    assert resp.status_code == 200, resp.text
    assert "I am your local model." in resp.text
    assert any(path == "/api/chat" for _, path, *_ in _FakeOllama.requests)
    # The bypass was recorded for every other client in the process
    # (LiteLLM, raw httpx management calls) too.
    assert "127.0.0.1" in os.environ["NO_PROXY"]
    assert "localhost" in os.environ["no_proxy"]


@pytest.mark.asyncio
async def test_bracketed_ipv6_no_proxy_does_not_crash_clients(
        client, fake_ollama, monkeypatch):
    """The common ``[::1]`` NO_PROXY entry crashed httpx construction."""
    headers = await _auth(client)
    monkeypatch.setenv("ALL_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("NO_PROXY", "[::1],example.internal")
    monkeypatch.setenv("no_proxy", "[::1],example.internal")

    resp = await client.get("/api/models", headers=headers)
    assert resp.status_code == 200, resp.text
    assert any(m.get("provider") == "ollama" for m in resp.json()), resp.text
    # Existing entries survive; only the bracket spelling is repaired.
    assert "example.internal" in os.environ["NO_PROXY"]
    assert "[::1]" not in os.environ["NO_PROXY"]


@pytest.mark.asyncio
async def test_engine_absent_gives_plain_words_and_next_step(
        client, monkeypatch):
    headers = await _auth(client)
    monkeypatch.setattr(settings, "OLLAMA_BASE_URL", "http://127.0.0.1:9")
    monkeypatch.setattr(settings, "OLLAMA_AUTO_START", False)

    resp = await client.get("/api/models", headers=headers)
    assert resp.status_code == 200
    assert resp.json() == []
    assert "ollama" in (resp.headers.get(
        "x-sangam-incomplete-providers") or "")

    resp = await _chat(client, headers)
    assert resp.status_code == 200, resp.text
    assert "could not connect to Ollama" in resp.text
    assert "ollama serve" in resp.text
    assert "All connection attempts failed" not in resp.text
    assert '"category":"network_error"' in resp.text.replace(" ", "")


@pytest.mark.asyncio
async def test_model_not_downloaded_gives_plain_words_and_next_step(
        client, fake_ollama):
    headers = await _auth(client)
    _FakeOllama.chat_status = 404
    resp = await _chat(client, headers)
    assert resp.status_code == 200, resp.text
    assert "not downloaded in Ollama yet" in resp.text
    assert "ollama pull smollm2:360m" in resp.text
    assert "developer.mozilla.org" not in resp.text
    assert "404 Not Found" not in resp.text
    assert '"category":"model_not_found"' in resp.text.replace(" ", "")


@pytest.mark.asyncio
async def test_legacy_model_id_still_chats(client, fake_ollama):
    headers = await _auth(client)
    resp = await _chat(client, headers, "ollama:smollm2:360m")
    assert resp.status_code == 200, resp.text
    assert "I am your local model." in resp.text


@pytest.mark.asyncio
async def test_free_local_call_never_refused_by_crossed_budget_cap(
        client, fake_ollama):
    """Hard cap already crossed by paid calls: local chat still works."""
    headers = await _auth(client)
    from backend.budgets import preflight, record_usage, save_policy
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from sqlalchemy import select

    async with AsyncSessionLocal() as db:
        user_id = (await db.execute(
            select(User.id).where(User.username == "localuser")
        )).scalar_one()
        await save_policy(db, user_id, {
            "daily_hard_usd": 1.0, "on_hard_cap": "refuse"})
        await record_usage(
            db, user_id, modality="chat", provider="openai",
            model="openai::gpt-test", status="ok",
            input_tokens=1000, output_tokens=1000,
            estimated_cost_usd=5.0)
        await db.commit()

        # Control: a paid call is refused by the crossed cap...
        paid = await preflight(
            db, user_id, provider="openai", model="openai::gpt-test",
            estimate={"estimated_cost_usd": 0.10})
        assert paid["allowed"] is False
        # ...a known-free local call is not.
        free = await preflight(
            db, user_id, provider="ollama", model=MODEL_ID,
            estimate={"estimated_cost_usd": 0.0})
        assert free["allowed"] is True

    resp = await _chat(client, headers)
    assert resp.status_code == 200, resp.text
    assert "I am your local model." in resp.text


def test_find_ollama_exe_checks_windows_install_dirs(monkeypatch, tmp_path):
    from backend.providers import ollama as ollama_mod

    monkeypatch.setattr(ollama_mod.shutil, "which", lambda _name: None)
    exe = tmp_path / "Programs" / "Ollama" / "ollama.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"MZ")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.delenv("ProgramFiles", raising=False)
    monkeypatch.delenv("ProgramFiles(x86)", raising=False)
    assert ollama_mod._find_ollama_exe() == str(exe)


@pytest.mark.asyncio
async def test_auto_start_retries_after_failure(monkeypatch):
    """A failed first attempt must not disable auto-start forever."""
    from backend.providers import ollama as ollama_mod

    monkeypatch.setattr(settings, "OLLAMA_AUTO_START", True)
    monkeypatch.setattr(ollama_mod, "_ollama_process", None)
    monkeypatch.setattr(ollama_mod, "_ollama_start_attempted", True)
    # Long ago: retry is allowed again (exe still missing -> False,
    # but the attempt is made and re-stamped).
    monkeypatch.setattr(ollama_mod, "_ollama_last_start_attempt", 0.0)
    monkeypatch.setattr(ollama_mod, "_find_ollama_exe", lambda: None)
    assert await ollama_mod._try_start_ollama() is False
    assert ollama_mod._ollama_last_start_attempt > 0
    # Immediately after: inside the retry window, no new attempt.
    stamp = ollama_mod._ollama_last_start_attempt
    assert await ollama_mod._try_start_ollama() is False
    assert ollama_mod._ollama_last_start_attempt == stamp
