"""P51B86-C probe: measured premium UI/settings/customization.

Desktop 1280x900 + phone 390x844. Design your Sangam: ready looks
first (was ~2,800px down below 124 controls), then preview, saved
themes, accent, part-by-part groups, tab bar; group labels and
artwork sub-groups are h4 under the section h3; short hint (no
prose-clamp "Show details" above Mode). Search: word-start matching
("reset" no longer matches every "preset"), narrowed synonyms
(sound/delete/cost), Reset design and Data overview findable.
Customization actually applies and persists: ready look, density
segment, accent swatch survive reload. Overflow 0, no page errors.
Run: TMPDIR=/dev/shm/p51b86c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b86_settings.py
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

ORDER = r"""() => {
 const host = document.querySelector('[data-settings-section="theme-tokens"] .sp-custom-section');
 const kids = [...host.children].map(e =>
   e.dataset.presetGallery !== undefined ? 'gallery'
   : e.dataset.studioPreview !== undefined ? 'preview'
   : e.dataset.savedThemes !== undefined ? 'saved'
   : e.dataset.accentSection !== undefined ? 'accent'
   : e.dataset.designGroups !== undefined ? 'groups'
   : e.dataset.tabbarSection !== undefined ? 'tabbar'
   : e.dataset.tokenEditor !== undefined ? 'tokens'
   : e.tagName.toLowerCase());
 const gallery = host.querySelector('[data-preset-gallery]');
 const list = document.querySelector('.sp-list');
 const gy = gallery.getBoundingClientRect().top - list.getBoundingClientRect().top + list.scrollTop;
 return {kids, gy: Math.round(gy),
   heads: [...document.querySelectorAll('.sp-list h3,.sp-list h4')]
     .filter(e => e.checkVisibility()).map(e => e.tagName + ':' + e.innerText.trim()),
   overflow: document.documentElement.scrollWidth - innerWidth,
   proseBtn: [...host.querySelectorAll('button')].some(b => b.innerText.trim() === 'Show details'),
   segH: Math.min(...[...host.querySelectorAll('.sg-segment')].filter(e => e.checkVisibility())
     .map(e => e.getBoundingClientRect().height))};
}"""

def open_settings(p):
    p.evaluate("async () => { const m = await import('/js/features/tabs/tabs.js'); m.showTool('settings'); }")
    p.wait_for_selector("#spSearchInput", timeout=15000)
    p.wait_for_timeout(1000)

def search(p, q):
    p.locator("#spSearchInput").fill(q)
    p.wait_for_timeout(700)
    return p.evaluate("""() => [...document.querySelectorAll('.sp-list .sp-setting-row')]
      .filter(e => e.checkVisibility())
      .map(e => (e.querySelector('button')?.innerText
        || e.querySelector('.sp-setting-label')?.innerText || '').trim())""")

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p51b86probe", "password": "Probe-Test-Password-123"})
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h in [(1280, 900), (390, 844)]:
            ctx = browser.new_context(viewport={"width": w, "height": h},
                has_touch=w < 500, is_mobile=w < 500, service_workers="block")
            ctx.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});")
            p = ctx.new_page(); p.set_default_timeout(20000)
            p.on("pageerror", lambda e: errors.append(str(e)))
            f29.login(p, furl, "p51b86probe"); p.wait_for_timeout(1200)
            open_settings(p)
            p.locator("#spCats button[data-cat='appearance']").click()
            p.wait_for_timeout(1200)
            m = p.evaluate(ORDER)
            seq = [k for k in m["kids"] if k in
                   ("gallery", "preview", "saved", "accent", "groups", "tabbar", "tokens")]
            check(f"{w} design order ready-looks first",
                  seq == ["gallery", "preview", "saved", "accent", "groups", "tabbar", "tokens"],
                  str(seq))
            check(f"{w} ready looks near top (<600px)", m["gy"] < 600, f"y={m['gy']}")
            check(f"{w} no stray prose Show-details", not m["proseBtn"])
            check(f"{w} overflow 0, segments >=40",
                  m["overflow"] <= 1 and m["segH"] >= 40,
                  f"overflow={m['overflow']} segH={m['segH']}")
            heads = m["heads"]
            check(f"{w} heading hierarchy h3 sections, h4 groups",
                  "H3:Design your Sangam" in heads and "H4:Ready looks" in heads
                  and "H4:Mode" in heads and "H4:Message box" in heads
                  and "H3:Background artwork" in heads and "H4:Scenes" in heads
                  and "H4:Devotional" in heads
                  and "H3:Scenes" not in heads,
                  str(heads[:16]))
            # Customization applies: ready look, then a segment, accent.
            p.locator("[data-theme-preset='reading-room']").click()
            p.wait_for_timeout(1200)
            state = p.evaluate("""async () => {
              const s = await import('/js/shared/settings_store.js');
              return {theme: s.getSetting('theme'), font: s.getSetting('fontFamily'),
                      pressed: document.querySelector("[data-theme-preset='reading-room']")
                        ?.getAttribute('aria-pressed')}; }""")
            check(f"{w} ready look applies", state["font"] == "serif"
                  and state["pressed"] == "true", str(state))
            p.locator("[data-design-key='density'][data-design-value='compact']").click()
            p.wait_for_timeout(800)
            p.locator("[data-accent-swatch='teal']").click()
            p.wait_for_timeout(800)
            state = p.evaluate("""async () => {
              const s = await import('/js/shared/settings_store.js');
              return {density: s.getSetting('density'), accent: s.getSetting('accentColor')}; }""")
            check(f"{w} segment + accent apply",
                  state == {"density": "compact", "accent": "teal"}, str(state))
            # Persist across reload.
            p.reload(); p.wait_for_timeout(2000)
            open_settings(p)
            p.locator("#spCats button[data-cat='appearance']").click()
            p.wait_for_timeout(1200)
            state = p.evaluate("""async () => {
              const s = await import('/js/shared/settings_store.js');
              return {density: s.getSetting('density'), accent: s.getSetting('accentColor'),
                      font: s.getSetting('fontFamily')}; }""")
            check(f"{w} customization persists after reload",
                  state == {"density": "compact", "accent": "teal", "font": "serif"},
                  str(state))
            # Search truth.
            res = search(p, "reset")
            check(f"{w} search 'reset' leads with Reset design, no presets",
                  res[:1] == ["Reset design to Sangam default"]
                  and not any(r.endswith(" preset") for r in res), str(res))
            res = search(p, "delete")
            check(f"{w} search 'delete' finds Data overview, no analytics rows",
                  "Data overview" in res and "Usage analytics" not in res, str(res))
            res = search(p, "sound")
            check(f"{w} search 'sound' no voice-typing noise",
                  "Browser voice typing" not in res
                  and "Notification sound" in res, str(res))
            res = search(p, "cost")
            check(f"{w} search 'cost' no image-width noise",
                  "Image max width" not in res and "Budgets" in res, str(res))
            res = search(p, "notif")
            check(f"{w} search prefix 'notif' still works",
                  "Notification sound" in res, str(res))
            p.screenshot(path=f"/tmp/p51b86-settings-{w}.png")
            ctx.close()
        browser.close()
    check("no page errors", not errors, "; ".join(errors[:3]))
    failed = [n for n, ok in CHECKS if not ok]
    print(f"RESULT {len(CHECKS)-len(failed)}/{len(CHECKS)} pass", flush=True)
    if failed:
        raise SystemExit(1)

if __name__ == "__main__":
    harness.run = run
    harness.main()
