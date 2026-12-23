"""P51B92-D: frozen Python children.

Probed defect: frozen, sys.executable is Sangam.exe, so every
backend [sys.executable, script] / -m py_compile / -I -c spawn
died in the shell argparse (exit 2, code never ran) - execute_code,
workspace Run, approved skill scripts, skill verify/evals, hook
stop-checks, security PoCs, motion probes. Source worked.
Fix: backend/python_child.py builds plain forms in a checkout and
--sangam-run-script/-module/-code re-invocations frozen; the shell
runs them with interpreter semantics. External interpreters keep
plain forms.
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "mainfiles"))

from backend import python_child  # noqa: E402

from desktop import shell  # noqa: E402


def test_flags_agree_between_backend_and_shell():
    assert python_child.RUN_SCRIPT_FLAG == shell.RUN_SCRIPT_FLAG
    assert python_child.RUN_MODULE_FLAG == shell.RUN_MODULE_FLAG
    assert python_child.RUN_CODE_FLAG == shell.RUN_CODE_FLAG


def test_source_forms_unchanged(monkeypatch):
    monkeypatch.delattr(sys, "frozen", raising=False)
    assert python_child.script_argv("/x.py", ["--lan"]) == [
        sys.executable, "/x.py", "--lan"]
    assert python_child.module_argv("py_compile", ["/x.py"]) == [
        sys.executable, "-m", "py_compile", "/x.py"]
    assert python_child.code_argv("print(1)", isolated=True) == [
        sys.executable, "-I", "-c", "print(1)"]


def test_frozen_forms_reinvoke_self(monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert python_child.script_argv("/x.py", ["--lan", "-m"]) == [
        sys.executable, "--sangam-run-script", "/x.py", "--",
        "--lan", "-m"]
    assert python_child.module_argv("py_compile", ["/x.py"]) == [
        sys.executable, "--sangam-run-module", "py_compile", "--",
        "/x.py"]
    assert python_child.code_argv("print(1)", isolated=True) == [
        sys.executable, "--sangam-run-code", "print(1)"]
    # An explicit external interpreter is a real Python: plain.
    assert python_child.module_argv(
        "manim", ["--version"], executable="/venv/bin/python") == [
        "/venv/bin/python", "-m", "manim", "--version"]


def test_no_raw_sys_executable_spawns_left():
    # programmatic_tools already re-invokes --sangam-sandbox frozen.
    for rel in ("mainfiles/backend/code_workspace.py",
                "mainfiles/backend/tools/builtin.py",
                "mainfiles/backend/api_routes/skills_v2_routes.py",
                "mainfiles/backend/hooks.py",
                "mainfiles/backend/security_poc.py",
                "mainfiles/backend/skills/verify.py",
                "mainfiles/backend/motion_explainer.py"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert "[sys.executable" not in text, rel
        assert "python_child import" in text, rel


def _entry(*argv):
    return subprocess.run(
        [sys.executable, str(ROOT / "desktop" / "sangam_desktop.py"),
         *argv], capture_output=True, text=True, timeout=60, check=False)


def test_run_script_child_real(tmp_path):
    script = tmp_path / "x.py"
    script.write_text(
        "import sys\nprint('hi', sys.argv[1:])\nraise SystemExit(3)\n", encoding="utf-8")
    proc = _entry("--sangam-run-script", str(script), "--",
                  "--lan", "-m")
    assert proc.returncode == 3
    assert "hi ['--lan', '-m']" in proc.stdout


def test_run_code_and_module_children_real(tmp_path):
    proc = _entry("--sangam-run-code", "print(6 * 7)")
    assert (proc.returncode, proc.stdout.strip()) == (0, "42")
    script = tmp_path / "y.py"
    script.write_text("print('y')\n", encoding="utf-8")
    proc = _entry("--sangam-run-module", "py_compile", "--",
                  str(script))
    assert proc.returncode == 0, proc.stderr
    assert list((tmp_path / "__pycache__").glob("y.*.pyc"))


def test_child_error_is_traceback_exit_1(tmp_path):
    script = tmp_path / "boom.py"
    script.write_text("raise ValueError('boom92')\n", encoding="utf-8")
    proc = _entry("--sangam-run-script", str(script))
    assert proc.returncode == 1
    assert "ValueError: boom92" in proc.stderr
    # Missing target: plain exit 2, no window/dialog.
    assert shell.main(["--sangam-run-script"]) == 2
