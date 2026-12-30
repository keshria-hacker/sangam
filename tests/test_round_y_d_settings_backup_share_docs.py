"""Round Y lane D — settings/backup/import/share + given #123 docs.

Reproduced in real Chromium (desktop 1280 + phone 390, isolated
DB) on base bc7eba124:

1. Fresh account, Sharing > Export package: 422 "Choose at least
   one agent, prompt, notebook or note to export." — but the
   screen has no chooser; the button exports "all". A beginner
   is told to do something impossible.
2. Importing the same package twice silently duplicated every
   item (2 prompts, 2 notebooks), status just "Imported 2
   items". Idempotency only guarded a lost-response retry.
3. Fresh account: Download my data, then import that same file
   back: "That file has no settings to restore." Defaults are
   not stored, so Sangam's own file read as a refusal, and a
   file holding chats never named the chat importer.

Clean journeys (no fix): Back up now + restore-verified + focus
restored; restore-by-hand guide with quarantine words (one-click
restore still not built, not faked); publish note -> public link
opens logged-out -> revoke -> plain invalid-link page; settings
export/import same-values dialog honest; 390px no horizontal
overflow in Sharing/Backups/Make Sangam yours.

Docs: given entry #123 appended (no renumbering), credit A137,
recount figures stay dated to the 2026-12-23 freeze.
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


def _auth(client):
    creds = {"username": "ryd_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_export_all_empty_names_real_state(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    r = client.post("/api/distribution/packages/export",
                    json={"all": True}, headers=headers)
    assert r.status_code == 422, r.text
    detail = r.json()["detail"]
    assert "no agents, prompts or notebooks yet" in detail
    assert "nothing to export" in detail
    assert "Choose at least one" not in detail
    # An explicit empty selection still asks for a choice.
    r2 = client.post("/api/distribution/packages/export",
                     json={"all": False}, headers=headers)
    assert r2.status_code == 422, r2.text
    assert "Choose at least one" in r2.json()["detail"]


def test_package_reimport_asks_first():
    js = (_FE / "distribution.js").read_text(encoding="utf-8")
    # RZ-C: persistent per-account record, not a session Set.
    assert "sangam:package-imports:" in js
    assert "Import this package again?" in js
    assert "second copy of everything" in js
    assert "Not imported again. Nothing was changed." in js


def test_my_data_empty_settings_names_chats_and_importer():
    js = (_FE / "personalization_section.js").read_text(encoding="utf-8")
    assert "That file has no settings to restore, but it holds" in js
    assert "Import conversations" in js
    assert "no settings or chats were saved in it yet" in js


def test_given_entry_123_docs_and_credit():
    links = (_ROOT / "docs/planning/ALL_GIVEN_LINKS.md").read_text(
        encoding="utf-8")
    assert "# Sangam — all given links/projects (125)" in links
    assert "| 123 | 100x-engineer-skill |" in links
    assert "https://github.com/DeadInternetStudios/100x-engineer-skill" in links
    assert "Grand total given: 125" in links
    assert "post-recount" in links
    register = (_ROOT / "docs/planning/ADAPTED_CODE_REGISTER.md").read_text(
        encoding="utf-8")
    assert "| A137 |" in register
    # RAA merge renumber: F computer controller keeps A138,
    # G defensive engagement (given #124) is A139, each once.
    assert register.count("| A138 |") == 1
    assert register.count("| A139 |") == 1
    assert "credit A139" in links
    # RAB-F given #125 legitimate browser mechanisms is A140, once.
    assert register.count("| A140 |") == 1
    assert "credit A140" in links
    assert "pstack (Lauren Tan)" in register
    assert "verified_engineering_receipts" in register
    notices = (_ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    assert "rows A1–A140" in notices
    assert "full 125 given" in notices
    readme = (_ROOT / "README.md").read_text(encoding="utf-8")
    assert "The 125 given entries" in readme
    assert "entries #123, #124 and #125 (given 2026-12-27) are" in readme
    # No branding inside the product UI code.
    for path in _FE.glob("*.js"):
        assert "100x-engineer" not in path.read_text(encoding="utf-8"), path
