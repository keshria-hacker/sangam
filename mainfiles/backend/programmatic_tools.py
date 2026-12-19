"""programmatic_tools.py — sandboxed Python calling approved tools (P7-12).

The model (or the user, from Library → Extensions → Tools) writes a
small Python program that calls Sangam tools through a bridge and
reduces the results in code, so only a compact answer comes back —
instead of one tool round-trip per call with full payloads in context.

Security is layered, because no single Python sandbox layer is honest
on its own:

1. **AST allowlist** (:func:`validate_code`) — only a plain-data subset
   of Python parses: no dunder/private attribute access, no
   ``open``/``eval``/``exec``/``compile``/``getattr`` family, imports
   only from a short safe-stdlib list, no classes, no ``with``.
2. **Separate process** — the program runs in ``python -I`` with an
   empty environment, an empty temp cwd, POSIX rlimits (CPU, address
   space, file size 0, open files, no core dumps) and a parent-enforced
   wall-clock deadline after which the process group is killed.
3. **Audit hook + restricted builtins in the child** — ``open``,
   socket, subprocess, ``os.*`` and non-allowlisted imports raise
   inside the child even if the AST layer were bypassed. The child has
   no filesystem or network path of its own.
4. **Bridge-only tool access** — the child's only channel out is a
   JSON-lines pipe to the parent. Every call is checked parent-side:
   the tool must be registered, enabled, explicitly approved for this
   run, and pass its tier gate (below). Tools that are themselves code
   execution (``run_bash``, ``execute_code``, this tool) are *never*
   callable programmatically — they would void the sandbox.
5. **Caps everywhere** — code size, tool-call count, per-call and
   total time, printed output, and compacted result sizes.

Approval tiers (derived from each tool's declared metadata, never
guessed): ``safe`` (read-only, safe, no confirmation) needs only to be
approved for the run; ``caution`` (writes / caution level) must be
approved for the run; ``confirm`` (destructive or
requires-confirmation) must be approved *and* the run must carry an
explicit elevated confirmation. The model-facing tool
(``run_programmatic_tools``) can only ever reach ``safe`` tools: a
model cannot approve its own escalation — caution/confirm tools are
reachable only from the user-initiated Tools UI/API run where the
approval list is the user's.
"""
from __future__ import annotations

import ast
import asyncio
import json
import os
import signal
import sys
import tempfile
import time
from typing import Any

MAX_CODE_CHARS = 20_000
MAX_TOOL_CALLS = 50
DEFAULT_TIMEOUT = 10.0
MAX_TIMEOUT = 30.0
MAX_PRINT_CHARS = 8_000
MAX_RESULT_JSON_CHARS = 16_000
MAX_TOOL_RESULT_JSON_CHARS = 8_000

# Tools that execute arbitrary code / recurse: never bridgeable, at any
# approval level — they would turn the sandbox into a launcher.
NEVER_PROGRAMMATIC = frozenset({
    "run_bash", "execute_code", "run_programmatic_tools",
})

ALLOWED_IMPORTS = frozenset({
    "math", "json", "re", "statistics", "itertools", "collections",
    "datetime", "decimal", "fractions", "random",
})

_BANNED_NAMES = frozenset({
    "open", "eval", "exec", "compile", "input", "globals", "locals",
    "vars", "dir", "getattr", "setattr", "delattr", "hasattr",
    "type", "object", "super", "memoryview", "breakpoint", "help",
    "exit", "quit", "license", "credits", "copyright", "__import__",
    "__builtins__", "__loader__", "__spec__", "__file__", "__name__",
})

_ALLOWED_NODES = (
    ast.Module, ast.Expr, ast.Assign, ast.AugAssign, ast.AnnAssign,
    ast.If, ast.For, ast.While, ast.Break, ast.Continue,
    ast.FunctionDef, ast.Return, ast.Try, ast.ExceptHandler,
    ast.Import, ast.ImportFrom, ast.Call, ast.Name, ast.Load,
    ast.Store, ast.Constant, ast.BinOp, ast.UnaryOp, ast.BoolOp,
    ast.Compare, ast.IfExp, ast.List, ast.Tuple, ast.Dict, ast.Set,
    ast.Subscript, ast.Slice, ast.Attribute, ast.ListComp,
    ast.SetComp, ast.DictComp, ast.GeneratorExp, ast.comprehension,
    ast.Lambda, ast.Starred, ast.keyword, ast.JoinedStr,
    ast.FormattedValue, ast.Assert, ast.Pass, ast.Raise,
    ast.arguments, ast.arg, ast.alias,
    # operators / contexts
    ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod,
    ast.Pow, ast.BitAnd, ast.BitOr, ast.BitXor, ast.LShift,
    ast.RShift, ast.MatMult, ast.And, ast.Or, ast.Not, ast.Invert,
    ast.UAdd, ast.USub, ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt,
    ast.GtE, ast.Is, ast.IsNot, ast.In, ast.NotIn,
)


class ProgrammaticError(ValueError):
    """Rejected program / approval problem; message is safe to return."""


def plain_code_run_problem(code: str) -> str | None:
    """FIX41-B: why this Python block cannot run here, in plain
    words with a next step — or None when the sandbox can run it.

    Owner laptop: Run on a truncated small-model game answered a
    bare "syntax error: unexpected indent (line 33)". A beginner
    needs what is wrong and what to do next. This only explains;
    validate_code below still enforces every sandbox rule.
    """
    if not isinstance(code, str) or not code.strip():
        return "There is no code to run yet."
    try:
        tree = ast.parse(code, mode="exec")
    except SyntaxError as exc:
        return (
            f"This code has a syntax error on line {exc.lineno or '?'} "
            f"({exc.msg}), so it cannot run yet. The code may be "
            "incomplete — small local models often make this mistake. "
            "Ask the model to rewrite the whole file in one go, or "
            "fix that line with Edit code, then Run again.")
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in node.names] if isinstance(
                node, ast.Import) else [node.module or ""]
            for name in names:
                root = name.split(".")[0]
                if root and root not in ALLOWED_IMPORTS:
                    return (
                        f"This code needs the '{root}' library, which "
                        "the Sangam sandbox does not have (no window, "
                        "files or network here), so it cannot run in "
                        "chat. Copy or save the code and run it on "
                        "your own computer, or ask the model for a "
                        "plain text-only version that prints its result.")
        elif isinstance(node, ast.ClassDef):
            return (
                "This code uses a class, which the Sangam sandbox "
                "cannot run in chat. Copy or save the code and run "
                "it on your own computer, or ask the model for a "
                "simpler version using plain functions that prints "
                "its result.")
        elif isinstance(node, ast.Name) and node.id == "input":
            return (
                "This code waits for typed input (input(...)), which "
                "the Sangam sandbox cannot give it, so it cannot run "
                "in chat. Ask the model for a version with example "
                "values written in, or run the code on your own "
                "computer.")
        elif isinstance(node, ast.Name) and node.id == "__name__":
            return (
                "This code checks __name__ (the usual "
                "'if __name__ == \"__main__\"' ending), which the "
                "Sangam sandbox cannot run in chat. Remove that "
                "check with Edit code so the last lines run directly, "
                "or run the code on your own computer.")
    return None


def validate_code(code: str) -> None:  # noqa: PLR0912 — one linear validation/bridge flow, branches are the checks
    """AST allowlist check. Raises ProgrammaticError on any rejection."""
    if not isinstance(code, str) or not code.strip():
        raise ProgrammaticError("code is required")
    if len(code) > MAX_CODE_CHARS:
        raise ProgrammaticError(f"code exceeds {MAX_CODE_CHARS} characters")
    try:
        tree = ast.parse(code, mode="exec")
    except SyntaxError as exc:
        raise ProgrammaticError(
            f"syntax error on line {exc.lineno or '?'}: {exc.msg} — "
            "the code cannot run yet; fix that line or ask the model "
            "to rewrite the whole file") from None
    for node in ast.walk(tree):
        if not isinstance(node, _ALLOWED_NODES):
            raise ProgrammaticError(
                f"{type(node).__name__} is not allowed in programmatic tool code")
        if isinstance(node, ast.Name) and node.id in _BANNED_NAMES:
            # FIX41-F: plain words for the common beginner cases.
            if node.id == "input":
                raise ProgrammaticError(
                    "This code asks for typed input (input()), which "
                    "the Run sandbox cannot do. Put the value in the "
                    "code itself, for example name = 'Asha', then Run "
                    "again — or run the file on your own computer.")
            raise ProgrammaticError(
                f"{node.id}() cannot run in the safe Run sandbox")
        if isinstance(node, ast.Attribute) and node.attr.startswith("_"):
            raise ProgrammaticError(
                f"attribute {node.attr!r} is not allowed (no private/dunder access)")
        if isinstance(node, ast.arg) and node.arg.startswith("_"):
            raise ProgrammaticError("argument names may not start with '_'")
        if isinstance(node, ast.FunctionDef):
            if node.decorator_list:
                raise ProgrammaticError("decorators are not allowed")
            if node.name.startswith("_"):
                raise ProgrammaticError("function names may not start with '_'")
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] not in ALLOWED_IMPORTS:
                    raise ProgrammaticError(
                        f"This code needs the {alias.name} library, "
                        "which the safe Run sandbox does not have "
                        f"(it has: {', '.join(sorted(ALLOWED_IMPORTS))}). "
                        "The code itself may be fine — run it on your "
                        "own computer after installing that library.")
        if isinstance(node, ast.ImportFrom):
            if node.level or (node.module or "").split(".")[0] not in ALLOWED_IMPORTS:
                raise ProgrammaticError(
                    f"import from {node.module!r} is not allowed; "
                    f"allowed: {', '.join(sorted(ALLOWED_IMPORTS))}")
            for alias in node.names:
                if alias.name.startswith("_"):
                    raise ProgrammaticError("private imports are not allowed")
        if isinstance(node, ast.Constant) and isinstance(node.value, str) \
                and "__" in node.value:
            # Blocks format-string attribute traversal ("{0.__class__}")
            # and dunder smuggling through string literals.
            raise ProgrammaticError("string literals containing '__' are not allowed")


def tool_tier(definition: Any) -> str:
    """Approval tier for one tool definition: safe|caution|confirm|blocked."""
    if definition is None:
        return "blocked"
    if definition.name in NEVER_PROGRAMMATIC:
        return "blocked"
    if definition.safety_level == "destructive" or definition.requires_confirmation:
        return "confirm"
    if definition.read_only and definition.safety_level == "safe":
        return "safe"
    return "caution"


def compact(value: Any, *, depth: int = 0) -> Any:
    """Bound a tool result / program result for the bridge and context.

    Strings capped, lists/dicts truncated with an explicit marker,
    non-JSON values stringified (capped). Never silently drops: every
    truncation is visible in the output.
    """
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return value if len(value) <= 2000 else value[:2000] + f"…[+{len(value) - 2000} chars]"
    if depth >= 6:
        return "…[depth cap]"
    if isinstance(value, (list, tuple)):
        items = [compact(v, depth=depth + 1) for v in value[:50]]
        if len(value) > 50:
            items.append(f"…[+{len(value) - 50} items]")
        return items
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for i, (k, v) in enumerate(value.items()):
            if i >= 50:
                out["…"] = f"[+{len(value) - 50} keys]"
                break
            out[str(k)[:200]] = compact(v, depth=depth + 1)
        return out
    return compact(str(value), depth=depth + 1)


def _compact_json(value: Any, cap: int) -> Any:
    out = compact(value)
    try:
        encoded = json.dumps(out, default=str)
    except (TypeError, ValueError):
        return {"truncated": str(out)[:cap]}
    if len(encoded) <= cap:
        return out
    return {"truncated_json": encoded[:cap],
            "note": f"result compacted to {cap} chars (was {len(encoded)})"}


# --------------------------------------------------------------------------
# Child runner. Runs under `python -I -c`. Protocol on real stdout/stdin:
#   parent -> child first line: {"code": ..., "tools": [names]}
#   child -> parent: {"type":"tool_call","id":n,"name":..,"arguments":{}}
#   parent -> child: {"ok":true,"result":...} | {"ok":false,"error":..}
#   child -> parent final: {"type":"done","result":...,"output":..}
#                         | {"type":"error","error":..,"output":..}
# --------------------------------------------------------------------------
_CHILD_RUNNER = r'''
import sys, json, io

_real_stdout = sys.stdout
_real_stdin = sys.stdin

def _send(obj):
    _real_stdout.write(json.dumps(obj, default=str) + "\n")
    _real_stdout.flush()

_ALLOWED = {"math", "json", "re", "statistics", "itertools",
            "collections", "datetime", "decimal", "fractions", "random"}
_modules = {}
for _name in _ALLOWED:
    try:
        __import__(_name)
        _modules[_name] = sys.modules[_name]
    except Exception:
        pass

def _audit(event, args):
    if event == "import":
        mod = (args[0] or "").split(".")[0] if args else ""
        if mod not in _ALLOWED and mod not in sys.modules:
            raise PermissionError("import blocked in sandbox: " + str(args[0]))
        return
    # exec/compile events are the runner executing the (AST-checked)
    # program itself; user code has no compile/eval/exec builtin.
    if event.startswith(("socket.", "subprocess.", "os.", "ctypes.",
                         "urllib.", "http.", "ftplib.", "smtplib.")) \
            or event in ("open", "input"):
        raise PermissionError("blocked in sandbox: " + event)

sys.addaudithook(_audit)

class ToolError(Exception):
    pass

_call_id = [0]
def _call_tool(name, arguments):
    _call_id[0] += 1
    _send({"type": "tool_call", "id": _call_id[0], "name": name,
           "arguments": arguments})
    line = _real_stdin.readline()
    if not line:
        raise ToolError("tool bridge closed")
    resp = json.loads(line)
    if not resp.get("ok"):
        raise ToolError(str(resp.get("error") or "tool call failed"))
    return resp.get("result")

class _Tools:
    def __init__(self, names):
        self._names = list(names)
    def call(self, name, arguments=None, **kwargs):
        args = dict(arguments or {})
        args.update(kwargs)
        return _call_tool(name, args)
    def names(self):
        return list(self._names)
    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        def _invoke(**kwargs):
            return _call_tool(name, kwargs)
        return _invoke
    def __repr__(self):
        return "tools(" + ", ".join(self._names) + ")"

def _safe_import(name, globals=None, locals=None, fromlist=(), level=0):
    root = name.split(".")[0]
    if level or root not in _ALLOWED:
        raise ImportError("import not allowed in sandbox: " + name)
    mod = _modules[root]
    if fromlist:
        return mod
    return mod

_printed = io.StringIO()
def _print(*args, **kwargs):
    kwargs.pop("file", None)
    text = kwargs.pop("sep", " ").join(str(a) for a in args)
    text += kwargs.pop("end", "\n")
    if _printed.tell() < 8000:
        _printed.write(text[:8000])

_builtins = {
    "abs": abs, "all": all, "any": any, "bool": bool, "dict": dict,
    "enumerate": enumerate, "float": float, "int": int, "len": len,
    "list": list, "max": max, "min": min, "range": range,
    "round": round, "set": set, "sorted": sorted, "str": str,
    "sum": sum, "tuple": tuple, "zip": zip, "map": map,
    "filter": filter, "reversed": reversed, "print": _print,
    "isinstance": isinstance, "chr": chr, "ord": ord, "hex": hex,
    "bin": bin, "divmod": divmod, "pow": pow, "format": format,
    "repr": repr, "True": True, "False": False, "None": None,
    "Exception": Exception, "ValueError": ValueError,
    "TypeError": TypeError, "KeyError": KeyError,
    "IndexError": IndexError, "RuntimeError": RuntimeError,
    "ZeroDivisionError": ZeroDivisionError, "ToolError": ToolError,
    "__import__": _safe_import,
}

def _main():
    first = _real_stdin.readline()
    payload = json.loads(first)
    code = payload["code"]
    tools = _Tools(payload.get("tools") or [])
    namespace = {"__builtins__": _builtins, "tools": tools,
                 "call_tool": lambda name, arguments=None, **kw: tools.call(name, arguments, **kw),
                 "result": None}
    # Point the process streams at the capture buffer so stray writes
    # cannot corrupt the bridge protocol.
    sys.stdout = _printed
    sys.stderr = _printed
    try:
        exec(compile(code, "<programmatic>", "exec"), namespace)
    except BaseException as exc:  # noqa: BLE001 - reported, not raised
        _send({"type": "error",
               "error": type(exc).__name__ + ": " + str(exc)[:1000],
               "output": _printed.getvalue()[:8000]})
        return
    result = namespace.get("result")
    # Compact in-child so a huge result cannot flood the bridge pipe.
    def _compact(v, depth=0):
        if v is None or isinstance(v, (bool, int, float)):
            return v
        if isinstance(v, str):
            return v[:4000]
        if depth >= 6:
            return "...[depth cap]"
        if isinstance(v, (list, tuple)):
            return [_compact(x, depth + 1) for x in v[:100]]
        if isinstance(v, dict):
            return {str(k)[:200]: _compact(x, depth + 1)
                    for k, x in list(v.items())[:100]}
        return str(v)[:4000]
    result = _compact(result)
    if len(json.dumps(result, default=str)) > 60000:
        result = {"truncated": json.dumps(result, default=str)[:60000]}
    _send({"type": "done", "result": result,
           "output": _printed.getvalue()[:8000]})

_main()
'''


def _preexec(timeout: float):  # pragma: no cover - runs in child
    def _apply() -> None:
        try:
            import resource  # noqa: PLC0415 — lazy: avoids import cycle / startup weight
            cpu = int(timeout) + 2
            resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu + 1))
            resource.setrlimit(resource.RLIMIT_AS, (512 * 1024 * 1024,) * 2)
            resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
            resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))
            resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        except Exception:  # noqa: BLE001 - limits are best-effort per platform
            pass
    return _apply


async def run_programmatic(  # noqa: PLR0912, PLR0913, PLR0915 — one linear validation/bridge flow, branches are the checks; run options are explicit keyword caps; one linear flow; splitting would scatter the security checks
    code: str,
    approved_tools: list[str],
    *,
    confirm_elevated: bool = False,
    owner_id: str | None = None,
    timeout: float = DEFAULT_TIMEOUT,
    max_tool_calls: int = MAX_TOOL_CALLS,
) -> dict:
    """Run ``code`` in the sandbox; bridge calls to approved tools only.

    Returns ``{ok, result, output, tool_calls: [{name, ok, error?}],
    duration_ms}`` or ``{ok: False, error, ...}``. Approval problems
    raise :class:`ProgrammaticError` before anything runs.
    """
    validate_code(code)
    timeout = max(1.0, min(float(timeout or DEFAULT_TIMEOUT), MAX_TIMEOUT))
    max_tool_calls = max(1, min(int(max_tool_calls or MAX_TOOL_CALLS), MAX_TOOL_CALLS))

    from .tools.registry import registry  # noqa: PLC0415 — lazy: avoids import cycle / startup weight

    approved = list(dict.fromkeys(approved_tools or []))
    tiers: dict[str, str] = {}
    for name in approved:
        definition = registry.get(name)
        if definition is None or not registry.is_enabled(name):
            raise ProgrammaticError(f"approved tool {name!r} is unknown or disabled")
        tier = tool_tier(definition)
        if tier == "blocked":
            raise ProgrammaticError(
                f"tool {name!r} can never be called programmatically "
                "(it executes code itself)")
        if tier == "confirm" and not confirm_elevated:
            raise ProgrammaticError(
                f"tool {name!r} is confirm-tier (destructive / "
                "requires confirmation); the run needs explicit "
                "elevated confirmation")
        tiers[name] = tier

    from .tools.executor import executor as shared_executor  # noqa: PLC0415 — lazy: avoids import cycle / startup weight
    from .tools.schemas import ToolCall  # noqa: PLC0415 — lazy: avoids import cycle / startup weight

    started = time.monotonic()
    deadline = started + timeout
    calls: list[dict] = []

    with tempfile.TemporaryDirectory(prefix="sangam-ptool-") as tmp:
        kwargs: dict[str, Any] = {}
        if os.name == "posix":
            kwargs["preexec_fn"] = _preexec(timeout)
            kwargs["start_new_session"] = True
        proc = await asyncio.create_subprocess_exec(
            sys.executable, "-I", "-c", _CHILD_RUNNER,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=tmp, env={}, limit=256 * 1024, **kwargs)
        try:
            assert proc.stdin is not None and proc.stdout is not None
            proc.stdin.write((json.dumps(
                {"code": code, "tools": approved}) + "\n").encode())
            await proc.stdin.drain()
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError  # noqa: TRY301 — raise is the timeout signal into the handler below
                try:
                    line = await asyncio.wait_for(proc.stdout.readline(), remaining)
                except ValueError:
                    return {"ok": False,
                            "error": "sandbox output exceeded the bridge cap",
                            "output": "", "tool_calls": calls,
                            "duration_ms": int((time.monotonic() - started) * 1000)}
                if not line:
                    stderr = b""
                    if proc.stderr is not None:
                        try:  # noqa: SIM105 — best-effort cleanup
                            stderr = await asyncio.wait_for(proc.stderr.read(), 1)
                        except TimeoutError:
                            pass
                    return {"ok": False,
                            "error": "sandbox exited without a result"
                                     + (f": {stderr.decode(errors='replace')[:500]}"
                                        if stderr else ""),
                            "output": "", "tool_calls": calls,
                            "duration_ms": int((time.monotonic() - started) * 1000)}
                try:
                    msg = json.loads(line)
                except ValueError:
                    return {"ok": False, "error": "sandbox protocol error",
                            "output": "", "tool_calls": calls,
                            "duration_ms": int((time.monotonic() - started) * 1000)}
                if msg.get("type") == "tool_call":
                    name = str(msg.get("name") or "")
                    arguments = msg.get("arguments")
                    if not isinstance(arguments, dict):
                        arguments = {}
                    if len(calls) >= max_tool_calls:
                        resp = {"ok": False,
                                "error": f"tool-call cap ({max_tool_calls}) reached"}
                        calls.append({"name": name, "ok": False,
                                      "error": resp["error"]})
                    elif name not in tiers:
                        resp = {"ok": False,
                                "error": f"tool {name!r} is not approved for this run"}
                        calls.append({"name": name, "ok": False,
                                      "error": resp["error"]})
                    else:
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            raise TimeoutError  # noqa: TRY301 — raise is the timeout signal into the handler below
                        from .auth import tool_owner_id  # noqa: PLC0415 — lazy: avoids import cycle / startup weight
                        token = tool_owner_id.set(owner_id)
                        try:
                            result = await asyncio.wait_for(
                                shared_executor.execute(ToolCall(
                                    id=f"ptool-{len(calls) + 1}", name=name,
                                    arguments=arguments)),
                                timeout=min(remaining, 30.0))
                        except TimeoutError:
                            calls.append({"name": name, "ok": False,
                                          "error": "tool call timed out"})
                            raise TimeoutError from None
                        finally:
                            tool_owner_id.reset(token)
                        if result.is_error:
                            resp = {"ok": False,
                                    "error": str(result.error or result.content)[:1000]}
                            calls.append({"name": name, "ok": False,
                                          "error": resp["error"]})
                        else:
                            data = result.data if result.data is not None \
                                else {"result": result.content}
                            resp = {"ok": True, "result": _compact_json(
                                data, MAX_TOOL_RESULT_JSON_CHARS)}
                            calls.append({"name": name, "ok": True})
                    proc.stdin.write((json.dumps(resp, default=str) + "\n").encode())
                    await proc.stdin.drain()
                    continue
                # done / error
                duration = int((time.monotonic() - started) * 1000)
                if msg.get("type") == "done":
                    return {"ok": True,
                            "result": _compact_json(msg.get("result"),
                                                    MAX_RESULT_JSON_CHARS),
                            "output": str(msg.get("output") or "")[:MAX_PRINT_CHARS],
                            "tool_calls": calls, "duration_ms": duration}
                return {"ok": False,
                        "error": str(msg.get("error") or "program failed")[:1000],
                        "output": str(msg.get("output") or "")[:MAX_PRINT_CHARS],
                        "tool_calls": calls, "duration_ms": duration}
        except TimeoutError:
            return {"ok": False,
                    "error": f"program timed out after {timeout:g}s and was killed",
                    "output": "", "tool_calls": calls,
                    "duration_ms": int((time.monotonic() - started) * 1000)}
        finally:
            if proc.returncode is None:
                try:
                    if os.name == "posix":
                        os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                    else:  # pragma: no cover
                        proc.kill()
                except (ProcessLookupError, PermissionError, OSError):
                    pass
            try:  # noqa: SIM105 — best-effort cleanup
                await asyncio.wait_for(proc.wait(), 5)
            except TimeoutError:  # pragma: no cover
                pass


def catalog(owner_openapi_names: set[str] | None = None) -> list[dict]:
    """Programmatic catalog: every registered tool with its tier.

    ``owner_openapi_names`` restricts dynamic OpenAPI tools (global
    registry, owner-checked handlers) to the caller's own servers so
    another account's tool names never leak into the catalog.
    """
    from .tools.registry import registry  # noqa: PLC0415 — lazy: avoids import cycle / startup weight
    out = []
    for name in sorted(registry.list_all()):
        if name.startswith("api_") and owner_openapi_names is not None \
                and name not in owner_openapi_names:
            continue
        definition = registry.get(name)
        if definition is None:
            continue
        out.append({
            "name": name,
            "description": definition.description[:300],
            "tier": tool_tier(definition),
            "enabled": registry.is_enabled(name),
            "read_only": definition.read_only,
            "safety_level": definition.safety_level,
            "category": definition.category,
        })
    return out


async def programmatic_tool_handler(code: str,
                                    approved_tools: list[str] | None = None) -> dict:
    """Model-facing handler: safe-tier tools only, whatever is approved.

    The model proposes code + tools; approval of anything beyond
    read-only-safe belongs to the user (Tools UI), never the model.
    """
    from .auth import tool_owner_id  # noqa: PLC0415 — lazy: avoids import cycle / startup weight
    from .tools.registry import registry  # noqa: PLC0415 — lazy: avoids import cycle / startup weight
    requested = approved_tools or [
        name for name in registry.list_all()
        if registry.is_enabled(name)
        and tool_tier(registry.get(name)) == "safe"
        and not name.startswith("api_")]
    safe = [name for name in requested
            if registry.get(name) is not None
            and registry.is_enabled(name)
            and tool_tier(registry.get(name)) == "safe"]
    dropped = [name for name in requested if name not in safe]
    try:
        result = await run_programmatic(
            code, safe, owner_id=tool_owner_id.get())
    except ProgrammaticError as exc:
        return {"error": str(exc)}
    if dropped:
        result["not_approved_for_model"] = dropped
        result["note"] = ("Only safe read-only tools run from a model "
                          "call; caution/confirm tools need the user to "
                          "approve them in Library → Extensions → Tools.")
    return result
