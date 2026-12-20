"""P51B3-D probe: whole-look presets, complete reset, no dead bubble
choice, duplicate longest name, focus kept, control heights, overflow,
CLS on category switch, composer/strip laws (1280x900 + 390x844).
Run: TMPDIR=/dev/shm/p51b3d ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b3_d_ui.py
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
             {"username": "p51b3dprobe", "password": "Probe-Test-Password-123"})
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h in [(1280, 900), (390, 844)]:
            ctx = browser.new_context(
                viewport={"width": w, "height": h},
                has_touch=w < 500, is_mobile=w < 500, service_workers="block")
            ctx.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});")
            ctx.add_init_script(base.CLS_INIT)
            p = ctx.new_page(); p.set_default_timeout(12000)
            p.on("pageerror", lambda e: errors.append(str(e)))
            f29.login(p, furl, "p51b3dprobe"); p.wait_for_timeout(1200)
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
              const seg = [...document.querySelectorAll('.design-control .sg-segment')];
              const btn = [...document.querySelectorAll('.sp-custom-section .btn-sm')];
              const keys = [...new Set([...document.querySelectorAll('[data-design-key]')]
                .map((b) => b.dataset.designKey))];
              return { segMin: Math.min(...seg.map((b) => b.getBoundingClientRect().height)),
                btnMin: Math.min(...btn.map((b) => b.getBoundingClientRect().height)),
                keys: keys.length, bubbleChoice: document.body.innerText.includes('In a bubble'),
                note: document.body.innerText.includes('no white box, no black box'),
                overflow: document.documentElement.scrollWidth - innerWidth }; }""")
            floor = 44 if w < 500 else 40
            check(f"{w} design controls >={floor}px, no dead bubble choice",
                  geo["segMin"] >= floor and geo["btnMin"] >= floor
                  and not geo["bubbleChoice"] and geo["note"]
                  and geo["overflow"] <= 1, str(geo))
            focus = p.evaluate("""async () => {
              const b = document.querySelector(
                '[data-design-key="density"][data-design-value="compact"]');
              b.scrollIntoView(); b.focus(); b.click();
              await new Promise((r) => setTimeout(r, 600));
              const a = document.activeElement;
              return { key: a?.dataset?.designKey, value: a?.dataset?.designValue }; }""")
            check(f"{w} focus kept after design change",
                  focus == {"key": "density", "value": "compact"}, str(focus))
            p.evaluate("""() => document.querySelector(
              '[data-design-key="density"][data-design-value="comfortable"]')?.click()""")
            p.wait_for_timeout(500)
            # CLS: deep scroll then category switch starts at top.
            p.evaluate("""() => { const l = document.querySelector('.sp-list');
              l.scrollTop = 2400; let el = l.parentElement;
              while (el && el !== document.body) { el.scrollTop = 2400; el = el.parentElement; } }""")
            p.wait_for_timeout(300)
            p.evaluate("() => window.__cls = 0")
            p.locator('[data-cat="chat"]').first.click(); p.wait_for_timeout(1000)
            cls = p.evaluate("() => window.__cls")
            check(f"{w} category switch CLS ~0", cls < 0.01, f"cls={cls:.3f}")
            p.locator('[data-cat="appearance"]').first.click(); p.wait_for_timeout(1000)
            if w == 1280:
                preset = p.evaluate("""async () => {
                  const store = await import('/js/shared/settings_store.js');
                  const set = store.setSetting, get = store.getSetting;
                  set('chatBackground', 'god-shiv'); set('welcomeArt', 'oil');
                  set('composerShowAttach', false); set('sidebarWidth', 420);
                  set('tabBarStyle', 'solid'); set('showMessageTimes', true);
                  set('reduceMotion', true); set('customThemeTokens', '{}');
                  await new Promise((r) => setTimeout(r, 700));
                  const card = document.querySelector('[data-theme-preset="paper-light"]');
                  card.scrollIntoView(); card.focus(); card.click();
                  await new Promise((r) => setTimeout(r, 1400));
                  return { bg: get('chatBackground'), art: get('welcomeArt'),
                    attach: get('composerShowAttach'), sidebar: get('sidebarWidth'),
                    tab: get('tabBarStyle'), times: get('showMessageTimes'),
                    motion: get('reduceMotion'), theme: get('theme'),
                    pressed: document.querySelector('[data-theme-preset="paper-light"]')
                      ?.getAttribute('aria-pressed'),
                    focus: document.activeElement?.dataset?.themePreset }; }""")
                check("Paper preset is whole default look, comfort kept, focus kept",
                      preset == {"bg": "scene-lotus-dawn", "art": "chalk",
                                 "attach": True, "sidebar": 280,
                                 "tab": "transparent", "times": False,
                                 "motion": True, "theme": "light",
                                 "pressed": "true", "focus": "paper-light"},
                      str(preset))
                dup = p.evaluate("""async () => {
                  const name = document.querySelector('[data-saved-name]');
                  name.scrollIntoView(); name.value = 'x'.repeat(64);
                  document.querySelector('[data-saved-create]').click();
                  await new Promise((r) => setTimeout(r, 1000));
                  document.querySelector('[data-saved-duplicate]')?.click();
                  await new Promise((r) => setTimeout(r, 1000));
                  const store = await import('/js/shared/settings_store.js');
                  const themes = JSON.parse(store.getSetting('savedThemes')).themes;
                  return { count: themes.length,
                    names: themes.map((t) => t.name.length),
                    focus: document.activeElement?.dataset?.savedDuplicate ? 'dup' : '' }; }""")
                check("duplicate 64-char theme name fits",
                      dup["count"] == 2 and max(dup["names"]) <= 64
                      and dup["focus"] == "dup", str(dup))
                # Complete reset: the six keys batch 2 missed.
                p.evaluate("""async () => {
                  const store = await import('/js/shared/settings_store.js');
                  const set = store.setSetting;
                  set('showMessageTimes', true); set('showMessageAvatars', true);
                  set('messageActionsVisibility', 'always');
                  set('messageActionLabels', 'words'); set('codeLinesWrap', true);
                  set('assistantBubble', false);
                  await new Promise((r) => setTimeout(r, 600));
                  const b = document.querySelector('[data-appearance-reset-all]');
                  b.scrollIntoView(); b.click(); }""")
                p.wait_for_timeout(900)
                p.get_by_role("button", name="Reset design", exact=True).click()
                p.wait_for_timeout(1500)
                reset = p.evaluate("""async () => {
                  const store = await import('/js/shared/settings_store.js');
                  const get = store.getSetting;
                  return { times: get('showMessageTimes'),
                    avatars: get('showMessageAvatars'),
                    actions: get('messageActionsVisibility'),
                    labels: get('messageActionLabels'),
                    wrap: get('codeLinesWrap'), bubble: get('assistantBubble'),
                    motion: get('reduceMotion') }; }""")
                check("reset design restores every look key",
                      reset == {"times": False, "avatars": False,
                                "actions": "latest", "labels": "icons",
                                "wrap": False, "bubble": True,
                                "motion": False}, str(reset))
            ctx.close()
        browser.close()
    check("zero page errors", not errors, "; ".join(errors[:3]))
    failed = [c for c in CHECKS if not c[1]]
    print(f"\n{len(CHECKS) - len(failed)}/{len(CHECKS)} PASS")
    return 1 if failed else 0

if __name__ == "__main__":
    harness.run = run
    harness.main()
