"""Packet 0: 122 given-entries same-rubric recount stays honest.

The recount JSON is the record; scripts/count_given_recount.py is the
only source of totals quoted in the companion markdown.
"""
import importlib.util
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
RECOUNT_JSON = ROOT / "docs/planning/packet0/GIVEN_122_RECOUNT.json"
RECOUNT_MD = ROOT / "docs/planning/packet0/GIVEN_122_RECOUNT.md"


def _counter_module():
    spec = importlib.util.spec_from_file_location(
        "count_given_recount", ROOT / "scripts/count_given_recount.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _data():
    return json.loads(RECOUNT_JSON.read_text(encoding="utf-8"))


def test_recount_validates_against_tree():
    module = _counter_module()
    assert module.validate(_data(), ROOT) == []


def test_three_denominators_declared_separately():
    data = _data()
    denominators = data["meta"]["denominators"]
    assert denominators["entries"] == 122
    assert denominators["unique_projects"] == 117
    assert denominators["nested_97_skills"] == 30
    assert denominators["nested_98_repos"] == 10
    # Nested items are never merged into the 122.
    assert len(data["entries"]) == 122
    assert sum(e["counts_in_unique"] for e in data["entries"]) == 117


def test_collapse_list_is_published():
    data = _data()
    collapsed = {tuple(c["entries"]) for c in data["meta"]["collapse_list"]}
    assert collapsed == {(52, 59), (6, 101), (108, 109), (115, 116), (100,)}


def test_have_rows_carry_code_and_named_test():
    for entry in _data()["entries"]:
        if entry["status"] == "have":
            assert entry["code_paths"], entry["entry"]
            assert entry["test_paths"], entry["entry"]
            for pointer in entry["code_paths"] + entry["test_paths"]:
                assert (ROOT / pointer).is_file(), pointer


def test_unverified_is_exactly_name_only_rows():
    data = _data()
    unverified = [e for e in data["entries"] if e["status"] == "unverified"]
    assert [e["entry"] for e in unverified] == [117, 118, 119, 120, 121, 122]
    assert all(e["name_only"] and e["url"] is None for e in unverified)


def test_markdown_totals_match_script_output():
    module = _counter_module()
    rendered = module.render(module.counts(_data()))
    md = RECOUNT_MD.read_text(encoding="utf-8")
    assert rendered in md
    assert _data()["meta"]["head"] in md
