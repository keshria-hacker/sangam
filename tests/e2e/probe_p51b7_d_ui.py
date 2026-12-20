"""P51B7-D probe: premium measured pass — welcome+composer centred
group, one heading voice, visible suggestion boundary, phone model
name room, design segmented alignment, main-screen overflow/CLS/
contrast/44px laws (1280x900 + 390x844).
Run: TMPDIR=/dev/shm/p51b7d ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b7_d_ui.py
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
 const r=e=>e?e.getBoundingClientRect():null, cs=e=>e?getComputedStyle(e):null;
 const logo=document.querySelector('.welcome-logo-mark');
 const hints=document.querySelector('.welcome-keyhints');
 const composer=document.querySelector('#composer');
 const strip=document.querySelector('#tabStrip');
 const card=document.querySelector('.suggestion-card');
 const model=document.querySelector('.model-selector-btn');
 const name=document.querySelector('.model-name');
 const controls=[...document.querySelectorAll('.composer-controls > *')]
   .filter(e=>r(e).width>0);
 return {innerH:innerHeight,
   emptyAbove:Math.round(r(logo).y-r(strip).bottom),
   emptyBelow:Math.round(innerHeight-r(composer).bottom),
   gapHintsComposer:hints&&r(hints).height?Math.round(r(composer).y-r(hints).bottom):null,
   composerH:Math.round(r(composer).height), composerY:Math.round(r(composer).y),
   cardBorder:cs(card).borderTopColor,
   modelW:Math.round(r(model).width), nameW:Math.round(r(name).width),
   nameText:name.textContent.trim(),
   controlHs:controls.map(e=>Math.round(r(e).height)),
   overflow:document.documentElement.scrollWidth-innerWidth,
   cls:Math.round((window.__cls||0)*1000)/1000,
   composerW:Math.round(r(composer).width),
   controlsW:Math.round(r(document.querySelector('.composer-controls')).width),
   itemXs:controls.map(e=>Math.round(r(e).x)+'+'+Math.round(r(e).width)),
   gap:cs(document.querySelector('.composer-controls')).gap,
   attachMargin:cs(document.querySelector('#attachBtn')).margin,
   metaW:Math.round(r(document.querySelector('.composer-meta')).width),
   density:document.body.getAttribute('data-pref-composer-density')};}"""

SCREENS = ["create.documents", "work.automations", "create.image",
           "knowledge.files", "work.code", "library.templates"]

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p51b7dprobe", "password": "Probe-Test-Password-123"})
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h in [(1280, 900), (390, 844)]:
            ctx = browser.new_context(viewport={"width": w, "height": h},
                has_touch=w < 500, is_mobile=w < 500, service_workers="block")
            ctx.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});")
            ctx.add_init_script(base.CLS_INIT)
            p = ctx.new_page(); p.set_default_timeout(12000)
            p.on("pageerror", lambda e: errors.append(str(e)))
            f29.login(p, furl, "p51b7dprobe"); p.wait_for_timeout(1800)
            m = p.evaluate(GEOM)
            p.screenshot(path=f"/tmp/p51b7d-chat-{w}.png")
            print(f"MEASURE {w} " + json.dumps(m), flush=True)
            check(f"{w} overflow 0, CLS <0.1",
                  m["overflow"] <= 1 and m["cls"] < 0.1, str(m["cls"]))
            if w == 1280:
                check("welcome+composer one centred group (void split)",
                      abs(m["emptyAbove"] - m["emptyBelow"]) <= 90
                      and m["emptyAbove"] < 300,
                      f"above {m['emptyAbove']} below {m['emptyBelow']}")
                check("hints-to-composer gap stays one group (<=44px)",
                      m["gapHintsComposer"] is not None
                      and m["gapHintsComposer"] <= 44,
                      str(m["gapHintsComposer"]))
                check("composer two-row height <=96px",
                      m["composerH"] <= 96, str(m["composerH"]))
                check("suggestion boundary is the visible border token",
                      m["cardBorder"] == "rgb(223, 211, 188)",
                      m["cardBorder"])
            else:
                check("phone model button gives the name room (>=92px)",
                      m["modelW"] >= 92 and m["nameW"] >= 60,
                      f"btn {m['modelW']} name {m['nameW']} {m['nameText']}")
                check("phone composer controls keep 44px floor, h<=106",
                      min(m["controlHs"]) >= 44 and m["composerH"] <= 106,
                      f"{m['controlHs']} h{m['composerH']}")
            # Design your Sangam alignment + group label floor
            f29.open_tool(p, "settings.models"); p.wait_for_timeout(800)
            p.locator('[data-cat="appearance"]').first.click()
            p.wait_for_timeout(1200)
            d = p.evaluate(r"""() => {
              const segs=[...document.querySelectorAll(
                '.design-control .sg-segmented')]
                .filter(e=>e.getBoundingClientRect().width>0);
              const xs=[...new Set(segs.map(e=>
                Math.round(e.getBoundingClientRect().x)))];
              const grp=document.querySelector('.sp-row-group');
              const segBtns=[...document.querySelectorAll(
                '.design-control .sg-segment')]
                .filter(e=>e.getBoundingClientRect().width>0);
              return {segCount:segs.length, segXs:xs.slice(0,12),
                groupFont:grp?getComputedStyle(grp).fontSize:null,
                segMinH:Math.min(...segBtns.map(e=>
                  e.getBoundingClientRect().height)),
                overflow:document.documentElement.scrollWidth-innerWidth};}""")
            print(f"DESIGN {w} " + json.dumps(d), flush=True)
            check(f"{w} design overflow 0, segments >=40/44px",
                  d["overflow"] <= 1
                  and d["segMinH"] >= (44 if w < 500 else 40), str(d))
            if w == 1280:
                check("design segmented controls share a left edge",
                      len(d["segXs"]) <= 3, str(d["segXs"]))
                check("settings group labels at 12px meta floor",
                      d["groupFont"] == "12px", str(d["groupFont"]))
            # Main screens: overflow + one heading voice
            for tool in SCREENS:
                if not f29.open_tool(p, tool):
                    check(f"{w} {tool} opens", False); continue
                p.wait_for_timeout(600)
                s = p.evaluate(r"""() => {
                  const h3=[...document.querySelectorAll('#toolViewBody h3')]
                    .filter(e=>e.checkVisibility())
                    .map(e=>getComputedStyle(e).fontSize+'/'
                      +getComputedStyle(e).fontWeight);
                  return {overflow:document.documentElement.scrollWidth-innerWidth,
                    h3:[...new Set(h3)]};}""")
                print(f"SCREEN {w} {tool} " + json.dumps(s), flush=True)
                check(f"{w} {tool} overflow 0", s["overflow"] <= 1, str(s))
                # One voice: section 15/600, small label 13/600, screen
                # title 17/600 — never 700, never the 16.38px UA leak.
                check(f"{w} {tool} headings one voice (600, token sizes)",
                      all(x in ("15px/600", "13px/600", "17px/600")
                          for x in s["h3"]), str(s["h3"]))
            ctx.close()
        browser.close()
    check("zero page errors", not errors, "; ".join(errors[:3]))
    failed = [c for c in CHECKS if not c[1]]
    print(f"\n{len(CHECKS) - len(failed)}/{len(CHECKS)} PASS")
    return 1 if failed else 0

if __name__ == "__main__":
    harness.run = run
    harness.main()
