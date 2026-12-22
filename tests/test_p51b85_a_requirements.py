"""P51B85-A requirements extraction: prediction report (#34) defects
+ honest what-if injection, and the 122 given-projects audit pins."""
import re
from pathlib import Path

import pytest

from backend.prediction_report import PredictionError, build_prediction_report

ROOT = Path(__file__).resolve().parents[1]
BASE = [{"name": "Rain", "probability": 0.7},
        {"name": "Dry", "probability": 0.3}]


def test_bool_probability_is_not_one():
    with pytest.raises(PredictionError):
        build_prediction_report(
            "X", scenarios=[{"name": "A", "probability": True}])


def test_string_driver_is_one_driver_not_characters():
    report = build_prediction_report(
        "X", scenarios=[{"name": "A", "probability": 1,
                         "drivers": "fast growth"}])
    assert report["scenarios"][0]["drivers"] == ["fast growth"]


def test_duplicate_scenario_names_rejected_case_insensitively():
    with pytest.raises(PredictionError, match="twice"):
        build_prediction_report("X", scenarios=[
            {"name": "Rain", "probability": 0.5},
            {"name": "rain", "probability": 0.5}])


def test_non_dict_items_are_plain_errors_not_attribute_errors():
    with pytest.raises(PredictionError):
        build_prediction_report("X", scenarios=["Rain"])
    with pytest.raises(PredictionError):
        build_prediction_report("X", scenarios=BASE, evidence=["src"])


def test_eleventh_scenario_is_not_silently_dropped():
    with pytest.raises(PredictionError, match="At most 10"):
        build_prediction_report("X", scenarios=[
            {"name": str(i), "probability": 0.1} for i in range(11)])


def test_newlines_cannot_forge_markdown_headings():
    report = build_prediction_report("Rain\n# Forged", scenarios=BASE)
    assert report["topic"] == "Rain # Forged"
    assert "\n# Forged" not in report["markdown"]


def test_what_if_shows_movement_in_percentage_points():
    report = build_prediction_report(
        "Rain tomorrow", scenarios=BASE,
        what_if={"variable": "Monsoon arrives early",
                 "note": "Author judgement after the change.",
                 "revised": [{"name": "dry", "probability": 0.1},
                             {"name": "Rain", "probability": 0.9}]})
    wi = report["what_if"]
    assert wi["variable"] == "Monsoon arrives early"
    moves = {m["name"]: m for m in wi["moves"]}
    assert moves["Rain"]["delta_pp"] == 20.0
    assert moves["Dry"]["delta_pp"] == -20.0
    assert "70% → 90% (+20.0 pp)" in report["markdown"]
    assert "not a Sangam simulation" in report["markdown"]


def test_what_if_must_cover_same_scenarios_and_sum_to_one():
    with pytest.raises(PredictionError, match="exactly"):
        build_prediction_report("X", scenarios=BASE, what_if={
            "variable": "V",
            "revised": [{"name": "Rain", "probability": 1.0}]})
    with pytest.raises(PredictionError, match="sum to 0.50"):
        build_prediction_report("X", scenarios=BASE, what_if={
            "variable": "V",
            "revised": [{"name": "Rain", "probability": 0.3},
                        {"name": "Dry", "probability": 0.2}]})


def test_no_what_if_stays_none_and_report_unchanged_shape():
    report = build_prediction_report("Rain tomorrow", scenarios=BASE)
    assert report["what_if"] is None
    assert "70%" in report["markdown"]


def test_all_given_links_audit_counts():
    """The 122 record; B86 extracted the 18 UNVERIFIED rows, so the
    owed-extraction marker is gone and refreshed rows replaced it."""
    text = (ROOT / "docs/planning/ALL_GIVEN_LINKS.md").read_text(encoding="utf-8")
    rows = re.findall(r"^\| (\d+) \|", text, re.M)
    assert [int(n) for n in rows] == list(range(1, 123))
    assert "UNVERIFIED (upstream extraction still owed)" not in text
    assert text.count("REQ-A refreshed 2026-12-21") == 18
