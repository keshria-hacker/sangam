"""FIX19 hunt — speed / performance / memory (fix round 19).

Measured before (base e8478332, seeded probes on the throttled VM,
median): quality-loop capabilities/collect loaded full AgentRun
entities for up to 500 runs — the error Text (50 KB seeded) that
the trace never reads cost ~105 ms -> ~7.6 ms with light columns;
collect also re-queried latest criteria per run (N+1, kinds
repeat). Learn scopes hauled extracted_text for 50 files to show
names (~5.0 -> ~1.1 ms). Delegated-runs 5 s poll hauled steps_json
for 20 runs it never returns. Email bulk triage committed per
message (up to 500 commits) and sync triage loaded every untriaged
row unbounded; the extractive summary whitespace-normalised the
whole body (~16 ms for a 112 KB body) to return 240 chars.
Gateway idempotency store was count-bounded (512) but not
byte-bounded. First load 446,367 -> 445,872 B gz (CATALOGUE_KEYS
derived from EN instead of duplicating every key; budget 455,000
unchanged, headroom 9,128 B). Owner speed/mobile protected: no
composer/chat-path or CSS change.
"""
from __future__ import annotations

import asyncio
import gzip
import json
import os
import random
import re
import sys
from pathlib import Path
from types import SimpleNamespace

from tests.route_request import empty_request

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles/frontend"
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _eager_files() -> list[Path]:
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [_FE / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    return list(seen) + [_FE / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]


def test_first_load_pin_and_catalogue_keys_derived():
    source_gz = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                    for p in _eager_files())
    # P51B89-A: exact pin is canonical in fix17 (seam re-pins);
    # this duplicate keeps the durable budget invariant only.
    assert source_gz <= 455_000             # budget unchanged
    catalogue = (_FE / "js/shared/i18n_catalogue.js").read_text(
        encoding="utf-8")
    assert "export const CATALOGUE_KEYS = Object.keys(EN);" in catalogue
    # EN keys appear once (in EN), not duplicated in a key list.
    assert catalogue.count('"welcome_begin"') == 1


# ---------------------------------------------------------------- backend

def _setup_db(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path / 'fix19.db'}")
    reset_engine_for_testing()

    async def _create_all():
        from backend.database import _register_models

        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())


def _session():
    from backend.database import AsyncSessionLocal

    return AsyncSessionLocal()


def _seed_user(db):
    from backend.models import User

    db.add(User(id="u1", username="owner", password_hash="x",
                password_salt="y"))


def test_light_column_lists_payload_identical(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    from backend.kb_sync_models import WatchedFolder
    from backend.models import AgentRun, UploadedFile

    big = "x" * 50_000

    async def _seed():
        async with _session() as db:
            _seed_user(db)
            await db.commit()
            db.add(AgentRun(
                id="d1", user_id="u1", kind="delegated", title="Job",
                status="failed", model="m1", tokens=7, cost_usd=0.5,
                steps_json=big, error="boom"))
            db.add(AgentRun(
                id="a1", user_id="u1", kind="agent", title="Trace",
                status="done", model="m1", tokens=3, cost_usd=0.1,
                steps_json='[{"type": "tool_call", "tool": "shell"}]',
                error=big))
            db.add(WatchedFolder(id="wf1", user_id="u1", name="Docs",
                                 path="/home/docs"))
            db.add(UploadedFile(
                id="f1", owner_id="u1", filename="notes.pdf",
                stored_path="/x/notes.pdf", extension="pdf",
                extracted_text=big))
            await db.commit()

    asyncio.run(_seed())
    from backend.api_routes import learn_routes
    from backend.api_routes.agents_routes import list_delegated_runs
    from backend.api_routes.quality_loop_routes import list_capabilities

    monkeypatch.setattr(learn_routes, "is_enabled", lambda _name: True)

    async def _run():
        async with _session() as db:
            delegated = await list_delegated_runs(
                request=None, db=db, current_user=SimpleNamespace(id="u1"))
            scopes = await learn_routes.list_learn_scopes(
                db=db, user=SimpleNamespace(id="u1"))
            caps = await list_capabilities(
                db=db, user=SimpleNamespace(id="u1"))
            return delegated, scopes, caps

    delegated, scopes, caps = asyncio.run(_run())
    assert delegated["runs"] == [{
        "id": "d1", "title": "Job", "status": "failed", "model": "m1",
        "tokens": 7, "cost_usd": 0.5, "error": "boom",
        "created_at": delegated["runs"][0]["created_at"]}]
    assert scopes["scopes"] == [
        {"kind": "folder", "scope": "folder:wf1", "label": "@wf1",
         "name": "Docs", "detail": "/home/docs"},
        {"kind": "file", "scope": "file:f1", "label": "@f1",
         "name": "notes.pdf", "detail": "pdf"}]
    assert {node["kind"] for node in caps["capabilities"]} == \
        {"delegated", "agent"}
    assert caps["run_count"] == 2


def test_collect_criteria_queried_once_per_kind(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    from backend.models import AgentRun
    from backend.quality_loop_models import QualityCriteria, QualityDataset

    async def _seed():
        async with _session() as db:
            _seed_user(db)
            await db.commit()
            db.add(QualityDataset(
                id="ds1", user_id="u1", name="low", version=1,
                entries_json="[]"))
            for kind in ("agent", "code-agent"):
                db.add(QualityCriteria(
                    user_id="u1", capability=kind, version=1,
                    criteria_json=json.dumps(
                        [{"type": "max_steps", "value": 0}])))
            for i in range(40):
                db.add(AgentRun(
                    id=f"r{i}", user_id="u1",
                    kind="agent" if i % 2 else "code-agent",
                    title=f"t{i}", status="failed",
                    steps_json='[{"type": "tool_call", "tool": "shell"}]',
                    error="x" * 10_000))
            await db.commit()

    asyncio.run(_seed())
    from backend.api_routes.quality_loop_routes import CollectIn, collect_into_dataset
    from backend.database import get_engine
    from sqlalchemy import event

    statements: list[str] = []
    engine = get_engine().sync_engine

    def _count(_conn, _cursor, statement, _params, _ctx, _many):
        if "quality_criteria" in statement:
            statements.append(statement)

    event.listen(engine, "before_cursor_execute", _count)
    try:
        async def _run():
            async with _session() as db:
                return await collect_into_dataset(
                    "low", CollectIn(), db=db,
                    user=SimpleNamespace(id="u1"))

        result = asyncio.run(_run())
    finally:
        event.remove(engine, "before_cursor_execute", _count)
    # 40 runs, 2 kinds: at most one criteria query per kind (was 40).
    assert len(statements) <= 2, len(statements)
    assert result["added"] == 40


def _reference_summary(body_text, subject):
    body = re.sub(r"\s+", " ", body_text or "").strip()
    if not body:
        return (subject or "No body text.")[:240]
    return re.split(r"(?<=[.!?])\s+", body)[0][:240]


def test_extractive_summary_identical_to_whole_body():
    from backend.email_inbox import _extractive_summary

    cases = [
        "", "   \n\t  ", "Hello world. More here.", "No terminator",
        "x" * 500, "word " * 200, "First! Second? Third.",
        "  leading.  trailing  ", "a." + " b" * 300,
        ("long sentence " * 40) + ". Next one.",
        "x" * 239 + ". After.", "x" * 240 + ". After.",
        "x" * 238 + ". After.", "\n\n\nHello.\n\nWorld",
        "One.\nTwo.", "e.g. this stays. Then this.",
    ]
    rng = random.Random(19)
    alphabet = "abc XYZ.!? \n\t"
    for _ in range(300):
        cases.append("".join(rng.choice(alphabet)
                             for _ in range(rng.randrange(0, 800))))
    for body in cases:
        msg = SimpleNamespace(body_text=body, subject="Subj")
        assert _extractive_summary(msg) == _reference_summary(body, "Subj"), \
            repr(body[:80])
    # Empty body falls back to the subject, as before.
    assert _extractive_summary(
        SimpleNamespace(body_text="", subject="S" * 300)) == "S" * 240


def test_bulk_triage_one_commit(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    from backend.email_models import EmailAccount, EmailMessageRow

    async def _seed():
        async with _session() as db:
            _seed_user(db)
            await db.commit()
            db.add(EmailAccount(
                id="acc1", user_id="u1", email_address="o@example.com",
                password_encrypted=b"x", imap_host="imap.example.com"))
            await db.commit()
            for i in range(30):
                db.add(EmailMessageRow(
                    id=f"m{i:02d}", user_id="u1", account_id="acc1",
                    uid=i, subject="Invoice due", sender="billing@x.com",
                    body_text="Please pay. " + "details " * 500))
            await db.commit()

    asyncio.run(_seed())
    from backend.api_routes.email_routes import triage_email_bulk

    class _Request:
        query_params = empty_request().query_params
        async def body(self):
            return b"{}"

    async def _run():
        async with _session() as db:
            commits = 0
            real_commit = db.commit

            async def counting_commit():
                nonlocal commits
                commits += 1
                await real_commit()

            db.commit = counting_commit
            result = await triage_email_bulk(
                _Request(), db=db, user=SimpleNamespace(id="u1"))
            return result, commits

    result, commits = asyncio.run(_run())
    assert result == {"triaged": 30}
    assert commits == 1, commits  # was 30 (one per message)


def test_gateway_idempotency_byte_bounded():
    from backend.api_routes import gateway_v1_routes as gw
    from fastapi.responses import JSONResponse

    gw._IDEMPOTENCY.clear()
    try:
        def _store(key, size):
            request = SimpleNamespace(
                headers={"idempotency-key": key})
            response = JSONResponse(content={"blob": "x" * size})
            return gw._idempotency_store(request, "u1", {"k": key},
                                         response)

        # 40 x ~1 MB responses: count bound alone would pin ~40 MB.
        for i in range(40):
            _store(f"key-{i}", 1_000_000)
        total = sum(len(v[3]) for v in gw._IDEMPOTENCY.values())
        assert total <= gw._IDEMPOTENCY_MAX_BYTES, total
        assert len(gw._IDEMPOTENCY) <= gw._IDEMPOTENCY_MAX_ENTRIES
        # The newest entry still replays.
        request = SimpleNamespace(headers={"idempotency-key": "key-39"})
        replay = gw._idempotency_lookup(request, "u1", {"k": "key-39"})
        assert replay is not None and replay.status_code == 200
        # A single response over the cap is not stored at all.
        _store("huge", gw._IDEMPOTENCY_MAX_BYTES + 1)
        assert ("u1", "huge") not in gw._IDEMPOTENCY
    finally:
        gw._IDEMPOTENCY.clear()
