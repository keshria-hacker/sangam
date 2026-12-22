"""
Integration tests for provider and model endpoints.
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

# Enable test mode to disable rate limiting and set test master key
os.environ["TEST_MODE"] = "1"
from cryptography.fernet import Fernet

_test_key = Fernet.generate_key().decode()
os.environ["MASTER_KEY"] = _test_key

ROOT = Path(__file__).resolve().parents[2]
# Add PROJECT ROOT (not backend) so package-style imports work
sys.path.insert(0, str(ROOT))

# Point at an isolated throwaway database BEFORE importing any backend module.
# database.py builds its engine at import time from settings.DATABASE_URL, whose
# default is the real history/sangam.db. Without this override these tests would
# wipe the developer's actual account, chats, and stored provider keys.
TEST_DB_PATH = Path(tempfile.gettempdir()) / "sangam_test_integration_models.db"
if TEST_DB_PATH.exists():
    TEST_DB_PATH.unlink()
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{TEST_DB_PATH}"

from backend.config import reset_settings
from backend.config import settings as config_settings

reset_settings()
config_settings.DATABASE_URL = os.environ["DATABASE_URL"]

from backend.database import reset_db
from backend.main import app
from backend.providers.base import ModelInfo
from httpx import ASGITransport, AsyncClient, ConnectError, MockTransport, Response


class ProviderModelIntegrationTests(unittest.IsolatedAsyncioTestCase):
    """Test /api/providers and /api/models endpoints."""

    ROUTE = "/api"
    USERNAME = "pm_integration_user"
    PASSWORD = "StrongPass!42"

    @classmethod
    def setUpClass(cls):
        # The isolated temp database is configured at import time above; each
        # test then gets clean tables via reset_db(). Never touch the real
        # history/sangam.db here.
        reset_settings()

    async def asyncSetUp(self):
        self.enterContext(patch.object(config_settings, "MASTER_KEY", _test_key))
        await reset_db()
        self.enterContext(patch('backend.providers.fetch_ollama_models', return_value=[
            ModelInfo(id='ollama::fixture', name='Fixture model', provider_id='ollama', provider_label='Ollama'),
        ]))
        self.enterContext(patch('backend.providers.model_discovery._ollama_reachable', return_value=True))
        self.enterContext(patch('backend.api_routes.models_routes.read_model_details', return_value={
            'thinking': {'values': ['high']}, 'capabilities': ['vision'],
        }))
        self.enterContext(patch('backend.providers.get_static_env_key', return_value=None))
        transport = ASGITransport(app=app)
        self.client = AsyncClient(transport=transport, base_url="http://test")

    async def asyncTearDown(self):
        await self.client.aclose()

    async def _auth(self):
        """Register and login, return auth headers.

        In single-user mode register may return 403 if the user already
        exists from a prior test. Login always uses the same credentials
        so it succeeds regardless.
        """
        await self.client.post(f"{self.ROUTE}/auth/register", json={
            "username": self.USERNAME, "password": self.PASSWORD,
        })
        resp = await self.client.post(f"{self.ROUTE}/auth/login", json={
            "username": self.USERNAME, "password": self.PASSWORD,
        })
        data = resp.json()
        token = data["access_token"]
        csrf = data.get("csrf_token", "")
        headers = {"Authorization": f"Bearer {token}"}
        if csrf:
            headers["X-CSRF-Token"] = csrf
        return headers

    async def test_list_providers(self):
        """GET /api/providers lists all available providers."""
        headers = await self._auth()
        resp = await self.client.get(f"{self.ROUTE}/providers", headers=headers)
        self.assertEqual(resp.status_code, 200)
        self.assertIn({'id': 'ollama', 'label': 'Ollama', 'state': 'local'}, resp.json())

    async def test_list_providers_without_auth(self):
        """GET /api/providers should require auth."""
        resp = await self.client.get(f"{self.ROUTE}/providers")
        self.assertEqual(resp.status_code, 401)

    async def test_list_models(self):
        """GET /api/models returns the model list."""
        headers = await self._auth()
        resp = await self.client.get(f"{self.ROUTE}/models", headers=headers)
        self.assertEqual(resp.status_code, 200)
        self.assertIn('ollama::fixture', [model['id'] for model in resp.json()])
        fixture = next(model for model in resp.json() if model['id'] == 'ollama::fixture')
        self.assertEqual(fixture['provider_label'], 'Ollama')
        self.assertTrue(fixture['capabilities']['reasoning'])
        self.assertEqual(fixture['capabilities']['reasoning_efforts'], ['high'])
        self.assertTrue(fixture['capabilities']['chat_image_input'])
        self.assertEqual(fixture['capabilities']['sampling_parameters'], ['top_p', 'top_k', 'repeat_penalty', 'seed'])  # seed: P8-MISC-1

    async def test_provider_settings_list(self):
        """GET /api/settings/providers returns provider configs."""
        headers = await self._auth()
        resp = await self.client.get(f"{self.ROUTE}/settings/providers", headers=headers)
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIsInstance(data, list)

    async def test_ollama_catalog_distinguishes_outage_from_empty_inventory(self):
        from backend.providers import model_discovery

        headers = await self._auth()
        mode = "installed"
        base_url = "http://ollama.test:11434"

        def transport(request):
            self.assertEqual(str(request.url), f"{base_url}/api/tags")
            if mode == "offline":
                raise ConnectError("Fixture Ollama offline", request=request)
            if mode == "malformed":
                return Response(200, json={"models": None})
            entries = [{"name": "fixture-model"}] if mode == "installed" else []
            return Response(200, json={"models": entries})

        def mocked_client(*args, **kwargs):
            return AsyncClient(*args, **kwargs, transport=MockTransport(transport))

        with (
            patch("backend.providers.fetch_ollama_models", new=model_discovery.fetch_ollama_models),
            patch.object(model_discovery, "_ollama_in_cooldown", return_value=False),
            patch.object(model_discovery.httpx, "AsyncClient", side_effect=mocked_client),
            patch.object(config_settings, "OLLAMA_AUTO_START", False),
            patch.object(config_settings, "OLLAMA_BASE_URL", base_url),
            patch("backend.providers.list_linked_providers", return_value=[]),
        ):
            for mode, expected_complete in (
                ("installed", True), ("offline", False), ("malformed", False), ("empty", True),
            ):
                with self.subTest(mode=mode):
                    response = await self.client.get(f"{self.ROUTE}/models", headers={**headers, "x-sangam-refresh": "1"})  # FIX7 seam: explicit refresh probes live; the 30 s fresh cache would otherwise serve the installed-mode catalogue for every mode
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.headers.get("X-Sangam-Incomplete-Providers"),
                                     None if expected_complete else "ollama")
                    # P7-6: auto entries appended when a real model exists.
                    ids = [m["id"] for m in response.json() if m["provider"] != "auto"]
                    self.assertEqual(ids, ["ollama::ollama/fixture-model"] if mode == "installed" else [])

    async def test_model_catalog_exposes_verified_provider_metadata(self):
        headers = await self._auth()
        fixtures = [
            {
                "id": "gemini::gemini/gemini-2.5-flash", "litellm_id": "gemini/gemini-2.5-flash",
                "provider": "gemini", "name": "Gemini fixture",
            },
            {
                "id": "gemini::gemini/unknown", "litellm_id": "gemini/unknown",
                "provider": "gemini", "name": "Unprofiled Gemini fixture",
            },
            {
                "id": "gemini::gemini/gemini-3.5-flash", "litellm_id": "gemini/gemini-3.5-flash",
                "provider": "gemini", "name": "Gemini 3.5 fixture",
            },
            {
                "id": "nvidia::nvidia/nemotron-3.5-super-vl-120b-a12b",
                "litellm_id": "nvidia/nemotron-3.5-super-vl-120b-a12b", "provider": "nvidia",
                "name": "Hosted Nemotron fixture",
            },
            {
                "id": "openrouter::fixture/model", "provider": "openrouter", "name": "OpenRouter fixture",
                "context_window": 8192, "input_price_per_token_usd": 0.000003,
                "output_price_per_token_usd": 0.000006,
                "capabilities": {"temperature_adjustable": False, "max_tokens_adjustable": True},
            },
        ]
        with (
            patch("backend.llm.list_models", return_value=fixtures),
            patch.object(config_settings, "NVIDIA_NIM_BASE_URL", "https://integrate.api.nvidia.com/v1"),
        ):
            response = await self.client.get(f"{self.ROUTE}/models", headers=headers)

        self.assertEqual(response.status_code, 200, response.text)
        gemini_model, unknown_model, gemini_3, nvidia_model, openrouter = response.json()
        gemini, unprofiled, nvidia = [
            model["capabilities"] for model in (gemini_model, unknown_model, nvidia_model)
        ]
        self.assertTrue(gemini["chat_image_input"])
        self.assertEqual(gemini["reasoning_efforts"], ["low", "medium", "high", "off"])
        self.assertIsNone(gemini["temperature_adjustable"])
        self.assertFalse(gemini_3["capabilities"]["temperature_adjustable"])
        self.assertEqual(gemini_3["capabilities"]["reasoning_efforts"], ["low", "medium", "high"])
        self.assertFalse(unprofiled["chat_image_input"])
        self.assertEqual(unprofiled["reasoning_efforts"], [])
        self.assertEqual(nvidia["reasoning_efforts"], ["low", "high", "off"])
        self.assertEqual(openrouter["context_window"], 8192)
        self.assertEqual(openrouter["input_price_per_token_usd"], 0.000003)
        self.assertEqual(openrouter["output_price_per_token_usd"], 0.000006)
        self.assertFalse(openrouter["capabilities"]["temperature_adjustable"])
        self.assertTrue(openrouter["capabilities"]["max_tokens_adjustable"])

    async def test_provider_key_roundtrip(self):
        """PUT and DELETE a provider API key."""
        headers = await self._auth()
        provider_id = "openai"
        # Set a key
        put_resp = await self.client.put(
            f"{self.ROUTE}/settings/providers/{provider_id}/key",
            headers=headers,
            json={"api_key": "sk-test-key-12345"},
        )
        self.assertIn(put_resp.status_code, (200, 204))

        # Delete the key
        del_resp = await self.client.delete(
            f"{self.ROUTE}/settings/providers/{provider_id}/key",
            headers=headers,
        )
        self.assertIn(del_resp.status_code, (200, 204))
        
    async def test_refresh_models_for_provider(self):
        """GET /api/settings/providers/{id}/models/refresh triggers model fetch."""
        headers = await self._auth()
        provider_id = "openai"
        with (
            patch('backend.llm.resolve_api_key', return_value='fixture-key'),
            patch('backend.llm.fetch_models_from_provider', return_value=[
                {'id': 'openai::fixture', 'name': 'Fixture model', 'provider': 'openai'},
            ]) as fetch_models,
        ):
            resp = await self.client.get(
                f"{self.ROUTE}/settings/providers/{provider_id}/models/refresh",
                headers=headers,
            )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data['success'])
        self.assertEqual(data['count'], 1)
        self.assertEqual(data['models'][0]['id'], 'openai::fixture')
        fetch_models.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
