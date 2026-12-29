"""Round U lane D — settings/backup/import/share + cold-start honesty.

Reproduced in real Chromium (desktop 1280 + phone 390, isolated DB)
on base ed96dfc5b:

1. Sharing result messages vanished: Revoke everything / Build
   dataset said "Revoked 0 pages and 0 widgets." into the old wrap,
   then refresh() removed it — empty status, focus on page body.
   Page/widget revoke, widget toggle and dataset approve/delete
   were silent the same way.
2. Package import of a wrong file (plain text, ``null``) showed
   only the sanitised generic "Something went wrong in Sangam.
   Try again." — the parse error / null deref never reached the
   backend's plain package refusals. My-data/theme files were not
   named either.
3. Settings import of ``{}`` read as the calm info toast "No
   settings to change. 0 preferences will change."; a my-data file
   without its ``chats`` key read as "no Sangam settings" instead
   of naming the my-data importer.
4. Backups list fetched 10 and hid the rest silently (13 seeded,
   10 shown, no count, no way to older copies); a long Windows
   path span ran to 435px on a 390px phone (clipped); Back up now
   / Verify restore re-renders dropped focus to the page body.
5. ``GET /backups/{id}`` 404 was the bare "Backup not found".

Fixes: refresh(notice, focusSelector) rides into the fresh
Sharing render with plain notices; package import validates
size/shape and names my-data/theme files before any request;
settings import treats empty as no-settings and nested-settings
as my-data; ``GET /backups`` gains offset + exact owner total,
the screen says "Showing X of Y", offers Show older backups
(newest-100 listing cap said plainly), wraps paths anywhere and
restores focus after run/verify/load-more; backup 404 is plain
with a next step. Restore quarantine words and the honest
"Restoring is not a button here yet" guide are unchanged —
one-click restore is still not built and not faked.

Cold start, measured honestly on this shared VM (parallel lanes,
wall times swing): ``import backend.main`` 772 modules, median
2.90 s over 5 runs (range 1.93-3.14 s; bare interpreter 0.023 s).
No deferral claimed this lane: backup/share/settings route
modules are already lazy at import (pinned below); their model
modules must stay eager for table registration.
"""
from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles" / "frontend" / "js" / "features" / "settings"
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _read(name: str) -> str:
    return (_FE / name).read_text(encoding="utf-8")


def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/test.db")
    monkeypatch.setenv("CHROMA_DB_PATH", str(tmp_path / "chromadb"))
    (tmp_path / "chromadb").mkdir(exist_ok=True)
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app(), raise_server_exceptions=False)


def _auth(client, username="rud_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_backups_total_offset_owner_scoped_and_plain_404(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)

    async def _seed():
        from backend.backup_models import BackupRun
        from backend.database import AsyncSessionLocal
        from backend.models import User
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            uid = (await db.execute(select(User.id).where(
                User.username == "rud_user"))).scalar_one()
            for i in range(13):
                db.add(BackupRun(
                    id=f"rud-bkp-{i}", user_id=uid, status="succeeded",
                    destination="/tmp", path=f"/tmp/bkp-{i}",
                    verified=True, size_bytes=1024,
                    created_at=datetime(2026, 12, 20, tzinfo=UTC)
                    + timedelta(hours=i)))
            # Another owner's rows never count or page in.
            db.add(BackupRun(
                id="rud-bkp-other", user_id="someone-else",
                status="succeeded", destination="/tmp", path="/tmp/x",
                verified=True, size_bytes=1,
                created_at=datetime(2026, 12, 21, tzinfo=UTC)))
            await db.commit()

    asyncio.run(_seed())
    page1 = client.get("/api/backups?limit=10", headers=headers)
    assert page1.status_code == 200, page1.text
    body = page1.json()
    assert body["total"] == 13
    assert len(body["backups"]) == 10
    assert body["backups"][0]["id"] == "rud-bkp-12"  # newest first

    page2 = client.get("/api/backups?limit=10&offset=10", headers=headers)
    assert [b["id"] for b in page2.json()["backups"]] == [
        "rud-bkp-2", "rud-bkp-1", "rud-bkp-0"]
    assert page2.json()["total"] == 13

    # Negative offset/limit clamp instead of erroring or leaking.
    clamped = client.get("/api/backups?limit=-5&offset=-3", headers=headers)
    assert clamped.status_code == 200
    assert len(clamped.json()["backups"]) == 1

    missing = client.get("/api/backups/nope", headers=headers)
    assert missing.status_code == 404
    assert "could not be found" in missing.json()["detail"]
    assert "Run a new backup" in missing.json()["detail"]
    other = client.get("/api/backups/rud-bkp-other", headers=headers)
    assert other.status_code == 404  # owner-scoped, same plain words


def test_sharing_refresh_keeps_notice_and_focus():
    src = _read("distribution.js")
    assert "renderDistributionSection(container, notice = '', focusSelector = '')" in src
    assert "if (notice) say(notice);" in src
    assert "body.querySelector(focusSelector)?.focus();" in src
    # Every refresh call site carries a plain notice + focus target;
    # no bare refresh() may throw the result away again.
    assert "refresh();" not in src
    for words in ("Published link revoked", "Widget turned on",
                  "Widget revoked", "Dataset approved",
                  "Dataset deleted", "'[data-revoke-all]'",
                  "'[data-eval-build]'"):
        assert words in src, words


def test_package_import_names_wrong_files_plainly():
    src = _read("distribution.js")
    assert "could not be read as a Sangam package" in src
    assert "That is your my-data file, not a package" in src
    assert "That is a theme file, not a package" in src
    assert "Choose a package file up to 8 MB" in src
    assert "Nothing was imported." in src
    # The null deref path is gone: shape is checked before checksum.
    assert src.index("Array.isArray(pkg)") < src.index("intentKey('pkg-import', pkg.checksum")


def test_settings_import_empty_and_nested_are_plain_refusals():
    src = _read("settings_portability.js")
    assert "!Object.keys(values).length" in src
    assert "That file has no Sangam settings in it" in src
    # Nested settings object = my-data even without a chats key.
    assert "!Array.isArray(values.settings)" in src
    assert "That is your my-data file, not a settings file" in src


def test_backups_screen_pages_wraps_and_restores_focus():
    src = _read("sections.js")
    assert "Showing ${data.backups.length} of" in src
    assert "data-backups-more" in src
    assert "Show older backups" in src
    assert "Only the newest 100 backups are listed here" in src
    assert "overflow-wrap:anywhere" in src
    assert "container.querySelector('[data-backup-run]')?.focus();" in src
    assert "data-backup-verify=\"${verifyId}\"" in src
    # Restore honesty + quarantine stay exactly as promised:
    # no one-click restore faked, authority returns switched off,
    # public links revoked, widgets off.
    assert "Restoring is not a button here yet" in src
    assert "come back switched off" in src
    assert "Public links you published are revoked" in src
    assert "public embed widgets come back switched off" in src


def test_cold_import_keeps_backup_share_routes_lazy():
    code = (
        "import sys, backend.main\n"
        "lazy = [m for m in ('backend.api_routes.ops_routes',\n"
        "        'backend.api_routes.distribution_routes',\n"
        "        'backend.backup_jobs', 'backend.distribution',\n"
        "        'httpx', 'backend.llm') if m in sys.modules]\n"
        "print(lazy)\n"
        "print(len(sys.modules))\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code], cwd=_ROOT / "mainfiles",
        capture_output=True, text=True, timeout=300, check=False)
    assert proc.returncode == 0, proc.stderr[-2000:]
    lines = proc.stdout.splitlines()
    assert lines[0] == "[]", proc.stdout
    assert int(lines[1]) <= 800, proc.stdout  # 772 measured RU-D
