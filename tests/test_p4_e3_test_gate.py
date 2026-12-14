"""Phase 4 P4-E3 (G-05): the code-agent test gate.

Covers D-P4-E3-1 (declared-command discovery), D-P4-E3-2 (evidence
+ done-requires-evidence), D-P4-E3-3 (one bounded fix iteration),
D-P4-E3-4 (gate only on edits + a supplied workspace root), and
the run-band fold of the gate verdict.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _enable_mock(monkeypatch):
    monkeypatch.setenv("TEST_MODE", "1")
    monkeypatch.setenv("SANGAM_MOCK_PROVIDER", "1")


def _quiet_loop(monkeypatch):
    monkeypatch.setattr("backend.instincts.get_relevant_instincts", lambda *_args, **_kwargs: [])


def _write_package_json(root: Path, command: str) -> None:
    (root / "package.json").write_text(json.dumps({"scripts": {"test": command}}), encoding="utf-8")


# --- discovery (D-P4-E3-1) --------------------------------------------------


def test_discover_package_json_scripts_test(tmp_path):
    from backend.test_gate import discover_test_command

    _write_package_json(tmp_path, "npm run check")
    found = discover_test_command(tmp_path)
    assert found == {"command": "npm run check", "source": "package.json: scripts.test"}


def test_discover_skips_npm_no_test_placeholder(tmp_path):
    from backend.test_gate import discover_test_command

    _write_package_json(tmp_path, 'echo "Error: no test specified" && exit 1')
    assert discover_test_command(tmp_path) is None


def test_discover_makefile_test_target(tmp_path):
    from backend.test_gate import discover_test_command

    (tmp_path / "Makefile").write_text("test:\n\tpytest -q\n", encoding="utf-8")
    assert discover_test_command(tmp_path) == {
        "command": "make test",
        "source": "Makefile: test target",
    }


def test_discover_pyproject_pytest(tmp_path):
    from backend.test_gate import discover_test_command

    (tmp_path / "pyproject.toml").write_text(
        '[tool.pytest.ini_options]\ntestpaths = ["tests"]\n', encoding="utf-8"
    )
    assert discover_test_command(tmp_path) == {
        "command": "python -m pytest",
        "source": "pyproject.toml: [tool.pytest]",
    }


def test_discover_package_json_wins_over_makefile(tmp_path):
    from backend.test_gate import discover_test_command

    _write_package_json(tmp_path, "vitest run")
    (tmp_path / "Makefile").write_text("test:\n\tpytest\n", encoding="utf-8")
    assert discover_test_command(tmp_path)["command"] == "vitest run"


def test_discover_nothing_declared(tmp_path):
    from backend.test_gate import discover_test_command

    assert discover_test_command(tmp_path) is None
    assert discover_test_command(tmp_path / "missing") is None
    (tmp_path / "package.json").write_text("not json", encoding="utf-8")
    assert discover_test_command(tmp_path) is None


# --- runner + verdicts (D-P4-E3-2) ------------------------------------------


@pytest.mark.asyncio
async def test_run_test_command_pass_and_fail(tmp_path):
    from backend.test_gate import run_test_command

    passed = await run_test_command("true", tmp_path)
    assert passed["passed"] is True and passed["exit_code"] == 0
    failed = await run_test_command("false", tmp_path)
    assert failed["passed"] is False and failed["exit_code"] == 1


@pytest.mark.asyncio
async def test_run_test_command_timeout_is_error_never_pass(tmp_path):
    from backend.test_gate import run_test_command, test_gate_status

    result = await run_test_command("sleep 5", tmp_path, timeout_s=0.2)
    assert result["timed_out"] is True
    assert result["passed"] is False
    assert test_gate_status(result) == "error"


def test_gate_status_and_content():
    from backend.test_gate import (
        test_gate_content,
        test_gate_status,
        test_gate_tool_args,
    )

    assert test_gate_status(None) == "untested"
    assert test_gate_status({"passed": True, "exit_code": 0, "timed_out": False}) == "passed"
    assert test_gate_status({"passed": False, "exit_code": 1, "timed_out": False}) == "failed"
    assert test_gate_status({"passed": False, "exit_code": None, "timed_out": False}) == "error"
    untested = test_gate_content("", "", None, 1)
    assert "untested — no command declared" in untested
    args = test_gate_tool_args("", "", None, 1)
    assert args["status"] == "untested" and args["passed"] is False
    failed = test_gate_content(
        "make test",
        "Makefile: test target",
        {"passed": False, "exit_code": 1, "output": "1 failed", "timed_out": False},
        1,
    )
    assert "failed" in failed and "make test" in failed


def test_compute_run_band_folds_test_gate_steps():
    from backend.agent_runtime.lifecycle import compute_run_band

    def gate(status):
        return {"kind": "test_gate", "tool_args": {"status": status, "attempt": 1}}

    assert compute_run_band([gate("passed")])["test_status"] == "passed"
    assert compute_run_band([gate("failed")])["test_status"] == "failed"
    # An untested / error gate never upgrades "unknown" to a guess.
    assert compute_run_band([gate("untested")])["test_status"] == "unknown"
    assert compute_run_band([gate("error")])["test_status"] == "unknown"
    # The last gate verdict wins: a failed first attempt fixed by the
    # second attempt reads as passed.
    assert compute_run_band([gate("failed"), gate("passed")])["test_status"] == "passed"


@pytest.mark.asyncio
async def test_mock_tool_call_ids_are_unique_across_turns(monkeypatch):
    # D-P4-E3-8: the P3-3 exactly-once journal keys on
    # {run_id}:{tool_call_id}, so two different calls in one run must
    # never share an id — the mock's old deterministic `call-mock-1`
    # per turn collided across the main run and the gate's fix turn
    # (same run_id), replaying the first write instead of executing
    # the fix. Real providers emit unique ids; the mock must too.
    _enable_mock(monkeypatch)
    from backend.providers.mock_provider import get_mock_provider

    schema = [
        {"type": "function", "function": {"name": n, "description": "", "parameters": {}}}
        for n in ("write_file", "read_file")
    ]
    msgs = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "Create a file hello.txt with the content: Hi."},
    ]
    first = await get_mock_provider().complete_with_tools("mock::smoke-test", msgs, schema)
    second = await get_mock_provider().complete_with_tools("mock::smoke-test", msgs, schema)
    id1 = first.choices[0].message.tool_calls[0].id
    id2 = second.choices[0].message.tool_calls[0].id
    assert id1 != id2
    assert id1.startswith("call-mock-") and id2.startswith("call-mock-")


# --- run_code_agent wiring (D-P4-E3-2/3/4) ----------------------------------
#
# The mock provider is a scripted stand-in for a model: it parses the
# task text for a write directive. The fixture check script therefore
# prints the fix as a write directive in its failure output — the
# mechanism under test is real (failure output → agent turn → edit →
# re-run), only the "model" reading it is scripted.

_CHECK_PY = (
    "import sys\n"
    "from pathlib import Path\n"
    "text = Path('answer.txt').read_text() if Path('answer.txt').exists() else ''\n"
    "if text.strip().startswith('42'):\n"
    "    print('1 passed')\n"
    "    sys.exit(0)\n"
    "print(\"FAIL: answer.txt must start with '42', got %r\" % text[:20])\n"
    "print('Fix: write_file answer.txt with content: 42')\n"
    "sys.exit(1)\n"
)


async def _collect(monkeypatch, tmp_path, task, **kwargs):
    _enable_mock(monkeypatch)
    _quiet_loop(monkeypatch)
    monkeypatch.setattr("backend.tools.builtin._get_workspace_root", lambda: tmp_path)
    import backend.code_agent as ca

    return [
        s
        async for s in ca.run_code_agent(
            task,
            "mock::smoke-test",
            db=None,
            max_iterations=6,
            approval_policy="automatic",
            workspace_root=tmp_path,
            **kwargs,
        )
    ]


@pytest.mark.asyncio
async def test_gate_passes_and_done_carries_evidence(monkeypatch, tmp_path):
    _write_package_json(tmp_path, "true")
    steps = await _collect(
        monkeypatch, tmp_path, "Create a file hello.txt with the content: Hello mock."
    )
    kinds = [s.kind for s in steps]
    assert "test_gate" in kinds
    assert "done" in kinds
    assert not any(s.kind == "error" for s in steps)
    gate = next(s for s in steps if s.kind == "test_gate")
    assert gate.tool_args["status"] == "passed"
    assert gate.tool_args["attempt"] == 1
    assert gate.tool_args["command"] == "true"
    # Evidence precedes "done" in the record.
    assert kinds.index("test_gate") < kinds.index("done")
    assert (tmp_path / "hello.txt").read_text(encoding="utf-8") == "Hello mock."


@pytest.mark.asyncio
async def test_gate_failure_feeds_back_and_fix_iteration_passes(monkeypatch, tmp_path):
    (tmp_path / "check.py").write_text(_CHECK_PY, encoding="utf-8")
    _write_package_json(tmp_path, "python3 check.py")
    steps = await _collect(monkeypatch, tmp_path, "write_file answer.txt with content: 41")
    kinds = [s.kind for s in steps]
    gates = [s for s in steps if s.kind == "test_gate"]
    assert [g.tool_args["attempt"] for g in gates] == [1, 2]
    assert [g.tool_args["status"] for g in gates] == ["failed", "passed"]
    assert gates[0].tool_args["command"] == "python3 check.py"
    assert gates[0].tool_args["source"] == "package.json: scripts.test"
    # The fix turn edited the file between the two gate runs.
    first_gate = kinds.index("test_gate")
    fix_writes = [
        i for i, s in enumerate(steps) if s.kind == "tool_call" and s.tool_name == "write_file"
    ]
    assert any(i > first_gate for i in fix_writes)
    assert "done" in kinds
    assert not any(s.kind == "error" for s in steps)
    assert kinds.index("test_gate", first_gate + 1) < kinds.index("done")
    assert (tmp_path / "answer.txt").read_text(encoding="utf-8").startswith("42")


@pytest.mark.asyncio
async def test_gate_still_failing_after_one_fix_iteration_is_not_done(monkeypatch, tmp_path):
    _write_package_json(tmp_path, "false")
    steps = await _collect(
        monkeypatch, tmp_path, "Create a file hello.txt with the content: Hello mock."
    )
    kinds = [s.kind for s in steps]
    gates = [s for s in steps if s.kind == "test_gate"]
    assert [g.tool_args["status"] for g in gates] == ["failed", "failed"]
    assert "done" not in kinds
    assert any(s.kind == "error" for s in steps)
    assert "still failing after one fix iteration" in next(
        s.content for s in steps if s.kind == "error"
    )


@pytest.mark.asyncio
async def test_gate_no_command_is_untested_not_a_fake_pass(monkeypatch, tmp_path):
    steps = await _collect(
        monkeypatch, tmp_path, "Create a file hello.txt with the content: Hello mock."
    )
    kinds = [s.kind for s in steps]
    assert "done" in kinds
    assert not any(s.kind == "error" for s in steps)
    gate = next(s for s in steps if s.kind == "test_gate")
    assert gate.tool_args["status"] == "untested"
    assert "untested — no command declared" in gate.content


@pytest.mark.asyncio
async def test_gate_skipped_for_read_only_run(monkeypatch, tmp_path):
    _write_package_json(tmp_path, "true")
    (tmp_path / "seed.txt").write_text("seed", encoding="utf-8")
    steps = await _collect(monkeypatch, tmp_path, "List the files in the current directory.")
    kinds = [s.kind for s in steps]
    assert "test_gate" not in kinds
    assert "done" in kinds
    assert not any(s.kind == "error" for s in steps)


@pytest.mark.asyncio
async def test_gate_skipped_without_a_workspace_root(monkeypatch, tmp_path):
    # Crew workers call run_code_agent with no workspace root: the
    # gate never runs against another workspace's command. P8-BIG-1:
    # the run still records an explicit untested verdict instead of
    # finishing silently ungated.
    _enable_mock(monkeypatch)
    _quiet_loop(monkeypatch)
    monkeypatch.setattr("backend.tools.builtin._get_workspace_root", lambda: tmp_path)
    import backend.code_agent as ca

    steps = [
        s
        async for s in ca.run_code_agent(
            "Create a file hello.txt with the content: Hello mock.",
            "mock::smoke-test",
            db=None,
            max_iterations=6,
            approval_policy="automatic",
        )
    ]
    kinds = [s.kind for s in steps]
    gate = next(s for s in steps if s.kind == "test_gate")
    assert gate.tool_args["status"] == "untested"
    assert gate.tool_args["reason"] == "no_workspace"
    assert "done" in kinds
    assert "Tests: not run" in steps[-1].content
