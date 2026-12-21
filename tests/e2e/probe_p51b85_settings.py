"""P51B85-C probe: Settings self-organized, remaining duplicates gone.

Desktop 1280x900 + phone 390x844: every category has a hint and
overflow 0; nav order is everyday-first; group/section/row order on
screen matches the declared order (About last, Default models before
the catalogue, Memories before Search tuning, landing choice first,
notification sound second); Context efficiency and background
address/blur each have one editor; search leads with the named
place and presets/synonyms no longer pollute it; hint/description
contrast >= 4.5 in Paper and Ink.
Run: TMPDIR=/dev/shm/p51b85c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b85_settings.py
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

MEASURE = r"""() => {
 const vis = e => e.checkVisibility();
 const rows = [...document.querySelectorAll('.sp-list .sp-setting-row[data-key]')]
   .filter(vis).map(e => e.dataset.key);
 const heads = [...document.querySelectorAll('.sp-list h3')]
   .filter(vis).map(e => e.innerText.trim().replace(/\s+/g, ' '));
 const sections = [...document.querySelectorAll('.sp-list [data-settings-section]')]
   .filter(vis).map(e => e.dataset.settingsSection);
 const cats = [...document.querySelectorAll('#spCats button.sp-cat')]
   .map(b => b.dataset.cat);
 const catH = Math.min(...[...document.querySelectorAll('#spCats button.sp-cat')]
   .map(b => b.getBoundingClientRect().height));
 return {rows, heads, sections, cats, catH,
   hint: document.querySelector('#spCatHint')?.innerText || '',
   overflow: document.documentElement.scrollWidth - innerWidth,
   effToggles: document.querySelectorAll('[data-efficiency]').length,
   effTtl: !!document.querySelector('#efficiencyCacheTtl'),
   artUrl: !!document.querySelector('[data-artwork-image-url]'),
   artBlur: !!document.querySelector('[data-artwork-blur]')};
}"""

CONTRAST = r"""() => {
 const parse = c => { const m = c.match(/[\d.]+/g).map(Number);
   if (m.length >= 4 && m[3] === 0) return null;
   // color(srgb r g b / a) reports 0-1 channels, rgb() 0-255.
   if (c.startsWith('color(')) return [m[0] * 255, m[1] * 255, m[2] * 255, m[3] ?? 1];
   return m; };
 const lum = rgb => { const f = v => { v /= 255;
   return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
   return 0.2126 * f(rgb[0]) + 0.7152 * f(rgb[1]) + 0.0722 * f(rgb[2]); };
 const ratio = (fg, bg) => { const a = lum(fg), b = lum(bg);
   return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05); };
 const bgOf = el => { const layers = [];
   for (let e = el; e; e = e.parentElement) {
     const c = parse(getComputedStyle(e).backgroundColor);
     if (c) layers.push(c); }
   let bg = [243, 237, 224];  // paper base under translucent artwork tint
   for (const c of layers.reverse()) { const a = c.length >= 4 ? c[3] : 1;
     bg = bg.map((v, i) => Math.round(c[i] * a + v * (1 - a))); }
   return bg; };
 const out = {};
 for (const [name, sel] of [['hint', '#spCatHint'],
     ['desc', '.sp-setting-desc'], ['cat', '#spCats button.sp-cat:not(.active)']]) {
   const el = document.querySelector(sel);
   if (el) out[name] = Math.round(ratio(parse(getComputedStyle(el).color), bgOf(el)) * 100) / 100;
 }
 return out;
}"""

def open_settings(p):
    p.evaluate("async () => { const m = await import('/js/features/tabs/tabs.js'); m.showTool('settings'); }")
    p.wait_for_selector("#spSearchInput", timeout=15000)
    p.wait_for_timeout(1200)

def click_cat(p, cat):
    p.locator(f"#spCats button[data-cat='{cat}']").click()
    p.wait_for_timeout(1300)

def click_group(p, group):
    p.locator(f"[data-settings-group='{group}']").click()
    p.wait_for_timeout(1300)

def search(p, q):
    p.locator("#spSearchInput").fill(q)
    p.wait_for_timeout(800)
    return p.evaluate("""() => [...document.querySelectorAll('.sp-list .sp-setting-row')]
      .filter(e => e.checkVisibility())
      .map(e => (e.querySelector('button')?.innerText
        || e.querySelector('.sp-setting-label')?.innerText || '').trim())""")

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p51b85probe", "password": "Probe-Test-Password-123"})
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
            f29.login(p, furl, "p51b85probe"); p.wait_for_timeout(1500)
            open_settings(p)
            m = p.evaluate(MEASURE)
            check(f"{w} nav everyday-first order",
                  m["cats"] == ["general", "appearance", "chat", "writing",
                    "voice_output", "knowledge", "research", "models",
                    "agents", "usage", "privacy", "devices"], str(m["cats"]))
            check(f"{w} category tap height >= 36", m["catH"] >= 36, str(m["catH"]))
            # Every category: hint present, overflow 0.
            for cat in m["cats"]:
                click_cat(p, cat)
                mm = p.evaluate(MEASURE)
                check(f"{w} {cat} hint + overflow 0",
                      bool(mm["hint"].strip()) and mm["overflow"] <= 1,
                      f"hint={mm['hint']!r} overflow={mm['overflow']}")
            # Declared order is the order on screen.
            click_cat(p, "general"); click_group(p, "basics")
            m = p.evaluate(MEASURE)
            check(f"{w} opening: landing first, About last",
                  m["rows"][:1] == ["landingMode"]
                  and m["sections"] == ["shortcuts", "about"],
                  f"rows={m['rows']} sections={m['sections']}")
            click_group(p, "notifications")
            m = p.evaluate(MEASURE)
            check(f"{w} notifications: sound second",
                  m["rows"][:2] == ["notifyOnDone", "notificationSound"], str(m["rows"]))
            click_cat(p, "models"); click_group(p, "catalog")
            m = p.evaluate(MEASURE)
            check(f"{w} all models: Default & pinned before catalogue",
                  m["sections"] == ["default-models", "model-catalog"], str(m["sections"]))
            click_group(p, "routing")
            m = p.evaluate(MEASURE)
            check(f"{w} routing: one efficiency editor, no duplicate rows",
                  m["effToggles"] == 4 and m["effTtl"]
                  and not ({"contextCompression", "responseCache",
                    "responseCacheTtlMinutes", "promptCacheAffinity",
                    "contextRelay"} & set(m["rows"]))
                  and "Rules, combos" not in " ".join(m["heads"]),
                  f"toggles={m['effToggles']} ttl={m['effTtl']} rows={m['rows']} heads={m['heads']}")
            click_cat(p, "knowledge")
            m = p.evaluate(MEASURE)
            check(f"{w} knowledge: Memories before Search tuning",
                  m["sections"] == ["memory", "retrieval-tuning"], str(m["sections"]))
            click_cat(p, "appearance")
            m = p.evaluate(MEASURE)
            check(f"{w} appearance: artwork address+blur in place, no rows",
                  m["artUrl"] and m["artBlur"]
                  and "chatBackgroundImage" not in m["rows"]
                  and "chatBackgroundBlur" not in m["rows"], str(m["rows"]))
            click_cat(p, "chat")
            m = p.evaluate(MEASURE)
            check(f"{w} chat: advanced tuning last",
                  m["rows"][-2:] == ["defaultTopP", "defaultFrequencyPenalty"]
                  and m["heads"][-1] == "ADVANCED REPLY TUNING",
                  f"rows tail={m['rows'][-3:]} heads={m['heads']}")
            # Search: named place first, no preset/synonym pollution.
            res = search(p, "memory")
            check(f"{w} search 'memory' leads with Memories",
                  res[:1] == ["Memories"], str(res))
            res = search(p, "voice")
            check(f"{w} search 'voice' has no preset",
                  not any("preset" in r.lower() for r in res), str(res))
            res = search(p, "wifi")
            check(f"{w} search 'wifi' has no haptic noise",
                  "Haptic feedback" not in res and len(res) == 3, str(res))
            res = search(p, "background")
            check(f"{w} search 'background' one artwork place, no rows",
                  res.count("Background artwork") == 1
                  and "Background image" not in res
                  and "Background blur" not in res, str(res))
            res = search(p, "cache")
            check(f"{w} search 'cache' finds Context efficiency",
                  "Context efficiency" in res, str(res))
            # Contrast, Paper then Ink.
            click_cat(p, "chat")
            c = p.evaluate(CONTRAST)
            check(f"{w} contrast Paper >= 4.5",
                  all(v >= 4.5 for v in c.values()), str(c))
            p.evaluate("async () => { const m = await import('/js/shared/settings_store.js'); m.setSetting('theme', 'dark'); }")
            p.wait_for_timeout(900)
            c = p.evaluate(CONTRAST)
            check(f"{w} contrast Ink >= 4.5",
                  all(v >= 4.5 for v in c.values()), str(c))
            p.evaluate("async () => { const m = await import('/js/shared/settings_store.js'); m.setSetting('theme', 'light'); }")
            p.wait_for_timeout(600)
            p.screenshot(path=f"/tmp/p51b85-settings-{w}.png")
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
