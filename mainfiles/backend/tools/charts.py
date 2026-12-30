"""Validate ordered numeric data for local Chat charts."""
import math
import re
from typing import Any

from .schemas import ToolDefinition

CHART_TOOL_NAME = "create_bar_chart"
CHART_MIME = "application/vnd.sangam.bar-chart+json"
LINE_CHART_TOOL_NAME = "create_line_chart"
LINE_CHART_MIME = "application/vnd.sangam.line-chart+json"
CHART_MIMES = {CHART_TOOL_NAME: CHART_MIME, LINE_CHART_TOOL_NAME: LINE_CHART_MIME}
MAX_CHART_ROWS = 20
MAX_ROWS = MAX_CHART_ROWS  # back-compat alias; the cap lives here once (SG-0591/0592)
MAX_VALUE = 10**12
_POLITE_PREFIX = r"^\s*(?:(?:can|could|would) you\s+)?(?:please\s+)?"
_LINE_REQUEST = re.compile(_POLITE_PREFIX +
    r"(?:create|make|draw|build|show|plot)\s+(?:me\s+)?(?:an?\s+)?line\s+(?:chart|graph)\b",
    re.IGNORECASE,
)
_BAR_REQUEST = re.compile(_POLITE_PREFIX +
    r"(?:(?:create|make|draw|build|show)\s+(?:me\s+)?(?:an?\s+)?(?:horizontal\s+)?bar\s+(?:chart|graph)\b"
    r"|(?:plot|graph|visuali[sz]e)\s+)",
    re.IGNORECASE,
)


def requested_chart_tool(prompt: str) -> str | None:
    if _LINE_REQUEST.match(prompt):
        return LINE_CHART_TOOL_NAME
    if _BAR_REQUEST.match(prompt):
        return CHART_TOOL_NAME
    return None


def _chart_data(title: str, rows: list[dict[str, Any]], minimum: int) -> dict[str, Any]:
    title = title.strip() if isinstance(title, str) else ""
    if not 1 <= len(title) <= 120 or not isinstance(rows, list) or not minimum <= len(rows) <= MAX_ROWS:
        return {"error": f"Provide a title and {minimum} to {MAX_ROWS} labeled values."}
    points = []
    for row in rows:
        if not isinstance(row, dict):
            return {"error": "Each row must contain a label and a numeric value."}
        label = row.get("label")
        value = row.get("value")
        if (not isinstance(label, str) or not 1 <= len(label.strip()) <= 80
                or type(value) not in {int, float} or not -MAX_VALUE <= value <= MAX_VALUE
                or not math.isfinite(value)):
            return {"error": "Use nonempty labels of up to 80 characters and finite numeric values."}
        points.append({"label": label.strip(), "value": value})
    return {"title": title, "rows": points}


def create_bar_chart(title: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    return _chart_data(title, rows, 1)


def create_line_chart(title: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    data = _chart_data(title, rows, 2)
    return {**data, "kind": "line"} if "rows" in data else data


def _chart_tool(name, description, handler, minimum):
    return ToolDefinition(name=name, description=description, handler=handler, parameters={
        "type": "object",
        "additionalProperties": False,
        "required": ["title", "rows"],
        "properties": {
            "title": {"type": "string", "maxLength": 120},
            "rows": {
                "type": "array", "minItems": minimum, "maxItems": MAX_ROWS,
                "items": {
                    "type": "object", "additionalProperties": False, "required": ["label", "value"],
                    "properties": {
                        "label": {"type": "string", "maxLength": 80},
                        "value": {"type": "number", "minimum": -MAX_VALUE, "maximum": MAX_VALUE},
                    },
                },
            },
        },
    }, capabilities=["data_visualization"], category="analysis", safety_level="safe",
       read_only=True, requires_confirmation=False)


bar_chart_tool = _chart_tool(
    CHART_TOOL_NAME, "Show a horizontal bar chart for an explicit chart request. Use supplied or verified values.",
    create_bar_chart, 1,
)
line_chart_tool = _chart_tool(
    LINE_CHART_TOOL_NAME, "Show a line chart. Keep the supplied order of the labeled values. Use supplied or verified values.",
    create_line_chart, 2,
)
