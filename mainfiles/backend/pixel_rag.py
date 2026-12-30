"""backend/pixel_rag.py — Phase 3 P3-27: pixel-native RAG, stage 1
(reference #87 StarTrail-org/PixelRAG, Apache-2.0, ADAPT).

PixelRAG's core mechanism: text-based RAG parses the page to text
chunks and loses the table — the reader can't find the answer. Render
the page to screenshot tiles, retrieve the right tile, and the reader
reads the number straight off the image. Sangam adapts the idea in
two stages; this module is stage 1, cheap first: a "read page as
screenshot" tool — render a URL page to tiles with the headless
browser Sangam already drives for containment checks, and hand the
tiles to the vision-capable chat model already configured. No new
index, no new model, no visual embedding model, no hosted index.

Seams (all real, nothing faked):

- Render: ``browser_agent.run_browser_actions`` (mode ``"automation"``,
  navigate + full-page screenshot) in a throwaway temp profile dir —
  the ``crawl_job.browser_fetcher`` precedent. The driver gains an
  opt-in ``fullPage`` flag for the screenshot action (D-P327-2).
- Read: ``llm.default_model_id`` + ``llm.stream_completion`` with
  ``image_url`` data-URL parts — the exact seam ``/image/describe``
  uses. No capability-registry pre-check (v1 has none); a missing
  model or a failed call is reported as a status, never a fabricated
  reading (D-P327-5).
- Caption: ``caption_image_node`` fills the P3-25 image-node caption
  slot (``caption_status: "awaiting_vision_model"``) from real image
  bytes via the same vision seam — and leaves the node untouched when
  no vision model exists or the call fails (D-P327-6).

Every failure mode is a status dict, never an exception for expected
failures: ``render_failed`` (browser unavailable / bad HTTP status /
access barrier / out of scope), ``no_vision_model`` (no chat model
configured — the render still happened and its tiles are returned),
``vision_failed`` (the model rejected the images or returned no
text). Callers degrade to text RAG on any non-``ok`` status.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import shutil
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

#: Tile geometry (PixelRAG's pixelshot renders the page, then tiles
#: it). 900px tiles with 100px overlap keep table rows intact across
#: a cut; 10 tiles cap a runaway page.
TILE_HEIGHT = 900
TILE_OVERLAP = 100
MAX_TILES = 10
MAX_SLICE_PIXELS = 40_000_000  # P26: header pixel cap, see slice_tiles

#: A research source whose extracted text is shorter than this is
#: "thin" — the observable signal that the page's content lives in
#: layout / JS, and the pixel path is worth attempting (D-P327-3).
THIN_TEXT_CHARS = 1000

#: Default per-run cap on pixel-read pages (D-P327-3).
DEFAULT_MAX_PIXEL_PAGES = 3

#: Caption status once a vision model has filled the P3-25 slot.
CAPTION_STATUS_CAPTIONED = "captioned"

#: Pixel-read statuses (see module docstring).
PIXEL_STATUSES = ("ok", "no_vision_model", "render_failed", "vision_failed")

_CAPTION_PROMPT = (
    "Describe this image briefly and factually in one or two sentences: "
    "what it shows (chart, table, diagram, photo, screenshot), its "
    "subject, and any legible numbers or labels that identify it. "
    "If nothing is legible or recognisable, say so — never invent detail."
)


class PixelRenderError(RuntimeError):
    """The page could not be rendered to tiles (browser unavailable,
    bad HTTP status, access barrier, out of scope, undecodable PNG)."""


class VisionFailed(RuntimeError):
    """The configured model rejected the images or returned no text."""


# ---------------------------------------------------------------------------
# Tiling (pure: geometry + Pillow slicing)
# ---------------------------------------------------------------------------

def plan_tiles(page_height: int, *, tile_height: int = TILE_HEIGHT,
               overlap: int = TILE_OVERLAP,
               max_tiles: int = MAX_TILES) -> tuple[list[dict[str, int]], bool]:
    """Tile offsets for a page of ``page_height`` px.

    Returns ``(tiles, truncated)`` where each tile is
    ``{index, y_offset, height}``. Tiles are ``tile_height`` tall
    with ``overlap`` px shared with the next tile, so a table row
    straddling a cut survives in at least one tile. A final sliver
    shorter than the overlap is merged into the previous tile instead
    of becoming its own near-empty tile. ``truncated`` is True when
    the page needs more than ``max_tiles`` tiles.
    """
    height = max(0, int(page_height or 0))
    if height == 0:
        return [], False
    step = max(1, tile_height - overlap)
    offsets = list(range(0, height, step))
    if len(offsets) > 1 and height - offsets[-1] < overlap:
        offsets.pop()
    truncated = len(offsets) > max_tiles
    offsets = offsets[:max_tiles]
    tiles = [
        {"index": i,
         "y_offset": off,
         "height": min(tile_height, height - off)}
        for i, off in enumerate(offsets)
    ]
    return tiles, truncated


def _tile_png(image: Any, y_offset: int, height: int) -> bytes:
    """Crop one tile out of a Pillow image and encode it as PNG."""
    width = image.size[0]
    tile = image.crop((0, y_offset, width, y_offset + height))
    buf = io.BytesIO()
    tile.save(buf, format="PNG")
    return buf.getvalue()


def slice_tiles(png_bytes: bytes, *, tile_height: int = TILE_HEIGHT,
                overlap: int = TILE_OVERLAP,
                max_tiles: int = MAX_TILES) -> dict[str, Any]:
    """Slice a full-page PNG into tiles.

    Returns ``{tiles, page_width, page_height, truncated}``; each tile
    carries ``{index, y_offset, width, height, sha256, png_bytes}``.
    Raises PixelRenderError on bytes Pillow cannot decode — never an
    empty tile list masquerading as a render.
    """
    if not png_bytes:
        raise PixelRenderError("Empty screenshot bytes.")
    try:
        from PIL import Image  # noqa: PLC0415 — lazy: Pillow import is heavy
    except ImportError as exc:
        raise PixelRenderError("The picture tools are not installed on this computer, so this cannot be done here.") from exc
    try:
        with Image.open(io.BytesIO(png_bytes)) as img:
            # P26-PERF/STRESS: same 40 MP declared-pixel cap as the
            # other local image paths, checked from the header
            # before load() inflates a crafted screenshot.
            if img.width * img.height > MAX_SLICE_PIXELS:
                raise PixelRenderError(  # noqa: TRY301 — refusal, re-raised below
                    f"Screenshot is too large to slice "
                    f"({img.width}x{img.height}; at most "
                    f"{MAX_SLICE_PIXELS // 1_000_000} megapixels).")
            img.load()
            width, height = img.size
            rgb = img.convert("RGB")
            tiles_plan, truncated = plan_tiles(
                height, tile_height=tile_height, overlap=overlap,
                max_tiles=max_tiles)
            tiles: list[dict[str, Any]] = []
            for tile in tiles_plan:
                data = _tile_png(rgb, tile["y_offset"], tile["height"])
                tiles.append({
                    "index": tile["index"],
                    "y_offset": tile["y_offset"],
                    "width": width,
                    "height": tile["height"],
                    "sha256": hashlib.sha256(data).hexdigest(),
                    "png_bytes": data,
                })
    except PixelRenderError:
        raise
    except Exception as exc:  # noqa: BLE001 — undecodable bytes are a render failure
        raise PixelRenderError(f"Not a readable screenshot: {exc}") from exc
    return {"tiles": tiles, "page_width": width, "page_height": height,
            "truncated": truncated}


def _encode_tiles(tiles: list[dict[str, Any]]) -> list[str]:
    """Base64 for every tile, in order (sync; callers hop threads
    for large sets — FIX30-C)."""
    return [base64.b64encode(t["png_bytes"]).decode() for t in tiles]


def tiles_for_response(tiles: list[dict[str, Any]],
                       encoded: list[str] | None = None,
                       ) -> list[dict[str, Any]]:
    """The tile shape an HTTP response carries: metadata + base64 PNG,
    no raw bytes. ``encoded`` reuses a prior encode (the vision
    message and the response carried the same tiles encoded twice
    on the event loop)."""
    if encoded is None:
        encoded = _encode_tiles(tiles)
    return [{
        "index": t["index"],
        "y_offset": t["y_offset"],
        "width": t["width"],
        "height": t["height"],
        "sha256": t["sha256"],
        "image_b64": encoded[i],
    } for i, t in enumerate(tiles)]


# ---------------------------------------------------------------------------
# Render (browser seam)
# ---------------------------------------------------------------------------

def _scope_pattern(url: str, host: str) -> str:
    """The single-host allowlist pattern for this URL: bare host on a
    default port, ``host:port`` when the port is pinned (SG-0652)."""
    parsed = urlparse(url)
    default_port = 443 if parsed.scheme == "https" else 80
    if parsed.port is not None and parsed.port != default_port:
        return f"{host}:{parsed.port}"
    return host


async def render_page_tiles(
        url: str, *, driver_runner=None,
        profile_dir: str | Path | None = None) -> dict[str, Any]:
    """Render ``url`` to screenshot tiles via the headless browser.

    The URL is resolved ONCE with ``ingest_url.resolve_url``
    (public-only: loopback/private hosts are rejected — research URLs
    come from search results, i.e. untrusted input) and the browser
    is pinned to a validated address (Q3 SSRF: Chromium never
    re-resolves the main host, so DNS rebinding cannot move it;
    the driver's fetch-time guard aborts private-address requests
    from redirects/subresources). The driver runs navigate +
    full-page screenshot in a throwaway temp profile dir (deleted
    afterwards), scoped to exactly this URL's host, so a redirect
    off-host stops the run (SG-0659). Residual: a non-pinned
    subresource host is DNS-checked by the driver and resolved
    again by Chromium — a narrow rebinding window remains there,
    stated in browser_driver.mjs, not hidden.

    Returns the ``slice_tiles`` dict. Raises PixelRenderError on any
    render failure and IngestUrlError (a ValueError) on a rejected URL.
    """
    from .browser_agent import BrowserActionError, BrowserDriverUnavailable, run_browser_actions  # noqa: PLC0415 — lazy: browser import is heavy
    from .ingest_url import resolve_url_async  # noqa: PLC0415 — same

    target = await resolve_url_async(url)
    host = target.host
    # Pin to a validated address, preferring IPv4 (Chromium's
    # host-resolver-rules MAP is happiest with it).
    pinned_ip = next(
        (a for a in target.addresses if ":" not in a),
        target.addresses[0])
    pattern = _scope_pattern(url, host)
    own_dir = profile_dir is None
    profile = Path(profile_dir or tempfile.mkdtemp(prefix="sangam-pixel-"))
    try:
        result = await asyncio.to_thread(
            run_browser_actions,
            "automation",
            [{"action": "navigate", "url": url},
             {"action": "screenshot", "name": "page", "fullPage": True}],
            profile,
            driver_runner=driver_runner,
            patterns=[pattern],
            pinned_hosts={host: pinned_ip},
            block_private_requests=True,
        )
        # Everything below reads the screenshot file, so it must run
        # BEFORE the finally deletes the throwaway profile dir.
        if result.out_of_scope:
            raise PixelRenderError(
                f"Page navigated out of scope "
                f"({result.out_of_scope_urls or [url]}).")
        if result.barrier:
            kind = (result.barrier or {}).get("kind") or "access barrier"
            raise PixelRenderError(f"Page shows an access barrier ({kind}).")
        navigate = next((r for r in result.results
                         if isinstance(r, dict) and r.get("action") == "navigate"), None)
        status = (navigate or {}).get("status")
        if isinstance(status, int) and status >= 400:
            raise PixelRenderError(f"Page returned HTTP {status}.")
        if not result.screenshot_paths:
            raise PixelRenderError("Browser returned no screenshot.")
        shot = Path(result.screenshot_paths[0])
        # FIX14-SPEED: reading the full-page PNG and Pillow-slicing
        # it (measured ~1.65 s for 1600x8000) ran on the event loop,
        # stalling every chat stream; the throwaway-profile rmtree
        # (a whole Chromium profile) did too. All three off-loop.
        def _read_and_slice() -> dict[str, Any]:
            try:
                png_bytes = shot.read_bytes()
            except OSError as exc:
                raise PixelRenderError(
                    f"Screenshot file unreadable: {exc}") from exc
            return slice_tiles(png_bytes)

        return await asyncio.to_thread(_read_and_slice)
    except (BrowserActionError, BrowserDriverUnavailable) as exc:
        raise PixelRenderError(str(exc)) from exc
    finally:
        if own_dir:
            await asyncio.to_thread(
                shutil.rmtree, profile, ignore_errors=True)


# ---------------------------------------------------------------------------
# Read (vision seam)
# ---------------------------------------------------------------------------

def tile_read_prompt(question: str, tile_index: int,
                     tile_count: int) -> str:
    """The reader prompt for one tile set: quote what is shown, say
    "not visible" when it is not — never guess or recall (D-P327-10)."""
    return (
        f"You are reading screenshots of a web page (tile {tile_index + 1} "
        f"of {tile_count}) to answer a research question.\n"
        f"Question: {question}\n"
        "Report ONLY what is visibly shown in these screenshot tiles "
        "that answers the question. Quote numbers, labels and table "
        "values exactly as shown. If a tile contains nothing relevant, "
        "say so briefly. If the answer is not visible in the tiles, say "
        "'not visible in the screenshot' — never guess, recall from "
        "elsewhere, or fill in a plausible value."
    )


def _mime_for(image_bytes: bytes) -> str:
    """Data-URL mime from magic bytes (PNG/JPEG sniffed, else PNG)."""
    if image_bytes[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if image_bytes[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    return "image/png"


def vision_messages(tiles: list[dict[str, Any]], question: str,
                    encoded: list[str] | None = None) -> list[dict]:
    """One user message: the read prompt + every tile as an image_url
    part, so a single model call reads the whole page."""
    if encoded is None:
        encoded = _encode_tiles(tiles)
    parts: list[dict] = [{
        "type": "text",
        "text": tile_read_prompt(question, 0, max(1, len(tiles))),
    }]
    for tile, b64 in zip(tiles, encoded, strict=True):
        mime = _mime_for(tile["png_bytes"])
        parts.append({"type": "image_url",
                      "image_url": {"url": f"data:{mime};base64,{b64}"}})
    return [{"role": "user", "content": parts}]


async def vision_reader(db: Any, user_id: str | None):
    """Resolve the configured vision-capable chat model.

    Returns ``(model_id, vision_fn)`` where ``vision_fn(messages)``
    streams the model and returns its text, raising VisionFailed on
    a provider error or an empty reply. Returns ``(None, None)``
    when no chat model is configured — the caller reports
    ``no_vision_model`` and never calls a model that does not exist.
    This is the same seam ``/image/describe`` uses
    (``llm.default_model_id`` + ``llm.stream_completion``).
    """
    from . import llm  # noqa: PLC0415 — lazy: provider import is heavy

    model_id = await llm.default_model_id(db, user_id=user_id)
    if not model_id:
        return None, None

    async def vision_fn(messages: list[dict]) -> str:
        parts: list[str] = []
        try:
            async for chunk in llm.stream_completion(
                    model_id, messages, db, user_id=user_id):
                text = chunk if isinstance(chunk, str) else (
                    getattr(chunk, "text", "") or "")
                if text:
                    parts.append(text)
        except Exception as exc:  # noqa: BLE001 — provider failure is a status
            raise VisionFailed(
                f"Vision model call failed: {exc}") from exc
        text = "".join(parts).strip()
        if not text:
            raise VisionFailed("Vision model returned no text for the tiles.")
        return text

    return model_id, vision_fn


async def pixel_read_page(  # noqa: PLR0913 — keyword-only seams: db/user_id for production vs injected vision_fn/model_id/render_fn for tests; splitting would scatter the status contract
        url: str, question: str, *, db: Any = None,
        user_id: str | None = None, vision_fn=None,
        model_id: str | None = None, render_fn=None) -> dict[str, Any]:
    """Render one page to tiles and read the tiles with the vision
    model. Never raises for expected failures — the status dict is
    the contract (see module docstring):

    - ``ok``: ``vision_text`` holds the model's reading of the tiles.
    - ``no_vision_model``: no chat model is configured; the tiles are
      still returned (the render is real and verifiable), ``vision_text``
      is None. The render is paid even without a reader — the endpoint's
      contract is "render the page; read it if a reader exists" — and
      the research path only attempts thin pages, capped per run.
    - ``render_failed`` / ``vision_failed``: ``error`` names the cause,
      ``vision_text`` is None; callers fall back to text RAG.

    ``vision_fn`` / ``model_id`` / ``render_fn`` are injectable seams
    for tests; production passes ``db``/``user_id`` and the defaults
    resolve the model and the browser render.

    An ``IngestUrlError`` (rejected URL: non-http(s) scheme, credentials,
    unresolvable or private/loopback host) is re-raised, not converted
    to a status — a rejected URL is a client error, not a render failure.
    """
    from .ingest_url import IngestUrlError  # noqa: PLC0415 — lazy, see above

    render = render_fn or render_page_tiles
    try:
        sliced = await render(url)
    except IngestUrlError:
        raise
    except Exception as exc:  # noqa: BLE001 — any render failure is a status
        return {"status": "render_failed", "url": url, "tiles": [],
                "tile_count": 0, "truncated": False, "page_width": None,
                "page_height": None, "vision_model": None,
                "vision_text": None, "error": str(exc)}
    tiles = sliced.get("tiles") or []
    # FIX30-C: encode the tile set once, off the loop when large —
    # the vision message and the response each base64-encoded every
    # tile inline before (8 x 1 MB measured ~28-60 ms of loop time).
    if sum(len(t.get("png_bytes") or b"") for t in tiles) > 262_144:
        encoded = await asyncio.to_thread(_encode_tiles, tiles)
    else:
        encoded = _encode_tiles(tiles)
    if vision_fn is None and db is not None:
        model_id, vision_fn = await vision_reader(db, user_id)
    if vision_fn is None:
        return {"status": "no_vision_model", "url": url,
                "tiles": tiles_for_response(tiles, encoded),
                "tile_count": len(tiles),
                "truncated": bool(sliced.get("truncated")),
                "page_width": sliced.get("page_width"),
                "page_height": sliced.get("page_height"),
                "vision_model": model_id,
                "vision_text": None,
                "error": "No chat model is configured for screenshot reading."}
    try:
        vision_text = await vision_fn(vision_messages(tiles, question, encoded))
    except Exception as exc:  # noqa: BLE001 — any vision failure is a status
        return {"status": "vision_failed", "url": url,
                "tiles": tiles_for_response(tiles, encoded),
                "tile_count": len(tiles),
                "truncated": bool(sliced.get("truncated")),
                "page_width": sliced.get("page_width"),
                "page_height": sliced.get("page_height"),
                "vision_model": model_id,
                "vision_text": None, "error": str(exc)}
    vision_text = (vision_text or "").strip()
    if not vision_text:
        return {"status": "vision_failed", "url": url,
                "tiles": tiles_for_response(tiles, encoded),
                "tile_count": len(tiles),
                "truncated": bool(sliced.get("truncated")),
                "page_width": sliced.get("page_width"),
                "page_height": sliced.get("page_height"),
                "vision_model": model_id,
                "vision_text": None,
                "error": "Vision model returned no text for the tiles."}
    return {"status": "ok", "url": url,
            "tiles": tiles_for_response(tiles, encoded),
            "tile_count": len(tiles),
            "truncated": bool(sliced.get("truncated")),
            "page_width": sliced.get("page_width"),
            "page_height": sliced.get("page_height"),
            "vision_model": model_id,
            "vision_text": vision_text,
            "error": None}


def pixel_metadata(result: dict[str, Any]) -> dict[str, Any]:
    """The pixel record stored on a research source: metadata only —
    tile bytes never land in the DB (D-P327-8)."""
    return {
        "attempted": True,
        "status": result.get("status"),
        "tiles": int(result.get("tile_count") or 0),
        "truncated": bool(result.get("truncated")),
        "vision_model": result.get("vision_model"),
        "error": result.get("error"),
    }


# ---------------------------------------------------------------------------
# Caption (P3-25 slot fill)
# ---------------------------------------------------------------------------

async def caption_image_node(node: dict[str, Any], image_bytes: bytes, *,
                             vision_fn=None, model_id: str | None = None,
                             prompt: str | None = None) -> dict[str, Any]:
    """Fill the P3-25 image-node caption slot from real image bytes.

    Returns a NEW node with ``caption`` + ``caption_status:
    "captioned"`` on success. When no vision function is given, the
    bytes are empty, the call fails, or the model returns no caption,
    the node is returned UNCHANGED — still
    ``awaiting_vision_model``, never a fabricated caption (D-P327-6).
    """
    if not image_bytes or vision_fn is None:
        return dict(node)
    mime = _mime_for(image_bytes)
    if len(image_bytes) > 262_144:
        b64 = await asyncio.to_thread(
            lambda: base64.b64encode(image_bytes).decode())
    else:
        b64 = base64.b64encode(image_bytes).decode()
    messages = [{"role": "user", "content": [
        {"type": "text", "text": prompt or _CAPTION_PROMPT},
        {"type": "image_url",
         "image_url": {"url": f"data:{mime};base64,{b64}"}},
    ]}]
    try:
        caption = await vision_fn(messages)
    except Exception:  # noqa: BLE001 — a failed caption is "still awaiting"
        return dict(node)
    caption = (caption or "").strip()
    if not caption:
        return dict(node)
    out = dict(node)
    out["caption"] = caption
    out["caption_status"] = CAPTION_STATUS_CAPTIONED
    if model_id:
        out["caption_model"] = model_id
    return out
