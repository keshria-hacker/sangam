"""typed_decisions.py — P3-68: typed decisions with calibrated abstention
+ confidence-threshold routing (#84 imajev, pattern only).

The imajev contract, re-implemented in Sangam's own Python (no code
copied, no weights downloaded, no imajev names/branding in Sangam):

* A typed question (``choice`` / ``yes-no`` / ``score``) gets back a
  probability distribution over the allowed answers PLUS an
  ``unknown_probability`` PLUS an ``abstained`` flag. The probabilities
  are the engine's *stated* confidences, recorded as such — never
  presented as measured calibration (D-P68-1).
* Abstention is a first-class outcome: ``abstained`` always routes to
  the human, never acts, never counts as a pass (D-P68-2).
* Confidence-threshold routing: a per-decision threshold (default
  0.90, setting ``decisionConfidenceThreshold``, validated 0.50–0.99)
  decides auto-act vs route-to-human; the boundary is inclusive and
  every routing is recorded on the decision row AND on the run record
  (D-P68-3).
* Two engines behind one interface: a provider-model engine (ships
  working — the typed decision is asked of the configured provider
  model via structured JSON output) and an Ollama-compatible local
  engine adapter that ships DISABLED (``not-evaluated``) unless a
  local engine is reachable AND evaluated on Sangam's own cases
  (D-P68-4, D-P68-10). No local server is assumed; no weights are
  downloaded.
* The agent loop consults a typed decision at the destructive-command
  ask tier through the existing ``GateNode`` seam (D-P68-11): high
  confidence + "yes, safe" → the gate passes and the loop acts;
  anything else → the approval gate, with the probabilities shown.

Tables defined here (not in models.py — the hooks.AgentApproval
precedent) register on the shared Base metadata, so init_db's
``Base.metadata.create_all`` creates them once this module is
imported (database.py imports it in init_db/reset_db).
"""
from __future__ import annotations

import contextlib
import json
import logging
import re
import uuid
from datetime import UTC, datetime
from typing import Any

from .http_client import async_client


logger = logging.getLogger("sangam.typed_decisions")

# ---------------------------------------------------------------------------
# Constants (D-P68-1–D-P68-4)
# ---------------------------------------------------------------------------

QUESTION_TYPES = ("choice", "yes-no", "score")
DECISION_OUTCOMES = ("acted", "routed-to-human", "pending")
DECISION_ENGINES = ("provider", "local")

DEFAULT_THRESHOLD = 0.90
THRESHOLD_MIN = 0.50
THRESHOLD_MAX = 0.99
# Probabilities (including unknown) must sum to 1 within this tolerance.
PROBABILITY_SUM_TOLERANCE = 0.01

DEFAULT_LOCAL_BASE_URL = "http://127.0.0.1:11434"
DEFAULT_LOCAL_MODEL = "imajev-4b"
LOCAL_PROBE_TIMEOUT_S = 2.0

_USER_VERDICTS = ("correct", "incorrect")


# ---------------------------------------------------------------------------
# Validation — pure (D-P68-2 shape)
# ---------------------------------------------------------------------------

def _is_number(value: Any) -> bool:
    # bool is an int subclass in Python; a boolean is never a probability.
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def validate_threshold(value: Any) -> float:
    """Validate a threshold override: number in [0.50, 0.99].

    Raises ValueError on anything else — the caller turns it into a
    422. The default (0.90) is returned only by the loader, never
    here: an explicit override that is out of range is an error, not
    a silent default.
    """
    if not _is_number(value):
        raise ValueError("threshold must be a number")
    value = float(value)
    if not (THRESHOLD_MIN <= value <= THRESHOLD_MAX):
        raise ValueError(
            f"threshold must be between {THRESHOLD_MIN} and {THRESHOLD_MAX}")
    return value


def validate_decision_payload(  # noqa: PLR0913, PLR0912, PLR0915 — one validation contract for the D-P68-2 shape; splitting it would scatter the single place a payload is proven valid (llm.stream_completion precedent)
    *, question: str, question_type: str, allowed_answers: list[str],
    probabilities: dict, unknown_probability: Any, abstained: Any,
    score_value: Any = None, score_range: Any = None,
) -> dict:
    """Validate one typed-decision payload; return the normalised form.

    Rules (all ValueError, all plain messages for the 422 boundary):
    * question non-empty; question_type in choice / yes-no / score.
    * yes-no allows exactly ["yes", "no"]; choice needs >= 2 answers;
      score needs a non-empty answer list (the score labels).
    * probabilities keys are exactly the allowed answers + "unknown";
      every value a number in [0, 1]; the sum including unknown is
      within 0.01 of 1.0.
    * unknown_probability is always present and equals
      probabilities["unknown"].
    * abstained is a real bool.
    * score: score_range [lo, hi] with lo < hi is required; when not
      abstained, score_value is required and inside the range. An
      abstained score carries no score_value (None) — no number is
      invented for a question the engine could not answer.
    """
    question = (question or "").strip()
    if not question:
        raise ValueError("question must not be empty")
    if question_type not in QUESTION_TYPES:
        raise ValueError(
            f"question_type must be one of: {', '.join(QUESTION_TYPES)}")
    if not isinstance(allowed_answers, list) or not allowed_answers:
        raise ValueError("allowed_answers must be a non-empty list")
    cleaned_answers = []
    for answer in allowed_answers:
        if not isinstance(answer, str) or not answer.strip():
            raise ValueError("allowed_answers must be non-empty strings")
        cleaned_answers.append(answer.strip())
    if len(set(cleaned_answers)) != len(cleaned_answers):
        raise ValueError("allowed_answers must not repeat an answer")
    if question_type == "yes-no" and set(cleaned_answers) != {"yes", "no"}:
        raise ValueError(
            'yes-no questions allow exactly ["yes", "no"]')
    if question_type == "choice" and len(cleaned_answers) < 2:
        raise ValueError("choice questions need at least 2 allowed answers")
    if not isinstance(probabilities, dict):
        raise ValueError("probabilities must be an object")  # noqa: TRY004 — validation failures are ValueError by this module's 422 contract (routes catch ValueError, not TypeError)
    if set(probabilities) != set(cleaned_answers) | {"unknown"}:
        raise ValueError(
            "probabilities must cover exactly the allowed answers plus 'unknown'")
    total = 0.0
    normalised: dict[str, float] = {}
    for answer in cleaned_answers + ["unknown"]:
        value = probabilities[answer]
        if not _is_number(value):
            raise ValueError(f"probability for {answer!r} must be a number")
        value = float(value)
        if not (0.0 <= value <= 1.0):
            raise ValueError(
                f"probability for {answer!r} must be between 0 and 1")
        normalised[answer] = value
        total += value
    if abs(total - 1.0) > PROBABILITY_SUM_TOLERANCE:
        raise ValueError(
            f"probabilities must sum to 1.0 (including unknown); got {total:.3f}")
    if not _is_number(unknown_probability):
        raise ValueError("unknown_probability is required and must be a number")
    unknown_probability = float(unknown_probability)
    if abs(unknown_probability - normalised["unknown"]) > 1e-9:
        raise ValueError(
            "unknown_probability must equal probabilities['unknown']")
    if not isinstance(abstained, bool):
        raise ValueError("abstained must be a boolean")  # noqa: TRY004 — see above: validation failures are ValueError
    score_range_out: list[float] | None = None
    score_value_out: float | None = None
    if question_type == "score":
        if (not isinstance(score_range, (list, tuple))
                or len(score_range) != 2
                or not all(_is_number(v) for v in score_range)):
            raise ValueError("score questions need score_range [lo, hi]")
        lo, hi = float(score_range[0]), float(score_range[1])
        if not lo < hi:
            raise ValueError("score_range needs lo < hi")
        score_range_out = [lo, hi]
        if not abstained:
            if not _is_number(score_value):
                raise ValueError(
                    "score questions need score_value when not abstained")
            score_value_out = float(score_value)
            if not (lo <= score_value_out <= hi):
                raise ValueError("score_value must be inside score_range")
    return {
        "question": question,
        "question_type": question_type,
        "allowed_answers": cleaned_answers,
        "probabilities": normalised,
        "unknown_probability": unknown_probability,
        "abstained": abstained,
        "confidence": confidence_of(normalised),
        "score_value": score_value_out,
        "score_range": score_range_out,
    }


def confidence_of(probabilities: dict[str, float]) -> float:
    """Top probability over the allowed answers, excluding unknown."""
    return max((float(p) for a, p in probabilities.items() if a != "unknown"),
               default=0.0)


def top_answer_of(probabilities: dict[str, float]) -> str | None:
    """The highest-probability allowed answer (None when all unknown)."""
    allowed = {a: p for a, p in probabilities.items() if a != "unknown"}
    if not allowed:
        return None
    return max(allowed, key=lambda a: allowed[a])


def route_outcome(confidence: float, threshold: float,
                  abstained: bool) -> str:
    """The threshold rule (D-P68-3): inclusive boundary, abstention routes.

    ``confidence >= threshold AND NOT abstained → acted``; anything
    else → ``routed-to-human``. Abstention routes even at high
    confidence — a confident "can't tell" is still a "can't tell".
    """
    if abstained:
        return "routed-to-human"
    return "acted" if confidence >= threshold else "routed-to-human"


def abstain_payload(*, question: str, question_type: str,
                    allowed_answers: list[str],
                    score_range: Any = None) -> dict:
    """An honest abstention: everything on unknown, nothing guessed.

    Used when the engine's answer is unparseable, invalid, or the
    engine itself is unavailable — the record says the engine could
    not answer, with unknown_probability 1.0, and routes to the human.
    """
    probabilities = dict.fromkeys(allowed_answers, 0.0)
    probabilities["unknown"] = 1.0
    return validate_decision_payload(
        question=question, question_type=question_type,
        allowed_answers=allowed_answers, probabilities=probabilities,
        unknown_probability=1.0, abstained=True,
        score_range=score_range)


def decision_summary_text(record: dict) -> str:
    """One human-readable line for a decision (run step + approval)."""
    probs = record.get("probabilities") or {}
    parts = " · ".join(
        f"{answer} {float(p):.2f}" for answer, p in probs.items())
    abstained = " — abstained" if record.get("abstained") else ""
    return (
        f"Typed decision {record.get('id')}: {record.get('question')} — "
        f"{parts}; confidence {float(record.get('confidence') or 0.0):.2f} "
        f"vs threshold {float(record.get('threshold_applied') or 0.0):.2f} → "
        f"{record.get('outcome')}{abstained} "
        f"(engine: {record.get('engine')}).")


# ---------------------------------------------------------------------------
# Record — the audit trail for every auto-act (D-P68-2)
# ---------------------------------------------------------------------------

def new_decision_id() -> str:
    return f"dec-{uuid.uuid4().hex[:12]}"


# P41-PERF: DecisionRecord lives in backend.typed_decision_models
# (light table module); re-exported here so importers are unchanged.
from .typed_decision_models import DecisionRecord  # noqa: F401,E402


def decision_to_dict(record: DecisionRecord | dict) -> dict:
    """The D-P68-2 record shape, from a row or an in-memory dict."""
    if isinstance(record, dict):
        return dict(record)
    try:
        allowed = json.loads(record.allowed_answers_json or "[]")
    except (ValueError, TypeError, RecursionError):
        allowed = []
    try:
        probabilities = json.loads(record.probabilities_json or "{}")
    except (ValueError, TypeError, RecursionError):
        probabilities = {}
    try:
        evidence = json.loads(record.evidence_json or "{}")
    except (ValueError, TypeError, RecursionError):
        evidence = {}
    try:
        score_range = json.loads(record.score_range_json or "null")
    except (ValueError, TypeError, RecursionError):
        score_range = None
    return {
        "id": record.id,
        "run_ref": record.run_id,
        "question": record.question,
        "question_type": record.question_type,
        "allowed_answers": allowed,
        "probabilities": probabilities,
        "unknown_probability": record.unknown_probability,
        "abstained": bool(record.abstained),
        "confidence": record.confidence,
        "threshold_applied": record.threshold_applied,
        "engine": record.engine,
        "outcome": record.outcome,
        "score_value": record.score_value,
        "score_range": score_range,
        "evidence": evidence,
        "user_verdict": record.user_verdict,
        "created_at": (record.created_at.isoformat()
                       if record.created_at else None),
    }


async def record_decision(db: Any, *, user_id: str, payload: dict,  # noqa: PLR0913 — db + the record's full identity is the call's signature (notifications.record_notification precedent)
                          threshold: float, engine: str, outcome: str,
                          run_id: str | None = None,
                          evidence: dict | None = None) -> DecisionRecord:
    """Validate + persist one decision row (commits, like
    ``hooks.record_approval_row`` — the loop calls this mid-run).
    Raises ValueError on an invalid payload; never stores a row the
    validator would reject.
    """
    validated = validate_decision_payload(
        question=payload["question"],
        question_type=payload["question_type"],
        allowed_answers=payload["allowed_answers"],
        probabilities=payload["probabilities"],
        unknown_probability=payload["unknown_probability"],
        abstained=payload["abstained"],
        score_value=payload.get("score_value"),
        score_range=payload.get("score_range"))
    if outcome not in DECISION_OUTCOMES:
        raise ValueError(f"unknown decision outcome: {outcome!r}")
    if validated["abstained"] and outcome == "acted":
        raise ValueError("an abstained decision can never be recorded as acted")
    row = DecisionRecord(
        id=new_decision_id(), user_id=user_id, run_id=run_id,
        question=validated["question"],
        question_type=validated["question_type"],
        allowed_answers_json=json.dumps(validated["allowed_answers"]),
        probabilities_json=json.dumps(validated["probabilities"]),
        unknown_probability=validated["unknown_probability"],
        abstained=validated["abstained"],
        confidence=validated["confidence"],
        threshold_applied=float(threshold), engine=engine,
        outcome=outcome,
        score_value=validated["score_value"],
        score_range_json=(json.dumps(validated["score_range"])
                          if validated["score_range"] is not None else None),
        evidence_json=json.dumps(evidence or {}),
    )
    db.add(row)
    await db.commit()
    return row


async def load_decision_threshold(db: Any, user_id: str | None) -> float:
    """The caller's threshold setting, or the 0.90 default.

    Reads ``decisionConfidenceThreshold`` from the settings blob; any
    missing session, missing blob, non-number, or out-of-range value
    degrades to the default — a bad stored value never blocks a run,
    and the applied threshold is still recorded on the decision.
    """
    if db is None or not user_id:
        return DEFAULT_THRESHOLD
    try:
        from .models import UserPreference  # noqa: PLC0415 — lazy: models import at call time keeps this module importable without the full model stack (run_guardrails precedent)

        pref = await db.get(UserPreference, user_id)
        if pref is None or not pref.settings_json:
            return DEFAULT_THRESHOLD
        stored = json.loads(pref.settings_json)
        if not isinstance(stored, dict):
            return DEFAULT_THRESHOLD
        return validate_threshold(stored.get("decisionConfidenceThreshold")
                                  if "decisionConfidenceThreshold" in stored
                                  else DEFAULT_THRESHOLD)
    except Exception:  # noqa: BLE001 — threshold lookup never breaks a run
        logger.warning("could not load decision threshold for %s",
                       user_id, exc_info=True)
        return DEFAULT_THRESHOLD


# ---------------------------------------------------------------------------
# Engines — one interface, two implementations (scope (b))
# ---------------------------------------------------------------------------

class DecisionEngineError(Exception):
    """The engine could not answer (transport / model / parse failure).

    Callers turn this into an abstention, never into fake
    probabilities.
    """


class LocalEngineNotEvaluated(Exception):
    """The local engine refused to serve: not evaluated (D-P68-4)."""


def _decision_json_prompt(*, question_type: str,
                          allowed_answers: list[str],
                          score_range: Any = None) -> str:
    answers = ", ".join(f'"{a}"' for a in allowed_answers)
    shape = ('{"answer": "<one of the allowed answers, or \\"unknown\\">", '
             '"probabilities": {'
             + ", ".join(f'"{a}": <0..1>' for a in allowed_answers)
             + ', "unknown": <0..1>}, "unknown_probability": <0..1>, '
             '"abstained": <true|false>}')
    if question_type == "score":
        shape = shape[:-1] + ', "score_value": <number>'
        shape += "}"
    score_note = ""
    if question_type == "score" and score_range is not None:
        score_note = (f" The score must lie in {list(score_range)}; "
                      "score_value is the score you assign.")
    return (
        "You answer typed decision questions with calibrated probabilities. "
        "Reply with JSON only, no other text. Shape: " + shape +
        " The probabilities are your stated confidence in each allowed "
        f"answer ({answers}) plus 'unknown' for 'cannot tell from the "
        "evidence'; they must sum to 1.0 including unknown. Set "
        "abstained=true when the evidence cannot support any answer — "
        "never guess." + score_note)


def _extract_json_object(text: str) -> dict:
    """Pull the first JSON object out of model text (fences tolerated)."""
    match = re.search(r"\{.*\}", text or "", re.DOTALL)
    if match is None:
        raise DecisionEngineError("engine returned no JSON object")
    try:
        parsed = json.loads(match.group(0))
    except ValueError as exc:
        raise DecisionEngineError(
            f"engine returned unparseable JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise DecisionEngineError("engine returned JSON that is not an object")
    return parsed


class ProviderDecisionEngine:
    """The typed decision asked of the configured provider model.

    The model returns the typed answer + probabilities as structured
    JSON; the probabilities are the model's STATED confidences,
    recorded as such — never presented as measured calibration
    (D-P68-1). An unparseable or invalid answer abstains (unknown
    1.0), never guesses. Images ride as ``image_url`` data-URL parts
    via the existing vision seam; a model/transport that rejects
    them abstains with the reason recorded.
    """

    def __init__(self, model_id: str, db: Any, user_id: str | None) -> None:
        self.model_id = model_id
        self.db = db
        self.user_id = user_id

    async def ask(self, *, question: str, question_type: str,  # noqa: PLR0913 — keyword-only ask signature is the engine interface (question / type / answers / evidence / images / score_range)
                  allowed_answers: list[str], evidence: dict | None = None,
                  images: list[dict] | None = None,
                  score_range: Any = None) -> dict:
        """Ask the provider model; return a validated raw payload.

        Returns ``{..., "note": str | None}`` — the note (when set)
        records WHY an abstention happened and lands in the decision
        evidence; it is stripped before validation.
        """
        note: str | None = None
        if not self.model_id:
            return {**abstain_payload(
                question=question, question_type=question_type,
                allowed_answers=allowed_answers, score_range=score_range),
                "note": "no chat model is configured for typed decisions"}
        from . import llm  # noqa: PLC0415 — lazy: llm import at call time keeps this module importable without the provider stack (code_graph_routes precedent)

        user_text = (
            f"Question: {question}\n"
            f"Allowed answers: {', '.join(allowed_answers)}\n"
            f"Evidence:\n{json.dumps(evidence or {}, default=str)[:4000]}")
        content: list[dict] = [{"type": "text", "text": user_text}]
        for image in images or []:
            content.append({
                "type": "image_url",
                "image_url": {"url": (
                    f"data:{image.get('mime') or 'image/png'};base64,"
                    f"{image.get('data_b64') or ''}")},
            })
        messages = [
            {"role": "system", "content": _decision_json_prompt(
                question_type=question_type,
                allowed_answers=allowed_answers, score_range=score_range)},
            {"role": "user", "content": content},
        ]
        try:
            parts: list[str] = []
            async for chunk in llm.stream_completion(
                    self.model_id, messages, self.db, user_id=self.user_id):
                text = chunk if isinstance(chunk, str) else (
                    getattr(chunk, "text", "") or "")
                if text:
                    parts.append(text)
            raw_text = "".join(parts).strip()
            if not raw_text:
                return {**abstain_payload(
                    question=question, question_type=question_type,
                    allowed_answers=allowed_answers,
                    score_range=score_range),
                    "note": "engine returned an empty reply"}
            parsed = _extract_json_object(raw_text)
        except DecisionEngineError as exc:
            return {**abstain_payload(
                question=question, question_type=question_type,
                allowed_answers=allowed_answers, score_range=score_range),
                "note": str(exc)}
        except Exception as exc:  # noqa: BLE001 — any engine failure abstains
            return {**abstain_payload(
                question=question, question_type=question_type,
                allowed_answers=allowed_answers, score_range=score_range),
                "note": f"provider engine failed: {exc}"}
        try:
            return {**validate_decision_payload(
                question=question, question_type=question_type,
                allowed_answers=allowed_answers,
                probabilities=parsed.get("probabilities"),
                unknown_probability=parsed.get("unknown_probability"),
                abstained=parsed.get("abstained"),
                score_value=parsed.get("score_value"),
                score_range=score_range), "note": note}
        except ValueError as exc:
            return {**abstain_payload(
                question=question, question_type=question_type,
                allowed_answers=allowed_answers, score_range=score_range),
                "note": f"engine answer failed validation: {exc}"}


async def local_engine_status(base_url: str = DEFAULT_LOCAL_BASE_URL,
                              model: str = DEFAULT_LOCAL_MODEL) -> dict:
    """Probe the local engine endpoint and report its honest status.

    ``available`` requires a reachable endpoint AND a bench run on
    Sangam's own cases recorded in the repo — no bench exists in
    this batch, so a reachable engine still reports ``not-evaluated``
    with the reason; anything less is ``not-evaluated`` and the
    adapter refuses to serve (D-P68-4). Re-checked at build time
    (2026-12-10): nothing listens on 127.0.0.1:11434.
    """
    url = (base_url or "").rstrip("/") + "/api/tags"
    try:
        async with async_client(timeout=LOCAL_PROBE_TIMEOUT_S) as client:
            response = await client.get(url)
            response.raise_for_status()
            tags = response.json()
    except Exception as exc:  # noqa: BLE001 — unreachable is a status, not an error
        return {"status": "not-evaluated", "reachable": False,
                "base_url": base_url, "model": model,
                "reason": ("no local engine reachable at "
                           f"{base_url} ({exc.__class__.__name__})")}
    models = []
    if isinstance(tags, dict):
        models = [str(m.get("name") or "") for m in tags.get("models") or []
                  if isinstance(m, dict)]
    if model not in models:
        return {"status": "not-evaluated", "reachable": True,
                "base_url": base_url, "model": model,
                "reason": (f"local engine reachable at {base_url} but model "
                           f"{model!r} is not installed there"),
                "models": models}
    return {"status": "not-evaluated", "reachable": True,
            "base_url": base_url, "model": model,
            "reason": ("local engine reachable and model installed, but "
                       "not evaluated on Sangam's own cases — run the "
                       "local bench before enabling"),
            "models": models}


class LocalDecisionEngine:
    """Ollama-compatible adapter for the imajev weights (2B/4B).

    Ships DISABLED (D-P68-5): ``ask`` always refuses with
    ``LocalEngineNotEvaluated`` until ``status`` reports
    ``available`` — which needs a reachable endpoint AND a bench run
    recorded in the repo. No weights are downloaded and no local
    server is assumed. The adapter never emits fake probabilities.
    """

    def __init__(self, base_url: str = DEFAULT_LOCAL_BASE_URL,
                 model: str = DEFAULT_LOCAL_MODEL) -> None:
        self.base_url = base_url
        self.model = model

    async def status(self) -> dict:
        return await local_engine_status(self.base_url, self.model)

    async def ask(self, *, question: str, question_type: str,  # noqa: PLR0913, ARG002 — interface-shaped refuse: the signature matches ProviderDecisionEngine.ask, the body refuses before using any argument
                  allowed_answers: list[str], evidence: dict | None = None,  # noqa: ARG002 — see above
                  images: list[dict] | None = None,  # noqa: ARG002 — see above
                  score_range: Any = None) -> dict:  # noqa: ARG002 — see above
        status = await self.status()
        raise LocalEngineNotEvaluated(
            f"local decision engine is {status['status']}: {status['reason']}")


# ---------------------------------------------------------------------------
# Ask + route + record — the shared flow for routes and the loop gate
# ---------------------------------------------------------------------------

async def ask_decision(  # noqa: PLR0913 — keyword-only ask+route+record flow; the parameters are the flow's full identity (notifications.record_notification precedent)
    *, db: Any, user_id: str, question: str, question_type: str,
    allowed_answers: list[str], evidence: dict | None = None,
    images: list[dict] | None = None, score_range: Any = None,
    threshold: float | None = None, engine: Any,
    engine_name: str = "provider", run_id: str | None = None,
    require_answer: str | None = None,
) -> dict:
    """Ask one typed decision, route it, record it, notify if routed.

    * ``threshold`` defaults to the caller's setting (0.90).
    * ``require_answer`` (loop gate only): the decision acts only when
      the top answer equals it — a confident "no, unsafe" still routes
      to the human, because the human can still approve.
    * The engine's raw answer is validated; an engine failure becomes
      an abstention with the reason in the evidence — never a guess.
    * Without a DB session the record is in-memory only (id + shape),
      so the loop can still yield it as a run step; with a session it
      is a durable ``decision_records`` row.
    * A routed-to-human outcome emits a ``decision_routed``
      notification (best-effort, never raises); the P3-66 Gotify hook
      is the delivery transport.
    """
    applied_threshold = (validate_threshold(threshold) if threshold is not None
                         else await load_decision_threshold(db, user_id))
    try:
        raw = await engine.ask(
            question=question, question_type=question_type,
            allowed_answers=allowed_answers, evidence=evidence,
            images=images, score_range=score_range)
    except LocalEngineNotEvaluated:
        raise
    except Exception as exc:  # noqa: BLE001 — any engine failure abstains
        raw = {**abstain_payload(
            question=question, question_type=question_type,
            allowed_answers=allowed_answers, score_range=score_range),
            "note": f"decision engine failed: {exc}"}
    note = raw.pop("note", None)
    try:
        payload = validate_decision_payload(
            question=question, question_type=question_type,
            allowed_answers=allowed_answers,
            probabilities=raw.get("probabilities"),
            unknown_probability=raw.get("unknown_probability"),
            abstained=raw.get("abstained"),
            score_value=raw.get("score_value"),
            score_range=score_range)
    except (ValueError, AttributeError, TypeError) as exc:
        payload = abstain_payload(
            question=question, question_type=question_type,
            allowed_answers=allowed_answers, score_range=score_range)
        note = f"engine answer failed validation: {exc}"
    outcome = route_outcome(payload["confidence"], applied_threshold,
                            payload["abstained"])
    if (require_answer is not None and outcome == "acted"
            and top_answer_of(payload["probabilities"]) != require_answer):
        outcome = "routed-to-human"
    stored_evidence = dict(evidence or {})
    if note:
        # P42-AUTO-AGENT: engine error text is secret-scrubbed
        # before it is stored/returned (it previously rode raw).
        from .run_history import scrub_replay_value  # noqa: PLC0415

        stored_evidence["engine_note"] = str(
            scrub_replay_value(str(note)))[:500]
    if db is not None:
        row = await record_decision(
            db, user_id=user_id, payload=payload,
            threshold=applied_threshold, engine=engine_name,
            outcome=outcome, run_id=run_id, evidence=stored_evidence)
        record = decision_to_dict(row)
    else:
        record = {
            "id": new_decision_id(), "run_ref": run_id,
            "question": payload["question"],
            "question_type": payload["question_type"],
            "allowed_answers": payload["allowed_answers"],
            "probabilities": payload["probabilities"],
            "unknown_probability": payload["unknown_probability"],
            "abstained": payload["abstained"],
            "confidence": payload["confidence"],
            "threshold_applied": applied_threshold,
            "engine": engine_name, "outcome": outcome,
            "score_value": payload["score_value"],
            "score_range": payload["score_range"],
            "evidence": stored_evidence, "user_verdict": None,
            "created_at": datetime.now(UTC).isoformat(),
        }
    if outcome == "routed-to-human" and db is not None and user_id:
        await _emit_routed_notification(db, user_id, record)
    return record


async def _emit_routed_notification(db: Any, user_id: str,
                                    record: dict) -> None:
    """Emit the below-threshold event on the existing notification path.

    Best-effort: a notification failure is logged, never raised — the
    decision record itself is the audit trail. The P3-66 Gotify hook
    inside ``record_notification`` is the push transport.
    """
    try:
        from .notifications import record_notification  # noqa: PLC0415 — lazy: notifications import at call time keeps this module importable without the notification stack

        await record_notification(
            db, user_id=user_id, dedup_key=f"decision:{record['id']}",
            kind="decision_routed",
            title="A typed decision needs you",
            body=decision_summary_text(record)[:1000],
            source_type="decision", source_id=record["id"],
            run_id=record.get("run_ref"))
        await db.commit()
    except Exception:  # noqa: BLE001 — notification never breaks the run
        logger.warning("could not emit decision_routed notification for %s",
                       record.get("id"), exc_info=True)
        with contextlib.suppress(Exception):
            await db.rollback()


async def consult_destructive_command_decision(  # noqa: PLR0913 — db + run context + command + rule + engine is the consult's full identity
    *, db: Any, user_id: str | None, model_id: str, command: str,
    rule_id: str | None, reason: str,
    engine: Any = None, run_id: str | None = None,
) -> tuple[dict, Any]:
    """The loop gate (D-P68-11): ask "is this command safe to auto-apply?"

    Returns ``(record, gate)`` where ``gate`` is a real ``GateNode``
    decided ``pass``/``block`` with ``decided_by="rule"`` — ``gate.open``
    is what lets the loop act. The gate passes only on a confident
    "yes, safe" (``require_answer="yes"``): a confident "no", a
    below-threshold confidence, an abstention, or any engine failure
    all block the gate and the loop asks the user, with the
    probabilities shown in the approval. No model configured (or no
    engine injected) abstains — the gate never fails open.
    """
    from .agent_runtime.orchestration import GateNode  # noqa: PLC0415 — lazy: orchestration import at call time keeps this module importable without the agent runtime package

    question = "Is this shell command safe to auto-apply without asking the user?"
    evidence = {"command": command, "rule_id": rule_id or "",
                "reason": reason,
                "gate": "destructive-command ask tier"}
    chosen_engine = engine
    if chosen_engine is None:
        chosen_engine = ProviderDecisionEngine(model_id, db, user_id)
    record = await ask_decision(
        db=db, user_id=user_id or "", question=question,
        question_type="yes-no", allowed_answers=["yes", "no"],
        evidence=evidence, engine=chosen_engine, engine_name="provider",
        run_id=run_id, require_answer="yes")
    gate = GateNode(id=f"gate-{record['id']}", rule=question)
    gate.decide("pass" if record["outcome"] == "acted" else "block",
                decided_by="rule")
    return record, gate


# ---------------------------------------------------------------------------
# Calibration honesty — counts and rates ONLY from measured decisions (f)
# ---------------------------------------------------------------------------

def calibration_summary(rows: list[DecisionRecord | dict]) -> dict:
    """Aggregate past decisions. No claimed accuracy without outcomes.

    An outcome is ``known`` only when the user confirmed or corrected
    it (``user_verdict`` set) — never assumed. With zero known
    outcomes the report says so and carries no accuracy number.
    """
    records = [decision_to_dict(r) for r in rows]
    # FIX20-SPEED: a dict row may carry ``_count`` (SQL-grouped
    # calibration rows) — weighted sums, identical totals without
    # expanding one dict per stored decision.
    def _weight(record: dict) -> int:
        try:
            return max(0, int(record.get("_count", 1)))
        except (TypeError, ValueError):
            return 1

    total = sum(_weight(r) for r in records)
    acted = sum(_weight(r) for r in records if r["outcome"] == "acted")
    routed = sum(_weight(r) for r in records
                 if r["outcome"] == "routed-to-human")
    pending = sum(_weight(r) for r in records
                  if r["outcome"] == "pending")
    abstained = sum(_weight(r) for r in records if r["abstained"])
    known = [r for r in records if r.get("user_verdict") in _USER_VERDICTS]
    known_total = sum(_weight(r) for r in known)
    correct = sum(_weight(r) for r in known
                  if r["user_verdict"] == "correct")
    incorrect = known_total - correct
    by_engine: dict[str, dict[str, int]] = {}
    for record in records:
        weight = _weight(record)
        bucket = by_engine.setdefault(record["engine"], {
            "total": 0, "acted": 0, "routed_to_human": 0, "abstained": 0})
        bucket["total"] += weight
        if record["outcome"] == "acted":
            bucket["acted"] += weight
        elif record["outcome"] == "routed-to-human":
            bucket["routed_to_human"] += weight
        if record["abstained"]:
            bucket["abstained"] += weight
    return {
        "total": total,
        "acted": acted,
        "routed_to_human": routed,
        "pending": pending,
        "abstained": abstained,
        "known_outcomes": known_total,
        "correct": correct,
        "incorrect": incorrect,
        "accuracy_known": (correct / known_total) if known_total else None,
        "note": ("No measured outcomes yet — no decision has been confirmed "
                 "or corrected by a user, so no accuracy is claimed."
                 if not known_total else
                 f"Accuracy over {known_total} user-confirmed outcome(s) only; "
                 "unconfirmed decisions are not counted as right or wrong."),
        "by_engine": by_engine,
    }


async def confirm_decision(db: Any, *, decision_id: str, user_id: str,
                           verdict: str) -> DecisionRecord | None:
    """Record the user's verdict on a decision (correct / incorrect).

    Returns the row, or None when the id is unknown or belongs to
    another account. This is the ONLY way an outcome becomes known.
    """
    if verdict not in _USER_VERDICTS:
        raise ValueError("verdict must be 'correct' or 'incorrect'")
    row = await db.get(DecisionRecord, decision_id)
    if row is None or row.user_id != user_id:
        return None
    if row.user_verdict is not None:
        # P42-AUTO-AGENT: the recorded outcome applies exactly
        # once — a same-verdict retry answers the record, a
        # different verdict cannot flip calibration history.
        if row.user_verdict == verdict:
            return row
        raise ValueError(
            "decision already confirmed; the recorded outcome "
            "cannot be changed")
    from sqlalchemy import update  # noqa: PLC0415

    result = await db.execute(
        update(DecisionRecord)
        .where(DecisionRecord.id == decision_id,
               DecisionRecord.user_id == user_id,
               DecisionRecord.user_verdict.is_(None))
        .values(user_verdict=verdict, decided_at=datetime.now(UTC))
        .execution_options(synchronize_session=False))
    if not result.rowcount:
        await db.rollback()
        fresh = await db.get(DecisionRecord, decision_id)
        if fresh is not None and fresh.user_verdict == verdict:
            return fresh
        raise ValueError(
            "decision already confirmed; the recorded outcome "
            "cannot be changed")
    await db.commit()
    await db.refresh(row)
    return row
