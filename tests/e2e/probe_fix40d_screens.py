"""FIX40-C probe D: Settings sections, palette, notifications,
profile, confirm dialog — same AUDIT, whole-body scope forced."""
from __future__ import annotations
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix11_chatbox as harness
import probe_fix29_screens as f29
import probe_fix8_uiux as base
import probe_fix40_screens as f40
from playwright.sync_api import sync_playwright
login = f29.login
AUDIT = f40.AUDIT.replace(
    "const scope=(root&&root.checkVisibility()&&root.getBoundingClientRect().width>0)?root:document.body;",
    "const scope=document.body;")

def show(label, r):
    keep = {k: v for k, v in r.items() if v and k not in ("title", "landmarks")}
    print(f"== {label} {json.dumps(keep)}", flush=True)

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "fix40d", "password": "Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w in (390, 1440):
            c = browser.new_context(viewport={"width": w, "height": 900},
                                    is_mobile=w < 500, has_touch=w < 500,
                                    service_workers="block")
            c.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p = c.new_page(); p.set_default_timeout(9000)
            login(p, furl, user="fix40d")
            # palette
            p.keyboard.press("Control+k"); p.wait_for_timeout(700)
            show(f"{w} palette", p.evaluate(AUDIT))
            p.keyboard.press("Escape"); p.wait_for_timeout(400)
            # profile -> settings
            try:
                p.keyboard.press("Control+,"); p.wait_for_timeout(2200)
                show(f"{w} settings", p.evaluate(AUDIT))
                secs = p.evaluate("""() => [...document.querySelectorAll(
                  '[data-settings-section]')].map(e=>e.dataset.settingsSection)""")
                print(w, "sections", secs, flush=True)
                nav = p.evaluate("""() => [...document.querySelectorAll(
                  '.sp-nav button, .sp-sidebar button, [data-settings-nav]')]
                  .filter(e=>e.getBoundingClientRect().width>0)
                  .map(e=>(e.innerText||'').trim().slice(0,30))""")
                print(w, "settings nav", nav, flush=True)
                for label in nav[14:]:
                    try:
                        p.evaluate("""(t) => {
                          const b=[...document.querySelectorAll(
                            '.sp-nav button, .sp-sidebar button, [data-settings-nav]')]
                            .find(x=>(x.innerText||'').trim().slice(0,30)===t);
                          b?.click();}""", label)
                        p.wait_for_timeout(900)
                        show(f"{w} settings '{label}'", p.evaluate(AUDIT))
                    except Exception as e:
                        print("sec err", label, str(e)[:100], flush=True)
            except Exception as e:
                print("settings err", w, str(e)[:160], flush=True)
            c.close()
        browser.close()

if __name__ == "__main__":
    harness.run = run; harness.main()
