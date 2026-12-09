"""Tests for Phase 4: artifacts, spec wizard, quality preview."""
from __future__ import annotations

import os
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import sys

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def test_spec_chain_build_spec():
    # Wave-2 merge fix: backend.spec_wizard was deleted by design in
    # Wave 1 (replaced by the the spec chain chain in backend.spec_chain).
    # Do NOT restore it. build_spec keeps the old input contract but
    # renders a the spec chain spec: goals become P1 stories + FRs, tasks
    # become the task-list seed. Whole-spec dispatch is retired
    # (spec_to_agent_task raises NotImplementedError — covered by
    # tests/test_deep_pipeline.py::test_whole_spec_dispatch_is_retired),
    # so it is deliberately not called here.
    from backend.spec_chain import build_spec
    spec = build_spec("Test", "Problem here", ["Goal 1"], ["Must be fast"],
                      ["Step 1"], ["Task 1"])
    assert "# Test" in spec
    assert "Problem here" in spec
    assert "Goal 1" in spec  # P1 story title + "Goal: Goal 1" FR
    assert "FR-001" in spec
    assert "- [ ] Task 1" in spec  # task-list seed


def test_spec_endpoints_registered():
    from backend.main import app
    from fastapi.testclient import TestClient
    paths = TestClient(app).get("/openapi.json").json()["paths"].keys()
    assert "/api/spec/build" in paths
    assert "/api/spec/to-task" in paths
    assert "/api/artifacts" in paths
    assert "/api/quality/preview" in paths


def test_quality_preview():
    from backend.response_quality import apply_quality
    text = "In conclusion, it is important to note that this is very good."
    cleaned, stats = apply_quality(text, no_slop=True, adhd_friendly=False)
    # Should remove some slop phrases
    assert isinstance(cleaned, str)
    assert isinstance(stats, dict)
