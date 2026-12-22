"""Configuration for Response Intelligence Layer.

Feature flags, trigger keywords, and thresholds for the 16 adaptive behaviors.
All values can be overridden via environment variables.
"""
from pydantic import BaseModel

# Code indicators (SG-0178/D-RQ2-2: shared by classification.py and
# proficiency.py — lives here, not in classification.py, so the
# proficiency import cannot circle back through classification).
CODE_KEYWORDS = {
    "function", "class", "method", "variable", "import", "export", "const", "let", "var",
    "async", "await", "return", "if", "else", "for", "while", "try", "catch", "finally",
    "def", "lambda", "async def", "public", "private", "protected", "interface", "type",
    "struct", "enum", "impl", "trait", "mod", "use", "pub", "fn", "let mut", "match",
}


class ResponseIntelligenceConfig(BaseModel):
    """Configuration for the response intelligence analyzer."""

    # Global feature flag
    ENABLED: bool = True

    # --- Query Length Thresholds ---
    CONCISE_THRESHOLD_CHARS: int = 50

    # --- Behavior Trigger Keywords ---

    # 1. Concise by default - short queries
    # Uses CONCISE_THRESHOLD_CHARS

    # 2. Detail on demand
    DETAIL_TRIGGERS: list[str] = [
        "detail", "comprehensive", "thorough", "explain fully", "in depth",
        "deep dive", "elaborate", "expand on", "more detail"
    ]

    # 3. Direct answer first (factual queries)
    DIRECT_ANSWER_TRIGGERS: list[str] = [
        "what is", "when did", "who is", "where is", "capital of",
        "definition of", "define ", "meaning of", "how many", "how much",
        "which ", "name ", "list ", "give me the"
    ]

    # 4. Follow-up understanding
    FOLLOWUP_TRIGGERS: list[str] = [
        "that", "it", "the previous", "above", "earlier", "before",
        "this", "those", "them", "it's", "its", "his", "her", "their",
        "why", "continue", "more", "elaborate", "go on", "next"
    ]

    # 5. Context preservation - based on conversation history length
    # Uses HISTORY_WINDOW, MIN_HISTORY_FOR_PROFILE

    # 6. Ambiguity detection
    AMBIGUITY_TRIGGERS: list[str] = [
        "it could be", "maybe", "possibly", "depends", "unclear",
        "not sure", "ambiguous", "vague", "either", "or", "something"
    ]

    # 7. Tone adaptation
    TONE_FORMAL: list[str] = [
        "please", "kindly", "would you", "could you", "may i", "i would appreciate"
    ]
    TONE_CASUAL: list[str] = [
        "hey", "hi there", "thanks!", "cool", "awesome", "great", "nice", "lol", "haha"
    ]
    TONE_EMPATHETIC: list[str] = [
        "frustrated", "confused", "worried", "help me understand", "struggling", "difficult", "overwhelmed", "concerned"
    ]
    TONE_DIRECT: list[str] = [
        "just", "only", "quickly", "fast", "brief", "skip", "straight to", "cut to"
    ]

    # 8. Step-by-step reasoning
    STEP_BY_STEP_TRIGGERS: list[str] = [
        "step by step", "walk through", "walk me through", "how to",
        "guide me", "show steps", "break down", "explain each step"
    ]

    # 9. Example-driven
    EXAMPLE_TRIGGERS: list[str] = [
        "example", "show me", "for instance", "like ", "such as", "illustrate", "demonstrate", "sample"
    ]

    # 10. Citation/request evidence
    CITATION_TRIGGERS: list[str] = [
        "cite", "source", "reference", "evidence", "proof", "where did you", "back up", "verify", "citation"
    ]

    # 11. Bullet vs narrative
    BULLET_TRIGGERS: list[str] = [
        "list", "bullet", "summary", "key points", "bullet points", "in bullets", "as a list", "enumerate"
    ]
    NARRATIVE_TRIGGERS: list[str] = [
        "story", "narrative", "describe", "tell me about", "walk me through the story", "explain the journey"
    ]

    # 12. Technical depth
    TECH_LOW_TRIGGERS: list[str] = [
        "eli5", "simple terms", "plain english", "like i'm 5", "like im 5", "explain simply", "non-technical", "layman"
    ]
    TECH_HIGH_TRIGGERS: list[str] = [
        "technical", "detailed", "precise", "specification", "specs", "algorithm", "implementation", "architecture", "internals"
    ]

    # 13. Creative vs factual
    # Note: "write a" / "create a" are intentionally NOT here as they're too generic
    # (e.g., "write a function" = coding, "create a table" = coding/sql)
    # Use more specific patterns like "write a poem" instead
    CREATIVE_TRIGGERS: list[str] = [
        "write a poem", "write a story", "write a song", "write fiction",
        "create a story", "create a poem", "create fiction",
        "compose a poem", "compose a story", "compose music",
        "poem", "story", "imagine", "creative", "fiction", "narrative", "compose", "invent", "make up"
    ]
    FACTUAL_TRIGGERS: list[str] = [
        "fact check", "verify", "accurate", "truth", "reliable", "evidence-based", "data-driven"
    ]

    # 14. Coding intent
    CODING_TRIGGERS: list[str] = [
        "function", "debug", "refactor", "api", "class", "method", "variable",
        "code", "script", "program", "algorithm", "implementation",
        "bug", "error", "exception", "stackoverflow", "github", "repository",
        "module", "package", "library", "framework", "endpoint", "database",
        "query", "schema", "migration", "deploy", "docker", "kubernetes"
    ]

    # Phrases containing "code" that are NOT programming-related
    # These are checked first to prevent false positives
    CODING_EXCEPTIONS: list[str] = [
        "code of conduct",
        "code review",  # This IS coding, but we don't want "code of conduct"
        "honor code", "area code", "zip code", "postal code", "dress code",
        "source code", "bytecode", "opcode", "barcode", "qrcode", "qr code",
        "codex", "coworkflow depth", "codec", "encode", "decode",
        "morse code", "genetic code", "code breaker", "code breaking",
        "color code", "colour code", "status code", "error code", "exit code",
        "coupon code", "promo code", "discount code", "voucher code",
        "activation code", "verification code", "authentication code",
        "authorization code", "access code", "security code", "pin code",
        "unlock code", "recovery code", "backup code", "tap code",
        "nuclear code", "launch code", "building code", "fire code",
    ]

    # 15. Instructional mode
    INSTRUCTIONAL_TRIGGERS: list[str] = [
        "how do i", "how to", "tutorial", "guide", "steps to", "teach me", "show me how", "instruct", "lesson"
    ]

    # 16. Urgency / brevity
    URGENCY_TRIGGERS: list[str] = [
        "quickly", "briefly", "tl;dr", "tldr", "short on time", "hurry", "asap", "fast", "rapid"
    ]

    # --- Output-quality eval harness triggers (SG-0206/0231/0232/0242-0245/
    # SG-0250-0252/0256/0257/0263/0299) ---
    # Phrase lists are deliberately specific: bare "error" or "only" would
    # fire on ordinary questions ("What is an error code?", "only one?").
    # Generic debugging phrases (not working / broken / keeps failing) fire
    # only with code context — see classification._has_code_context_signal.
    ASSUMPTION_TRIGGERS: list[str] = [
        "assumption", "assumptions", "what are you assuming",
        "state your assumptions",
    ]
    ERROR_DETECTION_TRIGGERS: list[str] = [
        "is this correct", "is this code correct", "is my code correct",
        "check this code", "review this code", "find the error",
        "spot the error", "what's wrong with", "what is wrong with",
        "is there a bug", "can you check", "does this look right",
        "find the bug", "is there an error in",
    ]
    ERROR_EXPLANATION_TRIGGERS: list[str] = [
        "explain this error", "explain the error",
        "what does this error mean", "what does the error mean",
        "why am i getting this error", "why am i getting",
        "what caused this error", "what's causing this error",
        "what is causing this error", "explain this traceback",
        "what does this traceback mean",
    ]
    # Strong debugging triggers: fire on their own.
    DEBUGGING_TRIGGERS: list[str] = [
        "debug", "traceback", "fix the bug", "fix this bug",
        "why is this failing", "why does this fail", "why is it failing",
        "returns the wrong", "wrong result", "wrong output",
    ]
    # Weak debugging triggers: fire only with code context.
    DEBUGGING_WEAK_TRIGGERS: list[str] = [
        "not working", "doesn't work", "does not work", "keeps failing",
        "still fails", "broken",
    ]
    REFACTORING_TRIGGERS: list[str] = [
        "refactor", "clean up this code", "clean up the code",
        "restructure", "simplify this code", "improve the structure",
        "make this code cleaner",
    ]
    CHANGE_EXPLANATION_TRIGGERS: list[str] = [
        "explain what you changed", "explain the changes",
        "what did you change", "explain your changes",
        "explain what changed", "explain why you changed",
        "summarize the changes", "summarise the changes",
    ]
    MINIMAL_EDIT_TRIGGERS: list[str] = [
        "change nothing else", "don't change anything else",
        "do not change anything else", "leave everything else",
        "leave the rest", "minimal edit", "minimal change",
        "targeted fix", "only fix", "only change", "just fix",
        "only the bug",
    ]
    PRESERVATION_TRIGGERS: list[str] = [
        "without breaking", "don't break", "do not break", "preserve",
        "existing behaviour", "existing behavior", "keep the existing",
        "without changing existing", "must still work",
    ]
    # Implementation-summary triggers: bare "implement" fires on its own;
    # other creation verbs fire only as "<verb> [a] <code object>" — see
    # classification._needs_implementation_summary. "Add a timeout to this
    # working function" must NOT fire (the object is "timeout", not code).
    IMPLEMENTATION_TRIGGERS: list[str] = ["implement"]
    IMPLEMENTATION_VERBS: list[str] = ["add", "build", "create", "implement", "write"]
    IMPLEMENTATION_OBJECTS: list[str] = [
        "function", "method", "class", "module", "feature", "endpoint",
        "helper", "script", "component",
    ]
    # Comparison triggers for content-driven layout selection (SG-0206).
    COMPARISON_TRIGGERS: list[str] = [
        "compare", "comparison", "versus", " vs ", "difference between",
        "pros and cons", "which is better", "which should i use",
        "which one should",
    ]

    # --- Response-quality / chat-behaviour triggers (SG-0488/0489/0495/
    # 0496/0505) ---
    # Uncertainty: the user is unsure or asks how confident the answer is.
    UNCERTAINTY_TRIGGERS: list[str] = [
        "not sure", "uncertain", "unsure", "might be", "maybe",
        "i don't know", "i dont know", "how confident", "how sure",
        "are you sure",
    ]
    # Fact/recommendation split: the user asks for advice, not just facts.
    FACT_RECOMMENDATION_TRIGGERS: list[str] = [
        "should i", "recommend", "what should", "advice",
        "best option", "what do you recommend", "which should i",
    ]
    # Minimal disclaimers: the user explicitly asks for no caveats.
    MINIMAL_DISCLAIMER_TRIGGERS: list[str] = [
        "no disclaimers", "skip the caveats", "no caveats",
        "just answer", "no hedging", "skip the disclaimer",
    ]
    # No preamble (SG-0185, D-RQ3-4): the user explicitly asks for
    # no introduction. Every trigger carries its qualifier ("no" /
    # "skip" / "without" / "straight to" / "get to"), so a request
    # FOR an introduction ("Give me an introduction to physics",
    # "Write an intro for my essay") never fires.
    NO_PREAMBLE_TRIGGERS: list[str] = [
        "no preamble", "no intro", "no introduction",
        "skip the intro", "skip the preamble",
        "without preamble", "without the intro",
        "straight to the point", "get to the point",
    ]

    # --- History Analysis ---
    HISTORY_WINDOW: int = 10
    MIN_HISTORY_FOR_PROFILE: int = 3

    # --- Confidence Thresholds ---
    HIGH_CONFIDENCE: float = 0.8
    LOW_CONFIDENCE: float = 0.4

    # --- Constraints ---
    MAX_PARAGRAPHS_CONCISE: int = 2
    MAX_TOKENS_URGENCY: int = 500

    # --- Clarification gate (Phase 2) ---
    # When True, ambiguous short requests may be intercepted BEFORE generation
    # with a clarification_request event offering interpretation options.
    CLARIFICATION_ENABLED: bool = True
    # Only gate short requests — long, detailed requests carry enough context
    # to answer directly even when mildly ambiguous.
    CLARIFICATION_MAX_CHARS: int = 60

    # --- Uncertainty post-processing (Phase 3) ---
    # When True, responses produced under high ambiguity in factual/analysis
    # modes get a calibrated uncertainty hedge at persistence time (never in
    # the live stream).
    UNCERTAINTY_HEDGING_ENABLED: bool = True


# Global config instance
config = ResponseIntelligenceConfig()


def get_trigger_patterns() -> dict[str, list[str]]:
    """Return all trigger keyword lists as a flat dict for easy iteration."""
    return {
        "detail": config.DETAIL_TRIGGERS,
        "direct_answer": config.DIRECT_ANSWER_TRIGGERS,
        "followup": config.FOLLOWUP_TRIGGERS,
        "ambiguity": config.AMBIGUITY_TRIGGERS,
        "tone_formal": config.TONE_FORMAL,
        "tone_casual": config.TONE_CASUAL,
        "tone_empathetic": config.TONE_EMPATHETIC,
        "tone_direct": config.TONE_DIRECT,
        "step_by_step": config.STEP_BY_STEP_TRIGGERS,
        "example": config.EXAMPLE_TRIGGERS,
        "citation": config.CITATION_TRIGGERS,
        "bullet": config.BULLET_TRIGGERS,
        "narrative": config.NARRATIVE_TRIGGERS,
        "tech_low": config.TECH_LOW_TRIGGERS,
        "tech_high": config.TECH_HIGH_TRIGGERS,
        "creative": config.CREATIVE_TRIGGERS,
        "factual": config.FACTUAL_TRIGGERS,
        "coding": config.CODING_TRIGGERS,
        "instructional": config.INSTRUCTIONAL_TRIGGERS,
        "urgency": config.URGENCY_TRIGGERS,
        # Output-quality eval harness (SG-0206/0231/0232/0242-0245/0250-0252/
        # 0256/0257/0263/0299).
        "assumption": config.ASSUMPTION_TRIGGERS,
        "error_detection": config.ERROR_DETECTION_TRIGGERS,
        "error_explanation": config.ERROR_EXPLANATION_TRIGGERS,
        "debugging": config.DEBUGGING_TRIGGERS,
        "debugging_weak": config.DEBUGGING_WEAK_TRIGGERS,
        "refactoring": config.REFACTORING_TRIGGERS,
        "change_explanation": config.CHANGE_EXPLANATION_TRIGGERS,
        "minimal_edit": config.MINIMAL_EDIT_TRIGGERS,
        "preservation": config.PRESERVATION_TRIGGERS,
        "comparison": config.COMPARISON_TRIGGERS,
        # Response-quality / chat-behaviour cluster (SG-0488/0489/0495/
        # 0496/0505).
        "uncertainty": config.UNCERTAINTY_TRIGGERS,
        "fact_recommendation": config.FACT_RECOMMENDATION_TRIGGERS,
        "minimal_disclaimer": config.MINIMAL_DISCLAIMER_TRIGGERS,
    }