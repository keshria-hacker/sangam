"""Phase 3 P3-55 — render-gate server route (#29 taste-skill follow-up).

Covers: POST /api/artifacts/{id}/render-check returns the per-width /
per-rule report + verdict for an HTML artifact (clean -> done, planted
-> not-converged, never a silent pass); 404 for another account's
artifact; 422 for a non-HTML artifact; 503 when no browser is
available; the finish path blocks "done" while a fixable FAIL remains
and releases when clean; after 3 rounds with a stuck fixer the verdict
is "not-converged"; GET surfaces the latest verdict only for the
version it checked; deleting the artifact deletes its record.

Non-vacuity: every gate assertion pairs a clean input (must pass) with
a planted input (must fail) through the same code, so a service that
always passed or always held would fail half the file. The route tests
monkeypatch the service seam (``run_artifact_render_check``) with a
fake browser render — the real Chromium path is proven by the P3-55
probe, not by the isolated suite. (The seam is the routes module's
``run_artifact_render_check`` reference, patched per test.)
"""
from __future__ import annotations

import os
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import sys

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.artifact_render_check import (  # noqa: E402
    delete_render_check,
    load_render_check,
    run_artifact_render_check,
    save_render_check,
)
from backend.render_check import WIDTHS  # noqa: E402
from backend.render_finish_gate import finish_generated_html  # noqa: E402

CLEAN_TEXT = "Quarterly report. Revenue grew steadily this year."
PLANTED_TEXT = "Lorem ipsum dolor sit amet. Growth: 98% of users agree."
GROUNDED = ["42"]
ALL_RULES = ("EMPTY-VISUAL", "BROKEN-SHADER", "CONTRAST-DROP",
             "MISALIGNED-COLUMNS", "PLACEHOLDER-TEXT", "INVENTED-DATA")


def _clean_snapshot(width, **overrides):
    snap = {
        "width": width,
        "text": CLEAN_TEXT,
        "visuals": [{"el": "IMG.hero", "rendered_w": 640, "rendered_h": 360,
                     "natural_w": 640, "natural_h": 360,
                     "has_fallback": False, "blank": False}],
        "shaders": [{"el": "CANVAS#gl", "kind": "webgl", "errors": [],
                     "context_failed": False, "blank": False}],
        "text_samples": [{"el": "P.intro", "ratio": 7.2, "need": 4.5}],
        "content_column": {"left": 16, "right": width - 16, "viewport": width},
        "stats": [{"el": "SPAN.stat", "value": "42"}],
        "grounded_values": list(GROUNDED),
        "page_errors": [],
    }
    snap.update(overrides)
    return snap


def _planted_snapshot(width):
    """One snapshot carrying all six violations at once."""
    return _clean_snapshot(
        width,
        text=PLANTED_TEXT,
        visuals=[{"el": "IMG.hero", "rendered_w": 640, "rendered_h": 360,
                  "natural_w": 0, "natural_h": 0,
                  "has_fallback": False, "blank": False}],
        shaders=[{"el": "CANVAS#gl", "kind": "webgl",
                  "errors": ["ERROR: 0:3: 'gl_FragColor' : syntax error"],
                  "context_failed": False, "blank": False}],
        text_samples=[{"el": "P.intro", "ratio": 2.0, "need": 4.5}],
        content_column={"left": 16, "right": width - 64, "viewport": width},
        stats=[{"el": "SPAN.stat", "value": "98%"}],
    )


def _render(snapshots):
    def render(html, width):
        return dict(next(s for s in snapshots if s["width"] == width))
    return render


# ------------------------------------------------------------ service ---

def test_service_clean_html_is_done_on_first_round():
    outcome = run_artifact_render_check(
        "<p>clean</p>", render=_render([_clean_snapshot(w) for w in WIDTHS]),
        source_values=GROUNDED, label="clean")
    assert outcome["done"] is True
    assert outcome["verdict"] == "passed"
    assert outcome["rounds"] == 1
    assert outcome["failing_rules"] == []
    assert outcome["report"]["counts"] == {"PASS": 45, "WARN": 0, "FAIL": 0}  # P16-REF: 9 rules
    assert len(outcome["report"]["table"]) == 45


def test_service_planted_html_blocks_done_as_not_converged():
    outcome = run_artifact_render_check(
        "<p>planted</p>", render=_render([_planted_snapshot(w) for w in WIDTHS]),
        source_values=GROUNDED, label="planted")
    assert outcome["done"] is False
    assert outcome["verdict"] == "not-converged"
    assert outcome["rounds"] == 1  # no fixer: the gate stops, it never passes
    assert sorted(outcome["failing_rules"]) == sorted(ALL_RULES)
    assert "no fixer" in outcome["reason"]


def test_service_stuck_fixer_runs_three_rounds_then_not_converged():
    # A fixer that claims progress (returns changed HTML) but never
    # fixes anything must stop at the hard 3-round cap — never a pass.
    outcome = run_artifact_render_check(
        "<p>planted</p>", render=_render([_planted_snapshot(w) for w in WIDTHS]),
        fix=lambda html, _findings: html + "<!-- fix attempt -->",
        source_values=GROUNDED, label="planted, stuck fixer")
    assert outcome["done"] is False
    assert outcome["verdict"] == "not-converged"
    assert outcome["rounds"] == 3
    assert "still failing after 3 rounds" in outcome["reason"]


def test_service_fixing_fixer_releases_on_round_two_stateful():
    state = {"fixed": False}

    def render(html, width):
        if state["fixed"]:
            return _clean_snapshot(width)
        return _planted_snapshot(width)

    def fix(html, findings):
        state["fixed"] = True
        return "<p>Revenue grew steadily this year.</p>"

    outcome = run_artifact_render_check(
        "<p>planted</p>", render=render, fix=fix,
        source_values=GROUNDED, label="planted, fixed")
    assert outcome["done"] is True
    assert outcome["verdict"] == "passed"
    assert outcome["rounds"] == 2
    assert "Lorem" not in outcome["html"]


def test_service_uses_finish_generated_html_not_a_second_gate():
    text = (_ROOT / "mainfiles/backend/artifact_render_check.py").read_text(encoding="utf-8")
    assert "finish_generated_html" in text
    assert "check_render(" not in text  # the gate owns the checking
    assert "MAX_ROUNDS" not in text  # the gate owns the 3-round cap


# -------------------------------------------------------------- store ---

def test_store_round_trip_and_delete(tmp_path, monkeypatch):
    monkeypatch.setenv("SANGAM_ARTIFACT_RENDER_CHECK_STORE",
                       str(tmp_path / "render_check.json"))
    assert load_render_check("art-missing") is None
    outcome = finish_generated_html(
        "<p>clean</p>", render=_render([_clean_snapshot(w) for w in WIDTHS]),
        source_values=GROUNDED)
    record = save_render_check("art-1", 2, outcome)
    assert record["artifact_id"] == "art-1"
    assert record["version"] == 2
    assert record["verdict"] == "passed"
    assert record["done"] is True
    assert record["rounds"] == 1
    assert record["checked_at"]
    assert load_render_check("art-1") == record
    delete_render_check("art-1")
    assert load_render_check("art-1") is None


# -------------------------------------------------------------- route ---

def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path / 'p355.db'}")
    monkeypatch.setenv("SANGAM_ARTIFACT_RENDER_CHECK_STORE",
                       str(tmp_path / "render_check.json"))
    reset_engine_for_testing()

    import asyncio

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth_headers(client, username):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _create(client, headers, type="html", content="<p>clean</p>"):
    r = client.post("/api/artifacts", headers=headers,
                    json={"title": "Page", "type": type, "content": content})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _fake_service(clean=True):
    """A fake browser render through the real gate (no Chromium)."""
    def fake(html, *, render=None, fix=None, source_values=None, label=""):
        snapshots = ([_clean_snapshot(w) for w in WIDTHS] if clean
                     else [_planted_snapshot(w) for w in WIDTHS])
        return finish_generated_html(html, render=_render(snapshots),
                                     fix=fix, source_values=GROUNDED,
                                     label=label)
    return fake


def test_route_clean_html_returns_report_and_done(tmp_path, monkeypatch):
    import backend.api_routes.artifacts_routes as routes

    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client, "p355_owner")
    artifact_id = _create(client, headers)
    monkeypatch.setattr(routes, "run_artifact_render_check",
                        _fake_service(clean=True))
    r = client.post(f"/api/artifacts/{artifact_id}/render-check",
                    headers=headers, json={})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["id"] == artifact_id
    assert data["done"] is True
    assert data["verdict"] == "passed"
    assert data["rounds"] == 1
    assert data["failing_rules"] == []
    assert data["report"]["counts"] == {"PASS": 45, "WARN": 0, "FAIL": 0}  # P16-REF: 9 rules
    assert len(data["report"]["table"]) == 45
    assert data["render_check"]["verdict"] == "passed"
    assert data["render_check"]["version"] == 1
    detail = client.get(f"/api/artifacts/{artifact_id}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["render_check"]["verdict"] == "passed"
    assert detail.json()["render_check"]["done"] is True


def test_route_planted_html_blocks_done_and_names_every_rule(tmp_path, monkeypatch):
    import backend.api_routes.artifacts_routes as routes

    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client, "p355_owner")
    artifact_id = _create(client, headers, content="<p>planted</p>")
    monkeypatch.setattr(routes, "run_artifact_render_check",
                        _fake_service(clean=False))
    r = client.post(f"/api/artifacts/{artifact_id}/render-check",
                    headers=headers, json={})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["done"] is False
    assert data["verdict"] == "not-converged"
    assert sorted(data["failing_rules"]) == sorted(ALL_RULES)
    assert data["report"]["counts"]["FAIL"] > 0
    # The UI must never read this as a pass: done is False AND the
    # verdict says not-converged, with the stored record agreeing.
    assert data["render_check"]["done"] is False
    assert data["render_check"]["verdict"] == "not-converged"
    detail = client.get(f"/api/artifacts/{artifact_id}", headers=headers)
    assert detail.json()["render_check"]["verdict"] == "not-converged"


def _second_user_headers(client, username="p355_other"):
    """Auth headers for a second account.

    Single-user design: a second register 403s ("An account already
    exists"), so the account is seeded directly in the database (the
    test_data_analysis.py _second_auth pattern) and then logged in
    through the API like a real second user.
    """
    import asyncio
    import secrets

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User

    async def _seed():
        salt = secrets.token_hex(16)
        async with AsyncSessionLocal() as db:
            db.add(User(username=username, password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()

    asyncio.run(_seed())
    r = client.post("/api/auth/login",
                    json={"username": username, "password": "StrongPass123!"})
    assert r.status_code == 200, r.text
    data = r.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_route_404_for_another_accounts_artifact(tmp_path, monkeypatch):
    import backend.api_routes.artifacts_routes as routes

    client = _api_client(tmp_path, monkeypatch)
    owner = _auth_headers(client, "p355_owner")
    artifact_id = _create(client, owner)
    # Second login rotates the TestClient's CSRF cookie, so seed it
    # only after the owner's artifact exists.
    other = _second_user_headers(client)
    monkeypatch.setattr(routes, "run_artifact_render_check",
                        _fake_service(clean=True))
    r = client.post(f"/api/artifacts/{artifact_id}/render-check",
                    headers=other, json={})
    assert r.status_code == 404, r.text
    assert load_render_check(artifact_id) is None  # nothing was checked


def test_route_422_for_non_html_artifact(tmp_path, monkeypatch):
    import backend.api_routes.artifacts_routes as routes

    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client, "p355_owner")
    doc_id = _create(client, headers, type="doc", content="# Notes")
    chart_id = _create(client, headers, type="chart",
                       content='{"title": "T", "kind": "bar", "rows": []}')
    monkeypatch.setattr(routes, "run_artifact_render_check",
                        _fake_service(clean=True))
    for artifact_id in (doc_id, chart_id):
        r = client.post(f"/api/artifacts/{artifact_id}/render-check",
                        headers=headers, json={})
        assert r.status_code == 422, r.text
        assert "HTML" in r.json()["detail"]


def test_route_503_when_no_browser_is_available(tmp_path, monkeypatch):
    import backend.api_routes.artifacts_routes as routes
    from backend.render_browser import BrowserUnavailableError

    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client, "p355_owner")
    artifact_id = _create(client, headers)

    def no_browser(html, **kwargs):
        raise BrowserUnavailableError("headless Chromium could not be launched")

    monkeypatch.setattr(routes, "run_artifact_render_check", no_browser)
    r = client.post(f"/api/artifacts/{artifact_id}/render-check",
                    headers=headers, json={})
    assert r.status_code == 503, r.text
    assert load_render_check(artifact_id) is None  # no verdict stored


def test_get_hides_stale_verdict_after_a_new_version(tmp_path, monkeypatch):
    import backend.api_routes.artifacts_routes as routes

    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client, "p355_owner")
    artifact_id = _create(client, headers)
    monkeypatch.setattr(routes, "run_artifact_render_check",
                        _fake_service(clean=True))
    r = client.post(f"/api/artifacts/{artifact_id}/render-check",
                    headers=headers, json={})
    assert r.status_code == 200
    detail = client.get(f"/api/artifacts/{artifact_id}", headers=headers)
    assert detail.json()["render_check"]["version"] == 1
    saved = client.put(f"/api/artifacts/{artifact_id}", headers=headers,
                       json={"content": "<p>edited</p>", "expected_version": 1})
    assert saved.status_code == 200, saved.text
    detail = client.get(f"/api/artifacts/{artifact_id}", headers=headers)
    assert detail.json()["version"] == 2
    assert detail.json()["render_check"] is None  # v1 verdict is stale


def test_delete_artifact_deletes_its_render_check(tmp_path, monkeypatch):
    import backend.api_routes.artifacts_routes as routes

    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client, "p355_owner")
    artifact_id = _create(client, headers)
    monkeypatch.setattr(routes, "run_artifact_render_check",
                        _fake_service(clean=True))
    r = client.post(f"/api/artifacts/{artifact_id}/render-check",
                    headers=headers, json={})
    assert r.status_code == 200
    assert load_render_check(artifact_id) is not None
    deleted = client.delete(f"/api/artifacts/{artifact_id}", headers=headers)
    assert deleted.status_code == 200, deleted.text
    assert load_render_check(artifact_id) is None
