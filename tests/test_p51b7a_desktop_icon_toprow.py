"""Phase 51 batch 7 agent A: taskbar icon sharpness + one brand.

Owner defects (again): Windows taskbar icon small/black/blurry;
written "Sangam" must leave the top Chrome merged row. Batch 6 had
fixed the 16/24/32/48 entries and the row text, so batch 7 measured
what remained:

- The .ico had no 20/30/36/40px entries, so at 125-200% display
  scaling Windows resampled a neighbour size (the blur). Full DPI
  ladder now: 16..256 in 18 exact entries.
- Small entries were mostly grey fringe (16px: 34 solid-dark vs
  63 grey). Larger fill + alpha gamma + measured unsharp:
  16px 56 dark / 40 grey, 24px 107/82, 32px 175/121, 48px 323/199.
- icon-maskable-512 was black-on-black (max luminance ~25) and
  icon-192 (Apple touch) black-on-transparency (iOS fills black).
  Both are opaque chalk tiles now; icon-512 is untouched because
  the title-bar theme filter would blacken a baked tile.
- The written name was gone from the merged row but the sidebar
  repeated logo + "Sangam" 14px below the title-bar mark
  (Chromium-measured mark y5.5-33.5, brand y54-94 at 1280x820),
  and a narrow window repeated it in the mobile topbar. Desktop
  window now carries the mark once; browser brand unchanged;
  sidebar header/toggle geometry unchanged (visibility, not
  display — display collapsed the row onto New chat, y104->y64).
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from desktop.titlebar import TITLEBAR_JS, splash_html  # noqa: E402

_LADDER = [16, 20, 24, 28, 30, 32, 36, 40, 42, 48, 54, 56, 60, 64,
           72, 80, 84, 96, 108, 112, 120, 128, 144, 160, 192, 256]  # b9/b10: +175/225/350/500%


def _pillow(code: str) -> subprocess.CompletedProcess:
    # Inspect in a subprocess: the suite stubs PIL in-process.
    return subprocess.run(
        [sys.executable, "-c", code], check=False,
        capture_output=True, text=True,
    )


def test_ico_has_full_dpi_ladder_no_resampling():
    code = (
        "from PIL import Image;"
        f"ico=Image.open(r'{_ROOT / 'desktop' / 'Sangam.ico'}');"
        f"assert sorted(s for s, _ in ico.info['sizes'])=={_LADDER},"
        " ico.info['sizes'];"
        "print('ladder ok')"
    )
    result = _pillow(code)
    assert result.returncode == 0, result.stdout + result.stderr
    # Generator ladder and checked-in file cannot drift apart.
    gen = (_ROOT / "desktop" / "make_icon.py").read_text(encoding="utf-8")
    for size in _LADDER:
        assert f"\n    {size}: (" in gen, size


def test_ico_small_sizes_solid_ink_not_grey_fringe():
    # Floors sit below the measured batch-7 values (16:56, 20:75,
    # 24:107, 30:156, 32:175, 36:206, 40:236, 48:323 solid-dark)
    # and above the batch-6 values (16:34, 24:69, 32:100, 48:221),
    # so a regression to the blurrier rendering fails here. Grey
    # fringe must stay below solid ink at taskbar sizes.
    code = (
        "from PIL import Image;"
        f"ico=Image.open(r'{_ROOT / 'desktop' / 'Sangam.ico'}');"
        "floors={16:45,20:60,24:90,30:130,32:150,36:175,40:200,48:280};"
        "[exec(\"ico.size=(s,s); im=ico.convert('RGBA'); px=list(im.getdata());"
        "dark=sum(1 for r,g,b,a in px if a>200 and r<60);"
        "grey=sum(1 for r,g,b,a in px if a>200 and 60<=r<190);"
        "opaque=sum(1 for p in px if p[3]>200);"
        "assert opaque>s*s*0.9,(s,opaque);"
        "assert dark>=floors[s],(s,dark);"
        "assert grey<dark,(s,grey,dark)\") "
        "for s in (16,20,24,30,32,36,40,48)];"
        "print('solid ink ok')"
    )
    result = _pillow(code)
    assert result.returncode == 0, result.stdout + result.stderr


def test_install_icons_not_black_on_black():
    assets = _ROOT / "mainfiles" / "frontend" / "assets"
    code = (
        "from PIL import Image;"
        f"m=Image.open(r'{assets / 'icon-maskable-512.png'}').convert('RGB');"
        "assert m.size==(512,512);"
        "px=list(m.getdata());"
        "assert sum(1 for r,g,b in px if r>200)>150000, 'maskable tile';"
        "assert sum(1 for r,g,b in px if r<60)>8000, 'maskable glyph';"
        "assert m.getpixel((0,0))[0]>200, 'maskable bleeds to edge';"
        f"t=Image.open(r'{assets / 'icon-192.png'}');"
        "assert t.size==(192,192);"
        "assert t.convert('RGBA').getchannel('A').getextrema()==(255,255),"
        " 'touch icon opaque (iOS fills transparency black)';"
        "px=list(t.convert('RGB').getdata());"
        "assert sum(1 for r,g,b in px if r>200)>20000, 'touch tile';"
        "assert sum(1 for r,g,b in px if r<60)>2000, 'touch glyph';"
        # icon-512 stays the transparent desktop source: a baked
        # tile would be blackened by the title-bar theme filter.
        f"s=Image.open(r'{assets / 'icon-512.png'}').convert('RGBA');"
        "assert s.getpixel((0,0))[3]==0, 'icon-512 stays transparent';"
        "print('install icons ok')"
    )
    result = _pillow(code)
    assert result.returncode == 0, result.stdout + result.stderr
    gen = (_ROOT / "desktop" / "make_icon.py").read_text(encoding="utf-8")
    assert "icon-maskable-512.png" in gen and "icon-192.png" in gen


def test_desktop_window_one_brand_no_written_name():
    js = TITLEBAR_JS
    # Merged row: mark + tabs + controls only (batch 6, re-pinned).
    assert "sg-name" not in js
    assert ">Sangam</span>" not in js
    assert 'aria-label="Sangam" title="Sangam"' in js
    # Sidebar/mobile brand repeats hidden in the desktop window
    # only; visibility keeps the sidebar header/toggle geometry.
    assert "html.sangam-desktop .sidebar .brand{visibility:hidden}" in js
    assert "html.sangam-desktop .mobile-brand{display:none}" in js
    # The browser surfaces keep their brand (desktop rule is scoped).
    index = (_ROOT / "mainfiles" / "frontend" / "index.html").read_text(
        encoding="utf-8"
    )
    assert '<span class="brand-name">Sangam</span>' in index
    # Splash row likewise carries no written name; heading stays.
    html = splash_html("data:image/png;base64,AAAA")
    bar = html.split('id="sangam-titlebar"', 1)[1].split("</div>", 1)[0]
    assert ">Sangam<" not in bar
    assert "<h1>Sangam</h1>" in html
