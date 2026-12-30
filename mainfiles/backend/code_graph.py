"""
Code map — multi-language codebase knowledge graph (graph-shaped,
Sangam-native; symbol-search layer's resolver rule + fingerprint gate).

Pipeline (the graph's shape, not its code — no NetworkX):
``extract -> validate -> build``, with a cache namespaced by
extractor version + schema version + grammar fingerprint.

Languages: Python via stdlib ``ast``; JS/TS via the pure-Python
scanner in :mod:`code_extract_js` (tree-sitter wheels are unavailable
in this environment — see that module's header; the cache namespace
records the extractor id so a future grammar swap invalidates).

Build-time resolution (symbol-search layer's rule, never guessed):
  same-file unique match  -> EXTRACTED
  cross-file unique match -> INFERRED
  ambiguous (2+ candidates) or unresolvable -> DROPPED + counted
  (``stats.dropped_ambiguous`` / ``stats.dropped_unresolved``,
  capped detail list in ``stats.dropped``)

Every symbol carries: kind, file, line, end_line (span), signature,
short name, qualname, ``exported``, ``body_hash`` (sha256 of the
definition text), and ``calls`` (resolved target symbol ids — this is
what the unified graph consumes; the old dead branch read
``sym["calls"]``/``sym["name"]`` that the old extractor never emitted).

Freshness (symbol-search layer's fingerprint gate): ``fingerprint_for`` records
``{file: [size, mtime_ns, sha256]}``. ``ensure_fresh_graph`` probes on
every call (stat only; only changed files are re-hashed) and rebuilds
on drift. A rebuild failure NEVER fails a query: the stale graph is
served with a warning string.

Backward compatibility: ``build_graph`` / ``explain`` / ``find_path``
keep their old signatures. Symbol ids changed from bare qualnames to
``<relpath>#<qualname>`` (the old keys collapsed same-name symbols
across files); ``explain``/``find_path`` resolve by exact id, unique
qualname, or unique suffix — and return the candidate list instead
of silently collapsing when a name is ambiguous.
"""
from __future__ import annotations

import ast
import asyncio
import hashlib
import os
import threading
import time
from pathlib import Path

from .code_extract_js import JS_EXTRACTOR_ID, extract_js_file

SCHEMA_VERSION = 1
# OPT-1 (D-OPT1-2): v3 — the skip rules below changed what the graph
# contains (vendored/minified files are no longer indexed), so the
# cache namespace changes and a vendor-polluted graph can never be
# served as fresh.
EXTRACTOR_VERSION = "codegraph-v3"
CACHE_NAMESPACE = f"v{SCHEMA_VERSION}-{EXTRACTOR_VERSION}-js:{JS_EXTRACTOR_ID}"
VALID_CONFIDENCES = {"EXTRACTED", "INFERRED", "AMBIGUOUS"}

JS_SUFFIXES = {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx"}
PY_SUFFIXES = {".py"}
# OPT-1 (D-OPT1-2): the graph maps Sangam's own code. Any directory
# named ``vendor`` is third-party code (batch 8 vendored the CDN
# rendering libs under ``mainfiles/frontend/js/vendor/``) and is
# pruned wholesale, like ``node_modules``.
SKIP_DIRS = {"__pycache__", ".venv", "node_modules", ".git", "dist", "build", ".next", "vendor"}
# OPT-1 (D-OPT1-2): minified/generated-file guards. Grounded in the
# repo itself: the largest first-party source file is 160 KB
# (``chat.js``) and the longest first-party line is 1,024 chars, so a
# 1 MiB file cap is ~6x and a 100,000-char line cap is ~100x above
# any hand-written source; the 2.9 MB single-line ``mermaid.min.js``
# that cost ~78-97 s in the extractor is orders of magnitude beyond
# both. Files skipped by these rules are counted in ``stats``, never
# silently dropped.
MINIFIED_STEM_SUFFIX = ".min"
MAX_INDEXED_FILE_BYTES = 2_097_152  # 2 MiB (P47: spreadsheet.py 787,798 B)
MAX_INDEXED_LINE_CHARS = 100_000

MODULE_CALLER = "<module>"


def _workspace() -> Path:
    from .tools.builtin import _get_workspace_root
    return _get_workspace_root()


def _symbol_id(rel: str, qualname: str) -> str:
    return f"{rel}#{qualname}"


def _file_id(rel: str) -> str:
    return f"file:{rel}"


# ------------------------------------------------------------------ Python
class _PyVisitor(ast.NodeVisitor):
    def __init__(self, file: str, lines: list[str], tree: ast.AST):
        self.file = file
        self.lines = lines
        self.tree = tree
        self.defs: list[dict] = []
        self.calls: list[tuple[str, str, int]] = []  # (caller, callee, line)
        self.imports: list[dict] = []
        self._stack: list[str] = []
        self._all: set[str] | None = None

    def _name(self, node) -> str:
        parts = []
        while isinstance(node, ast.Attribute):
            parts.append(node.attr)
            node = node.value
        if isinstance(node, ast.Name):
            parts.append(node.id)
        return ".".join(reversed(parts))

    def _signature(self, node) -> str:
        try:
            args = ast.unparse(node.args)
        except Exception:
            args = ""
        sig = f"{node.name}({args})"
        try:
            if node.returns is not None:
                sig += f" -> {ast.unparse(node.returns)}"
        except Exception:
            pass
        return sig[:300]

    def _record(self, node, kind: str, bases: list[str] | None = None):
        qn = ".".join([*self._stack, node.name])
        top_level = len(self._stack) == 0
        segment = None
        try:
            segment = ast.get_source_segment("\n".join(self.lines), node)
        except Exception:
            segment = None
        if segment is None:
            segment = "\n".join(self.lines[node.lineno - 1:getattr(node, "end_lineno", node.lineno) or node.lineno])
        exported = top_level and not node.name.startswith("_")
        self.defs.append({
            "name": node.name, "qualname": qn, "kind": kind,
            "line": node.lineno,
            "end_line": getattr(node, "end_lineno", None) or node.lineno,
            "signature": self._signature(node) if kind in ("function", "method") else f"class {node.name}",
            "exported": exported,
            "body_hash": hashlib.sha256(segment.encode("utf-8")).hexdigest(),
            "bases": bases or [],
        })

    def visit_FunctionDef(self, node):
        kind = "method" if self._stack else "function"
        self._record(node, kind)
        self._stack.append(node.name)
        self.generic_visit(node)
        self._stack.pop()

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_ClassDef(self, node):
        bases = [self._name(b) for b in node.bases if self._name(b)]
        self._record(node, "class", bases=bases)
        self._stack.append(node.name)
        self.generic_visit(node)
        self._stack.pop()

    def visit_Call(self, node):
        callee = self._name(node.func)
        caller = ".".join(self._stack) or MODULE_CALLER
        if callee:
            self.calls.append((caller, callee, node.lineno))
        self.generic_visit(node)

    def visit_Import(self, node):
        for a in node.names:
            self.imports.append({"module": a.name,
                                 "names": [a.asname or a.name.split(".")[0]],
                                 "line": node.lineno})

    def visit_ImportFrom(self, node):
        if node.module:
            names = [a.asname or a.name for a in node.names]
            self.imports.append({"module": node.module, "names": names,
                                 "line": node.lineno, "level": node.level or 0})


def _extract_python(rel: str, text: str) -> dict:
    lines = text.split("\n")
    tree = ast.parse(text)
    v = _PyVisitor(rel, lines, tree)
    v.visit(tree)
    # __all__ marks exports explicitly.
    all_names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id == "__all__" \
                        and isinstance(node.value, (ast.List, ast.Tuple)):
                    for elt in node.value.elts:
                        if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                            all_names.add(elt.value)
    if all_names:
        for d in v.defs:
            if d["qualname"] in all_names:
                d["exported"] = True
    return {"defs": v.defs, "calls": v.calls,
            "imports": [{k: imp[k] for k in ("module", "names", "line") if k in imp}
                        for imp in v.imports]}


# ------------------------------------------------------------------ discovery
def discover_files_with_skips(root: Path) -> tuple[list[Path], dict]:  # noqa: PLR0912
    """Like :func:`discover_files` but also reports what was skipped
    (OPT-1, D-OPT1-2): pruned ``SKIP_DIRS`` trees, ``*.min.*`` files,
    and files over :data:`MAX_INDEXED_FILE_BYTES`. Returns
    ``(files, {"dirs": [...], "files": [...], "minified": n,
    "oversize": n})`` with relative POSIX paths, capped lists
    downstream in ``build_graph`` stats."""
    if any(part in SKIP_DIRS for part in root.parts):
        return [], {"dirs": [root.as_posix()], "files": [],
                    "minified": 0, "oversize": 0}
    resolved_root = root.resolve()
    found: list[Path] = []
    skipped_files: list[str] = []
    skipped_dirs: list[str] = []
    minified = 0
    oversize = 0
    for folder, dirs, names in os.walk(root):
        current = Path(folder)
        descend = []
        for name in dirs:
            child = current / name
            if name in SKIP_DIRS:
                skipped_dirs.append(child.relative_to(root).as_posix())
                continue
            try:
                # Skip aliases (including junctions) before entering the tree.
                if child.resolve() != resolved_root / child.relative_to(root):
                    continue
                if (child / "pyvenv.cfg").is_file():
                    continue
            except (OSError, RuntimeError):
                continue
            descend.append(name)
        dirs[:] = descend

        for name in names:
            path = current / name
            if path.suffix not in PY_SUFFIXES and path.suffix not in JS_SUFFIXES:
                continue
            try:
                if not (path.is_file() and path.resolve().is_relative_to(resolved_root)):
                    continue
            except (OSError, RuntimeError):
                continue
            rel = path.relative_to(root).as_posix()
            # OPT-1: minified files are third-party/generated code, never
            # Sangam's own; the JS scanner's cost explodes on them.
            if path.stem.endswith(MINIFIED_STEM_SUFFIX):
                minified += 1
                skipped_files.append(rel)
                continue
            try:
                if path.stat().st_size > MAX_INDEXED_FILE_BYTES:
                    oversize += 1
                    skipped_files.append(rel)
                    continue
            except OSError:
                continue
            found.append(path)
    return sorted(found), {"dirs": sorted(skipped_dirs),
                           "files": sorted(skipped_files),
                           "minified": minified, "oversize": oversize}


def discover_files(root: Path) -> list[Path]:
    """Find source files in deterministic order, pruning excluded trees."""
    return discover_files_with_skips(root)[0]


def _extract_file_with_reason(path: Path, rel: str) -> tuple[dict | None, str | None]:
    """(extraction, skip_reason). ``skip_reason`` is ``"long-line"``
    when a file whose longest line exceeds
    :data:`MAX_INDEXED_LINE_CHARS` is skipped (OPT-1, D-OPT1-2:
    catches minified files not named ``*.min.*``); ``None`` otherwise.
    Unreadable/unparseable files return ``(None, None)`` as before."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None, None
    if max((len(line) for line in text.split("\n")), default=0) > MAX_INDEXED_LINE_CHARS:
        return None, "long-line"
    try:
        if path.suffix in PY_SUFFIXES:
            return _extract_python(rel, text), None
        return extract_js_file(rel, text), None
    except (SyntaxError, ValueError, RecursionError):
        return None, None


# ------------------------------------------------------------------ resolution
def _resolve_call(caller_file: str, callee: str, by_short: dict, by_qual: dict,
                  file_symbols: dict) -> tuple[str | None, str | None]:
    """symbol-search layer's rule. Returns (target_id, confidence) or (None, reason).

    Owner-qualified exact match in the same file wins first; then
    same-file unique short-name (EXTRACTED); then cross-file unique
    (INFERRED); anything else is dropped, never guessed.
    """
    parts = callee.split(".")
    short = parts[-1]
    cands = by_short.get(short, [])
    if not cands:
        return None, "unresolved"
    # Owner-qualified: qualname == dotted callee, same file first.
    if len(parts) >= 2:
        exact = [c for c in cands if c["qualname"] == callee]
        if exact:
            same = [c for c in exact if c["file"] == caller_file]
            if len(same) == 1:
                return same[0]["id"], "EXTRACTED"
            if len(exact) == 1:
                return exact[0]["id"], "INFERRED"
            return None, "ambiguous"
        suffix = [c for c in cands if c["qualname"].endswith("." + callee)]
        if suffix:
            same = [c for c in suffix if c["file"] == caller_file]
            if len(same) == 1:
                return same[0]["id"], "EXTRACTED"
            if len(suffix) == 1:
                return suffix[0]["id"], "INFERRED"
            return None, "ambiguous"
    same_file = [c for c in cands if c["file"] == caller_file]
    if len(same_file) == 1:
        return same_file[0]["id"], "EXTRACTED"
    if len(same_file) > 1:
        return None, "ambiguous"
    if len(cands) == 1:
        return cands[0]["id"], "INFERRED"
    return None, "ambiguous"


def _resolve_import(module: str, importer_file: str, file_index: dict) -> str | None:
    """Map an imported module string to a scanned file id, or None.

    Handles relative imports (./x, ../x), bare stems, and dotted
    paths (a.b -> a/b.py or a/b/__init__.py / index.js).
    """
    import posixpath
    if module.startswith("."):
        base = posixpath.dirname(importer_file)
        cand = posixpath.normpath(posixpath.join(base, module))
        # A relative import may already carry its extension
        # ("./utils.js") — try it as-is before appending one.
        if cand in file_index:
            return file_index[cand]
        for tail in ("", "/__init__", "/index"):
            for ext in (".py", ".js", ".ts", ".tsx", ".jsx", ".mjs"):
                hit = file_index.get(cand + tail + ext)
                if hit:
                    return hit
        return None
    dotted = module.replace(".", "/")
    if dotted in file_index:
        return file_index[dotted]
    for tail in ("", "/__init__", "/index"):
        for ext in (".py", ".js", ".ts", ".tsx", ".jsx", ".mjs"):
            hit = file_index.get(dotted + tail + ext)
            if hit:
                return hit
    stem = module.split(".")[-1]
    hits = [fid for rel, fid in file_index.items()
            if rel.rsplit("/", 1)[-1].rsplit(".", 1)[0] == stem]
    if len(hits) == 1:
        return hits[0]
    return None


# ------------------------------------------------------------------ build
def build_graph(root: Path | str | None = None, max_files: int = 500,  # noqa: PLR0912, PLR0915
                progress: object = None) -> dict:
    """Build the symbol graph for Python + JS/TS files under root.

    Extract -> validate -> build. Raises ValueError only if the
    finished graph fails the schema gate (a bug, not a data problem:
    unparseable files are skipped, never fatal). ``progress``, when
    given, is called as ``progress(done, total)`` after each file is
    extracted (OPT-1: background builds report progress).
    """
    root = Path(root) if root is not None else _workspace()
    all_files, skips = discover_files_with_skips(root)
    capped = len(all_files) > max_files
    files = all_files[:max_files]
    fingerprint = fingerprint_for(root, files)

    raw: dict[str, dict] = {}  # rel -> extraction
    skipped_long_line = 0
    skipped_long_line_files: list[str] = []
    for i, p in enumerate(files):
        # POSIX separators: graph ids, fingerprints, and layer prefixes
        # (e.g. "app/") are compared as forward-slash strings, so the
        # rel path must be identical on every OS.
        rel = p.relative_to(root).as_posix()
        ext, skip_reason = _extract_file_with_reason(p, rel)
        if skip_reason == "long-line":
            skipped_long_line += 1
            skipped_long_line_files.append(rel)
        elif ext is not None:
            raw[rel] = ext
        if progress is not None:
            progress(i + 1, len(files))

    symbols: dict[str, dict] = {}
    file_nodes: list[dict] = []
    by_short: dict[str, list[dict]] = {}
    file_symbols: dict[str, list[str]] = {}
    for rel, ext in raw.items():
        lang = "python" if rel.endswith(".py") else "javascript"
        file_nodes.append({"id": _file_id(rel), "path": rel, "language": lang})
        for d in ext["defs"]:
            sid = _symbol_id(rel, d["qualname"])
            rec = {"name": d["name"], "qualname": d["qualname"],
                   "kind": d["kind"], "file": rel, "line": d["line"],
                   "end_line": d["end_line"], "signature": d["signature"],
                   "exported": d["exported"], "body_hash": d["body_hash"],
                   "bases": d.get("bases", []),
                   "calls": []}
            symbols[sid] = rec
            by_short.setdefault(d["name"], []).append({**rec, "id": sid})
            file_symbols.setdefault(rel, []).append(sid)

    file_index = {rel: _file_id(rel) for rel in raw}
    edges: list[dict] = []
    dropped: list[dict] = []
    dropped_ambiguous = 0
    dropped_unresolved = 0
    dropped_extends = 0
    for rel, ext in raw.items():
        for d in ext["defs"]:
            edges.append({"from": _file_id(rel), "to": _symbol_id(rel, d["qualname"]),
                          "type": "contains", "confidence": "EXTRACTED", "file": rel})
            # Batch 13: extends edges (symbol-search layer's implements/extends family,
            # Python classes only — the JS scanner does not record bases).
            # Same no-guessing rule as calls: unique resolution only.
            for base in d.get("bases", []):
                target, conf = _resolve_call(rel, base, by_short, {}, file_symbols)
                if target is None:
                    dropped_extends += 1
                    continue
                edges.append({"from": _symbol_id(rel, d["qualname"]), "to": target,
                              "type": "extends", "confidence": conf, "file": rel,
                              "line": d["line"]})
        for caller_qn, callee, line in ext["calls"]:
            caller_id = _symbol_id(rel, caller_qn) if caller_qn != MODULE_CALLER \
                else f"{_file_id(rel)}#{MODULE_CALLER}"
            target, conf = _resolve_call(rel, callee, by_short, {}, file_symbols)
            if target is None:
                if conf == "ambiguous":
                    dropped_ambiguous += 1
                else:
                    dropped_unresolved += 1
                if len(dropped) < 200:
                    dropped.append({"caller": caller_id, "callee": callee,
                                    "file": rel, "line": line, "reason": conf})
                continue
            edges.append({"from": caller_id, "to": target, "type": "calls",
                          "confidence": conf, "file": rel, "line": line})
            if caller_qn != MODULE_CALLER and target not in symbols[caller_id]["calls"]:
                symbols[caller_id]["calls"].append(target)
        for imp in ext["imports"]:
            mod = imp["module"]
            target_file = _resolve_import(mod, rel, file_index)
            if target_file:
                edges.append({"from": _file_id(rel), "to": target_file,
                              "type": "imports", "confidence": "EXTRACTED",
                              "file": rel, "line": imp.get("line")})
            else:
                edges.append({"from": _file_id(rel), "to": f"module:{mod}",
                              "type": "imports", "confidence": "INFERRED",
                              "file": rel, "line": imp.get("line")})

    languages: dict[str, int] = {}
    for rel in raw:
        languages["python" if rel.endswith(".py") else "javascript"] = \
            languages.get("python" if rel.endswith(".py") else "javascript", 0) + 1

    graph = {
        "files": len(raw),
        "symbols": symbols,
        "edges": edges,
        "file_nodes": file_nodes,
        "schema_version": SCHEMA_VERSION,
        "extractor_version": EXTRACTOR_VERSION,
        "cache_namespace": CACHE_NAMESPACE,
        "fingerprint": fingerprint,
        "stats": {
            "max_files": max_files,
            "files_scanned": len(all_files),
            "files_capped": capped,
            "symbols": len(symbols),
            "edges": len(edges),
            "dropped_ambiguous": dropped_ambiguous,
            "dropped_unresolved": dropped_unresolved,
            "dropped_extends": dropped_extends,
            "dropped": dropped,
            # OPT-1 (D-OPT1-2): skipped files are counted, never silent.
            # ``skipped_minified`` covers ``*.min.*`` names;
            # ``skipped_long_line`` covers minified files not named so;
            # ``skipped_oversize`` covers files over 1 MiB;
            # ``skipped_dirs`` lists pruned ``SKIP_DIRS`` trees.
            "skipped_minified": skips["minified"],
            "skipped_long_line": skipped_long_line,
            "skipped_oversize": skips["oversize"],
            "skipped_dirs": skips["dirs"][:200],
            "skipped_files": (skips["files"] + skipped_long_line_files)[:200],
            "languages": languages,
        },
    }
    validate_graph(graph)
    return graph


# ------------------------------------------------------------------ validate
def validate_graph(graph: dict) -> None:
    """the code graph-style schema gate. Raises ValueError listing every
    violation; an invalid confidence is an error, not a warning."""
    errors: list[str] = []
    for sid, sym in (graph.get("symbols") or {}).items():
        for field in ("name", "kind", "file", "line", "signature", "body_hash"):
            if field not in sym:
                errors.append(f"symbol {sid}: missing {field}")
        if sym.get("kind") not in ("function", "method", "class", "type", "constant", "variable"):
            errors.append(f"symbol {sid}: bad kind {sym.get('kind')!r}")
    sym_ids = set((graph.get("symbols") or {}).keys())
    file_ids = {n["id"] for n in graph.get("file_nodes") or []}
    for i, e in enumerate(graph.get("edges") or []):
        for field in ("from", "to", "type", "confidence"):
            if field not in e:
                errors.append(f"edge {i}: missing {field}")
        if e.get("confidence") not in VALID_CONFIDENCES:
            errors.append(f"edge {i}: invalid confidence {e.get('confidence')!r}")
        if e.get("type") not in ("calls", "imports", "contains", "extends"):
            errors.append(f"edge {i}: bad type {e.get('type')!r}")
        if e.get("type") == "calls" and e.get("to") not in sym_ids:
            errors.append(f"edge {i}: calls target not a symbol: {e.get('to')!r}")
        if e.get("type") == "contains" and e.get("from") not in file_ids:
            errors.append(f"edge {i}: contains source not a file node: {e.get('from')!r}")
    if errors:
        raise ValueError("code graph failed schema gate: " + "; ".join(errors[:20]))


# ------------------------------------------------------------------ fingerprint
def _file_fingerprint(path: Path) -> list:
    st = path.stat()
    # FIX33-D: stream the hash — a huge generated/minified source
    # file was loaded whole per fingerprint probe. Digest identical.
    hasher = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            hasher.update(chunk)
    return [st.st_size, st.st_mtime_ns, hasher.hexdigest()]


def fingerprint_for(root: Path, files: list[Path] | None = None) -> dict:
    """{rel: [size, mtime_ns, sha256]} for every selected source file."""
    root = Path(root)
    fp: dict[str, list] = {}
    for p in files if files is not None else discover_files(root):
        try:
            rel = p.relative_to(root).as_posix()
            fp[rel] = _file_fingerprint(p)
        except OSError:
            continue
    return fp


def probe_fingerprint(
    root: Path, old_fp: dict | None = None, *, max_files: int | None = None,
) -> tuple[dict, dict]:
    """Stat-only probe; only size/mtime-moved files are re-hashed
    (symbol-search layer's ~3ms probe shape). Returns (new_fp, drift)."""
    root = Path(root)
    old_fp = old_fp or {}
    new_fp: dict[str, list] = {}
    added, removed, changed = [], [], []
    for p in discover_files(root)[:max_files]:
        rel = p.relative_to(root).as_posix()
        try:
            st = p.stat()
        except OSError:
            continue
        old = old_fp.get(rel)
        if old and old[0] == st.st_size and old[1] == st.st_mtime_ns:
            new_fp[rel] = old
        else:
            try:
                new_fp[rel] = _file_fingerprint(p)
            except OSError:
                continue
            if old is None:
                added.append(rel)
            else:
                changed.append(rel)
    removed = [rel for rel in old_fp if rel not in new_fp]
    return new_fp, {"added": sorted(added), "removed": sorted(removed),
                    "changed": sorted(changed)}


def check_freshness(root: Path | str | None, graph: dict | None) -> dict:
    """Diff the live tree against a graph's stored fingerprint.

    Never builds; never raises on a missing/unreadable tree (reports
    ``error`` and ``fresh=False`` instead).
    """
    if graph is None:
        return {"fresh": False, "added": [], "removed": [], "changed": [],
                "error": "no graph to check against"}
    try:
        root = Path(root) if root is not None else _workspace()
        max_files = (graph.get("stats") or {}).get("max_files")
        _new_fp, drift = probe_fingerprint(root, graph.get("fingerprint") or {}, max_files=max_files)
    except Exception as exc:  # noqa: BLE001 — freshness must never crash callers
        return {"fresh": False, "added": [], "removed": [], "changed": [],
                "error": str(exc)}
    drift["fresh"] = not (drift["added"] or drift["removed"] or drift["changed"])
    drift["stale"] = not drift["fresh"]
    return drift


# ------------------------------------------------------------------ cache
# P18-PERF (RSS): one graph per root was kept forever — a long-lived
# server asked about many roots (each up to 500 files of symbols)
# grew without bound on a weak laptop. Bounded LRU: an evicted root
# simply rebuilds on next use, exactly like a cold start.
# SANGAM_CODE_GRAPH_CACHE_MAX overrides the bound (0 = unbounded,
# the old behaviour, as a kill switch).
_CACHE: dict[str, dict] = {}
_CACHE_LOCK = threading.Lock()


def _cache_key(root: Path) -> str:
    return f"{CACHE_NAMESPACE}::{root.resolve()}"


def _cache_max() -> int:
    try:
        return int(os.environ.get("SANGAM_CODE_GRAPH_CACHE_MAX", "8"))
    except ValueError:
        return 8


def _cache_put(key: str, graph: dict) -> None:
    with _CACHE_LOCK:
        _CACHE.pop(key, None)
        _CACHE[key] = graph
        limit = _cache_max()
        if limit > 0:
            while len(_CACHE) > limit:
                _CACHE.pop(next(iter(_CACHE)))


def _cache_touch(key: str) -> None:
    with _CACHE_LOCK:
        graph = _CACHE.pop(key, None)
        if graph is not None:
            _CACHE[key] = graph


def ensure_fresh_graph(root: Path | str | None = None, max_files: int = 500):
    """(graph, warning|None). Rebuilds on fingerprint drift; on ANY
    rebuild failure the stale graph is served with a warning — a
    rebuild failure must never fail a query (symbol-search layer's 'never fatal')."""
    root = Path(root) if root is not None else _workspace()
    key = _cache_key(root)
    cached = _CACHE.get(key)
    if cached is None or (cached.get("stats") or {}).get("max_files") != max_files:
        try:
            graph = build_graph(root, max_files=max_files)
        except Exception as exc:  # noqa: BLE001
            return None, f"code graph build failed and no cached graph exists: {exc}"
        _cache_put(key, graph)
        return graph, None
    drift = check_freshness(root, cached)
    if drift.get("fresh"):
        _cache_touch(key)
        return cached, None
    try:
        graph = build_graph(root, max_files=max_files)
    except Exception as exc:  # noqa: BLE001
        return cached, (f"code graph rebuild failed ({exc}); serving stale "
                        f"graph ({len(drift['added'])} added, "
                        f"{len(drift['removed'])} removed, "
                        f"{len(drift['changed'])} changed)")
    _cache_put(key, graph)
    return graph, None


def invalidate_cache(root: Path | str | None = None) -> None:
    if root is None:
        _CACHE.clear()
    else:
        _CACHE.pop(_cache_key(Path(root)), None)


def cached_graph(root: Path | str | None = None) -> dict | None:
    """The last built graph for this root, or None — WITHOUT probing
    or rebuilding. This is what graph/check diffs against."""
    root = Path(root) if root is not None else _workspace()
    return _CACHE.get(_cache_key(root))


# ------------------------------------------------------------------ background builds (OPT-1, D-OPT1-1)
# A cold build must never run on the event loop, and a stale graph
# must be served immediately while the rebuild runs behind it.
# Background builds run in plain daemon threads (no event-loop
# coupling, so sync callers can trigger them too) and are
# single-flight per cache key. ``_BUILD_STATE`` is the progress
# surface ``GET /code-graph/status`` reads.
_BUILD_STATE: dict[str, dict] = {}
_BUILD_THREADS: dict[str, threading.Thread] = {}
# RLock, not Lock: request_background_build() reads the status (which
# takes this lock) while holding it — a plain Lock self-deadlocks
# there (caught by test_background_build_is_single_flight).
_BUILD_LOCK = threading.RLock()
_ASYNC_BUILD_LOCKS: dict[str, asyncio.Lock] = {}
# FIX11-PERF: build state/thread records are pruned to this bound
# (oldest finished first; a building root is never evicted). The
# registries otherwise grew one entry per root ever queried, for
# the life of the desktop process. An evicted root's status reads
# idle/ready-from-cache exactly as a never-built root's does.
_MAX_BUILD_RECORDS = 32


def _prune_build_records(keep_key: str | None = None) -> None:
    """Caller holds _BUILD_LOCK."""
    for registry in (_BUILD_STATE, _BUILD_THREADS):
        while len(registry) > _MAX_BUILD_RECORDS:
            victim = next(
                (k for k in registry
                 if k != keep_key
                 and (_BUILD_STATE.get(k) or {}).get("status")
                 != "building"
                 and not (_BUILD_THREADS.get(k)
                          and _BUILD_THREADS[k].is_alive())),
                None)
            if victim is None:
                break
            registry.pop(victim, None)


def graph_build_status(root: Path | str | None = None) -> dict:
    """Build state for this root, without starting anything:
    ``status`` is ``idle`` (never built), ``building``, ``ready`` or
    ``failed``; ``files_done``/``files_total`` track an in-flight
    build; ``files``/``symbols`` describe the cached graph when ready."""
    root = Path(root) if root is not None else _workspace()
    key = _cache_key(root)
    with _BUILD_LOCK:
        state = dict(_BUILD_STATE.get(key) or {})
    cached = _CACHE.get(key)
    if state.get("status") == "building":
        state["elapsed_s"] = round(time.time() - state.get("started_at", time.time()), 2)
        return state
    if cached is not None:
        state.setdefault("status", "ready")
        state["files"] = cached.get("files", 0)
        state["symbols"] = len(cached.get("symbols") or {})
        return state
    if not state:
        return {"status": "idle", "files_done": 0, "files_total": 0}
    return state


def request_background_build(root: Path | str | None = None,
                             max_files: int = 500) -> dict:
    """Start a background (daemon-thread) rebuild for this root unless
    one is already running, and return its status. Never raises, never
    blocks: a failed build is recorded in the status, and the previous
    cached graph (if any) stays served. Safe to call from sync code
    and from async handlers alike."""
    root = Path(root) if root is not None else _workspace()
    key = _cache_key(root)
    with _BUILD_LOCK:
        thread = _BUILD_THREADS.get(key)
        if thread is not None and thread.is_alive():
            return graph_build_status(root)
        state: dict = {"status": "building", "started_at": time.time(),
                       "files_done": 0, "files_total": 0, "error": None}
        _BUILD_STATE[key] = state

        def _run() -> None:
            def _progress(done: int, total: int) -> None:
                with _BUILD_LOCK:
                    state = _BUILD_STATE.get(key)
                    if state is not None:
                        state["files_done"] = done
                        state["files_total"] = total
            try:
                graph = build_graph(root, max_files=max_files, progress=_progress)
            except Exception as exc:  # noqa: BLE001 — a failed background
                # build must never take the server down with it.
                with _BUILD_LOCK:
                    state = _BUILD_STATE.pop(key, {})
                    state.update(
                        {"status": "failed", "finished_at": time.time(),
                         "error": str(exc)})
                    _BUILD_STATE[key] = state
                    _prune_build_records(keep_key=key)
                return
            _cache_put(key, graph)
            with _BUILD_LOCK:
                state = _BUILD_STATE.pop(key, {})
                state.update(
                    {"status": "ready", "finished_at": time.time(),
                     "files_done": state.get("files_total", 0),
                     "files": graph.get("files", 0),
                     "symbols": len(graph.get("symbols") or {})})
                _BUILD_STATE[key] = state
                _prune_build_records(keep_key=key)

        thread = threading.Thread(target=_run, name=f"code-graph-build:{key}",
                                  daemon=True)
        _BUILD_THREADS[key] = thread
        _prune_build_records(keep_key=key)
        thread.start()
        return dict(state)


async def ensure_fresh_graph_async(root: Path | str | None = None,
                                   max_files: int = 500,
                                   build_fn=None):
    """Async twin of :func:`ensure_fresh_graph` (OPT-1, D-OPT1-1).

    Same ``(graph, warning|None)`` contract, but a build never runs
    on the event loop: cached + fresh returns at once; cached + stale
    returns the stale graph at once and rebuilds in the background;
    no cached graph builds in ``asyncio.to_thread`` (the caller waits
    for the seconds-scale build, the loop stays free) with a per-root
    lock so concurrent cold callers share one build. ``build_fn``
    (default: the sync :func:`ensure_fresh_graph`) is the cold-path
    builder, resolved by the caller — route modules pass their own
    module-level name so test monkeypatching of it keeps working."""
    root = Path(root) if root is not None else _workspace()
    key = _cache_key(root)
    cached = _CACHE.get(key)
    if cached is not None and (cached.get("stats") or {}).get("max_files") == max_files:
        drift = await asyncio.to_thread(check_freshness, root, cached)
        if drift.get("fresh"):
            return cached, None
        request_background_build(root, max_files=max_files)
        return cached, ("code graph is stale; a rebuild is running in "
                        "the background")
    lock = _ASYNC_BUILD_LOCKS.setdefault(key, asyncio.Lock())
    try:
        async with lock:
            cached = _CACHE.get(key)
            if cached is not None and (cached.get("stats") or {}).get("max_files") == max_files:
                drift = await asyncio.to_thread(check_freshness, root, cached)
                if drift.get("fresh"):
                    return cached, None
                request_background_build(root, max_files=max_files)
                return cached, ("code graph is stale; a rebuild is running in "
                                "the background")
            # A background build (startup warm-up, /code-graph/files, or
            # another stale caller) may already be running for this root:
            # wait for that one build instead of starting a second build
            # on the same contended CPU — the loop stays free while
            # polling, and the caller gets the fresh graph as soon as the
            # running build lands.
            thread = _BUILD_THREADS.get(key)
            if thread is not None and thread.is_alive():
                while thread.is_alive():
                    await asyncio.sleep(0.05)
                cached = _CACHE.get(key)
                if cached is not None and (cached.get("stats") or {}).get("max_files") == max_files:
                    return cached, None
                # The background build failed; fall through to the builder
                # below so the caller still gets an honest error.
            builder = build_fn or ensure_fresh_graph
            # Positional: a monkeypatched builder may name the parameter
            # differently (the stab7 503 test uses ``_max_files``).
            graph, warning = await asyncio.to_thread(builder, root, max_files)
            return graph, warning
    finally:
        # FIX11-PERF: forget idle locks (artifact-kv precedent) —
        # one entry per root ever built otherwise. Fetch+acquire
        # has no await between them, so an unlocked lock with no
        # waiters has no other holder-to-be.
        if (not lock.locked()
                and not getattr(lock, "_waiters", None)
                and _ASYNC_BUILD_LOCKS.get(key) is lock):
            _ASYNC_BUILD_LOCKS.pop(key, None)


# ------------------------------------------------------------------ queries
def resolve_symbol(name: str, graph: dict) -> tuple[str | None, list[str] | None]:
    """Resolve a user-supplied name to a symbol id.

    Returns (id, None) on success; (None, [candidates]) when ambiguous;
    (None, None) when not found. Never silently picks first match.
    """
    syms = graph["symbols"]
    if name in syms:
        return name, None
    # FIX27-B: one pass over the symbol table (was two full scans,
    # each re-indexing syms[k] per symbol).
    exact_qn: list[str] = []
    suffix: list[str] = []
    dotted = "." + name
    for key, symbol in syms.items():
        qualname = symbol["qualname"]
        if qualname == name:
            exact_qn.append(key)
            suffix.append(key)
        elif qualname.endswith(dotted) or symbol["name"] == name:
            suffix.append(key)
    if len(exact_qn) == 1:
        return exact_qn[0], None
    if len(exact_qn) > 1:
        return None, sorted(exact_qn)
    if len(suffix) == 1:
        return suffix[0], None
    if len(suffix) > 1:
        return None, sorted(suffix)
    return None, None


def explain(symbol: str, graph: dict) -> dict:
    """What is X, what calls it, what does it use?"""
    sid, cands = resolve_symbol(symbol, graph)
    if cands:
        return {"error": ("Ambiguous symbol — that name matches "
                          "more than one place in the code. Pick "
                          "the fuller name from the list."),
                "candidates": cands}
    if not sid:
        return {"error": ("Symbol not found in this code. Check "
                          "the spelling and try again.")}
    info = dict(graph["symbols"][sid])
    # FIX27-B: one pass over the edge list (was two full scans).
    caller_set: set[str] = set()
    callee_set: set[str] = set()
    for edge in graph["edges"]:
        if edge["type"] != "calls":
            continue
        if edge["to"] == sid:
            caller_set.add(edge["from"])
        if edge["from"] == sid:
            callee_set.add(edge["to"])
    callers = sorted(caller_set)
    callees = sorted(callee_set)
    return {"symbol": sid, **info,
            "called_by": callers[:20], "call_count": len(callers),
            "calls": callees[:20], "call_out_count": len(callees)}


def find_path(a: str, b: str, graph: dict, max_depth: int = 4) -> dict:
    """Trace how symbol A connects to symbol B (BFS over resolved call
    edges only — ``contains`` edges are deliberately excluded, or
    every file becomes a false hub)."""
    from collections import deque
    sa, ca = resolve_symbol(a, graph)
    sb, cb = resolve_symbol(b, graph)
    if ca:
        return {"error": ("Ambiguous symbol — the first name "
                          "matches more than one place in the "
                          "code. Pick the fuller name from the "
                          "list."),
                "candidates": ca}
    if cb:
        return {"error": ("Ambiguous symbol — the second name "
                          "matches more than one place in the "
                          "code. Pick the fuller name from the "
                          "list."),
                "candidates": cb}
    if not sa or not sb:
        return {"error": ("One of those names could not be "
                          "found in this code. Check the "
                          "spelling and try again.")}
    adj: dict[str, list[str]] = {}
    for e in graph["edges"]:
        if e["type"] == "calls":
            adj.setdefault(e["from"], []).append(e["to"])
    q = deque([(sa, [sa])])
    seen = {sa}
    while q:
        node, path = q.popleft()
        if node == sb:
            return {"path": path, "hops": len(path) - 1}
        if len(path) > max_depth:
            continue
        for nxt in adj.get(node, ()):
            if nxt not in seen:
                seen.add(nxt)
                q.append((nxt, [*path, nxt]))
    return {"path": [], "message": (
        "No connection between those names was found within "
        f"{max_depth} steps.")}
