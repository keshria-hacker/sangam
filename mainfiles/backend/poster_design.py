"""backend/poster_design.py — design-by-hand posters (Phase 10, P10-DESIGN).

The existence gap this closes: Sangam could *generate* a web prototype
(Create > Design) and draw diagrams, but a person could not simply make
a poster by hand — place text, shapes and pictures, move them around,
save, and download a PNG — with no AI involved at all.

A poster design is one JSON document, stored as the content of a
``poster`` artifact (the existing owner-scoped, versioned storage — no
new table). Shape::

    {"version": 1, "width": 1080, "height": 1350,
     "background": "#F3EDE0" | null (transparent),
     "layers": [text | shape | image, ...]}   # back-to-front order

Coordinates are poster pixels; ``x``/``y`` is the layer's top-left and
``rotation`` (degrees) turns it around its centre. Image layers never
carry a remote URL: the source is one of the user's own uploaded files
(``file_id``, owner-checked at export), a bundled Sangam artwork
(``artwork_id``, allow-listed below, mirroring
``frontend/js/shared/artwork.js``), or a small inline ``data:`` image.
That keeps saved posters self-contained, exportable offline, and free
of SSRF-shaped inputs.

Export mirrors the diagram precedent (``diagram_import.py``): a
standalone SVG with concrete values and images embedded as data URIs,
and a PNG rendered with Pillow (declared dependency, lazy import so the
test OCR stub never binds). One validated model feeds both, so the two
exports cannot disagree about geometry. Honest limit: PNG text uses
Pillow's built-in font (Sangam ships only woff2 webfonts, which Pillow
cannot read), so font *roles* shape the editor and the SVG, while PNG
keeps size/weight/colour/placement. The UI says so.

Colours are concrete hex in the document: the editor offers swatches
read from the live theme tokens, but a saved poster must not change
when the app theme does.
"""
from __future__ import annotations

import base64
import binascii
import html as _html
import io
import json
import math
import re
from pathlib import Path

POSTER_PRESETS: list[dict] = [
    {"id": "instagram-square", "label": "Instagram post (square)",
     "width": 1080, "height": 1080},
    {"id": "instagram-portrait", "label": "Instagram post (portrait)",
     "width": 1080, "height": 1350},
    {"id": "story", "label": "Story / status (tall)",
     "width": 1080, "height": 1920},
    {"id": "facebook-post", "label": "Facebook / link post (wide)",
     "width": 1200, "height": 630},
    {"id": "presentation", "label": "Presentation slide (16:9)",
     "width": 1920, "height": 1080},
    {"id": "a4-poster", "label": "A4 poster (print)",
     "width": 1240, "height": 1754},
    {"id": "a5-flyer", "label": "A5 flyer (print)",
     "width": 874, "height": 1240},
]

# Mirrors frontend/js/shared/artwork.js (generated manifest). Keep in
# sync: an id not listed here is refused, never resolved as a path.
ARTWORK_IDS = frozenset({
    "welcome-krishna-chalk", "welcome-krishna-oil",
    "scene-lotus-dawn", "scene-diya", "scene-peacock-feather",
    "scene-temple-himalaya", "scene-ganga-ghat", "scene-banyan",
    "scene-marigold-bells", "scene-yamuna-flute",
    "god-hanuman", "god-kali", "god-saraswati", "god-shri-ram",
    "god-vishnu", "god-shiv", "god-ganesh", "god-durga", "god-lakshmi",
})

FONT_ROLES = ("display", "body", "serif", "mono")
_FONT_STACKS = {
    "display": "'Sora', ui-sans-serif, system-ui, sans-serif",
    "body": "'Inter', ui-sans-serif, system-ui, sans-serif",
    "serif": "Georgia, 'Times New Roman', serif",
    "mono": "'JetBrains Mono', ui-monospace, monospace",
}
SHAPE_KINDS = ("rect", "ellipse", "triangle", "line")
IMAGE_FITS = ("cover", "contain", "fill")
ALIGNS = ("left", "center", "right")

MIN_CANVAS, MAX_CANVAS = 100, 4000
MAX_LAYERS = 100
MAX_TEXT_CHARS = 1000
MAX_DATA_URL_CHARS = 350_000
MAX_EXPORT_PIXELS = 24_000_000
# P10-STRESS: total inline-image payload in one design, and the total
# layer-overlay pixels one PNG export may draw (each layer is drawn on
# its own overlay first, so 100 huge layers must not multiply the
# canvas cap by 100).
MAX_INLINE_IMAGE_CHARS = 8_000_000
MAX_LAYER_PIXELS = 96_000_000

_HEX_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_DATA_URL_RE = re.compile(
    r"^data:image/(png|jpeg|webp|gif);base64,([A-Za-z0-9+/=]+)$")


class PosterDesignError(ValueError):
    """Validation failure; message is safe to show the user."""


def _num(value, field: str, lo: float, hi: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise PosterDesignError(f"{field} must be a number.")
    out = float(value)
    if not math.isfinite(out) or not lo <= out <= hi:
        raise PosterDesignError(f"{field} must be between {lo:g} and {hi:g}.")
    return int(out) if out == int(out) else round(out, 2)


def _colour(value, field: str, *, allow_none: bool = False) -> str | None:
    if value is None and allow_none:
        return None
    if not isinstance(value, str) or not _HEX_RE.match(value.strip()):
        raise PosterDesignError(f"{field} must be a hex colour like #8A4B12.")
    text = value.strip().lstrip("#").upper()
    if len(text) == 3:
        text = "".join(ch * 2 for ch in text)
    return f"#{text}"


def _choice(value, field: str, options: tuple, default: str) -> str:
    if value is None:
        return default
    if value not in options:
        raise PosterDesignError(
            f"{field} must be one of: {', '.join(options)}.")
    return value


def _validate_source(raw) -> dict:
    if not isinstance(raw, dict):
        raise PosterDesignError("An image layer needs a source.")
    kind = raw.get("kind")
    if kind == "file":
        file_id = raw.get("file_id")
        if not isinstance(file_id, str) or not _ID_RE.match(file_id):
            raise PosterDesignError("Image file id is not valid.")
        return {"kind": "file", "file_id": file_id}
    if kind == "artwork":
        artwork_id = raw.get("artwork_id")
        if artwork_id not in ARTWORK_IDS:
            raise PosterDesignError("That artwork is not available.")
        return {"kind": "artwork", "artwork_id": artwork_id}
    if kind == "data":
        data_url = raw.get("data_url")
        if (not isinstance(data_url, str)
                or len(data_url) > MAX_DATA_URL_CHARS
                or not _DATA_URL_RE.match(data_url)):
            raise PosterDesignError(
                "Inline image must be a small PNG/JPEG/WebP/GIF data URL; "
                "upload larger pictures as files instead.")
        return {"kind": "data", "data_url": data_url}
    raise PosterDesignError(
        "Image source must be one of your files, Sangam artwork, "
        "or a small inline image — remote URLs are not accepted.")


def _validate_layer(raw, canvas_w: float, canvas_h: float) -> dict:
    if not isinstance(raw, dict):
        raise PosterDesignError("Each layer must be an object.")
    layer_id = raw.get("id")
    if not isinstance(layer_id, str) or not _ID_RE.match(layer_id):
        raise PosterDesignError("Each layer needs a simple id.")
    layer_type = raw.get("type")
    if layer_type not in ("text", "shape", "image"):
        raise PosterDesignError("Layer type must be text, shape, or image.")
    name = raw.get("name")
    layer: dict = {
        "id": layer_id,
        "type": layer_type,
        "name": (name.strip()[:80] if isinstance(name, str) and name.strip()
                 else layer_type.title()),
        # Partial bleed off the edge is a normal poster move; a layer
        # entirely lost outside the canvas is not.
        "x": _num(raw.get("x", 0), "Layer x", -canvas_w, canvas_w * 2),
        "y": _num(raw.get("y", 0), "Layer y", -canvas_h, canvas_h * 2),
        "w": _num(raw.get("w", 200), "Layer width", 4, MAX_CANVAS * 2),
        "h": _num(raw.get("h", 100), "Layer height", 2, MAX_CANVAS * 2),
        "rotation": _num(raw.get("rotation", 0), "Rotation", -360, 360),
        "opacity": _num(raw.get("opacity", 1), "Opacity", 0, 1),
        "hidden": bool(raw.get("hidden", False)),
    }
    if layer_type == "text":
        text = raw.get("text", "")
        if not isinstance(text, str) or len(text) > MAX_TEXT_CHARS:
            raise PosterDesignError(
                f"Text layers hold at most {MAX_TEXT_CHARS} characters.")
        layer.update({
            "text": text,
            "font": _choice(raw.get("font"), "Font", FONT_ROLES, "body"),
            "font_size": _num(raw.get("font_size", 48), "Text size", 8, 800),
            "bold": bool(raw.get("bold", False)),
            "italic": bool(raw.get("italic", False)),
            "align": _choice(raw.get("align"), "Align", ALIGNS, "left"),
            "color": _colour(raw.get("color", "#262019"), "Text colour"),
            "line_height": _num(
                raw.get("line_height", 1.2), "Line height", 0.8, 3),
        })
    elif layer_type == "shape":
        layer.update({
            "shape": _choice(raw.get("shape"), "Shape", SHAPE_KINDS, "rect"),
            "fill": _colour(raw.get("fill", "#8A4B12"), "Shape fill",
                            allow_none=True),
            "stroke": _colour(raw.get("stroke"), "Shape outline",
                              allow_none=True),
            "stroke_width": _num(
                raw.get("stroke_width", 0), "Outline width", 0, 200),
            "radius": _num(raw.get("radius", 0), "Corner radius", 0, 1000),
        })
    else:
        layer.update({
            "source": _validate_source(raw.get("source")),
            "fit": _choice(raw.get("fit"), "Image fit", IMAGE_FITS, "cover"),
            "radius": _num(raw.get("radius", 0), "Corner radius", 0, 1000),
        })
    return layer


def validate_poster_design(raw) -> dict:
    """Validate + normalise a poster design dict (unknown keys dropped)."""
    if not isinstance(raw, dict):
        raise PosterDesignError("A poster design must be an object.")
    if raw.get("version", 1) != 1:
        raise PosterDesignError("Unsupported poster design version.")
    width = _num(raw.get("width"), "Poster width", MIN_CANVAS, MAX_CANVAS)
    height = _num(raw.get("height"), "Poster height", MIN_CANVAS, MAX_CANVAS)
    background = _colour(raw.get("background", "#F3EDE0"), "Background",
                         allow_none=True)
    raw_layers = raw.get("layers", [])
    if not isinstance(raw_layers, list) or len(raw_layers) > MAX_LAYERS:
        raise PosterDesignError(f"A poster holds at most {MAX_LAYERS} layers.")
    layers = [_validate_layer(layer, width, height) for layer in raw_layers]
    inline_chars = sum(
        len(layer["source"]["data_url"]) for layer in layers
        if layer["type"] == "image" and layer["source"]["kind"] == "data")
    if inline_chars > MAX_INLINE_IMAGE_CHARS:
        raise PosterDesignError(
            "This poster carries too much inline image data; upload "
            "large pictures as files and place those instead.")
    ids = [layer["id"] for layer in layers]
    if len(set(ids)) != len(ids):
        raise PosterDesignError("Layer ids must be unique.")
    return {"version": 1, "width": width, "height": height,
            "background": background, "layers": layers}


def parse_poster_content(content: str) -> dict:
    """Parse stored artifact content into a validated design."""
    if not (content or "").strip():
        raise PosterDesignError("This poster is empty.")
    try:
        raw = json.loads(content)
    except (ValueError, RecursionError) as exc:
        raise PosterDesignError("This poster is not valid design data.") from exc
    return validate_poster_design(raw)


def canonical_poster_content(content: str) -> str:
    """Canonical stored form: validated, compact, stable key order."""
    return json.dumps(parse_poster_content(content),
                      ensure_ascii=False, separators=(",", ":"))


def artwork_bytes(artwork_id: str) -> tuple[bytes, str] | None:
    """Bundled artwork bytes (largest sensible variant), or None."""
    if artwork_id not in ARTWORK_IDS:
        return None
    root = Path(__file__).resolve().parents[1] / "frontend" / "assets" / "welcome"
    for width in (1280, 960, 768, 480, 320):
        path = root / f"{artwork_id}-{width}.webp"
        if path.is_file():
            return path.read_bytes(), "image/webp"
    return None


def _data_url_bytes(data_url: str) -> tuple[bytes, str]:
    match = _DATA_URL_RE.match(data_url)
    if not match:  # validated earlier; defensive
        raise PosterDesignError("Inline image data is not valid.")
    try:
        return base64.b64decode(match.group(2), validate=True), \
            f"image/{match.group(1)}"
    except (binascii.Error, ValueError) as exc:
        raise PosterDesignError("Inline image data is not valid.") from exc


def _resolve(layer: dict, resolve_image) -> tuple[bytes, str]:
    source = layer["source"]
    if source["kind"] == "data":
        return _data_url_bytes(source["data_url"])
    if source["kind"] == "artwork":
        found = artwork_bytes(source["artwork_id"])
    elif resolve_image is not None:
        found = resolve_image(layer)
    else:
        found = None
    if not found:
        raise PosterDesignError(
            f"The picture in layer '{layer['name']}' could not be found. "
            "It may have been deleted or belong to another account.")
    return found


# --------------------------------------------------------------------- SVG

def _wrap_text(text: str, font_size: float, width: float) -> list[str]:
    """Greedy wrap by estimated glyph width (SVG has no layout engine
    we can ask; 0.52em average is close for the bundled sans faces)."""
    max_chars = max(1, int(width / max(1.0, font_size * 0.52)))
    lines: list[str] = []
    for paragraph in (text or "").split("\n"):
        words = paragraph.split()
        if not words:
            lines.append("")
            continue
        line = words[0]
        for word in words[1:]:
            if len(line) + 1 + len(word) <= max_chars:
                line = f"{line} {word}"
            else:
                lines.append(line)
                line = word
        lines.append(line)
    return lines


def _svg_layer(layer: dict, resolve_image) -> str:
    x, y, w, h = layer["x"], layer["y"], layer["w"], layer["h"]
    cx, cy = x + w / 2, y + h / 2
    transform = (f' transform="rotate({layer["rotation"]:g} {cx:g} {cy:g})"'
                 if layer["rotation"] else "")
    opacity = (f' opacity="{layer["opacity"]:g}"'
               if layer["opacity"] != 1 else "")
    open_tag = f"<g{transform}{opacity}>"
    if layer["type"] == "shape":
        fill = layer["fill"] or "none"
        stroke = ""
        if layer["stroke"] and layer["stroke_width"]:
            stroke = (f' stroke="{layer["stroke"]}"'
                      f' stroke-width="{layer["stroke_width"]:g}"')
        kind = layer["shape"]
        if kind == "ellipse":
            body = (f'<ellipse cx="{cx:g}" cy="{cy:g}" rx="{w / 2:g}" '
                    f'ry="{h / 2:g}" fill="{fill}"{stroke}/>')
        elif kind == "triangle":
            points = f"{cx:g},{y:g} {x + w:g},{y + h:g} {x:g},{y + h:g}"
            body = f'<polygon points="{points}" fill="{fill}"{stroke}/>'
        elif kind == "line":
            body = (f'<rect x="{x:g}" y="{y:g}" width="{w:g}" '
                    f'height="{max(2, h):g}" fill="{fill}"{stroke}/>')
        else:
            radius = min(layer["radius"], w / 2, h / 2)
            body = (f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" '
                    f'rx="{radius:g}" fill="{fill}"{stroke}/>')
        return f"{open_tag}{body}</g>"
    if layer["type"] == "image":
        data, mime = _resolve(layer, resolve_image)
        href = f"data:{mime};base64,{base64.b64encode(data).decode()}"
        preserve = {"cover": "xMidYMid slice", "contain": "xMidYMid meet",
                    "fill": "none"}[layer["fit"]]
        clip = ""
        if layer["radius"]:
            clip_id = f"clip-{layer['id']}"
            radius = min(layer["radius"], w / 2, h / 2)
            clip = (f'<clipPath id="{clip_id}"><rect x="{x:g}" y="{y:g}" '
                    f'width="{w:g}" height="{h:g}" rx="{radius:g}"/>'
                    f"</clipPath>")
            return (f"{open_tag}{clip}"
                    f'<image x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" '
                    f'href="{href}" preserveAspectRatio="{preserve}" '
                    f'clip-path="url(#{clip_id})"/></g>')
        return (f"{open_tag}"
                f'<image x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" '
                f'href="{href}" preserveAspectRatio="{preserve}"/></g>')
    # text
    size = layer["font_size"]
    lines = _wrap_text(layer["text"], size, w)
    anchor = {"left": "start", "center": "middle", "right": "end"}[layer["align"]]
    tx = {"left": x, "center": cx, "right": x + w}[layer["align"]]
    weight = ' font-weight="700"' if layer["bold"] else ""
    style = ' font-style="italic"' if layer["italic"] else ""
    tspans = "".join(
        f'<tspan x="{tx:g}" dy="{0 if i == 0 else size * layer["line_height"]:g}">'
        f"{_html.escape(line) if line else ' '}</tspan>"
        for i, line in enumerate(lines))
    return (
        f"{open_tag}"
        f'<text x="{tx:g}" y="{y + size:g}" text-anchor="{anchor}" '
        f'font-family="{_html.escape(_FONT_STACKS[layer["font"]], quote=True)}" '
        f'font-size="{size:g}" fill="{layer["color"]}"{weight}{style}>'
        f"{tspans}</text></g>")


def export_poster_svg(design: dict, resolve_image=None) -> str:
    """Standalone SVG: concrete values, images embedded, no scripts,
    no external references (the clip-path url(#id) is same-document)."""
    width, height = design["width"], design["height"]
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:g}" '
        f'height="{height:g}" viewBox="0 0 {width:g} {height:g}" role="img">',
        "<title>Poster</title>",
    ]
    if design["background"]:
        parts.append(
            f'<rect x="0" y="0" width="{width:g}" height="{height:g}" '
            f'fill="{design["background"]}"/>')
    for layer in design["layers"]:
        if not layer["hidden"]:
            parts.append(_svg_layer(layer, resolve_image))
    parts.append("</svg>")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + "\n".join(parts)


# --------------------------------------------------------------------- PNG

def _hex_rgb(colour: str) -> tuple[int, int, int]:
    return tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5))


def _fit_image(img, w: int, h: int, fit: str):
    from PIL import Image  # noqa: PLC0415 — lazy: test OCR stub (see module doc)

    if fit == "fill":
        return img.resize((w, h), Image.LANCZOS)
    scale = (max(w / img.width, h / img.height) if fit == "cover"
             else min(w / img.width, h / img.height))
    resized = img.resize(
        (max(1, round(img.width * scale)), max(1, round(img.height * scale))),
        Image.LANCZOS)
    if fit == "cover":
        left = (resized.width - w) // 2
        top = (resized.height - h) // 2
        return resized.crop((left, top, left + w, top + h))
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    canvas.alpha_composite(
        resized, ((w - resized.width) // 2, (h - resized.height) // 2))
    return canvas


def _draw_layer(layer: dict, scale: int, resolve_image):
    """One layer on its own transparent overlay (before rotation)."""
    from PIL import Image, ImageDraw, ImageOps  # noqa: PLC0415

    w = max(1, round(layer["w"] * scale))
    h = max(1, round(layer["h"] * scale))
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    if layer["type"] == "shape":
        fill = _hex_rgb(layer["fill"]) + (255,) if layer["fill"] else None
        outline = (_hex_rgb(layer["stroke"]) + (255,)
                   if layer["stroke"] and layer["stroke_width"] else None)
        width_px = max(1, round(layer["stroke_width"] * scale)) if outline else 1
        kind = layer["shape"]
        if kind == "ellipse":
            draw.ellipse([0, 0, w - 1, h - 1], fill=fill, outline=outline,
                         width=width_px)
        elif kind == "triangle":
            draw.polygon([(w / 2, 0), (w - 1, h - 1), (0, h - 1)],
                         fill=fill, outline=outline, width=width_px)
        elif kind == "line":
            draw.rectangle([0, 0, w - 1, max(1, h) - 1], fill=fill,
                           outline=outline, width=width_px)
        else:
            radius = min(round(layer["radius"] * scale), w // 2, h // 2)
            draw.rounded_rectangle([0, 0, w - 1, h - 1], radius=radius,
                                   fill=fill, outline=outline, width=width_px)
        return overlay
    if layer["type"] == "image":
        data, _mime = _resolve(layer, resolve_image)
        try:
            source = Image.open(io.BytesIO(data))
            source.load()
        except Exception as exc:
            raise PosterDesignError(
                f"The picture in layer '{layer['name']}' could not be read."
            ) from exc
        fitted = _fit_image(
            ImageOps.exif_transpose(source).convert("RGBA"), w, h, layer["fit"])
        if layer["radius"]:
            mask = Image.new("L", (w, h), 0)
            ImageDraw.Draw(mask).rounded_rectangle(
                [0, 0, w - 1, h - 1],
                radius=min(round(layer["radius"] * scale), w // 2, h // 2),
                fill=255)
            fitted.putalpha(mask)
        return fitted
    return _draw_text_layer(layer, overlay, scale)


def _draw_text_layer(layer: dict, overlay, scale: int):
    """Text on its overlay: wrap by measured width, honour
    align/bold/colour/size (font role is editor/SVG-only — see doc)."""
    from PIL import ImageDraw, ImageFont  # noqa: PLC0415

    w = overlay.width
    draw = ImageDraw.Draw(overlay)
    size = max(8, round(layer["font_size"] * scale))
    font = ImageFont.load_default(size=size)
    stroke = max(1, size // 24) if layer["bold"] else 0
    lines: list[str] = []
    for paragraph in (layer["text"] or "").split("\n"):
        words = paragraph.split()
        if not words:
            lines.append("")
            continue
        line = words[0]
        for word in words[1:]:
            trial = f"{line} {word}"
            if draw.textlength(trial, font=font) <= w or line == "":
                line = trial
            else:
                lines.append(line)
                line = word
        lines.append(line)
    line_px = size * layer["line_height"]
    colour = _hex_rgb(layer["color"]) + (255,)
    for i, line in enumerate(lines):
        if not line:
            continue
        text_w = draw.textlength(line, font=font)
        tx = {"left": 0, "center": (w - text_w) / 2,
              "right": w - text_w}[layer["align"]]
        draw.text((tx, i * line_px), line, font=font, fill=colour,
                  stroke_width=stroke, stroke_fill=colour)
    return overlay


def render_poster_png(design: dict, scale: int = 1, resolve_image=None) -> bytes:
    """PNG at 1x or 2x the design size, drawn with Pillow."""
    if scale not in (1, 2):
        raise PosterDesignError("PNG scale must be 1 or 2.")
    width = round(design["width"] * scale)
    height = round(design["height"] * scale)
    if width * height > MAX_EXPORT_PIXELS:
        raise PosterDesignError(
            "That poster is too large to export at this scale; "
            "try 1x or a smaller size.")
    # Layer-overlay budget first (P10-STRESS): refuse before any
    # large allocation, not after drawing the first huge layer.
    drawn_pixels = 0
    for layer in design["layers"]:
        if layer["hidden"] or layer["opacity"] == 0:
            continue
        layer_pixels = round(layer["w"] * scale) * round(layer["h"] * scale)
        drawn_pixels += layer_pixels
        if layer_pixels > MAX_EXPORT_PIXELS \
                or drawn_pixels > MAX_LAYER_PIXELS:
            raise PosterDesignError(
                "A layer in this poster is too large to export at "
                "this scale; shrink the layer or export at 1x.")
    from PIL import Image  # noqa: PLC0415 — lazy: test OCR stub (see module doc)

    background = (_hex_rgb(design["background"]) + (255,)
                  if design["background"] else (0, 0, 0, 0))
    canvas = Image.new("RGBA", (width, height), background)
    for layer in design["layers"]:
        if layer["hidden"] or layer["opacity"] == 0:
            continue
        overlay = _draw_layer(layer, scale, resolve_image)
        if layer["opacity"] != 1:
            alpha = overlay.getchannel("A").point(
                lambda a, factor=layer["opacity"]: round(a * factor))
            overlay.putalpha(alpha)
        centre = ((layer["x"] + layer["w"] / 2) * scale,
                  (layer["y"] + layer["h"] / 2) * scale)
        if layer["rotation"]:
            overlay = overlay.rotate(
                -layer["rotation"], expand=True,
                resample=Image.BICUBIC)
        canvas.alpha_composite(
            overlay,
            (round(centre[0] - overlay.width / 2),
             round(centre[1] - overlay.height / 2)))
    buf = io.BytesIO()
    canvas.save(buf, format="PNG")
    return buf.getvalue()
