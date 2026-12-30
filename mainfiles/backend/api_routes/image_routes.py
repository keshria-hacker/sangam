"""
api_routes/image_routes.py — image generation API.

Gated end-to-end by FEATURE_IMAGE_GEN (the frontend hides image UI when off).
Generated images persist through the media pipeline and return as
MediaAttachments, so they render in chat like any image.

P38-AUTO-AGENT: image-prompt/describe/caption claimed + reserved.
P39-AUTO-AGENT: the remaining siblings — vary/upscale/inpaint/
outpaint/remove-background (ImageOpIn already carried a key these
routes ignored), edit, generate and media rerun/vary — now claim
the intent too. Engine spend reserves on the token axis (price
unknown, never invented) before claiming; local fallbacks (Pillow
upscale/remove-background, instruction edit) claim without a
reservation so a corrupt cap never blocks free local work.
Pre-effect refusals (no/unsupported engine, missing mask/prompt,
unmapped edit, hosted recipe without its key) burn no intent.
Prompts/instructions are scrubbed in durable recipes/records.
Compare/analyze are deterministic: bounded, never claimed.
"""
from __future__ import annotations

import base64
import hashlib
import re

from fastapi import Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field, StrictBool, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from .. import llm
from backend.artifact_recipe import build_image_op_recipe, build_image_recipe
from ..auth import get_current_user
from backend.config import settings
from ..database import get_db
from ..feature_flags import is_enabled
from ..image_gen import ImageGenError, generate_images, image_status
from ..image_gen import openrouter as hosted_images
from ..image_gen.engines import PromptControls, LoRARef, UnsupportedImageControl
from ..image_ops import (
    UnsupportedOp,
    compare_images,
    edit_by_instruction,
    image_prompt,
    image_prompt_multi,
    inpaint,
    outpaint,
    remove_background,
    upscale,
    vary,
)
from .. import image_ops as _image_ops
from ..run_history import scrub_replay_value
from ..single_call_once import KeyedIn, run_single_call_once
from .common import router
from ..media_store import load_media_attachment, save_media_file


def _require_image_gen() -> None:
    if not is_enabled("image_gen"):
        raise HTTPException(status_code=404, detail="Image making is turned off in this Sangam. Turn on Image generation in Settings, then try again. Nothing was made.")


class LoRAIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    weight: float = Field(default=1.0, ge=-2.0, le=2.0)  # local diffusion LoRA clamp


class ImageGenIn(KeyedIn):
    prompt: str = Field(min_length=1, max_length=2000)
    style: str | None = None
    size: str | None = Field(default=None, pattern=r"^\d+x\d+$")
    n: int = Field(default=1, ge=1, le=4)
    openrouter_model: str | None = Field(default=None, max_length=200, pattern=hosted_images.MODEL_SLUG_PATTERN)
    # local diffusion diffusion controls — honoured only by the local diffusion engine;
    # any requested control on another engine returns 422, never a fake.
    sampler: str | None = None
    scheduler: str | None = None
    steps: int | None = Field(default=None, ge=1, le=150)
    cfg: float | None = Field(default=None, ge=0.0, le=30.0)
    seed: int | None = None
    sharpness: float | None = Field(default=None, ge=0.0, le=30.0)
    clip_skip: int | None = Field(default=None, ge=1, le=12)
    loras: list[LoRAIn] = Field(default_factory=list)
    embeddings: list[str] = Field(default_factory=list)
    # Inline wildcard wordlists for __name__ expansion (file-based
    # expansion lives in the service layer via wildcards_dir).
    wildcard_words: dict[str, list[str]] | None = None
    wildcard_seed: int | None = None
    wildcard_in_order: bool = False
    # Batch 11: Performance preset (quality/speed/extreme/lightning/hyper)
    # as an engine-parameter bundle, and explicit prompt expansion.
    performance: str | None = None
    expand_prompt: bool = False
    metadata: bool = False
    # P7-3: confirm past an "ask" budget cap (see budgets.py D-P73-4).
    budget_confirmed: StrictBool = False  # FIX45-B


@router.get("/image/status")
async def get_image_status(
    response: Response,
    openrouter_key: str | None = Header(default=None, alias="X-OpenRouter-API-Key"),
):
    """Engine availability, style presets and the requested hosted image catalog."""
    _require_image_gen()
    status = image_status()
    if openrouter_key is not None:
        try:
            status["openrouter_image_models"] = await hosted_images.list_image_models(
                hosted_images.validate_key(openrouter_key)
            )
        except hosted_images.OpenRouterImageError as exc:
            raise HTTPException(status_code=exc.status, detail=scrub_replay_value(str(exc))) from None
        response.headers["Cache-Control"] = "no-store"
    return status


async def _generate_hosted_image(payload: ImageGenIn, key: str | None, owner_id: str,
                               source_media_id: str | None = None,
                               source_run_id: str | None = None):
    if not payload.openrouter_model:
        raise HTTPException(status_code=422, detail="Choose an OpenRouter image model.")
    if not payload.prompt.strip():
        raise HTTPException(status_code=422, detail="Describe the image first.")
    extra = payload.model_dump(exclude_defaults=True, exclude={"prompt", "openrouter_model", "idempotency_key"})
    if extra:
        raise HTTPException(status_code=422, detail="OpenRouter Image Studio requests accept a prompt and one image.")
    try:
        image, extension, cost = await hosted_images.generate_image(
            hosted_images.validate_key(key), payload.openrouter_model, payload.prompt.strip()
        )
    except hosted_images.OpenRouterImageError as exc:
        raise HTTPException(status_code=exc.status, detail=scrub_replay_value(str(exc))) from None
    attachment = await run_in_threadpool(
        save_media_file, image.data, f"openrouter.{extension}", image.mime_type, owner_id=owner_id,
        recipe=build_image_recipe(
            payload.prompt, engine="openrouter", model=payload.openrouter_model,
            source_media_id=source_media_id, source_run_id=source_run_id,
        ),
    )
    sidecar = {"engine": "openrouter", "model": payload.openrouter_model}
    if cost is not None:
        sidecar["cost_usd"] = cost
    return [attachment], sidecar


@router.get("/image/admin")
async def get_image_admin(current_user=Depends(get_current_user)):
    """Images-admin: enable/engine/model/size/steps/edit engine/
    prompt generation (operator settings, keys never returned)."""
    _require_image_gen()
    from ..image_gen.service import image_admin
    return image_admin()


@router.post("/image/generate")
async def generate_image_endpoint(
    payload: ImageGenIn,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
    openrouter_key: str | None = Header(default=None, alias="X-OpenRouter-API-Key"),
):
    """Generate images; returns saved media attachments."""
    _require_image_gen()
    # P51B18-B: a blank prompt on a no-engine Sangam was told
    # to set up an engine first — the prompt is the first
    # thing to fix, whatever the engine state.
    if not payload.prompt.strip():
        raise HTTPException(status_code=422,
                            detail="Describe the image first.")
    # P7-3: budget pre-flight. Hosted image price is unknown before
    # the call (the provider reports it afterwards), so the estimate
    # is honestly unknown; configured local engines are a known zero.
    import time as _time

    from ..budgets import preflight as _budget_preflight
    from ..budgets import record_usage as _record_usage

    _hosted = payload.openrouter_model is not None or openrouter_key is not None
    _provider = "openrouter" if _hosted else "local-image"
    _model = payload.openrouter_model if _hosted else None
    _estimate = {
        "estimated_input_tokens": max(1, len(payload.prompt) // 4),
        "estimated_output_tokens": 0,
        "estimated_tokens": max(1, len(payload.prompt) // 4),
        "estimated_cost_usd": None if _hosted else 0.0,
        "cost_known": not _hosted,
    }
    _verdict = await _budget_preflight(
        db, current_user.id, provider=_provider, model=_model,
        estimate=_estimate, confirmed=payload.budget_confirmed)
    if not _verdict["allowed"]:
        await _record_usage(
            db, current_user.id, modality="image", provider=_provider,
            model=_model, status="refused", error_category="budget_cap")
        raise HTTPException(status_code=429, detail={
            "message": _verdict["refusal"]["message"],
            "budget_refusal": _verdict["refusal"],
        })
    # P39 pre-effect: hosted shape/key and configured-engine
    # presence refuse before the claim, so fixing the cause and
    # retrying the same intent runs for real.
    if _hosted:
        if not payload.openrouter_model:
            raise HTTPException(status_code=422,
                                detail="Choose an OpenRouter image model.")
        if not payload.prompt.strip():
            raise HTTPException(status_code=422,
                                detail="Describe the image first.")
        _extra = payload.model_dump(
            exclude_defaults=True,
            exclude={"prompt", "openrouter_model", "idempotency_key"})
        if _extra:
            raise HTTPException(status_code=422, detail=(
                "OpenRouter Image Studio requests accept a prompt "
                "and one image."))
        try:
            hosted_images.validate_key(openrouter_key)
        except hosted_images.OpenRouterImageError as exc:
            raise HTTPException(status_code=exc.status,
                                detail=scrub_replay_value(str(exc))) from None
    elif _image_ops.get_engine() is None:
        # G4: missing setup is 422 — 5xx detail never reaches the
        # web UI, so this plain next step was masked.
        raise HTTPException(status_code=422, detail=(
            "No image engine available — image making is not set up "
            "on this Sangam yet, so nothing was made. It needs "
            "an image model: an OpenAI image key "
            "in Image settings, a "
            "local image server, or local diffusion. Set one "
            "up, then try again."))

    async def _produce():
        _started = _time.monotonic()
        if _hosted:
            attachments, sidecar = await _generate_hosted_image(
                payload, openrouter_key, current_user.id)
        else:
            attachments, sidecar = _generate_configured_images(
                payload, current_user.id)
        from ..analytics import (  # noqa: PLC0415
            events as _ae,
            optional_user_id,
            record_event as _record,
        )

        await _record(db, await optional_user_id(request, db),
                      _ae.IMAGE_GENERATED, {"n": payload.n})
        # P7-3 ledger: provider-reported cost when present, known
        # zero for local engines, otherwise honestly unknown. Inside
        # produce so a replay never double-records.
        _cost = sidecar.get("cost_usd") if isinstance(sidecar, dict) else None
        await _record_usage(
            db, current_user.id, modality="image", provider=_provider,
            model=_model or (sidecar.get("engine")
                             if isinstance(sidecar, dict) else None),
            status="ok",
            estimated_cost_usd=(_cost if isinstance(_cost, (int, float))
                                else (None if _hosted else 0.0)),
            worst_case_cost_usd=_estimate["estimated_cost_usd"],
            latency_ms=round((_time.monotonic() - _started) * 1000, 3))
        out: dict = {"images": [a.model_dump(mode="json")
                                for a in attachments]}
        if sidecar is not None:
            out["sidecar"] = sidecar
        return out

    # Engine generation is spend (hosted or configured): reserve
    # every requested image on the token axis before claiming.
    return await run_single_call_once(
        current_user.id, scope="image-generate",
        label="image generation", kind="image",
        key=payload.idempotency_key, text=payload.prompt,
        model_id=_model or "image-engine", calls=payload.n,
        output_tokens=1500, produce=_produce)


def _generate_configured_images(payload: ImageGenIn, owner_id: str,
                               source_run_id: str | None = None,
                               source_media_id: str | None = None):
    controls = None
    if (payload.sampler or payload.scheduler or payload.steps is not None
            or payload.cfg is not None or payload.seed is not None
            or payload.sharpness is not None or payload.clip_skip is not None
            or payload.loras or payload.embeddings):
        controls = PromptControls(
            sampler=payload.sampler, scheduler=payload.scheduler,
            steps=payload.steps, cfg=payload.cfg, seed=payload.seed,
            sharpness=payload.sharpness, clip_skip=payload.clip_skip,
            loras=[LoRARef(name=l.name, weight=l.weight) for l in payload.loras],
            embeddings=list(payload.embeddings),
        )
    try:
        from ..image_gen.service import generate_images_with_sidecar
        if payload.metadata or payload.expand_prompt or payload.performance:
            attachments, sidecar = generate_images_with_sidecar(
                payload.prompt, style=payload.style, size=payload.size, n=payload.n,
                controls=controls, performance=payload.performance,
                expand_prompt=payload.expand_prompt,
                wildcard_seed=payload.wildcard_seed,
                wildcard_in_order=payload.wildcard_in_order,
                wildcard_words=payload.wildcard_words,
                owner_id=owner_id,
                source_run_id=source_run_id, source_media_id=source_media_id,
            )
        else:
            attachments = generate_images(
                payload.prompt, style=payload.style, size=payload.size, n=payload.n,
                controls=controls, wildcard_seed=payload.wildcard_seed,
                wildcard_in_order=payload.wildcard_in_order,
                wildcard_words=payload.wildcard_words,
                owner_id=owner_id,
                source_run_id=source_run_id, source_media_id=source_media_id,
            )
            sidecar = None
    except UnsupportedImageControl as exc:
        raise HTTPException(status_code=422, detail=scrub_replay_value(str(exc))) from exc
    except ValueError as exc:
        # PromptControls.validate() failures (bad sampler/scheduler/range)
        raise HTTPException(status_code=422, detail=scrub_replay_value(str(exc))) from exc
    except ImageGenError as exc:
        raise HTTPException(status_code=503, detail=scrub_replay_value(str(exc))) from exc
    return attachments, sidecar


# --- P3-36: artifact recipe — re-run / vary --------------------------------
#
# Re-run executes the stored recipe exactly (same prompt/model/seed/
# parameters) through the same seams as POST /image/generate; vary
# merges caller-supplied edits over the stored recipe and executes
# the merged recipe. Both produce a NEW attachment whose recipe
# links back to the original via ``source_media_id`` — the original
# is never overwritten. A media with no recorded recipe (uploads,
# pre-batch media, provider-native chat blobs) cannot be re-run:
# 409, never an invented recipe.

class VaryIn(KeyedIn):
    """Edits merged over the stored recipe; every field is optional.

    A field present in the request replaces the recipe's value;
    ``seed`` present-but-null clears the stored seed (the re-run is
    then unseeded). Fields absent from the request keep the recipe's
    values — so a vary that only edits the prompt keeps the seed.
    """
    prompt: str | None = Field(default=None, max_length=2000)
    seed: int | None = None
    style: str | None = None
    size: str | None = Field(default=None, pattern=r"^\d+x\d+$")
    sampler: str | None = None
    scheduler: str | None = None
    steps: int | None = Field(default=None, ge=1, le=150)
    cfg: float | None = Field(default=None, ge=0.0, le=30.0)
    sharpness: float | None = Field(default=None, ge=0.0, le=30.0)
    clip_skip: int | None = Field(default=None, ge=1, le=12)
    loras: list[LoRAIn] | None = None
    embeddings: list[str] | None = None
    performance: str | None = None
    wildcard_seed: int | None = None
    wildcard_in_order: bool | None = None


def _load_recipe_or_raise(media_id: str, user_id: str):
    """The stored recipe for one media attachment (404 / 409, never invented)."""
    attachment = load_media_attachment(media_id, user_id=user_id, require_owner=True)
    if attachment is None:
        raise HTTPException(status_code=404, detail="That media item was not found — it may have been deleted. Check your media history.")
    recipe = attachment.recipe
    if recipe is None:
        raise HTTPException(
            status_code=409,
            detail="This media has no recorded generation recipe, so it cannot be re-run.",
        )
    return attachment, recipe


def _merged_generation(recipe, overrides: VaryIn | None, fields_set: set[str]):
    """Merge vary overrides over the stored recipe into an ImageGenIn.

    The merged prompt must be non-empty (a vary that clears the
    prompt is a 422, not an empty generation). Hosted recipes keep
    their OpenRouter model; configured recipes keep the configured
    engine — the model is part of the recipe, not an override.
    """
    params = dict(recipe.parameters or {})

    def _take(name: str, default):
        if overrides is not None and name in fields_set:
            value = getattr(overrides, name)
            if value is None:
                params.pop(name, None)
                return None
            params[name] = value
            return value
        return default

    prompt = recipe.prompt
    if overrides is not None and "prompt" in fields_set and overrides.prompt is not None:
        prompt = overrides.prompt.strip()
    if not prompt or not prompt.strip():
        raise HTTPException(status_code=422, detail="The recipe has no prompt to run.")
    prompt = prompt.strip()
    seed = _take("seed", recipe.seed)
    style = _take("style", params.get("style"))
    size = _take("size", params.get("size"))
    # Hosted recipes keep their OpenRouter model slug — but only if
    # it still matches the slug pattern; a stale/foreign slug is
    # treated as unknown (422 in _execute_recipe), never forced
    # through validation as a 500.
    hosted_model = recipe.model if recipe.engine == "openrouter" else None
    if hosted_model is not None:
        if not re.fullmatch(hosted_images.MODEL_SLUG_PATTERN, hosted_model):
            hosted_model = None
    payload = ImageGenIn(
        prompt=prompt, style=style, size=size, n=1,
        openrouter_model=hosted_model,
        sampler=_take("sampler", params.get("sampler")),
        scheduler=_take("scheduler", params.get("scheduler")),
        steps=_take("steps", params.get("steps")),
        cfg=_take("cfg", params.get("cfg")),
        seed=seed,
        sharpness=_take("sharpness", params.get("sharpness")),
        clip_skip=_take("clip_skip", params.get("clip_skip")),
        loras=[LoRAIn(name=item["name"], weight=item.get("weight", 1.0))
               for item in (params.get("loras") or [])
               if isinstance(item, dict) and isinstance(item.get("name"), str)],
        embeddings=list(params.get("embeddings") or []),
        performance=_take("performance", params.get("performance")),
        wildcard_seed=_take("wildcard_seed", params.get("wildcard_seed")),
        wildcard_in_order=_take("wildcard_in_order", params.get("wildcard_in_order") or False),
    )
    if overrides is not None and "loras" in fields_set:
        payload.loras = list(overrides.loras or [])
    if overrides is not None and "embeddings" in fields_set:
        payload.embeddings = list(overrides.embeddings or [])
    return payload


async def _execute_recipe(recipe, payload: ImageGenIn, owner_id: str,
                          source_media_id: str, openrouter_key: str | None):
    """Run a merged recipe through the matching generation seam."""
    if recipe.engine == "openrouter":
        if not payload.openrouter_model:
            raise HTTPException(
                status_code=422, detail="The recipe's hosted model is unknown; it cannot be re-run.")
        attachments, sidecar = await _generate_hosted_image(
            payload, openrouter_key, owner_id,
            source_media_id=source_media_id, source_run_id=recipe.source_run_id,
        )
        return attachments, sidecar
    return _generate_configured_images(
        payload, owner_id,
        source_run_id=recipe.source_run_id, source_media_id=source_media_id,
    )


class RerunIn(KeyedIn):
    """Re-run intent key (P39); body optional for old callers."""


async def _run_recipe_once(  # noqa: PLR0913 — recipe + intent inputs named
        media_id, recipe, payload, owner_id,
                           openrouter_key, *, scope, label, key):
    """P39: recipe execution exactly once. Hosted-model/key and
    configured-engine presence refuse pre-claim (burn no intent)."""
    if recipe.engine == "openrouter":
        if not payload.openrouter_model:
            raise HTTPException(status_code=422, detail=(
                "The recipe's hosted model is unknown; "
                "it cannot be re-run."))
        try:
            hosted_images.validate_key(openrouter_key)
        except hosted_images.OpenRouterImageError as exc:
            raise HTTPException(
                status_code=exc.status,
                detail=scrub_replay_value(str(exc))) from None
    elif _image_ops.get_engine() is None:
        # G4: missing setup is 422 — 5xx detail never reaches the
        # web UI, so this plain next step was masked.
        raise HTTPException(status_code=422, detail=(
            "No image engine available — image making is not set up "
            "on this Sangam yet, so nothing was made. It needs "
            "an image model: an OpenAI image key "
            "in Image settings, a "
            "local image server, or local diffusion. Set one "
            "up, then try again."))

    async def _produce():
        try:
            attachments, _sidecar = await _execute_recipe(
                recipe, payload, owner_id, media_id, openrouter_key)
        except hosted_images.OpenRouterImageError as exc:
            raise HTTPException(
                status_code=exc.status,
                detail=scrub_replay_value(str(exc))) from exc
        except UnsupportedImageControl as exc:
            raise HTTPException(
                status_code=422,
                detail=scrub_replay_value(str(exc))) from exc
        except ImageGenError as exc:
            raise HTTPException(
                status_code=503,
                detail=scrub_replay_value(str(exc))) from exc
        return {"images": [a.model_dump(mode="json")
                           for a in attachments],
                "source_media_id": media_id}

    return await run_single_call_once(
        owner_id, scope=f"{scope}-{media_id[:80]}", label=label,
        kind="image", key=key, text=payload.prompt,
        model_id=payload.openrouter_model or "image-engine",
        calls=1, output_tokens=1500, produce=_produce)


@router.post("/media/{media_id}/rerun")
async def rerun_media(
    media_id: str,
    payload: RerunIn | None = None,
    current_user=Depends(get_current_user),
    openrouter_key: str | None = Header(default=None, alias="X-OpenRouter-API-Key"),
):
    """Re-run a generated image's stored recipe exactly.

    Same prompt / model / seed / parameters, new attachment linked
    to the original via the new recipe's ``source_media_id``. A
    hosted (OpenRouter) recipe needs the caller's key header, like
    POST /image/generate; without it the re-run is a 422.
    """
    _require_image_gen()
    _attachment, recipe = _load_recipe_or_raise(media_id, current_user.id)
    try:
        merged = _merged_generation(recipe, None, set())
    except ValidationError as exc:
        raise HTTPException(
            status_code=422, detail="The stored recipe has values this server cannot run.") from exc
    return await _run_recipe_once(
        media_id, recipe, merged, current_user.id, openrouter_key,
        scope="image-rerun", label="image re-run",
        key=payload.idempotency_key if payload else None)


@router.post("/media/{media_id}/vary")
async def vary_media(
    media_id: str, payload: VaryIn,
    current_user=Depends(get_current_user),
    openrouter_key: str | None = Header(default=None, alias="X-OpenRouter-API-Key"),
):
    """Vary a generated image: edit the recipe, then re-execute it.

    Only the fields present in the request change; everything else
    (including the seed, when no seed is sent) is kept from the
    stored recipe. The result is a NEW attachment linked to the
    original via ``source_media_id``.
    """
    _require_image_gen()
    _attachment, recipe = _load_recipe_or_raise(media_id, current_user.id)
    try:
        merged = _merged_generation(recipe, payload, payload.model_fields_set)
    except ValidationError as exc:
        raise HTTPException(
            status_code=422, detail="The merged recipe has values this server cannot run.") from exc
    return await _run_recipe_once(
        media_id, recipe, merged, current_user.id, openrouter_key,
        scope="image-vary-media", label="image vary",
        key=payload.idempotency_key)


class MaskIn(BaseModel):
    mask_b64: str = Field(min_length=1)
    feather_radius: float = Field(default=2.0, ge=0.0, le=20.0)


@router.post("/image/mask")
async def build_mask_endpoint(payload: MaskIn):
    """Mask handling is PNG in / PNG out only. The server never invents
    a mask: the caller supplies brush strokes as a PNG (the Create
    panel's canvas brush produces it client-side); this endpoint only
    validates the PNG and optionally feathers its edges."""
    _require_image_gen()

    def _build_mask() -> str:
        # FIX14-SPEED: base64 decode (40 MiB tier) + Pillow feather
        # (9 MP measured ~1 s) ran on the event loop. FIX17-SPEED:
        # the re-encode of the feathered PNG joins them in the
        # worker — it stayed on the loop (8 MiB measured ~52 ms).
        # P51B124-F: same encoded-length cap as the other
        # picture fields, before decoding whole.
        cleaned = "".join(payload.mask_b64.split())
        limit = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
        if len(cleaned) > 4 * ((limit + 2) // 3):
            raise HTTPException(status_code=422, detail=(
                f"This mask picture is too large (over "
                f"{settings.MAX_UPLOAD_SIZE_MB} MB). Paint a "
                "smaller mask, then try again. "
                "Nothing was made."))
        try:
            raw = base64.b64decode(cleaned, validate=True)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=422, detail="That mask picture could not be read. Paint the mask again, then try once more. Nothing was made.") from exc
        if not raw:
            raise HTTPException(status_code=422, detail="Choose a mask picture first. Nothing was made.")
        from ..image_ops import feather_mask

        feathered = feather_mask(raw, radius=payload.feather_radius)
        return base64.b64encode(feathered).decode()

    try:
        mask_b64 = await run_in_threadpool(_build_mask)
    except UnsupportedOp as exc:
        raise HTTPException(status_code=422, detail=scrub_replay_value(str(exc))) from exc
    return {"mask_b64": mask_b64,
            "note": "Caller-supplied PNG mask, feathered at the edges only."}


# ------------------------------------------------------------ Batch 7 ops

_IMAGE_FIELD_WORDS = {
    "image_b64": "an image",
    "mask_b64": "a mask picture",
    "other_b64": "a second image",
    "references_b64": "each reference image",
}


def _decode_b64(value: str | None, field: str) -> bytes:
    # P51B108-F: validate=False silently dropped every bad
    # character, so "!!!" decoded to empty bytes and the op then
    # failed later (or described nothing) instead of saying the
    # picture could not be read. Whitespace stays tolerated
    # (wrapped encodings); anything else unreadable is plain.
    words = _IMAGE_FIELD_WORDS.get(field, "an image")
    cleaned = "".join(value.split()) if value else ""
    if not cleaned:
        raise HTTPException(status_code=422, detail=f"Choose {words} first. Nothing was made.")
    # P51B124-F: refuse by encoded length BEFORE decoding — a
    # picture larger than the media upload limit was decoded
    # whole (a second full copy in memory) and only then met
    # the pixel check. Same limit as uploading the file.
    limit = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if len(cleaned) > 4 * ((limit + 2) // 3):
        raise HTTPException(status_code=422, detail=(
            f"This image is too large (over "
            f"{settings.MAX_UPLOAD_SIZE_MB} MB). Choose a "
            "smaller picture, then try again. "
            "Nothing was made."))
    try:
        data = base64.b64decode(cleaned, validate=True)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=422, detail=f"That picture could not be read. Choose {words} again, then try once more. Nothing was made.") from exc
    if not data:
        raise HTTPException(status_code=422, detail=f"Choose {words} first. Nothing was made.")
    # P51B118-F re-probe: valid base64 carrying garbage bytes
    # passed this door, then leaked raw Pillow text ("cannot
    # identify image file <_io.BytesIO object at 0x...>") from
    # remove-background/analyze/edit/mask, was masked by the
    # missing-engine/model state in vary/upscale/describe, and
    # caption even answered 200 awaiting a model for a damaged
    # picture. The picture itself is checked here, before any
    # engine/model state — the import/upload precedent
    # (P51B108-F). No Pillow here: the decode check stands.
    too_large = False
    try:
        import io as _io  # noqa: PLC0415 — lazy, house shape

        from PIL import Image as _Image  # noqa: PLC0415

        if hasattr(_Image, "open"):
            with _Image.open(_io.BytesIO(data)) as _im:
                too_large = _im.width * _im.height > 100_000_000
                if not too_large:
                    _im.load()
    except Exception as exc:  # noqa: BLE001 — one plain verdict
        raise HTTPException(status_code=422, detail=(
            f"That picture could not be read. Choose {words} "
            "again, then try once more. Nothing was made.")) from exc
    if too_large:
        raise HTTPException(status_code=422, detail=(
            "This image is too large to open "
            "(over 100 megapixels). Nothing was made."))
    return data


async def _decode_b64_async(value: str | None, field: str) -> bytes:
    """FIX14-SPEED: a 32 MB base64 payload decodes in ~114 ms of
    pure CPU; inline in async endpoints that stalled the loop.
    Small payloads stay inline (thread hop would cost more)."""
    if value and len(value) > 262_144:
        return await run_in_threadpool(_decode_b64, value, field)
    return _decode_b64(value, field)


def _save_op_images(results, method: str, owner_id: str, *,  # noqa: PLR0913 — results/owner + keyword-only recipe options
                    operation: str = "image-op", source_bytes: bytes | None = None,
                    arguments: dict | None = None, prompt: str | None = None):
    # P3-76 (D-P3-76-3): derived images record their operation chain.

    recipe = build_image_op_recipe(
        operation, method=method, arguments=arguments, prompt=prompt,
        source_sha256=(hashlib.sha256(source_bytes).hexdigest()
                       if source_bytes else None))
    attachments = []
    for i, img in enumerate(results):
        ext = {"image/png": "png", "image/webp": "webp"}.get(
            img.mime_type, "jpg")
        attachments.append(save_media_file(
            img.data, f"op_{i + 1}.{ext}", img.mime_type,
            owner_id=owner_id, recipe=recipe))
    return {"images": [a.model_dump(mode="json") for a in attachments], "method": method}


def _run_op(fn, *args, owner_id: str, operation: str = "image-op",
            arguments: dict | None = None, prompt: str | None = None):
    _require_image_gen()
    try:
        results, method = fn(*args)
    except UnsupportedOp as exc:
        raise HTTPException(status_code=422, detail=scrub_replay_value(str(exc))) from exc
    except Exception as exc:  # noqa: BLE001
        from ..contracts import redact_error_message  # noqa: PLC0415

        raise HTTPException(status_code=503, detail=(
            "Image operation failed: " + scrub_replay_value(
                redact_error_message(str(exc))))) from exc
    source = args[0] if args and isinstance(args[0], (bytes, bytearray)) else None
    return _save_op_images(results, method, owner_id, operation=operation,
                           source_bytes=bytes(source) if source else None,
                           arguments=arguments, prompt=prompt)


class ImageOpIn(KeyedIn):
    image_b64: str | None = None
    mask_b64: str | None = None
    prompt: str | None = Field(default=None, max_length=8000)
    strength: str = Field(default="subtle", max_length=32)
    factor: float = Field(default=2.0, ge=1.1, le=4.0)
    # P8-MEDIA-1: extra reference images for image-prompt (multi-
    # reference edit), second photo for compare, bg tolerance.
    references_b64: list[str] = Field(default_factory=list, max_length=4)
    other_b64: str | None = None
    tolerance: int = Field(default=24, ge=0, le=128)


def _engine_spend_or_422(label: str, *names: str) -> bool:
    """P39 pre-effect engine check, mirroring image_ops: no engine
    or no method refuses 422 before the claim (burns no intent).
    Returns True when the op will spend on the engine."""
    engine = _image_ops.get_engine()
    if engine is None:
        raise HTTPException(status_code=422, detail=(
            "No image engine available — image making is not set up "
            "on this Sangam yet, so nothing was made. It needs "
            "an image model: an OpenAI image key "
            "in Image settings, a "
            "local image server, or local diffusion. Set one "
            "up, then try again."))
    if not any(callable(getattr(engine, name, None)) for name in names):
        raise HTTPException(status_code=422, detail=(
            f"{label} is not supported by the "
            f"{getattr(engine, 'name', 'current')} engine."))
    return True


async def _op_once(  # noqa: PLR0913 — op + intent inputs named
        user_id, *, scope, label, key, spend, text="",
                   fn, args, operation, arguments=None, prompt=None):
    """P39: one image op exactly once. Engine spend reserves on
    the token axis; a local fallback claims without a reservation
    so a corrupt cap never blocks free local work."""
    async def _produce():
        return await run_in_threadpool(
            _run_op, fn, *args, owner_id=user_id,
            operation=operation, arguments=arguments, prompt=prompt)

    return await run_single_call_once(
        user_id, scope=scope, label=label, kind="image", key=key,
        text=text, model_id="image-engine" if spend else None,
        calls=1, output_tokens=1500, produce=_produce)


@router.post("/image/vary")
async def vary_image_endpoint(payload: ImageOpIn, current_user=Depends(get_current_user)):
    _require_image_gen()
    img = await _decode_b64_async(payload.image_b64, "image_b64")
    spend = _engine_spend_or_422("Vary", "vary", "variations")
    return await _op_once(
        current_user.id, scope="image-vary", label="image vary",
        key=payload.idempotency_key, spend=spend,
        fn=vary, args=(img, payload.strength), operation="vary",
        arguments={"strength": payload.strength})


@router.post("/image/upscale")
async def upscale_image_endpoint(payload: ImageOpIn, current_user=Depends(get_current_user)):
    _require_image_gen()
    img = await _decode_b64_async(payload.image_b64, "image_b64")
    # Mirror image_ops.upscale: engine-native upscale spends; with
    # no engine (or no native method) the Pillow fallback is free
    # local work (claim only) — never refused for lacking an engine.
    engine = _image_ops.get_engine()
    spend = engine is not None and callable(getattr(engine, "upscale", None))
    return await _op_once(
        current_user.id, scope="image-upscale", label="image upscale",
        key=payload.idempotency_key, spend=spend,
        fn=upscale, args=(img, payload.factor), operation="upscale",
        arguments={"factor": payload.factor})


@router.post("/image/inpaint")
async def inpaint_image_endpoint(payload: ImageOpIn, current_user=Depends(get_current_user)):
    _require_image_gen()
    img = await _decode_b64_async(payload.image_b64, "image_b64")
    mask = (await _decode_b64_async(payload.mask_b64, "mask_b64")
            if payload.mask_b64 else None)
    if not (payload.prompt or "").strip():
        raise HTTPException(status_code=422, detail="Describe what to fill in first.")
    if mask is None:
        raise HTTPException(status_code=422, detail=(
            "Inpaint needs a mask image (PNG) marking the area "
            "to repaint."))
    spend = _engine_spend_or_422("Inpaint", "edits", "edit", "inpaint")
    return await _op_once(
        current_user.id, scope="image-inpaint",
        label="image inpaint", key=payload.idempotency_key,
        spend=spend, text=payload.prompt,
        fn=inpaint, args=(img, payload.prompt, mask),
        operation="inpaint", prompt=payload.prompt)


@router.post("/image/outpaint")
async def outpaint_image_endpoint(payload: ImageOpIn, current_user=Depends(get_current_user)):
    _require_image_gen()
    img = await _decode_b64_async(payload.image_b64, "image_b64")
    mask = (await _decode_b64_async(payload.mask_b64, "mask_b64")
            if payload.mask_b64 else None)
    if not (payload.prompt or "").strip():
        raise HTTPException(status_code=422, detail="Describe what to add around it first.")
    spend = _engine_spend_or_422("Outpaint", "edits", "edit", "outpaint")
    return await _op_once(
        current_user.id, scope="image-outpaint",
        label="image outpaint", key=payload.idempotency_key,
        spend=spend, text=payload.prompt,
        fn=outpaint, args=(img, payload.prompt, mask),
        operation="outpaint", prompt=payload.prompt)


@router.post("/image/image-prompt")
async def image_prompt_endpoint(payload: ImageOpIn, current_user=Depends(get_current_user)):
    _require_image_gen()
    img = await _decode_b64_async(payload.image_b64, "image_b64")
    if not (payload.prompt or "").strip():
        raise HTTPException(status_code=422, detail="Describe the image first.")
    refs = [await _decode_b64_async(r, "references_b64")
            for r in payload.references_b64]
    # P38 pre-effect: no engine / unsupported op refuses before the
    # claim, so configuring an engine and retrying runs for real.
    engine = _image_ops.get_engine()
    if engine is None:
        raise HTTPException(status_code=422, detail=(
            "No image engine available — image making is not set up "
            "on this Sangam yet, so nothing was made. It needs "
            "an image model: an OpenAI image key "
            "in Image settings, a "
            "local image server, or local diffusion. Set one "
            "up, then try again."))
    method = "edits_multi" if refs else "edits"
    if not callable(getattr(engine, method, None)) and not (
            not refs and (callable(getattr(engine, "edit", None))
                          or callable(getattr(
                              engine, "image_prompt", None)))):
        raise HTTPException(status_code=422, detail=(
            f"{'Multi-reference edit' if refs else 'Image-prompt'} is "
            f"not supported by the "
            f"{getattr(engine, 'name', 'current')} engine."))
    # P38: scrub before the op so the recipe sidecar cannot persist
    # a labelled secret from the prompt.
    prompt = scrub_replay_value(payload.prompt)

    async def _produce():
        if refs:
            # P8-MEDIA-1 multi-reference: never silently drop references.
            return await run_in_threadpool(
                _run_op, image_prompt_multi, [img, *refs], prompt,
                owner_id=current_user.id, operation="image-prompt-multi",
                arguments={"references": len(refs)}, prompt=prompt)
        return await run_in_threadpool(
            _run_op, image_prompt, img, prompt,
            owner_id=current_user.id, operation="image-prompt",
            prompt=prompt)

    # Engine edit is model spend (hosted or local): reserve the
    # worst case on the token axis (price unknown, never invented).
    return await run_single_call_once(
        current_user.id, scope="image-prompt", label="image prompt",
        kind="image", key=payload.idempotency_key, text=prompt,
        model_id="image-engine", calls=1, output_tokens=1500,
        produce=_produce)


@router.post("/image/remove-background")
async def remove_background_endpoint(payload: ImageOpIn, current_user=Depends(get_current_user)):
    """P8-MEDIA-1: engine segmentation when offered, else labelled
    local solid-background removal (see image_ops.remove_background)."""
    _require_image_gen()
    img = await _decode_b64_async(payload.image_b64, "image_b64")
    # Engine segmentation spends; the local solid-background
    # fallback is free local work (claim only).
    engine = _image_ops.get_engine()
    spend = engine is not None and callable(
        getattr(engine, "remove_background", None))
    return await _op_once(
        current_user.id, scope="image-remove-background",
        label="background removal", key=payload.idempotency_key,
        spend=spend, fn=remove_background,
        args=(img, payload.tolerance), operation="remove-background",
        arguments={"tolerance": payload.tolerance})


@router.post("/image/compare")
async def compare_image_endpoint(payload: ImageOpIn, current_user=Depends(get_current_user)):
    """P8-MEDIA-1 two-photo compare: deterministic pixel diff stats."""
    _require_image_gen()

    def _compare() -> dict:
        # FIX14-SPEED: decode + Pillow diff (9 MP measured ~0.8 s)
        # ran on the event loop.
        first = _decode_b64(payload.image_b64, "image_b64")
        second = _decode_b64(payload.other_b64, "other_b64")
        return compare_images(first, second)

    try:
        return await run_in_threadpool(_compare)
    except UnsupportedOp as exc:
        raise HTTPException(status_code=422, detail=scrub_replay_value(str(exc))) from exc


class ImageCaptionIn(KeyedIn):
    image_b64: str | None = None
    alt: str | None = Field(default=None, max_length=1000)
    prompt: str | None = Field(default=None, max_length=8000)


@router.post("/image/caption")
async def caption_image_endpoint(
    payload: ImageCaptionIn,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """P3-27: caption one image via the configured vision-capable chat
    model — the fill for the P3-25 multimodal-RAG caption slot
    (reference #87 PixelRAG, stage 1). Returns the P3-25 node shape
    (``alt`` / ``src`` / ``caption`` / ``caption_status``) plus the
    model id. When no chat model is configured the node comes back
    with ``caption: null`` and ``caption_status:
    "awaiting_vision_model"`` (200, not an error — a missing caption
    is expected state, unlike ``/image/describe`` which is
    describe-or-fail). A failed vision call likewise leaves the slot
    awaiting — a caption is never fabricated. NOT gated on the
    image-generation feature flag: captioning is a vision/chat-model
    operation, not image generation.
    """
    from ..multimodal_rag import image_element_node  # noqa: PLC0415 — lazy
    from ..pixel_rag import caption_image_node, vision_reader  # noqa: PLC0415 — lazy

    img = await _decode_b64_async(payload.image_b64, "image_b64")
    node = image_element_node(payload.alt or "", "")
    _model_id, vision_fn = await vision_reader(db, user_id=current_user.id)
    if not _model_id or vision_fn is None:
        # No spend: the awaiting slot is expected state, unclaimed,
        # so configuring a model and retrying runs for real.
        filled = await caption_image_node(
            node, img, vision_fn=None, model_id=None,
            prompt=payload.prompt)
        return {**filled, "model_id": None}

    async def _produce():
        filled = await caption_image_node(
            node, img, vision_fn=vision_fn, model_id=_model_id,
            prompt=payload.prompt)
        return {**filled, "model_id": _model_id}

    return await run_single_call_once(
        current_user.id, scope="image-caption", label="image caption",
        kind="image", key=payload.idempotency_key,
        text=payload.prompt or payload.alt or "",
        model_id=_model_id, calls=1, output_tokens=500,
        produce=_produce)


@router.post("/image/describe")
async def describe_image_endpoint(
    payload: ImageOpIn,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """Describe an image via the default chat model with an image_url
    message. v1 has no vision-capability registry: if no chat model is
    configured, or the provider rejects the image, this returns 422 with
    a plain message — never a fabricated description. (G4: these were
    503, but the web UI deliberately never shows 5xx detail, so the
    plain next step was masked as "try again in a moment" — wrong for
    a missing model. Missing setup is a 422, like the image-engine
    refusals above.)"""
    _require_image_gen()
    img = await _decode_b64_async(payload.image_b64, "image_b64")
    try:
        model_id = await llm.default_model_id(db, user_id=current_user.id)
    except Exception:
        model_id = None
    if not model_id:
        raise HTTPException(
            status_code=422,
            detail="No model is connected yet, so this picture cannot "
                   "be described. Connect a model that can see pictures "
                   "in Settings, then try again. Nothing was described "
                   "or guessed.",
        )
    # FIX17-SPEED: the decode above hops threads for large
    # payloads; the re-encode for the provider payload did not
    # (8 MiB measured ~52 ms on the loop). Same threshold.
    if len(img) > 262_144:
        b64 = await run_in_threadpool(
            lambda: base64.b64encode(img).decode())
    else:
        b64 = base64.b64encode(img).decode()
    messages = [{"role": "user", "content": [
        {"type": "text", "text": payload.prompt or "Describe this image in detail."},
        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
    ]}]

    async def _produce():
        try:
            parts: list[str] = []
            async for chunk in llm.stream_completion(model_id, messages, db, user_id=current_user.id):
                text = chunk if isinstance(chunk, str) else (getattr(chunk, "text", "") or "")
                if text:
                    parts.append(text)
        except Exception as exc:  # noqa: BLE001
            # P51B2-B: provider internals (a local engine's raw
            # error text) are not a customer message. Say what
            # happened and what to do; never invent a description.
            raise HTTPException(
                status_code=422,
                detail="Sangam could not describe this image. The "
                       "model chosen for chat may not be able to "
                       "see pictures — choose a vision model in "
                       "Settings, then try again. Nothing was "
                       "described or guessed.",
            ) from exc
        description = "".join(parts).strip()
        if not description:
            raise HTTPException(
                status_code=422,
                detail="The model returned no description for this "
                       "image. Try a model that can see pictures, "
                       "chosen in Settings. Nothing was described "
                       "or guessed.",
            )
        return {"description": description, "model_id": model_id}

    return await run_single_call_once(
        current_user.id, scope="image-describe",
        label="image description", kind="image",
        key=payload.idempotency_key,
        text=payload.prompt or "Describe this image in detail.",
        model_id=model_id, calls=1, output_tokens=1500,
        produce=_produce)


# ------------------------------------------------------------ Vision batch:
# deterministic local analysis + instruction-driven local edits
# (D-VIS-1–D-VIS-4). No live vision/generation provider is involved:
# analysis reports structural facts only, and edits map a small
# documented instruction vocabulary to Pillow ops. Anything beyond
# that is a 422 naming the provider-dependent remainder.

class ImageAnalyzeIn(BaseModel):
    image_b64: str | None = None
    dom_html: str | None = None
    diagram: dict | None = None
    chart_csv: str | None = None


@router.post("/image/analyze")
async def analyze_image_endpoint(payload: ImageAnalyzeIn, current_user=Depends(get_current_user)):
    """Deterministic local analysis of an uploaded image.

    Always returns ``analysis`` (format, dimensions, brightness,
    contrast, dominant colours, EXIF subset — facts about pixels, never
    a description of what the image depicts). Optional ``dom_html``
    adds a ``ui`` inventory for screenshot UI analysis; optional
    ``diagram`` adds ``diagram`` validation diagnostics; optional
    ``chart_csv`` adds a ``chart`` dataset preview. Open-ended visual
    interpretation and OCR stay provider-dependent (see /image/describe).
    """
    _require_image_gen()

    def _analyze() -> dict:
        # FIX14-SPEED: decode + Pillow pixel stats + DOM/CSV parsing
        # (all caller-sized, 40 MiB tier) ran on the event loop.
        from ..vision.analysis import (
            analyze_dom,
            analyze_image,
            describe_chart_csv,
            validate_diagram_doc,
        )

        img = _decode_b64(payload.image_b64, "image_b64")
        out: dict = {
            "analysis": analyze_image(img),
            "note": ("Deterministic local structural analysis only: facts about "
                     "pixels, never a description of what the image depicts. "
                     "Open-ended visual interpretation needs a live vision model."),
        }
        if payload.dom_html is not None:
            out["ui"] = analyze_dom(payload.dom_html)
        if payload.diagram is not None:
            out["diagram"] = validate_diagram_doc(payload.diagram)
        if payload.chart_csv is not None:
            out["chart"] = describe_chart_csv(payload.chart_csv)
        return out

    try:
        out = await run_in_threadpool(_analyze)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=scrub_replay_value(str(exc))) from exc
    return out


class ImageEditIn(KeyedIn):
    image_b64: str | None = None
    instruction: str = Field(min_length=1, max_length=500)


@router.post("/image/edit")
async def edit_image_endpoint(payload: ImageEditIn, current_user=Depends(get_current_user)):
    """Instruction-driven local image editing (D-VIS-3).

    The instruction maps to one Pillow op — rotate N degrees, flip
    horizontal/vertical, black and white, crop to WxH / 16:9 / square,
    resize to WxH, brighter/darker, more contrast, vivid colour,
    sharpen, blur a little, brightness/contrast/colour/sharpness ±N%,
    convert to jpg/png/webp (P15-CREATIVE), pixel art on a limited
    grid/palette. EXIF orientation applied.
    Anything else is a 422: general instruction-driven editing needs a
    generation provider and is never faked locally.
    """
    _require_image_gen()
    img = await _decode_b64_async(payload.image_b64, "image_b64")
    # Unmapped instruction refuses pre-claim (burns no intent);
    # the mapped op is free local work (claim only).
    try:
        _image_ops.parse_edit_instruction(payload.instruction)
    except UnsupportedOp as exc:
        raise HTTPException(
            status_code=422,
            detail=scrub_replay_value(str(exc))) from exc
    return await _op_once(
        current_user.id, scope="image-edit", label="image edit",
        key=payload.idempotency_key, spend=False,
        text=payload.instruction, fn=edit_by_instruction,
        args=(img, payload.instruction), operation="edit",
        arguments={"instruction": payload.instruction})
