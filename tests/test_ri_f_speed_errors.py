"""Round I lane F: cold/warm speed + plain-language error sweep.

Measured at base d46f634d2 on the throttled VM (load 2-5, wall
times noisy; CPU time is the stable comparator):
- app import CPU ~2.13 s median of 3; contracts+response_events
  import CPU ~0.55 s, dominated by compiling the two mirrored
  ~450-pattern secret lists (865 patterns) before first paint.
- Warm (TestClient, fresh DB): settings API ~21 ms median,
  models tab ~12 ms, automations ~10 ms, chats list ~17 ms,
  palette search sources 78-110 ms, mock chat first byte
  625 ms cold / 69-93 ms warm. Knowledge-search cold first hit
  paid its lazy-module import (background preload covers it in
  real runs; TEST_MODE skips preload).
- Error sweep reproduced: no-model validation read "Model is
  too short — use at least 1 character."; upload-too-large read
  "File exceeds 25 MB limit" / "over 26 MiB" with no next step;
  unsupported upload type lost its accepts list to the error
  envelope's echo rewrite; empty/mismatched upload and the
  provider rate-limit message named no next step. Dead
  provider, bad key 401, provider 500, offline, wrong password
  already read plainly with a next step (pinned below).
First-load budget 455,000 B gz unchanged (no frontend change).
"""
from __future__ import annotations

import asyncio
import gzip
import os
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


# ---------------------------------------------------------------- speed

def test_secret_patterns_compile_lazily_not_at_import():
    code = (
        "from backend.contracts import _SECRET_PATTERNS as a, "
        "redact_error_message, warm_secret_patterns as warm_a\n"
        "from backend.response_events import _SECRET_PATTERNS as b, "
        "redact_secrets, warm_secret_patterns as warm_b\n"
        "assert len(a) > 400 and len(b) > 400, (len(a), len(b))\n"
        "assert not any(p._compiled is not None for p in a + b)\n"
        "secret = 'sk-' + '1234567890abcdefghijklmnop'\n"
        "assert secret not in redact_error_message('boom ' + secret)\n"
        "out_b = redact_secrets('boom ' + secret)\n"
        "assert secret not in out_b, repr(out_b)\n"
        "warm_a(); warm_b()\n"
        "assert all(p._compiled is not None for p in a + b)\n"
        "print('lazy-ok', len(a), len(b))\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code], cwd=_ROOT / "mainfiles",
        capture_output=True, text=True, timeout=180, check=False)
    assert proc.returncode == 0, proc.stderr[-2000:]
    assert proc.stdout.startswith("lazy-ok")


def test_first_load_within_budget():
    fe = _ROOT / "mainfiles/frontend"
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [fe / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    files = list(seen) + [fe / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    source_gz = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                    for p in files)
    assert source_gz <= 455_000, source_gz


# ---------------------------------------------------------------- errors

_RAW_MARKERS = ("traceback", "errno", "http 401", "http 429",
                "http 500", "status 401", "sk-", "mib", "exceeds",
                "content-length", "detected:", "too short")


def _assert_plain(message: str) -> None:
    low = message.lower()
    assert message.strip().endswith("."), message
    for marker in _RAW_MARKERS:
        assert marker not in low, (marker, message)


def test_provider_errors_plain_with_next_step():
    import httpx
    from backend.response_events import normalize_error

    def http_exc(status, body):
        req = httpx.Request("POST", "https://api.example.com/v1/chat")
        resp = httpx.Response(status, json=body, request=req)
        return httpx.HTTPStatusError(
            f"Client error '{status}'", request=req, response=resp)

    req = httpx.Request("POST", "https://api.example.com")
    cases = {
        # dead provider / offline
        "dead": httpx.ConnectError("All connection attempts failed",
                                   request=req),
        "offline_dns": httpx.ConnectError(
            "[Errno -2] Name or service not known", request=req),
        # bad key
        "bad_key": http_exc(401, {"error": {
            "message": "Incorrect API key provided: " + "sk-" + "abc123456789",
            "code": "invalid_api_key"}}),
        # rate limit (no retry-after header)
        "rate": http_exc(429, {"error": {"message": "Rate limit reached",
                                         "code": "rate_limit_exceeded"}}),
        # provider server error
        "server": http_exc(500, {"error": {"message": "Internal error"}}),
        # no such model
        "no_model": http_exc(404, {"error": {
            "message": "The model `xyz` does not exist",
            "code": "model_not_found"}}),
        # unknown raw internal failure never rides verbatim
        "unknown": RuntimeError(
            "Traceback: File \"/home/x/y.py\" KeyError: 'z'"),
    }
    for name, exc in cases.items():
        message = normalize_error(
            exc, provider="openai", model="gpt-x").message
        _assert_plain(message)
        # A next step, not just a statement of failure.
        assert any(step in message.lower() for step in (
            "try again", "pick another", "check", "wait",
            "use a local model", "settings")), (name, message)


def test_sangam_http_errors_plain_with_next_step():
    from backend.contracts import http_error_body

    # Server 500, Sangam's own rate limit, upload too large,
    # wrong password: plain words + next step, no raw code.
    for status, detail in (
            (500, "Internal Server Error"),
            (429, "Rate limit exceeded. Please slow down."),
            (413, "Payload Too Large"),
            (401, "Invalid username or password")):
        message = http_error_body(status, detail)["detail"]
        _assert_plain(message)
        assert any(step in message.lower() for step in (
            "try again", "wait", "smaller", "check")), message


def test_no_model_validation_names_next_step():
    from backend.contracts import plain_validation_message

    for msg in ("String should have at least 1 character",
                "Field required"):
        message = plain_validation_message({"errors": [{
            "loc": ["body", "model"], "msg": msg}], "error_count": 1})
        assert message == "Choose a model first, then send again."


def _upload(filename, contents, headers=None):
    from backend.api_routes.common import validate_upload_file

    async def read(size=-1):
        return contents if size < 0 else contents[:size]

    request = SimpleNamespace(headers=headers or {})
    file = SimpleNamespace(filename=filename, read=read)
    return asyncio.run(validate_upload_file(
        request, file, allowed_extensions={"png", "txt"},
        allowed_mimes={"png": ["image/png"], "txt": ["text/plain"]},
        surface="Files", kind="file", max_mb=1, reject_empty=True,
        hint="Archives (.zip) are not supported as files."))


def test_upload_errors_plain_with_next_step():
    from backend.contracts import http_error_body
    from fastapi import HTTPException

    cases = [
        # too large (declared and read paths share the wording)
        ("big.png", b"x" * (1024 * 1024 + 1), None, 413, "smaller file"),
        # unsupported type: plain sentence, hint kept, no list
        ("thing.exe", b"MZ", None, 415, "choose a different file"),
        # empty file
        ("empty.png", b"", None, 400, "different file"),
        # malformed declared length
        ("a.png", b"x", {"content-length": "not-a-number"}, 400,
         "choose the file again"),
    ]
    for filename, contents, headers, status, step in cases:
        try:
            _upload(filename, contents, headers)
        except HTTPException as exc:
            assert exc.status_code == status, exc.detail
            # What the person actually sees is the envelope detail.
            shown = http_error_body(status, exc.detail)["detail"]
            _assert_plain(shown)
            assert step in shown.lower(), shown
        else:  # pragma: no cover - every case must refuse
            raise AssertionError(f"{filename} was accepted")


def test_body_limit_too_large_uses_plain_unit():
    from backend.middleware.body_limit import BodyLimitMiddleware

    message = BodyLimitMiddleware._too_large(26 * 1024 * 1024)
    _assert_plain(message)
    assert "26 MB" in message and "smaller" in message.lower()
