"""P9-WELCOME — welcome before sign-up, artwork heart, daily shloka.

Static source pins (no browser): framed painting slot with graceful
diya/lotus placeholder, Namaste + own-language greeting, English + all
22 scheduled languages in the picker, curated shlokas with sources,
optional/off + returning-brief behaviour, Appearance setting mirrored
in the backend schema, and the after-sign-up personal setup. Behaviour
is proven by the Chromium probe in the batch evidence.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"
JS = FE / "js"


def _read(rel):
    return (JS / rel).read_text(encoding="utf-8")


def test_artwork_slot_and_placeholder():
    welcome = _read("features/auth/welcome.js")
    # The motif is the default. The chalk painting is still available.
    assert "welcome-krishna-chalk" in welcome
    assert "artworkSrcset" in welcome  # responsive desktop+mobile
    for name in ("welcome-krishna-chalk-480.webp",
                 "welcome-krishna-chalk-768.webp",
                 "welcome-krishna-chalk-960.webp",
                 "welcome-krishna-oil-960.webp"):
        f = FE / "assets" / "welcome" / name
        assert f.is_file(), name
        assert f.stat().st_size <= 200_000, (name, f.stat().st_size)
    assert (ROOT / "scripts" / "prepare_artwork.py").is_file()
    assert "diyaLotusSvg" in welcome and "welcome-flame" in welcome
    index = (FE / "index.html").read_text(encoding="utf-8")
    assert 'id="authWelcomeFrame"' in index
    assert "Sri Krishna teaching the Bhagavad Gita" in index
    assert "welcome_motif_caption" in welcome  # honest caption for motif
    css = (FE / "css" / "style.css").read_text(encoding="utf-8")
    assert "aspect-ratio:3/2" in css
    assert "prefers-reduced-motion:reduce" in css.replace(" ", "")
    # No gradient/glow slop on the welcome surfaces.
    block = css[css.index(".auth-card--welcome"):css.index(".setup-personal")]
    assert "gradient" not in block and "glow" not in block


def test_all_scheduled_languages_with_greetings():
    welcome = _read("features/auth/welcome.js")
    codes = re.findall(r"\{ code: '([a-z]+)', name:", welcome)
    assert codes == ["en", "hi", "bn", "ta", "te", "mr", "gu", "kn", "ml",
                     "pa", "or", "as", "ur", "sa", "ne", "kok", "mai",
                     "doi", "brx", "sat", "mni", "ks", "sd"]
    for greeting in ("नमस्ते", "வணக்கம்", "নমস্কার", "ਸਤਿ ਸ੍ਰੀ ਅਕਾਲ",
                     "السلام علیکم", "ᱡᱚᱦᱟᱨ"):
        assert greeting in welcome


def test_shlokas_accurate_and_sourced():
    welcome = _read("features/auth/welcome.js")
    for dev, meaning in [
        ("वसुधैव कुटुम्बकम्", "The world is one family."),
        ("तमसो मा ज्योतिर्गमय", "Lead me from darkness to light."),
        ("सर्वे भवन्तु सुखिनः", "May all be happy."),
        ("योगः कर्मसु कौशलम्", "Yoga is excellence in action."),
        ("कर्मण्येवाधिकारस्ते मा फलेषु कदाचन",
         "Your right is to action alone, never to its fruits."),
    ]:
        assert dev in welcome and meaning in welcome
    assert "shlokaForDay" in welcome
    assert "ॐ" in (FE / "index.html").read_text(encoding="utf-8")


def test_optional_and_returning_brief():
    welcome = _read("features/auth/welcome.js")
    assert "welcomeGreetingOn" in welcome
    assert "auth-card--plain" in welcome
    assert "auth-card--returning" in welcome
    schema = _read("shared/settings_schema.js")
    assert "key: 'welcomeGreeting'" in schema
    assert "label: 'Welcome greeting'" in schema
    backend = (ROOT / "mainfiles" / "backend" / "schema_migration.py").read_text(
        encoding="utf-8")
    assert '"welcomeGreeting": {"type": "boolean", "default": True}' in backend


def test_auth_and_setup_wiring():
    auth = _read("features/auth/auth.js")
    assert "initWelcomePanel" in auth and "markKnownUser" in auth
    assert "storedWelcomeLang" in auth  # choice carried into the account
    setup = _read("features/setup/setup.js")
    for token in ("setupName", "setupLang", "setupTheme", "setupFirstPrompt",
                  "firstPromptFor", "displayName"):
        assert token in setup
    # Merged P9: welcome keys live in the i18n catalogue (13 full
    # packs; P51-PERF-MOBILE: Hindi is a lazy pack module now).
    i18n = _read("shared/i18n_catalogue.js")
    assert "welcome_art_caption" in i18n and "welcome_tagline" in i18n
    hindi = _read("shared/i18n_packs/hi.js")
    assert "श्री कृष्ण भगवद्गीता" in hindi  # Hindi pack carries welcome keys


def test_chalk_backgrounds_lazy_and_optional():
    manifest = _read("shared/artwork.js")
    core = _read("shared/artwork_core.js")  # P51B89-C: split out
    assert "DEFAULT_BACKGROUND = 'none'" in core
    for art_id in ("scene-lotus-dawn", "scene-diya", "scene-peacock-feather",
                   "scene-temple-himalaya", "scene-ganga-ghat", "scene-banyan",
                   "scene-marigold-bells", "scene-yamuna-flute",
                   # P16-ART addition (pinned in detail by test_p16_artwork).
                   "scene-tulsi-sandhya",
                   "god-hanuman", "god-kali", "god-saraswati", "god-shri-ram",
                   # P11-ART additions (pinned in detail by test_p11_artwork).
                   "god-vishnu", "god-shiv", "god-ganesh", "god-durga",
                   "god-lakshmi"):
        assert art_id in manifest
        for width in (320, 768):
            assert (FE / "assets" / "welcome" / f"{art_id}-{width}.webp").is_file()
    css = (FE / "css" / "style.css").read_text(encoding="utf-8")
    assert 'data-pref-chat-background^="scene-"' in css
    assert 'data-pref-chat-background^="god-"' in css
    schema = _read("shared/settings_schema.js")
    assert "key: 'welcomeArt'" in schema
    assert "default: 'none'" in next(line for line in schema.splitlines() if "key: 'chatBackground'" in line)
    assert "{ v: 'none', l: \"None\" }" in schema  # None always available
    backend = (ROOT / "mainfiles" / "backend" / "schema_migration.py").read_text(
        encoding="utf-8")
    assert '"welcomeArt"' in backend and '"god-shri-ram"' in backend
    assert '"chatBackground": {"type": "select", "default": "none"' in backend
    picker = _read("features/settings/artwork_section.js")
    # P11-UI4: plain group labels — the artwork_* i18n keys were never
    # in the catalogue and rendered as raw key names.
    assert "group('scene', 'Scenes')" in picker
    assert "group('devotional', 'Devotional')" in picker
    assert 'loading="lazy"' in picker

def test_paper_theme_matches_chalk_artwork():
    css = (FE / "css" / "style.css").read_text(encoding="utf-8")
    assert "--bg-base:#F3EDE0" in css  # chalk paper
    assert "--text-primary:#262019" in css  # ink brown
    assert "--bg-base:#1C1A17" in css  # deep ink paper (dark)
    assert "--accent:#8A4B12" in css  # marigold-deep
    schema = _read("shared/settings_schema.js")
    assert "Paper (light)" in schema and "Ink (dark)" in schema
    backend = (ROOT / "mainfiles" / "backend" / "schema_migration.py").read_text(
        encoding="utf-8")
    assert '"theme": {"type": "select", "default": "mono"' in backend
