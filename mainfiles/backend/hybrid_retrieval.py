"""
hybrid_retrieval.py — Phase 2 (all-in-one plan): hybrid retrieval.

Problem it fixes
----------------
Document RAG was vector-only (``rag.retrieve_relevant_chunks``): a query
using an exact term that the embedding model paraphrases away could miss
the one chunk that literally contains it, and results carried no
provenance beyond a filename.

What this module does (pure functions, no Chroma dependency, so the
scoring is unit-testable without an embedding model):

1. BM25 keyword scoring over a candidate set (standard BM25, k1=1.5,
   b=0.75, corpus IDF from the candidates themselves).
2. Reciprocal Rank Fusion (RRF, k=60) of the vector ranking and the
   keyword ranking — a candidate found by both ranks above one found
   by either alone.
3. Deterministic reranking of the fused set: a normalised blend of
   vector similarity (1 / (1 + L2 distance)) and BM25, so the final
   order is explainable from the two signals, not a black box.

Honest limits
-------------
This is a *deterministic* reranker, not a neural cross-encoder: it
cannot judge semantic relevance beyond the embedding distance and
term overlap it is given. A cross-encoder reranker is a later Phase 2
item, gated on a local model being available; it must not be claimed
from this module.

Candidate shape (in and out)
-----------------------------
Input candidates are dicts with at least ``text`` and an ``id`` (or
``file_id`` + ``chunk_index``). ``vector_score`` is a Chroma L2
distance (lower = closer) or ``None`` for keyword-only candidates.
Output candidates carry ``score`` (fused, higher = better),
``vector_score``, ``keyword_score``, ``source`` (``vector`` /
``keyword`` / ``both``), and a ``citation`` dict with ``file_id``,
``filename``, ``chunk_index`` and a 200-char ``excerpt``.
"""

from __future__ import annotations

import math
import re
import unicodedata
from typing import Any

# Small English stopword set: dropping these keeps BM25 from rewarding
# "the / is / of" matches. Deliberately short — domain terms are never
# stopwords here.
_STOPWORDS = frozenset({
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
    "of", "to", "in", "on", "at", "for", "with", "by", "and", "or",
    "what", "how", "why", "when", "where", "which", "who", "do",
    "does", "did", "can", "could", "should", "would", "it", "its",
    "this", "that", "these", "those", "i", "you", "we", "they",
})

# P21-EXTRACT: Unicode word tokens (underscore still separates, so
# snake_case splits as before). ASCII-only tokenisation made every
# accented or non-Latin term invisible to BM25/coverage: "café"
# tokenised to "caf" and Devanagari/CJK text to nothing at all.
# Continuation marks (vowel signs, accents, ZWJ) belong to the token:
# a bare [^\W_] split Devanagari words at every vowel sign.
_TOKEN_RE = re.compile(
    r"[^\W_](?:[^\W_]|\u200c|\u200d|[\u0300-\u036f\u0591-\u05c7"
    r"\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0900-\u0d7f"
    r"\u0e31-\u0e3a\u0e47-\u0e4e\u1ab0-\u1aff\u1dc0-\u1dff"
    r"\u20d0-\u20ff\ufe20-\ufe2f])*",
    re.UNICODE)

BM25_K1 = 1.5
BM25_B = 0.75
RRF_K = 60
RERANK_VECTOR_WEIGHT = 0.6
RERANK_KEYWORD_WEIGHT = 0.4

# D-STAB4-3: keyword-pool prefilter bound. At most this many distinct
# non-stopword query terms are turned into `$contains` clauses (three
# case variants each, so at most 3 * this many clauses). Queries with
# more content terms are vanishingly rare in chat; the first N terms
# still prefilter, and the vector side covers the rest.
KEYWORD_PREFILTER_MAX_TERMS = 32


def _case_variants(term: str) -> list[str]:
    """Case variants of one lowercased query term for `$contains`.

    ChromaDB 1.5.9 sets ``PRAGMA case_sensitive_like = ON``, so
    ``where_document $contains`` is a case-SENSITIVE substring match
    while BM25 tokenizes case-insensitively. The three variants cover
    the casings real text uses — lowercase, sentence-initial
    Capitalised, UPPER/acronym — but a mixed-case token (``iPhone``,
    ``GitHub``) matches none of them: see ``keyword_where_document``.
    """
    return sorted({term, term.capitalize(), term.upper()})


# P22-RAG-EXTRACT: one-accent variants for the keyword prefilter.
# BM25 folds Latin diacritics ("cafe" scores "café"), but the
# $contains prefilter is an exact substring match, so a chunk whose
# only occurrence is accented was never prefetched when some other
# chunk matched the folded form literally (the empty-pool fallback
# only rescues the all-accented case). Variants with one accented
# letter cover café/naïve/façade-style words.
#
# P23-RAG-EXTRACT: two-accent words (résumé for "resume") and
# mixed-case words (GitHub/iPhone for a lowercase query) are covered
# by a fragment clause instead of enumerating accent combinations:
# a window of the term holding at most one accentable letter, with
# that letter's accented forms enumerated. However many accents the
# document's occurrence carries outside the window, and whatever
# casing its first letter uses (the window avoids position 0 when
# it can), one enumerated window form is a substring of it. The
# fragment is at least 3 chars so it stays distinctive in the
# bounded pool; a term with no such window (naive: every 3-window
# holds two accentable letters) relies on the one-accent variants,
# which cover its realistic single-accent form (naïve).
# P24-EXTRACT-RAG: å/æ/ø/œ/ł/đ/ð/ħ/ŋ/ŧ/ı join the variants —
# _fold_token maps them to plain letters, so the prefilter must be
# able to spell the document form ("soren" -> "søren") or the
# chunk is never prefetched for BM25 to score.
_ACCENT_VARIANTS = {
    "a": "áàâäåæ", "e": "éèêë", "i": "íìîïı", "o": "óòôöøœ",
    "u": "úùûü", "y": "ýÿ", "n": "ñŋ", "c": "ç",
    "l": "ł", "d": "đð", "h": "ħ", "t": "ŧ",
}
_FRAGMENT_ACCENTABLE = frozenset("aeiouync")
_PREFILTER_MAX_CLAUSES = 320
_PREFILTER_ACCENT_TERMS = 8


def _accent_variants(term: str) -> list[str]:
    out: list[str] = []
    for i, ch in enumerate(term):
        for accented in _ACCENT_VARIANTS.get(ch, ""):
            out.append(term[:i] + accented + term[i + 1:])
    return out


def _fragment_variants(term: str) -> list[str]:
    """Substring clauses covering multi-accent / mixed-case forms.

    Only for Latin terms with at least two accentable letters (the
    ones whose document form can differ from every case variant in
    more than one place). Returns the plain window plus its
    one-accent forms, lower and UPPER (plus Capitalised when the
    window starts the term, where sentence case changes it).
    """
    # P24: fragment windows count only the classic accentable
    # letters; the P24 fold letters (ł/đ/ħ/ŧ/ŋ/ı) are single-letter
    # substitutions that do not stack with accents, and counting
    # them left "github" (i+t+h+u) with no fragment window at all,
    # losing the P23 camelCase cover. Their forms are still
    # enumerated below via _ACCENT_VARIANTS.
    if sum(ch in _FRAGMENT_ACCENTABLE for ch in term) < 2:
        return []
    if not all(ord(ch) < 0x250 for ch in term):
        return []
    # Prefer a window past the first letter (capitalisation cannot
    # break it), then the longest, then the fewest accentable
    # letters, then the latest start.
    windows = [
        ((start > 0, length,
          -sum(ch in _FRAGMENT_ACCENTABLE
               for ch in term[start:start + length]),
          start), start, term[start:start + length])
        for length in range(3, len(term) + 1)
        for start in range(len(term) - length + 1)
        if sum(ch in _FRAGMENT_ACCENTABLE
               for ch in term[start:start + length]) <= 1
    ]
    if not windows:
        return []
    _, start, window = max(windows)
    forms = [window]
    for i, ch in enumerate(window):
        for accented in _ACCENT_VARIANTS.get(ch, ""):
            forms.append(window[:i] + accented + window[i + 1:])
    out: list[str] = []
    for form in forms:
        out.append(form)
        out.append(form.upper())
        if start == 0:
            out.append(form.capitalize())
    # P23: one interior capital in the plain window covers
    # camelCase occurrences (GitHub contains "tHub", iPhone
    # contains "Pho") that no lower/upper form matches. Accented
    # forms skip this — a window that is both accented and
    # camel-cased is not a realistic spelling.
    for i, ch in enumerate(window):
        if ch.isalpha():
            out.append(window[:i] + ch.upper() + window[i + 1:])
    return out


def keyword_where_document(query: str) -> dict[str, object] | None:
    """A ``where_document`` clause matching docs BM25 could score > 0.

    Returns ``None`` when the query has no non-stopword terms (BM25
    would score every candidate 0, so the keyword side contributes
    nothing and the caller should skip the pool fetch entirely).
    Otherwise an ``$or`` of ``$contains`` over the case variants of
    each term (see ``_case_variants``), the raw query tokens as
    typed, fragment clauses and one-accent variants of the first
    few terms (P22/P23-RAG-EXTRACT; clause count capped).

    The clause is a SUPERSET filter for the BM25>0 set modulo the
    documented gaps: a term with no fragment window whose document
    form carries two accents (``náïvé`` for "naive"), or a
    mixed-case form whose interior casing also differs, can still
    be missed by the keyword side. The vector side is
    case/accent-insensitive (embedding), so such a document is
    still found semantically unless it is also outside the vector
    pool; and callers fall back to the unfiltered pool when the
    prefilter matches nothing at all.
    """
    terms = list(dict.fromkeys(tokenize(query)))[:KEYWORD_PREFILTER_MAX_TERMS]
    if not terms:
        return None
    variants: list[str] = []
    seen: set[str] = set()

    def add(variant: str) -> None:
        if variant not in seen and len(variants) < _PREFILTER_MAX_CLAUSES:
            seen.add(variant)
            variants.append(variant)

    for term in terms:
        for variant in _case_variants(term):
            add(variant)
    # Raw query tokens keep their accents ("résumé" typed with
    # accents prefetches the accented chunk BM25 will score) and
    # their exact casing (P23: "GitHub"/"iPhone" as typed — the
    # case variants of the folded form match neither).
    term_set = set(terms)
    for raw in _TOKEN_RE.findall(query):
        if _fold_token(raw) in term_set:
            add(raw)
            for variant in _case_variants(raw.casefold()):
                add(variant)
    # Fragment clauses before one-accent enumeration, so the cap
    # cannot starve a later term's multi-accent cover.
    for term in terms[:_PREFILTER_ACCENT_TERMS]:
        for variant in _fragment_variants(term):
            add(variant)
    for term in terms[:_PREFILTER_ACCENT_TERMS]:
        for variant in _accent_variants(term):
            for cased in _case_variants(variant):
                add(cased)
    ors = [{"$contains": variant} for variant in variants]
    if len(ors) == 1:
        return ors[0]
    return {"$or": ors}


_FOLD_TRANSLATE = str.maketrans({
    "ø": "o", "æ": "ae", "œ": "oe", "ł": "l", "đ": "d", "ð": "d",
    "þ": "th", "ħ": "h", "ŋ": "n", "ı": "i", "ŧ": "t", "ƒ": "f",
})


def _fold_token(token: str) -> str:
    """Case-fold one token; strip Latin diacritics so "cafe" finds
    "café" (and vice versa). Non-Latin scripts are left untouched —
    their combining marks are meaning, not decoration."""
    # P23-RAG-EXTRACT: NFC first, so a decomposed accent
    # (e + combining acute, as some filesystems/editors store it)
    # composes to the Latin letter the fold below understands
    # instead of failing the range check and staying unfolded.
    folded = unicodedata.normalize("NFC", token.casefold())
    if all(ord(ch) < 0x250 for ch in folded):
        folded = "".join(
            ch for ch in unicodedata.normalize("NFKD", folded)
            if not unicodedata.combining(ch))
        # P24-EXTRACT-RAG: letters NFKD does not decompose — ø, æ,
        # œ, ł, đ, ð, þ, ħ, ŋ, ı, ŧ — stayed unfolded, so "soren"
        # never matched "Søren" and "aether" never matched "æther"
        # in BM25, coverage or citation quotes.
        folded = folded.translate(_FOLD_TRANSLATE)
    return folded


# P24-EXTRACT-RAG: scripts written without spaces (Han, kana,
# Hangul compounds) tokenised as one giant token, so a query phrase
# never equalled any document token and BM25 scored every CJK
# document 0 — keyword search simply did not exist for that text.
# Such runs emit character bigrams (the usual dictionary-free
# segmentation) plus unigrams, bigrams first so the $contains
# prefilter spends its clause budget on the distinctive forms.
_CJK_RE = re.compile(
    "[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff"
    "\uac00-\ud7af]")


def _expand_token(token: str) -> list[str]:
    if not _CJK_RE.search(token):
        return [token]
    out: list[str] = []
    run: list[str] = []

    def flush() -> None:
        if not run:
            return
        if all(_CJK_RE.match(ch) for ch in run):
            out.extend("".join(run[i:i + 2])
                       for i in range(len(run) - 1))
            out.extend(run)
        else:
            out.append("".join(run))
        run.clear()

    for ch in token:
        if run and bool(_CJK_RE.match(ch)) != bool(_CJK_RE.match(run[0])):
            flush()
        run.append(ch)
    flush()
    return out


def tokenize(text: str) -> list[str]:
    """Case-folded Unicode word tokens, stopwords removed."""
    if not text:
        return []
    tokens: list[str] = []
    for raw in _TOKEN_RE.findall(text):
        folded = _fold_token(raw)
        if folded:
            tokens.extend(_expand_token(folded))
    return [t for t in tokens if t and t not in _STOPWORDS]


# Abbreviations whose period does not end a sentence (P21-EXTRACT).
_SENTENCE_ABBREVS = frozenset({
    "dr", "mr", "mrs", "ms", "prof", "sr", "jr", "st", "vs", "etc",
    "approx", "fig", "no", "vol", "pp", "ed", "al", "jan", "feb",
    "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov",
    "dec", "e.g", "i.e", "u.s", "u.k", "d.c",
})
_SENTENCE_END_RE = re.compile(r"[.!?]+[\"')\]]*\s+")


def split_sentences(text: str) -> list[str]:
    """Sentences of *text*, abbreviation-aware.

    A naive ``(?<=[.!?])\\s+`` split turns "Dr. Smith" and
    "Washington D.C. He" into fragments, which then chunk and quote
    as if they were sentences. A period after a known abbreviation,
    a single-letter initial, or a dotted acronym does not split.
    """
    text = (text or "").strip()
    if not text:
        return []
    sentences, start = [], 0
    for match in _SENTENCE_END_RE.finditer(text):
        # P24-EXTRACT-RAG: only the last word before the boundary
        # is consulted; slicing from `start` made abbreviation-
        # dense text ("Dr. Dr. Dr. ..." — start never advances)
        # quadratic: 80k chars took ~16 s in chunking/quotes.
        before = text[max(start, match.start() - 64):match.start()]
        word = before.rsplit(None, 1)[-1].strip("\"'([{") if before.split() else ""
        lowered = word.casefold().rstrip(".")
        if match.group(0).startswith(".") and (
                lowered in _SENTENCE_ABBREVS
                or (len(word) == 1 and word.isalpha())
                or re.fullmatch(r"(?:[A-Za-z]\.)+", word)):
            continue
        sentences.append(text[start:match.end()].strip())
        start = match.end()
    tail = text[start:].strip()
    if tail:
        sentences.append(tail)
    return [s for s in sentences if s]


def query_term_coverage(query: str, text: str) -> float:
    """Fraction of the query's distinct content terms present in *text*.

    OPT-4 (D-OPT4-5): the keyword-overlap floor for a "strong" grade.
    The hybrid score's keyword component is BM25 max-normalised per
    call, so ANY single-term match scores ``kw_norm = 1.0`` and maxes
    the 0.4 keyword component — a query sharing one generic term with
    an unrelated document ("zebra-striped quantum widgets" vs teal
    widgets: only "widgets" matches) still clears the "strong" bar.
    Coverage asks the stricter question: how much of the query does
    the top evidence actually cover? Terms are the same ``tokenize``
    content terms BM25 uses. A query with no content terms
    (stopwords-only) has nothing to evidence: returns 1.0 so the
    caller grades it by score alone (the floor is skipped, not
    failed). An empty text covers 0.0.
    """
    terms = set(tokenize(query))
    if not terms:
        return 1.0
    if not text:
        return 0.0
    present = set(tokenize(text))
    return len(terms & present) / len(terms)


# OPT-4 (D-OPT4-5): "strong" requires the top evidence to cover a
# STRICT majority of the query's content terms. Measured on the H2
# fixture (probe-grade.py): zebra 0.25, zebra/purple widgets,
# photosynthesis carbon, foxes in winter 0.50 -> weak; teal widgets
# revenue 0.67, teal widgets / photosynthesis / red foxes 1.00 ->
# strong. >= 0.5 was rejected: it leaves "purple widgets" grading
# strong on a teal-widgets document (the exact H2 miscalibration).
GRADE_MIN_COVERAGE = 0.5


def bm25_scores(
    query: str,
    documents: list[str],
    tokenized: list[list[str] | None] | None = None,
) -> list[float]:
    """Standard BM25 scores, one per document, in input order.

    IDF is computed from the candidate corpus itself (``log(1 +
    (N - df + 0.5) / (df + 0.5))``), so scores are comparable within a
    retrieval call but not across calls — which is all reranking needs.

    P4-G3: ``tokenized`` optionally supplies pre-tokenized documents
    (aligned with ``documents``; a None entry is tokenized here) so a
    caller scoring the same pool through several signals tokenizes
    each document once. Scores are identical either way.
    """
    query_terms = tokenize(query)
    if not query_terms or not documents:
        return [0.0] * len(documents)
    if tokenized is None:
        tokenized = [tokenize(d) for d in documents]
    else:
        tokenized = [
            toks if toks is not None else tokenize(d)
            for toks, d in zip(tokenized, documents, strict=True)
        ]
    n = len(documents)
    doc_lens = [len(t) for t in tokenized]
    avg_len = sum(doc_lens) / n if n else 0.0
    # P12-PERF: only query terms are ever scored, so df/tf count only
    # those instead of the full vocabulary of every document. The
    # counts (and therefore the scores) are identical; measured ~2x
    # faster at pool sizes 500-2,000 on realistic-vocabulary text.
    wanted = set(query_terms)
    df: dict[str, int] = dict.fromkeys(wanted, 0)
    tfs: list[dict[str, int]] = []
    for toks in tokenized:
        tf: dict[str, int] = {}
        for t in toks:
            if t in wanted:
                tf[t] = tf.get(t, 0) + 1
        for term in tf:
            df[term] += 1
        tfs.append(tf)
    idf = {term: math.log(1.0 + (n - df[term] + 0.5) / (df[term] + 0.5))
           for term in wanted}
    scores: list[float] = []
    for tf, doc_len in zip(tfs, doc_lens):
        norm = 1.0 - BM25_B + BM25_B * (doc_len / avg_len) if avg_len else 1.0
        total = 0.0
        for term in dict.fromkeys(query_terms):
            f = tf.get(term)
            if not f:
                continue
            total += idf[term] * (f * (BM25_K1 + 1.0)) / (f + BM25_K1 * norm)
        scores.append(total)
    return scores


def _candidate_key(c: dict[str, Any]) -> str:
    if c.get("id"):
        return str(c["id"])
    return f"{c.get('file_id', '')}:{c.get('chunk_index', '')}"


def rrf_fuse(
    vector_ranked: list[dict[str, Any]],
    keyword_ranked: list[dict[str, Any]],
    k: int = RRF_K,
) -> list[dict[str, Any]]:
    """Reciprocal Rank Fusion of two rankings.

    Each candidate gets ``sum(1 / (k + rank))`` over the rankings it
    appears in (rank is 1-based). The merged candidate keeps the
    ``vector_score``/``keyword_score`` of whichever ranking supplied
    it, and ``source`` records whether it came from one or both.
    """
    fused: dict[str, dict[str, Any]] = {}
    for ranked, source in ((vector_ranked, "vector"), (keyword_ranked, "keyword")):
        seen: set[str] = set()
        for rank, cand in enumerate(ranked, start=1):
            key = _candidate_key(cand)
            if key in seen:
                # P21-EXTRACT: the same chunk listed twice in one
                # ranking (pool overlap) must not earn RRF twice.
                continue
            seen.add(key)
            entry = fused.setdefault(key, dict(cand))
            entry["score"] = entry.get("score", 0.0) + 1.0 / (k + rank)
            prev = entry.get("source")
            entry["source"] = source if prev is None or prev == source else "both"
    out = sorted(fused.values(), key=lambda c: c["score"], reverse=True)
    return out


def rerank(
    query: str,
    candidates: list[dict[str, Any]],
    tokenized: list[list[str] | None] | None = None,
    citations: bool = True,
) -> list[dict[str, Any]]:
    """Rerank fused candidates by a vector + BM25 blend.

    ``vector_score`` is an L2 distance, converted to a similarity
    (``1 / (1 + distance)``) which is already bounded in (0, 1], so it
    is used raw — min-max normalising it would turn any small distance
    gap into a full 0-to-1 gap and let the vector side always win.
    BM25 is unbounded, so it is normalised by the max BM25 in the set.
    The blend is 0.6 vector / 0.4 keyword: semantic closeness leads,
    exact-term evidence breaks ties and rescues literal matches.
    Returns candidates in final order, each with ``score`` (the
    blend), ``keyword_score`` and a ``citation``.
    """
    if not candidates:
        return []
    texts = [c.get("text", "") for c in candidates]
    kw = bm25_scores(query, texts, tokenized=tokenized)
    vec_sim = [
        (1.0 / (1.0 + c["vector_score"]))
        if isinstance(c.get("vector_score"), (int, float)) else None
        for c in candidates
    ]
    kw_max = max(kw) if kw else 0.0
    kw_n = [(s / kw_max) if kw_max > 0 else 0.0 for s in kw]
    vec_n = [s if s is not None else 0.0 for s in vec_sim]
    out = []
    for cand, kw_s, vec_s, kw_norm, vec_norm in zip(
        candidates, kw, vec_sim, kw_n, vec_n
    ):
        merged = dict(cand)
        merged["keyword_score"] = kw_s
        merged["vector_score"] = vec_s
        merged["score"] = (
            RERANK_VECTOR_WEIGHT * vec_norm + RERANK_KEYWORD_WEIGHT * kw_norm
        )
        # P4-G3: memory recall reads only the blend score; building a
        # citation dict (excerpt slice) for every fused candidate is
        # wasted work there. RAG keeps citations (the default).
        if citations:
            merged["citation"] = make_citation(merged, query=query)
        out.append(merged)
    out.sort(key=lambda c: c["score"], reverse=True)
    return out


def _folded_term_hits(query: str, text: str) -> list[int]:
    """Origin offsets of query terms in *text*, accent-folded.

    P23-RAG-EXTRACT: search the folded text (accents stripped the
    way BM25 folds them), mapping each folded char back to its
    origin, so "resume" finds "résumé" (composed or decomposed).
    """
    folded_chars: list[str] = []
    origins: list[int] = []
    for i, ch in enumerate(text):
        if "\u0300" <= ch <= "\u036f":
            continue  # decomposed Latin accent; its base letter folded
        for folded_ch in _fold_token(ch):
            folded_chars.append(folded_ch)
            origins.append(i)
    folded = "".join(folded_chars)
    hits = []
    for term in tokenize(query):
        at = folded.find(term)
        if at >= 0:
            hits.append(origins[at])
    return hits


def best_quote(query: str, text: str) -> str:
    """Verbatim sentence of *text* covering the most query terms.

    P8-MEM-1 quote-backed citations: the quote is always an exact
    substring of the chunk (never paraphrased); ties keep the first
    sentence; no coverage falls back to the first sentence.
    P21-EXTRACT: abbreviation-aware sentences, and a sentence longer
    than the quote cap is windowed around the evidence term instead
    of truncated to its first 500 chars (which could cut the very
    words the citation is meant to prove).
    """
    sentences = split_sentences(text or "")
    if not sentences:
        return (text or "")[:200]
    best, best_cov = sentences[0], -1.0
    for sentence in sentences:
        cov = query_term_coverage(query, sentence) if query else 0.0
        if cov > best_cov:
            best, best_cov = sentence, cov
    if len(best) <= 500:
        return best
    hits = _folded_term_hits(query, best)
    if not hits:
        return best[:500]
    centre = min(hits)
    start = max(0, centre - 200)
    if start:
        space = best.find(" ", start, centre)
        if space >= 0:
            start = space + 1
    end = min(len(best), start + 500)
    if end < len(best):
        space = best.rfind(" ", centre, end)
        if space > centre:
            end = space
    return best[start:end]


def make_citation(candidate: dict[str, Any],
                  query: str = "") -> dict[str, Any]:
    """Provenance for one retrieved chunk: what to cite, where it came from."""
    text = candidate.get("text", "") or ""
    return {
        "file_id": candidate.get("file_id", ""),
        "filename": candidate.get("filename", ""),
        "chunk_index": candidate.get("chunk_index"),
        "excerpt": text[:200],
        "quote": best_quote(query, text),
        "section_title": candidate.get("section_title") or "",
        "char_start": candidate.get("char_start", -1),
        "char_end": candidate.get("char_end", -1),
        "source": candidate.get("source", "vector"),
    }


def hybrid_rank(  # noqa: PLR0913, PLR0917 — pipeline signature; new args are keyword-only in practice
    query: str,
    vector_candidates: list[dict[str, Any]],
    keyword_candidates: list[dict[str, Any]],
    top_k: int = 5,
    tokenized_by_key: dict[str, list[str]] | None = None,
    citations: bool = True,
) -> list[dict[str, Any]]:
    """Full pipeline: fuse the two rankings, rerank, take top_k.

    ``vector_candidates`` must be in vector-rank order and carry
    ``vector_score`` (L2 distance); ``keyword_candidates`` are the
    same chunk pool (their order is ignored — BM25 is recomputed).
    Candidates missing from one side are still eligible via the other.
    """
    if top_k <= 0 or not query:
        return []
    # Keyword side: rank by BM25, keeping only candidates with a
    # non-zero score, so zero-match chunks do not dilute the fusion.
    kw_tokenized = (
        [tokenized_by_key.get(_candidate_key(c)) for c in keyword_candidates]
        if tokenized_by_key is not None else None
    )
    kw_scores = bm25_scores(
        query, [c.get("text", "") for c in keyword_candidates],
        tokenized=kw_tokenized)
    kw_ranked = [
        c for c, s in sorted(
            zip(keyword_candidates, kw_scores), key=lambda p: p[1], reverse=True
        ) if s > 0
    ]
    fused = rrf_fuse(vector_candidates, kw_ranked)
    fused_tokenized = (
        [tokenized_by_key.get(_candidate_key(c)) for c in fused]
        if tokenized_by_key is not None else None
    )
    return rerank(
        query, fused, tokenized=fused_tokenized, citations=citations)[:top_k]
