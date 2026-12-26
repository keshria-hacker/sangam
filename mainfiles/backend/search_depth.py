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
