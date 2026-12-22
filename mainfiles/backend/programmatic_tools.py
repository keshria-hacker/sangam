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
from .python_child import no_window_kwargs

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

# FIX42-B: pure-computation stdlib only. A typical small-model
# program imports time/heapq/bisect/string/textwrap/calendar or
# uses typing/dataclasses/enum — all were refused, so Run failed
# on ordinary correct code ("code not working"). Window/file/
# network/system libraries (pygame, tkinter, os, sys, pathlib,
# requests, numpy…) stay refused with a plain reason; the child
# audit hook + separate process still block every escape.
ALLOWED_IMPORTS = frozenset({
    "math", "json", "re", "statistics", "itertools", "collections",
    "datetime", "decimal", "fractions", "random",
    "heapq", "bisect", "string", "textwrap", "calendar", "time",
    "typing", "dataclasses", "enum", "abc",
    # FIX44-B: pure-computation stdlib a small model reaches
    # for next — functools.lru_cache on a fib, operator, copy,
    # pprint, hashlib/base64, csv over a list, html.escape,
    # array, contextlib.suppress. Window/file/network/system
    # libraries stay refused; the child audit hook still
    # blocks every escape (contextlib.closing only closes an
    # object the program itself made).
    "functools", "operator", "copy", "pprint", "hashlib",
    "base64", "csv", "html", "array", "contextlib",
    # FIX46-B: pure-computation stdlib a small model reaches
    # for next — uuid/queue/StringIO/unicodedata/difflib/
    # shlex/numbers/cmath/secrets were refused, so
    # ordinary correct code would not Run. The child audit
    # hook still blocks open/socket/os.* escapes (io.open
    # hits the open audit event).
    "uuid", "queue", "io", "unicodedata", "difflib",
    "shlex", "numbers", "cmath", "secrets",
    # FIX47-B: pure-computation stdlib a small model reaches
    # for next — hmac/keyword/graphlib/struct/binascii and
    # the in-memory compressors were refused, so ordinary
    # correct code would not Run. File-opening entry points
    # (gzip.open …) still hit the child audit hook.
    # pickle/marshal/shelve/sqlite3 stay refused: unsafe
    # deserialisation / a database file, plainly said below.
    "hmac", "keyword", "graphlib", "struct", "binascii",
    "zlib", "gzip", "bz2", "lzma", "ast",
    # FIX48-B: pure-computation stdlib a small model reaches
    # for next — colorsys/fnmatch/ipaddress/traceback/
    # warnings/types.SimpleNamespace/weakref/reprlib/
    # contextvars and __future__ annotations were
    # refused, so ordinary correct code would not Run.
    # codecs deliberately not added: decode() hits the
    # child audit hook, so it would validate then fail.
    "colorsys", "fnmatch", "ipaddress", "traceback",
    "warnings", "types", "weakref", "reprlib",
    "contextvars", "__future__",
    # FIX50-B: pure-computation stdlib a small model reaches
    # for next — tomllib/configparser/plistlib parse text the
    # program itself holds, quopri encodes bytes. File entry
    # points (configparser.read) still hit the audit hook.
    "tomllib", "configparser", "plistlib", "quopri",
})

# FIX47-B: a pure submodule of a system library —
# urllib.parse only quotes/parses text, it opens nothing.
# urllib.request (network) stays refused.
# FIX50-B: pure submodules of system libraries, same rule —
# html.parser/http.cookies/email.utils only parse text, and
# xml.etree.ElementTree parses a string the program holds
# (no external entities). http.client/smtplib/xml.sax and
# the bare email/http/xml roots stay refused. html.parser
# also fixes a validate-then-fail drift: "html" was allowed
# but the parser submodule was never loaded in the child.
ALLOWED_SUBMODULES = frozenset({
    "urllib.parse", "html.parser", "http.cookies",
    "email.utils", "xml.etree.ElementTree"})

# Stdlib that exists but must not run here, with the plain
# reason (not the misleading "install that library").
_UNSAFE_IMPORTS = frozenset({
    "pickle", "marshal", "shelve", "sqlite3",
    "importlib", "runpy", "code", "codeop", "inspect", "dis",
})

# Libraries whose whole job needs a window, files, network or the
# operating system — the plain message says so instead of the
# misleading "install that library" (os/sys ship with Python).
_SYSTEM_IMPORTS = frozenset({
    "os", "sys", "pathlib", "subprocess", "shutil", "socket",
    "urllib", "http", "requests", "pygame", "tkinter", "turtle",
    "ctypes", "threading", "multiprocessing", "tempfile",
})

_BANNED_NAMES = frozenset({
    "open", "eval", "exec", "compile", "input", "globals", "locals",
    # FIX45-B: dir()/memoryview() are plain inspection of
    # objects the program itself made (hasattr twin);
    # vars() stays banned (module vars is the namespace).
    "vars", "getattr", "setattr", "delattr",
    "breakpoint", "help",
    "exit", "quit", "license", "credits", "copyright", "__import__",
    "__builtins__", "__loader__", "__spec__", "__file__",
})

# Dunder methods a normal class defines. Defining them is safe;
# *accessing* dunder attributes (x.__class__ …) stays banned,
# except __name__ (a class/module name string, and the usual
# `if __name__ == "__main__":` guard, now supported).
_ALLOWED_DUNDER_METHODS = frozenset({
    "__init__", "__str__", "__repr__", "__len__", "__iter__",
    "__next__", "__contains__", "__getitem__", "__setitem__",
    "__delitem__", "__eq__", "__ne__", "__lt__", "__le__",
    "__gt__", "__ge__", "__add__", "__sub__", "__mul__",
    "__truediv__", "__bool__", "__call__", "__hash__",
    "__post_init__", "__enter__", "__exit__",
    # FIX45-B: ordinary operator/descriptor dunders a normal
    # class defines — __new__ (super().__new__ in every
    # textbook), __get__/__set_name__ descriptors,
    # __init_subclass__, __format__/__index__ and the
    # arithmetic operators were refused as "internals".
    "__new__", "__get__", "__set__", "__delete__",
    "__set_name__", "__init_subclass__", "__class_getitem__",
    "__format__", "__index__", "__round__", "__trunc__",
    "__floor__", "__ceil__", "__pos__", "__neg__", "__abs__",
    "__invert__", "__mod__", "__pow__", "__floordiv__",
    "__matmul__", "__lshift__", "__rshift__", "__and__",
    "__or__", "__xor__", "__radd__", "__rsub__", "__rmul__",
    "__iadd__", "__isub__", "__imul__",
})
# FIX47-B: defining __getattr__/__setattr__/__delattr__/
# __missing__/__reversed__ is ordinary class code; *accessing*
# them (obj.__setattr__('__class__', …)) is the escape shape,
# so the define set is wider than the access set above.
_ALLOWED_DUNDER_DEFS = _ALLOWED_DUNDER_METHODS | frozenset({
    "__getattr__", "__setattr__", "__delattr__",
    "__missing__", "__reversed__",
})
_ALLOWED_DECORATORS = frozenset({
    "property", "staticmethod", "classmethod", "dataclass",
    "abstractmethod", "setter", "getter", "deleter",
    # FIX44-B: functools decorators on ordinary code.
    "lru_cache", "cache", "wraps", "total_ordering",
    "cached_property", "singledispatch",
})

_ALLOWED_NODES = (
    ast.Module, ast.Expr, ast.Assign, ast.AugAssign, ast.AnnAssign,
    ast.If, ast.For, ast.While, ast.Break, ast.Continue,
    ast.FunctionDef, ast.ClassDef, ast.Return, ast.Try,
    # FIX44-B: match (plain branching) and with (a context
    # manager the program itself defines; open() stays banned)
    # are ordinary Python, not escapes.
    ast.Match, ast.match_case, ast.MatchValue, ast.MatchSingleton,
    ast.MatchSequence, ast.MatchMapping, ast.MatchClass,
    ast.MatchStar, ast.MatchAs, ast.MatchOr,
    ast.With, ast.withitem,
    ast.ExceptHandler, ast.Global, ast.Nonlocal, ast.Delete,
    ast.Del, ast.Yield, ast.YieldFrom, ast.NamedExpr,
    ast.Import, ast.ImportFrom, ast.Call, ast.Name, ast.Load,
    ast.Store, ast.Constant, ast.BinOp, ast.UnaryOp, ast.BoolOp,
    ast.Compare, ast.IfExp, ast.List, ast.Tuple, ast.Dict, ast.Set,
    ast.Subscript, ast.Slice, ast.Attribute, ast.ListComp,
    ast.SetComp, ast.DictComp, ast.GeneratorExp, ast.comprehension,
    ast.Lambda, ast.Starred, ast.keyword, ast.JoinedStr,
    ast.FormattedValue, ast.Assert, ast.Pass, ast.Raise,
    ast.arguments, ast.arg, ast.alias,
    # FIX46-B: "type Vector = list[float]" and generic
    # "class Box[T]" are ordinary modern Python.
    *([ast.TypeAlias] if hasattr(ast, "TypeAlias") else []),
    *([ast.type_param] if hasattr(ast, "type_param") else []),
    # operators / contexts
    ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod,
    ast.Pow, ast.BitAnd, ast.BitOr, ast.BitXor, ast.LShift,
    ast.RShift, ast.MatMult, ast.And, ast.Or, ast.Not, ast.Invert,
    ast.UAdd, ast.USub, ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt,
    ast.GtE, ast.Is, ast.IsNot, ast.In, ast.NotIn,
)


class ProgrammaticError(ValueError):
    """Rejected program / approval problem; message is safe to return."""


def _locally_defined_names(tree: ast.AST) -> set[str]:
    """Names the program itself binds (assignment, parameter,
    def/class, import alias, except/match capture)."""
    defined: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            defined.add(node.name)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            defined.add(node.id)
        elif isinstance(node, ast.alias):
            defined.add(node.asname or node.name.split(".")[0])
        elif isinstance(node, ast.arg):
            defined.add(node.arg)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            defined.add(node.name)
        elif isinstance(node, (ast.MatchAs, ast.MatchStar)) and node.name:
            defined.add(node.name)
    return defined


def plain_code_run_problem(code: str) -> str | None:  # noqa: PLR0911 — one return per plain reason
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
    _defined = _locally_defined_names(tree)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in node.names] if isinstance(
                node, ast.Import) else [node.module or ""]
            for name in names:
                root = name.split(".")[0]
                # FIX47-B: urllib.parse is pure text work.
                if name in ALLOWED_SUBMODULES:
                    continue
                if root and root not in ALLOWED_IMPORTS:
                    if root in _UNSAFE_IMPORTS:
                        return (
                            f"This code needs the '{root}' library, "
                            "which the safe Run sandbox in chat "
                            "does not allow — it can load saved "
                            "objects or reach into Python itself. "
                            "Copy or save the code and run it on "
                            "your own computer, or ask the model "
                            "for a plain version that prints its "
                            "result.")
                    if root in _SYSTEM_IMPORTS:
                        return (
                            f"This code needs the '{root}' library, "
                            "which uses a window, files, the network "
                            "or your computer's system. The safe Run "
                            "sandbox in chat has none of those, so "
                            "it cannot run here. Copy or save the "
                            "code and run it on your own computer, "
                            "or ask the model for a plain text-only "
                            "version that prints its result.")
                    return (
                        f"This code needs the '{root}' library, which "
                        "the Sangam sandbox does not have, so it "
                        "cannot run in chat. The code itself may be "
                        "fine — copy or save it and run it on your "
                        # FIX47-B: not "after installing" — much
                        # of this is stdlib the sandbox omits.
                        "own computer, or ask the model for a "
                        "version using only plain Python that "
                        "prints its result.")
        elif isinstance(node, ast.Name) and node.id == "input" \
                and "input" not in _defined:
            return (
                "This code waits for typed input (input(...)), which "
                "the Sangam sandbox cannot give it, so it cannot run "
                "in chat. Ask the model for a version with example "
                "values written in, or run the code on your own "
                "computer.")
        elif isinstance(node, ast.Name) and node.id == "open" \
                and "open" not in _defined:
            return (
                "This code opens a file (open(...)), and the safe "
                "Run sandbox in chat cannot read or write files. "
                "Put example data directly in the code, or run "
                "the code on your own computer.")
        elif isinstance(node, ast.ClassDef) and node.keywords:
            # FIX48-B: plain explanation said runnable while
            # validate_code refused a metaclass after Run.
            return (
                "This class uses a metaclass, which the safe "
                "Run sandbox in chat cannot run. Ask the model "
                "for a plain class, or run the code on your "
                "own computer.")
        elif isinstance(node, (ast.AsyncFunctionDef, ast.Await)):
            return (
                "This code is async (async/await), which the safe "
                "Run sandbox in chat cannot run. Ask the model "
                "for a plain version without async, or run the "
                "code on your own computer.")
    # FIX49-B: plain said runnable while validate_code
    # refused after Run for eval/exec/compile/vars/globals/
    # locals/help/breakpoint/exit/__import__, dunder access
    # and __getattribute__/__del__ definitions (the FIX48-B
    # metaclass drift, every other shape). The explanation
    # and the validator now agree by construction: whatever
    # the validator refuses, plain says up front, in the
    # validator's own plain words.
    try:
        validate_code(code)
    except ProgrammaticError as exc:
        return str(exc)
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
    # FIX44-B: getattr(obj, "name", default) / setattr(obj,
    # "name", value) with a plain literal attribute name is
    # ordinary code; a computed or underscore name stays
    # banned (that is the dunder-smuggling shape).
    _plain_attr_calls = {
        id(node.func) for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        # FIX45-B: delattr(obj, "x") is the setattr twin.
        and node.func.id in ("getattr", "setattr", "delattr")
        and len(node.args) >= 2
        and isinstance(node.args[1], ast.Constant)
        and isinstance(node.args[1].value, str)
        and not node.args[1].value.startswith("_")}
    # FIX45-B: a decorator the program itself defines or
    # imports from an allowed library (@deco, @contextmanager,
    # @f.register) is an ordinary function call; only an
    # unknown/banned decorator name stays refused.
    _defined_names = _locally_defined_names(tree)
    for node in ast.walk(tree):
        if not isinstance(node, _ALLOWED_NODES):
            # Plain words, never the AST node name (FIX42-B).
            plain = {
                "AsyncFunctionDef": "async code (async/await)",
                "Await": "async code (async/await)",
                "With": "a 'with' block (usually for files)",
                "Match": "a match statement",
            }.get(type(node).__name__,
                  "a part of Python this sandbox does not support")
            raise ProgrammaticError(
                f"This code uses {plain}, which the safe Run "
                "sandbox in chat cannot run. Ask the model for a "
                "plainer version, or run the code on your own "
                "computer.")
        # P51B2-A: a name the program itself binds is its own
        # variable, not the builtin — `input = "hello"`,
        # `help = "..."`, `def f(open): ...` were refused as if
        # they called input()/open()/help(). Dunder names stay
        # banned even when bound; the child audit hook and
        # restricted builtins still block every real escape.
        if isinstance(node, ast.Name) and id(node) not in \
                _plain_attr_calls and (
                (node.id in _BANNED_NAMES
                 and not (node.id in _defined_names
                          and not node.id.startswith("__")))
                or (node.id.startswith("__")
                    and node.id.endswith("__")
                    # FIX44-B: __slots__/__all__ are plain data
                    # a normal class/module defines.
                    and node.id not in ("__name__", "__slots__",
                                        "__all__",
                                        # FIX46-B: match class pattern
                                        "__match_args__"))):
            # FIX41-F: plain words for the common beginner cases.
            if node.id == "input":
                raise ProgrammaticError(
                    "This code asks for typed input (input()), which "
                    "the Run sandbox cannot do. Put the value in the "
                    "code itself, for example name = 'Asha', then Run "
                    "again — or run the file on your own computer.")
            if node.id == "open":
                raise ProgrammaticError(
                    "This code opens a file (open()), and the safe "
                    "Run sandbox in chat cannot read or write "
                    "files. Put example data directly in the "
                    "code, or run it on your own computer.")
            raise ProgrammaticError(
                f"{node.id}() cannot run in the safe Run sandbox "
                "in chat. Ask the model for a version without "
                "it, or run the code on your own computer.")
        if isinstance(node, ast.Attribute) \
                and node.attr.startswith("__") \
                and node.attr not in (
                    "__name__", "__doc__", "__qualname__",
                    "__module__") \
                and node.attr not in _ALLOWED_DUNDER_METHODS:
            # FIX45-B: super().__init__() / A().__str__() /
            # f.__doc__ are ordinary Python; the escape
            # dunders (__class__/__globals__/__dict__/
            # __subclasses__/__code__/__bases__) stay banned.
            # Dunder access is the escape hatch (x.__class__ …);
            # a single underscore (self._balance) is ordinary code.
            raise ProgrammaticError(
                "This code reaches into Python internals "
                f"({node.attr}), which the safe Run sandbox in "
                "chat does not allow. Ask the model for a "
                "plainer version, or run it on your own computer.")
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            for decorator in node.decorator_list:
                name = decorator.id if isinstance(
                    decorator, ast.Name) else \
                    decorator.attr if isinstance(
                        decorator, ast.Attribute) else \
                    decorator.func.id if isinstance(
                        decorator, ast.Call) and isinstance(
                            decorator.func, ast.Name) else \
                    decorator.func.attr if isinstance(
                        decorator, ast.Call) and isinstance(
                            decorator.func, ast.Attribute) else ""
                _root = decorator
                while isinstance(_root, (ast.Call, ast.Attribute)):
                    _root = _root.func if isinstance(
                        _root, ast.Call) else _root.value
                _root_name = _root.id if isinstance(
                    _root, ast.Name) else ""
                if name not in _ALLOWED_DECORATORS and \
                        _root_name not in _defined_names:
                    raise ProgrammaticError(
                        "This code uses a decorator "
                        f"(@{name or '…'}), which the safe Run "
                        "sandbox in chat cannot run. Ask the "
                        "model for a version without it, or run "
                        "the code on your own computer.")
            if node.name.startswith("__") \
                    and node.name not in _ALLOWED_DUNDER_DEFS:
                raise ProgrammaticError(
                    f"This code defines {node.name}, which the "
                    "safe Run sandbox in chat does not allow. "
                    "Ask the model for a plainer version, or "
                    "run it on your own computer.")
        if isinstance(node, ast.ClassDef):
            if node.keywords:
                raise ProgrammaticError(
                    "This class uses a metaclass, which the safe "
                    "Run sandbox in chat cannot run. Ask the "
                    "model for a plain class, or run the code "
                    "on your own computer.")
            for base in node.bases:
                if not isinstance(base, (ast.Name, ast.Attribute,
                                         ast.Subscript)):
                    raise ProgrammaticError(
                        "This class inherits in a way the safe "
                        "Run sandbox in chat cannot run. Ask "
                        "the model for a plain class, or run "
                        "the code on your own computer.")
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name not in ALLOWED_SUBMODULES and \
                        alias.name.split(".")[0] not in ALLOWED_IMPORTS:
                    raise ProgrammaticError(
                        plain_code_run_problem(
                            f"import {alias.name}") or
                        f"This code needs the {alias.name} library, "
                        "which the safe Run sandbox does not have.")
        if isinstance(node, ast.ImportFrom):
            if node.level or ((node.module or "")
                              not in ALLOWED_SUBMODULES
                              and (node.module or "").split(".")[0]
                              not in ALLOWED_IMPORTS):
                raise ProgrammaticError(
                    plain_code_run_problem(
                        f"from {node.module or ''} import x") or
                    "That import cannot run in the safe Run sandbox.")
            for alias in node.names:
                if alias.name.startswith("_"):
                    raise ProgrammaticError(
                        "That import reaches into library "
                        "internals, which the safe Run sandbox "
                        "in chat does not allow.")
        if isinstance(node, ast.MatchClass) and any(
                attr.startswith("_") for attr in node.kwd_attrs):
            raise ProgrammaticError(
                "This code reaches into Python internals, which "
                "the safe Run sandbox in chat does not allow. "
                "Ask the model for a plainer version, or run it "
                "on your own computer.")
        if isinstance(node, ast.Constant) and isinstance(node.value, str) \
                and any(shape in node.value for shape in
                        (".__", "[__", "['__", '["__')):
            # Blocks format-string attribute traversal
            # ("{0.__class__}", "{0[__class__]}"). FIX44-B: a
            # plain "__" in text ("____", "hello__world",
            # "__init__" printed) is not traversal and runs.
            raise ProgrammaticError(
                "This code contains a '__' text value reaching "
                "into Python internals, which the safe Run "
                "sandbox in chat does not allow.")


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
            "collections", "datetime", "decimal", "fractions",
            "random", "heapq", "bisect", "string", "textwrap",
            "calendar", "time", "typing", "dataclasses", "enum",
            "abc", "functools", "operator", "copy", "pprint",
            "hashlib", "base64", "csv", "html", "array",
            "contextlib",
            # FIX46-B: keep in step with ALLOWED_IMPORTS.
            "uuid", "queue", "io", "unicodedata", "difflib",
            "shlex", "numbers", "cmath", "secrets",
            # FIX47-B: keep in step with ALLOWED_IMPORTS +
            # ALLOWED_SUBMODULES.
            "hmac", "keyword", "graphlib", "struct",
            "binascii", "zlib", "gzip", "bz2", "lzma", "ast",
            # FIX48-B: keep in step with ALLOWED_IMPORTS.
            "colorsys", "fnmatch", "ipaddress", "traceback",
            "warnings", "types", "weakref", "reprlib",
            "contextvars", "__future__",
            # FIX50-B: keep in step with ALLOWED_IMPORTS +
            # ALLOWED_SUBMODULES.
            "tomllib", "configparser", "plistlib", "quopri",
            "urllib.parse", "html.parser", "http.cookies",
            "email.utils", "xml.etree.ElementTree"}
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
    if level or (root not in _ALLOWED and name not in _ALLOWED):
        raise ImportError("import not allowed in sandbox: " + name)
    # FIX47-B: "from collections.abc import Iterable" validated
    # but died at run — the root module was returned for a
    # submodule ask. Return the actual submodule when it is
    # loaded (or loadable under an allowed root).
    if not fromlist and "." in name:
        # "import collections.abc" binds the top package.
        # FIX50-B: the same for an allowed submodule of a
        # refused root ("import http.cookies",
        # "import xml.etree.ElementTree as ET",
        # "import urllib.parse") — returning the submodule
        # itself made the import system look for
        # http.cookies.cookies / xml.etree inside
        # ElementTree, so validated code died at run.
        if name not in sys.modules:
            try:
                __import__(name)
            except Exception:
                raise ImportError(
                    "import not allowed in sandbox: " + name)
        if root in sys.modules:
            return sys.modules[root]
        if root in _modules:
            return _modules[root]
    if name in _modules:
        return _modules[name]
    if name in sys.modules:
        return sys.modules[name]
    if "." in name:
        try:
            __import__(name)
        except Exception:
            raise ImportError(
                "import not allowed in sandbox: " + name)
        if name in sys.modules:
            return sys.modules[name]
    return _modules[root]

_printed = io.StringIO()
_print_cut = [False]
def _print(*args, **kwargs):
    # FIX47-B: print(..., file=StringIO()) silently printed to
    # the capture instead, so the buffer read back empty and
    # correct code looked broken. Honour a file object the
    # program itself made (it has a write method).
    target = kwargs.pop("file", None)
    text = kwargs.pop("sep", " ").join(str(a) for a in args)
    text += kwargs.pop("end", "\n")
    if target is not None and hasattr(target, "write"):
        target.write(text[:8000])
        return
    # P51B5-B: output past 8,000 characters was silently cut, so
    # a long print looked complete when it was not. Keep the cap,
    # remember the cut, and say so in _output() below.
    room = 8000 - _printed.tell()
    if room <= 0:
        _print_cut[0] = True
        return
    if len(text) > room:
        _print_cut[0] = True
        text = text[:room]
    _printed.write(text)

def _output():
    text = _printed.getvalue()
    if _print_cut[0] or len(text) > 8000:
        return (text[:8000] +
                "\n[Output cut here: the code printed more than "
                "8,000 characters. Print less, or run the code "
                "on your own computer for the full output.]")
    return text

_builtins = {
    "abs": abs, "all": all, "any": any, "bool": bool, "dict": dict,
    "enumerate": enumerate, "float": float, "int": int, "len": len,
    "list": list, "max": max, "min": min, "range": range,
    "round": round, "set": set, "sorted": sorted, "str": str,
    "sum": sum, "tuple": tuple, "zip": zip, "map": map,
    "filter": filter, "reversed": reversed, "print": _print,
    "isinstance": isinstance, "chr": chr, "ord": ord, "hex": hex,
    # FIX49-B: issubclass validated but was not defined in
    # the child (isinstance twin) — correct code died with a
    # misleading NameError.
    "issubclass": issubclass,
    "bin": bin, "divmod": divmod, "pow": pow, "format": format,
    "repr": repr, "True": True, "False": False, "None": None,
    # FIX42-B: ordinary Python a small model writes — classes
    # (type/object/super/property/…), iter/next, bytes/complex,
    # hasattr/callable. Dunder attribute access stays AST-banned,
    # so type(x) cannot be walked to __subclasses__ etc.
    "type": type, "object": object, "super": super,
    "property": property, "staticmethod": staticmethod,
    "classmethod": classmethod, "iter": iter, "next": next,
    "bytes": bytes, "bytearray": bytearray, "complex": complex,
    "frozenset": frozenset, "slice": slice, "callable": callable,
    "hasattr": hasattr, "hash": hash, "id": id, "oct": oct,
    # FIX44-B: ascii/Ellipsis/NotImplemented and the ordinary
    # exception names validated but were not defined in the
    # child, so correct code died with a misleading NameError.
    "ascii": ascii, "Ellipsis": Ellipsis,
    "NotImplemented": NotImplemented,
    "getattr": getattr, "setattr": setattr,
    # FIX45-B: delattr/dir/memoryview validated-allowed now;
    # they must exist in the child too.
    "delattr": delattr, "dir": dir, "memoryview": memoryview,
    "TimeoutError": TimeoutError, "SyntaxError": SyntaxError,
    "IndentationError": IndentationError,
    "UnboundLocalError": UnboundLocalError,
    "EOFError": EOFError, "FloatingPointError": FloatingPointError,
    "ConnectionError": ConnectionError,
    "InterruptedError": InterruptedError,
    "UnicodeDecodeError": UnicodeDecodeError,
    "UnicodeEncodeError": UnicodeEncodeError,
    "BufferError": BufferError, "ReferenceError": ReferenceError,
    "Exception": Exception, "ValueError": ValueError,
    "TypeError": TypeError, "KeyError": KeyError,
    "IndexError": IndexError, "RuntimeError": RuntimeError,
    "ZeroDivisionError": ZeroDivisionError, "ToolError": ToolError,
    "StopIteration": StopIteration, "ArithmeticError": ArithmeticError,
    "OverflowError": OverflowError, "LookupError": LookupError,
    "AttributeError": AttributeError, "NameError": NameError,
    "ImportError": ImportError, "NotImplementedError": NotImplementedError,
    "AssertionError": AssertionError, "RecursionError": RecursionError,
    "MemoryError": MemoryError, "OSError": OSError,
    "FileNotFoundError": FileNotFoundError,
    "PermissionError": PermissionError,
    # FIX49-B: the rest of the ordinary exception/warning
    # names validated but were not defined in the child.
    "IOError": IOError, "EnvironmentError": EnvironmentError,
    "ModuleNotFoundError": ModuleNotFoundError,
    "UnicodeError": UnicodeError,
    "UnicodeTranslateError": UnicodeTranslateError,
    "SystemError": SystemError, "TabError": TabError,
    "BaseException": BaseException,
    "GeneratorExit": GeneratorExit,
    "KeyboardInterrupt": KeyboardInterrupt,
    "SystemExit": SystemExit,
    "Warning": Warning, "UserWarning": UserWarning,
    "DeprecationWarning": DeprecationWarning,
    "PendingDeprecationWarning": PendingDeprecationWarning,
    "FutureWarning": FutureWarning,
    "RuntimeWarning": RuntimeWarning,
    "SyntaxWarning": SyntaxWarning,
    "UnicodeWarning": UnicodeWarning,
    "BytesWarning": BytesWarning,
    "ResourceWarning": ResourceWarning,
    "IsADirectoryError": IsADirectoryError,
    "NotADirectoryError": NotADirectoryError,
    "FileExistsError": FileExistsError,
    "ProcessLookupError": ProcessLookupError,
    "ChildProcessError": ChildProcessError,
    "BlockingIOError": BlockingIOError,
    "ConnectionAbortedError": ConnectionAbortedError,
    "ConnectionRefusedError": ConnectionRefusedError,
    "ConnectionResetError": ConnectionResetError,
    "BrokenPipeError": BrokenPipeError,
    "__import__": _safe_import,
    "__build_class__": __build_class__,
}

def _main():
    first = _real_stdin.readline()
    payload = json.loads(first)
    code = payload["code"]
    tools = _Tools(payload.get("tools") or [])
    namespace = {"__builtins__": _builtins, "__name__": "__main__",
                 "tools": tools,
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
               "output": _output()})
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
           "output": _output()})

_main()
'''


def plain_runtime_error(error: str) -> str:
    """FIX42-B: a runtime failure in plain words + next step,
    keeping the original detail. "NameError: name 'x' is not
    defined" alone tells a beginner nothing."""
    text = str(error or "program failed")[:1000]
    kind, _, detail = text.partition(":")
    hints = {
        "NameError": "a name is used before it is defined — "
                     "often a typo or a missing line above",
        "ZeroDivisionError": "the code divides by zero",
        "IndexError": "the code asks for a list position that "
                      "does not exist",
        "KeyError": "the code asks a dictionary for a key it "
                    "does not have",
        "TypeError": "a value of the wrong kind is used "
                     "(for example adding text to a number)",
        "ValueError": "a value is the right kind but not "
                      "usable here (for example int('abc'))",
        "AttributeError": "the code asks an object for "
                          "something it does not have",
        "RecursionError": "a function calls itself too many "
                          "times without stopping",
        "MemoryError": "the code tried to use too much memory",
        "StopIteration": "the code asked for a next item when "
                         "none was left",
        "ImportError": "an import could not be loaded here",
        "ModuleNotFoundError": "a library is not available here",
        # P51B5-B: assert/overflow failures came back raw
        # ("AssertionError: galat hai") with no plain meaning.
        "AssertionError": "a check in the code failed "
                          "(an assert statement was not true)",
        "OverflowError": "a number became too large to handle",
        "UnboundLocalError": "a variable is used before it is "
                             "given a value in that function",
        # P51B6-B: raise SystemExit(0) / exit() came back raw
        # ("SystemExit: 0") though the program ended on purpose.
        "SystemExit": "the code ended itself on purpose "
                      "(exit / SystemExit)",
        "KeyboardInterrupt": "the code was interrupted",
    }
    hint = hints.get(kind.strip())
    if not hint:
        return text
    return (f"The code stopped because {hint}. "
            f"({text.strip()}) Fix that line with Edit code, "
            "or ask the model to rewrite the whole file, "
            "then Run again.")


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
        # Frozen desktop build: sys.executable is Sangam.exe, which
        # does not understand `python -I -c` (code Run died with the
        # shell's argparse error, frozen launch 2026-12-20). The exe
        # re-invokes itself with --sangam-sandbox (desktop/shell.py),
        # which execs this same child runner.
        if getattr(sys, "frozen", False):
            _cmd = [sys.executable, "--sangam-sandbox"]
            _env = {k: os.environ[k] for k in
                    ("SystemRoot", "WINDIR", "PATH", "TEMP", "TMP")
                    if k in os.environ}
        else:
            _cmd = [sys.executable, "-I", "-c", _CHILD_RUNNER]
            _env = {}
        proc = await asyncio.create_subprocess_exec(
            *_cmd,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=tmp, env=_env, limit=256 * 1024, **kwargs, **no_window_kwargs())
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
                            "output": str(msg.get("output") or "")[:MAX_PRINT_CHARS + 300],
                            "tool_calls": calls, "duration_ms": duration}
                return {"ok": False,
                        "error": plain_runtime_error(
                            str(msg.get("error") or "program failed")),
                        "output": str(msg.get("output") or "")[:MAX_PRINT_CHARS + 300],
                        "tool_calls": calls, "duration_ms": duration}
        except TimeoutError:
            return {"ok": False,
                    "error": (f"This code ran too long (over "
                              f"{timeout:g} seconds; timed out) and "
                              "was stopped. "
                              "It may have an endless loop "
                              "(while True with no break) or a long "
                              "sleep. Shorten it, or ask the model "
                              "for a version that finishes and "
                              "prints its result."),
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
