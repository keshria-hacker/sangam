"""Tool executor for running tool calls.

Pi-style hook layer (see ``hooks.py``): every call passes
``before_tool_call`` (may block with a reason — a blocked call never
executes) and ``after_tool_call`` (may rewrite/redact the result).
The shared ``executor`` instance carries the ECC guard hooks, so the
chat provider tool path gets the same destructive-bash and
config-protection blocks as the agent loop (which builds its own
guarded executor). A caller that constructs its own ``ToolExecutor``
without hooks keeps the legacy unguarded behaviour and must opt in
explicitly.

Same-file mutations are serialized per resolved path argument (pi's
file-mutation-queue semantics, via one ``asyncio.Lock`` per path), so
two parallel writes to one file cannot interleave.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from pathlib import Path
from typing import Any

from .registry import ToolRegistry, registry
from .schemas import ToolCall, ToolResult, repair_tool_arguments

logger = logging.getLogger(__name__)

# Tools whose handler mutates a file identified by a `path` argument.
_MUTATING_FILE_TOOLS = frozenset({"write_file", "edit_file"})

# P15-AUTO-AGENT: create/save tools where the identical call twice in
# one model batch is a weaker model repeating itself, not two
# intentions (two notes with the same title AND body, two identical
# drafts). Within one execute_multiple batch the duplicate is not
# run again; it reports the first result and says so plainly. Across
# batches/turns nothing is suppressed — the user may ask again. If
# the first attempt failed, the identical call runs for real: it is
# a genuine retry, not a duplicate.
_DEDUPE_CREATE_TOOLS = frozenset({
    "create_note", "create_artifact", "create_task", "create_goal",
    "create_project", "create_automation", "create_eval_task",
    # P47-WORKFLOW-AGENT: identical draft/edit/run twice in one
    # batch is a repeat, not two intentions (run = duplicate spend).
    "create_workflow", "update_workflow", "run_workflow",
    "delegate_to_agent",  # P48: identical delegation = duplicate spend
    "calendar_create_event", "email_create_draft", "memory_save",
    "add_life_entry",
    # FIX5-JARVIS: identical spend/publish/queue/run calls in one
    # batch were not deduped — two images, two public links, two
    # night tasks, two automation runs from one repeated call.
    # undo_action with no id is the sharpest: the second identical
    # call undid the NEXT action, not the same one.
    "generate_image", "render_motion_scene", "speak_text",
    "edit_photo", "publish_artifact", "queue_for_night",
    "run_automation_now", "test_workflow_node", "undo_action",
    # FIX6-JARVIS: identical diary entry / git commit in one batch
    # is the same repeat (duplicate diary row; second commit of
    # the same message after the first landed).
    "diary_write", "git_commit",
    # FIX7-JARVIS: identical idempotent mutations in one batch
    # were not deduped — a second delete errored confusingly, a
    # second set_setting journaled a duplicate undo, a second
    # cancel reported "already cancelled" as if it had failed.
    "set_setting", "switch_model", "set_workflow_enabled",
    "set_automation_enabled", "cancel_delegation",
    "cancel_night_item", "delete_note", "delete_artifact",
    "delete_workflow", "delete_automation", "delete_life_entry",
    "calendar_delete_event", "calendar_update_event",
    "update_note", "update_artifact", "update_task_status",
    "set_telling_preferences",
})


class ToolExecutionError(Exception):
    def __init__(self, message: str, tool_name: str | None = None, tool_call_id: str | None = None):
        super().__init__(message)
        self.tool_name = tool_name
        self.tool_call_id = tool_call_id


class ToolTimeoutError(ToolExecutionError):
    pass


class ToolValidationError(ToolExecutionError):
    pass


# Failures worth one bounded retry (D-AB-3, SG-0273): a timeout or a
# transport/disk error from a read-only handler is transient — the
# call may succeed on a second attempt. Anything else (bad
# arguments, unknown/disabled tools, hook blocks, semantic-validation
# failures, handler error dicts, non-transient exceptions) is fatal
# and is never retried. Mutating tools are never retried either: a
# failed write may have partially applied, and a retry could apply it
# twice — the read_only gate in _execute_with_retries enforces that.
RETRYABLE_EXCEPTIONS = (TimeoutError, ConnectionError, OSError)


class _EffectiveTimeout(TimeoutError):
    """Timeout carrying the bound that actually applied."""

    def __init__(self, seconds: float):
        super().__init__(f"timed out after {seconds}s")
        self.seconds = seconds


class _SyncHandlerTimeout(TimeoutError):
    """Executor timeout of a sync handler whose thread still runs.

    P22-AUTO-AGENT: a thread cannot be cancelled, so the timed-out
    attempt is still executing — retrying ran the same handler
    concurrently with itself (duplicate spend/effects from a
    supposedly read-only call). Distinct from a handler-raised
    TimeoutError and from an async handler's timeout (cancelled
    cleanly, still retryable); never retried.
    """


def _suggest_tool_name(name: str, known: list[str]) -> str | None:
    """Closest registered tool name for a misspelled call, or None.

    Exact after normalising case and -/space to _ wins; otherwise a
    single difflib match at >=0.8. Ambiguous or distant names get no
    suggestion rather than a wrong one.
    """
    if not isinstance(name, str) or not name.strip():
        return None
    normalised = name.strip().lower().replace("-", "_").replace(" ", "_")
    for candidate in known:
        if candidate.lower() == normalised:
            return candidate
    # P14-AUTO-AGENT: weaker models namespace the name the way some
    # providers present tools ("functions.create_note",
    # "tools.delete_note"). The exact suffix is the suggestion —
    # still never renamed-and-run, so approval gates see the exact
    # name on the retry.
    if "." in normalised:
        suffix = normalised.rsplit(".", 1)[1]
        for candidate in known:
            if candidate.lower() == suffix:
                return candidate
    import difflib

    matches = difflib.get_close_matches(normalised, known, n=2, cutoff=0.8)
    return matches[0] if len(matches) == 1 else None


# P51B112-A: agent tool errors in plain words. Measured at base:
# a handler exception reached the model (and the activity card)
# verbatim — KeyError as a bare ``'title'``, an empty exception as
# a trailing dash, FileNotFoundError with ``[Errno 2]`` and the
# private absolute path, TypeError/sqlite jargon, and secret-shaped
# text unscrubbed; a handler error dict/list arrived as a Python
# repr; an unknown tool name echoed unbounded (5,000 chars in the
# probe). Authored plain messages (the many handlers raising
# ValueError with a sentence, error strings) are preserved —
# scrubbed and bounded — while known jargon shapes map to a plain
# sentence with a next step. Fallback matching still sees the raw
# text internally; only what is returned is plain.
_PLAIN_TOOL_GENERIC = (
    "That tool hit a problem and could not finish. "
    "Try again, or ask in a different way.")
_JARGON_MARKERS = (
    "traceback", "operationalerror", "integrityerror",
    "invalid literal for", "could not convert string to",
    "unsupported operand", "object has no attribute",
    "object is not callable", "object is not subscriptable",
    "missing 1 required", "takes no arguments",
    "division by zero", "list index out of range",
    "no such table", "no such column",
)


def _scrub_bound(text: str, limit: int = 1000) -> str:
    from ..contracts import redact_error_message  # noqa: PLC0415, TID252

    cleaned = " ".join(redact_error_message(text).split())
    if len(cleaned) > limit:
        cleaned = cleaned[:limit].rstrip() + "…"
    return cleaned


def plain_tool_error(value: Any) -> str:  # noqa: PLR0911, PLR0912 — one plain sentence per failure shape, table-like
    """Plain, scrubbed, bounded sentence for a tool failure.

    Accepts a handler exception or a handler ``error`` value
    (string, dict, list, or empty). Never returns a Python repr,
    an errno/path, secret-shaped text, or a blank.
    """
    if isinstance(value, BaseException):
        exc = value
        if isinstance(exc, FileNotFoundError):
            return "That file or folder could not be found."
        if isinstance(exc, PermissionError):
            return ("Sangam does not have permission to do that. "
                    "Check the file or folder permissions, then "
                    "try again.")
        if isinstance(exc, IsADirectoryError):
            return "That is a folder, not a file."
        if isinstance(exc, NotADirectoryError):
            return "Part of that path is a file, not a folder."
        if isinstance(exc, FileExistsError):
            return "That already exists."
        if isinstance(exc, ConnectionError):
            return ("Could not connect. Check the connection, "
                    "then try again.")
        if isinstance(exc, KeyError):
            key = exc.args[0] if exc.args else None
            if isinstance(key, str) and key.replace(
                    "_", "").replace("-", "").isalnum() \
                    and len(key) <= 64:
                return (f"Something needed was missing: "
                        f"{_scrub_bound(key, 64)}.")
            return "Something needed was missing."
        if isinstance(exc, OSError):
            reason = _scrub_bound(str(getattr(exc, "strerror", "")
                                       or ""), 200)
            if reason and not any(marker in reason.lower()
                                  for marker in _JARGON_MARKERS):
                return (f"The computer could not finish that step "
                        f"({reason[0].lower()}{reason[1:]}).")
            return ("The computer could not finish that file or "
                    "system step. Try again.")
        if isinstance(exc, (TypeError, AttributeError, NameError,
                            IndexError, ZeroDivisionError,
                            ArithmeticError, LookupError)):
            return _PLAIN_TOOL_GENERIC
        text = _scrub_bound(str(exc))
        if not text or any(marker in text.lower()
                           for marker in _JARGON_MARKERS):
            return _PLAIN_TOOL_GENERIC
        return text
    if isinstance(value, dict):
        for key in ("message", "detail", "error", "reason"):
            inner = value.get(key)
            if isinstance(inner, str) and inner.strip():
                return plain_tool_error(inner)
        return _PLAIN_TOOL_GENERIC
    if isinstance(value, (list, tuple)):
        parts = [plain_tool_error(item) for item in value[:3]
                 if isinstance(item, str) and item.strip()]
        return "; ".join(parts) if parts else _PLAIN_TOOL_GENERIC
    if isinstance(value, str):
        text = _scrub_bound(value)
        if not text:
            return "the tool reported failure without a reason"
        if any(marker in text.lower() for marker in _JARGON_MARKERS):
            return _PLAIN_TOOL_GENERIC
        return text
    if value is None or value is False:
        return "the tool reported failure without a reason"
    return _PLAIN_TOOL_GENERIC


class ToolExecutor:
    def __init__(
        self,
        tool_registry: ToolRegistry | None = None,
        default_timeout: float = 30.0,
        max_result_size: int = 100000,
        hooks: Any = None,
        max_retries: int = 2,
        retry_backoff_base: float = 0.1,
    ):
        self.registry = tool_registry or registry
        # FIX9-JARVIS: junk bounds were honoured literally — an inf
        # max_retries retried a transient read forever, a nan/zero
        # timeout killed every call, a negative result cap mangled
        # content. Bounds clamp to sane values at construction.
        import math as _math

        def _num(value, default, lo, hi):
            if isinstance(value, bool) or not isinstance(
                    value, (int, float)) or not _math.isfinite(
                    float(value)):
                return default
            return max(lo, min(float(value), hi))

        self.default_timeout = _num(default_timeout, 30.0, 0.1, 3600.0)
        self.max_result_size = int(_num(max_result_size, 100000,
                                        1000, 10_000_000))
        self._active_tasks = {}
        # HookRegistry from ..hooks, or None for the legacy behaviour.
        self.hooks = hooks
        self._mutation_locks: dict[str, asyncio.Lock] = {}
        # D-AB-3: bounded safe retries (SG-0273). max_retries is the
        # number of RETRIES after the first attempt (2 retries = 3
        # attempts); retry_backoff_base scales the sleep between
        # attempts (attempt * base seconds). Tests inject base 0.
        self.max_retries = int(_num(max_retries, 2, 0, 5))
        self.retry_backoff_base = _num(retry_backoff_base, 0.1,
                                       0.0, 10.0)

    def _mutation_lock(self, tool_name: str, arguments: dict) -> tuple[str, asyncio.Lock] | None:
        if tool_name not in _MUTATING_FILE_TOOLS:
            return None
        path = arguments.get("path")
        if not isinstance(path, str) or not path:
            return None
        # P20-AUTO-AGENT: key by the resolved file, as the module
        # docstring always claimed — "a.txt", "./a.txt" and
        # "sub/../a.txt" are one file and must serialise, while the
        # same relative path under two isolated run roots is two
        # files and must not. Resolve exactly as the handlers do
        # (per-run tool root when set, else the workspace root).
        raw = Path(path)
        if raw.is_absolute():
            key = str(raw.resolve())
        else:
            try:
                from .builtin import _get_workspace_root  # noqa: PLC0415

                root = _get_workspace_root()
            except Exception:  # noqa: BLE001 — fall back to config
                from ..config import settings  # noqa: PLC0415, TID252

                root = Path(settings.WORKSPACE_ROOT).resolve()
            key = str((root / raw).resolve())
        lock = self._mutation_locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._mutation_locks[key] = lock
        return key, lock

    def _release_mutation_lock(self, key: str, lock) -> None:
        """Forget an idle mutation lock (FIX5-REL): the dict
        otherwise grew one entry per file path ever mutated,
        forever, in a long-lived desktop process."""
        if (not lock.locked() and not getattr(lock, "_waiters", None)
                and self._mutation_locks.get(key) is lock):
            self._mutation_locks.pop(key, None)

    async def execute(self, tool_call: ToolCall) -> ToolResult:
        """Execute one call: before-hooks, then the handler, then after-hooks.

        After-hooks run on every returned result (success, validation
        error, timeout, handler error, hook block) so redaction can
        never be bypassed by the failure path. Cancellation still
        propagates as an exception.
        """
        result = await self._execute_inner(tool_call)
        if self.hooks is not None:
            from ..hooks import HookedResult
            hooked = HookedResult(
                content=result.content, data=result.data,
                is_error=result.is_error, error=result.error)
            hooked = await self.hooks.run_after(
                tool_call.name, dict(tool_call.arguments), hooked)
            result = ToolResult(
                tool_call_id=result.tool_call_id, name=result.name,
                content=hooked.content, data=hooked.data,
                is_error=hooked.is_error, error=hooked.error)
        return result

    async def _execute_inner(self, tool_call: ToolCall) -> ToolResult:
        start_time = time.time()
        # P18-AUTO-AGENT: refuse oversized/deep arguments before
        # repair, hooks or the handler ever see them.
        from .schemas import tool_argument_bounds_error

        bounds_error = tool_argument_bounds_error(tool_call.arguments)
        if bounds_error is not None:
            return ToolResult(
                tool_call_id=tool_call.id,
                name=tool_call.name,
                content=f"Error: {bounds_error}",
                error=bounds_error,
                is_error=True,
            )
        tool_def = self.registry.get(tool_call.name)
        repair_notes: list[str] = []

        if tool_def is not None and self.registry.is_enabled(tool_call.name):
            # P10-AGENT weaker-model repair: coerce unambiguous
            # argument mistakes (numbers as strings, invented extra
            # keys, enum case) before validation, and report every
            # repair in the result. Ambiguous values are left for
            # validation to reject. P11-AUTO-AGENT: repair runs
            # BEFORE the before-hooks, so guards judge the arguments
            # that will actually execute, not the pre-repair shape.
            from .schemas import repair_tool_arguments

            repaired_args, repair_notes = repair_tool_arguments(
                tool_def.parameters, dict(tool_call.arguments))
            if repair_notes:
                tool_call = ToolCall(id=tool_call.id, name=tool_call.name,
                                     arguments=repaired_args)

        # Hook point 1 — before_tool_call, consulted on EVERY call,
        # including calls to unknown tools (a guard may deny by pattern).
        if self.hooks is not None:
            decision = await self.hooks.run_before(
                tool_call.name, dict(tool_call.arguments))
            if decision.block:
                return ToolResult(
                    tool_call_id=tool_call.id,
                    name=tool_call.name,
                    content=f"Error: Blocked by hook: {decision.reason}",
                    error=decision.reason,
                    is_error=True,
                )

        if not tool_def:
            # P11-AUTO-AGENT: teach the recovery. A weaker model that
            # wrote "create-note" / "Create_Note" / "creat_note" gets
            # the exact name to retry with. The call is NEVER silently
            # renamed and run: approval gates key on the exact name,
            # so renaming here could execute a gated delete/publish/
            # spend the user never approved.
            suggestion = _suggest_tool_name(
                tool_call.name, self.registry.list_all())
            hint = (f" Did you mean '{suggestion}'? Retry with that "
                    "exact tool name." if suggestion else
                    " Use one of the tool names you were offered, "
                    "spelled exactly.")
            # P51B112-A: the echoed name is caller-supplied —
            # scrubbed and bounded, never an unbounded echo.
            shown_name = _scrub_bound(str(tool_call.name), 80)
            return ToolResult(
                tool_call_id=tool_call.id,
                name=tool_call.name,
                content=f"Error: Unknown tool '{shown_name}'.{hint}",
                error=f"Unknown tool: {shown_name}",
                is_error=True,
            )

        if not self.registry.is_enabled(tool_call.name):
            return ToolResult(
                tool_call_id=tool_call.id,
                name=tool_call.name,
                content=f"Error: Tool '{tool_call.name}' is disabled",
                error=f"Tool disabled: {tool_call.name}",
                is_error=True,
            )
        valid, error = self._validate_arguments(tool_def, tool_call.arguments)
        if not valid:
            # Teach the retry: name the expected arguments so the
            # model can correct itself next round instead of guessing.
            properties = tool_def.parameters.get("properties") or {}
            required = tool_def.parameters.get("required") or []
            expected = ", ".join(
                f"{name}{'*' if name in required else ''} "
                f"({(properties.get(name) or {}).get('type', 'value')})"
                for name in properties) or "no arguments"
            return ToolResult(
                tool_call_id=tool_call.id,
                name=tool_call.name,
                content=(f"Error: Invalid arguments - {error}. "
                         f"Expected arguments for {tool_call.name}: "
                         f"{expected} (* = required). "
                         "Retry with corrected arguments."),
                error=f"Validation error: {error}",
                is_error=True,
            )

        if not tool_def.handler:
            return ToolResult(
                tool_call_id=tool_call.id,
                name=tool_call.name,
                content=f"Error: Tool '{tool_call.name}' has no handler",
                error=f"No handler for tool: {tool_call.name}",
                is_error=True,
            )

        try:
            result = await self._execute_with_retries(tool_def, tool_call)
            duration = time.time() - start_time
            logger.info(f"Tool '{tool_call.name}' executed in {duration:.2f}s")

            # Check if handler returned an error dict. P19-AUTO-AGENT:
            # ok=False is a failure too (P18 fixed the undo
            # descriptor; the executor still counted it as success,
            # so an identical duplicate create was suppressed as
            # "deduplicated" instead of retried).
            # P20-AUTO-AGENT: {"ok": True, "error": None} is a success
            # shape, not a failure — only a truthy error value counts
            # (matching undo_descriptor). A non-text error value is
            # stringified below instead of crashing ToolResult.
            is_handler_error = isinstance(result, dict) and (
                bool(result.get("error")) or result.get("ok") is False)

            # SG-0284: a failed integration gets its tailored fallback
            # message appended (D-AB-6) so the model can relay it and
            # the turn continues as ordinary chat.
            fallback = None
            if is_handler_error:
                from .fallbacks import fallback_message

                fallback = fallback_message(
                    tool_call.name, str(result.get("error") or ""))

            # SG-0393 (D-VC-10): per-tool result-shape validation — a
            # well-typed result can still be malformed (a search result
            # missing its snippet, a write result with a string size).
            # A shape failure is FLAGGED, not errored: the raw result
            # is still usable with a warning, and semantic validation
            # is skipped for it (its shape is already broken; the
            # semantic validators assume the shape). A validator bug
            # fails open (log + proceed as valid) so it can never
            # crash a turn.
            shape_warning = None
            if not is_handler_error and isinstance(result, dict):
                try:
                    from .result_schemas import validate_tool_result_shape

                    shape_ok, shape_errors = validate_tool_result_shape(
                        tool_call.name, result
                    )
                except Exception:  # noqa: BLE001 — fail open, never crash the turn
                    logger.warning(
                        "Tool result shape validation failed for '%s'",
                        tool_call.name, exc_info=True)
                    shape_ok, shape_errors = True, []
                if not shape_ok:
                    shape_warning = (
                        "[Warning: "
                        f"{tool_call.name} result did not match its expected shape: "
                        + "; ".join(shape_errors[:3])
                        + " — using the raw result as returned.]"
                    )
                    logger.warning(
                        "Tool '%s' result failed shape validation: %s",
                        tool_call.name, "; ".join(shape_errors[:3]))

            # SG-0493: semantic validation — a well-shaped result can
            # still be wrong (a calculator result that does not match
            # its expression, a search result unrelated to the query).
            # An invalid result is an error, never surfaced as good.
            if not is_handler_error and isinstance(result, dict) and shape_warning is None:
                from .result_validation import validate_tool_result

                valid, reason = validate_tool_result(
                    tool_call.name, dict(tool_call.arguments), result
                )
                if not valid:
                    return ToolResult(
                        tool_call_id=tool_call.id,
                        name=tool_call.name,
                        content=f"Error: Tool result failed semantic validation: {reason}",
                        data=result,
                        error=f"Semantic validation failed: {reason}",
                        is_error=True,
                    )

            # P10-AGENT: every successful mutating result carries its
            # undo descriptor (delete / restore / honest cannot-undo)
            # and any argument repairs, so the activity card and the
            # model both see exactly what happened.
            if isinstance(result, dict) and not is_handler_error:
                from .undo import undo_descriptor

                descriptor = undo_descriptor(tool_call.name, result)
                if descriptor is not None:
                    result = {**result, "undo": descriptor}
                if repair_notes:
                    result = {**result,
                              "repaired_arguments": repair_notes}
            if is_handler_error:
                # FIX7-JARVIS: handler errors reached the model as
                # a Python dict repr ({'ok': False, 'error': …}),
                # not plain words it can relay. P51B112-A: the
                # error value itself can be a dict/list repr or
                # carry secret-shaped text — plain_tool_error
                # extracts/scrubs/bounds it centrally.
                error_text = plain_tool_error(result.get("error"))
                content = f"Error: {error_text}"
            else:
                content = str(result)
            if repair_notes and not is_handler_error:
                content += ("\n[Arguments repaired: "
                            + "; ".join(repair_notes) + "]")
            if shape_warning:
                content = f"{shape_warning}\n{content}"
            if fallback:
                content += f"\n{fallback}"
            if len(content) > self.max_result_size:
                content = content[:self.max_result_size] + f"\n... [truncated, {len(content) - self.max_result_size} chars omitted]"

            return ToolResult(
                tool_call_id=tool_call.id,
                name=tool_call.name,
                content=content,
                data=result if isinstance(result, dict) else None,
                is_error=is_handler_error,
                error=(error_text
                       if result.get("error")
                       else "tool reported ok=false")
                if is_handler_error else None,
            )

        except TimeoutError as exc:
            duration = time.time() - start_time
            logger.warning(f"Tool '{tool_call.name}' timed out after {duration:.2f}s")
            bound = getattr(exc, "seconds", self.default_timeout)
            return ToolResult(
                tool_call_id=tool_call.id,
                name=tool_call.name,
                content=f"Error: Tool execution timed out after {bound:g}s",
                error="timeout",
                is_error=True,
            )

        except asyncio.CancelledError:
            duration = time.time() - start_time
            logger.warning(f"Tool '{tool_call.name}' cancelled after {duration:.2f}s")
            raise

        except Exception as e:
            duration = time.time() - start_time
            logger.error(f"Tool '{tool_call.name}' failed after {duration:.2f}s: {e}")
            # SG-0284: a failed integration gets its tailored fallback
            # message appended (D-AB-6); anything else keeps the plain
            # error (no marker matched).
            from .fallbacks import fallback_message

            # P51B112-A: returned words are plain (see
            # plain_tool_error); fallback matching above still
            # uses the raw text internally.
            plain = plain_tool_error(e)
            content = f"Error: {plain}"
            fallback = fallback_message(tool_call.name, str(e), exc=e)
            if fallback:
                content += f"\n{fallback}"
            return ToolResult(
                tool_call_id=tool_call.id,
                name=tool_call.name,
                content=content,
                error=plain,
                is_error=True,
            )

    async def _execute_with_retries(self, tool_def, tool_call: ToolCall):
        """Run the handler with bounded safe retries (D-AB-3, SG-0273).

        Retries only a transient failure (``RETRYABLE_EXCEPTIONS``)
        from a read-only tool, at most ``max_retries`` times with
        ``retry_backoff_base * attempt`` seconds between attempts.
        A mutating tool, a fatal exception, or an exhausted budget
        raises the last failure to the caller's error handling. A
        handler error dict is not an exception and is never retried.
        ``asyncio.CancelledError`` is a BaseException, so it is never
        caught here and always propagates (cancellation, SG-0277).
        """
        attempts = 0
        while True:
            attempts += 1
            try:
                found = self._mutation_lock(tool_call.name, tool_call.arguments)
                if found is not None:
                    lock_key, lock = found
                    try:
                        async with lock:
                            return await self._execute_with_timeout(
                                tool_def.handler, tool_call.arguments)
                    finally:
                        self._release_mutation_lock(lock_key, lock)
                return await self._execute_with_timeout(
                    tool_def.handler, tool_call.arguments)
            except RETRYABLE_EXCEPTIONS as exc:
                if isinstance(exc, _SyncHandlerTimeout) \
                        or not tool_def.read_only \
                        or attempts > self.max_retries:
                    raise
                logger.warning(
                    f"Tool '{tool_call.name}' transient failure "
                    f"(attempt {attempts}/{self.max_retries + 1}): {exc}; retrying")
                await asyncio.sleep(self.retry_backoff_base * attempts)

    async def execute_planned(self, tool_calls) -> list[ToolResult]:
        """Execute calls honouring declared dependencies (D-AB-2,
        SG-0268/SG-0269).

        Accepts ``ToolCall`` objects or dicts with optional ``reads``
        (ids of calls whose results this call needs). Groups come from
        ``plan_tool_calls``: groups run in order, calls inside one
        group run concurrently via ``execute_multiple``. Results return
        in input order. A call with no ``reads`` lands in the first
        group, so the model path (which declares none) behaves exactly
        as ``execute_multiple`` did — the planner is now the execution
        mechanism, not just a planning endpoint.
        """
        from ..agent_runtime.loop import plan_tool_calls

        calls: list[ToolCall] = []
        raw_reads: list[list[str]] = []
        for raw in tool_calls or []:
            if isinstance(raw, ToolCall):
                call = raw
                reads: list[str] = []
            elif isinstance(raw, dict):
                # P20-AUTO-AGENT: weak-model shapes — arguments as a
                # JSON string, reads as one id string — run; anything
                # unusable refuses with a plain ValueError (the
                # planner's own refusal type), never AttributeError /
                # TypeError from deep in the normalisation.
                raw_args = raw["args"] if "args" in raw \
                    else raw.get("arguments")
                if raw_args is None:
                    arguments: dict = {}
                elif isinstance(raw_args, dict):
                    arguments = dict(raw_args)
                elif isinstance(raw_args, str):
                    try:
                        parsed_args = json.loads(raw_args)
                    except ValueError:
                        parsed_args = None
                    if not isinstance(parsed_args, dict):
                        raise ValueError(
                            "tool call arguments must be an object")
                    arguments = parsed_args
                else:
                    raise ValueError(
                        "tool call arguments must be an object")
                call = ToolCall(
                    id=str(raw.get("id", "")),
                    name=str(raw.get("name", "")),
                    arguments=arguments,
                )
                raw_reads_value = raw.get("reads")
                if raw_reads_value is None:
                    reads = []
                elif isinstance(raw_reads_value, str):
                    reads = [raw_reads_value]
                elif isinstance(raw_reads_value, (list, tuple)):
                    reads = [str(r) for r in raw_reads_value]
                else:
                    raise ValueError(
                        "tool call reads must be a list of call ids")
            else:
                raise ValueError(  # noqa: TRY004 — planner refusal type
                    "tool calls must be objects with id, name and "
                    "arguments")
            calls.append(call)
            raw_reads.append(reads)
        # P19-AUTO-AGENT: a weaker model may reuse one call id for
        # different calls (or omit ids). The planner keys by id and
        # refuses duplicates, so plan under a synthetic per-position
        # id and map results back by position — every call executes
        # exactly once, in input order. A reads edge naming a
        # duplicated id binds to its first occurrence; an unknown
        # reads id still reaches the planner and is refused there.
        first_index_of: dict[str, int] = {}
        for i, call in enumerate(calls):
            first_index_of.setdefault(call.id, i)
        planned = []
        for i, call in enumerate(calls):
            planned.append({
                "id": f"#{i}", "name": call.name,
                "args": dict(call.arguments),
                "reads": [f"#{first_index_of[r]}" if r in first_index_of
                          else r for r in raw_reads[i]]})
        groups = plan_tool_calls(planned)
        results_by_index: dict[int, ToolResult] = {}
        # P21-AUTO-AGENT: a call that declares it reads another call's
        # result must not run when that result is a failure — the
        # input it needs never arrived, so a dependent mutation would
        # run blind. Blocked dependents (transitively) report an
        # honest not-run error; independent siblings still execute.
        dep_indices = [
            [first_index_of[r] for r in raw_reads[i]
             if r in first_index_of]
            for i in range(len(calls))]

        def _index_of(planned_call) -> int:
            return int(planned_call.id[1:])

        def _blocked_result(index: int) -> ToolResult | None:
            for dep in dep_indices[index]:
                dep_result = results_by_index.get(dep)
                if dep_result is not None and dep_result.is_error:
                    call = calls[index]
                    return ToolResult(
                        tool_call_id=call.id, name=call.name,
                        content=(
                            f"Error: {call.name} was not run: it reads "
                            f"the result of call {calls[dep].id!r} "
                            f"({calls[dep].name}), which failed, so "
                            "the input it needs never arrived. Fix "
                            "that call and retry."),
                        error=(f"dependency {calls[dep].id!r} failed; "
                               "call not run"),
                        is_error=True)
            return None
        # D-CODE-5 (SG-0260): context gathering before code changes.
        # Before the first group containing a mutating file call
        # executes, gather the targets' graph context (outline,
        # imports, callers) and prefix it onto the first mutating
        # result, so the model sees it in the same tool message and
        # the persisted tool_calls_json carries it. The gate gathers,
        # never refuses; a graph failure degrades to a note and the
        # group still runs. No synthetic tool result is emitted: an
        # orphan tool_call_id would break strict providers.
        context_attached = False
        # P22-AUTO-AGENT: one dedupe memory for the whole planned
        # batch, across dependency groups (see execute_multiple).
        dedupe_state: dict[str, ToolResult] = {}
        for group in groups:
            runnable = []
            for entry in group:
                blocked = _blocked_result(_index_of(entry))
                if blocked is not None:
                    results_by_index[_index_of(entry)] = blocked
                else:
                    runnable.append(entry)
            group = runnable
            pending_context = None
            if not context_attached and any(
                    calls[_index_of(c)].name in _MUTATING_FILE_TOOLS
                    for c in group):
                targets = [calls[_index_of(c)].arguments.get("path")
                           for c in group
                           if calls[_index_of(c)].name
                           in _MUTATING_FILE_TOOLS
                           and isinstance(
                               calls[_index_of(c)].arguments.get("path"),
                               str)]
                try:
                    from ..code_graph_queries import (
                        format_edit_context,
                        gather_edit_context_for_root,
                    )
                    # OPT-1 (D-OPT1-1): gathering can build the graph;
                    # never run that on the event loop.
                    pending_context = await asyncio.to_thread(
                        gather_edit_context_for_root, None, targets)
                    pending_context_text = format_edit_context(pending_context)
                except Exception as exc:  # noqa: BLE001 — never fatal
                    logger.warning("edit-context gathering failed: %s", exc)
                    pending_context = {
                        "files": {}, "fresh": False,
                        "note": (f"Context gathering failed ({exc}); "
                                 "proceeding without it.")}
                    pending_context_text = (
                        "Context gathered before this edit (code graph):\n"
                        f"- Context gathering failed ({exc}); proceeding without it.")
                context_attached = True
            group_results = await self.execute_multiple(
                [calls[_index_of(c)] for c in group],
                _dedupe_state=dedupe_state)
            if pending_context is not None:
                for result in group_results:
                    if result.name in _MUTATING_FILE_TOOLS:
                        result.content = (
                            pending_context_text + "\n\n" + result.content)
                        data = dict(result.data) if isinstance(result.data, dict) else {}
                        data["context_gathered"] = pending_context
                        result.data = data
                        break
                pending_context = None
            for entry, result in zip(group, group_results):
                results_by_index[_index_of(entry)] = result
        return [results_by_index[i] for i in range(len(calls))]

    def _dedupe_key(self, tool_call) -> str | None:
        """Identity of a create call for in-batch dedupe, or None."""
        if tool_call.name not in _DEDUPE_CREATE_TOOLS:
            return None
        arguments = dict(tool_call.arguments)
        tool_def = self.registry.get(tool_call.name)
        if tool_def is not None:
            # Two shapes that repair to the same call are the same
            # intent (e.g. tags "a" vs ["a"]).
            arguments, _notes = repair_tool_arguments(
                tool_def.parameters, arguments)
        try:
            material = json.dumps(arguments, sort_keys=True,
                                  default=str)
        except (TypeError, ValueError):
            return None
        return f"{tool_call.name}:{material}"

    async def execute_multiple(self, tool_calls, _dedupe_state=None):
        # P15-AUTO-AGENT: identical create calls in one batch run
        # once (see _DEDUPE_CREATE_TOOLS). First occurrences run as
        # before; a duplicate of a successful create reports that
        # result instead of creating a second thing, while a
        # duplicate of a failed create runs for real.
        # P22-AUTO-AGENT: execute_planned passes one shared
        # _dedupe_state across its dependency groups — identical
        # creates split across groups are still one batch repeating
        # itself, and each group alone could not see the duplicate.
        first_index: dict[str, int] = {}
        duplicate_of: dict[int, int] = {}
        for i, tc in enumerate(tool_calls):
            key = self._dedupe_key(tc)
            if key is None:
                continue
            if key in first_index or (
                    _dedupe_state is not None and key in _dedupe_state):
                duplicate_of[i] = first_index.get(key, -1)
            else:
                first_index[key] = i
        if not duplicate_of and _dedupe_state is None:
            return await self._execute_batch(tool_calls)
        firsts = [tc for i, tc in enumerate(tool_calls)
                  if i not in duplicate_of]
        first_results = await self._execute_batch(firsts)
        by_index = {i: first_results[pos]
                    for pos, i in enumerate(
                        i for i in range(len(tool_calls))
                        if i not in duplicate_of)}
        # The latest successful result per intent, so a third copy
        # after a failed first and successful second still dedupes.
        success_by_key: dict[str, ToolResult] = dict(_dedupe_state or {})
        for i, result in by_index.items():
            key = self._dedupe_key(tool_calls[i])
            if key and not result.is_error:
                success_by_key[key] = result
        for i in sorted(duplicate_of):
            tc = tool_calls[i]
            key = self._dedupe_key(tc)
            prior = success_by_key.get(key) if key else None
            if prior is not None:
                data = (dict(prior.data) if isinstance(prior.data, dict)
                        else prior.data)
                if isinstance(data, dict):
                    data["deduplicated"] = True
                    # FIX7-JARVIS: the copied result carried the
                    # original's Undo (journal id included); this
                    # call changed nothing, so its Undo must not
                    # act on the original.
                    data["undo"] = {
                        "kind": "none",
                        "reason": "That already existed, so this "
                                  "call changed nothing to undo."}
                by_index[i] = ToolResult(
                    tool_call_id=tc.id, name=tc.name,
                    content=prior.content + (
                        f"\n[Duplicate {tc.name} call with identical "
                        "arguments was not run again; the result "
                        "above is the one that was created.]"),
                    data=data, error=None, is_error=False)
            else:
                result = (await self._execute_batch([tc]))[0]
                by_index[i] = result
                if key and not result.is_error:
                    success_by_key[key] = result
        if _dedupe_state is not None:
            _dedupe_state.update(success_by_key)
        return [by_index[i] for i in range(len(tool_calls))]

    async def _execute_batch(self, tool_calls):
        # D-AB-4 (SG-0277): track in-flight tasks so cancel_all()
        # genuinely interrupts them. Tasks are removed on completion
        # (or on cancellation of the gather) — the registry never
        # holds a finished task.
        tasks = [asyncio.create_task(self.execute(tc)) for tc in tool_calls]
        # P19-AUTO-AGENT: keyed by task identity, not call id — two
        # calls reusing one id (or two concurrent batches) used to
        # overwrite each other, so cancel_all() missed a live task
        # and one batch's cleanup deregistered another's.
        for task in tasks:
            self._active_tasks[id(task)] = task
        try:
            results = await asyncio.gather(*tasks, return_exceptions=True)
        finally:
            for task in tasks:
                self._active_tasks.pop(id(task), None)

        final_results = []
        for i, result in enumerate(results):
            if isinstance(result, asyncio.CancelledError):
                # D-AB-4 (SG-0277): a child cancelled via cancel_all()
                # becomes an error ToolResult, never a raw exception in
                # the results list — the provider loop reads
                # .tool_call_id/.content off every result, and a raw
                # CancelledError there would crash the turn instead of
                # reporting the cancellation. (When the gather itself
                # is cancelled — e.g. the stream task dying on Stop —
                # gather raises and the cancellation still propagates.)
                tc = tool_calls[i]
                final_results.append(ToolResult(
                    tool_call_id=tc.id,
                    name=tc.name,
                    content="Error: Tool execution was cancelled",
                    error="cancelled",
                    is_error=True,
                ))
            elif isinstance(result, BaseException):
                # FIX5-JARVIS: a BaseException (SystemExit etc.) fell
                # through and was appended AS the result object,
                # crashing the provider loop reading .content.
                tc = tool_calls[i]
                final_results.append(ToolResult(
                    tool_call_id=tc.id,
                    name=tc.name,
                    content=f"Error: {str(result)}",
                    error=str(result),
                    is_error=True,
                ))
            else:
                final_results.append(result)

        return final_results

    def _validate_arguments(self, tool_def, arguments):
        from .schemas import validate_tool_arguments
        return validate_tool_arguments(tool_def, arguments)

    async def _execute_with_timeout(self, handler, arguments, timeout=None):
        if timeout is None:
            timeout = self.default_timeout
            # FIX5-JARVIS: tools whose own bounded wait exceeds the
            # 30 s executor default (delegate/get_delegation wait
            # up to 120 s, wait_timer 300 s, run_bash/execute_code
            # timeout args) were killed mid-wait and reported as
            # timeouts — a delegate retry could then spend twice.
            # Honour the call's declared bound, capped.
            for key in ("wait_seconds", "timeout", "seconds"):
                value = arguments.get(key) if isinstance(
                    arguments, dict) else None
                if isinstance(value, (int, float)) \
                        and not isinstance(value, bool) \
                        and value == value and value not in (
                            float("inf"), float("-inf")):
                    timeout = max(timeout, min(float(value) + 15.0, 330.0))
                    break

        if asyncio.iscoroutinefunction(handler):
            try:
                return await asyncio.wait_for(
                    handler(**arguments), timeout=timeout)
            except TimeoutError:
                # FIX7-JARVIS: name the bound that applied (a
                # declared wait extends it past the default).
                raise _EffectiveTimeout(timeout) from None
        loop = asyncio.get_event_loop()
        future = loop.run_in_executor(None, lambda: handler(**arguments))
        try:
            return await asyncio.wait_for(
                asyncio.shield(future), timeout=timeout)
        except TimeoutError:
            if not future.done():
                # FIX7-JARVIS: keep the effective bound on the
                # sync-timeout shape too.
                exc = _SyncHandlerTimeout(
                    f"sync handler still running after {timeout}s")
                exc.seconds = timeout  # type: ignore[attr-defined]
                raise exc from None
            # A handler that itself raised TimeoutError is done
            # here and keeps the ordinary retryable shape.
            raise

    def cancel_all(self):
        for task in self._active_tasks.values():
            task.cancel()
        self._active_tasks.clear()


def _guarded_shared_executor() -> ToolExecutor:
    """Build the shared executor with the ECC guard hooks attached.

    Imported lazily (at the bottom of this module, once the class is
    defined) so ``hooks`` — which itself pulls in the database model
    for durable approvals — does not participate in the class
    definition above. This is the instance the chat provider tool path
    uses, so a model-driven tool call can no longer bypass the
    destructive-bash / config-protection rules that the agent loop
    already enforced.
    """
    from ..hooks import default_guard_registry

    return ToolExecutor(hooks=default_guard_registry())


executor = _guarded_shared_executor()
