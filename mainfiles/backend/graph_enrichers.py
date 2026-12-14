"""graph_enrichers.py — pluggable graph enrichers (P3-39, #76 flowsint, ADAPT).

The transferable idea from flowsint is the ENRICHER PATTERN: small
typed units that take one graph node and produce neighbouring nodes,
each with a declared input type and output types — ideas only, no code
copied, no OSINT content, no Neo4j (Sangam's SQLite + Chroma stay).

Layering (flowsint's types -> enrichers -> core -> api -> app, adapted
to Sangam's layout): this module is the enricher layer — a registry
plus pure delta functions over data the caller supplies (a built code
graph, a relations list, a search function). It knows nothing about
HTTP, the database, or the frontend; the route in
``api_routes/knowledge_routes.py`` loads the data and this module
decides what the neighbours are.

Rules (D-P339-5/6):
* Enrichers are PURE ADDITIONS. They return a delta — nodes/edges to
  append — and never rewrite or delete anything. The caller merges
  the delta into the graph it already has.
* Every returned node/edge cites its source (``source`` + ``provenance``).
  Nothing is invented: code neighbours come from the code graph's
  resolved edges, entity neighbours from stored memory-graph relations,
  web neighbours from real search results (each carrying its URL).
* A per-enricher failure (e.g. the web search raises) is caught here:
  the result carries the failure in ``errors`` with an EMPTY delta, so
  a failed run can never poison the graph.
* Runs are synchronous and capped (max 25 new nodes / 50 new edges,
  call traces depth 1 only) — no job table, nothing persisted.
"""
from __future__ import annotations

from dataclasses import dataclass

from . import websearch
from .code_graph_queries import trace_calls

MAX_NEW_NODES = 25
MAX_NEW_EDGES = 50

# Node-id prefixes, following the knowledge-graph scheme
# (``knowledge_graph.build_knowledge_graph``): file nodes are
# ``file:<rel>``, code symbols are ``code:<rel>#<qualname>``, entities
# are ``ent:<name>``. Deltas use the same scheme so the frontend can
# merge them into the graph it already holds by id.
FILE_PREFIX = "file:"
SYMBOL_PREFIX = "code:"
ENTITY_PREFIX = "ent:"


class EnricherError(Exception):
    """An enrich run that cannot proceed at all (HTTP-mapped by the route).

    ``status`` is 404 (unknown enricher / unknown node) or 422 (the
    enricher does not accept this node type). A runtime failure of the
    enricher itself is NOT this — it lands in the result's ``errors``
    with an empty delta instead (D-P339-6).
    """

    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


@dataclass(frozen=True)
class Enricher:
    """One registry entry: a typed node-expansion action."""

    id: str
    label: str
    description: str
    input_types: tuple[str, ...]
    output_types: tuple[str, ...]
    source: str  # where neighbours come from, e.g. "code_graph"


REGISTRY: tuple[Enricher, ...] = (
    Enricher(
        id="file_imports",
        label="Show imports",
        description="Files and modules this file imports.",
        input_types=("file",),
        output_types=("file", "module"),
        source="code_graph",
    ),
    Enricher(
        id="file_dependents",
        label="Find dependents",
        description="Files that import this file.",
        input_types=("file",),
        output_types=("file",),
        source="code_graph",
    ),
    Enricher(
        id="symbol_callers",
        label="Find callers",
        description="Symbols that call this symbol.",
        input_types=("symbol",),
        output_types=("symbol",),
        source="code_graph",
    ),
    Enricher(
        id="symbol_callees",
        label="Find callees",
        description="Symbols this symbol calls.",
        input_types=("symbol",),
        output_types=("symbol",),
        source="code_graph",
    ),
    Enricher(
        id="entity_related",
        label="Related entities",
        description="Entities linked to this one by stored memory relations.",
        input_types=("entity",),
        output_types=("entity",),
        source="memory_graph",
    ),
    Enricher(
        id="entity_web_sources",
        label="Search the web",
        description="Web pages about this entity, as source nodes.",
        input_types=("entity",),
        output_types=("source",),
        source="web_search",
    ),
)

_BY_ID = {e.id: e for e in REGISTRY}


def enricher_out(enricher: Enricher) -> dict:
    """The registry entry as the list endpoint / menu renders it."""
    return {
        "id": enricher.id,
        "label": enricher.label,
        "description": enricher.description,
        "input_types": list(enricher.input_types),
        "output_types": list(enricher.output_types),
        "source": enricher.source,
    }


def list_enrichers() -> list[dict]:
    """The whole registry, for the menu endpoint."""
    return [enricher_out(e) for e in REGISTRY]


def enrichers_for(node_id: str) -> list[Enricher]:
    """Registry entries that accept this node (D-P339-3: file enrichers
    also accept a symbol node — a symbol belongs to exactly one file,
    so the resolution is unambiguous)."""
    kind = node_kind(node_id)
    return [e for e in REGISTRY
            if kind in e.input_types
            or (kind == "symbol" and "file" in e.input_types)]


def node_kind(node_id: str) -> str:
    """The node kind from its id prefix (``"unknown"`` when unprefixed)."""
    if node_id.startswith(FILE_PREFIX):
        return "file"
    if node_id.startswith(SYMBOL_PREFIX):
        return "symbol"
    if node_id.startswith(ENTITY_PREFIX):
        return "entity"
    for prefix, kind in (("doc:", "document"), ("mem:", "memory"),
                         ("chat:", "chat"), ("wing:", "wing"),
                         ("section:", "section"), ("element:", "element"),
                         ("module:", "module"), ("source:", "source")):
        if node_id.startswith(prefix):
            return kind
    return "unknown"


# ------------------------------------------------------------ delta helpers

def _cap(nodes: list[dict], edges: list[dict]) -> tuple[list[dict], list[dict]]:
    return nodes[:MAX_NEW_NODES], edges[:MAX_NEW_EDGES]


def _file_node(graph: dict, rel: str) -> dict | None:
    for fn in graph.get("file_nodes", []):
        if fn.get("path") == rel:
            return {"id": f"file:{rel}", "type": "file", "label": rel,
                    "metadata": {"language": fn.get("language")},
                    "source": "code_graph", "provenance": "EXTRACTED"}
    return None


def _symbol_node(graph: dict, sid: str) -> dict | None:
    sym = graph.get("symbols", {}).get(sid)
    if sym is None:
        return None
    return {"id": f"code:{sid}", "type": "code", "label": sym.get("name", sid),
            "metadata": {"kind": sym.get("kind"), "file": sym.get("file"),
                         "line": sym.get("line"),
                         "signature": sym.get("signature")},
            "source": "code_graph", "provenance": "EXTRACTED"}


def _edge(frm: str, to: str, etype: str, *, provenance: str,
          source: str, **extra) -> dict:
    edge: dict = {"from": frm, "to": to, "type": etype,
                  "provenance": provenance, "source": source}
    edge.update(extra)
    return edge


# ------------------------------------------------------- code-graph enrichers

def _resolve_file(graph: dict, node_id: str) -> str:
    """The file a node refers to: ``file:<rel>`` directly, or the
    defining file of a ``code:<sid>`` symbol node (D-P339-3). Raises
    EnricherError(404) when the node is not in the graph."""
    if graph is None:
        raise EnricherError(404, f"code graph unavailable for node: {node_id}")
    if node_id.startswith(FILE_PREFIX):
        rel = node_id[len(FILE_PREFIX):]
        if _file_node(graph, rel) is None:
            raise EnricherError(404, f"No such file in graph: {node_id}")
        return rel
    sid = node_id[len(SYMBOL_PREFIX):]
    sym = graph.get("symbols", {}).get(sid)
    if sym is None:
        raise EnricherError(404, f"No such symbol in graph: {node_id}")
    return sym["file"]


def _resolve_symbol(graph: dict, node_id: str) -> str:
    """The symbol id a ``code:<sid>`` node refers to (404 when absent)."""
    if graph is None:
        raise EnricherError(404, f"code graph unavailable for node: {node_id}")
    sid = node_id[len(SYMBOL_PREFIX):]
    if sid not in graph.get("symbols", {}):
        raise EnricherError(404, f"No such symbol in graph: {node_id}")
    return sid


def file_imports(graph: dict, node_id: str) -> tuple[list[dict], list[dict]]:
    """Imports of a file: file nodes for in-workspace targets, module
    nodes for third-party / stdlib targets (exactly what the code
    graph's resolved ``imports`` edges say — no guessing)."""
    rel = _resolve_file(graph, node_id)
    file_id = f"file:{rel}"
    nodes: list[dict] = []
    edges: list[dict] = []
    seen: set[str] = set()
    for e in graph.get("edges", []):
        if e.get("type") != "imports" or e.get("from") != file_id:
            continue
        target = e.get("to", "")
        if target.startswith(FILE_PREFIX):
            node = _file_node(graph, target[len(FILE_PREFIX):])
        elif target.startswith("module:"):
            mod = target[len("module:"):]
            node = {"id": target, "type": "module", "label": mod,
                    "metadata": {}, "source": "code_graph",
                    "provenance": "EXTRACTED"}
        else:
            continue
        if node is not None and node["id"] not in seen:
            seen.add(node["id"])
            nodes.append(node)
        edges.append(_edge(file_id, target, "imports",
                           provenance=e.get("confidence", "EXTRACTED"),
                           source="code_graph", file=rel,
                           line=e.get("line")))
    return _cap(nodes, edges)


def file_dependents(graph: dict, node_id: str) -> tuple[list[dict], list[dict]]:
    """Files that import this file (reverse ``imports`` edges)."""
    rel = _resolve_file(graph, node_id)
    file_id = f"file:{rel}"
    nodes: list[dict] = []
    edges: list[dict] = []
    seen: set[str] = set()
    for e in graph.get("edges", []):
        if e.get("type") != "imports" or e.get("to") != file_id:
            continue
        dep = e.get("from", "")
        if not dep.startswith(FILE_PREFIX):
            continue
        node = _file_node(graph, dep[len(FILE_PREFIX):])
        if node is not None and node["id"] not in seen:
            seen.add(node["id"])
            nodes.append(node)
        edges.append(_edge(dep, file_id, "imports",
                           provenance=e.get("confidence", "EXTRACTED"),
                           source="code_graph", file=dep[len(FILE_PREFIX):],
                           line=e.get("line")))
    return _cap(nodes, edges)


def _trace_one(graph: dict, node_id: str, direction: str) -> tuple[list[dict], list[dict]]:
    """Depth-1 call neighbours of a symbol, via the code graph's own
    ``trace_calls`` (so the enricher and the query endpoint can never
    disagree about who calls whom). Only symbols present in the graph
    are returned — a module-level caller (``file:<rel>#<module>``) is
    not a symbol node, so it is not invented as one."""
    sid = _resolve_symbol(graph, node_id)
    result = trace_calls(graph, sid, direction=direction, depth=1)
    if result.get("error"):
        raise EnricherError(404, result["error"])
    nodes: list[dict] = []
    edges: list[dict] = []
    conf = {}
    for e in graph.get("edges", []):
        if e.get("type") == "calls":
            conf[(e.get("from"), e.get("to"))] = e.get("confidence", "EXTRACTED")
    for entry in result.get("nodes", []):
        other = entry["symbol"]
        if other == sid:
            continue
        node = _symbol_node(graph, other)
        if node is None:
            continue
        nodes.append(node)
        frm, to = (other, sid) if direction == "in" else (sid, other)
        # Delta edges use the knowledge-graph id scheme (``code:<sid>``),
        # matching the delta nodes — bare symbol ids would never join
        # to the graph the frontend already holds.
        edges.append(_edge(f"code:{frm}", f"code:{to}", "calls",
                           provenance=conf.get((frm, to), "EXTRACTED"),
                           source="code_graph"))
    return _cap(nodes, edges)


def symbol_callers(graph: dict, node_id: str) -> tuple[list[dict], list[dict]]:
    return _trace_one(graph, node_id, "in")


def symbol_callees(graph: dict, node_id: str) -> tuple[list[dict], list[dict]]:
    return _trace_one(graph, node_id, "out")


# ---------------------------------------------------- knowledge-graph enrichers

def entity_related(relations: list[dict], node_id: str) -> tuple[list[dict], list[dict]]:
    """Entities linked to this one by stored memory-graph relations.
    ``relations`` are ``memory.graph.relation_out`` dicts. A relation
    whose subject/object was superseded is never in the list — the
    caller passes the as-of-filtered rows, as the graph endpoint does."""
    name = node_id[len(ENTITY_PREFIX):]
    if not any(r.get("subject") == name or r.get("object") == name
               for r in relations or []):
        raise EnricherError(404, f"No such entity in graph: {node_id}")
    nodes: list[dict] = []
    edges: list[dict] = []
    seen: set[str] = set()
    for rel in relations or []:
        subj, obj = rel.get("subject", ""), rel.get("object", "")
        if name not in (subj, obj):
            continue
        other = obj if subj == name else subj
        if not other:
            continue
        other_id = f"ent:{other}"
        if other_id not in seen:
            seen.add(other_id)
            nodes.append({"id": other_id, "type": "entity", "label": other,
                          "metadata": {}, "source": "memory_graph",
                          "provenance": "EXTRACTED"})
        edge = _edge(f"ent:{subj}", f"ent:{obj}",
                     rel.get("predicate", "related"),
                     provenance="EXTRACTED", source="memory_graph")
        if rel.get("confidence") is not None:
            edge["confidence"] = rel["confidence"]
        if rel.get("source_ref"):
            edge["source_ref"] = rel["source_ref"]
        edges.append(edge)
    return _cap(nodes, edges)


async def entity_web_sources(node_id: str, search_fn=None) -> tuple[list[dict], list[dict]]:
    """Web pages about an entity, as ``source`` nodes. ``search_fn`` is
    injectable (defaults to ``websearch.web_search``) so tests can
    stub the network; each node carries the URL, title, snippet, and
    the query that produced it. Raises whatever the search raises —
    the dispatcher turns that into an ``errors`` entry, never a node."""
    name = node_id[len(ENTITY_PREFIX):]
    # Resolved through the module (not a direct import) so tests and
    # the route share one monkeypatch point:
    # ``backend.websearch.web_search``.
    search = search_fn if search_fn is not None else websearch.web_search
    results = await search(name, max_results=5)
    nodes: list[dict] = []
    edges: list[dict] = []
    seen: set[str] = set()
    for r in results or []:
        url = r.url if hasattr(r, "url") else r.get("url", "")
        title = r.title if hasattr(r, "title") else r.get("title", "")
        snippet = r.snippet if hasattr(r, "snippet") else r.get("snippet", "")
        if not url or f"source:{url}" in seen:
            continue
        seen.add(f"source:{url}")
        nodes.append({"id": f"source:{url}", "type": "source",
                      "label": (title or url)[:80],
                      "metadata": {"url": url, "title": title,
                                   "snippet": snippet, "query": name},
                      "source": f"web_search:{name}",
                      "provenance": "EXTRACTED"})
        edges.append(_edge(node_id, f"source:{url}", "source",
                           provenance="EXTRACTED",
                           source=f"web_search:{name}"))
    return _cap(nodes, edges)


# ------------------------------------------------------------- dispatcher

# enricher id -> (input kinds it accepts, sync fn | "web")
_SYNC: dict[str, object] = {
    "file_imports": file_imports,
    "file_dependents": file_dependents,
    "symbol_callers": symbol_callers,
    "symbol_callees": symbol_callees,
    "entity_related": entity_related,
}


def _accepts(enricher: Enricher, node_id: str) -> bool:
    kind = node_kind(node_id)
    return (kind in enricher.input_types
            or (kind == "symbol" and "file" in enricher.input_types))


async def run_enricher(enricher_id: str, node_id: str, *,
                       code_graph: dict | None = None,
                       relations: list[dict] | None = None,
                       search_fn=None) -> dict:
    """Run one enricher on one node and return its delta.

    Raises ``EnricherError`` (404/422) for an unknown enricher, an
    unknown node, or a node of the wrong type. A runtime failure of
    the enricher itself (e.g. the web search raising) is returned as
    ``errors`` with an EMPTY delta — the graph is never poisoned.
    """
    enricher = _BY_ID.get(enricher_id)
    if enricher is None:
        raise EnricherError(404, f"Unknown enricher: {enricher_id}")
    if node_kind(node_id) == "unknown":
        raise EnricherError(404, f"Unknown node: {node_id}")
    if not _accepts(enricher, node_id):
        accepted = [e.id for e in enrichers_for(node_id)]
        raise EnricherError(
            422,
            f"Enricher {enricher_id!r} does not accept node {node_id!r} "
            f"(type {node_kind(node_id)}). "
            + (f"Enrichers for this node: {', '.join(accepted)}."
               if accepted else
               f"No enrichers accept node type {node_kind(node_id)}."))
    try:
        if enricher_id == "entity_web_sources":
            nodes, edges = await entity_web_sources(node_id, search_fn)
        elif enricher_id == "entity_related":
            nodes, edges = entity_related(relations or [], node_id)
        else:
            fn = _SYNC[enricher_id]
            nodes, edges = fn(code_graph, node_id)  # type: ignore[operator]
    except EnricherError:
        raise
    except Exception as exc:  # noqa: BLE001 — surfaced, never raised
        return {"enricher": enricher_id, "node_id": node_id,
                "nodes": [], "edges": [], "added_nodes": 0, "added_edges": 0,
                "errors": [{"enricher": enricher_id, "error": str(exc)}],
                "note": f"{enricher.label} failed: {exc}"}
    note = (f"Added {len(nodes)} node(s), {len(edges)} connection(s)."
            if nodes or edges else
            f"No neighbours found for {node_id} via {enricher.label}.")
    return {"enricher": enricher_id, "node_id": node_id,
            "nodes": nodes, "edges": edges,
            "added_nodes": len(nodes), "added_edges": len(edges),
            "errors": [], "note": note}
