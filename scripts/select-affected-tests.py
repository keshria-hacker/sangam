#!/usr/bin/env python3
"""select-affected-tests.py — change-aware test selection over Sangam's
code graph (stabilisation batch 11, D-STAB11-2; register row A6).

Idea adapted from DeusData/codebase-memory-mcp "Smart CI" change-aware
test selection (idea only; no code copied — its own narrowing is C/C++
only and returns ``run_all`` for this repo, so the selection is
reimplemented natively over Sangam's existing ``code_graph`` +
``code_graph_queries.impact_analysis``).

Given a set of changed files, pick the test files that cover them:

  1. a changed test file selects itself;
  2. every symbol defined in a changed Python file goes through
     ``impact_analysis`` — test files calling it are selected
     (ambiguous/unresolvable symbols are reported, never guessed);
  3. test files importing the changed file are selected;
  4. JS modules cannot cross the Python/JS call boundary (proven by
     probe: chat.js has 107 symbols and 0 Python test callers), so a
     changed JS file maps by rule to the e2e verify files and
     ``.spec.ts`` files whose text references its path;
  5. CSS / docs / scripts map by a documented rule table (see
     ``RULE_TABLE`` below); anything else is reported unmapped.

This SUPPLEMENTS, never replaces, full-suite verification per batch:
the graph drops ambiguous/unresolved calls by design (the no-guessing
rule), so the selection is a lower bound — run the affected subset
first, then the full suite.

Usage:
  python scripts/select-affected-tests.py --diff 23d2e99..86e4d43
  python scripts/select-affected-tests.py --diff HEAD --uncommitted
  python scripts/select-affected-tests.py --files mainfiles/backend/skills/verify.py
  git diff --name-only HEAD~1 | python scripts/select-affected-tests.py --stdin
  python scripts/select-affected-tests.py --diff HEAD --graph /tmp/sangam-graph.json
  python scripts/select-affected-tests.py --diff HEAD --format json

Exit codes: 0 = a selection was produced (possibly empty, with
unmapped files listed); 1 = usage error / graph build failure.
Output is deterministic: same input, same output, byte for byte.
The graph build over the full tree takes ~3 minutes (734 files);
pass ``--graph`` to reuse a saved graph JSON (validated with
``check_freshness`` first; a stale cache is rebuilt), or
``--refresh-graph`` to rebuild and save it.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))

from backend.code_graph import build_graph, check_freshness  # noqa: E402
from backend.code_graph_queries import impact_analysis  # noqa: E402

MAX_FILES = 5000
JS_SUFFIXES = {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx"}
TEST_DIRS = ("tests/",)

# Rule table for files the call graph cannot see (documented heuristics,
# not guesses: each rule names the test files that exercise the area).
# Entries are (path predicate, test files) — test files that do not exist
# in the tree are skipped silently.
RULE_TABLE: list[tuple[str, list[str]]] = [
    ("css", ["tests/test_stab10_design_slop.py",
             "tests/test_stab10_ui_finish_gate.py",
             "tests/e2e/verify_responsive.py",
             "tests/e2e/verify_workspace_tabs.py"]),
    ("docs", ["tests/test_cluster_d_records.py",
              "tests/test_docs_routes_drift.py"]),
]


def _is_test_file(rel: str) -> bool:
    return (rel.startswith(TEST_DIRS) and rel.endswith(".py")
            and not rel.endswith("__init__.py"))


def _git(args: list[str]) -> list[str]:
    out = subprocess.run(["git", *args], cwd=ROOT, capture_output=True,
                         text=True, check=False)
    if out.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {out.stderr.strip()}")
    return [line.strip() for line in out.stdout.splitlines() if line.strip()]


def changed_from_diff(spec: str, uncommitted: bool) -> list[str]:
    """File list for --diff SPEC. SPEC is 'A..B' (two commits) or a
    single ref (ref..HEAD). --uncommitted adds the working tree."""
    files: list[str] = []
    if ".." in spec:
        a, b = spec.split("..", 1)
        files.extend(_git(["diff", "--name-only", a, b]))
    else:
        files.extend(_git(["diff", "--name-only", spec, "HEAD"]))
    if uncommitted:
        files.extend(_git(["diff", "--name-only"]))
        files.extend(_git(["diff", "--name-only", "--cached"]))
        files.extend(_git(["ls-files", "--others", "--exclude-standard"]))
    return sorted(set(files))


def load_graph(root: Path, graph_path: Path | None,
               refresh: bool) -> tuple[dict, str]:
    """Return (graph, how) where how is 'built' | 'cached' | 'rebuilt'."""
    if graph_path is not None and graph_path.exists() and not refresh:
        try:
            graph = json.loads(graph_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            print(f"warning: cached graph unreadable ({exc}); rebuilding",
                  file=sys.stderr)
            graph = None
        else:
            drift = check_freshness(root, graph)
            if drift.get("fresh"):
                return graph, "cached"
            print(f"warning: cached graph stale "
                  f"({len(drift['added'])} added, {len(drift['removed'])} "
                  f"removed, {len(drift['changed'])} changed); rebuilding",
                  file=sys.stderr)
    graph = build_graph(root, max_files=MAX_FILES)
    if graph_path is not None:
        graph_path.write_text(json.dumps(graph), encoding="utf-8")
    return graph, ("rebuilt" if graph_path is not None and graph_path.exists()
                   else "built")


def select(changed: list[str], graph: dict, root: Path) -> dict:
    """Map changed repo-relative paths to test files.

    Returns {"selected": {test: [reasons]}, "unmapped": {file: reason},
    "ambiguous": {symbol: reason}, "stats": {...}}.
    """
    symbols = graph["symbols"]
    edges = graph["edges"]
    by_file: dict[str, list[str]] = {}
    for sid, sym in symbols.items():
        by_file.setdefault(sym["file"], []).append(sid)
    importers: dict[str, list[str]] = {}
    for e in edges:
        if e["type"] == "imports" and e["to"].startswith("file:"):
            importers.setdefault(e["to"][len("file:"):], []).append(e["from"][len("file:"):])

    selected: dict[str, list[str]] = {}
    unmapped: dict[str, str] = {}
    ambiguous: dict[str, str] = {}

    def add(test: str, reason: str) -> None:
        if (root / test).exists():
            selected.setdefault(test, []).append(reason)

    def rule_tests(kind: str) -> list[str]:
        for name, tests in RULE_TABLE:
            if name == kind:
                return tests
        return []

    # Text index of the e2e files, for the JS rule (one grep-equivalent
    # pass over the small e2e tree, not over the repo).
    e2e_text: dict[str, str] = {}
    for p in (root / "tests" / "e2e").glob("*"):
        if p.suffix in (".py", ".ts") and p.is_file():
            try:
                e2e_text[p.relative_to(root).as_posix()] = p.read_text(
                    encoding="utf-8", errors="replace")
            except OSError:
                continue

    for rel in changed:
        path = Path(rel)
        if _is_test_file(rel):
            add(rel, "directly changed test")
            continue
        if path.suffix == ".py":
            syms = by_file.get(rel, [])
            if not syms:
                unmapped[rel] = "no symbols in graph (deleted or unscanned file)"
                continue
            for sid in syms:
                imp = impact_analysis(graph, sid)
                if imp.get("error"):
                    ambiguous[sid] = str(imp["error"])
                    continue
                for caller in imp.get("callers_transitive", []):
                    if caller not in symbols:
                        continue
                    cfile = symbols[caller]["file"]
                    if _is_test_file(cfile):
                        add(cfile, f"calls {sid}")
            for importer in importers.get(rel, []):
                if _is_test_file(importer):
                    add(importer, f"imports {rel}")
            if not any(rel in reason or any(sid in reason for sid in syms)
                       for reasons in selected.values() for reason in reasons):
                unmapped[rel] = "no test caller or importer found"
        elif path.suffix in JS_SUFFIXES:
            hits = [t for t, text in e2e_text.items()
                    if rel in text or path.name in text]
            if hits:
                for t in hits:
                    add(t, f"references {rel}")
            else:
                unmapped[rel] = "no e2e file references this module"
            # Direct frontend importers are also worth checking: an e2e
            # file rendering the importer exercises this module.
            for importer in importers.get(rel, []):
                for t, text in e2e_text.items():
                    if importer in text and t not in selected:
                        add(t, f"references importer {importer} of {rel}")
        elif path.suffix == ".css" or rel.startswith("mainfiles/frontend/css/"):
            for t in rule_tests("css"):
                add(t, f"CSS change: rendered/style checks ({rel})")
        elif path.suffix == ".md":
            for t in rule_tests("docs"):
                add(t, f"docs change ({rel})")
        elif str(path).startswith("scripts/") and path.suffix == ".py":
            stem = path.stem
            found = False
            for test_file in sorted((root / "tests").glob("test_*.py")):
                try:
                    text = test_file.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                if stem in text:
                    add(test_file.relative_to(root).as_posix(),
                        f"references script {rel}")
                    found = True
            if not found:
                unmapped[rel] = "no test references this script"
        else:
            unmapped[rel] = "no mapping rule for this file type"

    for test in selected:
        selected[test] = sorted(set(selected[test]))
    stats = {"changed": len(changed),
             "selected": len(selected),
             "unmapped": len(unmapped),
             "ambiguous_symbols": len(ambiguous),
             "graph_files": graph.get("files", 0),
             "graph_symbols": len(symbols)}
    return {"selected": {k: selected[k] for k in sorted(selected)},
            "unmapped": {k: unmapped[k] for k in sorted(unmapped)},
            "ambiguous": {k: ambiguous[k] for k in sorted(ambiguous)},
            "stats": stats}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--diff", metavar="SPEC",
                       help="git diff spec: 'A..B' or a single ref (ref..HEAD)")
    group.add_argument("--files", nargs="+", metavar="PATH",
                       help="changed files (repo-relative)")
    group.add_argument("--stdin", action="store_true",
                       help="read changed files (one per line) from stdin")
    ap.add_argument("--uncommitted", action="store_true",
                    help="with --diff, also include working-tree changes")
    ap.add_argument("--root", type=Path, default=ROOT,
                    help="repo root (default: %(default)s)")
    ap.add_argument("--graph", type=Path, default=None,
                    help="cached graph JSON to load/save")
    ap.add_argument("--refresh-graph", action="store_true",
                    help="rebuild the graph even if a fresh cache exists")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    args = ap.parse_args(argv)

    root = args.root
    try:
        if args.diff:
            changed = changed_from_diff(args.diff, args.uncommitted)
        elif args.files:
            changed = sorted(set(args.files))
        else:
            changed = sorted({line.strip() for line in sys.stdin
                              if line.strip()})
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if not changed:
        print("no changed files", file=sys.stderr)
        return 0

    try:
        graph, how = load_graph(root, args.graph, args.refresh_graph)
    except Exception as exc:  # noqa: BLE001 — a graph failure must not crash the CLI
        print(f"error: graph build failed: {exc}", file=sys.stderr)
        return 1
    print(f"graph: {how} ({graph.get('files', 0)} files, "
          f"{len(graph['symbols'])} symbols)", file=sys.stderr)

    result = select(changed, graph, root)
    if args.format == "json":
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        for test in sorted(result["selected"]):
            print(test)
    stats = result["stats"]
    print(f"selected {stats['selected']} test files from "
          f"{stats['changed']} changed files; "
          f"{stats['unmapped']} unmapped; "
          f"{stats['ambiguous_symbols']} ambiguous symbols",
          file=sys.stderr)
    for f, reason in result["unmapped"].items():
        print(f"unmapped: {f} ({reason})", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
