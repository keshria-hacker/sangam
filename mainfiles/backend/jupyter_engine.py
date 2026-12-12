"""
backend/jupyter_engine.py — user-configured Jupyter code execution
(P8-MISC-1, C28 Open WebUI row).

Sangam's default code-run engine is its own sandbox. Jupyter is an
opt-in alternative for a server the user already runs
(JUPYTER_BASE_URL + JUPYTER_TOKEN): create a kernel, execute over
the channels websocket, collect stream/result/error, delete the
kernel. Unconfigured/unreachable = honest error, never a fallback
that pretends Jupyter ran. Pyodide is not bundled (WASM runtime
bulk; the sandbox already covers in-app Python) — recorded in the
batch decisions.

Security note, stated plainly: code sent to Jupyter runs with that
server's full privileges — it is NOT Sangam's sandbox. The admin
surface says so, and the engine is never the default.
"""
from __future__ import annotations

import json
import time
import uuid

from .http_client import async_client  # P9-PERF: shared SSL context


class JupyterError(RuntimeError):
    pass


def execute_request(code: str, msg_id: str | None = None) -> dict:
    return {
        "header": {"msg_id": msg_id or uuid.uuid4().hex,
                   "msg_type": "execute_request",
                   "username": "sangam", "session": uuid.uuid4().hex,
                   "version": "5.3"},
        "parent_header": {}, "metadata": {},
        "content": {"code": code, "silent": False,
                    "store_history": False, "allow_stdin": False,
                    "stop_on_error": True},
        "channel": "shell",
    }


def collect_output(messages: list[dict], parent_id: str) -> dict:
    """Fold Jupyter channel messages for one execute_request into
    {output, result, error}. Pure — tested without a server."""
    output_parts: list[str] = []
    result = None
    error = None
    for msg in messages:
        if (msg.get("parent_header") or {}).get("msg_id") != parent_id:
            continue
        msg_type = (msg.get("header") or {}).get("msg_type")
        content = msg.get("content") or {}
        if msg_type == "stream":
            output_parts.append(str(content.get("text") or ""))
        elif msg_type in ("execute_result", "display_data"):
            data = content.get("data") or {}
            if data.get("text/plain") is not None:
                result = str(data["text/plain"])
        elif msg_type == "error":
            error = f"{content.get('ename', 'Error')}: {content.get('evalue', '')}"
            traceback = content.get("traceback") or []
            if traceback:
                output_parts.append("\n".join(str(t) for t in traceback))
    return {"output": "".join(output_parts), "result": result,
            "error": error}


async def run_jupyter(code: str, timeout_s: int = 10) -> dict:
    """Execute code on the configured Jupyter server. Raises
    JupyterError with a plain reason when unconfigured/unreachable."""
    from .config import settings
    base = (settings.JUPYTER_BASE_URL or "").rstrip("/")
    if not base:
        raise JupyterError(
            "Jupyter engine is not configured (set JUPYTER_BASE_URL "
            "and JUPYTER_TOKEN for your running Jupyter server), or "
            "use the sandbox engine.")
    token = settings.JUPYTER_TOKEN or ""
    headers = {"Authorization": f"token {token}"} if token else {}
    import httpx
    started = time.monotonic()
    kernel_id = None
    try:
        async with async_client(timeout=15, headers=headers) as client:
            resp = await client.post(f"{base}/api/kernels",
                                     json={"name": "python3"})
            if resp.status_code in (401, 403):
                raise JupyterError(
                    "Jupyter refused the token (check JUPYTER_TOKEN).")
            resp.raise_for_status()
            kernel_id = resp.json().get("id")
            if not kernel_id:
                raise JupyterError("Jupyter did not create a kernel.")
            try:
                return await _execute_ws(base, kernel_id, token, code,
                                         timeout_s, started)
            finally:
                try:
                    await client.delete(f"{base}/api/kernels/{kernel_id}")
                except Exception:  # noqa: BLE001 — cleanup best-effort
                    pass
    except JupyterError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise JupyterError(
            f"Jupyter at {base} did not answer ({str(exc)[:200]}). "
            "Start your Jupyter server or use the sandbox engine."
        ) from exc


async def _execute_ws(base, kernel_id, token, code, timeout_s, started):
    try:
        import websockets
    except ImportError as exc:
        raise JupyterError(
            "The websockets package is not installed, so the Jupyter "
            "channels connection cannot be made.") from exc
    ws_base = base.replace("https://", "wss://").replace("http://", "ws://")
    url = f"{ws_base}/api/kernels/{kernel_id}/channels"
    if token:
        url += f"?token={token}"
    request = execute_request(code)
    parent_id = request["header"]["msg_id"]
    messages: list[dict] = []
    import asyncio
    async with websockets.connect(url, open_timeout=15) as ws:
        await ws.send(json.dumps(request))
        deadline = started + max(1, timeout_s)
        while time.monotonic() < deadline:
            try:
                raw = await asyncio.wait_for(
                    ws.recv(), timeout=max(0.1, deadline - time.monotonic()))
            except asyncio.TimeoutError:
                raise JupyterError(
                    f"Jupyter execution timed out after {timeout_s}s.") from None
            try:
                msg = json.loads(raw)
            except ValueError:
                continue
            messages.append(msg)
            if (msg.get("parent_header") or {}).get("msg_id") == parent_id \
                    and (msg.get("header") or {}).get("msg_type") == "status" \
                    and (msg.get("content") or {}).get("execution_state") == "idle":
                break
    folded = collect_output(messages, parent_id)
    return {"ok": folded["error"] is None, **folded,
            "duration_ms": round((time.monotonic() - started) * 1000)}
