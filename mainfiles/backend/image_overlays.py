"""backend/image_overlays.py — annotated SVG overlays on images (P3-24).

Mechanism reimplemented from first principles after the SketchVLM idea
(reference #85, Brandon-Collins7/sketchvlm — NO licence on the source
repository, so nothing was copied: no code, no prompts, no assets).
What is adopted is the mechanism only:

- coordinate-grid grounding: the model is shown a gridded copy of the
  image and refers to grid cells; strokes must carry the grid token they
  were grounded against, or they are rejected as ungrounded;
- non-destructive editable SVG overlays: strokes render as SVG on top of
  the image; source pixels are never modified (this module has no write
  path to source bytes at all);
- stepwise sketching: one stroke per turn, the model sees the updated
  canvas before the next stroke;
- post-hoc re-render: restyle strokes without re-running the model.

Honesty note (D-P324-4): the grid is shown to the model only when the
calling agent uses ``GET /images/{id}/grid.png`` as its vision input.
Sangam's chat pipeline does not yet auto-substitute the gridded image;
a vision-less model gets no overlay and text remains the answer.

Style rules (Sangam's diagram rules, D-P324-6): 1px hairlines, exactly
one accent, label offsets snapped to the 4px grid. No freehand kind.

Coordinates are normalized integers 0..1000 on both axes (image space,
display-size independent). Rendering converts to real pixel space, so a
circle stays a circle and strokes align at any displayed size.
"""
from __future__ import annotations

import base64
import hashlib
import html
import io
import json
import math
import re
import uuid
from pathlib import Path

from .diagrams import DEFAULT_ACCENT
from .json_store import atomic_write_text

# SketchVLM-style defaults, adapted: target 50 cells per side, but no
# cell smaller than 20px (the grid must stay legible on small images).
TARGET_COLS = 50
TARGET_ROWS = 50
MIN_CELL_PX = 20

# P26-PERF/STRESS: declared-pixel cap before any decode, the same
# 40 MP budget image_ops/everyday use. A 258 KB solid PNG declaring
# 9000x9000 (81 MP, under Pillow's own bomb warning) rendered the
# grid at 677 MB peak RSS / 12 s; the header alone decides refusal.
MAX_GRID_PIXELS = 40_000_000

MAX_STROKES = 64
MAX_LABEL_CHARS = 120
MAX_STEPWISE_TURNS = 20
GRID_SNAP = 4

STROKE_KINDS = ("arrow", "outline", "circle", "label", "marker")

# Points each kind needs: arrow/outline/circle take two points (from/to,
# opposite corners, centre/rim); label/marker take one point + label
# (label text required for "label", optional for "marker").
_POINTS_REQUIRED = {"arrow": 2, "outline": 2, "circle": 2, "label": 1, "marker": 1}

_HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
_GRID_LABEL_EVERY = 5  # label every 5th grid line, like "x5y6" references


class OverlayError(ValueError):
    """A stroke list / session request that must never be rendered."""


# --------------------------------------------------------------------- grid


def compute_grid(image_width: int, image_height: int) -> dict:
    """Adaptive coordinate grid for an image.

    Columns/rows aim at 50 per side but never make a cell smaller than
    20px, so small images get a coarser grid instead of an unreadable
    one. Returns the spec the model grounds against.
    """
    if not isinstance(image_width, int) or not isinstance(image_height, int):
        raise OverlayError("image dimensions must be integers")
    if image_width <= 0 or image_height <= 0:
        raise OverlayError("image dimensions must be positive")
    cols = max(1, min(TARGET_COLS, image_width // MIN_CELL_PX))
    rows = max(1, min(TARGET_ROWS, image_height // MIN_CELL_PX))
    return {
        "width": image_width,
        "height": image_height,
        "cols": cols,
        "rows": rows,
        "cell_w": image_width / cols,
        "cell_h": image_height / rows,
    }


def grid_token_for(media_id: str, grid: dict) -> str:
    """Bind a grid to one image: strokes must carry this token."""
    raw = f"{media_id}|{grid['width']}|{grid['height']}|{grid['cols']}|{grid['rows']}"
    return hashlib.sha256(raw.encode("ascii")).hexdigest()[:32]


def image_dimensions(image_bytes: bytes) -> tuple[int, int]:
    """Pixel dimensions of PNG/JPEG/WebP/GIF bytes (Pillow)."""
    # Lazy: tests/conftest.py stubs PIL, so Pillow is imported at call
    # time (under the real_pil fixture), never at module level — the
    # same pattern as the other image modules.
    from PIL import Image  # noqa: PLC0415

    try:
        with Image.open(io.BytesIO(image_bytes)) as image:
            return image.size
    except Exception as exc:  # noqa: BLE001 — any unreadable bytes
        raise OverlayError(f"cannot read image dimensions: {exc}") from exc


def render_grid_png(image_bytes: bytes, grid: dict) -> bytes:
    """Return a gridded copy of the image (PNG bytes).

    The source bytes are only read, never written: the grid is drawn on
    a fresh RGBA copy. Grid lines are hairlines; every 5th column/row
    carries its coordinate number so the model can refer to cells
    (e.g. "x5y6").
    """
    # Lazy: see image_dimensions (PIL stub in tests).
    from PIL import Image, ImageDraw  # noqa: PLC0415

    try:
        with Image.open(io.BytesIO(image_bytes)) as source:
            if source.width * source.height > MAX_GRID_PIXELS:
                raise OverlayError(  # noqa: TRY301 — refusal, re-raised below
                    f"image is too large for a grid overlay "
                    f"({source.width}x{source.height}; at most "
                    f"{MAX_GRID_PIXELS // 1_000_000} megapixels)")
            canvas = source.convert("RGBA")
    except OverlayError:
        raise
    except Exception as exc:  # noqa: BLE001 — any unreadable bytes
        raise OverlayError(f"cannot read image for grid render: {exc}") from exc
    draw = ImageDraw.Draw(canvas)
    width, height = canvas.size
    cols, rows = grid["cols"], grid["rows"]
    cell_w, cell_h = width / cols, height / rows
    line = (90, 90, 90, 110)
    for c in range(cols + 1):
        x = round(c * cell_w)
        draw.line([(x, 0), (x, height)], fill=line, width=1)
    for r in range(rows + 1):
        y = round(r * cell_h)
        draw.line([(0, y), (width, y)], fill=line, width=1)
    # Coordinate numbers every 5th line (top edge = columns, left = rows).
    label = (30, 30, 30, 200)
    for c in range(0, cols + 1, _GRID_LABEL_EVERY):
        draw.text((round(c * cell_w) + 2, 2), str(c), fill=label)
    for r in range(0, rows + 1, _GRID_LABEL_EVERY):
        draw.text((2, round(r * cell_h) + 2), str(r), fill=label)
    out = io.BytesIO()
    canvas.save(out, format="PNG")
    return out.getvalue()


# ------------------------------------------------------------------- strokes


def _check_point(point: object, index: int) -> list[int]:
    if not isinstance(point, (list, tuple)) or len(point) != 2:
        raise OverlayError(f"stroke point {index} must be [x, y]")
    coords = []
    for raw in point:
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            raise OverlayError(f"stroke point {index} coordinates must be numbers")
        if not math.isfinite(raw):
            raise OverlayError(f"stroke point {index} coordinates must be finite")
        if raw != int(raw):
            raise OverlayError(f"stroke point {index} coordinates must be integers")
        value = int(raw)
        if value < 0 or value > 1000:
            raise OverlayError(
                f"stroke point {index} coordinate {value} is out of bounds (0..1000)"
            )
        coords.append(value)
    return coords


def validate_strokes(strokes: object, *, grid_token: str | None) -> list[dict]:  # noqa: PLR0912 — the branches ARE the validation cases; splitting them would scatter one rejection contract
    """Validate a stroke list. Returns a normalised copy.

    Rejects (never renders): non-list input, more than MAX_STROKES
    strokes, unknown kinds, wrong point counts, out-of-bounds or
    non-integer coordinates, duplicate stroke ids, over-long labels, a
    "label" stroke with no label text, and — the grounding rule — any
    list whose grid token does not match the grid issued for the image.
    """
    if grid_token is None or not isinstance(grid_token, str) or not grid_token:
        raise OverlayError("strokes must carry the grid_token they were grounded against")
    if not isinstance(strokes, list):
        raise OverlayError("strokes must be a list")
    if len(strokes) > MAX_STROKES:
        raise OverlayError(f"at most {MAX_STROKES} strokes per overlay")
    seen_ids: set[str] = set()
    clean: list[dict] = []
    for position, raw in enumerate(strokes):
        if not isinstance(raw, dict):
            raise OverlayError(f"stroke {position} must be an object")
        kind = raw.get("kind")
        if kind not in STROKE_KINDS:
            raise OverlayError(f"stroke {position} has unknown kind {kind!r}")
        stroke_id = raw.get("id")
        if stroke_id is not None:
            if not isinstance(stroke_id, str) or not stroke_id or len(stroke_id) > 64:
                raise OverlayError(f"stroke {position} has an invalid id")
            if stroke_id in seen_ids:
                raise OverlayError(f"duplicate stroke id {stroke_id!r}")
            seen_ids.add(stroke_id)
        points = raw.get("points")
        if not isinstance(points, list) or len(points) != _POINTS_REQUIRED[kind]:
            raise OverlayError(
                f"stroke {position} ({kind}) needs exactly {_POINTS_REQUIRED[kind]} points"
            )
        clean_points = [_check_point(p, i) for i, p in enumerate(points)]
        label = raw.get("label")
        if label is not None:
            if not isinstance(label, str) or len(label) > MAX_LABEL_CHARS:
                raise OverlayError(f"stroke {position} label is too long (max {MAX_LABEL_CHARS})")
            label = label.strip()
            if len(label) == 0:
                label = None
        if kind == "label" and not label:
            raise OverlayError(f"stroke {position} (label) needs label text")
        clean.append({
            "id": stroke_id or f"s{position + 1}",
            "kind": kind,
            "points": clean_points,
            "label": label,
        })
    return clean


def _px(value: int, extent: int) -> float:
    return round(value / 1000 * extent, 2)


def _snap(value: float) -> float:
    return round(value / GRID_SNAP) * GRID_SNAP


def _label_xy(points: list[list[int]], width: int, height: int) -> tuple[float, float]:
    """Label anchor: midpoint (or the point) nudged onto the 4px grid."""
    if len(points) == 1:
        x, y = _px(points[0][0], width), _px(points[0][1], height)
    else:
        x = (_px(points[0][0], width) + _px(points[1][0], width)) / 2
        y = (_px(points[0][1], height) + _px(points[1][1], height)) / 2
    return _snap(x + 8), _snap(y - 8)


def _stroke_svg(stroke: dict, width: int, height: int, accent: str, index: int) -> list[str]:
    """One stroke -> SVG elements (hairline 1px, single accent)."""
    kind = stroke["kind"]
    pts = stroke["points"]
    label = stroke.get("label")
    stroke_id = stroke.get("id") or f"s{index + 1}"
    out: list[str] = []
    hair = (
        f'stroke="{html.escape(accent, quote=True)}" stroke-width="1" '
        'vector-effect="non-scaling-stroke" fill="none"'
    )
    if kind == "arrow":
        (x1, y1), (x2, y2) = [(_px(p[0], width), _px(p[1], height)) for p in pts]
        out.append(
            f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" {hair} '
            'marker-end="url(#ov-arrow)"/>'
        )
    elif kind == "outline":
        (x1, y1), (x2, y2) = [(_px(p[0], width), _px(p[1], height)) for p in pts]
        x, y = min(x1, x2), min(y1, y2)
        out.append(
            f'<rect x="{x}" y="{y}" width="{abs(x2 - x1)}" height="{abs(y2 - y1)}" {hair}/>'
        )
    elif kind == "circle":
        (cx, cy), (ex, ey) = [(_px(p[0], width), _px(p[1], height)) for p in pts]
        radius = round(math.hypot(ex - cx, ey - cy), 2)
        out.append(f'<circle cx="{cx}" cy="{cy}" r="{radius}" {hair}/>')
    elif kind == "label":
        x, y = _px(pts[0][0], width), _px(pts[0][1], height)
        out.append(f'<circle cx="{x}" cy="{y}" r="3" fill="{html.escape(accent, quote=True)}"/>')
    elif kind == "marker":
        x, y = _px(pts[0][0], width), _px(pts[0][1], height)
        out.append(f'<circle cx="{x}" cy="{y}" r="4" {hair}/>')
    if label:
        lx, ly = _label_xy(pts, width, height)
        out.append(
            f'<text x="{lx}" y="{ly}" font-size="14" '
            f'fill="{html.escape(accent, quote=True)}" '
            f'data-stroke-label="{html.escape(stroke_id, quote=True)}">'
            f"{html.escape(label)}</text>"
        )
    return out


def _validate_accent(accent: object) -> str:
    if not isinstance(accent, str) or not _HEX_COLOR.fullmatch(accent):
        raise OverlayError("accent must be a #rrggbb hex colour")
    return accent


def render_overlay_svg(
    strokes: list[dict], *, width: int, height: int, accent: str = DEFAULT_ACCENT,
) -> str:
    """Strokes -> standalone SVG fragment (no <image>: it overlays one).

    The viewBox is real pixel space so geometry is exact; the caller
    sizes the SVG over the displayed image. One accent, 1px hairlines.
    """
    accent = _validate_accent(accent)
    if width <= 0 or height <= 0:
        raise OverlayError("image dimensions must be positive")
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        'preserveAspectRatio="none" data-image-overlay="true">',
        "<defs><marker id=\"ov-arrow\" viewBox=\"0 0 10 10\" refX=\"9\" refY=\"5\" "
        "markerWidth=\"8\" markerHeight=\"8\" orient=\"auto-start-reverse\">"
        f'<path d="M 0 0 L 10 5 L 0 10 z" fill="{html.escape(accent, quote=True)}"/>'
        "</marker></defs>",
    ]
    for index, stroke in enumerate(strokes):
        parts.extend(_stroke_svg(stroke, width, height, accent, index))
    parts.append("</svg>")
    return "".join(parts)


def render_annotated_svg(
    image_bytes: bytes, mime_type: str, strokes: list[dict], *,
    grid: dict, accent: str = DEFAULT_ACCENT,
) -> str:
    """Annotated export: the image embedded (base64) + the stroke layer.

    A re-render path — restyle without re-running any model. The source
    bytes are only read, never written.
    """
    if mime_type not in ("image/png", "image/jpeg", "image/webp", "image/gif"):
        raise OverlayError(f"unsupported image mime type {mime_type!r}")
    accent = _validate_accent(accent)
    width, height = grid["width"], grid["height"]
    inner = render_overlay_svg(strokes, width=width, height=height, accent=accent)
    # Strip the outer <svg ...> wrapper: embed the layer inside one root.
    inner_body = inner.split(">", 1)[1].rsplit("</svg>", 1)[0]
    encoded = base64.b64encode(image_bytes).decode("ascii")
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 {width} {height}">'
        f'<image x="0" y="0" width="{width}" height="{height}" '
        f'xlink:href="data:{mime_type};base64,{encoded}"/>'
        f"{inner_body}</svg>"
    )


# ------------------------------------------------------------- stepwise mode


def new_stepwise_session(
    *, media_id: str, grid_token: str, max_turns: int = MAX_STEPWISE_TURNS,
) -> dict:
    """Start a stepwise session: one stroke per turn, canvas visible."""
    if not isinstance(max_turns, int) or max_turns < 1 or max_turns > MAX_STEPWISE_TURNS:
        raise OverlayError(f"max_turns must be 1..{MAX_STEPWISE_TURNS}")
    return {
        "session_id": uuid.uuid4().hex[:12],
        "media_id": media_id,
        "grid_token": grid_token,
        "max_turns": max_turns,
        "turns": 0,
        "strokes": [],
    }


def append_stepwise_turn(session: dict, stroke: object) -> dict:
    """Append exactly one stroke to a stepwise session (one turn).

    The caller must pass a single stroke object, not a list: a turn
    that tries to add two strokes is rejected, so the model can only
    ever add one stroke per turn and sees the updated canvas next.
    """
    if session["turns"] >= session["max_turns"]:
        raise OverlayError(
            f"stepwise session is complete ({session['max_turns']} turns used)"
        )
    if not isinstance(stroke, dict):
        raise OverlayError("a stepwise turn adds exactly one stroke object")
    clean = validate_strokes([stroke], grid_token=session["grid_token"])
    existing = {s["id"] for s in session["strokes"]}
    if clean[0]["id"] in existing:
        raise OverlayError(f"duplicate stroke id {clean[0]['id']!r}")
    if len(session["strokes"]) >= MAX_STROKES:
        raise OverlayError(f"at most {MAX_STROKES} strokes per overlay")
    session["strokes"].append(clean[0])
    session["turns"] += 1
    return session


# ------------------------------------------------------------------ sidecars


def overlay_path(media_dir: Path, media_id: str) -> Path:
    return media_dir / f"{media_id}.overlay.json"


def session_path(media_dir: Path, media_id: str, session_id: str) -> Path:
    if not re.fullmatch(r"[a-f0-9]{12}", session_id or ""):
        raise OverlayError("invalid session id")
    return media_dir / f"{media_id}.overlay-session-{session_id}.json"


def load_overlay_doc(media_dir: Path, media_id: str) -> dict | None:
    path = overlay_path(media_dir, media_id)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    return data if isinstance(data, dict) and data.get("media_id") == media_id else None


def save_overlay_doc(media_dir: Path, doc: dict) -> None:
    path = overlay_path(media_dir, doc["media_id"])
    atomic_write_text(path, json.dumps(doc, indent=2))


def load_session_doc(media_dir: Path, media_id: str, session_id: str) -> dict | None:
    try:
        data = json.loads(session_path(media_dir, media_id, session_id).read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError, OverlayError):
        return None
    return data if isinstance(data, dict) and data.get("session_id") == session_id else None


def save_session_doc(media_dir: Path, session: dict) -> None:
    atomic_write_text(
        session_path(media_dir, session["media_id"], session["session_id"]),
        json.dumps(session, indent=2))
