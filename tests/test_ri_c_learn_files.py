"""RI-C pins: learn/courses + files/library deep customer journey.

Real-browser evidence (Chromium, desktop 1440 + 390px, mock model):
- Learn: progress stayed "0 of 1 finished · resume: … (started)"
  after a graded quiz, and "resume" was dead text (topic box empty
  on return). A teacher reply with valid JSON but broken quiz items
  rendered an unanswerable quiz; an unreadable reply said "not JSON".
- Files: "My Notes (final) #2 — café.txt" uploaded as
  "My_Notes__final___2___café.txt", so searching the original name
  found nothing and rename silently rewrote the customer's words.
  After delete+Undo the status still said "… deleted." beside the
  restored file, and sizes read "(1,620,000 bytes)".
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.learn import LearnError  # noqa: E402


def _client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "FEATURE_LEARNING", True)
    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/ri_c.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    assert "history/sangam.db" not in str(settings.DATABASE_URL)
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="ri_c_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = (resp.json() if resp.status_code == 201
            else client.post("/api/auth/login", json=creds).json())
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


# ------------------------------------------------------------- filenames

def test_customer_filename_keeps_spaces_and_punctuation():
    from backend.media_store import safe_media_filename

    assert safe_media_filename("My Notes (final) #2 — café.txt") == \
        "My Notes (final) #2 — café.txt"
    assert safe_media_filename("मेरी तस्वीर.png") == "मेरी तस्वीर.png"
    # Traversal and filesystem-hostile characters still never survive.
    assert safe_media_filename("../../etc/passwd") == "passwd"
    assert safe_media_filename('a/b\\c:d*e?f"g<h>i|j.txt') == "b_c_d_e_f_g_h_i_j.txt"
    assert safe_media_filename("...") == "file.bin"


def test_very_long_filename_keeps_its_extension():
    from backend.media_store import safe_media_filename

    name = safe_media_filename("notes " * 60 + ".txt")
    assert len(name) <= 180
    assert name.endswith(".txt")


def test_files_upload_search_and_rename_keep_the_customers_name(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)
    r = client.post(
        "/api/files", headers=headers,
        files={"file": ("My Notes (final).txt",
                        b"Chlorophyll is green.\n" * 5, "text/plain")})
    assert r.status_code == 200, r.text
    assert r.json()["filename"] == "My Notes (final).txt"
    file_id = r.json()["file_id"]

    # Searching the name they uploaded finds it.
    r = client.get("/api/files", headers=headers, params={"q": "My Notes"})
    assert r.status_code == 200, r.text
    assert [f["filename"] for f in r.json()["files"]] == ["My Notes (final).txt"]

    # Rename keeps the words typed, spacing included.
    r = client.patch(f"/api/files/{file_id}", headers=headers,
                     json={"filename": "Renamed Notes (v2).txt"})
    assert r.status_code == 200, r.text
    assert r.json()["filename"] == "Renamed Notes (v2).txt"


# ------------------------------------------------------------- quiz/outline

def test_quiz_cleaner_drops_unanswerable_questions():
    from backend.api_routes.learn_routes import _clean_quiz_questions

    cleaned = _clean_quiz_questions([
        {"question": "Broken?"},
        {"question": "Also broken?", "options": ["only"], "answer": "only"},
        {"question": "Answer not offered?", "options": ["a", "b"], "answer": "c"},
        {"question": "What is interest?",
         "options": ["Extra money paid", "Free money", "Extra money paid"],
         "answer": "extra money paid", "explanation": "Cost of borrowing."},
    ], limit=5)
    assert cleaned == [{
        "question": "What is interest?",
        "options": ["Extra money paid", "Free money"],
        "answer": "Extra money paid",
        "explanation": "Cost of borrowing.",
    }]


def test_quiz_cleaner_plain_error_and_cap():
    from backend.api_routes.learn_routes import _clean_quiz_questions

    with pytest.raises(LearnError, match="could not be read as a quiz"):
        _clean_quiz_questions([{"question": "Broken?"}], limit=5)
    with pytest.raises(LearnError, match="could not be read as a quiz"):
        _clean_quiz_questions({"not": "a list"}, limit=5)
    many = [{"question": f"Q{i}?", "options": ["a", "b"], "answer": "a"}
            for i in range(9)]
    assert len(_clean_quiz_questions(many, limit=5)) == 5


def test_outline_cleaner_drops_blank_sections_and_clamps():
    from backend.api_routes.learn_routes import _clean_outline_sections

    cleaned = _clean_outline_sections([
        {"title": "  ", "points": ["x"]},
        "junk",
        {"title": "Intro", "points": ["What it is", "", 7],
         "duration_min": 999},
        {"title": "Deep dive", "points": "not-a-list", "duration_min": "soon"},
    ])
    assert cleaned[0] == {"title": "Intro", "points": ["What it is", "7"],
                          "duration_min": 60}
    assert cleaned[1]["duration_min"] == 5
    with pytest.raises(LearnError, match="could not be read as an outline"):
        _clean_outline_sections([])


def test_api_quiz_unreadable_reply_is_plain_words(tmp_path, monkeypatch):
    import backend.llm as llm_mod

    async def fake_stream(model_id, messages, db, **kwargs):
        yield "Sorry, here is a quiz with no structured reply at all."

    monkeypatch.setattr(llm_mod, "stream_completion", fake_stream)
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)
    resp = client.post("/api/learn/quiz", headers=headers, json={
        "topic": "loans", "lesson": "Interest is the cost of borrowing.",
        "num_questions": 2, "model": "test-model"})
    assert resp.status_code == 400, resp.text
    detail = resp.json()["detail"]
    assert "could not be read as a quiz" in detail
    assert "JSON" not in detail


def test_api_quiz_broken_items_never_reach_the_learner(tmp_path, monkeypatch):
    import backend.llm as llm_mod

    reply = json.dumps([
        {"question": "Broken?"},
        {"question": "What is principal?",
         "options": ["The amount borrowed", "The fee"],
         "answer": "The amount borrowed", "explanation": "Amount borrowed."},
    ])

    async def fake_stream(model_id, messages, db, **kwargs):
        yield reply

    monkeypatch.setattr(llm_mod, "stream_completion", fake_stream)
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)
    resp = client.post("/api/learn/quiz", headers=headers, json={
        "topic": "loans", "lesson": "Principal is the amount borrowed.",
        "num_questions": 2, "model": "test-model"})
    assert resp.status_code == 200, resp.text
    questions = resp.json()["questions"]
    assert len(questions) == 1
    assert questions[0]["options"] == ["The amount borrowed", "The fee"]


def test_progress_completion_is_recorded_and_resume_clears(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)
    r = client.post("/api/learn/progress", headers=headers, json={
        "kind": "lesson", "topic": "how loans work", "position": 0,
        "position_label": "started"})
    assert r.status_code == 200, r.text
    r = client.post("/api/learn/progress", headers=headers, json={
        "kind": "lesson", "topic": "how loans work", "position": 1,
        "position_label": "quiz 1/2", "completed": True, "score": 0.5})
    assert r.status_code == 200, r.text
    summary = client.get("/api/learn/progress", headers=headers).json()["summary"]
    assert summary["completed"] == 1 and summary["total"] == 1
    assert summary["resume"] == []


# ------------------------------------------------------------- frontend pins

def _read(rel: str) -> str:
    return (_ROOT / rel).read_text(encoding="utf-8")


def test_learn_frontend_continue_and_completion_wiring():
    learn = _read("mainfiles/frontend/js/features/learn/learn.js")
    # Resume is a real Continue action, never dead text.
    assert "data-progress-continue" in learn
    assert "Continue ${resume.topic}" in learn
    # A graded quiz records completion + score; answering the check
    # question records progress too.
    assert "completed: true" in learn
    assert "answered the check question" in learn


def test_files_frontend_undo_status_and_human_sizes():
    files = _read("mainfiles/frontend/js/features/knowledge/files.js")
    assert "actionStatus.textContent = `${file.filename} is back.`;" in files
    assert "formatBytes(Number(file.size_bytes) || 0)" in files
    assert "toLocaleString()} bytes" not in files
