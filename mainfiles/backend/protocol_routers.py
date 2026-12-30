"""protocol_routers.py — light router objects for protocol endpoints.

P33-PERF: the gateway (``/v1``, Ollama ``/api/tags|chat|generate``,
Gemini ``/v1beta``) and per-agent MCP (``/mcp``) route modules
register lazily (see ``backend.lazy_routes``), but ``backend.main``
must mount their routers at startup. The router objects — and
``GeminiError``, whose exception handler main registers at startup —
therefore live here, in a module that imports nothing beyond
FastAPI. The route modules import these same objects and register
their handlers on them when loaded (first request to their prefix,
background preload, or OpenAPI generation); identity is pinned in
tests/test_p33_perf_stress.py. ``SANGAM_LAZY_ROUTES=0`` restores
fully eager registration.
"""
from __future__ import annotations

from fastapi import APIRouter

gateway_router = APIRouter(prefix="/v1", tags=["gateway"])
ollama_router = APIRouter(prefix="/api", tags=["gateway-ollama"])
gemini_router = APIRouter(prefix="/v1beta", tags=["gateway-gemini"])
mcp_router = APIRouter()


class GeminiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message

    def body(self) -> dict:
        status_name = {400: "INVALID_ARGUMENT", 401: "UNAUTHENTICATED",
                       403: "PERMISSION_DENIED", 404: "NOT_FOUND",
                       429: "RESOURCE_EXHAUSTED"}.get(self.status, "INTERNAL")
        from .response_events import redact_secrets  # noqa: PLC0415

        return {"error": {"code": self.status,
                          "message": redact_secrets(self.message),
                          "status": status_name}}
