"""
backend/diagrams.py — editorial diagram catalogue, style guide, brand
profiles, and best-effort import (cathrynlavery/diagram-design analogue).

Style guide, as code:
- ONE accent color per diagram (the one or two things that matter);
- 1px hairline strokes, no shadows, coordinates on a 4px grid (a guide
  for the author, not an automated check — overlap/clipping checks are
  VISUAL: this module cannot detect overlapping nodes or clipped labels
  from Mermaid source alone, and never claims to).
- Templates ship with the guide defaults applied: a single accent
  (__ACCENT__ placeholder) and hairline styling via a Mermaid init
  directive.

Lint (POST /api/diagrams/lint) checks only what IS statically
checkable from source: more than one accent hex color, node count > 60,
any label > 60 chars, missing title. Everything else is a visual check.

Brands: stored in a small SQL table (Batch 2 precedent). Applying a
brand substitutes __ACCENT__ (and __FONT__ where the template's init
directive supports it).

Import is BEST-EFFORT, always: Mermaid passes through + lint; draw.io
XML (stdlib xml) maps basic shapes (rect/ellipse/diamond/text) to
nodes and connectors to edges; Excalidraw JSON maps rectangles/
ellipses/diamonds/text to nodes and arrows to edges. Anything else
becomes a warning — never an invented node. Both converters say so in
their warnings and the UI repeats it.
"""
from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET



# P40-PERF: tables live in the light diagram_models module (startup
# registration must not compile this module); re-exported
# identical so existing importers are unchanged.
from .diagram_models import (  # noqa: F401,E402
    DEFAULT_ACCENT,
    DEFAULT_FONT,
    DiagramBrand,
)


_INIT = (
    "%%{init: {'theme': 'base', 'themeVariables': "
    "{'primaryColor': '__ACCENT__', 'primaryBorderColor': '__ACCENT__', "
    "'lineColor': '__ACCENT__', 'fontFamily': '__FONT__'}}}%%\n"
)

# id, name, one-line use, mermaid template ({{label}} style placeholders
# are plain text the user edits; __ACCENT__/__FONT__ are brand slots).
CATALOGUE: list[dict] = [
    {"id": "flowchart", "name": "Flowchart", "use": "Steps and decisions in a process.",
     "template": _INIT + "flowchart TD\n    A[Start] --> B{Decision?}\n    B -- Yes --> C[Done]\n    B -- No --> A"},
    {"id": "sequence", "name": "Sequence diagram", "use": "Messages between actors over time.",
     "template": _INIT + "sequenceDiagram\n    actor User\n    participant App\n    User->>App: Request\n    App-->>User: Response"},
    {"id": "class", "name": "Class diagram", "use": "Classes, fields, and relationships.",
     "template": _INIT + "classDiagram\n    class Order {\n        +String id\n        +total()\n    }\n    Order --> Customer"},
    {"id": "er", "name": "ER diagram", "use": "Entities and their relationships.",
     "template": _INIT + "erDiagram\n    CUSTOMER ||--o{ ORDER : places\n    ORDER ||--|{ LINE-ITEM : contains"},
    {"id": "state", "name": "State diagram", "use": "States and transitions of one thing.",
     "template": _INIT + "stateDiagram-v2\n    [*] --> Idle\n    Idle --> Running : start\n    Running --> Idle : stop"},
    {"id": "gantt", "name": "Gantt chart", "use": "Tasks on a timeline.",
     "template": _INIT + "gantt\n    title Project plan\n    dateFormat YYYY-MM-DD\n    section Build\n    Design : 2026-01-05, 5d\n    Implement : 10d"},
    {"id": "pie", "name": "Pie chart", "use": "Shares of a whole.",
     "template": _INIT + "pie title Share\n    \"Alpha\" : 45\n    \"Beta\" : 35\n    \"Other\" : 20"},
    {"id": "journey", "name": "User journey", "use": "How a person feels across steps.",
     "template": _INIT + "journey\n    title Buying a ticket\n    section Discover\n      Search : 4: User\n      Compare : 3: User"},
    {"id": "mindmap", "name": "Mind map", "use": "Ideas branching from a central topic.",
     "template": _INIT + "mindmap\n  root((Topic))\n    Idea one\n    Idea two"},
    {"id": "git-graph", "name": "Git graph", "use": "Branches, merges, and releases.",
     "template": _INIT + "gitGraph\n    commit\n    branch feature\n    checkout feature\n    commit\n    checkout main\n    merge feature"},
    {"id": "quadrant", "name": "Quadrant chart", "use": "Two-by-two prioritisation (impact vs effort).",
     "template": _INIT + "quadrantChart\n    title Impact vs effort\n    x-axis Low effort --> High effort\n    y-axis Low impact --> High impact\n    quadrant-1 Do first\n    \"Quick win\": [0.2, 0.8]"},
    {"id": "timeline", "name": "Timeline", "use": "Events in chronological order.",
     "template": _INIT + "timeline\n    title Product history\n    2024 : Launch\n    2025 : Version two"},
    {"id": "sankey", "name": "Sankey diagram", "use": "Flows between stages, sized by volume.",
     "template": _INIT + "sankey-beta\n\n    Source A, Stage One, 10\n    Stage One, Done, 8\n    Source A, Done, 2"},
    # P16-REF2: wider editorial catalogue (mechanism adapted idea-level
    # from a 54-type diagram skill, MIT; templates are Sangam's own
    # Mermaid, one accent, hairlines, no shadows — see lint below).
    {"id": "architecture", "name": "Architecture", "use": "Parts of a system and how they connect.",
     "template": _INIT + "flowchart LR\n    title[Architecture]\n    User --> App[App]\n    App --> API[API]\n    API --> DB[(Database)]\n    API --> Cache[(Cache)]"},
    {"id": "deployment", "name": "Deployment", "use": "Where each part runs.",
     "template": _INIT + "flowchart TD\n    title[Deployment]\n    subgraph Laptop\n        App[App]\n    end\n    subgraph Server\n        API[API] --> DB[(Database)]\n    end\n    App --> API"},
    {"id": "dependency", "name": "Dependency graph", "use": "What depends on what.",
     "template": _INIT + "flowchart TD\n    title[Dependencies]\n    App --> Core\n    App --> UI\n    Core --> Storage\n    UI --> Core"},
    {"id": "org-chart", "name": "Org chart", "use": "Who reports to whom.",
     "template": _INIT + "flowchart TD\n    title[Team]\n    Lead --> Maker[Maker]\n    Lead --> Checker[Checker]"},
    {"id": "swimlane", "name": "Swimlane", "use": "Steps split by who does them.",
     "template": _INIT + "flowchart LR\n    title[Swimlane]\n    subgraph Person\n        Ask[Ask]\n    end\n    subgraph App\n        Do[Do the work] --> Show[Show result]\n    end\n    Ask --> Do"},
    {"id": "layer-stack", "name": "Layer stack", "use": "Layers, top to bottom.",
     "template": _INIT + "flowchart TD\n    title[Layers]\n    Screen[Screen] --> Logic[Logic]\n    Logic --> Data[Data]"},
    {"id": "tree", "name": "Tree", "use": "One root, branching choices.",
     "template": _INIT + "flowchart TD\n    title[Tree]\n    Root --> Left\n    Root --> Right\n    Left --> Leaf"},
    {"id": "nested", "name": "Nested boxes", "use": "What sits inside what.",
     "template": _INIT + "flowchart TD\n    title[Nested]\n    subgraph Outer[Outer]\n        subgraph Inner[Inner]\n            Core[Core]\n        end\n    end"},
    {"id": "loop", "name": "Loop", "use": "A cycle that repeats.",
     "template": _INIT + "flowchart LR\n    title[Loop]\n    Plan --> Make\n    Make --> Check\n    Check --> Plan"},
    {"id": "kanban", "name": "Kanban board", "use": "Work by stage: to do, doing, done.",
     "template": _INIT + "kanban\n    Todo[To do]\n        task1[First task]\n    Doing[Doing]\n        task2[Second task]\n    Done[Done]\n        task3[Third task]"},
    {"id": "fishbone", "name": "Fishbone", "use": "Causes grouped around one effect.",
     "template": _INIT + "flowchart LR\n    title[Causes]\n    People --> Effect[Effect]\n    Process --> Effect\n    Tools --> Effect\n    Data --> Effect"},
    {"id": "wardley", "name": "Value map", "use": "Visible to hidden, new to standard.",
     "template": _INIT + "quadrantChart\n    title Value map\n    x-axis New --> Standard\n    y-axis Hidden --> Visible\n    quadrant-1 Visible and standard\n    \"Your feature\": [0.3, 0.8]"},
]


# ------------------------------------------------------------------ lint

_HEX_RE = re.compile(r"#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")
_NODE_RE = re.compile(r"\b([A-Za-z0-9_]+)\s*[\[{(]")
_LABEL_RE = re.compile(r"[\[{(]([^\]})]{1,})[\]})]")


_MERMAID_HEADERS = (
    "flowchart", "graph", "sequenceDiagram", "classDiagram",
    "stateDiagram", "stateDiagram-v2", "erDiagram", "gantt",
    "pie", "journey", "userJourney", "gitGraph", "mindmap",
    "timeline", "quadrantChart", "sankey-beta", "sankey",
    "xychart-beta", "block-beta", "packet-beta", "architecture-beta",
    "kanban", "radar-beta", "treemap-beta", "requirementDiagram",
    "C4Context", "C4Container", "C4Component", "C4Dynamic",
    "C4Deployment", "zenuml",
)


def lint_mermaid(mermaid: str) -> list[dict]:
    """Statically checkable style-guide issues only."""
    issues: list[dict] = []
    text = mermaid or ""
    # P51B5-B: plain prose ("yeh diagram nahi hai") linted as
    # nearly fine — only a missing-title hint — so a broken or
    # non-diagram paste looked accepted. The first meaningful
    # line must name a diagram type (init directives and
    # frontmatter may precede it).
    first = ""
    in_frontmatter = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped == "---":
            in_frontmatter = not in_frontmatter
            continue
        if in_frontmatter or not stripped \
                or stripped.startswith("%%"):
            continue
        first = stripped
        break
    if not first or not any(
            first == header or first.startswith(header + " ")
            or first.startswith(header + "\t")
            for header in _MERMAID_HEADERS):
        issues.append({
            "level": "error", "rule": "not-a-diagram",
            "message": "This does not look like a diagram yet — "
                       "the first line should name the type, "
                       "like \"flowchart TD\" or "
                       "\"sequenceDiagram\".",
        })
    accents = sorted({h.lower() for h in _HEX_RE.findall(text)})
    if len(accents) > 1:
        issues.append({
            "level": "warn", "rule": "multiple-accent-colors",
            "message": f"More than one accent hex color found ({', '.join(accents)}); the style guide allows one.",
        })
    nodes = {m.group(1) for m in _NODE_RE.finditer(text)}
    # Sequence/ER/git lines also define participants; count them loosely.
    if len(nodes) > 60:
        issues.append({
            "level": "warn", "rule": "too-many-nodes",
            "message": f"{len(nodes)} nodes found; keep diagrams at or under 60 nodes.",
        })
    for m in _LABEL_RE.finditer(text):
        label = m.group(1).strip()
        if len(label) > 60:
            issues.append({
                "level": "warn", "rule": "label-too-long",
                "message": f"Label over 60 chars: {label[:60]}…",
            })
            break
    if not re.search(r"(?m)^\s*(title|accTitle)\b", text) and "title" not in text.lower():
        issues.append({
            "level": "hint", "rule": "missing-title",
            "message": "No title found — add one so the diagram stands alone.",
        })
    # P16-REF2: the editorial rules that ARE statically checkable —
    # no shadows/filters, no emoji decoration in labels.
    if re.search(r"drop[-]shadow|box[-]shadow|text[-]shadow|filter\s*:", text, re.I):
        issues.append({
            "level": "warn", "rule": "shadow-effect",
            "message": "Shadow or filter effect found; the style guide is flat — hairlines only, no shadows.",
        })
    if re.search(r"[\U0001F300-\U0001FAFF☀-➿]", text):
        issues.append({
            "level": "warn", "rule": "emoji-label",
            "message": "Emoji in a label; plain words read better and print cleanly.",
        })
    return issues


# ----------------------------------------------------------------- brands


def apply_brand(template: str, accent: str, font: str | None = None) -> str:
    """Substitute brand slots in a template. Unknown slots stay as-is."""
    out = template.replace("__ACCENT__", accent or DEFAULT_ACCENT)
    out = out.replace("__FONT__", font or DEFAULT_FONT)
    return out


# ----------------------------------------------------------------- import

def _safe_label(raw: str) -> str:
    label = re.sub(r"\s+", " ", (raw or "").strip())
    return label.replace("[", "(").replace("]", ")").replace("{", "(").replace("}", ")") or "Untitled"


def import_mermaid(content: str) -> dict:
    return {"mermaid": content, "warnings": ["Mermaid import is a pass-through: lint results below are the only checks applied."] + [
        f"{i['rule']}: {i['message']}" for i in lint_mermaid(content)
    ]}


def import_drawio(content: str) -> dict:
    """Parse .drawio XML (stdlib xml) -> flowchart. Best-effort."""
    warnings = ["Draw.io import is best-effort: only basic shapes and connectors are converted."]
    # FIX4-SEC: ENTITY refusal parity with diagram_import — a real
    # draw.io file never needs entity declarations, and refusing
    # them removes the expansion surface instead of relying only
    # on expat's amplification limit.
    if "<!ENTITY" in (content or ""):
        return {"mermaid": "flowchart TD\n", "warnings": warnings + [
            "Draw.io XML with <!ENTITY declarations is refused "
            "(entity expansion)."]}
    try:
        root = ET.fromstring(content)
    except ET.ParseError as exc:
        return {"mermaid": "flowchart TD\n", "warnings": warnings + [f"Could not parse draw.io XML: {exc}"]}
    nodes: dict[str, tuple[str, str]] = {}  # cell id -> (node id, shape)
    edges: list[tuple[str, str, str]] = []
    order: list[tuple[str, str, str]] = []
    cells = [c for c in root.iter("mxCell")
             if c.get("vertex") == "1" or c.get("edge") == "1"]
    # Pass 1: vertices (edges are resolved in pass 2, whatever the order).
    for cell in cells:
        if cell.get("vertex") != "1":
            continue
        value = (cell.get("value") or "").strip()
        style = cell.get("style") or ""
        if not value:
            warnings.append("Skipped a shape with no label text.")
            continue
        node_id = f"N{len(order) + 1}"
        if "ellipse" in style:
            shape = "round"
        elif "rhombus" in style or "diamond" in style:
            shape = "diamond"
        elif "image" in style or "swimlane" in style:
            warnings.append(f"Shape '{value[:40]}' uses an unsupported style; rendered as a plain box.")
            shape = "box"
        else:
            shape = "box"
        nodes[cell.get("id", node_id)] = (node_id, shape)
        order.append((node_id, shape, _safe_label(value)))
    # Pass 2: edges.
    for cell in cells:
        if cell.get("edge") != "1":
            continue
        value = (cell.get("value") or "").strip()
        src, tgt = cell.get("source"), cell.get("target")
        if not src or not tgt or src not in nodes or tgt not in nodes:
            warnings.append("Skipped a connector without both ends mapped to shapes.")
            continue
        label = _safe_label(value)
        edges.append((nodes[src][0], nodes[tgt][0], label))
    lines = ["flowchart TD"]
    for node_id, shape, label in order:
        if shape == "diamond":
            lines.append(f"    {node_id}{{{label}}}")
        elif shape == "round":
            lines.append(f"    {node_id}({label})")
        else:
            lines.append(f"    {node_id}[{label}]")
    for src, tgt, label in edges:
        lines.append(f"    {src} --> {tgt}" if not label or label == "Untitled" else f"    {src} -- {label} --> {tgt}")
    return {"mermaid": "\n".join(lines) + "\n", "warnings": warnings}


def import_excalidraw(content: str) -> dict:
    """Parse Excalidraw JSON -> flowchart. Best-effort."""
    warnings = ["Excalidraw import is best-effort: only rectangles, ellipses, diamonds, text, and arrows are converted."]
    try:
        data = json.loads(content)
    except ValueError as exc:
        return {"mermaid": "flowchart TD\n", "warnings": warnings + [f"Could not parse Excalidraw JSON: {exc}"]}
    elements = data.get("elements", []) if isinstance(data, dict) else []
    # First pass: text bound to a shape becomes that shape's label.
    shape_labels: dict[str, str] = {}
    for el in elements:
        if isinstance(el, dict) and el.get("type") == "text" and el.get("containerId"):
            shape_labels[el["containerId"]] = _safe_label(str(el.get("text", "")))
    nodes: dict[str, tuple[str, str]] = {}
    order: list[tuple[str, str, str]] = []
    arrows: list[dict] = []
    for el in elements:
        if not isinstance(el, dict):
            continue
        etype = el.get("type")
        if etype in ("rectangle", "ellipse", "diamond"):
            node_id = f"N{len(order) + 1}"
            label = shape_labels.get(el.get("id"), _safe_label(str(el.get("name") or el.get("id") or "Shape")))
            shape = {"rectangle": "box", "ellipse": "round", "diamond": "diamond"}[etype]
            nodes[el.get("id")] = (node_id, shape)
            order.append((node_id, shape, label))
        elif etype == "text" and not el.get("containerId"):
            node_id = f"N{len(order) + 1}"
            nodes[el.get("id")] = (node_id, "box")
            order.append((node_id, "box", _safe_label(str(el.get("text", "")))))
        elif etype == "arrow":
            arrows.append(el)
        elif etype in ("line", "freedraw", "image", "frame", "selection"):
            warnings.append(f"Skipped unsupported element of type '{etype}'.")
    lines = ["flowchart TD"]
    for node_id, shape, label in order:
        if shape == "diamond":
            lines.append(f"    {node_id}{{{label}}}")
        elif shape == "round":
            lines.append(f"    {node_id}({label})")
        else:
            lines.append(f"    {node_id}[{label}]")
    for arrow in arrows:
        start = (arrow.get("startBinding") or {}).get("elementId")
        end = (arrow.get("endBinding") or {}).get("elementId")
        if not start or not end or start not in nodes or end not in nodes:
            warnings.append("Skipped an arrow without both ends bound to shapes.")
            continue
        lines.append(f"    {nodes[start][0]} --> {nodes[end][0]}")
    return {"mermaid": "\n".join(lines) + "\n", "warnings": warnings}


def import_diagram(fmt: str, content: str) -> dict:
    fmt = (fmt or "").lower()
    if fmt == "mermaid":
        return import_mermaid(content)
    if fmt == "drawio":
        return import_drawio(content)
    if fmt == "excalidraw":
        return import_excalidraw(content)
    raise ValueError("That file kind is not supported here. Choose one of: mermaid, drawio, or excalidraw. Nothing was imported.")
