"""learn/interactive.py — full five-type Deep Interactive set (P3-76).

The guided scenario (simulation) already existed (P3-61); this adds
the remaining four types as validated structured specs —
visualization, game, mind_map, programming — plus the material
pipeline: supplied material text grounds generation and is cited in
the spec. Deterministic validators only; programming exercises carry
expected-output descriptions and are never executed here.
"""
from __future__ import annotations

import json
import re

from backend.learn.classroom import LearnError
from backend.learn.scenario import validate_scenario

INTERACTIVE_TYPES = ("simulation", "visualization", "game", "mind_map", "programming")


def _require_str(data: dict, key: str, *, max_len: int = 2000) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise LearnError(f"Interactive spec needs a non-empty {key}.")
    return value.strip()[:max_len]


def _validate_visualization(data: dict) -> dict:
    title = _require_str(data, "title", max_len=200)
    series = data.get("series")
    if not isinstance(series, list) or not series or len(series) > 12:
        raise LearnError("Visualization needs 1..12 series points.")
    points = []
    for item in series:
        if not isinstance(item, dict) or not isinstance(item.get("label"), str):
            raise LearnError("Each visualization point needs a label.")
        value = item.get("value")
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            raise LearnError("Each visualization point needs a numeric value.")
        points.append({"label": item["label"].strip()[:80], "value": float(value)})
    chart = data.get("chart") or "bar"
    if chart not in ("bar", "line"):
        raise LearnError("Visualization chart must be bar or line.")
    return {"type": "visualization", "title": title, "chart": chart,
            "series": points, "insight": str(data.get("insight") or "")[:500]}


def _validate_game(data: dict) -> dict:
    title = _require_str(data, "title", max_len=200)
    rounds = data.get("rounds")
    if not isinstance(rounds, list) or not (1 <= len(rounds) <= 10):
        raise LearnError("Game needs 1..10 rounds.")
    out = []
    for item in rounds:
        if not isinstance(item, dict):
            raise LearnError("Each game round must be an object.")
        prompt = _require_str(item, "prompt", max_len=500)
        choices = item.get("choices")
        if not isinstance(choices, list) or not (2 <= len(choices) <= 4) \
                or not all(isinstance(c, str) and c.strip() for c in choices):
            raise LearnError("Each game round needs 2..4 text choices.")
        correct = item.get("correct")
        if not isinstance(correct, int) or not (0 <= correct < len(choices)):
            raise LearnError("Each game round needs a valid correct index.")
        out.append({"prompt": prompt,
                    "choices": [c.strip()[:200] for c in choices],
                    "correct": correct,
                    "explanation": str(item.get("explanation") or "")[:500]})
    return {"type": "game", "title": title, "rounds": out}


def _validate_mind_map(data: dict) -> dict:
    title = _require_str(data, "title", max_len=200)
    nodes = data.get("nodes")
    if not isinstance(nodes, list) or not (2 <= len(nodes) <= 40):
        raise LearnError("Mind map needs 2..40 nodes.")
    ids = set()
    out_nodes = []
    for item in nodes:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) \
                or not isinstance(item.get("label"), str):
            raise LearnError("Each mind-map node needs id and label.")
        if item["id"] in ids:
            raise LearnError(f"Duplicate mind-map node id: {item['id']}")
        ids.add(item["id"])
        out_nodes.append({"id": item["id"], "label": item["label"].strip()[:120]})
    edges = data.get("edges") or []
    if not isinstance(edges, list) or len(edges) > 80:
        raise LearnError("Mind map edges must be a list of at most 80.")
    out_edges = []
    for edge in edges:
        if not isinstance(edge, dict) or edge.get("from") not in ids \
                or edge.get("to") not in ids:
            raise LearnError("Mind-map edges must reference known nodes.")
        out_edges.append({"from": edge["from"], "to": edge["to"],
                          "label": str(edge.get("label") or "")[:80]})
    return {"type": "mind_map", "title": title, "nodes": out_nodes, "edges": out_edges}


def _validate_programming(data: dict) -> dict:
    title = _require_str(data, "title", max_len=200)
    checks = data.get("checks")
    if not isinstance(checks, list) or not (1 <= len(checks) <= 8):
        raise LearnError("Programming exercise needs 1..8 checks.")
    out_checks = []
    for item in checks:
        if not isinstance(item, dict):
            raise LearnError("Each programming check must be an object.")
        out_checks.append({
            "input": str(item.get("input") or "")[:500],
            "expected": _require_str(item, "expected", max_len=500),
        })
    return {
        "type": "programming", "title": title,
        "instructions": _require_str(data, "instructions", max_len=2000),
        "language": str(data.get("language") or "python")[:30],
        "starter_code": str(data.get("starter_code") or "")[:4000],
        "checks": out_checks,
        "note": "Checks describe expected output; Sangam does not execute "
                "learner code in this surface.",
    }


_VALIDATORS = {
    "visualization": _validate_visualization,
    "game": _validate_game,
    "mind_map": _validate_mind_map,
    "programming": _validate_programming,
}


def validate_interactive(kind: str, data: object, *, material: str = "") -> dict:
    """Validate one interactive spec of the given type."""
    if kind not in INTERACTIVE_TYPES:
        raise LearnError(
            f"Unknown interactive type: {kind!r} (use {', '.join(INTERACTIVE_TYPES)})")
    if not isinstance(data, dict):
        raise LearnError("Interactive spec must be a JSON object.")
    if kind == "simulation":
        spec = {"type": "simulation", **validate_scenario(data).as_dict()}
    else:
        spec = _VALIDATORS[kind](data)
    if material.strip():
        spec["material_grounded"] = True
        spec["material_excerpt"] = material.strip()[:300]
    return spec


_SHAPES = {
    "simulation": '{"title","intro","start","steps":[{"id","text","choices":[{"label","next","set":{}}],"outcome"}]}',
    "visualization": '{"title","chart":"bar|line","series":[{"label","value"}],"insight"}',
    "game": '{"title","rounds":[{"prompt","choices":[...],"correct":0,"explanation"}]}',
    "mind_map": '{"title","nodes":[{"id","label"}],"edges":[{"from","to","label"}]}',
    "programming": '{"title","instructions","language","starter_code","checks":[{"input","expected"}]}',
}


async def generate_interactive(kind: str, topic: str, model_id: str, db,  # noqa: PLR0913 — kind/topic/model/db + material/profile options
                               *, material: str = "", profile: dict | None = None) -> dict:
    """Material pipeline: one model call grounded in supplied material
    (when given), then deterministic validation. A malformed reply is
    an honest LearnError, never a fabricated spec."""
    import backend.learn.classroom as classroom_mod  # noqa: PLC0415 — lazy: classroom pulls the LLM stack
    from backend.learn.teaching_profile import profile_prompt_line  # noqa: PLC0415 — lazy: same reason

    if kind not in INTERACTIVE_TYPES:
        raise LearnError(f"Unknown interactive type: {kind!r}")
    grounding = (
        f"\nGround everything in this material; do not add facts beyond it:\n"
        f"{material.strip()[:6000]}\n" if material.strip() else "")
    prompt = (
        f"Build a {kind} interactive learning activity about: {topic.strip()}\n"
        f"{profile_prompt_line(profile or {})}{grounding}\n"
        f"Return ONLY a JSON object in exactly this shape: {_SHAPES[kind]}")
    raw = await classroom_mod._complete(
        model_id,
        [{"role": "system", "content": "You are a skilled teacher building interactive material."},
         {"role": "user", "content": prompt}],
        db, temperature=0.7)
    if not raw:
        raise LearnError("The teacher produced no interactive material.")
    match = re.search(r"\{.*\}", raw, re.DOTALL)
    if not match:
        raise LearnError("The teacher's reply could not be read as interactive material. "
                         "Try again — a stronger model usually fixes this.")
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError as exc:
        raise LearnError("The teacher's reply could not be read as interactive material. "
                         "Try again — a stronger model usually fixes this.") from exc
    return validate_interactive(kind, data, material=material)
