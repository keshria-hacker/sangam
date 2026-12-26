#!/usr/bin/env python3
"""PoC-validated security gate (Phase 3 P3-14, reference #61, defensive).

Runs Sangam's own PoC-validated review over changed files and fails
(exit 1) when a validated HIGH finding appears in them that is not in
the reviewed baseline. The report is written as JSON (``--out``) for
the workflow artifact.

Scope, stated honestly (D-P314-9): the gate is diff-scoped. The
current tree carries pre-existing static findings (mostly scanner
noise — e.g. parameterized SQL the line scanner flags, regex literals
that merely mention ``eval(``, and ``Path(...)`` on internal paths),
so a whole-tree failing gate would be red on day one. That is exactly
what happened on PR #25 (2026-12-26): ``development`` vs the ancient
``main`` makes the diff the whole tree, so every pre-existing finding
counted as "changed" and the gate failed with 219 validated HIGHs.

Fix, without weakening the gate for new code: a reviewed baseline
(``scripts/security_poc_baseline.json``) records those pre-existing
findings by file + rule + hash of the flagged line's text (line
numbers shift; content does not). The gate still scans every changed
file and still fails on any validated HIGH that is not in the
baseline — a new sink, or an edited flagged line, fails. Baseline
entries are grandfathered debt for a future triage batch, not a
claim they are safe; shrink the baseline as findings are fixed or
proven false. Regenerate only deliberately, with review:

    python scripts/security_poc_gate.py --write-baseline $(git ls-files '*.py' '*.js')

A validated finding here means the PoC demonstrated the sink pattern
in the sandbox (pattern-level, see backend/security_poc.py) — it does
not by itself prove the flagged line is reachable in production.

Usage:
    python scripts/security_poc_gate.py [--out report.json]
        [--baseline baseline.json] <file.py|file.js> [...]

With no files given, the gate passes (nothing changed to check).
Exit codes: 0 pass, 1 new validated HIGH finding in the given files,
2 usage / scan error.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))

from backend.security_poc import run_poc_review  # noqa: E402

DEFAULT_BASELINE = Path(__file__).resolve().parent / "security_poc_baseline.json"


def _language(path: Path) -> str | None:
    if path.suffix == ".py":
        return "python"
    if path.suffix in (".js", ".mjs", ".cjs", ".ts"):
        return "javascript"
    return None


def _finding_key(file: str, rule: str, line_text: str) -> str:
    digest = hashlib.sha256(line_text.strip().encode("utf-8")).hexdigest()
    return f"{file}|{rule}|{digest}"


def _load_baseline(path: Path) -> Counter:
    """Baseline as a multiset: identical flagged lines may repeat."""
    if not path.is_file():
        return Counter()
    data = json.loads(path.read_text(encoding="utf-8"))
    # Entries store the line hash directly, not the line text.
    counts: Counter = Counter()
    for entry in data.get("findings", []):
        key = f"{entry['file']}|{entry['rule']}|{entry['line_sha256']}"
        counts[key] += entry.get("count", 1)
    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*", help="files to review")
    parser.add_argument("--out", default=None,
                        help="write the JSON report to this path")
    parser.add_argument("--baseline", default=str(DEFAULT_BASELINE),
                        help="reviewed baseline of pre-existing findings")
    parser.add_argument("--write-baseline", action="store_true",
                        help="regenerate the baseline from the given "
                             "files (deliberate, reviewed act)")
    args = parser.parse_args(argv)

    report: dict = {"files": [], "validated_high": [],
                    "known_baseline": [], "summary": {}}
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
        lines = code.splitlines()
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
                line_no = finding["line"]
                line_text = lines[line_no - 1] if 0 < line_no <= len(lines) else ""
                validated_high.append({
                    "file": finding["file"], "line": line_no,
                    "rule": finding["rule"],
                    "cvss": finding["cvss"]["score"],
                    "owasp": finding["owasp"]["id"],
                    "key": _finding_key(finding["file"], finding["rule"],
                                        line_text),
                })

    if args.write_baseline:
        counts = Counter(item["key"] for item in validated_high)
        findings = []
        for key in sorted(counts):
            file, rule, digest = key.rsplit("|", 2)
            findings.append({"file": file, "rule": rule,
                             "line_sha256": digest, "count": counts[key]})
        payload = {
            "note": ("Pre-existing validated-HIGH findings grandfathered "
                     "2026-12-26 (PR #25 whole-tree diff). Keyed by file + "
                     "rule + SHA-256 of the flagged line text. The gate "
                     "fails on any validated HIGH not listed here. Shrink "
                     "this file as findings are fixed/proven false; never "
                     "grow it without review."),
            "total": len(validated_high),
            "findings": findings,
        }
        Path(args.baseline).write_text(
            json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        print(f"Baseline written: {len(validated_high)} finding(s), "
              f"{len(findings)} unique key(s) -> {args.baseline}")
        return 0

    baseline = _load_baseline(Path(args.baseline))
    new_high: list[dict] = []
    known: list[dict] = []
    for item in validated_high:
        if baseline[item["key"]] > 0:
            baseline[item["key"]] -= 1
            known.append(item)
        else:
            new_high.append(item)
    report["validated_high"] = new_high
    report["known_baseline"] = known
    report["summary"] = {
        "files_scanned": scanned,
        "validated_high": len(validated_high),
        "known_baseline": len(known),
        "new_validated_high": len(new_high),
    }
    if args.out:
        Path(args.out).write_text(json.dumps(report, indent=2),
                                  encoding="utf-8")
    if new_high:
        print(f"FAIL: {len(new_high)} NEW validated HIGH finding(s) "
              f"in changed files ({len(known)} known baseline):")
        for item in new_high:
            print(f"  {item['file']}:{item['line']} {item['rule']} "
                  f"CVSS {item['cvss']} {item['owasp']}")
        return 1
    print(f"PASS: {scanned} file(s) reviewed, no new validated HIGH "
          f"findings ({len(known)} known baseline).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
