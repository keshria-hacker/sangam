"""Gate: ``ruff check tests/`` must be zero (Phase 2D batch FIN-7).

The tests/ tree was driven to zero ruff errors (498 -> 0) and the zero is
pinned here so it cannot drift back silently: the normal verification path
runs this test (and scripts/quality.sh runs the same check before pytest).
Non-vacuity is proven inside this file: _test_ruff_detects_a_violation runs
ruff over a scratch tree with a real violation and asserts it exits non-zero,
so a passing gate means the tree is clean, not that the check is blind.
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUFF = ROOT / ".venv-linux" / "bin" / "ruff"


def _ruff_cmd():
    if RUFF.is_file():
        return [str(RUFF)]
    return [sys.executable, "-m", "ruff"]


def test_ruff_tests_tree_is_clean():
    """ruff check tests/ exits 0 — the FIN-7 zero, pinned."""
    proc = subprocess.run(
        [*_ruff_cmd(), "check", "tests/"],
        cwd=ROOT, capture_output=True, text=True, timeout=300, check=False,
    )
    assert proc.returncode == 0, (
        "ruff check tests/ is not clean (FIN-7 pinned zero):\n" + proc.stdout + proc.stderr
    )


def test_ruff_detects_a_violation(tmp_path):
    """Non-vacuity: the same ruff flags a real violation in a scratch tree."""
    bad = tmp_path / "bad.py"
    bad.write_text("import os\n\n\ndef f():\n    return 1\n", encoding="utf-8")
    proc = subprocess.run(
        [*_ruff_cmd(), "check", "--isolated", "--select", "F401", str(bad)],
        cwd=ROOT, capture_output=True, text=True, timeout=60, check=False,
    )
    assert proc.returncode != 0, "ruff did not flag the unused import (F401)"
    assert "F401" in proc.stdout
