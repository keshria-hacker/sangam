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


# P16-STRESS: one weak-laptop pixel bound for EVERY local Pillow op.
# The vision-batch ops already enforced it via _open_image, but
# upscale / border-mask / feather / remove-background / compare
# decoded unbounded: a 337 KB solid PNG can declare 108 MP and
# decode to ~324 MB (upscale then multiplies it by factor^2).
MAX_LOCAL_PIXELS = 40_000_000


def _check_pixel_cap(width: int, height: int) -> None:
    if width * height > MAX_LOCAL_PIXELS:
        raise UnsupportedOp(
            f"This image is {width}x{height} — too large to "
            "edit on this device. Resize it smaller first.")


def get_engine():
    """Resolve the configured image engine (cached, see image_gen.service)."""
    from .image_gen import service

    return service._get_engine()


def _require_engine():
    engine = get_engine()
    if engine is None:
        raise UnsupportedOp(
            "No image engine available — image making is not set up "
            "on this Sangam yet, so nothing was made. It needs "
            "an image model: an OpenAI image key "
            "in Image settings, a "
            "local image server, or local diffusion. Set one "
            "up, then try again."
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
    """Upscale. Engine-native if offered, else Pillow lanczos resize.

    G4: no engine at all still gets the labelled local resize — the
    UI promises "making a picture bigger on this device is a plain
    resize", so demanding an image engine first broke that promise
    for exactly the no-model user it was written for."""
    if engine is None:
        engine = get_engine()
    fn = _method(engine, "upscale") if engine is not None else None
    if fn is not None:
        return fn(image_bytes, factor), "engine upscaling"
    try:
        from PIL import Image  # type: ignore[import-not-found]

        img = Image.open(io.BytesIO(image_bytes))
        _check_pixel_cap(*img.size)
        img.load()
        w, h = img.size
        # Output bound too: factor 4 on a 32 MP image is 512 MP out.
        _check_pixel_cap(max(1, round(w * factor)),
                         max(1, round(h * factor)))
        resized = img.resize((max(1, round(w * factor)), max(1, round(h * factor))), Image.LANCZOS)
        buf = io.BytesIO()
        resized.save(buf, format="PNG")
    except ImportError as exc:
        raise UnsupportedOp(
            "Making this image bigger is not available on this "
            "Sangam yet. Nothing was made."
        ) from exc
    except UnsupportedOp:
        raise
    except Exception as exc:  # noqa: BLE001
        raise UnsupportedOp("This image is damaged and cannot be opened. Choose the picture again, or a different copy of it. Nothing was made.") from exc
    return [GeneratedImage(buf.getvalue(), "image/png")], "local resize, not AI upscaling"


def _border_mask(image_bytes: bytes, factor: float = 1.5) -> tuple[bytes, bytes]:
    """Build an outpaint canvas + mask with Pillow.

    Returns (expanded_image, mask): the original centered on a larger
    transparent canvas, and a mask that is opaque over the original
    (keep) and transparent at the border (edit) — OpenAI mask semantics.
    """
    from PIL import Image

    opened = Image.open(io.BytesIO(image_bytes))
    _check_pixel_cap(*opened.size)
    img = opened.convert("RGBA")
    img.load()
    w, h = img.size
    nw, nh = max(1, round(w * factor)), max(1, round(h * factor))
    _check_pixel_cap(nw, nh)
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
            raise UnsupportedOp("Paint a mask picture marking the area to add around, then try again. Nothing was made.") from exc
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
        raise UnsupportedOp("The picture tools are not installed on this computer, so the mask cannot be softened here. Nothing was made.") from exc
    try:
        opened = Image.open(io.BytesIO(mask_bytes))
        _check_pixel_cap(*opened.size)
        img = opened.convert("RGBA")
        alpha = img.getchannel("A").filter(ImageFilter.GaussianBlur(radius))
        img.putalpha(alpha)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()
    except UnsupportedOp:
        raise
    except Exception as exc:  # noqa: BLE001
        raise UnsupportedOp("That mask picture could not be read. Paint the mask again, then try once more. Nothing was made.") from exc


# ------------------------------------------------------------ Vision batch:
# deterministic local edits (D-VIS-3). These ops are pure Pillow and
# need NO image engine at all — unlike vary/inpaint/outpaint/
# image-prompt above, which resolve an engine first. General
# instruction-driven editing ("repaint this area", "change the
# background to ...") stays provider-dependent and is NOT mapped here:
# parse_edit_instruction raises UnsupportedOp for anything outside the
# vocabulary below, so the server never pretends to have edited what
# it did not.

def _open_image(image_bytes: bytes):
    """Decode + apply EXIF orientation (phone photos are stored
    sideways with a rotation flag; ignoring it edits a sideways
    picture). Pixel count is bounded before decoding the raster."""
    try:
        from PIL import Image, ImageOps  # noqa: PLC0415 — lazy Pillow
    except Exception as exc:  # noqa: BLE001
        raise UnsupportedOp("The picture tools are not installed on this computer, so this edit cannot be done here. Nothing was made.") from exc
    try:
        img = Image.open(io.BytesIO(image_bytes))
    except Exception as exc:  # noqa: BLE001
        raise UnsupportedOp("This image is damaged and cannot be opened. Choose the picture again, or a different copy of it. Nothing was made.") from exc
    _check_pixel_cap(*img.size)
    try:
        img.load()
    except Exception as exc:  # noqa: BLE001
        raise UnsupportedOp("This image is damaged and cannot be opened. Choose the picture again, or a different copy of it. Nothing was made.") from exc
    return ImageOps.exif_transpose(img)


def _flatten_white(img):
    """RGBA/LA/P-with-transparency onto white (what a person sees on a
    page), never Pillow's default black."""
    from PIL import Image  # noqa: PLC0415 — lazy Pillow

    rgba = img.convert("RGBA")
    background = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
    return Image.alpha_composite(background, rgba).convert("RGB")


def _open_rgb(image_bytes: bytes):
    """Decode image bytes to a Pillow RGB image (raises UnsupportedOp
    on unreadable bytes — a caller error, never a silent no-op)."""
    img = _open_image(image_bytes)
    if img.mode in ("RGBA", "LA") or (
            img.mode == "P" and "transparency" in img.info):
        return _flatten_white(img)
    return img.convert("RGB")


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
    if width * height > MAX_LOCAL_PIXELS:
        raise UnsupportedOp(
            f"Resize to {width}x{height} is too large for this device "
            f"(max {MAX_LOCAL_PIXELS // 1_000_000} megapixels).")
    return _encode_png(img.resize((width, height), _Image.LANCZOS)), f"local resize to {width}x{height}, not AI upscaling"


def adjust_local(image_bytes: bytes, kind: str,
                 percent: float) -> tuple[list[GeneratedImage], str]:
    """Brightness/contrast/colour/sharpness by a signed percent
    (Pillow ImageEnhance; deterministic, no AI)."""
    from PIL import ImageEnhance  # noqa: PLC0415 — lazy Pillow

    enhancers = {"brightness": ImageEnhance.Brightness,
                 "contrast": ImageEnhance.Contrast,
                 "colour": ImageEnhance.Color,
                 "sharpness": ImageEnhance.Sharpness}
    if kind not in enhancers:
        raise UnsupportedOp(f"Unknown adjustment: {kind!r}.")
    # SWARM-E: a JSON caller sending 20.0/12.5 crashed on the
    # %d label with a raw ValueError instead of adjusting.
    if isinstance(percent, bool) \
            or not isinstance(percent, (int, float)) \
            or not -90 <= percent <= 200:
        raise UnsupportedOp("Adjustment must be between -90% and +200%.")
    img = _open_rgb(image_bytes)
    out = enhancers[kind](img).enhance(1 + percent / 100)
    return _encode_png(out), f"local {kind} {percent:+g}%"


def blur_local(image_bytes: bytes,
               radius: float = 2.0) -> tuple[list[GeneratedImage], str]:
    from PIL import ImageFilter  # noqa: PLC0415 — lazy Pillow

    if not 0 < radius <= 50:
        raise UnsupportedOp("Blur radius must be between 0 and 50.")
    img = _open_rgb(image_bytes)
    return _encode_png(img.filter(ImageFilter.GaussianBlur(radius))), \
        f"local blur radius {radius:g}"


def crop_aspect_local(image_bytes: bytes, ratio_w: int,
                      ratio_h: int) -> tuple[list[GeneratedImage], str]:
    """Centre crop to an aspect ratio (square, 16:9, 4:5, …) — the
    crop a person actually asks for, without pixel arithmetic."""
    if ratio_w < 1 or ratio_h < 1 or ratio_w > 100 or ratio_h > 100:
        raise UnsupportedOp("Crop ratio parts must be between 1 and 100.")
    img = _open_rgb(image_bytes)
    w, h = img.size
    if w * ratio_h > h * ratio_w:
        new_w, new_h = max(1, h * ratio_w // ratio_h), h
    else:
        new_w, new_h = w, max(1, w * ratio_h // ratio_w)
    left, top = (w - new_w) // 2, (h - new_h) // 2
    return _encode_png(img.crop((left, top, left + new_w, top + new_h))), \
        f"local centre crop to {ratio_w}:{ratio_h} ({new_w}x{new_h})"


def convert_local(image_bytes: bytes, format: str,
                  quality: int = 85) -> tuple[list[GeneratedImage], str]:
    """Convert/compress to JPG, PNG or WebP locally. JPG cannot hold
    transparency, so clear areas become white (stated in the method);
    PNG/WebP keep transparency."""
    fmt = {"jpg": "jpeg", "jpeg": "jpeg", "png": "png",
           "webp": "webp"}.get((format or "").lower())
    if fmt is None:
        raise UnsupportedOp(
            f"Cannot convert to {format!r} locally — use jpg, png or webp.")
    if not 1 <= quality <= 100:
        raise UnsupportedOp("Quality must be between 1 and 100.")
    img = _open_image(image_bytes)
    buf = io.BytesIO()
    if fmt == "jpeg":
        _flatten_white(img).save(buf, format="JPEG", quality=quality)
        return [GeneratedImage(buf.getvalue(), "image/jpeg")], \
            f"local convert to JPG quality {quality} (clear areas become white)"
    img.convert("RGBA").save(
        buf, format=fmt.upper(),
        **({"quality": quality} if fmt == "webp" else {}))
    label = "PNG" if fmt == "png" else f"WebP quality {quality}"
    return [GeneratedImage(buf.getvalue(), f"image/{fmt}")], \
        f"local convert to {label} (transparency kept)"


def sepia_local(image_bytes: bytes) -> tuple[list[GeneratedImage], str]:
    """Warm old-photo tone, locally (P20-CREATIVE-EVERYDAY).

    Standard sepia matrix on the flattened picture; deterministic,
    no provider. Transparency flattens on white like other local ops.
    """
    img = _open_rgb(image_bytes)
    out = img.convert("RGB", (
        0.393, 0.769, 0.189, 0,
        0.349, 0.686, 0.168, 0,
        0.272, 0.534, 0.131, 0))
    return _encode_png(out), "local sepia (warm old-photo tone)"


def invert_local(image_bytes: bytes) -> tuple[list[GeneratedImage], str]:
    """Invert colours locally (negative), transparency on white first."""
    from PIL import ImageOps  # noqa: PLC0415 — lazy Pillow

    img = _open_rgb(image_bytes)
    return _encode_png(ImageOps.invert(img)), "local invert colours"


def _pil_extras():
    """Lazy Pillow extras for the P23 finishing ops (one import)."""
    from PIL import Image, ImageChops, ImageOps  # noqa: PLC0415

    return Image, ImageOps, ImageChops


def duotone_local(image_bytes: bytes) -> tuple[list[GeneratedImage], str]:
    """Two-colour poster look, locally (P23-CREATIVE-EVERYDAY).

    Shadows become deep ink blue, highlights warm paper, midtones
    marigold — Sangam's own palette, computed from brightness only.
    Transparency flattens on white like sepia/invert.
    """
    img = _open_rgb(image_bytes)
    out = _pil_extras()[1].colorize(
        img.convert("L"), black=(24, 32, 72), white=(250, 232, 200),
        mid=(196, 120, 40))
    return _encode_png(out), "local duotone (ink and paper poster look)"


def vignette_local(image_bytes: bytes) -> tuple[list[GeneratedImage], str]:
    """Darken the corners gently, locally (P23-CREATIVE-EVERYDAY).

    A radial falloff built small and scaled up, so a weak laptop
    never does per-pixel maths at full size. Centre stays itself.
    """
    img = _open_rgb(image_bytes)
    small = 256
    mask = _pil_extras()[0].new("L", (small, small))
    pixels = mask.load()
    centre = (small - 1) / 2
    for y in range(small):
        for x in range(small):
            dist = (((x - centre) / centre) ** 2
                    + ((y - centre) / centre) ** 2) ** 0.5
            # 1.0 at centre, ~0.45 in the corners, smooth between.
            factor = 1.0 - 0.55 * min(1.0, max(0.0, (dist - 0.45) / 0.95)) ** 1.5
            pixels[x, y] = round(255 * factor)
    factor_img = mask.resize(
        img.size, _pil_extras()[0].BILINEAR).convert("RGB")
    out = _pil_extras()[2].multiply(img, factor_img)
    return _encode_png(out), "local vignette (corners darkened)"


def sketch_local(image_bytes: bytes) -> tuple[list[GeneratedImage], str]:
    """Pencil-sketch look, locally (P24-CREATIVE-EVERYDAY).

    The classic dodge blend: grey photo over a blurred inverted
    copy of itself, so flat areas go paper-white and edges stay as
    pencil lines. Fixed Pillow expression — no user input reaches
    it — and no AI drawing is claimed. Transparency flattens on
    white like sepia/invert.
    """
    from PIL import ImageFilter, ImageMath, ImageOps  # noqa: PLC0415

    grey = _open_rgb(image_bytes).convert("L")
    radius = max(2, min(grey.size) // 60)
    blurred_inverse = ImageOps.invert(grey).filter(
        ImageFilter.GaussianBlur(radius))
    out = ImageMath.lambda_eval(
        lambda env: env["convert"](
            env["a"] * 255 / (255 - env["b"] + 1), "L"),
        a=grey, b=blurred_inverse).convert("RGB")
    return _encode_png(out), "local pencil sketch (grey drawing look)"


def posterize_local(image_bytes: bytes,
                    levels: int = 4) -> tuple[list[GeneratedImage], str]:
    """Flat poster colours, locally (P24-CREATIVE-EVERYDAY).

    Each colour channel is cut to 4, 8 or 16 flat levels — the
    screen-print/poster look, distinct from duotone (two colours)
    and pixel art (blocky grid). Transparency flattens on white.
    """
    from PIL import ImageOps  # noqa: PLC0415 — lazy Pillow

    bits = {4: 2, 8: 3, 16: 4}.get(int(levels))
    if bits is None:
        raise UnsupportedOp(
            "Poster levels must be 4, 8 or 16 per colour.")
    out = ImageOps.posterize(_open_rgb(image_bytes), bits)
    return _encode_png(out), \
        f"local posterize ({int(levels)} flat levels per colour)"


def fix_dull_local(image_bytes: bytes) -> tuple[list[GeneratedImage], str]:
    """Fix a dull, washed-out photo locally (P25-CREATIVE-EVERYDAY).

    Auto-contrast: the darkest tones go properly dark and the
    lightest properly light (1% of extreme pixels ignored, so one
    stray bright speck does not block the fix). Transparency is
    kept exactly — only the colours are stretched. Deterministic
    Pillow work; no AI enhancement is claimed.
    """
    from PIL import ImageOps  # noqa: PLC0415 — lazy Pillow

    img = _open_image(image_bytes).convert("RGBA")
    alpha = img.getchannel("A")
    out = ImageOps.autocontrast(img.convert("RGB"), cutoff=1)
    if alpha.getextrema()[0] < 255:
        out = out.convert("RGBA")
        out.putalpha(alpha)
    return _encode_png(out), \
        "local fix dull photo (auto contrast, transparency kept)"


def warm_cool_local(image_bytes: bytes,
                    direction: str) -> tuple[list[GeneratedImage], str]:
    """Warmer/cooler colour balance locally (P26-CREATIVE-EVERYDAY).

    The phone-photo fix for a picture that came out too blue under
    tube light or too orange indoors: gentle red/blue channel gains
    that keep the colours (unlike sepia, which re-tones the whole
    picture). Transparency is kept exactly. One fixed strength;
    no AI white-balance is claimed.
    """
    gains = {"warm": (1.12, 1.03, 0.88),
             "cool": (0.88, 1.0, 1.12)}.get(direction)
    if gains is None:
        raise UnsupportedOp("Direction must be warm or cool.")
    img = _open_image(image_bytes).convert("RGBA")
    alpha = img.getchannel("A")
    channels = [channel.point(
        lambda v, gain=gain: max(0, min(255, round(v * gain))))
        for channel, gain in zip(img.convert("RGB").split(),
                                 gains, strict=True)]
    from PIL import Image  # noqa: PLC0415 — lazy Pillow

    out = Image.merge("RGB", channels)
    if alpha.getextrema()[0] < 255:
        out = out.convert("RGBA")
        out.putalpha(alpha)
    word = "warmer" if direction == "warm" else "cooler"
    return _encode_png(out), \
        f"local {word} photo (colour balance, transparency kept)"


def scan_look_local(image_bytes: bytes) -> tuple[list[GeneratedImage], str]:
    """Scan look for notes/receipts, locally (P27-CREATIVE-EVERYDAY).

    A phone photo of a page is grey-yellow with soft writing; this
    makes it clean black on white for sharing/printing: grey,
    auto-contrast, then an Otsu threshold (the split that best
    separates dark writing from light paper, computed from the
    picture's own histogram — deterministic, no AI, no OCR claim).
    Transparency flattens on white like sepia/invert. A photo with
    no dark/light split (one flat colour) comes back white and the
    method says so honestly via the threshold choice.
    """
    from PIL import ImageOps  # noqa: PLC0415 — lazy Pillow

    grey = ImageOps.autocontrast(
        _open_rgb(image_bytes).convert("L"), cutoff=1)
    histogram = grey.histogram()
    total = sum(histogram)
    sum_all = sum(level * count for level, count in enumerate(histogram))
    sum_bg = weight_bg = 0
    best_threshold, best_variance = 127, -1.0
    for level, count in enumerate(histogram):
        weight_bg += count
        if weight_bg in (0, total):
            continue
        sum_bg += level * count
        mean_bg = sum_bg / weight_bg
        mean_fg = (sum_all - sum_bg) / (total - weight_bg)
        variance = weight_bg * (total - weight_bg) \
            * (mean_bg - mean_fg) ** 2
        if variance > best_variance:
            best_variance, best_threshold = variance, level
    out = grey.point(
        lambda v, t=best_threshold: 255 if v > t else 0).convert("RGB")
    return _encode_png(out), \
        "local scan look (black on white for notes and receipts)"


def passport_size_local(
        image_bytes: bytes) -> tuple[list[GeneratedImage], str]:
    """Passport-size photo, locally (P28-CREATIVE-EVERYDAY).

    Centre-crops to 35x45 mm shape and sizes it 413x531 pixels
    (300 dpi, the usual print size) for forms and print shops.
    Size only: the background is unchanged and no face is
    detected — the crop is the middle of the photo, so the
    method says to check the face sits in the middle, and
    offices set their own rules. Transparency flattens on
    white like sepia. A small photo is enlarged and the method
    says it may look soft.
    """
    from PIL import Image  # noqa: PLC0415 — lazy Pillow

    img = _open_rgb(image_bytes)
    target_w, target_h = 413, 531
    crop_w = min(img.width, img.height * target_w // target_h)
    crop_h = crop_w * target_h // target_w
    if crop_h > img.height:
        crop_h = img.height
        crop_w = crop_h * target_w // target_h
    left = (img.width - crop_w) // 2
    top = (img.height - crop_h) // 2
    out = img.crop((left, top, left + crop_w, top + crop_h)) \
        .resize((target_w, target_h), Image.LANCZOS)
    soft = ("; the photo was small, so it was enlarged and "
            "may look soft" if crop_w < target_w else "")
    return _encode_png(out), (
        "local passport size 35x45 mm at 300 dpi (413x531, "
        "centre crop — check the face is in the middle; "
        f"background unchanged{soft})")



def mirror_half_local(image_bytes: bytes,
                      side: str = "left") -> tuple[list[GeneratedImage], str]:
    """Mirror-half photo art, locally (P29-CREATIVE-EVERYDAY).

    One half of the photo is mirrored onto the other half —
    the symmetry-art effect for faces, buildings and patterns.
    Size and transparency are kept exactly; an odd width keeps
    its centre column. This is not a flip (the whole picture
    does not turn around) and no face is detected.
    """
    from PIL import Image  # noqa: PLC0415 — lazy Pillow

    img = _open_image(image_bytes).convert("RGBA")
    half = img.width // 2
    if half < 1:
        raise UnsupportedOp(
            "This photo is too narrow to mirror (1 pixel wide).")
    out = img.copy()
    if side == "right":
        source = img.crop((img.width - half, 0, img.width, img.height))
        out.paste(source.transpose(Image.FLIP_LEFT_RIGHT), (0, 0))
    else:
        source = img.crop((0, 0, half, img.height))
        out.paste(source.transpose(Image.FLIP_LEFT_RIGHT),
                  (img.width - half, 0))
    if out.getchannel("A").getextrema()[0] == 255:
        out = out.convert("RGB")
    return _encode_png(out), (
        f"local mirror art ({side} half mirrored onto the "
        "other half; size unchanged)")


def halftone_local(image_bytes: bytes) -> tuple[list[GeneratedImage], str]:
    """Newspaper dots (halftone) poster look, locally (P30).

    The picture becomes black dots on white, bigger where the
    picture is darker — the printed-newspaper/poster look, and
    it prints cleanly on a plain black-and-white printer.
    Deterministic Pillow work; transparency flattens on white.
    Cell size scales so a big photo stays a bounded dot grid.
    """
    import math  # noqa: PLC0415 — small stdlib

    from PIL import Image, ImageDraw  # noqa: PLC0415 — lazy Pillow

    img = _open_rgb(image_bytes).convert("L")
    # About 160 dots across at most, at least 4px a cell when the
    # picture allows; tiny pictures keep their exact size.
    cell = max(4, math.ceil(max(img.size) / 160))
    cols = max(1, img.width // cell)
    rows = max(1, img.height // cell)
    small = img.resize((cols, rows), Image.BOX)
    out = Image.new("RGB", (cols * cell, rows * cell),
                    (255, 255, 255))
    draw = ImageDraw.Draw(out)
    pixels = small.load()
    for y in range(rows):
        for x in range(cols):
            darkness = 1 - pixels[x, y] / 255
            if darkness <= 0.02:
                continue
            radius = (cell / 2) * math.sqrt(darkness)
            cx, cy = x * cell + cell / 2, y * cell + cell / 2
            draw.ellipse((cx - radius, cy - radius,
                          cx + radius, cy + radius),
                         fill=(0, 0, 0))
    return _encode_png(out), (
        f"local halftone newspaper dots ({cols}x{rows} dots, "
        "black on white)")


def grid_local(image_bytes: bytes, cols: int = 3,
               rows: int = 3) -> tuple[list[GeneratedImage], str]:
    """Drawing grid over a photo, locally (P31).

    The artist's copy-by-squares aid: evenly spaced lines over
    the unchanged-size photo so a beginner can copy it square
    by square onto paper. Lines are white with a dark edge so
    they show on light and dark photos alike. Deterministic
    Pillow work; transparency flattens on white.
    """
    from PIL import ImageDraw  # noqa: PLC0415 — lazy Pillow

    if not 2 <= cols <= 12 or not 2 <= rows <= 12:
        raise UnsupportedOp(
            "Drawing grid must be 2 to 12 squares each way, "
            "like grid 4x3.")
    img = _open_rgb(image_bytes)
    draw = ImageDraw.Draw(img)
    thick = max(1, min(4, min(img.size) // 300))
    for i in range(1, cols):
        x = round(i * img.width / cols)
        draw.line((x, 0, x, img.height - 1),
                  fill=(0, 0, 0), width=thick + 2)
        draw.line((x, 0, x, img.height - 1),
                  fill=(255, 255, 255), width=thick)
    for j in range(1, rows):
        y = round(j * img.height / rows)
        draw.line((0, y, img.width - 1, y),
                  fill=(0, 0, 0), width=thick + 2)
        draw.line((0, y, img.width - 1, y),
                  fill=(255, 255, 255), width=thick)
    return _encode_png(img), (
        f"local drawing grid ({cols}x{rows} squares over the "
        "photo, size unchanged)")


def contact_sheet_local(image_bytes: bytes, cols: int = 2,
                        rows: int = 2) -> tuple[list[GeneratedImage], str]:
    """Copies of one photo on one sheet, locally (P32).

    The print-shop job: the same photo repeated in a grid with
    a white cutting gap, so several copies print on one page
    and cut apart cleanly. Copies keep their full size unless
    the sheet would pass the weak-laptop pixel bound, in which
    case each copy shrinks evenly and the method says so.
    Transparency flattens on white (a printed sheet).
    """
    import math  # noqa: PLC0415 — small stdlib

    from PIL import Image  # noqa: PLC0415 — lazy Pillow

    if not 1 <= cols <= 6 or not 1 <= rows <= 6 \
            or (cols == 1 and rows == 1):
        raise UnsupportedOp(
            "Contact sheet must be 1 to 6 copies each way "
            "and more than one copy, like contact sheet 3x2.")
    img = _open_rgb(image_bytes)
    gap = 8
    tile_w, tile_h = img.width, img.height
    shrunk = ""
    sheet_w = cols * tile_w + (cols - 1) * gap
    sheet_h = rows * tile_h + (rows - 1) * gap
    if sheet_w * sheet_h > MAX_LOCAL_PIXELS:
        scale = math.sqrt(MAX_LOCAL_PIXELS / (sheet_w * sheet_h))
        tile_w = max(1, int(tile_w * scale))
        tile_h = max(1, int(tile_h * scale))
        # The fixed gap does not scale, so trim a pixel at a
        # time until the whole sheet is inside the bound.
        while (cols * tile_w + (cols - 1) * gap) * \
                (rows * tile_h + (rows - 1) * gap) \
                > MAX_LOCAL_PIXELS:
            if tile_w >= tile_h and tile_w > 1:
                tile_w -= 1
            elif tile_h > 1:
                tile_h -= 1
            else:
                break
        img = img.resize((tile_w, tile_h), Image.LANCZOS)
        sheet_w = cols * tile_w + (cols - 1) * gap
        sheet_h = rows * tile_h + (rows - 1) * gap
        shrunk = ", each copy shrunk to fit this device"
    out = Image.new("RGB", (sheet_w, sheet_h), (255, 255, 255))
    for row in range(rows):
        for col in range(cols):
            out.paste(img, (col * (tile_w + gap),
                            row * (tile_h + gap)))
    return _encode_png(out), (
        f"local contact sheet ({cols}x{rows} copies, white "
        f"cutting gap, each copy {tile_w}x{tile_h}{shrunk})")


def trim_edges_local(image_bytes: bytes) -> tuple[list[GeneratedImage], str]:
    """Trim plain margins off a picture locally (P25).

    The screenshot/scan job: plain borders (one flat colour, or
    clear/transparent margins) are cut away to the content. A
    small tolerance absorbs JPEG fuzz near the border colour.
    Nothing plain to trim returns the picture unchanged and says
    so — never a silent crop of real content.
    """
    from PIL import Image, ImageChops  # noqa: PLC0415 — lazy Pillow

    img = _open_image(image_bytes).convert("RGBA")
    alpha = img.getchannel("A")
    if alpha.getextrema()[0] < 255:
        box = alpha.point(lambda v: 255 if v > 8 else 0).getbbox()
    else:
        rgb = img.convert("RGB")
        corner = rgb.getpixel((0, 0))
        diff = ImageChops.difference(
            rgb, Image.new("RGB", rgb.size, corner)).convert("L")
        box = diff.point(lambda v: 255 if v > 16 else 0).getbbox()
    if box is None or box == (0, 0, img.width, img.height):
        return _encode_png(img), \
            "local trim plain edges (nothing plain to trim)"
    out = img.crop(box)
    return _encode_png(out), (
        f"local trim plain edges ({img.width}x{img.height} to "
        f"{out.width}x{out.height})")


def border_local(image_bytes: bytes, colour: str = "white",
                 width: int = 24) -> tuple[list[GeneratedImage], str]:
    """Add a plain frame border around the picture, locally.

    The frame a person adds before sharing/printing; width bounded so
    a weak laptop never allocates a giant canvas.
    """
    from PIL import ImageOps  # noqa: PLC0415 — lazy Pillow

    fills = {"white": (255, 255, 255), "black": (0, 0, 0)}
    if colour not in fills:
        raise UnsupportedOp("Border colour must be white or black.")
    if not 1 <= int(width) <= 500:
        raise UnsupportedOp("Border width must be between 1 and 500 pixels.")
    img = _open_rgb(image_bytes)
    _check_pixel_cap(img.width + 2 * int(width),
                     img.height + 2 * int(width))
    out = ImageOps.expand(img, border=int(width), fill=fills[colour])
    return _encode_png(out), f"local {colour} border {int(width)}px"


def rounded_corners_local(image_bytes: bytes,
                          radius: int = 24) -> tuple[list[GeneratedImage], str]:
    """Round the corners locally (P21-CREATIVE-EVERYDAY, P20 leftover).

    Corners become see-through, so the result is a PNG that sits
    cleanly on a poster or page of any colour. Existing transparency
    is kept (the new mask multiplies the old alpha).
    """
    from PIL import Image, ImageChops, ImageDraw  # noqa: PLC0415

    img = _open_image(image_bytes).convert("RGBA")
    limit = min(img.size) // 2
    if not 1 <= int(radius) <= max(1, limit):
        raise UnsupportedOp(
            f"Corner radius must be between 1 and {max(1, limit)} "
            f"pixels for this image ({img.width}x{img.height}).")
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, img.width - 1, img.height - 1), radius=int(radius),
        fill=255)
    img.putalpha(ImageChops.multiply(img.getchannel("A"), mask))
    return _encode_png(img), \
        f"local rounded corners {int(radius)}px (corners see-through)"


def fit_aspect_local(image_bytes: bytes, ratio_w: int,
                     ratio_h: int) -> tuple[list[GeneratedImage], str]:
    """Fit the whole photo into a shape without cropping (P21).

    The crop-to-square job cuts people out; this keeps every pixel
    and fills the extra space with a blurred copy of the photo
    itself, the way social apps frame a picture. Deterministic
    Pillow work — no AI outpainting, and the method string says so.
    """
    from PIL import Image, ImageEnhance, ImageFilter  # noqa: PLC0415

    if ratio_w < 1 or ratio_h < 1 or ratio_w > 100 or ratio_h > 100:
        raise UnsupportedOp("Fit ratio parts must be between 1 and 100.")
    img = _open_rgb(image_bytes)
    w, h = img.size
    if w * ratio_h > h * ratio_w:
        canvas_w, canvas_h = w, max(1, round(w * ratio_h / ratio_w))
    else:
        canvas_w, canvas_h = max(1, round(h * ratio_w / ratio_h)), h
    _check_pixel_cap(canvas_w, canvas_h)
    if (canvas_w, canvas_h) == (w, h):
        return _encode_png(img), \
            f"local fit {ratio_w}:{ratio_h} (already that shape, no crop)"
    # Background: the photo scaled to cover the canvas, blurred and
    # slightly darkened so the real photo stands out from its fill.
    scale = max(canvas_w / w, canvas_h / h)
    cover = img.resize((max(canvas_w, round(w * scale)),
                        max(canvas_h, round(h * scale))), Image.LANCZOS)
    left = (cover.width - canvas_w) // 2
    top = (cover.height - canvas_h) // 2
    background = cover.crop(
        (left, top, left + canvas_w, top + canvas_h)).filter(
        ImageFilter.GaussianBlur(max(4, max(canvas_w, canvas_h) // 40)))
    background = ImageEnhance.Brightness(background).enhance(0.85)
    background.paste(img, ((canvas_w - w) // 2, (canvas_h - h) // 2))
    return _encode_png(background), (
        f"local fit {ratio_w}:{ratio_h} ({canvas_w}x{canvas_h}, "
        "no crop, blurred fill from the photo itself)")


def pixel_art_local(image_bytes: bytes, grid: int = 64,
                    colours: int = 16) -> tuple[list[GeneratedImage], str]:
    """Turn a picture into crisp pixel art on this device.

    The long side is snapped to a small grid (32/64/128 cells), the
    visible colours are reduced to a limited palette (8/16/32), then
    the result is enlarged with nearest-neighbour so every cell stays
    one clean square. Transparency is kept as a hard edge, the way a
    sprite needs it. Deterministic Pillow work — no AI, no provider.
    """
    from PIL import Image  # noqa: PLC0415 — lazy Pillow

    if grid not in (32, 64, 128):
        raise UnsupportedOp("Pixel-art grid must be 32, 64 or 128.")
    if colours not in (8, 16, 32):
        raise UnsupportedOp("Pixel-art colours must be 8, 16 or 32.")
    img = _open_image(image_bytes).convert("RGBA")
    w, h = img.size
    scale_down = grid / max(w, h)
    grid_w = max(1, round(w * scale_down))
    grid_h = max(1, round(h * scale_down))
    small = img.resize((grid_w, grid_h), Image.BOX)
    alpha = small.getchannel("A").point(lambda v: 255 if v >= 128 else 0)
    rgb = small.convert("RGB").quantize(
        colors=colours, method=Image.MEDIANCUT).convert("RGB")
    sprite = rgb.convert("RGBA")
    sprite.putalpha(alpha)
    # Enlarge for viewing/export while keeping cells perfectly square.
    factor = max(1, 512 // max(grid_w, grid_h))
    out = sprite.resize((grid_w * factor, grid_h * factor), Image.NEAREST)
    return _encode_png(out), (
        f"local pixel art ({grid_w}x{grid_h} grid, {colours} colours, "
        "transparency kept)")


def watermark_local(image_bytes: bytes,
                    text: str) -> tuple[list[GeneratedImage], str]:
    """Write a name/date on the photo locally (P22, P20 leftover).

    Bottom-right, readable on light or dark (white letters, dark
    outline), sized to the picture and shrunk to fit. Uses Sangam's
    bundled fonts (Devanagari face when the text needs it); the
    original is untouched and transparency elsewhere is kept.
    """
    from pathlib import Path  # noqa: PLC0415 — lazy, like Pillow

    from PIL import Image, ImageDraw, ImageFont  # noqa: PLC0415

    label = " ".join((text or "").split())
    if not label:
        raise UnsupportedOp("Give the words to write on the photo.")
    if len(label) > 80:
        raise UnsupportedOp(
            "Keep the words on the photo to 80 characters or fewer.")
    img = _open_image(image_bytes).convert("RGBA")
    fonts_dir = Path(__file__).resolve().parents[1] / \
        "frontend" / "assets" / "fonts"
    devanagari = any("\u0900" <= ch <= "\u097f" for ch in label)
    font_file = fonts_dir / ("NotoSansDevanagari-Bold.ttf"
                             if devanagari else "Inter-latin.ttf")
    margin = max(8, img.width // 50)
    size = max(14, min(72, img.width // 18))
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    while True:
        try:
            font = ImageFont.truetype(str(font_file), size)
        except Exception:  # noqa: BLE001 — bundled font missing
            font = ImageFont.load_default(size=size)
        width = draw.textlength(label, font=font)
        if width <= img.width - 2 * margin or size <= 10:
            break
        size = max(10, int(size * (img.width - 2 * margin) / width))
    box = draw.textbbox((0, 0), label, font=font)
    x = img.width - margin - (box[2] - box[0]) - box[0]
    y = img.height - margin - (box[3] - box[1]) - box[1]
    draw.text((x, y), label, font=font, fill=(255, 255, 255, 215),
              stroke_width=max(1, size // 16),
              stroke_fill=(0, 0, 0, 185))
    out = Image.alpha_composite(img, overlay)
    return _encode_png(out), \
        f'local add text "{label}" (bottom-right watermark)'


# P51B102-A: "rotate it/the photo 90 degrees", "rotate by 90",
# "turn it 90 degrees right", "rotate -90 degrees" and the Indian-
# English "anticlockwise" were provider-sent while "rotate 90"
# worked locally (same class as SWARM-E below).
_ROTATE_RE = _re.compile(
    r"^\s*(?:rotate|turn)(?:\s+(?:it|the\s+(?:photo|image|picture)))?"
    r"(?:\s+by)?\s+(?P<deg>[+-]?\d+(?:\.\d+)?)\s*(?:°|deg(?:rees?)?)?\s*"
    r"(?P<dir>clockwise|counter-?clockwise|anti-?clockwise|counter|left|right)?\s*$")
# SWARM-E: "rotate left/right", "turn it upside down" and the
# Hinglish/Devanagari "photo ko ulta karo" / "फोटो उल्टा करो"
# were sent to a generation provider while "rotate 90" worked
# locally. Left/right is the quarter turn a person means.
_ROTATE_WORD_RE = _re.compile(
    r"^\s*(?:rotate|turn)(?:\s+it)?\s+(?P<dir>left|right)\s*$"
    r"|^\s*(?:turn(?:\s+it)?\s+|rotate\s+)?upside\s+down\s*$"
    r"|^\s*(?:photo|tasveer|image|picture)?\s*(?:ko\s+)?"
    r"(?:ulta|उल्टा)\s+(?:karo|करो)\s*$"
    r"|^\s*(?:फोटो|तस्वीर)\s+उल्टा\s+करो\s*$")
_FLIP_RE = _re.compile(
    r"^\s*(?:flip|mirror)(?:\s+(?:it|the\s+(?:photo|image|picture)))?"
    r"\s+(?P<dir>horizontally|horizontal|vertically|vertical)"
    r"(?:\s+please)?\s*$"
    # SWARM-E: "flip it" / "mirror it" (the selfie fix) likewise.
    r"|^\s*(?:flip|mirror)\s+(?:it|the\s+(?:photo|image|picture)"
    r"|photo|image|picture)\s*$")
_GRAY_RE = _re.compile(
    r"^\s*(?:make\s+(?:it\s+)?)?(?:black\s+(?:and|&|-)\s*white"
    r"|b\s*&\s*w|grayscale|greyscale)\s*$"
    r"|^\s*(?:photo\s+)?(?:kala\s+safed|काला\s+सफेद)\s+(?:karo|करो)\s*$")
# P51B102-A: "crop it/the photo to 800x600", "resize to 800 by 600"
# likewise provider-sent; the local ops already existed.
_CROP_RE = _re.compile(
    r"^\s*crop(?:\s+(?:it|the\s+(?:photo|image|picture)))?(?:\s+to)?"
    r"\s+(?P<w>\d+)\s*(?:[x×]|by)\s*(?P<h>\d+)\s*$")
_RESIZE_RE = _re.compile(
    r"^\s*resize(?:\s+(?:it|the\s+(?:photo|image|picture)))?(?:\s+to)?"
    r"\s+(?P<w>\d+)\s*(?:[x×]|by)\s*(?P<h>\d+)\s*$")
# P15-CREATIVE local finishing vocabulary. Signed percent adjustments,
# plain presets ("brighter", "more contrast", "sharpen"), blur, aspect
# crop and format conversion — all deterministic Pillow, no provider.
_ADJUST_RE = _re.compile(
    r"^\s*(?:make\s+(?:it\s+)?)?(?P<kind>brightness|contrast|"
    r"colou?r|saturation|sharpness)\s*(?P<pct>[+-]?\d+)\s*%\s*$")
# SWARM-E: "increase brightness by 20%" / "reduce contrast" /
# "brightness badhao" / "photo bright karo" / "चमक बढ़ाओ" were
# provider-sent while "brightness +20%" / "brighter" worked.
_ADJUST_VERB_RE = _re.compile(
    r"^\s*(?P<verb>increase|raise|boost|decrease|reduce|lower)\s+"
    r"(?:the\s+)?(?P<kind>brightness|contrast|colou?r|"
    r"saturation|sharpness)"
    r"(?:\s+(?:by\s+)?(?P<pct>\d+)\s*%)?\s*$")
_BRIGHT_HINDI_RE = _re.compile(
    r"^\s*(?:brightness\s+badhao|photo\s+bright\s+karo|"
    r"bright\s+karo|चमक\s+बढ़ाओ|रोशनी\s+बढ़ाओ)\s*$")
_PRESET_RE = _re.compile(
    r"^\s*(?:make\s+(?:it\s+)?)?(?P<preset>brighter|darker|"
    r"more\s+contrast|less\s+contrast|vivid(?:\s+colou?r)?|"
    r"more\s+colou?rful|less\s+colou?rful|"
    r"more\s+colou?r|less\s+colou?r|sharpen|softer)"
    r"(?:\s+it)?(?:\s+(?:by\s+)?(?P<pct>[+-]?\d+)\s*%)?\s*$")
_BLUR_RE = _re.compile(
    r"^\s*blur(?:\s+(?:it|the\s+(?:photo|image|picture)|"
    r"a\s+little|slightly))?(?:\s+(?P<r>\d+(?:\.\d+)?))?\s*$")
_ASPECT_RE = _re.compile(
    r"^\s*crop(?:\s+to)?\s+(?:(?P<square>square)|(?P<w>\d+)\s*:\s*(?P<h>\d+))\s*$")
_CONVERT_RE = _re.compile(
    r"^\s*(?:convert\s+to|save\s+as|make\s+(?:it\s+)?a?)\s*"
    r"(?P<fmt>jpg|jpeg|png|webp)(?:\s+quality\s+(?P<q>\d+))?\s*$")
_PIXEL_RE = _re.compile(
    r"^\s*(?:make\s+(?:it\s+)?)?pixel\s*art"
    r"(?:\s+(?P<grid>32|64|128))?"
    r"(?:\s*,?\s*(?P<colours>8|16|32)\s+colou?rs?)?\s*$")
# P20-CREATIVE-EVERYDAY local finishing: sepia / invert / frame border.
_SEPIA_RE = _re.compile(r"^\s*(?:make\s+(?:it\s+)?)?sepia(?:\s+tone)?\s*$")
_INVERT_RE = _re.compile(
    r"^\s*invert(?:\s+(?:the\s+)?colou?rs?)?\s*$")
_BORDER_RE = _re.compile(
    r"^\s*add\s+(?:a\s+)?(?P<colour>white|black)?\s*border"
    r"(?:\s+(?P<width>\d+)(?:\s*px)?)?\s*$")
# P21-CREATIVE-EVERYDAY: rounded corners + fit-without-crop.
_ROUNDED_RE = _re.compile(
    r"^\s*(?:make\s+(?:the\s+)?)?rounded\s+corners?"
    r"(?:\s+(?P<radius>\d+)(?:\s*px)?)?\s*$")
_WATERMARK_RE = _re.compile(
    r"^\s*(?:add\s+text|put\s+text|watermark(?:\s+with)?)\s+"
    r'(?:["\u201c](?P<quoted>.*?)["\u201d]|(?P<plain>.+?))\s*$',
    _re.IGNORECASE)
_FIT_RE = _re.compile(
    r"^\s*fit(?:\s+to)?\s+(?:(?P<square>square)"
    r"|(?P<w>\d+)\s*:\s*(?P<h>\d+))(?:\s+no\s+crop)?\s*$")
# P23-CREATIVE-EVERYDAY: duotone poster look + vignette.
_DUOTONE_RE = _re.compile(
    r"^\s*(?:make\s+(?:it\s+)?)?(?:duotone|two[-\s]colou?r)"
    r"(?:\s+(?:look|poster|effect))?\s*$")
_VIGNETTE_RE = _re.compile(
    r"^\s*(?:add\s+(?:a\s+)?)?vignette\s*$")
# P24-CREATIVE-EVERYDAY: pencil sketch + posterize.
_SKETCH_RE = _re.compile(
    r"^\s*(?:make\s+(?:it\s+)?(?:a\s+)?)?(?:pencil\s+)?sketch"
    r"(?:\s+(?:look|drawing|effect))?\s*$")
_POSTERIZE_RE = _re.compile(
    r"^\s*(?:make\s+(?:it\s+)?)?poster(?:ize|ise)?"
    r"(?:\s+(?P<levels>\d+)\s*(?:levels?|colou?rs?)?)?\s*$")
# P25-CREATIVE-EVERYDAY: fix dull photo + trim plain edges.
_FIX_DULL_RE = _re.compile(
    r"^\s*(?:fix\s+(?:the\s+)?dull\s+(?:photo|picture|image)"
    r"|auto[-\s]?contrast|fix\s+(?:the\s+)?contrast)\s*$")
_TRIM_RE = _re.compile(
    r"^\s*(?:trim\s+(?:the\s+)?(?:plain\s+)?(?:edges?|borders?|margins?)"
    r"|auto[-\s]?crop|trim)\s*$")
# P27-CREATIVE-EVERYDAY: scan look for notes/receipts.
_SCAN_RE = _re.compile(
    r"^\s*(?:make\s+(?:it\s+)?(?:look\s+)?(?:like\s+)?(?:a\s+)?)?"
    r"(?:document\s+)?scan(?:ned)?(?:\s+(?:look|effect))?\s*$")
# P28-CREATIVE-EVERYDAY: passport-size photo (size only).
_PASSPORT_RE = _re.compile(
    r"^\s*(?:make\s+(?:it\s+)?)?passport(?:\s+photo)?\s+size"
    r"(?:\s+photo)?\s*$"
    r"|^\s*(?:make\s+(?:a\s+)?)?passport\s+photo\s*$")
# P29-CREATIVE-EVERYDAY: mirror-half symmetry art.
_MIRROR_RE = _re.compile(
    r"^\s*(?:make\s+)?mirror(?:\s+(?P<side>left|right)\s+half"
    r"|\s+art)?\s*$")
# P30-CREATIVE-EVERYDAY: halftone newspaper dots.
_HALFTONE_RE = _re.compile(
    r"^\s*(?:make\s+(?:it\s+)?)?(?:halftone(?:\s+dots?)?"
    r"|newspaper\s+dots?)\s*$")
# P31-CREATIVE-EVERYDAY: drawing grid over a photo.
_GRID_RE = _re.compile(
    r"^\s*(?:add\s+(?:a\s+)?)?(?:drawing\s+)?grid"
    r"(?:\s+(?P<cols>\d+)\s*x\s*(?P<rows>\d+))?\s*$")
# P32-CREATIVE-EVERYDAY: contact sheet of photo copies.
_CONTACT_RE = _re.compile(
    r"^\s*(?:make\s+(?:a\s+)?)?contact\s+sheet"
    r"(?:\s+(?P<cols>\d+)\s*x\s*(?P<rows>\d+))?\s*$")
# P26-CREATIVE-EVERYDAY: warmer/cooler colour balance.
_WARM_COOL_RE = _re.compile(
    r"^\s*(?:make\s+(?:it\s+|the\s+(?:photo|picture|image)\s+)?)?"
    r"(?P<dir>warmer|warm|cooler|cool)"
    r"(?:\s+(?:photo|picture|image|colou?rs?|tones?))?\s*$"
    r"|^\s*(?P<dir2>warm|cool)\s+it\s+(?:up|down)\s*$")

_PRESETS = {
    "brighter": ("brightness", 20), "darker": ("brightness", -20),
    "more contrast": ("contrast", 20), "less contrast": ("contrast", -20),
    "vivid": ("colour", 30), "vivid colour": ("colour", 30),
    "vivid color": ("colour", 30),
    "more colour": ("colour", 30), "more color": ("colour", 30),
    "more colourful": ("colour", 30),
    "more colorful": ("colour", 30),
    "less colour": ("colour", -30), "less color": ("colour", -30),
    "less colourful": ("colour", -30),
    "less colorful": ("colour", -30),
    "sharpen": ("sharpness", 50), "softer": ("sharpness", -50),
}


def parse_edit_instruction(  # noqa: PLR0911, PLR0912, PLR0915 — vocabulary table
        instruction: str) -> tuple[str, dict]:
    """Map a natural-language edit instruction to one local op.

    Returns ``(op_name, kwargs)`` where op_name is one of
    ``rotate``/``flip``/``grayscale``/``crop``/``resize``. Anything
    outside the documented vocabulary raises UnsupportedOp naming the
    provider-dependent remainder — the server never pretends a
    generation-provider edit happened locally.
    """
    raw = (instruction or "").strip()
    text = raw.lower()
    if not text:
        raise UnsupportedOp("An edit instruction is required.")
    # P22-CREATIVE-EVERYDAY: words written on the photo keep their
    # case, so this is matched on the raw instruction, not lowered.
    match = _WATERMARK_RE.match(raw)
    if match:
        label = (match.group("quoted") if match.group("quoted")
                 is not None else match.group("plain") or "").strip()
        if not label:
            raise UnsupportedOp(
                'Give the words, like: add text "Sangam 2026".')
        if len(label) > 80:
            raise UnsupportedOp(
                "Keep the words on the photo to 80 characters "
                "or fewer.")
        return "watermark", {"text": label}
    match = _ROTATE_RE.match(text)
    if match:
        degrees = float(match.group("deg"))
        direction = (match.group("dir") or "clockwise").replace("-", "")
        if direction in ("counterclockwise", "anticlockwise",
                         "counter", "left"):
            degrees = -degrees % 360
        elif degrees < 0:
            degrees %= 360
        return "rotate", {"degrees": degrees}
    match = _ROTATE_WORD_RE.match(text)
    if match:
        direction = match.group("dir")
        degrees = 270.0 if direction == "left" else \
            90.0 if direction == "right" else 180.0
        return "rotate", {"degrees": degrees}
    match = _FLIP_RE.match(text)
    if match:
        direction = match.group("dir") or "horizontal"
        return "flip", {"direction": "horizontal" if direction.startswith("horiz") else "vertical"}
    if _GRAY_RE.match(text):
        return "grayscale", {}
    match = _CROP_RE.match(text)
    if match:
        return "crop", {"width": int(match.group("w")), "height": int(match.group("h"))}
    match = _RESIZE_RE.match(text)
    if match:
        return "resize", {"width": int(match.group("w")), "height": int(match.group("h"))}
    if _re.match(r"^\s*(?:make\s+(?:it\s+)?|crop\s+(?:it\s+)?to\s+)"
                 r"square\s*$", text):
        return "crop_aspect", {"ratio_w": 1, "ratio_h": 1}
    match = _ASPECT_RE.match(text)
    if match:
        if match.group("square"):
            return "crop_aspect", {"ratio_w": 1, "ratio_h": 1}
        return "crop_aspect", {"ratio_w": int(match.group("w")),
                               "ratio_h": int(match.group("h"))}
    match = _ADJUST_RE.match(text)
    if match:
        kind = match.group("kind")
        kind = "colour" if kind in ("color", "colour", "saturation") else kind
        percent = int(match.group("pct"))
        if not -90 <= percent <= 200:
            raise UnsupportedOp("Adjustment must be between -90% and +200%.")
        return "adjust", {"kind": kind, "percent": percent}
    match = _ADJUST_VERB_RE.match(text)
    if match:
        kind = match.group("kind")
        kind = "colour" if kind in ("color", "colour", "saturation") else kind
        percent = int(match.group("pct")) if match.group("pct") else 20
        if match.group("verb") in ("decrease", "reduce", "lower"):
            percent = -abs(percent)
        if not -90 <= percent <= 200:
            raise UnsupportedOp("Adjustment must be between -90% and +200%.")
        return "adjust", {"kind": kind, "percent": percent}
    if _BRIGHT_HINDI_RE.match(text):
        return "adjust", {"kind": "brightness", "percent": 20}
    match = _PRESET_RE.match(text)
    if match:
        kind, default = _PRESETS[" ".join(match.group("preset").split())]
        percent = int(match.group("pct")) if match.group("pct") else default
        # A preset word carries its direction; "darker by 10%" is -10.
        if match.group("pct") and default < 0:
            percent = -abs(percent)
        if not -90 <= percent <= 200:
            raise UnsupportedOp("Adjustment must be between -90% and +200%.")
        return "adjust", {"kind": kind, "percent": percent}
    match = _BLUR_RE.match(text)
    if match:
        return "blur", {"radius": float(match.group("r") or 2.0)}
    match = _CONVERT_RE.match(text)
    if match:
        fmt = match.group("fmt")
        return "convert", {
            "format": "jpeg" if fmt in ("jpg", "jpeg") else fmt,
            "quality": int(match.group("q") or 85)}
    match = _PIXEL_RE.match(text)
    if match:
        return "pixel_art", {
            "grid": int(match.group("grid") or 64),
            "colours": int(match.group("colours") or 16)}
    if _SEPIA_RE.match(text):
        return "sepia", {}
    if _INVERT_RE.match(text):
        return "invert", {}
    if _DUOTONE_RE.match(text):
        return "duotone", {}
    if _VIGNETTE_RE.match(text):
        return "vignette", {}
    if _SKETCH_RE.match(text):
        return "sketch", {}
    match = _POSTERIZE_RE.match(text)
    if match:
        levels = int(match.group("levels") or 4)
        if levels not in (4, 8, 16):
            raise UnsupportedOp(
                "Poster levels must be 4, 8 or 16 per colour.")
        return "posterize", {"levels": levels}
    if _FIX_DULL_RE.match(text):
        return "fix_dull", {}
    if _TRIM_RE.match(text):
        return "trim_edges", {}
    if _SCAN_RE.match(text):
        return "scan_look", {}
    if _PASSPORT_RE.match(text):
        return "passport_size", {}
    if _HALFTONE_RE.match(text):
        return "halftone", {}
    match = _GRID_RE.match(text)
    if match:
        cols = int(match.group("cols") or 3)
        rows = int(match.group("rows") or 3)
        if not 2 <= cols <= 12 or not 2 <= rows <= 12:
            raise UnsupportedOp(
                "Drawing grid must be 2 to 12 squares each "
                "way, like grid 4x3.")
        return "grid", {"cols": cols, "rows": rows}
    match = _CONTACT_RE.match(text)
    if match:
        cols = int(match.group("cols") or 2)
        rows = int(match.group("rows") or 2)
        if not 1 <= cols <= 6 or not 1 <= rows <= 6 \
                or (cols == 1 and rows == 1):
            raise UnsupportedOp(
                "Contact sheet must be 1 to 6 copies each way "
                "and more than one copy, like contact sheet 3x2.")
        return "contact_sheet", {"cols": cols, "rows": rows}
    match = _MIRROR_RE.match(text)
    if match:
        return "mirror_half", {"side": match.group("side") or "left"}
    match = _WARM_COOL_RE.match(text)
    if match:
        direction = match.group("dir") or match.group("dir2")
        return "warm_cool", {
            "direction": "warm" if direction.startswith("warm")
            else "cool"}
    match = _BORDER_RE.match(text)
    if match:
        width = int(match.group("width") or 24)
        if not 1 <= width <= 500:
            raise UnsupportedOp(
                "Border width must be between 1 and 500 pixels.")
        return "border", {"colour": match.group("colour") or "white",
                          "width": width}
    match = _ROUNDED_RE.match(text)
    if match:
        return "rounded_corners", {
            "radius": int(match.group("radius") or 24)}
    match = _FIT_RE.match(text)
    if match:
        if match.group("square"):
            return "fit_aspect", {"ratio_w": 1, "ratio_h": 1}
        return "fit_aspect", {"ratio_w": int(match.group("w")),
                              "ratio_h": int(match.group("h"))}
    raise UnsupportedOp(
        "This edit needs a generation provider (general instruction-driven "
        "editing is provider-dependent). Supported locally: rotate N degrees, "
        "flip horizontal/vertical, black and white, crop to WxH or 16:9 or "
        "square, resize to WxH, brighter/darker, more contrast, vivid "
        "colour, sharpen, blur a little, brightness/contrast/colour/"
        "sharpness ±N%, convert to jpg/png/webp, pixel art "
        "[32|64|128] [8|16|32 colours], sepia, invert colours, "
        "add white/black border [width], rounded corners [radius], "
        "fit square or 16:9 (no crop), duotone, vignette, "
        "pencil sketch, posterize [4|8|16 levels], "
        "fix dull photo, trim plain edges, warmer, cooler, "
        "scan look (black on white for notes), "
        "passport size (35x45 mm, centre crop, background "
        "unchanged), mirror art (one half mirrored onto the "
        "other), halftone (newspaper dots), drawing grid "
        "[4x3] (copy-by-squares lines over the photo), "
        "contact sheet [3x2] (copies of the photo on one "
        "sheet with a cutting gap), "
        'add text "your words" (watermark).')


_LOCAL_EDIT_OPS = {
    "rotate": rotate_local,
    "flip": flip_local,
    "grayscale": grayscale_local,
    "crop": crop_local,
    "resize": resize_local,
    "adjust": adjust_local,
    "blur": blur_local,
    "crop_aspect": crop_aspect_local,
    "convert": convert_local,
    "pixel_art": pixel_art_local,
    "sepia": sepia_local,
    "invert": invert_local,
    "duotone": duotone_local,
    "vignette": vignette_local,
    "sketch": sketch_local,
    "posterize": posterize_local,
    "fix_dull": fix_dull_local,
    "trim_edges": trim_edges_local,
    "warm_cool": warm_cool_local,
    "scan_look": scan_look_local,
    "passport_size": passport_size_local,
    "mirror_half": mirror_half_local,
    "halftone": halftone_local,
    "grid": grid_local,
    "contact_sheet": contact_sheet_local,
    "border": border_local,
    "rounded_corners": rounded_corners_local,
    "fit_aspect": fit_aspect_local,
    "watermark": watermark_local,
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
        raise UnsupportedOp("The picture tools are not installed on this computer, so the background cannot be removed here. Nothing was made.") from exc
    try:
        opened = Image.open(io.BytesIO(image_bytes))
        _check_pixel_cap(*opened.size)
        img = opened.convert("RGBA")
        img.load()
    except UnsupportedOp:
        raise
    except Exception as exc:  # noqa: BLE001
        raise UnsupportedOp("This image is damaged and cannot be opened. Choose the picture again, or a different copy of it. Nothing was made.") from exc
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
        raise UnsupportedOp("The picture tools are not installed on this computer, so these pictures cannot be compared here. Nothing was made.") from exc
    try:
        opened_a = Image.open(io.BytesIO(first))
        _check_pixel_cap(*opened_a.size)
        opened_b = Image.open(io.BytesIO(second))
        _check_pixel_cap(*opened_b.size)
        second_size = list(opened_b.size)
        a = opened_a.convert("RGB"); a.load()
        b = opened_b.convert("RGB"); b.load()
    except UnsupportedOp:
        raise
    except Exception as exc:  # noqa: BLE001
        raise UnsupportedOp("This image is damaged and cannot be opened. Choose the picture again, or a different copy of it. Nothing was made.") from exc
    resized = b.size != a.size
    if resized:
        b = b.resize(a.size, Image.LANCZOS)
    diff = ImageChops.difference(a, b)
    mean_abs = sum(ImageStat.Stat(diff).mean) / 3
    gray = diff.convert("L")
    # P16-PERF: histogram, not a per-pixel Python loop (12 MP:
    # 709 ms -> 7 ms CPU, identical count).
    changed = sum(gray.histogram()[9:])
    total = a.size[0] * a.size[1]
    return {
        "first_size": list(a.size),
        "second_size": second_size,
        "second_resized_for_compare": resized,
        "identical_pixels": mean_abs == 0,
        "mean_abs_diff": round(mean_abs, 3),
        "changed_pixel_share": round(changed / total, 4) if total else 0,
        "note": ("Deterministic pixel comparison only — it says how "
                 "much changed, not what changed."),
    }
