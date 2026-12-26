"""Defect lane B: action bar timing + Continue into the same reply.

Owner screenshots: (6) copy/Speak/... under a still-Thinking reply
(Speak said "Nothing to read aloud"); (9) Continue on incomplete
HTML gave new code in a new message instead of completing the main
code/reply. Mock model only; no live claim.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest
from httpx import ASGITransport, AsyncClient

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))

from backend.config import settings  # noqa: E402
from backend.continuation import join_continuation  # noqa: E402
from backend.database import AsyncSessionLocal, Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.main import create_app  # noqa: E402

CSS = (FE / "css/style.css").read_text(encoding="utf-8")
CHAT = (FE / "js/features/chat/chat.js").read_text(encoding="utf-8")


def test_action_bar_hidden_until_stream_completes():
    # One generating flag drives every path (main, Temporary, agent,
    # council, Continue): while it is set, no message/code action bar
    # is visible or clickable; clearing it at stream end reveals it.
    assert (".messages[data-generating] "
            ":is(.msg-actions,.copy-code-btn){display:none;}") in CSS
    # Focus in a bar that is about to hide moves to the composer.
    assert "active.closest('.msg-actions')" in CHAT
    # Temporary builds a full message node before streaming; the
    # generating flag must be set before that node can paint.
    temp = CHAT[CHAT.index("async function runTemporaryGeneration"):]
    assert temp.index("setSendButtonState(true)") < temp.index(
        "buildMessageNode(reply)")


LONG_CODE = ("<!DOCTYPE html>\n<html>\n<body>\n" + "\n".join(
    f"<p>line {i} {'x' * 40}</p>" for i in range(60)) + "\n<h1>Hi")
CASES = [
    # Model restarts the whole file (long: past the old 2,000-char
    # repeated-tail window) — only the missing tail is appended.
    ("```html\n" + LONG_CODE,
     "```html\n" + LONG_CODE + "</h1>\n</body>\n</html>\n```",
     "```html\n" + LONG_CODE + "</h1>\n</body>\n</html>\n```"),
    # Preamble + reopened fence, then the real remainder.
    ("```html\n<body>\n<h1>Hi",
     "Here is the completed code:\n```html\n</h1>\n</body>\n```",
     "```html\n<body>\n<h1>Hi</h1>\n</body>\n```"),
    # Preamble + full restart.
    ("```html\n<body>\n<h1>Hi",
     "Here is the full code:\n```html\n<body>\n<h1>Hi</h1>\n</body>\n```",
     "```html\n<body>\n<h1>Hi</h1>\n</body>\n```"),
    # Prefix fence already closed (length cut after it) and the
    # continuation opens a new block: merge into one block.
    ("```html\n<body>\n<h1>Hi</h1>\n```",
     "```html\n<p>More</p>\n</body>\n```",
     "```html\n<body>\n<h1>Hi</h1>\n<p>More</p>\n</body>\n```"),
    ("```html\n<body>\n<h1>Hi</h1>\n```\n",
     "Continuing:\n```html\n<p>More</p>\n</body>\n```",
     "```html\n<body>\n<h1>Hi</h1>\n<p>More</p>\n</body>\n```"),
    # Close + reopen of the same block mid-continuation merges.
    ("```html\n<body>\n",
     "<h1>Hi</h1>\n```\n```html\n</body>\n```",
     "```html\n<body>\n<h1>Hi</h1>\n</body>\n```"),
    # Plain remainder inside the open fence still glues exactly.
    ("```python\nx = (1 +\n", "2)\nprint(x)\n```",
     "```python\nx = (1 +\n2)\nprint(x)\n```"),
]


@pytest.mark.parametrize("prefix,cont,expected", CASES)
def test_continue_join_one_message_one_code_block(prefix, cont, expected):
    assert join_continuation(prefix, cont) == expected


def test_continue_join_js_mirror_matches_backend():
    node = shutil.which("node")
    if not node:
        pytest.skip("node not available")
    module = (FE / "js/features/chat/continuation_join.js").as_uri()
    cases = [[a, b] for a, b, _ in CASES]
    script = (f"const m = await import({json.dumps(module)});"
              f"const cases = {json.dumps(cases)};"
              "console.log(JSON.stringify("
              "cases.map(c => m.joinContinuation(c[0], c[1]))))")
    out = subprocess.run([node, "--input-type=module", "-e", script],
                         capture_output=True, text=True, timeout=30,
                         check=False)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == [expected for _, _, expected in CASES]


@pytest.fixture
async def auth_client(tmp_path):
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{tmp_path}/test.db"
    reset_engine_for_testing()
    assert "history/sangam.db" not in str(settings.DATABASE_URL)
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with AsyncClient(transport=ASGITransport(app=create_app()),
                           base_url="http://test") as client:
        resp = await client.post(
            "/api/auth/register",
            json={"username": "tester", "password": "Password123"})
        assert resp.status_code == 201, resp.text
        csrf = client.cookies.get("sangam_csrf")
        if csrf:
            client.headers["X-CSRF-Token"] = csrf
        yield client
    await engine.dispose()


@pytest.mark.asyncio
async def test_continue_saved_reply_same_row_id_and_history(
        auth_client, monkeypatch):
    """Length-limit Continue: same message row/id, one code block,
    labels/feedback/earlier versions kept (history stays sane)."""
    from backend import llm
    from backend.models import Chat, Message
    from backend.response_events import ResponseEventBuilder

    prefix = "```html\n<body>\n<h1>Hi"
    chat_id, reply_id = "0000000000b1", "0000000000b2"
    versions = [{"content": "Earlier regenerated reply",
                 "model": "ollama::test-model", "reason": "regenerated"}]
    async with AsyncSessionLocal() as db:
        db.add(Chat(id=chat_id, title="Continue fixture",
                    model="ollama::test-model"))
        await db.flush()
        db.add_all([
            Message(chat_id=chat_id, role="user",
                    content="Make a web page"),
            Message(chat_id=chat_id, id=reply_id, role="assistant",
                    content=prefix, model="ollama::test-model",
                    feedback="up",
                    labels_json=json.dumps({"pinned": True, "tags": []}),
                    generation_json=json.dumps(
                        {"truncated": True, "versions": versions})),
        ])
        await db.commit()

    async def stream_fixture(**request):
        # The model ignores the instruction: preamble + full restart.
        builder = ResponseEventBuilder(
            "ollama", request["model_id"], request["message_id"])
        yield builder.message_start()
        for event in builder.text_delta(
                "Here is the full code:\n```html\n<body>\n"
                "<h1>Hi</h1>\n</body>\n</html>\n```"):
            yield event
        yield builder.text_end()
        yield builder.message_end()

    monkeypatch.setattr(llm, "stream_response_events", stream_fixture)
    resp = await auth_client.post("/api/chat/stream", json={
        "chat_id": chat_id, "model": "ollama::test-model",
        "messages": [{"role": "user", "content": "Make a web page"}],
        "regenerate": True, "replace_response_id": reply_id,
        "resume_prefix": prefix,
    })
    assert resp.status_code == 200, resp.text
    assert "[DONE]" in resp.text
    saved = (await auth_client.get(f"/api/chats/{chat_id}")).json()
    assert [m["role"] for m in saved["messages"]] == ["user", "assistant"]
    reply = saved["messages"][-1]
    assert reply["id"] == reply_id
    assert reply["content"] == (
        "```html\n<body>\n<h1>Hi</h1>\n</body>\n</html>\n```")
    assert reply["content"].count("```") == 2
    assert reply["feedback"] == "up"
    assert reply["labels"]["pinned"] is True
    assert reply["generation"]["versions"] == versions
