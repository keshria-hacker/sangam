"""P51B4-D probe: customization sync (artwork/studio vs external
changes), custom fonts in whole look, token-reset/saved focus,
control heights, extreme-combo overflow (1280x900 + 390x844).
Run: TMPDIR=/dev/shm/p51b4d ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b4_d_ui.py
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

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p51b4dprobe", "password": "Probe-Test-Password-123"})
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
            f29.login(p, furl, "p51b4dprobe"); p.wait_for_timeout(1200)
            laws = p.evaluate("""() => ({
              stripH: document.querySelector('#tabStrip').getBoundingClientRect().height,
              composerH: document.querySelector('#composer')?.getBoundingClientRect().height,
              overflow: document.documentElement.scrollWidth - innerWidth })""")
            check(f"{w} strip/composer/overflow laws",
                  laws["stripH"] <= 51 and laws["composerH"] < 160
                  and laws["overflow"] <= 1, str(laws))
            f29.open_tool(p, "settings.models"); p.wait_for_timeout(800)
            p.locator('[data-cat="appearance"]').first.click(); p.wait_for_timeout(1200)
            geo = p.evaluate("""() => {
              const els = [...document.querySelectorAll(
                '.sp-custom-section button, .sp-custom-section input, .sp-custom-section summary, .artwork-choice')]
                .filter((e) => { const r = e.getBoundingClientRect();
                  return r.width > 0 && r.height > 0 && !e.disabled; });
              const small = els.map((e) => ({ h: Math.round(e.getBoundingClientRect().height),
                  id: e.dataset.designKey || e.dataset.artwork || e.className.toString().slice(0, 30),
                  type: e.type || e.tagName }))
                .filter((x) => x.h < FLOOR).slice(0, 12);
              const ids = [...document.querySelectorAll('[id]')].map((e) => e.id)
                .filter((x) => x.startsWith('design-') || x.startsWith('studio-'));
              return { small, count: els.length,
                dupeIds: ids.filter((x, i) => ids.indexOf(x) !== i),
                overflow: document.documentElement.scrollWidth - innerWidth }; }"""
                .replace("FLOOR", "44" if w < 500 else "40"))
            check(f"{w} studio/artwork controls meet height law, no dupe ids",
                  not geo["small"] and not geo["dupeIds"] and geo["overflow"] <= 1,
                  str(geo))
            if w == 1280:
                sync = p.evaluate("""async () => {
                  const store = await import('/js/shared/settings_store.js');
                  const set = store.setSetting, get = store.getSetting;
                  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
                  // External changes (generic row / chat background bar /
                  // another surface) must move the studio + artwork picker.
                  set('chatBackground', 'god-shiv'); set('fontSize', 18);
                  set('customFontFamily', 'Georgia');
                  await wait(800);
                  const pressed = document.querySelector(
                    '.artwork-choice[aria-pressed="true"]')?.dataset.artwork;
                  const slider = document.querySelector('[data-design-font-size]');
                  const paperBefore = document.querySelector(
                    '[data-theme-preset="paper-light"]')?.getAttribute('aria-pressed');
                  // Paper preset: whole default look incl. custom fonts.
                  set('customThemeTokens', '{}'); await wait(400);
                  const card = document.querySelector('[data-theme-preset="paper-light"]');
                  card.scrollIntoView(); card.focus(); card.click(); await wait(1500);
                  return { pressed, sliderVal: slider?.value, paperBefore,
                    bg: get('chatBackground'), fontSize: get('fontSize'),
                    customFont: get('customFontFamily'),
                    opacity: get('tabBarOpacity'),
                    pressedAfter: document.querySelector(
                      '.artwork-choice[aria-pressed="true"]')?.dataset.artwork,
                    paperAfter: document.querySelector(
                      '[data-theme-preset="paper-light"]')?.getAttribute('aria-pressed') }; }""")
                check("external change syncs artwork+slider; Paper clears custom font",
                      sync == {"pressed": "god-shiv", "sliderVal": "18",
                               "paperBefore": "false", "bg": "scene-lotus-dawn",
                               "fontSize": 14, "customFont": "", "opacity": 1,
                               "pressedAfter": "scene-lotus-dawn",
                               "paperAfter": "true"}, str(sync))
                saved = p.evaluate("""async () => {
                  const store = await import('/js/shared/settings_store.js');
                  const set = store.setSetting, get = store.getSetting;
                  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
                  set('customFontFamily', 'Georgia');
                  set('displayFontFamily', 'Verdana');
                  set('monoFontFamily', 'Consolas'); await wait(600);
                  const name = document.querySelector('[data-saved-name]');
                  name.scrollIntoView(); name.value = 'Font look';
                  document.querySelector('[data-saved-create]').click();
                  await wait(1000);
                  const focusAfterCreate = document.activeElement?.dataset?.savedApply
                    ? 'apply' : (document.activeElement?.tagName || '');
                  set('customFontFamily', ''); set('displayFontFamily', '');
                  set('monoFontFamily', ''); await wait(600);
                  document.querySelector('[data-saved-apply]')?.click();
                  await wait(1200);
                  const applied = [get('customFontFamily'), get('displayFontFamily'),
                    get('monoFontFamily')];
                  const del = document.querySelector('[data-saved-delete]');
                  del.scrollIntoView(); del.focus(); del.click(); await wait(700);
                  return { focusAfterCreate, applied }; }""")
                p.get_by_role("button", name="Delete", exact=True).click()
                p.wait_for_timeout(1000)
                after_delete = p.evaluate("""() => ({
                  rows: document.querySelectorAll('[data-saved-row]').length,
                  focus: document.activeElement?.dataset?.savedName !== undefined
                    ? 'name' : (document.activeElement?.tagName || '') })""")
                check("saved theme carries custom fonts; create/delete keep focus",
                      saved["applied"] == ["Georgia", "Verdana", "Consolas"]
                      and saved["focusAfterCreate"] == "apply"
                      and after_delete == {"rows": 0, "focus": "name"},
                      str({**saved, **after_delete}))
                token = p.evaluate("""async () => {
                  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
                  document.querySelector('[data-token-editor] summary')?.click();
                  await wait(400);
                  const input = document.querySelector('[data-token-input="--bg-base"]');
                  input.scrollIntoView(); input.focus(); input.value = '#123456';
                  input.dispatchEvent(new Event('change', { bubbles: true }));
                  await wait(800);
                  const reset = document.querySelector('[data-token-reset="--bg-base"]');
                  reset.scrollIntoView(); reset.focus(); reset.click(); await wait(800);
                  const a = document.activeElement;
                  return { focusTag: a?.tagName,
                    focusToken: a?.dataset?.tokenInput || a?.dataset?.tokenPicker || '',
                    resetDisabled: document.querySelector(
                      '[data-token-reset="--bg-base"]')?.disabled }; }""")
                check("token reset keeps focus on its field (reset disables itself)",
                      token["focusToken"] == "--bg-base" and token["resetDisabled"],
                      str(token))
            # Extreme customization combo must not overflow the page.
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
            check(f"{w} extreme look (20px/150%/roomy/full) no page overflow",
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
