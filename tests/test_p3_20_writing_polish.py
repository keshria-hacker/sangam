"""P3-20 tests: Writing polish — local grammar check with accept/reject
per suggestion (reference #48 harper, ADAPT).

Non-vacuity throughout: a planted error the checker catches (and an
accept applies exactly that fix), a correct sentence the checker leaves
alone (no false positive on the fixture), and a reject that leaves the
text unchanged. The engine is Sangam's own deterministic rule set —
never Harper's full grammar coverage — and the tests pin exactly what
it does and does not catch (D-P320-7).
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

from backend.writing_polish import (  # noqa: E402
    ENGINE,
    LANGUAGE,
    NOT_CHECKED,
    apply_polish_fixes,
    polish_text,
)

# Planted-error draft: one of each mapped fix rule, no review noise.
PLANTED = (
    "The the quick brown fox is here. "
    "Teh dog was a apple and more better than the rest ."
)
PLANTED_ACCEPT_ONE = (
    "The quick brown fox is here. "
    "Teh dog was a apple and more better than the rest ."
)

# Correct sentences the checker must leave alone (every word is in the
# bundled common-words list, so no unknown-word noise either).
CLEAN = "The cat sat on the mat."
CLEAN_2 = "The sun is hot today."


def _rules(suggestions):
    return [s["rule"] for s in suggestions]


def _by_rule(suggestions, rule):
    return [s for s in suggestions if s["rule"] == rule]


# ---------------------------------------------------------------------------
# (a) Pure engine: planted errors caught, clean text untouched
# ---------------------------------------------------------------------------


def test_polish_catches_planted_errors_with_spans_and_fixes():
    suggestions = polish_text(PLANTED)
    assert _rules(suggestions) == [
        "repeated-word",
        "common-typo",
        "a-an-agreement",
        "double-comparative",
        "space-before-punctuation",
    ]
    assert all(s["kind"] == "fix" for s in suggestions)
    assert [s["id"] for s in suggestions] == [
        "P3-20-1",
        "P3-20-2",
        "P3-20-3",
        "P3-20-4",
        "P3-20-5",
    ]
    # Every span reads exactly its quote, in offset order.
    offsets = [s["offset"] for s in suggestions]
    assert offsets == sorted(offsets)
    for s in suggestions:
        assert PLANTED[s["offset"]:s["offset"] + s["length"]] == s["quote"]
    by_rule = {s["rule"]: s for s in suggestions}
    assert by_rule["repeated-word"]["replacement"] == "The"
    assert by_rule["common-typo"]["replacement"] == "The"  # "Teh" -> "The"
    assert by_rule["a-an-agreement"]["replacement"] == "an apple"
    assert by_rule["double-comparative"]["replacement"] == "better"
    assert by_rule["space-before-punctuation"]["replacement"] == "."


def test_polish_clean_sentences_are_untouched():
    assert polish_text(CLEAN) == []
    assert polish_text(CLEAN_2) == []
    assert polish_text("He has a red car and a big house.") == []


def test_polish_each_fix_rule_applies_exactly():
    cases = [
        ("double-space", "word  next", "word next"),
        ("missing-space-after-punctuation", "Hello.World", "Hello. World"),
        ("repeated-punctuation", "Really!!", "Really!"),
        ("repeated-punctuation", "Wait....", "Wait..."),
        ("missing-space-after-comma", "a,b", "a, b"),
        ("lowercase-i", "i went home", "I went home"),
        ("space-before-punctuation", "word .", "word."),
        ("trailing-whitespace", "line one  \nline two", "line one\nline two"),
    ]
    for rule, text, expected in cases:
        suggestions = _by_rule(polish_text(text), rule)
        assert suggestions, f"{rule} missed in {text!r}"
        assert len(suggestions) == 1, f"{rule} fired twice in {text!r}"
        assert suggestions[0]["replacement"] is not None
        new_text, applied, skipped = apply_polish_fixes(text, suggestions)
        assert new_text == expected, f"{rule}: {new_text!r} != {expected!r}"
        assert skipped == []
        assert len(applied) == 1
    # "1,000" is exempt from the comma rule (digit, not letter).
    assert _by_rule(polish_text("It costs 1,000 dollars."), "missing-space-after-comma") == []
    # "i" inside another word is not the pronoun.
    assert _by_rule(polish_text("in time"), "lowercase-i") == []


def test_polish_review_only_rules_have_no_replacement():
    # Confusion candidates are flagged for a human to judge, never fixed.
    assert _by_rule(polish_text("This is their book."), "confusion-candidate")
    assert _by_rule(polish_text("This is their book."), "confusion-candidate")[0]["kind"] == "review"
    assert _by_rule(polish_text("This is their book."), "confusion-candidate")[0]["replacement"] is None
    unknown = _by_rule(polish_text("The flibberty gizmo broke."), "unknown-word")
    assert unknown and unknown[0]["kind"] == "review"
    assert unknown[0]["replacement"] is None
    assert _by_rule(polish_text('She said "hello.'), "unbalanced-quotes")
    assert _by_rule(polish_text("Open (the door."), "unbalanced-parens")
    for s in polish_text("This is their book. The flibberty gizmo broke."):
        if s["kind"] == "review":
            assert s["replacement"] is None


def test_polish_accept_applies_exactly_one_fix_and_reject_leaves_text():
    suggestions = polish_text(PLANTED)
    repeated = _by_rule(suggestions, "repeated-word")
    assert len(repeated) == 1
    # Accept: exactly the repeated-word fix, nothing else.
    new_text, applied, skipped = apply_polish_fixes(PLANTED, repeated)
    assert new_text == PLANTED_ACCEPT_ONE
    assert applied == [{"rule": "repeated-word", "offset": 0}]
    assert skipped == []
    # The rejected typo is still in the text, untouched.
    assert "Teh" in new_text
    # Reject: applying nothing is a byte-identical no-op.
    new_text, applied, skipped = apply_polish_fixes(PLANTED, [])
    assert new_text == PLANTED
    assert applied == [] and skipped == []


def test_polish_overlap_resolution_surfaces_second_issue_on_recheck():
    # ",more" and "more better" overlap: the comma fix wins this round,
    # the double comparative is suppressed (not double-applied).
    text = "It was a apple,more better than the rest."
    first = polish_text(text)
    assert _by_rule(first, "missing-space-after-comma")
    assert _by_rule(first, "double-comparative") == []
    fixed, _, _ = apply_polish_fixes(text, _by_rule(first, "missing-space-after-comma"))
    assert fixed == "It was a apple, more better than the rest."
    second = polish_text(fixed)
    assert _by_rule(second, "double-comparative")
    assert _by_rule(second, "double-comparative")[0]["replacement"] == "better"


def test_polish_suggestions_never_overlap_and_spans_match_quotes():
    messy = (
        "The the  dog  sat,, on teh mat . i said  \"hello  and (left."
    )
    suggestions = polish_text(messy)
    spans = sorted((s["offset"], s["offset"] + s["length"]) for s in suggestions)
    for (_a_start, a_end), (b_start, _b_end) in zip(spans, spans[1:], strict=False):
        assert a_end <= b_start, f"overlapping spans in {messy!r}"
    for s in suggestions:
        assert messy[s["offset"]:s["offset"] + s["length"]] == s["quote"]


def test_apply_span_mismatch_is_skipped_not_applied():
    suggestions = polish_text(PLANTED)
    repeated = dict(_by_rule(suggestions, "repeated-word")[0])
    repeated["quote"] = "The cat"  # stale quote: the text moved on
    new_text, applied, skipped = apply_polish_fixes(PLANTED, [repeated])
    assert new_text == PLANTED
    assert applied == []
    assert len(skipped) == 1
    assert "changed since the check" in skipped[0]["reason"]
    # An offset outside the text is skipped the same way.
    out_of_range = dict(_by_rule(suggestions, "repeated-word")[0], offset=9999)
    new_text, applied, skipped = apply_polish_fixes(PLANTED, [out_of_range])
    assert new_text == PLANTED
    assert skipped and "outside the text" in skipped[0]["reason"]


def test_apply_overlapping_decisions_keep_one_and_skip_the_other():
    text = "word  next"
    suggestions = polish_text(text)
    assert len(suggestions) == 1  # double-space only
    dup = dict(suggestions[0])
    new_text, applied, skipped = apply_polish_fixes(text, [suggestions[0], dup])
    assert new_text == "word next"
    assert len(applied) == 1
    assert len(skipped) == 1
    assert "overlaps" in skipped[0]["reason"]


def test_polish_empty_text_and_engine_identity():
    assert polish_text("") == []
    assert apply_polish_fixes("", []) == ("", [], [])
    assert LANGUAGE == "en"
    assert ENGINE == "sangam-local-rules v1"
    assert "Subject-verb agreement." in NOT_CHECKED
    assert "Factual accuracy" in NOT_CHECKED[4]


# ---------------------------------------------------------------------------
# Test-app helpers (same shape as tests/test_p3_6_writing_studio.py)
# ---------------------------------------------------------------------------


def _setup_db(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/p320.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())


def _api_client(tmp_path, monkeypatch):
    from backend.main import create_app
    from fastapi.testclient import TestClient

    _setup_db(tmp_path, monkeypatch)
    return TestClient(create_app())


def _auth_headers(client):
    creds = {"username": "p320_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


# ---------------------------------------------------------------------------
# (b) HTTP: check + apply
# ---------------------------------------------------------------------------


def test_http_polish_returns_suggestions_and_honest_scope(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    r = client.post("/api/writing/polish", json={"text": PLANTED}, headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["language"] == "en"
    assert body["engine"] == "sangam-local-rules v1"
    assert "not Harper's full grammar coverage" in body["engine_note"]
    assert body["counts"] == {"fix": 5, "review": 0, "total": 5}
    assert _rules(body["suggestions"]) == [
        "repeated-word",
        "common-typo",
        "a-an-agreement",
        "double-comparative",
        "space-before-punctuation",
    ]
    assert body["not_checked"] == NOT_CHECKED
    assert "opt-in" in body["opt_in"].lower() or "only runs when" in body["opt_in"]


def test_http_polish_clean_text_zero_suggestions(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    r = client.post("/api/writing/polish", json={"text": CLEAN}, headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["suggestions"] == []
    assert body["counts"] == {"fix": 0, "review": 0, "total": 0}


def test_http_polish_apply_accept_one_reject_one(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    check = client.post("/api/writing/polish", json={"text": PLANTED}, headers=headers)
    assert check.status_code == 200, check.text
    suggestions = check.json()["suggestions"]
    repeated = _by_rule(suggestions, "repeated-word")
    assert len(repeated) == 1
    # Accept only the repeated-word fix; the typo is rejected (not sent).
    r = client.post(
        "/api/writing/polish/apply",
        json={"text": PLANTED, "accepted": repeated},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["text"] == PLANTED_ACCEPT_ONE
    assert body["applied_count"] == 1
    assert body["skipped"] == []
    assert "Teh" in body["text"]  # rejected suggestion left untouched
    assert "a apple" in body["text"]  # other suggestions left untouched


def test_http_polish_apply_span_mismatch_skipped(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    stale = {
        "rule": "repeated-word", "offset": 0, "length": 7,
        "quote": "The cat", "replacement": "The",
    }
    r = client.post(
        "/api/writing/polish/apply",
        json={"text": PLANTED, "accepted": [stale]},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["text"] == PLANTED
    assert body["applied_count"] == 0
    assert len(body["skipped"]) == 1


def test_http_polish_requires_auth(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    r = client.post("/api/writing/polish", json={"text": PLANTED})
    assert r.status_code == 401, r.text
    r = client.post("/api/writing/polish/apply", json={"text": PLANTED, "accepted": []})
    assert r.status_code == 401, r.text
