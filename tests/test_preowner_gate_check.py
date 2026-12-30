"""Integrity tests for the PRE-OWNER-GATE harness (Lane U prep).

The script reports numbers only: it must never print a secret
value and never claim the gate passed. The checklist doc must keep
every required section so a later gate run cannot quietly skip a
leg. Fake secret shapes are built dynamically, never literal.
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_SCRIPT = _ROOT / "scripts" / "preowner_gate_check.py"
_DOC = _ROOT / "docs" / "planning" / "packet0" / "PREOWNER_GATE.md"


def _load():
    spec = importlib.util.spec_from_file_location(
        "preowner_gate_check", _SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_doc_keeps_every_gate_section():
    text = _DOC.read_text(encoding="utf-8")
    for needle in (
        "preparation only",
        "not a gate verdict",
        "Exact-candidate identity stamp",
        "Secret scan",
        "Fresh extraction",
        "Frozen first-open",
        "fresh data and old data",
        "Second launch",
        "Browser must not open",
        "PowerShell 5.1",
        "counting rules",
        "Known-failure ledger",
        "Rollback",
        "backup/restore proof",
        "Owner Windows proof",
        "one step at a time",
        "dated, build-specific",
        "SB-03",
        "SB-07",
        "455,000",
    ):
        assert needle in text, needle
    # The doc must never claim a current build passed.
    assert "gate passed for this candidate / not passed" in text


def test_secret_scan_counts_without_printing_values(tmp_path):
    module = _load()
    fake = "sk-" + "A" * 24
    (tmp_path / "a.py").write_text(f"KEY = '{fake}'\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("nothing here\n", encoding="utf-8")
    scan = module.secret_shaped_scan(tmp_path, ["a.py", "b.py"])
    assert scan["total_matches"] == 1
    assert scan["by_pattern"]["openai-style-key"] == 1
    assert scan["files_with_hits"] == ["a.py"]
    assert fake not in json.dumps(scan)


def test_script_itself_has_no_secret_shaped_literal():
    module = _load()
    scan = module.secret_shaped_scan(
        _ROOT, ["scripts/preowner_gate_check.py",
                "tests/test_preowner_gate_check.py",
                "docs/planning/packet0/PREOWNER_GATE.md"])
    assert scan["total_matches"] == 0, scan


def test_first_load_matches_repo_budget_method():
    module = _load()
    result = module.first_load(_ROOT)
    assert result is not None
    assert result["budget_bytes_gz"] == 455_000
    assert result["bytes_gz"] > 0
    assert result["headroom_bytes"] == 455_000 - result["bytes_gz"]
    assert result["file_count"] >= 10


def test_collect_reports_identity_without_verdict():
    module = _load()
    report = module.collect(_ROOT)
    # Isolated-suite copies have no .git: identity is honestly None
    # there, a full hash in a real checkout. Never a fake hash.
    assert report["head"] is None or len(report["head"]) == 40
    assert report["tree"] is None or len(report["tree"]) == 40
    assert isinstance(report["tracked_file_count"], int)
    assert isinstance(report["test_file_count"], int)
    assert "NOT A GATE VERDICT" in report["verdict"]
    blob = json.dumps(report).lower()
    assert "gate passed" not in blob
    assert '"pass"' not in blob


def test_cli_json_is_parseable_and_verdict_free():
    out = subprocess.run(
        [sys.executable, str(_SCRIPT), "--json"],
        capture_output=True, text=True, timeout=120, check=True)
    report = json.loads(out.stdout)
    assert report["head"] is None or len(report["head"]) == 40
    assert "NOT A GATE VERDICT" in report["verdict"]
