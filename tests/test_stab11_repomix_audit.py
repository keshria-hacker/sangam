"""Stabilisation batch 11 (D-STAB11-3, R8): the Repomix audit procedure
is documented and repeatable.

``scripts/repomix_audit.sh`` pins repomix@1.19.0 and packs to /tmp;
``scripts/sweep_dead_code.py`` implements the refined sweep (word-count
over the pack, decorated defs and __all__ exports excluded). These
tests pin the procedure's contract on a fixture tree + fixture pack —
they do not run npx (no network in the suite) and do not depend on a
real pack in /tmp.

Non-vacuity: on the stashed batch-10 baseline neither script exists,
so this file fails at collection there.
"""
from __future__ import annotations

import importlib.util
import os
import subprocess
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
_AUDIT_SH = _ROOT / "scripts" / "repomix_audit.sh"
_SWEEP = _ROOT / "scripts" / "sweep_dead_code.py"


def _load_sweep():
    spec = importlib.util.spec_from_file_location("sweep_dead_code", _SWEEP)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_repomix_audit_script_pins_version_and_packs_to_tmp():
    text = _AUDIT_SH.read_text(encoding="utf-8")
    assert "repomix@${REPOMIX_VERSION}" in text
    assert 'REPOMIX_VERSION="${REPOMIX_VERSION:-1.19.0}"' in text
    # Repomix 1.19.0 accepts directories only as targets: a scripts/*.py
    # glob expands to file paths and it fails with "Target path is not
    # a directory" (found 2026-12-07 when the audit script first ran).
    # Only non-comment lines count — the comment above the npx call
    # explains the rule and names the glob.
    code_lines = [line for line in text.splitlines()
                  if not line.strip().startswith("#")]
    assert not any("scripts/*.py" in line for line in code_lines)
    assert "/tmp/stab11-pack.txt" in text
    assert "audit_duplication.py" in text
    assert "sweep_dead_code.py" in text
    r = subprocess.run(["bash", "-n", str(_AUDIT_SH)], capture_output=True,
                       check=False)
    assert r.returncode == 0, r.stderr.decode()


def test_sweep_excludes_decorated_defs_and_exports(tmp_path):
    mod = _load_sweep()
    (tmp_path / "mainfiles" / "backend").mkdir(parents=True)
    (tmp_path / "mainfiles" / "backend" / "m.py").write_text(
        "from fastapi import APIRouter\n"
        "router = APIRouter()\n\n"
        "__all__ = [\"exported_fn\"]\n\n"
        "@router.get('/x')\n"
        "async def live_handler():\n"
        "    return 1\n\n\n"
        "def exported_fn():\n"
        "    return 2\n\n\n"
        "def genuinely_dead():\n"
        "    return 3\n", encoding="utf-8")
    (tmp_path / "pack.txt").write_text(
        "mainfiles/backend/m.py\nlive_handler exported_fn genuinely_dead\n", encoding="utf-8")
    defs = mod.top_level_defs(tmp_path)
    by_name = {name: excluded for name, _, excluded in defs}
    assert by_name["live_handler"] is True  # decorated: entry point
    assert by_name["exported_fn"] is True  # __all__: exported on purpose
    assert by_name["genuinely_dead"] is False
    rc = mod.main(["--pack", str(tmp_path / "pack.txt"),
                   "--root", str(tmp_path)])
    assert rc == 0


def test_sweep_reports_zero_candidates_on_clean_fixture(tmp_path, capsys):
    mod = _load_sweep()
    (tmp_path / "mainfiles" / "backend").mkdir(parents=True)
    (tmp_path / "mainfiles" / "backend" / "m.py").write_text(
        "def used_fn():\n    return 1\n\n\ndef caller():\n    return used_fn()\n\n\n"
        "def entry():\n    return caller()\n", encoding="utf-8")
    # Pack text mirrors the file plus a caller of the entry point, so
    # every def is referenced at least once outside its own definition.
    (tmp_path / "pack.txt").write_text(
        "def used_fn():\n    return 1\n\n\ndef caller():\n    return used_fn()\n\n\n"
        "def entry():\n    return caller()\n\nresult = entry()\n", encoding="utf-8")
    rc = mod.main(["--pack", str(tmp_path / "pack.txt"),
                   "--root", str(tmp_path)])
    assert rc == 0
    assert "candidates (<=1 occurrence in pack, undecorated, not exported): 0" in capsys.readouterr().out
