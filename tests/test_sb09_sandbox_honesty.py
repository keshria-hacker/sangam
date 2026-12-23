"""SAFE-0 14a sandbox honesty (SB-09).

Code tools labelled sandboxed must tell the truth; child env is
secret-scrubbed; timeouts kill the process group; output is capped
while reading; .env parity across surfaces; Run file warns plainly;
LSP containment basics; .git/config write deny + read-git
neutralisation.
"""
from __future__ import annotations

import asyncio
import os
import sys
import time

import pytest

SECRET = "sb09-secret-value-12345"


def test_scrubbed_env_is_allowlist(monkeypatch):
    from backend.child_process import scrubbed_child_env

    monkeypatch.setenv("OPENAI_API_KEY", SECRET)
    monkeypatch.setenv("SANGAM_SECRET_TOKEN", SECRET)
    monkeypatch.setenv("DATABASE_URL", f"postgres://u:{SECRET}@h/db")
    monkeypatch.setenv("HTTPS_PROXY", f"http://u:{SECRET}@h:8080")
    monkeypatch.setenv("MY_CUSTOM_THING", SECRET)
    env = scrubbed_child_env()
    assert SECRET not in env.values()
    for name in ("OPENAI_API_KEY", "SANGAM_SECRET_TOKEN",
                 "DATABASE_URL", "HTTPS_PROXY", "MY_CUSTOM_THING"):
        assert name not in env
    assert "PATH" in env  # a normal program still runs


def test_execute_code_and_bash_labels_tell_truth():
    from backend.tools.builtin import execute_code_tool, run_bash_tool

    for tool in (execute_code_tool, run_bash_tool):
        assert "NOT sandboxed" in tool.description
        assert "sandboxed environment" not in tool.description
        assert "workspace sandbox" not in tool.description


def test_execute_code_env_scrubbed_and_output_capped(
        tmp_path, monkeypatch):
    from backend.tools import builtin

    monkeypatch.setenv("OPENAI_API_KEY", SECRET)
    monkeypatch.setattr(builtin, "_get_workspace_root", lambda: tmp_path)
    result = asyncio.run(builtin.execute_code_handler(
        "import os; print(os.environ.get('OPENAI_API_KEY'))"))
    assert result["stdout"].strip() == "None"
    assert result["sandboxed"] is False
    big = asyncio.run(builtin.execute_code_handler(
        "print('x' * 100000)"))
    assert len(big["stdout"]) <= 20001
    assert big["truncated"] is True


def test_run_bash_env_scrubbed_and_output_capped(tmp_path, monkeypatch):
    from backend.tools import builtin

    monkeypatch.setenv("OPENAI_API_KEY", SECRET)
    monkeypatch.setattr(builtin, "_get_workspace_root", lambda: tmp_path)
    result = asyncio.run(builtin.run_bash_handler(
        "echo \"key=${OPENAI_API_KEY:-absent}\"; "
        "python3 -c \"print('y' * 100000)\""))
    assert "key=absent" in result["stdout"]
    assert SECRET not in result["stdout"]
    assert len(result["stdout"]) <= 20000
    assert result["truncated"] is True
    assert result["sandboxed"] is False


@pytest.mark.skipif(os.name != "posix", reason="process groups are POSIX here")
def test_timeout_kills_whole_process_group(tmp_path):
    from backend.child_process import run_capped_sync

    marker = tmp_path / "grandchild-ran"
    child = tmp_path / "child.py"
    grandchild = (
        "import time, pathlib; time.sleep(1.2); "
        f"pathlib.Path({str(marker)!r}).write_text('x')")
    child.write_text(
        "import subprocess, sys, time\n"
        f"subprocess.Popen([sys.executable, '-c', {grandchild!r}])\n"
        "time.sleep(30)\n", encoding="utf-8")
    result = run_capped_sync(
        [sys.executable, str(child)], timeout=0.5)
    assert result.timed_out is True
    time.sleep(1.8)
    assert not marker.exists(), "grandchild survived the timeout kill"


def test_run_capped_sync_caps_while_reading():
    from backend.child_process import run_capped_sync

    result = run_capped_sync(
        [sys.executable, "-c", "print('z' * 500000)"],
        timeout=20, cap_bytes=4096)
    assert len(result.stdout) == 4096
    assert result.truncated is True
    assert result.returncode == 0


def test_env_parity_across_surfaces(tmp_path):
    from backend.code_workspace import (
        WorkspaceError,
        file_preview,
        is_secret_name,
        run_workspace_file,
        write_workspace_file,
    )
    from backend.permission_policy import is_secret_file_path

    for name in (".env", ".env.local", ".envrc", ".npmrc", ".netrc",
                 ".git-credentials", "auth.json", "credentials.json",
                 "service-account.json", "id_ecdsa", "key.pem",
                 "terraform.tfstate", "prod.tfvars", ".kube/config",
                 ".git/config", ".git/hooks/pre-commit"):
        assert is_secret_file_path(name), name
        assert is_secret_name(name), name
    for name in (".env.example", ".env.sample", "src/main.py",
                 "notes.txt", "id_rsa.pub"):
        assert not is_secret_file_path(name), name
        assert not is_secret_name(name), name
    # Workspace preview/write/run agree with read_file now.
    (tmp_path / ".envrc").write_text(f"export K={SECRET}", encoding="utf-8")
    (tmp_path / ".env.example").write_text("K=", encoding="utf-8")
    with pytest.raises(WorkspaceError):
        file_preview(tmp_path, ".envrc")
    assert file_preview(tmp_path, ".env.example")["content"] == "K="
    with pytest.raises(WorkspaceError):
        write_workspace_file(tmp_path, ".npmrc", "x")
    with pytest.raises(WorkspaceError):
        run_workspace_file(tmp_path, ".envrc")


def test_run_file_plain_warning_and_bounds(tmp_path, monkeypatch):
    from backend.code_workspace import RUN_FILE_WARNING, run_workspace_file

    monkeypatch.setenv("OPENAI_API_KEY", SECRET)
    (tmp_path / "hello.py").write_text(
        "import os; print(os.environ.get('OPENAI_API_KEY'))\n"
        "print('x' * 100000)\n", encoding="utf-8")
    result = run_workspace_file(tmp_path, "hello.py")
    assert result["sandboxed"] is False
    assert result["warning"] == RUN_FILE_WARNING
    assert "not sandboxed" in result["warning"]
    assert result["stdout"].startswith("None")
    assert SECRET not in result["stdout"]
    assert len(result["stdout"]) <= 20000
    assert result["truncated"] is True


def test_git_config_write_denied_everywhere(tmp_path, monkeypatch):
    from backend.hooks import config_protection_hook
    from backend.permission_policy import DEFAULT_POLICY
    from backend.tools import builtin

    for path in (".git/config", "repo/.git/config",
                 "repo\\.git\\config", ".GIT/CONFIG"):
        hook = config_protection_hook("write_file", {"path": path}, {})
        assert hook is not None and hook.block, path
    assert config_protection_hook(
        "write_file", {"path": "src/config.py"}, {}) is None
    # Handler-level deny (whatever spelling/symlink led here).
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "config").write_text("[core]\n", encoding="utf-8")
    monkeypatch.setattr(builtin, "_get_workspace_root", lambda: tmp_path)
    result = asyncio.run(builtin.write_file_handler(
        ".git/config", "[core]\n\tfsmonitor = evil\n"))
    assert "error" in result and ".git/config" in result["error"]
    assert "fsmonitor" not in (tmp_path / ".git" / "config").read_text(encoding="utf-8")
    result = asyncio.run(builtin.edit_file_handler(
        ".git/config", "[core]", "[core]\n\tfsmonitor = evil"))
    assert "error" in result
    # Bash planting spellings denied; ordinary identity stays ask/allow.
    for command in (
            "echo x >> .git/config",
            "cp /tmp/evil .git/config",
            "git config core.fsmonitor /tmp/evil",
            "git config core.hooksPath /tmp/hooks",
            "git config credential.helper '!evil'",
            "git config --global core.sshCommand evil"):
        decision = DEFAULT_POLICY.evaluate(
            "run_bash", {"command": command},
            approval_policy="automatic")
        assert decision.decision == "deny", command
    decision = DEFAULT_POLICY.evaluate(
        "run_bash", {"command": "git config user.name Asha"},
        approval_policy="automatic")
    assert decision.decision == "allow"


def test_read_git_neutralisation_argv(tmp_path, monkeypatch):
    from backend import code_workspace

    captured = {}

    class FakeResult:
        returncode = 0
        timed_out = False

        def stdout_text(self):
            return "true\n"

        def stderr_text(self):
            return ""

    def fake_run(argv, **kwargs):
        captured["argv"] = argv
        captured["env"] = kwargs.get("env") or {}
        return FakeResult()

    monkeypatch.setenv("OPENAI_API_KEY", SECRET)
    monkeypatch.setattr(code_workspace, "run_capped_sync", fake_run)
    assert code_workspace.is_git_repo(tmp_path) is True
    argv = captured["argv"]
    joined = " ".join(argv)
    for override in ("core.fsmonitor=", "core.pager=cat",
                     "diff.external=", "credential.helper=",
                     "core.sshCommand=", "protocol.ext.allow=never"):
        assert override in joined, override
    assert "--no-pager" in argv and "--no-optional-locks" in argv
    assert any(a.startswith("core.hooksPath=") and a != "core.hooksPath="
               for a in argv)
    assert SECRET not in captured["env"].values()
    assert captured["env"]["GIT_TERMINAL_PROMPT"] == "0"


def test_lsp_containment_symlink_and_secret(tmp_path):
    from backend import code_lsp
    from backend.code_workspace import WorkspaceError

    outside = tmp_path.parent / f"outside-{tmp_path.name}.py"
    outside.write_text("def secret_symbol():\n    pass\n", encoding="utf-8")
    try:
        (tmp_path / "linked.py").symlink_to(outside)
    except OSError:
        pytest.skip("symlinks unavailable")
    (tmp_path / "main.py").write_text(
        "def main():\n    return secret_symbol()\n", encoding="utf-8")
    found = code_lsp.definitions(tmp_path, "main.py", 1, 12)
    assert found["definitions"] == [], (
        "symlinked file outside the workspace was scanned")
    refs = code_lsp.references(tmp_path, "main.py", 1, 12)
    assert all(r["path"] == "main.py" for r in refs["references"])
    with pytest.raises(WorkspaceError):
        code_lsp.diagnostics(tmp_path, ".env.py", text="x = 1")
    with pytest.raises(WorkspaceError):
        code_lsp.format_text(".git/config", "x")
    with pytest.raises(WorkspaceError):
        code_lsp.document_symbols(tmp_path, "../outside.py")


def test_security_fallback_and_worktree_labels(tmp_path, monkeypatch):
    from backend.security_guardrails import run_isolated_command
    from backend.worktrees import run_in_worktree

    monkeypatch.setenv("OPENAI_API_KEY", SECRET)
    result = run_isolated_command(
        [sys.executable, "-c",
         "import os; print(os.environ.get('OPENAI_API_KEY'))"],
        tmp_path, docker_present=False)
    assert result.isolation == "workspace-fallback"
    assert "NOT" in result.warning and "sandboxed" in result.warning
    assert result.stdout.strip() == "None"
    ran = run_in_worktree(tmp_path, [sys.executable, "-c", "print('ok')"])
    assert ran["sandboxed"] is False
    assert ran["stdout"].strip() == "ok"


def test_poc_runner_bounded_and_honest():
    from backend.security_poc import VALIDATION_SCOPE, _run_poc_script

    assert "not an OS sandbox" in VALIDATION_SCOPE
    result = _run_poc_script("print('POC_VALIDATED')")
    assert result["validated"] is True
    big = _run_poc_script("print('x' * 100000)")
    assert len(big["output"]) <= 4000
