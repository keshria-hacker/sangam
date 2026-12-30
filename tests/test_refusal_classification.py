"""Refusal classification (SG-0502, D-CB-7).

Pure-function tests for the refusal matrix in
``backend.response_intelligence.refusal``: a completed stream that
produces no answer text is a refusal (or an output-limit empty), not
a blank reply. The route-level half of the matrix — driving the
fixture stream through each finish case and asserting the saved
message + ``generation_details.refusal`` — lives in
``tests/test_chat_behaviour_cluster.py``.
"""
from __future__ import annotations

from backend.response_intelligence.refusal import (
    REFUSAL_NOTICE_CONTENT_FILTER,
    REFUSAL_NOTICE_EMPTY_LENGTH,
    REFUSAL_NOTICE_EMPTY_REPLY,
    REFUSAL_NOTICE_REASONING_ONLY,
    classify_completed_reply,
    detect_provider_refusal_text,
)


def _classify(**overrides):
    kwargs = {
        "finish_reason": "stop",
        "saw_reasoning": False,
        "has_text": False,
        "has_tool_activity": False,
        "has_media": False,
        "has_artifacts": False,
    }
    kwargs.update(overrides)
    return classify_completed_reply(**kwargs)


def test_content_filter_finish_is_a_refusal():
    kind, notice = _classify(finish_reason="content_filter")
    assert kind == "content_filter"
    assert notice == REFUSAL_NOTICE_CONTENT_FILTER
    assert "declined" in notice


def test_reasoning_only_stream_is_a_refusal():
    for finish in ("stop", "length"):
        kind, notice = _classify(finish_reason=finish, saw_reasoning=True)
        assert kind == "reasoning_only", finish
        assert notice == REFUSAL_NOTICE_REASONING_ONLY


def test_empty_length_finish_is_an_output_limit_notice():
    kind, notice = _classify(finish_reason="length")
    assert kind == "empty_length"
    assert notice == REFUSAL_NOTICE_EMPTY_LENGTH


def test_bare_empty_stop_gets_the_generic_notice():
    kind, notice = _classify(finish_reason="stop")
    assert kind == "empty_reply"
    assert notice == REFUSAL_NOTICE_EMPTY_REPLY


def test_answer_text_never_gets_a_notice():
    assert _classify(has_text=True) == (None, None)
    assert _classify(finish_reason="content_filter", has_text=True) == (None, None)
    assert _classify(finish_reason="content_filter", saw_reasoning=True, has_text=True) == (None, None)


def test_tool_media_and_artifact_turns_never_get_a_notice():
    assert _classify(finish_reason="content_filter", has_tool_activity=True) == (None, None)
    assert _classify(finish_reason="content_filter", has_media=True) == (None, None)
    assert _classify(finish_reason="content_filter", has_artifacts=True) == (None, None)
    assert _classify(saw_reasoning=True, has_tool_activity=True) == (None, None)


def test_content_filter_beats_reasoning_only():
    # Both signals present: the filter is the cause, the reasoning
    # is incidental — the refusal notice names the filter.
    kind, _notice = _classify(finish_reason="content_filter", saw_reasoning=True)
    assert kind == "content_filter"


def test_provider_refusal_text_is_detected_not_rewritten():
    assert detect_provider_refusal_text("I'm sorry, I can't help with that.") is True
    assert detect_provider_refusal_text("I cannot help with requests like that.") is True
    assert detect_provider_refusal_text("I'm unable to provide that information.") is True
    assert detect_provider_refusal_text("I\u2019m not able to do that.") is True
    assert detect_provider_refusal_text("The answer is 42.") is False
    assert detect_provider_refusal_text("I can help with that — here is how.") is False
    assert detect_provider_refusal_text("") is False
