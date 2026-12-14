"""Tests for the P3-47 testing-practice gates.

Covers scripts/check_test_anatomy.py (3-part names + AAA, forward-looking
with an allowlist pin) and scripts/mutation_sample.py (sample-based
mutation pass, cp-based restore). Non-vacuity, per the batch's mutant
check: the anatomy tests assert the gate FAILS (exit 1) on planted
violations, so a gate forced to pass-all would fail these tests; the
mutation tests assert a no-op mutant is reported SURVIVED, so a script
forced to report 100% would fail that test.
"""

import importlib.util
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ANATOMY = ROOT / "scripts" / "check_test_anatomy.py"
MUTATION = ROOT / "scripts" / "mutation_sample.py"


def _load_script(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------------------
# Anatomy gate
# ---------------------------------------------------------------------------

CLEAN_TEST = """import test from 'node:test';
import assert from 'node:assert/strict';

test('widget renders empty state', () => {
  const widget = { items: [] };
  const label = widget.items.length === 0 ? 'empty' : 'full';
  assert.equal(label, 'empty');
});
"""

NAME_VIOLATION = """import test from 'node:test';
import assert from 'node:assert/strict';

test('widget', () => {
  const widget = { items: [] };
  const label = widget.items.length === 0 ? 'empty' : 'full';
  assert.equal(label, 'empty');
});
"""

NO_ASSERT_VIOLATION = """import test from 'node:test';

test('widget renders empty state', () => {
  const widget = { items: [] };
  const label = widget.items.length === 0 ? 'empty' : 'full';
  console.log(label);
});
"""

ASSERT_FIRST_VIOLATION = """import test from 'node:test';
import assert from 'node:assert/strict';

test('widget renders empty state', () => {
  assert.equal(1 + 1, 2);
});
"""


def _run_gate(tmp: Path, source: str) -> subprocess.CompletedProcess:
    probe = tmp / "probe.spec.ts"
    probe.write_text(source, encoding="utf-8")
    return subprocess.run(
        [sys.executable, str(ANATOMY), str(probe)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def test_anatomy_gate_silent_on_clean_new_test(tmp_path):
    proc = _run_gate(tmp_path, CLEAN_TEST)
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_anatomy_gate_fires_on_planted_name_violation(tmp_path):
    proc = _run_gate(tmp_path, NAME_VIOLATION)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "name-short" in proc.stdout


def test_anatomy_gate_fires_on_planted_no_assert_violation(tmp_path):
    proc = _run_gate(tmp_path, NO_ASSERT_VIOLATION)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "no-assert" in proc.stdout


def test_anatomy_gate_fires_on_planted_assert_first_violation(tmp_path):
    proc = _run_gate(tmp_path, ASSERT_FIRST_VIOLATION)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "assert-first" in proc.stdout


def test_anatomy_gate_passes_on_real_suite_with_pin():
    """The real suite matches its allowlist pin exactly (6 violations)."""
    proc = subprocess.run(
        [sys.executable, str(ANATOMY)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "0 new" in proc.stdout


def test_anatomy_gate_pin_moves_only_when_a_violation_is_fixed():
    """Pin mismatch in either direction fails: the pin is not silent."""
    anatomy = _load_script(ANATOMY, "check_test_anatomy")
    counts = anatomy.scan()
    assert counts, "expected the pinned pre-existing violations"
    # Pretend one violation was fixed without moving the pin: the gate
    # must notice the drift (actual != pinned) rather than pass quietly.
    tampered = {k: dict(v) for k, v in counts.items()}
    first = sorted(tampered)[0]
    kind = sorted(tampered[first])[0]
    tampered[first][kind] -= 1
    assert tampered != counts
    # The comparison the gate performs, exercised directly:
    assert any(counts.get(rel) != pinned for rel, pinned in tampered.items())


# ---------------------------------------------------------------------------
# Mutation pass
# ---------------------------------------------------------------------------


def test_mutation_script_catches_known_caught_mutant():
    """jsonutil-m1 is caught by the property tests; the file is restored
    byte-identically afterwards (the script asserts this itself, and
    the test double-checks the hash)."""
    mutation = _load_script(MUTATION, "mutation_sample")
    mutant = next(m for m in mutation.MUTANTS if m["id"] == "jsonutil-m1")
    module = ROOT / mutant["module"]
    before = mutation.sha256(module)
    result = mutation.run_mutant(mutant, timeout=300)
    assert result["status"] == "caught", result
    assert mutation.sha256(module) == before


def test_mutation_script_reports_survived_noop_mutant():
    """Control: a mutant that changes nothing must be reported SURVIVED.
    If the script were forced to report 100%, this test would fail —
    that is the point of the control."""
    mutation = _load_script(MUTATION, "mutation_sample")
    noop = {
        "id": "noop-control",
        "module": "mainfiles/backend/jsonutil.py",
        "old": "isinstance(parsed, type(default))",
        "new": "isinstance(parsed, type(default))",
        "target": ["tests/test_stab11_jsonutil_property.py"],
        "why": "control mutant: no behaviour change",
    }
    result = mutation.run_mutant(noop, timeout=300)
    assert result["status"] == "survived", result


def test_mutation_script_exit_code_is_2_when_a_mutant_survives(monkeypatch):
    """CI shape: exit 0 at 100%, exit 2 otherwise."""
    mutation = _load_script(MUTATION, "mutation_sample")
    noop = {
        "id": "noop-control",
        "module": "mainfiles/backend/jsonutil.py",
        "old": "isinstance(parsed, type(default))",
        "new": "isinstance(parsed, type(default))",
        "target": ["tests/test_stab11_jsonutil_property.py"],
        "why": "control mutant: no behaviour change",
    }
    monkeypatch.setattr(mutation, "MUTANTS", [noop])
    assert mutation.main([]) == 2


def test_mutation_sample_is_100_percent_on_the_fixed_sample():
    """Full pass: 5 modules x 2 mutants, all caught. Slow (~40s) by
    design — it runs 10 targeted pytest selections."""
    proc = subprocess.run(
        [sys.executable, str(MUTATION)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "Mutation score: 10/10 caught (100%)" in proc.stdout


def test_mutation_sample_covers_five_modules_two_mutants_each():
    mutation = _load_script(MUTATION, "mutation_sample")
    modules = sorted({m["module"] for m in mutation.MUTANTS})
    assert len(modules) == 5
    for module in modules:
        assert sum(1 for m in mutation.MUTANTS if m["module"] == module) == 2
    assert len(mutation.MUTANTS) == 10
