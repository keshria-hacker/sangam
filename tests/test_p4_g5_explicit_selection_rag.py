"""P4-G5: explicit user selection is intent in corrective RAG.

Chunks from files the user attached or picked for the question are
never withheld by the P3-75 corrective grade (a generic question over
a picked file grades weak on query-term coverage yet must still
ground the answer, with the grade reported honestly). Ambient /
automatic retrieval — sources the system chose — keeps the grade and
the insufficient-evidence refusal exactly as before, including
ambient chunks sharing a pool with explicit ones.
"""
from backend import rag

GENERIC = "What do the documents say about savanna animals?"


def _chunk(file_id, text, score=0.9):
    return {"text": text, "filename": f"{file_id}.txt",
            "file_id": file_id, "score": score}


PICKED = _chunk("picked", "Zebras have stripes and graze at dawn.")
AMBIENT = _chunk("ambient", "Giraffes have long necks and eat leaves.")


def _hybrid(monkeypatch, *rounds):
    """Fake hybrid retrieval returning each round's chunks in order
    (the last round repeats), recording the queries it was given."""
    calls = []

    def fake(query, file_ids, top_k=5):
        calls.append(query)
        return list(rounds[min(len(calls) - 1, len(rounds) - 1)])

    monkeypatch.setattr(rag, "retrieve_hybrid_chunks", fake)
    return calls


def test_explicit_weak_chunk_is_not_withheld(monkeypatch):
    _hybrid(monkeypatch, [PICKED])
    out = rag.retrieve_corrective_chunks(
        GENERIC, ["picked"], explicit_file_ids={"picked"})
    assert out["grade"] == "weak"  # grade stays honest
    assert out["answered"] is True
    assert out["explicit"] is True
    assert [c["file_id"] for c in out["chunks"]] == ["picked"]


def test_ambient_weak_chunk_still_refused(monkeypatch):
    _hybrid(monkeypatch, [PICKED])
    out = rag.retrieve_corrective_chunks(GENERIC, ["picked"])
    assert out["grade"] == "weak"
    assert out["answered"] is False
    assert out["explicit"] is False


def test_mixed_pool_weak_keeps_only_explicit(monkeypatch):
    _hybrid(monkeypatch, [PICKED, AMBIENT])
    out = rag.retrieve_corrective_chunks(
        GENERIC, ["picked", "ambient"], explicit_file_ids={"picked"})
    assert out["answered"] is True
    assert [c["file_id"] for c in out["chunks"]] == ["picked"]


def test_explicit_set_without_explicit_chunks_still_refused(monkeypatch):
    _hybrid(monkeypatch, [AMBIENT])
    out = rag.retrieve_corrective_chunks(
        GENERIC, ["picked", "ambient"], explicit_file_ids={"picked"})
    assert out["answered"] is False
    assert out["explicit"] is False


def test_explicit_low_score_chunk_is_not_withheld(monkeypatch):
    _hybrid(monkeypatch, [_chunk("picked", "Zebras graze.", score=0.1)])
    out = rag.retrieve_corrective_chunks(
        GENERIC, ["picked"], explicit_file_ids=["picked"])
    assert out["grade"] == "weak"
    assert out["answered"] is True
    assert [c["file_id"] for c in out["chunks"]] == ["picked"]


def test_weak_retry_does_not_trade_picked_for_ambient(monkeypatch):
    # Retry scores higher but is still weak and ambient-only: the
    # user's picked chunk must survive.
    retry = [_chunk("ambient", "Savanna animals graze.", score=0.95)]
    _hybrid(monkeypatch, [PICKED], retry)
    out = rag.retrieve_corrective_chunks(
        GENERIC, ["picked", "ambient"], explicit_file_ids={"picked"})
    assert out["retried"] is True
    assert out["answered"] is True
    assert [c["file_id"] for c in out["chunks"]] == ["picked"]


def test_strong_retry_is_adopted_with_ambient(monkeypatch):
    strong = [_chunk("ambient",
                     "The documents say savanna animals graze at dawn.")]
    _hybrid(monkeypatch, [PICKED], strong)
    out = rag.retrieve_corrective_chunks(
        GENERIC, ["picked", "ambient"], explicit_file_ids={"picked"})
    assert out["grade"] == "strong"
    assert out["answered"] is True
    assert [c["file_id"] for c in out["chunks"]] == ["ambient"]


def test_strong_ambient_unchanged(monkeypatch):
    strong = [_chunk("ambient",
                     "The documents say savanna animals graze at dawn.")]
    _hybrid(monkeypatch, strong)
    out = rag.retrieve_corrective_chunks(GENERIC, ["ambient"])
    assert out["grade"] == "strong"
    assert out["answered"] is True
    assert out["explicit"] is False
    assert [c["file_id"] for c in out["chunks"]] == ["ambient"]


def test_vector_fallback_explicit_weak_not_withheld(monkeypatch):
    _hybrid(monkeypatch, [])
    monkeypatch.setattr(rag, "retrieve_relevant_chunks",
                        lambda _q, _f, **_kw: [dict(PICKED)])
    out = rag.retrieve_corrective_chunks(
        GENERIC, ["picked"], explicit_file_ids={"picked"})
    assert out["grade"] == "weak"
    assert out["answered"] is True
    assert [c["file_id"] for c in out["chunks"]] == ["picked"]


def test_vector_fallback_ambient_weak_still_refused(monkeypatch):
    _hybrid(monkeypatch, [])
    monkeypatch.setattr(rag, "retrieve_relevant_chunks",
                        lambda _q, _f, **_kw: [dict(PICKED)])
    out = rag.retrieve_corrective_chunks(GENERIC, ["picked"])
    assert out["grade"] == "weak"
    assert out["answered"] is False
