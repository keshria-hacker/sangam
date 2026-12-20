"""
image_gen/service.py — high-level image generation over the engine registry.

Generates images, applies local diffusion-inspired style enhancement, and persists
results through the media pipeline so they render in chat like any image
attachment. Engine resolution is cached per process; failures surface as
ImageGenError with actionable messages.
"""
from __future__ import annotations

import logging

from ..artifact_recipe import build_image_recipe
from ..config import settings
from ..schemas import MediaAttachment
from .engines import (
    PromptControls,
    UnsupportedImageControl,
    describe_prompt_controls,
    describe_image_engines,
    resolve_image_engine,
)
from .styles import enhance_prompt, list_styles, prepare_prompt
from ..feature_flags import is_enabled

logger = logging.getLogger(__name__)


class ImageGenError(RuntimeError):
    """An image generation failure the user can act on."""


_engine = None
_engine_resolved = False


def reset_image_gen_for_testing() -> None:
    global _engine, _engine_resolved
    _engine = None
    _engine_resolved = False


def _get_engine() -> object | None:
    global _engine, _engine_resolved
    if not _engine_resolved:
        _engine = resolve_image_engine(settings.IMAGE_GEN_ENGINE)
        _engine_resolved = True
        logger.info("image-gen engine: %s", getattr(_engine, "name", None))
    return _engine


def describe_image_recipient() -> dict[str, str] | None:
    """Per-call recipient record for the image engine (SG-0139, D-SN-14).

    Resolves through the SAME ``_get_engine()`` that ``generate_images``
    uses, so the recorded recipient is the engine the prompt is
    actually passed to — never invented. Returns
    ``{"provider", "engine", "endpoint"}`` or None when no engine
    resolves. Provider: ``local`` for ``local-diffusion``; for the
    OpenAI engine ``openai`` when the configured base host is
    ``api.openai.com`` and ``openai-compatible`` otherwise, with the
    base host as ``endpoint``.
    """
    from urllib.parse import urlparse

    engine = _get_engine()
    if engine is None:
        return None
    name = getattr(engine, "name", None) or "unknown"
    if name == "local-diffusion":
        return {"provider": "local", "engine": name, "endpoint": "local"}
    if name == "openai":
        base = (settings.IMAGE_OPENAI_BASE_URL or "").strip()
        host = urlparse(base).hostname if base else ""
        provider = "openai" if host == "api.openai.com" else "openai-compatible"
        return {"provider": provider, "engine": name, "endpoint": host or base or "unconfigured"}
    return {"provider": "unknown", "engine": name, "endpoint": "unknown"}


def generate_images(
    prompt: str,
    style: str | None = None,
    size: str | None = None,
    n: int = 1,
    controls: PromptControls | dict | None = None,
    performance: str | None = None,
    wildcards_dir=None,
    wildcard_seed: int | None = None,
    wildcard_in_order: bool = False,
    wildcard_words: dict[str, list[str]] | None = None,
    *,
    owner_id: str | None = None,
    source_run_id: str | None = None,
    source_media_id: str | None = None,
) -> list[MediaAttachment]:
    """Generate n images; returns saved media attachments. Raises ImageGenError.

    P3-36: every attachment this saves carries its generation recipe
    (raw prompt, engine/model, seed, parameters, source run / source
    media) in ``MediaAttachment.recipe`` and in the disk sidecar — this
    is the single capture point, so the chat tool, the image route,
    media jobs and the media pipeline all record the recipe without
    each caller repeating it. ``source_run_id`` is the media job /
    pipeline run that asked for the generation (None = unknown);
    ``source_media_id`` links a re-run / vary back to the artifact it
    was derived from. Anything the caller did not supply stays
    unknown in the recipe, never invented.

    local diffusion controls (Wave-2): ``controls`` may be a PromptControls or a
    plain dict with its fields. Preprocessing order is local diffusion order:
    wildcards expand first, then style enhancement, then prompt-weight
    parsing. Wildcard expansion is pure text substitution and works on
    any engine; prompt weights are honoured only by engines whose
    supported_controls include the local diffusion set — on any other engine a
    prompt carrying a non-1.0 weight raises UnsupportedImageControl
    (422 at the route) instead of silently dropping the emphasis.
    Unknown engines (no supported_controls attribute, e.g. test doubles)
    are treated as supporting controls only when they accept a
    ``controls`` keyword; otherwise the control request is a 422.
    """
    from ..api_routes.media_routes import save_media_file

    prompt = (prompt or "").strip()
    if not prompt:
        raise ImageGenError("Empty prompt.")
    n = max(1, min(int(n or 1), settings.IMAGE_MAX_IMAGES))
    size = size or settings.IMAGE_DEFAULT_SIZE

    if isinstance(controls, dict):
        from .engines import LoRARef

        controls = PromptControls(
            sampler=controls.get("sampler"), scheduler=controls.get("scheduler"),
            steps=controls.get("steps"), cfg=controls.get("cfg"),
            seed=controls.get("seed"), sharpness=controls.get("sharpness"),
            clip_skip=controls.get("clip_skip"),
            loras=[LoRARef(**l) if isinstance(l, dict) else l
                   for l in (controls.get("loras") or [])],
            embeddings=list(controls.get("embeddings") or []),
        )
    if performance is not None:
        from .styles import PERFORMANCE_PRESETS
        if performance not in PERFORMANCE_PRESETS:
            raise ImageGenError(
                f"Unknown performance preset: {performance!r} "
                f"(use one of {sorted(PERFORMANCE_PRESETS)}).")
        if controls is None:
            controls = PromptControls(
                steps=PERFORMANCE_PRESETS[performance]["steps"])
        elif getattr(controls, "steps", None) is None:
            controls.steps = PERFORMANCE_PRESETS[performance]["steps"]
    if controls is not None:
        controls.validate()

    engine = _get_engine()
    if engine is None:
        # P51B10-B: this refusal named the env var
        # (IMAGE_OPENAI_API_KEY) — batch 8/9 cleaned the
        # status surfaces, this customer-facing 503 still
        # leaked it (same string in image_routes/image_ops).
        raise ImageGenError(
            "No image engine available — image making is not set up "
            "on this Sangam yet, so nothing was made. It needs "
            "an image model: an OpenAI image key "
            "in Image settings, a "
            "local image server, or local diffusion. Set one "
            "up, then try again."
        )
    expanded, plain, segments = prepare_prompt(
        prompt, wildcards_dir=wildcards_dir, seed=wildcard_seed,
        in_order=wildcard_in_order, wordlists=wildcard_words)
    weighted = [(t, w) for t, w in segments if w != 1.0]
    positive, negative = enhance_prompt(expanded, style)
    # enhance_prompt appends style/quality suffixes after the user text;
    # weights were parsed from the expanded user prompt, so re-derive the
    # plain positive text by stripping weight syntax from the styled text.
    from .styles import parse_prompt_weights as _parse_weights

    plain_positive, _ = _parse_weights(positive)
    if controls is not None:
        controls.prompt_weights = segments
    if weighted:
        supported = getattr(engine, "supported_controls", None)
        if supported is not None and not supported:
            raise UnsupportedImageControl(
                "Prompt weights (word:1.3) are not supported by the "
                f"{getattr(engine, 'name', 'selected')} engine; use the local diffusion "
                "engine or remove the weights.")
    try:
        import inspect as _inspect

        kwargs: dict = {}
        if controls is not None:
            params = _inspect.signature(engine.generate).parameters  # type: ignore[union-attr]
            if "controls" in params or any(
                    p.kind == _inspect.Parameter.VAR_KEYWORD for p in params.values()):
                kwargs["controls"] = controls
            else:
                raise UnsupportedImageControl(
                    f"The {getattr(engine, 'name', 'selected')} engine does not "
                    "accept local diffusion controls.")
        results = engine.generate(plain_positive, negative, size, n, **kwargs)  # type: ignore[union-attr]
    except UnsupportedImageControl:
        raise
    except ImageGenError:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.warning("image generation failed: %s", exc)
        raise ImageGenError(f"Image generation failed: {exc}") from exc

    attachments: list[MediaAttachment] = []
    # P3-36: the recipe is built from the call's own inputs (raw
    # prompt, resolved engine, normalised controls) and saved with
    # every attachment, so re-run / vary can replay it exactly.
    parameters: dict = {"style": style, "size": size}
    if controls is not None:
        parameters.update({
            "sampler": controls.sampler, "scheduler": controls.scheduler,
            "steps": controls.steps, "cfg": controls.cfg,
            "sharpness": controls.sharpness, "clip_skip": controls.clip_skip,
            "loras": [{"name": lora.name, "weight": lora.weight}
                      for lora in (controls.loras or [])] or None,
            "embeddings": list(controls.embeddings or []) or None,
        })
    if performance is not None:
        parameters["performance"] = performance
    if wildcard_seed is not None:
        parameters["wildcard_seed"] = wildcard_seed
    if wildcard_in_order:
        parameters["wildcard_in_order"] = True
    recipe = build_image_recipe(
        prompt, engine="configured",
        model=getattr(engine, "name", None) or "unknown",
        seed=controls.seed if controls is not None else None,
        parameters=parameters,
        source_run_id=source_run_id, source_media_id=source_media_id,
    )
    for i, img in enumerate(results[:n]):
        ext = "png" if "png" in img.mime_type else "jpg"
        attachments.append(
            save_media_file(img.data, f"generated_{i + 1}.{ext}", img.mime_type,
                            owner_id=owner_id, recipe=recipe)
        )
    if not attachments:
        raise ImageGenError("The engine returned no images.")
    return attachments


def image_status() -> dict:
    """Status payload for GET /api/image/status."""
    engine = _get_engine()
    return {
        "enabled": is_enabled("image_gen"),
        "engine": getattr(engine, "name", None),
        "engines": describe_image_engines(),
        "styles": list_styles(),
        "max_images": settings.IMAGE_MAX_IMAGES,
        "prompt_controls": describe_prompt_controls(),
        "admin": image_admin(),
    }


def image_admin() -> dict:
    """Images-admin surface (P8-MISC-1): generation enable/engine/
    model/size/steps defaults, edit engine, prompt generation.
    Values are operator settings (env), reported honestly — changing
    them is a settings/env action, not a silent runtime mutation.
    Keys are never returned, only whether one is set."""
    engine = _get_engine()
    return {
        "enabled": is_enabled("image_gen"),
        "engine_setting": settings.IMAGE_GEN_ENGINE,
        "engine_resolved": getattr(engine, "name", None),
        "engines": describe_image_engines(),
        "model": settings.IMAGE_OPENAI_MODEL,
        "comfyui_checkpoint": settings.IMAGE_COMFYUI_CHECKPOINT,
        "default_size": settings.IMAGE_DEFAULT_SIZE,
        "default_steps": settings.IMAGE_DEFAULT_STEPS,
        "max_images": settings.IMAGE_MAX_IMAGES,
        "edit_engine": settings.IMAGE_EDIT_ENGINE or settings.IMAGE_GEN_ENGINE,
        "prompt_generation": {
            "expand_prompt": True,
            "styles": len(list_styles()),
            "note": "expand_prompt + style presets rewrite the prompt "
                    "before generation; original is kept in the sidecar.",
        },
        "openai_key_set": bool(settings.IMAGE_OPENAI_API_KEY),
        "note": ("Engines: openai (OpenAI/Gemini-compatible endpoint), "
                 "comfyui, a1111, local-diffusion (experimental), "
                 "openrouter hosted per-request. Local servers are "
                 "user-run; Sangam installs none."),
    }


def generate_images_with_sidecar(prompt: str, style: str | None = None,
                                 size: str | None = None, n: int = 1,
                                 controls=None, performance: str | None = None,
                                 expand_prompt: bool = False, **kwargs):
    """Generate + a generation metadata sidecar stored alongside the
    result (engine, sampler, scheduler, steps, CFG, seed, style,
    original vs expanded prompt). The sidecar describes what was
    requested and run; it is returned with the response and is also
    what the media-pipeline stage panel shows per asset."""
    from .styles import PERFORMANCE_PRESETS, expand_prompt as _expand
    expansion = _expand(prompt, style) if expand_prompt else None
    attachments = generate_images(prompt, style=style, size=size, n=n,
                                  controls=controls, performance=performance,
                                  **kwargs)
    engine = _get_engine()
    ctrl = controls
    if isinstance(ctrl, dict):
        steps = ctrl.get("steps")
        if steps is None and performance in PERFORMANCE_PRESETS:
            steps = PERFORMANCE_PRESETS[performance]["steps"]
        sidecar_ctrl = {"sampler": ctrl.get("sampler"),
                        "scheduler": ctrl.get("scheduler"), "steps": steps,
                        "cfg": ctrl.get("cfg"), "seed": ctrl.get("seed"),
                        "clip_skip": ctrl.get("clip_skip")}
    elif ctrl is not None:
        sidecar_ctrl = {"sampler": ctrl.sampler, "scheduler": ctrl.scheduler,
                        "steps": ctrl.steps, "cfg": ctrl.cfg, "seed": ctrl.seed,
                        "clip_skip": ctrl.clip_skip}
    else:
        sidecar_ctrl = {"sampler": None, "scheduler": None,
                        "steps": PERFORMANCE_PRESETS[performance]["steps"]
                        if performance in PERFORMANCE_PRESETS else None,
                        "cfg": None, "seed": None, "clip_skip": None}
    sidecar = {"engine": getattr(engine, "name", None),
               "performance": performance, "style": style, **sidecar_ctrl,
               "expansion": expansion}
    return attachments, sidecar
