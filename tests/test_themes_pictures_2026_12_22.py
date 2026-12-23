"""Owner 2026-12-22: more themes + pictures, code included.

Four new empty chalk scenes (default stays lotus dawn, Krishna heart
untouched, devotional secondary) + four ready theme presets pairing
each picture with calm colours. Pins every id list in sync.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"
NEW = ["scene-monsoon-courtyard", "scene-river-sunrise",
       "scene-moon-temple", "scene-rangoli-morning"]
PRESETS = ["monsoon-courtyard", "river-sunrise", "moon-temple",
           "rangoli-morning"]

def _read(p): return p.read_text(encoding="utf-8")

def test_new_scenes_everywhere():
    files = [FE/"js/shared/artwork.js", FE/"js/shared/artwork_core.js",
             FE/"js/shared/settings_schema.js", FE/"js/shared/settings_core.js",
             FE/"js/shared/saved_themes.js",
             ROOT/"mainfiles/backend/schema_migration.py",
             ROOT/"mainfiles/backend/poster_design.py",
             ROOT/"scripts/prepare_artwork.py"]
    for f in files:
        text = _read(f)
        for art_id in NEW:
            assert art_id in text, (f.name, art_id)
    for art_id in NEW:
        for w in (320, 768, 1280, 1920):
            assert (FE/f"assets/welcome/{art_id}-{w}.webp").is_file()

def test_default_and_heart_unchanged():
    core = _read(FE/"js/shared/artwork_core.js")
    assert "DEFAULT_BACKGROUND = 'scene-lotus-dawn'" in core
    assert "welcome-krishna-chalk" in core

def test_theme_presets_pair_pictures():
    text = _read(FE/"js/features/settings/theme_tokens.js")
    for preset, art_id in zip(PRESETS, NEW, strict=False):
        assert f"id: '{preset}'" in text
        assert f"chatBackground: '{art_id}'" in text
