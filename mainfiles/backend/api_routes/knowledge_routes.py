"""
api_routes/knowledge_routes.py — knowledge graph API (Phase 3),
plus Wave-2 deep-knowledge: corrective RAG + deep crawl.

Corrective RAG (on GET /knowledge/retrieve): after hybrid retrieval,
the top score is graded against a threshold (deterministic grade
by default; an LLM grade is available behind the ``llm_grade`` flag
and never fakes a score when no model is configured). On weak
evidence the query is rewritten (stopword-stripped) and retrieval
retries; only when still weak AND ``web_fallback`` is set does the
endpoint fall back to web search. The response always shows
``grade`` + ``fallback_used`` and each citation carries its grade,
so a weak answer is visible, not silent.

P38-AUTO-AGENT: grounded-answer and the LLM grade were single-call
spend paths with no idempotency key and no global budget
reservation; both now reserve worst case before claiming (a weak-
evidence abstention and a budget refusal burn no intent; the grade
degrades to the deterministic grade instead of breaking retrieval).
Extract-save claims the intent so concurrent saves of one page
store one file. Answers are secret-scrubbed before return/storage.
"""
import asyncio
import json
import time
from datetime import UTC, datetime
from itertools import zip_longest
from typing import Literal

from fastapi import Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import ConfigDict, Field
from sqlalchemy import case, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend import graph_enrichers
from backend.crawl_job import (
    clear_crawl_resume_state,
    load_crawl_resume_state,
    save_crawl_resume_state,
)
from backend.graph_enrichers import EnricherError
from backend.kb_sync import (  # noqa: F401 — top-level on purpose: importing
    # this module registers WatchedFolder/WatchedFile with
    # Base.metadata, so init_db's create_all creates the tables on
    # every startup (same pattern as the crawl_job import above).
    WatchedFile,
    WatchedFolder,
    WatchedFolderError,
    _new_id as _kb_new_id,
    check_stale,
    delete_watched_folder_files,
    parse_github_repo,
    resolve_allowed_path,
    set_source_token,
    sync_watched_folder,
    validate_remote_branch,
    validate_remote_path,
    validate_poll_interval,
    validate_source_kind,
    watched_folder_out,
)
from backend.memory.graph import query_as_of, relation_out
from ..auth import get_current_user
from ..code_graph import ensure_fresh_graph
from ..crawl_job import (  # noqa: F401 — top-level on purpose: importing
    # this module registers CrawlJob/CrawlPage with Base.metadata, so
    # init_db's create_all creates the crawl tables on every startup.
    # The import used to live inside the two crawl endpoints only, so
    # a fresh database never got the tables and the first crawl failed
    # with "no such table" (stale-pointers split, SG-0094/SG-0147,
    # 2026-12-04).
    DEFAULT_MAX_DEPTH,
    DEFAULT_MAX_PAGES,
    CrawlJob,
    CrawlPage,
    browser_fetcher,
    clear_crawl_cancel,
    crawl_job_out,
    crawl_page_out,
    fetch_page_http,
    is_crawl_cancelled,
    release_crawl,
    request_crawl_cancel,
    run_crawl,
    try_claim_crawl,
)
from ..database import get_db
from ..knowledge_graph import build_knowledge_graph
from ..memory import list_memories
from ..models import Chat, UploadedFile as UserFile
from .common import (
    account_allows_web_search,
    chat_text_matches,
    file_match_snippets,
    file_text_matches,
    first_matching_messages,
    match_snippet,
    refuse_unknown_body,
    router,
    search_terms,
    visible_chat_scope,
)
from ..run_guardrails import clean_client_idempotency_key
from ..single_call_once import (
    KeyedIn,
    PreEffectRefusal,
    run_single_call_once,
)
from .memory_access import require_visible_memory, visible_memory_filters


def _bool_or_422(payload: dict, key: str, plain: str) -> bool:
    """RAA seam (judge defer, RAA-E pattern): only a real
    true/false counts — bool("false") is True, so a wrong shape
    approved a crawl, bypassed the local-address guard, saved a
    page, or switched a watched folder back on. Omitted means
    no; anything else refuses plainly before any effect."""
    value = (payload or {}).get(key, False)
    if not isinstance(value, bool):
        raise HTTPException(status_code=422, detail=plain)
    return value


def _refuse_unknown_keys(payload: dict, allowed: set,
                         plain: str) -> None:
    """RAI-E: an unknown/misspelt key was silently dropped —
    "save: false" still saved the page, "savee: true" fetched
    and saved nothing, "enabeld: false" left a watched folder
    on. Refuse plainly before any fetch or save."""
    if set(payload or {}) - allowed:
        raise HTTPException(status_code=422, detail=plain)


def _watched_name_or_422(payload: dict, *, required: bool) -> str:
    """RAC-E: a watched source name was stringified ("['Notes']")
    or silently cut to 200; a blank rename silently kept the old
    name. Plain refusal, nothing changed."""
    raw = (payload or {}).get("name")
    if raw is None:
        return ""
    if not isinstance(raw, str):
        raise HTTPException(
            status_code=422,
            detail="Write the name as plain text — that name was "
                   "not understood, so nothing was saved.")
    name = raw.strip()
    if len(name) > 200:
        raise HTTPException(
            status_code=422,
            detail="That name is too long — keep it to 200 "
                   "characters or fewer, so nothing was saved.")
    if required and not name:
        raise HTTPException(
            status_code=422,
            detail="Write a name first — the old name was kept.")
    return name


def _watched_token_or_422(payload: dict) -> str | None:
    """RAC-E: a list token was stored as the literal text
    "['secret']" — a different credential than the person gave."""
    raw = (payload or {}).get("token")
    if raw is None:
        return None
    if not isinstance(raw, str) or len(raw) > 500:
        raise HTTPException(
            status_code=422,
            detail="Paste the access token as plain text — it "
                   "was not understood, so nothing was saved.")
    return raw


async def _visible_memories(db: AsyncSession, user_id: str, limit: int, query: str = ""):
    scope = await visible_memory_filters(db, user_id)
    return await list_memories(limit=limit, text_query=query, **scope)


def label_match_score(label: str, query: str) -> int:
    """One search ranking (FIN-5, M-P19): match quality on the displayed
    label — exact match (3) > label starts with the query (2) > label
    contains the query (1) > match only in content, label does not contain
    the query (0). The same rule, with the same fixture, is implemented in
    ``mainfiles/frontend/js/shared/search.js`` (``searchMatchScore``) for
    the palette's merged list, so the backend and the merged UI rank by
    one rule. Case-insensitive; an empty query scores 0."""
    text = (label or "").strip().lower()
    needle = (query or "").strip().lower()
    if not needle:
        return 0
    if text == needle:
        return 3
    if text.startswith(needle):
        return 2
    if needle in text:
        return 1
    return 0


# ---------------------------------------------------------- corrective RAG

def grade_results(results: list[dict], threshold: float = 0.35,
                  query: str | None = None) -> tuple[str, float]:
    """Deterministic evidence grade: the top hybrid score against
    the threshold, PLUS (OPT-4, D-OPT4-5) a keyword-overlap floor
    when *query* is given. Empty results grade "weak" with score
    0.0 — absence of evidence is weak evidence, not an error.

    The floor: "strong" additionally requires the top-scored result
    to cover a strict majority (> 0.5) of the query's content terms
    (``hybrid_retrieval.query_term_coverage``). The hybrid score's
    keyword component is BM25 max-normalised per call, so any
    single-term match maxes it — without the floor, a query sharing
    one generic term with an unrelated document ("zebra-striped
    quantum widgets" vs teal widgets: only "widgets" matches) scores
    ~0.64 and grades "strong". With the floor it grades "weak"
    (coverage 0.25) while on-topic queries (coverage 1.0) still grade
    "strong". The floor changes only the grade label: ranking and
    returned results are untouched. When *query* is None (or has no
    content terms) the floor is skipped and the grade is by score
    alone, as before.
    """
    if not results:
        return "weak", 0.0
    top_result = max(results, key=lambda r: float(r.get("score") or 0.0))
    top = float(top_result.get("score") or 0.0)
    if top < threshold:
        return "weak", top
    if query is not None:
        from backend.hybrid_retrieval import GRADE_MIN_COVERAGE, query_term_coverage  # noqa: PLC0415 — function-level import (file convention)

        text = top_result.get("text") or (
            top_result.get("citation") or {}).get("excerpt") or ""
        if query_term_coverage(query, text) <= GRADE_MIN_COVERAGE:
            return "weak", top
    return "strong", top


def rewrite_query(query: str) -> str:
    """Deterministic query rewrite for the corrective retry:
    stopword-stripped content terms (the hybrid tokenizer's own
    stopword set). Falls back to the original query when nothing
    survives stripping. P25-EXTRACT-RAG: unexpanded terms — joining
    spaceless n-grams made the retry query soup."""
    from ..hybrid_retrieval import content_terms

    terms = content_terms(query)
    return " ".join(terms) if terms else query


async def llm_grade_evidence(
    db: AsyncSession, query: str, results: list[dict],
    user_id: str | None = None, idempotency_key: str | None = None,
) -> float | None:
    """LLM grade behind a flag: asks the model for one number in
    [0, 1] rating the evidence for the query. Returns None when no
    model is configured or the output is unparseable — the caller
    then keeps the deterministic grade, never a fabricated one.

    P38: the one call reserves worst case against the global
    budget before claiming the intent; a budget/corrupt-cap
    refusal degrades to None (deterministic grade stands) and
    burns no intent, a replay returns the original score."""
    from ..memory import extract_llm

    if not results:
        return None
    excerpts = "\n".join(
        f"- {(r.get('citation', {}) or {}).get('excerpt', '') or r.get('text', '')[:200]}"
        for r in results[:5])
    prompt = (f"Rate how well these excerpts answer the query "
              f"'{query}' with a single number from 0 to 1 "
              f"and nothing else.\n\n{excerpts}")

    async def _produce():
        try:
            raw = await extract_llm.complete_text(
                db, [{"role": "user", "content": prompt}],
                user_id=user_id, max_tokens=50)
        except Exception:  # noqa: BLE001 — grade failure keeps deterministic
            return {"score": None}
        if raw is None:
            return {"score": None}
        import re as _re

        match = _re.search(r"0?\.\d+|1(?:\.0+)?", raw.strip())
        if not match:
            return {"score": None}
        try:
            value = float(match.group(0))
        except ValueError:
            return {"score": None}
        return {"score": value if 0.0 <= value <= 1.0 else None}

    if not user_id:
        return (await _produce())["score"]
    from ..llm import default_model_id  # noqa: PLC0415

    model_id = await default_model_id(db, user_id=user_id)
    if not model_id:
        return None
    try:
        result = await run_single_call_once(
            user_id, scope="knowledge-llm-grade", label="evidence grade",
            kind="knowledge", key=idempotency_key, text=prompt,
            model_id=model_id, calls=1, output_tokens=50,
            produce=_produce)
    except HTTPException:
        return None  # budget/claim refusal: deterministic grade stands
    if isinstance(result, JSONResponse):
        return None  # still running / recorded failure: same degrade
    return result.get("score")


async def _load_knowledge_graph(  # noqa: PLR0913 — same 6-arg shape as get_knowledge_graph (pre-existing); keyword-only options
    db: AsyncSession, user,
    *,
    include_code: bool = False,
    max_nodes: int = 200,
    as_of: str | None = None,
    include_structure: bool = False,
    request=None,
):
    """Shared loader for GET /knowledge/graph and the P3-62 mind-map
    view: the unified graph dict (memories, documents, code, chats,
    memory-graph relations). ``as_of`` (ISO datetime) filters
    relations to those true at that instant; without it, relations
    true right now are shown. ``include_structure`` (P3-25) adds
    per-document section + element nodes with ``belongs_to`` edges,
    recomputed from each document's stored text."""
    # Documents (uploaded files). FIX16-SPEED: light columns — the
    # full rows hauled every file's extracted_text (and every
    # chat's summary/memory columns) into Python for four display
    # fields; extracted_text is fetched only when structures were
    # actually asked for.
    file_columns = [UserFile.id, UserFile.filename, UserFile.extension,
                    UserFile.size_bytes]
    if include_structure:
        file_columns.append(UserFile.extracted_text)
    files = (await db.execute(
        select(*file_columns).where(UserFile.visible_to(user.id))
        .limit(100))).all()
    documents = [
        {"id": f.id, "filename": f.filename, "mime_type": f.extension, "size": f.size_bytes}
        for f in files
    ]

    # Chats visible to the same account in History.
    chats = (await db.execute(
        select(Chat.id, Chat.title, Chat.model)
        .where(visible_chat_scope(user.id))
        .order_by(Chat.updated_at.desc()).limit(50)
    )).all()
    chat_dicts = [{"id": c.id, "title": c.title, "model": c.model} for c in chats]

    memories = [
        {"id": record.id, "content": record.content, "kind": record.kind, "importance": record.importance}
        for record in await _visible_memories(db, user.id, 100)
    ]

    # Memory-graph relations (as-of filtered; default = now).
    relations = []
    try:
        from datetime import UTC, datetime as _dt
        from ..memory.graph import query_as_of, relation_out
        if as_of:
            try:
                instant = _dt.fromisoformat(as_of.replace("Z", "+00:00"))
            except ValueError:
                raise HTTPException(
                    status_code=422, detail="as_of must be an ISO datetime") from None
        else:
            instant = _dt.now(UTC)
        rows = await query_as_of(db, user.id, instant)
        relations = [relation_out(r) for r in rows]
    except HTTPException:
        raise
    except Exception as exc:
        # P4-B1 (P1-4): a failed relations query must not render as an
        # empty graph — the user would believe they have no relations
        # when the query actually errored.
        raise HTTPException(
            status_code=502,
            detail="Your memory graph could not be loaded. "
            "Try again in a moment.") from exc

    # Code graph (optional, expensive)
    code_g = None
    if include_code:
        # P51B10-E: include_code built the tree-walk graph
        # when none was cached, so a read PAT could trigger
        # that build through this GET (the code-graph GET
        # twin, P51B7-E). A PAT reads the cached graph only
        # (503 plain when none is built); session still builds.
        from ..account_security import request_is_pat

        if request is not None and request_is_pat(request):
            from ..code_graph import cached_graph

            code_g = cached_graph()
            if code_g is None:
                raise HTTPException(
                    status_code=503,
                    detail="code graph not built yet; open Sangam "
                           "once so it can build, then retry")
        else:
            try:
                # Probe and rebuild against the configured workspace off the event loop.
                code_g, _warning = await asyncio.to_thread(ensure_fresh_graph)
            except Exception as exc:
                raise HTTPException(
                    status_code=502, detail="The code graph could not be loaded. "
                    "Try again in a moment.") from exc
        if code_g is None:
            # ensure_fresh_graph returns (None, warning) on build
            # failure instead of raising; the caller asked for code
            # nodes, so silent omission is the same defect class.
            raise HTTPException(
                status_code=502, detail="The code graph could not be loaded. "
                    "Try again in a moment.")

    # P3-25: document structures for the belongs_to hierarchy —
    # recomputed from stored text, only when asked for.
    structures = None
    if include_structure:
        from ..multimodal_rag import structure_out

        # FIX16-SPEED: structure extraction is pure CPU over each
        # file's full stored text (100 files); off the event loop.
        structures = await asyncio.to_thread(lambda: [
            structure_out(f.id, f.filename, f.extracted_text or "")
            for f in files
        ])

    return build_knowledge_graph(
        memories=memories, documents=documents,
        code_graph=code_g, chats=chat_dicts, max_nodes=max_nodes,
        relations=relations, as_of=as_of,
        structures=structures if include_structure else None,
    )


@router.get("/knowledge/graph")
async def get_knowledge_graph(
    request: Request,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
    include_code: bool = Query(default=False),
    max_nodes: int = Query(default=200, le=500),
    as_of: str | None = Query(default=None),
    include_structure: bool = Query(default=False),
):
    """Unified knowledge graph: memories, documents, code, chats,
    plus memory-graph relations (entity nodes, predicate edges with
    confidence + source_ref). ``as_of`` (ISO datetime) filters
    relations to those true at that instant; without it, relations
    true right now are shown. ``include_structure`` (P3-25) adds
    per-document section + element nodes with ``belongs_to`` edges,
    recomputed from each document's stored text."""
    return await _load_knowledge_graph(
        db, user, include_code=include_code, max_nodes=max_nodes,
        as_of=as_of, include_structure=include_structure,
        request=request)


@router.get("/knowledge/graph/mind-map")
async def get_knowledge_mind_map(
    request: Request,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
    include_code: bool = Query(default=False),
    max_nodes: int = Query(default=200, le=500),
    as_of: str | None = Query(default=None),
):
    """Mind-map view for Knowledge collections (P3-62, D-P62-1): the
    unified knowledge graph rendered as a read-only concept graph
    (entities, documents, memories as concept nodes; the graph's own
    relationships as edges). No generated-lesson machinery — the
    read-only visualisation half of the mind-map idea."""
    from backend.graph_teaching import mind_map_from_knowledge  # noqa: PLC0415 — lazy: teaching import

    kg = await _load_knowledge_graph(
        db, user, include_code=include_code, max_nodes=max_nodes,
        as_of=as_of, request=request)
    return mind_map_from_knowledge(kg)


# ------------------------------------------------- graph enrichers (P3-39)
# Flowsint's enricher pattern, adapted: small typed node-expansion
# actions. The endpoint returns only the DELTA (nodes/edges to append)
# — the graph itself is never rewritten here; the frontend merges the
# delta into the graph it already holds (D-P339-5). A per-enricher
# failure is reported in ``errors`` with an empty delta, never raised
# (D-P339-6); only unknown node / unknown enricher / wrong node type
# are HTTP errors.

@router.get("/knowledge/graph/enrichers")
async def list_graph_enrichers(user=Depends(get_current_user)):
    """The enricher registry, for the node menu."""
    return {"enrichers": graph_enrichers.list_enrichers()}


@router.post("/knowledge/graph/enrich")
async def enrich_graph_node(
    payload: dict,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Run one enricher on one graph node; return the delta to append."""
    _refuse_unknown_keys(
        payload, {"node_id", "enricher"},
        "That detail is not accepted here — nothing was "
        "loaded.")
    node_id = payload.get("node_id")
    node_id = node_id.strip() if isinstance(node_id, str) else ""
    enricher_id = payload.get("enricher")
    enricher_id = enricher_id.strip() if isinstance(enricher_id, str) else ""
    if not node_id or not enricher_id:
        raise HTTPException(
            status_code=400, detail="node_id and enricher are required")
    known = {e["id"] for e in graph_enrichers.list_enrichers()}
    if enricher_id not in known:
        raise HTTPException(
            status_code=404, detail=f"Unknown enricher: {enricher_id}")
    if graph_enrichers.node_kind(node_id) == "unknown":
        raise HTTPException(
            status_code=404, detail=f"Unknown node: {node_id}")
    if enricher_id not in {e.id for e in graph_enrichers.enrichers_for(node_id)}:
        accepted = [e.id for e in graph_enrichers.enrichers_for(node_id)]
        raise HTTPException(
            status_code=422,
            detail=f"Enricher {enricher_id!r} does not accept node "
                   f"{node_id!r} (type {graph_enrichers.node_kind(node_id)}). "
                   + (f"Enrichers for this node: {', '.join(accepted)}."
                      if accepted else
                      f"No enrichers accept node type "
                      f"{graph_enrichers.node_kind(node_id)}."))
    code_g = None
    relations: list[dict] = []
    if enricher_id in ("file_imports", "file_dependents",
                       "symbol_callers", "symbol_callees"):
        try:
            code_g, _warning = await asyncio.to_thread(ensure_fresh_graph)
        except Exception:
            code_g = None
        if code_g is None:
            raise HTTPException(
                status_code=503,
                detail="The code graph could not be loaded. "
                "Try again in a moment.")
    elif enricher_id == "entity_related":
        try:
            rows = await query_as_of(db, user.id, datetime.now(UTC))
            relations = [relation_out(r) for r in rows]
        except Exception as exc:
            # P4-B1 (P1-4): keep the D-P339-6 contract (200 + errors,
            # never raised) but report the query failure instead of a
            # silent empty delta — the frontend merges an empty delta
            # as "no related entities", which is wrong when the query
            # errored.
            return {"enricher": enricher_id, "node_id": node_id,
                    "nodes": [], "edges": [], "added_nodes": 0, "added_edges": 0,
                    "errors": [{"enricher": enricher_id,
                                "error": "Related items could not be "
                                         "loaded. Try again in a moment."}],
                    "note": "Related items could not be loaded. "
                            "Try again in a moment."}
    try:
        return await graph_enrichers.run_enricher(
            enricher_id, node_id, code_graph=code_g, relations=relations)
    except EnricherError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.detail) from exc


@router.get("/knowledge/retrieve")
async def retrieve_knowledge(
    q: str = Query(min_length=1),
    file_ids: str = Query(default=""),
    top_k: int = Query(default=5, ge=1, le=20),
    grade_threshold: float = Query(default=0.35, ge=0.0, le=1.0),
    web_fallback: bool = Query(default=False),
    llm_grade: bool = Query(default=False),
    idempotency_key: str | None = Query(default=None, max_length=128),
    mode: Literal["hybrid", "vector", "keyword"] = Query(default="hybrid"),
    exclude_file_ids: str = Query(default=""),
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Phase 2 hybrid retrieval over uploaded documents, with a
    Wave-2 corrective loop.

    Vector + BM25 fusion with deterministic reranking and per-chunk
    citations (file_id, filename, chunk_index, excerpt, source).
    ``file_ids`` is an optional comma-separated list. Retrieval uses files
    visible to the current account. An empty index yields empty results.

    Corrective loop: results are graded (top score vs
    ``grade_threshold``; ``llm_grade`` swaps in an LLM grade when a
    model is configured, else the deterministic grade stands). On
    weak evidence the query is rewritten and retrieval retries once;
    if still weak and ``web_fallback`` is set, web search results are
    appended as ``web`` citations. ``grade`` and ``fallback_used``
    (``none`` | ``query-rewrite`` | ``web-search``) are always in
    the response, and every citation carries its grade.
    """
    from ..multimodal_rag import retrieve_multimodal_chunks
    from ..rag_visibility import rag_visible_file_ids

    ids = [f.strip() for f in file_ids.split(",") if f.strip()]
    # RAG-only visibility (SG-0094/SG-0147): legacy files retrievable
    # only when owned by the caller or linked to them via a project
    # or a visible chat — never the bare visible_to sweep. The
    # filter runs before the limit so legacy rows cannot crowd
    # owned ones out of the global sweep.
    ids = list(await rag_visible_file_ids(
        db, user.id, ids or None, limit=None if ids else 200))
    # P8-MEM-1 per-query source control: excluded files never enter
    # the pool, whatever the mode.
    _excluded = {f.strip() for f in exclude_file_ids.split(",") if f.strip()}
    if _excluded:
        ids = [fid for fid in ids if fid not in _excluded]
    # P3-25 (#88 RAG-Anything): multimodal retrieval — hybrid results
    # enriched with belongs_to chains + interpretations, modality-aware
    # reranked, section-coherent. Same grade / fallback contract.
    # FIX26-B: retrieval (embedding + Chroma + tokenize/rerank) is
    # synchronous CPU/IO in every mode; inline it froze chat/phone
    # polls for the whole search, twice on a weak-grade retry.
    if not ids:
        results = []
    elif mode == "keyword":
        from ..rag import retrieve_keyword_chunks

        results = await asyncio.to_thread(
            retrieve_keyword_chunks, q, ids, top_k=top_k)
    elif mode == "vector":
        from ..hybrid_retrieval import make_citation
        from ..rag import retrieve_relevant_chunks

        results = await asyncio.to_thread(
            retrieve_relevant_chunks, q, ids, top_k=top_k)
        for r in results:
            dist = r.get("score")
            r["score"] = round(1.0 / (1.0 + dist), 4) \
                if isinstance(dist, (int, float)) else 0.0
            r["source"] = "vector"
            r["citation"] = make_citation(r, query=q)
    else:
        results = await asyncio.to_thread(
            retrieve_multimodal_chunks, q, ids, top_k=top_k)
    grade, top_score = grade_results(results, threshold=grade_threshold, query=q)
    if llm_grade and results:
        try:
            grade_key = clean_client_idempotency_key(idempotency_key)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        llm_score = await llm_grade_evidence(
            db, q, results, user_id=user.id, idempotency_key=grade_key)
        if llm_score is not None:
            top_score = llm_score
            grade = "strong" if llm_score >= grade_threshold else "weak"
    fallback_used = "none"
    used_query = q
    if grade == "weak" and ids and mode == "hybrid":
        rewritten = rewrite_query(q)
        if rewritten != q:
            retried = await asyncio.to_thread(
                retrieve_multimodal_chunks, rewritten, ids, top_k=top_k)
            if retried:
                results = retried
                used_query = rewritten
                fallback_used = "query-rewrite"
                grade, top_score = grade_results(
                    results, threshold=grade_threshold, query=rewritten)
    web_results: list[dict] = []
    # SB-08: web fallback honours the account opt-out.
    if grade == "weak" and web_fallback and \
            await account_allows_web_search(db, user.id):
        try:
            from ..websearch import web_search

            for hit in await web_search(q, max_results=5):
                web_results.append({
                    "text": hit.snippet or hit.title or "",
                    "title": hit.title, "url": hit.url,
                    "citation": {"file_id": "", "filename": "",
                                 "chunk_index": None,
                                 "excerpt": (hit.snippet or "")[:200],
                                 "source": "web"},
                    "source": "web", "score": 0.0,
                })
            if web_results:
                fallback_used = "web-search"
        except Exception:  # noqa: BLE001 — web fallback failure is not fatal
            web_results = []
    for r in results:
        citation = r.get("citation") or {}
        citation["grade"] = grade
        r["citation"] = citation
    return {"query": q, "used_query": used_query, "method": mode,
            "grade": grade, "top_score": round(top_score, 4),
            "fallback_used": fallback_used,
            "results": results, "web_results": web_results}


@router.get("/knowledge/documents/{file_id}/structure")
async def get_document_structure(
    file_id: str,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """P3-25 (#88 RAG-Anything): the belongs_to hierarchy of one
    document — sections + table/equation/image elements with their
    chains and structured interpretations, recomputed from the stored
    extracted text on read (no persisted copy to drift). 404 for an
    unknown file or one not visible to the caller."""
    from ..multimodal_rag import structure_out

    record = await db.scalar(select(UserFile).where(
        UserFile.id == file_id, UserFile.visible_to(user.id)))
    if record is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return structure_out(record.id, record.filename,
                         record.extracted_text or "")


@router.post("/knowledge/ingest-url")
async def ingest_url(
    payload: dict,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Phase 2 remainder: ingest a public web page as a document.

    The URL is SSRF-guarded (see ``backend.ingest_url``), fetched
    without following redirects, stripped to text, stored as an
    UploadedFile and indexed for hybrid retrieval. Returns the new
    file_id plus chunk count. Re-ingesting an already-ingested URL
    (same normalized URL -> same slug) returns the existing
    document with ``deduped: true`` instead of a second copy.
    """
    _refuse_unknown_keys(
        payload, {"url"},
        "That detail is not accepted here — the page was not "
        "fetched or saved.")
    import httpx
    from fastapi import HTTPException

    from ..document import truncate_preview
    from ..ingest_url import (
        MAX_BODY_BYTES,
        IngestUrlError,
        html_to_text,
        slug_from_url,
    )
    from ..rag import index_document

    url = payload.get("url")
    url = url.strip() if isinstance(url, str) else ""
    filename = slug_from_url(url)
    existing = (await db.execute(
        select(UserFile).where(UserFile.filename == filename, UserFile.visible_to(user.id))
    )).scalars().first()
    if existing is not None and existing.extracted_text:
        return {
            "file_id": existing.id,
            "filename": existing.filename,
            "source_url": url,
            "chars": len(existing.extracted_text),
            "chunks_indexed": 0,
            "preview": truncate_preview(existing.extracted_text),
            "deduped": True,
            "note": "URL already ingested; existing document returned.",
        }
    # FIX33-D: no separate validate_url pass — get_capped
    # resolves+pins once (off-loop) and raises the same
    # IngestUrlError mapped to 422 below; the old shape paid
    # two blocking DNS resolutions per ingest.
    # P9-BACKEND: shared streaming capped fetch (was a duplicated
    # download-then-slice copy of ingest_url.fetch_page_text).
    from ..ingest_url import BodyTooLarge, get_capped

    try:
        status, headers, body = await get_capped(
            url, max_bytes=MAX_BODY_BYTES,
            headers={"User-Agent": "Sangam/1.0 (+local-first)"})
    except BodyTooLarge:
        raise HTTPException(status_code=413, detail="That page is over 2 MB, too large to save into Knowledge.") from None
    except IngestUrlError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except httpx.HTTPError:
        raise HTTPException(status_code=502, detail="Could not fetch URL") from None
    if status in (301, 302, 303, 307, 308):
        raise HTTPException(status_code=422, detail="That address sends Sangam somewhere else, so the page was not saved. Open the final page address and add that one.")
    if status != 200:
        raise HTTPException(status_code=502, detail=f"URL returned HTTP {status}")
    content_type = (headers.get("content-type") or "").lower()
    if "text/html" not in content_type and "text/plain" not in content_type:
        raise HTTPException(status_code=415, detail=f"Unsupported content type: {content_type or 'unknown'}")
    from ..ingest_url import charset_from_content_type, decode_body

    decoded = decode_body(body, charset_from_content_type(content_type))
    text = html_to_text(decoded) if "text/html" in content_type else decoded.strip()
    if not text:
        raise HTTPException(status_code=422, detail="No readable text found on the page")
    filename = slug_from_url(url)
    record = UserFile(
        filename=filename,
        owner_id=user.id,
        stored_path="",
        extension="txt",
        size_bytes=len(text.encode("utf-8")),
        extracted_text=text,
    )
    db.add(record)
    await db.commit()
    await db.refresh(record)
    # FIX15-SPEED: chunk+embed+vector-store is seconds of CPU/IO
    # on a weak laptop — off the event loop (reindex already was).
    chunks = await asyncio.to_thread(
        index_document, record.id, text, filename) if text else 0
    # P21-EXTRACT: index_document returns -1 on failure; reporting
    # that as chunks_indexed with a success note hid a document
    # that search/RAG cannot find. Say so plainly.
    indexed = chunks > 0
    return {
        "file_id": record.id,
        "filename": filename,
        "source_url": url,
        "chars": len(text),
        "chunks_indexed": max(chunks, 0),
        "indexed": indexed,
        "preview": truncate_preview(text),
        "deduped": False,
        "note": ("HTML boilerplate may survive extraction; this is a "
                 "text stripper, not a reader mode." if indexed else
                 "Saved, but indexing failed — this page will not "
                 "appear in knowledge search until it is reindexed."),
    }


@router.post("/knowledge/extract")
async def extract_web_page(
    payload: dict,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """P17-EXTRACT (deepened P18-EXTRACT): read one public web page
    or document as clean structured content (title, Markdown,
    headings, classified links, images, spreadsheet-ready tables
    with CSV/records, structured lists, code blocks, JSON-LD /
    OpenGraph metadata, discovered feeds; feed/PDF/CSV/JSON URLs
    return entries/page text/tables/data) — local, provider-free,
    fetched through the same SSRF-pinned, robots-respecting path as
    the crawler. ``save: true`` also stores the Markdown as the
    caller's own knowledge file (owner-scoped dedupe by page slug)
    and indexes it. Paywalled / JavaScript-only / blocked pages
    fail plainly; nothing is invented for a page that could not be
    read."""
    from ..web_extract import ExtractError, extract_url

    _refuse_unknown_keys(
        payload, {"url", "save", "idempotency_key"},
        "That detail is not accepted here — nothing was "
        "fetched or saved.")
    url_raw = (payload or {}).get("url")
    if url_raw is not None and not isinstance(url_raw, str):
        raise HTTPException(
            status_code=422,
            detail="Paste the page address as plain text — "
                   "nothing was fetched or saved.")
    url = (url_raw or "").strip()
    save = _bool_or_422(
        payload, "save",
        "Choose whether to save this page — that choice was not "
        "understood, so nothing was fetched or saved.")
    try:
        key = clean_client_idempotency_key(
            (payload or {}).get("idempotency_key"))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if save and key:
        # P38: concurrent saves of one intent fetch+store once;
        # the check-then-insert dedupe below races without it.
        return await run_single_call_once(
            user.id, scope="knowledge-extract-save",
            label="page save", kind="knowledge", key=key,
            produce=lambda: _extract_and_save(
                url, save, db, user, extract_url, ExtractError),
            summary=lambda out: {"url": out.get("url"),
                                 "title": out.get("title"),
                                 "saved": out.get("saved")})
    try:
        return await _extract_and_save(
            url, save, db, user, extract_url, ExtractError)
    except PreEffectRefusal as exc:
        raise HTTPException(status_code=exc.status_code,
                            detail=exc.detail) from exc


async def _extract_and_save(  # noqa: PLR0913, PLR0917 — route context, all named
        url, save, db, user, extract_url, ExtractError):
    try:
        result = await extract_url(url)
    except ExtractError as exc:
        # Pre-effect: a blocked/paywalled page burns no intent.
        raise PreEffectRefusal(exc.status, str(exc)) from exc
    result = {**result, "saved": None}
    if not save:
        return result
    from ..ingest_url import slug_from_url
    from ..rag import index_document

    filename = slug_from_url(result["url"]).removesuffix(".txt") + ".md"
    existing = (await db.execute(
        select(UserFile).where(
            UserFile.filename == filename,
            UserFile.owner_id == user.id,
            UserFile.deletion_pending.is_(False))
    )).scalars().first()
    if existing is not None and existing.extracted_text:
        result["saved"] = {
            "file_id": existing.id, "filename": existing.filename,
            "chunks_indexed": 0, "deduped": True,
            "note": "This page is already in your knowledge.",
        }
        return result
    title = result["title"] or filename
    stored = f"# {title}\n\nSource: {result['url']}\n\n{result['markdown']}"
    record = UserFile(
        filename=filename, owner_id=user.id, stored_path="",
        extension="md", size_bytes=len(stored.encode("utf-8")),
        extracted_text=stored)
    db.add(record)
    await db.commit()
    await db.refresh(record)
    chunks = await asyncio.to_thread(
        index_document, record.id, stored, filename)
    # P21-EXTRACT: -1 from index_document is a failure, not a count;
    # and a truncated extraction must say so in the save note too.
    note = "Saved to your knowledge."
    if chunks <= 0:
        note = ("Saved, but indexing failed — this page will not "
                "appear in knowledge search until it is reindexed.")
    if result.get("truncated"):
        note += " The saved text was truncated at 100,000 characters."
    result["saved"] = {
        "file_id": record.id, "filename": filename,
        "chunks_indexed": max(chunks, 0),
        "indexed": chunks > 0,
        "deduped": False,
        "note": note,
    }
    return result


# ------------------------------------------------- watched folders (P3-38)

async def _watched_files_count(db: AsyncSession, source_id: str) -> int:
    return int((await db.scalar(
        select(func.count()).select_from(WatchedFile).where(
            WatchedFile.source_id == source_id))) or 0)


async def _own_watched_folder(db: AsyncSession, user_id: str, source_id: str):
    """A watched folder owned by the caller, or None (another
    account's source is indistinguishable from a missing one)."""
    source = await db.get(WatchedFolder, source_id)
    if source is None or source.user_id != user_id:
        return None
    return source


@router.post("/knowledge/watched-folders")
async def create_watched_folder(
    payload: dict,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Create a watched-folder source and run its first sync (P3-38,
    D-P338-3/4). The path must be an existing directory inside the
    workspace root (422 otherwise); a second source for the same
    resolved path is a 409. Returns the source + its sync-status row
    and the initial sync summary."""
    _refuse_unknown_keys(
        payload,
        {"kind", "path", "url", "name", "token",
         "poll_interval_minutes", "branch", "remote_path",
         "folder", "enabled"},
        "That watched-folder detail is not accepted here — "
        "nothing was saved or synced.")
    # RAI-E: "enabled: false" was ignored — the source was
    # born on and synced at once. Honour it like a calendar
    # link: saved off, first sync only after switching on.
    enabled = True
    if (payload or {}).get("enabled") is not None:
        enabled = _bool_or_422(
            payload, "enabled",
            "Choose whether this watched folder is on or off "
            "— that choice was not understood, so nothing "
            "was saved.")
    kind_raw = (payload or {}).get("kind")
    if kind_raw is not None and not isinstance(kind_raw, str):
        raise HTTPException(
            status_code=422,
            detail="Choose what to watch — a folder, a web page, "
                   "a feed or a GitHub repository.")
    raw_kind = (kind_raw or "folder").strip().lower()
    raw_path = (payload or {}).get("path") or (payload or {}).get("url")
    raw_path = raw_path.strip() if isinstance(raw_path, str) else ""
    name = _watched_name_or_422(payload, required=False)
    token = _watched_token_or_422(payload)
    if not raw_path:
        raise HTTPException(status_code=422, detail="Choose a folder or link first.")
    remote_branch = ""
    remote_path = ""
    try:
        poll_minutes = validate_poll_interval((payload or {}).get("poll_interval_minutes"))
        if raw_kind == "github":
            # P8-CONN-1: repo-scope sync; path stores canonical
            # owner/name, branch/path scope validated, token encrypted.
            kind = validate_source_kind("github", raw_path)
            stored_path = parse_github_repo(raw_path)
            remote_branch = validate_remote_branch((payload or {}).get("branch"))
            remote_path = validate_remote_path(
                (payload or {}).get("remote_path") or (payload or {}).get("folder"))
            default_name = stored_path
        elif raw_kind in ("web", "feed"):
            # P8-EXT-1 watched web page / P8-CONN-1 feed: path stores
            # the URL and the SSRF guard validates it now and per sync.
            # FIX33-D: web/feed validation resolves DNS — off-loop.
            kind = await asyncio.to_thread(validate_source_kind, raw_kind, raw_path)
            stored_path = raw_path
            default_name = raw_path
        else:
            resolved = resolve_allowed_path(raw_path)
            # P3-76 (D-P3-76-1): folder | git | wiki kinds; bucket
            # refused honestly (no live bucket source configured).
            kind = validate_source_kind(raw_kind, resolved)
            stored_path = str(resolved)
            default_name = resolved.name
    except WatchedFolderError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    existing = (await db.execute(
        select(WatchedFolder).where(
            WatchedFolder.user_id == user.id,
            WatchedFolder.path == stored_path,
            WatchedFolder.kind == kind,
            WatchedFolder.remote_branch == remote_branch,
            WatchedFolder.remote_path == remote_path)
    )).scalars().first()
    if existing is not None:
        raise HTTPException(
            status_code=409, detail="That source is already watched")
    source = WatchedFolder(
        id=_kb_new_id("wf"),
        user_id=user.id,
        name=name or default_name[:200],
        path=stored_path,
        enabled=enabled,
        kind=kind,
        poll_interval_minutes=poll_minutes,
        remote_branch=remote_branch,
        remote_path=remote_path,
    )
    if kind == "github" and token:
        set_source_token(source, token)
    db.add(source)
    await db.commit()
    await db.refresh(source)
    if not enabled:
        return {"source": watched_folder_out(
            source, await _watched_files_count(db, source.id)),
            "sync": {"source_id": source.id, "added": 0,
                     "changed": 0, "removed": 0, "unchanged": 0,
                     "skipped": 0, "errors": [],
                     "added_paths": [], "changed_paths": [],
                     "removed_paths": [], "disabled": True}}
    summary = await sync_watched_folder(db, source)
    await db.commit()
    await db.refresh(source)
    return {"source": watched_folder_out(
        source, await _watched_files_count(db, source.id)),
        "sync": summary}


@router.get("/knowledge/watched-folders")
async def list_watched_folders(
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """The caller's watched folders, each with its sync-status row."""
    # FIX49-D: light list — has_token is computed in SQL; the
    # GitHub token ciphertext never leaves SQLite on a list load
    # (100 x 20 KB in the bench: ~2.4 MB peak, 46 KB payload).
    # Payload identical; detail/create/sync unchanged.
    sources = (await db.execute(
        select(WatchedFolder.id, WatchedFolder.name,
               WatchedFolder.path, WatchedFolder.enabled,
               WatchedFolder.last_synced_at, WatchedFolder.last_added,
               WatchedFolder.last_changed, WatchedFolder.last_removed,
               WatchedFolder.last_unchanged,
               WatchedFolder.last_skipped, WatchedFolder.files_seen,
               WatchedFolder.last_error, WatchedFolder.kind,
               WatchedFolder.poll_interval_minutes,
               WatchedFolder.stale_count,
               WatchedFolder.last_checked_at, WatchedFolder.source_ref,
               WatchedFolder.remote_branch, WatchedFolder.remote_path,
               (WatchedFolder.token_encrypted.is_not(None)
                & (func.length(WatchedFolder.token_encrypted) > 0))
               .label("has_token"),
               WatchedFolder.created_at)
        .where(WatchedFolder.user_id == user.id)
        .order_by(WatchedFolder.created_at, WatchedFolder.id)
    )).all()
    # FIX7-SPEED: one GROUP BY count for every source instead of a
    # COUNT query per folder (20 folders measured 22 SQL statements
    # for this list; now 2 + auth). Counts/order/fields identical;
    # a folder with no mirrored files counts 0, as before.
    counts: dict[str, int] = {}
    if sources:
        counts = dict((await db.execute(
            select(WatchedFile.source_id, func.count())
            .where(WatchedFile.source_id.in_([s.id for s in sources]))
            .group_by(WatchedFile.source_id)
        )).all())
    return {"sources": [
        watched_folder_out(source, int(counts.get(source.id, 0)))
        for source in sources]}


@router.get("/knowledge/watched-folders/{source_id}")
async def get_watched_folder(
    source_id: str,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """One watched folder + the files it currently mirrors."""
    source = await _own_watched_folder(db, user.id, source_id)
    if source is None:
        raise HTTPException(status_code=404, detail="Watched folder not found")
    files = (await db.execute(
        select(WatchedFile).where(WatchedFile.source_id == source.id)
        .order_by(WatchedFile.rel_path)
    )).scalars().all()
    return {
        "source": watched_folder_out(
            source, len(files)),
        "files": [{
            "rel_path": f.rel_path, "file_id": f.file_id,
            "size_bytes": f.size_bytes,
            "last_synced_at": f.last_synced_at.isoformat()
            if f.last_synced_at else None,
        } for f in files],
    }


@router.post("/knowledge/watched-folders/{source_id}/sync")
async def sync_watched_folder_now(
    source_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Manual "Sync now" (P3-38, D-P338-3): re-scan the folder and
    ingest only what changed. A disabled source is a 409 — enable it
    first. Returns the source + the sync summary."""
    source = await _own_watched_folder(db, user.id, source_id)
    if source is None:
        raise HTTPException(status_code=404, detail="Watched folder not found")
    await refuse_unknown_body(
        request, set(),
        "That sync detail is not accepted here — nothing was "
        "synced.")
    if not source.enabled:
        raise HTTPException(
            status_code=409, detail="Watched folder is disabled; enable it to sync")
    summary = await sync_watched_folder(db, source)
    await db.commit()
    await db.refresh(source)
    return {"source": watched_folder_out(
        source, await _watched_files_count(db, source.id)),
        "sync": summary}


@router.post("/knowledge/watched-folders/{source_id}/check")
async def check_watched_folder_stale(
    source_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Stale check (P3-76): hash-scan without ingesting; marks the
    source stale when files changed/vanished/appeared since the last
    sync. Re-sync is the existing sync endpoint."""
    source = await _own_watched_folder(db, user.id, source_id)
    if source is None:
        raise HTTPException(status_code=404, detail="Watched folder not found")
    await refuse_unknown_body(
        request, set(),
        "That check detail is not accepted here — nothing was "
        "checked.")
    result = await check_stale(db, source)
    await db.commit()
    await db.refresh(source)
    return {"source": watched_folder_out(
        source, await _watched_files_count(db, source.id)),
        "stale_check": result}


@router.patch("/knowledge/watched-folders/{source_id}")
async def update_watched_folder(
    source_id: str,
    payload: dict,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Rename and/or enable/disable a watched folder. Disabling stops
    manual sync (409 on sync) but keeps the mirrored files retrievable
    until the source is deleted."""
    source = await _own_watched_folder(db, user.id, source_id)
    if source is None:
        raise HTTPException(status_code=404, detail="Watched folder not found")
    _refuse_unknown_keys(
        payload,
        {"name", "enabled", "token", "branch", "remote_path",
         "poll_interval_minutes"},
        "That watched-folder detail is not accepted here — "
        "nothing changed.")
    # Validate before changing anything (no partial update).
    enabled = None
    if (payload or {}).get("enabled") is not None:
        enabled = _bool_or_422(
            payload, "enabled",
            "Choose whether this watched folder is on or off — "
            "that choice was not understood, so nothing changed.")
    # RAC-E: validate everything before mutating (the name used
    # to change in-session before a later refusal).
    name = _watched_name_or_422(payload, required=True) \
        if (payload or {}).get("name") is not None else None
    token = _watched_token_or_422(payload)
    branch = remote = poll = None
    try:
        if source.kind == "github":
            if (payload or {}).get("branch") is not None:
                branch = validate_remote_branch(payload["branch"])
            if (payload or {}).get("remote_path") is not None:
                remote = validate_remote_path(payload["remote_path"])
        if (payload or {}).get("poll_interval_minutes") is not None:
            poll = validate_poll_interval(
                payload["poll_interval_minutes"])
    except WatchedFolderError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if name is not None:
        source.name = name
    if enabled is not None:
        source.enabled = enabled
    if branch is not None:
        source.remote_branch = branch
    if remote is not None:
        source.remote_path = remote
    if source.kind == "github" and token is not None:
        # Write-only: empty string clears; value never returned.
        set_source_token(source, token)
    if poll is not None:
        source.poll_interval_minutes = poll
    await db.commit()
    await db.refresh(source)
    return {"source": watched_folder_out(
        source, await _watched_files_count(db, source.id))}


@router.delete("/knowledge/watched-folders/{source_id}")
async def delete_watched_folder(
    source_id: str,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Delete a watched folder and its mirrored files (D-P338-8):
    the source's chunks and ``UploadedFile`` rows are removed, so the
    folder's content stops being retrievable."""
    source = await _own_watched_folder(db, user.id, source_id)
    if source is None:
        raise HTTPException(status_code=404, detail="Watched folder not found")
    removed = await delete_watched_folder_files(db, source)
    await db.delete(source)
    await db.commit()
    return {"deleted": source_id, "files_removed": removed}


# ------------------------------------------------------------ deep crawl

@router.post("/knowledge/crawl")
async def start_crawl(
    payload: dict,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """BFS deep crawl into Knowledge (the crawl toolkit pipeline shape).

    Approval-gated like the browser agent: ``approved: true`` is
    required, otherwise 422 — crawling executes fetches against
    third-party sites and must never run on an ambiguous request.
    SSRF + robots rules from ``backend.crawl_job`` apply to the seed
    and every discovered URL. Each fetched page is stored as a
    document and indexed for hybrid retrieval; ``parent_url``
    provenance is persisted per page (see GET /knowledge/crawls).
    The job is mirrored onto the Runs centre (RunStore) so crawl
    progress is visible alongside other runs. ``allow_local`` exists
    ONLY for local fixture/docs crawls (tests, localhost docs) and
    bypasses the public-address SSRF check; it defaults off.
    ``use_browser`` renders pages through the Node Playwright driver
    (JS sites); link discovery still uses a static fetch until the
    driver gains a ``links`` action.
    """
    import uuid as _uuid

    from ..ingest_url import IngestUrlError, validate_url_async

    _refuse_unknown_keys(
        payload,
        {"seed_url", "resume_job_id", "approved", "allow_local",
         "include_external", "use_browser", "max_depth",
         "max_pages", "keywords", "extract_schema"},
        "That crawl detail is not accepted here — nothing was "
        "crawled.")

    seed_url = (payload or {}).get("seed_url")
    seed_url = seed_url.strip() if isinstance(seed_url, str) else ""
    resume_raw = (payload or {}).get("resume_job_id")
    if resume_raw is not None and not isinstance(resume_raw, str):
        raise HTTPException(
            status_code=422,
            detail="That crawl to resume was not understood — "
                   "nothing was crawled.")
    resume_job_id = (resume_raw or "").strip() or None
    # P39-STRESS bounded inputs: this route takes a raw dict, so
    # every field is bounded here (a 10k-keyword list was scored
    # against every discovered URL; garbage caps 500'd).
    if len(seed_url) > 2000:
        raise HTTPException(status_code=422,
                            detail="seed_url must be at most 2000 characters")
    if resume_job_id and len(resume_job_id) > 200:
        raise HTTPException(status_code=422,
                            detail="resume_job_id is too long")
    if not seed_url and not resume_job_id:
        raise HTTPException(status_code=422, detail="Paste a starting web address first.")
    # RAA seam: every crawl switch is a real true/false or a
    # plain refusal, checked before any fetch — "false" is
    # truthy, so approved:"false" approved the crawl and
    # allow_local:"false" bypassed the local-address guard.
    approved = _bool_or_422(
        payload, "approved",
        "Crawling requires explicit approval: pass approved: true")
    allow_local = _bool_or_422(
        payload, "allow_local",
        "Choose whether local addresses may be crawled — that "
        "choice was not understood, so nothing was crawled.")
    include_external = _bool_or_422(
        payload, "include_external",
        "Choose whether to follow links to other sites — that "
        "choice was not understood, so nothing was crawled.")
    use_browser = _bool_or_422(
        payload, "use_browser",
        "Choose whether to render pages in a browser — that "
        "choice was not understood, so nothing was crawled.")
    if not approved:
        raise HTTPException(
            status_code=422, detail="Crawling requires explicit approval: pass approved: true"
        )
    # RAI-E: int() coerced true->1 and 1.9->1 — a cap the
    # person never chose. Whole numbers only, plainly.
    max_depth = payload.get("max_depth", DEFAULT_MAX_DEPTH)
    max_pages = payload.get("max_pages", DEFAULT_MAX_PAGES)
    if any(isinstance(v, bool) or not isinstance(v, int)
           for v in (max_depth, max_pages)):
        raise HTTPException(
            status_code=422,
            detail="Choose the crawl depth and page limit as "
                   "whole numbers — nothing was crawled.")
    if not (0 <= max_depth <= 5):
        raise HTTPException(status_code=422, detail="max_depth must be 0..5")
    if not (1 <= max_pages <= 200):
        raise HTTPException(status_code=422, detail="max_pages must be 1..200")
    raw_keywords = payload.get("keywords") or []
    if not isinstance(raw_keywords, list) or len(raw_keywords) > 20:
        raise HTTPException(
            status_code=422,
            detail="keywords must be a list of at most 20 words")
    # RAI-E: a non-text keyword was stringified and a long one
    # silently cut to 100, scoring pages against words nobody
    # chose.
    if any(not isinstance(k, str) or len(k.strip()) > 100
           for k in raw_keywords):
        raise HTTPException(
            status_code=422,
            detail="Write each crawl keyword as plain text, "
                   "100 characters or fewer — nothing was "
                   "crawled.")
    keywords = [k.strip() for k in raw_keywords if k.strip()]
    # P3-8: schema extraction (a schema dict -> typed JSON per page,
    # alongside the text/Markdown output) and deep-crawl resume.
    extract_schema = payload.get("extract_schema")
    if extract_schema is not None:
        fields = extract_schema.get("fields") \
            if isinstance(extract_schema, dict) else None
        if not isinstance(extract_schema, dict) or (
                fields is not None and (
                    not isinstance(fields, list) or len(fields) > 50
                    or not all(isinstance(f, dict) for f in fields))) or \
                len(json.dumps(extract_schema, default=str)) > 10_000:
            raise HTTPException(
                status_code=422,
                detail="extract_schema must be an object with at most "
                       "50 fields and 10000 characters")
    if not allow_local and seed_url:
        try:
            await validate_url_async(seed_url)
        except IngestUrlError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    resume_state = None
    resumed_urls: set[str] = set()
    if resume_job_id:
        existing = await db.get(CrawlJob, resume_job_id)
        if existing is None or existing.user_id != user.id:
            raise HTTPException(status_code=404, detail="Crawl job not found")
        resume_state = await load_crawl_resume_state(db, resume_job_id)
        if resume_state is None or not resume_state.get("frontier"):
            raise HTTPException(
                status_code=422, detail="Crawl job has no saved frontier to resume from"
            )
        job = existing
        # P39-STRESS exactly-once resume: claim in-process first
        # (a live crawl of this job blocks a second resume), then
        # conditionally in the DB from the exact status read. A
        # "running" row absent from the registry is a crash
        # leftover and is reclaimable; the registry decides which
        # concurrent resume wins.
        claimed_job_id = job.id  # captured: rollback expires the row
        if not try_claim_crawl(claimed_job_id):
            raise HTTPException(
                status_code=409,
                detail="This crawl is already running; wait for it "
                       "to finish or cancel it first")
        try:
            values: dict = {"status": "running", "error": ""}
            # A resume may raise the caps: the interrupted job's
            # budget is what stopped it, so the caller can pass a
            # larger max_pages/max_depth for the continuation
            # (validated above like a fresh crawl); without them
            # the job's own caps stand.
            if payload.get("max_pages") is not None:
                values["max_pages"] = max_pages
            if payload.get("max_depth") is not None:
                values["max_depth"] = max_depth
            claimed = await db.execute(
                update(CrawlJob)
                .where(CrawlJob.id == job.id,
                       CrawlJob.user_id == user.id,
                       CrawlJob.status == existing.status)
                .values(**values)
                .execution_options(synchronize_session=False))
            if not claimed.rowcount:
                await db.rollback()
                raise HTTPException(  # noqa: TRY301 — release in except below
                    status_code=409,
                    detail="This crawl is already running; wait for "
                           "it to finish or cancel it first")
            await db.commit()
            await db.refresh(job)
        except BaseException:
            release_crawl(claimed_job_id)
            raise
        resumed_urls = {str(p.get("url")) for p in resume_state.get("pages", [])}
        seed_url = job.seed_url
        max_depth, max_pages = job.max_depth, job.max_pages
    else:
        job = CrawlJob(
            id=f"crawl-{_uuid.uuid4().hex[:12]}",
            user_id=user.id,
            seed_url=seed_url,
            max_depth=max_depth,
            max_pages=max_pages,
            status="running",
        )
        db.add(job)
        await db.commit()
        await db.refresh(job)
        try_claim_crawl(job.id)
    try:
        return await _run_claimed_crawl(
            db, user, job, seed_url=seed_url, max_depth=max_depth,
            max_pages=max_pages, keywords=keywords,
            include_external=include_external, use_browser=use_browser,
            allow_local=allow_local, extract_schema=extract_schema,
            resume_state=resume_state, resumed_urls=resumed_urls,
            resumed=bool(resume_job_id))
    finally:
        release_crawl(job.id)


async def _run_claimed_crawl(db, user, job, *, seed_url, max_depth,  # noqa: PLR0913, PLR0915 — extracted crawl body, inputs named
                             max_pages, keywords, include_external,
                             use_browser, allow_local, extract_schema,
                             resume_state, resumed_urls, resumed):
    """Execute one claimed crawl to its terminal state (P39-STRESS
    split so the claim release wraps execution AND page
    persistence; a resume cannot start while pages still land)."""
    import uuid as _uuid  # noqa: PLC0415

    from backend.contracts import RunState, run_store  # noqa: PLC0415
    from backend.ingest_url import slug_from_url  # noqa: PLC0415
    from backend.rag import index_document  # noqa: PLC0415

    run_record = run_store.create(
        kind="crawl", owner_id=user.id, title=f"Crawl {seed_url}", run_id=job.id
    )
    try:
        run_store.transition(run_record.run_id, RunState.RUNNING)
    except Exception:  # noqa: BLE001 — mirror is best-effort
        pass

    robots_cache: dict = {}
    if use_browser:
        fetcher = browser_fetcher(robots_cache=robots_cache,
                                  allow_local=allow_local)
    else:

        async def fetcher(url: str, _cache=robots_cache):
            return await fetch_page_http(url, robots_cache=_cache, allow_local=allow_local)

    try:
        summary = await run_crawl(
            seed_url,
            max_depth=max_depth,
            max_pages=max_pages,
            keywords=keywords,
            include_external=include_external,
            fetcher=fetcher,
            validate_discovered=not allow_local,
            should_stop=lambda: is_crawl_cancelled(job.id),
            resume_state=resume_state,
            extract_schema=extract_schema,
        )
    except Exception as exc:  # noqa: BLE001 — crawl failure mirrors failed
        from ..contracts import plain_failure_message  # noqa: PLC0415

        plain_error = plain_failure_message(
            exc, "That web crawl could not finish. Pages already "
            "saved were kept — check the address and your "
            "connection, then try again.")
        await db.execute(
            update(CrawlJob)
            .where(CrawlJob.id == job.id, CrawlJob.status == "running")
            .values(status="failed", error=plain_error)
            .execution_options(synchronize_session=False))
        job.status = "failed"
        job.error = plain_error
        await db.commit()
        try:
            run_store.transition(run_record.run_id, RunState.FAILED)
        except Exception:  # noqa: BLE001
            pass
        raise HTTPException(status_code=502, detail=plain_error) from exc
    finally:
        clear_crawl_cancel(job.id)

    cancelled = bool(summary.get("cancelled"))
    response_pages = []
    # FIX15-SPEED: ids are pre-assigned (same 12-hex shape the
    # column default mints) so every page row lands in ONE flush
    # instead of a flush per page, and each page's chunk+embed
    # indexing runs in a worker thread instead of freezing chat
    # and polls for the whole crawl persist.
    to_index: list[tuple[str, str, str]] = []
    for page in summary["pages"]:
        # P3-8 resume: pages already persisted by the interrupted
        # run are not re-persisted (their text is not in the resumed
        # state — they already have UserFile/CrawlPage rows).
        if page.get("url") in resumed_urls:
            response_pages.append({k: v for k, v in page.items() if k != "text"})
            continue
        text = page.get("text", "")
        record = UserFile(
            id=_uuid.uuid4().hex[:12],
            filename=slug_from_url(page["url"]),
            owner_id=user.id,
            stored_path="",
            extension="txt",
            size_bytes=len(text.encode("utf-8")),
            extracted_text=text,
        )
        db.add(record)
        to_index.append((record.id, text, record.filename))
        db.add(
            CrawlPage(
                id=f"cpg-{_uuid.uuid4().hex[:12]}",
                job_id=job.id,
                url=page["url"],
                parent_url=page["parent_url"],
                depth=page["depth"],
                file_id=record.id,
                title=page.get("title", ""),
            )
        )
        response_pages.append({k: v for k, v in page.items() if k != "text"})
        response_pages[-1]["file_id"] = record.id
    if to_index:
        await db.flush()
        for file_id, text, filename in to_index:
            try:
                await asyncio.to_thread(
                    index_document, file_id, text, filename)
            except Exception:  # noqa: BLE001 — stored text still retrievable
                pass
    # A cancelled crawl keeps the pages it already fetched (D-R4).
    # Conditional on still-running: a terminal state written by
    # anyone else is never clobbered back.
    await db.execute(
        update(CrawlJob)
        .where(CrawlJob.id == job.id, CrawlJob.status == "running")
        .values(status="cancelled" if cancelled else "done",
                pages_indexed=len(summary["pages"]))
        .execution_options(synchronize_session=False))
    job.status = "cancelled" if cancelled else "done"
    job.pages_indexed = len(summary["pages"])
    await db.commit()
    # P3-8: persist the frontier when the crawl stopped with work
    # left (cancelled, or page budget exhausted with frontier
    # remaining); clear it when the crawl finished cleanly.
    resume_state_out = summary.get("resume_state") or {}
    if cancelled or resume_state_out.get("frontier"):
        await save_crawl_resume_state(db, job.id, user.id, resume_state_out)
    else:
        await clear_crawl_resume_state(db, job.id)
    try:
        run_store.transition(
            run_record.run_id, RunState.CANCELLED if cancelled else RunState.SUCCEEDED
        )
    except Exception:  # noqa: BLE001
        pass
    return {
        "job": crawl_job_out(job),
        "pages": response_pages,
        "indexed": len(summary["pages"]),
        "errors": summary["errors"],
        "cancelled": cancelled,
        "resumed": resumed,
        "resume_state": resume_state_out,
    }


@router.get("/knowledge/crawls/{job_id}")
async def get_crawl(
    job_id: str, db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """A crawl job plus its pages with parent_url provenance."""
    from sqlalchemy import select as _select

    job = await db.get(CrawlJob, job_id)
    if job is None or job.user_id != user.id:
        raise HTTPException(status_code=404, detail="Crawl job not found")
    pages = (await db.execute(
        _select(CrawlPage).where(CrawlPage.job_id == job.id)
        .order_by(CrawlPage.depth, CrawlPage.url)
    )).scalars().all()
    return {"job": crawl_job_out(job),
            "pages": [crawl_page_out(p) for p in pages]}


@router.post("/knowledge/crawls/{job_id}/cancel")
async def cancel_crawl(
    job_id: str, db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Request a cooperative stop of a running crawl (SG-0429).

    The crawl stops before its next page fetch, keeps the pages it
    already fetched, and becomes ``cancelled`` (D-R4). Another
    account gets 404; a finished job gets 409. The flag is consumed
    by the in-flight ``/knowledge/crawl`` request, which writes the
    terminal state; poll the job for it.
    """
    job = await db.get(CrawlJob, job_id)
    if job is None or job.user_id != user.id:
        raise HTTPException(status_code=404, detail="Crawl job not found")
    if job.status != "running":
        raise HTTPException(
            status_code=409, detail=f"Crawl job is {job.status}, cannot cancel")
    request_crawl_cancel(job.id)
    return {"job": crawl_job_out(job), "cancel_requested": True}


@router.get("/knowledge/search")
async def search_knowledge(
    q: str = Query(min_length=1, max_length=200),
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
    limit: int = Query(default=20, ge=1, le=50),
    types: list[Literal["memory", "document", "chat", "note"]] | None = Query(default=None),
    fuzzy: bool = Query(default=False),
    note_type: str = Query(default="", max_length=40),
    tag: str = Query(default="", max_length=80),
    linked_to: str = Query(default="", max_length=200),
):
    """Find across memories, documents, chats and markdown notes.

    P8-MISC-1 (C28): documents match full text (extracted_text), not
    just filename; fuzzy=true adds subsequence/ratio matching on
    labels (exact/substring always outranks fuzzy); note_type/tag
    filter notes by frontmatter; linked_to keeps only results with
    a knowledge-graph edge to that node id. Default behaviour is the
    previous substring search, widened to document full text."""
    from ..search_depth import (frontmatter_matches, fuzzy_matches,
                                fuzzy_score, linked_ids,
                                parse_frontmatter)
    q = q.strip()
    if not q:
        return {"query": q, "results": []}
    selected = set(types or ("memory", "document", "chat"))
    if note_type or tag:
        selected.add("note")

    def score(label: str) -> float:
        base = label_match_score(label, q)
        return max(float(base), fuzzy_score(label, q)) if fuzzy else float(base)

    memories = []
    documents = []
    conversations = []
    notes = []
    if "memory" in selected:
        records = await _visible_memories(
            db, user.id, 500 if linked_to else limit, q)
        if fuzzy and len(records) < limit:
            seen_mem_ids = {r.id for r in records}
            records = records + [
                r for r in await _visible_memories(db, user.id, 200)
                if r.id not in seen_mem_ids
                and fuzzy_matches(r.content[:200], q)][:limit - len(records)]
        memories = []
        for record in records:
            label = record.content[:120]
            snippet = match_snippet(record.content, search_terms(q))
            # G2: matched window, so a match past the label's 120
            # chars still explains itself — but never repeat text
            # the label already shows.
            if snippet and snippet.strip("…") in label:
                snippet = None
            memories.append(
                {"type": "memory", "id": record.id, "label": label,
                 "score": score(label), "snippet": snippet})
    if "document" in selected:
        # P15-PERF: id+filename only. The old shape loaded every
        # result's (and fuzzy pool's 500) extracted_text just to read
        # frontmatter + filename — seeded 3,000 files x 15 KB, the
        # fuzzy pool alone was ~62 ms CPU vs ~12 ms narrowed, and it
        # dragged ~7.5 MB of text into Python. Frontmatter can only
        # exist when the text starts with "---" (parse_frontmatter's
        # own gate), so fetch the full text only for those few ids;
        # fields/results are byte-identical.
        # P21-EXTRACT: rank before limiting, and filter before
        # limiting. Ordering by filename then LIMIT meant an exact
        # filename match alphabetically past the first page never
        # appeared, and a tag/type/linked filter applied after the
        # limit could return nothing while matches existed beyond
        # it. The SQL score mirrors label_match_score (SQLite
        # lower() is ASCII-only; the final Python sort is exact).
        _esc = (q.lower().replace("\\", "\\\\")
                .replace("%", "\\%").replace("_", "\\_"))
        _lname = func.lower(UserFile.filename)
        _doc_score = case(
            (_lname == q.lower(), 3),
            (_lname.like(f"{_esc}%", escape="\\"), 2),
            (_lname.like(f"%{_esc}%", escape="\\"), 1),
            else_=0)
        # P22-RAG-EXTRACT: SQL lower() is ASCII-only, so for a
        # non-ASCII query the SQL score can rank an exact match as
        # 0; widen the pool and let the exact Python score cap it.
        _pool = 500 if (note_type or tag or linked_to
                        or not q.isascii()) else limit
        files = list((await db.execute(
            select(UserFile.id, UserFile.filename).where(
                UserFile.visible_to(user.id), file_text_matches(q))
            .order_by(_doc_score.desc(), UserFile.filename, UserFile.id)
            .limit(_pool)
        )).all())
        if fuzzy and len(files) < limit:
            pool = list((await db.execute(
                select(UserFile.id, UserFile.filename).where(
                    UserFile.visible_to(user.id))
                .order_by(UserFile.filename, UserFile.id).limit(500)
            )).all())
            seen_ids = {f.id for f in files}
            files += [f for f in pool
                      if f.id not in seen_ids
                      and fuzzy_matches(f.filename, q)][:limit - len(files)]
        frontmatter_text: dict[str, str] = {}
        if files:
            frontmatter_text = dict((await db.execute(
                select(UserFile.id, UserFile.extracted_text).where(
                    UserFile.id.in_([f.id for f in files]),
                    # RK-A: prefix test without LIKE over big texts.
                    func.substr(UserFile.extracted_text, 1, 3) == "---")
            )).all())
        documents = []
        for file in files:
            fields, _body = parse_frontmatter(
                frontmatter_text.get(file.id) or "")
            if (note_type or tag) and not frontmatter_matches(
                    fields, note_type=note_type, tag=tag):
                continue
            # RJ-F: every searched word in the name (quoted phrase
            # counts as one), not the raw typed string with quotes.
            in_name = all(t.lower() in file.filename.lower()
                          for t in search_terms(q))
            documents.append({
                "type": "document", "id": file.id, "label": file.filename,
                "score": score(file.filename),
                "match": "filename" if in_name else "full-text",
                "frontmatter": fields})
        if not linked_to:
            documents.sort(key=lambda d: d["score"], reverse=True)
            documents = documents[:limit]
    if "chat" in selected:
        _esc_c = (q.lower().replace("\\", "\\\\")
                  .replace("%", "\\%").replace("_", "\\_"))
        _ltitle = func.lower(func.coalesce(Chat.title, ""))
        _chat_score = case(
            (_ltitle == q.lower(), 3),
            (_ltitle.like(f"{_esc_c}%", escape="\\"), 2),
            (_ltitle.like(f"%{_esc_c}%", escape="\\"), 1),
            else_=0)
        # FIX2-PERF: id+title only (the P15-PERF document-lane
        # narrowing, applied to chats): the full Chat row dragged
        # summary/key_topics/instructions for up to 500 rows just to
        # read id+title. Results are byte-identical.
        chats = list((await db.execute(
            select(Chat.id, Chat.title).where(
                visible_chat_scope(user.id), chat_text_matches(q))
            .order_by(_chat_score.desc(), Chat.updated_at.desc(), Chat.id)
            .limit(500 if linked_to or not q.isascii() else limit)
        )).all())
        if fuzzy and len(chats) < limit:
            pool = list((await db.execute(
                select(Chat.id, Chat.title).where(visible_chat_scope(user.id))
                .order_by(Chat.updated_at.desc(), Chat.id).limit(500))).all())
            seen_chat_ids = {c.id for c in chats}
            chats += [c for c in pool
                      if c.id not in seen_chat_ids
                      and fuzzy_matches(c.title or "", q)][:limit - len(chats)]
        conversations = [{"type": "chat", "id": chat.id, "label": chat.title,
                          "score": score(chat.title or "")} for chat in chats]
    if "note" in selected:
        # FIX7-SPEED: one read per note, off the event loop (the old
        # lane read each note three times synchronously here).
        from ..memory.markdown_notes import search_memory_notes

        notes = await asyncio.to_thread(
            search_memory_notes, q, limit, fuzzy=fuzzy,
            note_type=note_type, tag=tag, score=score, owner_id=user.id)
    # FIN-5 ranking preserved: stable sort by score over round-robin.
    results = [item for group in zip_longest(
        memories, documents, conversations, notes) for item in group if item]
    if linked_to:
        graph = await _load_knowledge_graph(db, user)
        keep = linked_ids(graph, linked_to)
        results = [r for r in results if str(r["id"]) in keep]
    results.sort(key=lambda item: item["score"], reverse=True)
    page = results[:limit]
    # G2: document/chat results that matched only body text showed a
    # bare filename/title. Enrich just the returned page (≤limit)
    # with the matched window; title/filename matches stay clean.
    terms = search_terms(q)
    doc_ids = [r["id"] for r in page if r["type"] == "document"]
    if doc_ids:
        # RJ-F: SQL window around the match, not the whole text.
        snippets = await file_match_snippets(db, doc_ids, terms)
        for item in page:
            if item["type"] == "document":
                item["snippet"] = snippets.get(item["id"])
    chat_ids = [r["id"] for r in page if r["type"] == "chat"]
    if chat_ids:
        # RJ-F: first matching message per chat, chosen in SQL —
        # not every matching message's content hauled into Python.
        by_chat = {
            chat_id: match_snippet(content, terms)
            for chat_id, content in (
                await first_matching_messages(db, chat_ids, terms)
            ).items()}
        for item in page:
            if item["type"] == "chat":
                item["snippet"] = by_chat.get(item["id"])
    return JSONResponse(
        {"query": q, "results": page, "fuzzy": fuzzy,
         "filters": {"note_type": note_type or None, "tag": tag or None,
                     "linked_to": linked_to or None}},
        headers={"Cache-Control": "no-store"})


@router.get("/knowledge/memory/{memory_id}")
async def preview_knowledge_memory(
    memory_id: str,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    record = await require_visible_memory(db, user.id, memory_id)
    return JSONResponse({"content": record.content}, headers={"Cache-Control": "no-store"})


# --- P8-MEM-1: KB status + owner-scoped reindex (danger zone) ---

@router.get("/knowledge/kb-status")
async def kb_status(db: AsyncSession = Depends(get_db),
                    user=Depends(get_current_user)):
    """Your knowledge base at a glance: own files, how many are
    indexed, total chunks, and (P22-RAG-EXTRACT) how many still
    carry outdated chunks from an older chunker — the set a
    refresh-only reindex would touch. Other accounts' files are
    never counted."""
    from starlette.concurrency import run_in_threadpool

    from ..rag import CHUNKER_VERSION, chunk_index_summary  # noqa: PLC0415, TID252 — lazy rag import (file convention)

    # P16-STRESS: the chunk scan pages the whole vector index —
    # synchronous Chroma work must not block the event loop (a large
    # library froze every other request), and an unreachable store
    # (None) is an honest 503, never a fabricated "0 indexed".
    summary = await run_in_threadpool(chunk_index_summary)
    if summary is None:
        raise HTTPException(
            status_code=503,
            detail="Knowledge index is unavailable right now; "
                   "your files are unchanged. Try again in a moment.")
    counts = summary["counts"]
    outdated_ids = summary["outdated"]
    # FIX22-SPEED: fold the light rows in one pass — the old
    # shape materialised every own file as a dict, then walked
    # that list five more times to count, although only counts
    # and the first 50 of each list are ever returned. (Streaming
    # the rows measured slower than .all() here, so it stays.)
    files = indexed = unindexed_count = outdated_count = 0
    total_chunks = 0
    unindexed_files: list[dict] = []
    outdated: list[dict] = []
    own = (await db.execute(select(
        UserFile.id, UserFile.filename,
        func.length(func.coalesce(UserFile.extracted_text, ""))).where(
        UserFile.owner_id == user.id,
        UserFile.deletion_pending.is_(False)))).all()
    for fid, name, text_len in own:
        files += 1
        chunks = counts.get(fid, 0)
        total_chunks += chunks
        if chunks > 0:
            indexed += 1
        entry = None
        # A file with no extracted text is not "waiting to index".
        if chunks == 0 and text_len:
            unindexed_count += 1
            if len(unindexed_files) < 50:
                entry = {"file_id": fid, "filename": name,
                         "chunks": chunks, "has_text": True}
                unindexed_files.append(entry)
        if fid in outdated_ids:
            outdated_count += 1
            if len(outdated) < 50:
                outdated.append(entry or {
                    "file_id": fid, "filename": name,
                    "chunks": chunks, "has_text": bool(text_len)})
    return {
        "files": files,
        "indexed_files": indexed,
        "unindexed_files": unindexed_files,
        "unindexed_count": unindexed_count,
        "outdated_files": outdated_count,
        "outdated": outdated,
        "chunker_version": CHUNKER_VERSION,
        "total_chunks": total_chunks,
    }


# Q3: one reindex request is time-budgeted. The default batch is
# 200 files embedded sequentially — a direct caller (or a mistyped
# request whose unknown parameters were silently ignored) held the
# request open >15 s with no progress. The batch is already
# resumable (next_after), so the request stops at the budget,
# reports the partial batch plainly, and the caller continues.
# At least one file is always processed, so progress never stalls.
REINDEX_BUDGET_S = 20.0
_REINDEX_QUERY_PARAMS = frozenset({
    "file_id", "mode", "separator", "limit", "after", "only_outdated"})


@router.post("/knowledge/reindex")
async def reindex_knowledge(  # noqa: PLR0913, PLR0917 — FastAPI query params, one per documented knob
    request: Request,
    file_id: str = Query(default="", max_length=200),
    mode: Literal["paragraph", "sentence", "heading", "separator"] | None = Query(
        default=None),
    separator: str = Query(default="", max_length=200),
    limit: int = Query(default=200, ge=1, le=200),
    after: str = Query(default="", max_length=200),
    only_outdated: bool = Query(default=False),
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Re-chunk and re-embed your own files, in resumable batches.

    P22-RAG-EXTRACT: files are processed in stable id order,
    ``limit`` at a time; pass the returned ``next_after`` as
    ``after`` to continue, so a caller can show progress, stop
    between batches, and resume later — the old shape silently
    capped at 200 files in database order with no way to reach
    the rest. ``only_outdated`` refreshes just the files whose
    chunks predate the current chunker (or have text but no
    chunks). Chunk size/overlap/mode come from your own chunk
    settings (the same parameters ingest uses) unless ``mode`` /
    ``separator`` override them — the old hardcoded 500/100
    paragraph defaults silently re-chunked away from your
    settings. Owner-scoped: only files you own are touched, each
    outcome is reported, a failed file keeps its old chunks
    (safe swap in ``rag.index_document``), and a file whose text
    is now empty has its stale chunks cleared and says so.
    """
    # Q3: unknown query parameters are a plain 422, fast — they used
    # to be ignored while the full (slow) reindex ran anyway, so a
    # mistyped knob silently did different work than asked.
    unknown = sorted(set(request.query_params) - _REINDEX_QUERY_PARAMS)
    if unknown:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown parameter(s): {', '.join(unknown)}. "
                   f"Allowed: {', '.join(sorted(_REINDEX_QUERY_PARAMS))}.")
    from starlette.concurrency import run_in_threadpool

    from ..rag import chunk_index_summary, delete_document_chunks, index_document  # noqa: PLC0415, TID252 — lazy rag import (file convention)
    from .files_routes import _ingest_chunk_params  # noqa: PLC0415 — lazy: files_routes import

    params = await _ingest_chunk_params(db, user.id)
    effective_mode = mode or params.get("mode", "paragraph")
    effective_separator = separator or params.get("separator", "")

    rows = (await db.execute(select(
        UserFile.id,
        func.length(func.coalesce(UserFile.extracted_text, ""))).where(
        UserFile.owner_id == user.id,
        UserFile.deletion_pending.is_(False)))).all()
    if file_id:
        rows = [row for row in rows if row[0] == file_id]
        if not rows:
            raise HTTPException(status_code=404,
                                detail="Document not found")
    eligible = sorted(row[0] for row in rows)
    if only_outdated:
        summary = await run_in_threadpool(chunk_index_summary)
        if summary is None:
            raise HTTPException(
                status_code=503,
                detail="Knowledge index is unavailable right now; "
                       "your files are unchanged. Try again in a moment.")
        counts = summary["counts"]
        has_text = {row[0]: bool(row[1]) for row in rows}
        eligible = [fid for fid in eligible
                    if fid in summary["outdated"]
                    or (has_text[fid] and counts.get(fid, 0) == 0)]
    total = len(eligible)
    batch_ids = [fid for fid in eligible if fid > after][:limit]
    remaining = (sum(1 for fid in eligible if fid > batch_ids[-1])
                 if batch_ids else 0)
    records = {}
    if batch_ids:
        records = {record.id: record for record in (await db.execute(
            select(UserFile).where(UserFile.id.in_(batch_ids))
        )).scalars().all()}
    outcomes = []
    budget_exceeded = False
    deadline = time.monotonic() + REINDEX_BUDGET_S
    for fid in batch_ids:
        if outcomes and time.monotonic() >= deadline:
            budget_exceeded = True
            break
        record = records.get(fid)
        if record is None:  # deleted between listing and batch
            outcomes.append({"file_id": fid, "filename": "",
                             "chunks": 0, "status": "failed"})
            continue
        text = record.extracted_text or ""
        if not text.strip():
            cleared = await run_in_threadpool(delete_document_chunks, fid)
            outcomes.append({
                "file_id": fid, "filename": record.filename,
                "chunks": 0,
                "status": "no-text" if cleared else "failed",
                "cleared": bool(cleared)})
            continue
        chunks = await run_in_threadpool(
            index_document, fid, text, record.filename,
            params["chunk_size"], params["overlap"],
            effective_mode, effective_separator)
        outcomes.append({
            "file_id": fid, "filename": record.filename,
            "chunks": chunks if isinstance(chunks, int) and chunks > 0 else 0,
            "status": "indexed" if isinstance(chunks, int) and chunks > 0
                      else "failed",
        })
    if budget_exceeded:
        last_done = outcomes[-1]["file_id"]
        remaining = sum(1 for fid in eligible if fid > last_done)
        next_after = last_done if remaining else None
    else:
        next_after = batch_ids[-1] if remaining else None
    return {"mode": effective_mode, "files": len(outcomes),
            "indexed": sum(1 for o in outcomes if o["status"] == "indexed"),
            "failed": sum(1 for o in outcomes if o["status"] == "failed"),
            "total": total, "remaining": remaining,
            "next_after": next_after,
            "done": remaining == 0,
            "only_outdated": only_outdated,
            "budget_exceeded": budget_exceeded,
            "budget_seconds": REINDEX_BUDGET_S,
            "outcomes": outcomes}


# ------------------------------------------- P8-MISC-1 source-grounded only
class GroundedAnswerIn(KeyedIn):
    # RAI-E: unknown details were silently dropped.
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=4000)
    file_ids: list[str] = Field(default_factory=list, max_length=50)
    top_k: int = Field(default=5, ge=1, le=20)
    model: str | None = Field(default=None, max_length=300)


@router.post("/knowledge/grounded-answer")
async def grounded_answer(payload: GroundedAnswerIn,
                          db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    """Source-grounded-only answers (C22): reply ONLY from added
    sources, with clickable citations to the exact passage (quote +
    offsets from P8-MEM-1). Weak evidence abstains; an answer citing
    a source that was not retrieved is rejected, not shown."""
    import re as _re

    from .. import llm as _llm
    retrieved = await retrieve_knowledge(
        q=payload.question, file_ids=",".join(payload.file_ids),
        top_k=payload.top_k, grade_threshold=0.35, web_fallback=False,
        llm_grade=False, mode="hybrid", exclude_file_ids="",
        db=db, user=user)
    results = retrieved.get("results") or []
    citations = []
    for i, r in enumerate(results):
        citation = r.get("citation") or {}
        citations.append({
            "n": i + 1,
            "file_id": citation.get("file_id") or r.get("file_id"),
            "filename": citation.get("filename") or r.get("filename"),
            "chunk_index": citation.get("chunk_index"),
            "quote": citation.get("quote") or citation.get("excerpt") or "",
            "char_start": citation.get("char_start"),
            "char_end": citation.get("char_end"),
            "section_title": citation.get("section_title"),
        })
    if not results or retrieved.get("grade") == "weak":
        # Pre-spend abstention: burns no intent, so adding sources
        # and retrying the same intent runs for real.
        return {"answer": None, "abstained": True, "deduplicated": False,
                "reason": ("Your sources do not contain a strong enough "
                           "passage to answer this — grounded mode "
                           "abstains instead of guessing."),
                "grade": retrieved.get("grade"), "citations": citations}
    model_id = payload.model
    if not model_id:
        try:
            model_id = await _llm.default_model_id(db, user_id=user.id)
        except Exception:
            model_id = None
    if not model_id:
        raise HTTPException(status_code=503, detail=(
            "No model is configured to compose the grounded answer."))
    sources = "\n\n".join(
        f"[{c['n']}] {c['filename']}: {c['quote']}" for c in citations)

    async def _produce():
        parts = []
        try:
            async for chunk in _llm.stream_completion(
                    model_id,
                    [{"role": "system", "content": (
                        "Answer ONLY from the numbered sources. Every claim "
                        "must carry a citation like [1]. If the sources do "
                        "not answer the question, say exactly: "
                        "NOT IN SOURCES")},
                     {"role": "user", "content": (
                         f"Sources:\n{sources}\n\nQuestion: {payload.question}")}],
                    db, temperature=0.0, max_tokens=1024, user_id=user.id,
                    routing_rules=False):
                parts.append(chunk if isinstance(chunk, str)
                             else str(getattr(chunk, "text", "") or ""))
        except HTTPException:
            raise
        except Exception as exc:  # noqa: BLE001
            from ..contracts import redact_error_message  # noqa: PLC0415

            raise HTTPException(
                status_code=503,
                detail="Model did not answer: "
                       + redact_error_message(str(exc))[:200]) from exc
        answer = "".join(parts).strip()
        if not answer or answer.upper().startswith("NOT IN SOURCES"):
            return {"answer": None, "abstained": True,
                    "reason": "The model found no answer in your sources.",
                    "grade": retrieved.get("grade"),
                    "citations": citations}
        cited = {int(n) for n in _re.findall(r"\[(\d+)\]", answer)}
        valid = {c["n"] for c in citations}
        if not cited or not cited <= valid:
            return {"answer": None, "abstained": True,
                    "reason": ("The draft answer cited sources that were "
                               "not retrieved (or none at all), so it was "
                               "rejected instead of shown."),
                    "grade": retrieved.get("grade"),
                    "citations": citations}
        return {"answer": answer, "abstained": False,
                "grade": retrieved.get("grade"),
                "citations": [c for c in citations if c["n"] in cited],
                "model": model_id}

    return await run_single_call_once(
        user.id, scope="knowledge-grounded-answer",
        label="grounded answer", kind="knowledge",
        key=payload.idempotency_key,
        text=sources + payload.question, model_id=model_id, calls=1,
        output_tokens=1024, produce=_produce)
