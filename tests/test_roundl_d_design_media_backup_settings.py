"""Round L lane D (design/media/backup/settings journeys).

Defects reproduced in real Chromium (desktop + 390px) at base
2a5054b67, then fixed:

1. The gallery "Search history" box said "No history matches that
   search" while every gallery card stayed visible below it, and
   searching a status ("done"/"failed") never matched even though
   the placeholder promises "Prompt, kind, or status…".
2. Settings > Backups promised a copy "can be restored" and named
   the restore quarantine, but never told the customer how a
   restore actually happens (there is no Restore button).
3. Settings search described "Export your data" as "settings and
   personalization only" — the downloaded file also carries the
   chats; only importing is settings-only.
4. The Design tab lost the typed brief, refinement and design
   guide on page reload, unlike chat drafts.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
from cryptography.fernet import Fernet  # noqa: E402

os.environ.setdefault("MASTER_KEY", Fernet.generate_key().decode())
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))

FE = ROOT / "mainfiles" / "frontend" / "js"
PASSWORD = "RoundlD-Test-Password-1!"


def _read(rel: str) -> str:
    return (FE / rel).read_text(encoding="utf-8")


def test_media_history_search_matches_status_and_code(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from backend.ratelimit_redis import reset_rate_limit_store_for_testing
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/test.db")
    reset_engine_for_testing()
    reset_rate_limit_store_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    client = TestClient(create_app())
    r = client.post("/api/auth/register",
                    json={"username": "roundld_user", "password": PASSWORD})
    assert r.status_code == 201, r.text
    data = r.json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}

    async def _seed():
        from backend.database import AsyncSessionLocal
        from backend.models import MediaJob, User
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            user = (await db.execute(select(User).where(
                User.username == "roundld_user"))).scalar_one()
            db.add_all([
                MediaJob(id="mj-roundld-done1", user_id=user.id,
                         kind="storyboard_video", status="succeeded",
                         input_json="{}", result_json="{}"),
                MediaJob(id="mj-roundld-fail1", user_id=user.id,
                         kind="tts", status="failed",
                         input_json="{}", result_json="{}"),
            ])
            await db.commit()

    asyncio.run(_seed())

    def ids(query):
        r = client.get(f"/api/media-history?q={query}", headers=headers)
        assert r.status_code == 200, r.text
        return {item["id"] for item in r.json()["items"]}

    # Plain status words and raw status both match, as promised.
    assert ids("done") == {"mj-roundld-done1"}
    assert ids("succeeded") == {"mj-roundld-done1"}
    assert ids("failed") == {"mj-roundld-fail1"}
    # The gallery code shown under a card is searchable.
    assert ids("mj-roundld-fail1") == {"mj-roundld-fail1"}
    assert ids("zzzznothing") == set()


def test_gallery_search_filters_cards():
    # Round T-C superseded the RL-D hide-loaded-cards filter:
    # it could only filter the newest 100 cards, so an older
    # match showed its name but no card. Search now runs
    # server-side over every job; clearing it reloads page one.
    media = _read("features/media/media.js")
    assert "applyGalleryFilter" not in media
    assert "list.dataset.searchQ = q" in media
    assert "params.set('q', q)" in media
    assert "data-mj-clear-search" in media


def test_backups_tell_how_restore_works():
    sections = _read("features/settings/sections.js")
    assert "Restoring is not a button here yet" in sections
    assert "Close Sangam fully" in sections
    assert "SangamData/history/sangam.db" in sections
    # Quarantine honesty stays beside it.
    assert "come back switched off until you review" in sections


def test_export_your_data_description_matches_file():
    page = _read("features/settings/settings_page.js")
    assert ("Download my data: your settings and your chats in one file. "
            "Importing restores settings and personalization only.") in page
    assert "Download my data: settings and personalization only." not in page


def test_design_draft_survives_reload():
    studio = _read("features/design/design-studio.js")
    assert "sangam:design-draft:" in studio
    assert "readDesignDraft(draftKey)" in studio
    # Brief, refinement and guide all persist on typing.
    assert studio.count("persistDraft()") >= 4
    # New design clears brief/refinement from the draft too.
    assert "completedBrief = briefEl.value = refineEl.value = '';\n    persistDraft();" in studio
