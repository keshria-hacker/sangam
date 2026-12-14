"""prediction_report.py — P8-CONN-2 structured prediction report.

MiroFish-shape without the simulation theatre: Sangam does not invent
a forecast. The user (or a model turn the user reviews) supplies
scenarios with probabilities and evidence; this validates the numbers
(probabilities in [0,1], summing to ~1), and renders a report with
base-rate honesty (unknown stays unknown), drivers, indicators to
watch, and what would change the call. Financial/political/public-
opinion topics use the same scaffold — no advice is generated here.
"""
from __future__ import annotations


class PredictionError(ValueError):
    pass


def build_prediction_report(topic: str, *, horizon: str = "",
                            scenarios: list[dict] | None = None,
                            evidence: list[dict] | None = None,
                            base_rate: str = "") -> dict:
    topic = (topic or "").strip()
    if not topic:
        raise PredictionError("topic is required")
    scenarios = scenarios or []
    if not scenarios:
        raise PredictionError(
            "Supply at least one scenario with a probability — Sangam "
            "does not invent forecasts")
    total = 0.0
    clean = []
    for s in scenarios[:10]:
        name = str(s.get("name") or "").strip()
        prob = s.get("probability")
        if not name or not isinstance(prob, (int, float)) or not 0 <= prob <= 1:
            raise PredictionError(
                "Each scenario needs a name and a probability between 0 and 1")
        total += float(prob)
        clean.append({
            "name": name[:200], "probability": round(float(prob), 4),
            "drivers": [str(d)[:300] for d in (s.get("drivers") or [])][:10],
            "indicators": [str(i)[:300] for i in (s.get("indicators") or [])][:10],
        })
    if abs(total - 1.0) > 0.02:
        raise PredictionError(
            f"Scenario probabilities sum to {total:.2f}, not 1.00 — "
            "adjust them so the scenarios cover the outcomes")
    clean.sort(key=lambda s: -s["probability"])
    ev = [{"title": str(e.get("title") or "")[:200],
           "url": str(e.get("url") or "")[:500],
           "note": str(e.get("note") or "")[:500]}
          for e in (evidence or [])[:20] if e.get("title") or e.get("url")]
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
            "markdown": "\n".join(lines)}
