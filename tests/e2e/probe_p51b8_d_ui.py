"""P51B8-D probe: premium measured pass — toast below chrome again
(FIX11 regression), 320px composer Send fully on-screen, 12px meta
floor in model/More menus; 390px composer + main screens held.
Run: TMPDIR=/dev/shm/p51b8d ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b8_d_ui.py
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

GEOM = r"""() => {
 const r=e=>e?e.getBoundingClientRect():null;
 const toast=document.querySelector('.toast-container');
 const strip=document.querySelector('#tabStrip');
 const send=document.querySelector('#sendBtn');
 const model=document.querySelector('.model-selector-btn');
 const more=document.querySelector('#composerMoreBtn');
 const controls=[...document.querySelectorAll('.composer-controls > *')]
   .filter(e=>r(e)&&r(e).width>0);
 return {toastTop:Math.round(r(toast).y),
   stripBottom:strip?Math.round(r(strip).bottom):null,
   sendRight:Math.round(r(send).right), sendW:Math.round(r(send).width),
   sendH:Math.round(r(send).height), modelW:Math.round(r(model).width),
   moreW:Math.round(r(more).width),
   moreLabel:getComputedStyle(more.querySelector('.pill-label')).display,
   controlHs:controls.map(e=>Math.round(r(e).height)),
   itemXs:controls.map(e=>(e.id||e.className.toString().slice(0,18))
     +':'+Math.round(r(e).x)+'+'+Math.round(r(e).width)),
   overflow:document.documentElement.scrollWidth-innerWidth,
   cls:Math.round((window.__cls||0)*1000)/1000};}"""

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p51b8dprobe", "password": "Probe-Test-Password-123"})
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h in [(1280, 900), (390, 844), (320, 700)]:
            ctx = browser.new_context(viewport={"width": w, "height": h},
                has_touch=w < 500, is_mobile=w < 500, service_workers="block")
            ctx.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});")
            ctx.add_init_script(base.CLS_INIT)
            p = ctx.new_page(); p.set_default_timeout(12000)
            p.on("pageerror", lambda e: errors.append(str(e)))
            f29.login(p, furl, "p51b8dprobe"); p.wait_for_timeout(1200)
            m = p.evaluate(GEOM)
            print(f"MEASURE {w} " + json.dumps(m), flush=True)
            check(f"{w} overflow 0, CLS <0.1",
                  m["overflow"] <= 1 and m["cls"] < 0.1, str(m["cls"]))
            # Toasts land below the chrome (FIX11): never covering the
            # tab strip / bell / new-tab while a notice shows.
            floor = 112 if w <= 900 else 60
            check(f"{w} toast below chrome (top>={floor})",
                  m["toastTop"] >= floor, f"top {m['toastTop']}")
            if w == 320:
                check("320 Send fully on-screen (right<=316)",
                      m["sendRight"] <= 316, f"right {m['sendRight']}")
                check("320 controls keep the 40px small-phone floor",
                      min(m["controlHs"]) >= 40, str(m["controlHs"]))
                check("320 model button still usable (>=56px)",
                      m["modelW"] >= 56, str(m["modelW"]))
            if w == 390:
                check("390 composer held: 44px controls, model>=92px",
                      min(m["controlHs"]) >= 44 and m["modelW"] >= 92,
                      f"{m['controlHs']} model {m['modelW']}")
                check("390 More keeps its word", m["moreLabel"] != "none",
                      m["moreLabel"])
            # Model menu type floor: descriptions + group label >=12px.
            p.locator(".model-selector-btn").first.click()
            p.wait_for_timeout(800)
            t = p.evaluate(r"""() => {
              const q=s=>document.querySelector(s);
              const fs=e=>e?parseFloat(getComputedStyle(e).fontSize):null;
              return {desc:fs(q('.model-option-meta small')),
                group:fs(q('.model-group-label')),
                overflow:document.documentElement.scrollWidth-innerWidth};}""")
            print(f"MODEL {w} " + json.dumps(t), flush=True)
            check(f"{w} model menu text at 12px meta floor",
                  t["desc"] >= 12 and t["group"] >= 12, str(t))
            p.keyboard.press("Escape"); p.wait_for_timeout(500)
            # More menu group labels at the same floor.
            p.locator("#composerMoreBtn").first.click()
            p.wait_for_timeout(800)
            g = p.evaluate(r"""() => {
              const e=document.querySelector('.composer-more-group');
              return e?parseFloat(getComputedStyle(e).fontSize):null;}""")
            print(f"MORE {w} group {g}", flush=True)
            check(f"{w} More group labels at 12px meta floor",
                  g is not None and g >= 12, str(g))
            p.keyboard.press("Escape"); p.wait_for_timeout(400)
            ctx.close()
        browser.close()
    real = [e for e in errors if "localStorage" not in e]
    check("zero page errors", not real, "; ".join(real[:3]))
    failed = [c for c in CHECKS if not c[1]]
    print(f"\n{len(CHECKS) - len(failed)}/{len(CHECKS)} PASS")
    return 1 if failed else 0

if __name__ == "__main__":
    harness.run = run
    harness.main()
