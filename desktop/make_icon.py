"""Regenerate desktop/Sangam.ico from the current Sangam mark.

Why this exists: the old .ico was the raw logo (a thin near-black
mark occupying ~56% of a transparent canvas) downscaled whole.
At Windows taskbar sizes (16/24/32) that is a small black blur —
1 fully-opaque pixel at 16px — and on a dark taskbar it vanishes.

This renders every ICO size individually from the *cropped* mark
in ``mainfiles/frontend/assets/icon-512.png`` (the high-res current
logo; cropping here means the icon is correct whether or not
``logo.png`` itself is pre-cropped):

- a chalk-paper tile (the splash/app background) with a warm edge,
  so the dark mark reads on light AND dark taskbars;
- the glyph fills most of the tile at small sizes, with breathing
  room returning at large sizes;
- small sizes get a slight stroke dilation + alpha gamma so thin
  strokes stay solid instead of dissolving into grey — measured
  against no-dilation (grey, faint) and heavy dilation (blob,
  detail filled in) variants; these values keep the inner detail
  at 24/32px while 16px stays a readable silhouette.

Dev-only (Pillow): ``python desktop/make_icon.py`` from repo root.
The generated Sangam.ico is checked in; the build never runs this.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "mainfiles" / "frontend" / "assets" / "icon-512.png"
TARGET = ROOT / "desktop" / "Sangam.ico"
MASKABLE = (ROOT / "mainfiles" / "frontend" / "assets"
            / "icon-maskable-512.png")

TILE = (243, 237, 224, 255)  # chalk paper, splash --bg-base
EDGE = (214, 198, 168, 255)  # warm hairline so the tile reads on light
INK = (18, 16, 12)  # the mark's own near-black

# size -> (glyph fill fraction, stroke dilation px, alpha gamma)
SIZES = {
    16: (0.86, 0.15, 0.65),
    24: (0.84, 0.12, 0.70),
    32: (0.82, 0.10, 0.75),
    48: (0.78, 0.06, 0.85),
    64: (0.76, 0.0, 0.90),
    128: (0.72, 0.0, 1.0),
    256: (0.70, 0.0, 1.0),
}


def cropped_mark() -> Image.Image:
    """The current mark with its transparent padding removed."""
    src = Image.open(SOURCE).convert("RGBA")
    mark = src.crop(src.getchannel("A").getbbox())
    solid = Image.new("RGBA", mark.size, (*INK, 0))
    solid.putalpha(mark.getchannel("A"))
    return solid


def render(size: int, mark: Image.Image) -> Image.Image:
    fill, dilate_px, gamma = SIZES[size]
    ss = 8  # supersample for clean tile corners
    big = size * ss
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle(
        [0, 0, big - 1, big - 1],
        radius=int(big * 0.20),
        fill=TILE,
        outline=EDGE,
        width=max(ss, int(big * 0.015)),
    )
    mw, mh = mark.size
    scale = min(big * fill / mw, big * fill / mh)
    tw, th = int(mw * scale), int(mh * scale)
    glyph = mark.resize((tw, th), Image.LANCZOS)
    if dilate_px > 0:
        radius = max(3, int(ss * dilate_px * 2)) | 1
        glyph.putalpha(glyph.getchannel("A").filter(ImageFilter.MaxFilter(radius)))
    if gamma != 1.0:
        glyph.putalpha(
            glyph.getchannel("A").point(lambda v: int(255 * (v / 255) ** gamma))
        )
    img.alpha_composite(glyph, ((big - tw) // 2, (big - th) // 2))
    return img.resize((size, size), Image.LANCZOS)


def render_maskable(mark: Image.Image) -> Image.Image:
    """P51B7-E: the PWA maskable icon was the dark mark on a
    near-black tile (18,19,21) — invisible at launcher sizes,
    the taskbar fault in another file. Full-bleed chalk tile
    (maskable icons are cropped by the launcher, so no rounded
    corners), glyph inside the centre safe zone."""
    size = 512
    img = Image.new("RGBA", (size, size), TILE)
    mw, mh = mark.size
    scale = min(size * 0.62 / mw, size * 0.62 / mh)
    tw, th = int(mw * scale), int(mh * scale)
    glyph = mark.resize((tw, th), Image.LANCZOS)
    img.alpha_composite(glyph, ((size - tw) // 2, (size - th) // 2))
    return img


def main() -> int:
    mark = cropped_mark()
    render_maskable(mark).save(MASKABLE, format="PNG")
    print(f"Wrote {MASKABLE} ({MASKABLE.stat().st_size} bytes)")
    images = {size: render(size, mark) for size in SIZES}
    images[256].save(
        TARGET,
        format="ICO",
        sizes=[(s, s) for s in SIZES],
        append_images=[images[s] for s in SIZES if s != 256],
    )
    print(f"Wrote {TARGET} ({TARGET.stat().st_size} bytes, sizes {sorted(SIZES)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
