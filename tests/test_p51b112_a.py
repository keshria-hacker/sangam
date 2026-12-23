"""P51B112-A — agent tool errors in plain words.

At base a handler exception reached the model and the activity
card verbatim: KeyError as a bare ``'title'``, an empty exception
as a trailing dash, FileNotFoundError with ``[Errno 2]`` and the
private absolute path, TypeError/sqlite jargon, secret-shaped
text unscrubbed; a handler error dict/list arrived as a Python
repr; an unknown tool name echoed unbounded. Authored plain
messages are preserved (scrubbed, bounded); jargon shapes map to
a plain sentence. Fallback matching still sees the raw text.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _run(handler, name="demo_tool"):
    from backend.tools.executor import ToolExecutor
    from backend.tools.registry import ToolRegistry
    from backend.tools.schemas import ToolCall, ToolDefinition

    registry = ToolRegistry()
    registry.register(ToolDefinition(
        name="demo_tool", description="demo",
        parameters={"type": "object", "properties": {}},
        handler=handler))
    executor = ToolExecutor(tool_registry=registry, max_retries=0,
                            retry_backoff_base=0)
    return asyncio.run(executor.execute(
        ToolCall(id="1", name=name, arguments={})))


def _raiser(exc):
    async def handler(**_kwargs):
        raise exc
    return handler


def _returner(value):
    async def handler(**_kwargs):
        return value
    return handler


def test_exception_jargon_becomes_plain():
    cases = [
        (KeyError("title"),
         "Error: Something needed was missing: title."),
        (RuntimeError(),
         "Error: That tool hit a problem and could not finish. "
         "Try again, or ask in a different way."),
        (FileNotFoundError(2, "No such file or directory",
                           "/home/user/private/notes.db"),
         "Error: That file or folder could not be found."),
        (PermissionError(13, "Permission denied", "/srv/x"),
         "Error: Sangam does not have permission to do that. "
         "Check the file or folder permissions, then try again."),
        (TypeError("unsupported operand type(s) for +: "
                   "'int' and 'str'"),
         "Error: That tool hit a problem and could not finish. "
         "Try again, or ask in a different way."),
        (RuntimeError("sqlite3.OperationalError: no such table: "
                      "users_secret"),
         "Error: That tool hit a problem and could not finish. "
         "Try again, or ask in a different way."),
        (ValueError("invalid literal for int() with base 10: 'x'"),
         "Error: That tool hit a problem and could not finish. "
         "Try again, or ask in a different way."),
        (ConnectionError("refused"),
         "Error: Could not connect. Check the connection, "
         "then try again."),
    ]
    for exc, expected in cases:
        result = _run(_raiser(exc))
        assert result.is_error
        assert result.content == expected, result.content
        assert result.error == expected.removeprefix("Error: ")
        assert "/home/user" not in result.content
        assert "Errno" not in result.content


def test_authored_plain_messages_preserved_and_scrubbed():
    result = _run(_raiser(ValueError(
        "That note is already in the trash.")))
    assert result.content == \
        "Error: That note is already in the trash."
    secret = "abc123secretvalue"
    result = _run(_raiser(ValueError(
        f"auth failed token={secret}")))
    assert secret not in result.content
    assert secret not in (result.error or "")
    assert "[REDACTED]" in result.content


def test_handler_error_values_are_plain_not_repr():
    result = _run(_returner(
        {"ok": False,
         "error": {"code": 500, "detail": "The store is busy."}}))
    assert result.content == "Error: The store is busy."
    assert result.error == "The store is busy."
    result = _run(_returner({"error": ["first problem",
                                        "second problem"]}))
    assert result.content == "Error: first problem; second problem"
    result = _run(_returner({"ok": False}))
    assert result.content == \
        "Error: the tool reported failure without a reason"
    assert result.error == "tool reported ok=false"
    secret = "abc123secretvalue"
    result = _run(_returner({"error": f"auth failed token={secret}"}))
    assert secret not in result.content
    assert secret not in (result.error or "")


def test_unknown_tool_name_echo_is_bounded():
    result = _run(_returner({"ok": True}), name="x" * 5000)
    assert result.is_error
    assert len(result.content) < 300
    assert len(result.error or "") < 150
    # A near-miss still teaches the exact retry name.
    result = _run(_returner({"ok": True}), name="demo_tool ")
    assert "Did you mean 'demo_tool'?" in result.content


def test_record_pin():
    # Suite Y1 re-pin: per-batch doc literals expired at the
    # development-one freeze (deleted batch records are history,
    # never re-added). Durable current-truth invariants only.
    import re
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    def read(rel):
        return (root / rel).read_text(encoding="utf-8")
    state = read("docs/planning/CURRENT_STATE.md")
    assert "development-one" in state
    assert "729 Implemented / 4 Partially / 0 Not implemented of 733" in state
    assert "454,508 / 455,000" in state
    assert "No push" in state and "no ZIP" in state
    index = read("docs/README.md")
    assert "729 Implemented / 4 Partially" in index
    assert "planning/CURRENT_STATE.md" in index
    assert "Where things live" in index
    links = read("docs/planning/ALL_GIVEN_LINKS.md")
    nums = [int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|", links, re.M)]
    assert nums == list(range(1, 123))
    for rel in ("README.md", "ARCHITECTURE.md",
                "docs/planning/HANDOVER.md"):
        assert "Sangam" in read(rel), rel
