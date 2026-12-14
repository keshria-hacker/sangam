"""eval_depth.py — Phase 8 P8-EVAL-2: eval/model depth remainder.

Closes the C17/C19 remainder shapes without faking anything:
- temperature fitting (temperature scaling) on eval-suite labelled
  results or supplied samples — measured, refused when too few labels;
- per-skill security+eval CI gate verdict (blocked, never pass, when
  no approved suite/run evidence exists);
- external corpus import shape for user-supplied LongMemEval-style /
  LoCoMo-style / generic files — Sangam ships no corpus and claims no
  benchmark score; imported suites start unapproved like every suite;
- visual-vs-text retrieval benchmark harness over Sangam's own
  synthetic fixtures (or user-supplied fixtures), labelled as fixtures;
- image prompt-template gallery with deterministic generated previews
  (SVG specs, no thumbnail assets) and original-template attribution;
- trained-model / LoRA adapter registry: registration, versioning and
  activation/rollback of externally trained artifacts. Sangam does not
  run GPU training and registration alone does not serve a model.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import DateTime, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base

ADAPTER_KINDS = ("lora", "full", "character", "style", "concept", "pose")
ADAPTER_STATUSES = ("registered", "active", "retired")
CORPUS_FORMATS = ("longmemeval", "locomo", "generic")
MAX_CORPUS_CASES = 200
MIN_FIT_SAMPLES = 5


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


def _now() -> datetime:
    return datetime.now(UTC)


# --------------------------------------------------------------------- table

class TrainedModel(Base):
    """Registry row for an externally trained model/adapter artifact."""

    __tablename__ = "trained_models"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=_new_id)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(16), default="lora")
    base_model: Mapped[str] = mapped_column(String(200), default="")
    artifact_ref: Mapped[str] = mapped_column(String(500), default="")
    version: Mapped[str] = mapped_column(String(40), default="1")
    status: Mapped[str] = mapped_column(String(16), default="registered")
    serving_model_id: Mapped[str] = mapped_column(String(200), default="")
    benchmark_suite_id: Mapped[str] = mapped_column(String(12), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


def trained_model_out(row: TrainedModel) -> dict[str, Any]:
    return {
        "id": row.id, "name": row.name, "kind": row.kind,
        "base_model": row.base_model, "artifact_ref": row.artifact_ref,
        "version": row.version, "status": row.status,
        "serving_model_id": row.serving_model_id,
        "benchmark_suite_id": row.benchmark_suite_id, "notes": row.notes,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


# --------------------------------------------------------- temperature fitting

def _sigmoid(x: float) -> float:
    if x >= 0:
        return 1.0 / (1.0 + math.exp(-x))
    e = math.exp(x)
    return e / (1.0 + e)


def _logit(p: float) -> float:
    p = min(max(p, 1e-6), 1 - 1e-6)
    return math.log(p / (1 - p))


def _calibration_metrics(probs: list[float], labels: list[int]) -> dict[str, Any]:
    n = len(probs)
    eps = 1e-12
    nll = -sum(y * math.log(max(p, eps)) + (1 - y) * math.log(max(1 - p, eps))
               for p, y in zip(probs, labels, strict=True)) / n
    brier = sum((p - y) ** 2 for p, y in zip(probs, labels, strict=True)) / n
    bins = []
    ece = 0.0
    for lo in range(10):  # noqa: PLW2901
        rows = [(p, y) for p, y in zip(probs, labels, strict=True)
                if lo / 10 <= p < (lo + 1) / 10 or (lo == 9 and p == 1.0)]
        if not rows:
            continue
        conf = sum(p for p, _ in rows) / len(rows)
        acc = sum(y for _, y in rows) / len(rows)
        ece += len(rows) / n * abs(acc - conf)
        bins.append({"bin": f"{lo / 10:.1f}-{(lo + 1) / 10:.1f}",
                     "count": len(rows), "mean_confidence": round(conf, 4),
                     "accuracy": round(acc, 4)})
    return {"nll": round(nll, 4), "brier": round(brier, 4),
            "ece": round(ece, 4), "bins": bins}


def fit_temperature(samples: list[dict[str, Any]]) -> dict[str, Any]:
    """Fit temperature scaling by grid search on NLL.

    Each sample: {confidence: 0..1} or {logit: float}, plus
    {correct: bool}. Raises ValueError on malformed/too-few samples —
    calibration is never claimed from no evidence.
    """
    if not isinstance(samples, list) or len(samples) < MIN_FIT_SAMPLES:
        raise ValueError(
            f"Temperature fitting needs at least {MIN_FIT_SAMPLES} labelled "
            "samples; label more results first.")
    logits: list[float] = []
    labels: list[int] = []
    for raw in samples[:5000]:
        if not isinstance(raw, dict) or "correct" not in raw:
            raise ValueError("Each sample needs a 'correct' boolean.")
        if "logit" in raw:
            try:
                z = float(raw["logit"])
            except (TypeError, ValueError) as exc:
                raise ValueError("logit must be a number.") from exc
        elif "confidence" in raw:
            try:
                conf = float(raw["confidence"])
            except (TypeError, ValueError) as exc:
                raise ValueError("confidence must be a number.") from exc
            if not 0.0 <= conf <= 1.0:
                raise ValueError("confidence must be between 0 and 1.")
            z = _logit(conf)
        else:
            raise ValueError("Each sample needs 'confidence' or 'logit'.")
        logits.append(max(min(z, 30.0), -30.0))
        labels.append(1 if raw["correct"] else 0)
    if len(set(labels)) < 2:
        raise ValueError(
            "All samples have the same outcome; temperature cannot be "
            "fitted honestly from one-sided labels.")

    def nll_at(t: float) -> float:
        probs = [_sigmoid(z / t) for z in logits]
        return _calibration_metrics(probs, labels)["nll"]

    # Log-grid 0.05..20, then two refinement passes around the best.
    grid = [round(math.exp(math.log(0.05) + i * (math.log(20) - math.log(0.05)) / 80), 6)
            for i in range(81)]
    best_t = min(grid, key=nll_at)
    for _ in range(2):
        step = best_t * 0.1
        cand = [best_t + d for d in (-step, -step / 2, step / 2, step)
                if best_t + d > 0.01]
        improved = min(cand + [best_t], key=nll_at)
        if improved == best_t:
            break
        best_t = improved
    before = _calibration_metrics([_sigmoid(z) for z in logits], labels)
    after = _calibration_metrics([_sigmoid(z / best_t) for z in logits], labels)
    return {
        "temperature": round(best_t, 4), "samples": len(labels),
        "positive_rate": round(sum(labels) / len(labels), 4),
        "before": before, "after": after,
        "note": ("Fitted on the supplied/labelled samples only; applying "
                 "it elsewhere is your decision. T>1 softens confidence, "
                 "T<1 sharpens it."),
    }


# ------------------------------------------------------------- skill CI gate

def skill_ci_gate(skill: dict[str, Any], *, security_findings: list[dict],
                  runtime_tools: set[str] | None,
                  suite: dict[str, Any] | None,
                  min_pass_rate: float = 0.8,
                  min_cases: int = 1) -> dict[str, Any]:
    """Deterministic per-skill security+eval gate.

    suite: {id, name, approved, case_count, latest_pass_rate|None} or
    None. Missing evidence is `blocked`, never a pass.
    """
    checks: list[dict[str, Any]] = []

    def add(name: str, status: str, detail: str) -> None:
        checks.append({"check": name, "status": status, "detail": detail})

    add("description", "pass" if str(skill.get("description") or "").strip()
        else "fail", "Skill has a description." if skill.get("description")
        else "Skill has no description.")
    add("body", "pass" if str(skill.get("prompt_template") or "").strip()
        else "fail", "Skill body is present." if skill.get("prompt_template")
        else "Skill body is empty.")
    allowed = [str(t) for t in skill.get("allowed_tools") or []]
    if runtime_tools is None:
        add("allowed_tools", "blocked", "Runtime tool universe unknown.")
    else:
        unknown = sorted(t for t in allowed if t not in runtime_tools)
        add("allowed_tools", "fail" if unknown else "pass",
            f"Unknown tools: {unknown}." if unknown
            else f"{len(allowed)} declared tool(s), all offered by the runtime.")
    high = [f for f in security_findings if f.get("severity") == "high"]
    add("security_scan", "fail" if high else "pass",
        f"{len(high)} high-severity finding(s)." if high
        else f"No high-severity findings ({len(security_findings)} total).")
    if suite is None:
        add("eval_suite", "blocked",
            "No eval suite linked; a skill without eval evidence cannot pass.")
    else:
        if not suite.get("approved"):
            add("eval_suite", "blocked", "Linked suite is not approved.")
        elif int(suite.get("case_count") or 0) < min_cases:
            add("eval_suite", "blocked",
                f"Linked suite has {suite.get('case_count') or 0} case(s), "
                f"needs at least {min_cases}.")
        elif suite.get("latest_pass_rate") is None:
            add("eval_suite", "blocked", "Linked suite has no run yet.")
        else:
            rate = float(suite["latest_pass_rate"])
            add("eval_suite", "pass" if rate >= min_pass_rate else "fail",
                f"Latest pass rate {rate:.0%} vs required {min_pass_rate:.0%}.")
    if any(c["status"] == "fail" for c in checks):
        verdict = "fail"
    elif any(c["status"] == "blocked" for c in checks):
        verdict = "blocked"
    else:
        verdict = "pass"
    skill_id = str(skill.get("id") or skill.get("name") or "skill")
    workflow = (
        "# Per-skill CI gate (shape): run the headless gate on a manifest\n"
        "# exported from Sangam; non-zero exit fails the job.\n"
        "name: skill-gate\non: [push, pull_request]\njobs:\n"
        "  skill-gate:\n    runs-on: ubuntu-latest\n    steps:\n"
        "      - uses: actions/checkout@v4\n"
        f"      - run: python scripts/skill_ci_gate.py --manifest skills/{skill_id}.gate.json\n")
    return {"skill_id": skill_id, "verdict": verdict, "checks": checks,
            "min_pass_rate": min_pass_rate, "ci_workflow": workflow,
            "note": "Blocked means evidence is missing, not that the skill passed."}


# ---------------------------------------------------------- corpus import

def _truncate(text: str, limit: int) -> str:
    text = str(text or "")
    return text if len(text) <= limit else text[:limit] + "\n[truncated]"


def _history_text(value: Any, limit: int = 6000, _depth: int = 0) -> str:
    """Flatten session/turn structures from memory corpora to text."""
    parts: list[str] = []
    if _depth > 50:  # P12-STRESS: deeply nested history must not recurse out
        return ""
    if isinstance(value, str):
        parts.append(value)
    elif isinstance(value, dict):
        for key in ("role", "speaker", "name"):
            if value.get(key):
                parts.append(f"{value[key]}:")
                break
        for key in ("content", "text", "message", "utterance"):
            if value.get(key):
                parts.append(str(value[key]))
                break
        else:
            for sub in value.values():
                parts.append(_history_text(sub, limit, _depth + 1))
    elif isinstance(value, list):
        for item in value:
            parts.append(_history_text(item, limit, _depth + 1))
    return _truncate("\n".join(p for p in parts if p), limit)


def parse_external_corpus(fmt: str, content: str) -> dict[str, Any]:
    """Parse user-supplied corpus content into eval cases.

    Returns {cases, skipped, format}. Cases carry provenance tags; the
    caller creates an UNAPPROVED suite. No score is computed here.
    """
    if fmt not in CORPUS_FORMATS:
        raise ValueError(f"format must be one of {CORPUS_FORMATS}.")
    text = (content or "").strip()
    if not text:
        raise ValueError("Corpus content is empty.")
    rows: list[Any] = []
    try:
        parsed = json.loads(text)
        rows = parsed if isinstance(parsed, list) else [parsed]
    except RecursionError:
        raise ValueError("Corpus JSON is nested too deeply.") from None
    except ValueError:
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except (ValueError, RecursionError):
                rows.append(None)
    cases: list[dict[str, Any]] = []
    skipped = 0

    def add_case(prompt: str, expected: str, tags: list[str]) -> None:
        nonlocal skipped
        prompt, expected = prompt.strip(), str(expected or "").strip()
        if not prompt or not expected or len(cases) >= MAX_CORPUS_CASES:
            skipped += 1
            return
        cases.append({
            "prompt": _truncate(prompt, 8000), "expected": expected[:4000],
            "scorers": [{"type": "contains", "value": expected[:500]}],
            "tags": tags[:10], "source": f"corpus:{fmt}",
            "pass_threshold": 1.0,
        })

    for row in rows:
        if not isinstance(row, dict):
            skipped += 1
            continue
        if fmt == "longmemeval":
            history = _history_text(row.get("haystack_sessions")
                                    or row.get("sessions") or row.get("history"))
            question = str(row.get("question") or "")
            prompt = (f"Conversation history:\n{history}\n\nQuestion: {question}"
                      if history else question)
            tags = ["longmemeval", str(row.get("question_type") or "memory")]
            add_case(prompt, row.get("answer") or row.get("expected"), tags)
        elif fmt == "locomo":
            history = _history_text(row.get("conversation")
                                    or row.get("sessions") or row.get("history"))
            qa_list = row.get("qa") or row.get("questions") or []
            if not isinstance(qa_list, list) or not qa_list:
                skipped += 1
                continue
            for qa in qa_list:
                if not isinstance(qa, dict):
                    skipped += 1
                    continue
                question = str(qa.get("question") or "")
                prompt = (f"Conversation history:\n{history}\n\nQuestion: {question}"
                          if history else question)
                add_case(prompt, qa.get("answer") or qa.get("expected"),
                         ["locomo", f"category-{qa.get('category', 'qa')}"])
        else:  # generic
            add_case(str(row.get("prompt") or row.get("question") or ""),
                     row.get("expected") or row.get("answer"),
                     ["generic"] + [str(t)[:40] for t in row.get("tags") or []])
    if not cases:
        raise ValueError(
            f"No usable {fmt} cases found ({skipped} row(s) skipped). "
            "Check the file shape; Sangam does not bundle this corpus.")
    return {"format": fmt, "cases": cases, "skipped": skipped,
            "note": ("Imported from your file only. The suite starts "
                     "unapproved and no benchmark score is claimed until "
                     "you approve and run it.")}


# ------------------------------------------------- visual retrieval benchmark

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _tokens(text: str) -> set[str]:
    return set(_TOKEN_RE.findall(str(text or "").lower()))


# Sangam's own synthetic page fixtures: text layer (caption/OCR-ish) vs
# visual layer (layout/object tokens a screenshot carries). Some answers
# live only in the visual layer — that is the comparison being measured.
VISUAL_FIXTURES: dict[str, Any] = {
    "pages": [
        {"id": "invoice", "text": "invoice total due payment terms",
         "visual": "table red stamp overdue seal signature box"},
        {"id": "dashboard", "text": "revenue overview monthly report",
         "visual": "bar chart upward arrow green tiles sidebar"},
        {"id": "login", "text": "welcome back sign in password",
         "visual": "centered card blue button avatar circle"},
        {"id": "map", "text": "directions route distance traffic",
         "visual": "map pins blue river road network compass"},
        {"id": "recipe", "text": "ingredients flour sugar butter bake",
         "visual": "cake photo whisk bowl oven mitts"},
        {"id": "calendar", "text": "meeting schedule agenda invite",
         "visual": "grid week view colored blocks today marker"},
        {"id": "code", "text": "function return import module error",
         "visual": "dark editor line numbers minimap gutter"},
        {"id": "photo", "text": "holiday album memories summer",
         "visual": "beach sunset palm trees boat horizon"},
    ],
    "queries": [
        {"query": "invoice payment due", "relevant": ["invoice"]},
        {"query": "red overdue stamp", "relevant": ["invoice"]},
        {"query": "bar chart revenue", "relevant": ["dashboard"]},
        {"query": "blue sign in button", "relevant": ["login"]},
        {"query": "map pins river", "relevant": ["map"]},
        {"query": "cake photo oven", "relevant": ["recipe"]},
        {"query": "week grid colored blocks", "relevant": ["calendar"]},
        {"query": "dark editor minimap", "relevant": ["code"]},
        {"query": "beach sunset boat", "relevant": ["photo"]},
        {"query": "meeting agenda", "relevant": ["calendar"]},
    ],
}


def _rank(pages: list[dict], query: str, field: str) -> list[str]:
    q = _tokens(query)
    scored = []
    for page in pages:
        overlap = len(q & _tokens(page.get(field, "")))
        scored.append((-overlap, str(page["id"])))
    return [pid for neg, pid in sorted(scored) if neg < 0]


def visual_benchmark(fixtures: dict[str, Any] | None = None,
                     k: int = 3) -> dict[str, Any]:
    """Text-only vs visual-token retrieval on fixture pages.

    Deterministic token-overlap ranking; results describe these
    fixtures only, never a live corpus.
    """
    data = fixtures or VISUAL_FIXTURES
    pages = data.get("pages") if isinstance(data, dict) else None
    queries = data.get("queries") if isinstance(data, dict) else None
    if not isinstance(pages, list) or not pages or len(pages) > 200:
        raise ValueError("fixtures.pages must be a list of 1-200 pages.")
    if not isinstance(queries, list) or not queries or len(queries) > 200:
        raise ValueError("fixtures.queries must be a list of 1-200 queries.")
    k = max(1, min(int(k), 10))
    for page in pages:
        if not isinstance(page, dict) or not page.get("id"):
            raise ValueError("Each fixture page needs an id.")
    per_query = []
    agg = {"text": {"recall": 0.0, "rr": 0.0},
           "visual": {"recall": 0.0, "rr": 0.0},
           "combined": {"recall": 0.0, "rr": 0.0}}
    for entry in queries:
        if not isinstance(entry, dict) or not entry.get("query"):
            raise ValueError("Each fixture query needs a query string.")
        relevant = [str(r) for r in entry.get("relevant") or []]
        if not relevant:
            raise ValueError("Each fixture query needs relevant page ids.")
        rankings = {
            "text": _rank(pages, entry["query"], "text"),
            "visual": _rank(pages, entry["query"], "visual"),
        }
        merged_pages = [{"id": p["id"],
                         "both": f"{p.get('text', '')} {p.get('visual', '')}"}
                        for p in pages]
        rankings["combined"] = _rank(merged_pages, entry["query"], "both")
        row: dict[str, Any] = {"query": str(entry["query"])[:200],
                               "relevant": relevant}
        for mode, ranking in rankings.items():
            hits = [pid for pid in ranking[:k] if pid in relevant]
            recall = len(hits) / len(relevant)
            rr = 0.0
            for idx, pid in enumerate(ranking, start=1):
                if pid in relevant:
                    rr = 1.0 / idx
                    break
            agg[mode]["recall"] += recall
            agg[mode]["rr"] += rr
            row[mode] = {"top": ranking[:k], "recall_at_k": round(recall, 4),
                         "reciprocal_rank": round(rr, 4)}
        per_query.append(row)
    n = len(queries)
    summary = {mode: {f"recall_at_{k}": round(v["recall"] / n, 4),
                      "mrr": round(v["rr"] / n, 4)}
               for mode, v in agg.items()}
    return {"k": k, "pages": len(pages), "queries": n, "summary": summary,
            "per_query": per_query,
            "note": ("Fixture harness only (own synthetic pages unless you "
                     "supplied fixtures); not a live-corpus benchmark.")}


# ------------------------------------------------------- template gallery

_TEMPLATE_ROWS: tuple[tuple[str, str, str, str], ...] = (
    # (id, category, title, prompt with {subject} placeholder)
    ("portrait-window", "People", "Window-light portrait",
     "Portrait of {subject} beside a window, soft daylight, shallow depth of field"),
    ("portrait-studio", "People", "Studio portrait",
     "Studio portrait of {subject}, plain backdrop, three-point lighting"),
    ("street-scene", "Places", "Street scene",
     "Busy street scene with {subject}, candid photography, golden hour"),
    ("mountain-vista", "Places", "Mountain vista",
     "Mountain vista featuring {subject}, layered ridges, morning mist"),
    ("coastal-dawn", "Places", "Coastal dawn",
     "Coastal dawn with {subject}, calm water, pastel sky"),
    ("product-hero", "Product", "Product hero shot",
     "Hero product shot of {subject} on a clean surface, soft shadow, studio light"),
    ("product-lifestyle", "Product", "Product in use",
     "{subject} in everyday use, natural setting, lifestyle photography"),
    ("flat-lay", "Product", "Flat lay",
     "Overhead flat lay of {subject} arranged neatly, even lighting"),
    ("food-closeup", "Food", "Food close-up",
     "Close-up of {subject}, steam rising, rustic table, warm light"),
    ("food-menu", "Food", "Menu style",
     "{subject} plated for a menu photo, top-down, minimal props"),
    ("poster-bold", "Design", "Bold poster",
     "Bold poster design about {subject}, strong typography space, two colours"),
    ("logo-mark", "Design", "Logo mark",
     "Minimal logo mark for {subject}, single colour, vector style, white background"),
    ("infographic", "Design", "Infographic",
     "Clean infographic explaining {subject}, simple icons, generous whitespace"),
    ("book-cover", "Design", "Book cover",
     "Book cover illustration for {subject}, title space at top, moody palette"),
    ("anime-scene", "Illustration", "Anime scene",
     "Anime illustration of {subject}, detailed background, cel shading"),
    ("watercolour", "Illustration", "Watercolour",
     "Watercolour painting of {subject}, loose washes, paper texture"),
    ("pixel-art", "Illustration", "Pixel art",
     "Pixel art of {subject}, limited palette, crisp pixels"),
    ("isometric-room", "Illustration", "Isometric room",
     "Isometric cutaway room with {subject}, soft shadows, pastel palette"),
    ("sci-fi-city", "Fantasy & sci-fi", "Sci-fi city",
     "Futuristic city with {subject}, neon accents, rain-slick streets"),
    ("fantasy-realm", "Fantasy & sci-fi", "Fantasy realm",
     "Fantasy landscape with {subject}, ancient ruins, dramatic sky"),
    ("space-scene", "Fantasy & sci-fi", "Space scene",
     "Deep space scene with {subject}, nebula backdrop, cinematic scale"),
    ("architecture", "Places", "Architecture",
     "Architectural photo of {subject}, strong lines, blue-hour light"),
    ("interior-calm", "Places", "Calm interior",
     "Calm interior featuring {subject}, natural materials, soft shadows"),
    ("wildlife", "Nature", "Wildlife",
     "Wildlife photograph of {subject} in habitat, telephoto lens, catchlight"),
    ("macro-nature", "Nature", "Macro nature",
     "Macro photograph of {subject}, dew drops, shallow focus"),
    ("seasonal-card", "Design", "Seasonal card",
     "Seasonal greeting card with {subject}, centred composition, text space"),
    ("character-sheet", "Illustration", "Character sheet",
     "Character reference sheet of {subject}, front and side views, neutral pose"),
    ("storyboard", "Design", "Storyboard frame",
     "Storyboard frame showing {subject}, clear staging, pencil-and-ink style"),
    ("texture-study", "Nature", "Texture study",
     "Close texture study of {subject}, raking light, high detail"),
    ("night-city", "Places", "Night city",
     "Night city scene with {subject}, wet pavement reflections, long exposure"),
)


def _preview_spec(template_id: str, category: str) -> dict[str, Any]:
    """Deterministic generated preview: hues + shapes from the id hash.

    The frontend renders this as inline SVG; there are no thumbnail
    image assets to ship, license, or go stale.
    """
    digest = hashlib.sha256(template_id.encode()).digest()
    hue = digest[0] * 360 // 256
    shapes = []
    kinds = ("circle", "rect", "triangle", "arc")
    for i in range(4):
        b = digest[1 + i * 3:4 + i * 3]
        shapes.append({
            "kind": kinds[b[0] % len(kinds)],
            "x": 8 + b[1] % 72, "y": 10 + b[2] % 56,
            "size": 10 + (b[0] % 22),
            "hue_offset": (b[1] % 60) - 30,
        })
    return {"kind": "generated-svg", "hue": hue, "shapes": shapes,
            "label": category}


def image_templates(category: str = "", query: str = "") -> dict[str, Any]:
    rows = []
    for tid, cat, title, prompt in _TEMPLATE_ROWS:
        if category and cat.lower() != category.lower():
            continue
        if query and query.lower() not in f"{title} {cat} {prompt}".lower():
            continue
        rows.append({
            "id": tid, "category": cat, "title": title, "prompt": prompt,
            "attribution": "Sangam original template",
            "preview": _preview_spec(tid, cat),
        })
    categories = sorted({cat for _, cat, _, _ in _TEMPLATE_ROWS})
    return {"templates": rows, "categories": categories,
            "total": len(_TEMPLATE_ROWS),
            "note": ("Curated original templates; previews are generated "
                     "in the browser — no thumbnail assets.")}


def render_template(template_id: str, subject: str) -> dict[str, Any]:
    for tid, cat, title, prompt in _TEMPLATE_ROWS:
        if tid == template_id:
            subject = str(subject or "").strip()[:200] or "your subject"
            return {"id": tid, "category": cat, "title": title,
                    "prompt": prompt.replace("{subject}", subject),
                    "attribution": "Sangam original template"}
    raise ValueError(f"Unknown template: {template_id!r}")
