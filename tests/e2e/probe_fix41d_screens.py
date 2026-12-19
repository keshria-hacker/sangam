"""FIX41-D probe D: slides editor through template confirm, Settings
Devices/Privacy aria-busy settle, Files busy settle.
Run: TMPDIR=/dev/shm/s41d ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix41d_screens.py
"""
from __future__ import annotations
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix11_chatbox as harness
import probe_fix29_screens as f29
import probe_fix8_uiux as base
import probe_fix41_screens as f41
from playwright.sync_api import sync_playwright
login, open_tool = f29.login, f29.open_tool
AUDIT = f41.AUDIT

def show(label, r):
    print(f"== {label} {json.dumps({k: v for k, v in r.items() if v})}", flush=True)

def fresh(browser, burl, furl, w=1440):
    c = browser.new_context(viewport={"width": w, "height": 900},
                            has_touch=w < 500, is_mobile=w < 500,
                            service_workers="block")
    c.add_init_script(
        f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
    p = c.new_page(); p.set_default_timeout(9000)
    login(p, furl, user="fix41seed")
    return c, p

BUSY = r"""() => [...document.querySelectorAll('[aria-busy="true"]')]
  .map(e=>e.tagName+'.'+(e.className||'').toString().slice(0,34)
    +' "'+(e.innerText||'').trim().replace(/\s+/g,' ').slice(0,48)+'"')"""

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "fix41seed", "password": "Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w in (1440, 390):
            c, p = fresh(browser, burl, furl, w)
            try:
                if open_tool(p, "create.documents"):
                    p.wait_for_timeout(600)
                    p.get_by_role("button", name="Lesson slides").first.click()
                    p.wait_for_timeout(800)
                    dlg = p.evaluate(r"""() => {
                      const d=document.querySelector('[data-confirm-ok]');
                      return {confirm: d?.innerText,
                        active: document.activeElement?.innerText?.trim().slice(0,30)};}""")
                    print(f"== {w} template-confirm {json.dumps(dlg)}", flush=True)
                    p.locator("[data-confirm-ok]").click()
                    p.wait_for_timeout(2500)
                    show(f"{w} slides-audit", p.evaluate(AUDIT))
                    m = p.evaluate(r"""() => [...document.querySelectorAll('.slide-thumb')]
                      .slice(0,3).map(e=>({tag:e.tagName,role:e.getAttribute('role'),
                        ti:e.tabIndex,label:e.getAttribute('aria-label'),
                        current:e.getAttribute('aria-current'),
                        nestedBtns:e.querySelectorAll('button').length,
                        bg:getComputedStyle(e).backgroundColor,
                        w:Math.round(e.getBoundingClientRect().width),
                        h:Math.round(e.getBoundingClientRect().height)}))""")
                    print(f"== {w} slide-thumbs {json.dumps(m)}", flush=True)
            except Exception as e:
                print("slides err", w, str(e)[:200], flush=True)
            c.close()

        c, p = fresh(browser, burl, furl, 1440)
        try:
            if open_tool(p, "settings.models"):
                for label in ("Devices", "Privacy & Data", "Providers & routing"):
                    cat = p.locator(".sp-cat", has_text=label)
                    if cat.count():
                        cat.first.click()
                        for wait in (500, 2000, 4000):
                            p.wait_for_timeout(wait)
                            print(f"== settings[{label}] busy+{wait} "
                                  f"{json.dumps(p.evaluate(BUSY))}", flush=True)
        except Exception as e:
            print("settings err", str(e)[:200], flush=True)
        c.close()

        c, p = fresh(browser, burl, furl, 1440)
        try:
            if open_tool(p, "knowledge.files"):
                for wait in (500, 2500):
                    p.wait_for_timeout(wait)
                    print(f"== files busy+{wait} {json.dumps(p.evaluate(BUSY))}",
                          flush=True)
        except Exception as e:
            print("files err", str(e)[:160], flush=True)
        c.close()
        browser.close()

if __name__ == "__main__":
    harness.run = run; harness.main()
