"""Note graph (iwe's graph model, not its server).

Sangam's notebooks previously had regex-level wiki-links/backlinks
(O(notes) scan, one notebook, no rename propagation, dangling links
invisible). This module ports iwe's model in order:

  (a) link-index table, built on note write: [[WikiLink]],
      [[WikiLink|piped]], and Markdown links resolve via a title
      index; unresolved links are stored with target_note_id NULL so
      dangling links are visible, not silently dropped.
  (b) rename propagation: renaming a note rewrites [[Old Title]] in
      every linking doc (iwe's rename.rs algorithm) — no orphaned
      [[Old Title]].
  (c) header-tree + Extract-section: headers own blocks until the
      next equal/higher header (iwe's sections_builder rule).
  (d) graph-expansion retrieval: seeds expand along references /
      referenced_by with a token budget, periphery trimmed first.

Deliberately out of scope: iwe's LSP server (Sangam has no in-app
editor for it to attach to), Djot support, locale collation.

Storage: the ``note_link_index`` table lives in THIS module file,
following the lan_pairing pattern (importing this module registers
it on Base.metadata). The pure functions below operate on plain
dicts so they are testable without a database; the route layer
(parent wiring) persists rows via :func:`index_note_rows` and
applies rename :func:`rename_note_propagate` results.
"""
from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime



# P40-PERF: tables live in the light note_graph_models module (startup
# registration must not compile this module); re-exported
# identical so existing importers are unchanged.
from .note_graph_models import (  # noqa: F401,E402
    NoteLinkIndex,
)

__all__ = [
    "NoteLinkIndex", "parse_note_links", "resolve_links",
    "build_link_index", "backlinks_for", "rename_note_propagate",
    "parse_header_tree", "extract_section", "expand_retrieval",
    "index_note_rows",
    # P3-18: labelled structural expansion, rename dangling report,
    # guarded writes.
    "STRUCTURAL_MAX_NOTES", "STRUCTURAL_MAX_TOKENS",
    "structural_expand_labelled", "find_unrewritten_references",
    "count_title_links", "count_content_blocks", "check_touch_budget",
]

# P3-18 (D-P318-2): structural-expansion caps. Structural context is
# auxiliary to the direct context, so it is bounded hard: at most 8
# graph-added notes and 2000 tokens, depth 2.
STRUCTURAL_MAX_NOTES = 8
STRUCTURAL_MAX_TOKENS = 2000

WIKI_RE = re.compile(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]")
MD_LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")


def _now() -> datetime:
    return datetime.now(UTC)


def _new_id(prefix: str = "nli") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


# ------------------------------------------------------------------ parsing
def parse_note_links(content: str) -> list[dict]:
    """All links in a note, order-preserved, deduped by (target, kind).

    Markdown links to http(s)/mailto/anchors are NOT note links and
    are skipped; ``[text](Title.md)`` and ``[text](Title)`` are.
    """
    links: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for m in WIKI_RE.finditer(content or ""):
        target = m.group(1).strip()
        piped = m.group(2)
        kind = "piped" if piped is not None else "wikilink"
        if target and (target, kind) not in seen:
            seen.add((target, kind))
            links.append({"target": target,
                          "display": piped.strip() if piped else target,
                          "kind": kind})
    for m in MD_LINK_RE.finditer(content or ""):
        target = m.group(2).strip()
        if target.startswith(("http://", "https://", "mailto:", "#")):
            continue
        target = target[:-3] if target.endswith(".md") else target
        target = target.rsplit("/", 1)[-1].strip()
        if target and (target, "markdown") not in seen:
            seen.add((target, "markdown"))
            links.append({"target": target, "display": m.group(1).strip(),
                          "kind": "markdown"})
    return links


def lower_title_index(notes_by_title: dict[str, str]) -> dict[str, list[str]]:
    lower_index: dict[str, list[str]] = {}
    for title, nid in notes_by_title.items():
        lower_index.setdefault(title.lower(), []).append(nid)
    return lower_index


def resolve_links(links: list[dict], notes_by_title: dict[str, str],
                  lower_index: dict[str, list[str]] | None = None) -> list[dict]:
    """Attach target_note_id via the title index (exact match, then
    case-insensitive unique match). Unresolved -> None (dangling).

    FIX33-D: ``lower_index`` lets a whole-notebook rebuild build
    the case-insensitive index once instead of per note
    (O(notes^2) title lowercasing on every note write)."""
    if lower_index is None:
        lower_index = lower_title_index(notes_by_title)
    rows = []
    for link in links:
        nid = notes_by_title.get(link["target"])
        if nid is None:
            cands = lower_index.get(link["target"].lower(), [])
            nid = cands[0] if len(cands) == 1 else None
        rows.append({**link, "target_note_id": nid})
    return rows


def build_link_index(notes: list[dict]) -> list[dict]:
    """notes: [{id, notebook_id, title, content}] -> index rows."""
    by_title = {n["title"]: n["id"] for n in notes}
    rows: list[dict] = []
    for n in notes:
        for link in resolve_links(parse_note_links(n.get("content", "")), by_title):
            rows.append({"id": _new_id(), "notebook_id": n["notebook_id"],
                         "source_note_id": n["id"], "target_title": link["target"],
                         "target_note_id": link["target_note_id"],
                         "kind": link["kind"]})
    return rows


def index_note_rows(note: dict, notes_by_title: dict[str, str],
                    lower_index: dict[str, list[str]] | None = None) -> list[dict]:
    """Index rows for a single note write (the on-write hook input)."""
    rows = []
    for link in resolve_links(parse_note_links(note.get("content", "")),
                              notes_by_title, lower_index):
        rows.append({"id": _new_id(), "notebook_id": note["notebook_id"],
                     "source_note_id": note["id"], "target_title": link["target"],
                     "target_note_id": link["target_note_id"],
                     "kind": link["kind"]})
    return rows


def backlinks_for(rows: list[dict], note_id: str) -> list[str]:
    """Backlinks are an index lookup, not a grep (iwe's RefIndex)."""
    return sorted({r["source_note_id"] for r in rows
                   if r.get("target_note_id") == note_id})


# ------------------------------------------------------------------ rename
def _rewrite_links_in_text(content: str, old: str, new: str) -> str:
    """Rewrite links pointing at ``old`` to ``new``, preserving piped
    display text and markdown link text. Exact-title match only —
    guessing across case variants would rewrite the wrong links."""
    def _wiki(m: re.Match) -> str:
        target, piped = m.group(1).strip(), m.group(2)
        if target != old:
            return m.group(0)
        return f"[[{new}|{piped}]]" if piped is not None else f"[[{new}]]"

    out = WIKI_RE.sub(_wiki, content or "")

    def _md(m: re.Match) -> str:
        text, target = m.group(1), m.group(2)
        base = target[:-3] if target.endswith(".md") else target
        base = base.rsplit("/", 1)[-1]
        if base != old:
            return m.group(0)
        suffix = ".md" if target.endswith(".md") else ""
        return f"[{text}]({new}{suffix})"

    return MD_LINK_RE.sub(_md, out)


def rename_note_propagate(notes: list[dict], note_id: str, new_title: str) -> dict:
    """Rename a note AND rewrite every linking doc.

    Returns {"renamed": {id, old_title, new_title},
             "updates": [{note_id, old_content, new_content}]}
    — computation and writes are separate (iwe's Changes struct), so
    the caller can dry-run or apply. Notes whose content does not
    mention the old title are never touched.
    """
    by_id = {n["id"]: n for n in notes}
    note = by_id.get(note_id)
    if note is None:
        return {"error": "That note could not be found. "
                        "It may have been deleted.",
                "updates": []}  # P51B114-F no echo
    old_title = note["title"]
    if old_title == new_title:
        return {"renamed": {"id": note_id, "old_title": old_title,
                            "new_title": new_title}, "updates": []}
    updates = []
    for n in notes:
        if n["id"] == note_id:
            continue
        new_content = _rewrite_links_in_text(n.get("content", ""), old_title, new_title)
        if new_content != n.get("content", ""):
            updates.append({"note_id": n["id"], "old_content": n["content"],
                            "new_content": new_content})
    return {"renamed": {"id": note_id, "old_title": old_title,
                        "new_title": new_title}, "updates": updates}


# ------------------------------------------------------------------ sections
def parse_header_tree(content: str) -> list[dict]:
    """Header tree: each header owns blocks until the next header of
    equal-or-higher level (iwe's sections_builder rule). Pre-header
    blocks attach to a synthetic level-0 root section."""
    lines = (content or "").split("\n")
    root = {"level": 0, "title": "", "line_start": 1,
            "line_end": len(lines), "children": [], "content_lines": []}
    stack = [root]
    current_body_owner = root
    for i, line in enumerate(lines, start=1):
        m = re.match(r"^(#{1,6})\s+(.+?)\s*$", line)
        if m:
            level, title = len(m.group(1)), m.group(2).strip()
            while stack and stack[-1]["level"] >= level:
                closed = stack.pop()
                closed["line_end"] = i - 1
            section = {"level": level, "title": title, "line_start": i,
                       "line_end": len(lines), "children": [],
                       "content_lines": []}
            stack[-1]["children"].append(section)
            stack.append(section)
            current_body_owner = section
        else:
            current_body_owner["content_lines"].append((i, line))
    for sec in stack:
        sec["line_end"] = len(lines)
    return root["children"]


def _find_section(sections: list[dict], title: str) -> dict | None:
    for sec in sections:
        if sec["title"] == title:
            return sec
        found = _find_section(sec["children"], title)
        if found:
            return found
    return None


def extract_section(content: str, header_title: str, new_title: str) -> dict:
    """Extract a section into a new note (iwe's extract op): the new
    note gets the section subtree; the source keeps the header with a
    [[NewTitle]] link in place of the body. Errors, never partial
    rewrites, when the header is missing or ambiguous."""
    sections = parse_header_tree(content)
    matches: list[dict] = []

    def _collect(secs: list[dict]) -> None:
        for sec in secs:
            if sec["title"] == header_title:
                matches.append(sec)
            _collect(sec["children"])

    _collect(sections)
    if not matches:
        return {"error": "That section could not be found in "
                        "this note. Check the heading and "
                        "try again."}  # P51B114-F no echo
    if len(matches) > 1:
        return {"error": "More than one section has that "
                         "heading, so Sangam does not know "
                         "which one to move. Rename one "
                         "heading first."}  # P51B114-F no echo
    sec = matches[0]
    lines = (content or "").split("\n")
    # Section body = lines after the header up to line_end, excluding
    # child-section header lines is wrong: the subtree INCLUDES
    # children, so take the raw slice and drop nothing.
    body = lines[sec["line_start"]:sec["line_end"]]
    # Trim trailing blank lines of the extracted body.
    while body and not body[-1].strip():
        body.pop()
    new_note = f"# {new_title}\n\n" + "\n".join(body) + ("\n" if body else "")
    header_line = lines[sec["line_start"] - 1]
    updated = lines[:sec["line_start"]] + [f"[[{new_title}]]"] + \
        lines[sec["line_end"]:]
    # Keep the header line itself: lines[:line_start] includes it.
    _ = header_line
    return {"new_note_title": new_title, "new_note_content": new_note,
            "updated_source_content": "\n".join(updated)}


# ------------------------------------------------------------------ retrieval
def _approx_tokens(text: str) -> int:
    return max(1, len(text) // 4)


def _note_tokens(note: dict) -> int:
    # FIX50-D: a caller may pass ``content_len`` (from SQL length())
    # instead of hauling every note's content whole just to count
    # tokens for graph trimming; the count is identical and the
    # caller fetches content only for the surviving documents.
    length = note.get("content_len")
    if isinstance(length, int):
        return max(1, length // 4)
    return _approx_tokens(note.get("content", "") or "")


def expand_retrieval(notes_by_id: dict[str, dict], rows: list[dict],
                     seeds: list[str], depth: int = 2,
                     max_tokens: int = 4000) -> dict:
    """Graph-expansion retrieval (iwe's retrieve shape): seeds expand
    along references + referenced_by (backlinks) to ``depth`` levels.
    A token budget trims periphery first — seeds are never trimmed."""
    adjacency: dict[str, set[str]] = {}
    for r in rows:
        tgt = r.get("target_note_id")
        if not tgt:
            continue
        adjacency.setdefault(r["source_note_id"], set()).add(tgt)
        adjacency.setdefault(tgt, set()).add(r["source_note_id"])
    order: list[str] = []
    seen = set()
    frontier = [s for s in seeds if s in notes_by_id]
    for s in frontier:
        seen.add(s)
        order.append(s)
    for _ in range(max(depth, 0)):
        nxt = []
        for node in frontier:
            for nb in sorted(adjacency.get(node, ())):
                if nb not in seen and nb in notes_by_id:
                    seen.add(nb)
                    nxt.append(nb)
        order.extend(nxt)
        frontier = nxt
        if not frontier:
            break
    docs = [{"note_id": nid, "title": notes_by_id[nid].get("title", ""),
             "content": notes_by_id[nid].get("content", ""),
             "tokens": _note_tokens(notes_by_id[nid]),
             "seed": nid in seeds} for nid in order]
    total = sum(d["tokens"] for d in docs)
    trimmed = False
    while total > max_tokens and len(docs) > len(seeds):
        # Trim periphery first: drop the last non-seed document.
        for i in range(len(docs) - 1, -1, -1):
            if not docs[i]["seed"]:
                total -= docs[i]["tokens"]
                docs.pop(i)
                trimmed = True
                break
        else:
            break
    return {"documents": docs, "total_tokens": total, "trimmed": trimmed,
            "depth": depth}


# ------------------------------------------------------- P3-18 additions
def _structural_doc(note: dict, relation: str, depth: int,
                    seed_note_id: str) -> dict:
    return {"note_id": note["id"], "title": note.get("title", ""),
            "content": note.get("content", ""),
            "tokens": _note_tokens(note),
            "relation": relation, "depth": depth,
            "seed_note_id": seed_note_id}


def _structural_neighbours(incoming: dict[str, set[str]],
                           outgoing: dict[str, set[str]],
                           node: str) -> list[tuple[str, str]]:
    """(neighbour, relation) pairs for one node, backlinks first
    (D-P318-3), sorted, deduped — a two-way link is a backlink."""
    pairs = [(nb, "backlink") for nb in sorted(incoming.get(node, ()))]
    seen = {nb for nb, _ in pairs}
    pairs += [(nb, "child") for nb in sorted(outgoing.get(node, ()))
              if nb not in seen]
    return pairs


def _trim_structural_docs(docs: list[dict], max_tokens: int) -> tuple[int, bool]:
    """Drop last non-seed docs until within budget (seeds never
    trimmed). Returns (total_tokens, trimmed)."""
    total = sum(d["tokens"] for d in docs)
    seed_count = len([d for d in docs if d["relation"] == "seed"])
    trimmed = False
    while total > max_tokens and len(docs) > seed_count:
        for i in range(len(docs) - 1, -1, -1):
            if docs[i]["relation"] != "seed":
                total -= docs[i]["tokens"]
                docs.pop(i)
                trimmed = True
                break
        else:
            break
    return total, trimmed


def structural_expand_labelled(  # noqa: PLR0913 — one expansion call, caps keyword-only
        notes_by_id: dict[str, dict], rows: list[dict],
        seeds: list[str], depth: int = 2,
        *, max_notes: int = STRUCTURAL_MAX_NOTES,
        max_tokens: int = STRUCTURAL_MAX_TOKENS) -> dict:
    """Labelled structural expansion (P3-18, D-P318-2/3).

    Like :func:`expand_retrieval` but every document carries its
    relation to the seeds — ``seed`` (depth 0), ``backlink`` (links TO
    a seed / to a depth-1 node), ``child`` (linked FROM a seed /
    depth-1 node), ``related`` (depth 2, either direction) — plus
    ``seed_note_id`` (the seed it was reached from) and ``depth``.
    BFS discovers backlinks before children at each level (first
    discovery wins, so a note reachable both ways is a ``backlink``).

    Only graph-ADDED notes count against ``max_notes`` / the token
    budget; seeds are never trimmed and never counted. Returns
    ``{"documents", "total_tokens", "trimmed", "seeds",
    "structural_count"}``; ``documents`` includes the seeds first so
    callers can tell seed from structural, and can drop the seeds when
    they are already present as direct context.
    """
    outgoing: dict[str, set[str]] = {}
    incoming: dict[str, set[str]] = {}
    for r in rows:
        tgt = r.get("target_note_id")
        if not tgt:
            continue
        outgoing.setdefault(r["source_note_id"], set()).add(tgt)
        incoming.setdefault(tgt, set()).add(r["source_note_id"])
    docs: list[dict] = []
    seen: dict[str, dict] = {}
    for s in seeds:
        if s in notes_by_id and s not in seen:
            doc = _structural_doc(notes_by_id[s], "seed", 0, s)
            seen[s] = doc
            docs.append(doc)
    frontier = [s for s in seeds if s in seen]
    seed_of = {s: s for s in frontier}
    structural = 0
    for level in range(1, max(depth, 0) + 1):
        nxt: list[str] = []
        for node in frontier:
            for nb, relation in _structural_neighbours(incoming, outgoing, node):
                if nb in seen or nb not in notes_by_id:
                    continue
                if structural >= max_notes:
                    continue
                doc = _structural_doc(
                    notes_by_id[nb],
                    relation if level == 1 else "related",
                    level, seed_of[node])
                seen[nb] = doc
                docs.append(doc)
                nxt.append(nb)
                seed_of[nb] = seed_of[node]
                structural += 1
        frontier = nxt
        if not frontier or structural >= max_notes:
            break
    total, trimmed = _trim_structural_docs(docs, max_tokens)
    return {"documents": docs, "total_tokens": total, "trimmed": trimmed,
            "seeds": [s for s in seeds if s in seen],
            "structural_count": len([d for d in docs if d["relation"] != "seed"])}


def find_unrewritten_references(notes: list[dict], old_title: str) -> list[dict]:
    """References to ``old_title`` the exact-match rewriter skips.

    After a rename these stop resolving, so they are dangling — report
    them, never silently leave them. Only link forms are checked
    (plain-text mentions are not links): a wikilink or markdown link
    whose target equals ``old_title`` case-insensitively but not
    exactly. Each hit: ``{note_id, note_title, raw, form}``.
    """
    dangling: list[dict] = []
    for n in notes:
        content = n.get("content", "") or ""
        for m in WIKI_RE.finditer(content):
            target = m.group(1).strip()
            if target.lower() == old_title.lower() and target != old_title:
                dangling.append({"note_id": n["id"], "note_title": n.get("title", ""),
                                 "raw": m.group(0), "form": "wikilink"})
        for m in MD_LINK_RE.finditer(content):
            target = m.group(2).strip()
            base = target[:-3] if target.endswith(".md") else target
            base = base.rsplit("/", 1)[-1].strip()
            if base.lower() == old_title.lower() and base != old_title:
                dangling.append({"note_id": n["id"], "note_title": n.get("title", ""),
                                 "raw": m.group(0), "form": "markdown"})
    return dangling


def count_title_links(content: str, old_title: str) -> int:
    """Link occurrences of ``old_title`` the rename rewriter would
    rewrite (exact-title wikilinks + markdown links)."""
    count = sum(1 for m in WIKI_RE.finditer(content or "")
                if m.group(1).strip() == old_title)
    for m in MD_LINK_RE.finditer(content or ""):
        target = m.group(2).strip()
        base = target[:-3] if target.endswith(".md") else target
        if base.rsplit("/", 1)[-1].strip() == old_title:
            count += 1
    return count


def count_content_blocks(content: str | None) -> int:
    """Paragraph-blocks in note content: blank-line-separated,
    non-empty paragraphs. Used by the guarded-write budget (P3-18)."""
    if not content:
        return 0
    return sum(1 for para in re.split(r"\n\s*\n", content) if para.strip())


def check_touch_budget(declared_ids: list[str], actual_ids: set[str],
                       max_documents: int, actual_blocks: int,
                       max_blocks: int) -> dict:
    """Guarded-write budget check (P3-18, D-P318-7).

    Exact-match semantics: the actual touch set must EQUAL the
    declared set — an unexpected touch, or a declared note left
    untouched, is a mismatch and aborts the write. Document and block
    counts are upper bounds. Returns ``{ok, missing, unexpected,
    over_documents, over_blocks, reason}``.
    """
    declared = set(declared_ids)
    missing = sorted(declared - actual_ids)
    unexpected = sorted(actual_ids - declared)
    over_documents = len(actual_ids) > max_documents
    over_blocks = actual_blocks > max_blocks
    ok = not missing and not unexpected and not over_documents and not over_blocks
    reason = None
    if missing:
        reason = f"declared notes untouched: {missing}"
    elif unexpected:
        reason = f"undeclared notes would be touched: {unexpected}"
    elif over_documents:
        reason = (f"touch set of {len(actual_ids)} exceeds max_documents "
                  f"{max_documents}")
    elif over_blocks:
        reason = f"{actual_blocks} blocks exceed max_blocks {max_blocks}"
    return {"ok": ok, "missing": missing, "unexpected": unexpected,
            "over_documents": over_documents, "over_blocks": over_blocks,
            "reason": reason}
