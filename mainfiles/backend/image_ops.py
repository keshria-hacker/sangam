"""
backend/image_ops.py — image operations on the engine abstraction
(Batch 7, local diffusion feature set minus FaceSwap).

Capability matrix (mirrors image_gen/engines.py docstring):
  op            openai engine                   local diffusion engine
  vary          variations() API call           unsupported -> 422
  upscale       API does not offer it           unsupported
                -> Pillow lanczos local resize, labelled "local resize,
                   not AI upscaling"; if Pillow is absent -> 422
  inpaint       edits() with a mask             unsupported -> 422
  outpaint      edits() with a generated        unsupported -> 422
                border mask (Pillow) or caller mask
  image-prompt  edits() with source image       unsupported -> 422
  describe      NOT here: chat-provider vision path in image_routes.py

Unsupported always means HTTP 422 with a plain message — never a fake
image, never a silent no-op. The ops layer checks for the engine
method (variations/edits/upscale); a fake engine in tests that defines
the method counts as supporting the op.

Deferred (not in this batch, noted not built): prompt weights,
wildcards, LoRA, embeddings, sampler/scheduler/sharpness controls,
FaceSwap (excluded: consent-sensitive).
"""
from __future__ import annotations

import io
import re as _re

from .image_gen.engines import GeneratedImage


class UnsupportedOp(RuntimeError):
    """An op the resolved engine does not support (maps to HTTP 422)."""


def get_engine():
    """Resolve the configured image engine (cached, see image_gen.service)."""
    from .image_gen import service

    return service._get_engine()


def _require_engine():
    engine = get_engine()
    if engine is None:
        raise UnsupportedOp(
            "No image engine available. Set IMAGE_OPENAI_API_KEY or run a "
            "local OpenAI-compatible image server."
        )
    return engine


def _method(engine, *names):
    for name in names:
        fn = getattr(engine, name, None)
        if callable(fn):
            return fn
    return None


def vary(image_bytes: bytes, strength: str = "subtle", engine=None) -> tuple[list[GeneratedImage], str]:
    """Vary an image. OpenAI's variations endpoint takes no strength
    parameter, so strength is recorded as advisory only."""
    engine = engine or _require_engine()
    fn = _method(engine, "vary", "variations")
    if fn is None:
        raise UnsupportedOp(f"Vary is not supported by the {getattr(engine, 'name', 'current')} engine.")
    return fn(image_bytes), f"engine variations (strength '{strength}' is advisory; the variations API takes no strength parameter)"


def upscale(image_bytes: bytes, factor: float = 2.0, engine=None) -> tuple[list[GeneratedImage], str]:
    """Upscale. Engine-native if offered, else Pillow lanczos resize."""
    engine = engine or _require_engine()
    fn = _method(engine, "upscale")
    if fn is not None:
        return fn(image_bytes, factor), "engine upscaling"
    try:
        from PIL import Image  # type: ignore[import-not-found]

        img = Image.open(io.BytesIO(image_bytes))
        img.load()
        w, h = img.size
        resized = img.resize((max(1, round(w * factor)), max(1, round(h * factor))), Image.LANCZOS)
        buf = io.BytesIO()
        resized.save(buf, format="PNG")
    except ImportError as exc:
        raise UnsupportedOp(
            f"Upscaling is not supported by the {getattr(engine, 'name', 'current')} engine, "
            "and Pillow is not installed for a local resize."
        ) from exc
    except Exception as exc:  # noqa: BLE001
        raise UnsupportedOp(f"Pillow could not resize this image for a local upscale: {exc}") from exc
    return [GeneratedImage(buf.getvalue(), "image/png")], "local resize, not AI upscaling"


def _border_mask(image_bytes: bytes, factor: float = 1.5) -> tuple[bytes, bytes]:
    """Build an outpaint canvas + mask with Pillow.

    Returns (expanded_image, mask): the original centered on a larger
    transparent canvas, and a mask that is opaque over the original
    (keep) and transparent at the border (edit) — OpenAI mask semantics.
    """
    from PIL import Image

    img = Image.open(io.BytesIO(image_bytes)).convert("RGBA")
    img.load()
    w, h = img.size
    nw, nh = max(1, round(w * factor)), max(1, round(h * factor))
    canvas = Image.new("RGBA", (nw, nh), (0, 0, 0, 0))
    canvas.paste(img, ((nw - w) // 2, (nh - h) // 2))
    mask = Image.new("RGBA", (nw, nh), (0, 0, 0, 0))
    mask.paste((0, 0, 0, 255), ((nw - w) // 2, (nh - h) // 2, (nw - w) // 2 + w, (nh - h) // 2 + h))
    img_buf, mask_buf = io.BytesIO(), io.BytesIO()
    canvas.save(img_buf, format="PNG")
    mask.save(mask_buf, format="PNG")
    return img_buf.getvalue(), mask_buf.getvalue()


def inpaint(image_bytes: bytes, prompt: str, mask_bytes: bytes | None = None, engine=None) -> tuple[list[GeneratedImage], str]:
    """Inpaint the masked area. A mask is required (the caller uploads a
    PNG mask); without one the op cannot know what to change."""
    engine = engine or _require_engine()
    fn = _method(engine, "edits", "edit", "inpaint")
    if fn is None:
        raise UnsupportedOp(f"Inpaint is not supported by the {getattr(engine, 'name', 'current')} engine.")
    if mask_bytes is None:
        raise UnsupportedOp("Inpaint needs a mask image (PNG) marking the area to repaint.")
    return fn(image_bytes, prompt, mask_bytes), "engine edits with mask"


def outpaint(image_bytes: bytes, prompt: str, mask_bytes: bytes | None = None, engine=None) -> tuple[list[GeneratedImage], str]:
    """Outpaint the border. With no caller mask, Pillow builds an expanded
    canvas + border mask; without Pillow, a mask is required."""
    engine = engine or _require_engine()
    fn = _method(engine, "edits", "edit", "outpaint")
    if fn is None:
        raise UnsupportedOp(f"Outpaint is not supported by the {getattr(engine, 'name', 'current')} engine.")
    if mask_bytes is None:
        try:
            image_bytes, mask_bytes = _border_mask(image_bytes)
        except ImportError as exc:
            raise UnsupportedOp("Outpaint needs a mask image (PNG), or Pillow installed to build one.") from exc
    return fn(image_bytes, prompt, mask_bytes), "engine edits with border mask"


def image_prompt(image_bytes: bytes, prompt: str, engine=None) -> tuple[list[GeneratedImage], str]:
    """Image-prompt (img2img): source image + prompt via edits."""
    engine = engine or _require_engine()
    fn = _method(engine, "edits", "edit", "image_prompt")
    if fn is None:
        raise UnsupportedOp(f"Image-prompt is not supported by the {getattr(engine, 'name', 'current')} engine.")
    return fn(image_bytes, prompt, None), "engine edits with source image"


def feather_mask(mask_bytes: bytes, radius: float = 2.0) -> bytes:
    """Feather a caller-supplied PNG mask (Gaussian blur on alpha).

    The server never invents a mask: input must be a PNG mask, and
    feathering only softens its existing edges. Raises UnsupportedOp
    without Pillow or on a bad image.
    """
    try:
        from PIL import Image, ImageFilter
    except Exception as exc:  # noqa: BLE001
        raise UnsupportedOp("Pillow is not installed for mask feathering.") from exc
    try:
        img = Image.open(io.BytesIO(mask_bytes)).convert("RGBA")
        alpha = img.getchannel("A").filter(ImageFilter.GaussianBlur(radius))
        img.putalpha(alpha)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()
    except UnsupportedOp:
        raise
    except Exception as exc:  # noqa: BLE001
        raise UnsupportedOp(f"Mask is not a readable PNG: {exc}") from exc


# ------------------------------------------------------------ Vision batch:
# deterministic local edits (D-VIS-3). These ops are pure Pillow and
# need NO image engine at all — unlike vary/inpaint/outpaint/
# image-prompt above, which resolve an engine first. General
# instruction-driven editing ("repaint this area", "change the
# background to ...") stays provider-dependent and is NOT mapped here:
# parse_edit_instruction raises UnsupportedOp for anything outside the
# vocabulary below, so the server never pretends to have edited what
# it did not.

def _open_rgb(image_bytes: bytes):
    """Decode image bytes to a Pillow RGB image (raises UnsupportedOp
    on unreadable bytes — a caller error, never a silent no-op)."""
    try:
        from PIL import Image
    except Exception as exc:  # noqa: BLE001
        raise UnsupportedOp("Pillow is not installed for local image editing.") from exc
    try:
        img = Image.open(io.BytesIO(image_bytes))
        img.load()
        return img.convert("RGB")
    except Exception as exc:  # noqa: BLE001
        raise UnsupportedOp(f"Not a readable image: {exc}") from exc


def _encode_png(img) -> list[GeneratedImage]:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return [GeneratedImage(buf.getvalue(), "image/png")]


def rotate_local(image_bytes: bytes, degrees: float) -> tuple[list[GeneratedImage], str]:
    """Rotate by degrees clockwise (Pillow rotates counter-clockwise,
    so the sign is flipped here); the canvas expands to fit."""
    img = _open_rgb(image_bytes)
    return _encode_png(img.rotate(-degrees, expand=True)), f"local rotate {degrees} degrees clockwise"


def flip_local(image_bytes: bytes, direction: str) -> tuple[list[GeneratedImage], str]:
    """Flip horizontally (left-right mirror) or vertically (up-down)."""
    from PIL import Image as _Image

    img = _open_rgb(image_bytes)
    if direction == "horizontal":
        return _encode_png(img.transpose(_Image.FLIP_LEFT_RIGHT)), "local flip horizontal"
    if direction == "vertical":
        return _encode_png(img.transpose(_Image.FLIP_TOP_BOTTOM)), "local flip vertical"
    raise UnsupportedOp(f"Unknown flip direction: {direction!r} (expected horizontal or vertical).")


def grayscale_local(image_bytes: bytes) -> tuple[list[GeneratedImage], str]:
    """Black-and-white: luminance, saved back as RGB PNG."""
    img = _open_rgb(image_bytes)
    return _encode_png(img.convert("L").convert("RGB")), "local grayscale (black and white)"


def crop_local(image_bytes: bytes, width: int, height: int) -> tuple[list[GeneratedImage], str]:
    """Centre crop to width x height. A crop larger than the image is
    a caller error (never silently padded)."""
    img = _open_rgb(image_bytes)
    w, h = img.size
    if width < 1 or height < 1 or width > w or height > h:
        raise UnsupportedOp(
            f"Centre crop {width}x{height} does not fit this image ({w}x{h}).")
    left, top = (w - width) // 2, (h - height) // 2
    return _encode_png(img.crop((left, top, left + width, top + height))), f"local centre crop {width}x{height}"


def resize_local(image_bytes: bytes, width: int, height: int) -> tuple[list[GeneratedImage], str]:
    """Resize to exact dimensions (Pillow lanczos — a resize, not AI
    upscaling; labelled as such in the method string)."""
    from PIL import Image as _Image

    img = _open_rgb(image_bytes)
    if width < 1 or height < 1:
        raise UnsupportedOp("Resize dimensions must be >= 1.")
    return _encode_png(img.resize((width, height), _Image.LANCZOS)), f"local resize to {width}x{height}, not AI upscaling"


_ROTATE_RE = _re.compile(
    r"^\s*rotate\s+(?P<deg>\d+(?:\.\d+)?)\s*(?:°|deg(?:rees?)?)?\s*"
    r"(?P<dir>clockwise|counter-?clockwise|counter|left|right)?\s*$")
_FLIP_RE = _re.compile(r"^\s*flip\s+(?P<dir>horizontally|horizontal|vertically|vertical)\s*$")
_GRAY_RE = _re.compile(
    r"^\s*(?:make\s+(?:it\s+)?)?(?:black\s+and\s+white|grayscale|greyscale)\s*$")
_CROP_RE = _re.compile(
    r"^\s*crop(?:\s+to)?\s+(?P<w>\d+)\s*[x×]\s*(?P<h>\d+)\s*$")
_RESIZE_RE = _re.compile(
    r"^\s*resize(?:\s+to)?\s+(?P<w>\d+)\s*[x×]\s*(?P<h>\d+)\s*$")


def parse_edit_instruction(instruction: str) -> tuple[str, dict]:
    """Map a natural-language edit instruction to one local op.

    Returns ``(op_name, kwargs)`` where op_name is one of
    ``rotate``/``flip``/``grayscale``/``crop``/``resize``. Anything
    outside the documented vocabulary raises UnsupportedOp naming the
    provider-dependent remainder — the server never pretends a
    generation-provider edit happened locally.
    """
    text = (instruction or "").strip().lower()
    if not text:
        raise UnsupportedOp("An edit instruction is required.")
    match = _ROTATE_RE.match(text)
    if match:
        degrees = float(match.group("deg"))
        direction = (match.group("dir") or "clockwise").replace("-", "")
        if direction in ("counterclockwise", "counter", "left"):
            degrees = -degrees % 360
        return "rotate", {"degrees": degrees}
    match = _FLIP_RE.match(text)
    if match:
        direction = match.group("dir")
        return "flip", {"direction": "horizontal" if direction.startswith("horiz") else "vertical"}
    if _GRAY_RE.match(text):
        return "grayscale", {}
    match = _CROP_RE.match(text)
    if match:
        return "crop", {"width": int(match.group("w")), "height": int(match.group("h"))}
    match = _RESIZE_RE.match(text)
    if match:
        return "resize", {"width": int(match.group("w")), "height": int(match.group("h"))}
    raise UnsupportedOp(
        "This edit needs a generation provider (general instruction-driven "
        "editing is provider-dependent). Supported locally: rotate N degrees, "
        "flip horizontal/vertical, black and white, crop to WxH, resize to WxH.")


_LOCAL_EDIT_OPS = {
    "rotate": rotate_local,
    "flip": flip_local,
    "grayscale": grayscale_local,
    "crop": crop_local,
    "resize": resize_local,
}


def edit_by_instruction(image_bytes: bytes, instruction: str) -> tuple[list[GeneratedImage], str]:
    """Parse an instruction and run the mapped local op."""
    op_name, kwargs = parse_edit_instruction(instruction)
    return _LOCAL_EDIT_OPS[op_name](image_bytes, **kwargs)


# ------------------------------------------------------------ P8-MEDIA-1:
# remove-background, multi-reference edit, two-photo compare.

def remove_background(image_bytes: bytes, tolerance: int = 24,
                      engine=None) -> tuple[list[GeneratedImage], str]:
    """Remove the background, honestly labelled by method.

    Engine-native when the resolved engine offers ``remove_background``
    (provider segmentation). Otherwise a local solid-background
    removal: the background colour is sampled from the corners and
    only border-connected pixels within ``tolerance`` of it become
    transparent. That is exact for product shots / logos on a solid
    backdrop and is NOT AI segmentation — the method string says so,
    and a busy photo background will only partially clear.
    """
    engine = engine if engine is not None else get_engine()
    fn = _method(engine, "remove_background") if engine is not None else None
    if fn is not None:
        return fn(image_bytes), "engine remove-background"
    try:
        from PIL import Image, ImageChops, ImageDraw
    except Exception as exc:  # noqa: BLE001
        raise UnsupportedOp("Pillow is not installed for local background removal.") from exc
    try:
        img = Image.open(io.BytesIO(image_bytes)).convert("RGBA")
        img.load()
    except Exception as exc:  # noqa: BLE001
        raise UnsupportedOp(f"Not a readable image: {exc}") from exc
    w, h = img.size
    corners = [img.getpixel((0, 0)), img.getpixel((w - 1, 0)),
               img.getpixel((0, h - 1)), img.getpixel((w - 1, h - 1))]
    bg = tuple(sum(c[i] for c in corners) // 4 for i in range(3))
    # Per-pixel distance from the sampled background colour, thresholded.
    diff = ImageChops.difference(img.convert("RGB"),
                                 Image.new("RGB", (w, h), bg)).convert("L")
    near = diff.point(lambda v: 255 if v <= tolerance else 0)
    # Keep only the border-connected part of the near-background mask:
    # flood-fill it from each corner on a copy, then intersect.
    flood = near.copy()
    for xy in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):
        if flood.getpixel(xy) == 255:
            ImageDraw.floodfill(flood, xy, 128)
    connected = flood.point(lambda v: 255 if v == 128 else 0)
    alpha = img.getchannel("A")
    cleared = ImageChops.subtract(alpha, connected)
    img.putalpha(cleared)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return ([GeneratedImage(buf.getvalue(), "image/png")],
            "local solid-background removal (corner-sampled colour, "
            "border-connected only) — not AI segmentation")


def image_prompt_multi(images: list[bytes], prompt: str,
                       engine=None) -> tuple[list[GeneratedImage], str]:
    """Multi-reference edit: first image edited, rest are references.

    Only engines with an ``edits_multi`` method support it; anything
    else is a plain UnsupportedOp — references are never silently
    dropped to fake a multi-reference edit with one image.
    """
    if len(images) < 2:
        raise UnsupportedOp("Multi-reference edit needs at least two images.")
    engine = engine or _require_engine()
    fn = _method(engine, "edits_multi")
    if fn is None:
        raise UnsupportedOp(
            f"Multi-reference edit is not supported by the "
            f"{getattr(engine, 'name', 'current')} engine.")
    return fn(images, prompt), f"engine edits with {len(images)} reference images"


def compare_images(first: bytes, second: bytes) -> dict:
    """Deterministic two-photo compare (P8-MEDIA-1).

    Structural facts only: dimensions, whether the pixels are
    identical, mean absolute per-channel difference, and the share
    of pixels changed beyond a small threshold. When sizes differ
    the second image is resized to the first for the diff and the
    result says so — never a silent apples-to-oranges number.
    """
    try:
        from PIL import Image, ImageChops, ImageStat
    except Exception as exc:  # noqa: BLE001
        raise UnsupportedOp("Pillow is not installed for image compare.") from exc
    try:
        a = Image.open(io.BytesIO(first)).convert("RGB"); a.load()
        b = Image.open(io.BytesIO(second)).convert("RGB"); b.load()
    except Exception as exc:  # noqa: BLE001
        raise UnsupportedOp(f"Not a readable image: {exc}") from exc
    resized = b.size != a.size
    if resized:
        b = b.resize(a.size, Image.LANCZOS)
    diff = ImageChops.difference(a, b)
    mean_abs = sum(ImageStat.Stat(diff).mean) / 3
    gray = diff.convert("L")
    changed = sum(1 for v in gray.getdata() if v > 8)
    total = a.size[0] * a.size[1]
    return {
        "first_size": list(a.size),
        "second_size": list(Image.open(io.BytesIO(second)).size),
        "second_resized_for_compare": resized,
        "identical_pixels": mean_abs == 0,
        "mean_abs_diff": round(mean_abs, 3),
        "changed_pixel_share": round(changed / total, 4) if total else 0,
        "note": ("Deterministic pixel comparison only — it says how "
                 "much changed, not what changed."),
    }
