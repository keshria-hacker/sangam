"""P23-AUTO-AGENT: automation + agent reliability hunt (unseen states).

Failing-first findings pinned here:
- the approval tray preview scrubbed labelled secrets but a bare
  provider-shaped key in a plain string, an ``encryption_key`` /
  ``signing_key`` field, and set/bytes/dict-key shapes rode into the
  tray (and to a paired device) unredacted;
- workflow run-history redaction and bundle scrubbing missed nested
  credential objects (``credentials: {pass: ...}``) and
  session/private/signing key names, so a shared bundle could carry
  a live secret while claiming none were included;
- template references could not address hyphenated node ids / input
  keys (valid ids an AI draft commonly emits) or list items, so the
  step silently received the literal ``{{...}}`` text or "";
- the code node silently dropped keyword arguments and ``**``
  unpacking (``sorted(xs, reverse=True)`` returned ascending) and
  returned bytes/complex values history cannot store as JSON; a
  skill node coerced "nan"/"1e999" to non-finite numbers;
- an automation check stored the observed excerpt/diff verbatim in
  run history, secret-bearing page/file content included;
- an email/chat event trigger missed a same-instant, same-count
  replacement (one row deleted, a new one arrived with the same
  creation stamp): the fingerprint never moved.
Email still has NO send tool (pinned below).
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

_SK = "sk-" + "A" * 30


def test_approval_preview_redacts_bare_keys_and_odd_shapes():
    from backend.agent_runtime.approval import AsyncApprovalChannel

    channel = AsyncApprovalChannel()
    item = channel.defer("run-1", "bash", {
        "command": f"deploy --key {_SK}",
        "encryption_key": "LEAK-ENC",
        "signing_key": "LEAK-SIGN",
        "private_key": "LEAK-PRIV",
        "vals": {_SK},
        "raw": b"LEAK-BYTES",
        "nested": {_SK: 1},
        "title": "Weekly report",
        "author": "Ada",
    })
    for secret in (_SK, "LEAK-ENC", "LEAK-SIGN", "LEAK-PRIV",
                   "LEAK-BYTES"):
        assert secret not in item.args_preview
    # Ordinary values stay readable so the user can judge the call.
    assert "Weekly report" in item.args_preview
    assert "Ada" in item.args_preview


def test_history_and_bundle_scrub_nested_credentials():
    from backend.workflows import _redact_for_history, workflow_bundle

    history = _redact_for_history({
        "credentials": {"user": "bob", "pass": "LEAK-PASS"},
        "session_id": "LEAK-SESS",
        "private_key": "LEAK-PRIV",
        "signing_key": "LEAK-SIGN",
        "name": "Ada",
        "pinned_output": "keep-me",
    })
    dumped = json.dumps(history)
    for secret in ("LEAK-PASS", "LEAK-SESS", "LEAK-PRIV", "LEAK-SIGN"):
        assert secret not in dumped
    assert history["name"] == "Ada"
    assert history["pinned_output"] == "keep-me"

    definition = {"nodes": [{"id": "a", "type": "http_request",
                             "config": {
                                 "credentials": {"pass": "LEAK-PASS2"},
                                 "session": "LEAK-SESS2",
                                 "url": "https://api.example.com/v1",
                             }}], "edges": []}
    bundle = workflow_bundle("Mine", definition)
    out = json.dumps(bundle)
    assert "LEAK-PASS2" not in out
    assert "LEAK-SESS2" not in out
    assert bundle["scrubbed"]  # named, so the importer knows to refill
    assert "https://api.example.com/v1" in out


def test_template_refs_hyphenated_ids_and_list_items():
    from backend.workflows import (
        _unresolved_template_refs,
        check_template_refs,
        render_template,
    )

    rendered = render_template(
        "{{nodes.my-step.output}} {{input.user-name}} "
        "{{nodes.a.items.1}} {{nodes.a.items.9}}",
        {"user-name": "Ada"},
        {"my-step": {"output": "hi"}, "a": {"items": ["x", "y"]}})
    assert rendered == "hi Ada y "

    node = {"id": "b", "type": "text", "config": {
        "template": "{{nodes.my-step.output}} {{nodes.a.items.1}} "
                    "{{nodes.ghost.output}}"}}
    unresolved = _unresolved_template_refs(
        node, {}, {"my-step": {"output": "hi"},
                   "a": {"items": ["x", "y"]}})
    assert unresolved == ["nodes.ghost.output"]

    definition = {"nodes": [
        {"id": "my-step", "type": "text",
         "config": {"template": "hi"}},
        {"id": "b", "type": "text",
         "config": {"template": "{{nodes.my-step.output}}"}},
    ], "edges": [{"from": "my-step", "to": "b"}]}
    assert check_template_refs(definition) == []


def test_code_node_never_silently_drops_or_invents():
    from backend.workflows import (
        WorkflowError,
        _coerce_skill_output,
        eval_code_expression,
    )

    # Keyword arguments are honoured, not dropped.
    assert eval_code_expression(
        "sorted([3, 1, 2], reverse=True)", {}) == [3, 2, 1]
    assert eval_code_expression("int('ff', base=16)", {}) == 255
    # ** unpacking merges, not vanishes.
    assert eval_code_expression(
        "{**{'a': 1}, 'b': 2}", {}) == {"a": 1, "b": 2}
    # Values run history cannot store as JSON fail honestly.
    for expr in ("b'x'", "1j", "sorted([1], bogus=True)"):
        with pytest.raises(WorkflowError):
            eval_code_expression(expr, {})
    # A skill number is finite or the node fails (never nan/inf).
    for text in ("nan", "inf", "1e999"):
        with pytest.raises(WorkflowError):
            _coerce_skill_output("s", text, "number")
    assert _coerce_skill_output("s", "2.5", "number") == 2.5


def test_automation_check_history_scrubs_secrets():
    from backend.automations import _diff_text, _record_run, _state_for

    state = _state_for(
        {}, f"status ok {_SK} api_key=LEAK-KEY-123456", None)
    assert _SK not in state["excerpt"]
    assert "LEAK-KEY-123456" not in state["excerpt"]
    assert "status ok" in state["excerpt"]

    # A diff against an older, unscrubbed stored excerpt must not
    # re-publish the secret into the new history row either.
    diff = _diff_text({"excerpt": f"old {_SK}", "condition": None},
                      {"excerpt": "new", "condition": None})
    assert _SK not in diff

    class _Db:
        def __init__(self):
            self.rows = []

        def add(self, row):
            self.rows.append(row)

    db = _Db()
    _record_run(db, run_id="run-1", auto_id="a1", user_id="u1",
                status="failed", diff=f"diff {_SK}",
                detail=f"failed with {_SK}",
                before={"excerpt": f"old {_SK}"})
    row = db.rows[0]
    assert _SK not in row.diff_text
    assert _SK not in row.detail
    assert _SK not in row.state_before_json


def test_event_trigger_same_stamp_replacement_fires():
    from backend.workflows import _trigger_should_fire

    stamp = "2026-01-01T00:00:00+00:00"
    # Same stamp, same count, different newest row: a deletion plus a
    # genuinely new arrival in the same instant — fire.
    assert _trigger_should_fire(
        "email", f"email:{stamp}|3|aaa111",
        f"email:{stamp}|3|bbb222") is True
    assert _trigger_should_fire(
        "chat", f"chat:{stamp}|3|aaa111",
        f"chat:{stamp}|3|bbb222") is True
    # Same stamp, count fell, newest row changed: a deletion — silent.
    assert _trigger_should_fire(
        "email", f"email:{stamp}|3|aaa111",
        f"email:{stamp}|2|bbb222") is False
    # Identical fingerprint: nothing happened.
    assert _trigger_should_fire(
        "email", f"email:{stamp}|3|aaa111",
        f"email:{stamp}|3|aaa111") is False
    # Pre-P23 stored fingerprint (no row id): format change, so the
    # poller re-baselines silently instead of firing on upgrade.
    assert _trigger_should_fire(
        "email", f"email:{stamp}|3",
        f"email:{stamp}|3|bbb222") is False
    # Stamp advancing still fires, as before.
    assert _trigger_should_fire(
        "email", f"email:{stamp}|3|aaa111",
        "email:2026-01-01T00:00:01+00:00|4|bbb222") is True


def test_no_email_send_tool_still():
    from backend.tools.registry import registry

    names = registry.list_all()
    assert not any("send" in name and "mail" in name for name in names)
