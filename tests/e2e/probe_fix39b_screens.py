"""FIX39-C probe B: settings sections, palette, notifications, shortcuts,
profile popup, tab picker, model dropdown, composer More — audit from fix39.
Env: F39_W=390,320
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix11_chatbox as harness
import probe_fix29_screens as f29
import probe_fix8_uiux as base
import probe_fix39_screens as f39
from playwright.sync_api import sync_playwright
login = f29.login
AUDIT = f39.AUDIT

def show(p, label):
    try:
        r = p.evaluate(AUDIT)
        keep = {k: v for k, v in r.items() if v}
        print(f"== {label} {json.dumps(keep)}")
    except Exception as e:
        print("audit err", label, str(e)[:140])

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "fix39scr", "password": "Probe-Test-Password-123"})
    widths = [int(w) for w in os.environ.get("F39_W", "390").split(",")]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w in widths:
            c = browser.new_context(viewport={"width": w, "height": 844},
                                    has_touch=w < 500, is_mobile=w < 500,
                                    service_workers="block")
            c.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p = c.new_page(); p.set_default_timeout(9000)
            login(p, furl, user="fix39scr")
            print(f"\n### W={w}")
            # tab picker
            try:
                p.locator("#tabAdd").click(); p.wait_for_timeout(700)
                show(p, f"{w} tabpicker")
                print("picker tools:", p.evaluate(
                    "()=>[...document.querySelectorAll('[data-tab-tool]')]"
                    ".map(e=>e.dataset.tabTool)"))
                p.keyboard.press("Escape"); p.wait_for_timeout(300)
            except Exception as e: print("tabpicker err", str(e)[:140])
            # model dropdown
            try:
                p.locator("#modelSelectorBtn").click(); p.wait_for_timeout(700)
                show(p, f"{w} modeldropdown")
                p.keyboard.press("Escape"); p.wait_for_timeout(300)
            except Exception as e: print("model err", str(e)[:140])
            # composer More
            try:
                p.locator(".composer-more-btn").first.click(); p.wait_for_timeout(700)
                show(p, f"{w} composermore")
                p.keyboard.press("Escape"); p.wait_for_timeout(300)
            except Exception as e: print("more err", str(e)[:140])
            # palette Ctrl+K
            try:
                p.keyboard.press("Control+k"); p.wait_for_timeout(800)
                show(p, f"{w} palette")
                p.keyboard.press("Escape"); p.wait_for_timeout(300)
            except Exception as e: print("palette err", str(e)[:140])
            # notifications bell(s)
            try:
                bells = p.locator("[data-notifications-bell]")
                print("bells", bells.count())
                for i in range(min(bells.count(), 2)):
                    if bells.nth(i).is_visible():
                        bells.nth(i).click(); p.wait_for_timeout(700)
                        show(p, f"{w} notifications{i}")
                        p.keyboard.press("Escape"); p.wait_for_timeout(300)
                        break
            except Exception as e: print("notif err", str(e)[:140])
            # profile popup -> settings (Ctrl+, is the settings path)
            try:
                p.evaluate("()=>document.querySelector('#mobileSidebarToggle')?.click()")
                p.wait_for_timeout(600)
                p.evaluate("()=>document.querySelector('#profileSection')?.click()")
                p.wait_for_timeout(600)
                show(p, f"{w} profilepopup")
                print("popup btns:", p.evaluate(
                    "()=>[...document.querySelectorAll('#profilePopup button')]"
                    ".map(e=>e.id+':'+(e.innerText||'').trim())"))
                p.evaluate("()=>document.querySelector('#preferencesBtn')?.click()")
                p.wait_for_timeout(1400)
                show(p, f"{w} settings-open")
                cats = p.evaluate(
                    "()=>[...document.querySelectorAll('.sp-cat,[data-settings-cat],"
                    ".settings-nav button,.sp-nav button')]"
                    ".filter(e=>e.checkVisibility())"
                    ".map(e=>(e.innerText||'').trim().slice(0,30))")
                print("settings cats:", cats)
                # click each visible category by index
                sel = ".sp-cat,[data-settings-cat],.settings-nav button,.sp-nav button"
                n = p.locator(sel).count()
                for i in range(n):
                    try:
                        el = p.locator(sel).nth(i)
                        if not el.is_visible(): continue
                        label = (el.inner_text() or "").strip().replace("\n", " ")[:30]
                        el.click(); p.wait_for_timeout(650)
                        show(p, f"{w} settings:{label}")
                    except Exception as e:
                        print("cat err", i, str(e)[:120])
                p.keyboard.press("Escape"); p.wait_for_timeout(400)
            except Exception as e: print("settings err", str(e)[:200])
            c.close()
        browser.close()

if __name__ == "__main__":
    harness.run = run; harness.main()
