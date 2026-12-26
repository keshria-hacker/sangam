"""P51B89-B: Speak discoverable + settings search dead ends/ranking."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "mainfiles/frontend/js"


def read(rel):
    return (JS / rel).read_text(encoding="utf-8")


def test_speak_in_main_row_whenever_browser_can_speak():
    src = read("features/chat/message_view.js")
    assert src.count("speak-msg-btn") >= 1
    # One Speak button, in the main actions (before the More menu),
    # gated on capability, not the default-off browser toggle.
    actions = src.split('regenerate-btn', 1)[1]
    assert actions.index("speak-msg-btn") < actions.index("msg-more-menu")
    assert "'speechSynthesis' in window" in actions.split("msg-more-menu")[0]
    assert "window.__sangamVoice ?" not in src


def test_voice_capability_not_toggle_and_autospeak_still_gated():
    src = read("features/voice/voice.js")
    # RL-B: the switch defaults on and really gates the lane.
    assert "getSetting('browserVoiceOutput') !== false" in src
    assert "getSetting('browserVoiceInput') !== false" in src
    # Auto-speak remains setting/session gated; only the explicit
    # Speak tap gained the browser fallback discoverability.
    assert "getSetting('voiceAutoSpeak')" in src


def test_settings_search_terms_cover_plain_words():
    src = read("features/settings/settings_page.js")
    for term in ("dictation dictate audio talk listen recording",
                 "internet online", "api key apikey",
                 "clear history archive chats conversations"):
        assert term in src, term
    assert "zoom density" in src


def test_settings_search_synonyms_cover_plain_words():
    src = read("shared/settings_schema.js")
    for syn in ("dictation: ['dictated', 'typing', 'speech']",
                "internet: ['web']", "zoom: ['font', 'size', 'scale']",
                "apikey: ['api']", "mute: ['notification', 'sound']",
                "volume: ['sound']", "rate: ['speech', 'speed']"):
        assert syn in src, syn


def test_search_ranking_by_match_place_word_start():
    src = read("features/settings/settings_page.js")
    assert "score(control[0], control[3], control[1], section.category)" in src
    assert "s: score(section.label, section.terms, section.description," in src
    assert "(def.options || []).map((o) => o.l).join(' ')" in src
    # Word-start, so "rate" cannot score on "separate".
    assert "x.startsWith(w) || x.startsWith(stem(w))" in src
