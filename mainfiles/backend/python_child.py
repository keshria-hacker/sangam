"""How the backend spawns a Python child (script / module / -c).

Source checkout: ``sys.executable`` is a real Python, so the plain
interpreter forms work. Frozen desktop build: ``sys.executable``
is Sangam.exe, whose shell only understands its own flags — every
``[sys.executable, script]``, ``-m py_compile`` and ``-I -c`` spawn
died in argparse with exit 2 and the code never ran (P51B92-D,
probed). That silently broke execute_code, workspace Run, approved
skill scripts (including the pack scripts bundled in P51B91-D),
skill verify/evals, hook stop-checks, security PoCs and the motion
engine probes in the packaged app while source worked.

Frozen, the same program re-invokes itself with an internal flag
the desktop shell handles (desktop/shell.py), exactly like the
existing --sangam-backend / --sangam-sandbox children. An explicit
external interpreter (e.g. SANGAM_MOTION_ENGINE_PYTHON pointing at
a manim venv) keeps the plain forms: it is a real Python.

P51B94-D: every backend child also spawns through
``no_window_kwargs()``. The packaged app is windowed
(``console=False`` in Sangam.spec) and the backend itself is
spawned CREATE_NO_WINDOW, so neither owns a console; on Windows a
console child (git, node, ffmpeg, a Python script, an MCP server)
spawned without that flag gets a brand-new black console window
flashed on screen for its whole lifetime, even though every one of
these spawns captures its output into Sangam. Probed: 49 of 50
direct backend spawns lacked the flag (only the Ollama starter had
it), plus the shell's own tasklist probe and the indirect
runner/to_thread spawns. Source runs from a terminal masked it:
children there inherit the terminal's console.
"""
from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Iterable


def no_window_kwargs() -> dict:
    """Spawn kwargs that keep a child console off the screen.

    Windows: CREATE_NO_WINDOW (asyncio's create_subprocess_* forwards
    it to Popen). Everywhere else creationflags is invalid, so {}.
    """
    if os.name == "nt":
        return {"creationflags": getattr(
            subprocess, "CREATE_NO_WINDOW", 0x08000000)}
    return {}

RUN_SCRIPT_FLAG = "--sangam-run-script"
RUN_MODULE_FLAG = "--sangam-run-module"
RUN_CODE_FLAG = "--sangam-run-code"


def _frozen_self(executable: str | None) -> bool:
    return bool(getattr(sys, "frozen", False)) and (
        executable is None or executable == sys.executable)


def script_argv(script, args: Iterable[str] = (),
                *, executable: str | None = None) -> list[str]:
    exe = executable or sys.executable
    rest = [str(a) for a in args]
    if _frozen_self(executable):
        # "--" separates script args that look like shell flags.
        return [exe, RUN_SCRIPT_FLAG, str(script), "--", *rest]
    return [exe, str(script), *rest]


def module_argv(module: str, args: Iterable[str] = (),
                *, executable: str | None = None) -> list[str]:
    exe = executable or sys.executable
    rest = [str(a) for a in args]
    if _frozen_self(executable):
        return [exe, RUN_MODULE_FLAG, str(module), "--", *rest]
    return [exe, "-m", str(module), *rest]


def code_argv(code: str, *, isolated: bool = False,
              executable: str | None = None) -> list[str]:
    exe = executable or sys.executable
    if _frozen_self(executable):
        # The caller already passes the stripped env it wants;
        # the frozen child adds no PYTHONPATH of its own.
        return [exe, RUN_CODE_FLAG, str(code)]
    return [exe, *(["-I"] if isolated else []), "-c", str(code)]
