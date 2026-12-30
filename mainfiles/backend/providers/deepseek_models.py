"""Chat Completions capabilities of the hosted DeepSeek models."""
from ..response_events import ModelCapabilities

DEEPSEEK_CONTEXT_WINDOW = 1_048_576
DEEPSEEK_OUTPUT_LIMIT = 393_216
DEEPSEEK_THINKING_TOP_P_MIN = 0.95
# Combined raw budget leaves room for base64 expansion and text in a 48 MiB request.
DEEPSEEK_CHAT_IMAGE_BYTES = 32 * 1024 * 1024
DEEPSEEK_CHAT_IMAGE_MAX_EDGE = 8192
_EFFORTS = ("low", "high", "max")
_PENALTIES = ("frequency_penalty", "presence_penalty")
_FLASH_NAMES = {"deepseek-flash", "deepseek-v4-flash", "deepseek-v4-flash-vision-exp"}


def deepseek_chat_slug(model_id: str) -> str | None:
    slug = model_id.removeprefix("deepseek/")
    if slug in _FLASH_NAMES:
        return "deepseek-flash"
    return slug if slug == "deepseek-v4-pro" else None


def deepseek_wire_effort(effort: str | None) -> str | None:
    if effort in {"off", "none"}:
        return "none"
    if effort in {"minimal", "low"}:
        return "low"
    if effort in {"medium", "high", "extra_high", "xhigh"}:
        return "high"
    return "max" if effort in {"max", "ultra"} else None


def deepseek_auto_reply_tokens(effort: str | None) -> int:
    wire = deepseek_wire_effort(effort)
    if wire == "none":
        return 8_192
    return 131_072 if wire == "max" else 65_536


def deepseek_chat_capabilities(slug: str, entry: dict | None = None) -> ModelCapabilities:
    entry = entry or {}
    effort = entry.get("effort")
    advertised = effort.get("supported_levels") if isinstance(effort, dict) else None
    levels = list(_EFFORTS)
    if isinstance(advertised, list):
        levels = list(dict.fromkeys(level for level in advertised if level in _EFFORTS))
    limit = entry.get("max_output_tokens")
    modalities = entry.get("input_modalities")
    vision = slug == "deepseek-flash" and (not isinstance(modalities, list) or "image" in modalities)
    sampling = list(_PENALTIES)
    if slug == "deepseek-v4-pro":
        sampling.append("top_p")
    return ModelCapabilities(
        tools=True,
        chat_tools_requires_reasoning_off=True,
        reasoning=bool(levels),
        reasoning_efforts=[*levels, "off"],
        temperature_adjustable=True,
        max_tokens_adjustable=True,
        max_output_tokens=limit if type(limit) is int and limit > 0 else DEEPSEEK_OUTPUT_LIMIT,
        auto_reply_tokens=deepseek_auto_reply_tokens(None),
        auto_reply_tokens_by_effort={level: deepseek_auto_reply_tokens(level) for level in ("off", "max")},
        sampling_parameters=sampling,
        sampling_requires_reasoning_off=True,
        thinking_top_p_min=DEEPSEEK_THINKING_TOP_P_MIN if slug == "deepseek-flash" else None,
        vision=vision,
        chat_image_input=vision,
    )


def deepseek_sampling(slug: str, effort: str | None, values: dict[str, float | int]) -> dict[str, float | int]:
    if deepseek_wire_effort(effort) == "none":
        fields = (*_PENALTIES, "top_p") if slug == "deepseek-v4-pro" else _PENALTIES
        return {field: values[field] for field in fields if field in values}
    if slug == "deepseek-flash" and DEEPSEEK_THINKING_TOP_P_MIN <= values.get("top_p", 0) <= 1:
        return {"top_p": values["top_p"]}
    return {}
