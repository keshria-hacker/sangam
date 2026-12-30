"""P8-PREF-1: personalization/defaults/settings/data cluster."""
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


def _client(tmp_path, monkeypatch):
    import backend.models  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p8pref.db")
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
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


# ------------------------------------------------------------- pure helpers
def test_variables_substitute_and_missing_stays_visible():
    from backend.personalization import substitute_variables
    blob = {"displayName": "Asha", "homeLocation": "Pune",
            "userVariables": '{"city": "Pune", "Bad Name": "x", "n": 3}'}
    out, missing = substitute_variables("Hi {{name}} in {{city}} {{nope}}", blob)
    assert out == "Hi Asha in Pune {{nope}}" and missing == ["nope"]


def test_custom_css_sanitizer_strips_load_send_run():
    from backend.personalization import sanitize_custom_css
    clean, removed = sanitize_custom_css(
        "body { color: red; } @import 'evil.css'; "
        ".x { background: url(https://evil.example/x); } "
        ".y { width: expression(alert(1)); } p { margin: 0; }")
    assert "color: red" in clean and "margin: 0" in clean
    assert "evil" not in clean and "expression" not in clean
    assert removed  # named, never silent


def test_defaults_inheritance_order():
    from backend.personalization import resolve_chat_defaults
    folder = {"model": "folder-m", "instructions": "be brief"}
    assert resolve_chat_defaults(requested_model="chat-m", folder=folder,
                                 user_default="user-m", instance_default="inst-m")["source"] == "chat"
    assert resolve_chat_defaults(requested_model=None, folder=folder,
                                 user_default="user-m", instance_default="inst-m")["model"] == "folder-m"
    assert resolve_chat_defaults(requested_model=None, folder=None,
                                 user_default="user-m", instance_default="inst-m")["source"] == "user"
    assert resolve_chat_defaults(requested_model=None, folder=None,
                                 user_default="", instance_default="inst-m")["source"] == "instance"
    assert resolve_chat_defaults(requested_model=None, folder=None,
                                 user_default="", instance_default="")["model"] == ""


def test_export_scrub_and_label_allowlist():
    from backend.personalization import parse_label_overrides, scrub_settings_for_export
    scrubbed = scrub_settings_for_export(
        {"theme": "dark", "apiKey": "sk-x", "gatewayToken": "t"})
    assert scrubbed == {"theme": "dark"}
    assert parse_label_overrides({"new_chat": "Start", "evil": "x"}) == {"new_chat": "Start"}


def test_websearch_provider_resolution_honest_fallback():
    from backend import websearch
    provider, note = websearch.resolve_provider("auto")
    assert provider == websearch.configured_search_provider() and note == ""
    provider, note = websearch.resolve_provider("searxng")
    if not websearch.provider_status()["providers"][3]["ready"]:
        assert provider != "searxng" and "not configured" in note
    status = websearch.provider_status()
    assert all("key" not in p for p in status["providers"])


# ------------------------------------------------------------------- routes
def test_personalization_roundtrip_owner_scoped(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    a = _auth(client, "pref-a")
    # Registration creates only the first account; seed the second.
    import secrets as _secrets

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User

    async def _seed():
        async with AsyncSessionLocal() as db:
            salt = _secrets.token_hex(16)
            db.add(User(username="pref-b", password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()
    asyncio.run(_seed())
    from fastapi.testclient import TestClient as _TC
    client_b = _TC(client.app)
    client_b.__enter__()
    login = client_b.post("/api/auth/login",
                        json={"username": "pref-b", "password": "StrongPass123!"})
    assert login.status_code == 200, login.text
    data = login.json()
    b = {"Authorization": f"Bearer {data['access_token']}",
         "X-CSRF-Token": data["csrf_token"]}
    resp = client.put("/api/user/personalization", headers=a, json={
        "variables": {"city": "Pune"}, "label_overrides": {"new_chat": "Start fresh"},
        "folder_defaults": {"Work": {"model": "", "instructions": "Be brief."}},
        "custom_css": "body{color:red} .x{background:url(https://evil.example)}",
        "custom_css_enabled": True, "home_location": "Pune",
        "web_search_provider": "duckduckgo"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["variables"] == {"city": "Pune"}
    assert "evil" not in body["custom_css"] and body["css_removed"]
    got_b = client_b.get("/api/user/personalization", headers=b).json()
    assert got_b["variables"] == {} and got_b["home_location"] == ""
    preview = client.post("/api/user/personalization/preview", headers=a,
                          json={"text": "In {{city}}, {{missing}}"}).json()
    assert preview == {"rendered": "In Pune, {{missing}}", "missing": ["missing"]}
    bad = client.put("/api/user/personalization", headers=a,
                     json={"web_search_provider": "nope"})
    assert bad.status_code == 422


def test_my_data_export_import_no_secrets(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    a = _auth(client, "data-a")
    client.put("/api/user/personalization", headers=a,
               json={"variables": {"city": "Pune"}, "home_location": "Pune"})
    chat = client.post("/api/chats", headers=a,
                       json={"title": "Hello", "model": "mock::smoke-test"})
    assert chat.status_code in (200, 201), chat.text
    export = client.get("/api/user/data-export", headers=a)
    assert export.status_code == 200
    assert "attachment" in export.headers.get("content-disposition", "")
    payload = export.json()
    assert payload["format"] == "sangam-my-data"
    assert payload["settings"]["homeLocation"] == "Pune"
    assert not any("key" in k.lower() or "token" in k.lower()
                   for k in payload["settings"])
    assert any(c["title"] == "Hello" for c in payload["chats"])
    imp = client.post("/api/user/data-import", headers=a, json={"settings": {
        "homeLocation": "Goa", "apiKey": "sk-leak", "customCss": ".x{background:url(evil)}"}})
    assert imp.status_code == 200, imp.text
    assert "homeLocation" in imp.json()["applied"]
    # P51B124-A: skipped names never echo; count stays honest.
    assert imp.json()["skipped"] == ["unknown setting", "custom CSS"]
    assert "apiKey" not in imp.text
    assert client.get("/api/user/personalization", headers=a).json()["home_location"] == "Goa"


def test_folder_default_applies_at_chat_create(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    a = _auth(client, "folder-a")
    client.put("/api/user/personalization", headers=a, json={
        "folder_defaults": {"Work": {"model": "mock::smoke-test",
                                     "instructions": "Be brief."}}})
    chat = client.post("/api/chats", headers=a,
                       json={"title": "W", "group_name": "Work"})
    assert chat.status_code in (200, 201), chat.text
    assert chat.json()["model"] == "mock::smoke-test"


def test_websearch_providers_status_no_key_leak(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    a = _auth(client, "search-a")
    body = client.get("/api/websearch/providers", headers=a).json()
    assert body["choice"] == "auto" and body["effective"]
    assert all(set(p) == {"id", "label", "ready"} for p in body["providers"])


def test_frontend_personalization_surface():
    js = (_ROOT / "mainfiles/frontend/js/features/settings/personalization_section.js").read_text(encoding="utf-8")
    for needle in ("Make Sangam yours", "Show details", "Download my data",
                   "Use this device"):
        assert needle in js
    # P51B84-SETTINGS: browser voice moved to the Voice section (one
    # voice place); the honest not-live wording moved with it.
    voice = (_ROOT / "mainfiles/frontend/js/features/voice/voice.js").read_text(encoding="utf-8")
    assert "not a live voice conversation" in voice
    # P9-I18N packs; P51-PERF-MOBILE lazy split: English eager in
    # i18n_catalogue.js, Urdu (and every other pack) its own module.
    i18n = (_ROOT / "mainfiles/frontend/js/shared/i18n.js").read_text(encoding="utf-8")
    catalogue = (_ROOT / "mainfiles/frontend/js/shared/i18n_catalogue.js").read_text(encoding="utf-8")
    urdu = (_ROOT / "mainfiles/frontend/js/shared/i18n_packs/ur.js").read_text(encoding="utf-8")
    assert '"ur"' in (_ROOT / "mainfiles/frontend/js/shared/i18n_pack_meta.js").read_text(encoding="utf-8") and "greeting" in urdu and catalogue
    assert "'rtl'" in i18n and "setLabelOverrides" in i18n
    page = (_ROOT / "mainfiles/frontend/js/features/settings/settings_page.js").read_text(encoding="utf-8")
    assert "personalization" in page
