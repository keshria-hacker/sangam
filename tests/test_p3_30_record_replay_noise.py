"""P3-30: record-replay noise filters (Keploy pattern, #50 keploy/keploy).

``backend/qa/devqa.py::replay_diff`` compares a recorded API response
against a live one, ignoring ONLY the fields the caller names in
``ignore=`` — Keploy-style noise filters (``body.createdAt``). The
default is strict (nothing ignored); named presets
(``REPLAY_NOISE_COMMON``) are opt-in constants, never defaults.

Non-vacuity is the point of this file: a response differing ONLY in
ignored fields must pass, the SAME response differing in one
non-ignored field must fail with that field named, and an empty
ignore list must change nothing. No live network is used: the
roundtrip test records through a MockTransport upstream.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import httpx  # noqa: E402
from backend.cassette import CassetteTransport  # noqa: E402
from backend.qa.devqa import (  # noqa: E402
    REPLAY_NOISE_COMMON,
    REPLAY_NOISE_IDS,
    REPLAY_NOISE_TIMESTAMPS,
    assert_replay_equal,
    cassette_to_pytest,
    replay_diff,
)

RECORDED = {
    "id": "run-aaa",
    "request_id": "req-1",
    "created_at": "2026-12-10T07:00:00Z",
    "date": "2026-12-10",
    "status": "ok",
    "data": {"items": [{"id": "item-1", "price": 5, "label": "widget"}],
             "total": 5},
}


def _live(**overrides):
    """A fresh 'live' copy of RECORDED with volatile fields re-issued
    (new ids/timestamps/dates) plus any caller overrides."""
    import copy

    live = copy.deepcopy(RECORDED)
    live["id"] = "run-bbb"
    live["request_id"] = "req-2"
    live["created_at"] = "2026-12-10T07:05:00Z"
    live["date"] = "2026-12-11"
    live["data"]["items"][0]["id"] = "item-2"
    for key, value in overrides.items():
        live[key] = value
    return live


# --- core: ignored-only diff passes --------------------------------------

def test_only_ignored_fields_differ_passes_with_preset():
    assert replay_diff(RECORDED, _live(), ignore=REPLAY_NOISE_COMMON)["match"] is True


def test_only_ignored_fields_differ_passes_with_dot_paths():
    result = replay_diff(RECORDED, _live(),
                         ignore=["id", "request_id", "created_at", "date",
                                 "data.items.*.id"])
    assert result["match"] is True


def test_presets_cover_timestamps_ids_dates():
    assert "created_at" in REPLAY_NOISE_TIMESTAMPS
    assert "updated_at" in REPLAY_NOISE_TIMESTAMPS
    assert "date" in REPLAY_NOISE_TIMESTAMPS
    assert "id" in REPLAY_NOISE_IDS and "request_id" in REPLAY_NOISE_IDS
    assert set(REPLAY_NOISE_COMMON) == (set(REPLAY_NOISE_TIMESTAMPS)
                                        | set(REPLAY_NOISE_IDS))


# --- non-vacuity: a non-ignored difference must fail, named --------------

def test_non_ignored_top_level_diff_fails_and_names_field():
    result = replay_diff(RECORDED, _live(status="error"),
                         ignore=REPLAY_NOISE_COMMON)
    assert result["match"] is False
    assert [d["field"] for d in result["semantic_diffs"]] == ["status"]
    assert result["semantic_diffs"][0]["recorded"] == "ok"
    assert result["semantic_diffs"][0]["live"] == "error"


def test_non_ignored_nested_diff_fails_with_dotted_path():
    live = _live()
    live["data"]["items"][0]["price"] = 6  # only the price changed
    result = replay_diff(RECORDED, live, ignore=REPLAY_NOISE_COMMON)
    assert result["match"] is False
    assert [d["field"] for d in result["semantic_diffs"]] == ["data.items.0.price"]
    assert result["semantic_diffs"][0]["live"] == 6


def test_wildcard_dot_path_ignores_ids_but_not_prices():
    live = _live()
    live["data"]["items"][0]["price"] = 6
    # items.*.id ignores the re-issued item id; the price must still fail.
    result = replay_diff(RECORDED, live, ignore=["id", "request_id",
                                                 "created_at", "date",
                                                 "data.items.*.id"])
    assert result["match"] is False
    assert [d["field"] for d in result["semantic_diffs"]] == ["data.items.0.price"]


def test_missing_key_is_a_named_diff():
    live = _live()
    del live["data"]["total"]
    result = replay_diff(RECORDED, live, ignore=REPLAY_NOISE_COMMON)
    assert result["match"] is False
    assert [d["field"] for d in result["semantic_diffs"]] == ["data.total"]


def test_bare_name_matches_at_any_depth():
    import copy

    recorded = copy.deepcopy(RECORDED)
    recorded["data"]["created_at"] = "2026-12-10T07:00:00Z"
    live = copy.deepcopy(recorded)
    live["data"]["created_at"] = "2026-12-10T08:00:00Z"
    # Only the nested created_at differs, and the bare name covers any depth.
    assert replay_diff(recorded, live, ignore=["created_at"])["match"] is True
    assert replay_diff(recorded, live)["match"] is False


# --- strict default: empty ignore changes nothing ------------------------

def test_empty_ignore_changes_nothing():
    # Only volatile fields differ, but with ignore=() that must still fail.
    result = replay_diff(RECORDED, _live(), ignore=())
    assert result["match"] is False
    fields = {d["field"] for d in result["semantic_diffs"]}
    assert {"id", "request_id", "created_at", "date",
            "data.items.0.id"} <= fields


def test_default_call_is_strict():
    assert replay_diff(RECORDED, _live())["match"] is False
    assert replay_diff(RECORDED, dict(RECORDED))["match"] is True


def test_token_and_csrf_are_not_ignored_by_default():
    # The old silent regex ignored token/csrf-like keys; that is gone
    # (D-P330-2). A rotated token is a real difference unless named.
    recorded = {"a": 1, "token": "tok-old", "csrf": "csrf-old"}
    live = {"a": 1, "token": "tok-new", "csrf": "csrf-new"}
    result = replay_diff(recorded, live)
    assert result["match"] is False
    assert {d["field"] for d in result["semantic_diffs"]} == {"token", "csrf"}
    assert replay_diff(recorded, live, ignore=["token", "csrf"])["match"] is True


# --- auditability: the ignore is echoed, never silent ---------------------

def test_result_echoes_declared_ignore_and_stripped_paths():
    result = replay_diff(RECORDED, _live(), ignore=REPLAY_NOISE_COMMON)
    assert result["ignore"] == list(REPLAY_NOISE_COMMON)
    assert {"id", "request_id", "created_at", "date",
            "data.items.0.id"} <= set(result["ignored_paths"])
    assert result["ignored_noise_fields"] != "timestamp/id/token-like keys"


def test_typo_ignored_path_matches_nothing_and_is_visible():
    result = replay_diff(RECORDED, dict(RECORDED), ignore=["create_at"])
    assert result["match"] is True
    assert result["ignored_paths"] == []  # the typo ignored nothing: visible


def test_list_length_mismatch_names_the_list():
    live = _live()
    live["data"]["items"].append({"id": "item-3", "price": 9, "label": "x"})
    result = replay_diff(RECORDED, live, ignore=REPLAY_NOISE_COMMON)
    assert result["match"] is False
    assert result["semantic_diffs"][0]["field"] == "data.items"


# --- pytest-side assert helper -------------------------------------------

def test_assert_replay_equal_passes_and_raises_with_field_named():
    assert_replay_equal(RECORDED, _live(), ignore=REPLAY_NOISE_COMMON)
    with pytest.raises(AssertionError) as excinfo:
        assert_replay_equal(RECORDED, _live(status="error"),
                            ignore=REPLAY_NOISE_COMMON)
    assert "status" in str(excinfo.value)
    assert "ignore=" in str(excinfo.value)
    with pytest.raises(AssertionError):
        assert_replay_equal(RECORDED, _live())  # strict: must raise


def test_generated_code_points_at_explicit_ignore():
    gen = cassette_to_pytest({"name": "health check", "exchanges": [
        {"method": "GET", "url": "/api/health", "status": 200}]})
    assert "ignore=" in gen["code"]
    assert "ignores timestamp/id noise fields" not in gen["code"]


# --- record -> replay roundtrip compared through the helper ---------------

def _json_upstream(payload):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload, request=request)
    return httpx.MockTransport(handler)


def test_record_replay_roundtrip_compared_with_noise_filter(tmp_path):
    """Record a JSON exchange, re-record the 'same' exchange with fresh
    volatile values, and compare the two responses: equal under the
    explicit noise filter, unequal without it. This is the Keploy
    record-replay shape, with the comparison done by replay_diff."""
    first = {"id": "resp-1", "created_at": "2026-12-10T07:00:00Z",
             "status": "ok", "value": 42}
    second = {"id": "resp-2", "created_at": "2026-12-10T07:05:00Z",
              "status": "ok", "value": 42}

    async def run():
        rec = CassetteTransport(tmp_path / "first", mode="record",
                                upstream=_json_upstream(first))
        async with httpx.AsyncClient(transport=rec) as client:
            recorded_resp = await client.get("https://api.example.com/v1/x")
        rec2 = CassetteTransport(tmp_path / "second", mode="record",
                                 upstream=_json_upstream(second))
        async with httpx.AsyncClient(transport=rec2) as client:
            live_resp = await client.get("https://api.example.com/v1/x")
        # Replay the first cassette: the served body is the recorded one.
        replay = CassetteTransport(tmp_path / "first", mode="replay")
        async with httpx.AsyncClient(transport=replay) as client:
            replayed_resp = await client.get("https://api.example.com/v1/x")
        return recorded_resp, live_resp, replayed_resp

    recorded_resp, live_resp, replayed_resp = asyncio.run(run())
    assert replayed_resp.json() == recorded_resp.json()  # replay is verbatim
    # Fresh volatile values: equal only under the explicit ignore list.
    assert_replay_equal(recorded_resp.json(), live_resp.json(),
                        ignore=REPLAY_NOISE_COMMON)
    with pytest.raises(AssertionError):
        assert_replay_equal(recorded_resp.json(), live_resp.json())
    # And a real change still fails even with the ignore list.
    changed = dict(live_resp.json(), value=43)
    with pytest.raises(AssertionError):
        assert_replay_equal(recorded_resp.json(), changed,
                            ignore=REPLAY_NOISE_COMMON)


# --- endpoint: ignore passes through, bad values 422 ----------------------

def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path / 'p330.db'}")
    monkeypatch.setenv("SANGAM_DEVQA_DB", str(tmp_path / "devqa.db"))
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client):
    creds = {"username": "p330_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_replay_diff_endpoint_ignore_passthrough_and_422(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    body = {"recorded": {"a": 1, "created_at": "x"},
            "live": {"a": 1, "created_at": "y"}}
    # Strict by default: the timestamp-only difference fails.
    r = client.post("/api/devqa/qa/replay-diff", json=body, headers=headers)
    assert r.status_code == 200
    assert r.json()["match"] is False
    # Explicit ignore: passes, and the response echoes it.
    r = client.post("/api/devqa/qa/replay-diff",
                    json=dict(body, ignore=["created_at"]), headers=headers)
    assert r.status_code == 200
    assert r.json()["match"] is True
    assert r.json()["ignore"] == ["created_at"]
    # A non-list ignore value is a 422, not a silent fallback.
    r = client.post("/api/devqa/qa/replay-diff",
                    json=dict(body, ignore={"created_at": True}), headers=headers)
    assert r.status_code == 422
