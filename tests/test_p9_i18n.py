"""P9-I18N: all 22 scheduled languages — catalogue, fallback, RTL,
persistence, picker wiring, settings/backend drift, reply language."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

SCHEDULED = ["hi", "bn", "ta", "te", "mr", "gu", "kn", "ml", "pa", "or",
             "as", "ur", "sa", "ne", "sd", "kok", "mai", "doi", "sat",
             "ks", "mni", "brx"]
FULL = ["en", "hi", "bn", "ta", "te", "mr", "gu", "kn", "ml", "pa", "or", "as", "ur"]
CORE = ["sa", "ne", "sd", "kok", "mai", "doi", "sat", "ks", "mni", "brx"]
RTL = {"ur", "sd", "ks", "ar"}


def _catalogue():
    # P51-PERF-MOBILE lazy split: English stays eager in
    # i18n_catalogue.js, every other pack is its own lazy module.
    shared = _ROOT / "mainfiles/frontend/js/shared"
    packs = {}
    en_src = (shared / "i18n_catalogue.js").read_text(encoding="utf-8")
    en_body = re.search(r"export const EN = \{\n(.*?)\n\};", en_src, re.S).group(1)
    packs["en"] = {k: json.loads(v) for k, v in
                   re.findall(r'^  "([^"]+)": ("(?:[^"\\]|\\.)*"),', en_body, re.M)}
    for pack_file in sorted((shared / "i18n_packs").glob("*.js")):
        body = pack_file.read_text(encoding="utf-8")
        packs[pack_file.stem] = {k: json.loads(v) for k, v in
                                 re.findall(r'^  "([^"]+)": ("(?:[^"\\]|\\.)*"),', body, re.M)}
    return packs


def _registry():
    src = (_ROOT / "mainfiles/frontend/js/shared/i18n_languages.js").read_text(encoding="utf-8")  # FIX43-D lazy registry
    rows = re.findall(
        r"\{ code: '(\w+)', native: '([^']+)', english: '([^']+)', script: '(\w+)',"
        r" dir: '(\w+)', locale: '([\w-]+)', scheduled: (true|false) \}", src)
    return {r[0]: {"native": r[1], "english": r[2], "script": r[3],
                   "dir": r[4], "locale": r[5], "scheduled": r[6] == "true"}
            for r in rows}


def test_all_22_scheduled_languages_present_with_native_names():
    reg = _registry()
    scheduled = [c for c, m in reg.items() if m["scheduled"]]
    assert sorted(scheduled) == sorted(SCHEDULED)
    assert len(scheduled) == 22
    for code in SCHEDULED:
        assert reg[code]["native"] and reg[code]["english"]
        # Native name is in a non-Latin script (not a transliteration).
        assert any(ord(ch) > 0x250 for ch in reg[code]["native"]), code


def test_full_packs_translate_entire_catalogue():
    packs = _catalogue()
    keys = set(packs["en"])
    assert len(keys) >= 130
    for code in FULL:
        assert set(packs[code]) == keys, (code, keys ^ set(packs[code]))
        assert all(v.strip() for v in packs[code].values()), code


def test_core_packs_cover_greeting_welcome_nav_and_stay_partial():
    packs = _catalogue()
    keys = set(packs["en"])
    for code in CORE:
        assert {"greeting", "welcome_title", "welcome_sub", "new_chat",
                "settings", "search", "language", "choose_language"} <= set(packs[code]), code
        assert set(packs[code]) < keys, code  # honest partial, not fake-full


def test_placeholders_match_english():
    packs = _catalogue()
    for code, pack in packs.items():
        for key, value in pack.items():
            assert set(re.findall(r"\{(\w+)\}", value)) == \
                set(re.findall(r"\{(\w+)\}", packs["en"][key])), (code, key)


def test_greetings_are_native():
    packs = _catalogue()
    expected = {"hi": "नमस्ते", "bn": "নমস্কার", "ta": "வணக்கம்", "te": "నమస్కారం",
                "mr": "नमस्कार", "gu": "નમસ્તે", "kn": "ನಮಸ್ಕಾರ", "ml": "നമസ്കാരം",
                "pa": "ਸਤਿ ਸ੍ਰੀ ਅਕਾਲ", "or": "ନମସ୍କାର", "as": "নমস্কাৰ", "sat": "ᱡᱚᱦᱟᱨ"}
    for code, greeting in expected.items():
        assert packs[code]["greeting"] == greeting, code


def test_rtl_languages_are_urdu_sindhi_kashmiri_arabic():
    reg = _registry()
    assert {c for c, m in reg.items() if m["dir"] == "rtl"} == RTL


def test_settings_options_and_backend_table_cover_all_languages():
    from backend.schema_migration import SETTINGS_TABLE
    codes = ["en"] + SCHEDULED + ["ar", "es"]
    # Registry order: en, 12 full scheduled, 10 core scheduled, ar, es.
    assert SETTINGS_TABLE["language"]["options"] == codes
    assert SETTINGS_TABLE["replyLanguage"]["options"] == ["auto", "follow"] + codes
    schema = (_ROOT / "mainfiles/frontend/js/shared/settings_schema.js").read_text(encoding="utf-8")
    for code in codes:
        assert f"{{ v: '{code}'" in schema, code


def test_picker_and_surfaces_are_wired():
    i18n = (_ROOT / "mainfiles/frontend/js/shared/i18n.js").read_text(encoding="utf-8")
    picker = (_ROOT / "mainfiles/frontend/js/shared/i18n_picker.js").read_text(encoding="utf-8")
    for needle in ("renderLanguagePicker", "packCoverage"):
        assert needle in picker, needle
    for needle in ("resolveInitialLang",
                   "sangam:language", "Intl.PluralRules", "Intl.NumberFormat",
                   "Intl.DateTimeFormat", "data-script", "effectiveReplyLanguage"):
        assert needle in i18n, needle
    page = (_ROOT / "mainfiles/frontend/js/features/settings/settings_page.js").read_text(encoding="utf-8")
    assert "renderLanguageSection" in page and "'language'" in page
    section = (_ROOT / "mainfiles/frontend/js/features/settings/language_section.js").read_text(encoding="utf-8")
    assert "renderLanguagePicker" in section and "setSetting('language'" in section
    html = (_ROOT / "mainfiles/frontend/index.html").read_text(encoding="utf-8")
    assert html.count("data-i18n") >= 70
    for key in ("welcome_title", "message_sangam", "new_chat", "sign_out", "username"):
        assert 'data-i18n' in html and key in html, key
    css = (_ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
    for script in ("devanagari", "bengali", "tamil", "telugu", "kannada",
                   "malayalam", "gujarati", "gurmukhi", "odia", "nastaliq", "olchiki"):
        assert f'html[data-script="{script}"]' in css, script
    assert "fonts.googleapis" not in css  # offline-first, no CDN


def test_reply_language_follow_in_backend():
    src = (_ROOT / "mainfiles/backend/api_routes/chat_stream_routes.py").read_text(encoding="utf-8")
    assert '_reply_lang == "follow"' in src
    for code in SCHEDULED:
        assert f'"{code}":' in src, code


def test_i18n_runtime_behaviour_in_node(tmp_path):
    node = shutil.which("node")
    if not node:
        import pytest
        pytest.skip("node not available")
    script = tmp_path / "check.mjs"
    i18n_path = (_ROOT / "mainfiles/frontend/js/shared/i18n.js").as_posix()
    picker_path = (_ROOT / "mainfiles/frontend/js/shared/i18n_picker.js").as_posix()
    script.write_text(f"""
const store = new Map();
globalThis.localStorage = {{
  getItem: (k) => store.get(k) ?? null,
  setItem: (k, v) => store.set(k, String(v)),
}};
const attrs = {{}};
globalThis.document = {{
  documentElement: {{ setAttribute: (k, v) => {{ attrs[k] = v; }} }},
  querySelectorAll: () => [],
  dispatchEvent: () => true,
}};
globalThis.CustomEvent = class {{ constructor(type, init) {{ this.type = type; this.detail = init?.detail; }} }};
const m = await import('file://{i18n_path}');
const assert = (cond, msg) => {{ if (!cond) throw new Error(msg); }};
// Fallback chain: core pack translates greeting, rest falls back to English.
m.setLang('sat'); await m.ensureLang('sat');
assert(m.t('greeting') === 'ᱡᱚᱦᱟᱨ', 'santali greeting');
assert(m.t('cat_general') === 'General', 'english fallback');
assert(m.t('no_such_key') === 'no_such_key', 'key fallback');
// Full pack + interpolation + plural.
m.setLang('hi'); await m.ensureLang('hi');
assert(m.t('new_chat') === 'नई चैट', 'hindi new_chat');
assert(m.t('chats_count', {{ count: 1 }}) === '१ चैट' || m.t('chats_count', {{ count: 1 }}).includes('चैट'), 'plural one');
assert(m.t('partly_translated', {{ percent: 27 }}).includes('27'), 'interpolation');
// RTL + lang/dir/script attributes + local persistence.
m.setLang('ur'); await m.ensureLang('ur');
assert(m.isRtl() && attrs.dir === 'rtl' && attrs.lang === 'ur-IN' && attrs['data-script'] === 'nastaliq', 'urdu rtl');
assert(store.get('sangam:language') === 'ur', 'local persistence');
m.setLang('ks'); await m.ensureLang('ks');
assert(attrs.dir === 'rtl', 'kashmiri rtl');
m.setLang('ta'); await m.ensureLang('ta');
assert(attrs.dir === 'ltr' && attrs.lang === 'ta-IN', 'tamil ltr');
// Coverage honesty.
const picker = await import('file://{picker_path}');
const cov = picker.packCoverage();
assert(cov.hi.percent === 100 && cov.ta.percent === 100 && cov.ur.percent === 100, 'full coverage');
assert(cov.sat.percent < 50 && cov.mni.percent < 50, 'core coverage honest');
// Initial-language precedence: account > device > browser.
store.set('sangam:language', 'bn');
assert(m.resolveInitialLang('ta', ['hi-IN']) === 'ta', 'account wins');
assert(m.resolveInitialLang('en', ['hi-IN']) === 'bn', 'device choice before sign-in wins over default');
store.delete('sangam:language');
assert(m.resolveInitialLang('en', ['ml-IN', 'en']) === 'ml', 'browser scheduled language');
assert(m.resolveInitialLang(null, ['fr-FR']) === 'en', 'english last resort');
// Label overrides still win; reply-language follow; Intl formatting.
m.setLang('hi'); await m.ensureLang('hi');
m.setLabelOverrides(JSON.stringify({{ new_chat: 'मेरी चैट' }}));
assert(m.t('new_chat') === 'मेरी चैट', 'label override wins');
m.setLabelOverrides('{{}}');
assert(m.effectiveReplyLanguage('follow', 'ta') === 'ta', 'reply follows ui');
assert(m.effectiveReplyLanguage('auto', 'ta') === 'auto', 'reply auto kept');
assert(typeof m.formatNumber(1234567) === 'string' && m.formatNumber(1234567).length > 4, 'number format');
assert(m.formatDate(new Date('2026-12-12T00:00:00Z')).length > 4, 'date format');
assert(m.speechLocale('pa') === 'pa-IN', 'speech locale');
console.log('i18n runtime OK');
""", encoding="utf-8")
    out = subprocess.run([node, str(script)], check=False, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    assert "i18n runtime OK" in out.stdout
