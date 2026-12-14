"""
multimodal_rag.py — Phase 3 P3-25: multimodal RAG (reference #88
HKUDS/RAG-Anything, MIT, ADAPT).

RAG-Anything's contribution is not "support more file types" — it is the
per-modality analyser + cross-modal graph + modality-aware ranking stack:
a table is an interpreted structure with trends, an equation is
LaTeX-mapped knowledge, and retrieval knows which modality the query
wants. Sangam adopts the ideas, not the stack: no LightRAG, no MinerU,
no VLM. Sangam keeps its own Chroma + SQLite store and adds analysers.

Three increments, all deterministic (no model, no network):

1. Hierarchy — ``parse_document_structure`` splits extracted text into
   sections (markdown headings) and elements (paragraphs, markdown
   tables, LaTeX equations, markdown image refs). Every chunk and
   element carries a ``belongs_to`` chain
   (document -> section -> element) in Chroma metadata, so retrieval
   returns a result with its structural context instead of an orphaned
   chunk.
2. Per-modality analysers — ``analyze_table`` (headers, row/col counts,
   per-numeric-column min/max/mean, monotonic-trend sentences) and
   ``analyze_equation`` (LaTeX kept verbatim, identifiers + feature
   flags). Each is a first-class element chunk linked to its source
   element, not flattened text. Images get a node shape + caption slot
   only: Sangam has NO working vision-caption path (``vision/analysis``
   reports structural pixel facts and explicitly never depicts; a live
   vision model is BLOCKED), so ``caption`` stays ``None`` with
   ``caption_status: "awaiting_vision_model"`` — never a fabricated
   caption.
3. Modality-aware ranking — ``detect_modality_intent`` (deterministic
   keyword sets) + ``modality_aware_rerank`` (additive boost for the
   matching modality, capped at 1.0), and relational coherence:
   the caption + interpretation ride with the element chunk, the chain
   rides in metadata, and retrieval attaches ``section_peers`` (other
   results from the same section in the same result set).

Pure functions throughout (no Chroma import) except
``retrieve_multimodal_chunks``, which wraps ``rag.retrieve_hybrid_chunks``.
"""
from __future__ import annotations

import json
import re
from typing import Any

# ---------------------------------------------------------------------------
# Modality vocabulary
# ---------------------------------------------------------------------------

#: Element kinds a parsed document can contain. ``text`` is a plain
#: paragraph chunk; the others are first-class analysed elements.
ELEMENT_KINDS = ("text", "table", "equation", "image")

#: Modality a query can ask for. ``visual`` covers charts / figures /
#: images / diagrams (RAG-Anything treats charts as visual elements).
MODALITIES = ("visual", "table", "equation")

#: Element kind -> modality it satisfies. Text chunks satisfy no
#: modality intent (they are the unmarked default).
KIND_TO_MODALITY = {"image": "visual", "table": "table", "equation": "equation"}

#: Deterministic intent keywords per modality. "graph" is deliberately
#: in the visual set: in a document-RAG query ("show me the graph") it
#: means a chart, not the knowledge graph.
MODALITY_KEYWORDS: dict[str, frozenset[str]] = {
    "visual": frozenset({
        "chart", "graph", "figure", "image", "picture", "diagram",
        "plot", "visual", "screenshot", "illustration",
    }),
    "table": frozenset({
        "table", "row", "column", "values", "compare", "total",
        "trend", "spreadsheet", "tabular",
    }),
    "equation": frozenset({
        "equation", "formula", "derive", "derivation", "solve",
        "latex", "theorem", "proof", "integral",
    }),
}

#: Additive boost for a result whose modality matches the query intent.
#: Applied on the hybrid blend (0..1); capped at 1.0. 0.35 is large
#: enough to promote a 0.6-scored visual element above a 0.9-scored
#: text chunk on a "show me the chart" query, small enough that a
#: 0.2-scored element cannot outrank a 0.9-scored text chunk.
MODALITY_BOOST = 0.35

#: Caption status for image elements while no vision model exists.
CAPTION_AWAITING_VISION = "awaiting_vision_model"

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*$")
_TABLE_ROW_RE = re.compile(r"^\s*\|.*\|\s*$")
_TABLE_SEP_RE = re.compile(r"^\s*\|(?:\s*:?-{1,}\s*:?\s*\|)+\s*$")
_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
_INLINE_EQUATION_RE = re.compile(r"\$([^$\n]+)\$")
_DISPLAY_EQUATION_RE = re.compile(r"\$\$([^$]+?)\$\$")
_EQUATION_ENV_RE = re.compile(
    r"\\begin\{(equation\*?|align\*?|gather\*?)\}(.*?)\\end\{\1\}",
    re.DOTALL,
)
_LATEX_CMD_WITH_ARG_RE = re.compile(r"\\[a-zA-Z]+(?:\{[^{}]*\})?")
_IDENTIFIER_RE = re.compile(r"[a-zA-Z](?:_[a-zA-Z0-9]+)?")
_NUMBER_RE = re.compile(r"^-?\d+(?:\.\d+)?$")


# ---------------------------------------------------------------------------
# 1. Hierarchy — document structure parsing
# ---------------------------------------------------------------------------

def _chain(file_id: str, filename: str, section: dict[str, Any],
           element: dict[str, str] | None = None) -> list[dict[str, str]]:
    """The belongs_to chain for an element (or a section, when no
    element is given): document -> section -> element."""
    chain = [
        {"id": f"doc:{file_id}", "kind": "document", "label": filename or "document"},
        {"id": section["id"], "kind": "section", "label": section["title"]},
    ]
    if element is not None:
        chain.append({
            "id": element["id"],
            "kind": element.get("kind") or "element",
            "label": (element.get("label") or element.get("kind") or "element")[:80],
        })
    return chain


def _split_table_block(lines: list[str]) -> list[list[str]] | None:
    """Parse a markdown table block (header + separator + rows) into
    rows of cells. Returns None when the block is not a table (no
    separator row)."""
    if len(lines) < 2 or not _TABLE_SEP_RE.match(lines[1]):
        return None
    rows: list[list[str]] = []
    for line in lines:
        if _TABLE_SEP_RE.match(line):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        rows.append(cells)
    return rows or None


def _numeric_column(header: str, data: list[list[str]],
                    col: int) -> tuple[dict[str, float] | None, list[str]]:
    """Min/max/mean + trend sentences for one table column, or
    (None, []) when the column is not fully numeric."""
    present = [r for r in data if col < len(r)]
    values: list[float] = []
    for row in present:
        cell = row[col].replace(",", "").strip()
        if _NUMBER_RE.match(cell):
            # The regex admits only decimal literals, so float()
            # cannot raise ValueError here.
            values.append(float(cell))
    if not values or len(values) != len(present):
        return None, []
    stats = {
        "min": min(values),
        "max": max(values),
        "mean": round(sum(values) / len(values), 2),
    }
    trends: list[str] = []
    if len(values) >= 2:
        if all(b > a for a, b in zip(values, values[1:], strict=False)):
            trends.append(
                f"{header} rises from {values[0]:g} to {values[-1]:g}")
        elif all(b < a for a, b in zip(values, values[1:], strict=False)):
            trends.append(
                f"{header} falls from {values[0]:g} to {values[-1]:g}")
    best_row, best_val = None, None
    for row in present:
        try:
            val = float(row[col].replace(",", "").strip())
        except ValueError:
            continue
        if best_val is None or val > best_val:
            best_val, best_row = val, row
    if best_row is not None and best_row:
        trends.append(f"Highest {header}: {best_val:g} ({best_row[0]})")
    return stats, trends


def analyze_table(block: list[str]) -> dict[str, Any] | None:
    """Structured interpretation of a markdown table block.

    Deterministic, stdlib only: headers, row/col counts, per-numeric-
    column min/max/mean, and monotonic-trend sentences. Returns None
    when the block is not a table.
    """
    rows = _split_table_block(block)
    if not rows:
        return None
    headers = rows[0]
    data = rows[1:]
    numeric: dict[str, dict[str, float]] = {}
    trends: list[str] = []
    for col, header in enumerate(headers):
        stats, col_trends = _numeric_column(header, data, col)
        if stats is not None:
            numeric[header] = stats
            trends.extend(col_trends)
    return {
        "headers": headers,
        "row_count": len(data),
        "col_count": len(headers),
        "numeric": numeric,
        "trends": trends,
    }


def _table_index_text(caption: str | None, interp: dict[str, Any],
                      rows: list[list[str]]) -> str:
    """The indexed document text for a table element: caption +
    interpretation + compact rows, so keyword search still matches
    cell values while the structured interpretation rides along."""
    title = caption or "Untitled table"
    lines = [
        f"Table: {title}.",
        f"Columns: {', '.join(interp['headers'])}.",
        f"{interp['row_count']} rows.",
    ]
    if interp["trends"]:
        lines.append("Key trends: " + "; ".join(interp["trends"]) + ".")
    for row in rows[1:21]:  # header already listed; cap at 20 data rows
        lines.append(" | ".join(row))
    return "\n".join(lines)


def analyze_equation(latex: str) -> dict[str, Any]:
    """Structured interpretation of a LaTeX equation. The LaTeX is
    kept verbatim — it IS the knowledge — plus extracted identifiers
    and feature flags, so retrieval can match on variables and on
    equation kind without re-parsing."""
    text = (latex or "").strip()
    # Identifiers: single letters (optionally subscripted). Strip
    # LaTeX commands TOGETHER with their braced argument first, so
    # "\begin{equation}" does not leak b/e/g/i/n/q/u/a/t/i/o/n as
    # "identifiers"; leftover braces are dropped, not read as text.
    without_cmds = _LATEX_CMD_WITH_ARG_RE.sub(" ", text)
    without_cmds = without_cmds.replace("{", " ").replace("}", " ")
    identifiers = sorted(set(_IDENTIFIER_RE.findall(without_cmds)))
    features: list[str] = []
    if r"\int" in text:
        features.append("integral")
    if r"\sum" in text:
        features.append("summation")
    if r"\frac" in text:
        features.append("fraction")
    if r"\sqrt" in text:
        features.append("square root")
    if r"\partial" in text or r"\frac{d" in text:
        features.append("derivative")
    if "^" in text:
        features.append("exponent")
    if r"\lim" in text:
        features.append("limit")
    return {
        "latex": text,
        "identifiers": identifiers,
        "features": features,
    }


def _equation_index_text(latex: str, interp: dict[str, Any]) -> str:
    """Indexed document text for an equation element: the LaTeX plus
    its variables and features, so retrieval matches on all three."""
    return (
        f"Equation: {latex}. "
        f"Variables: {', '.join(interp['identifiers']) or 'none'}. "
        f"Features: {', '.join(interp['features']) or 'none'}."
    )


def image_element_node(alt: str, src: str) -> dict[str, Any]:
    """Node shape for an image element. The caption slot is
    deliberately empty: Sangam has no vision model to fill it, and a
    caption must never be fabricated. ``alt`` text is the only honest
    description available at ingest."""
    return {
        "alt": alt or "",
        "src": src or "",
        "caption": None,
        "caption_status": CAPTION_AWAITING_VISION,
    }


def parse_document_structure(text: str, file_id: str,  # noqa: PLR0912, PLR0915 — single-pass line scanner: heading / table / equation / image branches share the section cursor and caption state; splitting it would scatter that state across helpers without reducing it
                             filename: str) -> dict[str, Any]:
    """Split extracted document text into sections + special elements.

    Sections come from markdown headings (``#`` … ``######``); text
    before the first heading belongs to the root "Document" section.
    Elements are the non-text parts: markdown tables (header +
    separator row), LaTeX equations (``$$...$$`` blocks, ``\\begin``
    equation/align/gather environments, inline ``$...$`` containing a
    LaTeX command or math operator), and markdown image refs.
    Plain paragraphs are NOT elements — they are the text chunks, and
    their section is recorded in chunk metadata instead.

    Every element carries its ``belongs_to`` chain
    (document -> section -> element) and, for tables/equations, its
    structured ``interpretation``.
    """
    lines = (text or "").splitlines()
    sections: list[dict[str, Any]] = [{
        "id": "sec:root", "title": "Document", "level": 0, "text": "",
    }]
    elements: list[dict[str, Any]] = []
    el_n = 0

    def new_element(kind: str, section: dict, label: str,  # noqa: PLR0913 — one call per element kind; the four positional args are the element identity, the rest are keyword-only optionals
                    source_text: str, *, caption: str | None = None,
                    interpretation: dict[str, Any] | None = None,
                    index_text: str | None = None) -> dict[str, Any]:
        nonlocal el_n
        el_n += 1
        el_id = f"el:{el_n}"
        element = {
            "id": el_id,
            "kind": kind,
            "section_id": section["id"],
            "section_title": section["title"],
            "caption": caption,
            "source_text": source_text,
            "index_text": index_text or source_text,
            "interpretation": interpretation,
            "belongs_to": _chain(file_id, filename, section,
                                 {"id": el_id, "kind": kind, "label": label}),
        }
        elements.append(element)
        return element

    i = 0
    current = sections[0]
    # The line directly above a table, when it names the table, is its
    # caption ("Table 1: Quarterly revenue").
    pending_caption: str | None = None
    while i < len(lines):
        line = lines[i]
        heading = _HEADING_RE.match(line)
        if heading:
            level = len(heading.group(1))
            title = heading.group(2) or f"Section {len(sections)}"
            current = {
                "id": f"sec:{len(sections)}",
                "title": title,
                "level": level,
                "text": "",
            }
            sections.append(current)
            # The heading line itself belongs to the section's text, so
            # chunk->section containment lookup can find chunks that
            # start with a heading.
            current["text"] += line + "\n"
            pending_caption = None
            i += 1
            continue
        current["text"] += line + "\n"
        stripped = line.strip()
        if stripped:
            caption_m = re.match(r"^(Table\s+\d+\s*[:.]\s*.+)$", stripped,
                                 re.IGNORECASE)
            if caption_m:
                pending_caption = caption_m.group(1)
        # Markdown table: consecutive pipe-lines with a separator row.
        if _TABLE_ROW_RE.match(line):
            block = [line]
            j = i + 1
            while j < len(lines) and _TABLE_ROW_RE.match(lines[j]):
                block.append(lines[j])
                j += 1
            interp = analyze_table(block)
            if interp is not None:
                rows = _split_table_block(block) or []
                # The block's continuation lines are skipped by the
                # loop (i = j), so add them to the section text here —
                # otherwise a chunk starting at a later table row
                # cannot be matched to this section.
                for extra in block[1:]:
                    current["text"] += extra + "\n"
                new_element(
                    "table", current,
                    f"Table: {pending_caption or ', '.join(interp['headers'])}",
                    "\n".join(block),
                    caption=pending_caption,
                    interpretation=interp,
                    index_text=_table_index_text(pending_caption, interp, rows),
                )
                pending_caption = None
                i = j
                continue
            pending_caption = None
        # LaTeX equation environment.
        env_m = _EQUATION_ENV_RE.search(line)
        if env_m:
            latex = env_m.group(0)
            new_element("equation", current, f"Equation: {latex[:60]}",
                        latex, interpretation=analyze_equation(latex),
                        index_text=_equation_index_text(
                            latex, analyze_equation(latex)))
            i += 1
            continue
        # Display-math $$...$$ — complete pairs on this line first.
        # Extracting them before the inline $...$ scan matters: a
        # leftover closing "$" of a $$ pair would otherwise pair with
        # the opening "$" of a later inline equation on the same line
        # and swallow it ("$$E = mc^2$$ and $\frac{a}{b} = c$").
        scan_line = line
        display_pairs = list(_DISPLAY_EQUATION_RE.finditer(line))
        if display_pairs:
            for m in display_pairs:
                latex = m.group(1).strip()
                if not latex:
                    continue
                interp = analyze_equation(latex)
                new_element("equation", current, f"Equation: {latex[:60]}",
                            m.group(0), interpretation=interp,
                            index_text=_equation_index_text(latex, interp))
            scan_line = _DISPLAY_EQUATION_RE.sub(" ", line)
            # A line that is ONLY display math has nothing left to scan.
            if not scan_line.strip():
                i += 1
                continue
        elif stripped.startswith("$$"):
            # Multi-line display block: opening $$ without a closing
            # pair on this line.
            block_lines = [line]
            j = i + 1
            closed = False
            while not closed and j < len(lines):
                block_lines.append(lines[j])
                if lines[j].strip().endswith("$$"):
                    closed = True
                j += 1
            for extra in block_lines[1:]:
                current["text"] += extra + "\n"
            latex = "\n".join(block_lines).strip().strip("$").strip()
            if latex:
                interp = analyze_equation(latex)
                new_element("equation", current, f"Equation: {latex[:60]}",
                            "\n".join(block_lines), interpretation=interp,
                            index_text=_equation_index_text(latex, interp))
            i = j
            continue
        # Inline $...$ equations — only when they look like math
        # (a LaTeX command, ^, _, or = inside), so "$5 and $10" prices
        # never become equations.
        for m in _INLINE_EQUATION_RE.finditer(scan_line):
            inner = m.group(1)
            if ("\\" in inner or "^" in inner or "_" in inner
                    or "=" in inner):
                interp = analyze_equation(inner)
                new_element("equation", current, f"Equation: {inner[:60]}",
                            m.group(0), interpretation=interp,
                            index_text=_equation_index_text(inner, interp))
        # Markdown image refs.
        for m in _IMAGE_RE.finditer(scan_line):
            alt, src = m.group(1), m.group(2)
            node = image_element_node(alt, src)
            new_element("image", current,
                        f"Image: {alt or src}",
                        m.group(0),
                        interpretation=node,
                        index_text=f"Image: {alt or 'untitled image'}.")
        i += 1

    for section in sections:
        section["text"] = section["text"].strip()
        section["element_count"] = sum(
            1 for e in elements if e["section_id"] == section["id"])
    return {"sections": sections, "elements": elements}


def assign_chunk_sections(text: str, chunks: list[str],
                          structure: dict[str, Any]) -> list[dict[str, Any]]:
    """Tag each chunk with its section + belongs_to chain.

    The chunk's first non-empty line is looked up in the section
    texts (containment); a chunk whose first line matches no section
    inherits the previous chunk's section, and the first chunk falls
    back to the root section. ``chunk_text`` boundaries never move —
    this only annotates.
    """
    sections = structure.get("sections") or []
    if not sections:
        sections = [{"id": "sec:root", "title": "Document", "text": text or ""}]
    out: list[dict[str, Any]] = []
    current = sections[0]
    for chunk in chunks:
        first_line = ""
        for line in (chunk or "").splitlines():
            if line.strip():
                first_line = line.strip()[:120]
                break
        match = None
        if first_line:
            for section in sections:
                if first_line in (section.get("text") or ""):
                    match = section
                    break
        if match is not None:
            current = match
        out.append({"section_id": current["id"],
                    "section_title": current["title"]})
    return out


def element_chunks_for(file_id: str, text: str,
                       filename: str) -> list[dict[str, Any]]:
    """First-class element chunks for a document: one Chroma entry per
    table / equation / image element, with the structured
    interpretation in metadata. The element's indexed text carries
    its caption + interpretation, so the element is retrievable as a
    unit instead of as flattened table rows."""
    structure = parse_document_structure(text, file_id, filename)
    out: list[dict[str, Any]] = []
    for n, element in enumerate(structure["elements"]):
        metadata: dict[str, Any] = {
            "file_id": file_id,
            "filename": filename,
            "element_kind": element["kind"],
            "element_id": element["id"],
            "section_id": element["section_id"],
            "section_title": element["section_title"],
            "belongs_to": json.dumps(element["belongs_to"]),
        }
        if element.get("interpretation") is not None:
            metadata["interpretation"] = json.dumps(
                element["interpretation"])
        if element.get("caption"):
            metadata["caption"] = element["caption"]
        out.append({
            "id": f"{file_id}_elem_{n}",
            "text": element["index_text"],
            "metadata": metadata,
        })
    return out


def structure_out(file_id: str, filename: str,
                  text: str) -> dict[str, Any]:
    """API shape for GET /knowledge/documents/{file_id}/structure:
    sections + special elements with their belongs_to chains.
    Recomputed from the stored text on read — no persisted copy to
    drift (D-P325-1)."""
    structure = parse_document_structure(text, file_id, filename)
    return {
        "file_id": file_id,
        "filename": filename,
        "sections": [
            {"id": s["id"], "title": s["title"], "level": s["level"],
             "element_count": s["element_count"]}
            for s in structure["sections"]
        ],
        "elements": [
            {
                "id": e["id"],
                "kind": e["kind"],
                "section_id": e["section_id"],
                "section_title": e["section_title"],
                "caption": e.get("caption"),
                "interpretation": e.get("interpretation"),
                "belongs_to": e["belongs_to"],
            }
            for e in structure["elements"]
        ],
        "counts": {
            "sections": len(structure["sections"]),
            "elements": len(structure["elements"]),
            "tables": sum(1 for e in structure["elements"]
                          if e["kind"] == "table"),
            "equations": sum(1 for e in structure["elements"]
                             if e["kind"] == "equation"),
            "images": sum(1 for e in structure["elements"]
                          if e["kind"] == "image"),
        },
    }


# ---------------------------------------------------------------------------
# 3. Modality-aware ranking + relational coherence
# ---------------------------------------------------------------------------

def detect_modality_intent(query: str) -> dict[str, Any]:
    """Which modality (if any) the query asks for, from deterministic
    keyword sets. The winning modality is the one with the most
    distinct matched terms; a tie (or no match) is no intent — the
    ranking then stays exactly the hybrid ranking."""
    tokens = set(re.findall(r"[a-z0-9]+", (query or "").lower()))
    matches: dict[str, list[str]] = {}
    for modality, keywords in MODALITY_KEYWORDS.items():
        hit = sorted(tokens & keywords)
        if hit:
            matches[modality] = hit
    if not matches:
        return {"modality": None, "terms": []}
    best_count = max(len(v) for v in matches.values())
    winners = [m for m, v in matches.items() if len(v) == best_count]
    if len(winners) > 1:
        # Genuine tie across modalities: no intent rather than a coin flip.
        return {"modality": None, "terms": []}
    return {"modality": winners[0], "terms": matches[winners[0]]}


def _result_modality(result: dict[str, Any]) -> str:
    """The modality of one retrieval result: from its element kind
    when present, else 'text'."""
    kind = (result.get("element_kind")
            or (result.get("citation") or {}).get("element_kind")
            or "text")
    return KIND_TO_MODALITY.get(kind, "text")


def enrich_results(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Attach the multimodal context to hybrid results, in place of
    shape (returns new dicts): ``modality``, ``context_chain`` (the
    belongs_to chain parsed from metadata), ``context_complete``
    (False for legacy chunks indexed before this batch — flagged
    incomplete, never silently treated as contextualised), and the
    parsed ``interpretation`` for table/equation/image elements."""
    out: list[dict[str, Any]] = []
    for result in results:
        enriched = dict(result)
        chain: list[dict[str, Any]] = []
        raw_chain = result.get("belongs_to")
        if isinstance(raw_chain, str) and raw_chain:
            try:
                parsed = json.loads(raw_chain)
                if isinstance(parsed, list):
                    chain = parsed
            except (ValueError, TypeError):
                chain = []
        interp: dict[str, Any] | None = None
        raw_interp = result.get("interpretation")
        if isinstance(raw_interp, str) and raw_interp:
            try:
                parsed_interp = json.loads(raw_interp)
                if isinstance(parsed_interp, dict):
                    interp = parsed_interp
            except (ValueError, TypeError):
                interp = None
        elif isinstance(raw_interp, dict):
            interp = raw_interp
        enriched["modality"] = _result_modality(result)
        enriched["context_chain"] = chain
        enriched["context_complete"] = bool(chain)
        enriched["section_title"] = result.get("section_title") or (
            chain[1].get("label") if len(chain) > 1 else None)
        if interp is not None:
            enriched["interpretation"] = interp
        if result.get("caption"):
            enriched["caption"] = result["caption"]
        out.append(enriched)
    return out


def attach_section_peers(
        results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Relational coherence within the returned set: results from the
    same (file, section) are grouped, and each result lists its
    section peers (excerpt + modality + chunk/element id), so a table
    is returned with the section content retrieved alongside it, not
    alone. Peers come only from the result set itself — nothing is
    invented and no extra collection fetch is made (D-P325-6)."""
    groups: dict[tuple[str, str], list[int]] = {}
    for idx, result in enumerate(results):
        key = (str(result.get("file_id") or ""),
               str(result.get("section_id") or ""))
        groups.setdefault(key, []).append(idx)
    out: list[dict[str, Any]] = []
    for idx, result in enumerate(results):
        enriched = dict(result)
        key = (str(result.get("file_id") or ""),
               str(result.get("section_id") or ""))
        peers = []
        for other_idx in groups.get(key, []):
            if other_idx == idx:
                continue
            other = results[other_idx]
            peers.append({
                "modality": _result_modality(other),
                "excerpt": ((other.get("citation") or {}).get("excerpt")
                            or (other.get("text") or "")[:120]),
                "chunk_index": other.get("chunk_index"),
                "element_id": other.get("element_id"),
            })
        enriched["section_peers"] = peers
        out.append(enriched)
    return out


def modality_aware_rerank(query: str, results: list[dict[str, Any]],
                          boost: float = MODALITY_BOOST
                          ) -> list[dict[str, Any]]:
    """Reorder enriched results by modality intent.

    Pure function: results whose modality matches the query intent get
    ``boost`` added to their hybrid score (capped at 1.0); everything
    else keeps its score. With no intent (or ``boost=0``, the mutant
    used by tests) the order is exactly the input order. Each result
    is annotated with ``modality_intent`` and ``modality_boost`` so
    the rerank is explainable from the response alone.
    """
    intent = detect_modality_intent(query)
    wanted = intent["modality"]
    out: list[dict[str, Any]] = []
    for result in results:
        reranked = dict(result)
        reranked["modality_intent"] = wanted
        applied = 0.0
        if wanted and _result_modality(result) == wanted and boost:
            applied = boost
            base = float(result.get("score") or 0.0)
            reranked["score"] = min(1.0, base + boost)
        reranked["modality_boost"] = applied
        out.append(reranked)
    # Stable sort: equal scores keep hybrid order.
    out.sort(key=lambda r: float(r.get("score") or 0.0), reverse=True)
    return out


def retrieve_multimodal_chunks(query: str, file_ids: list[str],
                               top_k: int = 5) -> list[dict[str, Any]]:
    """Multimodal retrieval over documents: hybrid retrieval, then
    enrichment (chain + interpretation + completeness flag), modality-
    aware reranking, and section-peer coherence. Fetches 2x candidates
    so a modality boost can promote an element that hybrid ranked
    just below the cut; the returned list is trimmed to top_k.

    Returns [] on empty input, exactly like the hybrid path.
    """
    if not query or not file_ids or top_k <= 0:
        return []
    from backend.rag import retrieve_hybrid_chunks  # noqa: PLC0415 — lazy: rag imports this module inside index_document

    results = retrieve_hybrid_chunks(query, file_ids,
                                     top_k=min(top_k * 2, 50))
    if not results:
        return []
    enriched = enrich_results(results)
    reranked = modality_aware_rerank(query, enriched)
    return attach_section_peers(reranked)[:top_k]
