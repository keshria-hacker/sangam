"""Phase 3 P3-42 — verified-action replay cache for browser automation
(reference #49 tester-army/e2e, idea-level only).

Contract (decisions in batches/P3-42.md):
- A recording is built only from a fully successful run whose outcome
  was verified (judge success, or a final extract containing the
  recorded substring). Unverified / unsafe runs are refused.
- Recordings never contain a secret, a password-like type, a
  consequential action, or a download.
- Replay executes only recorded actions through the injected runner —
  it takes no model dependency, so a clean replay makes zero model
  calls. The report says which steps replayed, healed, or woke the
  agent; steps after the first stale step are `after_failure`, never
  counted as replayed.
- Non-strict mode heals a stale step via its recorded fallback
  locator; strict mode fails instead of self-healing.
- A report claiming all-replayed while a step was skipped fails the
  honesty checker.

All tests use fake drivers / injected verdicts — no Chromium, no live
hosts, no live model.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import pytest
from backend.browser_replay import (
    RecordingError,
    app_fingerprint,
    assert_report_honest,
    build_recording,
    compact_report_json,
    execute_replay,
    first_failed_step,
    healed_action_list,
    list_recordings,
    load_recording,
    save_recording,
    validate_recording,
    validate_recording_name,
    verify_result_contains,
)

ACTIONS = [
    {"action": "navigate", "url": "https://app.example.com/theme"},
    {"action": "click", "selector": "[data-accent-swatch=\"teal\"]"},
    {"action": "extract", "selector": "[data-accent-state]"},
]
OK_RESULTS = [
    {"action": "navigate", "ok": True, "url": "https://app.example.com/theme",
     "title": "Settings"},
    {"action": "click", "ok": True, "selector": "[data-accent-swatch=\"teal\"]"},
    {"action": "extract", "ok": True, "selector": "[data-accent-state]",
     "text": "Preset: Teal"},
]
JUDGE_OK = {"available": True, "success": True, "description": "done"}
JUDGE_FAIL = {"available": True, "success": False,
              "failure_reason": "the accent did not change"}


def _recording(**overrides):
    kwargs = {"name": "theme-studio-accent", "actions": ACTIONS,
              "results": OK_RESULTS, "source_run_id": "run-1",
              "judge": JUDGE_OK}
    kwargs.update(overrides)
    return build_recording(**kwargs)


# ------------------------------------------------------- names + validation

def test_validate_recording_name_accepts_and_rejects():
    assert validate_recording_name("theme-studio-accent_2") == \
        "theme-studio-accent_2"
    for bad in ("", "../escape", "a/b", "a b", ".hidden", "a" * 65, None, 7):
        with pytest.raises(RecordingError):
            validate_recording_name(bad)


def test_validate_recording_rejects_bad_version_and_steps():
    rec = _recording()
    rec["version"] = 99
    with pytest.raises(RecordingError):
        validate_recording(rec)
    rec = _recording()
    rec["steps"] = []
    with pytest.raises(RecordingError):
        validate_recording(rec)


# ------------------------------------------------------- build: verify gate

def test_build_recording_judge_success():
    rec = _recording()
    assert rec["version"] == 1
    assert rec["source_run_id"] == "run-1"
    assert [s["action"] for s in rec["steps"]] == ACTIONS
    assert all(s["verified_by"] == "judge-success" for s in rec["steps"])
    assert rec["verify"] is None
    assert rec["app_fingerprint"]["targets_hash"]
    assert rec["app_fingerprint"]["commit"]


def test_build_recording_verify_extract_path():
    rec = _recording(judge=None, verify_contains="Preset: Teal")
    assert all(s["verified_by"] == "verify-extract" for s in rec["steps"])
    assert rec["verify"] == {"kind": "extract_contains",
                             "text": "Preset: Teal"}


def test_build_recording_refuses_without_any_verification():
    with pytest.raises(RecordingError, match="no verification"):
        _recording(judge=None)
    # Judge failed is not verification, even with a judge present.
    with pytest.raises(RecordingError, match="no verification"):
        _recording(judge=JUDGE_FAIL)
    # Judge unavailable (mock provider shape) is not verification.
    with pytest.raises(RecordingError, match="no verification"):
        _recording(judge={"available": False, "success": None})


def test_build_recording_refuses_failed_verify_extract():
    with pytest.raises(RecordingError, match="verification failed"):
        _recording(judge=None, verify_contains="Preset: Blue")
    # The verify text must come from the FINAL extract, not an earlier one.
    results = [dict(r) for r in OK_RESULTS]
    results[0] = {**results[0], "text": "Preset: Blue"}
    with pytest.raises(RecordingError, match="verification failed"):
        _recording(judge=None, verify_contains="Preset: Blue",
                   results=results)


def test_build_recording_refuses_failed_or_misaligned_results():
    bad = [dict(r) for r in OK_RESULTS]
    bad[1] = {"action": "click", "ok": False,
              "error": "locator.click: Timeout 15000ms exceeded"}
    with pytest.raises(RecordingError, match="did not succeed"):
        _recording(results=bad)
    with pytest.raises(RecordingError, match="align"):
        _recording(results=OK_RESULTS[:2])
    barrier = [dict(r) for r in OK_RESULTS]
    barrier.append({"action": "barrier", "ok": False,
                    "barrier": {"kind": "login"}})
    with pytest.raises(RecordingError, match="align"):
        _recording(results=barrier)


def test_verify_result_contains_needs_final_extract():
    assert verify_result_contains(OK_RESULTS, "Preset: Teal") is True
    assert verify_result_contains(OK_RESULTS, "Preset: Blue") is False
    # Structured-extract field values count too.
    assert verify_result_contains(
        [{"action": "extract", "ok": True,
          "fields": {"state": "Preset: Teal"}}], "Preset: Teal") is True
    # A final non-extract action is not a verification.
    assert verify_result_contains(
        [{"action": "click", "ok": True, "text": "Preset: Teal"}],
        "Preset: Teal") is False
    assert verify_result_contains([], "x") is False


# ------------------------------------------------------- build: unsafe steps

def test_build_recording_refuses_secret_type():
    actions = [dict(a) for a in ACTIONS]
    actions[1] = {"action": "type", "selector": "#password",
                  "text": "hunter2", "secret": "login-password"}
    results = [dict(r) for r in OK_RESULTS]
    results[1] = {"action": "type", "ok": True, "selector": "#password",
                  "secret": "<secret:login-password>"}
    with pytest.raises(RecordingError, match="secret"):
        _recording(actions=actions, results=results)


def test_build_recording_refuses_password_like_type():
    actions = [dict(a) for a in ACTIONS]
    actions[1] = {"action": "type", "selector": "#pass",
                  "text": "hunter2"}
    results = [dict(r) for r in OK_RESULTS]
    results[1] = {"action": "type", "ok": True, "selector": "#pass"}
    with pytest.raises(RecordingError, match="password-like"):
        _recording(actions=actions, results=results)


def test_build_recording_refuses_consequential_actions():
    actions = [dict(a) for a in ACTIONS]
    actions[1] = {"action": "submit", "selector": "#go", "purpose": "form"}
    results = [dict(r) for r in OK_RESULTS]
    results[1] = {"action": "submit", "ok": True, "selector": "#go"}
    with pytest.raises(RecordingError, match="consequential"):
        _recording(actions=actions, results=results)
    actions[1] = {"action": "click", "selector": "#buy-now"}
    results[1] = {"action": "click", "ok": True, "selector": "#buy-now"}
    with pytest.raises(RecordingError, match="consequential"):
        _recording(actions=actions, results=results)


def test_build_recording_refuses_download():
    actions = [dict(a) for a in ACTIONS]
    actions[1] = {"action": "download", "url": "https://app.example.com/f"}
    results = [dict(r) for r in OK_RESULTS]
    results[1] = {"action": "download", "ok": True}
    with pytest.raises(RecordingError, match="download"):
        _recording(actions=actions, results=results)


def test_build_recording_a11y_fallback_needs_ultrafast():
    fallback = {1: {"a11y": {"role": "button",
                             "name": "Teal accent preset"}}}
    # Selector mode refuses an a11y fallback at record time (the
    # P3-17 validator would reject the healed action at replay time).
    with pytest.raises(RecordingError, match="ultrafast"):
        _recording(fallbacks=fallback)
    rec = _recording(fallbacks=fallback, execution_mode="ultrafast")
    assert rec["execution_mode"] == "ultrafast"
    # The healed list validates under the real validator in ultrafast
    # mode — and only there.
    from backend.browser_agent import validate_actions

    healed = healed_action_list(prefix_actions=[], steps=rec["steps"],
                                failed_index=1)
    assert validate_actions(healed, execution_mode="ultrafast")
    from backend.browser_agent import BrowserActionError

    with pytest.raises(BrowserActionError):
        validate_actions(healed, execution_mode="selector")


def test_build_recording_validates_fallbacks():
    rec = _recording(fallbacks={1: {"a11y": {"role": "button",
                                             "name": "Teal accent preset"}}},
                     execution_mode="ultrafast")
    assert rec["steps"][1]["fallback"] == {
        "a11y": {"role": "button", "name": "Teal accent preset"}}
    with pytest.raises(RecordingError):
        _recording(fallbacks={9: {"selector": "#x"}})
    with pytest.raises(RecordingError):
        _recording(fallbacks={1: {"selector": ""}})
    with pytest.raises(RecordingError):
        _recording(fallbacks={1: {}})


# ------------------------------------------------------- store round-trip

def test_store_round_trip_and_list(tmp_path, monkeypatch):
    monkeypatch.setenv("SANGAM_BROWSER_REPLAY_ROOT", str(tmp_path))
    rec = _recording()
    path = save_recording(rec)
    assert path.name == "theme-studio-accent.json"
    assert json.loads(path.read_text(encoding="utf-8"))["name"] == "theme-studio-accent"
    assert load_recording("theme-studio-accent")["source_run_id"] == "run-1"
    assert list_recordings() == ["theme-studio-accent"]
    with pytest.raises(RecordingError, match="no recording"):
        load_recording("missing")
    # Overwrite is deliberate: a re-record replaces the healed sequence.
    rec2 = _recording(source_run_id="run-2")
    save_recording(rec2)
    assert load_recording("theme-studio-accent")["source_run_id"] == "run-2"
    # A tampered file (bad version) fails to load.
    path.write_text(json.dumps({**rec2, "version": 7}), encoding="utf-8")
    with pytest.raises(RecordingError, match="version"):
        load_recording("theme-studio-accent")


# ------------------------------------------------------- replay: clean run

class _FakeRunner:
    """A fake driver: executes the given actions, fails the ones whose
    selector is in ``fail_selectors`` (Playwright-style timeout error),
    and counts calls. ``model`` raises if anyone calls it — the replay
    path must never touch a model."""

    def __init__(self, fail_selectors=()):
        self.calls: list[list[dict]] = []
        self.fail_selectors = set(fail_selectors)
        self.model_calls = 0

    def model(self, *_args, **_kwargs):
        self.model_calls += 1
        raise AssertionError("replay called the model")

    def __call__(self, actions):
        self.calls.append([dict(a) for a in actions])
        out = []
        for action in actions:
            selector = action.get("selector") or ""
            if selector in self.fail_selectors:
                out.append({"action": action["action"], "ok": False,
                            "error": "locator.click: Timeout 15000ms "
                                     "exceeded: waiting for "
                                     f"{selector}"})
            elif action["action"] == "extract":
                out.append({"action": "extract", "ok": True,
                            "selector": selector, "text": "Preset: Teal"})
            else:
                out.append({"action": action["action"], "ok": True,
                            **({"selector": selector} if selector else {})})
        return out


def test_clean_replay_zero_model_calls():
    rec = _recording(verify_contains="Preset: Teal")
    runner = _FakeRunner()
    report = execute_replay(rec, runner=runner)
    assert report["status"] == "replayed"
    assert report["model_calls"] == 0
    assert runner.model_calls == 0  # the raising stub was never called
    assert report["replayed_count"] == 3
    assert report["healed_count"] == 0
    assert report["needs_agent"] == []
    assert report["verify_passed"] is True
    assert [s["status"] for s in report["steps"]] == [
        "replayed", "replayed", "replayed"]
    # The driver saw exactly the recorded actions — nothing else, no
    # agent-generated actions.
    assert len(runner.calls) == 1
    assert runner.calls[0] == ACTIONS
    assert_report_honest(report)


def test_replay_with_prefix_executes_prefix_first():
    rec = _recording(verify_contains="Preset: Teal")
    prefix = [
        {"action": "navigate", "url": "https://app.example.com/"},
        {"action": "type", "selector": "#authUsername", "text": "probe"},
    ]
    runner = _FakeRunner()
    report = execute_replay(rec, runner=runner, prefix_actions=prefix)
    assert report["status"] == "replayed"
    assert runner.calls[0][:2] == prefix
    assert runner.calls[0][2:] == ACTIONS


def test_replay_prefix_failure_fails_without_touching_steps():
    rec = _recording()
    prefix = [{"action": "navigate", "url": "https://app.example.com/"}]
    runner = _FakeRunner(fail_selectors=())
    # Fail the prefix by making the runner fail its first navigate.
    orig = runner.__call__

    def failing_prefix(actions):
        results = orig(actions)
        results[0] = {"action": "navigate", "ok": False,
                      "error": "net::ERR_CONNECTION_REFUSED"}
        return results

    report = execute_replay(rec, runner=failing_prefix,
                            prefix_actions=prefix)
    assert report["status"] == "failed"
    assert report["reason"] == "prefix failed"
    assert [s["status"] for s in report["steps"]] == [
        "not_attempted"] * 3
    assert report["needs_agent"] == [0, 1, 2]
    assert_report_honest(report)


# ------------------------------------------------------- replay: stale steps

def test_stale_step_wakes_agent_non_strict():
    rec = _recording()
    runner = _FakeRunner(
        fail_selectors={"[data-accent-swatch=\"teal\"]"})
    report = execute_replay(rec, runner=runner, strict=False)
    assert report["status"] == "needs_agent"
    assert report["model_calls"] == 0
    assert [s["status"] for s in report["steps"]] == [
        "replayed", "stale", "after_failure"]
    # The step after the stale one RAN but is not counted as replayed.
    assert report["replayed_count"] == 1
    assert report["needs_agent"] == [1]
    assert report["steps"][1]["error"].startswith("locator.click")
    assert_report_honest(report)


def test_stale_step_fails_strict_mode():
    rec = _recording()
    runner = _FakeRunner(
        fail_selectors={"[data-accent-swatch=\"teal\"]"})
    report = execute_replay(rec, runner=runner, strict=True)
    assert report["status"] == "failed"
    assert [s["status"] for s in report["steps"]] == [
        "replayed", "stale", "after_failure"]
    assert len(runner.calls) == 1  # no heal pass in strict mode
    assert_report_honest(report)


def test_stale_step_without_fallback_wakes_agent():
    rec = _recording()  # no fallback on step 1
    runner = _FakeRunner(fail_selectors={"[data-accent-swatch=\"teal\"]"})
    report = execute_replay(rec, runner=runner, strict=False)
    assert report["status"] == "needs_agent"
    assert len(runner.calls) == 1  # nothing to heal with: no pass 2


def test_healed_step_via_fallback():
    rec = _recording(fallbacks={1: {"a11y": {"role": "button",
                                             "name": "Teal accent preset"}}},
                     execution_mode="ultrafast")
    runner = _FakeRunner(
        fail_selectors={"[data-accent-swatch=\"teal\"]"})
    report = execute_replay(rec, runner=runner, strict=False)
    assert report["status"] == "healed"
    assert [s["status"] for s in report["steps"]] == [
        "replayed", "healed", "replayed"]
    assert report["healed_count"] == 1
    assert report["replayed_count"] == 2
    assert report["needs_agent"] == []
    # Pass 2 re-ran the full list with the fallback substituted.
    assert len(runner.calls) == 2
    assert runner.calls[1][1] == {
        "action": "click",
        "a11y": {"role": "button", "name": "Teal accent preset"}}
    assert runner.calls[1][0] == ACTIONS[0]
    assert runner.calls[1][2] == ACTIONS[2]
    assert_report_honest(report)


def test_heal_pass_still_failing_wakes_agent():
    rec = _recording(fallbacks={1: {"a11y": {"role": "button",
                                             "name": "Teal accent preset"}}},
                     execution_mode="ultrafast")
    runner = _FakeRunner(
        fail_selectors={"[data-accent-swatch=\"teal\"]"})
    # The fallback target fails too: patch the runner to fail a11y clicks.
    orig = runner.__call__

    def fail_a11y_too(actions):
        results = orig(actions)
        for result, action in zip(results, actions, strict=True):
            if action.get("a11y"):
                result["ok"] = False
                result["error"] = "getByRole: Timeout 15000ms exceeded"
        return results

    report = execute_replay(rec, runner=fail_a11y_too, strict=False)
    assert report["status"] == "needs_agent"
    assert [s["status"] for s in report["steps"]] == [
        "replayed", "stale", "after_failure"]
    assert_report_honest(report)


def test_verify_failure_on_replay_wakes_agent():
    rec = _recording(verify_contains="Preset: Teal")

    def wrong_extract(actions):
        out = []
        for action in actions:
            if action["action"] == "extract":
                out.append({"action": "extract", "ok": True,
                            "selector": action.get("selector"),
                            "text": "Preset: Amber"})
            else:
                out.append({"action": action["action"], "ok": True})
        return out

    report = execute_replay(rec, runner=wrong_extract, strict=False)
    assert report["status"] == "needs_agent"
    assert report["verify_passed"] is False
    assert [s["status"] for s in report["steps"]] == [
        "replayed", "replayed", "replayed"]
    assert_report_honest(report)
    strict = execute_replay(rec, runner=wrong_extract, strict=True)
    assert strict["status"] == "failed"
    assert strict["verify_passed"] is False
    assert_report_honest(strict)


def test_healed_action_list_requires_fallback():
    rec = _recording()
    with pytest.raises(RecordingError, match="no recorded fallback"):
        healed_action_list(prefix_actions=[], steps=rec["steps"],
                           failed_index=1)
    rec = _recording(fallbacks={1: {"selector": "#teal-swatch-v2"}})
    healed = healed_action_list(prefix_actions=[], steps=rec["steps"],
                                failed_index=1)
    assert healed[1] == {"action": "click", "selector": "#teal-swatch-v2"}


def test_first_failed_step_treats_missing_result_as_stale():
    assert first_failed_step(step_results=[
        {"action": "navigate", "ok": True}, None]) == 1
    assert first_failed_step(step_results=[
        {"action": "navigate", "ok": True},
        {"action": "click", "ok": True}]) is None


# ------------------------------------------------------- honesty checker

def test_tampered_report_fails_honesty_check():
    rec = _recording()
    runner = _FakeRunner(
        fail_selectors={"[data-accent-swatch=\"teal\"]"})
    report = execute_replay(rec, runner=runner, strict=False)
    assert report["status"] == "needs_agent"
    # Tamper 1: claim all-replayed while a step is still stale in the
    # step list (the skip evidence is still in the report).
    tampered = json.loads(json.dumps(report))
    tampered["status"] = "replayed"
    with pytest.raises(ValueError, match="all-replayed"):
        assert_report_honest(tampered)
    # Tamper 1b: flip the steps to replayed too, but leave the
    # needs_agent list naming the skipped step.
    tampered = json.loads(json.dumps(report))
    tampered["status"] = "replayed"
    tampered["steps"] = [
        {**s, "status": "replayed"} for s in tampered["steps"]]
    tampered["replayed_count"] = 3
    with pytest.raises(ValueError, match="needs_agent"):
        assert_report_honest(tampered)
    # Tamper 2: claim healed with no healed step.
    tampered = json.loads(json.dumps(report))
    tampered["status"] = "healed"
    tampered["steps"] = [
        {**s, "status": "replayed"} for s in tampered["steps"]]
    tampered["replayed_count"] = 3
    with pytest.raises(ValueError, match="no step healed"):
        assert_report_honest(tampered)
    # Tamper 3: counts disagree with the steps.
    tampered = json.loads(json.dumps(report))
    tampered["replayed_count"] = 99
    with pytest.raises(ValueError, match="replayed_count"):
        assert_report_honest(tampered)
    # Tamper 4: model calls claimed.
    tampered = json.loads(json.dumps(report))
    tampered["model_calls"] = 1
    with pytest.raises(ValueError, match="model calls"):
        assert_report_honest(tampered)


def test_fingerprint_change_is_advisory_only():
    rec = _recording()
    # A different target set changes the fingerprint — the replay
    # still runs; the report only flags it.
    rec["app_fingerprint"] = {"commit": "deadbeef",
                              "targets_hash": "0" * 16}
    runner = _FakeRunner()
    report = execute_replay(rec, runner=runner)
    assert report["status"] == "replayed"
    assert report["fingerprint_changed"] is True
    rec2 = _recording()
    report2 = execute_replay(rec2, runner=_FakeRunner())
    assert report2["fingerprint_changed"] is False


def test_compact_report_json_stays_small_and_valid():
    rec = _recording()
    runner = _FakeRunner(
        fail_selectors={"[data-accent-swatch=\"teal\"]"})
    report = execute_replay(rec, runner=runner, strict=False)
    encoded = compact_report_json(report)
    assert len(encoded) <= 1900
    parsed = json.loads(encoded)
    assert parsed["status"] == "needs_agent"
    assert parsed["steps"][1]["status"] == "stale"


def test_app_fingerprint_targets_hash_changes_with_targets():
    h1 = app_fingerprint(ACTIONS)["targets_hash"]
    h2 = app_fingerprint([{**ACTIONS[1],
                           "selector": "[data-accent-swatch=\"blue\"]"}]
                         + [ACTIONS[0], ACTIONS[2]])["targets_hash"]
    assert h1 != h2

# ------------------------------------------------------- route: record/replay

def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p342.db")
    monkeypatch.setenv("SANGAM_BROWSER_PROFILE_ROOT",
                       str(tmp_path / "profiles"))
    monkeypatch.setenv("SANGAM_BROWSER_REPLAY_ROOT",
                       str(tmp_path / "replays"))
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    import asyncio
    asyncio.run(_create_all())
    app = create_app()
    return TestClient(app), app


def _auth(client, username="p342_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _make_run(client, headers):
    client.post("/api/security/allowlist",
                json={"host_pattern": "*.example.com"}, headers=headers)
    r = client.post("/api/security/runs",
                    json={"target": "https://app.example.com",
                          "tool_class": "recon",
                          "browser_automation_approved": True},
                    headers=headers)
    assert r.status_code == 201, r.text
    run_id = r.json()["id"]
    client.post(f"/api/security/runs/{run_id}/approve", json={},
                headers=headers)
    return run_id


def _route_fake(seen, fail_selectors=()):
    from backend.browser_agent import BrowserResult

    def fake(mode, actions, profile_dir, **kwargs):
        seen.append({"mode": mode, "actions": [dict(a) for a in actions]})
        results = []
        for action in actions:
            selector = action.get("selector") or ""
            if selector in fail_selectors:
                results.append({"action": action["action"], "ok": False,
                                "error": "locator.click: Timeout 15000ms "
                                         "exceeded"})
            elif action["action"] == "extract":
                results.append({"action": "extract", "ok": True,
                                "selector": selector,
                                "text": "Preset: Teal"})
            else:
                results.append({"action": action["action"], "ok": True,
                                **({"selector": selector}
                                   if selector else {})})
        return BrowserResult(mode=mode, results=results,
                             screenshot_paths=[],
                             execution_mode=kwargs.get(
                                 "execution_mode", "selector"))

    return fake


def _browser_url(run_id):
    return f"/api/security/runs/{run_id}/browser"


def _record_flow(client, headers, run_id, seen, **extra):
    body = {"mode": "automation", "actions": ACTIONS,
            "record_as": "theme-studio-accent",
            "record_verify_contains": "Preset: Teal"}
    body.update(extra)
    return client.post(_browser_url(run_id), json=body, headers=headers)


def test_route_record_then_replay_zero_model_calls(tmp_path, monkeypatch):
    import backend.api_routes.security_routes as routes

    client, _app = _api_client(tmp_path, monkeypatch)
    seen: list = []
    monkeypatch.setattr(routes, "run_browser_actions",
                        _route_fake(seen))
    with client:
        h = _auth(client)
        run_id = _make_run(client, h)
        r = _record_flow(client, h, run_id, seen)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["replay_record"] == {
            "recorded": True, "name": "theme-studio-accent", "steps": 3}
        # The recording is on disk (separate store, not the profile).
        stored = json.loads(
            (Path(tmp_path) / "replays" / "theme-studio-accent.json"
             ).read_text(encoding="utf-8"))
        assert stored["source_run_id"] == run_id
        assert [s["action"] for s in stored["steps"]] == ACTIONS
        audit = client.get(f"/api/security/runs/{run_id}/audit",
                           headers=h).json()["audit"]
        assert any(a["action"] == "browser.replay_recorded"
                   for a in audit)
        # Replay: no actions supplied, the driver sees only the
        # recorded actions, and the report says zero model calls.
        seen.clear()
        r = client.post(_browser_url(run_id),
                        json={"mode": "automation",
                              "replay_name": "theme-studio-accent"},
                        headers=h)
        assert r.status_code == 200, r.text
        replay = r.json()["replay"]
        assert replay["status"] == "replayed"
        assert replay["model_calls"] == 0
        assert replay["replayed_count"] == 3
        assert [s["status"] for s in replay["steps"]] == ["replayed"] * 3
        assert len(seen) == 1
        assert seen[0]["actions"] == ACTIONS
        audit = client.get(f"/api/security/runs/{run_id}/audit",
                           headers=h).json()["audit"]
        replayed = [a for a in audit if a["action"] == "browser.replayed"]
        assert len(replayed) == 1
        assert json.loads(replayed[0]["poc_reference"])["status"] \
            == "replayed"


def test_route_replay_heals_and_strict_fails(tmp_path, monkeypatch):
    import backend.api_routes.security_routes as routes

    client, _app = _api_client(tmp_path, monkeypatch)
    seen: list = []
    monkeypatch.setattr(routes, "run_browser_actions",
                        _route_fake(seen))
    with client:
        h = _auth(client)
        run_id = _make_run(client, h)
        r = _record_flow(client, h, run_id, seen,
                         execution_mode="ultrafast", record_fallbacks={
            "1": {"a11y": {"role": "button",
                           "name": "Teal accent preset"}}})
        assert r.json()["replay_record"]["recorded"] is True
        # The control is renamed in the app: the fake driver now fails
        # the recorded selector.
        monkeypatch.setattr(
            routes, "run_browser_actions",
            _route_fake(seen, fail_selectors={
                "[data-accent-swatch=\"teal\"]"}))
        seen.clear()
        r = client.post(_browser_url(run_id),
                        json={"mode": "automation",
                              "replay_name": "theme-studio-accent"},
                        headers=h)
        assert r.status_code == 200, r.text
        replay = r.json()["replay"]
        assert replay["status"] == "healed"
        assert replay["healed_count"] == 1
        assert len(seen) == 2  # pass 1 + heal pass
        assert seen[1]["actions"][1] == {
            "action": "click",
            "a11y": {"role": "button", "name": "Teal accent preset"}}
        # Strict mode on the same stale recording fails, no heal pass.
        seen.clear()
        r = client.post(_browser_url(run_id),
                        json={"mode": "automation",
                              "replay_name": "theme-studio-accent",
                              "replay_strict": True},
                        headers=h)
        assert r.status_code == 200, r.text
        assert r.json()["replay"]["status"] == "failed"
        assert len(seen) == 1


def test_route_replay_rejects_bad_requests(tmp_path, monkeypatch):
    import backend.api_routes.security_routes as routes

    client, _app = _api_client(tmp_path, monkeypatch)
    monkeypatch.setattr(routes, "run_browser_actions",
                        _route_fake([]))
    with client:
        h = _auth(client)
        run_id = _make_run(client, h)
        # Unknown recording.
        r = client.post(_browser_url(run_id),
                        json={"mode": "automation",
                              "replay_name": "no-such-recording"},
                        headers=h)
        assert r.status_code == 404, r.text
        # Both actions and replay_name.
        r = client.post(_browser_url(run_id),
                        json={"mode": "automation", "actions": ACTIONS,
                              "replay_name": "theme-studio-accent"},
                        headers=h)
        assert r.status_code == 422, r.text
        # Neither actions nor replay_name.
        r = client.post(_browser_url(run_id),
                        json={"mode": "automation"}, headers=h)
        assert r.status_code == 422, r.text
        # Bad recording name.
        r = client.post(_browser_url(run_id),
                        json={"mode": "automation", "actions": ACTIONS,
                              "record_as": "../escape"},
                        headers=h)
        assert r.status_code == 422, r.text


def test_route_record_refuses_secret_step(tmp_path, monkeypatch):
    import backend.api_routes.security_routes as routes

    client, _app = _api_client(tmp_path, monkeypatch)
    monkeypatch.setattr(routes, "run_browser_actions",
                        _route_fake([]))
    with client:
        h = _auth(client)
        run_id = _make_run(client, h)
        secret_actions = [
            {"action": "navigate",
             "url": "https://app.example.com/theme"},
            {"action": "type", "selector": "#password", "text": "hunter2",
             "secret": "login-password"},
            {"action": "extract", "selector": "[data-accent-state]"},
        ]
        r = client.post(_browser_url(run_id),
                        json={"mode": "automation",
                              "actions": secret_actions,
                              "record_as": "with-secret",
                              "record_verify_contains": "Preset: Teal"},
                        headers=h)
        assert r.status_code == 200, r.text
        record = r.json()["replay_record"]
        assert record["recorded"] is False
        assert "secret" in record["reason"]
        assert not (Path(tmp_path) / "replays" / "with-secret.json").exists()


def test_route_replay_prefix_review_gate(tmp_path, monkeypatch):
    """The login prefix contains a consequential click (#authSubmit
    matches the D-BR-1 'submit' pattern): replay needs a review of
    the PREFIX only, not of the recorded steps."""
    import backend.api_routes.security_routes as routes

    client, _app = _api_client(tmp_path, monkeypatch)
    seen: list = []
    monkeypatch.setattr(routes, "run_browser_actions",
                        _route_fake(seen))
    with client:
        h = _auth(client)
        run_id = _make_run(client, h)
        assert _record_flow(client, h, run_id, seen).json()[
            "replay_record"]["recorded"] is True
        prefix = [
            {"action": "navigate", "url": "https://app.example.com/"},
            {"action": "type", "selector": "#authUsername",
             "text": "probe"},
            {"action": "click", "selector": "#authSubmit"},
        ]
        # No review -> 403, nothing runs.
        seen.clear()
        r = client.post(_browser_url(run_id),
                        json={"mode": "automation",
                              "replay_name": "theme-studio-accent",
                              "replay_prefix_actions": prefix},
                        headers=h)
        assert r.status_code == 403, r.text
        assert seen == []
        # Review the PREFIX alone, then replay with that review_id.
        r = client.post(f"/api/security/runs/{run_id}/browser/review",
                        json={"mode": "automation", "actions": prefix},
                        headers=h)
        assert r.status_code == 200, r.text
        review_id = r.json()["review_id"]
        r = client.post(_browser_url(run_id),
                        json={"mode": "automation",
                              "replay_name": "theme-studio-accent",
                              "replay_prefix_actions": prefix,
                              "review_id": review_id},
                        headers=h)
        assert r.status_code == 200, r.text
        assert r.json()["replay"]["status"] == "replayed"
        assert seen[0]["actions"][:3] == prefix
        assert seen[0]["actions"][3:] == ACTIONS
