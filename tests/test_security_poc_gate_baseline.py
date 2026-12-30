"""Security PoC gate baseline (PR #25 whole-tree diff, 2026-12-26).

The gate is diff-scoped, but development vs the ancient main makes
the PR diff the whole tree, so 219 pre-existing validated HIGHs
(mostly scanner noise) failed the check. The reviewed baseline
grandfathers exactly those findings by file + rule + flagged-line
hash; any new sink, or an edited flagged line, must still fail.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_GATE = _ROOT / "scripts" / "security_poc_gate.py"
_BASELINE = _ROOT / "scripts" / "security_poc_baseline.json"

VULN = "result = eval(user_input)\n"
CLEAN = "result = 1 + 1\n"


def _run_gate(tmp_path: Path, files: list[Path], *extra: str):
    return subprocess.run(
        [sys.executable, str(_GATE), "--baseline",
         str(tmp_path / "baseline.json"), *extra,
         *[str(f) for f in files]],
        capture_output=True, text=True, cwd=tmp_path, timeout=300, check=False)


def test_new_validated_high_fails_without_baseline(tmp_path):
    vuln = tmp_path / "vuln.py"
    vuln.write_text(VULN, encoding="utf-8")
    proc = _run_gate(tmp_path, [vuln])
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "NEW validated HIGH" in proc.stdout


def test_baselined_finding_passes_but_edited_line_fails(tmp_path):
    vuln = tmp_path / "vuln.py"
    vuln.write_text(VULN, encoding="utf-8")
    proc = _run_gate(tmp_path, [vuln], "--write-baseline")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    proc = _run_gate(tmp_path, [vuln])
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "1 known baseline" in proc.stdout
    # Editing the flagged line changes its hash: no longer grandfathered.
    vuln.write_text("result = eval(other_input)\n", encoding="utf-8")
    proc = _run_gate(tmp_path, [vuln])
    assert proc.returncode == 1, proc.stdout + proc.stderr


def test_clean_file_passes(tmp_path):
    clean = tmp_path / "clean.py"
    clean.write_text(CLEAN, encoding="utf-8")
    proc = _run_gate(tmp_path, [clean])
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_committed_baseline_is_well_formed():
    data = json.loads(_BASELINE.read_text(encoding="utf-8"))
    assert data["total"] == sum(e["count"] for e in data["findings"])
    assert data["total"] > 0
    for entry in data["findings"]:
        assert entry["file"] and entry["rule"]
        assert len(entry["line_sha256"]) == 64
        int(entry["line_sha256"], 16)
