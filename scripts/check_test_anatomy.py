#!/usr/bin/env python3
"""Check frontend-test anatomy (P3-47, D-P47-1).

Enforces the goldbergyoni/javascript-testing-best-practices guide's
section 1 (test anatomy) on Sangam's frontend JS/TS tests:

* 3-part test names — unit under test + scenario + expectation. The
  mechanical proxy is: the title has at least three whitespace-separated
  words (``manifests validate clean`` = unit + scenario + expectation).
* AAA structure (Arrange / Act / Assert) — the mechanical proxy is:
  the body contains at least one assertion (``expect(`` / ``assert``),
  and the first meaningful statement is NOT an assertion (something is
  arranged / acted on before the assert lands).

Scope: ``tests/e2e/*.mjs`` and ``tests/e2e/*.spec.ts`` only — the JS/TS
frontend tests. The Python Playwright probes (``tests/e2e/*.py``) are
procedural check scripts with ``verify_*`` functions, not JS tests, so
the guide's JS naming rule does not map onto them; they are out of scope
for this gate.

Forward-looking gate: the pre-existing suite is pinned in
``scripts/test_anatomy_allowlist.json`` (per-file violation counts).
A file NOT in the allowlist must have zero violations. An allowlisted
file must match its pinned counts exactly — in either direction, so
fixing a violation without deliberately moving the pin fails loudly
with instructions to update the pin. The pin moves only when a
violation is fixed, never silently.

Usage:
    python scripts/check_test_anatomy.py            # exit 0 clean, 1 violations
    python scripts/check_test_anatomy.py --write-allowlist
        # print the current violation counts as allowlist JSON (review
        # it, then commit it deliberately — the gate never writes it)
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
E2E_DIR = ROOT / "tests" / "e2e"
ALLOWLIST_PATH = Path(__file__).resolve().parent / "test_anatomy_allowlist.json"

# test('title', ...) / it('title', ...) — also test.skip( is excluded on
# purpose: a skipped test asserts nothing and is already visibly skipped.
TITLE_RE = re.compile(r"""(?:^|\s)(?:test|it)\(\s*['"]([^'"]+)['"]""")
ASSERT_RE = re.compile(r"\b(?:expect\s*\(|assert\s*\(|assert\.)")
COMMENT_RE = re.compile(r"^\s*(//|/\*|\*)")


def _meaningful_lines(body: str) -> list[str]:
    """Body lines with blanks and full-line comments stripped."""
    lines = []
    in_block = False
    for raw in body.splitlines():
        line = raw.strip()
        if in_block:
            if "*/" in line:
                in_block = False
                line = line.split("*/", 1)[1].strip()
            else:
                continue
        if line.startswith("/*"):
            if "*/" not in line[2:]:
                in_block = True
            continue
        if not line or COMMENT_RE.match(line):
            continue
        lines.append(line)
    return lines


def extract_tests(path: Path) -> list[dict]:
    """Return [{title, line, body}] for each test/it in a JS/TS file.

    A test body runs from its title line to the first ``});`` line whose
    indent matches the test statement's indent (this codebase's
    formatting: top-level tests close at column 0, describe-nested
    tests close at the describe indent).
    """
    lines = path.read_text(encoding="utf-8").splitlines()
    tests: list[dict] = []
    i = 0
    while i < len(lines):
        match = TITLE_RE.search(lines[i])
        if not match:
            i += 1
            continue
        title = match.group(1)
        indent = len(lines[i]) - len(lines[i].lstrip())
        close_re = re.compile(r"^" + " " * indent + r"\}\);")
        body_lines: list[str] = []
        j = i + 1
        while j < len(lines):
            if close_re.match(lines[j]):
                break
            body_lines.append(lines[j])
            j += 1
        tests.append({"title": title, "line": i + 1, "body": "\n".join(body_lines)})
        i = j + 1
    return tests


def check_test(test: dict) -> list[str]:
    """Violation kinds for one test (empty = clean)."""
    violations: list[str] = []
    if len(test["title"].split()) < 3:
        violations.append("name-short")
    meaningful = _meaningful_lines(test["body"])
    if not any(ASSERT_RE.search(line) for line in meaningful):
        violations.append("no-assert")
    elif ASSERT_RE.search(meaningful[0]):
        violations.append("assert-first")
    return violations


def scan(files: list[Path] | None = None) -> dict[str, dict[str, int]]:
    """Per-file violation counts across the scoped frontend tests.

    ``files`` defaults to ``tests/e2e/*.mjs`` + ``tests/e2e/*.spec.ts``;
    passing explicit files (used by the tests) scans just those.
    """
    counts: dict[str, dict[str, int]] = {}
    if files is None:
        files = sorted(E2E_DIR.glob("*.mjs")) + sorted(E2E_DIR.glob("*.spec.ts"))
    for path in files:
        file_counts: dict[str, int] = {}
        for test in extract_tests(path):
            for kind in check_test(test):
                file_counts[kind] = file_counts.get(kind, 0) + 1
        if file_counts:
            try:
                key = path.relative_to(ROOT).as_posix()
            except ValueError:
                key = path.as_posix()
            counts[key] = file_counts
    return counts


def load_allowlist() -> dict[str, dict[str, int]]:
    if not ALLOWLIST_PATH.is_file():
        return {}
    return json.loads(ALLOWLIST_PATH.read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--write-allowlist",
        action="store_true",
        help="Print the current violation counts as allowlist JSON.",
    )
    parser.add_argument(
        "paths",
        nargs="*",
        type=Path,
        help="Frontend test files to check (default: all of tests/e2e).",
    )
    args = parser.parse_args(argv)

    counts = scan(args.paths or None)
    if args.write_allowlist:
        print(json.dumps(counts, indent=2, sort_keys=True))
        return 0

    allowlist = load_allowlist()
    # The zero-violations check only applies to files actually scanned:
    # with explicit paths, unscanned allowlisted files are out of scope.
    checked_files = args.paths or (
        sorted(E2E_DIR.glob("*.mjs")) + sorted(E2E_DIR.glob("*.spec.ts"))
    )
    scanned_keys = set()
    for path in checked_files:
        try:
            scanned_keys.add(path.relative_to(ROOT).as_posix())
        except ValueError:
            scanned_keys.add(path.as_posix())
    problems: list[str] = []
    for rel, file_counts in sorted(counts.items()):
        pinned = allowlist.get(rel)
        if pinned is None:
            total = sum(file_counts.values())
            problems.append(
                f"{rel}: {total} violation(s) in a file with no allowlist "
                f"entry {file_counts} — fix the tests or add a deliberate "
                "allowlist entry"
            )
            continue
        if file_counts != pinned:
            problems.append(
                f"{rel}: violations changed {pinned} (pinned) -> "
                f"{file_counts} (actual). If you fixed violations, move "
                "the pin down in scripts/test_anatomy_allowlist.json "
                "deliberately; if new ones appeared, fix them."
            )
    for rel in sorted(allowlist):
        if rel in scanned_keys and rel not in counts:
            problems.append(
                f"{rel}: allowlisted but now has zero violations — move "
                "the pin to zero (remove the entry) in "
                "scripts/test_anatomy_allowlist.json"
            )
    if problems:
        print("Test-anatomy gate FAILED (P3-47):")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    total_tests = sum(len(extract_tests(p)) for p in checked_files)
    print(
        f"Test-anatomy gate passed: {total_tests} frontend tests, "
        f"{sum(sum(c.values()) for c in counts.values())} pinned "
        "pre-existing violation(s), 0 new."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
