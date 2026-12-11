"""
research/pipeline_upgrade.py — Phase 3 P3-8: research pipeline upgrade.

Idea-level adaptations (no code copied or vendored) from:
- assafelovic/gpt-researcher (Apache-2.0): planner -> sub-questions ->
  parallel execution agents -> publisher; relevance-based context
  filtering (BM25); per-run cost ledger; recursive deep research.
- unclecode/crawl4ai (Apache-2.0): schema-based extraction
  (CSS/XPath/regex -> typed JSON) as a crawl output mode; deep-crawl
  resume state.
- punkpeye/awesome-mcp-servers (MIT, pointer list): research-source
  plugin shape; verified-claims confidence scoring. No MCP server is
  vendored or called here — the federated scholar integration is a
  follow-up (needs its own survey + a live service).

Everything here is stdlib-only plus Sangam's existing token counting
(``context_manager.count_tokens``). All functions are pure except the
in-memory plugin registry, so tests run with fakes and no network.
"""

from __future__ import annotations

import math
import re
from html.parser import HTMLParser

from backend.context_manager import _get_encoding_for_model, count_tokens

# ------------------------------------------------------------------- BM25

_BM25_STOPWORDS = {
    "the",
    "a",
    "an",
    "and",
    "or",
    "of",
    "to",
    "in",
    "on",
    "for",
    "with",
    "is",
    "are",
    "was",
    "were",
    "what",
    "how",
    "why",
    "when",
    "which",
    "this",
    "that",
    "from",
    "by",
    "about",
    "into",
    "over",
    "under",
}

# BM25 constants (Robertson & Zaragoza defaults, recorded not tuned).
_BM25_K1 = 1.5
_BM25_B = 0.75


def _bm25_tokens(text: str) -> list[str]:
    return [
        w
        for w in re.findall(r"[a-z0-9]+", (text or "").lower())
        if w not in _BM25_STOPWORDS and len(w) > 2
    ]


def bm25_scores(query: str, passages: list[dict], text_key: str = "text") -> list[float]:
    """BM25 score of each passage against the query, 0.0 when the
    passage shares no query term. Classic BM25 (k1=1.5, b=0.75) over
    the passage corpus itself, so no external index or embedding is
    needed. ``passages`` are dicts; the scored text is
    ``passage[text_key]`` (falls back to ``snippet`` when empty)."""
    query_terms = _bm25_tokens(query)
    docs = [_bm25_tokens(p.get(text_key) or p.get("snippet") or "") for p in passages]
    if not query_terms or not docs:
        return [0.0] * len(passages)
    n_docs = len(docs)
    doc_freq: dict[str, int] = {}
    for doc in docs:
        for term in set(doc):
            doc_freq[term] = doc_freq.get(term, 0) + 1
    avg_len = sum(len(d) for d in docs) / n_docs or 1.0
    scores: list[float] = []
    for doc in docs:
        length = len(doc) or 1
        score = 0.0
        for term in query_terms:
            freq = doc.count(term)
            if not freq:
                continue
            df = doc_freq.get(term, 0)
            idf = math.log(1 + (n_docs - df + 0.5) / (df + 0.5))
            score += (
                idf
                * (freq * (_BM25_K1 + 1))
                / (freq + _BM25_K1 * (1 - _BM25_B + _BM25_B * length / avg_len))
            )
        scores.append(round(score, 4))
    return scores


def bm25_filter(passages: list[dict], query: str, text_key: str = "text") -> dict:
    """Relevance-based context filter (the gpt-researcher filter step,
    BM25 variant, rebuilt here).

    Keeps passages with a BM25 score > 0, relevance-ordered (highest
    first). When NO passage scores > 0 there is no relevance signal
    to act on, so everything is kept — dropping the run's whole
    evidence set because the question shares no keyword with it
    would be worse than unfiltered (this is what keeps the existing
    thin/rich research fixtures green). Returns
    ``{"kept", "dropped", "kept_scores", "dropped_ids",
    "no_signal"}``; ``kept``/``dropped`` are the passage dicts.
    The kept set is a strict, relevance-ordered subset whenever a
    signal exists and at least one passage is irrelevant."""
    scores = bm25_scores(query, passages, text_key=text_key)
    scored = sorted(zip(passages, scores, strict=True), key=lambda pair: pair[1], reverse=True)
    kept = [p for p, s in scored if s > 0]
    dropped = [p for p, s in scored if s <= 0]
    no_signal = not kept
    if no_signal:
        kept, dropped = list(passages), []
    return {
        "kept": kept,
        "dropped": dropped,
        "kept_scores": [s for _, s in scored if s > 0] or [s for _, s in scored],
        "dropped_ids": [p.get("source_id") or p.get("id") for p in dropped],
        "no_signal": no_signal,
        "total": len(passages),
    }


# --------------------------------------------------------- cost ledger (P3-49)

# D-P49-5: the P3-8 list-price table (PRICE_PER_MILLION) is GONE —
# it priced paid models from hardcoded list prices, i.e. it
# invented a $ nobody reported. The ledger now records ONLY what
# a provider reports: ``provider_cost_usd`` (and provider-reported
# token counts) when the caller has them, otherwise ``cost_usd``
# is None with ``cost_basis="unknown"`` and the note says no price
# was claimed. Tokens with no provider report are counted locally
# (existing counter) and labelled as counted, never as metered.
# The P3-26 chat path already draws the same line
# (provider_cost_usd vs estimated_cost_usd, "unknown prices stay
# unknown"); the research ledger follows it. No "estimated" path
# is built here: no research-path seam currently surfaces model
# prices, so an estimate would be a second invented number —
# a future batch may add ``cost_basis="estimated"`` when it wires
# the P3-26 price source in (deliberately left, see the batch file).


def count_text_tokens(text: str) -> int:
    """Sangam's existing token counting: ``context_manager.
    count_tokens`` (tiktoken cl100k, chars/4 fallback inside it).
    Imported lazily so this module stays importable without the
    provider stack; falls back to chars/4 when unavailable."""
    if not text:
        return 0
    try:
        return count_tokens(text, _get_encoding_for_model("gpt-4o"))
    except Exception:  # noqa: BLE001 — chars/4 estimate, as documented
        return max(1, len(text) // 4)


def record_cost(  # noqa: PLR0913 — provider-reported inputs are keyword-only additions on the (prompt, completion, model) seam
    prompt_text: str,
    completion_text: str,
    model: str | None = None,
    *,
    provider_cost_usd: float | None = None,
    provider_prompt_tokens: int | None = None,
    provider_completion_tokens: int | None = None,
) -> dict:
    """Per-run cost ledger entry (D-P49-5).

    ``model`` is the id of the model that actually did model work
    (the LLM planner's model, when one ran), else None — a run
    whose pipeline is fully deterministic records no model, never
    the placeholder ``"mock"``. Token counts are the provider's
    when given, else locally counted. ``cost_usd`` is the
    provider-reported figure when given (``cost_basis="reported"``);
    otherwise None (``cost_basis="unknown"``) — the ledger never
    invents a price."""
    if provider_prompt_tokens is not None:
        prompt_tokens = max(0, int(provider_prompt_tokens))
    else:
        prompt_tokens = count_text_tokens(prompt_text or "")
    if provider_completion_tokens is not None:
        completion_tokens = max(0, int(provider_completion_tokens))
    else:
        completion_tokens = count_text_tokens(completion_text or "")
    if provider_cost_usd is not None:
        cost = round(float(provider_cost_usd), 6)
        basis = "reported"
        note = "Cost as reported by the provider."
    else:
        # P3-76 (#64): estimated path — only when a real price source
        # answers for this model (LiteLLM bundled table via
        # providers.pricing). Labelled estimated, never reported;
        # unknown price stays unknown.
        cost = None
        basis = "unknown"
        note = "Tokens counted locally; no price claimed."
        if model:
            try:
                from backend.providers.pricing import model_prices  # noqa: PLC0415 — lazy: pricing pulls the provider stack

                litellm_id = model.split("::", 1)[-1]
                prices = model_prices(litellm_id)
            except Exception:  # noqa: BLE001 — pricing best-effort
                prices = None
            if prices is not None:
                in_price, out_price = prices
                cost = round(in_price * prompt_tokens + out_price * completion_tokens, 6)
                basis = "estimated"
                note = ("Estimated from the model's published per-token "
                        "prices and locally counted tokens; the provider "
                        "did not report a cost.")
    return {
        "model": model,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": prompt_tokens + completion_tokens,
        "cost_usd": cost,
        "cost_basis": basis,
        "tokens_basis": (
            "provider-reported" if provider_prompt_tokens is not None else "counted"
        ),
        "note": note,
    }


def format_cost_line(cost: dict) -> str:
    """One-line cost rendering for the report. An unknown cost
    renders as "cost not reported by the provider" — never $0.00,
    which would claim a free run nobody verified."""
    if not cost:
        return ""
    model = cost.get("model") or "no model (deterministic pipeline)"
    amount = (
        f"${cost['cost_usd']:.4f}"
        if cost.get("cost_usd") is not None
        else "cost not reported by the provider"
    )
    return (
        f"Cost: {cost.get('total_tokens', 0):,} tokens "
        f"({cost.get('prompt_tokens', 0):,} in / "
        f"{cost.get('completion_tokens', 0):,} out, model "
        f"{model}) — {amount}. {cost.get('note', '')}"
    )


# --------------------------------------------------------- claim confidence


def score_claim_confidence(
    claim: dict, learnings: list[dict], support_assessments: list[dict] | None = None
) -> dict:
    """Verified-claims confidence scoring (the #68 LastSearch-style
    idea, Sangam-native): a claim's confidence comes from how many
    cited sources AGREE with it and how credible they are — never
    from the model's assertiveness.

    Agreeing sources are the cited ids that ``assess_claim_support``
    (or the supplied assessments) marks supported. Bands: 0 agreeing
    -> low, 1 -> low, 2 -> medium, 3+ -> high. A sole low-credibility
    source caps at low whatever the count says; an authoritative
    source lifts the numeric score but never the band on its own.
    Returns {score 0..1, band, agreeing, cited, reason}."""
    from backend.research.deep_research import assess_claim_support  # noqa: PLC0415 — lazy: deep_research imports this module

    citations = list((claim or {}).get("citations") or [])
    assessments = support_assessments
    if assessments is None:
        assessments = assess_claim_support([claim], learnings)
    supported = set()
    for item in assessments or []:
        # Match by text AND citations: two claims can share wording
        # while citing different sources, and each must be scored
        # against its own citations.
        if item.get("text") == claim.get("text") and set(item.get("citations") or []) == set(
            citations
        ):
            supported = set(item.get("citations") or []) - set(
                item.get("unsupported_citations") or []
            )
            break
    else:
        # No matching assessment (e.g. a caller passed another
        # claim's list): score this claim fresh, never from a
        # stranger's citations.
        fresh = assess_claim_support([claim], learnings)
        if fresh:
            supported = set(fresh[0].get("citations") or []) - set(
                fresh[0].get("unsupported_citations") or []
            )
    by_id = {item.get("source_id"): item for item in (learnings or [])}
    agreeing = [c for c in citations if c in supported]
    authoritative = sum(
        1 for c in agreeing if (by_id.get(c) or {}).get("credibility_level") == "authoritative"
    )
    low_only = (
        len(agreeing) == 1 and (by_id.get(agreeing[0]) or {}).get("credibility_level") == "low"
    )
    if len(agreeing) >= 3:
        band = "high"
    elif len(agreeing) == 2:
        band = "medium"
    else:
        band = "low"
    if low_only:
        band = "low"
    score = round(
        min(1.0, 0.15 + 0.25 * len(agreeing) + 0.1 * authoritative - (0.2 if low_only else 0.0)), 3
    )
    return {
        "text": claim.get("text", ""),
        "citations": citations,
        "agreeing_sources": agreeing,
        "agreeing_count": len(agreeing),
        "score": score,
        "band": band,
        "reason": (
            f"{len(agreeing)} of {len(citations)} cited source(s) agree"
            + ("; sole source is low-credibility" if low_only else "")
            + (f"; {authoritative} authoritative" if authoritative else "")
            + "."
        ),
    }


# ------------------------------------------------------- schema extraction


class _ElementCollector(HTMLParser):
    """Collects (tag, attrs, text) for every element with text."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.elements: list[dict] = []
        self._stack: list[dict] = []

    def handle_starttag(self, tag: str, attrs: list) -> None:
        self._stack.append({"tag": tag.lower(), "attrs": dict(attrs), "text": ""})

    def handle_endtag(self, tag: str) -> None:
        if not self._stack:
            return
        element = self._stack.pop()
        if element["tag"] == tag.lower() and element["text"].strip():
            self.elements.append(element)
        if self._stack:
            self._stack[-1]["text"] += " " + element["text"]

    def handle_data(self, data: str) -> None:
        if self._stack:
            self._stack[-1]["text"] += data


def _css_match(element: dict, selector: str) -> bool:
    """CSS subset: ``tag``, ``.class``, ``#id``, ``tag.class``."""
    selector = (selector or "").strip()
    if not selector:
        return False
    tag = None
    cls = None
    ident = None
    rest = selector
    if "#" in rest:
        rest, ident = rest.split("#", 1)
    if "." in rest:
        rest, cls = rest.split(".", 1)
    if rest:
        tag = rest
    if tag and element["tag"] != tag:
        return False
    if ident and element["attrs"].get("id") != ident:
        return False
    return not (cls and cls not in (element["attrs"].get("class") or "").split())


_XPATH_RE = re.compile(
    r"^//([a-zA-Z][a-zA-Z0-9]*)"
    r"(?:\[@([a-zA-Z][a-zA-Z0-9_-]*)='([^']*)'\])?"
    r"(?:/(text\(\))?)?$"
)


def _xpath_match(element: dict, xpath: str) -> tuple[bool, str]:
    """XPath subset: ``//tag``, ``//tag[@attr='value']``, either with
    a trailing ``/text()``. Returns (matched, value)."""
    match = _XPATH_RE.match((xpath or "").strip())
    if not match:
        return False, ""
    tag, attr, value, _text = match.groups()
    if element["tag"] != tag:
        return False, ""
    if attr and str(element["attrs"].get(attr, "")) != value:
        return False, ""
    return True, element["text"].strip()


def _coerce(value: str | None, field_type: str):
    """Typed coercion for extracted values; unparseable values stay
    strings (never raise on a page's odd value)."""
    if value is None:
        return None
    text = str(value).strip()
    coerced: object = text
    if field_type == "int":
        try:
            coerced = int(re.sub(r"[^\d\-]", "", text))
        except ValueError:
            coerced = text
    elif field_type == "float":
        try:
            coerced = float(re.sub(r"[^\d.\-]", "", text))
        except ValueError:
            coerced = text
    elif field_type == "bool":
        coerced = text.lower() in ("true", "yes", "1", "on")
    return coerced


def _field_values(field: dict, elements: list[dict], text: str) -> list | None:
    """Raw values for one schema field, or None when the mode is
    unknown or the regex does not compile. One mode per branch, so
    the caller stays small."""
    mode = (field.get("mode") or "css").lower()
    selector = field.get("selector") or ""
    if mode == "regex":
        try:
            pattern = re.compile(selector)
        except re.error:
            return None
        values: list = []
        for match in pattern.finditer(text):
            groups = match.groupdict()
            values.append(groups.get("value", match.group(0)) if groups else match.group(0))
        return values
    attr = field.get("attr")
    if mode == "xpath":
        return [
            element["attrs"].get(attr) if attr else element["text"].strip()
            for element in elements
            if _xpath_match(element, selector)[0]
        ]
    if mode == "css":
        return [
            element["attrs"].get(attr) if attr else element["text"].strip()
            for element in elements
            if _css_match(element, selector)
        ]
    return None


def extract_schema(source: str, schema: dict) -> dict:
    """Schema-based extraction (the crawl4ai extraction idea,
    Sangam-native, stdlib-only): CSS/XPath/regex selectors over a
    page's HTML (or plain text for regex fields) into typed JSON.

    Schema shape: ``{"fields": [{"name", "selector", "type",
    "mode": "css"|"xpath"|"regex", "attr": <attr name, css/xpath
    only>, "all": <bool, collect every match as a list>}, ...]}``.
    Unknown modes and missing fields yield ``None`` (or ``[]`` with
    ``all``) — extraction never raises on a page that does not
    match the schema."""
    fields = (schema or {}).get("fields") or []
    text = source or ""
    elements: list[dict] = []
    if any((f.get("mode") or "css") in ("css", "xpath") for f in fields):
        collector = _ElementCollector()
        try:
            collector.feed(text)
        except Exception:  # noqa: BLE001 — malformed HTML degrades
            collector = _ElementCollector()
        elements = collector.elements
    result: dict = {}
    for field in fields:
        name = field.get("name")
        if not name:
            continue
        field_type = (field.get("type") or "str").lower()
        collect_all = bool(field.get("all"))
        values = _field_values(field, elements, text)
        if values is None:
            result[name] = [] if collect_all else None
        elif field_type == "list" or collect_all:
            result[name] = [_coerce(v, "str") for v in values]
        elif values:
            result[name] = _coerce(values[0], field_type)
        else:
            result[name] = None
    return result


# ------------------------------------------------- planner / publisher


def parse_planner_reply(reply: str | None, question: str, breadth: int) -> list[str]:
    """Strict parse of a planner LLM reply: numbered / bulleted /
    bare lines, each a sub-question. Lines that are not questions
    (headings, preamble, empty) are dropped; the original question
    is always first. Returns [] when nothing parses, so the caller
    falls back to the template planner instead of inventing
    questions."""
    if not reply:
        return []
    found: list[str] = []
    for raw in reply.splitlines():
        line = raw.strip()
        line = re.sub(r"^(\d+[.)]|[-*•])\s*", "", line)
        if not line or len(line) < 8 or len(line) > 300:
            continue
        lowered = line.lower()
        if lowered.startswith(
            ("here are", "sub-question", "research question", "plan:", "questions:")
        ):
            continue
        if "?" not in line:
            # A sub-question must be a question. A declarative line
            # ("Smoke test reply. No questions here.") is not one —
            # without this the planner would invent questions from a
            # canned or preamble reply instead of falling back.
            continue
        if line not in found:
            found.append(line)
    if not found:
        return []
    plan = [question] + [q for q in found if q != question]
    return plan[: max(1, min(breadth, 8))]


def build_llm_planner(db, user_id: str):
    """The route's planner_fn: asks the configured model (via the
    existing ``extract_llm.complete_text_with_recipient`` seam) for
    sub-questions. Any failure — no model configured, provider
    error, unparseable reply — raises nothing: it returns [] and
    the caller falls back to the template planner. The planner
    never invents questions from a bad reply.

    D-P49-5: the model id that actually planned is stashed on the
    returned function as ``.model_id`` (None when no model ran),
    so the cost ledger can name the model that did the work
    instead of recording the placeholder "mock". The seam is still
    ``complete_text`` underneath (``complete_text_with_recipient``
    delegates to it), so a test double patching ``complete_text``
    keeps working — the model id then resolves via
    ``default_model_id`` as in unpatched use."""

    async def _planner(question: str, breadth: int) -> list[str]:
        try:
            from backend.memory import extract_llm  # noqa: PLC0415 — lazy: avoids importing the memory stack at module load

            # complete_text_with_recipient takes no max_tokens
            # (it delegates to complete_text with its own budget);
            # passing one would TypeError and silently fall back.
            reply, model_id = await extract_llm.complete_text_with_recipient(
                db,
                [
                    {
                        "role": "user",
                        "content": (
                            "Break this research question into "
                            f"{breadth} focused sub-questions, one per line, "
                            "numbered, no preamble:\n\n" + question
                        ),
                    }
                ],
                user_id=user_id,
            )
            _planner.model_id = model_id
            # P3-76 (#64): planner usage through the live call — counted
            # locally from the actual prompt/reply (the seam reports no
            # provider usage, so none is claimed as reported).
            _planner.usage = {
                "prompt_tokens": count_text_tokens(question),
                "completion_tokens": count_text_tokens(reply or ""),
                "tokens_basis": "counted",
            }
        except Exception:  # noqa: BLE001 — planner failure = template fallback
            return []
        return parse_planner_reply(reply, question, breadth)

    _planner.model_id = None
    _planner.usage = None
    return _planner


def publish_sections(question: str, per_question: list[dict], learnings: list[dict]) -> list[dict]:
    """Publisher merge (the gpt-researcher publisher step, rebuilt
    on Sangam's synthesis): one section per sub-question, each
    carrying its summary (keyword-recombined from its sources'
    learnings, never copied sentences) and its source ids, so the
    final report tracks every section back to its sources."""
    from backend.research.deep_research import _keywords, synthesize_learnings  # noqa: PLC0415 — lazy: deep_research imports this module

    by_id = {item.get("source_id"): item for item in learnings}
    sections: list[dict] = []
    for entry in per_question:
        sub = entry.get("question", "")
        ids = [s for s in (entry.get("source_ids") or []) if s in by_id]
        items = [by_id[s] for s in ids]
        synthesis = synthesize_learnings(items) if items else []
        summary = (
            "; ".join(p["text"] for p in synthesis)
            if synthesis
            else "No retrieved sources for this sub-question."
        )
        keywords = _keywords(" ".join((item.get("text") or "") for item in items), limit=6)
        sections.append(
            {
                "question": sub,
                "summary": summary,
                "source_ids": ids,
                "keywords": keywords,
            }
        )
    return sections


# ------------------------------------------------------- deep-tree helpers

HARD_MAX_DEPTH = 3
HARD_MAX_BREADTH = 5
DEFAULT_DEEP_DEPTH = 2
DEFAULT_DEEP_BREADTH = 3
# D-P49-6: hard TOTAL node cap for the deep tree. Depth/breadth
# caps alone still allow 8 roots x (1 + 5 + 25) = 248 searches;
# the tree stops expanding at 40 nodes no matter what the
# follow-ups return.
HARD_MAX_DEEP_NODES = 40


def clamp_deep_caps(depth: int, breadth: int) -> tuple[int, int]:
    """Server-side hard caps for deep research: depth 1..3, breadth
    1..5. A request for more is clamped, never honoured."""
    return (
        min(max(1, int(depth or 1)), HARD_MAX_DEPTH),
        min(max(1, int(breadth or 1)), HARD_MAX_BREADTH),
    )


# --------------------------------------------------- research-source plugins

PLUGIN_KINDS = ("mcp_server", "web", "local")
PLUGIN_STATUSES = ("verified", "unverified", "planned")


def validate_research_source_plugin(plugin: dict) -> dict:
    """Validate the research-source plugin shape. Required: id,
    name, kind (mcp_server/web/local), description, status
    (verified/unverified/planned). Raises ValueError on a bad shape
    — a plugin that cannot describe itself is not registered."""
    if not isinstance(plugin, dict):
        raise TypeError("plugin must be an object")
    plugin_id = str(plugin.get("id") or "").strip()
    if not plugin_id or not re.fullmatch(r"[a-z0-9][a-z0-9\-_]*", plugin_id):
        raise ValueError("plugin id must be a lowercase slug")
    if not str(plugin.get("name") or "").strip():
        raise ValueError("plugin name is required")
    if plugin.get("kind") not in PLUGIN_KINDS:
        raise ValueError(f"plugin kind must be one of {PLUGIN_KINDS}")
    if not str(plugin.get("description") or "").strip():
        raise ValueError("plugin description is required")
    if plugin.get("status") not in PLUGIN_STATUSES:
        raise ValueError(f"plugin status must be one of {PLUGIN_STATUSES}")
    return {
        "id": plugin_id,
        "name": str(plugin["name"]).strip(),
        "kind": plugin["kind"],
        "description": str(plugin["description"]).strip(),
        "status": plugin["status"],
        "source": str(plugin.get("source") or "").strip() or None,
        "note": str(plugin.get("note") or "").strip() or None,
    }


# Seeded registry: Sangam's own web search is the only verified
# source. The two #68 pointers are registered as ``planned`` —
# the federated scholar integration is a follow-up (own survey +
# live service), recorded here, not built.
_SEED_PLUGINS = [
    {
        "id": "sangam-web-search",
        "kind": "web",
        "name": "Sangam web search",
        "description": "Sangam's own web-search providers (DuckDuckGo / "
        "Brave / Tavily) feeding the research pipeline.",
        "status": "verified",
        "source": "builtin",
    },
    {
        "id": "scholar-federated",
        "kind": "mcp_server",
        "name": "Federated scholar search",
        "description": "Federated academic search (OpenAlex, Semantic "
        "Scholar, arXiv, PubMed) via an MCP server "
        "(Liyux3/scholar-mcp pointer from #68).",
        "status": "planned",
        "source": "punkpeye/awesome-mcp-servers",
        "note": "Follow-up: needs its own survey + a live MCP service.",
    },
    {
        "id": "verified-claims",
        "kind": "mcp_server",
        "name": "Verified claims",
        "description": "Verified web research with cited claims, "
        "confidence scores and citation-health checks "
        "(LastSearch-HQ/lastsearch pointer from #68).",
        "status": "planned",
        "source": "punkpeye/awesome-mcp-servers",
        "note": "Follow-up: needs its own survey + a live service.",
    },
]

_REGISTRY: dict[str, dict] = {}


def _seed_registry() -> None:
    if not _REGISTRY:
        for plugin in _SEED_PLUGINS:
            _REGISTRY[plugin["id"]] = validate_research_source_plugin(plugin)


def register_research_source_plugin(plugin: dict) -> dict:
    """Register (or replace) a research-source plugin after shape
    validation. Returns the stored shape."""
    _seed_registry()
    validated = validate_research_source_plugin(plugin)
    _REGISTRY[validated["id"]] = validated
    return validated


def list_research_source_plugins() -> list[dict]:
    """Registered research-source plugins, seed order first."""
    _seed_registry()
    seed_ids = {p["id"] for p in _SEED_PLUGINS}
    return [dict(_REGISTRY[p["id"]]) for p in _SEED_PLUGINS if p["id"] in _REGISTRY] + [
        dict(value) for key, value in _REGISTRY.items() if key not in seed_ids
    ]


def reset_plugin_registry_for_testing() -> None:
    """Test-only: drop the registry back to the seed set."""
    _REGISTRY.clear()
    _seed_registry()
