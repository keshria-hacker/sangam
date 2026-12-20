"""
gateway_config.py — user-configured model-gateway endpoint, stored outside git.

Sangam can auto-discover LLMs from any OpenAI-compatible aggregation
endpoint: once configured, its models appear in the model selector
automatically. The user supplies the endpoint (a local gateway or any
cloud host); Sangam ships no default cloud host.

Config lives in ``mainfiles/gateway.json`` (gitignored; legacy installs
may still have ``mainfiles/omniroute.json``, which is read as a
fallback). The API key itself is stored encrypted in the ProviderKey
table via the normal key flow; only the endpoint URL lives here.
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

from .json_store import atomic_write_text

DEFAULT_LOCAL_ENDPOINT = "http://localhost:20128/v1"
DEFAULT_CLOUD_ENDPOINT = ""

_BASE_DIR = Path(__file__).resolve().parent.parent          # <root>/mainfiles
_CONFIG_PATH = Path(os.environ.get("SANGAM_GATEWAY_CONFIG_PATH") or _BASE_DIR / "gateway.json")  # frozen desktop: SangamData
# Legacy installs wrote the endpoint to the old-named file; keep it readable.
_LEGACY_CONFIG_PATH = _BASE_DIR / "omniroute.json"

_lock = threading.RLock()


def _read() -> dict:
    for path in (_CONFIG_PATH, _LEGACY_CONFIG_PATH):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
    return {}


def get_endpoint() -> str:
    """Return the configured gateway base URL (no trailing /models)."""
    with _lock:
        ep = _read().get("endpoint", DEFAULT_LOCAL_ENDPOINT)
    return (ep or DEFAULT_LOCAL_ENDPOINT).rstrip("/")


def set_endpoint(endpoint: str) -> str:
    ep = (endpoint or "").strip().rstrip("/")
    if not ep:
        raise ValueError("Endpoint URL is required")
    if not ep.startswith(("http://", "https://")):
        raise ValueError("Endpoint must start with http:// or https://")
    with _lock:
        cfg = _read()
        cfg["endpoint"] = ep
        atomic_write_text(_CONFIG_PATH, json.dumps(cfg, indent=2))
    return ep


