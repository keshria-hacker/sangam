"""FIX7-CUSTOMER pins: customer-journey defects found end-to-end.

Evidence: tests/e2e/probe_fix7_customer.py (real server + Chromium,
fresh no-model / mock-agent / local mini-model legs) and
docs/planning/fix7/FIX7-CUSTOMER.md.
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


def _client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import (
        Base,
        _register_models,
        get_engine,
        reset_engine_for_testing,
    )
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/customer.db")
    reset_engine_for_testing()

    async def _create_all():
        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client):
    r = client.post("/api/auth/register",
                    json={"username": "customer1",
                          "password": "Demo-Password-123"})
    assert r.status_code in (200, 201), r.text
    body = r.json()
    return {"Authorization": f"Bearer {body['access_token']}",
            "X-CSRF-Token": body["csrf_token"]}


def test_exact_name_tool_never_narrowed_away():
    """'create a daily automation' must offer create_automation even
    when embedding rank puts other tools first (Jarvis journey J28)."""
    from backend.agent_runtime.tool_selection import select_tools

    candidates = [{"name": f"other_tool_{i}", "description": "x"}
                  for i in range(10)]
    candidates.append({"name": "create_automation",
                       "description": "Create a scheduled automation"})
    # Embedder that ranks create_automation last.
    def embed(texts):
        return [[1.0, 0.0]] + [[1.0, 0.0]] * (len(texts) - 2) + [[0.0, 1.0]]

    out = select_tools("Please create a daily automation for me",
                       candidates, max_tools=5, embed_fn=embed)
    assert "create_automation" in out["selected"], out


def test_quick_note_content_alias_not_silently_dropped(tmp_path, monkeypatch):
    """A note sent with `content` (the natural word) must keep its
    text, not save empty (journey J15)."""
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/quick-notes", headers=h,
                    json={"title": "Passport", "content": "needle-cust-42"})
    assert r.status_code == 201, r.text
    found = client.get("/api/quick-notes?q=needle-cust-42", headers=h)
    assert found.status_code == 200
    assert "needle-cust-42" in found.text, found.text


def test_customer_probe_exists_with_journeys():
    # Suite X stale-pin fix: probe_fix7_customer.py was deliberately
    # deleted from the clean development-one tree
    # (AGENTS.md: never re-add deleted docs/probes);
    # its journeys are historical evidence in git
    # history, not a live file. Pin current truth:
    # the probe stays absent and the surviving
    # customer e2e specs are present.
    assert not (ROOT / "tests" / "e2e" / "probe_fix7_customer.py").exists()
    assert (ROOT / "tests" / "e2e" / "golden_paths.spec.ts").is_file()
    assert (ROOT / "tests" / "e2e" / "smoke.spec.ts").is_file()
