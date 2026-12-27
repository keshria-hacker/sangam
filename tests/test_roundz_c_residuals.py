"""Round Z lane C residuals.

Reproduced at base 800c33d1b:
- Routing-rule Delete removed the rule instantly (combo/alias
  deletes already asked first since RY-G; the rule delete was the
  named residual).
- Duplicate package import guard was a session-only Set: reload
  and the same package silently duplicated everything again.
- Absent/hung Ollama: stream waited the full 90 s read timeout
  against a server that accepts but never answers, list_models
  waited 10 s; auto-start retries added ~11 s more.
- hub.js base assertions: three pins described behaviour that had
  already improved (plain tool name in the Approve label, export
  menu keyboard covering the source item too, a third editor with
  the newer-words guard) — fixed in their own test files.
"""
from __future__ import annotations

import asyncio
import os
import socket
import sys
import threading
import time
from pathlib import Path

os.environ.setdefault("TEST_MODE", "1")
os.environ.setdefault("SANGAM_MOCK_PROVIDER", "1")

_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles" / "frontend"
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _read(rel: str) -> str:
    return (_FE / rel).read_text(encoding="utf-8")


def test_routing_rule_delete_asks_first_naming_rule():
    src = _read("js/features/routing/routes.js")
    assert "title: `Delete routing rule" in src
    assert "confirmLabel: 'Delete rule'" in src
    # Cancel keeps the rule; a change while deciding deletes
    # nothing and says so plainly (combo/alias pattern).
    assert src.count("Nothing was deleted. Review the refreshed list.") == 3
    # The delete branch no longer splices before asking.
    delete_branch = src.split("if (action === 'delete')", 1)[1][:900]
    assert "showConfirmDialog" in delete_branch
    assert delete_branch.index("showConfirmDialog") < \
        delete_branch.index("splice")


def test_duplicate_import_guard_persists_across_reload():
    src = _read("js/features/settings/distribution.js")
    # Not session-only any more: a per-account device record of
    # content hashes survives reload.
    assert "importedPackageChecksums" not in src
    assert "sangam:package-imports:" in src
    assert "getSettingsAccount" in src
    assert "localStorage" in src
    # Bounded record, own exported file recognised, plain ask.
    assert "PACKAGE_RECORD_LIMIT" in src
    assert "own-export" in src
    assert "exported from this account" in src
    assert "already imported this package" in src
    assert "in this session" not in src


class _SilentServer:
    """Accepts TCP, never answers — a hung/firewalled Ollama."""

    def __enter__(self):
        self.sock = socket.socket()
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(50)
        self.port = self.sock.getsockname()[1]
        self.conns = []

        def accept_loop():
            while True:
                try:
                    conn, _ = self.sock.accept()
                    self.conns.append(conn)
                except OSError:
                    return

        threading.Thread(target=accept_loop, daemon=True).start()
        return f"http://127.0.0.1:{self.port}"

    def __exit__(self, *exc):
        self.sock.close()
        for conn in self.conns:
            conn.close()


def _ollama_provider():
    from backend.providers.base import ProviderConfig
    from backend.providers.ollama import OllamaProvider

    return OllamaProvider(ProviderConfig(
        provider_id="ollama", label="Ollama", local=True,
        env_key_name=None, api_base="http://localhost:11434",
        model_endpoint="http://localhost:11434/api/tags",
        auth_type="none", json_path="models", id_field="name",
        litellm_prefix="ollama/"), None)


def test_absent_ollama_stream_refuses_fast_plain(monkeypatch):
    from backend.config import settings

    with _SilentServer() as base:
        monkeypatch.setattr(settings, "OLLAMA_BASE_URL", base)
        monkeypatch.setattr(settings, "OLLAMA_AUTO_START", False)
        provider = _ollama_provider()

        async def run():
            async for _ in provider.stream_completion(
                    "ollama::ollama/qwen2.5:0.5b",
                    [{"role": "user", "content": "hi"}]):
                pass

        started = time.monotonic()
        try:
            asyncio.run(asyncio.wait_for(run(), timeout=8))
            raise AssertionError("stream should refuse")
        except RuntimeError as exc:
            elapsed = time.monotonic() - started
            assert elapsed < 6, elapsed
            words = str(exc)
            assert "could not connect to Ollama" in words
            assert "Start the Ollama app" in words


def test_absent_ollama_list_and_fetch_bounded(monkeypatch):
    from backend.config import settings
    from backend.providers.model_discovery import (
        fetch_ollama_models, reset_ollama_cooldown)

    with _SilentServer() as base:
        monkeypatch.setattr(settings, "OLLAMA_BASE_URL", base)
        monkeypatch.setattr(settings, "OLLAMA_AUTO_START", False)
        reset_ollama_cooldown()
        provider = _ollama_provider()

        async def run():
            started = time.monotonic()
            assert await provider.list_models() == []
            list_elapsed = time.monotonic() - started
            started = time.monotonic()
            assert await fetch_ollama_models() == []
            return list_elapsed, time.monotonic() - started

        list_elapsed, fetch_elapsed = asyncio.run(
            asyncio.wait_for(run(), timeout=15))
        assert list_elapsed < 4, list_elapsed
        assert fetch_elapsed < 4, fetch_elapsed
