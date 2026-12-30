"""P14-AUTO-AGENT: resume-after-edit, retry honesty, repair depth.

Failing-first findings pinned here:
- resuming a paused/failed run after EDITING a step silently reused
  the old step's output (the checkpoint fingerprint was recorded but
  never checked on the resume path), and downstream steps that had
  consumed the old output were reused too — history showed results
  for steps that, as now written, never ran;
- a retried step that may already have applied its effect (saved /
  sent / appended) succeeded or failed with no plain note that the
  effect may now exist twice;
- weaker-model repair still dropped three unambiguous shapes: the
  arguments wrapper holding a JSON *string*, JSON-stringified
  lists/objects with trailing commas or single quotes, and a
  namespaced tool name (``functions.create_note``) got no exact-name
  suggestion to retry with.
Email still has NO send tool.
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


def _run(coro):
    return asyncio.run(coro)


# ---------------------------------------------------------------------------
# Resume after edit: a changed step (and its downstream) re-runs
# ---------------------------------------------------------------------------

def _def(a_template):
    return {"nodes": [
        {"id": "a", "type": "text", "config": {"template": a_template}},
        {"id": "b", "type": "text",
         "config": {"template": "{{nodes.a}}-b"}},
        {"id": "keep", "type": "text", "config": {"template": "keep"}},
    ], "edges": [{"from": "a", "to": "b"}]}


def test_resume_after_edit_reruns_changed_step_and_downstream():
    from backend.workflows import execute_definition

    outputs, results, error = _run(execute_definition(_def("one"), {}))
    assert error is None and outputs["b"] == "one-b"

    # Unchanged resume: everything reuses the checkpoint, nothing re-runs.
    outputs2, results2, error2 = _run(execute_definition(
        _def("one"), {}, resume_outputs=outputs, resume_results=results))
    assert error2 is None and outputs2["b"] == "one-b"
    assert results2["a"].get("checkpoint_note") is None

    # The user edits step a, then resumes the old run. The old output
    # must NOT be passed off as the edited step's result, and b (which
    # consumed a's old output) must re-run too. The untouched,
    # unrelated step still reuses its checkpoint.
    outputs3, results3, error3 = _run(execute_definition(
        _def("two"), {}, resume_outputs=outputs, resume_results=results))
    assert error3 is None
    assert outputs3["a"] == "two"
    assert outputs3["b"] == "two-b"
    assert outputs3["keep"] == "keep"
    assert "changed" in (results3["a"].get("checkpoint_note") or "")
    assert "changed" in (results3["b"].get("checkpoint_note") or "")
    assert results3["keep"].get("checkpoint_note") is None


def test_resume_legacy_checkpoint_without_fingerprint_still_reuses():
    from backend.workflows import execute_definition

    outputs, results, error = _run(execute_definition(_def("one"), {}))
    assert error is None
    legacy = {nid: {k: v for k, v in r.items() if k != "fingerprint"}
              for nid, r in results.items()}
    # A pre-fingerprint checkpoint cannot prove a step changed, so it
    # keeps the long-standing reuse behaviour (never a surprise re-run
    # of a step that may have applied a side effect).
    outputs2, _results2, error2 = _run(execute_definition(
        _def("two"), {}, resume_outputs=outputs, resume_results=legacy))
    assert error2 is None and outputs2["b"] == "one-b"


def test_branched_failure_records_fingerprint_and_reruns_when_fixed():
    from backend.workflows import execute_definition

    def definition(expression):
        return {"nodes": [
            {"id": "boom", "type": "code",
             "config": {"expression": expression},
             "on_error": "continue"},
            {"id": "after", "type": "text",
             "config": {"template": "done"}},
        ], "edges": [{"from": "boom", "to": "after"}]}

    outputs, results, error = _run(execute_definition(
        definition("1/0"), {}))
    assert results["boom"]["status"] == "failed_continued"
    assert results["boom"].get("fingerprint")

    # Unchanged resume reuses the handled failure (P11: never re-apply
    # a possibly-partial side effect).
    _o, results2, _e = _run(execute_definition(
        definition("1/0"), {},
        resume_outputs=outputs, resume_results=results))
    assert results2["boom"]["status"] == "failed_continued"
    assert results2["boom"].get("checkpoint_note") is None

    # The user fixes the expression and resumes: the handled failure
    # is no longer the step as written, so it runs again and succeeds.
    outputs3, results3, error3 = _run(execute_definition(
        definition("1+1"), {},
        resume_outputs=outputs, resume_results=results))
    assert error3 is None
    assert results3["boom"]["status"] == "succeeded"
    assert "changed" in (results3["boom"].get("checkpoint_note") or "")


# ---------------------------------------------------------------------------
# Retry honesty: a possibly-applied effect may now exist twice
# (P15-AUTO-AGENT: internal saves are recognised and not duplicated,
# so the note now says that instead of warning — see
# tests/test_p15_auto_agent.py for the prevention evidence.)
# ---------------------------------------------------------------------------

def test_retry_of_side_effect_step_notes_possible_duplicate(monkeypatch):
    import backend.workflows as wf

    calls = {"n": 0}

    async def flaky(node, run_input, node_outputs, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("connection dropped after saving")
        return {"saved": True}

    monkeypatch.setattr(wf, "_run_node", flaky)
    definition = {"nodes": [
        {"id": "save", "type": "note_create",
         "config": {"title": "t"}, "retries": 1},
    ], "edges": []}
    _outputs, results, error = _run(wf.execute_definition(definition, {}))
    assert error is None and results["save"]["attempts"] == 2
    note = results["save"].get("note") or ""
    assert "does not make a duplicate" in note, results["save"]


def test_retry_of_pure_step_has_no_duplicate_alarm(monkeypatch):
    import backend.workflows as wf

    calls = {"n": 0}

    async def flaky(node, run_input, node_outputs, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("boom")
        return "ok"

    monkeypatch.setattr(wf, "_run_node", flaky)
    definition = {"nodes": [
        {"id": "t", "type": "text", "config": {"template": "x"},
         "retries": 1},
    ], "edges": []}
    _outputs, results, error = _run(wf.execute_definition(definition, {}))
    assert error is None
    assert "twice" not in (results["t"].get("note") or "")


# ---------------------------------------------------------------------------
# Weaker-model repair depth
# ---------------------------------------------------------------------------

_PARAMS = {
    "type": "object", "additionalProperties": False,
    "required": ["title"],
    "properties": {
        "title": {"type": "string"},
        "tags": {"type": "array", "items": {"type": "string"}},
        "meta": {"type": "object",
                 "properties": {"count": {"type": "integer"}}},
    },
}


def test_repair_wrapper_holding_json_string():
    from backend.tools.schemas import ToolDefinition, repair_tool_arguments, validate_tool_arguments

    definition = ToolDefinition(name="t", description="d",
                                parameters=_PARAMS)
    repaired, notes = repair_tool_arguments(
        _PARAMS, {"arguments": '{"title": "x", "tags": ["a"]}'})
    valid, error = validate_tool_arguments(definition, repaired)
    assert valid, error
    assert repaired == {"title": "x", "tags": ["a"]}
    assert notes
    # A wrapper string that is not a JSON object is never guessed:
    # it drops as unknown and validation rejects honestly.
    repaired, _ = repair_tool_arguments(
        _PARAMS, {"arguments": "title is x"})
    valid, _error = validate_tool_arguments(definition, repaired)
    assert not valid


def test_repair_json_string_with_trailing_comma_or_single_quotes():
    from backend.tools.schemas import ToolDefinition, repair_tool_arguments, validate_tool_arguments

    definition = ToolDefinition(name="t", description="d",
                                parameters=_PARAMS)
    for tags in ('["a", "b",]', "['a', 'b']"):
        repaired, notes = repair_tool_arguments(
            _PARAMS, {"title": "x", "tags": tags})
        valid, error = validate_tool_arguments(definition, repaired)
        assert valid, (tags, error)
        assert repaired["tags"] == ["a", "b"], tags
        assert notes
    for meta in ('{"count": 3,}', "{'count': '3'}"):
        repaired, notes = repair_tool_arguments(
            _PARAMS, {"title": "x", "meta": meta})
        valid, error = validate_tool_arguments(definition, repaired)
        assert valid, (meta, error)
        assert repaired["meta"] == {"count": 3}, meta
        assert notes
    # A plain string is still wrapped, never comma-split or mangled.
    repaired, _ = repair_tool_arguments(
        _PARAMS, {"title": "x", "tags": "a, b"})
    assert repaired["tags"] == ["a, b"]


def test_namespaced_tool_name_suggests_exact_name_without_executing():
    from backend.tools import builtin  # noqa: F401
    from backend.tools.executor import ToolExecutor
    from backend.tools.registry import registry
    from backend.tools.schemas import ToolCall

    executor = ToolExecutor(tool_registry=registry, hooks=None)
    for wrong in ("functions.create_note", "tools.create_note",
                  "functions.delete_note"):
        result = _run(executor.execute(ToolCall(
            id="u1", name=wrong,
            arguments={"title": "x", "body": "y", "note_id": "n1"})))
        # Suggested, never silently renamed-and-run (approval gates
        # key on the exact name — the P11 law still holds).
        assert result.is_error, wrong
        exact = wrong.split(".", 1)[1]
        assert f"'{exact}'" in result.content, (wrong, result.content)


def test_no_email_send_tool_still():
    from backend.tools.registry import registry

    names = registry.list_all()
    assert not any("send" in name and "mail" in name for name in names)
