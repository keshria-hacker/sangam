"""ledgers.py — Phase 7 P7-18: Proof Ledger, Egress Ledger, calibrated
abstention extended, closed self-improvement loop (clean subset).

Sangam-native mechanisms (no peer ships these as first-class integrated
capabilities; plan §P7-18 / capability map §5 #1, #2, #3, #5):

1. **Proof Ledger** — claim-level provenance unified per answer/run:
   sources (citations + prompt context: documents, memories, web,
   observations), tools called, model + routing/fallback decision,
   checks run and their verdicts, user feedback, egress + abstention
   records for the turn — assembled from the evidence Sangam already
   persists (``Message.citations_json`` / ``tool_calls_json`` /
   ``generation_json``, ``AgentRun.steps_json``) plus the ledger tables
   below. Claims are split from the answer and matched to citations
   *lexically* ([n] markers, URLs, title/excerpt token overlap); the
   method is disclosed in every ledger — lexical support is evidence
   of grounding, never presented as semantic proof. Exportable as an
   audit bundle (JSON + Markdown) with a SHA-256 integrity hash over
   the canonical bundle.
2. **Egress Ledger** — per-run itemized data-egress map: what left
   the machine, to whom, in which categories, approximately how many
   bytes, and what was redacted/withheld; a pre-flight preview that
   answers the same question *before* a run; and a catalogue of every
   network use in the product for the Settings privacy page.
   Recording is metadata-only: categories, counts and byte estimates,
   never prompt/memory/document text.
3. **Calibrated abstention extended** — the P3-68 typed-decision
   abstention primitive extended to two more gates: RAG
   answer/no-answer (formalising the corrective-retrieval grade) and
   memory write/no-write (formalising the extraction importance
   floor). Every gate decision is recorded with its stated confidence
   and threshold; user verdicts on decisions feed a *measured*
   calibration report (Brier score, expected calibration error,
   accuracy-when-acted, abstention rate, per gate). No verdicts yet
   means the report says so — calibration is never claimed from
   stated confidences alone.
4. **Self-improvement loop (clean subset)** — trace mining over the
   user's own abstention outcomes proposes threshold changes as
   diffs; each proposal carries a pinned eval set (the mined
   decisions themselves), is scored before/after on that set, applies
   only after explicit approval *and* a passing eval, writes through
   ``LedgerState`` (the value the gates actually read), and rolls
   back to the exact prior value. Prompt/skill/routing-text proposals
   are deliberately out of this subset: they have no pinned-eval
   oracle as clean as decision outcomes, so they stay deferred.

Tables live here on the shared ``Base`` metadata (the polish_cluster
precedent); the Alembic revision mirrors them. All record helpers are
best-effort and never raise into a chat/memory path.
"""
from __future__ import annotations

import hashlib
import ipaddress
import json
import logging
import re
import uuid
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import Text, select
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base

logger = logging.getLogger("sangam.ledgers")

# ------------------------------------------------------------------ tables

EGRESS_KINDS = (
    "provider", "web_search", "tool", "notify", "email", "calendar",
    "model_download", "mcp", "openapi_tool", "connector", "media",
    "caldav", "telemetry",  # P8-GAP-2
    "other",
)
LOCALITIES = ("local", "lan", "remote", "unknown")
GATES = ("rag", "memory_write", "routing")
OUTCOMES = ("correct", "incorrect")
PROPOSAL_STATUSES = ("proposed", "approved", "applied", "rolled_back",
                     "rejected")
# LedgerState keys an improvement proposal may change — exactly the
# thresholds the abstention gates read, nothing else.
IMPROVABLE_KEYS = {
    "memory_write_threshold": (0.30, 0.95),
    "rag_threshold": (0.05, 0.90),
}
# P8-GAP-2: prompt/skill text proposals. Applied values live in
# LedgerState and are read into chat guidance; eval cases are
# {"must_include": "..."} / {"must_exclude": "..."} checks the new
# text must pass (and the old text must not already pass all of).
IMPROVABLE_TEXT_KEYS = ("prompt_addendum", "skill_guidance")
MAX_PROPOSAL_TEXT = 4000
DEFAULT_THRESHOLDS = {"rag": 0.35, "memory_write": 0.55, "routing": 0.90}
_GATE_STATE_KEY = {"rag": "rag_threshold",
                   "memory_write": "memory_write_threshold"}


class EgressEvent(Base):
    __tablename__ = "egress_events"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    run_kind: Mapped[str] = mapped_column(Text, default="chat")
    run_ref: Mapped[str] = mapped_column(Text, default="", index=True)
    destination_kind: Mapped[str] = mapped_column(Text, default="provider")
    destination_label: Mapped[str] = mapped_column(Text, default="")
    host: Mapped[str] = mapped_column(Text, default="")
    locality: Mapped[str] = mapped_column(Text, default="unknown")
    # JSON {category: {"count": n, "bytes_approx": n}} — metadata only.
    categories_json: Mapped[str] = mapped_column(Text, default="{}")
    bytes_approx: Mapped[int] = mapped_column(default=0)
    redactions_json: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC))


class AbstentionDecision(Base):
    __tablename__ = "abstention_decisions"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    gate: Mapped[str] = mapped_column(Text, index=True)
    subject_ref: Mapped[str] = mapped_column(Text, default="", index=True)
    confidence: Mapped[float] = mapped_column(default=0.0)
    threshold: Mapped[float] = mapped_column(default=0.0)
    acted: Mapped[bool] = mapped_column(default=False)
    reason: Mapped[str] = mapped_column(Text, default="")
    detail_json: Mapped[str] = mapped_column(Text, default="{}")
    # User verdict on whether the decision (act or abstain) was right.
    outcome: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC))


class ImprovementProposal(Base):
    __tablename__ = "improvement_proposals"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    title: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(Text, default="trace_mining")
    # JSON {"key", "from", "to"} — a threshold diff.
    change_json: Mapped[str] = mapped_column(Text, default="{}")
    # JSON pinned eval cases: [{"confidence", "outcome"}...]
    eval_cases_json: Mapped[str] = mapped_column(Text, default="[]")
    eval_result_json: Mapped[str] = mapped_column(Text, default="{}")
    status: Mapped[str] = mapped_column(Text, default="proposed")
    created_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC))


class LedgerState(Base):
    """Applied improvement values the gates read, with the prior value
    kept for exact rollback. One row per (user, key)."""

    __tablename__ = "ledger_state"

    user_id: Mapped[str] = mapped_column(Text, primary_key=True)
    key: Mapped[str] = mapped_column(Text, primary_key=True)
    value_json: Mapped[str] = mapped_column(Text, default="null")
    prior_json: Mapped[str] = mapped_column(Text, default="null")
    updated_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC))


def _loads(raw: Any, fallback: Any) -> Any:
    try:
        value = json.loads(raw or "")
    except (TypeError, ValueError):
        return fallback
    if fallback is None:
        return value
    return value if isinstance(value, type(fallback)) else fallback


def _new_id() -> str:
    return uuid.uuid4().hex[:16]


# ------------------------------------------------------- locality / egress

_LOCAL_PROVIDERS = {"ollama", "mock", "gateway", "lmstudio", "llamacpp",
                    "local"}


def classify_host(host: str) -> str:
    """local (loopback) / lan (private range) / remote / unknown."""
    host = (host or "").strip().lower().strip("[]")
    if not host:
        return "unknown"
    if host in ("localhost",) or host.endswith(".local"):
        return "local" if host == "localhost" else "lan"
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return "remote"
    if ip.is_loopback:
        return "local"
    if ip.is_private or ip.is_link_local:
        return "lan"
    return "remote"


def classify_provider(provider_id: str | None) -> dict[str, str]:
    """Destination record for a model provider: label, host, locality.
    Grounded in the provider registry when it knows the provider;
    an unknown provider is honestly 'unknown', never guessed local."""
    pid = (provider_id or "").strip().lower()
    if not pid:
        return {"label": "unknown", "host": "", "locality": "unknown"}
    if pid in _LOCAL_PROVIDERS:
        return {"label": pid, "host": "localhost", "locality": "local"}
    try:
        from .providers.compat import PROVIDERS  # noqa: PLC0415 — lazy: registry import must not break ledger import

        info = PROVIDERS.get(pid) or {}
    except Exception:  # noqa: BLE001 — registry must never break a ledger
        info = {}
    url = str(info.get("url") or "")
    host = urlparse(url).hostname or ""
    if info.get("local"):
        return {"label": str(info.get("label") or pid),
                "host": host or "localhost", "locality": "local"}
    if host:
        return {"label": str(info.get("label") or pid), "host": host,
                "locality": classify_host(host)}
    return {"label": pid, "host": "", "locality": "unknown"}


# Every network use in the product, for the Settings privacy page.
# Each entry names the trigger, what leaves, to whom, and the control
# that turns it off. Kept honest: inbound surfaces are listed too.
NETWORK_USES: list[dict[str, str]] = [
    {"id": "model_provider", "label": "Model provider calls",
     "when": "Every chat/agent turn that uses a cloud model",
     "what_leaves": "The prompt: your message, conversation history, "
                    "and any context folded in (memories, document "
                    "excerpts, web results, tool results)",
     "destination": "The provider of the model you selected",
     "locality": "remote (local models stay on this machine)",
     "control": "Pick a local model; per-turn detail in the egress ledger"},
    {"id": "web_search", "label": "Web search",
     "when": "A turn with web search on (or auto-triggered)",
     "what_leaves": "The search query derived from your message",
     "destination": "Your configured search provider",
     "locality": "remote",
     "control": "Turn web search off for the turn/chat"},
    {"id": "web_fetch", "label": "Web page fetch / crawl",
     "when": "You attach a URL, run research, or a tool fetches a page",
     "what_leaves": "The URL being fetched (the site sees this machine's IP)",
     "destination": "The site being fetched",
     "locality": "remote",
     "control": "Only runs on your action or an approved tool call"},
    {"id": "notify_channels", "label": "Push notification channels",
     "when": "A notification event you enabled fires",
     "what_leaves": "Notification title and body",
     "destination": "Your configured channel (chat bot, webhook, "
                    "topic-push server, or email)",
     "locality": "remote (topic-push can be your own server)",
     "control": "Per-event toggles, off by default"},
    {"id": "email", "label": "Email inbox",
     "when": "You connect a mailbox and sync or send a draft",
     "what_leaves": "Mailbox credentials (to your mail server only) "
                    "and any message you approve sending",
     "destination": "Your mail server (IMAP/SMTP)",
     "locality": "remote",
     "control": "Disconnect the mailbox; drafts never auto-send"},
    {"id": "calendar_subscribe", "label": "Calendar subscriptions",
     "when": "A subscribed calendar feed refreshes",
     "what_leaves": "The feed URL request",
     "destination": "The calendar feed host",
     "locality": "remote",
     "control": "Remove the subscription"},
    {"id": "model_download", "label": "Local model downloads",
     "when": "You download a model for a local engine",
     "what_leaves": "The model repository request",
     "destination": "The model hub you picked from",
     "locality": "remote (the model then runs locally)",
     "control": "Only on your explicit download action"},
    {"id": "provider_discovery", "label": "Provider model discovery / quota",
     "when": "Listing models or checking quota for a configured provider",
     "what_leaves": "Your provider API key (to that provider only)",
     "destination": "The provider being listed",
     "locality": "remote",
     "control": "Remove the provider key"},
    {"id": "mcp_tools", "label": "External tool servers (MCP / OpenAPI)",
     "when": "An approved tool call runs against a server you added",
     "what_leaves": "The tool arguments for that call",
     "destination": "The tool server you configured",
     "locality": "depends on the server (can be local)",
     "control": "Tool approval gates; remove the server"},
    {"id": "connectors", "label": "Connected accounts",
     "when": "You use a connected service (files, calendar, mail…)",
     "what_leaves": "The request the feature makes to that service",
     "destination": "The connected service",
     "locality": "remote",
     "control": "Disconnect the account"},
    {"id": "media_engines", "label": "Image / voice engines",
     "when": "You generate media with a cloud engine",
     "what_leaves": "The generation prompt (and source media, if any)",
     "destination": "The engine provider you selected",
     "locality": "remote (local engines stay on this machine)",
     "control": "Pick a local engine"},
    {"id": "lan_access", "label": "Phone / LAN access (inbound)",
     "when": "You enable LAN access and pair a phone by QR code",
     "what_leaves": "Nothing leaves; your phone reaches Sangam on your "
                    "own network",
     "destination": "Your local network only",
     "locality": "lan",
     "control": "Turn LAN access off; revoke pairing"},
    {"id": "gateway_inbound", "label": "Sangam API gateway (inbound)",
     "when": "Your other tools call Sangam with your Sangam key",
     "what_leaves": "Replies go to the caller; model calls then follow "
                    "the model-provider row above",
     "destination": "Whoever holds your scoped token",
     "locality": "depends on exposure",
     "control": "Revoke the token; budgets cap spend"},
    {"id": "publish_share", "label": "Published pages / share links",
     "when": "You publish a page or share a conversation snapshot",
     "what_leaves": "The published snapshot, to anyone with the link",
     "destination": "Link holders",
     "locality": "remote if Sangam is reachable",
     "control": "Revoke the link (permanent)"},
]


def preflight_egress(*, model: str = "", prompt_chars: int = 0,  # noqa: PLR0913 — one ledger record contract; splitting scatters it
                     history_messages: int = 0, include_memory: bool = False,
                     memory_count: int = 0, document_count: int = 0,
                     document_bytes: int = 0, web_search: bool = False,
                     tools: bool = False) -> dict[str, Any]:
    """Pre-flight preview: what would leave the machine for a run with
    these ingredients, to whom — before anything is sent. Byte figures
    are labelled estimates (chars ≈ bytes for prompt text)."""
    provider = (model or "").split("::", 1)[0] if model else ""
    dest = classify_provider(provider)
    categories: dict[str, dict[str, int]] = {}
    if prompt_chars:
        categories["prompt"] = {"count": 1, "bytes_approx": int(prompt_chars)}
    if history_messages:
        categories["history"] = {"count": int(history_messages),
                                 "bytes_approx": 0}
    if include_memory:
        categories["memories"] = {"count": int(memory_count),
                                  "bytes_approx": 0}
    if document_count:
        categories["documents"] = {"count": int(document_count),
                                   "bytes_approx": int(document_bytes)}
    if tools:
        categories["tool_results"] = {"count": 0, "bytes_approx": 0}
    items = [{
        "destination_kind": "provider",
        "destination_label": dest["label"], "host": dest["host"],
        "locality": dest["locality"],
        "leaves_machine": dest["locality"] in ("remote", "lan"),
        "categories": categories,
    }]
    if web_search:
        items.append({
            "destination_kind": "web_search",
            "destination_label": "configured search provider",
            "host": "", "locality": "remote", "leaves_machine": True,
            "categories": {"search_query": {"count": 1, "bytes_approx": 0}},
        })
    warnings = []
    if dest["locality"] == "remote" and include_memory:
        warnings.append("Saved memories recalled for this turn will be "
                        "sent to the remote provider.")
    if dest["locality"] == "remote" and document_count:
        warnings.append("Document excerpts will be sent to the remote "
                        "provider.")
    if dest["locality"] == "unknown":
        warnings.append("Provider locality is unknown — treat this as "
                        "leaving the machine.")
    return {"model": model, "items": items, "warnings": warnings,
            "leaves_machine": any(i["leaves_machine"] for i in items),
            "estimate_note": "Byte figures are estimates; counts are exact "
                             "for the ingredients you declared."}


def egress_out(row: EgressEvent) -> dict[str, Any]:
    return {
        "id": row.id, "run_kind": row.run_kind, "run_ref": row.run_ref,
        "destination_kind": row.destination_kind,
        "destination_label": row.destination_label, "host": row.host,
        "locality": row.locality,
        "categories": _loads(row.categories_json, {}),
        "bytes_approx": row.bytes_approx,
        "redactions": _loads(row.redactions_json, []),
        "leaves_machine": row.locality in ("remote", "lan"),
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


async def record_egress(db, *, user_id: str, run_kind: str, run_ref: str,  # noqa: PLR0913 — one ledger record contract; splitting scatters it
                        destination_kind: str, destination_label: str,
                        host: str, locality: str,
                        categories: dict, redactions: list | None = None,
                        commit: bool = True) -> EgressEvent:
    if destination_kind not in EGRESS_KINDS:
        destination_kind = "other"
    if locality not in LOCALITIES:
        locality = "unknown"
    total = sum(int((c or {}).get("bytes_approx") or 0)
                for c in categories.values() if isinstance(c, dict))
    row = EgressEvent(
        id=_new_id(), user_id=user_id, run_kind=run_kind, run_ref=run_ref,
        destination_kind=destination_kind,
        destination_label=destination_label[:120], host=host[:253],
        locality=locality, categories_json=json.dumps(categories),
        bytes_approx=total, redactions_json=json.dumps(redactions or []))
    db.add(row)
    if commit:
        await db.commit()
    return row


# ---------------------------------------------------- calibrated abstention

def rag_gate(*, grade: str, top_score: float, answered: bool,
             explicit: bool, threshold: float | None = None) -> dict:
    """Formalise the corrective-retrieval answer/no-answer decision.
    Confidence is the stated retrieval confidence (top score when
    strong, its complement distance when weak) — recorded as stated,
    calibrated only through user verdicts."""
    thr = DEFAULT_THRESHOLDS["rag"] if threshold is None else threshold
    score = max(0.0, min(1.0, float(top_score or 0.0)))
    if explicit and answered:
        return {"gate": "rag", "acted": True, "confidence": score,
                "threshold": thr,
                "reason": "user-picked sources ground the answer even "
                          "when the ambient grade is weak"}
    if answered and grade == "strong":
        return {"gate": "rag", "acted": True, "confidence": score,
                "threshold": thr,
                "reason": "retrieval grade strong — grounded answer"}
    return {"gate": "rag", "acted": False, "confidence": score,
            "threshold": thr,
            "reason": "retrieval grade weak — abstain from grounding "
                      "in insufficient evidence"}


def memory_write_gate(*, importance: float, kind: str = "",
                      threshold: float | None = None) -> dict:
    """Write/no-write gate for auto-extracted memories. Default
    threshold equals the historical importance floor, so behaviour is
    unchanged until an approved improvement moves it."""
    thr = (DEFAULT_THRESHOLDS["memory_write"] if threshold is None
           else threshold)
    conf = max(0.0, min(1.0, float(importance or 0.0)))
    acted = conf >= thr
    return {"gate": "memory_write", "acted": acted, "confidence": conf,
            "threshold": thr,
            "reason": (f"importance {conf:.2f} meets the write threshold"
                       if acted else
                       f"importance {conf:.2f} below the write threshold "
                       "— not stored")}


async def gate_threshold(db, user_id: str, gate: str) -> float:
    """The threshold a gate actually uses: an applied improvement
    value when present, else the default. Never raises."""
    default = DEFAULT_THRESHOLDS.get(gate, 0.5)
    key = _GATE_STATE_KEY.get(gate)
    if not key or not user_id:
        return default
    try:
        row = await db.scalar(select(LedgerState).where(
            LedgerState.user_id == user_id, LedgerState.key == key))
        if row is not None:
            value = _loads(row.value_json, None)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                lo, hi = IMPROVABLE_KEYS[key]
                return max(lo, min(hi, float(value)))
    except Exception:  # noqa: BLE001 — a gate must never break its caller
        logger.debug("gate_threshold lookup failed", exc_info=True)
    return default


async def applied_text_guidance(db, user_id: str) -> list[str]:
    """Applied prompt/skill proposal texts, for chat guidance."""
    try:
        rows = (await db.execute(select(LedgerState).where(
            LedgerState.user_id == user_id,
            LedgerState.key.in_(IMPROVABLE_TEXT_KEYS)))).scalars().all()
        out = []
        for row in rows:
            value = _loads(row.value_json, "")
            if isinstance(value, str) and value.strip():
                label = ("Prompt guidance" if row.key == "prompt_addendum"
                         else "Skill guidance")
                out.append(f"{label}: {value.strip()[:MAX_PROPOSAL_TEXT]}")
        return out
    except Exception:  # noqa: BLE001 — guidance never breaks chat
        return []


async def record_decision(db, *, user_id: str, decision: dict,  # noqa: PLR0913 — one ledger record contract; splitting scatters it
                          subject_ref: str = "", detail: dict | None = None,
                          commit: bool = True) -> AbstentionDecision:
    row = AbstentionDecision(
        id=_new_id(), user_id=user_id, gate=decision["gate"],
        subject_ref=subject_ref[:120],
        confidence=float(decision["confidence"]),
        threshold=float(decision["threshold"]),
        acted=bool(decision["acted"]), reason=decision["reason"][:500],
        detail_json=json.dumps(detail or {}))
    db.add(row)
    if commit:
        await db.commit()
    return row


def decision_out(row: AbstentionDecision) -> dict[str, Any]:
    return {
        "id": row.id, "gate": row.gate, "subject_ref": row.subject_ref,
        "confidence": row.confidence, "threshold": row.threshold,
        "acted": row.acted, "reason": row.reason,
        "detail": _loads(row.detail_json, {}), "outcome": row.outcome,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def calibration_report(decisions: list[dict]) -> dict[str, Any]:
    """Measured calibration from user verdicts. ``decisions`` are
    decision_out-shaped dicts. With no verdicts every metric is null
    and the report says why — stated confidence is not calibration."""
    def report_for(rows: list[dict]) -> dict[str, Any]:
        judged = [r for r in rows if r.get("outcome") in OUTCOMES]
        acted = [r for r in rows if r.get("acted")]
        out: dict[str, Any] = {
            "decisions": len(rows), "judged": len(judged),
            "abstention_rate": (round(1 - len(acted) / len(rows), 4)
                                if rows else None),
            "brier": None, "ece": None, "accuracy_when_acted": None,
        }
        if not judged:
            return out
        # Predicted P(decision was right): confidence when acted,
        # 1-confidence when abstained (confidence = P(acting is right)).
        pairs = []
        for r in judged:
            conf = max(0.0, min(1.0, float(r.get("confidence") or 0.0)))
            p = conf if r.get("acted") else 1.0 - conf
            y = 1.0 if r["outcome"] == "correct" else 0.0
            pairs.append((p, y))
        out["brier"] = round(sum((p - y) ** 2 for p, y in pairs)
                             / len(pairs), 4)
        bins: dict[int, list[tuple[float, float]]] = {}
        for p, y in pairs:
            bins.setdefault(min(4, int(p * 5)), []).append((p, y))
        out["ece"] = round(sum(
            len(v) / len(pairs)
            * abs(sum(p for p, _ in v) / len(v) - sum(y for _, y in v) / len(v))
            for v in bins.values()), 4)
        acted_judged = [r for r in judged if r.get("acted")]
        if acted_judged:
            out["accuracy_when_acted"] = round(
                sum(1 for r in acted_judged if r["outcome"] == "correct")
                / len(acted_judged), 4)
        return out

    by_gate = {gate: report_for([d for d in decisions
                                 if d.get("gate") == gate])
               for gate in GATES
               if any(d.get("gate") == gate for d in decisions)}
    overall = report_for(decisions)
    return {
        "overall": overall, "by_gate": by_gate,
        "measured": overall["judged"] > 0,
        "note": ("Calibration is measured from your verdicts on gate "
                 "decisions." if overall["judged"] else
                 "No verdicts yet — mark gate decisions correct or "
                 "incorrect and calibration will be measured from them. "
                 "Stated confidence alone is not calibration."),
    }


# ------------------------------------------------------------ proof ledger

_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(\[])")
_TOKEN_RE = re.compile(r"[a-z0-9]{4,}")
_CITE_MARKER_RE = re.compile(r"\[(\d{1,3})\]")
_URL_RE = re.compile(r"https?://[^\s)\]\"']+")
MAX_CLAIMS = 60


def split_claims(text: str) -> list[str]:
    """Sentence-level claims from an answer. Code fences and markdown
    scaffolding are stripped; very short fragments are not claims."""
    cleaned = re.sub(r"```.*?```", " ", text or "", flags=re.S)
    cleaned = re.sub(r"^#{1,6}\s+.*$", " ", cleaned, flags=re.M)
    cleaned = re.sub(r"[*_`>|]", " ", cleaned)
    claims = []
    for part in _SENTENCE_RE.split(cleaned):
        claim = " ".join(part.split()).strip(" -•")
        if len(claim) >= 25:
            claims.append(claim[:600])
        if len(claims) >= MAX_CLAIMS:
            break
    return claims


def _tokens(text: str) -> set[str]:
    return set(_TOKEN_RE.findall((text or "").lower()))


def match_claims(claims: list[str], citations: list[dict]) -> list[dict]:
    """Lexical claim→citation matching, disclosed as such. A claim is
    'supported' by an explicit [n] marker, a cited URL, or strong
    title/excerpt token overlap; 'weak' on partial overlap; else
    'unsupported' — which means no recorded source backs it, not that
    it is false."""
    prepared = []
    for i, cit in enumerate(citations):
        excerpt = str(cit.get("text") or cit.get("snippet")
                      or cit.get("content") or "")
        prepared.append({
            "index": i, "title": str(cit.get("title") or ""),
            "url": str(cit.get("url") or ""),
            "title_tokens": _tokens(str(cit.get("title") or "")),
            "excerpt_tokens": _tokens(excerpt),
        })
    out = []
    for claim in claims:
        claim_tokens = _tokens(claim)
        support: list[dict] = []
        markers = {int(m) - 1 for m in _CITE_MARKER_RE.findall(claim)}
        urls = set(_URL_RE.findall(claim))
        for cit in prepared:
            method, score = None, 0.0
            if cit["index"] in markers:
                method, score = "citation_marker", 1.0
            elif cit["url"] and cit["url"] in urls:
                method, score = "cited_url", 1.0
            elif claim_tokens and cit["excerpt_tokens"]:
                overlap = len(claim_tokens & cit["excerpt_tokens"]) \
                    / len(claim_tokens)
                if overlap >= 0.35:
                    method, score = "excerpt_overlap", round(overlap, 3)
                elif cit["title_tokens"] and len(
                        claim_tokens & cit["title_tokens"]) >= max(
                        2, len(cit["title_tokens"]) // 2):
                    method, score = "title_overlap", round(overlap, 3)
            if method:
                support.append({"citation_index": cit["index"],
                                "title": cit["title"], "method": method,
                                "score": score})
        support.sort(key=lambda s: -s["score"])
        best = support[0]["score"] if support else 0.0
        status = ("supported" if best >= 0.35 else
                  "weak" if support else "unsupported")
        out.append({"claim": claim, "status": status,
                    "support": support[:3]})
    return out


def _source_out(cit: dict, index: int) -> dict:
    return {
        "index": index,
        "title": str(cit.get("title") or cit.get("label") or "Source")[:200],
        "source_type": str(cit.get("source_type") or cit.get("type")
                           or "citation"),
        "url": cit.get("url"), "file_id": cit.get("file_id"),
        "chunk_index": cit.get("chunk_index"),
        "source_id": cit.get("source_id"),
        "reason": str(cit.get("reason") or "")[:300],
        "excerpt": str(cit.get("text") or cit.get("snippet")
                       or cit.get("content") or "")[:600],
    }


def build_proof_ledger(*, subject: dict, content: str, model: str,  # noqa: PLR0913 — one ledger record contract; splitting scatters it
                       citations: list[dict], tool_calls: list[dict],
                       generation: dict, feedback: str | None = None,
                       egress: list[dict] | None = None,
                       decisions: list[dict] | None = None) -> dict:
    """Unify one answer's provenance. Pure: callers supply the
    persisted evidence; nothing is invented for missing parts."""
    sources = [_source_out(c, i) for i, c in enumerate(citations)
               if isinstance(c, dict)]
    by_type: dict[str, int] = {}
    for s in sources:
        by_type[s["source_type"]] = by_type.get(s["source_type"], 0) + 1
    claims = match_claims(split_claims(content), citations)
    verdicts = []
    for key, label in (("citation_grounding", "Citation grounding"),
                       ("output_validation", "Output shape validation"),
                       ("uncertainty_communication",
                        "Uncertainty communication")):
        if isinstance(generation.get(key), dict):
            verdicts.append({"check": key, "label": label,
                             "result": generation[key]})
    if generation.get("refusal"):
        verdicts.append({"check": "refusal", "label": "Refusal kind",
                         "result": {"kind": generation["refusal"]}})
    if feedback:
        verdicts.append({"check": "user_feedback", "label": "Your verdict",
                         "result": {"feedback": feedback}})
    ledger = {
        "subject": subject,
        "model": model,
        "routing": generation.get("routing"),
        "fallback": generation.get("fallback"),
        "usage": generation.get("usage"),
        "estimated_cost_usd": generation.get("estimated_cost_usd"),
        "duration_ms": generation.get("duration_ms"),
        "sources": sources,
        "source_counts": by_type,
        "memories_recalled": by_type.get("memory", 0),
        "tools": [{"name": str(t.get("name") or "tool"),
                   "status": str(t.get("status") or "done")}
                  for t in tool_calls if isinstance(t, dict)],
        "verdicts": verdicts,
        "claims": claims,
        "claim_summary": {
            status: sum(1 for c in claims if c["status"] == status)
            for status in ("supported", "weak", "unsupported")},
        "egress": egress or [],
        "abstention_decisions": decisions or [],
        "method_note": "Claim support is matched lexically ([n] markers, "
                       "cited URLs, title/excerpt token overlap). "
                       "'Unsupported' means no recorded source backs the "
                       "claim — not that the claim is false.",
    }
    ledger["integrity_sha256"] = bundle_hash(ledger)
    return ledger


def bundle_hash(ledger: dict) -> str:
    canonical = json.dumps(
        {k: v for k, v in ledger.items() if k != "integrity_sha256"},
        sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def audit_bundle_markdown(ledger: dict) -> str:
    s = ledger.get("subject") or {}
    lines = [
        "# Proof Ledger — audit bundle",
        "",
        f"- Subject: {s.get('kind', 'answer')} `{s.get('id', '')}`",
        f"- Model: {ledger.get('model') or 'unknown'}",
        f"- Integrity (SHA-256): `{ledger.get('integrity_sha256', '')}`",
        "",
        "## Sources",
    ]
    if ledger.get("sources"):
        for src in ledger["sources"]:
            loc = src.get("url") or src.get("file_id") or ""
            lines.append(f"- [{src['index'] + 1}] {src['title']} "
                         f"({src['source_type']}) {loc}".rstrip())
    else:
        lines.append("- None recorded.")
    lines += ["", "## Tools"]
    lines += [f"- {t['name']} — {t['status']}"
              for t in ledger.get("tools") or []] or ["- None recorded."]
    lines += ["", "## Checks and verdicts"]
    lines += [f"- {v['label']}: `{json.dumps(v['result'], default=str)[:300]}`"
              for v in ledger.get("verdicts") or []] or ["- None recorded."]
    summary = ledger.get("claim_summary") or {}
    lines += ["", f"## Claims ({summary.get('supported', 0)} supported, "
                  f"{summary.get('weak', 0)} weak, "
                  f"{summary.get('unsupported', 0)} unsupported)", ""]
    for claim in ledger.get("claims") or []:
        refs = ", ".join(f"[{x['citation_index'] + 1}]"
                         for x in claim["support"])
        lines.append(f"- ({claim['status']}) {claim['claim']}"
                     + (f" — {refs}" if refs else ""))
    lines += ["", "## Data egress"]
    lines += [
        f"- {e['destination_label']} ({e['locality']}): "
        f"{', '.join(e.get('categories') or {}) or 'no categories'}; "
        f"~{e.get('bytes_approx', 0)} bytes"
        for e in ledger.get("egress") or []] or ["- None recorded."]
    lines += ["", f"_{ledger.get('method_note', '')}_", ""]
    return "\n".join(lines)


# ------------------------------------------------- self-improvement loop

def score_eval_cases(cases: list[dict], threshold: float) -> dict:
    """Pinned-eval scoring for a threshold: a case passes when the
    gate's act/abstain choice at this threshold matches the judged
    outcome (acted+correct or abstained+incorrect-action-avoided).
    Cases: {confidence, outcome} where outcome judges the *action*."""
    if not cases:
        return {"cases": 0, "passed": 0, "score": None}
    passed = 0
    for case in cases:
        acted = float(case.get("confidence") or 0.0) >= threshold
        action_right = case.get("outcome") == "correct"
        if acted == action_right:
            passed += 1
    return {"cases": len(cases), "passed": passed,
            "score": round(passed / len(cases), 4)}


def evaluate_text_proposal(change: dict, cases: list[dict]) -> dict:
    def check(text: str) -> dict:
        passed = failed = 0
        for case in cases or []:
            if not isinstance(case, dict):
                continue
            inc, exc = case.get("must_include"), case.get("must_exclude")
            if inc:
                passed, failed = passed + (inc.lower() in text.lower()), \
                    failed + (inc.lower() not in text.lower())
            if exc:
                passed, failed = passed + (exc.lower() not in text.lower()), \
                    failed + (exc.lower() in text.lower())
        return {"passed": passed, "failed": failed}
    before = check(str(change.get("from") or ""))
    after = check(str(change.get("to") or ""))
    passes = bool(cases) and after["failed"] == 0 and after["passed"] > 0 \
        and after["passed"] > before["passed"]
    return {"before": before, "after": after, "passes": passes,
            "note": "Pinned eval = must_include/must_exclude checks; the "
                    "new text must pass all and beat the old text."}


def evaluate_proposal(change: dict, cases: list[dict]) -> dict:
    if change.get("key") in IMPROVABLE_TEXT_KEYS:
        return evaluate_text_proposal(change, cases)
    before = score_eval_cases(cases, float(change.get("from") or 0.0))
    after = score_eval_cases(cases, float(change.get("to") or 0.0))
    passes = bool(cases) and after["score"] is not None \
        and before["score"] is not None and after["score"] > before["score"]
    return {"before": before, "after": after, "passes": passes,
            "note": "Pinned eval = the mined, judged decisions; the new "
                    "threshold must beat the old one on exactly those."}


def mine_proposals(decisions: list[dict],
                   current: dict[str, float]) -> list[dict]:
    """Trace mining over judged abstention decisions. A gate whose
    acted decisions were judged incorrect at least 3 times earns a
    proposal to raise its threshold just above the highest-confidence
    incorrect action (capped), pinned-evaluated on all judged cases
    for that gate. No judged traces → no proposals, honestly."""
    proposals = []
    for gate, key in _GATE_STATE_KEY.items():
        judged = [d for d in decisions if d.get("gate") == gate
                  and d.get("outcome") in OUTCOMES]
        wrong_actions = [d for d in judged if d.get("acted")
                         and d["outcome"] == "incorrect"]
        if len(wrong_actions) < 3:
            continue
        lo, hi = IMPROVABLE_KEYS[key]
        current_thr = current.get(key, DEFAULT_THRESHOLDS[gate])
        proposed = min(hi, round(
            max(float(d["confidence"]) for d in wrong_actions) + 0.01, 4))
        if proposed <= current_thr:
            continue
        cases = [{"confidence": float(d["confidence"]),
                  "outcome": ("correct" if (d.get("acted")
                                             and d["outcome"] == "correct")
                              or (not d.get("acted")
                                  and d["outcome"] == "incorrect")
                              else "incorrect")}
                 for d in judged]
        change = {"key": key, "from": current_thr, "to": proposed}
        proposals.append({
            "title": f"Raise the {gate.replace('_', ' ')} threshold "
                     f"{current_thr:.2f} → {proposed:.2f}",
            "source": "trace_mining", "change": change,
            "eval_cases": cases,
            "eval_result": evaluate_proposal(change, cases),
            "evidence": {"judged": len(judged),
                         "incorrect_actions": len(wrong_actions)},
        })
    return proposals


def proposal_out(row: ImprovementProposal) -> dict[str, Any]:
    return {
        "id": row.id, "title": row.title, "source": row.source,
        "change": _loads(row.change_json, {}),
        "eval_cases": _loads(row.eval_cases_json, []),
        "eval_result": _loads(row.eval_result_json, {}),
        "status": row.status,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


# ------------------------------------------- best-effort recording helpers

async def record_turn_ledgers(*, user_id: str, message_id: str,  # noqa: PLR0913 — one ledger record contract; splitting scatters it
                              chat_id: str, provider_id: str,
                              model_id: str, categories: dict,
                              rag_decision: dict | None = None,
                              redactions: list | None = None) -> None:
    """Post-commit chat-turn recording (egress + RAG abstention).
    Opens its own session; swallows every failure — a ledger must
    never break a completed reply."""
    try:
        from .database import AsyncSessionLocal  # noqa: PLC0415 — lazy: avoid import cycle at module load

        dest = classify_provider(provider_id)
        async with AsyncSessionLocal() as db:
            await record_egress(
                db, user_id=user_id, run_kind="chat", run_ref=message_id,
                destination_kind="provider",
                destination_label=f"{dest['label']} ({model_id})",
                host=dest["host"], locality=dest["locality"],
                categories=categories, redactions=redactions, commit=False)
            if rag_decision is not None:
                await record_decision(
                    db, user_id=user_id, decision=rag_decision,
                    subject_ref=message_id,
                    detail={"chat_id": chat_id}, commit=False)
            await db.commit()
    except Exception:  # noqa: BLE001
        logger.debug("record_turn_ledgers failed", exc_info=True)


async def record_agent_run_egress(*, user_id: str, run_id: str,
                                  model_id: str, task_chars: int,
                                  tool_names: list[str] | None = None) -> None:
    """P8-BIG-1: egress beyond chat turns — one record per agent /
    delegated run. Categories carry sizes and tool names only, never
    task content. Best-effort like ``record_turn_ledgers``."""
    try:
        from .database import AsyncSessionLocal  # noqa: PLC0415

        provider_id = (model_id or "").split("/", 1)[0] if "/" in (model_id or "") else ""
        dest = classify_provider(provider_id)
        categories = {
            "task": {"bytes_approx": max(0, int(task_chars or 0))},
            "tools": {"names": sorted(tool_names or [])[:32]},
        }
        async with AsyncSessionLocal() as db:
            await record_egress(
                db, user_id=user_id, run_kind="agent", run_ref=run_id,
                destination_kind="provider",
                destination_label=f"{dest['label']} ({model_id})",
                host=dest["host"], locality=dest["locality"],
                categories=categories)
    except Exception:  # noqa: BLE001
        logger.debug("record_agent_run_egress failed", exc_info=True)
