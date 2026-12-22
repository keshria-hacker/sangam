#!/usr/bin/env python3
"""PoC-validated security gate (Phase 3 P3-14, reference #61, defensive).

Runs Sangam's own PoC-validated review over changed files and fails
(exit 1) when a validated HIGH finding appears in them. The report is
written as JSON (``--out``) for the workflow artifact.

Scope, stated honestly (D-P314-9): the gate is diff-scoped. The
current tree carries 192 pre-existing static findings (mostly scanner
noise — e.g. parameterized SQL the line scanner flags, and
``api_key = ...`` field reads), so a whole-tree failing gate would be
red on day one. Files the event did not touch are out of scope until
a future triage batch works through them. A validated finding here
means the PoC demonstrated the sink pattern in the sandbox
(pattern-level, see backend/security_poc.py) — it does not by itself
prove the flagged line is reachable in production.

Usage:
    python scripts/security_poc_gate.py [--out report.json]
        <file.py|file.js> [...]

With no files given, the gate passes (nothing changed to check).
Exit codes: 0 pass, 1 validated HIGH finding in the given files,
2 usage / scan error.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))

from backend.security_poc import run_poc_review  # noqa: E402


def _language(path: Path) -> str | None:
    if path.suffix == ".py":
        return "python"
    if path.suffix in (".js", ".mjs", ".cjs", ".ts"):
        return "javascript"
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*", help="files to review")
    parser.add_argument("--out", default=None,
                        help="write the JSON report to this path")
    args = parser.parse_args(argv)

    report: dict = {"files": [], "validated_high": [], "summary": {}}
    validated_high: list[dict] = []
    scanned = 0
    for raw in args.files:
        path = Path(raw)
        if not path.is_file():
            print(f"skip (not a file): {raw}", file=sys.stderr)
            continue
        language = _language(path)
        if language is None:
            continue
        try:
            code = path.read_text(encoding="utf-8", errors="ignore")
        except OSError as exc:
            print(f"error reading {raw}: {exc}", file=sys.stderr)
            return 2
        result = run_poc_review(code, language=language,
                                filename=str(path))
        scanned += 1
        entry = {
            "file": str(path),
            "candidates": result["summary"]["candidates"],
            "validated": result["summary"]["validated"],
            "unvalidated": result["summary"]["unvalidated"],
            "max_cvss": result["summary"]["max_cvss"],
        }
        report["files"].append(entry)
        for finding in result["validated"]:
            if finding["severity"] == "high":
                validated_high.append({
                    "file": finding["file"], "line": finding["line"],
                    "rule": finding["rule"],
                    "cvss": finding["cvss"]["score"],
                    "owasp": finding["owasp"]["id"],
                })
    report["validated_high"] = validated_high
    report["summary"] = {
        "files_scanned": scanned,
        "validated_high": len(validated_high),
    }
    if args.out:
        Path(args.out).write_text(json.dumps(report, indent=2),
                                  encoding="utf-8")
    if validated_high:
        print(f"FAIL: {len(validated_high)} validated HIGH finding(s) "
              "in changed files:")
        for item in validated_high:
            print(f"  {item['file']}:{item['line']} {item['rule']} "
                  f"CVSS {item['cvss']} {item['owasp']}")
        return 1
    print(f"PASS: {scanned} file(s) reviewed, no validated HIGH findings.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
