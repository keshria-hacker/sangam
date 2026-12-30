"""Phase 20 P20-PERF-STRESS: spreadsheet range-aggregate quadratic,
dependant-analysis cold-start cache, remaining atomic overwrites,
corrupt-shape instincts store.

Profiled first (base 2acee703, shared machine, CPU time):
- 1,000 cells each ``=SUM(A1:A5000)`` took 15.2 s CPU: every range
  aggregate re-walked every cell in the range, so total work is
  formula-cells x range-size with no bound inside the sheet caps
  (20k cells/sheet). A running-total column ``=SUM(A1:A{r})`` is the
  same quadratic in realistic dress.
- ``import backend.main`` ~4.3 s CPU median; FastAPI re-analysed the
  shared auth dependency (and every other shared dependency) once
  per route: 1,998 repeat ``get_dependant`` calls for 269 distinct
  dependency definitions.
- P19 leftovers: instincts, image overlays, browser replay, skill
  audit/versioning/verify/package lock files still overwrote in
  place (truncate-then-write), and a wrong-shape instincts.json
  (list of non-dicts, deep nesting) crashed the code-agent prompt
  path instead of degrading like a corrupt file.
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

os.environ.setdefault("TEST_MODE", "1")

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _wb(cells, name="S"):
    return {"sangam_sheet": 1, "sheets": [{"name": name, "cells": cells}]}


# ---------------------------------------------------------- spreadsheet

def test_repeated_range_aggregate_is_not_quadratic():
    from backend.spreadsheet import evaluate_workbook

    cells = {f"A{r}": "1" for r in range(1, 5001)}
    for r in range(1, 401):
        cells[f"B{r}"] = "=SUM(A1:A5000)"
    start = time.process_time()
    values = evaluate_workbook(_wb(cells))[0]
    elapsed = time.process_time() - start
    assert values["B1"] == 5000
    assert values["B400"] == 5000
    # Pre-fix this shape cost ~6 s CPU (400 x 5,000 cell visits);
    # the bound is generous for a shared machine but far below that.
    assert elapsed < 2.5, f"range aggregate took {elapsed:.2f}s CPU"


def test_running_total_column_is_not_quadratic():
    from backend.spreadsheet import evaluate_workbook

    cells = {f"A{r}": "1" for r in range(1, 3001)}
    for r in range(1, 3001):
        cells[f"B{r}"] = f"=SUM(A1:A{r})"
    start = time.process_time()
    values = evaluate_workbook(_wb(cells))[0]
    elapsed = time.process_time() - start
    assert values["B1"] == 1
    assert values["B3000"] == 3000
    assert elapsed < 2.5, f"running total took {elapsed:.2f}s CPU"


def test_range_aggregates_exact_semantics():
    from backend.spreadsheet import evaluate_workbook

    cells = {
        "A1": "1.5", "A2": "text", "A3": "2.5", "A4": "", "A5": "TRUE",
        "B1": "=SUM(A1:A5)", "B2": "=AVERAGE(A1:A5)", "B3": "=MIN(A1:A5)",
        "B4": "=MAX(A1:A5)", "B5": "=COUNT(A1:A5)", "B6": "=COUNTA(A1:A5)",
        "B7": "=SUM(A3:A5)", "B8": "=SUM(A5:A3)",  # reversed range
        "C1": "=SUM(A1:A3,A5)", "C2": "=CONCAT(A1:A3)",
        "D1": "10", "D2": "20", "D3": "=SUM(D1:D2)",
    }
    values = evaluate_workbook(_wb(cells))[0]
    assert values["B1"] == 4.0
    assert values["B2"] == 2.0
    assert values["B3"] == 1.5
    assert values["B4"] == 2.5
    assert values["B5"] == 2
    assert values["B6"] == 4  # 1.5, text, 2.5, TRUE (blank excluded)
    assert values["B7"] == 2.5
    assert values["B8"] == 2.5
    assert values["C1"] == 4.0
    assert values["C2"] == "1.5text2.5"
    assert values["D3"] == 30


def test_range_aggregate_float_order_preserved():
    from backend.spreadsheet import evaluate_workbook

    # Left-to-right summation order is observable with floats; a
    # prefix built in the same order must reproduce it exactly.
    cells = {"A1": "1e16", "A2": "1", "A3": "-1e16", "A4": "1",
             "B1": "=SUM(A1:A4)", "B2": "=SUM(A1:A2)", "B3": "=SUM(A2:A4)"}
    values = evaluate_workbook(_wb(cells))[0]
    assert values["B1"] == ((1e16 + 1) + -1e16) + 1
    assert values["B2"] == 1e16 + 1
    assert values["B3"] == (1 + -1e16) + 1


def test_range_aggregate_error_and_cycle_semantics():
    from backend.spreadsheet import evaluate_workbook

    cells = {
        "A1": "1", "A2": "=1/0", "A3": "3",
        "B1": "=SUM(A1:A3)",   # error inside range propagates
        "B2": "=SUM(A3:A3)",   # range after the error is fine
        "B3": "=SUM(A1:A1)",   # range before the error is fine
        "C1": "=SUM(C1:C3)",   # self-including range is circular
        "C2": "5",
        "D1": "=IFERROR(SUM(A1:A3), 99)",
    }
    values = evaluate_workbook(_wb(cells))[0]
    assert values["B1"] == "#DIV/0!"
    assert values["B2"] == 3
    assert values["B3"] == 1
    assert values["C1"] == "#CIRC!"
    assert values["D1"] == 99


def test_row_range_aggregates():
    from backend.spreadsheet import evaluate_workbook

    cells = {f"{chr(64 + c)}1": str(c) for c in range(1, 27)}
    cells["A2"] = "=SUM(A1:Z1)"
    cells["A3"] = "=SUM(A1:M1)"
    cells["A4"] = "=AVERAGE(A1:Z1)"
    values = evaluate_workbook(_wb(cells))[0]
    assert values["A2"] == sum(range(1, 27))
    assert values["A3"] == sum(range(1, 14))
    assert values["A4"] == sum(range(1, 27)) / 26


def test_cross_sheet_range_aggregate():
    from backend.spreadsheet import evaluate_workbook

    wb = {"sangam_sheet": 1, "sheets": [
        {"name": "Data", "cells": {"A1": "2", "A2": "3", "A3": "4"}},
        {"name": "Calc", "cells": {"A1": "=SUM(Data!A1:A3)",
                                   "A2": "=SUM(Data!A1:A2)"}},
    ]}
    values = evaluate_workbook(wb)
    assert values[1]["A1"] == 9
    assert values[1]["A2"] == 5


def test_js_core_range_aggregate_not_quadratic():
    """The browser mirror had the same quadratic; the grid
    re-evaluates on edit, so this was a freeze, not just export lag."""
    script = """
import { evaluateWorkbook, parseWorkbook } from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const cells = {};
for (let r = 1; r <= 3000; r += 1) cells[`A${r}`] = { v: '1' };
for (let r = 1; r <= 3000; r += 1) cells[`B${r}`] = { v: `=SUM(A1:A${r})` };
cells.C1 = { v: '=SUM(A1:A3000)' };
cells.C2 = { v: '=AVERAGE(A1:A3000)' };
const wb = parseWorkbook(JSON.stringify(
  { sangam_sheet: 1, sheets: [{ name: 'S', cells }] }));
const t0 = Date.now();
const values = evaluateWorkbook(wb)[0];
console.log(JSON.stringify(
  { b3000: values.B3000, c1: values.C1, c2: values.C2, ms: Date.now() - t0 }));
"""
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script], check=False,
        cwd=_ROOT, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    result = json.loads(out.stdout.strip().splitlines()[-1])
    assert result["b3000"] == 3000
    assert result["c1"] == 3000
    assert result["c2"] == 1
    assert result["ms"] < 2500, result


# ------------------------------------------------- dependant cold start

def test_shared_dependency_analysis_cached_but_exact():
    from backend.field_adapter_cache import cache_stats, install_field_caches
    from fastapi import Depends, FastAPI, Header
    from fastapi.testclient import TestClient

    assert install_field_caches() is True
    calls = {"dep": 0, "nested": 0}

    def nested(item_id: str | None = None):
        # ``item_id`` is a path param on one route, a query param on
        # the other: the cached analysis must not leak across.
        calls["nested"] += 1
        return item_id

    def dep(authorization: str | None = Header(default=None),
            item_id=Depends(nested)):
        calls["dep"] += 1
        return {"auth": authorization, "item": item_id}

    app = FastAPI()

    @app.get("/with/{item_id}")
    def with_path(user=Depends(dep)):
        return user

    @app.get("/without")
    def without_path(user=Depends(dep)):
        return user

    @app.get("/again/{item_id}")
    def again(user=Depends(dep)):
        return user

    with TestClient(app) as client:
        assert client.get("/with/abc").json() == {"auth": None, "item": "abc"}
        assert client.get("/without").json() == {"auth": None, "item": None}
        assert client.get(
            "/without", params={"item_id": "q"}).json()["item"] == "q"
        assert client.get(
            "/again/xyz", headers={"authorization": "Bearer t"}
        ).json() == {"auth": "Bearer t", "item": "xyz"}
        # Dependency still runs per request; only analysis is cached.
        assert calls["dep"] == 4
        schema = client.get("/openapi.json").json()
        with_params = {p["name"]: p["in"] for p in
                       schema["paths"]["/with/{item_id}"]["get"]["parameters"]}
        without_params = {p["name"]: p["in"] for p in
                          schema["paths"]["/without"]["get"]["parameters"]}
        assert with_params["item_id"] == "path"
        assert without_params["item_id"] == "query"
    assert cache_stats().get("dependants", 0) > 0


def test_dependency_override_sees_route_path():
    from backend.field_adapter_cache import install_field_caches
    from fastapi import Depends, FastAPI
    from fastapi.testclient import TestClient

    assert install_field_caches() is True

    def dep():
        return "real"

    app = FastAPI()

    @app.get("/one/{item_id}")
    def one(item_id: str, user=Depends(dep)):
        return {"user": user, "item": item_id}

    @app.get("/two/{other_id}")
    def two(other_id: str, user=Depends(dep)):
        return {"user": user, "item": other_id}

    # The override takes the route's path param by name; a cached
    # sub-dependant carrying the first route's path would classify
    # ``other_id`` as a query param on /two and 422 / misbind.
    app.dependency_overrides[dep] = lambda other_id: f"override-{other_id}"
    with TestClient(app) as client:
        assert client.get("/two/xyz").json() == {
            "user": "override-xyz", "item": "xyz"}


# ------------------------------------------- atomic overwrites / shape

def _crash_mid_write(monkeypatch):
    """Simulate disk-full during the write: fsync fails.

    An atomic write (tmp + fsync + replace) raises and leaves the
    original untouched; a plain in-place write_text never fsyncs,
    so pre-fix it silently overwrites the original and raises
    nothing — both assertions below fail on the old code.
    """
    def boom(fd):
        raise OSError("disk full (simulated)")

    monkeypatch.setattr(os, "fsync", boom)


def test_overlay_save_survives_crash_mid_write(tmp_path, monkeypatch):
    from backend import image_overlays

    doc = {"media_id": "m1", "shapes": [{"id": 1}]}
    image_overlays.save_overlay_doc(tmp_path, doc)
    before = (tmp_path / "m1.overlay.json").read_text(encoding="utf-8") \
        if (tmp_path / "m1.overlay.json").exists() else None
    path = image_overlays.overlay_path(tmp_path, "m1")
    before = path.read_text(encoding="utf-8")
    _crash_mid_write(monkeypatch)
    with pytest.raises(OSError):
        image_overlays.save_overlay_doc(
            tmp_path, {"media_id": "m1", "shapes": [{"id": 2}]})
    monkeypatch.undo()
    assert path.read_text(encoding="utf-8") == before
    assert image_overlays.load_overlay_doc(tmp_path, "m1") == doc


def test_instincts_write_survives_crash_and_bad_shape(tmp_path, monkeypatch):
    from backend import instincts

    store = tmp_path / "instincts.json"
    monkeypatch.setattr(instincts, "_PATH", store)
    store.write_text(json.dumps([
        {"pattern": "keep me", "tags": ["python"], "confidence": 0.7},
        "not-a-dict",
        {"no_pattern": True},
        {"pattern": 42, "tags": "python", "confidence": "high"},
        {"pattern": "also keep", "tags": ["python", 7], "confidence": None},
    ]), encoding="utf-8")
    relevant = instincts.get_relevant_instincts("python work")
    assert "keep me" in relevant
    assert "also keep" in relevant
    instincts.record_instinct("new lesson", ["python"])
    instincts.reinforce_instinct("keep me", True)
    data = json.loads(store.read_text(encoding="utf-8"))
    patterns = [d["pattern"] for d in data]
    assert "new lesson" in patterns and "keep me" in patterns

    before = store.read_text(encoding="utf-8")
    _crash_mid_write(monkeypatch)
    with pytest.raises(OSError):
        instincts.record_instinct("another", ["python"])
    monkeypatch.undo()
    assert store.read_text(encoding="utf-8") == before

    # Deeply nested JSON degrades to seeds, never a RecursionError.
    store.write_text("[" * 5000 + "]" * 5000, encoding="utf-8")
    assert instincts.get_relevant_instincts("python")


def test_skill_state_writes_are_atomic(tmp_path, monkeypatch):
    from backend.skills import audit, package, verify, versioning

    # versioning: SKILL.md overwrite
    skill_dir = tmp_path / "skill"
    versioning.save_skill_md(skill_dir, "version one\n")
    _crash_mid_write(monkeypatch)
    with pytest.raises(OSError):
        versioning.save_skill_md(skill_dir, "version two, longer\n")
    monkeypatch.undo()
    assert (skill_dir / "SKILL.md").read_text(encoding="utf-8") == "version one\n"

    # audit + manifest + lock files: original survives a torn write
    for module, attr, writer in [
        (audit, "_audit_file", lambda: audit._write_audits({"a": 1})),
        (audit, "_manifest_file", lambda: audit._write_manifest({"m": 1})),
    ]:
        target = tmp_path / f"{attr}.json"
        target.write_text('{"old": true}', encoding="utf-8")
        monkeypatch.setattr(module, attr, lambda t=target: t)
        _crash_mid_write(monkeypatch)
        with pytest.raises(OSError):
            writer()
        monkeypatch.undo()
        assert target.read_text(encoding="utf-8") == '{"old": true}'

    for attr, writer in [
        ("LOCK_FILE", lambda: verify._write_lock({"a": 1})),
        ("PACKS_LOCK_FILE", lambda: verify._write_packs_lock({"a": 1})),
    ]:
        target = tmp_path / f"{attr}.json"
        target.write_text('{"old": true}', encoding="utf-8")
        monkeypatch.setattr(verify, attr, target)
        _crash_mid_write(monkeypatch)
        with pytest.raises(OSError):
            writer()
        monkeypatch.undo()
        assert target.read_text(encoding="utf-8") == '{"old": true}'

    target = tmp_path / "packages-lock.json"
    target.write_text('{"old": true}', encoding="utf-8")
    monkeypatch.setattr(package, "_packages_lock_file", lambda *_args: target)
    _crash_mid_write(monkeypatch)
    with pytest.raises(OSError):
        package._write_packages_lock({"a": 1})
    monkeypatch.undo()
    assert target.read_text(encoding="utf-8") == '{"old": true}'


def test_browser_replay_save_is_atomic(tmp_path, monkeypatch):
    from backend import browser_replay

    recording = {
        "version": browser_replay.RECORDING_VERSION,
        "name": "demo",
        "mode": "automation",
        "execution_mode": "selector",
        "steps": [{"action": {"action": "goto", "url": "x"}}],
    }
    path = browser_replay.save_recording(recording, store_dir=tmp_path)
    before = path.read_text(encoding="utf-8")
    _crash_mid_write(monkeypatch)
    with pytest.raises(OSError):
        browser_replay.save_recording(recording, store_dir=tmp_path)
    monkeypatch.undo()
    assert path.read_text(encoding="utf-8") == before
