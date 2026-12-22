"""Stabilisation batch 12 (D-STAB12-7, R10): council duo/triad modes
with a defined tie-break and synthesis rule.

Duo = two lenses deliberate and reconcile; a 1-1 split by headcount
is a tie, broken ONLY by a domain seat locked before analysis (the
verdict says so and never claims consensus); without a seat the tie
stands. Triad = three lenses; the verdict carries "Strongest
argument per option", extracted deterministically from Round 2.
All deliberations here run on a deterministic stub completer —
never a live provider, and no live-provider behaviour is claimed.

Non-vacuity: on the stashed batch-11 baseline ``deliberate`` takes
no ``mode`` argument (TypeError on the new calls) and there is no
``tiebreak`` / ``strongest_per_option`` to assert on, so every
test below fails there.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.council_mode import (  # noqa: E402
    CouncilVote,
    deliberate,
    strongest_per_option,
)
from backend.teams.definitions import COUNCIL_LENSES  # noqa: E402

LENSES = {lens.id: lens for lens in COUNCIL_LENSES}
DUO = [LENSES["skeptic"], LENSES["builder"]]
TRIAD = list(COUNCIL_LENSES)


def make_fake(stances, round2=None):
    """Deterministic stub completer. ``stances``: lens id ->
    (stance, confidence, dealbreaker). ``round2``: lens id ->
    Round-2 text (must name a disagreement and a strengthening
    insight, or the enforcement re-prompts fire)."""
    round2 = round2 or {}

    async def fake(messages):
        system, user = messages[0]["content"], messages[1]["content"]
        lens = ("skeptic" if "Skeptic" in system else
                "builder" if "Builder" in system else "pragmatist")
        if "Chairman" in system:
            return "Chairman synthesis: split, dissent preserved."
        if "final position" in user or "no STANCE line" in user:
            stance, conf, deal = stances[lens]
            return (f"Final.\nSTANCE: {stance} | CONFIDENCE: {conf} | "
                    f"DEALBREAKER: {deal}")
        if "Anonymized" in user or "named no disagreement" in user:
            if lens in round2:
                return round2[lens]
            return ("I disagree with Member A because its claim is "
                    "unproven. Member B's point about cost strengthened "
                    "my view.")
        return "Blind analysis."

    return fake


def _round2(ship_lens="builder"):
    return {
        "skeptic": ("I disagree with Member B because shipping now "
                    "ignores the flaw. Member B's cost analysis strengthened "
                    "my view that delay is safer."),
        "builder": ("I disagree with Member A because delay costs more "
                    "than the flaw. Member A's risk note strengthened "
                    "my view that ship is right."),
        "pragmatist": ("I disagree with Member A because delay has a "
                       "cost too. Member B's stepwise plan strengthened "
                       "my view that ship is cheapest."),
    }


@pytest.mark.asyncio
async def test_duo_agree_reaches_consensus():
    result = await deliberate(
        "Ship?", DUO, make_fake({
            "skeptic": ("ship", "high", "no"),
            "builder": ("ship", "high", "no")}),
        mode="duo")
    assert result.mode == "duo"
    assert result.tally.consensus is True
    assert result.tally.winner == "ship"
    assert result.tiebreak is None
    assert "Consensus: reached" in result.verdict


@pytest.mark.asyncio
async def test_duo_tie_broken_by_domain_seat():
    result = await deliberate(
        "Ship?", DUO, make_fake({
            "skeptic": ("delay", "high", "no"),
            "builder": ("ship", "high", "no")},
            round2=_round2()),
        domain_seat="skeptic", mode="duo")
    assert result.tally.consensus is False
    assert result.tiebreak == {"by": "domain_seat", "seat": "skeptic",
                               "winner": "delay"}
    assert "No consensus reached" in result.verdict
    assert "tie broken by domain seat (skeptic)" in result.verdict
    assert "deciding for delay" in result.verdict
    # The losing stance survives as a minority report.
    assert "Tie-break dissent" in result.verdict
    assert "ship" in result.verdict
    # The synthesis rule applies to duo too.
    assert "Strongest argument per option" in result.verdict


@pytest.mark.asyncio
async def test_duo_tie_without_seat_stands():
    result = await deliberate(
        "Ship?", DUO, make_fake({
            "skeptic": ("delay", "high", "no"),
            "builder": ("ship", "high", "no")},
            round2=_round2()),
        domain_seat=None, mode="duo")
    assert result.tally.consensus is False
    assert result.tiebreak is None
    assert "No consensus reached" in result.verdict
    assert "Tie-break" not in result.verdict
    assert "handed back for a human decision" in result.verdict


@pytest.mark.asyncio
async def test_triad_two_one_consensus_with_strongest_arguments():
    result = await deliberate(
        "Ship?", TRIAD, make_fake({
            "skeptic": ("delay", "high", "no"),
            "builder": ("ship", "high", "no"),
            "pragmatist": ("ship", "high", "no")},
            round2=_round2()),
        mode="triad")
    assert result.mode == "triad"
    assert result.tally.consensus is True
    assert result.tally.winner == "ship"
    assert result.tiebreak is None
    assert "Strongest argument per option" in result.verdict
    assert "ship:" in result.verdict and "delay:" in result.verdict
    assert "strengthened" in result.verdict


@pytest.mark.asyncio
async def test_mode_size_validation():
    with pytest.raises(ValueError, match="exactly 2"):
        await deliberate("Ship?", TRIAD, make_fake({}), mode="duo")
    with pytest.raises(ValueError, match="exactly 3"):
        await deliberate("Ship?", DUO, make_fake({}), mode="triad")
    with pytest.raises(ValueError, match="Unknown council mode"):
        await deliberate("Ship?", TRIAD, make_fake({}), mode="quick")


def test_strongest_per_option_pure():
    round2 = {
        "skeptic": "I disagree with Member B. Its cost note strengthened my delay case.",
        "builder": "I agree with everything.",  # no strengthen sentence
        "pragmatist": "Nothing here.",
    }
    votes = [CouncilVote(member="skeptic", stance="delay"),
             CouncilVote(member="builder", stance="ship"),
             CouncilVote(member="pragmatist", stance=None, missing_stance=True)]
    out = strongest_per_option(round2, votes)
    assert out == {"delay": "Its cost note strengthened my delay case."}


@pytest.mark.asyncio
async def test_full_mode_verdict_unchanged():
    # Full-council verdicts do not gain the synthesis section: the
    # behaviour change is scoped to the new modes.
    result = await deliberate(
        "Ship?", TRIAD, make_fake({
            "skeptic": ("delay", "high", "no"),
            "builder": ("ship", "high", "no"),
            "pragmatist": ("ship", "high", "no")},
            round2=_round2()))
    assert result.mode == "full"
    assert result.tiebreak is None
    assert "Strongest argument per option" not in result.verdict


# ------------------------------------------------------------ API route

from backend.config import settings  # noqa: E402
from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.main import create_app  # noqa: E402
from backend.ratelimit_redis import reset_rate_limit_store_for_testing  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


def _api_client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/stab12.db")
    reset_engine_for_testing()
    reset_rate_limit_store_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client):
    creds = {"username": "stab12_council", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_council_route_rejects_bad_mode_and_mismatched_panel(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/teams/council/deliberate",
                    json={"question": "Ship?", "mode": "quick"}, headers=h)
    assert r.status_code == 422, r.text
    # Classic profile is 3 lenses; duo mode needs 2.
    r = client.post("/api/teams/council/deliberate",
                    json={"question": "Ship?", "mode": "duo",
                          "profile": "classic"}, headers=h)
    assert r.status_code == 422, r.text
    # Triad mode with a duo panel likewise.
    r = client.post("/api/teams/council/deliberate",
                    json={"question": "Ship?", "mode": "triad",
                          "profile": "duo-skeptic-builder"}, headers=h)
    assert r.status_code == 422, r.text


def test_council_route_duo_end_to_end_with_stub(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    monkeypatch.setenv("SANGAM_HIVE_ROOT", str(tmp_path / "hive"))

    async def _fake_completer(db, model, user_id=None):
        return make_fake({
            "skeptic": ("delay", "high", "no"),
            "builder": ("ship", "high", "no")},
            round2=_round2())

    monkeypatch.setattr("backend.api_routes.deep_routes._completer", _fake_completer)
    r = client.post("/api/teams/council/deliberate",
                    json={"question": "Should we ship the search feature?",
                          "mode": "duo", "profile": "duo-skeptic-builder",
                          "domain_seat": "skeptic",
                          "model": "openai::gpt-4o"}, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["mode"] == "duo"
    assert body["tiebreak"] == {"by": "domain_seat", "seat": "skeptic",
                                "winner": "delay"}
    assert body["consensus"] is False
    assert "tie broken by domain seat (skeptic)" in body["verdict"]
