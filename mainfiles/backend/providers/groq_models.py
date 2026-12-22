"""Published Chat controls for Groq's GPT-OSS models."""

from ..response_events import ModelCapabilities

GROQ_GPT_OSS_CONTEXT_WINDOW = 131_072
GROQ_GPT_OSS_OUTPUT_LIMIT = 65_536
GROQ_GPT_OSS_EFFORTS = ("low", "medium", "high")
GROQ_GPT_OSS_SAMPLING = ("top_p",)
_GPT_OSS_MODELS = frozenset({"openai/gpt-oss-20b", "openai/gpt-oss-120b"})


def groq_gpt_oss_slug(model_id: str) -> str | None:
    slug = model_id.removeprefix("groq::").removeprefix("groq/")
    return slug if slug in _GPT_OSS_MODELS else None


def groq_gpt_oss_capabilities(capabilities: ModelCapabilities) -> ModelCapabilities:
    return capabilities.model_copy(update={
        "reasoning": True,
        "reasoning_efforts": list(GROQ_GPT_OSS_EFFORTS),
        "temperature_adjustable": True,
        "max_tokens_adjustable": True,
        "max_output_tokens": min(capabilities.max_output_tokens or GROQ_GPT_OSS_OUTPUT_LIMIT, GROQ_GPT_OSS_OUTPUT_LIMIT),
        "sampling_parameters": list(GROQ_GPT_OSS_SAMPLING),
        "vision": False,
    })
