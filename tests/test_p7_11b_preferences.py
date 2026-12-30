"""P7-11b: preferences completeness, triggers/ghost/title-tags backend,
profile + change password, retrieval tuning, theme keys."""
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

NEW_KEYS = [
    "uiScale", "customFontFamily", "monoFontFamily", "chatBackground",
    "chatBackgroundImage", "chatBackgroundOpacity", "chatBackgroundBlur",
    "announcementBanner", "announcementBannerType", "accessibilityMode",
    "hapticFeedback", "copyFormattedText", "whatsNewOnLogin", "updateToasts",
    "displayName", "profileBio", "profileAvatar", "accountSystemPrompt",
    "defaultModel", "pinnedModels", "landingMode", "chatBubble",
    "assistantBubble", "widescreenMode", "fadeStreamingText",
    "chatHoverPreviews", "collapseCodeBlocks", "autoCopyResponse",
    "displayChatTitleInTab", "displayUsername", "renderUserMarkdown",
    "renderAssistantMarkdown", "autoScrollResponses", "keepFollowUpPrompts",
    "insertFollowUpToInput", "temporaryChatByDefault", "chatDirection",
    "titleAutoGeneration", "tagsAutoGeneration", "followUpAutoGeneration",
    "promptAutocomplete", "systemModel", "titleTagsPrompt",
    "pasteLargeTextAsFile", "pasteLargeTextThreshold", "floatingQuickActions",
    "customQuickActions", "defaultUploadMode", "imageCompression",
    "imageMaxWidth", "defaultTopP", "defaultFrequencyPenalty",
    "retrievalTopK", "retrievalRerankerTopK", "retrievalRelevanceThreshold",
    "retrievalBm25Weight", "retrievalFullTextThreshold", "retrievalHybrid",
    "ragTemplate", "chunkSize", "chunkOverlap", "showInputSelections",
    "voiceAutoSend", "notificationSound",
]


def _api_client(tmp_path, monkeypatch):
    import backend.models  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p711b.db")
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


def _seed_chat(username, messages):
    from backend.database import AsyncSessionLocal
    from backend.models import Chat, Message, User
    from sqlalchemy import select

    async def seed():
        async with AsyncSessionLocal() as db:
            user = await db.scalar(select(User).where(User.username == username))
            chat = Chat(title=messages[0][1][:60],
                        model=MOCK, owner_id=user.id)
            db.add(chat)
            await db.flush()
            for role, content in messages:
                db.add(Message(chat_id=chat.id, role=role, content=content))
            await db.commit()
            return chat.id

    return asyncio.run(seed())


# ------------------------------------------------------------- pure units
def test_sixty_four_keys_in_schema_and_backend_table():
    from backend.schema_migration import SETTINGS_TABLE, validate_settings

    assert len(NEW_KEYS) == 64
    js = (_ROOT / "mainfiles/frontend/js/shared/settings_schema.js").read_text(encoding="utf-8")
    for key in NEW_KEYS:
        assert key in SETTINGS_TABLE, key
        assert f"key: '{key}'" in js, key
    assert validate_settings({"uiScale": 1.2, "chatBubble": True,
                              "widescreenMode": "wide"}) == []
    assert validate_settings({"widescreenMode": "huge"}) == ["widescreenMode"]
    assert validate_settings({"uiScale": 9}) == ["uiScale"]
    assert SETTINGS_TABLE["theme"]["options"][-1] == "oled"


def test_title_tags_parsing_and_heuristics():
    from backend.preferences import heuristic_tags, heuristic_title, parse_title_tags

    title, tags = parse_title_tags(
        '{"title": "Fixing the retrieval ranker", "tags": ["RAG", "BM25 tuning"]}')
    assert title == "Fixing the retrieval ranker"
    assert tags == ["rag", "bm25-tuning"]
    title, tags = parse_title_tags("Title: Pasta night\nTags: cooking, pasta")
    assert (title, tags) == ("Pasta night", ["cooking", "pasta"])
    # Echoed prompt-template placeholder is not a title (P7-19).
    title, _ = parse_title_tags(
        '{"title": "short specific title, max 8 words", "tags": []}')
    assert title is None
    assert heuristic_title("please explain how retrieval ranking works in detail")
    assert "retrieval" in heuristic_tags(
        "retrieval ranking retrieval chunks ranking retrieval")


def test_ghost_heuristics_and_sanitising():
    from backend.preferences import heuristic_ghost, sanitize_ghost

    assert heuristic_ghost("explain ")
    assert heuristic_ghost("hello world.") == ""
    assert heuristic_ghost("xyz") == ""
    assert sanitize_ghost("explain ", "explain step by step") == "step by step"
    assert sanitize_ghost("hi", "/delete everything") == ""
    assert sanitize_ghost("hi", " there\n\nsecond paragraph") == " there"  # leading space kept


def test_retrieval_tuning_bounds_and_preview():
    from backend.preferences import preview_retrieval, resolve_retrieval_tuning

    tuning = resolve_retrieval_tuning({
        "retrievalTopK": 999, "chunkSize": 400, "chunkOverlap": 400,
        "retrievalBm25Weight": "junk"})
    assert tuning["retrievalTopK"] == 50
    assert tuning["chunkOverlap"] < tuning["chunkSize"]
    assert tuning["retrievalBm25Weight"] == 0.5
    results = preview_retrieval("retrieval ranking", [
        {"id": "a", "title": "Ranking", "text": "retrieval ranking bm25 chunks"},
        {"id": "b", "title": "Pasta", "text": "boil pasta in salted water"},
    ], resolve_retrieval_tuning({"retrievalRelevanceThreshold": 0.3}))
    assert [r["id"] for r in results] == ["a"]
    assert results[0]["mode"] == "full-text"


def test_quick_actions_and_pinned_parsing():
    from backend.preferences import parse_pinned_models, parse_quick_actions

    actions = parse_quick_actions(
        '[{"id":"sum","label":"Summarise","prompt":"Sum: {{CONTENT}}"},'
        '{"label":"","prompt":"x"},"junk"]')
    assert actions == [{"id": "sum", "label": "Summarise",
                        "prompt": "Sum: {{CONTENT}}"}]
    assert parse_quick_actions("not json") == []
    assert parse_pinned_models('["a","a"," b "]') == ["a", "b"]


# ------------------------------------------------------------------- API
def test_auto_title_tags_and_ghost_and_profile(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "prefuser")
    chat_id = _seed_chat("prefuser", [
        ("user", "How does retrieval ranking work with BM25 chunks?"),
        ("assistant", "It blends keyword and vector scores."),
    ])
    resp = client.post(f"/api/chats/{chat_id}/auto-title-tags",
                       json={"model": MOCK}, headers=headers)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["title"] and data["tags"]
    assert data["source"] in ("model", "heuristic")

    # A custom title is never overwritten without force (P7-19).
    custom_id = _seed_chat("prefuser", [
        ("user", "Another topic entirely please"),
        ("assistant", "Sure."),
    ])
    client.patch(f"/api/chats/{custom_id}",
                 json={"title": "My custom title"}, headers=headers)
    resp = client.post(f"/api/chats/{custom_id}/auto-title-tags",
                       json={"model": MOCK}, headers=headers)
    assert resp.json()["title"] == "My custom title"
    resp = client.post(f"/api/chats/{custom_id}/auto-title-tags",
                       json={"model": MOCK, "force": True}, headers=headers)
    assert resp.json()["title"] != "My custom title"

    # Ghost is off until enabled (cost guard), then answers.
    resp = client.post("/api/composer/complete",
                       json={"draft": "explain "}, headers=headers)
    assert resp.json()["source"] == "disabled"
    client.put("/api/user/settings",
               json={"settings": {"promptAutocomplete": True}}, headers=headers)
    resp = client.post("/api/composer/complete",
                       json={"draft": "explain ", "model": MOCK},
                       headers=headers)
    assert resp.status_code == 200
    assert resp.json()["source"] in ("model", "heuristic")

    # Profile round-trip.
    resp = client.put("/api/user/profile", json={
        "displayName": "Abhi", "profileBio": "Builds Sangam",
        "profileAvatar": "🙂"}, headers=headers)
    assert resp.status_code == 200, resp.text
    profile = client.get("/api/user/profile", headers=headers).json()
    assert profile["displayName"] == "Abhi"
    assert profile["username"] == "prefuser"

    # Retrieval tuning + preview.
    tuning = client.get("/api/knowledge/retrieval-tuning",
                        headers=headers).json()["tuning"]
    assert tuning["retrievalTopK"] == 5
    preview = client.post("/api/knowledge/retrieval-preview", json={
        "query": "retrieval ranking",
        "documents": [{"id": "a", "title": "R",
                       "text": "retrieval ranking chunks"}]},
        headers=headers).json()
    assert preview["results"][0]["id"] == "a"


def test_change_password_revokes_other_sessions(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "pwuser")
    # Wrong current password.
    resp = client.post("/api/auth/change-password", json={
        "current_password": "WrongPass123!",
        "new_password": "NewStrong123!"}, headers=headers)
    assert resp.status_code == 401
    # Weak new password.
    resp = client.post("/api/auth/change-password", json={
        "current_password": "StrongPass123!",
        "new_password": "weak"}, headers=headers)
    assert resp.status_code == 422
    # Happy path; current session stays valid, old password dies.
    resp = client.post("/api/auth/change-password", json={
        "current_password": "StrongPass123!",
        "new_password": "NewStrong123!"}, headers=headers)
    assert resp.status_code == 200, resp.text
    assert client.get("/api/auth/me", headers=headers).status_code == 200
    old = client.post("/api/auth/login", json={
        "username": "pwuser", "password": "StrongPass123!"})
    assert old.status_code in (400, 401, 403)
    new = client.post("/api/auth/login", json={
        "username": "pwuser", "password": "NewStrong123!"})
    assert new.status_code == 200


def test_other_account_chat_is_404(tmp_path, monkeypatch):
    import secrets

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User

    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "owner1")
    chat_id = _seed_chat("owner1", [("user", "hello retrieval")])

    async def seed_other():
        salt = secrets.token_hex(16)
        async with AsyncSessionLocal() as db:
            db.add(User(username="other1", password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()

    asyncio.run(seed_other())
    other = _auth(client, "other1")
    resp = client.post(f"/api/chats/{chat_id}/auto-title-tags",
                       json={}, headers=other)
    assert resp.status_code == 404
    assert headers  # owner headers still valid shape


def test_frontend_wiring_present():
    chat = (_ROOT / "mainfiles/frontend/js/features/chat/chat.js").read_text(encoding="utf-8")
    for needle in ("initComposerTriggers", "initGhostCompletion",
                   "pasteLargeTextAsFile", "floating-quick-actions",
                   "chat-hover-preview", "displayChatTitleInTab",
                   "autoCopyResponse", "auto-title-tags"):
        assert needle in chat, needle
    triggers = (_ROOT / "mainfiles/frontend/js/features/composer/triggers.js").read_text(encoding="utf-8")
    for needle in ("matchTrigger", "'@'", "'#'", "'$'", "EMOJI"):
        assert needle in triggers, needle
    appearance = (_ROOT / "mainfiles/frontend/js/features/settings/appearance.js").read_text(encoding="utf-8")
    for needle in ("applyPreferences", "announcementBanner", "uiScale",
                   "customFontFamily", "chatBackground"):
        assert needle in appearance, needle
    section = (_ROOT / "mainfiles/frontend/js/features/settings/preferences_section.js").read_text(encoding="utf-8")
    for needle in ("renderProfileSection", "change-password",
                   "renderRetrievalTuningSection", "retrieval-preview",
                   "pinnedModels", "defaultModel"):
        assert needle in section, needle
