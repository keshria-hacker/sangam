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
from urllib.parse import urlparse

from ..http_client import sync_client  # P9-PERF: shared SSL context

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



_MAX_PROVIDER_IMAGE_BYTES = 32 * 1024 * 1024


def _download_provider_image(url: str, base: str) -> tuple[bytes, str]:
    """Download a provider-returned image URL (P15-STRESS).

    The URL is untrusted provider output: previously it was fetched
    with no SSRF guard and no size cap, so a provider reply could
    point Sangam at a LAN/metadata address and stream unbounded
    bytes into memory. Same-origin as the configured server (a
    local image server returning its own URLs) is fetched capped;
    anything off-origin must resolve public-only and is pinned to
    the validated address. Redirects are not followed."""
    parsed, base_parsed = urlparse(url), urlparse(base)
    if parsed.username or parsed.password:
        raise RuntimeError(
            "The image provider returned a download address with "
            "embedded credentials; refusing to fetch it.")
    same_origin = (parsed.scheme, parsed.hostname, parsed.port) == \
        (base_parsed.scheme, base_parsed.hostname, base_parsed.port)
    if not same_origin:
        from backend.ingest_url import (  # noqa: PLC0415 — lazy: avoids import cycle
            BodyTooLarge,
            IngestUrlError,
            pinned_get_sync,
        )

        try:
            status, headers, body = pinned_get_sync(
                url, timeout=120, max_bytes=_MAX_PROVIDER_IMAGE_BYTES)
        except IngestUrlError as exc:
            raise RuntimeError(
                "The image provider returned a download address that "
                f"is not a public web address ({exc}); refusing to "
                "fetch it.") from None
        except BodyTooLarge:
            raise RuntimeError(
                "The image provider returned an image over the size "
                "limit; nothing was saved.") from None
        except Exception as exc:  # noqa: BLE001 — transport failure
            raise RuntimeError(
                f"Could not download the generated image ({exc}).") from exc
        if status != 200:
            raise RuntimeError(
                f"Downloading the generated image returned HTTP {status}.")
        mime = (headers.get("content-type") or "image/png").split(";")[0]
        return body, mime
    with sync_client(timeout=120, follow_redirects=False) as client, \
            client.stream("GET", url) as resp:
        if resp.status_code != 200:
            raise RuntimeError(
                "Downloading the generated image returned "
                f"HTTP {resp.status_code}.")
        mime = (resp.headers.get("content-type") or "image/png").split(";")[0]
        body = bytearray()
        for chunk in resp.iter_bytes():
            body += chunk
            if len(body) > _MAX_PROVIDER_IMAGE_BYTES:
                raise RuntimeError(
                    "The image provider returned an image over the "
                    "size limit; nothing was saved.")
        return bytes(body), mime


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
            raise RuntimeError(
                "Image making is not set up on this Sangam yet, "
                "so nothing was made. Add an image key in Image "
                "settings, or connect a local image server, "
                "then try again.")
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
                raw, mime = _download_provider_image(str(item["url"]), base)
                images.append(GeneratedImage(raw, mime, str(item.get("revised_prompt", ""))))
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
                base, _key, _model = self._config()
                raw, mime = _download_provider_image(str(item["url"]), base)
                images.append(GeneratedImage(raw, mime))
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
            # P51B7-C: this detail is shown in image status; the raw
            # "No module named 'gradio_client'" told a customer nothing.
            raise RuntimeError(
                "Local image making is not set up on this Sangam yet "
                "(an extra component is missing), so this engine "
                "cannot make images. Use another image engine, or "
                "finish the local image setup, then try again."
            ) from exc
        from ..config import clean_base_url, settings

        try:
            self._client = Client(clean_base_url(settings.DIFFUSION_URL))
            return self._client
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(
                "The local image server did not answer, so no "
                "image was made. Start your local image server, "
                "check it in Image settings, then try again."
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


# --- P8-MISC-1: ComfyUI + AUTOMATIC1111 local image servers -----------------
# Both drive a server the user already runs (configured URL only;
# Sangam installs/starts neither). Controls each engine cannot honour
# raise UnsupportedImageControl (422) — never silently ignored.
# Real servers are unexercised in this environment; drivers are
# verified against fake servers speaking the documented HTTP shapes.

def _parse_size(size: str) -> tuple[int, int]:
    try:
        w, h = (size or "1024x1024").lower().split("x", 1)
        return max(64, min(int(w), 4096)), max(64, min(int(h), 4096))
    except (ValueError, AttributeError):
        return 1024, 1024


def _check_controls(engine: str, controls, supported: frozenset) -> None:
    if controls is None:
        return
    controls.validate()
    bad = [f for f in controls.requested_fields() if f not in supported]
    if bad:
        raise UnsupportedImageControl(
            f"The {engine} engine does not support {', '.join(bad)}; "
            f"supported controls: {', '.join(sorted(supported)) or 'none'}.")


class A1111Engine:
    """AUTOMATIC1111 /sdapi/v1 txt2img (+ img2img edits with mask)."""

    name = "a1111"
    supported_controls = frozenset(("sampler", "steps", "cfg", "seed"))

    def _base(self) -> str | None:
        from ..config import clean_base_url, settings
        # P51B93-A: runtime-mutated value cleaned like config;
        # spaces-only is not a configured server.
        return clean_base_url(
            getattr(settings, "IMAGE_A1111_URL", None)) or None

    def is_available(self) -> bool:
        return bool(self._base())

    def _post(self, path: str, body: dict) -> list[GeneratedImage]:
        import httpx
        base = self._base()
        if not base:
            raise RuntimeError(
                "This local image server is not connected yet, "
                "so no image was made. Connect it in Image "
                "settings, or use another image engine.")
        try:
            resp = httpx.post(f"{base}{path}", json=body, timeout=600)
            resp.raise_for_status()
        except Exception as exc:
            raise RuntimeError(
                "Your local image server did not answer, so no "
                "image was made. Start it, check it in Image "
                "settings, then try again.") from exc
        images = []
        for item in (resp.json() or {}).get("images") or []:
            raw = item.split(",", 1)[-1] if isinstance(item, str) else ""
            if raw:
                images.append(GeneratedImage(base64.b64decode(raw), "image/png"))
        if not images:
            raise RuntimeError("AUTOMATIC1111 returned no images")
        return images

    def generate(self, prompt, negative_prompt="", size="1024x1024", n=1,
                 controls=None):
        _check_controls(self.name, controls, self.supported_controls)
        from ..config import settings
        width, height = _parse_size(size)
        body = {"prompt": prompt, "negative_prompt": negative_prompt,
                "width": width, "height": height,
                "steps": (controls.steps if controls and controls.steps
                          else settings.IMAGE_DEFAULT_STEPS),
                "cfg_scale": (controls.cfg if controls and controls.cfg is not None
                              else 7.0),
                "seed": (controls.seed if controls and controls.seed is not None
                         else -1),
                "batch_size": max(1, min(n, 4))}
        if controls and controls.sampler:
            body["sampler_name"] = controls.sampler
        return self._post("/sdapi/v1/txt2img", body)

    def edits(self, image_bytes, prompt, mask_bytes=None, size="1024x1024"):
        width, height = _parse_size(size)
        body = {"init_images": [base64.b64encode(image_bytes).decode()],
                "prompt": prompt, "width": width, "height": height,
                "denoising_strength": 0.75}
        if mask_bytes:
            body["mask"] = base64.b64encode(mask_bytes).decode()
            body["inpainting_fill"] = 1
        return self._post("/sdapi/v1/img2img", body)


class ComfyUIEngine:
    """ComfyUI /prompt workflow graph + /history poll + /view fetch."""

    name = "comfyui"
    supported_controls = frozenset(
        ("sampler", "scheduler", "steps", "cfg", "seed", "loras"))

    def _base(self) -> str | None:
        from ..config import clean_base_url, settings
        return clean_base_url(
            getattr(settings, "IMAGE_COMFYUI_URL", None)) or None

    def is_available(self) -> bool:
        return bool(self._base())

    def _checkpoint(self, client, base: str) -> str:
        from ..config import settings
        # P51B94-A: runtime-mutated spaces-only checkpoint
        # counted as configured; blank = first listed.
        checkpoint = (settings.IMAGE_COMFYUI_CHECKPOINT or "").strip()
        if checkpoint:
            return checkpoint
        resp = client.get(f"{base}/object_info/CheckpointLoaderSimple",
                          timeout=30)
        resp.raise_for_status()
        info = (resp.json() or {}).get("CheckpointLoaderSimple") or {}
        names = (((info.get("input") or {}).get("required") or {})
                 .get("ckpt_name") or [[]])[0]
        if not names:
            raise RuntimeError(
                "ComfyUI has no checkpoints installed; add one or set "
                "IMAGE_COMFYUI_CHECKPOINT.")
        return str(names[0])

    def workflow(self, checkpoint, prompt, negative_prompt, width, height,
                 controls) -> dict:
        """Default txt2img graph; LoRAs chain LoraLoader nodes."""
        from ..config import settings
        graph = {
            "1": {"class_type": "CheckpointLoaderSimple",
                  "inputs": {"ckpt_name": checkpoint}},
            "2": {"class_type": "CLIPTextEncode",
                  "inputs": {"text": prompt, "clip": ["1", 1]}},
            "3": {"class_type": "CLIPTextEncode",
                  "inputs": {"text": negative_prompt, "clip": ["1", 1]}},
            "4": {"class_type": "EmptyLatentImage",
                  "inputs": {"width": width, "height": height,
                             "batch_size": 1}},
            "5": {"class_type": "KSampler",
                  "inputs": {"model": ["1", 0], "positive": ["2", 0],
                             "negative": ["3", 0], "latent_image": ["4", 0],
                             "seed": (controls.seed if controls
                                      and controls.seed is not None else 0),
                             "steps": (controls.steps if controls
                                       and controls.steps
                                       else settings.IMAGE_DEFAULT_STEPS),
                             "cfg": (controls.cfg if controls
                                     and controls.cfg is not None else 7.0),
                             "sampler_name": (controls.sampler if controls
                                              and controls.sampler
                                              else "euler"),
                             "scheduler": (controls.scheduler if controls
                                           and controls.scheduler
                                           else "normal"),
                             "denoise": 1.0}},
            "6": {"class_type": "VAEDecode",
                  "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
            "7": {"class_type": "SaveImage",
                  "inputs": {"images": ["6", 0],
                             "filename_prefix": "sangam"}},
        }
        if controls and controls.loras:
            model_ref, clip_ref = ["1", 0], ["1", 1]
            for i, lora in enumerate(controls.loras):
                node = str(10 + i)
                graph[node] = {
                    "class_type": "LoraLoader",
                    "inputs": {"model": model_ref, "clip": clip_ref,
                               "lora_name": lora.name,
                               "strength_model": lora.weight,
                               "strength_clip": lora.weight}}
                model_ref, clip_ref = [node, 0], [node, 1]
            graph["5"]["inputs"]["model"] = model_ref
            graph["2"]["inputs"]["clip"] = clip_ref
            graph["3"]["inputs"]["clip"] = clip_ref
        return graph

    def generate(self, prompt, negative_prompt="", size="1024x1024", n=1,
                 controls=None):
        _check_controls(self.name, controls, self.supported_controls)
        base = self._base()
        if not base:
            raise RuntimeError(
                "This local image server is not connected yet, "
                "so no image was made. Connect it in Image "
                "settings, or use another image engine.")
        import time as _time
        import uuid as _uuid

        width, height = _parse_size(size)
        images: list[GeneratedImage] = []
        with sync_client(timeout=60) as client:
            try:
                checkpoint = self._checkpoint(client, base)
            except RuntimeError:
                raise
            except Exception as exc:
                raise RuntimeError(
                    "Your local image server did not answer, so "
                    "no image was made. Start it, check it in "
                    "Image settings, then try again.") from exc
            for _ in range(max(1, min(n, 4))):
                graph = self.workflow(checkpoint, prompt, negative_prompt,
                                      width, height, controls)
                resp = client.post(f"{base}/prompt", json={
                    "prompt": graph, "client_id": _uuid.uuid4().hex})
                resp.raise_for_status()
                prompt_id = (resp.json() or {}).get("prompt_id")
                if not prompt_id:
                    raise RuntimeError("ComfyUI did not accept the workflow")
                deadline = _time.monotonic() + 600
                entry = None
                while _time.monotonic() < deadline:
                    hist = client.get(f"{base}/history/{prompt_id}")
                    hist.raise_for_status()
                    entry = (hist.json() or {}).get(prompt_id)
                    if entry:
                        break
                    _time.sleep(1.0)
                if not entry:
                    raise RuntimeError(
                        "ComfyUI generation timed out after 600s")
                for node_out in (entry.get("outputs") or {}).values():
                    for img in node_out.get("images") or []:
                        view = client.get(f"{base}/view", params={
                            "filename": img.get("filename", ""),
                            "subfolder": img.get("subfolder", ""),
                            "type": img.get("type", "output")})
                        view.raise_for_status()
                        images.append(GeneratedImage(view.content, "image/png"))
        if not images:
            raise RuntimeError("ComfyUI returned no images")
        return images



# --- registry --------------------------------------------------------------------

_ENGINE_PREFERENCE = ("openai", "comfyui", "a1111", "local-diffusion")


def _build(name: str) -> ImageEngine | None:
    if name == "openai":
        return OpenAIImagesEngine()
    if name == "local-diffusion":
        return LocalDiffusionEngine()
    if name == "comfyui":
        return ComfyUIEngine()
    if name == "a1111":
        return A1111Engine()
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
    for name in ("openai", "comfyui", "a1111", "local-diffusion"):
        engine = _build(name)
        available = engine.is_available() if engine else False
        detail = ""
        if name in ("comfyui", "a1111"):
            # P51B8-B: status named the env var to set
            # ("set IMAGE_COMFYUI_URL") — jargon, no next step
            # a customer can take in the app.
            detail = ("configured local server" if available
                      else "This local image server is not "
                           "connected yet. Connect it in Image "
                           "settings, or use another image "
                           "engine.")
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
