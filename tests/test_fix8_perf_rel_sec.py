"""FIX8 hunt C — speed / reliability / security (fix round 8).

Measured before (base 2b3c8559, this VM): cold uvicorn to
/api/health 3.98-4.20 s; import backend.main 3.64 s; first-load
453,064 B gz source (budget 455,000) / 319,674 B gz wire; mock
chat TTFT 51-81 ms warm (2,965 ms first-ever in-process, lazy
imports); unauth GET sweep 617 paths 0 5xx (601x401), auth sweep
0 5xx; code-graph domains 7,099,915 B / diagnosis 328 ms warm
CPU computed on the event loop; telling stale-source resolution
one db.get per pending telling on the phone poll path; spec list
one version query per artifact. No local Ollama in this VM, so
no local-model TTFT is claimed here. Full record:
docs/planning/fix8/FIX8-PERF-REL-SEC.md.
"""
from __future__ import annotations

import asyncio
import os
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path / 'fix8.db'}")
    reset_engine_for_testing()

    async def _create_all():
        from backend.database import _register_models

        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app(), raise_server_exceptions=False)


def _auth(client, username="fix8_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    assert r.status_code in (200, 201), r.text
    data = r.json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _counter():
    from backend.database import get_engine
    from sqlalchemy import event

    counter = {"n": 0}

    @event.listens_for(get_engine().sync_engine, "before_cursor_execute")
    def _count(*_args):
        counter["n"] += 1

    return counter


async def _user_id():
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from sqlalchemy import select

    async with AsyncSessionLocal() as db:
        return (await db.execute(select(User))).scalars().first().id


# ---------------------------------------------------------------- speed

def test_telling_stale_sources_batched(tmp_path, monkeypatch):
    """Phone poll path: 30 pending reminder tellings must not cost
    30 source lookups. Stale (done) closes, fresh stays."""
    client = _api_client(tmp_path, monkeypatch)
    _auth(client)
    now = datetime.now(UTC).replace(tzinfo=None)

    async def seed():
        from backend.database import AsyncSessionLocal
        from backend.life_models import LifeEntry
        from backend.telling_models import TellingEvent

        uid = await _user_id()
        async with AsyncSessionLocal() as db:
            for i in range(30):
                due = now - timedelta(hours=1)
                db.add(LifeEntry(
                    id=f"life{i:04d}", user_id=uid, kind="reminder",
                    title=f"R{i}", due_at=due, done=(i % 2 == 0)))
                db.add(TellingEvent(
                    id=f"tell{i:04d}", user_id=uid, source="reminder",
                    title=f"R{i}", status="pending",
                    dedupe_key=f"{uid}:reminder:life{i:04d}:{due.isoformat()}"))
            await db.commit()
        return uid

    uid = asyncio.run(seed())

    async def run():
        from backend.database import AsyncSessionLocal
        from backend.telling import _resolve_stale_sources

        async with AsyncSessionLocal() as db:
            closed = await _resolve_stale_sources(db, uid, now)
            await db.commit()
            return closed

    counter = _counter()
    counter["n"] = 0
    closed = asyncio.run(run())
    assert closed == 15  # the done half
    # telling list + one batched entry lookup (+ flush) — was 31+.
    assert counter["n"] <= 5, counter["n"]


def test_mark_spoken_batched(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    _auth(client)

    async def seed():
        from backend.database import AsyncSessionLocal
        from backend.telling_models import TellingEvent

        uid = await _user_id()
        async with AsyncSessionLocal() as db:
            for i in range(20):
                db.add(TellingEvent(
                    id=f"spk{i:04d}", user_id=uid, source="job",
                    title="T", status="pending",
                    dedupe_key=f"{uid}:job:{i}"))
            await db.commit()
        return uid

    uid = asyncio.run(seed())

    async def run():
        from backend.database import AsyncSessionLocal
        from backend.telling import mark_spoken

        async with AsyncSessionLocal() as db:
            n = await mark_spoken(
                db, user_id=uid,
                event_ids=[f"spk{i:04d}" for i in range(20)])
            await db.commit()
            return n

    counter = _counter()
    counter["n"] = 0
    assert asyncio.run(run()) == 20
    assert counter["n"] <= 4, counter["n"]


def test_spec_list_one_version_query(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    _auth(client)

    async def seed():
        from backend.database import AsyncSessionLocal
        from backend.models import (
            Artifact,
            ArtifactVersion,
            Project,
            ProjectDocument,
        )

        uid = await _user_id()
        async with AsyncSessionLocal() as db:
            db.add(Project(id="proj1", user_id=uid, name="P"))
            for i in range(15):
                db.add(Artifact(
                    id=f"art{i:03d}", user_id=uid, type="spec",
                    title="Thing — constitution"))
                db.add(ProjectDocument(
                    project_id="proj1", artifact_id=f"art{i:03d}"))
                for v in (1, 2):
                    db.add(ArtifactVersion(
                        id=f"ver{i:03d}-{v}", artifact_id=f"art{i:03d}",
                        version=v,
                        content=(f"<!-- spec-pipeline: eng-{i:04x} -->\n"
                                 if v == 2 else "old\n")))
            await db.commit()
        return uid

    uid = asyncio.run(seed())

    async def run():
        from backend.database import AsyncSessionLocal
        from backend.spec_workflow import list_project_specs

        async with AsyncSessionLocal() as db:
            return await list_project_specs(db, "proj1", uid)

    counter = _counter()
    counter["n"] = 0
    out = asyncio.run(run())
    assert len(out) == 15
    # artifacts + batched versions + batched chain — was 15 + 30.
    assert counter["n"] <= 5, counter["n"]


def test_code_graph_cpu_off_event_loop(monkeypatch):
    """Diagnosis/domains/export/review/orphans compute must not
    stall the loop (chat + phone polls share it)."""
    from backend.api_routes import code_graph_routes as cg

    async def fake_graph(root, request=None):  # P51B108-G: _graph_or_error gained request
        return {"symbols": {}, "fingerprint": {}, "stats": {}}, None

    monkeypatch.setattr(cg, "_graph_or_error", fake_graph)

    def slow(*_a, **_k):
        time.sleep(0.35)
        return {"ok": True, "domains": [], "snapshot": {},
                "dropped_empty": 0}

    monkeypatch.setattr(cg, "diagnose_architecture", slow)
    monkeypatch.setattr(cg, "compute_domains", slow)
    monkeypatch.setattr(cg, "domain_payload", lambda *_a, **_k: {})
    monkeypatch.setattr(cg, "export_graph_json", slow)
    monkeypatch.setattr(cg, "review_graph", slow)
    monkeypatch.setattr(cg, "find_orphans", slow)
    monkeypatch.setattr(cg, "probe_fingerprint",
                        lambda *_a, **_k: (None, None))

    async def probe(coro_factory):
        ticks = 0

        async def ticker():
            nonlocal ticks
            for _ in range(60):
                await asyncio.sleep(0.01)
                ticks += 1

        task = asyncio.create_task(ticker())
        await coro_factory()
        task.cancel()
        return ticks

    user = SimpleNamespace(id="u1")
    for factory in (
        lambda: cg.graph_diagnosis(root=None, layers=None, top_n=20,
                                   user=user),
        lambda: cg.graph_domains(root=None, with_labels=False,
                                 model_id=None, idempotency_key=None,
                                 db=None, user=user),
        lambda: cg.graph_export(format="json", root=None, user=user),
        lambda: cg.graph_review(root=None, user=user),
        lambda: cg.graph_orphans(root=None, user=user),
    ):
        ticks = asyncio.run(probe(factory))
        # 0.35 s of CPU on the loop would starve the ticker to ~0.
        assert ticks >= 10, ticks


def test_code_graph_conditional_etag(monkeypatch):
    """Repeat domains/export answers honour If-None-Match (304/0B)
    instead of re-shipping megabytes to the phone/laptop."""
    from backend.api_routes import code_graph_routes as cg
    from starlette.requests import Request

    async def fake_graph(root, request=None):  # P51B108-G: _graph_or_error gained request
        return {"symbols": {}}, None

    monkeypatch.setattr(cg, "_graph_or_error", fake_graph)
    monkeypatch.setattr(cg, "export_graph_json",
                        lambda _g: {"nodes": ["x" * 5000]})
    user = SimpleNamespace(id="u1")

    def req(headers=None):
        raw = [(k.lower().encode(), v.encode())
               for k, v in (headers or {}).items()]
        return Request({"type": "http", "method": "GET",
                        "path": "/api/code-graph/export",
                        "headers": raw})

    first = asyncio.run(cg.graph_export(
        format="json", root=None, user=user, request=req()))
    etag = first.headers.get("etag")
    assert etag and first.status_code == 200
    second = asyncio.run(cg.graph_export(
        format="json", root=None, user=user,
        request=req({"X-Sangam-If-None-Match": etag})))
    assert second.status_code == 304
    assert len(second.body) == 0


# ----------------------------------------------------------- reliability

def test_wrong_type_json_rows_degrade(tmp_path, monkeypatch):
    """Valid JSON of the wrong shape in stored rows (legacy/corrupt)
    must degrade, never 500: agent versions, question answer."""
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)

    async def seed():
        from backend.database import AsyncSessionLocal
        from backend.hooks import AgentApproval
        from backend.models import AgentRun, CustomAgent, CustomAgentVersion

        uid = await _user_id()
        async with AsyncSessionLocal() as db:
            db.add(CustomAgent(id="agent1", user_id=uid, name="A"))
            db.add(CustomAgentVersion(
                id="ver1", agent_id="agent1", user_id=uid, version=1,
                snapshot_json="[]"))
            db.add(AgentRun(id="run1", user_id=uid, kind="agent",
                            title="T"))
            from backend.api_routes.ambient_routes import QUESTION_TOOL
            db.add(AgentApproval(
                id="ask1", run_id="run1", tool=QUESTION_TOOL,
                args_json="[]", status="pending"))
            await db.commit()

    asyncio.run(seed())
    r = client.get("/api/agents/agent1/versions", headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["versions"][0]["name"] is None
    r = client.post("/api/approvals/ask1/answer",
                    json={"answers": {}}, headers=headers)
    assert r.status_code != 500, r.text


def test_wrong_type_json_units():
    import json as _json

    from backend.artifact_capability import regenerate_content

    out = regenerate_content("chart", "[]", rows=[{"label": "a", "value": 1}])
    assert _json.loads(out)["title"] == "Chart"
    out = regenerate_content("chart", '"text"', rows=[{"label": "a", "value": 1}])
    assert _json.loads(out)["title"] == "Chart"


def test_kb_sync_remote_wrong_shape(monkeypatch):
    """A broken/hostile GitHub-shaped reply (list, invalid JSON)
    is a plain WatchedFolderError, not a crash of the sync loop."""
    from backend import kb_sync

    source = SimpleNamespace(
        path="owner/repo", remote_branch="", remote_path="",
        secret_encrypted=None)
    monkeypatch.setattr(kb_sync, "parse_github_repo",
                        lambda _p: "owner/repo", raising=False)

    async def run(body):
        async def transport(path, token, accept=None):
            return 200, body
        try:
            await kb_sync._fetch_github_entries(
                source, {}, transport=transport)
        except kb_sync.WatchedFolderError:
            return "plain"
        return "other"

    for body in ("[]", "not json", '"x"', "123"):
        assert asyncio.run(run(body)) == "plain", body


def test_webhook_body_capped():
    """Notify/gotify/automation senders only use 2,000 chars; a
    hostile endpoint must not buffer an unbounded body first."""
    import httpx
    from backend import automation_integrations, gotify, notify_channels

    pulled = {"bytes": 0}

    def handler(request):
        async def gen():
            for _ in range(200):
                chunk = b"x" * 65536
                pulled["bytes"] += len(chunk)
                yield chunk
        return httpx.Response(200, content=gen())

    transport = httpx.MockTransport(handler)

    async def run(mod, coro):
        orig = mod.async_client
        mod.async_client = lambda **kw: httpx.AsyncClient(
            transport=transport, **{k: v for k, v in kw.items()
                                    if k != "verify"})
        try:
            pulled["bytes"] = 0
            status, text = await coro()
            return status, text, pulled["bytes"]
        finally:
            mod.async_client = orig

    for mod, coro in (
        (notify_channels,
         lambda: notify_channels._http_post_default(
             "https://example.com/hook", {"a": 1})),
        (gotify,
         lambda: gotify._http_post_default(
             "https://example.com/hook", {"a": 1})),
        (automation_integrations,
         lambda: automation_integrations._http_post_default(
             "https://example.com/hook", {"a": 1})),
    ):
        status, text, got = asyncio.run(run(mod, coro))
        assert status == 200 and len(text) <= 2000
        assert got <= 262144, (mod.__name__, got)


def test_font_cache_bounded(real_pil):
    from backend import poster_design

    poster_design._font_cache.clear()
    font = _ROOT / "mainfiles/frontend/assets/fonts/Inter-latin.ttf"
    for size in range(8, 8 + 300):
        poster_design._load_font(font, size)
    assert len(poster_design._font_cache) <= 128


def test_panes_and_machines_bounded():
    from backend import code_depth

    code_depth._panes.clear()
    code_depth._machines.clear()
    for _ in range(80):
        pane = code_depth.pane_create("owner1", "https://example.com")
        code_depth.pane_stop("owner1", pane["id"])
    assert len(code_depth._panes) <= 64
    assert len(code_depth.pane_list("owner1")) <= 64
    added = 0
    try:
        for i in range(300):
            code_depth.machine_add("owner1", f"m{i}", f"host{i}.local",
                                   "user1")
            added += 1
    except code_depth.CodeDepthError:
        pass
    assert len(code_depth._machines) <= 256
    assert added <= 256


# -------------------------------------------------------------- security

def test_secret_scrub_key_hints():
    import json as _json

    from backend.response_events import redact_secrets
    from backend.run_history import scrub_replay_value

    secret = "ZQXWSECRETVALUE9876"
    obj = {
        "headers": {"x-api-key": secret, "x-auth-token": secret},
        "webhook_url": f"https://hooks.example.com/{secret}",
        "auth": secret, "bearer": secret, "session_id": secret,
        "cookie": secret, "author_name": "Abhishek",
        "token_count": 42, "tokens": 7,
    }
    out = scrub_replay_value(obj)
    assert secret not in _json.dumps(out)
    assert out["author_name"] == "Abhishek"
    assert out["token_count"] == 42
    assert secret not in redact_secrets(
        f"webhook_url=https://hooks.example.com/{secret}")
    assert secret not in redact_secrets(
        f"callback_url: https://example.com/cb?token={secret}")


def test_skill_scans_off_event_loop(monkeypatch):
    """Repo-wide skill checks measured 1.5 s of filesystem scan on
    the event loop; the scan body now runs in a thread."""
    from backend.skills import api_skills, verify

    def slow_checks(_d):
        time.sleep(0.02)
        return {"name": "x"}

    monkeypatch.setattr(verify, "run_skill_checks", slow_checks)

    async def probe():
        ticks = 0

        async def ticker():
            nonlocal ticks
            for _ in range(60):
                await asyncio.sleep(0.01)
                ticks += 1

        task = asyncio.create_task(ticker())
        out = await api_skills.repo_wide_skill_checks()
        task.cancel()
        return ticks, out

    ticks, out = asyncio.run(probe())
    assert out["skills"]
    assert ticks >= 10, ticks
