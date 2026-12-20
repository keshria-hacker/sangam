"""Regenerate Sangam's icons from the current Sangam mark.

Why this exists: the old .ico was the raw logo (a thin near-black
mark occupying ~56% of a transparent canvas) downscaled whole.
At Windows taskbar sizes (16/24/32) that is a small black blur —
1 fully-opaque pixel at 16px — and on a dark taskbar it vanishes.
Batch 6 fixed the obvious sizes; batch 7 (owner still reporting a
small/black/blurry taskbar icon) found the remaining causes:

- **Missing DPI sizes.** Windows asks for 20/30/36/40px at
  125/150/175/200% display scaling (and 60/72/80/96/120/144/192 in
  Explorer views). With only 16/24/32/48/64/128/256 in the file,
  every scaled laptop resamples a neighbour size — the blur the
  owner sees. The full ladder below means Windows almost always
  gets an exact-size, hand-tuned entry instead of scaling one.
- **Grey fringe.** A plain LANCZOS downscale of thin strokes is
  mostly mid-grey pixels (16px: 34 solid-dark vs 63 grey-fringe).
  A larger glyph fill, stronger alpha gamma and a measured
  unsharp pass at small sizes move pixels from fringe to solid
  ink without the blob that heavier stroke dilation caused when
  variants were rendered and inspected (dilation 0.25+ merged the
  left rays into one mass at 16/24px; unsharp keeps them apart).
- **Black-on-black install icons.** ``icon-maskable-512.png`` was
  a near-black mark on a near-black tile (max luminance ~25), and
  ``icon-192.png`` (the Apple touch icon) was a near-black mark on
  transparency, which iOS fills black. Both are now the same
  chalk tile as the taskbar icon. ``icon-512.png`` itself is NOT
  regenerated: it is the desktop title-bar/splash source, where
  the theme filter (``brightness(0)``) would turn a baked tile
  solid black.

Every size is rendered individually from the *cropped* mark in
``mainfiles/frontend/assets/icon-512.png`` (the high-res current
logo; cropping here means the icon is correct whether or not
``logo.png`` itself is pre-cropped): a chalk-paper tile (the
splash/app background) with a warm edge, so the dark mark reads
on light AND dark taskbars; the glyph fills most of the tile at
small sizes, with breathing room returning at large sizes.

Dev-only (Pillow): ``python desktop/make_icon.py`` from repo root.
The generated files are checked in; the build never runs this.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "mainfiles" / "frontend" / "assets"
SOURCE = ASSETS / "icon-512.png"
TARGET = ROOT / "desktop" / "Sangam.ico"
MASKABLE = ASSETS / "icon-maskable-512.png"
TOUCH = ASSETS / "icon-192.png"

TILE = (243, 237, 224, 255)  # chalk paper, splash --bg-base
EDGE = (214, 198, 168, 255)  # warm hairline so the tile reads on light
INK = (18, 16, 12)  # the mark's own near-black

# size -> (glyph fill fraction, stroke dilation px, alpha gamma,
#          unsharp percent). The ladder covers Windows taskbar /
# title-bar / Alt-Tab at 100-200% scaling (16/20/24/30/32/36/40/48)
# and Explorer icon views up to the 256px jumbo entry, so the OS
# picks an exact entry instead of resampling a neighbour (blur).
SIZES = {
    16: (0.92, 0.15, 0.55, 70),
    20: (0.92, 0.14, 0.58, 65),
    24: (0.91, 0.12, 0.60, 60),
    30: (0.90, 0.11, 0.65, 55),
    32: (0.90, 0.10, 0.68, 55),
    36: (0.89, 0.09, 0.72, 50),
    40: (0.88, 0.08, 0.75, 45),
    48: (0.86, 0.06, 0.82, 40),
    60: (0.84, 0.04, 0.88, 30),
    64: (0.83, 0.03, 0.90, 30),
    72: (0.82, 0.0, 0.92, 25),
    80: (0.81, 0.0, 0.94, 20),
    96: (0.80, 0.0, 0.96, 15),
    120: (0.78, 0.0, 1.0, 10),
    128: (0.77, 0.0, 1.0, 10),
    144: (0.76, 0.0, 1.0, 0),
    192: (0.74, 0.0, 1.0, 0),
    256: (0.72, 0.0, 1.0, 0),
}


def cropped_mark() -> Image.Image:
    """The current mark with its transparent padding removed."""
    src = Image.open(SOURCE).convert("RGBA")
    mark = src.crop(src.getchannel("A").getbbox())
    solid = Image.new("RGBA", mark.size, (*INK, 0))
    solid.putalpha(mark.getchannel("A"))
    return solid


def _glyph(mark, box, style, ss):
    fill, dilate_px, gamma = style
    mw, mh = mark.size
    scale = min(box * fill / mw, box * fill / mh)
    tw, th = int(mw * scale), int(mh * scale)
    glyph = mark.resize((tw, th), Image.LANCZOS)
    if dilate_px > 0:
        radius = max(3, int(ss * dilate_px * 2)) | 1
        glyph.putalpha(glyph.getchannel("A").filter(ImageFilter.MaxFilter(radius)))
    if gamma != 1.0:
        glyph.putalpha(
            glyph.getchannel("A").point(lambda v: int(255 * (v / 255) ** gamma))
        )
    return glyph


def render(size: int, mark: Image.Image) -> Image.Image:
    """One taskbar/Explorer icon entry: rounded chalk tile + mark."""
    fill, dilate_px, gamma, unsharp = SIZES[size]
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
    glyph = _glyph(mark, big, (fill, dilate_px, gamma), ss)
    img.alpha_composite(glyph, ((big - glyph.width) // 2, (big - glyph.height) // 2))
    out = img.resize((size, size), Image.LANCZOS)
    if unsharp:
        # Thin strokes downscale to grey fringe; a measured unsharp
        # pass returns them to solid ink without merging
        # neighbouring rays the way heavier dilation did.
        out = out.filter(
            ImageFilter.UnsharpMask(radius=1, percent=unsharp, threshold=0)
        )
    return out


def render_full_bleed(size: int, mark: Image.Image, fill: float) -> Image.Image:
    """Opaque square chalk tile for install icons.

    Maskable (Android) and Apple touch icons are masked/rounded by
    the OS, so the tile must bleed to every edge with no
    transparency (iOS fills transparency black — the old
    black-on-black home-screen icon). ``fill`` keeps the glyph
    inside the maskable safe zone (centre 80% circle) for the
    512px maskable; the 192px touch icon can fill more because
    iOS only rounds the corners.
    """
    ss = 4
    big = size * ss
    img = Image.new("RGBA", (big, big), TILE)
    glyph = _glyph(mark, big, (fill, 0.0, 1.0), ss)
    img.alpha_composite(glyph, ((big - glyph.width) // 2, (big - glyph.height) // 2))
    return img.resize((size, size), Image.LANCZOS).convert("RGB")


def main() -> int:
    mark = cropped_mark()
    images = {size: render(size, mark) for size in SIZES}
    images[256].save(
        TARGET,
        format="ICO",
        sizes=[(s, s) for s in SIZES],
        append_images=[images[s] for s in SIZES if s != 256],
    )
    print(f"Wrote {TARGET} ({TARGET.stat().st_size} bytes, sizes {sorted(SIZES)})")
    # Glyph height 60% of canvas: its corners stay inside the
    # maskable safe-zone circle (radius 40% of canvas).
    render_full_bleed(512, mark, 0.60).save(MASKABLE, format="PNG")
    print(f"Wrote {MASKABLE} ({MASKABLE.stat().st_size} bytes)")
    render_full_bleed(192, mark, 0.78).save(TOUCH, format="PNG")
    print(f"Wrote {TOUCH} ({TOUCH.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
