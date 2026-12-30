"""preferences.py — Phase 7 P7-11b: settings/theme/chat perfection helpers.

Ideas adapted from the reference checklist (ideas only, Sangam-native
code; credit in THIRD_PARTY_NOTICES.md). Pure helpers, no I/O:

- system-model title/tags: parse a model reply, deterministic heuristic
  fallback (labelled by source at the route, never passed off as model).
- ghost Tab completion: heuristic continuation fallback + sanitising a
  model completion so it only ever *extends* the draft.
- retrieval tuning: resolve the user's tuning settings into bounded
  values and score preview documents with the same BM25-weight /
  relevance-threshold semantics the panel exposes.
- profile / quick-actions validation shared by the routes.
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter

MAX_TITLE = 80
MAX_TAGS = 6
MAX_GHOST = 240

_STOP = frozenset(
    "the a an and or of to in for on with is are was were be been i you "
    "me my we our it this that how what why when where can could should "
    "would do does did please help write make give tell explain".split())


# ------------------------------------------------------------- title/tags
def heuristic_title(first_user: str) -> str:
    text = " ".join((first_user or "").split())
    text = re.sub(r"^(please|hi|hello|hey)[,!\s]+", "", text, flags=re.I)
    if not text:
        return "New chat"
    # First sentence, capped at a word boundary.
    sentence = re.split(r"[.!?\n]", text)[0].strip() or text
    if len(sentence) > MAX_TITLE:
        sentence = sentence[:MAX_TITLE].rsplit(" ", 1)[0].rstrip(",;:") + "…"
    return sentence[0].upper() + sentence[1:]


def heuristic_tags(text: str, *, limit: int = MAX_TAGS) -> list[str]:
    words = [w for w in re.findall(r"[a-z][a-z0-9-]{2,}", (text or "").lower())
             if w not in _STOP]
    counts = Counter(words)
    # Frequency first, then first-seen order for determinism.
    seen: dict[str, int] = {}
    for i, w in enumerate(words):
        seen.setdefault(w, i)
    ranked = sorted(counts, key=lambda w: (-counts[w], seen[w]))
    return ranked[:limit]


def parse_title_tags(text: str) -> tuple[str | None, list[str]]:
    """Parse a system-model reply: JSON {title,tags} preferred, else
    ``Title:``/``Tags:`` lines. Bounded + sanitised either way."""
    raw = (text or "").strip()
    title: str | None = None
    tags: list[str] = []
    start, end = raw.find("{"), raw.rfind("}")
    if 0 <= start < end:
        try:
            parsed = json.loads(raw[start:end + 1])
        except (ValueError, RecursionError):
            parsed = None
        if isinstance(parsed, dict):
            if isinstance(parsed.get("title"), str):
                title = parsed["title"]
            if isinstance(parsed.get("tags"), list):
                tags = [str(t) for t in parsed["tags"]]
    if title is None:
        for line in raw.splitlines():
            m = re.match(r"\s*title\s*:\s*(.+)", line, re.I)
            if m:
                title = m.group(1)
            m = re.match(r"\s*tags?\s*:\s*(.+)", line, re.I)
            if m:
                tags = re.split(r"[,;]", m.group(1))
    if title:
        title = " ".join(title.split()).strip("\"'")[:MAX_TITLE].strip() or None
        # A model (or mock) echoing the prompt template must not rename
        # the chat to the placeholder (P7-19 surfaces milestone).
        if title and title.lower().startswith("short specific title"):
            title = None
    clean: list[str] = []
    for tag in tags:
        tag = re.sub(r"[^a-z0-9\- ]", "", str(tag).strip().lower()).strip()
        tag = "-".join(tag.split())[:32]
        if tag and tag not in clean:
            clean.append(tag)
    return title, clean[:MAX_TAGS]


# ------------------------------------------------------------ ghost text
_GHOST_PHRASES = (
    ("explain ", "this step by step with a concrete example"),
    ("write ", "a short draft I can edit"),
    ("summarise ", "this in three bullet points"),
    ("summarize ", "this in three bullet points"),
    ("how do i ", "do this step by step?"),
    ("how to ", "do this step by step"),
    ("what is ", "the difference, with an example?"),
    ("compare ", "these options: pros, cons and a recommendation"),
    ("give me ", "a concrete example"),
    ("list ", "the key points as bullets"),
    ("translate ", "this into Hindi"),
    ("fix ", "this and explain what was wrong"),
    ("review ", "this and list the top issues first"),
)


def heuristic_ghost(draft: str) -> str:
    """Deterministic continuation for common prompt openers. Returns ''
    when nothing sensible extends the draft — no ghost is better than a
    wrong ghost."""
    text = draft or ""
    if len(text.strip()) < 4 or text.rstrip().endswith((".", "?", "!")):
        return ""
    lower = text.lower()
    for opener, continuation in _GHOST_PHRASES:
        idx = lower.rfind(opener)
        if idx >= 0 and len(text) - idx <= len(opener) + 24:
            # Only complete when the opener is near the end (the user is
            # still writing that clause).
            tail = text[idx + len(opener):]
            if tail and not continuation.lower().startswith(tail.strip().lower()):
                # They typed a subject already; finish the clause shape.
                if tail.endswith(" "):
                    return "step by step" if "explain" in opener else ""
                return ""
            return continuation[len(tail.strip()):].lstrip() if tail.strip() else continuation
    if text.endswith(" and "):
        return "why it matters"
    if text.endswith(" with "):
        return "a concrete example"
    return ""


def sanitize_ghost(draft: str, completion: str) -> str:
    """A model completion may only extend the draft: strip any echoed
    prefix, cut at the first blank line, bound the length."""
    text = (completion or "").strip("\n")
    if not text.strip():
        return ""
    if draft and text.startswith(draft):
        text = text[len(draft):]
    text = text.split("\n\n")[0].replace("\n", " ")
    text = text[:MAX_GHOST].rstrip()
    # Never suggest sending-altering content: no leading command tokens.
    if text.lstrip().startswith(("/", "@", "#", "$")):
        return ""
    return text


# --------------------------------------------------------- retrieval tune
RETRIEVAL_DEFAULTS = {
    "retrievalTopK": 5,
    "retrievalRerankerTopK": 3,
    "retrievalRelevanceThreshold": 0.0,
    "retrievalBm25Weight": 0.5,
    "retrievalFullTextThreshold": 2000,
    "retrievalHybrid": True,
    "chunkSize": 1200,
    "chunkOverlap": 200,
}
_BOUNDS = {
    "retrievalTopK": (1, 50), "retrievalRerankerTopK": (1, 50),
    "retrievalRelevanceThreshold": (0.0, 1.0),
    "retrievalBm25Weight": (0.0, 1.0),
    "retrievalFullTextThreshold": (0, 100000),
    "chunkSize": (200, 8000), "chunkOverlap": (0, 2000),
}


def resolve_retrieval_tuning(settings: dict | None) -> dict:
    """Bounded tuning values from the settings blob; junk falls back to
    defaults, overlap never reaches chunk size."""
    blob = settings if isinstance(settings, dict) else {}
    out: dict = {}
    for key, default in RETRIEVAL_DEFAULTS.items():
        value = blob.get(key, default)
        if isinstance(default, bool):
            out[key] = value if isinstance(value, bool) else default
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            value = default
        lo, hi = _BOUNDS[key]
        value = max(lo, min(hi, value))
        out[key] = int(value) if isinstance(default, int) else round(float(value), 3)
    if out["chunkOverlap"] >= out["chunkSize"]:
        out["chunkOverlap"] = max(0, out["chunkSize"] // 4)
    if out["retrievalRerankerTopK"] > out["retrievalTopK"]:
        out["retrievalRerankerTopK"] = out["retrievalTopK"]
    return out


def _terms(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(t) > 1]


def preview_retrieval(query: str, documents: list[dict], tuning: dict) -> list[dict]:
    """Score preview documents: BM25-ish term score blended by
    ``retrievalBm25Weight`` with query-term coverage (the vector-side
    stand-in for the preview), filtered by the relevance threshold and
    cut to reranker TopK. Documents at/under the full-text threshold
    are marked full-text (sent whole instead of chunked)."""
    q_terms = _terms(query)
    if not q_terms or not documents:
        return []
    docs_terms = [_terms(str(d.get("text") or "")) for d in documents]
    avg_len = sum(len(t) for t in docs_terms) / max(1, len(docs_terms)) or 1
    df = Counter()
    for terms in docs_terms:
        df.update(set(terms))
    n = len(documents)
    weight = tuning["retrievalBm25Weight"] if tuning["retrievalHybrid"] else 0.0
    scored = []
    for doc, terms in zip(documents, docs_terms, strict=True):
        counts = Counter(terms)
        bm25 = 0.0
        for term in set(q_terms):
            if term not in counts:
                continue
            idf = math.log(1 + (n - df[term] + 0.5) / (df[term] + 0.5))
            tf = counts[term]
            bm25 += idf * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * len(terms) / avg_len))
        coverage = len(set(q_terms) & set(terms)) / len(set(q_terms))
        bm25_norm = bm25 / (bm25 + 1.0) if bm25 else 0.0
        score = round(weight * bm25_norm + (1 - weight) * coverage, 4)
        if score < tuning["retrievalRelevanceThreshold"]:
            continue
        text = str(doc.get("text") or "")
        scored.append({
            "id": str(doc.get("id") or "")[:64],
            "title": str(doc.get("title") or "")[:200],
            "score": score,
            "coverage": round(coverage, 3),
            "mode": "full-text" if 0 < len(text) <= tuning["retrievalFullTextThreshold"]
                    else "chunks",
        })
    scored.sort(key=lambda d: (-d["score"], d["title"]))
    return scored[:tuning["retrievalTopK"]][:tuning["retrievalRerankerTopK"]] \
        if tuning["retrievalHybrid"] else scored[:tuning["retrievalTopK"]]


# ------------------------------------------------- profile / quick actions
def clean_profile(payload: dict) -> dict:
    """Bounded profile fields; avatar is a short emoji/initials string
    (no image upload into the settings blob — size + honesty)."""
    def _s(key: str, cap: int) -> str:
        value = payload.get(key)
        return " ".join(str(value).split())[:cap] if isinstance(value, str) else ""
    return {
        "displayName": _s("displayName", 80),
        "profileBio": _s("profileBio", 500),
        "profileAvatar": _s("profileAvatar", 8),
    }


def parse_quick_actions(raw: str | None) -> list[dict]:
    """Custom floating quick actions: [{id,label,prompt}] with
    {{CONTENT}} substitution at use time. Invalid entries dropped."""
    try:
        parsed = json.loads(raw or "[]")
    except (ValueError, RecursionError):
        return []
    if not isinstance(parsed, list):
        return []
    out = []
    for item in parsed[:12]:
        if not isinstance(item, dict):
            continue
        label = " ".join(str(item.get("label") or "").split())[:40]
        prompt = str(item.get("prompt") or "")[:1000]
        if not label or not prompt.strip():
            continue
        action_id = re.sub(r"[^a-z0-9-]", "", str(item.get("id") or label).lower())[:40]
        out.append({"id": action_id or "action", "label": label, "prompt": prompt})
    return out


def parse_pinned_models(raw: str | None) -> list[str]:
    try:
        parsed = json.loads(raw or "[]")
    except (ValueError, RecursionError):
        return []
    if not isinstance(parsed, list):
        return []
    out: list[str] = []
    for item in parsed:
        model = str(item).strip()[:200]
        if model and model not in out:
            out.append(model)
    return out[:24]
