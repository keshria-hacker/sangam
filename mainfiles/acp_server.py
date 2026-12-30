"""
acp_server.py — ACP (Agent Client Protocol) stdio shape (P8-MISC-1).

Run:  SANGAM_TOKEN=<pat> python -m acp_server [--url http://127.0.0.1:8001]
Speaks newline-delimited JSON-RPC over stdio so an ACP client
(e.g. an editor) can drive Sangam as its agent: initialize,
session/new, session/prompt (streams session/update notifications,
then answers with a stop reason), session/cancel. Prompts go to
the running Sangam gateway with the user's PAT — this process
holds no keys of its own and installs nothing.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sangam_client import SangamClient, SangamError  # noqa: E402


class AcpServer:
    def __init__(self, client: SangamClient, emit):
        self.client = client
        self.emit = emit  # callable(dict) -> None, one JSON-RPC message
        self.sessions: dict[str, dict] = {}

    def handle(self, message: dict) -> dict | None:
        method = message.get("method")
        msg_id = message.get("id")
        params = message.get("params") or {}
        if msg_id is None:
            return None
        try:
            result = self._dispatch(method, params)
        except Exception as exc:  # noqa: BLE001
            return {"jsonrpc": "2.0", "id": msg_id,
                    "error": {"code": -32603, "message": str(exc)[:300]}}
        return {"jsonrpc": "2.0", "id": msg_id, "result": result}

    def _dispatch(self, method: str, params: dict):
        if method == "initialize":
            return {"protocolVersion": 1,
                    "agentCapabilities": {"loadSession": False},
                    "agentInfo": {"name": "sangam", "version": "1.0"},
                    "authMethods": []}
        if method == "session/new":
            session_id = f"sangam-{uuid.uuid4().hex[:12]}"
            self.sessions[session_id] = {
                "cwd": params.get("cwd") or "", "messages": [],
                "cancelled": False}
            return {"sessionId": session_id}
        if method == "session/cancel":
            session = self.sessions.get(params.get("sessionId") or "")
            if session is not None:
                session["cancelled"] = True
            return {}
        if method == "session/prompt":
            return self._prompt(params)
        raise ValueError(f"Method not supported: {method}")

    def _prompt(self, params: dict) -> dict:
        session_id = params.get("sessionId") or ""
        session = self.sessions.get(session_id)
        if session is None:
            raise ValueError(f"Unknown session {session_id!r}; "
                             "call session/new first.")
        if session["cancelled"]:
            return {"stopReason": "cancelled"}
        blocks = params.get("prompt") or []
        text = "\n".join(str(b.get("text") or "") for b in blocks
                         if isinstance(b, dict) and b.get("type") == "text")
        if not text.strip():
            raise ValueError("Prompt has no text block.")
        messages = list(session["messages"]) + [
            {"role": "user", "content": text}]
        try:
            result = self.client.chat(text, messages=messages)
        except SangamError as exc:
            raise ValueError(str(exc)) from exc
        self.emit({
            "jsonrpc": "2.0", "method": "session/update",
            "params": {"sessionId": session_id, "update": {
                "sessionUpdate": "agent_message_chunk",
                "content": {"type": "text", "text": result["text"]}}}})
        session["messages"] = messages + [
            {"role": "assistant", "content": result["text"]}]
        return {"stopReason": "end_turn"}


def serve(client: SangamClient, stdin=None, stdout=None) -> None:
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout

    def emit(message: dict) -> None:
        stdout.write(json.dumps(message) + "\n")
        stdout.flush()

    server = AcpServer(client, emit)
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except ValueError:
            emit({"jsonrpc": "2.0", "id": None,
                  "error": {"code": -32700, "message": "Parse error"}})
            continue
        response = server.handle(message)
        if response is not None:
            emit(response)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="sangam-acp")
    parser.add_argument("--url", default=os.environ.get(
        "SANGAM_URL", "http://127.0.0.1:8001"))
    parser.add_argument("--token", default=os.environ.get("SANGAM_TOKEN", ""))
    args = parser.parse_args(argv)
    serve(SangamClient(base_url=args.url, token=args.token))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
