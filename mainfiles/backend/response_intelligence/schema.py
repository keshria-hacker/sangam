"""Pydantic schemas for Response Intelligence Layer.

Defines the structured guidance object that flows from analyzer → prompt injector.
NO free-form instructions — only typed, validated fields.
"""
from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class QueryMode(StrEnum):
    """High-level query classification modes."""

    FACTUAL = "factual"
    CREATIVE = "creative"
    CODING = "coding"
    ANALYSIS = "analysis"
    CONVERSATIONAL = "conversational"
    INSTRUCTIONAL = "instructional"


class IntentSignal(BaseModel):
    """Detected signals from user message + context.

    Each field maps to one of the 16 adaptive behaviors.
    """

    # 1. Concise by default
    wants_concise: bool = False

    # 2. Detail on demand
    wants_detailed: bool = False

    # 3. Direct answer first
    wants_direct_answer: bool = False

    # 4. Follow-up understanding
    has_followup: bool = False

    # SG-0183 (D-RQ2-3): the user is correcting part of the previous
    # assistant reply ("fix it", "step 2 is wrong").
    has_corrective_reference: bool = False

    # SG-0187 (D-RQ3-2): the language the user is confidently writing
    # in, "" when English or unknown. A non-empty value drives a
    # reply-in-that-language prompt line; "" never does.
    user_language: str = ""

    # SG-0186/SG-0362 (D-RQ3-3): the user coined or quoted a term in
    # this message or earlier in this conversation that the reply
    # must preserve verbatim.
    needs_terminology_preservation: bool = False

    # 5. Context preservation (handled via ConversationProfile)
    # 6. Ambiguity detection
    is_ambiguous: bool = False

    # 7. Tone adaptation
    tone: str = "neutral"  # "formal", "casual", "empathetic", "direct", "neutral"

    # 8. Step-by-step reasoning
    needs_step_by_step: bool = False

    # 9. Example-driven
    needs_examples: bool = False

    # 10. Citation request
    needs_citations: bool = False

    # 11. Bullet vs narrative
    prefers_bullet_points: bool = False
    prefers_narrative: bool = False

    # 12. Technical depth
    technical_depth: str = "auto"  # "low", "medium", "high", "auto"

    # 13. Creative vs factual (handled via QueryMode)
    # 14. Coding intent (handled via QueryMode + ConversationProfile)
    # 15. Instructional mode (handled via QueryMode)
    # 16. Urgency / brevity
    urgency: str = "normal"  # "low", "normal", "high"

    # Output-quality eval harness (SG-0206/0231/0232/0242-0245/0250-0252/
    # 0256/0257/0263/0299): request-side signals for model-output behaviours.
    # Each flag tells the prompt injector to instruct that behaviour; the
    # matching checker in response_intelligence/output_eval.py pins the
    # structural properties of fixture replies. Live-model quality is NOT
    # claimed from any of these (fixture-limited by design).
    needs_assumption_check: bool = False  # SG-0231
    needs_error_detection: bool = False  # SG-0232
    needs_error_explanation: bool = False  # SG-0243
    needs_debugging: bool = False  # SG-0244, SG-0256 (bounded retry)
    needs_refactoring: bool = False  # SG-0245
    needs_change_explanation: bool = False  # SG-0250
    needs_minimal_edit: bool = False  # SG-0251, SG-0252
    needs_implementation_summary: bool = False  # SG-0257
    needs_preservation: bool = False  # SG-0263
    needs_separated_explanation: bool = False  # SG-0242
    needs_comparison: bool = False  # SG-0206 (comparison → table layout)

    # Response-quality / chat-behaviour cluster (SG-0488/0489/0495/0496/
    # 0500/0505): request-side signals for model-output behaviours.
    # Each flag tells the prompt injector to instruct that behaviour;
    # the matching checker in response_intelligence/output_eval.py pins
    # the structural properties of fixture replies. Live-model quality
    # is NOT claimed from any of these (fixture-limited by design).
    needs_citation_grounding: bool = False  # SG-0488, SG-0500
    needs_uncertainty: bool = False  # SG-0489
    needs_fact_recommendation_split: bool = False  # SG-0495
    needs_minimal_disclaimers: bool = False  # SG-0496
    needs_format_preservation: bool = False  # SG-0505
    # Requested output format ("json" / "table" / "numbered_list" /
    # "bullet_list" / "code_block"), "" when none was asked for.
    requested_format: str = ""

    # Phase 7: Capability signals (optional hints for orchestration)
    capability_hint: str = "none"  # "none", "tool", "file", "web"
    tool_need: str = "none"  # "none", "possible", "likely"

    model_config = ConfigDict(use_enum_values=True)


class ConversationProfile(BaseModel):
    """Aggregated context from conversation history.

    Built from the last N messages (default 10) to provide context
    for the current request without re-processing full history.
    """

    message_count: int = 0
    avg_user_length: int = 0
    topics: list[str] = Field(default_factory=list)
    has_code_context: bool = False
    has_file_context: bool = False
    last_user_intent: QueryMode | None = None
    user_prefers_concise: bool = False
    user_prefers_detailed: bool = False
    # SG-0178 (D-RQ2-2): per-conversation proficiency inferred from
    # this chat's own user turns only — "beginner" | "intermediate" |
    # "expert" — plus the evidence list naming the signals that fired.
    # Nothing here is stored across chats or accounts.
    proficiency_level: str = "intermediate"
    proficiency_evidence: list[str] = Field(default_factory=list)

    model_config = ConfigDict(use_enum_values=True)


class ResponseGuidance(BaseModel):
    """Complete structured guidance for the model.

    This is the single output of analyze_request() and the single
    input to build_system_prompt_additions().
    """

    # High-level mode
    mode: QueryMode = QueryMode.CONVERSATIONAL

    # Behavioral signals
    intent: IntentSignal = Field(default_factory=IntentSignal)

    # Conversation context
    profile: ConversationProfile = Field(default_factory=ConversationProfile)

    # Direct system prompt additions (injected as system message)
    system_prompt_additions: list[str] = Field(default_factory=list)

    # Structured constraints the model should honor
    constraints: dict[str, Any] = Field(default_factory=dict)

    # Metadata
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    source: str = "heuristic"  # "heuristic", "user_override"

    # Note: No use_enum_values=True so mode stays as QueryMode enum internally
    # Serialization handled by to_dict() using model_dump(mode="json")

    def to_dict(self) -> dict[str, Any]:
        """Return a dict suitable for logging/debugging."""
        return self.model_dump(mode="json", exclude_none=True)


# Type alias for clarity in function signatures
GuidanceOrNone = ResponseGuidance | None