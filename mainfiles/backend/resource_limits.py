"""Central table of Sangam's resource bounds (SG-0555 / SG-0556, D-PERF-5/6).

Every size limit that bounds an upload, a request, a response, a tool
result or a log stream lives here as one canonical constant, with the
module that enforces it named beside it. New code must import the
constant from here instead of inventing a fresh literal; the parity
tests in ``tests/test_performance_cluster.py`` assert the canonical
value equals the value at each enforcement site, so a drift fails loudly.

The table is deliberately boring: it records what already exists
(where a limit was already enforced) and the one value each site
already used. No limit in this table is new behaviour except where
noted — the batch's job was to audit the set, name every bound, and
pin each one with a test, not to retune the product.

Bound summary (value / enforced at / behaviour on excess):

- Upload size 25 MB — ``api_routes/files_routes.py`` upload: 413 before
  reading into memory (Content-Length pre-check, then a read-based check).
- OCR 50 MB / 10 pages — ``document.py``: oversize file or extra pages
  return a capped notice string instead of OCR output.
- Chat request: ≤ 200 messages, ≤ 10 file_ids, ≤ 10 media_ids,
  max_tokens ≤ 128 000, resume_prefix ≤ 100 000 chars, audio WAV ≤ 2 MB
  base64 — ``schemas.py`` ``ChatStreamRequest``: 422 on excess.
- Chat response: bounded by the request's ``max_tokens`` plus the
  ``ContextManager`` token budget (model window − reserved output −
  safety margin); the stream never buffers the whole reply in one
  unbounded string on the client — ``response_controller.js`` flushes
  per animation frame (see ``getRenderStats``).
- Tool result 8000 chars — ``code_agent.py``: truncated to 8000 chars.
- Skill stdout/stderr 8000 chars each — ``api_routes/skills_v2_routes.py``:
  truncated to 8000 chars (after secret/PII redaction).
- Skill bootstrap output 4000 chars — ``skills/bootstrap.py``: truncated,
  with a ``truncated`` flag in the result.
- Workflow URL fetch 4000 chars, workflow page text 2000 chars —
  ``workflows.py``: truncated.
- Hook field 2000 chars — ``hook_monitor.py`` ``FIELD_CAP``: truncated.
- Audit summary 2000 chars — ``security_guardrails.py`` /
  ``legacy_adoption.py`` / ``legacy_quarantine.py``: truncated.
- TTS 2000 chars per request, images 2 per request, web search ≤ 10
  results per request — ``config.py`` / ``schemas.py``: capped/rejected.
- Log file 10 MB rotation / 7 days retention — ``main.py`` loguru sink:
  rotated + compressed, never an unbounded append.
- Context budget — ``context_manager.py`` ``ContextManager``: messages
  are truncated to the model window minus reserved output tokens and a
  safety margin; the current user message is never dropped silently
  (``current_user_exceeds_budget`` is flagged instead).
- Concurrency — ``concurrency.py`` (SG-0558): per-user 4 / global 16
  concurrent chat generations, per-user 2 / global 8 concurrent uploads;
  excess is rejected fast with 429, never queued silently.
"""
from __future__ import annotations

# --- Uploads / file processing (SG-0552 / SG-0556) -------------------------
MAX_UPLOAD_SIZE_MB: int = 25
MAX_OCR_PAGES: int = 10
MAX_OCR_FILE_SIZE_MB: int = 50

# --- Chat request / response (SG-0556) --------------------------------------
MAX_CHAT_MESSAGES_PER_REQUEST: int = 200
MAX_CHAT_MESSAGE_CHARS: int = 100_000
MAX_CHAT_FILE_IDS_PER_REQUEST: int = 10
MAX_CHAT_MEDIA_IDS_PER_REQUEST: int = 10
MAX_CHAT_MAX_TOKENS: int = 128_000
MAX_CHAT_RESUME_PREFIX_CHARS: int = 100_000
MAX_CHAT_WAV_BYTES: int = 2 * 1024 * 1024
MAX_CHAT_WAV_BASE64_CHARS: int = 4 * ((MAX_CHAT_WAV_BYTES + 2) // 3)

# --- Tool outputs / skill outputs / logs (SG-0555) --------------------------
MAX_TOOL_RESULT_CHARS: int = 8000
MAX_SKILL_OUTPUT_CHARS: int = 8000
MAX_SKILL_BOOTSTRAP_OUTPUT_CHARS: int = 4000
MAX_WORKFLOW_FETCH_CHARS: int = 4000
MAX_WORKFLOW_PAGE_CHARS: int = 2000
MAX_HOOK_FIELD_CHARS: int = 2000
MAX_AUDIT_SUMMARY_CHARS: int = 2000

# --- Per-request media / voice / search caps --------------------------------
MAX_TTS_CHARS_PER_REQUEST: int = 2000
MAX_IMAGES_PER_REQUEST: int = 2
MAX_WEB_SEARCH_RESULTS_PER_REQUEST: int = 10

# --- Log retention (SG-0555; the sink itself lives in main.py) --------------
LOG_FILE_ROTATION: str = "10 MB"
LOG_FILE_RETENTION: str = "7 days"

#: Machine-readable form of the table above: (name, value, enforced_at,
#: behaviour). Tests assert every entry names a real enforcement site.
RESOURCE_LIMITS: tuple[dict[str, str], ...] = (
    {"name": "upload_size_mb", "value": "25", "enforced_at": "api_routes/files_routes.py:upload_file", "behaviour": "413 before reading into memory"},
    {"name": "ocr_file_size_mb", "value": "50", "enforced_at": "document.py:_extract_pdf_ocr/_extract_image_ocr", "behaviour": "capped notice string, no OCR"},
    {"name": "ocr_pages", "value": "10", "enforced_at": "document.py:_extract_pdf_ocr", "behaviour": "only the first 10 pages are OCRed"},
    {"name": "chat_messages_per_request", "value": "200", "enforced_at": "schemas.py:ChatStreamRequest", "behaviour": "422 on excess"},
    {"name": "chat_message_chars", "value": "100000", "enforced_at": "schemas.py:ChatMessageIn", "behaviour": "422 on excess"},
    {"name": "chat_file_ids_per_request", "value": "10", "enforced_at": "schemas.py:ChatStreamRequest", "behaviour": "422 on excess"},
    {"name": "chat_media_ids_per_request", "value": "10", "enforced_at": "schemas.py:ChatStreamRequest", "behaviour": "422 on excess"},
    {"name": "chat_max_tokens", "value": "128000", "enforced_at": "schemas.py:ChatStreamRequest", "behaviour": "422 on excess"},
    {"name": "chat_resume_prefix_chars", "value": "100000", "enforced_at": "schemas.py:ChatStreamRequest", "behaviour": "422 on excess"},
    {"name": "chat_wav_bytes", "value": "2097152", "enforced_at": "schemas.py:ChatStreamRequest", "behaviour": "422 on excess"},
    {"name": "tool_result_chars", "value": "8000", "enforced_at": "code_agent.py", "behaviour": "truncated to 8000 chars"},
    {"name": "skill_output_chars", "value": "8000", "enforced_at": "api_routes/skills_v2_routes.py", "behaviour": "stdout/stderr truncated to 8000 chars each"},
    {"name": "skill_bootstrap_output_chars", "value": "4000", "enforced_at": "skills/bootstrap.py", "behaviour": "truncated, truncated flag set"},
    {"name": "workflow_fetch_chars", "value": "4000", "enforced_at": "workflows.py", "behaviour": "truncated to 4000 chars"},
    {"name": "workflow_page_chars", "value": "2000", "enforced_at": "workflows.py", "behaviour": "truncated to 2000 chars"},
    {"name": "hook_field_chars", "value": "2000", "enforced_at": "hook_monitor.py:FIELD_CAP", "behaviour": "truncated to 2000 chars"},
    {"name": "audit_summary_chars", "value": "2000", "enforced_at": "security_guardrails.py/legacy_adoption.py/legacy_quarantine.py", "behaviour": "truncated to 2000 chars"},
    {"name": "tts_chars_per_request", "value": "2000", "enforced_at": "config.py:VOICE_MAX_TTS_CHARS", "behaviour": "per-request cap"},
    {"name": "images_per_request", "value": "2", "enforced_at": "config.py:IMAGE_MAX_IMAGES", "behaviour": "per-request cap"},
    {"name": "web_search_results_per_request", "value": "10", "enforced_at": "schemas.py:ChatStreamRequest", "behaviour": "422 on excess"},
    {"name": "log_file_rotation", "value": "10 MB", "enforced_at": "main.py:loguru file sink", "behaviour": "rotated, gzipped"},
    {"name": "log_file_retention", "value": "7 days", "enforced_at": "main.py:loguru file sink", "behaviour": "deleted after 7 days"},
    {"name": "context_budget", "value": "model window - reserved output - safety margin", "enforced_at": "context_manager.py:ContextManager", "behaviour": "messages truncated to budget; current user message flagged, never silently dropped"},
    {"name": "generation_concurrency_per_user", "value": "4", "enforced_at": "concurrency.py:generation slot", "behaviour": "429 + Retry-After on excess"},
    {"name": "generation_concurrency_global", "value": "16", "enforced_at": "concurrency.py:generation slot", "behaviour": "429 + Retry-After on excess"},
    {"name": "upload_concurrency_per_user", "value": "2", "enforced_at": "concurrency.py:upload slot", "behaviour": "429 + Retry-After on excess"},
    {"name": "upload_concurrency_global", "value": "8", "enforced_at": "concurrency.py:upload slot", "behaviour": "429 + Retry-After on excess"},
)


#: P13-STRESS: a user-authored regex (automation extract step / check
#: extract) runs against untrusted text; a catastrophic pattern such as
#: ``(a+)+$`` must fail honestly within this budget instead of hanging
#: the event loop (asyncio timeouts cannot interrupt CPU-bound re).
USER_REGEX_TIMEOUT_SECONDS: float = 2.0
USER_REGEX_MAX_PATTERN_CHARS: int = 1000
USER_REGEX_MAX_TEXT_CHARS: int = 2_000_000
USER_REGEX_MAX_MATCHES: int = 10_000


class UserRegexError(ValueError):
    """A user pattern was invalid, oversized, or too slow."""


def _user_regex_run(  # noqa: PLR0912, PLR0915 — two engines, one contract
        pattern: str, text: str, *, find_all: bool, flags: int,
        spans: bool = False):
    """Run one bounded user regex; returns match data or raises.

    Prefers the ``regex`` engine's real timeout when it is installed;
    otherwise runs stdlib ``re`` on a daemon thread and abandons it at
    the budget (the caller stays responsive; the abandoned thread is
    the honest cost of a pattern with no interruptible engine).
    """
    import re as _re  # noqa: PLC0415 — leaf module stays import-light

    if len(pattern) > USER_REGEX_MAX_PATTERN_CHARS:
        raise UserRegexError(
            f"pattern is too long (at most "
            f"{USER_REGEX_MAX_PATTERN_CHARS} characters)")
    if len(text) > USER_REGEX_MAX_TEXT_CHARS:
        raise UserRegexError(
            f"text is too large to search with a pattern (at most "
            f"{USER_REGEX_MAX_TEXT_CHARS:,} characters)")
    timeout = USER_REGEX_TIMEOUT_SECONDS
    try:
        import regex as _regex_engine  # noqa: PLC0415 — optional engine
    except ImportError:
        _regex_engine = None
    if _regex_engine is not None:
        try:
            compiled = _regex_engine.compile(pattern, flags)
            if find_all:
                matches = []
                for match in compiled.finditer(text, timeout=timeout):
                    matches.append(
                        {"text": match.group(0), "start": match.start(),
                         "end": match.end(),
                         "groups": list(match.groups())}
                        if spans else match.groupdict())
                    if len(matches) > USER_REGEX_MAX_MATCHES:
                        raise UserRegexError(  # noqa: TRY301 — cap is the contract
                            f"pattern matched more than "
                            f"{USER_REGEX_MAX_MATCHES:,} times")
                return matches
            match = compiled.search(text, timeout=timeout)
        except TimeoutError:
            raise UserRegexError(
                "pattern took too long to run — simplify it") from None
        except Exception as exc:  # invalid pattern in either engine
            raise UserRegexError(f"pattern is invalid: {exc}") from None
        if match is None:
            return None
        return match.group(1) if match.groups() else match.group(0)
    import threading  # noqa: PLC0415 — fallback path only

    outcome: dict = {}

    def _run() -> None:
        try:
            compiled = _re.compile(pattern, flags)
            if find_all:
                matches = []
                for match in compiled.finditer(text):
                    matches.append(
                        {"text": match.group(0), "start": match.start(),
                         "end": match.end(),
                         "groups": list(match.groups())}
                        if spans else match.groupdict())
                    if len(matches) > USER_REGEX_MAX_MATCHES:
                        raise UserRegexError(  # noqa: TRY301 — cap is the contract
                            f"pattern matched more than "
                            f"{USER_REGEX_MAX_MATCHES:,} times")
                outcome["value"] = matches
            else:
                match = compiled.search(text)
                outcome["value"] = (
                    None if match is None else
                    match.group(1) if match.groups() else match.group(0))
        except BaseException as exc:  # noqa: BLE001 — relayed to caller
            outcome["error"] = exc

    worker = threading.Thread(target=_run, daemon=True)
    worker.start()
    worker.join(timeout)
    if worker.is_alive():
        raise UserRegexError("pattern took too long to run — simplify it")
    if "error" in outcome:
        error = outcome["error"]
        if isinstance(error, UserRegexError):
            raise error
        raise UserRegexError(f"pattern is invalid: {error}") from None
    return outcome.get("value")


def user_regex_search(pattern: str, text: str, *, flags: int = 0):
    """First match's group 1 (or whole match), None, or UserRegexError."""
    return _user_regex_run(pattern, text, find_all=False, flags=flags)


def user_regex_find_all(pattern: str, text: str, *, flags: int = 0):
    """All matches as groupdicts (bounded), or UserRegexError."""
    return _user_regex_run(pattern, text, find_all=True, flags=flags)


def truncate_text(value: str, limit: int) -> str:
    """Truncate ``value`` to at most ``limit`` chars (exact slice, no marker).

    Callers that need to say *that* truncation happened (bootstrap, audit
    rows) check ``len(value) > limit`` themselves before calling this.
    """
    return value[:limit]


def truncate_tool_result(result: object) -> str:
    """Serialise a tool result the way the code agent surfaces it: JSON,
    truncated to :data:`MAX_TOOL_RESULT_CHARS`."""
    import json

    return truncate_text(json.dumps(result, default=str), MAX_TOOL_RESULT_CHARS)


def user_regex_matches(pattern: str, text: str, *, flags: int = 0):
    """All matches as {text, start, end, groups} dicts (bounded).

    P22-CREATIVE-EVERYDAY pattern tester: same timeout/caps as the
    automation extract path, so a catastrophic pattern fails honestly
    instead of hanging.
    """
    return _user_regex_run(pattern, text, find_all=True, flags=flags,
                           spans=True)


def _bounded_regex_work(pattern: str, work,
                        timeout_seconds: float | None = None):
    """Run ``work(compile_fn, timeout)`` under the user-regex budget.

    P24-PERF-STRESS: sub/split/search-many join search/find-all under
    the same contract — the ``regex`` engine's real timeout when
    installed, else stdlib ``re`` on a daemon thread abandoned at the
    budget. ``work`` receives a compile function for the active
    engine and the timeout to pass to its matching calls (None on
    the thread path, where the join is the bound).
    """
    import re as _re  # noqa: PLC0415 — leaf module stays import-light

    if len(pattern) > USER_REGEX_MAX_PATTERN_CHARS:
        raise UserRegexError(
            f"pattern is too long (at most "
            f"{USER_REGEX_MAX_PATTERN_CHARS} characters)")
    timeout = (USER_REGEX_TIMEOUT_SECONDS if timeout_seconds is None
               else max(0.0, timeout_seconds))
    try:
        import regex as _regex_engine  # noqa: PLC0415 — optional engine
    except ImportError:
        _regex_engine = None
    if _regex_engine is not None:
        try:
            return work(_regex_engine.compile, timeout)
        except TimeoutError:
            raise UserRegexError(
                "pattern took too long to run — simplify it") from None
        except UserRegexError:
            raise
        except Exception as exc:  # invalid pattern/replacement
            raise UserRegexError(f"pattern is invalid: {exc}") from None
    import threading  # noqa: PLC0415 — fallback path only

    outcome: dict = {}

    def _run() -> None:
        try:
            outcome["value"] = work(_re.compile, None)
        except BaseException as exc:  # noqa: BLE001 — relayed to caller
            outcome["error"] = exc

    worker = threading.Thread(target=_run, daemon=True)
    worker.start()
    worker.join(timeout)
    if worker.is_alive():
        raise UserRegexError("pattern took too long to run — simplify it")
    if "error" in outcome:
        error = outcome["error"]
        if isinstance(error, UserRegexError):
            raise error
        raise UserRegexError(f"pattern is invalid: {error}") from None
    return outcome.get("value")


def user_regex_sub(pattern: str, replacement: str, text: str, *,
                   flags: int = 0,
                   max_output_chars: int | None = None) -> tuple[str, int]:
    """Bounded ``re.subn``: (new_text, count) or UserRegexError.

    Built match by match so a zero-width pattern with a long
    replacement (``(?=a)`` -> 100 chars) aborts at
    ``max_output_chars`` instead of allocating the expansion first.
    Empty-match advancement matches ``re.subn`` (both engines).
    """
    if len(text) > USER_REGEX_MAX_TEXT_CHARS:
        raise UserRegexError(
            f"text is too large to search with a pattern (at most "
            f"{USER_REGEX_MAX_TEXT_CHARS:,} characters)")

    def work(compile_fn, timeout):
        compiled = compile_fn(pattern, flags)
        kwargs = {"timeout": timeout} if timeout is not None else {}
        parts: list[str] = []
        total = 0
        count = 0
        pos = 0
        for match in compiled.finditer(text, **kwargs):
            count += 1
            piece = text[pos:match.start()]
            expanded = match.expand(replacement)
            total += len(piece) + len(expanded)
            if max_output_chars is not None and total > max_output_chars:
                raise UserRegexError(
                    "pattern replacement expands the text too much — "
                    "simplify it")
            parts.append(piece)
            parts.append(expanded)
            pos = match.end()
        parts.append(text[pos:])
        return "".join(parts), count

    return _bounded_regex_work(pattern, work)


def user_regex_split(pattern: str, text: str, *,
                     flags: int = 0) -> list[str]:
    """Bounded ``re.split`` or UserRegexError (P24-PERF-STRESS)."""
    if len(text) > USER_REGEX_MAX_TEXT_CHARS:
        raise UserRegexError(
            f"text is too large to search with a pattern (at most "
            f"{USER_REGEX_MAX_TEXT_CHARS:,} characters)")

    def work(compile_fn, timeout):
        compiled = compile_fn(pattern, flags)
        if timeout is None:
            return compiled.split(text)
        # regex.Pattern.split takes a timeout kwarg; capture groups
        # are kept in the result exactly as re.split keeps them.
        return compiled.split(text, timeout=timeout)

    return _bounded_regex_work(pattern, work)


def user_regex_search_many(pattern: str, texts: list[str], *,
                           flags: int = 0,
                           timeout_seconds: float | None = None
                           ) -> list[bool]:
    """Bounded search of one pattern over many texts (P24).

    One overall budget for the whole list, not per text: a
    catastrophic pattern fails honestly instead of hanging on the
    first hostile haystack. Returns one bool per text.
    ``timeout_seconds`` (P25) lets a caller share one deadline
    across many patterns instead of granting each the full budget.
    """
    def work(compile_fn, timeout):
        compiled = compile_fn(pattern, flags)
        if timeout is None:
            return [compiled.search(text) is not None for text in texts]
        import time  # noqa: PLC0415 — deadline for the whole list

        deadline = time.monotonic() + timeout
        out = []
        for text in texts:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise UserRegexError(
                    "pattern took too long to run — simplify it")
            out.append(compiled.search(text, timeout=remaining)
                       is not None)
        return out

    return _bounded_regex_work(pattern, work,
                               timeout_seconds=timeout_seconds)
