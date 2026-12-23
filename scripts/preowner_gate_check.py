#!/usr/bin/env python3
"""Report candidate identity numbers for the PRE-OWNER-GATE.

This script is a measuring tool, not a gate. It prints the exact
candidate HEAD/tree, tracked file count, test-file count, first-load
bytes (repo gzip-walk method), and a secret-shaped pattern count.
It never prints a secret value, never says the gate passed, and
always leaves the verdict to a human following
docs/planning/packet0/PREOWNER_GATE.md.

Usage:
    python scripts/preowner_gate_check.py [--root PATH] [--json]
"""
from __future__ import annotations

import argparse
import gzip
import json
import re
import subprocess
import sys
from pathlib import Path

FIRST_LOAD_BUDGET = 455_000

# Secret-shaped patterns: name -> regex. Counts only; matched text is
# never stored or printed. Patterns are written so this file does not
# match itself.
SECRET_PATTERNS: dict[str, re.Pattern[str]] = {
    "openai-style-key": re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
    "github-token": re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    "github-fine-grained": re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    "aws-access-key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "slack-token": re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
    "google-api-key": re.compile(r"\bAIza[0-9A-Za-z_-]{30,}\b"),
    "nvidia-key": re.compile(r"\bnvapi-[A-Za-z0-9_-]{20,}\b"),
    "private-key-block": re.compile(
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
}

_BINARY_SUFFIXES = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".woff",
    ".woff2", ".ttf", ".otf", ".eot", ".zip", ".gz", ".pdf",
    ".mp3", ".mp4", ".wav", ".db", ".sqlite", ".pyc", ".exe",
    ".dll", ".so", ".dylib",
}


def _git(root: Path, *args: str) -> str | None:
    try:
        out = subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True, text=True, timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if out.returncode != 0:
        return None
    return out.stdout.strip()


def tracked_files(root: Path) -> list[str]:
    out = _git(root, "ls-files")
    if out is None:
        return []
    return [line for line in out.splitlines() if line.strip()]


def secret_shaped_scan(root: Path, files: list[str]) -> dict:
    """Count secret-shaped matches per pattern; paths only, no values."""
    by_pattern = {name: 0 for name in SECRET_PATTERNS}
    files_with_hits: list[str] = []
    scanned = 0
    for rel in files:
        path = root / rel
        if path.suffix.lower() in _BINARY_SUFFIXES or not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        scanned += 1
        hit = False
        for name, pattern in SECRET_PATTERNS.items():
            count = len(pattern.findall(text))
            if count:
                by_pattern[name] += count
                hit = True
        if hit:
            files_with_hits.append(rel)
    return {
        "files_scanned": scanned,
        "total_matches": sum(by_pattern.values()),
        "by_pattern": by_pattern,
        "files_with_hits": sorted(files_with_hits),
    }


def first_load(root: Path) -> dict | None:
    """Repo gzip-walk method (same as tests/test_fix43_speed.py)."""
    fe = root / "mainfiles" / "frontend"
    entry = fe / "js" / "app.js"
    if not entry.is_file():
        return None
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen: set[Path] = set()
    stack = [entry]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        text = path.read_text(errors="ignore", encoding="utf-8")
        for match in import_re.finditer(text):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    extra = [fe / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css",
        "js/vendor/marked.min.js", "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    files = list(seen) + [p for p in extra if p.is_file()]
    total = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                for p in files)
    return {
        "bytes_gz": total,
        "budget_bytes_gz": FIRST_LOAD_BUDGET,
        "headroom_bytes": FIRST_LOAD_BUDGET - total,
        "file_count": len(files),
    }


def collect(root: Path) -> dict:
    files = tracked_files(root)
    status = _git(root, "status", "--porcelain")
    return {
        "root": str(root),
        "head": _git(root, "rev-parse", "HEAD"),
        "tree": _git(root, "rev-parse", "HEAD^{tree}"),
        "branch": _git(root, "rev-parse", "--abbrev-ref", "HEAD"),
        "dirty_entries": (len(status.splitlines())
                          if status else 0) if status is not None else None,
        "tracked_file_count": len(files),
        "test_file_count": sum(
            1 for f in files
            if f.startswith("tests/test_") and f.endswith(".py")),
        "first_load": first_load(root),
        "secret_shaped_scan": secret_shaped_scan(root, files),
        "verdict": "NOT A GATE VERDICT - numbers only; a human runs "
                   "docs/planning/packet0/PREOWNER_GATE.md and records "
                   "the result",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=str(Path(__file__).resolve()
                                              .parents[1]))
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    report = collect(Path(args.root).resolve())
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0
    fl = report["first_load"] or {}
    scan = report["secret_shaped_scan"]
    print("PRE-OWNER-GATE candidate numbers (not a verdict)")
    print(f"  HEAD:            {report['head']}")
    print(f"  tree:            {report['tree']}")
    print(f"  branch:          {report['branch']}")
    print(f"  dirty entries:   {report['dirty_entries']}")
    print(f"  tracked files:   {report['tracked_file_count']}")
    print(f"  test files:      {report['test_file_count']}")
    if fl:
        print(f"  first load:      {fl['bytes_gz']} B gz "
              f"(budget {fl['budget_bytes_gz']}, "
              f"headroom {fl['headroom_bytes']}, "
              f"{fl['file_count']} files)")
    else:
        print("  first load:      not measured (frontend entry missing)")
    print(f"  secret-shaped:   {scan['total_matches']} match(es) in "
          f"{scan['files_scanned']} scanned files "
          f"(counts only, no values printed)")
    for name, count in sorted(scan["by_pattern"].items()):
        if count:
            print(f"    {name}: {count}")
    for rel in scan["files_with_hits"]:
        print(f"    file with hit: {rel}")
    print(f"  verdict: {report['verdict']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
