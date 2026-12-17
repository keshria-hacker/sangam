"""backend/artifact_recipe.py — generation recipes (provenance) for generated media.

P3-36 (#79 ComfyUI, ADAPT, ideas only — no ComfyUI code): Sangam is a
workspace, not a media engine, so there is no diffusion engine or node
graph here. What this module adds is the provenance mechanism — the
analogue of dragging a ComfyUI output back onto the canvas: every image
Sangam generates records its recipe (prompt, model/engine, seed,
parameters, source run) as structured metadata on the media row, and
"Re-run" / "Vary" re-execute that recipe through the existing
``generate_images`` seam.

Placement (D-P336-3): the recipe lives on the disk media sidecar JSON
(``save_media_file``) and rides in ``MediaAttachment.recipe`` — ONE
provenance store, not two. Chat-generated-media DB blobs carry no
recipe: the blob bytes must never be altered and the provider-native
stream that produces a blob carries no prompt/model/seed at all, so a
blob's recipe is genuinely unknown (never invented). Tool-generated
chat images DO carry one, because the same image is also saved through
``generate_images`` → ``save_media_file`` and its disk attachment (with
the recipe) is what lands in the message's ``media_json``.

A missing/unknown field is recorded as ``None`` and displayed as
"unknown" — never invented. ``recipe_from_dict`` is tolerant: a
sidecar written before this batch, or a hand-edited one, yields
``None`` (unknown recipe) instead of raising.
"""
from __future__ import annotations

from pydantic import BaseModel, Field


class ArtifactRecipe(BaseModel):
    """How one generated media artifact was made.

    ``prompt`` is the raw prompt as the caller gave it (pre style
    enhancement / wildcard expansion), so re-running the recipe
    reproduces the same pipeline. ``model`` is the engine name for the
    configured engine (``openai`` / ``local-diffusion`` / a test
    engine) or the OpenRouter model slug for hosted generation;
    ``engine`` says which seam produced it (``configured`` |
    ``openrouter``). ``parameters`` holds the remaining generation
    inputs (style, size, sampler, scheduler, steps, cfg, sharpness,
    clip_skip, loras, embeddings, performance, wildcard seed/order)
    with only the values that were actually set — anything absent is
    unknown, not defaulted. ``source_run_id`` is the media job /
    pipeline run that produced the artifact when one exists;
    ``source_media_id`` links a re-run / vary back to the artifact it
    was derived from.
    """

    kind: str = "image"
    prompt: str | None = None
    model: str | None = None
    engine: str | None = None
    seed: int | None = None
    parameters: dict = Field(default_factory=dict)
    source_run_id: str | None = None
    source_media_id: str | None = None

    def display_lines(self) -> list[tuple[str, str]]:
        """Human-readable (label, value) rows; unknowns read "unknown"."""
        params = self.parameters or {}
        extra = ", ".join(
            f"{key}: {_display_value(value)}"
            for key, value in sorted(params.items())
            if value is not None and key not in {"style", "size"}
        )
        rows = [
            ("Prompt", self.prompt or "unknown"),
            ("Model", self.model or "unknown"),
            ("Engine", self.engine or "unknown"),
            ("Seed", str(self.seed) if self.seed is not None else "unknown"),
            ("Style", str(params.get("style")) if params.get("style") else "unknown"),
            ("Size", str(params.get("size")) if params.get("size") else "unknown"),
            ("Parameters", extra or "unknown"),
        ]
        if params.get("operations"):
            rows.append(("Operations", " → ".join(
                str(step.get("op", "?")) for step in params["operations"]
                if isinstance(step, dict))))
        if params.get("voice"):
            rows.append(("Voice", str(params["voice"])))
        if self.source_media_id:
            rows.append(("Derived from", self.source_media_id))
        if self.source_run_id:
            rows.append(("Source run", self.source_run_id))
        return rows


def _display_value(value) -> str:
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, list):
        return ", ".join(str(item) for item in value) if value else "none"
    if isinstance(value, dict):
        return ", ".join(f"{k}={v}" for k, v in sorted(value.items())) if value else "none"
    return str(value)


def _scrubbed(value):
    """P39: a recipe is a durable sidecar returned with the media —
    a labelled secret in a prompt/instruction/parameter must not
    persist there (image-prompt precedent, P38). Lazy import:
    run_history is heavy and this module is schema-level."""
    from .run_history import scrub_replay_value  # noqa: PLC0415

    return scrub_replay_value(value)


def build_image_recipe(  # noqa: PLR0913 — one builder call, all recipe inputs named; a params object would hide them
    prompt: str | None,
    *,
    engine: str | None = None,
    model: str | None = None,
    seed: int | None = None,
    parameters: dict | None = None,
    source_run_id: str | None = None,
    source_media_id: str | None = None,
) -> ArtifactRecipe:
    """Build the recipe for one image generation from its call inputs.

    Only values the caller actually supplied are recorded; everything
    else stays ``None`` (unknown) — the recipe never invents a seed,
    a model, or a parameter the generation did not use.
    """
    params = _scrubbed({k: v for k, v in (parameters or {}).items()
                        if v is not None})
    return ArtifactRecipe(
        kind="image",
        prompt=_scrubbed((prompt or "").strip()) or None,
        model=model,
        engine=engine,
        seed=seed,
        parameters=params,
        source_run_id=source_run_id,
        source_media_id=source_media_id,
    )


def recipe_from_dict(data) -> ArtifactRecipe | None:
    """Parse a stored recipe dict; ``None`` when there is no recipe.

    Tolerant by design: a pre-batch sidecar has no ``recipe`` key and
    a malformed one must not break loading the attachment — both read
    as "recipe unknown", never as an invented recipe.
    """
    if not isinstance(data, dict) or not data:
        return None
    try:
        return ArtifactRecipe.model_validate(data)
    except Exception:  # noqa: BLE001 — a bad stored recipe is unknown, not fatal
        return None


def build_audio_recipe(  # noqa: PLR0913 — text + keyword-only voice/engine options
    text: str | None,
    *,
    voice: str | None = None,
    engine: str | None = None,
    parameters: dict | None = None,
    source_run_id: str | None = None,
    source_media_id: str | None = None,
) -> ArtifactRecipe:
    """Recipe for synthesized audio (P3-76, D-P3-76-3): the spoken
    text is the prompt, voice/engine are recorded as supplied —
    unknowns stay None, never invented."""
    params = _scrubbed({k: v for k, v in (parameters or {}).items()
                        if v is not None})
    if voice:
        params.setdefault("voice", voice)
    return ArtifactRecipe(
        kind="audio",
        prompt=_scrubbed((text or "").strip()) or None,
        model=voice,
        engine=engine,
        parameters=params,
        source_run_id=source_run_id,
        source_media_id=source_media_id,
    )


def build_image_op_recipe(  # noqa: PLR0913 — operation + keyword-only chain options
    operation: str,
    *,
    method: str | None = None,
    arguments: dict | None = None,
    source_sha256: str | None = None,
    prompt: str | None = None,
    source_media_id: str | None = None,
    previous: ArtifactRecipe | dict | None = None,
) -> ArtifactRecipe:
    """Recipe for a derived image (P3-76): record the operation chain.

    ``previous`` (the source image's recipe, when known) contributes
    its chain so derived-of-derived keeps full provenance; a derived
    upload with no prior recipe records only this operation and the
    source hash — no invented prompt/model/seed.
    """
    chain: list[dict] = []
    prev = recipe_from_dict(previous) if isinstance(previous, dict) else previous
    if prev is not None:
        chain.extend(_scrubbed((prev.parameters or {}).get("operations") or []))
    step = {"op": operation}
    if method:
        step["method"] = method
    args = _scrubbed({k: v for k, v in (arguments or {}).items()
                      if v is not None})
    if args:
        step["arguments"] = args
    chain.append(step)
    params: dict = {"operations": chain}
    if source_sha256:
        params["source_sha256"] = source_sha256
    return ArtifactRecipe(
        kind="image",
        prompt=_scrubbed((prompt or "").strip())
        or (_scrubbed(prev.prompt) if prev and prev.prompt else None),
        model=prev.model if prev else None,
        engine=method or (prev.engine if prev else None),
        seed=prev.seed if prev else None,
        parameters=params,
        source_media_id=source_media_id or (prev.source_media_id if prev else None),
    )
