"""
Reusable test fixtures for Sangam backend tests.

Provides async app client, test database, auth token, and mock HTTP fixtures
for integration tests against the FastAPI application.
"""
import asyncio
import os
import sys
import types
from collections.abc import AsyncGenerator
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

# P4-B1 (P1-1, MASTER_KEY sibling): ``backend.config.settings`` snapshots
# MASTER_KEY once at import, so the key must exist in the env BEFORE any
# test module's module-level ``backend`` import. conftest is imported
# before test modules in the pytest process, so a setdefault here covers
# files that never set it themselves (previously whichever file first
# imported ``backend.*`` decided whether provider-key encryption worked
# for the whole combined run). A session fixture cannot do this — it runs
# after module-level imports. Deliberately NOT setting the mock-provider
# flags here: they must stay toggleable per test, and the provider
# registry now reconciles the mock against the live env on every call.
# Only fills when the runner/user did not already set a key.
if not os.environ.get("MASTER_KEY"):
    from cryptography.fernet import Fernet as _P4B1_Fernet

    os.environ["MASTER_KEY"] = _P4B1_Fernet.generate_key().decode()
    del _P4B1_Fernet

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))

# Pre-mock OCR dependencies BEFORE any test imports the document module.
# This ensures OCR_AVAILABLE = True and allows patching of pytesseract/PIL
# for all tests that import document (test_document_new.py, test_document_coverage.py)
# Must run before any test module imports document.
def _mock_ocr_dependencies():
    """Mock pytesseract, pdf2image, and PIL before document module imports them."""
    # Mock pytesseract
    pytesseract_mock = types.ModuleType("pytesseract")
    pytesseract_mock.image_to_string = MagicMock()
    sys.modules["pytesseract"] = pytesseract_mock

    # Mock pdf2image
    pdf2image_mock = types.ModuleType("pdf2image")
    pdf2image_mock.convert_from_path = MagicMock()
    sys.modules["pdf2image"] = pdf2image_mock

    # Mock PIL and its submodules
    pil_mock = types.ModuleType("PIL")
    pil_mock.__version__ = "10.0.0"
    for submodule in ["Image", "ImageFont", "ImageDraw", "ImageFilter", "ImageColor"]:
        sub_mod = types.ModuleType(f"PIL.{submodule}")
        setattr(pil_mock, submodule, sub_mod)
        sys.modules[f"PIL.{submodule}"] = sub_mod
    sys.modules["PIL"] = pil_mock

_mock_ocr_dependencies()


@pytest.fixture
def real_pil():
    """Use the installed Pillow for a media test and restore the OCR stubs afterward."""
    saved = {name: module for name, module in sys.modules.items()
             if name == "PIL" or name.startswith("PIL.")}
    for name in saved:
        del sys.modules[name]
    try:
        import PIL.Image

        yield PIL.Image
    finally:
        for name in list(sys.modules):
            if name == "PIL" or name.startswith("PIL."):
                del sys.modules[name]
        sys.modules.update(saved)


@pytest.fixture(scope="session")
def event_loop():
    """Create a single event loop for the session."""
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest_asyncio.fixture
async def app():
    """Build the FastAPI application with a clean test database."""
    # Push test settings before importing app
    import os
    os.environ["APP_DEBUG"] = "false"

    # Use in-memory SQLite for testing
    os.environ["DATABASE_URL"] = "sqlite+aiosqlite://"

    from backend.main import app as _app
    yield _app


@pytest_asyncio.fixture
async def client(app) -> AsyncGenerator[AsyncClient]:
    """Async HTTP client backed by the FastAPI app (ASGI transport)."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac


@pytest_asyncio.fixture
async def auth_headers(client: AsyncClient) -> dict[str, str]:
    """Register and login a test user, returning auth headers (token + CSRF)."""
    # Register a fresh test user
    register_payload = {
        "username": f"testuser_{id({})}",
        "password": "TestPass123!",
    }
    resp = await client.post("/api/auth/register", json=register_payload)
    if resp.status_code not in (200, 201):
        # User may already exist from another fixture — try login
        resp = await client.post("/api/auth/login", json=register_payload)

    assert resp.status_code == 200, f"Auth setup failed: {resp.text}"
    data = resp.json()
    token = data.get("access_token") or data.get("token", "")

    # Extract CSRF token from response cookies
    csrf_token = ""
    for cookie in resp.cookies:
        if cookie.name == "sangam_csrf":
            csrf_token = cookie.value
            break

    headers = {"Authorization": f"Bearer {token}"}
    if csrf_token:
        headers["X-CSRF-Token"] = csrf_token

    return headers


@pytest_asyncio.fixture
async def registered_user(client: AsyncClient) -> dict:
    """Register a test user and return user info + auth."""
    username = f"api_test_{id({})}"
    password = "TestPass123!"
    resp = await client.post("/api/register", json={
        "username": username, "password": password,
    })
    data = resp.json()
    csrf_token = ""
    for cookie in resp.cookies:
        if cookie.name == "sangam_csrf":
            csrf_token = cookie.value
            break
    return {
        "username": username,
        "password": password,
        "token": data.get("access_token") or data.get("token", ""),
        "csrf": csrf_token,
    }


@pytest.fixture
def mock_httpx_client():
    """Mock httpx.AsyncClient for provider API calls without real network."""
    with MagicMock() as mock:
        yield mock


# =============================================================================
# Phase 4 domain fixtures (adaptive response policy layer)
#
# The domain types live in backend.domain / backend.response_policy so that
# production code and tests share one definition; the fixtures below only
# construct them.
# =============================================================================

from backend.domain import (  # noqa: E402
    ChatMessage,
    ChatRequest,
    ChatResponse,
    LLMProvider,
    StreamChunk,
)
from backend.response_policy import ResponsePolicy  # noqa: E402


@pytest.fixture
def default_policy() -> ResponsePolicy:
    """Default response policy for testing."""
    return ResponsePolicy(
        max_tokens=1024,
        temperature=0.7,
        top_p=0.9,
        stream=True,
        adaptive_timeout=10.0,
    )


@pytest.fixture
def reasoning_policy() -> ResponsePolicy:
    """Policy with reasoning enabled."""
    return ResponsePolicy(
        max_tokens=2048,
        temperature=0.5,
        top_p=0.95,
        stream=True,
        adaptive_timeout=30.0,
        enable_reasoning=True,
        reasoning_budget=512,
    )


@pytest.fixture
def sample_messages() -> list[ChatMessage]:
    """Sample conversation messages."""
    return [
        ChatMessage(role="system", content="You are a helpful assistant."),
        ChatMessage(role="user", content="Hello, how are you?"),
        ChatMessage(role="assistant", content="I'm doing well, thank you!"),
        ChatMessage(role="user", content="What's the weather like?"),
    ]


@pytest.fixture
def sample_request(sample_messages: list, default_policy: ResponsePolicy) -> ChatRequest:
    """Sample chat request."""
    return ChatRequest(
        messages=sample_messages,
        model="gpt-4o-mini",
        policy=default_policy,
        metadata={"user_id": "test-user", "session_id": "test-session"},
    )


@pytest.fixture
def mock_provider() -> MagicMock:
    """Mock LLM provider for testing."""
    provider = MagicMock(spec=LLMProvider)
    provider.name = "mock"
    provider.supported_models = ["gpt-4o-mini", "gpt-4o"]

    async def mock_complete(request: ChatRequest) -> ChatResponse:
        return ChatResponse(
            content="This is a mock response.",
            model=request.model,
            finish_reason="stop",
            usage={"prompt_tokens": 50, "completion_tokens": 20, "total_tokens": 70},
            request_id=request.request_id,
            provider="mock",
            latency_ms=150.0,
        )

    async def mock_stream(request: ChatRequest):
        for delta, finish in [
            ("This ", None),
            ("is ", None),
            ("a ", None),
            ("mock ", None),
            ("response.", "stop"),
        ]:
            yield StreamChunk(delta=delta, finish_reason=finish)

    provider.complete = mock_complete
    provider.stream = mock_stream
    provider.health_check = AsyncMock(return_value=True)

    return provider


@pytest.fixture
def failing_provider() -> MagicMock:
    """Mock provider that fails on every call."""
    provider = MagicMock(spec=LLMProvider)
    provider.name = "failing"
    provider.supported_models = ["gpt-4o-mini"]

    async def mock_complete(request: ChatRequest) -> ChatResponse:
        raise ConnectionError("Provider unavailable")

    async def mock_stream(request: ChatRequest):
        raise ConnectionError("Provider unavailable")
        yield  # pragma: no cover — unreachable, makes this an async generator

    provider.complete = mock_complete
    provider.stream = mock_stream
    provider.health_check = AsyncMock(return_value=False)

    return provider
