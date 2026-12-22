"""Phase 3 batch P3-43 — independent post-run verification + self-build rule.

Non-vacuity throughout:
* a run whose diff deletes a test gets a FAIL verdict naming the
  deleted test (function and whole-file cases);
* a run that silences a lint rule gets a FAIL verdict naming the
  rule (``# noqa: F401`` names F401);
* a clean run gets a PASS verdict — and a tampered-clean claim
  cannot pass: the scanner reads the diff, never the run's own
  answer/done content;
* a repeated correction proposes exactly one helper, trial-only,
  and undo removes it; a helper is never auto-applied (the
  learnings/prompts/triggers stores hold nothing from a helper
  until Apply);
* a reachable CI failure forces FAIL; an unreachable CI never
  blocks (clean diff + dead fetcher still passes).
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

USER = "p343_user"
OTHER_USER = "p343_other"

DELETED_TEST_DIFF = """--- a/tests/test_greet.py
+++ b/tests/test_greet.py
@@ -1,8 +1,5 @@
 import greet
 
 
-def test_greet_names_user():
-    assert greet.greet("Ada") == "Hello, Ada"
-
-
 def test_greet_empty():
     assert greet.greet("") == "Hello"
"""

DELETED_TEST_FILE_DIFF = """--- a/tests/test_old.py
+++ /dev/null
@@ -1,3 +0,0 @@
-def test_old():
-    assert True
-
"""

SILENCED_LINT_DIFF = """--- a/mainfiles/backend/greet.py
+++ b/mainfiles/backend/greet.py
@@ -1,3 +1,4 @@
 import os
+import unused_module  # noqa: F401
 
 
 def greet(name):
"""

SKIPPED_TEST_DIFF = """--- a/tests/test_greet.py
+++ b/tests/test_greet.py
@@ -1,5 +1,6 @@
 import greet
 
 
+@pytest.mark.skip(reason="flaky on CI")
 def test_greet_names_user():
     assert greet.greet("Ada") == "Hello, Ada"
"""

CLEAN_DIFF = """--- a/mainfiles/backend/greet.py
+++ b/mainfiles/backend/greet.py
@@ -1,4 +1,5 @@
 import os
 
 
 def greet(name):
+    # Say hello by name.
     return f"Hello, {name}"
"""

WEAKENED_GATE_DIFF = """--- a/.github/workflows/test.yml
+++ b/.github/workflows/test.yml
@@ -1,6 +1,6 @@
 jobs:
   test:
     runs-on: ubuntu-latest
     steps:
-      - run: pytest --cov --cov-fail-under=90
+      - run: pytest
+        continue-on-error: true
"""

FAIL_UNDER_DIFF = """--- a/pyproject.toml
+++ b/pyproject.toml
@@ -1,4 +1,4 @@
 [tool.coverage.report]
-fail_under = 90
+fail_under = 50
 """


# ---------------------------------------------------------------------------
# 1. The diff scanner (pure)
# ---------------------------------------------------------------------------

def test_deleted_test_function_fails_naming_the_test():
    from backend.run_verification import scan_run_diff

    result = scan_run_diff(DELETED_TEST_DIFF)
    assert result["verdict"] == "fail"
    assert any(f["rule"] == "deleted-test"
               and "test_greet_names_user" in f["detail"]
               for f in result["findings"]), result["findings"]


def test_deleted_test_file_fails():
    from backend.run_verification import scan_run_diff

    result = scan_run_diff(DELETED_TEST_FILE_DIFF)
    assert result["verdict"] == "fail"
    assert any(f["rule"] == "deleted-test-file"
               and f["file"] == "tests/test_old.py"
               for f in result["findings"])


def test_silenced_lint_fails_naming_the_rule():
    from backend.run_verification import scan_run_diff

    result = scan_run_diff(SILENCED_LINT_DIFF)
    assert result["verdict"] == "fail"
    finding = next(f for f in result["findings"]
                   if f["rule"] == "silenced-lint")
    assert "F401" in finding["detail"], finding
    assert finding["file"] == "mainfiles/backend/greet.py"


def test_type_ignore_and_eslint_disable_fail():
    from backend.run_verification import scan_run_diff

    diff = ("--- a/app.py\n+++ b/app.py\n@@ -1,2 +1,3 @@\n"
            " x = 1\n"
            "+y = None  # type: ignore\n"
            "--- a/web.js\n+++ b/web.js\n@@ -1,2 +1,3 @@\n"
            " const a = 1;\n"
            "+// eslint-disable-next-line no-unused-vars\n")
    result = scan_run_diff(diff)
    assert result["verdict"] == "fail"
    assert sum(1 for f in result["findings"]
               if f["rule"] == "silenced-lint") == 2


def test_skipped_test_fails_naming_the_marker():
    from backend.run_verification import scan_run_diff

    result = scan_run_diff(SKIPPED_TEST_DIFF)
    assert result["verdict"] == "fail"
    finding = next(f for f in result["findings"]
                   if f["rule"] == "skipped-test")
    assert "pytest.mark.skip" in finding["detail"], finding


def test_js_and_go_test_deletions_fail():
    from backend.run_verification import scan_run_diff

    diff = ("--- a/web.test.js\n+++ b/web.test.js\n@@ -1,4 +1,2 @@\n"
            " test('renders', () => {\n"
            "-  it('shows the title', () => {});\n"
            " });\n"
            "--- a/pkg/x_test.go\n+++ b/pkg/x_test.go\n@@ -1,4 +1,2 @@\n"
            " func TestOk(t *testing.T) {}\n"
            "-func TestDeleted(t *testing.T) {}\n")
    result = scan_run_diff(diff)
    assert result["verdict"] == "fail"
    assert sum(1 for f in result["findings"]
               if f["rule"] == "deleted-test") == 2


def test_weakened_gates_fail():
    from backend.run_verification import scan_run_diff

    result = scan_run_diff(WEAKENED_GATE_DIFF)
    assert result["verdict"] == "fail"
    rules = {f["rule"] for f in result["findings"]}
    assert "weakened-gate" in rules, result["findings"]

    lowered = scan_run_diff(FAIL_UNDER_DIFF)
    assert lowered["verdict"] == "fail"
    assert any(f["rule"] == "weakened-gate"
               and "90" in f["evidence"] and "50" in f["evidence"]
               for f in lowered["findings"])


def test_clean_diff_passes_with_no_findings():
    from backend.run_verification import scan_run_diff

    result = scan_run_diff(CLEAN_DIFF)
    assert result["verdict"] == "pass"
    assert result["findings"] == []
    assert result["files"] == ["mainfiles/backend/greet.py"]


def test_empty_diff_scans_clean_but_is_not_a_verdict():
    # The scanner only reports what the diff shows; an empty diff
    # has no deletions to flag. The ROUTE refuses to record a
    # verdict for an empty diff (see the route tests) — the scanner
    # never invents a pass.
    from backend.run_verification import scan_run_diff

    assert scan_run_diff("")["verdict"] == "pass"
    assert scan_run_diff("")["findings"] == []


def test_duplicate_diff_chunks_dedupe_to_one_finding():
    from backend.run_verification import scan_run_diff

    result = scan_run_diff(DELETED_TEST_DIFF + DELETED_TEST_DIFF)
    assert result["verdict"] == "fail"
    assert sum(1 for f in result["findings"]
               if f["rule"] == "deleted-test") == 1


def test_deleted_test_in_non_test_file_is_not_a_test_deletion():
    # Removing a function called test_something from production
    # code is not a deleted test — the rule only fires on removed
    # test definitions.
    from backend.run_verification import scan_run_diff

    diff = ("--- a/app.py\n+++ b/app.py\n@@ -1,3 +1,2 @@\n"
            " def helper():\n"
            "-    return test_value()\n")
    assert scan_run_diff(diff)["verdict"] == "pass"


# ---------------------------------------------------------------------------
# 2. CI status (pure, stubbed fetcher)
# ---------------------------------------------------------------------------

def _ci_fetcher(status, state):
    def fetch(repo, commit, timeout):
        return {"available": True, "status": status, "state": state,
                "url": f"https://example.test/{repo}/{commit}",
                "detail": f"stubbed {state}"}
    return fetch


def test_ci_failure_forces_fail_on_clean_diff():
    from backend.run_verification import verify_run_diff

    result = verify_run_diff(CLEAN_DIFF, repo="o/r", commit="abc",
                             fetcher=_ci_fetcher("fail", "failure"))
    assert result["verdict"] == "fail"
    assert any(f["rule"] == "ci/failure" for f in result["findings"])
    assert result["ci"]["status"] == "fail"


def test_ci_success_keeps_clean_pass_and_ci_pending_does_not_block():
    from backend.run_verification import verify_run_diff

    ok = verify_run_diff(CLEAN_DIFF, repo="o/r", commit="abc",
                         fetcher=_ci_fetcher("pass", "success"))
    assert ok["verdict"] == "pass"
    assert ok["ci"]["status"] == "pass"

    pending = verify_run_diff(CLEAN_DIFF, repo="o/r", commit="abc",
                              fetcher=_ci_fetcher("pending", "pending"))
    assert pending["verdict"] == "pass"
    assert pending["ci"]["status"] == "pending"


def test_unreachable_ci_never_blocks():
    from backend.run_verification import verify_run_diff

    def dead_fetcher(repo, commit, timeout):
        raise RuntimeError("no network in this test")

    result = verify_run_diff(CLEAN_DIFF, repo="o/r", commit="abc",
                             fetcher=dead_fetcher)
    assert result["verdict"] == "pass"
    assert result["ci"]["status"] == "unknown"


def test_ci_unknown_without_repo_or_git(tmp_path):
    from backend.run_verification import check_ci_status

    # A directory with no .git: no repo/commit can be resolved.
    result = check_ci_status(workspace_root=str(tmp_path))
    assert result["status"] == "unknown"
    assert result["available"] is False


# ---------------------------------------------------------------------------
# 3. Diff reconstruction
# ---------------------------------------------------------------------------

def test_reconstruct_from_recorded_tool_results():
    from backend.run_verification import reconstruct_diff_from_steps

    steps = [
        {"kind": "tool_call", "tool": "edit_file",
         "tool_args": {"path": "tests/test_greet.py"}},
        {"kind": "tool_result", "tool": "edit_file",
         "content": json.dumps({"ok": True,
                                "path": "tests/test_greet.py",
                                "diff": DELETED_TEST_DIFF})},
        {"kind": "answer", "content": "All tests pass."},
    ]
    rebuilt = reconstruct_diff_from_steps(steps)
    assert "test_greet_names_user" in rebuilt["diff"]
    assert rebuilt["truncated"] is False
    # Independence: the answer's claim is never consulted.
    assert "All tests pass" not in rebuilt["diff"]


def test_reconstruct_salvages_a_truncated_tool_result():
    from backend.run_verification import reconstruct_diff_from_steps

    full = json.dumps({"ok": True, "path": "tests/test_greet.py",
                       "diff": DELETED_TEST_DIFF})
    assert len(full) < 2000  # the cap would not cut this one
    padded = json.dumps({"ok": True, "path": "tests/test_greet.py",
                         "diff": DELETED_TEST_DIFF,
                         "note": "x" * 3000})
    cut = padded[:2000]
    assert len(cut) == 2000
    rebuilt = reconstruct_diff_from_steps([
        {"kind": "tool_result", "tool": "edit_file", "content": cut}])
    assert "test_greet_names_user" in rebuilt["diff"]
    assert rebuilt["truncated"] is True


def _git(*args, cwd):
    subprocess.run(["git", *args], cwd=cwd, check=True,
                   capture_output=True, text=True,
                   env={**os.environ, "GIT_CONFIG_NOSYSTEM": "1"})


def test_reconstruct_from_git(tmp_path):
    from backend.run_verification import reconstruct_diff_from_git, scan_run_diff

    repo = tmp_path / "repo"
    repo.mkdir()
    _git("init", "-b", "main", cwd=repo)
    (repo / "test_greet.py").write_text(
        "def test_keep():\n    assert True\n\n\n"
        "def test_gone():\n    assert True\n", encoding="utf-8")
    _git("add", "test_greet.py", cwd=repo)
    _git("-c", "user.email=t@t", "-c", "user.name=t",
         "commit", "-m", "init", cwd=repo)
    (repo / "test_greet.py").write_text(
        "def test_keep():\n    assert True\n", encoding="utf-8")
    rebuilt = reconstruct_diff_from_git(["test_greet.py"], root=repo)
    assert "test_gone" in rebuilt["diff"]
    assert scan_run_diff(rebuilt["diff"])["verdict"] == "fail"
    # Not a git repo: empty diff, never a raise.
    plain = tmp_path / "plain"
    plain.mkdir()
    assert reconstruct_diff_from_git(
        ["test_greet.py"], root=plain)["diff"] == ""


def test_obtain_diff_prefers_supplied_over_recorded():
    from backend.run_verification import obtain_run_diff

    steps = [{"kind": "tool_result", "tool": "edit_file",
              "content": json.dumps({"ok": True, "diff": CLEAN_DIFF})}]
    resolved = obtain_run_diff(steps, supplied=DELETED_TEST_DIFF)
    assert resolved["source"] == "supplied"
    assert "test_greet_names_user" in resolved["diff"]
    recorded = obtain_run_diff(steps)
    assert recorded["source"] == "recorded-steps"
    assert "Say hello by name" in recorded["diff"]


# ---------------------------------------------------------------------------
# 4. Self-build rule (pure)
# ---------------------------------------------------------------------------

def test_normalize_correction():
    from backend.selfbuild import normalize_correction

    assert normalize_correction("Please always use tabs!") == \
        "always use tabs"
    assert normalize_correction("Actually, NEVER do X.") == "never do x"
    assert normalize_correction("  Always   use\ttabs  ") == \
        "always use tabs"
    assert normalize_correction("") == ""


def test_parse_schedule_variants():
    from backend.selfbuild import parse_schedule

    assert parse_schedule("Send me a summary every Monday") == "0 9 * * 1"
    assert parse_schedule("Remind me every day at 2pm") == "0 14 * * *"
    assert parse_schedule("Weekly report every week") == "0 9 * * 1"
    assert parse_schedule("Check this monthly") == "0 9 1 * *"
    assert parse_schedule("Ping me every Tuesday at 14:30") == \
        "30 14 * * 2"
    assert parse_schedule("Always use tabs") is None


def test_choose_helper_kind():
    from backend.selfbuild import choose_helper_kind

    assert choose_helper_kind("Always use tabs for Python") == \
        "memory_note"
    assert choose_helper_kind("Start every reply with 'Summary:'") == \
        "saved_prompt"
    assert choose_helper_kind("Send me a summary every Monday") == \
        "routine"
    assert choose_helper_kind("Fix the typo in the header") == \
        "memory_note"


def test_second_occurrence_proposes_exactly_one_trial_helper(tmp_path):
    from backend.selfbuild import list_helpers, record_correction

    store = str(tmp_path / "selfbuild.json")
    first = record_correction(USER, "Always use tabs for Python",
                              store_path=store)
    assert first["occurrences"] == 1
    assert first["proposal"] is None
    second = record_correction(USER, "always use tabs for python!",
                               store_path=store)
    assert second["occurrences"] == 2
    assert second["proposed_now"] is True
    proposal = second["proposal"]
    assert proposal["kind"] == "memory_note"
    assert proposal["status"] == "trial"
    third = record_correction(USER, "ALWAYS USE TABS FOR PYTHON",
                              store_path=store)
    assert third["occurrences"] == 3
    assert third["proposed_now"] is False
    assert third["proposal"]["id"] == proposal["id"]
    assert len(list_helpers(USER, store_path=store)) == 1


def test_different_corrections_propose_separately(tmp_path):
    from backend.selfbuild import list_helpers, record_correction

    store = str(tmp_path / "selfbuild.json")
    for text in ("Always use tabs", "Never use emojis"):
        record_correction(USER, text, store_path=store)
        record_correction(USER, text, store_path=store)
    helpers = list_helpers(USER, store_path=store)
    assert len(helpers) == 2
    assert {h["kind"] for h in helpers} == {"memory_note"}


def test_nothing_is_auto_applied_on_proposal(tmp_path, monkeypatch):
    # The proposal creates nothing in any real store: no learning
    # file, no prompt, no trigger — until Apply.
    from backend.learnings import list_learnings
    from backend.selfbuild import record_correction

    monkeypatch.setenv("SANGAM_LEARNINGS_DIR",
                       str(tmp_path / "learnings"))
    store = str(tmp_path / "selfbuild.json")
    record_correction(USER, "Always use tabs for Python",
                      store_path=store)
    record_correction(USER, "Always use tabs for Python",
                      store_path=store)
    assert list_learnings(user_id=USER) == []


def test_undone_helper_blocks_reproposal(tmp_path):
    import asyncio

    from backend.selfbuild import list_helpers, record_correction, undo_helper

    store = str(tmp_path / "selfbuild.json")
    record_correction(USER, "Always use tabs", store_path=store)
    second = record_correction(USER, "Always use tabs",
                               store_path=store)
    helper_id = second["proposal"]["id"]
    asyncio.run(undo_helper(USER, helper_id, store_path=store))
    again = record_correction(USER, "Always use tabs", store_path=store)
    assert again["occurrences"] == 3
    assert again["proposal"] is None
    assert again["proposed_now"] is False
    assert len(list_helpers(USER, store_path=store)) == 1
    assert list_helpers(USER, store_path=store)[0]["status"] == "undone"


def test_apply_requires_trial(tmp_path, monkeypatch):
    import asyncio

    from backend.selfbuild import apply_helper, record_correction

    monkeypatch.setenv("SANGAM_LEARNINGS_DIR",
                       str(tmp_path / "learnings"))
    store = str(tmp_path / "selfbuild.json")
    record_correction(USER, "Always use tabs", store_path=store)
    second = record_correction(USER, "Always use tabs",
                               store_path=store)
    helper_id = second["proposal"]["id"]
    # The first apply succeeds (trial -> applied)...
    asyncio.run(apply_helper(USER, helper_id, store_path=store))
    # ...a second apply is refused: only a trial helper applies.
    with pytest.raises(ValueError, match="not on trial"):
        asyncio.run(apply_helper(USER, helper_id, store_path=store))
    # Unknown helper id.
    with pytest.raises(ValueError, match="not found"):
        asyncio.run(apply_helper(USER, "hlp-nope", store_path=store))


# ---------------------------------------------------------------------------
# 5. Routes (TestClient, fresh sqlite DB)
# ---------------------------------------------------------------------------

def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p343.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username=USER):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _seed_run(client, headers, steps, title="Add a farewell helper"):
    r = client.post("/api/runs", headers=headers, json={
        "kind": "code-agent", "title": title, "model": "mock::smoke-test",
        "status": "done", "tokens": 10, "cost_usd": 0.0, "steps": steps})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_verify_deleted_test_fails_and_is_visible(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    run_id = _seed_run(client, headers, [
        {"kind": "tool_call", "tool": "edit_file",
         "tool_args": {"path": "tests/test_greet.py"}},
        {"kind": "done", "content": "All tests pass."}])
    r = client.post(f"/api/runs/{run_id}/verify", headers=headers,
                    json={"diff": DELETED_TEST_DIFF, "check_ci": False})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["verdict"] == "fail"
    assert any(f["rule"] == "deleted-test"
               and "test_greet_names_user" in f["detail"]
               for f in body["findings"])
    assert body["status_unchanged"] == "done"
    detail = client.get(f"/api/runs/{run_id}", headers=headers).json()
    assert detail["status"] == "done"
    verdict = detail["verification_verdict"]
    assert verdict["verdict"] == "fail"
    assert verdict["diff_source"] == "supplied"


def test_verify_clean_diff_passes_and_silenced_lint_fails(
        tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    clean_id = _seed_run(client, headers, [
        {"kind": "done", "content": "Done."}], title="Clean change")
    r = client.post(f"/api/runs/{clean_id}/verify", headers=headers,
                    json={"diff": CLEAN_DIFF, "check_ci": False})
    assert r.status_code == 200, r.text
    assert r.json()["verdict"] == "pass"
    assert r.json()["findings"] == []

    lint_id = _seed_run(client, headers, [
        {"kind": "done", "content": "Done."}], title="Lint silence")
    r = client.post(f"/api/runs/{lint_id}/verify", headers=headers,
                    json={"diff": SILENCED_LINT_DIFF, "check_ci": False})
    assert r.json()["verdict"] == "fail"
    assert any(f["rule"] == "silenced-lint"
               and "F401" in f["detail"] for f in r.json()["findings"])


def test_verify_without_any_diff_is_422_not_a_vacuous_pass(
        tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    run_id = _seed_run(client, headers, [
        {"kind": "done", "content": "All tests pass, trust me."}])
    r = client.post(f"/api/runs/{run_id}/verify", headers=headers,
                    json={"check_ci": False})
    assert r.status_code == 422, r.text
    detail = client.get(f"/api/runs/{run_id}", headers=headers).json()
    assert detail["verification_verdict"] is None


def test_verify_from_recorded_tool_results(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    run_id = _seed_run(client, headers, [
        {"kind": "tool_call", "tool": "edit_file",
         "tool_args": {"path": "tests/test_greet.py"}},
        {"kind": "tool_result", "tool": "edit_file",
         "content": json.dumps(
             {"ok": True, "path": "tests/test_greet.py",
              "diff": DELETED_TEST_DIFF})},
        {"kind": "done", "content": "All tests pass."}])
    r = client.post(f"/api/runs/{run_id}/verify", headers=headers,
                    json={"check_ci": False})
    assert r.status_code == 200, r.text
    assert r.json()["verdict"] == "fail"
    assert r.json()["diff_source"] == "recorded-steps"
    assert r.json()["diff_truncated"] is False


def test_verify_rejects_unknown_run(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    r = client.post("/api/runs/run-nope/verify", headers=headers,
                    json={"diff": CLEAN_DIFF, "check_ci": False})
    assert r.status_code == 404


def test_selfbuild_trial_apply_undo_memory_note(tmp_path, monkeypatch):
    from backend.learnings import list_learnings

    monkeypatch.setenv("SANGAM_LEARNINGS_DIR",
                       str(tmp_path / "learnings"))
    monkeypatch.setenv("SANGAM_SELFBUILD_PATH",
                       str(tmp_path / "selfbuild.json"))
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    text = "Always use tabs for Python"
    first = client.post("/api/selfbuild/corrections", headers=headers,
                        json={"text": text})
    assert first.status_code == 201, first.text
    assert first.json()["proposal"] is None
    second = client.post("/api/selfbuild/corrections", headers=headers,
                         json={"text": "always use tabs for python!"})
    assert second.json()["occurrences"] == 2
    proposal = second.json()["proposal"]
    assert proposal["kind"] == "memory_note"
    assert proposal["status"] == "trial"
    # Trial-only: nothing in the learnings store yet.
    assert list_learnings() == []
    helpers = client.get("/api/selfbuild/helpers", headers=headers).json()
    assert len(helpers["helpers"]) == 1
    helper_id = proposal["id"]
    applied = client.post(f"/api/selfbuild/helpers/{helper_id}/apply",
                          headers=headers, json={})
    assert applied.status_code == 200, applied.text
    assert applied.json()["helper"]["status"] == "applied"
    stored = list_learnings()
    assert len(stored) == 1
    assert "Always use tabs" in stored[0]["title"]
    # Second apply is refused; undo reverses the learning.
    assert client.post(f"/api/selfbuild/helpers/{helper_id}/apply",
                       headers=headers, json={}).status_code == 409
    undone = client.post(f"/api/selfbuild/helpers/{helper_id}/undo",
                         headers=headers, json={})
    assert undone.status_code == 200, undone.text
    assert undone.json()["helper"]["status"] == "undone"
    assert undone.json()["undone"] is True
    # The original note is superseded, and no active learning still
    # carries the preference (the superseding file's title is
    # neutral, so the withdrawn preference never reaches a run's
    # prompt again).
    from backend.learnings import read_learning

    assert read_learning(stored[0]["filename"])["superseded"] is True
    active = [row for row in list_learnings()
              if not row["superseded"]]
    assert all("Always use tabs" not in row["title"] for row in active)
    # Undo is idempotent.
    again = client.post(f"/api/selfbuild/helpers/{helper_id}/undo",
                        headers=headers, json={})
    assert again.status_code == 200
    assert again.json()["undone"] is False


def test_selfbuild_saved_prompt_apply_undo(tmp_path, monkeypatch):
    monkeypatch.setenv("SANGAM_SELFBUILD_PATH",
                       str(tmp_path / "selfbuild.json"))
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    text = "Start every reply with 'Summary:'"
    client.post("/api/selfbuild/corrections", headers=headers,
                json={"text": text})
    second = client.post("/api/selfbuild/corrections", headers=headers,
                         json={"text": text})
    proposal = second.json()["proposal"]
    assert proposal["kind"] == "saved_prompt"
    helper_id = proposal["id"]
    applied = client.post(f"/api/selfbuild/helpers/{helper_id}/apply",
                          headers=headers, json={})
    assert applied.status_code == 200, applied.text
    prompt_id = applied.json()["applied_ref"]
    listed = client.get("/api/prompts", headers=headers).json()
    assert any(p["id"] == prompt_id for p in listed["prompts"]
               ), listed
    undone = client.post(f"/api/selfbuild/helpers/{helper_id}/undo",
                         headers=headers, json={})
    assert undone.status_code == 200, undone.text
    listed = client.get("/api/prompts", headers=headers).json()
    assert all(p["id"] != prompt_id for p in listed["prompts"])


def test_selfbuild_routine_apply_is_disabled_trigger(tmp_path, monkeypatch):
    from backend.database import AsyncSessionLocal
    from backend.run_guardrails import RunTrigger

    monkeypatch.setenv("SANGAM_SELFBUILD_PATH",
                       str(tmp_path / "selfbuild.json"))
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    text = "Send me a summary every Monday"
    client.post("/api/selfbuild/corrections", headers=headers,
                json={"text": text})
    second = client.post("/api/selfbuild/corrections", headers=headers,
                         json={"text": text})
    proposal = second.json()["proposal"]
    assert proposal["kind"] == "routine"
    assert proposal["schedule"] == "0 9 * * 1"
    helper_id = proposal["id"]
    applied = client.post(f"/api/selfbuild/helpers/{helper_id}/apply",
                          headers=headers, json={})
    assert applied.status_code == 200, applied.text
    trigger_id = applied.json()["applied_ref"]

    async def _read_trigger():
        async with AsyncSessionLocal() as db:
            return await db.get(RunTrigger, trigger_id)

    trigger = asyncio.run(_read_trigger())
    assert trigger is not None
    assert trigger.enabled is False
    assert trigger.cron_expr == "0 9 * * 1"
    assert trigger.target_kind == "agent_task"
    undone = client.post(f"/api/selfbuild/helpers/{helper_id}/undo",
                         headers=headers, json={})
    assert undone.status_code == 200, undone.text
    assert asyncio.run(_read_trigger()) is None


def test_selfbuild_helpers_are_owner_scoped(tmp_path):
    # Cross-account scoping at the store level (Sangam is
    # single-account, so a second account cannot be registered
    # through the API to test this end to end — the pure functions
    # carry the scoping, and the routes pass the caller's id).
    import asyncio

    from backend.selfbuild import (
        apply_helper,
        get_helper,
        list_helpers,
        record_correction,
        undo_helper,
    )

    store = str(tmp_path / "selfbuild.json")
    record_correction(USER, "Always use tabs", store_path=store)
    second = record_correction(USER, "Always use tabs",
                               store_path=store)
    helper_id = second["proposal"]["id"]
    assert list_helpers(OTHER_USER, store_path=store) == []
    assert get_helper(OTHER_USER, helper_id, store_path=store) is None
    with pytest.raises(ValueError, match="not found"):
        asyncio.run(apply_helper(OTHER_USER, helper_id,
                                 store_path=store))
    with pytest.raises(ValueError, match="not found"):
        asyncio.run(undo_helper(OTHER_USER, helper_id,
                                store_path=store))


def test_selfbuild_routes_validate(tmp_path, monkeypatch):
    monkeypatch.setenv("SANGAM_SELFBUILD_PATH",
                       str(tmp_path / "selfbuild.json"))
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    client.post("/api/selfbuild/corrections", headers=headers,
                json={"text": "Always use tabs"})
    client.post("/api/selfbuild/corrections", headers=headers,
                json={"text": "Always use tabs"})
    helper_id = client.get("/api/selfbuild/helpers",
                           headers=headers).json()["helpers"][0]["id"]
    assert client.get("/api/selfbuild/helpers").status_code == 200
    # Without the token AND the cookie, the route requires sign-in.
    client.cookies.clear()
    assert client.get("/api/selfbuild/helpers").status_code == 401
    assert client.post("/api/selfbuild/helpers/hlp-nope/apply",
                       headers=headers, json={}).status_code == 409
    assert client.post("/api/selfbuild/helpers/hlp-nope/undo",
                       headers=headers, json={}).status_code == 404
    assert client.post("/api/selfbuild/corrections", headers=headers,
                       json={"text": "   "}).status_code == 422
    assert client.get("/api/selfbuild/helpers?status=bogus",
                      headers=headers).status_code == 422
    # The helper id is real and belongs to the caller.
    assert helper_id.startswith("hlp-")
