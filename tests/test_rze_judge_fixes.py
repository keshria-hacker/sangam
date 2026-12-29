"""RZ-E: independent-judge fixes A1-A8 (+ undo-after-revoke).

Each test pins a bypass/honesty defect the judge found in the
Round Z folder-grant work: spelling/wrapper escapes of the
never-Always floor, accept-edits/auto downgrading grant writes,
the promised-but-undelivered diff preview, list_files symlink
escape, secret-file diff leak, install-subfolder grants,
Always/voice judging the tool name instead of the actual call,
and grant_out/docs drift.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


# ---------------------------------------------------------------- A1
def test_a1_spelling_and_wrapper_bypasses_hit_floor(tmp_path):
    from backend.effect_kernel import classify_tool_effect

    ws = tmp_path / "ws"
    ws.mkdir()
    outside = str(tmp_path / "shared" / "f.txt")
    for args in (
        {"path": outside},
        {"Path": outside},
        {"path_": outside},
        {"PATH": outside},
        {"arguments": {"path": outside}},
        {"input": {"Path": outside}},
        {"arguments": json.dumps({"path": outside})},
        {"params": {"path_": outside}},
    ):
        assert classify_tool_effect(
            "write_file", args, workspace_root=str(ws)) == "write", args
        assert classify_tool_effect(
            "edit_file", args, workspace_root=str(ws)) == "write", args
    # Workspace writes in any spelling stay off the floor.
    assert classify_tool_effect(
        "write_file", {"Path": "notes.txt"},
        workspace_root=str(ws)) is None
    assert classify_tool_effect(
        "write_file", {"arguments": {"path": str(ws / "n.txt")}},
        workspace_root=str(ws)) is None
    # Missing/unreadable path on a real call fails closed (asks).
    for args in ({}, {"content": "x"}, {"path": ""}, {"path": 42},
                 {"path": None}, {"arguments": {"content": "x"}},
                 "junk", 42):
        assert classify_tool_effect(
            "write_file", args, workspace_root=str(ws)) == "write", args
    # No-args general question (permissions screen) unchanged.
    assert classify_tool_effect("write_file") is None
    # Relative escape / symlinked-dir escape out of the workspace.
    assert classify_tool_effect(
        "write_file", {"path": "../shared/f.txt"},
        workspace_root=str(ws)) == "write"
    shared = tmp_path / "shared"
    shared.mkdir()
    (ws / "link").symlink_to(shared, target_is_directory=True)
    assert classify_tool_effect(
        "write_file", {"path": "link/f.txt"},
        workspace_root=str(ws)) == "write"
    # Windows shapes are outside a POSIX workspace.
    for path in (r"C:\Users\me\Documents\f.txt",
                 r"\\server\share\f.txt", r"\Users\me\f.txt",
                 "C:relative.txt", "~/Documents/f.txt"):
        assert classify_tool_effect(
            "write_file", {"path": path},
            workspace_root=str(ws)) == "write", path


def test_a1_run_bash_command_spellings_hit_delete_floor():
    from backend.effect_kernel import classify_tool_effect

    for args in (
        {"command": "rm -rf build"},
        {"Command": "rm -rf build"},
        {"command_": "rm -rf build"},
        {"arguments": {"command": "rm -rf build"}},
        {"arguments": json.dumps({"Command": "find . -delete"})},
    ):
        assert classify_tool_effect("run_bash", args) == "delete", args
    assert classify_tool_effect(
        "run_bash", {"command": "ls"}) is None
    assert classify_tool_effect(
        "run_bash", {"Command": "ls"}) is None


# ---------------------------------------------------------------- A2
def test_a2_accept_edits_auto_never_downgrade_grant_writes(tmp_path):
    from backend import code_depth as cd

    for mode in ("accept-edits", "auto"):
        for path in (r"C:\Users\me\Documents\f.txt",
                     r"\\server\share\f.txt",
                     r"\Users\me\f.txt",
                     "/home/me/Documents/f.txt",
                     "~/Documents/f.txt"):
            out = cd.classify_approval(
                mode, "write_file", {"path": path, "content": "x"})
            assert out["decision"] == "ask", (mode, path, out)
        # Spelling/wrapper shapes ask too.
        out = cd.classify_approval(
            mode, "edit_file",
            {"arguments": {"path": r"C:\Users\me\f.txt"}})
        assert out["decision"] == "ask", out
        # Ordinary relative workspace edit still auto-approves.
        out = cd.classify_approval(
            mode, "edit_file", {"path": "src/app.py"})
        assert out["decision"] == "allow", out
    # auto + shell delete floor (find -delete matched the safe list).
    for cmd in ("find . -delete", "find build -exec rm {} +"):
        out = cd.classify_approval("auto", "run_bash", {"command": cmd})
        assert out["decision"] == "ask", (cmd, out)
    out = cd.classify_approval(
        "auto", "run_bash", {"Command": "rm -rf build"})
    assert out["decision"] == "ask", out
    # Relative path through a symlinked dir out of the workspace.
    ws = tmp_path / "ws"
    shared = tmp_path / "shared"
    ws.mkdir()
    shared.mkdir()
    (ws / "link").symlink_to(shared, target_is_directory=True)
    out = cd.classify_approval(
        "accept-edits", "write_file", {"path": "link/f.txt"},
        workspace_root=str(ws))
    assert out["decision"] == "ask", out


# ---------------------------------------------------------------- A4
def test_a4_list_files_glob_cannot_escape_symlinked_dir(
        tmp_path, monkeypatch):
    from backend.config import settings
    from backend.tools import builtin

    ws = tmp_path / "ws"
    outside = tmp_path / "outside"
    ws.mkdir()
    outside.mkdir()
    (outside / "secret-name.txt").write_text("hidden", encoding="utf-8")
    (ws / "mine.txt").write_text("mine", encoding="utf-8")
    (ws / "link").symlink_to(outside, target_is_directory=True)
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", ws)

    for pattern in ("link/*", "link/**/*.txt", "**/*", "*"):
        out = asyncio.run(builtin.list_files_handler(".", pattern))
        names = [f["name"] for f in out.get("files", [])]
        assert not any("secret-name" in n for n in names), (pattern, out)
        assert not any(
            f.get("size") == len("hidden") for f in out.get("files", []))
    out = asyncio.run(builtin.list_files_handler(".", "*"))
    assert "mine.txt" in [f["name"] for f in out["files"]]


# ---------------------------------------------------------------- A5
def test_a5_secret_write_edit_leak_no_diff_and_say_no_undo(
        tmp_path, monkeypatch):
    from backend.config import settings
    from backend.tools import builtin

    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / ".env").write_text("OLDSECRETVALUE=1\n", encoding="utf-8")
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", ws)

    out = asyncio.run(builtin.write_file_handler(
        ".env", "NEWSECRETVALUE=2\n"))
    assert out["ok"], out
    assert "OLDSECRETVALUE" not in json.dumps(out)
    assert "NEWSECRETVALUE" not in json.dumps(out)
    assert not out.get("diff")
    assert "undo" in (out.get("note") or "").lower()
    assert "undo_journal_id" not in out

    out = asyncio.run(builtin.edit_file_handler(
        ".env", "NEWSECRETVALUE=2", "THIRDSECRET=3"))
    assert out["ok"], out
    assert "SECRET" not in json.dumps(out)
    assert not out.get("diff")
    assert "undo" in (out.get("note") or "").lower()


# ---------------------------------------------------------------- A3
def test_a3_file_change_preview_real_before_after(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.tools import builtin

    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "note.txt").write_text("old line\nkeep\n", encoding="utf-8")
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", ws)

    change = asyncio.run(builtin.file_change_preview(
        "write_file", {"path": "note.txt", "content": "new line\nkeep\n"},
        owner_id=None))
    assert change["path"].endswith("note.txt")
    assert change["folder"] == str(ws.resolve())
    assert change["mode"] == "workspace"
    assert change["is_new"] is False
    assert change["truncated"] is False
    assert "-old line" in change["diff"]
    assert "+new line" in change["diff"]
    assert change["outside_workspace"] is False

    change = asyncio.run(builtin.file_change_preview(
        "write_file", {"Path": "fresh.txt", "content": "hello\n"},
        owner_id=None))
    assert change["is_new"] is True
    assert "+hello" in change["diff"]

    change = asyncio.run(builtin.file_change_preview(
        "edit_file",
        {"path": "note.txt", "old_text": "old line",
         "new_text": "edited line"},
        owner_id=None))
    assert "-old line" in change["diff"]
    assert "+edited line" in change["diff"]

    # Secret target: no contents in the preview, plain undo words.
    (ws / ".env").write_text("OLDSECRETVALUE=1\n", encoding="utf-8")
    change = asyncio.run(builtin.file_change_preview(
        "write_file", {"path": ".env", "content": "NEWSECRET=2\n"},
        owner_id=None))
    assert not change["diff"]
    assert "SECRET" not in json.dumps(change)
    assert "undo" in change["note"].lower()

    # Outside any grant: preview says so plainly, invents no diff.
    change = asyncio.run(builtin.file_change_preview(
        "write_file",
        {"path": str(tmp_path / "elsewhere" / "f.txt"),
         "content": "x"},
        owner_id=None))
    assert not change["diff"]
    assert change["note"]
    assert change["outside_workspace"] is True

    # Bounded diff.
    big = "\n".join(f"line {i}" for i in range(5000)) + "\n"
    (ws / "big.txt").write_text(big, encoding="utf-8")
    change = asyncio.run(builtin.file_change_preview(
        "write_file", {"path": "big.txt", "content": "tiny\n"},
        owner_id=None))
    assert len(change["diff"]) <= 8000
    assert change["truncated"] is True

    assert asyncio.run(builtin.file_change_preview(
        "read_file", {"path": "note.txt"}, owner_id=None)) is None


def test_a3_tray_and_inbox_carry_file_change():
    from backend.agent_runtime.approval import AsyncApprovalChannel
    from backend.code_agent import AgentStep
    from backend.hooks import record_approval_row
    from backend.run_history import step_to_dict

    change = {"path": "/shared/f.txt", "folder": "/shared",
              "mode": "read_write", "diff": "-a\n+b",
              "is_new": False, "truncated": False,
              "outside_workspace": True}
    channel = AsyncApprovalChannel()
    item = channel.defer("", "write_file",
                         args={"path": "/shared/f.txt", "content": "b"},
                         owner_id="u1", file_change=change)
    assert item.to_dict()["file_change"] == change

    step = AgentStep(kind="approval_needed", content="x",
                     tool_name="write_file",
                     tool_args={"path": "/shared/f.txt"},
                     approval_id="appr-1", file_change=change)
    assert step_to_dict(step)["file_change"] == change

    added = []

    class FakeDb:
        def add(self, row):
            added.append(row)

        async def commit(self):
            pass

        async def rollback(self):
            pass

    ok = asyncio.run(record_approval_row(
        FakeDb(), "appr-2", "write_file",
        {"path": "/shared/f.txt", "content": "b"},
        run_id="run-1", file_change=change))
    assert ok and added
    summary = json.loads(added[0].args_json)
    assert summary["file_change"] == change
    assert summary["floor_kind"] == "write"
    # Argument values still never stored (field names only).
    assert "content" not in summary
    assert summary["fields"] == ["content", "path"]


# ---------------------------------------------------------------- A6
def test_a6_install_subfolder_cannot_be_granted(tmp_path, monkeypatch):
    from backend import config
    from backend.folder_grants import FolderGrantError, validate_grant_path

    install = tmp_path / "SangamInstall"
    (install / "mainfiles").mkdir(parents=True)
    monkeypatch.setattr(config, "PROJECT_ROOT", install)
    monkeypatch.setattr(config, "DATA_HOME", tmp_path / "data")
    for bad in (install, install / "mainfiles"):
        try:
            validate_grant_path(str(bad))
        except FolderGrantError as exc:
            assert "installed" in str(exc), exc
        else:
            raise AssertionError(f"accepted {bad}")


# ---------------------------------------------------------------- A7
def test_a7_can_always_and_voice_judge_actual_args(tmp_path, monkeypatch):
    from backend.api_routes.ambient_routes import (
        _can_always,
        _voice_sensitive,
    )
    from backend.config import settings
    from backend.voice.session import is_sensitive_approval

    ws = tmp_path / "ws"
    ws.mkdir()
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", ws)
    outside = str(tmp_path / "shared" / "f.txt")

    assert _can_always("write_file", {"path": "notes.txt"}) is True
    assert _can_always("write_file", {"path": outside}) is False
    assert _can_always("write_file", {"Path": outside}) is False
    assert _can_always(
        "write_file", {"arguments": {"path": outside}}) is False
    assert _can_always("run_bash", {"Command": "rm -rf x"}) is False
    assert _can_always(
        "write_file", None, floor_kind="write") is False
    assert _can_always("write_file", None, file_change={
        "outside_workspace": True}) is False

    assert _voice_sensitive("write_file", {"path": "notes.txt"}) is False
    assert _voice_sensitive("write_file", {"path": outside}) is True
    assert _voice_sensitive("write_file", {"Path": outside}) is True
    assert _voice_sensitive("write_file", None, file_change={
        "outside_workspace": True}) is True

    assert is_sensitive_approval(
        "write_file", json.dumps({"path": outside})) is True
    assert is_sensitive_approval(
        "write_file", json.dumps({"Path": outside})) is True
    assert is_sensitive_approval(
        "write_file",
        json.dumps({"file_change": {"outside_workspace": True}})) is True
    assert is_sensitive_approval(
        "write_file", json.dumps({"path": "notes.txt"})) is False


# ---------------------------------------------------------------- A8
def test_a8_grant_out_exists_and_ui_words(tmp_path):
    from backend.folder_grants import grant_out

    grant = SimpleNamespace(
        id="g1", path=str(tmp_path), label="x", permission="read",
        revoked_at=None, created_at=None, updated_at=None)
    assert grant_out(grant)["exists"] is True
    grant.path = str(tmp_path / "gone")
    assert grant_out(grant)["exists"] is False

    js = (_ROOT / "mainfiles/frontend/js/features/settings"
          / "folder_grants.js").read_text(encoding="utf-8")
    # Dead revoke fallback route is gone; re-add updates, words say so.
    assert "/revoke" not in js
    assert "Remove it first" not in js
    assert "updates" in js

    doc = (_ROOT / "docs/planning/ROUNDZ_FOLDER_UI.md").read_text(
        encoding="utf-8")
    assert "Assumed" not in doc
    assert '"permission": "read" | "write"' in doc
    assert "file_change" in doc
    assert "outside_workspace" in doc


# ------------------------------------------------- defer: undo/revoke
def test_undo_after_revoke_refuses_plainly(tmp_path):
    from backend.undo_journal import UndoError, _restore_file

    shared = tmp_path / "shared"
    shared.mkdir()
    target = shared / "f.txt"
    target.write_text("new text", encoding="utf-8")
    import hashlib

    payload = {
        "path": str(target), "root": str(shared), "existed": True,
        "previous_content": "old text",
        "after_sha256": hashlib.sha256(b"new text").hexdigest(),
    }
    revoked = SimpleNamespace(
        id="g1", user_id="u1", path=str(shared), label="shared",
        permission="write", revoked_at=object())

    class FakeResult:
        def scalars(self):
            return self

        def all(self):
            return [revoked]

    class FakeDb:
        async def execute(self, _stmt):
            return FakeResult()

    try:
        asyncio.run(_restore_file(FakeDb(), "u1", payload))
    except UndoError as exc:
        assert "no longer shared" in str(exc)
    else:
        raise AssertionError("undo wrote into a revoked folder")
    assert target.read_text(encoding="utf-8") == "new text"
