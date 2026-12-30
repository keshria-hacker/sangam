"""P51B94-D: no black console windows from background children.

Probed defect: the packaged app is windowed (console=False) and
the backend is spawned CREATE_NO_WINDOW, so neither owns a
console. On Windows every console child spawned without that flag
gets a new black console window for its whole lifetime - and 49 of
50 direct backend spawns lacked it (execute_code, workspace Run,
run_bash, git status, MCP servers, ffmpeg, local engines, skill
scripts, hooks...), plus the shell's tasklist liveness probe and
the indirect runner/to_thread spawns (nvidia-smi, subscription
CLIs, skill run). All of them capture output into Sangam; none
needs a console. Source runs from a terminal masked it: children
inherit the terminal's console there.

Fix: backend/python_child.no_window_kwargs() at every spawn.
"""
import ast
import asyncio
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "mainfiles"))

from backend import python_child  # noqa: E402
from backend.python_child import no_window_kwargs  # noqa: E402

SPAWN_FUNCS = ("subprocess.run", "subprocess.Popen",
               "create_subprocess_exec", "create_subprocess_shell")


def test_helper_windows_flag_posix_empty(monkeypatch):
    monkeypatch.setattr(python_child.os, "name", "nt")
    assert no_window_kwargs() == {"creationflags": 0x08000000}
    monkeypatch.setattr(python_child.os, "name", "posix")
    assert no_window_kwargs() == {}


def _unflagged_spawns(base: Path):
    bad = []
    for path in sorted(base.rglob("*.py")):
        src = path.read_text(encoding="utf-8", errors="ignore")
        for node in ast.walk(ast.parse(src)):
            if not isinstance(node, ast.Call):
                continue
            func = ast.unparse(node.func)
            if not any(k in func for k in SPAWN_FUNCS):
                continue
            seg = ast.get_source_segment(src, node) or ""
            if "no_window_kwargs" in seg or "creationflags" in seg or "group_spawn_kwargs" in seg:
                continue
            bad.append(f"{path.relative_to(ROOT).as_posix()}:{node.lineno} {func}")
    return bad


def test_every_backend_spawn_hides_console():
    assert _unflagged_spawns(ROOT / "mainfiles") == []


def test_shell_spawns_hide_console():
    # The GUI process itself: tasklist/taskkill probes must not
    # flash a console either (backend spawn already flagged).
    assert _unflagged_spawns(ROOT / "desktop") == []


def test_indirect_spawns_hide_console():
    # runner=/to_thread spawns the AST pin cannot see directly.
    for rel, needle in (
            ("mainfiles/backend/model_fit.py", "no_window_kwargs()"),
            ("mainfiles/backend/subscription_clis.py",
             "no_window_kwargs()"),
            ("mainfiles/backend/api_routes/skills_v2_routes.py",
             "no_window_kwargs()"),
            ("mainfiles/backend/providers/ollama.py",
             "no_window_kwargs()")):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert needle in text, rel
    model_fit = (ROOT / "mainfiles/backend/model_fit.py").read_text(
        encoding="utf-8")
    # nvidia-smi + rocm-smi x2 + lspci runner calls.
    assert model_fit.count("**no_window_kwargs()") == 4


def test_real_children_still_run():
    proc = subprocess.run(
        [sys.executable, "-c", "print(6 * 7)"],
        capture_output=True, text=True, timeout=30,
        **no_window_kwargs(), check=False)
    assert (proc.returncode, proc.stdout.strip()) == (0, "42")

    async def _async_child():
        child = await asyncio.create_subprocess_exec(
            sys.executable, "-c", "print(6 * 7)",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE, **no_window_kwargs())
        out, _ = await child.communicate()
        return child.returncode, out.decode().strip()

    assert asyncio.run(_async_child()) == (0, "42")


def test_check_states_no_console_windows():
    proc = subprocess.run(
        [sys.executable, str(ROOT / "desktop" / "sangam_desktop.py"),
         "--check"], capture_output=True, text=True, timeout=60, check=False)
    assert proc.returncode == 0, proc.stderr
    assert "no black console windows" in proc.stdout
