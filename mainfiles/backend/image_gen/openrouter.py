"""OpenRouter's dedicated text-to-image API for Image Studio."""
from __future__ import annotations

import asyncio
import base64
import binascii
import io
import json
import math
import re

from httpx import AsyncClient, HTTPError, TimeoutException
from starlette.concurrency import run_in_threadpool

from .engines import GeneratedImage

_IMAGES_URL = "https://openrouter.ai/api/v1/images"
MODEL_SLUG_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*(?::free)?$"
_MAX_IMAGE_BYTES = 8 * 1024 * 1024
_MAX_ENCODED_IMAGE_BYTES = 4 * ((_MAX_IMAGE_BYTES + 2) // 3)
_MAX_CATALOG_BYTES = 2 * 1024 * 1024
_MAX_IMAGE_PIXELS = 4096 * 4096
_FORMATS = {"PNG": ("image/png", "png"), "JPEG": ("image/jpeg", "jpg"),
            "WEBP": ("image/webp", "webp"), "GIF": ("image/gif", "gif")}


class OpenRouterImageError(RuntimeError):
    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


def validate_key(value: str | None) -> str:
    key = (value or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,512}", key):
        raise OpenRouterImageError("Enter a valid OpenRouter API key for this tab.", 422)
    return key


async def _read_json(method: str, url: str, key: str, limit: int, timeout: float,
                     body: dict | None = None) -> dict:
    headers = {"Authorization": f"Bearer {key}", "Accept-Encoding": "identity"}
    try:
        async with asyncio.timeout(timeout):
            async with AsyncClient(timeout=timeout, follow_redirects=False) as client:
                async with client.stream(method, url, headers=headers, json=body) as response:
                    status = response.status_code
                    if status in {401, 403}:
                        raise OpenRouterImageError("OpenRouter rejected this API key or its permissions.", 422)
                    if status == 402:
                        raise OpenRouterImageError("OpenRouter reported insufficient credits.", 402)
                    if status == 429:
                        raise OpenRouterImageError("OpenRouter is rate limiting image requests. Try again later.", 429)
                    if not response.is_success:
                        raise OpenRouterImageError("OpenRouter could not complete the image request.")
                    if response.headers.get("content-encoding", "identity").lower() != "identity":
                        raise OpenRouterImageError("OpenRouter returned an unsupported response encoding.")
                    raw = bytearray()
                    async for chunk in response.aiter_bytes(chunk_size=65536):
                        if len(raw) + len(chunk) > limit:
                            raise OpenRouterImageError("The OpenRouter response exceeded the size limit.")
                        raw.extend(chunk)
        data = json.loads(raw)
    except (TimeoutError, TimeoutException):
        raise OpenRouterImageError("OpenRouter did not answer before the request timed out.", 504) from None
    except (HTTPError, UnicodeError, ValueError):
        raise OpenRouterImageError("Could not read the OpenRouter response.") from None
    if not isinstance(data, dict):
        raise OpenRouterImageError("OpenRouter returned an invalid response.")
    return data


def _catalog_model(entry: object) -> dict[str, str] | None:
    if not isinstance(entry, dict):
        return None
    slug = entry.get("id")
    if not isinstance(slug, str) or len(slug) > 200 or not re.fullmatch(MODEL_SLUG_PATTERN, slug):
        return None
    architecture = entry.get("architecture")
    if not isinstance(architecture, dict):
        return None
    inputs, outputs = architecture.get("input_modalities"), architecture.get("output_modalities")
    if not isinstance(inputs, list) or "text" not in inputs or not isinstance(outputs, list) or "image" not in outputs:
        return None
    parameters = entry.get("supported_parameters")
    references = parameters.get("input_references") if isinstance(parameters, dict) else None
    if isinstance(references, dict) and isinstance(references.get("min"), (int, float)) and references["min"] > 0:
        return None
    name = entry.get("name")
    return {"id": slug, "name": name.strip()[:200] if isinstance(name, str) and name.strip() else slug}


async def list_image_models(key: str) -> list[dict[str, str]]:
    response = await _read_json("GET", f"{_IMAGES_URL}/models", key, _MAX_CATALOG_BYTES, 15)
    entries = response.get("data")
    if not isinstance(entries, list):
        raise OpenRouterImageError("OpenRouter returned an invalid image model list.")
    models = {}
    for entry in entries:
        if model := _catalog_model(entry):
            models[model["id"]] = model
    return sorted(models.values(), key=lambda model: (model["name"].casefold(), model["id"]))


def _decode_image(result: object) -> tuple[GeneratedImage, str]:
    # P4-G7: PIL is only needed to decode a generated image; importing it
    # at module level taxed every cold start (~0.10 s).
    from PIL import Image

    encoded = result.get("b64_json") if isinstance(result, dict) else None
    if not isinstance(encoded, str) or not encoded or len(encoded) > _MAX_ENCODED_IMAGE_BYTES:
        raise OpenRouterImageError("OpenRouter did not return an inline image within the size limit.")
    try:
        content = base64.b64decode(encoded, validate=True)
        if len(content) > _MAX_IMAGE_BYTES:
            raise ValueError("Image exceeds the size limit")
        with Image.open(io.BytesIO(content), formats=list(_FORMATS)) as image:
            if image.width * image.height > _MAX_IMAGE_PIXELS:
                raise ValueError("Image exceeds the pixel limit")
            mime_type, extension = _FORMATS[image.format]
            image.verify()
    except (binascii.Error, Image.DecompressionBombError, KeyError, OSError, SyntaxError, ValueError):
        raise OpenRouterImageError("OpenRouter returned an unsupported or damaged image.") from None
    return GeneratedImage(content, mime_type), extension


async def generate_image(key: str, model: str, prompt: str) -> tuple[GeneratedImage, str, int | float | None]:
    if not any(entry["id"] == model for entry in await list_image_models(key)):
        raise OpenRouterImageError("Choose a text-to-image model from the OpenRouter image catalog.", 422)

    response = await _read_json("POST", _IMAGES_URL, key, _MAX_ENCODED_IMAGE_BYTES + 65536, 120,
                                {"model": model, "prompt": prompt, "response_format": "b64_json"})
    results = response.get("data")
    if not isinstance(results, list) or len(results) != 1:
        raise OpenRouterImageError("OpenRouter did not return exactly one image.")
    image, extension = await run_in_threadpool(_decode_image, results[0])
    usage = response.get("usage")
    cost = usage.get("cost") if isinstance(usage, dict) else None
    if type(cost) not in {int, float} or not (0 <= cost < math.inf):
        cost = None
    return image, extension, cost
