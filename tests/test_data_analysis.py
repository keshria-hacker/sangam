"""Data-analysis workspace tests (SG-0701–SG-0710, ninth 298-partials batch).

Engine tests run the pure module directly; API tests use the sync
TestClient pattern from test_phase4_media_jobs.py (file-backed sqlite
per test, background tasks polled to a terminal state). Fixture data
only — no live providers, no real user files.
"""
from __future__ import annotations

import asyncio
import os
import statistics
import time
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import sys

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.data_analysis import (  # noqa: E402
    DataAnalysisError,
    compute_stats,
    evaluate_expression,
    execute,
    needs_confirmation,
    parse_csv,
    preview,
    recommend_chart,
    run_steps,
    validate_spec,
    verify_claim,
)

SALES_CSV = """city,population,area
Springfield,30750,12.5
Shelbyville,21400,9.0
Ogdenville,15800,7.25
North Haverbrook,9800,5.5
"""

TIME_CSV = """date,sales
2026-01-01,100
2026-01-02,150
2026-01-03,130
"""

DIRTY_CSV = """name,score
 Alice ,90
Bob,85
Alice,90
Carol,"$1,000"
Dave,12%
"""

GAPPY_CSV = """item,price
apple,1.5
banana,
cherry,2.5
date,
"""


# ---------------------------------------------------------------------------
# Engine: parsing + preview (SG-0706)
# ---------------------------------------------------------------------------

def test_parse_csv_types_columns_and_preview():
    dataset = parse_csv(SALES_CSV)
    assert dataset.column_names == ["city", "population", "area"]
    assert dataset.column_kind("city") == "text"
    assert dataset.column_kind("population") == "numeric"
    assert dataset.rows[0] == {"city": "Springfield", "population": 30750.0, "area": 12.5}
    assert dataset.row_count == 4
    assert "First row treated as the header." in dataset.assumptions
    shown = preview(dataset)
    assert shown["row_count"] == 4
    assert shown["estimated_cells"] == 12
    assert shown["confirm_required"] is False
    assert len(shown["sample_rows"]) == 4
    assert shown["columns"][1] == {"name": "population", "kind": "numeric"}


def test_parse_csv_rejects_empty_ragged_duplicate_header_and_oversize():
    for bad in ["", "   \n", "a,a\n1,2\n", "a,b\n1\n"]:
        with pytest.raises(DataAnalysisError):
            parse_csv(bad)
    with pytest.raises(DataAnalysisError):
        parse_csv("a,b\n" + "1,2\n" * 10_001)
    big = "a\n" + "x" * 1_000_001
    with pytest.raises(DataAnalysisError):
        parse_csv(big)


def test_preview_flags_large_datasets_for_confirmation():
    rows = "a,b\n" + "".join(f"{i},{i * 2}\n" for i in range(6000))
    dataset = parse_csv(rows)
    shown = preview(dataset)
    assert shown["row_count"] == 6000
    assert shown["estimated_cells"] == 12000
    assert shown["confirm_required"] is True
    assert needs_confirmation(dataset) is True
    assert needs_confirmation(parse_csv(SALES_CSV)) is False


# ---------------------------------------------------------------------------
# Engine: sandboxed expressions (SG-0701)
# ---------------------------------------------------------------------------

def test_expression_evaluator_accepts_whitelisted_subset():
    row = {"a": 10.0, "b": 4.0}
    columns = {"a", "b"}
    assert evaluate_expression("a + b * 2", row, columns) == 18.0
    assert evaluate_expression("a / b", row, columns) == 2.5
    assert evaluate_expression("round(a / b)", row, columns) == 2.0
    assert evaluate_expression("max(a, b)", row, columns) == 10.0
    assert evaluate_expression("abs(a - b - 20)", row, columns) == 14.0
    assert evaluate_expression("a if a > b else b", row, columns) == 10.0
    assert evaluate_expression("a % 3", row, columns) == 1.0


def test_expression_evaluator_rejects_everything_outside_the_subset():
    row = {"a": 10.0, "b": 4.0}
    columns = {"a", "b"}
    denied = [
        "__import__('os')",  # import via dunder
        "a.__class__",  # attribute access
        "a[0]",  # subscripting
        "[x for x in y]",  # comprehension (+ unknown name)
        "(lambda x: x)(a)",  # lambda
        "a = 1",  # assignment is not an expression
        "open('/etc/passwd')",  # file access: call outside the whitelist
        "a.b",  # attribute access
        "{'x': 1}",  # dict literal
        "round(a, 2)",  # round takes one argument here
        "min()",  # no arguments
        "zzz + 1",  # unknown column
        "a / 0",  # division by zero
        "a ** 11",  # exponent magnitude above 10
        "a + 'text'",  # non-numeric literal
    ]
    for expr in denied:
        with pytest.raises(DataAnalysisError):
            evaluate_expression(expr, row, columns)
    # A 201-node expression exceeds the cap.
    long_expr = " + ".join(["a"] * 201)
    with pytest.raises(DataAnalysisError):
        evaluate_expression(long_expr, row, columns)
    # Missing values and text values are errors, never silent.
    with pytest.raises(DataAnalysisError):
        evaluate_expression("a + b", {"a": None, "b": 4.0}, columns)
    with pytest.raises(DataAnalysisError):
        evaluate_expression("a + b", {"a": "ten", "b": 4.0}, columns)


# ---------------------------------------------------------------------------
# Engine: cleaning (SG-0702), statistics (SG-0703), charts (SG-0704)
# ---------------------------------------------------------------------------

def test_cleaning_ops_produce_exact_fixture_result():
    dataset = parse_csv(DIRTY_CSV)
    _, result = execute(dataset, {"ops": [
        {"op": "trim"}, {"op": "dedup"}, {"op": "drop_empty"},
        {"op": "normalize_numbers"}]})
    assert result["before_rows"] == 5
    assert result["after_rows"] == 4
    assert result["transformed_rows"] == [
        {"name": "Alice", "score": 90.0},
        {"name": "Bob", "score": 85.0},
        {"name": "Carol", "score": 1000.0},
        {"name": "Dave", "score": 0.12},
    ]
    reports = {r["op"]: r for r in result["op_reports"]}
    assert reports["trim"]["cells_changed"] == 1
    assert reports["dedup"]["rows_removed"] == 1
    # No all-empty row survives CSV parsing (a blank line is skipped),
    # so drop_empty removes nothing here; it is proven directly below.
    assert reports["drop_empty"]["rows_removed"] == 0
    assert reports["normalize_numbers"]["cells_changed"] == 4


def test_drop_empty_removes_all_empty_rows():
    from backend.data_analysis import ColumnInfo, Dataset, apply_ops
    dataset = Dataset(
        columns=[ColumnInfo(name="a", kind="text"), ColumnInfo(name="b", kind="text")],
        rows=[{"a": "x", "b": None}, {"a": None, "b": None}, {"a": "y", "b": "z"}])
    cleaned, reports = apply_ops(dataset, [{"op": "drop_empty"}])
    assert cleaned.row_count == 2
    assert reports[0]["rows_removed"] == 1


def test_fill_missing_mean_median_mode_constant():
    dataset = parse_csv(GAPPY_CSV)
    _, result = execute(dataset, {"ops": [
        {"op": "fill_missing", "column": "price", "method": "mean"}]})
    assert [row["price"] for row in result["transformed_rows"]] == [1.5, 2.0, 2.5, 2.0]
    assert "filled with mean (2.0)" in result["assumptions"][-1]
    _, constant = execute(parse_csv(GAPPY_CSV), {"ops": [
        {"op": "fill_missing", "column": "price", "method": "constant", "value": 9.5}]})
    assert [row["price"] for row in constant["transformed_rows"]] == [1.5, 9.5, 2.5, 9.5]
    with pytest.raises(DataAnalysisError):
        execute(parse_csv("x,y\n1,\n2,\n"), {"ops": [
            {"op": "fill_missing", "column": "y", "method": "mean"}]})
    with pytest.raises(DataAnalysisError):
        execute(parse_csv(SALES_CSV), {"ops": [{"op": "nope"}]})
    with pytest.raises(DataAnalysisError):
        execute(parse_csv(SALES_CSV), {"ops": [{"op": "fill_missing", "column": "nope",
                                                 "method": "mean"}]})


def test_derive_column_uses_sandboxed_expression():
    _, result = execute(parse_csv(SALES_CSV), {"ops": [
        {"op": "derive", "column": "density", "expression": "population / area"}]})
    densities = [row["density"] for row in result["transformed_rows"]]
    assert densities == [2460.0, 2377.7777777777778, 2179.310344827586, 1781.8181818181818]
    assert "Derived column 'density'" in result["assumptions"][-1]
    with pytest.raises(DataAnalysisError):
        execute(parse_csv(SALES_CSV), {"ops": [
            {"op": "derive", "column": "density", "expression": "__import__('os')"}]})
    with pytest.raises(DataAnalysisError):
        execute(parse_csv(SALES_CSV), {"ops": [
            {"op": "derive", "column": "population", "expression": "area + 1"}]})


def test_statistics_match_independent_values_and_correlation():
    stats = compute_stats(parse_csv(SALES_CSV))
    pop = stats["columns"]["population"]
    assert pop["count"] == 4
    assert pop["mean"] == 19437.5
    assert pop["median"] == 18600.0
    assert pop["min"] == 9800.0
    assert pop["max"] == 30750.0
    assert pop["sum"] == 77750.0
    assert pop["stdev"] == pytest.approx(statistics.stdev([30750, 21400, 15800, 9800]))
    corr = stats["correlations"][0]
    assert corr["x"] == "population" and corr["y"] == "area"
    assert corr["value"] == pytest.approx(
        statistics.correlation([30750, 21400, 15800, 9800], [12.5, 9.0, 7.25, 5.5]))


def test_verify_claim_match_and_mismatch():
    dataset = parse_csv(SALES_CSV)
    assert verify_claim(dataset, {"column": "population", "operation": "mean",
                                  "value": 19437.5})["match"] is True
    mismatch = verify_claim(dataset, {"column": "population", "operation": "mean",
                                      "value": 20000})
    assert mismatch["match"] is False
    assert mismatch["recomputed"] == 19437.5
    assert verify_claim(dataset, {"column": "city", "operation": "count",
                                  "value": 4})["match"] is True
    with pytest.raises(DataAnalysisError):
        verify_claim(dataset, {"column": "nope", "operation": "mean", "value": 1})
    with pytest.raises(DataAnalysisError):
        verify_claim(dataset, {"column": "population", "operation": "mode", "value": 1})


def test_chart_recommendation_by_data_shape():
    assert recommend_chart(parse_csv(TIME_CSV))["kind"] == "line"
    assert recommend_chart(parse_csv(SALES_CSV))["kind"] == "bar"
    mono = parse_csv("x,y\n1,10\n2,20\n3,30\n")
    assert recommend_chart(mono)["kind"] == "line"
    assert recommend_chart(mono)["chart"]["rows"][0] == {"label": "1.0", "value": 10.0}
    assert recommend_chart(parse_csv("a,b\nx,y\np,q\n"))["kind"] is None
    bar = recommend_chart(parse_csv(SALES_CSV))
    assert bar["chart"]["title"] == "population by city"
    assert bar["chart"]["rows"][0] == {"label": "Springfield", "value": 30750.0}
    assert "bar chart" in bar["reason"]


def test_run_steps_yield_ordered_partial_results_and_deterministic_hash():
    dataset = parse_csv(SALES_CSV)
    spec = {"ops": [{"op": "derive", "column": "density", "expression": "population / area"}],
            "claim": {"column": "population", "operation": "sum", "value": 77750}}
    events = list(run_steps(dataset, spec, "sales", "sha"))
    done = [event for event in events if event["status"] == "done"]
    assert [event["step"] for event in done] == [
        "preview", "cleaning", "statistics", "chart", "report"]
    # Every step opens as "running" immediately before its "done".
    assert [(event["step"], event["status"]) for event in events] == [
        (name, status) for name in
        ("preview", "cleaning", "statistics", "chart", "report")
        for status in ("running", "done")]
    assert all(event["status"] == "done" for event in done)
    assert done[1]["result"]["after_rows"] == 4
    assert done[2]["result"]["claim"]["match"] is True
    assert done[3]["result"]["chart"]["kind"] == "bar"
    _, first = execute(dataset, spec, "sales", "sha")
    _, second = execute(dataset, spec, "sales", "sha")
    assert first["result_sha256"] == second["result_sha256"]
    assert "## Statistics" in first["report"]
    assert "## Method" in first["report"]
    assert "derive column=density" in first["report"]
    validate_spec({"ops": [{"op": "trim"}]})
    with pytest.raises(DataAnalysisError):
        validate_spec({"ops": [{"op": "explode"}]})


# ---------------------------------------------------------------------------
# API: datasets, runs, downloads, rerun, ownership
# ---------------------------------------------------------------------------

def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/test.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


def _second_auth(client, username):
    """Auth headers for a second account.

    Single-user design: a second register 403s, so the account is
    seeded directly in the database (the test_phase4_media_jobs.py
    pattern) and then logged in through the API.
    """
    import secrets

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from fastapi.testclient import TestClient

    creds = {"username": username, "password": "StrongPass123!"}

    async def seed():
        salt = secrets.token_hex(16)
        async with AsyncSessionLocal() as db:
            db.add(User(username=creds["username"], password_salt=salt,
                        password_hash=_hash_password(creds["password"], salt)))
            await db.commit()

    asyncio.run(seed())
    reader = TestClient(client.app)
    login = reader.post("/api/auth/login", json=creds)
    assert login.status_code == 200, login.text
    data = login.json()
    # Return the reader client too: it carries its own cookie jar, so
    # requests made with it are authenticated as the second account
    # (get_current_user prefers the auth cookie over the header).
    return reader, {"Authorization": f"Bearer {data['access_token']}",
                    "X-CSRF-Token": data["csrf_token"]}


def _poll_run(client, run_id, headers, timeout=15.0):
    deadline = time.time() + timeout
    snapshots = []
    while time.time() < deadline:
        r = client.get(f"/api/data-analysis/runs/{run_id}", headers=headers)
        assert r.status_code == 200, r.text
        body = r.json()
        snapshots.append(body)
        if body["status"] in ("done", "failed"):
            return body, snapshots
        time.sleep(0.02)
    raise AssertionError(f"run {run_id} did not finish in {timeout}s")


def _make_dataset(client, headers, csv_text=SALES_CSV, name="sales"):
    r = client.post("/api/data-analysis/datasets",
                    json={"name": name, "csv_text": csv_text}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def test_api_dataset_create_get_list_and_ownership(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    owner = _auth(client, "da_owner")
    other_client, other = _second_auth(client, "da_other")
    created = _make_dataset(client, owner)
    assert created["preview"]["row_count"] == 4
    assert created["source_sha256"]
    got = client.get(f"/api/data-analysis/datasets/{created['id']}", headers=owner)
    assert got.status_code == 200
    assert got.json()["name"] == "sales"
    assert other_client.get(f"/api/data-analysis/datasets/{created['id']}", headers=other).status_code == 404
    listed = client.get("/api/data-analysis/datasets", headers=owner).json()["datasets"]
    assert [d["id"] for d in listed] == [created["id"]]
    assert other_client.get("/api/data-analysis/datasets", headers=other).json()["datasets"] == []
    bad = client.post("/api/data-analysis/datasets",
                      json={"name": "x", "csv_text": "a,b\n1\n"}, headers=owner)
    assert bad.status_code == 422
    too_big = client.post("/api/data-analysis/datasets",
                          json={"name": "x", "csv_text": "a\n" + "y" * 1_000_001},
                          headers=owner)
    assert too_big.status_code == 422


def test_api_run_full_lifecycle_downloads_and_rerun(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "da_runner")
    dataset = _make_dataset(client, headers, DIRTY_CSV, "dirty")
    r = client.post("/api/data-analysis/runs", json={
        "dataset_id": dataset["id"],
        "ops": [{"op": "trim"}, {"op": "dedup"}, {"op": "drop_empty"},
                {"op": "normalize_numbers"},
                {"op": "derive", "column": "score_x2", "expression": "score * 2"}],
        "claim": {"column": "score", "operation": "sum", "value": 1175.12},
    }, headers=headers)
    assert r.status_code == 202, r.text
    assert r.json()["status"] == "running"
    assert all(s["status"] == "pending" for s in r.json()["steps"].values())
    run_id = r.json()["id"]
    run, snapshots = _poll_run(client, run_id, headers)
    assert run["status"] == "done", run
    assert [run["steps"][name]["status"] for name in
            ("preview", "cleaning", "statistics", "chart", "report")] == ["done"] * 5
    result = run["result"]
    assert result["after_rows"] == 4
    assert result["stats"]["columns"]["score"]["mean"] == pytest.approx(293.78)
    assert result["claim"]["match"] is True
    assert result["chart"]["kind"] == "bar"
    assert result["method"][0] == "trim"
    assert result["dataset_sha256"] == dataset["source_sha256"]
    assert result["result_sha256"]
    report = client.get(f"/api/data-analysis/runs/{run_id}/report", headers=headers)
    assert report.status_code == 200
    assert report.text == result["report"]
    assert "## Statistics" in report.text and "MATCH" in report.text
    csv_out = client.get(f"/api/data-analysis/runs/{run_id}/dataset.csv", headers=headers)
    assert csv_out.status_code == 200
    assert csv_out.text == result["transformed_csv"]
    assert "score_x2" in csv_out.text
    # Rerun reproduces the identical result hash (SG-0707).
    rerun = client.post(f"/api/data-analysis/runs/{run_id}/rerun", headers=headers)
    assert rerun.status_code == 202, rerun.text
    rerun_body, _ = _poll_run(client, rerun.json()["id"], headers)
    assert rerun_body["status"] == "done"
    assert rerun_body["result_sha256"] == run["result_sha256"]
    # Another account cannot read the run or its downloads.
    other_client, other = _second_auth(client, "da_snoop")
    assert other_client.get(f"/api/data-analysis/runs/{run_id}", headers=other).status_code == 404
    assert other_client.get(f"/api/data-analysis/runs/{run_id}/report", headers=other).status_code == 404


def test_api_confirm_gate_for_large_datasets(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "da_big")
    rows = "a,b\n" + "".join(f"{i},{i * 2}\n" for i in range(6000))
    dataset = _make_dataset(client, headers, rows, "big")
    refused = client.post("/api/data-analysis/runs",
                          json={"dataset_id": dataset["id"], "ops": []}, headers=headers)
    assert refused.status_code == 409, refused.text
    assert refused.json()["detail"]["confirm_required"] is True
    assert refused.json()["detail"]["preview"]["row_count"] == 6000
    allowed = client.post("/api/data-analysis/runs",
                          json={"dataset_id": dataset["id"], "ops": [], "confirmed": True},
                          headers=headers)
    assert allowed.status_code == 202, allowed.text
    run, _ = _poll_run(client, allowed.json()["id"], headers)
    assert run["status"] == "done"


def test_api_bad_spec_is_422_and_bad_run_fails(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "da_bad")
    dataset = _make_dataset(client, headers)
    bad_expr = client.post("/api/data-analysis/runs", json={
        "dataset_id": dataset["id"],
        "ops": [{"op": "derive", "column": "x", "expression": "__import__('os')"}],
    }, headers=headers)
    assert bad_expr.status_code == 422
    bad_op = client.post("/api/data-analysis/runs", json={
        "dataset_id": dataset["id"], "ops": [{"op": "explode"}]}, headers=headers)
    assert bad_op.status_code == 422
    bad_claim = client.post("/api/data-analysis/runs", json={
        "dataset_id": dataset["id"],
        "claim": {"column": "nope", "operation": "mean", "value": 1},
    }, headers=headers)
    assert bad_claim.status_code == 422
    # A fill that cannot be computed fails the run (not the request).
    gappy = _make_dataset(client, headers, "x,y\n1,\n2,\n", "gappy")
    r = client.post("/api/data-analysis/runs", json={
        "dataset_id": gappy["id"],
        "ops": [{"op": "fill_missing", "column": "y", "method": "mean"}],
    }, headers=headers)
    assert r.status_code == 202, r.text
    run, _ = _poll_run(client, r.json()["id"], headers)
    assert run["status"] == "failed"
    assert "mean" in run["error"]
    assert client.get(f"/api/data-analysis/runs/{r.json()['id']}/report",
                      headers=headers).status_code == 409
