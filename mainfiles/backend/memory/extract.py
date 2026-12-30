"""
memory/extract.py — automatic memory extraction from conversation turns.

Offline heuristics (no LLM): scans the user's message for sentences that
carry durable information (facts, preferences, corrections, procedures),
scores them, dedupes against existing memories, and stores the survivors.
Conservative: at most a few memories per turn, duplicates bump importance
instead of creating new records. Never raises.
"""
from __future__ import annotations

import asyncio
import logging

from .models import MemoryRecord
from .retrieval import find_near_duplicate
from .scoring import score_importance, split_sentences
from .store import save_memory, update_importance

logger = logging.getLogger(__name__)

MAX_PER_TURN = 2
MIN_IMPORTANCE_TO_STORE = 0.55


async def extract_from_turn(
    user_text: str,
    chat_id: str = "",
    user_id: str = "",
    *,
    exclude_chat_ids: set[str] | None = None,
    scope: str = "personal",
    project_id: str = "",
    status: str = "pending",
    source_message_id: str = "",
) -> list[MemoryRecord]:
    """Extract and store candidate memories from one user turn."""
    saved: list[MemoryRecord] = []
    try:
        for sentence in split_sentences(user_text):
            if len(saved) >= MAX_PER_TURN:
                break
            importance, kind = score_importance(sentence)
            # P7-18: memory write/no-write abstention gate. The default
            # threshold equals MIN_IMPORTANCE_TO_STORE, so behaviour is
            # unchanged until an approved improvement moves it; every
            # gated candidate is recorded (hash only, never the text)
            # for the measured calibration report. Best-effort: a
            # ledger failure falls back to the historical floor.
            acted = importance >= MIN_IMPORTANCE_TO_STORE
            try:
                import hashlib as _hashlib

                from ..database import AsyncSessionLocal
                from ..ledgers import (
                    gate_threshold,
                    memory_write_gate,
                    record_decision,
                )

                async with AsyncSessionLocal() as _db:
                    _decision = memory_write_gate(
                        importance=importance, kind=str(kind),
                        threshold=await gate_threshold(
                            _db, user_id, "memory_write"))
                    acted = _decision["acted"]
                    if importance >= 0.30 or acted:
                        await record_decision(
                            _db, user_id=user_id, decision=_decision,
                            subject_ref=chat_id,
                            detail={"kind": str(kind),
                                    "sentence_sha256": _hashlib.sha256(
                                        sentence.encode()).hexdigest()[:16],
                                    "sentence_chars": len(sentence)})
            except Exception:  # noqa: BLE001 — gate never breaks extraction
                logger.debug("memory-write gate recording failed",
                             exc_info=True)
            if not acted:
                continue
            # Dedupe: a near-duplicate just gets more important.
            existing = await find_near_duplicate(sentence, user_id=user_id, exclude_chat_ids=exclude_chat_ids, scope=scope, project_id=project_id)
            if existing is not None:
                await update_importance(
                    existing.id, min(1.0, existing.importance + 0.05)
                )
                continue
            record = await save_memory(
                sentence,
                kind=kind,
                chat_id=chat_id,
                user_id=user_id,
                importance=importance,
                scope=scope, project_id=project_id, status=status,
                # Verbatim: the stored sentence IS the quote.
                source_quote=sentence,
                source_message_id=source_message_id,
                origin="auto", confidence=importance,
                defense_scan=True,
            )
            if record is not None:
                saved.append(record)
    except Exception as exc:  # noqa: BLE001
        logger.warning("extract_from_turn failed: %s", exc)
    return saved


def extract_from_turn_background(
    user_text: str, chat_id: str = "", user_id: str = "", *, exclude_chat_ids: set[str] | None = None,
    scope: str = "personal", project_id: str = "", status: str = "pending",
) -> None:
    """Fire-and-forget wrapper for the chat pipeline (never blocks streaming)."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    loop.create_task(extract_from_turn(user_text, chat_id=chat_id, user_id=user_id, exclude_chat_ids=exclude_chat_ids, scope=scope, project_id=project_id, status=status))


def extract_from_turn_llm_background(
    messages: list, assistant_text: str = "", chat_id: str = "", user_id: str = "",
    *, exclude_chat_ids: set[str] | None = None,
    scope: str = "personal", project_id: str = "", status: str = "pending",
) -> None:
    """Fire-and-forget LLM extraction for the chat pipeline.

    Deep-memory wiring: runs AFTER the response has streamed (the
    caller invokes this post-response), in background, gated by the
    same ``memoryAutoExtract`` setting as the heuristic path. The
    coroutine opens its own DB session, so it never depends on the
    chat stream's session still being alive. Returns immediately —
    the LLM call happens on the task, never on the reply path. If no
    model is configured the task saves nothing and the heuristic
    extraction (run alongside) stays the fallback.
    """
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    from .extract_llm import extract_chat_memories_llm

    loop.create_task(
        extract_chat_memories_llm(
            messages, assistant_text=assistant_text, chat_id=chat_id, user_id=user_id, exclude_chat_ids=exclude_chat_ids,
            scope=scope, project_id=project_id, status=status,
        )
    )
