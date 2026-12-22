"""
Integration tests for chat streaming and file endpoints.
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

# Enable test mode to disable rate limiting and set test master key
os.environ["TEST_MODE"] = "1"
from cryptography.fernet import Fernet

_test_key = Fernet.generate_key().decode()
os.environ["MASTER_KEY"] = _test_key

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "mainfiles"))

# Point at an isolated throwaway database BEFORE importing any backend module.
# database.py builds its engine at import time from settings.DATABASE_URL, whose
# default is the real history/sangam.db. Without this override these tests would
# wipe the developer's actual chats, provider keys, and account.
TEST_DB_PATH = Path(tempfile.gettempdir()) / "sangam_test_integration_chat.db"
if TEST_DB_PATH.exists():
    TEST_DB_PATH.unlink()
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{TEST_DB_PATH}"

from backend.config import reset_settings
from backend.config import settings as config_settings

reset_settings()
config_settings.DATABASE_URL = os.environ["DATABASE_URL"]

from backend.database import reset_db
from backend.main import app
from backend.ratelimit_redis import reset_rate_limit_store_for_testing
from backend.response_events import ResponseEventBuilder
from httpx import ASGITransport, AsyncClient


def _capturing_stream(captured):
    """Fake ``llm.stream_response_events`` that records its kwargs.

    Yields the same minimal event sequence the clarification-gate tests use,
    so the chat route runs its normal save/post-processing path.
    """
    async def stream_fixture(**request):
        captured.append(request)
        builder = ResponseEventBuilder("fixture", request["model_id"], request["message_id"])
        yield builder.message_start()
        for event in builder.text_delta("Saved fixture reply"):
            yield event
        yield builder.text_end()
        yield builder.message_end()

    return stream_fixture



class ChatIntegrationTests(unittest.IsolatedAsyncioTestCase):
    """Test /api/chats and /api/chat/stream endpoints."""

    ROUTE = "/api"
    USERNAME = "chat_integration_user"
    PASSWORD = "StrongPass!42"

    @classmethod
    def setUpClass(cls):
        # The isolated temp database is configured at import time above; each
        # test then gets clean tables via reset_db(). Never touch the real
        # history/sangam.db here.
        reset_settings()

    async def asyncSetUp(self):
        reset_rate_limit_store_for_testing()
        await reset_db()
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

    async def test_list_chats_empty(self):
        """A new user should have an empty chat list."""
        headers = await self._auth()
        resp = await self.client.get(f"{self.ROUTE}/chats", headers=headers)
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIsInstance(data, list)

    async def test_delete_nonexistent_chat(self):
        """Deleting a non-existent chat should return 404."""
        headers = await self._auth()
        resp = await self.client.delete(
            f"{self.ROUTE}/chats/99999",
            headers=headers,
        )
        self.assertEqual(resp.status_code, 404)

    async def test_get_nonexistent_chat(self):
        """Get a non-existent chat should return 404."""
        headers = await self._auth()
        resp = await self.client.get(
            f"{self.ROUTE}/chats/99999",
            headers=headers,
        )
        self.assertEqual(resp.status_code, 404)

    async def test_chat_stream_rejects_no_model(self):
        """POST /api/chat/stream without model should fail validation."""
        headers = await self._auth()
        resp = await self.client.post(
            f"{self.ROUTE}/chat/stream",
            headers=headers,
            json={"messages": [{"role": "user", "content": "Hello"}]},
        )
        self.assertEqual(resp.status_code, 422)

    async def test_chat_stream_requires_auth(self):
        """POST /api/chat/stream without auth should be rejected."""
        resp = await self.client.post(
            f"{self.ROUTE}/chat/stream",
            json={"model": "gpt-4", "messages": [{"role": "user", "content": "Hello"}]},
        )
        self.assertEqual(resp.status_code, 401)

    async def test_chat_stream_with_unknown_model(self):
        """POST /api/chat/stream with unknown model should not crash."""
        headers = await self._auth()
        resp = await self.client.post(
            f"{self.ROUTE}/chat/stream",
            headers=headers,
            json={
                "model": "nonexistent-model-xyz",
                "messages": [{"role": "user", "content": "Hello"}],
            },
        )
        # Should return an error, not crash
        self.assertIn(resp.status_code, (400, 422, 500))

    async def _stream_with_effort(self, model, effort):
        """POST /api/chat/stream with a patched stream; return (status, captured kwargs)."""
        from unittest.mock import patch

        headers = await self._auth()
        captured = []
        with patch(
            "backend.llm.stream_response_events",
            new=_capturing_stream(captured),
        ):
            resp = await self.client.post(
                f"{self.ROUTE}/chat/stream",
                headers=headers,
                json={
                    "model": model,
                    "messages": [{
                        "role": "user",
                        "content": "Explain in one sentence what photosynthesis is and why plants need sunlight to grow.",
                    }],
                    "reasoning_effort": effort,
                },
            )
            await resp.aread()
        return resp.status_code, captured

    async def test_chat_stream_clears_unmapped_reasoning_effort(self):
        """SG-0043: an effort for a heuristic-reasoning model with no
        provider effort mapping must be cleared before it reaches the
        provider stream — the frontend used to invent low/medium/high/
        extra_high for any model that merely advertised reasoning."""
        status, captured = await self._stream_with_effort(
            "together::together_ai/qwq-32b", "high",
        )
        self.assertEqual(status, 200)
        self.assertEqual(len(captured), 1)
        self.assertIsNone(captured[0].get("reasoning_effort"))

    async def test_chat_stream_keeps_openai_profile_reasoning_effort(self):
        """SG-0043 regression: an effort a provider profile already
        accepted (OpenAI gpt-5) must survive the unmapped-effort guard."""
        status, captured = await self._stream_with_effort(
            "openai::openai/gpt-5", "high",
        )
        self.assertEqual(status, 200)
        self.assertEqual(len(captured), 1)
        self.assertEqual(captured[0].get("reasoning_effort"), "high")


if __name__ == "__main__":
    unittest.main()