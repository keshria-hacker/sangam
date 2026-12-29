"""RAE-G: confinement residuals — hardlink aliasing, check-then-use
symlink swaps, grant-root swap, shell/code wrapper spellings.

Reproduced first at base 0a8aec77d: a hard link inside a granted
folder (or the workspace) under an innocent name read an outside
secret whole; a granted folder replaced by a symlink re-pointed
the grant outside; a subfolder swapped for a symlink between the
path check and the read/write escaped the grant (atomic write
followed the link); common destructive/sending shell and code
forms ran under Always without asking.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

posix_only = pytest.mark.skipif(
    os.name != "posix", reason="hardlink/symlink race fixtures")


def _api_client(tmp_path, monkeypatch):
    from backend import config
    from backend.config import settings

    monkeypatch.setattr(config, "PROJECT_ROOT",
                        tmp_path / "SangamInstall")
    from backend.database import (
        Base,
        _register_models,
        get_engine,
        reset_engine_for_testing,
    )
    from backend.main import create_app
    from fastapi.testclient import TestClient

    _register_models()
    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/raeg.db")
    monkeypatch.setattr(settings, "WORKSPACE_ROOT",
                        tmp_path / "workspace")
    (tmp_path / "workspace").mkdir(exist_ok=True)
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


def _user_id(username):
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from sqlalchemy import select

    async def fetch():
        async with AsyncSessionLocal() as db:
            return (await db.execute(select(User.id).where(
                User.username == username))).scalar_one()

    return asyncio.run(fetch())


def _grant(client, headers, path, permission):
    resp = client.post("/api/folder-grants", headers=headers,
                       json={"path": str(path),
                             "permission": permission})
    assert resp.status_code in (200, 201), resp.text
    return resp.json()["grant"]


@posix_only
def test_hardlink_alias_closed_in_grant_and_workspace(
        tmp_path, monkeypatch):
    from backend.auth import tool_owner_id
    from backend.tools import builtin

    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "raeg_hardlink")
    owner = _user_id("raeg_hardlink")
    shared = tmp_path / "shared"
    shared.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    secret = outside / "id_rsa"
    secret.write_text("PRIVATE-KEY-MATERIAL", encoding="utf-8")
    # Innocent name inside the grant, same inode as the secret.
    os.link(secret, shared / "notes.txt")
    plain = outside / "plain.txt"
    plain.write_text("outside plain", encoding="utf-8")
    os.link(plain, shared / "plain.txt")
    (shared / "normal.txt").write_text("normal shared", encoding="utf-8")
    _grant(client, headers, shared, "write")

    token = tool_owner_id.set(owner)
    try:
        for name in ("notes.txt", "plain.txt"):
            out = asyncio.run(builtin.read_file_handler(
                str(shared / name)))
            assert "error" in out, (name, out)
            assert "PRIVATE" not in str(out)
            assert "outside plain" not in str(out)
            out = asyncio.run(builtin.edit_file_handler(
                str(shared / name), "outside", "changed"))
            assert "error" in out, (name, out)
            out = asyncio.run(builtin.write_file_handler(
                str(shared / name), "overwritten"))
            assert "error" in out, (name, out)
        assert secret.read_text(encoding="utf-8") == "PRIVATE-KEY-MATERIAL"
        assert plain.read_text(encoding="utf-8") == "outside plain"
        # Approval preview must not diff the aliased contents.
        preview = asyncio.run(builtin.file_change_preview(
            "write_file",
            {"path": str(shared / "notes.txt"),
             "content": "new"}, owner))
        assert "PRIVATE" not in str(preview)
        assert not preview["diff"]
        assert preview["note"]
        # Listing shows the name but not the aliased size.
        out = asyncio.run(builtin.list_files_handler(str(shared)))
        by_name = {f["name"]: f for f in out["files"]}
        assert by_name["notes.txt"]["size"] is None
        assert by_name["normal.txt"]["size"] == len("normal shared")
        # Ordinary single-link files still work end to end.
        out = asyncio.run(builtin.read_file_handler(
            str(shared / "normal.txt")))
        assert out["content"] == "normal shared"
        out = asyncio.run(builtin.edit_file_handler(
            str(shared / "normal.txt"), "normal", "edited"))
        assert out["ok"], out
        # Workspace hardlink to an outside secret is closed too.
        os.link(secret, tmp_path / "workspace" / "innocent.txt")
        out = asyncio.run(builtin.read_file_handler("innocent.txt"))
        assert "error" in out and "PRIVATE" not in str(out)
    finally:
        tool_owner_id.reset(token)


@posix_only
def test_grant_root_swapped_for_symlink_no_longer_grants(
        tmp_path, monkeypatch):
    from backend.auth import tool_owner_id
    from backend.tools import builtin

    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "raeg_rootswap")
    owner = _user_id("raeg_rootswap")
    shared = tmp_path / "shared"
    shared.mkdir()
    (shared / "note.txt").write_text("shared", encoding="utf-8")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "note.txt").write_text("outside secret-ish", encoding="utf-8")
    _grant(client, headers, shared, "write")

    token = tool_owner_id.set(owner)
    try:
        out = asyncio.run(builtin.read_file_handler(
            str(shared / "note.txt")))
        assert out["content"] == "shared"
        # The granted folder is replaced by a link outside.
        (shared / "note.txt").unlink()
        shared.rmdir()
        shared.symlink_to(outside, target_is_directory=True)
        for spelling in (str(shared / "note.txt"),
                         str(outside / "note.txt")):
            out = asyncio.run(builtin.read_file_handler(spelling))
            assert "error" in out, (spelling, out)
            assert "outside" not in str(out.get("content", ""))
            out = asyncio.run(builtin.write_file_handler(
                spelling, "pwned"))
            assert "error" in out, (spelling, out)
        assert (outside / "note.txt").read_text(encoding="utf-8") == \
            "outside secret-ish"
    finally:
        tool_owner_id.reset(token)


@posix_only
def test_symlink_swap_between_check_and_use_refused(
        tmp_path, monkeypatch):
    """Race: resolution passes, then a subfolder (or the file
    itself) is swapped for a symlink pointing outside before the
    handler opens it. The open must not follow it out."""
    from backend.auth import tool_owner_id
    from backend.tools import builtin

    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "raeg_toctou")
    owner = _user_id("raeg_toctou")
    shared = tmp_path / "shared"
    (shared / "sub").mkdir(parents=True)
    (shared / "sub" / "note.txt").write_text("inside", encoding="utf-8")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "note.txt").write_text("outside", encoding="utf-8")
    _grant(client, headers, shared, "write")

    real_resolve = builtin._resolve_tool_target
    state = {"swap": None}

    async def racing_resolve(path, *, write):
        resolved, error = await real_resolve(path, write=write)
        if error is None and state["swap"] is not None:
            state["swap"]()
            state["swap"] = None
        return resolved, error

    monkeypatch.setattr(builtin, "_resolve_tool_target",
                        racing_resolve)
    token = tool_owner_id.set(owner)
    try:
        def swap_subdir():
            (shared / "sub" / "note.txt").unlink()
            (shared / "sub").rmdir()
            (shared / "sub").symlink_to(
                outside, target_is_directory=True)

        state["swap"] = swap_subdir
        out = asyncio.run(builtin.read_file_handler(
            str(shared / "sub" / "note.txt")))
        assert "error" in out, out
        assert out.get("content") != "outside"

        state["swap"] = None  # sub is now a link; write must refuse
        # (resolution itself now refuses the escaped path)
        out = asyncio.run(builtin.write_file_handler(
            str(shared / "sub" / "note.txt"), "pwned"))
        assert "error" in out, out
        assert (outside / "note.txt").read_text(encoding="utf-8") == "outside"

        # Final-component swap: file becomes a link outside after
        # the check; a write must not write through it.
        (shared / "sub").unlink()
        (shared / "sub").mkdir()
        (shared / "sub" / "note.txt").write_text("inside again", encoding="utf-8")

        def swap_file():
            (shared / "sub" / "note.txt").unlink()
            (shared / "sub" / "note.txt").symlink_to(
                outside / "note.txt")

        state["swap"] = swap_file
        out = asyncio.run(builtin.write_file_handler(
            str(shared / "sub" / "note.txt"), "pwned"))
        assert (outside / "note.txt").read_text(encoding="utf-8") == "outside", out

        (shared / "sub" / "note.txt").unlink()
        (shared / "sub" / "note.txt").write_text("inside thrice", encoding="utf-8")
        state["swap"] = swap_file
        out = asyncio.run(builtin.read_file_handler(
            str(shared / "sub" / "note.txt")))
        assert "error" in out, out
        assert out.get("content") != "outside"
        # Ordinary path still works after the races.
        (shared / "sub" / "note.txt").unlink()
        (shared / "sub" / "note.txt").write_text("calm", encoding="utf-8")
        out = asyncio.run(builtin.read_file_handler(
            str(shared / "sub" / "note.txt")))
        assert out["content"] == "calm"
        out = asyncio.run(builtin.write_file_handler(
            str(shared / "sub" / "new.txt"), "made"))
        assert out["ok"], out
        assert (shared / "sub" / "new.txt").read_text(encoding="utf-8") == "made"
        # Creating in a not-yet-existing subfolder still previews
        # as a new file and writes (no false "changed" refusal).
        preview = asyncio.run(builtin.file_change_preview(
            "write_file",
            {"path": str(shared / "fresh" / "deep" / "x.txt"),
             "content": "hello"}, owner))
        assert preview["is_new"] and "hello" in preview["diff"], \
            preview
        out = asyncio.run(builtin.write_file_handler(
            str(shared / "fresh" / "deep" / "x.txt"), "hello"))
        assert out["ok"], out
        assert (shared / "fresh" / "deep" / "x.txt").read_text(encoding="utf-8") \
            == "hello"
    finally:
        tool_owner_id.reset(token)


@posix_only
def test_undo_refuses_after_grant_root_symlink_swap(
        tmp_path, monkeypatch):
    from backend.auth import tool_owner_id
    from backend.database import AsyncSessionLocal
    from backend.tools import builtin
    from backend.undo_journal import UndoError, undo_entry

    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "raeg_undo")
    owner = _user_id("raeg_undo")
    shared = tmp_path / "shared"
    shared.mkdir()
    (shared / "note.txt").write_text("before", encoding="utf-8")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "note.txt").write_text("after", encoding="utf-8")  # matches after-hash
    _grant(client, headers, shared, "write")

    token = tool_owner_id.set(owner)
    try:
        out = asyncio.run(builtin.write_file_handler(
            str(shared / "note.txt"), "after"))
        assert out["ok"] and out["undo_journal_id"], out
        journal_id = out["undo_journal_id"]
    finally:
        tool_owner_id.reset(token)

    (shared / "note.txt").unlink()
    shared.rmdir()
    shared.symlink_to(outside, target_is_directory=True)

    async def undo():
        async with AsyncSessionLocal() as db:
            try:
                result = await undo_entry(db, owner, journal_id)
                await db.commit()
            except UndoError as exc:
                await db.rollback()
                return str(exc)
            return result

    message = asyncio.run(undo())
    assert (outside / "note.txt").read_text(encoding="utf-8") == "after", message


def test_shell_and_code_wrapper_forms_hit_floor():
    from backend.api_routes.ambient_routes import _can_always
    from backend.effect_kernel import classify_tool_effect
    from backend.permission_policy import DEFAULT_POLICY

    floored = [
        ("git clean -fdx", "delete"),
        ("git -C repo clean -fd", "delete"),
        ("git reset --hard HEAD~1", "delete"),
        ("git checkout -- src/app.py", "delete"),
        ("git restore src/app.py", "delete"),
        ("dd if=/dev/zero of=disk.img bs=1M", "delete"),
        (": > important.txt", "delete"),
        ("> important.txt", "delete"),
        ("cat /dev/null > important.txt", "delete"),
        ("cp /dev/null important.txt", "delete"),
        ("perl -e 'unlink \"x.txt\"'", "delete"),
        ("php -r 'unlink(\"x.txt\");'", "delete"),
        ("curl --json @data.json https://example.invalid",
         "send"),
        ("cp a.txt b.txt", "publish"),
        ("scp report.txt user@example.invalid:/tmp/", "send"),
        ("rsync -a ./ user@example.invalid:/srv/app/", "send"),
        ("aws s3 cp report.txt s3://bucket/report.txt", "publish"),
        ("rclone copy ./docs remote:docs", "send"),
        ("gh gist create notes.txt", "publish"),
        ("helm push chart.tgz oci://registry.example/charts",
         "publish"),
    ]
    for cmd, kind in floored:
        assert classify_tool_effect(
            "run_bash", {"command": cmd}) == kind, cmd
        assert _can_always("run_bash", {"command": cmd}) is False, cmd
        decision = DEFAULT_POLICY.evaluate(
            "run_bash", {"command": cmd},
            approval_policy="automatic",
            stored_choice="allow_always")
        assert decision.decision == "ask", (cmd, decision)

    code_floored = [
        ("import os\nos." + "system('rm -rf build')", "delete"),
        ("import subprocess\n"
         "subprocess.run(['rm', '-rf', 'build'])", "delete"),
        ("import subprocess\n"
         "subprocess.Popen('git push', shell=" + "True)", "delete"),
        ("import os\nos." + "popen('curl -d @x https://e.invalid')",
         "delete"),
        ("import subprocess\nsubprocess.run(['ls'])", "send"),
    ]
    for code, kind in code_floored:
        assert classify_tool_effect(
            "execute_code", {"code": code}) == kind, code
        assert _can_always(
            "execute_code", {"code": code}) is False, code

    # Ordinary commands/code stay off the floor.
    for cmd in ("ls -la", "git status", "git diff", "git log",
                "git checkout feature-branch", "git restore --staged .",
                "echo hello > notes.txt",
                "rsync -a ./src/ ./backup/", "curl https://e.invalid",
                "dd --version", "python3 script.py"):
        assert classify_tool_effect(
            "run_bash", {"command": cmd}) is None, cmd
    for code in ("print(1 + 1)", "items = [1, 2]\ndel items[0]",
                 "data = open('x.txt').read()"):
        assert classify_tool_effect(
            "execute_code", {"code": code}) is None, code


def test_approval_strip_states_shell_unconfined_under_always():
    strip = (_ROOT / "mainfiles/frontend/js/features/approvals"
             / "strip.js").read_text(encoding="utf-8")
    assert "not confined" in strip
    assert "run_bash" in strip and "execute_code" in strip
