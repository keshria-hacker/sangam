"""
Reusable test fixtures for Sangam backend tests.

Provides async app client, test database, auth token, and mock HTTP fixtures
for integration tests against the FastAPI application.
"""
import asyncio
import os
import sys
import tempfile
import types
from collections.abc import AsyncGenerator
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

# QA-01/QA-06 (Phase 23): identical early-env + guard block to the
# root conftest.py — this copy is first when pytest is invoked from
# inside tests/. It replaces the old MASTER_KEY-only early block
# (P4-B1): DATABASE_URL, the feature-flag overrides path, the Chroma
# store and .env provider keys are the same import-time snapshot
# class, and DATABASE_URL's default is the LIVE database. The block
# must stay before any backend import; test_p23_qa_windows.py pins it.
# --- QA-01/QA-06 early test-state isolation (before any backend import) ---
# In-memory DB, forced: a live DATABASE_URL inherited from the shell or the
# repo .env must never reach the settings snapshot. Tests that need a
# file-backed DB monkeypatch `settings.DATABASE_URL` to a tmp_path file.
os.environ["DATABASE_URL"] = "sqlite+aiosqlite://"
os.environ["APP_DEBUG"] = "false"
# State files/dirs that default to live locations next to the code are
# redirected to a per-session temp dir via their existing env overrides.
# setdefault: the first conftest loaded wins (root vs tests/), and an
# operator-supplied path is honoured — unless it points inside mainfiles/,
# which the session guard below refuses.
_QA_STATE_DIR = Path(tempfile.mkdtemp(prefix="sangam-test-state-"))
for _qa_var, _qa_name in (
    ("SANGAM_FEATURE_FLAGS_PATH", "feature_flags.json"),  # QA-06
    ("CHROMA_DB_PATH", "chromadb"),
    ("SANGAM_HOOK_QUEUE_PATH", "hook_queue.json"),
    ("SANGAM_PHONE_APPROVAL_PATH", "phone_approval_tokens.json"),
    ("SANGAM_MEMORY_NOTES_DIR", "memory-notes"),
    ("SANGAM_LEARNINGS_DIR", "learnings"),
    ("SANGAM_ARTIFACT_REPRODUCE_STORE", "artifact_reproduce.json"),
    ("SANGAM_ARTIFACT_RENDER_CHECK_STORE", "artifact_render_check.json"),
):
    os.environ.setdefault(_qa_var, str(_QA_STATE_DIR / _qa_name))
del _qa_var, _qa_name
# Provider/connection secrets: settings reads the repo .env, so a direct
# pytest run on a real install would snapshot live keys (and a live Redis
# URL / MCP server list) into the test process. Blank them; tests that
# need a key set a fake one explicitly.
for _qa_secret in (
    "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "NVIDIA_NIM_API_KEY",
    "NVIDIA_API_KEY", "TOGETHER_API_KEY", "GROQ_API_KEY",
    "OPENROUTER_API_KEY", "DEEPSEEK_API_KEY", "MISTRAL_API_KEY",
    "GEMINI_API_KEY", "HF_TOKEN", "GATEWAY_API_KEY",
    "AZURE_OPENAI_API_KEY", "VOICE_OPENAI_API_KEY",
    "IMAGE_OPENAI_API_KEY", "VIDEO_GEN_API_KEY", "MUSIC_GEN_API_KEY",
    "JUPYTER_TOKEN", "WEB_SEARCH_API_KEY", "GITHUB_TOKEN",
    "REDIS_URL", "MCP_SERVERS_JSON",
):
    os.environ[_qa_secret] = ""
del _qa_secret
# MASTER_KEY sibling (P4-B1): settings snapshots it at import too.
if not os.environ.get("MASTER_KEY"):
    from cryptography.fernet import Fernet as _QA_Fernet

    os.environ["MASTER_KEY"] = _QA_Fernet.generate_key().decode()
    del _QA_Fernet


def _qa_assert_isolated(database_url, overrides_path, chroma_path, mainfiles_dir):
    """Refuse to run if test state still points at live locations.

    Pure check over explicit values so the probe test can prove the guard
    fires on a sentinel live path without ever touching a real database.
    """
    mainfiles = Path(mainfiles_dir).resolve()
    url = str(database_url).replace("\\", "/").lower()
    if "mainfiles/history" in url or url.rstrip("/").endswith("history/sangam.db"):
        raise RuntimeError(
            "QA-01 guard: DATABASE_URL points at the live database "
            f"({database_url!r}); refusing to run tests against it. "
            "The conftest early-env block must set an in-memory "
            "DATABASE_URL before any backend import."
        )
    for label, candidate in (
        ("feature-flag overrides", overrides_path),
        ("Chroma store", chroma_path),
    ):
        if candidate is None:
            continue
        resolved = Path(candidate).resolve()
        if resolved == mainfiles or mainfiles in resolved.parents:
            raise RuntimeError(
                f"QA-06 guard: {label} path {candidate!r} is inside "
                "mainfiles/ (live state); refusing to run tests "
                "against it."
            )


def pytest_sessionstart(session):
    """Session guard: fail the whole run before collection if the settings
    snapshot or state paths still bind live locations (e.g. backend was
    imported by a plugin before conftest, or an operator env override
    points into mainfiles/)."""
    for _path in (str(ROOT), str(ROOT / "mainfiles")):
        if _path not in sys.path:
            sys.path.insert(0, _path)
    from backend import database as _db  # noqa: PLC0415
    from backend import feature_flags as _ff  # noqa: PLC0415
    from backend.config import settings as _settings  # noqa: PLC0415

    _qa_assert_isolated(
        _settings.DATABASE_URL,
        _ff.OVERRIDES_PATH,
        os.environ.get("CHROMA_DB_PATH"),
        ROOT / "mainfiles",
    )
    engine = _db._engine  # guard must see an already-bound engine
    if engine is not None:
        _qa_assert_isolated(
            str(engine.url), None, None, ROOT / "mainfiles",
        )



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


# --- P26-HARNESS: mock-provider env isolation -------------------------------
# ~20 test files set SANGAM_MOCK_PROVIDER=1 at module level (the mock
# needs TEST_MODE=1 + SANGAM_MOCK_PROVIDER=1). Collection imports every
# file in a section before any test runs, so that one assignment leaked
# into the whole process: files that never asked for the mock saw it
# registered (the Phase 3 close-out "mock-provider registry leak"
# family; the registry itself already reconciles live via
# providers._reconcile_mock, but the env var stayed set). Isolation:
# a module that declares the var at module level (source scan, cached
# per path — collection import timing makes env-diff attribution
# unreliable, as pytest imports a module inside Module.collect, after
# pytest_pycollect_makemodule returns) gets it re-applied for its own
# tests only; every other test runs at the pre-collection baseline.
# The setup hook is authoritative per test, so a monkeypatch restore
# of the leaked value cannot re-leak past the next test. An
# operator-supplied baseline (var already set before collection) is
# honoured as-is: no isolation is applied then.
import re as _re

_MOCK_PROVIDER_BASELINE = os.environ.get("SANGAM_MOCK_PROVIDER")
_MOCK_PROVIDER_DECLARED: dict[str, bool] = {}
_MOCK_PROVIDER_DECLARATION = _re.compile(
    r"^os\.environ(?:\.setdefault\(|\[)[\"']SANGAM_MOCK_PROVIDER[\"']",
    _re.MULTILINE)


def _restore_mock_provider_baseline():
    if _MOCK_PROVIDER_BASELINE is None:
        os.environ.pop("SANGAM_MOCK_PROVIDER", None)
    else:
        os.environ["SANGAM_MOCK_PROVIDER"] = _MOCK_PROVIDER_BASELINE


def _module_declares_mock_provider(path):
    if path not in _MOCK_PROVIDER_DECLARED:
        try:
            source = Path(path).read_text(encoding="utf-8", errors="ignore")
        except OSError:
            source = ""
        _MOCK_PROVIDER_DECLARED[path] = bool(
            _MOCK_PROVIDER_DECLARATION.search(source))
    return _MOCK_PROVIDER_DECLARED[path]


def pytest_collection_finish(session):
    # Collection imports have leaked any module-level declaration
    # into the process env; reset to baseline before the first test.
    if _MOCK_PROVIDER_BASELINE != "1":
        _restore_mock_provider_baseline()


def pytest_runtest_setup(item):
    if _MOCK_PROVIDER_BASELINE != "1":
        path = str(Path(item.path).resolve()) if getattr(item, "path", None) else ""
        if path and _module_declares_mock_provider(path):
            os.environ["SANGAM_MOCK_PROVIDER"] = "1"
        else:
            _restore_mock_provider_baseline()
    _arm_test_timeout(item)


def pytest_runtest_teardown(item):
    _disarm_test_timeout()
    if _MOCK_PROVIDER_BASELINE != "1":
        _restore_mock_provider_baseline()


# --- P26-HARNESS: per-test timeout (s15 section-order hang bound) ------------
# A section run that hangs used to eat the isolated runner's whole
# timeout and die with a truncated dot log naming no test (the s15
# fragility recorded at the Phase 25 close). Bound each test instead:
# on expiry, dump every thread's stack (so the hang site is in the
# log) and fail that one test by name. Default 300 s — above every
# legitimate single test (the subprocess startup probes cap their
# child at 120 s) — overridable via SANGAM_TEST_TIMEOUT_SECONDS,
# 0 disables. SIGALRM is Unix/main-thread only; elsewhere (Windows
# laptop runs) this is a no-op and the runner timeout still applies.
import faulthandler as _faulthandler
import signal as _signal
import threading as _threading

_test_timeout_state = {"previous_handler": None}


def _test_timeout_seconds():
    raw = os.environ.get("SANGAM_TEST_TIMEOUT_SECONDS", "").strip()
    if not raw:
        return 300
    try:
        value = int(raw)
    except ValueError:
        return 300
    return value if value > 0 else None


def _arm_test_timeout(item):
    limit = _test_timeout_seconds()
    if limit is None or not hasattr(_signal, "SIGALRM"):
        return
    if _threading.current_thread() is not _threading.main_thread():
        return

    def _on_timeout(signum, frame):
        _faulthandler.dump_traceback(file=sys.stderr, all_threads=True)
        raise TimeoutError(
            f"P26-HARNESS per-test timeout: {item.nodeid} exceeded "
            f"{limit}s (SANGAM_TEST_TIMEOUT_SECONDS overrides, 0 disables)")

    _test_timeout_state["previous_handler"] = _signal.signal(
        _signal.SIGALRM, _on_timeout)
    _signal.setitimer(_signal.ITIMER_REAL, limit)


def _disarm_test_timeout():
    if not hasattr(_signal, "SIGALRM"):
        return
    if _threading.current_thread() is not _threading.main_thread():
        return
    _signal.setitimer(_signal.ITIMER_REAL, 0)
    if _test_timeout_state["previous_handler"] is not None:
        _signal.signal(_signal.SIGALRM, _test_timeout_state["previous_handler"])
        _test_timeout_state["previous_handler"] = None


@pytest.fixture
def real_pil():
    """Use the installed Pillow for a media test and restore the OCR stubs afterward."""
    # Round S-B: python-pptx binds PIL.Image at import time.
    # Swapping PIL in/out orphaned that reference — its plugin
    # registry emptied, so a later picture export silently
    # skipped the picture (order-dependent failure). Drop pptx
    # with the swap so it rebinds to the Pillow actually live.
    def _drop_pptx():
        for name in list(sys.modules):
            if name == "pptx" or name.startswith("pptx."):
                del sys.modules[name]

    _drop_pptx()
    saved = {name: module for name, module in sys.modules.items()
             if name == "PIL" or name.startswith("PIL.")}
    for name in saved:
        del sys.modules[name]
    try:
        import PIL.Image

        yield PIL.Image
    finally:
        _drop_pptx()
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

    # In-memory SQLite: already forced by the QA-01 early-env block at
    # the top of this file (before any backend import); restated here
    # only as defence in depth — the settings snapshot is what binds.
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
