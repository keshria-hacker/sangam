"""Phase 3 P3-65-F1 probe follow-up tests: verdict paren, Gotify token
indicator, team-run form wiring, fan-out session hazard.

Frontend checks are string-level on the render/handler paths (the
renderers build HTML strings, same convention as test_polish_round);
the browser probe drives all three fixes for real. The fan-out test
uses a real AsyncSession plus a db-touching stubbed completion so the
concurrent-session hazard reproduces without the fix.
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import sys

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _read(relative: str) -> str:
    return (_ROOT / relative).read_text(encoding="utf-8")


# --- Finding 1: verdict findings render with a balanced parenthesis ----


def test_verdict_finding_line_closes_evidence_paren():
    runs_js = _read("mainfiles/frontend/js/features/runs/runs.js")
    assert "(evidence: ${f?.evidence || 'no_evidence'})" in runs_js
    # The old unbalanced form must be gone.
    assert "(evidence: ${f?.evidence || 'no_evidence'}`" not in runs_js


# --- Finding 2: Gotify token indicator updates in place after Save -----


def test_gotify_save_handler_updates_token_state_span():
    sections_js = _read("mainfiles/frontend/js/features/settings/sections.js")
    assert "data-gotify-token-state" in sections_js
    # The span is rendered with the hook, and the save handler updates
    # it from the save response (token_set / token_masked) in place.
    assert "body.querySelector('[data-gotify-token-state]')" in sections_js
    assert "data.token_masked || 'Token saved'" in sections_js


# --- Finding 3: team-run form posts to the pipeline route --------------


def test_team_run_form_wired_to_pipeline_route():
    runs_js = _read("mainfiles/frontend/js/features/runs/runs.js")
    assert 'aria-label="Start a team run" data-team-form' in runs_js
    assert "apiPost('/teams/pipeline'" in runs_js
    assert "lookout_confirmed" in runs_js
    assert "fix_bound" in runs_js
    # After a successful start the new run is surfaced by reloading
    # run history (the run row is kind "team").
    assert "await loadHistory(bodyEl);" in runs_js


# --- Observation 4: fan-out specialists each get their own session ----


@pytest.fixture(autouse=True)
def _flag_on(monkeypatch):
    from backend.config import settings

    monkeypatch.setattr(settings, "FEATURE_MULTI_AGENT", True)
    yield


@pytest.mark.asyncio
async def test_run_team_fan_out_uses_distinct_sessions(tmp_path, monkeypatch):
    """Concurrent specialists touching the DB must not share one session.

    Pre-fix this reproduces the probe failure: the shared session
    raises "This session is provisioning a new connection; concurrent
    operations are not permitted" and the specialists report errors.
    Post-fix every specialist succeeds on its own session, and the
    coordinator fan-in still uses the caller's session.
    """
    import backend.teams.runner as runner_mod
    from backend.config import settings
    from backend.database import AsyncSessionLocal, reset_engine_for_testing
    from backend.teams import run_team
    from sqlalchemy import text

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/p365f1.db")
    reset_engine_for_testing()

    seen: list[tuple[str, int | None]] = []

    async def db_touching(
        model_id, messages, db, *, temperature=0.7, max_tokens=2000, user_id=None
    ):
        system = messages[0]["content"]
        role = "coordinator" if "coordinator" in system.lower() else "specialist"
        seen.append((role, id(db) if db is not None else None))
        if db is not None:
            # A real DB round-trip plus a sleep so the specialists
            # genuinely overlap on their sessions.
            await db.execute(text("SELECT 1"))
            await asyncio.sleep(0.05)
        if role == "coordinator":
            return "SYNTHESIS of specialists"
        return "specialist-output"

    monkeypatch.setattr(runner_mod, "_complete_once", db_touching)
    async with AsyncSessionLocal() as caller_session:
        result = await run_team("research", "test task", "model-x", db=caller_session)

    assert result.error is None
    assert result.synthesis == "SYNTHESIS of specialists"
    assert len(result.specialists) == 2
    assert all(r.ok for r in result.specialists), [r.error for r in result.specialists]
    specialist_dbs = {db_id for role, db_id in seen if role == "specialist"}
    coordinator_dbs = {db_id for role, db_id in seen if role == "coordinator"}
    # Two specialists, two distinct sessions, neither the caller's.
    assert len(specialist_dbs) == 2
    assert id(caller_session) not in specialist_dbs
    # The coordinator fan-in keeps the caller's original session.
    assert coordinator_dbs == {id(caller_session)}


@pytest.mark.asyncio
async def test_run_team_fan_out_still_shares_non_session_db(monkeypatch):
    """db=None / mocks keep the old shared behaviour (existing tests)."""
    import backend.teams.runner as runner_mod
    from backend.teams import run_team

    async def fake(model_id, messages, db, *, temperature=0.7, max_tokens=2000, user_id=None):
        system = messages[0]["content"]
        return "SYNTHESIS" if "coordinator" in system.lower() else "out"

    monkeypatch.setattr(runner_mod, "_complete_once", fake)
    result = await run_team("research", "test task", "model-x", db=None)
    assert result.error is None
    assert len(result.specialists) == 2
    assert all(r.ok for r in result.specialists)
