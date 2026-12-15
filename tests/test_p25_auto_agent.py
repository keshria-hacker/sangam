"""P25-AUTO-AGENT: inlet-filter fail-closed decision + reliability hunt.

Failing-first findings pinned here:
- Inlet (privacy) filters failed OPEN: a filter that timed out on a
  catastrophic pattern, a corrupt stored filter list, or any other
  filter error was swallowed in ``llm._efficiency_prepare`` and the
  message went to the provider UNREDACTED, silently — the exact
  opposite of the Settings promise ("hide text before your messages
  are sent to a model"). Decision: fail CLOSED (see
  docs/planning/phase25/P25-AUTO-AGENT.md).
- The same filter never looked inside ``content_parts`` / list
  content, which is what providers actually put on the wire for
  image/audio messages — the text part rode along unredacted even
  when the filter worked.
- Filter preview crashed (500) on a timing-out pattern and showed
  corrupt saved filters as "nothing to hide".
- Weaker-model tool directives: a no-argument directive (or
  ``arguments: null``) was dropped, ``Create-Note``-style name
  variants were dropped, a ``{"tool_call": {...}}`` wrapper was
  dropped, and ``<tool_call>`` tags / an empty ``tool`` fence leaked
  into the text shown to the user.
- Bundle/history/approval-preview scrubbing missed webhook URLs
  (the URL itself is the credential), ``sessionid=`` values, and
  signed-URL query secrets (``?sig=`` / ``?key=``).
Email still has NO send tool (pinned below).
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _run(coro):
    return asyncio.run(coro)


class _FakeDB:
    """db.get(UserPreference, id) -> row with the given settings blob."""

    def __init__(self, settings_json):
        self._row = SimpleNamespace(settings_json=settings_json)

    async def get(self, _model, _pk):
        return self._row


def _settings_with_filters(filters) -> str:
    return json.dumps({"inletFilters": json.dumps(filters)})


_CATASTROPHIC = [{"label": "slow", "pattern": r"(a|aa)+$",
                  "kind": "regex", "replacement": "[r]",
                  "enabled": True}]


def _prepare(settings_json, messages):
    from backend.llm import _efficiency_prepare

    return _run(_efficiency_prepare(
        _FakeDB(settings_json), "user-1", "some-model", messages, {},
        cache_eligible_request=False))


# ---------------------------------------------------------------------------
# Inlet filters fail closed: nothing is sent unredacted, ever
# ---------------------------------------------------------------------------

def test_filter_timeout_blocks_send_instead_of_sending_unredacted():
    from backend.declarative_ext import DeclarativeExtError

    with pytest.raises(DeclarativeExtError) as caught:
        _prepare(_settings_with_filters(_CATASTROPHIC),
                 [{"role": "user", "content": "a" * 40 + "!"}])
    message = str(caught.value)
    assert "Nothing was sent" in message
    assert "privacy filter" in message
    # The block message itself must not echo the pattern or message.
    assert "(a|aa)" not in message
    assert "aaaa" not in message


def test_corrupt_stored_filters_block_send():
    from backend.declarative_ext import DeclarativeExtError

    messages = [{"role": "user", "content": "hello SecretName"}]
    corrupt_blobs = [
        # Filter list is not readable JSON.
        json.dumps({"inletFilters": "[{not json"}),
        # Filter list is JSON but not a list.
        json.dumps({"inletFilters": json.dumps({"pattern": "x"})}),
        # A stored filter no longer validates (bad pattern).
        _settings_with_filters(
            [{"label": "x", "pattern": "(", "kind": "regex"}]),
        # The whole settings blob is unreadable: filters unknown.
        "{not json at all",
    ]
    for blob in corrupt_blobs:
        with pytest.raises(DeclarativeExtError) as caught:
            _prepare(blob, messages)
        assert "Nothing was sent" in str(caught.value)


def test_no_filters_and_disabled_filter_do_not_block():
    messages = [{"role": "user", "content": "a" * 40 + "!"}]
    # No settings at all: plain pass-through, unchanged.
    assert _prepare(None, messages)["messages"] == messages
    assert _prepare("{}", messages)["messages"] == messages
    # A switched-off filter that would time out must not block:
    # the owner turned it off, so nothing is promised.
    disabled = [{**_CATASTROPHIC[0], "enabled": False}]
    prepared = _prepare(_settings_with_filters(disabled), messages)
    assert prepared["messages"] == messages


def test_working_filter_still_redacts_and_sends():
    filters = [{"label": "name", "pattern": "SecretName",
                "kind": "literal", "replacement": "[removed]",
                "enabled": True}]
    prepared = _prepare(_settings_with_filters(filters),
                        [{"role": "user", "content": "hi SecretName"}])
    assert prepared["messages"][0]["content"] == "hi [removed]"


def test_filter_covers_content_parts_and_list_content():
    """Providers put content_parts / list content on the wire instead
    of the plain string; the text parts must be redacted too."""
    from backend.declarative_ext import filter_messages, validate_filters

    filters = validate_filters(
        [{"label": "name", "pattern": "SecretName"}])
    messages = [
        {"role": "user", "content": "hi SecretName",
         "content_parts": [
             {"type": "text", "text": "hi SecretName"},
             {"type": "image_url",
              "image_url": {"url": "data:image/png;base64,AAAA"}}]},
        {"role": "user", "content": [
            {"type": "text", "text": "SecretName again"},
            {"type": "input_text", "text": "and SecretName"}]},
        {"role": "assistant", "content": "SecretName"},
    ]
    out = filter_messages(messages, filters)
    assert out[0]["content"] == "hi [removed]"
    assert out[0]["content_parts"][0]["text"] == "hi [removed]"
    assert out[0]["content_parts"][1]["image_url"]["url"].endswith("AAAA")
    assert out[1]["content"][0]["text"] == "[removed] again"
    assert out[1]["content"][1]["text"] == "and [removed]"
    # Assistant history stays as recorded (established boundary).
    assert out[2]["content"] == "SecretName"
    # Copy-on-write: the caller's messages are untouched.
    assert messages[0]["content_parts"][0]["text"] == "hi SecretName"
    assert messages[1]["content"][0]["text"] == "SecretName again"


def test_chat_stream_filter_block_is_plain_error_event():
    """The chat path surfaces the block as a terminal ERROR event
    with the plain message — no provider call, no silent send."""
    from backend.llm import stream_response_events

    async def collect():
        events = []
        async for event in stream_response_events(
                model_id="some-model",
                messages=[{"role": "user", "content": "a" * 40 + "!"}],
                db=_FakeDB(_settings_with_filters(_CATASTROPHIC)),
                user_id="user-1"):
            events.append(event)
        return events

    events = _run(collect())
    errors = [e for e in events if str(e.type) == "error"]
    assert errors, [str(e.type) for e in events]
    assert "Nothing was sent" in errors[0].error.message


def test_preview_timeout_and_corrupt_saved_filters_are_honest_422():
    from backend.api_routes.declarative_ext_routes import preview_filters
    from fastapi import HTTPException

    user = SimpleNamespace(id="user-1")
    # A pattern that times out on the sample: honest 422, not a 500.
    with pytest.raises(HTTPException) as caught:
        _run(preview_filters(
            {"text": "a" * 40 + "!", "filters": _CATASTROPHIC},
            db=_FakeDB("{}"), user=user))
    assert caught.value.status_code == 422
    # Corrupt saved filters: preview must not pretend nothing hides.
    with pytest.raises(HTTPException) as caught:
        _run(preview_filters(
            {"text": "hi SecretName"},
            db=_FakeDB(json.dumps({"inletFilters": "[{broken"})),
            user=user))
    assert caught.value.status_code == 422


def test_settings_read_says_when_saved_filters_are_unreadable():
    """The settings screen must not show "No filters yet" while
    sends are blocked on unreadable saved filters."""
    from backend.declarative_ext import load_actions_filters

    corrupt = _run(load_actions_filters(
        _FakeDB(json.dumps({"inletFilters": "[{broken"})), "user-1"))
    assert corrupt["filters"] == []
    assert corrupt["filters_unreadable"] is True
    clean = _run(load_actions_filters(_FakeDB("{}"), "user-1"))
    assert clean == {"actions": [], "filters": []}


def test_gateway_maps_filter_block_to_plain_400():
    from backend.api_routes.gateway_v1_routes import _provider_error
    from backend.declarative_ext import (
        FILTER_BLOCKED_MESSAGE,
        FilterBlockedError,
    )

    error = _provider_error(
        FilterBlockedError(FILTER_BLOCKED_MESSAGE), "some-model")
    assert error.status == 400
    assert "Nothing was sent" in error.body()["error"]["message"]


# ---------------------------------------------------------------------------
# Weaker-model tool directives: repair what small models actually emit
# ---------------------------------------------------------------------------

def test_directive_without_arguments_still_runs():
    from backend.tools.structured_fallback import parse_tool_directives

    offered = {"list_notes", "create_note"}
    for text in ('```sangam-tool\n{"tool": "list_notes"}\n```',
                 '```sangam-tool\n{"tool": "list_notes",'
                 ' "arguments": null}\n```'):
        calls, cleaned = parse_tool_directives(text, offered)
        assert calls == [{"name": "list_notes", "arguments": {}}]
        assert cleaned == ""


def test_directive_name_variants_repair_only_to_offered_tools():
    from backend.tools.structured_fallback import parse_tool_directives

    offered = {"create_note", "list_notes"}
    for name in ("Create_Note", "create-note", "create note",
                 "CREATE_NOTE"):
        text = ('```sangam-tool\n{"tool": "' + name + '",'
                ' "arguments": {"title": "x"}}\n```')
        calls, _ = parse_tool_directives(text, offered)
        assert calls == [{"name": "create_note",
                          "arguments": {"title": "x"}}], name
    # A variant of a tool that was NOT offered never executes.
    text = ('```sangam-tool\n{"tool": "delete-note",'
            ' "arguments": {"id": "1"}}\n```')
    calls, _ = parse_tool_directives(text, offered)
    assert calls == []
    # Ambiguous: two offered tools normalise to the same name —
    # never guess which one the model meant.
    text = ('```sangam-tool\n{"tool": "create note",'
            ' "arguments": {}}\n```')
    calls, _ = parse_tool_directives(
        text, {"create_note", "create-note"})
    assert calls == []


def test_directive_wrapper_and_tool_call_tags():
    from backend.tools.structured_fallback import parse_tool_directives

    offered = {"create_note"}
    wrapped = ('```sangam-tool\n{"tool_call": {"name": "create_note",'
               ' "arguments": {"title": "x"}}}\n```')
    calls, cleaned = parse_tool_directives(wrapped, offered)
    assert calls == [{"name": "create_note",
                      "arguments": {"title": "x"}}]
    assert cleaned == ""
    # Local models emit <tool_call> tags; the tags must not leak
    # into the text shown to the user.
    tagged = ('<tool_call>\n{"name": "create_note",'
              ' "arguments": {"title": "x"}}\n</tool_call>')
    calls, cleaned = parse_tool_directives(tagged, offered)
    assert calls == [{"name": "create_note",
                      "arguments": {"title": "x"}}]
    assert "tool_call" not in cleaned
    # A ```tool fence likewise leaves no empty fence behind.
    fenced = '```tool\n{"tool": "create_note", "arguments": {}}\n```'
    calls, cleaned = parse_tool_directives(fenced, offered)
    assert calls == [{"name": "create_note", "arguments": {}}]
    assert cleaned == ""
    # Plain prose JSON that is not a directive stays untouched —
    # including data that merely names an offered tool.
    prose = 'Here is data: {"name": "bob", "age": 3}'
    calls, cleaned = parse_tool_directives(prose, offered)
    assert calls == [] and cleaned == prose
    prose = '```json\n{"name": "create_note", "age": 3}\n```'
    calls, cleaned = parse_tool_directives(prose, offered)
    assert calls == [] and cleaned == prose


# ---------------------------------------------------------------------------
# Secret scrubbing siblings: webhook URLs, session ids, signed URLs
# ---------------------------------------------------------------------------

def test_bundle_and_history_scrub_webhook_and_signed_urls():
    from backend.workflows import scrub_for_export, workflow_bundle

    definition = {"nodes": [{"id": "a", "type": "http", "config": {
        "webhook_url": "https://hooks.example.com/services/T0/B0/SECRETVALUE",
        "notes": "cookie is sessionid=abc123secret; theme=dark",
        "url": "https://files.example.com/f?sig=abc123secret&expires=9",
        "plain": "https://example.com/page?theme=dark",
    }}]}
    bundle = workflow_bundle("w", definition)
    text = json.dumps(bundle)
    assert "SECRETVALUE" not in text
    assert "abc123secret" not in text
    assert "theme=dark" in text  # ordinary URLs stay readable
    assert any("webhook_url" in path for path in bundle["scrubbed"])

    exported = scrub_for_export(definition)
    assert "SECRETVALUE" not in json.dumps(exported)
    assert "abc123secret" not in json.dumps(exported)


def test_approval_preview_scrubs_webhook_and_session_id():
    from backend.agent_runtime.approval import AsyncApprovalChannel

    channel = AsyncApprovalChannel()
    item = channel.defer("run-1", "http_request", {
        "webhook_url": "https://hooks.example.com/services/T0/B0/SECRETVALUE",
        "headers": "sessionid=abc123secret; theme=dark",
        "url": "https://example.com/page?theme=dark",
    })
    assert "SECRETVALUE" not in item.args_preview
    assert "abc123secret" not in item.args_preview
    assert "theme=dark" in item.args_preview


# ---------------------------------------------------------------------------
# Standing rule: email never auto-sends
# ---------------------------------------------------------------------------

def test_agent_has_no_email_send_tool():
    from backend.agent_runtime.tool_audit import audit_tool_surface

    names = {row["name"] for row in audit_tool_surface()["tools"]}
    assert not any("send" in name and "mail" in name for name in names)
    assert "email_create_draft" in names
