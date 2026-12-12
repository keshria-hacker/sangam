#!/usr/bin/env python3
"""Per-skill security+eval CI gate (P8-EVAL-2 shape).

Reads a JSON manifest:
  {"skill": {"id", "description", "prompt_template", "allowed_tools"},
   "security_findings": [{"severity": "high|medium|low", ...}],
   "runtime_tools": ["..."]            (optional; omit = unknown),
   "suite": {"approved": bool, "case_count": int,
             "latest_pass_rate": float|null} | null,
   "min_pass_rate": 0.8, "min_cases": 1}

Prints the verdict JSON; exit 0 only on pass (blocked/fail exit 1 —
missing evidence never passes CI).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.eval_depth import skill_ci_gate  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True,
                        help="Path to the gate manifest JSON file.")
    args = parser.parse_args()
    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    runtime = manifest.get("runtime_tools")
    verdict = skill_ci_gate(
        manifest.get("skill") or {},
        security_findings=manifest.get("security_findings") or [],
        runtime_tools=set(runtime) if isinstance(runtime, list) else None,
        suite=manifest.get("suite"),
        min_pass_rate=float(manifest.get("min_pass_rate", 0.8)),
        min_cases=int(manifest.get("min_cases", 1)),
    )
    print(json.dumps(verdict, indent=2))
    return 0 if verdict["verdict"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
