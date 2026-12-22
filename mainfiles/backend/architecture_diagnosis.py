"""Architecture diagnosis over Sangam's code graph (Phase D P3-70).

Deterministic, model-free structural diagnosis computed from the
existing code graph (``code_graph.build_graph`` output):

* dependency cycles — strongly connected components of the file-level
  import graph (iterative Tarjan), each cycle listing the import edges
  that close it with ``file:line`` evidence;
* coupling — per-file fan-in / fan-out over distinct files and the
  instability ratio fan_out / (fan_in + fan_out), plus the most
  coupled file pairs (imports + cross-file calls) with sample
  evidence lines;
* hotspots — symbols by distinct caller+callee degree and files by
  cross-file degree + symbol count, each linked to source;
* layer breaks — a lower layer importing or calling a higher one,
  reported with the exact source line. Layers are ordered high->low
  and matched as a path prefix or a whole path segment; files matching
  no layer are listed as unlayered, never assigned by guessing.

Everything here is a pure function of the graph dict: same graph in,
same diagnosis out. Only resolved graph edges count — ambiguous and
unresolved calls were already dropped (and counted) at graph build
time, and those counts are surfaced in ``limitations`` so an absent
finding is never presented as proof of absence. External modules
(``module:...`` import targets) are excluded from cycles/coupling and
counted in the limitations.

Also home to :func:`one_page_explainer`, the conclusion-first,
claims-cited one-page format; the diagnosis response embeds one built
from its own findings, every claim cited to ``file:line``.
"""
from __future__ import annotations

# Sangam-shaped default layers, high -> low. A file's layer is the
# first entry matching a path prefix or a whole path segment, so
# "mainfiles/backend/api_routes/x.py" is api_routes (not backend) and
# "mainfiles/frontend/js/app.js" is frontend. Callers diagnosing a
# differently-shaped codebase pass their own ordered list.
DEFAULT_LAYERS = ["frontend", "api_routes", "backend"]

MAX_CYCLE_EDGES = 50
MAX_PAIR_EVIDENCE = 5
ONE_PAGE_WORD_BUDGET = 500


# ------------------------------------------------------------------ helpers
def _file_edges(graph: dict) -> tuple[dict[str, set[str]], list[dict], int]:
    """File-level import graph.

    Returns (adjacency file -> {imported files}, import edge records
    with source lines, external import count). Self-imports are kept
    in the adjacency (a file importing itself is a 1-cycle)."""
    adjacency: dict[str, set[str]] = {}
    records: list[dict] = []
    external = 0
    for node in graph.get("file_nodes") or []:
        adjacency.setdefault(node["path"], set())
    for sym in (graph.get("symbols") or {}).values():
        adjacency.setdefault(sym["file"], set())
    for edge in graph.get("edges") or []:
        if edge.get("type") != "imports":
            continue
        src = edge.get("file")
        dst = edge.get("to") or ""
        if not src:
            continue
        adjacency.setdefault(src, set())
        if not dst.startswith("file:"):
            external += 1
            continue
        target = dst[len("file:"):]
        adjacency.setdefault(target, set())
        adjacency[src].add(target)
        records.append({"from_file": src, "to_file": target,
                        "file": src, "line": edge.get("line")})
    return adjacency, records, external


def _strongly_connected(adjacency: dict[str, set[str]]) -> list[list[str]]:
    """Iterative Tarjan SCC, deterministic (sorted nodes/neighbours)."""
    index_counter = [0]
    index: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    on_stack: set[str] = set()
    stack: list[str] = []
    components: list[list[str]] = []

    for root in sorted(adjacency):
        if root in index:
            continue
        work: list[tuple[str, object]] = [(root, iter(sorted(adjacency[root])))]
        index[root] = lowlink[root] = index_counter[0]
        index_counter[0] += 1
        stack.append(root)
        on_stack.add(root)
        while work:
            node, neighbours = work[-1]
            advanced = False
            for nxt in neighbours:  # type: ignore[union-attr]
                if nxt not in index:
                    index[nxt] = lowlink[nxt] = index_counter[0]
                    index_counter[0] += 1
                    stack.append(nxt)
                    on_stack.add(nxt)
                    work.append((nxt, iter(sorted(adjacency.get(nxt, ())))))
                    advanced = True
                    break
                if nxt in on_stack:
                    lowlink[node] = min(lowlink[node], index[nxt])
            if advanced:
                continue
            work.pop()
            if work:
                parent = work[-1][0]
                lowlink[parent] = min(lowlink[parent], lowlink[node])
            if lowlink[node] == index[node]:
                component = []
                while True:
                    member = stack.pop()
                    on_stack.discard(member)
                    component.append(member)
                    if member == node:
                        break
                components.append(sorted(component))
    return components


def _cycles(adjacency: dict[str, set[str]], records: list[dict]) -> list[dict]:
    cycles = []
    for component in _strongly_connected(adjacency):
        members = set(component)
        is_cycle = len(component) > 1 or component[0] in adjacency.get(component[0], set())
        if not is_cycle:
            continue
        edges = [r for r in records
                 if r["from_file"] in members and r["to_file"] in members]
        edges.sort(key=lambda r: (r["from_file"], r["to_file"], r["line"] or 0))
        cycles.append({
            "files": component,
            "size": len(component),
            "edges": edges[:MAX_CYCLE_EDGES],
            "edges_truncated": len(edges) > MAX_CYCLE_EDGES,
            "note": ("These files import each other in a cycle; none can be "
                     "loaded, tested or replaced without the others."),
        })
    cycles.sort(key=lambda c: (-c["size"], c["files"]))
    return cycles


def _cross_file_calls(graph: dict) -> list[dict]:
    """Resolved calls whose caller and callee live in different files."""
    symbols = graph.get("symbols") or {}
    out = []
    for edge in graph.get("edges") or []:
        if edge.get("type") != "calls":
            continue
        caller = symbols.get(edge.get("from") or "")
        callee = symbols.get(edge.get("to") or "")
        if not caller or not callee or caller["file"] == callee["file"]:
            continue
        out.append({"from_file": caller["file"], "to_file": callee["file"],
                    "from_symbol": edge["from"], "to_symbol": edge["to"],
                    "file": edge.get("file") or caller["file"],
                    "line": edge.get("line")})
    return out


def _coupling(adjacency: dict[str, set[str]], records: list[dict],
              calls: list[dict], top_n: int) -> dict:
    fan_out: dict[str, set[str]] = {f: set(t) - {f} for f, t in adjacency.items()}
    fan_in: dict[str, set[str]] = {f: set() for f in adjacency}
    for src, targets in fan_out.items():
        for target in targets:
            fan_in.setdefault(target, set()).add(src)
    files = []
    for path in sorted(adjacency):
        out_n, in_n = len(fan_out.get(path, ())), len(fan_in.get(path, ()))
        if not out_n and not in_n:
            continue
        files.append({
            "file": path, "fan_out": out_n, "fan_in": in_n,
            "instability": round(out_n / (out_n + in_n), 3) if (out_n + in_n) else 0.0,
            "depends_on": sorted(fan_out.get(path, ()))[:top_n],
            "depended_on_by": sorted(fan_in.get(path, ()))[:top_n],
        })
    files.sort(key=lambda f: (-(f["fan_in"] + f["fan_out"]), f["file"]))

    pair_counts: dict[tuple[str, str], dict] = {}
    for record in records:
        if record["from_file"] == record["to_file"]:
            continue
        key = (record["from_file"], record["to_file"])
        pair = pair_counts.setdefault(key, {"imports": 0, "calls": 0, "evidence": []})
        pair["imports"] += 1
        if len(pair["evidence"]) < MAX_PAIR_EVIDENCE:
            pair["evidence"].append({"file": record["file"], "line": record["line"],
                                     "kind": "import"})
    for call in calls:
        key = (call["from_file"], call["to_file"])
        pair = pair_counts.setdefault(key, {"imports": 0, "calls": 0, "evidence": []})
        pair["calls"] += 1
        if len(pair["evidence"]) < MAX_PAIR_EVIDENCE:
            pair["evidence"].append({"file": call["file"], "line": call["line"],
                                     "kind": "call",
                                     "from_symbol": call["from_symbol"],
                                     "to_symbol": call["to_symbol"]})
    pairs = [{"from_file": src, "to_file": dst, **data,
              "weight": data["imports"] + data["calls"]}
             for (src, dst), data in pair_counts.items()]
    pairs.sort(key=lambda p: (-p["weight"], p["from_file"], p["to_file"]))
    return {"files": files[:top_n], "pairs": pairs[:top_n]}


def _hotspots(graph: dict, adjacency: dict[str, set[str]],
              calls: list[dict], top_n: int) -> dict:
    symbols = graph.get("symbols") or {}
    callers: dict[str, set[str]] = {}
    callees: dict[str, set[str]] = {}
    for edge in graph.get("edges") or []:
        if edge.get("type") != "calls":
            continue
        if edge.get("from") in symbols and edge.get("to") in symbols:
            callees.setdefault(edge["from"], set()).add(edge["to"])
            callers.setdefault(edge["to"], set()).add(edge["from"])
    symbol_rows = []
    for sid, sym in symbols.items():
        in_n = len(callers.get(sid, ()))
        out_n = len(callees.get(sid, ()))
        if not in_n and not out_n:
            continue
        symbol_rows.append({
            "symbol": sid, "name": sym.get("name"), "kind": sym.get("kind"),
            "file": sym["file"], "line": sym.get("line"),
            "callers": in_n, "callees": out_n, "degree": in_n + out_n,
        })
    symbol_rows.sort(key=lambda s: (-s["degree"], s["symbol"]))

    symbol_count: dict[str, int] = {}
    for sym in symbols.values():
        symbol_count[sym["file"]] = symbol_count.get(sym["file"], 0) + 1
    cross_degree: dict[str, set[str]] = {f: set() for f in adjacency}
    for call in calls:
        cross_degree.setdefault(call["from_file"], set()).add(call["to_file"])
        cross_degree.setdefault(call["to_file"], set()).add(call["from_file"])
    file_rows = []
    for path in sorted(adjacency):
        degree = len(cross_degree.get(path, ()))
        count = symbol_count.get(path, 0)
        if not degree and not count:
            continue
        file_rows.append({"file": path, "cross_file_degree": degree,
                          "symbols": count, "score": degree + count})
    file_rows.sort(key=lambda f: (-f["score"], f["file"]))
    return {"symbols": symbol_rows[:top_n], "files": file_rows[:top_n]}


def _layer_of(path: str, layers: list[str]) -> int | None:
    segments = path.split("/")
    for i, raw_layer in enumerate(layers):
        layer = raw_layer.strip("/")
        if not layer:
            continue
        if path == layer or path.startswith(layer + "/"):
            return i
        if "/" not in layer and layer in segments:
            return i
    return None


def _layer_breaks(graph: dict, records: list[dict], calls: list[dict],
                  layers: list[str]) -> dict:
    breaks: list[dict] = []
    unlayered: set[str] = set()

    def check(edge: dict) -> None:
        src_file, dst_file = edge["from_file"], edge["to_file"]
        src_layer = _layer_of(src_file, layers)
        dst_layer = _layer_of(dst_file, layers)
        if src_layer is None:
            unlayered.add(src_file)
        if dst_layer is None:
            unlayered.add(dst_file)
        if src_layer is not None and dst_layer is not None and dst_layer < src_layer:
            breaks.append({
                "from_file": src_file, "to_file": dst_file,
                "kind": edge["kind"], "file": src_file, "line": edge["line"],
                "from_layer": layers[src_layer], "to_layer": layers[dst_layer],
                "from_symbol": edge.get("from_symbol"),
                "to_symbol": edge.get("to_symbol"),
                "note": (f"Lower layer '{layers[src_layer]}' depends upward "
                         f"on '{layers[dst_layer]}'."),
            })

    for record in records:
        if record["from_file"] != record["to_file"]:
            check({**record, "kind": "import"})
    for call in calls:
        check({**call, "kind": "call"})
    breaks.sort(key=lambda b: (b["from_file"], b["line"] or 0, b["to_file"]))
    return {"layers": layers, "breaks": breaks, "break_count": len(breaks),
            "unlayered_files": sorted(unlayered)}


# ------------------------------------------------------------------ explainer
def one_page_explainer(title: str, conclusion: str, claims: list[dict],
                       word_budget: int = ONE_PAGE_WORD_BUDGET) -> dict:
    """Conclusion-first one-page explainer; every claim cited.

    ``claims`` is ``[{text, citations: [str, ...]}]``. A claim without
    at least one citation raises ``ValueError`` — an uncited claim is
    rejected, never silently printed (same discipline as the research
    report gate). Claims beyond the word budget are dropped and the
    truncation is stated, with the dropped count.
    """
    if not (conclusion or "").strip():
        raise ValueError("one-page explainer needs a conclusion")
    kept: list[dict] = []
    words = len(conclusion.split())
    dropped = 0
    for claim in claims or []:
        text = (claim.get("text") or "").strip()
        citations = [str(c) for c in (claim.get("citations") or []) if str(c).strip()]
        if not text:
            continue
        if not citations:
            raise ValueError(f"uncited claim rejected: {text[:80]!r}")
        claim_words = len(text.split())
        if kept and words + claim_words > word_budget:
            dropped += 1
            continue
        words += claim_words
        kept.append({"text": text, "citations": citations})
    lines = [f"# {title}", "", f"**Conclusion:** {conclusion.strip()}", ""]
    for claim in kept:
        cites = " ".join(f"[{c}]" for c in claim["citations"])
        lines.append(f"- {claim['text']} {cites}")
    if dropped:
        lines += ["", f"_{dropped} further cited claim(s) omitted to stay "
                      f"within one page ({word_budget} words)._"]
    return {"title": title, "conclusion": conclusion.strip(), "claims": kept,
            "word_count": words, "word_budget": word_budget,
            "claims_dropped_for_budget": dropped,
            "markdown": "\n".join(lines) + "\n"}


def _diagnosis_explainer(result: dict) -> dict:
    cycles = result["cycles"]
    breaks = result["layer_breaks"]["breaks"]
    hotspots = result["hotspots"]["symbols"]
    pairs = result["coupling"]["pairs"]
    if cycles or breaks:
        conclusion = (f"{len(cycles)} dependency cycle(s) and {len(breaks)} "
                      f"layer break(s) need attention; everything else is "
                      f"ranked below by coupling and degree.")
    else:
        conclusion = ("No dependency cycles and no layer breaks in the "
                      "resolved graph; the ranked coupling and hotspots "
                      "below are where change will hurt most.")
    claims: list[dict] = []
    for cycle in cycles[:3]:
        first = cycle["edges"][0] if cycle["edges"] else {"file": cycle["files"][0],
                                                         "line": None}
        claims.append({
            "text": (f"Cycle of {cycle['size']} file(s): "
                     f"{', '.join(cycle['files'][:4])}"
                     f"{'…' if cycle['size'] > 4 else ''} import each other."),
            "citations": [f"{first['file']}:{first['line']}"],
        })
    for brk in breaks[:3]:
        claims.append({
            "text": (f"Layer break: {brk['from_file']} ({brk['from_layer']}) "
                     f"{brk['kind']}s upward into {brk['to_file']} "
                     f"({brk['to_layer']})."),
            "citations": [f"{brk['file']}:{brk['line']}"],
        })
    if hotspots:
        top = hotspots[0]
        claims.append({
            "text": (f"Biggest hotspot: {top['symbol']} with {top['callers']} "
                     f"caller(s) and {top['callees']} callee(s)."),
            "citations": [f"{top['file']}:{top['line']}"],
        })
    if pairs:
        top = pairs[0]
        ev = top["evidence"][0] if top["evidence"] else {"file": top["from_file"],
                                                         "line": None}
        claims.append({
            "text": (f"Most coupled pair: {top['from_file']} -> "
                     f"{top['to_file']} (weight {top['weight']}: "
                     f"{top['imports']} import(s), {top['calls']} call(s))."),
            "citations": [f"{ev['file']}:{ev['line']}"],
        })
    if not claims:
        claims.append({
            "text": "The resolved graph has no cycles, layer breaks, "
                    "cross-file calls or imports to rank.",
            "citations": ["code graph stats"],
        })
    return one_page_explainer("Architecture diagnosis", conclusion, claims)


# ------------------------------------------------------------------ diagnosis
def diagnose_architecture(graph: dict, layers: list[str] | None = None,
                          top_n: int = 20) -> dict:
    """Full deterministic diagnosis of a code graph dict.

    ``layers`` ordered high->low; ``None`` uses :data:`DEFAULT_LAYERS`.
    ``top_n`` caps each ranked list (counts always report the totals).
    """
    top_n = max(1, min(int(top_n or 20), 200))
    layers = [str(layer) for layer in layers] if layers else list(DEFAULT_LAYERS)
    adjacency, records, external = _file_edges(graph)
    calls = _cross_file_calls(graph)
    stats = graph.get("stats") or {}

    cycles = _cycles(adjacency, records)
    coupling = _coupling(adjacency, records, calls, top_n)
    hotspots = _hotspots(graph, adjacency, calls, top_n)
    layer_breaks = _layer_breaks(graph, records, calls, layers)

    result = {
        "summary": {
            "files": len(adjacency),
            "symbols": len(graph.get("symbols") or {}),
            "import_edges": len(records),
            "cross_file_calls": len(calls),
            "cycles": len(cycles),
            "files_in_cycles": sum(c["size"] for c in cycles),
            "layer_breaks": layer_breaks["break_count"],
            "unlayered_files": len(layer_breaks["unlayered_files"]),
        },
        "cycles": cycles,
        "coupling": coupling,
        "hotspots": hotspots,
        "layer_breaks": layer_breaks,
        "limitations": {
            "external_imports_excluded": external,
            "dropped_ambiguous_calls": stats.get("dropped_ambiguous", 0),
            "dropped_unresolved_calls": stats.get("dropped_unresolved", 0),
            "dropped_extends": stats.get("dropped_extends", 0),
            "note": ("Only resolved graph edges count. Calls the graph "
                     "builder dropped as ambiguous/unresolved and imports "
                     "of external modules are excluded and counted here; "
                     "an absent cycle or break is not proof none exists "
                     "in the source."),
        },
    }
    result["explainer"] = _diagnosis_explainer(result)
    return result
