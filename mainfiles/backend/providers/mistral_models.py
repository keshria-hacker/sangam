"""Published native Chat controls for selected Mistral model families."""

from dataclasses import dataclass

from ..response_events import ModelCapabilities

MISTRAL_SAMPLING_PARAMETERS = ("top_p", "top_k", "frequency_penalty", "presence_penalty")


@dataclass(frozen=True)
class MistralChatProfile:
    context_window: int
    efforts: tuple[str, ...]

    def wire_effort(self, effort: str | None) -> str | None:
        if effort == "off" and effort in self.efforts:
            return "none"
        return effort if effort in self.efforts else None


_SMALL_MEDIUM = MistralChatProfile(256_000, ("high", "off"))
_LARGE = MistralChatProfile(1_000_000, ("low", "medium", "high"))
_PROFILES = {
    "mistral-small-2603": _SMALL_MEDIUM,
    "mistral-small-4-0-26-03": _SMALL_MEDIUM,
    "mistral-small-latest": _SMALL_MEDIUM,
    "mistral-medium-3-5": _SMALL_MEDIUM,
    "mistral-medium-3-5-26-04": _SMALL_MEDIUM,
    "mistral-medium-latest": _SMALL_MEDIUM,
    "mistral-large-4": _LARGE,
    "mistral-large-4-0": _LARGE,
    "mistral-large": _LARGE,
    "mistral-large-latest": _LARGE,
}


def mistral_chat_slug(model_id: str) -> str:
    return model_id.removeprefix("mistral::").removeprefix("mistral/")


def mistral_chat_profile(model_id: str) -> MistralChatProfile | None:
    return _PROFILES.get(mistral_chat_slug(model_id))


def mistral_chat_capabilities(
    model_id: str, capabilities: ModelCapabilities, *, published_chat: bool = False,
) -> ModelCapabilities:
    profile = mistral_chat_profile(model_id)
    return capabilities.model_copy(update={
        "tools": False,
        "reasoning": profile is not None,
        "reasoning_efforts": list(profile.efforts) if profile else [],
        "temperature_adjustable": profile is not None,
        "max_tokens_adjustable": profile is not None or published_chat,
        "sampling_parameters": list(MISTRAL_SAMPLING_PARAMETERS) if profile else [],
        "greedy_requires_full_top_p": profile is not None,
    })
