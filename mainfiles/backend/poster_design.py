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
and PNG/JPG rendered with Pillow (declared dependency, lazy import so
the test OCR stub never binds) at 1x/2x/3x. One validated model feeds
every export, so they cannot disagree about geometry.

Raster text uses the same vendored faces as the editor (P11-DESIGN):
display = Sora, body = Inter, mono = JetBrains Mono (variable TTFs
converted from the shipped woff2 by ``scripts/convert_poster_fonts.py``
— bold is a real weight-axis instance), serif = the already-vendored
KaTeX_Main TTFs (real bold/italic files; the other families get a
synthesised oblique for italic). Honest limit: the vendored faces are
latin subsets, so Devanagari words (and ₹) draw in the vendored
Noto Sans/Serif Devanagari subsets (P12-DESIGN, OFL — see
assets/fonts/OFL-Noto-Devanagari.txt), mixed per run with the chosen
face so "Happy दीवाली ₹500" needs no system font at all. A script
Sangam does not bundle still falls back to a system font when one is
present, else those glyphs draw as boxes; the UI says so. SVG keeps
font names, so a viewer with full fonts renders those lines properly.

Colours are concrete hex in the document: the editor offers swatches
read from the live theme tokens, but a saved poster must not change
when the app theme does.
"""
from __future__ import annotations

import base64
import binascii
import contextlib
import html as _html
import io
import json
import math
import re
import unicodedata
from collections.abc import Iterator
from itertools import islice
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
    "scene-marigold-bells", "scene-yamuna-flute", "scene-tulsi-sandhya", "scene-monsoon-courtyard", "scene-river-sunrise", "scene-moon-temple", "scene-rangoli-morning",
    "god-hanuman", "god-kali", "god-saraswati", "god-shri-ram",
    "god-vishnu", "god-shiv", "god-ganesh", "god-durga", "god-lakshmi",
})

FONT_ROLES = ("display", "body", "serif", "mono")
_FONT_STACKS = {
    # 'Sangam Devanagari' / 'Sangam Serif Devanagari' are the editor's
    # @font-face aliases for the vendored Noto Devanagari subsets
    # (assets/fonts/fonts.css, unicode-range lazy) — Devanagari words
    # look the same in the editor, SVG and PNG/JPG (P12-DESIGN).
    "display": "'Sora', 'Sangam Devanagari', ui-sans-serif, system-ui, sans-serif",
    "body": "'Inter', 'Sangam Devanagari', ui-sans-serif, system-ui, sans-serif",
    # 'Sangam Serif' is the editor's @font-face alias for the vendored
    # KaTeX_Main TTFs (assets/fonts/fonts.css) — same face in the
    # editor, SVG (when Sangam fonts are installed) and PNG/JPG.
    "serif": "'Sangam Serif', 'Sangam Serif Devanagari', Georgia, serif",
    "mono": "'JetBrains Mono', 'Sangam Devanagari', ui-monospace, monospace",
}
EXPORT_SCALES = (1, 2, 3)
EXPORT_FORMATS = ("png", "jpg")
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
# P11-STRESS: a source picture's declared pixels (checked from its
# header before decoding) — a tiny solid-colour file must not decode
# into gigabytes. Generous: an 8000x6000 phone photo still fits.
MAX_SOURCE_PIXELS = 64_000_000

_HEX_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
# RAE judge: \ufffe/\uffff are not XML characters either — one
# in a text layer made the downloaded SVG unreadable.
_XML_SAFE_RE = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff\ufffe\uffff]")
_DATA_URL_RE = re.compile(
    r"^data:image/(png|jpeg|webp|gif);base64,([A-Za-z0-9+/=]+)$")


class PosterDesignError(ValueError):
    """Validation failure; message is safe to show the user."""


def _num(value, field: str, lo: float, hi: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise PosterDesignError(f"{field} must be a number.")
    try:
        out = float(value)
    except OverflowError:  # a JSON integer with hundreds of digits
        raise PosterDesignError(
            f"{field} must be between {lo:g} and {hi:g}.") from None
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
            # Wrap words to the box width (default) or keep each
            # typed line on one line, however wide it runs.
            "wrap": bool(raw.get("wrap", True)),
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
    """Canonical stored form: validated, compact, stable key order.

    Also accepts the agent layout shortcut — ``{"layout": "festival",
    "preset": "story", "texts": {"Title": "Happy Diwali"}}`` — and
    expands it to the full design, so what is stored is always the
    complete, hand-editable document (P11-DESIGN agent parity)."""
    if (content or "").strip():
        try:
            raw = json.loads(content)
        except (ValueError, RecursionError):
            raw = None
        if isinstance(raw, dict) and "layout" in raw:
            design = _expand_layout_shortcut(raw)
            return json.dumps(design, ensure_ascii=False,
                              separators=(",", ":"))
    return json.dumps(parse_poster_content(content),
                      ensure_ascii=False, separators=(",", ":"))


# --------------------------------------------------------- starter layouts
# Mirrors the editor's starterDesign() in poster-canvas.js (same ids,
# layer names and geometry; the editor reads colours from the live
# theme, here the paper-theme defaults are concrete). Keep in sync —
# tests/test_p11_poster_design.py pins the shared ids.

STARTER_LAYOUTS: list[dict] = [
    {"id": "festival", "label": "Festival greeting"},
    {"id": "birthday", "label": "Birthday"},
    {"id": "announcement", "label": "Announcement"},
    {"id": "event", "label": "Event"},
    {"id": "sale", "label": "Sale / offer"},
    {"id": "quote", "label": "Quote card"},
    {"id": "minimal", "label": "Minimal"},
]

_PAPER, _INK, _ACCENT, _SOFT, _BRICK = (
    "#F3EDE0", "#262019", "#8A4B12", "#5C5245", "#9C3B2E")


def starter_layout_design(  # noqa: PLR0912, PLR0913 — layout table
        kind: str, preset_id: str = "instagram-portrait",
                          *, width=None, height=None, texts=None,
                          background=_PAPER) -> dict:
    """A validated starter design for ``kind`` at a preset (or explicit)
    size. ``texts`` overrides text layers by layer name."""
    if not isinstance(kind, str) \
            or kind not in {entry["id"] for entry in STARTER_LAYOUTS}:
        raise PosterDesignError(
            "Layout must be one of: "
            + ", ".join(entry["id"] for entry in STARTER_LAYOUTS) + ".")
    if (width is None) != (height is None):
        # Half a size is a mistake, not a preset request: silently
        # ignoring the given half would store a different poster
        # than the one asked for (P11-STRESS).
        raise PosterDesignError(
            "Give both width and height, or a size preset.")
    if width is None:
        preset = next((p for p in POSTER_PRESETS
                       if p["id"] == preset_id), None)
        if preset is None:
            raise PosterDesignError(
                "Size preset must be one of: "
                + ", ".join(p["id"] for p in POSTER_PRESETS) + ".")
        width, height = preset["width"], preset["height"]
    width = _num(width, "Poster width", MIN_CANVAS, MAX_CANVAS)
    height = _num(height, "Poster height", MIN_CANVAS, MAX_CANVAS)
    w, h = float(width), float(height)
    seq = [0]

    def layer_id() -> str:
        seq[0] += 1
        return f"layer-{seq[0]}"

    def text(name, value, x, y, tw, th, size, **extra):  # noqa: PLR0913, PLR0917
        return {"id": layer_id(), "type": "text", "name": name,
                "x": x, "y": y, "w": tw, "h": th, "text": value,
                "font": "display", "font_size": round(size),
                "align": "center", "color": _INK, "line_height": 1.2,
                **extra}

    def shape(name, shape_kind, x, y, sw, sh, fill, **extra):  # noqa: PLR0913, PLR0917
        return {"id": layer_id(), "type": "shape", "name": name,
                "shape": shape_kind, "x": x, "y": y, "w": sw, "h": sh,
                "fill": fill, **extra}

    def artwork(name, artwork_id, x, y, aw, ah, **extra):  # noqa: PLR0913, PLR0917
        return {"id": layer_id(), "type": "image", "name": name,
                "x": x, "y": y, "w": aw, "h": ah,
                "source": {"kind": "artwork", "artwork_id": artwork_id},
                "fit": "cover", **extra}

    if kind == "festival":
        layers = [
            artwork("Artwork", "scene-marigold-bells", 0, 0, w, h * 0.42),
            text("Kicker", "WITH WARM WISHES", w * 0.1, h * 0.47,
                 w * 0.8, h * 0.06, w * 0.034,
                 font="body", bold=True, color=_ACCENT),
            text("Title", "Happy Diwali", w * 0.08, h * 0.54,
                 w * 0.84, h * 0.16, w * 0.1, bold=True),
            shape("Rule", "line", w * 0.44, h * 0.715, w * 0.12,
                  max(4, w * 0.005), _ACCENT),
            text("Details",
                 "May your home fill with light,\nhealth and happiness.",
                 w * 0.12, h * 0.76, w * 0.76, h * 0.14, w * 0.038,
                 font="body", line_height=1.45, color=_SOFT),
        ]
    elif kind == "birthday":
        layers = [
            artwork("Artwork", "scene-lotus-dawn", w * 0.22, h * 0.07,
                    w * 0.56, h * 0.32, radius=round(w * 0.04)),
            text("Title", "Happy birthday!", w * 0.08, h * 0.45,
                 w * 0.84, h * 0.16, w * 0.095, bold=True),
            shape("Rule", "line", w * 0.44, h * 0.625, w * 0.12,
                  max(4, w * 0.005), _ACCENT),
            text("Details",
                 "Wishing you a year as bright\nas you make every day.",
                 w * 0.12, h * 0.67, w * 0.76, h * 0.14, w * 0.038,
                 font="body", line_height=1.45, color=_SOFT),
            text("Sign-off", "With love, from all of us", w * 0.15,
                 h * 0.86, w * 0.7, h * 0.07, w * 0.034,
                 font="serif", italic=True, color=_ACCENT),
        ]
    elif kind == "sale":
        badge = min(w * 0.22, h * 0.26)  # stay on wide pages too
        layers = [
            shape("Top band", "rect", 0, 0, w, h * 0.15, _ACCENT),
            text("Kicker", "LIMITED TIME", w * 0.1, h * 0.04,
                 w * 0.8, h * 0.07, w * 0.04,
                 color=_PAPER, bold=True, font="body"),
            text("Title", "Half price", w * 0.08, h * 0.24,
                 w * 0.84, h * 0.2, w * 0.14, bold=True),
            text("Details", "Everything in the shop,\nthis weekend only.",
                 w * 0.12, h * 0.47, w * 0.76, h * 0.15, w * 0.042,
                 font="body", line_height=1.45, color=_SOFT),
            shape("Badge", "ellipse", (w - badge) / 2, h * 0.66,
                  badge, badge, _BRICK),
            text("Badge text", "50%\noff", (w - badge) / 2,
                 h * 0.66 + badge * 0.2, badge, badge * 0.6, w * 0.052,
                 color=_PAPER, bold=True, font="body", line_height=1.1),
        ]
    elif kind == "minimal":
        layers = [
            shape("Rule", "line", w * 0.12, h * 0.2, w * 0.1,
                  max(4, w * 0.006), _ACCENT),
            text("Title", "Hello.", w * 0.12, h * 0.26, w * 0.76,
                 h * 0.18, w * 0.13, font="serif", align="left"),
            text("Details", "One clear message,\nwith room to breathe.",
                 w * 0.12, h * 0.48, w * 0.7, h * 0.15, w * 0.04,
                 font="body", align="left", line_height=1.5, color=_SOFT),
            text("Footer", "— your name here", w * 0.12, h * 0.82,
                 w * 0.6, h * 0.06, w * 0.03,
                 font="body", align="left", color=_ACCENT),
        ]
    elif kind == "quote":
        layers = [
            shape("Diya dot", "ellipse", w * 0.465, h * 0.14,
                  w * 0.07, w * 0.07, _ACCENT),
            text("Quote",
                 "“Do your work,\nand let the result\n"
                 "take care of itself.”",
                 w * 0.1, h * 0.3, w * 0.8, h * 0.34, w * 0.062,
                 font="serif", line_height=1.35),
            text("Source", "— Bhagavad Gita, in plain words",
                 w * 0.15, h * 0.7, w * 0.7, h * 0.08, w * 0.032,
                 font="body", color=_SOFT),
        ]
    elif kind == "event":
        badge = min(w * 0.2, h * 0.24)
        badge_y = min(h * 0.72, h - badge - h * 0.04)
        layers = [
            shape("Side band", "rect", 0, 0, w * 0.09, h, _ACCENT),
            text("Title", "Music evening", w * 0.16, h * 0.12,
                 w * 0.76, h * 0.18, w * 0.095, bold=True, align="left"),
            text("When", "Friday · 7 pm onwards", w * 0.16, h * 0.34,
                 w * 0.76, h * 0.08, w * 0.045,
                 font="body", align="left", color=_ACCENT, bold=True),
            text("Details",
                 "Bring family and friends.\nTea and snacks from 6:30.",
                 w * 0.16, h * 0.48, w * 0.72, h * 0.16, w * 0.04,
                 font="body", align="left", line_height=1.45),
            shape("Badge", "ellipse", w * 0.68, badge_y,
                  badge, badge, _ACCENT),
            text("Badge text", "Free\nentry", w * 0.68,
                 badge_y + badge * 0.22, badge, badge * 0.6, w * 0.04,
                 color=_PAPER, bold=True, font="body"),
        ]
    else:  # announcement
        layers = [
            shape("Top band", "rect", 0, 0, w, h * 0.16, _ACCENT),
            text("Kicker", "YOU ARE INVITED", w * 0.1, h * 0.045,
                 w * 0.8, h * 0.07, w * 0.038,
                 color=_PAPER, bold=True, font="body"),
            text("Title", "Spring fair", w * 0.08, h * 0.26,
                 w * 0.84, h * 0.2, w * 0.11, bold=True),
            shape("Rule", "line", w * 0.42, h * 0.47, w * 0.16,
                  max(4, w * 0.006), _ACCENT),
            text("Details",
                 "Saturday, 10 in the morning\n"
                 "Community hall — all are welcome",
                 w * 0.12, h * 0.53, w * 0.76, h * 0.16, w * 0.04,
                 font="body", line_height=1.45),
        ]
    for layer in layers:
        for field in ("x", "y", "w", "h"):
            layer[field] = round(layer[field], 2)
    if texts is not None:
        if not isinstance(texts, dict):
            raise PosterDesignError(
                "Layout texts must map layer names to words.")
        by_name = {layer["name"]: layer for layer in layers
                   if layer["type"] == "text"}
        for name, value in texts.items():
            if name not in by_name:
                raise PosterDesignError(
                    f"This layout has no text layer called '{name}'. "
                    "Its text layers are: "
                    + ", ".join(by_name) + ".")
            if not isinstance(value, str) \
                    or len(value) > MAX_TEXT_CHARS:
                raise PosterDesignError(
                    f"Text for '{name}' must be at most "
                    f"{MAX_TEXT_CHARS} characters.")
            by_name[name]["text"] = value
    return validate_poster_design({
        "version": 1, "width": width, "height": height,
        "background": background, "layers": layers})


def _expand_layout_shortcut(raw: dict) -> dict:
    allowed = {"layout", "preset", "width", "height", "texts",
               "background"}
    unknown = sorted(set(raw) - allowed)
    if unknown:
        raise PosterDesignError(
            "A layout poster takes layout, preset (or width/height), "
            f"texts and background — not: {', '.join(unknown)}.")
    return starter_layout_design(
        raw.get("layout"), raw.get("preset", "instagram-portrait"),
        width=raw.get("width"), height=raw.get("height"),
        texts=raw.get("texts"),
        background=raw.get("background", _PAPER))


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

def _wrap_text(text: str, font_size: float, width: float,
               wrap: bool = True) -> list[str]:
    """Greedy wrap by estimated glyph width (SVG has no layout engine
    we can ask; 0.52em average is close for the bundled sans faces).
    A single word longer than the box breaks across lines rather than
    running off the page; wrap=False keeps typed lines whole."""
    if not wrap:
        return (text or "").split("\n")
    max_chars = max(1, int(width / max(1.0, font_size * 0.52)))
    lines: list[str] = []
    for paragraph in (text or "").split("\n"):
        words = paragraph.split()
        if not words:
            lines.append("")
            continue
        line = ""
        for word in words:
            while len(word) > max_chars:  # break the long word itself
                if line:
                    lines.append(line)
                    line = ""
                lines.append(word[:max_chars])
                word = word[max_chars:]  # noqa: PLW2901 — remainder
            if not line:
                line = word
            elif len(line) + 1 + len(word) <= max_chars:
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
    lines = _wrap_text(layer["text"], size, w, layer.get("wrap", True))
    anchor = {"left": "start", "center": "middle", "right": "end"}[layer["align"]]
    tx = {"left": x, "center": cx, "right": x + w}[layer["align"]]
    weight = ' font-weight="700"' if layer["bold"] else ""
    style = ' font-style="italic"' if layer["italic"] else ""
    tspans = "".join(
        f'<tspan x="{tx:g}" dy="{0 if i == 0 else size * layer["line_height"]:g}">'
        # XML-illegal control characters would make the file
        # unreadable; they are invisible in the editor too.
        f"{_html.escape(_XML_SAFE_RE.sub('', line)) if line else ' '}</tspan>"
        for i, line in enumerate(lines))
    # RAE-I: the editor and PNG clip text to the layer box
    # (overflow hidden / overlay height); SVG showed the lines
    # below the box the user thought were hidden. Clip the same
    # way — sideways only when wrapping, since a no-wrap line
    # runs wide in the editor and PNG too.
    clip_id = f"clip-text-{layer['id']}"
    # RAE judge: no-wrap runs wide however long the line is —
    # a 3x-box sideways clip cut lines the editor/PNG show
    # whole. Clip vertically only (a very wide rect).
    clip_x, clip_w = ((x, w) if layer.get("wrap", True)
                      else (x - 100000, w + 200000))
    clip = (f'<clipPath id="{clip_id}"><rect x="{clip_x:g}" y="{y:g}" '
            f'width="{clip_w:g}" height="{h:g}"/></clipPath>')
    return (
        f"{open_tag}{clip}"
        f'<text x="{tx:g}" y="{y + size:g}" text-anchor="{anchor}" '
        f'clip-path="url(#{clip_id})" '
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
    if fit == "cover":
        # Crop to the target aspect first, then resize: scaling an
        # extreme-aspect source (1x4000 into a square) the other way
        # builds an intermediate hundreds of times the target size
        # and hangs the export (P11-STRESS).
        target = w / h
        if img.width / img.height > target:
            crop_w = max(1, round(img.height * target))
            left = (img.width - crop_w) // 2
            img = img.crop((left, 0, left + crop_w, img.height))
        else:
            crop_h = max(1, round(img.width / target))
            top = (img.height - crop_h) // 2
            img = img.crop((0, top, img.width, top + crop_h))
        return img.resize((w, h), Image.LANCZOS)
    scale = min(w / img.width, h / img.height)
    resized = img.resize(
        (max(1, round(img.width * scale)), max(1, round(img.height * scale))),
        Image.LANCZOS)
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
            if source.width * source.height > MAX_SOURCE_PIXELS:
                raise PosterDesignError(  # noqa: TRY301 — caught below
                    f"The picture in layer '{layer['name']}' is too "
                    "large to export; use a smaller picture.")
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
    return _draw_text_layer(layer, scale)


# ------------------------------------------------------------- raster fonts
# Vendored faces for PNG/JPG (P11-DESIGN). The three variable TTFs are
# converted from the shipped woff2 (scripts/convert_poster_fonts.py);
# serif reuses the KaTeX_Main TTFs. Coverage ranges are the faces' real
# cmaps (latin subsets) — a line outside them falls back per line.

_FRONTEND = Path(__file__).resolve().parents[1] / "frontend"
_FONT_FILES = {
    # role -> (path, variable-weight axis?) ; serif picks by style below
    "display": (_FRONTEND / "assets/fonts/Sora-latin.ttf", True),
    "body": (_FRONTEND / "assets/fonts/Inter-latin.ttf", True),
    "mono": (_FRONTEND / "assets/fonts/JetBrainsMono-latin.ttf", True),
}
_SERIF_FILES = {
    (False, False): "KaTeX_Main-Regular.ttf",
    (True, False): "KaTeX_Main-Bold.ttf",
    (False, True): "KaTeX_Main-Italic.ttf",
    (True, True): "KaTeX_Main-BoldItalic.ttf",
}
# Vendored Devanagari faces (P12-DESIGN): Noto Sans/Serif Devanagari
# subsets (OFL 1.1, licence beside the files), regenerated by
# scripts/convert_poster_fonts.py --devanagari. (serif?, bold?) -> file.
_DEVANAGARI_FILES = {
    (False, False): _FRONTEND / "assets/fonts/NotoSansDevanagari-Regular.ttf",
    (False, True): _FRONTEND / "assets/fonts/NotoSansDevanagari-Bold.ttf",
    (True, False): _FRONTEND / "assets/fonts/NotoSerifDevanagari-Regular.ttf",
    (True, True): _FRONTEND / "assets/fonts/NotoSerifDevanagari-Bold.ttf",
}
# The subsets' real cmap: basic digits/punctuation, Devanagari,
# Vedic extensions, ZWJ/ZWNJ, common punctuation, ₹, Devanagari
# Extended-A. No latin letters — mixed lines render per run.
_DEVANAGARI_COVERAGE = (
    (32, 35), (37, 37), (39, 63), (91, 95), (123, 126), (160, 160),
    (215, 215), (247, 247), (0x900, 0x97F), (0x1CD0, 0x1CFF),
    (0x200B, 0x200D), (0x2010, 0x2010), (0x2013, 0x2014),
    (0x2018, 0x2019), (0x201C, 0x201D), (0x2026, 0x2026),
    (0x20B9, 0x20B9), (0x20F0, 0x20F0), (0x2212, 0x2212),
    (0x25CC, 0x25CC), (0xA830, 0xA839), (0xA8E0, 0xA8FF))
_LATIN_COVERAGE = ((32, 126), (160, 255), (8211, 8212), (8216, 8218),
                   (8220, 8222), (8226, 8226), (8230, 8230),
                   (8364, 8364), (8482, 8482))
_FONT_COVERAGE = {
    "display": _LATIN_COVERAGE, "body": _LATIN_COVERAGE,
    "mono": _LATIN_COVERAGE,
    "serif": ((32, 95), (97, 126), (160, 160), (163, 163), (167, 168),
              (176, 177), (198, 198), (215, 216), (223, 223),
              (230, 230), (247, 248), (338, 339), (8211, 8212),
              (8216, 8217), (8220, 8221), (8224, 8225), (8230, 8230)),
    # KaTeX_Main-Italic/BoldItalic are narrower (no $ < > \ { | }).
    "serif-italic": ((32, 35), (37, 59), (61, 61), (63, 91), (93, 95),
                     (97, 122), (126, 126), (160, 160), (198, 198),
                     (216, 216), (223, 223), (230, 230), (248, 248),
                     (338, 339), (8211, 8212), (8216, 8217),
                     (8220, 8221)),
}
# Last-resort faces for lines the latin subsets cannot draw (₹,
# Devanagari, …): well-known system locations, first hit wins. Absent
# everywhere -> the chosen face draws boxes for those glyphs (the UI
# note says so); nothing is fetched, offline-first holds.
_SYSTEM_FALLBACKS = (
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
     "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ("/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
     "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"),
    ("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
     "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
    ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
    ("/System/Library/Fonts/Helvetica.ttc", None),
)
_DEVANAGARI_FALLBACKS = (
    ("/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf",
     "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf"),
    ("C:/Windows/Fonts/mangal.ttf", "C:/Windows/Fonts/mangalb.ttf"),
) + _SYSTEM_FALLBACKS

# FIX8-REL: bounded LRU — size (8-800) x export scale (1-3) x
# weight x face made thousands of Pillow fonts cached for the
# process life on a weak laptop.
_FONT_CACHE_MAX = 128
_font_cache: dict = {}


def _load_font(path, size: int, weight: int | None = None):
    """Cached Pillow font; variable faces get a real weight instance."""
    key = (str(path), size, weight)
    if key in _font_cache:
        font = _font_cache.pop(key)
        _font_cache[key] = font
        return font
    from PIL import ImageFont  # noqa: PLC0415

    font = ImageFont.truetype(str(path), size)
    if weight is not None:
        # Fixed face / old FreeType: keep the default instance.
        with contextlib.suppress(Exception):
            font.set_variation_by_axes([weight])
    _font_cache[key] = font
    while len(_font_cache) > _FONT_CACHE_MAX:
        _font_cache.pop(next(iter(_font_cache)))
    return font


def _covered(text: str, coverage) -> bool:
    return all(any(lo <= ord(ch) <= hi for lo, hi in coverage)
               for ch in text if ch not in "\n\t")


def _system_fallback_font(text: str, size: int, bold: bool):
    candidates = (_DEVANAGARI_FALLBACKS
                  if any(0x900 <= ord(ch) <= 0x97F for ch in text)
                  else _SYSTEM_FALLBACKS)
    for regular, bold_path in candidates:
        path = bold_path if bold and bold_path else regular
        if Path(path).is_file():
            try:
                return _load_font(path, size), bool(bold and not bold_path)
            except Exception:
                continue
    return None, False


def _line_font(layer: dict, line: str, size: int):
    """(font, stroke_for_bold, synthesise_oblique) for one line."""
    role, bold, italic = layer["font"], layer["bold"], layer["italic"]
    if role == "serif":
        coverage = _FONT_COVERAGE["serif-italic" if italic else "serif"]
        if _covered(line, coverage):
            path = (_FRONTEND / "js/vendor/katex/fonts"
                    / _SERIF_FILES[(bold, italic)])
            if path.is_file():
                return _load_font(path, size), False, False
        elif italic and _covered(line, _FONT_COVERAGE["serif"]):
            # Upright serif beats boxes for $ < > etc. in italic.
            path = (_FRONTEND / "js/vendor/katex/fonts"
                    / _SERIF_FILES[(bold, False)])
            if path.is_file():
                return _load_font(path, size), False, False
    elif _covered(line, _FONT_COVERAGE[role]):
        path, variable = _FONT_FILES[role]
        if path.is_file():
            weight = 700 if bold else 400
            return (_load_font(path, size, weight if variable else None),
                    False, italic)
    fallback, stroke = _system_fallback_font(line, size, bold)
    if fallback is not None:
        return fallback, stroke, italic
    # Nothing can draw this line fully: chosen face, boxes and all,
    # rather than Pillow's built-in (which lacks even é/—).
    if role == "serif":
        path = (_FRONTEND / "js/vendor/katex/fonts"
                / _SERIF_FILES[(bold, italic)])
        return _load_font(path, size), False, False
    path, _variable = _FONT_FILES[role]
    return _load_font(path, size, 700 if bold else 400), False, italic


def _role_coverage(layer: dict):
    if layer["font"] == "serif":
        return _FONT_COVERAGE["serif-italic" if layer["italic"] else "serif"]
    return _FONT_COVERAGE[layer["font"]]


def _line_runs(layer: dict, line: str, size: int):
    """[(text, font, stroke_for_bold, synthesise_oblique), ...] for a
    line, split into runs (P12-DESIGN).

    The latin subsets have no Devanagari and the vendored Noto
    Devanagari subsets have no latin letters, so a mixed line
    ("Happy दीवाली ₹500") draws run by run, each in a face that can
    actually draw it — no system font needed. Characters both faces
    cover (digits, spaces, punctuation) stay with the run before
    them, so "₹500" keeps one face. A character neither face covers
    (another script) sends the whole line down the old system-font
    fallback path, unchanged."""
    role_cov = _role_coverage(layer)
    classes = []
    for ch in line:
        in_role = _covered(ch, role_cov)
        in_dev = _covered(ch, _DEVANAGARI_COVERAGE)
        if in_dev and not in_role:
            classes.append("dev")
        elif in_role and not in_dev:
            classes.append("role")
        elif in_role and in_dev:
            classes.append(None)  # either face: inherit neighbour
        else:
            classes.append("other")
    if "dev" not in classes or "other" in classes:
        font, stroke, oblique = _line_font(layer, line, size)
        return [(line, font, stroke, oblique)]
    dev_path = _DEVANAGARI_FILES[(layer["font"] == "serif", layer["bold"])]
    if not dev_path.is_file():
        font, stroke, oblique = _line_font(layer, line, size)
        return [(line, font, stroke, oblique)]
    # Inherit: leading either-face characters take the first real
    # class; the rest take the class before them.
    first = next(c for c in classes if c)
    filled, last = [], first
    for cls in classes:
        last = cls or last
        filled.append(last)
    dev_font = _load_font(dev_path, size)
    runs = []
    start = 0
    for i in range(1, len(line) + 1):
        if i == len(line) or filled[i] != filled[start]:
            text = line[start:i]
            if filled[start] == "dev":
                # No Devanagari italic file: synthesise the oblique.
                runs.append((text, dev_font, False, layer["italic"]))
            else:
                font, stroke, oblique = _line_font(layer, text, size)
                runs.append((text, font, stroke, oblique))
            start = i
    return runs


def _measure_line(layer: dict, line: str, size: int, probe) -> float:
    return sum(probe.textlength(text, font=font)
               for text, font, _s, _o in _line_runs(layer, line, size))


def _measured_lines(  # noqa: PLR0912 — wrap + cluster-safe break
        layer: dict, width: int, size: int, measure) -> Iterator[str]:
    """Wrap by measured glyph width; long words break by character."""
    if not layer.get("wrap", True):
        yield from (layer["text"] or "").split("\n")
        return
    for paragraph in (layer["text"] or "").split("\n"):
        words = paragraph.split()
        if not words:
            yield ""
            continue
        line = ""
        for word in words:
            while measure(word) > width and len(word) > 1:
                if line:
                    yield line
                    line = ""
                # Binary-search the longest fitting prefix: stepping
                # down one character at a time re-measures O(n^2)
                # prefixes and a 1000-char word in a narrow box hung
                # the export for minutes (P11-STRESS).
                lo, hi = 1, len(word)
                while lo < hi:
                    mid = (lo + hi + 1) // 2
                    if measure(word[:mid]) <= width:
                        lo = mid
                    else:
                        hi = mid - 1
                cut = lo
                # Never split a combining mark / virama / ZWJ from
                # its base letter (Devanagari conjuncts, accents):
                # a cut there draws broken glyphs on both lines.
                while cut < len(word) and (
                        unicodedata.combining(word[cut])
                        or unicodedata.category(word[cut])
                        in ("Mn", "Mc", "Me")
                        or word[cut] in "\u094d\u200c\u200d"):
                    cut += 1
                yield word[:cut]
                word = word[cut:]  # noqa: PLW2901 — remainder
            if not line:
                line = word
            elif measure(f"{line} {word}") <= width:
                line = f"{line} {word}"
            else:
                yield line
                line = word
        yield line


def _draw_text_layer(layer: dict, scale: int):
    """Text on its overlay in the chosen vendored face: measured wrap
    (or typed lines whole, running past the box), align, line-height,
    real bold, italic (real serif files, synthesised oblique else).

    The overlay is padded symmetrically when a line is wider than the
    box (wrap off) or italic shear needs room, so the caller's
    centre-based placement and rotation stay exact."""
    from PIL import Image, ImageDraw  # noqa: PLC0415

    w = max(1, round(layer["w"] * scale))
    h = max(1, round(layer["h"] * scale))
    size = max(8, round(layer["font_size"] * scale))
    probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    measure = lambda s: _measure_line(layer, s, size, probe)  # noqa: E731
    # Only wrap and measure rows the overlay can display. On narrow layers,
    # one long word can otherwise trigger thousands of invisible glyph runs.
    line_px = size * layer["line_height"]
    lines = list(islice(_measured_lines(layer, w, size, measure), math.ceil(h / line_px)))
    widest = max((measure(line) for line in lines if line), default=0)
    pad = max(0, math.ceil(widest) - w)
    if layer["italic"]:
        pad = max(pad, math.ceil(0.22 * size * 1.35) + 2)
    # A line wider than the widest canvas cannot be seen anyway; cap
    # the overlay so one nowrap layer cannot allocate without bound.
    pad = min(pad, max(0, MAX_CANVAS * scale - w))
    if (w + 2 * pad) * h > MAX_EXPORT_PIXELS:
        # The padded overlay is what actually gets allocated; the
        # layer-box budget in _render_canvas cannot see the padding,
        # so a narrow, tall, nowrap layer could allocate far past
        # the export budget (P11-STRESS).
        raise PosterDesignError(
            "A text layer in this poster is too large to export at "
            "this scale; shrink the layer or export at 1x.")
    overlay = Image.new("RGBA", (w + 2 * pad, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    colour = _hex_rgb(layer["color"]) + (255,)
    for i, line in enumerate(lines):
        if not line:
            continue
        runs = _line_runs(layer, line, size)
        widths = [probe.textlength(text, font=font)
                  for text, font, _s, _o in runs]
        total = sum(widths)
        start_x = {"left": pad, "center": pad + (w - total) / 2,
                   "right": pad + w - total}[layer["align"]]
        oblique = any(run[3] for run in runs)
        y = i * line_px

        def draw_runs(target, origin_x, origin_y,
                      runs=runs, widths=widths):
            cursor = origin_x
            for (text, font, stroke_bold, _o), run_w in zip(runs, widths, strict=True):
                stroke = max(1, size // 24) if stroke_bold else 0
                target.text((cursor, origin_y), text, font=font,
                            fill=colour, anchor="la",
                            stroke_width=stroke, stroke_fill=colour)
                cursor += run_w

        if not oblique:
            draw_runs(draw, start_x, y)
            continue
        # Synthesised oblique: draw the line on a strip, shear it.
        shear = 0.22
        strip_h = max(1, round(size * 1.35))
        strip_pad = math.ceil(shear * strip_h) + 2
        strip = Image.new(
            "RGBA", (overlay.width + 2 * strip_pad, strip_h), (0, 0, 0, 0))
        draw_runs(ImageDraw.Draw(strip), start_x + strip_pad, 0)
        strip = strip.transform(
            strip.size, Image.AFFINE,
            (1, shear, -shear * strip_h, 0, 1, 0),
            resample=Image.BICUBIC)
        overlay.alpha_composite(strip, (-strip_pad, round(y)))
    return overlay


def _render_canvas(design: dict, scale: int, resolve_image=None):
    """The poster as a Pillow RGBA image at ``scale`` (1x/2x/3x)."""
    if isinstance(scale, bool) or not isinstance(scale, int) \
            or scale not in EXPORT_SCALES:
        raise PosterDesignError("Export scale must be 1, 2 or 3.")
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
    return canvas


def render_poster_png(design: dict, scale: int = 1,
                      resolve_image=None) -> bytes:
    """PNG at 1x, 2x or 3x the design size (exact preset dimensions
    times the scale), drawn with Pillow in the vendored faces."""
    buf = io.BytesIO()
    _render_canvas(design, scale, resolve_image).save(buf, format="PNG")
    return buf.getvalue()


def render_poster_jpeg(design: dict, scale: int = 1, resolve_image=None,
                       quality: int = 92) -> bytes:
    """JPG at 1x, 2x or 3x. JPG has no transparency: a transparent
    page flattens onto paper white, a coloured page onto its colour."""
    from PIL import Image  # noqa: PLC0415

    canvas = _render_canvas(design, scale, resolve_image)
    flat = Image.new("RGB", canvas.size, (255, 255, 255))
    flat.paste(canvas, mask=canvas.getchannel("A"))
    buf = io.BytesIO()
    flat.save(buf, format="JPEG", quality=max(1, min(100, quality)))
    return buf.getvalue()
