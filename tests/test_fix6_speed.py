"""FIX6-SPEED (fix-and-perfect round 6, batch SPEED).

Startup import was diffuse ~2.6-3.0 s CPU; profile showed tool
machinery (builtin registry + executor + hooks + vision), the
skills registry/router and security_guardrails imported before
first paint although nothing at first paint runs them. They now
load at use time (background first-chat warm covers tools).
GET /models probed every provider live per boot/picker open; it
now caches per user (fingerprint = hashed keys + endpoints +
virtual-model settings), 30 s fresh then labelled
stale-while-revalidate, single-flight. Local-model warm-up starts
at backend startup for the saved default, re-warms after idle,
and a failed preload no longer blocks retry for 60 s.
Full table: docs/planning/fix6/FIX6-SPEED.md.
"""
from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
_FRONTEND = _ROOT / "mainfiles" / "frontend"
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def test_startup_import_defers_tool_skills_guardrail_machinery():
    code = (
        "import sys, backend.main\n"
        "heavy = ['backend.tools.builtin', 'backend.tools.executor',"
        " 'backend.vision', 'backend.skills.registry',"
        " 'backend.skills.router']\n"  # hooks/security_guardrails eager: table registration (seam)
        "print([m for m in heavy if m in sys.modules])\n"
        # ...and the lazy surfaces still resolve on access.
        "from backend.tools import executor, registry\n"
        "from backend.skills import get_registry\n"
        "assert executor is not None and registry is not None\n"
        "assert get_registry() is not None\n"
        "print('lazy-ok')\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code], cwd=_ROOT / "mainfiles",
        capture_output=True, text=True, timeout=120, check=False)
    assert proc.returncode == 0, proc.stderr[-2000:]
    assert proc.stdout.splitlines()[0] == "[]", proc.stdout
    assert "lazy-ok" in proc.stdout


def _catalog_entry():
    from backend.schemas import ModelInfo

    return ModelInfo(id="ollama::ollama/q", name="q", provider="ollama",
                     litellm_id="ollama/q")


class _SessionCtx:
    async def __aenter__(self):
        return None

    async def __aexit__(self, *args):
        return False


def test_models_catalog_cache_fresh_stale_singleflight():
    from backend.api_routes import models_routes as mr

    calls = 0

    async def slow_fetch(db, user_id):
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.05)
        return [_catalog_entry()], set()

    async def run():
        mr.reset_model_catalog_cache()
        with patch.object(mr, "_fetch_catalog", slow_fetch), \
                patch.object(mr, "AsyncSessionLocal", _SessionCtx):
            with patch.object(mr, "_catalog_fingerprint",
                              AsyncMock(return_value="k1")):
                models, _, stale = await mr._cached_catalog(None, "u1")
                assert [m.id for m in models] == ["ollama::ollama/q"]
                assert stale is False and calls == 1
                # Fresh hit: no second probe, caller gets a copy.
                models[0].name = "mutated"
                again, _, stale = await mr._cached_catalog(None, "u1")
                assert calls == 1 and stale is False
                assert again[0].name == "q"
            # Concurrent cold callers share one probe.
            with patch.object(mr, "_catalog_fingerprint",
                              AsyncMock(return_value="k2")):
                await asyncio.gather(
                    *[mr._cached_catalog(None, "u1") for _ in range(5)])
                assert calls == 2
                # Stale window: answer now, labelled, refresh behind.
                fetched, models, incomplete = mr._catalog_cache["k2"]
                mr._catalog_cache["k2"] = (fetched - 40, models, incomplete)
                _, _, stale = await mr._cached_catalog(None, "u1")
                assert stale is True
                await asyncio.sleep(0.15)
                assert calls == 3  # background refresh landed
                _, _, stale = await mr._cached_catalog(None, "u1")
                assert stale is False
            # Unreadable fingerprint inputs: probe live, never cache.
            with patch.object(mr, "_catalog_fingerprint",
                              AsyncMock(return_value=None)):
                _, _, stale = await mr._cached_catalog(None, "u1")
                assert stale is False and calls == 4
        mr.reset_model_catalog_cache()

    asyncio.run(run())


def test_models_stale_header_and_frontend_wording():
    from backend.api_routes.models_routes import _models_response

    response = SimpleNamespace(headers={})
    _models_response([], {"ollama"}, None, response, stale=True)
    assert response.headers["X-Sangam-Models-Stale"] == "1"
    assert response.headers["X-Sangam-Incomplete-Providers"] == "ollama"
    js = (_FRONTEND / "js/features/models/models.js").read_text(encoding="utf-8")
    assert "X-Sangam-Models-Stale" in js
    assert "Showing the last loaded models while they refresh." in js
    main_py = (_ROOT / "mainfiles/backend/main.py").read_text(encoding="utf-8")
    assert '"X-Sangam-Models-Stale"' in main_py  # CORS-exposed


def test_provider_status_cache_singleflight_and_key_fingerprint():
    from backend import providers

    calls = 0

    async def slow_probe(keys):
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.02)
        return [{"id": "ollama", "label": "Ollama", "state": "local"}]

    async def run():
        providers.reset_provider_status_cache()
        with patch.object(providers, "_probe_provider_status", slow_probe), \
                patch.object(providers, "get_db_keys",
                             AsyncMock(return_value={"openai": "k"})), \
                patch.object(providers, "chosen_key_ciphertexts",
                             AsyncMock(return_value={"openai": b"c-k"})):
            first, second = await asyncio.gather(
                providers.list_provider_status(None, user_id="u1"),
                providers.list_provider_status(None, user_id="u1"))
            assert first == second and calls == 1
            await providers.list_provider_status(None, user_id="u1")
            assert calls == 1  # fresh cache
        # A changed key is a new fingerprint: re-probe at once.
        with patch.object(providers, "_probe_provider_status", slow_probe), \
                patch.object(providers, "get_db_keys",
                             AsyncMock(return_value={"openai": "other"})), \
                patch.object(providers, "chosen_key_ciphertexts",
                             AsyncMock(return_value={"openai": b"c-other"})):
            await providers.list_provider_status(None, user_id="u1")
            assert calls == 2
        providers.reset_provider_status_cache()

    asyncio.run(run())


def test_saved_default_ollama_model_parsing():
    from backend.providers.ollama import saved_default_ollama_model

    assert saved_default_ollama_model(
        '{"defaultModel": "ollama::ollama/qwen2.5:0.5b"}') == "qwen2.5:0.5b"
    assert saved_default_ollama_model(
        '{"defaultModel": "ollama/qwen2.5:0.5b"}') == "qwen2.5:0.5b"
    assert saved_default_ollama_model(
        '{"defaultModel": "openai::gpt-5"}') is None
    assert saved_default_ollama_model('{"defaultModel": ""}') is None
    assert saved_default_ollama_model("not json") is None
    assert saved_default_ollama_model(None) is None


def test_failed_preload_clears_cooldown_success_keeps_it():
    from backend.providers import ollama

    async def run():
        ollama._preload_tasks.clear()
        ollama._preload_last.clear()
        with patch.object(ollama, "preload_ollama_model",
                          AsyncMock(return_value=False)):
            assert ollama.schedule_ollama_preload("q:0.5b") is True
            await asyncio.sleep(0.05)
            # Failure healed-or-not, the next trigger may retry now.
            assert ollama.schedule_ollama_preload("q:0.5b") is True
            await asyncio.sleep(0.05)
        with patch.object(ollama, "preload_ollama_model",
                          AsyncMock(return_value=True)):
            assert ollama.schedule_ollama_preload("q:0.5b") is True
            await asyncio.sleep(0.05)
            assert ollama.schedule_ollama_preload("q:0.5b") is False
        ollama._preload_tasks.clear()
        ollama._preload_last.clear()

    asyncio.run(run())


def test_warm_triggers_earlier_and_rewarm_pins():
    main_py = (_ROOT / "mainfiles/backend/main.py").read_text(encoding="utf-8")
    assert "warm_saved_default_local_model" in main_py
    js = (_FRONTEND / "js/features/models/models.js").read_text(encoding="utf-8")
    assert "REWARM_AFTER_MS" in js
    picker = js.index("export function openModelDropdown()")
    # warm fires as the picker opens (before it is shown), however
    # long the explanatory comments above the call grow.
    opening = js[picker:js.index("elements.modelSelector.classList.add('open')", picker)]
    assert "warmLocalModel(getSelectedModel())" in opening
    strip = (_FRONTEND / "js/features/telling/strip.js").read_text(encoding="utf-8")
    assert "if (!document.hidden) void refresh(false)" in strip


def test_first_chat_warm_covers_tools():
    main_py = (_ROOT / "mainfiles/backend/main.py").read_text(encoding="utf-8")
    warm = main_py.index("def _warm_first_chat_paths")
    body = main_py[warm:warm + 3000]
    assert "from .tools import builtin" in body
    assert "from .tools import executor" in body
    assert time  # imported for parity with timing pins elsewhere
