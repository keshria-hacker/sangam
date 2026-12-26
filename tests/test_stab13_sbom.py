"""Stabilisation batch 13 (D-STAB13-4): SBOM generator pin parsing.

The pre-batch regex (``^([A-Za-z0-9_.\\-]+)==([^\\s;]+)``) missed any
requirement with bracketed extras and any range pin, so the SBOM counted
26 direct dependencies while ``requirements.txt`` pins 28 packages with
``==`` plus chromadb on a range. These tests pin the fixed behaviour:
extras parse, range pins parse, and the generated SBOM agrees.

Count history: 29 at STAB-13 (28 ``==`` + chromadb range) -> 30 in the
close-out re-baseline (2026-12-10): P3-55 added ``playwright==1.64.0``
(the server-side render check, backend/render_browser.py) -> 31 at
suitefix-y2 (2026-12-24): ``tokenizers>=0.13.2,<1`` range pin (MiniLM
truncation API) joined, so the totals are 29 exact + 2 range = 31,
matching docs/planning/SOFTWARE_COMPOSITION.md. The pin moves when
requirements.txt gains a dependency — that is the test working, not drift.
"""

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
for _p in (str(_ROOT / "scripts"), str(_ROOT / "mainfiles")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import generate_sbom as sbom  # noqa: E402


def test_parse_pins_covers_extras_and_range(tmp_path):
    req = tmp_path / "requirements.txt"
    req.write_text(
        "fastapi==0.141.1\n"
        "uvicorn[standard]==0.34.0\n"
        "sqlalchemy[asyncio]==2.0.51\n"
        "chromadb>=1.5.0,<2.0.0\n"
        "python-magic==0.4.27; sys_platform != \"win32\"\n"
        "# a comment line\n"
        "\n",
        encoding="utf-8",
    )
    pins = sbom.parse_pins(req)
    assert pins["fastapi"] == "==0.141.1"
    assert pins["uvicorn"] == "==0.34.0"
    assert pins["sqlalchemy"] == "==2.0.51"
    assert pins["chromadb"] == ">=1.5.0,<2.0.0"
    assert pins["python-magic"] == "==0.4.27"
    assert len(pins) == 5


def test_parse_pins_real_requirements_counts_31():
    pins = sbom.parse_pins(_ROOT / "requirements.txt")
    assert len(pins) == 31, f"expected 31 direct pins, got {len(pins)}: {sorted(pins)}"
    assert pins["uvicorn"] == "==0.34.0"
    assert pins["sqlalchemy"] == "==2.0.51"
    assert pins["chromadb"] == ">=1.5.0,<2.0.0"
    assert pins["tokenizers"] == ">=0.13.2,<1"
    exact = [n for n, spec in pins.items() if spec.startswith("==")]
    assert len(exact) == 29


def test_generate_records_range_pin_and_no_gpl():
    generated = sbom.generate(sys.executable)
    assert generated["checks"]["pinned_count"] == 31
    assert generated["checks"]["exact_pinned_count"] == 29
    assert generated["checks"]["range_pinned"] == ["chromadb", "tokenizers"]
    assert generated["checks"]["missing_from_venv"] == []
    assert generated["checks"]["gpl_family_among_direct"] == []
    names = {d["name"] for d in generated["direct_dependencies"]}
    assert {"uvicorn", "sqlalchemy", "chromadb"} <= names
    chroma = next(d for d in generated["direct_dependencies"] if d["name"] == "chromadb")
    assert chroma["pinned_version"] == ">=1.5.0,<2.0.0"
    # Range pin: any installed version inside >=1.5.0,<2.0.0 is correct.
    # Pinning the exact resolved version (was 1.5.9) fails every fresh
    # environment that resolves a newer 1.x, e.g. CI.
    _parts = tuple(int(p) for p in chroma["installed_version"].split(".")[:2])
    assert (1, 5) <= _parts < (2, 0), chroma["installed_version"]
    assert "Range-pinned" in chroma["note"]
    rendered = sbom.render_md(generated)
    assert "Pinned direct dependencies: 31" in rendered
    assert "range-pinned: chromadb, tokenizers" in rendered
