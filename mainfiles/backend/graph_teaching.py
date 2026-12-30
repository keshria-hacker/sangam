"""graph_teaching.py — teach-first graph layer (Phase 3 P3-62, #71 Understand-Anything, MIT, ideas only).

Adapts Egonex-AI/Understand-Anything's teaching layer ("graphs that
teach > graphs that impress") to Sangam's Python/JS graph stack. No
Understand-Anything code is copied and no branding is used.

Deterministic-structure / LLM-semantics split (D-P62-2) — the
architectural rule for everything in this module: graph structure
(nodes, edges, tour order, domain-membership candidates) is
deterministic from the indexed graph; the LLM supplies ONLY
plain-English notes, domain labels and per-node summaries, passed in
by the caller. With no model the tour/domain view degrades to
structure-only with an honest "notes unavailable" state — never
invented notes.

Pure functions over the code-graph dict shape
(``{"symbols", "edges", "file_nodes", "fingerprint", ...}`` from
:mod:`backend.code_graph`) and the unified knowledge-graph dict shape
(``{"nodes", "edges"}`` from :mod:`backend.knowledge_graph`) — no DB,
no network, no model calls in this module, so the whole layer is
unit-testable against real built graphs.
"""

from __future__ import annotations

import hashlib
import logging
from typing import Any

logger = logging.getLogger(__name__)

# The honesty rule (same as #9): an absent edge is never presented as
# proof of no relationship; a gap is shown as a gap.
ABSENCE_NOTE = (
    "An absent edge is not proof of no relationship — it only means "
    "the indexer did not resolve one. Gaps below are reported as gaps, "
    "not as proof that something does not exist."
)

DETAIL_LEVELS = ("overview", "standard", "deep")
# Overview shows domains + hubs only: the N highest-degree nodes.
OVERVIEW_HUB_COUNT = 8

# Layer keywords for the deterministic domain candidates (D-P62-2):
# membership candidates come from file paths, never from a model.
_LAYER_KEYWORDS = (
    ("api", "API"),
    ("service", "Service"),
    ("data", "Data"),
    ("model", "Data"),
    ("db", "Data"),
    ("ui", "UI"),
    ("frontend", "UI"),
    ("component", "UI"),
    ("util", "Utility"),
    ("helper", "Utility"),
)


def graph_snapshot_id(graph: dict) -> str:
    """Stable id for the graph snapshot a tour/domain view was computed
    from (D-P62-4/5): the fingerprint when present, else the sorted
    symbol ids. Two tours with the same snapshot id are comparable."""
    fp = graph.get("fingerprint") or {}
    if fp:
        material = "|".join(f"{k}:{v[2][:12]}" for k, v in sorted(fp.items()))
    else:
        material = "|".join(sorted((graph.get("symbols") or {}).keys()))
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:16]


# ------------------------------------------------------------------ tours
def _dependency_edges(graph: dict) -> list[tuple[str, str, str]]:
    """(dependent, dependency, kind) triples over graph nodes.

    ``calls``: the caller depends on the callee. ``imports``: the
    importer file depends on the imported file. ``contains``: a symbol
    depends on its file (the file is visited first). ``extends``: the
    subclass depends on the base. External ``module:`` import targets
    are not graph nodes and are skipped, never invented as nodes.
    """
    symbols = graph.get("symbols") or {}
    files = {n["id"] for n in graph.get("file_nodes") or []}
    out: list[tuple[str, str, str]] = []
    for e in graph.get("edges") or []:
        kind = e.get("type")
        frm, to = e.get("from"), e.get("to")
        if kind == "calls" and frm in symbols and to in symbols:
            out.append((frm, to, "calls"))
        elif kind == "imports" and frm in files and to in files:
            out.append((frm, to, "imports"))
        elif kind == "contains" and frm in files and to in symbols:
            out.append((to, frm, "contains"))
        elif kind == "extends" and frm in symbols and to in symbols:
            out.append((frm, to, "extends"))
    return out


def tour_order(graph: dict) -> dict:
    """Deterministic dependency-first order over the graph (D-P62-2).

    Kahn topological sort with a sorted ready set: the same graph
    always yields the same order. A dependency cycle cannot be ordered,
    so it is broken deterministically (alphabetically smallest node
    first) and recorded in ``cycle_breaks`` — never silently dropped.
    """
    symbols = graph.get("symbols") or {}
    files = {n["id"] for n in graph.get("file_nodes") or []}
    nodes = sorted(set(symbols) | files)
    deps = _dependency_edges(graph)
    # dependency -> dependents, and each node's dependency count.
    dependents: dict[str, list[str]] = {n: [] for n in nodes}
    dep_count: dict[str, int] = dict.fromkeys(nodes, 0)
    seen: set[tuple[str, str]] = set()
    for dependent, dependency, _kind in deps:
        if (dependent, dependency) in seen:
            continue
        seen.add((dependent, dependency))
        dependents[dependency].append(dependent)
        dep_count[dependent] += 1
    ready = sorted(n for n in nodes if dep_count[n] == 0)
    order: list[str] = []
    cycle_breaks: list[str] = []
    remaining = set(nodes)
    while remaining:
        if not ready:
            # Cycle: break it at the alphabetically smallest node left.
            nxt = sorted(remaining)[0]
            cycle_breaks.append(nxt)
            ready = [nxt]
        node = ready.pop(0)
        if node not in remaining:
            continue
        remaining.discard(node)
        order.append(node)
        for dep in sorted(dependents.get(node, [])):
            dep_count[dep] -= 1
            if dep_count[dep] == 0 and dep in remaining:
                ready.append(dep)
        ready.sort()
    return {"order": order, "cycle_breaks": cycle_breaks}


def _node_kind(graph: dict, node_id: str) -> str:
    if node_id.startswith("file:"):
        return "file"
    return (graph.get("symbols") or {}).get(node_id, {}).get("kind", "symbol")


def _edge_between(graph: dict, a: str, b: str) -> dict | None:
    """The (first, deterministic) edge linking a -> b, either way."""
    cands = [
        e
        for e in graph.get("edges") or []
        if (e.get("from") == a and e.get("to") == b) or (e.get("from") == b and e.get("to") == a)
    ]
    return sorted(cands, key=lambda e: (e.get("type", ""), str(e.get("to"))))[0] if cands else None


def build_tour(
    graph: dict,
    *,
    project: str | None = None,
    notes: dict[str, str] | None = None,
    max_stops: int = 200,
) -> dict:
    """A guided tour: dependency-ordered stops with plain-English notes.

    ``notes`` is the ONLY LLM part (D-P62-2): a ``{node_id: note}``
    mapping supplied by the caller. With no notes the tour is
    structure-only and every stop says so honestly
    (``note_available: False``) — notes are never invented here.
    """
    ordered = tour_order(graph)
    symbols = graph.get("symbols") or {}
    stops: list[dict] = []
    order = ordered["order"][:max_stops]
    for i, node_id in enumerate(order):
        sym = symbols.get(node_id) or {}
        note = (notes or {}).get(node_id)
        nxt = order[i + 1] if i + 1 < len(order) else None
        why_next = None
        if nxt is not None:
            edge = _edge_between(graph, node_id, nxt)
            if edge is not None:
                if edge.get("from") == node_id:
                    why_next = (
                        f"Next: {nxt} — this {edge.get('type')} "
                        f"{'it' if edge.get('type') != 'contains' else 'its file'}."
                    )
                else:
                    why_next = f"Next: {nxt} — it {edge.get('type')} this."
            else:
                why_next = f"Next: {nxt} — next in dependency order."
        stops.append(
            {
                "node": node_id,
                "kind": _node_kind(graph, node_id),
                "file": sym.get("file") or (node_id[5:] if node_id.startswith("file:") else None),
                "line": sym.get("line"),
                "note": note,
                "note_available": note is not None,
                "why_next": why_next,
                "concepts": concept_callouts(node_id, sym),
            }
        )
    snapshot = graph_snapshot_id(graph)
    return {
        "project": project or "workspace",
        "basis": {
            "graph_snapshot": snapshot,
            "edge_kinds": ["calls", "imports", "contains", "extends"],
            "node_count": len(ordered["order"]),
            "stop_count": len(stops),
            "cycle_breaks": ordered["cycle_breaks"],
        },
        "notes_available": bool(notes),
        "notes_unavailable_reason": (
            None
            if notes
            else "No model supplied notes for this tour — stops are "
            "structure-only. Generate with notes to add plain-English "
            "explanations."
        ),
        "stops": stops,
    }


def tour_markdown(tour: dict, *, previous_document_id: str | None = None) -> str:
    """The tour as a Library document (D-P62-4): stops, order basis and
    graph snapshot, so a re-generated tour is comparable to the old one.
    """
    lines = [f"# Guided tour — {tour.get('project', 'workspace')}", ""]
    basis = tour.get("basis") or {}
    lines.append(
        f"Graph snapshot: `{basis.get('graph_snapshot')}` · "
        f"{basis.get('stop_count')} stops · "
        f"order: dependency-first ({', '.join(basis.get('edge_kinds') or [])})."
    )
    if previous_document_id:
        lines.append(f"Previous tour: Library document `{previous_document_id}`.")
    if basis.get("cycle_breaks"):
        lines.append(f"Dependency cycles broken at: {', '.join(basis['cycle_breaks'])}.")
    if not tour.get("notes_available"):
        lines.append("")
        lines.append(
            "> Notes unavailable — this tour is structure-only. "
            "Re-generate with notes for plain-English explanations."
        )
    lines.append("")
    for i, stop in enumerate(tour.get("stops") or [], start=1):
        lines.append(f"## {i}. `{stop['node']}`")
        if stop.get("file"):
            loc = stop["file"]
            if stop.get("line"):
                loc += f":{stop['line']}"
            lines.append(f"*{stop.get('kind', '')} — {loc}*")
        if stop.get("note"):
            lines.append("")
            lines.append(stop["note"])
        elif not tour.get("notes_available"):
            lines.append("")
            lines.append("*Note unavailable (structure-only tour).*")
        if stop.get("why_next"):
            lines.append("")
            lines.append(stop["why_next"])
        lines.append("")
    return "\n".join(lines).strip() + "\n"


# ------------------------------------------------------------------ domains
def _layer_for_path(path: str) -> str | None:
    lowered = path.lower()
    for keyword, layer in _LAYER_KEYWORDS:
        if keyword in lowered:
            return layer
    return None


def compute_domains(graph: dict, *, label_fn: Any | None = None) -> dict:
    """Group graph nodes into business domains/flows (D-P62-5).

    Membership candidates are deterministic from structure: the
    top-level directory of each file, plus an architectural-layer
    grouping from path keywords. ``label_fn`` (the LLM part) supplies
    only the display label for a candidate; without it the label is
    derived from the candidate key. A domain with no supporting nodes
    is dropped at computation time and counted, never rendered empty.
    """
    symbols = graph.get("symbols") or {}
    files = [n["path"] for n in graph.get("file_nodes") or []]
    snapshot = graph_snapshot_id(graph)
    # node -> file, for evidence.
    node_file: dict[str, str] = {}
    for sid, sym in symbols.items():
        node_file[sid] = sym.get("file", "")
    for f in files:
        node_file[f"file:{f}"] = f
    # Candidates: directory -> nodes, layer -> nodes.
    candidates: dict[tuple[str, str], set[str]] = {}
    for node_id, path in node_file.items():
        if not path:
            continue
        top = path.split("/", 1)[0] or "(root)"
        candidates.setdefault(("directory", top), set()).add(node_id)
        layer = _layer_for_path(path)
        if layer:
            candidates.setdefault(("layer", layer), set()).add(node_id)
    edges = graph.get("edges") or []
    domains: list[dict] = []
    dropped_empty = 0
    for kind, key in sorted(candidates):
        members = sorted(candidates[(kind, key)])
        if not members:
            dropped_empty += 1
            logger.info("graph_teaching: dropping empty domain %s:%s", kind, key)
            continue
        member_set = set(members)
        supporting_edges = sorted(
            {
                f"{e.get('from')}->{e.get('to')}:{e.get('type')}"
                for e in edges
                if e.get("from") in member_set and e.get("to") in member_set
            }
        )
        label = None
        label_source = "deterministic"
        declined = False
        if label_fn is not None:
            try:
                label = label_fn({"kind": kind, "key": key, "nodes": members})
                declined = not label
            except Exception:  # noqa: BLE001 — a failing labeller degrades to the derived label
                label = None
            if declined:
                # The labeller declined to label this candidate: drop
                # the domain rather than render it with an invented
                # label (D-P62-5 — a domain is never shown empty or
                # unlabelled).
                dropped_empty += 1
                logger.info("graph_teaching: dropping unlabelled domain %s:%s", kind, key)
                continue
        derived = key if kind == "directory" else f"{key} layer"
        if label and label != derived:
            label_source = "model"
        if not label:
            label = derived
        domains.append(
            {
                "id": f"{kind}:{key}",
                "label": label,
                "label_source": label_source,
                "basis": kind,
                "key": key,
                "evidence": {"nodes": members, "edges": supporting_edges},
                "node_count": len(members),
                "edge_count": len(supporting_edges),
                "snapshot": snapshot,
            }
        )
    return {"domains": domains, "snapshot": snapshot, "dropped_empty": dropped_empty}


def domain_payload(graph: dict, domains: list[dict]) -> dict:
    """The domain view as a horizontal graph (D-P62-5): domains as
    columns laid out left-to-right in dependency order, with the
    cross-domain edges between them. Columns a domain depends on come
    first (dependencies on the left)."""
    node_domain: dict[str, str] = {}
    for d in domains:
        for node_id in (d.get("evidence") or {}).get("nodes", []):
            node_domain.setdefault(node_id, d["id"])
    # Domain-level dependency: domain X depends on Y when an edge runs
    # from a node in X to a node in Y.
    dep_pairs: set[tuple[str, str]] = set()
    cross: dict[tuple[str, str], dict] = {}
    for e in graph.get("edges") or []:
        a, b = node_domain.get(e.get("from")), node_domain.get(e.get("to"))
        if a and b and a != b:
            dep_pairs.add((a, b))
            key = (a, b)
            slot = cross.setdefault(
                key, {"from_domain": a, "to_domain": b, "types": set(), "count": 0}
            )
            slot["types"].add(e.get("type", ""))
            slot["count"] += 1
    # Order domains dependency-first (same Kahn shape as tours).
    ids = [d["id"] for d in domains]
    dependents: dict[str, list[str]] = {i: [] for i in ids}
    dep_count: dict[str, int] = dict.fromkeys(ids, 0)
    for dependent, dependency in dep_pairs:
        if dependent in dep_count and dependency in dep_count:
            dependents[dependency].append(dependent)
            dep_count[dependent] += 1
    ready = sorted(i for i in ids if dep_count[i] == 0)
    order: list[str] = []
    remaining = set(ids)
    while remaining:
        if not ready:
            ready = [sorted(remaining)[0]]
        node = ready.pop(0)
        if node not in remaining:
            continue
        remaining.discard(node)
        order.append(node)
        for dep in sorted(dependents.get(node, [])):
            dep_count[dep] -= 1
            if dep_count[dep] == 0 and dep in remaining:
                ready.append(dep)
        ready.sort()
    by_id = {d["id"]: d for d in domains}
    return {
        "orientation": "horizontal",
        "columns": [
            {"domain": by_id[i], "nodes": (by_id[i].get("evidence") or {}).get("nodes", [])}
            for i in order
            if i in by_id
        ],
        "edges": [
            {
                "from_domain": c["from_domain"],
                "to_domain": c["to_domain"],
                "types": sorted(c["types"]),
                "count": c["count"],
            }
            for c in sorted(cross.values(), key=lambda c: (c["from_domain"], c["to_domain"]))
        ],
        "snapshot": (domains[0].get("snapshot") if domains else graph_snapshot_id(graph)),
    }


# ------------------------------------------------------------------ detail levels
def derive_summary(node: dict) -> str:
    """Deterministic per-node summary from structure only (deep level
    without a model): kind + location + signature, never invented
    prose."""
    meta = node.get("metadata") or {}
    kind = meta.get("kind") or node.get("type") or "node"
    loc = meta.get("file") or ""
    if meta.get("line"):
        loc += f":{meta['line']}"
    sig = meta.get("signature") or ""
    parts = [str(kind)]
    if loc:
        parts.append(f"in {loc}")
    if sig:
        parts.append(f"— {sig}")
    return " ".join(parts)


def apply_detail_level(
    nodes: list[dict],
    edges: list[dict],
    level: str,
    *,
    summaries: dict[str, str] | None = None,
    domains: list[dict] | None = None,
) -> dict:
    """Filter/annotate a knowledge-graph payload by detail level.

    overview — domains + hubs only (the highest-degree nodes);
    standard — the graph as loaded; deep — standard plus a per-node
    summary and an edge label on every edge. The switch is
    user-controlled (the frontend persists it per view); the backend
    takes the level as a parameter and never picks one by role.
    Raises ValueError on an unknown level.
    """
    if level not in DETAIL_LEVELS:
        raise ValueError(f"unknown detail level: {level!r} (expected one of {DETAIL_LEVELS})")
    if level == "standard":
        return {
            "level": level,
            "nodes": nodes,
            "edges": edges,
            "note": "Standard detail: the full graph.",
        }
    if level == "overview":
        degree: dict[str, int] = {}
        for e in edges:
            degree[e.get("from")] = degree.get(e.get("from"), 0) + 1
            degree[e.get("to")] = degree.get(e.get("to"), 0) + 1
        ranked = sorted(nodes, key=lambda n: (-degree.get(n.get("id"), 0), n.get("id", "")))
        hubs = {n.get("id") for n in ranked[:OVERVIEW_HUB_COUNT]}
        domain_ids = {d.get("id") for d in (domains or [])}
        keep = {
            n.get("id")
            for n in nodes
            if n.get("id") in hubs or n.get("type") == "wing" or n.get("id") in domain_ids
        }
        kept_nodes = [n for n in nodes if n.get("id") in keep]
        kept_edges = [e for e in edges if e.get("from") in keep and e.get("to") in keep]
        return {
            "level": level,
            "nodes": kept_nodes,
            "edges": kept_edges,
            "hub_ids": sorted(hubs),
            "note": (
                f"Overview: {len(kept_nodes)} of {len(nodes)} nodes "
                f"(hubs + groups only). Switch to Standard or Deep for the full graph."
            ),
        }
    # deep
    out_nodes = []
    for n in nodes:
        copy = dict(n)
        copy["summary"] = (summaries or {}).get(n.get("id")) or derive_summary(n)
        out_nodes.append(copy)
    out_edges = []
    for e in edges:
        copy = dict(e)
        copy["label"] = e.get("type") or ""
        if e.get("provenance"):
            copy["label"] += f" ({e['provenance']})"
        out_edges.append(copy)
    return {
        "level": level,
        "nodes": out_nodes,
        "edges": out_edges,
        "note": "Deep detail: per-node summaries and edge labels added.",
    }


# ------------------------------------------------------------------ reviewer
def _stale_fingerprint_findings(
    graph: dict, *, live_fingerprint: dict | None, drift: dict | None
) -> tuple[list[dict], list[dict]]:
    """Stale-fingerprint findings/gaps for :func:`review_graph`.

    ``drift`` (from ``probe_fingerprint``) is the preferred input: it
    names added/removed/changed files. A raw ``live_fingerprint`` is
    diffed by key set instead. With neither, freshness is a gap, not
    a finding — the check could not run.
    """
    fingerprint = graph.get("fingerprint") or {}
    if drift is not None:
        stale = (
            (drift.get("added") or []) + (drift.get("removed") or []) + (drift.get("changed") or [])
        )
        if not stale:
            return [], []
        return [
            {
                "type": "stale_fingerprint",
                "severity": "warning",
                "detail": (
                    f"{len(stale)} file(s) changed since this graph was built "
                    f"({len(drift.get('added') or [])} added, "
                    f"{len(drift.get('removed') or [])} removed, "
                    f"{len(drift.get('changed') or [])} changed). "
                    f"Rebuild for a fresh graph."
                ),
                "files": sorted(stale)[:20],
            }
        ], []
    if live_fingerprint is None:
        return [], [
            {
                "type": "stale_check_unavailable",
                "detail": "No live fingerprint was supplied, so fingerprint "
                "freshness could not be checked in this run.",
            }
        ]
    stale = sorted(set(fingerprint) ^ set(live_fingerprint))
    if not stale:
        return [], []
    return [
        {
            "type": "stale_fingerprint",
            "severity": "warning",
            "detail": f"{len(stale)} file(s) differ between the stored and live fingerprints.",
            "files": stale[:20],
        }
    ], []


def review_graph(
    graph: dict, *, live_fingerprint: dict | None = None, drift: dict | None = None
) -> dict:
    """Graph-reviewer integrity check (D-P62-2 honesty rule).

    Finds dangling edges, orphaned nodes, nodes with no source and
    stale fingerprints, and reports the gaps honestly — a gap is shown
    as a gap, never as proof of absence (see ABSENCE_NOTE). External
    ``module:`` import targets are not dangling: they are third-party
    modules the indexer deliberately does not resolve.
    """
    symbols = graph.get("symbols") or {}
    file_ids = {n["id"] for n in graph.get("file_nodes") or []}
    file_paths = {n.get("path") for n in graph.get("file_nodes") or []}
    fingerprint = graph.get("fingerprint") or {}
    findings: list[dict] = []
    gaps: list[dict] = []
    external_imports = 0
    # Edge endpoints that exist (symbols, files, module pseudo-nodes).
    # OBS-01: endpoints of calls/extends edges, collected in the same
    # single pass — the orphan check below used to rescan all edges
    # per symbol (quadratic; ~19 s on the real graph).
    call_incident: set = set()
    for e in graph.get("edges") or []:
        frm, to, kind = e.get("from"), e.get("to"), e.get("type")
        if kind == "imports" and isinstance(to, str) and to.startswith("module:"):
            external_imports += 1
            continue
        if kind == "calls" and to not in symbols:
            findings.append(
                {
                    "type": "dangling_edge",
                    "severity": "error",
                    "edge": {"from": frm, "to": to, "type": kind},
                    "detail": f"calls edge points at {to!r}, which is not a symbol in the graph.",
                }
            )
        elif kind == "contains" and frm not in file_ids:
            findings.append(
                {
                    "type": "dangling_edge",
                    "severity": "error",
                    "edge": {"from": frm, "to": to, "type": kind},
                    "detail": f"contains edge starts at {frm!r}, which is not a file node.",
                }
            )
        elif kind == "extends" and to not in symbols:
            findings.append(
                {
                    "type": "dangling_edge",
                    "severity": "error",
                    "edge": {"from": frm, "to": to, "type": kind},
                    "detail": f"extends edge points at {to!r}, which is not a symbol in the graph.",
                }
            )
        if kind in ("calls", "extends"):
            call_incident.add(frm)
            call_incident.add(to)
    # Orphans: symbols with no incident edge other than their contains edge.
    for sid, sym in symbols.items():
        if sid not in call_incident:
            findings.append(
                {
                    "type": "orphan_node",
                    "severity": "info",
                    "node": sid,
                    "detail": (
                        "No calls or extends edge touches this symbol — "
                        "it may be dead code, an entry point, or simply "
                        "uncalled in the indexed tree. A candidate only; "
                        "nothing is deleted."
                    ),
                }
            )
        if sym.get("file") not in file_paths:
            findings.append(
                {
                    "type": "node_without_source",
                    "severity": "error",
                    "node": sid,
                    "detail": f"Symbol claims file {sym.get('file')!r}, which has no file node.",
                }
            )
    for fpath in file_paths:
        if fingerprint and fpath not in fingerprint:
            findings.append(
                {
                    "type": "node_without_source",
                    "severity": "warning",
                    "node": f"file:{fpath}",
                    "detail": "File node has no fingerprint entry — its freshness cannot be checked.",
                }
            )
    # Stale fingerprints: compare the stored fingerprint with the live tree.
    stale_findings, stale_gaps = _stale_fingerprint_findings(
        graph, live_fingerprint=live_fingerprint, drift=drift
    )
    findings.extend(stale_findings)
    gaps.extend(stale_gaps)
    return {
        "clean": not findings,
        "findings": findings,
        "gaps": gaps,
        "absence_note": ABSENCE_NOTE,
        "counts": {
            "symbols": len(symbols),
            "files": len(file_ids),
            "edges": len(graph.get("edges") or []),
            "external_imports": external_imports,
            "findings": len(findings),
            "dangling_edges": sum(1 for f in findings if f["type"] == "dangling_edge"),
            "orphans": sum(1 for f in findings if f["type"] == "orphan_node"),
            "nodes_without_source": sum(1 for f in findings if f["type"] == "node_without_source"),
            "stale_fingerprints": sum(1 for f in findings if f["type"] == "stale_fingerprint"),
        },
        "snapshot": graph_snapshot_id(graph),
    }


# ------------------------------------------------------------------ mind map
def mind_map_from_knowledge(kg: dict) -> dict:
    """Mind-map view for a Knowledge collection (D-P62-1): the unified
    knowledge graph rendered as an explorable concept graph. Concept
    nodes are entities, documents and memories; edges are the
    relationships the graph already holds. Read-only: this payload
    never edits the graph store."""
    nodes: list[dict] = []
    for n in kg.get("nodes") or []:
        if n.get("type") not in ("entity", "document", "memory", "section"):
            continue
        nodes.append(
            {
                "id": n.get("id"),
                "label": n.get("label") or n.get("id"),
                "kind": n.get("type"),
                "metadata": n.get("metadata") or {},
            }
        )
    keep = {n["id"] for n in nodes}
    edges = [
        {
            "from": e.get("from"),
            "to": e.get("to"),
            "type": e.get("type"),
            "provenance": e.get("provenance"),
        }
        for e in kg.get("edges") or []
        if e.get("from") in keep and e.get("to") in keep
    ]
    # Concepts with no edges are still shown (a collection of one
    # concept is a valid mind map); the UI groups them as roots.
    linked = {e["from"] for e in edges} | {e["to"] for e in edges}
    roots = sorted(n["id"] for n in nodes if n["id"] not in linked)
    return {
        "read_only": True,
        "nodes": nodes,
        "edges": edges,
        "roots": roots,
        "stats": {
            "concepts": len(nodes),
            "relationships": len(edges),
            "entities": sum(1 for n in nodes if n["kind"] == "entity"),
            "documents": sum(1 for n in nodes if n["kind"] == "document"),
            "memories": sum(1 for n in nodes if n["kind"] == "memory"),
        },
        "note": "Read-only concept graph from the Knowledge graph store. "
        "Concepts with no relationships are listed as roots.",
    }


# ------------------------------------------------- language-concept callouts
# P3-76 (D-P3-76-5b): deterministic, evidence-based. A callout appears
# only when the concept token actually occurs in the node's id, kind
# or signature — never as generic decoration.
_CONCEPTS: tuple[tuple[str, tuple[str, ...], str], ...] = (
    ("decorator", ("decorator", "wrapper", "wraps"),
     "A decorator wraps a function to add behaviour (logging, auth, "
     "caching) without changing the function itself."),
    ("closure", ("closure", "make_", "factory"),
     "A closure is a function that remembers variables from the scope "
     "where it was created, even after that scope has finished."),
    ("generics", ("generic", "typevar", "protocol"),
     "Generics let one implementation work over many types while "
     "keeping type checking — the type is a parameter, not hardcoded."),
    ("async", ("async", "await", "coroutine"),
     "Async code pauses at await points so other work can run; it is "
     "cooperative concurrency, not threads."),
    ("generator", ("generator", "yield", "iter_"),
     "A generator produces values lazily one at a time with yield, "
     "instead of building the whole list in memory."),
    ("context manager", ("contextmanager", "context_manager", "__enter__", "__exit__"),
     "A context manager guarantees setup/teardown pairing (open/close, "
     "lock/unlock) via the with statement, even on error."),
    ("dataclass", ("dataclass",),
     "A dataclass generates __init__/__repr__/__eq__ from field "
     "declarations — a plain data holder without boilerplate."),
    ("recursion", ("recursive", "recursion"),
     "Recursion solves a problem by calling itself on a smaller "
     "piece, until a base case stops the descent."),
    ("dependency injection", ("inject", "provider", "factory"),
     "Dependency injection passes collaborators in from outside "
     "instead of constructing them inside, which makes swapping and "
     "testing easier."),
)


def concept_callouts(node_id: str, symbol: dict | None = None) -> list[dict]:
    """Concept callouts evidenced by this node's own text."""
    symbol = symbol or {}
    haystack = " ".join(str(symbol.get(k) or "") for k in
                        ("kind", "signature", "name", "file")).lower()
    haystack += " " + node_id.lower()
    out = []
    for concept, tokens, explanation in _CONCEPTS:
        evidence = next((t for t in tokens if t in haystack), None)
        if evidence:
            out.append({"concept": concept, "explanation": explanation,
                        "evidence": evidence})
    return out
