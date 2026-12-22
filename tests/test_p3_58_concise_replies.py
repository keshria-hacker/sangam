"""
Phase 3 P3-58 — "Concise replies" style pack (ayghri/i-have-adhd, ADAPT).

SAFETY: same pattern as test_clarification.py — per-test tmp_path SQLite
file, hard guard against the production DB, TEST_MODE=1 before backend
imports. The decision learning lives in a tmp learnings dir
(SANGAM_LEARNINGS_DIR), never the real workspace.

Covers (D-P58-1..4):
- concise_replies_active: user setting on/off x per-chat output_style
  override (override wins in both directions; other explicit styles
  do NOT activate the pack).
- build_state_strip: pure function of session state — project / open
  task / last decision — None when every part is absent, truncated
  parts otherwise; nothing model-generated.
- List cap (D-P58-4): 6+ item list -> first 5 + explicit "+N more"
  marker, never silent deletion; code fences untouched.
- Off path is byte-identical: setting off + default style changes
  nothing (no overlay, no post-processing, no strip).
- API: setting persists via PUT /user/settings; a real streamed turn
  with the pack on carries state_strip in generation_details and
  persists the capped reply; with the pack off there is no strip and
  no cap; the per-chat Tune override (output_style "adhd") activates
  both the overlay and the post-processor.
"""

import json
import os

os.environ["TEST_MODE"] = "1"

import sys
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

_MAINFILES = Path(__file__).resolve().parents[1]
if str(_MAINFILES) not in sys.path:
    sys.path.insert(0, str(_MAINFILES))

from backend import ratelimit as _ratelimit  # noqa: E402
from backend.config import settings  # noqa: E402
from backend.database import (  # noqa: E402
    Base,
    get_engine,
    reset_engine_for_testing,
)
from backend.main import create_app  # noqa: E402
from backend.response_quality import (  # noqa: E402
    adhd_format,
    apply_adhd_style_to_messages,
    apply_quality,
    build_state_strip,
    concise_replies_active,
)

_ratelimit.TEST_MODE = True

PROD_DB_MARKER = "history/sangam.db"
MODEL_ID = "ollama::test-model"
SEVEN_STEPS = (
    "Do this now:\n- alpha\n- bravo\n- charlie\n- delta\n- echo\n- foxtrot\n- golf"
)


def _bind_test_engine(tmp_path) -> None:
    test_db = tmp_path / "test.db"
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{test_db}"
    reset_engine_for_testing()
    assert PROD_DB_MARKER not in str(settings.DATABASE_URL), "SAFETY ABORT"


@pytest.fixture
async def client(tmp_path, monkeypatch):
    monkeypatch.setenv("SANGAM_LEARNINGS_DIR", str(tmp_path / "learnings"))
    _bind_test_engine(tmp_path)
    engine = get_engine()

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    app = create_app()

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as ac:
        yield ac

    await engine.dispose()


@pytest.fixture
async def auth_client(client):
    resp = await client.post(
        "/api/auth/register",
        json={"username": "tester", "password": "Password123"},
    )
    assert resp.status_code == 201, resp.text
    csrf = client.cookies.get("sangam_csrf")
    if csrf:
        client.headers["X-CSRF-Token"] = csrf
    return client


def _sse_frames(text: str) -> dict:
    frames: dict[str, str] = {}
    event = None
    data_lines: list[str] = []
    for line in text.splitlines():
        if line.startswith("event:"):
            event = line.split(":", 1)[1].strip()
        elif line.startswith("data:"):
            data_lines.append(line.split(":", 1)[1].lstrip())
        elif not line.strip() and data_lines:
            frames[event] = "\n".join(data_lines)
            event, data_lines = None, []
    if data_lines:
        frames[event] = "\n".join(data_lines)
    return frames


# --------------------------------------------------------------- D-P58-3
def test_concise_replies_active_matrix():
    on = '{"adhdFriendly": true}'
    off = '{"adhdFriendly": false}'
    # User setting on + default style -> on.
    assert concise_replies_active("normal", on) is True
    assert concise_replies_active(None, on) is True
    # User setting off + default style -> off.
    assert concise_replies_active("normal", off) is False
    assert concise_replies_active("normal", None) is False
    assert concise_replies_active("normal", "not json") is False
    # Per-chat override wins over the setting in both directions.
    assert concise_replies_active("adhd", off) is True
    assert concise_replies_active("adhd", None) is True
    # Any other explicit style opts out, even with the setting on.
    for style in ("concise", "verbose", "formal", "teacher", "no-slop"):
        assert concise_replies_active(style, on) is False


def test_overlay_present_when_on_and_absent_when_off():
    messages = [{"role": "user", "content": "Explain this."}]
    assert concise_replies_active("normal", '{"adhdFriendly": true}')
    out = apply_adhd_style_to_messages(messages)
    assert out[0]["role"] == "system"
    assert "Lead with the next action" in out[0]["content"]
    assert len(messages) == 1  # input untouched
    assert not concise_replies_active("normal", '{"adhdFriendly": false}')


# --------------------------------------------------------------- D-P58-2
def test_build_state_strip_full_partial_and_empty():
    strip = build_state_strip(project_name="Sangam", open_task_title="Fix login",
                              last_decision_title="Use SQLite")
    assert strip == {
        "text": "Project: Sangam · Next task: Fix login · Last decision: Use SQLite",
        "project": "Sangam", "open_task": "Fix login", "last_decision": "Use SQLite",
    }
    # Partial: absent parts are omitted, never rendered as bare labels.
    strip = build_state_strip(project_name="Sangam")
    assert strip["text"] == "Project: Sangam"
    assert strip["open_task"] is None and strip["last_decision"] is None
    # All absent -> None: callers omit the strip entirely.
    assert build_state_strip() is None
    assert build_state_strip(project_name="  ", open_task_title="", last_decision_title=None) is None


def test_build_state_strip_truncates_long_values_and_is_deterministic():
    long_title = "x" * 200
    strip = build_state_strip(open_task_title=long_title)
    assert strip["open_task"].endswith("…")
    assert len(strip["open_task"]) == 80
    # Same session state in -> same strip out, every time (no model).
    assert build_state_strip(project_name="P", open_task_title="T") == build_state_strip(
        project_name="P", open_task_title="T")


# --------------------------------------------------------------- D-P58-4
def test_list_cap_seven_items_capped_with_explicit_marker():
    out, n = adhd_format(SEVEN_STEPS)
    assert n == 1
    for item in ("- alpha", "- bravo", "- charlie", "- delta", "- echo"):
        assert item in out
    # D-P58-4: never silent deletion — the marker states the count.
    assert "+2 more" in out
    assert "- foxtrot" not in out and "- golf" not in out


def test_list_cap_five_items_untouched_and_fences_alone():
    five = "- a\n- b\n- c\n- d\n- e"
    out, n = adhd_format(five)
    assert out == five and n == 0
    fenced = "```\n- a\n- b\n- c\n- d\n- e\n- f\n- g\n```"
    out, _ = adhd_format(fenced)
    assert "- g" in out and "+2 more" not in out


def test_off_path_is_byte_identical():
    text = "Great question! Let me think about this…\n\n- a\n- b\n- c\n- d\n- e\n- f\n- g"
    out, stats = apply_quality(text, no_slop=False, adhd_friendly=False)
    assert out == text
    assert stats == {"slop_removed": 0, "adhd_changes": 0}


# --------------------------------------------------------------- API
@pytest.mark.asyncio
async def test_concise_setting_persists_via_api(auth_client):
    resp = await auth_client.put("/api/user/settings",
                                 json={"settings": {"adhdFriendly": True}})
    assert resp.status_code == 200, resp.text
    got = await auth_client.get("/api/user/settings")
    assert got.status_code == 200, got.text
    assert got.json()["settings"]["adhdFriendly"] is True
    resp = await auth_client.put("/api/user/settings",
                                 json={"settings": {"adhdFriendly": False}})
    assert resp.status_code == 200, resp.text
    got = await auth_client.get("/api/user/settings")
    assert got.json()["settings"]["adhdFriendly"] is False


async def _setup_project_turn(auth_client):
    """Project + open plan task + decision learning + chat in the project."""
    project = await auth_client.post("/api/projects", json={"name": "Probe Project"})
    assert project.status_code == 201, project.text
    project_id = project.json()["id"]
    task = await auth_client.post(f"/api/projects/{project_id}/plan", json={
        "kind": "task", "title": "Ship the concise pack", "state": "todo", "checkpoint": ""})
    assert task.status_code == 201, task.text
    learning = await auth_client.post("/api/learnings", json={
        "title": "Use SQLite for local state", "content": "Local-first storage decision.",
        "kind": "decision", "scope": "project", "scope_id": project_id})
    assert learning.status_code in (200, 201), learning.text
    chat = await auth_client.post("/api/chats", json={
        "title": "Concise probe", "model": MODEL_ID, "project_id": project_id,
        # disable_saved_memory must be set at creation: the stream
        # validator rejects it together with chat_id.
        "disable_saved_memory": True})
    assert chat.status_code == 200, chat.text
    return project_id, chat.json()["id"]


def _list_stream_fixture(monkeypatch):
    from backend import llm
    from backend.response_events import ResponseEventBuilder

    async def stream_fixture(**request):
        builder = ResponseEventBuilder("ollama", request["model_id"], request["message_id"])
        yield builder.message_start()
        for event in builder.text_delta(SEVEN_STEPS):
            yield event
        yield builder.text_end()
        yield builder.message_end()

    monkeypatch.setattr(llm, "stream_response_events", stream_fixture)


async def _stream_turn(auth_client, chat_id, output_style):
    return await auth_client.post("/api/chat/stream", json={
        "model": MODEL_ID, "chat_id": chat_id, "output_style": output_style,
        "messages": [{"role": "user",
                      "content": "Give me the seven steps to ship the concise pack, as a list."}],
    })


async def _assistant_message(auth_client, chat_id):
    detail = await auth_client.get(f"/api/chats/{chat_id}")
    assert detail.status_code == 200, detail.text
    messages = [m for m in detail.json()["messages"] if m["role"] == "assistant"]
    assert messages, "no assistant message persisted"
    return messages[-1]


@pytest.mark.asyncio
async def test_stream_state_strip_and_list_cap_when_on(auth_client, monkeypatch):
    await auth_client.put("/api/user/settings", json={"settings": {"adhdFriendly": True}})
    _project_id, chat_id = await _setup_project_turn(auth_client)
    _list_stream_fixture(monkeypatch)

    resp = await _stream_turn(auth_client, chat_id, "normal")
    assert resp.status_code == 200, resp.text
    frames = _sse_frames(resp.text)
    assert frames.get(None) == "[DONE]"
    generation = json.loads(frames["generation_details"])
    strip = generation.get("state_strip")
    assert strip is not None, "pack on: generation_details must carry state_strip"
    assert strip["project"] == "Probe Project"
    assert strip["open_task"] == "Ship the concise pack"
    assert strip["last_decision"] == "Use SQLite for local state"
    assert "Project: Probe Project" in strip["text"]
    assert "Next task: Ship the concise pack" in strip["text"]
    assert "Last decision: Use SQLite for local state" in strip["text"]

    # Persisted reply is capped (D-P58-4), with the explicit marker.
    saved = await _assistant_message(auth_client, chat_id)
    assert "- echo" in saved["content"]
    assert "- foxtrot" not in saved["content"] and "- golf" not in saved["content"]
    assert "+2 more" in saved["content"]
    assert saved["generation"]["state_strip"]["text"] == strip["text"]


@pytest.mark.asyncio
async def test_stream_no_strip_no_cap_when_off(auth_client, monkeypatch):
    await auth_client.put("/api/user/settings", json={"settings": {"adhdFriendly": False}})
    _project_id, chat_id = await _setup_project_turn(auth_client)
    _list_stream_fixture(monkeypatch)

    resp = await _stream_turn(auth_client, chat_id, "normal")
    assert resp.status_code == 200, resp.text
    frames = _sse_frames(resp.text)
    generation = json.loads(frames["generation_details"])
    assert "state_strip" not in generation
    saved = await _assistant_message(auth_client, chat_id)
    assert "- golf" in saved["content"] and "+2 more" not in saved["content"]


@pytest.mark.asyncio
async def test_stream_per_chat_override_activates_pack(auth_client, monkeypatch):
    # Setting off, but the Tune override asks for Concise replies.
    await auth_client.put("/api/user/settings", json={"settings": {"adhdFriendly": False}})
    _project_id, chat_id = await _setup_project_turn(auth_client)
    _list_stream_fixture(monkeypatch)

    resp = await _stream_turn(auth_client, chat_id, "adhd")
    assert resp.status_code == 200, resp.text
    frames = _sse_frames(resp.text)
    generation = json.loads(frames["generation_details"])
    assert generation.get("state_strip", {}).get("project") == "Probe Project"
    saved = await _assistant_message(auth_client, chat_id)
    assert "+2 more" in saved["content"]


@pytest.mark.asyncio
async def test_stream_explicit_concise_style_does_not_activate_pack(auth_client, monkeypatch):
    # Setting on, but an explicit different style opts out (D-P58-3).
    await auth_client.put("/api/user/settings", json={"settings": {"adhdFriendly": True}})
    _project_id, chat_id = await _setup_project_turn(auth_client)
    _list_stream_fixture(monkeypatch)

    resp = await _stream_turn(auth_client, chat_id, "concise")
    assert resp.status_code == 200, resp.text
    frames = _sse_frames(resp.text)
    generation = json.loads(frames["generation_details"])
    assert "state_strip" not in generation
    saved = await _assistant_message(auth_client, chat_id)
    assert "- golf" in saved["content"] and "+2 more" not in saved["content"]
