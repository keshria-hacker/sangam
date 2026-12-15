"""
memory/fts_index.py — Phase 3 P3-67 (reference #30, patterns only):
the SQLite-FTS + local-keyword rungs of the three-mode recall ladder.

The writeup-search pattern from the source (semantic -> SQLite keyword
-> local fallback) is applied to Sangam's own memory recall: when the
Chroma semantic path serves nothing, recall falls through to an FTS5
index built over the scoped memory pool, and then to a plain local
keyword scan of the same pool. A mode that serves nothing falls
through to the next; a recall that serves nothing returns [] with
mode "none", never an invented hit.

The FTS index is a throwaway in-memory SQLite database rebuilt from
the pool whenever the pool's content fingerprint changes — the pool
itself lives in Chroma, this module never owns a second store. All
functions here are pure over their inputs (except the small
rebuild cache, which is keyed by fingerprint and therefore cannot
serve stale rows). FTS5 query terms are built from tokenised words
only, so user text can never inject FTS5 syntax.
"""
from __future__ import annotations

import hashlib
import sqlite3

# ---------------------------------------------------------------------------
# Pool fingerprint + rebuild cache
# ---------------------------------------------------------------------------

# (fingerprint, connection) — one cached in-memory FTS index. The key
# is a hash of the pool contents, so a changed pool can never be
# served by a stale index; a different pool just rebuilds.
_FTS_CACHE: dict[str, object] = {"fingerprint": None, "conn": None}


def pool_fingerprint(docs: list[tuple[str, str]]) -> str:
    """Stable hash of a pool's (id, text) pairs, order-independent."""
    digest = hashlib.sha256()
    for doc_id, text in sorted(docs, key=lambda pair: pair[0]):
        digest.update(str(doc_id).encode("utf-8", "replace"))
        digest.update(b"\x00")
        digest.update(str(text or "").encode("utf-8", "replace"))
        digest.update(b"\x00")
    return digest.hexdigest()


def _tokens(text: str) -> list[str]:
    from ..hybrid_retrieval import tokenize  # noqa: PLC0415, TID252 — lazy, cycle-free

    return tokenize(text or "")


def build_fts(docs: list[tuple[str, str]]) -> sqlite3.Connection:
    """Build a fresh in-memory FTS5 index over (id, text) pairs.

    P25-EXTRACT-RAG: the indexed content is the shared tokenizer's
    output, space-joined — accent-folded terms and spaceless-script
    cluster n-grams as individual FTS tokens. Indexing the raw text
    left unicode61 holding one giant Thai token that no word query
    could prefix-match, and accented terms unmatched by folded
    queries. The pool text itself is never altered; only this
    throwaway index sees the segmented form.
    """
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE VIRTUAL TABLE memory_fts USING fts5("
        "id UNINDEXED, content, tokenize='unicode61')"
    )
    conn.executemany(
        "INSERT INTO memory_fts (id, content) VALUES (?, ?)",
        [(doc_id, " ".join(_tokens(text or ""))) for doc_id, text in docs],
    )
    conn.commit()
    return conn


def _fts_query_terms(query: str) -> list[str]:
    """Tokenise a query into safe FTS5 prefix terms.

    P25-EXTRACT-RAG: the shared hybrid tokenizer, not [a-z0-9] runs
    — the ASCII-only version dropped every Thai/CJK/accented/
    Devanagari term, so this whole ladder served nothing for that
    text. Tokenizer output contains no quotes or FTS5 operator
    characters, so user text still can never inject FTS5 syntax
    (quotes are escaped again when the expression is built).
    One-character ASCII terms carry no signal and are dropped;
    one-character spaceless/CJK terms are whole syllables and stay.
    """
    terms = dict.fromkeys(_tokens(query or ""))
    return [t for t in terms if len(t) >= 2 or not t.isascii()]


def _fts_match_expression(query: str) -> str | None:
    """OR of prefix terms, or None when the query has no usable term."""
    terms = _fts_query_terms(query)
    if not terms:
        return None
    return " OR ".join(
        '"' + term.replace('"', '""') + '"*' for term in terms)


def fts_search(conn: sqlite3.Connection, query: str, limit: int = 10) -> list[str]:
    """Return matching doc ids, best-first (FTS5 rank order).

    An unusable query or an FTS error yields [] — the ladder treats
    it as "this mode served nothing" and falls through.
    """
    expression = _fts_match_expression(query)
    if expression is None or conn is None:
        return []
    try:
        rows = conn.execute(
            "SELECT id FROM memory_fts WHERE memory_fts MATCH ? "
            "ORDER BY rank LIMIT ?",
            (expression, max(1, int(limit))),
        ).fetchall()
    except sqlite3.Error:
        return []
    return [row[0] for row in rows]


def substring_coverage(query: str, text: str) -> float:
    """Fraction of the query's usable terms present as
    case-insensitive substrings of *text*.

    The keyword rung's base signal (D-P4-E2-1): the same hit count
    ``keyword_search`` orders by, as a fraction, so the fused scorer
    can rank substring hits BM25 cannot see (a term split across a
    token boundary). A query with no usable terms covers 0.0.
    """
    terms = _fts_query_terms(query)
    if not terms:
        return 0.0
    lowered = (text or "").lower()
    # P25-EXTRACT-RAG: a folded term ("cafe") is not a substring of
    # the accented text ("café"), and a spaceless n-gram is — count
    # either signal, so both scripts keep their coverage.
    present = set(_tokens(text or ""))
    hits = sum(1 for term in terms
               if term in lowered or term in present)
    return hits / len(terms)


def keyword_search(
    docs: list[tuple[str, str]], query: str, limit: int = 10
) -> list[str]:
    """Local keyword fallback: substring term coverage over the pool.

    Scores each doc by how many query terms appear as case-insensitive
    substrings of its text; ties break by id so the order is
    deterministic. This is the bottom rung: it needs no index and no
    service, and it is also what catches hits FTS tokenisation
    cannot express (a term split across a token boundary, e.g.
    "ello-orld" inside "hello-world").
    """
    terms = _fts_query_terms(query)
    if not terms or not docs:
        return []
    scored: list[tuple[float, str]] = []
    for doc_id, text in docs:
        coverage = substring_coverage(query, text)
        if coverage > 0:
            scored.append((coverage, doc_id))
    scored.sort(key=lambda pair: (-pair[0], pair[1]))
    return [doc_id for _, doc_id in scored[: max(1, int(limit))]]


def search_pool(
    docs: list[tuple[str, str]], query: str, limit: int = 10
) -> tuple[list[str], str]:
    """FTS over the pool, falling back to local keyword.

    Returns (ids, mode) where mode is "fts" or "keyword". The FTS
    index is rebuilt only when the pool fingerprint changed; an
    empty pool returns ([], "none") without touching SQLite.
    An FTS5 build failure (a SQLite without FTS5) degrades to the
    keyword rung instead of raising.
    """
    if not docs:
        return [], "none"
    fingerprint = pool_fingerprint(docs)
    conn = _FTS_CACHE.get("conn")
    if _FTS_CACHE.get("fingerprint") != fingerprint or conn is None:
        try:
            conn = build_fts(docs)
        except sqlite3.Error:
            conn = None
        _FTS_CACHE["fingerprint"] = fingerprint
        _FTS_CACHE["conn"] = conn
    if conn is not None:
        hits = fts_search(conn, query, limit=limit)
        if hits:
            return hits, "fts"
    hits = keyword_search(docs, query, limit=limit)
    return hits, ("keyword" if hits else "none")


# ---------------------------------------------------------------------------
# Ladder decision (pure)
# ---------------------------------------------------------------------------

RETRIEVAL_MODES = ("semantic", "fts", "keyword", "none")


def pick_ladder_mode(
    semantic: list, fts: list, keyword: list
) -> tuple[list, str]:
    """Pick the first non-empty rung: semantic -> fts -> keyword.

    Returns (records, mode); all three empty yields ([], "none").
    The caller supplies the per-rung candidate lists; this function
    only decides which one serves, so the decision itself is
    testable without Chroma, SQLite or a model.
    """
    if semantic:
        return list(semantic), "semantic"
    if fts:
        return list(fts), "fts"
    if keyword:
        return list(keyword), "keyword"
    return [], "none"
