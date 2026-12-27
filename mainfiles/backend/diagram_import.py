"""Diagram import + standalone export (Phase 3 P3-10, reference #36
cathrynlavery/diagram-design, MIT — idea-level only).

Sangam could already render and verify diagrams (``diagram_ir.py``:
``verify_layout`` does the 4px grid + overlap + clipping + contrast
checks, playbook P-08/P-17) but could not *ingest* the formats users
already have, and diagrams were not exportable as standalone files.
This module is the other half:

* **Import** — Mermaid (flowchart + sequenceDiagram) and PlantUML
  (class + sequence) are full parsers into Sangam's ``diagram_ir``
  model; draw.io (XML) and Excalidraw (JSON) are structural imports
  (shapes -> nodes, connectors -> edges, with real geometry snapped
  to the 4px grid). Every import runs the existing ``verify_layout``
  on the resulting nodes. Errors are fatal and line-numbered: when
  any error is reported the result carries ``diagram: None`` and
  nothing is imported, so unparseable input imports nothing
  silently. Warnings (style directives skipped, subgraphs flattened,
  unsupported shapes rendered as plain boxes, PlantUML members
  folded into a sublabel) still return a diagram, with each warning
  listed. Nothing is invented: a construct the parser cannot map
  becomes an error or a warning, never a guessed node.
* **Export** — standalone SVG (styles embedded as concrete attribute
  values, no external references) and PNG at exactly 2x, rendered
  with Pillow (a declared dependency, ``Pillow==11.3.0`` — no new
  system dependency, no rasteriser to install). Both share one
  geometry path, so SVG and PNG can never disagree about positions.

Deliberately NOT imported from the skill: its fonts (Sangam maps the
three type roles onto its own font roles), its brand-onboarding fetch
(closed token sheet, no external fetch), or its HTML files.

Line numbers: Mermaid/PlantUML errors carry the source line; draw.io
XML parse errors carry the ``ParseError`` line/column and per-cell
problems carry the cell id (stdlib ``xml.etree`` tracks no line per
element); Excalidraw JSON parse errors carry the ``JSONDecodeError``
line/column and per-element problems carry the element index.
"""

from __future__ import annotations

import html as _html
import io
import json
import math
import re
import xml.etree.ElementTree as ET
from collections import deque
from typing import NamedTuple

from .diagram_ir import GRID, validate_diagram, verify_layout

ACCENT_DEFAULT = "#3A7BD5"
SVG_INK = "#111827"
SVG_MUTED = "#6B7280"
SVG_BACKGROUND = "#FFFFFF"

SUPPORTED_FORMATS = ("mermaid", "plantuml", "drawio", "excalidraw")

# P12-STRESS: import bounds. Layout + verify_layout are quadratic in
# node count (pairwise overlap) and findings grow with every pair, so
# an uncapped 20k-node import hangs a weak laptop for minutes and can
# return millions of findings. Past these bounds the import refuses
# honestly instead of hanging; a diagram this large is not readable
# as one diagram anyway (verify_layout's own budget is 60 nodes).
MAX_IMPORT_CHARS = 2_000_000
MAX_IMPORT_NODES = 1000
MAX_IMPORT_EDGES = 2000
MAX_IMPORT_LABEL_CHARS = 1000
_MAX_REPORTED = 100  # errors/warnings/findings listed before a summary

# The 54-type catalogue reduced to the types ``diagram_ir`` can
# actually render (D-P310-6). Each entry carries the Mermaid template
# the Diagrams editor loads for it, so the chooser never promises a
# type the renderer cannot draw either.
RENDERABLE_TYPES: list[dict] = [
    {
        "id": "architecture",
        "name": "Architecture diagram",
        "use": "Use when showing how services, modules or packages connect.",
        "template_id": "flowchart",
    },
    {
        "id": "sequence",
        "name": "Sequence diagram",
        "use": "Use when showing messages between actors over time.",
        "template_id": "sequence",
    },
    {
        "id": "erd",
        "name": "ER diagram",
        "use": "Use when showing entities and their relationships.",
        "template_id": "er",
    },
    {
        "id": "workflow",
        "name": "Workflow",
        "use": "Use when showing steps and transitions in a process.",
        "template_id": "flowchart",
    },
    {
        "id": "timeline",
        "name": "Timeline",
        "use": "Use when showing events in chronological order.",
        "template_id": "timeline",
    },
]

_ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*$")
_NODE_W, _NODE_H = 220, 96  # column pitch / row pitch for computed layout
_NODE_MIN_W, _NODE_MAX_W = 120, 280


def _snap(value: float) -> int:
    # P12-STRESS: inf/NaN geometry (draw.io x="1e999", Excalidraw
    # 1e999) used to OverflowError out of the import as a 500.
    if not math.isfinite(value):
        raise ValueError("non-finite geometry")
    return int(round(max(-1_000_000, min(1_000_000, value)) / GRID) * GRID)


def _slug_id(raw: str, prefix: str = "n") -> str:
    slug = re.sub(r"[^A-Za-z0-9_-]+", "_", (raw or "").strip()).strip("_")
    if not slug:
        slug = "node"
    if slug[0].isdigit():
        slug = f"{prefix}_{slug}"
    return slug[:100]


def _clean_label(raw: str) -> str:
    label = re.sub(r"\s+", " ", (raw or "").strip())
    label = label.strip("\"'").strip() or "Untitled"
    return label[:MAX_IMPORT_LABEL_CHARS]


def _err(line: int | None, message: str, construct: str | None = None) -> dict:
    err = {"line": line, "message": message}
    if construct:
        err["construct"] = construct
    return err


def _arch_doc(title: str, components: list[dict], connections: list[dict]) -> dict:
    return {
        "schema_version": 1,
        "diagram_type": "architecture",
        "meta": {"title": title or "Imported diagram", "evidence": "illustrative"},
        "components": components,
        "connections": connections,
    }


def _seq_doc(title: str, participants: list[dict], messages: list[dict]) -> dict:
    return {
        "schema_version": 1,
        "diagram_type": "sequence",
        "meta": {"title": title or "Imported diagram", "evidence": "illustrative"},
        "participants": participants,
        "messages": messages,
    }


# ---------------------------------------------------------------- layout


def _layout_for_nodes(nodes: list[dict], edges: list[dict], direction: str = "LR") -> list[dict]:
    """Deterministic grid layout for nodes without geometry: topological
    depth (BFS from sources) -> columns for LR, rows for TD. Nodes that
    already carry x/y/w/h keep them; the rest are placed on the 4px grid."""
    by_id = {n["id"]: n for n in nodes}
    children: dict[str, list[str]] = {n["id"]: [] for n in nodes}
    indegree = {n["id"]: 0 for n in nodes}
    for e in edges:
        if e.get("from") in children and e.get("to") in indegree:
            children[e["from"]].append(e["to"])
            indegree[e["to"]] += 1
    depth = {n["id"]: 0 for n in nodes}
    queue = deque(n["id"] for n in nodes if indegree[n["id"]] == 0)
    seen = set(queue)
    while queue:
        cur = queue.popleft()
        for nxt in children[cur]:
            depth[nxt] = max(depth[nxt], depth[cur] + 1)
            if nxt not in seen:
                seen.add(nxt)
                queue.append(nxt)
    # Cycles (or nodes unreachable from a source) keep depth 0+ from the
    # max() above; anything never queued still gets placed by depth.
    columns: dict[int, list[dict]] = {}
    for n in nodes:
        columns.setdefault(depth[n["id"]], []).append(n)
    out = []
    for d in sorted(columns):
        for i, node in enumerate(sorted(columns[d], key=lambda n: n["id"])):
            placed = dict(node)
            if not all(isinstance(placed.get(c), (int, float)) for c in ("x", "y", "w", "h")):
                label = str(placed.get("label", placed["id"]))
                w = _snap(min(_NODE_MAX_W, max(_NODE_MIN_W, 24 + 8 * len(label))))
                if direction in ("TD", "BT"):
                    placed["x"], placed["y"] = 40 + i * _NODE_W, 40 + d * _NODE_H
                else:
                    placed["x"], placed["y"] = 40 + d * _NODE_W, 40 + i * _NODE_H
                placed["w"], placed["h"] = w, 48
            out.append(placed)
    by_id = {n["id"]: n for n in out}
    return [by_id[n["id"]] for n in nodes]


def doc_to_layout_nodes(
    diagram: dict, nodes: list[dict] | None = None, direction: str = "LR"
) -> tuple[list[dict], list[dict]]:
    """(layout nodes, edges) for any validated IR doc. Supplied nodes
    (from an import, with source geometry where the format has it) win;
    otherwise nodes/edges are derived from the doc itself, so export
    works for a hand-built IR doc too. Sequence messages are edges
    between participants; the export geometry renders them as lifeline
    arrows (see ``_compute_layout``)."""
    dtype = diagram.get("diagram_type")
    if nodes:
        if dtype == "architecture":
            edges = [
                {"from": c.get("from"), "to": c.get("to"), "label": c.get("label", "")}
                for c in diagram.get("connections", [])
            ]
        elif dtype == "workflow":
            edges = [
                {"from": t.get("from"), "to": t.get("to"), "label": t.get("condition", "")}
                for t in diagram.get("transitions", [])
            ]
        elif dtype == "sequence":
            edges = [
                {"from": m.get("from"), "to": m.get("to"), "label": m.get("label", "")}
                for m in diagram.get("messages", [])
            ]
        else:
            edges = []
        return _layout_for_nodes(nodes, edges, direction), edges
    if dtype == "architecture":
        ns = [
            {
                "id": c["id"],
                "label": c.get("label", c["id"]),
                "sublabel": c.get("sublabel", ""),
                "shape": "box",
            }
            for c in diagram.get("components", [])
        ]
        edges = [
            {"from": c.get("from"), "to": c.get("to"), "label": c.get("label", "")}
            for c in diagram.get("connections", [])
        ]
    elif dtype == "sequence":
        ns = [
            {"id": p["id"], "label": p.get("label", p["id"]), "shape": "box"}
            for p in diagram.get("participants", [])
        ]
        edges = [
            {"from": m.get("from"), "to": m.get("to"), "label": m.get("label", "")}
            for m in diagram.get("messages", [])
        ]
    elif dtype == "workflow":
        ns = [
            {"id": s["id"], "label": s.get("label", s["id"]), "shape": "box"}
            for s in diagram.get("steps", [])
        ]
        edges = [
            {"from": t.get("from"), "to": t.get("to"), "label": t.get("condition", "")}
            for t in diagram.get("transitions", [])
        ]
    elif dtype == "timeline":
        ns = [
            {
                "id": e["id"],
                "label": e.get("label", e["id"]),
                "sublabel": str(e.get("at", "")),
                "shape": "box",
            }
            for e in diagram.get("events", [])
        ]
        edges = []
    elif dtype == "erd":
        ns = [
            {
                "id": t["name"],
                "label": t["name"],
                "sublabel": f"{len(t.get('columns', []))} columns",
                "shape": "box",
            }
            for t in diagram.get("tables", [])
        ]
        edges = []
    else:
        ns, edges = [], []
    return _layout_for_nodes(ns, edges, direction), edges


def _canvas_for(nodes: list[dict]) -> tuple[int, int]:
    if not nodes:
        return (800, 600)
    w = max(n["x"] + n["w"] for n in nodes) + 40
    h = max(n["y"] + n["h"] for n in nodes) + 40
    return (_snap(max(800, w)), _snap(max(600, h)))


def _edge_endpoints(a: dict, b: dict) -> tuple[float, float, float, float]:
    """Edge-to-edge line between two node rects (never through a box)."""
    ax, ay, aw, ah = a["x"], a["y"], a["w"], a["h"]
    bx, by, bw, bh = b["x"], b["y"], b["w"], b["h"]
    if ax + aw <= bx:
        return (ax + aw, ay + ah / 2, bx, by + bh / 2)
    if bx + bw <= ax:
        return (ax, ay + ah / 2, bx + bw, by + bh / 2)
    if ay + ah <= by:
        return (ax + aw / 2, ay + ah, bx + bw / 2, by)
    if by + bh <= ay:
        return (ax + aw / 2, ay, bx + bw / 2, by + bh)
    return (ax + aw / 2, ay + ah / 2, bx + bw / 2, by + bh / 2)


def _arrowhead(
    x1: float, y1: float, x2: float, y2: float, size: float = 10.0
) -> list[tuple[float, float]]:
    """Filled triangle at (x2, y2) pointing back along the line."""
    dx, dy = x2 - x1, y2 - y1
    length = math.hypot(dx, dy) or 1.0
    ux, uy = dx / length, dy / length
    px, py = -uy, ux
    bx, by = x2 - size * ux, y2 - size * uy
    return [(x2, y2), (bx + 4 * px, by + 4 * py), (bx - 4 * px, by - 4 * py)]


def _compute_layout(diagram: dict, nodes: list[dict] | None = None, direction: str = "LR") -> dict:
    """Shared SVG/PNG geometry: canvas, placed nodes, placed edges
    (explicit coordinates + labels), and — for sequence diagrams —
    lifelines + message rows."""
    placed, edges = doc_to_layout_nodes(diagram, nodes, direction)
    if len(placed) > MAX_IMPORT_NODES or len(edges) > MAX_IMPORT_EDGES:
        raise ValueError(
            f"Diagram is too large to export ({len(placed):,} nodes, "
            f"{len(edges):,} connections; caps are {MAX_IMPORT_NODES:,} "
            f"and {MAX_IMPORT_EDGES:,}). Split it into smaller diagrams.")
    by_id = {n["id"]: n for n in placed}
    geometry: dict = {
        "nodes": placed,
        "edges": [],
        "lifelines": [],
        "sequence": diagram.get("diagram_type") == "sequence",
    }
    if geometry["sequence"]:
        # Participants in one row; messages as horizontal arrows
        # between lifelines, one row per message.
        row = sorted(placed, key=lambda n: n["x"])
        for i, node in enumerate(row):
            node["x"], node["y"], node["w"], node["h"] = 40 + i * 220, 40, 160, 48
        centres = {n["id"]: n["x"] + n["w"] / 2 for n in row}
        n_msg = len(edges)
        bottom = 120 + n_msg * 56 + 40
        geometry["lifelines"] = [(cx, 96, bottom - 40) for cx in centres.values()]
        for i, e in enumerate(edges):
            y = 120 + i * 56
            x1 = centres.get(e["from"], 40)
            x2 = centres.get(e["to"], 40)
            if e["from"] == e["to"]:
                x2 = x1 + 60  # self-message: short stub, not a zero-length line
            geometry["edges"].append(
                {"x1": x1, "y1": y, "x2": x2, "y2": y, "label": e.get("label", "")}
            )
        width = _snap(max(800, (row[-1]["x"] + row[-1]["w"] + 40) if row else 800))
        geometry["canvas"] = (width, _snap(max(600, bottom)))
        return geometry
    for e in edges:
        a, b = by_id.get(e.get("from")), by_id.get(e.get("to"))
        if not a or not b:
            continue
        x1, y1, x2, y2 = _edge_endpoints(a, b)
        geometry["edges"].append(
            {"x1": x1, "y1": y1, "x2": x2, "y2": y2, "label": e.get("label", "")}
        )
    geometry["canvas"] = _canvas_for(placed)
    return geometry


# ---------------------------------------------------------------- export


_XML_ILLEGAL_RE = re.compile(
    "[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff\ufffe\uffff]")


def _xml_text(value: object) -> str:
    """Escaped text that keeps the SVG readable XML (RAE-I).

    A control character in a label/title made the downloaded SVG
    unopenable, and a lone surrogate crashed the download raw;
    both are invisible in the editor, so they drop here (the
    poster export precedent)."""
    return _html.escape(_XML_ILLEGAL_RE.sub("", str(value)))


def _fit_label(label: str, width: int, char_px: float = 7.0) -> str:
    max_chars = max(1, int((width - 16) / char_px))
    return label if len(label) <= max_chars else label[: max_chars - 1] + "…"


def _check_canvas(width: int, height: int) -> None:
    # P12-STRESS: supplied node geometry can declare a canvas of
    # billions of pixels; PNG would try to allocate it. 64 MP at 1x
    # (256 MP at the 2x PNG scale is already generous) is the cap.
    if width * height > 64_000_000:
        raise ValueError(
            f"Diagram canvas is too large to export ({width:,}x{height:,} "
            "pixels). Move nodes closer together or split the diagram.")


def export_standalone_svg(
    diagram: dict, nodes: list[dict] | None = None, accent: str = ACCENT_DEFAULT
) -> str:
    """Standalone SVG: xmlns + viewBox + width/height, styles as
    presentation attributes with concrete values only — no CSS vars,
    no external references, no <image>, no href, no url() (arrowheads
    are computed polygons, not markers)."""
    geo = _compute_layout(diagram, nodes)
    width, height = geo["canvas"]
    _check_canvas(width, height)
    title = _xml_text((diagram.get("meta") or {}).get("title", "Diagram"))
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" '
        f'height="{height}" viewBox="0 0 {width} {height}" role="img">',
        f"<title>{title}</title>",
        f'<rect x="0" y="0" width="{width}" height="{height}" fill="{SVG_BACKGROUND}"/>',
    ]
    for cx, y1, y2 in geo["lifelines"]:
        parts.append(
            f'<line x1="{cx}" y1="{y1}" x2="{cx}" y2="{y2}" '
            f'stroke="{SVG_MUTED}" stroke-width="1" stroke-dasharray="4 4"/>'
        )
    for e in geo["edges"]:
        x1, y1, x2, y2 = e["x1"], e["y1"], e["x2"], e["y2"]
        pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in _arrowhead(x1, y1, x2, y2))
        parts.append(
            f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{accent}" stroke-width="1"/>'
        )
        parts.append(f'<polygon points="{pts}" fill="{accent}"/>')
        label = (e.get("label") or "").strip()
        if label:
            mx, my = (x1 + x2) / 2, (y1 + y2) / 2 - 6
            parts.append(
                f'<text x="{mx:.1f}" y="{my:.1f}" text-anchor="middle" '
                f'font-family="sans-serif" font-size="12" fill="{SVG_INK}">'
                f"{_xml_text(label)}</text>"
            )
    for node in geo["nodes"]:
        x, y, w, h = node["x"], node["y"], node["w"], node["h"]
        label = _fit_label(str(node.get("label", node["id"])), w)
        shape = node.get("shape", "box")
        if shape == "diamond":
            cx, cy = x + w / 2, y + h / 2
            pts = f"{cx},{y} {x + w},{cy} {cx},{y + h} {x},{cy}"
            parts.append(
                f'<polygon points="{pts}" fill="{SVG_BACKGROUND}" '
                f'stroke="{accent}" stroke-width="1"/>'
            )
        elif shape == "round":
            parts.append(
                f'<rect x="{x}" y="{y}" width="{w}" height="{h}" '
                f'rx="{h // 2}" fill="{SVG_BACKGROUND}" '
                f'stroke="{accent}" stroke-width="1"/>'
            )
        else:
            parts.append(
                f'<rect x="{x}" y="{y}" width="{w}" height="{h}" '
                f'rx="8" fill="{SVG_BACKGROUND}" stroke="{accent}" '
                f'stroke-width="1"/>'
            )
        sub = str(node.get("sublabel") or "")
        if sub:
            parts.append(
                f'<text x="{x + w / 2}" y="{y + h / 2 - 2}" text-anchor="middle" '
                f'font-family="sans-serif" font-size="13" fill="{SVG_INK}">'
                f"{_xml_text(label)}</text>"
            )
            parts.append(
                f'<text x="{x + w / 2}" y="{y + h / 2 + 14}" text-anchor="middle" '
                f'font-family="sans-serif" font-size="11" fill="{SVG_MUTED}">'
                f"{_xml_text(_fit_label(sub, w, 6.0))}</text>"
            )
        else:
            parts.append(
                f'<text x="{x + w / 2}" y="{y + h / 2 + 4}" text-anchor="middle" '
                f'font-family="sans-serif" font-size="13" fill="{SVG_INK}">'
                f"{_xml_text(label)}</text>"
            )
    parts.append("</svg>")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + "\n".join(parts)


def render_png_2x(
    diagram: dict, nodes: list[dict] | None = None, accent: str = ACCENT_DEFAULT
) -> bytes:
    """PNG at exactly 2x the SVG canvas, drawn with Pillow (declared
    dependency — no new system dependency, works offline). Hairlines
    are 1px at 1x, so 2px at 2x; text uses Pillow's built-in default
    font at 26px (= 13px at 1x), so no system font is needed. Long
    labels truncate to the box.

    Pillow is imported lazily: ``tests/conftest.py`` replaces PIL with
    an empty mock (OCR stubbing), so a module-level import would bind
    the mock; the lazy import resolves to real Pillow in production
    and under the ``real_pil`` test fixture (the ``document.py``
    precedent)."""
    from PIL import Image, ImageDraw, ImageFont  # noqa: PLC0415

    geo = _compute_layout(diagram, nodes)
    width, height = geo["canvas"]
    _check_canvas(width, height)
    scale = 2
    img = Image.new("RGB", (width * scale, height * scale), "white")
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=26)
    small = ImageFont.load_default(size=22)

    canvas = _PngCanvas(draw, scale, font, small)
    for cx, y1, y2 in geo["lifelines"]:
        x = cx * scale
        for yy in range(int(y1 * scale), int(y2 * scale), 8):
            draw.line([(x, yy), (x, min(yy + 4, int(y2 * scale)))], fill=SVG_MUTED, width=2)
    for e in geo["edges"]:
        x1, y1, x2, y2 = (e["x1"] * scale, e["y1"] * scale, e["x2"] * scale, e["y2"] * scale)
        draw.line([(x1, y1), (x2, y2)], fill=accent, width=2)
        draw.polygon(
            [(x * scale, y * scale) for x, y in _arrowhead(e["x1"], e["y1"], e["x2"], e["y2"])],
            fill=accent,
        )
        label = (e.get("label") or "").strip()
        if label:
            canvas.text(label, (e["x1"] + e["x2"]) / 2, (e["y1"] + e["y2"]) / 2 - 8, small)
    for node in geo["nodes"]:
        canvas.node(node, accent)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _truncate_to_width(text: str, fnt, max_w_px: float) -> str:
    """Truncate ``text`` (adding …) until it fits ``max_w_px`` pixels."""
    while text and fnt.getlength(text) > max_w_px:
        text = text[:-2]
    return text


class _PngCanvas:
    """2x drawing surface: holds the Pillow draw/font/scale state so
    the text/node helpers stay small."""

    def __init__(self, draw, scale: int, font, small):
        self.draw = draw
        self.scale = scale
        self.font = font
        self.small = small

    def text(self, text: str, cx: float, cy: float, fnt, fill: str = SVG_INK):
        """Centred text at 1x coordinates (callers truncate first)."""
        if text:
            self.draw.text(
                (cx * self.scale, cy * self.scale), text, font=fnt, fill=fill, anchor="mm"
            )

    def node(self, node: dict, accent: str):
        """One node box + centred label (+ sublabel) at 2x."""
        scale = self.scale
        x, y, w, h = (node["x"] * scale, node["y"] * scale, node["w"] * scale, node["h"] * scale)
        shape = node.get("shape", "box")
        if shape == "diamond":
            cx, cy = x + w / 2, y + h / 2
            self.draw.polygon([(cx, y), (x + w, cy), (cx, y + h), (x, cy)], outline=accent, width=2)
        elif shape == "round":
            self.draw.rounded_rectangle(
                [x, y, x + w, y + h], radius=int(h / 2), outline=accent, width=2
            )
        else:
            self.draw.rounded_rectangle([x, y, x + w, y + h], radius=16, outline=accent, width=2)
        label = _truncate_to_width(
            _fit_label(str(node.get("label", node["id"])), node["w"]),
            self.font,
            (node["w"] - 16) * scale,
        )
        cx, cy = node["x"] + node["w"] / 2, node["y"] + node["h"] / 2
        sub = str(node.get("sublabel") or "")
        if sub:
            self.text(label, cx, cy - 6, self.font)
            self.text(
                _truncate_to_width(
                    _fit_label(sub, node["w"], char_px=6.0), self.small, (node["w"] - 16) * scale
                ),
                cx,
                cy + 10,
                self.small,
                fill=SVG_MUTED,
            )
        else:
            self.text(label, cx, cy, self.font)


# ---------------------------------------------------------------- mermaid


def _ir_to_mermaid(diagram: dict) -> str:
    """Converted source for the editor: the IR round-tripped back to
    Mermaid (flowchart for architecture, sequenceDiagram for
    sequences). Other IR types have no Mermaid form here — export
    renders them from the IR directly."""
    dtype = diagram.get("diagram_type")
    if dtype == "sequence":
        lines = ["sequenceDiagram"]
        for p in diagram.get("participants", []):
            lines.append(f"    participant {p['id']} as {p.get('label', p['id'])}")
        arrows = {"sync": "->>", "return": "-->>", "async": "-x"}
        for m in diagram.get("messages", []):
            arrow = arrows.get(m.get("kind", "sync"), "->>")
            label = f": {m['label']}" if m.get("label") else ""
            lines.append(f"    {m['from']}{arrow}{m['to']}{label}")
        return "\n".join(lines) + "\n"
    if dtype == "architecture":
        lines = ["flowchart TD"]
        for c in diagram.get("components", []):
            lines.append(f"    {c['id']}[{c.get('label', c['id'])}]")
        for conn in diagram.get("connections", []):
            label = f" -- {conn['label']} --> " if conn.get("label") else " --> "
            lines.append(f"    {conn['from']}{label}{conn['to']}")
        return "\n".join(lines) + "\n"
    return ""


class ParsedResult(NamedTuple):
    """One parser's result: the IR doc (None on failure), layout
    nodes, edges, layout direction, line-numbered errors, warnings."""

    doc: dict | None
    nodes: list[dict]
    edges: list[dict]
    direction: str
    errors: list[dict]
    warnings: list[str]


# ---------------------------------------------------------------- parsers

_NODE_DEF_RE = re.compile(
    r"^([A-Za-z0-9_]+)\s*(?:\[([^\]]*)\]|\{([^}]*)\}|\(\(([^)]*)\)\)"
    r"|\(([^)]*)\)|\[\/([^/\]]*)\/\]|\[\(([^)\]]*)\)\])?\s*$"
)
_LABELED_EDGE_RE = re.compile(r"([A-Za-z0-9_]+)\s*--\s*([^-][^-]*?)\s*-->\s*([A-Za-z0-9_]+)")
_EDGE_OP_RE = re.compile(r"\s*(?:-->|---|-\.->|==>)\s*")


def _parse_mermaid_flowchart(
    lines: list[str], start: int, direction: str, errors: list[dict], warnings: list[dict]
):
    nodes: dict[str, dict] = {}
    order: list[str] = []
    edges: list[dict] = []
    edge_seen: set[tuple[str, str, str]] = set()
    in_subgraph = False

    def _node(nid: str, label: str | None, shape: str):
        if nid not in nodes:
            nodes[nid] = {"id": _slug_id(nid), "label": _clean_label(label or nid), "shape": shape}
            order.append(nid)
        elif label and nodes[nid]["label"] != _clean_label(label):
            if nodes[nid]["label"] == nid:
                # Placeholder from a bare edge reference ("A --> B"
                # invents B with label "B"); the real definition wins.
                nodes[nid]["label"] = _clean_label(label)
                nodes[nid]["shape"] = shape
            else:
                warnings.append(
                    f"Node {nid!r} is defined twice with different labels; keeping the first."
                )

    def _edge(src: str, tgt: str, label: str):
        _node(src, None, "box")
        _node(tgt, None, "box")
        key = (src, tgt, label)
        if key not in edge_seen:
            edge_seen.add(key)
            edges.append(
                {
                    "id": f"e{len(edges) + 1}",
                    "from": _slug_id(src),
                    "to": _slug_id(tgt),
                    **({"label": label} if label else {}),
                }
            )

    for i in range(start, len(lines)):
        lineno = i + 1
        raw = lines[i]
        line = raw.strip()
        if not line or line.startswith("%%"):
            continue
        if line.startswith("subgraph"):
            in_subgraph = True
            warnings.append(
                f"Subgraph flattened to its nodes (line {lineno}); "
                f"grouping is not carried into the IR."
            )
            continue
        if line == "end":
            if in_subgraph:
                in_subgraph = False
            else:
                warnings.append(f"Stray 'end' with no subgraph (line {lineno}).")
            continue
        low = line.lower()
        if low.startswith(("classdef ", "class ", "style ", "click ", "linkstyle ")):
            warnings.append(
                f"Style directive ignored, not a diagram element (line {lineno}): {line[:60]}"
            )
            continue
        if low.startswith("direction "):
            continue
        _parse_flowchart_chain(line, lineno, _node, _edge, errors)
    components = [
        {"id": nodes[nid]["id"], "type": "service", "label": nodes[nid]["label"]} for nid in order
    ]
    # Nodes keep their source order for layout stability; the layout
    # step sorts by depth, so order here only breaks ties.
    return (
        _arch_doc("Imported Mermaid flowchart", components, edges),
        [
            {"id": nodes[nid]["id"], "label": nodes[nid]["label"], "shape": nodes[nid]["shape"]}
            for nid in order
        ],
        edges,
        direction,
        errors,
        warnings,
    )


def _parse_flowchart_chain(line: str, lineno: int, add_node, add_edge, errors: list[dict]):
    """One flowchart line's node definitions + edge chain. Labelled
    edges (``A -- yes --> B``) are recorded first, then rewritten to
    bare ``-->`` so the chain split sees them exactly once."""
    labelled_pairs: set[tuple[str, str]] = set()

    def _labeled(m, pairs=labelled_pairs):
        add_edge(m.group(1), m.group(3), _clean_label(m.group(2)))
        pairs.add((m.group(1), m.group(3)))
        return f"{m.group(1)} --> {m.group(3)}"

    line = _LABELED_EDGE_RE.sub(_labeled, line)
    parts = [part for part in _EDGE_OP_RE.split(line) if part.strip()]
    if not parts:
        errors.append(_err(lineno, f"Unparseable line: {line.strip()!r}", "flowchart line"))
        return
    parsed = []
    for part in parts:
        m = _NODE_DEF_RE.match(part.strip())
        if not m:
            errors.append(
                _err(lineno, f"Unparseable node or edge: {part.strip()!r}", "flowchart node")
            )
            return
        nid = m.group(1)
        label = next((g for g in m.groups()[1:] if g is not None), None)
        shape = (
            "diamond"
            if m.group(3) is not None
            else ("round" if m.group(4) is not None or m.group(5) is not None else "box")
        )
        parsed.append((nid, label, shape))
    for nid, label, shape in parsed:
        add_node(nid, label, shape)
    for (src, _sl, _ss), (tgt, _tl, _ts) in zip(parsed, parsed[1:], strict=False):
        if (src, tgt) not in labelled_pairs:
            add_edge(src, tgt, "")


_SEQ_PART_RE = re.compile(
    r"^(?:participant|actor)\s+([A-Za-z0-9_]+)"
    r"(?:\s+as\s+(.+))?$",
    re.IGNORECASE,
)
_SEQ_MSG_RE = re.compile(
    r"^([A-Za-z0-9_]+)\s*(-x|->\)|-->\)|->>|-->>|->|-->)\s*"
    r"\+?-?\s*([A-Za-z0-9_]+)\s*(?::\s*(.*))?$"
)


def _match_seq_participant(line: str):
    """(participant id, label) or None."""
    m = _SEQ_PART_RE.match(line)
    return (m.group(1), m.group(2)) if m else None


def _match_seq_message(line: str):
    """(from, kind, to, label) or None."""
    m = _SEQ_MSG_RE.match(line)
    if not m:
        return None
    arrow = m.group(2)
    kind = "async" if arrow in ("-x", "->)") else "return" if arrow.startswith("--") else "sync"
    label = _clean_label(m.group(4)) if m.group(4) else ""
    return (m.group(1), kind, m.group(3), label)


def _parse_mermaid_sequence(lines: list[str], start: int, errors: list[dict], warnings: list[dict]):
    participants: dict[str, dict] = {}
    order: list[str] = []
    messages: list[dict] = []
    group_lines: list[int] = []
    activate_lines: list[int] = []
    title = "Imported Mermaid sequence diagram"

    def _part(pid: str, label: str | None = None):
        pid = _slug_id(pid)
        if pid not in participants:
            participants[pid] = {"id": pid, "label": _clean_label(label or pid)}
            order.append(pid)

    for i in range(start, len(lines)):
        lineno = i + 1
        raw = lines[i]
        line = raw.strip()
        if not line or line.startswith("%%"):
            continue
        low = line.lower()
        if low.startswith("title "):
            title = _clean_label(line[6:])
            continue
        if low.startswith(("participant ", "actor ")):
            found = _match_seq_participant(line)
            if found:
                _part(found[0], found[1])
            else:
                errors.append(
                    _err(
                        lineno, f"Unparseable participant: {raw.strip()!r}", "sequence participant"
                    )
                )
            continue
        if low.startswith(("activate ", "deactivate ")):
            activate_lines.append(lineno)
            continue
        if low.startswith(
            (
                "note ",
                "alt ",
                "else",
                "opt ",
                "loop ",
                "par ",
                "rect ",
                "box ",
                "end",
                "autonumber",
                "create participant",
                "destroy ",
            )
        ):
            group_lines.append(lineno)
            continue
        found = _match_seq_message(line)
        if found:
            src, kind, tgt, label = found
            _part(src)
            _part(tgt)
            messages.append(
                {
                    "id": f"m{len(messages) + 1}",
                    "from": _slug_id(src),
                    "to": _slug_id(tgt),
                    **({"label": label} if label else {}),
                    "kind": kind,
                }
            )
            continue
        errors.append(_err(lineno, f"Unparseable line: {raw.strip()!r}", "sequence line"))
    if activate_lines:
        warnings.append(
            f"Activation markers are not carried into the IR (first at line {activate_lines[0]})."
        )
    if group_lines:
        warnings.append(
            f"{len(group_lines)} group/annotation construct(s) "
            "(alt/loop/note/box/…) not carried into the IR "
            f"(first at line {group_lines[0]})."
        )
    if not participants and not messages:
        errors.append(_err(None, "No participants or messages found in sequenceDiagram."))
    doc = _seq_doc(title, [participants[p] for p in order], messages)
    nodes = [{"id": p, "label": participants[p]["label"], "shape": "box"} for p in order]
    return doc, nodes, [], "LR", errors, warnings


def _split_mermaid_statements(line: str) -> list[str]:
    """Split one physical line into Mermaid statements on top-level
    semicolons (FIX11-E2E). ``graph TD; A-->B`` and ``A-->B; B-->C``
    are valid Mermaid; without this the header swallowed the rest of
    its line and the import silently produced an empty/wrong diagram
    with valid=True. Semicolons inside quotes or node brackets
    (``A["a;b"]``) are label text, not separators."""
    parts: list[str] = []
    buf: list[str] = []
    quote = ""
    depth = 0
    for ch in line:
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = ""
            continue
        if ch in ("'", '"'):
            quote = ch
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth = max(0, depth - 1)
        elif ch == ";" and depth == 0:
            parts.append("".join(buf))
            buf = []
            continue
        buf.append(ch)
    parts.append("".join(buf))
    return [part for part in parts if part.strip()]


def _parse_mermaid(content: str):
    lines = content.splitlines()
    errors: list[dict] = []
    warnings: list[str] = []
    # Skip %%{init: ...}%% directives (possibly multi-line): style, not
    # structure — the editor re-applies the brand on render.
    body: list[str] = []
    in_init = False
    for line in lines:
        stripped = line.strip()
        if in_init:
            if "}%%" in stripped:
                in_init = False
            continue
        if stripped.startswith("%%{init"):
            if "}%%" not in stripped:
                in_init = True
            continue
        body.extend(_split_mermaid_statements(line) or [line])
    first = next(
        (i for i, ln in enumerate(body) if ln.strip() and not ln.strip().startswith("%%")), None
    )
    if first is None:
        return None, [], [], "LR", [_err(1, "Empty Mermaid source.")], warnings
    head = body[first].strip()
    m = re.match(r"^(flowchart|graph)\s+([A-Za-z]{2})\b", head)
    if m:
        return _parse_mermaid_flowchart(body, first + 1, m.group(2), errors, warnings)
    if head.startswith("sequenceDiagram"):
        return _parse_mermaid_sequence(body, first + 1, errors, warnings)
    kind = head.split()[0] if head.split() else head
    errors.append(
        _err(
            first + 1,
            f"Unsupported Mermaid diagram kind {kind!r} — import "
            "supports flowchart and sequenceDiagram only.",
            kind,
        )
    )
    return None, [], [], "LR", errors, warnings


# ------------------------------------------------------------- PlantUML

_PUML_CLASS_RE = re.compile(r"^(?:abstract\s+class|class|interface|enum)\s+([A-Za-z_][\w.]*)")
_PUML_ASSOC_OP_RE = re.compile(r"^(?:[<|*o]{0,2})(?:-{2,}|\.{2,})(?:[>|*o]{0,2})$")
_PUML_UNSUPPORTED = (
    "usecase",
    "activity",
    "state",
    "component",
    "object",
    "deployment",
    "mindmap",
    "gantt",
    "wbs",
    "json",
    "yaml",
    "regex",
    "salt",
    "board",
    "chronology",
    "timing",
    "nwdiag",
    "ebnf",
    "ditaa",
)


class _PlantUmlParser:
    """Line parser for PlantUML class + sequence diagrams.

    A class (not a closure-heavy function) so each dispatch step is
    its own small method: the line dispatcher is one branch per source
    construct by nature, and splitting it keeps every method under
    the complexity limits. Kind rule: the first structural line
    decides class vs sequence; a line of the other kind is an error.
    """

    def __init__(self):
        self.errors: list[dict] = []
        self.warnings: list[str] = []
        self.kind: str | None = None
        self.title = "Imported PlantUML diagram"
        self.components: dict[str, dict] = {}
        self.comp_order: list[str] = []
        self.connections: list[dict] = []
        self.participants: dict[str, dict] = {}
        self.part_order: list[str] = []
        self.messages: list[dict] = []
        self.class_members: dict[str, int] = {}
        self.in_class: str | None = None
        self.brace_depth = 0
        self.group_lines: list[int] = []
        self.activate_lines: list[int] = []

    def _comp(self, cid: str) -> str:
        cid = _slug_id(cid)
        if cid not in self.components:
            self.components[cid] = {"id": cid, "type": "module", "label": cid}
            self.comp_order.append(cid)
            self.class_members[cid] = 0
        return cid

    def _part(self, pid: str, label: str | None = None):
        pid = _slug_id(pid)
        if pid not in self.participants:
            self.participants[pid] = {"id": pid, "label": _clean_label(label or pid)}
            self.part_order.append(pid)

    @staticmethod
    def _preamble(lines: list[str]) -> tuple[list[str], list[str]]:
        """Strip @startuml/@enduml, comments, includes and skinparams.
        Returns (body lines, warnings)."""
        warnings: list[str] = []
        body: list[str] = []
        for lineno, line in enumerate(lines, 1):
            stripped = line.strip()
            if stripped in ("@startuml", "@enduml") or stripped.startswith("'"):
                continue
            if stripped.startswith(("!include", "!theme")):
                warnings.append(
                    f"Include/theme directive skipped (line {lineno}); no external fetch is done."
                )
                continue
            if stripped.startswith("skinparam"):
                warnings.append(
                    "skinparam style directives are skipped; Sangam tokens apply instead."
                )
                continue
            body.append(line)
        return body, warnings

    def _assoc_or_msg(self, line: str, lineno: int) -> bool:
        """Association or message line? Returns True when handled.
        "-->" is BOTH a class association and a sequence return arrow
        in PlantUML, so the declared kind decides which reading wins
        (a sequence doc reads it as a message; an undecided doc reads
        it as an association)."""
        assoc = re.match(
            r"^([A-Za-z_][\w.]*)\s*(?:\"[^\"]*\"\s*)?"
            r"(\S+)\s*(?:\"[^\"]*\"\s*)?([A-Za-z_][\w.]*)\s*"
            r"(?::\s*(.+))?$",
            line,
        )
        is_assoc = bool(assoc and _PUML_ASSOC_OP_RE.match(assoc.group(2)))
        msg = re.match(
            r"^([A-Za-z_][\w.]*)\s*([<\-o.]+[>x\)o]?)\s*"
            r"([A-Za-z_][\w.]*)\s*(?::\s*(.*))?$",
            line,
        )
        is_msg = bool(
            msg
            and set(msg.group(2)) <= set("<-.ox)>")
            and ("-" in msg.group(2) or "." in msg.group(2))
        )
        if is_assoc and (self.kind != "sequence" or not is_msg):
            if self.kind == "sequence":
                self.errors.append(
                    _err(
                        lineno,
                        "Association in a sequence diagram — one PlantUML kind per file.",
                        "association",
                    )
                )
                return True
            self.kind = "class"
            src, tgt = self._comp(assoc.group(1)), self._comp(assoc.group(3))
            label = _clean_label(assoc.group(4)) if assoc.group(4) else ""
            self.connections.append(
                {
                    "id": f"c{len(self.connections) + 1}",
                    "from": src,
                    "to": tgt,
                    **({"label": label} if label else {}),
                }
            )
            return True
        if is_msg:
            if self.kind == "class":
                self.errors.append(
                    _err(
                        lineno,
                        "Message in a class diagram — one PlantUML kind per file.",
                        "message",
                    )
                )
                return True
            self.kind = "sequence"
            arrow = msg.group(2)
            arrow_kind = (
                "async"
                if ("x" in arrow or ")" in arrow)
                else "return"
                if arrow.startswith("--") or ".." in arrow
                else "sync"
            )
            self._part(msg.group(1))
            self._part(msg.group(3))
            label = _clean_label(msg.group(4)) if msg.group(4) else ""
            self.messages.append(
                {
                    "id": f"m{len(self.messages) + 1}",
                    "from": _slug_id(msg.group(1)),
                    "to": _slug_id(msg.group(3)),
                    **({"label": label} if label else {}),
                    "kind": arrow_kind,
                }
            )
            return True
        return False

    def _declare(self, line: str, lineno: int) -> bool:
        """Class / participant declaration line? Returns True when handled."""
        m = _PUML_CLASS_RE.match(line)
        if m:
            if self.kind == "sequence":
                self.errors.append(
                    _err(
                        lineno,
                        "Class declaration in a sequence diagram — one PlantUML kind per file.",
                        "class declaration",
                    )
                )
                return True
            self.kind = "class"
            self._comp(m.group(1))
            if "{" in line:
                self.in_class = m.group(1)
                self.brace_depth = line.count("{") - line.count("}")
                if self.brace_depth <= 0:
                    self.in_class = None
            return True
        m = re.match(
            r"^(participant|actor|boundary|control|entity|database|collections)"
            r"\s+([A-Za-z_][\w.]*)(?:\s+as\s+(.+))?$",
            line,
            re.IGNORECASE,
        )
        if m:
            if self.kind == "class":
                self.errors.append(
                    _err(
                        lineno,
                        "Participant in a class diagram — one PlantUML kind per file.",
                        "participant",
                    )
                )
                return True
            self.kind = "sequence"
            self._part(m.group(2), m.group(3))
            return True
        return False

    def _line(self, raw: str, lineno: int):
        line = raw.strip()
        if not line:
            return
        low = line.lower()
        if self.in_class is not None:
            self.brace_depth += line.count("{") - line.count("}")
            if self.brace_depth <= 0:
                self.in_class = None
                self.brace_depth = 0
            elif line not in ("{", "}"):
                self.class_members[_slug_id(self.in_class)] += 1
        elif low.startswith("title "):
            self.title = _clean_label(line[6:])
        elif (low.split()[0].rstrip(":") if low.split() else "") in _PUML_UNSUPPORTED:
            first_word = low.split()[0].rstrip(":")
            self.errors.append(
                _err(
                    lineno,
                    f"Unsupported PlantUML diagram kind {first_word!r} — "
                    "import supports class and sequence diagrams only.",
                    first_word,
                )
            )
        elif self._declare(line, lineno):
            pass
        elif low.startswith(("activate ", "deactivate ")):
            self.activate_lines.append(lineno)
        elif low.startswith(
            (
                "note ",
                "alt ",
                "else",
                "opt ",
                "loop ",
                "group ",
                "end",
                "autonumber",
                "hide ",
                "show ",
                "==",
                "divider",
                "delay",
                "hnote ",
                "rnote ",
            )
        ):
            self.group_lines.append(lineno)
        elif self._assoc_or_msg(line, lineno):
            pass
        else:
            self.errors.append(_err(lineno, f"Unparseable line: {raw.strip()!r}", "plantuml line"))

    def parse(self, content: str):
        body, preamble_warnings = self._preamble(content.splitlines())
        self.warnings.extend(preamble_warnings)
        if not any(ln.strip() for ln in body):
            return None, [], [], "LR", [_err(1, "Empty PlantUML source.")], self.warnings
        for i, raw in enumerate(body):
            self._line(raw, i + 1)
        if self.activate_lines:
            self.warnings.append(
                "Activation markers are not carried into the IR "
                f"(first at line {self.activate_lines[0]})."
            )
        if self.group_lines:
            self.warnings.append(
                f"{len(self.group_lines)} group/annotation construct(s) "
                "not carried into the IR "
                f"(first at line {self.group_lines[0]})."
            )
        if self.kind is None and not self.errors:
            self.errors.append(
                _err(
                    None,
                    "No class or sequence constructs found — "
                    "import supports PlantUML class and sequence "
                    "diagrams only.",
                )
            )
        if self.errors:
            return None, [], [], "LR", self.errors, self.warnings
        if self.kind == "sequence":
            doc = _seq_doc(
                self.title, [self.participants[p] for p in self.part_order], self.messages
            )
            nodes = [
                {"id": p, "label": self.participants[p]["label"], "shape": "box"}
                for p in self.part_order
            ]
            return doc, nodes, [], "LR", self.errors, self.warnings
        for cid in self.comp_order:
            if self.class_members.get(cid):
                self.components[cid]["sublabel"] = f"{self.class_members[cid]} members"
        doc = _arch_doc(self.title, [self.components[c] for c in self.comp_order], self.connections)
        nodes = [
            {
                "id": c,
                "label": self.components[c]["label"],
                "sublabel": self.components[c].get("sublabel", ""),
                "shape": "box",
            }
            for c in self.comp_order
        ]
        return doc, nodes, self.connections, "LR", self.errors, self.warnings


def _parse_plantuml(content: str):
    return _PlantUmlParser().parse(content)


def _drawio_edges(cells, nodes: dict, warnings: list[str]) -> list[dict]:
    """mxCell edges -> IR connections (both ends must map to shapes)."""
    edges: list[dict] = []
    for cell in cells:
        if cell.get("edge") != "1":
            continue
        value = (cell.get("value") or "").strip()
        src, tgt = cell.get("source"), cell.get("target")
        if not src or not tgt or src not in nodes or tgt not in nodes:
            warnings.append(
                f"Skipped a connector without both ends mapped to shapes (cell {cell.get('id')})."
            )
            continue
        label = _clean_label(value) if value else ""
        edges.append(
            {
                "id": f"e{len(edges) + 1}",
                "from": nodes[src][0],
                "to": nodes[tgt][0],
                **({"label": label} if label else {}),
            }
        )
    return edges


def _parse_drawio(content: str):
    errors: list[dict] = []
    warnings: list[str] = [
        "Draw.io import is structural: only basic shapes and connectors are converted."
    ]
    if "<!ENTITY" in content.upper():
        # P12-STRESS: internal entities expand inside the XML parser
        # (billion-laughs); a real draw.io file never needs them.
        errors.append(_err(None, "draw.io XML with <!ENTITY declarations "
                           "is refused (entity expansion).", "draw.io XML"))
        return None, [], [], "LR", errors, warnings
    try:
        root = ET.fromstring(content)
    except ET.ParseError as exc:
        line, col = exc.position if exc.position else (None, None)
        errors.append(
            _err(
                line,
                f"Could not parse draw.io XML: {exc}" + (f" (column {col})" if col else ""),
                "draw.io XML",
            )
        )
        return None, [], [], "LR", errors, warnings
    nodes: dict[str, tuple[str, str]] = {}  # cell id -> (node id, shape)
    order: list[tuple[str, str, str]] = []
    placed: dict[str, dict] = {}
    edges: list[dict] = []
    cells = [c for c in root.iter("mxCell") if c.get("vertex") == "1" or c.get("edge") == "1"]
    for cell in cells:
        if cell.get("vertex") != "1":
            continue
        value = (cell.get("value") or "").strip()
        style = cell.get("style") or ""
        if not value:
            warnings.append(f"Skipped a shape with no label text (cell {cell.get('id')}).")
            continue
        node_id = f"N{len(order) + 1}"
        if "ellipse" in style:
            shape = "round"
        elif "rhombus" in style or "diamond" in style:
            shape = "diamond"
        elif "image" in style or "swimlane" in style:
            warnings.append(
                f"Shape '{value[:40]}' uses an unsupported style; "
                f"rendered as a plain box (cell {cell.get('id')})."
            )
            shape = "box"
        else:
            shape = "box"
        nodes[cell.get("id", node_id)] = (node_id, shape)
        order.append((node_id, shape, _clean_label(value)))
        geo = cell.find("mxGeometry")
        if geo is not None:
            try:
                x, y = float(geo.get("x", 0)), float(geo.get("y", 0))
                w, h = float(geo.get("width", 120)), float(geo.get("height", 48))
                placed[node_id] = {
                    "id": node_id,
                    "label": _clean_label(value),
                    "shape": shape,
                    "x": _snap(x),
                    "y": _snap(y),
                    "w": _snap(max(GRID, w)),
                    "h": _snap(max(GRID, h)),
                }
            except (TypeError, ValueError, OverflowError):
                warnings.append(
                    f"Shape '{value[:40]}' has non-numeric "
                    f"geometry; placed on the grid instead "
                    f"(cell {cell.get('id')})."
                )
    edges = _drawio_edges(cells, nodes, warnings)
    components = [{"id": nid, "type": "module", "label": label} for nid, _shape, label in order]
    doc = _arch_doc("Imported draw.io diagram", components, edges)
    layout = [
        placed.get(nid, {"id": nid, "label": label, "shape": shape}) for nid, shape, label in order
    ]
    return doc, layout, edges, "LR", errors, warnings


def _excalidraw_edges(arrows: list[dict], nodes: dict, warnings: list[str]) -> list[dict]:
    """Bound arrows -> IR connections (both ends must bind to shapes)."""
    edges: list[dict] = []
    for arrow in arrows:
        start = (arrow.get("startBinding") or {}).get("elementId")
        end = (arrow.get("endBinding") or {}).get("elementId")
        if not start or not end or start not in nodes or end not in nodes:
            warnings.append("Skipped an arrow without both ends bound to shapes.")
            continue
        edges.append({"id": f"e{len(edges) + 1}", "from": nodes[start][0], "to": nodes[end][0]})
    return edges


# ---------------------------------------------------------- Excalidraw


def _parse_excalidraw(content: str):
    errors: list[dict] = []
    warnings: list[str] = [
        "Excalidraw import is structural: only rectangles, "
        "ellipses, diamonds, text, and arrows are converted."
    ]
    try:
        data = json.loads(content)
    except (ValueError, RecursionError) as exc:
        line = getattr(exc, "lineno", None)
        col = getattr(exc, "colno", None)
        errors.append(
            _err(
                line,
                f"Could not parse Excalidraw JSON: {exc}" + (f" (column {col})" if col else ""),
                "excalidraw JSON",
            )
        )
        return None, [], [], "LR", errors, warnings
    elements = data.get("elements", []) if isinstance(data, dict) else []
    shape_labels: dict[str, str] = {}
    for el in elements:
        if isinstance(el, dict) and el.get("type") == "text" and el.get("containerId"):
            shape_labels[el["containerId"]] = _clean_label(str(el.get("text", "")))
    nodes: dict[str, tuple[str, str]] = {}
    order: list[tuple[str, str, str]] = []
    placed: dict[str, dict] = {}
    arrows: list[dict] = []

    def _add_shape(el: dict, idx: int):
        node_id = f"N{len(order) + 1}"
        etype = el.get("type")
        label = shape_labels.get(
            el.get("id"), _clean_label(str(el.get("name") or el.get("id") or "Shape"))
        )
        shape = {"rectangle": "box", "ellipse": "round", "diamond": "diamond"}[etype]
        nodes[el.get("id")] = (node_id, shape)
        order.append((node_id, shape, label))
        try:
            x, y = float(el.get("x", 0)), float(el.get("y", 0))
            w, h = float(el.get("width", 120)), float(el.get("height", 48))
            placed[node_id] = {
                "id": node_id,
                "label": label,
                "shape": shape,
                "x": _snap(x),
                "y": _snap(y),
                "w": _snap(max(GRID, w)),
                "h": _snap(max(GRID, h)),
            }
        except (TypeError, ValueError, OverflowError):
            warnings.append(
                f"Shape '{label[:40]}' has non-numeric "
                f"geometry; placed on the grid instead "
                f"(element {idx})."
            )

    for idx, el in enumerate(elements):
        if not isinstance(el, dict):
            continue
        etype = el.get("type")
        if etype in ("rectangle", "ellipse", "diamond"):
            _add_shape(el, idx)
        elif etype == "text" and not el.get("containerId"):
            node_id = f"N{len(order) + 1}"
            nodes[el.get("id")] = (node_id, "box")
            order.append((node_id, "box", _clean_label(str(el.get("text", "")))))
        elif etype == "arrow":
            arrows.append(el)
        elif etype in ("line", "freedraw", "image", "frame", "selection"):
            warnings.append(f"Skipped unsupported element of type '{etype}' (element {idx}).")
    edges = _excalidraw_edges(arrows, nodes, warnings)
    components = [{"id": nid, "type": "module", "label": label} for nid, _shape, label in order]
    doc = _arch_doc("Imported Excalidraw diagram", components, edges)
    layout = [
        placed.get(nid, {"id": nid, "label": label, "shape": shape}) for nid, shape, label in order
    ]
    return doc, layout, edges, "LR", errors, warnings


# ---------------------------------------------------------------- entry

_PARSERS = {
    "mermaid": _parse_mermaid,
    "plantuml": _parse_plantuml,
    "drawio": _parse_drawio,
    "excalidraw": _parse_excalidraw,
}


def import_diagram_ir(fmt: str, content: str) -> dict:
    """Parse ``content`` in ``fmt`` into the ``diagram_ir`` model.

    Returns ``{format, diagram, nodes, verification, errors, warnings,
    mermaid}``. ``diagram`` is ``None`` whenever ``errors`` is non-empty
    — a failed import yields no partial IR. On success ``nodes`` are the
    computed layout nodes and ``verification`` is the existing
    ``verify_layout`` result (4px grid, overlap, clipping, contrast +
    the P-08 style pass); callers must not render when
    ``verification["valid"]`` is false."""
    fmt = (fmt or "").lower()
    if fmt not in _PARSERS:
        raise ValueError(
            "That file kind is not supported here. Choose "
            f"one of: {', '.join(SUPPORTED_FORMATS)}. "
            "Nothing was imported."
        )
    if len(content or "") > MAX_IMPORT_CHARS:
        return {
            "format": fmt,
            "diagram": None,
            "nodes": [],
            "verification": {"valid": False, "findings": []},
            "errors": [_err(None, f"Diagram source is too large to import "
                             f"({len(content):,} characters; the limit is "
                             f"{MAX_IMPORT_CHARS:,}). Split it into smaller "
                             "diagrams.")],
            "warnings": [],
            "mermaid": None,
        }
    if not (content or "").strip():
        return {
            "format": fmt,
            "diagram": None,
            "nodes": [],
            "verification": {"valid": False, "findings": []},
            "errors": [_err(1, "Empty input — nothing to import.")],
            "warnings": [],
            "mermaid": None,
        }
    # Every parser returns the same 6-tuple, wrapped as a ParsedResult.
    parsed = ParsedResult(*_PARSERS[fmt](content))
    if parsed.doc is None or parsed.errors:
        return {
            "format": fmt,
            "diagram": None,
            "nodes": [],
            "verification": {"valid": False, "findings": []},
            "errors": _cap_reported(parsed.errors, "errors"),
            "warnings": _cap_reported(parsed.warnings, "warnings"),
            "mermaid": None,
        }
    doc = parsed.doc
    node_count = len(doc.get("components") or doc.get("participants") or [])
    edge_count = len(doc.get("connections") or doc.get("messages") or [])
    if node_count > MAX_IMPORT_NODES or edge_count > MAX_IMPORT_EDGES:
        return {
            "format": fmt,
            "diagram": None,
            "nodes": [],
            "verification": {"valid": False, "findings": []},
            "errors": [_err(None, f"This diagram has {node_count:,} nodes "
                             f"and {edge_count:,} connections; import is "
                             f"capped at {MAX_IMPORT_NODES:,} nodes and "
                             f"{MAX_IMPORT_EDGES:,} connections so layout "
                             "stays fast on this machine. Split it into "
                             "smaller diagrams.")],
            "warnings": _cap_reported(parsed.warnings, "warnings"),
            "mermaid": None,
        }
    return _finish_import(fmt, parsed)


def _cap_reported(items: list, kind: str) -> list:
    """First _MAX_REPORTED entries plus an honest summary of the rest
    (a 20k-line junk file must not return 20k error rows)."""
    if len(items) <= _MAX_REPORTED:
        return items
    extra = len(items) - _MAX_REPORTED
    if kind == "errors":
        summary = _err(None, f"...and {extra:,} more errors (only the "
                       f"first {_MAX_REPORTED} are shown).")
    elif kind == "findings":
        summary = {"code": "more-findings",
                   "message": f"...and {extra:,} more findings (only the "
                              f"first {_MAX_REPORTED} are shown).",
                   "supportedFixes": "Fix the findings above, then re-import."}
    else:
        summary = (f"...and {extra:,} more warnings (only the first "
                   f"{_MAX_REPORTED} are shown).")
    return [*items[:_MAX_REPORTED], summary]


def _finish_import(fmt: str, parsed: ParsedResult) -> dict:
    """Validate + lay out + verify a parsed doc (shared success path)."""
    doc = parsed.doc
    diags = validate_diagram(doc)
    if diags:
        return {
            "format": fmt,
            "diagram": None,
            "nodes": [],
            "verification": {"valid": False, "findings": []},
            "errors": _cap_reported(
                [_err(None, d["message"], d["code"]) for d in diags], "errors"),
            "warnings": _cap_reported(parsed.warnings, "warnings"),
            "mermaid": None,
        }
    placed, _ = doc_to_layout_nodes(doc, parsed.nodes or None, parsed.direction)
    # Sequence participants are laid out in a row by _compute_layout;
    # for verification, place them in a row here too so the check sees
    # the geometry that will actually render. ``placed`` keeps the
    # parser's source order, so the row order matches the export.
    if doc.get("diagram_type") == "sequence":
        for i, node in enumerate(placed):
            node["x"], node["y"], node["w"], node["h"] = 40 + i * 220, 40, 160, 48
    canvas = _canvas_for(placed)
    findings = verify_layout(
        placed, accent=ACCENT_DEFAULT, canvas=canvas, background=SVG_BACKGROUND
    )
    return {
        "format": fmt,
        "diagram": doc,
        "nodes": placed,
        "verification": {"valid": findings == [],
                         "findings": _cap_reported(findings, "findings")},
        "errors": [],
        "warnings": _cap_reported(parsed.warnings, "warnings"),
        "mermaid": _ir_to_mermaid(doc),
    }
