"""Diagram story walkthrough + PR walkthrough marked on the diagram
(Phase D P3-70).

Two deterministic views over surfaces Sangam already has:

* :func:`diagram_story` — a story walkthrough OVER an architecture
  diagram IR doc: dependency-first step order (a component is
  introduced after the components it depends on; cycles are broken
  deterministically and recorded, never silently dropped), each step
  highlighting one component with its incoming/outgoing connections
  and a narration line derived from the diagram itself. The result
  also carries Manim scene code + storyboard steps in the exact
  shapes ``motion_explainer.render_motion_scene`` accepts, so the
  story can be rendered to video through the existing motion pipeline
  (quality ``high`` is 1920x1080 there). No video is faked here: the
  ``video`` block states the engine requirement honestly.

* :func:`pr_walkthrough` — a diff explained ON the architecture
  diagram: the existing ``explain_change`` result, the unchanged
  validated diagram doc generated from the code graph, ``marks``
  naming the touched components (marks live beside the doc because IR
  component keys are strict), and walkthrough steps ordered by impact
  (transitive caller count, then file), each step naming the diagram
  component it belongs to.

Pure functions of their inputs; no model, no I/O.
"""
from __future__ import annotations

import json

from .code_graph_queries import explain_change
from .diagram_ir import diagram_from_code_graph, validate_diagram

MAX_STORY_STEPS = 12  # motion_explainer.MAX_STEPS — storyboard cap


def _component_order(components: list[dict],
                     connections: list[dict]) -> tuple[list[str], list[str]]:
    """Dependency-first order over component ids.

    A connection A -> B means A depends on B, so B is introduced
    first. Kahn's algorithm with sorted tie-breaking; when only cycle
    members remain, the smallest id is taken next and recorded in
    ``cycle_breaks`` (same honesty rule as the guided tour)."""
    ids = [c["id"] for c in components]
    deps: dict[str, set[str]] = {cid: set() for cid in ids}
    for conn in connections:
        src, dst = conn.get("from"), conn.get("to")
        if src in deps and dst in deps and src != dst:
            deps[src].add(dst)
    order: list[str] = []
    cycle_breaks: list[str] = []
    remaining = set(ids)
    while remaining:
        ready = sorted(cid for cid in remaining if not (deps[cid] & remaining))
        if ready:
            nxt = ready[0]
        else:
            nxt = sorted(remaining)[0]
            cycle_breaks.append(nxt)
        order.append(nxt)
        remaining.discard(nxt)
    return order, cycle_breaks


def _scene_code(title: str, steps: list[dict]) -> str:
    """Manim scene code for the story steps.

    Text-only (no Tex — the motion engine has no latex here), one
    title card then one card per step, sized for the existing motion
    pipeline. Labels are embedded via ``json.dumps`` so arbitrary
    diagram text can never break out of the string literal."""
    cards = [(title, "")]
    for step in steps:
        cards.append((f"{step['step']}. {step['label']}", step["narration"]))
    cards = cards[:MAX_STORY_STEPS]
    lines = [
        "from manim import DOWN, Scene, Text, FadeIn, FadeOut",
        "",
        "",
        "class DiagramStory(Scene):",
        "    def construct(self):",
    ]
    for heading, body in cards:
        lines.append(f"        heading = Text({json.dumps(heading[:80])})")
        lines.append("        heading.scale(0.7)")
        if body:
            lines.append(f"        body = Text({json.dumps(body[:110])})")
            lines.append("        body.scale(0.45)")
            lines.append("        body.next_to(heading, DOWN, buff=0.4)")
            lines.append("        self.play(FadeIn(heading), FadeIn(body))")
            lines.append("        self.wait(1.5)")
            lines.append("        self.play(FadeOut(heading), FadeOut(body))")
        else:
            lines.append("        self.play(FadeIn(heading))")
            lines.append("        self.wait(1.5)")
            lines.append("        self.play(FadeOut(heading))")
    return "\n".join(lines) + "\n"


def diagram_story(diagram: dict, max_steps: int = 50) -> dict:
    """Story walkthrough over an architecture diagram IR doc.

    Raises ``ValueError`` with the validation diagnostics when the doc
    is not a valid architecture diagram — a story is never built over
    a diagram the IR rejects."""
    errors = validate_diagram(diagram or {})
    if errors:
        raise ValueError("diagram failed validation: " + "; ".join(
            f"{e.get('path')}: {e.get('message')}" for e in errors[:5]))
    if diagram.get("diagram_type") != "architecture":
        raise ValueError(
            f"story walkthrough needs an architecture diagram, got "
            f"{diagram.get('diagram_type')!r}")
    components = diagram.get("components") or []
    connections = diagram.get("connections") or []
    by_id = {c["id"]: c for c in components}
    order, cycle_breaks = _component_order(components, connections)
    max_steps = max(1, min(int(max_steps or 50), 200))

    steps = []
    for position, cid in enumerate(order[:max_steps], start=1):
        comp = by_id[cid]
        outgoing = [{"to": c["to"], "label": by_id.get(c["to"], {}).get("label", c["to"]),
                     "variant": c.get("variant")}
                    for c in connections if c.get("from") == cid]
        incoming = [{"from": c["from"],
                     "label": by_id.get(c["from"], {}).get("label", c["from"]),
                     "variant": c.get("variant")}
                    for c in connections if c.get("to") == cid]
        label = comp.get("label") or cid
        narration = f"{label} ({comp.get('type', 'component')})."
        if outgoing:
            narration += " Depends on " + ", ".join(
                sorted({o["label"] for o in outgoing})) + "."
        if incoming:
            narration += " Used by " + ", ".join(
                sorted({i["label"] for i in incoming})) + "."
        if not outgoing and not incoming:
            narration += " No connections in this diagram."
        steps.append({
            "step": position, "component_id": cid, "label": label,
            "type": comp.get("type"), "highlight": cid,
            "depends_on": outgoing, "used_by": incoming,
            "narration": narration,
        })

    title = (diagram.get("meta") or {}).get("title") or "Architecture story"
    md = [f"# {title} — story walkthrough", ""]
    for step in steps:
        md.append(f"{step['step']}. **{step['label']}** — {step['narration']}")
    if cycle_breaks:
        md += ["", f"_Dependency cycles broken at: {', '.join(cycle_breaks)}._"]
    if len(order) > len(steps):
        md += ["", f"_{len(order) - len(steps)} further component(s) omitted "
                   f"at the step cap._"]

    storyboard = [{"title": f"{s['step']}. {s['label']}"[:120],
                   "t": float((s["step"] - 1) * 2)} for s in steps[:MAX_STORY_STEPS]]
    return {
        "title": title,
        "steps": steps,
        "step_count": len(steps),
        "components_total": len(order),
        "cycle_breaks": cycle_breaks,
        "markdown": "\n".join(md) + "\n",
        "scene_code": _scene_code(title, steps),
        "storyboard_steps": storyboard,
        "video": {
            "quality": "high",
            "resolution": "1920x1080",
            "how": ("Render scene_code with storyboard_steps through the "
                    "motion explainer (render_motion_scene, quality "
                    "'high' = 1920x1080)."),
            "engine_required": ("A Manim CE engine must be available; when "
                                "none is, the motion pipeline fails honestly "
                                "instead of faking a video."),
        },
    }


def _component_for_file(diagram: dict, graph: dict) -> dict[str, str]:
    """file path -> diagram component id, mirroring
    ``diagram_from_code_graph``'s directory grouping."""
    label_to_id = {c.get("label"): c["id"] for c in diagram.get("components") or []}
    mapping: dict[str, str] = {}
    files = {n["path"] for n in graph.get("file_nodes") or []}
    files |= {sym["file"] for sym in (graph.get("symbols") or {}).values()}
    for path in files:
        directory = path.rsplit("/", 1)[0] if "/" in path else "(root)"
        if directory in label_to_id:
            mapping[path] = label_to_id[directory]
    return mapping


def pr_walkthrough(graph: dict, diff_text: str, repo_root=None) -> dict:
    """Explain a diff marked on the architecture diagram.

    Steps are the touched files ordered by impact: the largest
    transitive caller count among the file's mentioned symbols first
    (review the riskiest file first), then file path. A touched file
    with no graph symbols still gets a step, with the limitation
    stated — it is never dropped silently."""
    explained = explain_change(graph, diff_text)
    diagram = diagram_from_code_graph(
        graph, repo_root=repo_root, title="Change walkthrough")
    file_to_component = _component_for_file(diagram, graph)
    comp_label = {c["id"]: c.get("label") for c in diagram.get("components") or []}
    mentioned = set(explained.get("mentioned_symbols") or [])
    impacts = explained.get("impacts") or {}

    steps = []
    for path in explained.get("files") or []:
        symbols_here = sorted(
            sid for sid in (explained.get("symbols_in_touched_files") or {}).get(path, [])
            if sid in mentioned)
        caller_counts = [impacts[sid].get("caller_count", 0)
                         for sid in symbols_here if sid in impacts]
        risk_notes = [impacts[sid].get("risk_note") for sid in symbols_here
                      if impacts.get(sid, {}).get("risk_note")]
        component_id = file_to_component.get(path)
        steps.append({
            "file": path,
            "component_id": component_id,
            "component_label": comp_label.get(component_id),
            "mentioned_symbols": symbols_here,
            "max_caller_count": max(caller_counts, default=0),
            "risk_notes": risk_notes,
            "note": (None if symbols_here else
                     "No graph symbols mentioned for this file — new code, "
                     "or the graph predates it; review the diff directly."),
        })
    steps.sort(key=lambda s: (-s["max_caller_count"], s["file"]))
    for i, step in enumerate(steps, start=1):
        step["step"] = i

    marks: dict[str, dict] = {}
    for step in steps:
        cid = step["component_id"]
        if not cid:
            continue
        mark = marks.setdefault(cid, {
            "component_id": cid, "label": step["component_label"],
            "files": [], "mentioned_symbols": [], "max_caller_count": 0})
        mark["files"].append(step["file"])
        mark["mentioned_symbols"] = sorted(
            set(mark["mentioned_symbols"]) | set(step["mentioned_symbols"]))
        mark["max_caller_count"] = max(mark["max_caller_count"],
                                       step["max_caller_count"])

    return {
        "files": explained.get("files") or [],
        "steps": steps,
        "diagram": diagram,
        "diagram_validation": validate_diagram(diagram),
        "marks": sorted(marks.values(),
                        key=lambda m: (-m["max_caller_count"], m["component_id"])),
        "mentioned_symbols": explained.get("mentioned_symbols") or [],
        "impacts": impacts,
        "limitations": explained.get("limitations"),
        "evidence": explained.get("evidence"),
    }
