"""test_theme_tokens_derivation — FIN-1 accent auto-derivation + AA guard (D-FIN-1-2/3).

Runs the real `shared/theme_tokens.js` in Node (same pattern as
test_frontend_response_controller.py): derivation math, the WCAG AA
guarantee over an accent sweep, rgb()/hsl() input forms, translucent
accents, and `applyThemeTokens` behaviour behind a minimal DOM shim.

Non-vacuous: every test imports names that do not exist on the stashed
baseline (`deriveAccentTokens`, `contrastRatio`, `parseColorToRgb`),
so the file fails at collection there.
"""
from __future__ import annotations

import json
import subprocess
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE_URL = (ROOT / "mainfiles/frontend/js/shared/theme_tokens.js").as_uri()


class ThemeTokensDerivationTests(unittest.TestCase):
    def _run(self, body: str):
        script = textwrap.dedent(f"""
            import {{ {', '.join([
                'THEME_TOKENS', 'deriveAccentTokens', 'deriveAccentSoft',
                'deriveOnAccent', 'contrastRatio', 'parseColorToRgb',
                'validateThemeTokens', 'applyThemeTokens', 'clearThemeTokens',
            ])} }} from {json.dumps(MODULE_URL)};
            {body}
        """)
        result = subprocess.run(
            ["node", "--input-type=module", "-e", script],
            cwd=ROOT, capture_output=True, text=True, check=True,
        )
        return json.loads(result.stdout)

    def test_token_count_is_50(self):
        # FIX11-UI added --border-control (field boundary, WCAG 1.4.11).
        count = self._run("console.log(JSON.stringify(THEME_TOKENS.length));")
        self.assertEqual(count, 50)

    def test_house_accents_derive_calibrated_values(self):
        """D-FIN-1-2 calibration: light #96501A / dark #D99A62."""
        out = self._run("""
            console.log(JSON.stringify({
              light: deriveAccentTokens('#96501A', false),
              dark: deriveAccentTokens('#D99A62', true),
            }));
        """)
        self.assertEqual(out["light"], {"accentSoft": "#6B3912", "onAccent": "#FFFFFF"})
        self.assertEqual(out["dark"], {"accentSoft": "#E3B48B", "onAccent": "#000000"})

    def test_on_accent_always_clears_aa(self):
        """D-FIN-1-3: best of black/white vs any accent is >= 4.5:1."""
        worst = self._run("""
            let worst = 99, worstAccent = '';
            for (let r = 0; r < 256; r += 17)
              for (let g = 0; g < 256; g += 17)
                for (let b = 0; b < 256; b += 17) {
                  const on = deriveOnAccent([r, g, b]);
                  const ratio = contrastRatio([r, g, b], on === '#FFFFFF' ? [255,255,255] : [0,0,0]);
                  if (ratio < worst) { worst = ratio; worstAccent = '#' + [r,g,b].map((v) => v.toString(16).padStart(2,'0')).join(''); }
                }
            console.log(JSON.stringify({worst, worstAccent}));
        """)
        self.assertGreaterEqual(worst["worst"], 4.5)

    def test_rgb_and_hsl_forms_derive_like_hex(self):
        out = self._run("""
            console.log(JSON.stringify({
              rgb: deriveAccentTokens('rgb(150, 80, 26)', false),
              hsl: deriveAccentTokens('hsl(26, 70%, 35%)', false),
              hex: deriveAccentTokens('#96501A', false),
            }));
        """)
        self.assertEqual(out["rgb"], out["hex"])
        # hsl(26, 70%, 35%) is #96501A rounded to whole percents, so the
        # input accent differs by a rounding step and so does the soft.
        self.assertEqual(out["hsl"]["onAccent"], "#FFFFFF")
        self.assertEqual(out["hsl"]["accentSoft"], "#6D3A13")

    def test_translucent_accent_skips_derivation(self):
        out = self._run("""
            console.log(JSON.stringify({
              rgba: deriveAccentTokens('rgba(150, 80, 26, 0.5)', false),
              hex8: deriveAccentTokens('#96501A80', false),
              bad: deriveAccentTokens('not-a-color', false),
            }));
        """)
        self.assertIsNone(out["rgba"])
        self.assertIsNone(out["hex8"])
        self.assertIsNone(out["bad"])

    def test_parse_color_round_trips(self):
        out = self._run("""
            console.log(JSON.stringify({
              hex3: parseColorToRgb('#abc'),
              hex8: parseColorToRgb('#11223344'),
              rgb: parseColorToRgb('rgb(1, 2, 3)'),
              hsl: parseColorToRgb('hsl(0, 100%, 50%)'),
            }));
        """)
        self.assertEqual(out["hex3"], [170, 187, 204, 1])
        self.assertEqual(out["hex8"][3], 68 / 255)
        self.assertEqual(out["rgb"], [1, 2, 3, 1])
        self.assertEqual(out["hsl"], [255, 0, 0, 1])

    def test_apply_derives_only_unset_tokens_and_rgb_follows_any_form(self):
        out = self._run("""
            const props = new Map();
            let theme = 'light';
            globalThis.document = { documentElement: {
              getAttribute: (n) => n === 'data-theme' ? theme : null,
              style: {
                setProperty: (k, v) => props.set(k, v),
                removeProperty: (k) => props.delete(k),
                getPropertyValue: (k) => props.get(k) ?? '',
              },
            }};
            // Accent only: soft + on-accent derived, rgb follows.
            applyThemeTokens(JSON.stringify({'--accent': '#2F6FB3'}));
            const derivedOnly = Object.fromEntries(props);
            // Explicit soft wins; on-accent still derived.
            applyThemeTokens(JSON.stringify({'--accent': '#2F6FB3', '--accent-soft': '#7A4212'}));
            const explicitWins = Object.fromEntries(props);
            // rgb() accent: rgb follows the parsed form, soft still derived.
            applyThemeTokens(JSON.stringify({'--accent': 'rgb(47, 111, 179)'}));
            const rgbForm = Object.fromEntries(props);
            // Dark theme: soft lightens instead of darkening.
            theme = 'dark';
            applyThemeTokens(JSON.stringify({'--accent': '#2F6FB3'}));
            const darkTheme = Object.fromEntries(props);
            // No accent: no derivation at all.
            applyThemeTokens(JSON.stringify({'--bg-base': '#111111'}));
            const noAccent = Object.fromEntries(props);
            clearThemeTokens();
            console.log(JSON.stringify({derivedOnly, explicitWins, rgbForm, darkTheme, noAccent, cleared: props.size}));
        """)
        self.assertEqual(out["derivedOnly"]["--accent"], "#2F6FB3")
        self.assertEqual(out["derivedOnly"]["--accent-soft"], "#24568B")
        self.assertEqual(out["derivedOnly"]["--on-accent"], "#FFFFFF")
        self.assertEqual(out["derivedOnly"]["--accent-rgb"], "47, 111, 179")
        self.assertEqual(out["explicitWins"]["--accent-soft"], "#7A4212")
        self.assertEqual(out["explicitWins"]["--on-accent"], "#FFFFFF")
        self.assertEqual(out["rgbForm"]["--accent-rgb"], "47, 111, 179")
        self.assertEqual(out["rgbForm"]["--accent-soft"], "#24568B")
        self.assertEqual(out["darkTheme"]["--accent-soft"], "#4688CF")
        self.assertEqual(out["darkTheme"]["--on-accent"], "#FFFFFF")
        self.assertNotIn("--accent-soft", out["noAccent"])
        self.assertNotIn("--on-accent", out["noAccent"])
        self.assertNotIn("--accent-rgb", out["noAccent"])
        self.assertEqual(out["cleared"], 0)

    def test_js_validator_agrees_on_new_tokens(self):
        out = self._run("""
            console.log(JSON.stringify({
              ok: validateThemeTokens({'--bg-elevated-3': '#DED7C8', '--radius-pill': '999px'}).ok,
              bad: validateThemeTokens({'--hljs-keyword': '#d73a49'}).ok,
              wrongKind: validateThemeTokens({'--radius-xs': '#fff'}).ok,
            }));
        """)
        self.assertTrue(out["ok"])
        self.assertFalse(out["bad"])
        self.assertFalse(out["wrongKind"])


if __name__ == "__main__":
    unittest.main()
