"""
backend.memory — Sangam-native cross-session memory.

Public surface (all never-raise by contract):
- recall(query, ...) -> ranked list[MemoryRecord]
- save_memory / get_memory / delete_memory / list_memories
- extract_from_turn_background(...) — auto-extract after a chat turn
- consolidate(...) — decay + prune pass
- Phase 3 batch P3-2: append_memory / correct_memory / supersede_memory
  (ADD-only log), link_memory_entities / extract_entities (entity
  linking), define_standing_question / get_standing_answer /
  refresh_standing_answer (precomputed standing answers),
  consolidate_observations (background observation minting),
  benchmark harness (evaluate / fused_ranker / vector_only_ranker),
  graph provenance tags + find_path (weakest-hop confidence)
- Legacy: store_memory, retrieve_memories, reset_memory_for_testing,
  COLLECTION_NAME (kept for summarizer.py and older tests)
"""
from __future__ import annotations

from .benchmark import (
    evaluate as benchmark_evaluate,
)
from .benchmark import (
    format_report as benchmark_format_report,
)
from .benchmark import (
    fused_ranker as benchmark_fused_ranker,
)
from .benchmark import (
    load_fixture as benchmark_load_fixture,
)
from .benchmark import (
    vector_only_ranker as benchmark_vector_only_ranker,
)
from .consolidate_observations import consolidate_observations, group_memories
from .consolidation import consolidate
from .entities import entities_for_memory, extract_entities, link_memory_entities
from .extract import (
    extract_from_turn,
    extract_from_turn_background,
    extract_from_turn_llm_background,
)
from .extract_llm import (
    build_additive_prompt,
    extract_chat_memories_llm,
    parse_additive_extraction,
)
from .log import (
    append_memory,
    correct_memory,
    list_log,
    supersede_memory,
    superseded_memory_ids,
)
from .models import MemoryKind, MemoryRecord
from .pinned import (  # noqa: E402 — P3-34: pinned facts (drawer="pinned")
    PINNED_DRAWER,
    content_words,
    is_pinned,
    matching_pinned_facts,
    pinned_context_block,
    pinned_facts_for_query,
)
from .retrieval import (
    entity_boosts,
    find_near_duplicate,
    graph_entity_names,
    recall,
    recall_with_status,
    retrieve_memories,
    superseded_factors,
)
from .scoring import rank_score
from .standing import (
    define_standing_question,
    get_standing_answer,
    list_standing_answers,
    refresh_standing_answer,
    standing_context_block,
)
from .store import (
    COLLECTION_NAME,
    claim_memory,
    delete_memory,
    get_memory,
    list_memories,
    memory_stats,
    reset_memory_for_testing,
    save_memory,
    store_memory,
    touch_memory,
    update_importance,
)


def register_memory_extension() -> bool:
    """Project memory++ into the unified extension registry (best-effort)."""
    try:
        from ..extensions import ExtensionKind, ExtensionManifest, extensions
    except ImportError:
        return False
    extensions.register(
        ExtensionManifest(
            name="capability:memory",
            version="2.0.0",
            kind=ExtensionKind.CAPABILITY,
            description=(
                "Long-term memory: typed records (episodic/semantic/procedural), "
                "importance-ranked recall, auto-extraction, consolidation."
            ),
            enabled_by_default=True,
        )
    )
    return True


__all__ = [
    "COLLECTION_NAME",
    "MemoryKind",
    "MemoryRecord",
    "PINNED_DRAWER",
    "append_memory",
    "benchmark_evaluate",
    "benchmark_format_report",
    "benchmark_fused_ranker",
    "benchmark_load_fixture",
    "benchmark_vector_only_ranker",
    "build_additive_prompt",
    "claim_memory",
    "content_words",
    "consolidate",
    "consolidate_observations",
    "correct_memory",
    "define_standing_question",
    "delete_memory",
    "entities_for_memory",
    "entity_boosts",
    "extract_chat_memories_llm",
    "extract_entities",
    "extract_from_turn",
    "extract_from_turn_background",
    "extract_from_turn_llm_background",
    "find_near_duplicate",
    "get_memory",
    "get_standing_answer",
    "graph_entity_names",
    "group_memories",
    "is_pinned",
    "link_memory_entities",
    "list_log",
    "list_memories",
    "list_standing_answers",
    "matching_pinned_facts",
    "memory_stats",
    "parse_additive_extraction",
    "pinned_context_block",
    "pinned_facts_for_query",
    "rank_score",
    "recall",
    "recall_with_status",
    "refresh_standing_answer",
    "register_memory_extension",
    "reset_memory_for_testing",
    "retrieve_memories",
    "save_memory",
    "standing_context_block",
    "store_memory",
    "supersede_memory",
    "superseded_factors",
    "superseded_memory_ids",
    "touch_memory",
    "update_importance",
]
