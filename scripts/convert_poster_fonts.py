#!/usr/bin/env python3
"""Regenerate the poster-export TTFs from the vendored woff2 webfonts.

Sangam ships Inter / Sora / JetBrains Mono as variable woff2 files for
the browser (``mainfiles/frontend/assets/fonts/*-400-latin.woff2`` —
one byte-identical file per family; the weight axis does the work).
Pillow cannot read woff2, so PNG/JPG poster export needs the same
faces as TTF. This script is the whole conversion: strip the woff2
wrapper, keep every table (including fvar/gvar, so bold is a real
weight, not a stroke). No glyphs are changed.

Dev-only: needs fontTools + brotli (``pip install fonttools brotli``),
which are NOT runtime dependencies — the converted TTFs are committed
next to the woff2 files. The serif face needs no conversion: poster
export reuses the already-vendored KaTeX_Main TTFs.

Fonts: Inter, Sora and JetBrains Mono are SIL OFL 1.1; format
conversion + redistribution with the licence notice in
THIRD_PARTY_NOTICES.md is what the licence allows.

``--devanagari [DIR]`` (P12-DESIGN) regenerates the vendored Noto
Sans/Serif Devanagari subsets from a system Noto install (default
/usr/share/fonts/truetype/noto; Debian/Ubuntu fonts-noto-core +
fonts-noto-extra, Copyright 2015/2019 Google Inc., SIL OFL 1.1 —
licence text committed as assets/fonts/OFL-Noto-Devanagari.txt).
Subsets keep the Devanagari block, Vedic extensions, Devanagari
Extended-A, ₹, digits and punctuation, all layout features (so
conjuncts/matras shape), and drop hinting; no glyph outlines change.
Both TTF (PNG/JPG export) and woff2 (editor, unicode-range lazy)
are written.
"""
from __future__ import annotations

import sys
from pathlib import Path

FONTS = Path(__file__).resolve().parents[1] / \
    "mainfiles/frontend/assets/fonts"
FAMILIES = ("Inter", "Sora", "JetBrainsMono")
DEVANAGARI_FACES = ("NotoSansDevanagari-Regular", "NotoSansDevanagari-Bold",
                    "NotoSerifDevanagari-Regular", "NotoSerifDevanagari-Bold")
DEVANAGARI_UNICODES = (
    "U+0020-007E,U+00A0,U+00D7,U+00F7,U+0900-097F,U+1CD0-1CFF,"
    "U+200B-200D,U+2010,U+2013-2014,U+2018-2019,U+201C-201D,U+2026,"
    "U+20B9,U+20F0,U+2212,U+25CC,U+A830-A839,U+A8E0-A8FF")


def convert_devanagari(source_dir: Path) -> int:
    from fontTools import subset  # noqa: PLC0415 — dev-only dep

    for face in DEVANAGARI_FACES:
        source = source_dir / f"{face}.ttf"
        if not source.is_file():
            print(f"missing {source} (install fonts-noto-core/extra)",
                  file=sys.stderr)
            return 1
        for suffix, flavor in ((".ttf", None), (".woff2", "woff2")):
            options = subset.Options()
            options.layout_features = ["*"]
            options.name_IDs = ["*"]
            options.notdef_glyph = True
            options.notdef_outline = True
            options.hinting = False
            options.flavor = flavor
            font = subset.load_font(str(source), options)
            subsetter = subset.Subsetter(options)
            subsetter.populate(unicodes=subset.parse_unicodes(
                DEVANAGARI_UNICODES))
            subsetter.subset(font)
            target = FONTS / f"{face}{suffix}"
            font.save(str(target))
            print(f"{source.name} -> {target.name} "
                  f"({target.stat().st_size} bytes)")
    return 0


def main() -> int:
    if "--devanagari" in sys.argv:
        index = sys.argv.index("--devanagari")
        source_dir = (Path(sys.argv[index + 1])
                      if len(sys.argv) > index + 1
                      else Path("/usr/share/fonts/truetype/noto"))
        try:
            return convert_devanagari(source_dir)
        except ImportError:
            print("fontTools (+ brotli) required: "
                  "pip install fonttools brotli", file=sys.stderr)
            return 1
    try:
        from fontTools.ttLib import TTFont  # noqa: PLC0415 — dev-only dep
    except ImportError:
        print("fontTools (+ brotli) required: pip install fonttools brotli",
              file=sys.stderr)
        return 1
    for family in FAMILIES:
        source = FONTS / f"{family}-400-latin.woff2"
        target = FONTS / f"{family}-latin.ttf"
        font = TTFont(source)
        axes = [(a.axisTag, a.minValue, a.maxValue)
                for a in font["fvar"].axes]
        font.flavor = None  # woff2 wrapper off; tables unchanged
        font.save(target)
        print(f"{source.name} -> {target.name} "
              f"({target.stat().st_size} bytes, axes {axes})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
