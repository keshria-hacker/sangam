"""Tests for Phase 6.4c: model compare + Arena."""
from __future__ import annotations

import os
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import sys
import asyncio

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def test_compare_endpoints_registered():
    from fastapi.testclient import TestClient
    from backend.main import app
    paths = TestClient(app).get("/openapi.json").json()["paths"].keys()
    assert "/api/compare" in paths
    assert "/api/arena/vote" in paths
    assert "/api/arena/leaderboard" in paths


def test_arena_result_model():
    from backend.models import ArenaResult
    assert hasattr(ArenaResult, 'winner_model')
    assert hasattr(ArenaResult, 'loser_model')
    assert hasattr(ArenaResult, 'models_compared')


@pytest.mark.asyncio
async def test_arena_vote_retries_count_once_and_keep_the_original_winner(tmp_path):
    from types import SimpleNamespace

    from fastapi import HTTPException
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from backend.api_routes.compare_routes import ArenaVoteIn, arena_leaderboard, arena_vote
    from backend.database import Base
    from backend.models import User

    engine = create_async_engine(f"sqlite+aiosqlite:///{(tmp_path / 'arena.db').as_posix()}")
    session = async_sessionmaker(engine)
    payload = {
        "prompt": "Compare two explanations of a fixture topic.",
        "winner_model": "local::alpha",
        "loser_model": "local::beta",
        "models_compared": ["local::alpha", "local::beta"],
        "idempotency_key": "a" * 32,
    }
    async def vote(data, user):
        async with session() as db:
            return await arena_vote(ArenaVoteIn.model_validate(data), db, user)

    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        async with session() as db:
            account = User(username="arena-owner", password_salt="00", password_hash="fixture")
            other = User(username="arena-other", password_salt="00", password_hash="fixture")
            db.add_all([account, other])
            await db.flush()
            owner, second = SimpleNamespace(id=account.id), SimpleNamespace(id=other.id)
            await db.commit()

        first, retry = await asyncio.gather(vote(payload, owner), vote(payload, owner))
        assert first == retry
        assert (await vote(payload, second))["id"] != first["id"]

        changed = {**payload, "winner_model": payload["loser_model"], "loser_model": payload["winner_model"]}
        with pytest.raises(HTTPException) as conflict:
            await vote(changed, owner)
        assert conflict.value.status_code == 409
        async with session() as db:
            board = await arena_leaderboard(db, owner)
        assert board["total_votes"] == 1
        assert {row["model"]: row["wins"] for row in board["leaderboard"]} == {"local::alpha": 1, "local::beta": 0}
    finally:
        await engine.dispose()
