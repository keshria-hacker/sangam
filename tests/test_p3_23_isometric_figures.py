"""Phase 3 P3-23 — SVG isometric explainer figures (reference #89,
wheresryan22/anatomy, ADAPT, SVG-only).

Covers: the figure model schema + the backend self-audit (``validate_figure``
in ``backend/isometric_figures.py``), the expression evaluator, the
built-in pin-tumbler-lock example, the three ``/api/figures`` routes,
and the ``figure`` artifact type end to end (create + regenerate +
save-from-reply, all gated by the audit).

Non-vacuity: every negative test asserts a specific audit ``code``
that a bypassed validator (always-valid / passthrough) cannot produce —
e.g. the intersecting-parts test fails unless the geometric audit
actually runs 3D AABB overlap at sampled states, and the readout test
fails unless the evaluator really recomputes the readout from the
model. The WebGL/shader tests fail unless the forbidden-payload scan
really rejects those payloads.
"""
from __future__ import annotations

import asyncio
import copy
import json
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.isometric_figures import (  # noqa: E402
    FIGURE_EXAMPLES,
    evaluate_expr,
    validate_figure,
    validate_figure_content,
)
from backend.main import create_app  # noqa: E402
from backend.ratelimit_redis import reset_rate_limit_store_for_testing  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


def _api_client(tmp_path, monkeypatch):
    from backend.config import settings

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/p323.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    reset_engine_for_testing()
    reset_rate_limit_store_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


@pytest.fixture
def client(tmp_path, monkeypatch):
    return _api_client(tmp_path, monkeypatch)


def _auth_headers(client):
    creds = {"username": "p323_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


def _example():
    return copy.deepcopy(FIGURE_EXAMPLES["pin-tumbler-lock"])


def _codes(report):
    return {issue["code"] for issue in report["issues"]}


# ------------------------------------------------------- the example

def test_builtin_lock_example_validates_clean():
    report = validate_figure(_example())
    assert report["valid"] is True, report["issues"]
    assert report["issues"] == []
    # The audit really ran: 19 parts over the full 4^4 state grid.
    assert report["checks"]["parts"] == 19
    assert report["checks"]["samples"] == 256
    assert report["checks"]["pairs_checked"] == 256 * 19 * 18 // 2
    assert report["checks"]["readouts"] == 3


def test_builtin_lock_readouts_come_from_the_model():
    model = _example()
    # Default cuts [1,1,1,1] vs code [2,4,1,3]: only chamber 3 matches.
    env = {**model["constants"], **{f"cut_{i}": 1 for i in range(1, 5)}}
    assert evaluate_expr(model["readouts"][0]["expr"], env) == 1
    env["pins"] = 1
    assert evaluate_expr(model["readouts"][1]["expr"], env) is False
    # Solved state: every pin matches, the plug turns, the cache hits.
    solved = {**model["constants"], **model["named_states"]["solved"]}
    assert evaluate_expr(model["readouts"][0]["expr"], solved) == 4
    solved["pins"] = 4
    assert evaluate_expr(model["readouts"][1]["expr"], solved) is True


# ------------------------------------------------------- expression evaluator

_EXPR_CASES = [
    ("1 + 2 * 3", {}, 7),
    ("(1 + 2) * 3", {}, 9),
    ("10 % 3", {}, 1),
    ("-5 + 12", {}, 7),
    ("min(3, 1, 2)", {}, 1),
    ("max(3, 1, 2)", {}, 3),
    ("abs(2 - 5)", {}, 3),
    ("(cut_1==code_1)+(cut_2==code_2)", {"cut_1": 2, "cut_2": 1, "code_1": 2, "code_2": 2}, 1),
    ("pins==4", {"pins": 4}, True),
    ("pins==4", {"pins": 3}, False),
    ("a < b", {"a": 1, "b": 2}, True),
    ("a >= b", {"a": 2, "b": 2}, True),
]


@pytest.mark.parametrize("expr,env,expected", _EXPR_CASES)
def test_expression_evaluator_cases(expr, env, expected):
    assert evaluate_expr(expr, env) == expected


def test_expression_unknown_identifier_fails():
    with pytest.raises(ValueError, match="Unknown identifier"):
        evaluate_expr("cut_9 + 1", {"cut_1": 1})


def test_expression_division_by_zero_fails():
    with pytest.raises(ValueError, match="Division by zero"):
        evaluate_expr("1 / (cut_1 - 1)", {"cut_1": 1})


# ------------------------------------------------------- non-vacuity: the audit must bite

def test_intersecting_parts_fail_the_geometric_audit():
    model = _example()
    # Slide the plug sideways so it overlaps the body in 3D (same y/z
    # ranges, overlapping x) — a validator that only checks structure
    # would pass this.
    model["parts"][1]["at"] = [0, 1, 1]
    report = validate_figure(model)
    assert report["valid"] is False
    assert "part-intersection" in _codes(report)
    assert any("plug" in i["message"] and "body" in i["message"] for i in report["issues"])


def test_intersection_at_a_non_default_state_fails():
    model = _example()
    # Bind the key blade's height to cut_1: at the default cut_1 == 1
    # the blade (z -2..-1) only touches tooth_1 (z -1..0), but at
    # cut_1 >= 2 the blade rises into the tooth (z -1..cut_1-1). A
    # validator that only audits the default state would miss this, so
    # the reported intersections must all be at non-default states.
    model["parts"][2]["at"][2] = {"state": "cut_1", "scale": 1, "offset": -3}
    report = validate_figure(model)
    assert report["valid"] is False
    bad = [i for i in report["issues"] if i["code"] == "part-intersection"]
    assert bad, report["issues"]
    assert all(i["state"]["cut_1"] > 1 for i in bad)
    assert all(i["state"] != {"cut_1": 1, "cut_2": 1, "cut_3": 1, "cut_4": 1} for i in bad)


def test_readout_disagreeing_with_the_model_fails():
    model = _example()
    model["expected"]["pins"]["default"] = 4  # default state really scores 1
    report = validate_figure(model)
    assert report["valid"] is False
    assert "readout-mismatch" in _codes(report)
    assert any("pins" in i["message"] for i in report["issues"])


def test_readout_referencing_an_unknown_variable_fails():
    model = _example()
    model["readouts"][0]["expr"] = "(cut_1==code_1)+(cut_9==code_2)"
    report = validate_figure(model)
    assert report["valid"] is False
    assert "bad-readout" in _codes(report)


def test_readout_dividing_by_zero_at_an_extreme_state_fails():
    model = _example()
    model["readouts"][0]["expr"] = "1 / (cut_1 - 4)"
    report = validate_figure(model)
    assert report["valid"] is False
    assert "bad-readout" in _codes(report)


def test_webgl_payload_is_rejected():
    model = _example()
    model["shader"] = "precision highp float; void main() {}"
    report = validate_figure(model)
    assert report["valid"] is False
    assert "forbidden-payload" in _codes(report) or "unknown-key" in _codes(report)


@pytest.mark.parametrize("payload", [
    {"webgl": True},
    {"title": "Lock <script>alert(1)</script>"},
    {"hint": "see https://example.invalid/x"},
    {"parts": [{"id": "x", "shape": "box", "at": [0, 0, 0], "size": [1, 1, 1], "tone": "brass",
                "label": "canvas element"}]},
])
def test_forbidden_payloads_rejected(payload):
    model = _example()
    model.update(payload)
    report = validate_figure(model)
    assert report["valid"] is False
    assert "forbidden-payload" in _codes(report) or "bad-text" in _codes(report)


def test_label_too_wide_for_the_figure_fails():
    model = _example()
    # 50 chars: inside the 60-char text limit, but the estimate
    # (50 x 0.55 x 12px = 330px) is wider than the ~250px figure.
    model["parts"][0]["label"] = "Lock body " * 5
    report = validate_figure(model)
    assert report["valid"] is False
    assert "label-too-wide" in _codes(report)


def test_unknown_part_shape_and_tone_fail():
    model = _example()
    model["parts"][0]["shape"] = "cylinder"
    model["parts"][0]["tone"] = "neon"
    report = validate_figure(model)
    assert report["valid"] is False
    assert "bad-parts" in _codes(report)


def test_non_object_and_bad_json_fail_content_validation():
    with pytest.raises(Exception, match="not valid JSON"):
        validate_figure_content("{not json")
    report = validate_figure("just a string")
    assert report["valid"] is False
    assert "not-an-object" in _codes(report)


# ------------------------------------------------------- routes

def test_examples_index_lists_the_lock(client):
    r = client.get("/api/figures/examples", headers=_auth_headers(client))
    assert r.status_code == 200
    examples = r.json()["examples"]
    assert examples == [{
        "slug": "pin-tumbler-lock",
        "title": "Pin-tumbler lock — a cache key",
        "concept": "A cache key that skips work when nothing changed",
    }]


def test_example_endpoint_serves_a_validated_model(client):
    r = client.get("/api/figures/examples/pin-tumbler-lock", headers=_auth_headers(client))
    assert r.status_code == 200
    body = r.json()
    assert body["slug"] == "pin-tumbler-lock"
    assert body["model"]["title"] == "Pin-tumbler lock — a cache key"
    assert body["audit"]["valid"] is True
    assert body["audit"]["checks"]["samples"] == 256


def test_unknown_example_slug_is_404(client):
    r = client.get("/api/figures/examples/no-such-figure", headers=_auth_headers(client))
    assert r.status_code == 404


def test_validate_endpoint_reports_valid_and_invalid(client):
    headers = _auth_headers(client)
    ok = client.post("/api/figures/validate", json={"model": _example()}, headers=headers)
    assert ok.status_code == 200
    assert ok.json()["valid"] is True
    bad = _example()
    bad["parts"][1]["at"] = [0, 1, 1]
    denied = client.post("/api/figures/validate", json={"model": bad}, headers=headers)
    assert denied.status_code == 200  # the report is the answer, not an error
    assert denied.json()["valid"] is False
    assert "part-intersection" in {i["code"] for i in denied.json()["issues"]}


def test_validate_endpoint_rejects_webgl_payload(client):
    headers = _auth_headers(client)
    bad = _example()
    bad["shader"] = "void main() {}"
    r = client.post("/api/figures/validate", json={"model": bad}, headers=headers)
    assert r.status_code == 200
    assert r.json()["valid"] is False


# ------------------------------------------------------- figure artifact type

def test_create_figure_artifact_accepts_valid_model(client):
    headers = _auth_headers(client)
    r = client.post("/api/artifacts", json={
        "title": "Pin-tumbler lock — a cache key", "type": "figure",
        "content": json.dumps(_example()),
    }, headers=headers)
    assert r.status_code == 201, r.text
    artifact_id = r.json()["id"]
    fetched = client.get(f"/api/artifacts/{artifact_id}", headers=headers)
    assert fetched.status_code == 200
    assert fetched.json()["type"] == "figure"
    assert json.loads(fetched.json()["content"])["title"] == "Pin-tumbler lock — a cache key"


def test_create_figure_artifact_rejects_intersecting_model(client):
    headers = _auth_headers(client)
    bad = _example()
    bad["parts"][1]["at"] = [0, 1, 1]
    r = client.post("/api/artifacts", json={
        "title": "Broken lock", "type": "figure", "content": json.dumps(bad),
    }, headers=headers)
    assert r.status_code == 422
    assert "intersect" in r.json()["detail"]


def test_create_figure_artifact_rejects_webgl_payload(client):
    headers = _auth_headers(client)
    bad = _example()
    bad["webgl"] = True
    r = client.post("/api/artifacts", json={
        "title": "Shader lock", "type": "figure", "content": json.dumps(bad),
    }, headers=headers)
    assert r.status_code == 422


def test_regenerate_figure_revalidates_and_canonicalizes(client):
    headers = _auth_headers(client)
    created = client.post("/api/artifacts", json={
        "title": "Lock", "type": "figure", "content": json.dumps(_example()),
    }, headers=headers)
    assert created.status_code == 201
    artifact_id = created.json()["id"]
    # Regenerate without source: re-validates + canonically re-serializes.
    regen = client.post(f"/api/artifacts/{artifact_id}/regenerate", json={}, headers=headers)
    assert regen.status_code == 201, regen.text
    fetched = client.get(f"/api/artifacts/{artifact_id}", headers=headers)
    content = fetched.json()["content"]
    assert json.loads(content) == _example()
    assert content == json.dumps(_example(), ensure_ascii=False, sort_keys=True, indent=2)
    # Regenerate with an intersecting source is rejected, version unchanged.
    bad = _example()
    bad["parts"][1]["at"] = [0, 1, 1]
    denied = client.post(f"/api/artifacts/{artifact_id}/regenerate",
                         json={"source_text": json.dumps(bad)}, headers=headers)
    assert denied.status_code == 422
    still = client.get(f"/api/artifacts/{artifact_id}", headers=headers)
    assert still.json()["version"] == 2


def test_figure_artifact_downloads_as_json(client):
    headers = _auth_headers(client)
    created = client.post("/api/artifacts", json={
        "title": "Lock", "type": "figure", "content": json.dumps(_example()),
    }, headers=headers)
    artifact_id = created.json()["id"]
    signed = client.post(f"/api/artifacts/{artifact_id}/signed-url", headers=headers)
    assert signed.status_code == 200
    url = signed.json()["url"]
    downloaded = client.get(url)
    assert downloaded.status_code == 200
    assert downloaded.headers["content-type"].startswith("application/json")
    assert json.loads(downloaded.text)["kind"] == "figure"


def test_generated_artifact_payload_accepts_figure():
    from backend.api_routes.chats_routes import _generated_artifact_payload

    payload = _generated_artifact_payload({
        "title": "Lock", "type": "figure", "content": json.dumps(_example()),
    })
    assert payload.type == "figure"
    assert json.loads(payload.content)["title"] == "Pin-tumbler lock — a cache key"


def test_generated_artifact_payload_rejects_invalid_figure():
    from backend.api_routes.chats_routes import _generated_artifact_payload
    from fastapi import HTTPException

    bad = _example()
    bad["parts"][1]["at"] = [0, 1, 1]
    with pytest.raises(HTTPException) as excinfo:
        _generated_artifact_payload({"title": "Lock", "type": "figure", "content": json.dumps(bad)})
    assert excinfo.value.status_code == 422
