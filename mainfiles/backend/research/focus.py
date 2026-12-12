"""research/focus.py — P8-RESEARCH-1 (C14): source focus, clarifying
questions, double-check, adaptive stop, own-history suggestions.

All deterministic and honest: focus shapes queries (it is not a new
index), clarifying questions never block, double-check abstains as
"unsupported" rather than inventing support, adaptive stop is an
advisory sufficiency signal with a stated formula.
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

FOCUSES = ("web", "discussions", "academic", "news", "docs")

# Query hints per focus. These bias ordinary web search; they do not
# turn it into a scholarly/social index, and the UI says so.
_FOCUS_HINTS: dict[str, dict] = {
    "web": {"suffix": "", "domains": [], "label": "All web",
            "note": "Ordinary web search, no bias."},
    "discussions": {
        "suffix": " discussion forum thread experience",
        "domains": ["reddit.com", "news.ycombinator.com", "stackoverflow.com",
                    "stackexchange.com", "quora.com"],
        "label": "Discussions",
        "note": "Biases toward forums and Q&A threads; still ordinary web search."},
    "academic": {
        "suffix": " study paper journal research",
        "domains": ["arxiv.org", "pubmed.ncbi.nlm.nih.gov", "nature.com",
                    "science.org", "scholar.google.com", "semanticscholar.org",
                    "doi.org", "ieee.org", "acm.org"],
        "label": "Academic",
        "note": "Biases toward scholarly sources; not a scholarly index."},
    "news": {
        "suffix": " news latest report",
        "domains": ["reuters.com", "apnews.com", "bbc.com", "theguardian.com",
                    "nytimes.com", "washingtonpost.com"],
        "label": "News",
        "note": "Biases toward news outlets and recency."},
    "docs": {
        "suffix": " documentation guide reference",
        "domains": ["docs.python.org", "developer.mozilla.org", "readthedocs.io",
                    "github.com"],
        "label": "Docs",
        "note": "Biases toward documentation and reference pages."},
}


def normalize_focus(focus: str | None) -> str:
    value = (focus or "web").strip().lower()
    if value not in FOCUSES:
        raise ValueError(f"focus must be one of {', '.join(FOCUSES)}")
    return value


def focus_info(focus: str | None) -> dict:
    key = normalize_focus(focus)
    return {"focus": key, **_FOCUS_HINTS[key]}


def shape_query(query: str, focus: str | None) -> str:
    """Append the focus hint to one planned query (web = unchanged)."""
    info = focus_info(focus)
    q = (query or "").strip()
    if not q or not info["suffix"]:
        return q
    return q + info["suffix"]


def shape_queries(queries: list[str], focus: str | None) -> list[str]:
    return [shape_query(q, focus) for q in queries or []]


def focus_rank_bonus(url: str, focus: str | None) -> float:
    """Small ranking bonus when a result is on a focus domain."""
    info = focus_info(focus)
    if not info["domains"]:
        return 0.0
    host = (urlparse(url or "").hostname or "").lower()
    return 0.15 if any(host == d or host.endswith("." + d)
                       for d in info["domains"]) else 0.0


# ------------------------------------------------------- clarifying questions

_TIME_WORDS = re.compile(
    r"\b(19|20)\d\d\b|\b(today|recent|latest|current|now|last year|"
    r"this year|historically|originally)\b", re.I)
_COMPARE = re.compile(r"\b(vs\.?|versus|compare|better|best|difference)\b", re.I)
_VAGUE = re.compile(r"\b(it|they|this|that|stuff|things?)\b", re.I)


def clarifying_questions(question: str) -> dict:
    """At most 3 plain questions when the ask is ambiguous.

    Deterministic signals only; ``ready`` is True when nothing is
    missing. Never blocks a run — the caller may search anyway.
    """
    q = (question or "").strip()
    questions: list[dict] = []
    if len(q.split()) < 4:
        questions.append({
            "key": "scope",
            "question": "What exactly do you want to know about this — "
                        "an overview, how it works, or a specific decision?"})
    if _COMPARE.search(q) and not re.search(r"\b(for|in|when|price|cost|speed|quality)\b", q, re.I):
        questions.append({
            "key": "criteria",
            "question": "Better by what measure — price, speed, quality, "
                        "or something else?"})
    if re.search(r"\b(best|latest|newest|current|price|cost|law|rule|version)\b", q, re.I) \
            and not _TIME_WORDS.search(q):
        questions.append({
            "key": "timeframe",
            "question": "As of when — the latest available, or a "
                        "particular year or period?"})
    if _VAGUE.search(q) and len(q.split()) < 8:
        questions.append({
            "key": "subject",
            "question": "Which specific thing do you mean? Naming it "
                        "makes the search much sharper."})
    questions = questions[:3]
    return {"ready": not questions, "questions": questions,
            "note": "Optional — you can run the research as-is."}


# ------------------------------------------------------------- double-check

_WORD = re.compile(r"[a-z0-9][a-z0-9\-']{2,}")
_STOP = {"the", "and", "for", "with", "that", "this", "from", "are",
         "was", "were", "has", "have", "not", "but", "its", "than",
         "then", "into", "over", "per", "via"}
_NEG = re.compile(r"\b(not|no|never|none|cannot|can't|doesn't|isn't|"
                  r"aren't|won't|without|fails?|refus\w*)\b", re.I)
_NUM = re.compile(r"\d+(?:\.\d+)?%?")


def _words(text: str) -> set[str]:
    return {w for w in _WORD.findall((text or "").lower()) if w not in _STOP}


def split_claims(text: str, limit: int = 20) -> list[dict]:
    """Sentence claims with char spans (for UI highlighting)."""
    claims = []
    for match in re.finditer(r"[^.!?\n]+[.!?]?", text or ""):
        sentence = match.group(0).strip()
        if len(sentence.split()) < 4:
            continue
        start = (text or "").find(sentence, match.start())
        claims.append({"text": sentence, "start": start,
                       "end": start + len(sentence)})
        if len(claims) >= limit:
            break
    return claims


def double_check(text: str, sources: list[dict]) -> dict:
    """Verdict per claim vs supplied sources/learnings.

    supported: a source shares >=3 content words (or >= half the
    claim's) with no negation/number conflict. contradicted: a
    strongly-overlapping source flips negation or a number.
    unsupported: everything else — an honest abstention, not proof
    the claim is wrong.
    """
    pool = []
    for src in sources or []:
        body = " ".join(str(src.get(k) or "") for k in
                        ("text", "snippet", "title"))
        if body.strip():
            pool.append({"id": src.get("source_id") or src.get("url") or "",
                         "url": src.get("url") or "", "body": body,
                         "words": _words(body)})
    results = []
    for claim in split_claims(text):
        cw = _words(claim["text"])
        best, best_overlap = None, 0
        for src in pool:
            overlap = len(cw & src["words"])
            if overlap > best_overlap:
                best, best_overlap = src, overlap
        verdict, reason = "unsupported", "No supplied source covers this claim."
        if best is not None and best_overlap >= 3:
            claim_nums = set(_NUM.findall(claim["text"]))
            src_nums = set(_NUM.findall(best["body"]))
            neg_flip = bool(_NEG.search(claim["text"])) != bool(_NEG.search(best["body"]))
            if claim_nums and src_nums and not (claim_nums & src_nums):
                verdict = "contradicted"
                reason = (f"Closest source gives different numbers "
                          f"({', '.join(sorted(src_nums)[:3])}) than the "
                          f"claim ({', '.join(sorted(claim_nums)[:3])}).")
            elif neg_flip and best_overlap >= max(4, len(cw) // 2):
                verdict = "contradicted"
                reason = "Closest source appears to negate this claim."
            else:
                verdict = "supported"
                reason = f"Covered by a supplied source ({best_overlap} shared terms)."
        results.append({**claim, "verdict": verdict, "reason": reason,
                        "source_id": best["id"] if best and verdict != "unsupported" else "",
                        "source_url": best["url"] if best and verdict != "unsupported" else ""})
    counts = {v: sum(1 for r in results if r["verdict"] == v)
              for v in ("supported", "contradicted", "unsupported")}
    return {"claims": results, "counts": counts,
            "note": "Deterministic check against the supplied sources only; "
                    "unsupported means not covered here, not false."}


# ------------------------------------------------------------ adaptive stop

def adaptive_stop(learnings: list[dict], sources: list[dict],
                  sub_questions: list[str] | None = None) -> dict:
    """Sufficiency signal: enough learned to stop searching?

    Formula (stated, not tuned magic): score = 0.4*min(domains/5,1)
    + 0.4*min(learnings/8,1) + 0.2*coverage, where coverage is the
    share of sub-questions with at least one learning mentioning a
    content word of the sub-question (1.0 when none given).
    ``enough`` at score >= 0.75. Advisory only.
    """
    domains = {(urlparse(s.get("url") or "").hostname or "").lower()
               for s in sources or []} - {""}
    n_learn = len(learnings or [])
    if sub_questions:
        covered = 0
        bodies = [_words(item.get("text") or "") for item in learnings or []]
        for sub in sub_questions:
            sw = _words(sub)
            if any(sw & body for body in bodies):
                covered += 1
        coverage = covered / len(sub_questions)
    else:
        coverage = 1.0
    score = round(0.4 * min(len(domains) / 5, 1)
                  + 0.4 * min(n_learn / 8, 1) + 0.2 * coverage, 3)
    return {"enough": score >= 0.75, "score": score,
            "distinct_domains": len(domains), "learnings": n_learn,
            "sub_question_coverage": round(coverage, 3),
            "formula": "0.4*min(domains/5,1)+0.4*min(learnings/8,1)"
                       "+0.2*coverage; enough at >=0.75",
            "note": "Advisory signal; it never truncates a run by itself."}


# --------------------------------------------------------------- suggestions

def rank_suggestions(prefix: str, candidates: list[str],
                     limit: int = 8) -> list[str]:
    """Own-history suggestions: prefix matches first, then substring,
    shortest first within each band; case-insensitive dedupe."""
    needle = (prefix or "").strip().lower()
    seen: set[str] = set()
    prefix_hits, substr_hits = [], []
    for cand in candidates or []:
        text = (cand or "").strip()
        low = text.lower()
        if not text or low in seen or low == needle:
            continue
        seen.add(low)
        if needle and low.startswith(needle):
            prefix_hits.append(text)
        elif not needle or needle in low:
            substr_hits.append(text)
    prefix_hits.sort(key=len)
    substr_hits.sort(key=len)
    return (prefix_hits + substr_hits)[:max(1, min(limit, 20))]
