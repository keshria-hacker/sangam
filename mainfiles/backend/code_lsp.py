"""
backend/code_lsp.py — LSP-lite over the code workspace (P8-MISC-1).

Definition / references / hover / completion / document symbols /
diagnostics / inlay hints without a language-server dependency:
Python via ast (exact), JS/TS via bounded regex (labelled as such).
Contained + secret-safe: every path goes through code_workspace's
resolve_contained, secret-like files are never read, scans are
bounded (files/bytes/results caps stated in every response).

This is deliberately NOT a full LSP implementation in-process; the
stdio server (mainfiles/lsp_server.py) speaks LSP JSON-RPC shapes
over these same functions so an editor can attach without packaging.
Ghost-text and next-edit live in the routes (model-backed, abstain
honestly); nothing here invents completions.
"""
from __future__ import annotations

import ast
import json
import os
import re
from pathlib import Path
from typing import Any

from .code_workspace import WorkspaceError, is_secret_name, resolve_contained

MAX_FILES = 500
MAX_FILE_BYTES = 512_000
MAX_RESULTS = 200
CODE_SUFFIXES = {".py", ".js", ".mjs", ".ts", ".tsx", ".jsx"}
_SKIP_DIRS = {".git", "node_modules", ".venv", ".venv-linux",
              "__pycache__", "vendor", "dist", "build"}
_WORD_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_JS_DEF_RE = re.compile(
    r"^\s*(?:export\s+)?(?:async\s+)?(?:function|class)\s+"
    r"([A-Za-z_$][\w$]*)|^\s*(?:export\s+)?(?:const|let|var)\s+"
    r"([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?(?:function|\()",
    re.MULTILINE)
PY_KEYWORDS = (
    "and as assert async await break class continue def del elif else "
    "except finally for from global if import in is lambda nonlocal "
    "not or pass raise return try while with yield True False None"
).split()
JS_KEYWORDS = (
    "async await break case catch class const continue default delete "
    "do else export extends finally for from function if import in "
    "instanceof let new of return static super switch this throw try "
    "typeof var void while yield true false null undefined"
).split()


def _read(root: Path, rel: str) -> str:
    path = resolve_contained(root, rel)
    if is_secret_name(rel):
        raise WorkspaceError(
            "That file may hold secrets, so Sangam will not "
            "read it.")
    if not path.is_file():
        raise WorkspaceError(
            "That file could not be found in the workspace. "
            "It may have been moved or deleted.")
    if path.stat().st_size > MAX_FILE_BYTES:
        raise WorkspaceError(
            "That file is too large to look through here. "
            "Open a smaller file.")
    return path.read_text(encoding="utf-8", errors="replace")


MAX_SCAN_BYTES = 32 * 1024 * 1024


def _iter_code_files(root: Path):
    # FIX26-B: sorted(rglob("*")) materialised every path in the
    # workspace — venv/node_modules included, skipped only after
    # enumeration — before the 500-file cap could bite. Prune
    # skip-dirs during the walk and sort only code candidates;
    # the yielded set/order (first MAX_FILES eligible in sorted
    # order) is identical.
    # SAFE-0 14a containment: symlinked files/dirs were followed by
    # the scan (a link inside the workspace to a file outside it
    # was read and quoted in references/hover), secret parity was
    # basename-only, and 500 x 512 KB could be read per request.
    # Now: no symlinks, resolved path must stay inside the root,
    # secret check on the relative path, total scan byte budget.
    root = Path(root).resolve()
    candidates: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames
                       if d not in _SKIP_DIRS
                       and not Path(dirpath, d).is_symlink()]
        for name in filenames:
            path = Path(dirpath) / name
            if path.suffix in CODE_SUFFIXES \
                    and not path.is_symlink() \
                    and not is_secret_name(
                        path.relative_to(root).as_posix()):
                candidates.append(path)
    candidates.sort()
    count = 0
    scanned = 0
    for path in candidates:
        if count >= MAX_FILES or scanned >= MAX_SCAN_BYTES:
            return
        try:
            resolved = path.resolve()
            if root not in resolved.parents:
                continue
            size = path.stat().st_size
            if path.is_file() and size <= MAX_FILE_BYTES:
                count += 1
                scanned += size
                yield path
        except OSError:
            continue


def _range(line: int, col: int, end_col: int) -> dict:
    """LSP range (0-based lines/characters)."""
    return {"start": {"line": line, "character": col},
            "end": {"line": line, "character": end_col}}


def _py_symbols(text: str) -> list[dict]:
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    lines = text.splitlines()
    out = []

    def visit(node, prefix=""):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef,
                                  ast.ClassDef)):
                kind = "class" if isinstance(child, ast.ClassDef) else "function"
                qual = f"{prefix}{child.name}"
                sig = lines[child.lineno - 1].strip()[:200] \
                    if child.lineno <= len(lines) else child.name
                out.append({
                    "name": child.name, "qualname": qual, "kind": kind,
                    "line": child.lineno - 1,
                    "character": child.col_offset,
                    "signature": sig,
                    "doc": (ast.get_docstring(child) or "")[:500],
                    "params": ([a.arg for a in child.args.args]
                               if isinstance(child, (ast.FunctionDef,
                                                     ast.AsyncFunctionDef))
                               else []),
                })
                visit(child, prefix=f"{qual}.")
            else:
                visit(child, prefix)

    visit(tree)
    return out


def _js_symbols(text: str) -> list[dict]:
    # P23-PERF: matches arrive in order; line/line-start advance
    # incrementally. Counting newlines from the start and slicing
    # the tail per symbol was quadratic (294 KB = 0.69 s CPU).
    out = []
    scanned_to = 0
    line = 0
    line_start = 0
    for match in _JS_DEF_RE.finditer(text):
        name = match.group(1) or match.group(2)
        if not name:
            continue
        segment = text[scanned_to:match.start()]
        newlines = segment.count("\n")
        if newlines:
            line += newlines
            line_start = scanned_to + segment.rfind("\n") + 1
        scanned_to = match.start()
        line_end = text.find("\n", line_start)
        out.append({"name": name, "qualname": name, "kind": "function",
                    "line": line,
                    "character": match.start() - line_start,
                    "signature": text[line_start:line_end
                                      if line_end != -1
                                      else len(text)].strip()[:200],
                    "doc": "", "params": []})
    return out


def symbols_for_text(rel: str, text: str) -> list[dict]:
    if rel.endswith(".py"):
        return _py_symbols(text)
    return _js_symbols(text)


def document_symbols(root: Path, rel: str) -> dict:
    text = _read(root, rel)
    syms = symbols_for_text(rel, text)
    return {"path": rel, "symbols": [
        {**s, "range": _range(s["line"], s["character"],
                              s["character"] + len(s["name"]))}
        for s in syms],
        "engine": "python-ast" if rel.endswith(".py") else "js-regex",
        "note": ("Exact AST symbols." if rel.endswith(".py") else
                 "Regex symbols for JS/TS — approximate, labelled.")}


def word_at(text: str, line: int, character: int) -> str:
    lines = text.splitlines()
    if not (0 <= line < len(lines)):
        return ""
    row = lines[line]
    character = max(0, min(character, len(row)))
    start = character
    while start > 0 and (row[start - 1].isalnum() or row[start - 1] == "_"):
        start -= 1
    end = character
    while end < len(row) and (row[end].isalnum() or row[end] == "_"):
        end += 1
    word = row[start:end]
    return word if _WORD_RE.fullmatch(word or "") else ""


def _resolve_word(root: Path, rel: str, line: int, character: int,
                  symbol: str) -> str:
    if symbol:
        if not _WORD_RE.fullmatch(symbol):
            raise WorkspaceError(
                "Write the name using only letters, numbers "
                "and underscores.")
        return symbol
    return word_at(_read(root, rel), line, character)


def definitions(root: Path, rel: str = "", line: int = 0,
                character: int = 0, symbol: str = "") -> dict:
    word = _resolve_word(root, rel, line, character, symbol)
    if not word:
        return {"symbol": "", "definitions": [],
                "note": "No identifier at that position."}
    found = []
    for path in _iter_code_files(root):
        if len(found) >= MAX_RESULTS:
            break  # FIX26-B: was break-inner only; kept parsing all files
        frel = str(path.relative_to(root))
        text = path.read_text(encoding="utf-8", errors="replace")
        if word not in text:
            continue  # a definition of `word` contains `word`
        for sym in symbols_for_text(frel, text):
            if sym["name"] == word or sym["qualname"] == word:
                found.append({
                    "path": frel, "name": sym["name"],
                    "qualname": sym["qualname"], "kind": sym["kind"],
                    "signature": sym["signature"], "doc": sym["doc"],
                    "range": _range(sym["line"], sym["character"],
                                    sym["character"] + len(sym["name"]))})
                if len(found) >= MAX_RESULTS:
                    break
    return {"symbol": word, "definitions": found,
            "note": (f"{len(found)} definition(s) in the workspace "
                     f"(scan capped at {MAX_FILES} files).")}


def references(root: Path, rel: str = "", line: int = 0,
               character: int = 0, symbol: str = "") -> dict:
    word = _resolve_word(root, rel, line, character, symbol)
    if not word:
        return {"symbol": "", "references": [],
                "note": "No identifier at that position."}
    pattern = re.compile(rf"\b{re.escape(word)}\b")
    found = []
    for path in _iter_code_files(root):
        frel = str(path.relative_to(root))
        text = path.read_text(encoding="utf-8", errors="replace")
        for lineno, row in enumerate(text.splitlines()):
            for match in pattern.finditer(row):
                found.append({
                    "path": frel,
                    "range": _range(lineno, match.start(), match.end()),
                    "preview": row.strip()[:160]})
                if len(found) >= MAX_RESULTS:
                    return {"symbol": word, "references": found,
                            "truncated": True,
                            "note": f"Capped at {MAX_RESULTS} references."}
    return {"symbol": word, "references": found, "truncated": False,
            "note": "Word-boundary occurrences (comments/strings included)."}


def hover(root: Path, rel: str = "", line: int = 0, character: int = 0,
          symbol: str = "") -> dict:
    result = definitions(root, rel, line, character, symbol)
    word = result["symbol"]
    if not result["definitions"]:
        return {"symbol": word, "hover": None,
                "note": "No definition found in this workspace."}
    first = result["definitions"][0]
    text = first["signature"]
    if first["doc"]:
        text += f"\n\n{first['doc']}"
    return {"symbol": word,
            "hover": {"contents": text, "path": first["path"],
                      "range": first["range"]},
            "definitions": len(result["definitions"])}


def completion(root: Path, rel: str, line: int = 0, character: int = 0,
               prefix: str = "") -> dict:
    text = _read(root, rel)
    if not prefix:
        prefix = word_at(text, line, character)
    items: dict[str, dict] = {}
    for path in _iter_code_files(root):
        frel = str(path.relative_to(root))
        ftext = path.read_text(encoding="utf-8", errors="replace")
        if prefix and prefix not in ftext:
            continue  # a symbol starting with `prefix` contains it
        for sym in symbols_for_text(frel, ftext):
            if sym["name"].startswith(prefix) and sym["name"] != prefix:
                items.setdefault(sym["name"], {
                    "label": sym["name"], "kind": sym["kind"],
                    "detail": f"{sym['signature']}  ({frel})"})
    keywords = PY_KEYWORDS if rel.endswith(".py") else JS_KEYWORDS
    for kw in keywords:
        if kw.startswith(prefix) and kw != prefix:
            items.setdefault(kw, {"label": kw, "kind": "keyword",
                                  "detail": "keyword"})
    ranked = sorted(items.values(), key=lambda i: i["label"])[:100]
    return {"prefix": prefix, "items": ranked,
            "note": "Workspace symbols + language keywords; no model."}


def diagnostics(root: Path, rel: str, text: str | None = None) -> dict:
    """Syntax diagnostics for one file (unsaved text wins when given).
    Python: compile errors. JSON: parse errors. JS/TS: no parser
    available locally — says so instead of faking a clean bill."""
    if is_secret_name(rel):
        raise WorkspaceError(
            "That file may hold secrets, so Sangam will not "
            "read it.")
    content = text if text is not None else _read(root, rel)
    problems: list[dict[str, Any]] = []
    if rel.endswith(".py"):
        try:
            compile(content, rel, "exec")
        except SyntaxError as exc:
            problems.append({
                "severity": "error", "message": exc.msg,
                "range": _range(max(0, (exc.lineno or 1) - 1),
                                max(0, (exc.offset or 1) - 1),
                                max(0, (exc.offset or 1) - 1) + 1),
                "source": "python-compile"})
        return {"path": rel, "diagnostics": problems,
                "engine": "python-compile"}
    if rel.endswith(".json"):
        try:
            json.loads(content)
        except json.JSONDecodeError as exc:
            problems.append({
                "severity": "error", "message": exc.msg,
                "range": _range(exc.lineno - 1, exc.colno - 1, exc.colno),
                "source": "json-parse"})
        return {"path": rel, "diagnostics": problems, "engine": "json-parse"}
    return {"path": rel, "diagnostics": [], "engine": "none",
            "note": ("No local JS/TS parser — diagnostics unavailable "
                     "for this file type, not a clean bill of health.")}


def inlay_hints(root: Path, rel: str) -> dict:
    """Parameter-name hints at Python call sites whose callee is
    defined in the workspace. Positional args only."""
    if not rel.endswith(".py"):
        return {"path": rel, "hints": [],
                "note": "Inlay hints are Python-only in LSP-lite."}
    text = _read(root, rel)
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return {"path": rel, "hints": [], "note": "File does not parse."}
    params_by_name: dict[str, list[str]] = {}
    for path in _iter_code_files(root):
        if path.suffix != ".py":
            continue
        for sym in _py_symbols(path.read_text(encoding="utf-8",
                                              errors="replace")):
            if sym["params"]:
                params_by_name.setdefault(sym["name"], sym["params"])
    hints = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.id if isinstance(func, ast.Name) else \
            func.attr if isinstance(func, ast.Attribute) else None
        params = params_by_name.get(name or "")
        if not params:
            continue
        # Skip a leading self/cls when the call is on an object.
        names = params[1:] if params and params[0] in ("self", "cls") \
            and isinstance(func, ast.Attribute) else params
        for arg, param in zip(node.args, names):
            if isinstance(arg, ast.Starred):
                break
            hints.append({
                "label": f"{param}:",
                "position": {"line": arg.lineno - 1,
                             "character": arg.col_offset},
                "callee": name})
            if len(hints) >= MAX_RESULTS:
                return {"path": rel, "hints": hints, "truncated": True}
    return {"path": rel, "hints": hints, "truncated": False}


def format_text(rel: str, text: str) -> dict:
    """Safe formatting only: trailing-whitespace trim + final
    newline. Real reformatting (black/prettier) is not bundled and
    AST-unparse would drop comments, so it is refused honestly."""
    if is_secret_name(rel):
        raise WorkspaceError(
            "That file may hold secrets, so Sangam will not "
            "read it.")
    lines = [row.rstrip() for row in text.splitlines()]
    while lines and not lines[-1]:
        lines.pop()
    formatted = "\n".join(lines) + "\n" if lines else ""
    return {"path": rel, "formatted": formatted,
            "changed": formatted != text,
            "note": ("Whitespace-only formatting. Full reformatting "
                     "needs a formatter Sangam does not bundle.")}
