"""backend/vision/multimodal.py — per-part capability validation for a
multimodal message (D-VIS-5).

Pure function over caller-supplied data: a message's parts and a
model's recorded capability flags (``ModelCapabilities``). Nothing
here calls a provider or invents a capability.

- ``text`` needs no capability and is always supported.
- ``image`` needs ``chat_image_input``; ``audio`` needs
  ``chat_audio_input``.
- ``video`` has NO capability flag in ``ModelCapabilities`` — no
  chat model in the catalog advertises video input — so it is
  reported unsupported, with the reason naming the local
  frame-analysis path (media job ``video_frames`` / ``video_summary``)
  instead of a model.
- An unknown part kind is reported unsupported, never silently
  dropped.
"""
from __future__ import annotations

from typing import Any

#: Part kind -> the ModelCapabilities flag that covers it. ``video``
#: is deliberately absent: no flag exists for it (see module docstring).
PART_CAPABILITY: dict[str, str] = {
    "image": "chat_image_input",
    "audio": "chat_audio_input",
}

#: Boolean capability flags on ModelCapabilities, used to validate a
#: caller's requested capabilities (routing select). Kept as a literal
#: list so validation never depends on a provider catalog being loaded.
KNOWN_CAPABILITY_FLAGS: tuple[str, ...] = (
    "streaming",
    "tools",
    "chart_tools",
    "reasoning",
    "vision",
    "chat_image_input",
    "chat_image_output",
    "chat_audio_input",
    "chat_audio_output",
    "documents",
    "citations",
    "structured_output",
)


def capabilities_dict(capabilities: Any) -> dict[str, Any]:
    """Normalize a capabilities object (dict, pydantic model, or None)
    to a plain dict of flags."""
    if capabilities is None:
        return {}
    if isinstance(capabilities, dict):
        return dict(capabilities)
    if hasattr(capabilities, "model_dump"):
        try:
            dumped = capabilities.model_dump()
            return dumped if isinstance(dumped, dict) else {}
        except Exception:  # noqa: BLE001 — a broken capabilities object is "no flags"
            return {}
    return {k: getattr(capabilities, k) for k in KNOWN_CAPABILITY_FLAGS
            if hasattr(capabilities, k)}


def validate_parts(parts: list[dict[str, Any]] | None,
                   capabilities: Any) -> dict[str, Any]:
    """Check each message part against a model's recorded capabilities.

    Returns ``{parts: [{kind, supported, reason, needs}],
    routable, missing_capabilities}``. ``routable`` is False when any
    part is unsupported; ``missing_capabilities`` lists the flags the
    model would need, deduplicated, in first-seen order.
    """
    caps = capabilities_dict(capabilities)
    checked: list[dict[str, Any]] = []
    missing: list[str] = []
    for part in parts or []:
        kind = part.get("kind") if isinstance(part, dict) else None
        if kind == "text":
            checked.append({"kind": "text", "supported": True,
                            "reason": "Plain text needs no capability.",
                            "needs": None})
        elif kind in PART_CAPABILITY:
            flag = PART_CAPABILITY[kind]
            supported = caps.get(flag) is True
            checked.append({
                "kind": kind, "supported": supported,
                "reason": (f"Model supports {flag}."
                           if supported else
                           f"Model does not advertise {flag}."),
                "needs": flag,
            })
            if not supported and flag not in missing:
                missing.append(flag)
        elif kind == "video":
            checked.append({
                "kind": "video", "supported": False,
                "reason": ("No model capability flag covers video input; "
                           "use local frame analysis instead "
                           "(media job video_frames / video_summary)."),
                "needs": None,
            })
        else:
            checked.append({"kind": kind, "supported": False,
                            "reason": f"Unknown part kind: {kind!r}.",
                            "needs": None})
    return {
        "parts": checked,
        "routable": all(p["supported"] for p in checked),
        "missing_capabilities": missing,
    }
