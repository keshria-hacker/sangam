"""agent_runtime/tool_selection.py — per-turn tool selection (P3-34).

anything-llm (#80, ADAPT P1) selects the relevant tool subset per
turn by embedding match against tool descriptions instead of sending
every tool to the model on every turn. Sangam's agent loop had no
such step: ``run_agent`` offered the whole allowed list
(``CHAT_AGENT_TOOLS`` / ``CODE_AGENT_TOOLS``) on every turn, and the
P3-21 TurnContract only enforced the offered = allowed ∩ registered
ceiling — it never narrowed by relevance.

This module is the narrowing step. It reuses Sangam's existing local
embedding path (the tuned ONNX MiniLM in ``backend.embeddings`` —
the same model the RAG path uses; no new embedding provider) and is
deterministic and explainable: the chosen subset plus the cosine
scores are returned, and the loop records them on the run step so a
user can see why a tool was or wasn't offered.

Design (D-P334-2):

- ``DEFAULT_MAX_TOOLS_PER_TURN = 5`` — the cap N. The chat agent
  lists 5 tools (no narrowing, no embedding call); the code agent
  lists 8, so a code turn sends the 5 most relevant. The cap is a
  parameter, not a constant baked into the loop.
- Selection runs only when there is something to narrow
  (``len(candidates) > max_tools``). With fewer tools the selection
  is the whole offered set with no scores and no embedding cost —
  the loop must not pay ~350 ms of embedding to learn that 5 tools
  fit in a cap of 5.
- Fail-open: an embedding failure returns the WHOLE offered set
  (``narrowed=False``, ``fallback=True``). Narrowing is an
  optimisation, never a correctness gate — a missing/corrupt model
  must never silently remove a tool the run needs (the contract
  still enforces the ceiling either way).
- Deterministic: ties break by tool name, so the same prompt +
  tool set always selects the same subset in the same order.
- Hybrid ranking (Phase 8 milestone FIX-1): the score is the
  embedding cosine plus a small exact name-token bonus
  (``_NAME_TOKEN_WEIGHT`` x fraction of the tool's name tokens that
  appear in the query, lightly stemmed). Pure cosine ranked
  ``wait_timer`` above ``edit_file`` for a "write a function that
  reads a CSV file" turn once the P8 tools joined the code set —
  an exact name word in the request ("file") is a stronger signal
  than that cosine gap. Standard hybrid retrieval, still local.
- The source's "up to 80% token reduction" claim is UNVERIFIED and
  is never quoted here; the measured reduction on a real run is
  recorded in the batch file (P3-34 VERIFIED).
"""
from __future__ import annotations

import math
from typing import Any

#: Default cap N on tools offered per turn (D-P334-2). Recorded here
#: so the batch file, the loop and the tests all read one number.
DEFAULT_MAX_TOOLS_PER_TURN = 5

#: Exact name-token bonus weight (see module docstring).
_NAME_TOKEN_WEIGHT = 0.10

#: P51-FIX: description-text -> embedding vector (see select_tools).
_DESC_VECTOR_CACHE: dict[str, Any] = {}


_IRREGULAR = {
    "sent": "send", "wrote": "write", "made": "make", "built": "build",
    "ran": "run", "took": "take", "bought": "buy", "brought": "bring",
    "taught": "teach", "caught": "catch", "paid": "pay", "sold": "sell",
    "told": "tell", "found": "find", "left": "leave", "kept": "keep",
    "held": "hold", "met": "meet", "won": "win", "lost": "lose",
    # FIX13-CHAT: more irregular pasts / plural nouns never
    # matched the tool-name verb/noun.
    "chose": "choose", "drew": "draw", "drove": "drive",
    "gave": "give", "got": "get", "knew": "know", "saw": "see",
    "spoke": "speak", "broke": "break", "forgot": "forget",
    "began": "begin", "ate": "eat", "fell": "fall", "grew": "grow",
    "hid": "hide", "led": "lead", "lent": "lend", "meant": "mean",
    "rode": "ride", "rose": "rise", "sang": "sing", "sat": "sit",
    "slept": "sleep", "spent": "spend", "stole": "steal",
    "threw": "throw", "understood": "understand", "woke": "wake",
    "wore": "wear", "became": "become", "came": "come",
    "did": "do", "went": "go", "children": "child",
    "people": "person", "men": "man", "women": "woman",
    "feet": "foot", "teeth": "tooth", "mice": "mouse",
    "indices": "index", "analyses": "analysis",
}


def _stem(token: str) -> str:
    """Light stemming for name-token matching: reads/files -> read/file."""
    token = token.lower()
    if len(token) > 4 and token.endswith("ies"):
        return token[:-3] + "y"  # FIX11-CHAT: studies -> study
    # FIX13-CHAT: -es plurals stemmed to watche/fixe/classe, never
    # the tool-name word; ss/us/is endings are not plurals
    # (status/analysis/class kept whole on both sides).
    if len(token) > 4 and token.endswith(
            ("ches", "shes", "xes", "zes", "sses", "uses")):
        return token[:-2]
    if len(token) > 3 and token.endswith("s") \
            and not token.endswith(("ss", "us", "is")):
        token = token[:-1]
    return token


def _name_token_bonus(query: str, name: str) -> float:
    """Fraction of the tool's name tokens present in the query, weighted."""
    import re  # noqa: PLC0415 — stdlib, local import keeps the module light

    name_tokens = [_stem(t) for t in name.split("_") if t]
    if not name_tokens:
        return 0.0
    # FIX8-CHAT: verb forms count — 'creating a daily automation'
    # did not force-include create_automation, so narrowing could
    # drop the very tool the sentence asks for.
    query_tokens = set()
    for token in re.findall(r"[a-z0-9]+", query.lower()):
        query_tokens.add(_stem(token))
        # FIX11-CHAT: copied/using/used and irregular past tenses
        # (sent/wrote/made/built/ran) never matched the tool verb,
        # so narrowing could drop the asked tool.
        if token in _IRREGULAR:
            query_tokens.add(_IRREGULAR[token])
        if len(token) > 4 and token.endswith("ied"):
            query_tokens.add(token[:-3] + "y")
        if len(token) > 4 and token.endswith("ing"):
            query_tokens.add(token[:-3])
            query_tokens.add(token[:-3] + "e")
            if len(token) > 6 and token[-4] == token[-5]:
                query_tokens.add(token[:-4])
        if len(token) > 3 and token.endswith("ed"):
            query_tokens.add(token[:-2])
            query_tokens.add(token[:-1])
            # FIX10-CHAT: doubled-letter past tense ('stopped',
            # 'cancelled') stemmed to stopp/cancell, never the
            # tool-name verb — the -ing branch already dedoubled.
            if len(token) > 5 and token[-3] == token[-4]:
                query_tokens.add(token[:-3])
    matched = sum(1 for t in name_tokens if t in query_tokens)
    return _NAME_TOKEN_WEIGHT * matched / len(name_tokens)


def _cosine(a: Any, b: Any) -> float:
    """Cosine similarity between two embedding vectors.

    Works on numpy arrays and plain sequences alike (the tuned EF
    returns numpy float32 vectors). A zero vector scores 0.0, never
    NaN — an empty description must rank last, not crash the turn.
    """
    dot = 0.0
    norm_a = 0.0
    norm_b = 0.0
    for x, y in zip(a, b, strict=False):
        fx, fy = float(x), float(y)
        dot += fx * fy
        norm_a += fx * fx
        norm_b += fy * fy
    if norm_a <= 0.0 or norm_b <= 0.0:
        return 0.0
    score = dot / (math.sqrt(norm_a) * math.sqrt(norm_b))
    # FIX8-CHAT: a NaN/inf embedding component poisoned every
    # score (sort order arbitrary, scores not even valid JSON on
    # the run record). Non-finite is unknown: rank it last.
    return score if math.isfinite(score) else 0.0


def _description_text(name: str, description: str) -> str:
    """The text embedded for one tool: name + description.

    The name carries the verb (``read_file`` vs ``write_file``), so
    it is part of the match text, not just the description.
    """
    return f"{name}: {description or ''}".strip()


def select_tools(
    query: str,
    candidates: list[dict[str, str]],
    *,
    max_tools: int = DEFAULT_MAX_TOOLS_PER_TURN,
    embed_fn: Any = None,
) -> dict[str, Any]:
    """Select the relevant tool subset for one turn.

    ``candidates`` is ``[{"name": ..., "description": ...}]`` in
    offered order. Returns::

        {"selected": [names, best-first],
         "scores": {name: hybrid score} ({} when nothing was narrowed
                    or the embedding failed),
         "narrowed": bool, "fallback": bool,
         "offered": [names, offered order]}

    ``embed_fn`` is an injectable ``embed_texts``-shaped callable
    (``list[str] -> list[vector]``); the default is the tuned local
    ONNX MiniLM via ``backend.embeddings.embed_texts``. An injected
    ``None`` score for a candidate is treated as 0.0. When
    ``len(candidates) <= max_tools`` no embedding runs at all (see
    module docstring); when the embedding raises, the whole offered
    set is returned with ``fallback=True``.
    """
    # FIX9-JARVIS: duplicate names were offered/selected repeatedly
    # (one tool ate the whole cap) and a nameless candidate shifted
    # every description vector one place, so tools were ranked by
    # another tool's description. First occurrence wins; the
    # description list is built from the same deduped rows.
    rows: list[dict[str, str]] = []
    seen: set[str] = set()
    for c in candidates or []:
        if not isinstance(c, dict):
            continue
        name = str(c.get("name", "") or "")
        if not name or name in seen:
            continue
        seen.add(name)
        rows.append(c)
    offered = [str(c.get("name", "")) for c in rows]
    try:
        cap = max(1, int(max_tools))
    except (TypeError, ValueError, OverflowError):
        cap = DEFAULT_MAX_TOOLS_PER_TURN  # FIX9: nan/inf/str crashed
    if len(offered) <= cap:
        return {"selected": list(offered), "scores": {}, "narrowed": False,
                "fallback": False, "offered": offered}
    cacheable = embed_fn is None
    if embed_fn is None:
        from backend.embeddings import embed_texts  # noqa: PLC0415 — lazy: importing embeddings at module import would load chromadb/onnx at startup

        embed_fn = embed_texts
    try:
        # P51-FIX: candidate descriptions are static, but every turn
        # re-embedded all ~82 of them before the model was even
        # asked — seconds of ONNX work on a weak laptop in front of
        # a local model's first token. Cache description vectors by
        # text; per turn only the query (and any new description)
        # is embedded. Injected embedders (tests) bypass the cache.
        desc_texts = [
            _description_text(str(c.get("name", "")),
                              str(c.get("description", "") or ""))
            for c in rows
        ]
        missing = [text for text in desc_texts
                   if not cacheable or text not in _DESC_VECTOR_CACHE]
        vectors = embed_fn([str(query or "")] + missing)
        query_vec = vectors[0]
        fresh = iter(vectors[1:])
        desc_vectors = []
        for text in desc_texts:
            if cacheable and text in _DESC_VECTOR_CACHE:
                desc_vectors.append(_DESC_VECTOR_CACHE[text])
            else:
                vector = next(fresh)
                if cacheable:
                    if len(_DESC_VECTOR_CACHE) >= 512:
                        _DESC_VECTOR_CACHE.clear()
                    _DESC_VECTOR_CACHE[text] = vector
                desc_vectors.append(vector)
        scored = [
            (name, _cosine(query_vec, desc_vectors[i])
             + _name_token_bonus(str(query or ""), name))
            for i, name in enumerate(offered)
        ]
    except Exception:  # noqa: BLE001 — fail-open: see module docstring
        return {"selected": list(offered), "scores": {}, "narrowed": False,
                "fallback": True, "offered": offered}
    # Deterministic: best score first, name as the tiebreak.
    scored.sort(key=lambda item: (-item[1], item[0]))
    selected = [name for name, _ in scored[:cap]]
    # FIX7-CUSTOMER: a tool whose EVERY name token appears in the
    # request ("create a daily automation" -> create_automation) is
    # almost certainly the one the customer means; embedding rank
    # alone dropped it when the sentence carried extra text, and the
    # assistant then could not do the asked thing at all. Force such
    # exact-name tools into the selection (best score first among
    # them), displacing the lowest-ranked non-exact picks.
    exact = [name for name, _ in scored
             if _name_token_bonus(str(query or ""), name)
             >= _NAME_TOKEN_WEIGHT - 1e-9]
    if exact:
        keep = exact[:cap]
        selected = keep + [n for n in selected
                           if n not in keep][:cap - len(keep)]
    return {"selected": selected,
            "scores": {name: round(score, 4) for name, score in scored},
            "narrowed": True, "fallback": False, "offered": offered}


def schema_token_estimate(schemas: list[dict]) -> int:
    """Rough token count for a list of tool schemas (chars / 4).

    An estimate, labelled as such — it exists only so the measured
    reduction of a narrowed turn can be reported in one number, not
    as a billing-grade count.
    """
    import json  # noqa: PLC0415 — stdlib, local import keeps the module light

    chars = sum(len(json.dumps(s, ensure_ascii=False)) for s in schemas)
    return max(0, chars // 4)
