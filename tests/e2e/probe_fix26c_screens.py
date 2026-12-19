"""FIX26-C probe C: after-geometry for the measured fixes."""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_screens as p26
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F26_SHOTS", "/tmp/s26c")); SHOTS.mkdir(parents=True, exist_ok=True)

MEASURE = r"""(sels) => {
 const out={};
 for(const [k,sel] of Object.entries(sels)){
   const els=[...document.querySelectorAll(sel)].filter(e=>e.checkVisibility());
   out[k]=els.slice(0,4).map(e=>{const r=e.getBoundingClientRect();
     return {text:(e.innerText||e.getAttribute('aria-label')||'').trim().replace(/\s+/g,' ').slice(0,44),
       x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
       expanded:e.getAttribute('aria-expanded')};});
 }
 out.overflow=document.documentElement.scrollWidth-innerWidth;
 return out;
}"""

def meas(p,label,sels):
    print(label,json.dumps(p.evaluate(MEASURE,sels)))

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix26scc","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block")
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page(); p.set_default_timeout(9000); errs=[]
        p.on("pageerror",lambda e:errs.append(str(e)[:140]))
        p26.login(p,furl,"fix26scc")
        meas(p,"home",{"filter":"#chatHistoryFilters","search":"#searchChats",
                        "emptyLink":".sidebar-empty-hint-link","resize":"#sidebarResize"})
        # seed one chat so the filter enables, then open/close the dialog
        try:
            p.locator("#messageInput").fill("hi"); p.locator("#sendBtn").click()
            p.wait_for_timeout(3500)
            meas(p,"after-chat",{"filter":"#chatHistoryFilters"})
            p.locator("#chatHistoryFilters").click(); p.wait_for_timeout(800)
            meas(p,"filter-open",{"filter":"#chatHistoryFilters","dialog":"dialog[open]"})
            p26.shot(p,"after-filter-dialog")
            p.keyboard.press("Escape"); p.wait_for_timeout(500)
            meas(p,"filter-closed",{"filter":"#chatHistoryFilters"})
            print("filter esc active:",p.evaluate("()=>document.activeElement.id"))
        except Exception as e: print("filter flow err",str(e)[:200])
        # agents: one Automations in the Work strip, none in sub-strip
        if p26.open_tool(p,"work.agents"):
            p.wait_for_timeout(1200)
            print("agents buttons:",p.evaluate(r"""()=>[...document.querySelectorAll('#toolViewBody button')]
              .filter(e=>e.checkVisibility()).map(e=>e.innerText.trim()).filter(t=>['Agents','Automations'].includes(t))"""))
            p26.shot(p,"after-agents")
        if p26.open_tool(p,"work.activity"):
            p.wait_for_timeout(4000)
            meas(p,"activity",{"panels":".sg-panel","live":"#liveRuns","needs":"#needsYou","crew":"[data-crew-list]"})
            p26.shot(p,"after-activity")
        if p26.open_tool(p,"work.artifacts"):
            p.wait_for_timeout(2000)
            meas(p,"artifacts",{"refresh":"[data-refresh]","search":".artifact-filters [type=submit]"})
            p26.shot(p,"after-artifacts")
        if p26.open_tool(p,"knowledge.files"):
            p.wait_for_timeout(6000)
            meas(p,"files",{"summaries":".files-workspace > details > summary",
                             "pager":"nav[aria-label='File pages']",
                             "status":"[data-file-status]"})
            print("files loading left:",p.evaluate(
              "()=>[...document.querySelectorAll('p')].filter(e=>e.checkVisibility()&&/^Loading/.test(e.innerText.trim())).map(e=>e.innerText.trim())"))
            p26.shot(p,"after-files")
        if p26.open_tool(p,"work.automations"):
            p.wait_for_timeout(3000)
            meas(p,"automations",{"intro":".automations .hub-header .settings-hint","toggle":".sg-prose-toggle"})
            p26.shot(p,"after-automations")
        if p26.open_tool(p,"create.media"):
            p.wait_for_timeout(2500)
            meas(p,"media",{"segment":".sg-segment","label":"[data-le-ids]"})
            # seed a gallery job so the code line is visible
            try:
                p.locator("#mjText").fill("hello sangam"); p.locator("#mjCreateBtn").click()
                p.wait_for_timeout(4000)
                print("gallery cards:",p.evaluate(r"""()=>[...document.querySelectorAll('.sg-card-foot')]
                  .map(e=>e.innerText.trim().replace(/\s+/g,' ').slice(0,80))"""))
            except Exception as e: print("media seed err",str(e)[:160])
            p26.shot(p,"after-media")
        # profile menu + settings chips
        try:
            p.locator("#profileSection").click(); p.wait_for_timeout(700)
            meas(p,"profile",{"items":".profile-popup-item"})
            p.locator("#preferencesBtn").click(); p.wait_for_timeout(1600)
            meas(p,"settings",{"chips":".sp-subnav-chip"})
            p26.shot(p,"after-settings")
        except Exception as e: print("profile/settings err",str(e)[:180])
        print("desktop errs",errs); c.close()
        # phone calendar steppers + documents
        c=browser.new_context(viewport={"width":390,"height":844},service_workers="block",has_touch=True,is_mobile=True)
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page(); p.set_default_timeout(9000); errs=[]
        p.on("pageerror",lambda e:errs.append(str(e)[:140]))
        p26.login(p,furl,"fix26scc")
        if p26.open_tool(p,"work.calendar"):
            p.wait_for_timeout(2500)
            meas(p,"phone calendar",{"prev":"[data-cal=prev]","next":"[data-cal=next]"})
            p26.audit(p,"phone calendar after"); p26.shot(p,"after-phone-calendar")
        if p26.open_tool(p,"knowledge.files"):
            p.wait_for_timeout(4000)
            meas(p,"phone files",{"summaries":".files-workspace > details > summary"})
            p26.audit(p,"phone files after"); p26.shot(p,"after-phone-files")
        print("phone errs",errs); c.close(); browser.close()

if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
