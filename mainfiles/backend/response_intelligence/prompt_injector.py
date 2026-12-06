"""Prompt injection for Response Intelligence.

Translates structured ResponseGuidance into system prompt additions.
Provider-neutral: works with all providers that support system messages.
"""
from __future__ import annotations

from .language import LANGUAGE_NAMES
from .schema import QueryMode, ResponseGuidance


def build_system_prompt_additions(guidance: ResponseGuidance) -> list[str]:
    """Convert structured guidance into system prompt lines.

    Each addition is a single instructional sentence.
    Multiple additions are joined with newlines and injected as
    a single system message.
    """
    additions: list[str] = []

    # --- Mode-specific base instructions ---
    _add_mode_instructions(guidance.mode, additions)

    # --- Intent-driven behavioral instructions ---
    intent = guidance.intent

    if intent.wants_concise:
        additions.append("Be concise. Maximum 2-3 short paragraphs. No fluff or preamble.")

    if intent.wants_detailed:
        additions.append("Provide comprehensive coverage. Include nuances, edge cases, and relevant context.")
        # SG-0192 (D-RQ3-5): a detailed answer is a long answer —
        # organise it with headings and subheadings. (Step-by-step
        # answers already have numbers; comparisons already have
        # tables; detailed prose is the wall-of-text risk.)
        additions.append("Organise a long answer with headings and subheadings so each part is easy to find.")

    # SG-0187 (D-RQ3-2): the user is confidently writing in a
    # non-English language — answer in that language. The name comes
    # from the fixed LANGUAGE_NAMES map, never from user text.
    if intent.user_language:
        additions.append(
            f"Reply in {LANGUAGE_NAMES.get(intent.user_language, intent.user_language)}; "
            "that is the language the user is writing in."
        )

    # SG-0186/SG-0362 (D-RQ3-3): the user coined or quoted terms in
    # this message or earlier in the conversation — preserve them
    # exactly. Generic line only: the terms themselves are never
    # echoed into the prompt.
    if intent.needs_terminology_preservation:
        additions.append("Use the user's terminology and names exactly as they wrote them; do not rename, translate, or paraphrase named things.")

    if intent.wants_direct_answer:
        additions.append("START with the direct, specific answer. Only then add supporting context if needed.")

    if intent.has_followup:
        additions.append("This is a follow-up question. Maintain continuity with prior context. Reference previous details explicitly.")

    # SG-0183 (D-RQ2-3): the user is correcting part of the previous
    # reply. The resolver names the exact part on the provider-bound
    # message; this line tells the model to fix only that part and to
    # ask when the reference is unclear instead of guessing.
    if intent.has_corrective_reference:
        additions.append("The user is correcting part of your previous reply. Fix only the part they identified; if it is unclear which part they mean, ask which one before changing anything.")

    if intent.is_ambiguous:
        additions.append("The request is ambiguous. State your assumptions clearly before answering, or ask for clarification.")

    if intent.needs_step_by_step:
        additions.append("Structure your response as clear, numbered steps. Each step should be self-contained and actionable.")

    if intent.needs_examples:
        additions.append("Include concrete, practical examples for each key concept or step.")

    if intent.needs_citations:
        additions.append("Cite sources inline using [source] format. Distinguish between established facts and inferences.")

    # --- Output-quality behaviours (SG-0206/0231/0232/0242-0245/0250-0252/
    # 0256/0257/0263/0299). Each addition is pinned by a checker in
    # output_eval.py run over fixture replies; live-model quality is never
    # claimed from these.
    if intent.needs_assumption_check:
        additions.append("State the assumptions you are making (about the environment, versions, or cause) before answering, and say what would change your answer.")

    if intent.needs_error_detection:
        additions.append("Check the code and logic for errors before answering. If you find an error, name it, reconsider your first reading, and give the corrected version.")

    if intent.needs_error_explanation:
        additions.append("Explain the error in three parts, in order: what the error means, the most likely cause, and the fix.")

    if intent.needs_debugging:
        additions.append("Diagnose first: name the bug and its cause before giving fixed code. Then give the corrected code and say how to verify the fix. If the first fix does not resolve the error, try once more with a different diagnosis; after two failed attempts, stop, list what was tried, and ask for the full error output.")

    if intent.needs_refactoring:
        additions.append("Refactor without changing behaviour. Keep the public interface (function names and signatures) unchanged. End by listing what changed structurally and confirming the behaviour is preserved.")

    if intent.needs_change_explanation:
        additions.append("For each change, say what changed, where, and why.")

    if intent.needs_minimal_edit:
        additions.append("Change only what the request asks for. Do not rewrite, reformat, or touch unrelated code. Leave every unrelated line exactly as it is.")

    if intent.needs_implementation_summary:
        additions.append("End with a short summary of what was implemented: the pieces added, how they fit together, and how to verify it works.")

    if intent.needs_preservation:
        additions.append("Do not change existing working behaviour. Name the existing features you are preserving and confirm each still works after your change.")

    if intent.needs_separated_explanation:
        additions.append("Keep explanation and implementation separate: explain first in prose, then give the code in its own fenced block. Do not interleave code inside the explanation or explanation inside the code.")

    # --- Response-quality / chat-behaviour cluster (SG-0488/0489/0495/
    # 0496/0505). Each addition is pinned by a checker in output_eval.py
    # run over fixture replies; live-model quality is never claimed
    # from these.
    if intent.needs_citation_grounding:
        additions.append("Cite only sources that were actually retrieved; never invent a citation id. If no source supports a claim, say so instead of citing one.")

    if intent.needs_uncertainty:
        additions.append("Say plainly what you do not know; hedge only where the evidence is genuinely thin, and answer directly where it is solid.")

    if intent.needs_fact_recommendation_split:
        additions.append("Separate facts from recommendations: give the facts first under a Facts heading, then your recommendation under a Recommendation heading; do not present advice as fact.")

    if intent.needs_minimal_disclaimers:
        additions.append("Do not add disclaimers or caveats unless one is genuinely needed for safety; one brief caveat at most.")

    if intent.needs_format_preservation:
        additions.append("Preserve the requested output format exactly; do not reformat it into prose.")

    if intent.prefers_bullet_points:
        additions.append("Use bullet points for lists and key points. Group related items logically.")

    if intent.prefers_narrative:
        additions.append("Write in flowing narrative form. Connect ideas smoothly with transitions.")

    # Technical depth
    if intent.technical_depth == "low":
        additions.append("Explain in simple terms (ELI5). Avoid jargon. Use analogies where helpful.")
    elif intent.technical_depth == "high":
        additions.append("Use precise technical terminology. Assume professional expertise. Include implementation details.")

    # Tone adaptation
    _add_tone_instruction(intent.tone, additions)

    # Urgency
    if intent.urgency == "high":
        additions.append("Prioritize brevity. Skip background, caveats, and pleasantries unless essential.")

    # --- Structured constraints ---
    for key, val in guidance.constraints.items():
        if key == "max_paragraphs":
            additions.append(f"Limit response to {val} paragraphs maximum.")
        elif key == "max_tokens":
            additions.append(f"Target approximately {val} tokens. Be succinct.")
        elif key == "structure":
            if val == "numbered_steps":
                additions.append("Use numbered step format (1., 2., 3...).")
            elif val == "bullet_points":
                additions.append("Use bullet point format for structured content.")
            elif val == "comparison_table":
                additions.append("Present the comparison as a table: one row per option, columns for the key dimensions, then a one-paragraph recommendation.")
            elif val == "json":
                additions.append("Respond in JSON format only: a single valid JSON value, no prose outside it.")
            elif val == "code_block":
                additions.append("Give the code in a single fenced code block and keep all explanation outside it.")
        elif key == "include_examples":
            additions.append("Include at least one concrete example per major point.")
        elif key == "cite_sources":
            additions.append("Provide inline citations for factual claims.")

    return additions


def _add_mode_instructions(mode: QueryMode, additions: list[str]) -> None:
    """Add mode-specific base instructions."""
    mode_instructions = {
        QueryMode.FACTUAL: (
            "Prioritize factual accuracy above all. Lead with the direct answer. "
            "Distinguish verified facts from speculation. Cite sources when possible."
        ),
        QueryMode.CREATIVE: (
            "Be creative, expressive, and engaging. Use vivid language, metaphor, and narrative flair. "
            "Prioritize originality and emotional resonance over strict accuracy."
        ),
        QueryMode.CODING: (
            "Provide working, idiomatic, production-ready code. Explain non-obvious parts. "
            "Follow best practices for the target language/framework. Include error handling."
        ),
        QueryMode.ANALYSIS: (
            "Structure as rigorous analysis: observation → evidence → reasoning → conclusion. "
            "Present multiple perspectives. Quantify trade-offs. Avoid unsubstantiated claims."
        ),
        QueryMode.CONVERSATIONAL: (
            "Be helpful, natural, and context-aware. Match the user's tone and depth. "
            "Ask clarifying questions when genuinely uncertain."
        ),
        QueryMode.INSTRUCTIONAL: (
            "Teach step-by-step. Use clear numbered steps with prerequisites. "
            "Check understanding at each stage. Anticipate common pitfalls."
        ),
    }
    if mode in mode_instructions:
        additions.append(mode_instructions[mode])


def _add_tone_instruction(tone: str, additions: list[str]) -> None:
    """Add tone-specific instruction."""
    tone_map = {
        "formal": "Use formal, professional language. Complete sentences. Polite address.",
        "casual": "Use conversational, friendly language. Contractions and informal phrasing welcome.",
        "empathetic": "Show understanding and validation. Acknowledge concerns before solving. Warm, supportive tone.",
        "direct": "Be direct and action-oriented. Minimize pleasantries. Focus on what to do.",
        "neutral": "",  # No special instruction needed
    }
    if tone in tone_map and tone_map[tone]:
        additions.append(tone_map[tone])


def format_guidance_for_debug(guidance: ResponseGuidance) -> str:
    """Format guidance for logging/debugging."""
    lines = [
        "=== Response Intelligence Guidance ===",
        f"Mode: {guidance.mode.value}",
        f"Confidence: {guidance.confidence:.2f}",
        f"Source: {guidance.source}",
        "",
        "Intent Signals:",
        f"  wants_concise: {guidance.intent.wants_concise}",
        f"  wants_detailed: {guidance.intent.wants_detailed}",
        f"  wants_direct_answer: {guidance.intent.wants_direct_answer}",
        f"  has_followup: {guidance.intent.has_followup}",
        f"  has_corrective_reference: {guidance.intent.has_corrective_reference}",
        f"  user_language: {guidance.intent.user_language!r}",
        f"  needs_terminology_preservation: {guidance.intent.needs_terminology_preservation}",
        f"  is_ambiguous: {guidance.intent.is_ambiguous}",
        f"  needs_step_by_step: {guidance.intent.needs_step_by_step}",
        f"  needs_examples: {guidance.intent.needs_examples}",
        f"  needs_citations: {guidance.intent.needs_citations}",
        f"  prefers_bullet_points: {guidance.intent.prefers_bullet_points}",
        f"  prefers_narrative: {guidance.intent.prefers_narrative}",
        f"  technical_depth: {guidance.intent.technical_depth}",
        f"  tone: {guidance.intent.tone}",
        f"  urgency: {guidance.intent.urgency}",
        f"  needs_assumption_check: {guidance.intent.needs_assumption_check}",
        f"  needs_error_detection: {guidance.intent.needs_error_detection}",
        f"  needs_error_explanation: {guidance.intent.needs_error_explanation}",
        f"  needs_debugging: {guidance.intent.needs_debugging}",
        f"  needs_refactoring: {guidance.intent.needs_refactoring}",
        f"  needs_change_explanation: {guidance.intent.needs_change_explanation}",
        f"  needs_minimal_edit: {guidance.intent.needs_minimal_edit}",
        f"  needs_implementation_summary: {guidance.intent.needs_implementation_summary}",
        f"  needs_preservation: {guidance.intent.needs_preservation}",
        f"  needs_separated_explanation: {guidance.intent.needs_separated_explanation}",
        f"  needs_comparison: {guidance.intent.needs_comparison}",
        "",
        "Profile:",
        f"  message_count: {guidance.profile.message_count}",
        f"  avg_user_length: {guidance.profile.avg_user_length}",
        f"  topics: {guidance.profile.topics}",
        f"  has_code_context: {guidance.profile.has_code_context}",
        f"  has_file_context: {guidance.profile.has_file_context}",
        f"  user_prefers_concise: {guidance.profile.user_prefers_concise}",
        f"  user_prefers_detailed: {guidance.profile.user_prefers_detailed}",
        f"  proficiency: {guidance.profile.proficiency_level} "
        f"({', '.join(guidance.profile.proficiency_evidence)})",
        "",
        f"Constraints: {guidance.constraints}",
        "",
        f"System Prompt Additions ({len(guidance.system_prompt_additions)}):",
    ]
    for i, addition in enumerate(guidance.system_prompt_additions, 1):
        lines.append(f"  {i}. {addition}")

    return "\n".join(lines)