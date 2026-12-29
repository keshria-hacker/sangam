"""
main.py — application entrypoint. Run with:
    uvicorn main:app --reload --port 8001
"""
import os
import re
import sys
import time
import uuid
from collections.abc import Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

# --- Structured Logging (loguru) ---
from loguru import logger

from .api import public_router
from .api import router as api_router
# P33-PERF: protocol router objects live in the light
# backend.protocol_routers; gateway_v1/agent_mcp handlers register
# lazily on first protocol request (see backend.lazy_routes).
from .protocol_routers import GeminiError, gemini_router, gateway_router, mcp_router, ollama_router
from .anthropic_messages import AnthropicError
from .gateway import GatewayError
from .auth import bind_tool_owner, get_current_user, verify_csrf
from .auth import router as auth_router
from .config import APP_VERSION, BASE_DIR, clean_base_url, settings
from .database import init_db
from .middleware.request_id import RequestIDMiddleware
from .ratelimit import RateLimitMiddleware
from .security import EncryptionError
from .skills.api_skills import router as skills_router
# FIX6 seam / FIX16-SPEED: hook-approval + security tables must
# register with Base.metadata at import (188 tables); deferring
# their modules dropped 6 tables from fresh-DB create_all. The
# tables now live in light *_models modules, so registration no
# longer compiles backend.hooks / backend.security_guardrails.
from . import agent_approval_models as _agent_approval_models  # noqa: F401
from . import security_models as _security_models  # noqa: F401

# Configure loguru for production-ready structured logs.
# P9-PERF: enqueue=True moves formatting + sink I/O to loguru's
# writer thread. Synchronous sinks put two formatted INFO lines
# (stdout colourised + file) on every request's critical path —
# measured ~10-16 ms CPU/request on the Phase 9 VM, the single
# largest per-request cost in the stack. Log content, levels,
# rotation and redaction are unchanged; only who formats changes.
#
# WB-STARTUP: sink creation must never crash startup. enqueue=True
# builds a multiprocessing queue (semaphore in /dev/shm on Linux);
# when that is unavailable the whole backend died at import before
# serving anything (reproduced with a full /dev/shm). Fall back to a
# synchronous sink — slower logging beats Sangam not opening.
def _add_log_sink(sink, **kwargs) -> None:
    try:
        logger.add(sink, enqueue=True, **kwargs)
    except Exception:  # noqa: BLE001 — logging must not kill startup
        try:
            logger.add(sink, enqueue=False, **kwargs)
        except Exception:  # noqa: BLE001
            pass


logger.remove()
# WB-CODE: diagnose/backtrace OFF on both sinks. Loguru's defaults
# (diagnose=True) print every frame's local variable VALUES in an
# exception traceback — a login/provider-key handler frame carries
# the password / api_key local, so a 500 wrote the secret verbatim
# to stdout and logs/app.log, bypassing the message redactor below
# (which only sees the formatted message). The plain traceback
# (file/line/exception) is kept; locals are not.
# WB-STARTUP: _add_log_sink falls back enqueue -> synchronous -> no
# sink, so logging setup can never crash backend import.
_add_log_sink(
    sys.stdout,
    format="<green>{time:YYYY-MM-DD HH:mm:ss.SSS}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - <level>{message}</level>",
    # FIX7-SUBMIT: the console a person watches stays calm — warnings
    # and errors only (per-request INFO lines flooded the demo/start
    # window); the file sink below keeps full DEBUG detail, and
    # SANGAM_LOG_LEVEL=INFO restores the verbose console.
    level=os.environ.get("SANGAM_LOG_LEVEL", "WARNING").upper(),
    colorize=True,
    diagnose=False,
    backtrace=False,
)
# Also log to file with rotation for persistence
# Frozen desktop points SANGAM_LOG_DIR at SangamData/logs: BASE_DIR
# is the bundle _internal folder there (program folder, lost on
# update, possibly read-only).
_LOG_DIR = Path(os.environ.get("SANGAM_LOG_DIR") or BASE_DIR / "logs")
try:
    _LOG_DIR.mkdir(parents=True, exist_ok=True)
except Exception:  # noqa: BLE001 — read-only install still serves
    pass
_add_log_sink(
    _LOG_DIR / "app.log",
    rotation="10 MB",
    retention="7 days",
    compression="gz",
    format="{time:YYYY-MM-DD HH:mm:ss.SSS} | {level: <8} | {name}:{function}:{line} - {message}",
    level="DEBUG",
    diagnose=False,
    backtrace=False,
)

# SG-0543/SG-0582 (decision D-S2): redact secrets + machine-pattern PII at
# the logging boundary. The stdlib filter covers every ``logging`` call
# site; the loguru patcher covers the request-logging middleware above.
# Both are no-ops for ordinary text and never raise into the log call.
from .log_redaction import install_redacting_filter, redact_loguru_record

install_redacting_filter()
logger.configure(patcher=redact_loguru_record)


# OPT-3 (D-OPT3-3): /health never blocks on Ollama. A background task
# started in lifespan probes Ollama every 30 s and caches the status
# string; /health serves only the last-known value ("unknown" until the
# first probe completes — the same initial value the handler used
# before). This also removes the blackhole tail-risk: today a firewall
# that blackholes instead of refusing would stall /health for the full
# probe timeout on every uncached call.
_OLLAMA_STATUS_TTL_SECONDS = 30.0
_ollama_status_cache: dict[str, object] = {"value": "unknown", "probed_at": 0.0}


# D-OPT9-7 (P2-6): extension registrations that fail at startup used
# to vanish into a log line, leaving a silently-missing feature with
# no user-visible signal. Each failure is recorded here and surfaced
# in /health under ``extensions.skipped``. Cleared at the start of
# lifespan, so the list describes THIS startup; a skipped extension
# never flips /health to degraded — startup never failing on a
# broken extension is deliberate, visibility is the fix.
# P51B125-A (probed): the recorded error was the raw exception text,
# so a startup failure naming a key file or carrying a token rode
# verbatim in /health despite the old "no paths or secrets" claim.
# Only the plain sentence is recorded now; the detail stays in the
# redacted server log (see _startup_warning).
EXTENSION_REGISTRATION_SKIPPED: list[dict[str, str]] = []

_SKIPPED_EXTENSION_ERROR = (
    "This optional part could not start. "
    "Sangam still runs without it.")
_KNOWN_SKIPPED_EXTENSIONS = frozenset({
    "extensions", "memory", "voice", "image-gen", "skill packs",
    "teams", "learn", "response-quality", "analytics"})


def _plain_health_name(name: object) -> str:
    """A health-list name only when it is a known internal label.

    A shape check is not enough: an arbitrary token can be a
    perfectly plain-looking word, so only the names startup
    itself records are ever shown.
    """
    text = name.strip().lower() if isinstance(name, str) else ""
    return text if text in _KNOWN_SKIPPED_EXTENSIONS else "optional part"


def _record_skipped_extension(name: str, exc: BaseException) -> None:
    """Remember a failed extension registration for /health."""
    EXTENSION_REGISTRATION_SKIPPED.append({
        "name": _plain_health_name(name),
        "error": _SKIPPED_EXTENSION_ERROR,
    })


def startup_banner(env: dict | None = None) -> str:
    """The one plain line that tells the user Sangam is up and where.

    The address respects the actual start flow: the launcher
    (start.py / start.bat) passes ``SANGAM_OPEN_URL`` — the frontend
    address it auto-opens — plus the backend bind host/port and TLS
    state. Direct ``uvicorn backend.main:app`` runs fall back to the
    bound host/port (loopback:8001 by default; a wildcard bind is
    shown as 127.0.0.1, the address that works on this computer).
    Without this, a healthy startup looked broken and the user
    concluded Sangam was "unable to run" (2026-12-15 laptop photo).
    """
    import os as _os

    values = _os.environ if env is None else env
    if values.get("SANGAM_DESKTOP") == "1":
        # Desktop shell (desktop/shell.py): Sangam is already in its
        # own window — never tell the user to open a browser.
        return "Sangam is running in its desktop window."
    # P51B125-A (probed): a damaged launcher environment rode into
    # the console verbatim — a query token, a newline forging a
    # second banner line, a nonsense host/port the user then tried
    # to open. Only a bare http(s) origin is shown; anything else
    # falls back to the validated bound address (loopback:8001).
    def _env_text(key: str) -> str:
        value = values.get(key)
        return value.strip() if isinstance(value, str) else ""

    open_url = _env_text("SANGAM_OPEN_URL")
    _url_match = re.fullmatch(
        r"https?://(?:[a-zA-Z0-9.-]+|\[[a-fA-F0-9:]+\])"
        r"(?::([0-9]{1,5}))?/?", open_url)
    if not _url_match or (_url_match.group(1) and not
                          1 <= int(_url_match.group(1)) <= 65535):
        open_url = ""
    if not open_url:
        host = _env_text("SANGAM_BOUND_HOST") or "127.0.0.1"
        if host in ("0.0.0.0", "::", "[::]", ""):
            host = "127.0.0.1"
        elif re.fullmatch(r"[a-fA-F0-9:]+", host) and ":" in host:
            host = f"[{host}]"  # bare IPv6 literal
        elif host != "localhost" and not (
                re.fullmatch(r"\[[a-fA-F0-9:]+\]", host) or (
                    re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{1,3}){3}",
                                 host)
                    and all(int(part) <= 255
                            for part in host.split(".")))):
            # The bound address is an IP the launcher picked;
            # anything else is damaged config, not an address
            # to send the user to.
            host = "127.0.0.1"
        raw_port = _env_text("SANGAM_BOUND_PORT") or "8001"
        port = raw_port if raw_port.isdigit() and \
            1 <= int(raw_port) <= 65535 else "8001"
        scheme = "https" if values.get("SANGAM_TLS") == "1" else "http"
        open_url = f"{scheme}://{host}:{port}"
    return (f"Sangam is running — open {open_url} in your browser. "
            "Keep this window open while you use Sangam; "
            "press Ctrl+C here to stop it.")


def _desktop_warm_delay(seconds: float) -> float:
    """Extra warm-up delay in the desktop app.

    Owner 2026-12-20 23:07 IST: Sangam.exe white "not responding".
    At lifespan yield five warm jobs (router materialisation, lazy
    preload, code-graph scan, Chroma/tiktoken, Ollama model preload)
    plus deferred startup all hit the CPU in the same seconds
    WebView2 must first-paint the 454 KB frontend; on a weak laptop
    the renderer starves and Windows ghosts the window. In desktop
    mode (SANGAM_DESKTOP=1, set by the shell) warm-ups wait for
    first paint + sign-in; web mode keeps its measured timings.
    SANGAM_WARM_DELAY overrides the added seconds (0 disables)."""
    import os as _os

    if _os.environ.get("TEST_MODE") == "1":
        return 0.0  # deterministic suite; deferred startup is inline
    try:
        override = float(_os.environ.get("SANGAM_WARM_DELAY") or "")
        return max(0.0, override)
    except ValueError:
        pass
    return seconds if _os.environ.get("SANGAM_DESKTOP") == "1" else 0.0


def _warm_delay(web_seconds: float, desktop_seconds: float) -> float:
    """SWARM-B: stagger non-critical warm-ups in web mode too.

    Desktop keeps its longer hang-fix delays; web mode previously
    started code-graph scan + local-model preload in the same
    second as first paint / router materialisation, competing for
    the GIL with the first requests. Critical warm-ups (router,
    deferred reconciles, Ollama status probe) stay immediate.
    SANGAM_WARM_DELAY still overrides the desktop extra delay."""
    import os as _os

    if _os.environ.get("SANGAM_DESKTOP") == "1":
        return web_seconds + _desktop_warm_delay(desktop_seconds)
    return web_seconds


def _warm_first_chat_paths(delay_seconds: float = 1.0) -> None:
    """Warm the first chat turn's lazy imports in the background.

    WB-STARTUP profile: the first message after opening Sangam paid
    memory recall opening Chroma (~6.7 s cumulative here), the RAG
    client and tiktoken encoding load (~1.3 s) before the first
    token, even for a brand-new account with no memories. Those
    imports are deliberately lazy at startup; warming them just
    after the banner — while the user is on the welcome /
    sign-in screen — keeps startup fast and makes the first chat
    behave like every later one (0.26-0.61 s measured warm).
    FIX2-PERF: delay 5 s -> 1 s. A user who signs in and sends
    "hi" quickly reached the first chat before the 5 s delay plus
    the multi-second Chroma open had finished, so the warm-up raced
    the first message instead of preceding it; starting at 1 s
    spends the CPU during welcome/sign-in (light) rather than
    during the first reply (heavy).
    Best-effort per part; never raises.
    """
    import time as _time

    if delay_seconds > 0:
        _time.sleep(delay_seconds)
    try:
        # RT-D cold start: llm/providers/websearch + httpx left the
        # startup import (chat_stream_routes proxies/wrappers,
        # api/gateway/chats_routes lazy paths, http_client and
        # response_events lazy httpx); load them here, during
        # welcome/sign-in, so the first message does not pay the
        # compile inline. A message sent before this finishes loads
        # them on that one turn — slower once, never a false ready.
        from . import llm as _llm  # noqa: F401
        from . import websearch as _websearch  # noqa: F401
        import httpx as _httpx  # noqa: F401, PLC0415
    except Exception as exc:  # noqa: BLE001
        logger.debug(f"Provider warm-up skipped: {exc}")
    try:
        from .memory.store import _get_collection

        _get_collection()
    except Exception as exc:  # noqa: BLE001
        logger.debug(f"Memory warm-up skipped: {exc}")
    try:
        from .rag import _get_collection as _rag_collection

        _rag_collection()
    except Exception as exc:  # noqa: BLE001
        logger.debug(f"RAG warm-up skipped: {exc}")
    try:
        from .context_manager import _get_encoding_for_model

        _get_encoding_for_model("default")
    except Exception as exc:  # noqa: BLE001
        logger.debug(f"Tokenizer warm-up skipped: {exc}")
    try:
        # FIX6-SPEED: tool machinery (builtin registry + executor +
        # hooks) left the startup import; warm it here, during
        # welcome/sign-in, so the first tool-capable chat turn does
        # not pay it inline. Plain chat never waits on this.
        from .tools import builtin as _builtin_tools  # noqa: F401
        from .tools import executor as _tool_executor  # noqa: F401
    except Exception as exc:  # noqa: BLE001
        logger.debug(f"Tool warm-up skipped: {exc}")
    try:
        # RI-F speed: the mirrored secret-pattern lists compile
        # lazily (cold first-open no longer pays ~900 regex
        # compiles); compile them here so the first reply, error
        # or log scrub does not pay inline either.
        from .contracts import warm_secret_patterns as _warm_contracts
        from .response_events import warm_secret_patterns as _warm_events

        _warm_contracts()
        _warm_events()
    except Exception as exc:  # noqa: BLE001
        logger.debug(f"Secret-pattern warm-up skipped: {exc}")
    try:
        # RS-E: capability/continuation/response-intelligence left
        # the startup import (chat_stream_routes wrappers); load
        # them here, during welcome/sign-in, so the first message
        # does not pay the compile inline.
        from . import capability_orchestration as _cap  # noqa: F401
        from . import continuation as _cont  # noqa: F401
        from . import response_intelligence as _ri  # noqa: F401
        from . import response_postprocessor as _rp  # noqa: F401
        from .response_intelligence import (  # noqa: F401
            corrective_resolution as _ri_corr,
        )
        from .response_intelligence import current_info as _ri_cur  # noqa: F401
        from .response_intelligence import output_eval as _ri_eval  # noqa: F401
        from .response_intelligence import reference_resolution as _ri_ref  # noqa: F401
        from .response_intelligence import refusal as _ri_refusal  # noqa: F401
    except Exception as exc:  # noqa: BLE001
        logger.debug(f"Chat-intelligence warm-up skipped: {exc}")
    logger.debug("First-chat paths warmed")


def _startup_warning(what: str, exc: BaseException) -> None:
    """Plain-language startup warning: what failed, that Sangam still
    runs, and the technical detail last for anyone who needs it."""
    logger.warning(
        "An optional part could not start ({}) — Sangam will still "
        "run without it. Detail: {}", what, exc)


async def _probe_ollama_status() -> str:
    """One Ollama reachability probe; returns the /health status string."""
    from .http_client import async_client

    # P51B91-A: every other Ollama call site strips the base; this
    # probe did not, so OLLAMA_BASE_URL=...:11434/ probed
    # //api/tags and /health said http_301/404 while chat worked.
    base = clean_base_url(settings.OLLAMA_BASE_URL)
    if not base:
        return "unreachable"
    try:
        async with async_client(timeout=settings.HTTP_PROBE_TIMEOUT_SECONDS) as client:
            resp = await client.get(f"{base}/api/tags")
            return "connected" if resp.status_code == 200 else f"http_{resp.status_code}"
    except Exception:
        return "unreachable"


async def _ollama_status_refresher() -> None:
    """Refresh the cached Ollama status forever (started in lifespan)."""
    import asyncio as _asyncio

    while True:
        try:
            _ollama_status_cache["value"] = await _probe_ollama_status()
            _ollama_status_cache["probed_at"] = time.monotonic()
        except Exception as exc:  # noqa: BLE001 — a failed probe must never kill the refresher
            logger.debug(f"Ollama status probe failed: {exc}")
        await _asyncio.sleep(_OLLAMA_STATUS_TTL_SECONDS)


def _warm_included_routers(app: FastAPI) -> int:
    """OPT-3 (D-OPT3-2) / P4-E4 (D-P4-E4-1): warm FastAPI's lazy router materialisation.

    FastAPI 0.141.1 keeps ``include_router`` results lazy: the first
    request to ANY route materialises all 8 included routers (~580
    routes — dependency analysis + pydantic TypeAdapters, ~1.8 s).
    Calling ``effective_candidates()`` pays that cost once instead of
    stalling the first user request. D-P4-E4-1: lifespan starts this
    in a background thread instead of blocking on it, and ``/health``
    is registered before the included routers, so the readiness probe
    answers before the warm-up finishes; a first API request that
    lands early still works (FastAPI serialises the on-demand build
    behind its per-router lock). Best-effort and version
    tolerant: if a future FastAPI drops these internals, startup
    proceeds and the first request pays the cost as before.
    """
    warmed = 0
    for route in app.router.routes:
        if type(route).__name__ != "_IncludedRouter":
            continue
        candidates = getattr(route, "effective_candidates", None)
        if callable(candidates):
            candidates()
            warmed += 1
        low_priority = getattr(route, "effective_low_priority_routes", None)
        if callable(low_priority):
            low_priority()
    return warmed


class RequestLoggingMiddleware:
    """Log every request/response with timing and request ID for traceability.

    P9-PERF: pure ASGI (was BaseHTTPMiddleware, whose task group +
    memory streams buffered every streaming body — SSE included —
    and cost ~1 ms CPU/request/layer on the Phase 9 VM). Log lines,
    headers and the 500 envelope are unchanged; ``X-Process-Time``
    now measures to response start instead of to the buffered
    response object. ``dispatch`` remains for direct unit tests.
    """

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request_id = (scope.get("state") or {}).get(
            "request_id") or uuid.uuid4().hex[:12]
        method = scope.get("method", "")
        path = scope.get("path", "")
        client = (scope.get("client") or ("unknown",))[0]
        start_time = time.perf_counter()
        # P9-PERF: started at DEBUG (file sink only). The completed
        # line carries every field plus status/duration; two INFO
        # lines per request doubled log formatting + I/O for no
        # extra signal except hung-request forensics, which the
        # DEBUG file line preserves.
        logger.debug(
            "Request started | method={method} path={path} request_id={request_id} client={client}",
            method=method, path=path, request_id=request_id, client=client,
        )
        started = False

        async def send_with_headers(message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                process_time = time.perf_counter() - start_time
                logger.info(
                    "Request completed | method={method} path={path} request_id={request_id} status={status} duration_ms={duration_ms:.2f}",
                    method=method, path=path, request_id=request_id,
                    status=message["status"],
                    duration_ms=process_time * 1000,
                )
                headers = [
                    (k, v) for k, v in message.get("headers", [])
                    if k.lower() not in (
                        b"x-request-id", b"x-process-time",
                        b"x-content-type-options", b"x-xss-protection")
                ]
                present = {k.lower() for k, _v in headers}
                headers += [
                    (b"x-request-id", request_id.encode("latin-1")),
                    (b"x-process-time", f"{process_time:.4f}".encode()),
                    (b"x-content-type-options", b"nosniff"),
                    (b"x-xss-protection", b"0"),
                ]
                if b"x-frame-options" not in present:
                    headers.append((b"x-frame-options", b"DENY"))
                if b"referrer-policy" not in present:
                    headers.append(
                        (b"referrer-policy", b"strict-origin-when-cross-origin"))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_with_headers)
        except Exception:
            process_time = time.perf_counter() - start_time
            logger.exception(
                "Request failed | method={method} path={path} request_id={request_id} duration_ms={duration_ms:.2f}",
                method=method, path=path, request_id=request_id,
                duration_ms=process_time * 1000,
            )
            if started:
                raise
            # D-STAB7-2: the 500 body comes from the single error
            # constructor (http_error_body), like every other error
            # body — the legacy "detail" key plus the pinned envelope,
            # with request_id/correlation_id as documented aliases.
            from .contracts import http_error_body

            response = JSONResponse(
                status_code=500,
                content=http_error_body(500, "Internal server error",
                                        correlation_id=request_id),
            )
            await response(scope, receive, send)

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        # Use request ID from RequestIDMiddleware (already in request.state)
        request_id = getattr(request.state, "request_id", uuid.uuid4().hex[:12])
        start_time = time.perf_counter()

        # Log incoming request (DEBUG: see __call__)
        logger.debug(
            "Request started | method={method} path={path} request_id={request_id} client={client}",
            method=request.method,
            path=request.url.path,
            request_id=request_id,
            client=request.client.host if request.client else "unknown",
        )

        try:
            response = await call_next(request)
        except Exception:
            process_time = time.perf_counter() - start_time
            logger.exception(
                "Request failed | method={method} path={path} request_id={request_id} duration_ms={duration_ms:.2f}",
                method=request.method,
                path=request.url.path,
                request_id=request_id,
                duration_ms=process_time * 1000,
            )
            # D-STAB7-2: the 500 body comes from the single error
            # constructor (http_error_body), like every other error
            # body — the legacy "detail" key plus the pinned envelope,
            # with request_id/correlation_id as documented aliases.
            from .contracts import http_error_body

            return JSONResponse(
                status_code=500,
                content=http_error_body(500, "Internal server error",
                                        correlation_id=request_id),
            )

        process_time = time.perf_counter() - start_time
        logger.info(
            "Request completed | method={method} path={path} request_id={request_id} status={status} duration_ms={duration_ms:.2f}",
            method=request.method,
            path=request.url.path,
            request_id=request_id,
            status=response.status_code,
            duration_ms=process_time * 1000,
        )
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Process-Time"] = f"{process_time:.4f}"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers["X-XSS-Protection"] = "0"
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response


_FRONTEND_DIR = BASE_DIR / "frontend"


def _frontend_file_response(rel_path: str, request: Request | None = None):
    """Serve one frontend file (or the SPA index) — P7-2b same-origin.

    Delegates to frontend_static (shared with LanGateMiddleware's
    fast path, P9-PERF gzip); a missing asset is an honest 404."""
    from .frontend_static import static_file_response

    response = static_file_response(
        rel_path,
        accept_encoding=request.headers.get("accept-encoding") if request else None,
        if_none_match=(request.headers.get("if-none-match") or request.headers.get("x-sangam-if-none-match")) if request else None,
        query_string=request.url.query if request else "",
    )
    if response is None:
        raise HTTPException(status_code=404, detail="Not found")
    return response


def _register_extensions() -> None:
    """SWARM-B: every extension-registry projection, best-effort.

    Was nine synchronous import+register blocks inside lifespan
    before the yield (~0.18 s measured under load, more on a weak
    laptop), delaying readiness for a registry nothing at first
    paint, sign-in or /health needs. Lifespan now runs this in a
    background thread right after the yield (inline in TEST_MODE /
    SANGAM_DEFERRED_STARTUP=0, the deferred-startup precedent);
    /health reports ``startup.extensions_ready`` honestly until it
    finishes, and skipped registrations still surface by name."""
    # Foundation F1/F2: unify tools + skills into the extension registry.
    # Best-effort — the API works even if extension init fails.
    try:
        from .extensions import initialize_extensions
        initialize_extensions()
        logger.debug("Extensions initialized")
    except Exception as exc:  # noqa: BLE001
        _startup_warning("extensions", exc)
        _record_skipped_extension("extensions", exc)
    # Memory++: project long-term memory into the extension registry.
    try:
        from .memory import register_memory_extension
        if register_memory_extension():
            logger.debug("Memory extension registered")
    except Exception as exc:  # noqa: BLE001
        _startup_warning("memory", exc)
        _record_skipped_extension("memory", exc)
    # Voice: project voice I/O into the extension registry.
    try:
        from .voice import register_voice_extension
        if register_voice_extension():
            logger.debug("Voice extension registered")
    except Exception as exc:  # noqa: BLE001
        _startup_warning("voice", exc)
        _record_skipped_extension("voice", exc)
    # Image generation: project into the extension registry.
    try:
        from .image_gen import register_image_gen_extension
        if register_image_gen_extension():
            logger.debug("Image-gen extension registered")
    except Exception as exc:  # noqa: BLE001
        _startup_warning("image generation", exc)
        _record_skipped_extension("image-gen", exc)
    # Skill packs: project bundled packs into the extension registry.
    try:
        from .skills.packs import register_pack_extensions
        count = register_pack_extensions()
        if count:
            logger.info("Skill packs ready: {}", count)
    except Exception as exc:  # noqa: BLE001
        _startup_warning("skill packs", exc)
        _record_skipped_extension("skill packs", exc)
    # Multi-agent teams: project into the extension registry.
    try:
        from .teams import register_teams_extension
        if register_teams_extension():
            logger.debug("Teams extension registered")
    except Exception as exc:  # noqa: BLE001
        _startup_warning("teams", exc)
        _record_skipped_extension("teams", exc)
    # Learning mode: project into the extension registry.
    try:
        from .learn import register_learn_extension
        if register_learn_extension():
            logger.debug("Learn extension registered")
    except Exception as exc:  # noqa: BLE001
        _startup_warning("learning mode", exc)
        _record_skipped_extension("learn", exc)
    # Response quality: project into the extension registry.
    try:
        from .response_quality import register_quality_extension
        if register_quality_extension():
            logger.debug("Response-quality extension registered")
    except Exception as exc:  # noqa: BLE001
        _startup_warning("response quality", exc)
        _record_skipped_extension("response-quality", exc)
    # Analytics: project into the extension registry.
    try:
        from .analytics import register_analytics_extension
        if register_analytics_extension():
            logger.debug("Analytics extension registered")
    except Exception as exc:  # noqa: BLE001
        _startup_warning("analytics", exc)
        _record_skipped_extension("analytics", exc)


def create_app() -> FastAPI:
    """Create and configure the FastAPI application.

    This factory function allows tests to create an app instance after
    test-specific settings (e.g., DATABASE_URL) have been applied.
    """
    # Batch 6 LAN: env-based CORS/CSP extension. LAN origins are not
    # knowable at build time (the laptop's Wi-Fi IP is assigned by DHCP),
    # so the operator lists them explicitly, e.g.:
    #   SANGAM_EXTRA_ORIGINS=http://192.168.1.42:8001,http://192.168.1.42:5500
    # Never a wildcard: CORS is never silently opened to *.
    # SG-0152: a wildcard in the env var is dropped (not merged) — a
    # typo'd or malicious env value cannot open CORS to every origin.
    import os as _os

    # FIX11-SEC: only bare http(s) origins survive — an entry with
    # spaces/semicolons/a path is CSP injection through config
    # (these values land in connect-src) and a CORS entry that can
    # never match. Malformed entries are dropped, never widened.
    from .lan_pairing import valid_origin as _valid_origin

    _extra_origins = [
        origin.strip()
        for origin in _os.environ.get("SANGAM_EXTRA_ORIGINS", "").split(",")
        if _valid_origin(origin)
    ]
    # FIX6-SEC: a wildcard in ALLOWED_ORIGINS is dropped the same
    # way (SG-0152): with allow_credentials, a reflected wildcard
    # would let any site call the API with the owner's cookies.
    _cors_origins = list(dict.fromkeys([
        origin.strip() for origin in
        [*settings.ALLOWED_ORIGINS, *_extra_origins]
        if _valid_origin(origin)]))
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # D-OPT9-7: a fresh startup reports only its own skipped
        # registrations (create_app can run more than once per process
        # in tests; without this the list would accumulate across
        # startups and blame this boot for an earlier boot's failure).
        EXTENSION_REGISTRATION_SKIPPED.clear()
        _lifespan_t0 = time.perf_counter()
        app.state.startup_timings = {"extensions_ready": False}
        # Ensure required directories exist. P51B125-A (probed):
        # this one mkdir was unguarded, so a read-only/full uploads
        # folder killed startup with a raw path traceback while its
        # sibling folders below were best-effort. Plain words, no
        # path, and the recovery named.
        try:
            settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        except Exception:
            raise RuntimeError(
                "Sangam could not start because its uploads folder "
                "could not be created or opened. Check that the "
                "folder Sangam saves to is writable and the disk "
                "is not full, then start Sangam again. Nothing "
                "was changed.") from None
        # Best effort: frozen, BASE_DIR is the program folder and may
        # be read-only; user stores live in SangamData via env, so a
        # failed mkdir here must not stop Sangam opening.
        for _dir in (BASE_DIR / "history", _LOG_DIR):
            try:
                _dir.mkdir(parents=True, exist_ok=True)
            except OSError:
                pass
        await init_db()
        # Model gateway: legacy installs stored the configured gateway
        # API key under the old provider id; migrate it once so the
        # renamed gateway module keeps working.
        try:
            from sqlalchemy import update

            from .database import AsyncSessionLocal
            from .models import ProviderKey, ProviderModelLockout
            from .provider_keys import delete_provider_key_row, get_legacy_provider_key_row
            async with AsyncSessionLocal() as _s:
                # Owned keys are account-scoped and are not covered by
                # the ownerless-row migration below. Keep every key in
                # each account's pool under the canonical provider id.
                await _s.execute(
                    update(ProviderKey)
                    .where(ProviderKey.provider_id == "omniroute",
                           ProviderKey.user_id.is_not(None))
                    .values(provider_id="gateway")
                )
                await _s.execute(
                    update(ProviderModelLockout)
                    .where(ProviderModelLockout.provider_id == "omniroute",
                           ProviderModelLockout.user_id.is_not(None))
                    .values(provider_id="gateway")
                )
                row = await get_legacy_provider_key_row(_s, "omniroute")
                if row is not None:
                    _enc = row.api_key_encrypted
                    _s.expunge(row)
                    # Core DELETE: ORM delete cannot delete a legacy row
                    # whose PK column (user_id) is NULL.
                    await delete_provider_key_row(_s, "omniroute", None)
                    await _s.flush()
                    # Preserve the legacy (ownerless) state: the moved
                    # key stays unattributed, never guessed-owned.
                    if await get_legacy_provider_key_row(_s, "gateway") is None:
                        _s.add(ProviderKey(provider_id="gateway", user_id=None, api_key_encrypted=_enc))
                await _s.commit()
        except Exception as exc:  # noqa: BLE001
            logger.debug(f"Gateway key migration skipped: {exc}")
        # SWARM-B: extension registration off the readiness path
        # (see _register_extensions). Inline only where determinism
        # matters (tests / kill switch), exactly like deferred
        # startup below.
        import asyncio as _asyncio_ext
        import os as _os_ext

        app.state.startup_timings["db_ready_ms"] = round(
            (time.perf_counter() - _lifespan_t0) * 1000)
        if (_os_ext.environ.get("TEST_MODE") == "1"
                or _os_ext.environ.get("SANGAM_DEFERRED_STARTUP") == "0"):
            _register_extensions()
            app.state.startup_timings["extensions_ready"] = True
            app.state.extension_registration_task = None
        else:
            async def _register_extensions_bg() -> None:
                # P51B76-D: the one warm job with NO desktop stagger —
                # it imported/registered every extension in the same
                # seconds WebView2 first-paints, the exact starvation
                # the other delays exist to prevent.
                _ext_delay = _desktop_warm_delay(3.0)
                if _ext_delay:
                    await _asyncio_ext.sleep(_ext_delay)
                await _asyncio_ext.to_thread(_register_extensions)
                app.state.startup_timings["extensions_ready"] = True
                app.state.startup_timings["extensions_ms"] = round(
                    (time.perf_counter() - _lifespan_t0) * 1000)

            app.state.extension_registration_task = (
                _asyncio_ext.create_task(_register_extensions_bg()))
        # P41-PERF: deferred startup. The MCP connect, the scheduler
        # loops (each sleeps 30-60 s before its first tick; the
        # workflow/trigger loops are opt-in), the crash reconciles
        # and the calendar/watched-folder loops used to run inline
        # before the banner, importing ~460 KB of heavy modules
        # (workflows/kb_sync/crew/calendar/durable/mcp_catalogue,
        # now table-split) and — for MCP — potentially waiting on
        # external servers, all before first paint. They now run in
        # one background task created before the yield: imports
        # compile in a thread, then MCP connects, reconciles run
        # and loops start, seconds after the app answers. Every
        # step stays best-effort with its own warning, exactly as
        # before. TEST_MODE and SANGAM_DEFERRED_STARTUP=0 keep the
        # old inline order (deterministic suite / kill switch).
        import asyncio as _asyncio

        app.state.deferred_loop_tasks = []

        async def _deferred_startup() -> None:
            _ds_delay = _desktop_warm_delay(6.0)
            if _ds_delay:
                await _asyncio.sleep(_ds_delay)

            def _import_heavy() -> None:
                import importlib as _importlib

                for _name in ("backend.workflows", "backend.run_history",
                              "backend.durable_tasks", "backend.crew",
                              "backend.calendar_events", "backend.kb_sync",
                              "backend.mcp_catalogue", "backend.run_guardrails"):
                    try:
                        _importlib.import_module(_name)
                    except Exception:  # noqa: BLE001 — each step below warns by name
                        pass

            await _asyncio.to_thread(_import_heavy)
            # Foundation F3: connect configured MCP servers (best-effort).
            if settings.FEATURE_MCP:
                try:
                    from .mcp.bridge import setup_mcp_servers
                    configs = settings.mcp_server_configs()
                    if configs:
                        connected = await setup_mcp_servers(configs)
                        logger.info(f"MCP servers connected: {connected}")
                    # P8-BIG-1: reconnect catalogue servers the user
                    # approved+enabled in Library › MCP Servers.
                    from .database import AsyncSessionLocal
                    from .mcp_catalogue import reconnect_enabled
                    async with AsyncSessionLocal() as _mcp_db:
                        _cat = await reconnect_enabled(_mcp_db)
                    if _cat:
                        logger.info(f"MCP catalogue servers reconnected: {_cat}")
                except Exception as exc:  # noqa: BLE001
                    _startup_warning("MCP servers", exc)
            # Phase 3: workflow scheduler loop (opt-in via env, off in tests).

            # FIX7-REL: guarded like every sibling step — this was
            # the one unguarded step, so its failure killed every
            # reconcile and loop after it in this background task.
            try:
                from .workflows import start_workflow_scheduler

                app.state.deferred_loop_tasks.append(
                        _asyncio.create_task(start_workflow_scheduler()))
            except Exception as exc:  # noqa: BLE001
                _startup_warning("workflow scheduler", exc)
            # P3-3: run-trigger scheduler loop (opt-in via
            # SANGAM_RUN_TRIGGERS=1, off by default — no silent scheduled
            # runs). Best-effort — startup never fails on it.
            try:
                from .run_guardrails import start_run_trigger_scheduler

                app.state.deferred_loop_tasks.append(
                        _asyncio.create_task(start_run_trigger_scheduler()))
            except Exception as exc:  # noqa: BLE001
                _startup_warning("run-trigger scheduler", exc)
            # Workflow runs (D-WF-5, SG-0636): runs left ``running`` when the
            # process died are marked ``interrupted`` with their checkpoint
            # preserved for resume. Best-effort — startup never fails on it.
            try:
                from .workflows import reconcile_interrupted_workflow_runs

                _interrupted = await reconcile_interrupted_workflow_runs()
                if _interrupted:
                    logger.info("{} unfinished workflow run(s) from last time were "
                                "marked interrupted — you can resume them.", _interrupted)
            except Exception as exc:  # noqa: BLE001
                _startup_warning("workflow recovery", exc)
            # P3-3: agent runs left ``running`` when the process died are
            # marked ``interrupted`` the same way (run_history), with
            # their checkpointed steps kept for review / resume.
            # Best-effort — startup never fails on it.
            try:
                from .run_history import reconcile_interrupted_agent_runs

                _interrupted_agents = await reconcile_interrupted_agent_runs()
                if _interrupted_agents:
                    logger.info("{} unfinished agent run(s) from last time were "
                                "marked interrupted — you can resume them.", _interrupted_agents)
            except Exception as exc:  # noqa: BLE001
                _startup_warning("agent-run recovery", exc)
            # P3-21: durable tasks left ``claimed`` when the process died
            # are returned to ``queued`` the same way (durable_tasks),
            # with their checkpointed state kept — a document task resumes
            # from its saved sections, never from scratch. Claims newer
            # than the staleness window are left alone, so a live worker's
            # fresh claim is never stolen. Best-effort — startup never
            # fails on it.
            try:
                from .durable_tasks import reconcile_stale_tasks

                _stale_tasks = await reconcile_stale_tasks()
                if _stale_tasks:
                    logger.info("{} unfinished background task(s) from last time "
                                "were put back in the queue.", _stale_tasks)
            except Exception as exc:  # noqa: BLE001
                _startup_warning("background-task recovery", exc)
            # Phase 3 P3-16: crews left running by a crash are marked
            # interrupted the same way, with their worktrees listed as
            # orphaned (never auto-deleted at boot). Best-effort.
            try:
                from .crew import reconcile_interrupted_crews

                _interrupted_crews = await reconcile_interrupted_crews()
                if _interrupted_crews:
                    logger.info("{} unfinished crew run(s) from last time were "
                                "marked interrupted.", _interrupted_crews)
            except Exception as exc:  # noqa: BLE001
                _startup_warning("crew recovery", exc)
            # FIX6-REL: backup runs left ``running`` by a crash are
            # marked failed the same way (stale window inside, so a
            # live backup in another process is never falsely
            # failed). Best-effort — startup never fails on it.
            try:
                from .backup_jobs import reconcile_stale_backup_runs
                from .database import AsyncSessionLocal as _BackupSession

                async with _BackupSession() as _backup_db:
                    _stale_backups = await reconcile_stale_backup_runs(
                        _backup_db)
                if _stale_backups:
                    logger.info("{} unfinished backup(s) from last time "
                                "were marked interrupted.", _stale_backups)
            except Exception as exc:  # noqa: BLE001
                _startup_warning("backup recovery", exc)
            # FIX7-REL: media/crawl/automation rows left pending or
            # running by a crash settle the same way (stale window
            # inside; fresh and checkpoint-paused rows untouched).
            # Best-effort — startup never fails on it.
            try:
                from .database import AsyncSessionLocal as _JobSession
                from .job_recovery import reconcile_stale_jobs

                async with _JobSession() as _job_db:
                    _stale_jobs = await reconcile_stale_jobs(_job_db)
                if _stale_jobs:
                    logger.info("{} unfinished job(s) from last time "
                                "were marked interrupted.", _stale_jobs)
            except Exception as exc:  # noqa: BLE001
                _startup_warning("job recovery", exc)
            # P7-8: calendar reminder + subscription-refresh loop
            # (minutely; off in TEST_MODE, where tests drive it directly).
            try:
                from .calendar_events import start_calendar_reminder_loop
                app.state.deferred_loop_tasks.append(
                    _asyncio.create_task(start_calendar_reminder_loop()))
            except Exception as exc:  # noqa: BLE001
                _startup_warning("calendar reminders", exc)
            # P3-76 (D-P3-76-1): watched-folder auto-poll. Per-source
            # opt-in interval (default off); the loop only syncs sources
            # the user set an interval on.
            try:
                from .kb_sync import start_watched_folder_poller

                app.state.deferred_loop_tasks.append(
                    _asyncio.create_task(start_watched_folder_poller()))
            except Exception as exc:  # noqa: BLE001
                _startup_warning("watched folders", exc)
        import os as _os_deferred

        if (_os_deferred.environ.get("TEST_MODE") == "1"
                or _os_deferred.environ.get("SANGAM_DEFERRED_STARTUP") == "0"):
            await _deferred_startup()
            app.state.deferred_startup_task = None
        else:
            app.state.deferred_startup_task = _asyncio.create_task(
                _deferred_startup())
        # OPT-3 (D-OPT3-2) / P4-E4 (D-P4-E4-1): warm FastAPI's lazy
        # router materialisation in a BACKGROUND thread so the
        # readiness probe (and serving) is not blocked on the ~2 s
        # build — the first API request still works if it lands early
        # (FastAPI serialises the on-demand build behind its lock).
        # Best-effort — startup never fails on it. Kept on app.state
        # so the task is not garbage-collected mid-flight.
        def _warm_in_background() -> None:
            _delay = _desktop_warm_delay(4.0)
            if _delay:
                import time as _time_warm

                _time_warm.sleep(_delay)
            try:
                _warmed = _warm_included_routers(app)
                if _warmed:
                    logger.debug("Included routers warmed: {}", _warmed)
            except Exception as exc:  # noqa: BLE001
                logger.debug(f"Router warm-up skipped: {exc}")
            # P27-PERF: lazy route modules were deferred out of the
            # import path so startup/health answer sooner; load them
            # here in the background and re-warm, so a first click
            # into a lazy area does not pay import + included-router
            # re-materialisation (~0.2-0.45 s CPU measured). A click
            # that lands before this finishes still works: the
            # middleware loads its module on demand under the same
            # lock. SANGAM_LAZY_PRELOAD=0 keeps pure on-demand;
            # TEST_MODE skips it so the suite stays deterministic.
            try:
                import os as _os

                if (_os.environ.get("SANGAM_LAZY_PRELOAD") != "0"
                        and _os.environ.get("TEST_MODE") != "1"):
                    from .lazy_routes import lazy_enabled, preload_all

                    if lazy_enabled():
                        preload_all()
                        _warm_included_routers(app)
                        logger.debug("Lazy route modules preloaded")
            except Exception as exc:  # noqa: BLE001
                logger.debug(f"Lazy route preload skipped: {exc}")

        app.state.router_warm_task = _asyncio.create_task(
            _asyncio.to_thread(_warm_in_background)
        )
        # OPT-3 (D-OPT3-3): background Ollama status refresher — /health
        # serves the cached value and never blocks on the probe.
        async def _delayed_ollama_refresher() -> None:
            # P51B24-D: the one unstaggered warm job — its first
            # probe hit Ollama in the same seconds as first paint.
            _or_delay = _desktop_warm_delay(8.0)
            if _or_delay:
                await _asyncio.sleep(_or_delay)
            await _ollama_status_refresher()

        _ollama_task = _asyncio.create_task(_delayed_ollama_refresher())
        # OPT-1 (D-OPT1-4): warm the code graph in the background so
        # the first user request after a restart usually finds a ready
        # graph. Best-effort daemon thread — never delays or fails
        # startup. Off in tests (TEST_MODE=1) so the suite pays no
        # background-build CPU.
        try:
            import os as _os
            if _os.environ.get("TEST_MODE") != "1":
                from .code_graph import request_background_build

                _cg_delay = _warm_delay(10.0, 20.0)
                if _cg_delay:
                    import threading as _threading_cg

                    _threading_cg.Timer(
                        _cg_delay, request_background_build).start()
                else:
                    request_background_build()
                logger.debug("Code-graph background build started")
        except Exception as exc:  # noqa: BLE001
            _startup_warning("code-graph warm-up", exc)
        # WB-STARTUP: warm first-chat lazy imports (Chroma memory/RAG,
        # tiktoken) in the background after a short delay so first
        # paint and sign-in win the CPU first. Off in tests and with
        # SANGAM_FIRST_CHAT_WARM=0.
        try:
            import os as _os

            if (_os.environ.get("TEST_MODE") != "1"
                    and _os.environ.get("SANGAM_FIRST_CHAT_WARM") != "0"):
                app.state.first_chat_warm_task = _asyncio.create_task(
                    _asyncio.to_thread(
                        _warm_first_chat_paths,
                        1.0 + _desktop_warm_delay(19.0)))
                # FIX6-SPEED: preload the saved default local model
                # now, at backend start — earlier than the frontend
                # app-open warm by a whole page load + sign-in.
                from .providers.ollama import warm_saved_default_local_model

                async def _delayed_model_warm() -> None:
                    _mw_delay = _warm_delay(5.0, 20.0)
                    if _mw_delay:
                        await _asyncio.sleep(_mw_delay)
                    await warm_saved_default_local_model()

                app.state.local_model_warm_task = _asyncio.create_task(
                    _delayed_model_warm())
        except Exception as exc:  # noqa: BLE001
            _startup_warning("first-chat warm-up", exc)
        # print(), not logger: the banner is user-facing console
        # output, and the log redactor (rightly) redacts IPv4
        # addresses in log records — through the logger the address
        # to open came out as http://[REDACTED]:8001.
        # FIX7-SUBMIT: exactly one banner line on the console (the old
        # logger.info twin printed "Sangam is running" twice).
        app.state.startup_timings["ready_ms"] = round(
            (time.perf_counter() - _lifespan_t0) * 1000)
        logger.debug("Startup timings: {}", app.state.startup_timings)
        print(startup_banner(), flush=True)
        yield
        # P41-PERF: stop the deferred startup + every loop it started.
        if app.state.deferred_startup_task is not None:
            app.state.deferred_startup_task.cancel()
        for _loop_task in app.state.deferred_loop_tasks:
            _loop_task.cancel()
        _ollama_task.cancel()
        _ext_task = getattr(app.state, "extension_registration_task", None)
        if _ext_task is not None:
            _ext_task.cancel()
        # Cleanup auto-started Ollama process (if any)
        from .llm import _cleanup_ollama
        _cleanup_ollama()
        # Close the rate-limit store (Redis connection, if any)
        from .ratelimit_redis import close_rate_limit_store
        await close_rate_limit_store()
        # Foundation F3: close MCP server connections.
        try:
            from .mcp.bridge import shutdown_mcp_servers
            await shutdown_mcp_servers()
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"MCP shutdown skipped: {exc}")
        logger.info("Sangam has stopped.")

    # P9-PERF: exact-match route cache (see route_match_cache.py).
    # Guarded/idempotent; stock matching if FastAPI internals move.
    from .route_match_cache import install_route_match_cache

    install_route_match_cache()

    app = FastAPI(
        title=settings.APP_NAME,
        debug=settings.DEBUG,
        lifespan=lifespan,
    )
    app.state.design_frame_origins = [
        origin for origin in _cors_origins
        if re.fullmatch(r"https?://(?:[a-zA-Z0-9.-]+|\[[a-fA-F0-9:]+\])(?::[0-9]+)?", origin)
    ]

    # Add security headers (applied to every response)
    class SecurityHeadersMiddleware:
        """P9-PERF: pure ASGI (was BaseHTTPMiddleware); same headers.

        The CSP string is built once at app creation instead of on
        every response. ``setdefault`` headers are only added when
        absent; forced headers replace any existing value, exactly
        as the ``response.headers[...] = ...`` assignments did.
        """

        # FIX6-SEC: one shared builder with the static fast path
        # (lan_pairing.app_content_security_policy) — no cdnjs, no
        # 'unsafe-eval', no bare ws:; docs paths get DOCS_CSP.
        from .lan_pairing import (
            DOCS_CSP as _DOCS_CSP_TEXT,
        )
        from .lan_pairing import (
            PERMISSIONS_POLICY as _PP_TEXT,
        )
        from .lan_pairing import _is_docs_path as _is_docs

        _docs_path = staticmethod(_is_docs)
        from .lan_pairing import (
            app_content_security_policy as _build_csp,
        )

        _CSP = _build_csp(_extra_origins).encode("latin-1")
        _DOCS_CSP = _DOCS_CSP_TEXT.encode("latin-1")
        _PERMISSIONS_POLICY = _PP_TEXT.encode("latin-1")

        def __init__(self, app) -> None:
            self.app = app

        async def __call__(self, scope, receive, send) -> None:
            if scope["type"] != "http":
                await self.app(scope, receive, send)
                return

            async def send_with_headers(message) -> None:
                if message["type"] == "http.response.start":
                    forced = {
                        b"x-content-type-options": b"nosniff",
                        # FIX6-SEC: the legacy XSS auditor is gone
                        # from modern browsers and "1; mode=block"
                        # was itself exploitable in old ones; 0 is
                        # the current guidance (CSP does the work).
                        b"x-xss-protection": b"0",
                        b"permissions-policy": self._PERMISSIONS_POLICY,
                    }
                    # HSTS - only in production
                    if settings.ENV == "production":
                        forced[b"strict-transport-security"] = (
                            b"max-age=31536000; includeSubDomains; preload")
                    headers = [
                        (k, v) for k, v in message.get("headers", [])
                        if k.lower() not in forced
                    ]
                    present = {k.lower() for k, _v in headers}
                    headers += list(forced.items())
                    if b"content-security-policy" not in present:
                        csp = (self._DOCS_CSP
                               if self._docs_path(scope.get("path", ""))
                               else self._CSP)
                        headers.append((b"content-security-policy", csp))
                    if b"x-frame-options" not in present:
                        headers.append((b"x-frame-options", b"DENY"))
                    if b"referrer-policy" not in present:
                        headers.append(
                            (b"referrer-policy",
                             b"strict-origin-when-cross-origin"))
                    message = {**message, "headers": headers}
                await send(message)

            await self.app(scope, receive, send_with_headers)

    # P14-STRESS global request-body cap (innermost, so logging /
    # request-id / security headers wrap its honest 413s): ordinary
    # routes 8 MiB, recorded large tier (imports/chat/gateway/
    # office content) 40 MiB, multipart uploads MAX_UPLOAD_SIZE_MB
    # + overhead. See backend/middleware/body_limit.py.
    from .middleware.body_limit import BodyLimitMiddleware

    # P27-PERF: lazy route modules load on first request to their
    # prefix (see lazy_routes.py). Added first so it sits innermost:
    # LAN gate, rate limiting, CSRF and security headers all run
    # before an unauthenticated request can trigger a module import.
    from .lazy_routes import LazyRouteMiddleware

    app.add_middleware(LazyRouteMiddleware)
    app.add_middleware(BodyLimitMiddleware)

    # Request logging middleware (innermost - runs SECOND on request, after request_id is set)
    app.add_middleware(RequestLoggingMiddleware)

    # Request ID middleware (outermost - runs FIRST on request to set request.state.request_id)
    app.add_middleware(RequestIDMiddleware)

    # Security headers middleware (sets CSP and other response headers)
    app.add_middleware(SecurityHeadersMiddleware)

    # Add rate limiting middleware
    app.add_middleware(RateLimitMiddleware)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=_cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        # RV-B: every response header the frontend reads via
        # headers.get must be named here or a cross-origin page
        # (desktop :5500 -> :8001) silently reads null — file-delete
        # Undo, memory total/Load-more, Ollama-reachable and PDF/
        # photo size facts all vanished that way. Content-Type is
        # CORS-safelisted and needs no entry. Nothing sensitive is
        # exposed (no cookie/CSRF/signature/request-id headers);
        # tests/test_round_v_b_cors_plain_errors.py audits the
        # frontend reads against this list.
        expose_headers=[
            "X-Sangam-Incomplete-Providers", "X-Sangam-Models-Stale",
            "X-Sangam-History-Cursor", "X-Sangam-Export-Note",
            "X-Sangam-Pages", "X-Sangam-Size-Before",
            "X-Sangam-Size-After", "X-Sangam-Under-Target",
            "X-Sangam-Total", "X-Sangam-Has-More",
            "X-Sangam-Ollama-Reachable", "X-Sangam-Undo-Entry",
            "Content-Disposition", "ETag", "Retry-After",
            "X-RateLimit-Reset",
        ],
    )

    # P5-B: gzip JSON responses (chat list/history are 22-150 KB
    # uncompressed). Selective by construction — only application/json
    # is touched, SSE passes through byte-for-byte, streaming JSON is
    # compressed incrementally; see backend/middleware/json_gzip.py.
    from .middleware.json_gzip import JsonGzipMiddleware

    app.add_middleware(JsonGzipMiddleware)

    # P7-2b LanGate (fail-closed): non-loopback requests are 403
    # unless the single user's LAN_ENABLED is on (and TLS when
    # LAN_REQUIRE_TLS is on). Loopback — the laptop itself — is
    # always exempt. Added late so it wraps the stack: a dark LAN
    # surface should not even reach logging/CSRF/routing.
    from .lan_pairing import LanGateMiddleware

    app.add_middleware(LanGateMiddleware)

    # SG-0590 (D-CQ-2): every HTTP error carries the pinned envelope.
    # FastAPI's default handler returns only {"detail": ...}; this central
    # handler covers all 766 HTTPException raise sites at once (plus
    # request-validation 422s) while preserving the legacy "detail" key,
    # the status code, and the exception's headers, so existing clients
    # keep working and new clients can rely on error.code +
    # correlation_id. The 500 path in RequestLoggingMiddleware already
    # returns this shape and is unchanged.
    @app.exception_handler(GatewayError)
    async def gateway_error_handler(request: Request, exc: GatewayError):
        # P7-4: /v1 errors are OpenAI-shaped for external tools.
        return JSONResponse(status_code=exc.status, content=exc.body())

    @app.exception_handler(AnthropicError)
    async def anthropic_error_handler(request: Request, exc: AnthropicError):
        # P8-EXT-1: /v1/messages errors are Anthropic-shaped.
        return JSONResponse(status_code=exc.status, content=exc.body())

    @app.exception_handler(GeminiError)
    async def gemini_error_handler(request: Request, exc: GeminiError):
        return JSONResponse(status_code=exc.status, content=exc.body())

    # P51B125-A (probed): routing itself raises Starlette's
    # HTTPException (405 on POST /health, bare "Method Not
    # Allowed" with no envelope), which the FastAPI-class handler
    # below never saw. Same plain envelope for both classes; the
    # exact-class registration keeps FastAPI raises on theirs.
    from starlette.exceptions import (
        HTTPException as _StarletteHTTPException)

    @app.exception_handler(_StarletteHTTPException)
    async def starlette_http_exception_handler(
            request: Request, exc: _StarletteHTTPException):
        from .contracts import correlation_id_for, http_error_body

        return JSONResponse(
            status_code=exc.status_code,
            content=http_error_body(
                exc.status_code, exc.detail,
                correlation_id=correlation_id_for(request)),
            headers=dict(exc.headers) if exc.headers else None,
        )

    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException):
        from .contracts import correlation_id_for, http_error_body

        correlation_id = correlation_id_for(request)
        return JSONResponse(
            status_code=exc.status_code,
            content=http_error_body(exc.status_code, exc.detail,
                                    correlation_id=correlation_id),
            headers=dict(exc.headers) if exc.headers else None,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        from .contracts import (
            correlation_id_for,
            http_error_body,
            validation_error_details,
        )

        correlation_id = correlation_id_for(request)
        # Only loc/msg/type per error: exc.errors() can echo submitted
        # values (input/ctx), which must never leak into an error body.
        # P51B4-C: bounded list + true total (validation_error_details).
        details = validation_error_details(exc.errors())
        # D-STAB7-2: one error shape — `detail` is the string every
        # other error body carries (the frontend's ApiError reads
        # `detail` as the message, so a list here produced a
        # nonsensical one); the per-field list lives only in
        # `error.details.errors`, where it already was.
        return JSONResponse(
            status_code=422,
            content=http_error_body(
                422, "Request validation failed",
                correlation_id=correlation_id,
                details=details),
        )

    # FIX2-REL: a pydantic ValidationError raised inside a handler
    # (a model constructed from raw user input, e.g. PaginationParams
    # before its offset clamp) is a client-input problem, not a 500.
    # Same plain 422 envelope as RequestValidationError; only
    # loc/msg/type per error, never the submitted value.
    from pydantic import ValidationError as _PydanticValidationError

    @app.exception_handler(_PydanticValidationError)
    async def pydantic_validation_handler(request: Request, exc: _PydanticValidationError):
        from .contracts import (
            correlation_id_for,
            http_error_body,
            validation_error_details,
        )

        details = validation_error_details(exc.errors())
        return JSONResponse(
            status_code=422,
            content=http_error_body(
                422, "Request validation failed",
                correlation_id=correlation_id_for(request),
                details=details),
        )

    # D-STAB14-8: a bad/missing MASTER_KEY is a server misconfiguration,
    # not a per-request failure — it must surface as a named 503, not a
    # generic 500. EncryptionError's messages name the misconfiguration
    # ("MASTER_KEY not set. Generate one with: ..." /
    # "Invalid MASTER_KEY (not a valid Fernet key): Fernet key
    # must be 32 url-safe base64-encoded bytes.") and carry no key material, so they are
    # safe to return. Without this handler the RequestLoggingMiddleware
    # 500 path swallows the cause (verified live: PUT provider key with
    # run_smoke.sh's placeholder key answered 500 "Internal server
    # error"). The handler runs inside call_next, so it fires before
    # the middleware's catch-all.
    @app.exception_handler(EncryptionError)
    async def encryption_exception_handler(request: Request, exc: EncryptionError):
        from .contracts import correlation_id_for, http_error_body

        return JSONResponse(
            status_code=503,
            content=http_error_body(503, str(exc),
                                    correlation_id=correlation_id_for(request)),
        )

    # FIX4-REL: storage failures and write conflicts are user-actionable
    # states, not generic 500s. Measured before: disk-full save,
    # read-only login and a locked write (after a 30 s hang) all
    # answered 500 "Internal server error"; 7 of 8 concurrent
    # same-username registrations 500'd on the unique race. Plain
    # recovery wording, whether it saved, no raw SQL/paths. Routes
    # that handle these errors themselves are unaffected — handlers
    # only see what escapes a route.
    from sqlalchemy.exc import IntegrityError as _IntegrityError
    from sqlalchemy.exc import OperationalError as _OperationalError

    @app.exception_handler(_OperationalError)
    async def operational_error_handler(request: Request, exc: _OperationalError):
        from .contracts import correlation_id_for, http_error_body
        from .database import plain_db_error

        logger.warning("Database operational error on {} {}: {}",
                       request.method, request.url.path, exc)
        plain = plain_db_error(exc)
        status, message = plain if plain is not None else (
            503, "Sangam's database could not complete this, so it "
                 "was not saved. Try again; if it keeps happening, "
                 "restart Sangam.")
        # FIX5-REL: a locked/busy database is retryable soon; say
        # when, so clients (and the phone) back off instead of
        # hammering or hanging. The busy wait itself is bounded
        # (database.SQLITE_BUSY_TIMEOUT_SECONDS, was 30 s).
        headers = ({"Retry-After": "5"}
                   if "was busy with another write" in message else None)
        return JSONResponse(
            status_code=status,
            content=http_error_body(
                status, message,
                correlation_id=correlation_id_for(request)),
            headers=headers,
        )

    @app.exception_handler(_IntegrityError)
    async def integrity_error_handler(request: Request, exc: _IntegrityError):
        from .contracts import correlation_id_for, http_error_body

        logger.warning("Database integrity conflict on {} {}: {}",
                       request.method, request.url.path, exc)
        return JSONResponse(
            status_code=409,
            content=http_error_body(
                409, "That already exists or conflicts with something "
                     "already saved, so nothing new was saved. "
                     "Refresh and try again.",
                correlation_id=correlation_id_for(request)),
        )

    @app.exception_handler(OSError)
    async def os_error_handler(request: Request, exc: OSError):
        # Only the storage classes get plain wording; every other
        # OSError keeps the generic 500 path (re-raised into the
        # logging middleware) so real bugs stay loud.
        import errno as _errno

        from .contracts import correlation_id_for, http_error_body

        if exc.errno in (_errno.ENOSPC, _errno.EDQUOT):
            status, message = 507, (
                "Your disk is full, so Sangam could not save this. "
                "Nothing from this request was saved. Free some "
                "space, then try again.")
        elif exc.errno == _errno.EROFS:
            status, message = 503, (
                "The disk Sangam saves to is read-only right now, "
                "so this could not be saved. Make it writable, "
                "then try again.")
        else:
            raise exc
        logger.warning("Storage OSError on {} {}: {}",
                       request.method, request.url.path, exc)
        return JSONResponse(
            status_code=status,
            content=http_error_body(
                status, message,
                correlation_id=correlation_id_for(request)),
        )

    # Add CSRF validation middleware (after CORS, before protected routes).
    # P9-PERF: pure ASGI (was @app.middleware("http") = BaseHTTPMiddleware).
    # verify_csrf reads only method/path/headers/cookies, so a
    # body-less Request(scope) is exact; stack position is unchanged.
    class CsrfMiddleware:
        def __init__(self, app) -> None:
            self.app = app

        async def __call__(self, scope, receive, send) -> None:
            if scope["type"] != "http":
                await self.app(scope, receive, send)
                return
            request = Request(scope)
            try:
                await verify_csrf(request)
            except HTTPException as exc:
                from .contracts import correlation_id_for, http_error_body

                response = JSONResponse(
                    status_code=exc.status_code,
                    content=http_error_body(
                        exc.status_code, exc.detail,
                        correlation_id=correlation_id_for(request)),
                )
                await response(scope, receive, send)
                return
            await self.app(scope, receive, send)

    app.add_middleware(CsrfMiddleware)

    # FIX6-SEC: whole-app Host validation, outermost (added last):
    # a DNS-rebinding name is refused 400 before CSRF, the LAN gate,
    # static serving or routing. Loopback/LAN-IP/hostname/Tailscale
    # shapes pass with no configuration; a custom public hostname
    # passes only when the operator named it (SANGAM_ALLOWED_HOSTS,
    # SANGAM_EXTRA_ORIGINS, or ALLOWED_ORIGINS). See lan_pairing.
    from .lan_pairing import HostValidationMiddleware, allowed_hosts_from_env

    app.add_middleware(
        HostValidationMiddleware,
        allowed=allowed_hosts_from_env(
            _extra_origins, settings.ALLOWED_ORIGINS))

    # D-P4-E4-1: /health and / are registered BEFORE the included
    # routers, so the readiness probe matches without walking
    # (and materialising) any included router — the probe stays
    # fast while the router warm-up runs in the background.
    # --- Enhanced Health Endpoint ---
    # P51B125-A (probed): /ready, /readyz and /healthz answered
    # 200 with the web page (SPA fallback), so a machine probe
    # read "ready" from HTML; HEAD /health was a bare 405. The
    # machine spellings now answer plain JSON, HEAD included.
    _ready_cache: dict[str, object] = {"at": 0.0, "ok": False}

    async def _database_answering() -> bool:
        from sqlalchemy import text

        from .database import engine

        try:
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            return True
        except Exception as exc:  # noqa: BLE001 — plain state only
            logger.warning("Health database check failed: {}", exc)
            return False

    @app.api_route("/healthz", methods=["GET", "HEAD"],
                   include_in_schema=False)
    async def healthz():
        """Plain liveness: Sangam itself is answering."""
        return JSONResponse(
            content={"status": "ok", "app": settings.APP_NAME,
                     "message": "Sangam is running."},
            status_code=200)

    @app.api_route("/ready", methods=["GET", "HEAD"],
                   include_in_schema=False)
    @app.api_route("/readyz", methods=["GET", "HEAD"],
                   include_in_schema=False)
    async def readiness():
        """Plain readiness: Sangam and its database are answering.

        Minimal body for every caller (no dependency detail to
        read from the LAN); the database answer is cached for
        two seconds so a probe cannot hammer it.
        """
        now = time.monotonic()
        if now - float(_ready_cache["at"]) >= 2.0:
            _ready_cache["ok"] = await _database_answering()
            _ready_cache["at"] = now
        if _ready_cache["ok"]:
            return JSONResponse(
                content={"status": "ready", "app": settings.APP_NAME,
                         "message": "Sangam is ready to use."},
                status_code=200)
        return JSONResponse(
            content={"status": "not_ready", "app": settings.APP_NAME,
                     "message": "Sangam is running, but its "
                                "database is not answering yet. "
                                "Wait a moment and try again; if "
                                "it keeps happening, restart "
                                "Sangam."},
            status_code=503)

    @app.api_route("/health", methods=["GET", "HEAD"],
                   operation_id="health_check_health_get")  # Suite Y1: deterministic OpenAPI (set-order flipped get/head)
    async def health_check(request: Request = None):
        """Comprehensive health check with dependency status.

        FIX5-SEC: the detailed body (version, feature flags,
        extension/MCP inventory, circuit breakers, database and
        Ollama state) is loopback-only (peer + Host, so a
        DNS-rebinding site cannot read it either). Any other
        caller — a LAN device with LAN on, a pairing/health
        probe — gets plain liveness, the same shape as
        /api/health, with no dependency detail and no database
        probe to hammer. The laptop/launcher probe is loopback
        and keeps the full readiness answer.
        """
        from .lan_pairing import is_trusted_loopback

        client_host = request.client.host if request and request.client else None
        host_header = request.headers.get("host") if request else None
        if not is_trusted_loopback(client_host, host_header):
            return JSONResponse(
                content={"status": "ok", "app": settings.APP_NAME},
                status_code=200)
        checks = {
            "status": "healthy",
            "app": settings.APP_NAME,
            "version": APP_VERSION,
            "database": "unknown",
            "ollama": "unknown",
        }
        # Foundation: API version + feature flags. Mock-safe: when settings is
        # a test double (MagicMock), degrade to JSON-safe defaults instead of
        # leaking mock objects into the response body.
        api_version = getattr(settings, "API_VERSION", "v1")
        checks["api_version"] = (
            api_version if isinstance(api_version, str) and
            re.fullmatch(r"v[0-9]{1,3}", api_version) else "v1")
        try:
            flags = settings.feature_flags() if hasattr(settings, "feature_flags") else {}
            # P51B125-A: only plain internal flag names ride; a
            # damaged settings double cannot echo arbitrary text.
            checks["features"] = (
                {k: bool(v) for k, v in flags.items()
                 if isinstance(k, str) and
                 re.fullmatch(r"[a-z][a-z0-9_]{0,63}", k)}
                if isinstance(flags, dict) else {}
            )
        except Exception:  # noqa: BLE001 — health must never 500 on flags
            checks["features"] = {}

        # Check database. FIX4-REL: /health is unauthenticated;
        # the raw exception can carry the database path/URL.
        # Plain state here, the detail stays in server logs.
        if await _database_answering():
            checks["database"] = "connected"
        else:
            checks["database"] = "error"
            checks["status"] = "degraded"

        # Check Ollama (if configured) — OPT-3 (D-OPT3-3): serve the
        # last-known status from the background refresher; /health never
        # blocks on the probe. "unknown" until the first probe completes.
        _ollama_value = _ollama_status_cache["value"]
        checks["ollama"] = (
            _ollama_value if isinstance(_ollama_value, str) and
            re.fullmatch(r"unknown|connected|unreachable|http_[0-9]{3}",
                         _ollama_value) else "unknown")

        # Foundation: extension registry status
        try:
            from .extensions import extensions as _extensions
            checks["extensions"] = {
                "registered": len(_extensions.list_all()),
                "enabled": len(_extensions.list_enabled()),
                # D-OPT9-7 (P2-6): registrations that failed at startup
                # are listed here (copied, never aliased) so a broken
                # extension is visible instead of a silent log line.
                # A skipped extension does NOT flip /health to
                # degraded — startup never failing on them is deliberate.
                # P51B125-A: re-sanitised on read too, so even a
                # directly-poisoned list cannot echo raw text.
                "skipped": [
                    {"name": _plain_health_name(
                        entry.get("name") if isinstance(entry, dict)
                        else None),
                     "error": _SKIPPED_EXTENSION_ERROR}
                    for entry in EXTENSION_REGISTRATION_SKIPPED],
            }
        except Exception:
            checks["extensions"] = "unavailable"

        # Foundation: MCP servers (plain names only, P51B125-A)
        try:
            from .mcp.bridge import _clients as _mcp_clients
            checks["mcp_servers"] = sorted(
                name for name in _mcp_clients
                if isinstance(name, str) and re.fullmatch(
                    r"[A-Za-z0-9][A-Za-z0-9 _.-]{0,63}", name))
        except Exception:
            checks["mcp_servers"] = "unavailable"

        # Foundation: provider circuit breakers (plain ids/states)
        try:
            from .providers.resilience import breakers as _breakers
            _states = _breakers.states()
            checks["circuit_breakers"] = (
                {k: v for k, v in _states.items()
                 if isinstance(k, str) and isinstance(v, str) and
                 re.fullmatch(r"[a-z][a-z0-9_.-]{0,63}", k) and
                 re.fullmatch(r"[a-z][a-z0-9_]{0,31}", v)}
                if isinstance(_states, dict) else "unavailable")
        except Exception:
            checks["circuit_breakers"] = "unavailable"

        # SWARM-B: honest startup phase/timings for readiness
        # diagnosis (extensions may still be registering in the
        # background; that never flips status to degraded).
        # P51B125-A (probed): the timings dict rode verbatim, so
        # any text placed in it echoed in /health. Known keys
        # with number/yes-no values only.
        try:
            _timings = request.app.state.startup_timings
            checks["startup"] = {
                k: v for k, v in _timings.items()
                if k in ("extensions_ready", "db_ready_ms",
                         "extensions_ms", "ready_ms")
                and isinstance(v, (bool, int, float))
                and v == v and abs(v) != float("inf")
            } if isinstance(_timings, dict) else {}
        except Exception:  # noqa: BLE001 — health must never 500
            checks["startup"] = {}
        # One plain sentence a person can act on, beside the
        # machine fields the probes already read.
        checks["message"] = (
            "Sangam is running and its database is answering."
            if checks["status"] == "healthy" else
            "Sangam is running, but its database is not "
            "answering. Wait a moment and try again; if it "
            "keeps happening, restart Sangam.")
        status_code = 200 if checks["status"] == "healthy" else 503
        return JSONResponse(content=checks, status_code=status_code)


    @app.get("/")
    async def root(request: Request):
        # P7-2b: the backend serves the frontend same-origin (the
        # phone opens http://<lan-ip>:8001/). Browsers get the SPA;
        # API clients (Accept without text/html) keep the JSON info.
        if "text/html" in (request.headers.get("accept") or ""):
            return _frontend_file_response("index.html", request)
        # FIX5-SEC: do not advertise the loopback-only docs
        # surface to LAN/rebinding callers.
        from .lan_pairing import is_trusted_loopback

        client_host = request.client.host if request.client else None
        if is_trusted_loopback(client_host, request.headers.get("host")):
            return {"app": settings.APP_NAME, "status": "running",
                    "docs": "/docs"}
        return {"app": settings.APP_NAME, "status": "running"}

    # Public endpoints first (no auth required)
    app.include_router(public_router, prefix=settings.API_PREFIX)
    app.include_router(auth_router, prefix=settings.API_PREFIX)
    # Protected endpoints (require valid Bearer token)
    app.include_router(api_router, prefix=settings.API_PREFIX, dependencies=[Depends(bind_tool_owner)])
    app.include_router(skills_router, prefix=settings.API_PREFIX, dependencies=[Depends(get_current_user)])
    # P3-33: per-agent MCP server. Mounted WITHOUT an /api prefix on
    # purpose — it is a protocol endpoint for MCP clients, not part of
    # the REST API surface, so the /api route table (§13.2) and its
    # drift pin are unaffected. Same auth as the API (bind_tool_owner
    # implies get_current_user); no anonymous access.
    app.include_router(mcp_router, dependencies=[Depends(bind_tool_owner)])
    # P7-4 ONE SANGAM KEY: OpenAI-compatible inbound gateway at /v1
    # (app root, like MCP — external tools use base_url=<origin>/v1).
    # Auth + PAT scope rules run inside gateway_user so failures leave
    # in OpenAI shape, not the Sangam envelope.
    app.include_router(gateway_router)
    # P8-CONN-1: Ollama (/api/tags|chat|generate) + Gemini (/v1beta)
    # inbound shapes on the same Sangam key; auth inside the routes.
    app.include_router(ollama_router)
    app.include_router(gemini_router)

    # Foundation F6: versioned API aliases. /api/v1/* mirrors /api/* so future
    # breaking changes can ship under /api/v2 while clients migrate.
    # Mock-safe: when settings is a test double (MagicMock), degrade to the
    # default version instead of leaking mock objects into route prefixes.
    _api_version = getattr(settings, "API_VERSION", "v1")
    api_v1 = f"/api/{_api_version if isinstance(_api_version, str) and _api_version.strip() and not _api_version.startswith('<') else 'v1'}"
    app.include_router(public_router, prefix=api_v1)
    app.include_router(auth_router, prefix=api_v1)
    app.include_router(api_router, prefix=api_v1, dependencies=[Depends(bind_tool_owner)])
    app.include_router(skills_router, prefix=api_v1, dependencies=[Depends(get_current_user)])

    # P7-2b D1: same-origin frontend. Registered AFTER every API
    # router so it can never shadow /api, /docs, /health or /mcp;
    # unknown /api paths still 404 as JSON. SPA fallback serves
    # index.html (no-store) for browser paths like /pair.
    @app.get("/pair")
    async def pair_page(request: Request):
        return _frontend_file_response("index.html", request)

    # Unknown /api paths are 404 JSON for every method, not 405 from
    # the GET SPA fallback below (P7-19 surfaces milestone).
    @app.api_route("/api/{full_path:path}",
                   methods=["POST", "PUT", "PATCH", "DELETE"],
                   include_in_schema=False)
    async def api_not_found(full_path: str):
        raise HTTPException(status_code=404, detail="Not found")

    @app.get("/{full_path:path}")
    async def frontend_fallback(full_path: str, request: Request):
        if full_path.startswith(("api/", "api")) and (
                full_path == "api" or full_path.startswith("api/")):
            raise HTTPException(status_code=404, detail="Not found")
        # P51B125-A (probed): the machine spelling /version
        # answered 200 with the web page. The version lives at
        # /api/version (sign-in required, by design); the bare
        # spelling is an honest plain 404, never HTML-as-success.
        if full_path == "version":
            raise HTTPException(status_code=404, detail="Not found")
        return _frontend_file_response(full_path, request)

    # P27-PERF: OpenAPI generation force-loads lazy route modules
    # first, so the cached schema always contains every route.
    from .lazy_routes import install_openapi_hook

    install_openapi_hook(app)
    return app


# Module-level app instance for uvicorn
app = create_app()
