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
"""
from __future__ import annotations

import sys
from collections.abc import Iterable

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
