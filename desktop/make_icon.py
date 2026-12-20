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

Batch 8 (owner still reporting the taskbar icon) found the delivery
fault the ladder alone could not fix: pywebview hands the .ico to
``System.Drawing.Icon(path)``, whose constructor returns *the
smallest image in the file* (16px), and the taskbar upscales that
one bitmap — a small blur no matter how good the larger entries
are. ``desktop/shell.py`` now loads exact-DPI small/big icons with
LoadImage + WM_SETICON. This generator also stops writing every
entry as PNG: Microsoft's guidance is PNG only for the 256px entry,
classic 32-bit BMP/DIB for the rest, and .NET Framework's
System.Drawing mishandles PNG frames in icons (ToBitmap throws /
legacy defaults) while every loader reads DIB entries. Entries
below 256 are DIB now; 256 stays PNG.

Owner pick (2026-12-20): the 1st/current detailed logo, with the
inner logo enlarged to fill more of the tile (less padding) at
every taskbar size. Batch 9 measured that enlargement (dark-ink
bounding box 14x15 of 16px, 40x44 of 48px — one pixel of margin,
further growth would clip the rays against the tile edge) and
found the ladder still missing standard Windows scaling sizes:
175% asks for 28 (small) / 42 (taskbar) / 56 (big), 225% for a
54px taskbar icon, 350% for 56/84/112 — every one resampled a
neighbour (blur) until now. Those exact entries are in the
ladder below, same enlarged fill, same detailed mark. Batch 10
closed the last standard step batch 9 left honest: 500% scaling
asks for an 80px small / 120px taskbar / 160px big icon, and 160
was missing, so the big icon resampled the 144px entry. Every
standard step 100-500% now has exact small/taskbar/big entries.
Every size
is rendered individually from the *cropped* mark in
``mainfiles/frontend/assets/icon-512.png`` (the high-res current
logo; cropping here means the icon is correct whether or not
``logo.png`` itself is pre-cropped): a chalk-paper tile (the
splash/app background) with a warm edge, so the dark mark reads
on light AND dark taskbars; the glyph fills most of the tile at
small sizes, with breathing room returning at large sizes.

Batch 13 (owner decision repeated: 1st/current detailed logo,
inner logo bigger): every ICO fill grows (+0.02 at 16-32px, +0.04
at 36-256px) and small sizes get stronger alpha gamma (-0.07) and
unsharp (+30) so the extra size lands as solid ink, not fringe —
measured in docs/planning/phase51/P51B13-C.md (16px solid ink
67 -> 79px, 24px 140 -> 162px, 48px 420 -> 476px, rays still
separate, solid ink touches the canvas edge by 1-4px at 16-36px
where the mark now fills the tile as asked). The same decision
found the last small/black surface: the manifest "any" 512 icon
was the transparent ``icon-512.png`` itself (mark ~57% of canvas,
1 solid pixel at 16px, vanishes on a dark PWA taskbar), because
that file must stay transparent for the title-bar filter. It now
points at ``icon-512-tile.png`` (chalk tile, glyph fill 0.90),
generated here; the Apple touch fill grows 0.86 -> 0.92 and
``logo.png``/``logo-dark.png`` are regenerated here at fill 0.96
(was ~0.92) so sidebar/mobile/welcome/favicon grow too. The
maskable fill stays 0.60: the Android safe-zone circle, not
padding taste, sets it.

Dev-only (Pillow): ``python desktop/make_icon.py`` from repo root.
The generated files are checked in; the build never runs this.
"""

from __future__ import annotations

import io
import struct
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "mainfiles" / "frontend" / "assets"
SOURCE = ASSETS / "icon-512.png"
TARGET = ROOT / "desktop" / "Sangam.ico"
MASKABLE = ASSETS / "icon-maskable-512.png"
TOUCH = ASSETS / "icon-192.png"
ANY512 = ASSETS / "icon-512-tile.png"
LOGO = ASSETS / "logo.png"
LOGO_DARK = ASSETS / "logo-dark.png"

TILE = (243, 237, 224, 255)  # chalk paper, splash --bg-base
EDGE = (214, 198, 168, 255)  # warm hairline so the tile reads on light
INK = (18, 16, 12)  # the mark's own near-black

# size -> (glyph fill fraction, stroke dilation px, alpha gamma,
#          unsharp percent). The ladder covers Windows taskbar /
# title-bar / Alt-Tab at every standard scaling step (100% to
# 500%: small 16-80, taskbar 24-120, big 32-160) and Explorer icon
# views up to the 256px jumbo entry, so the OS picks an exact
# entry instead of resampling a neighbour (blur).
SIZES = {
    16: (0.97, 0.15, 0.48, 100),
    20: (0.99, 0.14, 0.51, 95),
    24: (0.99, 0.12, 0.53, 90),
    28: (0.99, 0.115, 0.55, 88),
    30: (0.99, 0.11, 0.58, 85),
    32: (0.98, 0.10, 0.61, 85),
    36: (1.00, 0.09, 0.65, 80),
    40: (0.99, 0.08, 0.68, 75),
    42: (0.99, 0.075, 0.70, 73),
    48: (0.98, 0.06, 0.75, 70),
    54: (0.97, 0.05, 0.84, 36),
    56: (0.97, 0.045, 0.85, 34),
    60: (0.96, 0.04, 0.88, 30),
    64: (0.96, 0.03, 0.90, 30),
    72: (0.94, 0.0, 0.92, 25),
    80: (0.94, 0.0, 0.94, 20),
    84: (0.93, 0.0, 0.95, 18),
    96: (0.92, 0.0, 0.96, 15),
    108: (0.91, 0.0, 0.98, 12),
    112: (0.91, 0.0, 0.98, 12),
    120: (0.90, 0.0, 1.0, 10),
    128: (0.90, 0.0, 1.0, 10),
    144: (0.88, 0.0, 1.0, 0),
    160: (0.87, 0.0, 1.0, 0),
    192: (0.86, 0.0, 1.0, 0),
    256: (0.84, 0.0, 1.0, 0),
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


def render_logo(mark: Image.Image, rgb) -> Image.Image:
    """In-app mark on transparency (logo.png / logo-dark.png).

    Fill 0.96 of the 256px canvas (batch 13 owner decision: inner
    logo bigger; was ~0.92). The theme filter recolours logo.png
    in-app; logo-dark.png is the white twin for dark browser
    chrome favicons, where no filter runs.
    """
    ss = 4
    big = 256 * ss
    img = Image.new("RGBA", (big, big), (*rgb, 0))
    glyph = _glyph(mark, big, (0.96, 0.0, 1.0), ss)
    if rgb != INK:
        white = Image.new("RGBA", glyph.size, (*rgb, 0))
        white.putalpha(glyph.getchannel("A"))
        glyph = white
    img.alpha_composite(glyph, ((big - glyph.width) // 2,
                                (big - glyph.height) // 2))
    return img.resize((256, 256), Image.LANCZOS)


def _dib_entry(img: Image.Image) -> bytes:
    """One classic ICO entry: BITMAPINFOHEADER + BGRA XOR mask +
    1bpp AND mask, both bottom-up. Alpha lives in the XOR mask's
    fourth byte (32bpp icons); the AND mask marks fully
    transparent pixels for loaders that ignore alpha."""
    size = img.width
    rgba = img.convert("RGBA")
    xor = bytearray()
    for y in range(size - 1, -1, -1):
        for x in range(size):
            r, g, b, a = rgba.getpixel((x, y))
            xor += bytes((b, g, r, a))
    row_bytes = ((size + 31) // 32) * 4  # AND rows pad to 32 bits
    and_mask = bytearray()
    for y in range(size - 1, -1, -1):
        row = bytearray(row_bytes)
        for x in range(size):
            if rgba.getpixel((x, y))[3] < 128:
                row[x // 8] |= 0x80 >> (x % 8)
        and_mask += row
    header = struct.pack(
        "<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0,
        len(xor) + len(and_mask), 0, 0, 0, 0,
    )
    return header + bytes(xor) + bytes(and_mask)


def write_ico(path: Path, images: dict[int, Image.Image]) -> None:
    """Write the .ico: DIB entries below 256px, PNG at 256px
    (Microsoft's icon guidance; PNG frames at small sizes are the
    ones .NET Framework's System.Drawing mishandles)."""
    sizes = sorted(images)
    payloads = []
    for size in sizes:
        if size >= 256:
            buf = io.BytesIO()
            images[size].save(buf, format="PNG")
            payloads.append(buf.getvalue())
        else:
            payloads.append(_dib_entry(images[size]))
    offset = 6 + 16 * len(sizes)
    out = bytearray(struct.pack("<HHH", 0, 1, len(sizes)))
    for size, payload in zip(sizes, payloads, strict=True):
        out += struct.pack(
            "<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32,
            len(payload), offset,
        )
        offset += len(payload)
    for payload in payloads:
        out += payload
    path.write_bytes(bytes(out))


def main() -> int:
    mark = cropped_mark()
    images = {size: render(size, mark) for size in SIZES}
    write_ico(TARGET, images)
    print(f"Wrote {TARGET} ({TARGET.stat().st_size} bytes, sizes {sorted(SIZES)})")
    # Glyph height 60% of canvas: its corners stay inside the
    # maskable safe-zone circle (radius 40% of canvas).
    render_full_bleed(512, mark, 0.60).save(MASKABLE, format="PNG")
    print(f"Wrote {MASKABLE} ({MASKABLE.stat().st_size} bytes)")
    render_full_bleed(192, mark, 0.92).save(TOUCH, format="PNG")
    print(f"Wrote {TOUCH} ({TOUCH.stat().st_size} bytes)")
    # Manifest "any" 512 (installed PWA taskbar): chalk tile with
    # the enlarged mark. icon-512.png itself stays transparent —
    # the desktop title-bar/splash filter would blacken a tile.
    render_full_bleed(512, mark, 0.90).save(ANY512, format="PNG")
    print(f"Wrote {ANY512} ({ANY512.stat().st_size} bytes)")
    render_logo(mark, INK).save(LOGO, format="PNG")
    print(f"Wrote {LOGO} ({LOGO.stat().st_size} bytes)")
    render_logo(mark, (255, 255, 255)).save(LOGO_DARK, format="PNG")
    print(f"Wrote {LOGO_DARK} ({LOGO_DARK.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
