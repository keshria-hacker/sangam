"""P51B13-C: owner logo decision — 1st/current detailed mark, inner
logo enlarged on every tile/canvas, measured in solid pixels.

Before (HEAD 3b83c2ff): ICO solid ink 67px@16 / 140@24 / 420@48;
the manifest "any" 512 icon was the transparent icon-512.png
(mark ~57% of canvas, 1 solid px downscaled to 16, black on a
dark PWA taskbar); Apple touch glyph fill 0.86; logo.png fill
~0.92. After: fills +0.02 (16-32px) / +0.04 (36-256px) with
stronger gamma/unsharp at small sizes, a chalk-tile
icon-512-tile.png for the manifest, touch fill 0.92, logo fill
0.96. icon-512.png stays transparent (title-bar filter source)
and the maskable stays at the 0.60 safe-zone fill.
"""
import json
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "mainfiles" / "frontend" / "assets"
GEN = (ROOT / "desktop" / "make_icon.py").read_text(encoding="utf-8")


def _pillow(code):
    return subprocess.run([sys.executable, "-c", code],
                          capture_output=True, text=True, timeout=120, check=False)


def test_ico_inner_logo_enlarged_solid_ink_floors():
    # Floors are the measured after-counts with headroom; the
    # before-counts (67/140/227/420) would fail every one.
    floors = {16: 75, 20: 112, 24: 155, 32: 238, 40: 345, 48: 470}
    code = (
        "from PIL import Image\n"
        f"ico = Image.open(r'{ROOT / 'desktop' / 'Sangam.ico'}')\n"
        f"floors = {floors!r}\n"
        "for s, floor in floors.items():\n"
        "    ico.size = (s, s)\n"
        "    px = list(ico.convert('RGBA').getdata())\n"
        "    dark = sum(1 for r, g, b, a in px"
        " if a > 200 and (r + g + b) / 3 < 80)\n"
        "    grey = sum(1 for r, g, b, a in px"
        " if a > 200 and 80 <= (r + g + b) / 3 < 180)\n"
        "    assert dark >= floor, (s, dark)\n"
        "    assert grey < dark, (s, grey, dark)\n"
        "print('enlarged solid ink ok')\n"
    )
    result = _pillow(code)
    assert result.returncode == 0, result.stdout + result.stderr
    # Generator is the source of truth for the enlarged fills.
    assert "16: (0.97, 0.15, 0.48, 100)" in GEN
    assert "48: (0.98, 0.06, 0.75, 70)" in GEN
    assert "256: (0.84, 0.0, 1.0, 0)" in GEN


def test_manifest_any_512_is_enlarged_chalk_tile():
    manifest = json.loads(
        (ROOT / "mainfiles" / "frontend" / "manifest.json")
        .read_text(encoding="utf-8"))
    any512 = [i for i in manifest["icons"]
              if i["sizes"] == "512x512" and i["purpose"] == "any"]
    assert len(any512) == 1
    assert any512[0]["src"] == "assets/icon-512-tile.png"
    code = (
        "from PIL import Image;"
        f"t=Image.open(r'{ASSETS / 'icon-512-tile.png'}').convert('RGBA');"
        "assert t.size==(512,512);"
        "assert t.getchannel('A').getextrema()==(255,255), 'opaque tile';"
        "px=list(t.getdata());"
        "dark=sum(1 for r,g,b,a in px if (r+g+b)/3<80);"
        "assert dark>34000, dark;"  # measured 36281 at fill 0.90
        "small=t.resize((16,16),Image.LANCZOS);"
        "spx=list(small.getdata());"
        "sdark=sum(1 for r,g,b,a in spx if a>200 and (r+g+b)/3<80);"
        "assert sdark>=14, sdark;"  # was 1 from transparent icon-512
        # Source stays transparent for the title-bar theme filter.
        f"s=Image.open(r'{ASSETS / 'icon-512.png'}').convert('RGBA');"
        "assert s.getpixel((0,0))[3]==0;"
        "print('manifest tile ok')"
    )
    result = _pillow(code)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "icon-512-tile.png" in GEN


def test_touch_and_inapp_logo_fills_enlarged():
    code = (
        "from PIL import Image;"
        f"t=Image.open(r'{ASSETS / 'icon-192.png'}').convert('RGB');"
        "px=list(t.getdata());"
        "dark=sum(1 for r,g,b in px if (r+g+b)/3<80);"
        "assert dark>5000, dark;"  # measured 5285; was 4581 at 0.86
        f"logo=Image.open(r'{ASSETS / 'logo.png'}').convert('RGBA');"
        "assert logo.size==(256,256);"
        "bb=logo.getchannel('A').getbbox();"
        "assert bb[3]-bb[1]>=235, bb;"  # fill 0.96; was 225 tall
        f"dark_logo=Image.open(r'{ASSETS / 'logo-dark.png'}')"
        ".convert('RGBA');"
        "assert dark_logo.size==(256,256);"
        "dbb=dark_logo.getchannel('A').getbbox();"
        "assert dbb[3]-dbb[1]>=235, dbb;"
        # Maskable deliberately unchanged: Android safe zone.
        f"m=Image.open(r'{ASSETS / 'icon-maskable-512.png'}')"
        ".convert('RGB');"
        "mpx=list(m.getdata());"
        "mdark=sum(1 for r,g,b in mpx if (r+g+b)/3<80);"
        "assert 15000<mdark<17500, mdark;"
        "print('fills ok')"
    )
    result = _pillow(code)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "render_full_bleed(192, mark, 0.92)" in GEN
    assert "render_full_bleed(512, mark, 0.90)" in GEN
    assert "(0.96, 0.0, 1.0)" in GEN
    # First-load asset budget pin (test_opt8) still holds.
    assert (ASSETS / "logo.png").stat().st_size < 100_000
    data = (ASSETS / "logo.png").read_bytes()
    assert struct.unpack(">II", data[16:24]) == (256, 256)
