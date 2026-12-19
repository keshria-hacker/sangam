"""FIX42-D probe C: targeted geometry for probe A/B candidates.
Library active-tab reveal (390, each section), efficiency switch rows,
appearance preview fake button, usage button gap, settings header gap,
poster layer row 390, terminal/handoff focusable strips, delete buttons.
Run: TMPDIR=/dev/shm/s42d ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix42c_screens.py
"""
from __future__ import annotations
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix11_chatbox as harness
import probe_fix29_screens as f29
import probe_fix8_uiux as base
from playwright.sync_api import sync_playwright
login, open_tool = f29.login, f29.open_tool

def fresh(browser, burl, furl, w=390):
    c = browser.new_context(viewport={"width": w, "height": 900},
                            has_touch=w < 500, is_mobile=w < 500,
                            service_workers="block")
    c.add_init_script(
        f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
    p = c.new_page(); p.set_default_timeout(9000)
    login(p, furl, user="fix42seed")
    return c, p

STRIP = r"""() => {
 const strip=document.querySelector('.tool-tab-body .library-tabs');
 if(!strip) return null;
 const sr=strip.getBoundingClientRect();
 const act=strip.querySelector('.library-tab.active');
 const ar=act?.getBoundingClientRect();
 return {strip:[Math.round(sr.left),Math.round(sr.right)],
   scrollW:strip.scrollWidth,clientW:strip.clientWidth,scrollLeft:Math.round(strip.scrollLeft),
   overflowX:getComputedStyle(strip).overflowX,flexWrap:getComputedStyle(strip).flexWrap,
   active:act?.innerText.trim(),activeRect:ar?[Math.round(ar.left),Math.round(ar.right)]:null,
   tabs:[...strip.querySelectorAll('.library-tab')].map(t=>{
     const r=t.getBoundingClientRect();
     return t.innerText.trim()+' '+Math.round(r.left)+'..'+Math.round(r.right);})};
}"""

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "fix42seed", "password": "Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])

        for tool in ("library.templates", "library.reference",
                     "library.extensions", "library.mcp", "library.skills",
                     "create.poster", "work.calendar", "work.email",
                     "knowledge.files", "work.workflows"):
            c, p = fresh(browser, burl, furl, 390)
            try:
                if open_tool(p, tool):
                    print(f"strip390 {tool} {json.dumps(p.evaluate(STRIP))}", flush=True)
                    p.wait_for_timeout(1500)
                    print(f"strip390-late {tool} {json.dumps(p.evaluate(STRIP))}", flush=True)
            except Exception as e:
                print("strip err", tool, str(e)[:140], flush=True)
            c.close()

        # poster layer row + delete/research/model buttons + term strips
        for w, tool in ((390, "create.poster"), (1440, "knowledge.research"),
                        (390, "work.code"), (390, "work.engineering")):
            c, p = fresh(browser, burl, furl, w)
            try:
                if open_tool(p, tool):
                    m = p.evaluate(r"""() => {
                      const pick=[...document.querySelectorAll('#toolViewBody button')]
                        .filter(b=>/^(Select|Bring|Send|Hide) /.test(b.getAttribute('aria-label')||'')
                          ||/Delete/.test(b.innerText||''))
                        .slice(0,6).map(b=>{const r=b.getBoundingClientRect();
                          return {label:(b.getAttribute('aria-label')||b.innerText).trim().slice(0,30),
                            w:Math.round(r.width),h:Math.round(r.height),
                            radius:getComputedStyle(b).borderTopLeftRadius,
                            cls:(b.className||'').toString().slice(0,34),
                            disabled:!!b.disabled};});
                      const strips=[...document.querySelectorAll('.term-log,.lib-skill-md')]
                        .map(e=>{const r=e.getBoundingClientRect();
                          return {cls:e.className,tabIndex:e.tabIndex,
                            h:Math.round(r.height),text:(e.innerText||'').trim().slice(0,40),
                            label:e.getAttribute('aria-label'),role:e.getAttribute('role')};});
                      return {pick,strips};}""")
                    print(f"target {w} {tool} {json.dumps(m)}", flush=True)
            except Exception as e:
                print("target err", tool, str(e)[:140], flush=True)
            c.close()

        # settings: efficiency rows, appearance preview, usage gap, header gap
        for w in (1440, 390):
            c, p = fresh(browser, burl, furl, w)
            try:
                if open_tool(p, "settings.models"):
                    cats = p.locator(".sp-cat")
                    for i in range(cats.count()):
                        label = cats.nth(i).inner_text().strip().split("\n")[0]
                        if label in ("Providers & routing", "Appearance", "Usage"):
                            cats.nth(i).click(); p.wait_for_timeout(700)
                            m = p.evaluate(r"""() => {
                              const eff=[...document.querySelectorAll('.switch-row')]
                                .map(e=>{const r=e.getBoundingClientRect();
                                  const sw=e.querySelector('.switch')?.getBoundingClientRect();
                                  return {text:e.innerText.trim().slice(0,34),
                                    w:Math.round(r.width),h:Math.round(r.height),
                                    display:getComputedStyle(e).display,
                                    switchX:sw?Math.round(sw.left-r.left):null};});
                              const prev=document.querySelector('.studio-preview-btn');
                              const preview=prev?{cursor:getComputedStyle(prev).cursor,
                                ariaHidden:prev.getAttribute('aria-hidden'),
                                cls:prev.className}:null;
                              const btns=[...document.querySelectorAll('#toolViewBody button')]
                                .filter(b=>['Save budgets','Download usage CSV',
                                  'Import settings','Export settings'].includes(b.innerText.trim())
                                  ||/Providers & routing/.test(b.innerText))
                                .slice(0,6).map(b=>{const r=b.getBoundingClientRect();
                                  return {t:b.innerText.trim().slice(0,26),
                                    x:Math.round(r.left),y:Math.round(r.top),
                                    w:Math.round(r.width),h:Math.round(r.height)};});
                              return {eff,preview,btns};}""")
                            print(f"settings {w} [{label}] {json.dumps(m)}", flush=True)
            except Exception as e:
                print("settings err", w, str(e)[:160], flush=True)
            c.close()

        browser.close()

if __name__ == "__main__":
    harness.run = run; harness.main()
