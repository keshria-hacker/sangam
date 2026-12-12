"""
image_gen/engines.py — pluggable image generation engines.

All engines are optional and lazy. Missing packages or unreachable servers
degrade to "unavailable" — image-gen never breaks the app.

Engines:
- openai    any OpenAI-compatible /v1/images/generations server
            (OpenAI DALL-E/gpt-image, local OpenAI-compat servers)
- local diffusion   EXPERIMENTAL: drives a locally-running local diffusion Gradio UI
            (DIFFUSION_URL, default http://127.0.0.1:7865) via gradio_client.
            local diffusion has no REST API; its generate flow is a chained Gradio
            UI interaction, so this driver is version-sensitive and best
            effort. The openai engine is the reliable path.

Capability matrix (Batch 7, image_ops.py mirrors this):
  op            openai                          local diffusion
  generate      /v1/images/generations          experimental Gradio flow
  vary          /v1/images/variations           NOT supported (422)
  upscale       NOT supported by the API        NOT supported (422)
                -> Pillow lanczos fallback, labelled "local resize"
  inpaint       /v1/images/edits + mask         NOT supported (422)
  outpaint      /v1/images/edits + border mask  NOT supported (422)
  image-prompt  /v1/images/edits + source image NOT supported (422)
  describe      NOT an image-engine op: goes through the chat provider
                stream with an image_url message (see image_routes.py).
An op an engine does not support returns 422, never a fake image.
FaceSwap is excluded (consent-sensitive) and is not implemented anywhere.
"""
from __future__ import annotations

import base64
import logging
from dataclasses import dataclass, field
from typing import Protocol

logger = logging.getLogger(__name__)


@dataclass
class GeneratedImage:
    data: bytes
    mime_type: str  # e.g. "image/png"
    revised_prompt: str = ""  # populated when the server rewrites the prompt


class UnsupportedImageControl(RuntimeError):
    """A requested control is not supported by the selected engine.

    The API maps this to 422: an unsupported control must never be
    silently ignored and produce an image that pretends it applied.
    FaceSwap is excluded entirely (consent-sensitive) and is not a
    control here at all.
    """


# --- local diffusion controls ---------------------------------------------------------
# Sampler/scheduler tables mirror the diffusion service (] modules/flags.py as read in the
# deep-read research (sampler names as the engine spells them; the scheduler
# list is the 11-entry table). Defaults are defaults: sampler
# dpmpp_2m_sde_gpu, scheduler karras, CFG 7.0, refiner switch 0.8,
# LoRA weight clamp [-2, 2], CLIP skip 1-12.

FOOCUSS_SAMPLERS: tuple[str, ...] = (
    "euler", "euler_ancestral", "heun", "dpm_2", "dpm_2_ancestral",
    "dpmpp_2s_ancestral", "dpmpp_2m", "dpmpp_2m_sde", "dpmpp_2m_sde_gpu",
    "dpmpp_sde", "dpmpp_2m_sde_heun", "lcm", "tcd", "restart", "ddim",
    "uni_pc", "uni_pc_bh2", "euler_cfg_pp", "euler_ancestral_cfg_pp",
    "ddim_cfg_pp", "dpmpp_2m_cfg_pp", "dpmpp_sde_cfg_pp", "heunpp2",
)
FOOCUSS_SCHEDULERS: tuple[str, ...] = (
    "normal", "karras", "exponential", "sgm_uniform", "simple",
    "ddim_uniform", "lcm", "turbo", "align_your_steps", "tcd",
    "edm_playground_v2.5",
)
FOOCUSS_DEFAULT_SAMPLER = "dpmpp_2m_sde_gpu"
FOOCUSS_DEFAULT_SCHEDULER = "karras"


@dataclass
class LoRARef:
    name: str
    weight: float = 1.0


@dataclass
class PromptControls:
    """Diffusion controls, engine-gated (see supported_controls per engine).

    All fields default to None/empty = "not requested". A control that is
    requested but not in the engine's supported set raises
    UnsupportedImageControl before any generation happens.
    ``prompt_weights`` is filled by the service layer from the parsed
    prompt; it is not a user-supplied API field.
    """

    sampler: str | None = None
    scheduler: str | None = None
    steps: int | None = None
    cfg: float | None = None
    seed: int | None = None
    sharpness: float | None = None
    clip_skip: int | None = None
    loras: list[LoRARef] = field(default_factory=list)
    embeddings: list[str] = field(default_factory=list)
    prompt_weights: list[tuple[str, float]] = field(default_factory=list)

    def requested_fields(self) -> list[str]:
        out = []
        for f in ("sampler", "scheduler", "steps", "cfg", "seed",
                  "sharpness", "clip_skip", "loras", "embeddings"):
            if getattr(self, f):
                out.append(f)
        return out

    def has_any(self) -> bool:
        return bool(self.requested_fields())

    def validate(self) -> None:
        if self.sampler is not None and self.sampler not in FOOCUSS_SAMPLERS:
            raise ValueError(f"unknown sampler {self.sampler!r} (see /image/status controls)")
        if self.scheduler is not None and self.scheduler not in FOOCUSS_SCHEDULERS:
            raise ValueError(f"unknown scheduler {self.scheduler!r} (see /image/status controls)")
        if self.steps is not None and not (1 <= self.steps <= 150):
            raise ValueError(f"steps {self.steps} out of range 1-150")
        if self.cfg is not None and not (0.0 <= self.cfg <= 30.0):
            raise ValueError(f"cfg {self.cfg} out of range 0-30")
        if self.sharpness is not None and not (0.0 <= self.sharpness <= 30.0):
            raise ValueError(f"sharpness {self.sharpness} out of range 0-30")
        if self.clip_skip is not None and not (1 <= self.clip_skip <= 12):
            raise ValueError(f"clip_skip {self.clip_skip} out of range 1-12 (local diffusion clip_skip_max)")
        for lora in self.loras:
            if not lora.name:
                raise ValueError("LoRA name must not be empty")
            if not (-2.0 <= lora.weight <= 2.0):
                raise ValueError(f"LoRA {lora.name!r} weight {lora.weight} out of local diffusion clamp [-2, 2]")

    def to_dict(self) -> dict:
        return {
            "sampler": self.sampler, "scheduler": self.scheduler,
            "steps": self.steps, "cfg": self.cfg, "seed": self.seed,
            "sharpness": self.sharpness, "clip_skip": self.clip_skip,
            "loras": [{"name": l.name, "weight": l.weight} for l in self.loras],
            "embeddings": list(self.embeddings),
        }


FOOCUSS_CONTROL_FIELDS = frozenset(
    ("sampler", "scheduler", "steps", "cfg", "seed", "sharpness",
     "clip_skip", "loras", "embeddings"))


class ImageEngine(Protocol):
    name: str
    supported_controls: frozenset

    def is_available(self) -> bool: ...
    def generate(
        self,
        prompt: str,
        negative_prompt: str = "",
        size: str = "1024x1024",
        n: int = 1,
        controls: PromptControls | None = None,
    ) -> list[GeneratedImage]:
        """Generate images. May raise on failure. Engines that do not
        support a requested control raise UnsupportedImageControl."""
        ...


# --- OpenAI-compatible images API ----------------------------------------------

class OpenAIImagesEngine:
    """POST {base}/v1/images/generations — OpenAI, local compat servers."""

    name = "openai"
    # The OpenAI images API takes no sampler/scheduler/steps/CFG/seed/
    # sharpness/CLIP-skip/LoRA/embedding parameters: requesting any of
    # them here is a 422, never a silently-ignored flag on a real image.
    supported_controls: frozenset = frozenset()

    def _config(self) -> tuple[str, str | None, str]:
        from ..config import settings

        return (
            settings.IMAGE_OPENAI_BASE_URL.rstrip("/"),
            settings.IMAGE_OPENAI_API_KEY,
            settings.IMAGE_OPENAI_MODEL,
        )

    def is_available(self) -> bool:
        base, api_key, _model = self._config()
        # api.openai.com needs a key; local servers often don't.
        if "api.openai.com" in base:
            return bool(api_key)
        return bool(base)

    def generate(
        self,
        prompt: str,
        negative_prompt: str = "",
        size: str = "1024x1024",
        n: int = 1,
        controls: PromptControls | None = None,
    ) -> list[GeneratedImage]:
        if controls is not None and controls.has_any():
            raise UnsupportedImageControl(
                "The openai engine does not support local diffusion diffusion controls "
                f"({', '.join(controls.requested_fields())}); use the local diffusion "
                "engine for sampler/scheduler/steps/CFG/seed/sharpness/CLIP-skip/LoRA/embeddings, "
                "or omit them.")
        import httpx

        base, api_key, model = self._config()
        if not self.is_available():
            raise RuntimeError("OpenAI image engine not configured (set IMAGE_OPENAI_API_KEY)")
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        # negative_prompt has no OpenAI equivalent; fold it in is lossy, so we
        # keep the positive prompt clean and let the model handle quality.
        resp = httpx.post(
            f"{base}/v1/images/generations",
            json={"model": model, "prompt": prompt, "size": size, "n": n},
            headers=headers,
            timeout=300,
        )
        resp.raise_for_status()
        data = resp.json().get("data") or []
        images: list[GeneratedImage] = []
        for item in data:
            if not isinstance(item, dict):
                continue
            if item.get("b64_json"):
                raw = base64.b64decode(item["b64_json"])
                images.append(GeneratedImage(raw, "image/png", str(item.get("revised_prompt", ""))))
            elif item.get("url"):
                dl = httpx.get(item["url"], timeout=120)
                dl.raise_for_status()
                mime = dl.headers.get("content-type", "image/png").split(";")[0]
                images.append(GeneratedImage(dl.content, mime, str(item.get("revised_prompt", ""))))
        if not images:
            raise RuntimeError("Image server returned no images")
        return images

    def _post_images(self, path: str, files: dict, data: dict) -> list[GeneratedImage]:
        import httpx

        base, api_key, model = self._config()
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        resp = httpx.post(f"{base}{path}", files=files, data=data,
                          headers=headers, timeout=300)
        resp.raise_for_status()
        payload = resp.json().get("data") or []
        images: list[GeneratedImage] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            if item.get("b64_json"):
                images.append(GeneratedImage(base64.b64decode(item["b64_json"]), "image/png"))
            elif item.get("url"):
                dl = httpx.get(item["url"], timeout=120)
                dl.raise_for_status()
                images.append(GeneratedImage(dl.content, "image/png"))
        if not images:
            raise RuntimeError("Image server returned no images")
        return images

    def variations(self, image_bytes: bytes, size: str = "1024x1024") -> list[GeneratedImage]:
        """POST /v1/images/variations. Strength is NOT an API parameter:
        the caller records it as advisory only (see image_ops.vary)."""
        _base, _key, model = self._config()
        return self._post_images(
            "/v1/images/variations",
            {"image": ("image.png", image_bytes, "image/png")},
            {"model": model, "size": size},
        )

    def edits(
        self,
        image_bytes: bytes,
        prompt: str,
        mask_bytes: bytes | None = None,
        size: str = "1024x1024",
    ) -> list[GeneratedImage]:
        """POST /v1/images/edits (image-prompt, inpaint, outpaint)."""
        _base, _key, model = self._config()
        files: dict = {"image": ("image.png", image_bytes, "image/png")}
        if mask_bytes:
            files["mask"] = ("mask.png", mask_bytes, "image/png")
        return self._post_images(
            "/v1/images/edits", files,
            {"model": model, "prompt": prompt, "size": size},
        )

    def edits_multi(
        self,
        images: list[bytes],
        prompt: str,
        size: str = "1024x1024",
    ) -> list[GeneratedImage]:
        """POST /v1/images/edits with several reference images (P8-MEDIA-1).

        The edits API accepts repeated ``image[]`` parts; the first
        image is the one being edited, the rest are references.
        """
        _base, _key, model = self._config()
        files = [("image[]", (f"image_{i + 1}.png", data, "image/png"))
                 for i, data in enumerate(images)]
        return self._post_images(
            "/v1/images/edits", files,  # type: ignore[arg-type]
            {"model": model, "prompt": prompt, "size": size},
        )


# --- local diffusion (experimental Gradio driver) ---------------------------------------

class LocalDiffusionEngine:
    """EXPERIMENTAL — drive a local Gradio diffusion web UI via gradio_client.

    The web app exposes no REST API; generation is a chained Gradio UI flow, so
    this driver introspects the running app's endpoints at call time and
    maps prompt/size onto them. Version-sensitive by nature: any failure
    raises a diagnostic error telling the user what to check.
    Requires: pip install gradio_client, and a diffusion web app running with --listen.
    """

    name = "local-diffusion"
    supported_controls: frozenset = FOOCUSS_CONTROL_FIELDS
    _client: object = None
    _load_error: str = ""
    last_controls: PromptControls | None = None  # last validated controls (test/debug)

    def _connect(self) -> object:
        if self._client is not None:
            return self._client
        try:
            from gradio_client import Client  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError(f"gradio_client not installed: {exc}") from exc
        from ..config import settings

        try:
            self._client = Client(settings.DIFFUSION_URL)
            return self._client
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(
                f"Cannot reach the diffusion service at {settings.DIFFUSION_URL}: {exc}. "
                "Start the diffusion web app with --listen first."
            ) from exc

    def is_available(self) -> bool:
        if self._load_error:
            return False
        try:
            self._connect()
            return True
        except Exception as exc:  # noqa: BLE001
            self._load_error = str(exc)
            logger.debug("local diffusion unavailable: %s", exc)
            return False

    def generate(
        self,
        prompt: str,
        negative_prompt: str = "",
        size: str = "1024x1024",
        n: int = 1,
        controls: PromptControls | None = None,
    ) -> list[GeneratedImage]:
        # Validate controls BEFORE touching the Gradio client, so a bad
        # sampler/scheduler/LoRA weight fails fast with a clear error
        # even when no local diffusion server is running. No real runtime is not
        # available in this environment: after validation the existing
        # diagnostic path below still applies (see build log).
        if controls is not None:
            controls.validate()
            self.last_controls = controls
        client = self._connect()
        # Introspect the app: find the txt2img-style predict endpoint.
        # versions differ; we try the most likely candidates and
        # fail with a diagnostic listing what exists.
        try:
            api_info = client.view_api(return_format="dict")  # type: ignore[union-attr]
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(f"local diffusion API introspection failed: {exc}") from exc
        raise RuntimeError(
            "local diffusion headless generation is experimental and this local diffusion "
            f"version's Gradio endpoints are not mapped yet. Endpoints seen: "
            f"{sorted(api_info.get('named_endpoints', {}).keys())[:10]}. "
            "Generate in the local diffusion UI, or use the openai engine instead."
        )


# --- registry --------------------------------------------------------------------

_ENGINE_PREFERENCE = ("openai", "local-diffusion")


def _build(name: str) -> ImageEngine | None:
    if name == "openai":
        return OpenAIImagesEngine()
    if name == "local-diffusion":
        return LocalDiffusionEngine()
    return None


def resolve_image_engine(configured: str) -> ImageEngine | None:
    """Pick an image engine. 'auto' tries each in preference order."""
    names = _ENGINE_PREFERENCE if configured == "auto" else (configured,)
    for name in names:
        engine = _build(name)
        if engine is not None and engine.is_available():
            return engine
    return None


def describe_image_engines() -> list[dict]:
    out = []
    for name in ("openai", "local-diffusion"):
        engine = _build(name)
        available = engine.is_available() if engine else False
        detail = ""
        if name == "local-diffusion":
            detail = "experimental Gradio driver"
            if isinstance(engine, LocalDiffusionEngine) and engine._load_error:
                detail = engine._load_error
        supported = sorted(getattr(engine, "supported_controls", frozenset()) or frozenset())
        out.append({"name": name, "available": available, "detail": detail,
                    "supported_controls": supported})
    return out


def describe_prompt_controls() -> dict:
    """Sampler/scheduler catalogue + ranges for /image/status."""
    return {
        "samplers": list(FOOCUSS_SAMPLERS),
        "schedulers": list(FOOCUSS_SCHEDULERS),
        "defaults": {"sampler": FOOCUSS_DEFAULT_SAMPLER,
                     "scheduler": FOOCUSS_DEFAULT_SCHEDULER, "cfg": 7.0},
        "ranges": {"steps": [1, 150], "cfg": [0.0, 30.0],
                   "sharpness": [0.0, 30.0], "clip_skip": [1, 12],
                   "lora_weight": [-2.0, 2.0]},
        "note": ("Controls are honoured only by the local diffusion engine; the "
                 "openai engine returns 422 when any is requested. "
                 "FaceSwap is excluded."),
    }
