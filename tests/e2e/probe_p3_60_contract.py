"""Standalone backend probe for batch P3-60 (behaviour contract).

Drives the P3-60 surfaces end to end against the REAL backend with a
fresh scratch DB and the mock provider (no live keys, no user data):

1. a code-agent run via POST /api/code-agent/run (mock provider) —
   GET /runs/{id} shows the recorded ``behaviour_contract`` step with
   its structured fields (the mock echoes the task without close-out
   sections, so the recorded contract is honestly incomplete);
2. a review run via the same route with a ``diff`` — the run record
   shows the surgical ``review`` step (reviewer "surgical") with the
   flagged untraced line;
3. a code-agent run driven directly with a scripted provider adapter
   whose final answer carries the full close-out sections — the
   recorded contract step is complete, with parsed assumptions,
   criteria, and changed-lines traceability.

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_60_contract.py
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "mainfiles"))

TMP = Path(tempfile.mkdtemp(prefix="p60-probe-"))

FULL_ANSWER = """Done. Added the timeout validation to save_user.

Assumptions:
- save_user is the only writer of the users table
- the timeout is in seconds
Success criteria:
- [Validate timeout] → verify: invalid timeouts are rejected with 400
- [Keep existing callers working] → verify: existing tests pass
Changed lines:
- backend/users.py:42 — validates the timeout before writing
"""

DIFF = """diff --git a/backend/users.py b/backend/users.py
--- a/backend/users.py
+++ b/backend/users.py
@@ -40,6 +40,8 @@ def save_user(user):
     if user is None:
         raise ValueError("user is required")
+    if timeout < 0 or timeout > 3600:
+        raise ValueError("timeout out of range")
+    print("DEBUG hello world")
     db.insert(user)
     return user
"""


def _llm_resp(text=""):
    message = SimpleNamespace(content=text, tool_calls=[])
    return SimpleNamespace(
        id="resp-1",
        model="mock::smoke-test",
        choices=[SimpleNamespace(message=message, finish_reason="stop", index=0)],
        usage=None,
    )


class _ScriptedAdapter:
    def __init__(self, text):
        self.text = text

    async def complete_with_tools(self, model_id, messages, tools):  # noqa: ARG002 — probe fake keeps the adapter signature
        return _llm_resp(text=self.text)


def _boot():
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    settings.DATABASE_URL = f"sqlite+aiosqlite:///{TMP}/p60-probe.db"
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    client = TestClient(create_app())
    creds = {"username": "p60_probe", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    headers = {
        "Authorization": f"Bearer {data['access_token']}",
        "X-CSRF-Token": data["csrf_token"],
    }
    return client, headers


def _run_id(client, headers, title):
    runs = client.get("/api/runs", headers=headers).json()["runs"]
    found = [run for run in runs if run.get("title") == title]
    assert len(found) == 1, runs
    return found[0]["id"]


def _steps_of_kind(run, kind, reviewer=None):
    out = []
    for step in run.get("steps") or []:
        if step.get("kind") != kind:
            continue
        if reviewer is not None and (step.get("tool_args") or {}).get("reviewer") != reviewer:
            continue
        out.append(step)
    return out


def main() -> int:
    client, headers = _boot()
    checks: list[str] = []

    # 1. Code-agent run via the route (mock provider).
    task = "Add timeout validation to save_user"
    r = client.post(
        "/api/code-agent/run", json={"task": task, "model": "mock::smoke-test"}, headers=headers
    )
    assert r.status_code == 200, r.text
    run = client.get(f"/api/runs/{_run_id(client, headers, task)}", headers=headers).json()
    contract = _steps_of_kind(run, "behaviour_contract")
    assert len(contract) == 1, run["steps"]
    assert contract[0]["tool_args"]["contract_complete"] is False
    assert contract[0]["tool_args"]["assumptions"] == []
    checks.append(
        "1. route code-agent run: behaviour_contract step on the run "
        f"record (contract_complete=False, honest — mock states no "
        f"sections): {json.dumps(contract[0]['tool_args'])}"
    )

    # 2. Review run via the route with a diff.
    review_task = "Review the change to save_user with timeout validation"
    r = client.post(
        "/api/code-agent/run",
        json={"task": review_task, "model": "mock::smoke-test", "mode": "review", "diff": DIFF},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    run = client.get(
        f"/api/runs/{_run_id(client, headers, 'Review: ' + review_task)}", headers=headers
    ).json()
    review = _steps_of_kind(run, "review", reviewer="surgical")
    assert len(review) == 1, run["steps"]
    assert len(review[0]["tool_args"]["flags"]) == 1
    assert review[0]["tool_args"]["flags"][0]["line"] == 44
    checks.append(
        "2. route review run with diff: surgical review step on the "
        "run record, 1 flagged line "
        f"(users.py:44): {json.dumps(review[0]['tool_args'])}"
    )

    # 3. Scripted-adapter run: full close-out sections → complete.
    from backend import code_agent

    async def _drive():
        steps = []
        async for step in code_agent.run_agent(
            "Add timeout validation to save_user",
            "mock::smoke-test",
            db=None,
            system_prompt=code_agent.CODE_AGENT_SYSTEM,
            max_tools_per_turn=0,
            provider_adapter=_ScriptedAdapter(FULL_ANSWER),
        ):
            steps.append(step)
        return steps

    steps = asyncio.run(_drive())
    contract = [s for s in steps if s.kind == "behaviour_contract"]
    assert len(contract) == 1, [(s.kind) for s in steps]
    args = contract[0].tool_args
    assert args["contract_complete"] is True
    assert len(args["assumptions"]) == 2
    assert args["criteria"][0]["verify"] == ("invalid timeouts are rejected with 400")
    assert args["changed_lines"][0] == {
        "file": "backend/users.py",
        "line": 42,
        "reason": "validates the timeout before writing",
    }
    checks.append(
        "3. scripted-adapter run: complete behaviour_contract step — "
        f"assumptions={len(args['assumptions'])}, "
        f"criteria={len(args['criteria'])}, "
        f"changed_lines={args['changed_lines']}"
    )

    print("P3-60 probe: PASS (3/3)")
    for check in checks:
        print(" - " + check)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
