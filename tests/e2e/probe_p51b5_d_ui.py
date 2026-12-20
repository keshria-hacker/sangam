"""P51B5-D probe: whole-look completeness (fade/Home count/hover/
floating/input-picker), custom CSS vs preset/saved whole-look truth,
reset derivation, overflow laws (1280x900 + 390x844).
Run: TMPDIR=/dev/shm/s51d ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b5_d_ui.py
"""
from __future__ import annotations
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix11_chatbox as harness
import probe_fix29_screens as f29
import probe_fix8_uiux as base
from playwright.sync_api import sync_playwright

CHECKS = []
def check(name, ok, detail=""):
    CHECKS.append((name, ok))
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}", flush=True)

LOOK = """{fade: get('fadeStreamingText'), home: get('homeRecentChats'),
  hover: get('chatHoverPreviews'), floating: get('floatingQuickActions'),
  inputSel: get('showInputSelections'), cssOn: get('customCssEnabled'),
  cssText: get('customCss')}"""

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p51b5dprobe", "password": "Probe-Test-Password-123"})
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h in [(1280, 900), (390, 844)]:
            ctx = browser.new_context(
                viewport={"width": w, "height": h},
                has_touch=w < 500, is_mobile=w < 500, service_workers="block")
            ctx.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});")
            p = ctx.new_page(); p.set_default_timeout(12000)
            p.on("pageerror", lambda e: errors.append(str(e)))
            f29.login(p, furl, "p51b5dprobe"); p.wait_for_timeout(1200)
            laws = p.evaluate("""() => ({
              stripH: document.querySelector('#tabStrip').getBoundingClientRect().height,
              composerH: document.querySelector('#composer')?.getBoundingClientRect().height,
              overflow: document.documentElement.scrollWidth - innerWidth })""")
            check(f"{w} strip/composer/overflow laws",
                  laws["stripH"] <= 51 and laws["composerH"] < 160
                  and laws["overflow"] <= 1, str(laws))
            f29.open_tool(p, "settings.models"); p.wait_for_timeout(800)
            p.locator('[data-cat="appearance"]').first.click(); p.wait_for_timeout(1200)
            if w == 1280:
                # Non-default whole-look choices + custom CSS on: Paper
                # must NOT read Current, and applying it must restore
                # every one (CSS text kept, switch off).
                preset = p.evaluate("""async () => {
                  const store = await import('/js/shared/settings_store.js');
                  const set = store.setSetting, get = store.getSetting;
                  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
                  set('fadeStreamingText', true); set('homeRecentChats', '8');
                  set('chatHoverPreviews', false);
                  set('floatingQuickActions', false);
                  set('showInputSelections', false);
                  set('customCss', '.probe-b5 { color: red; }');
                  set('customCssEnabled', true);
                  set('customThemeTokens', '{}'); await wait(900);
                  const before = document.querySelector(
                    '[data-theme-preset="paper-light"]')?.getAttribute('aria-pressed');
                  const fadeBtn = document.querySelector(
                    '[data-design-key="fadeStreamingText"][data-design-value="true"]');
                  const card = document.querySelector('[data-theme-preset="paper-light"]');
                  card.scrollIntoView(); card.focus(); card.click(); await wait(1500);
                  return { before, fadeControl: !!fadeBtn,
                    fadePressed: fadeBtn?.getAttribute('aria-pressed'),
                    after: document.querySelector(
                      '[data-theme-preset="paper-light"]')?.getAttribute('aria-pressed'),
                    look: %s }; }""" % LOOK)
                check("Paper not Current under fade/Home/hover/floating/input/CSS; apply restores all",
                      preset == {"before": "false", "fadeControl": True,
                                 "fadePressed": "true", "after": "true",
                                 "look": {"fade": False, "home": "3",
                                          "hover": True, "floating": True,
                                          "inputSel": True, "cssOn": False,
                                          "cssText": ".probe-b5 { color: red; }"}},
                      str(preset))
                # Saved theme round-trips the same keys; applying it
                # turns custom CSS off (never carries CSS itself).
                saved = p.evaluate("""async () => {
                  const store = await import('/js/shared/settings_store.js');
                  const set = store.setSetting, get = store.getSetting;
                  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
                  set('fadeStreamingText', true); set('homeRecentChats', '5');
                  set('chatHoverPreviews', false);
                  set('floatingQuickActions', false);
                  set('showInputSelections', false); await wait(700);
                  const name = document.querySelector('[data-saved-name]');
                  name.scrollIntoView(); name.value = 'B5 look';
                  document.querySelector('[data-saved-create]').click();
                  await wait(1200);
                  const stored = JSON.parse(get('savedThemes'));
                  const look = stored.themes[0]?.look || {};
                  set('fadeStreamingText', false); set('homeRecentChats', '3');
                  set('chatHoverPreviews', true);
                  set('floatingQuickActions', true);
                  set('showInputSelections', true);
                  set('customCssEnabled', true); await wait(700);
                  const apply = document.querySelector('[data-saved-apply]');
                  apply.scrollIntoView(); apply.focus(); apply.click();
                  await wait(1500);
                  return { captured: {fade: look.fadeStreamingText,
                      home: look.homeRecentChats, hover: look.chatHoverPreviews,
                      floating: look.floatingQuickActions,
                      inputSel: look.showInputSelections,
                      cssCarried: 'customCss' in look || 'customCssEnabled' in look},
                    focusApply: document.activeElement?.hasAttribute('data-saved-apply'),
                    look: %s }; }""" % LOOK)
                check("saved theme round-trips look keys, apply disables custom CSS, focus kept",
                      saved == {"captured": {"fade": True, "home": "5",
                                             "hover": False, "floating": False,
                                             "inputSel": False,
                                             "cssCarried": False},
                                "focusApply": True,
                                "look": {"fade": True, "home": "5",
                                         "hover": False, "floating": False,
                                         "inputSel": False, "cssOn": False,
                                         "cssText": ".probe-b5 { color: red; }"}},
                      str(saved))
            extreme = p.evaluate("""async () => {
              const store = await import('/js/shared/settings_store.js');
              const set = store.setSetting;
              const wait = (ms) => new Promise((r) => setTimeout(r, ms));
              set('fontSize', 20); set('uiScale', 1.5); set('density', 'roomy');
              set('widescreenMode', 'full'); set('sidebarWidth', 420);
              set('composerSize', 'roomy'); set('messageActionLabels', 'words');
              set('accessibilityMode', true); await wait(1000);
              const out = { overflow: document.documentElement.scrollWidth - innerWidth,
                bodyOverflow: document.body.scrollWidth - innerWidth };
              set('fontSize', 14); set('uiScale', 1); set('density', 'comfortable');
              set('widescreenMode', 'default'); set('sidebarWidth', 280);
              set('composerSize', 'compact'); set('messageActionLabels', 'icons');
              set('accessibilityMode', false); await wait(800);
              return out; }""")
            check(f"{w} extreme look no page overflow",
                  extreme["overflow"] <= 1 and extreme["bodyOverflow"] <= 1,
                  str(extreme))
            ctx.close()
        browser.close()
    check("zero page errors", not errors, "; ".join(errors[:3]))
    failed = [c for c in CHECKS if not c[1]]
    print(f"\n{len(CHECKS) - len(failed)}/{len(CHECKS)} PASS")
    return 1 if failed else 0

if __name__ == "__main__":
    harness.run = run
    harness.main()
