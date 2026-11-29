"""Documented controls for exact OpenAI Chat Completions model IDs."""

import re
from dataclasses import dataclass

from backend.response_events import ModelCapabilities

_STANDARD_EFFORT = ("low", "medium", "high")
_EXTENDED_EFFORT = (*_STANDARD_EFFORT, "extra_high")
_LARGE_EFFORT = (*_EXTENDED_EFFORT, "max")
_TEXT_SAMPLING = ("top_p", "frequency_penalty", "presence_penalty")


@dataclass(frozen=True)
class OpenAIChatProfile:
    context_window: int
    max_output_tokens: int
    reasoning_efforts: tuple[str, ...] = ()
    sampling: tuple[str, ...] = ()
    sampling_requires_reasoning_off: bool = False
    reasoning_off_by_default: bool = False
    chat_tools: bool | None = None
    chat_audio_input: bool = False
    chat_audio_output: bool = False

    def sampling_available(self, effort: str | None) -> bool:
        if not self.sampling:
            return False
        if not self.sampling_requires_reasoning_off:
            return True
        return effort == "off" or (effort not in self.reasoning_efforts and self.reasoning_off_by_default)

    def wire_effort(self, effort: str | None) -> str | None:
        if effort in self.reasoning_efforts:
            return {"off": "none", "extra_high": "xhigh"}.get(effort, effort)
        return None

    def capabilities(self, current: ModelCapabilities | None = None) -> ModelCapabilities:
        capabilities = current or ModelCapabilities()
        overrides = {
            "reasoning": bool(self.reasoning_efforts),
            "reasoning_efforts": list(self.reasoning_efforts),
            "temperature_adjustable": bool(self.sampling),
            "max_tokens_adjustable": True,
            "max_output_tokens": self.max_output_tokens,
            "sampling_parameters": list(self.sampling),
            "sampling_requires_reasoning_off": self.sampling_requires_reasoning_off,
            "reasoning_off_by_default": self.reasoning_off_by_default,
            "chat_audio_input": self.chat_audio_input,
            "chat_audio_output": self.chat_audio_output,
        }
        if self.chat_tools is not None:
            overrides["tools"] = self.chat_tools
        return capabilities.model_copy(update=overrides)


def _thinking(
    context: int, output: int, efforts: tuple[str, ...], *, allows_off: bool = False,
    off_by_default: bool = False, chat_tools: bool | None = None,
) -> OpenAIChatProfile:
    return OpenAIChatProfile(
        context, output, (*efforts, "off") if allows_off else efforts,
        ("top_p",) if allows_off else (),
        sampling_requires_reasoning_off=allows_off, reasoning_off_by_default=off_by_default,
        chat_tools=chat_tools,
    )


_GPT6_ALWAYS_THINKS = _thinking(1_050_000, 128_000, _LARGE_EFFORT, chat_tools=False)
_GPT6_CAN_DISABLE_THINKING = _thinking(1_050_000, 128_000, _LARGE_EFFORT, allows_off=True, chat_tools=False)
_GPT56 = _thinking(1_050_000, 128_000, _LARGE_EFFORT, allows_off=True)
_GPT54 = _thinking(1_050_000, 128_000, _EXTENDED_EFFORT, allows_off=True, off_by_default=True)
_GPT4_1 = OpenAIChatProfile(1_047_576, 32_768, sampling=_TEXT_SAMPLING)
_ORIGINAL_GPT5 = _thinking(400_000, 128_000, ("minimal", *_STANDARD_EFFORT))
_PROFILES = {
    "gpt-6-astra": _GPT6_ALWAYS_THINKS,
    "gpt-6.1-sol": _GPT6_ALWAYS_THINKS,
    "gpt-6.1-terra": _GPT6_CAN_DISABLE_THINKING,
    "gpt-6-sol": _GPT6_CAN_DISABLE_THINKING,
    "gpt-6-luna": _GPT6_CAN_DISABLE_THINKING,
    "gpt-5.6": _GPT56,
    "gpt-5.6-sol": _GPT56,
    "gpt-5.6-terra": _GPT56,
    "gpt-5.6-luna": _GPT56,
    "gpt-5.5": _thinking(1_050_000, 128_000, _EXTENDED_EFFORT, allows_off=True),
    "gpt-5.4": _GPT54,
    "gpt-5.4-mini": _thinking(400_000, 128_000, _EXTENDED_EFFORT, allows_off=True, off_by_default=True),
    "gpt-5.2": _thinking(400_000, 128_000, _EXTENDED_EFFORT, allows_off=True, off_by_default=True),
    "gpt-5": _ORIGINAL_GPT5,
    "gpt-5-mini": _ORIGINAL_GPT5,
    "gpt-5-nano": _ORIGINAL_GPT5,
    "gpt-4.1": _GPT4_1,
    "gpt-4.1-mini": _GPT4_1,
    "gpt-4.1-nano": _GPT4_1,
    "gpt-audio-1.5": OpenAIChatProfile(128_000, 16_384, chat_tools=True, chat_audio_input=True, chat_audio_output=True),
}

_DATED_SNAPSHOT = re.compile(r"-\d{4}-\d{2}-\d{2}$")


def openai_chat_profile(model_id: str) -> OpenAIChatProfile | None:
    name = model_id.removeprefix("openai::").removeprefix("openai/")
    return _PROFILES.get(_DATED_SNAPSHOT.sub("", name))
