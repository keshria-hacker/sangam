"""P51B94-C: settings search plurals + plain-word dead ends.

Measured at base (probe_p51b94_c_settings audit): "sounds",
"passwords", "larger text", "increase/decrease font",
"animation(s)", "haptics", "longer/shorter replies", "custom
instructions", "tone", "translate", "search engine", "suggestions",
"folders", "attachments", "code theme", "syntax highlighting",
"word wrap", "forgot password", "image size" returned nothing;
"max tokens", "follow system", "text to speech" missed their
control. All are existing settings. No-setting words (timezone,
currency, camera, spellcheck) stay honestly empty.
"""
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
PAGE = (FE / "js/features/settings/settings_page.js").read_text(encoding="utf-8")


def _node(script):
    out = subprocess.run(["node", "--input-type=module", "-e", script],
                         cwd=ROOT, capture_output=True, text=True,
                         timeout=60, check=False)
    assert out.returncode == 0, out.stderr
    return out.stdout


def test_plural_and_punctuation_search():
    out = _node(
        "import {searchSettings, matchesSettingsQuery, settingsWordStem}"
        " from './mainfiles/frontend/js/shared/settings_schema.js';"
        "for (const q of ['sounds','haptics','font-size','dark-mode',"
        "'larger text','longer replies','custom instructions','tone',"
        "'search engine','suggestions','attachments','animation',"
        "'max tokens','image size','timezone','glass','status'])"
        " console.log(q, searchSettings(q).map((s) => s.key).join(','));"
        "console.log('stem', ['sounds','memories','glass','status','analysis']"
        ".map(settingsWordStem).join(','));"
        "console.log('folders', matchesSettingsQuery('folders', ['folder defaults']));"
        "console.log('preset-guard', matchesSettingsQuery('reset', ['preset']))")
    assert "sounds notificationSound" in out, out
    assert "haptics hapticFeedback" in out, out
    assert "font-size fontSize" in out, out
    assert "dark-mode theme" in out, out
    assert "larger text fontSize" in out, out
    assert "longer replies defaultMaxTokens" in out, out
    assert "custom instructions accountSystemPrompt" in out, out
    assert "formality" in out.split("tone ")[1].splitlines()[0], out
    assert "search engine webSearchProvider" in out, out
    assert "keepFollowUpPrompts" in out.split("suggestions ")[1].splitlines()[0], out
    assert "imageCompression" in out.split("attachments ")[1].splitlines()[0], out
    assert "animation reduceMotion" in out, out
    assert "max tokens defaultMaxTokens" in out, out
    assert "image size imageMaxWidth" in out, out
    assert "timezone \n" in out, out  # no such setting, nothing faked
    assert "stem sound,memory,glass,status,analysis" in out, out
    assert "folders true" in out, out
    assert "preset-guard false" in out, out  # P51B86-C guard kept


def test_friendly_design_controls_searchable():
    # Friendly-editor keys have no schema row; search reaches the
    # real Design control or the setting is unfindable.
    for selector in ('[data-design-font-size]', '[data-design-key="reduceMotion"]',
                     '[data-design-key="codeTheme"]', '[data-design-key="codeLinesWrap"]'):
        assert selector in PAGE, selector
    assert "code theme syntax highlighting" in PAGE
    assert "word wrap line wrap" in PAGE
    assert "follow system system theme" in PAGE
    assert "text to speech read aloud" in PAGE
    assert "forgot password reset password" in PAGE
    assert "translate translation" in PAGE


def test_unmatched_queries_do_not_crash_or_offer_unrelated_controls():
    _node("""
        import assert from 'node:assert/strict';
        import {searchSettings, matchesSettingsQuery}
          from './mainfiles/frontend/js/shared/settings_schema.js';
        for (const query of ['constructor', 'constructors', '???', '🎤', 'हिन्दी']) {
          assert.deepEqual(searchSettings(query), [], query);
          assert.equal(matchesSettingsQuery(query, ['Reset settings']), false, query);
        }
        assert.equal(matchesSettingsQuery('mic?', ['Microphone']), true);
        assert.equal(searchSettings('sounds')[0].key, 'notificationSound');
    """)


def test_search_patterns_are_bounded_by_query_size():
    _node("""
        import assert from 'node:assert/strict';
        import {searchSettings}
          from './mainfiles/frontend/js/shared/settings_schema.js';
        let compiled = 0;
        globalThis.RegExp = new Proxy(RegExp, {
          construct(target, args) {
            compiled++;
            return Reflect.construct(target, args);
          }
        });
        assert.ok(searchSettings('dark mode').length);
        assert.ok(compiled <= 10, 'compiled ' + compiled + ' patterns');
    """)
