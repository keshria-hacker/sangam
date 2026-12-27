"""Round U lane A: model picker "while they refresh" forever.

Reproduced in real Chromium (mock model, isolated server): once
the catalogue passed its 30 s fresh window, the picker showed
"Showing the last loaded models while they refresh." + "Try
loading models again" and never cleared (10 s+ watched, recheck
budget exhausted; even a force refresh read stale). Root cause:
GET /models answered ``Cache-Control: private, no-cache``, so
the browser stored the stale-labelled 200; later 304 answers
omit X-Sangam-Models-Stale and HTTP-cache header merging retains
the stored label forever (proved: default-cache fetch read
stale=1 while no-store/reload fetches read no stale header).
Fix: /models answers ``private, no-store`` (the manual ETag
conditional still earns 304/0 B) and readModelCatalog fetches
with ``cache: 'no-store'`` so already-stored labels are bypassed.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))

MODELS_JS = (
    ROOT / "mainfiles/frontend/js/features/models/models.js"
).read_text(encoding="utf-8")


def _request(etag=None):
    headers = {}
    if etag:
        headers["x-sangam-if-none-match"] = etag
    return SimpleNamespace(headers=headers)


def test_models_answers_are_never_http_cache_stored():
    from backend.api_routes import models_routes as mr
    from backend.schemas import ModelInfo

    entry = ModelInfo(
        id="mock::smoke-test", name="Mock", provider="mock",
        provider_label="Mock", litellm_id="mock/smoke-test")

    async def fetch(db, user_id):
        return [entry], set()

    class _SessionCtx:
        async def __aenter__(self):
            return None

        async def __aexit__(self, *exc):
            return False

    async def run():
        mr.reset_model_catalog_cache()
        with patch.object(mr, "_fetch_catalog", fetch), \
                patch.object(mr, "AsyncSessionLocal", _SessionCtx), \
                patch.object(mr, "_catalog_fingerprint",
                             AsyncMock(return_value="ru-a")):
            user = SimpleNamespace(id="u1")
            first = await mr.get_models(
                SimpleNamespace(headers={}), db=None, user=user,
                request=_request())
            assert first.status_code == 200
            assert first.headers["cache-control"] == "private, no-store"
            assert "x-sangam-models-stale" not in first.headers
            # The manual conditional still earns its 304, and the
            # 304 also refuses storage so no stale label can stick.
            again = await mr.get_models(
                SimpleNamespace(headers={}), db=None, user=user,
                request=_request(first.headers["etag"]))
            assert again.status_code == 304 and again.body == b""
            assert again.headers["cache-control"] == "private, no-store"

    asyncio.run(run())


def test_catalogue_fetch_bypasses_http_cache():
    assert "cache: 'no-store'" in MODELS_JS
    # The manual ETag conditional is kept (304/0 B still earned).
    assert "'X-Sangam-If-None-Match': catalogEtag" in MODELS_JS
