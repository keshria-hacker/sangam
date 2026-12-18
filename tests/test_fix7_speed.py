"""FIX7-SPEED (fix-and-perfect round 7, batch SPEED).

Measured before (seeded probe, shared contended VM — SQL counts
exact, wall noisy): watched-folders list with 20 folders ran 22
SQL statements (a COUNT per folder); life notify-due with 100 due
reminders ran 102 (a dedup SELECT per reminder); knowledge search's
note lane read every note three times synchronously on the event
loop (200 notes, ~103 ms median for a miss); notification
reconcile scanned full WorkflowRun rows (node_results_json
included) with two queries per run. After: one GROUP BY / one IN
query / one read per note off the event loop / batched narrow
reconcile. Tab picker hover/focus now warms the lazy feature
module (saveData-guarded) so the click does not pay fetch+parse.
No budget raised, no behaviour change beyond an undecodable note
degrading instead of raising. Full table:
docs/planning/fix7/FIX7-SPEED.md.
"""
from __future__ import annotations

import asyncio
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
_FRONTEND = _ROOT / "mainfiles" / "frontend"
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path / 'fix7.db'}")
    reset_engine_for_testing()

    async def _create_all():
        from backend.database import _register_models

        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="fix7_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    assert r.status_code in (200, 201), r.text
    data = r.json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _statement_counter():
    from backend.database import get_engine
    from sqlalchemy import event

    counter = {"n": 0}

    @event.listens_for(get_engine().sync_engine, "before_cursor_execute")
    def _count(*_args):  # noqa: PLR0917 — SQLAlchemy event signature
        counter["n"] += 1

    return counter


def test_watched_folders_list_one_count_query(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)

    async def seed():
        from backend.database import AsyncSessionLocal
        from backend.kb_sync_models import WatchedFile, WatchedFolder
        from backend.models import User
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            user = (await db.execute(select(User))).scalars().first()
            for i in range(6):
                db.add(WatchedFolder(id=f"wf-{i}", user_id=user.id,
                                     name=f"F{i}", path=f"/tmp/f{i}"))
            await db.flush()
            for i in range(6):
                for j in range(i):  # folder i mirrors i files (0..5)
                    db.add(WatchedFile(source_id=f"wf-{i}",
                                       rel_path=f"a{j}.md",
                                       file_id=f"f{i}-{j}",
                                       sha256="x" * 64))
            await db.commit()

    asyncio.run(seed())
    counter = _statement_counter()
    counter["n"] = 0
    r = client.get("/api/knowledge/watched-folders", headers=headers)
    assert r.status_code == 200, r.text
    sources = r.json()["sources"]
    assert [s["files_count"] for s in sources] == [0, 1, 2, 3, 4, 5]
    # Auth + list + one GROUP BY — not one COUNT per folder (was 8+).
    assert counter["n"] <= 4, counter["n"]


def test_life_notify_due_one_dedup_query(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)

    async def seed():
        from backend.database import AsyncSessionLocal
        from backend.life_models import LifeEntry
        from backend.models import Notification, User
        from sqlalchemy import select

        past = datetime.now(UTC).replace(tzinfo=None) - timedelta(hours=1)
        async with AsyncSessionLocal() as db:
            user = (await db.execute(select(User))).scalars().first()
            entries = []
            for i in range(5):
                entry = LifeEntry(user_id=user.id, kind="reminder",
                                  title=f"R{i}", note="n", due_at=past,
                                  done=False)
                db.add(entry)
                entries.append(entry)
            await db.flush()
            # One reminder already notified today: must not duplicate.
            first = entries[0]
            db.add(Notification(
                user_id=user.id, kind="life_reminder", title="old",
                dedup_key=(f"life-reminder:{first.id}:"
                           f"{past.date().isoformat()}"),
                source_type="life", source_id=first.id, read=False))
            await db.commit()

    asyncio.run(seed())
    counter = _statement_counter()
    counter["n"] = 0
    r = client.post("/api/life/reminders/notify-due", json={},
                    headers=headers)
    assert r.status_code == 200, r.text
    assert r.json() == {"ok": True, "due": 5, "notified": 4}
    # Auth + due list + one IN dedup lookup + insert/commit.
    assert counter["n"] <= 6, counter["n"]
    again = client.post("/api/life/reminders/notify-due", json={},
                        headers=headers)
    assert again.json() == {"ok": True, "due": 5, "notified": 0}


def test_note_search_single_read_semantics(tmp_path, monkeypatch):
    monkeypatch.setenv("SANGAM_MEMORY_NOTES_DIR", str(tmp_path))
    (tmp_path / "2026-01-02-alpha.md").write_text(
        "---\ntype: fact\ntitle: Alpha note\ntags: [red, blue]\n---\n"
        "the needle lives here\n", encoding="utf-8")
    (tmp_path / "2026-01-03-beta.md").write_text(
        "plain body with needle too\n", encoding="utf-8")
    (tmp_path / "2026-01-04-gamma.md").write_bytes(
        b"---\ntitle: Gamma\n---\nneedle \xff\xfe bytes\n")

    from backend.memory.markdown_notes import search_memory_notes

    score = lambda _label: 7  # noqa: E731
    hits = search_memory_notes("needle", 20, score=score)
    # Newest filename first; undecodable note degrades, not raises;
    # title falls back to the filename stem without frontmatter.
    assert [h["label"] for h in hits] == [
        "Gamma", "2026-01-03-beta", "Alpha note"]
    assert hits[2]["frontmatter"]["tags"] == ["red", "blue"]
    assert hits[2]["frontmatter"]["type"] == "fact"
    assert all(h["score"] == 7 for h in hits)
    # Tag/type filters and limit keep their old meaning.
    assert [h["label"] for h in search_memory_notes(
        "needle", 20, tag="red", score=score)] == ["Alpha note"]
    assert search_memory_notes("needle", 20, tag="green",
                               score=score) == []
    assert len(search_memory_notes("needle", 2, score=score)) == 2
    assert search_memory_notes("absent", 20, score=score) == []


def test_note_search_runs_off_event_loop():
    routes = (_ROOT / "mainfiles/backend/api_routes"
              / "knowledge_routes.py").read_text(encoding="utf-8")
    lane = routes.index('if "note" in selected:')
    assert "asyncio.to_thread" in routes[lane:lane + 500]
    assert "search_memory_notes" in routes[lane:lane + 500]


def test_reconcile_batched_counts_and_noop_rerun(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)

    async def seed():
        from backend.database import AsyncSessionLocal
        from backend.models import Automation, Notification, User, Workflow, WorkflowRun
        from sqlalchemy import select

        now = datetime.now(UTC).replace(tzinfo=None)
        async with AsyncSessionLocal() as db:
            user = (await db.execute(select(User))).scalars().first()
            db.add(Workflow(id="wf1", user_id=user.id, name="Morning"))
            await db.flush()
            # One run already notified, one missing its notification.
            db.add(WorkflowRun(id="run1", workflow_id="wf1",
                               user_id=user.id, status="succeeded"))
            db.add(WorkflowRun(id="run2", workflow_id="wf1",
                               user_id=user.id, status="failed",
                               error="boom"))
            db.add(Notification(
                user_id=user.id, kind="workflow_completed", title="t",
                dedup_key="workflow:wf1:run1", source_type="workflow",
                source_id="wf1", run_id="run1", read=False))
            # Automation with last_run and no note/run: backfilled.
            # Automation never run: skipped.
            db.add(Automation(id="auto1", user_id=user.id, name="A1",
                              trigger="daily", action="chat",
                              last_run=now))
            db.add(Automation(id="auto2", user_id=user.id, name="A2",
                              trigger="daily", action="chat"))
            await db.commit()

    asyncio.run(seed())
    counter = _statement_counter()
    counter["n"] = 0
    r = client.post("/api/notifications/reconcile", json={},
                    headers=headers)
    assert r.status_code == 200, r.text
    assert r.json() == {"ok": True, "backfilled": 2, "skipped": 2}
    # Batched lookups: nowhere near two queries per history row.
    assert counter["n"] <= 20, counter["n"]
    again = client.post("/api/notifications/reconcile", json={},
                        headers=headers)
    assert again.json() == {"ok": True, "backfilled": 0, "skipped": 4}


def test_tab_picker_prefetch_pins():
    features = (_FRONTEND / "js/features/tabs/features.js").read_text(
        encoding="utf-8")
    assert "export function prefetchFeature(featureId)" in features
    assert "navigator.connection?.saveData" in features
    assert "rendererCache.has(featureId)" in features
    tabs = (_FRONTEND / "js/features/tabs/tabs.js").read_text(
        encoding="utf-8")
    assert "prefetchFeature" in tabs
    assert "picker.addEventListener('pointerover', warmFromEvent)" in tabs
    assert "picker.addEventListener('focusin', warmFromEvent)" in tabs
