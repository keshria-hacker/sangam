"""P3-61 tests: multi-agent interactive classroom.

Covers classmates/roundtable, PBL milestones, slides, @-mention lesson
scoping, and the deterministic guided scenario — unit-level (pure
validation + orchestration with a stubbed teacher) and API-level
(owner scoping, honest errors, end-to-end lifecycle).
"""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import sys

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import backend.learn.classroom as classroom_mod  # noqa: E402
import backend.learn.scoping as scoping_mod  # noqa: E402
from backend.learn import LearnError  # noqa: E402
from backend.learn.classmates import (  # noqa: E402
    CLASSMATES,
    MAX_ROUNDS,
    run_roundtable,
)
from backend.learn.pbl import (  # noqa: E402
    PBLSession,  # noqa: E402,F401 — registers the table
    parse_review,
    validate_project,
)
from backend.learn.scenario import (  # noqa: E402
    advance_scenario,
    parse_scenario_json,
    validate_scenario,
)
from backend.learn.slides import parse_deck_json  # noqa: E402
from backend.models import User  # noqa: E402

DECK_JSON = json.dumps(
    {
        "title": "Photosynthesis",
        "slides": [
            {"heading": "The big idea", "bullets": ["Plants eat light", "It powers life"]},
            {
                "heading": "How it works",
                "bullets": ["Light hits chlorophyll", "Water splits"],
                "figure_note": "A leaf cross-section with light arrows.",
            },
            {"heading": "Check yourself", "bullets": ["Why are leaves green?"]},
        ],
    }
)

SCENARIO_JSON = json.dumps(
    {
        "title": "The wilting plant",
        "intro": "Your plant is wilting on the windowsill.",
        "start": "step-1",
        "steps": [
            {
                "id": "step-1",
                "text": "The soil is dry.",
                "choices": [
                    {"label": "Water it now", "next": "step-2", "set": {"water": "given"}},
                    {"label": "Wait a day", "next": "step-3", "set": {"water": "none"}},
                ],
            },
            {
                "id": "step-2",
                "text": "The plant perks up.",
                "choices": [],
                "outcome": "Watering revived it — the lesson is to check soil first.",
            },
            {
                "id": "step-3",
                "text": "The plant droops further.",
                "choices": [],
                "outcome": "Waiting cost a leaf — the lesson is to act on dry soil.",
            },
        ],
    }
)

PROJECT_JSON = json.dumps(
    {
        "goal": "Build a tiny greenhouse and measure growth.",
        "deliverables": ["A photo log", "A one-page report"],
        "milestones": [
            {"title": "Plan the greenhouse", "check": "A sketch with measurements exists."},
            {"title": "Build it", "check": "The structure stands and holds a plant."},
            {"title": "Measure growth", "check": "Two weeks of height numbers are logged."},
        ],
    }
)


@pytest.fixture(autouse=True)
def _flag_on(monkeypatch):
    from backend.config import settings

    monkeypatch.setattr(settings, "FEATURE_LEARNING", True)
    yield


def _fake_complete_factory(review_verdict: str = "needs-work"):
    """A stubbed teacher/tutor that answers by system prompt."""
    calls: list[dict] = []
    replies = {
        "sceptic": "Sceptic turn: the claim assumes the soil is the only variable.",
        "applier": "Applier turn: a farmer checks soil moisture before watering.",
        "questioner": "Questioner turn: why does dry soil make leaves droop?",
        "moderating a classroom roundtable": (
            "Summary: the class agrees soil matters; the open question is timing."
        ),
        "slide deck": DECK_JSON,
        "guided scenario": SCENARIO_JSON,
        "project-based": PROJECT_JSON,
        "reviewing one project milestone": json.dumps(
            {"verdict": review_verdict, "hint": "Add the missing measurement."}
        ),
        "teacher": "## The big idea\nPhotosynthesis.\n## Check yourself\nQ?\nANSWER: A",
    }

    async def fake_complete(model_id, messages, db, temperature=0.7):
        system = messages[0]["content"]
        calls.append({"system": system, "user": messages[-1]["content"]})
        low = system.lower()
        for marker, reply in replies.items():
            if marker in low:
                return reply
        return "Correct! Follow-up: why?"

    fake_complete.calls = calls
    return fake_complete


# ------------------------------------------------------------- classmates


def test_classmate_stances_are_fixed_and_distinct():
    keys = [mate["key"] for mate in CLASSMATES]
    assert keys == ["sceptic", "applier", "questioner"]
    stances = [mate["stance"] for mate in CLASSMATES]
    assert len(set(stances)) == 3
    assert all(mate["name"] in mate["stance"] for mate in CLASSMATES)


@pytest.mark.asyncio
async def test_roundtable_turn_order_and_summary(monkeypatch):
    fake = _fake_complete_factory()
    monkeypatch.setattr(classroom_mod, "_complete", fake)
    table = await run_roundtable("photosynthesis", None, "model-x", db=None, rounds=1)
    assert table.question.startswith("What is the most important thing")
    speakers = [turn.speaker for turn in table.turns]
    assert speakers == ["teacher", "sceptic", "applier", "questioner"]
    assert "Sceptic turn" in table.turns[1].text
    assert "Applier turn" in table.turns[2].text
    assert "Questioner turn" in table.turns[3].text
    assert table.summary.startswith("Summary:")
    assert table.rounds == 1


@pytest.mark.asyncio
async def test_roundtable_three_rounds_and_cap(monkeypatch):
    fake = _fake_complete_factory()
    monkeypatch.setattr(classroom_mod, "_complete", fake)
    table = await run_roundtable("photosynthesis", "Why?", "model-x", db=None, rounds=3)
    assert table.rounds == 3
    assert len(table.turns) == 1 + 3 * 3  # teacher open + 3 classmates x 3 rounds
    assert MAX_ROUNDS == 3
    with pytest.raises(LearnError, match="1–3 rounds"):
        await run_roundtable("photosynthesis", "Why?", "model-x", db=None, rounds=4)
    with pytest.raises(LearnError, match="1–3 rounds"):
        await run_roundtable("photosynthesis", "Why?", "model-x", db=None, rounds=0)


# ------------------------------------------------------------------- slides


def test_parse_deck_valid():
    deck = parse_deck_json(DECK_JSON)
    assert deck.title == "Photosynthesis"
    assert len(deck.slides) == 3
    assert deck.slides[1].figure_note.startswith("A leaf cross-section")


def test_parse_deck_malformed_and_over_cap():
    with pytest.raises(LearnError, match="could not be read"):
        parse_deck_json("here is a deck with no json at all")
    with pytest.raises(LearnError, match="could not be read"):
        parse_deck_json('{"title": "x", "slides": [}')
    too_many = {"title": "x", "slides": [{"heading": f"S{i}", "bullets": ["b"]} for i in range(11)]}
    with pytest.raises(LearnError, match="at most 10 slides"):
        parse_deck_json(json.dumps(too_many))
    too_many_bullets = {"title": "x", "slides": [{"heading": "S", "bullets": ["b"] * 6}]}
    with pytest.raises(LearnError, match="more than 5 bullets"):
        parse_deck_json(json.dumps(too_many_bullets))
    no_heading = {"title": "x", "slides": [{"heading": " ", "bullets": ["b"]}]}
    with pytest.raises(LearnError, match="needs a heading"):
        parse_deck_json(json.dumps(no_heading))


@pytest.mark.asyncio
async def test_generate_slides_uses_teacher(monkeypatch):
    fake = _fake_complete_factory()
    monkeypatch.setattr(classroom_mod, "_complete", fake)
    from backend.learn.slides import generate_slides

    deck = await generate_slides("photosynthesis", "lesson text", "model-x", db=None)
    assert deck.title == "Photosynthesis"
    assert len(deck.slides) == 3


# ----------------------------------------------------------------- scenario


def test_validate_scenario_and_advance():
    scenario = parse_scenario_json(SCENARIO_JSON)
    assert scenario.start == "step-1"
    assert len(scenario.steps) == 3
    result = advance_scenario(scenario, {}, "step-1", "Water it now")
    assert result["state"] == {"water": "given"}
    assert result["step"]["id"] == "step-2"
    assert result["outcome"].startswith("Watering revived it")
    result = advance_scenario(scenario, {"water": "given"}, "step-1", "Wait a day")
    assert result["state"] == {"water": "none"}
    assert result["outcome"].startswith("Waiting cost a leaf")


def test_scenario_validation_errors():
    base = json.loads(SCENARIO_JSON)
    dangling = json.loads(SCENARIO_JSON)
    dangling["steps"][0]["choices"][0]["next"] = "step-99"
    with pytest.raises(LearnError, match="missing step"):
        validate_scenario(dangling)
    no_outcome = json.loads(SCENARIO_JSON)
    del no_outcome["steps"][1]["outcome"]
    with pytest.raises(LearnError, match="needs an outcome"):
        validate_scenario(no_outcome)
    bad_start = json.loads(SCENARIO_JSON)
    bad_start["start"] = "step-99"
    with pytest.raises(LearnError, match="names no step"):
        validate_scenario(bad_start)
    with pytest.raises(LearnError, match="could not be read"):
        parse_scenario_json("no json here")
    scenario = validate_scenario(base)
    with pytest.raises(LearnError, match="Unknown choice"):
        advance_scenario(scenario, {}, "step-1", "Do nothing")
    with pytest.raises(LearnError, match="is an ending"):
        advance_scenario(scenario, {}, "step-2", "Water it now")


# ---------------------------------------------------------------------- PBL


def test_validate_project_bounds():
    project = validate_project(json.loads(PROJECT_JSON))
    assert len(project["milestones"]) == 3
    assert [m["id"] for m in project["milestones"]] == ["m1", "m2", "m3"]
    assert all(m["status"] == "todo" for m in project["milestones"])
    too_few = json.loads(PROJECT_JSON)
    too_few["milestones"] = too_few["milestones"][:2]
    with pytest.raises(LearnError, match="3–5 milestones"):
        validate_project(too_few)
    too_many = json.loads(PROJECT_JSON)
    too_many["milestones"] = too_many["milestones"] * 2
    with pytest.raises(LearnError, match="3–5 milestones"):
        validate_project(too_many)


def test_parse_review_verdicts():
    assert parse_review('{"verdict": "done", "hint": "On to the next."}') == {
        "verdict": "done",
        "hint": "On to the next.",
    }
    assert (
        parse_review('{"verdict": "needs-work", "hint": "Add numbers."}')["verdict"] == "needs-work"
    )
    with pytest.raises(LearnError, match="without a done/needs-work verdict"):
        parse_review('{"verdict": "maybe", "hint": "h"}')
    with pytest.raises(LearnError, match="without a hint"):
        parse_review('{"verdict": "done", "hint": " "}')


# ------------------------------------------------------------------- scoping


def test_parse_lesson_scope():
    topic, scope = scoping_mod.parse_lesson_scope("photosynthesis @folder:wf-abc123")
    assert topic == "photosynthesis"
    assert scope == "folder:wf-abc123"
    topic, scope = scoping_mod.parse_lesson_scope("photosynthesis")
    assert topic == "photosynthesis" and scope is None
    topic, scope = scoping_mod.parse_lesson_scope("learn @file:AbC123xYz today")
    assert topic == "learn today"
    assert scope == "file:AbC123xYz"
    with pytest.raises(LearnError, match="one @-mention only"):
        scoping_mod.parse_lesson_scope("@folder:a @file:b topic")


def test_parse_scope_validation():
    assert scoping_mod.parse_scope("folder:wf-1") == "folder:wf-1"
    assert scoping_mod.parse_scope("  ") is None
    assert scoping_mod.parse_scope(None) is None
    with pytest.raises(LearnError, match="Unknown knowledge scope"):
        scoping_mod.parse_scope("collection:abc")
    with pytest.raises(LearnError, match="Unknown knowledge scope"):
        scoping_mod.parse_scope("@folder:wf-1")


# ------------------------------------------------------------------------ API


def _api_client(tmp_path, monkeypatch, learn_on: bool = True):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "FEATURE_LEARNING", learn_on)
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{tmp_path}/test.db"
    assert "history/sangam.db" not in str(settings.DATABASE_URL)
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth_other(client, username="p361_other"):
    """A second account: registration is single-account (403 once an
    account exists), so insert the user row directly, then log in."""
    import secrets

    from backend.auth import _hash_password

    salt = secrets.token_hex(16)
    user = User(
        username=username, password_salt=salt, password_hash=_hash_password("StrongPass123!", salt)
    )

    async def _insert():
        from backend.database import AsyncSessionLocal

        async with AsyncSessionLocal() as session:
            session.add(user)
            await session.commit()

    asyncio.run(_insert())
    return _auth(client, username)


def _auth(client, username="p361_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = (
        resp.json()
        if resp.status_code == 201
        else client.post("/api/auth/login", json=creds).json()
    )
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


def _seed_scope():
    """One watched folder (wf-seed1) with one synced file (file-seed1)."""
    from backend.kb_sync import WatchedFile, WatchedFolder
    from backend.models import UploadedFile

    folder = WatchedFolder(
        id="wf-seed1", user_id="__seed__", name="Botany", path="/workspace/botany", enabled=True
    )
    watched = WatchedFile(
        source_id="wf-seed1", rel_path="leaf.md", file_id="file-seed1", sha256="0" * 64
    )
    upload = UploadedFile(
        id="file-seed1",
        owner_id="__seed__",
        filename="leaf.md",
        stored_path="/tmp/leaf.md",
        extension=".md",
        size_bytes=10,
        extracted_text="chlorophyll traps light",
    )
    return folder, watched, upload


def _client_with_scope(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    # The seeded rows carry a placeholder owner; re-point them at the
    # real registered user id so scoping is genuinely owner-scoped.
    from backend.database import AsyncSessionLocal
    from sqlalchemy import select

    async def _seed():
        async with AsyncSessionLocal() as session:
            user = (
                (await session.execute(select(User).where(User.username == "p361_user")))
                .scalars()
                .first()
            )
            uid = user.id
            folder, watched, upload = _seed_scope()
            folder.user_id = uid
            upload.owner_id = uid
            # Two phases: the async session's single-flush ordering
            # emits the watched_files row before its folder row and
            # trips the source_id FK — commit the parents first.
            session.add_all([folder, upload])
            await session.commit()
            session.add(watched)
            await session.commit()
            return uid

    uid = asyncio.run(_seed())
    return client, headers, uid


def test_api_scopes_list(tmp_path, monkeypatch):
    client, headers, _uid = _client_with_scope(tmp_path, monkeypatch)
    resp = client.get("/api/learn/scopes", headers=headers)
    assert resp.status_code == 200, resp.text
    scopes = resp.json()["scopes"]
    kinds = {(s["kind"], s["scope"]) for s in scopes}
    assert ("folder", "folder:wf-seed1") in kinds
    assert ("file", "file:file-seed1") in kinds


def test_api_lesson_scoped_and_unscoped_unchanged(tmp_path, monkeypatch):
    client, headers, _uid = _client_with_scope(tmp_path, monkeypatch)
    fake = _fake_complete_factory()
    monkeypatch.setattr(classroom_mod, "_complete", fake)
    seen: dict = {}

    def _retrieve(query, file_ids, top_k=5):
        seen["query"] = query
        seen["file_ids"] = list(file_ids)
        return [
            {"file_id": "file-seed1", "filename": "leaf.md", "excerpt": "chlorophyll traps light"}
        ]

    monkeypatch.setattr(scoping_mod, "retrieve_scoped_context", _retrieve)
    resp = client.post(
        "/api/learn/lesson",
        json={"topic": "photosynthesis", "model": "test-model", "scope": "folder:wf-seed1"},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["scope"] == "folder:wf-seed1"
    assert body["sources"][0]["filename"] == "leaf.md"
    # The teacher prompt was grounded in the scoped chunk only.
    assert seen["file_ids"] == ["file-seed1"]
    assert "chlorophyll traps light" in fake.calls[-1]["user"]
    assert "leaf.md" in fake.calls[-1]["user"]

    # Unscoped lesson: no retrieval, scope null — behaves as before.
    seen.clear()
    resp = client.post(
        "/api/learn/lesson",
        json={"topic": "photosynthesis", "model": "test-model"},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["scope"] is None
    assert resp.json()["sources"] == []
    assert "chlorophyll" not in fake.calls[-1]["user"]


def _canned_chunk(*_args, **_kwargs):
    return [{"file_id": "file-seed1", "filename": "leaf.md", "excerpt": "chlorophyll traps light"}]


def test_api_lesson_mention_in_topic_and_unknown_scope(tmp_path, monkeypatch):
    client, headers, _uid = _client_with_scope(tmp_path, monkeypatch)
    fake = _fake_complete_factory()
    monkeypatch.setattr(classroom_mod, "_complete", fake)
    monkeypatch.setattr(scoping_mod, "retrieve_scoped_context", _canned_chunk)
    resp = client.post(
        "/api/learn/lesson",
        json={"topic": "photosynthesis @folder:wf-seed1", "model": "test-model"},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["topic"] == "photosynthesis"
    assert resp.json()["scope"] == "folder:wf-seed1"
    # Unknown scope: honest 400, never a silent fall-back.
    resp = client.post(
        "/api/learn/lesson",
        json={"topic": "photosynthesis", "model": "test-model", "scope": "folder:wf-nope"},
        headers=headers,
    )
    assert resp.status_code == 400, resp.text
    assert "Unknown knowledge scope" in resp.json()["detail"]
    resp = client.post(
        "/api/learn/lesson",
        json={"topic": "photosynthesis", "model": "test-model", "scope": "file:nope"},
        headers=headers,
    )
    assert resp.status_code == 400
    # Another account's folder is unknown to the caller.
    resp = client.post(
        "/api/learn/lesson",
        json={"topic": "x", "model": "test-model", "scope": "folder:wf-seed1"},
        headers=_auth_other(client),
    )
    assert resp.status_code == 400


def test_api_roundtable_and_slides(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    fake = _fake_complete_factory()
    monkeypatch.setattr(classroom_mod, "_complete", fake)
    resp = client.post(
        "/api/learn/roundtable",
        json={"topic": "photosynthesis", "rounds": 2, "model": "test-model"},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert [t["speaker"] for t in body["turns"]] == (
        ["teacher"] + ["sceptic", "applier", "questioner"] * 2
    )
    assert body["summary"].startswith("Summary:")
    assert body["rounds"] == 2
    resp = client.post(
        "/api/learn/roundtable", json={"topic": "x", "rounds": 4, "model": "m"}, headers=headers
    )
    assert resp.status_code == 422
    resp = client.post(
        "/api/learn/slides",
        json={"topic": "photosynthesis", "lesson": "lesson", "model": "test-model"},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["title"] == "Photosynthesis"
    assert len(resp.json()["slides"]) == 3


def test_api_slides_malformed_deck_is_honest_error(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)

    async def _bad(model_id, messages, db, temperature=0.7):
        return "a deck with no json at all"

    monkeypatch.setattr(classroom_mod, "_complete", _bad)
    resp = client.post(
        "/api/learn/slides", json={"topic": "x", "model": "test-model"}, headers=headers
    )
    assert resp.status_code == 400, resp.text
    assert "could not be read as a slide deck" in resp.json()["detail"]


def test_api_scenario_generate_and_advance(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    fake = _fake_complete_factory()
    monkeypatch.setattr(classroom_mod, "_complete", fake)
    resp = client.post(
        "/api/learn/scenario",
        json={"topic": "wilting plant", "model": "test-model"},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    scenario = resp.json()
    assert scenario["title"] == "The wilting plant"
    assert scenario["start"] == "step-1"
    resp = client.post(
        "/api/learn/scenario/advance",
        json={"scenario": scenario, "state": {}, "step_id": "step-1", "choice": "Water it now"},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["state"] == {"water": "given"}
    assert resp.json()["step"]["id"] == "step-2"
    assert resp.json()["outcome"].startswith("Watering revived it")
    resp = client.post(
        "/api/learn/scenario/advance",
        json={"scenario": scenario, "state": {}, "step_id": "step-1", "choice": "Nope"},
        headers=headers,
    )
    assert resp.status_code == 400
    assert "Unknown choice" in resp.json()["detail"]


def test_api_pbl_lifecycle(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    fake = _fake_complete_factory(review_verdict="needs-work")
    monkeypatch.setattr(classroom_mod, "_complete", fake)
    resp = client.post(
        "/api/learn/pbl", json={"topic": "greenhouse", "model": "test-model"}, headers=headers
    )
    assert resp.status_code == 200, resp.text
    session = resp.json()
    assert session["goal"].startswith("Build a tiny greenhouse")
    assert len(session["milestones"]) == 3
    assert all(m["status"] == "todo" for m in session["milestones"])
    sid = session["id"]
    # Owner scoping: another account cannot see it.
    other = _auth_other(client)
    assert client.get(f"/api/learn/pbl/{sid}", headers=other).status_code == 404
    # Logging in as the second account replaced the client's CSRF
    # cookie — re-authenticate the first account before continuing.
    headers = _auth(client)
    # Review before submit is an honest error.
    resp = client.post(
        f"/api/learn/pbl/{sid}/milestones/m1/review", json={"model": "test-model"}, headers=headers
    )
    assert resp.status_code == 400
    # Submit → review (needs-work + hint) → resubmit → review (done).
    resp = client.post(
        f"/api/learn/pbl/{sid}/milestones/m1/submit",
        json={"text": "sketch with 30cm sides"},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["milestones"][0]["status"] == "submitted"
    resp = client.post(
        f"/api/learn/pbl/{sid}/milestones/m1/review", json={"model": "test-model"}, headers=headers
    )
    assert resp.status_code == 200, resp.text
    m1 = resp.json()["milestones"][0]
    assert m1["status"] == "needs-work"
    assert m1["tutor_note"] == "Add the missing measurement."
    resp = client.post(
        f"/api/learn/pbl/{sid}/milestones/m1/submit",
        json={"text": "sketch with 30cm sides and vent"},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    fake_done = _fake_complete_factory(review_verdict="done")
    monkeypatch.setattr(classroom_mod, "_complete", fake_done)
    resp = client.post(
        f"/api/learn/pbl/{sid}/milestones/m1/review", json={"model": "test-model"}, headers=headers
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["milestones"][0]["status"] == "done"
    # A done milestone cannot be resubmitted.
    resp = client.post(
        f"/api/learn/pbl/{sid}/milestones/m1/submit", json={"text": "again"}, headers=headers
    )
    assert resp.status_code == 400
    # List shows the session for the owner only. Auth prefers the
    # session cookie over the Bearer header, and the jar currently
    # holds the first account's cookie — clear it so both accounts
    # resolve purely by their Bearer token (GETs need no CSRF).
    client.cookies.clear()
    assert len(client.get("/api/learn/pbl", headers=headers).json()["sessions"]) == 1
    assert client.get("/api/learn/pbl", headers=other).json()["sessions"] == []
