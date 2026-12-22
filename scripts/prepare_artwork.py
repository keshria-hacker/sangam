#!/usr/bin/env python3
"""Prepare Sangam artwork variants — perfect sizes for desktop + mobile.

One command (from the repo root, Pillow required):

    python scripts/prepare_artwork.py [--src ~/workspace/sangam-welcome]

Source artwork (originals, never modified) lives in ~/workspace/sangam-welcome/.
This emits optimized WebP variants into mainfiles/frontend/assets/welcome/
and regenerates mainfiles/frontend/js/shared/artwork.js (the manifest the
picker, welcome screen and background applier all read).

Sizing rules (Abhishek, 2026-12-12: remember sizing for Sangam AND mobile,
convert automatically into perfect format):
- Welcome artwork: 480 / 768 / 960 px wide (srcset; display ~520 CSS px,
  mobile ~92vw) — largest variant stays <=200 KB, chalk texture intact.
- Backgrounds (scenes + devotional): 768 (mobile) / 1280 / 1920 px wide,
  loaded lazily only when chosen — never in the first-load path.
- Picker thumbnails: 320 px wide, loading="lazy".
- No distortion ever: variants keep native aspect; CSS cover-crops with
  the manifest focal point, so the subject is never cropped out.
- WebP quality favours the hand-made chalk feeling over aggressive squeeze.

Adding artwork later (more God images, more scenes): drop the file in
the source folder, add one ARTWORK entry below, re-run. Then mirror the
new id in settings_schema.js (chatBackground options),
backend/schema_migration.py (chatBackground options) and
backend/poster_design.py (ARTWORK_IDS) — tests/test_p11_artwork.py pins
that all four lists stay in sync.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "mainfiles" / "frontend" / "assets" / "welcome"
MANIFEST_JS = ROOT / "mainfiles" / "frontend" / "js" / "shared" / "artwork.js"
CORE_JS = ROOT / "mainfiles" / "frontend" / "js" / "shared" / "artwork_core.js"

# id, group, label, source file, focal point % (x, y) for cover crops.
ARTWORK = [
    # Welcome heart + alternate.
    ("welcome-krishna-chalk", "welcome", "Sri Krishna teaching the Bhagavad Gita",
     "welcome-krishna-gita-chalk.webp", (50, 45)),
    ("welcome-krishna-oil", "welcome", "Sri Krishna teaching the Bhagavad Gita",
     "welcome-krishna-gita-oil.webp", (50, 45)),
    # Scenes — empty chalk backgrounds, the main/default theme.
    ("scene-lotus-dawn", "scene", "Lotus at dawn", "bg-lotus-dawn-chalk.webp", (50, 72)),
    ("scene-diya", "scene", "Diya", "bg-diya-chalk.webp", (50, 55)),
    ("scene-peacock-feather", "scene", "Peacock feather", "bg-peacock-feather-chalk.webp", (50, 50)),
    ("scene-temple-himalaya", "scene", "Temple & Himalaya", "bg-temple-himalaya-chalk.webp", (50, 55)),
    ("scene-ganga-ghat", "scene", "Ganga ghat", "bg-ganga-ghat-chalk.webp", (50, 55)),
    ("scene-banyan", "scene", "Banyan tree", "bg-banyan-chalk.webp", (50, 50)),
    ("scene-marigold-bells", "scene", "Marigold & bells", "bg-marigold-bells-chalk.webp", (50, 50)),
    ("scene-yamuna-flute", "scene", "Yamuna & flute", "bg-yamuna-flute-chalk.webp", (50, 55)),
    # P16-ART: Tulsi at sandhya — empty scene (plant, lit diya,
    # fireflies), focal low-left where the subjects sit.
    ("scene-tulsi-sandhya", "scene", "Tulsi at sandhya", "bg-tulsi-sandhya-chalk.webp", (25, 70)),
    # 2026-12-22 owner order: more themes/pictures, empty chalk scenes.
    ("scene-monsoon-courtyard", "scene", "Monsoon courtyard", "bg-monsoon-courtyard-chalk.webp", (50, 60)),
    ("scene-river-sunrise", "scene", "River at sunrise", "bg-river-sunrise-chalk.webp", (50, 65)),
    ("scene-moon-temple", "scene", "Moon over temple pond", "bg-moon-temple-chalk.webp", (50, 60)),
    ("scene-rangoli-morning", "scene", "Rangoli morning", "bg-rangoli-morning-chalk.webp", (50, 70)),
    # Devotional — God images, secondary option, never the default.
    ("god-hanuman", "devotional", "Sri Hanuman", "god-hanuman-chalk.webp", (45, 58)),
    ("god-kali", "devotional", "Maa Kali", "god-kali-chalk.webp", (50, 40)),
    ("god-saraswati", "devotional", "Maa Saraswati", "god-saraswati-chalk.webp", (55, 55)),
    ("god-shri-ram", "devotional", "Sri Ram", "god-shri-ram-chalk.webp", (68, 62)),
    # P11-ART: Vishnu was made in Phase 9 but never integrated; Shiv,
    # Ganesh, Durga and Lakshmi are the new Phase 11 chalk images.
    ("god-vishnu", "devotional", "Vishnu Bhagawan", "god-vishnu-chalk.webp", (42, 66)),
    ("god-shiv", "devotional", "Shiv ji", "god-shiv-chalk.webp", (62, 64)),
    ("god-ganesh", "devotional", "Ganesh ji", "god-ganesh-chalk.webp", (58, 66)),
    ("god-durga", "devotional", "Maa Durga", "god-durga-chalk.webp", (62, 66)),
    ("god-lakshmi", "devotional", "Maa Lakshmi", "god-lakshmi-chalk.webp", (55, 68)),
]

DEFAULT_BACKGROUND = "scene-lotus-dawn"  # calmest, most readable scene

VARIANTS = {
    "welcome": [(480, 78), (768, 80), (960, 80)],
    "scene": [(320, 70), (768, 72), (1280, 72), (1920, 74)],
    "devotional": [(320, 70), (768, 72), (1280, 72), (1920, 74)],
}


def emit(src_dir: Path) -> list[dict]:
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for art_id, group, label, filename, focal in ARTWORK:
        src = src_dir / filename
        if not src.is_file():
            raise SystemExit(f"missing source artwork: {src}")
        image = Image.open(src).convert("RGB")
        widths = []
        for width, quality in VARIANTS[group]:
            if width > image.width:
                continue
            variant = image.copy()
            variant.thumbnail((width, width * 4), Image.LANCZOS)
            out = OUT / f"{art_id}-{width}.webp"
            variant.save(out, "WEBP", quality=quality, method=6)
            widths.append(width)
            rows.append({"id": art_id, "width": variant.width,
                         "height": variant.height, "kb": out.stat().st_size // 1024,
                         "file": out.name})
        print(f"{art_id}: {image.width}x{image.height} -> {widths}")
    return rows


def write_manifest(rows: list[dict]) -> None:
    widths = {}
    for r in rows:
        widths.setdefault(r["id"], []).append(r["width"])
    entries = ",\n".join(
        "  { id: %s, group: %s, label: %s, focal: [%d, %d], widths: %s }"
        % (json.dumps(a), json.dumps(g), json.dumps(label), fx, fy,
           json.dumps(widths.get(a, [])))
        for a, g, label, _f, (fx, fy) in ARTWORK)
    MANIFEST_JS.write_text(f'''/**
 * Artwork manifest — GENERATED by scripts/prepare_artwork.py.
 * Do not edit by hand: add the source file to ~/workspace/sangam-welcome/,
 * add one ARTWORK entry in the script, re-run it. New scenes/devotional
 * images then appear in the picker with perfect desktop+mobile variants.
 *
 * Groups: "welcome" (the framed heart), "scene" (empty chalk backgrounds,
 * the main theme — {DEFAULT_BACKGROUND} is the default), "devotional"
 * (God images, a secondary choice, never the default).
 *
 * FIX43-D: labels/catalogue are lazy-surface only; first load
 * keeps the compact artwork_core.js (group/focal/widths).
 */
export const ARTWORK = [
{entries},
];

export {{
  DEFAULT_BACKGROUND, artworkById, artworkUrl, artworkSrcset,
  backgroundVariant,
}} from './artwork_core.js';
''', encoding="utf-8")
    meta = ",\n".join(
        '  %s: [%s, %d, %d, %s]'
        % (json.dumps(a), json.dumps(g), fx, fy,
           json.dumps(widths.get(a, [])))
        for a, g, _label, _f, (fx, fy) in ARTWORK)
    CORE_JS.write_text(f'''/**
 * Artwork core — GENERATED by scripts/prepare_artwork.py.
 * Do not edit by hand (see artwork.js for the full catalogue).
 *
 * FIX43-D: first load keeps only what applying a chosen
 * background needs — group, focal point, variant widths per id
 * as [group, focalX, focalY, widths]. Labels and the picker
 * catalogue stay in artwork.js (lazy surfaces only).
 */
const ARTWORK_META = {{
{meta},
}};

export const DEFAULT_BACKGROUND = '{DEFAULT_BACKGROUND}';

export function artworkById(id) {{
  const meta = ARTWORK_META[id];
  return meta
    ? {{ id, group: meta[0], focal: [meta[1], meta[2]], widths: meta[3] }}
    : null;
}}

/** Variant URL for a display width (responsive, no distortion).
 * Clamped to a variant that exists: the welcome heart has no 320px
 * file, and asking for one shipped broken poster thumbnails
 * (P11-UI4). Unknown ids pass through unchanged. */
export function artworkUrl(id, width) {{
  const widths = artworkById(id)?.widths || [];
  const chosen = widths.find((w) => w >= width) || widths[widths.length - 1] || width;
  return `assets/welcome/${{id}}-${{chosen}}.webp`;
}}

export function artworkSrcset(id, widths) {{
  return widths.map((w) => `${{artworkUrl(id, w)}} ${{w}}w`).join(', ');
}}

/** Perfect background variant for this viewport (mobile gets 768,
 *  desktop 1280, large/retina 1920) — fetched only when chosen. */
export function backgroundVariant(id) {{
  const art = artworkById(id);
  const widths = (art?.widths || [768]).filter((w) => w >= 768);
  // P39-MOBILE: a 390px phone at DPR 3 asked for the 1280 variant
  // (185 KB) for a background shown at 35% opacity, on top of the
  // 768 auth-scene copy of the same picture. Cap phones at 768 —
  // same URL as the auth scene, so the browser fetches it once —
  // and never count more than DPR 2 anywhere.
  if (window.innerWidth <= 480) return artworkUrl(id, widths[0]);
  const need = Math.ceil(window.innerWidth * Math.min(window.devicePixelRatio || 1, 2));
  const width = widths.find((w) => w >= need) || widths[widths.length - 1];
  return artworkUrl(id, width);
}}
''', encoding="utf-8")
    print(f"manifest -> {MANIFEST_JS.relative_to(ROOT)}")
    print(f"core -> {CORE_JS.relative_to(ROOT)}")

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--src", default=str(Path.home() / "workspace" / "sangam-welcome"))
    args = parser.parse_args()
    rows = emit(Path(args.src).expanduser())
    write_manifest(rows)
    print(json.dumps(rows, indent=1))


if __name__ == "__main__":
    main()
