"""P51B6-C probe: whole-look completeness (quote style/code collapse/
username/title-in-tab), group-reset truth, preset swatch truth,
geometry/overflow laws (1280x900 + 390x844).
Run: TMPDIR=/dev/shm/s51c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b6_c_ui.py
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

LOOK = """{quote: get('quoteStyle'), collapse: get('collapseCodeBlocks'),
  username: get('displayUsername'), titleTab: get('displayChatTitleInTab')}"""

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p51b6cprobe", "password": "Probe-Test-Password-123"})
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
            f29.login(p, furl, "p51b6cprobe"); p.wait_for_timeout(1200)
            laws = p.evaluate("""() => ({
              stripH: document.querySelector('#tabStrip').getBoundingClientRect().height,
              composerH: document.querySelector('#composer')?.getBoundingClientRect().height,
              overflow: document.documentElement.scrollWidth - innerWidth })""")
            check(f"{w} strip/composer/overflow laws",
                  laws["stripH"] <= 51 and laws["composerH"] < 160
                  and laws["overflow"] <= 1, str(laws))
            logo = p.evaluate("""() => {
              const img = [...document.querySelectorAll('.logo-mark img')]
                .find((i) => i.getBoundingClientRect().width > 0);
              const box = img?.closest('.logo-mark')?.getBoundingClientRect();
              return { src: img?.getAttribute('src'), natural: img?.naturalWidth,
                boxW: box?.width, filter: img ? getComputedStyle(img).filter : '' }; }""")
            check(f"{w} logo filled retina asset in deliberate box",
                  logo["src"] == "assets/logo.png" and logo["natural"] == 256
                  and logo["boxW"] in (32, 40), str(logo))
            f29.open_tool(p, "settings.models"); p.wait_for_timeout(800)
            p.locator('[data-cat="appearance"]').first.click(); p.wait_for_timeout(1200)
            geo = p.evaluate("""() => {
              const seg = [...document.querySelectorAll('.design-control .sg-segment')];
              const card = document.querySelector('[data-theme-preset="paper-light"]');
              const preview = card?.querySelector('.sg-preset-preview');
              const btn = card?.querySelector('.sg-preset-preview-btn');
              const desc = card?.querySelector('.sg-preset-desc');
              const cs = desc ? getComputedStyle(desc) : null;
              return { segMinH: Math.min(...seg.map(b => b.getBoundingClientRect().height)),
                segCount: seg.length,
                previewBg: preview ? getComputedStyle(preview).backgroundColor : '',
                btnBg: btn ? getComputedStyle(btn).backgroundColor : '',
                descColor: cs?.color || '', descSize: cs?.fontSize || '',
                overflow: document.documentElement.scrollWidth - innerWidth }; }""")
            floor = 44 if w < 500 else 40
            check(f"{w} design segments >={floor}px, overflow 0",
                  geo["segMinH"] >= floor and geo["overflow"] <= 1, str(geo))
            # Paper preview must show the real paper ground #F3EDE0
            # (rgb 243,237,224) and real accent #8A4B12 (138,75,18).
            check(f"{w} Paper swatches are the real tokens",
                  geo["previewBg"] == "rgb(243, 237, 224)"
                  and geo["btnBg"] == "rgb(138, 75, 18)", str(geo))
            if w == 1280:
                preset = p.evaluate("""async () => {
                  const store = await import('/js/shared/settings_store.js');
                  const set = store.setSetting, get = store.getSetting;
                  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
                  set('quoteStyle', 'plain'); set('collapseCodeBlocks', true);
                  set('displayUsername', true); set('displayChatTitleInTab', false);
                  set('customThemeTokens', '{}'); await wait(900);
                  const before = document.querySelector(
                    '[data-theme-preset="paper-light"]')?.getAttribute('aria-pressed');
                  const controls = ['quoteStyle','collapseCodeBlocks',
                    'displayUsername','displayChatTitleInTab'].map((k) =>
                    !!document.querySelector(`[data-design-key="${k}"]`));
                  const card = document.querySelector('[data-theme-preset="paper-light"]');
                  card.scrollIntoView(); card.focus(); card.click(); await wait(1500);
                  return { before, controls,
                    after: document.querySelector(
                      '[data-theme-preset="paper-light"]')?.getAttribute('aria-pressed'),
                    look: %s }; }""" % LOOK)
                check("Paper not Current under quote/collapse/username/title; apply restores all",
                      preset == {"before": "false",
                                 "controls": [True, True, True, True],
                                 "after": "true",
                                 "look": {"quote": "quote", "collapse": False,
                                          "username": False, "titleTab": True}},
                      str(preset))
                saved = p.evaluate("""async () => {
                  const store = await import('/js/shared/settings_store.js');
                  const set = store.setSetting, get = store.getSetting;
                  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
                  set('quoteStyle', 'plain'); set('collapseCodeBlocks', true);
                  set('displayUsername', true); set('displayChatTitleInTab', false);
                  await wait(700);
                  const name = document.querySelector('[data-saved-name]');
                  name.scrollIntoView(); name.value = 'B6 look';
                  document.querySelector('[data-saved-create]').click();
                  await wait(1200);
                  const stored = JSON.parse(get('savedThemes'));
                  const look = stored.themes[0]?.look || {};
                  set('quoteStyle', 'quote'); set('collapseCodeBlocks', false);
                  set('displayUsername', false); set('displayChatTitleInTab', true);
                  await wait(700);
                  const apply = document.querySelector('[data-saved-apply]');
                  apply.scrollIntoView(); apply.focus(); apply.click();
                  await wait(1500);
                  return { captured: {quote: look.quoteStyle,
                      collapse: look.collapseCodeBlocks,
                      username: look.displayUsername,
                      titleTab: look.displayChatTitleInTab},
                    focusApply: document.activeElement?.hasAttribute('data-saved-apply'),
                    look: %s }; }""" % LOOK)
                check("saved theme round-trips the four keys, focus kept",
                      saved == {"captured": {"quote": "plain", "collapse": True,
                                             "username": True, "titleTab": False},
                                "focusApply": True,
                                "look": {"quote": "plain", "collapse": True,
                                         "username": True, "titleTab": False}},
                      str(saved))
                groups = p.evaluate("""async () => {
                  const store = await import('/js/shared/settings_store.js');
                  const set = store.setSetting, get = store.getSetting;
                  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
                  set('customThemeTokens', '{}'); await wait(900);
                  const open = document.querySelector('[data-token-editor]');
                  if (open && !open.open) open.open = true;
                  await wait(300);
                  const empty = [...document.querySelectorAll('[data-group-reset]')]
                    .map((b) => b.disabled);
                  const allBtn = document.querySelector('[data-tokens-reset-all]');
                  const allEmpty = allBtn?.disabled;
                  set('customThemeTokens', JSON.stringify({'--bg-base': '#123456'}));
                  await wait(900);
                  const surfaces = document.querySelector(
                    '[data-group-reset="surfaces"]')?.disabled;
                  const text = document.querySelector(
                    '[data-group-reset="text"]')?.disabled;
                  const allSet = document.querySelector(
                    '[data-tokens-reset-all]')?.disabled;
                  const btn = document.querySelector('[data-group-reset="surfaces"]');
                  btn.scrollIntoView(); btn.focus(); btn.click(); await wait(900);
                  return { empty, allEmpty, surfaces, text, allSet,
                    tokensAfter: get('customThemeTokens'),
                    focusTag: document.activeElement?.tagName,
                    focusInGroup: !!document.activeElement?.closest(
                      '[data-token-group="surfaces"]') }; }""")
                check("group/all-colour reset disabled with nothing to reset; focus stays in group",
                      groups["empty"] and all(groups["empty"])
                      and groups["allEmpty"] is True
                      and groups["surfaces"] is False
                      and groups["text"] is True
                      and groups["allSet"] is False
                      and groups["tokensAfter"] == "{}"
                      and groups["focusInGroup"] is True,
                      str(groups))
            ctx.close()
        browser.close()
    check("zero page errors", not errors, "; ".join(errors[:3]))
    failed = [c for c in CHECKS if not c[1]]
    print(f"\n{len(CHECKS) - len(failed)}/{len(CHECKS)} PASS")
    return 1 if failed else 0

if __name__ == "__main__":
    harness.run = run
    harness.main()
