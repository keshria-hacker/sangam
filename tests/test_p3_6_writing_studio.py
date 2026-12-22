"""P3-6 tests: Writing Studio — purge, citations, tone rewrite, comment rewrite.

Covers the pure mechanisms in ``backend.writing_tools`` and the four
``/api/writing/*`` endpoints, including the comment-rewriter's
code-identity guard: a deliberately corrupted rewrite must be refused
with a 422 (non-vacuity — the check is proven to fail, not just to
pass), and the 503 path when no model is configured.
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.writing_tools import (  # noqa: E402
    build_bibtex,
    build_citation_key,
    code_unchanged,
    purge_invisible_characters,
    strip_comments,
    validate_citation,
)

# ---------------------------------------------------------------------------
# (a) Invisible-character purge
# ---------------------------------------------------------------------------

# One of every planted class: ZWSP, ZWNJ, ZWJ, word joiner, BOM, LRM, RLM.
PLANTED = "a\u200bb\u200cc\u200dd\u2060e\ufefff\u200eg\u200fh"


def test_purge_removes_exactly_the_planted_chars():
    cleaned, removed = purge_invisible_characters(PLANTED)
    assert cleaned == "abcdefgh"
    assert removed == 7


def test_purge_clean_text_is_a_noop():
    text = "Plain text, with punctuation! And a — dash."
    cleaned, removed = purge_invisible_characters(text)
    assert cleaned == text
    assert removed == 0


def test_purge_empty_text():
    assert purge_invisible_characters("") == ("", 0)


def test_purge_keeps_visible_unicode():
    # Accents, emoji and CJK are not format characters: they survive.
    text = "café ☕ 日本語"
    cleaned, removed = purge_invisible_characters(text)
    assert cleaned == text
    assert removed == 0


# ---------------------------------------------------------------------------
# (b) Citation generation
# ---------------------------------------------------------------------------


def test_citation_key_format():
    assert (
        build_citation_key("Neural Approaches to Writing", ["Jane Doe", "John Smith"], 2024)
        == "doe2024neural"
    )
    # Leading article skipped; "Doe, Jane" form handled.
    assert build_citation_key("The Art of Code", ["Doe, Jane"], 2020) == "doe2020art"


def test_citation_bibtex_shape():
    bibtex, key = build_bibtex(
        "Neural Approaches to Writing",
        ["Jane Doe", "John Smith"],
        2024,
        venue="Journal of Writing",
        entry_type="article",
    )
    assert key == "doe2024neural"
    assert bibtex.startswith("@article{doe2024neural,")
    assert "author = {Jane Doe and John Smith}," in bibtex
    assert "title = {Neural Approaches to Writing}," in bibtex
    assert "year = {2024}," in bibtex
    assert "journal = {Journal of Writing}," in bibtex
    assert bibtex.rstrip().endswith("}")


def test_citation_venue_field_follows_type():
    bibtex, _ = build_bibtex(
        "Proc Paper", ["A. U. Thor"], 2023, venue="Proc. of the Conf.", entry_type="inproceedings"
    )
    assert "booktitle = {Proc. of the Conf.}," in bibtex
    assert "journal" not in bibtex
    bibtex, _ = build_bibtex(
        "My Thesis", ["A. U. Thor"], 2022, venue="State University", entry_type="thesis"
    )
    assert "school = {State University}," in bibtex
    bibtex, _ = build_bibtex("A Book", ["A. U. Thor"], 2021, entry_type="book")
    assert "publisher" not in bibtex  # no venue given: no venue line


def test_citation_validation_lists_missing_fields():
    problems = validate_citation("", [], None, "article")
    assert "title is required" in problems
    assert "at least one author is required" in problems
    assert "year is required" in problems
    assert validate_citation("T", ["A"], 2024, "article") == []
    assert any("type must be" in p for p in validate_citation("T", ["A"], 2024, "webpage"))
    assert any("year must be" in p for p in validate_citation("T", ["A"], 99, "article"))
    with pytest.raises(ValueError, match="title is required"):
        build_bibtex("", ["A"], 2024)


# ---------------------------------------------------------------------------
# (c) Comment stripping / code-identity verification
# ---------------------------------------------------------------------------

PY_ORIGINAL = '''"""Module doc."""

# a comment
def greet(name):
    """Say hello."""
    return f"Hello {name}"  # inline note
'''

PY_REWRITTEN = '''"""Rewritten module doc."""

# rewritten comment
def greet(name):
    """Rewritten greeting."""
    return f"Hello {name}"  # rewritten inline
'''

JS_ORIGINAL = """const x = 1; // note
/* block */
function f() { return x; }
"""

JS_REWRITTEN = """const x = 1; // rewritten
/* new block */
function f() { return x; }
"""


def test_code_unchanged_python_comments_only():
    assert code_unchanged(PY_ORIGINAL, PY_REWRITTEN, "python") is True
    assert strip_comments(PY_ORIGINAL, "python") == strip_comments(PY_REWRITTEN, "python")


def test_code_unchanged_python_logic_change_detected():
    corrupted = PY_REWRITTEN.replace('return f"Hello {name}"', 'return f"Hi {name}"')
    assert code_unchanged(PY_ORIGINAL, corrupted, "python") is False


def test_code_unchanged_python_indent_change_detected():
    corrupted = PY_REWRITTEN.replace("    return", "        return")
    assert code_unchanged(PY_ORIGINAL, corrupted, "python") is False


def test_code_unchanged_javascript():
    assert code_unchanged(JS_ORIGINAL, JS_REWRITTEN, "javascript") is True
    corrupted = JS_REWRITTEN.replace("return x;", "return x + 1;")
    assert code_unchanged(JS_ORIGINAL, corrupted, "javascript") is False


def test_strip_comments_keeps_strings_intact():
    # A // inside a string literal is not a comment.
    code = 'const u = "http://example.test"; // note\n'
    assert "http://example.test" in strip_comments(code, "javascript")
    assert "// note" not in strip_comments(code, "javascript")
    code = 'u = "http://example.test"  # note\n'
    assert "http://example.test" in strip_comments(code, "python")


def test_code_unchanged_multiline_docstring():
    original = 'def f():\n    """line one\n    line two"""\n    return 1\n'
    rewritten = 'def f():\n    """rewritten, much longer\n    docstring here"""\n    return 1\n'
    assert code_unchanged(original, rewritten, "python") is True


# ---------------------------------------------------------------------------
# Test-app helpers (same shape as tests/test_p3_3_run_guardrails.py)
# ---------------------------------------------------------------------------


def _setup_db(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/p36-test.db")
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
    creds = {"username": "p36_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


# ---------------------------------------------------------------------------
# (d) HTTP: purge + citation
# ---------------------------------------------------------------------------


def test_http_purge_counts_planted_chars(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    r = client.post("/api/writing/purge-invisible", json={"text": PLANTED}, headers=headers)
    assert r.status_code == 200, r.text
    assert r.json() == {
        "cleaned_text": "abcdefgh",
        "removed_count": 7,
        "original_length": len(PLANTED),
        "cleaned_length": 8,
    }


def test_http_purge_clean_text_noop(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    r = client.post("/api/writing/purge-invisible", json={"text": "clean"}, headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["removed_count"] == 0
    assert r.json()["cleaned_text"] == "clean"


def test_http_citation_ok(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    r = client.post(
        "/api/writing/citation",
        json={
            "title": "Neural Approaches to Writing",
            "authors": ["Jane Doe", "John Smith"],
            "year": 2024,
            "venue": "Journal of Writing",
            "type": "article",
        },
        headers=headers,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["key"] == "doe2024neural"
    assert body["bibtex"].startswith("@article{doe2024neural,")
    assert "author = {Jane Doe and John Smith}," in body["bibtex"]


def test_http_citation_missing_fields_is_400(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    r = client.post(
        "/api/writing/citation", json={"authors": [], "type": "article"}, headers=headers
    )
    assert r.status_code == 400, r.text
    assert "title is required" in r.json()["detail"]
    assert "author is required" in r.json()["detail"]
    assert "year is required" in r.json()["detail"]
    r = client.post(
        "/api/writing/citation",
        json={"title": "T", "authors": ["A"], "year": 2024, "type": "webpage"},
        headers=headers,
    )
    assert r.status_code == 400, r.text
    assert "type must be" in r.json()["detail"]


def test_http_writing_requires_auth(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    r = client.post("/api/writing/purge-invisible", json={"text": "x"})
    assert r.status_code in (401, 403), r.text


# ---------------------------------------------------------------------------
# (e) HTTP: rewrite + comment rewrite via the LLM seam
# ---------------------------------------------------------------------------


def _patch_complete_text(monkeypatch, reply_fn):
    """Patch the documented seam: ``extract_llm.complete_text``.

    ``reply_fn(messages)`` returns the canned model text. The route
    calls the seam as ``extract_llm.complete_text(db, messages,
    max_tokens=..., user_id=...)``.
    """
    from backend.memory import extract_llm

    async def _fake(db, messages, max_tokens=2000, user_id=None):
        return reply_fn(messages)

    monkeypatch.setattr(extract_llm, "complete_text", _fake)


def _const_reply(text):
    """A reply function that ignores the prompt and returns ``text``."""

    def _reply(messages):
        return text

    return _reply


@pytest.mark.parametrize("tone", ["concise", "explanatory", "formal", "friendly"])
def test_http_rewrite_returns_mock_text_for_each_preset(tmp_path, monkeypatch, tone):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)

    def reply(messages):
        user_text = messages[-1]["content"]
        assert tone in user_text  # the preset reaches the prompt
        return f"[{tone}] rewritten passage"

    _patch_complete_text(monkeypatch, reply)
    r = client.post(
        "/api/writing/rewrite",
        json={"text": "Some passage to rewrite.", "tone": tone},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    assert r.json() == {"rewritten_text": f"[{tone}] rewritten passage", "tone": tone}


def test_http_rewrite_bad_tone_and_empty_text(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    _patch_complete_text(monkeypatch, _const_reply("x"))
    r = client.post(
        "/api/writing/rewrite", json={"text": "hello", "tone": "shakespearean"}, headers=headers
    )
    assert r.status_code == 400, r.text
    r = client.post(
        "/api/writing/rewrite", json={"text": "   ", "tone": "concise"}, headers=headers
    )
    assert r.status_code == 400, r.text


def test_http_rewrite_no_model_is_503(tmp_path, monkeypatch):
    """No model configured: complete_text returns None -> honest 503."""
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    _patch_complete_text(monkeypatch, _const_reply(None))
    r = client.post(
        "/api/writing/rewrite", json={"text": "hello", "tone": "concise"}, headers=headers
    )
    assert r.status_code == 503, r.text
    assert "No model" in r.json()["detail"]


def test_http_rewrite_comments_ok(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    _patch_complete_text(monkeypatch, _const_reply(PY_REWRITTEN))
    r = client.post(
        "/api/writing/rewrite-comments",
        json={"code": PY_ORIGINAL, "persona": "explanatory", "language": "python"},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["code"] == PY_REWRITTEN
    assert body["code_verified_unchanged"] is True
    assert body["persona"] == "explanatory"


def test_http_rewrite_comments_corrupted_is_422(tmp_path, monkeypatch):
    """Non-vacuity: the guard MUST refuse a rewrite that changed code."""
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    corrupted = PY_REWRITTEN.replace('return f"Hello {name}"', 'return f"Hi {name}"')
    _patch_complete_text(monkeypatch, _const_reply(corrupted))
    r = client.post(
        "/api/writing/rewrite-comments",
        json={"code": PY_ORIGINAL, "persona": "concise", "language": "python"},
        headers=headers,
    )
    assert r.status_code == 422, r.text
    assert "changed code outside the comments" in r.json()["detail"]


def test_http_rewrite_comments_empty_reply_is_422(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    _patch_complete_text(monkeypatch, _const_reply("  \n  "))
    r = client.post(
        "/api/writing/rewrite-comments",
        json={"code": PY_ORIGINAL, "persona": "concise", "language": "python"},
        headers=headers,
    )
    assert r.status_code == 422, r.text


def test_http_rewrite_with_real_mock_provider(tmp_path, monkeypatch):
    """End to end through the real mock provider (no seam patch).

    ``SANGAM_MOCK_PROVIDER=1`` + ``TEST_MODE=1`` registers
    ``mock::smoke-test`` as the default model, so ``complete_text``
    runs the real ``llm.stream_completion`` path.
    """
    monkeypatch.setenv("SANGAM_MOCK_PROVIDER", "1")
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    r = client.post(
        "/api/writing/rewrite",
        json={"text": "Rewrite me, please.", "tone": "formal"},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    assert r.json()["rewritten_text"].startswith("Smoke test reply.")
    assert r.json()["tone"] == "formal"
