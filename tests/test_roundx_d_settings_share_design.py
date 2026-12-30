"""Round X lane D — settings/design/backup/import/share deep journeys.

Brief/invariants: a share action never silently changes its own
limits or expiry; a design choice never silently fails or shows as
chosen over nothing; a destructive reset names what it destroys;
invalid fields are marked for assistive tech, not just coloured.

Reproduced in real Chromium (desktop 1280 + phone 390, isolated DB)
on base 5728df047:

1. Publish with "Never expires", then Republish: no confirmation
   (the old link died at once, unlike Revoke) and the new link
   silently expired in 7 days — the handler hardcoded 168 hours.
2. Embed widget: daily message limit 0 silently became 100 and a
   cleared daily spend cap silently became $0; a malformed allowed
   website was refused only by the server with the field unmarked.
3. Background artwork: blur 99 silently snapped back to 0; an
   unusable own-image address was saved and "Your own image"
   showed as chosen over a blank background, with no message.
4. Backup "Keep newest" 0 said the right words but never set
   aria-invalid on the field it focused.
5. Reset all settings warned only "all settings" — saved themes,
   own styling and rebound shortcuts were wiped unnamed.

Fixes keep restore quarantine and the honest not-a-button restore
guide untouched; one-click restore is still not built/not faked.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles" / "frontend" / "js" / "features" / "settings"
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _read(name: str) -> str:
    return (_FE / name).read_text(encoding="utf-8")


def test_republish_confirms_and_keeps_expiry():
    src = _read("distribution.js")
    assert "expires_in_hours: 168" not in src
    assert "expires_in_hours: keepHours" in src
    assert "Anyone with the old link will immediately lose access" in src
    assert "The new link also never expires." in src
    assert "data-pub-expires" in src  # survives the in-place list refresh


def test_widget_limits_are_never_silently_replaced():
    src = _read("distribution.js")
    assert "|| 100" not in src.split("data-emb-create")[1].split("data-pkg-export")[0]
    assert "Daily message limit must be a whole number from 1 to 100,000" in src
    assert "Daily spend cap must be from 0 to 10,000 dollars" in src
    assert "Websites allowed must be up to 10 addresses" in src
    assert "markInvalid(limitInput)" in src
    assert "markInvalid(capInput)" in src
    assert "markInvalid(originsInput)" in src


def test_artwork_refuses_plainly_instead_of_silent_blank():
    src = _read("artwork_section.js")
    assert "data-artwork-status" in src
    assert "That image address cannot be used" in src
    assert "Add your image address below first" in src
    assert "Background blur must be a number from 0 to 24" in src
    assert "aria-invalid" in src


def test_backup_retention_marks_the_field():
    src = _read("sections.js")
    block = src.split("Keep newest")[1].split("data-backup-run")[0] \
        if "Keep newest" in src else ""
    assert "aria-invalid" in src
    assert "retentionInput.setAttribute('aria-invalid', 'true')" in src
    assert block  # the plain-words refusal still exists


def test_reset_all_names_what_it_destroys():
    src = _read("settings_page.js")
    assert "including saved themes, your own styling and rebound shortcuts" in src
    assert "Export settings first" in src


def test_republish_never_expires_round_trip(tmp_path, monkeypatch):
    """Backend contract the UI now relies on: 0 hours stays never."""
    import backend.models  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/rxd.db")
    monkeypatch.setenv("CHROMA_DB_PATH", str(tmp_path / "chromadb"))
    (tmp_path / "chromadb").mkdir(exist_ok=True)
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    client = TestClient(create_app())
    creds = {"username": "rxduser", "password": "StrongPass123!"}
    data = client.post("/api/auth/register", json=creds).json()
    client.cookies.clear()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}
    art = client.post("/api/artifacts", headers=headers, json={
        "title": "RXD page", "type": "markdown", "content": "# Hi"})
    assert art.status_code in (200, 201), art.text
    pub = client.post("/api/distribution/pages", headers=headers, json={
        "kind": "artifact", "source_id": art.json()["id"],
        "expires_in_hours": 0})
    assert pub.status_code == 201, pub.text
    page = pub.json()["page"]
    assert page["expires_at"] is None
    again = client.post(
        f"/api/distribution/pages/{page['id']}/republish",
        headers=headers, json={"expires_in_hours": 0})
    assert again.status_code == 200, again.text
    assert again.json()["page"]["expires_at"] is None
