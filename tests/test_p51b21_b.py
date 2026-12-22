"""P51 batch21 agent B: deeper customer journeys.

Probed notebooks, Learn, prompts, budgets, goals/tasks and
knowledge end to end on a fresh account. Defects fixed:

- Learn quiz grading was substring matching: "a" was correct
  for "Paris", "I don't know" correct for "no", and a blank
  answer against a blank expected answer scored 100%.
  Normalised exact / whole-phrase grading now; a question
  with no correct answer refuses plainly.
- Learn lesson/outline/quiz with a spaces-only topic said
  "No model available." instead of naming the blank topic
  (roundtable/slides/scenario/PBL already said so).
- A spaces-only notebook saved-transform name+prompt saved
  (201) a transform nobody could identify or run.
- Goal/task plain words were refused: goal status
  "In Progress", task priority "urgent". Stored canonical;
  junk refuses naming the choices.
- Prompt render of a spaces-only body "succeeded" as spaces
  while creating the same prompt refuses plainly.

Deliberate conventions probed and left alone: budget cap 0 =
no cap (documented), ``{{ name }}`` with spaces is plain text
(documented prompt-variable syntax).
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def test_customer_journey_learn_notebook_goals_prompts(
        tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import (
        Base, _register_models, get_engine,
        reset_engine_for_testing)
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path / 'p51b21b.db'}")
    reset_engine_for_testing()

    async def _mk():
        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_mk())
    client = TestClient(create_app(), raise_server_exceptions=False)
    created = client.post("/api/auth/register", json={
        "username": "journey21b", "password": "StrongPass123!"})
    assert created.status_code in (200, 201), created.text
    login = client.post("/api/auth/login", json={
        "username": "journey21b", "password": "StrongPass123!"})
    assert login.status_code == 200, login.text
    data = login.json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}
    client.cookies.clear()

    # Learn: blank topic named before the missing model.
    for url, body in (
            ("/api/learn/lesson", {"topic": "   "}),
            ("/api/learn/outline", {"topic": "   "}),
            ("/api/learn/quiz", {"topic": "  ", "lesson": "x"}),
            ("/api/learn/quiz", {"topic": "Maths", "lesson": "  "})):
        r = client.post(url, headers=headers, json=body)
        assert r.status_code == 400, (url, r.text)
        assert "Empty" in r.text and "No model" not in r.text

    # Learn grading is honest: partial/substring/blank answers
    # are not correct; exact (any case/punctuation) and the
    # whole expected phrase inside a longer answer are.
    grade = client.post("/api/learn/grade", headers=headers, json={
        "topic": "Geography",
        "questions": [
            {"question": "Capital of France?", "answer": "Paris"},
            {"question": "Capital of France?", "answer": "Paris"},
            {"question": "Capital of France?", "answer": "Paris"},
            {"question": "Yes or no?", "answer": "no"},
            {"question": "Capital of France?", "answer": "Paris"},
            {"question": "Capital of France?", "answer": "Paris"},
        ],
        "answers": ["a", "paris.", "Paris, France",
                    "I don't know", "  ", "London"]})
    assert grade.status_code == 200, grade.text
    body = grade.json()
    assert [r["correct"] for r in body["results"]] == [
        False, True, True, False, False, False]
    assert body["score"] == 2 and body["total"] == 6
    no_answer = client.post("/api/learn/grade", headers=headers,
                            json={"topic": "X",
                                  "questions": [{"question": "Q?"}],
                                  "answers": ["anything"]})
    assert no_answer.status_code == 422
    assert "no correct answer" in no_answer.text

    # Notebook saved transform: blank refused, padded trimmed.
    nb = client.post("/api/notebooks", headers=headers,
                     json={"name": "  Study  "})
    assert nb.status_code == 201, nb.text
    nb_id = nb.json()["id"]
    blank = client.post(f"/api/notebooks/{nb_id}/saved-transforms",
                        headers=headers,
                        json={"name": "  ", "prompt": "Summarise"})
    assert blank.status_code == 422
    assert "Enter a transform name" in blank.text
    blank_prompt = client.post(
        f"/api/notebooks/{nb_id}/saved-transforms", headers=headers,
        json={"name": "Summary", "prompt": "   "})
    assert blank_prompt.status_code == 422
    assert "transform prompt" in blank_prompt.text
    saved = client.post(f"/api/notebooks/{nb_id}/saved-transforms",
                        headers=headers,
                        json={"name": "  Summary  ",
                              "prompt": "Summarise this"})
    assert saved.status_code == 201, saved.text
    assert saved.json()["name"] == "Summary"

    # Goals/tasks: plain words stored canonical, junk plain.
    goal = client.post("/api/goals", headers=headers,
                       json={"title": "  Learn Sangam  "})
    assert goal.status_code == 201, goal.text
    goal_id = goal.json()["id"]
    moved = client.patch(f"/api/goals/{goal_id}", headers=headers,
                         json={"status": "In Progress"})
    assert moved.status_code == 200, moved.text
    assert moved.json()["status"] == "active"
    junk = client.patch(f"/api/goals/{goal_id}", headers=headers,
                        json={"status": "banana"})
    assert junk.status_code == 422
    assert "planned, active, done, cancelled" in junk.text
    task = client.post(f"/api/goals/{goal_id}/tasks",
                       headers=headers,
                       json={"title": "Read docs",
                             "priority": "urgent"})
    assert task.status_code == 201, task.text
    assert task.json()["priority"] == "high"
    task_id = task.json()["id"]
    doing = client.patch(f"/api/tasks/{task_id}", headers=headers,
                         json={"status": "in progress"})
    assert doing.status_code == 200, doing.text
    assert doing.json()["status"] == "in_progress"
    listed = client.get("/api/tasks", headers=headers,
                        params={"status": "In Progress"})
    assert listed.status_code == 200, listed.text
    assert any(t["id"] == task_id for t in listed.json()["tasks"])

    # Prompt render: blank body refused plainly; a filled
    # variable still renders and missing ones are named.
    blank_render = client.post("/api/prompts/render",
                               headers=headers,
                               json={"body": "   ", "values": {}})
    assert blank_render.status_code == 422
    assert "Write the prompt text first" in blank_render.text
    rendered = client.post("/api/prompts/render", headers=headers,
                           json={"body": "Hello {{name}} {{missing}}",
                                 "values": {"name": "Asha"}})
    assert rendered.status_code == 200, rendered.text
    assert rendered.json()["body"] == "Hello Asha {{missing}}"
    assert rendered.json()["missing"] == ["missing"]
