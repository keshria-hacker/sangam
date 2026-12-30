"""Deterministic comparative analysis of Compare runs (SG-0230, D-VC-8).

After a Compare run, ``analyze_comparison`` analyses the replies
without any model call — pure functions over the reply texts:

- per-reply stats (chars, words, lines, code blocks, headings, list
  items, tables, cited URLs),
- claim sentences, split on sentence boundaries and normalised for
  overlap: shared claims (in >= 2 replies) vs unique claims per model,
- disagreements: (a) numeric conflicts — the same measurement word
  with different numeric values across replies; (b) opposite verdict
  words (yes/no, recommended/not recommended) in the verdict zone,
- cited sources: shared vs per-model URLs,
- a deterministic textual summary.

Model-written synthesis stays BLOCKED where it needs a live provider
(the ``/compare/synthesize`` endpoint already exists for that); this
analysis never calls a model and never substitutes a model-written
synthesis.
"""
from __future__ import annotations

import re
from typing import Any

_URL_RE = re.compile(r"https?://[^\s)>\]\"']+")
_CODE_FENCE = re.compile(r"```", re.MULTILINE)
_HEADING = re.compile(r"^#{1,6}\s+\S", re.MULTILINE)
_NUMBERED_ITEM = re.compile(r"^\s*\d+[.)]\s+\S", re.MULTILINE)
_BULLET_ITEM = re.compile(r"^\s*[-*+]\s+\S", re.MULTILINE)
_TABLE_SEPARATOR = re.compile(r"^[ \t]*\|[ \t:|-]+\|[ \t]*$", re.MULTILINE)
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")
_WORD = re.compile(r"[a-z0-9][a-z0-9'_-]*")

# Measurement words a numeric conflict is judged on: the same word
# with different numbers in different replies is a disagreement.
# Pinned list — a number with no unit word is not a conflict, because
# bare numbers in different replies are usually different facts.
_UNIT_WORDS = (
    "years", "year", "months", "month", "weeks", "week", "days", "day",
    "hours", "hour", "minutes", "minute", "seconds", "second",
    "dollars", "dollar", "euros", "euro", "pounds", "percent",
    "kg", "g", "km", "miles", "mile", "users", "people", "items",
    "points", "steps", "pages", "gb", "mb", "watts", "volts",
)
_NUMBER_WITH_UNIT = re.compile(
    r"\$?\s*(\d[\d,]*\.?\d*)\s*(%|years?|months?|weeks?|days?|hours?|minutes?|seconds?|dollars?|euros?|pounds?|percent|kg|g|km|miles?|users|people|items|points|steps|pages|gb|mb|watts|volts)\b",
    re.IGNORECASE,
)
# Verdict words, checked in the first 400 chars of a reply (the
# verdict zone) plus "recommended" anywhere: a reply that opens with
# "Yes" and one that opens with "No" disagree.
_VERDICT_POSITIVE = ("yes", "recommended")
_VERDICT_NEGATIVE = ("no", "not recommended")


def _stats(output: str) -> dict[str, Any]:
    text = output or ""
    words = text.split()
    urls = sorted(set(_URL_RE.findall(text)))
    return {
        "chars": len(text),
        "words": len(words),
        "lines": len(text.splitlines()),
        "code_blocks": len(_CODE_FENCE.findall(text)) // 2,
        "headings": len(_HEADING.findall(text)),
        "list_items": len(_NUMBERED_ITEM.findall(text)) + len(_BULLET_ITEM.findall(text)),
        "tables": len(_TABLE_SEPARATOR.findall(text)),
        "urls": urls,
        "url_count": len(urls),
    }


def _sentences(output: str) -> list[str]:
    """Claim-bearing sentences: >= 3 words, split on boundaries/newlines."""
    text = (output or "").strip()
    if not text:
        return []
    parts = [part.strip() for part in _SENTENCE_SPLIT.split(text)]
    sentences = []
    for part in parts:
        # A bullet/numbered line is one claim even without terminal punctuation.
        cleaned = re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+", "", part).strip()
        if len(cleaned.split()) >= 3:
            sentences.append(cleaned)
    return sentences


def _normalise(sentence: str) -> str:
    words = _WORD.findall(sentence.lower())
    return " ".join(words)


def _verdict(output: str) -> str | None:
    """'yes' / 'no' / 'recommended' / 'not recommended' / None.

    "not recommended" is checked before "recommended" (it contains
    it); yes/no only count in the verdict zone (first 400 chars).
    """
    text = (output or "").lower()
    if "not recommended" in text:
        return "not recommended"
    if "recommended" in text:
        return "recommended"
    zone = text[:400]
    if re.search(r"\byes\b", zone):
        return "yes"
    if re.search(r"\bno\b", zone):
        return "no"
    return None


_OPPOSITES = {("yes", "no"), ("no", "yes"),
              ("recommended", "not recommended"), ("not recommended", "recommended")}


def analyze_comparison(prompt: str, replies: list[dict[str, Any]]) -> dict[str, Any]:
    """Analyse ``replies`` ([{model, output}]) for one ``prompt``."""
    models = [str(reply.get("model") or "") for reply in replies]
    outputs = [str(reply.get("output") or "") for reply in replies]

    per_model: dict[str, Any] = {}
    for model, output in zip(models, outputs):
        per_model[model] = {"model": model, **_stats(output)}

    # Claim sentences: normalised -> {first text, models}.
    claims: dict[str, dict[str, Any]] = {}
    for model, output in zip(models, outputs):
        for sentence in _sentences(output):
            key = _normalise(sentence)
            if not key:
                continue
            entry = claims.setdefault(key, {"text": sentence, "models": []})
            if model not in entry["models"]:
                entry["models"].append(model)
    shared_claims = [
        {"text": entry["text"], "models": entry["models"]}
        for entry in claims.values() if len(entry["models"]) >= 2
    ]
    unique_claims = {
        model: [
            entry["text"] for entry in claims.values()
            if entry["models"] == [model]
        ]
        for model in models
    }

    # Disagreements: numeric conflicts on a shared unit word.
    unit_values: dict[str, dict[str, set[str]]] = {}
    for model, output in zip(models, outputs):
        for match in _NUMBER_WITH_UNIT.finditer(output):
            unit = match.group(2).lower()
            value = match.group(1).replace(",", "")
            unit_values.setdefault(unit, {}).setdefault(model, set()).add(value)
    disagreements: list[dict[str, Any]] = []
    for unit in sorted(unit_values):
        values = {
            model: sorted(vals) for model, vals in unit_values[unit].items() if vals
        }
        # A conflict is when the models report DIFFERENT sets for the
        # same unit — two replies that both say "5 hours" and "2 hours"
        # agree, even though the unit carries two values.
        distinct_sets = {tuple(vals) for vals in values.values()}
        if len(values) >= 2 and len(distinct_sets) >= 2:
            disagreements.append({
                "kind": "numeric_conflict",
                "unit": unit,
                "values": values,
                "detail": f"different {unit} values: " + ", ".join(
                    f"{model} says {', '.join(vals)}" for model, vals in sorted(values.items())
                ),
            })
    # Disagreements: opposite verdict words.
    verdicts = {model: _verdict(output) for model, output in zip(models, outputs)}
    seen_pairs: set[tuple[str, str]] = set()
    for i, model_a in enumerate(models):
        for model_b in models[i + 1:]:
            pair = (verdicts.get(model_a) or "", verdicts.get(model_b) or "")
            if pair in _OPPOSITES and pair not in seen_pairs:
                seen_pairs.add(pair)
                disagreements.append({
                    "kind": "verdict_conflict",
                    "models": [model_a, model_b],
                    "values": {model_a: verdicts[model_a], model_b: verdicts[model_b]},
                    "detail": f"{model_a} says {verdicts[model_a]!r} while {model_b} says {verdicts[model_b]!r}",
                })

    # Cited sources: shared vs per-model URLs.
    per_model_urls = {model: per_model[model]["urls"] for model in models}
    all_urls = sorted({url for urls in per_model_urls.values() for url in urls})
    shared_urls = [
        url for url in all_urls
        if sum(1 for urls in per_model_urls.values() if url in urls) >= 2
    ]

    longest = max(per_model.values(), key=lambda s: s["words"]) if per_model else None
    shortest = min(per_model.values(), key=lambda s: s["words"]) if per_model else None
    summary_parts: list[str] = []
    if longest is not None and shortest is not None and longest["model"] != shortest["model"]:
        ratio = longest["words"] / max(shortest["words"], 1)
        summary_parts.append(
            f"{longest['model']} is {ratio:.1f}x longer than {shortest['model']} "
            f"({longest['words']} vs {shortest['words']} words)"
        )
    elif longest is not None:
        summary_parts.append(f"All replies are {longest['words']} words")
    summary_parts.append(
        f"{len(shared_claims)} shared claim(s), "
        f"{sum(len(v) for v in unique_claims.values())} unique claim(s)"
    )
    summary_parts.append(f"{len(disagreements)} disagreement(s)")
    if shared_urls:
        summary_parts.append(f"both cite {', '.join(shared_urls)}")
    elif all_urls:
        summary_parts.append(f"{len(all_urls)} cited URL(s), none shared")

    return {
        "prompt": prompt,
        "models": models,
        "per_model": per_model,
        "shared_claims": shared_claims,
        "unique_claims": unique_claims,
        "disagreements": disagreements,
        "cited_sources": {
            "shared": shared_urls,
            "per_model": per_model_urls,
        },
        "summary": "; ".join(summary_parts) + ".",
    }


__all__ = ["analyze_comparison"]
