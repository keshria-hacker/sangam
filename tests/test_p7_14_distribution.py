"""P7-14: personal distribution — publish-as-page, embed widget,
agent/prompt packages, annotation→dataset→eval loop."""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

MOCK = "mock::smoke-test"


def _api_client(tmp_path, monkeypatch):
    import backend.models  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p714.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    client.cookies.clear()  # Bearer path; a second account's cookie
    # would otherwise CSRF-clash with the first account's header.
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _auth_other(client, username):
    import secrets

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User

    async def seed():
        salt = secrets.token_hex(16)
        async with AsyncSessionLocal() as db:
            db.add(User(username=username, password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()

    asyncio.run(seed())
    return _auth(client, username)


def _seed(username, *, artifact_content="# Hello\nPublished body.",
          artifact_type="doc", note_content="Note body here."):
    """Artifact + note + chat with rated replies for one user."""
    import uuid

    from backend.database import AsyncSessionLocal
    from backend.models import (
        Artifact,
        ArtifactVersion,
        Chat,
        Message,
        Notebook,
        NotebookNote,
        User,
    )
    from sqlalchemy import select

    async def seed():
        async with AsyncSessionLocal() as db:
            user = await db.scalar(select(User).where(User.username == username))
            artifact = Artifact(id=uuid.uuid4().hex, user_id=user.id,
                                title="My Page", type=artifact_type)
            db.add(artifact)
            await db.flush()
            db.add(ArtifactVersion(id=uuid.uuid4().hex, artifact_id=artifact.id,
                                   version=1, content=artifact_content))
            notebook = Notebook(id=uuid.uuid4().hex, user_id=user.id, name="NB")
            db.add(notebook)
            await db.flush()
            note = NotebookNote(id=uuid.uuid4().hex, notebook_id=notebook.id,
                                user_id=user.id, title="My Note",
                                content=note_content)
            db.add(note)
            chat = Chat(title="Rated", model=MOCK, owner_id=user.id)
            db.add(chat)
            await db.flush()
            msgs = []
            for role, content, feedback, note_text in (
                ("user", "What is the capital of France?", None, None),
                ("assistant", "Paris is the capital of France.", "up", None),
                ("user", "Name a primary colour.", None, None),
                ("assistant", "Green is a primary colour.", "down",
                 "Say red blue yellow are primary colours"),
            ):
                msg = Message(chat_id=chat.id, role=role, content=content,
                              model=MOCK if role == "assistant" else None,
                              feedback=feedback, feedback_note=note_text)
                db.add(msg)
                await db.flush()
                msgs.append(msg.id)
            await db.commit()
            return {"user_id": user.id, "artifact_id": artifact.id,
                    "note_id": note.id, "chat_id": chat.id, "msg_ids": msgs}

    return asyncio.run(seed())


def _make_pat(client, headers, scopes=("chat",), name="embed"):
    resp = client.post("/api/security/api-tokens",
                       json={"name": name, "scopes": list(scopes)}, headers=headers)
    assert resp.status_code in (200, 201), resp.text
    return resp.json()


# ------------------------------------------------------------------ units
def test_pure_helpers():
    from backend.distribution import (
        RateLimiter,
        build_package,
        normalize_origin,
        normalize_origins,
        score_annotation_case,
        validate_package,
    )

    assert normalize_origin("https://Example.com/") == "https://example.com"
    assert normalize_origin("https://example.com:8443") == "https://example.com:8443"
    for bad in ("https://example.com/path", "https://*.example.com",
                "ftp://example.com", "example.com", "https://user@example.com",
                "https://example.com?q=1", ""):
        assert normalize_origin(bad) is None, bad
    assert normalize_origins(["https://a.com", "https://a.com/"]) == ["https://a.com"]

    limiter = RateLimiter(limit=2, window_seconds=60)
    assert limiter.allow("k", now=0) and limiter.allow("k", now=1)
    assert not limiter.allow("k", now=2)
    assert limiter.allow("k", now=61)

    package = build_package([{"kind": "prompt", "title": "T", "body": "B"}],
                            exported_at="2026-12-12T00:00:00+00:00")
    items, verified = validate_package(package)
    assert verified and items[0]["title"] == "T"
    package["items"][0]["body"] = "tampered"
    try:
        validate_package(package)
        raise AssertionError("tampered package accepted")
    except ValueError as exc:
        # P51B124-A: plain words, no checksum jargon.
        assert "changed or damaged" in str(exc)
        assert "checksum" not in str(exc)

    good = score_annotation_case(
        "Red blue yellow are primary colours.", rating=-1,
        reference_reply="Green is a primary colour.",
        correction="Say red blue yellow are primary colours")
    assert good["passed"], good
    bad = score_annotation_case(
        "Green again.", rating=-1,
        reference_reply="Green is a primary colour.",
        correction="Say red blue yellow are primary colours")
    assert not bad["passed"]
    up = score_annotation_case("Paris is the capital of France.", rating=1,
                               reference_reply="Paris is the capital of France.")
    assert up["passed"]
    assert not score_annotation_case("", rating=1)["passed"]


# ------------------------------------------------------------- publish
def test_publish_page_lifecycle(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "pub714")
    other = _auth_other(client, "pub714b")
    seeded = _seed("pub714")

    resp = client.post("/api/distribution/pages",
                       json={"kind": "artifact", "source_id": seeded["artifact_id"],
                             "expires_in_hours": 24}, headers=headers)
    assert resp.status_code == 201, resp.text
    data = resp.json()
    token, page_id = data["token"], data["page"]["id"]
    assert token in data["url"] and "#" in data["url"]

    # Public fetch: snapshot only, no owner/source leakage.
    public = client.post("/api/public/page", json={"token": token})
    assert public.status_code == 200, public.text
    body = public.json()
    assert body["title"] == "My Page" and "Published body" in body["content"]
    assert "user_id" not in body and "source_id" not in body
    assert "noindex" in public.headers.get("x-robots-tag", "")

    # Shell carries strict CSP + frame denial.
    shell = client.get("/api/public/page")
    assert shell.status_code == 200
    assert "frame-ancestors 'none'" in shell.headers["content-security-policy"]
    assert shell.headers["x-frame-options"] == "DENY"

    # Snapshot is frozen: editing the artifact does not leak.
    client.put(f"/api/artifacts/{seeded['artifact_id']}",
               json={"title": "My Page", "content": "SECRET NEW DRAFT"},
               headers=headers)
    again = client.post("/api/public/page", json={"token": token}).json()
    assert "SECRET" not in again["content"]

    # Other account: cannot list/revoke/republish, cannot publish mine.
    assert client.get("/api/distribution/pages", headers=other).json()["pages"] == []
    assert client.delete(f"/api/distribution/pages/{page_id}",
                         headers=other).status_code == 404
    assert client.post("/api/distribution/pages",
                       json={"kind": "note", "source_id": seeded["note_id"]},
                       headers=other).status_code == 404

    # Republish rotates token + snapshot; old link dies.
    resp = client.post(f"/api/distribution/pages/{page_id}/republish",
                       json={"expires_in_hours": 24}, headers=headers)
    assert resp.status_code == 200, resp.text
    new_token = resp.json()["token"]
    assert new_token != token
    assert client.post("/api/public/page", json={"token": token}).status_code == 404
    fresh = client.post("/api/public/page", json={"token": new_token}).json()
    assert "SECRET NEW DRAFT" in fresh["content"]

    # Revoke + garbage tokens are indistinguishable 404s.
    assert client.delete(f"/api/distribution/pages/{page_id}",
                         headers=headers).status_code == 200
    revoked = client.post("/api/public/page", json={"token": new_token})
    garbage = client.post("/api/public/page", json={"token": "sg_page_nope"})
    assert revoked.status_code == garbage.status_code == 404
    assert revoked.json()["detail"] == garbage.json()["detail"]


def test_publish_note_and_expiry(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "note714")
    seeded = _seed("note714")
    resp = client.post("/api/distribution/pages",
                       json={"kind": "note", "source_id": seeded["note_id"],
                             "expires_in_hours": 1}, headers=headers)
    assert resp.status_code == 201, resp.text
    token = resp.json()["token"]
    assert client.post("/api/public/page", json={"token": token}).status_code == 200

    # Force expiry in the DB: public fetch now 404s like a bad token.
    from datetime import UTC, datetime, timedelta

    from backend.database import AsyncSessionLocal
    from backend.distribution import PublishedPage
    from sqlalchemy import update

    async def expire():
        async with AsyncSessionLocal() as db:
            await db.execute(update(PublishedPage).values(
                expires_at=datetime.now(UTC) - timedelta(hours=1)))
            await db.commit()

    asyncio.run(expire())
    assert client.post("/api/public/page", json={"token": token}).status_code == 404
    listed = client.get("/api/distribution/pages", headers=headers).json()["pages"]
    assert listed[0]["expired"] is True


# ---------------------------------------------------------------- embed
def test_embed_widget_flow_and_caps(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "emb714")
    _seed("emb714")
    pat = _make_pat(client, headers)
    pat_id = pat["id"]

    # admin-lite PAT cannot power a widget.
    admin_pat = _make_pat(client, headers, scopes=("chat", "admin-lite"), name="admin")
    admin_id = admin_pat["id"]
    resp = client.post("/api/distribution/embeds", json={
        "name": "Site", "pat_id": admin_id, "origins": ["https://example.com"]},
        headers=headers)
    assert resp.status_code == 422, resp.text
    # Wildcard/path origins refused.
    resp = client.post("/api/distribution/embeds", json={
        "name": "Site", "pat_id": pat_id, "origins": ["https://*.example.com"]},
        headers=headers)
    assert resp.status_code == 422

    resp = client.post("/api/distribution/embeds", json={
        "name": "Site chat", "pat_id": pat_id,
        "origins": ["https://example.com"], "model_id": MOCK,
        "daily_message_limit": 2, "daily_usd_cap": 1.0}, headers=headers)
    assert resp.status_code == 201, resp.text
    data = resp.json()
    widget_id, key = data["widget"]["id"], data["embed_key"]
    assert "sg_pat_" not in data["snippet"] and key in data["snippet"]

    chat_url = f"/api/public/embed/{widget_id}/chat"
    # Wrong origin / missing origin / wrong key: uniform 403, no CORS echo.
    for hdrs, payload in (
        ({"Origin": "https://evil.example"}, {"key": key, "message": "hi"}),
        ({}, {"key": key, "message": "hi"}),
        ({"Origin": "https://example.com"}, {"key": "sg_embed_wrong", "message": "hi"}),
    ):
        resp = client.post(chat_url, json=payload, headers=hdrs)
        assert resp.status_code == 403, resp.text
        assert "access-control-allow-origin" not in resp.headers

    # Preflight only for allowlisted origin.
    pre = client.options(chat_url, headers={"Origin": "https://example.com"})
    assert pre.status_code == 204
    assert pre.headers["access-control-allow-origin"] == "https://example.com"
    assert client.options(chat_url,
                          headers={"Origin": "https://evil.example"}).status_code == 403

    # Happy path (mock model), CORS echoed, usage reserved.
    ok = client.post(chat_url, json={"key": key, "message": "Hello widget"},
                     headers={"Origin": "https://example.com"})
    assert ok.status_code == 200, ok.text
    assert ok.json()["reply"]
    assert ok.headers["access-control-allow-origin"] == "https://example.com"

    # Daily message cap (2) binds on the third message.
    assert client.post(chat_url, json={"key": key, "message": "again"},
                       headers={"Origin": "https://example.com"}).status_code == 200
    capped = client.post(chat_url, json={"key": key, "message": "third"},
                         headers={"Origin": "https://example.com"})
    assert capped.status_code == 429

    listed = client.get("/api/distribution/embeds", headers=headers).json()["widgets"]
    assert listed[0]["today"]["messages"] == 2

    # Revoking the bound PAT kills the widget even under the cap.
    client.put(f"/api/distribution/embeds/{widget_id}",
               json={"daily_message_limit": 100}, headers=headers)
    revoke = client.delete(f"/api/security/api-tokens/{pat_id}", headers=headers)
    assert revoke.status_code in (200, 204), revoke.text
    dead = client.post(chat_url, json={"key": key, "message": "hi"},
                       headers={"Origin": "https://example.com"})
    assert dead.status_code == 403

    # Widget script is public and keyless.
    script = client.get("/api/public/embed.js")
    assert script.status_code == 200 and "data-widget" in script.text
    assert key not in script.text


# -------------------------------------------------------------- packages
def test_package_export_import(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "pkg714")
    other = _auth_other(client, "pkg714b")

    agent = client.post("/api/agents", json={
        "name": "Researcher", "description": "digs", "system_prompt": "Be thorough.",
        "model_id": MOCK, "tool_names": ["web_search", "not_a_tool"],
        "approval_policy": "automatic", "mcp_enabled": True}, headers=headers)
    assert agent.status_code in (200, 201), agent.text
    agent_id = agent.json()["id"]
    prompt = client.post("/api/prompts", json={
        "title": "Summarise", "body": "Summarise {{text}}", "tags": ["work"]},
        headers=headers)
    assert prompt.status_code in (200, 201), prompt.text

    exported = client.post("/api/distribution/packages/export",
                           json={"all": True}, headers=headers)
    assert exported.status_code == 200, exported.text
    assert "attachment" in exported.headers["content-disposition"]
    package = exported.json()
    assert package["format"] == "sangam-package" and package["checksum"]
    blob = exported.text
    assert agent_id not in blob and "user_id" not in blob

    # Import into the other account: defensive defaults applied.
    imported = client.post("/api/distribution/packages/import",
                           json={"package": package}, headers=other)
    assert imported.status_code == 201, imported.text
    data = imported.json()
    assert data["checksum_verified"] is True and len(data["created"]) == 2
    agents = client.get("/api/agents", headers=other).json()
    assert len(agents) == 1
    assert agents[0]["approval_policy"] == "default"  # not smuggled automatic
    assert agents[0]["mcp_enabled"] is False
    assert "not_a_tool" not in agents[0]["tool_names"]
    prompts = client.get("/api/prompts", headers=other).json()
    prompt_rows = prompts["prompts"] if isinstance(prompts, dict) else prompts
    assert any(p["title"] == "Summarise" for p in prompt_rows)

    # Tampered package refused; foreign export refused.
    package["items"][0]["name"] = "Tampered"
    assert client.post("/api/distribution/packages/import",
                       json={"package": package}, headers=other).status_code == 422
    assert client.post("/api/distribution/packages/export",
                       json={"agent_ids": [agent_id]},
                       headers=other).status_code == 404


# ------------------------------------------------------------ eval loop
def test_annotation_dataset_eval_loop(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "eval714")
    other = _auth_other(client, "eval714b")
    seeded = _seed("eval714")

    # Annotate endpoint: correction on the thumbs-down reply.
    down_msg = seeded["msg_ids"][3]
    resp = client.post("/api/distribution/annotations", json={
        "message_id": down_msg, "rating": -1,
        "correction": "Say red blue yellow are primary colours"}, headers=headers)
    assert resp.status_code == 201, resp.text
    assert client.post("/api/distribution/annotations", json={
        "message_id": down_msg, "rating": -1}, headers=other).status_code == 404

    built = client.post("/api/distribution/eval-loop/datasets",
                        json={"name": "My ratings"}, headers=headers)
    assert built.status_code == 201, built.text
    dataset = built.json()["dataset"]
    assert dataset["case_count"] == 2 and dataset["approved"] is False
    assert dataset["source"]["up"] == 1 and dataset["source"]["down"] == 1
    dataset_id = dataset["id"]

    detail = client.get(f"/api/distribution/eval-loop/datasets/{dataset_id}",
                        headers=headers).json()
    prompts = {c["prompt"] for c in detail["cases"]}
    assert "What is the capital of France?" in prompts
    assert client.get(f"/api/distribution/eval-loop/datasets/{dataset_id}",
                      headers=other).status_code == 404

    # Unapproved dataset cannot spend.
    run = client.post(f"/api/distribution/eval-loop/datasets/{dataset_id}/run",
                      json={"models": [MOCK]}, headers=headers)
    assert run.status_code == 409

    # Patch a case with a verbatim expectation, approve, run on mock.
    france = next(c for c in detail["cases"] if "France" in c["prompt"])
    patched = client.patch(
        f"/api/distribution/eval-loop/datasets/{dataset_id}/cases/{france['id']}",
        json={"expected_contains": "Paris"}, headers=headers)
    assert patched.status_code == 200, patched.text
    assert client.post(f"/api/distribution/eval-loop/datasets/{dataset_id}/approve",
                       json={}, headers=headers).status_code == 200
    run = client.post(f"/api/distribution/eval-loop/datasets/{dataset_id}/run",
                      json={"models": [MOCK]}, headers=headers)
    assert run.status_code == 200, run.text
    data = run.json()
    assert len(data["results"]) == 2
    assert data["summary"][0]["model"] == MOCK and data["summary"][0]["runs"] == 2
    for result in data["results"]:
        assert result["checks"] and 0.0 <= result["score"] <= 1.0

    results = client.get(f"/api/distribution/eval-loop/datasets/{dataset_id}/results",
                         headers=headers).json()
    assert len(results["results"]) == 2 and results["summary"]

    # Other account has no rated replies: honest 422, no empty dataset.
    assert client.post("/api/distribution/eval-loop/datasets",
                       json={}, headers=other).status_code == 422
