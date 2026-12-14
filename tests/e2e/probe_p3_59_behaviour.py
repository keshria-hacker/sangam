"""Standalone behaviour probe for batch P3-59 (agent-loop layering +
durable run/task store + skill-pack package model).

Drives the EXISTING agent-loop behaviour end to end in the REAL
backend against a fresh scratch DB with the mock provider (no live
keys, no user data) and records the observable SSE event stream:

1. POST /api/code-agent/run with "List files in the workspace"
   (mock::smoke-test) — the mock answers with a list_files tool
   call, the loop executes it against a seeded workspace, the mock
   answers with final text;
2. the same turn a second time — the two event streams must be
   identical (determinism);
3. the recorded stream is written to
   test-results/p3-59-probe/steps-<label>.json (label from argv[1],
   default "new") with temp paths scrubbed, so the same probe run
   against the BASELINE tree (label "baseline") can be diffed
   byte-for-byte: the P3-59 refactor must change no observable
   behaviour.

No browser (no UI surface changes in this batch) and no page
errors to watch — this probe is backend-only by design.

Run (from the worktree under test):
    .venv-linux/bin/python -u tests/e2e/probe_p3_59_behaviour.py [label]

Comparison (baseline worktree at 0cc3eeb8, same probe file copied
in, label "baseline"):
    diff test-results/p3-59-probe/steps-new.json \
         test-results/p3-59-probe/steps-baseline.json
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

from cryptography.fernet import Fernet

ROOT = Path(__file__).resolve().parents[2]
ARTIFACTS = ROOT / "test-results" / "p3-59-probe"

BOOT = """
import faulthandler; faulthandler.enable()
from unittest.mock import AsyncMock
import backend.providers.ollama as local_provider
local_provider.OllamaProvider.list_models = AsyncMock(return_value=[])
from backend import providers
providers.fetch_ollama_models = AsyncMock(return_value=[])
from backend.providers import model_discovery
model_discovery._ollama_reachable = AsyncMock(return_value=False)
import uvicorn; uvicorn.run('backend.main:app', host='127.0.0.1', port={port})
"""


def _api(backend_url, path, data=None, token=None, method=None):
    req = urllib.request.Request(
        backend_url + path,
        data=json.dumps(data).encode() if data is not None else None,
        headers={
            "Content-Type": "application/json",
            **({"Authorization": f"Bearer {token}"} if token else {}),
        },
        method=method or ("POST" if data is not None else "GET"),
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=60) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


def _sse(backend_url, path, data, token, timeout=120):
    """POST an SSE endpoint and collect its data: events in order."""
    req = urllib.request.Request(
        backend_url + path,
        data=json.dumps(data).encode(),
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {token}"},
        method="POST",
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    events = []
    with opener.open(req, timeout=timeout) as resp:
        assert resp.status == 200, f"SSE endpoint returned {resp.status}"
        buf = b""
        while True:
            chunk = resp.read(4096)
            if not chunk:
                break
            buf += chunk
            while b"\n\n" in buf:
                block, buf = buf.split(b"\n\n", 1)
                for line in block.decode("utf-8", "replace").splitlines():
                    if line.startswith("data: "):
                        events.append(json.loads(line[len("data: "):]))
    return events


class Backend:
    def __init__(self, port, env, backend_cwd):
        self.port = port
        self.env = env
        self.cwd = backend_cwd
        self.proc = None
        self.log_handle = None

    def start(self, log_name):
        self.log_handle = (ARTIFACTS / log_name).open("w", encoding="utf-8")
        self.proc = subprocess.Popen(
            [sys.executable, "-u", "-c", BOOT.format(port=self.port)],
            cwd=self.cwd,
            env=self.env,
            stdout=self.log_handle,
            stderr=subprocess.STDOUT,
        )
        self.wait_ready()

    def wait_ready(self, timeout=120):
        import time

        backend_url = f"http://127.0.0.1:{self.port}"
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError(
                    f"backend exited {self.proc.returncode} during start")
            try:
                with opener.open(backend_url + "/api/health",
                                 timeout=1) as resp:
                    if resp.status == 200:
                        return
            except (OSError, urllib.error.URLError):
                time.sleep(0.5)
        raise RuntimeError("backend startup timed out")

    def stop(self):
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=10)
        self.proc = None
        if self.log_handle is not None:
            self.log_handle.close()
            self.log_handle = None


def _scrub(obj, snapshot: str, workspace: str, label: str):
    """Replace temp paths so runs from different temp dirs compare
    byte-for-byte. Also normalise the run label and the embedding
    relevance scores: the ONNX tool-selection scores wobble ±0.01
    run to run on the SAME tree (proven by two baseline runs
    differing the same way), so they are noise, not behaviour — the
    selected tool SET and ORDER are what the comparison checks."""
    import re

    text = json.dumps(obj, indent=2, sort_keys=True)
    text = text.replace(snapshot, "<SNAPSHOT>")
    text = text.replace(workspace, "<WORKSPACE>")
    text = text.replace(f'"label": "{label}"', '"label": "<label>"')
    text = re.sub(r"relevance: [^\"]*", "relevance: <scores>", text)
    return text


def main(label: str) -> int:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    checks: list[str] = []
    with tempfile.TemporaryDirectory(prefix="sangam-p359-") as temporary:
        snapshot = Path(temporary)
        paths = (
            subprocess.check_output(
                ["git", "ls-files", "-z", "mainfiles"], cwd=ROOT)
            .decode()
            .split("\0")
        )
        new_paths = (
            subprocess.check_output(
                ["git", "ls-files", "--others", "--exclude-standard",
                 "-z", "mainfiles/frontend/js", "mainfiles/backend"],
                cwd=ROOT)
            .decode()
            .split("\0")
        )
        paths.extend(p for p in new_paths if p.endswith((".py", ".js")))
        for relative in filter(None, dict.fromkeys(paths)):
            source = ROOT / relative
            if source.is_file():
                dest = snapshot / relative
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, dest)
        # Seeded workspace: two fixed files, so list_files output is
        # deterministic across runs.
        code_workspace = snapshot / "code-workspace"
        code_workspace.mkdir(parents=True)
        (code_workspace / "a.txt").write_text("alpha\n", encoding="utf-8")
        (code_workspace / "notes.txt").write_text(
            "some notes\n", encoding="utf-8")
        backend_cwd = snapshot / "backend-cwd"
        backend_cwd.mkdir()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        backend_url = f"http://127.0.0.1:{port}"
        env = {
            k: v
            for k, v in os.environ.items()
            if k.upper()
            in {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP",
                "USERPROFILE", "APPDATA", "LOCALAPPDATA", "HOME"}
        }
        env.update(
            TEST_MODE="1",
            SANGAM_MOCK_PROVIDER="1",
            PYTHONUNBUFFERED="1",
            PYTHONPATH=str(snapshot / "mainfiles"),
            MASTER_KEY=Fernet.generate_key().decode(),
            DATABASE_URL=f"sqlite+aiosqlite:///{snapshot}/probe.db",
            ALLOWED_ORIGINS=json.dumps([backend_url]),
            FEATURE_MCP="false",
            OLLAMA_AUTO_START="false",
            VOICE_TTS_ENGINE="none",
            VOICE_STT_ENGINE="none",
            IMAGE_GEN_ENGINE="none",
            WORKSPACE_ROOT=str(code_workspace),
        )
        backend = Backend(port, env, backend_cwd)
        try:
            backend.start("backend.log")
            # 1. Register + take the session token.
            status, reg = _api(
                backend_url, "/api/auth/register",
                {"username": "p359probe",
                 "password": "Probe-Test-Password-123"})
            assert status == 201, f"register returned {status}: {reg}"
            token = reg["access_token"]
            assert token, "no access token from register"
            checks.append("register ok")
            # 2. Two identical code-agent turns.
            payload = {"task": "List files in the workspace",
                       "model": "mock::smoke-test"}
            first = _sse(backend_url, "/api/code-agent/run", payload, token)
            second = _sse(backend_url, "/api/code-agent/run", payload, token)
            kinds = [e.get("kind") for e in first]
            assert "tool_call" in kinds, f"no tool_call in {kinds}"
            assert "tool_result" in kinds, f"no tool_result in {kinds}"
            # The code-agent route finishes with "done" (the chat
            # agent route's "answer" kind is not used here).
            assert "done" in kinds, f"no done in {kinds}"
            done = [e for e in first if e.get("kind") == "done"]
            assert done and done[0].get("content"), "empty done step"
            assert "error" not in kinds, f"error event in {kinds}"
            assert kinds[-1] == "end", f"stream did not end: {kinds}"
            tool_calls = [e for e in first if e.get("kind") == "tool_call"]
            assert tool_calls and tool_calls[0].get("tool") == "list_files", \
                f"expected a list_files call, got {tool_calls}"
            tool_results = [e for e in first
                            if e.get("kind") == "tool_result"]
            assert tool_results and "a.txt" in tool_results[0].get(
                "content", ""), f"tool result missing seeded file: {tool_results}"
            checks.append(
                f"agent turn ok ({len(first)} events: "
                + ", ".join(kinds) + ")")
            assert first == second, \
                "two identical turns produced different event streams"
            checks.append("determinism ok (two identical turns match)")
            # 3. Record the scrubbed stream for baseline comparison.
            out = ARTIFACTS / f"steps-{label}.json"
            out.write_text(
                _scrub({"label": label, "events": first},
                       str(snapshot), str(code_workspace), label),
                encoding="utf-8")
            checks.append(f"recorded {out.name}")
        finally:
            backend.stop()
    for check in checks:
        print(f"PASS: {check}", flush=True)
    print("P3-59 behaviour probe: PASS", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else "new"))
