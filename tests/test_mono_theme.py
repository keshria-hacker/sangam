"""Check the initial HTML palette and the hydrated appearance together."""
import json
from pathlib import Path

from tests.workspace_browser import shell

FRONTEND = Path(__file__).resolve().parents[1] / "mainfiles/frontend"


def test_mono_first_paint_and_cached_choices():
    manifest = json.loads((FRONTEND / "manifest.json").read_text(encoding="utf-8"))
    mono = manifest["background_color"]
    with shell(390, 844) as page:
        def palette():
            return page.evaluate("""() => {
                const root = document.documentElement;
                const css = getComputedStyle(root);
                return [css.getPropertyValue('--bg-base').trim(),
                        css.getPropertyValue('--accent').trim(),
                        document.querySelector('meta[name="theme-color"]').content];
            }""")

        for saved, base, accent in (
            (None, mono, "#101010"),
            ({"theme": "light", "accentColor": "amber"}, "#F3EDE0", "#8A4B12"),
            ({"theme": "dark"}, "#1C1A17", "#DFA66B"),
            ({"theme": "mono", "accentColor": "blue"}, mono, "#255C9E"),
            ({"theme": "mono", "accentColor": "auto"}, mono, "#101010"),
        ):
            if saved:
                page.evaluate("""s => localStorage.setItem(
                    'sangam:settings-cache:local:test', JSON.stringify(s))""", saved)
                page.reload()
            assert palette() == [base, accent, base]
            page.evaluate("""async () => {
                const a = await import('/js/features/settings/appearance.js');
                a.applyAppearance();
                a.applyPreferences();
            }""")
            assert palette() == [base, accent, base]
            if saved is None:
                assert page.locator("body").get_attribute("data-pref-chat-background") == "none"
                assert page.locator("[data-theme-toggle]").first.get_attribute(
                    "aria-label") == "Change theme (now Mono)"


def test_ready_looks_restore_mono_and_paper():
    with shell(1280, 800) as page:
        page.evaluate("""async () => {
            document.getElementById('authOverlay').remove();
            document.querySelector('.app-shell').remove();
            document.querySelector('#surfaceStyles').media = 'all';
            const a = await import('/js/features/settings/appearance.js');
            a.initAppearance();
            const studio = await import('/js/features/settings/theme_tokens.js');
            const panel = document.createElement('div');
            document.body.append(panel);
            studio.renderThemeTokensSection(panel);
        }""")
        assert page.locator('[data-theme-preset="mono"]').get_attribute("aria-pressed") == "true"
        for preset, theme, accent, artwork, welcome in (
            ("paper-light", "light", "amber", "scene-lotus-dawn", "chalk"),
            ("mono", "mono", "auto", "none", "motif"),
        ):
            page.locator(f'[data-theme-preset="{preset}"]').click()
            assert page.evaluate("""async () => {
                const {getSetting} = await import('/js/shared/settings_store.js');
                return ['theme', 'accentColor', 'chatBackground', 'welcomeArt'].map(getSetting);
            }""") == [theme, accent, artwork, welcome]
            assert page.locator(f'[data-theme-preset="{preset}"]').get_attribute("aria-pressed") == "true"


def test_mono_text_controls_and_custom_focus_contrast():
    with shell(1280, 800) as page:
        ratios = page.evaluate("""async () => {
            const {applyThemeTokens, contrastRatio, parseColorToRgb} =
                await import('/js/shared/theme_tokens.js');
            const css = getComputedStyle(document.documentElement);
            const rgb = key => parseColorToRgb(css.getPropertyValue('--' + key).trim()).slice(0, 3);
            const grounds = ['bg-base', 'bg-surface', 'bg-elevated', 'bg-active'].map(rgb);
            const minimum = key => Math.min(...grounds.map(g => contrastRatio(rgb(key), g)));
            const text = ['text-primary', 'text-secondary', 'text-tertiary'].map(minimum);
            const button = contrastRatio(rgb('accent'), rgb('on-accent'));
            const field = minimum('border-control');
            applyThemeTokens('{"--accent":"#FCFCFC"}');
            return {text, button, field, focus: minimum('focus-ring')};
        }""")
        assert min(*ratios["text"], ratios["button"]) >= 4.5, ratios
        assert min(ratios["field"], ratios["focus"]) >= 3, ratios
