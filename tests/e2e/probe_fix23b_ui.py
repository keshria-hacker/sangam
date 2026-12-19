"""FIX23-UI probe B: format/tools/tune, true multiline, short window, msgs."""
from __future__ import annotations
import json, os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F23_SHOTS", "/tmp/s23b")); SHOTS.mkdir(parents=True, exist_ok=True)
GEO = r"""(sels) => { const out={};
 for(const [k,s] of Object.entries(sels)){
  out[k]=[...document.querySelectorAll(s)].filter(el=>el.checkVisibility&&el.checkVisibility()&&getComputedStyle(el).opacity!=='0')
   .slice(0,30).map(el=>{const r=el.getBoundingClientRect(),st=getComputedStyle(el);
    return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
     right:Math.round(r.right),bottom:Math.round(r.bottom),font:st.fontSize,lh:st.lineHeight,
     radius:st.borderRadius,pad:st.padding,bg:st.backgroundColor,color:st.color,
     scrollH:el.scrollHeight,clientH:el.clientHeight,scrollW:el.scrollWidth,clientW:el.clientWidth,
     text:(el.innerText||el.getAttribute('aria-label')||el.placeholder||'').trim().replace(/\s+/g,' ').slice(0,46),
     cls:(el.className||'').toString().slice(0,40),id:el.id};});}
 out.vw=innerWidth; out.vh=innerHeight; out.overflow=document.documentElement.scrollWidth-innerWidth;
 out.active=document.activeElement?.id||(document.activeElement?.className||'').toString().slice(0,40); return out;}"""
def dump(p,label,sels):
    print(f"\n-- {label}"); print(json.dumps(p.evaluate(GEO,sels)))
COMP={"composer":"#composer","input":"#messageInput","send":"#sendBtn",
 "ctrlBtns":".composer-controls > button,.composer-controls .model-selector-btn",
 "formatBar":".format-bar","formatKids":".format-bar button,.format-bar select,.format-bar input",
 "more":"#composerMore","moreBtns":"#composerMore > button,#composerMore > label,#composerMore .pill-control",
 "popover":".composer-popover:not(.hidden)",
 "popKids":".composer-popover:not(.hidden) button,.composer-popover:not(.hidden) label,.composer-popover:not(.hidden) input,.composer-popover:not(.hidden) select,.composer-popover:not(.hidden) .tune-row",
 "sources":"#notebookSourcePicker","model":"#modelDropdown",
 "msgs":".msg","msgKids":".msg-meta,.msg-content,.msg-actions,.msg-action-btn,.msg-thinking",
 "followups":".chat-followup-chip","slash":".slash-menu,.trigger-menu","slashKids":".slash-item,.trigger-item"}

def login(p,furl):
    p.goto(furl,wait_until="domcontentloaded",timeout=60000); p.wait_for_timeout(1400)
    if p.locator("#messageInput").is_visible() and not p.locator("#authOverlay").is_visible():
        p.keyboard.press("Escape"); p.wait_for_timeout(300); return
    try: p.get_by_role("button",name="Begin").click(); p.wait_for_timeout(500)
    except Exception: pass
    p.locator("#authUsername").fill("fix23ui"); p.locator("#authPassword").fill("Probe-Test-Password-123")
    p.locator("#authSubmit").click(); p.wait_for_timeout(2800)

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix23ui","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        for (w,h) in [(1440,900),(1024,768),(1440,600),(768,1024)]:
            c=browser.new_context(viewport={"width":w,"height":h},service_workers="block")
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p=c.new_page(); errs=[]
            p.on("pageerror",lambda e:errs.append(str(e)[:140]))
            login(p,furl)
            print(f"\n##### {w}x{h} errs={errs}")
            dump(p,f"empty {w}x{h}",COMP)
            # true multiline via fill (paste-like)
            for n in (3,8,20):
                p.locator("#messageInput").fill("\n".join(f"line {i} of my plan for today" for i in range(n)))
                p.wait_for_timeout(300); dump(p,f"fill-{n}lines",COMP)
            p.screenshot(path=str(SHOTS/f"fill20-{w}x{h}.png"))
            p.locator("#messageInput").fill(""); p.wait_for_timeout(250)
            dump(p,"cleared",COMP)
            # slash menu
            p.locator("#messageInput").click(); p.keyboard.type("/"); p.wait_for_timeout(700)
            dump(p,"slash",COMP); p.screenshot(path=str(SHOTS/f"slash-{w}.png"))
            p.keyboard.press("Escape"); p.wait_for_timeout(300)
            p.locator("#messageInput").fill(""); p.wait_for_timeout(200)
            # Format bar
            try:
                p.locator("[data-format-toggle]").first.click(); p.wait_for_timeout(600)
                dump(p,"format-open",COMP); p.screenshot(path=str(SHOTS/f"format-{w}.png"))
                p.locator("[data-format-toggle]").first.click(); p.wait_for_timeout(400)
            except Exception as e: print("format err",str(e)[:120])
            # sources timing: ms until panel visible + aria-expanded
            try:
                t0=time.time(); p.locator("#sourcesBtn").click()
                for i in range(40):
                    st=p.evaluate("()=>{const pn=document.querySelector('#notebookSourcePicker');return {hidden:pn?pn.hidden:null,exp:document.querySelector('#sourcesBtn').getAttribute('aria-expanded')}}")
                    if st["hidden"] is False: break
                    p.wait_for_timeout(100)
                print(f"sources visible after ~{int((time.time()-t0)*1000)}ms state={st}")
                dump(p,"sources",COMP); p.screenshot(path=str(SHOTS/f"sources-{w}.png"))
                # open More while sources open
                p.locator("#composerMoreBtn").click(); p.wait_for_timeout(600)
                dump(p,"sources+more",COMP); p.screenshot(path=str(SHOTS/f"src-more-{w}.png"))
                # open Model while both open
                p.locator("#modelSelectorBtn").click(); p.wait_for_timeout(700)
                dump(p,"src+more+model",COMP); p.screenshot(path=str(SHOTS/f"all3-{w}.png"))
                p.keyboard.press("Escape"); p.wait_for_timeout(400)
                print("esc1 active",p.evaluate("document.activeElement.id"))
                dump(p,"after-esc1",COMP)
            except Exception as e: print("sources err",str(e)[:160])
            if w!=1440 or h!=900:
                print("pageerrors",errs); c.close(); continue
            # clean slate: reload, tools + tune popovers
            login(p,furl)
            try:
                p.locator("#composerMoreBtn").click(); p.wait_for_timeout(500)
                for name,sel in [("tools","#toolsBtn"),("tune","#tuneBtn"),("mode","#modeBtn")]:
                    p.locator(sel).click(); p.wait_for_timeout(650)
                    dump(p,"pop-"+name,COMP); p.screenshot(path=str(SHOTS/f"pop-{name}.png"))
                    # scroll popover to bottom, check last kid reachable
                    print(name,"scroll",p.evaluate("""()=>{const el=document.querySelector('.composer-popover:not(.hidden)');
                      if(!el) return null; el.scrollTop=el.scrollHeight;
                      const kids=[...el.querySelectorAll('button,label')].filter(k=>k.checkVisibility());
                      const last=kids[kids.length-1]; const r=last?last.getBoundingClientRect():null;
                      const er=el.getBoundingClientRect();
                      return {scrollH:el.scrollHeight,clientH:el.clientHeight,lastBottom:r&&Math.round(r.bottom),popBottom:Math.round(er.bottom),lastText:last&&last.innerText.trim().slice(0,40)}}"""))
                    p.wait_for_timeout(300); p.screenshot(path=str(SHOTS/f"pop-{name}-bottom.png"))
                    p.keyboard.press("Escape"); p.wait_for_timeout(450)
                    print(f"after {name} esc active",p.evaluate("document.activeElement.id"),
                          "moreHidden",p.evaluate("document.querySelector('#composerMore').hidden"))
                    if p.evaluate("document.querySelector('#composerMore').hidden"):
                        p.locator("#composerMoreBtn").click(); p.wait_for_timeout(450)
                p.keyboard.press("Escape"); p.wait_for_timeout(400)
            except Exception as e: print("pop err",str(e)[:160])
            # message flow
            try:
                p.locator("#messageInput").click(); p.keyboard.type("Say hello in one short line")
                p.keyboard.press("Enter"); p.wait_for_timeout(9000)
                dump(p,"msgs",COMP); p.screenshot(path=str(SHOTS/"msgs.png"))
                msgs=p.locator(".msg")
                print("msg count",msgs.count())
                if msgs.count()>1:
                    msgs.nth(1).hover(); p.wait_for_timeout(500); dump(p,"msg-hover",COMP)
                    p.screenshot(path=str(SHOTS/"msg-hover.png"))
            except Exception as e: print("msg err",str(e)[:160])
            # dark
            try:
                p.evaluate("document.documentElement.dataset.theme='dark'"); p.wait_for_timeout(500)
                p.locator("#messageInput").click(); p.keyboard.type("dark typed"); p.wait_for_timeout(300)
                dump(p,"dark",COMP); p.screenshot(path=str(SHOTS/"dark.png"))
            except Exception as e: print("dark err",str(e)[:120])
            print("pageerrors",errs); c.close()
        browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
