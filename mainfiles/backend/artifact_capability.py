"""artifact_capability.py — artifact regeneration, React validation, chart
validation (SG-0335/0336/0338/0345, decisions D-DOC-5/D-DOC-7).

Regeneration here is deterministic re-derivation, never a model call:
with caller-supplied source it regenerates from that source; without it,
it re-validates and canonically re-serializes the current content. Model-
driven regeneration (re-prompting a provider) stays out — blocked on live
provider acceptance.
"""
from __future__ import annotations

import json
import math
import re

from .tools.charts import MAX_CHART_ROWS  # single home: tools/charts.py (SG-0591, D-CQ-5)
# SWARM-B-PERF: document_capability (68 KB, regex-heavy) is only
# needed when an artifact actually regenerates/validates, but this
# module is imported at startup via artifact_staging -> chats.
# Defer it to first use; identity is preserved (the real class is
# returned, never a local copy), and module __getattr__ keeps
# ``from .artifact_capability import DocumentCapabilityError``
# working for existing importers.
def _doc_error():
    from .document_capability import DocumentCapabilityError

    return DocumentCapabilityError


def __getattr__(name: str):
    if name in ("DocumentCapabilityError", "build_report",
                "extract_structured"):
        from . import document_capability

        return getattr(document_capability, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

ARTIFACT_TYPES = ("doc", "diagram", "chart", "code", "html", "design", "react", "spec", "figure", "sheet", "slides", "poster")
MAX_ARTIFACT_CONTENT_CHARS = 500_000

_REACT_BANNED = (
    re.compile(r"\bimport\s+[^;]+?from\b|\bimport\s*\(|require\s*\("),
    re.compile(r"\bfetch\s*\(|XMLHttpRequest|WebSocket\s*\("),
    re.compile(r"\bdocument\s*\.|\bwindow\s*\.|\blocalStorage\b|\bsessionStorage\b"),
    re.compile(r"\beval\s*\(|\bFunction\s*\(|<script\b"),
    re.compile(r"\buseEffect\b|\buseRef\b|\buseMemo\b|\buseCallback\b|\buseContext\b"),
)
_NODE_RE = re.compile(r"^([A-Za-z0-9_]+)\s*(?:\[([^\]]*)\]|\{([^}]*)\}|\(([^)]*)\))$")
_EDGE_RE = re.compile(r"^([A-Za-z0-9_]+)\s*-{1,2}\s*(?:([^-]+?)\s*-{1,2}\s*)?>\s*([A-Za-z0-9_]+)\s*$")


def validate_react_source(source: str) -> dict:
    """Validate a React artifact source against the documented subset (D-DOC-5).

    One `App` functional component, JSX, `useState`, `onClick`, `map`,
    conditionals, `className`/`style`. No imports, no fetch/effects, no
    DOM/window access, no external code — the component runs in a sandboxed
    iframe through the bundled mini-React runtime, with no CDN.
    """
    if not (source or "").strip():
        raise _doc_error()("A React artifact needs component source.")
    if len(source) > MAX_ARTIFACT_CONTENT_CHARS:
        raise _doc_error()("React source exceeds the 500,000-character limit.")
    if not re.search(r"\bfunction\s+App\s*\(|const\s+App\s*=\s*(?:\([^)]*\)|[^=]+?)\s*=>", source):
        raise _doc_error()("A React artifact must define an `App` functional component.")
    for pattern in _REACT_BANNED:
        match = pattern.search(source)
        if match:
            raise _doc_error()(
                "React artifacts run in a sandboxed subset: "
                f"unsupported construct {match.group(0)!r} is not allowed "
                "(no imports, fetch, effects, or DOM/window access)."
            )
    if source.count("{") != source.count("}"):
        raise _doc_error()("React source has unbalanced braces.")
    return {
        "component": "App",
        "uses_state": "useState" in source,
        "has_click": "onClick" in source,
        "has_map": ".map(" in source,
    }


def validate_chart_content(content: str) -> dict:
    """Validate chart JSON with the same rules as the frontend renderer."""
    try:
        chart = json.loads(content)
    except (ValueError, TypeError) as exc:
        raise _doc_error()(f"Chart content is not valid JSON: {exc}") from exc
    if not isinstance(chart, dict):
        raise _doc_error()("Chart content must be a JSON object.")
    title = chart.get("title")
    if not isinstance(title, str) or not title.strip() or len(title) > 240:
        raise _doc_error()("A chart needs a non-empty title (max 240 characters).")
    rows = chart.get("rows")
    if not isinstance(rows, list) or not rows or len(rows) > MAX_CHART_ROWS:
        raise _doc_error()(f"A chart needs 1–{MAX_CHART_ROWS} rows.")
    kind = chart.get("kind", "bar")
    if kind not in ("bar", "line"):
        raise _doc_error()("Chart kind must be 'bar' or 'line'.")
    if kind == "line" and len(rows) < 2:
        raise _doc_error()("A line chart needs at least 2 rows.")
    clean_rows = []
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("label"), str) or not row["label"].strip() \
                or len(row["label"]) > 160 or not isinstance(row.get("value"), (int, float)) \
                or isinstance(row.get("value"), bool) or not math.isfinite(row["value"]) \
                or abs(row["value"]) > 1e12:
            raise _doc_error()("Each chart row needs a label (max 160 chars) and a finite value.")
        clean_rows.append({"label": row["label"], "value": row["value"]})
    return {"title": title, "kind": kind, "rows": clean_rows}


def chart_from_rows(title: str, rows: list[dict], kind: str = "bar") -> dict:
    """Build a chart payload from structured rows (D-DOC-6)."""
    if kind not in ("bar", "line"):
        raise _doc_error()("Chart kind must be 'bar' or 'line'.")
    chart = validate_chart_content(json.dumps({"title": title, "kind": kind, "rows": rows}))
    return chart


def canonical_diagram(source: str) -> str:
    """Re-emit a flowchart source in canonical form (nodes then edges).

    Uses the same node/edge grammar as the frontend diagram renderer; a
    source with no nodes is not a diagram and is rejected.
    """
    lines = (source or "").splitlines()
    nodes: dict[str, dict] = {}
    edges: list[dict] = []
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        match = _NODE_RE.match(line)
        if match:
            shape = "box" if match.group(2) is not None else ("diamond" if match.group(3) is not None else "round")
            label = (match.group(2) or match.group(3) or match.group(4) or "").strip() or match.group(1)
            nodes[match.group(1)] = {"label": label, "shape": shape}
            continue
        match = _EDGE_RE.match(line)
        if match:
            nodes.setdefault(match.group(1), {"label": match.group(1), "shape": "box"})
            nodes.setdefault(match.group(3), {"label": match.group(3), "shape": "box"})
            edges.append({"from": match.group(1), "to": match.group(3), "label": (match.group(2) or "").strip()})
    if not nodes:
        raise _doc_error()("A diagram needs at least one node (e.g. `A[Start]`).")
    out = []
    for node_id, node in nodes.items():
        if node["shape"] == "box":
            out.append(f"{node_id}[{node['label']}]")
        elif node["shape"] == "diamond":
            out.append(f"{node_id}{{{node['label']}}}")
        else:
            out.append(f"{node_id}({node['label']})")
    for edge in edges:
        if edge["label"]:
            out.append(f"{edge['from']} -- {edge['label']} --> {edge['to']}")
        else:
            out.append(f"{edge['from']} --> {edge['to']}")
    return "\n".join(out) + "\n"


def _canonical_markdown(content: str) -> str:
    lines = [line.rstrip() for line in content.splitlines()]
    out: list[str] = []
    blanks = 0
    for line in lines:
        if not line.strip():
            blanks += 1
            if blanks <= 1:
                out.append("")
        else:
            blanks = 0
            out.append(line)
    return "\n".join(out).strip() + "\n"


def regenerate_content(artifact_type: str, current_content: str, *,
                       source_text: str | None = None,
                       rows: list[dict] | None = None,
                       schema: dict | None = None) -> str:
    """Deterministically regenerate one artifact's content (D-DOC-7).

    With caller-supplied source the content is re-derived from that source;
    without it the current content is re-validated and canonically
    re-serialized. Every type returns valid content for its own renderer.
    """
    if artifact_type not in ARTIFACT_TYPES:
        raise _doc_error()(f"Unknown artifact type: {artifact_type!r}.")
    if len(current_content or "") > MAX_ARTIFACT_CONTENT_CHARS:
        raise _doc_error()("Artifact content exceeds the 500,000-character limit.")
    source = source_text if source_text is not None else current_content
    if artifact_type in ("doc", "spec"):
        if source_text is not None:
            if schema is not None:
                from .document_capability import extract_structured

                result = extract_structured(source_text, schema)
                field_lines = "\n".join(
                    f"- **{name}**: {value if value is not None else '—'}"
                    for name, value in result["fields"].items()
                )
                return f"# Extracted fields\n\n{field_lines}\n"
            from .document_capability import build_report

            return build_report("Regenerated document", [{"name": "Source", "text": source_text}])["markdown"]
        return _canonical_markdown(current_content or "")
    if artifact_type == "diagram":
        return canonical_diagram(source)
    if artifact_type == "chart":
        if rows is not None:
            title = "Chart"
            try:
                parsed = json.loads(current_content or "{}")
                if isinstance(parsed, dict):
                    title = parsed.get("title") or "Chart"
            except (ValueError, TypeError, RecursionError):
                pass
            return json.dumps(chart_from_rows(title, rows), ensure_ascii=False)
        return json.dumps(validate_chart_content(current_content or ""), ensure_ascii=False)
    if artifact_type == "react":
        validate_react_source(source)
        return source
    if artifact_type == "figure":
        # P3-23 (#89 anatomy, SVG-only): the figure model is re-audited
        # (geometry, readouts, no WebGL/shader payload) and canonically
        # re-serialized; a model that fails its self-audit cannot be
        # regenerated into a saved figure.
        from .isometric_figures import validate_figure_content

        return validate_figure_content(source)
    if artifact_type == "sheet":
        # P10-SHEET: a workbook re-validates + canonically re-serializes;
        # legacy CSV becomes a workbook. A damaged workbook is refused.
        from .spreadsheet import SpreadsheetError, parse_workbook, serialize_workbook

        if not (source or "").strip():
            raise _doc_error()("A sheet artifact needs non-empty content to regenerate.")
        try:
            return serialize_workbook(parse_workbook(source))
        except SpreadsheetError as exc:
            raise _doc_error()(str(exc)) from exc
    if artifact_type == "poster":
        # P10-DESIGN: a poster is its design JSON — re-validate and
        # canonically re-serialize, like the figure model above.
        from .poster_design import PosterDesignError, canonical_poster_content

        try:
            return canonical_poster_content(source)
        except PosterDesignError as exc:
            raise _doc_error()(str(exc)) from exc
    if artifact_type in ("code", "html", "design", "slides"):
        if not (source or "").strip():
            raise _doc_error()(f"A {artifact_type} artifact needs non-empty content to regenerate.")
        return source if source_text is not None else (current_content or "")
    raise _doc_error()(f"Unknown artifact type: {artifact_type!r}.")
