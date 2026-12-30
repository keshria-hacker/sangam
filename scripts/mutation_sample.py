#!/usr/bin/env python3
"""Sample-based mutation testing pass (P3-47, D-P47-2, D-P47-5).

Runs the guide's section 4 "watching the watchman" check on a fixed
sample: 5 small, pure backend modules, 2 mutants each (10 mutants).
A mutant is CAUGHT when its targeted test selection fails with the
mutant applied, SURVIVED when the tests still pass.

Restore discipline (the standing rule): every mutant is applied over a
``cp``-style backup (``shutil.copy2`` to a temp file) and restored in a
``finally`` block; the restore is verified byte-identical by SHA-256
before the next mutant runs. No ``git checkout --`` on a dirty tree,
ever — the backup/restore works on uncommitted work too. If a restore
ever mismatches, the script aborts with exit 3 and names the file.

CI shape: exit 0 when the score is 100% (all mutants caught), exit 2
otherwise. The test-quality gate (``scripts/quality.sh``) runs this as
a REPORT-ONLY step in v1: its exit code is advisory, never blocking
(D-P47-2).

Run with the project venv so the targeted pytest selections import the
app the same way the suite does, e.g.::

    .venv-linux/bin/python scripts/mutation_sample.py

Options: ``--list`` prints the mutant table; ``--only <id>`` runs one
mutant (debugging); ``--timeout <seconds>`` caps each pytest run.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# proxy env vars poison httpx URL parsing at collection (D-STAB14-3);
# strip them the same way scripts/quality.sh does.
PROXY_VARS = (
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "http_proxy",
    "https_proxy",
    "ALL_PROXY",
    "all_proxy",
    "NO_PROXY",
    "no_proxy",
)

# Fixed sample (D-P47-5): small pure modules with fast, targeted tests.
# Each mutant's `old` string occurs exactly once in its module (the
# script asserts that before applying it).
MUTANTS: list[dict] = [
    {
        "id": "jsonutil-m1",
        "module": "mainfiles/backend/jsonutil.py",
        "old": "isinstance(parsed, type(default))",
        "new": "isinstance(parsed, type(raw))",
        "target": ["tests/test_stab11_jsonutil_property.py"],
        "why": "type check against the raw input instead of the default",
    },
    {
        "id": "jsonutil-m2",
        "module": "mainfiles/backend/jsonutil.py",
        "old": "not isinstance(parsed, type(default))",
        "new": "isinstance(parsed, type(default))",
        "target": ["tests/test_stab11_jsonutil_property.py"],
        "why": "inverted type-mismatch guard returns the corrupt value",
    },
    {
        "id": "eval-scoring-m1",
        "module": "mainfiles/backend/eval_scoring.py",
        "old": "        score = 0.0",
        "new": "        score = 1.0",
        "target": [
            "tests/test_eval_routing_cluster.py::test_score_eval_reply_expected_string_and_quality"
        ],
        "why": "empty reply scores a perfect 1.0 instead of 0.0",
    },
    {
        "id": "eval-scoring-m2",
        "module": "mainfiles/backend/eval_scoring.py",
        "old": "passed_count / len(checks)",
        "new": "passed_count / (len(checks) + 1)",
        "target": [
            "tests/test_eval_routing_cluster.py::test_score_eval_reply_expected_string_and_quality"
        ],
        "why": "score denominator off by one; a perfect reply scores 0.75",
    },
    {
        "id": "stage-timing-m1",
        "module": "mainfiles/backend/stage_timing.py",
        "old": "            return None",
        "new": "            return 0.0",
        "target": ["tests/test_performance_cluster.py", "-k", "stage_timer"],
        "why": "stop() on a never-started stage reports 0.0, not None",
    },
    {
        "id": "stage-timing-m2",
        "module": "mainfiles/backend/stage_timing.py",
        "old": "value = max(0.0, round(float(ms), 1))",
        "new": "value = round(float(ms), 1)",
        "target": ["tests/test_performance_cluster.py", "-k", "stage_timer"],
        "why": "record() no longer clamps negative durations to 0",
    },
    {
        "id": "log-redaction-m1",
        "module": "mainfiles/backend/log_redaction.py",
        "old": "if isinstance(record.msg, str):",
        "new": "if isinstance(record.msg, bytes):",
        "target": ["tests/test_security_redaction.py"],
        "why": "string log messages are never redacted",
    },
    {
        "id": "log-redaction-m2",
        "module": "mainfiles/backend/log_redaction.py",
        "old": "return tuple(_redact_value(v) for v in value)",
        "new": "return value",
        "target": ["tests/test_security_redaction.py"],
        "why": "tuple log args (the usual %s form) pass through unredacted",
    },
    {
        "id": "postprocessor-m1",
        "module": "mainfiles/backend/response_postprocessor.py",
        "old": '_ELIGIBLE_MODES = {"factual", "analysis"}',
        "new": '_ELIGIBLE_MODES = {"factual", "analysis", "coding"}',
        "target": ["tests/test_postprocessor.py"],
        "why": "coding-mode replies get a hedge they must not get",
    },
    {
        "id": "postprocessor-m2",
        "module": "mainfiles/backend/response_postprocessor.py",
        "old": "if _already_hedged(text) or _has_hedge_suffix(text):",
        "new": "if _already_hedged(text):",
        "target": ["tests/test_postprocessor.py"],
        "why": "already-hedged replies get a second hedge stacked on top",
    },
]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_mutant(mutant: dict, timeout: int) -> dict:
    """Apply one mutant, run its tests, restore byte-identically.

    Returns {"id", "status": "caught"|"survived", "detail"}.
    Raises RuntimeError if the restore is not byte-identical.
    """
    module = ROOT / mutant["module"]
    before = sha256(module)
    with tempfile.TemporaryDirectory(prefix="sangam-mutant-") as tmp:
        backup = Path(tmp) / module.name
        shutil.copy2(module, backup)  # cp-based backup, never git checkout
        try:
            text = module.read_text(encoding="utf-8")
            if text.count(mutant["old"]) != 1:
                raise RuntimeError(
                    f"{mutant['id']}: expected exactly 1 occurrence of the "
                    f"mutant anchor in {mutant['module']}, found "
                    f"{text.count(mutant['old'])}"
                )
            module.write_text(text.replace(mutant["old"], mutant["new"]), encoding="utf-8")
            env = {k: v for k, v in os.environ.items() if k not in PROXY_VARS}
            env["PYTHONUNBUFFERED"] = "1"
            result = subprocess.run(
                [sys.executable, "-m", "pytest", *mutant["target"], "-q", "-p", "no:cacheprovider"],
                cwd=ROOT,
                env=env,
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
            caught = result.returncode != 0
            detail = ""
            if not caught:
                detail = "tests passed with the mutant applied"
            else:
                tail = (result.stdout + result.stderr).strip().splitlines()
                detail = tail[-1] if tail else f"pytest exit {result.returncode}"
        finally:
            shutil.copy2(backup, module)
            after = sha256(module)
            if after != before:
                raise RuntimeError(
                    f"{mutant['id']}: RESTORE FAILED for {mutant['module']} "
                    f"(sha256 {before[:12]} -> {after[:12]}); the mutated "
                    "file was left in place — inspect before continuing"
                )
    return {
        "id": mutant["id"],
        "status": "caught" if caught else "survived",
        "detail": detail,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true", help="Print the mutant table and exit.")
    parser.add_argument("--only", metavar="ID", help="Run a single mutant by id.")
    parser.add_argument(
        "--timeout", type=int, default=300, help="Seconds allowed per pytest run (default 300)."
    )
    args = parser.parse_args(argv)

    if args.list:
        for mutant in MUTANTS:
            print(f"{mutant['id']:22s} {mutant['module']} — {mutant['why']}")
        return 0

    selected = MUTANTS
    if args.only:
        selected = [m for m in MUTANTS if m["id"] == args.only]
        if not selected:
            print(f"Unknown mutant id: {args.only}", file=sys.stderr)
            return 2

    results = []
    for mutant in selected:
        print(f"[{mutant['id']}] {mutant['why']} ...", flush=True)
        result = run_mutant(mutant, args.timeout)
        results.append(result)
        print(f"[{mutant['id']}] {result['status'].upper()}: {result['detail']}", flush=True)

    caught = sum(1 for r in results if r["status"] == "caught")
    total = len(results)
    score = 100.0 * caught / total if total else 0.0
    print(f"\nMutation score: {caught}/{total} caught ({score:.0f}%)")
    for result in results:
        if result["status"] != "caught":
            print(f"  SURVIVED: {result['id']}")
    return 0 if caught == total else 2


if __name__ == "__main__":
    raise SystemExit(main())
