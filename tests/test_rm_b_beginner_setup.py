"""Round M lane B: beginner setup + residuals.

Reproduced in real Chromium (fresh no-model backend, desktop):
- Setup step 1 made "Use an online provider" the primary path and
  the free on-this-computer path secondary; the cloud step then
  defaulted to OpenAI (first in the backend list, paid, key needed)
  with "Get an OpenAI key" — a beginner with no money hit a paywall
  first, while Gemini/Groq free starter keys sat at the bottom.
- Settings > Automatic model choice > Model presets showed the raw
  slug "mock::smoke-test" for every task instead of the model's
  human name (same raw slugs in routing rules, combos, aliases,
  quota and performance rows).
- Cold start measured honestly on this shared VM (other lanes
  running): fresh data home health in 10.4-11.7 s wall, warm
  restart 6.6-9.2 s wall; import+create_app ~1.6-1.9 s CPU.
  The one genuine waste: a fresh database ran create_all with
  checkfirst, i.e. 376 PRAGMA table_info statements (2 per table)
  to ask whether tables exist in a database the one sqlite_master
  scan had just shown to be empty. Fresh init_db ~1.9 s wall of
  which create_all ~1.4 s. The scan now proves emptiness, so the
  fresh path skips checkfirst; upgrades keep the exact old path.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "mainfiles" / "frontend" / "js"
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


def _read(rel):
    return (JS / rel).read_text(encoding="utf-8")


def test_setup_free_local_path_is_first_and_primary():
    setup = _read("features/setup/setup.js")
    free = setup.index('data-path="ollama"')
    cloud = setup.index('data-path="cloud"')
    tour = setup.index('data-path="tour"')
    assert free < cloud < tour
    assert 'class="btn-primary setup-path" data-path="ollama"' in setup
    assert 'class="btn-primary setup-path" data-path="cloud"' not in setup
    # Honest: free local is not claimed ready before the check, and
    # a key is optional overall.
    assert "not ready until Sangam checks" in setup
    assert "A key is optional" in setup


def test_setup_cloud_default_is_free_starter_not_openai():
    setup = _read("features/setup/setup.js")
    # Free-starter providers sort first and are labelled as such;
    # the preselected provider is never simply list position 0
    # (OpenAI from the backend) when a free starter exists.
    assert "FREE_STARTER_PROVIDERS" in setup
    assert "gemini" in setup.split("FREE_STARTER_PROVIDERS")[1][:120]
    assert "free starter key" in setup
    assert "defaultProvider" in setup
    assert "providerOptions[0]?.provider_id" not in setup


def test_provider_keys_list_puts_free_ollama_first():
    sections = _read("features/settings/sections.js")
    assert sections.index('data-provider="ollama"') < \
        sections.index("entries.map")


def test_automatic_choice_shows_human_model_names():
    routes = _read("features/routing/routes.js")
    assert "function humanModelName" in routes
    # Presets: the recommendation renders the human name looked up
    # from the candidates, never the raw decision slug.
    assert "humanModelName(decision.model_id, candidates)" in routes
    assert "${escapeHtml(decision.model_id)}" not in routes
    # Same human names in rules, combos, aliases, quota, performance.
    assert "humanModelName(r.model_id)" in routes
    assert "c.steps.map((step) => humanModelName(step))" in routes
    assert "humanModelName(aliases[name])" in routes
    assert "humanProviderName(row.provider_id)" in routes
    assert "humanModelName(r.model)" in routes
    # Combo strategy shows its plain label, not the slug, and the
    # example names no raw model slugs.
    assert "strategyLabel(c.strategy" in routes
    assert "gpt-4o-mini" not in routes
    # Plain capability wording.
    assert "required capabilities" not in routes


def test_fresh_init_db_skips_checkfirst_pragmas(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import (
        get_engine, init_db, reset_engine_for_testing)
    from sqlalchemy import event

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path / 'fresh.db'}")
    reset_engine_for_testing()

    async def scenario():
        statements: list[str] = []

        @event.listens_for(get_engine().sync_engine,
                           "before_cursor_execute")
        def _count(conn, cursor, statement, params, context,
                   executemany):  # noqa: PLR0917
            statements.append(statement)

        await init_db()  # fresh: creates everything
        pragmas = [s for s in statements
                   if "PRAGMA main.table_info" in s
                   or "PRAGMA temp.table_info" in s]
        # Was 376 (2 per table) asking an empty database whether
        # its tables exist; the sqlite_master scan already proved it.
        assert pragmas == [], pragmas[:5]
        creates = [s for s in statements
                   if s.lstrip().upper().startswith("CREATE TABLE")]
        assert len(creates) >= 150, len(creates)
        # Warm restart still creates nothing (P49 invariant).
        statements.clear()
        await init_db()
        assert not [s for s in statements
                    if s.lstrip().upper().startswith(("CREATE", "DROP"))]
        await get_engine().dispose()

    asyncio.run(scenario())
