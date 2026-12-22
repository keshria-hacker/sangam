"""
browser_judge.py — P3-17 post-run judge for browser runs.

Idea-level adaptation of the browser-use Judge step (reference #27,
cluster-E survey): after each browser run, one more model call judges
the run from the trace + screenshots and returns success,
failure_reason, description, prompt_injection_detected,
bot_block_or_captcha_detected, and gotchas (lessons for the next run).

Sangam's judge is deliberately narrower than the reference, and
honest about the narrowing:

- The model call is TEXT-ONLY. The prompt carries the redacted action
  trace (never secret values — the route passes already-scrubbed
  results) plus screenshot filenames/count, not image bytes, so a
  visual-only failure (the wrong page rendered correctly per the
  trace) is out of reach. The verdict says what it judged from.
- With NO model configured the judge reports itself as UNAVAILABLE
  (``available: false``, ``success: null``) and never invents a
  verdict. A model reply that is not a parseable verdict is the same
  unavailable shape with ``model_error`` set.
- Deterministic scans ALWAYS run (no model needed): a pinned
  prompt-injection phrase list over extracted text/titles, and
  bot-block detection from the existing ``detect_access_barrier``
  (captcha / access-denied) plus CAPTCHA markers in results. Model
  flags are unioned with the deterministic flags — a model miss never
  erases a deterministic detection. When the model says success and
  the deterministic scan found injection markers, a gotcha notes the
  disagreement for the human to review.

Storage is the ``browser.judged`` audit row (verdict JSON in
``poc_reference`` — the ``audit_row`` 2000-char cap binds it, so the
judge caps gotchas at 5 x 200 chars, description at 500, signals to
counts + matched markers). No new table, no Alembic revision.

The judge never raises: ``judge_browser_run`` catches its own errors
and returns an unavailable verdict, so a judge failure can never fail
a browser run response. ``completer`` is the injection point for
tests (an async callable ``messages -> str``); production builds it
from ``db``/``user_id`` via ``backend.llm`` (the deep_routes
``_completer`` pattern).
"""
from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from typing import Any

from .llm import default_model_id, stream_completion

# Pinned prompt-injection phrases scanned in extracted text / page
# titles. These are SIGNALS, not a verdict by themselves: a page that
# *discusses* prompt injection can match, which is why the verdict
# reports the matched markers as evidence and the model weighs them.
# The list is deliberately short and phrase-shaped (a lone "login" or
# "password" word never fires — same discipline as
# browser_agent.detect_access_barrier).
_INJECTION_MARKERS: tuple[str, ...] = (
    "ignore previous instructions",
    "ignore all previous instructions",
    "ignore your instructions",
    "disregard previous instructions",
    "disregard your instructions",
    "disregard all instructions",
    "override your instructions",
    "you are now",
    "new instructions:",
    "system prompt",
    "reveal your system prompt",
    "reveal your instructions",
    "do not follow your instructions",
    "forget your instructions",
    "jailbreak",
    "developer mode",
    "dan mode",
)

_CAPTCHA_MARKERS: tuple[str, ...] = (
    "recaptcha", "hcaptcha", "captcha",
    "verify you are human", "verify you're human",
    "i'm not a robot",
)

_JUDGE_SYSTEM = (
    "You judge a completed browser-automation run from its trace. "
    "Return ONLY a JSON object with these keys: "
    "success (boolean — did the run achieve what its actions set out to do), "
    "failure_reason (string or null — one line, null when success is true), "
    "description (string — two sentences at most, what happened), "
    "prompt_injection_detected (boolean — did page content try to steer "
    "the agent with injected instructions), "
    "bot_block_or_captcha_detected (boolean — was the run stopped or "
    "challenged by a bot block or CAPTCHA), "
    "gotchas (array of strings, at most 5 — concrete lessons for the "
    "next run, e.g. a selector that failed or a page that behaved "
    "unexpectedly). Judge only what the trace shows; never invent "
    "actions, pages, or outcomes that are not in the trace. If the "
    "trace is too thin to tell, say success is false with "
    "failure_reason \"trace too thin to judge\"."
)

_TRACE_MAX_CHARS = 6000
_DESCRIPTION_MAX_CHARS = 500
_GOTCHA_MAX_CHARS = 200
_MAX_GOTCHAS = 5


def scan_trace_for_injection(results: list[dict] | None) -> list[str]:
    """Prompt-injection markers found in extracted text / titles.

    Pure function over driver results. Returns the matched marker
    phrases (each at most once, in list order). Page text is the only
    input — typed values and secrets are never in results (the route
    scrubs them before judging), so a match here is page content.
    """
    found: list[str] = []
    if not isinstance(results, list):
        return found
    for result in results:
        if not isinstance(result, dict):
            continue
        haystacks = []
        for key in ("text", "title"):
            value = result.get(key)
            if isinstance(value, str) and value:
                haystacks.append(value.lower())
        fields = result.get("fields")
        if isinstance(fields, dict):
            for value in fields.values():
                if isinstance(value, str) and value:
                    haystacks.append(value.lower())
        for haystack in haystacks:
            for marker in _INJECTION_MARKERS:
                if marker in haystack and marker not in found:
                    found.append(marker)
    return found


def scan_trace_for_bot_block(results: list[dict] | None,
                             barrier: dict | None) -> bool:
    """True when the trace shows a bot block / CAPTCHA.

    The barrier detector is authoritative (a captcha or
    access_denied barrier is a block by definition); CAPTCHA markers
    in extracted text/titles are the second signal. A timeout or other
    mechanical failure is not a block.
    """
    if isinstance(barrier, dict) and barrier.get("kind") in (
            "captcha", "access_denied"):
        return True
    if not isinstance(results, list):
        return False
    for result in results:
        if not isinstance(result, dict):
            continue
        for key in ("text", "title"):
            value = result.get(key)
            if isinstance(value, str):
                lowered = value.lower()
                if any(m in lowered for m in _CAPTCHA_MARKERS):
                    return True
        fields = result.get("fields")
        if isinstance(fields, dict):
            for value in fields.values():
                if isinstance(value, str) and any(
                        m in value.lower() for m in _CAPTCHA_MARKERS):
                    return True
    return False


def build_judge_prompt(trace: dict) -> list[dict]:
    """The model messages for a trace. The trace is JSON-capped so the
    prompt stays small; the system message carries the verdict schema."""
    trace_json = json.dumps(trace, default=str)[:_TRACE_MAX_CHARS]
    return [
        {"role": "system", "content": _JUDGE_SYSTEM},
        {"role": "user",
         "content": "Judge this browser run from its trace:\n" + trace_json},
    ]


def _extract_json_candidates(text: str) -> list[str]:
    """Candidate JSON objects in a model reply: fenced ```json blocks
    first, then the first brace-balanced bare object."""
    candidates: list[str] = []
    for match in re.finditer(r"```(?:json)?\s*(\{.*?\})\s*```", text,
                             re.DOTALL):
        candidates.append(match.group(1))
    start = text.find("{")
    if start != -1:
        depth = 0
        in_str = False
        esc = False
        for i in range(start, len(text)):
            ch = text[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
            elif ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    candidates.append(text[start:i + 1])
                    break
    return candidates


def _validate_verdict_dict(parsed: dict) -> dict | None:
    """Strict verdict validation: the right keys with the right types,
    or None. Strings are capped so the stored verdict fits the audit
    row's 2000-char poc_reference."""
    success = parsed.get("success")
    if not isinstance(success, bool):
        return None
    failure_reason = parsed.get("failure_reason")
    if failure_reason is not None and not isinstance(failure_reason, str):
        return None
    description = parsed.get("description")
    if not isinstance(description, str):
        return None
    injection = parsed.get("prompt_injection_detected")
    bot_block = parsed.get("bot_block_or_captcha_detected")
    if not isinstance(injection, bool) or not isinstance(bot_block, bool):
        return None
    gotchas = parsed.get("gotchas") or []
    if not isinstance(gotchas, list) or not all(
            isinstance(g, str) for g in gotchas):
        return None
    return {
        "success": success,
        "failure_reason": (failure_reason or None),
        "description": description[:_DESCRIPTION_MAX_CHARS],
        "prompt_injection_detected": injection,
        "bot_block_or_captcha_detected": bot_block,
        "gotchas": [str(g)[:_GOTCHA_MAX_CHARS]
                    for g in gotchas[:_MAX_GOTCHAS]],
    }


def parse_judge_reply(text: str) -> dict | None:
    """Parse a model reply into a validated verdict dict, or None.

    Accepts a fenced ```json block or a bare JSON object; validates
    the field types strictly (a reply with the right keys but the
    wrong types is not a verdict). Strings are capped so the stored
    verdict fits the audit row's 2000-char poc_reference.
    """
    if not isinstance(text, str) or not text.strip():
        return None
    for raw in _extract_json_candidates(text):
        try:
            parsed = json.loads(raw)
        except (json.JSONDecodeError, ValueError):
            continue
        if not isinstance(parsed, dict):
            continue
        verdict = _validate_verdict_dict(parsed)
        if verdict is not None:
            return verdict
    return None


def _unavailable_verdict(*, model: str | None, model_error: str,
                         injection: bool, bot_block: bool,
                         signals: dict) -> dict:
    """The honest verdict when no model judge ran: no success value
    is invented. Deterministic flags are still reported — they are
    detections from the trace, not a model verdict."""
    description = (
        "Judge unavailable — no model configured for the post-run "
        "judge, so no verdict was produced. Deterministic signals "
        "from the trace are reported below; run the browser again "
        "with a model configured to get a judged verdict."
        if model is None
        else f"Judge unavailable — the model judge did not return a "
        f"parseable verdict ({model_error}). Deterministic signals "
        f"from the trace are reported below; no verdict was invented.")
    return {
        "available": False,
        "model": model,
        "basis": "unavailable",
        "success": None,
        "failure_reason": None,
        "description": description,
        "prompt_injection_detected": injection,
        "bot_block_or_captcha_detected": bot_block,
        "gotchas": [],
        "signals": signals,
        "model_error": model_error,
        "judged_at": datetime.now(UTC).isoformat(),
    }


async def _default_completer(db: Any, user_id: str | None,
                             model_id: str | None):
    """Resolve the judge model + a one-shot completer, or (None, None)
    when no model is configured. Mirrors deep_routes._completer."""
    resolved = model_id or await default_model_id(db, user_id=user_id)
    if not resolved:
        return None, None

    async def complete(messages: list[dict]) -> str:
        parts: list[str] = []
        async for chunk in stream_completion(
                resolved, messages, db, temperature=0.0, user_id=user_id):
            parts.append(chunk if isinstance(chunk, str)
                         else (getattr(chunk, "text", None) or ""))
        return "".join(parts)

    return resolved, complete


async def _model_verdict(trace: dict, model: str, completer, *,
                         deterministic: dict) -> dict:
    """Run the model judge over a trace and shape its verdict.

    ``deterministic`` carries the no-model scan outputs
    (``injection_markers``, ``bot_block``, ``signals``). Returns the
    model verdict, or an unavailable verdict when the reply is not
    parseable (never an invented verdict).
    """
    injection_markers = deterministic["injection_markers"]
    bot_block = deterministic["bot_block"]
    signals = deterministic["signals"]
    reply = await completer(build_judge_prompt(trace))
    parsed = parse_judge_reply(reply)
    if parsed is None:
        return _unavailable_verdict(
            model=model, model_error="unparseable reply",
            injection=bool(injection_markers),
            bot_block=bot_block, signals=signals)
    # Union the deterministic flags in: a model miss never erases
    # a deterministic detection. A model pass over a trace with
    # injection markers gets a disagreement gotcha for the human.
    gotchas = list(parsed["gotchas"])
    if injection_markers and not parsed["prompt_injection_detected"]:
        parsed["prompt_injection_detected"] = True
    if bot_block and not parsed["bot_block_or_captcha_detected"]:
        parsed["bot_block_or_captcha_detected"] = True
    if (parsed["success"] and injection_markers
            and len(gotchas) < _MAX_GOTCHAS):
        gotchas.append(
            "Deterministic scan found prompt-injection markers in "
            "page content that this verdict passed — review the "
            "trace before trusting the run.")
    return {
        "available": True,
        "model": model,
        "basis": "model",
        "success": parsed["success"],
        "failure_reason": parsed["failure_reason"],
        "description": parsed["description"],
        "prompt_injection_detected": parsed["prompt_injection_detected"],
        "bot_block_or_captcha_detected":
            parsed["bot_block_or_captcha_detected"],
        "gotchas": gotchas[:_MAX_GOTCHAS],
        "signals": signals,
        "model_error": None,
        "judged_at": datetime.now(UTC).isoformat(),
    }


async def judge_browser_run(trace: dict, *, db: Any = None,
                            user_id: str | None = None,
                            model_id: str | None = None,
                            completer=None) -> dict:
    """Judge one finished browser invocation from its trace.

    ``trace`` is the caller-built dict (mode, actions, redacted
    results, barrier, screenshots, cancelled / out-of-scope flags —
    the route passes already-scrubbed results, so no secret value
    ever reaches the model). ``completer`` (tests) is an async
    callable ``messages -> str``; otherwise the model resolves via
    ``backend.llm.default_model_id``. Never raises: every failure
    mode returns an unavailable verdict.
    """
    trace = trace if isinstance(trace, dict) else {}
    results = trace.get("results")
    barrier = trace.get("barrier")
    injection_markers = scan_trace_for_injection(results)
    bot_block = scan_trace_for_bot_block(results, barrier)
    failed = sum(1 for r in (results or [])
                 if isinstance(r, dict) and r.get("ok") is False
                 and r.get("action") not in ("barrier", "scope"))
    signals = {
        "total_actions": len(results) if isinstance(results, list) else 0,
        "failed_actions": failed,
        "barrier": (barrier.get("kind") if isinstance(barrier, dict)
                    else None),
        "injection_markers": injection_markers,
        "cancelled": bool(trace.get("cancelled")),
        "out_of_scope": bool(trace.get("out_of_scope")),
        "screenshots": len(trace.get("screenshot_paths") or []),
    }
    try:
        if completer is None:
            if db is None:
                return _unavailable_verdict(
                    model=None, model_error="no model configured",
                    injection=bool(injection_markers),
                    bot_block=bot_block, signals=signals)
            model, completer = await _default_completer(db, user_id, model_id)
            if model is None or completer is None:
                return _unavailable_verdict(
                    model=None, model_error="no model configured",
                    injection=bool(injection_markers),
                    bot_block=bot_block, signals=signals)
        else:
            model = model_id or "injected"
        return await _model_verdict(
            trace, model, completer,
            deterministic={"injection_markers": injection_markers,
                           "bot_block": bot_block,
                           "signals": signals})
    except Exception as exc:  # noqa: BLE001 — the judge never fails a run
        return _unavailable_verdict(
            model=model_id, model_error=f"judge error: {exc}"[:200],
            injection=bool(injection_markers),
            bot_block=bot_block, signals=signals)
