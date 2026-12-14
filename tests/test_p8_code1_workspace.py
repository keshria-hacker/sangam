"""P8-CODE-1: typed git, explorer, modes, isolation pin, review gate,
commit/PR helpers, monorepo scopes. Real git repos in tmp dirs."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mainfiles"))

from backend import code_workspace as cw  # noqa: E402


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True,
                   capture_output=True, text=True)


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    _git(tmp_path, "init", "-b", "main")
    _git(tmp_path, "config", "user.email", "t@example.com")
    _git(tmp_path, "config", "user.name", "Test")
    (tmp_path / "app.py").write_text("print('hi')\n", encoding="utf-8")
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "package.json").write_text('{"name":"pkg"}', encoding="utf-8")
    (tmp_path / "pkg" / "index.js").write_text("export {}\n", encoding="utf-8")
    (tmp_path / ".env").write_text("SECRET=1\n", encoding="utf-8")
    _git(tmp_path, "add", "app.py", "pkg")
    _git(tmp_path, "commit", "-m", "init")
    return tmp_path


def test_typed_git_status_diff_log(repo):
    (repo / "app.py").write_text("print('bye')\n", encoding="utf-8")
    (repo / "new.txt").write_text("hello\n", encoding="utf-8")
    status = cw.git_status(repo)
    assert status["branch"] == "main" and not status["clean"]
    states = {f["path"]: f["state"] for f in status["files"]}
    assert states["app.py"] == "modified"
    assert states["new.txt"] == "untracked"
    diff = cw.git_diff(repo, path="app.py")
    assert "-print('hi')" in diff["diff"] and "+print('bye')" in diff["diff"]
    untracked = cw.git_diff(repo, path="new.txt")
    assert "+hello" in untracked["diff"]
    log = cw.git_log(repo)
    assert log["commits"][0]["subject"] == "init"
    scoped = cw.git_status(repo, scope="pkg")
    assert scoped["clean"]


def test_explorer_preview_and_secret_guard(repo):
    tree = cw.workspace_tree(repo)
    paths = {e["path"] for e in tree["entries"]}
    assert "app.py" in paths and ".env" in paths
    env = next(e for e in tree["entries"] if e["path"] == ".env")
    assert env["secret"] is True
    with pytest.raises(cw.WorkspaceError):
        cw.file_preview(repo, ".env")
    with pytest.raises(cw.WorkspaceError):
        cw.file_preview(repo, "../outside.txt")
    preview = cw.file_preview(repo, "app.py")
    assert "print" in preview["content"] and not preview["binary"]


def test_review_gate_blocks_secret_and_scope(repo):
    (repo / "leak.py").write_text("api_key = 'abcdefghijklmnop1234'\n", encoding="utf-8")
    gate = cw.review_gate(repo)
    assert gate["status"] == "failed"
    assert any(f["kind"] == "secret" for f in gate["findings"])
    (repo / "leak.py").unlink()
    (repo / "app.py").write_text("print('x')\n", encoding="utf-8")
    gate = cw.review_gate(repo, scope="pkg")
    assert gate["status"] == "failed"
    assert any(f["kind"] == "out-of-scope" for f in gate["findings"])
    assert cw.review_gate(repo)["status"] == "passed"


def test_commit_draft_and_explicit_commit(repo):
    (repo / "app.py").write_text("print('v2')\n", encoding="utf-8")
    (repo / "other.txt").write_text("not committed\n", encoding="utf-8")
    draft = cw.commit_draft(repo)
    assert not draft["empty"] and "app.py" in draft["message"]
    with pytest.raises(cw.WorkspaceError):
        cw.commit_paths(repo, "x", [])
    with pytest.raises(cw.WorkspaceError):
        cw.commit_paths(repo, "x", [".env"])
    done = cw.commit_paths(repo, "feat: v2", ["app.py"])
    assert done["committed"] and done["sha"]
    remaining = {f["path"] for f in cw.git_status(repo)["files"]}
    assert "app.py" not in remaining and "other.txt" in remaining


def test_pr_draft_needs_branch(repo):
    draft = cw.pr_draft(repo, base="main")
    assert draft["empty"]  # on main: honest refusal, no fake PR
    _git(repo, "checkout", "-b", "sangam/task-1")
    (repo / "app.py").write_text("print('v3')\n", encoding="utf-8")
    _git(repo, "commit", "-am", "feat: v3")
    draft = cw.pr_draft(repo, base="main")
    assert not draft["empty"] and draft["title"] == "feat: v3"
    assert "app.py" in draft["body"]


def test_monorepo_scopes(repo):
    (repo / "package.json").write_text('{"workspaces":["pkg"]}', encoding="utf-8")
    scopes = cw.discover_scopes(repo)
    assert any(s["path"] == "pkg" for s in scopes["scopes"])


def test_permission_modes_and_plan_tools():
    from backend.code_agent import CODE_AGENT_TOOLS, PERMISSION_MODES, PLAN_MODE_TOOLS
    # P8-CODE-2 added accept-edits + auto classifier modes.
    assert PERMISSION_MODES == ("ask", "plan", "accept-edits", "auto", "bypass")
    assert not {"write_file", "edit_file", "run_bash", "execute_code",
                "git_commit"} & set(PLAN_MODE_TOOLS)
    assert {"git_status", "git_diff", "git_log", "git_commit"} <= set(CODE_AGENT_TOOLS)


def test_git_tools_registered_with_tiers():
    from backend.permission_policy import PERMISSION_MATRIX
    from backend.tools import registry
    names = {t.name for t in registry.list_tools()} if hasattr(
        registry, "list_tools") else set()
    if not names:  # registry shape fallback: matrix is the drift pin
        names = set(PERMISSION_MATRIX)
    for tool in ("git_status", "git_diff", "git_log"):
        assert PERMISSION_MATRIX[tool] == "allow"
    assert PERMISSION_MATRIX["git_commit"] == "ask"


def test_tool_root_override_pins_tools(tmp_path):
    from backend.tools.builtin import _get_workspace_root, tool_root_override
    token = tool_root_override.set(str(tmp_path))
    try:
        assert _get_workspace_root() == tmp_path.resolve()
    finally:
        tool_root_override.reset(token)
