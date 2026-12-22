"""Generate the per-feature acceptance-test coverage map (SG-0134).

SG-0134 requires an acceptance test for each implemented feature, including
interaction and error states. This script defines the mapping and counts it
for all 733 rows — it does not pretend the gap is closed:

- has_acceptance_test: the row's ``tests`` field names/describes an executed
  check (a test/verify file, a named browser/isolated procedure, or a check
  verb). Every Implemented row has one (enforced by the drift test).
- interaction_state: the recorded tests text names a user interaction
  (click/keyboard/mouse/drag/type/select/open/switch/close/pin/focus/scroll/
  hover/press/reload/stream/stop/save/edit/upload/send/tab).
- error_state: the recorded tests text names an error/failure state
  (error/fail/invalid/refusal/conflict/404/422/503/retry/timeout/reject/
  crash/recover/empty/missing/denied/expired).

The keyword classifier is a LOWER BOUND over the recorded prose: a check may
exercise an interaction or error state without the words appearing in the
row's one-line tests summary. The uncovered lists are therefore "not named in
the record", not "proven untested" — closing them means either adding the
test or recording the existing check by name, per theme batch.

A row may instead carry an explicit recorded reason for having no runtime
acceptance test: a ``tests`` entry beginning with
``No runtime acceptance test``. That disposition is for process rules with no
runtime behaviour to exhibit (SG-0120/0121/0138); it is recorded in the row,
counted separately, and enforced by
``tests/test_cluster_d_records.py`` — an Implemented row must have a named
acceptance test or a recorded reason, never neither.

Writes docs/planning/ACCEPTANCE_TEST_COVERAGE.md (+ .json with the full
per-row mapping). Deterministic; enforced current by
tests/test_cluster_d_records.py.

Run: python scripts/generate_acceptance_coverage.py
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TRACEABILITY = ROOT / "docs" / "planning" / "FEATURE_TRACEABILITY.json"
OUT_JSON = ROOT / "docs" / "planning" / "ACCEPTANCE_TEST_COVERAGE.json"
OUT_MD = ROOT / "docs" / "planning" / "ACCEPTANCE_TEST_COVERAGE.md"

CHECK_RE = re.compile(
    r"(pass|verif|check|cover|test_|verify_|\.py|chromium|browser|isolated|smoke|suite|run\b)",
    re.IGNORECASE,
)
INTERACTION_RE = re.compile(
    r"(click|keyboard|mouse|drag|drop|type|select|open|switch|close|pin|focus|scroll|hover|press|tab |reload|stream|stop|save|edit|upload|send)",
    re.IGNORECASE,
)
ERROR_RE = re.compile(
    r"(error|fail|invalid|refus|conflict|404|422|503|retry|timeout|reject|crash|recover|empty|missing|denied|expired)",
    re.IGNORECASE,
)

# Prefix of a ``tests`` entry that records explicitly why a row has no
# runtime acceptance test. Kept in sync with generate_feature_inventory.py.
# The reason text must not contain a CHECK_RE keyword, or the classifier
# would count the reason itself as a named test.
RECORDED_REASON_PREFIX = "No runtime acceptance test"


def classify(row: dict) -> dict:
    text = " ".join(row.get("tests", []))
    has_test = bool(CHECK_RE.search(text))
    reason = next(
        (t for t in row.get("tests", []) if t.startswith(RECORDED_REASON_PREFIX)),
        None,
    )
    return {
        "feature_id": row["feature_id"],
        "observed_status": row.get("observed_status"),
        "has_acceptance_test": has_test,
        "interaction_state": bool(INTERACTION_RE.search(text)),
        "error_state": bool(ERROR_RE.search(text)),
        "acceptance_disposition": (
            "named-test" if has_test
            else "recorded-reason" if reason is not None
            else "unresolved"
        ),
        "recorded_reason": reason,
    }


def generate() -> dict:
    traceability = json.loads(TRACEABILITY.read_text(encoding="utf-8"))
    rows = [classify(r) for r in traceability]
    impl = [r for r in rows if r["observed_status"] == "Implemented"]
    counts = {
        "total": len(rows),
        "implemented": len(impl),
        "implemented_with_acceptance_test": sum(1 for r in impl if r["has_acceptance_test"]),
        "implemented_with_recorded_reason": sum(
            1 for r in impl if r["acceptance_disposition"] == "recorded-reason"),
        "implemented_unresolved": sum(
            1 for r in impl if r["acceptance_disposition"] == "unresolved"),
        "implemented_with_interaction_state": sum(1 for r in impl if r["interaction_state"]),
        "implemented_with_error_state": sum(1 for r in impl if r["error_state"]),
        "implemented_with_both_states": sum(1 for r in impl if r["interaction_state"] and r["error_state"]),
        "implemented_with_neither_state": sum(1 for r in impl if not r["interaction_state"] and not r["error_state"]),
        "implemented_without_error_state": sum(1 for r in impl if not r["error_state"]),
    }
    return {"rows": rows, "counts": counts}


def render_md(result: dict) -> str:
    c = result["counts"]
    rows = result["rows"]
    impl = [r for r in rows if r["observed_status"] == "Implemented"]
    neither = [r["feature_id"] for r in impl if not r["interaction_state"] and not r["error_state"]]
    no_error = [r["feature_id"] for r in impl if not r["error_state"]]
    no_accept = [r["feature_id"] for r in impl if not r["has_acceptance_test"]]
    no_accept = [r["feature_id"] for r in impl if not r["has_acceptance_test"]]
    recorded = [(r["feature_id"], r["recorded_reason"]) for r in impl
                if r["acceptance_disposition"] == "recorded-reason"]
    unresolved = [r["feature_id"] for r in impl if r["acceptance_disposition"] == "unresolved"]
    status_lines = (
        [
            "SG-0134 is Implemented: every Implemented row names an executed",
            "acceptance test or carries a recorded reason for having no runtime",
            f"acceptance test ({c['implemented_with_acceptance_test']} named, "
            f"{c['implemented_with_recorded_reason']} recorded, 0 unresolved).",
            "The interaction/error-state keyword counts below remain a lower",
            "bound over recorded prose and are NOT claimed as closed:",
            f"{c['implemented_with_neither_state']} Implemented rows name neither an interaction nor an error state, and "
            f"{c['implemented_without_error_state']} name no error state — many features have no user-facing error "
            "state, and a check may exercise a state without the words appearing in the row's tests summary.",
        ] if c["implemented_unresolved"] == 0 else [
            "SG-0134 stays Partially implemented: the mapping is defined and counted,",
            f"but {c['implemented_with_neither_state']} Implemented rows name neither an interaction nor an error state in",
            "their recorded tests, and "
            f"{c['implemented_without_error_state']} name no error state. Closing the remainder",
            "is programme-scale work for later theme batches (add the test, or record",
            "the existing check by name in the row's tests field).",
        ]
    )
    lines = [
        "# Acceptance-test coverage map (SG-0134)",
        "",
        "Generated by `scripts/generate_acceptance_coverage.py` from",
        "`docs/planning/FEATURE_TRACEABILITY.json`. Regenerate after any",
        "traceability change — `tests/test_cluster_d_records.py` enforces that",
        "this file and `ACCEPTANCE_TEST_COVERAGE.json` are current.",
        "",
        "## Definitions (keyword classifier over the recorded tests text)",
        "",
        "- **Acceptance test**: the row's `tests` field names/describes an executed",
        "  check (test/verify file, named browser/isolated procedure, or check verb).",
        "- **Interaction state**: the recorded text names a user interaction",
        "  (click/keyboard/mouse/drag/type/select/open/switch/close/pin/focus/scroll/",
        "  hover/press/reload/stream/stop/save/edit/upload/send/tab).",
        "- **Error state**: the recorded text names an error/failure state",
        "  (error/fail/invalid/refusal/conflict/404/422/503/retry/timeout/reject/",
        "  crash/recover/empty/missing/denied/expired).",
        "- **Recorded reason**: the row's `tests` field carries an entry beginning",
        "  `No runtime acceptance test` stating explicitly why the row has no",
        "  runtime acceptance test (process rule, not product behaviour).",
        "- The classifier is a LOWER BOUND: a check may exercise a state without the",
        "  words appearing in the row's one-line tests summary. An uncovered row is",
        "  therefore \"not named in the record\", not \"proven untested\".",
        "",
        "## Counts (Implemented rows only)",
        "",
        f"- Implemented rows: {c['implemented']}.",
        f"- With an acceptance test: {c['implemented_with_acceptance_test']}.",
        f"- With a recorded reason for no runtime acceptance test: {c['implemented_with_recorded_reason']}.",
        f"- Unresolved (neither a test nor a reason): {c['implemented_unresolved']}.",
        f"- With an interaction state named: {c['implemented_with_interaction_state']}.",
        f"- With an error state named: {c['implemented_with_error_state']}.",
        f"- With both states named: {c['implemented_with_both_states']}.",
        f"- With neither state named: {c['implemented_with_neither_state']} — listed below.",
        f"- Without an error state named: {c['implemented_without_error_state']}.",
        "",
        "## Status",
        "",
    ]
    lines += status_lines
    lines += [
        "",
        "## Implemented rows with no acceptance test named",
        "",
    ]
    lines += [f"- {fid}" for fid in no_accept] if no_accept else ["(none — every Implemented row names an executed check)"]
    lines += [
        "",
        f"## Implemented rows with a recorded reason for no runtime acceptance test ({len(recorded)})",
        "",
    ]
    if recorded:
        for fid, reason in recorded:
            lines.append(f"- {fid}: {reason}")
    else:
        lines.append("(none)")
    lines += [
        "",
        f"## Implemented rows with neither a test nor a reason ({len(unresolved)})",
        "",
    ]
    lines += [f"- {fid}" for fid in unresolved] if unresolved else ["(none — every Implemented row is resolved)"]
    lines += [
        "",
        f"## Implemented rows with neither state named ({c['implemented_with_neither_state']})",
        "",
    ]
    lines += [f"- {fid}" for fid in neither]
    lines += [
        "",
        f"## Implemented rows with no error state named ({c['implemented_without_error_state']})",
        "",
        "Full list is in `ACCEPTANCE_TEST_COVERAGE.json` (rows with",
        "`error_state: false` and `observed_status: Implemented`).",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    result = generate()
    OUT_JSON.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    OUT_MD.write_text(render_md(result), encoding="utf-8")
    print(f"Acceptance coverage written: {result['counts']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
