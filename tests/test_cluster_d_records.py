"""P0 cluster D record checks (SG-0113/0114/0116/0117/0118/0119/0122/0129/0130/0132/0134/0137).

Docs/process + licensing batch: the records (reference inventory, SBOM,
five-state inventory, acceptance-test coverage, duplication audit, historical
reports) are verified by audit + drift checks rather than product code. Each
test either validates a record against its source of truth or proves the
generated record is current (regenerate-and-compare).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
for _p in (str(_ROOT / "scripts"), str(_ROOT / "mainfiles")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import check_reference_inventory  # noqa: E402
import generate_acceptance_coverage as coverage  # noqa: E402
import generate_feature_inventory as inventory  # noqa: E402
import generate_sbom as sbom  # noqa: E402

PLANNING = _ROOT / "docs" / "planning"

# SG-0129 (decision D2): the 11 integration-program topic reports + the
# architecture diagram deleted in 8d2f4ee (2026-10-24), recoverable from git
# history — retention as recoverable history, not restored live files.
DELETED_REPORT_PATHS = [
    "integration-program/ANALYTICS.md",
    "integration-program/DESIGN_POLISH.md",
    "integration-program/FOUNDATION.md",
    "integration-program/IMAGE_GEN.md",
    "integration-program/LEARNING_MODE.md",
    "integration-program/MEMORY_UPGRADE.md",
    "integration-program/MULTI_AGENT.md",
    "integration-program/OUTPUT_QUALITY.md",
    "integration-program/PROGRAM.md",
    "integration-program/SKILL_PACKS.md",
    "integration-program/VOICE.md",
    "integration-program/architecture-diagram.html",
]


def test_reference_inventory_schema_valid():
    assert check_reference_inventory.check() == []


def test_reference_inventory_counts():
    entries = json.loads((PLANNING / "REFERENCE_INVENTORY.json").read_text(encoding="utf-8"))
    assert len(entries) == 95
    from collections import Counter

    counts = Counter(e["review_status"] for e in entries)
    assert counts["reviewed"] == 23
    assert counts["mentioned-only"] == 43
    assert counts["not-reviewed"] == 29
    assert all(e["extracted_ideas"] for e in entries if e["review_status"] == "reviewed")


def test_no_reference_source_directories():
    """SG-0116/SG-0119 no-copy guard: no reference source lives in the repo."""
    assert not (_ROOT / "cooking").exists()
    entries = json.loads((PLANNING / "REFERENCE_INVENTORY.json").read_text(encoding="utf-8"))
    top_level = {p.name for p in _ROOT.iterdir() if p.is_dir()}
    present = [e["repository"] for e in entries if e["repository"] in top_level]
    assert present == [], f"reference-source directories present in repo root: {present}"


def test_sbom_covers_pins_and_is_current():
    generated = sbom.generate(sys.executable)
    assert generated["checks"]["missing_from_venv"] == []
    assert generated["checks"]["gpl_family_among_direct"] == []
    assert generated["checks"]["gpl_family_among_installed"] == []
    stored = json.loads((PLANNING / "SBOM.json").read_text(encoding="utf-8"))
    # The stored SBOM is a snapshot of the development venv (it includes
    # desktop extras such as pyinstaller/pywebview and exact pip/setuptools
    # versions). A fresh CI environment installs only requirements.txt +
    # requirements-dev.txt, so byte-identical regeneration of the whole
    # installed set can never hold there — that exact-match assertion is
    # what failed CI verify. What must hold in every environment: the
    # direct-dependency record is current (same pins, same licenses, exact
    # pins installed at the pinned version; range pins may resolve to any
    # version inside the range), and the stored record is self-consistent.
    assert generated["checks"]["pinned_count"] == stored["checks"]["pinned_count"]
    assert generated["checks"]["exact_pinned_count"] == stored["checks"]["exact_pinned_count"]
    assert generated["checks"]["range_pinned"] == stored["checks"]["range_pinned"]
    gen_direct = {d["name"]: d for d in generated["direct_dependencies"]}
    stored_direct = {d["name"]: d for d in stored["direct_dependencies"]}
    assert set(gen_direct) == set(stored_direct)
    for name, dep in gen_direct.items():
        old = stored_direct[name]
        assert dep["pinned_version"] == old["pinned_version"], name
        assert dep["license"] == old["license"], name
        if dep["pinned_version"].startswith("==") and dep["installed_version"] is not None:
            assert dep["installed_version"] == dep["pinned_version"][2:], name
    rendered = sbom.render_md(stored)
    assert rendered == (PLANNING / "SOFTWARE_COMPOSITION.md").read_text(encoding="utf-8")
    pins = sbom.parse_pins(_ROOT / "requirements.txt")
    assert {d["name"] for d in stored["direct_dependencies"]} == set(pins)
    gated = [d for d in stored["direct_dependencies"] if d["installed_version"] is None]
    assert [d["name"] for d in gated] == ["python-magic-bin"]


def test_feature_inventory_is_current():
    result, failures, total = inventory.generate(PLANNING / "FEATURE_INVENTORY_FAILURES.txt")
    assert total == 733
    stored = json.loads((PLANNING / "FEATURE_INVENTORY.json").read_text(encoding="utf-8"))
    assert result == stored
    assert inventory.render_md(result, failures, total) == (PLANNING / "FEATURE_INVENTORY.md").read_text(encoding="utf-8")
    assert sum(result["counts"].values()) == 733
    assert result["counts"].get("Missing", 0) == 0


def test_acceptance_coverage_is_current_and_implemented_have_tests():
    result = coverage.generate()
    stored = json.loads((PLANNING / "ACCEPTANCE_TEST_COVERAGE.json").read_text(encoding="utf-8"))
    assert result == stored
    assert coverage.render_md(result) == (PLANNING / "ACCEPTANCE_TEST_COVERAGE.md").read_text(encoding="utf-8")
    impl = [r for r in result["rows"] if r["observed_status"] == "Implemented"]
    assert len(impl) == result["counts"]["implemented"]
    # Every Implemented row has a non-empty tests entry (true for all 733 rows).
    traceability = json.loads((PLANNING / "FEATURE_TRACEABILITY.json").read_text(encoding="utf-8"))
    assert all(r.get("tests") for r in traceability if r["observed_status"] == "Implemented")
    # SG-0134 close-out (D-CLOSE-2): every Implemented row must name an
    # executed acceptance test or carry an explicit recorded reason for
    # having no runtime acceptance test. The rows with no named check are
    # exactly FEATURE_INVENTORY.json's "Not Verified" set, and every one of
    # them carries a recorded reason — the unresolved set is empty and can
    # never grow: no row may flip to Implemented without naming an executed
    # check or recording its reason.
    inventory_rows = json.loads((PLANNING / "FEATURE_INVENTORY.json").read_text(encoding="utf-8"))["rows"]
    not_verified = {r["feature_id"] for r in inventory_rows if r["inspection"] == "Not Verified"}
    without_test = {r["feature_id"] for r in impl if not r["has_acceptance_test"]}
    assert without_test == not_verified, (
        f"Implemented rows without an acceptance test must equal the known "
        f"Not Verified set; extra={sorted(without_test - not_verified)}, "
        f"missing={sorted(not_verified - without_test)}"
    )
    recorded = {r["feature_id"] for r in impl if r["acceptance_disposition"] == "recorded-reason"}
    unresolved = {r["feature_id"] for r in impl if r["acceptance_disposition"] == "unresolved"}
    assert recorded == without_test, (
        f"every Implemented row without a named test must carry a recorded "
        f"reason; without_reason={sorted(without_test - recorded)}"
    )
    assert unresolved == set(), f"Implemented rows with neither a test nor a reason: {sorted(unresolved)}"
    assert result["counts"]["implemented_unresolved"] == 0
    assert result["counts"]["implemented_with_acceptance_test"] + len(recorded) == len(impl)


def test_historical_reports_retrievable_from_git():
    """SG-0129/D2: every deleted report path reads back from git history."""
    proc = subprocess.run(["git", "rev-parse", "--git-dir"], cwd=_ROOT,
                          capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        import pytest

        pytest.skip("not a git checkout")
    proc = subprocess.run(["git", "cat-file", "-t", "8d2f4ee^"], cwd=_ROOT,
                          capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        import pytest

        pytest.skip("baseline commit 8d2f4ee not in this checkout")
    missing = []
    for path in DELETED_REPORT_PATHS:
        proc = subprocess.run(["git", "show", f"8d2f4ee^:{path}"], cwd=_ROOT,
                              capture_output=True, text=True, check=False)
        if proc.returncode != 0 or not proc.stdout.strip():
            missing.append(path)
    assert missing == [], f"deleted reports NOT recoverable from git history: {missing}"


def test_no_live_route_duplicates():
    import audit_duplication  # noqa: PLC0415 - app import needs the scrubbed env

    assert audit_duplication.check_live_route_duplicates() == []


def test_duplication_audit_is_current():
    import audit_duplication  # noqa: PLC0415 - app import needs the scrubbed env

    route_dups = audit_duplication.check_live_route_duplicates()
    js_dups = audit_duplication.scan_frontend_duplicates()
    shared = audit_duplication.count_shared_module_names()
    config_files = audit_duplication.list_config_files()
    redis = audit_duplication.check_compose_redis()
    rendered = audit_duplication.render_md(route_dups, js_dups, shared, config_files, redis)
    assert rendered == (PLANNING / "DUPLICATION_AUDIT.md").read_text(encoding="utf-8")
    assert route_dups == []
    assert redis["identical"] is True


def test_traceability_evidence_pointers_exist_in_repo():
    # Verification step 2a (2026-12-16): every evidence pointer in
    # FEATURE_TRACEABILITY.json must resolve to a real in-repo path.
    # Three pointers had rotted: SG-0168/SG-0169 cited the deliberately
    # removed api_routes/system_routes.py (HTTP backup stays 404 by
    # decision; the CLI is the real surface) and SG-0658 cited a probe
    # script under ~/workspace, outside the repo. Section suffixes
    # ("path.md: Heading", "ARCHITECTURE.md §13.2") are stripped.
    import re

    traceability = json.loads(
        (PLANNING / "FEATURE_TRACEABILITY.json").read_text(encoding="utf-8")
    )
    missing = []
    for row in traceability:
        for pointer in row.get("evidence", []):
            path = re.split(r"\s+§", pointer.split(":")[0].strip())[0].strip()
            if path.startswith("~") or not (_ROOT / path).exists():
                missing.append((row["feature_id"], pointer))
    assert missing == []
