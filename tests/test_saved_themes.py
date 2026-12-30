"""test_saved_themes — FIN-2 named saved themes + import/export + gate-8 contrast probe.

The `savedThemes` JSON-string setting validates its parsed content,
mirroring the frontend module `shared/saved_themes.js`: an invalid
store is a 422 on PUT (nothing stored) and resets to the empty envelope
on read-migration. The drift test pins the two sides key-for-key on a
matrix of valid and invalid JSON strings.

Non-vacuous: every test imports names that do not exist on the stashed
baseline (`validate_saved_themes`, `shared/saved_themes.js`), so the
file fails at collection there.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(ROOT / "mainfiles")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

os.environ["TEST_MODE"] = "1"
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite://")
from cryptography.fernet import Fernet  # noqa: E402

os.environ.setdefault("MASTER_KEY", Fernet.generate_key().decode())

import pytest  # noqa: E402
from backend.schema_migration import (  # noqa: E402
    SETTINGS_TABLE,
    migrate_settings,
    validate_saved_themes,
    validate_setting_value,
)

MODULE_URL = (ROOT / "mainfiles/frontend/js/shared/saved_themes.js").as_uri()

GOOD_THEME = {"id": "t1", "name": "Ocean", "theme": "dark", "tokens": {"--accent": "#2F6FB3"}}
GOOD_STORE = {"version": 1, "themes": [GOOD_THEME]}


def _good_store_json() -> str:
    return json.dumps(GOOD_STORE)


class TestValidateSavedThemesPython(unittest.TestCase):
    def test_default_value_is_valid(self):
        assert validate_saved_themes(SETTINGS_TABLE["savedThemes"]["default"]) is True

    def test_empty_store_and_empty_theme_valid(self):
        assert validate_saved_themes('{"version":1,"themes":[]}') is True
        assert validate_saved_themes(json.dumps(
            {"version": 1, "themes": [{"id": "a", "name": "N", "theme": "light", "tokens": {}}]})) is True

    def test_good_store_valid(self):
        assert validate_saved_themes(_good_store_json()) is True

    def test_not_json_or_not_object(self):
        for bad in ("not json", "[]", "42", "", None, 42):
            assert validate_saved_themes(bad) is False, bad

    def test_unknown_store_field_refused(self):
        store = dict(GOOD_STORE, surprise=True)
        assert validate_saved_themes(json.dumps(store)) is False

    def test_unknown_theme_field_refused(self):
        theme = dict(GOOD_THEME, surprise=True)
        assert validate_saved_themes(json.dumps({"version": 1, "themes": [theme]})) is False

    def test_bad_version_refused(self):
        assert validate_saved_themes('{"version":2,"themes":[]}') is False
        assert validate_saved_themes('{"themes":[]}') is False

    def test_duplicate_name_case_insensitive_refused(self):
        other = dict(GOOD_THEME, id="t2", name="oCeAn")
        assert validate_saved_themes(json.dumps({"version": 1, "themes": [GOOD_THEME, other]})) is False

    def test_duplicate_id_refused(self):
        other = dict(GOOD_THEME, name="Other")
        assert validate_saved_themes(json.dumps({"version": 1, "themes": [GOOD_THEME, other]})) is False

    def test_name_rules(self):
        for name in ("", "   ", "x" * 65, 42, None):
            theme = dict(GOOD_THEME, name=name)
            assert validate_saved_themes(json.dumps({"version": 1, "themes": [theme]})) is False, name

    def test_id_rules(self):
        for theme_id in ("", "has space", "a" * 65, 42):
            theme = dict(GOOD_THEME, id=theme_id)
            assert validate_saved_themes(json.dumps({"version": 1, "themes": [theme]})) is False, theme_id

    def test_mode_rules(self):
        for mode in ("sepia", "", None, "DARK"):
            theme = dict(GOOD_THEME, theme=mode)
            assert validate_saved_themes(json.dumps({"version": 1, "themes": [theme]})) is False, mode

    def test_accent_field_rules_fin3(self):
        """FIN-3 (D-FIN-3-4): the optional accent preset name."""
        # Missing accent stays valid — every FIN-2 theme lacks it.
        assert validate_saved_themes(_good_store_json()) is True
        # Each preset name is valid and survives migration untouched.
        for preset in ("amber", "blue", "teal"):
            theme = dict(GOOD_THEME, accent=preset)
            store = json.dumps({"version": 1, "themes": [theme]})
            assert validate_saved_themes(store) is True, preset
            migrated, _ = migrate_settings({"savedThemes": store})
            assert json.loads(migrated["savedThemes"])["themes"][0]["accent"] == preset
        # A present accent must be a known preset name.
        for bad in ("sepia", "", "#2F6FB3", 42, None, "BLUE"):
            theme = dict(GOOD_THEME, accent=bad)
            assert validate_saved_themes(
                json.dumps({"version": 1, "themes": [theme]})) is False, bad

    def test_token_rules_mirror_custom_theme_tokens(self):
        bad_token = dict(GOOD_THEME, tokens={"--hljs-keyword": "#d73a49"})
        assert validate_saved_themes(json.dumps({"version": 1, "themes": [bad_token]})) is False
        bad_value = dict(GOOD_THEME, tokens={"--accent": "red"})
        assert validate_saved_themes(json.dumps({"version": 1, "themes": [bad_value]})) is False
        good = dict(GOOD_THEME, tokens={"--radius-pill": "999px", "--bg-elevated-3": "#DED7C8"})
        assert validate_saved_themes(json.dumps({"version": 1, "themes": [good]})) is True

    def test_theme_cap_50(self):
        themes = [{"id": f"t{i}", "name": f"T{i}", "theme": "dark", "tokens": {}} for i in range(51)]
        assert validate_saved_themes(json.dumps({"version": 1, "themes": themes})) is False
        assert validate_saved_themes(json.dumps(
            {"version": 1, "themes": themes[:50]})) is True

    def test_setting_value_and_migration(self):
        assert validate_setting_value("savedThemes", _good_store_json()) is True
        assert validate_setting_value("savedThemes", '{"version":1,"themes":[{"id":"x"}]}') is False
        migrated, report = migrate_settings({"savedThemes": "not json"})
        assert migrated["savedThemes"] == SETTINGS_TABLE["savedThemes"]["default"]
        assert "savedThemes" in report["reset_keys"]
        migrated, _ = migrate_settings({"savedThemes": _good_store_json()})
        assert json.loads(migrated["savedThemes"]) == GOOD_STORE


class TestSavedThemesJs(unittest.TestCase):
    def _run(self, body: str):
        script = textwrap.dedent(f"""
            import {{ {', '.join([
                'SAVED_THEMES_DEFAULT', 'MAX_SAVED_THEMES',
                'validateSavedThemes', 'parseStoredSavedThemes',
                'validateThemeImport', 'parseThemeImport',
                'themeExportObject', 'checkThemeContrastPairs',
                'checkSavedThemeContrast', 'colorToPickerHex',
                'newSavedThemeId',
            ])} }} from {json.dumps(MODULE_URL)};
            {body}
        """)
        result = subprocess.run(
            ["node", "--input-type=module", "-e", script],
            cwd=ROOT, capture_output=True, text=True, check=True,
        )
        return json.loads(result.stdout)

    def test_default_parses_to_empty_store(self):
        out = self._run("""
            console.log(JSON.stringify({
              parsed: parseStoredSavedThemes(SAVED_THEMES_DEFAULT),
              blank: parseStoredSavedThemes(''),
              bad: parseStoredSavedThemes('not json'),
            }));
        """)
        assert out["parsed"] == {"ok": True, "store": {"version": 1, "themes": []}}
        assert out["blank"]["ok"] is True
        assert out["bad"]["ok"] is False
        assert "valid JSON" in out["bad"]["error"]

    def test_validate_names_errors(self):
        out = self._run("""
            const good = {version: 1, themes: [{id: 't1', name: 'Ocean', theme: 'dark', tokens: {'--accent': '#2F6FB3'}}]};
            const dupName = {version: 1, themes: [
              {id: 't1', name: 'Ocean', theme: 'dark', tokens: {}},
              {id: 't2', name: 'oCeAn', theme: 'dark', tokens: {}}]};
            const extraField = {version: 1, themes: [{id: 't1', name: 'Ocean', theme: 'dark', tokens: {}, nope: 1}]};
            const extraStore = {version: 1, themes: [], nope: 1};
            const badToken = {version: 1, themes: [{id: 't1', name: 'Ocean', theme: 'dark', tokens: {'--nope': '#fff'}}]};
            console.log(JSON.stringify({
              good: validateSavedThemes(good),
              dupName: validateSavedThemes(dupName),
              extraField: validateSavedThemes(extraField),
              extraStore: validateSavedThemes(extraStore),
              badToken: validateSavedThemes(badToken),
              badVersion: validateSavedThemes({version: 2, themes: []}),
            }));
        """)
        assert out["good"]["ok"] is True
        assert out["dupName"]["error"] == "Duplicate saved theme name: oCeAn."
        assert out["extraField"]["error"] == "Unknown saved-theme field: nope."
        assert out["extraStore"]["error"] == "Unknown saved-themes field: nope."
        assert out["badToken"]["error"] == "Unknown theme token: --nope."
        assert "Unsupported saved-themes version" in out["badVersion"]["error"]

    def test_import_rejects_unknown_field_and_accepts_valid(self):
        out = self._run("""
            const extra = {kind: 'sangam-theme', version: 1, name: 'Bad', theme: 'dark', tokens: {}, surprise: true};
            const wrongKind = {kind: 'other', version: 1, name: 'Bad', theme: 'dark', tokens: {}};
            const valid = {kind: 'sangam-theme', version: 1, name: 'Imported', theme: 'light', tokens: {'--accent': '#2F6FB3'}};
            const exported = themeExportObject({name: 'Ocean', theme: 'dark', tokens: {'--accent': '#2F6FB3'}});
            console.log(JSON.stringify({
              extra: validateThemeImport(extra),
              wrongKind: validateThemeImport(wrongKind),
              valid: validateThemeImport(valid),
              exported,
              roundTrip: validateThemeImport(exported).ok,
              badJson: parseThemeImport('{oops'),
            }));
        """)
        assert out["extra"]["error"] == "Unknown theme field: surprise."
        assert out["wrongKind"]["error"] == 'Theme import kind must be "sangam-theme".'
        assert out["valid"]["ok"] is True
        assert out["valid"]["theme"]["name"] == "Imported"
        assert out["exported"] == {"kind": "sangam-theme", "version": 1, "name": "Ocean",
                                   "theme": "dark", "tokens": {"--accent": "#2F6FB3"}}
        assert out["roundTrip"] is True
        assert out["badJson"]["ok"] is False

    def test_accent_field_fin3(self):
        """FIN-3 (D-FIN-3-4): the optional accent preset, carried or absent."""
        out = self._run("""
            const withAccent = {version: 1, themes: [{id: 't1', name: 'Ocean', theme: 'dark', tokens: {}, accent: 'blue'}]};
            const badAccent = {version: 1, themes: [{id: 't1', name: 'Ocean', theme: 'dark', tokens: {}, accent: 'sepia'}]};
            const legacy = {version: 1, themes: [{id: 't1', name: 'Ocean', theme: 'dark', tokens: {'--accent': '#2F6FB3'}}]};
            const exportedWith = themeExportObject({name: 'Ocean', theme: 'dark', tokens: {}, accent: 'teal'});
            const exportedLegacy = themeExportObject({name: 'Ocean', theme: 'dark', tokens: {}});
            const imported = validateThemeImport({kind: 'sangam-theme', version: 1, name: 'In', theme: 'light', tokens: {}, accent: 'amber'});
            const importedBad = validateThemeImport({kind: 'sangam-theme', version: 1, name: 'In', theme: 'light', tokens: {}, accent: 'red'});
            const importedLegacy = validateThemeImport({kind: 'sangam-theme', version: 1, name: 'In', theme: 'light', tokens: {}});
            console.log(JSON.stringify({
              withAccent: validateSavedThemes(withAccent),
              badAccent: validateSavedThemes(badAccent),
              legacy: validateSavedThemes(legacy),
              exportedWith,
              exportedLegacy,
              roundTripWith: validateThemeImport(exportedWith).ok,
              imported: imported.ok ? imported.theme : imported,
              importedBad,
              importedLegacy: importedLegacy.ok ? importedLegacy.theme : importedLegacy,
            }));
        """)
        assert out["withAccent"]["ok"] is True
        assert out["withAccent"]["store"]["themes"][0]["accent"] == "blue"
        assert out["badAccent"]["error"] == 'Saved theme "accent" must be one of auto, amber, blue, teal, leaf, plum, clay.'
        # A FIN-2 theme (no accent) normalises without the field.
        assert out["legacy"]["ok"] is True
        assert "accent" not in out["legacy"]["store"]["themes"][0]
        assert out["exportedWith"]["accent"] == "teal"
        assert "accent" not in out["exportedLegacy"]
        assert out["roundTripWith"] is True
        assert out["imported"]["accent"] == "amber"
        assert out["importedBad"]["error"] == 'Saved theme "accent" must be one of auto, amber, blue, teal, leaf, plum, clay.'
        assert "accent" not in out["importedLegacy"]

    def test_picker_hex_conversion(self):
        out = self._run("""
            console.log(JSON.stringify({
              hex: colorToPickerHex('#2F6FB3'),
              short: colorToPickerHex('#abc'),
              rgb: colorToPickerHex('rgb(47, 111, 179)'),
              hsl: colorToPickerHex('hsl(0, 100%, 50%)'),
              alpha: colorToPickerHex('rgba(47, 111, 179, 0.5)'),
              bad: colorToPickerHex('red'),
            }));
        """)
        assert out["hex"] == "#2F6FB3"
        assert out["short"] == "#AABBCC"
        assert out["rgb"] == "#2F6FB3"
        assert out["hsl"] == "#FF0000"
        assert out["alpha"] == "#2F6FB3"  # picker holds the opaque equivalent
        assert out["bad"] is None

    def test_ids_are_unique(self):
        out = self._run("""
            const ids = new Set([newSavedThemeId(), newSavedThemeId(), newSavedThemeId()]);
            console.log(JSON.stringify({unique: ids.size}));
        """)
        assert out["unique"] == 3

    def test_contrast_probe_derived_pairs_always_pass(self):
        """Gate item 8 (D-FIN-2-3): a derived on-accent always clears AA."""
        out = self._run("""
            const probes = [];
            for (let r = 0; r < 256; r += 51)
              for (let g = 0; g < 256; g += 51)
                for (let b = 0; b < 256; b += 51) {
                  const hex = '#' + [r,g,b].map((v) => v.toString(16).padStart(2,'0')).join('');
                  const [p] = checkThemeContrastPairs({accent: hex});
                  probes.push({hex, ratio: p.ratio, passes: p.passes, derived: p.derived});
                }
            const worst = probes.reduce((a, p) => p.ratio < a.ratio ? p : a, probes[0]);
            console.log(JSON.stringify({count: probes.length, worst, allPass: probes.every((p) => p.passes)}));
        """)
        assert out["count"] == 216
        assert out["allPass"] is True
        assert out["worst"]["ratio"] >= 4.5
        assert out["worst"]["derived"] is True

    def test_contrast_probe_catches_explicit_low_pairs(self):
        out = self._run("""
            console.log(JSON.stringify({
              same: checkThemeContrastPairs({accent: '#2F6FB3', onAccent: '#2F6FB3'}),
              good: checkThemeContrastPairs({accent: '#2F6FB3', onAccent: '#FFFFFF'}),
              textBad: checkThemeContrastPairs({textPrimary: '#888888', bgBase: '#FFFFFF'}),
              textGood: checkThemeContrastPairs({textPrimary: '#111111', bgBase: '#FFFFFF'}),
              saved: checkSavedThemeContrast({name: 'Bad'}, {accent: '#2F6FB3', onAccent: '#2F6FB3'}),
              skipped: checkThemeContrastPairs({}),
            }));
        """)
        assert out["same"][0]["ratio"] == 1.0
        assert out["same"][0]["passes"] is False
        assert out["same"][0]["derived"] is False
        assert out["good"][0]["passes"] is True
        assert out["textBad"][0]["pair"] == "text"
        assert out["textBad"][0]["passes"] is False
        assert out["textGood"][0]["passes"] is True
        assert out["saved"]["passes"] is False
        assert out["saved"]["theme"] == "Bad"
        assert out["skipped"] == []


# ----------------------------------------------------------------------------
# Drift: JS and Python must agree on every JSON string in the matrix.
# ----------------------------------------------------------------------------
DRIFT_CASES = [
    '{"version":1,"themes":[]}',
    '{"version":1,"themes":[{"id":"t1","name":"Ocean","theme":"dark","tokens":{"--accent":"#2F6FB3"}}]}',
    '{"version":1,"themes":[{"id":"t1","name":"Ocean","theme":"dark","tokens":{},"accent":"blue"}]}',
    '{"version":1,"themes":[{"id":"t1","name":"Ocean","theme":"dark","tokens":{},"accent":"sepia"}]}',
    '{"version":1,"themes":[{"id":"t1","name":"Ocean","theme":"dark","tokens":{},"accent":null}]}',
    '{"version":1,"themes":[{"id":"t1","name":"Ocean","theme":"dark","tokens":{"--radius-pill":"999px"}}]}',
    '{"version":1,"themes":[{"id":"t1","name":"Ocean","theme":"contrast","tokens":{}}]}',
    'not json',
    '[]',
    '{"version":2,"themes":[]}',
    '{"version":1,"themes":[],"surprise":true}',
    '{"version":1,"themes":[{"id":"t1","name":"Ocean","theme":"dark","tokens":{},"x":1}]}',
    '{"version":1,"themes":[{"id":"t1","name":"Ocean","theme":"dark","tokens":{"--nope":"#fff"}}]}',
    '{"version":1,"themes":[{"id":"t1","name":"Ocean","theme":"dark","tokens":{"--accent":"red"}}]}',
    '{"version":1,"themes":[{"id":"t1","name":"Ocean","theme":"sepia","tokens":{}}]}',
    '{"version":1,"themes":[{"id":"t1","name":"","theme":"dark","tokens":{}}]}',
    '{"version":1,"themes":[{"id":"bad id","name":"Ocean","theme":"dark","tokens":{}}]}',
    '{"version":1,"themes":[{"id":"t1","name":"Ocean","theme":"dark","tokens":{}},{"id":"t2","name":"ocean","theme":"dark","tokens":{}}]}',
    '{"version":1,"themes":[{"id":"t1","name":"Ocean","theme":"dark","tokens":{}},{"id":"t1","name":"Other","theme":"dark","tokens":{}}]}',
    '{"version":1,"themes":"nope"}',
]


@pytest.mark.parametrize("stored", DRIFT_CASES)
def test_saved_themes_js_python_agree(stored: str) -> None:
    """FIN-2: validateSavedThemes (JS) == validate_saved_themes (Python)."""
    script = textwrap.dedent(f"""
        import {{ parseStoredSavedThemes }} from {json.dumps(MODULE_URL)};
        console.log(JSON.stringify(parseStoredSavedThemes({json.dumps(stored)}).ok));
    """)
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=ROOT, capture_output=True, text=True, check=True,
    )
    assert json.loads(result.stdout) is validate_saved_themes(stored), stored


if __name__ == "__main__":
    unittest.main()
