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

P37-PERF: the public names resolve lazily (PEP 562). Startup needs
this package only for table registration (``memory.transcripts``
plus the table-bearing submodules ``backend.api`` /
``database._register_models`` now import explicitly), the extension
manifest, and the chat core's three imports (extract/retrieval);
importing the package used to also compile benchmark,
consolidation, consolidate_observations, extract_llm, pinned and
visibility before the app could answer. First
attribute access loads the owning submodule and caches the
identical object, so ``from backend.memory import X`` behaves
exactly as before.
"""
from __future__ import annotations

import importlib as _importlib

# name -> (submodule, attribute in that submodule)
_LAZY_NAMES = {
    'benchmark_evaluate': ('benchmark', 'evaluate'),
    'benchmark_format_report': ('benchmark', 'format_report'),
    'benchmark_fused_ranker': ('benchmark', 'fused_ranker'),
    'benchmark_load_fixture': ('benchmark', 'load_fixture'),
    'benchmark_vector_only_ranker': ('benchmark', 'vector_only_ranker'),
    'consolidate_observations': ('consolidate_observations', 'consolidate_observations'),
    'group_memories': ('consolidate_observations', 'group_memories'),
    'consolidate': ('consolidation', 'consolidate'),
    'entities_for_memory': ('entities', 'entities_for_memory'),
    'extract_entities': ('entities', 'extract_entities'),
    'link_memory_entities': ('entities', 'link_memory_entities'),
    'extract_from_turn': ('extract', 'extract_from_turn'),
    'extract_from_turn_background': ('extract', 'extract_from_turn_background'),
    'extract_from_turn_llm_background': ('extract', 'extract_from_turn_llm_background'),
    'build_additive_prompt': ('extract_llm', 'build_additive_prompt'),
    'extract_chat_memories_llm': ('extract_llm', 'extract_chat_memories_llm'),
    'parse_additive_extraction': ('extract_llm', 'parse_additive_extraction'),
    'append_memory': ('log', 'append_memory'),
    'correct_memory': ('log', 'correct_memory'),
    'list_log': ('log', 'list_log'),
    'supersede_memory': ('log', 'supersede_memory'),
    'superseded_memory_ids': ('log', 'superseded_memory_ids'),
    'MemoryKind': ('models', 'MemoryKind'),
    'MemoryRecord': ('models', 'MemoryRecord'),
    'PINNED_DRAWER': ('pinned', 'PINNED_DRAWER'),
    'content_words': ('pinned', 'content_words'),
    'is_pinned': ('pinned', 'is_pinned'),
    'matching_pinned_facts': ('pinned', 'matching_pinned_facts'),
    'pinned_context_block': ('pinned', 'pinned_context_block'),
    'pinned_facts_for_query': ('pinned', 'pinned_facts_for_query'),
    'entity_boosts': ('retrieval', 'entity_boosts'),
    'find_near_duplicate': ('retrieval', 'find_near_duplicate'),
    'graph_entity_names': ('retrieval', 'graph_entity_names'),
    'recall': ('retrieval', 'recall'),
    'recall_with_status': ('retrieval', 'recall_with_status'),
    'retrieve_memories': ('retrieval', 'retrieve_memories'),
    'superseded_factors': ('retrieval', 'superseded_factors'),
    'rank_score': ('scoring', 'rank_score'),
    'define_standing_question': ('standing', 'define_standing_question'),
    'get_standing_answer': ('standing', 'get_standing_answer'),
    'list_standing_answers': ('standing', 'list_standing_answers'),
    'refresh_standing_answer': ('standing', 'refresh_standing_answer'),
    'standing_context_block': ('standing', 'standing_context_block'),
    'COLLECTION_NAME': ('store', 'COLLECTION_NAME'),
    'claim_memory': ('store', 'claim_memory'),
    'delete_memory': ('store', 'delete_memory'),
    'get_memory': ('store', 'get_memory'),
    'list_memories': ('store', 'list_memories'),
    'memory_stats': ('store', 'memory_stats'),
    'reset_memory_for_testing': ('store', 'reset_memory_for_testing'),
    'save_memory': ('store', 'save_memory'),
    'store_memory': ('store', 'store_memory'),
    'touch_memory': ('store', 'touch_memory'),
    'update_importance': ('store', 'update_importance'),
}


def __getattr__(name: str):
    target = _LAZY_NAMES.get(name)
    if target is None:
        raise AttributeError(
            f"module {__name__!r} has no attribute {name!r}")
    submodule, attribute = target
    value = getattr(
        _importlib.import_module(f".{submodule}", __name__), attribute)
    globals()[name] = value  # cache: identical object from now on
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))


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
