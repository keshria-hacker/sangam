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
"""
from __future__ import annotations

import sys
from pathlib import Path

FONTS = Path(__file__).resolve().parents[1] / \
    "mainfiles/frontend/assets/fonts"
FAMILIES = ("Inter", "Sora", "JetBrainsMono")


def main() -> int:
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
