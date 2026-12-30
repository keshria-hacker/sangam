"""Run one deterministic slice of the normal tests/ collection under coverage."""
from __future__ import annotations

import argparse
import hashlib
import os
import re
from pathlib import Path

import pytest


class TestSlice:
    def __init__(self, index: int, count: int):
        self.index = index
        self.count = count

    def pytest_ignore_collect(self, collection_path: Path):
        # Partition files, never individual cases sharing a module fixture.
        # Returning None lets pytest apply its usual discovery exclusions.
        if collection_path.match("test_*.py"):
            path = collection_path.relative_to(Path.cwd()).as_posix()
            bucket = int.from_bytes(hashlib.sha256(path.encode()).digest()[:4], "big")
            if bucket % self.count != self.index:
                return True
        return None

    def pytest_terminal_summary(self, terminalreporter):
        if not os.environ.get("GITHUB_ACTIONS"):
            return
        failures = set()
        for key in ("failed", "error"):
            for report in terminalreporter.stats.get(key, []):
                path = Path(report.location[0])
                failures.add(report.nodeid.split("[", 1)[0])
                # Show source locations without printing exception contents,
                # captured output, or parametrized values in annotations.
                crash = getattr(report.longrepr, "reprcrash", None)
                if crash and str(crash.path).endswith(str(path)) and re.fullmatch(
                        r"tests/[a-zA-Z0-9_./-]+\.py", path.as_posix()):
                    print(f"::notice file={path.as_posix()},line={crash.lineno}::"
                          f"Failure during test {report.when}")
                for name, value in report.user_properties:
                    if name == "code_tool_ranking" and re.fullmatch(r"[a-z_, ]{1,256}", str(value)):
                        print(f"::notice::Code tool ranking: {value}")
        if failures:
            batch = []
            for name in sorted(failures):
                safe_name = re.sub(r"[^a-zA-Z0-9_./:-]", "_", name)
                if len(", ".join([*batch, safe_name])) > 3400 and batch:
                    print("::notice::Failing tests: " + ", ".join(batch))
                    batch.clear()
                batch.append(safe_name)
            print("::notice::Failing tests: " + ", ".join(batch))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("index", type=int)
    parser.add_argument("count", type=int)
    args = parser.parse_args()
    if not 0 <= args.index < args.count:
        parser.error("index must be in [0, count)")
    raise SystemExit(pytest.main(["tests", "-q", "--tb=short"], plugins=[TestSlice(args.index, args.count)]))
