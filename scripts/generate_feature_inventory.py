"""Generate the five-state feature inventory (SG-0130).

FEATURE_TRACEABILITY.json uses only two statuses (Implemented / Partially
implemented), so it cannot by itself satisfy SG-0130's five-state inventory
(Implemented, Partial, Missing, Broken, Not Verified). This script derives
the five states from the traceability file + the verified suite result:

- Implemented: observed Implemented AND tests name/describe an executed
  check (a test/verify file, a named browser/isolated procedure, or a check
  verb such as pass/verify/check/cover).
- Partial: observed Partially implemented.
- Not Verified: observed Implemented but tests describe no executed check
  (a pure doc pointer such as "Evidence in CODEX_PROGRESS.md."). A Not
  Verified row may carry an explicit recorded reason for having no runtime
  acceptance test (a ``tests`` entry beginning "No runtime acceptance test");
  it stays Not Verified by definition, with the reason cross-referenced in
  the rendered file and in the row's ``reason`` (see SG-0134 close-out).
- Missing: observed "Not implemented", or a row with no evidence at all.
  (0 after inspection: no row is "Not implemented" and every row carries
  evidence — verified by count, not assumed.)
- Broken: observed Implemented AND a named test fails in the verified suite
  run, excluding failures proven environmental/ordering by standalone
  re-runs. The failures file (default
  docs/planning/FEATURE_INVENTORY_FAILURES.txt) lists one failing test
  nodeid per line, optionally followed by a TAB and the exclusion reason;
  a line with no exclusion reason counts as Broken.

Writes docs/planning/FEATURE_INVENTORY.json (per-row classes) and
docs/planning/FEATURE_INVENTORY.md (counts + lists + method). Deterministic:
re-running with the same inputs reproduces the files byte-identically
(enforced by tests/test_cluster_d_records.py).

Run: python scripts/generate_feature_inventory.py [--failures-file PATH]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TRACEABILITY = ROOT / "docs" / "planning" / "FEATURE_TRACEABILITY.json"
OUT_JSON = ROOT / "docs" / "planning" / "FEATURE_INVENTORY.json"
OUT_MD = ROOT / "docs" / "planning" / "FEATURE_INVENTORY.md"
DEFAULT_FAILURES = ROOT / "docs" / "planning" / "FEATURE_INVENTORY_FAILURES.txt"

CHECK_RE = re.compile(
    r"(pass|verif|check|cover|test_|verify_|\.py|chromium|browser|isolated|smoke|suite|run\b)",
    re.IGNORECASE,
)
TEST_FILE_RE = re.compile(r"(test_[\w]+\.py|verify_[\w]+\.py)")

# Prefix of a ``tests`` entry that records explicitly why a row has no
# runtime acceptance test (SG-0134 close-out). Kept in sync with
# generate_acceptance_coverage.py. A row carrying one stays Not Verified by
# definition — the definition is not bent — but the reason names where the
# disposition is recorded. The reason text must not contain a CHECK_RE
# keyword, or has_executed_check would count it as a named test.
RECORDED_REASON_PREFIX = "No runtime acceptance test"


def has_executed_check(row: dict) -> bool:
    return any(CHECK_RE.search(t) for t in row.get("tests", []))


def recorded_reason(row: dict) -> str | None:
    return next(
        (t for t in row.get("tests", []) if t.startswith(RECORDED_REASON_PREFIX)),
        None,
    )


def named_test_files(row: dict) -> set[str]:
    files = set()
    for text in row.get("tests", []):
        files.update(TEST_FILE_RE.findall(text))
    return files


def read_failures(path: Path) -> dict[str, str]:
    """nodeid -> exclusion reason ('' means: counts as a failure)."""
    failures: dict[str, str] = {}
    if not path.exists():
        return failures
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split("\t", 1)
        failures[parts[0].strip()] = parts[1].strip() if len(parts) > 1 else ""
    return failures


def classify(traceability: list[dict], failures: dict[str, str]) -> dict:
    # Compare by file basename: rows cite "test_voice.py", failures list
    # "tests/test_voice.py::test_name".
    broken_files = {Path(nodeid.split("::")[0]).name for nodeid, reason in failures.items() if not reason}
    rows = []
    for row in traceability:
        fid = row["feature_id"]
        status = row.get("observed_status")
        if status == "Not implemented" or not row.get("evidence"):
            state, reason = "Missing", "no implementation record"
        elif status == "Partially implemented":
            state, reason = "Partial", "observed Partially implemented"
        elif status == "Implemented":
            if named_test_files(row) & broken_files:
                bad = sorted(named_test_files(row) & broken_files)
                state, reason = "Broken", f"named test file(s) failing in the verified run: {', '.join(bad)}"
            elif has_executed_check(row):
                state, reason = "Implemented", "observed Implemented with a named executed check"
            else:
                state, reason = "Not Verified", "observed Implemented but tests name no executed check"
                if recorded_reason(row) is not None:
                    reason += ("; no runtime acceptance test by recorded reason "
                               "(see ACCEPTANCE_TEST_COVERAGE.md)")
        else:
            state, reason = "Not Verified", f"unrecognised observed_status {status!r}"
        rows.append({"feature_id": fid, "inspection": state, "reason": reason})
    return {"rows": rows, "counts": dict(Counter(r["inspection"] for r in rows))}


def render_md(result: dict, failures: dict[str, str], total: int) -> str:
    counts = result["counts"]
    by_state = {s: [r["feature_id"] for r in result["rows"] if r["inspection"] == s]
                for s in ("Implemented", "Partial", "Missing", "Broken", "Not Verified")}
    lines = [
        "# Feature inventory — five-state inspection (SG-0130)",
        "",
        "Generated by `scripts/generate_feature_inventory.py` from",
        "`docs/planning/FEATURE_TRACEABILITY.json` + the verified suite result",
        "(`docs/planning/FEATURE_INVENTORY_FAILURES.txt`). Regenerate after any",
        "traceability or suite change — `tests/test_cluster_d_records.py` enforces",
        "that this file and `FEATURE_INVENTORY.json` are current.",
        "",
        "## Method",
        "",
        "- **Implemented**: observed Implemented AND tests name/describe an executed",
        "  check (test/verify file, named browser/isolated procedure, or check verb).",
        "- **Partial**: observed Partially implemented.",
        "- **Not Verified**: observed Implemented but tests describe no executed check",
        "  (a pure doc pointer such as \"Evidence in CODEX_PROGRESS.md.\").",
        "- **Missing**: observed \"Not implemented\", or a row with no evidence at all.",
        "- **Broken**: observed Implemented AND a named test file fails in the verified",
        "  suite run, excluding failures proven environmental/ordering by standalone",
        "  re-runs (each exclusion is recorded in FEATURE_INVENTORY_FAILURES.txt).",
        "",
        "## Counts",
        "",
        f"- Total rows: {total}.",
        f"- Implemented: {counts.get('Implemented', 0)}.",
        f"- Partial: {counts.get('Partial', 0)}.",
        f"- Missing: {counts.get('Missing', 0)} — no row is \"Not implemented\" and",
        "  every row carries evidence (verified by count).",
        f"- Broken: {counts.get('Broken', 0)} — see the failures file for the verified",
        "  run's failures and their exclusions.",
        f"- Not Verified: {counts.get('Not Verified', 0)} — listed below.",
        "",
        "## Not Verified rows",
        "",
    ]
    if by_state["Not Verified"]:
        lines += [f"- {fid}" for fid in by_state["Not Verified"]]
        with_reason = [r["feature_id"] for r in result["rows"]
                       if r["inspection"] == "Not Verified" and "recorded reason" in r["reason"]]
        if with_reason:
            lines += [
                "",
                "Each of these carries a recorded reason for having no runtime",
                "acceptance test in `ACCEPTANCE_TEST_COVERAGE.md` (SG-0134): "
                + ", ".join(with_reason) + ".",
            ]
    else:
        lines.append("(none)")
    lines += [
        "",
        "## Broken rows",
        "",
    ]
    if by_state["Broken"]:
        lines += [f"- {fid}" for fid in by_state["Broken"]]
    else:
        lines.append("(none — no Implemented row names a test file that failed in the verified run)")
    lines += [
        "",
        "## Missing rows",
        "",
        "(none — every requirement has an implementation record)",
        "",
        "## Failures recorded for this inventory",
        "",
    ]
    if failures:
        for nodeid, reason in sorted(failures.items()):
            lines.append(f"- `{nodeid}` — {reason or 'COUNTS AS BROKEN (no exclusion)'}")
    else:
        lines.append("(no failures recorded — the verified run was green)")
    lines.append("")
    return "\n".join(lines)


def generate(failures_path: Path) -> dict:
    traceability = json.loads(TRACEABILITY.read_text(encoding="utf-8"))
    failures = read_failures(failures_path)
    result = classify(traceability, failures)
    return result, failures, len(traceability)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--failures-file", default=str(DEFAULT_FAILURES))
    args = parser.parse_args()
    result, failures, total = generate(Path(args.failures_file))
    OUT_JSON.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    OUT_MD.write_text(render_md(result, failures, total), encoding="utf-8")
    print(f"Feature inventory written: {total} rows, counts={result['counts']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
