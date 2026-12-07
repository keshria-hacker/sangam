#!/usr/bin/env python3
"""sweep_dead_code.py — dead-code sweep over a Repomix pack (batch 11, R8).

Usage:
  python scripts/sweep_dead_code.py --pack /tmp/stab11-pack.txt --root .

Method (batch 9's, refined in batch 11): parse every top-level ``def``
/``class`` in the tree with ``ast``, then count word occurrences of
each name in the pack text. A name occurring once (its own definition)
is a CANDIDATE — not proof of death. Two known false-positive classes
are excluded up front:

  * decorated defs — FastAPI route handlers (``@router.get(...)``) and
    other decorated entry points are reached by the framework, not by
    name (batch 11: all 341 api_routes candidates and all 15
    api_skills candidates were live handlers);
  * names listed in a module ``__all__`` — exported on purpose.

Every remaining candidate must still be hand-verified before deletion
under batch-9 policy: zero callers, no ``__all__``/dynamic reference,
no live sibling, and a check of docs/ for mentions. The pack does not
contain docs, so a candidate's absence from the pack is necessary but
not sufficient — grep docs/ too.

Exit 0: candidates listed (possibly none). Exit 1: usage error.
"""
from __future__ import annotations

import argparse
import ast
import re
import sys
from collections import Counter
from pathlib import Path

SKIP_DIRS = {".git", ".venv-linux", ".venv", "node_modules", "__pycache__",
             "dist", "build", ".next"}
SKIP_SUFFIXES = {".json", ".lock", ".png", ".jpg", ".jpeg", ".gif", ".ico",
                 ".woff", ".woff2", ".ttf", ".pyc"}
# Product code only. tests/ is deliberately NOT scanned for defs: test
# functions and test classes are pytest-collected entry points, the same
# false-positive class as FastAPI route handlers — every one of them
# would appear as a "candidate". tests/ IS in the pack (the occurrence
# corpus), so product code called only from tests still counts as used.
ROOT_FILES = ("mainfiles/backend", "mainfiles/frontend/js", "scripts")


def iter_py_files(root: Path):
    for base in ROOT_FILES:
        start = root / base
        if not start.exists():
            continue
        for p in sorted(start.rglob("*.py")):
            if any(part in SKIP_DIRS for part in p.parts):
                continue
            yield p


def top_level_defs(root: Path) -> list[tuple[str, str, bool]]:
    """(name, relpath, decorated) for every top-level def/class."""
    out = []
    for p in iter_py_files(root):
        try:
            tree = ast.parse(p.read_text(encoding="utf-8", errors="replace"))
        except (OSError, SyntaxError):
            continue
        rel = p.relative_to(root).as_posix()
        all_names = set()
        for node in tree.body:
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == "__all__":
                        try:
                            all_names |= {e.value for e in node.value.elts
                                          if isinstance(e, ast.Constant)}
                        except AttributeError:
                            pass
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                                 ast.ClassDef)):
                decorated = bool(node.decorator_list)
                out.append((node.name, rel, decorated or node.name in all_names))
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pack", type=Path, required=True,
                    help="Repomix pack text (see scripts/repomix_audit.sh)")
    ap.add_argument("--root", type=Path, default=Path("."))
    args = ap.parse_args(argv)
    root = args.root
    try:
        pack = args.pack.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        print(f"error: cannot read pack: {exc}", file=sys.stderr)
        return 1
    counts = Counter(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", pack))
    defs = top_level_defs(root)
    candidates = [(name, rel) for name, rel, excluded in defs
                  if not excluded and counts.get(name, 0) <= 1]
    print(f"top-level defs scanned: {len(defs)}")
    print(f"candidates (<=1 occurrence in pack, undecorated, not exported): "
          f"{len(candidates)}")
    for name, rel in sorted(candidates, key=lambda c: (c[1], c[0])):
        print(f"  {counts.get(name, 0)}  {rel}  {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
