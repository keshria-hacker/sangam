"""P11-ART — five more God chalk images in the Devotional set.

Shiv ji, Ganesh ji, Maa Durga and Maa Lakshmi are new Phase 11 artwork;
Vishnu Bhagawan was made in Phase 9 but never integrated, so it lands
here too. All five go through the Phase 9 responsive pipeline
(scripts/prepare_artwork.py -> shared/artwork.js manifest -> lazy
picker/background applier): Devotional stays the secondary choice,
empty chalk scenes stay the default theme, and nothing new enters the
first-load path. These pins keep the four id lists (manifest, prepare
script, frontend + backend chatBackground options, poster allowlist)
in sync so a future image cannot half-land.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"
JS = FE / "js"
ASSETS = FE / "assets" / "welcome"

NEW = {
    "god-vishnu": "Vishnu Bhagawan",
    "god-shiv": "Shiv ji",
    "god-ganesh": "Ganesh ji",
    "god-durga": "Maa Durga",
    "god-lakshmi": "Maa Lakshmi",
}
ALL_DEVOTIONAL = ["god-hanuman", "god-kali", "god-saraswati",
                  "god-shri-ram", *NEW]


def _read(path):
    return path.read_text(encoding="utf-8")


def _manifest_entries():
    text = _read(JS / "shared" / "artwork.js")
    return re.findall(
        r'\{ id: "([^"]+)", group: "([^"]+)", label: "([^"]+)", '
        r'focal: \[(\d+), (\d+)\], widths: \[([\d, ]+)\] \}', text)


def test_new_devotional_entries_in_manifest():
    entries = {e[0]: e for e in _manifest_entries()}
    for art_id, label in NEW.items():
        assert art_id in entries, art_id
        _id, group, got_label, fx, fy, widths = entries[art_id]
        assert group == "devotional"
        assert got_label == label
        # P11-UI4 eyeballed focal points (subjects sit low in the
        # portrait paintings); exact values pinned in test_p11_ui_round4.
        assert int(fy) >= 60, (art_id, fx, fy)
        # Source is 1376px wide, so 1920 is skipped exactly like Maa Kali.
        assert [int(w) for w in widths.split(",")] == [320, 768, 1280]
    devotional = [e[0] for e in _manifest_entries() if e[1] == "devotional"]
    assert devotional == ALL_DEVOTIONAL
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
    for art_id in NEW:
        for width, max_kb in ((320, 40), (768, 160), (1280, 260)):
            f = ASSETS / f"{art_id}-{width}.webp"
            assert f.is_file(), f.name
            assert f.stat().st_size <= max_kb * 1024, (f.name, f.stat().st_size)
            got_w, got_h = _webp_size(f)
            assert got_w == width
            # Native portrait aspect kept, never distorted.
            assert abs(got_h / got_w - 1824 / 1376) < 0.01
    # 49 Phase 9/10 + 15 P11 + 4 P16-ART (Tulsi) + 16 new scenes = 84,
    # no orphans, none missing.
    on_disk = {p.name for p in ASSETS.glob("*.webp")}
    expected = {f"{e[0]}-{w.strip()}.webp"
                for e in _manifest_entries() for w in e[5].split(",")}
    assert on_disk == expected
    assert len(on_disk) == 84


def test_id_lists_stay_in_sync():
    manifest_ids = [e[0] for e in _manifest_entries()]
    prepare = _read(ROOT / "scripts" / "prepare_artwork.py")
    for art_id, label in NEW.items():
        source = f"{art_id}-chalk.webp"
        assert f'("{art_id}", "devotional", "{label}", "{source}"' in prepare
    schema_js = _read(JS / "shared" / "settings_schema.js")
    for art_id, label in NEW.items():
        assert f"{{ v: '{art_id}', l: \"{label} — chalk\" }}" in schema_js
    backend = _read(ROOT / "mainfiles" / "backend" / "schema_migration.py")
    line = next(line for line in backend.splitlines() if '"chatBackground"' in line)
    for art_id in ALL_DEVOTIONAL:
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
    # Nothing new in the first-load path: index.html preloads/references
    # no devotional artwork at all.
    index = _read(FE / "index.html")
    for art_id in ALL_DEVOTIONAL:
        assert art_id not in index
    assert "assets/welcome/god-" not in index
    # Settings search finds the new names.
    settings_page = _read(JS / "features" / "settings" / "settings_page.js")
    for term in ("vishnu", "shiv", "ganesh", "durga", "lakshmi"):
        assert term in settings_page
