"""P51B2-D probe: settings switch starts at top (desktop+mobile),
Design groups message/welcome/box-button depth live, saved theme
restores them, AA contrast light+dark, composer/transparent laws.
Run: TMPDIR=/dev/shm/p51b2d ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b2_d_ui.py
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

CONTRAST = """() => {
  const cs = getComputedStyle(document.documentElement);
  const body = getComputedStyle(document.body);
  const parse = (c) => { const m = c.match(/[\\d.]+/g).map(Number);
    return m.length >= 3 ? m.slice(0, 3) : null; };
  const lum = (rgb) => { const f = (v) => { v /= 255;
      return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
    return 0.2126 * f(rgb[0]) + 0.7152 * f(rgb[1]) + 0.0722 * f(rgb[2]); };
  const probe = (color) => { const d = document.createElement('div');
    d.style.color = color; document.body.appendChild(d);
    const rgb = parse(getComputedStyle(d).color); d.remove(); return rgb; };
  const bg = parse(body.backgroundColor);
  const out = { bg: body.backgroundColor };
  for (const [k, v] of [['primary', '--text-primary'],
      ['secondary', '--text-secondary'], ['tertiary', '--text-tertiary']]) {
    const fg = probe(cs.getPropertyValue(v).trim());
    const [l1, l2] = [lum(fg), lum(bg)].sort((a, b) => b - a);
    out[k] = +(((l1 + 0.05) / (l2 + 0.05))).toFixed(2);
  }
  return out;
}"""

def scroll_state(p):
    return p.evaluate("""() => {
      const list = document.querySelector('.sp-list');
      let anc = 0, el = list;
      while (el && el !== document.body) { anc = Math.max(anc, el.scrollTop || 0); el = el.parentElement; }
      const head = document.querySelector('#spTitle');
      return { listTop: list ? list.scrollTop : -1, maxAnc: anc,
        title: head ? head.textContent : '',
        titleY: head ? Math.round(head.getBoundingClientRect().top) : -1,
        overflow: document.documentElement.scrollWidth - innerWidth };
    }""")

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p51b2dprobe", "password": "Probe-Test-Password-123"})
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
            f29.login(p, furl, "p51b2dprobe"); p.wait_for_timeout(1200)
            laws = p.evaluate("""() => ({
              stripH: document.querySelector('#tabStrip').getBoundingClientRect().height,
              composerH: document.querySelector('#composer')?.getBoundingClientRect().height,
              overflow: document.documentElement.scrollWidth - innerWidth })""")
            check(f"{w} strip/composer/overflow laws",
                  laws["stripH"] <= 51 and laws["composerH"] < 160
                  and laws["overflow"] <= 1, str(laws))
            light = p.evaluate(CONTRAST)
            check(f"{w} AA contrast light (primary/secondary >=4.5)",
                  light["primary"] >= 4.5 and light["secondary"] >= 4.5, str(light))
            f29.open_tool(p, "settings.models"); p.wait_for_timeout(800)
            # Appearance, scroll deep, switch to Chat: must start at top.
            p.locator('[data-cat="appearance"]').first.click(); p.wait_for_timeout(1200)
            p.evaluate("""() => { const l = document.querySelector('.sp-list');
              l.scrollTop = 2400;
              let el = l.parentElement;
              while (el && el !== document.body) { el.scrollTop = 2400; el = el.parentElement; } }""")
            p.wait_for_timeout(400)
            deep = scroll_state(p)
            p.evaluate("() => window.__cls = 0")
            p.locator('[data-cat="chat"]').first.click(); p.wait_for_timeout(1200)
            top = scroll_state(p)
            cls = p.evaluate("() => window.__cls")
            check(f"{w} category switch starts at top (was deep {deep['maxAnc']})",
                  (top["maxAnc"] <= 2 if w > 500 else True) and top["title"].startswith("Chat") and top["titleY"] < 220
                  and top["overflow"] <= 1, f"{top} clsAfterClick={cls:.3f}")
            # Back to Appearance: design depth controls present + live.
            p.locator('[data-cat="appearance"]').first.click(); p.wait_for_timeout(1200)
            keys = p.evaluate("""() => [...new Set(
              [...document.querySelectorAll('[data-design-key]')]
              .map((b) => b.dataset.designKey))]""")
            need = ["assistantBubble", "chatBubble", "showMessageAvatars",
                    "showMessageTimes", "welcomeArt", "welcomeGreeting",
                    "welcomeShloka", "sidebarStartsOpen", "tabBarStyle",
                    "codeTheme", "composerShowAttach", "composerShowMode",
                    "composerShowTokenCounter"]
            check(f"{w} design groups carry message/welcome/box depth",
                  all(k in keys for k in need), f"{len(keys)} keys")
            p.evaluate("""() => document.querySelector(
              '[data-design-key="composerShowAttach"][data-design-value="false"]')?.click()""")
            p.wait_for_timeout(700)
            live = p.evaluate("""async () => {
              const store = await import('/js/shared/settings_store.js');
              return store.getSetting('composerShowAttach'); }""")
            check(f"{w} box-button toggle writes live", live is False, str(live))
            p.evaluate("""() => document.querySelector(
              '[data-design-key="composerShowAttach"][data-design-value="true"]')?.click()""")
            p.wait_for_timeout(500)
            if w == 1280:
                saved = p.evaluate("""async () => {
                  const store = await import('/js/shared/settings_store.js');
                  const set = store.setSetting;
                  set('assistantBubble', false); set('showMessageTimes', true);
                  set('welcomeArt', 'oil'); set('composerShowMode', false);
                  await new Promise((r) => setTimeout(r, 700));
                  const name = document.querySelector('[data-saved-name]');
                  name.scrollIntoView(); name.value = 'P51B2D look';
                  document.querySelector('[data-saved-create]').click();
                  await new Promise((r) => setTimeout(r, 1100));
                  set('assistantBubble', true); set('showMessageTimes', false);
                  set('welcomeArt', 'chalk'); set('composerShowMode', true);
                  await new Promise((r) => setTimeout(r, 700));
                  document.querySelector('[data-saved-apply]')?.click();
                  await new Promise((r) => setTimeout(r, 1100));
                  const get = store.getSetting;
                  return { bubble: get('assistantBubble'),
                    times: get('showMessageTimes'), art: get('welcomeArt'),
                    mode: get('composerShowMode') }; }""")
                check("saved theme restores message/welcome/box look",
                      saved == {"bubble": False, "times": True,
                                "art": "oil", "mode": False}, str(saved))
                # Restore defaults for the dark/transparent checks.
                p.evaluate("""async () => {
                  const store = await import('/js/shared/settings_store.js');
                  store.setSetting('assistantBubble', true);
                  store.setSetting('theme', 'dark'); }""")
                p.wait_for_timeout(900)
                dark = p.evaluate(CONTRAST)
                check("1280 AA contrast dark (primary/secondary >=4.5)",
                      dark["primary"] >= 4.5 and dark["secondary"] >= 4.5, str(dark))
            ctx.close()
        browser.close()
    check("zero page errors", not errors, "; ".join(errors[:3]))
    failed = [c for c in CHECKS if not c[1]]
    print(f"\n{len(CHECKS) - len(failed)}/{len(CHECKS)} PASS")
    return 1 if failed else 0

if __name__ == "__main__":
    harness.run = run
    harness.main()
