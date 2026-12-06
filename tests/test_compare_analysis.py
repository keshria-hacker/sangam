"""Deterministic comparative analysis (SG-0230, D-VC-8).

Pins ``backend/compare_analysis.py``: per-reply stats, shared vs
unique claims, disagreements (numeric conflicts, opposite verdicts),
cited-source comparison, and the deterministic summary — all without
a model call. Every analysis gets a fixture pair where the expected
finding is pinned: an analysis that finds nothing, or that finds the
wrong thing, fails these tests. Also pins the ``/compare/analyze``
endpoint's registration.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.compare_analysis import analyze_comparison  # noqa: E402

PROMPT = "How long does it take to drive from Paris to Lyon, and is it worth taking the train instead?"

ALPHA = (
    "Yes, the train is worth taking. The drive takes about 5 hours, while the train takes 2 hours. "
    "The train is faster and more comfortable than driving. "
    "See https://example.test/tgv for timetables."
)
BETA = (
    "No, driving is better if you want flexibility. The drive takes about 6 hours, while the train takes 2 hours. "
    "The train is faster and more comfortable than driving. "
    "Driving lets you stop in Beaune on the way. "
    "See https://example.test/tgv for timetables and https://example.test/routes for road options."
)


def test_shared_and_unique_claims():
    analysis = analyze_comparison(PROMPT, [
        {"model": "local::alpha", "output": ALPHA},
        {"model": "cloud::beta", "output": BETA},
    ])
    shared = [c["text"] for c in analysis["shared_claims"]]
    assert any("train is faster and more comfortable" in s for s in shared)
    # The two drive-time sentences differ (5 vs 6 hours), so each is
    # unique to its model — the shared claim is the comfort sentence.
    assert any("5 hours" in t for t in analysis["unique_claims"]["local::alpha"])
    assert any("6 hours" in t for t in analysis["unique_claims"]["cloud::beta"])
    assert any("Beaune" in t for t in analysis["unique_claims"]["cloud::beta"])
    assert not analysis["unique_claims"]["local::alpha"] or all(
        "Beaune" not in t for t in analysis["unique_claims"]["local::alpha"]
    )


def test_numeric_conflict_and_verdict_conflict_are_found():
    analysis = analyze_comparison(PROMPT, [
        {"model": "local::alpha", "output": ALPHA},
        {"model": "cloud::beta", "output": BETA},
    ])
    numeric = [d for d in analysis["disagreements"] if d["kind"] == "numeric_conflict"]
    assert len(numeric) == 1
    assert numeric[0]["unit"] == "hours"
    # Both replies agree the train takes 2 hours; they disagree on the drive (5 vs 6).
    assert numeric[0]["values"]["local::alpha"] == ["2", "5"]
    assert numeric[0]["values"]["cloud::beta"] == ["2", "6"]
    verdicts = [d for d in analysis["disagreements"] if d["kind"] == "verdict_conflict"]
    assert len(verdicts) == 1
    assert verdicts[0]["values"] == {"local::alpha": "yes", "cloud::beta": "no"}


def test_agreeing_replies_have_no_disagreements():
    first = "The drive takes about 5 hours. The train takes 2 hours and is faster."
    second = "The drive takes about 5 hours. The train takes 2 hours and is faster. Pack snacks."
    analysis = analyze_comparison(PROMPT, [
        {"model": "local::alpha", "output": first},
        {"model": "cloud::beta", "output": second},
    ])
    assert analysis["disagreements"] == []
    assert len(analysis["shared_claims"]) == 2


def test_cited_sources_shared_vs_per_model():
    analysis = analyze_comparison(PROMPT, [
        {"model": "local::alpha", "output": ALPHA},
        {"model": "cloud::beta", "output": BETA},
    ])
    assert analysis["cited_sources"]["shared"] == ["https://example.test/tgv"]
    assert analysis["cited_sources"]["per_model"]["cloud::beta"] == [
        "https://example.test/routes", "https://example.test/tgv",
    ]


def test_stats_and_summary():
    long_reply = "# Heading\n\n" + "Word " * 100 + "\n\n```python\nprint(1)\n```\n\n- one\n- two\n"
    short_reply = "Short reply here."
    analysis = analyze_comparison(PROMPT, [
        {"model": "local::alpha", "output": long_reply},
        {"model": "cloud::beta", "output": short_reply},
    ])
    stats = analysis["per_model"]["local::alpha"]
    assert stats["words"] == 109  # "# Heading" (2) + 100 "Word" + 3 fence/code + 4 list words
    assert stats["code_blocks"] == 1
    assert stats["headings"] == 1
    assert stats["list_items"] == 2
    assert analysis["per_model"]["cloud::beta"]["words"] == 3
    assert "longer than" in analysis["summary"]
    assert "0 disagreement(s)" in analysis["summary"]


def test_compare_analyze_endpoint_registered():
    from fastapi.testclient import TestClient

    from backend.main import app

    paths = TestClient(app).get("/openapi.json").json()["paths"].keys()
    assert "/api/compare/analyze" in paths
    assert "/api/compare" in paths
    assert "/api/compare/synthesize" in paths
