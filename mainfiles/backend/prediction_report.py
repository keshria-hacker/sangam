"""prediction_report.py — P8-CONN-2 structured prediction report.

MiroFish-shape without the simulation theatre: Sangam does not invent
a forecast. The user (or a model turn the user reviews) supplies
scenarios with probabilities and evidence; this validates the numbers
(probabilities in [0,1], summing to ~1), and renders a report with
base-rate honesty (unknown stays unknown), drivers, indicators to
watch, and what would change the call. Financial/political/public-
opinion topics use the same scaffold — no advice is generated here.

P51B85-A (given project #34, swarm-simulation prediction): the honest
form of its "inject a variable and re-run" idea is a what-if block —
the author supplies revised probabilities for the same scenarios and
the report shows the movement in percentage points. Sangam still does
not simulate or invent the revised numbers. The same pass closed
input defects found by audit: a boolean probability passed as 1.0, a
plain-string driver list was split into single characters, duplicate
scenario names were accepted, non-dict scenario/evidence items raised
AttributeError instead of a plain 422, an 11th scenario was silently
dropped (so the sum check judged a different set than supplied), and
newlines in the topic could forge extra markdown headings.
"""
from __future__ import annotations

import math


class PredictionError(ValueError):
    pass


def _one_line(value: object, limit: int) -> str:
    """Collapse all whitespace (incl. newlines) so supplied text can
    never break out of its markdown line/heading."""
    return " ".join(str(value or "").split())[:limit]


def _probability(value: object) -> float:
    # bool is an int subclass: True must not pass as probability 1.0.
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise PredictionError(
            "Each scenario needs a name and a probability between 0 and 1")
    prob = float(value)
    if not math.isfinite(prob) or not 0 <= prob <= 1:
        raise PredictionError(
            "Each scenario needs a name and a probability between 0 and 1")
    return prob


def _text_list(value: object, field: str) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        # One plain string is one driver, not one driver per character.
        value = [value]
    if not isinstance(value, (list, tuple)):
        raise PredictionError(f"{field} must be a list of short texts")
    out = []
    for item in value[:10]:
        if isinstance(item, (dict, list, tuple)):
            raise PredictionError(f"{field} must be a list of short texts")
        text = _one_line(item, 300)
        if text:
            out.append(text)
    return out


def _clean_scenarios(scenarios: object) -> list[dict]:
    if not isinstance(scenarios, (list, tuple)) or not scenarios:
        raise PredictionError(
            "Supply at least one scenario with a probability — Sangam "
            "does not invent forecasts")
    if len(scenarios) > 10:
        raise PredictionError(
            "At most 10 scenarios — merge the smallest ones so the "
            "probabilities still cover the outcomes")
    clean, seen, total = [], set(), 0.0
    for s in scenarios:
        if not isinstance(s, dict):
            raise PredictionError(
                "Each scenario needs a name and a probability between 0 and 1")
        name = _one_line(s.get("name"), 200)
        if not name:
            raise PredictionError(
                "Each scenario needs a name and a probability between 0 and 1")
        if name.casefold() in seen:
            raise PredictionError(
                f"Scenario '{name}' appears twice — give each scenario "
                "its own name so the report stays unambiguous")
        seen.add(name.casefold())
        prob = _probability(s.get("probability"))
        total += prob
        clean.append({
            "name": name, "probability": round(prob, 4),
            "drivers": _text_list(s.get("drivers"), "drivers"),
            "indicators": _text_list(s.get("indicators"), "indicators"),
        })
    if abs(total - 1.0) > 0.02:
        raise PredictionError(
            f"Scenario probabilities sum to {total:.2f}, not 1.00 — "
            "adjust them so the scenarios cover the outcomes")
    clean.sort(key=lambda s: -s["probability"])
    return clean


def _clean_what_if(what_if: object, clean: list[dict]) -> dict | None:
    if what_if is None:
        return None
    if not isinstance(what_if, dict):
        raise PredictionError(
            "what_if needs a variable and revised probabilities for "
            "the same scenarios")
    variable = _one_line(what_if.get("variable"), 200)
    revised = what_if.get("revised")
    if not variable or not isinstance(revised, (list, tuple)) or not revised:
        raise PredictionError(
            "what_if needs a variable and revised probabilities for "
            "the same scenarios")
    by_name = {s["name"].casefold(): s for s in clean}
    moves, seen, total = [], set(), 0.0
    for r in revised:
        if not isinstance(r, dict):
            raise PredictionError(
                "Each revised scenario needs the scenario name and a "
                "probability between 0 and 1")
        name = _one_line(r.get("name"), 200)
        key = name.casefold()
        if key not in by_name or key in seen:
            raise PredictionError(
                "Revised probabilities must name each scenario exactly "
                "once, using the same names as the original scenarios")
        seen.add(key)
        prob = _probability(r.get("probability"))
        total += prob
        before = by_name[key]["probability"]
        moves.append({
            "name": by_name[key]["name"], "before": before,
            "after": round(prob, 4),
            "delta_pp": round((prob - before) * 100, 1),
        })
    if seen != set(by_name):
        raise PredictionError(
            "Revised probabilities must name each scenario exactly "
            "once, using the same names as the original scenarios")
    if abs(total - 1.0) > 0.02:
        raise PredictionError(
            f"Revised probabilities sum to {total:.2f}, not 1.00 — "
            "adjust them so the scenarios cover the outcomes")
    moves.sort(key=lambda m: -m["after"])
    return {"variable": variable,
            "note": _one_line(what_if.get("note"), 500), "moves": moves}


def build_prediction_report(topic: str, *, horizon: str = "",
                            scenarios: list[dict] | None = None,
                            evidence: list[dict] | None = None,
                            base_rate: str = "",
                            what_if: dict | None = None) -> dict:
    topic = _one_line(topic, 300)
    if not topic:
        raise PredictionError("topic is required")
    horizon = _one_line(horizon, 120)
    base_rate = _one_line(base_rate, 500)
    clean = _clean_scenarios(scenarios)
    wi = _clean_what_if(what_if, clean)
    if evidence is not None and not isinstance(evidence, (list, tuple)):
        raise PredictionError("evidence must be a list of sources")
    if evidence is not None and len(evidence) > 20:
        raise PredictionError("At most 20 evidence sources")
    ev = []
    for e in evidence or []:
        if not isinstance(e, dict):
            raise PredictionError(
                "Each evidence source needs a title or a URL")
        item = {"title": _one_line(e.get("title"), 200),
                "url": _one_line(e.get("url"), 500),
                "note": _one_line(e.get("note"), 500)}
        if item["title"] or item["url"]:
            ev.append(item)
    lines = [f"# Prediction report: {topic}", ""]
    if horizon:
        lines += [f"**Horizon:** {horizon}", ""]
    lines += [f"**Base rate:** {base_rate or 'unknown — no base rate supplied; treat probabilities as judgement, not measurement'}", ""]
    for s in clean:
        lines.append(f"## {s['name']} — {s['probability']:.0%}")
        for d in s["drivers"]:
            lines.append(f"- Driver: {d}")
        for i in s["indicators"]:
            lines.append(f"- Watch: {i}")
        lines.append("")
    if wi:
        lines.append(f"## What-if: {wi['variable']}")
        if wi["note"]:
            lines.append(wi["note"])
            lines.append("")
        for m in wi["moves"]:
            sign = "+" if m["delta_pp"] > 0 else ""
            lines.append(
                f"- {m['name']}: {m['before']:.0%} → {m['after']:.0%} "
                f"({sign}{m['delta_pp']:.1f} pp)")
        lines.append("")
        lines.append("_Revised probabilities are the author's judgement "
                     "after the what-if change, not a Sangam simulation._")
        lines.append("")
    if ev:
        lines.append("## Evidence")
        for e in ev:
            lines.append(f"- {e['title'] or e['url']}"
                         + (f" ({e['url']})" if e["url"] and e["title"] else "")
                         + (f" — {e['note']}" if e["note"] else ""))
        lines.append("")
    lines.append("## What would change this call")
    lines.append("- New evidence against the leading scenario's drivers, "
                 "or its watch indicators moving the other way.")
    lines.append("")
    lines.append("_Probabilities are the author's judgement supplied to "
                 "Sangam, not a Sangam forecast or advice._")
    return {"topic": topic, "horizon": horizon, "scenarios": clean,
            "evidence": ev, "base_rate": base_rate or None,
            "what_if": wi, "markdown": "\n".join(lines)}
