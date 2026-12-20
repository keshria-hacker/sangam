"""P51-E: chat approval bypass + tool-event secret scrub + shell identity.

Defects found by audit (not by failing tests):
1. run_bash/execute_code/git_commit are ask-tier in the permission matrix but were absent
   from CHAT_APPROVAL_TOOLS, so in chat they ran live with no Allow.
   A shell command can delete/publish/spend/send, bypassing every
   delete/publish/spend gate (and undo — none is journalled).
2. TOOL_START/DELTA events carried raw tool arguments into the SSE
   stream and the saved reply's tool evidence; TOOL_RESULT carried
   raw content/data. A secret in a command or echoed in output was
   persisted verbatim in chat history.
3. desktop backend_ready() accepted any HTTP 200, so a foreign app
   on the port looked like Sangam to the shell/second launch.
"""
from __future__ import annotations

import io
import json

from backend.providers import (
    CHAT_APPROVAL_TOOLS,
    _event_arguments,
    _event_data,
    _event_text,
)
from desktop.shell import backend_ready


def test_shell_code_git_tools_wait_for_allow_in_chat():
    # No undo for these; a shell command can delete/publish/spend/
    # send, bypassing every other gate.
    for name in ("run_bash", "execute_code", "git_commit"):
        assert name in CHAT_APPROVAL_TOOLS, name


def test_no_email_send_tool_and_undoable_writes_stay_live():
    # No email-send tool exists (drafts never send); file writes
    # are workspace-confined + journalled, so they stay live.
    assert not any("send" in name and "email" in name
                   for name in CHAT_APPROVAL_TOOLS)
    assert "write_file" not in CHAT_APPROVAL_TOOLS


def test_delete_publish_spend_gates_still_present():
    for name in ("delete_note", "delete_artifact", "publish_artifact",
                 "generate_image", "set_automation_enabled",
                 "set_workflow_enabled", "delegate_to_agent"):
        assert name in CHAT_APPROVAL_TOOLS, name


def test_event_arguments_scrub_secrets():
    args = _event_arguments({
        "command": "curl -H 'Authorization: Bearer abcdefgh12345678' "
                   "--token=supersecretvalue https://x.test",
        "api_key": "sk-live-1234567890abcdef",
        "path": "notes.txt",
    })
    text = json.dumps(args)
    assert "supersecretvalue" not in text
    assert "abcdefgh12345678" not in text
    assert "sk-live-1234567890abcdef" not in text
    assert args["path"] == "notes.txt"


def test_event_arguments_bounded():
    args = _event_arguments({"content": "x" * 200_000})
    assert len(json.dumps(args)) < 5_000


def test_event_text_scrubs_secret_shapes_keeps_prose():
    out = _event_text("key is nvapi-abcdefghijklmnopqrstuvwxyz0123456789 done")
    assert "nvapi-abcdefghijklmnopqrstuvwxyz" not in out
    assert _event_text("hello world, 2 + 2 = 4") == "hello world, 2 + 2 = 4"
    assert _event_text(None) is None
    assert _event_text("") == ""


def test_event_data_scrubs_secret_keys_keeps_ui_values():
    data = _event_data({
        "media_id": "img-123",
        "api_key": "whatever-secret",
        "rows": [{"label": "a", "value": 3}],
        "note": "token=abcdefgh12345678",
    })
    assert data["media_id"] == "img-123"
    assert data["api_key"] == "[redacted]"
    assert data["rows"] == [{"label": "a", "value": 3}]
    assert "abcdefgh12345678" not in data["note"]


class _Resp(io.BytesIO):
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _ready_with(monkeypatch, payload: bytes) -> bool:
    monkeypatch.setattr(
        "desktop.shell.urllib.request.urlopen",
        lambda url, timeout=None: _Resp(payload))
    return backend_ready(8001)


def test_backend_ready_requires_sangam_shape(monkeypatch):
    assert _ready_with(monkeypatch, json.dumps(
        {"registration_open": True, "authenticated": False}).encode())
    # A foreign app's 200 is not Sangam.
    assert not _ready_with(monkeypatch, b"<html>hello</html>")
    assert not _ready_with(monkeypatch, json.dumps(
        {"status": "ok"}).encode())
    assert not _ready_with(monkeypatch, json.dumps(
        {"registration_open": "yes", "authenticated": False}).encode())


def test_sqlite_parent_dir_created_for_fresh_data_folder(tmp_path):
    from backend.database import _ensure_sqlite_parent_dir

    db = tmp_path / "SangamData" / "history" / "sangam.db"
    _ensure_sqlite_parent_dir(f"sqlite+aiosqlite:///{db}")
    assert db.parent.is_dir()
    # In-memory / non-sqlite URLs are untouched, never raise.
    _ensure_sqlite_parent_dir("sqlite+aiosqlite://")
    _ensure_sqlite_parent_dir("postgresql+asyncpg://u:p@host/db")


def test_spec_collects_tiktoken_plugin_and_onnxruntime():
    # Frozen first-open: without tiktoken_ext the bundle logged
    # "Unknown encoding cl100k_base" per chat turn.
    from pathlib import Path

    spec = (Path(__file__).resolve().parent.parent
            / "desktop" / "Sangam.spec").read_text(encoding="utf-8")
    assert '"tiktoken_ext"' in spec
    assert '"onnxruntime"' in spec
