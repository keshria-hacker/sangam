"""FIX42-D probe D: verify fixes. Active-tab reveal 390 (templates/
extensions/calendar/reference), efficiency switch rows 1440+390,
usage button gap 390, empty preview/log strips gone, delete danger.
Run: TMPDIR=/dev/shm/s42d ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix42d_screens.py
"""
from __future__ import annotations
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix11_chatbox as harness
import probe_fix29_screens as f29
import probe_fix8_uiux as base
import probe_fix42c_screens as f42c
from playwright.sync_api import sync_playwright
login, open_tool = f29.login, f29.open_tool
fresh, STRIP = f42c.fresh, f42c.STRIP

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "fix42seed", "password": "Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for tool in ("library.templates", "library.extensions",
                     "library.reference", "work.calendar", "create.poster"):
            c, p = fresh(browser, burl, furl, 390)
            try:
                if open_tool(p, tool):
                    p.wait_for_timeout(1200)
                    print(f"verify-strip {tool} {json.dumps(p.evaluate(STRIP))}", flush=True)
            except Exception as e:
                print("strip err", tool, str(e)[:140], flush=True)
            c.close()

        for w, tool in ((390, "work.code"), (390, "work.engineering"),
                        (1440, "knowledge.research")):
            c, p = fresh(browser, burl, furl, w)
            try:
                if open_tool(p, tool):
                    m = p.evaluate(r"""() => ({
                      strips:[...document.querySelectorAll('.term-log,.lib-skill-md')]
                        .map(e=>({cls:e.className,display:getComputedStyle(e).display,
                          h:Math.round(e.getBoundingClientRect().height),
                          text:(e.innerText||'').trim().slice(0,30)})),
                      del:[...document.querySelectorAll('#toolViewBody button')]
                        .filter(b=>/Delete/.test(b.innerText||''))
                        .map(b=>({t:b.innerText.trim(),cls:b.className,
                          color:getComputedStyle(b).color}))})""")
                    print(f"verify {w} {tool} {json.dumps(m)}", flush=True)
            except Exception as e:
                print("verify err", tool, str(e)[:140], flush=True)
            c.close()

        for w in (1440, 390):
            c, p = fresh(browser, burl, furl, w)
            try:
                if open_tool(p, "settings.models"):
                    cats = p.locator(".sp-cat")
                    for i in range(cats.count()):
                        label = cats.nth(i).inner_text().strip().split("\n")[0]
                        if True:
                            cats.nth(i).click(); p.wait_for_timeout(900)
                            if p.locator(".switch-row").count() == 0:
                                continue
                            p.wait_for_timeout(600)
                            m = p.evaluate(r"""() => [...document.querySelectorAll('.switch-row')]
                              .map(e=>{const r=e.getBoundingClientRect();
                                const sw=e.querySelector('.switch')?.getBoundingClientRect();
                                return {text:e.innerText.trim().slice(0,44),
                                  w:Math.round(r.width),h:Math.round(r.height),
                                  display:getComputedStyle(e).display,
                                  switchRightGap:sw?Math.round(r.right-sw.right):null};})""")
                            print(f"verify-eff {w} {json.dumps(m)}", flush=True)
                            break
                    for i in range(cats.count()):
                        label = cats.nth(i).inner_text().strip().split("\n")[0]
                        if label == "Usage":
                            cats.nth(i).click(); p.wait_for_timeout(1500)
                            m = p.evaluate(r"""() => {
                              const a=document.querySelector('#budgetSave');
                              const b=document.querySelector('#budgetCsv');
                              if(!a||!b) return null;
                              const ra=a.getBoundingClientRect(),rb=b.getBoundingClientRect();
                              return {save:[Math.round(ra.left),Math.round(ra.top),Math.round(ra.height)],
                                csv:[Math.round(rb.left),Math.round(rb.top),Math.round(rb.height)],
                                vGap:Math.round(rb.top-ra.bottom),
                                hGap:Math.round(rb.left-ra.right)};}""")
                            print(f"verify-usage {w} {json.dumps(m)}", flush=True)
                            break
            except Exception as e:
                print("settings err", w, str(e)[:160], flush=True)
            c.close()
        browser.close()

if __name__ == "__main__":
    harness.run = run; harness.main()
