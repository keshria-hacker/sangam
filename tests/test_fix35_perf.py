"""FIX35-D hunt — speed/performance/memory/security.

6 defect groups fixed:

1. PAT fetch/bulk doors still open: provider quota refresh
   (stored-key fetch), knowledge seed (arbitrary sitemap fetch),
   memory consolidate (bulk prune, no confirm), knowledge
   reindex (bulk re-chunk/re-embed), and retrying a fetch_url
   media job (the FIX33-D create guard did not cover the retry
   twin). Session-only / shape-guarded now.
2. Workflow list shipped + parsed every definition (100 rows:
   1.10 MB) for a screen showing name/trigger; canvas loads
   detail. Definition omitted from the list.
3. Automation list shipped full config + check_state (100 rows:
   1.59 MB) for a check-kind badge + 80-char excerpt; edit/toggle
   load detail. SQL-extracted slices only.
4. Workspace pack read/decoded/defense-scanned whole files
   before truncating to 200k chars (32 MB file: 67 MB peak,
   ~15 s scan), on the event loop. Capped read + scan of the
   included text (+ boundary lookahead), off the loop.
5. Legacy/skill file hashing held whole files in memory
   (32 MB: 33.6 MB peak). Streamed; digests identical.
6. Secret scrub leaked 2fa_code/unlock_pattern, vendor/host
   *_key prefixes, github_pat/snmp_community/kerberos_keytab,
   discord_webhook, and value-bearing *_code labels, in both
   mirrored pattern lists.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import sys
import tracemalloc
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from tests.route_request import empty_request

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _db():
    import importlib
    import pkgutil

    import backend
    import backend.account_security_models  # noqa: F401
    import backend.lan_pairing  # noqa: F401
    import backend.models  # noqa: F401
    import backend.note_graph_models  # noqa: F401

    for mod in pkgutil.iter_modules(backend.__path__):
        if mod.name.endswith("_models"):
            importlib.import_module(f"backend.{mod.name}")
    from backend.database import Base

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    seen = {"n": 0}

    @event.listens_for(engine.sync_engine, "before_cursor_execute")
    def _count(conn, cursor, statement, parameters, context,  # noqa: PLR0917
               executemany):
        seen["n"] += 1

    async def _init():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_init())
    maker = async_sessionmaker(engine, class_=AsyncSession,
                               expire_on_commit=False)
    return maker, seen


def _user(db):
    from backend.models import User

    db.add(User(id="u1", username="u1", password_salt="s",
                password_hash="x"))
    return SimpleNamespace(id="u1")


# ---------------------------------------------------------------- G1 PAT

def test_pat_fetch_bulk_doors_session_only():
    from backend.account_security import pat_allows

    blocked = [
        "/api/routing/quota/refresh",
        "/api/knowledge/seed",
        "/api/knowledge/reindex",
        "/api/memory/consolidate",
    ]
    for path in blocked:
        for scopes in (["admin-lite"], ["chat"], ["read"], ["notify"]):
            assert not pat_allows(scopes, "POST", path), (scopes, path)
    # Reads and ordinary writes unchanged.
    assert pat_allows(["read"], "GET", "/api/routing/quota")
    assert pat_allows(["admin-lite"], "POST", "/api/memory")
    assert pat_allows(["admin-lite"], "GET", "/api/knowledge/files")
    assert pat_allows(["admin-lite"], "POST", "/api/chats/c1/messages")


def test_media_job_retry_fetch_url_pat_refused_other_kinds_ok():
    from backend.api_routes.media_jobs_routes import retry_media_job
    from backend.models import MediaJob
    from fastapi import BackgroundTasks, HTTPException

    maker, _seen = _db()
    pat = SimpleNamespace(
        headers={"authorization": "Bearer sg_pat_testtoken"})
    session = SimpleNamespace(headers={})

    async def run():
        async with maker() as db:
            user = _user(db)
            db.add(MediaJob(id="mj-fetch", user_id="u1",
                            kind="fetch_url", status="failed",
                            input_json='{"url": "https://x.test/v"}'))
            db.add(MediaJob(id="mj-tts", user_id="u1", kind="tts",
                            status="failed", input_json='{"text": "hi"}'))
            await db.commit()
        async with maker() as db:
            with pytest.raises(HTTPException) as exc:
                await retry_media_job(
                    "mj-fetch", BackgroundTasks(), request=pat,
                    db=db, user=user)
            assert exc.value.status_code == 403
        async with maker() as db:
            # Ordinary kind under a PAT, and fetch_url under a
            # session, both retry as before.
            out = await retry_media_job(
                "mj-tts", BackgroundTasks(), request=pat,
                db=db, user=user)
            assert out["kind"] == "tts"
            out = await retry_media_job(
                "mj-fetch", BackgroundTasks(), request=session,
                db=db, user=user)
            assert out["kind"] == "fetch_url"

    asyncio.run(run())


# ------------------------------------------------------------- G2/G3 lists

def test_workflow_and_automation_light_lists():
    from backend.api_routes.automations_routes import (
        get_automation,
        list_automations,
    )
    from backend.api_routes.workflows_routes import (
        get_workflow,
        list_workflows,
    )
    from backend.models import Automation, Workflow

    maker, _seen = _db()

    async def run():
        async with maker() as db:
            user = _user(db)
            db.add(Workflow(
                id="wf1", user_id="u1", name="W",
                definition_json=json.dumps(
                    {"nodes": [{"id": "n1",
                                "config": {"prompt": "x" * 5000}}],
                     "edges": []}),
                trigger="manual", enabled=True))
            db.add(Automation(
                id="a1", user_id="u1", name="A", trigger="daily",
                action="agent", enabled=True,
                config_json=json.dumps(
                    {"task": "y" * 5000,
                     "check": {"kind": "url",
                               "headers": {"k": "v" * 500}}}),
                check_state_json=json.dumps(
                    {"excerpt": "z" * 500, "history": ["h" * 500]})))
            db.add(Automation(
                id="a2", user_id="u1", name="B", trigger="hourly",
                action="chat", enabled=False,
                config_json="not json", check_state_json="{broken"))
            await db.commit()
        async with maker() as db:
            workflows = (await list_workflows(
                db=db, user=user))["workflows"]
            assert workflows[0]["name"] == "W"
            assert "definition" not in workflows[0]
            assert "x" * 100 not in json.dumps(workflows)
            detail = await get_workflow("wf1", db=db, user=user)
            assert detail["definition"]["nodes"][0]["config"][
                "prompt"] == "x" * 5000

            autos = (await list_automations(
                empty_request(), db=db, user=user))["automations"]
            by_id = {a["id"]: a for a in autos}
            assert by_id["a1"]["config"] == {"check": {"kind": "url"}}
            assert by_id["a1"]["check_state"] == {"excerpt": "z" * 80}
            assert "y" * 100 not in json.dumps(autos)
            # Corrupt JSON degrades exactly as _serialize did.
            assert by_id["a2"]["config"] == {}
            assert by_id["a2"]["check_state"] == {}
            detail = await get_automation("a1", empty_request(), db=db, user=user)
            assert detail["config"]["task"] == "y" * 5000
            assert detail["check_state"]["excerpt"] == "z" * 500

    asyncio.run(run())


# ------------------------------------------------------------------ G4 pack

def test_pack_capped_read_scan_and_truncation(tmp_path):
    from backend.research.pack import MAX_FILE_CHARS, pack_directory

    (tmp_path / "small.txt").write_text("hello pack", encoding="utf-8")
    (tmp_path / "big.txt").write_text("a" * (MAX_FILE_CHARS + 5000), encoding="utf-8")
    # A secret inside the included text still blocks the file.
    (tmp_path / "notes.txt").write_text(
        ("api_key = '" + 'sk-live-' + 'a' * 16 + "' ") + "b" * 100, encoding="utf-8")
    # A secret straddling the truncation boundary still blocks.
    (tmp_path / "edge.txt").write_text(
        "c" * (MAX_FILE_CHARS - 10)
        + (" api_key = '" + 'sk-live-' + 'a' * 16 + "'"), encoding="utf-8")
    # Binary / non-utf8 keep their filtered reasons.
    (tmp_path / "bin.dat").write_bytes(b"\x00\x01" + b"d" * 100)
    (tmp_path / "bad.txt").write_bytes(b"\xff\xfe" + b"e" * 100)

    out = pack_directory(tmp_path)
    packed = {f["path"] for f in out["files"]}
    assert packed == {"small.txt", "big.txt"}
    filtered = {f["path"]: f["reason"] for f in out["filtered"]}
    assert filtered["notes.txt"] == "secret-like content"
    assert filtered["edge.txt"] == "secret-like content"
    assert filtered["bin.dat"] == "binary content"
    assert filtered["bad.txt"] == "non-utf8 content"
    big = [c for c in out["chunks"] if "big.txt" in c["files"]][0]
    assert "a" * MAX_FILE_CHARS in big["text"]
    assert "a" * (MAX_FILE_CHARS + 1) not in big["text"]


def test_pack_large_file_peak_bounded(tmp_path):
    from backend.research.pack import pack_directory

    (tmp_path / "huge.txt").write_text("a" * (16 * 1024 * 1024), encoding="utf-8")
    tracemalloc.start()
    try:
        out = pack_directory(tmp_path)
        _current, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert out["files"][0]["path"] == "huge.txt"
    # Was ~2x the file size (bytes + decoded + scan copies).
    assert peak < 8 * 1024 * 1024, peak


# ----------------------------------------------------------------- G5 hash

def test_streamed_hashing_digests_identical(tmp_path):
    from backend.legacy_adoption import file_sha256 as adoption_sha
    from backend.legacy_inventory import file_sha256 as inventory_sha
    from backend.legacy_quarantine import file_sha256 as quarantine_sha
    from backend.skills.verify import compute_skill_hash

    blob = tmp_path / "blob.bin"
    blob.write_bytes(b"sangam" * 100_000)
    expected = hashlib.sha256(blob.read_bytes()).hexdigest()
    for fn in (adoption_sha, inventory_sha, quarantine_sha):
        assert fn(blob) == expected

    skill = tmp_path / "skill"
    skill.mkdir()
    (skill / "SKILL.md").write_text("# skill", encoding="utf-8")
    (skill / "asset.bin").write_bytes(b"z" * 300_000)
    manual = hashlib.sha256()
    for name in ("SKILL.md", "asset.bin"):
        manual.update(name.encode("utf-8"))
        manual.update(b"\0")
        manual.update((skill / name).read_bytes())
        manual.update(b"\0")
    assert compute_skill_hash(skill) == manual.hexdigest()

    tracemalloc.start()
    try:
        assert inventory_sha(blob) == expected
        _current, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert peak < 1024 * 1024, peak


# ---------------------------------------------------------------- G6 scrub

@pytest.mark.parametrize("value", [
    "2fa_code=123456",
    "unlock_pattern=12369",
    "openai_key=abc12345",
    "anthropic_key=abc12345",
    "mailgun_key=key-abc123",
    "fcm_server_key=AAAAabc123",
    "apns_key=abc12345",
    "vapid_key=abc12345",
    "host_key=abc12345",
    "node_key=abc12345",
    "cluster_key=abc12345",
    "instance_key=abc12345",
    "machine_key=abc12345",
    "github_pat=abc12345",
    "snmp_community=public123",
    "kerberos_keytab=abc12345",
    "discord_webhook=https://discord.test/api/webhooks/1/abc123",
    "license_code=ABC12345",
    "activation_code=ABC12345",
    "product_code=ABC12345",
    "serial_code=ABC12345",
    "gift_card_code=ABC12345",
    "voucher_code=ABC12345",
    "coupon_code=ABC12345",
])
def test_scrub_new_shapes_both_lists(value):
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets

    secret = value.split("=", 1)[1]
    assert secret not in redact_secrets(value), value
    assert secret not in redact_error_message(value), value


@pytest.mark.parametrize("value", [
    "sort_key=abc12345",
    "cache_key=abc12345",
    "primary_key=abc12345",
    "public_key=abc12345",
    "status_code=200",
    "token_count=12345",
    "promo_code=ABC12345",
    "pattern is required",
    "webhook is required",
    "license code is required",
])
def test_scrub_ordinary_bookkeeping_survives(value):
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets

    assert redact_secrets(value) == value
    assert redact_error_message(value) == value
