"""
sangam_client.py — Phase 5: the official Python SDK (stdlib only).

A thin, dependency-free client over the versioned API (``/api/v1``):
health, workflows, knowledge retrieve, media jobs, runs. Auth is a
Bearer token from ``SANGAM_TOKEN`` (or passed explicitly); the base
URL comes from ``SANGAM_URL`` (default http://127.0.0.1:8001).

The CLI (``cli.py``) is a thin wrapper over this client, so anything
the CLI can do, an embedding script can do with the same calls.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request


class SangamError(RuntimeError):
    def __init__(self, status: int, body: str):
        super().__init__(f"HTTP {status}: {body[:300]}")
        self.status = status
        self.body = body


def _unreachable(base_url: str, exc: BaseException) -> SangamError:
    # P51B105-A (REQ-F2): one stable error shape for "Sangam is not
    # reachable" on every route — the gateway path already did this,
    # the /api/v1 + /health paths leaked a raw URLError traceback
    # through the CLI instead of naming the next step.
    reason = getattr(exc, "reason", exc)
    return SangamError(0, f"Cannot reach Sangam at {base_url}: "
                          f"{reason}. Is it running?")


class SangamClient:
    def __init__(self, base_url: str | None = None, token: str | None = None):
        self.base_url = (base_url or os.environ.get("SANGAM_URL", "http://127.0.0.1:8001")).rstrip("/")
        self.token = token or os.environ.get("SANGAM_TOKEN", "")

    def _request(self, method: str, path: str, body: dict | None = None) -> dict:
        url = f"{self.base_url}/api/v1{path}"
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("Content-Type", "application/json")
        if self.token:
            req.add_header("Authorization", f"Bearer {self.token}")
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read().decode()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            raise SangamError(exc.code, exc.read().decode()) from None
        except (urllib.error.URLError, TimeoutError) as exc:
            raise _unreachable(self.base_url, exc) from None

    def health(self) -> dict:
        # /health is outside /api/v1, so call it directly.
        req = urllib.request.Request(f"{self.base_url}/health")
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return json.loads(resp.read().decode())
        except urllib.error.HTTPError as exc:
            raise SangamError(exc.code, exc.read().decode()) from None
        except (urllib.error.URLError, TimeoutError) as exc:
            raise _unreachable(self.base_url, exc) from None

    def list_workflows(self) -> list:
        return self._request("GET", "/workflows").get("workflows", [])

    def run_workflow(self, workflow_id: str, input_data: dict | None = None,
                     idempotency_key: str | None = None) -> dict:
        body: dict = {"input": input_data or {}}
        if idempotency_key:
            body["idempotency_key"] = idempotency_key
        return self._request("POST", f"/workflows/{workflow_id}/run", body)

    def retrieve(self, query: str, top_k: int = 5) -> list:
        return self._request("GET", f"/knowledge/retrieve?q={_quote(query)}&top_k={top_k}").get("results", [])

    def list_media_jobs(self) -> list:
        return self._request("GET", "/media-jobs").get("jobs", [])

    def create_media_job(self, kind: str, **kwargs) -> dict:
        return self._request("POST", "/media-jobs", {"kind": kind, **kwargs})

    def list_runs(self) -> list:
        return self._request("GET", "/runs").get("runs", [])

    # P8-MISC-1: chat/models/notify/doctor/gate (see module tail).
    def chat(self, prompt: str, **kwargs) -> dict:
        return _chat(self, prompt, **kwargs)

    def models(self) -> list:
        return _models(self)

    def notify(self, title: str, **kwargs) -> dict:
        return _notify(self, title, **kwargs)

    def doctor(self) -> dict:
        return _doctor(self)

    def gate(self, checks: tuple = ("health", "doctor")) -> dict:
        return _gate(self, checks)



def _quote(text: str) -> str:
    from urllib.parse import quote

    return quote(text)


# ------------------------------------------------- P8-MISC-1 CLI depth
# Chat/models go through the ONE SANGAM KEY gateway (/v1) with a
# personal API token (chat scope to spend, read scope to list).
# Notify uses the notify scope. Doctor reads /api/system/doctor.
# The token is only ever sent to the configured Sangam URL.

def _gateway_request(client: SangamClient, method: str, path: str,
                     body: dict | None = None) -> dict:
    url = f"{client.base_url}{path}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if client.token:
        req.add_header("Authorization", f"Bearer {client.token}")
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:
            raw = resp.read().decode()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raise SangamError(exc.code, exc.read().decode()) from None
    except urllib.error.URLError as exc:
        raise SangamError(0, f"Cannot reach Sangam at {client.base_url}: "
                             f"{exc.reason}. Is it running?") from None


def _chat(self: SangamClient, prompt: str, model: str = "auto",
          messages: list | None = None, effort: str | None = None,
          temperature: float | None = None,
          seed: int | None = None) -> dict:
    """One chat completion via the gateway. Returns
    {text, model, usage, raw}."""
    body: dict = {"model": model or "auto",
                  "messages": messages or [
                      {"role": "user", "content": prompt}]}
    if effort:
        body["reasoning_effort"] = effort
    if temperature is not None:
        body["temperature"] = temperature
    if seed is not None:
        body["seed"] = seed
    raw = _gateway_request(self, "POST", "/v1/chat/completions", body)
    text = ""
    try:
        text = raw["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, TypeError):
        text = ""
    return {"text": text, "model": raw.get("model"),
            "usage": raw.get("usage"), "raw": raw}


def _models(self: SangamClient) -> list:
    return _gateway_request(self, "GET", "/v1/models").get("data", [])


def _notify(self: SangamClient, title: str, message: str = "",
            priority: int = 5) -> dict:
    return _gateway_request(self, "POST", "/api/notify", {
        "title": title, "message": message, "source": "cli",
        "priority": priority})


def _doctor(self: SangamClient) -> dict:
    return _gateway_request(self, "GET", "/api/system/doctor")


def _gate(self: SangamClient, checks: tuple = ("health", "doctor")) -> dict:
    """CI gate shape: run named checks, report pass/fail per check.
    The CLI maps any failure to a non-zero exit code."""
    results = []
    for name in checks:
        try:
            if name == "health":
                data = self.health()
                ok = bool(data)
                detail = str(data)[:200]
            elif name == "doctor":
                data = self.doctor()
                ok = data.get("status") in ("ok", "warn")
                detail = f"doctor status: {data.get('status')}"
            elif name == "models":
                models = self.models()
                ok = len(models) > 0
                detail = f"{len(models)} model(s) available"
            else:
                ok, detail = False, f"unknown check {name!r}"
        except Exception as exc:  # noqa: BLE001 — gate reports, never raises
            ok, detail = False, str(exc)[:300]
        results.append({"check": name, "ok": ok, "detail": detail})
    return {"ok": all(r["ok"] for r in results), "checks": results}

