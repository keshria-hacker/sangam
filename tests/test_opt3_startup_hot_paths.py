"""OPT-3 (Phase 2B batch OPT-3) — startup + hot-path regression tests.

- Chat send reads ``user_preferences`` once per turn (was 6 identical
  SELECTs), and the turn's total statement count stays bounded.
- Project import/export round-trips identically (bulk-insert import
  preserves every message, in order, with fresh ids).
- Startup completes and serves ``/health`` within budget: the app
  imports without the heavy libs (litellm/chromadb/pandas/openai) in a
  fresh subprocess, and a lifespan + first-``/health`` pass is fast
  because the router materialisation is warmed in a background thread
  and ``/health`` is registered before the included routers (P4-E4
  D-P4-E4-1), with the first ``/api`` call still serving on demand.
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

_MAINFILES = Path(__file__).resolve().parents[1]
if str(_MAINFILES) not in sys.path:
    sys.path.insert(0, str(_MAINFILES))

from backend import llm  # noqa: E402
from backend.config import settings  # noqa: E402
from backend.database import AsyncSessionLocal, Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.main import create_app  # noqa: E402
from backend.models import Chat, Message, User  # noqa: E402
from backend.response_events import ResponseEventBuilder  # noqa: E402
from sqlalchemy import event, select  # noqa: E402

PROD_DB_MARKER = "history/sangam.db"
MODEL = "ollama::test-model"


def _bind_test_engine(tmp_path) -> None:
    test_db = tmp_path / "test.db"
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{test_db}"
    reset_engine_for_testing()
    assert PROD_DB_MARKER not in str(settings.DATABASE_URL), "SAFETY ABORT"


@pytest.fixture
async def client(tmp_path):
    _bind_test_engine(tmp_path)
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    app = create_app()
    async with AsyncClient(transport=ASGITransport(app=app, client=("127.0.0.1", 50000)), base_url="http://127.0.0.1") as ac:
        yield ac
    await engine.dispose()


@pytest.fixture
async def auth_client(client):
    resp = await client.post(
        "/api/auth/register",
        json={"username": "tester", "password": "Password123"},
    )
    assert resp.status_code == 201, resp.text
    csrf = client.cookies.get("sangam_csrf")
    if csrf:
        client.headers["X-CSRF-Token"] = csrf
    return client


def _stream_fixture(**request):
    async def _generate():
        builder = ResponseEventBuilder("ollama", request["model_id"], request.get("message_id"))
        yield builder.message_start()
        for ev in builder.text_delta("Saved fixture reply"):
            yield ev
        yield builder.text_end()
        yield builder.message_end()
    return _generate()


@pytest.mark.asyncio
async def test_chat_send_reads_user_preferences_once(auth_client, monkeypatch):
    """OPT-3 (D-OPT3-4): one chat turn reads user_preferences once.

    Before the fix the same turn issued 6 identical SELECTs on
    user_preferences (style override, ADHD style, telemetry opt-in,
    uncertainty post-processing, memory-extraction gate, new-chat
    saved-memory flag). The per-request cache collapses them to 1.
    """
    monkeypatch.setattr(llm, "stream_response_events", _stream_fixture)
    engine = get_engine()
    statements: list[str] = []

    def _count(conn, cursor, statement, parameters, context, executemany):  # noqa: PLR0917 — SQLAlchemy listener signature (6 args, fixed by the API)
        statements.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", _count)
    try:
        async with auth_client.stream("POST", "/api/chat/stream", json={
            "model": MODEL,
            "messages": [{"role": "user", "content": "OPT-3 preference probe."}],
        }) as response:
            raw = b""
            async for chunk in response.aiter_bytes():
                raw += chunk
            assert response.status_code == 200, raw[:500]
        assert b"text_delta" in raw, "no text_delta arrived"
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", _count)
    pref_reads = [s for s in statements if "user_preferences" in s]
    print(f"\nChat send: {len(statements)} statements, "
          f"{len(pref_reads)} user_preferences SELECT(s)")
    assert len(pref_reads) == 1, [s.split("\n")[0][:100] for s in pref_reads]
    # 17 statements before the fix (6 prefs); 13 measured after (1 pref
    # + 1 provider_keys that appears on some runs). Phase 7 added 4
    # intentional statements to a turn (P7-19 milestone, enumerated
    # from the listener): egress_events INSERT + ledger_state SELECT +
    # abstention_decisions INSERT (P7-18 ledgers) and a messages COUNT
    # (P7-11b auto title/tags gate) = 17 measured. Bound at 18 so the
    # provider_keys variance cannot flake the test; the pref_reads == 1
    # assertion above is the OPT-3 contract.
    assert len(statements) <= 18, [s.split("\n")[0][:100] for s in statements]


@pytest.mark.asyncio
async def test_project_import_export_round_trip_identical(auth_client):
    """OPT-3 (D-OPT3-5): the bulk-insert import restores every message.

    Seed a project (3 chats x 50 messages), export it, import the
    snapshot, and export the imported project: the conversations must
    match exactly (same chats in the same order, same messages in the
    same order). Ids are fresh by design; content and order are not.
    """
    async with AsyncSessionLocal() as db:
        owner_id = await db.scalar(select(User.id).where(User.username == "tester"))
        from backend.models import Project

        proj = Project(user_id=owner_id, name="OPT-3 round-trip project")
        db.add(proj)
        await db.flush()
        expected: list[list[dict[str, str]]] = []
        for c in range(3):
            chat = Chat(title=f"Round-trip chat {c}", model=MODEL,
                        owner_id=owner_id, project_id=proj.id, use_saved_memory=False)
            db.add(chat)
            await db.flush()
            rows = [{"chat_id": chat.id, "role": "user" if i % 2 == 0 else "assistant",
                     "content": f"Round-trip note {c}-{i}. " + "body text. " * 6,
                     "model": MODEL}
                    for i in range(50)]
            await db.execute(Message.__table__.insert(), rows)
            expected.append([{"role": r["role"], "content": r["content"]} for r in rows])
        await db.commit()
        project_id = proj.id

    exp = await auth_client.get(f"/api/projects/{project_id}/export")
    assert exp.status_code == 200, exp.text
    payload = exp.content
    imp = await auth_client.post("/api/projects/import", content=payload,
                                 headers={"Content-Type": "application/json"})
    assert imp.status_code == 201, imp.text
    body = imp.json()
    assert body["conversations"] == 3, body
    assert body["messages"] == 150, body
    new_project_id = body["project"]["id"]
    assert new_project_id != project_id

    exp2 = await auth_client.get(f"/api/projects/{new_project_id}/export")
    assert exp2.status_code == 200, exp2.text
    snap2 = exp2.json()
    # Compare by chat title (export orders by updated_at desc, so the
    # list order is newest-first, not insertion order).
    got = {conv["title"]: [{"role": m["role"], "content": m["content"]}
                             for m in conv["messages"]]
           for conv in snap2["conversations"]}
    want = {f"Round-trip chat {c}": expected[c] for c in range(3)}
    assert got == want, "imported messages differ from exported ones"


@pytest.mark.asyncio
async def test_startup_serves_health_within_budget(tmp_path):
    """OPT-3 (D-OPT3-2/D-OPT3-3) as amended by P4-E4 (D-P4-E4-1): lifespan no
    longer blocks on router warm-up — the warm-up runs in a background
    thread, and /health is registered before the included routers, so
    the first /health after lifespan answers fast. The first /api call
    must still work (materialisation on demand, serialised by
    FastAPI's per-router lock). Bounds are deliberately lenient for
    loaded CI; the measured in-process value is ~0.01–0.1 s.
    """
    import os

    from cryptography.fernet import Fernet

    _bind_test_engine(tmp_path)
    os.environ["MASTER_KEY"] = Fernet.generate_key().decode()
    engine = get_engine()
    app = create_app()
    started = time.perf_counter()
    async with app.router.lifespan_context(app):
        lifespan_ms = (time.perf_counter() - started) * 1000
        transport = ASGITransport(app=app, client=("127.0.0.1", 50000))
        async with AsyncClient(transport=transport, base_url="http://127.0.0.1") as ac:  # FIX5-SEC detailed health loopback-only
            t0 = time.perf_counter()
            first = await ac.get("/health")
            first_ms = (time.perf_counter() - t0) * 1000
            assert first.status_code == 200, first.text
            assert first.json()["status"] == "healthy"
            t0 = time.perf_counter()
            second = await ac.get("/health")
            second_ms = (time.perf_counter() - t0) * 1000
            assert second.status_code == 200, second.text
            # D-P4-E4-1: the first /api call after lifespan still serves
            # even if the background warm-up has not finished yet.
            t0 = time.perf_counter()
            api_first = await ac.get("/api/auth/status")
            api_first_ms = (time.perf_counter() - t0) * 1000
            assert api_first.status_code == 200, api_first.text
    print(f"\nLifespan: {lifespan_ms:.0f} ms; first /health: {first_ms:.1f} ms; "
          f"second /health: {second_ms:.1f} ms; first /api/auth/status: "
          f"{api_first_ms:.1f} ms")
    assert first_ms <= 5000, first_ms
    assert second_ms <= 5000, second_ms
    assert api_first_ms <= 15000, api_first_ms
    await engine.dispose()


def test_context_manager_uses_bundled_bpe_without_litellm_import():
    """OPT-3 (D-OPT3-1(d)): token counting works with no BPE cache and no litellm.

    Importing litellm used to set TIKTOKEN_CACHE_DIR to its bundled
    tokenizers dir as an import side effect. With litellm lazily
    imported, the first chat turn would otherwise try to download the
    cl100k_base BPE over the network (unbounded, no timeout). This
    runs the real ``_get_encoding_for_model`` in a fresh subprocess
    with external connections blocked (the isolated fixture's audit
    hook), no cache dir configured, and litellm never imported: it
    must still load the encoding from litellm's bundled BPE files.
    """
    mainfiles = Path(__file__).resolve().parents[1] / "mainfiles"
    code = (
        "import ipaddress, os, sys\n"
        "for v in ('TIKTOKEN_CACHE_DIR','DATA_GYM_CACHE_DIR','HTTP_PROXY','HTTPS_PROXY','http_proxy','https_proxy','ALL_PROXY','all_proxy','NO_PROXY','no_proxy'):\n"
        "    os.environ.pop(v, None)\n"
        "def _hook(event, args):\n"
        "    if event == 'socket.connect' and isinstance(args[1], tuple):\n"
        "        if not ipaddress.ip_address(args[1][0]).is_loopback:\n"
        "            raise OSError('external connections blocked')\n"
        "sys.addaudithook(_hook)\n"
        "sys.path.insert(0, r'" + str(mainfiles) + "')\n"
        "from backend.context_manager import _get_encoding_for_model\n"
        "enc = _get_encoding_for_model('ollama::test-model')\n"
        "print('encoding', enc.name, 'tokens', len(enc.encode('hello world')))\n"
        "print('litellm_imported', 'litellm' in sys.modules)\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True, text=True, timeout=120, check=False,
        cwd=str(mainfiles),
    )
    assert proc.returncode == 0, proc.stderr[-2000:]
    print(f"\nSubprocess encoding output:\n{proc.stdout}")
    assert "encoding cl100k_base tokens 2" in proc.stdout, proc.stdout
    assert "litellm_imported False" in proc.stdout, proc.stdout


def test_app_import_defers_heavy_libraries(tmp_path):
    """OPT-3 (D-OPT3-1): importing backend.main skips litellm/chromadb/pandas.

    Runs in a fresh subprocess so the result cannot depend on what
    other tests already imported in this process. The heavy libs must
    not be in sys.modules after the import, and the import itself must
    complete well inside the old ~9–14 s budget.
    P4-E4 (D-P4-E4-2): the ``openai`` SDK joins the deferred set —
    only the Gemini / OpenAI-compatible providers need it, at live
    completion time, never at startup.
    """
    # The subprocess must import from the same tree this test file lives
    # in — under the isolated runner that is the snapshot copy, not the
    # working repo. `backend` lives under <root>/mainfiles.
    mainfiles = Path(__file__).resolve().parents[1] / "mainfiles"
    code = (
        "import os, sys, time\n"
        "for v in ('HTTP_PROXY','HTTPS_PROXY','http_proxy','https_proxy','ALL_PROXY','all_proxy','NO_PROXY','no_proxy'):\n"
        "    os.environ.pop(v, None)\n"
        "os.environ['TEST_MODE']='1'\n"
        "os.environ['SANGAM_MOCK_PROVIDER']='1'\n"
        "sys.path.insert(0, r'" + str(mainfiles) + "')\n"
        "t0=time.perf_counter()\n"
        "import backend.main\n"
        "print(f\"import_s={time.perf_counter()-t0:.2f}\")\n"
        "for m in ('litellm','chromadb','pandas','openai'):\n"
        "    print(f'{m}={m in sys.modules}')\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True, text=True, timeout=120, check=False,
        cwd=str(mainfiles),
    )
    assert proc.returncode == 0, proc.stderr[-2000:]
    print(f"\nSubprocess import output:\n{proc.stdout}")
    assert "litellm=False" in proc.stdout, proc.stdout
    assert "chromadb=False" in proc.stdout, proc.stdout
    assert "pandas=False" in proc.stdout, proc.stdout
    assert "openai=False" in proc.stdout, proc.stdout
    import_s = float(
        next(line.split("=", 1)[1] for line in proc.stdout.splitlines()
             if line.startswith("import_s="))
    )
    assert import_s <= 15.0, import_s
