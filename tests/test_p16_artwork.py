"""P16-ART — Tulsi at sandhya joins the empty chalk scene set.

The new empty background (Tulsi plant, lit diya, fireflies at dusk —
no God figure) goes through the Phase 9/11 responsive pipeline
(scripts/prepare_artwork.py -> shared/artwork.js manifest -> lazy
picker/background applier): empty chalk scenes stay the default
theme, Devotional stays secondary, and nothing new enters the
first-load path. These pins keep the four id lists (manifest,
prepare script, frontend + backend chatBackground options, poster
allowlist) in sync, exactly like tests/test_p11_artwork.py did for
the Devotional additions. Artwork total: 24 images / 84 variants (4 scenes added 2026-12-22).
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"
JS = FE / "js"
ASSETS = FE / "assets" / "welcome"

ART_ID = "scene-tulsi-sandhya"
LABEL = "Tulsi at sandhya"
ALL_SCENES = ["scene-lotus-dawn", "scene-diya", "scene-peacock-feather",
              "scene-temple-himalaya", "scene-ganga-ghat", "scene-banyan",
              "scene-marigold-bells", "scene-yamuna-flute", ART_ID,
              "scene-monsoon-courtyard", "scene-river-sunrise",
              "scene-moon-temple", "scene-rangoli-morning"]


def _read(path):
    return path.read_text(encoding="utf-8")


def _manifest_entries():
    text = _read(JS / "shared" / "artwork.js")
    return re.findall(
        r'\{ id: "([^"]+)", group: "([^"]+)", label: "([^"]+)", '
        r'focal: \[(\d+), (\d+)\], widths: \[([\d, ]+)\] \}', text)


def test_tulsi_scene_entry_in_manifest():
    entries = {e[0]: e for e in _manifest_entries()}
    assert len(entries) == 24
    _id, group, label, fx, fy, widths = entries[ART_ID]
    assert group == "scene"
    assert label == LABEL
    # Subjects (Tulsi plant + lit diya) sit low-left in the painting;
    # the focal point must follow them so cover crops keep both.
    assert (int(fx), int(fy)) == (25, 70)
    # Source is 1920px wide, so all four scene variants exist.
    assert [int(w) for w in widths.split(",")] == [320, 768, 1280, 1920]
    scenes = [e[0] for e in _manifest_entries() if e[1] == "scene"]
    assert scenes == ALL_SCENES
    # Empty scenes stay the main/default theme; Devotional is secondary.
    manifest = _read(JS / "shared" / "artwork_core.js")  # FIX43-D split
    assert "DEFAULT_BACKGROUND = 'scene-lotus-dawn'" in manifest
    groups = [e[1] for e in _manifest_entries()]
    assert groups.index("devotional") > max(
        i for i, g in enumerate(groups) if g == "scene")


def _webp_size(path):
    """(width, height) from the WebP header (conftest mocks PIL)."""
    data = path.read_bytes()[:40]
    assert data[:4] == b"RIFF" and data[8:12] == b"WEBP", path.name
    chunk = data[12:16]
    if chunk == b"VP8X":
        return (int.from_bytes(data[24:27], "little") + 1,
                int.from_bytes(data[27:30], "little") + 1)
    if chunk == b"VP8L":
        bits = int.from_bytes(data[21:25], "little")
        return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    assert chunk == b"VP8 ", (path.name, chunk)
    assert data[23:26] == b"\x9d\x01\x2a", path.name
    return (int.from_bytes(data[26:28], "little") & 0x3FFF,
            int.from_bytes(data[28:30], "little") & 0x3FFF)


def test_responsive_variants_on_disk():
    for width, max_kb in ((320, 40), (768, 160), (1280, 260), (1920, 320)):
        f = ASSETS / f"{ART_ID}-{width}.webp"
        assert f.is_file(), f.name
        assert f.stat().st_size <= max_kb * 1024, (f.name, f.stat().st_size)
        got_w, got_h = _webp_size(f)
        assert got_w == width
        # Native 1920x1280 landscape aspect kept, never distorted.
        assert abs(got_h / got_w - 1280 / 1920) < 0.01
    # 68 earlier variants + 16 new scenes = 84, no orphans, none missing.
    on_disk = {p.name for p in ASSETS.glob("*.webp")}
    expected = {f"{e[0]}-{w.strip()}.webp"
                for e in _manifest_entries() for w in e[5].split(",")}
    assert on_disk == expected
    assert len(on_disk) == 84


def test_id_lists_stay_in_sync():
    manifest_ids = [e[0] for e in _manifest_entries()]
    prepare = _read(ROOT / "scripts" / "prepare_artwork.py")
    assert f'("{ART_ID}", "scene", "{LABEL}", ' \
           f'"bg-tulsi-sandhya-chalk.webp", (25, 70))' in prepare
    schema_js = _read(JS / "shared" / "settings_schema.js")
    assert f"{{ v: '{ART_ID}', l: \"{LABEL} — chalk\" }}" in schema_js
    backend = _read(ROOT / "mainfiles" / "backend" / "schema_migration.py")
    line = next(line for line in backend.splitlines()
                if '"chatBackground"' in line)
    for art_id in ALL_SCENES:
        assert f'"{art_id}"' in line
    assert '"default": "scene-lotus-dawn"' in line  # default unchanged
    from backend.poster_design import ARTWORK_IDS
    assert frozenset(manifest_ids) == ARTWORK_IDS


def test_lazy_alt_text_and_first_load_unchanged():
    picker = _read(JS / "features" / "settings" / "artwork_section.js")
    # P51B4-D: label span names the button; thumbnail alt is decorative
    # (the old alt duplicated the label in the accessible name).
    assert 'alt=""' in picker
    assert 'loading="lazy"' in picker
    # Scenes group renders before Devotional (secondary, never default).
    assert picker.index("group('scene'") < picker.index("group('devotional'")
    poster = _read(JS / "features" / "design" / "poster-canvas.js")
    assert 'alt="${escapeHtml(artworkName(art))} — hand-drawn chalk artwork"' in poster
    assert 'loading="lazy"' in poster
    # Background variant is fetched only when chosen, after sign-in.
    appearance = _read(JS / "features" / "settings" / "appearance.js")
    assert "backgroundVariant(art.id)" in appearance
    # 0 bytes in first load: index.html references no Tulsi artwork.
    index = _read(FE / "index.html")
    assert ART_ID not in index
    # Settings search finds the new name.
    settings_page = _read(JS / "features" / "settings" / "settings_page.js")
    for term in ("tulsi", "sandhya"):
        assert term in settings_page
