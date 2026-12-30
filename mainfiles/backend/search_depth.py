"""
backend/search_depth.py — Find depth (P8-MISC-1, C28 iwe row).

Verified gap: /knowledge/search was substring-only, documents by
filename only. This module adds the pure scoring/filter helpers:
- fuzzy score: subsequence + difflib ratio, so "knwldg" finds
  "knowledge" but exact/substring always outranks fuzzy.
- frontmatter parse for markdown notes/documents (type/title/
  created/source/tags) with field filters.
- graph-edge filter: ids linked to a node in the knowledge graph.
Full-text document search itself is a route concern (extracted_text
icontains, owner-scoped); scoring/filtering here is pure and tested.
"""
from __future__ import annotations

import re


def split_search(term: str) -> list[str]:
    """RJ-F: the words a search requires, one rule for every surface.

    A quoted search is one exact phrase; otherwise every word must
    match somewhere (the FIX8-CHAT rule chats already had). Documents,
    memories and notes used to require the whole typed string as one
    substring, so "cat budget" found the chat but not the document
    holding both words, and a quoted phrase found nothing at all
    outside chats (the quote characters themselves were searched).
    FIX9-CHAT: the word cap is generous (32) and '""' stays literal.
    """
    stripped = (term or "").strip()
    if len(stripped) >= 2 and stripped[0] == stripped[-1] == '"' \
            and stripped[1:-1].strip():
        return [stripped[1:-1]]
    return [w for w in stripped.split() if w][:32] or (
        [stripped] if stripped else [])


def _subsequence(needle: str, haystack: str) -> bool:
    it = iter(haystack)
    return all(ch in it for ch in needle)


def fuzzy_score(label: str, query: str) -> float:
    """0..1 fuzzy match quality. Exact=1, prefix/substring high,
    subsequence/difflib lower. Empty query scores 0."""
    text = (label or "").strip().lower()
    needle = (query or "").strip().lower()
    if not needle or not text:
        return 0.0
    if text == needle:
        return 1.0
    if text.startswith(needle):
        return 0.95
    if needle in text:
        return 0.9
    # Token-level: any word fuzzy-matching counts, best wins.
    # RJ-F: difflib imports here, not at module top — split_search
    # sits on the cold knowledge-search path and must not pay for
    # fuzzy scoring nobody asked for.
    import difflib

    best = difflib.SequenceMatcher(None, needle, text).ratio()
    for word in re.split(r"[^a-z0-9]+", text):
        if word:
            best = max(best, difflib.SequenceMatcher(
                None, needle, word).ratio())
    if _subsequence(needle.replace(" ", ""), text.replace(" ", "")):
        best = max(best, 0.6)
    return round(best, 4)


def fuzzy_matches(label: str, query: str, threshold: float = 0.55) -> bool:
    return fuzzy_score(label, query) >= threshold


def parse_frontmatter(text: str) -> tuple[dict, str]:
    """YAML-ish frontmatter (key: value lines) -> (fields, body).
    Tags may be [a, b] or comma-separated; returned as a list."""
    body = text or ""
    if not body.startswith("---"):
        return {}, body
    end = body.find("\n---", 3)
    if end == -1:
        return {}, body
    fields: dict = {}
    for line in body[3:end].strip().splitlines():
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        key, value = key.strip().lower(), value.strip()
        if key == "tags":
            raw = value.strip("[]")
            fields[key] = [t.strip().strip("'\"") for t in raw.split(",")
                           if t.strip()]
        elif key:
            fields[key] = value.strip("'\"")
    return fields, body[end + 4:].lstrip("\n")


def frontmatter_matches(fields: dict, *, note_type: str = "",
                        tag: str = "", source: str = "") -> bool:
    """All given filters must match (case-insensitive)."""
    if note_type and str(fields.get("type", "")).lower() != note_type.lower():
        return False
    if tag:
        tags = fields.get("tags") or []
        if tag.lower() not in [str(t).lower() for t in tags]:
            return False
    if source and source.lower() not in str(fields.get("source", "")).lower():
        return False
    return True


def linked_ids(graph: dict, node_id: str) -> set[str]:
    """Node ids with a graph edge to/from node_id (either direction).
    Accepts bare ids too: 'chat:abc' matches node 'abc' forms by
    suffix, so callers can pass a chat/document/memory id directly."""
    if not node_id:
        return set()
    targets = {node_id}
    for node in graph.get("nodes") or []:
        nid = str(node.get("id") or "")
        if nid == node_id or nid.endswith(f":{node_id}"):
            targets.add(nid)
    out: set[str] = set()
    for edge in graph.get("edges") or []:
        src, dst = str(edge.get("from") or ""), str(edge.get("to") or "")
        if src in targets and dst not in targets:
            out.add(dst)
            out.add(dst.rsplit(":", 1)[-1])
        if dst in targets and src not in targets:
            out.add(src)
            out.add(src.rsplit(":", 1)[-1])
    return out


def match_snippet(text_value: str | None, terms: list[str],
                  width: int = 140) -> str | None:
    """One-line window of *text_value* around the first matched term.

    G2: search results that matched only in body text showed just a
    title/filename, so the person could not tell why the result was
    there. Returns None when no term occurs in the text (a
    title/filename-only match needs no explanation). Whitespace is
    collapsed; ellipses mark a window cut from a longer text.

    RJ-F: locate the term in the raw text first and flatten only a
    window around it. Flattening the whole text first cost ~200 ms
    per megabyte (regex over the full extracted text of every result
    on the page — a seeded knowledge search over 20 big documents
    took ~3.9 s, almost all of it here). The window is wide enough
    that the visible snippet is the same one the old shape produced;
    a phrase term still matches across newlines (whitespace in the
    term matches any whitespace run, as the flattened search did).
    """
    if not text_value or not terms:
        return None
    raw = str(text_value)
    # casefold+find locates far cheaper than an IGNORECASE regex
    # scan over a megabyte; a phrase term that only matches across
    # a whitespace run falls back to the regex for that term. A
    # casefold length change (ß -> ss) can shift the position by a
    # character or two — the window below is ±2048, so the visible
    # snippet is unaffected.
    lowered_raw = raw.casefold()
    best: tuple[int, int] | None = None
    for term in terms:
        if not term:
            continue
        at = lowered_raw.find(term.casefold())
        span = len(term)
        if at < 0 and any(ch.isspace() for ch in term):
            pattern = re.escape(term).replace(r"\ ", r"\s+")
            match = re.search(pattern, raw, re.IGNORECASE)
            if match:
                at, span = match.start(), match.end() - match.start()
        if at >= 0 and (best is None or at < best[0]):
            best = (at, span)
    if best is None:
        return None
    at, span = best
    slice_start = max(0, at - 2048)
    slice_end = min(len(raw), at + span + 2048)
    flat = re.sub(r"\s+", " ", raw[slice_start:slice_end]).strip()
    lowered = flat.casefold()
    found: tuple[int, int] | None = None
    for term in terms:
        pos = lowered.find(" ".join(term.split()).casefold())
        if pos >= 0 and (found is None or pos < found[0]):
            found = (pos, len(" ".join(term.split())))
    if found is None:
        return None
    at, span = found
    start = max(0, at - max(0, (width - span) // 2))
    end = min(len(flat), start + width)
    start = max(0, end - width)
    window = flat[start:end].strip()
    if start > 0 or slice_start > 0:
        window = "…" + window
    if end < len(flat) or slice_end < len(raw):
        window += "…"
    return window or None
